#!/usr/bin/env python3
"""Prove the refusal witness on real ext3 inodes and directory slots."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from refusal_disk import debugfs, different, flip_file_byte, root_files

work = Path(sys.argv[1])
work.mkdir()
img = work / 'baseline.img'
with img.open('wb') as f:
    f.truncate(32 * 1024**2)
subprocess.run(['mke2fs', '-q', '-F', '-t', 'ext3', '-b', '4096', img], check=True)
source = work / 'fixture'
source.write_bytes(b'fixture bytes\n')
longname = 'long-' + 'x' * 190 + ' file'


def write(image, commands):
    batch = work / 'commands.txt'
    batch.write_text('\n'.join(commands) + '\n')
    p = subprocess.run(['debugfs', '-w', '-f', batch, image], capture_output=True, check=True, text=True)
    tail = '\n'.join(p.stderr.splitlines()[1:]).strip()  # debugfs's version banner is stderr line one
    if tail:
        raise RuntimeError(tail)


write(img, ['mkdir /etc', 'mkdir /dev', f'write {source} /etc/passwd', f'write {source} /discard',
            f'write {source} "/{longname}"', 'symlink /short-link /etc/passwd',
            'symlink /long-link /' + 'x' * 160, 'cd /dev', 'mknod fixture-null c 1 3'])
base = root_files(img, work / 'baseline-files')
sha = hashlib.sha256(source.read_bytes()).hexdigest()
assert base['/lost+found'][0] == 'directory' and not any(p.startswith('/lost+found/') for p in base)
assert any(line.startswith('/0/') for line in debugfs(img, 'ls -p /lost+found').splitlines()), 'no vacant lost+found entries from debugfs'
assert base['/discard'][-1] == sha and base['/' + longname][-1] == sha
assert base['/short-link'][-1] == hashlib.sha256(b'/etc/passwd').hexdigest()
assert base['/long-link'][-1] == hashlib.sha256(('/' + 'x' * 160).encode()).hexdigest()
assert base['/dev/fixture-null'][0] == 'character special' and base['/dev/fixture-null'][-1] == '1:3'
assert not list((work / 'baseline-files').iterdir()), 'unexpected exported node or content after fingerprinting'
print('PASS ext3-baseline: vacant lost+found, live file, long name, fast and long symlinks, encoded device')


def variant(name, commands=(), content=None):
    disk = work / f'{name}.img'
    shutil.copyfile(img, disk)
    if commands:
        write(disk, commands)
    if content:
        flip_file_byte(disk, content)
    return root_files(disk, work / f'{name}-files')


lost = variant('lost-found', [f'write {source} /lost+found/marker'])
assert '/lost+found/marker' in different(base, lost) and lost['/lost+found/marker'][-1] == sha
print('PASS ext3-lost-found-control: a used entry among the vacant slots changes the fingerprint')
removed = variant('remove', ['rm /discard'])
assert '/discard' in different(base, removed) and '/discard' not in removed
assert removed['/' + longname] == base['/' + longname]
print('PASS ext3-removed-control: deleted name disappears without hiding its live neighbour')
long = variant('long-name', content='/' + longname)
assert different(base, long) == ['/' + longname] and base['/' + longname][:-1] == long['/' + longname][:-1]
print('PASS ext3-long-content-control: same-length content flip is detected with identical inode metadata')
link = variant('symlink', ['rm /short-link', 'symlink /short-link /etc/elsewhere'])
assert '/short-link' in different(base, link)
assert link['/short-link'][-1] == hashlib.sha256(b'/etc/elsewhere').hexdigest()
print('PASS ext3-symlink-control: a changed link target differs without following it')
dev = variant('device', ['rm /dev/fixture-null', 'cd /dev', 'mknod fixture-null c 1 5'])
assert '/dev/fixture-null' in different(base, dev) and dev['/dev/fixture-null'][-1] == '1:5'
assert not list((work / 'device-files').iterdir())
print('PASS ext3-device-control: changed device minor differs without exporting a device')
