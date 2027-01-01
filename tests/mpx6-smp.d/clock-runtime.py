#!/usr/bin/env python3
"""The clock answer's guest rows, from the probe's SMP-CLOCK lines (tests/mpx6-smp.d/clock-probe.h). `other` is a
window's takes of the kernel lock in the clock calls' class (/proc/pax-held), `answers` its fast answers less its fast
wakes (/proc/pax-cpus): the clock calls answered before the lock. Every guest case carries a control, 64 calls into an
aligned private page, which must be answered before the lock: a kernel without the clock answer is red there first.
CLOCK-FAST-TAKEN   160,000 calls (each clock 0-11, time with and without a pointer, gettimeofday with tv and with tv
                   and tz), none failed: the lock taken for at most 1% of them, at least 99% answered before it
CLOCK-FAST-FORKED  the same from the main thread of a forked and exec'd process (the shape of every compiler process:
                   its trace record holds its parent's id and its exec's thread id): 20,000 calls into a private page,
                   none failed, none refused for a trace word, at least 99% answered before the lock, the lock taken for
                   at most 1%; its parent the probe (pid 1) and its status 0
CLOCK-FAST-AGREE   for each clock, 1,000 triples fast, locked (across a page boundary), fast: none failed, each in order,
                   each reading the same residue modulo a tick (0 for the tick clocks, the epoch's for the wall clocks);
                   gettimeofday and time (fast and locked) inside the REALTIME reads around them, the wall clock's offset
                   from the monotonic one one residue and within one tick; the window's locked reads each took the
                   lock, its fast reads at most 1% did, and at least 99% were answered
CLOCK-FAST-BACKED  an untouched MAP_NORESERVE page: the first round's 64 calls each backed and written the locked way
                   (each took the lock, none answered before it), the second round's answered before it
CLOCK-FAST-COW     a private file mapping's pages, read first: the first round written the locked way and the file
                   unchanged, the second round (the pages now the process's own) answered before the lock, the file
                   still unchanged
CLOCK-FAST-FILE    a shared file mapping's pages (both rounds) and a shared anonymous one: written the locked way every
                   time, the file showing each value
CLOCK-FAST-CROSS   a target across a page boundary, the next page mapped (written, the locked way) and not (-EFAULT, the
                   first page unchanged, the locked way)
CLOCK-FAST-REFUSE  NULL, the kernel half, a read-only page, a PROT_NONE page, clocks 12, 0x7fffffff and -1, gettimeofday's
                   tz and time's tloc read-only: the locked path's errno each time, the watched page unchanged
CLOCK-FAST-MONO    readers of REALTIME and MONOTONIC against two shared high waters, a third of them the locked way: no
                   reading under the high water loaded before its call, none failed, at least 100,000; every one of at
                   least 100 wall-clock sets refused, the wall clock's offset unmoved (within a tick); at least half the
                   fast readers' calls answered before the lock. The step runs until its floors are met: its 20 s bound
                   met first is red by name
CLOCK-FAST-UNMAP   (2 or more processors) A's answers into P each 0 or -EFAULT; every fresh Q zero when first read and
                   its fill unchanged through B's watch (no store into a freed frame); B's maps as asked; exposure: 1,000
                   rounds, 100 -EFAULTs and 100,000 answers before the lock, the step running until they are met: its
                   20 s bound red by name on a timed run. The step runs on until its floors are met, a whole second
                   makes no round (a stalled round: red on every accelerator), or its 120 s cap (red by name); it says
                   when its floors were met (`floors-ms`) and each whole second's rounds (`unmap-persec`). Where the
                   run's timed bounds are printed, not gated (TCG, or more processors than host CPUs), floors met past
                   the 20 s bound are printed with the seconds' rounds, not red; every floor is still required. An
                   older probe's line (no `floors-ms`, stopped at its 20 s bound) is read by its `bound` alone
USER-NUMBER-EDGE   (number-probe.h) `fstat` into every place around a page end, and a signal mask read and written there: the
                   answer as in a plain buffer, -EFAULT and nothing written where the next page is gone or read-only,
                   and no byte beside the buffer changed
USER-NUMBER-RACE   (2 or more processors) `fstat` into a page that another thread unmaps and maps, or makes read-only and
                   writable: 0 or -EFAULT each time, no number half written, no other byte of the page changed, and the
                   race met: 500 rounds, 500 answers, 50 refusals
A missing, duplicate or malformed line is red by name; missing never counts as zero."""
import re
import sys

ROWS = ('CLOCK-FAST-TAKEN', 'CLOCK-FAST-FORKED', 'CLOCK-FAST-AGREE', 'CLOCK-FAST-BACKED', 'CLOCK-FAST-COW', 'CLOCK-FAST-FILE',
        'CLOCK-FAST-CROSS', 'CLOCK-FAST-REFUSE', 'CLOCK-FAST-MONO', 'CLOCK-FAST-UNMAP', 'USER-NUMBER-EDGE', 'USER-NUMBER-RACE')
