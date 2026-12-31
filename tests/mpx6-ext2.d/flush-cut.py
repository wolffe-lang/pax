#!/usr/bin/env python3
"""flush-cut.py: the flush-cut rows (FC): what one change on a journalled volume leaves at every durable point.

    flush-cut.py run REPO WORK [CASE...]   every case, or those named; exit 1 when a PAX row fails or a control
                                           does not hold, 2 when a tool or a guest did not run
    flush-cut.py volumes REPO WORK BASE... the volumes named made and checked, no guest
    flush-cut.py fault KERNEL_DIR stops   a copy of kernel/ changed for the rows run-stops-*
    flush-cut.py selftest                  the judge on states made up here, each planted fault seen

PAX mounts the volume from its fstab, as an installed system does, and writes back; the case named -written-through has the
option `sync`, each block awaited as it is written, and the kernel's `fstab:` line must say so.

A case is one volume, one short plan of system calls (tests/mpx6-ext2.d/xr-probe's language) and the two states
the plan may leave: the old one and the new one. The plan runs once in PAX and once in Linux, each on a fresh
copy behind tests/mpx6-install.d/flushdisk.py, a disk that keeps only what was flushed and records each FLUSH
(and each FUA write) as one epoch. The volume as it was plus the first k epochs is what a power cut right after
durable point k leaves, everything not flushed lost. No timer and no debugger picks the cuts: all of them are
taken, from the mount to the unmount.

Each cut disk is then copied twice. One copy is mounted read-only by PAX, the other by Linux: each replays the
journal its own way and reads the files back. After that `e2fsck -fn` reads the copy, with nothing repaired
before it. Each cut has one class:

  old      the state before the plan, whole
  new      the state after it, whole
  tail     (shrink) the old size, only the bytes between the new size and the end of its block read as zeros
  part     (shrink) the old size, whole blocks past the new size read as zeros
  short    (shrink) a size between the two, a whole number of blocks, every byte before it as it was (or, as in
           `tail`, zeros from the new size to the end of its block)
  other    anything else, said in cuts.tsv
  refused  the mount was refused; the guest's own line is in cuts.tsv

Linux writes first, and what Linux replays from its own cuts is the control: every call answered 0, the last cut
new, every e2fsck 0, no cut `part`, `other` or `refused`. A PAX row passes when every cut is old, new or, only where
the control shows it too, `tail` (both systems write a file's zeroed end in place before the commit that shortens
it); no cut goes back from new to old, the last one is new, every call answered 0 and every e2fsck exits 0. A cut
disk PAX has replayed is mounted by PAX once more, and that may change no byte of it.

Where the plan takes more than one transaction (`steps`), a cut may fall between two of them. This kernel puts nothing
on the volume's orphan list (LISTS): each step of a shrink stores the size it has reached, so `short` is a pass there,
its sizes only going down. A deleted file's space stays in use after a cut between the transaction that takes its name
away and the last one that frees it, until e2fsck runs. That can happen to a file freed in one step too (`apart`). Those
rows say KNOWN when that is all that is wrong: `nameless` reads e2fsck's own words, one deleted inode and its blocks marked
in use, and takes nothing else.

  never-lists  every cut disk PAX wrote names no orphan (s_last_orphan) in the superblock a replay would leave: its
               newest committed copy in the log, or the one in its place (`newest`). The same count on disks whose
               writer does use the list must find one in the log, and no `never-lists` passes before the reader has found the lists
               known to be there: those made by hand (FC-reader) and, where they are run, Linux's (open-*), which go first.
  lister       PAX_FC_LISTER names a kernel that puts files on the list. It writes the `steps` cases too, and this
               kernel reads its cuts: old or new, e2fsck clean, `ended` counting the files the mount finished. The first
               of its cuts that reads as new is mounted by PAX on the recording disk again, and each durable point of
               that mount is a second cut, replayed by both: `replayed-by=pax-again` and `linux-again`, all new.

Of each cut disk, before anything replays it, two marks are read as well: the journal superblock's s_start (not
zero: the log holds transactions) and needs_recovery in the superblock (ext4's Super Block and Journal documents).
`marks` counts the four pairs; a log in use without needs_recovery is a disk whose writer let the flag go too soon.

The cases:

  shrink-FS-SHAPE-TO   FS ext4 (an extent map) or ext3 (an indirect map); one truncate(2) of /f.
                       SHAPE plain: 64 blocks in one run. SHAPE wide: 100 blocks, each in a block group of its
                       own, as a file of some gigabytes is spread; the extent writer frees at most 48 groups a
                       step, so its truncation needs more than one step.
                       TO few: 5000 bytes, two blocks, the second partly used. TO zero: 0 bytes.
  grow-create          /d, a directory made by Linux with 56 names of 64 bytes, which fill its one block, gets
  grow-rename          a 57th by open(2) with O_CREAT, or by rename(2) from the root directory.
                       SHAPE spread: 256 pieces in 160 groups, 64 pieces (the most a step frees) in 40 of them, so
                       a transaction, which holds 64 groups, takes one step. SHAPE busy: 256 pieces in 8 groups, the
                       running transaction already at 119 of its 128 blocks, as on a machine at work.
                       SHAPE pair: 90 pieces in 90 groups, so the whole file goes in two steps that no one transaction
                       holds: the second frees the map's block, which the first has just changed.
  open-one, open-two   Linux deletes one file, or two, that a program holds open, syncs, and the power goes: Linux's
                       own list. Linux alone writes these; what PAX reads from them is judged.
  list-*               a list written by hand on a clean volume: `whole` (a file with blocks past its size) must be
                       ended; one that turns back, names a free inode, a reserved one or a directory with links is
                       refused by name, the disk as it was.
  unlink-wide          unlink(2) of the 100 blocks in 100 groups: the file whole, or no file and no space lost.
  unlink-soon          a small file, 12 pieces in 12 groups, loses its last block and is deleted at once, the running
                       transaction at 115 blocks before: its map's block, just changed, is committed by the deletion's
                       own admission. The file whole, or without its last block, or no file and no space lost.
  rmdir-linux          rmdir(2) of an empty directory made by Linux.
  link-full            symlink(2) with a target of 200 bytes, the running transaction already at 127 blocks.

  run-*                /f, 64 blocks, written longer by calls of many blocks, on a volume whose every free block holds bytes no file
                       has (OTHERS). `one`: 32 blocks in one call. `two`: 32, a sync, then 100. `full`: 100 blocks, the running
                       transaction at 127 of its 128 blocks before. `hole`: 5 blocks past a hole of 10, then 32 over the hole and
                       on. `gaps`: 160 blocks in one call onto 12 pieces of 16 free blocks, each in a group of its own, the running
                       transaction at 119: each piece adds its group's bitmap, so a commit falls between two runs of the one call, and
                       a cut must show it (`short`). `gaps-copy`: the same by copy_file_range from a file of the volume. `gaps-refused`:
                       as `gaps`, and the disk refuses the call's 131st block, which comes after that commit: fsync says EIO, a later
                       write EROFS, and the file ends as that commit left it. Linux keeps more blocks back than this volume has, so PAX alone writes them.
                       `stops-*`: a kernel of the rows' own (flush-cut-row stops) stops its journal at the 40th new block of a
                       boot: the first, the 16th or the last of a call's 32. A file never ends past its data. Wanted: the call
                       says how far it came, a program that reads the file then finds it ends there, fsync EIO, a later write EROFS, the
                       kernel says that its journal has stopped, and no cut has anything of the call (`new` is what the sync before had taken).
                       A size the file has on the disk must have its data there: each cut the old file, the new
                       one, or (`short`) whole blocks of the new one up to its size, which only grows. Never a zero, never OTHERS.

WORK holds what flush-cut-row's build made. WORK/results gets rows.txt, cuts.tsv and the guests' logs.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

BS = 4096
EPOCH = "1700000000"
GROUP = BS * 8  # blocks in a group: the only layout an extent volume is mounted read-write in
PLAIN_N, WIDE_N, FEW = 64, 100, 5000
NAMES, NAME_LEN, FILL = 56, 64, 127
TARGET = "t" * 200
PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,^ext_attr,^resize_inode,^dir_index,"
           "^orphan_file")
UUID = "6d5c4b3a-2918-4f7e-8d9c-0b1a2c3d4e5f"
CLASSES = ("old", "tail", "short", "part", "new", "other", "refused")
MAGIC = 0xC03B3998  # a journal block's first word
WANTED, SEEN = {"hand"}, set()  # the lists known to be there: which the reader has to find before it may count none, and has
LISTS = False  # whether this kernel puts a file on the orphan list
PIECES_N, SPREAD_GROUPS, BUSY_GROUPS, BUSY_FILL = 256, 160, 8, 119
PAIR_N, SOON_N, SOON_FILL = 90, 12, 115
GAPS, GAP = 12, 16
# what a volume whose journal has stopped answers. Its unmount fails and it stays mounted, read-only, until the machine ends (tests/mpx6-journal's
# rows hold the same); after that a replay finds it as the last commit left it
STOPPED = {"fsync /mnt/f": (5, None), "wrun /mnt/f 0 1 1": (30, None), "umount /mnt": (5, None)}
STOPS = 40  # the new block of a boot at which the kernel of the rows run-stops-* stops its journal


class ToolError(Exception):
    pass


def block_of(k):
    return bytes([(k * 7 + 3) % 251 + 1]) * BS


def content(n):
    return b"".join(block_of(k) for k in range(n))


def name(k):
    return f"{k:0{NAME_LEN}d}"


def cases():
    out = {}
    for fs in ("ext4", "ext3"):
        for shape, n in (("plain", PLAIN_N), ("wide", WIDE_N)):
            for to, size in (("few", FEW), ("zero", 0)):
                out[f"shrink-{fs}-{shape}-{to}"] = dict(kind="shrink", fs=fs, base=f"{shape}-{fs}", blocks=n, to=size,
                                                        plan=[f"trunc /mnt/f {size}"])
    for shape, more in (("spread", []), ("busy", [f"fillrun /mnt/many {BUSY_FILL}"])):
        for to, size in (("few", FEW), ("zero", 0)):
            out[f"shrink-ext4-{shape}-{to}"] = dict(kind="shrink", fs="ext4", base=f"{shape}-ext4", blocks=PIECES_N, to=size,
                                                    plan=more + [f"trunc /mnt/f {size}"])
    for shape, more in (("spread", []), ("busy", [f"fillrun /mnt/many {BUSY_FILL}"])):
        out[f"unlink-{shape}"] = dict(kind="gone", fs="ext4", base=f"{shape}-ext4", blocks=PIECES_N, path="/mnt/f",
                                      plan=more + ["unlink /mnt/f"])
    out["shrink-ext4-pair-zero"] = dict(kind="shrink", fs="ext4", base="pair-ext4", blocks=PAIR_N, to=0, plan=["trunc /mnt/f 0"])
    out["unlink-pair"] = dict(kind="gone", fs="ext4", base="pair-ext4", blocks=PAIR_N, path="/mnt/f", plan=["unlink /mnt/f"])
    out["unlink-soon"] = dict(kind="gone", fs="ext4", base="soon-ext4", blocks=SOON_N, also=SOON_N - 1, path="/mnt/f", apart=True,
                              plan=[f"fillrun /mnt/many {SOON_FILL}", f"trunc /mnt/f {(SOON_N - 1) * BS}", "unlink /mnt/f"])
    for many, more in (("one", []), ("two", ["wblocks /mnt/g 30 3", "hold /mnt/g", "unlink /mnt/g"])):
        out[f"open-{many}"] = dict(kind="gone", fs="ext4", base="plain-ext4", blocks=PLAIN_N, path="/mnt/f", writers=("linux",),
                                   stay=True, plan=more + ["hold /mnt/f", "unlink /mnt/f", "sync"])
    out["grow-create"] = dict(kind="grow", fs="ext4", base="dir", plan=[f"create /mnt/d/{name(57)}"])
    out["grow-rename"] = dict(kind="grow", fs="ext4", base="dir", plan=[f"rename /mnt/src /mnt/d/{name(57)}"])
    for which, base, plan in (("one", "reuse", ["wrun /mnt/f 64 32 32", "sync"]),
                              ("two", "reuse", ["wrun /mnt/f 64 32 32", "sync", "wrun /mnt/f 96 100 100", "sync"]),
                              ("full", "reusemany", [f"fillrun /mnt/many {FILL}", "wrun /mnt/f 64 100 100", "sync"]),
                              ("hole", "reuse", ["wrun /mnt/f 74 5 5", "wrun /mnt/f 64 32 32", "sync"])):
        out[f"run-{which}"] = dict(kind="run", fs="ext4", base=f"{base}-ext4", blocks=PLAIN_N, to={"one": 96, "two": 196, "full": 164, "hole": 96}[which], plan=plan)
    out["run-gaps"] = dict(kind="run", fs="ext4", base="gaps-ext4", blocks=PLAIN_N, to=PLAIN_N + 160, writers=("pax",), between=True,
                           plan=[f"fillrun /mnt/many {BUSY_FILL}", f"wrun /mnt/f {PLAIN_N} 160 160", "sync"])
    out["run-gaps-copy"] = dict(out["run-gaps"], plan=[f"fillrun /mnt/many {BUSY_FILL}", f"crun /mnt/s /mnt/f {PLAIN_N} 160", "sync"])
    stop = r"^journal: vda: aborted after an I/O or resource failure; writes refused$"
    out["run-gaps-refused"] = dict(out["run-gaps"], refuse=PLAIN_N + 130, ends="short", says=stop,
                                   plan=out["run-gaps"]["plan"] + ["file /mnt/f", "fsync /mnt/f", "wrun /mnt/f 0 1 1"], live=PLAIN_N + 160, answers=STOPPED)
    for which, before in (("first", STOPS - 1), ("middle", STOPS - 16), ("last", STOPS - 32)):
        n = PLAIN_N + before
        out[f"run-stops-{which}"] = dict(kind="run", fs="ext4", base="reuse-ext4", blocks=PLAIN_N, to=n, writers=("stops",), says=stop,
                                         plan=[f"wrun /mnt/f {PLAIN_N} {before} {before}", "sync", f"wrun /mnt/f {n} 32 32", "file /mnt/f", "fsync /mnt/f", "wrun /mnt/f 0 1 1"],
                                         live=PLAIN_N + STOPS - 1, answers=STOPPED | {f"wrun /mnt/f {n} 32 32": (5, STOPS - 1 - before)},
                                         means=f"new: {n} blocks, what the sync before the call had taken, and nothing of the call")
    out["run-two" + THROUGH] = dict(out["run-two"], through=True)
    out["unlink-wide"] = dict(kind="gone", fs="ext4", base="wide-ext4", blocks=WIDE_N, path="/mnt/f",
                              plan=["unlink /mnt/f"])
    out["rmdir-linux"] = dict(kind="gone", fs="ext4", base="dir", path="/mnt/e", plan=["rmdir /mnt/e"])
    out["link-full"] = dict(kind="link", fs="ext4", base="link",
                            plan=[f"fillrun /mnt/many {FILL}", f"symlink {TARGET} /mnt/slow"])
    for case in out.values():
        case["steps"] = case["base"] in ("wide-ext4", "pair-ext4", "spread-ext4", "busy-ext4")
        case.setdefault("writers", ("linux", "pax"))
    out["shrink-ext4-pair-zero" + THROUGH] = dict(out["shrink-ext4-pair-zero"], through=True)
    return out


READ = {"shrink": ["stat /mnt/f", "file /mnt/f"],
        "grow": ["stat /mnt/d", "list /mnt/d", "stat /mnt/src"],
        "gone": [],
        "run": ["stat /mnt/f", "file /mnt/f"],
        "link": ["readlink /mnt/slow"]}


THROUGH = "-written-through"


def fstab(plan):
    """The fstab that makes a plan's first mount before the plan runs, as on an installed system: written back, or, where the
    plan's line ends in `sync`, each block awaited as it is written."""
    m = re.match(r"^mount (/dev/vda) (/mnt) (\S+) (ro|rw)( sync)?$", plan[0])
    return f"{m[1]} {m[2]} {m[3]} {m[4]}{',sync' if m[5] else ''} 0 0\n" if m else ""


