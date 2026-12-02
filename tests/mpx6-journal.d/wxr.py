#!/usr/bin/env python3
"""The extent journal's replay rows (WX-rp-*, WX-cut-*): kernel/kmain_journal_wx.lu in its replay and cut modes.

    wxr.py --kernel KMAIN_JOURNAL_WX.elf [--firmware bios|uefi] OUT

notes/w1-replay.md says what each row holds. Every case is a volume of the 4 KiB
extent profile made by pinned mke2fs through tools/e2fs (wx.py's options), whose
journal tools/mkjournal writes: a copy recovered by pinned `e2fsck -fy` is the
reference. The test kernel boots on the case's disk alone (labelled wxR?),
recovers it through its adapter and mounts it read-only, and prints one facts
line, `WX rp key=value ...`; QEMU's trace of the disk's requests says what was
read, written and flushed, and this script judges the image against the
reference. The cut rows boot a workload's disk (wxWc, wxWk) through
tests/mpx6-install.d/flushdisk.py, which keeps only what the guest flushed and
says when, and replay the disk every durable prefix leaves, once by PAX and once
by e2fsck -fy. No live Linux replay is claimed.

Prints `PASS <row> ...` or `FAIL <row> ...` at column 0, one a row. Exit 0 when
every row held, 1 otherwise.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import uuid

EIO = 5
PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,"
           "^ext_attr,^resize_inode,^dir_index,^orphan_file")
MIB = 1024 * 1024
BS = 4096
MAGIC = 0xC03B3998
# A refusal case's reason: a kernel/journal preflight reason by name (RP2_<NAME>, the test kernel's `why` fact,
# rp_book word 6), or EXT2 and the words of kernel/ext2's own refusal (its map, layout, size and barrier checks run
# outside the preflight's scan: `why` stays 0 and the guest's log names the check).
EXT2 = "ext2"
OVERLAP = (EXT2, "two logical ranges of the journal on one physical block")
LAYOUT = (EXT2, "a logged copy changes the volume's layout")
BIG = (EXT2, "a journal past 262144 blocks")
INDIRECT = (EXT2, "replay serves an extent-mapped journal only")  # the test entry's and the ext4 mount's words alike
BARRIER = (EXT2, "journal requires a device flush barrier before writes")


def rp2_reasons(root):
    """kernel/journal's preflight reasons, {NAME: number}, from its `pub const RP2_NAME: u64 = N` lines."""
    text = (root / "kernel/journal/journal.lu").read_text()
    got = {m[1]: int(m[2]) for m in re.finditer(r"^pub const RP2_([A-Z]+): u64 = ([0-9]+)", text, re.M)}
    if "NOLAST" not in got or "CROSS" not in got:
        raise RuntimeError(f"kernel/journal/journal.lu names no RP2_ reasons: {got}")
    return got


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


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def block(path, b):
    with open(path, "rb") as f:
        f.seek(b * BS)
        return f.read(BS)


def le32(x):
    return struct.pack("<I", x).hex()


def copy(src, dst):
    if dst.exists():
        dst.unlink()
    with open(src, "rb") as f, open(dst, "wb") as g:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            if chunk.count(0) == len(chunk):
                g.seek(len(chunk), 1)
            else:
                g.write(chunk)
        g.truncate(os.path.getsize(src))
    return dst


def flushdisk():
    return runpy.run_path(str(Path(__file__).resolve().parents[1] / "mpx6-install.d/flushdisk.py"))["FlushDisk"]


