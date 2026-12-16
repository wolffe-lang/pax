#!/usr/bin/env python3
"""fsck.ext2 at size: the formatter's five big geometries, at 16 inodes a group and at the
installer's density, a 1 TB root, repairs past block 2^31 and in the last group. No
implementation source is used; mke2fs, e2fsck and debugfs are black boxes.

    capacity.py CHECKER WORK PAXEXT2

Rows (one verdict line each; a planned row without one is a FAIL):
  F-size-8G, -64G, -500G, -4T, -16T  the formatter's big sizes (16 TiB less a block the
      largest), 16 inodes a group as tests/mpx6-disktools.d/big.py makes them:
      -fn exits 0 with no finding where e2fsck -fn exits 0; neither -fn nor
      -fy writes (the image's mtime and ctime stay) or changes a byte (a hash
      of its nonzero blocks and their numbers stays); the checker's peak resident set is at most the floor plus its
      planned state plus 32 MiB, and the bytes it reads at most its reads' plan plus 1% and 2 MiB. The plan
      (main.lu's header), from the image's own superblock and descriptors, with B blocks, G groups, I inodes a
      group of S bytes each, L groups whose descriptors count an inode in use and K the block size:
        state  B/8 + 80 G + 3 I L + I S (one group's table while it is read)
        reads  every table once, the L groups' twice more, both bitmaps of every group: I S G + 2 I S L + 2 K G,
               and for a journal mapped by J indirect blocks, 2 K J + K + S more (pass 1 walks them, the
               journal's map walks them once again, then its superblock and its inode)
  F-journal-map  8 GiB of ext3 at 16 inodes a group with a 1 GiB journal (262,144 blocks, mapped by 257
      indirect blocks; mke2fs allocates the journal's blocks, so the image holds about 1 GiB): held to the same
      four checks, so the journal's map reads each indirect block once, not once for every journal block
      under it.
  F-dense-8G, -64G, -500G, -4T, -16T  the same five sizes at the density the formatter gives them
      (tools/mkdisktools' paxext2: 8,192 inodes a group below 4 TiB, 4,096 from there), made by mke2fs with
      that geometry and its inode tables left as holes; held to the same four checks. F-dense-16T is
      local-only (PAX_FSCK_LOCAL_BIG=1): its two checks each read 138 GB of inode tables, about a quarter of an
      hour together at the speed hosted runners ran the other rows, more than the hosted job's time holds
      beside its other phases.
  F-dense-geometry  paxext2's own 8 GiB and 64 GiB volumes and the F-dense fixtures of those sizes agree in
      every geometry field dumpe2fs -h prints for them (blocks, inodes, both per-group counts, first block,
      inode size, features): the fixtures are the formatter's geometry.
  F-late-repair  on the 16T image, an inode of the last group made live with a link count of 2 and one
      name, and a set bit no file holds in the same group: -fn exits 4 naming both; -fy repairs both, and
      after it e2fsck -fn and -fn are clean and the inode's link count is e2fsck -fy's (1).
  F-big-repair  two block bitmap differences planted past block 2^31 of the
      16T image: -fy repairs both as e2fsck -fy does (the superblock, the
      descriptors and both bitmap blocks equal, but for the check times) and
      e2fsck -fn is clean after.
  F-size-owner, F-size-owner-ext3  a 1 TB root: 244,173,745 blocks and
      61,046,784 inodes (mke2fs's default density at that size), ext2 and
      ext3. Local-only: each needs room for about 16 GB of inode tables
      should mke2fs write them, so they run only with PAX_FSCK_LOCAL_BIG=1
      and otherwise print SKIP and why.
      (The F-dense rows write no table: mke2fs leaves them as holes, as measured on
      the pinned e2fsprogs, and the first dense fixture checks it; see DENSE_HOLES.)
  F-local-skips  the skipped set is exactly the local rows, or empty when
      PAX_FSCK_LOCAL_BIG=1; every planned row printed one verdict.

No row fills the disk: before an image is made the space for its worst case is checked, and after every write
to an image (mke2fs, debugfs, a flipped bit, a copy, a repair, paxext2) it may hold at most 2 GiB of allocated
blocks, or the row FAILs and removes it.

The checker runs from a small parent (peak.py) under RLIMIT_AS; the floor is
/bin/true measured the same way. e2fsck's peak is measured the same way when
it is a native binary (PAX_FSCK_ORACLE_BIN); a containerized oracle's is not
measurable from here and is printed as such.
"""
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time