EDGES = {'whole': 9, 'cross': 143, 'read-only': 143, 'gone': 143, 'mask': 14, 'small': 26}  # number-probe.h's cases and their calls
RACE_ROUNDS, RACE_ZERO, RACE_EFAULT = 500, 500, 50  # number-probe.h's floors
NS = 10_000_000  # kernel/timer's PERIOD_NS
CASES = {
    'CLOCK-FAST-BACKED': ('backed-1', 'backed-2'),
    'CLOCK-FAST-COW': ('cow-1', 'cow-2'),
    'CLOCK-FAST-FILE': ('file-1', 'file-2', 'shmem'),
    'CLOCK-FAST-CROSS': ('cross-mapped', 'cross-unmapped'),
    'CLOCK-FAST-REFUSE': ('null', 'kernel-half', 'read-only', 'prot-none', 'clock-12', 'clock-7fffffff', 'clock-minus-1',
                          'tod-tz-read-only', 'time-read-only'),
}
FAST = {'backed-2', 'cow-2'}  # the cases whose calls the answer takes; every other case's go the locked way
BOUND_S = 20  # clock-probe.h's CL_BOUND_S
UNMAP_CAP_S = 120  # clock-probe.h's CL_UNMAP_CAP_S: where an unmap step that keeps making rounds stops
UNMAP_ROUNDS, UNMAP_EFAULTS, UNMAP_ANSWERS = 1000, 100, 100000  # clock-probe.h's unmap floors
FORKED_CALLS = 20000  # clock-probe.h's CL_FORKED_CALLS
NUM = r'(-?\d+|-)'


def kv(rest):
    """`key value` pairs of a line's tail, values as ints (None for `-`)."""
    toks = rest.split()
    out = {}
    for k, v in zip(toks[0::2], toks[1::2]):
        out[k] = None if v == '-' else int(v, 16) if k == 'stray-value' else int(v)
    return out


def lines(text, head):
    return re.findall(rf'^SMP-CLOCK {head}(.*)$', text, re.M)


def one(text, head, why, what):
    got = lines(text, head)
    if len(got) != 1:
        why.append(f'{"missing" if not got else "duplicate"} {what} line')
        return None
    try:
        return kv(got[0])
    except ValueError:
        why.append(f'malformed {what} line: {got[0]}')
        return None


def need(d, keys, why, what):
    missing = [k for k in keys if k not in d or d[k] is None]
    if missing:
        why.append(f'{what}: no reading of {", ".join(missing)}')
        return False
    return True


def control(d, name, why):
    if not need(d, ('control-bad', 'control-other', 'control-answers'), why, f'{name}\'s control'):
        return
    if d['control-bad']:
        why.append(f'{name}\'s control: {d["control-bad"]} of 64 calls failed')
    if d['control-answers'] < 63:
        why.append(f'{name}\'s control: 64 calls into a private page answered {d["control-answers"]} times before the lock')
    if d['control-other'] > 1:
        why.append(f'{name}\'s control: 64 calls into a private page took the kernel lock {d["control-other"]} times')


def case(text, name, why):
    got = re.findall(rf'^SMP-CLOCK case {re.escape(name)} (.*)$', text, re.M)
    if len(got) != 1:
        why.append(f'{"missing" if not got else "duplicate"} case {name} line')
        return
    if got[0].startswith('unmapped'):
        why.append(f'case {name}: its mapping failed ({got[0]})')
        return
    d = kv(got[0])
    if not need(d, ('calls', 'ok', 'other', 'answers'), why, f'case {name}'):
        return
    n = d['calls']
    if d['ok'] != n:
        why.append(f'case {name}: {n - d["ok"]} of {n} calls not answered as the locked path answers')
    if name in FAST:
        if d['answers'] < n * 99 // 100:
            why.append(f'case {name}: answered {d["answers"]} of {n} calls before the lock')
        if d['other'] > n // 100 + 1:
            why.append(f'case {name}: took the kernel lock {d["other"]} times over {n} calls')
    else:
        if d['other'] < n:
            why.append(f'case {name}: took the kernel lock {d["other"]} times over {n} calls, each must')
        if d['answers'] > n // 100:
            why.append(f'case {name}: answered {d["answers"]} of {n} calls before the lock, none may be')
    if 'file-changed' in d and d['file-changed']:
        why.append(f'case {name}: a clock answer wrote through a private file mapping into its file '
                   f'({d["file-changed"]} pages changed)')
    if 'file-shows' in d and d['file-shows'] != n:
        why.append(f'case {name}: the file shows {d["file-shows"]} of {n} values written through its shared mapping')
    if 'unchanged' in d and d['unchanged'] != 1:
        why.append(f'case {name}: the watched page changed')
    control(d, f'case {name}', why)


def persec(text, why):
    """The unmap step's rounds in each whole second (`SMP-CLOCK unmap-persec R1 R2 ...`), or None without the line; a
    duplicate or malformed line is red by name."""
    got = lines(text, 'unmap-persec')
    if not got:
        return None
    try:
        if len(got) != 1:
            raise ValueError
        return [int(x) for x in got[0].split()]
    except ValueError:
        why.append(f'malformed or duplicate unmap-persec line: {got[0]}')
        return None


def floors_ms(u):
    """When the unmap step's floors were met (ms), or None. The probe says it (`floors-ms`, `-` while unmet); an older
    probe stopped at its floors or at its 20 s bound and said only `bound`."""
    if 'floors-ms' in u:
        return u['floors-ms']
    return None if u['bound'] else u['elapsed-ms']


