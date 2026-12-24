#!/usr/bin/env python3
"""Large plain-ext2 directories: the exact listing, every name's lookup, and kernel/ext2's directory hints' receipts
(/proc/pax-io's `ext2-dir` line), on 1 vCPU (tools/qemu-run's PAX_SMP; --cpus for more).

  dirhint.py --kernel ELF --out DIR [--boots big,cold,change,late] [--sizes small|all] [--cpus 1]
             [--build product|cap|refuse]
  dirhint.py --selftest

Fixtures, made by the pinned mke2fs (4 KiB blocks, 256-byte inodes, no dir_index, a fixed UUID) from a host tree
(`mke2fs -d`), each fact read back from the image (debugfs `ls -p`, `dump`, `bmap`, `stat`); a fixture that is not
as designed stops the run as infrastructure:

  small  64 MiB: /d8193 (e000000..e008192, 33 blocks), /dcoll (3,000 names of 9 bytes holding PAIRS pairs whose
         28-bit hint hashes collide: kernel/ext2's `dh_hash`, mirrored in `dh_hash` here and its constants checked
         against the source by the selftest)
  large  1 GiB, sparse (--sizes all): /d250000 (e000000..e249999, 977 blocks)
  rw     32 MiB: /a (n000000..n000599, 3 blocks), /b (m000000..m000599 but m000200)
  fill   16 MiB: /fill, 8 MiB (the late boot's eviction)

Boots (each its own guest; tests/mpx6-ext2.d/dirhint.c is the probe, run from /etc/pax-run):

  big     small at /mnt (read-only; large at /mnt2 with --sizes all): a full pass of each directory (getdents64 to
          the end, fstatat of each batch's names), then a warm hit (the last name of the last block) and a miss.
  cold    small at /mnt, read-only, nothing listed: the first name of /d8193's block 0, then a miss.
  change  rw at /mnt, read-write: a warm hit in /a, its unlink, its lookup, its re-creation, a rename from /a to /b
          (both listed first), both listed again; after the halt, e2fsck -fn and the image's listings.
  late    small at /mnt read-only, fill at /mnt2: /d8193 listed (its hints built), QEMU's blkdebug switched (a write of
          the disk's last 4 KiB block, no part of the volume) to fail every read of the block holding LATE_NAME, the
          cache emptied by reading /mnt2/fill, then LATE_NAME and an absent name looked up.

Rows (DH-<boot>-<check>; each prints `PASS|FAIL <row> got=... [want=...]`, a value recorded and not judged `NOTE`):

  big:    <dir>-names (the exact set, each name's inode and type: the probe's digest equals the image's manifest; no
          duplicate, no mismatch between getdents and fstatat, no stat error; a pass stopped at its cap is a NOTE),
          <dir>-visits (lookup visits plus seeded blocks at most N + 2B, and PAIRS more for dcoll; hits N, find-blocks
          0, not stopped: the structural row), dcoll-false (exactly PAIRS collisions met), warm (hits 1, candidates at
          most 2, find-blocks 0), miss (ENOENT, find-blocks B), peak (peak-pages at most PEAK, 12 MiB),
          <dir>-moves (no entry moved by a doubling over the pass: the table sized once at block 0), dcoll-pages
          (dcoll's own pages after its pass exactly DCOLL_PAGES: 8 table pages, which hold its 3,000 names at 3/4
          load, and the index), d250000-peak with --sizes all (that directory's own peak at most OWN_PEAK, 1,025 pages)
  cold:   early (find-blocks 1, seeded at most 1, a right answer), miss (ENOENT, find-blocks B, seeded at most 16)
  change: unlink (discards moved; ENOENT after), recreate (the created inode), rename (discards moved by at least 2;
          ENOENT at the old name, the old inode at the new), image (e2fsck -fn clean; /a's and /b's listings in the
          probe's last pass equal the image's)
  late:   hit (EIO), miss (EIO)
  every boot: end (DH DONE, the halt, no PANIC)

--build cap (a test build: the hints capped at 2 pages, dirhint-build.py) and --build refuse (every hint page
refused) keep every correctness row; their visit rows are NOTEs and they add `refused` (cap: refused > 0, peak at
most 2; refuse: refused > 0, pages 0). Last line `dirhint: <n> rows, <k> failed, <m> noted`. Exit 0 when every row
passed, 1 otherwise, 2 on a usage or tool error.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "tests/mpx6-ext2.d"
MR = runpy.run_path(str(D / "metaread.py"), run_name="metaread")
process, run, debugfs, norm, blkdebug_config = MR["process"], MR["run"], MR["debugfs"], MR["norm"], \
    MR["blkdebug_config"]
BLK = 4096
ENOENT, EIO = 2, 5
PAIRS = 60
FULL_CAP = 600  # a directory's pass, guest seconds
PEAK = 3072  # pages the hints may hold at their peak (12 MiB): a table's doubling holds the old one until it moves
OWN_PEAK = 1025  # the 250,000 directory's own table at its peak: 1,024 pages and the index, sized once
DCOLL_PAGES = 9  # dcoll's own pages: 8 table pages (3,072 entries at 3/4 load for its 3,000 names) and the index
SILENCE = 300.0
UUID = {"small": "02640264-0264-4264-8264-000000000001", "large": "02640264-0264-4264-8264-000000000002",
        "rw": "02640264-0264-4264-8264-000000000003", "fill": "02640264-0264-4264-8264-000000000004"}
BOOTS = ("big", "cold", "change", "late", "race", "evict", "reuse")
DEFAULT_BOOTS = ("big", "cold", "change", "late")  # E17's; race and evict are asked by name
RACE_ROUNDS = 1500
BUILDS = ("product", "cap", "refuse")
DT = {0o100000: 8, 0o040000: 4, 0o120000: 10, 0o020000: 2, 0o060000: 6, 0o010000: 1, 0o140000: 12}


def dh_hash(name):
    """kernel/ext2's `dh_hash` (FNV-1a in 32 bits, mixed, 28 bits kept)."""
    h = 2166136261
    for c in name:
        h = ((h ^ c) * 16777619) & 0xffffffff
    h = ((h ^ (h >> 16)) * 0x45d9f3b) & 0xffffffff
    return (h ^ (h >> 16)) & 0xfffffff


