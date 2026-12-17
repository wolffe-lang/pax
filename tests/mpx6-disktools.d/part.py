#!/usr/bin/env python3
"""Read-only partition table rows. The on-disk oracles are binaries only."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import traceback
import zlib

SECTOR = 512
SIZE = 32 << 20
ROOT = Path(__file__).resolve().parents[2]
SG_DISK = '01234567-89ab-cdef-8123-456789abcdef'
SG_PARTS = ('12345678-abcd-40ef-8123-456789abcdef', '98765432-abcd-40ef-8123-456789abcdef')


def run(argv, *, code=0, data=None, env=None):
    p = subprocess.run([str(x) for x in argv], input=data, capture_output=True,
                       env=env, timeout=120)
    assert p.returncode == code, (argv, p.returncode, p.stdout, p.stderr)
    assert b'wolf-trap' not in p.stderr, p.stderr
    return p


def sized(path, size=SIZE):
    with path.open('wb') as f:
        f.truncate(size)


def put(path, off, content):
    with path.open('r+b') as f:
        f.seek(off)
        assert f.write(content) == len(content)


def window(path, off, length):
    with path.open('rb') as f:
        f.seek(off)
        got = f.read(length)
    assert len(got) == length, (path, off, length)
    return got


def number(buf, offset):
    return struct.unpack_from('<I', buf, offset)[0]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def whole(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def snapshot(path, kind, ebrs=(), sparse=False):
    sectors = path.stat().st_size // SECTOR
    spans = [('mbr', 0, 1)]
    if kind == 'gpt':
        spans.extend((('primary-header', 1, 1), ('primary-array', 2, 32),
                      ('backup-array', sectors - 33, 32), ('backup-header', sectors - 1, 1)))
    if sparse:
        spans.extend((('payload-early', 3072, 1), ('payload-high', (1 << 32) + 2048, 1)))
    spans.extend(('ebr', lba, 1) for lba in ebrs)
    hashes = [(name, lba, n, sha(window(path, lba * SECTOR, n * SECTOR)))
              for name, lba, n in spans]
    return path.stat().st_size, hashes, None if sparse else whole(path)


def checked_bytes(path, kind, work, row, check, *, ebrs=(), sparse=False):
    before = snapshot(path, kind, ebrs, sparse)
    try:
        check()
    finally:
        after = snapshot(path, kind, ebrs, sparse)
        (work / f'{row}.sums.log').write_text('\n'.join(
            f'{phase} {name} lba={lba} sectors={n} sha256={digest}'
            for phase, state in (('before', before), ('after', after))
            for name, lba, n, digest in [*state[1], ('whole', 0, state[0] // SECTOR, state[2])]
            if digest is not None) + '\n')
        assert before == after, (path, before, after)


def pax_gpt(paxgpt, path, *entries, size='32M'):
    run([paxgpt, '--seed', 'paxpart-reader', '--size', size, path, *entries],
        env={**os.environ, 'SOURCE_DATE_EPOCH': '1700000000'})


def default_gpt(paxgpt, path):
    pax_gpt(paxgpt, path, '1:linux:2048:4095:main', '3:esp:8192:12287:boot-π-𐐷')


def want_rows(doc):
    return [(p['slot'], int(p['start_lba']), int(p['size_lba']), p['type'].lower(),
             (p.get('uuid') or '').lower(), p.get('name') or '', p.get('bootable', False))
            for p in doc['partitions']]


def from_sfdisk(p, prefix):
    doc = json.loads(p.stdout)['partitiontable']
    rows = []
    for x in doc.get('partitions', []):
        slot = re.fullmatch(re.escape(str(prefix)) + r'p?(\d+)', x['node'])
        assert slot, (x, prefix)
        dtype = x['type'].lower()
        if doc['label'] == 'dos':
            dtype = dtype.zfill(2)
        rows.append((int(slot[1]), x['start'], x['size'], dtype,
                     x.get('uuid', '').lower(), x.get('name', ''), x.get('bootable', False)))
    return doc, rows


def commands(part, path, expected_kind, expected_slots):
    tab = run([part, 'list', path]).stdout.decode('ascii')
    raw = run([part, 'dump', path]).stdout
    doc = json.loads(raw.decode('ascii'))
    verdict = run([part, 'verify', path]).stdout.decode('ascii')
    assert doc['version'] == 1 and doc['table'] == expected_kind, (raw, tab)
    assert doc['logical_sector_bytes'] == 512 and int(doc['capacity_bytes']) == path.stat().st_size
    assert [p['slot'] for p in doc['partitions']] == expected_slots, raw
    lines = [line.split(None, 7) for line in tab.splitlines() if re.match(r'^\d+ ', line)]
    assert [int(fields[0]) for fields in lines] == expected_slots, tab
    for fields, p in zip(lines, doc['partitions'], strict=True):
        assert fields[1:6] == [p['start_lba'], p['end_lba'], p['size_lba'], p['type'], p['role']], (fields, p)
        assert int(p['end_lba']) + 1 - int(p['start_lba']) == int(p['size_lba']), p
        if expected_kind == 'gpt':
            assert fields[6] == p['attributes'] and json.loads(fields[7]) == p['name'], (fields, p)
        else:
            assert fields[6:] == ['bootable' if p['bootable'] else '-', '-'], (fields, p)
    assert f'OK {expected_kind}' in verdict, verdict
    if expected_kind == 'gpt':
        assert 'primary and backup' in verdict, verdict
    return doc


def refusal(part, path, codes, *, code=3):
    for verb in ('list', 'dump', 'verify'):
        p = run([part, verb, path], code=code)
        assert p.stdout == b'', (verb, p.stdout, p.stderr)
        for expected in codes:
            assert expected in p.stderr.decode('ascii'), (verb, expected, p.stderr)


def ebr_locations(path, base):
    # Only used to index table digests on a known-good oracle image.
    locs = [base]
    for _ in range(8):
        link = number(window(path, locs[-1] * SECTOR, SECTOR), 462 + 8)
        if not link:
            return locs
        locs.append(base + link)
    raise AssertionError(locs)


def fix_header(path, lba, array=None):
    off = lba * SECTOR
    h = bytearray(window(path, off, SECTOR))
    if array is not None:
        struct.pack_into('<I', h, 88, zlib.crc32(array))
    struct.pack_into('<I', h, 16, 0)
    struct.pack_into('<I', h, 16, zlib.crc32(h[:number(h, 12)]))
    put(path, off, h)


def traced(part, verb, path, trace):
    p = run(['strace', '-y', '-e', 'trace=%file,%desc', '-P', path, '-o', trace,
             part, verb, path])
    line = trace.read_text()
    assert p.stdout and re.search(r'\bopen(?:at2?)?\(', line), line
    assert not re.search(r'\b(?:p?write\w*|truncate|ftruncate|ioctl)\(', line), line
    return line


def linux(work, programs):
    part, paxgpt = (programs / n for n in ('paxpart', 'paxgpt'))
    if not (part.is_file() and os.access(part, os.X_OK)):
        print('FAIL PT-build: paxpart is not built', flush=True)
        return 1
    if not (paxgpt.is_file() and os.access(paxgpt, os.X_OK)):
        sys.exit('part fixtures require the built paxgpt')
    scratch = work / 'home'
    scratch.mkdir(exist_ok=True)
    env = {**os.environ, 'HOME': str(scratch), 'SHELL': '/bin/sh', 'LC_ALL': 'C',
           'PAX_DISKTOOLS_LOCALE': 'C.UTF-8'}

    def oracle(tool, *args, data=None):
        cmd = [ROOT / 'tools/disktools', work, tool, *args]
        return run(cmd, data=data, env={**env, 'PAX_DISKTOOLS_STDIN': str(int(data is not None))})

    bad = []

    def row(name, fn):
        try:
            fn()
        except (AssertionError, OSError, UnicodeError, ValueError, KeyError, subprocess.TimeoutExpired):
            traceback.print_exc()
            bad.append(name)
            print(f'FAIL {name}', flush=True)
        else:
            print(f'PASS {name}', flush=True)

    gpt, external = (work / n for n in ('paxgpt.img', 'sgdisk.img'))
    mbr, ebr = (work / n for n in ('dos.img', 'logical.img'))
    default_gpt(paxgpt, gpt)
    sized(external)
    oracle('sgdisk', '--clear', f'--disk-guid={SG_DISK}', '--new=1:2048:4095',
           f'--partition-guid=1:{SG_PARTS[0]}', '--typecode=1:8300', '--change-name=1:main',
           '--new=3:8192:12287', f'--partition-guid=3:{SG_PARTS[1]}', '--typecode=3:ef00',
           '--change-name=3:boot-π-𐐷', '--attributes=3:set:63', external)
    for path, extended in ((mbr, False), (ebr, True)):
        sized(path)
        lines = ['label: dos', 'label-id: 0x1234abcd', 'unit: sectors', '',
                 f'{path}1 : start=2048,size=4096,type=83,bootable']
        if extended:
            lines += [f'{path}2 : start=16384,size=45056,type=5',
                      f'{path}5 : start=18432,size=2048,type=83',
                      f'{path}6 : start=24576,size=2048,type=83',
                      f'{path}7 : start=32768,size=4096,type=83']
        else:
            lines += [f'{path}3 : start=8192,size=4096,type=ef']
        oracle('sfdisk', path, data=('\n'.join(lines) + '\n').encode())
    locs = ebr_locations(ebr, 16384)
    assert len(locs) == 3, locs

    def compare(path, kind, slots):
        doc = commands(part, path, kind, slots)
        ref, rows = from_sfdisk(oracle('sfdisk', '--json', path), path)
        assert sorted(rows) == want_rows(doc), (ref, doc)
        assert ref['id'].lower() == doc['disk_id'].lower(), (ref, doc)
        if kind == 'gpt':
            assert int(doc['first_usable_lba']) == ref['firstlba'], (ref, doc)
            assert int(doc['last_usable_lba']) == ref['lastlba'], (ref, doc)
            v = oracle('sgdisk', '--verify', path)
            assert b'No problems found' in v.stdout and b'Warning' not in v.stdout + v.stderr, v
        return doc

    row('PT-GPT-pax', lambda: checked_bytes(gpt, 'gpt', work, 'PT-GPT-pax',
                                            lambda: compare(gpt, 'gpt', [1, 3])))

    def check_linux_gpt():
        doc = compare(external, 'gpt', [1, 3])
        # Bytes: some sgdisk builds print a name past U+FFFF as broken UTF-8; compare() checks the name.
        info = oracle('sgdisk', '--info=3', external).stdout
        assert doc['partitions'][1]['attributes'] == '0x8000000000000000', doc
        assert re.search(rb'Attribute flags:\s+8000000000000000\b', info), info

    row('PT-GPT-linux', lambda: checked_bytes(external, 'gpt', work, 'PT-GPT-linux', check_linux_gpt))
    row('PT-MBR-primary', lambda: checked_bytes(mbr, 'mbr', work, 'PT-MBR-primary',
                                                lambda: compare(mbr, 'mbr', [1, 3])))

    def check_ebr():
        doc = compare(ebr, 'mbr', [1, 2, 5, 6, 7])
        links = [(int(e['lba']), int(e['next_lba']) if e['next_lba'] is not None else None)
                 for e in doc['ebr_chain']]
        assert links == list(zip(locs, locs[1:] + [None])), (links, locs)
        assert [x['role'] for x in doc['partitions']] == ['primary', 'extended', *(['logical'] * 3)]

    row('PT-EBR-list', lambda: checked_bytes(ebr, 'mbr', work, 'PT-EBR-list', check_ebr, ebrs=locs))

    def mutated(row_name, base, kind, change, codes, regions=()):
        path = work / (row_name + '.img')
        shutil.copyfile(base, path)
        change(path)
        row(row_name, lambda: checked_bytes(path, kind, work, row_name,
                                            lambda: refusal(part, path, codes), ebrs=regions))

    backup = SIZE - SECTOR
    mutated('PT-backup-crc', gpt, 'gpt',
            lambda p: put(p, backup + 16, bytes([window(p, backup + 16, 1)[0] ^ 1])),
            ['gpt-header-crc backup lba=', 'gpt-copy-ok primary lba=1'])

    def split(p):
        off = SIZE - 33 * SECTOR
        arr = bytearray(window(p, off, 32 * SECTOR))
        arr[56] = ord('X')
        put(p, off, arr)
        fix_header(p, SIZE // SECTOR - 1, arr)

    mutated('PT-GPT-split', gpt, 'gpt', split, ['gpt-copy-mismatch'])
    mutated('PT-EBR-cycle', ebr, 'mbr',
            lambda p: put(p, locs[1] * SECTOR + 462, window(p, locs[0] * SECTOR + 462, 16)),
            [f'ebr-cycle lba={locs[1]}'], locs)
    mutated('PT-EBR-bounds', ebr, 'mbr',
            lambda p: put(p, locs[0] * SECTOR + 470, struct.pack('<I', 45056)),
            [f'ebr-link-range lba={locs[0]}'], locs)

    def invalid_shapes():
        path = work / 'not-sector-sized.img'
        sized(path, 513)
        before = whole(path)
        refusal(part, path, ['geometry'])
        assert whole(path) == before
        path = work / 'blank.img'
        sized(path, SECTOR)
        refusal(part, path, ['no-table'])
        assert whole(path) == sha(bytes(SECTOR))
        path = work / 'not-an-image'
        path.mkdir(exist_ok=True)
        refusal(part, path, ['target-kind'], code=4)
        run([part, 'create', gpt], code=2)
        run([part, 'list', gpt, '--confirm'], code=2)

    row('PT-geometry', invalid_shapes)

    def extra_gpt():
        # Recalculate both CRCs: validity of both copies is not validity of their contents.
        def array_both(path, change):
            for off, head in ((2 * SECTOR, 1), (SIZE - 33 * SECTOR, SIZE // SECTOR - 1)):
                arr = bytearray(window(path, off, 32 * SECTOR))
                change(arr)
                put(path, off, arr)
                fix_header(path, head, arr)

        for name, change, message in (
                ('overlap', lambda a: struct.pack_into('<Q', a, 2 * 128 + 32, 3000), 'gpt-overlap'),
                ('high-bit', lambda a: struct.pack_into('<Q', a, 32, 1 << 63), 'gpt-partition-range'),
                ('zero-id', lambda a: a.__setitem__(slice(16, 32), bytes(16)), 'gpt-partition-guid'),
                ('surrogate', lambda a: struct.pack_into('<HH', a, 56, 0xd800, 0), 'gpt-name')):
            path = work / f'gpt-{name}.img'
            shutil.copyfile(gpt, path)
            array_both(path, change)
            checked_bytes(path, 'gpt', work, f'gpt-{name}', lambda: refusal(part, path, [message]))
        for name, off, raw, message in (
                ('primary-crc', 512 + 16, bytes([window(gpt, 528, 1)[0] ^ 1]), 'gpt-header-crc primary'),
                ('hybrid', 462 + 4, b'\x83', 'gpt-hybrid-mbr'),
                ('short-protective', 458, struct.pack('<I', 2048), 'gpt-protective-mbr')):
            path = work / f'gpt-{name}.img'
            shutil.copyfile(gpt, path)
            put(path, off, raw)
            checked_bytes(path, 'gpt', work, f'gpt-{name}', lambda: refusal(part, path, [message]))

    row('PT-GPT-invalid', extra_gpt)

    def sparse_gpt():
        path = work / 'high.img'
        first = (1 << 32) + 2048
        label = 'quoted " \\ π \N{RIGHT-TO-LEFT OVERRIDE}'
        pax_gpt(paxgpt, path, f'1:linux:{first}:{first + 2047}:{label}', size='2097156M')
        put(path, 3072 * SECTOR, b'early guard')
        put(path, (first + 1024) * SECTOR, b'late guard')
        # Put one guard into the high region paired with the front digest.
        put(path, first * SECTOR, b'high guard')
        def check():
            doc = commands(part, path, 'gpt', [1])
            assert doc['partitions'][0]['start_lba'] == str(first), doc
            assert doc['partitions'][0]['name'] == label, doc
            assert window(path, (first + 1024) * SECTOR, 10) == b'late guard'
            for verb in ('list', 'dump', 'verify'):
                traced(part, verb, path, work / f'PT-GPT-sparse-{verb}.log')
        checked_bytes(path, 'gpt', work, 'PT-GPT-sparse', check, sparse=True)

    row('PT-GPT-sparse', sparse_gpt)

    def read_only():
        path = work / 'mode.img'
        shutil.copyfile(gpt, path)
        def check():
            # A writable fixture is deliberate: changing O_RDONLY to O_RDWR
            # must fail even if no data is written and the caller is root.
            for verb in ('list', 'dump', 'verify'):
                line = traced(part, verb, path, work / f'PT-RO-open-{verb}.log')
                assert re.search(r'\bopen(?:at2?)?\(.*\bO_RDONLY\b', line), line
                assert not re.search(r'O_RDWR|O_WRONLY|O_CREAT|O_TRUNC', line), line
        checked_bytes(path, 'gpt', work, 'PT-RO-open', check)
        path.chmod(0o444)
        try:
            run([part, 'verify', path])
        finally:
            path.chmod(0o644)

    row('PT-RO-open', read_only)
    return int(bool(bad))


def guest_fixture(work, programs):
    default_gpt(programs / 'paxgpt', work / 'scratch.img')
    sized(work / 'guard.img')
    shutil.copyfile(work / 'scratch.img', work / 'four-k.img')
    return 0


def guest_digests(work, _programs):
    for name, kind in (('guard.img', 'mbr'), ('scratch.img', 'gpt'), ('four-k.img', 'gpt')):
        size, spans, digest = snapshot(work / name, kind)
        for region, lba, sectors, h in [*spans, ('whole', 0, size // SECTOR, digest)]:
            print(f'{name} {region} lba={lba} sectors={sectors} sha256={h}')
    return 0


def guest_check(work, programs):
    p = work / 'scratch.img'
    log = (work / 'serial.log').read_bytes().replace(b'\r', b'')
    ref = json.loads(run([programs / 'paxpart', 'dump', p]).stdout)
    assert [x['slot'] for x in ref['partitions']] == [1, 3], ref
    dump = log.split(b'PT-guest-dump-start\n', 1)[1].split(b'PT-guest-dump-end:0\n', 1)[0]
    # The kernel can log process lines alongside stdout. The dump is one line.
    records = [json.loads(line) for line in dump.splitlines() if line.startswith(b'{"version":')]
    assert records == [ref], (dump, ref)
    readable = log.split(b'PT-guest-list-start\n', 1)[1].split(b'PT-guest-list-end:0\n', 1)[0]
    assert re.search(rb'^3 8192 12287 4096 ', readable, re.M), readable
    assert b'OK gpt (primary and backup)' in log and b'PT-guest-verify-end:0\n' in log, log
    assert b'target-partition' in log and b'PT-guest-partition-end:4\n' in log, log
    assert b'geometry' in log and b'PT-guest-4kn-end:3\n' in log, log
    return 0


if __name__ == '__main__':
    mode, output, programs = sys.argv[1:]
    output, programs = Path(output).resolve(), Path(programs).resolve()
    output.mkdir(parents=True, exist_ok=True)
    modes = {'linux': linux, 'guest-fixture': guest_fixture, 'guest-digests': guest_digests, 'guest-check': guest_check}
    sys.exit(modes[mode](output, programs))
