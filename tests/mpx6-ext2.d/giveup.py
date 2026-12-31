#!/usr/bin/env python3
"""pax#923: a disk that refuses writes. What is given up, counted and reported, and what must never happen.

    giveup.py KERNEL WORK --label NAME [--rows ROW,...] [--accel auto|kvm|tcg] [--firmware bios|uefi]
    giveup.py --selftest
    giveup.py --images DIR      (the rows' images with the real e2fsprogs; QEMU takes each rule file)

Each boot: /m on vda (the failing disk; QEMU blkdebug refuses writes to the blocks the row names, EIO), /other on vdb
(healthy, mapped.py's files), both from /etc/fstab (write-back). The probe is giveup.c. Rows:
  count-256k-1   /m/f, 256 KiB, its 64 data blocks refused (from debugfs bmap: no indirect or metadata block). The
                 probe rewrites it in place and fsyncs it (the first refusal), reads /proc 7.5 s on, waits five
                 flusher turns, reads /other, then fsync and syncfs twice each. COUNT: the kernel's give-up lines
                 for vda add up to 64 and /proc/pax-io says "io-given-up vda 64". EARLY: nothing given up 7.5 s
                 after the refusal (a refused write is kept three turns, 10 s at the least). FSYNC: all four answer
                 -1 errno 5. OTHER: the read right. After the halt, IMAGE: e2fsck -fn asks to fix nothing (the
                 volume is left not clean by design); DATA: the image's /f is its old bytes (what the disk holds);
                 INODE: /f's mtime on the image, set to 2000-01-01 before the boot (so the rewrite's own mtime,
                 the guest's clock, cannot fall in the same second), is another after the halt: the inode's block,
                 which a run writes after the data and is not refused, reached the disk, not given up with them.
  one-256k-1     as count, but only /f's data block 20 refused (inside the first 128 KiB request). COUNT: 1 (a block
                 written with a refused one, or held behind it in its run, is not refused itself); EARLY, FSYNC,
                 OTHER, IMAGE, INODE as count; DATA: the image's /f holds the new bytes but in block 20, which is
                 old.
  writes-6m-N    /m/f, 6 MiB, every data block refused; rewritten in 64 KiB writes; /other read at once and after 1,
                 3 and 5 turns; /other/hello run. OTHER-*, EXEC, NOBUF; COUNT against the bytes the writes returned
                 (blocks = bytes / 4096); FSYNC: -1 errno 5; IMAGE as count.
  merged-256k-1  as one, but the refusing disk on AHCI, /dev/sda (QEMU ahci and ide-hd over blkdebug; /other is
                 virtio, vda). PAX sends an AHCI disk up to 32 blocks a request, so block 20 is refused inside a
                 request of several: the lines, /proc and the books name sda. MERGED: sda's writes average more
                 than one block a request (the row reaches the merged case at all); the rest as one.
  meta-1         /m/f, 256 KiB, its inode table block refused (debugfs imap), not its data. The probe rewrites it
                 and fsyncs it, waits five turns, reads /other, then creates /m/new, opens /m/f to write a block,
                 fsyncs and syncfs twice. COUNT: 1. RO: ext2's line names vda, the block and "an inode table block",
                 and says the volume is read-only until it is unmounted; the disk refused it twice, and nothing of the
                 volume's metadata is written after (stop.py). EROFS: the create, and the open or the
                 write, answer EROFS. FSYNC, OTHER, IMAGE as count. DATA: the image's /f holds the new bytes (the
                 data landed). LOST: /f's mtime on the image is still the aged one (2000-01-01, set as for count's
                 INODE): the inode's block is what was lost.
  passing-1      /m/f, 256 KiB; one rule, `once`, on its first data block: refused once, then healed. fsync and
                 syncfs after two turns all answer 0; nothing given up; the image holds the bytes written.
  rename-1       /m/d holds a, b and g; /m/d's directory block refused. The probe renames b over a, fsyncs /m/d and
                 syncfs, waits five turns. OP: the rename answered 0. FSYNC: both answer -1 errno 5. IMAGE: e2fsck -fn
                 names no deleted inode (the inode the rename would have freed is still the one `a` names on the disk, so
                 it must not be freed there). NAMES, a second boot with no fault: each of a, b and g opens and reads a
                 file's bytes, or answers ENOENT; any other answer is bad.
  unlink-1       the same directory, its block refused; the probe removes g. Bounds as rename-1.
  data-1         no metadata refused: /f's one data block is. The probe makes /m/d/new and fsyncs it, rewrites /m/f and
                 fsyncs it (refused), then removes new. Bounds as rename-1: a refused data block has metadata behind
                 it in the same run, and new's inode must not be freed on the disk under its name.
  data-2         a file still being written is refused: the probe makes /m/d/new (one block) and fsyncs it, writes
                 /m/d/go (1.3 MiB, the free blocks after new's refused) and fsyncs it (refused), then removes new and
                 go, as a program cleaning up what it made. Bounds as rename-1.
  data-3         as data-2 with nothing made first: /m/d/go is 8 KiB, the first free blocks refused; the probe then
                 removes g and go.
  jnl-1          ext3: /m/d's directory block refused at home. The probe creates d/new and fsyncs it and d (the
                 commit), reads /other's 4 MiB, unmounts and mounts /other again (its pages and buffers let go, so
                 the next pass reaches the disk), three passes in all, so the cache's hand writes d's committed block
                 home early (refused) and sweeps the cache again after; then waits five turns. PRESSURE: both
                 remounts answered 0 and vdb was read at least three times over (its halt line: 24576 sectors or more),
                 so the hand did sweep again: a row that never pressed the cache judges nothing. GIVEN: that block
                 given up (a line, /proc). TWICE: vda's errors at the halt are 2, the only refused block's two
                 writes: the hand's run home and the one retry the hand makes alone, under the lock, before it holds
                 the block for its give-up (1: never retried, as the journal's failed syncs write nothing; 3 or
                 more: retried at every turn of the hand). A second boot, no fault, reads d/new: REPLAY, the
                 committed entry there; IMAGE, e2fsck -fn clean after it.
Every row, REQUEUE: no "a refused write was queued again" line in the serial. kernel/block says it when a write its
disk refused is handed to the queue again, where the queue's request would hold it whenever `victim` looked for one
to give up, so a disk that refuses writes would fill the cache (NOBUF's line first).
END is bad when the row did not run as designed (no DONE or halt, a panic, a driving problem, the fault never seen).
The session, image and ISO helpers are mapped.py's.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
M = runpy.run_path(str(HERE / "mapped.py"))
MIB = M["MIB"]
KIB = 1024
ROWS = ["count-256k-1", "one-256k-1", "merged-256k-1", "writes-6m-1", "writes-6m-4", "meta-1", "passing-1", "rename-1",
        "unlink-1", "data-1", "data-2", "data-3", "jnl-1"]
NAMES = ("a", "b", "g", "new")  # the directory of rename-1, unlink-1 and data-1; `new` is data-1's
ONE_AT = 20 # one-256k-1's refused block: /f's logical block 20, inside the first 32-block (128 KiB) request


def guest_pattern(n, t, off=0):
    """giveup.c's `fill`."""
    return bytes(((off + i) * 7 + t) & 255 for i in range(n))


