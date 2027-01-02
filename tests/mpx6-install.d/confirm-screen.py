#!/usr/bin/env python3
"""Red-first entrance rows for the opt-in, confirmed installer."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

D = runpy.run_path(str(Path(__file__).with_name('disk-screen.py')))
DISK = 'PAX installer / Choose a disk (read-only)'
LAYOUT = 'PAX installer / Choose a layout (read-only)'
PROMPT = 'Disk choice: '
BEFORE = 'usage: pax-install '
NO_WRITE = 'No disks were written.'
CANCELLED = f'PAX installer / Cancelled\n{NO_WRITE}\n'
NO_DEFAULT = 'No disk selected. Type the displayed disk number.'
NO_TABLE = 'blank disks are not supported yet'
ALIKE = 'another disk has the same model and serial number'
CASES = {
    'keys': ('I-confirm-KEYS', ('data',), 'n\n\nq\n', None),
    'no-table': ('I-confirm-NO-TABLE', ('empty',), 'n\n2\n', NO_TABLE),
    'no-table-dirty': ('I-confirm-NO-TABLE-DIRTY', ('empty',), 'n\n2\n', NO_TABLE),
    'alike': ('I-confirm-ALIKE', ('data', 'data-twin', 'mounted'), 'n\n2\n', ALIKE),
}
# A disk picked among others reaches the layout page that names it: the number it is picked by, and its name.
PICKS = {
    'two': ('I-confirm-PICK-TWO', ('data', 'other'), 2, 'vda'),
    'five': ('I-confirm-PICK-FIVE', ('nvme', 'other', 'other-2', 'other-3', 'data'), 6, 'vdd'),
    'apart': ('I-confirm-PICK-APART', ('data', 'data-twin', 'mounted'), 4, 'vdc'),
}


def refusal(reason):
    return f'PAX installer / Refused before writing\nRefused before writing: {reason}. {NO_WRITE}\n'


def digests(here, name, disks):
    result = {path.name: D['sha'](path) for path in disks}
    (here/name).write_text(''.join(f'{digest}  {disk}\n' for disk, digest in result.items()))
    return result


def boot(repo, here, stick, drives, kernel, leg, accel, inputs):
    log = here/'session.log'
    args = ['--no-screen'] if leg == 'serial' else ['--no-serial', '--keyboard', 'ps2',
            '--cmd', f'screendump {here}/framebuffer.ppm']
    for path, serial in drives:
        args.extend(('--nvme' if path.stem == 'nvme' else '--drive', f'{path};serial={serial}'))
    if inputs is not None:
        keys = here/'keys'
        keys.write_text(inputs)
        args.extend(('--type', str(keys), '--prompt', PROMPT))
    with (here/'halt.log').open('wb') as halt:
        result = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                                 '--elf', str(kernel), '--accel', accel, '--serial', str(log),
                                 '--timeout', '60', '--marker', 'halt', *args, str(stick)],
                                stdout=halt, stderr=halt, timeout=240)
    text = log.read_text(errors='replace').replace('\r\n', '\n')
    meta = log.with_suffix('.log.meta').read_text()
    receipt = (here/'halt.log').read_text()
    if (result.returncode or f'accel: {accel}' not in meta.splitlines()
            or 'qemu-halt: HALTED' not in receipt):
        raise RuntimeError(f'not a verified {leg}/{accel} halt: {here}')
    if leg == 'framebuffer':
        if '-serial none' not in meta:
            raise RuntimeError('framebuffer leg was not run without a UART')
        with (here/'framebuffer.ppm').open('rb') as image:
            if image.readline() != b'P6\n':
                raise RuntimeError('framebuffer capture is not a binary PPM')
    typed = log.with_suffix('.log.typed')
    return text, typed.read_text() if typed.is_file() else ''


def input_receipt(typed, answers, leg, layout_quit):
    lines = typed.splitlines()
    shown = list(answers)
    if layout_quit:
        shown[-1] = '^{Layout choice: } (1 characters)'
    return ([line for line in lines if line.startswith('step ')] ==
            [f'step {i}: {answer}' for i, answer in enumerate(shown, 1)] and
            [line for line in lines if line.startswith('  bytes ')] ==
            [f'  bytes {len(answer) + 1}' for answer in answers] and
            (leg != 'framebuffer' or sum(line == '  key ret' for line in lines)
             == len(answers) - int(layout_quit)))


def check(case, leg, mode, text, typed, same):
    row, _, keys, reason = CASES[case]
    if not same:
        raise RuntimeError('attached whole images differ')
    if mode == 'before':
        if BEFORE not in text or DISK in text or LAYOUT in text or typed:
            raise RuntimeError('no verified old usage without the new screen or typed input')
        print(f'PASS {row}-before-witness: legacy usage; no keys; all attached images unchanged', flush=True)
        problem = 'first confirmed-install disk panel not reached'
    else:
        answers = ['n', '' if case == 'keys' else '2', *(['q'] if mode == 'plant' or case == 'keys' else [])]
        if not input_receipt(typed, answers, leg, mode == 'plant'):
            raise RuntimeError('typed input receipt does not match this case')
        if text.count(DISK) < 2 or text.count(PROMPT) < 2:
            raise RuntimeError('no positive witness for entering the disk panel and navigating to disk 2')
        if mode == 'plant' and (text.count(LAYOUT) < 1 or CANCELLED not in text):
            raise RuntimeError('no positive witness for incorrectly entering layout and quitting')
        if case == 'keys':
            ok = LAYOUT not in text and text.count(NO_DEFAULT) == 1 and CANCELLED in text
            problem = 'bare Enter reached layout or did not remain at disk choice'
        else:
            ok = LAYOUT not in text and text.count(refusal(reason)) == 1
            problem = f'disk was not refused with the reason {reason}'
        if ok:
            if mode == 'plant':
                raise RuntimeError('plant did not break the asserted invariant')
            print(f'PASS {row}: {leg}; exact screen and all attached images unchanged', flush=True)
            return True
        if mode == 'plant':
            print(f'PASS {row}-plant-witness: layout admitted the input; all attached images unchanged', flush=True)
    print(f'FAIL {row}: {problem}', flush=True)
    return False


def check_pick(case, leg, mode, text, typed, same):
    row, _, number, node = PICKS[case]
    if not same:
        raise RuntimeError('attached whole images differ')
    picked = ['n'] * (number - 1) + [str(number)]
    if not input_receipt(typed, picked + ['q'] * (mode == 'normal'), leg, mode == 'normal'):
        raise RuntimeError('typed input receipt does not match this case')
    if text.count(DISK) < number or f'Disk {number} of ' not in text or f': /dev/{node}\n' not in text:
        raise RuntimeError(f'no positive witness that disk {number} was on the screen')
    if mode == 'refused':
        # The disk was on the screen and picked, and the installer ended by itself.
        if LAYOUT in text or NO_WRITE not in text:
            raise RuntimeError('no positive witness for a refusal')
        why = next(line for line in text.split('\n') if line.startswith('Refused before writing: '))
        print(f'FAIL {row}: picking /dev/{node} did not reach its layout: {why}', flush=True)
        return False
    if text.count(f'{LAYOUT}\nDisk: /dev/{node}\n') != 1 or text.count(LAYOUT) != 1 or CANCELLED not in text:
        raise RuntimeError(f'not one layout page, for /dev/{node}, and then a cancellation')
    print(f'PASS {row}: {leg}; disk {number} reached its own layout; all attached images unchanged', flush=True)
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'work', 'installer', 'dt', 'mount', 'kernel', 'limine'):
        p.add_argument(name, type=Path)
    p.add_argument('--accel', choices=('kvm', 'tcg'), required=True)
    p.add_argument('--mode', choices=('normal', 'before', 'plant', 'refused'), default='normal')
    p.add_argument('--case', choices=(*CASES, *PICKS), required=True)
    p.add_argument('--console', choices=('serial', 'framebuffer'), default='serial')
    a = p.parse_args()
    if a.mode == 'before' and a.console != 'serial':
        p.error('before witness uses serial, without sending any keys')
    # `refused` shows a picking row red: what it types ends at a refusal, where the guest halts.
    if (a.case in PICKS) != (a.mode == 'refused') and a.mode != 'normal':
        p.error('mode refused is for the picking cases, before and plant for the others')
    if a.case in PICKS:
        _, names, number, _ = PICKS[a.case]
        keys = 'n\n' * (number - 1) + f'{number}\n' + ('^{Layout choice: }q\n' if a.mode == 'normal' else '')
    else:
        _, names, keys, _ = CASES[a.case]
    here = a.work / a.case / a.console
    stick, empty, data, other, _, mounted = D['fixture'](
        a.repo, here, a.installer, a.dt, a.mount, a.kernel, a.limine,
        screen='guided-install', visits=1, paxpart=a.dt/'paxpart',
        run_prefix='/bin/mount -t tmpfs tmpfs /tmp\n', extra_paths=('/tmp/:1777',))
    if a.case == 'no-table-dirty':
        with empty.open('r+b') as image:
            image.seek(128 * D['MIB'])
            image.write(b'Existing data without a partition table\n')
    images = {'empty': empty, 'data': data, 'other': other, 'mounted': mounted}
    for name, source in (('data-twin', data), ('nvme', other), ('other-2', other), ('other-3', other)):
        if name in names:
            images[name] = here/f'{name}.img'
            shutil.copyfile(source, images[name])
    if 'data-twin' in names:
        # Another disk by what is on it: only the model and the serial number are the same.
        with images['data-twin'].open('r+b') as image:
            image.seek(128 * D['MIB'])
            image.write(b'The other one\n')
    drives = [(images[name], 'SCREEN-' + name.upper().removesuffix('-TWIN')) for name in names]
    disks = [stick, *(p for p, _ in drives)]
    before = digests(here, 'before.sha256', disks)
    if a.mode == 'plant':
        # Re-use the same two initial inputs but quit from the layout, a
        # positive witness that the mutation admitted a forbidden choice.
        keys = ''.join(keys.splitlines(keepends=True)[:2]) + '^{Layout choice: }q\n'
    try:
        text, typed = boot(a.repo, here, stick, drives, a.kernel, a.console,
                           a.accel, None if a.mode == 'before' else keys)
        after = digests(here, 'after.sha256', disks)
    finally:
        D['publish_guest'](f'{a.case}-{a.console}', here)
    verdict = check_pick if a.case in PICKS else check
    return not verdict(a.case, a.console, a.mode, text, typed, before == after)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as ex:
        print(f'FAIL I-confirm-SETUP: {ex}', file=sys.stderr, flush=True)
        sys.exit(2)
