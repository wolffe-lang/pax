#!/usr/bin/env python3
"""An installable ext4 volume. Run from mpx6-fsck with its four pinned oracles on PATH.

root-profile.py PAXEXT2 CHECKER WORK

Read the documented superblock, group descriptor, inode, extent and journal
fields independently of dumpe2fs. The final rows work on copies only.
"""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

BS = 4096
MIB = 1 << 20
EXTENTS = 0x80000
FEATURES = {'has_journal', 'filetype', 'extent', 'sparse_super', 'large_file'}
SIZES = [(64, 1, 16384), (128, 1, 32768), (448, 4, 28672), (512, 4, 8192), (1024, 8, 8192)]
DATA = b'installed on ext4\n'


def require(ok, why):
    if not ok:
        raise ValueError(why)


def run(*args, code=0, timeout=180):
    p = subprocess.run(args, capture_output=True, timeout=timeout)
    if p.returncode != code:
        raise ValueError(f'{Path(args[0]).name} exit {p.returncode}, want {code}: {(p.stdout + p.stderr)[-600:]!r}')
    return p.stdout


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def u(data, at, n=4):
    return int.from_bytes(data[at:at + n], 'little')


def inode_at(f, number):
    # The fixture fits in the first group: 2 root, 8 journal, 11 lost+found,
    # 12 /etc, 13 /etc/value, 14 /fast, 15 /slow (sorted as paxext2 walks).
    f.seek(BS + 8)
    return int.from_bytes(f.read(4), 'little') * BS + (number - 1) * 256


def inode(f, number):
    f.seek(inode_at(f, number))
    return f.read(256)


def clean(path, checker):
    fs = run('e2fsck', '-fn', path)
    require(b'Pass 5:' in fs, f'e2fsck did not finish all passes: {fs[-200:]!r}')
    wolf = run(checker, '-fn', path)
    require(b'fsck.ext2: 0 findings, 0 planned repairs, 0 uncorrected' in wolf, repr(wolf[-200:]))


