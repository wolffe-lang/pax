#!/usr/bin/env python3
"""px259 (R-px259-9): FUTEX-COUNT and FUTEX-WAKE-FLAGS, the futex waiter count table and the wake counter, judged
from a serial log (tests/mpx6-smp.d/fcount-probe.h's dumps of /proc/pax-cpus, between `SMP-FCOUNT tag begin` and
`end`). Its two futex lines, read under the kernel lock (no futex call is then between its count and its park):
  futex wakes private P shared S
  futex counts sum N counted C uncounted U
N the table's sum, C the parked waiters holding a count, U the private parked waiters without one.
FUTEX-COUNT: at every read N = C and U = 0, and C is the number of private waiters the probe knows are parked
(EXPECT); exposure: a read with C >= 8. FUTEX-WAKE-FLAGS: from `flags-0` to `flags-1`, single-threaded, 100 private
and 30 shared wakes with no waiter: the deltas exactly. Judged when the probe printed an `SMP-FCOUNT` line.

  fcount-runtime.py --selftest   the judge on synthetic logs"""
import re
import sys

COUNT, FLAGS = 'FUTEX-COUNT', 'FUTEX-WAKE-FLAGS'
EXPECT = dict([('parked', 8)] + [(f'woke-{i}', 7 - i) for i in range(8)] +
              [('timed', 0), ('eagain', 0), ('shared', 0), ('groupexit', 0)])
SAY = dict([('parked', 'with 8 parked')] + [(f'woke-{i}', f'after {i + 1} woken') for i in range(8)] +
           [('timed', 'after the timed waits'), ('eagain', 'after the EAGAIN waits'),
            ('shared', 'with 2 shared waiters parked'), ('groupexit', "after the child's exit_group")])
READ = re.compile(r'^SMP-FCOUNT (\S+) (?:begin\n(.*?)^SMP-FCOUNT \1 end|(missing errno \d+))$', re.M | re.S)
WAKES = re.compile(r'^futex wakes private (\d+) shared (\d+)$', re.M)
COUNTS = re.compile(r'^futex counts sum (\d+) counted (\d+) uncounted (\d+)$', re.M)


def asked(text):
    return re.search(r'^SMP-FCOUNT ', text, re.M) is not None


def reads(text):
    out = {}
    for m in READ.finditer(text):
        tag = m[1]
        if tag in out:
            out[tag] = f'`{tag}` read twice'
        elif m[3] is not None:
            out[tag] = 'no /proc/pax-cpus'
        else:
            w, c = WAKES.findall(m[2]), COUNTS.findall(m[2])
            out[tag] = (dict(private=int(w[0][0]), shared=int(w[0][1]), sum=int(c[0][0]), counted=int(c[0][1]),
                             uncounted=int(c[0][2])) if len(w) == 1 and len(c) == 1 else
                        'no futex lines in /proc/pax-cpus' if not w and not c else f'`{tag}`: malformed')
    return out


def evaluate(text):
    """{row: reasons} for the rows the probe asked ({} when it asked none)."""
    if not asked(text):
        return {}
    r = reads(text)
    out = {COUNT: [], FLAGS: []}
    bad = [v for v in r.values() if isinstance(v, str)]
    if bad:
        return {COUNT: [bad[0]], FLAGS: [bad[0]]}
    if re.search(r'^SMP-FCOUNT done$', text, re.M) is None:
        out[COUNT].append('no `SMP-FCOUNT done`')
        out[FLAGS].append('no `SMP-FCOUNT done`')
    for tag in EXPECT:
        if tag not in r:
            out[COUNT].append(f'no `{tag}` read')
            continue
        v, d = r[tag], SAY[tag]
        if v['sum'] > v['counted']:
            out[COUNT].append(f"a read found the table's sum above the counted waiters (sum {v['sum']} counted "
                              f"{v['counted']} {d})")
        elif v['sum'] < v['counted']:
            out[COUNT].append(f"a read found the table's sum below the counted waiters (sum {v['sum']} counted "
                              f"{v['counted']} {d})")
        if v['uncounted']:
            out[COUNT].append(f"a read found {v['uncounted']} private waiters without a count ({d})")
        if v['counted'] != EXPECT[tag]:
            out[COUNT].append(f"a read found {v['counted']} counted waiters, want {EXPECT[tag]} ({d})")
    if r.get('parked', {}).get('counted', 0) < 8 and not out[COUNT]:
        out[COUNT].append('no read with 8 parked waiters (no exposure)')
    a, b = r.get('flags-0'), r.get('flags-1')
    if a is None or b is None:
        out[FLAGS].append('no `flags-0` or `flags-1` read')
    else:
        dp, ds = b['private'] - a['private'], b['shared'] - a['shared']
        if (dp, ds) != (100, 30):
            out[FLAGS].append(f'over the window private {dp} shared {ds}, want 100 and 30')
    return out


