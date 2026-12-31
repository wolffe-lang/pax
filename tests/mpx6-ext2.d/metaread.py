#!/usr/bin/env python3
"""pax#926's META rows: a block of a volume's metadata that cannot be read answers EIO, never absence.

  metaread.py --kernel ELF --out DIR [--fs ext2,ext3] [--cpus 1,4] [--boots B,...] [--firmware bios|uefi]
  metaread.py --selftest

ELF is the shipped kmain_console. One volume a file system, made by pinned mke2fs (4 KiB blocks, 256-byte inodes,
1024 inodes, no dir_index, a fixed UUID) and filled by one debugfs command file, so every inode and directory slot
is the same on every host: 16128 blocks of a 16384-block disk (the last 256 blocks are no part of it). Each layout
fact the rows rely on is read back (debugfs imap, bmap, stat, dirsearch; dumpe2fs; the directory blocks' own
bytes) and a run whose layout is not as designed stops as infrastructure.

  /f      800 blocks, block k holding the byte k % 255 + 1 (inode 12: in root's inode table block); its access time is
          later than its change, so no read owes it one, and a small pread64 of a page in memory may be answered before
          the kernel lock: G-pread-0 and I-pread-0 ask that such an answer is refused once the cache no longer holds
          the inode's blocks. Nothing else refuses it there: a read-only volume's read changes no inode
  /prog   tests/mpx6-ext2.d/spin-hello.c, static (inode 13, the same block); /g, /g2, /h (1100 blocks, block k the
          byte (7k + 3) % 255 + 1, so blocks 1036.. sit under its double indirect block's first child; no block of
          /f or /h is zeros, so a read of one is never taken for a hole's)
  /a      one block: f1, prog, k1, k2, k3          /m (empty), /b (stay), /p (x, c/y)
  /sl     a slow link (100 bytes) to /mnt/b/stay  /big: blocks 0..11 exactly full (192 names, then one of block 0's
          removed: 191 names and room in block 0), `t` alone in logical block 12, behind the single indirect block

A second disk (vdb, 16 MiB ext2) holds /fill, 8 MiB. Each boot runs `/bin/meta <boot>` (metaread.c) from
/etc/pax-run, at 1 and 4 processors (tools/qemu-run's PAX_SMP), and QEMU's blkdebug fails every read of the named
sectors with EIO:

  dir     /dev/vda read-write; a's and m's directory blocks fail from the start.
  map     read-write; big's and f's single indirect blocks and sl's block fail from the start.
  cut     read-write; the first child of h's double indirect block fails from the start.
  gd      vda read-only, vdb at /mnt2; the group descriptor block fails once the rule is switched on: blkdebug's
          state moves from 1 to 2 at the disk's first write, which is the probe's write of the disk's last 4 KiB
          block (a read-only volume writes nothing). The probe opens /mnt/f, /mnt and /mnt/prog first, then reads
          all of /mnt2/fill so the cache gives vda's blocks back, then asks again.
  itable  as gd; /f's inode table block (root's and prog's too).
  cwd     as gd; /p's directory block; the working directory /mnt/p/c taken first.
  ctl-s   dir's, map's and cut's calls on a volume that reads, read-write: the answers a readable volume gives.
  ctl-l   gd's and cwd's calls with the switch and the eviction but no failing rule.

Every row's want is what pax#926's fix answers. A row prints `PASS <row> got=<...>` or `FAIL <row> got=<...>
want=<...>` at column 0; a value recorded and not judged prints `NOTE <row> got=<...>`. Per boot: its calls, then
`<P>-line` (one `ext2: vda: an I/O error reading block N`, N the boot's first failing block; none in a control),
`<P>-trace` (every failed request in QEMU's virtio-blk trace a read of the boot's sectors, at least one; none in a
control; in a late boot the only write the tail block's, before any failure), `<P>-end` (`META DONE`, the halt, no
PANIC, no call left unanswered for SILENCE s), and the image after the halt (debugfs names and sizes; ext2
`e2fsck -fn` exit 0 with no question answered no; ext3 a copy through `e2fsck -fy`, then `-fn` exit 0).
The pinned e2fsck (1.47.0) does not report a second entry of one name in a directory without dir_index (big's
second `t`, measured on the red head's image), so M-img-t's debugfs listing judges that, not M-fsck.
Rows are named META-<fs>-<cpus>-<check> (META-<fs>-<cpus>-<control>.<check> in a control). Last line:
`metaread: <n> rows, <k> failed, <m> noted`. Exit 0 when every row passed, 1 otherwise, 2 on a usage or tool error.
"""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import socket
import struct
import subprocess
import sys
import time
qmp_greeting = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/qmp_greeting.py'))['greeting']

ROOT = Path(__file__).resolve().parents[2]
BLK = 4096
FS_BLOCKS, IMG_BLOCKS = 16128, 16384
TAIL = IMG_BLOCKS - 1  # the disk's last 4 KiB block, no part of the file system
F_BLOCKS, H_BLOCKS = 800, 1100
F_SIZE, H_SIZE = F_BLOCKS * BLK, H_BLOCKS * BLK
SL_TARGET = "/mnt/b" + "/." * 44 + "//stay"
FILL = 8 * 1024 * 1024
CAP = 300.0      # a boot's whole limit
SILENCE = 60.0   # seconds with no serial output after a META line before the boot counts as hung
ENOENT, EIO, ENOEXEC, EEXIST, EINVAL, EROFS, ENOTEMPTY = 2, 5, 8, 17, 22, 30, 39
MADE = 1700000000  # every time in the image but /f's access time, which is 100 s later
FSES, CPUS = ("ext2", "ext3"), (1, 4)
# The row set a tier runs (tests/mpx6-ext2's --rows, CI's PAX_EXT2_ROWS): the pr tier (read) both file systems at one
# processor; the full and all tiers (all) everything. Each set's boots and rows are counted by `plan` and said first.
SETS = {"read": ("pr", (1,)), "all": ("all", (1, 4))}
BOOTS = ("dir", "map", "cut", "gd", "itable", "cwd", "ctl-s", "ctl-l")
LATE = ("gd", "itable", "cwd", "ctl-l")
PREFIX = {"dir": "D", "map": "M", "cut": "K", "gd": "G", "itable": "I", "cwd": "C"}
UUID = {"ext2": "09260926-0926-4926-8926-000000000926", "ext3": "09260926-0926-4926-8926-000000003926",
        "fill": "09260926-0926-4926-8926-0000000f1111"}
BIG_FULL = ["b%03d" % i + "x" * 244 for i in range(15)] + ["c000" + "x" * 220] + \
    ["b%03d" % i + "x" * 244 for i in range(15, 191)]
BIG_GONE = BIG_FULL[7]  # removed from block 0 after `t` is made: room there
BIG_NAMES = len(BIG_FULL) - 1  # 191
ROOT_NAMES = ("lost+found", "f", "prog", "g", "g2", "h", "a", "m", "b", "sl", "p", "big")


def f_byte(k):
    """/f's block k's byte (metaread.c's pattern_ok holds the same): never 0, so no block reads like a hole."""
    return k % 255 + 1


def h_byte(k):
    return (7 * k + 3) % 255 + 1


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout[-400:]}\n{r.stderr[-400:]}")
    return r.stdout + r.stderr


def debugfs(img, request):
    return run(["debugfs", "-R", request, img])


# --- parsers (each held by the selftest) ------------------------------------------------------------------------

def norm(text):
    """Serial text without terminal escapes or carriage returns (tools/lib.sh's serial_norm)."""
    text = re.sub(r"\x1b\[[0-9;?=<>]*[A-Za-z]", "", text)
    text = re.sub(r"\x1b[()][A-Za-z0-9]", "", text)
    text = re.sub(r"\x1b[c78DEHM=>]", "", text)
    return text.replace("\r", "")


