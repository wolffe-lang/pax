"""Exercise the packaged reader on independent, disposable GPT bytes."""
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import uuid
import zlib

SECTORS = 524288
LINUX = '0fc63daf-8483-4772-8e79-3d69d8477de4'
GUID = '11877993-5836-4de5-9997-131241b39289'
DISK = '09efffde-1234-4d48-b422-a9700b39dbd5'


def image(path, *, split=False, mbr=False, sectors=SECTORS):
    with path.open('wb') as f:
        f.truncate(sectors * 512)
        sector = bytearray(512)
        sector[450] = 0x83 if mbr else 0xee
        struct.pack_into('<II', sector, 454, 1, sectors - 1)
        sector[510:] = b'\x55\xaa'
        f.write(sector)
        if mbr:
            return
        for primary in (True, False):
            entries = bytearray(128 * 128)
            attrs = 1 << 63 if primary or not split else 1
            struct.pack_into('<16s16sQQQ72s', entries, 0, uuid.UUID(LINUX).bytes_le,
                             uuid.UUID(GUID).bytes_le, 2048, 4095, attrs, 'data'.encode('utf-16le'))
            first, last = (1, sectors - 1) if primary else (sectors - 1, 1)
            array = 2 if primary else sectors - 33
            header = bytearray(struct.pack('<8sIIIIQQQQ16sQIII', b'EFI PART', 65536, 92, 0, 0,
                                          first, last, 34, sectors - 34, uuid.UUID(DISK).bytes_le,
                                          array, 128, 128, zlib.crc32(entries)))
            struct.pack_into('<I', header, 16, zlib.crc32(header))
            f.seek(first * 512)
            f.write(header)
            f.seek(array * 512)
            f.write(entries)
        f.seek(2048 * 512)
        f.write(b'do not change the old data')


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').digest()


def check(program, work, diagnostic_ui=None):
    work.mkdir(parents=True, exist_ok=True)
    target = work / 'draft.img'
    keep = f'keep 1 2048 4095 {LINUX} {GUID} 0x8000000000000000 "data"'
    add = '2:4096:8191:linux:more'
    count = 0
    rendered = 0

    def plan(*args, code=0):
        nonlocal count, rendered
        p = subprocess.run([program, 'plan', target, *args], capture_output=True, timeout=20)
        assert p.returncode == code, (args, p.returncode, p.stderr, p.stdout)
        assert b'wolf-trap' not in p.stderr
        count += 1
        if code:
            assert not p.stdout and b'paxpart:' in p.stderr, (args, p.stdout, p.stderr)
            if diagnostic_ui:
                issue = p.stderr.decode('ascii')
                ui = subprocess.run([diagnostic_ui, '--layout-diagnostic', issue],
                                    capture_output=True, text=True, timeout=10, check=True)
                expected = []
                for line in issue.splitlines():
                    code, reason = line.removeprefix('paxpart: ').split(' ', 1)
                    expected.append('  ' + code + ': ' + reason.replace('\\', '\\\\').replace(chr(34), chr(92)+chr(34)))
                lines = ui.stdout.splitlines()
                assert not ui.stderr and lines[0].startswith('Preview unavailable: '), (args, ui)
                assert lines[1:-1] == expected and lines[-1] == 'No layout is selectable.', (args, ui, expected)
                rendered += 1
            return
        lines = p.stdout.decode('ascii').splitlines()
        assert lines[:2] == ['paxpart draft v1 (read-only)',
                             f'target "{target}" bytes=268435456 sector=512 gpt={DISK}'], lines
        assert not p.stderr, p.stderr
        return lines[2:]

    image(target)
    before = digest(target)
    # Force an ordinary read to update atime on a relatime mount.
    os.utime(target, ns=(1_000_000_000, target.stat().st_mtime_ns))
    stamp = target.stat()
    try:
        dry = '--dry-run'
        assert plan(dry, '--whole') == [keep.replace('keep', 'delete'),
            'create 3 2048 4095 bios "bios"', 'create 1 4096 135167 esp "esp"',
            'create 2 135168 524247 linux "root"']
        assert plan(dry, '--keep', '1', '--create', add) == [keep, 'create 2 4096 8191 linux "more"']
        assert plan(dry, '--delete', '1') == [keep.replace('keep', 'delete')]
        assert plan(dry, '--delete', '1', '--undo') == [keep]
        for args in [('--whole',), (dry,), (dry, '--resize', '1'), (dry, '--apply'),
                     (dry, '--create', '2:999999999999999999999999:999999999999999999999999:linux:big')]:
            plan(*args, code=2)
        for args in [('--keep', '1', '--delete', '1'), ('--delete', '2'),
                     ('--delete', '1', '--create', '2:2048:4095:linux:overlap'),
                     ('--create', '2:2048:4096:linux:overlap'), ('--create', '2:4097:8191:linux:odd'),
                     ('--create', '2:4096:524255:linux:tail'), ('--create', '1:4096:8191:linux:occupied'),
                     ('--create', add, '--create', '3:6144:8191:linux:collision')]:
            plan(dry, *args, code=3)
    finally:
        after = target.stat()
        assert (after.st_atime_ns, after.st_mtime_ns) == (stamp.st_atime_ns, stamp.st_mtime_ns)
        assert digest(target) == before, 'changed bytes'
    for options in (dict(mbr=True), dict(split=True), dict(sectors=131072)):
        image(target, **options)
        before = digest(target)
        plan(dry, '--whole', code=3)
        assert digest(target) == before
    assert count == 20, count
    if diagnostic_ui:
        assert rendered == 16, rendered
        print('PASS I-layout-refusals: 16 real draft refusals rendered and never selectable')


if __name__ == '__main__':
    try:
        check(*map(Path, sys.argv[1:]))
    except Exception as error:
        print('FAIL I-part-draft', repr(error), flush=True)
        raise
    print('PASS I-part-draft: 4 drafts, 16 refusals, unchanged images', flush=True)
