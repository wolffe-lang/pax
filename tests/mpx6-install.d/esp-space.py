#!/usr/bin/env python3
"""Read-only paxfat planning, tested against real writes to small sparse FAT32 images.

Before the planner exists all F rows fail at `paxfat plan`. Afterwards the
forecast must leave the whole image unchanged, correctly charge the transient
replacement chain and match the actual writes on either side of exact fit.
"""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys

fat, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)


def tool(image, command, *args, code=0):
    p = subprocess.run([fat, command, image, *args], capture_output=True, text=True)
    assert p.returncode == code, f'{command}: {p.returncode}: {p.stderr.strip()}'
    return p.stdout.strip(), p.stderr.strip()


def digest(image):
    with image.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def volume(name):
    img = work / (name + '.img')
    with img.open('wb') as f:
        f.truncate(64 * 1024 * 1024)
    tool(img, 'mkfs', str(img.stat().st_size))
    tool(img, 'mkdir', '/boot')
    return img


def fill(img, keep):
    # Mark every surplus free cluster bad in both FATs, and update both FSInfo
    # hints. This keeps the sparse test volume legal without writing 64 MiB
    # of filler. The existing file and directory allocations are untouched.
    with img.open('r+b') as f:
        bpb = f.read(512)
        sectors, fat_sectors = struct.unpack_from('<II', bpb, 32)
        limit = sectors - 32 - 2 * fat_sectors + 2
        f.seek(32 * 512)
        fat_bytes = bytearray(f.read(fat_sectors * 512))
        free = []
        for c in range(3, limit):
            if struct.unpack_from('<I', fat_bytes, c * 4)[0] & 0xfffffff == 0:
                if len(free) < keep:
                    free.append(c)
                else:
                    struct.pack_into('<I', fat_bytes, c * 4, 0xffffff7)
        assert len(free) == keep
        f.seek(32 * 512)
        f.write(fat_bytes)
        f.write(fat_bytes)
        for sector in (1, 7):
            f.seek(sector * 512 + 488)
            f.write(struct.pack('<II', keep, free[0] if keep else 0xffffffff))
    assert tool(img, 'free')[0] == f'free {keep * 512} {keep}'


def plan(img, need, free, *args):
    before = digest(img)
    got, _ = tool(img, 'plan', *args)
    assert digest(img) == before, 'planning changed the disk'
    assert got == f'space {need} {free}', got
    return before


def source(name, size):
    path = work / name
    path.write_bytes(b'x' * size)
    return path


zero, one, two = (source('empty', 0), source('one', 1), source('two', 513))


def short():
    img = volume('short')
    tool(img, 'copy', one, '/boot/pax')
    fill(img, 1)
    before = plan(img, 1024, 512, two, '/boot/pax')
    assert tool(img, 'replace', two, '/boot/pax', code=1)[1] == 'paxfat: full'
    assert digest(img) == before, 'failed replace changed the disk'


def exact():
    img = volume('exact')
    tool(img, 'copy', one, '/boot/pax')
    fill(img, 2)
    plan(img, 1024, 1024, two, '/boot/pax')
    tool(img, 'replace', two, '/boot/pax')
    assert tool(img, 'cat', '/boot/pax')[0] == 'x' * 513


def reuse():
    img = volume('reuse')
    tool(img, 'copy', two, '/boot/pax')
    tool(img, 'copy', one, '/boot/other')
    fill(img, 1)
    plan(img, 512, 512, one, '/boot/pax', two, '/boot/other')
    tool(img, 'replace', one, '/boot/pax')
    tool(img, 'replace', two, '/boot/other')
    assert tool(img, 'cat', '/boot/other')[0] == 'x' * 513


def directory_growth():
    img = volume('dir-short')
    # . and .. plus 13 files leave one slot in the directory cluster. A
    # short name still fits. A long name plus its short alias does not.
    for i in range(13):
        tool(img, 'copy', zero, f'/boot/f{i:02}')
    fill(img, 1)
    name = '/boot/new-image-boot-configuration.conf'
    before = plan(img, 1024, 512, one, name)
    plan(img, 512, 512, one, '/boot/new')
    assert tool(img, 'copy', one, name, code=1)[1] == 'paxfat: full'
    assert digest(img) == before, 'failed directory growth changed the disk'
    tool(img, 'copy', one, '/boot/new')


def missing_parents():
    img = volume('parents')
    fill(img, 3)
    plan(img, 1536, 1536, one, '/EFI/BOOT/BOOTX64.EFI', zero, '/EFI/boot/other')
    tool(img, 'mkdir', '/EFI')
    tool(img, 'mkdir', '/EFI/BOOT')
    tool(img, 'copy', one, '/EFI/BOOT/BOOTX64.EFI')
    tool(img, 'copy', zero, '/EFI/BOOT/other')


bad = 0
for name, row in [('F1-one-short', short), ('F2-exact-fit', exact), ('F3-reuse', reuse),
                  ('F4-long-name-growth', directory_growth), ('F5-missing-parents', missing_parents)]:
    try:
        row()
    except AssertionError as exc:
        print(f'FAIL {name}: {exc}')
        bad += 1
    else:
        print(f'PASS {name}')
sys.exit(bool(bad))
