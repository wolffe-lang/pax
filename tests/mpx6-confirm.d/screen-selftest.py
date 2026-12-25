#!/usr/bin/env python3
"""The entrance rows' verdict self-test (tests/mpx6-confirm's artifacts group).

    screen-selftest.py SCRATCH [--dry]

An installer that goes past a refusal stops at the layout screen and waits there, so its guest never halts: the same
end a harness fault has. tests/mpx6-install.d/confirm-screen.py must tell them apart. This drives its main() with
stand-in fixture images and a stand-in tools/qemu-halt in SCRATCH (nothing boots) and holds it to both sides: a
session that timed out at the layout screen, after exactly the typed answers and with every image unchanged, fails by
its own rule's name on each console; every other end stays a setup fault. Prints one PASS or FAIL I-confirm-SELFTEST
line a rule; exit 0 or 1.
"""
import argparse
import contextlib
import hashlib
import io
from pathlib import Path
import runpy
import sys

SCREEN = Path(__file__).resolve().parent.parent / 'mpx6-install.d/confirm-screen.py'
DISK = 'PAX installer / Choose a disk (read-only)\nDisk choice: '
LAYOUT = 'PAX installer / Choose a layout (read-only)\nDisk: /dev/vda\nLayout choice: '
NAMED = {
    'keys': 'I-confirm-KEYS: bare Enter did not stay at the disk choice: the layout screen opened',
    'no-table': 'I-confirm-NO-TABLE: not refused with "blank disks are not supported yet": the layout screen opened',
    'no-table-dirty': 'I-confirm-NO-TABLE-DIRTY: not refused with "blank disks are not supported yet": the layout screen opened',
    'second': 'I-confirm-SECOND: not refused with "another non-install disk is present": the layout screen opened',
}
LATE = 'NOT HALTED: no line matching /halt/ within 60s'
NO_PROMPT = "NOT HALTED: prompt 3 ('Disk choice: ') did not come within 60s (step 3: q; 2 seen)"
# tools/qemu-halt's stand-in: what the case left behind, then its receipt and exit status.
HALT = '''#!%s
import shutil, sys
from pathlib import Path
a = sys.argv[1:]
log = Path(a[a.index('--serial') + 1])
end = Path(__file__).with_name('end')
for name in ('session.log', 'session.log.meta', 'session.log.typed'):
    shutil.copyfile(end / name, log.with_name(name))
if (end / 'touch').exists():
    with Path(a[-1]).open('ab') as image:
        image.write(b'x')
if '--no-serial' in a:
    log.with_name('framebuffer.ppm').write_bytes(b'P6\\n')
receipt = (end / 'receipt').read_text()
print('qemu-halt: ' + receipt, file=sys.stderr)
sys.exit(0 if receipt.startswith('HALTED') else 1)
'''


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('scratch', type=Path)
    p.add_argument('--dry', action='store_true')
    a = p.parse_args()
    if a.dry:
        print('WOULD CHECK I-confirm-SELFTEST: an entrance row that reaches the layout fails by its rule, not as a setup fault')
        return 0
    tools = a.scratch / 'tools'
    (tools / 'end').mkdir(parents=True)
    (tools / 'qemu-halt').write_text(HALT % sys.executable)
    (tools / 'qemu-halt').chmod(0o755)
    count = 0

    def drive(case, console, text, receipt, answers=2, touch=False, accel='kvm'):
        """One main() run: (its status, or the setup fault's text; what it printed)."""
        nonlocal count
        count += 1
        typed = ['', '2'][case != 'keys']
        lines = []
        for i, answer in enumerate(['n', typed, 'q'][:answers], 1):
            lines += [f'step {i}: {answer}']
            if console == 'framebuffer':
                lines += [f'  key {key}' for key in (*answer, 'ret')]
            lines += [f'  bytes {len(answer) + 1}']
        end = tools / 'end'
        for name, body in (('session.log', text), ('session.log.typed', '\n'.join(lines) + '\n'), ('receipt', receipt),
                           ('session.log.meta', f'accel: {accel}\n-serial {"none" if console == "framebuffer" else "file"}\n')):
            (end / name).write_text(body)
        (end / 'touch').unlink(missing_ok=True)
        if touch:
            (end / 'touch').touch()
        screen = runpy.run_path(str(SCREEN))
        here = a.scratch / f'run-{count}'

        def fixture(repo, work, *_, **__):
            work.mkdir(parents=True)
            images = [work / f'{name}.img' for name in ('stick', 'empty', 'data', 'other')]
            for image in images:
                with image.open('wb') as f:
                    f.truncate(130 * 1024 * 1024 if image.name == 'empty.img' and case == 'no-table-dirty' else 4096)
            return (*images, None, None)

        screen['D'].update(fixture=fixture, sha=lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest(),
                           publish_guest=lambda *_: None)
        argv, out = sys.argv, io.StringIO()
        sys.argv = ['confirm-screen.py', str(a.scratch), str(here), *'bdmkl', '--accel', 'kvm', '--case', case, '--console', console]
        try:
            with contextlib.redirect_stdout(out):
                got = screen['main']()
        except RuntimeError as ex:
            got = str(ex)
        finally:
            sys.argv = argv
        return got, out.getvalue()

    fails = 0

    def rule(ok, words):
        nonlocal fails
        print(f'{"PASS" if ok else "FAIL"} I-confirm-SELFTEST: {words}', flush=True)
        fails += not ok

    past = DISK * 2 + LAYOUT
    got = {(case, console): drive(case, console, past, NO_PROMPT if case == 'keys' else LATE)
           for case in NAMED for console in ('serial', 'framebuffer')}
    rule(all(got[k] == (1, f'FAIL {NAMED[k[0]]}\n') for k in got) and len(got) == 8,
         'an entrance row whose guest waits at the layout screen fails by its own rule, on both consoles')
    refused = 'PAX installer / Refused before writing\n'
    faults = {
        'no layout': drive('second', 'serial', DISK * 2, LATE),
        'no second panel': drive('second', 'serial', DISK + LAYOUT, LATE),
        'QEMU ended': drive('second', 'serial', past, 'NOT HALTED: QEMU ended (qemu-run status 134) before a line matching /halt/'),
        'an answer short': drive('second', 'serial', past, LATE, answers=1),
        'refused as well': drive('second', 'serial', past + refused, LATE),
        'layout before the last prompt': drive('second', 'serial', DISK + LAYOUT + DISK, LATE),
        'another accelerator': drive('second', 'serial', past, LATE, accel='tcg'),
    }
    rule(all(isinstance(g, str) and g.startswith('not a verified serial/kvm halt') and not out for g, out in faults.values()),
         f'{len(faults)} other ends without a halt stay setup faults')
    got, out = drive('second', 'serial', past, LATE, touch=True)
    rule(got == 'attached whole images differ' and not out, 'a changed image is reported as that, whatever the screen showed')
    no_write = 'No disks were written.\n'
    green = {
        'second': DISK * 2 + refused + 'Refused before writing: another non-install disk is present. ' + no_write,
        'keys': DISK * 2 + 'No disk selected. Type the displayed disk number.\n' + DISK + 'PAX installer / Cancelled\n' + no_write,
    }
    got = {case: drive(case, 'serial', text, 'HALTED in pax_halt', answers=3 if case == 'keys' else 2) for case, text in green.items()}
    rule(all(got[c] == (0, f'PASS {NAMED[c].split(":")[0]}: serial; exact screen and all attached images unchanged\n') for c in got),
         'a refused disk and a bare Enter that stays still pass')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