def answers(text):
    """The probe's lines: ({check: (rc, errno)}, {check-what: value}, {check: path})."""
    a = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r"^META (\S+) rc=(-?\d+) errno=(\d+)\s*$", text, re.M)}
    f = {m[1]: int(m[2]) for m in re.finditer(r"^META (\S+?)=(-?\d+)\s*$", text, re.M)}
    p = {m[1]: m[2] for m in re.finditer(r"^META (\S+)-path=(.*?)\s*$", text, re.M)}
    return a, f, p


def hung(text):
    """None when the probe finished (`META DONE`), else the last META line before the silence."""
    if re.search(r"^META DONE\s*$", text, re.M):
        return None
    lines = re.findall(r"^META .*$", text, re.M)
    return lines[-1] if lines else "(no META line)"


def io_lines(text):
    """The blocks ext2's I/O-error line names, in order."""
    return [int(m[1]) for m in re.finditer(r"ext2: vda: an I/O error reading block (\d+)", text)]


def trace_requests(path):
    """QEMU's virtio-blk trace: (every failed request, every write request), each (kind, sector, count, order)."""
    pend, bad, writes = {}, [], []
    rw = re.compile(r"virtio_blk_handle_(write|read) vdev (\S+) req (\S+) sector (\d+) nsectors (\d+)")
    done = re.compile(r"virtio_blk_req_complete vdev (\S+) req (\S+) status (\d+)")
    for n, line in enumerate(Path(path).read_text(errors="replace").splitlines()):
        m = rw.search(line)
        if m:
            pend[(m[2], m[3])] = (m[1], int(m[4]), int(m[5]))
            if m[1] == "write":
                writes.append((m[1], int(m[4]), int(m[5]), n))
            continue
        m = done.search(line)
        if m:
            kind, sector, count = pend.pop((m[1], m[2]), ("flush", 0, 0))
            if int(m[3]) != 0:
                bad.append((kind, sector, count, n))
    return bad, writes


def ls_p(text):
    """debugfs `ls -p`: {name: inode}, or None when the directory is not there."""
    if re.search(r"File not found|not a directory", text):
        return None
    return {m[2]: int(m[1]) for m in re.finditer(r"^/(\d+)/\d+/\d+/\d+/(.*)/\d*/\s*$", text, re.M)}


def stat_size(text):
    m = re.search(r"\bSize: (\d+)", text)
    return int(m[1]) if m else None


def stat_blocks(text):
    """debugfs `stat`'s BLOCKS: (the single indirect block, the double indirect block, its first child)."""
    ind = re.search(r"\(IND\):(\d+)", text)
    dind = re.search(r"\(DIND\):(\d+),\s*\(IND\):(\d+)", text)
    return (int(ind[1]) if ind else None, int(dind[1]) if dind else None, int(dind[2]) if dind else None)


def stat_times(text):
    """debugfs `stat`'s times in seconds: (access, modification, change), None for one that is not there."""
    found = [re.search(rf"^ *{k}time: 0x([0-9a-f]+)", text, re.M) for k in "amc"]
    return tuple(int(m[1], 16) if m else None for m in found)


def imap(text):
    """debugfs `imap`: (the inode, its inode table block)."""
    i = re.search(r"Inode (\d+) is part of block group", text)
    b = re.search(r"located at block (\d+), offset", text)
    return (int(i[1]) if i else None, int(b[1]) if b else None)


def gd_blocks(text):
    """dumpe2fs: the primary group descriptors' blocks (first, last)."""
    m = re.search(r"Primary superblock at 0, Group descriptors at (\d+)-(\d+)", text)
    return (int(m[1]), int(m[2])) if m else None


def bmap_block(text):
    m = re.search(r"^(\d+)\s*$", text, re.M)
    return int(m[1]) if m else None


def dirsearch_block(text):
    m = re.search(r"Entry found at logical block (\d+), phys (\d+)", text)
    return (int(m[1]), int(m[2])) if m else None


def dir_entries(block):
    """A directory block's entries: [(offset, rec_len, name, room)], room = rec_len less what its name needs."""
    out, o = [], 0
    while o + 8 <= len(block):
        ino, rl, nl, _ft = struct.unpack_from("<IHBB", block, o)
        if rl < 8 or o + rl > len(block):
            raise RuntimeError(f"a directory record's length {rl} at {o}")
        need = (8 + nl + 3) & ~3 if ino else 0
        out.append((o, rl, block[o + 8:o + 8 + nl].decode(errors="replace") if ino else None, rl - need))
        o += rl
    return out


def fsck_questions(text):
    """The questions e2fsck -n answered no to, each with the problem it names (that line, or the one before)."""
    lines, out = text.splitlines(), []
    for i, line in enumerate(lines):
        if re.search(r"\?[ \t]+no[ \t]*$", line):
            what = line if re.sub(r"\S+\?[ \t]+no[ \t]*$", "", line).strip() else ""
            j = i - 1
            while not what.strip() and j >= 0:
                what = lines[j]
                j -= 1
            out.append(what.strip())
    return out


LEAKS = (r"i_blocks is \d+, should be \d+", r"Block bitmap differences", r"Free blocks count wrong")


def leak_only(questions):
    """Whether every question is a leaked block's (a bitmap, a count, an inode's i_blocks) and a bitmap is one."""
    return bool(questions) and all(any(re.search(p, q) for p in LEAKS) for q in questions) and \
        any("Block bitmap differences" in q for q in questions)


# --- the wants -------------------------------------------------------------------------------------------------

def eq(rc, err=0):
    return ("call", lambda a, f, p, c: a.get(c) == (rc, err), f"rc={rc} errno={err}")


def fd_ok():
    return ("call", lambda a, f, p, c: a.get(c) is not None and a[c][0] >= 0, "rc>=0")


def path_is(text):
    return ("call", lambda a, f, p, c: a.get(c, (-1, 0))[0] > 0 and p.get(c) == text, f"path={text}")


def facts(rc, err, **want):
    def test(a, f, p, c):
        return a.get(c) == (rc, err) and all(f.get(f"{c}-{k}") == v for k, v in want.items())
    return ("call", test, " ".join([f"rc={rc} errno={err}"] + [f"{k}={v}" for k, v in want.items()]))


def size_is(n):
    return ("fact", lambda a, f, p, c: f.get(f"{c}-size") == n, f"size={n}")


def ran(status=0):
    return ("call", lambda a, f, p, c: a.get(c) == (0, 0) and f.get(f"{c}-status") == status,
            f"rc=0 errno=0 status={status}")


def own_facts(f, c):
    """Check c's own facts, {what: value}: `<c>-<what>` with no further `-`, so a longer check's (K-hole-deep's
    beside K-hole's) are never taken for its."""
    return {k[len(c) + 1:]: v for k, v in sorted(f.items()) if k.startswith(c + "-") and "-" not in k[len(c) + 1:]}


def got_of(kind, a, f, p, c):
    """The row's observed value, said the way its want is (a noted row: its answer, else its facts)."""
    if kind == "fact" or (kind == "noted" and c not in a):
        return " ".join(f"{k}={v}" for k, v in own_facts(f, c).items()) or "none"
    if c not in a:
        return "no answer"
    s = f"rc={a[c][0]} errno={a[c][1]}"
    more = [f"{k}={v}" for k, v in own_facts(f, c).items()]
    if c in p:
        more.append(f"path={p[c]}")
    return " ".join([s] + more)