def printed(text, n_cpus, untimed=''):
    """The readings printed, not gated, on a green row: {row: [text]}."""
    if n_cpus < 2 or not untimed:
        return {}
    if evaluate(text, n_cpus, untimed).get('CLOCK-FAST-UNMAP'):
        return {}
    u = kv(lines(text, 'unmap ')[0])
    fm, ps = floors_ms(u), persec(text, [])
    if 'floors-ms' not in u or fm is None or fm <= BOUND_S * 1000:
        return {}
    return {'CLOCK-FAST-UNMAP': [
        f'printed, not gated: its floors met at {fm} ms, past its {BOUND_S} s bound, every second making rounds '
        f'({" ".join(map(str, ps))} a second); {u["rounds"]} rounds, {u["a-efault"]} reads of P unmapped, '
        f'{u["answers"]} answers ({untimed})']}


def numbers(text, n_cpus, out):
    w = out['USER-NUMBER-EDGE']
    for name, calls in EDGES.items():
        got = re.findall(rf'^SMP-NUMBER edge {name} (.*)$', text, re.M)
        d = kv(got[0]) if len(got) == 1 else {}
        if not need(d, ('calls', 'bad-answers', 'bad-bytes', 'beside-changed'), w, f'edge {name}'):
            continue
        if d['calls'] != calls:
            w.append(f'edge {name}: {d["calls"]} calls, {calls} wanted')
        for k, what in (('bad-answers', 'wrong answers'), ('bad-bytes', 'wrong bytes in the buffer'), ('beside-changed', 'bytes changed beside it')):
            if d[k]:
                w.append(f'edge {name}: {d[k]} {what}')
    w = out['USER-NUMBER-RACE']
    if n_cpus < 2:
        if not re.search(r'^SMP-NUMBER race not-asked one processor$', text, re.M):
            w.append('no `race not-asked` line at one processor')
        else:
            out['USER-NUMBER-RACE'] = None
        return
    got = re.findall(r'^SMP-NUMBER race (.*)$', text, re.M)
    d = kv(got[0]) if len(got) == 1 else {}
    if not need(d, ('rounds', 'zero', 'efault', 'other', 'torn', 'outside', 'part', 'b-bad', 'bound'), w, 'race'):
        return
    for k, what in (('other', 'answers neither 0 nor -EFAULT'), ('torn', 'numbers half written'), ('outside', 'bytes changed beside the buffer'),
                    ('b-bad', 'maps or protections refused')):
        if d[k]:
            w.append(f'race: {d[k]} {what}')
    if d['bound'] or d['rounds'] < RACE_ROUNDS or d['zero'] < RACE_ZERO or d['efault'] < RACE_EFAULT:
        w.append(f'race not met: {d["rounds"]} rounds of {RACE_ROUNDS}, {d["zero"]} answers of {RACE_ZERO}, {d["efault"]} refusals of {RACE_EFAULT}')


def number_info(text, row):
    return '; '.join(re.findall(r'^SMP-NUMBER (' + ('edge' if row.endswith('EDGE') else 'race') + r' .*)$', text, re.M)) or 'no line'


