#!/usr/bin/env python3
"""rows.py's own proof (tests/mpx6-vm): synthetic transcripts in the probe's and the kernel's shapes, each with the
rows it must pass and the rows it must fail by name. No QEMU, no kernel: the parsing and the arithmetic only.

  python3 -I tests/mpx6-vm.d/rows-selftest.py

Every case prints `ok <case>` or `FAIL <case>: <why>`; the last line is `rows-selftest: N of M`, and the exit
status is 0 only when every case held. The last cases build the front's output tree and read it through rows.run: a
leg with neither a transcript nor the front's skip marker did not run, and fails V2; so does a run in which no PAX leg
was read at all.
"""
import importlib.util
import pathlib
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent


def load_rows():
    p = HERE / 'rows.py'
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location('mpx6_vm_rows', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# The lines a green probe prints, in the run list's order (the PAX shape: trunk's counts, read on the Mac).
PAX_GREEN = [
    'VM base memfree_kib=1486504 rss_kib=1148 minflt=0',
    'VM touch mib=64 kind=eager map_drop_kib=65672 touch_drop_kib=0 unmap_back_kib=65536 map_minflt=0 '
    'touch_minflt=0 map_cycles=393903000 touch_cycles=3595000',
    'VM touch mib=64 kind=nores map_drop_kib=0 touch_drop_kib=65672 unmap_back_kib=65536 map_minflt=0 '
    'touch_minflt=0 map_cycles=205198000 touch_cycles=435092000',
    'VM fork mib=0 n=5 child_drop_kib=1148 child_minflt=0 child_rss_kib=1148 cycles_min=13742000 cycles_mean=14760600',
    'VM fork mib=16 n=5 child_drop_kib=17572 child_minflt=0 child_rss_kib=17532 cycles_min=80999000 cycles_mean=85290800',
    'VM fork mib=64 n=3 child_drop_kib=66820 child_minflt=0 child_rss_kib=66684 cycles_min=299713000 cycles_mean=300752333',
    'VM fork mib=256 n=2 child_drop_kib=263812 child_minflt=0 child_rss_kib=263292 cycles_min=1147508000 cycles_mean=1153490000',
    'VM exec image=vmprobe n=5 child_drop_kib=1148 child_rss_kib=1052 cycles_min=33443000 cycles_mean=34384200',
    'VM exec image=vp1 n=3 child_drop_kib=2172 child_rss_kib=2076 cycles_min=40731000 cycles_mean=41040000',
    'VM exec image=vp4 n=3 child_drop_kib=5252 child_rss_kib=5156 cycles_min=57206000 cycles_mean=59666666',
    'VM exec image=vp16 n=2 child_drop_kib=17564 child_rss_kib=17468 cycles_min=137608000 cycles_mean=138822500',
    'VM faults kib=0 n=3 stack_drop_kib=0 stack_minflt=0 touch_cycles=1000',
    'VM faults kib=64 n=3 stack_drop_kib=0 stack_minflt=0 touch_cycles=61000',
    'VM churn kib=64 n=3000 refused=0 errno=0 memfree_drift_kib=384 rss_kib=1148',
    'VM stacks kib=8192 n=400 refused=0 errno=0 eager=0 memfree_drift_kib=1620 rss_kib=1148',
    'VM base memfree_kib=1486504 rss_kib=1148 minflt=0',
]
# The Linux shape: the same rows, Linux's counts (a guest on the same emulator).
LINUX_GREEN = [
    'VM base memfree_kib=1429128 rss_kib=36 minflt=8',
    'VM touch mib=64 kind=eager map_drop_kib=0 touch_drop_kib=64228 unmap_back_kib=8008 map_minflt=1 '
    'touch_minflt=16384 map_cycles=325000 touch_cycles=389363000',
    'VM touch mib=64 kind=nores map_drop_kib=0 touch_drop_kib=7788 unmap_back_kib=0 map_minflt=1 '
    'touch_minflt=16384 map_cycles=51000 touch_cycles=321062000',
    'VM fork mib=0 n=5 child_drop_kib=0 child_minflt=5 child_rss_kib=28 cycles_min=1472000 cycles_mean=1852000',
    'VM fork mib=16 n=5 child_drop_kib=0 child_minflt=6 child_rss_kib=16420 cycles_min=4000000 cycles_mean=4335200',
    'VM fork mib=64 n=3 child_drop_kib=0 child_minflt=5 child_rss_kib=65564 cycles_min=12316000 cycles_mean=12610666',
    'VM fork mib=256 n=2 child_drop_kib=0 child_minflt=6 child_rss_kib=262176 cycles_min=41603000 cycles_mean=42506500',
    'VM exec image=vmprobe n=5 child_drop_kib=0 child_rss_kib=28 cycles_min=2016000 cycles_mean=2399000',
    'VM exec image=vp1 n=3 child_drop_kib=0 child_rss_kib=28 cycles_min=2617000 cycles_mean=2869666',
    'VM exec image=vp4 n=3 child_drop_kib=0 child_rss_kib=28 cycles_min=2020000 cycles_mean=2317000',
    'VM exec image=vp16 n=2 child_drop_kib=0 child_rss_kib=28 cycles_min=2054000 cycles_mean=2078000',
    'VM faults kib=0 n=3 stack_drop_kib=0 stack_minflt=0 touch_cycles=900',
    'VM faults kib=64 n=3 stack_drop_kib=64 stack_minflt=16 touch_cycles=31000',
    'VM churn kib=64 n=3000 refused=0 errno=0 memfree_drift_kib=-16664 rss_kib=36',
    'VM stacks kib=8192 n=400 refused=0 errno=0 eager=0 memfree_drift_kib=0 rss_kib=36',
    'VM base memfree_kib=1293052 rss_kib=36 minflt=8',
]
KERNEL_TAIL = ['user: frames free 371914 before, 371627 with 1 processes, 371914 after',
               'PAX: init /bin/vmprobe ended with status 0; nothing left to run', 'halt']


def pax(lines, tail=None):
    """A PAX serial transcript: the kernel's lines interleaved as a boot prints them."""
    out = ['kernel: 9e8681be6be1aaa20e2f56945ef4eb5c9adfd87f sha256 0 bytes']
    for l in lines:
        out.append('user: exec pid 1 cr3 0x1 entry 0x2 rsp 0x3 argc 2 envc 4, 3 PT_LOAD: 0x200000-0x2003e5 r--')
        out.append(l)
        out.append('user: frames free 371914 before, 371627 with 1 processes, 371914 after')
    return '\r\n'.join(out + (KERNEL_TAIL if tail is None else tail)) + '\r\n'


def drop(lines, prefix):
    return [l for l in lines if not l.startswith(prefix)]


def swap(lines, old, new):
    return [l.replace(old, new) for l in lines]


CASES = [
    # (name, kind, transcript, rc, {row: True for PASS, False for FAIL})
    ('pax green', 'pax', pax(PAX_GREEN), '0', {'V2': True, 'VM-FRAMES-EXACT': True, 'VM-EXEC-FRAMES': True}),
    # VM-EXEC-FRAMES holds each image's start to today's count exactly: one frame either way is red, and so is the
    # count a stack backed on touch would give (the change that brings it re-cuts the table, red first).
    ('pax: an exec one frame over (vmprobe)', 'pax', pax(swap(PAX_GREEN, 'image=vmprobe n=5 child_drop_kib=1148',
                                                         'image=vmprobe n=5 child_drop_kib=1152')), '0',
     {'V2': True, 'VM-EXEC-FRAMES': False}),
    ('pax: an exec one frame under (vp16)', 'pax', pax(swap(PAX_GREEN, 'child_drop_kib=17564', 'child_drop_kib=17560')),
     '0', {'V2': True, 'VM-EXEC-FRAMES': False}),
    ('pax: an exec row missing', 'pax', pax(drop(PAX_GREEN, 'VM exec image=vp4')), '0',
     {'V2': False, 'VM-EXEC-FRAMES': False}),
    ('pax: the stack backed on touch (128 KiB)', 'pax', pax(swap(PAX_GREEN, 'image=vmprobe n=5 child_drop_kib=1148',
                                                              'image=vmprobe n=5 child_drop_kib=128')), '0',
     {'V2': True, 'VM-EXEC-FRAMES': False}),
    ('pax: a row missing (the plant rowdrop)', 'pax', pax(drop(PAX_GREEN, 'VM stacks')), '0',
     {'V2': False, 'VM-FRAMES-EXACT': True}),
    ('pax: a row twice', 'pax', pax(PAX_GREEN + [PAX_GREEN[11]]), '0', {'V2': False}),
    ('pax: a field missing', 'pax', pax(swap(PAX_GREEN, ' child_drop_kib=66820', '')), '0', {'V2': False}),
    ('pax: a field not a number', 'pax', pax(swap(PAX_GREEN, 'child_drop_kib=1148 child_minflt', 'child_drop_kib=x child_minflt')),
     '0', {'V2': False}),
    ('pax: init did not end with status 0', 'pax',
     pax(PAX_GREEN, tail=['PAX: init /bin/vmprobe ended with status 1; nothing left to run', 'halt']), '0', {'V2': False}),
    ('pax: not halted', 'pax', pax(PAX_GREEN), '1', {'V2': False}),
    ('pax: MemFree moved between the base rows', 'pax',
     pax(PAX_GREEN[:-1] + ['VM base memfree_kib=1486400 rss_kib=1148 minflt=0']), '0',
     {'V2': True, 'VM-FRAMES-EXACT': False}),
    ('pax: a refused row', 'pax', pax(swap(PAX_GREEN, 'VM fork mib=256 n=2 child_drop_kib',
                                         'VM fork mib=256 n=2 refused=1 child_drop_kib')), '0', {'V2': False}),
    ('linux green', 'linux', '\n'.join(LINUX_GREEN) + '\n', None, {'V1': True}),
    ('linux: a row missing', 'linux', '\n'.join(drop(LINUX_GREEN, 'VM exec image=vp4')) + '\n', None, {'V1': False}),
]


# The legs as the front leaves them: IMAGES/TIER/vm-LEG.serial.log with .rc beside it, or vm-LEG.skip (its reason)
# for a leg the front did not boot (UEFI with no OVMF). (name, the rows that must FAIL, {leg: ran|skipped|absent},
# whether a SKIP V2 line must name the reason)
LEGS_CASES = [
    ('both legs ran', set(), {'bios': 'ran', 'uefi': 'ran'}, False),
    ('a leg with no transcript and no skip', {'V2'}, {'bios': 'ran', 'uefi': 'absent'}, False),
    ('a leg the front skipped', set(), {'bios': 'ran', 'uefi': 'skipped'}, True),
    ('every leg skipped: no PAX leg read', {'V2'}, {'bios': 'skipped', 'uefi': 'skipped'}, False),
]


def legs_case(rows, name, want, legs, skip_named):
    run = getattr(rows, 'run', None)
    if run is None:
        return f'rows.py has no run(IMAGES, TIERS, LEGS)'
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / 'linux-before.txt').write_text('\n'.join(LINUX_GREEN) + '\n')
        (d / 'linux-after.txt').write_text('\n'.join(LINUX_GREEN) + '\n')
        (d / 'native').mkdir()
        for leg, how in legs.items():
            if how == 'ran':
                (d / 'native' / f'vm-{leg}.serial.log').write_text(pax(PAX_GREEN))
                (d / 'native' / f'vm-{leg}.serial.log.rc').write_text('0\n')
            elif how == 'skipped':
                (d / 'native' / f'vm-{leg}.skip').write_text('no OVMF\n')
        results = run(d, ['native'], list(legs))
    failed = {row for status, row, _m in results if status == 'FAIL'}
    why = []
    if failed != want:
        why.append(f'FAIL rows {sorted(failed)}, wanted {sorted(want)}')
    if skip_named and not any(s == 'SKIP' and row == 'V2' and 'no OVMF' in m for s, row, m in results):
        why.append('no SKIP V2 line naming the reason')
    return '; '.join(why)


