#!/usr/bin/env python3
"""The ext3 journal rows through the real mount (JP-*): kmain_console on a root disk whose /etc/pax-run is
`mounts vol /dev/vdb /mnt ext3` then `mounts volcost /dev/vdb /mnt ext3 5`, the case's volume as the second disk
(vdb).

    jp.py --kernel KMAIN_CONSOLE.elf --disk JP.img [--paxext2 PAXEXT2] [--firmware bios|uefi] OUT
    jp.py --selftest [--paxext2 PAXEXT2] OUT

JP.img is tests/mpx6-journal's `jp` disk (a 128 MiB GPT disk whose root holds the probe; it is copied, never
written). The case volumes are made by tools/mkdisk or by the pinned mke2fs (tools/e2fs) on sparse files, or by
paxext2 (PAX's installer's writer); every check of them after a boot is pinned e2fsprogs'. A journal's runs, tree
blocks and extents are read by tools/mkjournal's own volume reader (inode 8's i_block and indirect blocks).

  JP-runs          a clean, mke2fs-default 32 GiB volume (a 65536-block journal; mke2fs puts each of inode 8's
                   indirect blocks inline, so it is in 67 runs): mount(2) answers 0, a file is written, synced and
                   read back, the volume is unmounted with the journal's own line, e2fsck -fn finds it clean and
                   debugfs reads the file.
  JP-big-journal   the same for 262144-block journals: 4 GiB at 4 KiB with `-J size=1024` (265 runs) and 1 GiB at
                   1 KiB with `-J size=256`.
  JP-runs-lookup   the 4 GiB volume (265 runs) with a committed log tools/mkjournal writes across each boundary of
                   kernel/journal's run storage (runs 84/85: the first frame into the index's first frame;
                   254/255: that frame into the next) and at the ring's end (run 264), wrapping to its start: the
                   mount replays it, and every home block is what e2fsck -fy's replay of a copy leaves.
  JP-runs-cost     PAX's own volume (paxext2 --journal 4096: one run) mounted and unmounted five times: the frames
                   held while mounted (MemFree) and mount(2)'s time, held to the trunk baseline COST_BASELINE (the
                   frames exactly; the median time within 1.25 times plus 2 ms, judged only with
                   PAX_JP_COST_BAND=1). Each of 25 mounts is timed by the TSC, its rate measured against
                   the 10 ms clock over half a second.
  JP-runs-cost-1g  the 4 GiB volume's 25 mounts against PAX's: the 1 GiB journal's extra mount time, within the
                   prediction COST_1G_EXTRA_US.
  JP-layout        static: layout.py on kernel/journal's source, so the run frame's bytes and the record's words each
                   part owns (#609's runs; the extent preflight's lists) never overlap.
  JP-runs-ceiling  a 2 GiB volume's 131072-block journal moved block by block (fragment.py) into exactly CEILING
                   pieces (runs plus footprint extents) mounts, written, read back, unmounted, e2fsck -fn clean;
                   one piece more is refused by name with its count, the volume byte for byte as it was.

--selftest boots nothing and needs no kernel: it runs every external command the rows use on small volumes
(tools/mkdisk, the pinned mke2fs, debugfs, e2fsck, tools/mkjournal's reader, spec writer and --dump, cp, the
paxext2 given, tools/qemu-halt's presence), and holds the lookup's reference path end to end: a log written across
a run boundary, e2fsck -fy's replay of a copy leaving every home block filled. `SELFTEST <step> ok|RED ...` lines.

Prints `PASS <row> <firmware>: ...` or `FAIL <row> <firmware>: ...` at column 0, one a row, and `JP <row> witness:
...` lines saying what was seen. Exit 0 when every row held, 1 otherwise, 2 on a tool error.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import statistics
import struct
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[2]
MK = ROOT / "tools/mkjournal"
EPOCH = "1700000000"
NOTE = "pax#604: written through the mount"
GIB = 1 << 30
MIB = 1 << 20
COST_MOUNTS = 25
RUN_FIRST, RUN_PER = 85, 170  # kernel/journal's run storage: runs in the first frame, then in each index-held frame
CEILING = 87040  # the pieces kernel/journal keeps (notes/ext3-runs.md)
FRAGMENT = Path(__file__).resolve().parent / "fragment.py"
# JP-runs-cost's baseline: trunk's frames held while mounted, and its warm mount(2) times (µs, by the TSC) as
# (median, spread), by firmware, committed before the change. The frames: 10 on each leg and every mount, in three
# runs. The times: one run's 25 a leg, the first dropped. The first mount of a boot is the cold
# one (2533 and 2378 µs, the volume's metadata read from the disk), and that cost is the same blocks read on trunk and
# on the change. So the median and the spread (90th percentile less 10th) are of the 24 warm mounts: bios 1778 and
# 174, uefi 1761 and 1470 (its warm mounts reach 4531: the uefi leg's band is wide). The band (PAX_JP_COST_BAND=1):
# the warm median at most trunk's plus twice trunk's spread, and never less than 300 µs of room.
COST_BASELINE = {"bios": (10, (1778, 174)), "uefi": (10, (1761, 1470))}
# JP-runs-cost-1g's prediction: the 4 GiB volume's 1 GiB journal (262,144 blocks, 265 runs, 258 tree blocks) mounts
# 1.0 to 36.6 ms slower than PAX's 4096-block one (warm median against warm median), derived before the walk by the
# map was timed. The first prediction, 55 to 150 ms, was committed before the change for a walk that asked bmap for
# each journal block; a quiet run read +146.7 (bios) and +148.1 ms (uefi). The model: a mount costs r for each tree
# block read (the map is read again at every mount), the walk's cost for each journal block, and a little for each
# run. In that run, the 1 KiB volume (the same 262,144 blocks, 771 more tree blocks) was 39.0 and 40.4 ms slower, so r
# is at most 52.4 µs; the 32 GiB volume (196,608 fewer blocks, 192 fewer tree blocks, 198 fewer runs at no more than
# 1 µs each) was 113.9 and 115.1 ms faster, so the old walk cost at least 0.527 µs a block. The new walk asks the cache
# for nothing between indirect blocks: at most 0.10 µs a block. The most is then the old extra less 262,144 blocks at
# 0.427 µs, plus PAX's own median in case its walk was all of it: 36.6 ms. The least is the 253 more tree blocks than
# PAX's at 1 µs (a request's exits) and 258,048 more blocks at 0.003 µs (a few cycles): 1.0 ms.
COST_1G_EXTRA_US = (1000, 36600)


class ToolError(Exception):
    pass


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise ToolError(f"command failed ({r.returncode}): {list(map(str, argv))}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout + r.stderr


def serial_norm(text):
    """tools/lib.sh's serial_norm: the terminal's escapes and carriage returns removed."""
    text = re.sub(r"\x1b\[[0-9;?=<>]*[A-Za-z]", "", text)
    text = re.sub(r"\x1b[()][A-Za-z0-9]", "", text)
    text = re.sub(r"\x1b[c78DEHM=>]", "", text)
    return text.replace("\r", "")


def sparse_copy(src, dst):
    if Path(dst).exists():
        Path(dst).unlink()
    r = subprocess.run(["cp", "--sparse=always", str(src), str(dst)], capture_output=True, text=True)
    if r.returncode:
        raise ToolError(f"cp --sparse=always {src} {dst}: {r.stderr.strip()}")


# --- volumes ------------------------------------------------------------------------------------------------------

def mk_default(path, size, label):
    """tools/mkdisk --journal: the pinned mke2fs's own defaults for the size, sparse. Its journal's size, printed."""
    out = run([ROOT / "tools/mkdisk", "--journal", "--label", label, size, path], env={**os.environ, "SOURCE_DATE_EPOCH": EPOCH})
    m = re.search(r"mkdisk: ext3: a journal of (\d+) blocks", out)
    return int(m[1]) if m else None


def mk_e2(path, size_bytes, bs, jmib, label):
    """The pinned mke2fs -t ext3 with `-J size=JMIB` on a sparse file, the journal not zeroed (lazy_journal_init)."""
    if Path(path).exists():
        Path(path).unlink()
    with open(path, "wb") as f:
        f.truncate(size_bytes)
    u = str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-jp:" + label))
    run(["mke2fs", "-q", "-F", "-t", "ext3", "-b", str(bs), "-J", f"size={jmib}", "-E", "lazy_journal_init=1,nodiscard",
         "-L", label, "-U", u, path], env={**os.environ, "E2FSPROGS_FAKE_TIME": EPOCH})


def mk_pax(path, paxext2, label):
    """PAX's installer's writer: a 256 MiB ext3 volume whose 4096-block journal is written first, as one run."""
    if Path(path).exists():
        Path(path).unlink()
    run([paxext2, "--journal", "4096", "--label", label, "256M", path], env={**os.environ, "SOURCE_DATE_EPOCH": EPOCH})


def geometry(vol):
    """Inode 8 as tools/mkjournal's reader maps it: its blocks, runs [(logical, physical, n)], tree blocks, the
    physical extents of its log and tree blocks together, and the journal superblock's s_first and s_maxlen."""
    try:
        api = runpy.run_path(str(MK), run_name="jp_mkjournal")
        v = api["Vol"](str(vol), 0)
    except SystemExit as e:
        raise ToolError(f"tools/mkjournal's reader refused {vol}: exit {e.code}")
    try:
        m = list(v.map)
        raw = v.inode(v.jino)
        ptrs = struct.unpack_from("<15I", raw, 0x28)
        per = v.bs // 4
        tree = []

        def walk(b, lvl):
            tree.append(b)
            if lvl > 1:
                for x in struct.unpack("<%dI" % per, v.block(b)):
                    if x:
                        walk(x, lvl - 1)
        if not struct.unpack_from("<I", raw, 0x20)[0] & 0x80000:
            for k, lvl in ((12, 1), (13, 2), (14, 3)):
                if ptrs[k]:
                    walk(ptrs[k], lvl)
        maxlen, first = struct.unpack_from(">II", v.block(m[0]), 0x10)
        bs = v.bs
    finally:
        v.f.close()
    runs = []
    for j, b in enumerate(m):
        if runs and runs[-1][0] + runs[-1][2] == j and runs[-1][1] + runs[-1][2] == b:
            runs[-1][2] += 1
        else:
            runs.append([j, b, 1])
    extents, prev = 0, None
    for b in sorted(set(m) | set(tree)):
        if prev is None or b != prev + 1:
            extents += 1
        prev = b
    return {"blocks": len(m), "runs": [tuple(r) for r in runs], "tree": len(tree), "extents": extents,
            "first": first, "maxlen": maxlen, "bs": bs}


