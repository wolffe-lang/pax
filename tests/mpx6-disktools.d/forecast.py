#!/usr/bin/env python3
"""paxext2 --forecast against the images paxext2 really makes.

forecast.py PAXEXT2 WORKDIR. Nothing but the program and the files it writes:
the counts are read from the superblock of each real image.
"""
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

program = Path(sys.argv[1]).resolve()
work = Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)
MIB = 1048576
failures = []


def paxext2(*args):
    return subprocess.run([str(program), *map(str, args)], capture_output=True, timeout=600,
                          env=dict(os.environ, SOURCE_DATE_EPOCH='1700000000'))


def tree(name):
    root = work / f'tree-{name}'
    if root.exists():
        return root
    root.mkdir()
    if name == 'payload':
        (root / 'payload').write_bytes(b'\x5a' * (48 * MIB))
    elif name == 'sparse':
        with (root / 'holes').open('wb') as f:
            for at in range(0, 40 * MIB, 4 * MIB):
                f.seek(at)
                f.write(b'x' * 4096)
            f.truncate(40 * MIB)
    elif name == 'links':
        (root / 'one').write_bytes(b'y' * (5 * MIB))
        for i in range(3):
            os.link(root / 'one', root / f'again-{i}')
    elif name == 'directory':
        d = root / 'many-names'
        d.mkdir()
        for i in range(600):
            (d / f'a-rather-long-name-for-one-entry-{i:04d}').write_bytes(b'')
    elif name == 'files':
        for i in range(3000):
            (root / f'f{i:04d}').write_bytes(b'z')
    return root


def forecast(source, options, size):
    p = paxext2('--forecast', '--from', source, *options, size)
    if p.returncode != 0:
        raise RuntimeError(f'exit {p.returncode}: {p.stderr.decode(errors="replace").strip()}')
    word, body = p.stdout.decode().strip().split(' ', 1)
    assert word == 'forecast', p.stdout
    return {k: (v if k == 'fits' else int(v)) for k, v in json.loads(body).items()}


def make(source, options, size, image):
    image.unlink(missing_ok=True)
    with image.open('wb') as f:
        f.truncate(size)
    p = paxext2('--from', source, *options, size, image)
    if p.returncode != 0:
        return None
    with image.open('rb') as f:
        f.seek(1024)
        sb = f.read(20)
    inodes, blocks, _, free_blocks, free_inodes = struct.unpack('<5I', sb)
    # Where e2fsprogs is at hand, the image is also a clean file system, and
    # e2fsck counts the same blocks and inodes as the superblock.
    if os.environ.get('PAX_E2FSCK'):
        checked = subprocess.run(['e2fsck', '-fn', str(image)], capture_output=True, timeout=600)
        assert checked.returncode == 0, ('e2fsck', checked.returncode, checked.stdout[-400:])
        counted = re.search(rb'(\d+)/(\d+) files .*?(\d+)/(\d+) blocks', checked.stdout)
        assert counted and [int(n) for n in counted.groups()] == [
            inodes - free_inodes, inodes, blocks - free_blocks, blocks], ('e2fsck counts', checked.stdout[-400:])
    return {'used_bytes': (blocks - free_blocks) * 4096, 'free_bytes': free_blocks * 4096,
            'inodes': inodes, 'used_inodes': inodes - free_inodes}


cases = [(name, options, size)
         for name in ('empty', 'payload', 'sparse', 'links', 'directory', 'files')
         for options, size in ((('--journal', '4096'), 64 * MIB), (('--journal', '4096'), 96 * MIB),
                               (('--ext4-root',), 96 * MIB), ((), 64 * MIB))]
# Both sides of the inode density threshold.
cases += [('files', ('--journal', '4096'), 511 * MIB), ('files', ('--journal', '4096'), 512 * MIB)]
for name, options, size in cases:
    row = f'{name} {" ".join(options) or "ext2"} {size // MIB} MiB'
    source = tree(name)
    image = work / 'image'
    try:
        said = forecast(source, options, size)
        made = make(source, options, size, image)
        assert said['fits'] == (made is not None), ('fits', said, made)
        assert said['bytes_available'] == size, said
        if made:
            assert said['bytes_free_after'] == made['free_bytes'], ('free', said, made)
            assert said['inodes_needed'] == made['used_inodes'], ('inodes', said, made)
            assert said['inodes_available'] == made['inodes'], ('inodes', said, made)
        need = said['bytes_needed']
        assert need % 4096 == 0, said
        assert not made or need <= size, ('a smaller size than the one named formats', said)
        assert make(source, options, need, image), ('the size it names does not format', said)
        assert need == 8 * MIB or make(source, options, need - 4096, image) is None, ('one block less formats', said)
    except (AssertionError, RuntimeError, ValueError, KeyError) as error:
        failures.append(f'{row}: {error}')
        print(f'FAIL I-forecast: {row}: {str(error)[:300]}', flush=True)


def peak(*args):
    """The exit status and peak resident size of one run."""
    child = subprocess.Popen([str(program), *map(str, args)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=dict(os.environ, SOURCE_DATE_EPOCH='1700000000'))
    _, status, used = os.wait4(child.pid, 0)
    child.returncode = os.waitstatus_to_exitcode(status)
    return child.returncode, used.ru_maxrss


# Many files in many directories: a forecast tries many sizes, and must not
# hold one try's memory while it makes the next.
crowd = work / 'tree-crowd'
if not crowd.exists():
    for d in range(40):
        (crowd / f'd{d:02d}').mkdir(parents=True)
        for i in range(250):
            (crowd / f'd{d:02d}' / f'f{i:03d}').write_bytes(b'z' * 5000)
image = work / 'image'
image.unlink(missing_ok=True)
with image.open('wb') as f:
    f.truncate(512 * MIB)
formatted, format_peak = peak('--from', crowd, '--journal', '4096', 512 * MIB, image)
forecasted, forecast_peak = peak('--forecast', '--from', crowd, '--journal', '4096', 512 * MIB)
print(f'INFO crowd: peak resident format {format_peak}, forecast {forecast_peak}', flush=True)
if formatted or forecasted or forecast_peak > 2 * format_peak:
    failures.append('crowd')
    print(f'FAIL I-forecast-memory: exit {formatted} and {forecasted}; the forecast holds {forecast_peak}, '
          f'more than twice the format\'s {format_peak}', flush=True)
if failures:
    sys.exit(1)
print('PASS I-forecast-memory: a forecast of 10,000 files holds at most twice what the format holds', flush=True)
print(f'PASS I-forecast: {len(cases)} cases, each forecast equal to the image the formatter makes', flush=True)
