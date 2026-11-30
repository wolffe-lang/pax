#!/usr/bin/env python3
"""Fragment an ext3 volume's journal by hand until it is in exactly K pieces (the runs unit's JP-runs-ceiling).

    fragment.py IMAGE K        move journal blocks; print `fragment: pieces P (runs R, extents E), moved M`
    fragment.py IMAGE --count  print the pieces as they stand

A piece is what kernel/journal keeps for the journal: a run (journal blocks whose volume blocks are consecutive, in
logical order) or an extent of the journal's footprint (every volume block inode 8 holds, log and tree, sorted and
merged). The pieces are runs plus extents.

The volume is read and written from its documented layout only (the superblock, 32-byte group descriptors, block
bitmaps, inode 8's i_block and its indirect blocks; blockmap.rst, ext3 without gdt_csum). A move copies one journal
block to a free block, points inode 8's map at it, and frees the old one. Each block bitmap and each group's free
count change together, so `e2fsck -fn` must find the volume clean after. The journal superblock (journal block 0)
never moves.

Each move's added pieces are counted exactly before it is made, from the map as it stands (the runs its old and new
places break or join, the extent its hole splits, the extent its destination makes or extends): interior blocks two
apart, their destinations consecutive (+3 each after the first), then, for the last few, any block and destination
adding exactly what is left. The pieces are counted again from the volume at the end.

Exit 0 when the count is exactly K, 1 when K cannot be reached (too few blocks or free space), 2 on a format error.
"""
import struct
import sys

SB_FREE = 0x0C


def die(msg, code=2):
    print(f"fragment: {msg}", file=sys.stderr)
    sys.exit(code)


