#!/usr/bin/env python3
"""X2a's writer rows (WW): one boot of kernel/kmain_journal_wx.lu on its writer's disk.

    ww.py --kernel KMAIN_JOURNAL_WX.elf [--firmware bios|uefi] OUT
    ww.py --selftest OUT

notes/ext4-writer.md says what each row holds. The disk, wxE, is made here by the pinned mke2fs through tools/e2fs
(wx.py's extent profile: filetype and extent, sparse_super and large_file, has_journal, 256-byte inodes, no flex_bg;
512 MiB, a 32 MiB journal), with eleven empty extent files and one uninitialized range made by the pinned debugfs in
a fixed order (inodes 12 to 22). The guest writes and truncates them through the test kernel's adapter and prints one
facts line a file (`WX ww-<file> key=value ...`); this script judges them, then reads the image with the pinned
debugfs (`stat`, `ex`, `cat`) and e2fsck -fn.

Prints `PASS <row> ...` or `FAIL <row> ...` at column 0, one a row. Exit 0 when every row held, 1 otherwise.
--selftest boots nothing: it holds the `ex` parser to made-up trees, then makes a small extent volume, fallocates a
range with the pinned debugfs and reads it back through the parser.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,"
           "^ext_attr,^resize_inode,^dir_index,^orphan_file")
BS = 4096
EXTENTS_FL = 0x80000
LEAF_MAX = (BS - 12) // 12
# the files in the order debugfs makes them (inodes 12 on); `unw` gets an uninitialized range of 16 blocks
NAMES = ("extend", "ra", "rb", "la", "lb", "ta", "tb", "tc", "td", "tp", "unw")
INO = {n: 12 + k for k, n in enumerate(NAMES)}
# what each file is after the guest (notes/ext4-writer.md): size in blocks; its data blocks; the blocks written and
# their byte ([start, end) and byte); the tree's depth and leaf extents where the row names them
WANT = {
    "extend": dict(size=100, data=100, bytes=[(0, 100, 0x11)], depth=0, extents=[(0, 99, False)]),
    "ra": dict(size=6, data=6, bytes=[(0, 6, 0x13)], depth=1, extents=[(k, k, False) for k in range(6)]),
    "rb": dict(size=6, data=6, bytes=[(0, 6, 0x14)], depth=1, extents=[(k, k, False) for k in range(6)]),
    "la": dict(size=1400, data=1400, bytes=[(0, 1400, 0x15)], depth=2, extents=[(k, k, False) for k in range(1400)]),
    "lb": dict(size=1400, data=1400, bytes=[(0, 1400, 0x16)], depth=2, extents=[(k, k, False) for k in range(1400)]),
    "ta": dict(size=25, data=15, bytes=[(0, 10, 0x17), (20, 25, 0x18)], mapped=[(0, 9), (20, 24)]),
    "tb": dict(size=5, data=5, bytes=[(0, 5, 0x27)], mapped=[(0, 4)]),
    "tc": dict(size=0, data=0, bytes=[], mapped=[]),
    "td": dict(size=0, data=0, bytes=[], mapped=[]),
    "tp": dict(size=6, data=6, bytes=[(0, 6, 0x21)], depth=1, extents=[(k, k, False) for k in range(6)]),
    "unw": dict(size=7, data=16, bytes=[(5, 7, 0x55)], extents=[(0, 4, True), (5, 6, False), (7, 15, True)]),
}
LOOKS = 2 * 8 + 8  # entries looked at for a written block: 2 * log2(LEAF_MAX) + 8, never the leaf's size
LEAF = re.compile(r"^\s*(\d+)/\s*(\d+)\s+(\d+)/\s*(\d+)\s+(\d+)\s*-\s*(\d+)\s+(\d+)\s*-\s*(\d+)\s+(\d+)\s*(Uninit)?\s*$")
INDEX = re.compile(r"^\s*(\d+)/\s*(\d+)\s+(\d+)/\s*(\d+)\s+(\d+)\s*-\s*(\d+)\s+(\d+)\s+(\d+)\s*$")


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


def tree(text):
    """debugfs `ex`'s output: (depth, leaf extents [(first, last, uninit)], tree blocks, the most entries a leaf
    holds), or None when a line is neither a header, a leaf line nor an index line."""
    depth, leaves, index, most = 0, [], 0, 0
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith(("Level", "debugfs")):
            continue
        m = LEAF.match(line)
        if m:
            depth = int(m[2])
            if int(m[1]) != depth:
                return None
            leaves.append((int(m[5]), int(m[6]), m[10] is not None))
            most = max(most, int(m[4]))
            continue
        m = INDEX.match(line)
        if m:
            depth = int(m[2])
            index += 1
            continue
        return None
    return depth, leaves, index, most


def mapped(leaves):
    """The logical ranges the extents cover, joined where they touch."""
    out = []
    for a, b, _u in sorted(leaves):
        if out and a == out[-1][1] + 1:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def walk_why(f):
    """What is wrong with the cost of finding a block: the kernel's count of tree entries looked at, for each write."""
    if not f.get("writes") or not f.get("looked"):
        return ["no count"]
    return [f"{f['looked']} entries for {f['writes']} writes: {f['looked'] / f['writes']:.0f} each, at most {LOOKS}"] if f["looked"] > LOOKS * f["writes"] else []