def mode_said(name, plan, text):
    """Stops a row whose volume was mounted from the fstab, but not written as its plan says."""
    said = re.findall(r"^fstab: /dev/vda on /mnt: .*$", text.replace("\r", ""), re.M)
    if fstab(plan) and said and " rw" in plan[0] and ("write-through" in said[0]) != plan[0].endswith(" sync"):
        raise ToolError(f"{name}: {plan[0]}, and the kernel says {said[0]}")
    if fstab(plan) and not re.search(r"^fstab: ", text.replace("\r", ""), re.M):
        raise ToolError(f"{name}: the kernel read no fstab")


def write_plan(case):
    return [f"mount /dev/vda /mnt {case['fs']} rw{' sync' if case.get('through') else ''}"] + case["plan"] + ([] if case.get("stay") else ["umount /mnt"])


def read_plan(case):
    reads = list(READ[case["kind"]])
    if case["kind"] == "gone":
        reads = [f"stat {case['path']}"] + ([f"file {case['path']}"] if "blocks" in case else [])
    return [f"mount /dev/vda /mnt {case['fs']} ro"] + reads + ["umount /mnt"]


# --- the judge: pure functions of what the guests printed and what the disk holds --------------------------------

def answers(text):
    """A guest's serial: {plan line: {rc, errno, ...}}, {directory: [names]}, whether the probe ended."""
    ops, names, end = {}, {}, False
    for line in text.replace("\r", "").splitlines():
        at = line.find("XRO")
        if at < 0:
            continue
        line = line[at:]
        if line.strip() == "XRO-END":
            end = True
        m = re.match(r"XRO ent (\S+) (\S+)$", line)
        if m:
            names.setdefault(m[1], []).append(m[2])
            continue
        m = re.match(r"XRO (.*?) rc=(-?\d+) errno=(\d+)(?: (.*))?$", line)
        if m:
            got = dict(rc=int(m[2]), errno=int(m[3]))
            got.update(p.split("=", 1) for p in (m[4] or "").split() if "=" in p)
            ops[m[1]] = got
    return ops, names, end


def ranges(ks):
    out = []
    for k in ks:
        if out and out[-1][1] == k - 1:
            out[-1][1] = k
        else:
            out.append([k, k])
    return ",".join(f"{a}-{b}" if a != b else str(a) for a, b in out)