class Vol:
    def __init__(self, path):
        self.f = open(path, "r+b")
        sb = self.read(1024, 1024)
        if struct.unpack_from("<H", sb, 0x38)[0] != 0xEF53:
            die("no ext2 superblock")
        self.bs = 1024 << struct.unpack_from("<I", sb, 0x18)[0]
        self.first = struct.unpack_from("<I", sb, 0x14)[0]
        self.blocks = struct.unpack_from("<I", sb, 0x04)[0]
        self.bpg = struct.unpack_from("<I", sb, 0x20)[0]
        self.ipg = struct.unpack_from("<I", sb, 0x28)[0]
        rev = struct.unpack_from("<I", sb, 0x4C)[0]
        self.isize = struct.unpack_from("<H", sb, 0x58)[0] if rev >= 1 else 128
        incompat = struct.unpack_from("<I", sb, 0x60)[0]
        ro = struct.unpack_from("<I", sb, 0x64)[0]
        if incompat & 0x80 or ro & 0x10:
            die("64-bit descriptors or group checksums: not this tool's layout")
        self.jino = struct.unpack_from("<I", sb, 0xE0)[0]
        if not struct.unpack_from("<I", sb, 0x5C)[0] & 0x4 or self.jino == 0:
            die("no journal")
        self.groups = (self.blocks - self.first + self.bpg - 1) // self.bpg
        self.gdt = self.first + 1
        self.per = self.bs // 4

    def read(self, pos, n):
        self.f.seek(pos)
        return self.f.read(n)

    def write(self, pos, b):
        self.f.seek(pos)
        self.f.write(b)

    def block(self, b):
        return self.read(b * self.bs, self.bs)

    def gd_at(self, g):
        return self.gdt * self.bs + g * 32

    def inode_at(self, ino):
        g, k = (ino - 1) // self.ipg, (ino - 1) % self.ipg
        itable = struct.unpack_from("<I", self.read(self.gd_at(g), 32), 8)[0]
        return itable * self.bs + k * self.isize

    def journal(self):
        """Inode 8's map: (data blocks in logical order, the byte position of each one's pointer, the tree blocks)."""
        at = self.inode_at(self.jino)
        raw = self.read(at, self.isize)
        if struct.unpack_from("<I", raw, 0x20)[0] & 0x80000:
            die("an extent-mapped journal: not this tool's layout")
        size = struct.unpack_from("<I", raw, 4)[0] | (struct.unpack_from("<I", raw, 0x6C)[0] << 32)
        n = size // self.bs
        data, slots, tree = [], [], []

        def walk(b, lvl):
            tree.append(b)
            ent = struct.unpack("<%dI" % self.per, self.block(b))
            for i, e in enumerate(ent):
                if len(data) >= n:
                    return
                if lvl == 1:
                    if e:
                        data.append(e)
                        slots.append(b * self.bs + i * 4)
                elif e:
                    walk(e, lvl - 1)
        for k in range(12):
            if len(data) < n:
                p = struct.unpack_from("<I", raw, 0x28 + 4 * k)[0]
                data.append(p)
                slots.append(at + 0x28 + 4 * k)
        for k, lvl in ((12, 1), (13, 2), (14, 3)):
            p = struct.unpack_from("<I", raw, 0x28 + 4 * k)[0]
            if len(data) < n and p:
                walk(p, lvl)
        if len(data) != n or 0 in data:
            die(f"inode 8 maps {len(data)} of {n} blocks")
        return data, slots, tree

    def bitmap(self, g):
        return struct.unpack_from("<I", self.read(self.gd_at(g), 32), 0)[0]

    def used(self, b):
        g, i = divmod(b - self.first, self.bpg)
        return bool(self.read(self.bitmap(g) * self.bs + i // 8, 1)[0] >> (i % 8) & 1)

    def mark(self, b, on):
        g, i = divmod(b - self.first, self.bpg)
        at = self.bitmap(g) * self.bs + i // 8
        byte = self.read(at, 1)[0]
        bit = 1 << (i % 8)
        if bool(byte & bit) == on:
            die(f"block {b} is already {'used' if on else 'free'}")
        self.write(at, bytes([byte | bit if on else byte & ~bit]))
        gd = bytearray(self.read(self.gd_at(g), 32))
        struct.pack_into("<H", gd, 12, struct.unpack_from("<H", gd, 12)[0] + (-1 if on else 1))
        self.write(self.gd_at(g), bytes(gd))
        sb = bytearray(self.read(1024, 1024))
        struct.pack_into("<I", sb, SB_FREE, struct.unpack_from("<I", sb, SB_FREE)[0] + (-1 if on else 1))
        self.write(1024, bytes(sb))


def pieces(data, tree):
    runs = 0
    for j, b in enumerate(data):
        if j == 0 or b != data[j - 1] + 1:
            runs += 1
    ext, prev = 0, None
    for b in sorted(set(data) | set(tree)):
        if prev is None or b != prev + 1:
            ext += 1
        prev = b
    return runs + ext, runs, ext


def free_run(v, need, avoid):
    """`need` consecutive free blocks, from the volume's end down, none next to a block in `avoid`."""
    b = v.blocks - 1
    run = []
    while b > v.first and len(run) < need:
        if not v.used(b) and b not in avoid and b + 1 not in avoid and b - 1 not in avoid:
            run.append(b)
        else:
            run = []
        b -= 1
    if len(run) < need:
        return None
    return sorted(run)


def delta(data, fp, j, d):
    """The pieces moving journal block j to volume block d adds, counted exactly from the map as it stands."""
    p = data[j]
    runs = 0
    if j > 0:
        runs += (data[j - 1] + 1 == p) - (data[j - 1] + 1 == d)
    if j + 1 < len(data):
        runs += (p + 1 == data[j + 1]) - (d + 1 == data[j + 1])
    def held(x):  # in the footprint once p has left it
        return x != p and x in fp
    ext = {2: 1, 1: 0, 0: -1}[held(p - 1) + held(p + 1)]
    ext += {0: 1, 1: 0, 2: -1}[held(d - 1) + held(d + 1)]
    return runs + ext


def fragment(path, k):
    v = Vol(path)
    data, slots, tree = v.journal()
    p0, _r, _e = pieces(data, tree)
    if k < p0:
        print(f"fragment: the journal is in {p0} pieces already, more than {k}")
        return 1
    fp = set(data) | set(tree)
    # The destinations: one free region past everything, used in order, so most moves land next to the last one.
    need = (k - p0) // 3 + 8
    region = free_run(v, need, fp)
    if region is None:
        print(f"fragment: no {need} consecutive free blocks")
        return 1
    spare = free_run(v, 32, fp | set(region))
    moved = set()
    cur, n = p0, 0
    # interior blocks first, two apart; then every other block, for the last few pieces
    order = [j for j in range(2, len(data) - 1, 2)] + [j for j in range(1, len(data))]
    ri, si, k_i = 0, 0, 0
    while cur < k:
        r = k - cur
        best = None
        if r >= 3:
            while k_i < len(order) and (order[k_i] in moved or order[k_i] - 1 in moved or order[k_i] + 1 in moved):
                k_i += 1
            if k_i < len(order) and ri < len(region):
                j, d = order[k_i], region[ri]
                dl = delta(data, fp, j, d)
                if 1 <= dl <= r and r - dl != 1:   # never leave one piece: no move adds exactly one
                    best = (j, d, dl, "region")
                    k_i += 1
        if best is None:
            # the last pieces: any unmoved block and destination (the region's next, or a spare) adding exactly r or
            # the most below it
            cands = [(region[ri], "region")] if ri < len(region) else []
            cands += [(x, "spare") for x in (spare or [])[si:si + 1]]
            for j in range(1, len(data)):
                if j in moved:
                    continue
                for d, kind in cands:
                    dl = delta(data, fp, j, d)
                    if (dl == r or 1 <= dl <= r - 2) and (best is None or dl > best[2]):
                        best = (j, d, dl, kind)
                        if dl == r:
                            break
                if best and best[2] == r:
                    break
        if best is None:
            print(f"fragment: no move adds {r} or fewer pieces")
            return 1
        j, d, dl, kind = best
        old = data[j]
        v.write(d * v.bs, v.block(old))
        v.mark(d, True)
        v.write(slots[j], struct.pack("<I", d))
        v.mark(old, False)
        data[j] = d
        fp.discard(old)
        fp.add(d)
        moved.add(j)
        if kind == "region":
            ri += 1
        else:
            si += 2
        cur += dl
        n += 1
    v.f.flush()
    p, r, e = pieces(*v.journal()[0:3:2])
    print(f"fragment: pieces {p} (runs {r}, extents {e}), moved {n}")
    return 0 if p == k else 1


def main(argv):
    if len(argv) != 3:
        die("usage: fragment.py IMAGE K | IMAGE --count")
    if argv[2] == "--count":
        v = Vol(argv[1])
        data, _s, tree = v.journal()
        p, r, e = pieces(data, tree)
        print(f"fragment: pieces {p} (runs {r}, extents {e})")
        return 0
    return fragment(argv[1], int(argv[2]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
