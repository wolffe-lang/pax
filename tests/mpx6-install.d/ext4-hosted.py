#!/usr/bin/env python3
"""Run the ext4 rescue and counted-boot witnesses with their old-code controls.

Use the existing installed image for rescue, never as a writable guest drive.
The deterministic dirty root carries a committed, uncheckpointed transaction.
It tests replay, not when a guest or its disk actually makes a write durable.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

D = Path(__file__).resolve().parent
JOURNAL = D.parents[1] / 'tools/mkjournal'
OFFSET = 514 * 1024 * 1024
MARKER = '/root/replay-marker'
ADOPTION = 'adoption: the boot action ended 1: pax-boot: sync refused: boot-config-modified:'


def require(ok, why):
    if not ok:
        raise ValueError(why)


def oracle(*args):
    return subprocess.run(args, capture_output=True, check=True, timeout=60).stdout


def dirty_copy(work, source):
    disk = work / 'dirty.img'
    oracle('cp', '--sparse=always', source, disk)
    device = f'{disk}?offset={OFFSET}'
    (work / 'before').write_bytes(b'before\n')
    subprocess.run(['debugfs', '-w', '-R', f'write before {MARKER}', device], cwd=work,
                   capture_output=True, check=True, timeout=60)
    block = int(oracle('debugfs', '-R', f'bmap {MARKER} 0', device))
    require(block > 0, 'the marker has no data block')
    spec = work / 'journal.txt'
    spec.write_text(f'start 71 1\ntx\npatch {block} 0 6166746572210a\ncommit\nrecover\n')
    oracle(JOURNAL, disk, '--offset', str(OFFSET), spec)
    dump = oracle(JOURNAL, disk, '--offset', str(OFFSET), '--dump')
    require(f'tx 71: 1 tags [{block}], 0 revoked'.encode() in dump, 'missing committed marker update')
    require(oracle('debugfs', '-R', f'cat {MARKER}', device) == b'before\n', 'marker already checkpointed')
    print(f'committed sequence 71, marker block {block}, home still before', flush=True)
    return disk


def command(log, cmd, expected):
    start = time.monotonic()
    with log.open('w') as out:
        status = subprocess.run([sys.executable, '-I', '-B', *cmd], stdout=out, stderr=subprocess.STDOUT,
                                env=dict(os.environ, PAX_SMP='4', PAX_TRIAL_TCG4='1')).returncode
    text = log.read_text(errors='replace')
    print(f'{log.stem}: {time.monotonic() - start:.3f}s, exit {status}', flush=True)
    require(status == expected, f'{log.name}: exit {status}, expected {expected}: {text[-800:]}')
    return text


def rescue_row(text, serial, state, old):
    label = f'PR-install-ext4-{state}'
    outcomes = [line for line in text.splitlines() if line.startswith(('PASS ', 'FAIL '))]
    if old:
        hashes = re.findall(r'^(?:before|after) ([0-9a-f]{64})$', text, re.M)
        require(len(outcomes) == 1 and outcomes[0].startswith(f'FAIL {label}: mount refused:')
                and 'MOUNT-1' in serial and 'mount(2) of /dev/vda2 at /mnt/target: EINVAL' in serial
                and 's_feature_incompat extent' in serial and '0 writes (0 sectors)' in serial
                and len(hashes) == 2 and hashes[0] == hashes[1], f'{label}: wrong control failure: {text[-800:]}')
    else:
        require(outcomes == [f'PASS {label}: mounted read-write, wrote, unmounted; PAX and Linux checkers clean'],
                f'{label}: missing verdict: {text[-800:]}')


def rescue(a, work):
    for state, disk in [('clean', a.image), ('dirty', dirty_copy(work, a.image))]:
        with disk.open('rb') as stream:
            original = hashlib.file_digest(stream, 'sha256').hexdigest()
        for old in (True, False):
            name = f'{state}-' + ('old' if old else 'current')
            sub = work / name
            args = [D / 'rescue-root.py', sub, disk, 'ext4', a.kernel, a.old if old else a.bin, '--accel', 'tcg']
            if state == 'dirty':
                args.append('--dirty')
            text = command(a.work / f'{name}.log', args, int(old))
            serial = shutil.copyfile(sub / 'serial', a.work / f'{name}.serial').read_text(errors='replace')
            meta = shutil.copyfile(sub / 'serial.meta', a.work / f'{name}.meta').read_text()
            require('accel: tcg' in meta and '-smp 4' in meta, f'{name}: not TCG with 4 CPUs')
            require(f'before {original}' in text, f'{name}: did not start with the expected disk')
            rescue_row(text, serial, state, old)
            if state == 'dirty' and not old:
                got = oracle('debugfs', '-R', f'cat {MARKER}', sub / 'root.img')
                require(got == b'after!\n', f'the committed marker was not replayed: {got!r}')
            shutil.rmtree(sub)
        print(f'CONTROL {state}: old ext2 request refused with EINVAL, zero writes', flush=True)
    print('PASS I-ext4-rescue-tcg: clean and committed dirty roots writable, marker replayed, both old mounts refused')


def trial_row(text, old, legacy):
    lines = [line for line in text.splitlines() if line.startswith(('PASS ', 'FAIL ', 'PB-END '))]
    if old and not legacy:
        names = ('BT1-ext4 trial-bound-bios', 'BT2-ext4 confirmed-bios')
        require(len(lines) == 3 and lines[-1] == 'PB-END fail 2' and
                all(line.startswith(f'FAIL {name}: {ADOPTION}') for name, line in zip(names, lines)),
                f'expected two adoption refusals, got {lines!r}')
    else:
        want = ['PASS BT2 confirmed-bios'] if legacy else ['PASS BT1-ext4 trial-bound-bios', 'PASS BT2-ext4 confirmed-bios']
        require([line.split(':', 1)[0] for line in lines] == want + ['PB-END ok'], f'trial verdicts: {lines!r}')


def trials(a, work):
    for name, old, legacy in [('adoption-old', True, False), ('legacy-old', True, True), ('trial-current', False, False)]:
        # Keep the monitor socket below Linux's AF_UNIX path bound.
        sub = work / 't'
        mode = '--trial-ext3-confirm' if legacy else '--trial-ext4'
        program = (a.old if old else a.bin) / 'pax-boot'
        args = [D / 'pax-boot.py', program, sub, a.bin, mode, a.kernel, a.test_kernel, a.limine, 'bios']
        text = command(a.work / f'{name}.log', args, int(old and not legacy))
        trial_row(text, old, legacy)
        runs = sorted(sub.glob('*/run/qemu.args'))
        require(len(runs) == (1 if legacy else 0 if old else 2), f'{name}: wrong number of launched guests')
        for args_file in runs:
            require('-accel tcg -cpu max -smp 4' in args_file.read_text(), 'trial was not TCG with 4 CPUs')
            shutil.copyfile(args_file.with_name('serial.log'), a.work / (args_file.parents[1].name + '.serial'))
        shutil.rmtree(sub)
    print('CONTROL BT1-ext4 BT2-ext4: old adoption refused boot-config-modified, old ext3 confirmed')
    print('PASS I-ext4-trial-tcg: BIOS rollback and confirmation, old ext4 adoption refused, old ext3 confirmed')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('family', choices=['rescue', 'trials'])
    for arg in ('work', 'image', 'kernel', 'test_kernel', 'limine', 'bin', 'old'):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.work) as scratch:
        try:
            (rescue if a.family == 'rescue' else trials)(a, Path(scratch))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            sys.exit(f'FAIL I-ext4-{a.family}-tcg: {exc}')
