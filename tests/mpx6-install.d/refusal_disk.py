"""Inspect the logical files of an ext snapshot; never mount or replay it."""
import hashlib
import os
from pathlib import Path
import re
import stat
import struct
import subprocess


def debugfs(img, command):
    p = subprocess.run(['debugfs', '-R', command, img], capture_output=True, check=True)
    return p.stdout.decode(errors='strict')


def file_record(text):
    header = re.search(r'Type: (\w+)\s+Mode:\s+([0-7]+)\s+Flags:', text)
    identity = re.search(r'User:\s+(\d+)\s+Group:\s+(\d+)[^\n]*?\bSize:\s+(\d+)', text)
    stamp = re.search(r'^\s*mtime: (0x[0-9a-f:]+)\s+--', text, re.M)
    if not (header and identity and stamp):
        raise ValueError('no complete on-disk stat: ' + repr(text[:200]))
    return (header[1], int(header[2], 8), *map(int, identity.groups()), stamp[1])


def quote(name):
    if any(c in name for c in '\r\n"\\'):
        raise ValueError(f'cannot quote path in the debugfs fixture: {name!r}')
    return f'"{name}"'


def root_files(img, output):
    """Names, types, modes, uid/gid, sizes, mtimes, and contents/link targets."""
    output.mkdir()
    debugfs(img, f'rdump / {quote(str(output))}')
    if not (output / 'etc/passwd').is_file():
        raise ValueError('debugfs did not dump the installed root')
    rows = {}
    for path in (output, *sorted(output.rglob('*'))):
        rel = '/' if path == output else '/' + path.relative_to(output).as_posix()
        mode = path.lstat().st_mode
        record = file_record(debugfs(img, f'stat {quote(rel)}'))
        if stat.S_ISREG(mode) and record[0] == 'regular':
            with path.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            if path.stat().st_size != record[4]:
                raise ValueError(f'{rel}: dumped the wrong file size')
        elif stat.S_ISLNK(mode) and record[0] == 'symlink':
            digest = hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
        elif stat.S_ISDIR(mode) and record[0] == 'directory':
            digest = '-'
        else:
            raise ValueError(f'{rel}: unexpected type in the installed fixture: {record[0]}')
        rows[rel] = (*record, digest)
    # A dropped dump entry must not be mistaken for a complete inventory.
    for path in (output, *sorted(p for p in output.rglob('*') if not p.is_symlink() and p.is_dir())):
        rel = '/' if path == output else '/' + path.relative_to(output).as_posix()
        raw = debugfs(img, f'ls -p {quote(rel)}')
        names = [line.split('/')[5] for line in raw.splitlines() if line.startswith('/')]
        visible = sorted(p.name for p in path.iterdir())
        if sorted(n for n in names if n not in ('.', '..')) != visible:
            raise ValueError(f'{rel}: dump names do not match on-disk directory entries')
    return rows


def different(before, after):
    return sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))


def esp_digest(path, offset, count):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        stream.seek(offset)
        while count:
            block = stream.read(min(count, 1 << 20))
            if not block:
                raise ValueError('short ESP')
            digest.update(block)
            count -= len(block)
    return digest.hexdigest()


def flip_file_byte(img, name):
    """Plant a one-byte content change in a copy while leaving its inode alone."""
    blocks = debugfs(img, f'blocks {quote(name)}').split()
    if len(blocks) != 1:
        raise ValueError('the content-only plant needs one allocated data block')
    with img.open('r+b') as file:
        file.seek(1024 + 0x18)
        shift, = struct.unpack('<I', file.read(4))
        at = int(blocks[0]) * (1024 << shift)
        file.seek(at)
        byte = file.read(1)
        if not byte:
            raise ValueError('the planted file had no bytes')
        file.seek(at)
        file.write(bytes([byte[0] ^ 1]))
