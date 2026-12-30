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
                   new image's exit 0, at least 5 having waited. The reader stands there until the exec waits for it, 200 ms
                   at most. A kernel page fault there ends the boot and is this
                   row's red.
The readfast kind's lines (`SMP-READFAST`) are the same races on the kernel's own answer to pread64, on a disk volume: the
same rules, but that 50 rounds of each race but dup must also have been answered before the lock and READ-DRAIN counts
those alone; and first:
READ-TAKEN         10,000 reads of a file in memory: all right, 99 in 100 answered before the lock, and /proc/pax-cpus'
                   `reads` line counts just those
READ-SAME          5,000 reads at random offsets, lengths and places, across the file's pages, the buffer's pages and the
                   file's end, 100 or more of each: every count and byte right, nothing touched around them, 98 in 100
                   answered before the lock
READ-REFUSE        the 19 cases that go the locked way: each its own right answer, none answered before the lock,
                   and that line counts just the calls refused there
READ-RACE-UNMAP    a sibling unmaps the buffer's page while the reader stands before its copy, then fills new pages: no
                   byte lands in those, and in 50 rounds or more the unmap waited
READ-LATE-CLOSE    a signal takes the answer back after its copy, and the descriptor is closed before the call runs again:
                   EBADF, and the 1,000 bytes asked for hold the program's own bytes or those of the file that was open
                   there, nothing else; none past them is touched. In 50 rounds or more the first copy shows. A call
                   that was over before the change answers the whole first file: right too, and counted (`early`)
READ-LATE-OPEN     the same with a shorter file opened there: its count and bytes, then the program's own or the first file's
READ-RACE-DUE      a chmod works the file's read words out again while the reader stands between two looks at them: the read of
                   a file that owes an access time leaves it there, in every round; 50 changes or more waited. Those are
                   the rounds that owe none: a reader that finds one owed goes the locked way at its first look
READ-INODE-PUBLISH an inode is whole to every reader that can name it, on three lines. publish-reuse: the unlinked file closed
                   under a standing reader and a new file made in the same record at the same number: the reader has the old
                   file's bytes, a read after it the new one's, 50 rounds met. publish-half: a number read while the file
                   that will have it is half made: EBADF or an empty file, the buffer untouched, 50 rounds met. The reader
                   starts when it sees the maker stand still, and a round begins just after the reader's own timer tick:
                   one that came later would wait for the kernel lock until the maker is done. The half-made and
                   half-missed lines say how long the host took and why a round missed. Its green
                   shows only that the moment was met and nothing leaked: no one place changed in the kernel is known to
                   turn it red, since a number names no inode until its descriptor is stored.
                   publish-grow: a file with the highest number there is, read in a loop while the inode table grows by a
                   frame: its own bytes each time, 30 of 40 rounds met"""
import re
import sys


RACES = {'dup': 'READ-RACE-DUP', 'grow': 'READ-RACE-GROW', 'trunc': 'READ-RACE-TRUNC', 'close': 'READ-RACE-CLOSE',
         'write': 'READ-RACE-WRITE'}
FAST = {'taken': 'READ-TAKEN', 'same': 'READ-SAME', 'refuse': 'READ-REFUSE', 'unmap': 'READ-RACE-UNMAP',
        'late-close': 'READ-LATE-CLOSE', 'late-open': 'READ-LATE-OPEN', 'due': 'READ-RACE-DUE',
        **{k: 'READ-INODE-PUBLISH' for k in ('publish-reuse', 'publish-half', 'publish-grow')}}
ORDER = {**RACES, 'drain': 'READ-DRAIN', 'promise': 'READ-SHORT-PROMISE', 'exec': 'READ-RACE-EXEC'}
ROWS = list(ORDER.values())
FAST_ORDER = {**{k: FAST[k] for k in ('taken', 'same', 'refuse')}, **RACES, **{k: FAST[k] for k in ('unmap', 'late-close', 'late-open', 'due', 'publish-reuse', 'publish-half', 'publish-grow')},
              **{k: ORDER[k] for k in ('drain', 'promise', 'exec')}}
FAST_ROWS = list(dict.fromkeys(FAST_ORDER.values()))  # READ-INODE-PUBLISH has three lines
FORM = {**{k: 'rounds D answered D refused D bad D waits D seq D barred D first H' for k in RACES},
        'drain': 'truncates D longest-us D waits D reads D torn D',
        'promise': 'calls D short D signals D bad-head D bad-rest D past D',
        'exec': 'rounds D ended D waits D last S', 'taken': 'calls D fast D counted S wrong D',
        'same': 'calls D fast D file-pages D buffer-pages D short D wrong D', 'refuse': 'cases D right D first-wrong D refused D counted S',
        'unmap': 'rounds D answered D held D bad D', **{k: 'rounds D late D met D early D other D past D' for k in ('late-close', 'late-open')},
        'due': 'rounds D answered D waits D missed D', 'publish-reuse': 'rounds D same D met D answered D bad D',
        'publish-half': 'rounds D met D none D empty D bad D', 'publish-grow': 'rounds D newest D raised D met D reads D bad D'}
# what the kernel prints when something went wrong (rows.py's `bad_lines`)
SAID = re.compile(r'^(?:PANIC .*|cpus: cpu \d+ stopped.*|.*running on two processors.*|.*did not answer a shootdown.*|'
                  r'user: \S+ pid \d+ killed: (?!SIGKILL|SIGTERM).*)$', re.M)
MET, ROUNDS, DRAINS, READS, CALLS, EXECS, EXEC_MET, SHORTS = 50, 200, 1000, 1000, 4000, 10, 5, 40
TAKES, SAMES, EACH, CASES, TRIED = 10000, 5000, 100, 19, 16
GROWS, GROWS_MET, FRAME = 40, 30, 32


def parse(text, tag):
    """The tag's one line as {name: value}, or None when it is missing, doubled or malformed."""
    form = FORM[tag].replace(' D', r' (\d+)').replace(' S', r' (-?\d+)').replace(' H', r' (0x[0-9a-f]+)')
    got = re.findall(rf'^SMP-READOFF {tag} {form}\r?$', text, re.M)
    if len(got) != 1:
        return None
    return {k: int(v, 0) for k, v in zip(FORM[tag].split()[::2], got[0])}


