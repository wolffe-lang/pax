#!/usr/bin/env python3
"""esp-mirror.py PAXFAT WORK: paxfat on a volume whose two FATs differ, as a power cut between a sector's two
writes leaves them. The firmware and the loader read the first; paxfat reads it too, and its next write makes the
second the same again. Every row prints PASS or FAIL by name; exit 1 when any failed."""
import struct
import subprocess
import sys
from pathlib import Path

paxfat, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)
failed = []


def row(name, ok, words):
    print(f'{"PASS" if ok else "FAIL"} {name}: {words}')
    if not ok:
        failed.append(name)


def run(*args):
    return subprocess.run([str(paxfat), *map(str, args)], capture_output=True, timeout=120)


def fats(image):
    head = image.read_bytes()[:512]
    reserved, size = struct.unpack_from('<H', head, 14)[0], struct.unpack_from('<I', head, 36)[0]
    return reserved * 512, (reserved + size) * 512, size * 512


def table(image, start, size):
    with open(image, 'rb') as f:
        f.seek(start)
        return f.read(size)


def entry(image, start, cluster, value):
    with open(image, 'r+b') as f:
        f.seek(start + cluster * 4)
        f.write(struct.pack('<I', value))


def end_of_chain(image, start, cluster):
    entry(image, start, cluster, 0x0fffffff)


for name, which in (('E1-first-ahead', 0), ('E2-second-ahead', 1)):
    image, old, new = work / f'{name}.img', work / 'old', work / 'new'
    old.write_bytes(b'the old configuration\n' * 40)
    new.write_bytes(b'the new configuration\n' * 60)
    image.unlink(missing_ok=True)
    for args in (('mkfs', image, 64 * 1024 * 1024), ('mkdir', image, '/boot'), ('copy', image, old, '/boot/conf')):
        r = run(*args)
        assert r.returncode == 0, (args, r.stderr)
    first, second, size = fats(image)
    # A chain one FAT has and the other does not: a cluster far from any in use.
    end_of_chain(image, (first, second)[which], 100000)
    assert table(image, first, size) != table(image, second, size)
    r = run('cat', image, '/boot/conf')
    row(f'{name}-read', r.returncode == 0 and r.stdout == old.read_bytes(),
        f'the file reads (exit {r.returncode} {r.stderr.decode(errors="replace").strip()})')
    r = run('replace', image, new, '/boot/conf')
    back = run('cat', image, '/boot/conf')
    row(f'{name}-write', r.returncode == 0 and back.stdout == new.read_bytes(),
        f'the file is replaced (exit {r.returncode} {r.stderr.decode(errors="replace").strip()})')
    row(f'{name}-mended', r.returncode == 0 and table(image, first, size) == table(image, second, size),
        'after the write the two FATs are one')
# Two different links, neither free nor a chain's end, are no cut's work: still refused.
image = work / 'E3.img'
image.unlink(missing_ok=True)
assert run('mkfs', image, 64 * 1024 * 1024).returncode == 0
first, second, size = fats(image)
entry(image, first, 100000, 100001)
entry(image, second, 100000, 100002)
r = run('ls', image)
row('E3-two-links', r.returncode != 0, f'two different links for one cluster are refused (exit {r.returncode})')
if failed:
    print(f'FAIL esp-mirror: {len(failed)} row(s)')
    sys.exit(1)
print('PASS esp-mirror: 7 rows')