def calls(boot, fs):
    """[(check, want or None for noted)]: the probe's calls a boot judges, as the fix answers them."""
    e3 = fs == "ext3"
    if boot == "dir":
        rows = [(c, eq(-1, EIO)) for c in ("D-stat", "D-open", "D-access", "D-readlink", "D-exec")]
        rows += [("D-getdents", facts(-1, EIO, names=0, dots=2)), ("D-chdir", eq(0)), ("D-relopen", eq(-1, EIO)),
                 ("D-getcwd", path_is("/mnt/a")), ("D-chdir-root", eq(0))]
        rows += [(c, eq(-1, EIO)) for c in ("D-unlink", "D-rename-src", "D-link-src", "D-excl-old", "D-mkdir-old",
                                             "D-excl-new", "D-link-into", "D-rename-into", "D-symlink-into")]
        rows += [("D-rename-dir", eq(-1, EROFS if e3 else EIO)), ("D-rmdir", eq(-1, EROFS if e3 else EIO))]
        return rows
    if boot == "map":
        return [("M-stat-t", eq(-1, EIO)), ("M-getdents", facts(-1, EIO, names=BIG_NAMES, dots=2, seen=0)),
                ("M-excl-t", eq(-1, EIO)), ("M-excl-n", eq(-1, EIO)), ("M-pread-0", facts(BLK, 0, ok=1, zeros=0)),
                ("M-pread-ind", eq(-1, EIO)), ("M-seqread", facts(-1, EIO, total=12 * BLK)),
                ("M-punch", eq(-1, EROFS if e3 else EIO)), ("M-ftruncate", eq(-1, EROFS if e3 else EIO)),
                ("M-size-after", size_is(F_SIZE)), ("M-readlink-sl", eq(-1, EIO)), ("M-stat-sl", eq(-1, EIO)),
                ("M-lstat-sl", facts(0, 0, size=len(SL_TARGET)))]
    if boot == "cut":
        rows = [("K-ftruncate", eq(-1, EIO)), ("K-size", size_is(H_SIZE)), ("K-head", facts(2 * BLK, 0, ok=1, zeros=0))]
        hole = (facts(BLK, 0, zeros=1), facts(BLK, 0, zeros=1))
        rows += [("K-hole", None if e3 else hole[0]), ("K-hole-deep", None if e3 else hole[1])]
        return rows
    if boot in ("gd", "itable"):
        x = PREFIX[boot]
        return [(f"{x}-pread-far", eq(-1, EIO)), (f"{x}-pread-0", eq(-1, EIO)), (f"{x}-stat", eq(-1, EIO)),
                (f"{x}-getdents", facts(-1, EIO, names=0, dots=2)), (f"{x}-fexec", eq(-1, EIO)), (f"{x}-fstat", None)]
    if boot == "cwd":
        return [("C-getcwd", eq(-1, EIO)), ("C-dotdot", eq(-1, EIO)), ("C-open-y", facts_open_y()),
                ("C-chdir-root", eq(0)), ("C-getcwd-root", path_is("/"))]
    if boot == "ctl-s":
        rows = [("D-stat", eq(0)), ("D-open", fd_ok()), ("D-access", eq(0)), ("D-readlink", eq(-1, EINVAL)),
                ("D-exec", ran()), ("D-getdents", facts(0, 0, names=5, dots=2)), ("D-chdir", eq(0)),
                ("D-relopen", fd_ok()), ("D-getcwd", path_is("/mnt/a")), ("D-chdir-root", eq(0)),
                ("D-absent", eq(-1, ENOENT)), ("D-unlink", eq(0)), ("D-rename-src", eq(0)), ("D-link-src", eq(0)),
                ("D-excl-old", eq(-1, EEXIST)), ("D-mkdir-old", eq(-1, EEXIST)), ("D-excl-new", fd_ok()),
                ("D-link-into", eq(0)), ("D-rename-into", eq(0)), ("D-symlink-into", eq(0)),
                ("D-rename-dir", eq(0)), ("D-rmdir", eq(-1, ENOTEMPTY))]
        rows += [("M-stat-t", eq(0)), ("M-getdents", facts(0, 0, names=BIG_NAMES + 1, dots=2, seen=1)),
                 ("M-excl-t", eq(-1, EEXIST)), ("M-excl-n", fd_ok()), ("M-pread-0", facts(BLK, 0, ok=1, zeros=0)),
                 ("M-pread-ind", facts(BLK, 0, ok=1, zeros=0)), ("M-seqread", facts(0, 0, total=F_SIZE)),
                 ("M-punch", eq(0)), ("M-ftruncate", eq(0)), ("M-size-after", size_is(2 * BLK)),
                 ("M-readlink-sl", facts(len(SL_TARGET), 0, match=1)), ("M-stat-sl", eq(0)),
                 ("M-lstat-sl", facts(0, 0, size=len(SL_TARGET)))]
        rows += [("K-ftruncate", eq(0)), ("K-size", size_is(2 * BLK)), ("K-head", facts(2 * BLK, 0, ok=1, zeros=0)),
                 ("K-hole", eq(0)), ("K-hole-deep", eq(0))]
        return rows
    if boot == "ctl-l":
        return [("L-pread-far", facts(BLK, 0, ok=1, zeros=0)), ("L-pread-0", facts(BLK, 0, ok=1, zeros=0)),
                ("L-stat", eq(0)), ("L-getdents", facts(0, 0, names=len(ROOT_NAMES), dots=2, seen=1)),
                ("L-fexec", ran()), ("L-fstat", size_is(F_SIZE)), ("L-getcwd", path_is("/mnt/p/c")),
                ("L-dotdot", fd_ok()), ("L-open-y", facts_open_y()), ("L-chdir-root", eq(0)),
                ("L-getcwd-root", path_is("/"))]
    raise KeyError(boot)


def facts_open_y():
    return ("call", lambda a, f, p, c: a.get(c, (-1, 0))[0] >= 0 and f.get(f"{c}-ok") == 1, "rc>=0 ok=1")


def late_pre(boot):
    """The answers a late boot needs before its switch (judged in its <P>-flip row with the switch and eviction)."""
    want = {}
    if boot in ("gd", "itable", "ctl-l"):
        want.update({"pre-open": "fd", "pre-dir": "fd", "pre-prog": "fd", "pre-read": (BLK, 0)})
    if boot in ("cwd", "ctl-l"):
        want.update({"pre-chdir": (0, 0), "pre-x": "fd"})
    return want


def image_checks(boot, fs):
    """[(row suffix, kind)] judged on the image after the halt."""
    if boot == "dir":
        return [("D-img-a", "a"), ("D-img-m", "m"), ("D-fsck", "fsck")]
    if boot == "map":
        return [("M-img-t", "t"), ("M-img-f", "f"), ("M-fsck", "fsck")]
    if boot == "cut":
        return [("K-fsck", "leaks" if fs == "ext2" else None)]
    if boot == "ctl-s":
        return [("img-a", "ctl-a"), ("img-m", "ctl-m"), ("img-t", "ctl-t"), ("img-f", "ctl-f"), ("fsck", "fsck")]
    return []


def tag(boot, what):
    """A boot's own row: `<P>-line` for a failing boot, `line` in a control (named after its boot already)."""
    return f"{PREFIX[boot]}-{what}" if boot in PREFIX else what


def row_names(boot, fs):
    """Every judged row's check name a boot prints, in order (the selftest and the kits count them)."""
    names = [c for c, w in calls(boot, fs) if w is not None]
    names += [n for n, k in image_checks(boot, fs) if k is not None]
    if boot in LATE:
        names.append(tag(boot, "flip"))
    names += [tag(boot, "line"), tag(boot, "trace"), tag(boot, "end")]
    return names


# --- the boot ---------------------------------------------------------------------------------------------------

