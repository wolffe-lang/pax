#!/usr/bin/env python3
"""Read-only installer layout witness, using the same live-disk fixture and QEMU harness."""
import os
from pathlib import Path
import re
import runpy
import sys

D = runpy.run_path(str(Path(__file__).with_name('disk-screen.py')))
TITLE = 'PAX installer / Choose a layout (read-only)'
PROMPT = 'Layout choice: '
BASELINE = 'FAIL I-layout-GOLDEN: first layout panel not reached'
PLANT = 'FAIL I-layout-LOSS: partition 2 filesystem label missing from would-be-lost list'
SELECT_DATA = 'Selected whole-disk layout (ext3) for /dev/vdb. No changes made.'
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


def key_session(mode):
    d, l = D['PROMPT'], PROMPT
    if mode == 'plant':
        keys = [(d, k) for k in 'nnn4'] + [(l, '1')]
    else:
        keys = ([(d, k) for k in '1n2n3'] + [(l, k) for k in ('', '1', 'q')]
                + [(d, k) for k in 'nnnnn6pp4'] + [(l, k) for k in ('', 'n', 'p', 'x', '1')]
                + [(d, k) for k in 'nnnn5'] + [(l, k) for k in ('1', 'q')])
    return ''.join(f'^{{{prompt}}}{key}\n' for prompt, key in keys)


def proof(mode, text, halted, unchanged, typed):
    if not halted:
        return 'guest did not reach a verified halt'
    if not unchanged:
        return 'a fixture image changed'
    if mode == 'before':
        if 'usage: pax-install ' not in text or panels(text) or D['panels'](text):
            return 'no old installer usage without preview panels'
        return ''
    mutated = goldens()['data'].replace('  Partition 2: ext3 label "Projects".\n', '')
    keys = key_session('plant').splitlines()
    expected_typed = ''.join(f'step {i}: {row[:row.index("}")+1]} (1 characters)\n  bytes 2\n'
                             for i, row in enumerate(keys, 1))
    if (panels(text) != [mutated] or text.count(SELECT_DATA) != 1 or
        text.index(SELECT_DATA) < text.index(PROMPT) or typed != expected_typed):
        return 'missing positive witness that partition 2 is in the draft, only its loss row is missing, and the layout was selected'
    return ''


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
                             screen='layout', visits=3 if mode == 'normal' else 1,
                             paxpart=Path(os.environ.get('PAX_LAYOUT_PART', dt/'paxpart')))
        before = {p.name: D['sha'](p) for p in disks}
        keys = None
        (here/'before.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in before.items()))
        if mode != 'before':
            keys = here/'keys'
            keys.write_text(key_session(mode))
        try:
            boot, text = D['boot_session'](repo, here, kernel, disks, leg, accel, keys, seconds=75)
            after = {p.name: D['sha'](p) for p in disks}
            (here/'after.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in after.items()))
        finally:
            D['publish_guest'](leg, here)
        if mode != 'normal':
            typed = here/'session.log.typed'
            issue = proof(mode, text, boot, after == before, typed.read_text() if typed.is_file() else '')
            if issue:
                row('I-layout-CONTROL', False, issue)
            else:
                print(f'PASS I-layout-{mode}-witness: verified halt, positive witness and six unchanged images', flush=True)
                print(BASELINE if mode == 'before' else PLANT, flush=True)
                failed.append(mode)
            break
        others = ('  2. LBA 34816-67583; 16 MiB; ext3 label "Projects"' in text and SELECT_DATA in text)
        row('I-layout-LOSS', LOST in text, f'{leg} both existing filesystems named' if LOST in text
            else 'partition 2 filesystem label missing from would-be-lost list')
        row('I-layout-DIGEST', after == before, f'{leg} all six images byte-identical')
        gs = goldens()
        row('I-layout-GOLDEN', panels(text) == [gs['blank']]*3 + [gs['data']]*5 + [gs['mbr']]*2,
            f'{leg} exact whole-disk preview and readable blank/MBR refusals')
        messages = ('No layout selected. Type the displayed layout number.', 'No layout is selectable for this disk.',
                    'Use n, p, q or the displayed layout number.', 'Already at the last page.', 'Already at the first page.',
                    'Disk 1 is not selectable: install medium.', 'Disk 6 is not selectable: partition table could not be verified.',
                    'Disk 2 is not selectable: contains a mounted filesystem.')
        row('I-layout-KEYS', boot and others and all(m in text for m in messages) and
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
        old = 'usage: pax-install [--inventory]\nhalt\n'
        selected = mutation + '1\n' + SELECT_DATA + '\nhalt\n'
        typed = ''.join(f'step {i}: ^{{{prompt}}} (1 characters)\n  bytes 2\n'
                        for i, prompt in enumerate([D['PROMPT']]*4 + [PROMPT], 1))
        assert not proof('before', old, True, True, '')
        assert proof('before', old, False, True, '')
        assert proof('before', 'halt\n', True, True, '')
        assert proof('before', old + selected, True, True, '')
        assert not proof('plant', selected, True, True, typed)
        assert proof('plant', selected.replace(SELECT_DATA, 'No layout selected.'), True, True, typed)
        assert proof('plant', selected.replace('    ext3', ''), False, True, typed)
        assert proof('plant', selected, True, False, typed)
        assert proof('plant', selected, True, True, typed[:-1])
        assert proof('plant', g['data'] + '\n' + SELECT_DATA, True, True, typed)
        print('PASS I-layout-selftest: baseline and loss mutation positive witnesses with negative stubs')
    else:
        try:
            sys.exit(check(*map(Path, sys.argv[1:8]), sys.argv[8], sys.argv[9]))
        except Exception as error:
            print('FAIL I-layout-SETUP:', error, flush=True)
            raise
