#!/usr/bin/env python3
"""Boot the real rescue mount command on a disposable copy of an installed disk.

rescue-root.py WORK DISK PROFILE KERNEL BIN [--dirty] [--repair-count] [--accel kvm|tcg]

BIN contains a static shell as sh, paxgpt, pax-rescue and
fsck.ext2. The disk must be a PAX install, not an unpartitioned filesystem.
--dirty takes a cut disk with committed journal transactions. --repair-count
plants a single bad free-block count on the copy, for an offline repair.
The original is never attached to QEMU. Require e2fsprogs on PATH.
"""
import argparse
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import sys

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
MIB = 1 << 20


def run(*args):
    p = subprocess.run(args, capture_output=True, timeout=300)
    if p.returncode:
        raise ValueError(f'{args[0]} exit {p.returncode}: {(p.stdout + p.stderr)[-500:]!r}')
    return p.stdout


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def extract(disk, root, profile):
    start = (514 if profile == 'ext4' else 66) * MIB
    with disk.open('rb') as src, root.open('wb') as dst:
        src.seek(1024 + 128 + 32)
        first, last = struct.unpack('<QQ', src.read(16))
        if first * 512 != start or last < first or (last + 1) * 512 > disk.stat().st_size:
            raise ValueError('wrong partition 2 bounds')
        src.seek(start)
        left = (last + 1) * 512 - start
        dst.truncate(left)
        while left:
            piece = src.read(min(left, MIB))
            if not piece:
                raise ValueError('short partition read')
            if piece.count(0) != len(piece):
                dst.write(piece)
            else:
                dst.seek(len(piece), 1)
            left -= len(piece)
    return start


def witness(args):
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    source = args.disk.resolve()
    disk, root, serial = work / 'copy.img', work / 'root.img', work / 'serial'
    if not source.is_file() or source in (disk, root):
        raise ValueError('expected an independent regular image')
    run('cp', '--sparse=always', source, disk)
    offset = extract(disk, root, args.profile)
    header = run('dumpe2fs', '-h', root).decode()
    features = set(re.search(r'^Filesystem features:\s+(.+)$', header, re.M)[1].split())
    if ('extent' in features) != (args.profile == 'ext4') or ('has_journal' in features) != (args.profile != 'ext2'):
        raise ValueError('wrong filesystem features')
    if args.dirty:
        if 'needs_recovery' not in features or not re.search(r'^Journal start:\s+[1-9]\d*$', header, re.M):
            raise ValueError('no dirty journal to replay')
    else:
        run('e2fsck', '-fn', root)
    if not run('debugfs', '-R', 'cat /etc/pax-install/manifest', root).startswith(b'pax-install manifest v1\n'):
        raise ValueError('missing installer manifest')
    if args.repair_count:
        with disk.open('r+b') as f:
            f.seek(offset + 1024 + 12)
            count = struct.unpack('<I', f.read(4))[0]
            f.seek(offset + 1024 + 12)
            f.write(struct.pack('<I', count + 1))
    before = digest(disk)
    print('before', before, flush=True)
    (work / 'run').write_text('/bin/sh /rescue.sh\n')
    repair = '/bin/fsck.ext2 -fy /dev/vda2\necho REPAIR-$?\n' if args.repair_count else ''
    (work / 'session').write_text(repair + '''/bin/pax-rescue mount
rc=$?
echo MOUNT-$rc
if [ "$rc" = 0 ]; then
    /bin/pax-rescue status
    echo rescue-write > /mnt/target/root/rescue-note
    echo WRITE-$?
    /bin/pax-rescue umount
    echo UMOUNT-$?
fi
''')
    run(TOOLS / 'mkinitramfs', work / 'init.cpio', '/tmp/:1777', '/mnt/target/',
        f'/etc/pax-run={work}/run:644', f'/rescue.sh={work}/session:644',
        *(f'/bin/{n}={args.bin.resolve()}/{n}:755' for n in ('paxgpt', 'sh', 'pax-rescue', 'fsck.ext2')))
    run(TOOLS / 'mkimage', '--conf', TOOLS.parent / 'boot/limine-initramfs.conf', '--add', work / 'init.cpio',
        'initramfs.cpio', args.kernel, work / 'boot.iso')
    # Four TCG probes together took at most 34.2 s in five trials (10.1 s
    # for one). Allow over twice the whole group for each hosted guest.
    timeout = '90' if args.accel == 'tcg' else '180'
    run(TOOLS / 'qemu-halt', '--accel', args.accel, '--firmware', 'bios', '--serial', serial, '--elf', args.kernel,
        '--marker', 'halt', '--timeout', timeout, '--qemu', '-m', '--qemu', '1536M', '--drive',
        f'{disk};serial=RESCUETEST', work / 'boot.iso')
    text = serial.read_text(errors='replace').replace('\r', '')
    print('after', digest(disk), flush=True)
    if 'MOUNT-0' not in text:
        why = [l for l in text.splitlines() if 'refused' in l or 'MOUNT-' in l]
        raise ValueError(f'mount refused: {why[:4]}')
    if args.dirty and not re.search(r'vda2: recovering the journal: [1-9]\d* transaction', text):
        raise ValueError('mount did not replay a committed transaction')
    if args.repair_count and ('REPAIR-1' not in text or 'free count field 12' not in text):
        raise ValueError('missing offline free-count repair')
    # The original rescue client asks for ext2 on ext3. The mount table
    # reports that requested name even though the journal is active.
    asked = 'ext4' if args.profile == 'ext4' else 'ext2'
    if args.profile != 'ext2' and not re.search(r'^journal: vda2: [1-9]\d* commits?', text, re.M):
        raise ValueError('the rescue write did not use the journal')
    if not re.search(r'^mount: /dev/vda2 /mnt/target '+asked+r' rw[, ]', text, re.M):
        raise ValueError('wrong mounted profile or read-only')
    if 'WRITE-0' not in text or 'UMOUNT-0' not in text:
        raise ValueError('write or unmount failed')
    extract(disk, root, args.profile)
    if run('debugfs', '-R', 'cat /root/rescue-note', root) != b'rescue-write\n':
        raise ValueError('missing rescue write on disk')
    run('e2fsck', '-fn', root)
    if b'fsck.ext2: 0 findings' not in run(args.bin / 'fsck.ext2', '-fn', root):
        raise ValueError('offline checker findings after unmount')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('work', type=Path)
    p.add_argument('disk', type=Path)
    p.add_argument('profile', choices=['ext2', 'ext3', 'ext4'])
    p.add_argument('kernel', type=Path)
    p.add_argument('bin', type=Path)
    p.add_argument('--accel', choices=['kvm', 'tcg'], default='kvm')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--dirty', action='store_true')
    mode.add_argument('--repair-count', action='store_true')
    args = p.parse_args()
    state = 'dirty' if args.dirty else 'repair' if args.repair_count else 'clean'
    row = f'PR-install-{args.profile}-{state}'
    try:
        witness(args)
    except (ValueError, OSError, subprocess.TimeoutExpired, struct.error) as exc:
        print(f'FAIL {row}: {exc}')
        sys.exit(1)
    print(f'PASS {row}: mounted read-write, wrote, unmounted; PAX and Linux checkers clean')
