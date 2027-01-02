#!/usr/bin/env python3
"""The largest ESP that tools/mkdisk makes is the largest FAT32 volume that paxfat reads: esp-most.py PROGRAMS NEW_DIR"""
from pathlib import Path
import runpy
import struct
import subprocess
import sys

programs, out = map(Path, sys.argv[1:3])
out.mkdir(parents=True)
AT = 2097152   # partition 1's first byte
most = runpy.run_path(str(Path(__file__).resolve().parents[2]/'tools/mkdisk')).get('ESP_MOST', 0)


def volume(path, size):
    """An empty FAT32 volume of 512-byte clusters, both FATs and the root's one cluster; everything else is a hole."""
    n = size//512
    fat = (n-32)*4//520+2
    boot = bytearray(512)
    boot[:11] = b'\xeb\x58\x90mkfs.fat'
    struct.pack_into('<HBHBHHBHHHII', boot, 11, 512, 1, 32, 2, 0, 0, 0xf8, 0, 32, 64, AT//512, n)
    struct.pack_into('<IHHIHH', boot, 36, fat, 0, 0, 2, 1, 6)
    boot[82:90] = b'FAT32   '
    boot[510:] = b'\x55\xaa'
    with path.open('wb') as f:
        f.seek(AT)
        f.write(boot)
        for k in (0, 1):
            f.seek(AT+(32+k*fat)*512)
            f.write(struct.pack('<III', 0x0ffffff8, 0x0fffffff, 0x0fffffff))
        f.truncate(AT+size)


def listed(name, size):
    path = out/name
    volume(path, size)
    try:
        p = subprocess.run([str(programs/'paxfat'), '--offset', str(AT), 'ls', str(path)], capture_output=True, text=True)
        return p.returncode, (p.stdout+p.stderr).strip()
    finally:
        path.unlink()


assert most and most % 512 == 0, 'ESP-most: tools/mkdisk names no largest ESP'
got = listed('most.img', most)
assert got == (0, ''), ('ESP-most: paxfat does not read the largest ESP that tools/mkdisk makes', got)
got = listed('more.img', most+512)
assert got[0] != 0, 'ESP-most: paxfat reads a larger volume than tools/mkdisk makes; its limit can move'
print(f'PASS ESP-most: paxfat reads {most} bytes and not one sector more, and tools/mkdisk stops there', flush=True)
