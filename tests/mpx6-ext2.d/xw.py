#!/usr/bin/env python3
"""xw.py: the X2b write rows (XW) of tests/mpx6-ext2: an ext4 volume of the
extent profile with a journal, mounted read-write, written by PAX through the
ordinary system calls, held to pinned e2fsck and debugfs and to Linux.

    xw.py fixture --e2fs E2FS --work DIR --probe PROBE
                                 the volumes (pinned mke2fs and debugfs) and
                                 DIR/manifest.json; PASS/FAIL XW-fixture lines
    xw.py boots                  `<boot> <image>...` a line
    xw.py plan BOOT              the probe's plan for PAX (xr-probe's language)
    xw.py lplan BOOT             the same plan for a Linux guest (no mount lines:
                                 tools/linux-blk mounts /dev/vda at /mnt)
    xw.py rplan                  the plan of the Linux guest that reads what PAX
                                 wrote (read-only)
    xw.py cmdline BOOT           the kernel command line, or nothing
    xw.py mem BOOT | timeout BOOT  the guest's memory and qemu-halt's timeout
    (the boots `cut`, `resume`, `ucut` and `uresume` are xw-cut.py's: XW-cut-split
    and XW-cut-unlink)
    xw.py judge BOOT DIR SERIAL IMAGE TAG --e2fs E2FS [--linux-write SERIAL] [--linux-reads SERIAL]
                                 the rows of one boot; IMAGE is the copy the
                                 boot wrote (judged with pinned e2fsck and
                                 debugfs); Linux's guest on the same plan and
                                 a copy of the volume, and on PAX's image

The volumes: pinned mke2fs's profile (the flags of XR's Linux image: 4 KiB
blocks, 256-byte inodes, no flex_bg, 64bit, metadata_csum or huge_file),
SOURCE_DATE_EPOCH fixed. XW has a journal and, made by pinned debugfs with the
extent feature cleared and then set again, old indirect files and a directory
(pre/); XN is XW's profile without a journal; XE is small, for ENOSPC; XS is
XE's profile padded by pinned debugfs to exactly five free blocks (XW-enospc-
split: a fifth sparse run needs a data block and the root split's leaf); XR is a
root (`-d` from a tree holding the probe and its plan); XB is a sparse 4 GiB
volume with one old indirect file (XW-166); XB3 is XB without the extent
feature, an ext3 volume (XW-166-ext3: the same write through the same loop on
the path X2b does not change, run alone at the base by XW_BOOTS=big3, the
control that the answer is today's); XC is fresh, for the cut; XD is
small, with /xdir an extent-mapped directory made by pinned debugfs whose one
block a 20th long name would outgrow (XW-xdir: PAX does not grow a directory
another system made extent-mapped, and says so by name with -ENOSPC); XU has
100 groups and /wide, one block in each of them set by pinned
debugfs (XW-cut-unlink: an unlink whose freeing takes more than one step). XU's
groups are the profile's own, eight times the block size in blocks: the only
layout the extent writer mounts read-write (ext2's ext4_layout refuses any other
by name, -EINVAL), so XU is 100 such groups, 12.5 GiB, sparse, few inodes.

Row lines are `PASS|FAIL XW-<row> <tag>: ...`. Exit 0 when every row held.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

D = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("xr_judge", D / "xr-judge.py")
xr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xr)

BS = 4096
EPOCH = "1700000000"
EIO, EROFS, ENOSPC = 5, 30, 28
BIG_MIB = 2560  # XW-166: one write(2) past the block cache's bound (512 buffers: about 2 GiB of an indirect file)
CUT_SEED, CUT_RUNS, CUT_AT = 11, 4, 10 * 4096  # XW-cut-split: four extents fill the inode's root; a fifth splits it
# XW-cut-unlink: /wide's extents, one block each in as many groups of XU (groups of WIDE_GROUP blocks). A step of
# the extent writer's cut frees in 48 groups at most and a transaction holds 64, so the second step's admission
# commits the first (with the entry's removal) between operations. WIDE_GROUP is the profile's own group (eight
# times the block size): ext2 mounts an extent volume read-write in no other layout.
WIDE_N, WIDE_GROUP = 100, BS * 8
# XW-enospc-split: XS's free blocks; five one-block runs, never logically adjacent: four fill the inode's root, the
# fifth needs its data block and the split's leaf, and only one is free
ES_FREE, ES_RUNS, ES_SEED = 5, 5, 13
EXTENTS_FL = 0x80000
PROFILE = ["-q", "-F", "-t", "ext4", "-b", "4096", "-I", "256", "-O",
           "^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,^ext_attr,^resize_inode,^dir_index,^orphan_file"]
UUID = "6d5c4b3a-2918-4f7e-8d9c-0b1a2c3d4e5f"
SLOW = "t" * 200  # a slow link: past the inode's 60 bytes
# XD's /xdir (pinned debugfs, the extent feature on: an extent-mapped directory another system made): 19 names of
# 200 bytes fill its one block but 120 bytes; a short name fits there, a 20th long one needs a second block.
XDIR_NAMES = [f"{k:02d}" + "n" * 198 for k in range(20)]
OLD_IND = bytes((i * 13 + 5) % 251 + 1 for i in range(3 * BS))  # pre/old-ind: three blocks, indirect
OLD_EXT = b"made extent-mapped by debugfs\n"


def fill(seed, k):
    return bytes([(seed * 7 + k) % 251 + 1]) * BS


def blocks(n, seed):
    return b"".join(fill(seed, k) for k in range(n))


def sparse(runs, seed):
    out = bytearray((2 * (runs - 1) + 1) * BS)
    for r in range(runs):
        out[2 * r * BS:(2 * r + 1) * BS] = fill(seed, r)
    return bytes(out)


def wat(data, off, word):
    data = bytearray(data)
    if len(data) < off:
        data += bytes(off - len(data))
    data[off:off + len(word)] = word
    return bytes(data)


# What the write plan leaves, name -> (kind, bytes or target, extent-mapped?).
def expected():
    a = wat(blocks(100, 3), 99 * BS + 3496, b"tail")  # a partial last block: the caller's bytes merged
    b = blocks(3, 7)[:5000]
    small = wat(b"hello\n", 2, b"XY")
    old = wat(OLD_IND, BS + 904, b"mixed")  # an old indirect file written in its second block
    return {
        "new-a": ("file", a, True), "new-s": ("file", sparse(400, 5), True), "new-b": ("file", b, True),
        "small": ("file", small, True), "dnew": ("dir", None, False), "dnew/inner": ("file", b"word\n", True),
        "slow": ("link", SLOW, True), "fast": ("link", "small", False),
        "pre": ("dir", None, False), "pre/old-ind": ("file", old, False), "pre/old-ext": ("file", OLD_EXT, True),
    }


def write_ops():
    return [
        "wblocks /mnt/new-a 100 3", "wat /mnt/new-a 409000 tail",
        "wsparse /mnt/new-s 400 5",
        "wtext /mnt/small hello", "wat /mnt/small 2 XY",
        "wblocks /mnt/new-b 3 7", "trunc /mnt/new-b 5000",
        "mkdir /mnt/dnew", "wtext /mnt/dnew/inner word",
        f"symlink {SLOW} /mnt/slow", "symlink small /mnt/fast",
        "wat /mnt/pre/old-ind 5000 mixed", "unlink /mnt/pre/gone",
    ]


def reads(root):
    out = []
    for rel, (kind, _v, _x) in expected().items():
        out.append(f"list {root}/{rel}" if kind == "dir" else
                   f"readlink {root}/{rel}" if kind == "link" else f"file {root}/{rel}")
    return out + [f"list {root}", f"stat {root}/pre/gone"]


def plan(boot):
    if boot == "write":
        return (["mount /dev/vda /mnt ext4 rw", "mounts write"] + write_ops() + reads("/mnt")
                + ["umount /mnt"])
    if boot == "nojournal":
        return ["mount /dev/vda /mnt ext4 rw", "mounts nojournal", "wtext /mnt/x no",
                "remount /mnt", "umount /mnt"]
    if boot == "enospc":
        return ["mount /dev/vda /mnt ext4 rw", "mounts enospc", "wblocks /mnt/fill 4000 9",
                "unlink /mnt/fill", "wtext /mnt/after yes", "file /mnt/after", "umount /mnt"]
    if boot == "esplit":
        return ["mount /dev/vda /mnt ext4 rw", "mounts esplit", f"wsparse /mnt/split {ES_RUNS} {ES_SEED}",
                "file /mnt/split", "wtext /mnt/after yes", "file /mnt/after", "umount /mnt"]
    if boot == "root":
        return ["mounts root", "wtext /rootw hello", "file /rootw"]
    if boot == "xdir":
        return ["mount /dev/vda /mnt ext4 rw", "mounts xdir", "wtext /mnt/xdir/s yes",
                f"wtext /mnt/xdir/{XDIR_NAMES[19]} no", "list /mnt/xdir", "wtext /mnt/after yes", "file /mnt/after",
                "umount /mnt"]
    if boot == "big":
        return ["mount /dev/vda /mnt ext4 rw", "mounts big", f"wbig /mnt/big-ind {BIG_MIB}", "umount /mnt"]
    if boot == "big3":
        return ["mount /dev/vda /mnt ext3 rw", "mounts big3", f"wbig /mnt/big-ind {BIG_MIB}", "umount /mnt"]
    if boot == "cut":  # booted under gdb by xw-cut.py; the monitor quits at the split, so no umount is reached
        return ["mount /dev/vda /mnt ext4 rw", "mounts cut", f"wsparse /mnt/split {CUT_RUNS} {CUT_SEED}",
                f"wat /mnt/split {CUT_AT} Z", "umount /mnt"]
    if boot == "resume":
        return ["mount /dev/vda /mnt ext4 ro", "mounts resume", "stat /mnt/split", "file /mnt/split", "umount /mnt"]
    if boot == "ucut":  # booted under gdb by xw-cut.py; the monitor quits inside the unlink's freeing
        return ["mount /dev/vda /mnt ext4 rw", "mounts ucut", "unlink /mnt/wide", "umount /mnt"]
    if boot == "uresume":
        return ["mount /dev/vda /mnt ext4 ro", "mounts uresume", "stat /mnt/wide", "list /mnt", "umount /mnt"]
    raise SystemExit(f"xw.py: no boot {boot}")


def cmdline(boot):
    # `rw`: without it the root is asked read-only (kernel/fstab's mount_root), whatever the volume
    return "root=/dev/vda rootfstype=ext4 rw" if boot == "root" else ""


BOOTS = [("write", "XW.img"), ("nojournal", "XN.img"), ("enospc", "XE.img"), ("root", "XR.img"), ("big", "XB.img"),
         ("xdir", "XD.img"), ("esplit", "XS.img"), ("big3", "XB3.img")]
# The cuts (xw-cut.py, not BOOTS boots): XC.img, booted with `cut` under gdb, then with `resume`; XU.img with
# `ucut`, then `uresume`.
FIXTURES = [img for _b, img in BOOTS] + ["XC.img", "XU.img"]
# debugfs `ex`'s leaf and index lines (ww.py's, seen green on X2a's writer rows)
LEAF = re.compile(r"^\s*(\d+)/\s*(\d+)\s+(\d+)/\s*(\d+)\s+(\d+)\s*-\s*(\d+)\s+(\d+)\s*-\s*(\d+)\s+(\d+)\s*(Uninit)?\s*$")
INDEX = re.compile(r"^\s*(\d+)/\s*(\d+)\s+(\d+)/\s*(\d+)\s+(\d+)\s*-\s*(\d+)\s+(\d+)\s+(\d+)\s*$")


def qemu_mem(boot):
    """The guest's memory: `big` maps 2.5 GiB for its one write (never touched, but PAX may back it)."""
    return "4G" if boot in ("big", "big3") else "1G"


