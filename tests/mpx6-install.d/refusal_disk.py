"""Inspect the logical files of an ext snapshot; never mount or replay it."""
import hashlib
from pathlib import Path
import re
import struct
import subprocess


def debugfs(img, command):
    p = subprocess.run(['debugfs', '-R', command, img], capture_output=True, check=True)
    return p.stdout.decode(errors='strict')


def file_record(text):
    header = re.search(r'Type: ([a-z][a-z ]*?)\s+Mode:\s+([0-7]+)\s+Flags:', text)
    identity = re.search(r'User:\s+(\d+)\s+Group:\s+(\d+)[^\n]*?\bSize:\s+(\d+)', text)
    stamp = re.search(r'^\s*mtime: (0x[0-9a-f:]+)\s+--', text, re.M)
    if not (header and identity and stamp):
        raise ValueError('no complete on-disk stat: ' + repr(text[:200]))
    return (header[1], int(header[2], 8), *map(int, identity.groups()), stamp[1])


def quote(name):
    if any(c in name for c in '\r\n"\\'):
        raise ValueError(f'cannot quote path in the debugfs fixture: {name!r}')
    return f'"{name}"'


def directory_entries(text):
    """Parse debugfs ls -p; an inode number of zero is a vacant slot."""
    entries = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = line.split('/')
        if len(fields) < 7 or fields[0] or not fields[1].isdigit():
            raise ValueError('not a debugfs directory entry: ' + repr(line))
        ino = int(fields[1])
        if ino == 0:
            continue
        name = fields[5]
        if name in ('.', '..'):
            continue
        if not name or name in entries:
            raise ValueError(f'empty or duplicate live entry name: {name!r}')
        entries[name] = ino
    return entries


def root_files(img, output):
    """Names, types, modes, uid/gid, sizes, mtimes, and contents/link targets."""
    output.mkdir()
    rows, cached, visited = {}, {}, set()
    pending = [('/', 2)]
    while pending:
        name, ino = pending.pop()
        item = f'<{ino}>'
        if ino not in cached:
            text = debugfs(img, f'stat {item}')
            record = file_record(text)
            kind, size = record[0], record[4]
            detail = '-'
            if kind in ('regular', 'symlink'):
                link = re.search(r'^Fast link dest: "(.*)"$', text, re.M) if kind == 'symlink' else None
                if link is not None:
                    data = link[1].encode()
                    if len(data) != size:
                        raise ValueError(f'{name}: wrong fast-link target size')
                    detail = hashlib.sha256(data).hexdigest()
                else:
                    # Dump the inode's data into a regular scratch file. In
                    # particular do not rdump symlinks or create device nodes.
                    path = output / f'inode-{ino}'
                    debugfs(img, f'dump {item} {quote(str(path))}')
                    if path.stat().st_size != size:
                        raise ValueError(f'{name}: wrong dumped data size')
                    with path.open('rb') as stream:
                        detail = hashlib.file_digest(stream, 'sha256').hexdigest()
                    path.unlink()
            elif kind in ('character special', 'block special'):
                device = re.search(r'^Device major/minor number:\s*(\d+):(\d+)', text, re.M)
                if device is None:
                    raise ValueError(f'{name}: missing device major/minor')
                detail = f'{int(device[1])}:{int(device[2])}'
            elif kind not in ('directory', 'FIFO', 'fifo', 'socket'):
                raise ValueError(f'{name}: unexpected installed file type {kind}')
            cached[ino] = (*record, detail)
        rows[name] = cached[ino]
        if cached[ino][0] == 'directory':
            if ino in visited:
                raise ValueError(f'{name}: repeated directory inode {ino}')
            visited.add(ino)
            for child, child_ino in directory_entries(debugfs(img, f'ls -p {item}')).items():
                pending.append((name.rstrip('/') + '/' + child, child_ino))
    if rows.get('/etc/passwd', ('',))[0] != 'regular':
        raise ValueError('debugfs did not enumerate the installed root')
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