def hurt_why(f, tries, kept):
    """What is wrong with a tree damaged `tries` times; `kept`: the cache was not told, so the block was still taken as checked."""
    if f.get("tries") != tries or f.get("good") != 0 or not f.get("leaf") or not f.get("index"):
        return [f"the tries were not made: {f}"]
    out = []
    if f["refused"] != tries:
        out.append(f"{tries - f['refused']} of {tries} damaged trees were written through (bits {f['let']:#x})")
    if f["again"] != tries:
        out.append(f"{tries - f['again']} of {tries} writes failed once the tree was whole again")
    if kept and f["looked"] > LOOKS:
        out.append(f"the block was not taken as checked: {f['looked']} entries looked at")
    return out


def cut_why(f):
    """What is wrong with the cut over a damaged entry: -EUCLEAN, the file as long as it was, and written once it is whole."""
    return [] if (f.get("r"), f.get("size"), f.get("good")) == (-117, 1400 * BS, 0) else [f"{f} (want r -117, size {1400 * BS}, good 0)"]


def facts_of(text):
    """Each `WX name key=value ...` line of the serial, by its name."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"WX (\S+)((?: \w+=\S+)*)$", line)
        if m:
            out[m[1]] = {k: (None if v == "na" else int(v, 0)) for k, v in re.findall(r" (\w+)=(\S+)", m[2])}
    return out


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

    def debugfs(self, img, cmd):
        return run(["debugfs", "-R", cmd, img])

    def cat(self, img, ino):
        r = process(["debugfs", "-R", f"cat <{ino}>", img], capture_output=True)
        return r.stdout if r.returncode == 0 else None

    def stat(self, img, ino):
        t = self.debugfs(img, f"stat <{ino}>")
        get = lambda k: (lambda m: int(m[1], 0) if m else None)(re.search(rf"\b{k}:\s*(0x[0-9a-fA-F]+|\d+)", t))
        return {"size": get("Size"), "blocks": get("Blockcount"), "flags": get("Flags")}

    def make(self):
        p = self.out / "wxE.img"
        with p.open("wb") as f:
            f.truncate(512 * 1024 * 1024)
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-ww-wxE"))
        run(["mke2fs", "-q", "-F", "-t", "ext4", "-b", "4096", "-I", "256", "-O", PROFILE, "-J", "size=32",
             "-L", "wxE", "-U", u, "-E", "nodiscard", p])
        cmds = self.out / "fixture.cmds"
        cmds.write_text("".join(f"write /dev/null {n}\n" for n in NAMES) + "fallocate unw 0 15\n")
        (self.out / "fixture.txt").write_text(run(["debugfs", "-w", "-f", cmds, p]))
        why = []
        check = process(["e2fsck", "-fn", str(p)], capture_output=True, text=True)
        (self.out / "fixture-fsck.txt").write_text(f"exit {check.returncode}\n" + check.stdout + check.stderr)
        if check.returncode:
            why.append(f"e2fsck -fn {check.returncode}")
        for n in NAMES:
            t = self.debugfs(p, f"stat {n}")
            m = re.search(r"Inode:\s*(\d+)", t)
            got = int(m[1]) if m else None
            if got != INO[n]:
                why.append(f"{n} is inode {got}, not {INO[n]}")
            st = self.stat(p, INO[n])
            if st["flags"] is None or not st["flags"] & EXTENTS_FL:
                why.append(f"{n} flags {st['flags']}: no EXTENTS_FL")
        t = tree(self.debugfs(p, f"ex <{INO['unw']}>"))
        if t is None or t[1] != [(0, 15, True)]:
            why.append(f"unw's extents {t}: not one uninitialized extent 0 to 15")
        self.img = p
        self.row("WW-fixture", not why, "wxE: the extent profile, 512 MiB, eleven empty extent files at inodes 12 to 22, "
                 "unw's blocks 0 to 15 uninitialized, e2fsck -fn clean" + ("" if not why else " -- wrong: " + "; ".join(why)))
        return not why

    def boot(self):
        iso = self.out / "boot.iso"
        run([self.root / "tools/mkimage", self.a.kernel, iso])
        serial = self.out / "serial.txt"
        argv = [self.root / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial,
                "--timeout", "900", "--elf", self.a.kernel, "--marker", "WX DONE|.*PANIC .*",
                "--qemu", "-m", "--qemu", "512M",
                "--qemu", "-drive", "--qemu", f"file={self.img},if=none,id=d0,format=raw",
                "--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d0"]
        r = process(argv + [iso], capture_output=True, text=True)
        (self.out / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
        self.facts = facts_of(text)
        done = "WX DONE" in text
        panic = re.search(r"PANIC .*", text)
        o, e = self.facts.get("ww-open", {}), self.facts.get("ww-end")
        self.row("WW-boot", done and not panic and r.returncode == 0 and o.get("open") == 0 and e is not None,
                 f"the guest opened wxE for admitted operations (open {o.get('open')}, read-only {o.get('ro')}), ran every "
                 f"step and halted (end {e})" + ("" if done else ": no WX DONE") + (": " + panic[0] if panic else "")
                 + ("" if r.returncode == 0 else f": qemu-halt exit {r.returncode}"))

    def file(self, n):
        """File n after the guest: [] or what is wrong against WANT and its facts."""
        w, bad = WANT[n], []
        f = self.facts.get("ww-" + n)
        if f is None:
            return ["no facts line"]
        if f.get("r") != 0:
            bad.append(f"r={'na' if f.get('r') is None else f.get('r')}")
        if f.get("readback") != f.get("of"):
            bad.append(f"readback {f.get('readback')} of {f.get('of')}")
        st = self.stat(self.img, INO[n])
        if st["size"] != w["size"] * BS:
            bad.append(f"size {st['size']}, not {w['size'] * BS}")
        t = tree(self.debugfs(self.img, f"ex <{INO[n]}>"))
        if t is None:
            return bad + ["debugfs ex unreadable"]
        depth, leaves, _index, most = t
        if "depth" in w and depth != w["depth"]:
            bad.append(f"depth {depth}, not {w['depth']}")
        if "extents" in w and sorted(leaves) != sorted(w["extents"]):
            bad.append(f"{len(leaves)} extents {sorted(leaves)[:6]}{' ...' if len(leaves) > 6 else ''}, not "
                       f"{len(w['extents'])} {w['extents'][:6]}{' ...' if len(w['extents']) > 6 else ''}")
        if "mapped" in w and mapped(leaves) != w["mapped"]:
            bad.append(f"mapped {mapped(leaves)}, not {w['mapped']}")
        if most > LEAF_MAX:
            bad.append(f"a leaf of {most} entries, past {LEAF_MAX}")
        data = self.cat(self.img, INO[n])
        if data is None:
            bad.append("debugfs cat failed")
        else:
            want = bytearray(w["size"] * BS)
            for a, b, x in w["bytes"]:
                want[a * BS:b * BS] = bytes([x]) * ((b - a) * BS)
            if bytes(want) != data:
                k = next((i for i in range(min(len(want), len(data))) if want[i] != data[i]), min(len(want), len(data)))
                bad.append(f"the bytes differ from byte {k} ({len(data)} read, {len(want)} wanted)")
        return bad

    def judge(self, row, names, what):
        why = []
        for n in names:
            bad = self.file(n)
            if bad:
                why.append(f"{n}: " + ", ".join(bad))
        self.row(row, not why, what + ("" if not why else " -- wrong: " + "; ".join(why)))

    def iblocks(self):
        why, told = [], []
        for n in NAMES:
            f = self.facts.get("ww-" + n, {})
            st = self.stat(self.img, INO[n])
            t = tree(self.debugfs(self.img, f"ex <{INO[n]}>"))
            if t is None:
                why.append(f"{n}: debugfs ex unreadable")
                continue
            data = sum(b - a + 1 for a, b, _u in t[1])
            want = 8 * (data + t[2])
            if data != WANT[n]["data"]:
                why.append(f"{n}: {data} data blocks, not {WANT[n]['data']}")
            if st["blocks"] != want or f.get("blocks") != want:
                why.append(f"{n}: i_blocks {f.get('blocks')} (guest), {st['blocks']} (debugfs), {want} for {data} data "
                           f"and {t[2]} tree blocks")
            told.append(f"{n} {st['blocks']}")
        self.row("WW-iblocks", not why, "every file's i_blocks is its data and tree blocks, the guest's and debugfs's "
                 "alike: " + ", ".join(told) + ("" if not why else " -- wrong: " + "; ".join(why)))

    def fsck(self):
        r = process(["e2fsck", "-fn", str(self.img)], capture_output=True, text=True)
        (self.out / "fsck.txt").write_text(f"exit {r.returncode}\n" + r.stdout + r.stderr)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        self.row("WW-fsck", r.returncode == 0, f"e2fsck -fn on wxE after the guest: exit {r.returncode}"
                 + ("" if r.returncode == 0 else ": " + " | ".join(lines[:8])))

    def main(self):
        if not self.make():
            return 1
        self.boot()
        self.judge("WW-extend", ["extend"], "a contiguous append, ten writes of ten blocks: one extent of 100")
        self.judge("WW-split-root", ["ra", "rb"], "six one-block extents each, written in turn: the root moved into a "
                   "leaf, depth 1")
        self.judge("WW-split-leaf", ["la", "lb"], "1,400 one-block extents each, written in turn: leaves split at 340, "
                   "the index past four, depth 2")
        for row, why, what in (
                ("WW-walk", walk_why(self.facts.get("ww-walk", {})), f"la's and lb's 2,800 blocks, one a write: at most {LOOKS} tree entries looked at for each, "
                 f"{self.facts.get('ww-walk', {}).get('looked')} in all, {self.facts.get('ww-walk', {}).get('most')} at the most"),
                ("WW-hurt-told", hurt_why(self.facts.get("ww-hurt-told", {}), 29, False), "29 damaged tree entries, the cache told of each: every write refused, and made once the entry is whole"),
                ("WW-hurt-kept", hurt_why(self.facts.get("ww-hurt-kept", {}), 23, True), "23 damaged entries in tree blocks checked before, the cache not told, each one the write uses: the same"),
                ("WW-hurt-cut", cut_why(self.facts.get("ww-hurt-cut", {})), "a cut over a damaged entry of a leaf checked before: refused, nothing cut")):
            self.row(row, not why, what + ("" if not why else " -- wrong: " + "; ".join(why)))
        self.judge("WW-trunc", ["ta", "tb", "tc", "td", "tp"], "truncations across an extent, inside one, and to nothing "
                   "(a depth-1 tree's leaf freed); the neighbour written beside it as it was")
        self.judge("WW-unwritten", ["unw"], "a write inside an uninitialized extent: the written blocks initialized, the "
                   "rest uninitialized, read as zeros")
        self.iblocks()
        self.fsck()
        return 1 if self.failed else 0


def selftest(out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    bad = 0

    def say(step, ok, text):
        nonlocal bad
        print(f"SELFTEST {step} {'ok' if ok else 'RED'} {text}", flush=True)
        bad += 0 if ok else 1

    flat = "Level Entries       Logical      Physical Length Flags\n 0/ 0   1/  1     0 -    99  33793 - 33892    100 \n"
    say("ex-flat", tree(flat) == (0, [(0, 99, False)], 0, 1), f"{tree(flat)}")
    deep = ("Level Entries       Logical      Physical Length Flags\n"
            " 0/ 1   1/  1     0 - 4294967295  33000          4294967296\n"
            " 1/ 1   1/  3     0 -     4  33001 - 33005      5 Uninit\n"
            " 1/ 1   2/  3     5 -     6  33006 - 33007      2 \n"
            " 1/ 1   3/  3     7 -    15  33008 - 33016      9 Uninit\n")
    say("ex-deep", tree(deep) == (1, [(0, 4, True), (5, 6, False), (7, 15, True)], 1, 3), f"{tree(deep)}")
    say("ex-junk", tree(flat + "something else\n") is None, "a line neither leaf nor index is refused")
    hurt = dict(leaf=9, index=8, good=0, looked=17, tries=23, refused=23, again=23, let=0)
    say("walk", walk_why(dict(writes=10, looked=240)) == [] and len(walk_why(dict(writes=10, looked=241))) == 1 and len(walk_why({})) == 1, "the bound on entries looked at")
    say("hurt", hurt_why(hurt, 23, True) == [] and all(len(hurt_why(dict(hurt, **{k: x}), 23, True)) == 1 for k, x in
        (("refused", 22), ("again", 22), ("looked", 345), ("tries", 22), ("good", 5), ("leaf", 0))) and hurt_why(dict(hurt, looked=345), 23, False) == [], "each fault of a damaged tree's row seen")
    cut = [cut_why(facts_of(f"WX ww-hurt-cut r={r} size={n} good={g}").get("ww-hurt-cut", {})) for r, n, g in
           ((-117, 5734400, 0), (0, 5693440, 0), (-117, 5693440, 0), (-5, 5734400, 0), (-117, 5734400, -117))]
    say("cut", cut[0] == [] and all(cut[1:]) and cut_why({}) != [], "the kernel's own line for a refused cut passes, a cut made or another error does not")
    say("mapped", mapped([(20, 24, False), (0, 4, True), (5, 9, False)]) == [(0, 9), (20, 24)], "ranges joined")
    try:
        img = out / "st.img"
        with img.open("wb") as f:
            f.truncate(64 * 1024 * 1024)
        run(["mke2fs", "-q", "-F", "-t", "ext4", "-b", "4096", "-I", "256", "-O", PROFILE, "-J", "size=4", "-L", "wxS",
             "-U", str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-ww-st")), "-E", "nodiscard", img])
        cmds = out / "st.cmds"
        cmds.write_text("write /dev/null a\nwrite /dev/null u\nfallocate u 0 15\n")
        run(["debugfs", "-w", "-f", cmds, img])
        t = run(["debugfs", "-R", "ex u", img])
        say("tools-ex", tree(t) == (0, [(0, 15, True)], 0, 1), f"{tree(t)}: {t.strip()[-160:]}")
        s = run(["debugfs", "-R", "stat a", img])
        m = re.search(r"Inode:\s*(\d+)", s)
        say("tools-ino", m is not None and int(m[1]) == 12, f"the first file made is inode {m[1] if m else None}")
        fl = re.search(r"Flags:\s*(0x[0-9a-fA-F]+)", s)
        say("tools-flags", fl is not None and int(fl[1], 16) & EXTENTS_FL, f"flags {fl[1] if fl else None}")
    except (RuntimeError, OSError) as e:
        say("tools", False, str(e)[:300])
    print(f"ww-selftest: {bad} RED")
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--kernel", type=Path)
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("out", type=Path)
    a = p.parse_args()
    if a.selftest:
        return selftest(a.out)
    if a.kernel is None:
        p.error("--kernel is needed")
    return Rows(a).main()


if __name__ == "__main__":
    sys.exit(main())