def coll_names():
    """3,000 names of 9 bytes: PAIRS pairs whose hashes collide, the rest distinct (deterministic)."""
    seen, pairs, i = {}, [], 0
    while len(pairs) < PAIRS:
        n = b"k%08x" % i
        h = dh_hash(n)
        if h in seen and len(seen[h]) == 1:
            pairs.append((seen[h][0], n))
            seen[h].append(n)
        else:
            seen.setdefault(h, []).append(n)
        i += 1
    names = [x for p in pairs for x in p]
    used = {dh_hash(x) for x in names}
    j = 0
    while len(names) < 3000:
        n = b"q%08x" % j
        if dh_hash(n) not in used:
            used.add(dh_hash(n))
            names.append(n)
        j += 1
    return [n.decode() for n in names]


def dir_names(which):
    if which == "d8193":
        return ["e%06d" % i for i in range(8193)]
    if which == "d250000":
        return ["e%06d" % i for i in range(250000)]
    if which == "dcoll":
        return coll_names()
    if which == "a":
        return ["n%06d" % i for i in range(600)]
    if which == "b":
        return ["m%06d" % i for i in range(600) if i != 200]
    if which == "r":
        return ["s%06d" % i for i in range(2000)]
    if which == "q":
        return ["p%06d" % i for i in range(600)]
    if which in ("e1", "e2", "e3"):
        return [which + "x%05d" % i for i in range(600)]
    raise KeyError(which)


# --- parsers (each held by the selftest) ----------------------------------------------------------------------------

def ls_p_modes(text):
    """debugfs `ls -p`: [(name, inode, d_type)] without . and .., or None when the directory is not there."""
    if re.search(r"File not found|not a directory", text):
        return None
    out = []
    for m in re.finditer(r"^/(\d+)/(\d+)/\d+/\d+/(.*)/\d*/\s*$", text, re.M):
        if m[3] in (".", ".."):
            continue
        out.append((m[3], int(m[1]), DT.get(int(m[2], 8) & 0o170000, 0)))
    return out


def digest(entries):
    """The probe's digest: FNV-1a 64 over the sorted `name inode type` lines."""
    h = 1469598103934665603
    for name, ino, t in sorted(entries):
        for c in f"{name} {ino} {t}\n".encode():
            h = ((h ^ c) * 1099511628211) & 0xffffffffffffffff
    return "%016x" % h


