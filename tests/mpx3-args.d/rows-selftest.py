#!/usr/bin/env python3
"""tests/mpx3-args.d/rows-selftest.py — the proof of tests/mpx3-args.d/rows.py: for each transcript below, the gated
rows it must fail, by name (an empty set: every gated row green). tests/mpx3-args runs it first.
  python3 tests/mpx3-args.d/rows-selftest.py
The transcripts are argprobe's and argmax-libc's own line format. `linux` is a Linux run at a 1 MiB stack; `trunk` is
what PAX answered before execve took Linux's limits (65,536 bytes of strings, 4,096 strings a vector, 65,535 through a
`#!` line); `plant` is the shape the suite's plant gives (one string limited to 65,536 bytes). Exit 0 when every
transcript fails exactly its rows, 1 otherwise. The rows include the second `#!` shape (`total where=script0`, a line
naming the interpreter alone) and the two page edges (`edge where=nul-last`: a string whose NUL is a page's last byte,
the next page unmapped, accepted; `edge where=nul-unmapped`: its NUL would be the next, unmapped, page's first byte,
EFAULT). The last cases build a front's output tree and read it through rows.run: a leg that did not run, and a run
with no leg read, fail A2 by name."""
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
here = Path(__file__).resolve().parent
try:
    sys.path.insert(0, str(here))
    import rows  # noqa: E402
except ImportError as e:
    print(f'FAIL ROWS-SELFTEST rows.py: cannot import tests/mpx3-args.d/rows.py ({e})')
    sys.exit(1)

# (fillers, tail, bytes, strings) of each `total` row; (bytes, strings, answer) of each `size` row.
# Linux 7.2.4 at a 1 MiB stack, the probe at a 13-byte path (measured)
LINUX_TOTAL = {('argv', 4095): (63, 3504, 261594, 67), ('envp', 4095): (63, 3504, 261594, 67),
               ('argv', 7): (16379, -1, 131073, 16382), ('argv', 0): (29118, -1, 29159, 29121),
               ('longpath', 4095): (63, 504, 258594, 67), ('script', 4095): (63, 3470, 261567, 67),
               ('script0', 4095): (63, 3452, 261550, 67)}
TRUNK_TOTAL = {('argv', 4095): (15, 4054, 65536, 19), ('envp', 4095): (15, 4054, 65536, 19),
               ('argv', 7): (4093, -1, 32785, 4096), ('argv', 0): (4093, -1, 4134, 4096),
               ('longpath', 4095): (15, 4054, 65536, 19), ('script', 4095): (15, 4026, 65515, 19),
               ('script0', 4095): (15, 4032, 65521, 19)}
SIZES = {60: (61481, 18), 65: (66601, 20), 128: (131113, 35), 255: (261161, 67), 1024: (1048617, 259),
         2048: (2097193, 515)}


def transcript(total, size_ok, strlen_ok, stack, arg_max=262144, edit=None, init=True, edges=('ok', 'EFAULT')):
    """argmax-libc's line, then argprobe's, in their order; `edit` changes one row's line."""
    lines = [f'ARGS sysconf stack_soft={stack[0]} stack_hard={stack[1]} set={stack[2]} now=1048576 arg_max={arg_max}',
             f'ARGS stack read=0 soft={stack[0]} hard={stack[1]} set={stack[2]} now=1048576']
    for k, (b, s) in SIZES.items():
        lines.append(f'ARGS size kib={k} bytes={b} strings={s} answer={"ok" if k in size_ok else "E2BIG"}')
    for n in (131071, 131072):
        lines.append(f'ARGS strlen len={n} bytes={n + 42} answer={"ok" if n in strlen_ok else "E2BIG"}')
    for (w, s), (f, t, b, n) in total.items():
        lines.append(f'ARGS total where={w} s={s} fillers={f} tail={t} bytes={b} strings={n} past=E2BIG')
    lines += [f'ARGS edge where=nul-last answer={edges[0]}', f'ARGS edge where=nul-unmapped answer={edges[1]}']
    lines += ['ARGS fault answer=EFAULT', 'ARGS done spawn=clone-vfork']
    if edit:
        lines = [edit[1] if l.startswith(edit[0]) else l for l in lines if not (l.startswith(edit[0]) and edit[1] is None)]
    text = '\n'.join(lines) + '\n'
    if init:
        text = 'user: exec pid 2 ...\n' + text + 'PAX: init (pid 1) ended with status 0\n'
    return text