def evaluate(text, n_cpus, untimed=''):
    out = {r: [] for r in ROWS}
    if not re.search(r'^SMP-CLOCK done$', text, re.M):
        for r in ROWS:
            out[r].append('no `SMP-CLOCK done` line: the step did not finish')
    w = out['CLOCK-FAST-TAKEN']
    d = one(text, 'taken ', w, 'taken')
    if d and need(d, ('calls', 'bad', 'other', 'answers'), w, 'taken'):
        if d['calls'] != 160000:
            w.append(f'{d["calls"]} calls, want 160000')
        if d['bad']:
            w.append(f'{d["bad"]} calls failed')
        if d['other'] > d['calls'] // 100:
            w.append(f'took the kernel lock {d["other"]} times over {d["calls"]} clock calls')
        if d['answers'] < d['calls'] * 99 // 100:
            w.append(f'answered {d["answers"]} of {d["calls"]} clock calls before the lock')
    w = out['CLOCK-FAST-FORKED']
    f = one(text, 'forked ', w, 'forked')
    if f and need(f, ('calls', 'bad', 'other', 'answers', 'trace', 'ppid'), w, 'forked'):
        n = f['calls']
        if n != FORKED_CALLS:
            w.append(f'{n} calls, want {FORKED_CALLS}')
        if f['bad']:
            w.append(f'{f["bad"]} calls failed')
        if f['trace']:
            w.append(f'{f["trace"]} of {n} calls refused for a trace word in a forked and exec\'d process\'s main thread')
        if f['answers'] < n * 99 // 100:
            w.append(f'a forked and exec\'d process\'s main thread: answered {f["answers"]} of {n} clock calls before the lock')
        if f['other'] > n // 100:
            w.append(f'a forked and exec\'d process\'s main thread: took the kernel lock {f["other"]} times over {n} clock calls')
        if f['ppid'] != 1:
            w.append(f'not forced: the caller\'s parent is {f["ppid"]}, not the probe (pid 1)')
    st = one(text, 'forked-status ', w, 'forked-status')
    if st is not None and lines(text, 'forked-status ')[0].strip() != '0':
        w.append(f'the forked child\'s status {lines(text, "forked-status ")[0].strip()}, want 0')
    w = out['CLOCK-FAST-AGREE']
    clocks = lines(text, 'agree clock ')
    if len(clocks) != 12:
        w.append(f'{len(clocks)} clock lines, want 12')
    seen = set()
    for rest in clocks:
        c = kv('clock ' + rest)
        if not need(c, ('clock', 'triples', 'bad', 'order', 'resid'), w, 'a clock line'):
            continue
        seen.add(c['clock'])
        if c['triples'] != 1000:
            w.append(f'clock {c["clock"]}: {c["triples"]} triples, want 1000')
        for k, what in (('bad', 'failed or out of range'), ('order', 'out of order'),
                        ('resid', 'not whole ticks apart (a residue modulo a tick unlike the others)')):
            if c[k]:
                w.append(f'clock {c["clock"]}: {c[k]} triples {what}')
    if len(clocks) == 12 and seen != set(range(12)):
        w.append(f'clocks {sorted(set(range(12)) - seen)} not read')
    t = one(text, 'agree tod ', w, 'agree tod')
    if t and need(t, ('rounds', 'bad', 'order', 'epoch-min', 'epoch-max', 'epoch-resid-varies'), w, 'agree tod'):
        if t['rounds'] != 1000:
            w.append(f'{t["rounds"]} tod rounds, want 1000')
        if t['bad']:
            w.append(f'{t["bad"]} tod rounds failed or out of range')
        if t['order']:
            w.append(f'{t["order"]} tod rounds where gettimeofday or time lay outside the REALTIME reads around them')
        if t['epoch-resid-varies'] or t['epoch-max'] - t['epoch-min'] > NS:
            w.append(f'the wall clock\'s offset from the monotonic one moved: {t["epoch-min"]} to {t["epoch-max"]}, '
                     f'{t["epoch-resid-varies"]} residues apart')
    win = one(text, 'agree window ', w, 'agree window')
    if win and need(win, ('fast', 'locked', 'other', 'answers'), w, 'agree window'):
        if win['other'] < win['locked']:
            w.append(f'the window\'s {win["locked"]} locked reads took the kernel lock {win["other"]} times')
        if win['other'] > win['locked'] + win['fast'] // 100:
            w.append(f'the window\'s {win["fast"]} fast reads took the kernel lock {win["other"] - win["locked"]} times')
        if win['answers'] < win['fast'] * 99 // 100:
            w.append(f'answered {win["answers"]} of {win["fast"]} fast reads before the lock')
    for row, names in CASES.items():
        for name in names:
            case(text, name, out[row])
    w = out['CLOCK-FAST-MONO']
    m = one(text, 'mono ', w, 'mono')
    keys = ('threads', 'locked', 'reads', 'fast-reads', 'back', 'bad', 'sets', 'refused', 'answered', 'lastrc',
            'epoch-before', 'epoch-after', 'elapsed-ms', 'bound', 'other', 'answers')
    if m and need(m, keys, w, 'mono'):
        if m['bound']:
            w.append(f'met its {BOUND_S} s bound before its floors ({m["sets"]} sets of 100, {m["reads"]} readings of '
                     f'100000, in {m["elapsed-ms"]} ms)')
        if m['back']:
            w.append(f'{m["back"]} readings went back against the high water loaded before their call')
        if m['bad']:
            w.append(f'{m["bad"]} reads failed or out of range')
        if m['reads'] < 100000:
            w.append(f'{m["reads"]} readings, want at least 100000')
        if m['sets'] < 100:
            w.append(f'{m["sets"]} wall-clock sets, want at least 100')
        if m['answered']:
            w.append(f'a wall-clock set was answered 0 ({m["answered"]} of {m["sets"]})')
        if m['refused'] != m['sets'] or m['lastrc'] not in (-95, -1):
            w.append(f'wall-clock sets refused {m["refused"]} of {m["sets"]}, the last by {m["lastrc"]} '
                     f'(want every one, -EOPNOTSUPP or -EPERM)')
        if abs(m['epoch-after'] - m['epoch-before']) > NS:
            w.append(f'the wall clock moved: offset {m["epoch-before"]} before, {m["epoch-after"]} after')
        if m['answers'] < m['fast-reads'] // 2:
            w.append(f'answered {m["answers"]} of {m["fast-reads"]} fast-shaped reads before the lock')
    numbers(text, n_cpus, out)
    w = out['CLOCK-FAST-UNMAP']
    if n_cpus < 2:
        if not re.search(r'^SMP-CLOCK unmap not-asked one processor$', text, re.M):
            w.append('no `unmap not-asked` line at one processor')
        else:
            out['CLOCK-FAST-UNMAP'] = None
    else:
        u = one(text, 'unmap ', w, 'unmap')
        ps = persec(text, w)
        keys = ('pairs', 'rounds', 'stray', 'stray-at', 'dirty', 'a-ok', 'a-efault', 'a-other', 'b-bad', 'elapsed-ms',
                'bound', 'other', 'answers')
        if u and need(u, keys, w, 'unmap'):
            fm = floors_ms(u)
            if ps is not None:
                stalled = [k + 1 for k, r in enumerate(ps) if r == 0]
                if stalled:
                    w.append(f'a round stalled: no round in second {", ".join(map(str, stalled))} of {len(ps)} '
                             f'({" ".join(map(str, ps))} a second)')
                if sum(ps) > u['rounds']:
                    w.append(f'{sum(ps)} rounds in its whole seconds, more than its {u["rounds"]}')
            floors = (f'{u["rounds"]} rounds of {UNMAP_ROUNDS}, {u["a-efault"]} reads of P unmapped of {UNMAP_EFAULTS}, '
                      f'{u["answers"]} answers of {UNMAP_ANSWERS}, in {u["elapsed-ms"]} ms')
            if u['bound']:
                cap = UNMAP_CAP_S if 'floors-ms' in u else BOUND_S
                w.append(f'met its {cap} s {"cap" if "floors-ms" in u else "bound"} before its floors ({floors})')
            elif 'floors-ms' in u and fm is not None and fm > BOUND_S * 1000:
                if not untimed:
                    w.append(f'met its floors at {fm} ms, past its {BOUND_S} s bound on a timed run ({floors})')
                elif ps is None:
                    w.append(f'met its floors at {fm} ms, past its {BOUND_S} s bound, with no per-second rounds to show '
                             f'its progress')
            if u['stray']:
                w.append(f'a store landed in a fresh page after its fill, a store into a freed frame: {u["stray"]} '
                         f'rounds (one read {u.get("stray-value", 0):#x} at byte {u["stray-at"]})')
            if u['dirty']:
                w.append(f'{u["dirty"]} fresh pages not zero when first read')
            if u['a-other']:
                w.append(f'{u["a-other"]} answers neither 0 nor -EFAULT')
            if u['b-bad']:
                w.append(f'{u["b-bad"]} maps not placed as asked')
            if u['rounds'] < UNMAP_ROUNDS:
                w.append(f'not forced: {u["rounds"]} rounds, want {UNMAP_ROUNDS}')
            if u['a-efault'] < 100:
                w.append(f'not forced: {u["a-efault"]} reads met the page unmapped, want 100')
            if u['answers'] < 100000:
                w.append(f'not forced: {u["answers"]} reads answered before the lock, want 100000')
    return out