def data_blocks(img, path, count):
    """The physical blocks of `path`'s first `count` logical blocks (debugfs bmap), in order."""
    cmds = img.parent / "bmap.cmds"
    cmds.write_text("".join(f"bmap {path} {i}\n" for i in range(count)))
    out = M["run"](["debugfs", "-f", cmds, img])
    cmds.unlink()
    nums = [int(line.strip()) for line in out.splitlines() if line.strip().isdigit()]
    if len(nums) != count or 0 in nums:
        raise RuntimeError(f"bmap of {path}: {len(nums)} blocks for {count}")
    return nums


def rules(blocks, once=False):
    extra = 'once = "on"\n' if once else ""
    return "".join(f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nsector = "{b * 8}"\n'
                   f'immediately = "off"\n{extra}\n' for b in blocks)


def free_blocks(img, count):
    """The volume's first `count` free blocks (debugfs ffb), in order: where the next files' bytes go."""
    out = M["run"](["debugfs", "-R", f"ffb {count}", img])
    nums = [int(w) for w in out.split(":")[-1].split() if w.isdigit()]
    if len(nums) != count:
        raise RuntimeError(f"ffb {count}: {out.strip()[:120]}")
    return nums


def fail_disk(scn):
    """The refusing disk's name in PAX's lines: merged's is AHCI (sda); every other row's is virtio (vda)."""
    return "sda" if scn == "merged" else "vda"


def inode_block(img, path):
    """The block holding `path`'s inode (debugfs imap)."""
    m = re.search(r"located at block (\d+)", M["run"](["debugfs", "-R", f"imap {path}", img]))
    if not m:
        raise RuntimeError(f"imap of {path}: no block")
    return int(m[1])


def fail_volume(d, row):
    """(image, fs, rule text) for the row's failing disk."""
    scn = scenario(row)
    seed = d / "fseed"
    seed.mkdir()
    (seed / "which").write_text("fail\n")
    fs = "ext3" if scn == "jnl" else "ext2"
    if scn in ("rename", "unlink", "data", "going", "gone"):
        (seed / "d").mkdir()
        if scn == "data":
            (seed / "f").write_bytes(M["pattern"](4096, ord("h")))
        for name in NAMES[:3]:
            (seed / "d" / name).write_text(f"{name}\n")
    elif scn == "jnl":
        (seed / "d").mkdir()
        (seed / "d" / "old").write_text("old\n")
    else:
        size = 6 * MIB if scn == "writes" else 256 * KIB # count, one, meta and passing: 256 KiB
        (seed / "f").write_bytes(M["pattern"](size, ord("h")))
    img = d / "fail.img"
    with img.open("wb") as f:
        f.truncate(24 * MIB)
    opts = ["-q", "-F", "-t", fs, "-b", "4096", "-E", "nodiscard"] + (["-J", "size=4"] if fs == "ext3" else [])
    M["run"](["mke2fs", *opts, "-d", seed, img])
    shutil.rmtree(seed)
    if scn == "going":
        text = rules(free_blocks(img, 4)[1:])
    elif scn == "gone":
        text = rules(free_blocks(img, 2))
    elif scn == "data":
        text = rules(data_blocks(img, "/f", 1))
    elif scn in ("jnl", "rename", "unlink"):
        out = M["run"](["debugfs", "-R", "blocks /d", img])
        text = rules([int(w) for w in out.split() if w.isdigit()])
    elif scn == "passing":
        text = rules(data_blocks(img, "/f", 1), once=True)
    elif scn in ("one", "merged"):
        text = rules(data_blocks(img, "/f", ONE_AT + 1)[ONE_AT:])
    elif scn == "meta":
        text = rules([inode_block(img, "/f")])
    else:
        n = (6 * MIB if scn == "writes" else 256 * KIB) // 4096
        text = rules(data_blocks(img, "/f", n))
    return img, fs, text


def e2fsck(img, keep=None):
    """(exit code, its last three lines); with `keep`, the whole answer written there."""
    argv = ["e2fsck", "-fn", str(img)]
    if os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(M["TOOLS"] / "e2fs"), str(img.parent), *argv]
    r = subprocess.run(argv, capture_output=True, text=True)
    if keep is not None:
        keep.write_text(f"exit {r.returncode}\n{r.stdout}{r.stderr}")
    return r.returncode, " | ".join((r.stdout + r.stderr).strip().splitlines()[-3:])


def fsck_questions(text):
    """The questions e2fsck -n answered no to ("Fix? no", "Clear? no", ...): each one a thing it would change."""
    return re.findall(r"^.*\?[ \t]+no[ \t]*$", text, re.M)


OLD_MTIME = 946684800 # 2000-01-01 00:00:00 UTC: /f's mtime on the image before a boot that checks INODE