def evaluate(text, stopped=False, fast=False):
    """{row: reasons}, of the readoff kind or (`fast`) the readfast one. `stopped`: the boot did not reach its halt, or the kernel printed a diagnostic. It belongs to the case
    that was running: the one whose line comes next after the diagnostic (a processor can stop and the boot go on), or the
    first with no line; and to every row when neither says which."""
    order = FAST_ORDER if fast else ORDER
    if fast:
        text = text.replace('SMP-READFAST ', 'SMP-READOFF ')
    out = {r: [] for r in order.values()}
    lines = {k: parse(text, k) for k in order}
    for k, row in order.items():
        v, why = lines[k], out[row]
        if v is None:
            why.append(f'missing, duplicate or malformed {k} line')
            continue
        if k in FAST:
            why += fast_why(k, v)
        elif k in RACES:
            if v['rounds'] != ROUNDS or v['answered'] + v['refused'] != ROUNDS:
                why.append(f"{v['answered']} answered and {v['refused']} refused of {v['rounds']} rounds, {ROUNDS} wanted")
            if v['bad']:
                why.append(f"{v['bad']} answers with bytes that are not the file's (the first {v['first']:#x})")
            met, name = (v['seq'], 'reads that saw the table move') if k == 'dup' else (v['waits'], 'changes that waited')
            if met < MET:
                why.append(f'{met} {name} of {ROUNDS} rounds, {MET} wanted: nothing kept the two apart')
            if fast and k != 'dup' and v['answered'] < MET:
                why.append(f"{v['answered']} of {ROUNDS} reads answered before the lock, {MET} wanted")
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
        after = re.search(r'^SMP-READOFF ([\w-]+) (?:rounds|truncates|calls|cases) ', text[said.end():], re.M) if said else None
        at = order.get(after[1]) if after else next((order[k] for k in order if lines[k] is None), None)
        for row in [at] if at else list(order.values()):
            out[row].append('the boot stopped here' + (f', the kernel saying: {said[0].strip()}' if said else ', or was cut off'))
    return out


