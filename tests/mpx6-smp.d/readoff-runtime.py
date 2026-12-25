#!/usr/bin/env python3
"""The rows of a file read made with no kernel lock held, from the probe's SMP-READOFF lines
(tests/mpx6-smp.d/readoff-probe.h). The reader is a test image's (readoff-stage.py); what is judged is the kernel around
it. A race row needs its race met: at least 50 of its 200 rounds in which the kernel itself says the change waited for the
reader (`waits`), or, for a descriptor, the reader saw the table move (`seq`). None of its answers may hold a byte that
is not the file's.
READ-RACE-DUP      dup2 over the reader's descriptor, between the descriptor's flags and its node being read: never a byte
                   of the file opened write-only
READ-RACE-GROW     the page index deepened between its depth and its root being read: never the index's own bytes
READ-RACE-TRUNC    the file truncated to nothing after its page was found: never the freed page's filling
READ-RACE-CLOSE    the unlinked file's last close there: the same
READ-RACE-WRITE    the page rewritten with half of it read: all of the old bytes or all of the new
READ-DRAIN         readers in a loop on every other processor while one thread truncates to 100 bytes and refills
                   1,000 times: every truncate returns, at least one having waited, and no answer of at least 1,000 is
                   torn; the longest truncate and refill is printed, not gated
READ-SHORT-PROMISE the ordinary pread64 beside signals and truncates, 4,000 calls, 40 of them short: the bytes counted are the file's;
                   bytes between the count and the length asked are the program's own or the same file's (not promised to
                   be untouched); bytes past the length asked are never touched
READ-RACE-EXEC     a sibling's exec moves the process area while the reader is inside it: 10 rounds, each ended by the
                   new image's exit 0, at least 5 having waited. A kernel page fault there ends the boot and is this
                   row's red."""
import re
import sys

RACES = {'dup': 'READ-RACE-DUP', 'grow': 'READ-RACE-GROW', 'trunc': 'READ-RACE-TRUNC', 'close': 'READ-RACE-CLOSE',
         'write': 'READ-RACE-WRITE'}
ORDER = {**RACES, 'drain': 'READ-DRAIN', 'promise': 'READ-SHORT-PROMISE', 'exec': 'READ-RACE-EXEC'}
ROWS = list(ORDER.values())
FORM = {**{k: 'rounds D answered D refused D bad D waits D seq D barred D first H' for k in RACES},
        'drain': 'truncates D longest-us D waits D reads D torn D',
        'promise': 'calls D short D signals D bad-head D bad-rest D past D',
        'exec': 'rounds D ended D waits D last S'}
# what the kernel prints when something went wrong (rows.py's `bad_lines`)
SAID = re.compile(r'^(?:PANIC .*|cpus: cpu \d+ stopped.*|.*running on two processors.*|.*did not answer a shootdown.*|'
                  r'user: \S+ pid \d+ killed: (?!SIGKILL|SIGTERM).*)$', re.M)
MET, ROUNDS, DRAINS, READS, CALLS, EXECS, EXEC_MET, SHORTS = 50, 200, 1000, 1000, 4000, 10, 5, 40


def parse(text, tag):
    """The tag's one line as {name: value}, or None when it is missing, doubled or malformed."""
    form = FORM[tag].replace(' D', r' (\d+)').replace(' S', r' (-?\d+)').replace(' H', r' (0x[0-9a-f]+)')
    got = re.findall(rf'^SMP-READOFF {tag} {form}\r?$', text, re.M)
    if len(got) != 1:
        return None
    return {k: int(v, 0) for k, v in zip(FORM[tag].split()[::2], got[0])}


