#!/usr/bin/env python3
"""The ext3 journal's replay rows through the real mount (JP-*, #604): kmain_console on the `jr` root disk; with
--fstype ext4, the same rows through the ext4 mount's recovery (XJ-*, notes/ext4-recovery.md) on the `jx` disk.

    jr.py --kernel KMAIN_CONSOLE.elf --disk JR.img --disk-once JR1.img [--base-kernel BASE.elf --base-disk BASE_JR.img]
          [--firmware bios|uefi] OUT
    jr.py --fstype ext4 --kernel KMAIN_CONSOLE.elf --disk JX.img --disk-once JX1.img [--firmware bios|uefi] OUT
    jr.py --selftest OUT

notes/ext3-replay.md says what each row holds. JR.img is tests/mpx6-journal's `jr` disk: its /etc/pax-run runs
`mounts replay /dev/vdb /mnt ext3` (three mounts of the case volume, nothing written: the first, the one that replays
a log, timed by the TSC; a second; a read-only ask). JR1.img's runs `... once`, the first mount alone, for the faults
injected once. Each case is an ext3 volume made by the pinned `mke2fs -t ext3` through tools/e2fs, its log written by
tools/mkjournal; a copy recovered by the pinned `e2fsck -fy` is the reference. The case volume is the second disk
(vdb). Its requests reach it through tests/mpx6-install.d/flushdisk.py, which counts every write and FLUSH, or, for
the faults, through QEMU's blkdebug on the image. Both disks are copies; the jr disks are never written.

  JP-valid, -torn, -empty   J4's thirteen logs (tests/mpx6-journal.d/replays): the named blocks as e2fsck -fy's,
                            e2fsck -fn clean after, the log empty, every mount answering 0; the next sequence as
                            e2fsck's where the log held a transaction, the journal superblock as it was where it
                            was empty (Z: an empty log writes nothing to the journal)
  JP-wrap, -wrap-revoke     three transactions at fffffffe, ffffffff, 00000000 (a block revoked past the wrap):
                            as e2fsck -fy, the journal's next sequence as e2fsck's
  JP-deleted                a DELETED tag: replayed as e2fsck -fy
  JP-flags-unknown, -flags-uuid-cross, -flags-no-last, JP-late-bad-tag, JP-range-low, JP-self, JP-revoke-count,
  JP-layout-logged          refusals: each of the three mounts answers EUCLEAN with an `ext2: refused: vdb` line,
                            no write reaches the disk, the image byte for byte as it was, needs_recovery kept
  JP-revoke-many, -revoke-parts, JP-big-journal-log, JP-copies, JP-layout-wide
                            logs past the extent preflight's tables, replayed as e2fsck -fy
  JP-EIO                    a log read, a home write and the FLUSH after the homes, each failed once: EIO, the
                            journal superblock and needs_recovery as they were; a fault-free boot then replays as
                            e2fsck -fy
  JP-no-flush               a case disk without FLUSH: refused, the image as it was
  JP-cut-replay             a replay cut at each of its durable points: the next replay, by PAX and by e2fsck -fy,
                            gives every committed block
  JP-errno                  a damaged log (no LAST_TAG) 117, a journal superblock refusal (s_start past the log) 22,
                            a log read error 5, each as mount(2) says it
  JP-recover-time           about 23,300 tags on the 4 KiB 262144-block journal: the recovery mount's time. One
                            boot, printed and not judged, unless PAX_JR_TIME=1 or PAX_JR_RECOVER=aa: then a paired
                            take (notes/ext3-replay.md, after r604v1). Two arms, the base kernel (--base-kernel on
                            --base-disk, the legacy replay) and the head (--kernel on --disk; with
                            PAX_JR_RECOVER=aa, an A/A take, the base kernel again): a warm-up boot of each,
                            discarded, then fifteen boots of each in the order base, head, head, base, each on a
                            fresh copy of the logged image fsynced before QEMU starts, QEMU ignoring the guest's
                            FLUSHes (cache=unsafe: the host's disk is not what the row measures). The figure is the
                            head's median over the base's, red past 1.10; each arm usable when its median is within
                            6.5% of its minimum and its other CPUs' busy share at most 10%; every boot's `kernel:`
                            lines carry its arm's digest. Each timed boot prints the host's load, the I/O on the
                            disk under the image and the other CPUs' share (`JR-HOST`)
  JP-reads                  the replay's own device reads (#632, notes/replay-reads.md), on JP-copies' log and
                            JP-recover-time's, each made again in its own group: the logged image's boot and
                            e2fsck -fy's replayed copy's, each its `block: vdb: <n> reads` line; their difference at
                            most the log walked once (its header blocks and the block that ends it, each revocation
                            block once a part, each watched copy and each applied tag) and READS_SLACK; each boot's
                            total printed beside the legacy replay's on the same log (ext3)

With --fstype ext4 every row above is named XJ- for JP- and runs on extent volumes in PAX's profile (the pinned
`mke2fs -t ext4` with wxr.py's feature list, 256-byte inodes): JX.img's /etc/pax-run runs `mounts replay /dev/vdb
/mnt ext4`, JX1.img's `... once`. JP-self's two indirect-block cases are one there, XJ-self's `self-node`: a tag naming
the 262144-block journal's extent tree block. XJ-recover-time is one boot, never timed. Two rows are the ext4
mount's own:

  XJ-rodev                  a committed log on a case disk attached read-only (QEMU `readonly=on`): kernel/block
                            says vdb is read-only, each of the three mounts answers EROFS, refused by name before
                            any write, the image byte for byte as it was, needs_recovery kept
  XJ-orphan                 a committed log and an orphan list (s_last_orphan 12): refused for the orphan list at
                            each mount, EINVAL, no write, the image as it was, needs_recovery kept

XJ-no-flush asks for more than JP-no-flush: EIO, refused for the barrier by name.

Every row prints its wall time (`JR-TIME <row> <seconds> s, <n> boots`) and every boot its own (`JR-BOOT <name>
<seconds> s`), so a run says what the rows cost. PAX_JR_ROWS (row names, spaces between) runs only the groups that
print them. JP-recover-time's paired take prints `JR-ARM <firmware> <base|head> kernel <path> sha256 <digest>`,
`JR-RECOVER <firmware> <arm> warm-up W`, `JR-RECOVER <firmware> <arm> min M median D max X spread S% usable yes|no
others_busy O% of [...]` and `JR-PAIR <firmware> base median B head median H ratio R`.

--selftest boots nothing: it holds a refusal's reason check to made-up lines (NOLAST held; CROSS for NOLAST, no line
and an unnamed reason red), the paired judge to made-up arms (held inside 10%, at 10%, faster, and the A/A;
red past 10%, with an arm too noisy, a boot missing its time, an arm short of fifteen, the pool busy or unknown, a
boot on the other arm's kernel, a boot with no kernel line) and the serial parser to made-up lines, then runs every
external command the rows use on a small volume (the pinned mke2fs, debugfs, e2fsck, tools/mkjournal).
`SELFTEST <step> ok|RED ...`.

Prints `PASS <row> <firmware>: ...` or `FAIL <row> <firmware>: ...` at column 0, one a row, and `JR <row> witness:
...` lines. Exit 0 when every row held, 1 otherwise, 2 on a tool error.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import runpy
import statistics
import struct
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
MK = ROOT / "tools/mkjournal"
EPOCH = "1700000000"
MIB = 1 << 20
GIB = 1 << 30
INCOMPAT_RECOVER = 0x4
# The ext4 mode's volumes: PAX's extent profile, as tests/mpx6-journal.d/wxr.py makes it.
PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,"
           "^ext_attr,^resize_inode,^dir_index,^orphan_file")
# A refusal's reason by the words kernel/ext2 puts in its `ext2: refused: vdb: …` line: the preflight's reasons as
# scan_refused names them (kernel/journal's RP2_*), the logged-copy layout check, and the legacy start check. A refusal
# case names the reason it expects; its first refusal line must carry those words, and a line carrying another
# reason's words is red by that reason's name.
REASONS = {
    "FLAG": "a tag carries an unknown tag flag",
    "CROSS": "a tag's UUID runs past its descriptor block",
    "NOLAST": "a descriptor's tags end with no LAST_TAG",
    "REVOKES": "more revocations than the set's parts divide",
    "REVBLOCK": "a revocation block's count is wrong",
    "RANGE": "a tag names a block outside the volume's data blocks",
    "SELF": "a tag names a block of the journal itself",
    "LONG": "the committed log runs past its ring",
    "IO": "an I/O error reading it",
    "LAYOUT": "a logged copy changes the volume's layout",
    "START": "the journal's s_start is outside its log",
    "ROFS": "the journal needs recovery and the disk is read-only",
    "ORPHAN": "an orphan list (s_last_orphan) is pending",
    "BARRIER": "journal requires a device flush barrier before writes",
}


def reason_of(line):
    """The reason a refusal line names (REASONS' key whose words it carries), or None."""
    return next((k for k, w in REASONS.items() if w in line), None)


def reason_wrong(refused, reason):
    """What is wrong with a case's refusal lines against the reason it expects, or None."""
    if not refused:
        return f"no refusal line, want {reason}"
    if REASONS[reason] not in refused[0]:
        return f"refused for {reason_of(refused[0]) or 'an unnamed reason'}, not {reason}: {refused[0][:120]}"
    return None
# JP-recover-time's paired take (notes/ext3-replay.md, after r604v1): the head's median over the base's, red past
# RECOVER_SLACK; RECOVER_BOOTS boots an arm in the order RECOVER_ORDER (B the base, H the head).
RECOVER_SLACK = 0.10
RECOVER_USABLE = 0.065  # (after r604t1) an arm is usable when its median is within this of its minimum
RECOVER_BOOTS = 15
RECOVER_ORDER = "BHHB"
RECOVER_OTHERS = 10.0  # (after r604u1) an arm whose mean other-CPU busy share passes this is not usable
RECOVER_TAGS = 23300
RECOVER_PER_TX = 500
# JP-reads (#632, notes/replay-reads.md): the recovery's reads outside the log's walks (the volume read again after the
# replay's block.forget; on ext4, the mount made again after the recovery), and the legacy replay's boot totals on the
# same logs (#632's measurement: JP-copies' and JP-recover-time's)
READS_SLACK = 256
READS_LEGACY = {"copies": 21076, "recover-time": 24378}
RV_PART = 32768  # kernel/journal's records a revocation part holds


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
    return Path(dst)


def fsync_file(path):
    with open(path, "r+b") as f:
        os.fsync(f.fileno())


def loadavg():
    try:
        return float(open("/proc/loadavg").read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def diskstats():
    """/proc/diskstats by device name: the eleven counters after the name (reads, merged, sectors read, ms reading,
    writes, merged, sectors written, ms writing, in flight, ms doing I/O, weighted ms)."""
    out = {}
    try:
        for line in open("/proc/diskstats"):
            w = line.split()
            if len(w) >= 14:
                out[w[2]] = [int(x) for x in w[3:14]]
    except OSError:
        pass
    return out


def disk_for(path):
    """The whole disk under path's file system, by /sys/dev/block (a partition's parent), or None."""
    st = os.stat(path)
    node = Path(f"/sys/dev/block/{os.major(st.st_dev)}:{os.minor(st.st_dev)}")
    try:
        real = node.resolve(strict=True)
    except OSError:
        return None
    return real.parent.name if (real / "partition").exists() else real.name


def cpu_times():
    """/proc/stat's per-CPU lines: CPU number -> (busy, total) jiffies (busy: all but idle and iowait)."""
    out = {}
    try:
        for line in open("/proc/stat"):
            m = re.match(r"cpu(\d+) (.*)", line)
            if m:
                v = [int(x) for x in m[2].split()][:8]
                out[int(m[1])] = (sum(v) - v[3] - (v[4] if len(v) > 4 else 0), sum(v))
    except OSError:
        pass
    return out


def others_busy(before, after):
    """The busy share (%) of the CPUs outside this process's own (the other blocks') between two readings; None
    when unknown."""
    try:
        mine = os.sched_getaffinity(0)
    except (AttributeError, OSError):
        return None
    busy = total = 0
    for c, (b1, t1) in after.items():
        if c in mine or c not in before:
            continue
        busy += b1 - before[c][0]
        total += t1 - before[c][1]
    return round(100 * busy / total, 1) if total else None


def disk_delta(dev, before, after, secs):
    """What the disk did between two diskstats readings: one line's words."""
    if dev and dev in before and dev in after:
        b, a = before[dev], after[dev]
        busy = a[9] - b[9]
        return (f"dev {dev} read {(a[2] - b[2]) / 2048:.1f} MiB write {(a[6] - b[6]) / 2048:.1f} MiB "
                f"busy {busy} ms ({100 * busy / max(secs * 1000, 1):.0f}% of the boot) queue {a[10] - b[10]} ms "
                f"in-flight {a[8]}")
    moved = [n for n in after if re.fullmatch(r"(nvme\d+n\d+|sd[a-z]+|vd[a-z]+|xvd[a-z]+)", n) and n in before
             and (after[n][2] != before[n][2] or after[n][6] != before[n][6])]
    return ("dev unknown under the image; whole disks that moved: "
            + (", ".join(f"{n} read {(after[n][2] - before[n][2]) / 2048:.1f} MiB write "
                         f"{(after[n][6] - before[n][6]) / 2048:.1f} MiB busy {after[n][9] - before[n][9]} ms"
                         for n in moved) or "none"))


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def block(path, b, bs):
    with open(path, "rb") as f:
        f.seek(b * bs)
        return f.read(bs)


def le32(x):
    return struct.pack("<I", x & 0xFFFFFFFF).hex()


def flushdisk():
    return runpy.run_path(str(ROOT / "tests/mpx6-install.d/flushdisk.py"))["FlushDisk"]


def flush_error_rule(target):
    # blkdebug counts backing flushes (a FLUSH with no write before it since the last one never reaches it), as
    # tests/mpx6-journal.d/wxr.py's rule does.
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


# --- what a boot said ---------------------------------------------------------------------------------------------

def parse(text, rc):
    """The probe's three mounts (or one, `once`) and the kernel's lines about vdb, from a boot's serial."""
    lines = text.splitlines()
    rate = next((re.match(r"replay: tsc (\d+) per (\d+) us$", l) for l in lines if l.startswith("replay: tsc ")), None)
    per_us = int(rate[1]) / int(rate[2]) if rate and int(rate[2]) > 0 else None
    mounts = {}
    for l in lines:
        m = re.match(r"replay: (first|second|read-only) mount\(/dev/vdb, /mnt, \w+, (0x[0-9a-f]+)\) "
                     r"(= \S+(?: \S+)?) us (-?\d+) tsc (\d+)$", l)
        if m:
            mounts[m[1]] = {"flags": int(m[2], 16), "ans": m[3], "clock_us": int(m[4]),
                            "us": round(int(m[5]) / per_us) if per_us else None}
    # kernel/identity's line, under the banner and again before the boot line: the commit, and the SHA-256 of the
    # file the loader read, measured at boot (None for `sha256 none`)
    kernels = []
    for l in lines:
        m = re.match(r"kernel: (\S+) sha256 (?:([0-9a-f]{64}), \d+ bytes|none\b.*)$", l)
        if m:
            kernels.append((m[1], m[2]))
    return {
        "rc": rc,
        "mounts": mounts,
        "kernels": kernels,
        "ended": "replay: end" in lines,
        "refused": [l for l in lines if l.startswith("ext2: refused: vdb")],
        "recovered": next((l for l in lines if l.startswith("ext2: vdb: recovering the journal")), None),
        "rodev": next((l for l in lines if re.match(r"block: vdb: .*\bread-only\b", l)), None),
        "reads": next((int(m[1]) for m in (re.match(r"block: vdb: (\d+) reads \(", l) for l in lines) if m), None),
        "panic": next((l for l in lines if re.match(r".*PANIC ", l)), None),
    }


def recover_spec(homes):
    """JP-recover-time's log: RECOVER_TAGS writes, RECOVER_PER_TX a transaction."""
    spec = ["start 1 1"]
    for k in range(0, RECOVER_TAGS, RECOVER_PER_TX):
        spec += ["tx", *[f"write {b} {0x30 + (k // RECOVER_PER_TX) % 64:02x}" for b in homes[k:k + RECOVER_PER_TX]],
                 "commit"]
    return spec + ["recover"]


def copies_spec(img):
    """JP-copies' log on img: 3,000 transactions each logging the group descriptor block as it is."""
    cv = Vol(img)
    free_lo = block(img, cv.first + 1, cv.bs)[12:14].hex()
    spec = ["start 1 1"]
    for _k in range(3000):
        spec += ["tx", f"patch {cv.first + 1} 12 {free_lo}", "commit"]
    return spec + ["recover"], cv.first + 1


def figure(times):
    """An arm's recovery times: (min, median, max, spread of the median over the min, usable by the 6.5% line), or
    None when a boot has no time."""
    if not times or any(t is None for t in times):
        return None
    mn, md, mx = min(times), statistics.median(times), max(times)
    spread = md / mn - 1 if mn else float("inf")
    return mn, md, mx, spread, spread <= RECOVER_USABLE


def arm_line(fw, name, times, others):
    """An arm's `JR-RECOVER` line: its figure, whether it is usable, its other-CPU share, its times in boot order."""
    f = figure(times)
    if f is None:
        return f"JR-RECOVER {fw} {name} min None usable no of {times}"
    mn, md, mx, spread, usable = f
    mo = statistics.mean(others) if others and all(o is not None for o in others) else None
    usable = usable and mo is not None and mo <= RECOVER_OTHERS
    return (f"JR-RECOVER {fw} {name} min {mn} median {md} max {mx} spread {spread:.1%} usable "
            f"{'yes' if usable else 'no'} others_busy {mo if mo is None else round(mo, 1)}% of {times}")


def arm_says(name, arm, want):
    """One arm of a paired take: (its median or None, why it cannot be judged or None, its words). `arm` holds the
    arm's `times` (µs, None for a boot with no time), `others` (each boot's other-CPU busy share, None unknown) and
    `kernels` (each boot's digests from its `kernel:` lines); `want` is the arm's kernel digest."""
    times, others, kernels = arm["times"], arm["others"], arm["kernels"]
    if len(times) != RECOVER_BOOTS or len(others) != RECOVER_BOOTS or len(kernels) != RECOVER_BOOTS:
        return None, f"the {name} arm has {len(times)} timed boots, not {RECOVER_BOOTS}", ""
    for k, ds in enumerate(kernels, 1):
        if not ds:
            return None, f"the {name} arm's boot {k} printed no kernel line", ""
        wrong = [d for d in ds if d != want]
        if wrong:
            return None, f"the {name} arm's boot {k} ran kernel {wrong[0]}, not its arm's {want}", ""
    f = figure(times)
    if f is None:
        return None, f"the {name} arm's boot {times.index(None) + 1} gave no recovery time", ""
    mn, md, mx, spread, usable = f
    told = f"{name} median {md} µs (min {mn}, max {mx}, spread {spread:.1%}"
    if not usable:
        return None, f"not usable: {told}), its median more than {RECOVER_USABLE:.1%} over its minimum", ""
    if any(o is None for o in others):
        return None, f"not usable: {told}), the other blocks' CPU share unknown for a boot", ""
    mo = statistics.mean(others)
    told += f", the other blocks' CPUs {mo:.1f}% busy)"
    if mo > RECOVER_OTHERS:
        return None, f"not usable: {told}, more than {RECOVER_OTHERS:.0f}%: the pool was not idle", ""
    return md, None, told


def judge_pair(base, head, want_base, want_head):
    """JP-recover-time's paired judge: (True|False, why). Each arm must be whole, on its own kernel and usable; then
    the head's median over the base's must be at most 1 + RECOVER_SLACK."""
    bm, bwhy, btold = arm_says("base", base, want_base)
    if bwhy:
        return False, bwhy
    hm, hwhy, htold = arm_says("head", head, want_head)
    if hwhy:
        return False, hwhy
    ratio = hm / bm
    told = f"{htold} over {btold}: {ratio:.4f}"
    if hm <= bm * (1 + RECOVER_SLACK):
        return True, f"{told}, within {RECOVER_SLACK:.0%}"
    return False, f"{told}, past {RECOVER_SLACK:.0%}"


# --- what a replay reads (#632) ------------------------------------------------------------------------------------

def jblock(v, j):
    """Journal block j of Vol v, through inode 8's runs."""
    for rl, rp, rn in v.runs:
        if rl <= j < rl + rn:
            return block(v.path, rp + (j - rl), v.bs)
    raise ToolError(f"journal block {j} is not mapped")


def log_shape(path):
    """The log as kernel/journal's end scan walks it from s_start (notes/replay-reads.md): `h_once` the blocks it reads
    (every header up to the end, and the one that ends it), `h` the committed transactions' header blocks, `d` their
    descriptors, `rb` their revocation blocks and `records` the records in them, `ntx` the transactions, `t` the
    unrevoked tags, `w` those whose home kernel/ext2 watches (the superblock's block through the last group descriptor
    block, and inode 8's table block)."""
    v = Vol(path)
    j = v.jsb()
    shape = {"h_once": 0, "h": 0, "d": 0, "rb": 0, "records": 0, "ntx": 0, "t": 0, "w": 0}
    if j["start"] == 0:
        return shape
    with open(path, "rb") as f:
        f.seek(1024)
        sb = f.read(1024)
    bpg = struct.unpack_from("<I", sb, 0x20)[0]
    groups = (v.blocks - v.first + bpg - 1) // bpg
    lo, hi = 1024 // v.bs, v.first + 1 + (groups * 32 + v.bs - 1) // v.bs
    jtb = v.itable + v.ino8 // v.bs
    first, maxlen, span = j["first"], j["maxlen"], j["maxlen"] - j["first"]

    def nxt(p):
        return first if p + 1 >= maxlen else p + 1
    pos, seq, steps = j["start"], j["seq"], 0
    txs, tags, revs, h, d, rb, records = [], [], [], 0, 0, 0, 0
    while steps < span:
        b = jblock(v, pos)
        shape["h_once"] += 1
        m, t, sq = struct.unpack_from(">III", b, 0)
        if m != 0xC03B3998 or sq != seq:
            break
        if t == 1:
            o, n = 12, 0
            while o + 8 <= v.bs:
                bn, _ck, fl = struct.unpack_from(">IHH", b, o)
                tags.append(bn)
                n += 1
                o += 8 if fl & 2 else 24
                if fl & 8:
                    break
            for _k in range(n):
                pos = nxt(pos)
            steps += n
            h, d = h + 1, d + 1
        elif t == 5:
            cnt = struct.unpack_from(">I", b, 12)[0]
            revs += list(struct.unpack_from(f">{max(cnt - 16, 0) // 4}I", b, 16))
            h, rb, records = h + 1, rb + 1, records + max(cnt - 16, 0) // 4
        elif t == 2:
            txs.append((tags, revs))
            shape["h"] += h + 1
            shape["d"] += d
            shape["rb"] += rb
            shape["records"] += records
            tags, revs, h, d, rb, records = [], [], 0, 0, 0, 0
            seq = (seq + 1) & 0xFFFFFFFF
        else:
            break
        pos = nxt(pos)
        steps += 1
    last = {}
    for o, (_tags, rv) in enumerate(txs):
        for x in rv:
            last[x] = o
    for o, (tg, _rv) in enumerate(txs):
        for x in tg:
            if last.get(x, -1) < o:
                shape["t"] += 1
                shape["w"] += 1 if lo <= x < hi or x == jtb else 0
    shape["ntx"] = len(txs)
    return shape


def walk_once(shape):
    """The reads of a replay that walks the log once (notes/replay-reads.md): H + 1 + P·Rb + W + T."""
    parts = max(1, (shape["records"] + RV_PART - 1) // RV_PART)
    return shape["h_once"] + parts * shape["rb"] + shape["w"] + shape["t"]


def walked_six(shape):
    """The base's reads with one revocation part (notes/replay-reads.md): H + 1 + 5H + D + W + T."""
    return shape["h_once"] + 5 * shape["h"] + shape["d"] + shape["w"] + shape["t"]


# --- volumes ------------------------------------------------------------------------------------------------------

class Vol:
    """A case volume's facts, read from its own bytes: the block size, block count, first data block, incompat
    word, inode size, group 0's block bitmap and inode table, inode 8's place, and the journal's places."""

    def __init__(self, path):
        self.path = Path(path)
        with open(path, "rb") as f:
            f.seek(1024)
            sb = f.read(1024)
        self.bs = 1024 << struct.unpack_from("<I", sb, 0x18)[0]
        self.blocks = struct.unpack_from("<I", sb, 0x04)[0]
        self.first = struct.unpack_from("<I", sb, 0x14)[0]
        self.incompat = struct.unpack_from("<I", sb, 0x60)[0]
        self.isize = struct.unpack_from("<H", sb, 0x58)[0]
        gd = block(path, self.first + 1, self.bs)
        self.bitmap = struct.unpack_from("<I", gd, 0)[0]
        self.itable = struct.unpack_from("<I", gd, 8)[0]
        self.ino8 = 7 * self.isize  # inode 8 in group 0's table
        out = run(["python3", "-I", MK, path, "--map"])
        self.jsb_at, self.runs, self.inds, self.nodes = None, [], [], []
        for line in out.splitlines():
            w = line.split()
            if w[0] == "jsb":
                self.jsb_at = int(w[1])
            elif w[0] == "run":
                self.runs.append(tuple(map(int, w[1:])))
            elif w[0] == "ind":
                self.inds.append(int(w[1]))
            elif w[0] == "node":
                self.nodes.append(int(w[1]))

    def jsb(self):
        b = block(self.path, self.jsb_at, self.bs)
        _m, _t, _s, _bsz, maxlen, first, seq, start = struct.unpack_from(">IIIIIIII", b, 0)
        return {"maxlen": maxlen, "first": first, "seq": seq, "start": start}

    def recovering(self):
        with open(self.path, "rb") as f:
            f.seek(1024 + 0x60)
            return bool(struct.unpack("<I", f.read(4))[0] & INCOMPAT_RECOVER)


# --- rows ---------------------------------------------------------------------------------------------------------

class Rows:
    def __init__(self, a):
        self.a = a
        self.out = Path(a.out).resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.failed = False
        self.big = None
        self.t_row = time.monotonic()
        self.boots = 0
        self.ext4 = a.fstype == "ext4"

    def rn(self, name):
        """A row's name in this mode: JP- rows are XJ- rows on ext4."""
        return "XJ-" + name[3:] if self.ext4 and name.startswith("JP-") else name

    def row(self, name, ok, detail):
        name = self.rn(name)
        print(f"{'PASS' if ok else 'FAIL'} {name} {self.a.firmware}: {detail}", flush=True)
        print(f"JR-TIME {name} {time.monotonic() - self.t_row:.1f} s, {self.boots} boots", flush=True)
        self.t_row, self.boots = time.monotonic(), 0
        self.failed |= not ok

    def witness(self, name, text):
        print(f"JR {name} witness: {text}", flush=True)

    # volumes and logs

    def volume(self, name, size, bs=4096, jmib=4, extra=()):
        """The pinned `mke2fs -t ext3` on a sparse file, its journal not zeroed (lazy_journal_init); on ext4, PAX's
        extent profile with 256-byte inodes."""
        p = self.out / (name + ".img")
        with p.open("wb") as f:
            f.truncate(size)
        u = str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-jr:" + name))
        kind = ["-t", "ext4", "-I", "256", "-O", PROFILE] if self.ext4 else ["-t", "ext3"]
        run(["mke2fs", "-q", "-F", *kind, "-b", str(bs), "-J", f"size={jmib}", *extra,
             "-E", "lazy_journal_init=1,nodiscard", "-L", "jr", "-U", u, p], env={**os.environ, "E2FSPROGS_FAKE_TIME": EPOCH})
        return p

    def free(self, img, n, goal):
        out = run(["debugfs", "-R", f"ffb {n} {goal}", img])
        m = re.search(r"Free blocks found: ([0-9 ]+)", out)
        found = [int(x) for x in m[1].split()] if m else []
        if len(found) != n:
            raise ToolError(f"debugfs found {len(found)} of {n} free blocks: {out[-400:]}")
        return found

    def mkjournal(self, img, lines, name):
        spec = self.out / (name + ".spec")
        spec.write_text("\n".join(lines) + "\n")
        run(["python3", "-I", MK, img, spec])

    def reference(self, img, name):
        ref = sparse_copy(img, self.out / (name + ".ref.img"))
        r = process(["e2fsck", "-fy", ref], capture_output=True, text=True)
        (self.out / (name + ".ref.txt")).write_text(f"exit {r.returncode}\n" + r.stdout + r.stderr)
        return ref

    def fsck_n(self, img, name):
        r = process(["e2fsck", "-fn", img], capture_output=True, text=True)
        (self.out / (name + ".fsck.txt")).write_text(f"exit {r.returncode}\n" + r.stdout + r.stderr)
        return r.returncode

    def copy(self, src, name):
        return sparse_copy(src, self.out / (name + ".img"))

    # boots

    def boot(self, name, img, once=False, cfg=None, wce=True, counted=True, sync=True, host=False, arm=None,
             rodev=False):
        """kmain_console on a copy of the jr disk, img as vdb: (what the boot said, the case disk's request
        counts or None). counted: through the flush-keeping disk, which counts writes and FLUSHes and keeps what
        the guest flushed; otherwise the image itself (blkdebug's rule on it with cfg; no FLUSH with wce False;
        sync False: QEMU ignores the guest's FLUSHes, cache=unsafe, JP-recover-time's timed boots alone). host: the
        host's load average, the I/O on the disk under img and the other CPUs' busy share, read across QEMU's run
        (`JR-HOST`). arm: (kernel, jr disk) for a paired take's arm, in place of --kernel and --disk. rodev: the
        image attached read-only (QEMU's readonly=on: the device offers VIRTIO_BLK_F_RO), not counted."""
        work = self.out / name
        work.mkdir()
        t0 = time.monotonic()
        kernel, jr = arm or (self.a.kernel, self.a.disk_once if once else self.a.disk)
        disk = sparse_copy(jr, work / "root.img")
        serial = work / "serial.txt"
        argv = [ROOT / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial, "--timeout", "1800",
                "--qemu", "-m", "--qemu", "512M", "--elf", kernel, "--marker", "halt|PANIC .*", "--boot-disk"]
        fd = None
        if counted:
            sock = work / "case.sock"
            fd = flushdisk()(str(img), str(sock))
            fd.start()
            drive = ["-blockdev", f"driver=nbd,node-name=jrn,server.type=unix,server.path={sock}",
                     "-blockdev", "driver=raw,node-name=jrc,file=jrn",
                     "-device", "virtio-blk-pci,drive=jrc,write-cache=on"]
        else:
            f = f"blkdebug:{cfg}:{img}" if cfg else str(img)
            dev = "virtio-blk-pci,drive=jrc" + ("" if wce else ",write-cache=off,config-wce=off")
            drive = ["-drive", f"file={f},if=none,id=jrc,format=raw" + ("" if sync else ",cache=unsafe")
                     + (",readonly=on" if rodev else ""), "-device", dev]
        for x in drive:
            argv += ["--qemu", x]
        if host:
            hdev, l0, s0, c0, h0 = disk_for(img), loadavg(), diskstats(), cpu_times(), time.monotonic()
        r = process(argv + [disk], capture_output=True, text=True)
        others = None
        if host:
            l1, s1, c1, secs = loadavg(), diskstats(), cpu_times(), time.monotonic() - h0
            others = others_busy(c0, c1)
            print(f"JR-HOST {name} load {l0} {l1} {disk_delta(hdev, s0, s1, secs)} others_busy {others}%", flush=True)
        (work / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        disk.unlink()
        stats = None
        if fd is not None:
            fd.join(timeout=60)
            if fd.error:
                raise ToolError("the flush-keeping disk failed: " + fd.error)
            stats = dict(fd.stats)
            stats["epochs"] = [e for e in fd.epochs if e]
        text = serial_norm(serial.read_text(errors="replace")) if serial.exists() else ""
        d = parse(text, r.returncode)
        m = re.search(r"; accel ([a-z]+);", r.stdout + r.stderr)  # qemu-halt's HALTED line: kvm or tcg
        d["accel"] = m[1] if m else None
        d["others"] = others
        self.boots += 1
        print(f"JR-BOOT {name} {time.monotonic() - t0:.1f} s", flush=True)
        return d, stats

    def answers(self, d):
        return " / ".join(f"{k} {d['mounts'].get(k, {}).get('ans', 'none')}" for k in ("first", "second", "read-only"))

    # the judgments

    def refusal(self, row, cases, words=None):
        """Each (name, image, spec, reason) case refused for its reason: every mount EUCLEAN with an `ext2: refused:
        vdb` line, the first carrying the reason's words (REASONS; and `words` when given), no write request, the
        image byte for byte as it was, needs_recovery kept. A refusal for another reason is red."""
        why, notes = [], []
        for name, img, spec, reason in cases:
            if spec is not None:
                self.mkjournal(img, spec, name)
            before = sha(img)
            d, st = self.boot(name, img)
            bad = []
            for k in ("first", "second", "read-only"):
                got = d["mounts"].get(k, {}).get("ans")
                if got != "= -1 EUCLEAN":
                    bad.append(f"the {k} mount {got or 'not made'}")
            if not d["refused"]:
                bad.append("no 'ext2: refused: vdb' line")
            elif words and not any(re.search(words, l) for l in d["refused"]):
                bad.append(f"no '{words}' in the refusal: {d['refused'][0][:160]}")
            wrong = reason_wrong(d["refused"], reason)
            if wrong:
                bad.append(wrong)
            if st["writes"]:
                bad.append(f"{st['writes']} writes reached the disk")
            if sha(img) != before:
                bad.append("the image changed")
            if not Vol(img).recovering():
                bad.append("needs_recovery cleared")
            if not d["ended"] or d["panic"]:
                bad.append(d["panic"] or "the probe did not end")
            if bad:
                why.append(f"{name}: " + ", ".join(bad))
            else:
                notes.append(f"{name} {reason}: {d['refused'][0][len('ext2: refused: vdb: '):][:100]}")
        self.row(row, not why, "refused by name for its own reason with EUCLEAN at every mount, nothing written, "
                 "needs_recovery kept: "
                 + "; ".join(notes) + ("" if not why else " -- wrong: " + "; ".join(why)))

    def replayed(self, name, img, spec, homes):
        """img's log (spec) replayed by the mount: [] or what was wrong. The named home blocks as e2fsck -fy
        leaves them, e2fsck -fn clean, the log empty, needs_recovery cleared, every mount answering 0. Where the
        log held a transaction, the journal's next sequence as e2fsck's; where it was empty (s_start 0), the
        journal superblock byte for byte as it was: an empty log writes nothing to the journal, where e2fsck -fy
        moves s_sequence one past (notes/ext3-replay.md's amendment after the first red take)."""
        if spec is not None:
            self.mkjournal(img, spec, name)
        ref = self.reference(img, name)
        v0 = Vol(img)
        bs = v0.bs
        want = {b: block(ref, b, bs) for b in homes}
        jref = Vol(ref).jsb()
        empty = v0.jsb()["start"] == 0
        jsb_before = block(img, v0.jsb_at, bs)
        d, _st = self.boot(name, img)
        bad = []
        for k in ("first", "second", "read-only"):
            got = d["mounts"].get(k, {}).get("ans")
            if got != "= 0":
                bad.append(f"the {k} mount {got or 'not made'}")
        if d["refused"]:
            bad.append(d["refused"][0][:160])
        wrong = [b for b in homes if block(img, b, bs) != want[b]]
        if wrong:
            bad.append(f"{len(wrong)} of {len(homes)} blocks unlike e2fsck's (block {wrong[0]}: "
                       f"{block(img, wrong[0], bs)[:4].hex()}, e2fsck {want[wrong[0]][:4].hex()})")
        v = Vol(img)
        j = v.jsb()
        if j["start"] != 0:
            bad.append(f"the log not empty (s_start {j['start']})")
        if empty:
            if block(img, v.jsb_at, bs) != jsb_before:
                bad.append(f"the journal superblock written for an empty log (next sequence {j['seq']:#x}, "
                           f"e2fsck's {jref['seq']:#x})")
        elif j["seq"] != jref["seq"]:
            bad.append(f"the journal's next sequence {j['seq']:#x}, e2fsck's {jref['seq']:#x}")
        if v.recovering():
            bad.append("needs_recovery still set")
        frc = self.fsck_n(img, name)
        if frc != 0:
            bad.append(f"e2fsck -fn {frc}")
        if not d["ended"] or d["panic"]:
            bad.append(d["panic"] or "the probe did not end")
        self.witness(name, f"{self.answers(d)}; {d['recovered'] or 'no recovery line'}")
        return bad

    def replay_row(self, row, cases, what):
        why, notes = [], []
        for name, img, spec, homes in cases:
            bad = self.replayed(name, img, spec, homes)
            if bad:
                why.append(f"{name}: " + ", ".join(bad))
            else:
                notes.append(name)
        self.row(row, not why, f"{what} replayed as e2fsck -fy replays them, e2fsck -fn clean after, the log empty: "
                 + ", ".join(notes) + ("" if not why else " -- wrong: " + "; ".join(why)))

    # the rows

    def j4(self):
        base = self.volume("j4", 64 * MIB)
        b1, b2, b3 = self.free(base, 3, 4000)
        mx = Vol(base).jsb()["maxlen"]
        cases = {}
        for line in (ROOT / "tests/mpx6-journal.d/replays").read_text().splitlines():
            if line.startswith("#") or "|" not in line:
                continue
            name, spec = line.split("|", 1)
            spec = spec.replace("@B1", str(b1)).replace("@B2", str(b2)).replace("@B3", str(b3)).replace("@MAX2", str(mx - 2))
            cases[name] = [w.replace("_", " ") for w in spec.split()]
        for row, names in (("JP-valid", ("A", "B", "Bnf", "C", "C2", "D", "D2", "E", "H")),
                           ("JP-torn", ("F", "G", "I")), ("JP-empty", ("Z",))):
            self.replay_row(row, [(f"j4-{n}", self.copy(base, f"j4-{n}"), cases[n], (b1, b2, b3)) for n in names],
                            "J4's logs")

    def wraps(self):
        base = self.volume("wrap-base", 64 * MIB)  # not a case's name: a copy onto its own source unlinks it
        b1, b2, b3 = self.free(base, 3, 4000)
        start = "start 4294967294 1"
        self.replay_row("JP-wrap", [("wrap", self.copy(base, "wrap"), [
            start, "tx", f"write {b1} 01", "commit", "tx", f"write {b2} 02", "commit", "tx", f"write {b3} 03", "commit",
            "recover"], (b1, b2, b3))], "fffffffe, ffffffff and 00000000")
        self.replay_row("JP-wrap-revoke", [("wrap-revoke", self.copy(base, "wrap-revoke"), [
            start, "feature revoke", "tx", f"write {b1} 11", "commit", "tx", f"write {b2} 12", "commit", "tx",
            f"revoke {b1}", "commit", "recover"], (b1, b2))], "a block revoked past the wrap")

    def bad_logs(self):
        base = self.volume("bad", 64 * MIB)
        v = Vol(base)
        bs = v.bs
        b1, b2 = self.free(base, 2, 4000)
        pad = self.free(base, (bs - 44) // 8 + 1, 6000)  # with the crossing tag, (bs-44)//8+2 tags
        start = "start 1 1"

        def img(name):
            return self.copy(base, name)
        self.replay_row("JP-deleted", [("deleted", img("deleted"), [
            start, "tx", f"write {b1} a1", "tagflags 4", f"write {b2} a2", "commit", "recover"], (b1, b2))],
            "a DELETED tag")
        self.refusal("JP-flags-unknown", [("unknown", img("unknown"), [
            start, "tx", f"write {b1} a1", "tagflags 10", f"write {b2} a2", "commit", "recover"], "FLAG")])
        self.refusal("JP-flags-uuid-cross", [("uuid-cross", img("uuid-cross"), [
            start, "tx", *[f"write {x} c1" for x in pad], f"write {b1} c2", "crossing", "commit", "recover"], "CROSS")])
        # One tag and no LAST_TAG: the walk runs through the zero tail to the block's end, and only the end refuses it.
        # Two tags (the second SAME_UUID) leave the tail where a zero tag's UUID would run past the block: the UUID
        # bound refuses that log before its end does (notes/ext3-replay.md).
        self.refusal("JP-flags-no-last", [
            ("no-last-1", img("no-last-1"), [start, "tx", f"write {b1} a1", "nolast", "commit", "recover"], "NOLAST"),
            ("no-last-2", img("no-last-2"), [start, "tx", f"write {b1} a1", f"write {b2} a2", "nolast", "commit",
                                              "recover"], "CROSS")])
        self.refusal("JP-late-bad-tag", [("late", img("late"), [
            start, "tx", f"write {b1} a1", f"write {v.blocks + 7} a2", "commit", "recover"], "RANGE")])
        low = self.volume("range-low", 64 * MIB, bs=1024)
        self.refusal("JP-range-low", [("range-low", low, [start, "tx", "write 0 b0", "commit", "recover"], "RANGE")])
        if not self.ext4 and not v.inds:
            raise ToolError("the 4 MiB journal at 4 KiB has no indirect block")
        big = self.big_volume()
        g1 = self.free(big, 1, 40000)[0]
        own = [("self-log", img("self-log"), [start, "tx", f"write {b1} a1", "write journal:9 ee", "commit", "recover"],
                "SELF"),
               ("self-jsb", img("self-jsb"), [start, "tx", "write journal:0 ee", "commit", "recover"], "SELF")]
        if self.ext4:
            # the journal's extent tree block (the 262144-block journal's: the 4 MiB one is a single extent)
            own.append(("self-node", self.copy(big, "self-node"), [start, "tx", f"write {g1} a1", "write jnode:0 ee",
                                                                   "commit", "recover"], "SELF"))
        else:
            own += [("self-ind", img("self-ind"), [start, "tx", "write jind:0 ee", f"write {b1} a1", "commit",
                                                   "recover"], "SELF"),
                    ("self-ind-last", self.copy(big, "self-ind-last"), [start, "tx", f"write {g1} a1",
                                                                        "write jind:LAST ee", "commit", "recover"],
                     "SELF")]
        self.refusal("JP-self", own)
        self.refusal("JP-revoke-count", [
            (f"revoke-count-{n}", img(f"revoke-count-{n}"), [start, "feature revoke", "tx", f"write {b1} a1",
                                                             f"revoke {b2}", f"revcount {n}", "commit", "recover"],
             "REVBLOCK")
            for n in (15, 4100, 18)])
        ib0 = struct.unpack_from("<I", block(base, v.itable, bs), v.ino8 + 0x28)[0]
        self.refusal("JP-layout-logged", [
            ("layout-grow", img("layout-grow"), [start, "tx", f"patch 0 {1024 + 4} {le32(v.blocks + 4096)}", "commit",
                                                 "recover"], "LAYOUT"),
            ("layout-feature", img("layout-feature"), [start, "tx", f"patch 0 {1024 + 0x60} {le32(v.incompat | 0x80)}",
                                                       "commit", "recover"], "LAYOUT"),
            ("layout-bitmap", img("layout-bitmap"), [start, "tx", f"patch {v.first + 1} 0 {le32(v.bitmap + 1)}",
                                                     "commit", "recover"], "LAYOUT"),
            ("layout-inode8", img("layout-inode8"), [start, "tx", f"patch {v.itable} {v.ino8 + 0x28} {le32(ib0 + 1)}",
                                                     "commit", "recover"], "LAYOUT")])

    def big_volume(self):
        """The 4 KiB volume with a 262144-block journal (`-J size=1024`, about 265 runs, a double indirect map),
        made once: JP-self's `jind:LAST` (XJ-self's `jnode:0`) and JP-recover-time."""
        if self.big is None:
            self.big = self.volume("big4k", 4 * GIB, jmib=1024)
            if not self.ext4 and len(Vol(self.big).inds) < 2:
                raise ToolError("the 262144-block journal has no double indirect map")
            if self.ext4 and not Vol(self.big).nodes:
                raise ToolError("the 262144-block journal has no extent tree block (depth 0)")
        return self.big

    def tables(self):
        """Logs past the extent preflight's tables, replayed as e2fsck -fy."""
        base = self.volume("tables", 256 * MIB, jmib=64)
        start = "start 1 1"
        b1, b2, x = self.free(base, 3, 4000)
        self.replay_row("JP-revoke-many", [
            ("revoke-one", self.copy(base, "revoke-one"), [start, "feature revoke", "tx", f"write {b1} a1", "commit",
                                                           "tx", "revokes 20000 20201", f"write {b2} a2", "commit",
                                                           "recover"], (b1, b2)),
            ("revoke-three", self.copy(base, "revoke-three"), [start, "feature revoke", "tx", f"write {b1} a1", "commit",
                                                               *sum((["tx", f"revokes {20000 + 13334 * k} {n}", "commit"]
                                                                     for k, n in enumerate((13334, 13333, 13333))), []),
                                                               "tx", f"write {b2} a2", "commit", "recover"], (b1, b2))],
            "20,201 distinct revocations in one transaction, and 40,000 in three,")
        self.replay_row("JP-revoke-parts", [
            ("revoke-parts", self.copy(base, "revoke-parts"), [start, "feature revoke", "tx", f"write {x} 5a",
                                                               f"write {b1} a1", "commit", "tx", "revokes 20000 40000",
                                                               "commit", "tx", f"revoke {x}", "commit", "tx",
                                                               f"write {b2} a2", "commit", "recover"], (x, b1, b2))],
            "a log of more than 32,768 revocation records, a block tagged first and revoked two transactions later,")
        one_k = self.volume("big1k", GIB, bs=1024, jmib=256)
        k1, k2 = self.free(one_k, 2, 300000)
        self.replay_row("JP-big-journal-log", [("big-journal-log", one_k, [
            start, "tx", f"write {k1} b1", f"write {k2} b2", "commit", "recover"], (k1, k2))],
            "a committed log on the 262144-block journal at 1 KiB")
        copies = self.copy(base, "copies")
        # each copy the block as it is (its free count unchanged), so e2fsck -fn stays clean after the replay
        spec, gdb = copies_spec(copies)
        self.replay_row("JP-copies", [("copies", copies, spec, (gdb,))],
                        "3,000 transactions each logging the group descriptor block")
        wide = self.volume("layout-wide", (2 << 40) + 512 * MIB, jmib=64, extra=("-N", "4096"))
        wv = Vol(wide)
        per = wv.bs // 32
        groups = (wv.blocks - wv.first + 32767) // 32768
        last_gdb = wv.first + 1 + (groups - 1) // per
        if last_gdb - wv.first < 128:
            raise ToolError(f"the wide volume has {last_gdb - wv.first} descriptor blocks, not more than 128")
        same = block(wide, last_gdb, wv.bs)[12:14].hex()  # the copy as the block is
        self.replay_row("JP-layout-wide", [("layout-wide", wide, [
            start, "tx", f"patch {last_gdb} 12 {same}", "commit", "recover"], (last_gdb,))],
            f"a log copying descriptor block {last_gdb} of a volume past 2 TiB")

    def faults(self):
        base = self.volume("eio", 64 * MIB)
        v = Vol(base)
        b1, b2 = self.free(base, 2, 4000)
        self.mkjournal(base, ["start 1 1", "tx", f"write {b1} e1", f"write {b2} e2", "commit", "recover"], "eio")
        ref = self.reference(base, "eio")
        want = [block(ref, b, v.bs) for b in (b1, b2)]
        spb = v.bs // 512
        log1 = v.runs[0][1] + 1  # journal block 1, the descriptor
        # the control: through the flush-keeping disk, the FLUSH that makes the homes durable
        control = self.copy(base, "eio-control")
        _d, st = self.boot("eio-control", control, once=True)
        homes = {b1 * spb, b2 * spb}
        backing = next((k + 1 for k, e in enumerate(st["epochs"]) if any(s in homes for s, _ in e)), None)
        why, notes = [], []
        for kind, rule in (("read", sector_error_rule("read", log1 * spb)), ("write", sector_error_rule("write", b1 * spb)),
                           ("flush", flush_error_rule(backing) if backing and not st.get("fua_writes") else None)):
            name = f"eio-{kind}"
            img = self.copy(base, name)
            jsb_before = block(img, v.jsb_at, v.bs)
            if rule is None:
                why.append(f"{name}: the control's durable points do not name the FLUSH after the homes ({st})")
                continue
            cfg = self.out / (name + ".cfg")
            cfg.write_text(rule)
            d, _ = self.boot(name, img, once=True, cfg=cfg, counted=False)
            bad = []
            got = d["mounts"].get("first", {}).get("ans")
            if got != "= -1 EIO":
                bad.append(f"the mount {got or 'not made'}")
            if block(img, v.jsb_at, v.bs) != jsb_before:
                bad.append("the journal superblock changed")
            if not Vol(img).recovering():
                bad.append("needs_recovery cleared")
            d2, _ = self.boot(name + "-again", img)
            got2 = [block(img, b, v.bs) for b in (b1, b2)]
            frc = self.fsck_n(img, name)
            if d2["mounts"].get("first", {}).get("ans") != "= 0" or got2 != want or frc != 0:
                bad.append(f"the fault-free boot after: {self.answers(d2)}, blocks {' '.join(g[:4].hex() for g in got2)} "
                           f"(e2fsck's {' '.join(w[:4].hex() for w in want)}), e2fsck -fn {frc}")
            if bad:
                why.append(f"{name}: " + ", ".join(bad))
            else:
                notes.append(name)
        self.row("JP-EIO", not why, "each failure once, EIO with the log kept, then a fault-free boot replays as "
                 "e2fsck -fy: " + ", ".join(notes) + ("" if not why else " -- wrong: " + "; ".join(why)))
        img = self.volume("no-flush", 64 * MIB)
        b = self.free(img, 1, 4000)[0]
        self.mkjournal(img, ["start 1 1", "tx", f"write {b} f1", "commit", "recover"], "no-flush")
        before = sha(img)
        d, _ = self.boot("no-flush", img, wce=False, counted=False)
        got = d["mounts"].get("first", {}).get("ans")
        bad = [x for x, c in ((f"the mount {got}", got in (None, "= 0")), ("the image changed", sha(img) != before),
                              ("needs_recovery cleared", not Vol(img).recovering())) if c]
        if self.ext4:
            # XJ-no-flush asks for the barrier's own answer: the base's refusal (EINVAL, needs_recovery) is not it
            if got != "= -1 EIO":
                bad.append(f"the mount {got}, want = -1 EIO")
            wrong = reason_wrong(d["refused"], "BARRIER")
            if wrong:
                bad.append(wrong)
        self.row("JP-no-flush", not bad, f"a case disk without FLUSH: the mount {got}, the image as it was"
                 + ("" if not bad else " -- wrong: " + ", ".join(bad)))

    def cut_replay(self):
        base = self.volume("cut", 64 * MIB)
        v = Vol(base)
        homes = self.free(base, 8, 4000)
        spec = ["start 1 1"]
        for t in range(4):
            spec += ["tx", f"write {homes[2 * t]} {0x40 + t:02x}", f"write {homes[2 * t + 1]} {0x40 + t:02x}", "commit"]
        self.mkjournal(base, spec + ["recover"], "cut")
        ref = self.reference(base, "cut")
        want = {b: block(ref, b, v.bs) for b in homes}
        run_img = self.copy(base, "cut-run")
        d, st = self.boot("cut-run", run_img)
        bad = []
        if d["mounts"].get("first", {}).get("ans") != "= 0":
            bad.append(f"the replay through the flush-keeping disk: {self.answers(d)}")
        elif not st["epochs"]:
            bad.append("the replay made no durable point (nothing written home): no prefix to cut at")
        cur = self.copy(base, "cut-prefix")
        for k, epoch in enumerate(st["epochs"] if not bad else []):
            with open(cur, "r+b") as f:
                for sector, data in epoch:
                    f.seek(sector * 512)
                    f.write(data)
            pax = self.copy(cur, f"cut-{k}")
            pref = self.reference(pax, f"cut-{k}")
            dk, _ = self.boot(f"cut-{k}", pax, counted=False)
            for who, path in (("PAX", pax), ("e2fsck", pref)):
                wrong = [b for b in homes if block(path, b, v.bs) != want[b]]
                if wrong:
                    bad.append(f"prefix {k}: {who} leaves {len(wrong)} blocks unlike the committed transactions")
            if dk["mounts"].get("first", {}).get("ans") != "= 0":
                bad.append(f"prefix {k}: PAX's mount {dk['mounts'].get('first', {}).get('ans')}")
            pax.unlink()
            pref.unlink()
        self.row("JP-cut-replay", not bad, f"PAX's replay of 4 committed transactions cut at each of its "
                 f"{len(st['epochs'])} durable points ({ {k: st[k] for k in st if k != 'epochs'} }): the next replay, "
                 "by PAX and by e2fsck -fy, gives every block" + ("" if not bad else " -- wrong: " + "; ".join(bad[:6])))

    def errno(self):
        base = self.volume("errno", 64 * MIB)
        v = Vol(base)
        b1, b2 = self.free(base, 2, 4000)
        why, notes = [], []
        c7 = self.copy(base, "errno-117")
        self.mkjournal(c7, ["start 1 1", "tx", f"write {b1} a1", "nolast", "commit", "recover"], "errno-117")
        d, _ = self.boot("errno-117", c7)
        r_start = self.copy(base, "errno-22")
        self.mkjournal(r_start, ["start 1 1", "tx", f"write {b1} a1", "commit", "recover"], "errno-22")
        maxlen = Vol(r_start).jsb()["maxlen"]
        with open(r_start, "r+b") as f:  # s_start past the log
            f.seek(v.jsb_at * v.bs + 0x1C)
            f.write(struct.pack(">I", maxlen + 5))
        d22, _ = self.boot("errno-22", r_start)
        rd = self.copy(base, "errno-5")
        self.mkjournal(rd, ["start 1 1", "tx", f"write {b1} a1", "commit", "recover"], "errno-5")
        cfg = self.out / "errno-5.cfg"
        cfg.write_text(sector_error_rule("read", (v.runs[0][1] + 1) * (v.bs // 512)))
        d5, _ = self.boot("errno-5", rd, once=True, cfg=cfg, counted=False)
        for name, dd, want, reason in (("errno-117", d, "= -1 EUCLEAN", "NOLAST"),
                                       ("errno-22", d22, "= -1 EINVAL", "START"),
                                       ("errno-5", d5, "= -1 EIO", "IO")):
            got = dd["mounts"].get("first", {}).get("ans")
            wrong = reason_wrong(dd["refused"], reason)
            if got != want:
                why.append(f"{name}: the mount {got or 'not made'}, want {want}")
            elif wrong:
                why.append(f"{name}: {wrong}")
            else:
                notes.append(f"{name} {got} {reason}")
        self.row("JP-errno", not why, "mount(2) says what the kernel refused: " + "; ".join(notes)
                 + ("" if not why else " -- wrong: " + "; ".join(why)))

    def recover_time(self):
        big = self.copy(self.big_volume(), "recover-time")
        homes = self.free(big, RECOVER_TAGS, 100000)
        self.mkjournal(big, recover_spec(homes), "recover-time")
        ref = self.reference(big, "recover-time")
        bs = Vol(big).bs
        probe = homes[::997]
        want = {b: block(ref, b, bs) for b in probe}
        timed = os.environ.get("PAX_JR_TIME") == "1" and not self.ext4
        aa = os.environ.get("PAX_JR_RECOVER") == "aa" and not self.ext4
        fw = self.a.firmware
        if not timed and not aa:
            d, _ = self.boot("recover-time", big, counted=False)
            wrong = [b for b in probe if block(big, b, bs) != want[b]]
            us = d["mounts"].get("first", {}).get("us")
            why = f"the recovery mount took {us} µs, one boot: not judged (a paired take judges it, PAX_JR_TIME=1)"
            if wrong:
                why += f"; {len(wrong)} of {len(probe)} sampled blocks unlike e2fsck's"
            self.witness("recover-time", f"{self.answers(d)}; accel {d['accel']}; {why}")
            self.row("JP-recover-time", not wrong and d["mounts"].get("first", {}).get("ans") == "= 0",
                     f"{RECOVER_TAGS} tags replayed; {why}")
            return
        # The paired take (notes/ext3-replay.md, after r604v1): the base kernel and the head's, a warm-up boot of
        # each, then RECOVER_BOOTS of each in RECOVER_ORDER, each on a fresh copy of the logged image fsynced before
        # QEMU starts. With PAX_JR_RECOVER=aa both arms are the base kernel (an A/A take).
        if not (self.a.base_kernel and self.a.base_disk):
            self.row("JP-recover-time", False, "a paired take needs the base kernel and its jr disk (--base-kernel, "
                     "--base-disk; tests/mpx6-journal makes them from PAX_JR_BASE_SRC)")
            return
        arms = {"base": (self.a.base_kernel, self.a.base_disk),
                "head": (self.a.base_kernel, self.a.base_disk) if aa else (self.a.kernel, self.a.disk)}
        digest = {name: sha(kernel) for name, (kernel, _) in arms.items()}
        for name, (kernel, jr) in arms.items():
            print(f"JR-ARM {fw} {name} kernel {kernel} sha256 {digest[name]} disk {jr}"
                  + (" (an A/A take: the base kernel)" if aa and name == "head" else ""), flush=True)
        logged = big.with_name("recover-time.log.img")
        sparse_copy(big, logged)
        # every file the row made, fsynced now: no writeback of its own falls inside a timed window
        for f in (self.big, big, ref, logged):
            fsync_file(f)
        bad = []

        def one(name, arm):
            img = sparse_copy(logged, self.out / f"{name}.img")
            fsync_file(img)
            d, _ = self.boot(name, img, counted=False, sync=False, host=True, arm=arms[arm])
            us = d["mounts"].get("first", {}).get("us")
            ans = d["mounts"].get("first", {}).get("ans")
            wrong = [b for b in probe if block(img, b, bs) != want[b]]
            if ans != "= 0":
                bad.append(f"{name}: the recovery mount {ans or 'not made'}")
            if wrong:
                bad.append(f"{name}: {len(wrong)} of {len(probe)} sampled blocks unlike e2fsck's")
            if d["accel"] != "kvm":
                bad.append(f"{name}: ran under {d['accel']}, not KVM")
            ks = d["kernels"]
            self.witness("recover-time", f"{name}: {self.answers(d)}; accel {d['accel']}; kernel "
                         + (", ".join(f"{c} sha256 {s}" for c, s in sorted(set(ks), key=str)) or "no line")
                         + f"; {us} µs")
            img.unlink()
            return us, d["others"], [s for _, s in ks]

        sets = {"base": {"times": [], "others": [], "kernels": []}, "head": {"times": [], "others": [], "kernels": []}}
        for name in ("base", "head"):
            us, _, ks = one(f"recover-time-{name}-warm", name)
            if not ks or any(s != digest[name] for s in ks):
                bad.append(f"recover-time-{name}-warm: kernel {ks or 'no line'}, not its arm's {digest[name]}")
            print(f"JR-RECOVER {fw} {name} warm-up {us}", flush=True)
        for i in range(2 * RECOVER_BOOTS):
            name = "base" if RECOVER_ORDER[i % len(RECOVER_ORDER)] == "B" else "head"
            us, others, ks = one(f"recover-time-{name}-{len(sets[name]['times']) + 1}", name)
            sets[name]["times"].append(us)
            sets[name]["others"].append(others)
            sets[name]["kernels"].append(ks)
        for name in ("base", "head"):
            print(arm_line(fw, name, sets[name]["times"], sets[name]["others"]), flush=True)
        f = {name: figure(sets[name]["times"]) for name in sets}
        if f["base"] and f["head"]:
            print(f"JR-PAIR {fw} base median {f['base'][1]} head median {f['head'][1]} ratio "
                  f"{f['head'][1] / f['base'][1]:.4f}" + (" (an A/A take)" if aa else ""), flush=True)
        ok, why = judge_pair(sets["base"], sets["head"], digest["base"], digest["head"])
        if bad:
            ok, why = False, why + " -- wrong: " + "; ".join(bad)
        self.row("JP-recover-time", ok, ("an A/A take, the base kernel in both arms: " if aa else "")
                 + f"{RECOVER_TAGS} tags replayed in each of {2 + 2 * RECOVER_BOOTS} boots; {why}")

    # --- the ext4 mount's own rows (notes/ext4-recovery.md) ---------------------------------------------------------

    def reads(self):
        """JP-reads (#632, notes/replay-reads.md): the replay's own device reads on JP-copies' and JP-recover-time's
        logs, made again here on volumes made as theirs are. Each log walked in Python as the end scan walks it; the
        logged image booted (it recovers) and e2fsck -fy's replayed copy booted in the same probe (nothing to
        recover); the difference of their `block: vdb: <n> reads` lines at most the log walked once and
        READS_SLACK."""
        cases = []
        tb = self.volume("reads-copies", 256 * MIB, jmib=64)
        spec, _gdb = copies_spec(tb)
        cases.append(("copies", tb, spec))
        big = self.copy(self.big_volume(), "reads-recover-time")
        cases.append(("recover-time", big, recover_spec(self.free(big, RECOVER_TAGS, 100000))))
        why, notes = [], []
        for name, img, spec in cases:
            self.mkjournal(img, spec, "reads-" + name)
            shape = log_shape(img)
            ref = self.reference(img, "reads-" + name)
            da, _ = self.boot("reads-" + name, img)
            db, _ = self.boot("reads-" + name + "-replayed", ref)
            bad = []
            if da["mounts"].get("first", {}).get("ans") != "= 0" or not da["recovered"]:
                bad.append(f"the logged image's first mount {da['mounts'].get('first', {}).get('ans', 'not made')}, "
                           f"{da['recovered'] or 'no recovery line'}")
            if db["mounts"].get("first", {}).get("ans") != "= 0" or db["recovered"]:
                bad.append(f"the replayed copy's first mount {db['mounts'].get('first', {}).get('ans', 'not made')}"
                           + (f", {db['recovered']}" if db["recovered"] else ""))
            for k, dd in (("logged", da), ("replayed", db)):
                if not dd["ended"] or dd["panic"]:
                    bad.append(f"the {k} boot: " + (dd["panic"] or "the probe did not end"))
                if dd["reads"] is None:
                    bad.append(f"the {k} boot printed no `block: vdb: <n> reads` line")
            once, six = walk_once(shape), walked_six(shape)
            told = (f"{name}: {shape['ntx']} transactions, H {shape['h']} (+1 read {shape['h_once']}), D {shape['d']}, "
                    f"Rb {shape['rb']}, W {shape['w']}, T {shape['t']}")
            if not bad:
                r = da["reads"] - db["reads"]
                legacy = "" if self.ext4 else f", the legacy replay's {READS_LEGACY[name]}"
                told += (f"; the replay read {r} ({da['reads']} in the boot{legacy}; {db['reads']} with nothing to "
                         f"recover), {r / max(shape['ntx'], 1):.2f} a transaction; walked once {once}, "
                         f"k {r - once}; the six walks {six}")
                if r > once + READS_SLACK:
                    bad.append(f"the replay read {r}, past the log walked once ({once}) and {READS_SLACK}")
            self.witness("reads-" + name, told)
            if bad:
                why.append(f"{name}: " + ", ".join(bad))
            else:
                notes.append(told)
        self.row("JP-reads", not why, "the replay reads its log's blocks once (headers, revocation blocks a part, "
                 "watched copies, applied tags), the recovery's other reads inside the slack: " + "; ".join(notes)
                 + ("" if not why else " -- wrong: " + "; ".join(why)))

    def rodev(self):
        """XJ-rodev: a committed log on a case disk attached read-only. The witness that the disk is read-only to the
        kernel is kernel/block's own line for vdb; then every mount EROFS, refused by name, the image as it was."""
        img = self.volume("rodev", 64 * MIB)
        b = self.free(img, 1, 4000)[0]
        self.mkjournal(img, ["start 1 1", "tx", f"write {b} c1", "commit", "recover"], "rodev")
        before = sha(img)
        d, _ = self.boot("rodev", img, counted=False, rodev=True)
        bad = []
        if not d["rodev"]:
            bad.append("no `block: vdb: ... read-only` line: the kernel does not see the disk read-only")
        for k in ("first", "second", "read-only"):
            got = d["mounts"].get(k, {}).get("ans")
            if got != "= -1 EROFS":
                bad.append(f"the {k} mount {got or 'not made'}")
        wrong = reason_wrong(d["refused"], "ROFS")
        if wrong:
            bad.append(wrong)
        if sha(img) != before:
            bad.append("the image changed")
        if not Vol(img).recovering():
            bad.append("needs_recovery cleared")
        if not d["ended"] or d["panic"]:
            bad.append(d["panic"] or "the probe did not end")
        self.witness("rodev", f"{d['rodev'] or 'no read-only line'}; {self.answers(d)}; "
                     f"{d['refused'][0][:160] if d['refused'] else 'no refusal line'}")
        self.row("XJ-rodev", not bad, "a committed log on a disk the kernel reads as read-only: every mount EROFS, "
                 "refused by name before any write, the image as it was, needs_recovery kept"
                 + ("" if not bad else " -- wrong: " + "; ".join(bad)))

    def orphan(self):
        """XJ-orphan: a committed log and an orphan list: refused for the orphan list, before the recovery."""
        img = self.volume("orphan", 64 * MIB)
        v = Vol(img)
        b = self.free(img, 1, 4000)[0]
        self.mkjournal(img, ["start 1 1", "tx", f"write {b} c2", "commit", "recover"], "orphan")
        with open(img, "r+b") as f:  # s_last_orphan
            f.seek(1024 + 0xE8)
            f.write(struct.pack("<I", 12))
        before = sha(img)
        jsb_before = block(img, v.jsb_at, v.bs)
        d, st = self.boot("orphan", img)
        bad = []
        for k in ("first", "second", "read-only"):
            got = d["mounts"].get(k, {}).get("ans")
            if got != "= -1 EINVAL":
                bad.append(f"the {k} mount {got or 'not made'}")
        wrong = reason_wrong(d["refused"], "ORPHAN")
        if wrong:
            bad.append(wrong)
        if st["writes"]:
            bad.append(f"{st['writes']} writes reached the disk")
        if sha(img) != before or block(img, v.jsb_at, v.bs) != jsb_before:
            bad.append("the image changed")
        if not Vol(img).recovering():
            bad.append("needs_recovery cleared")
        if not d["ended"] or d["panic"]:
            bad.append(d["panic"] or "the probe did not end")
        self.witness("orphan", f"{self.answers(d)}; {d['refused'][0][:160] if d['refused'] else 'no refusal line'}")
        self.row("XJ-orphan", not bad, "a committed log and an orphan list: refused for the orphan list at every "
                 "mount, EINVAL, nothing written, the log kept" + ("" if not bad else " -- wrong: " + "; ".join(bad)))

    GROUPS = (("j4", ("JP-valid", "JP-torn", "JP-empty")), ("wraps", ("JP-wrap", "JP-wrap-revoke")),
              ("bad_logs", ("JP-deleted", "JP-flags-unknown", "JP-flags-uuid-cross", "JP-flags-no-last",
                            "JP-late-bad-tag", "JP-range-low", "JP-self", "JP-revoke-count", "JP-layout-logged")),
              ("tables", ("JP-revoke-many", "JP-revoke-parts", "JP-big-journal-log", "JP-copies", "JP-layout-wide")),
              ("faults", ("JP-EIO", "JP-no-flush")), ("cut_replay", ("JP-cut-replay",)), ("errno", ("JP-errno",)),
              ("recover_time", ("JP-recover-time",)), ("reads", ("JP-reads",)), ("rodev", ("XJ-rodev",)),
              ("orphan", ("XJ-orphan",)))
    EXT4_ONLY = ("rodev", "orphan")

    def main(self):
        want = set(os.environ.get("PAX_JR_ROWS", "").split())
        for method, rows in self.GROUPS:
            if method in self.EXT4_ONLY and not self.ext4:
                continue
            if not want or want & set(map(self.rn, rows)):
                t0 = time.monotonic()
                self.t_row, self.boots = t0, 0
                getattr(self, method)()
                print(f"JR-GROUP {method} {time.monotonic() - t0:.1f} s", flush=True)
        return 1 if self.failed else 0


# --- selftest -----------------------------------------------------------------------------------------------------

def selftest(out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    bad = 0

    def say(step, ok, text):
        nonlocal bad
        print(f"SELFTEST {step} {'ok' if ok else 'RED'} {text}", flush=True)
        bad += 0 if ok else 1

    # The paired judge on made-up arms (after r604v1). Fifteen boots an arm; `tight` is µs over the minimum, its
    # median 10 over (1% at 1000). B and H stand for the two arms' kernel digests.
    B, H = "b" * 64, "e" * 64
    tight = [0, 2, 3, 5, 6, 8, 9, 10, 11, 12, 14, 15, 17, 18, 20]

    def arm(lo, offs=tight, others=None, kernels=None, k=B):
        return {"times": [None if o is None else lo + o for o in offs],
                "others": others if others is not None else [2.0] * len(offs),
                "kernels": kernels if kernels is not None else [[k, k]] * len(offs)}
    base = arm(1000)
    for name, b, h, wb, wh, want in (
            ("pair-inside", base, arm(1040, k=H), B, H, True),  # median 1050 over 1010: 1.0396
            ("pair-at-10%", arm(990), arm(1090, k=H), B, H, True),  # 1100 over 1000: 1.10 itself holds
            ("pair-past-10%", arm(990), arm(1091, k=H), B, H, False),  # 1101 over 1000: 1.101
            ("pair-faster", base, arm(800, k=H), B, H, True),
            ("pair-aa", base, arm(1003), B, B, True),
            ("pair-base-noisy", arm(1000, offs=[0] + [80 + t for t in tight[1:]]), arm(1040, k=H), B, H, False),
            ("pair-head-noisy", base, arm(1040, offs=[0] + [80 + t for t in tight[1:]], k=H), B, H, False),
            ("pair-no-time", base, arm(1040, offs=tight[:-1] + [None], k=H), B, H, False),
            ("pair-head-short", base, arm(1040, offs=tight[:-1], k=H), B, H, False),
            ("pair-busy-pool", base, arm(1040, others=[30.0] * 15, k=H), B, H, False),
            ("pair-pool-unknown", arm(1000, others=[2.0] * 14 + [None]), arm(1040, k=H), B, H, False),
            ("pair-base-on-head-kernel", arm(1000, kernels=[[B, B]] * 7 + [[H, H]] + [[B, B]] * 7), arm(1040, k=H),
             B, H, False),
            ("pair-head-on-base-kernel", base, arm(1040, kernels=[[H, H]] * 14 + [[H, B]]), B, H, False),
            ("pair-no-kernel-line", base, arm(1040, kernels=[[H, H]] * 3 + [[]] + [[H, H]] * 11), B, H, False),
            ("pair-kernel-none", base, arm(1040, kernels=[[H, H]] * 14 + [[None, None]]), B, H, False)):
        got, why = judge_pair(b, h, wb, wh)
        say(f"judge-{name}", got is want, f"{got} ({why})")
    # a refusal's reason, as the refusal rows judge it
    head = "ext2: refused: vdb: the journal's log: "
    cross = head + "a tag's UUID runs past its descriptor block, after tags 0xa9 (log block 1)"
    nolast = head + "a descriptor's tags end with no LAST_TAG, after tags 0xa9 (log block 1)"
    for name, refused, reason, want in (("reason-nolast", [nolast], "NOLAST", None),
                                        ("reason-cross-not-nolast", [cross], "NOLAST",
                                         "refused for CROSS, not NOLAST"),
                                        ("reason-none", [], "NOLAST", "no refusal line, want NOLAST"),
                                        ("reason-unnamed", ["ext2: refused: vdb: something else 0x1"], "SELF",
                                         "refused for an unnamed reason, not SELF")):
        got = reason_wrong(refused, reason)
        say(name, got == want if want is None else (got or "").startswith(want), f"{got}")
    # an arm's JR-RECOVER line, as the rig's judge reads it
    say("arm-line", arm_line("bios", "base", base["times"], base["others"]).startswith(
        "JR-RECOVER bios base min 1000 median 1010 max 1020 spread 1.0% usable yes others_busy 2.0% of [1000,"),
        arm_line("bios", "base", base["times"], base["others"])[:120])
    k = parse("kernel: 8b2d8f75d3d6515fd8a2dfa6cda83bea30b90dfb sha256 " + "ab" * 32 + ", 4206168 bytes\n"
              "boot: 12 ms from the kernel's entry to its first program\n"
              "kernel: unknown sha256 none (no executable file response)\n", 0)["kernels"]
    say("parse-kernel", k == [("8b2d8f75d3d6515fd8a2dfa6cda83bea30b90dfb", "ab" * 32), ("unknown", None)], f"{k}")
    d = parse("replay: begin\nreplay: tsc 2000 per 1 us\n"
              "replay: first mount(/dev/vdb, /mnt, ext3, 0x0) = -1 EUCLEAN us 3 tsc 4000\n"
              "ext2: refused: vdb: a descriptor without LAST_TAG\n"
              "replay: second mount(/dev/vdb, /mnt, ext3, 0x0) = -1 EUCLEAN us 2 tsc 2000\n"
              "replay: read-only mount(/dev/vdb, /mnt, ext3, 0x1) = -1 EUCLEAN us 2 tsc 2000\nreplay: end\n", 0)
    say("parse", d["mounts"].get("first", {}).get("ans") == "= -1 EUCLEAN" and d["mounts"]["first"]["us"] == 2
        and d["mounts"]["read-only"]["flags"] == 1 and len(d["refused"]) == 1 and d["ended"],
        f"{d['mounts']} refused={d['refused']}")
    d = parse("block: vdb: 131072 sectors (67108864 bytes), 254:16, read-only, flush\nreplay: begin\n"
              "replay: first mount(/dev/vdb, /mnt, ext4, 0x0) = -1 EROFS us 3 tsc 0\n"
              "ext2: refused: vdb: the journal needs recovery and the disk is read-only (VIRTIO_BLK_F_RO), -EROFS\n"
              "replay: end\n", 0)
    say("parse-ext4", d["mounts"].get("first", {}).get("ans") == "= -1 EROFS" and d["rodev"]
        and reason_wrong(d["refused"], "ROFS") is None, f"{d['mounts']} rodev={d['rodev']} refused={d['refused']}")
    d = parse("block: vdb: 131072 sectors (67108864 bytes), 254:16, rw, flush\n"
              "block: vdb: 45074 reads (360592 sectors), 6002 writes (48016 sectors), 3 flushes, 0 errors, 0 refused\n", 0)
    say("parse-reads", d["reads"] == 45074, f"reads={d['reads']}")
    say("parse-rw-disk", d["rodev"] is None, f"rodev={d['rodev']}")
    # every external command the rows use, on a small volume
    try:
        img = out / "st.img"
        with img.open("wb") as f:
            f.truncate(64 * MIB)
        run(["mke2fs", "-q", "-F", "-t", "ext3", "-b", "4096", "-J", "size=4", "-E", "lazy_journal_init=1,nodiscard",
             "-L", "jr", "-U", str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-jr:selftest")), img],
            env={**os.environ, "E2FSPROGS_FAKE_TIME": EPOCH})
        v = Vol(img)
        say("mke2fs", v.bs == 4096 and v.runs and v.inds, f"bs {v.bs}, runs {len(v.runs)}, indirect blocks {v.inds}")
        out_ffb = run(["debugfs", "-R", "ffb 2 4000", img])
        m = re.search(r"Free blocks found: ([0-9 ]+)", out_ffb)
        b1, b2 = [int(x) for x in m[1].split()][:2]
        spec = out / "st.spec"
        spec.write_text(f"start 1 1\ntx\nwrite {b1} a1\nwrite jind:0 ee\nwrite {b2} a2\ncommit\nrecover\n")
        run(["python3", "-I", MK, img, spec])
        dump = run(["python3", "-I", MK, img, "--dump"])
        say("mkjournal", f"{v.inds[0]}" in dump and Vol(img).recovering(), dump.strip().splitlines()[-1][:160])
        shape = log_shape(img)
        say("log-shape", shape == {"h_once": 3, "h": 2, "d": 1, "rb": 0, "records": 0, "ntx": 1, "t": 3, "w": 0}
            and walk_once(shape) == 6 and walked_six(shape) == 17, f"{shape}, once {walk_once(shape)}, "
            f"six {walked_six(shape)}")
        rv = out / "st-rv.img"
        sparse_copy(img, rv)
        gdb = Vol(rv).first + 1
        (out / "st-rv.spec").write_text(f"start 1 1\nfeature revoke\ntx\nwrite {b1} a1\nwrite {gdb} 00\ncommit\ntx\n"
                                        f"revoke {b1}\ncommit\nrecover\n")
        run(["python3", "-I", MK, rv, out / "st-rv.spec"])
        shape = log_shape(rv)
        say("log-shape-revoked", shape == {"h_once": 5, "h": 4, "d": 1, "rb": 1, "records": 1, "ntx": 2, "t": 1, "w": 1},
            f"{shape}: a tag revoked by the next transaction, the group descriptor block's watched")
        ref = sparse_copy(img, out / "st.ref.img")
        r = process(["e2fsck", "-fy", ref], capture_output=True, text=True)
        say("e2fsck", r.returncode in (0, 1, 2, 4, 8) and block(ref, b1, 4096)[:1] == b"\xa1",
            f"e2fsck -fy exit {r.returncode}, block {b1} {block(ref, b1, 4096)[:2].hex()}")
        x4 = out / "st4.img"
        with x4.open("wb") as f:
            f.truncate(64 * MIB)
        run(["mke2fs", "-q", "-F", "-t", "ext4", "-I", "256", "-O", PROFILE, "-b", "4096", "-J", "size=4", "-E",
             "lazy_journal_init=1,nodiscard", "-L", "jr", "-U", str(uuid.uuid5(uuid.NAMESPACE_URL, "pax-jr:st4")), x4],
            env={**os.environ, "E2FSPROGS_FAKE_TIME": EPOCH})
        v4 = Vol(x4)
        say("mke2fs-ext4", v4.incompat == 0x42 and v4.runs and not v4.inds,
            f"incompat {v4.incompat:#x} (want 0x42: filetype, extent), runs {v4.runs}, indirect blocks {v4.inds}")
    except (ToolError, OSError, AttributeError, TypeError) as e:
        say("tools", False, str(e)[:300])
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--kernel", type=Path)
    p.add_argument("--disk", type=Path)
    p.add_argument("--disk-once", type=Path)
    p.add_argument("--base-kernel", type=Path, help="JP-recover-time's paired take: the base's kmain_console")
    p.add_argument("--base-disk", type=Path, help="the jr disk carrying the base's kmain_console")
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("--fstype", choices=("ext3", "ext4"), default="ext3",
                   help="ext4: the XJ rows, through the ext4 mount's recovery")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("out", type=Path)
    a = p.parse_args()
    if a.selftest:
        return selftest(a.out)
    if not (a.kernel and a.disk and a.disk_once):
        p.error("--kernel, --disk and --disk-once are needed for the rows")
    if a.fstype == "ext4" and (a.base_kernel or a.base_disk):
        p.error("--base-kernel and --base-disk are JP-recover-time's paired take: ext3 alone")
    try:
        return Rows(a).main()
    except ToolError as e:
        print(f"FAIL JR-tool {a.firmware}: {str(e)[:2000]}", flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
