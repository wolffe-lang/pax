"""Read and damage btrfs images, for the rows of paxbtrfs; written from the public documents docs/SOURCES.md lists.

`Image` reads one device with SINGLE or DUP chunks. `change` rewrites bytes of a node or of the superblock and, unless
told not to, makes the checksum right again: a program must not rely on a checksum to keep hostile numbers out.
"""
import struct

SUPER, SUPER_SIZE = 0x10000, 0x1000
HEAD, ITEM, PTR = 101, 25, 33
ROOT_TREE, CHUNK_TREE, FS_TREE = 1, 3, 5
INODE_REF, DIR_ITEM, DIR_INDEX, ROOT_ITEM, ROOT_BACKREF, CHUNK_ITEM = 12, 84, 96, 132, 144, 228
M64 = (1 << 64) - 1


class Bad(Exception):
    pass


def _table():
    out = []
    for n in range(256):
        for _ in range(8):
            n = n >> 1 ^ 0x82F63B78 if n & 1 else n >> 1
        out.append(n)
    return out


_T = _table()


def crc32c(data):
    c = 0xFFFFFFFF
    for b in data:
        c = _T[(c ^ b) & 255] ^ c >> 8
    return c ^ 0xFFFFFFFF


def key(b, at=0):
    return struct.unpack_from('<QBQ', b, at)


class Image:
    def __init__(self, path):
        self.path = path
        with open(path, 'rb') as f:
            self.size = f.seek(0, 2)
        s = self.sb = self.raw(SUPER, SUPER_SIZE)
        u = struct.unpack_from
        self.generation, self.root, self.chunk_root, self.log_root = u('<4Q', s, 0x48)
        self.devices, self.sector, self.node_size, _l, _s, self.array = u('<Q5I', s, 0x88)
        self.compat, self.ro, self.incompat = u('<3Q', s, 0xAC)
        self.csum_type, self.root_level, self.chunk_level = u('<HBB', s, 0xC4)
        self.chunks, p = {}, 0x32B
        while p < 0x32B + self.array:
            start = key(s, p)[2]
            n, = u('<H', s, p + 17 + 44)
            self._chunk(start, s[p + 17:p + 65 + 32 * n])
            p += 65 + 32 * n
        for k, d in self.tree(self.chunk_root, self.chunk_level):
            if k[1] == CHUNK_ITEM:
                self._chunk(k[2], d)
        self.root_items = list(self.tree(self.root, self.root_level))
        self.roots = {k[0]: d for k, d in self.root_items if k[1] == ROOT_ITEM}

    def raw(self, at, n):
        with open(self.path, 'rb') as f:
            f.seek(at)
            return f.read(n)

    def _chunk(self, start, b):
        length, _o, _s, kind = struct.unpack_from('<4Q', b)
        n, = struct.unpack_from('<H', b, 44)
        self.chunks[start] = (length, kind, [struct.unpack_from('<Q', b, 56 + 32 * i)[0] for i in range(n)])

    def places(self, at):
        """The device offsets of every copy of logical address `at`."""
        for start, (length, _k, stripes) in self.chunks.items():
            if start <= at < start + length:
                return [s + at - start for s in stripes]
        raise Bad(f'no chunk holds {at}')

    def node(self, at):
        b = self.raw(self.places(at)[0], self.node_size)
        if struct.unpack_from('<I', b)[0] != crc32c(b[32:]):
            raise Bad(f'checksum of node {at}')
        return b

    def nodes(self, at, level):
        """(address, level, bytes) of every node below and with `at`, parents first."""
        b = self.node(at)
        yield at, level, b
        if level:
            for i in range(struct.unpack_from('<I', b, 0x60)[0]):
                yield from self.nodes(struct.unpack_from('<Q', b, HEAD + PTR * i + 17)[0], level - 1)

    def tree(self, at, level):
        for _at, lv, b in self.nodes(at, level):
            if lv == 0:
                for i in range(struct.unpack_from('<I', b, 0x60)[0]):
                    off, size = struct.unpack_from('<II', b, HEAD + ITEM * i + 17)
                    yield key(b, HEAD + ITEM * i), b[HEAD + off:HEAD + off + size]

    def items(self, root):
        d = self.roots[root]
        return self.tree(struct.unpack_from('<Q', d, 176)[0], d[238])

    def subvolumes(self):
        """[(id, flags, path)] in order of id, as `paxbtrfs list` should give them."""
        up = {}
        default = FS_TREE
        for k, d in self.root_items:
            if k[1] == ROOT_BACKREF:
                parent, (dirid, _seq, n) = k[2], struct.unpack_from('<QQH', d)
                up[k[0]] = (parent, dirid, d[18:18 + n])
            elif k[1] == DIR_ITEM and k[0] == 6 and d[30:37] == b'default':
                default = key(d)[0]
        refs = {}

        def inside(root, dirid):
            """The path of directory `dirid` below its subvolume's top."""
            if root not in refs:
                refs[root] = {k[0]: (k[2], d[10:10 + struct.unpack_from('<H', d, 8)[0]]) for k, d in self.items(root) if k[1] == INODE_REF}
            out = b''
            while dirid != 256:
                dirid, name = refs[root][dirid]
                out = b'/' + name + out
            return out

        def path(i):
            if i == FS_TREE:
                return b''
            parent, dirid, name = up[i]
            return path(parent) + inside(parent, dirid) + b'/' + name
        out = []
        for i, d in sorted(self.roots.items()):
            if (i == FS_TREE or 256 <= i <= M64 - 255) and struct.unpack_from('<I', d, 216)[0]:
                flags = ['read-only'] if struct.unpack_from('<Q', d, 208)[0] & 1 else []
                flags += ['snapshot'] if any(d[263:279]) else []
                flags += ['default'] if i == default else []
                out.append((i, ','.join(flags) or '-', path(i) or b'/'))
        return out


