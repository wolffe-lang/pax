#!/usr/bin/env python3
"""pax#901's J901 rows: a device failure belongs to the volumes whose sectors it touched, not to every journal
on the disk.

  j901.py --kernel ELF --out DIR [--firmware bios|uefi] [--rows ROW,...]
  j901.py --selftest

ELF is kmain_console built on a copy of kernel/ with tests/mpx6-journal.d/j901-witness.py applied
(tests/mpx6-journal's build): the shipped code, and test-only lines that report each failed command where the
block layer finishes it (`J901W fail site=R|F|Q ...`, the books of every device on that disk after it), and
four command-line words, each off unless a row names it (j901.nop1, j901.synchand, j901.wb, j901.nochain:
the witness script says what each selects). The guest's init is tests/mpx6-journal.d/j901.c: it mounts the
row's volumes, makes one action meet one device fault QEMU's blkdebug injects on the first disk, then checks
each volume the row names. Images are made by the pinned mke2fs (tools/e2fs, or PAX_E2FS_NATIVE=1) and the
GPT by tools/mkgpt; every image is a fresh copy for its row.

The disk most rows use (`pair`): a GPT disk, vda1 at LBA 2048 and vda2 right after it, 40 MiB each, ext3 with
4 KiB blocks, a 4 MiB journal and the files old (4096 'A'), two (8192 'A'), pressure (16 MiB) and dir/f, and on
vda2 also pressure2 (8 MiB); mounted at /a and /b. `pairc` adds vdb at /c (ext3, or ext2 for the control).

A volume is held to one of two ends:
  kept      a new file made O_EXCL, a full block written, fsync 0, two syncs of the volume 0, its journal
            proved live (/proc/fs/jbd2) before and after, the unmount 0, no abort line for it; then on the image
            (its own region, extracted): e2fsck -fn 0 without repair, the log empty (s_start 0), needs_recovery
            clear, the new file's block and any unsynced `pending` file's byte for byte.
  aborted   exactly one abort line for it; the create refused; both syncs -1 errno 5; its journal gone from
            /proc/fs/jbd2; the unmount -1 errno 5 and the device still claimed (an O_EXCL open -1 errno 16);
            after the cut a second boot mounts it (the journal replayed), reads `old` back whole and unmounts 0,
            and e2fsck -fn of its region is 0.
Each row also holds the fault to what it names: the failed commands in QEMU's virtio trace (kind, sectors,
count), the same number of witness lines at the named site, and the disk's error count equal to them.

  J901-control          no fault: vda1, vda2 (ext3) and vdb (plain ext2) read and written; all kept.
  J901-demand-read      vda1's `old` fails every read; read(2) at 123 answers -1/5, position 123; both kept.
  J901-demand-pread     the same with pread(2): position 0.
  J901-prefix           `two`'s second block fails every read; read of 8192 at 123: 3973 right bytes, at 4096.
  J901-prefetch         `old` fails once, met by the call's queued read (Q, the cache's data): every byte right.
  J901-direct           j901.nop1: `old` fails once under the lock (R): that read -1/5, or (the page cache's fill
                        met it and the read's own copy read again) right; read again right; both kept.
  J901-two-data(-rev)   demand-read with unsynced work on the other volume: both kept, that work on disk.
  J901-two-log(-rev)    after a commit, the second commit's descriptor write fails: that volume aborted, the
                        other (with unsynced work) kept.
  J901-two-meta(-rev)   O_TRUNC's first bitmap read after the mounts fails: -1/5, no descriptor, nothing more
                        written to that volume; it alone aborted.
  J901-meta-lookup      a directory block fails every read: the lookup fails; that volume aborted.
  J901-partial          a 10-byte pwrite into `old`, whose block fails every read: -1/5; that volume aborted.
  J901-tail             ext4 (extents): truncate to 5000, the tail block fails every read: -1/5; aborted.
  J901-jread-sb         vda1's journal superblock fails every read: its mount refused, nothing written to it.
  J901-raw-inside(-r)   a raw write through /dev/vda into vda1's last block fails once (Q; -r: j901.nop1, R):
                        vda1 aborted, vda2 kept.
  J901-raw-outside(-r)  the same into the GPT's gap: both kept.
  J901-raw-cross        one 8-sector write across vda1's end and vda2's start fails once: both aborted.
  J901-raw-read(-r)     a raw read inside vda1 fails once: both kept.
  J901-raw-reverse      /dev/vda mounted whole (an MBR names vda1 inside it); a raw write through vda1 fails
                        once: the mounted volume aborted.
  J901-flush-pair-q     vda1's commit's first FLUSH fails (the chain's, Q): vda1 and vda2 aborted, vdb kept.
  J901-flush-pair-f     j901.nochain: the same FLUSH made under the lock (F): the same ends.
  J901-evict-wq         j901.wb: vda1's unsynced file block written by the cache's queue (Q, not a chain's)
                        under vda2's read pressure fails once (the queue's write goes out as the reads stop),
                        then a second pass over vda2's pressure2 meets the still-dirty block and the queue writes
                        it again, with success and before any step of vda1's: vda1 aborted all the same, vda2 kept.
  J901-evict-sync       j901.wb, j901.nop1, j901.synchand: the same write made by the clock hand under the lock
                        (R): the same ends.
  J901-evict-home       vda1's committed bitmap written home by the eviction's chain run (Q, O_MWRITE) under
                        vda2's pressure fails once, then is written: vda1 aborted, vda2 kept.
  J901-cluster-read     AHCI (sda, whole disk): read(2) of a 72 MiB file at 123, more windows than the call's
  J901-cluster-pread    256 waits, so its last 8 MiB are read in clusters; the cluster holding page 18000 (one
                        multi-page command, R) fails once: every byte right, the volume kept; a second boot
                        reads the file back; e2fsck -fn 0.

Before pax#901 every row that keeps a volume beside a failure fails (a device error counted against every
journal on the disk); the control, meta-lookup, partial, tail, jread-sb, raw-cross, raw-reverse and both
flush-pair rows pass before and after.

Prints `PASS <row> ...` or `FAIL <row> ...` at column 0 for every row asked, then `j901: <n> rows, <k> failed`.
Exit 0 when every row passed, 1 otherwise, 2 on a usage or tool error.
"""
import argparse
import os
from pathlib import Path
import re
import signal
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
BS = 4096
EIO, EBUSY = 5, 16
P1START = 2048                    # vda1's first sector
PART = 40 * 1024 * 1024 // 512    # each partition's sectors (40 MiB)
P2START = P1START + PART          # vda2's, right after vda1's last
DISK_SECTORS = P2START + PART + 2048
GAP_SECTOR = 1024                 # inside the GPT's gap (LBA 34 to 2047), in no partition
WHOLE_SECTORS = PART              # the whole-disk volumes (raw-reverse, the extent volume's own size below)
BIG = 72 * 1024 * 1024            # the cluster rows' file: more 256 KiB windows than a call's 256 waits
BIG_PAGE = 18000                  # its page the clustered read meets (in the last 8 MiB, which no window warmed)
AHCI_SECTORS = 96 * 1024 * 1024 // 512
MBR_FIRST = 2048                  # raw-reverse's MBR partition, inside the mounted whole-disk volume
O_DATA, O_MWRITE, O_JNL, O_RAW = 7, 2, 3, 5   # kernel/block's origins, as the witness prints them
EXT4_PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,"
                "^ext_attr,^resize_inode,^dir_index,^orphan_file")  # fail-closed.py's XF profile