def plan(fses, cpus, boots):
    """(boots, judged rows, noted rows) a run of these file systems, processor counts and boots makes."""
    judged = sum(len(row_names(b, fs)) for fs in fses for b in boots) * len(cpus)
    noted = sum(sum(1 for _c, w in calls(b, fs) if w is None) + sum(1 for _n, k in image_checks(b, fs) if k is None)
                for fs in fses for b in boots) * len(cpus)
    return len(fses) * len(cpus) * len(boots), judged, noted


def blkdebug_config(sectors, late, switch):
    """blkdebug's rules: each sector failing every read (in state 2 only, for a late boot); the switch, state 1 to 2
    at the disk's first write, when `switch`."""
    out = ""
    if switch:
        out += '[set-state]\nevent = "write_aio"\nstate = "1"\nnew_state = "2"\n\n'
    for s in sectors:
        out += '[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\n'
        out += f'sector = "{s}"\nonce = "off"\nimmediately = "off"\n'
        if late:
            out += 'state = "2"\n'
        out += "\n"
    return out


class Runner:
    def __init__(self, a):
        self.a = a
        self.out = a.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.failed = self.rows = self.noted = 0
        d = ROOT / "tests/mpx6-ext2.d"
        self.probe, self.hello = self.out / "meta", self.out / "hello"
        for src, dst in ((d / "metaread.c", self.probe), (d / "spin-hello.c", self.hello)):
            run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror", src, "-o", dst])
        self.fses = a.fs.split(",")
        self.images, self.layout = {}, {}
        for fs in self.fses:
            self.images[fs], self.layout[fs] = self.fixture(fs)
        self.fill = self.fill_disk()

    # the fixture --------------------------------------------------------------------------------------------------
    def seed(self, d):
        d.mkdir()
        (d / "f").write_bytes(b"".join(bytes([f_byte(k)]) * BLK for k in range(F_BLOCKS)))
        (d / "h").write_bytes(b"".join(bytes([h_byte(k)]) * BLK for k in range(H_BLOCKS)))
        for n in ("g", "g2", "f1", "k", "stay", "x", "y"):
            (d / n).write_text(n + "\n")
        (d / "empty").write_bytes(b"")
        shutil.copy(self.hello, d / "prog")
        for n in os.listdir(d):
            os.chmod(d / n, 0o755 if n == "prog" else 0o644)

    def commands(self, s):
        c = ["cd /"] + [f"write {s}/{n} {n}" for n in ("f", "prog", "g", "g2", "h")]
        c += [f"set_inode_field f atime @{MADE + 100}"]
        c += ["mkdir a", "cd /a", f"write {s}/f1 f1", f"write {s}/prog prog", f"write {s}/k k1", f"write {s}/k k2",
              f"write {s}/k k3", "cd /", "mkdir m", "mkdir b", "cd /b", f"write {s}/stay stay", "cd /",
              f"symlink sl {SL_TARGET}", "mkdir p", "cd /p", f"write {s}/x x", "mkdir c", "cd /p/c",
              f"write {s}/y y", "cd /", "mkdir big", "cd /big"]
        c += [f"write {s}/empty {n}" for n in BIG_FULL] + [f"write {s}/empty t", f"rm {BIG_GONE}", "cd /"]
        return "\n".join(c) + "\n"

    def fixture(self, fs):
        w = self.out / f"fixture-{fs}"
        w.mkdir()
        self.seed(w / "seed")
        img = w / "disk.img"
        with img.open("wb") as f:
            f.truncate(FS_BLOCKS * BLK)  # the file system's size; the disk grows past it below
        env = dict(os.environ, SOURCE_DATE_EPOCH=str(MADE), E2FSPROGS_FAKE_TIME=str(MADE))
        run(["mke2fs", "-q", "-F", "-t", fs, "-b", "4096", "-I", "256", "-N", "1024", "-O", "^dir_index",
             "-U", UUID[fs], "-E", "nodiscard", img], env=env)
        (w / "cmds").write_text(self.commands(w / "seed"))
        (w / "debugfs-write.txt").write_text(run(["debugfs", "-w", "-f", w / "cmds", img], env=env))
        with img.open("r+b") as f:
            f.truncate(IMG_BLOCKS * BLK)  # the last 256 blocks: no part of the file system
        lay = self.read_layout(img, w)
        (w / "layout.json").write_text(json.dumps(lay, indent=1, sort_keys=True))
        return img, lay

    def read_layout(self, img, w):
        """Every layout fact the rows rely on, each read back; a fact that does not hold stops the run."""
        lay, why = {}, []
        dump = run(["dumpe2fs", img])
        gd = gd_blocks(dump)
        lay["gd"] = gd[0] if gd else None
        if gd != (1, 1):
            why.append(f"group descriptors at {gd}, not block 1 alone")
        count = re.search(r"^Block count:\s+(\d+)", dump, re.M)
        if not count or int(count[1]) != FS_BLOCKS or img.stat().st_size != IMG_BLOCKS * BLK:
            why.append(f"the file system is {count[1] if count else None} blocks of a {img.stat().st_size}-byte disk")
        for name in ("f", "prog", "<2>"):
            ino, blk = imap(debugfs(img, f"imap {name if name.startswith('<') else '/' + name}"))
            lay[f"ino-{name}"], lay[f"itable-{name}"] = ino, blk
        if lay["ino-f"] != 12 or lay["ino-prog"] != 13 or not (lay["itable-f"] == lay["itable-prog"] == lay["itable-<2>"]):
            why.append(f"f, prog and root not in one inode table block: {lay}")
        for d in ("a", "m", "p", "sl"):
            lay[f"blk-{d}"] = bmap_block(debugfs(img, f"bmap /{d} 0"))
            if not lay[f"blk-{d}"]:
                why.append(f"no block 0 for /{d}")
        f_ind, _x, _y = stat_blocks(debugfs(img, "stat /f"))
        big_ind, _x, _y = stat_blocks(debugfs(img, "stat /big"))
        _i, h_dind, h_child = stat_blocks(debugfs(img, "stat /h"))
        lay.update({"ind-f": f_ind, "ind-big": big_ind, "dind-h": h_dind, "child-h": h_child})
        if None in (f_ind, big_ind, h_dind, h_child):
            why.append(f"indirect blocks not found: f {f_ind}, big {big_ind}, h {h_dind}/{h_child}")
        else:
            with img.open("rb") as f:
                f.seek(h_dind * BLK)
                first = struct.unpack("<I", f.read(4))[0]
            if first != h_child:
                why.append(f"h's double indirect block's first pointer {first}, not {h_child}")
        ds = dirsearch_block(debugfs(img, "dirsearch /big t"))
        if not ds or ds[0] != 12:
            why.append(f"/big/t at {ds}, not logical block 12")
        if stat_size(debugfs(img, "stat /big")) != 13 * BLK:
            why.append("/big is not 13 blocks")
        names, room0 = 0, 0
        with img.open("rb") as f:
            for lb in range(13):
                phys = bmap_block(debugfs(img, f"bmap /big {lb}"))
                f.seek(phys * BLK)
                ents = dir_entries(f.read(BLK))
                named = [e for e in ents if e[2] is not None and e[2] not in (".", "..")]
                if lb < 12:
                    names += len(named)
                    if lb == 0:
                        room0 = max(e[3] for e in ents)
                elif [e[2] for e in named] != ["t"]:
                    why.append(f"/big's block 12 holds {[e[2] for e in named]}, not t alone")
        lay["big-names"], lay["big-room0"] = names, room0
        if names != BIG_NAMES or room0 < 12:
            why.append(f"/big's blocks 0..11: {names} names, room {room0} in block 0")
        if stat_size(debugfs(img, "stat /f")) != F_SIZE or stat_size(debugfs(img, "stat /h")) != H_SIZE:
            why.append("/f or /h is not its size")
        lay["times-f"] = stat_times(debugfs(img, "stat /f"))
        if lay["times-f"] != (MADE + 100, MADE, MADE):
            why.append(f"/f's access, modification and change times are {lay['times-f']}: a read would owe an access time")
        if len(debugfs(img, "stat /sl")) and stat_size(debugfs(img, "stat /sl")) != len(SL_TARGET):
            why.append("/sl's size is not its target's")
        top = ls_p(debugfs(img, "ls -p /"))
        if top is None or sorted(n for n in top if n not in (".", "..")) != sorted(ROOT_NAMES):
            why.append(f"/ holds {sorted(top or [])}")
        r = process(["e2fsck", "-fn", img], capture_output=True, text=True)
        (w / "fsck-made.txt").write_text(f"exit {r.returncode}\n{r.stdout}{r.stderr}")
        if r.returncode != 0 or fsck_questions(r.stdout + r.stderr):
            why.append(f"the fixture as made is not clean (e2fsck -fn exit {r.returncode})")
        if why:
            (w / "layout-refused.txt").write_text("\n".join(why) + "\n")
            raise RuntimeError("the fixture's layout: " + "; ".join(why))
        return lay

    def fill_disk(self):
        w = self.out / "fixture-fill"
        (w / "seed").mkdir(parents=True)
        (w / "seed" / "fill").write_bytes(bytes(range(256)) * (FILL // 256))
        img = w / "fill.img"
        with img.open("wb") as f:
            f.truncate(16 * 1024 * 1024)
        run(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-O", "^dir_index", "-U", UUID["fill"], "-E",
             "nodiscard", "-d", w / "seed", img])
        return img

    def sectors(self, boot, fs):
        """(the boot's failing sectors, in the order its calls meet them: the first is its line's block)."""
        L = self.layout[fs]
        keys = {"dir": ("blk-a", "blk-m"), "map": ("ind-big", "ind-f", "blk-sl"), "cut": ("child-h",), "gd": ("gd",),
                "itable": ("itable-f",), "cwd": ("blk-p",)}.get(boot, ())
        return [L[k] for k in keys]

    # one boot -------------------------------------------------------------------------------------------------------
    def registers(self, sock):
        reply = None
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(5)
                s.connect(str(sock))
                with s.makefile("rw") as f:
                    qmp_greeting(f, s)
                    for cmd in ({"execute": "qmp_capabilities"},
                                {"execute": "human-monitor-command", "arguments": {"command-line": "info registers"}}):
                        f.write(json.dumps(cmd) + "\n")
                        f.flush()
                        while True:
                            reply = json.loads(f.readline())
                            if "return" in reply or "error" in reply:
                                break
        except (OSError, ValueError, RuntimeError) as e:
            return f"registers unread: {e}"
        ret = reply.get("return") if isinstance(reply, dict) else None
        ip = re.search(r"\b([RE]IP)=([0-9a-f]+)", ret if isinstance(ret, str) else "")
        return f"vCPU at {ip[1]} {ip[2]}" if ip else f"registers unread: {json.dumps(reply)[:200]}"

    def boot(self, fs, cpus, boot, work):
        work.mkdir(parents=True)
        late = boot in LATE
        disk, vdb = work / "vda.img", work / "vdb.img"
        shutil.copyfile(self.images[fs], disk)
        shutil.copyfile(self.fill, vdb)
        tab = f"/dev/vda /mnt {fs} {'ro' if late else 'defaults'} 0 0\n"
        if late:
            tab += "/dev/vdb /mnt2 ext2 ro 0 0\n"
        (work / "fstab").write_text(tab)
        (work / "pax-run").write_text(f"/bin/meta {boot}\n")
        archive = work / "initramfs.cpio"
        run([ROOT / "tools/mkinitramfs", archive, "/mnt/:755", "/mnt2/:755", "/tmp/:1777", f"/bin/meta={self.probe}:755",
             f"/etc/fstab={work / 'fstab'}:644", f"/etc/pax-run={work / 'pax-run'}:644"])
        iso = work / "boot.iso"
        run([ROOT / "tools/mkimage", "--conf", ROOT / "boot/limine-initramfs.conf", "--add", archive, "initramfs.cpio",
             self.a.kernel, iso])
        serial, qmp = work / "serial.txt", work / "qmp.sock"
        cmd = [str(ROOT / "tools/qemu-run"), "--accel", "auto", "--firmware", self.a.firmware, "--serial", str(serial),
               "--timeout", str(int(CAP) + 30), "--drive", str(disk), "--drive", str(vdb), str(iso), "--",
               "-m", "512M", "-qmp", f"unix:{qmp},server=on,wait=off",
               "-trace", "virtio_blk_handle_write", "-trace", "virtio_blk_handle_read",
               "-trace", "virtio_blk_req_complete", "-D", str(work / "requests.log")]
        sectors = [b * 8 for b in self.sectors(boot, fs)]
        if sectors or boot == "ctl-l":
            cfg = work / "blkdebug.cfg"
            cfg.write_text(blkdebug_config(sectors, late, late))
            cmd += ["-set", f"drive.d0.file=blkdebug:{cfg}:{disk}"]
        env = dict(os.environ, PAX_SMP=str(cpus))
        regs, text = None, ""
        with (work / "runner.txt").open("w") as output:
            p = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT, env=env)
            start = time.monotonic()
            seen, quiet_from = 0, time.monotonic()
            try:
                while p.poll() is None and time.monotonic() - start < CAP:
                    raw = serial.read_bytes() if serial.exists() else b""
                    if len(raw) != seen:
                        seen, quiet_from = len(raw), time.monotonic()
                    text = norm(raw.decode(errors="replace"))
                    if re.search(r"^META DONE\s*$", text, re.M) and re.search(r"^(halt|PANIC.*)\s*$", text, re.M):
                        break
                    if re.search(r"^PANIC", text, re.M):
                        break
                    if re.search(r"^META ", text, re.M) and time.monotonic() - quiet_from > SILENCE:
                        regs = self.registers(qmp)
                        break
                    time.sleep(0.2)
                text = norm(serial.read_bytes().decode(errors="replace")) if serial.exists() else ""
            finally:
                if p.poll() is None:
                    try:
                        QUIT(str(qmp), str(work / "qmp.log"))
                    except Exception:
                        p.terminate()
                try:
                    p.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=30)
        trace = trace_requests(work / "requests.log") if (work / "requests.log").exists() else ([], [])
        return text, trace, regs, disk, vdb

    # the image after the halt -----------------------------------------------------------------------------------------
    def fsck(self, fs, img, keep):
        """(clean, questions, text): ext2 `e2fsck -fn`; ext3 a copy through `-fy`, then `-fn`."""
        target = img
        text = ""
        if fs == "ext3":
            target = img.parent / "fsck-copy.img"
            shutil.copyfile(img, target)
            r = process(["e2fsck", "-fy", target], capture_output=True, text=True)
            text += f"e2fsck -fy exit {r.returncode}\n{r.stdout}{r.stderr}"
        r = process(["e2fsck", "-fn", target], capture_output=True, text=True)
        text += f"e2fsck -fn exit {r.returncode}\n{r.stdout}{r.stderr}"
        keep.write_text(text)
        q = fsck_questions(r.stdout + r.stderr)
        if target != img:
            target.unlink()
        return r.returncode == 0 and not q, q, f"exit {r.returncode}, {len(q)} questions"

    def image_rows(self, fs, boot, img, work):
        """[(suffix, ok or None, got)] for the image after the halt."""
        out = []
        for suffix, kind in image_checks(boot, fs):
            if kind is None:
                clean, q, got = self.fsck(fs, img, work / "fsck.txt")
                out.append((suffix, None, got + (" " + " | ".join(q)[:200] if q else "")))
            elif kind == "fsck":
                clean, q, got = self.fsck(fs, img, work / "fsck.txt")
                out.append((suffix, clean, got))
            elif kind == "leaks":
                clean, q, got = self.fsck(fs, img, work / "fsck.txt")
                out.append((suffix, leak_only(q), got + " " + " | ".join(q)[:300]))
            elif kind in ("a", "ctl-a"):
                names = ls_p(debugfs(img, "ls -p /a"))
                have = None if names is None else sorted(n for n in names if n not in (".", ".."))
                want = sorted(["f1", "prog", "k1", "k2", "k3"]) if kind == "a" else \
                    sorted(["f1", "prog", "k3", "new", "l", "r", "s"])
                out.append((suffix, have == want, f"a={have}"))
            elif kind == "m":
                top, b = ls_p(debugfs(img, "ls -p /")), ls_p(debugfs(img, "ls -p /b"))
                m = ls_p(debugfs(img, "ls -p /m"))
                ok = top is not None and "m" in top and m is not None and m.get("..") == 2 and b is not None \
                    and "m2" not in b
                out.append((suffix, ok, f"m in /: {top is not None and 'm' in top}, m's ..: {(m or {}).get('..')}, "
                                        f"b: {sorted(n for n in (b or {}) if n not in ('.', '..'))}"))
            elif kind == "ctl-m":
                top, b = ls_p(debugfs(img, "ls -p /")), ls_p(debugfs(img, "ls -p /b"))
                m2 = ls_p(debugfs(img, "ls -p /b/m2"))
                ok = top is not None and "m" not in top and b is not None and "m2" in b and m2 is not None \
                    and m2.get("..") == (top or {}).get("b")
                out.append((suffix, ok, f"m2's ..: {(m2 or {}).get('..')}, b: {(top or {}).get('b')}"))
            elif kind in ("t", "ctl-t"):
                text = debugfs(img, "ls -p /big")
                names = [m[1] for m in re.finditer(r"^/\d+/\d+/\d+/\d+/(.*)/\d*/\s*$", text, re.M)]
                t, n = names.count("t"), names.count("n")
                want = (1, 0) if kind == "t" else (1, 1)
                out.append((suffix, (t, n) == want, f"t={t} n={n}"))
            elif kind in ("f", "ctl-f"):
                size = stat_size(debugfs(img, "stat /f"))
                out.append((suffix, size == (F_SIZE if kind == "f" else 2 * BLK), f"size={size}"))
        return out

    # the judges -------------------------------------------------------------------------------------------------------
    def row(self, name, ok, got, want=""):
        if ok is None:
            print(f"NOTE {name} got={got}", flush=True)
            self.noted += 1
            return
        self.rows += 1
        if ok:
            print(f"PASS {name} got={got}", flush=True)
        else:
            print(f"FAIL {name} got={got} want={want}", flush=True)
            self.failed += 1

    def judge(self, fs, cpus, boot, text, trace, regs, img, work):
        ctl = boot.startswith("ctl")
        name = (lambda c: f"META-{fs}-{cpus}-{boot}.{c}") if ctl else (lambda c: f"META-{fs}-{cpus}-{c}")
        a, f, paths = answers(text)
        for check, want in calls(boot, fs):
            if want is None:
                self.row(name(check), None, got_of("noted", a, f, paths, check))
                continue
            kind, test, wtext = want
            self.row(name(check), test(a, f, paths, check), got_of(kind, a, f, paths, check), wtext)
        if img is not None and (work / "serial.txt").exists():
            for suffix, ok, got in self.image_rows(fs, boot, img, work):
                self.row(name(suffix), ok, got, "as section 3 of the header says")
        if boot in LATE:
            why = []
            for c, w in late_pre(boot).items():
                if w == "fd":
                    if not (c in a and a[c][0] >= 0):
                        why.append(f"{c} {a.get(c)}")
                elif a.get(c) != w:
                    why.append(f"{c} {a.get(c)}")
            if a.get("flip") != (BLK, 0):
                why.append(f"flip {a.get('flip')}")
            if f.get("evict-total") != FILL or a.get("evict") != (0, 0):
                why.append(f"evict {f.get('evict-total')} {a.get('evict')}")
            self.row(name(tag(boot, "flip")), not why, " ".join(why) or "pre, flip and eviction answered",
                     "every pre-call answered, flip 4096, eviction 8 MiB")
        blocks = self.sectors(boot, fs)
        lines = io_lines(text)
        if ctl:
            self.row(name(tag(boot, "line")), not lines, f"lines={lines}", "no I/O error line")
        else:
            self.row(name(tag(boot, "line")), lines == [blocks[0]], f"lines={lines}", f"lines=[{blocks[0]}]")
        bad, writes = trace
        secs = [b * 8 for b in blocks]
        if ctl:
            ok = not bad and (boot != "ctl-l" or all(TAIL * 8 <= s and s + n <= IMG_BLOCKS * 8 for _k, s, n, _o in writes))
            self.row(name(tag(boot, "trace")), ok, f"failed={bad[:3]} writes={len(writes)}", "no failed request")
        else:
            ours = bool(bad) and all(k == "read" and any(s <= x < s + max(n, 1) for x in secs) for k, s, n, _o in bad)
            if boot in LATE and ours:
                tail = [o for _k, s, n, o in writes if TAIL * 8 <= s and s + n <= IMG_BLOCKS * 8]
                ours = len(tail) == len(writes) and len(tail) >= 1 and min(o for *_x, o in bad) > min(tail)
            self.row(name(tag(boot, "trace")), ours, f"failed={[(k, s, n) for k, s, n, _o in bad][:4]} writes={len(writes)}",
                     f"every failed request a read of {secs}" + (" after the tail block's write" if boot in LATE else ""))
        why = []
        h = hung(text)
        if h == "(no META line)":
            why.append("the probe never started" + (" (a PANIC)" if "PANIC" in text else ""))
        elif h is not None:
            why.append(f"hung after `{h}`" + (f" ({regs})" if regs else ""))
        if "PANIC" in text:
            why.append("a PANIC")
        if not re.search(r"^halt\s*$", text, re.M):
            why.append("no halt")
        self.row(name(tag(boot, "end")), not why, " | ".join(why) or "DONE, halt", "META DONE, the halt, no PANIC")

    def main(self):
        boots = self.a.boots.split(",") if self.a.boots else list(BOOTS)
        unknown = [b for b in boots if b not in BOOTS]
        if unknown:
            print("metaread: unknown boots " + ",".join(unknown), file=sys.stderr)
            return 2
        cpu_list = [int(c) for c in self.a.cpus.split(",")]
        nboots, want_rows, want_noted = plan(self.fses, cpu_list, boots)
        print(f"metaread: set {self.a.set_name}: {nboots} boots, {want_rows} rows expected, {want_noted} noted",
              flush=True)
        for fs in self.fses:
            for cpus in cpu_list:
                for boot in boots:
                    work = self.out / f"{fs}-{cpus}-{boot}"
                    try:
                        text, trace, regs, disk, vdb = self.boot(fs, cpus, boot, work)
                        self.judge(fs, cpus, boot, text, trace, regs, disk, work)
                        disk.unlink()
                        vdb.unlink()
                        for big in ("boot.iso", "initramfs.cpio"):
                            (work / big).unlink(missing_ok=True)
                    except Exception as exc:  # one boot's tool failure is its rows' FAIL, never a skip
                        for n in row_names(boot, fs):
                            ctl = boot.startswith("ctl")
                            self.row(f"META-{fs}-{cpus}-{boot}.{n}" if ctl else f"META-{fs}-{cpus}-{n}", False,
                                     "infrastructure: " + str(exc).splitlines()[0][:200], "the boot to run")
        print(f"metaread: {self.rows} rows, {self.failed} failed, {self.noted} noted", flush=True)
        if (self.rows, self.noted) != (want_rows, want_noted):
            print(f"FAIL META-set {self.a.set_name}: {self.rows} rows and {self.noted} noted, not the set's "
                  f"{want_rows} and {want_noted}", flush=True)
            return 1
        return 1 if self.failed else 0