def main():
    rows = load_rows()
    total = len(CASES) + 3 + len(LEGS_CASES)
    good = 0
    if rows is None:
        print('FAIL rows-selftest: tests/mpx6-vm.d/rows.py is not there (the rows are not written yet)')
        print(f'rows-selftest: 0 of {total}')
        return 1
    for name, kind, text, rc, want in CASES:
        got = rows.check_pax(text, rc, 'case') if kind == 'pax' else rows.check_linux(text, 'case')
        verdicts = {}
        for status, row, _msg in got:
            if status in ('PASS', 'FAIL'):
                verdicts[row] = verdicts.get(row, True) and status == 'PASS'
        bad = [f'{r} {"PASS" if verdicts.get(r) else "FAIL" if r in verdicts else "absent"}, wanted {"PASS" if w else "FAIL"}'
               for r, w in want.items() if verdicts.get(r) is not w]
        if bad:
            print(f'FAIL {name}: ' + '; '.join(bad))
        else:
            print(f'ok {name}')
            good += 1
    # The printed families: each `~` line names its row and carries both kernels' figures.
    tl = rows.tilde_lines(rows.parse(pax(PAX_GREEN)), rows.parse('\n'.join(LINUX_GREEN)), 'native bios')
    names = {l.split()[0].lstrip('~') for l in tl}
    wanted = {'VM-FORK-FRAMES', 'VM-EXEC-FRAMES', 'VM-EXEC-FAULTS', 'VM-TOUCH', 'VM-CHURN', 'VM-STACKS'}
    if names >= wanted and all(l.startswith('~') for l in tl):
        print('ok the printed families')
        good += 1
    else:
        print(f'FAIL the printed families: {sorted(wanted - names)} missing')
    fork = [l for l in tl if l.startswith('~VM-FORK-FRAMES')]
    if any('mib=64' in l and 'pax=66820' in l and 'linux=0' in l for l in fork):
        print('ok the fork figures at 64 MiB')
        good += 1
    else:
        print(f'FAIL the fork figures at 64 MiB: {fork}')
    for name, want, legs, skip_named in LEGS_CASES:
        why = legs_case(rows, name, want, legs, skip_named)
        if why:
            print(f'FAIL {name}: {why}')
        else:
            print(f'ok {name}')
            good += 1
    faults = [l for l in tl if l.startswith('~VM-EXEC-FAULTS')]
    if any('kib=64' in l and 'stack_minflt pax=0 linux=16' in l and 'stack_drop_kib pax=0 linux=64' in l for l in faults):
        print('ok the stack faults at 64 KiB, both kernels')
        good += 1
    else:
        print(f'FAIL the stack faults at 64 KiB, both kernels: {faults}')
    print(f'rows-selftest: {good} of {total}')
    return 0 if good == total else 1


if __name__ == '__main__':
    sys.exit(main())