def profile(path, checker, mib, groups, ipg):
    blocks = mib * MIB // BS
    text = run('dumpe2fs', '-h', path).decode()
    fields = {k: v.strip() for k, sep, v in (line.partition(':') for line in text.splitlines()) if sep}
    require(set(fields['Filesystem features'].split()) == FEATURES, fields['Filesystem features'])
    for field, n in [('Inode count', groups * ipg), ('Block count', blocks), ('Block size', BS),
                     ('Blocks per group', 32768), ('Inodes per group', ipg), ('Inode size', 256),
                     ('Journal inode', 8), ('Total journal blocks', 4096)]:
        require(fields[field] == str(n), f'{field} {fields[field]}, want {n}')
    with path.open('rb') as f:
        f.seek(1024)
        sb = f.read(1024)
        require(struct.unpack_from('<III', sb, 92) == (4, 66, 3), 'feature words')
        require(u(sb, 8) == blocks // 20 and u(sb, 224) == 8 and sb[253] == 1, 'reserve or journal')
        for g in range(groups):
            first = g * 32768
            bb = first + (2 if g in (0, 1, 3, 5, 7) else 0)  # one descriptor block at these sizes
            f.seek(BS + g * 32)
            require(struct.unpack('<III', f.read(12)) == (bb, bb + 1, bb + 2), f'group {g} layout')
        j = inode(f, 8)
        require(u(j, 32) == EXTENTS and u(j, 4) == 16 * MIB and u(j, 28) == 32768, 'journal inode')
        require(sb[268:336] == j[40:100] + j[108:112] + j[4:8], 'journal backup')
        require(struct.unpack_from('<HHHHIIHH', j, 40) == (0xf30a, 1, 4, 0, 0, 0, 4096, 0), 'journal extent')
        f.seek(u(j, 60) * BS)
        log = f.read(BS)
        require(struct.unpack_from('>12I', log) == (0xc03b3998, 4, 0, BS, 4096, 1, 1, 0, 0, 0, 0, 0)
                and log[48:64] == sb[104:120] and int.from_bytes(log[64:68], 'big') == 1, 'JBD2 superblock')
        for i, mode, flags in [(13, 8, EXTENTS), (14, 10, 0), (15, 10, EXTENTS)]:
            raw = inode(f, i)
            require(u(raw, 0, 2) >> 12 == mode and u(raw, 32) == flags, f'inode {i} type or mapping')
    require(run('debugfs', '-R', 'cat /etc/value', path) == DATA, 'file contents')
    clean(path, checker)
    return f'{groups} groups of {ipg} inodes, journal 4096 blocks, dumpe2fs, debugfs and both checkers'


def main(formatter, checker, work):
    os.environ.update(SOURCE_DATE_EPOCH='1700000000', E2FSPROGS_FAKE_TIME='1700000000', LC_ALL='C', TZ='UTC')
    work.mkdir(parents=True, exist_ok=True)
    tree = work / 'tree'
    if tree.exists():
        shutil.rmtree(tree)
    (tree / 'etc').mkdir(parents=True)
    (tree / 'etc/value').write_bytes(DATA)
    (tree / 'fast').symlink_to('etc/value')
    (tree / 'slow').symlink_to('a' * 200)
    good = work / '64.img'
    rows = []

    def row(name, fn, *args):
        try:
            detail = fn(*args)
        except (OSError, ValueError, KeyError, struct.error, subprocess.TimeoutExpired) as exc:
            rows.append(False)
            print(f'FAIL D-root-{name} {exc}', flush=True)
        else:
            rows.append(True)
            print(f'PASS D-root-{name} {detail}', flush=True)

    def make(path, mib):
        path.unlink(missing_ok=True)
        run(formatter, '--from', tree, '--label', 'pax-root', '--ext4-root', f'{mib}M', path)
        require(path.stat().st_size == mib * MIB, 'wrong image size')

    def size(mib, groups, ipg):
        path = work / f'{mib}.img'
        make(path, mib)
        detail = profile(path, checker, mib, groups, ipg)
        if path != good:
            path.unlink()
        return detail

    def directories():
        with good.open('rb') as f:
            for i in (2, 11, 12):
                raw = inode(f, i)
                require(u(raw, 0, 2) >> 12 == 4 and not u(raw, 32) & EXTENTS and u(raw, 40) > 0,
                        f'inode {i} not an indirect directory')
        return 'root, lost+found and /etc have growable indirect maps'

    def reproduce():
        other = work / 'repeat.img'
        make(other, 64)
        require(digest(other) == digest(good), 'identical inputs did not reproduce')
        return digest(good)

    def damage(tree_error):
        path = work / 'copy.img'
        shutil.copyfile(good, path)
        with path.open('r+b') as f:
            if tree_error:
                f.seek(inode_at(f, 13) + 40)
                f.write(b'\x34\x12')
            else:
                f.seek(1024 + 12)
                free = int.from_bytes(f.read(4), 'little')
                f.seek(1024 + 12)
                f.write((free + 1).to_bytes(4, 'little'))
        before = digest(path)
        if tree_error:
            run('e2fsck', '-fn', path, code=4)
            text = run(checker, '-fy', path, code=4)
            require(b'unsupported: inode 13:' in text and b'extent tree; no repair committed' in text
                    and digest(path) == before, 'bad tree not refused without changes')
            return 'bad extent magic named; no repair committed'
        # A primary-only free-count disagreement is a soft finding under -n.
        require(b'Superblock: free count field 12' in run(checker, '-fn', path), 'free count not detected')
        require(digest(path) == before, 'read-only check changed image')
        run(checker, '-fy', path, code=1)
        clean(path, checker)
        return 'wrong primary free count found, repaired and rechecked'

    def limits():
        path = work / 'sentinel'
        cases = [('-1', []), (str(64 * MIB - BS), []), (str(128 * MIB + BS), []),
                 ('64M', ['--inodes', '4096']), ('64M', ['--extents']), ('64M', ['--ext4-root']),
                 ('64M', ['--journal', '4096'])]
        for length, flags in cases:
            for args in (['--ext4-root', *flags], [*flags, '--ext4-root']):
                path.write_bytes(b'unchanged')
                run(formatter, *args, length, path, code=1)
                require(path.read_bytes() == b'unchanged', f'changed target: {args} {length}')
        return 'short root, tiny final group and competing profile flags refused before writes'

    for case in SIZES:
        row(str(case[0]), size, *case)
    row('directories', directories)
    row('reproduce', reproduce)
    row('repair', damage, False)
    row('refuse-tree', damage, True)
    row('limits', limits)
    return 0 if len(rows) == 10 and all(rows) else 1


if __name__ == '__main__':
    sys.exit(main(*(Path(a).resolve() for a in sys.argv[1:])))