LINUX_STACK = (8388608, -1, 1)
PAX_STACK = (1048576, 1048576, 0)
linux = transcript(LINUX_TOTAL, {60, 65, 128, 255}, {131071}, LINUX_STACK, init=False)
head = transcript(LINUX_TOTAL, {60, 65, 128, 255}, {131071}, PAX_STACK)
trunk = transcript(TRUNK_TOTAL, {60}, set(), PAX_STACK)
plant = transcript(LINUX_TOTAL, {60, 65, 128, 255}, set(), PAX_STACK)


def fails(results):
    return sorted({row for status, row, _m in results if status == 'FAIL'})


def case(name, want, results):
    got = fails(results)
    ok = got == sorted(want)
    print(f'{"PASS" if ok else "FAIL"} ROWS-SELFTEST {name}: fails {got}' + ('' if ok else f', wanted {sorted(want)}'))
    for status, row, msg in results:
        if not ok and status == 'FAIL':
            print(f'  {row}: {msg[:300]}')
    return ok


L = rows.parse(linux)
ok = True
ok &= case('the head: every gated row green', [], rows.check_linux(L, L) + rows.check_pax(head, '0', L, 'native bios'))
ok &= case('trunk: red at the limits and at sysconf', ['ARGS-LINUX', 'ARGS-SYSCONF'],
           rows.check_pax(trunk, '0', L, 'native bios'))
r = rows.check_pax(trunk, '0', L, 'native bios')
n = [m for s, row, m in r if row == 'ARGS-LINUX'][0]
ok &= case('trunk: the eleven rows named', [] if n.startswith('native bios: 11 row(s) differ') else ['count'], [])
ok &= case('the plant: one string capped at 65,536 bytes', ['ARGS-LINUX'], rows.check_pax(plant, '0', L, 'x'))
r = rows.check_pax(plant, '0', L, 'x')
n = [m for s, row, m in r if row == 'ARGS-LINUX'][0]
ok &= case('the plant: only strlen len=131071 differs',
           [] if 'x: 1 row(s) differ' in n and 'strlen len=131071' in n else ['which'], [])
ok &= case('the NUL past the page accepted (a scan that read the unmapped page)', ['ARGS-LINUX'],
           rows.check_pax(transcript(LINUX_TOTAL, {60, 65, 128, 255}, {131071}, PAX_STACK, edges=('ok', 'ok')),
                          '0', L, 'x'))
ok &= case('the NUL at the page end refused (a scan that stopped one byte short)', ['ARGS-LINUX'],
           rows.check_pax(transcript(LINUX_TOTAL, {60, 65, 128, 255}, {131071}, PAX_STACK, edges=('EFAULT', 'EFAULT')),
                          '0', L, 'x'))
ok &= case('the probe could not map its edge page', ['A2', 'ARGS-LINUX'],
           rows.check_pax(transcript(LINUX_TOTAL, {60, 65, 128, 255}, {131071}, PAX_STACK,
                                     edges=('no-page-for-probe', 'EFAULT')), '0', L, 'x'))
ok &= case('a row missing on PAX', ['A2', 'ARGS-LINUX'],
           rows.check_pax(transcript(LINUX_TOTAL, {60, 65, 128, 255}, {131071}, PAX_STACK,
                                     edit=('ARGS strlen len=131072', None)), '0', L, 'x'))