def info(text):
    t = lines(text, 'taken ')
    m = lines(text, 'mono ')
    u = lines(text, 'unmap ')
    ps = lines(text, 'unmap-persec')
    return (f'taken{t[0] if t else " -"}; mono{m[0] if m else " -"}; unmap {u[0].strip() if u else "-"}; '
            f'unmap-persec{ps[0] if ps else " -"}')


# --- the self-test ---------------------------------------------------------------------------------------------------
def fixture(n_cpus=4, **edit):
    ctl = ' control-bad 0 control-other 0 control-answers 64'
    out = ['SMP-CLOCK taken calls 160000 bad 0 other 3 answers 159990',
           'SMP-CLOCK forked calls 20000 bad 0 other 1 answers 20000 trace 0 ppid 1', 'SMP-CLOCK forked-status 0']
    for c in range(12):
        out.append(f'SMP-CLOCK agree clock {c} triples 1000 bad 0 order 0 resid 0 jumps 0 maxk 1')
    out.append('SMP-CLOCK agree tod rounds 1000 bad 0 order 0 epoch-min 1766400000000000000 '
               'epoch-max 1766400000010000000 epoch-resid-varies 0')
    out.append('SMP-CLOCK agree window fast 29000 locked 14000 other 14002 answers 28999')
    for name in ('backed-1', 'backed-2', 'cow-1', 'cow-2', 'file-1', 'file-2', 'shmem', 'cross-mapped', 'cross-unmapped'):
        n = 200 if name.startswith('cross') else 64
        fast = name in FAST
        extra = (' file-changed 0' if name.startswith('cow') else ' file-shows 64' if name.startswith('file') else
                 ' unchanged 1' if name == 'cross-unmapped' else '')
        out.append(f'SMP-CLOCK case {name} calls {n} ok {n} other {0 if fast else n} answers {n if fast else 0}{extra}{ctl}')
    for name in CASES['CLOCK-FAST-REFUSE']:
        out.append(f'SMP-CLOCK case {name} calls 100 ok 100 other 100 answers 0 unchanged 1{ctl}')
    out.append('SMP-CLOCK mono threads 8 locked 2 reads 4000000 fast-reads 3000000 back 0 bad 0 sets 3900 refused 3900 '
               'answered 0 lastrc -95 epoch-before 1766400000000000000 epoch-after 1766400000000000000 elapsed-ms 2004 '
               'bound 0 other 900000 answers 2999000')
    if n_cpus >= 2:
        out.append('SMP-CLOCK unmap pairs 2 rounds 9000 stray 0 stray-value 0 stray-at 0 dirty 0 a-ok 2000000 '
                   'a-efault 400000 a-other 0 b-bad 0 floors-ms 2010 elapsed-ms 2010 bound 0 other 400000 answers 2000000')
        out.append('SMP-CLOCK unmap-persec 4400 4550')
    else:
        out.append('SMP-CLOCK unmap not-asked one processor')
    for name, calls in EDGES.items():
        out.append(f'SMP-NUMBER edge {name} calls {calls} bad-answers 0 bad-bytes 0 beside-changed 0')
    out.append('SMP-NUMBER race rounds 812 calls 40000 zero 21000 efault 19000 other 0 torn 0 outside 0 part 31 b-bad 0 bound 0'
               if n_cpus >= 2 else 'SMP-NUMBER race not-asked one processor')
    out.append('SMP-CLOCK done')
    text = '\n'.join(out) + '\n'
    for old, new in edit.values():
        assert old in text, old
        text = text.replace(old, new, 1)
    return text


def parent_fixture():
    """The parent's shape: every clock call takes the lock, nothing is answered before it."""
    text = fixture()
    text = re.sub(r'answers \d+', 'answers 0', text)
    text = re.sub(r'control-answers \d+', 'control-answers 0', text)
    text = re.sub(r'control-other \d+', 'control-other 64', text)
    text = text.replace('taken calls 160000 bad 0 other 3', 'taken calls 160000 bad 0 other 160004')
    text = text.replace('forked calls 20000 bad 0 other 1', 'forked calls 20000 bad 0 other 20002')
    text = text.replace('other 14002 answers 0', 'other 43001 answers 0')
    text = re.sub(r'(case (?:backed-2|cow-2) calls 64 ok 64) other 0', r'\1 other 64', text)
    text = text.replace('floors-ms 2010 elapsed-ms 2010 bound 0', 'floors-ms - elapsed-ms 120000 bound 1')  # unmap's answers floor never met
    return text