def flush_error_rule(target):
    # blkdebug counts backing flushes (a FLUSH with no write before it since the last one never
    # reaches it), as tests/mpx6-journal.d/fail-closed.py's rule does.
    stages = []
    for state in range(1, target):
        stages.append('[set-state]\nevent = "flush_to_disk"\n'
                      f'state = "{state}"\nnew_state = "{state + 1}"\n')
    stages.append('[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\n'
                  f'state = "{target}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
    return "\n".join(stages)


def sector_error_rule(kind, sector):
    return (f'[inject-error]\nevent = "{kind}_aio"\niotype = "{kind}"\n'
            f'sector = "{sector}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')


class Rows:
    def __init__(self, args):
        self.a = args
        self.root = Path(__file__).resolve().parents[2]
        self.rp2 = rp2_reasons(self.root)
        self.out = args.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.failed = 0
        self.iso = None

    def row(self, name, ok, why):
        print(("PASS " if ok else "FAIL ") + name + " " + why, flush=True)
        if not ok:
            self.failed += 1

    # --- volumes and logs ---------------------------------------------------------------------

    def volume(self, name, label, size=64 * MIB, journal=4, extents=True):
        """The 4 KiB extent profile; with extents False, made without the extent feature (so inode 8 keeps a block
        map) and the feature set after by debugfs: an extent volume whose journal is indirect-mapped."""
        p = self.out / (name + ".img")
        with p.open("wb") as f:
            f.truncate(size)
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-wxr-" + name))
        run(["mke2fs", "-q", "-F", "-t", "ext4", "-b", "4096", "-I", "256", "-O", PROFILE + ("" if extents else ",^extent"),
             "-J", f"size={journal}", "-L", label, "-U", u, "-E", "nodiscard", p])
        if not extents:
            run(["debugfs", "-w", "-R", "feature extent", p])
        return p

    def free(self, img, n, goal):
        out = run(["debugfs", "-R", f"ffb {n} {goal}", img])
        m = re.search(r"Free blocks found: ([0-9 ]+)", out)
        found = [int(x) for x in m[1].split()] if m else []
        if len(found) != n:
            raise RuntimeError(f"debugfs found {len(found)} of {n} free blocks: {out}")
        return found

    def mkjournal(self, img, lines, name):
        spec = self.out / (name + ".spec")
        spec.write_text("\n".join(lines) + "\n")
        run(["python3", "-I", self.root / "tools/mkjournal", img, spec])

    def places(self, img):
        out = run(["python3", "-I", self.root / "tools/mkjournal", img, "--map"])
        p = {"runs": [], "nodes": []}
        for line in out.splitlines():
            w = line.split()
            if w[0] == "jsb":
                p["jsb"] = int(w[1])
            elif w[0] == "run":
                p["runs"].append(tuple(map(int, w[1:])))
            elif w[0] == "node":
                p["nodes"].append(int(w[1]))
        return p

    def jsb(self, img):
        b = block(img, self.places(img)["jsb"])
        m, t, _s, bsz, maxlen, first, seq, start = struct.unpack_from(">IIIIIIII", b, 0)
        return {"maxlen": maxlen, "first": first, "seq": seq, "start": start}

    def reference(self, img, name):
        ref = copy(img, self.out / (name + ".ref.img"))
        r = process(["e2fsck", "-fy", ref], capture_output=True, text=True)
        (self.out / (name + ".ref.txt")).write_text(f"exit {r.returncode}\n" + r.stdout + r.stderr)
        return ref

    def fsck_n(self, img, name):
        r = process(["e2fsck", "-fn", img], capture_output=True, text=True)
        (self.out / (name + ".fsck.txt")).write_text(f"exit {r.returncode}\n" + r.stdout + r.stderr)
        return r.returncode

    # --- boots --------------------------------------------------------------------------------

    def boot(self, name, img=None, extra=(), cfg=None, nbd=None):
        """The test kernel on one disk: (serial text, facts by line kind, request events)."""
        if self.iso is None:
            self.iso = self.out / "boot.iso"
            run([self.root / "tools/mkimage", self.a.kernel, self.iso])
        work = self.out / name
        work.mkdir()
        serial = work / "serial.txt"
        argv = [self.root / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial,
                "--timeout", "180", "--elf", self.a.kernel, "--marker", "WX DONE|.*PANIC .*",
                "--qemu", "-m", "--qemu", "512M",
                "--qemu", "-trace", "--qemu", "virtio_blk_handle_write",
                "--qemu", "-trace", "--qemu", "virtio_blk_handle_read",
                "--qemu", "-trace", "--qemu", "virtio_blk_req_complete",
                "--qemu", "-D", "--qemu", str(work / "requests.log")]
        if nbd is not None:
            drive = ["-blockdev", f"driver=nbd,node-name=n0,server.type=unix,server.path={nbd}",
                     "-blockdev", "driver=raw,node-name=d0,file=n0",
                     "-device", "virtio-blk-pci,drive=d0,write-cache=on"]
        else:
            f = f"blkdebug:{cfg}:{img}" if cfg else str(img)
            drive = ["-drive", f"file={f},if=none,id=d0,format=raw", "-device", "virtio-blk-pci,drive=d0"]
        for x in [*drive, *extra]:
            argv += ["--qemu", x]
        r = process(argv + [self.iso], capture_output=True, text=True)
        (work / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
        facts = {}
        for line in text.splitlines():
            m = re.match(r"WX (\S+)((?: \w+=\S+)*)$", line)
            if m:
                facts.setdefault(m[1], []).append(
                    {k: (None if v == "na" else int(v, 0)) for k, v in re.findall(r" (\w+)=(\S+)", m[2])})
        done = "WX DONE" in text and not re.search(r"PANIC .*", text) and r.returncode == 0
        return text, facts, self.requests(work), done

    def requests(self, work):
        pending, events = {}, []
        rw = re.compile(r"virtio_blk_handle_(write|read) vdev \S+ req (0x[0-9a-f]+) sector (\d+) nsectors (\d+)")
        complete = re.compile(r"virtio_blk_req_complete vdev \S+ req (0x[0-9a-f]+) status (\d+)")
        log = work / "requests.log"
        for line in (log.read_text().splitlines() if log.exists() else []):
            m = rw.search(line)
            if m:
                pending[m[2]] = (m[1], int(m[3]), int(m[4]))
                continue
            m = complete.search(line)
            if m:
                # This kernel submits one request at a time; only a FLUSH has no read or write event.
                kind, sector, count = pending.pop(m[1], ("flush", 0, 0))
                events.append((kind, sector, count, int(m[2])))
        return events

    def rp(self, facts):
        f = facts.get("rp") or [{}]
        return f[-1]

    # --- the judgments ------------------------------------------------------------------------

    def reason_name(self, why):
        """The `why` fact by name: kernel/journal's RP2_ reason, or none (0: no preflight refusal)."""
        if why in (0, None):
            return "none" if why == 0 else "no fact"
        return next((k for k, v in self.rp2.items() if v == why), f"#{why}")

    def reason_said(self, f, reason):
        """A passing case's reason as its PASS line names it: the RP2 name, or kernel/ext2's words it matched."""
        if isinstance(reason, tuple):
            return f"{EXT2} '{reason[1]}'"
        return self.reason_name(f.get("why"))

    def reason_wrong(self, f, text, reason):
        """What is wrong with a refusal's reason: f's `why` against reason (an RP2 name, or (EXT2, words): no
        preflight reason and kernel/ext2's refusal in the guest's log), or None."""
        got = f.get("why")
        if isinstance(reason, tuple):
            if got != 0:
                return f"refused for {self.reason_name(got)}, not by kernel/ext2's '{reason[1]}'"
            if not re.search(r"ext2: refused: .*" + re.escape(reason[1]), text):
                return f"no kernel/ext2 refusal '{reason[1]}' in the guest's log"
            return None
        if got != self.rp2[reason]:
            return f"refused for {self.reason_name(got)}, not {reason}"
        return None

    def refusal(self, row, cases, words=None):
        """Each (name, image, lines, reason) case's log refused for its reason: no write request at all, the image
        unchanged byte for byte, a nonzero answer, the refusal's reason the case names (`reason_wrong`), and the
        named words in the guest's log. A refusal for another reason is red: the row then proves nothing of its
        own check."""
        why, notes = [], []
        for name, img, spec, reason in cases:
            if spec is not None:
                self.mkjournal(img, spec, name)
            before = sha(img)
            text, facts, events, done = self.boot(name, img)
            f = self.rp(facts)
            writes = [e for e in events if e[0] == "write"]
            bad = []
            if not done:
                bad.append("the boot did not end with WX DONE")
            if not events:
                bad.append("no request trace")
            if f.get("r", 0) == 0:
                bad.append(f"r={f.get('r')}")
            if writes:
                bad.append(f"{len(writes)} writes (first at sector {writes[0][1]})")
            if sha(img) != before:
                bad.append("the image changed")
            if words and not re.search(words, text):
                bad.append(f"no '{words}' in the guest's log")
            wrong = self.reason_wrong(f, text, reason)
            if wrong:
                bad.append(wrong)
            if bad:
                why.append(f"{name}: " + ", ".join(bad) + f" (facts {f})")
            else:
                notes.append(f"{name} r={f.get('r')} {self.reason_said(f, reason)}")
        self.row(row, not why, "refused before any write for its own reason, the image and its log as they were: "
                 + "; ".join(notes) + ("" if not why else " -- wrong: " + "; ".join(why)))

    def j4(self):
        """WX-rp-valid, -torn, -empty: J4's crafted journals on an extent-mapped journal."""
        base = self.volume("j4", "wxRj")
        b1, b2, b3 = self.free(base, 3, 4000)
        mx = self.jsb(base)["maxlen"]
        cases = {}
        for line in (self.root / "tests/mpx6-journal.d/replays").read_text().splitlines():
            if line.startswith("#") or "|" not in line:
                continue
            name, spec = line.split("|", 1)
            spec = spec.replace("@B1", str(b1)).replace("@B2", str(b2)).replace("@B3", str(b3))
            spec = spec.replace("@MAX2", str(mx - 2))
            cases[name] = [w.replace("_", " ") for w in spec.split()]
        groups = (("WX-rp-valid", ("A", "B", "Bnf", "C", "C2", "D", "D2", "E", "H")),
                  ("WX-rp-torn", ("F", "G", "I")),
                  ("WX-rp-empty", ("Z",)))
        for row, names in groups:
            why, notes = [], []
            for n in names:
                img = copy(base, self.out / f"j4-{n}.img")
                self.mkjournal(img, cases[n], f"j4-{n}")
                ref = self.reference(img, f"j4-{n}")
                text, facts, events, done = self.boot(f"j4-{n}", img)
                f = self.rp(facts)
                got = [block(img, b) for b in (b1, b2, b3)]
                want = [block(ref, b) for b in (b1, b2, b3)]
                frc = self.fsck_n(img, f"j4-{n}")
                start = self.jsb(img)["start"]
                bad = []
                if not done:
                    bad.append("the boot did not end with WX DONE")
                if f.get("r") != 0:
                    bad.append(f"r={f.get('r')}")
                if got != want:
                    bad.append("blocks " + " ".join(f"{b}:{g[:4].hex()}/{w[:4].hex()}"
                                                    for b, g, w in zip((b1, b2, b3), got, want) if g != w)
                               + " (PAX/e2fsck)")
                if frc != 0:
                    bad.append(f"e2fsck -fn {frc}")
                if start != 0:
                    bad.append(f"the log not empty (s_start {start})")
                if bad:
                    why.append(f"{n}: " + ", ".join(bad) + f" (facts {f})")
                else:
                    notes.append(f"{n} {' '.join(g[:4].hex() for g in got)} tx={f.get('tx')} blocks={f.get('blocks')}")
            self.row(row, not why, "as e2fsck -fy replays them, e2fsck -fn clean after, the log empty: "
                     + "; ".join(notes) + ("" if not why else " -- wrong: " + "; ".join(why)))

    def bad_logs(self):
        """The rows whose logs a careful replay refuses before any write."""
        base = self.volume("bad", "wxRb")
        b1, b2 = self.free(base, 2, 4000)
        pad = self.free(base, (BS - 44) // 8 + 1, 6000)  # with the crossing tag, (bs-44)//8+2 tags
        blocks = struct.unpack_from("<I", block(base, 0), 1024 + 4)[0]
        p = self.places(base)
        start = "start 1 1"

        def img(name, src=None):
            return copy(src or base, self.out / (name + ".img"))
        self.refusal("WX-rp-late-bad-tag", [
            ("late", img("late"), [start, "tx", f"write {b1} a1", f"write {blocks + 7} a2", "commit", "recover"],
             "RANGE")])
        # inode 8 in group 0's table at index 7 (256-byte inodes): its i_block, the root node, at 0x28.
        gd = block(base, 1)
        itb = struct.unpack_from("<I", gd, 8)[0]
        ino8 = 7 * 256
        tree = self.volume("tree", "wxRt", size=2048 * MIB, journal=640)
        tp = self.places(tree)
        if not tp["nodes"]:
            raise RuntimeError("the 640 MiB journal has no extent tree block (depth 0)")
        tb1 = self.free(tree, 1, 4000)[0]
        alias = img("alias")
        _l, run_p, run_n = p["runs"][0]
        if len(p["runs"]) != 1 or run_n < 1024:
            raise RuntimeError(f"the 4 MiB journal is not one run of 1024: {p['runs']}")
        # two leaf entries, logical 0-511 and 512-1023, both on the run's first 512 blocks
        root = struct.pack("<HHHHI", 0xF30A, 2, 4, 0, 0) + struct.pack("<IHHI", 0, 512, 0, run_p) \
            + struct.pack("<IHHI", 512, 512, 0, run_p)
        with alias.open("r+b") as f:
            f.seek(itb * BS + ino8 + 0x28)
            f.write(root)
        self.refusal("WX-rp-self", [
            ("self-log", img("self-log"), [start, "tx", f"write {b1} a1", "write journal:9 ee", "commit", "recover"],
             "SELF"),
            ("self-jsb", img("self-jsb"), [start, "tx", "write journal:0 ee", "commit", "recover"], "SELF"),
            ("self-node", tree, [start, "tx", "write jnode:0 ee", f"write {tb1} a1", "commit", "recover"], "SELF"),
            # the journal over itself through its map: kernel/ext2's overlap check, before the scan
            ("self-alias", alias, [start, "tx", f"write {b1} a1", "commit", "recover"], OVERLAP)])
        incompat = struct.unpack_from("<I", block(base, 0), 1024 + 0x60)[0]
        bitmap = struct.unpack_from("<I", gd, 0)[0]
        jstart = struct.unpack_from("<I", block(base, itb), ino8 + 0x28 + 12 + 8)[0]
        big = self.volume("big", "wxRg", size=3072 * MIB, journal=1025)
        gb1 = self.free(big, 1, 4000)[0]
        self.refusal("WX-rp-layout", [
            ("layout-grow", img("layout-grow"), [start, "tx", f"patch 0 {1024 + 4} {le32(blocks + 4096)}", "commit",
                                                 "recover"], LAYOUT),
            ("layout-feature", img("layout-feature"), [start, "tx", f"patch 0 {1024 + 0x60} {le32(incompat | 0x80)}",
                                                       "commit", "recover"], LAYOUT),
            ("layout-bitmap", img("layout-bitmap"), [start, "tx", f"patch 1 0 {le32(bitmap + 1)}", "commit",
                                                     "recover"], LAYOUT),
            ("layout-inode8", img("layout-inode8"), [start, "tx", f"patch {itb} {ino8 + 0x28 + 12 + 8} {le32(jstart + 1)}",
                                                     "commit", "recover"], LAYOUT),
            # a journal past the preflight's bound: kernel/ext2's size check, before the scan
            ("layout-big", big, [start, "tx", f"write {gb1} a1", "commit", "recover"], BIG)])
        # #604 (notes/ext3-replay.md): a DELETED tag is replayed like any other, as e2fsck -fy and fsck.ext2 both
        # replay it, on both profiles; this row's witness changed from a refusal.
        deleted = img("deleted")
        self.mkjournal(deleted, [start, "tx", f"write {b1} a1", "tagflags 4", f"write {b2} a2", "commit", "recover"],
                       "deleted")
        ref = self.reference(deleted, "deleted")
        _text, facts, _events, done = self.boot("deleted", deleted)
        f = self.rp(facts)
        got = [block(deleted, b) for b in (b1, b2)]
        want = [block(ref, b) for b in (b1, b2)]
        frc = self.fsck_n(deleted, "deleted")
        bad = [x for x, c in (("the boot did not end with WX DONE", not done), (f"r={f.get('r')}", f.get("r") != 0),
                              ("blocks " + " ".join(f"{g[:4].hex()}/{w[:4].hex()}" for g, w in zip(got, want))
                               + " (PAX/e2fsck)", got != want), (f"e2fsck -fn {frc}", frc != 0),
                              ("the log not empty", self.jsb(deleted)["start"] != 0)) if c]
        self.row("WX-rp-flags-deleted", not bad, "a DELETED tag replayed as e2fsck -fy replays it, e2fsck -fn clean "
                 "after, the log empty" + ("" if not bad else " -- wrong: " + ", ".join(bad) + f" (facts {f})"))
        self.refusal("WX-rp-flags-unknown", [
            ("unknown", img("unknown"), [start, "tx", f"write {b1} a1", "tagflags 10", f"write {b2} a2", "commit",
                                          "recover"], "FLAG")], words=r"unknown tag flag")
        self.refusal("WX-rp-flags-uuid-cross", [
            ("uuid-cross", img("uuid-cross"), [start, "tx", *[f"write {x} c1" for x in pad], f"write {b1} c2",
                                                "crossing", "commit", "recover"], "CROSS")])
        # One tag and no LAST_TAG: the walk runs through the zero tail to the block's end (12 + 24 + 24 * 169 = 4092),
        # and only the end refuses it. Two tags (the second SAME_UUID, 8 bytes) leave the tail at 44, where a zero tag's
        # UUID would run past the block (4076 + 8 + 16 > 4096): the UUID bound refuses that log before its end does.
        self.refusal("WX-rp-flags-no-last", [
            ("no-last-1", img("no-last-1"), [start, "tx", f"write {b1} a1", "nolast", "commit", "recover"], "NOLAST"),
            ("no-last-2", img("no-last-2"), [start, "tx", f"write {b1} a1", f"write {b2} a2", "nolast", "commit",
                                              "recover"], "CROSS")])
        # #604: the one replay's revocation set refuses no count, so 4097 distinct revocations are replayed as
        # e2fsck -fy replays them; block 5000, tagged in the first transaction, is one of them and stays unwritten.
        over = img("revoke-overflow")
        self.mkjournal(over, [start, "feature revoke", "tx", f"write {b1} a1", "write 5000 a2", "commit",
                              "tx", "revokes 5000 4097", "commit", "recover"], "revoke-overflow")
        ref = self.reference(over, "revoke-overflow")
        _text, facts, _events, done = self.boot("revoke-overflow", over)
        f = self.rp(facts)
        got = [block(over, b) for b in (b1, 5000)]
        want = [block(ref, b) for b in (b1, 5000)]
        frc = self.fsck_n(over, "revoke-overflow")
        bad = [x for x, c in (("the boot did not end with WX DONE", not done), (f"r={f.get('r')}", f.get("r") != 0),
                              ("blocks " + " ".join(f"{g[:4].hex()}/{w[:4].hex()}" for g, w in zip(got, want))
                               + " (PAX/e2fsck)", got != want), (f"e2fsck -fn {frc}", frc != 0),
                              ("the log not empty", self.jsb(over)["start"] != 0)) if c]
        self.row("WX-rp-flags-revoke-overflow", not bad, "4097 distinct revocations replayed as e2fsck -fy replays "
                 "them (block 5000 revoked, not written), e2fsck -fn clean after, the log empty"
                 + ("" if not bad else " -- wrong: " + ", ".join(bad) + f" (facts {f})"))
        self.refusal("WX-rp-flags-revoke-count", [
            (f"revoke-count-{n}", img(f"revoke-count-{n}"), [start, "feature revoke", "tx", f"write {b1} a1",
                                                             f"revoke {b2}", f"revcount {n}", "commit", "recover"],
             "REVBLOCK")
            for n in (15, 4100, 18)])

    def map_cases(self):
        """WX-rp-overlap-far and WX-rp-indirect: the journal's map as the test entry checks it under #609's run
        storage (runs past the first frame's 85 kept through an index), and the test entry's extent-mapped journal."""
        start = "start 1 1"
        # A journal in 100 extents: 99 pieces laid out in reverse (logical piece k+1 just below piece k on the disk,
        # so no two join), and a last piece of 10 blocks on the first piece's blocks. Runs 85 to 99 are past the
        # first frame; the last overlaps the first.
        far = self.volume("far", "wxRf")
        b1, leaf = self.free(far, 2, 4000)
        p = self.places(far)
        _l, run_p, run_n = p["runs"][0]
        if len(p["runs"]) != 1 or run_n != 1024 or p["nodes"]:
            raise RuntimeError(f"the 4 MiB journal is not one run of 1024 at depth 0: {p}")
        last = 10
        sizes = [(1024 - last) // 99 + (1 if k < (1024 - last) % 99 else 0) for k in range(99)]
        rows, logical, top = [], 0, run_p + 1024
        with far.open("r+b") as f:
            f.seek(run_p * BS)
            data = f.read(1024 * BS)
            for sz in sizes:
                top -= sz
                f.seek(top * BS)
                f.write(data[logical * BS:(logical + sz) * BS])
                rows.append(struct.pack("<IHHI", logical, sz, 0, top))
                logical += sz
            first = run_p + 1024 - sizes[0]
            rows.append(struct.pack("<IHHI", logical, last, 0, first))
            f.seek(leaf * BS)
            f.write(struct.pack("<HHHHI", 0xF30A, len(rows), (BS - 12) // 12, 0, 0) + b"".join(rows))
            gd = block(far, 1)
            itb = struct.unpack_from("<I", gd, 8)[0]
            ino8 = itb * BS + 7 * 256
            f.seek(ino8 + 0x28)
            f.write((struct.pack("<HHHHI", 0xF30A, 1, 4, 1, 0) + struct.pack("<IIHH", 0, leaf, 0, 0)).ljust(60, b"\0"))
            f.seek(ino8 + 0x1C)
            nb = struct.unpack("<I", f.read(4))[0]
            f.seek(ino8 + 0x1C)
            f.write(struct.pack("<I", nb + BS // 512))
        run(["debugfs", "-w", "-R", f"setb {leaf}", far])
        q = self.places(far)
        if len(q["runs"]) != 100 or q["nodes"] != [leaf]:
            raise RuntimeError(f"the rewritten journal is not 100 runs under one leaf: {len(q['runs'])} runs, {q['nodes']}")
        self.refusal("WX-rp-overlap-far", [
            ("far", far, [start, "tx", f"write {b1} a1", "commit", "recover"], OVERLAP)],
            words=r"two logical ranges of the journal on one physical block")
        # An extent volume whose journal keeps its block map (made without extents, the feature set after).
        ind = self.volume("indirect", "wxRi", extents=False)
        gd = block(ind, 1)
        itb = struct.unpack_from("<I", gd, 8)[0]
        flags = struct.unpack_from("<I", block(ind, itb), 7 * 256 + 0x20)[0]
        incompat = struct.unpack_from("<I", block(ind, 0), 1024 + 0x60)[0]
        if flags & 0x80000 or not incompat & 0x40:
            raise RuntimeError(f"not an extent volume with an indirect-mapped journal: i_flags {flags:#x}, incompat {incompat:#x}")
        ib1 = self.free(ind, 1, 4000)[0]
        self.refusal("WX-rp-indirect", [
            ("indirect", ind, [start, "tx", f"write {ib1} a1", "commit", "recover"], INDIRECT)],
            words=r"serves an extent-mapped journal only")

    def wraps(self):
        """WX-rp-wrap and WX-rp-wrap-revoke: three transactions across the 32-bit wrap."""
        base = self.volume("wrap-base", "wxRw")
        b1, b2, b3 = self.free(base, 3, 4000)
        start = "start 4294967294 1"
        cases = (("WX-rp-wrap", "wrap", [start, "tx", f"write {b1} 01", "commit", "tx", f"write {b2} 02", "commit",
                                         "tx", f"write {b3} 03", "commit", "recover"]),
                 ("WX-rp-wrap-revoke", "wrap-revoke", [start, "feature revoke", "tx", f"write {b1} 11", "commit", "tx",
                                                       f"write {b2} 12", "commit", "tx", f"revoke {b1}", "commit",
                                                       "recover"]))
        for row, name, spec in cases:
            img = copy(base, self.out / (name + ".img"))
            self.mkjournal(img, spec, name)
            ref = self.reference(img, name)
            text, facts, events, done = self.boot(name, img)
            f = self.rp(facts)
            got = [block(img, b) for b in (b1, b2, b3)]
            want = [block(ref, b) for b in (b1, b2, b3)]
            seq, rseq = self.jsb(img)["seq"], self.jsb(ref)["seq"]
            bad = []
            if not done:
                bad.append("the boot did not end with WX DONE")
            if f.get("r") != 0:
                bad.append(f"r={f.get('r')}")
            if got != want:
                bad.append("blocks " + " ".join(f"{b}:{g[:4].hex()}/{w[:4].hex()}"
                                                for b, g, w in zip((b1, b2, b3), got, want) if g != w) + " (PAX/e2fsck)")
            if seq != rseq:
                bad.append(f"the journal's next sequence {seq:#x}, e2fsck's {rseq:#x}")
            if self.jsb(img)["start"] != 0:
                bad.append("the log not empty")
            self.row(row, not bad, f"fffffffe, ffffffff and 00000000 replayed as e2fsck -fy replays them (blocks "
                     f"{' '.join(g[:4].hex() for g in got)}, next sequence {seq:#x}, tx={f.get('tx')})"
                     + ("" if not bad else " -- wrong: " + ", ".join(bad) + f" (facts {f})"))

    def faults(self):
        """WX-rp-EIO: a log read, a home write and the FLUSH after the homes, each failed once."""
        base = self.volume("eio", "wxRe")
        b1, b2 = self.free(base, 2, 4000)
        spec = ["start 1 1", "tx", f"write {b1} e1", f"write {b2} e2", "commit", "recover"]
        self.mkjournal(base, spec, "eio")
        ref = self.reference(base, "eio")
        want = [block(ref, b) for b in (b1, b2)]
        p = self.places(base)
        log1 = p["runs"][0][1] + 1  # journal block 1, the descriptor, on the one run
        # the control: the FLUSH after the homes, as the backing flush blkdebug counts
        control = copy(base, self.out / "eio-control.img")
        _t, _f, events, _d = self.boot("eio-control", control)
        homes = [i for i, e in enumerate(events) if e[0] == "write" and e[1] in (b1 * 8, b2 * 8)]
        after = [i for i, e in enumerate(events) if e[0] == "flush" and homes and i > homes[-1]]
        backing, dirty = 0, False
        for e in events[:(after[0] + 1) if after else 0]:
            if e[0] == "write":
                dirty = True
            elif e[0] == "flush":
                backing += 1 if dirty else 0
                dirty = False
        why, notes = [], []
        for kind, rule, sector in (("read", sector_error_rule("read", log1 * 8), log1 * 8),
                                   ("write", sector_error_rule("write", b1 * 8), b1 * 8),
                                   ("flush", flush_error_rule(backing) if backing else None, None)):
            name = f"eio-{kind}"
            img = copy(base, self.out / (name + ".img"))
            jsb_before = block(img, p["jsb"])
            if rule is None:
                why.append(f"{name}: the control boot had no FLUSH after its home writes")
                continue
            cfg = self.out / (name + ".cfg")
            cfg.write_text(rule)
            text, facts, events, done = self.boot(name, img, cfg=cfg)
            f = self.rp(facts)
            errors = [(i, e) for i, e in enumerate(events) if e[3] != 0]
            bad = []
            if not done:
                bad.append("the boot did not end with WX DONE")
            if len(errors) != 1 or errors[0][1][0] != kind or (sector is not None and errors[0][1][1] != sector):
                bad.append(f"the injection hit {[e for _, e in errors]}")
            elif kind == "flush":
                i = errors[0][0]
                if not any(e[0] == "write" and e[1] in (b1 * 8, b2 * 8) for e in events[:i]):
                    bad.append("the failed FLUSH came before the home writes")
                if any(e[0] == "write" and e[1] == p["jsb"] * 8 for e in events[:i]):
                    bad.append("the failed FLUSH came after the journal superblock's write")
            if f.get("r") != -EIO:
                bad.append(f"r={f.get('r')}")
            wrong = self.reason_wrong(f, text, "IO")
            if wrong:
                bad.append(wrong)
            if block(img, p["jsb"]) != jsb_before:
                bad.append("the journal superblock changed")
            again, facts2, _e, done2 = self.boot(name + "-again", img)
            f2 = self.rp(facts2)
            got = [block(img, b) for b in (b1, b2)]
            frc = self.fsck_n(img, name)
            if not done2 or f2.get("r") != 0 or got != want or frc != 0:
                bad.append(f"the fault-free boot after: r={f2.get('r')}, blocks "
                           f"{' '.join(g[:4].hex() for g in got)} (e2fsck's {' '.join(w[:4].hex() for w in want)}), "
                           f"e2fsck -fn {frc}")
            if bad:
                why.append(f"{name}: " + ", ".join(bad) + f" (facts {f})")
            else:
                notes.append(f"{name} hit {errors[0][1][:2]} {self.reason_said(f, 'IO')}")
        self.row("WX-rp-EIO", not why, "each failure once, EIO with the log kept, then a fault-free boot replays as "
                 "e2fsck -fy: " + "; ".join(notes) + ("" if not why else " -- wrong: " + "; ".join(why)))
        img = self.volume("no-flush", "wxRn")
        b = self.free(img, 1, 4000)[0]
        self.mkjournal(img, ["start 1 1", "tx", f"write {b} f1", "commit", "recover"], "no-flush")
        before = sha(img)
        extra = ["-global", "virtio-blk-pci.config-wce=off", "-global", "virtio-blk-pci.write-cache=off"]
        text, facts, events, done = self.boot("no-flush", img, extra=extra)
        f = self.rp(facts)
        writes = [e for e in events if e[0] == "write"]
        bad = [x for x, c in (("the boot did not end with WX DONE", not done), (f"r={f.get('r')}", f.get("r", 0) == 0),
                              (f"{len(writes)} writes", bool(writes)), ("the image changed", sha(img) != before),
                              ("no request trace", not events)) if c]
        wrong = self.reason_wrong(f, text, BARRIER)
        if wrong:
            bad.append(wrong)
        self.row("WX-rp-no-flush", not bad, "a device without FLUSH: refused before any write, the log kept: "
                 + self.reason_said(f, BARRIER) + ("" if not bad else " -- wrong: " + ", ".join(bad) + f" (facts {f})"))

    # --- the cut rows -------------------------------------------------------------------------

    def epochs_run(self, name, img):
        """A boot of img through the flush-keeping disk: (facts, epochs)."""
        sock = self.out / (name + ".sock")
        disk = flushdisk()(img, sock)
        disk.start()
        _text, facts, _events, done = self.boot(name, nbd=sock)
        disk.join(timeout=30)
        if disk.error:
            raise RuntimeError("the flush-keeping disk failed: " + disk.error)
        return facts, done, [e for e in disk.epochs if e], disk.stats

    def relabel(self, img, label):
        with open(img, "r+b") as f:
            f.seek(1024 + 120)
            f.write(label.encode().ljust(16, b"\0"))

    def prefix_replays(self, name, base, epochs, expect):
        """Every durable prefix of base: its replay by PAX and by e2fsck -fy holds `expect(k)` (block ->
        byte) for prefix k; the problems found."""
        bad = []
        cur = copy(base, self.out / (name + "-prefix.img"))
        for k, epoch in enumerate(epochs):
            with open(cur, "r+b") as f:
                for sector, data in epoch:
                    f.seek(sector * 512)
                    f.write(data)
            want = expect(cur, k)
            pax = copy(cur, self.out / f"{name}-{k}.img")
            self.relabel(pax, "wxRc")
            ref = self.reference(pax, f"{name}-{k}")
            _t, facts, _e, done = self.boot(f"{name}-{k}", pax)
            f = self.rp(facts)
            for who, path in (("PAX", pax), ("e2fsck", ref)):
                wrong = [b for b, byte in want.items() if block(path, b) != bytes([byte]) * BS]
                if wrong:
                    bad.append(f"prefix {k}: {who} leaves {len(wrong)} blocks unlike the committed transactions "
                               f"(block {wrong[0]}: {block(path, wrong[0])[:4].hex()}, want {want[wrong[0]]:02x})")
            if not done or f.get("r") != 0:
                bad.append(f"prefix {k}: PAX's replay r={f.get('r')}")
            pax.unlink()
            ref.unlink()
        return bad

    def committed(self, img, first_seq):
        """The workload's transactions whose commit blocks are on img: their numbers (t = 1 on)."""
        out = run(["python3", "-I", self.root / "tools/mkjournal", img, "--commits"])
        done = set()
        for line in out.splitlines():
            m = re.match(r"commit (\d+) at", line)
            if m:
                done.add(((int(m[1]) - first_seq) & 0xFFFFFFFF) + 1)
        return done

    def cut(self, row, kind):
        name = "cut-" + kind
        base = self.volume(name, "wxW" + kind)
        first_seq = self.jsb(base)["seq"]
        img = copy(base, self.out / (name + "-run.img"))
        facts, done, epochs, stats = self.epochs_run(name, img)
        acks = facts.get("ack") or []
        keys = [f["b"] for f in facts.get("key") or []]
        ok_acks = [a["t"] for a in acks if a.get("commit") == 0 and a.get("admit") == 0]
        bad = []
        if not done:
            bad.append("the workload's boot did not end with WX DONE")
        if not acks or len(ok_acks) != len(acks):
            bad.append(f"acknowledged {ok_acks} of {[a.get('t') for a in acks]}")
        if not keys:
            bad.append("no workload blocks named")
        if kind == "k" and not any(a.get("checkpoints", 0) > 0 for a in acks):
            bad.append("no checkpoint in the workload")

        def expect(cur, k):
            ts = self.committed(cur, first_seq)
            last = max(ts) if ts else 0
            return {b: last for b in keys}
        if not bad:
            bad += self.prefix_replays(name, base, epochs, expect)
            final = copy(base, self.out / (name + "-final.img"))
            with open(final, "r+b") as f:
                for epoch in epochs:
                    for sector, data in epoch:
                        f.seek(sector * 512)
                        f.write(data)
            if max(self.committed(final, first_seq) or {0}) < max(ok_acks or [0]):
                bad.append("an acknowledged transaction's commit is not on the disk the halt left")
        self.row(row, not bad, f"{len(ok_acks)} transactions acknowledged, {len(epochs)} durable points "
                 f"({stats}), every prefix replayed by PAX and by e2fsck -fy keeps the committed transactions' blocks"
                 + ("" if not bad else " -- wrong: " + "; ".join(bad[:6])))
        return base, epochs, keys, ok_acks

    def cut_replay(self, base, epochs, keys, acks):
        """WX-cut-replay: the commit workload's last disk, needing its replay, replayed by PAX through the
        flush-keeping disk; every durable prefix of that replay, replayed again, keeps every block."""
        src = copy(base, self.out / "cut-replay-src.img")
        with open(src, "r+b") as f:
            for epoch in epochs:
                for sector, data in epoch:
                    f.seek(sector * 512)
                    f.write(data)
        self.relabel(src, "wxRc")
        last = max(acks or [0])
        bad = []
        if self.jsb(src)["start"] == 0:
            bad.append("the source's log is empty: nothing to replay")
        run_img = copy(src, self.out / "cut-replay-run.img")
        facts, done, rep, stats = self.epochs_run("cut-replay", run_img)
        f = self.rp(facts)
        if not done or f.get("r") != 0:
            bad.append(f"the replay through the flush-keeping disk: r={f.get('r')}")
        if not bad:
            bad += self.prefix_replays("cut-replay", src, rep, lambda cur, k: {b: last for b in keys})
        self.row("WX-cut-replay", not bad, f"PAX's replay of {last} committed transactions cut at each of its "
                 f"{len(rep)} durable points ({stats}): the next replay, by PAX and by e2fsck -fy, gives every block"
                 + ("" if not bad else " -- wrong: " + "; ".join(bad[:6])))

    def main(self):
        self.j4()
        self.bad_logs()
        self.map_cases()
        self.wraps()
        self.faults()
        base, epochs, keys, acks = self.cut("WX-cut-commit", "c")
        self.cut("WX-cut-checkpoint", "k")
        self.cut_replay(base, epochs, keys, acks)
        return 1 if self.failed else 0


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--kernel", required=True, type=Path)
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    return Rows(args).main()


if __name__ == "__main__":
    sys.exit(main())