def age_mtime(img):
    """/f's mtime on the image set long before any boot (debugfs set_inode_field; the first spelling of the time this
    debugfs takes, read back): the mtime read back. A rewrite's mtime is the guest's clock, which can fall in the
    same second as the image's making, and INODE would not see the inode land."""
    for value in (f"@{OLD_MTIME}", "20000101000000", "200001010000"):
        try:
            M["run"](["debugfs", "-w", "-R", f"set_inode_field /f mtime {value}", img])
        except RuntimeError:
            continue
        now = mtime(img)
        if now is not None and int(now, 16) < 0x4b3d3b00: # before 2010
            return now
    raise RuntimeError("debugfs set_inode_field could not age /f's mtime")


def mtime(img):
    """/f's mtime on the image (debugfs stat), or None."""
    m = re.search(r"^\s*mtime:\s+0x([0-9a-f]+)", M["run"](["debugfs", "-R", "stat /f", img]), re.M)
    return m[1] if m else None


def image_reads(d, img, scn):
    """The host's reads of the image after the halt (count, one, writes): e2fsck, and /f against what the row
    expects there (count, one)."""
    extra = {}
    keep = d / "fsck.txt"
    extra["fsck"], extra["fsck_tail"] = e2fsck(img, keep)
    extra["questions"] = fsck_questions(keep.read_text())
    if scn in ("count", "one", "merged", "meta"):
        dump = d / "f.out"
        M["run"](["debugfs", "-R", f"dump /f {dump}", img])
        got = dump.read_bytes()
        dump.unlink()
        old = M["pattern"](256 * KIB, ord("h"))
        new = guest_pattern(256 * KIB, ord("c"))
        if scn == "count":
            want = old
        elif scn == "meta":
            want = new
        else:
            at = ONE_AT * 4096
            want = new[:at] + old[at:at + 4096] + new[at + 4096:]
        extra["data"] = got == want
        extra["data_wrong"] = [i for i in range(64) if got[i * 4096:(i + 1) * 4096] != want[i * 4096:(i + 1) * 4096]][:8]
        extra["mtime_after"] = mtime(img)
    return extra


def facts(text, disk="vda"):
    f = {"ops": {m[0]: (int(m[1]), int(m[2])) for m in re.findall(r"^GIVE op (\w+) rc=(-?\d+) errno=(\d+)$", text, re.M)},
         "reads": {m[0]: m[1:] for m in re.findall(
             r"^GIVE read (\w+) bytes=(\d+) errno=(\d+) right=(\d) ms=(\d+) at=(\d+)$", text, re.M)},
         "wrote": re.findall(r"^GIVE wrote bytes=(\d+) errno=(-?\d+)", text, re.M),
         "exec": re.findall(r"^GIVE exec status=(-?\d+)", text, re.M),
         "given": sum(int(n) for n in re.findall(rf"^block: {disk}: (\d+) blocks given up", text, re.M)),
         "proc": re.findall(r"^PROC io-given-up (.*)$", text, re.M),
         "early": re.findall(r"^PROC-EARLY io-given-up (.*)$", text, re.M),
         "ro": re.findall(rf"^ext2: {disk}: block (\d+), ([a-z ,]+?), refused by the disk: the volume is "
                          r"read-only until it is unmounted$", text, re.M),
         "nobuf": len(re.findall(r"no buffer to be had", text)),
         "requeued": len(re.findall(r"a refused write was queued again", text)),
         "errors": re.findall(rf"^block: {disk}: \d+ reads \(\d+ sectors\), \d+ writes \(\d+ sectors\), \d+ flushes, "
                              r"(\d+) errors", text, re.M),
         "writes": re.findall(rf"^block: {disk}: \d+ reads \(\d+ sectors\), (\d+) writes \((\d+) sectors\)", text, re.M),
         "other_sectors": re.findall(r"^block: vdb: \d+ reads \((\d+) sectors\)", text, re.M),
         "remounts": re.findall(r"^GIVE remount other umount=(-?\d+) errno=\d+ mount=(-?\d+) errno=\d+$", text, re.M),
         "cache": re.findall(r"cache \d+ buffers, .* (\d+) dirty, policy (\S+)$", text, re.M),
         "check": re.findall(r"^GIVE check open=(-?\d+) right=(\d)$", text, re.M),
         "names": {m[0]: m[1:] for m in re.findall(r"^GIVE name (\w+) open=(-?\d+) errno=(\d+) right=(\d)$", text, re.M)},
         "done": bool(re.search(r"^GIVE DONE$", text, re.M)),
         "halt": bool(re.search(r"^halt$", text, re.M)),
         "panic": "PANIC" in text}
    return f


def proc_count(f, which="proc", disk="vda"):
    """`disk`'s count in /proc's io-given-up lines (`which`: the end's, or "early"); 0 when it says none."""
    for line in f[which]:
        m = re.match(rf"{disk} (\d+)$", line.strip())
        if m:
            return int(m[1])
    return 0