def free_blocks(vol, n, goal):
    out = run(["debugfs", "-R", f"ffb {n} {goal}", vol])
    m = re.search(r"Free blocks found: ([0-9 ]+)", out)
    got = [int(x) for x in m[1].split()] if m else []
    if len(got) != n:
        raise ToolError(f"debugfs ffb {n} {goal}: {out.strip()[-200:]}")
    return got


def owned_blocks(vol, n, bs, name="jp-homes"):
    """n blocks owned by a file made on the volume for them (debugfs write), so nothing the mount writes after its
    replay (the probe's note) can be given one of them; the file's blocks, from debugfs."""
    host = Path(vol).with_name(f"{Path(vol).stem}.{name}")
    # not zeros: debugfs's write leaves an all-zero block a hole, so a file of zeros owns no block
    host.write_bytes(bytes([0x5a]) * (n * bs))
    wrote = run(["debugfs", "-w", "-R", f"write {host} {name}", vol])
    r = process(["debugfs", "-R", f"blocks /{name}", vol], capture_output=True, text=True)
    out = r.stdout  # the block numbers alone (debugfs's banner is on stderr)
    got = [int(x) for x in out.split()] if r.returncode == 0 and re.fullmatch(r"[\d\s]+", out) else []
    host.unlink()
    if len(got) != n:
        said = " | ".join(x.strip() for x in (wrote + r.stdout + r.stderr).splitlines() if x.strip())
        raise ToolError(f"debugfs blocks /{name}: {len(got)} blocks, not {n}: {said[-300:]}")
    return got