ok &= case('a row repeated on PAX', ['A2'],
           rows.check_pax(head.replace('ARGS fault answer=EFAULT', 'ARGS fault answer=EFAULT\nARGS fault answer=EFAULT'),
                          '0', L, 'x'))
ok &= case('a program given other bytes', ['ARGS-INTACT', 'ARGS-LINUX'],
           rows.check_pax(head.replace('kib=60 bytes=61481 strings=18 answer=ok', 'kib=60 bytes=61481 strings=18 answer=corrupt'),
                          '0', L, 'x'))
ok &= case('init did not end', ['A2'], rows.check_pax(head.replace('PAX: init (pid 1) ended with status 0\n', ''), '0', L, 'x'))
ok &= case('init ended with status 1', ['A2'],
           rows.check_pax(head.replace('ended with status 0', 'ended with status 1'), '0', L, 'x'))
ok &= case('qemu-halt did not hold it halted', ['A2'], rows.check_pax(head, '1', L, 'x'))
ok &= case('the probe could not spawn', ['A2', 'ARGS-LINUX'],
           rows.check_pax(head.replace('ARGS fault answer=EFAULT', 'ARGS fault answer=spawn-refused'), '0', L, 'x'))
ok &= case('sysconf differs, every limit the same', ['ARGS-SYSCONF'],
           rows.check_pax(head.replace('arg_max=262144', 'arg_max=65536'), '0', L, 'x'))
ok &= case('PAX not at 1 MiB', ['A2'], rows.check_pax(head.replace('now=1048576', 'now=8388608'), '0', L, 'x'))
L2 = rows.parse(linux.replace('fillers=63 tail=3504 bytes=261594 strings=67 past=E2BIG',
                              'fillers=63 tail=3503 bytes=261593 strings=67 past=E2BIG', 1))
ok &= case('Linux answers differently after the boots', ['A1'], rows.check_linux(L, L2))
ok &= case('Linux not at 1 MiB', ['A1'], rows.check_linux(rows.parse(linux.replace('now=1048576', 'now=8388608')), L))
ok &= case('Linux printed nothing', ['A1'], rows.check_linux([], L))


# The legs as the front leaves them: IMAGES/TIER/args-LEG.serial.log with .rc beside it, or args-LEG.skip (its reason)
# for a leg the front did not boot (UEFI with no OVMF). A leg with neither did not run: that is a failure, and so is a
# run in which no leg was read at all.
def legs_case(name, want, legs, skip_named=False):
    run = getattr(rows, 'run', None)
    if run is None:
        print(f'FAIL ROWS-SELFTEST {name}: rows.py has no run(IMAGES, TIERS, LEGS)')
        return False
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / 'linux-before.txt').write_text(linux)
        (d / 'linux-after.txt').write_text(linux)
        (d / 'native').mkdir()
        for leg, how in legs.items():
            if how == 'ran':
                (d / 'native' / f'args-{leg}.serial.log').write_text(head)
                (d / 'native' / f'args-{leg}.serial.log.rc').write_text('0\n')
            elif how == 'skipped':
                (d / 'native' / f'args-{leg}.skip').write_text('no OVMF\n')
        results = run(d, ['native'], list(legs))
    good = case(name, want, results)
    if skip_named:
        named = any(s == 'SKIP' and row == 'A2' and 'no OVMF' in m for s, row, m in results)
        good &= case(f'{name}: the skip named with its reason', [] if named else ['SKIP'], [])
    return good


ok &= legs_case('both legs ran', [], {'bios': 'ran', 'uefi': 'ran'})
ok &= legs_case('a leg with no transcript and no skip', ['A2'], {'bios': 'ran', 'uefi': 'absent'})
ok &= legs_case('a leg the front skipped', [], {'bios': 'ran', 'uefi': 'skipped'}, skip_named=True)
ok &= legs_case('every leg skipped: nothing read on PAX', ['A2'], {'bios': 'skipped', 'uefi': 'skipped'})
sys.exit(0 if ok else 1)