# a slow untimed host's shape (16 processors under TCG on 4 host CPUs, run 51651172106's rate, about 19 rounds and
# 4,100 answers a second): the probe runs on past the 20 s bound until its floors are met, here at 53.2 s, every
# second making rounds
PS19 = 'unmap-persec ' + ' '.join(['19'] * 53)
SLOW = dict(a=('rounds 9000', 'rounds 1012'), b=('a-efault 400000', 'a-efault 5840'), c=('answers 2000000', 'answers 219500'),
            d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'floors-ms 53210 elapsed-ms 53210 bound 0'),
            e=('unmap-persec 4400 4550', PS19))
UNTIMED = 'timed bounds printed, not gated: tcg'
# an older probe's lines, which stopped at its 20 s bound and printed no floors-ms: run 51651172106 (red, the rounds
# and the answers short) and run 51651163096 (its floors met at the bound's last read)
OLD_SHORT = dict(a=('rounds 9000', 'rounds 381'), b=('a-efault 400000', 'a-efault 2198'), c=('answers 2000000', 'answers 86087'),
                 d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'elapsed-ms 20820 bound 1'),
                 e=('unmap-persec 4400 4550', 'unmap-persec 18 20 20 16 15 17 17 29 20 12 26 15 19 17 23 11 15 20 13 19'))
OLD_MET = dict(a=('rounds 9000', 'rounds 1025'), b=('a-efault 400000', 'a-efault 22702'), c=('answers 2000000', 'answers 717100'),
               d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'elapsed-ms 20257 bound 0'),
               e=('unmap-persec 4400 4550', 'unmap-persec 36 36 53 49 53 56 53 52 51 52 59 59 41 55 45 51 56 51 54'))


def slow(**more):
    return fixture(**{**SLOW, **more})