def fast_why(k, v):
    why = []
    if k == 'taken':
        if v['calls'] != TAKES or v['fast'] * 100 < TAKES * 99:
            why.append(f"{v['fast']} of {v['calls']} calls answered before the lock, 99 in 100 of {TAKES} wanted")
        if v['counted'] != v['fast']:
            why.append(f"/proc/pax-cpus counted {v['counted']} answered of the {v['fast']}")
    elif k == 'same':
        if v['calls'] != SAMES or v['fast'] * 100 < SAMES * 98:
            why.append(f"{v['fast']} of {v['calls']} calls answered before the lock, 98 in 100 of {SAMES} wanted")
        why += [f'{v[n]} calls {what}, {EACH} wanted' for n, what in (('file-pages', "across two of the file's pages"),
                ('buffer-pages', "across two of the buffer's"), ('short', "past the file's end")) if v[n] < EACH]
    elif k == 'refuse':
        if v['cases'] != CASES or v['right'] != CASES:
            why.append(f"{v['right']} of {v['cases']} cases right, {CASES} wanted (the first wrong: {v['first-wrong']})")
        if v['refused'] < TRIED or v['counted'] != v['refused']:
            why.append(f"/proc/pax-cpus counted {v['counted']} refused of the {v['refused']} tried before the lock, {TRIED} wanted")
    elif k.startswith('late'):
        if v['rounds'] != ROUNDS or v['met'] < MET:
            why.append(f"the first copy shows in {v['met']} of {v['rounds']} rounds, {MET} of {ROUNDS} wanted: not exposed")
        if v['other'] or v['late'] + v['early'] != v['rounds'] - v['other'] or v['met'] > v['late']:
            why.append(f"{v['other']} of {v['rounds']} rounds neither late ({v['late']}) nor over before the change ({v['early']}): a wrong "
                       "answer, or a byte neither the program's nor a file's it had open there")
        if v['past']:
            why.append(f"{v['past']} rounds touched bytes past the length asked")
    elif k == 'due':
        if v['rounds'] != ROUNDS or v['waits'] < MET:
            why.append(f"{v['waits']} changes waited for the reader in {v['rounds']} rounds, {MET} of {ROUNDS} wanted: not exposed")
        if v['missed']:
            why.append(f"{v['missed']} reads of a file that owed an access time left it owing")
    elif k.startswith('publish'):
        want, met = (GROWS, GROWS_MET) if k == 'publish-grow' else (ROUNDS, MET)
        if v['rounds'] != want or v['met'] < met:
            why.append(f"{k}: {v['met']} of {v['rounds']} rounds met, {met} of {want} wanted: not exposed")
        if k == 'publish-grow' and v['raised'] < v['met'] * FRAME:
            why.append(f"{k}: the first number never used rose by {v['raised']} in {v['met']} rounds of {FRAME} or more")
        if v['bad']:
            why.append(f"{k}: {v['bad']} reads with another answer or bytes than the file's there")
    else:
        if v['rounds'] != ROUNDS or v['answered'] < MET:
            why.append(f"{v['answered']} of {v['rounds']} reads answered before the lock, {MET} of {ROUNDS} wanted")
        if v['held'] < MET:
            why.append(f"{v['held']} unmaps waited for the reader, {MET} wanted")
        if v['bad']:
            why.append(f"{v['bad']} rounds with a byte in a page given back")
    if v.get('wrong'):
        why.append(f"{v['wrong']} wrong answers, or bytes touched around the buffer")
    return why


def info(text, row):
    out = []
    for k in (k for k, r in FAST_ORDER.items() if r == row):
        m = re.search(rf'^SMP-READ(?:OFF|FAST) {k} (?:rounds|truncates|calls|cases) .*\d$', text, re.M)
        out.append(m[0] if m else f'no {k} line')
    return '; '.join(out)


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


def fast_fixture(**edit):
    """The readfast kind's transcript."""
    lines = {'taken': 'calls 10000 fast 10000 counted 10000 wrong 0', 'same': 'calls 5000 fast 4975 file-pages 2400 buffer-pages 2500 short 540 wrong 0',
             'refuse': 'cases 19 right 19 first-wrong 0 refused 16 counted 16', 'unmap': 'rounds 200 answered 200 held 200 bad 0',
             'late-close': 'rounds 200 late 200 met 200 early 0 other 0 past 0', 'late-open': 'rounds 200 late 200 met 200 early 0 other 0 past 0',
             'due': 'rounds 200 answered 100 waits 100 missed 0', 'publish-reuse': 'rounds 200 same 200 met 200 answered 200 bad 0',
             'publish-half': 'rounds 200 met 200 none 0 empty 200 bad 0', 'publish-grow': 'rounds 40 newest 40 raised 1400 met 40 reads 90000 bad 0'}
    base = fixture(**{k: v for k, v in edit.items() if k not in lines})
    for k, (old, new) in edit.items():
        if k in lines:
            assert old in lines[k], (k, old)
            lines[k] = lines[k].replace(old, new, 1)
    out = ''.join(f'SMP-READOFF {k} {lines[k]}\n' for k in ('taken', 'same', 'refuse')) + base
    return out.replace('SMP-READOFF drain', ''.join(f'SMP-READOFF {k} {lines[k]}\n' for k in list(lines)[3:]) + 'SMP-READOFF drain').replace('READOFF', 'READFAST')


