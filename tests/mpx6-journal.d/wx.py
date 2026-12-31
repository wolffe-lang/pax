#!/usr/bin/env python3
"""W1's reservation rows (WX): one boot of kernel/kmain_journal_wx.lu on four disks.

    wx.py --kernel KMAIN_JOURNAL_WX.elf [--firmware bios|uefi] OUT

notes/w1-reservation.md says what each row holds. The disks, made here by
pinned mke2fs through tools/e2fs (as fail-closed.py makes its own): A
(label wxA), the 4 KiB extent profile kernel/ext2 reads (filetype and extent,
sparse_super and large_file, has_journal, 256-byte inodes, no flex_bg) in 66
groups, sparse, with a 64 MiB journal; B (wxB), a plain ext3 of 128 MiB; C and
D (wxC, wxD), 64 MiB extent volumes with 4 MiB journals, whose journals two
rows end aborted. The guest prints one line of facts a row (`WX <row>
key=value ...`); this script judges them, then holds A and B, which the guest
closed and let go, to pinned e2fsck -fn. WX-closed also reads the source:
no kernel file but the test kernel and the modules that define them names the
reservation's calls or the replay preflight's (notes/w1-replay.md).

Then the colliding reuse guards on a real volume: large-fixture.py --collision
makes a full sparse ext3 of 520 groups labelled wxG, /old's only block in group
519 and /low's in group 7 (the same home slot). One boot frees /low's block,
starts that commit, frees /old's block in the next transaction, applies the
first commit, asks for two blocks for /low and writes their bytes as ordered
data, then halts uncommitted. A copy is replayed by pinned e2fsck (journal
only) and checked with -fn; the volume itself is replayed by the next boot's
mount. Both must leave /old's committed bytes.

Prints `PASS <row> ...` or `FAIL <row> ...` at column 0, one a row. Exit 0
when every row held, 1 otherwise.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

ENOMEM, EFBIG, EINVAL, EBUSY, EIO, EROFS = 12, 27, 22, 16, 5, 30
PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,"
           "^ext_attr,^resize_inode,^dir_index,^orphan_file")
GROUP = 128 * 1024 * 1024


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        root = Path(__file__).resolve().parents[2]
        argv = [str(root / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def features(path):
    with path.open("rb") as f:
        f.seek(1024 + 0x5c)
        b = f.read(12)
    return tuple(int.from_bytes(b[i:i + 4], "little") for i in (0, 4, 8))


def block_at(path, n):
    with path.open("rb") as f:
        f.seek(n * 4096)
        return f.read(4096)


def told(b):
    """A block's bytes in short: how many, and how many are 'A' (the committed file's) and 'N' (the new)."""
    return f"{len(b)} bytes, {b.count(b'A')} A, {b.count(b'N')} N"


def facts_of(text):
    facts = {}
    for line in text.splitlines():
        m = re.match(r"WX (\S+)((?: \w+=\S+)*)$", line)
        if m:
            facts[m[1]] = {k: (None if v == "na" else int(v, 0)) for k, v in re.findall(r" (\w+)=(\S+)", m[2])}
    return facts


class Rows:
    def __init__(self, args):
        self.a = args
        self.root = Path(__file__).resolve().parents[2]
        self.out = args.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.failed = 0
        self.facts = {}

    def row(self, name, ok, why):
        print(("PASS " if ok else "FAIL ") + name + " " + why, flush=True)
        if not ok:
            self.failed += 1

    def make(self, name, size, args):
        p = self.out / (name + ".img")
        with p.open("wb") as f:
            f.truncate(size)
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-wx-" + name))
        run(["mke2fs", "-q", "-F", *args, "-L", name, "-U", u, "-E", "nodiscard", p])
        return p

    def disks(self):
        ext4 = ["-t", "ext4", "-b", "4096", "-I", "256", "-O", PROFILE]
        self.A = self.make("wxA", 66 * GROUP, ext4 + ["-J", "size=64"])
        self.B = self.make("wxB", 128 * 1024 * 1024, ["-t", "ext3", "-b", "4096", "-J", "size=16"])
        self.C = self.make("wxC", 64 * 1024 * 1024, ext4 + ["-J", "size=4"])
        self.D = self.make("wxD", 64 * 1024 * 1024, ext4 + ["-J", "size=4"])
        self.F = self.make("wxF", 64 * 1024 * 1024, ext4 + ["-J", "size=4"])  # X2b: WX-shared's boot alone
        want = {"wxA": (0x4, 0x42, 0x3), "wxC": (0x4, 0x42, 0x3), "wxD": (0x4, 0x42, 0x3), "wxF": (0x4, 0x42, 0x3),
                "wxB": None}
        why = []
        for name, path in (("wxA", self.A), ("wxB", self.B), ("wxC", self.C), ("wxD", self.D), ("wxF", self.F)):
            got = features(path)
            if want[name] is not None and got != want[name]:
                why.append(f"{name} features {tuple(hex(x) for x in got)}")
            check = process(["e2fsck", "-fn", str(path)], capture_output=True, text=True)
            if check.returncode:
                why.append(f"{name} e2fsck -fn {check.returncode}")
        (self.out / "oracle-versions.txt").write_text(run(["dumpe2fs", "-h", self.A]))
        self.row("WX-fixture", not why, "A: the extent profile, 66 groups, 64 MiB journal; B ext3; C, D small extent "
                 "volumes, F one for WX-shared; each e2fsck -fn clean as made" + ("" if not why else ": " + "; ".join(why)))
        return not why

    def boot(self, disks=None, tag=""):
        iso = self.out / "boot.iso"
        if not iso.exists():
            run([self.root / "tools/mkimage", self.a.kernel, iso])
        serial = self.out / f"serial{tag}.txt"
        argv = [self.root / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial,
                "--timeout", "600", "--elf", self.a.kernel, "--marker", "WX DONE|.*PANIC .*",
                "--qemu", "-m", "--qemu", "512M"]
        for k, path in enumerate(disks or (self.A, self.B, self.C, self.D)):
            argv += ["--qemu", "-drive", "--qemu", f"file={path},if=none,id=d{k},format=raw",
                     "--qemu", "-device", "--qemu", f"virtio-blk-pci,drive=d{k}"]
        r = process(argv + [iso], capture_output=True, text=True)
        (self.out / f"qemu-halt{tag}.txt").write_text(r.stdout + r.stderr)
        text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
        self.facts.update(facts_of(text))
        done = "WX DONE" in text
        # A panic in the middle of a facts line ends that line (the marker matches it anywhere).
        panic = re.search(r"PANIC .*", text)
        self.row("WX-boot" if not tag else f"WX{tag}-boot", done and not panic and r.returncode == 0,
                 "the test kernel ran every row and halted" + ("" if done else ": no WX DONE")
                 + (": " + panic[0] if panic else "") + ("" if r.returncode == 0 else f": qemu-halt exit {r.returncode}"))
        return text

    def boot_one(self, name, disk):
        """The test kernel with `disk` alone, whose label picks its mode: (whether it halted, its facts)."""
        work = self.out / name
        work.mkdir()
        iso = work / "boot.iso"
        run([self.root / "tools/mkimage", self.a.kernel, iso])
        serial = work / "serial.txt"
        r = process([self.root / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial,
                     "--timeout", "300", "--elf", self.a.kernel, "--marker", "WX DONE|.*PANIC .*",
                     "--qemu", "-m", "--qemu", "512M",
                     "--qemu", "-drive", "--qemu", f"file={disk},if=none,id=d0,format=raw",
                     "--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d0", iso], capture_output=True, text=True)
        (work / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
        return "WX DONE" in text and not re.search(r"PANIC .*", text) and r.returncode == 0, facts_of(text)

    def collision_cut(self):
        """The colliding guards on a full volume of 520 groups (groups 7 and 519 share a home slot): the
        cut boot, then two replays of what it left, pinned e2fsck -fy's of a copy and PAX's own mount."""
        fixture = self.out / "collision"
        run(["python3", "-I", self.root / "tests/mpx6-journal.d/large-fixture.py", "--collision", fixture])
        fx = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", (fixture / "facts.txt").read_text())}
        old, low = fx["old_block"], fx["low_block"]
        disk = fixture / "full.img"
        held, facts = self.boot_one("collision-run", disk)
        g = facts.get("gcut-run", {})
        want = {"groups": fx["groups"], "t1": 0, "s1": 0, "ticket": 1, "busy": 0, "t2": 0, "lo_before": 1,
                "hi_before": 1, "wait": 0, "finish": 0, "lo_after": 0, "hi_after": 1, "b0": low, "b1": 0,
                "wrote": 0, "full": 1, "running": 1, "data": 0, "dwait": 0, "ro": 0}
        bad = [k + "=" + ("na" if g.get(k) is None else str(g.get(k))) for k, x in want.items() if g.get(k) != x]
        self.row("WX-guard-collision-cut", held and not bad,
                 f"/low's block (group {fx['low_group']}) freed and its commit started, /old's (group "
                 f"{fx['old_group']}, the same home slot) freed in the next transaction, the first commit applied: "
                 "/old's guard is still found, and of two blocks asked for /low only the free one is given "
                 "before the next commit" + ("" if held else ": the guest did not halt")
                 + ("" if not bad else " -- wrong: " + ", ".join(bad)))
        ran = held
        cut = block_at(disk, old)
        copy = fixture / "fsck.img"
        run(["cp", "--sparse=always", disk, copy])
        # e2fsck's replay alone, then its verdict on what the replay left (nothing repaired).
        fy = process(["e2fsck", "-y", "-E", "journal_only", str(copy)], capture_output=True, text=True)
        fn = process(["e2fsck", "-fn", str(copy)], capture_output=True, text=True)
        (fixture / "fsck-replay.txt").write_text(fy.stdout + fy.stderr)
        (fixture / "fsck-fn.txt").write_text(fn.stdout + fn.stderr)
        fsck_old = process(["debugfs", "-R", "cat /old", str(copy)], capture_output=True).stdout
        held, facts = self.boot_one("collision-replay", disk)
        r = facts.get("gcut-replay", {})
        pn = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (fixture / "replay-fn.txt").write_text(pn.stdout + pn.stderr)
        pax_old = process(["debugfs", "-R", "cat /old", str(disk)], capture_output=True).stdout
        committed = b"A" * 4096
        self.row("WX-guard-collision-replay", held and (r.get("recovered") or 0) >= 2 and r.get("ro") == 0
                 and r.get("old_size") == 4096 and r.get("low_size") == 0 and r.get("a") == 4096
                 and r.get("n") == 0 and r.get("unmount") == 0 and pax_old == committed and pn.returncode == 0,
                 f"PAX's mount replays the cut volume: /old reads its committed 4096 'A' bytes, /low its committed "
                 f"truncation (guest {r}; /old after: {told(pax_old)}; e2fsck -fn {pn.returncode}; the cut left "
                 f"{told(cut)} in /old's block {old})")
        self.row("WX-guard-collision-fsck", ran and fy.returncode in (0, 1) and fn.returncode == 0
                 and fsck_old == committed,
                 f"pinned e2fsck replays a copy of the cut volume (-E journal_only, exit {fy.returncode}): /old "
                 f"{told(fsck_old)}; e2fsck -fn {fn.returncode} on what the replay left")
        for p in (disk, copy):
            p.unlink()

    def judge(self, name, rules, why):
        f = self.facts.get(name)
        if f is None:
            self.row("WX-" + name, False, "no facts line from the guest")
            return
        bad = [k + "=" + ("na" if f.get(k) is None else str(f.get(k))) for k, ok in rules if not ok(f.get(k))]
        self.row("WX-" + name, not bad, why + ("" if not bad else " -- wrong: " + ", ".join(bad)))

    def static(self):
        code = re.compile(r'//[^\n]*|"(?:\\.|[^"\\])*"')
        call = re.compile(r"\b(?:ext2\.wx_\w+|journal\.(?:x|rp)_\w+|block\.(?:pin|unpin|spare|pinned_at|held|pins|takeable))\b")
        own = ("kernel/ext2/", "kernel/journal/", "kernel/block/", "kernel/kmain_journal_wx.lu")
        sites = []
        for path in sorted((self.root / "kernel").rglob("*.lu")):
            rel = path.relative_to(self.root).as_posix()
            if rel.startswith(own):
                continue
            text = code.sub(lambda m: "".join("\n" if c == "\n" else " " for c in m[0]), path.read_text(encoding="utf-8"))
            for no, line in enumerate(text.splitlines(), 1):
                sites += [f"{rel}:{no} {m[0]}" for m in call.finditer(line)]
        return sites

    def main(self):
        if not self.disks():
            return 1
        self.boot()
        self.boot((self.F,), "-shared")  # X2b: wxF alone, WX-shared's facts
        neg = lambda e: (lambda x: x == -e)
        pos = lambda x: x is not None and x > 0
        eq = lambda n: (lambda x: x == n)
        zero = eq(0)
        one = eq(1)
        d = self.facts.get("disks", {})
        self.row("WX-disks", d.get("a_groups") == 66 and d.get("a_journalled") == 1,
                 f"A mounted as ext4: {d.get('a_groups')} groups, {d.get('a_itb')} table blocks a group, journalled {d.get('a_journalled')}")
        sites = self.static()
        c = self.facts.get("closed", {})
        # X2b (ruling A): a journalled 4 KiB extent volume asked read-write is served read-write; the test entry
        # still opens on it (its journal made strict), and a read-write remount of a read-write volume answers 0.
        self.row("WX-closed", not sites and c.get("mount_ro", -1) == 0 and c.get("ro_after_open", -1) == 0
                 and c.get("open") == 0 and c.get("remount_rw") == 0,
                 "an ext4 mount asked read-write is read-write, still read-write with the test journal open, a "
                 "read-write remount 0; no kernel source but the test kernel names the reservation's or the replay "
                 "preflight's calls"
                 + ("" if not sites else " -- named at: " + "; ".join(sites[:8])) + f" (facts {c})")
        fr = self.facts.get("frames", {})
        self.judge("frames", [("exhausted", one), ("keys", lambda x: x is not None and x == (fr.get("made") or 0) + 1 and x <= 128),
                              ("admit", neg(ENOMEM)), ("pinned_after", zero), ("modified", zero),
                              ("running_after_admit", eq(fr.get("running_before")))],
                   "frames exhausted with the cache short of its buffers: made+1 keys refused -ENOMEM before any "
                   "change, every partial pin given back, nothing running")
        for n in (127, 128):
            self.judge(f"M-{n}", [("admit", pos), ("counted", eq(n)), ("modified", eq(n)), ("commit", zero),
                                  ("running_after_admit", eq(0))],
                       f"{n} distinct inode table blocks admitted, counted {n}, each modified, committed")
        self.judge("M-129", [("admit", neg(EFBIG)), ("running_after_admit", eq(0)), ("modified", zero),
                             ("pinned_after_admit", zero)],
                   "129 distinct metadata blocks refused -EFBIG before any change")
        self.judge("dedup", [("admit", pos), ("counted", eq(128)), ("cancel", zero), ("alias_second", neg(EINVAL)),
                             ("alias_admit", neg(EINVAL)), ("running", zero)],
                   "131 key calls, 128 distinct (one descriptor block for groups 0 and 65, a table block twice, a "
                   "bitmap twice): admitted at 128; a block claimed as two classes refused -EINVAL")
        self.judge("pin-churn", [("admit", pos), ("address", one), ("misses", lambda x: x is not None and x > 512),
                                 ("written", zero), ("same", one), ("commit", zero)],
                   "a reserved key keeps its buffer through more than 512 other reads, checked before any store")
        self.judge("cancel", [("first_modified", eq(10)), ("running_before", eq(10)), ("admit", pos),
                              ("pinned_admitted", eq(50)), ("cancel", zero), ("running_after_cancel", eq(10)),
                              ("pinned_after_cancel", zero), ("cancel_again", neg(EINVAL)),
                              ("modify_after_cancel", zero), ("running_end", eq(10)), ("commit", zero)],
                   "a cancelled operation gives back its 50 pins and only them: the 10 running blocks stay; a "
                   "second cancel and a modification through its token are refused")
        self.judge("union-boundary", [("first_modified", eq(100)), ("running_first", eq(100)), ("admit", pos),
                                      ("commits_between", one), ("logged_between", eq(100)),
                                      ("second_modified", eq(60)), ("running_second", eq(60)),
                                      ("admit_129", neg(EFBIG)), ("commits_after_denial", zero),
                                      ("running_after_denial", eq(60)), ("failed", zero), ("commit", zero)],
                   "60 keys beside 100 running: the 100 committed first, alone, then admitted; a 129-key operation "
                   "refused after, the running 60 kept")
        self.judge("R-setup", [("run_free", one), ("logged", eq(257)), ("commits", eq(3))],
                   "257 free blocks of group 10 logged in three commits (the revocation rows' precondition)")
        self.judge("R-257", [("admit", neg(EFBIG)), ("revocations", zero), ("commits", zero),
                             ("running_after", eq(self.facts.get("R-257", {}).get("running_before")))],
                   "257 logged blocks to free refused -EFBIG, nothing queued")
        self.judge("R-255", [("admit", pos), ("cancel", zero), ("revocations", zero), ("commits", zero)],
                   "255 admitted and cancelled, nothing left")
        self.judge("R-256", [("admit", pos), ("freed", eq(256)), ("commit", zero), ("revocations", eq(256)),
                             ("commits", one), ("checkpoints", zero)],
                   "256 admitted and freed: 256 revocations in one commit, no checkpoint standing in for them")
        self.judge("G-65", [("blocks_found", one), ("admit", neg(EFBIG)),
                            ("running_after", eq(self.facts.get("G-65", {}).get("running_before")))],
                   "frees in 65 groups refused -EFBIG")
        self.judge("G-63", [("blocks_found", one), ("admit", pos), ("cancel", zero)], "frees in 63 groups admitted")
        self.judge("G-64", [("blocks_found", one), ("admit", pos), ("freed", eq(64)), ("guarded", eq(64)), ("commit", zero)],
                   "frees in 64 groups admitted, each group guarded, committed")
        self.judge("guard-newfree", [("freed", eq(2)), ("x_guard_after_y", zero), ("x_guard_after_x", one), ("commit", zero)],
                   "a block clear in its group's snapshot, freed later in the transaction, is guarded until the commit")
        self.judge("guard-collision", [("both", one), ("wait", zero), ("dropped", one), ("retained", one),
                                       ("running", one), ("commit", zero), ("released", one)],
                   "finishing the older transaction drops group 0 without hiding group 512's running guard")
        self.judge("global-cache", [("b_held", eq(384)), ("admit", neg(ENOMEM)), ("a_running", zero),
                                    ("b_running", eq(384)), ("b_commits", zero), ("pinned_after_admit", zero)],
                   "384 buffers running on B: 113 planned on A (one of them freed in the operation) refused -ENOMEM; "
                   "B neither committed nor changed")
        self.judge("peak", [("admit", pos), ("pinned_after_admit", eq(112)),
                            ("takeable_after_admit", lambda x: x is not None and x >= 16),
                            ("modified", eq(112)), ("freed", one), ("commit", zero)],
                   "112 beside B's 384 and 16 spare: admitted, all 112 pinned, 16 still takeable")
        self.judge("free-running", [("block", pos), ("put", eq(100)), ("running_before", eq(100)), ("admit", pos),
                                    ("commits_in_admit", one), ("free", zero), ("commit", zero), ("revocations", one)],
                   "a tree block of the running transaction, which the freeing operation's own admission commits, is "
                   "freed and revoked")
        e = self.facts.get("end", {})
        fsck = {}
        for name, path in (("A", self.A), ("B", self.B)):
            r = process(["e2fsck", "-fn", str(path)], capture_output=True, text=True)
            (self.out / f"{name}.fsck.txt").write_text(r.stdout + r.stderr)
            fsck[name] = r.returncode
        lg = self.facts.get("legacy", {})
        self.row("WX-legacy", lg.get("b_held") == 384 and lg.get("b_commit") == 0 and lg.get("b_logged") == 384
                 and lg.get("b_running_after") == 0 and e.get("b_unmount") == 0 and e.get("a_close") == 0
                 and e.get("a_unmount") == 0 and fsck == {"A": 0, "B": 0},
                 f"B's legacy commit of 384 blocks while A held its reservation; A and B closed, e2fsck -fn {fsck} "
                 f"(facts {lg}, end {e})")
        self.judge("token", [("finish", zero), ("stale_modify", zero), ("foreign_modify", zero), ("c_close", zero),
                             ("c_unmount", zero), ("same_slot", one), ("c_open", zero), ("older_mount_modify", zero),
                             ("generation_newer", one), ("a_commit", zero), ("c_commit", zero)],
                   "a finished operation's token, another volume's, and one from before an unmount and mount in "
                   "the same volume slot are refused; the generation moves on")
        self.judge("incomplete-commit", [("admit", pos), ("commit_open", neg(EBUSY)), ("writes_open", zero),
                                         ("mutated", one), ("commit_mutated", lambda x: x is not None and x < 0),
                                         ("writes_mutated", zero), ("failed", one)],
                   "a commit asked while an operation is open writes nothing: -EBUSY before its first change, the "
                   "journal aborted after it")
        self.judge("unplanned", [("admit", pos), ("before_handed", zero), ("failed_before", zero),
                                 ("planned_handed", one), ("after_handed", zero), ("failed_after", one)],
                   "a key outside the plan gets no address: before the first change nothing else happens; after "
                   "it the journal aborts")
        # X2b (the shared profile's condition): its plant lets a change inside an open operation join; red here alone.
        self.judge("shared", [("ro", zero), ("got", one), ("outside", zero), ("failed_outside", zero),
                              ("key", zero), ("admit", pos), ("open", one),
                              ("inside", lambda x: x is not None and x < 0), ("failed_inside", one)],
                   "a read-write extent mount's shared profile: a change outside an operation joins the running "
                   "transaction; one inside an open operation, outside its plan, aborts the journal")
        # pax#913 (candidate A): ch_data lends a data buffer's own frame to the disk's chain; a lent buffer asked for
        # before its write is done gets a copy (cow), or, with no frame for one, the chain finished first (lent-wait).
        # Every row but lend-early requires lent-changed 0; lend-early keeps an address across a lend on purpose and
        # requires the counter to see it.
        page = eq(4096)
        self.judge("lend", [("data", zero), ("frames_taken", zero), ("lent", eq(8)), ("own_frames", eq(8)),
                            ("wait", zero), ("on_disk", eq(8)), ("cow", zero), ("lent_wait", zero), ("changed", zero)],
                   "8 dirty data blocks chained by ch_data without a frame or a copy: each write is the buffer's own "
                   "frame, all 8 on the disk after the chain")
        self.judge("lend-cow", [("data", zero), ("address", one), ("mark", zero), ("cow", one),
                                ("entry_lend_bytes", page), ("buffer_new_bytes", page), ("apart", one), ("wait", zero),
                                ("disk_after_chain", page), ("commit", zero), ("disk_after_commit", page),
                                ("changed", zero)],
                   "a lent block asked for and changed before its write: one copy; the write keeps the lend-time "
                   "bytes, the buffer the new ones; the disk gets each in turn")
        lf = self.facts.get("lend-frames", {})
        self.judge("lend-frames", [("frames_after", eq(lf.get("frames_before"))),
                                   ("frames_after_second_drain", eq(lf.get("frames_before"))), ("cow", eq(2)),
                                   ("changed_on_disk", eq(2)), ("unchanged_on_disk", eq(2)), ("changed", zero)],
                   "4 blocks lent, 2 changed (2 copies), the chain and a commit done: frames free as before, an "
                   "empty drain after moves none (no frame kept, none freed twice)")
        self.judge("lend-wait", [("data", zero), ("exhausted", one), ("address", one), ("mark", zero),
                                 ("lent_wait", one), ("cow", zero), ("disk_after_wait", page), ("commit", zero),
                                 ("disk_after_commit", page), ("changed", zero)],
                   "a lent block asked for with no free frame: the chain finished first (counted), the lend-time "
                   "bytes on the disk before the change, the change by the next commit")
        self.judge("lend-early", [("data", zero), ("address", one), ("lent", one), ("mark", zero), ("changed", one),
                                  ("wait", zero), ("commit", zero)],
                   "an address taken before a lend and written through after it, in this test kernel alone: "
                   "lent-changed counts it (the counter the other rows require at 0 can fire)")
        self.collision_cut()
        return 1 if self.failed else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", type=Path, required=True)
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    try:
        raise SystemExit(Rows(args).main())
    except Exception as exc:
        print("FAIL WX-infrastructure " + str(exc).replace("\n", " | ")[:2000], flush=True)
        raise SystemExit(1)