def info(text):
    r = reads(text)
    return ' '.join(f"{t}:{v['sum']}/{v['counted']}/{v['uncounted']}" if isinstance(v, dict) else f'{t}:{v}'
                    for t, v in r.items())


def fixture(edit=None, missing=False):
    """A probe's dumps: every read, its done line. edit=(tag, key, delta); missing: the file without its futex
    lines (a kernel before the count)."""
    vals = {'flags-0': dict(private=5, shared=2, sum=0, counted=0, uncounted=0),
            'flags-1': dict(private=105, shared=32, sum=0, counted=0, uncounted=0)}
    for tag, n in EXPECT.items():
        vals[tag] = dict(private=105, shared=32, sum=n, counted=n, uncounted=0)
    if edit:
        tag, k, dv = edit
        vals[tag] = dict(vals[tag], **{k: vals[tag][k] + dv})
    out = ''
    for tag, v in vals.items():
        if missing:
            out += f'SMP-FCOUNT {tag} begin\navailable 4\nactive 4\nSMP-FCOUNT {tag} end\n'
            continue
        out += (f'SMP-FCOUNT {tag} begin\navailable 4\nfutex wakes private {v["private"]} shared {v["shared"]}\n'
                f'futex counts sum {v["sum"]} counted {v["counted"]} uncounted {v["uncounted"]}\nSMP-FCOUNT {tag} end\n')
    return out + 'SMP-FCOUNT done\n'


def selftest():
    def control():
        t = fixture()
        for tag in ('eagain', 'shared', 'groupexit'):
            t = t.replace(f'SMP-FCOUNT {tag} begin\navailable 4\nfutex wakes private 105 shared 32\nfutex counts sum 0 ',
                          f'SMP-FCOUNT {tag} begin\navailable 4\nfutex wakes private 105 shared 32\nfutex counts sum 20 ')
        return t
    cases = [
        ('valid', fixture(), {COUNT: [], FLAGS: []}),
        ('not asked', 'SMP-WAKE done\n', {}),
        ('no futex lines (the rows commit)', fixture(missing=True), {COUNT: ['no futex lines in /proc/pax-cpus'],
                                                                     FLAGS: ['no futex lines in /proc/pax-cpus']}),
        ('no file', 'SMP-FCOUNT flags-0 missing errno 2\nSMP-FCOUNT done\n', {COUNT: ['no /proc/pax-cpus'],
                                                                              FLAGS: ['no /proc/pax-cpus']}),
        ('the EAGAIN decrement dropped (the control)', control(),
         {COUNT: ["a read found the table's sum above the counted waiters (sum 20 counted 0 after the EAGAIN waits)",
                  "a read found the table's sum above the counted waiters (sum 20 counted 0 with 2 shared waiters "
                  "parked)", "a read found the table's sum above the counted waiters (sum 20 counted 0 after the "
                  "child's exit_group)"], FLAGS: []}),
        ('an uncounted waiter', fixture(('woke-2', 'uncounted', 1)),
         {COUNT: ['a read found 1 private waiters without a count (after 3 woken)'], FLAGS: []}),
        ('a waiter missing from the table', fixture(('parked', 'sum', -1)),
         {COUNT: ["a read found the table's sum below the counted waiters (sum 7 counted 8 with 8 parked)"],
          FLAGS: []}),
        ('the parked read short', fixture(('parked', 'counted', -2)).replace('sum 8 counted 6', 'sum 6 counted 6'),
         {COUNT: ['a read found 6 counted waiters, want 8 (with 8 parked)'], FLAGS: []}),
        ('a shared wake counted private', fixture(('flags-1', 'private', 30)).replace('shared 32\nfutex counts sum 0 '
                                                                                       'counted 0 uncounted 0\n'
                                                                                       'SMP-FCOUNT flags-1', 'shared 2'
                                                                                       '\nfutex counts sum 0 counted 0'
                                                                                       ' uncounted 0\nSMP-FCOUNT '
                                                                                       'flags-1'),
         {COUNT: [], FLAGS: ['over the window private 130 shared 0, want 100 and 30']}),
    ]
    bad = 0
    for name, text, want in cases:
        got = evaluate(text)
        ok = got == want
        bad += not ok
        print(f'{"PASS" if ok else "FAIL"} FCOUNT-RUNTIME-SELFTEST {name}' + ('' if ok else f': want {want}, got {got}'))
    print(f'fcount-runtime-selftest: {len(cases) - bad} of {len(cases)} as wanted')
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    sys.exit(__doc__)