def never():
    """What a kernel that answers no read before the lock prints for the readfast kind: right bytes, and no race met."""
    return fast_fixture(taken=('fast 10000 counted 10000', 'fast 0 counted -1'), refuse=('refused 16 counted 16', 'refused 0 counted -1'), same=('fast 4975', 'fast 0'), unmap=('answered 200 held 200', 'answered 0 held 0'),
                        due=('answered 100 waits 100', 'answered 0 waits 0'), **{'publish-reuse': ('met 200 answered 200', 'met 0 answered 0'),
                        'publish-half': ('met 200', 'met 0'), 'publish-grow': ('met 40 reads 90000', 'met 0 reads 0')},
                        **{k: ('late 200 met 200 early 0', 'late 200 met 0 early 0') for k in ('late-close', 'late-open')},
                        **{k: ('answered 200 refused 0 bad 0 waits 196', 'answered 0 refused 200 bad 0 waits 0') for k in RACES if k != 'dup'},
                        dup=('answered 5 refused 195 bad 0 waits 0 seq 195', 'answered 0 refused 200 bad 0 waits 0 seq 0'),
                        drain=('waits 400 reads 90000', 'waits 0 reads 0'), exec=('waits 10', 'waits 0'))


NEVER_GREEN = {'READ-SHORT-PROMISE'}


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
    cases = [(*c, False) for c in cases]
    cases += [('fast: green', fast_fixture(), False, set(), True),
              ('fast: no read answered before the lock', never(), False, set(FAST_ROWS) - NEVER_GREEN, True),
              ('fast: stopped in unmap', fast_fixture()[:fast_fixture().index('SMP-READFAST unmap')], True,
               {'READ-RACE-UNMAP', 'READ-LATE-CLOSE', 'READ-LATE-OPEN', 'READ-RACE-DUE', 'READ-INODE-PUBLISH', 'READ-DRAIN', 'READ-SHORT-PROMISE', 'READ-RACE-EXEC'}, True),
              ('fast: a processor stopped in refuse', fast_fixture().replace('SMP-READFAST refuse', STOPPED + 'SMP-READFAST refuse'), True,
               {'READ-REFUSE'}, True),
              ('fast: a race answered too seldom', fast_fixture(trunc=('answered 200 refused 0', 'answered 49 refused 151')), False,
               {'READ-RACE-TRUNC'}, True),
              ('fast: some calls over before the change', fast_fixture(**{'late-open': ('late 200 met 200 early 0', 'late 180 met 180 early 20')}),
               False, set(), True),
              ("fast: the other kind's lines", fixture(), False, {FAST[k] for k in FAST}, True)]
    for k, old, new in (('taken', 'fast 10000 counted 10000', 'fast 9899 counted 9899'), ('taken', 'counted 10000', 'counted 9999'),
                        ('refuse', 'counted 16', 'counted 15'), ('refuse', 'refused 16 counted 16', 'refused 15 counted 15'), ('taken', 'wrong 0', 'wrong 1'), ('taken', 'calls 10000', 'calls 9999'),
                        ('same', 'fast 4975', 'fast 4899'), ('same', 'wrong 0', 'wrong 1'), ('same', 'file-pages 2400', 'file-pages 99'),
                        ('same', 'buffer-pages 2500', 'buffer-pages 99'), ('same', 'short 540', 'short 99'),
                        ('refuse', 'right 19 first-wrong 0', 'right 18 first-wrong 17'), ('refuse', 'cases 19 right 19', 'cases 18 right 18'),
                        ('unmap', 'held 200', 'held 49'), ('unmap', 'bad 0', 'bad 1'), ('unmap', 'answered 200', 'answered 49'), ('late-close', 'met 200', 'met 49'), ('late-close', 'late 200 met 200 early 0 other 0', 'late 199 met 199 early 0 other 1'),
                        ('late-open', 'past 0', 'past 1'), ('late-open', 'late 200 met 200 early 0', 'late 199 met 199 early 0'),
                        ('late-open', 'late 200 met 200 early 0', 'late 49 met 49 early 151'),
                        ('due', 'missed 0', 'missed 1'), ('due', 'waits 100', 'waits 49'), ('due', 'rounds 200', 'rounds 199'),
                        ('publish-reuse', 'met 200', 'met 49'), ('publish-reuse', 'bad 0', 'bad 1'), ('publish-half', 'met 200', 'met 49'),
                        ('publish-half', 'bad 0', 'bad 1'), ('publish-grow', 'met 40', 'met 29'), ('publish-grow', 'bad 0', 'bad 1'),
                        ('publish-grow', 'raised 1400', 'raised 1279'), ('publish-grow', 'rounds 40', 'rounds 39')):
        cases.append((f'fast: {k}: {new}', fast_fixture(**{k: (old, new)}), False, {FAST[k]}, True))
    bad = []
    for name, text, stopped, want, fast in cases:
        got = {r for r, why in evaluate(text, stopped, fast).items() if why}
        if got != want:
            bad.append(f'{name}: red {sorted(got)}, want {sorted(want)}')
    print(f'{"FAIL" if bad else "PASS"} READOFF-RUNTIME-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases'
          + ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] != ['--selftest']:
        sys.exit('usage: readoff-runtime.py --selftest')
    sys.exit(selftest())