def evaluate(text, stopped=False):
    """{row: reasons}. `stopped`: the boot did not reach its halt, or the kernel printed a diagnostic. It belongs to the case
    that was running: the one whose line comes next after the diagnostic (a processor can stop and the boot go on), or the
    first with no line; and to every row when neither says which."""
    out = {r: [] for r in ROWS}
    lines = {k: parse(text, k) for k in ORDER}
    for k, row in ORDER.items():
        v, why = lines[k], out[row]
        if v is None:
            why.append(f'missing, duplicate or malformed {k} line')
            continue
        if k in RACES:
            if v['rounds'] != ROUNDS or v['answered'] + v['refused'] != ROUNDS:
                why.append(f"{v['answered']} answered and {v['refused']} refused of {v['rounds']} rounds, {ROUNDS} wanted")
            if v['bad']:
                why.append(f"{v['bad']} answers with bytes that are not the file's (the first {v['first']:#x})")
            met, name = (v['seq'], 'reads that saw the table move') if k == 'dup' else (v['waits'], 'changes that waited')
            if met < MET:
                why.append(f'{met} {name} of {ROUNDS} rounds, {MET} wanted: nothing kept the two apart')
        elif k == 'drain':
            if v['truncates'] != DRAINS or v['reads'] < READS:
                why.append(f"{v['truncates']} truncates and {v['reads']} reads, {DRAINS} and {READS} wanted")
            if v['torn']:
                why.append(f"{v['torn']} torn answers")
            if not v['waits']:
                why.append('no truncate waited for a reader')
        elif k == 'promise':
            if v['calls'] != CALLS or v['short'] < SHORTS or not v['signals']:
                why.append(f"{v['calls']} calls, {v['short']} short, {v['signals']} signals: not exposed ({CALLS} calls, {SHORTS} short wanted)")
            for name, what in (('bad-head', "calls failed or counted bytes not the file's"),
                               ('bad-rest', "calls left bytes under the length asked neither the program's nor the file's"),
                               ('past', 'calls touched bytes past the length asked')):
                if v[name]:
                    why.append(f'{v[name]} {what}')
        else:
            if v['rounds'] != EXECS or v['ended'] != EXECS:
                why.append(f"{v['ended']} of {v['rounds']} execs ended in the new image's exit 0 (the last other "
                           + ('did not end in 10 s' if v['last'] == -1 else f"status {v['last']}") + ')')
            if v['waits'] < EXEC_MET:
                why.append(f"{v['waits']} execs waited for the reader, {EXEC_MET} wanted")
    if stopped or len(re.findall(r'^SMP-READOFF done\r?$', text, re.M)) != 1:
        said = SAID.search(text)
        after = re.search(r'^SMP-READOFF (\w+) (?:rounds|truncates|calls) ', text[said.end():], re.M) if said else None
        at = ORDER.get(after[1]) if after else next((ORDER[k] for k in ORDER if lines[k] is None), None)
        for row in [at] if at else ROWS:
            out[row].append('the boot stopped here' + (f', the kernel saying: {said[0].strip()}' if said else ', or was cut off'))
    return out


def info(text, row):
    k = next(k for k, r in ORDER.items() if r == row)
    m = re.search(rf'^SMP-READOFF {k} .*\d$', text, re.M)
    return m[0] if m else f'no {k} line'


FAULT = ('PANIC page fault vector 14 error 0x0000000000000000 rip 0xffffffff80123456 rsp 0xffffd0000003f960 '
         'cr2 0xffffd04000adb060\n')


STOPPED = 'cpus: cpu 9 stopped: vector 14 error 0x0000000000000000 rip 0xffffffff800a51f4 cr2 0xffffd04000040060\n'


def fixture(**edit):
    lines = {k: 'rounds 200 answered 200 refused 0 bad 0 waits 196 seq 0 barred 0 first 0x0' for k in RACES}
    lines['dup'] = 'rounds 200 answered 5 refused 195 bad 0 waits 0 seq 195 barred 0 first 0x0'
    lines['drain'] = 'truncates 1000 longest-us 900 waits 400 reads 90000 torn 0'
    lines['promise'] = 'calls 4000 short 700 signals 3000 bad-head 0 bad-rest 0 past 0'
    lines['exec'] = 'rounds 10 ended 10 waits 10 last 0'
    for k, (old, new) in edit.items():
        assert old in lines[k], (k, old)
        lines[k] = lines[k].replace(old, new, 1)
    return ''.join(('SMP-READOFF exec begin\n' if k == 'exec' else '') + f'SMP-READOFF {k} {v}\n'
                   for k, v in lines.items()) + 'SMP-READOFF done\n'