def shrink_class(old, to, size, data):
    """(class, detail) of a file that was `old`, was being cut to `to` bytes, and now reads as `data`."""
    if size == to and data == old[:to]:
        return "new", ""
    if to < size < len(old) and size % BS == 0 and len(data) == size:
        kept, end = (to + BS - 1) // BS * BS, data[to:(to + BS - 1) // BS * BS]
        if data[:to] == old[:to] and data[kept:] == old[kept:size] and (end == old[to:kept] or not end.strip(b"\0")):
            return "short", f"size {size}" + ("" if end == old[to:kept] else f", bytes {to}-{kept - 1} zero")
        return "other", f"size {size}, and other bytes than were there"
    if size != len(old) or len(data) != len(old):
        return "other", f"size {size}, {len(data)} bytes read"
    if data == old:
        return "old", ""
    keep = (to + BS - 1) // BS
    tail = data[to:keep * BS] != old[to:keep * BS]
    zero, wrong = [], []
    if data[:to] != old[:to]:
        wrong.append("the kept bytes")
    if tail and data[to:keep * BS].strip(b"\0"):
        wrong.append("the tail")
    for k in range(keep, len(old) // BS):
        b = data[k * BS:(k + 1) * BS]
        if b == old[k * BS:(k + 1) * BS]:
            continue
        if b.strip(b"\0"):
            wrong.append(f"block {k}")
        else:
            zero.append(k)
    if wrong:
        return "other", "changed: " + ", ".join(wrong[:4])
    said = [f"{len(zero)} of {len(old) // BS} blocks zero ({ranges(zero)})"] if zero else []
    if tail:
        said.append(f"bytes {to}-{keep * BS - 1} zero")
    return ("part" if zero else "tail"), "; ".join(said)


OTHERS = b"\xee" * BS


def run_class(old, new, size, data):
    """(class, detail) of a file that was `old`, was written on to be `new`, and now reads as `data`."""
    if size == len(data) and data in (old, new):
        return ("old" if data == old else "new"), ""
    if len(old) < size < len(new) and size % BS == 0 and data == new[:size]:
        return "short", f"size {size}"
    ks = range(min(size, len(data)) // BS)
    filled = [k for k in ks if data[k * BS:(k + 1) * BS] == OTHERS]
    zero = [k for k in ks if not data[k * BS:(k + 1) * BS].strip(b"\0")]
    return "other", f"size {size}; blocks not written to it: {ranges(filled) or 'none'}; zeros: {ranges(zero) or 'none'}"


def state(case, ops, names, dump):
    """(class, detail) of one replayed cut; `dump()` gives the file's bytes from the disk image."""
    mount = ops.get(read_plan(case)[0])
    if mount is None:
        return "other", "no mount answer"
    if mount["rc"] != 0:
        return "refused", f"mount errno {mount['errno']}"
    if case["kind"] in ("shrink", "run"):
        st, f = ops.get("stat /mnt/f"), ops.get("file /mnt/f")
        if not st or not f or st["rc"] or f["rc"]:
            return "other", f"stat {st}, read {f}"
        data = dump()
        if hashlib.sha256(data).hexdigest() != f.get("sha256"):
            return "other", "the guest read other bytes than the disk's map gives"
        if case["kind"] == "run":
            return run_class(content(case["blocks"]), content(case["to"]), int(st["size"]), data)
        return shrink_class(content(case["blocks"]), case["to"], int(st["size"]), data)
    if case["kind"] == "gone":
        st = ops.get(f"stat {case['path']}")
        if st and st["rc"] != 0:
            return ("new", "") if st["errno"] == 2 else ("other", f"stat errno {st['errno']}")
        if not st or "blocks" not in case:
            return ("old", "") if st else ("other", "no stat answer")
        whole = [hashlib.sha256(content(n)).hexdigest() for n in (case["blocks"], case.get("also", case["blocks"]))]
        same = ops.get(f"file {case['path']}", {}).get("sha256") in whole
        return ("old", "") if same else ("other", "the name there, not the whole file")
    if case["kind"] == "grow":
        d, src, ls = ops.get("stat /mnt/d"), ops.get("stat /mnt/src"), ops.get("list /mnt/d")
        if not d or not src or not ls or d["rc"] or ls["rc"]:
            return "other", f"stat {d}, list {ls}"
        got, first = sorted(names.get("/mnt/d", [])), [name(k) for k in range(1, NAMES + 1)]
        moved = "rename" in case["plan"][0]
        if got == first and d["size"] == str(BS) and src["rc"] == 0:
            return "old", ""
        if got == first + [name(57)] and d["size"] == str(2 * BS) and (src["rc"] != 0) == moved:
            return "new", ""
        return "other", f"{len(got)} names, size {d['size']}, source {'there' if src['rc'] == 0 else 'gone'}"
    r = ops.get("readlink /mnt/slow")
    if not r:
        return "other", "no readlink answer"
    if r["rc"] != 0:
        return ("old", "") if r["errno"] == 2 else ("other", f"readlink errno {r['errno']}")
    return ("new", "") if r.get("target") == TARGET else ("other", "another target")


def nameless(text):
    """Whether all that `e2fsck -fn` finds is one deleted inode whose blocks and own bit are still marked in use."""
    dead, bits, blocks = [], [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line or re.match(r"e2fsck \d|Pass [1-5]: |Fix\? no$|/\S+: (\*+ WARNING: Filesystem still has errors \*+|\d+/\d+ files .*)$", line):
            continue
        m = re.match(r"Deleted inode (\d+) has zero dtime\.  Fix\? no$", line)
        if m:
            dead.append(m[1])
            continue
        m = re.match(r"(Block|Inode) bitmap differences: ((?: +-(?:\d+|\(\d+--\d+\)))+)$", line)
        if not m:
            return False
        if m[1] == "Inode":
            bits += m[2].split()
        else:
            blocks += 1
    return len(dead) == 1 and bits == ["-" + dead[0]] and blocks == 1


def wrote(case, ops):
    """What went wrong in the plan's own calls, or []."""
    out = []
    for line in write_plan(case):
        a = ops.get(line)
        errno, blocks = case.get("answers", {}).get(line, (0, None))
        if a is None or (a["errno"] if a["rc"] else 0) != errno or (blocks is not None and a.get("blocks") != str(blocks)):
            out.append(f"{' '.join(w if len(w) < 40 else w[:6] + '..' for w in line.split())}: "
                       + ("no answer" if a is None else f"errno {a['errno'] if a['rc'] else 0}" + (f", {a['blocks']} blocks" if "blocks" in a else "") + (f" (wanted {errno}, {blocks})" if errno else "")))
    return out


def judge(calls, cuts, tail=False, short=False, grows=False, ends="new"):
    """(ok, control ok, summary) of one case, writer and reader: `calls` from wrote(), `cuts` a list of
    (class, detail, e2fsck's exit); `tail`: the control shows the class `tail` too; `short`: the writer stores the size
    each step has reached, which only falls, or (`grows`) only rises."""
    count = {c: sum(1 for x in cuts if x[0] == c) for c in CLASSES}
    bad = sum(1 for x in cuts if x[2] != 0)
    seen, back, size = False, False, None
    for c, d, _f in cuts:
        back |= seen and c != "new"
        seen |= c == "new"
        if c == "short":
            now = int(re.match(r"size (\d+)", d)[1])
            back |= size is not None and (now < size if grows else now > size)
            size = now
        back |= size is not None and c in ("old", "tail")
    last = cuts[-1][0] if cuts else "none"
    held = bool(cuts) and not calls and not bad and not back and last == ends
    whole = count["old"] + count["new"]
    ok = held and whole + (count["tail"] if tail else 0) + (count["short"] if short else 0) == len(cuts)
    said = f"cuts={len(cuts)} " + " ".join(f"{c}={count[c]}" for c in CLASSES) + f" e2fsck-bad={bad} last={last}"
    if back:
        said += " went-back"
    if calls:
        said += " calls: " + "; ".join(calls)
    return ok, held and whole + count["tail"] == len(cuts), said


# --- the volumes ---------------------------------------------------------------------------------------------------

def tool(work, *args, ok=(0,)):
    env = {**os.environ, "E2FSPROGS_FAKE_TIME": EPOCH, "SOURCE_DATE_EPOCH": EPOCH, "LC_ALL": "C"}
    prog = str(Path(os.environ["PAX_E2FS_DIR"]) / args[0]) if "PAX_E2FS_DIR" in os.environ else args[0]
    p = subprocess.run([prog, *map(str, args[1:])], cwd=work, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    text = p.stdout.decode("utf-8", "replace")
    if ok is not None and p.returncode not in ok:
        raise ToolError(f"{args[0]} exit {p.returncode}: {text[-400:]}")
    return p.returncode, text


def debugfs(work, image, commands, write=False):
    with tempfile.NamedTemporaryFile("w", dir=work, suffix=".cmd") as f:
        f.write("\n".join(commands) + "\n")
        f.flush()
        return tool(work, "debugfs", *(["-w"] if write else []), "-f", f.name, image)[1]


def mkfs(work, image, size, fs, *more):
    image.unlink(missing_ok=True)
    feature = PROFILE + ("" if fs == "ext4" else ",^extent")
    tool(work, "mke2fs", "-q", "-F", "-t", "ext4", "-b", BS, "-I", 256, "-O", feature, "-U", UUID, "-J", "size=4",
         "-E", "lazy_itable_init=0,lazy_journal_init=0", *more, image, size)


def copy(src, dst):
    subprocess.run(["cp", "--sparse=always", str(src), str(dst)], check=True)
    return dst


def check_clean(work, image):
    rc, text = tool(work, "e2fsck", "-fn", image, ok=None)
    if rc != 0:
        raise ToolError(f"{image.name} is not clean before the test: e2fsck -fn exit {rc}: {text[-400:]}")


def make_wide(work, image, fs, n=WIDE_N, groups=WIDE_N, *more):
    """/f: n blocks over `groups` groups, in order: each group's from its last free block down, every other one."""
    mkfs(work, image, f"{groups * GROUP * BS >> 20}M", fs, "-N", 4096, *more)
    last = {}
    for m in re.finditer(r"^\s+Free blocks: (.*)$", tool(work, "dumpe2fs", image)[1], re.M):
        for part in m[1].replace(" ", "").split(","):
            if part:
                lo, _, hi = part.partition("-")
                hi, lo = int(hi or lo), int(lo)
                if hi >= last.get(hi // GROUP, (0, 0))[1]:
                    last[hi // GROUP] = (lo, hi)
    if len(last) < groups:
        raise ToolError(f"only {len(last)} groups with a free block")
    where, used = [], {}
    for k in range(n):
        g = sorted(last)[k * groups // n]
        b = last[g][1] - 2 * used.get(g, 0)
        used[g] = used.get(g, 0) + 1
        if b < last[g][0]:
            raise ToolError(f"group {g} has no room for its pieces")
        where.append(b)
    # A block map has no room for block 12 and on until its indirect block exists, and debugfs's bmap makes none:
    # there the file is written whole first, then every block moved; e2fsck frees the places it had.
    (work / "first").write_bytes(content(n) if fs == "ext3" else b"")
    debugfs(work, image, [f"write {work}/first f"] + [f"setb {b}" for b in where]
            + [f"bmap /f {k} {b}" for k, b in enumerate(where)] + [f"sif /f size {n * BS}"], write=True)
    tool(work, "e2fsck", "-fy", image, ok=(0, 1))
    with image.open("r+b") as f:
        for k, b in enumerate(where):
            f.seek(b * BS)
            f.write(block_of(k))


def free_runs(work, image):
    """(the first block, how many) of every run of free blocks."""
    out = []
    for m in re.finditer(r"^\s+Free blocks: (.*)$", tool(work, "dumpe2fs", image)[1], re.M):
        for part in filter(None, m[1].replace(" ", "").split(",")):
            lo, _, hi = part.partition("-")
            out.append((int(lo), int(hi or lo) - int(lo) + 1))
    return out


def filled(work, image):
    """Every free block filled with bytes no file has."""
    runs = free_runs(work, image)
    with image.open("r+b") as f:
        for lo, n in runs:
            f.seek(lo * BS)
            f.write(OTHERS * n)


def make_gaps(work, image):
    """/f and /many, and all other space taken but GAPS pieces of GAP blocks, each in a group of its own. The pad's blocks are never written
    (fallocate), so the image stays small."""
    mkfs(work, image, f"{GAPS * GROUP * BS >> 20}M", "ext4", "-N", 4096, "-d", many_tree(work))
    (work / "first").write_bytes(content(PLAIN_N))
    (work / "none").write_bytes(b"")
    (work / "source").write_bytes(content(PLAIN_N + 160)[PLAIN_N * BS:])
    debugfs(work, image, [f"write {work / 'first'} f", f"write {work / 'source'} s", f"write {work / 'none'} pad"], write=True)
    best = {}
    for lo, n in free_runs(work, image):
        if n > best.get(lo // GROUP, (0, 0))[1]:
            best[lo // GROUP] = (lo, n)
    if len(best) != GAPS or min(n for _lo, n in best.values()) < 8 * GAP:
        raise ToolError(f"gaps-ext4: room in {len(best)} groups only")
    holes = [lo + n // 2 for lo, n in best.values()]
    keep = [f"setb {h} {GAP}" for h in holes]
    debugfs(work, image, keep, write=True)
    left = sum(n for _lo, n in free_runs(work, image))
    text = debugfs(work, image, [f"fallocate /pad 0 {left - 9}", f"sif /pad size {(left - 8) * BS}"] + [f"freeb {h} {GAP}" for h in holes], write=True)
    runs = free_runs(work, image)
    if sum(1 for _lo, n in runs if n == GAP) < GAPS - 1 or max(n for _lo, n in runs) > GAP:
        raise ToolError(f"gaps-ext4: the free runs are {[n for _lo, n in runs][:20]}: {text[-300:]}")
    filled(work, image)


def fault(kernel, name):
    """A copy of kernel/ changed for a build of the rows' own: its journal stops at the STOPS-th new block of a boot, for want of a buffer."""
    path = Path(kernel) / "ext2/ext2.lu"
    s = path.read_text()
    edits = [("    let a = if made || (o == 0 && n == b) {", f"""    // # Safety: a scalar module var, under the kernel lock.
    let nth = unsafe {{
        if made {{ stops = stops + 1 }}
        stops
    }}
    let a = if made && nth == {STOPS} {{ 0 }} else if made || (o == 0 && n == b) {{"""),
             ("pub fn wbuf(", "var stops: u64 = 0\n\npub fn wbuf(")]
    if name != "stops":
        raise ToolError(f"no such fault: {name}")
    for a, b in edits:
        if s.count(a) != 1:
            raise ToolError(f"{name}: {s.count(a)} places for {a.strip()!r}")
        s = s.replace(a, b)
    path.write_text(s)
    print(f"FC-fault {name}")


def volumes(repo, work, named):
    """The volumes named, made and checked with the real tools."""
    rig = Rig(repo, Path(work).resolve(), linux=False)
    made = make_volumes(rig, named)
    for b in named:
        if b in made:
            image = rig.work / "fix" / f"{b}.img"
            runs = free_runs(rig.work / "fix", image)
            print(f"PASS FC-volume {b}: {sum(n for _lo, n in runs)} blocks free in {len(runs)} runs of {min(n for _lo, n in runs)} to {max(n for _lo, n in runs)}, "
                  f"{image.stat().st_blocks >> 11} MiB of {image.stat().st_size >> 20} written", flush=True)
        else:
            print(f"FAIL FC-volume {b}", flush=True)
    return 0 if set(named) <= made else 1


def make_volumes(rig, need):
    fix = rig.work / "fix"
    shutil.rmtree(fix, ignore_errors=True)
    fix.mkdir()
    made = set()
    for base in need:
        try:
            make_volume(rig, fix, base)
            made.add(base)
            print(f"NOTE FC-volume {base}: made, e2fsck -fn clean", flush=True)
        except ToolError as e:
            print(f"FC-ERROR volume {base}: {e}", flush=True)
    return made


def many_tree(fix):
    tree = fix / "link-tree"
    if not tree.exists():
        (tree / "many").mkdir(parents=True)
        for k in range(FILL * 16 + 64):
            (tree / "many" / f"n{k}").write_bytes(b"")
    return tree


def make_volume(rig, fix, base):
    image = fix / f"{base}.img"
    if base.startswith("plain"):
        tree = fix / "plain-tree"
        tree.mkdir(exist_ok=True)
        (tree / "f").write_bytes(content(PLAIN_N))
        mkfs(fix, image, "64M", base[6:], "-d", tree)
    elif base.startswith("wide"):
        make_wide(fix, image, base[5:])
    elif base == "soon-ext4":
        make_wide(fix, image, "ext4", SOON_N, SOON_N, "-d", many_tree(fix))
    elif base == "pair-ext4":
        make_wide(fix, image, "ext4", PAIR_N, PAIR_N)
    elif base == "spread-ext4":
        make_wide(fix, image, "ext4", PIECES_N, SPREAD_GROUPS)
    elif base == "busy-ext4":
        make_wide(fix, image, "ext4", PIECES_N, BUSY_GROUPS, "-d", many_tree(fix))
    elif base == "gaps-ext4":
        make_gaps(fix, image)
    elif base.startswith("reuse"):
        mkfs(fix, image, "64M", "ext4", *(["-d", many_tree(fix)] if base == "reusemany-ext4" else []))
        (fix / "first").write_bytes(content(PLAIN_N))
        debugfs(fix, image, [f"write {fix / 'first'} f"], write=True)
        filled(fix, image)
    elif base == "link":
        mkfs(fix, image, "64M", "ext4", "-d", many_tree(fix))
    else:
        mkfs(fix, image, "64M", "ext4")
        text = rig.linux(fix / "dir-made", image, ["mount /dev/vda /mnt ext4 rw", "mkdir /mnt/d",
                         f"names /mnt/d {NAMES} {NAME_LEN}", "create /mnt/src", "mkdir /mnt/e", "umount /mnt"], raw=True)
        ops, _n, end = answers(text)
        if not end or any(a["rc"] for a in ops.values()):
            raise ToolError(f"Linux did not make the directory: {ops}")
    check_clean(fix, image)
    if base != "link":
        what = "/d" if base == "dir" else "/f"
        text = debugfs(fix, image, [f"stat {what}"])
        flags = int(re.search(r"Flags: 0x([0-9a-f]+)", text)[1], 16)
        size = int(re.search(r"Size: (\d+)", text)[1])
        want = BS * (1 if base == "dir" else {"plain": PLAIN_N, "reuse": PLAIN_N, "gaps": PLAIN_N, "reusemany": PLAIN_N, "wide": WIDE_N, "pair": PAIR_N, "soon": SOON_N}.get(base.split("-")[0], PIECES_N))
        if bool(flags & 0x80000) != (not base.endswith("ext3")) or size != want:
            raise ToolError(f"{base}: flags {flags:#x}, size {size}")
        if base != "dir" and dump_file(fix, image, "/f", want) != content(want // BS):
            raise ToolError(f"{base}: /f does not hold its pattern")


def journal_block(work, image):
    """The first block of the journal, inode 8: its superblock."""
    m = re.search(r"^(\d+)", tool(work, "debugfs", "-R", "blocks <8>", image)[1].splitlines()[-1].strip())
    if not m:
        raise ToolError(f"{image.name}: no journal block")
    return int(m[1])


def marks(f, jb):
    """'log' or 'empty', and '+flag' or '-flag', of an open disk image whose journal superblock is block `jb`."""
    f.seek(jb * BS)
    head = f.read(32)
    if head[:4] != b"\xc0\x3b\x39\x98":
        raise ToolError(f"block {jb} is no journal superblock")
    f.seek(1024 + 0x60)
    flag = int.from_bytes(f.read(4), "little") & 4
    return ("log" if int.from_bytes(head[28:32], "big") else "empty") + ("+flag" if flag else "-flag")


def dump_file(work, image, path, size):
    with tempfile.TemporaryDirectory(dir=work) as t:
        out = Path(t) / "bytes"
        debugfs(work, image, [f"dump {path} {out}"])
        data = out.read_bytes() if out.exists() else b""
    return data + bytes(max(0, size - len(data)))  # a hole at the end may be left off


# --- the guests ----------------------------------------------------------------------------------------------------

class Rig:
    def __init__(self, repo, work, linux=True):
        self.repo, self.work = Path(repo), Path(work)
        self.flushdisk = runpy.run_path(str(self.repo / "tests/mpx6-install.d/flushdisk.py"))["FlushDisk"]
        self.kernel = os.environ.get("PAX_LINUX_KERNEL", "")
        if linux and (not self.kernel or not os.access(self.kernel, os.R_OK)):
            raise ToolError("PAX_LINUX_KERNEL names no readable kernel: Linux is half of what these rows compare")
        self.lister = os.environ.get("PAX_FC_LISTER", "")
        self.kvm = os.access("/dev/kvm", os.W_OK)
        self.isos = {}

    def cpio(self, out, plan):
        out.mkdir(parents=True, exist_ok=True)
        (out / "plan").write_text("\n".join(plan) + "\n")
        (out / "pax-run").write_text("/bin/xr-probe\n")
        (out / "fstab").write_text(fstab(plan))
        p = subprocess.run([str(self.repo / "tools/mkinitramfs"), str(out / "fc.cpio"), "/mnt/:755", "/dev/:755",
                            f"/bin/xr-probe={self.work / 'xr-probe'}:755", f"/etc/xr/plan={out / 'plan'}:644",
                            f"/etc/pax-run={out / 'pax-run'}:644",
                            f"/etc/fstab={out / 'fstab'}:644"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if p.returncode:
            raise ToolError("mkinitramfs: " + p.stdout.decode()[-300:])
        return out / "fc.cpio"

    def elf(self, who):
        if who == "stops" and not (self.work / "stops.elf").exists():
            raise ToolError("no stops.elf: flush-cut-row stops makes it")
        return Path(self.lister) if who == "lister" else self.work / ("stops.elf" if who == "stops" else "kernel.elf")

    def iso(self, plan, who="pax"):
        """The PAX image that runs `plan`, made once a kernel."""
        key = who + "-" + hashlib.sha256("\n".join(plan).encode()).hexdigest()[:12]
        if key not in self.isos:
            d = self.work / "iso" / key
            cpio = self.cpio(d, plan)
            p = subprocess.run([str(self.repo / "tools/mkimage"), "--conf", str(self.repo / "boot/limine-initramfs.conf"),
                                "--add", str(cpio), "initramfs.cpio", str(self.elf(who)), str(d / "fc.iso")],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if p.returncode:
                raise ToolError("mkimage: " + p.stdout.decode()[-300:])
            self.isos[key] = d / "fc.iso"
        return self.isos[key]

    @staticmethod
    def drive(image, sock):
        if sock:
            back = ["-blockdev", f"driver=nbd,node-name=n0,server.type=unix,server.path={sock}",
                    "-blockdev", "driver=raw,node-name=d0,file=n0"]
        else:
            back = ["-drive", f"file={image},if=none,id=d0,format=raw,cache=unsafe"]
        return back + ["-device", "virtio-blk-pci,drive=d0,write-cache=on"]

    def pax(self, out, image, plan, sock=None, who="pax"):
        out.mkdir(parents=True, exist_ok=True)
        serial = out / "pax.serial"
        extra = [a for q in ["-m", "1G", *self.drive(image, sock)] for a in ("--qemu", q)]
        p = subprocess.run([str(self.repo / "tools/qemu-halt"), "--firmware", "bios", "--serial", str(serial),
                            "--timeout", "180", "--elf", str(self.elf(who)), "--marker", "halt|PANIC .*",
                            *extra, str(self.iso(plan, who))], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (out / "pax.verdict").write_bytes(p.stdout)
        text = serial.read_text(errors="replace") if serial.exists() else ""
        if p.returncode or not answers(text)[2]:
            raise ToolError(f"{out}: the PAX guest did not end: exit {p.returncode}: "
                            f"{p.stdout.decode(errors='replace')[-300:]} {text[-300:]}")
        mode_said(out, plan, text)
        return text

    def linux(self, out, image, plan, sock=None, raw=False):
        out.mkdir(parents=True, exist_ok=True)
        cpio = self.cpio(out, ["mount dev /dev devtmpfs rw"] + plan)
        acc = ["-accel", "kvm", "-cpu", "host"] if self.kvm else ["-accel", "tcg", "-cpu", "max"]
        # The probe is the first process. When it ends the kernel panics, which with panic=-1 ends the machine.
        args = ["qemu-system-x86_64", "-machine", "q35", *acc, "-m", "1G", "-nographic", "-no-reboot", "-nic", "none",
                "-kernel", self.kernel, "-initrd", str(cpio), "-append",
                "console=ttyS0 quiet loglevel=4 panic=-1 rdinit=/bin/xr-probe", *self.drive(image, sock)]
        with (out / "linux.serial").open("wb") as log:
            try:
                rc = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=300).returncode
            except subprocess.TimeoutExpired:
                rc = "timeout"
        text = (out / "linux.serial").read_text(errors="replace")
        if rc != 0 or not answers(text)[2]:
            raise ToolError(f"{out}: the Linux guest did not end: exit {rc}: {text[-500:]}")
        return text

    def guest(self, who, *args, **kw):
        return self.linux(*args, **kw) if who == "linux" else self.pax(*args, who=who, **kw)


def digest(image):
    """Every block of the image that is not zero, and where it is: the holes of a sparse one are not read."""
    h = hashlib.sha256()
    with image.open("rb") as f:
        at, end = 0, os.fstat(f.fileno()).st_size
        while at < end:
            try:
                at = os.lseek(f.fileno(), at, os.SEEK_DATA)
            except OSError:
                break
            stop = os.lseek(f.fileno(), at, os.SEEK_HOLE)
            at -= at % BS
            while at < stop:
                b = os.pread(f.fileno(), 256 * BS, at)
                for i in range(0, len(b), BS):
                    if b[i:i + BS].strip(b"\0"):  # a hole that became zeros is no change
                        h.update((at + i).to_bytes(8, "little") + b[i:i + BS])
                at += len(b)
    return h.hexdigest()


def newest(log, home, block=0):
    """(bytes, where) of block `block` as a replay of the journal file `log` leaves it: its last copy in a committed
    transaction that neither it nor a later one revokes, or `home`. The log is walked as the kernel's journal document lays it out:
    from s_start and s_sequence, each header block's magic, type and sequence, up to the first that does not follow on.
    Anything else than 32-bit tags with no checksum of their own is not read but refused."""
    def be(b, at):
        return int.from_bytes(b[at:at + 4], "big")

    def at(j):
        return log[j * BS:(j + 1) * BS]
    head = at(0)
    if be(head, 0) != MAGIC or be(head, 12) != BS or be(head, 40) & ~1:
        raise ToolError(f"a journal of another kind: magic {be(head, 0):#x}, block {be(head, 12)}, features {be(head, 40):#x}")
    maxlen, first, seq, pos = be(head, 16), be(head, 20), be(head, 24), be(head, 28)
    found, mine, gone = None, None, False
    if pos == 0:
        return home, "home"

    def after(j, n=1):
        return first + (j - first + n) % (maxlen - first)
    for _k in range(maxlen):
        b = at(pos)
        if be(b, 0) != MAGIC or be(b, 8) != seq:
            break
        kind, pos = be(b, 4), after(pos)
        if kind == 1:
            o = 12
            while o + 8 <= BS:
                number, flags = be(b, o), int.from_bytes(b[o + 6:o + 8], "big")
                if number == block:
                    mine = (b"\xc0\x3b\x39\x98" if flags & 1 else at(pos)[:4]) + at(pos)[4:]
                pos = after(pos)
                o += 8 if flags & 2 else 24
                if flags & 8:
                    break
        elif kind == 5:
            gone |= any(be(b, o) == block for o in range(16, be(b, 12), 4))
        elif kind == 2:
            found = None if gone else mine or found
            mine, gone, seq = None, False, seq + 1
        else:
            break
    return (found, "log") if found else (home, "home")


def list_head(at, image):
    """(inode, where): the first inode on the volume's orphan list once its journal is replayed, or 0; and whether the
    superblock that says so is the log's or the one in its place. Nothing is replayed: e2fsck ends a list as it goes."""
    at.mkdir()
    try:
        debugfs(at, image, [f"dump <8> {at / 'log'}"])
        with image.open("rb") as f:
            home = f.read(BS)
        sb, where = newest((at / "log").read_bytes(), home)
        if sb[1024 + 0x38:1024 + 0x3A] != b"\x53\xef":
            raise ToolError(f"{at.name}: the {where}'s block 0 holds no superblock")
        return int.from_bytes(sb[1024 + 0xE8:1024 + 0xEC], "little"), where
    finally:
        shutil.rmtree(at, ignore_errors=True)


def lists_well(uses, found, in_log, reader_seen):
    """Whether a case's count of cuts that name an orphan is as it should be. A writer that uses the list must have one found
    in the log, not only in the superblock in its place: a reader that never looks into the log finds the second kind."""
    return in_log > 0 if uses else found == 0 and reader_seen


def names_orphan(at, image):
    try:
        return list_head(at, image)
    finally:
        image.unlink(missing_ok=True)


def hand_log(home, *transactions):
    """The first blocks of a journal that holds `transactions`, each ([(block, bytes)], [revoked blocks], committed)."""
    out, seq = [], 7

    def be(*words):
        return b"".join(w.to_bytes(4, "big") for w in words)

    def put(b):
        out.append(b + bytes(BS - len(b)))
    for blocks, revoked, whole in transactions:
        if blocks:
            tags = b"".join(be(n, (0 if k == 0 else 2) | (8 if k == len(blocks) - 1 else 0)) + (bytes(16) if k == 0 else b"")
                            for k, (n, _b) in enumerate(blocks))
            put(be(MAGIC, 1, seq) + tags)
            for _n, b in blocks:
                put(b)
        if revoked:
            put(be(MAGIC, 5, seq, 16 + 4 * len(revoked)) + be(*revoked))
        if whole:
            put(be(MAGIC, 2, seq))
        seq += 1
    head = bytearray(home)
    head[24:32] = be(7, 1)
    head[36:44] = be(0, 1)
    return [bytes(head)] + out


def reader_row(rig, rows):
    """FC-reader: the reader of lists on volumes whose list is known, before any row that counts none may pass."""
    out = rig.work / "cut" / "reader"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    base = rig.work / "fix" / "plain-ext4.img"
    f = int(re.search(r"Inode: (\d+)", debugfs(out, base, ["stat /f"]))[1])
    jb = journal_block(out, base)
    with base.open("rb") as disk:
        none = disk.read(BS)
        disk.seek(jb * BS)
        journal = disk.read(BS)
    one = none[:1024 + 0xE8] + f.to_bytes(4, "little") + none[1024 + 0xEC:]
    last = (9, bytes(BS))
    wrong, old = [], []
    for what, home, log, want in (
            ("no list", none, (), (0, "home")),
            ("a list in its place", one, (), (f, "home")),
            ("a list in the log", none, (([last, (0, one)], [], True),), (f, "log")),
            ("a list in the log's second transaction", none, (([(0, none)], [], True), ([(0, one), last], [], True)), (f, "log")),
            ("a list the log ends", one, (([(0, one)], [], True), ([(0, none)], [], True)), (0, "log")),
            ("a list in a transaction with no end", none, (([(0, one)], [], False),), (0, "home")),
            ("a list in the log, revoked", none, (([(0, one)], [], True), ([last], [0], True)), (0, "home"))):
        image = copy(base, out / "disk.img")
        with image.open("r+b") as disk:
            disk.write(home)
            for k, b in enumerate(hand_log(journal, *log) if log else []):
                disk.seek((jb + k) * BS)
                disk.write(b)
            if log:
                disk.seek(1024 + 0x60)
                disk.write((int.from_bytes(home[1024 + 0x60:1024 + 0x64], "little") | 4).to_bytes(4, "little"))
        got = list_head(out / "r", image)
        if got != want:
            wrong.append(f"{what}: {got}, not {want}")
        if want[0]:
            tool(out, "e2fsck", "-y", "-E", "journal_only", image, ok=None)
            with image.open("rb") as disk:
                old.append(f"{what}: {int.from_bytes(disk.read(BS)[1024 + 0xE8:1024 + 0xEC], 'little')}")
        image.unlink()
    shutil.rmtree(out)
    word = "FAIL" if wrong else "PASS"
    rows.append((word, "reader", "hand", "lists", []))
    print(f"{word} FC-reader: seven volumes with and without a list made by hand" + "".join("; " + w for w in wrong), flush=True)
    print(f"NOTE FC-reader: s_last_orphan after e2fsck -E journal_only, where the list named {f}: " + "; ".join(old), flush=True)
    if not wrong:
        SEEN.add("hand")


def run_case(rig, cname, case, writer, pool, rows, table, tails):
    base = rig.work / "fix" / f"{case['base']}.img"
    out = rig.work / "cut" / f"{cname}-{writer}"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    logs = rig.work / "results" / "logs"
    disk = copy(base, out / "disk.img")
    sock = out / "s"
    held = rig.flushdisk(disk, sock)
    if "refuse" in case:
        held.refuse = block_of(case["refuse"])[:512]
    held.start()
    text = rig.guest(writer, out / "write", disk, write_plan(case), sock=sock)
    held.join(timeout=60)
    if held.is_alive() or held.error:
        raise ToolError(f"{cname} {writer}: the recording disk: {held.error or 'still running'}")
    if not held.epochs:
        raise ToolError(f"{cname} {writer}: no durable point recorded: {held.stats}")
    ops, _names, _end = answers(text)
    calls = wrote(case, ops)
    if "says" in case and not re.search(case["says"], text.replace("\r", ""), re.M):
        calls.append("the kernel does not say that its journal has stopped")
    if "live" in case:  # what a program reads while the volume is still mounted
        got, want = ops.get("file /mnt/f", {}), hashlib.sha256(content(case["live"])).hexdigest()
        if got.get("sha256") != want:
            calls.append(f"read before the end the file has {got.get('bytes', 'no')} bytes, not the {case['live'] * BS} that were written, or others")
    if "refuse" in case and not held.refused:
        calls.append("the disk was never asked for the block it refuses")
    (logs / f"{cname}-{writer}.write.txt").write_text(text)
    disk.unlink()
    print(f"NOTE FC-{cname} {writer} wrote: {len(held.epochs)} durable points, {json.dumps(held.stats)}", flush=True)
    readers = ("pax", "linux")
    now = copy(base, out / "now.img")
    jobs = {r: [] for r in readers}
    ended = {r: 0 for r in readers}
    leaks = set()  # the cuts of which e2fsck says no more than `nameless`
    listed = []
    uses_list = writer == "lister" or case.get("stay") or (writer == "pax" and LISTS and case["steps"])

    def one(reader, k, image, again):
        at = out / f"{reader}-{k}"
        try:
            text = rig.guest(reader, at, image, read_plan(case))
            ops, names, _end = answers(text)
            cls, why = state(case, ops, names, lambda: dump_file(at, image, "/f", int(ops["stat /mnt/f"]["size"])))
            if cls == "refused":
                said = [l.strip() for l in text.replace("\r", "").splitlines() if re.search(r"ext[234]|EXT4|JBD2", l)]
                why += ": " + " / ".join(said[-2:])
            for m in re.finditer(r"work a power cut left: (\d+) deleted files? freed, (\d+) files? cut to size", text):
                ended[reader] += int(m[1]) + int(m[2])
            rc, fsck = tool(at, "e2fsck", "-fn", image, ok=None)
            if again and cls != "refused":
                before = digest(image)
                rig.pax(at / "again", image, read_plan(case))
                if digest(image) != before:
                    cls, why = "other", f"was {cls}; a second mount changed the disk"
            if rc == 4 and nameless(fsck):
                leaks.add((reader, k))
            if rc:
                (logs / f"{cname}-{writer}-{reader}-{k}.e2fsck.txt").write_text(fsck)
            if cls not in ("old", "new"):
                (logs / f"{cname}-{writer}-{reader}-{k}.read.txt").write_text(text)
            return cls, why, rc
        finally:
            shutil.rmtree(at, ignore_errors=True)
            image.unlink(missing_ok=True)

    for r in readers:  # the images made before the threads need them
        if r == "pax":
            rig.iso(read_plan(case))
    jb = journal_block(out, now)
    seen = {m: 0 for m in ("empty-flag", "empty+flag", "log+flag", "log-flag")}
    with now.open("r+b", buffering=0) as f:
        for k, epoch in enumerate(held.epochs):
            for sector, data in epoch:
                f.seek(sector * 512)
                f.write(data)
            mark = marks(f, jb)
            seen[mark] += 1
            for r in readers:
                again = r == "pax" and writer != "linux" and mark == "log+flag"
                jobs[r].append(pool.submit(one, r, k, copy(now, out / f"{r}-{k}.img"), again))
            listed.append(pool.submit(names_orphan, out / f"list-{k}", copy(now, out / f"list-{k}.img")))
            for r in readers:  # no more copies on the disk than the guests can use
                if k >= 4:
                    jobs[r][k - 4].result()
    print(f"NOTE FC-{cname} written-by={writer} marks " + " ".join(f"{m}={n}" for m, n in seen.items()), flush=True)
    for r in readers:
        cuts = [j.result() for j in jobs[r]]
        for k, (cls, why, rc) in enumerate(cuts):
            table.append(f"{cname}\t{writer}\t{r}\t{k}\t{cls}\t{rc}\t{why}")
        if writer == r == "linux" and any(c[0] == "tail" for c in cuts):
            tails.add(cname)
        grows = case["kind"] == "run"
        short = writer != "linux" and (grows or (case["steps"] and not LISTS))
        ok, control, said = judge(calls, cuts, cname in tails, short, grows, case.get("ends", "new"))
        control |= grows and judge(calls, cuts, short=True, grows=True)[0]
        said += f" ended={ended[r]}" + (f" ({case['means']})" if "means" in case else "")
        if case.get("between") and writer != "linux" and not any(c[0] == "short" for c in cuts):
            ok, said = False, said + " no cut shows a commit between two runs with the right data"
        if uses_list and r == "pax":
            ok = ok and ended[r] > 0
        spared = [(c, d, 0 if (r, k) in leaks else f) for k, (c, d, f) in enumerate(cuts)]
        if writer == "pax" and case["kind"] == "gone" and (short or case.get("apart")) and not ok and judge(calls, spared)[0]:
            word = "KNOWN"  # a deleted file's space in use until e2fsck runs
        elif writer != "linux" or (r == "pax" and case.get("stay")):
            word = "PASS" if ok else "FAIL"
        elif r == "linux":
            word = "CONTROL" if control else "FAIL"
        else:
            word = "NOTE"  # PAX on a disk Linux wrote: told, not judged here
        rows.append((word, cname, writer, r, cuts))
        print(f"{word} FC-{cname} written-by={writer} replayed-by={r}: {said}", flush=True)
        for k, (cls, why, rc) in enumerate(cuts):
            if cls not in ("old", "new") or rc:
                print(f"  cut {k}: {cls}, e2fsck {rc}{': ' + why if why else ''}", flush=True)
        if uses_list and writer != "linux" and r == "pax":
            first = next((k for k, c in enumerate(cuts) if c[0] == "new"), None)
    now.unlink()
    heads = [j.result() for j in listed]
    found, logs_say = sum(h != 0 for h, _w in heads), sum(h != 0 and w == "log" for h, w in heads)
    if writer != "linux" or case.get("stay"):
        if case.get("stay") and lists_well(True, found, logs_say, True):
            SEEN.add("linux")
        ok = lists_well(uses_list, found, logs_say, WANTED <= SEEN)
        word = "lists" if uses_list else "never-lists"
        rows.append(("PASS" if ok else "FAIL", cname, writer, word, []))
        more = f", {logs_say} in the log" if found else ""
        if not uses_list and not WANTED <= SEEN:
            more += ", by a reader that has not been seen to find one"
        print(f"{'PASS' if ok else 'FAIL'} FC-{cname} written-by={writer} {word}: {found} of {len(listed)} cuts name an orphan{more}",
              flush=True)
    if uses_list and writer != "linux":
        if first is None:
            print(f"FAIL FC-{cname} written-by={writer} replayed-by=pax-again: no cut reads as new", flush=True)
            rows.append(("FAIL", cname, writer, "pax-again", []))
        else:
            recut(rig, cname, case, writer, held.epochs[:first + 1], base, out, one, pool, rows, table)
    shutil.rmtree(out)


def apply(image, epoch):
    with image.open("r+b") as f:
        for sector, data in epoch:
            f.seek(sector * 512)
            f.write(data)


def recut(rig, cname, case, writer, epochs, base, out, one, pool, rows, table):
    """The recovery of the cut that `epochs` leave, itself cut at each of its durable points."""
    start = copy(base, out / "start.img")
    for epoch in epochs:
        apply(start, epoch)
    disk = copy(start, out / "again.img")
    held = rig.flushdisk(disk, out / "t")
    held.start()
    rig.pax(out / "again-write", disk, read_plan(case), sock=out / "t")
    held.join(timeout=60)
    if held.is_alive() or held.error or not held.epochs:
        raise ToolError(f"{cname}: the recovery on the recording disk: {held.error or held.stats}")
    disk.unlink()
    jobs = {"pax": [], "linux": []}
    for k, epoch in enumerate(held.epochs):
        apply(start, epoch)
        for r in jobs:
            jobs[r].append(pool.submit(one, r, f"again{k}", copy(start, out / f"{r}-again{k}.img"), False))
        for r in jobs:
            if k >= 4:
                jobs[r][k - 4].result()
    for r in jobs:
        cuts = [j.result() for j in jobs[r]]
        ok, _control, said = judge([], cuts)
        ok = ok and all(c[0] == "new" for c in cuts)
        rows.append(("PASS" if ok else "FAIL", cname, writer, r + "-again", cuts))
        print(f"{'PASS' if ok else 'FAIL'} FC-{cname} written-by={writer} replayed-by={r}-again: from cut {len(epochs) - 1}, "
              f"{said}", flush=True)
        for k, (cls, why, rc) in enumerate(cuts):
            table.append(f"{cname}\t{writer}\t{r}-again\t{k}\t{cls}\t{rc}\t{why}")
            if cls != "new" or rc:
                print(f"  cut {k}: {cls}, e2fsck {rc}{': ' + why if why else ''}", flush=True)


HAND = {  # name: what the mount must say, or None for a list it must end
    "whole": None,
    "turns-back": "its orphan list does not end",
    "free": "its orphan list names an inode that is free",
    "reserved": "its orphan list names an inode that no file can have",
    "directory": "its orphan list names an inode with links that is no file",
}


def hand_list(rig, which, rows):
    """A list written by hand on the volume of the plain cases."""
    out = rig.work / "cut" / f"list-{which}"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    image = copy(rig.work / "fix" / "plain-ext4.img", out / "disk.img")
    (out / "g").write_bytes(content(3))
    debugfs(out, image, [f"write {out / 'g'} g"], write=True)
    check_clean(out, image)

    def number(path):
        return int(re.search(r"Inode: (\d+)", debugfs(out, image, [f"stat {path}"]))[1])
    f, g, lost = number("/f"), number("/g"), number("/lost+found")

    def put(ino, field, value):
        at = re.search(r"located at block (\d+), offset 0x([0-9a-f]+)", debugfs(out, image, [f"imap <{ino}>"]))
        with image.open("r+b") as disk:
            disk.seek(int(at[1]) * BS + int(at[2], 16) + field)
            disk.write(value.to_bytes(4, "little"))
    head = {"whole": f, "turns-back": f, "free": g + 1, "reserved": 5, "directory": lost}[which]
    if which == "whole":
        put(f, 4, FEW)
    elif which == "turns-back":
        put(f, 0x14, g)
        put(g, 0x14, f)
    with image.open("r+b") as disk:
        disk.seek(1024 + 0xE8)
        disk.write(head.to_bytes(4, "little"))
    before = digest(image)
    text = rig.pax(out / "read", image, ["mount /dev/vda /mnt ext4 ro", "stat /mnt/f", "umount /mnt"])
    got = answers(text)[0].get("mount /dev/vda /mnt ext4 ro", {})
    rc, fsck = tool(out, "e2fsck", "-fn", image, ok=None)
    want = HAND[which]
    if want is None:
        ok = got.get("rc") == 0 and rc == 0 and "0 deleted files freed, 1 file cut to size" in text and \
            dump_file(out, image, "/f", FEW) == content(PLAIN_N)[:FEW]
        said = f"mounted, the blocks past its size freed, e2fsck {rc}"
    else:
        ok = got.get("rc") == -1 and got.get("errno") == 22 and want in text and digest(image) == before
        said = f"refused, errno {got.get('errno')}, the disk {'as it was' if digest(image) == before else 'CHANGED'}"
    rows.append(("PASS" if ok else "FAIL", f"list-{which}", "hand", "pax", []))
    print(f"{'PASS' if ok else 'FAIL'} FC-list-{which} replayed-by=pax: {said}", flush=True)
    if not ok:
        print("  " + " / ".join(l for l in text.replace("\r", "").splitlines() if "ext2:" in l or "XRO" in l)[-600:], flush=True)
    shutil.rmtree(out)


def run(repo, work, named):
    every = cases() | {f"list-{w}": dict(kind="hand", base="plain-ext4", writers=()) for w in HAND}
    unknown = [c for c in named if c not in every]
    if unknown:
        raise ToolError(f"no such case: {unknown}")
    stops = (Path(work) / "stops.elf").exists()
    pick = {c: every[c] for c in (named or [c for c in every if stops or "stops" not in every[c]["writers"]])}
    rig = Rig(repo, Path(work).resolve())
    results = rig.work / "results"
    shutil.rmtree(results, ignore_errors=True)
    (results / "logs").mkdir(parents=True)
    print("NOTE FC-tools " + tool(rig.work, "mke2fs", "-V")[1].splitlines()[0], flush=True)
    pick = dict(sorted(pick.items(), key=lambda c: not c[1].get("stay")))  # Linux's own lists first
    if any(c.get("stay") for c in pick.values()):
        WANTED.add("linux")
    made = make_volumes(rig, list(dict.fromkeys(["plain-ext4"] + [c["base"] for c in pick.values()])))
    broken = [c for c in pick if pick[c]["base"] not in made]
    tails = set()
    rows, table = [], ["case\twriter\treader\tcut\tclass\te2fsck\tdetail"]
    threads = max(2, min(8, len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else 2))
    try:
        reader_row(rig, rows)
    except (ToolError, TypeError) as e:
        broken.append("reader")
        print(f"FC-ERROR reader: {e}", flush=True)
    try:
        with ThreadPoolExecutor(threads) as pool:
            for cname, case in pick.items():
                if case["kind"] == "hand" and cname not in broken:
                    try:
                        hand_list(rig, cname[5:], rows)
                    except (ToolError, TypeError) as e:
                        broken.append(cname)
                        print(f"FC-ERROR {cname}: {e}", flush=True)
                more = ("lister",) if rig.lister and case.get("steps") else ()
                for writer in case["writers"] + more if cname not in broken else ():
                    try:
                        run_case(rig, cname, case, writer, pool, rows, table, tails)
                    except ToolError as e:
                        broken.append(cname)
                        print(f"FC-ERROR {cname} {writer}: {e}", flush=True)
    finally:
        (results / "cuts.tsv").write_text("\n".join(table) + "\n")
    print(f"FC-COMPLETE cases={len(pick)} rows={len(rows)} broken={len(set(broken))}", flush=True)
    if broken:
        return 2
    return 1 if any(r[0] == "FAIL" for r in rows) else 0


def selftest():
    old = content(10)

    def cut(*zero, tail=False):
        b = bytearray(old)
        for k in zero:
            b[k * BS:(k + 1) * BS] = bytes(BS)
        if tail:
            b[FEW:2 * BS] = bytes(2 * BS - FEW)
        return bytes(b)

    def cls(data, to=FEW, size=None):
        return shrink_class(old, to, len(data) if size is None else size, data)[0]
    wrong = bytearray(old)
    wrong[5 * BS] ^= 1
    kept = bytearray(old)
    kept[10] = 0
    assert cls(old) == "old" and cls(old[:FEW]) == "new" and cls(b"", 0) == "new"
    assert cls(cut(tail=True)) == "tail" and cls(cut(9, 8, tail=True)) == "part" and cls(cut(9)) == "part"
    assert cls(cut(*range(10)), 0) == "part"
    assert cls(bytes(wrong)) == "other" and cls(bytes(kept)) == "other"
    assert shrink_class(old, FEW, len(old), cut(7, 8, 9))[1] == "3 of 10 blocks zero (7-9)"
    good = [("old", "", 0), ("old", "", 0), ("new", "", 0)]
    assert judge([], good)[:2] == (True, True)
    for bad in ([("old", "", 0)], [("old", "", 4), ("new", "", 0)], [("new", "", 0), ("old", "", 0), ("new", "", 0)],
                [("part", "", 0), ("new", "", 0)], [("tail", "", 0), ("new", "", 0)], []):
        assert not judge([], bad)[0], bad
    late = [("old", "", 0), ("tail", "", 0), ("new", "", 0)]
    assert judge([], late, True)[0] and not judge([], late)[0] and judge([], late)[1]
    assert not judge([], [("part", "", 0), ("new", "", 0)], True)[0] and not judge([], [("part", "", 0), ("new", "", 0)])[1]
    gone = cases()["unlink-wide"]
    whole = hashlib.sha256(content(WIDE_N)).hexdigest()
    for rest, want in (("XRO stat /mnt/f rc=-1 errno=2", "new"), ("XRO stat /mnt/f rc=-1 errno=5", "other"),
                       (f"XRO stat /mnt/f rc=0 errno=0 size=1\nXRO file /mnt/f rc=0 errno=0 sha256={whole}", "old"),
                       ("XRO stat /mnt/f rc=0 errno=0 size=1\nXRO file /mnt/f rc=0 errno=0 sha256=0", "other")):
        ops = answers("XRO mount /dev/vda /mnt ext4 ro rc=0 errno=0\n" + rest + "\n")
        assert state(gone, *ops[:2], None)[0] == want, rest
    assert not judge(["trunc: errno 28"], good)[0] and not judge([], good[:2])[1]
    case = cases()["grow-create"]
    text = "XRO mount /dev/vda /mnt ext4 ro rc=0 errno=0\r\nXRO stat /mnt/d rc=0 errno=0 mode=40755 size=%d nlink=2\n"
    text += "XRO stat /mnt/src rc=0 errno=0 mode=100644 size=0 nlink=1\n%sXRO list /mnt/d rc=0 errno=0 count=0\nXRO-END\n"

    def grown(size, n):
        ents = "".join(f"XRO ent /mnt/d {name(k)}\n" for k in range(1, n + 1))
        ops, names, end = answers(text % (size, ents))
        assert end
        return state(case, ops, names, None)[0]
    assert grown(BS, 56) == "old" and grown(2 * BS, 57) == "new"
    assert grown(2 * BS, 56) == "other" and grown(BS, 57) == "other" and grown(BS, 55) == "other"
    link = cases()["link-full"]
    head = "XRO mount /dev/vda /mnt ext4 ro rc=0 errno=0\nXRO readlink /mnt/slow "
    for rest, want in ((f"rc=0 errno=0 len=200 target={TARGET}", "new"), ("rc=-1 errno=2", "old"),
                       ("rc=-1 errno=5", "other"), ("rc=0 errno=0 len=3 target=ttt", "other")):
        assert state(link, *answers(head + rest + "\n")[:2], None)[0] == want, rest
    refused = answers("XRO mount /dev/vda /mnt ext4 ro rc=-1 errno=22\n")
    assert state(link, *refused[:2], None)[0] == "refused"
    was, now = content(4), content(8)
    assert run_class(was, now, 4 * BS, was) == ("old", "") and run_class(was, now, 8 * BS, now) == ("new", "")
    assert run_class(was, now, 6 * BS, now[:6 * BS]) == ("short", f"size {6 * BS}")
    for size, data in ((8, now[:5 * BS] + OTHERS + now[6 * BS:]), (8, now[:7 * BS] + bytes(BS)), (6, now[:5 * BS] + OTHERS), (3, was[:3 * BS]), (8, now[:6 * BS])):
        assert run_class(was, now, size * BS, data)[0] == "other", (size, len(data))
    assert "not written to it: 5" in run_class(was, now, 8 * BS, now[:5 * BS] + OTHERS + now[6 * BS:])[1]
    rises = [("old", "", 0), ("short", f"size {5 * BS}", 0), ("short", f"size {6 * BS}", 0), ("new", "", 0)]
    assert judge([], rises, short=True, grows=True)[0] and not judge([], rises, short=True)[0] and not judge([], rises)[0]
    assert not judge([], [rises[0], rises[2], rises[1], rises[3]], short=True, grows=True)[0] and not judge([], [rises[1], rises[0], rises[3]], short=True, grows=True)[0]
    assert wrote(link, {}) and len(cases()) == 36
    assert fstab(["mount /dev/vda /mnt ext4 rw"]) == "/dev/vda /mnt ext4 rw 0 0\n" and fstab(["mount /dev/vda /mnt ext4 rw sync"]) == "/dev/vda /mnt ext4 rw,sync 0 0\n"
    assert fstab(["mount dev /dev devtmpfs rw"]) == "" and write_plan(cases()["shrink-ext4-pair-zero" + THROUGH])[0].endswith(" rw sync")
    mode_said("x", ["mount /dev/vda /mnt ext4 rw"], "fstab: /dev/vda on /mnt: ext4, read-write, data=ordered\r\n")
    for plan, text in (("rw", "fstab: /dev/vda on /mnt: ext4, read-write, data=ordered, write-through\n"), ("rw sync", "fstab: /dev/vda on /mnt: ext4, read-write\n"), ("rw", "")):
        try:
            mode_said("x", ["mount /dev/vda /mnt ext4 " + plan], text)
        except ToolError:
            continue
        raise AssertionError("a volume written otherwise passed")
    assert cls(old[:5 * BS]) == "short" and cls(cut(tail=True)[:5 * BS]) == "short" and cls(old[:5 * BS + 1]) == "other"
    assert cls(cut(4)[:5 * BS]) == "other" and cls(old[:3 * BS], 0) == "short"
    down = [("old", "", 0), ("short", "size 8192", 0), ("short", "size 4096", 0), ("new", "", 0)]
    assert judge([], down, short=True)[0] and not judge([], down)[0] and not judge([], down)[1]
    assert not judge([], [down[2], down[1], down[3]], short=True)[0] and not judge([], [down[1], down[0], down[3]], short=True)[0]
    assert not judge([], [("part", "", 0), ("new", "", 0)], short=True)[0]
    head = b"".join(w.to_bytes(4, "big") for w in (MAGIC, 4, 0, BS, 16, 1, 1, 0, 0, 0, 0)) + bytes(BS - 44)
    a, b, z = b"a" * BS, b"b" * BS, bytes(BS)

    def says(*log, start=1):
        blocks = hand_log(head, *log)
        ring = [blocks[0][:28] + start.to_bytes(4, "big") + blocks[0][32:]] + [z] * 15
        for k, x in enumerate(blocks[1:]):
            ring[1 + (start - 1 + k) % 15] = x
        return newest(b"".join(ring), z)
    for start in (1, 14, 15):
        assert says(([(5, a), (0, b)], [], True), start=start) == (b, "log")
        assert says(([(0, a)], [], True), ([(0, b)], [], True), start=start) == (b, "log")
        assert says(([(0, a)], [], True), ([(0, b)], [], False), start=start) == (a, "log")
        assert says(([(0, a)], [], True), ([(5, b)], [0], True), start=start) == (z, "home")
        assert says(([(0, a)], [], True), ([(0, b)], [0], True), start=start) == (z, "home")
        assert says(([(0, a)], [0], True), ([(0, b)], [], True), start=start) == (b, "log")
        assert says(([(5, a)], [], True), start=start) == (z, "home")
    assert newest(head + z * 15, a) == (a, "home")
    leak = ("e2fsck 1.47.0 (5-Feb-2023)\nPass 1: Checking inodes, blocks, and sizes\nDeleted inode 12 has zero dtime.  Fix? no\n\n"
            "Pass 5: Checking group summary information\nBlock bitmap differences:  -(32766--32767) -65535\nFix? no\n\n"
            "Inode bitmap differences:  -12\nFix? no\n\n\n/w/a.img: ********** WARNING: Filesystem still has errors **********\n\n"
            "/w/a.img: 12/4320 files (0.0% non-contiguous), 1542/2949120 blocks\n")
    assert nameless(leak) and not nameless("")
    for a, b in ((" -65535", " +65535"), ("differences:  -12", "differences:  -13"), ("differences:  -12", "differences:  -12 -13"),
                 ("Pass 5", "Entry 'f' in / (2) has deleted/unused inode 12.  Clear? no\nPass 5"),
                 ("Pass 5", "Free blocks count wrong (1, counted=2).\nPass 5"), ("Deleted inode 12 has zero dtime.  Fix? no\n", ""),
                 ("Pass 5", "Inode 12, i_size is 0, should be 4096.  Fix? no\nPass 5")):
        assert a in leak and not nameless(leak.replace(a, b)), b
    assert lists_well(True, 2, 2, True) and lists_well(False, 0, 0, True)
    assert not lists_well(True, 1, 0, True)  # what a reader blind to the log counted on Linux's cuts of open-one
    assert not lists_well(True, 0, 0, True) and not lists_well(False, 1, 1, True) and not lists_well(False, 0, 0, False)
    print("PASS FC-selftest: the classes, the judge and thirty-six cases")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["selftest"]:
            selftest()
        elif len(sys.argv) >= 4 and sys.argv[1] == "run":
            sys.exit(run(sys.argv[2], sys.argv[3], sys.argv[4:]))
        elif len(sys.argv) == 4 and sys.argv[1] == "fault":
            fault(sys.argv[2], sys.argv[3])
        elif len(sys.argv) >= 5 and sys.argv[1] == "volumes":
            sys.exit(volumes(sys.argv[2], sys.argv[3], sys.argv[4:]))
        else:
            sys.exit(__doc__)
    except ToolError as e:
        print(f"FC-ERROR {e}", flush=True)
        sys.exit(2)