def judge(row, text, extra=None, problem=""):
    """[(bound, verdict, facts)]; `extra` holds the host's reads of the image (passing, jnl)."""
    extra = extra or {}
    scn = scenario(row)
    disk = fail_disk(scn)
    f = facts(text, disk)
    out = []

    def bound(name, ok, fact):
        out.append((name, "ok" if ok else "bad", fact))

    def want_ops(names, rc):
        bad = [f"{n}={f['ops'].get(n)}" for n in names if f["ops"].get(n) != rc]
        if bad and "open" in f["ops"]:
            bad.append(f"open={f['ops']['open']}") # the file never opened: no fsync was made
        return not bad, "; ".join(bad) or f"all {rc}"

    def image():
        q = extra.get("questions")
        bound("IMAGE", extra.get("fsck") in (0, 4) and q == [],
              f"e2fsck={extra.get('fsck')} questions={len(q) if q is not None else None} {(q or [''])[0][:80]} "
              f"{extra.get('fsck_tail', '')}".strip())

    if scn in ("count", "one", "merged", "writes", "meta"):
        wrote = int(f["wrote"][-1][0]) if f["wrote"] else 0
        expect = {"count": 64, "one": 1, "merged": 1, "meta": 1}.get(scn, wrote // 4096)
        bound("COUNT", f["given"] == expect and proc_count(f, disk=disk) == expect and expect > 0,
              f"lines={f['given']} proc={f['proc']} expected={expect} disk={disk}")
        image()
    if scn == "merged":
        w = f["writes"][-1] if f["writes"] else None
        bound("MERGED", w is not None and int(w[0]) > 0 and int(w[1]) > 8 * int(w[0]), f"{disk} writes={w}")
    if scn in ("count", "one", "merged"):
        bound("EARLY", f["early"] != [] and proc_count(f, "early", disk) == 0, f"early={f['early']} fsync0={f['ops'].get('fsync0')}")
        ok, fact = want_ops(["fsync1", "fsync2", "syncfs1", "syncfs2"], (-1, 5))
        bound("FSYNC", ok, fact)
        r = f["reads"].get("other")
        bound("OTHER", r is not None and r[0] == str(MIB) and r[2] == "1", f"{r}")
        bound("DATA", extra.get("data") is True, f"image_right={extra.get('data')} wrong_blocks={extra.get('data_wrong')}")
        was, now = extra.get("mtime_before"), extra.get("mtime_after")
        bound("INODE", was is not None and now is not None and now != was, f"mtime before=0x{was} after=0x{now}")
    if scn == "meta":
        blk = extra.get("meta_block")
        bound("RO", len(f["ro"]) == 1 and f["ro"][0] == (str(blk), "an inode table block"), f"lines={f['ro']} block={blk}")
        ops = f["ops"]
        bound("EROFS", ops.get("create") == (-1, 30) and (ops.get("openw") == (-1, 30) or ops.get("write") == (-1, 30)),
              f"create={ops.get('create')} openw={ops.get('openw')} write={ops.get('write')}")
        ok, fact = want_ops(["fsync1", "fsync2", "syncfs1", "syncfs2"], (-1, 5))
        bound("FSYNC", ok, fact)
        r = f["reads"].get("other")
        bound("OTHER", r is not None and r[0] == str(MIB) and r[2] == "1", f"{r}")
        bound("DATA", extra.get("data") is True, f"image_right={extra.get('data')} wrong_blocks={extra.get('data_wrong')}")
        was, now = extra.get("mtime_before"), extra.get("mtime_after")
        bound("LOST", was is not None and now == was, f"mtime before=0x{was} after=0x{now}")
    if scn == "writes":
        for w in ("at0", "after1", "after3", "after5"):
            r = f["reads"].get(w)
            bound(f"OTHER-{w}", r is not None and r[0] == str(MIB) and r[2] == "1",
                  f"bytes={r[0]} errno={r[1]} at_ms={r[4]}" if r else "no read")
        bound("EXEC", f["exec"] == ["0"], f"status={f['exec']}")
        bound("NOBUF", f["nobuf"] == 0, f"lines={f['nobuf']}")
        out.append(M["once"](text)) # /other's disk was not asked for each block again and again (mapped.py)
        ok, fact = want_ops(["fsync1"], (-1, 5))
        bound("FSYNC", ok, fact)
    if scn == "passing":
        ok, fact = want_ops(["latefsync1", "latefsync2", "latesyncfs1", "latesyncfs2"], (0, 0))
        bound("FSYNC0", ok, fact)
        bound("NOGIVE", f["given"] == 0 and proc_count(f) == 0, f"lines={f['given']} proc={f['proc']}")
        bound("DATA", extra.get("data") is True, f"image_bytes_right={extra.get('data')}")
    if scn in ("rename", "unlink", "data", "going", "gone"):
        bound("OP", f["ops"].get(scn) == (0, 0), f"{scn}={f['ops'].get(scn)}")
        ok, fact = want_ops(["fsync1", "syncfs1"], (-1, 5))
        bound("FSYNC", ok, fact)
        said = extra.get("fsck_text")
        dead = re.findall(r"^.*has deleted/unused inode.*$", said or "", re.M)
        bound("IMAGE", said is not None and extra.get("fsck") in (0, 4) and not dead,
              f"e2fsck={extra.get('fsck')} {dead[:2]}")
        names = extra.get("names", {})
        # (open, errno, right): a file read whole, or no such name
        wrong = [f"{n}={names.get(n)}" for n in NAMES
                 if names.get(n) not in (("0", "0", "1"), ("-1", "2", "0"))]
        bound("NAMES", not wrong, "; ".join(wrong) or "each a file or absent")
    if scn == "jnl":
        ok, fact = want_ops(["fsyncnew", "fsyncdir"], (0, 0))
        bound("COMMIT", ok, fact)
        # the committed block written home early and refused, then given up: the journal fails, its log kept
        bound("GIVEN", f["given"] >= 1 and proc_count(f) >= 1, f"lines={f['given']} proc={f['proc']}")
        osec = int(f["other_sectors"][-1]) if f["other_sectors"] else None
        bound("PRESSURE", f["remounts"] == [("0", "0"), ("0", "0")] and osec is not None and osec >= 3 * 8192,
              f"remounts={f['remounts']} vdb_sectors={osec} (three passes of 4 MiB: 24576 or more)")
        jerr = int(f["errors"][-1]) if f["errors"] else None
        bound("TWICE", jerr == 2, f"{disk}_errors={jerr} (the hand's run home and its one retry: 2)")
        bound("REPLAY", extra.get("check") == [("0", "1")], f"second_boot={extra.get('check')}")
        bound("IMAGE", extra.get("fsck") == 0, f"e2fsck={extra.get('fsck')} {extra.get('fsck_tail', '')}")
    bound("REQUEUE", f["requeued"] == 0, f"lines={f['requeued']}")
    errors = int(f["errors"][-1]) if f["errors"] else 0
    seen = errors > 0
    policy = f["cache"][-1][1] if f["cache"] else None
    if not f["done"] or not f["halt"] or f["panic"] or problem or not seen or policy != "write-back":
        out.append(("END", "bad", f"done={f['done']} halt={f['halt']} panic={f['panic']} {disk}_errors={errors} "
                                  f"policy={policy} {problem}".strip()))
    fact = f"dirty_at_halt={f['cache'][-1][0] if f['cache'] else None} {disk}_errors={errors} wrote={f['wrote']}"
    return out, fact


def boot_once(args, d, kernel, commands, devices, table, name):
    sub = d / name
    sub.mkdir()
    (sub / "fstab").write_text(table)
    files = ["/m/", "/other/", f"/etc/fstab={sub / 'fstab'}:644", f"/bin/giveup={args.work / 'giveup'}:755"]
    iso = M["make_iso"](sub, kernel, commands, files)
    guest = M["Session"](sub, args, iso, devices)
    problem = ""
    try:
        guest.connect()
        guest.wait(r"^GIVE DONE$", M["BOOT_S"])
        guest.wait(r"^halt$", 120)
    except Exception as exc:
        problem = repr(exc)[:300]
    finally:
        try:
            guest.close()
        except Exception as exc:
            (sub / "close.txt").write_text(repr(exc))
    return guest.text(), problem


def scenario(row):
    """The row's scenario: data-2 and data-3 have their own, `going` and `gone`."""
    return {"data-2": "going", "data-3": "gone"}.get(row, row.split("-")[0])


def boot(args, row):
    cpus = row.split("-")[-1]
    cpus = "1" if row in ("data-2", "data-3") else cpus
    scn = scenario(row)
    d = args.work / row
    d.mkdir()
    other = M["other_image"](d, args.work / "giveup")
    img, fs, text_rules = fail_volume(d, row)
    cfg = d / "fault.cfg"
    cfg.write_text(text_rules)
    table = f"/dev/vda /m {fs} defaults 0 0\n/dev/vdb /other ext2 defaults 0 0\n"
    tail = ["-drive", f"file={other},format=raw,if=none,id=other", "-device", "virtio-blk-pci,drive=other"]
    front = ["-device", "virtio-blk-pci,drive=fail"]
    if scn == "merged":
        # the refusing disk on AHCI (sda); /other the only virtio disk (vda)
        table = f"/dev/sda /m {fs} defaults 0 0\n/dev/vda /other ext2 defaults 0 0\n"
        front = ["-device", "ahci,id=ca", "-device", "ide-hd,bus=ca.0,drive=fail"]
    devices = ["-smp", cpus, "-drive", f"file=blkdebug:{cfg}:{img},format=raw,if=none,id=fail", *front, *tail]
    probe = "count" if scn in ("one", "merged") else scn  # `going` and `gone` name their own
    before = age_mtime(img) if scn in ("count", "one", "merged", "meta") else None
    meta_block = inode_block(img, "/f") if scn == "meta" else None
    text, problem = boot_once(args, d, args.kernel, [f"/bin/giveup {probe}"], devices, table, "boot1")
    extra = {}
    if scn in ("count", "one", "merged", "writes", "meta"):
        extra = image_reads(d, img, scn)
        extra["mtime_before"] = before
        extra["meta_block"] = meta_block
    if scn == "passing":
        dump = d / "f.out"
        M["run"](["debugfs", "-R", f"dump /f {dump}", img])
        extra["data"] = dump.read_bytes() == guest_pattern(256 * KIB, ord("p"))
        dump.unlink()
    if scn in ("rename", "unlink", "data", "going", "gone"):
        keep = d / "fsck.txt"
        extra["fsck"], extra["fsck_tail"] = e2fsck(img, keep)
        extra["fsck_text"] = keep.read_text()
        plain = ["-smp", cpus, "-drive", f"file={img},format=raw,if=none,id=fail", "-device", "virtio-blk-pci,drive=fail",
                 *tail]
        text2, problem2 = boot_once(args, d, args.kernel, ["/bin/giveup names"], plain, table, "boot2")
        extra["names"] = facts(text2)["names"]
        if problem2:
            problem = (problem + " second boot: " + problem2).strip()
    if scn == "jnl":
        plain = ["-smp", cpus, "-drive", f"file={img},format=raw,if=none,id=fail", "-device", "virtio-blk-pci,drive=fail",
                 *tail]
        text2, problem2 = boot_once(args, d, args.kernel, ["/bin/giveup check"], plain, table, "boot2")
        extra["check"] = re.findall(r"^GIVE check open=(-?\d+) right=(\d)$", text2, re.M)
        extra["fsck"], extra["fsck_tail"] = e2fsck(img)
        if problem2:
            problem = (problem + " second boot: " + problem2).strip()
    (d / "image.txt").write_text(repr(extra) + "\n")
    img.unlink()
    other.unlink()
    return text, extra, problem


def check_images(d):
    bad = []
    d.mkdir(parents=True, exist_ok=False)
    for row in ROWS:
        sub = d / row
        sub.mkdir()
        img, fs, text = fail_volume(sub, row)
        if row.split("-")[0] in ("count", "one", "merged", "meta"):
            try:
                age_mtime(img) # the real debugfs takes it, and e2fsck below finds the image clean after
            except RuntimeError as exc:
                bad.append(f"{row}: {exc}")
        code, tail = e2fsck(img)
        if code != 0:
            bad.append(f"{row}: e2fsck {code} {tail}")
        n = text.count("[inject-error]")
        want = {"count": 64, "one": 1, "merged": 1, "meta": 1, "writes": 1536, "passing": 1}.get(row.split("-")[0])
        if row.split("-")[0] in ("rename", "unlink", "data"):
            want = {"data-2": 3, "data-3": 2}.get(row, 1)
        if want is not None and n != want:
            bad.append(f"{row}: {n} rules for {want}")
        if row.startswith("jnl") and n < 1:
            bad.append(f"{row}: no rule for d")
        cfg = sub / "fault.cfg"
        cfg.write_text(text)
        r = subprocess.run(["qemu-system-x86_64", "-machine", "none", "-nodefaults", "-display", "none", "-monitor",
                            "stdio", "-drive", f"file=blkdebug:{cfg}:{img},format=raw,if=none,id=fail"],
                           input="quit\n", capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            bad.append(f"{row}: QEMU refused the rule file: {(r.stdout + r.stderr)[-200:]!r}")
        img.unlink()
    return bad


def selftest():
    bad = []
    good_count = ("GIVE wrote bytes=262144 errno=0\nGIVE op fsync0 rc=-1 errno=5\nPROC-EARLY io-given-up none\n"
                  "GIVE read other bytes=1048576 errno=0 right=1 ms=20 at=26000\n"
                  "GIVE op fsync1 rc=-1 errno=5\nGIVE op fsync2 rc=-1 errno=5\nGIVE op syncfs1 rc=-1 errno=5\n"
                  "GIVE op syncfs2 rc=-1 errno=5\nblock: vda: 40 blocks given up, their writes lost (the disk "
                  "refuses writes); 40 since boot\nblock: vda: 24 blocks given up, their writes lost (the disk refuses "
                  "writes); 64 since boot\nPROC io-given-up vda 64\nGIVE DONE\nblock: vda: 9 reads (72 sectors), 70 "
                  "writes (560 sectors), 2 flushes, 70 errors, 0 refused; cache 512 buffers, 1 hits, 2 misses, 3 taken "
                  "back, 4 fresh, 0 written again while dirty, 0 dirty, policy write-back\nhalt\n")
    img = {"fsck": 4, "fsck_tail": "", "questions": [], "data": True, "data_wrong": [], "mtime_before": "6761a3b2",
           "mtime_after": "6761a3c9"}

    def v(row, text, extra=None, problem=""):
        return {b: k for b, k, _x in judge(row, text, img if extra is None else extra, problem)[0]}
    if [b for b, k in v("count-256k-1", good_count).items() if k != "ok"]:
        bad.append(f"a right count row judged {v('count-256k-1', good_count)}")
    if v("count-256k-1", good_count.replace("PROC-EARLY io-given-up none", "PROC-EARLY io-given-up vda 64"))["EARLY"] != "bad":
        bad.append("a give-up before three turns passed")
    if v("count-256k-1", good_count.replace("PROC-EARLY io-given-up none\n", ""))["EARLY"] != "bad":
        bad.append("an early read never made passed")
    if v("count-256k-1", good_count, dict(img, questions=["Free blocks count wrong (5, counted=6).  Fix? no"]))["IMAGE"] != "bad":
        bad.append("an image e2fsck would change passed")
    if v("count-256k-1", good_count, dict(img, fsck=8))["IMAGE"] != "bad":
        bad.append("an e2fsck that could not run passed")
    if v("count-256k-1", good_count, dict(img, data=False))["DATA"] != "bad" or v("count-256k-1", good_count, {})["DATA"] != "bad":
        bad.append("wrong or unread bytes on the image passed")
    if v("count-256k-1", good_count, dict(img, mtime_after="6761a3b2"))["INODE"] != "bad" or \
            v("count-256k-1", good_count, dict(img, mtime_after=None))["INODE"] != "bad":
        bad.append("an inode never written passed")
    if not re.search(r"^\s*mtime:\s+0x([0-9a-f]+)", " ctime: 0x6761a3b2:00000000 -- Thu Dec 17 21:30:42 2026\n"
                     " mtime: 0x6761a3c9:00000000 -- Thu Dec 17 21:31:05 2026\n", re.M)[1] == "6761a3c9":
        bad.append("debugfs's mtime line")
    if fsck_questions("Pass 5: Checking group summary information\nBlock bitmap differences:  -(20--30)\nFix? no\n\n"
                      "Free blocks count wrong (5, counted=6).\nFix? no\n") != ["Fix? no", "Fix? no"] or \
            fsck_questions("Pass 5: Checking group summary information\nf.img: 12/6144 files\n") != []:
        bad.append("e2fsck's questions")
    one = good_count.replace("block: vda: 40 blocks given up, their writes lost (the disk refuses writes); 40 since boot\n", "") \
        .replace("vda: 24 blocks given up, their writes lost (the disk refuses writes); 64 since", "vda: 1 blocks given up, "
                 "their writes lost (the disk refuses writes); 1 since").replace("io-given-up vda 64", "io-given-up vda 1")
    if [b for b, k in v("one-256k-1", one).items() if k != "ok"]:
        bad.append(f"a right one row judged {v('one-256k-1', one)}")
    merged = one.replace("block: vda:", "block: sda:").replace("io-given-up vda", "io-given-up sda") \
        .replace("70 writes (560 sectors)", "34 writes (520 sectors)")
    if [b for b, k in v("merged-256k-1", merged).items() if k != "ok"]:
        bad.append(f"a right merged row judged {v('merged-256k-1', merged)}")
    if v("merged-256k-1", one)["COUNT"] != "bad":
        bad.append("a merged row counted on the virtio disk passed")
    if v("merged-256k-1", merged.replace("34 writes (520 sectors)", "65 writes (520 sectors)"))["MERGED"] != "bad":
        bad.append("a merged row whose requests were one block each passed")
    if v("one-256k-1", good_count.replace("vda 64", "vda 65").replace("24 blocks", "25 blocks"))["COUNT"] != "bad":
        bad.append("a one row giving up 65 passed")
    if v("count-256k-1", good_count.replace("PROC io-given-up vda 64", "PROC io-given-up none"))["COUNT"] != "bad":
        bad.append("a count missing from /proc passed")
    if v("count-256k-1", good_count.replace("vda: 24 blocks", "vda: 23 blocks"))["COUNT"] != "bad":
        bad.append("a count one short passed")
    if v("count-256k-1", good_count.replace("op syncfs2 rc=-1 errno=5", "op syncfs2 rc=0 errno=0"))["FSYNC"] != "bad":
        bad.append("a syncfs answering 0 after a give-up passed")
    unopened = good_count.replace("GIVE op fsync1 rc=-1 errno=5\nGIVE op fsync2 rc=-1 errno=5\nGIVE op syncfs1 rc=-1 "
                                  "errno=5\nGIVE op syncfs2 rc=-1 errno=5\n", "GIVE op open rc=-1 errno=2\n")
    if v("count-256k-1", unopened)["FSYNC"] != "bad" or \
            "open=(-1, 2)" not in [x for b, _k, x in judge("count-256k-1", unopened, img)[0] if b == "FSYNC"][0]:
        bad.append("a file that never opened judged as an fsync")
    if v("count-256k-1", good_count.replace(", 70 errors,", ", 0 errors,")).get("END") != "bad":
        bad.append("a fault never seen passed")
    writes = good_count.replace("GIVE wrote bytes=262144 errno=0", "GIVE wrote bytes=6291456 errno=0 ms=900") \
        .replace("vda 64", "vda 1536").replace("vda: 40 blocks", "vda: 1512 blocks").replace("64 since", "1536 since")
    writes = writes.replace("GIVE read other bytes=1048576 errno=0 right=1 ms=20 at=26000\n", "".join(
        f"GIVE read {w} bytes=1048576 errno=0 right=1 ms=20 at=0\n" for w in ("at0", "after1", "after3", "after5"))
        + "GIVE exec status=0 ms=10 at=26000\n")
    writes += "block: vdb: 1400 reads (11200 sectors), 5 writes (40 sectors), 6 flushes, 0 errors, 0 refused\n"
    if v("writes-6m-4", writes.replace("(11200 sectors)", "(535627 sectors)"))["ONCE"] != "bad":
        bad.append("the other disk asked for each block hundreds of times passed")
    if [b for b, k in v("writes-6m-4", writes).items() if k != "ok"] or "EARLY" in v("writes-6m-4", writes):
        bad.append(f"a right writes row judged {v('writes-6m-4', writes)}")
    if v("writes-6m-4", writes.replace("read after3 bytes=1048576 errno=0 right=1", "read after3 bytes=0 errno=2 right=0"))["OTHER-after3"] != "bad":
        bad.append("ENOENT on the healthy disk passed")
    meta = one.replace("PROC-EARLY io-given-up none\n", "") + \
        ("GIVE op create rc=-1 errno=30\nGIVE op openw rc=-1 errno=30\next2: vda: block 9, an inode table block, refused "
         "by the disk: the volume is read-only until it is unmounted\n")
    mimg = dict(img, mtime_after=img["mtime_before"], meta_block=9)
    if [b for b, k in v("meta-1", meta, mimg).items() if k != "ok"]:
        bad.append(f"a right meta row judged {v('meta-1', meta, mimg)}")
    if v("meta-1", meta.replace("op create rc=-1 errno=30", "op create rc=0 errno=0"), mimg)["EROFS"] != "bad":
        bad.append("a create on a volume that lost its metadata passed")
    if v("meta-1", meta.replace("op openw rc=-1 errno=30", "op openw rc=0 errno=0\nGIVE op write rc=4096 errno=0"), mimg)["EROFS"] != "bad":
        bad.append("a write on a volume that lost its metadata passed")
    if v("meta-1", meta.replace("op openw rc=-1 errno=30", "op openw rc=0 errno=0\nGIVE op write rc=-1 errno=30"), mimg)["EROFS"] != "ok":
        bad.append("a write refused EROFS after an open judged wrong")
    if v("meta-1", meta.replace("an inode table block,", "a directory block,"), mimg)["RO"] != "bad" or \
            v("meta-1", meta.replace("block 9,", "block 10,"), mimg)["RO"] != "bad" or \
            v("meta-1", meta.replace("ext2: vda: block 9", "ext2: vdb: block 9"), mimg)["RO"] != "bad":
        bad.append("a read-only line naming the wrong block, kind or disk passed")
    if v("meta-1", meta, dict(mimg, mtime_after="6761a3c9"))["LOST"] != "bad":
        bad.append("an inode that landed judged lost")
    if not re.search(r"^ext2: vda: block (\d+), ([a-z ,]+?), given up", "ext2: vda: block 3, a bitmap, group descriptor "
                     "or superblock block, given up", re.M)[2] == "a bitmap, group descriptor or superblock block":
        bad.append("a kind with commas")
    passing = ("GIVE wrote bytes=262144 errno=0\n" + "".join(f"GIVE op late{n} rc=0 errno=0\n" for n in
               ("fsync1", "fsync2", "syncfs1", "syncfs2")) + "PROC io-given-up none\nGIVE DONE\n"
               "block: vda: 9 reads (72 sectors), 70 writes (560 sectors), 2 flushes, 1 errors, 0 refused; cache 512 "
               "buffers, 1 hits, 2 misses, 3 taken back, 4 fresh, 0 written again while dirty, 0 dirty, policy "
               "write-back\nhalt\n")
    if [b for b, k in v("passing-1", passing, {"data": True}).items() if k != "ok"]:
        bad.append("a right passing row judged wrong")
    if v("passing-1", passing.replace("GIVE DONE\n", "block: a refused write was queued again\nGIVE DONE\n"),
         {"data": True})["REQUEUE"] != "bad":
        bad.append("a refused write queued again passed")
    if v("count-256k-1", good_count.replace("GIVE DONE\n", "block: a refused write was queued again\nGIVE DONE\n"))["REQUEUE"] != "bad":
        bad.append("a count row with a refused write queued again passed")
    if v("passing-1", passing, {"data": False})["DATA"] != "bad":
        bad.append("lost bytes on a passing refusal passed")
    if v("passing-1", passing.replace("PROC io-given-up none", "PROC io-given-up vda 1"), {"data": True})["NOGIVE"] != "bad":
        bad.append("a give-up on a passing refusal passed")
    jnl = ("GIVE created rc=0 wrote=8\nGIVE op fsyncnew rc=0 errno=0\nGIVE op fsyncdir rc=0 errno=0\n"
           "GIVE remount other umount=0 errno=0 mount=0 errno=0\nGIVE remount other umount=0 errno=0 mount=0 errno=0\n"
           "block: vda: 1 blocks given up, their writes lost (the disk refuses writes); 1 since boot\nPROC io-given-up vda 1\n"
           "GIVE DONE\n" + passing.split("GIVE DONE\n")[1].replace(", 1 errors,", ", 2 errors,")
           + "block: vdb: 3123 reads (24984 sectors), 4 writes (32 sectors), 5 flushes, 0 errors, 0 refused\n")
    if v("jnl-1", jnl.replace("3123 reads (24984 sectors)", "1041 reads (8315 sectors)"), {"check": [("0", "1")], "fsck": 0})["PRESSURE"] != "bad":
        bad.append("a jnl row whose reads never reached the disk again passed")
    if v("jnl-1", jnl.replace("umount=0 errno=0 mount=0 errno=0\nGIVE remount", "umount=-1 errno=16 mount=-1 errno=16\nGIVE remount", 1),
         {"check": [("0", "1")], "fsck": 0})["PRESSURE"] != "bad":
        bad.append("a jnl row whose remount failed passed")
    if [b for b, k in v("jnl-1", jnl, {"check": [("0", "1")], "fsck": 0}).items() if k != "ok"]:
        bad.append("a right jnl row judged wrong")
    if v("jnl-1", jnl.replace("PROC io-given-up vda 1", "PROC io-given-up none"), {"check": [("0", "1")], "fsck": 0})["GIVEN"] != "bad":
        bad.append("a jnl row with nothing given up passed")
    if v("jnl-1", jnl, {"check": [("-1", "0")], "fsck": 4})["REPLAY"] != "bad":
        bad.append("an emptied log passed")
    if v("jnl-1", jnl.replace(", 2 errors,", ", 1 errors,"), {"check": [("0", "1")], "fsck": 0})["TWICE"] != "bad":
        bad.append("a refused block never retried passed")
    if v("jnl-1", jnl.replace(", 2 errors,", ", 3 errors,"), {"check": [("0", "1")], "fsck": 0})["TWICE"] != "bad":
        bad.append("a refused block retried more than once passed")
    if v("jnl-1", jnl.replace(", 2 errors,", ", 9 errors,"), {"check": [("0", "1")], "fsck": 0})["TWICE"] != "bad":
        bad.append("a refused block retried at every turn passed")
    held = ("GIVE op rename rc=0 errno=0\nGIVE op fsync1 rc=-1 errno=5\nGIVE op syncfs1 rc=-1 errno=5\nGIVE DONE\n"
            + passing.split("GIVE DONE\n")[1])
    his = {"fsck": 4, "fsck_text": "Pass 2: Checking directory structure\n",
           "names": {"a": ("0", "0", "1"), "b": ("0", "0", "1"), "g": ("-1", "2", "0"),
                     "new": ("-1", "2", "0")}}
    if [b for b, k in v("rename-1", held, his).items() if k != "ok"]:
        bad.append(f"a right rename row judged {v('rename-1', held, his)}")
    if v("rename-1", held, dict(his, fsck_text="Entry 'a' in /d (12) has deleted/unused inode 13.  Clear? no\n"))["IMAGE"] != "bad":
        bad.append("a name of a deleted inode passed")
    if v("rename-1", held, dict(his, names=dict(his["names"], a=("-1", "5", "0"))))["NAMES"] != "bad" or \
            v("rename-1", held, {})["NAMES"] != "bad" or v("rename-1", held, {})["IMAGE"] != "bad":
        bad.append("a name that answers EIO, or one never read, passed")
    if [b for b, k in v("data-1", held.replace("op rename", "op data"), his).items() if k != "ok"]:
        bad.append("a right data row judged wrong")
    if [b for b, k in v("data-2", held.replace("op rename", "op going"), his).items() if k != "ok"] or \
            [b for b, k in v("data-3", held.replace("op rename", "op gone"), his).items() if k != "ok"]:
        bad.append("a right data-2 or data-3 row judged wrong")
    if v("unlink-1", held, his)["OP"] != "bad":
        bad.append("an unlink never made passed")
    if len(rules([3, 4]).split("[inject-error]")) != 3 or 'once = "on"' not in rules([3], once=True):
        bad.append("the rule file")
    if guest_pattern(3, ord("p")) != bytes([112, 119, 126]):
        bad.append("the guest pattern")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("giveup selftest: FAIL " + b)
        print(f"giveup selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    if argv[1:2] == ["--images"] and len(argv) == 3:
        bad = check_images(Path(argv[2]))
        for b in bad:
            print("giveup images: FAIL " + b)
        print(f"giveup images: {'FAIL' if bad else 'ok'}")
        return 1 if bad else 0
    p = argparse.ArgumentParser()
    p.add_argument("kernel", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--label", required=True)
    p.add_argument("--rows")
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--accel", default="auto", choices=("auto", "kvm", "tcg"))
    args = p.parse_args(argv[1:])
    if not args.kernel.is_file():
        print(f"giveup: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    rows = args.rows.split(",") if args.rows else ROWS
    if [r for r in rows if r not in ROWS]:
        print("giveup: unknown rows", file=sys.stderr)
        return 2
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    M["run"](["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "giveup.c", "-o",
              args.work / "giveup"])
    failed, seen = 0, {}
    for row in rows:
        try:
            text, extra, problem = boot(args, row)
            verdicts, fact = judge(row, text, extra, problem)
        except Exception as exc:
            verdicts, fact = [("END", "bad", "infrastructure: " + repr(exc)[:300])], ""
        seen[row] = verdicts
        for b, k, x in verdicts:
            print(f"{b} {args.label} {row} {k} {x}", flush=True)
        print(f"FACTS {args.label} {row} {fact}", flush=True)
        ok = all(k == "ok" for _b, k, _x in verdicts)
        print(("PASS " if ok else "FAIL ") + row, flush=True)
        failed += not ok
    M["pace"](args.label, seen, "writes-6m-4", "writes-6m-1", "OTHER-at0")
    print(f"giveup {args.label}: {len(rows)} rows, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