def change_super(path, edits, seal=True):
    """`edits`: [(offset, bytes)] in the first superblock."""
    with open(path, 'r+b') as f:
        f.seek(SUPER)
        b = bytearray(f.read(SUPER_SIZE))
        for at, new in edits:
            b[at:at + len(new)] = new
        if seal:
            b[:4] = struct.pack('<I', crc32c(b[32:]))
        f.seek(SUPER)
        f.write(b)


def change_node(im, at, edits, seal=True, copies=None):
    """`edits` in every copy of the node at logical `at`, or in the `copies` named."""
    b = bytearray(im.node(at))
    for o, new in edits:
        b[o:o + len(new)] = new
    if seal:
        b[:4] = struct.pack('<I', crc32c(b[32:]))
    with open(im.path, 'r+b') as f:
        for i, p in enumerate(im.places(at)):
            if copies is None or i in copies:
                f.seek(p)
                f.write(b)


def make_large(path, size, end=0):
    """Turn a fresh small image into the shape of an old, full, large volume, with every checksum right.

    The device becomes `size` bytes (sparse). The chunk tree gets a chunk of 1 GiB for each GiB there is, the last one ending
    `end` bytes past the device's end (0: exactly at it), and so two levels; its root is older than the superblock. The
    first metadata chunk moves to the far end of the device. Returns the chunk tree's leaves, by address.
    """
    im = Image(path)
    gib, old = 1 << 30, im.generation - 1
    items = [(k, d) for k, d in im.tree(im.chunk_root, im.chunk_level)]
    with open(path, 'r+b') as f:
        f.truncate(size)
        out, top = [], 0
        for k, d in items:
            if k[1] == CHUNK_ITEM:
                length, _o, _s, kind = struct.unpack_from('<4Q', d)
                top = max(top, k[2] + length)
                if kind & 4:  # metadata: both copies go far away
                    n, = struct.unpack_from('<H', d, 44)
                    d = bytearray(d)
                    for i in range(n):
                        at, = struct.unpack_from('<Q', d, 56 + 32 * i)
                        far = size - (3 + i) * gib
                        f.seek(at)
                        b = f.read(length)
                        f.seek(far)
                        f.write(b)
                        struct.pack_into('<Q', d, 56 + 32 * i, far)
                        f.seek(at)
                        f.write(bytes(length))
                    d = bytes(d)
            elif k[1] == 216:
                d = d[:8] + struct.pack('<Q', size) + d[16:]
            out.append((k, d))
        uuid = next(d for k, d in items if k[1] == CHUNK_ITEM)[64:80]
        logical, spare = -(-top // gib) * gib, 4
        full = (size - spare * gib) // gib
        for i in range(full):
            place = size - gib + end if i == full - 1 else (1 + i) * gib
            out.append(((256, CHUNK_ITEM, logical + i * gib), struct.pack('<4Q3I2H2Q', gib, 2, 65536, 1, 65536, 65536, 4096, 1, 1, 1, place) + uuid))
        head = bytearray(im.node(im.chunk_root)[:HEAD])
        start, = struct.unpack_from('<Q', head, 0x30)
        chunk = next(s for s, (n, _k, _p) in im.chunks.items() if s <= start < s + n)
        at, leaves, i = chunk + im.chunks[chunk][0], [], 0

        def write(at, level, n, body):
            b = bytearray(head) + body.ljust(im.node_size - HEAD, b'\0')
            struct.pack_into('<Q', b, 0x30, at)
            struct.pack_into('<Q', b, 0x50, old)
            struct.pack_into('<IB', b, 0x60, n, level)
            b[:32] = struct.pack('<I', crc32c(b[32:])).ljust(32, b'\0')
            for p in im.places(at):
                f.seek(p)
                f.write(b)
        while i < len(out):
            room, table, data, first = im.node_size - HEAD, b'', b'', i
            while i < len(out) and len(table) + len(data) + ITEM + len(out[i][1]) <= room:
                k, d = out[i]
                data = d + data
                table += struct.pack('<QBQII', *k, room - len(data), len(d))
                i += 1
            at -= im.node_size
            write(at, 0, i - first, table + bytes(room - len(table) - len(data)) + data)
            leaves.append((out[first][0], at))
        at -= im.node_size
        write(at, 1, len(leaves), b''.join(struct.pack('<QBQQQ', *k, a, old) for k, a in leaves))
    change_super(path, [(0x58, struct.pack('<Q', at)), (0x70, struct.pack('<Q', size)), (0xA4, struct.pack('<Q', old)), (0xC7, b'\1'),
                        (0xC9 + 8, struct.pack('<Q', size))])
    return [a for _k, a in leaves]