def bare():
    """What a kernel with nothing to keep the two apart prints: every race's bytes wrong, and exec's page fault."""
    text = fixture(**{k: ('bad 0 waits 196', 'bad 190 waits 0') for k in RACES if k != 'dup'},
                   dup=('answered 5 refused 195 bad 0 waits 0 seq 195', 'answered 200 refused 0 bad 200 waits 0 seq 0'),
                   drain=('waits 400 reads 90000 torn 0', 'waits 0 reads 90000 torn 31'))
    return text[:text.index('SMP-READOFF exec rounds')] + FAULT


def selftest():
    cases = [('green', fixture(), False, set()),
             ('nothing keeps them apart', bare(), True, set(ROWS) - {'READ-SHORT-PROMISE'}),
             ('empty', '', True, set(ROWS)),
             ('stopped in exec', fixture()[:fixture().index('SMP-READOFF exec rounds')], True, {'READ-RACE-EXEC'}),
             ('a boot cut off after every line', fixture(), True, set(ROWS)),
             ('a processor stopped in exec, the boot going on', fixture(exec=('ended 10 waits 10 last 0', 'ended 2 waits 0 last -1'))
              .replace('exec begin\n', 'exec begin\n' + STOPPED), True, {'READ-RACE-EXEC'}),
             ('a processor stopped in trunc', fixture().replace('SMP-READOFF trunc', STOPPED + 'SMP-READOFF trunc'), True,
              {'READ-RACE-TRUNC'}),
             ('a processor stopped after the last case', fixture() + STOPPED, True, set(ROWS)),
             ('no done line', fixture().replace('SMP-READOFF done\n', ''), False, set(ROWS)),
             ('a doubled line', fixture() + 'SMP-READOFF drain truncates 1000 longest-us 900 waits 400 reads 90000 torn 0\n',
              False, {'READ-DRAIN'}),
             ('dup never met', fixture(dup=('answered 5 refused 195 bad 0 waits 0 seq 195',
                                            'answered 200 refused 0 bad 0 waits 0 seq 0')), False, {'READ-RACE-DUP'}),
             ('an exec killed', fixture(exec=('ended 10 waits 10 last 0', 'ended 9 waits 10 last 11')), False,
              {'READ-RACE-EXEC'}),
             ('exec did not wait', fixture(exec=('waits 10', 'waits 4')), False, {'READ-RACE-EXEC'}),
             ('a drain with no wait', fixture(drain=('waits 400', 'waits 0')), False, {'READ-DRAIN'}),
             ('a drain with too few reads', fixture(drain=('reads 90000', 'reads 999')), False, {'READ-DRAIN'}),
             ('a torn drain', fixture(drain=('torn 0', 'torn 1')), False, {'READ-DRAIN'})]
    for k, row in RACES.items():
        cases.append((f'{k}: one bad answer', fixture(**{k: ('bad 0', 'bad 1')}), False, {row}))
        if k != 'dup':
            cases.append((f'{k}: 49 met', fixture(**{k: ('waits 196', 'waits 49')}), False, {row}))
        cases.append((f'{k}: a round lost', fixture(**{k: ('rounds 200', 'rounds 199')}), False, {row}))
    for old, new in (('bad-head 0', 'bad-head 1'), ('bad-rest 0', 'bad-rest 1'), ('past 0', 'past 1'),
                     ('short 700', 'short 39'), ('signals 3000', 'signals 0'), ('calls 4000', 'calls 3999')):
        cases.append((f'promise: {new}', fixture(promise=(old, new)), False, {'READ-SHORT-PROMISE'}))
    bad = []
    for name, text, stopped, want in cases:
        got = {r for r, why in evaluate(text, stopped).items() if why}
        if got != want:
            bad.append(f'{name}: red {sorted(got)}, want {sorted(want)}')
    print(f'{"FAIL" if bad else "PASS"} READOFF-RUNTIME-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases'
          + ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] != ['--selftest']:
        sys.exit('usage: readoff-runtime.py --selftest')
    sys.exit(selftest())