EPOCH = 1700000000
UUID = '72727272-7272-4272-8272-727272727272'
FEATURES = 'filetype,sparse_super,large_file,^resize_inode,^dir_index'
# paxext2's own features: no extended attributes either.
DENSE_FEATURES = FEATURES + ',^ext_attr'
CLEAN = b'fsck.ext2: 0 findings, 0 planned repairs, 0 uncorrected'
MIB = 1 << 20
GIB = 1 << 30
ALLOC_CAP = 2 * GIB  # the most any image a row writes may hold (the 16T fixtures hold 1.2 GB)
SIZES = [('8G', 8 << 30), ('64G', 64 << 30), ('500G', 500000000000), ('4T', 4000000000000),
         ('16T', (1 << 44) - 4096)]
LOCAL = ['F-dense-16T', 'F-size-owner', 'F-size-owner-ext3']
ROWS = ['F-size-8G', 'F-size-64G', 'F-size-500G', 'F-size-4T', 'F-size-16T', 'F-journal-map',
        'F-big-repair', 'F-late-repair', 'F-dense-8G', 'F-dense-64G', 'F-dense-500G', 'F-dense-4T',
        'F-dense-geometry', *LOCAL]

checker, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
paxext2 = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None
here = Path(__file__).resolve().parent
work.mkdir(parents=True, exist_ok=True)
local = os.environ.get('PAX_FSCK_LOCAL_BIG') == '1'
verdicts = {}


def verdict(row, kind, text):
    verdicts.setdefault(row, []).append(kind)
    print(f'{kind} {row}: {text}', flush=True)


def run(argv):
    return subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env={**os.environ, 'LC_ALL': 'C', 'E2FSPROGS_FAKE_TIME': str(EPOCH)})


def measured(tag, cap, argv, reads=False):
    """Run argv from peak.py; return (status, peak KiB, seconds, output), and the bytes read when asked."""
    out = work / (tag + '.peak.json')
    out.unlink(missing_ok=True)
    p = run([sys.executable, '-I', '-B', here / 'peak.py', out, cap, *argv])
    (work / (tag + '.log')).write_bytes(p.stdout)
    if not out.exists():
        raise RuntimeError('no peak report', p.returncode, p.stdout[-400:])
    m = json.loads(out.read_text())
    got = m['status'], m['maxrss_kib'], m['seconds'], p.stdout
    return (*got, m.get('rchar')) if reads else got


def native(program):
    path = shutil.which(program)
    if not path:
        return False
    with open(path, 'rb') as f:
        return f.read(4) == b'\x7fELF'


def extents(path):
    """Yield (offset, length) of every data extent, by SEEK_DATA/SEEK_HOLE."""
    with open(path, 'rb') as f:
        end = os.fstat(f.fileno()).st_size
        at = 0
        while at < end:
            try:
                start = os.lseek(f.fileno(), at, os.SEEK_DATA)
            except OSError as error:
                if error.errno == errno.ENXIO:
                    return
                raise
            stop = os.lseek(f.fileno(), start, os.SEEK_HOLE)
            yield start, stop - start
            at = stop


ZERO = bytes(4096)