def selftest():
    cases = [
        ('green', fixture(), set()),
        ('green at one processor', fixture(1), {'CLOCK-FAST-UNMAP'} - {'CLOCK-FAST-UNMAP'}),
        ('the parent: every row of the clock answer red by its exposure', parent_fixture(), {r for r in ROWS if r.startswith('CLOCK')}),
        ('edge: bytes past the page end lost', fixture(a=('edge cross calls 143 bad-answers 0 bad-bytes 0', 'edge cross calls 143 bad-answers 0 bad-bytes 900')), {'USER-NUMBER-EDGE'}),
        ('edge: a refused buffer written', fixture(a=('edge gone calls 143 bad-answers 0 bad-bytes 0', 'edge gone calls 143 bad-answers 0 bad-bytes 8')), {'USER-NUMBER-EDGE'}),
        ('edge: a neighbor written', fixture(a=('edge whole calls 9 bad-answers 0 bad-bytes 0 beside-changed 0', 'edge whole calls 9 bad-answers 0 bad-bytes 0 beside-changed 4')), {'USER-NUMBER-EDGE'}),
        ('edge: a case missing', fixture(a=('SMP-NUMBER edge mask', 'SMP-NUMBER edges mask')), {'USER-NUMBER-EDGE'}),
        ('race: a number half written', fixture(a=('torn 0', 'torn 1')), {'USER-NUMBER-RACE'}),
        ('race: a byte beside the buffer', fixture(a=('outside 0', 'outside 2')), {'USER-NUMBER-RACE'}),
        ('race: another answer', fixture(a=('efault 19000 other 0', 'efault 19000 other 1')), {'USER-NUMBER-RACE'}),
        ('race: not met', fixture(a=('efault 19000', 'efault 3')), {'USER-NUMBER-RACE'}),
        ('taken: the lock taken', fixture(a=('other 3 answers 159990', 'other 160000 answers 159990')), {'CLOCK-FAST-TAKEN'}),
        ('taken: few answered', fixture(a=('other 3 answers 159990', 'other 3 answers 100')), {'CLOCK-FAST-TAKEN'}),
        ('taken: a call failed', fixture(a=('taken calls 160000 bad 0', 'taken calls 160000 bad 2')), {'CLOCK-FAST-TAKEN'}),
        ('forked: every call refused for a trace word (the trace-any control)', fixture(a=(
            'forked calls 20000 bad 0 other 1 answers 20000 trace 0', 'forked calls 20000 bad 0 other 20001 answers 0 trace 20000')),
         {'CLOCK-FAST-FORKED'}),
        ('forked: a few refused for a trace word', fixture(a=('answers 20000 trace 0', 'answers 19990 trace 10')), {'CLOCK-FAST-FORKED'}),
        ('forked: few answered', fixture(a=('other 1 answers 20000 trace 0', 'other 1 answers 9000 trace 0')), {'CLOCK-FAST-FORKED'}),
        ('forked: the lock taken', fixture(a=('forked calls 20000 bad 0 other 1', 'forked calls 20000 bad 0 other 900')), {'CLOCK-FAST-FORKED'}),
        ('forked: not the probe\'s child', fixture(a=('trace 0 ppid 1', 'trace 0 ppid 0')), {'CLOCK-FAST-FORKED'}),
        ('forked: the child failed', fixture(a=('SMP-CLOCK forked-status 0', 'SMP-CLOCK forked-status 16896')), {'CLOCK-FAST-FORKED'}),
        ('forked: the child printed nothing', fixture(a=('SMP-CLOCK forked calls', 'SMP-CLOCK forks calls')), {'CLOCK-FAST-FORKED'}),
        ('forked: no trace reading', fixture(a=('trace 0 ppid 1', 'trace - ppid 1')), {'CLOCK-FAST-FORKED'}),
        ('agree: out of order', fixture(a=('clock 3 triples 1000 bad 0 order 0', 'clock 3 triples 1000 bad 0 order 4')), {'CLOCK-FAST-AGREE'}),
        ('agree: off the ticks', fixture(a=('clock 0 triples 1000 bad 0 order 0 resid 0', 'clock 0 triples 1000 bad 0 order 0 resid 9')), {'CLOCK-FAST-AGREE'}),
        ('agree: a clock missing', fixture(a=('SMP-CLOCK agree clock 11 ', 'SMP-CLOCK agreed clock 11 ')), {'CLOCK-FAST-AGREE'}),
        ('agree: the epoch moved', fixture(a=('epoch-max 1766400000010000000', 'epoch-max 1766403600000000000')), {'CLOCK-FAST-AGREE'}),
        ('agree: tod outside', fixture(a=('rounds 1000 bad 0 order 0', 'rounds 1000 bad 0 order 3')), {'CLOCK-FAST-AGREE'}),
        ('agree: locked reads not locked', fixture(a=('locked 14000 other 14002', 'locked 14000 other 2')), {'CLOCK-FAST-AGREE'}),
        ('backed: the first round answered fast', fixture(a=('case backed-1 calls 64 ok 64 other 64 answers 0', 'case backed-1 calls 64 ok 64 other 0 answers 64')), {'CLOCK-FAST-BACKED'}),
        ('backed: not written', fixture(a=('case backed-1 calls 64 ok 64', 'case backed-1 calls 64 ok 60')), {'CLOCK-FAST-BACKED'}),
        ('cow: the file changed', fixture(a=('case cow-1 calls 64 ok 64 other 64 answers 0 file-changed 0', 'case cow-1 calls 64 ok 64 other 0 answers 64 file-changed 64')), {'CLOCK-FAST-COW'}),
        ('cow: the mapping failed', fixture(a=('SMP-CLOCK case cow-1 calls', 'SMP-CLOCK case cow-1 unmapped errno 13 x')), {'CLOCK-FAST-COW'}),
        ('file: answered fast', fixture(a=('case file-1 calls 64 ok 64 other 64 answers 0', 'case file-1 calls 64 ok 64 other 0 answers 64')), {'CLOCK-FAST-FILE'}),
        ('file: the file does not show it', fixture(a=('case file-2 calls 64 ok 64 other 64 answers 0 file-shows 64', 'case file-2 calls 64 ok 64 other 64 answers 0 file-shows 12')), {'CLOCK-FAST-FILE'}),
        ('cross: answered into an unmapped page', fixture(a=('case cross-unmapped calls 200 ok 200 other 200 answers 0 unchanged 1', 'case cross-unmapped calls 200 ok 0 other 0 answers 200 unchanged 0')), {'CLOCK-FAST-CROSS'}),
        ('refuse: a read-only page written', fixture(a=('case read-only calls 100 ok 100 other 100 answers 0 unchanged 1', 'case read-only calls 100 ok 0 other 0 answers 100 unchanged 0')), {'CLOCK-FAST-REFUSE'}),
        ('refuse: a control not answered', fixture(a=('case null calls 100 ok 100 other 100 answers 0 unchanged 1 control-bad 0 control-other 0 control-answers 64', 'case null calls 100 ok 100 other 100 answers 0 unchanged 1 control-bad 0 control-other 64 control-answers 0')), {'CLOCK-FAST-REFUSE'}),
        ('mono: a reading went back', fixture(a=('fast-reads 3000000 back 0', 'fast-reads 3000000 back 17')), {'CLOCK-FAST-MONO'}),
        ('mono: a set answered', fixture(a=('refused 3900 answered 0 lastrc -95', 'refused 3899 answered 1 lastrc -95')), {'CLOCK-FAST-MONO'}),
        ('mono: the wall clock moved', fixture(a=('epoch-after 1766400000000000000', 'epoch-after 1766403600000000000')), {'CLOCK-FAST-MONO'}),
        ('mono: not answered', fixture(a=('other 900000 answers 2999000', 'other 900000 answers 10')), {'CLOCK-FAST-MONO'}),
        ('mono: its bound met first', fixture(a=('elapsed-ms 2004 bound 0', 'elapsed-ms 20000 bound 1')), {'CLOCK-FAST-MONO'}),
        ('mono: no elapsed time', fixture(a=('elapsed-ms 2004 bound 0 ', '')), {'CLOCK-FAST-MONO'}),
        ('unmap: a stray store', fixture(a=('stray 0 stray-value 0 stray-at 0', 'stray 2 stray-value 17e4a3c1d2 stray-at 64')), {'CLOCK-FAST-UNMAP'}),
        ('unmap: a fresh page not zero', fixture(a=('dirty 0', 'dirty 1')), {'CLOCK-FAST-UNMAP'}),
        ('unmap: its bound met first', fixture(a=('elapsed-ms 2010 bound 0', 'elapsed-ms 20000 bound 1')), {'CLOCK-FAST-UNMAP'}),
        ('unmap: not forced', fixture(a=('rounds 9000', 'rounds 90')), {'CLOCK-FAST-UNMAP'}),
        ('unmap: missing at four', fixture(a=('SMP-CLOCK unmap pairs', 'SMP-CLOCK unmapped pairs')), {'CLOCK-FAST-UNMAP'}),
        ('unmap untimed: its floors met at 53 s, past the 20 s bound, every second making rounds: printed', slow(), set(),
         dict(n=16, untimed=UNTIMED)),
        ('unmap untimed: green, its floors met in 2 s', fixture(), set(), dict(n=16, untimed=UNTIMED)),
        ('unmap timed: its floors met past the 20 s bound red', slow(), {'CLOCK-FAST-UNMAP'}, dict(n=16)),
        ('unmap untimed: a second with no round (the probe stopped there)', slow(
            d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'floors-ms - elapsed-ms 10000 bound 0'),
            e=('unmap-persec 4400 4550', 'unmap-persec ' + ' '.join(['19'] * 9 + ['0'])), a=('rounds 9000', 'rounds 171')),
         {'CLOCK-FAST-UNMAP'}, dict(n=16, untimed=UNTIMED)),
        ('unmap timed: its floors met, a second with no round (a stall)', fixture(e=('unmap-persec 4400 4550',
                                                                                    'unmap-persec 4400 0')),
         {'CLOCK-FAST-UNMAP'}, dict(n=16)),
        ('unmap untimed: the 120 s cap met before its floors', slow(
            d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'floors-ms - elapsed-ms 120000 bound 1'),
            a=('rounds 9000', 'rounds 990'), e=('unmap-persec 4400 4550', 'unmap-persec ' + ' '.join(['8'] * 120))),
         {'CLOCK-FAST-UNMAP'}, dict(n=16, untimed=UNTIMED)),
        ('unmap untimed: the reads of P unmapped short', slow(b=('a-efault 400000', 'a-efault 40')), {'CLOCK-FAST-UNMAP'},
         dict(n=16, untimed=UNTIMED)),
        ('unmap untimed: the answers short', slow(c=('answers 2000000', 'answers 90000')), {'CLOCK-FAST-UNMAP'},
         dict(n=16, untimed=UNTIMED)),
        ('unmap untimed: past the bound with no per-second line', slow(e=('SMP-CLOCK unmap-persec 4400 4550\n', '')),
         {'CLOCK-FAST-UNMAP'}, dict(n=16, untimed=UNTIMED)),
        ('unmap untimed: a stray store', slow(f=('stray 0 stray-value 0 stray-at 0', 'stray 1 stray-value 6 stray-at 64')),
         {'CLOCK-FAST-UNMAP'}, dict(n=16, untimed=UNTIMED)),
        ('unmap untimed: no floors-ms reading', slow(d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'floors-ms x elapsed-ms 53210 bound 0')),
         {'CLOCK-FAST-UNMAP'}, dict(n=16, untimed=UNTIMED)),
        ('unmap: more rounds a second than in all', fixture(e=('unmap-persec 4400 4550', 'unmap-persec 4400 9550')),
         {'CLOCK-FAST-UNMAP'}, dict(n=16)),
        ('unmap: a malformed per-second line', fixture(e=('unmap-persec 4400 4550', 'unmap-persec 4400 many')),
         {'CLOCK-FAST-UNMAP'}, dict(n=16)),
        ('unmap untimed: an older probe at its 20 s bound, the rounds and answers short (run 51651172106)',
         fixture(**OLD_SHORT), {'CLOCK-FAST-UNMAP'}, dict(n=16, untimed=UNTIMED)),
        ('unmap untimed: an older probe, its floors met at the bound\'s last read (run 51651163096)', fixture(**OLD_MET),
         set(), dict(n=16, untimed=UNTIMED)),
        ('unmap timed: an older probe, its floors met at the bound\'s last read', fixture(**OLD_MET), set(), dict(n=16)),
        ('a duplicate taken line', fixture().replace('SMP-CLOCK done', 'SMP-CLOCK taken calls 160000 bad 0 other 3 answers 159990\nSMP-CLOCK done'), {'CLOCK-FAST-TAKEN'}),
        ('no done line', fixture().replace('SMP-CLOCK done\n', ''), set(ROWS)),
    ]
    bad = []
    note = printed(slow(), 16, UNTIMED).get('CLOCK-FAST-UNMAP', [''])[0]
    if not note.startswith('printed, not gated: its floors met at 53210 ms, past its 20 s bound, every second making rounds'):
        bad.append(f'the slow shape untimed: printed {note!r}')
    for text, why in ((slow(), ''), (fixture(), UNTIMED), (fixture(**OLD_MET), UNTIMED)):
        if printed(text, 16, why):
            bad.append('printed where nothing is: ' + str(printed(text, 16, why)))
    for name, text, want, *kw in cases:
        kw = kw[0] if kw else {}
        n = kw.get('n', 1 if 'one processor' in name else 4)
        got = {r for r, w in evaluate(text, n, kw.get('untimed', '')).items() if w}
        if got != want:
            bad.append(f'{name}: red {sorted(got)}, want {sorted(want)}')
    if bad:
        print('FAIL CLOCK-RUNTIME-SELFTEST: ' + ' | '.join(bad))
        return 1
    print(f'PASS CLOCK-RUNTIME-SELFTEST: {len(cases)} of {len(cases)} cases as expected')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    sys.exit(__doc__)
