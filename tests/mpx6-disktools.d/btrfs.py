#!/usr/bin/env python3
"""The rows of `paxbtrfs list`: btrfs.py PROGRAM WORK MKFS_BTRFS [ROW...]

Every image is made here by the pinned mkfs.btrfs, a program only run; the damaged ones are changed by btrfs_image.py,
once with the checksum left wrong and once with it made right again. The program under test must give each answer below,
write nothing, and never end by a signal, a trap or a wait.
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from btrfs_image import (CHUNK_TREE, FS_TREE, HEAD, ITEM, PTR, SUPER, SUPER_SIZE, Image, change_node, change_super, make_large)

U64 = lambda v: struct.pack('<Q', v)
U32 = lambda v: struct.pack('<I', v)
INCOMPAT = {0: 'mixed_backref', 1: 'default_subvol', 3: 'compress_lzo', 4: 'compress_zstd', 5: 'big_metadata', 6: 'extended_iref',
            8: 'skinny_metadata', 9: 'no_holes', 16: 'simple_quota'}
RO = {0: 'free_space_tree', 1: 'free_space_tree_valid', 2: 'verity', 3: 'block_group_tree'}
KNOWN = {('incompat', 2): 'mixed_groups', ('incompat', 7): 'raid56', ('incompat', 10): 'metadata_uuid', ('incompat', 11): 'raid1c34',
         ('incompat', 12): 'zoned', ('incompat', 13): 'extent_tree_v2', ('incompat', 14): 'raid_stripe_tree'}


class Wrong(Exception):
    pass


class Rows:
    def __init__(self, program, work, mkfs):
        self.program, self.work, self.mkfs = str(program), Path(work), str(mkfs)
        self.made = 0

    def new(self, *opts, root=None, devices=1, size=1 << 30):
        self.made += 1
        paths = [self.work / f'{self.made}.{i}.img' for i in range(devices)]
        for p in paths:
            with open(p, 'wb') as f:
                f.truncate(size)
        env = {'PATH': '/usr/bin:/bin', 'SOURCE_DATE_EPOCH': '1700000000', 'DETERMINISTIC_SEED': '1'}
        a = [self.mkfs, '-q', '-f', '-U', f'33333333-2222-4333-8444-{self.made:012d}', *opts, *(['--rootdir', str(root)] if root else []), *map(str, paths)]
        r = subprocess.run(a, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        if r.returncode:
            raise RuntimeError(f'mkfs.btrfs {opts}: {r.stderr.decode(errors="replace")}')
        return paths[0]

    def copy(self, path):
        """A sparse copy to damage."""
        self.made += 1
        q = self.work / f'{self.made}.copy.img'
        with open(path, 'rb') as f, open(q, 'wb') as g:
            while b := f.read(1 << 20):
                g.seek(len(b), 1) if b == bytes(len(b)) else g.write(b)
            g.truncate(f.tell())
        return q

    def run(self, *args, digest=None):
        path = args[-1]
        before = sha(path) if digest else None
        try:
            r = subprocess.run([self.program, *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise Wrong('no answer within 60 s')
        if r.returncode < 0 or r.returncode > 2 or b'wolf-trap' in r.stderr:
            raise Wrong(f'ended by itself: status {r.returncode} {r.stderr[-200:]!r}')
        if digest and sha(path) != before:
            raise Wrong('the source was written')
        return r

    def refused(self, path, words, *opts):
        """LIST must exit 1 with nothing on its output and exactly the line `paxbtrfs: PATH: WORDS` (a pattern)."""
        r = self.run('list', *opts, path)
        err = r.stderr.decode(errors='replace')
        if r.returncode != 1 or r.stdout or not re.fullmatch(re.escape(f'paxbtrfs: {path}: ') + words + '\n', err):
            raise Wrong(f'wanted `{words}`, got status {r.returncode} output {r.stdout[:80]!r} error {err[:300]!r}')

    def listed(self, path, *opts, note='', want=None):
        r = self.run('list', *opts, path)
        want = listing(want if want is not None else Image(path).subvolumes())
        err = r.stderr.decode(errors='replace')
        if r.returncode or r.stdout != want or not re.fullmatch(note, err):
            raise Wrong(f'status {r.returncode} error {err[:300]!r} output {r.stdout[:300]!r}, wanted {want[:300]!r}')

    # --- the images several rows share, made once ---

    def seed(self):
        d = self.work / 'seed'
        if not d.exists():
            for p in ('sub1/inner/sub2', 'sub3', 'plain dir/caf\u00e9'):
                (d / p).mkdir(parents=True)
            (d / 'sub1/file').write_text('one\n')
        return d

    def subvols(self):
        if not hasattr(self, '_subvols'):
            self._subvols = self.new('--subvol', 'rw:sub1', '--subvol', 'ro:sub1/inner/sub2', '--subvol', 'default:sub3', '--subvol',
                                     'rw:plain dir/caf\u00e9', root=self.seed())
        return self._subvols

    def deep(self, n):
        """The subvolume /z/dir/sub beside `n` files, in one file tree."""
        d = self.work / f'deep{n}'
        if not d.exists():
            (d / 'z/dir/sub').mkdir(parents=True)
            (d / 'files').mkdir()
            for i in range(n):
                (d / f'files/{i:06d}').touch()
        return self.new('--subvol', 'rw:z/dir/sub', root=d)

    def many(self):
        """A root tree of three levels: 4 KiB nodes and 1,000 subvolumes."""
        if not hasattr(self, '_many'):
            d = self.work / 'many'
            for i in range(1000):
                (d / f's{i:04d}').mkdir(parents=True)
            self._many = self.new('-n', '4096', *[a for i in range(1000) for a in ('--subvol', f'rw:s{i:04d}')], root=d)
            if Image(self._many).root_level < 2:
                raise RuntimeError('the root tree has fewer than three levels: this image does not show what it is for')
        return self._many


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def shown(name):
    """A name as `list` prints it: UTF-8 as it is; controls, backslash and other bytes as \\xNN."""
    out = ''
    for ch in name.decode('utf-8', 'surrogateescape'):
        c = ord(ch)
        out += f'\\x{c - 0xDC00:02x}' if 0xDC80 <= c <= 0xDCFF else f'\\x{c:02x}' if c < 32 or c in (92, 127) else ch
    return out


def listing(rows):
    return ('ID FLAGS PATH\n' + ''.join(f'{i} {f} {shown(p)}\n' for i, f, p in rows)).encode()


def source_descriptors(text, path):
    """From a trace: the descriptor the source was opened as, and every one that stands for it (the library keeps a duplicate)."""
    first = re.search(re.escape(str(path)) + r'".* = (\d+)$', text, re.M).group(1)
    fds = [first]
    for m in re.finditer(r'\b(?:dup|dup2|dup3|fcntl)\((\d+)(?:, (?:F_DUPFD\w*, )?\d+(?:, \w+)?)?\) = (\d+)$', text, re.M):
        if m.group(1) in fds and m.group(2) not in fds and ('dup' in m.group(0) or 'F_DUPFD' in m.group(0)):
            fds.append(m.group(2))
    if not any(re.search(rf'\bp?read(v|v2|64)?\({fd}, ', text) for fd in fds):
        raise RuntimeError(f'no read of the source on descriptors {fds}: the trace is not understood')
    return first, fds


# --- the rows ---------------------------------------------------------------

def b_super(r):
    good = r.subvols()
    r.listed(good)
    for edits, seal, words in (
            ([(0x40, b'_BHRfS_X')], True, 'no btrfs superblock'),
            ([(0x120, b'\x55')], False, 'damaged superblock at 65536'),
            ([(0x30, U64(SUPER + 4096))], True, 'damaged superblock at 65536'),
            ([(0x94, U32(12288))], True, 'damaged superblock at 65536'),
            ([(0x94, U32(131072))], True, 'damaged superblock at 65536'),
            ([(0x94, U32(0))], True, 'damaged superblock at 65536')):
        p = r.copy(good)
        change_super(p, edits, seal)
        r.refused(p, words)
    p = r.work / 'short.img'
    p.write_bytes(bytes(70000))
    r.refused(p, 'no btrfs superblock')
    with open(p := r.copy(good), 'r+b') as f:
        f.truncate(900 << 20)
    r.refused(p, 'the volume is longer than its device')


def b_feature(r):
    p = r.copy(r.subvols())
    im = Image(p)
    for word, at, have, allowed in (('compat', 0xAC, im.compat, {}), ('compat_ro', 0xB4, im.ro, RO), ('incompat', 0xBC, im.incompat, INCOMPAT)):
        for bit in range(64):
            change_super(p, [(at, U64(have | 1 << bit))])
            if bit in allowed:
                if r.run('list', p).returncode:
                    raise Wrong(f'{word} bit {bit} ({allowed[bit]}) must be read')
            else:
                r.refused(p, re.escape(f'unsupported feature: {word} bit {bit} ({KNOWN.get((word, bit), "unknown")})'))
        change_super(p, [(at, U64(have))])


def b_shape(r):
    for n, opts, words in (
            (2, ['-d', 'single', '-m', 'raid1'], 'the volume spans 2 devices; only one is supported'),
            (2, ['-d', 'raid0', '-m', 'raid0'], 'the volume spans 2 devices; only one is supported'),
            (2, ['-d', 'raid1', '-m', 'raid1'], 'the volume spans 2 devices; only one is supported'),
            (4, ['-d', 'raid10', '-m', 'raid10'], 'the volume spans 4 devices; only one is supported'),
            (1, ['-d', 'dup'], 'block groups of type DATA|DUP are not supported'),
            (1, ['--csum', 'xxhash'], 'checksum type 1 is not supported'),
            (1, ['--csum', 'sha256'], 'checksum type 2 is not supported'),
            (1, ['--csum', 'blake2'], 'checksum type 3 is not supported')):
        r.refused(r.new(*opts, devices=n), re.escape(words))
    p = r.copy(r.subvols())
    change_super(p, [(0x90, U32(8192))])
    r.refused(p, 'sector size 8192 is not supported')


def b_log(r):
    p = r.copy(r.subvols())
    want = Image(p).subvolumes()
    change_super(p, [(0x60, U64(Image(p).root))])
    r.refused(p, 'recent changes are in a log that is not replayed; mount it once on Linux, or use --nologreplay to read the older state')
    r.listed(p, '--nologreplay', want=want)


def b_dup(r):
    good = r.subvols()
    im = Image(good)
    want = im.subvolumes()
    for name, at in (('chunk tree', im.chunk_root), ('root tree', im.root)):
        if len(im.places(at)) != 2:
            raise RuntimeError('the image has no second copy')
        for copies, note in (([0], re.escape(f'paxbtrfs: {{}}: the second copy of the {name} at {at} was used\n')), ([1], '')):
            p = r.copy(good)
            change_node(Image(p), at, [(HEAD + 3, b'\xa5')], seal=False, copies=copies)
            r.listed(p, note=note.replace(re.escape('{}'), re.escape(str(p))), want=want)
        p = r.copy(good)
        change_node(Image(p), at, [(HEAD + 3, b'\xa5')], seal=False)
        r.refused(p, f'damaged {name} at {at}')


def b_nodes(r):
    for n in (4096, 16384, 65536):
        r.listed(r.new('-n', str(n), '--subvol', 'rw:sub1', '--subvol', 'ro:sub3', root=r.seed()))
    r.listed(r.many())


def b_bounds(r):
    good = r.subvols()
    im = Image(good)
    root, chunk, size = im.root, im.chunk_root, im.node_size
    count, = struct.unpack_from('<I', im.node(root), 0x60)
    last = HEAD + ITEM * (count - 1)
    room = size - HEAD
    for at, name, edits in (
            (root, 'root tree', [(0x60, U32(room // ITEM + 1))]),
            (root, 'root tree', [(0x60, U32(0xFFFFFFFF))]),
            (root, 'root tree', [(HEAD + 17, U32(room - 438))]),  # the first item's 439 bytes end one past the node
            (root, 'root tree', [(HEAD + 17, U32(0xFFFFFFF0))]),
            (root, 'root tree', [(HEAD + 21, U32(0xFFFFFFFF))]),
            (root, 'root tree', [(last + 17, U32(ITEM * count - 1))]),  # data one byte inside the item table
            (root, 'root tree', [(HEAD + 21, U32(238))]),  # a root item too short to hold its level
            (chunk, 'chunk tree', [(0x60, U32(room // ITEM + 1))])):
        p = r.copy(good)
        change_node(Image(p), at, edits)
        r.refused(p, f'damaged {name} at {at}')
    # one pointer more than an interior node has room for, every key before it in order
    many = Image(r.many())
    b, top = many.node(many.root), many.root
    n, = struct.unpack_from('<I', b, 0x60)
    full = (many.node_size - HEAD) // PTR
    ident, kind, off = struct.unpack_from('<QBQ', b, HEAD + PTR * (n - 1))
    more = b''.join(struct.pack('<QBQ', ident + i, kind, off) + b[HEAD + PTR * (n - 1) + 17:HEAD + PTR * n] for i in range(1, full - n + 1))
    p = r.copy(r.many())
    change_node(Image(p), top, [(0x60, U32(full + 1)), (HEAD + PTR * n, more)])
    r.refused(p, f'damaged root tree at {top}')
    # the last chunk item: its length, its number of stripes and its place on the device
    b = im.node(chunk)
    n, = struct.unpack_from('<I', b, 0x60)
    off, _sz = struct.unpack_from('<II', b, HEAD + ITEM * (n - 1) + 17)
    c = HEAD + off
    length, = struct.unpack_from('<Q', b, c)
    for edits in ([(c, U64(0))], [(c, U64(2 ** 64 - 4096))], [(c + 44, b'\0\0')], [(c + 44, b'\xff\xff')],
                  [(c + 56, U64(im.size - length + 4096))], [(c + 56, U64(2 ** 64 - 4096))], [(c + 48, U64(2))]):
        p = r.copy(good)
        change_node(Image(p), chunk, edits)
        r.refused(p, f'damaged chunk tree at {chunk}')
    for edits in ([(0xA0, U32(2049))], [(0xA0, U32(0))], [(0xA0, U32(im.array - 1))], [(0x32B + 8, b'\x01')], [(0x32B + 17 + 44, b'\xff\xff')]):
        p = r.copy(good)
        change_super(p, edits)
        r.refused(p, 'damaged superblock at 65536')
    for v in (im.root + 1, 2 ** 63, 2 ** 64 - size, 0):
        p = r.copy(good)
        change_super(p, [(0x50, U64(v))])
        r.refused(p, f'damaged root tree at {v}')


def b_keys(r):
    good = r.subvols()
    im = Image(good)
    ids = [k[0] for k, _d in im.root_items]
    if max(ids) < 2 ** 63:
        raise RuntimeError('no id above 2^63 in the root tree: nothing here shows the order is unsigned')
    r.listed(good)  # an id such as -9 is there, in its unsigned place, and is not a subvolume
    p = r.copy(good)
    b = im.node(im.root)
    one, two = b[HEAD:HEAD + 17], b[HEAD + ITEM:HEAD + ITEM + 17]
    change_node(Image(p), im.root, [(HEAD, two), (HEAD + ITEM, one)])
    r.refused(p, f'damaged root tree at {im.root}')
    p = r.copy(good)
    change_node(Image(p), im.root, [(HEAD + ITEM, one)])
    r.refused(p, f'damaged root tree at {im.root}')


def b_loop(r):
    good = r.many()
    im = Image(good)
    top = im.root
    child, = struct.unpack_from('<Q', im.node(top), HEAD + 17)
    second = im.node(top)[HEAD + PTR + 17:HEAD + PTR + 33]  # a sound node, in the wrong place
    gen = struct.unpack_from('<Q', im.node(top), 0x50)[0]
    for at, edits, where in (
            (top, [(HEAD + 17, U64(top) + U64(gen))], top),
            (top, [(HEAD + 17, second)], struct.unpack('<Q', second[:8])[0]),
            (top, [(HEAD + PTR + 17, im.node(top)[HEAD + 17:HEAD + 33])], child),
            (child, [(HEAD + 17, U64(top) + U64(gen))], top),
            (child, [(HEAD + 17, U64(child))], child),
            (child, [(0x64, b'\x05')], child),
            (child, [(0x50, U64(gen + 1))], child),
            (child, [(0x58, U64(CHUNK_TREE))], child),
            (child, [(0x30, U64(top))], child),
            (child, [(0x20, b'\xee')], child),
            (child, [(0x60, U32(0))], child)):
        p = r.copy(good)
        change_node(Image(p), at, edits)
        r.refused(p, f'damaged root tree at {where}')


def b_list(r):
    r.listed(r.subvols())
    r.listed(r.new(root=r.seed()))
    rows = Image(r.subvols()).subvolumes()
    if [(f, p) for _i, f, p in rows] != [('-', b'/'), ('-', b'/plain dir/caf\xc3\xa9'), ('-', b'/sub1'), ('read-only', b'/sub1/inner/sub2'), ('default', b'/sub3')] \
            and sorted((f, p) for _i, f, p in rows) != sorted([('-', b'/'), ('-', b'/plain dir/caf\xc3\xa9'), ('-', b'/sub1'), ('read-only', b'/sub1/inner/sub2'), ('default', b'/sub3')]):
        raise RuntimeError(f'the image does not hold the subvolumes it was made with: {rows}')


def b_large(r):
    """A device of 995,907,784,704 bytes, full to its last byte; the chunk tree has two levels and is older than the superblock."""
    size = 995907784704
    p = r.new('--subvol', 'rw:sub1', '--subvol', 'ro:sub3', root=r.seed())
    want = Image(p).subvolumes()
    leaves = make_large(p, size)
    im = Image(p)
    if im.chunk_level != 1 or len(leaves) < 5 or min(im.places(im.root)) < 2 ** 39 or struct.unpack_from('<Q', im.sb, 0xA4)[0] == im.generation:
        raise RuntimeError('the image does not have the shape it is for')
    r.listed(p, want=want)
    p.unlink()
    p = r.new(root=r.seed())
    leaves = make_large(p, size, end=4096)
    r.refused(p, f'damaged chunk tree at {leaves[-1]}')
    p.unlink()


def b_shared(r):
    """A subvolume below a directory of a large file tree. A node that a snapshot shares names the tree it was made for."""
    p = r.deep(3000)
    im = Image(p)
    at, level = struct.unpack_from('<Q', im.roots[FS_TREE], 176)[0], im.roots[FS_TREE][238]
    below = [a for a, lv, _b in im.nodes(at, level) if lv == 0]
    if level < 1:
        raise RuntimeError('the file tree has one level: no node below its root')
    want = im.subvolumes()
    r.listed(p)
    for owner, good in ((700, True), (CHUNK_TREE, False)):
        q = r.copy(p)
        for a in below:
            change_node(Image(q), a, [(0x58, U64(owner))])
        if good:
            r.listed(q, want=want)
        elif r.run('list', q).returncode != 1:
            raise Wrong('a file tree with a node of the chunk tree was read')


def b_reach(r):
    """The path of a subvolume is looked up: 30 files or 30,000 beside it, the reads grow only with the depth of the tree."""
    if shutil.which('strace') is None:
        raise RuntimeError('strace is needed to count reads')
    reads = {}
    for n in (30, 30000):
        p = r.deep(n)
        r.listed(p)
        log = r.work / f'reads-{n}'
        subprocess.run(['strace', '-f', '-e', 'trace=read,pread64,readv,preadv', '-o', str(log), r.program, 'list', str(p)],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        sizes = [int(m) for m in re.findall(r'= (\d+)$', log.read_text(errors='replace'), re.M)]
        reads[n] = (sum(sizes), Image(p).roots[FS_TREE][238])
    node = 16384
    more, deeper = reads[30000][0] - reads[30][0], reads[30000][1] - reads[30][1]
    if more > (2 * deeper + 2) * node:
        raise Wrong(f'{more} bytes more are read beside 30,000 files, for {deeper} more levels')


def b_source(r):
    good = r.subvols()
    if r.run('list', good, digest=True).returncode:
        raise Wrong('the good image was refused')
    os.chmod(good, 0o444)
    if shutil.which('strace') is None:
        raise RuntimeError('strace is needed to see how the source is opened')
    log = r.work / 'trace'
    subprocess.run(['strace', '-f', '-o', str(log), r.program, 'list', str(good)], stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    text = log.read_text(errors='replace')
    opens = [l for l in text.splitlines() if str(good) in l and re.search(r'\bopen(at)?\(', l)]
    if len(opens) != 1 or 'O_RDONLY' not in opens[0]:
        raise Wrong(f'the source is opened as {opens}')
    first, fds = source_descriptors(text, good)
    if not re.search(rf'fcntl\({first}, F_GETFL\)', text):
        raise Wrong('the kernel is not asked how the source is open')
    for fd in fds:
        if m := re.search(rf'^.*\b(p?write(v|v2|64)?|fallocate|ftruncate|fsync|fdatasync|sendfile|copy_file_range|splice)\({fd}, .*$', text, re.M):
            raise Wrong(f'a change to the source is tried: {m.group(0)}')
        if m := re.search(rf'^.*\bioctl\({fd}, (?!BLKGETSIZE64|TCGETS).*$', text, re.M):
            raise Wrong(f'the source is asked for more than its size: {m.group(0)}')


def b_usage(r):
    for a in ([], ['list'], ['list', '--what', 'x'], ['repair', 'x'], ['list', 'a', 'b'], ['list', '']):
        q = subprocess.run([r.program, *a], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        if q.returncode != 2 or q.stdout or b'usage: paxbtrfs list [--nologreplay] DEV' not in q.stderr:
            raise Wrong(f'{a}: status {q.returncode} {q.stderr[:200]!r}')
    r.refused(r.work / 'nothing-here', 'cannot be opened')
    r.refused(r.work, 'is not a disk or an image file')


ROWS = {'B-USAGE': b_usage, 'B-SUPER': b_super, 'B-FEATURE': b_feature, 'B-SHAPE': b_shape, 'B-LOG': b_log, 'B-DUP': b_dup, 'B-NODES': b_nodes,
        'B-BOUNDS': b_bounds, 'B-KEYS': b_keys, 'B-LOOP': b_loop, 'B-LIST': b_list, 'B-LARGE': b_large, 'B-SHARED': b_shared, 'B-REACH': b_reach, 'B-SOURCE': b_source}


def main():
    program, work, mkfs, *only = sys.argv[1:]
    work = Path(work)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    r = Rows(program, work.resolve(), mkfs)
    red = 0
    for name in only or ROWS:
        try:
            ROWS[name](r)
            print(f'PASS {name}', flush=True)
        except Wrong as e:
            red += 1
            print(f'FAIL {name}: {e}', flush=True)
    for p in work.glob('*.img'):
        p.unlink()
    return 1 if red else 0


if __name__ == '__main__':
    sys.exit(main())