QUIT = None


# --- the selftest ------------------------------------------------------------------------------------------------

def planted_dir(fs, e):
    """A dir boot's probe lines with every call's errno `e` (rc -1), as the fix answers when e is 5."""
    out = ["META dir start"]
    for c, _w in calls("dir", fs):
        if c == "D-getdents":
            out += [f"META {c}-names=0", f"META {c}-dots=2", f"META {c}-seen=0", f"META {c} rc=-1 errno={e}"]
        elif c in ("D-chdir", "D-chdir-root"):
            out.append(f"META {c} rc=0 errno=0")
        elif c == "D-getcwd":
            out += [f"META {c} rc=7 errno=0", f"META {c}-path=/mnt/a"]
        elif c in ("D-rename-dir", "D-rmdir"):
            out.append(f"META {c} rc=-1 errno={EROFS if fs == 'ext3' else e}")
        else:
            out.append(f"META {c} rc=-1 errno={e}")
    return "\n".join(out + ["META call sync", "META DONE", "halt"]) + "\n"


def selftest():
    bad = []
    a, f, p = answers(norm("\x1b[0mMETA D-stat rc=-1 errno=5\r\nMETA D-getdents-names=3\nMETA D-getcwd rc=7 errno=0\n"
                           "META D-getcwd-path=/mnt/a\n"))
    if a != {"D-stat": (-1, 5), "D-getcwd": (7, 0)} or f != {"D-getdents-names": 3} or p != {"D-getcwd": "/mnt/a"}:
        bad.append(f"answers: {a} {f} {p}")
    # a whole planted boot, judged as the fix answers it; then each kind of wrong answer
    class Probe(Runner):
        def __init__(self):
            self.failed = self.rows = self.noted = 0
            self.layout = {fs: {"blk-a": 300, "blk-m": 301} for fs in FSES}
            self.lines = []

        def row(self, name, ok, got, want=""):
            self.lines.append((name, ok, got))
            Runner.row(self, name, ok, got, want)

    import contextlib
    import io
    import tempfile
    for fs in FSES:
        for e, want_fail in ((EIO, 0), (ENOENT, None)):
            pr = Probe()
            text = planted_dir(fs, e) + "ext2: vda: an I/O error reading block 300 (said once)\n"
            with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
                pr.judge(fs, 1, "dir", text, ([("read", 2400, 8, 5)], []), None, None, Path(td))
            fails = [n for n, ok, _g in pr.lines if ok is False]
            if want_fail == 0 and fails:
                bad.append(f"a right {fs} dir boot judged wrong: {fails[:4]}")
            if want_fail is None:
                want = {f"META-{fs}-1-{c}" for c, _w in calls("dir", fs)} - \
                    {f"META-{fs}-1-{c}" for c in ("D-chdir", "D-chdir-root", "D-getcwd")}
                if fs == "ext3":
                    want -= {"META-ext3-1-D-rename-dir", "META-ext3-1-D-rmdir"}
                if set(fails) != want:
                    bad.append(f"ENOENT everywhere ({fs}): red {sorted(set(fails) ^ want)[:4]} differ from the calls")
    pr = Probe()
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        pr.judge("ext2", 1, "dir", "META dir start\nMETA call D-stat\n", ([], []), "vCPU at RIP ffff, IF 0", None, Path(td))
    end = [ok for n, ok, g in pr.lines if n.endswith("D-end")]
    if end != [False] or not any("hung" in g for n, ok, g in pr.lines if n.endswith("D-end")):
        bad.append("a hung boot not judged hung")
    pr = Probe()
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        pr.judge("ext2", 1, "dir", planted_dir("ext2", EIO), ([("read", 9000, 8, 5)], []), None, None, Path(td))
    if [ok for n, ok, g in pr.lines if n.endswith("D-trace")] != [False]:
        bad.append("a failed read of another block passed D-trace")
    if [ok for n, ok, g in pr.lines if n.endswith("D-line")] != [False]:
        bad.append("a missing I/O error line passed D-line")
    # the late trace: the tail block's write first, then the failure
    pr = Probe()
    pr.layout = {"ext2": {"gd": 1}}
    late = ("META gd start\nMETA pre-open rc=3 errno=0\nMETA pre-read rc=4096 errno=0\nMETA pre-dir rc=4 errno=0\n"
            "META pre-prog rc=5 errno=0\nMETA flip rc=4096 errno=0\nMETA evict-total=8388608\nMETA evict rc=0 errno=0\n"
            "META G-pread-far rc=-1 errno=5\nMETA G-pread-0 rc=-1 errno=5\nMETA G-stat rc=-1 errno=5\n"
            "META G-getdents-names=0\nMETA G-getdents-dots=2\nMETA G-getdents rc=-1 errno=5\n"
            "META G-fexec rc=-1 errno=5\nMETA G-fexec-status=127\nMETA G-fstat-size=0\nMETA DONE\nhalt\n"
            "ext2: vda: an I/O error reading block 1 (said once)\n")
    for writes, failed, want in (([("write", TAIL * 8, 8, 3)], [("read", 8, 8, 9)], True),
                                 ([("write", TAIL * 8, 8, 12)], [("read", 8, 8, 9)], False),
                                 ([("write", 100, 8, 1), ("write", TAIL * 8, 8, 3)], [("read", 8, 8, 9)], False)):
        pr.lines = []
        with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
            pr.judge("ext2", 1, "gd", late, (failed, writes), None, None, Path(td))
        t = [ok for n, ok, g in pr.lines if n.endswith("G-trace")]
        if t != [want]:
            bad.append(f"G-trace for writes {writes} failed {failed}: {t}, not {want}")
        if want and [n for n, ok, g in pr.lines if ok is False]:
            bad.append(f"a right gd boot judged wrong: {[n for n, ok, g in pr.lines if ok is False][:4]}")
    # parsers
    if ls_p("/2/40755/0/0/./4096/\n/2/40755/0/0/../4096/\n/12/100644/0/0/f/3276800/\n") != {".": 2, "..": 2, "f": 12}:
        bad.append("ls -p")
    if ls_p("/a: File not found by ext2_lookup\n") is not None:
        bad.append("ls -p of a missing directory")
    blocks = "BLOCKS:\n(0-11):1100-1111, (IND):1112, (12-1035):1113-2136, (DIND):2137, (IND):2138, (1036-1099):2139-2202\n"
    if stat_blocks(blocks) != (1112, 2137, 2138):
        bad.append(f"stat's blocks: {stat_blocks(blocks)}")
    if stat_times(" ctime: 0x6553f100:00000000 -- x\n atime: 0x6553f164:00000000 -- x\n mtime: 0x6553f100:00000000 -- x\n"
                  "crtime: 0x6553f1ff:00000000 -- x\n") != (MADE + 100, MADE, MADE) or stat_times("") != (None, None, None):
        bad.append("stat_times")
    if imap("Inode 12 is part of block group 0\n\tlocated at block 35, offset 0x0b00\n") != (12, 35):
        bad.append("imap")
    if gd_blocks("Group 0: (Blocks 0-16127)\n  Primary superblock at 0, Group descriptors at 1-1\n") != (1, 1):
        bad.append("dumpe2fs's descriptors")
    if dirsearch_block("Entry found at logical block 12, phys 5000, offset 0\n") != (12, 5000):
        bad.append("dirsearch")
    blk = struct.pack("<IHBB", 2, 12, 1, 2) + b".\0\0\0" + struct.pack("<IHBB", 2, 4084, 2, 2) + b"..\0\0"
    blk += b"\0" * (BLK - len(blk))
    ents = dir_entries(blk)
    if [e[2] for e in ents] != [".", ".."] or ents[1][3] != 4084 - 12:
        bad.append(f"dir_entries: {ents}")
    fsck = ("Pass 1: Checking inodes, blocks, and sizes\nInode 16, i_blocks is 8832, should be 8264.  Fix? no\n\n"
            "Pass 5: Checking group summary information\nBlock bitmap differences:  -(2137--2202)\nFix? no\n\n"
            "Free blocks count wrong for group #0 (100, counted=166).\nFix? no\n\n")
    q = fsck_questions(fsck)
    if len(q) != 3 or not leak_only(q):
        bad.append(f"fsck's leak questions: {q}")
    if leak_only(fsck_questions(fsck + "Entry 'x' in / (2) has deleted/unused inode 40.  Clear? no\n")):
        bad.append("a damaged entry passed as a leak")
    if leak_only([]):
        bad.append("no question passed as a leak")
    with tempfile.TemporaryDirectory() as td:
        t = Path(td) / "requests.log"
        t.write_text("virtio_blk_handle_read vdev 0xa req 0x1 sector 2400 nsectors 8\n"
                     "virtio_blk_req_complete vdev 0xa req 0x1 status 1\n"
                     f"virtio_blk_handle_write vdev 0xa req 0x2 sector {TAIL * 8} nsectors 8\n"
                     "virtio_blk_req_complete vdev 0xa req 0x2 status 0\n")
        if trace_requests(t) != ([("read", 2400, 8, 1)], [("write", TAIL * 8, 8, 2)]):
            bad.append(f"the trace: {trace_requests(t)}")
    cfg = blkdebug_config([8], True, True)
    if cfg.count("[set-state]") != 1 or 'state = "2"' not in cfg or 'sector = "8"' not in cfg or "once = \"off\"" not in cfg:
        bad.append("a late blkdebug config")
    if "[set-state]" in blkdebug_config([2400, 2408], False, False) or blkdebug_config([2400, 2408], False, False).count("[inject-error]") != 2:
        bad.append("a static blkdebug config")
    if len(SL_TARGET) != 100 or len(BIG_FULL) != 192 or len(BIG_FULL[0]) != 248 or len(BIG_FULL[15]) != 224 or BIG_NAMES != 191:
        bad.append("the fixture's names")
    probe = (ROOT / "tests/mpx6-ext2.d/metaread.c").read_text()
    if "(fh ? (7 * k + 3) % 255 + 1 : k % 255 + 1)" not in probe:
        bad.append("metaread.c's pattern is not f_byte's and h_byte's")
    if any(f_byte(k) == 0 for k in range(F_BLOCKS)) or any(h_byte(k) == 0 for k in range(H_BLOCKS)):
        bad.append("a block of /f or /h is zeros")
    # a read of /f's block 0 is its bytes, never a hole's (the first red return's twelve rows)
    a, f, p = answers("META M-pread-0 rc=4096 errno=0\nMETA M-pread-0-ok=1\nMETA M-pread-0-zeros=0\n")
    if not dict(calls("map", "ext2"))["M-pread-0"][1](a, f, p, "M-pread-0"):
        bad.append("a right read of /f's block 0 judged wrong")
    # a check's facts are its own: K-hole's never include K-hole-deep's; a noted fact shows its value
    a, f, p = answers("META K-hole rc=4096 errno=0\nMETA K-hole-zeros=1\nMETA K-hole-deep rc=4096 errno=0\n"
                      "META K-hole-deep-zeros=1\nMETA K-hole-deep-ok=0\nMETA G-fstat-size=0\n")
    if got_of("call", a, f, p, "K-hole") != "rc=4096 errno=0 zeros=1":
        bad.append("K-hole's got: " + got_of("call", a, f, p, "K-hole"))
    if got_of("noted", a, f, p, "G-fstat") != "size=0":
        bad.append("a noted fact's got: " + got_of("noted", a, f, p, "G-fstat"))
    if f'#define SL_TARGET "{SL_TARGET}"' not in probe:
        bad.append("metaread.c's SL_TARGET is not this file's")
    for c, want in (("F_SIZE", f"({F_BLOCKS}L * BLK)"), ("H_SIZE", f"({H_BLOCKS}L * BLK)"),
                    ("TAIL_OFF", f"({TAIL}L * BLK)")):
        if not re.search(rf"#define {c} +{re.escape(want)}", probe):
            bad.append(f"metaread.c's {c} is not {want}")
    # every check a boot judges is one the probe says: a literal name, or a late boot's "%s-<what>"
    for boot in BOOTS:
        for fs in FSES:
            for c, _w in calls(boot, fs):
                late = c[:2] in ("G-", "I-", "L-") or (c[:2] == "C-" and boot == "cwd")
                if (f'"%s-{c[2:]}"' if late else f'"{c}"') not in probe:
                    bad.append(f"{boot}: the probe never says {c}")
    # the tiers' sets: the pr tier (read) both file systems at one processor, the full and all tiers (all) every
    # boot at one and four (a full tier that ran pr's set is caught here, and by its count line)
    if SETS.get("read") != ("pr", (1,)) or SETS.get("all") != ("all", (1, 4)):
        bad.append(f"the sets: {SETS}")
    if plan(FSES, SETS["read"][1], BOOTS) != (16, 287, 7) or plan(FSES, SETS["all"][1], BOOTS) != (32, 574, 14):
        bad.append(f"the sets' counts: read {plan(FSES, SETS['read'][1], BOOTS)}, all {plan(FSES, SETS['all'][1], BOOTS)}")
    counts = {b: {fs: len(row_names(b, fs)) for fs in FSES} for b in BOOTS}
    return bad, counts