def qemu_timeout(boot):
    return "1800" if boot in ("big", "big3") else "600"


# --- the fixture -------------------------------------------------------------------------------
class Tools:
    def __init__(self, e2fs, work):
        self.e2fs, self.work = e2fs, work
        self.env = dict(os.environ, SOURCE_DATE_EPOCH=EPOCH, E2FSPROGS_FAKE_TIME=EPOCH, SHELL="/bin/sh")

    def run(self, prog, *args):
        r = subprocess.run([str(self.e2fs), str(self.work), prog] + [str(a) for a in args], env=self.env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        return r.returncode, r.stdout.decode(errors="replace")

    def mkfs(self, image, size, label, *extra):
        image.unlink(missing_ok=True)
        rc, out = self.run("mke2fs", *PROFILE, "-U", UUID, "-L", label, *extra, image, size)
        if rc != 0:
            raise RuntimeError(f"mke2fs {label}: exit {rc}: {out.strip()[-300:]}")

    def debugfs(self, image, cmds, write=False):
        f = self.work / "debugfs.cmds"
        f.write_text("\n".join(cmds) + "\n")
        rc, out = self.run("debugfs", *(["-w"] if write else []), "-f", f, image)
        return rc, out


def leaves(t, image, spec):
    """debugfs `ex SPEC`: (depth, [(first, last, pfirst, plast)] of the leaves), or None when a line is neither
    a header, a leaf nor an index line."""
    _rc, out = t.debugfs(image, [f"ex {spec}"])
    depth, got = 0, []
    for line in out.splitlines():
        if not line.strip() or line.lstrip().startswith(("Level", "debugfs")):
            continue
        m = LEAF.match(line)
        if m:
            depth = int(m[2])
            got.append((int(m[5]), int(m[6]), int(m[7]), int(m[8])))
            continue
        if INDEX.match(line):
            continue
        return None
    return depth, got


def inode_of(t, image, rel):
    _rc, out = t.debugfs(image, [f"stat /{rel}"])
    m = re.search(r"Inode: (\d+)", out)
    return int(m[1]) if m else None


def wide_blocks(free):
    """XU's /wide: the last free block of each of the first WIDE_N groups that have one, or None."""
    last = {}
    for lo, hi in free:
        for g in range(lo // WIDE_GROUP, hi // WIDE_GROUP + 1):
            last[g] = min(hi, (g + 1) * WIDE_GROUP - 1)
    gs = sorted(last)[:WIDE_N]
    return [last[g] for g in gs] if len(gs) == WIDE_N else None


def refusals(lines):
    """The guest's own reasons in a serial: ext2's `refused` lines and any PANIC (a cut row that never reached
    its trigger quotes them)."""
    return [l.strip() for l in lines if "ext2: refused" in l or l.startswith("PANIC")]


def stat_flags(t, image, rel):
    _rc, out = t.debugfs(image, [f"stat /{rel}"])
    m = re.search(r"Flags: 0x([0-9a-f]+)", out)
    return int(m[1], 16) if m else None


def dir_size(t, image, rel):
    _rc, out = t.debugfs(image, [f"stat /{rel}"])
    m = re.search(r"Size: (\d+)", out)
    return int(m[1]) if m else None


def cat(t, image, rel):
    dump = t.work / "dump.bin"
    dump.unlink(missing_ok=True)
    t.debugfs(image, [f"dump /{rel} {dump}"])
    return dump.read_bytes() if dump.exists() else None


def fixture(e2fs, work, probe):
    work.mkdir(parents=True, exist_ok=True)
    t, ok = Tools(e2fs, work), True
    (work / "old-ind").write_bytes(OLD_IND)
    (work / "old-ext").write_bytes(OLD_EXT)
    (work / "gone").write_bytes(b"gone\n")
    try:
        t.mkfs(work / "XW.img", "64M", "xw-W")
        t.debugfs(work / "XW.img", ["feature -extent", "mkdir pre", "cd pre", f"write {work}/old-ind old-ind",
                                    f"write {work}/gone gone", "feature extent",
                                    f"write {work}/old-ext old-ext"], write=True)
        t.mkfs(work / "XN.img", "64M", "xw-N", "-O", "^has_journal")
        t.mkfs(work / "XE.img", "16M", "xw-E", "-J", "size=4")
        t.mkfs(work / "XS.img", "16M", "xw-S", "-J", "size=4")
        # two non-zero pads (debugfs's write leaves zero blocks unmapped); the second sized from a fresh count, so a
        # tree block the first one's write took is counted
        for k, slack in ((1, 16), (2, 0)):
            n = free_count(t, work / "XS.img") - ES_FREE - slack
            if n <= 0:
                raise RuntimeError(f"XS: pad{k} would be {n} blocks")
            (work / "pad").write_bytes(b"\x5a" * (n * BS))
            t.debugfs(work / "XS.img", [f"write {work}/pad pad{k}"], write=True)
        (work / "pad").unlink()
        tree = work / "root-tree"
        for d in ("bin", "etc/xr", "mnt", "proc", "dev", "sys", "tmp"):
            (tree / d).mkdir(parents=True, exist_ok=True)
        (tree / "bin/xr-probe").write_bytes(Path(probe).read_bytes())
        (tree / "bin/xr-probe").chmod(0o755)
        (tree / "etc/pax-run").write_text("/bin/xr-probe\n")
        (tree / "etc/xr/plan").write_text("\n".join(plan("root")) + "\n")
        t.mkfs(work / "XR.img", "32M", "xw-R", "-d", tree)
        t.mkfs(work / "XB.img", "4G", "xw-B")
        t.debugfs(work / "XB.img", ["feature -extent", f"write {work}/gone big-ind", "feature extent"], write=True)
        t.mkfs(work / "XB3.img", "4G", "xw-B3", "-O", "^extent")
        t.debugfs(work / "XB3.img", [f"write {work}/gone big-ind"], write=True)
        t.mkfs(work / "XC.img", "64M", "xw-C")
        t.mkfs(work / "XD.img", "16M", "xw-D", "-J", "size=4")
        t.debugfs(work / "XD.img", ["mkdir xdir", "cd xdir"] + [f"write {work}/gone {n}" for n in XDIR_NAMES[:19]],
                  write=True)
        started = time.monotonic()
        t.mkfs(work / "XU.img", f"{WIDE_N * WIDE_GROUP * BS >> 20}M", "xw-U", "-N", "4096", "-J", "size=4")
        wb = wide_blocks(free_ranges(t, work / "XU.img"))
        if wb is None:
            raise RuntimeError(f"XU: fewer than {WIDE_N} groups with a free block")
        (work / "empty").write_bytes(b"")
        # the blocks marked first, so the leaf debugfs makes for the tree is never one of them; then each mapped,
        # one extent each; e2fsck -fy settles what setb and bmap leave (i_blocks, the free counts)
        t.debugfs(work / "XU.img", [f"write {work}/empty wide"] + [f"setb {b}" for b in wb]
                  + [f"bmap /wide {i} {b}" for i, b in enumerate(wb)] + [f"sif /wide size {WIDE_N * BS}"], write=True)
        t.run("e2fsck", "-fy", work / "XU.img")
        st = (work / "XU.img").stat()
        print(f"NOTE XW-XU-fixture logical={st.st_size} allocated={st.st_blocks * 512} "
              f"setup-secs={time.monotonic() - started:.3f}", flush=True)
    except RuntimeError as e:
        print(f"FAIL XW-fixture: {e}")
        return 1
    man = {}
    for img in FIXTURES:
        rc, out = t.run("e2fsck", "-fn", work / img)
        started = time.monotonic()
        man[img] = xr.file_sha(work / img)
        if img == "XU.img":
            print(f"NOTE XW-XU-digest sha256-secs={time.monotonic() - started:.3f}", flush=True)
        ok &= rc == 0
        print(f"{'PASS' if rc == 0 else 'FAIL'} XW-fixture-{img[:-4]}: e2fsck -fn exit {rc}, sha256 {man[img][:16]}")
    fl = {rel: stat_flags(t, work / "XW.img", rel) for rel in ("pre", "pre/old-ind", "pre/old-ext")}
    good = (fl["pre/old-ind"] is not None and not fl["pre/old-ind"] & EXTENTS_FL and fl["pre"] is not None
            and fl["pre/old-ext"] is not None and fl["pre/old-ext"] & EXTENTS_FL
            and cat(t, work / "XW.img", "pre/old-ind") == OLD_IND)
    ok &= bool(good)
    print(f"{'PASS' if good else 'FAIL'} XW-fixture-mixed: pre/old-ind indirect, pre/old-ext extent-mapped, flags {fl}")
    bf = stat_flags(t, work / "XB.img", "big-ind")
    ok &= bf is not None and not bf & EXTENTS_FL
    print(f"{'PASS' if bf is not None and not bf & EXTENTS_FL else 'FAIL'} XW-fixture-big: big-ind indirect, flags {bf}")
    b3 = stat_flags(t, work / "XB3.img", "big-ind")
    _rc, feat = t.run("dumpe2fs", "-h", work / "XB3.img")
    good = b3 is not None and not b3 & EXTENTS_FL and not re.search(r"^Filesystem features:.*\bextents?\b", feat, re.M)
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} XW-fixture-big3: no extent feature, big-ind indirect, flags {b3}")
    xf, xs = stat_flags(t, work / "XD.img", "xdir"), dir_size(t, work / "XD.img", "xdir")
    good = xf is not None and bool(xf & EXTENTS_FL) and xs == 4096
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} XW-fixture-xdir: xdir extent-mapped, one block: flags {xf}, size {xs}")
    sf = free_count(t, work / "XS.img")
    ok &= sf == ES_FREE
    print(f"{'PASS' if sf == ES_FREE else 'FAIL'} XW-fixture-five: XS's free blocks {sf} (want {ES_FREE}): "
          f"{free_ranges(t, work / 'XS.img')}")
    free = free_ranges(t, work / "XC.img")
    ok &= bool(free)
    print(f"{'PASS' if free else 'FAIL'} XW-fixture-cut: XC's free blocks {free}")
    man["XC.free"] = free
    ino, uf, tr = inode_of(t, work / "XU.img", "wide"), stat_flags(t, work / "XU.img", "wide"), leaves(t, work / "XU.img", "/wide")
    want = [(i, i, b, b) for i, b in enumerate(wb)]
    _rc, hdr = t.run("dumpe2fs", "-h", work / "XU.img")
    m = re.search(r"^Blocks per group:\s+(\d+)", hdr, re.M)
    bpg = int(m[1]) if m else None
    good = (ino is not None and uf is not None and bool(uf & EXTENTS_FL) and tr is not None and tr[0] == 1
            and tr[1] == want and len({b // WIDE_GROUP for b in wb}) == WIDE_N and bpg == WIDE_GROUP)
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} XW-fixture-unlink: /wide inode {ino} flags {uf}, depth "
          f"{tr[0] if tr else None}, {len(tr[1]) if tr else None} extents of one block each in "
          f"{len({b // WIDE_GROUP for b in wb})} groups of {bpg} blocks (want 1, {WIDE_N}, {WIDE_N}, {WIDE_GROUP}: "
          f"the layout ext2 mounts read-write)")
    man["XU.wide"] = {"ino": ino, "blocks": wb}
    (work / "manifest.json").write_text(json.dumps(man, indent=1, sort_keys=True))
    return 0 if ok else 1


def free_ranges(t, image):
    """The image's free block ranges [[lo, hi], ...] (inclusive), from pinned dumpe2fs's group lines."""
    _rc, out = t.run("dumpe2fs", image)
    got = []
    for m in re.finditer(r"^\s+Free blocks: (.*)$", out, re.M):
        for part in m[1].split(","):
            part = part.strip()
            if part:
                lo, _, hi = part.partition("-")
                got.append([int(lo), int(hi or lo)])
    return got


def free_count(t, image):
    """The image's free blocks: the sum of pinned dumpe2fs's group free ranges (its bitmaps)."""
    return sum(hi - lo + 1 for lo, hi in free_ranges(t, image))


def cut_bytes():
    """/split as XW-cut-split's committed state leaves it: the four runs (fsync'd), the fifth extent's byte never."""
    return sparse(CUT_RUNS, CUT_SEED)


# --- the judge ---------------------------------------------------------------------------------
class Rows:
    def __init__(self, tag):
        self.tag, self.failed = tag, False

    def __call__(self, name, ok, why):
        self.failed |= not ok
        print(f"{'PASS' if ok else 'FAIL'} XW-{name} {self.tag}: {why}")


def norm(path):
    return [l.rstrip("\r\n") for l in open(path, errors="replace")]


def first(obs, line):
    return (obs.get(line) or [{"rc": None, "errno": None}])[0]


def mnt(listing, point):
    """The mounts listing's lines for one mount point (a row's detail: the volume's line, not the first)."""
    return [x for x in listing if x.split(" ")[1:2] == [point]] or ["none at " + point]


def bytes_ok(o, data):
    return o["rc"] == 0 and o.get("bytes") == str(len(data)) and o.get("sha256") == xr.digest(data)


def read_rows(obs, root):
    bad = []
    for rel, (kind, v, _x) in expected().items():
        if kind == "file":
            o = first(obs, f"file {root}/{rel}")
            if not bytes_ok(o, v):
                bad.append(f"{rel} rc={o['rc']} bytes={o.get('bytes')}")
        elif kind == "link":
            o = first(obs, f"readlink {root}/{rel}")
            if o["rc"] != 0 or o.get("target") != v:
                bad.append(f"{rel} rc={o['rc']} errno={o['errno']}")
        else:
            o = first(obs, f"list {root}/{rel}")
            if o["rc"] != 0:
                bad.append(f"{rel} list rc={o['rc']} errno={o['errno']}")
    o = first(obs, f"stat {root}/pre/gone")
    if (o["rc"], o["errno"]) != (-1, 2):
        bad.append(f"pre/gone stat rc={o['rc']} errno={o['errno']} (want ENOENT)")
    return bad


def judge(boot, work, serial, image, tag, e2fs, linux):
    r = Rows(tag)
    text = norm(serial)
    obs, mounts = xr.observations(text)
    end = "XRO-END" in text and not any(l.startswith("PANIC") for l in text)
    r(f"{boot}-end", end, "the probe reached its end, no PANIC" if end else "no XRO-END, or a PANIC")
    t = Tools(e2fs, Path(image).parent)
    if boot == "nojournal":
        m = mounts.get(("mounts", "nojournal"), [])
        said = [l for l in text if re.match(r"^ext2: vda: an extent volume.*read-only", l)]
        w, rm = first(obs, "wtext /mnt/x no"), first(obs, "remount /mnt")
        ok = (any(re.match(r"^/dev/vda /mnt ext4 ro[, ]", x) for x in m) and len(said) >= 1
              and (w["rc"], w["errno"]) == (-1, EROFS) and (rm["rc"], rm["errno"]) == (-1, EROFS))
        r("nojournal", ok, f"mounts {mnt(m, '/mnt')}, said {said[:1]}, write rc={w['rc']}/{w['errno']}, "
          f"remount rc={rm['rc']}/{rm['errno']} (want ro, said, EROFS twice)")
        return r.failed
    rc, out = t.run("e2fsck", "-fn", image)
    fsck = f"e2fsck -fn exit {rc}: {' | '.join(l for l in out.splitlines() if l and not l.startswith(('e2fsck ', 'Pass ')))[:300]}"
    if boot == "root":
        line = [l for l in text if l.startswith("root: ")]
        m = mounts.get(("mounts", "root"), [])
        w = first(obs, "wtext /rootw hello")
        why = [x[1] for l in text for x in [re.match(r"^ext2: vda: \d+ blocks .*; (read-write|read-only \([^)]*\))", l)] if x]
        ok = (any(re.match(r"^root: /dev/vda( \(vda\))? on /: ext4, read-write", l) for l in line)
              and any(re.match(r"^/dev/root / ext4 rw[, ]", x) for x in m) and w["rc"] == 0
              and bytes_ok(first(obs, "file /rootw"), b"hello\n"))
        r("root-rw", ok, f"{line[:1]}, the volume {why[:1]}, mounts {mnt(m, '/')}, write rc={w['rc']}/{w['errno']} "
          f"(want read-write, written)")
        r("root-fsck", rc == 0, fsck)
        return r.failed
    if boot in ("big", "big3"):
        w = first(obs, f"wbig /mnt/big-ind {BIG_MIB}")
        named = [l for l in text if l.startswith("block: no buffer to be had: ")]
        # As today (tree.lu's write loop, which X2b does not change): the call stops where the cache's bound met
        # it and answers the bytes before it, a short count (the probe then says EIO); never a failed open.
        got = int(w["bytes"]) if re.fullmatch(r"-?\d+", w.get("bytes") or "") else None
        ok = ((w["rc"], w["errno"]) == (-1, EIO) and got is not None and 0 < got < BIG_MIB << 20 and "at" not in w
              and len(named) >= 1)
        r("166" if boot == "big" else "166-ext3", ok, f"one write of {BIG_MIB} MiB into an indirect file: rc={w['rc']} errno={w['errno']} "
          f"bytes={w.get('bytes')} at={w.get('at', 'write')}, said {named[:1]} (want a short count, the bytes before "
          f"the cache's bound, and the cache's line: pax#166 as today)")
        print(f"NOTE XW-{'166' if boot == 'big' else '166-ext3'}-fsck {tag}: {fsck} (not gated: what #166 leaves is its own issue)")
        return r.failed
    if boot == "xdir":
        short, grow = first(obs, "wtext /mnt/xdir/s yes"), first(obs, f"wtext /mnt/xdir/{XDIR_NAMES[19]} no")
        said = [l for l in text if re.match(r"^ext2: vda: directory \d+ is extent-mapped: growing it is not served", l)]
        ls, after = first(obs, "list /mnt/xdir"), first(obs, "file /mnt/after")
        xf, xs = stat_flags(t, image, "xdir"), dir_size(t, image, "xdir")
        ok = (short["rc"] == 0 and (grow["rc"], grow["errno"]) == (-1, ENOSPC) and len(said) >= 1 and ls["rc"] == 0
              and bytes_ok(after, b"yes\n") and xf is not None and bool(xf & EXTENTS_FL) and xs == 4096
              and cat(t, image, "xdir/s") == b"yes\n" and rc == 0)
        r("xdir", ok, f"a short name in its block rc={short['rc']}/{short['errno']}, a name that needs a second block "
          f"rc={grow['rc']}/{grow['errno']} (want ENOSPC), said {said[:1]}, xdir flags {xf} size {xs} (want one "
          f"block, still extent-mapped), /after rc={after['rc']}, {fsck}")
        return r.failed
    if boot == "esplit":
        w = first(obs, f"wsparse /mnt/split {ES_RUNS} {ES_SEED}")
        four = sparse(ES_RUNS - 1, ES_SEED)
        sp, tr = first(obs, "file /mnt/split"), leaves(t, image, "/split")
        runs = [(2 * k, 2 * k) for k in range(ES_RUNS - 1)]
        got = None if tr is None else (tr[0], [(a, b) for a, b, _p, _q in tr[1]])
        ok = ((w["rc"], w["errno"]) == (-1, ENOSPC) and bytes_ok(sp, four) and got == (0, runs)
              and cat(t, image, "split") == four)
        r("enospc-split", ok, f"the fifth run rc={w['rc']} errno={w['errno']} (want ENOSPC), /split read "
          f"rc={sp['rc']} bytes={sp.get('bytes')} (want the four runs, {len(four)}), its tree {got} (want depth 0, "
          f"{runs})")
        wa, fa = first(obs, "wtext /mnt/after yes"), first(obs, "file /mnt/after")
        left = free_count(t, image)
        ok = wa["rc"] == 0 and bytes_ok(fa, b"yes\n") and cat(t, image, "after") == b"yes\n" and left == 0 and rc == 0
        r("enospc-left", ok, f"the block the refused run did not take: /after rc={wa['rc']}/{wa['errno']}, read "
          f"rc={fa['rc']} bytes={fa.get('bytes')} (want yes), free blocks at the end {left} (want 0: the four runs "
          f"and /after), {fsck}")
        return r.failed
    if boot == "enospc":
        w = first(obs, "wblocks /mnt/fill 4000 9")
        after = first(obs, "file /mnt/after")
        ok = (w["rc"], w["errno"]) == (-1, ENOSPC) and first(obs, "unlink /mnt/fill")["rc"] == 0 and bytes_ok(after, b"yes\n")
        r("enospc", ok and rc == 0, f"fill rc={w['rc']} errno={w['errno']} (want ENOSPC), the space back, {fsck}")
        return r.failed
    # write
    m = mounts.get(("mounts", "write"), [])
    r("rw-mount", any(re.match(r"^/dev/vda /mnt ext4 rw[, ]", x) for x in m), f"mounts {mnt(m, '/mnt')} (want ext4 rw)")
    bad = [f"{op}: rc={first(obs, op)['rc']} errno={first(obs, op)['errno']}" for op in write_ops()
           if first(obs, op)["rc"] != 0]
    bad += read_rows(obs, "/mnt")
    r("write", not bad, "every write 0 and every byte read back" if not bad else f"{len(bad)} wrong: " + "; ".join(bad[:6]))
    r("fsck", rc == 0, fsck)
    flags = {rel: stat_flags(t, image, rel) for rel in expected()}
    newx = [rel for rel, (_k, _v, x) in expected().items() if x and not rel.startswith("pre/")]
    miss = [f"{rel}={flags[rel]}" for rel in newx if flags[rel] is None or not flags[rel] & EXTENTS_FL]
    r("new-extent", not miss, f"EXTENTS_FL on {', '.join(newx)}" if not miss else f"without EXTENTS_FL: {miss}")
    d, ls = flags["dnew"], first(obs, "list /mnt/dnew")
    r("dir-indirect", d is not None and not d & EXTENTS_FL and ls["rc"] == 0 and rc == 0,
      f"dnew i_flags {d if d is None else hex(d)} (want no EXTENTS_FL), PAX's list rc={ls['rc']} errno={ls['errno']}, "
      f"e2fsck exit {rc}")
    oi, oe = flags["pre/old-ind"], flags["pre/old-ext"]
    dump = {rel: cat(t, image, rel) for rel, (k, _v, _x) in expected().items() if k == "file"}
    wrong = [rel for rel, data in dump.items() if data != expected()[rel][1]]
    r("mixed", oi is not None and not oi & EXTENTS_FL and oe is not None and oe & EXTENTS_FL and not wrong,
      f"pre/old-ind {oi if oi is None else hex(oi)} indirect, pre/old-ext extent-mapped; debugfs dump differs: {wrong or 'none'}")
    lw, lr = linux
    if lw is None or lr is None:
        print(f"SKIP XW-write-linux XW-linux-reads {tag}: no Linux guest's answers (no readable Linux kernel here; PAX_LINUX=live insists)")
        return r.failed
    lobs, _m = xr.observations(norm(lw))
    diff = [op for op in write_ops() + reads("/mnt") if (first(obs, op)["rc"], first(obs, op).get("sha256"))
            != (first(lobs, op)["rc"], first(lobs, op).get("sha256"))]
    r("write-linux", not diff, "every answer Linux's" if not diff else f"{len(diff)} differ from Linux's: {diff[:5]}")
    bad = read_rows(xr.observations(norm(lr))[0], "/mnt")
    r("linux-reads", not bad, "Linux reads every name and byte PAX wrote" if not bad else "; ".join(bad[:6]))
    return r.failed


def main(argv):
    cmd = argv[0] if argv else ""
    if cmd == "fixture":
        a = dict(zip(argv[1::2], argv[2::2]))
        return fixture(Path(a["--e2fs"]), Path(a["--work"]).resolve(), a["--probe"])
    if cmd == "boots":  # XW_BOOTS=a,b: those boots alone (and no cut rows: xw-row reads it too)
        only = [x for x in os.environ.get("XW_BOOTS", "").split(",") if x]
        print("\n".join(f"{b} {i}" for b, i in BOOTS if not only or b in only))
    elif cmd in ("plan", "lplan"):
        lines = plan(argv[1])
        if cmd == "lplan":
            lines = [l for l in lines if not l.startswith(("mount ", "mounts ", "umount ", "remount "))]
        print("\n".join(lines))
    elif cmd == "rplan":
        print("\n".join(reads("/mnt")))
    elif cmd == "cmdline":
        print(cmdline(argv[1]))
    elif cmd == "mem":
        print(qemu_mem(argv[1]))
    elif cmd == "timeout":
        print(qemu_timeout(argv[1]))
    elif cmd == "judge":
        boot, work, serial, image, tag = argv[1:6]
        rest = argv[6:]
        e2fs = rest[rest.index("--e2fs") + 1]
        linux = tuple(rest[rest.index(k) + 1] if k in rest else None for k in ("--linux-write", "--linux-reads"))
        return 1 if judge(boot, Path(work), serial, image, tag, Path(e2fs), linux) else 0
    else:
        raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
