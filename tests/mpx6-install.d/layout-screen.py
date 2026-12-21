#!/usr/bin/env python3
"""Read-only installer layout witness, using the same live-disk fixture and QEMU harness."""
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

D = runpy.run_path(str(Path(__file__).with_name('disk-screen.py')))
TITLE = 'PAX installer / Choose a layout (read-only)'
PROMPT = 'Layout choice: '
LOST = 'Contents that would be lost:\n  Partition 1: ext2 label "Archive".\n  Partition 2: ext3 label "Projects".\n'


def panel(dev, *lines):
    return '\n'.join((TITLE, f'Disk: /dev/{dev}', '1. Whole disk (ext3, default)', *lines,
                      'Keys: n/p next/previous, layout number selects, q quits.', PROMPT))


def goldens():
    return {
        'blank': panel('vda', 'Preview unavailable: No GPT partition table was found.',
                       '  gpt-protective-mbr: lba=0; expected a protective entry covering the disk',
                       'No layout is selectable.'),
        'mbr': panel('vdc', 'Preview unavailable: The disk uses MBR, not GPT.',
                     '  gpt-hybrid-mbr: lba=0 slot=1', 'No layout is selectable.'),
        'data': panel('vdb', 'Before (would remove):',
                      '  1. LBA 2048-34815; 16 MiB; ext2 label "Archive"',
                      '  2. LBA 34816-67583; 16 MiB; ext3 label "Projects"',
                      'After (would create):',
                      '  3. LBA 2048-4095; 1 MiB; BIOS boot',
                      '  1. LBA 4096-135167; 64 MiB; EFI system (FAT32)',
                      '  2. LBA 135168-524247; 194540 KiB; root (ext3)',
                      *LOST.splitlines()),
    }


def panels(text):
    return re.findall(re.escape(TITLE) + r'\n.*?\n' + re.escape(PROMPT), text, re.S)


def write_keys(path, mode):
    d, l = D['PROMPT'], PROMPT
    data = [(d, k) for k in 'nn3']
    if mode == 'plant':
        keys = data + [(l, '1')]
    else:
        keys = ([(d, k) for k in '1n2'] + [(l, k) for k in ('', '1', 'q')]
                + [(d, k) for k in 'nnnn5n6ppp3'] + [(l, k) for k in ('', 'n', 'p', 'x', '1')]
                + [(d, k) for k in 'nnn4'] + [(l, k) for k in ('1', 'q')])
    path.write_text(''.join(f'^{{{prompt}}}{key}\n' for prompt, key in keys))


def check(repo, work, installer, dt, mount, kernel, limine, accel, mode):
    work.mkdir(parents=True, exist_ok=False)
    failed = []

    def row(label, ok, message):
        print(f'{"PASS" if ok else "FAIL"} {label}: {message}', flush=True)
        if not ok:
            failed.append(label)

    for leg in (('serial', 'framebuffer') if mode == 'normal' else ('serial',)):
        here = work/leg
        disks = D['fixture'](repo, here, installer, dt, mount, kernel, limine,
                             screen='layout', visits=1 if mode == 'plant' else 3,
                             paxpart=Path(os.environ.get('PAX_LAYOUT_PART', dt/'paxpart')))
        before = {p.name: D['sha'](p) for p in disks}
        keys, log = here/'keys', here/'session.log'
        write_keys(keys, mode)
        args = ['--no-screen'] if leg == 'serial' else ['--no-serial', '--keyboard', 'ps2']
        for disk in disks[1:]:
            args.extend(('--drive', f'{disk};serial=SCREEN-{disk.stem.upper()}'))
        if leg == 'framebuffer':
            args.extend(('--cmd', f'screendump {here}/framebuffer.ppm'))
        with (here/'halt.log').open('wb') as f:
            boot = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                                   '--elf', str(kernel), '--accel', accel, '--serial', str(log),
                                   '--timeout', '75', '--type', str(keys), '--prompt', D['PROMPT'],
                                   '--marker', 'halt', *args, str(disks[0])], stdout=f, stderr=f, timeout=500)
        text = log.read_text(errors='replace').replace('\r\n', '\n')
        after = {p.name: D['sha'](p) for p in disks}
        for label, digests in [('before', before), ('after', after)]:
            (here/f'{label}.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in digests.items()))
        if not panels(text):
            if mode == 'before' and 'usage: pax-install' not in text:
                row('I-layout-SETUP', False, 'old installer usage did not run')
            else:
                row('I-layout-GOLDEN', False, 'first layout panel not reached')
            break
        others = ('  2. LBA 34816-67583; 16 MiB; ext3 label "Projects"' in text and
                  'Selected whole-disk layout (ext3) for /dev/vdb. No changes made.' in text)
        if mode == 'plant' and (not others or boot.returncode != 0 or '  Partition 1: ext2 label "Archive".' not in text):
            row('I-layout-SETUP', False, 'plant did not otherwise complete its preview')
        row('I-layout-LOSS', LOST in text, f'{leg} both existing filesystems named' if LOST in text
            else 'partition 2 filesystem label missing from would-be-lost list')
        row('I-layout-DIGEST', after == before, f'{leg} all six images byte-identical')
        if mode == 'plant':
            break
        gs = goldens()
        row('I-layout-GOLDEN', panels(text) == [gs['blank']]*3 + [gs['data']]*5 + [gs['mbr']]*2,
            f'{leg} exact whole-disk preview and readable blank/MBR refusals')
        messages = ('No layout selected. Type the displayed layout number.', 'No layout is selectable for this disk.',
                    'Use n, p, q or the displayed layout number.', 'Already at the last page.', 'Already at the first page.',
                    'Disk 1 is not selectable: install medium.', 'Disk 5 is not selectable: partition table could not be verified.',
                    'Disk 6 is not selectable: contains a mounted filesystem.')
        row('I-layout-KEYS', boot.returncode == 0 and others and all(m in text for m in messages) and
            text.count('Selected whole-disk layout') == 1 and
            (leg != 'framebuffer' or (here/'framebuffer.ppm').is_file()),
            f'{leg} explicit choice, paging, cancel and no bypass of disk protections')
    return bool(failed)


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        g = goldens()
        assert panels('\n'.join(g.values())) == list(g.values())
        mutation = g['data'].replace('  Partition 2: ext3 label "Projects".\n', '')
        assert LOST not in mutation and '  2. LBA 34816-67583; 16 MiB; ext3 label "Projects"' in mutation
        print('PASS I-layout-selftest: exact panels and loss-list mutation')
    else:
        try:
            sys.exit(check(*map(Path, sys.argv[1:8]), sys.argv[8], sys.argv[9]))
        except Exception as error:
            print('FAIL I-layout-SETUP:', error, flush=True)
            raise