def main(argv):
    global QUIT
    QUIT = runpy.run_path(str(ROOT / "tests/mpx6-fsck.d/monitor.py"))["quit_qmp"]
    if argv[1:] == ["--selftest"]:
        bad, counts = selftest()
        for b in bad:
            print("metaread selftest: FAIL " + b)
        total = sum(n for b in counts.values() for n in b.values()) * len(CPUS)
        print("metaread selftest: rows a boot: " + ", ".join(f"{b} {counts[b]['ext2']}/{counts[b]['ext3']}" for b in BOOTS))
        print(f"metaread selftest: {'FAIL' if bad else 'ok'} ({total} rows at 1 and 4 processors, both file systems)")
        return 1 if bad else 0
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", type=Path, required=True)
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("--fs", default="ext2,ext3")
    p.add_argument("--rows", choices=tuple(SETS), default="all")
    p.add_argument("--cpus", help="processor counts, overriding --rows's set (a set named custom)")
    p.add_argument("--boots")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv[1:])
    if not args.kernel.is_file():
        print(f"metaread: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    args.set_name, set_cpus = SETS[args.rows]
    if args.cpus is None:
        args.cpus = ",".join(map(str, set_cpus))
    else:
        args.set_name = "custom"
    if any(fs not in FSES for fs in args.fs.split(",")) or any(c not in ("1", "4") for c in args.cpus.split(",")):
        print("metaread: --fs takes ext2,ext3 and --cpus 1,4", file=sys.stderr)
        return 2
    try:
        return Runner(args).main()
    except Exception as exc:
        print("FAIL META-infrastructure " + str(exc).splitlines()[0][:400], flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