def content(path):
    """A hash of every 4 KiB block that is not all zero, with its number. Holes and zeroed
    ranges hash alike however the host maps them, so a moved extent map compares equal and
    any written byte compares different, whether or not the clock moved."""
    h = hashlib.sha256()
    last = -1
    with open(path, 'rb') as f:
        for start, length in extents(path):
            at, end = start // 4096 * 4096, (start + length + 4095) // 4096 * 4096
            f.seek(at)
            while at < end:
                chunk = f.read(min(end - at, 8 * MIB))
                if not chunk:
                    break
                if chunk.count(0) != len(chunk):
                    for i in range(0, len(chunk), 4096):
                        block = (at + i) // 4096
                        piece = chunk[i:i + 4096]
                        if block > last and piece != ZERO[:len(piece)]:
                            h.update(struct.pack('<Q', block))
                            h.update(piece)
                last = max(last, (at + len(chunk) - 1) // 4096)
                at += len(chunk)
    return h.hexdigest()


def stamp(path):
    """Size, mtime and ctime: any write the checker makes moves them."""
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns, st.st_ctime_ns


def layout_change(before, after):
    """The first data extents (start block, blocks) only one of two listings has. The host's
    ext4 can move this map with no write (zeroed ranges read in become data), so it is
    printed, never a verdict by itself."""
    a, b = set(before), set(after)
    blocks = lambda xs: [(at // 4096, n // 4096) for at, n in sorted(xs)[:4]]
    return {'only_before': blocks(a - b), 'only_after': blocks(b - a)}


def allocated(path):
    return path.stat().st_blocks * 512


def guard(path, what):
    """At most ALLOC_CAP bytes allocated in PATH after WHAT wrote it: a fixture that stops being sparse FAILs its
    row, whose finally removes it, rather than filling the disk."""
    got = allocated(path)
    assert got <= ALLOC_CAP, ('allocated', path.name, got, 'bytes after', what, 'over', ALLOC_CAP)


def copy_sparse(src, dst):
    free = shutil.disk_usage(dst.parent).free
    assert free > allocated(src) + 2 * GIB, ('space for a copy', str(dst.parent), free, allocated(src))
    p = run(['cp', '--sparse=always', src, dst])
    assert p.returncode == 0, ('cp', p.returncode, p.stdout[-300:])
    guard(dst, 'cp --sparse=always')


def read(path, at, n):
    with open(path, 'rb') as f:
        f.seek(at)
        b = f.read(n)
    assert len(b) == n, ('short read', path, at, n)
    return b


def geometry(path):
    sb = read(path, 1024, 1024)
    inodes, blocks, bpg, ipg = (struct.unpack_from('<I', sb, at)[0] for at in (0, 4, 32, 40))
    first = struct.unpack_from('<I', sb, 20)[0]
    return {'blocks': blocks, 'inodes': inodes, 'groups': (blocks - first + bpg - 1) // bpg,
            'bpg': bpg, 'ipg': ipg, 'first': first}


def dense_ipg(size, groups):
    """paxext2's inodes a group (user/disktools/paxext2/main.lu `layout`): mke2fs 1.47.0's density,
    an inode per 16 KiB below 4 TiB and per 32 KiB from there, spread over the groups in multiples of 16."""
    ratio = 4096 if size < 512 * MIB else 16384 if size < 4 << 40 else 32768
    return ((size // ratio + groups - 1) // groups + 15) // 16 * 16


def make(path, size, ext3, density, journal_mib=None):
    """A fresh image of SIZE bytes by mke2fs; returns its seconds. density: 'small' (16 inodes a group),
    'default' (mke2fs's own) or 'dense' (paxext2's geometry and features, the inode tables left as the
    holes mke2fs leaves on a fresh sparse file). An ext3 journal's blocks are allocated even with
    lazy_journal_init (measured: 1 GiB for a 1 GiB journal), so an ext3 image holds its journal, within the
    2 GiB guard; JOURNAL_MIB is its size when given, else mke2fs's own."""
    path.unlink(missing_ok=True)
    with path.open('wb') as f:
        f.truncate(size)
    blocks = size // 4096
    groups = (blocks + 32767) // 32768
    argv = ['mke2fs', '-q', '-F', '-t', 'ext3' if ext3 else 'ext2', '-b', '4096', '-I', '256',
            '-O', DENSE_FEATURES if density == 'dense' else FEATURES, '-U', UUID,
            '-E', ('' if density == 'dense' else 'lazy_itable_init=0,') + ('lazy_journal_init=1,' if ext3 else '')
            + 'hash_seed=' + UUID]
    if journal_mib:
        argv += ['-J', 'size=%d' % journal_mib]
    if density == 'small':
        argv += ['-N', str(groups * 16)]
    elif density == 'dense':
        argv += ['-g', '32768', '-N', str(groups * dense_ipg(size, groups))]
    start = time.monotonic()
    p = run([*argv, path])
    (work / (path.stem + '.mke2fs.log')).write_bytes(p.stdout)
    assert p.returncode == 0, ('mke2fs', p.returncode, p.stdout[-400:])
    guard(path, 'mke2fs')
    return time.monotonic() - start


# Whether mke2fs leaves a dense fixture's inode tables as holes, measured on the first one made (F-dense-8G,
# whose tables are 128 MiB): until then, and if not, every dense fixture is counted as writing them, so a host
# whose mke2fs writes them refuses the large sizes for space instead of filling its disk.
DENSE_HOLES = None


def need_space(path, size, density):
    blocks = size // 4096
    groups = (blocks + 32767) // 32768
    # One inode-table block a group, or mke2fs's default of an inode per
    # 16 KiB (256 bytes each: 64 bytes a 4 KiB block), or the formatter's
    # density, none of it written when the tables stay holes; bitmaps and
    # backups; a journal of at most 1 GiB.
    dense = 0 if DENSE_HOLES else groups * dense_ipg(size, groups) * 256
    tables = {'small': groups * 4096, 'default': blocks * 64, 'dense': dense}[density]
    needed = tables + groups * 3 * 4096 + (1 << 30)
    free = shutil.disk_usage(path.parent).free
    assert free > needed + (2 << 30), ('space', path.parent, free, needed)


FLOOR = None


def floor():
    global FLOOR
    if FLOOR is None:
        status, peak, _, _ = measured('floor', 0, ['true'])
        assert status == 0, ('floor', status)
        FLOOR = peak
    return FLOOR


def cap_for(g):
    return g['blocks'] // 8 + 3 * g['inodes'] + (1 << 30)


def journal_blocks(path, sb, gd, bs, ipg, isize):
    """A journal's blocks and the indirect blocks that map them, from its inode: (0, 0) with no journal, no
    indirect blocks for an extent-mapped one."""
    if not struct.unpack_from('<I', sb, 92)[0] & 4:
        return 0, 0
    ino = struct.unpack_from('<I', sb, 224)[0]
    table = struct.unpack_from('<I', gd, (ino - 1) // ipg * 32 + 8)[0]
    raw = read(path, table * bs + (ino - 1) % ipg * isize, isize)
    blocks = struct.unpack_from('<I', raw, 4)[0] // bs
    if struct.unpack_from('<I', raw, 32)[0] & 0x80000:
        return blocks, 0
    per, left, indirect = bs // 4, max(blocks - 12, 0), 0
    for depth in (1, 2, 3):  # the single, double and triple indirect trees, each full before the next
        here = min(left, per ** depth)
        if here:
            indirect += sum(-(-here // per ** level) for level in range(1, depth + 1))
        left -= here
    return blocks, indirect


def plan(path):
    """The checker's plan for an image (main.lu's header), from its superblock and descriptors: its state's
    bytes and the bytes it reads, with L the groups whose descriptors count an inode in use."""
    sb = read(path, 1024, 1024)
    inodes, blocks, first, logbs, bpg, ipg = (struct.unpack_from('<I', sb, at)[0] for at in (0, 4, 20, 24, 32, 40))
    isize = struct.unpack_from('<H', sb, 88)[0]
    bs = 1024 << logbs
    groups = (blocks - first + bpg - 1) // bpg
    gd = read(path, (first + 1) * bs, groups * 32)
    live = sum(1 for g in range(groups) if struct.unpack_from('<H', gd, g * 32 + 14)[0] < ipg)
    state = (blocks - first + 7) // 8 + 80 * groups + 3 * ipg * live + ipg * isize
    reads = ipg * isize * groups + 2 * ipg * isize * live + 2 * bs * groups
    jblocks, jindirect = journal_blocks(path, sb, gd, bs, ipg, isize)
    if jblocks:
        reads += 2 * bs * jindirect + bs + isize
    return {'groups': groups, 'live_groups': live, 'state_bytes': state, 'read_bytes': reads,
            'journal_blocks': jblocks, 'journal_indirect': jindirect}


def replay_bytes(p, bs):
    """What a planned journal replay holds through the passes, beside plan()'s state (main.lu's header): the
    journal's map, 8 bytes a journal block; each tag's home, 8 bytes, room reserved for a tag in every journal
    block; two 8-byte slots for each distinct home (its last copy, its highest revocation); 16 bytes for each run
    of the journal's places (at most one more than its indirect or tree blocks); the journal superblock and the
    three indirect blocks walked. A tag needs a log block of its own, so no log the journal holds exceeds this:
    32 J + 16 (N + 1) + 4 K bytes."""
    return 32 * p['journal_blocks'] + 16 * (p['journal_indirect'] + 1) + 4 * bs


def bounded(row, p, peak, rchar):
    """The plan's two bounds: the peak at most the floor plus the state plus 32 MiB, the reads at most the
    plan's plus 1% and 2 MiB; a read count the host does not show fails rather than passes."""
    limit = floor() + (p['state_bytes'] + 32 * MIB) // 1024
    assert peak <= limit, ('peak', peak, 'KiB over', limit, p)
    assert isinstance(rchar, int) and rchar >= 0, ('invalid read count', rchar)
    most = p['read_bytes'] + p['read_bytes'] // 100 + 2 * MIB
    assert rchar <= most, ('read', rchar, 'bytes, over', most, p)


def oracle(tag, args):
    if native('e2fsck'):
        status, peak, seconds, out = measured(tag, 16 << 30, ['e2fsck', *args])
        return status, peak, seconds, out
    start = time.monotonic()
    p = run(['e2fsck', *args])
    (work / (tag + '.log')).write_bytes(p.stdout)
    return p.returncode, None, time.monotonic() - start, p.stdout


def size_row(row, size, ext3=False, density='small', journal_mib=None):
    image = work / (row + '.img')
    try:
        need_space(image, size, density)
        made = make(image, size, ext3, density, journal_mib)
        g = geometry(image)
        if density == 'default':
            assert (g['blocks'], g['inodes']) == (244173745, 61046784), ('owner geometry', g)
        if density == 'dense':
            assert g['inodes'] == g['groups'] * dense_ipg(size, g['groups']), ('dense geometry', g)
            global DENSE_HOLES
            if DENSE_HOLES is None:
                DENSE_HOLES = allocated(image) * 8 < g['inodes'] * 256
                print(f'capacity: dense fixtures keep their inode tables as holes: {DENSE_HOLES} '
                      f'({allocated(image)} bytes allocated for {g["inodes"] * 256} of tables)', flush=True)
        p = plan(image)
        if journal_mib:  # the journal this row is about: block-mapped, through the double indirect tree
            want = journal_mib * MIB // 4096
            assert (p['journal_blocks'], p['journal_indirect']) == (want, 1 + 1 + -(-(want - 12 - 1024) // 1024)), \
                ('the journal', p)
        es, epeak, esec, eout = oracle(row + '.e2fsck', ['-fn', image])
        assert es == 0, ('e2fsck -fn', es, eout[-400:])
        layout, before = list(extents(image)), stamp(image)
        t = time.monotonic()
        held = content(image)
        hashing = time.monotonic() - t
        ws, wpeak, wsec, wout, wread = measured(row + '.wolf-n', cap_for(g), [checker, '-fn', image], reads=True)
        assert ws == 0 and CLEAN in wout, ('fsck.ext2 -fn', ws, wout[-400:])
        assert stamp(image) == before, ('fsck.ext2 -fn wrote to the image', before, stamp(image),
                                        layout_change(layout, list(extents(image))))
        assert content(image) == held, ('fsck.ext2 -fn changed the image\'s bytes', layout_change(layout, list(extents(image))))
        ys, _, ysec, yout = measured(row + '.wolf-y', cap_for(g), [checker, '-fy', image])
        guard(image, 'fsck.ext2 -fy')
        assert ys == 0 and CLEAN in yout, ('fsck.ext2 -fy', ys, yout[-400:])
        moved = layout_change(layout, list(extents(image)))
        assert stamp(image) == before, ('fsck.ext2 -fy wrote to a clean image', before, stamp(image), moved)
        assert content(image) == held, ('fsck.ext2 -fy changed a clean image\'s bytes', moved)
        bounded(row, p, wpeak, wread)
        verdict(row, 'PASS', json.dumps({
            'blocks': g['blocks'], 'groups': g['groups'], 'inodes': g['inodes'], 'live_groups': p['live_groups'],
            'planned_bytes': p['state_bytes'], 'peak_kib': wpeak, 'floor_kib': floor(),
            'journal_blocks': p['journal_blocks'], 'journal_indirect_blocks': p['journal_indirect'],
            'planned_read_bytes': p['read_bytes'], 'read_bytes': wread,
            'e2fsck_peak_kib': epeak if epeak is not None else 'not measured (container oracle)',
            'fsck_seconds': wsec, 'repair_mode_seconds': ysec, 'e2fsck_seconds': round(esec, 3),
            'mke2fs_seconds': round(made, 3), 'allocated_bytes': allocated(image),
            'host_extents_moved': moved if moved['only_before'] or moved['only_after'] else 'no',
            'content_hash_seconds': round(hashing, 3)}))
    except Exception as e:  # every failure is this row's FAIL, never a silent stop
        verdict(row, 'FAIL', repr(e)[:600])
    finally:
        image.unlink(missing_ok=True)


def flip(path, block_bitmap, index, value):
    """Set or clear one bit of an on-disk bitmap block; assert it changes."""
    at = block_bitmap * 4096 + index // 8
    with open(path, 'r+b') as f:
        f.seek(at)
        old = f.read(1)[0]
        new = old | (1 << index % 8) if value else old & ~(1 << index % 8)
        assert new != old, ('bit already', value, block_bitmap, index)
        f.seek(at)
        f.write(bytes([new]))


def big_repair():
    row = 'F-big-repair'
    wolf, ref = work / (row + '.wolf.img'), work / (row + '.oracle.img')
    try:
        size = (1 << 44) - 4096
        need_space(wolf, size, 'small')
        make(wolf, size, False, 'small')
        copy_sparse(wolf, ref)
        g = geometry(wolf)
        gd = read(wolf, 4096, g['groups'] * 32)
        last, middle = g['groups'] - 1, 65536
        # Group 65536 begins at block 2^31: both its bitmap blocks lie past it.
        assert last > middle and middle * g['bpg'] >= 1 << 31, ('geometry', last, g['bpg'])
        last_bb = struct.unpack_from('<I', gd, last * 32)[0]
        middle_bb, middle_ib = struct.unpack_from('<II', gd, middle * 32)
        tail = g['blocks'] - 1 - g['first'] - last * g['bpg']
        planted = [(last, last_bb, tail, True), (middle, middle_bb, middle_ib - g['first'] - middle * g['bpg'], False)]
        for image in (wolf, ref):
            for _, bitmap, index, value in planted:
                flip(image, bitmap, index, value)
            guard(image, 'the planted bits')
        oy = run(['e2fsck', '-fy', ref])
        (work / (row + '.oracle-y.log')).write_bytes(oy.stdout)
        guard(ref, 'e2fsck -fy')
        assert oy.returncode == 1, ('e2fsck -fy', oy.returncode, oy.stdout[-600:])
        before, held = stamp(wolf), content(wolf)
        ns, _, _, nout = measured(row + '.wolf-n', cap_for(g), [checker, '-fn', wolf])
        assert ns == 4 and stamp(wolf) == before and content(wolf) == held, ('fsck.ext2 -fn', ns, nout[-600:])
        ys, ypeak, ysec, yout = measured(row + '.wolf-y', cap_for(g), [checker, '-fy', wolf])
        guard(wolf, 'fsck.ext2 -fy')
        assert ys == 1, ('fsck.ext2 -fy', ys, yout[-600:])
        for group, _, _, _ in planted:
            assert f'Block bitmap differences in group {group}'.encode() in yout, ('report', group, yout[-600:])
        ev = run(['e2fsck', '-fn', wolf])
        (work / (row + '.verify.log')).write_bytes(ev.stdout)
        assert ev.returncode == 0, ('e2fsck -fn after repair', ev.returncode, ev.stdout[-600:])
        again = run([checker, '-fn', wolf])
        assert again.returncode == 0 and CLEAN in again.stdout, ('again', again.returncode, again.stdout[-400:])
        a, b = bytearray(read(wolf, 1024, 1024)), bytearray(read(ref, 1024, 1024))
        for lo, hi in ((48, 52), (64, 68)):  # write time, last-check time
            a[lo:hi] = b[lo:hi] = bytes(4)
        assert a == b, ('superblock differs from the oracle repair',
                        [i for i in range(1024) if a[i] != b[i]][:16])
        assert read(wolf, 4096, len(gd)) == read(ref, 4096, len(gd)), ('descriptors differ',)
        for _, bitmap, _, _ in planted:
            assert read(wolf, bitmap * 4096, 4096) == read(ref, bitmap * 4096, 4096), ('bitmap differs', bitmap)
        verdict(row, 'PASS', json.dumps({'groups': [p[0] for p in planted], 'blocks': g['blocks'],
                                         'repair_peak_kib': ypeak, 'repair_seconds': ysec}))
    except Exception as e:
        verdict(row, 'FAIL', repr(e)[:600])
    finally:
        wolf.unlink(missing_ok=True)
        ref.unlink(missing_ok=True)


def debugfs_w(image, commands):
    """Apply debugfs -w commands to IMAGE in one run (each 16 TiB open reads every group's bitmaps)."""
    script = work / (image.stem + '.debugfs')
    script.write_text(''.join(c + '\n' for c in commands))
    p = run(['debugfs', '-w', '-f', script, image])
    (work / (image.stem + '.debugfs.log')).write_bytes(p.stdout)
    guard(image, 'debugfs -w')
    assert p.returncode == 0, ('debugfs', p.returncode, p.stdout[-400:])
    return p.stdout


def links_of(image, ino):
    p = run(['debugfs', '-R', 'stat <%d>' % ino, image])
    for word in p.stdout.decode(errors='replace').split('Links:')[1:2]:
        return int(word.split()[0])
    raise AssertionError(('no link count for inode', ino, p.stdout[-300:]))


def late_repair():
    """The last group of the 16T image: a live inode with a link count of 2 and one name, and a set bit no
    file holds. Every pass that reads a group again must reach it (main.lu: the groups with a block)."""
    row = 'F-late-repair'
    wolf, ref = work / (row + '.wolf.img'), work / (row + '.oracle.img')
    try:
        size = (1 << 44) - 4096
        need_space(wolf, size, 'small')
        make(wolf, size, False, 'small')
        g = geometry(wolf)
        last = g['groups'] - 1
        ino = last * g['ipg'] + 5
        lo = g['first'] + last * g['bpg']
        gd = read(wolf, 4096, g['groups'] * 32)
        bb, ib, table = struct.unpack_from('<III', gd, last * 32)
        spare = lo + 100
        assert max(bb, ib, table) < spare < g['blocks'], ('geometry', lo, bb, ib, table, g)
        debugfs_w(wolf, ['sif <%d> mode 0100644' % ino, 'sif <%d> links_count 2' % ino, 'seti <%d>' % ino,
                         'ln <%d> /late' % ino, 'setb %d' % spare])
        assert links_of(wolf, ino) == 2, ('the plant did not take',)
        copy_sparse(wolf, ref)
        oy = run(['e2fsck', '-fy', ref])
        (work / (row + '.oracle-y.log')).write_bytes(oy.stdout)
        guard(ref, 'e2fsck -fy')
        assert oy.returncode == 1, ('e2fsck -fy', oy.returncode, oy.stdout[-600:])
        before, held = stamp(wolf), content(wolf)
        ns, _, _, nout = measured(row + '.wolf-n', cap_for(g), [checker, '-fn', wolf])
        assert stamp(wolf) == before and content(wolf) == held, ('fsck.ext2 -fn changed the image',)
        for want in (f'Inode {ino}: ref count should be 1', f'Block bitmap differences in group {last}'):
            assert want.encode() in nout, ('fsck.ext2 -fn does not say', want, nout[-600:])
        assert ns == 4, ('fsck.ext2 -fn', ns, nout[-600:])
        ys, ypeak, ysec, yout = measured(row + '.wolf-y', cap_for(g), [checker, '-fy', wolf])
        guard(wolf, 'fsck.ext2 -fy')
        assert ys == 1, ('fsck.ext2 -fy', ys, yout[-600:])
        ev = run(['e2fsck', '-fn', wolf])
        (work / (row + '.verify.log')).write_bytes(ev.stdout)
        assert ev.returncode == 0, ('e2fsck -fn after repair', ev.returncode, ev.stdout[-600:])
        again = run([checker, '-fn', wolf])
        assert again.returncode == 0 and CLEAN in again.stdout, ('again', again.returncode, again.stdout[-400:])
        assert links_of(wolf, ino) == links_of(ref, ino) == 1, ('link counts', links_of(wolf, ino), links_of(ref, ino))
        verdict(row, 'PASS', json.dumps({'group': last, 'inode': ino, 'block': spare, 'repair_peak_kib': ypeak,
                                         'repair_seconds': ysec}))
    except Exception as e:
        verdict(row, 'FAIL', repr(e)[:600])
    finally:
        wolf.unlink(missing_ok=True)
        ref.unlink(missing_ok=True)


GEOMETRY_FIELDS = ('Block count', 'Inode count', 'Blocks per group', 'Inodes per group', 'First block',
                   'Inode size', 'Filesystem features')


def dumped(image):
    p = run(['dumpe2fs', '-h', image])
    assert p.returncode == 0, ('dumpe2fs -h', p.returncode, p.stdout[-300:])
    fields = {}
    for line in p.stdout.decode(errors='replace').splitlines():
        key, _, value = line.partition(':')
        if key.strip() in GEOMETRY_FIELDS:
            fields[key.strip()] = ' '.join(sorted(value.split()))
    assert len(fields) == len(GEOMETRY_FIELDS), ('dumpe2fs -h fields', fields)
    return fields


def dense_geometry():
    """The F-dense fixtures are the formatter's geometry: paxext2's own volume of the same size agrees in
    every field dumpe2fs -h prints for geometry."""
    row = 'F-dense-geometry'
    px, mk = work / (row + '.paxext2.img'), work / (row + '.mke2fs.img')
    try:
        assert paxext2 is not None and paxext2.is_file(), ('no paxext2 (the third argument)', paxext2)
        seen = {}
        for name, size in SIZES[:2]:
            px.unlink(missing_ok=True)
            px.touch()
            p = run([paxext2, '--label', 'pax-root', '--seed', 'capacity', str(size), px])
            guard(px, 'paxext2')
            assert p.returncode == 0, ('paxext2', name, p.returncode, p.stdout[-300:])
            make(mk, size, False, 'dense')
            a, b = dumped(px), dumped(mk)
            differ = {k: (a[k], b[k]) for k in GEOMETRY_FIELDS if a[k] != b[k]}
            assert not differ, ('paxext2 and the fixture differ', name, differ)
            seen[name] = a
            px.unlink()
            mk.unlink()
        verdict(row, 'PASS', json.dumps(seen))
    except Exception as e:
        verdict(row, 'FAIL', repr(e)[:600])
    finally:
        px.unlink(missing_ok=True)
        mk.unlink(missing_ok=True)


def main():
    floor()
    print(f'capacity: floor {floor()} KiB (/bin/true from peak.py); e2fsck '
          + ('native' if native('e2fsck') else 'in a container: its peak is not measured'), flush=True)
    for name, size in SIZES:
        size_row('F-size-' + name, size)
    size_row('F-journal-map', 8 << 30, ext3=True, journal_mib=1024)
    big_repair()
    late_repair()
    for name, size in SIZES:
        row = 'F-dense-' + name
        if row not in LOCAL or local:
            size_row(row, size, density='dense')
        else:
            verdict(row, 'SKIP', 'local-only: at 16 TiB the formatter\'s density means 138 GB of inode tables, read '
                    'twice, past the hosted job\'s time; run with PAX_FSCK_LOCAL_BIG=1')
    dense_geometry()
    owner = 244173745 * 4096
    for row, ext3 in [('F-size-owner', False), ('F-size-owner-ext3', True)]:
        if local:
            size_row(row, owner, ext3=ext3, density='default')
        else:
            verdict(row, 'SKIP', 'local-only: a 1 TB root (244,173,745 blocks, 61,046,784 inodes) needs room '
                    'for about 16 GB of inode tables; run with PAX_FSCK_LOCAL_BIG=1')
    missing = [r for r in ROWS if len(verdicts.get(r, [])) != 1]
    skipped = sorted(r for r in ROWS if verdicts.get(r) == ['SKIP'])
    want = [] if local else sorted(LOCAL)
    if missing or skipped != want:
        verdict('F-local-skips', 'FAIL', json.dumps({'without_one_verdict': missing, 'skipped': skipped, 'expected': want}))
    else:
        verdict('F-local-skips', 'PASS', json.dumps({'skipped': skipped, 'local': local}))
    failed = [r for r, v in verdicts.items() if 'FAIL' in v]
    print(f'capacity: {sum(v == ["PASS"] for v in verdicts.values())} pass, {len(skipped)} skip, {len(failed)} fail', flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
