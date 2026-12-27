#!/usr/bin/env python3
"""The provenance and BIOS refusal rows' verdict self-test (tests/mpx6-confirm's artifacts group).

    refusal-selftest.py SCRATCH [--dry]

As screen-selftest.py, for the two other drivers whose refusal an installer can go past: tests/mpx6-install.d's
provenance.py (an unproven boot medium that reaches the layout screen waits there and never halts) and
mapped-writer.py (a BIOS request refused without its exact words). Each must fail by its rule's name on exactly that
evidence, and by its setup fault on any other. Stand-in images, receipts and console text in SCRATCH; nothing boots.
Prints one PASS or FAIL I-confirm-SELFTEST line a rule; exit 0 or 1.
"""
import argparse
import contextlib
import io
import json
from pathlib import Path
import runpy
import sys

INSTALL = Path(__file__).resolve().parent.parent / 'mpx6-install.d'
IDS = ('11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222')
RECORD = 'boot: /boot/initramfs.cpio from a disk: partition 1, GPT disk {}, partition {}'.format(*IDS)
PANELS = ('PAX installer / Choose a disk (read-only)\nDisk 1 of 2: /dev/sda\nSerial: "paxboot"\nDisk choice: '
          'PAX installer / Choose a disk (read-only)\nDisk 2 of 2: /dev/vda\nSerial: "SCREEN-DATA"\nDisk choice: ')
LAYOUT = 'PAX installer / Choose a layout (read-only)\nLayout choice: '
REFUSED = ('PAX installer / Refused before writing\nRefused before writing: boot medium provenance could not be verified. '
           'No disks were written.\n')
SEEN = {'optical': 'PROVENANCE current kernel disk records 0\n',
        'cleared': f'PROVENANCE before-clear {RECORD}\nPROVENANCE clear witnessed\nPROVENANCE current kernel disk records 0\n'}
