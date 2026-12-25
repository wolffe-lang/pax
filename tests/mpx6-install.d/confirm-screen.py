#!/usr/bin/env python3
"""Red-first entrance rows for the opt-in, confirmed installer."""
import argparse
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

D = runpy.run_path(str(Path(__file__).with_name('disk-screen.py')))
# The confirmed suite's accelerator and bound multiplier (tests/mpx6-confirm); alone: KVM, its bounds.
ACCEL = os.environ.get('PAX_CONFIRM_ACCEL', 'kvm')
FACTOR = int(os.environ.get('PAX_CONFIRM_FACTOR', '1'))
DISK = 'PAX installer / Choose a disk (read-only)'
LAYOUT = 'PAX installer / Choose a layout (read-only)'
PROMPT = 'Disk choice: '
BEFORE = 'usage: pax-install '
NO_WRITE = 'No disks were written.'
CANCELLED = f'PAX installer / Cancelled\n{NO_WRITE}\n'
NO_DEFAULT = 'No disk selected. Type the displayed disk number.'
NO_TABLE = 'blank disks are not supported yet'
SECOND = 'another non-install disk is present'
CASES = {
    'keys': ('I-confirm-KEYS', ('data',), 'n\n\nq\n', None),
    'no-table': ('I-confirm-NO-TABLE', ('empty',), 'n\n2\n', NO_TABLE),
    'no-table-dirty': ('I-confirm-NO-TABLE-DIRTY', ('empty',), 'n\n2\n', NO_TABLE),
    'second': ('I-confirm-SECOND', ('data', 'other'), 'n\n2\n', SECOND),
}


# The two ways tools/qemu-halt gives up on a guest that is still running and waiting; its other ends are faults.
WAITED = re.compile(r"qemu-halt: NOT HALTED: (no line matching /halt/ within |prompt \d+ \('Disk choice: '\) did not come within )")


class NotHalted(RuntimeError):
    """The guest was still waiting when its time was up: what it had printed, and what had been typed."""
    def __init__(self, why, text, typed):
        super().__init__(why)
        self.text, self.typed = text, typed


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
        args.extend(('--drive', f'{path};serial={serial}'))
    if inputs is not None:
        keys = here/'keys'
        keys.write_text(inputs)
        args.extend(('--type', str(keys), '--prompt', PROMPT))
    with (here/'halt.log').open('wb') as halt:
        result = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                                 '--elf', str(kernel), '--accel', accel, '--serial', str(log),
                                 '--timeout', str(60 * FACTOR), '--marker', 'halt', *args, str(stick)],
                                stdout=halt, stderr=halt, timeout=240 * FACTOR)
    text = log.read_text(errors='replace').replace('\r\n', '\n')
    meta = log.with_suffix('.log.meta').read_text()
    receipt = (here/'halt.log').read_text()
    typed = log.with_suffix('.log.typed')
    typed = typed.read_text() if typed.is_file() else ''
    if (result.returncode == 1 and f'accel: {accel}' in meta.splitlines() and WAITED.search(receipt)
            and (leg != 'framebuffer' or '-serial none' in meta)):
        raise NotHalted(f'not a verified {leg}/{accel} halt: {here}', text, typed)
    if (result.returncode or f'accel: {accel}' not in meta.splitlines()
            or 'qemu-halt: HALTED' not in receipt):
        raise RuntimeError(f'not a verified {leg}/{accel} halt: {here}')
    if leg == 'framebuffer':
        if '-serial none' not in meta:
            raise RuntimeError('framebuffer leg was not run without a UART')
        with (here/'framebuffer.ppm').open('rb') as image:
            if image.readline() != b'P6\n':
                raise RuntimeError('framebuffer capture is not a binary PPM')
    return text, typed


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


def past_refusal(case, leg, text, typed):
    """The row's own red when the installer went past its refusal: the layout screen, which waits and never halts."""
    row, _, _, reason = CASES[case]
    if (not input_receipt(typed, ['n', '' if case == 'keys' else '2'], leg, False) or text.count(DISK) < 2
            or LAYOUT not in text or text.index(LAYOUT) < text.rindex(PROMPT)
            or 'PAX installer / Refused before writing' in text):
        return ''
    missed = 'bare Enter did not stay at the disk choice' if case == 'keys' else f'not refused with "{reason}"'
    return f'FAIL {row}: {missed}: the layout screen opened'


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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'work', 'installer', 'dt', 'mount', 'kernel', 'limine'):
        p.add_argument(name, type=Path)
    p.add_argument('--accel', choices=('kvm', 'tcg'), required=True)
    p.add_argument('--mode', choices=('normal', 'before', 'plant'), default='normal')
    p.add_argument('--case', choices=tuple(CASES), required=True)
    p.add_argument('--console', choices=('serial', 'framebuffer'), default='serial')
    a = p.parse_args()
    if a.mode == 'before' and a.console != 'serial':
        p.error('before witness uses serial, without sending any keys')
    _, names, keys, _ = CASES[a.case]
    here = a.work / a.case / a.console
    stick, empty, data, other, _, _ = D['fixture'](
        a.repo, here, a.installer, a.dt, a.mount, a.kernel, a.limine,
        screen='guided-install', visits=1, paxpart=a.dt/'paxpart',
        run_prefix='/bin/mount -t tmpfs tmpfs /tmp\n', extra_paths=('/tmp/:1777',))
    if a.case == 'no-table-dirty':
        with empty.open('r+b') as image:
            image.seek(128 * D['MIB'])
            image.write(b'Existing data without a partition table\n')
    images = {'empty': empty, 'data': data, 'other': other}
    drives = [(images[name], f'SCREEN-{name.upper()}') for name in names]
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
    except NotHalted as ex:
        problem = past_refusal(a.case, a.console, ex.text, ex.typed) if a.mode == 'normal' else ''
        if not problem:
            raise
        if digests(here, 'after.sha256', disks) != before:
            raise RuntimeError('attached whole images differ') from ex
        print(problem, flush=True)
        return 1
    finally:
        D['publish_guest'](f'{a.case}-{a.console}', here)
    return not check(a.case, a.console, a.mode, text, typed, before == after)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as ex:
        print(f'FAIL I-confirm-SETUP: {ex}', file=sys.stderr, flush=True)
        sys.exit(2)