def records(raw, bsz=BLK):
    """A directory file's bytes: [(logical block, offset, inode, name)] for its live records."""
    out = []
    for fb in range(len(raw) // bsz):
        o = 0
        while o + 8 <= bsz:
            ino, rl, nl = struct.unpack_from("<IHB", raw, fb * bsz + o)
            if rl < 8 or o + rl > bsz:
                break
            if ino:
                out.append((fb, o, ino, raw[fb * bsz + o + 8:fb * bsz + o + 8 + nl].decode()))
            o += rl
    return out


def probe_lines(text):
    """({check: {key: value}}, {stage: {counter: n}}): the probe's `DH` lines, the last of each check kept."""
    checks, io = {}, {}
    for m in re.finditer(r"^DH ((?:full|evict) /\S+|[a-z][\w-]*) ((?:[\w-]+=\S+ ?)+)\s*$", text, re.M):
        name, kv = m[1], dict(x.split("=", 1) for x in m[2].split())
        if name != "io":
            checks[name] = kv
    for m in re.finditer(r"^DH ((?:full|evict) /\S+|[a-z][\w-]*) delta ((?:[\w-]+=\S+ ?)+)\s*$", text, re.M):
        checks[m[1] + " delta"] = {k: int(v) for k, v in (x.split("=", 1) for x in m[2].split())}
    for m in re.finditer(r"^DH io (\S+) ((?:[\w-]+=\S+ ?)+)\s*$", text, re.M):
        io[m[1]] = {k: int(v) for k, v in (x.split("=", 1) for x in m[2].split())}
    return checks, io


def visits(dl):
    return dl["find-blocks"] + dl["candidates"] + dl["seeded"]


# --- the run --------------------------------------------------------------------------------------------------------

class Runner:
    def __init__(self, a):
        self.a = a
        self.out = a.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.rows = self.failed = self.noted = 0
        self.probe = self.out / "dirhint"
        run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror", D / "dirhint.c", "-o", self.probe])
        self.img, self.facts = {}, {}
        for kind in ("small", "rw", "fill") + (("large",) if a.sizes == "all" else ()):
            self.img[kind] = self.fixture(kind)

    def row(self, name, ok, got, want=""):
        if ok is None:
            print(f"NOTE {name} got={got}", flush=True)
            self.noted += 1
            return
        self.rows += 1
        print(f"{'PASS' if ok else 'FAIL'} {name} got={got}" + ("" if ok else f" want={want}"), flush=True)
        self.failed += 0 if ok else 1

    # fixtures ------------------------------------------------------------------------------------------------------
    def fixture(self, kind):
        w = self.out / f"fixture-{kind}"
        tree = w / "tree"
        tree.mkdir(parents=True)
        dirs = {"small": ("d8193", "dcoll", "e1", "e2", "e3"), "large": ("d250000",), "rw": ("a", "b", "r", "q"),
                "fill": ()}[kind]
        for dn in dirs:
            (tree / dn).mkdir()
            for n in dir_names(dn):
                os.close(os.open(tree / dn / n, os.O_CREAT | os.O_WRONLY, 0o644))
        if kind == "fill":
            (tree / "fill").write_bytes(bytes(range(256)) * (8 * 1024 * 1024 // 256))
        size = {"small": 64, "large": 1024, "rw": 32, "fill": 16}[kind] * 1024 * 1024
        inodes = {"small": 16000, "large": 251000, "rw": 8192, "fill": 64}[kind]
        img = w / "disk.img"
        with img.open("wb") as f:
            f.truncate(size)
        env = dict(os.environ, SOURCE_DATE_EPOCH="1700000000", E2FSPROGS_FAKE_TIME="1700000000")
        run(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-I", "256", "-N", str(inodes), "-O", "^dir_index",
             "-U", UUID[kind], "-E", "nodiscard,root_owner=0:0", "-d", tree, img], env=env)
        shutil.rmtree(tree)
        facts = {}
        for dn in dirs:
            ents = ls_p_modes(debugfs(img, f"ls -p /{dn}"))
            want = sorted(dir_names(dn))
            if ents is None or sorted(e[0] for e in ents) != want:
                raise RuntimeError(f"fixture {kind}: /{dn} does not list its {len(want)} names")
            dump = w / f"{dn}.dir"
            debugfs(img, f"dump /{dn} {dump}")
            raw = dump.read_bytes()
            stat = debugfs(img, f"stat /{dn}")
            flags = int(re.search(r"Flags: (0x[0-9a-f]+)", stat)[1], 16)
            if flags & 0x1000 or len(raw) % BLK:
                raise RuntimeError(f"fixture {kind}: /{dn} flags {flags:#x}, {len(raw)} bytes")
            recs = records(raw)
            facts[dn] = {"blocks": len(raw) // BLK, "digest": digest(ents), "n": len(ents),
                         "first": next(r[3] for r in recs if r[3] not in (".", "..")),
                         "last": recs[-1][3], "recs": recs}
            print(f"dirhint: fixture {kind} /{dn}: {len(ents)} names, {len(raw) // BLK} blocks, flags {flags:#x}",
                  flush=True)
        self.facts[kind] = facts
        return img

    def sector_of(self, kind, dn, name):
        rec = next(r for r in self.facts[kind][dn]["recs"] if r[3] == name)
        out = debugfs(self.img[kind], f"bmap /{dn} {rec[0]}")
        return int(re.search(r"^(\d+)\s*$", out, re.M)[1]) * (BLK // 512)

    # boots ---------------------------------------------------------------------------------------------------------
    def plan(self, boot):
        f = self.facts["small"]
        if boot == "big":
            dirs = ["/mnt/d8193", "/mnt/dcoll"] + (["/mnt2/d250000"] if self.a.sizes == "all" else [])
            p = ["full"] + [x for d in dirs for x in (d, str(FULL_CAP))]
            p += ["then", "stat", "/mnt/d8193", f["d8193"]["last"], "warm", "then", "stat", "/mnt/d8193", "x999999",
                  "miss"]
            if self.a.sizes == "all":
                p += ["then", "stat", "/mnt2/d250000", self.facts["large"]["d250000"]["last"], "warm-l", "then",
                      "stat", "/mnt2/d250000", "x999999", "miss-l"]
            return p
        if boot == "cold":
            return ["stat", "/mnt/d8193", f["d8193"]["first"], "cold-early", "then", "stat", "/mnt/d8193", "x999999",
                    "cold-miss"]
        if boot == "change":
            return ["change", "/mnt/a", "/mnt/b"]
        if boot == "race":
            return ["race", "/mnt/r", "/mnt/q", str(RACE_ROUNDS)]
        if boot == "reuse":
            return ["reuse", "/mnt", "600"]
        if boot == "evict":
            return ["evict", "/mnt/d8193", "/mnt2/fill", "/mnt/dcoll", "/mnt/e1", "/mnt/e2", "/mnt/e3"]
        return ["late", "/mnt/d8193", self.late_name(), "/mnt2/fill"]

    def late_name(self):
        recs = [r for r in self.facts["small"]["d8193"]["recs"] if r[3] not in (".", "..")]
        return next(r[3] for r in recs if r[0] == 20)  # a record of logical block 20

    def boot(self, boot, work):
        work.mkdir(parents=True)
        drives, tab = [], []
        if boot in ("change", "race", "reuse"):
            disk = work / "vda.img"
            shutil.copyfile(self.img["rw"], disk)
            drives, tab = [str(disk)], ["/dev/vda /mnt ext2 defaults 0 0"]
        elif boot in ("late", "evict"):
            disk = work / "vda.img"
            shutil.copyfile(self.img["small"], disk)
            drives = [str(disk), f"{self.img['fill']},ro"]
            tab = ["/dev/vda /mnt ext2 ro 0 0", "/dev/vdb /mnt2 ext2 ro 0 0"]
        else:
            drives, tab = [f"{self.img['small']},ro"], ["/dev/vda /mnt ext2 ro 0 0"]
            if boot == "big" and self.a.sizes == "all":
                drives.append(f"{self.img['large']},ro")
                tab.append("/dev/vdb /mnt2 ext2 ro 0 0")
        (work / "fstab").write_text("\n".join(tab) + "\n")
        (work / "pax-run").write_text("/bin/dirhint " + " ".join(self.plan(boot)) + "\n")
        archive = work / "initramfs.cpio"
        run([ROOT / "tools/mkinitramfs", archive, "/mnt/:755", "/mnt2/:755", "/tmp/:1777",
             f"/bin/dirhint={self.probe}:755", f"/etc/fstab={work / 'fstab'}:644",
             f"/etc/pax-run={work / 'pax-run'}:644"])
        iso = work / "boot.iso"
        run([ROOT / "tools/mkimage", "--conf", ROOT / "boot/limine-initramfs.conf", "--add", archive,
             "initramfs.cpio", self.a.kernel, iso])
        serial = work / "serial.txt"
        # wall seconds: a slow pass's 600 s are the guest's clock, and the wall can run well past it
        cap = FULL_CAP * (8 if boot == "big" else 2) + 300
        cmd = [str(ROOT / "tools/qemu-run"), "--accel", "auto", "--firmware", "bios", "--serial", str(serial),
               "--timeout", str(cap + 60)]
        for dv in drives:
            cmd += ["--drive", dv]
        cmd += [str(iso), "--", "-m", "1G"]
        if boot == "late":
            cfg = work / "blkdebug.cfg"
            cfg.write_text(blkdebug_config([self.sector_of("small", "d8193", self.late_name()) + k for k in range(8)],
                                           True, True))
            cmd += ["-set", f"drive.d0.file=blkdebug:{cfg}:{disk}"]
        env = dict(os.environ, PAX_SMP=str(self.a.cpus))
        text = ""
        with (work / "runner.txt").open("w") as output:
            p = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT, env=env)
            start = quiet = time.monotonic()
            seen = 0
            try:
                while p.poll() is None and time.monotonic() - start < cap:
                    raw = serial.read_bytes() if serial.exists() else b""
                    if len(raw) != seen:
                        seen, quiet = len(raw), time.monotonic()
                    text = norm(raw.decode(errors="replace"))
                    if re.search(r"^DH DONE\s*$", text, re.M) and re.search(r"^(halt|PANIC.*)\s*$", text, re.M):
                        break
                    if re.search(r"^PANIC", text, re.M) or time.monotonic() - quiet > SILENCE:
                        break
                    time.sleep(0.5)
                text = norm(serial.read_bytes().decode(errors="replace")) if serial.exists() else ""
            finally:
                if p.poll() is None:
                    p.terminate()
                try:
                    p.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=30)
        for big in ("boot.iso", "initramfs.cpio"):
            (work / big).unlink(missing_ok=True)
        return text, (work / "vda.img") if boot in ("change", "race", "reuse") else None

    # judging -------------------------------------------------------------------------------------------------------
    def judge(self, boot, text, img):
        name = lambda c: f"DH-{boot}-{c}"
        checks, io = probe_lines(text)
        notes = self.a.build != "product"
        if boot == "big":
            dirs = [("small", "d8193", "/mnt/d8193"), ("small", "dcoll", "/mnt/dcoll")]
            if self.a.sizes == "all":
                dirs.append(("large", "d250000", "/mnt2/d250000"))
            for kind, dn, path in dirs:
                fx = self.facts[kind][dn]
                r, dl = checks.get(f"full {path}", {}), checks.get(f"full {path} delta")
                stopped = r.get("stopped") == "1"
                ok = r.get("names") == str(fx["n"]) and r.get("digest") == fx["digest"] and \
                    all(r.get(k) == "0" for k in ("dups", "mismatch", "staterr", "getdents", "stopped"))
                # a pass stopped at its cap lists a part: its names are not judged (its visit row fails)
                self.row(name(f"{dn}-names"), None if stopped else ok,
                         " ".join(f"{k}={v}" for k, v in r.items()) or "none",
                         f"names={fx['n']} digest={fx['digest']} and no dup, mismatch, error or stop")
                n, b = fx["n"], fx["blocks"]
                if dl is None:
                    self.row(name(f"{dn}-visits"), None if notes else False, "no counters", "the delta line")
                    continue
                got = f"visits={visits(dl)} hits={dl['hits']} find-blocks={dl['find-blocks']} " \
                      f"candidates={dl['candidates']} seeded={dl['seeded']} false={dl['false']} N={n} B={b}" + \
                      (f" stopped at {r.get('names')} names after {r.get('ms')} ms" if stopped else "")
                # dcoll's pairs each cost one more candidate: the later name's lookup meets the earlier's entry
                most = n + 2 * b + (PAIRS if dn == "dcoll" else 0)
                ok = visits(dl) <= most and dl["hits"] == n and dl["find-blocks"] == 0 and not stopped
                self.row(name(f"{dn}-visits"), None if notes else ok, got, f"visits <= {most}, hits {n}, "
                         "find-blocks 0")
                if dn == "dcoll":
                    self.row(name("dcoll-false"), None if notes else dl["false"] == PAIRS, f"false={dl['false']}",
                             f"false {PAIRS} (each pair's later name meets the earlier's entry once)")
                    # its own pages: those held after its pass less those held after d8193's, the pass before it
                    before = (checks.get("full /mnt/d8193 delta") or {}).get("pages")
                    own = dl["pages"] - before if before is not None else None
                    self.row(name("dcoll-pages"), None if notes else own == DCOLL_PAGES,
                             f"own={own} pages={dl['pages']} pages-before={before}",
                             f"own {DCOLL_PAGES} (8 table pages for its 3,000 names at 3/4 load, and the index)")
                # one sizing a pass: the table taken once, at block 0, so no doubling moves an entry
                self.row(name(f"{dn}-moves"), None if notes else dl.get("moved") == 0, f"moved={dl.get('moved')}",
                         "moved 0 (the table sized once, when block 0 is seeded)")
                if dn == "d250000":
                    # its own peak: the peak after its pass less the pages held after the pass before it (dcoll's)
                    before = (checks.get("full /mnt/dcoll delta") or {}).get("pages")
                    own = dl["peak-pages"] - before if before is not None else None
                    self.row(name("d250000-peak"), None if notes else own is not None and own <= OWN_PEAK,
                             f"own={own} peak-pages={dl['peak-pages']} pages-before={before}",
                             f"own peak <= {OWN_PEAK} (1,024 table pages and the index, no doubling's overlap)")
            for chk, kind, dn in (("warm", "small", "d8193"), ("warm-l", "large", "d250000"),
                                  ("miss", "small", "d8193"), ("miss-l", "large", "d250000")):
                if kind == "large" and self.a.sizes != "all":
                    continue
                r, dl = checks.get(chk, {}), checks.get(f"{chk} delta")
                b = self.facts[kind][dn]["blocks"]
                if dl is None:
                    self.row(name(chk), False, " ".join(f"{k}={v}" for k, v in r.items()) or "none", "an answer")
                    continue
                if chk.startswith("warm"):
                    ok = r.get("rc") == "0" and dl["hits"] == 1 and dl["candidates"] <= 2 and dl["find-blocks"] == 0
                    want = "rc 0, hits 1, candidates <= 2, find-blocks 0"
                else:
                    ok = r.get("rc") == "-1" and r.get("errno") == str(ENOENT) and dl["find-blocks"] == b
                    want = f"ENOENT, find-blocks {b}"
                hint_only = chk.startswith("warm")
                self.row(name(chk), None if (notes and hint_only) else ok,
                         f"rc={r.get('rc')} errno={r.get('errno')} hits={dl['hits']} candidates={dl['candidates']} "
                         f"find-blocks={dl['find-blocks']}", want)
            end = io.get("end")
            if end is not None:
                if self.a.build == "product":
                    self.row(name("peak"), end["peak-pages"] <= PEAK, f"peak-pages={end['peak-pages']}",
                             f"<= {PEAK} (12 MiB)")
                elif self.a.build == "cap":
                    self.row(name("refused"), end["refused"] > 0 and end["peak-pages"] <= 2,
                             f"refused={end['refused']} peak-pages={end['peak-pages']}", "refused > 0, peak <= 2")
                else:
                    self.row(name("refused"), end["refused"] > 0 and end["pages"] == 0 and end["peak-pages"] == 0,
                             f"refused={end['refused']} pages={end['pages']} peak={end['peak-pages']}",
                             "refused > 0, no page held")
            else:
                self.row(name("peak" if self.a.build == "product" else "refused"), False, "no end counters", "them")
        elif boot == "cold":
            b = self.facts["small"]["d8193"]["blocks"]
            first = next(r for r in self.facts["small"]["d8193"]["recs"] if r[3] == self.facts["small"]["d8193"]["first"])
            for chk in ("cold-early", "cold-miss"):
                r, dl = checks.get(chk, {}), checks.get(f"{chk} delta")
                if dl is None:
                    self.row(name(chk), False, "none", "an answer")
                    continue
                if chk == "cold-early":
                    ok = r.get("ino") == str(first[2]) and dl["find-blocks"] == 1 and dl["seeded"] <= 1
                    want = f"ino {first[2]}, find-blocks 1, seeded <= 1"
                else:
                    ok = r.get("errno") == str(ENOENT) and dl["find-blocks"] == b and dl["seeded"] <= 16
                    want = f"ENOENT, find-blocks {b}, seeded <= 16"
                self.row(name(chk), ok, f"ino={r.get('ino')} errno={r.get('errno')} find-blocks={dl['find-blocks']} "
                         f"seeded={dl['seeded']}", want)
        elif boot == "change":
            u, ud = checks.get("change-unlink", {}), checks.get("change-unlink delta")
            gone = checks.get("change-gone", {})
            ok = u.get("rc") == "0" and ud is not None and ud["discards"] >= 1 and gone.get("errno") == str(ENOENT)
            self.row(name("unlink"), ok, f"rc={u.get('rc')} discards={ud and ud['discards']} after={gone.get('errno')}",
                     "rc 0, discards >= 1, then ENOENT")
            c, again = checks.get("change-create", {}), checks.get("change-again", {})
            self.row(name("recreate"), c.get("ino") not in (None, "0") and again.get("ino") == c.get("ino"),
                     f"created={c.get('ino')} looked-up={again.get('ino')}", "the created inode")
            rn, rd = checks.get("change-rename", {}), checks.get("change-rename delta")
            fr, to = checks.get("change-from", {}), checks.get("change-to", {})
            ok = rn.get("rc") == "0" and rd is not None and rd["discards"] >= 2 and fr.get("errno") == str(ENOENT) \
                and to.get("ino") == rn.get("ino") and rn.get("ino") not in (None, "0")
            self.row(name("rename"), ok, f"rc={rn.get('rc')} discards={rd and rd['discards']} from={fr.get('errno')} "
                     f"to={to.get('ino')} was={rn.get('ino')}", "rc 0, discards >= 2, ENOENT, the old inode")
            self.image_row(name("image"), img, checks)
        elif boot == "race":
            r = checks.get("race", {})
            got = " ".join(f"{k}={v}" for k, v in r.items()) or "none"
            # the writer's exit counts its failed calls: a run it could not make judges nothing (both rows red)
            sound = r.get("writer") == "0" and int(r.get("checked", "0")) >= 100
            self.row(name("stale"), sound and r.get("stale") == "0", got,
                     "no removed name answered as present (stale 0), the writer exit 0, at least 100 judged lookups")
            # held: lookups inside a removal's window (the name gone, its removal not yet said), never judged; at least
            # one shows the window was met and not counted as lost (heldgone: those a judge reading only `removed`
            # would have called lost, on any kernel)
            self.row(name("lost"), sound and r.get("lost") == "0" and int(r.get("held", "0")) >= 1, got,
                     "no present name answered absent or as another inode (lost 0), the writer exit 0, held >= 1")
            ok = r.get("stable") == "2000" and all(r.get(k) == "0" for k in ("missing", "dups", "stablebad")) and \
                int(r.get("passes", "0")) >= 2
            self.row(name("stable"), ok, f"stable={r.get('stable')} passes={r.get('passes')} missing={r.get('missing')} "
                     f"dups={r.get('dups')} stablebad={r.get('stablebad')}", "2000 stable names, every pass whole")
            self.image_row(name("image"), img, checks, ())
        elif boot == "reuse":
            made, rm, rd = checks.get("reuse-made", {}), checks.get("reuse-rmdir", {}), checks.get("reuse-rmdir delta")
            self.row(name("same"), made.get("x") not in (None, "0") and made.get("x") == made.get("y"),
                     f"x={made.get('x')} y={made.get('y')}", "y made on x's inode number (else nothing was reused)")
            self.row(name("drop"), rm.get("rc") == "0" and rm.get("unlinkerr") == "0" and rd is not None and
                     rd["drops"] >= 1, f"rc={rm.get('rc')} unlinkerr={rm.get('unlinkerr')} drops={rd and rd['drops']}",
                     "x removed, its hints let go: drops >= 1")
            c, cd = checks.get("reuse-cold", {}), checks.get("reuse-cold delta")
            self.row(name("cold"), cd is not None and c.get("rc") == "0" and c.get("ino") == made.get("m") and
                     cd["candidates"] == 0 and cd["hits"] == 0 and cd["find-blocks"] >= 1,
                     f"rc={c.get('rc')} ino={c.get('ino')} want-ino={made.get('m')} candidates={cd and cd['candidates']} "
                     f"hits={cd and cd['hits']} find-blocks={cd and cd['find-blocks']}",
                     "the created inode, by a walk: no candidate, no hit")
            self.image_row(name("image"), img, checks, ())
        elif boot == "evict":
            fx = self.facts["small"]["d8193"]
            r, dl = checks.get("evict /mnt/d8193", {}), checks.get("evict /mnt/d8193 delta")
            mid = checks.get("evict-mid delta")
            others = [checks.get(f"full /mnt/{o} delta") for o in ("dcoll", "e1", "e2", "e3")]
            if dl is not None and all(o is not None for o in others):
                # the pass's own counts: the other directories' passes, made inside its window, taken out
                dl = {k: (v if k in ("pages", "peak-pages", "evictions", "drops") else v - sum(o[k] for o in others))
                      for k, v in dl.items()}
            else:
                dl = None
            ok = r.get("names") == str(fx["n"]) and r.get("digest") == fx["digest"] and r.get("broke") == "1" and \
                all(r.get(k) == "0" for k in ("dups", "mismatch", "staterr"))
            self.row(name("names"), ok, " ".join(f"{k}={v}" for k, v in r.items()) or "none",
                     f"names={fx['n']} digest={fx['digest']}, broken once, no dup, mismatch or error")
            ok = dl is not None and mid is not None and mid["evictions"] >= 1 and dl["hits"] >= 1 and \
                dl["hits"] < fx["n"] and dl["drops"] == 0
            self.row(name("receipt"), None if notes else ok,
                     f"evictions={mid and mid['evictions']} hits={dl and dl['hits']} drops={dl and dl['drops']} "
                     f"seeded={dl and dl['seeded']}", f"evictions >= 1 mid-pass, 1 <= hits < {fx['n']}, drops 0")
        else:
            for chk in ("late-hit", "late-miss"):
                r = checks.get(chk, {})
                self.row(name(chk.split("-")[1]), r.get("rc") == "-1" and r.get("errno") == str(EIO),
                         f"rc={r.get('rc')} errno={r.get('errno')} evicted={checks.get('late-evict', {}).get('read')}",
                         "EIO")
        why = []
        if not re.search(r"^DH DONE\s*$", text, re.M):
            why.append("no DH DONE")
        if "PANIC" in text:
            why.append("a PANIC")
        if not re.search(r"^halt\s*$", text, re.M):
            why.append("no halt")
        self.row(name("end"), not why, " | ".join(why) or "DONE, halt", "DH DONE, the halt, no PANIC")

    def image_row(self, row, img, checks, dirs=(("a", "/mnt/a"), ("b", "/mnt/b"))):
        if img is None or not img.exists():
            self.row(row, False, "no image", "the image after the halt")
            return
        r = process(["e2fsck", "-fn", img], capture_output=True, text=True)
        why = [] if r.returncode == 0 else [f"e2fsck exit {r.returncode}"]
        for dn, path in dirs:
            ents = ls_p_modes(debugfs(img, f"ls -p /{dn}"))
            got = checks.get(f"full {path}", {}).get("digest")
            if ents is None or digest(ents) != got:
                why.append(f"/{dn} image {ents and digest(ents)} probe {got}")
        self.row(row, not why, " | ".join(why) or "e2fsck clean, both listings the image's", "both")

    def main(self):
        boots = self.a.boots.split(",")
        for boot in boots:
            work = self.out / boot
            try:
                text, img = self.boot(boot, work)
                self.judge(boot, text, img)
                if img is not None:
                    img.unlink(missing_ok=True)
            except Exception as exc:  # a boot's tool failure is its rows' FAIL, never a skip
                self.row(f"DH-{boot}-boot", False, "infrastructure: " + str(exc).splitlines()[0][:200], "the boot")
        print(f"dirhint: {self.rows} rows, {self.failed} failed, {self.noted} noted", flush=True)
        return 1 if self.failed else 0


# --- the selftest ---------------------------------------------------------------------------------------------------

def readio_selftest():
    """dirhint.c's counters() on files shaped as /proc/pax-io, built for the host and run as `dirhint readio FILE`: the
    ext2-dir line alone, and after eleven io lines with every count at twenty digits (2,355 bytes before it, as the
    block counters print theirs first, at most 2,217). Each must give the line's counters exactly."""
    want = {k: 1000 + i for i, k in enumerate(("lookups", "find-blocks", "list-blocks", "hits", "candidates", "false",
                                                "seeded", "discards", "drops", "evictions", "refused", "eio", "pages",
                                                "peak-pages", "moved"))}
    line = "ext2-dir" + "".join(f" {k} {v}" for k, v in want.items()) + "\n"
    io = "".join(f"io-x{j}" + "".join(f" key{i} {'9' * 20}" for i in range(8)) + "\n" for j in range(11))
    bad = []
    with tempfile.TemporaryDirectory() as t:
        exe = Path(t) / "dirhint"
        r = subprocess.run(["cc", "-O0", "-w", "-o", exe, D / "dirhint.c"], capture_output=True, text=True)
        if r.returncode != 0:
            return [f"readio: dirhint.c did not build for the host: {(r.stdout + r.stderr).strip()[-300:]}"]
        for name, text in (("the ext2-dir line alone", line), (f"after {len(io)} bytes of io lines", io + line)):
            f = Path(t) / "pax-io"
            f.write_text(text)
            r = subprocess.run([exe, "readio", f], capture_output=True, text=True)
            tail = r.stdout.split("DH readio", 1)[-1] if "DH readio" in r.stdout else ""
            got = dict(re.findall(r" ([a-z-]+)=(\d+)", tail))
            if r.returncode != 0 or {k: int(v) for k, v in got.items()} != want:
                bad.append(f"readio {name}: exit {r.returncode}, {r.stdout.strip()[:200] or 'nothing'}")
    return bad


def counter_sources(ext2, volume, probe):
    """Where the ext2-dir line's counters are named, they must agree: kernel/ext2's DIR_COUNTS and dir_name's words,
    kernel/volume's DIR_COUNTS (procfs writes that many), and dirhint.c's NC and cname. A short volume count drops the
    last counters from /proc/pax-io and the probe finds no counters at all."""
    def count(src, pat, where):
        m = re.search(pat, src, re.M)
        if not m:
            raise ValueError(f"{where}: no {pat!r}")
        return int(m[1])
    bad = []
    try:
        ne = count(ext2, r"^pub const DIR_COUNTS: u64 = (\d+)$", "kernel/ext2")
        nv = count(volume, r"^pub const DIR_COUNTS: u64 = (\d+)$", "kernel/volume")
        nc = count(probe, r"^#define NC (\d+)$", "dirhint.c")
    except ValueError as exc:
        return [str(exc)]
    body = re.search(r"^pub fn dir_name\(k: u64\) -> str \{\n(.*?)^\}\n", ext2, re.M | re.S)
    words = re.findall(r'"([a-z-]+)"', body[1]) if body else []
    cn = re.search(r"cname\[NC\] = \{(.*?)\};", probe, re.S)
    cnames = re.findall(r'"([a-z-]+)"', cn[1]) if cn else []
    if nv != ne:
        bad.append(f"kernel/volume's DIR_COUNTS is {nv}, kernel/ext2's {ne}: the ext2-dir line would stop short")
    if len(words) != ne:
        bad.append(f"kernel/ext2's dir_name names {len(words)} counters, DIR_COUNTS is {ne}")
    if nc != ne or cnames != words:
        bad.append(f"dirhint.c reads {nc} counters {cnames}, kernel/ext2 writes {ne} {words}")
    return bad


def selftest():
    bad = []
    src = (ROOT / "kernel/ext2/ext2.lu").read_text()
    vol, probe = (ROOT / "kernel/volume/volume.lu").read_text(), (D / "dirhint.c").read_text()
    bad += counter_sources(src, vol, probe)
    # planted: kernel/volume one counter short, and dirhint.c missing its last name; each must be reported
    short = re.sub(r"^(pub const DIR_COUNTS: u64 = )(\d+)$", lambda m: m[1] + str(int(m[2]) - 1), vol, count=1,
                   flags=re.M)
    if not any("kernel/volume's DIR_COUNTS" in b for b in counter_sources(src, short, probe)):
        bad.append("a kernel/volume DIR_COUNTS one short was not reported")
    lacking = re.sub(r',\s*"moved"\}', "}", probe, count=1)
    if lacking == probe or not any("dirhint.c reads" in b for b in counter_sources(src, vol, lacking)):
        bad.append("dirhint.c without its last counter name was not reported")
    body = re.search(r"^fn dh_hash\(.*?^\}\n", src, re.M | re.S)
    for c in ("2166136261", "16777619", "0x45d9f3b", "0xfffffff", ">> 16"):
        if not body or c not in body.group(0):
            bad.append(f"kernel/ext2's dh_hash has no {c}: dirhint.py's mirror is stale")
    names = coll_names()
    hs = {}
    for n in names:
        hs.setdefault(dh_hash(n.encode()), []).append(n)
    if len(names) != 3000 or len(set(names)) != 3000 or sum(1 for v in hs.values() if len(v) == 2) != PAIRS:
        bad.append("coll_names: not 3,000 distinct names with PAIRS colliding pairs")
    ls = "/2/40755/0/0/./4096/\n/2/40755/0/0/../4096/\n/12/100644/0/0/e000001/0/\n/13/120777/0/0/l/5/\n"
    if ls_p_modes(ls) != [("e000001", 12, 8), ("l", 13, 10)]:
        bad.append(f"ls_p_modes {ls_p_modes(ls)}")
    if digest([("b", 2, 8), ("a", 1, 8)]) != digest([("a", 1, 8), ("b", 2, 8)]):
        bad.append("digest depends on order")
    raw = bytearray(BLK)
    struct.pack_into("<IHBB", raw, 0, 2, 12, 1, 2); raw[8:9] = b"."
    struct.pack_into("<IHBB", raw, 12, 2, 12, 2, 2); raw[20:22] = b".."
    struct.pack_into("<IHBB", raw, 24, 0, 16, 1, 1); raw[32:33] = b"z"
    struct.pack_into("<IHBB", raw, 40, 12, BLK - 40, 7, 1); raw[48:55] = b"e000000"
    if records(bytes(raw)) != [(0, 0, 2, "."), (0, 12, 2, ".."), (0, 40, 12, "e000000")]:
        bad.append(f"records {records(bytes(raw))}")
    text = ("DH start\nDH full /mnt/d8193 names=8193 dups=0 mismatch=0 staterr=0 getdents=0 stopped=0 ms=10 "
            "digest=00000000000000aa\nDH full /mnt/d8193 delta lookups=8193 find-blocks=0 list-blocks=8193 "
            "hits=8193 candidates=8193 false=0 seeded=33 discards=0 drops=0 evictions=0 refused=0 eio=0 pages=33 "
            "peak-pages=33 moved=0\nDH warm rc=0 errno=0 ino=99\n"
            "DH warm delta lookups=1 find-blocks=0 list-blocks=0 hits=1 "
            "candidates=1 false=0 seeded=0 discards=0 drops=0 evictions=0 refused=0 eio=0 pages=33 peak-pages=33\n"
            "DH io end lookups=1 find-blocks=0 list-blocks=0 hits=1 candidates=1 false=0 seeded=0 discards=0 drops=0 "
            "evictions=0 refused=0 eio=0 pages=33 peak-pages=33\nDH DONE\nhalt\n")
    c, io = probe_lines(text)
    if c.get("full /mnt/d8193", {}).get("names") != "8193" or c.get("warm delta", {}).get("hits") != 1 or \
            io.get("end", {}).get("pages") != 33 or visits(c["full /mnt/d8193 delta"]) != 8226:
        bad.append(f"probe_lines {c} {io}")
    # a planted failure the judge must report: the visit row on a walk's numbers (the structural red)
    class A:
        sizes, build, boots = "small", "product", "big"
    r = Runner.__new__(Runner)
    r.a, r.rows, r.failed, r.noted = A(), 0, 0, 0
    recs = [(0, 0, 2, "."), (0, 12, 2, "..")] + [(i // 256, 0, 100 + i, "e%06d" % i) for i in range(8193)]
    r.facts = {"small": {"d8193": {"n": 8193, "blocks": 33, "digest": "00000000000000aa", "first": "e000000",
                                   "last": "e008192", "recs": recs},
                         "dcoll": {"n": 3000, "blocks": 15, "digest": "x", "first": "k", "last": "k", "recs": []}}}
    walk = text.replace("find-blocks=0 list-blocks=8193 hits=8193 candidates=8193", "find-blocks=139281 list-blocks=8193 "
                        "hits=0 candidates=0")
    import contextlib, io as sio
    buf = sio.StringIO()
    with contextlib.redirect_stdout(buf):
        r.judge("big", walk, None)
    out = buf.getvalue()
    if not re.search(r"^FAIL DH-big-d8193-visits ", out, re.M) or not re.search(r"^PASS DH-big-d8193-names ", out, re.M):
        bad.append("the planted walk's numbers did not fail the visit row alone:\n" + out)
    buf = sio.StringIO()
    with contextlib.redirect_stdout(buf):
        r.judge("big", text, None)
    if not re.search(r"^PASS DH-big-d8193-visits ", buf.getvalue(), re.M) or \
            not re.search(r"^PASS DH-big-warm ", buf.getvalue(), re.M) or \
            not re.search(r"^PASS DH-big-d8193-moves ", buf.getvalue(), re.M):
        bad.append("the hinted numbers did not pass:\n" + buf.getvalue())
    # a planted doubling: entries moved over the pass must fail its moves row
    buf = sio.StringIO()
    with contextlib.redirect_stdout(buf):
        r.judge("big", text.replace("peak-pages=33 moved=0", "peak-pages=33 moved=11904"), None)
    if not re.search(r"^FAIL DH-big-d8193-moves got=moved=11904 ", buf.getvalue(), re.M):
        bad.append("a doubling planted in d8193's pass did not fail its moves row:\n" + buf.getvalue())
    # dcoll's own pages: 16 table pages (its estimate counted `.` and `..`) must fail, 8 must pass
    dco = ("DH full /mnt/dcoll names=3000 dups=0 mismatch=0 staterr=0 getdents=0 stopped=0 ms=10 digest=x\n"
           "DH full /mnt/dcoll delta lookups=3000 find-blocks=0 list-blocks=3002 hits=3000 candidates=3060 false=60 "
           "seeded=15 discards=0 drops=0 evictions=0 refused=0 eio=0 pages={p} peak-pages={p} moved=0\n")
    for p_, want in (("50", "FAIL"), ("42", "PASS")):
        buf = sio.StringIO()
        with contextlib.redirect_stdout(buf):
            r.judge("big", text.replace("DH warm rc=", dco.format(p=p_) + "DH warm rc=", 1), None)
        if not re.search(rf"^{want} DH-big-dcoll-pages got=own={int(p_) - 33} ", buf.getvalue(), re.M):
            bad.append(f"dcoll at pages={p_} after d8193's 33 did not {want} its pages row:\n" + buf.getvalue())
    # the race and eviction rows: a stale answer must fail the answers row; no eviction must fail the receipt
    race = ("DH race rounds=1500 passes=90 checked=700 wrong=0 stale={s} lost={l} unknown=0 held={h} stable=2000 "
            "missing=0 dups=0 stablebad=0 writer={w}\n")
    for s_, l_, w_, h_, want_s, want_l in (("0", "0", "0", "4", "PASS", "PASS"), ("3", "0", "0", "4", "FAIL", "PASS"),
                                           ("0", "2", "0", "4", "PASS", "FAIL"), ("0", "0", "7", "4", "FAIL", "FAIL"),
                                           ("0", "0", "0", "0", "PASS", "FAIL")):
        buf = sio.StringIO()
        with contextlib.redirect_stdout(buf):
            r.judge("race", race.format(s=s_, l=l_, w=w_, h=h_) + "DH DONE\nhalt\n", None)
        out = buf.getvalue()
        if not re.search(rf"^{want_s} DH-race-stale ", out, re.M) or not re.search(rf"^{want_l} DH-race-lost ", out, re.M):
            bad.append(f"race stale={s_} lost={l_} writer={w_} held={h_} did not give {want_s}/{want_l}:\n" + out)
    oth = "".join(f"DH full /mnt/{o} delta lookups={n + 1} find-blocks=1 list-blocks={n} hits={n} candidates={n} false=0 "
                  f"seeded=3 discards=0 drops=0 evictions=0 refused=0 eio=0 pages=9 peak-pages=9\n"
                  for o, n in (("dcoll", 3000), ("e1", 600), ("e2", 600), ("e3", 600)))
    ev = oth + ("DH evict-mid at=4096 read=8388608\nDH evict-mid delta lookups=4096 find-blocks=0 list-blocks=4096 hits=4096 "
          "candidates=4096 false=0 seeded=17 discards=0 drops=0 evictions={e} refused=0 eio=0 pages=40 peak-pages=40\n"
          "DH evict /mnt/d8193 names=8193 dups=0 mismatch=0 staterr=0 broke=1 digest=00000000000000aa\n"
          "DH evict /mnt/d8193 delta lookups=12997 find-blocks=44 list-blocks=12993 hits={h} candidates=12990 false=0 "
          "seeded=40 discards=0 drops=0 evictions={e} refused=0 eio=0 pages=40 peak-pages=40\nDH DONE\nhalt\n")
    for e, h, want in (("1", "12990", "PASS"), ("1", "12993", "FAIL"), ("0", "4800", "FAIL")):
        buf = sio.StringIO()
        with contextlib.redirect_stdout(buf):
            r.judge("evict", ev.format(e=e, h=h), None)
        if not re.search(rf"^{want} DH-evict-receipt ", buf.getvalue(), re.M) or \
                not re.search(r"^PASS DH-evict-names ", buf.getvalue(), re.M):
            bad.append(f"evict evictions={e} hits={h} did not {want} the receipt alone:\n" + buf.getvalue())
    ru = ("DH reuse-rmdir rc=0 errno=0 unlinkerr=0\nDH reuse-rmdir delta lookups=0 find-blocks=0 list-blocks=0 hits=0 "
          "candidates=0 false=0 seeded=0 discards=600 drops={d} evictions=0 refused=0 eio=0 pages=0 peak-pages=4\n"
          "DH reuse-made x=5000 y=5000 m=5011\nDH reuse-cold rc=0 errno=0 ino=5011\nDH reuse-cold delta lookups=1 "
          "find-blocks=3 list-blocks=0 hits=0 candidates=0 false=0 seeded=3 discards=0 drops=0 evictions=0 refused=0 eio=0 "
          "pages=0 peak-pages=4\nDH DONE\nhalt\n")
    for d, want in (("1", "PASS"), ("0", "FAIL")):
        buf = sio.StringIO()
        with contextlib.redirect_stdout(buf):
            r.judge("reuse", ru.format(d=d), None)
        out = buf.getvalue()
        if not re.search(rf"^{want} DH-reuse-drop ", out, re.M) or not re.search(r"^PASS DH-reuse-same ", out, re.M) \
                or not re.search(r"^PASS DH-reuse-cold ", out, re.M):
            bad.append(f"reuse drops={d} did not {want} the drop row alone:\n" + out)
    bad += readio_selftest()
    for b in bad:
        print("FAIL DIRHINT-SELFTEST " + b)
    print(f"DIRHINT-SELFTEST {'ok' if not bad else 'failed=' + str(len(bad))}")
    return 0 if not bad else 1


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--boots", default=",".join(DEFAULT_BOOTS))
    ap.add_argument("--sizes", choices=("small", "all"), default="small")
    ap.add_argument("--cpus", type=int, default=1)
    ap.add_argument("--build", choices=BUILDS, default="product")
    a = ap.parse_args(argv[1:])
    if any(b not in BOOTS for b in a.boots.split(",")):
        print("dirhint: unknown boot", file=sys.stderr)
        return 2
    try:
        r = Runner(a)
    except Exception as exc:
        print(f"dirhint: infrastructure: {exc}", file=sys.stderr)
        return 2
    return r.main()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