def read_block(vol, b, bs):
    with open(vol, "rb") as f:
        f.seek(b * bs)
        return f.read(bs)


def write_log(vol, start, homes, fills):
    """One committed transaction at journal block `start`, tagging `homes` with `fills`, needs_recovery set; then
    tools/mkjournal's --dump of it."""
    spec = Path(vol).with_suffix(".spec")
    spec.write_text(f"start 1 {start}\ntx\n" + "".join(f"write {b} {f}\n" for b, f in zip(homes, fills)) + "commit\nrecover\n")
    run(["python3", "-I", MK, vol, spec])
    return run(["python3", "-I", MK, vol, "--dump"])


def fragment(vol, k):
    out = run(["python3", "-I", FRAGMENT, vol, str(k)])
    m = re.search(r"fragment: pieces (\d+) \(runs (\d+), extents (\d+)\), moved (\d+)", out)
    if not m or int(m[1]) != k:
        raise ToolError(f"fragment.py {k}: {out.strip()[-200:]}")
    return out.strip()


def sha(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def e2fsck_clean(vol):
    r = process(["e2fsck", "-fn", vol], capture_output=True, text=True)
    text = (r.stdout + r.stderr).strip()
    return r.returncode, text.splitlines()[-1:] if text else []


def parse(text, rc):
    """What the probe and the kernel said on a boot's serial."""
    lines = text.splitlines()
    cost = []
    rate = next((re.match(r"volcost: tsc (\d+) per (\d+) us$", l) for l in lines if l.startswith("volcost: tsc ")), None)
    per_us = int(rate[1]) / int(rate[2]) if rate and int(rate[2]) > 0 else None
    for l in lines:
        m = re.match(r"volcost: (\d+) mount (= \S+(?: \S+)?) us (-?\d+) tsc (\d+) memfree-before (-?\d+) "
                     r"memfree-mounted (-?\d+)$", l)
        if m:
            cost.append({"k": int(m[1]), "ans": m[2], "clock_us": int(m[3]),
                         "us": round(int(m[4]) / per_us) if per_us else None, "before": int(m[5]), "mounted": int(m[6])})
    return {
        "rc": rc,
        "mount": next((l for l in lines if l.startswith("mount(/dev/vdb, /mnt, ext3, ")), None),
        "refused": [l for l in lines if l.startswith("ext2: refused: vdb")],
        "jline": next((l for l in lines if l.startswith("journal: vdb: ")), None),
        "recover": next((l for l in lines if l.startswith("ext2: vdb: recovering the journal")), None),
        "read": f"twice: /mnt/jp-note: {NOTE}" in lines,
        "umount": "umount2(/mnt, 0x0) = 0" in lines,
        "panic": next((l for l in lines if re.match(r".*PANIC ", l)), None),
        "cost": cost,
    }


# --- rows ---------------------------------------------------------------------------------------------------------

class Rows:
    def __init__(self, a):
        self.a = a
        self.out = Path(a.out).resolve()
        self.failed = False
        self.big4k = None
        self.pax_cost = (None, None)
        self.pax_accel = None

    def row(self, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {name} {self.a.firmware}: {detail}", flush=True)
        self.failed |= not ok

    def witness(self, name, text):
        print(f"JP {name} witness: {text}", flush=True)

    def boot(self, name, vol):
        """kmain_console on a copy of the jp disk, `vol` as vdb: what the probe and the kernel said."""
        work = self.out / name
        work.mkdir()
        disk = work / "root.img"
        sparse_copy(self.a.disk, disk)
        serial = work / "serial.txt"
        argv = [ROOT / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial, "--timeout", "600",
                "--qemu", "-m", "--qemu", "512M", "--elf", self.a.kernel, "--marker", "halt|PANIC .*",
                "--boot-disk", "--drive", vol, disk]
        r = process(argv, capture_output=True, text=True)
        (work / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        disk.unlink()
        text = serial_norm(serial.read_text(errors="replace")) if serial.exists() else ""
        d = parse(text, r.returncode)
        m = re.search(r"; accel ([a-z]+);", r.stdout + r.stderr)  # qemu-halt's HALTED line: kvm or tcg
        d["accel"] = m[1] if m else None
        return d

    def mounted_why(self, d):
        """Why a boot did not mount, write, read back and unmount the volume: [] when it did."""
        why = []
        if d["mount"] != "mount(/dev/vdb, /mnt, ext3, 0x0, NULL) = 0":
            why.append(f"the mount: {d['mount'] or 'none'}")
        if d["refused"]:
            why.append(f"refused: {d['refused'][0]}")
        if not d["read"]:
            why.append("the note was not read back")
        if not d["umount"]:
            why.append("no clean umount2")
        if not d["jline"]:
            why.append("no journal line at the unmount")
        if d["panic"]:
            why.append(d["panic"])
        if d["rc"] != 0:
            why.append(f"not halted (qemu-halt exit {d['rc']})")
        return why

    def after_why(self, vol):
        why = []
        rc, last = e2fsck_clean(vol)
        if rc != 0:
            why.append(f"e2fsck -fn exit {rc}: {last}")
        c = process(["debugfs", "-R", "cat /jp-note", vol], capture_output=True, text=True)
        if NOTE not in c.stdout:
            why.append(f"debugfs cat /jp-note: {c.stdout.strip()[:80]!r}")
        return why

    def say_boot(self, name, d):
        self.witness(name, f"{d['mount'] or 'no mount(2) line'}; {d['refused'][0] if d['refused'] else 'no refusal line'}; "
                           f"{d['jline'] or 'no journal line for vdb'}; qemu-halt exit {d['rc']}")

    def layout(self):
        r = process(["python3", "-I", Path(__file__).resolve().parent / "layout.py", ROOT / "kernel/journal/journal.lu"],
                    capture_output=True, text=True)
        text = (r.stdout + r.stderr).strip().replace("\n", " | ")
        self.row("JP-layout", r.returncode == 0, text[:600])

    def runs(self):
        w = self.out / "runs"
        w.mkdir()
        vol = w / "runs32.img"
        jblocks = mk_default(vol, "32G", "jp-runs")
        g = geometry(vol)
        self.witness("runs", f"tools/mkdisk 32G: a journal of {jblocks} blocks, {len(g['runs'])} runs, "
                             f"{g['tree']} tree blocks, {g['extents']} extents")
        d = self.boot("runs-boot", vol)
        self.say_boot("runs", d)
        why = []
        if jblocks != 65536:
            why.append(f"mkdisk made a journal of {jblocks} blocks, not mke2fs's default 65536 for 32 GiB")
        if len(g["runs"]) <= 64:
            why.append(f"the volume's journal is in {len(g['runs'])} runs, not more than 64: the row tests nothing")
        why += self.mounted_why(d)
        if not why:
            why += self.after_why(vol)
        self.row("JP-runs", not why, "; ".join(why) if why else
                 f"a mke2fs-default 32 GiB ext3 volume ({jblocks} journal blocks in {len(g['runs'])} runs) mounted by "
                 "mount(2), a file written, synced and read back, unmounted; e2fsck -fn clean, debugfs reads it")
        vol.unlink()

    def big(self):
        why = []
        said = []
        for case, size, bs, jmib in (("4k", 4 * GIB, 4096, 1024), ("1k", 1 * GIB, 1024, 256)):
            w = self.out / f"big-{case}"
            w.mkdir()
            vol = w / f"big-{case}.img"
            mk_e2(vol, size, bs, jmib, f"jp-big-{case}")
            g = geometry(vol)
            self.witness(f"big-journal {case}", f"mke2fs -b {bs} -J size={jmib}: {g['blocks']} journal blocks, "
                                                f"{len(g['runs'])} runs, {g['tree']} tree blocks, {g['extents']} extents")
            d = self.boot(f"big-{case}-boot", vol)
            self.say_boot(f"big-journal {case}", d)
            if case == "4k":
                self.big4k = (d, len(g["runs"]))
            w2 = []
            if g["blocks"] != 262144:
                w2.append(f"a journal of {g['blocks']} blocks, not 262144")
            if len(g["runs"]) <= 64:
                w2.append(f"{len(g['runs'])} runs, not more than 64: the case tests nothing")
            w2 += self.mounted_why(d)
            if not w2:
                w2 += self.after_why(vol)
            why += [f"{case}: {x}" for x in w2]
            said.append(f"{case} {g['blocks']} blocks in {len(g['runs'])} runs")
            vol.unlink()
        self.row("JP-big-journal", not why, "; ".join(why) if why else
                 f"262144-block journals ({', '.join(said)}) mounted, written, read back and unmounted; e2fsck -fn clean")

    def lookup(self):
        w = self.out / "lookup"
        w.mkdir()
        base = w / "lookup-base.img"
        mk_e2(base, 4 * GIB, 4096, 1024, "jp-lookup")
        g = geometry(base)
        runs = g["runs"]
        why = []
        b1, b2 = RUN_FIRST, RUN_FIRST + RUN_PER
        if len(runs) <= b2:
            why.append(f"the journal is in {len(runs)} runs: no run {b2} to straddle")
        cases = []
        if not why:
            cases = [(f"straddle-{b1 - 1}-{b1}", runs[b1][0] - 3), (f"straddle-{b2 - 1}-{b2}", runs[b2][0] - 3),
                     ("ring-end", g["maxlen"] - 3)]
        fills = ["a1", "a2", "a3", "a4", "a5", "a6"]
        for case, start in cases:
            vol = w / f"lookup-{case}.img"
            sparse_copy(base, vol)
            # the homes are a file's own blocks: the note the probe writes after the replay takes a free block, and
            # free homes lost the first of them to it
            homes = owned_blocks(vol, len(fills), g["bs"])
            dump = write_log(vol, start, homes, fills)
            (w / f"lookup-{case}.dump.txt").write_text(dump)
            pos = [start + k for k in range(len(fills) + 2)]
            pos = [p if p < g["maxlen"] else g["first"] + (p - g["maxlen"]) for p in pos]
            idx = sorted({next(i for i, (l, _p, n) in enumerate(runs) if l <= p < l + n) for p in pos})
            self.witness(f"runs-lookup {case}", f"the log at journal block {start}, its blocks in runs {idx} of {len(runs)}; "
                                                f"homes {homes} (/jp-homes's); "
                                                f"{'committed' if 'commit at' in dump else 'NOT committed'} per --dump")
            ref = w / f"lookup-{case}.ref.img"
            sparse_copy(vol, ref)
            process(["e2fsck", "-fy", ref], capture_output=True, text=True)
            want = [read_block(ref, b, g["bs"]) for b in homes]
            ref.unlink()
            d = self.boot(f"lookup-{case}-boot", vol)
            self.say_boot(f"runs-lookup {case}", d)
            note = process(["debugfs", "-R", "blocks /jp-note", vol], capture_output=True, text=True).stdout.strip()
            self.witness(f"runs-lookup {case}", f"the probe's note in block(s) {note or 'none'}; the recovery: {d['recover'] or 'no line'}")
            w2 = self.mounted_why(d)
            got = [read_block(vol, b, g["bs"]) for b in homes]
            for b, f, x, y in zip(homes, fills, want, got):
                if x != bytes([int(f, 16)]) * g["bs"]:
                    w2.append(f"e2fsck -fy's replay left block {b} not {f}: the case's log is wrong")
                if y != x:
                    w2.append(f"block {b} after the mount is not e2fsck -fy's")
            if "commit at" not in dump:
                w2.append("tools/mkjournal wrote no committed transaction")
            if not w2:
                rc, last = e2fsck_clean(vol)
                if rc != 0:
                    w2.append(f"e2fsck -fn exit {rc}: {last}")
            why += [f"{case}: {x}" for x in w2]
            vol.unlink()
        base.unlink()
        self.row("JP-runs-lookup", not why, "; ".join(why) if why else
                 "logs across both run-storage boundaries and at the ring's end, wrapping: replayed by the mount as "
                 "e2fsck -fy replays them, e2fsck -fn clean")

    def ceiling(self):
        w = self.out / "ceiling"
        w.mkdir()
        base = w / "ceiling-base.img"
        mk_e2(base, 2 * GIB, 4096, 512, "jp-ceiling")
        why = []
        for case, k in (("at", CEILING), ("over", CEILING + 1)):
            vol = w / f"ceiling-{case}.img"
            sparse_copy(base, vol)
            said = fragment(vol, k)
            g = geometry(vol)
            got = len(g["runs"]) + g["extents"]
            self.witness(f"runs-ceiling {case}", f"{said}; the reader: {len(g['runs'])} runs + {g['extents']} extents = {got}")
            w2 = []
            if got != k:
                w2.append(f"the reader counts {got} pieces, not {k}")
            rc, last = e2fsck_clean(vol)
            if rc != 0:
                w2.append(f"e2fsck -fn of the fragmented volume exit {rc}: {last}: the case is wrong")
            before = sha(vol)
            d = self.boot(f"ceiling-{case}-boot", vol)
            self.say_boot(f"runs-ceiling {case}", d)
            if case == "at":
                w2 += self.mounted_why(d)
                if not w2:
                    w2 += self.after_why(vol)
            else:
                named = [l for l in d["refused"] if re.match(
                    rf"ext2: refused: vdb: a journal in {k} pieces, more than kernel/journal keeps \({CEILING}\)", l)]
                if not named:
                    w2.append(f"not refused by its count: {d['refused'][0] if d['refused'] else 'no refusal'}")
                if d["mount"] == "mount(/dev/vdb, /mnt, ext3, 0x0, NULL) = 0":
                    w2.append("mounted")
                if d["panic"] or d["rc"] != 0:
                    w2.append(d["panic"] or f"not halted (qemu-halt exit {d['rc']})")
                if sha(vol) != before:
                    w2.append("the volume changed")
            why += [f"{case} ({k}): {x}" for x in w2]
            vol.unlink()
        base.unlink()
        self.row("JP-runs-ceiling", not why, "; ".join(why) if why else
                 f"a journal in exactly {CEILING} pieces mounted, written, read back, unmounted, e2fsck -fn clean; "
                 f"{CEILING + 1} refused by name with its count, the volume unchanged")

    def cost_of(self, d, why):
        c = d["cost"]
        if len(c) != COST_MOUNTS or any(x["ans"] != "= 0" for x in c):
            why.append(f"volcost: {len(c)} mounts, answers {[x['ans'] for x in c]}")
            return None, None
        if any(x["us"] is None for x in c):
            why.append("volcost: no TSC rate line")
            return None, None
        return [(x["before"] - x["mounted"]) // 4 for x in c], [x["us"] for x in c]

    def cost(self):
        w = self.out / "cost"
        w.mkdir()
        why = []
        pax = None
        if not self.a.paxext2:
            why.append("no paxext2 given")
        else:
            vol = w / "pax.img"
            mk_pax(vol, self.a.paxext2, "jp-pax")
            g = geometry(vol)
            self.witness("runs-cost", f"paxext2 --journal 4096: {g['blocks']} journal blocks in {len(g['runs'])} runs, "
                                      f"{g['extents']} extents")
            pax = self.boot("cost-pax-boot", vol)
            self.say_boot("runs-cost", pax)
            if len(g["runs"]) != 1:
                why.append(f"PAX's journal is in {len(g['runs'])} runs, not one")
            why += self.mounted_why(pax)
            vol.unlink()
        frames, us = self.cost_of(pax, why) if pax else (None, None)
        detail = f"frames held while mounted {frames}, mount(2) µs {us}"
        if us:
            warm = us[1:]
            q = statistics.quantiles(warm, n=10)
            detail += f", warm median {int(statistics.median(warm))} µs, warm spread (p90 - p10) {int(q[-1] - q[0])} µs"
            detail += f", cold first {us[0]} µs"
        self.witness("runs-cost", detail)
        if not why and COST_BASELINE is not None:
            bf, base = COST_BASELINE[self.a.firmware]
            if max(frames) != bf:
                why.append(f"frames held while mounted {frames}, trunk's {bf}")
            if base is not None and os.environ.get("PAX_JP_COST_BAND") == "1":
                bmed, bspread = base
                limit = bmed + max(2 * bspread, 300)
                if statistics.median(us[1:]) > limit:
                    why.append(f"warm median mount {int(statistics.median(us[1:]))} µs, over trunk's {bmed} + "
                               f"max(2 × {bspread}, 300) = {limit}")
        self.pax_cost = (frames, us)
        self.pax_accel = pax.get("accel") if pax else None
        self.row("JP-runs-cost", not why, "; ".join(why) if why else
                 (f"PAX's one-run journal: {detail}; " +
                  ("no baseline recorded: recorded here, nothing compared" if COST_BASELINE is None else
                   f"trunk's frames {COST_BASELINE[self.a.firmware][0]} held" +
                   ("" if COST_BASELINE[self.a.firmware][1] is None else
                    f", median within trunk's band {COST_BASELINE[self.a.firmware][1]}"
                    if os.environ.get("PAX_JP_COST_BAND") == "1" else ", time not judged (PAX_JP_COST_BAND unset)"))))

    def cost_1g(self):
        why = []
        (big, nruns), pax = self.big4k or (None, None), self.pax_cost
        if big is None:
            why.append("JP-big-journal's 4 KiB case did not boot")
        frames, us = self.cost_of(big, why) if big else (None, None)
        extra, note = None, ""
        if us and pax[1]:
            extra = int(statistics.median(us[1:]) - statistics.median(pax[1][1:]))  # warm against warm
            lo, hi = COST_1G_EXTRA_US
            acc = (big.get("accel"), self.pax_accel)
            if acc != ("kvm", "kvm"):
                # the band is a KVM guest's: under TCG every instruction is emulated, and a time says nothing of it
                note = f"; not judged: the boots ran under {acc[0]} and {acc[1]}, and the band is KVM's"
            elif not lo <= extra <= hi:
                why.append(f"the 1 GiB journal's mount takes {extra} µs more than PAX's, outside the predicted {lo} to {hi}")
        elif not why:
            why.append("no PAX baseline in this run (JP-runs-cost)")
        self.witness("runs-cost-1g", f"frames held while mounted {frames}, mount(2) µs {us}, extra over PAX's median {extra} µs "
                                     f"(predicted {COST_1G_EXTRA_US[0]} to {COST_1G_EXTRA_US[1]})")
        self.row("JP-runs-cost-1g", not why, "; ".join(why) if why else
                 f"a 1 GiB journal ({nruns} runs) mounts {extra} µs slower than PAX's 4096-block one "
                 f"(predicted {COST_1G_EXTRA_US[0]} to {COST_1G_EXTRA_US[1]} µs){note}")


# --- selftest -----------------------------------------------------------------------------------------------------

def selftest(a):
    out = Path(a.out).resolve()
    bad = False

    def say(step, ok, text):
        nonlocal bad
        print(f"SELFTEST {step} {'ok' if ok else 'RED'} {text}", flush=True)
        bad |= not ok

    def attempt(step, fn):
        try:
            say(step, True, fn())
        except (ToolError, OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, StopIteration) as e:
            say(step, False, str(e).strip().replace("\n", " | ")[:600])

    q = ROOT / "tools/qemu-halt"
    say("qemu-halt", q.is_file() and os.access(q, os.X_OK), str(q))
    d = out / "mkdisk.img"

    def mkdisk_step():
        j = mk_default(d, "64M", "jp-st")
        g = geometry(d)
        return f"tools/mkdisk --journal 64M: a journal of {j} blocks; geometry {g['blocks']} blocks in {len(g['runs'])} runs"
    attempt("mkdisk", mkdisk_step)
    e = out / "e2.img"

    def e2_and_log():
        mk_e2(e, 64 * MIB, 1024, 16, "jp-st-e2")
        g = geometry(e)
        runs = g["runs"]
        if len(runs) <= 64:
            raise ValueError(f"a 16 MiB journal at 1 KiB in {len(runs)} runs, expected more than 64")
        start = runs[-2][0] + runs[-2][2] - 3
        homes = owned_blocks(e, 3, g["bs"])
        dump = write_log(e, start, homes, ["b1", "b2", "b3"])
        if "commit at" not in dump or "needs_recovery: yes" not in dump:
            raise ValueError(f"--dump: {dump.strip()[-300:]}")
        ref = out / "e2.ref.img"
        sparse_copy(e, ref)
        process(["e2fsck", "-fy", ref], capture_output=True, text=True)
        got = [read_block(ref, b, g["bs"])[:1].hex() for b in homes]
        if got != ["b1", "b2", "b3"]:
            raise ValueError(f"e2fsck -fy's replay left {got} at {homes}")
        rc, last = e2fsck_clean(ref)
        c = process(["debugfs", "-R", "cat /jp-note", ref], capture_output=True, text=True)
        p0 = len(runs) + g["extents"]
        said = fragment(ref, p0 + 200)
        g2 = geometry(ref)
        frc, flast = e2fsck_clean(ref)
        if len(g2["runs"]) + g2["extents"] != p0 + 200 or frc != 0:
            raise ValueError(f"fragment.py to {p0 + 200}: {said}; the reader {len(g2['runs']) + g2['extents']}; "
                             f"e2fsck -fn exit {frc}: {flast}")
        return (f"mke2fs -b 1024 -J size=16: {g['blocks']} blocks in {len(runs)} runs, {g['tree']} tree blocks, "
                f"{g['extents']} extents; a log at {start} across runs {len(runs) - 2} and {len(runs) - 1}, homes {homes}; "
                f"e2fsck -fy's replay filled them; e2fsck -fn after exit {rc}; debugfs cat exit {c.returncode}; "
                f"{said}, e2fsck -fn exit {frc}")
    attempt("mke2fs-log-replay", e2_and_log)
    if a.paxext2:
        p = out / "pax.img"

        def pax_step():
            mk_pax(p, a.paxext2, "jp-st-pax")
            return f"paxext2 --journal 4096 256M: {len(geometry(p)['runs'])} runs"
        attempt("paxext2", pax_step)
    else:
        say("paxext2", True, "not given: built by the take (tools/mkdisktools), not here")
    for f in out.glob("*.img"):
        f.unlink()
    print(f"SELFTEST-END {'ok' if not bad else 'RED'}", flush=True)
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kernel")
    p.add_argument("--disk")
    p.add_argument("--paxext2")
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--selftest", action="store_true")
    p.add_argument("out")
    a = p.parse_args()
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    if a.selftest:
        return selftest(a)
    if not a.kernel or not a.disk:
        p.error("--kernel and --disk are needed without --selftest")
    rows = Rows(a)
    for step in (rows.layout, rows.runs, rows.big, rows.lookup, rows.cost, rows.cost_1g, rows.ceiling):
        try:
            step()
        except (ToolError, OSError, subprocess.SubprocessError) as e:
            print(f"FAIL JP {a.firmware}: a tool, in {step.__name__}: {str(e).strip()[:1500]}", flush=True)
            return 2
    return 1 if rows.failed else 0


if __name__ == "__main__":
    sys.exit(main())