ROW = {'optical': 'I-confirm-PROVENANCE', 'cleared': 'I-confirm-PROVENANCE-MISSING'}
LATE = 'NOT HALTED: no line matching /halt/ within 65s'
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
receipt = (end / 'receipt').read_text()
print('qemu-halt: ' + receipt, file=sys.stderr)
sys.exit(0 if receipt.startswith('HALTED') else 1)
'''


def drive_main(module, argv):
    """(main()'s status, or its setup fault's text; what it printed)"""
    saved, out = sys.argv, io.StringIO()
    sys.argv = [str(x) for x in argv]
    try:
        with contextlib.redirect_stdout(out):
            got = module['main']()
    except RuntimeError as ex:
        got = str(ex)
    finally:
        sys.argv = saved
    return got, out.getvalue()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('scratch', type=Path)
    p.add_argument('--dry', action='store_true')
    a = p.parse_args()
    if a.dry:
        print('WOULD CHECK I-confirm-SELFTEST: a provenance or BIOS row past its refusal fails by its rule, not as a setup fault')
        return 0
    end = a.scratch / 'tools/end'
    end.mkdir(parents=True)
    (a.scratch / 'tools/qemu-halt').write_text(HALT % sys.executable)
    (a.scratch / 'tools/qemu-halt').chmod(0o755)
    count = fails = 0

    def rule(ok, words):
        nonlocal fails
        print(f'{"PASS" if ok else "FAIL"} I-confirm-SELFTEST: {words}', flush=True)
        fails += not ok

    def provenance(case, text, receipt=LATE, answers=('n', '2'), touch=False, meta='accel: kvm\nfirmware: bios\n'):
        nonlocal count
        count += 1
        typed = ''.join(f'step {i}: {s}\n  bytes {len(s) + 1}\n' for i, s in enumerate(answers, 1))
        for name, body in (('session.log', text), ('session.log.typed', typed), ('receipt', receipt),
                           ('session.log.meta', meta + ('media=cdrom\n' if case == 'optical' else ''))):
            (end / name).write_text(body)
        (end / 'touch').unlink(missing_ok=True)
        if touch:
            (end / 'touch').touch()
        module = runpy.run_path(str(INSTALL / 'provenance.py'))

        def fixture(repo, work, *_, **__):
            work.mkdir(parents=True)
            images = [work / f'{name}.img' for name in ('stick', 'empty', 'data', 'other')]
            for image in images:
                image.write_bytes(image.name.encode())
            return (*images, None, None)

        module['D'].update(fixture=fixture, publish_guest=lambda *_: None, run=lambda *args: Path(args[-1]).write_bytes(b'iso'))
        module['main'].__globals__['guid_pair'] = lambda image: IDS
        return drive_main(module, ['provenance.py', a.scratch, a.scratch / f'prov-{count}', *'bdmklw', '--case', case, '--mode', 'fixed'])

    got = {case: provenance(case, SEEN[case] + PANELS + LAYOUT) for case in ROW}
    rule(all(got[c] == (1, f'FAIL {ROW[c]}: unproven boot medium not refused: the layout screen opened\n') for c in ROW),
         'an unproven boot medium whose guest waits at the layout screen fails by its own rule')
    past = SEEN['optical'] + PANELS + LAYOUT
    halt = 'no verified firmware-specific kvm halt'
    faults = {
        'no layout': (provenance('optical', SEEN['optical'] + PANELS), halt),
        'an answer short': (provenance('optical', past, answers=('n',)), halt),
        'QEMU ended': (provenance('optical', past, 'NOT HALTED: QEMU ended (qemu-run status 134) before a line matching /halt/'), halt),
        'refused as well': (provenance('optical', past + REFUSED), halt),
        'other firmware': (provenance('optical', past, meta='accel: kvm\nfirmware: uefi\n'), halt),
        'a boot record present': (provenance('optical', f'PROVENANCE current {RECORD}\n' + past), 'optical boot unexpectedly yielded disk provenance'),
        'no clear witnessed': (provenance('cleared', SEEN['optical'] + PANELS + LAYOUT), 'no genuine boot record observed and cleared in this guest'),
        'a changed image': (provenance('optical', past, touch=True), 'unexpected write or changed attached image'),
    }
    rule(all(g == (why, '') for g, why in faults.values()), f'{len(faults)} other ends of a provenance guest stay setup faults')
    got = provenance('optical', SEEN['optical'] + PANELS + REFUSED, 'HALTED in pax_halt')
    rule(got == (0, 'PASS I-confirm-PROVENANCE: named provenance refusal before layout; images unchanged\n'),
         'an unproven boot medium that is refused still passes')

    m = runpy.run_path(str(INSTALL / 'mapped-writer.py'))
    held, words, plan, block = m['CONTENDED'], m['BIOS_REFUSAL'], m['BIOS_PREFLIGHT'], m['BLOCK']

    def bios(*lines):
        nonlocal count
        count += 1
        here = a.scratch / f'bios-{count}/bios'
        here.mkdir(parents=True)
        for name in ('live.img', 'data.img'):
            (here / name).write_bytes(name.encode())
        live, data = m['dig'](here / 'live.img'), m['dig'](here / 'data.img')
        (here / 'prediction.json').write_text(json.dumps({'live': live, 'target_before': data, 'target_after': data}))
        module = runpy.run_path(str(INSTALL / 'mapped-writer.py'))
        module['C'].update(boot=lambda *_: '\n'.join(lines) + '\n')
        module['D'].update(publish_guest=lambda *_: None)
        return drive_main(module, ['mapped-writer.py', a.scratch, here.parent, *'cdmklw', '--family', 'BIOS', '--boot-prepared'])

    rule(bios(held, plan, held, block) == (1, 'FAIL I-confirm-BIOS-PREFLIGHT: a BIOS request was refused without its exact words\n'),
         'a BIOS request refused without its words fails by its own rule')
    fault = 'BIOS did not refuse before spawn with the guided-installer message and a real active claim'
    others = [bios(plan, held, block), bios(held, held, block), bios(held, plan, held), bios(held, words, words, plan, held, block),
              bios(held, plan, words, held, block), bios(held, plan, held, block, 'FAIL I-confirm-OTHER: x')]
    rule(all(g == (fault, '') for g in others), f'{len(others)} other BIOS receipts stay setup faults')
    got = bios(held, words, plan, held, block)
    rule(got == (0, 'PROVED BIOS: candidate; real guest halt, exact receipts and whole-image prediction\n'),
         'a BIOS request refused with its words still passes')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