UUIDS = {"a": "0901a0a0-0901-4901-8901-0000000000a1", "b": "0901b0b0-0901-4901-8901-0000000000b2",
         "c": "0901c0c0-0901-4901-8901-0000000000c3", "w": "0901d0d0-0901-4901-8901-0000000000d4",
         "x": "0901e0e0-0901-4901-8901-0000000000e5", "s": "0901f0f0-0901-4901-8901-0000000000f6"}


def pattern(t, n, start=0):
    """j901.c's bytes for tag `t` (an int; 0: mke2fs's seed 'A'): byte i is (i * 13 + t * 7 + 3) & 255."""
    if t == 0:
        return b"A" * n
    cycle = bytes(((i * 13 + t * 7 + 3) & 255) for i in range(256))
    rep = cycle * ((start % 256 + n) // 256 + 2)
    return rep[start % 256:start % 256 + n]


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def at(path, off, count):
    with open(path, "rb") as f:
        f.seek(off)
        b = f.read(count)
    if len(b) != count:
        raise RuntimeError("short image read")
    return b


class Fs:
    """A 4 KiB ext2/3/4 volume at byte `off` of image `path`, read as its own bytes say (one block group is
    enough for these fixtures' files; the journal's map may be indirect)."""

    def __init__(self, path, off=0):
        self.path, self.off = path, off
        sb = at(path, off + 1024, 1024)
        if 1024 << struct.unpack_from("<I", sb, 24)[0] != BS:
            raise RuntimeError("fixture block size")
        self.per_group = struct.unpack_from("<I", sb, 40)[0]
        self.isize = struct.unpack_from("<H", sb, 88)[0]
        self.incompat = struct.unpack_from("<I", sb, 96)[0]
        self.bb = struct.unpack_from("<I", at(path, off + BS, 32), 0)[0]

    def block(self, b):
        return at(self.path, self.off + b * BS, BS)

    def inode(self, number):
        group, index = divmod(number - 1, self.per_group)
        table = struct.unpack_from("<I", at(self.path, self.off + BS + group * 32, 32), 8)[0]
        return at(self.path, self.off + table * BS + index * self.isize, self.isize)

    def lookup(self, name, directory=2):
        """The inode number of `name` (bytes) in directory inode `directory`'s blocks."""
        for b in self.blocks(directory):
            data = self.block(b)
            o = 0
            while o < BS:
                number, length, size = struct.unpack_from("<IHB", data, o)
                if length == 0:
                    break
                if number and data[o + 8:o + 8 + size] == name:
                    return number
                o += length
        raise RuntimeError("fixture file not found: " + name.decode())

    def blocks(self, number):
        """Every data block of inode `number`, in file order (indirect maps, or one level of extents)."""
        ino = self.inode(number)
        flags = struct.unpack_from("<I", ino, 32)[0]
        size = struct.unpack_from("<I", ino, 4)[0] | struct.unpack_from("<I", ino, 108)[0] << 32
        count = (size + BS - 1) // BS
        if flags & 0x80000:
            magic, entries, _, depth = struct.unpack_from("<HHHH", ino, 40)
            if magic != 0xF30A or depth != 0:
                raise RuntimeError("an extent tree deeper than the inode's root")
            out = {}
            for k in range(entries):
                lblk, length, hi, lo = struct.unpack_from("<IHHI", ino, 40 + 12 + 12 * k)
                for j in range(length & 0x7FFF):
                    out[lblk + j] = (hi << 32 | lo) + j
            return [out[i] for i in range(count) if i in out]
        ptrs = struct.unpack_from("<15I", ino, 40)
        per = BS // 4
        out = []
        for j in range(count):
            if j < 12:
                b = ptrs[j]
            elif j < 12 + per:
                b = struct.unpack_from("<I", self.block(ptrs[12]), (j - 12) * 4)[0]
            else:
                k = j - 12 - per
                mid = struct.unpack_from("<I", self.block(ptrs[13]), (k // per) * 4)[0]
                b = struct.unpack_from("<I", self.block(mid), (k % per) * 4)[0]
            out.append(b)
        return out

    def file(self, name):
        return self.blocks(self.lookup(name))

    def journal(self):
        return self.blocks(8)

    def log_start(self):
        return struct.unpack(">I", self.block(self.journal()[0])[28:32])[0]

    def descriptors(self):
        """(sequence, journal block index) of every descriptor block in the log, by sequence."""
        out = []
        for j, b in enumerate(self.journal()[1:], 1):
            magic, kind, seq = struct.unpack(">III", self.block(b)[:12])
            if magic == 0xC03B3998 and kind == 1:
                out.append((seq, j))
        return sorted(out)


def extract(path, off, sectors, out):
    """Region [off, off + sectors) of image `path` (sector numbers) copied to its own file `out`, sparse: a
    MiB of zeros is skipped, not written (the rows' disks are mostly empty; the kit's disk is not large)."""
    with open(path, "rb") as src, open(out, "wb") as dst:
        src.seek(off * 512)
        left = sectors * 512
        while left:
            b = src.read(min(left, 1 << 20))
            if not b:
                raise RuntimeError("short region")
            if b.count(0) == len(b):
                dst.seek(len(b), 1)
            else:
                dst.write(b)
            left -= len(b)
        dst.truncate(sectors * 512)
    return out


def copy(src, dst):
    """A sparse copy of a whole image."""
    return extract(src, 0, Path(src).stat().st_size // 512, dst)


# --- what the guest says ------------------------------------------------------------------------------------

def value(text, name):
    m = re.search(r"^JF " + re.escape(name) + r" rc=(-?\d+) errno=(\d+)\s*$", text, re.M)
    return tuple(map(int, m.groups())) if m else None


def fact(text, name):
    m = re.search(r"^JF " + re.escape(name) + r"=(-?\d+)\s*$", text, re.M)
    return int(m[1]) if m else None


def proofs(text, tag):
    """The x2 proof lines for `tag` (JP <tag> x2 ...): {tag: 'journalled' | 'refused ...'}."""
    out = {}
    for m in re.finditer(r"^JP (\S+) x2 (journalled|refused)(.*)$", text, re.M):
        out[m[1]] = m[2]
    return out.get(tag)


def aborts(text, dev):
    return len(re.findall(r"journal: " + re.escape(dev) + r": aborted after an I/O or resource failure", text))


def witness(text):
    """The witness's failed commands: [{site, op, dev, sector, n, origin, chain, data}] in order, and the last
    books line of each device: {dev: {errors, plan, faults, claim}}."""
    fails, books = [], {}
    for line in text.splitlines():
        m = re.search(r"J901W fail site=(R|F|Q) op=(\w+) dev=(\S+) sector=(\d+) n=(\d+) origin=(\d+) chain=(\d) "
                      r"data=(\d)", line)
        if m:
            fails.append({"site": m[1], "op": m[2], "dev": m[3], "sector": int(m[4]), "n": int(m[5]),
                          "origin": int(m[6]), "chain": int(m[7]), "data": int(m[8])})
            continue
        m = re.search(r"J901W books dev=(\S+) errors=(\d+) plan=(\d+) faults=(\d+) claim=(\d+)", line)
        if m:
            books[m[1]] = {"errors": int(m[2]), "plan": int(m[3]), "faults": int(m[4]), "claim": int(m[5])}
    return fails, books


def requests(path):
    """QEMU's virtio-blk trace by device, the first device it names being vda (PAX reads each disk's table in
    order at start): {index: [(kind, sector, count, status)]} in completion order. A completion with no read or
    write handled for it is a FLUSH (tools/jorder's rule)."""
    order, pend, out = [], {}, {}
    rw = re.compile(r"virtio_blk_handle_(write|read) vdev (\S+) req (\S+) sector (\d+) nsectors (\d+)")
    done = re.compile(r"virtio_blk_req_complete vdev (\S+) req (\S+) status (\d+)")
    for line in Path(path).read_text(errors="replace").splitlines():
        m = rw.search(line)
        if m:
            if m[2] not in order:
                order.append(m[2])
            pend[(m[2], m[3])] = (m[1], int(m[4]), int(m[5]))
            continue
        m = done.search(line)
        if m:
            if m[1] not in order:
                order.append(m[1])
            kind, sector, count = pend.pop((m[1], m[2]), ("flush", 0, 0))
            out.setdefault(order.index(m[1]), []).append((kind, sector, count, int(m[3])))
    # A request still with the device when the power was cut has no completion: it neither failed nor wrote.
    return out


def covers(event, sector):
    return event[1] <= sector < event[1] + max(event[2], 1)


def touches(event, first, sectors):
    """Whether request `event` touches sectors [first, first + sectors)."""
    return event[2] > 0 and event[1] < first + sectors and first < event[1] + event[2]


# --- blkdebug -----------------------------------------------------------------------------------------------

def rule(kind, sector, once):
    return (f'[inject-error]\nevent = "{kind}_aio"\niotype = "{kind}"\nerrno = "5"\nsector = "{sector}"\n'
            f'once = "{"on" if once else "off"}"\nimmediately = "off"\n')


def ordinal_rule(kind, target, sector):
    """Fail the `target`-th guest `kind` request (counting every one), which must touch `sector`."""
    stages = [f'[set-state]\nevent = "{kind}_aio"\nstate = "{s}"\nnew_state = "{s + 1}"\n' for s in range(1, target)]
    stages.append(f'[inject-error]\nevent = "{kind}_aio"\niotype = "{kind}"\nstate = "{target}"\n'
                  f'sector = "{sector}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
    return "\n".join(stages)


def flush_after_writes_rule(writes):
    """Fail the first backing FLUSH after the guest's `writes`-th write: QEMU makes that FLUSH (the disk has a
    write since the last one), and blkdebug's state only moves on writes."""
    stages = [f'[set-state]\nevent = "write_aio"\nstate = "{s}"\nnew_state = "{s + 1}"\n' for s in range(1, writes + 1)]
    stages.append(f'[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nstate = "{writes + 1}"\n'
                  f'errno = "5"\nonce = "on"\nimmediately = "off"\n')
    return "\n".join(stages)


def first_read_after(events, write_sector, read_sector):
    """The 1-based ordinal among reads of the first read touching `read_sector` after the first write at
    `write_sector` (a mount's mounted-state write), or None."""
    seen, reads = False, 0
    for e in events:
        if e[0] == "read":
            reads += 1
            if seen and covers(e, read_sector):
                return reads
        elif e[0] == "write" and e[1] == write_sector:
            seen = True
    return None


def writes_before_flush_after(events, first, sectors):
    """The number of writes before the first FLUSH that follows the first write touching [first, first +
    sectors), or None."""
    writes, seen = 0, False
    for e in events:
        if e[0] == "write":
            writes += 1
            if touches(e, first, sectors):
                seen = True
        elif e[0] == "flush" and seen:
            return writes
    return None


# --- the rows -------------------------------------------------------------------------------------------------

class Row:
    def __init__(self, name, layout="pair", case="", words="", fault=None, check="ab", ends=None, red=False,
                 probe=None, site=None, ahci=False, ctype="ext3"):
        self.name, self.layout, self.case, self.words, self.fault = name, layout, case, words, fault
        self.check, self.ends, self.red, self.probe, self.site = check, ends or {}, red, probe or {}, site
        self.ahci, self.ctype = ahci, ctype


def eq(v):
    return lambda x: x == v


def rc_is(v):
    return lambda x: x is not None and x[0] == v


INSIDE_A = P1START + PART - 8      # vda1's last block
ROWS = [
    Row("J901-control", layout="pairc", ctype="ext2", case="act=none", check="abc",
        ends={"a": "kept", "b": "kept", "c": "kept"},
        probe={"#a-readback-old-good": eq(1), "#b-readback-old-good": eq(1), "#c-readback-old-good": eq(1)}),
    Row("J901-demand-read", case="act=read file=old off=123 len=4096 mode=read", fault=("read", "a:old:0", False),
        ends={"a": "kept", "b": "kept"}, red=True,
        probe={"file-read": eq((-1, EIO)), "file-pos": eq((123, 0))}),
    Row("J901-demand-pread", case="act=read file=old off=123 len=4096 mode=pread", fault=("read", "a:old:0", False),
        ends={"a": "kept", "b": "kept"}, red=True,
        probe={"file-read": eq((-1, EIO)), "file-pos": eq((0, 0))}),
    Row("J901-prefix", case="act=read file=two off=123 len=8192 mode=read", fault=("read", "a:two:1", False),
        ends={"a": "kept", "b": "kept"}, red=True,
        probe={"file-read": eq((3973, 0)), "file-pos": eq((4096, 0)), "#file-bytes": eq(1)}),
    Row("J901-prefetch", case="act=read file=old off=123 len=4096 mode=read", fault=("read", "a:old:0", True),
        ends={"a": "kept", "b": "kept"}, red=True, site=("Q", "in", "vda1", {"chain": 0, "data": 1}),
        probe={"file-read": eq((3973, 0)), "file-pos": eq((4096, 0)), "#file-bytes": eq(1)}),
    Row("J901-direct", case="act=read file=old off=123 len=4096 mode=read retry=1", words="j901.nop1",
        fault=("read", "a:old:0", True), ends={"a": "kept", "b": "kept"}, red=True,
        site=("R", "in", "vda1", {"origin": O_DATA}),
        probe={"file-read": lambda v: v in ((-1, EIO), (3973, 0)), "file-read2": eq((3973, 0)),
               "#file-bytes2": eq(1), "file-pos2": eq((4096, 0))}),
    Row("J901-two-data", case="act=read file=old off=123 len=4096 mode=read pending=b", fault=("read", "a:old:0", False),
        ends={"a": "kept", "b": "kept"}, red=True, probe={"file-read": eq((-1, EIO))}),
    Row("J901-two-data-rev", case="act=read on=b file=old off=123 len=4096 mode=read pending=a check=ba",
        fault=("read", "b:old:0", False), check="ba", ends={"a": "kept", "b": "kept"}, red=True,
        probe={"file-read": eq((-1, EIO))}),
    Row("J901-two-log", case="act=twolog pending=b", fault=("write", "a:descriptor:2", True),
        ends={"a": "aborted", "b": "kept"}, red=True,
        probe={"log1-fsync": eq((0, 0)), "log2-fsync": eq((-1, EIO))}),
    Row("J901-two-log-rev", case="act=twolog on=b pending=a", fault=("write", "b:descriptor:2", True), check="ba",
        ends={"a": "kept", "b": "aborted"}, red=True,
        probe={"log1-fsync": eq((0, 0)), "log2-fsync": eq((-1, EIO))}),
    Row("J901-two-meta", case="act=otrunc pending=b", fault=("read", "a:bitmap:first", True),
        ends={"a": "aborted", "b": "kept"}, red=True, probe={"otrunc-open": eq((-1, EIO))}),
    Row("J901-two-meta-rev", case="act=otrunc on=b pending=a", fault=("read", "b:bitmap:first", True), check="ba",
        ends={"a": "kept", "b": "aborted"}, red=True, probe={"otrunc-open": eq((-1, EIO))}),
    Row("J901-meta-lookup", case="act=lookup", fault=("read", "a:dir:0", False), ends={"a": "aborted", "b": "seen"},
        probe={"lookup-stat": rc_is(-1), "lookup-open": rc_is(-1)}),
    Row("J901-partial", case="act=partial", fault=("read", "a:old:0", False), ends={"a": "aborted", "b": "seen"},
        site=("R", "in", "vda1", {"origin": O_DATA}), probe={"partial-write": eq((-1, EIO))}),
    Row("J901-tail", layout="ext4", case="act=tail", fault=("read", "a:tail:1", False), check="a",
        ends={"a": "aborted"}, probe={"tail-truncate": eq((-1, EIO))}),
    Row("J901-jread-sb", case="act=mount order=ba", fault=("read", "a:journal:0", False), check="ab",
        ends={"a": "refused", "b": "seen"}, probe={"a-mount": rc_is(-1)}),
    Row("J901-raw-inside", case=f"act=rawwrite rawdev=/dev/vda rawoff={INSIDE_A * 512}",
        fault=("write", f"sector:{INSIDE_A}", True), ends={"a": "aborted", "b": "kept"}, red=True,
        site=("Q", "out", "vda", {"chain": 1, "origin": O_RAW}), probe={"raw-write": eq((4096, 0))}),
    Row("J901-raw-inside-r", case=f"act=rawwrite rawdev=/dev/vda rawoff={INSIDE_A * 512}", words="j901.nop1",
        fault=("write", f"sector:{INSIDE_A}", True), ends={"a": "aborted", "b": "kept"}, red=True,
        site=("R", "out", "vda", {"origin": O_RAW}), probe={"raw-write": eq((-1, EIO))}),
    Row("J901-raw-outside", case=f"act=rawwrite rawdev=/dev/vda rawoff={GAP_SECTOR * 512}",
        fault=("write", f"sector:{GAP_SECTOR}", True), ends={"a": "kept", "b": "kept"}, red=True,
        site=("Q", "out", "vda", {"chain": 1, "origin": O_RAW}), probe={"raw-write": eq((4096, 0))}),
    Row("J901-raw-outside-r", case=f"act=rawwrite rawdev=/dev/vda rawoff={GAP_SECTOR * 512}", words="j901.nop1",
        fault=("write", f"sector:{GAP_SECTOR}", True), ends={"a": "kept", "b": "kept"}, red=True,
        site=("R", "out", "vda", {"origin": O_RAW}), probe={"raw-write": eq((-1, EIO))}),
    Row("J901-raw-cross", case=f"act=rawwrite rawdev=/dev/vda rawoff={(P2START - 4) * 512}",
        fault=("write", f"sector:{P2START - 4}", True), ends={"a": "aborted", "b": "aborted"},
        site=("Q", "out", "vda", {"chain": 1, "origin": O_RAW, "sector": P2START - 4, "n": 8}),
        probe={"raw-write": eq((4096, 0))}),
    Row("J901-raw-read", case=f"act=rawread rawdev=/dev/vda rawoff={INSIDE_A * 512}",
        fault=("read", f"sector:{INSIDE_A}", True), ends={"a": "kept", "b": "kept"}, red=True,
        site=("Q", "in", "vda", {"chain": 1, "origin": O_RAW}), probe={"raw-read": eq((4096, 0))}),
    Row("J901-raw-read-r", case=f"act=rawread rawdev=/dev/vda rawoff={INSIDE_A * 512}", words="j901.nop1",
        fault=("read", f"sector:{INSIDE_A}", True), ends={"a": "kept", "b": "kept"}, red=True,
        site=("R", "in", "vda", {"origin": O_RAW}), probe={"raw-read": eq((-1, EIO))}),
    Row("J901-raw-reverse", layout="whole",
        case=f"act=rawwrite rawdev=/dev/vda1 rawoff={(WHOLE_SECTORS - 8 - MBR_FIRST) * 512}",
        fault=("write", f"sector:{WHOLE_SECTORS - 8}", True), check="a", ends={"a": "aborted"},
        site=("Q", "out", "vda1", {"chain": 1, "origin": O_RAW}), probe={"raw-write": eq((4096, 0))}),
    Row("J901-flush-pair-q", layout="pairc", case="act=flush pending=b", fault=("flush", "a:commit:first", True),
        check="abc", ends={"a": "aborted", "b": "aborted", "c": "kept"}, site=("Q", "flush", "vda", {"chain": 1}),
        probe={"flush-fsync": eq((-1, EIO))}),
    Row("J901-flush-pair-f", layout="pairc", case="act=flush pending=b", words="j901.nochain",
        fault=("flush", "a:commit:first", True), check="abc", ends={"a": "aborted", "b": "aborted", "c": "kept"},
        site=("F", "flush", "vda", {}), probe={"flush-fsync": eq((-1, EIO))}),
    Row("J901-evict-wq", case="act=evict-dirty from=b passes=2", words="j901.wb", fault=("write", "a:new0:0", True),
        ends={"a": "aborted", "b": "kept"}, red=True, site=("Q", "out", "vda1", {"chain": 0, "data": 1}),
        probe={"evict-write": eq((4096, 0)), "#pressure-bytes": eq(16 * 1024 * 1024),
               "#pressure2-bytes": eq(8 * 1024 * 1024)}),
    Row("J901-evict-sync", case="act=evict-dirty from=b", words="j901.wb j901.nop1 j901.synchand",
        fault=("write", "a:new0:0", True), ends={"a": "aborted", "b": "kept"}, red=True,
        site=("R", "out", "vda1", {"origin": O_DATA}),
        probe={"evict-write": eq((4096, 0)), "#pressure-bytes": eq(16 * 1024 * 1024)}),
    Row("J901-evict-home", case="act=evict-home from=b", fault=("write", "a:bitmap:0", True),
        ends={"a": "aborted", "b": "kept"}, red=True, site=("Q", "out", "vda1", {"chain": 1, "origin": O_MWRITE}),
        probe={"evict-fsync": eq((0, 0)), "#pressure-bytes": eq(16 * 1024 * 1024)}),
    Row("J901-cluster-read", layout="ahci", ahci=True, case=f"act=read file=big off=123 len={BIG - 123} mode=read",
        fault=("read", f"a:big:{BIG_PAGE}", True), check="a", ends={"a": "kept"}, red=True, site=("R", "in", "sda", {}),
        probe={"file-read": eq((BIG - 123, 0)), "#file-bytes": eq(1), "file-pos": eq((BIG, 0))}),
    Row("J901-cluster-pread", layout="ahci", ahci=True, case=f"act=read file=big off=123 len={BIG - 123} mode=pread",
        fault=("read", f"a:big:{BIG_PAGE}", True), check="a", ends={"a": "kept"}, red=True, site=("R", "in", "sda", {}),
        probe={"file-read": eq((BIG - 123, 0)), "#file-bytes": eq(1), "file-pos": eq((0, 0))}),
]
BYNAME = {r.name: r for r in ROWS}


def regions(layout):
    """{tag: (device name, first sector, sectors, type)} of a layout's volumes (sectors on the faulted disk;
    vdb's own for c)."""
    if layout in ("pair", "pairc"):
        out = {"a": ("vda1", P1START, PART, "ext3"), "b": ("vda2", P2START, PART, "ext3")}
        if layout == "pairc":
            out["c"] = ("vdb", 0, PART, "ext3")
        return out
    if layout == "whole":
        return {"a": ("vda", 0, WHOLE_SECTORS, "ext3")}
    if layout == "ext4":
        return {"a": ("vda", 0, WHOLE_SECTORS, "ext4")}
    if layout == "ahci":
        return {"a": ("sda", 0, AHCI_SECTORS, "ext3")}
    raise RuntimeError("layout " + layout)


def end_of(text, tag, dev, journalled):
    """kept, aborted, refused, unmounted or unclear (with why) for volume `tag` from the probe's lines."""
    why = []
    if value(text, tag + "-mount") is None:
        return "unclear", ["never mounted"]
    if value(text, tag + "-mount")[0] != 0:
        return ("refused" if fact(text, tag + "-unmounted") == 1 else "unclear"), ["mount refused"]
    opened, written = value(text, tag + "-open"), value(text, tag + "-write")
    fsync, s1, s2 = value(text, tag + "-fsync"), value(text, tag + "-sync1"), value(text, tag + "-sync2")
    unmount, excl = value(text, tag + "-unmount"), value(text, tag + "-excl")
    before, after = proofs(text, tag + "-mounted"), proofs(text, tag + "-checked")
    n = aborts(text, dev)
    kept = (opened is not None and opened[0] >= 0 and written == (BS, 0) and fsync == (0, 0)
            and s1 == (0, 0) and s2 == (0, 0) and unmount == (0, 0) and n == 0
            and (not journalled or (before == "journalled" and after == "journalled")))
    aborted = (n == 1 and opened is not None and opened[0] == -1 and s1 == (-1, EIO) and s2 == (-1, EIO)
               and unmount == (-1, EIO) and excl == (-1, EBUSY) and before == "journalled" and after == "refused")
    if kept:
        return "kept", []
    if aborted:
        return "aborted", []
    why.append(f"open={opened} write={written} fsync={fsync} syncs={s1},{s2} unmount={unmount} excl={excl} "
               f"abort-lines={n} proof={before}/{after}")
    return "unclear", why


class Runner:
    def __init__(self, args):
        self.a = args
        self.out = args.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.base = self.out / "base"
        self.base.mkdir()
        self.failed = 0
        self.probe = self.out / "j901"
        run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror", ROOT / "tests/mpx6-journal.d/j901.c",
             "-o", self.probe])
        self.fixtures = {}

    # fixtures, each made once ----------------------------------------------------------------------------------
    def mkfs(self, name, kind, sectors, files, uuid, ext4=False):
        img = self.base / (name + ".img")
        with img.open("wb") as f:
            f.truncate(sectors * 512)
        seed = self.base / (name + ".seed")
        seed.mkdir()
        for rel, data in files.items():
            (seed / rel).parent.mkdir(parents=True, exist_ok=True)
            (seed / rel).write_bytes(data)
        opts = ["-q", "-F", "-t", kind, "-b", str(BS), "-U", uuid, "-E", "nodiscard"]
        if kind != "ext2":
            opts += ["-J", "size=4"]
        if ext4:
            opts += ["-I", "256", "-O", EXT4_PROFILE]
        run(["mke2fs", *opts, "-d", seed, img])
        check = process(["e2fsck", "-fn", img], capture_output=True, text=True)
        if check.returncode:
            raise RuntimeError(f"fresh fixture {name} not clean:\n{check.stdout}{check.stderr}")
        return img

    def fixture(self, layout, ctype="ext3"):
        key = layout + ("-" + ctype if layout == "pairc" else "")
        if key in self.fixtures:
            return self.fixtures[key]
        seed = {"old": b"A" * BS, "two": b"A" * 2 * BS, "pressure": b"P" * (16 * 1024 * 1024), "dir/f": b"D" * BS}
        # vda2 alone also holds pressure2 (8 MiB), J901-evict-wq's second pass
        seeds = {"a": seed, "b": dict(seed, pressure2=b"Q" * (8 * 1024 * 1024))}
        env = dict(os.environ, SOURCE_DATE_EPOCH="1765000000")
        if layout in ("pair", "pairc"):
            if "pair" not in self.fixtures:
                parts = [self.mkfs("part-" + t, "ext3", PART, seeds[t], UUIDS[t]) for t in "ab"]
                img = self.base / "pair.img"
                with img.open("wb") as f:
                    f.truncate(DISK_SECTORS * 512)
                    for start, part in zip((P1START, P2START), parts):
                        f.seek(start * 512)
                        f.write(part.read_bytes())
                r = subprocess.run([str(ROOT / "tools/mkgpt"), "--label", "j901", str(img),
                                    f"1:linux:{P1START}:{P2START - 1}:a1",
                                    f"2:linux:{P2START}:{P2START + PART - 1}:a2"],
                                   capture_output=True, text=True, env=env)
                if r.returncode:
                    raise RuntimeError("mkgpt: " + r.stdout + r.stderr)
                (self.base / "pair.mkgpt.txt").write_text(r.stdout + r.stderr)
                for t, (_dev, start, sectors, _type) in regions("pair").items():
                    check = process(["e2fsck", "-fn", extract(img, start, sectors, self.base / f"pair-{t}.img")],
                                    capture_output=True, text=True)
                    if check.returncode:
                        raise RuntimeError("the pair's region " + t + " is not clean")
                self.fixtures["pair"] = [img]
            if layout == "pairc":
                c = self.mkfs("c-" + ctype, ctype, PART, {"old": b"A" * BS}, UUIDS["c"])
                self.fixtures[key] = [self.fixtures["pair"][0], c]
        elif layout == "whole":
            img = self.mkfs("whole", "ext3", WHOLE_SECTORS, seed, UUIDS["w"])
            r = subprocess.run([str(ROOT / "tools/mkgpt"), "--mbr", "0901abcd", str(img),
                                f"1:83:{MBR_FIRST}:{WHOLE_SECTORS - 1}"], capture_output=True, text=True, env=env)
            if r.returncode:
                raise RuntimeError("mkgpt --mbr: " + r.stdout + r.stderr)
            check = process(["e2fsck", "-fn", img], capture_output=True, text=True)
            if check.returncode:
                raise RuntimeError("the MBR's volume is not clean")
            self.fixtures[key] = [img]
        elif layout == "ext4":
            img = self.mkfs("ext4", "ext4", WHOLE_SECTORS, {"old": b"A" * BS, "tail": b"A" * 2 * BS}, UUIDS["x"],
                            ext4=True)
            fs = Fs(img)
            if not struct.unpack_from("<I", fs.inode(fs.lookup(b"tail")), 32)[0] & 0x80000:
                raise RuntimeError("the extent fixture's /tail has no extents")
            self.fixtures[key] = [img]
        elif layout == "ahci":
            img = self.mkfs("ahci", "ext3", AHCI_SECTORS, {"old": b"A" * BS, "big": pattern(ord("g"), BIG)},
                            UUIDS["s"])
            self.fixtures[key] = [img]
        else:
            raise RuntimeError("layout " + layout)
        return self.fixtures[key]

    def copies(self, row, work, tag=""):
        out = []
        for i, src in enumerate(self.fixture(row.layout, row.ctype)):
            dst = work / f"disk{i}{tag}.img"
            copy(src, dst)
            out.append(dst)
        return out

    # boots -----------------------------------------------------------------------------------------------------
    def boot(self, work, disks, case, words="", cfg=None, ahci=False):
        work.mkdir(parents=True, exist_ok=True)
        (work / "case").write_text(case + "\n")
        archive = work / "initramfs.cpio"
        run([ROOT / "tools/mkinitramfs", archive, "/bin/", "/etc/", "/a/", "/b/", "/c/",
             f"/bin/j901={self.probe}:755", f"/case={work / 'case'}:644"])
        conf = work / "limine.conf"
        conf.write_text("timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n"
                        "    path: boot():/boot/pax\n"
                        f"    cmdline: init=/bin/j901{(' ' + words) if words else ''}\n"
                        "    module_path: boot():/boot/initramfs.cpio\n")
        iso = work / "boot.iso"
        run([ROOT / "tools/mkimage", "--conf", conf, "--add", archive, "initramfs.cpio", self.a.kernel, iso])
        serial, pidfile = work / "serial.txt", work / "qemu.pid"
        cmd = [str(ROOT / "tools/qemu-run"), "--firmware", self.a.firmware, "--serial", str(serial),
               "--timeout", "240"]
        for d in disks:
            cmd += ["--ahci" if ahci else "--drive", str(d)]
        cmd += [str(iso), "--", "-pidfile", str(pidfile), "-m", "512M",
                "-trace", "virtio_blk_handle_write", "-trace", "virtio_blk_handle_read",
                "-trace", "virtio_blk_req_complete", "-D", str(work / "requests.log")]
        if cfg:
            cmd += ["-set", f"drive.d0.file=blkdebug:{cfg}:{disks[0]}"]
        with (work / "runner.txt").open("w") as output:
            p = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 235
            text = ""
            try:
                while p.poll() is None and time.monotonic() < deadline:
                    text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
                    if "JF DONE" in text:
                        break
                    time.sleep(0.05)
                text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
                if "JF DONE" not in text:
                    raise RuntimeError(f"guest did not reach DONE: {work}\n{text[-3000:]}")
            finally:
                if p.poll() is None and pidfile.exists():
                    qpid = int(pidfile.read_text())
                    # This pid is this invocation's QEMU: its command line names this boot's own ISO.
                    argv = Path(f"/proc/{qpid}/cmdline").read_bytes()
                    if str(iso).encode() not in argv:
                        raise RuntimeError("QEMU pid identity mismatch")
                    os.kill(qpid, signal.SIGKILL)
                p.wait(timeout=10)
        return text

    def case_of(self, row, extra=""):
        words = f"layout={row.layout} {row.case} {extra}"
        if "check=" not in words:
            words += f" check={row.check}"
        if row.layout == "pairc":
            words += f" ctype={row.ctype}"
        return " ".join(words.split())

    # the fault --------------------------------------------------------------------------------------------------
    def sector_of(self, row, spec, disk, twin):
        """The faulted sector of `spec` (TAG:what:which or sector:N) on the row's first disk, and its
        rule text."""
        kind, where, once = row.fault
        if where.startswith("sector:"):
            s = int(where.split(":")[1])
            return s, rule(kind, s, once)
        tag, what, which = where.split(":")
        _dev, start, sectors, _t = regions(row.layout)[tag]
        if what == "descriptor":
            fs = Fs(twin, start * 512)
            descs = fs.descriptors()
            if len(descs) < int(which):
                raise RuntimeError(f"the twin's log has {len(descs)} descriptors")
            s = start + fs.journal()[descs[int(which) - 1][1]] * 8
            return s, rule(kind, s, once)
        fs = Fs(disk, start * 512)
        if what == "bitmap":
            s = start + fs.bb * 8
            if which == "first":
                events = requests(twin)[0]
                n = first_read_after(events, P2START, s)
                if n is None:
                    raise RuntimeError("the twin never read the bitmap after the mounts")
                return s, ordinal_rule("read", n, s)
            return s, rule(kind, s, once)
        if what == "journal":
            s = start + fs.journal()[0] * 8
            return s, rule(kind, s, once)
        if what == "commit":
            events = requests(twin)[0]
            log = [start + b * 8 for b in Fs(disk, start * 512).journal()[1:]]
            first = min(log)
            n = writes_before_flush_after(events, first, max(log) + 8 - first)
            if n is None:
                raise RuntimeError("the twin wrote no log block before a FLUSH")
            return None, flush_after_writes_rule(n)
        if what == "new0":
            fs = Fs(twin, start * 512)
            s = start + fs.file(b"new0")[0] * 8
            return s, rule(kind, s, once)
        blocks = fs.file(what.encode())
        s = start + blocks[-1 if which == "last" else int(which)] * 8
        return s, rule(kind, s, once)

    def needs_twin(self, row):
        where = row.fault[1] if row.fault else ""
        return any(k in where for k in (":descriptor:", ":bitmap:first", ":commit", ":new0:"))

    # judging ----------------------------------------------------------------------------------------------------
    def judge_fault(self, row, text, work, sector):
        """What failed, against what the row names: (ok, why)."""
        why = []
        fails, books = witness(text)
        kind = row.fault[0]
        if not row.ahci:
            events = requests(work / "requests.log").get(0, [])
            bad = [e for e in events if e[3] != 0]
            if not bad:
                why.append("no failed request in the trace")
            for e in bad:
                if e[0] != kind or (sector is not None and not covers(e, sector)):
                    why.append(f"a failed request not the row's: {e}")
            once = row.fault[2]
            if once and len(bad) != 1:
                why.append(f"{len(bad)} failed requests, one wanted")
            if len(fails) != len(bad):
                why.append(f"{len(fails)} witness lines for {len(bad)} failed requests")
            n = len(bad)
        else:
            n = len(fails)
            if n == 0:
                why.append("no witness line")
            if row.fault[2] and n != 1:
                why.append(f"{n} witness lines, one wanted")
        disk = {"vda": "vda", "vda1": "vda", "vda2": "vda", "sda": "sda"}
        first = regions(row.layout)["a"][0]
        dname = disk.get(first, first)
        if dname not in books or books[dname]["errors"] != n:
            why.append(f"the disk's error count {books.get(dname)} for {n} failed commands")
        for f in fails:
            if kind == "flush" and f["op"] != "flush" or kind == "read" and f["op"] != "in" \
                    or kind == "write" and f["op"] != "out":
                why.append(f"a witness line of another kind: {f}")
            if sector is not None and kind != "flush" and not f["sector"] <= sector < f["sector"] + max(f["n"], 1):
                why.append(f"a witness line elsewhere: {f}")
        if row.site:
            site, op, dev, attrs = row.site
            hit = [f for f in fails if f["site"] == site and f["op"] == op and f["dev"] == dev
                   and all(f.get(k) == v for k, v in attrs.items())]
            if not hit:
                why.append(f"no failure at site {row.site}: {fails[:4]}")
            if row.name.startswith("J901-cluster") and not any(f["n"] > 8 for f in hit):
                why.append("the failed read was not a multi-page command")
        return not why, why, books

    def judge_retry(self, row, work, sector, disk):
        """An eviction row: the failed write is made again with success, and vda1's log is not written between
        the failure and that retry (the retry is the eviction's own, before any commit could notice)."""
        events = requests(work / "requests.log").get(0, [])
        idx = [i for i, e in enumerate(events) if e[3] != 0]
        if not idx:
            return False, ["no failure"]
        i = idx[0]
        retries = [k for k in range(i + 1, len(events)) if events[k][0] == "write" and covers(events[k], sector)
                   and events[k][3] == 0]
        if not retries:
            return False, ["no successful write again of the failed block"]
        log = [P1START + b * 8 for b in Fs(disk, P1START * 512).journal()[1:]]
        logged = [k for k in range(i + 1, retries[0]) if events[k][0] == "write"
                  and touches(events[k], min(log), max(log) + 8 - min(log))]
        return not logged, ([f"vda1's log written {len(logged)} times before the retry"] if logged else [])

    def image_kept(self, row, tag, disks, work, pending):
        dev, start, sectors, _type = regions(row.layout)[tag]
        img = disks[1] if tag == "c" else disks[0]
        region = extract(img, 0 if tag == "c" else start, sectors, work / f"{tag}-after.img")
        why = []
        check = process(["e2fsck", "-fn", region], capture_output=True, text=True)
        (work / f"{tag}-fsck.txt").write_text(check.stdout + check.stderr)
        if check.returncode:
            why.append(f"e2fsck -fn exit {check.returncode}")
        fs = Fs(region)
        if row.layout == "pairc" and tag == "c" and row.ctype == "ext2":
            pass
        else:
            if fs.log_start() != 0:
                why.append("its log is not empty")
            if fs.incompat & 4:
                why.append("needs_recovery set")
        want = {f"new-{tag}": pattern(ord(tag), BS)}
        if pending:
            want["pending"] = pattern(ord("p"), BS)
        for name, data in want.items():
            dump = work / f"{tag}-{name}.dump"
            r = process(["debugfs", "-R", f"dump /{name} {dump}", region], capture_output=True, text=True)
            if r.returncode or not dump.exists() or dump.read_bytes() != data:
                why.append(f"/{name} not as written")
        return why

    def image_after_recovery(self, row, tag, disks, work):
        _dev, start, sectors, _type = regions(row.layout)[tag]
        img = disks[1] if tag == "c" else disks[0]
        region = extract(img, 0 if tag == "c" else start, sectors, work / f"{tag}-recovered.img")
        check = process(["e2fsck", "-fn", region], capture_output=True, text=True)
        (work / f"{tag}-recovered-fsck.txt").write_text(check.stdout + check.stderr)
        return [] if check.returncode == 0 else [f"e2fsck -fn exit {check.returncode} after the recovery boot"]

    def row(self, name, ok, why):
        print(("PASS " if ok else "FAIL ") + name + " " + why, flush=True)
        if not ok:
            self.failed += 1

    def one(self, row):
        work = self.out / row.name
        work.mkdir()
        twin = None
        if self.needs_twin(row):
            tdisks = self.copies(row, work, "-twin")
            ttext = self.boot(work / "twin", tdisks, self.case_of(row), row.words, ahci=row.ahci)
            (work / "twin.verdict.txt").write_text(ttext[-4000:])
            if "J901W fail" in ttext:
                raise RuntimeError(row.name + ": the twin met a failure")
            twin = (work / "twin" / "requests.log") if ":bitmap:first" in row.fault[1] or ":commit" in row.fault[1] \
                else tdisks[0]
        disks = self.copies(row, work)
        sector, cfg = None, None
        if row.fault:
            sector, text_rule = self.sector_of(row, row.fault, disks[0], twin)
            cfg = work / "blkdebug.cfg"
            cfg.write_text(text_rule)
        text = self.boot(work / "boot", disks, self.case_of(row), row.words, cfg=cfg, ahci=row.ahci)
        why = []
        books = {}
        if row.fault:
            ok, w, books = self.judge_fault(row, text, work / "boot", sector)
            why += w
            if row.name.startswith("J901-evict"):
                ok, w = self.judge_retry(row, work / "boot", sector, disks[0])
                why += w
        elif "J901W fail" in text:
            why.append("a failure where none was made")
        elif not row.ahci:
            bad = [e for evs in requests(work / "boot" / "requests.log").values() for e in evs if e[3] != 0]
            if bad:
                why.append(f"failed requests {bad[:3]}")
        for key, test in row.probe.items():
            got = fact(text, key[1:]) if key.startswith("#") else value(text, key)
            if not test(got):
                why.append(f"{key.lstrip('#')}={got}")
        ends = {}
        pend = re.search(r"pending=(\w+)", row.case)
        for tag in row.check:
            dev, _start, _sectors, kind = regions(row.layout)[tag]
            journalled = not (tag == "c" and row.ctype == "ext2")
            ends[tag], w = end_of(text, tag, dev, journalled)
            want = row.ends.get(tag, "seen")
            if want != "seen" and ends[tag] != want:
                why.append(f"{tag} ({dev}) {ends[tag]}, {want} wanted" + (": " + "; ".join(w) if w else ""))
            if ends[tag] == "kept" and want == "kept":
                why += [f"{tag}: {x}" for x in self.image_kept(row, tag, disks, work, pend and tag in pend[1])]
        if row.ends.get("a") == "refused":
            _dev, start, sectors, _t = regions(row.layout)["a"]
            writes = [e for e in requests(work / "boot" / "requests.log").get(0, [])
                      if e[0] == "write" and touches(e, start, sectors)]
            if writes:
                why.append(f"{len(writes)} writes to the refused volume")
        if row.name.startswith("J901-two-meta"):
            tag = "a" if row.ends.get("a") == "aborted" else "b"
            _dev, start, sectors, _t = regions(row.layout)[tag]
            events = requests(work / "boot" / "requests.log").get(0, [])
            failed = [i for i, e in enumerate(events) if e[3] != 0]
            later = [e for e in events[failed[0] + 1:] if e[0] == "write" and touches(e, start, sectors)] \
                if failed else []
            if later:
                why.append(f"{len(later)} writes to the failed volume after its failure")
        # A second boot: every aborted volume's journal replayed and its `old` read back; the cluster rows always.
        again = [t for t in row.check if ends.get(t) == "aborted"]
        if again or row.name.startswith("J901-cluster"):
            files = ",".join(f"{t}:old" for t in row.check if ends.get(t) in ("aborted", "kept"))
            if row.name.startswith("J901-cluster"):
                files += ",a:big"
            mounted = "".join(t for t in row.check if ends.get(t) in ("aborted", "kept"))
            rtext = self.boot(work / "recover", disks, f"layout={row.layout} act=recover files={files} "
                              f"bigsize={BIG} order={mounted} check= unmount={mounted}"
                              + (f" ctype={row.ctype}" if row.layout == "pairc" else ""), ahci=row.ahci)
            for t in mounted:
                if value(rtext, t + "-mount") != (0, 0) or fact(rtext, f"{t}-readback-old-good") != 1 \
                        or value(rtext, t + "-unmount") != (0, 0):
                    why.append(f"{t}: the recovery boot did not mount, read back and unmount it")
                if row.name.startswith("J901-cluster") and fact(rtext, "a-readback-big-good") != 1:
                    why.append("the recovery boot did not read the big file back whole")
                why += [f"{t}: {x}" for x in self.image_after_recovery(row, t, disks, work)]
        (work / "verdict.txt").write_text(
            f"ends={ends}\nbooks={books}\nwhy={why}\n")
        if not self.a.keep_images:
            for img in work.rglob("*.img"):
                img.unlink()  # the row's logs, traces, fsck outputs and dumps stay
        said = " ".join(f"{t}={ends[t]}" for t in row.check)
        self.row(row.name, not why, said + ("" if not why else " | " + " | ".join(why)))

    def main(self):
        names = self.a.rows.split(",") if self.a.rows else [r.name for r in ROWS]
        unknown = [n for n in names if n not in BYNAME]
        if unknown:
            print("j901: unknown rows " + ",".join(unknown), file=sys.stderr)
            return 2
        for n in names:
            try:
                self.one(BYNAME[n])
            except Exception as exc:  # one row's tool failure is that row's FAIL, never a silent skip
                self.row(n, False, "infrastructure: " + str(exc).splitlines()[0][:300])
        print(f"j901: {len(names)} rows, {self.failed} failed", flush=True)
        return 1 if self.failed else 0


# --- selftest ---------------------------------------------------------------------------------------------------

def selftest():
    bad = []
    # the probe's lines and the two ends
    kept = ("JF a-mount rc=0 errno=0\nJP a-mounted x2 journalled vda1-8\nJF a-open rc=3 errno=0\n"
            "JF a-write rc=4096 errno=0\nJF a-fsync rc=0 errno=0\nJF a-sync1 rc=0 errno=0\nJF a-sync2 rc=0 errno=0\n"
            "JP a-checked x2 journalled vda1-8\nJF a-unmount rc=0 errno=0\n")
    aborted = ("JF a-mount rc=0 errno=0\nJP a-mounted x2 journalled vda1-8\n"
               "journal: vda1: aborted after an I/O or resource failure; writes refused\n"
               "JF a-open rc=-1 errno=5\nJF a-sync1 rc=-1 errno=5\nJF a-sync2 rc=-1 errno=5\n"
               "JP a-checked x2 refused no-journal vda1\nJF a-unmount rc=-1 errno=5\nJF a-excl rc=-1 errno=16\n")
    if end_of(kept, "a", "vda1", True)[0] != "kept":
        bad.append("a kept volume not read as kept")
    if end_of(aborted, "a", "vda1", True)[0] != "aborted":
        bad.append("an aborted volume not read as aborted: " + str(end_of(aborted, "a", "vda1", True)))
    plants = {
        "kept with an abort line": kept + "journal: vda1: aborted after an I/O or resource failure; x\n",
        "kept with a failed second sync": kept.replace("a-sync2 rc=0 errno=0", "a-sync2 rc=-1 errno=5"),
        "kept without the proof after": kept.replace("JP a-checked x2 journalled", "JP a-checked x2 refused"),
        "aborted twice said": aborted + "journal: vda1: aborted after an I/O or resource failure; x\n",
        "aborted, claim let go": aborted.replace("a-excl rc=-1 errno=16", "a-excl rc=4 errno=0"),
        "aborted, a sync answered": aborted.replace("a-sync1 rc=-1 errno=5", "a-sync1 rc=0 errno=0"),
        "aborted, the create taken": aborted.replace("a-open rc=-1 errno=5", "a-open rc=3 errno=0"),
        "aborted, another device's line": aborted.replace("journal: vda1:", "journal: vda2:"),
    }
    for name, text in plants.items():
        if end_of(text, "a", "vda1", True)[0] != "unclear":
            bad.append("planted: " + name + " was read as " + end_of(text, "a", "vda1", True)[0])
    if end_of("JF a-mount rc=-1 errno=5\nJF a-unmounted=1\n", "a", "vda1", True)[0] != "refused":
        bad.append("a refused mount not read as refused")
    if end_of("", "a", "vda1", True)[0] != "unclear":
        bad.append("no lines read as an end (a zero-case parse)")
    # the witness
    text = ("[ 1.0] J901W fail site=Q op=in dev=vda1 sector=2100 n=8 origin=7 chain=0 data=1\n"
            "J901W books dev=vda errors=1 plan=0 faults=0 claim=0\nJ901W books dev=vda1 errors=1 plan=0 faults=1 claim=1\n"
            "J901W fail site=R op=out dev=vda sector=9 n=8 origin=5 chain=0 data=0\n"
            "J901W books dev=vda errors=2 plan=0 faults=1 claim=0\n")
    fails, books = witness(text)
    if [f["site"] for f in fails] != ["Q", "R"] or books["vda"]["errors"] != 2 or books["vda1"]["faults"] != 1:
        bad.append(f"witness parse: {fails} {books}")
    # the trace: two devices, flushes, the order
    trace = ("virtio_blk_handle_read vdev 0xa req 0x1 sector 0 nsectors 8\n"
             "virtio_blk_req_complete vdev 0xa req 0x1 status 0\n"
             "virtio_blk_handle_read vdev 0xb req 0x2 sector 0 nsectors 8\n"
             "virtio_blk_req_complete vdev 0xb req 0x2 status 0\n"
             "virtio_blk_handle_write vdev 0xa req 0x3 sector 83968 nsectors 8\n"
             "virtio_blk_req_complete vdev 0xa req 0x3 status 0\n"
             "virtio_blk_handle_read vdev 0xa req 0x4 sector 2200 nsectors 8\n"
             "virtio_blk_req_complete vdev 0xa req 0x4 status 0\n"
             "virtio_blk_handle_write vdev 0xa req 0x5 sector 2056 nsectors 8\n"
             "virtio_blk_req_complete vdev 0xa req 0x5 status 0\n"
             "virtio_blk_req_complete vdev 0xa req 0x6 status 0\n"
             "virtio_blk_handle_write vdev 0xa req 0x7 sector 2064 nsectors 8\n"
             "virtio_blk_req_complete vdev 0xa req 0x7 status 1\n")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "requests.log"
        p.write_text(trace)
        ev = requests(p)
        if len(ev) != 2 or ev[0][-1] != ("write", 2064, 8, 1) or ev[0][-2] != ("flush", 0, 0, 0) or len(ev[1]) != 1:
            bad.append(f"trace parse: {ev}")
        if first_read_after(ev[0], 83968, 2200) != 2 or first_read_after(ev[0], 83968, 2300) is not None:
            bad.append("first_read_after")
        if writes_before_flush_after(ev[0], 2056, 8) != 2 or writes_before_flush_after(ev[0], 9000, 8) is not None:
            bad.append("writes_before_flush_after")
        p.write_text(trace + "virtio_blk_handle_write vdev 0xa req 0x9 sector 1 nsectors 8\n")
        if requests(p) != ev:
            bad.append("a request cut off by the power counted as completed")
    # the rules
    r = ordinal_rule("read", 3, 2200)
    if r.count("[set-state]") != 2 or 'state = "3"' not in r or 'sector = "2200"' not in r:
        bad.append("ordinal_rule")
    r = flush_after_writes_rule(2)
    if r.count("[set-state]") != 2 or 'event = "flush_to_disk"' not in r or 'state = "3"' not in r:
        bad.append("flush_after_writes_rule")
    if 'once = "off"' not in rule("read", 5, False) or 'once = "on"' not in rule("write", 5, True):
        bad.append("rule")
    # the geometry and the table
    if not (P1START < GAP_SECTOR + 8 <= P1START or GAP_SECTOR + 8 <= P1START) or GAP_SECTOR < 34:
        bad.append("the gap sector is not in the GPT's gap")
    if not (P1START <= INSIDE_A and INSIDE_A + 8 <= P2START):
        bad.append("INSIDE_A is not inside vda1")
    if not (P2START - 4 < P2START < P2START - 4 + 8):
        bad.append("the cross write does not cross")
    if DISK_SECTORS - (P2START + PART) < 34:
        bad.append("no room for the backup GPT")
    if pattern(ord("g"), 300, 123) != bytes(((i * 13 + ord("g") * 7 + 3) & 255) for i in range(123, 423)):
        bad.append("pattern with a start")
    names = [r.name for r in ROWS]
    if len(names) != len(set(names)):
        bad.append("duplicate row names")
    for row in ROWS:
        for tag in row.check:
            if tag not in regions(row.layout):
                bad.append(f"{row.name}: checks {tag}, not in {row.layout}")
        if row.fault is None and row.name != "J901-control":
            bad.append(row.name + " has no fault")
        if row.red and all(v in ("aborted", "seen", "refused") for v in row.ends.values()):
            bad.append(row.name + ": predicted red before pax#901, yet keeps no volume")
    same = {r.name for r in ROWS if not r.red}
    if same != {"J901-control", "J901-meta-lookup", "J901-partial", "J901-tail", "J901-jread-sb", "J901-raw-cross",
                "J901-raw-reverse", "J901-flush-pair-q", "J901-flush-pair-f"}:
        bad.append(f"the rows predicted to pass before pax#901: {sorted(same)}")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("j901 selftest: FAIL " + b)
        print(f"j901 selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", type=Path, required=True)
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("--rows")
    p.add_argument("--keep-images", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv[1:])
    if not args.kernel.is_file():
        print(f"j901: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    try:
        return Runner(args).main()
    except Exception as exc:
        print("FAIL J901-infrastructure " + str(exc), flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
