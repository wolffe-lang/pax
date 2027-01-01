#!/usr/bin/env python3
"""rows.py's own proof for pax#957's host-fault rule and its witness: synthetic klock2 and klockhold takes (canned
serial texts, no QEMU, no disk) judged by the real `Suite.klock` and `Suite.klockhold`, each case with the lines it
must print and the number of takes it must ask for.

A row that counts waits under the kernel lock (IO-, SYNC-, META-, FLUSHER-, RAW-UNDER-KLOCK, LARGE-READ, LARGE-PREAD)
is judged only on a take whose window had no off-lock budget run out (churn's `klock-late` lines, their `budget-out`
count: a call that waited off the lock for a disk as long as it may, then went on to wait under it). Otherwise it is
HOST-FAULT, neither PASS nor FAIL, and the boot is taken again; after 5 takes it is HOST-UNSOUND, a failure. A
request's length alone never voids a window: it is reported. The numbers are the rule's own, frozen here apart from
rows.py's constants. Each budget is also counted where it was spent (a call's start, the journal boundary, a call's
end, the flusher's turn, a fault, an exec copy), beside what the disks owed at the spends and the last spend's call:
a window whose sites do not add up to its budgets FAILs, one without them FAILs, and every HOST-FAULT line names
them. The last case checks that kernel/procfs prints each pair the judge reads.

The witness, FLUSH-HOLD-klockhold, is an expected-red row tied to pax#957 (tests/expected-red.py's table), each
FLUSH held 1,000 ms (over the off-lock budget on any host whose TSC runs above 1.024 GHz). Red as predicted (at least
2 FLUSHes awaited under the lock, 2 of the waits in victim's drain, 1,000,000 us under the lock): XRED, not a failure
of the suite. It FAILs when green (the issue may be fixed: the row must change), when the hold was not in effect
(fewer than 2 FLUSHes held), when the hold kernel states another hold than the row's (or none: its line names the
kernel's own) or when it is red short of its prediction.

  python3 -I -B tests/mpx6-ext2-cache.d/rows-selftest.py
"""
import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_KEY, TAKES = "budget-out", 5
HOLD_MS = 1000  # the witness's hold, frozen from the measured off-lock budget (284 ms at 3.61 GHz)
COVERED = ("IO-UNDER-KLOCK-klock2", "SYNC-UNDER-KLOCK-klock2", "META-UNDER-KLOCK-klock2", "FLUSHER-UNDER-KLOCK-klock2",
           "RAW-UNDER-KLOCK-klock2", "LARGE-READ-klock2", "LARGE-PREAD-klock2")
# each covered row's window: the phase before it and its own
WINDOW = {"IO-UNDER-KLOCK-klock2": "write", "SYNC-UNDER-KLOCK-klock2": "sync", "META-UNDER-KLOCK-klock2": "meta",
          "FLUSHER-UNDER-KLOCK-klock2": "flusher", "RAW-UNDER-KLOCK-klock2": "raw", "LARGE-READ-klock2": "read",
          "LARGE-PREAD-klock2": "pread"}
PHASES = ("start", "write", "small1", "exec1", "small2", "exec2", "sync0", "fsync", "fdatasync", "syncfs", "sync",
          "meta0", "made", "meta", "flusher0", "flusher", "raw0", "raw", "read0", "read", "pread0", "pread")
LATE_KEYS = ("seen", "over-16ms", "over-64ms", "over-256ms", "over-1024ms", "late", "under-us", "longest-us",
             "budget-out")
# pax#957: where each budget was spent (one count a site), what the disks owed at the spends (summed), and the last
# spend's call (its number + 1), as kernel/procfs prints them after budget-out
SITE_KEYS = ("bo-call", "bo-boundary", "bo-end", "bo-flusher", "bo-fault", "bo-exec")
OWED_KEYS = ("bo-aioq", "bo-chain", "bo-dirty")
LAST_KEY = "bo-nr"
# the chain requests whose entries were of more than one origin: sent to a disk, and awaited holding the kernel lock
# (kernel/block's `mixed_counts`); and the requests that carried a file's data awaited behind a synchronous request of
# another origin, filed under its origin (`behind_data`, #966). The write-through row reports them for its window and
# decides nothing by them.
MIXED_KEYS = ("mixed-sent", "mixed-under", "behind-data")
# the call ends' (P2) spent budgets whose wait under the lock did and did not wait for a file's data
P2_KEYS = ("bo-p2-data", "bo-p2-nondata")


def load_expected_red():
    path = HERE.parent / "expected-red.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("expected_red", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_rows():
    spec = importlib.util.spec_from_file_location("ext2_cache_rows", HERE / "rows.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def take(rows, over=(), late_only=(), data_wait=(), no_late=False, out=(), no_out=False, site=None, no_sites=False,
         uncounted=()):
    """One klock2 take's serial text. `over`: the windows (by their closing phase) where one request took 100 ms (the
    64 ms bucket and below reached); `late_only`: windows with 500 ends first seen by a pump, none timed; `data_wait`:
    windows where a file's data was awaited under the lock; `out`: windows where a call's off-lock budget ran out
    (counted at its site: `site` {window: key}, bo-call by default, a write's); `uncounted`: windows where a budget
    ran out that no site counted; `no_late`: no klock-late lines at all; `no_out`: klock-late lines without the
    budget-out pair (an older kernel); `no_sites`: klock-late lines without the sites, what was owed and the last call
    (a kernel before them)."""
    lines = []
    under = off = 0
    data = 0
    ur = 0
    lat = dict.fromkeys(LATE_KEYS + SITE_KEYS + OWED_KEYS + (LAST_KEY,), 0)
    reads = {"start": 5, "write": 8, "small1": 9, "exec1": 20, "small2": 10, "exec2": 20}
    hold_last = {"small1": 1, "exec1": 1, "small2": 1, "exec2": 1}
    for ph in PHASES:
        if ph != "start":
            off += 522 if ph == "write" else 20
            ur += 1  # a metadata read under the lock in every window: allowed
            under += 1
            lat["seen"] += 40
            lat["under-us"] += 150
        if ph in data_wait:
            data += 1
            under += 1
        if ph in over:
            for k in ("over-16ms", "over-64ms"):
                lat[k] += 1
            lat["seen"] += 1
            lat["longest-us"] = max(lat["longest-us"], 100000)
        if ph in late_only:
            lat["late"] += 500
        if ph in out:
            lat["budget-out"] += 1
            k = (site or {}).get(ph, "bo-call")
            lat[k] += 1
            lat["bo-aioq"] += 3
            lat["bo-chain"] += 700
            lat["bo-dirty"] += 40
            lat[LAST_KEY] = 2 if k == "bo-call" else 0  # write(2), number 1
        if ph in uncounted:
            lat["budget-out"] += 1
        disk0 = reads.get(ph, 20 if ph not in ("start", "write", "small1", "small2") else 10)
        lines.append(f"klock: {ph} under-klock {under} under-klock-data {data} off-klock {off} exec-hold-max 1 "
                     f"exec-hold-last {hold_last.get(ph, 1)} exec-copy-last 1 disk0-reads {disk0}")
        lines.append(f"klock-under: {ph} data {data} meta-read {ur} meta-write 0 journal 0 flush 0 raw 0 other 0 usb 0")
        if not no_late:
            keys = [k for k in LATE_KEYS if not (no_out and k == "budget-out")]
            keys += [] if no_sites else list(SITE_KEYS + OWED_KEYS + (LAST_KEY,))
            lines.append(f"klock-late: {ph} " + " ".join(f"{k} {lat[k]}" for k in keys))
        if ph == "write":
            lines.append("klock: wrote 2 x 32 MiB in 130 ms")
        if ph in ("small1", "small2", "exec1", "exec2"):
            k = ph[-1]
            lines.append(f"klock: {'small' if ph.startswith('small') else 'exec'} {k} status 0 in 10 ms")
        if ph == "raw":
            lines.append("klock: raw wrote 4195304 bytes, read them back, 0 pieces differ")
        if ph in ("read", "pread"):
            at = rows.LARGE_AT[ph]
            end = 19 if ph == "pread" else at + rows.LARGE_SIZE
            lines.append(f"klock: large {ph} count {rows.LARGE_SIZE} offset {end} adler {CHECKS[ph]}")
    lines.append("klock: coherent fork cow truncate busy=1")
    lines.append("klock: end")
    lines.append("PAX: init /bin/churn ended with status 0; nothing left to run")
    return "\n".join(lines) + "\n"


CHECKS = {"read": "0badc0de", "pread": "0ddba11c"}


def hold_take(flush=14, victim=20, under_us=11900000, held=15, meta_write=14, data=3, hold_ms=HOLD_MS):
    """One klockhold take's serial text: the writer's window from hold0 to hold with those waits under the lock (the
    defaults are a measured boot's, 1,000 ms holds); `hold_ms` the hold the kernel states on its line, None none."""
    hm = "" if hold_ms is None else f" hold-ms {hold_ms}"
    du = 5 + flush + meta_write + data
    return "\n".join([
        "klock: hold0 under-klock 10 under-klock-data 0 off-klock 100 exec-hold-max 0 exec-hold-last 0 exec-copy-last 0 "
        "disk0-reads 30",
        "klock-under: hold0 data 0 meta-read 5 meta-write 0 journal 0 flush 0 raw 0 other 0 usb 0",
        "klock-late: hold0 seen 50 over-16ms 0 over-64ms 0 over-256ms 0 over-1024ms 0 late 3 under-us 200 "
        f"longest-us 900 held 0 victim 0{hm} budget-out 0",
        "hold: wrote 400 MiB in 100 files in 12010 ms",
        f"klock: hold under-klock {10 + du} under-klock-data {data} off-klock 3100 exec-hold-max 0 exec-hold-last 0 "
        "exec-copy-last 0 disk0-reads 30",
        f"klock-under: hold data {data} meta-read 10 meta-write {meta_write} journal 0 flush {flush} raw 0 other 0 usb 0",
        f"klock-late: hold seen 3000 over-16ms {flush} over-64ms {flush} over-256ms 0 over-1024ms 0 late 40 "
        f"under-us {200 + under_us} longest-us 1000279 held {held} victim {victim}{hm} budget-out 4",
        "hold: end",
        "PAX: init /bin/churn ended with status 0; nothing left to run"]) + "\n"


# The counts' runs (FETCH-PREAD, FETCH-FSTAT, FETCH-STATX): the calls each counting boot makes, and the lookups a pair
# of boots may differ by on their own, outside the counted calls. Each boot makes 57 to 78 outside its loop in the
# hosted runs, the same in both of a pair, so 100 is more than all of one boot's own.
COUNT_N = 10000
DRIFT = 100


def fetch_take(n, hits, different=0, books=True):
    """A canned boot of `churn fetch FILE n`: its probe lines, init's end, the halt, and the books with `hits`."""
    text = f"fetch: {n} reads of 128 bytes, {different} different in 40 ms\nfetch: end\n"
    text += "PAX: init /bin/churn ended with status 0; nothing left to run\n"
    if books:
        text += (f"block: vda: 120 reads (960 sectors), 3 writes (24 sectors), 0 flushes, 0 errors, 0 refused; cache 512 "
                 f"buffers, {hits} hits, 120 misses, 0 taken back, 0 fresh, 0 written again while dirty, 0 dirty, "
                 f"policy write-back\n")
    return text + "halt\n"


READCOH_SIZE = (("first", 128), ("extend", 100), ("shrink", 0), ("before-end", 128), ("grow", 128))
READCOH_ATIME = (("after-write", 1), ("second-read", 0), ("set-ahead", 0), ("set-behind", 1), ("ctime-due", 1))


def readcoh_take(size_bad=(), atime=None, end=True):
    """A canned boot of `churn readcoh DIR`: each size leg ok but those in `size_bad`, each access-time leg as it should
    move but where `atime` says otherwise ({leg: moved}), init's end, the halt and the books."""
    atime = atime or {}
    text = "".join(f"readcoh: size {leg} got {got} ok {0 if leg in size_bad else 1}\n" for leg, got in READCOH_SIZE)
    text += "".join(f"readcoh: atime {leg} moved {atime.get(leg, want)}\n" for leg, want in READCOH_ATIME)
    if end:
        text += "readcoh: end\n"
    text += "PAX: init /bin/churn ended with status 0; nothing left to run\n"
    text += ("block: vda: 120 reads (960 sectors), 3 writes (24 sectors), 0 flushes, 0 errors, 0 refused; cache 512 "
             "buffers, 9000 hits, 120 misses, 0 taken back, 0 fresh, 0 written again while dirty, 0 dirty, "
             "policy write-back\n")
    return text + "halt\n"


def readro_take(due=1000, ahead=1000, moved=0, remount=(1, 0, 0), end=True):
    """A canned boot of `churn readro /mnt`: the reads answered before the lock for each file, whether the due file's
    access time moved while read-only, the three legs after the remount, init's end, the halt and the books."""
    text = f"readro: due answered {due} of 1000 moved {moved}\nreadro: ahead answered {ahead} of 1000 moved 0\n"
    text += "".join(f"readro: remount {leg} moved {m}\n" for leg, m in zip(("due", "second", "ahead"), remount))
    if end:
        text += "readro: end\n"
    return text + "".join(readcoh_take().splitlines(True)[len(READCOH_SIZE) + len(READCOH_ATIME) + 1:])


CENSUS_CALLS = ("set_size", "truncate", "zero_range", "touch", "set_times")


def check_size_census():
    """SIZE-CENSUS: every call that changes a volume inode's size or times is in kernel/tree, and each is followed in
    its own function by `vwords(` (the tree node's size and relatime words read again from the inode), so a read that
    takes them from the node never sees them stale; and the one remount is followed by `vforget(`. 1 when it holds."""
    kern = HERE.parents[1] / "kernel"
    pat = re.compile(r"\bvolume\.(" + "|".join(CENSUS_CALLS) + r")\(")
    outside = []
    for f in sorted(kern.rglob("*.lu")):
        if f.parent.name in ("tree", "volume"):
            continue
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if pat.search(line) and not line.lstrip().startswith("//"):
                outside.append(f"{f.relative_to(kern)}:{n}")
    src = (kern / "tree/tree.lu").read_text().splitlines()
    starts = [i for i, l in enumerate(src) if re.match(r"(pub )?fn \w+", l)] + [len(src)]
    missing, sites = [], 0
    for a, b in zip(starts, starts[1:]):
        body = src[a:b]
        name = re.match(r"(?:pub )?fn (\w+)", src[a]).group(1)
        calls = [i for i, l in enumerate(body) if pat.search(l) and not l.lstrip().startswith("//")]
        sites += len(calls)
        missing += [f"{name} (line {a + i + 1})" for i in calls if not any("vwords(" in l for l in body[i + 1:])]
    # pax#1174: a remount changes whether a file's access time can be due, so every one is followed by `vforget(`
    code = [l for l in src if not l.lstrip().startswith("//")]
    mounts = [i for i, l in enumerate(code) if re.search(r"\bvolume\.remount\(", l)]
    missing += ["volume.remount (no vforget)" for i in mounts if not any("vforget(" in l for l in code[i + 1:i + 3])]
    ok = sites > 0 and len(mounts) == 1 and not missing and not outside
    print(("PASS" if ok else "FAIL") + f" ROWS-SELFTEST SIZE-CENSUS {sites} calls in kernel/tree change a volume "
          "file's size or times; " + ("each followed by vwords" if not missing else
                                       f"{len(missing)} not followed by vwords: " + ", ".join(missing[:6]) +
                                       (" ..." if len(missing) > 6 else ""))
          + (f"; outside kernel/tree: {', '.join(outside)}" if outside else ""))
    return int(ok)


FF_INO, FF_BLK = 12345, 300  # the canned file's inode and its table block
FF_GOOD = "fails from now (its buffer given back clean)"


def fault_take(second=(128, 0, 1), third=(-1, 5), said=((FF_INO, FF_BLK, FF_GOOD),), faults=(FF_BLK,)):
    """A canned boot of `churn fetchfault FILE` under the fetch-fault build: the build's lines (`said`), ext2's fault
    lines (a block each), the probe's answers, init's end, the books and the halt."""
    text = "".join(f"fetchfault: inode {i} block {b} {t}\n" for i, b, t in said)
    text += "".join(f"ext2: vda: an I/O error reading block {b} (said once; the books count every one)\n" for b in faults)
    text += (f"fetchfault: first 128, second {second[0]} errno {second[1]} same {second[2]}, third {third[0]} errno "
             f"{third[1]}\nfetchfault: end\nPAX: init /bin/churn ended with status 0; nothing left to run\n")
    text += ("block: vda: 120 reads (960 sectors), 3 writes (24 sectors), 0 flushes, 0 errors, 0 refused; cache 512 "
             "buffers, 9000 hits, 120 misses, 0 taken back, 0 fresh, 0 written again while dirty, 0 dirty, policy "
             "write-back\n")
    return text + "halt\n"


FS_SET = ((1600000000, 111111111), (1650000000, 222222222))  # the two times the probe sets
FS_CTIME, FS_CRTIME = (1700000123, 456000000), (1700000000, 0)
DEBUGFS = {"text": ""}  # the canned debugfs `stat` a fetchstat case's Suite reads (Canned.debugfs_stat)


def fs_line(call, t=None, size=4096, blocks=8, btime=FS_CRTIME):
    """The probe's field line for `call` (fstat or statx), times `t` (atime, mtime, ctime)."""
    a, m, c = t or (FS_SET[0], FS_SET[1], FS_CTIME)
    s = (f"fetchstat: {call} ino 13 mode 100644 nlink 1 uid 0 gid 0 size {size} blocks {blocks} "
         f"atime {a[0]}.{a[1]:09d} mtime {m[0]}.{m[1]:09d} ctime {c[0]}.{c[1]:09d}")
    return s + (f" btime {btime[0]}.{btime[1]:09d}" if call == "statx" else "")


def stat_take(nf, nx, hits, df=0, dx=0, fstat_t=None, statx_t=None, btime=FS_CRTIME):
    """A canned boot of `churn fetchstat FILE nf nx`: its probe lines, init's end, the books with `hits`, the halt."""
    text = (f"fetchstat: fstat {nf} calls, {df} different in 5 ms; statx {nx} calls, {dx} different in 5 ms\n"
            f"{fs_line('fstat', fstat_t)}\n{fs_line('statx', statx_t, btime=btime)}\nfetchstat: end\n"
            "PAX: init /bin/churn ended with status 0; nothing left to run\n")
    text += (f"block: vda: 120 reads (960 sectors), 3 writes (24 sectors), 0 flushes, 0 errors, 0 refused; cache 512 "
             f"buffers, {hits} hits, 120 misses, 0 taken back, 0 fresh, 0 written again while dirty, 0 dirty, policy "
             f"write-back\n")
    return text + "halt\n"


def debugfs_text(t=(FS_SET[0], FS_SET[1], FS_CTIME), crtime=FS_CRTIME, size=4096, drop=None):
    """A canned debugfs `stat` of the file (256-byte inodes: each time's extra word holds its nanoseconds)."""
    def enc(x):
        return f"0x{x[0] & 0xffffffff:08x}:{(x[1] << 2) | ((x[0] >> 32) & 3):08x}"
    lines = ["Inode: 13   Type: regular    Mode:  0644   Flags: 0x0", "Generation: 0    Version: 0x00000000:00000000",
             f"User:     0   Group:     0   Project:     0   Size: {size}", "File ACL: 0", "Links: 1   Blockcount: 8",
             "Fragment:  Address: 0    Number: 0    Size: 0", f" ctime: {enc(t[2])} -- Wed Nov 15 00:15:23 2023",
             f" atime: {enc(t[0])} -- Sun Sep 13 12:26:40 2020", f" mtime: {enc(t[1])} -- Fri Apr 29 22:20:00 2022",
             f"crtime: {enc(crtime)} -- Tue Nov 14 22:13:20 2023", "Size of extra inode fields: 32"]
    return "\n".join(l for l in lines if not (drop and l.lstrip().startswith(drop))) + "\n"


IO_LINES = {  # px261: /proc/pax-cpus' io-* lines and their keys, as kernel/procfs prints them
    "io-reads": ("meta", "data", "run", "queue", "journal", "other"),
    "io-rsect": ("meta", "data", "run", "queue", "journal", "other"),
    "io-size": ("512", "1k", "2k", "4k", "8k", "16k", "32k", "64k", "128k", "more"),
    "io-lat": ("64us", "128us", "256us", "512us", "1ms", "2ms", "4ms", "8ms", "16ms", "more", "sum-us", "late"),
    "io-cache": ("hits", "misses", "ready", "inflight", "taken", "admitted"),
    "io-evict": ("clean-data", "clean-meta", "written-data", "written-meta", "refused", "dropped", "failed", "given",
                 "forget", "raw", "stray"),
    "io-ahead": ("issued", "used", "unused"),
    "io-map": ("on", "frames", "untracked"),
    "io-kind": tuple(f"{g}-{k}" for g in ("meta", "data", "other") for k in ("cold", "reread", "written")),
    "io-kreq": ("cold", "reread", "written", "untracked"),
    "io-reuse": ("2m", "8m", "32m", "128m", "512m", "2g", "more"),
}


def io_reads(c, path, sizes, kinds, kreq, map_on, reuse=None):
    """px261: requests of `sizes` sectors (one each) on `path` added to counters `c`: their size buckets, sectors and
    latency (512us each); with the map, their units' kinds ({kind: units}), request kinds and reuse buckets."""
    for n in sizes:
        b = next(name for name, most in (("512", 1), ("1k", 2), ("2k", 4), ("4k", 8), ("8k", 16), ("16k", 32),
                                         ("32k", 64), ("64k", 128), ("128k", 256), ("more", 1 << 62)) if n <= most)
        c["io-size"][b] += 1
        c["io-reads"][path] += 1
        c["io-rsect"][path] += n
        c["io-lat"]["512us"] += 1
        c["io-lat"]["sum-us"] += 400
    if map_on:
        for k, u in kinds.items():
            c["io-kind"][k] += u
        for k, r in kreq.items():
            c["io-kreq"][k] += r
        for k, u in (reuse or {}).items():
            c["io-reuse"][k] += u


# The counters' own file (px261): the probe's `iosrc: POINT FILE NAMES` lines for a kernel whose /proc/pax-io holds
# the counter and wait lines (`split`, right; `given`, right with 16 given-up devices listed and more), one before
# /proc/pax-io (`cpus`: every line still on /proc/pax-cpus), one that prints the lines on both files (`both`: the
# plant), one whose /proc/pax-io lacks its last line (`short`), one with the waits' lines still on /proc/pax-cpus
# (`car`: the layout before they moved) and one listing 17 given-up devices (`given17`).
CPUS_IO = "io,io-under,io-late"
IO11 = ("io-reads", "io-rsect", "io-size", "io-lat", "io-cache", "io-evict", "io-ahead", "io-map", "io-kind", "io-kreq",
        "io-reuse")
IO12 = IO11 + ("ext2-dir",)  # px264: kernel/ext2's directory readers
IOALL = IO12 + ("io", "io-under", "io-late", "io-given-up-total", "text-refused")
GIVEN = IO12 + ("io", "io-under", "io-late") + ("io-given-up",) * 16 + ("io-given-up-more", "io-given-up-total",
                                                                        "text-refused")


def iosrc(point, src):
    cpus = {"split": "-", "given": "-", "given17": "-", "cpus": CPUS_IO + "," + ",".join(IO11),
            "both": CPUS_IO + "," + ",".join(IO11), "short": "-", "car": CPUS_IO}[src]
    io = {"split": ",".join(IOALL), "given": ",".join(GIVEN),
          "given17": ",".join(GIVEN).replace("io-given-up,io-given-up-more", "io-given-up,io-given-up,io-given-up-more"),
          "cpus": "absent", "both": ",".join(IOALL), "short": ",".join(IOALL[:-1]), "car": ",".join(IO12)}[src]
    return [f"iosrc: {point} pax-cpus {cpus}", f"iosrc: {point} pax-io {io}"]


def iocount_take(on=True, plant=None, src="split", mem="right"):
    """px261: one iocount (or, `on` False, iocountoff) boot's serial text from a counting model of a kernel that is
    right, `plant` one fault in it: `reread` (the map records no read), `hist` (a 12 KiB request counted in 8k),
    `evict` (one take-back with no reason), `offkinds` (kinds counted with the map off), `ahead` (a read-ahead block
    used twice), `none` (no io-* lines: a kernel without the counters, and so without /proc/pax-io). `src`: the files'
    lines as iosrc() says. `mem`: /proc/meminfo's lines, right or with one fault: `absent` (the three lines alone, as
    before), `pages` (a volume's pages not counted), `kept` (a removed file's still counted), `buffers`, `swap`."""
    c = {line: dict.fromkeys(keys, 0) for line, keys in IO_LINES.items()}
    c["io-map"]["on"] = 1 if on else 0
    lines = []

    def at(point):
        if plant == "none":
            lines.extend([f"iosrc: {point} pax-cpus {CPUS_IO}", f"iosrc: {point} pax-io absent"])
            return
        lines.extend(iosrc(point, src))
        if on:
            c["io-map"]["frames"] = 9
        for line, keys in IO_LINES.items():
            lines.append(f"iocount: {point} {line} " + " ".join(f"{k} {c[line][k]}" for k in keys))

    def books(point, cached, buffers=2048):
        if mem == "absent" or plant == "none":
            lines.append(f"mem: {point} MemFree {900000 - cached} " +
                         " ".join(f"{n} absent" for n in ("Buffers", "Cached", "SwapTotal", "SwapFree", "SReclaimable")))
            return
        buffers = 1024 if mem == "buffers" else buffers
        lines.append(f"mem: {point} MemFree {900000 - cached} Buffers {buffers} Cached {cached} "
                     f"SwapTotal {4 if mem == 'swap' else 0} SwapFree 0 SReclaimable 0")

    cold, aw = (0, 0) if mem == "pages" else (1028, 4108)
    at("start")
    at("hist0")
    io_reads(c, "other", (8, 16, 16 if plant == "hist" else 24, 128, 256), {"other-cold": 54}, {"cold": 5}, on)
    if plant == "hist":
        c["io-rsect"]["other"] += 8  # the 12 KiB request in 8k: its 24 sectors still counted on its path
    at("hist")
    at("rr0")
    io_reads(c, "other", (64,), {"other-cold": 8}, {"cold": 1}, on)
    at("rr1")
    if plant == "reread":
        io_reads(c, "other", (64,), {"other-cold": 8}, {"cold": 1}, on)
    else:
        io_reads(c, "other", (64,), {"other-reread": 8}, {"reread": 1}, on, {"2m": 8})
    at("rr2")
    at("cold0")
    books("cold0", 400, 40)
    io_reads(c, "meta", (8,), {"meta-cold": 1}, {"cold": 1}, on)
    io_reads(c, "queue", (256,) * 8, {"data-cold": 256}, {"cold": 8}, on)
    c["io-ahead"]["issued"] += 255
    c["io-ahead"]["used"] += 255 + (1 if plant == "ahead" else 0)
    c["io-cache"]["misses"] += 257
    lines.append("iocount: cold 1048576 bytes, 0 differ")
    at("cold")
    books("cold", 400 + cold, 1100)
    c["io-cache"]["taken"] += 600
    c["io-evict"]["clean-data"] += 590 - (1 if plant == "evict" else 0)
    c["io-evict"]["clean-meta"] += 10
    at("aw0")
    books("aw0", 400 + cold)
    io_reads(c, "queue", (256,) * 28 + (128,) * 2, {"data-written": 928}, {"written": 30}, on, {"2m": 400, "8m": 528})
    c["io-cache"]["taken"] += 928
    c["io-evict"]["clean-data"] += 928
    lines.append("iocount: aw 4194304 bytes, 0 differ")
    at("aw")
    books("aw", 400 + cold + aw)
    at("end")
    books("mem0", 400 + cold + aw)
    books("mem1", 400 + cold + aw + 8212)
    books("mem2", 400 + cold + aw + (8212 if mem == "kept" else 0))
    if plant == "offkinds" and not on:
        lines = [l.replace("io-kind meta-cold 0", "io-kind meta-cold 1") if " end io-kind " in l else l for l in lines]
    lines.append("iocount: end")
    lines.append("PAX: init /bin/churn ended with status 0; nothing left to run")
    return "\n".join(lines) + "\n"


def run_case(rows, takes, method="klock", row="klock2", share=None):
    """The real Suite.klock (or klockhold) on `row` with `takes` (serial texts, one a boot): (lines said, boots asked
    for, failed)."""
    said = []

    class Canned(rows.Suite):
        def __init__(self):  # none of Suite's build: no directory, no disk, no kernel
            self.tier, self.fw = "native", "bios"
            self.failed = 0
            self.klock_disks = {"ext2": Path("/nonexistent/klock-ext2.img")}
            self.hold_kernels = {"native": Path("/nonexistent/hold.elf")}
            self.large_checks = dict(CHECKS)
            self.iocount_disk = Path("/nonexistent/iocount.img")  # px261
            self.left = list(takes)
            self.boots = 0
            if share:  # (ms the guest ran, ms it waited for a processor of the host)
                self.share = rows.HOSTSHARE.Share()
                self.share.ran, self.share.waited = share
            # FETCH-EIO's: the file's inode as made, and its test build's kernel
            self.paths = [rows.FETCH_FILE[len("/mnt"):]] if hasattr(rows, "FETCH_FILE") else []
            self.before = [(FF_INO, 0o100644, 0, 0)]
            self.ff_kernels = {"native": Path("/nonexistent/fetchfault.elf")}

        def boot(self, row, run_line, disk=None, *a, **k):
            self.boots += 1
            text = self.left.pop(0) if self.left else ""
            if run_line.startswith("/bin/churn fetchfault ") and (
                    run_line != f"/bin/churn fetchfault {rows.FETCH_FILE}" or k.get("cmdline") != f"pax.ffino={FF_INO}"
                    or k.get("kernel") != self.ff_kernels["native"]):
                text = ""  # the row asked for the wrong file, word or kernel: a boot that says nothing
            if row.startswith("fetchread") and not run_line.startswith("/bin/churn fetchread "):
                text = ""  # the twin asked for the wrong reads
            return Path("/nonexistent/disk.img"), text, 0

        def debugfs_stat(self, disk, path):
            return DEBUGFS["text"]

        def fsck(self, row, disk):
            self.row(f"C5-{row}", True, "e2fsck -fn clean (canned)")

    real = rows.say
    rows.say = said.append
    try:
        s = Canned()
        getattr(s, method)(row)
    finally:
        rows.say = real
    return said, s.boots, s.failed


def verdicts(said, name):
    """Every line that names row `name` as its subject: [(word, line)]."""
    out = []
    for line in said:
        parts = line.split(" ", 2)
        if len(parts) >= 2 and parts[1] == name:
            out.append((parts[0], line))
    return out


def check(rows, title, takes, want_boots, want_failed, expect, method="klock", row="klock2", text=None, share=None):
    """`expect`: {row: [words in order]} for the lines naming it (PASS, FAIL, HOST-FAULT, HOST-UNSOUND, XRED);
    `text`: {row: [strings]} each of which one of its lines must hold."""
    try:
        said, boots, failed = run_case(rows, takes, method, row, share)
    except Exception as e:  # a case the suite cannot run at all is a failed case, never a crash of the proof
        said, boots, failed = [f"EXCEPTION {type(e).__name__}: {e}"], -1, -1
    why = []
    if boots != want_boots:
        why.append(f"{boots} boots, want {want_boots}")
    if failed != want_failed:
        why.append(f"failed {failed}, want {want_failed}")
    for name, words in expect.items():
        got = [w for w, _ in verdicts(said, name)]
        if got != words:
            why.append(f"{name}: {got}, want {words}")
    for name, wants in (text or {}).items():
        lines = [line for _, line in verdicts(said, name)]
        for w in wants:
            if not any(w in line for line in lines):
                why.append(f"{name}: no line holds {w!r}")
    print(("PASS" if not why else "FAIL") + f" ROWS-SELFTEST {title}" + ("" if not why else ": " + "; ".join(why)))
    if why:
        for line in said:
            print("    | " + line[:220])
    return not why


def host_slow(rows):
    """The host-slow rule on the real Suite: each side of the factor, what it leaves alone, the other two scenes, and the suite's end."""
    hold, good = "FLUSH-HOLD-klockhold", 0
    wrong = hold_take(flush=0, victim=0, meta_write=0, under_us=300)  # no wait under the lock: the scene did not happen
    cases = [
        ("waited 3.001 times as long: not judged, not failed, its figure and its words said", wrong, (1000, 3001), 0, ["HOST-SLOW"],
         ["ran 1000 ms and waited 3001 ms", "not green", "It would have said: "]),
        ("waited 3 times as long, the factor itself: FAIL", wrong, (1000, 3000), 1, ["FAIL"], []),
        ("waited twice as long: a wrong verdict stays FAIL", wrong, (10716, 21248), 1, ["FAIL"], []),
        ("a host that does not count: FAIL", wrong, (None, None), 1, ["FAIL"], []),
        ("red as predicted on a slow host: XRED as ever", hold_take(), (1000, 9000), 0, ["XRED"], []),
        ("another hold than the row's, on a slow host: FAIL, for that is no scene", hold_take(hold_ms=HOLD_MS + 1), (1000, 9000), 1, ["FAIL"], []),
    ]
    for title, text, share, failed, words, holds in cases:
        good += check(rows, "host-slow: " + title, [text], 1, failed, {hold: words}, "klockhold", "klockhold", {hold: holds}, share)
    said, real = [], rows.say
    rows.say = said.append
    try:
        for share in ((1000, 9000), (1000, 2000)):
            s = rows.Suite.__new__(rows.Suite)
            s.tier, s.fw, s.failed, s.share = "native", "bios", 0, rows.HOSTSHARE.Share()
            s.share.ran, s.share.waited = share
            for name in ("WAITREC-OTHER-HOLDER-waitrec", "WAITREC-SLOW-READ-waitread", "WAITREC-BOOKS-waitrec"):
                s.scene_row(name, False, "canned")
                s.scene_row(name, True, "canned")
    finally:
        rows.say = real
    got = [line.split(" ", 1)[0] for line in said]
    ok = got == ["HOST-SLOW", "PASS", "HOST-SLOW", "PASS", "FAIL", "PASS"] + ["FAIL", "PASS"] * 3
    print(("PASS" if ok else "FAIL") + " ROWS-SELFTEST host-slow: the two wait-record scenes, and a row that is none" + ("" if ok else f": {got}"))
    ends = [rows.outcome(*a) for a in ((0, 0, 0), (0, 0, 2), (1, 0, 2), (2, 1, 0))]
    end = [e[1] for e in ends] == [0, 2, 1, 1] and ends[0][0] == "PASS" and ends[1][0].startswith("NOT-JUDGED (2 HOST-SLOW") and ends[2][0] == "FAIL (1 rows; 2 HOST-SLOW)" \
        and ends[3][0] == "FAIL (2 rows; 1 HOST-UNSOUND)"
    print(("PASS" if end else "FAIL") + " ROWS-SELFTEST host-slow: the suite ends 0 green, 2 not judged, 1 with any FAIL" + ("" if end else f": {ends}"))
    return good + ok + end, len(cases) + 2


def klockwt_cases(rows):
    """Replay the write-through row through the real five-take runner."""
    row = "klockwt"
    name = "IO-UNDER-KLOCK-klockwt"
    def receipt(data_wait=False, role="nondata", omit=None):
        text = take(rows, out=("write",), site={"write": "bo-end"}, data_wait=("write",) if data_wait else ())
        text = text.replace("klock: wrote 2 x 32 MiB in 130 ms", "klock: wrote 1 x 8 MiB in 900 ms")
        lines = []
        for line in text.splitlines():
            if line.startswith("klock-late: "):
                ph = line.split()[1]
                line += "".join(f" bo-p2-{k} {int(role == k and ph != 'start')}"
                                for k in ("data", "nondata") if k != omit)
            lines.append(line)
        return "\n".join(lines) + "\n"

    duplicate = receipt().replace(" bo-p2-data 0", " bo-p2-data 1 bo-p2-data 0", 2)
    cases = (
        ("write-through metadata-only P2 exhaustion still judges the data invariant",
         [receipt()], 1, 0, {name: ["PASS"], "KLOCKWT": ["JUDGED"]}),
        ("write-through data-tainted P2 exhaustion is never judged",
         [receipt(data_wait=True, role="data")] * TAKES, TAKES, 1,
         {name: ["HOST-FAULT"] * TAKES + ["HOST-UNSOUND"], "KLOCKWT": ["NOT-JUDGED"]}),
        ("write-through missing P2 attribution fails without retry",
         [receipt(omit="data")], 1, 1, {name: ["FAIL"], "KLOCKWT": ["NOT-JUDGED"]}),
        ("write-through P2 roles do not add up to the P2 sites",
         [receipt(role=None)], 1, 1, {name: ["FAIL"], "KLOCKWT": ["NOT-JUDGED"]}),
        ("write-through P2 data attribution cannot exceed observed data waits",
         [receipt(role="data")], 1, 1, {name: ["FAIL"], "KLOCKWT": ["NOT-JUDGED"]}),
        ("write-through duplicate provenance fails closed instead of taking the last value",
         [duplicate], 1, 1, {name: ["FAIL"], "KLOCKWT": ["NOT-JUDGED"]}),
        ("write-through unrelated P2 exhaustion does not hide one data wait",
         [receipt(data_wait=True)], 1, 1, {name: ["FAIL"], "KLOCKWT": ["JUDGED"]}),
    )
    return sum(check(rows, *c, row=row) for c in cases), len(cases)


def check_coverage(rows):
    tiers = ("native", "release")
    firmwares = ("bios", "uefi")
    real = rows.say
    passed = 0
    try:
        for missing in (False, True):
            said = []
            rows.say = said.append
            suite = rows.Suite.__new__(rows.Suite)
            suite.failed = 0
            for tier in tiers:
                for fw in firmwares:
                    if not missing or (tier, fw) != ("release", "uefi"):
                        suite.klockwt_leg(tier, fw, True)
            count = 3 if missing else 4
            summary = suite.klockwt_summary(tiers, firmwares)
            ok = (suite.failed == int(missing) and summary == f"; KLOCKWT judged {count}/4 legs"
                  and len(said) == 4 and sum(line.startswith("JUDGED KLOCKWT ") for line in said) == count
                  and (not missing or "NOT-JUDGED KLOCKWT (release uefi)" in said[-1]))
            print(("PASS" if ok else "FAIL") + f" ROWS-SELFTEST write-through coverage: judged {count}/4 expected, "
                  f"missing leg makes suite fail={missing}")
            passed += ok
    finally:
        rows.say = real
    return passed


def check_ovmf(rows):
    """The real `main` on a host without OVMF, every leg's write-through boot judged (canned): optional UEFI skips its
    two legs, each said and counted as skipped, never NOT-JUDGED, and the suite passes; required UEFI
    (PAX_REQUIRE_UEFI=1) fails C0-uefi and leaves its two legs not judged; UEFI alone selected and skipped judges no
    leg, and a suite that judged none is never green (KLOCKWT-LEGS)."""
    import os
    from unittest import mock

    class Canned(rows.Suite):
        def __init__(self, a, chosen):  # none of Suite's build: no directory, no disk, no kernel
            self.a, self.rows, self.failed, self.tier, self.fw = a, chosen, 0, "", ""

        def build(self):
            pass

        def build_klock(self):
            pass

        def klock(self, row):
            self.klockwt_leg(self.tier, self.fw, True)

    good = 0
    for title, require, firmware, want_rc, words, summary in (
            ("optional UEFI without OVMF: two legs skipped, counted, the suite passes", "0", "both", 0,
             {"SKIP": 2, "JUDGED": 2, "NOT-JUDGED": 0}, "PASS: klockwt on native, release x bios, uefi; KLOCKWT judged "
             "2/2 legs, 2 skipped"),
            ("required UEFI without OVMF: C0-uefi fails, its two legs not judged", "1", "both", 1,
             {"SKIP": 0, "JUDGED": 2, "NOT-JUDGED": 2}, "FAIL (1 rows): klockwt on native, release x bios, uefi; "
             "KLOCKWT judged 2/4 legs"),
            ("UEFI alone selected, optional, without OVMF: no leg judged, the suite fails", "0", "uefi", 1,
             {"SKIP": 2, "JUDGED": 0, "NOT-JUDGED": 0}, "FAIL (1 rows): klockwt on native, release x uefi; KLOCKWT "
             "judged 0/0 legs, 2 skipped")):
        said = []
        with mock.patch.object(rows, "Suite", Canned), mock.patch.object(rows, "ovmf", lambda: False), \
                mock.patch.object(rows, "say", said.append), \
                mock.patch.object(sys, "argv", ["rows.py", "--rows", "klockwt", "--firmware", firmware]), \
                mock.patch.dict(os.environ, {"PAX_REQUIRE_UEFI": require}):
            try:
                rc = rows.main()
            except Exception as e:  # a case the suite cannot run at all is a failed case, never a crash of the proof
                rc, said = -1, said + [f"EXCEPTION {type(e).__name__}: {e}"]
        got = {w: sum(line.startswith(f"{w} KLOCKWT ") for line in said) for w in words}
        none = [line for line in said if line.startswith("FAIL KLOCKWT-LEGS ")]
        ok = rc == want_rc and got == words and said[-1:] == [summary] and len(none) == (firmware == "uefi")
        print(("PASS" if ok else "FAIL") + f" ROWS-SELFTEST {title}" + ("" if ok else f": exit {rc}, {got}"))
        if not ok:
            for line in said:
                print("    | " + line[:220])
        good += ok
    return good, 3


def klockwt_bad_receipts(rows):
    """One case for each check of a write-through receipt that no other case needs: a phase's klock-late line twice
    (with the same keys), budget sites that do not add up to budget-out in one sample (the window's differences
    agreeing), P2 role counts that go backwards, a window without its write counters, one P2 role key missing. Each
    FAILs the row, not judged, by its own reason."""
    name = "IO-UNDER-KLOCK-klockwt"
    expect = {name: ["FAIL"], "KLOCKWT": ["NOT-JUDGED"]}
    zero = take(rows)

    def receipt(text, start=(0, 0), end=(0, 0)):
        lines = []
        for line in text.splitlines():
            if line.startswith("klock-late: "):
                d, m = start if line.startswith("klock-late: start ") else end
                line += f" bo-p2-data {d} bo-p2-nondata {m}"
            lines.append(line)
        return "\n".join(lines) + "\n"

    clean = receipt(zero)
    twice = next(x for x in clean.splitlines() if x.startswith("klock-late: start ")) + "\n" + clean
    unsummed = receipt(zero.replace("budget-out 0", "budget-out 1"))  # every sample one budget no site counted
    backwards = receipt(take(rows, data_wait=("write",)).replace("bo-end 0", "bo-end 1").replace("budget-out 0",
                                                                                                    "budget-out 1"),
                        start=(1, 0), end=(0, 1))
    no_write = "\n".join(x for x in clean.splitlines() if not x.startswith("klock: write ")) + "\n"
    good = 0
    cases = (
        ("a phase's klock-late line twice", twice, "duplicate P2 attribution in start"),
        ("budget sites short of budget-out in each sample, the differences agreeing", unsummed,
         "budget sites do not add up to budget-out in start"),
        ("P2 role counts that go backwards", backwards, "P2 attribution went backwards"),
        ("no write counters in the window, the receipt whole", no_write,
         "no write-window data waits to compare with P2 attribution"),
        ("one P2 role key missing from one sample", clean.replace(" bo-p2-data 0", "", 1),
         "missing P2 attribution in start"),
    )
    for title, observed, reason in cases:
        good += check(rows, "write-through " + title, [observed], 1, 1, expect, row="klockwt", text={name: [reason]})
    return good, len(cases)


def klockwt_mixed(rows):
    """The write-through window's chain requests of mixed origins: one KLOCKWT MIXED line a take, the row's verdict
    the same with and without them."""
    name = "IO-UNDER-KLOCK-klockwt"
    text = take(rows, out=("write",), site={"write": "bo-end"}).replace("klock: wrote 2 x 32 MiB in 130 ms",
                                                                        "klock: wrote 1 x 8 MiB in 900 ms")
    counts = {"start": (5, 0, 4), "write": (7, 1, 7)}

    def receipt(mixed):
        lines = []
        for line in text.splitlines():
            if line.startswith("klock-late: "):
                ph = line.split()[1]
                line += f" bo-p2-data 0 bo-p2-nondata {int(ph != 'start')}"
                if mixed:
                    sent, under, behind = counts.get(ph, (9, 1, 9))
                    line += f" mixed-sent {sent} mixed-under {under} behind-data {behind}"
            lines.append(line)
        return "\n".join(lines) + "\n"

    good = 0
    for title, mixed, want in (
            ("counted", True, "KLOCKWT MIXED (native bios) take 1: 2 chain requests of mixed origins sent to the disk "
             "and 1 awaited holding the kernel lock; 3 requests carrying a file's data awaited behind a synchronous "
             "request of another origin and counted for it; in the write window"),
            ("not counted", False, "KLOCKWT MIXED (native bios) take 1: no mixed-sent, mixed-under or behind-data count "
             "in the write window")):
        try:
            said, boots, failed = run_case(rows, [receipt(mixed)], row="klockwt")
        except Exception as e:  # a case the suite cannot run at all is a failed case, never a crash of the proof
            said, boots, failed = [f"EXCEPTION {type(e).__name__}: {e}"], -1, -1
        lines = [line for line in said if line.startswith("KLOCKWT MIXED ")]
        ok = (boots, failed) == (1, 0) and lines == [want] and [w for w, _ in verdicts(said, name)] == ["PASS"] and \
            [w for w, _ in verdicts(said, "KLOCKWT")] == ["JUDGED"]
        print(("PASS" if ok else "FAIL") + f" ROWS-SELFTEST write-through mixed-origin requests {title}: one KLOCKWT "
              "MIXED line, the verdict unchanged" + ("" if ok else f"; got {lines}, {boots} boots, failed {failed}"))
        if not ok:
            for line in said:
                print("    | " + line[:220])
        good += ok
    return good, 2


def main():
    rows = load_rows()
    covered_pass = {n: ["PASS"] for n in COVERED}
    every = ("write", "sync", "meta", "flusher", "raw", "read", "pread")
    cases = [
        ("no budget run out in any window: one take, each covered row judged", [take(rows)], 1, 0, covered_pass),
        ("ends seen late, no budget run out: judged", [take(rows, late_only=("write", "flusher"))], 1, 0, covered_pass),
        ("a request of 100 ms in every window, no budget run out: judged on the one take, never voided",
         [take(rows, over=every)], 1, 0, covered_pass),
        ("a data wait under the lock, no budget run out: a kernel FAIL, no second take",
         [take(rows, data_wait=("write",))], 1, 1, dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["FAIL"]})),
        ("a data wait beside a request of 100 ms, no budget run out: the kernel's FAIL, not the host's",
         [take(rows, over=("write",), data_wait=("write",))], 1, 1,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["FAIL"]})),
        ("a budget run out in the write window, no request of 64 ms: HOST-FAULT, taken again, then judged",
         [take(rows, out=("write",)), take(rows)], 2, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"]})),
        ("a data wait in a window where a budget ran out: HOST-FAULT, never FAIL; judged on the sound take",
         [take(rows, out=("write",), data_wait=("write",)), take(rows)], 2, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"]})),
        ("a budget run out in the flusher window in all 5 takes: HOST-UNSOUND, a failure, never PASS or FAIL",
         [take(rows, out=("flusher",)) for _ in range(TAKES)], TAKES, 1,
         dict(covered_pass, **{"FLUSHER-UNDER-KLOCK-klock2": ["HOST-FAULT"] * TAKES + ["HOST-UNSOUND"]})),
        ("a budget run out in every window in all 5 takes: every covered row HOST-UNSOUND, none PASS or FAIL",
         [take(rows, out=every, data_wait=("write",)) for _ in range(TAKES)], TAKES, len(COVERED),
         {n: ["HOST-FAULT"] * TAKES + ["HOST-UNSOUND"] for n in COVERED}),
        ("no klock-late lines: every covered row FAILs, none sound by default",
         [take(rows, no_late=True)], 1, len(COVERED), {n: ["FAIL"] for n in COVERED}),
        ("klock-late lines without budget-out (an older kernel): every covered row FAILs, none sound by default",
         [take(rows, no_out=True)], 1, len(COVERED), {n: ["FAIL"] for n in COVERED}),
        ("two windows with budgets run out in turn: each judged on its own first sound take",
         [take(rows, out=("write", "raw")), take(rows, out=("raw",)), take(rows)], 3, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"],
                               "RAW-UNDER-KLOCK-klock2": ["HOST-FAULT", "HOST-FAULT", "PASS"]})),
        ("klock-late lines without the budget sites (a kernel before them): every covered row FAILs, none sound by "
         "default", [take(rows, no_sites=True)], 1, len(COVERED), {n: ["FAIL"] for n in COVERED}),
        ("a budget no site counted in the write window: that row FAILs, never HOST-FAULT; the others judged",
         [take(rows, uncounted=("write",))], 1, 1, dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["FAIL"]})),
        ("a budget a write call spent in the write window: HOST-FAULT names the site, what was owed and the call",
         [take(rows, out=("write",)), take(rows)], 2, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"]}),
         {"IO-UNDER-KLOCK-klock2": ["(call 1; owed at the spends, in all: aioq 3, chain 700, dirty 40; the last by "
                                    "call 1)"]}),
        ("a budget the flusher's turn spent in the write window: HOST-FAULT names the flusher, no call",
         [take(rows, out=("write",), site={"write": "bo-flusher"}), take(rows)], 2, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"]}),
         {"IO-UNDER-KLOCK-klock2": ["(flusher 1; owed at the spends", "no call number recorded)"]}),
        ("a budget a call's end spent in the write window (its site records no call): HOST-FAULT names the end and no "
         "call, not 'not by a call'",
         [take(rows, out=("write",), site={"write": "bo-end"}), take(rows)], 2, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"]}),
         {"IO-UNDER-KLOCK-klock2": ["(end 1; owed at the spends", "no call number recorded)"]}),
    ]
    good = sum(check(rows, *c[:5], text=c[5] if len(c) > 5 else None) for c in cases)
    hold = "FLUSH-HOLD-klockhold"
    witness = [
        ("the witness red as predicted: XRED, the suite not failed", [hold_take()], 1, 0, {hold: ["XRED"]}),
        ("the witness green: FAIL, the row must change", [hold_take(flush=0, victim=0, meta_write=0, under_us=300)], 1,
         1, {hold: ["FAIL"]}),
        ("the hold not in effect (1 FLUSH held): FAIL, red or not", [hold_take(held=1)], 1, 1, {hold: ["FAIL"]}),
        ("the hold not in effect, the row green: FAIL", [hold_take(held=0, flush=0, victim=0, meta_write=0,
                                                                   under_us=300)], 1, 1, {hold: ["FAIL"]}),
        ("red short of the prediction (1 wait in victim's drain): FAIL", [hold_take(victim=1)], 1, 1, {hold: ["FAIL"]}),
        ("red short of the prediction (500,000 us under the lock): FAIL", [hold_take(under_us=500000)], 1, 1,
         {hold: ["FAIL"]}),
        ("a hold kernel built at 100 ms, red as the 1,000 ms prediction: FAIL, the row names the kernel's hold",
         [hold_take(hold_ms=100)], 1, 1, {hold: ["FAIL"]}),
        ("a hold kernel that states no hold: FAIL", [hold_take(hold_ms=None)], 1, 1, {hold: ["FAIL"]}),
    ]
    for title, takes, boots, failed, expect in witness:
        good += check(rows, title, takes, boots, failed, expect, "klockhold", "klockhold")
    n = getattr(rows, "FETCH_N", 100000)
    fetch = [
        ("a read's lookups at 0 (the size and relatime's answer from the tree node): FETCH-PREAD passes",
         [fetch_take(0, 9000), fetch_take(n, 9000)], 2, 0, {"FETCH-PREAD": ["PASS"]}),
        (f"a few lookups over the N reads (a flush's own: 20, {20 / n:g} a read): passes",
         [fetch_take(0, 9000), fetch_take(n, 9020)], 2, 0, {"FETCH-PREAD": ["PASS"]}),
        (f"no lookup a read, the counting boot's own lookups {DRIFT} more: passes",
         [fetch_take(0, 9000), fetch_take(n, 9000 + DRIFT)], 2, 0, {"FETCH-PREAD": ["PASS"]}),
        ("one lookup a read (1, where a resident read makes none): FAIL",
         [fetch_take(0, 9000), fetch_take(n, 9000 + n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        (f"one lookup a read, the 0-read boot's own lookups {DRIFT} more: still FAIL",
         [fetch_take(0, 9000 + DRIFT), fetch_take(n, 9000 + n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("a read's lookups at 4 (the inode fetched once for the size and once for the times): FAIL",
         [fetch_take(0, 9000), fetch_take(n, 9000 + 4 * n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("a read's lookups at 2 (one of the two fetches left): FAIL",
         [fetch_take(0, 9000), fetch_take(n, 9000 + 2 * n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("a read's lookups at 16 (eight inode fetches, the kernel before the change): FAIL",
         [fetch_take(0, 9000), fetch_take(n, 9000 + 16 * n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("6 a read (the size fetched again in kernel/tree's read): FAIL",
         [fetch_take(0, 9000), fetch_take(n, 9000 + 6 * n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("a read that answered other bytes: FAIL, whatever the lookups",
         [fetch_take(0, 9000), fetch_take(n, 9000, different=1)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("no books line: FAIL", [fetch_take(0, 9000), fetch_take(n, 0, books=False)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
    ]
    for title, takes, boots, failed, expect in fetch:
        good += check(rows, title, takes, boots, failed, expect, "fetch", "fetch")
    twin = [("the locked read: " + title, takes, boots, failed, {"FETCH-READ": words["FETCH-PREAD"], "FETCH-PREAD": []})
            for title, takes, boots, failed, words in fetch]
    for title, takes, boots, failed, expect in twin:
        good += check(rows, title, takes, boots, failed, expect, "fetch", "fetchread")
    sc, rt = "PREAD-SIZE-COHERENT", "PREAD-RELATIME"
    readcoh = [
        ("every leg as it should: both rows pass", [readcoh_take()], 1, 0, {sc: ["PASS"], rt: ["PASS"]}),
        ("a read past a shorter truncate answered bytes (a stale size): the size row fails",
         [readcoh_take(size_bad=("shrink",))], 1, 1, {sc: ["FAIL"], rt: ["PASS"]}),
        ("a read past the old end after a write answered short: the size row fails",
         [readcoh_take(size_bad=("extend",))], 1, 1, {sc: ["FAIL"], rt: ["PASS"]}),
        ("no move on the read after a write (relatime's answer stale): the access row fails",
         [readcoh_take(atime={"after-write": 0})], 1, 1, {sc: ["PASS"], rt: ["FAIL"]}),
        ("a move on the second read: the access row fails", [readcoh_take(atime={"second-read": 1})], 1, 1,
         {sc: ["PASS"], rt: ["FAIL"]}),
        ("no move after the access time set behind (utimes not followed): the access row fails",
         [readcoh_take(atime={"set-behind": 0})], 1, 1, {sc: ["PASS"], rt: ["FAIL"]}),
        ("no move when only the change time is after the access time: the access row fails",
         [readcoh_take(atime={"ctime-due": 0})], 1, 1, {sc: ["PASS"], rt: ["FAIL"]}),
        ("a probe that failed a leg's stat (moved -1): the access row fails", [readcoh_take(atime={"set-ahead": -1})],
         1, 1, {sc: ["PASS"], rt: ["FAIL"]}),
        ("no end line: both rows fail, and C1", [readcoh_take(end=False)], 1, 3,
         {sc: ["FAIL"], rt: ["FAIL"], "C1-readcoh": ["FAIL"]}),
    ]
    for title, takes, boots, failed, expect in readcoh:
        good += check(rows, title, takes, boots, failed, expect, "readcoh", "readcoh")
    lf, rm = "PREAD-RO-LOCKFREE", "PREAD-RO-REMOUNT"
    readro = [
        ("both files' reads answered before the lock, the due time set after the remount: both rows pass",
         [readro_take(due=997)], 1, 0, {lf: ["PASS"], rm: ["PASS"]}),
        ("none of the due file's reads (a read-only volume's file owes an access time): the first row fails",
         [readro_take(due=0)], 1, 1, {lf: ["FAIL"], rm: ["PASS"]}),
        ("none of either file's (nothing counted): the first row fails", [readro_take(due=0, ahead=0)], 1, 1,
         {lf: ["FAIL"], rm: ["PASS"]}),
        ("an access time moved on the read-only volume: the first row fails", [readro_take(moved=1)], 1, 1,
         {lf: ["FAIL"], rm: ["PASS"]}),
        ("no move after the remount (the node's words outlive it): the second row fails",
         [readro_take(remount=(0, 0, 0))], 1, 1, {lf: ["PASS"], rm: ["FAIL"]}),
        ("a move on the second read after the remount: the second row fails", [readro_take(remount=(1, 1, 0))], 1, 1,
         {lf: ["PASS"], rm: ["FAIL"]}),
        ("no end line: both rows fail, and C1", [readro_take(end=False)], 1, 3,
         {lf: ["FAIL"], rm: ["FAIL"], "C1-readro": ["FAIL"]}),
    ]
    for title, takes, boots, failed, expect in readro:
        good += check(rows, title, takes, boots, failed, expect, "readro", "readro")
    good += check_size_census()
    eio, c1, c2, c5 = "FETCH-EIO", "C1-fetchfault", "C2-fetchfault", "C5-fetchfault"
    others = {c1: ["PASS"], c2: ["PASS"], c5: ["PASS"]}
    fault = [
        ("the second read the first's bytes, the third EIO, one fault line: FETCH-EIO passes",
         [fault_take()], 1, 0, dict(others, **{eio: ["PASS"]})),
        ("the second read EIO (the size fetched again after the failure, the kernel before the change): FAIL",
         [fault_take(second=(-1, 5, 0))], 1, 1, dict(others, **{eio: ["FAIL"]})),
        ("the third read at the end of the file (a failed fetch lost as 0): FAIL",
         [fault_take(third=(0, 0))], 1, 1, dict(others, **{eio: ["FAIL"]})),
        ("the third read the bytes (a size kept from an earlier call): FAIL",
         [fault_take(third=(128, 0))], 1, 1, dict(others, **{eio: ["FAIL"]})),
        ("the block dirty, not failed (every read the bytes, no fault line): FETCH-EIO and C2 FAIL",
         [fault_take(third=(128, 0), said=((FF_INO, FF_BLK, "dirty: not failed"),), faults=())], 1, 2,
         {eio: ["FAIL"], c1: ["PASS"], c2: ["FAIL"], c5: ["PASS"]}),
        ("a kernel without the build (nothing said, every read the bytes): FETCH-EIO and C2 FAIL",
         [fault_take(third=(128, 0), said=(), faults=())], 1, 2, {eio: ["FAIL"], c1: ["PASS"], c2: ["FAIL"], c5: ["PASS"]}),
        ("a second block's fault line: C2 FAIL, FETCH-EIO held",
         [fault_take(faults=(FF_BLK, FF_BLK + 1))], 1, 1, {eio: ["PASS"], c1: ["PASS"], c2: ["FAIL"], c5: ["PASS"]}),
        ("the build failed another inode's block: FAIL",
         [fault_take(said=((FF_INO + 1, FF_BLK, FF_GOOD),))], 1, 1, dict(others, **{eio: ["FAIL"]})),
    ]
    for title, takes, boots, failed, expect in fault:
        good += check(rows, title, takes, boots, failed, expect, "fetchfault", "fetchfault")
    sn = getattr(rows, "FETCHSTAT_N", 100000)
    ff, fx, same = "FETCH-FSTAT", "FETCH-STATX", "STAT-SAME"
    cs = {f"C{k}-fetchstat{b}": ["PASS"] for k in (1, 2, 5) for b in ("0", "f", "x")}
    swapped = (FS_SET[1], FS_SET[0], FS_CTIME)
    stat = [
        ("one fetch a call (2 lookups each), the fields the disk's: all three rows pass",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 2 * sn), stat_take(0, sn, 9000 + 2 * sn)], debugfs_text(), 3, 0,
         dict(cs, **{ff: ["PASS"], fx: ["PASS"], same: ["PASS"]})),
        ("today's kernel: 20 an fstat, 24 a statx (ten and twelve fetches): both counts FAIL, STAT-SAME holds",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 20 * sn), stat_take(0, sn, 9000 + 24 * sn)], debugfs_text(), 3,
         2, dict(cs, **{ff: ["FAIL"], fx: ["FAIL"], same: ["PASS"]})),
        ("the size fetched again in put_stat (4 an fstat): FETCH-FSTAT alone FAIL",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 4 * sn), stat_take(0, sn, 9000 + 2 * sn)], debugfs_text(), 3, 1,
         dict(cs, **{ff: ["FAIL"], fx: ["PASS"], same: ["PASS"]})),
        ("the birth time fetched again in put_statx (6 a statx): FETCH-STATX alone FAIL",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 2 * sn), stat_take(0, sn, 9000 + 6 * sn)], debugfs_text(), 3, 1,
         dict(cs, **{ff: ["PASS"], fx: ["FAIL"], same: ["PASS"]})),
        ("access and modification times swapped in the answers: STAT-SAME alone FAIL",
         [stat_take(0, 0, 9000, fstat_t=swapped, statx_t=swapped), stat_take(sn, 0, 9000 + 2 * sn),
          stat_take(0, sn, 9000 + 2 * sn)], debugfs_text(), 3, 1, dict(cs, **{ff: ["PASS"], fx: ["PASS"], same: ["FAIL"]})),
        ("statx's birth time not the creation time: STAT-SAME FAIL",
         [stat_take(0, 0, 9000, btime=(1700000001, 0)), stat_take(sn, 0, 9000 + 2 * sn), stat_take(0, sn, 9000 + 2 * sn)],
         debugfs_text(), 3, 1, dict(cs, **{ff: ["PASS"], fx: ["PASS"], same: ["FAIL"]})),
        ("the set times not on the disk (every field still equal): STAT-SAME FAIL",
         [stat_take(0, 0, 9000, fstat_t=(FS_CTIME, FS_CTIME, FS_CTIME), statx_t=(FS_CTIME, FS_CTIME, FS_CTIME)),
          stat_take(sn, 0, 9000 + 2 * sn), stat_take(0, sn, 9000 + 2 * sn)], debugfs_text(t=(FS_CTIME, FS_CTIME, FS_CTIME)),
         3, 1, dict(cs, **{ff: ["PASS"], fx: ["PASS"], same: ["FAIL"]})),
        ("debugfs's stat without the creation time: STAT-SAME FAIL",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 2 * sn), stat_take(0, sn, 9000 + 2 * sn)],
         debugfs_text(drop="crtime"), 3, 1, dict(cs, **{ff: ["PASS"], fx: ["PASS"], same: ["FAIL"]})),
        ("an fstat answered differently once, 2 lookups each: FETCH-FSTAT FAIL",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 2 * sn, df=1), stat_take(0, sn, 9000 + 2 * sn)], debugfs_text(),
         3, 1, dict(cs, **{ff: ["FAIL"], fx: ["PASS"], same: ["PASS"]})),
        (f"2 a call, the counting boots' own lookups {DRIFT} more and {DRIFT} fewer: all three rows pass",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 2 * sn + DRIFT), stat_take(0, sn, 9000 + 2 * sn - DRIFT)],
         debugfs_text(), 3, 0, dict(cs, **{ff: ["PASS"], fx: ["PASS"], same: ["PASS"]})),
        ("one lookup more a call (3 an fstat and 3 a statx, the control's kernel): both counts FAIL, STAT-SAME holds",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 3 * sn), stat_take(0, sn, 9000 + 3 * sn)], debugfs_text(), 3, 2,
         dict(cs, **{ff: ["FAIL"], fx: ["FAIL"], same: ["PASS"]})),
        (f"3 an fstat, the 0-call boot's own lookups {DRIFT} more: FETCH-FSTAT alone still FAIL",
         [stat_take(0, 0, 9000 + DRIFT), stat_take(sn, 0, 9000 + 3 * sn), stat_take(0, sn, 9000 + 2 * sn)],
         debugfs_text(), 3, 1, dict(cs, **{ff: ["FAIL"], fx: ["PASS"], same: ["PASS"]})),
        (f"1 a statx (one lookup fewer), its boot's own lookups {DRIFT} more: FETCH-STATX alone still FAIL",
         [stat_take(0, 0, 9000), stat_take(sn, 0, 9000 + 2 * sn), stat_take(0, sn, 9000 + sn + DRIFT)],
         debugfs_text(), 3, 1, dict(cs, **{ff: ["PASS"], fx: ["FAIL"], same: ["PASS"]})),
    ]
    for title, takes, dbg, boots, failed, expect in stat:
        DEBUGFS["text"] = dbg
        good += check(rows, title, takes, boots, failed, expect, "fetchstat", "fetchstat")
    # px261: the counters' rows on canned iocount and iocountoff boots, right and with one fault each
    io_on = ("HIST", "BOOKS", "REREAD", "COLD", "AFTERWRITE", "EVICT", "MAP", "SPLIT", "MEMORY")
    io_off = ("HIST", "BOOKS", "COLD", "AFTERWRITE", "EVICT", "MAP", "SPLIT", "MEMORY")

    def io_expect(row, names, red=()):
        return {f"IOCOUNT-{n}-{row}": ["FAIL" if n in red else "PASS"] for n in names}

    iocases = [
        ("iocount, the counters right: every IOCOUNT row passes", "iocount", iocount_take(), 0, io_expect("iocount", io_on)),
        ("iocountoff, the counters right, no map: every IOCOUNT row passes", "iocountoff", iocount_take(on=False), 0,
         io_expect("iocountoff", io_off)),
        ("the plant: the map records no read: IOCOUNT-REREAD alone fails", "iocount", iocount_take(plant="reread"), 1,
         io_expect("iocount", io_on, ("REREAD",))),
        ("a 12 KiB request counted in 8k: HIST and BOOKS fail", "iocount", iocount_take(plant="hist"), 2,
         io_expect("iocount", io_on, ("HIST", "BOOKS"))),
        ("a take-back with no reason: EVICT fails", "iocount", iocount_take(plant="evict"), 1,
         io_expect("iocount", io_on, ("EVICT",))),
        ("a read-ahead block used twice: COLD fails", "iocount", iocount_take(plant="ahead"), 1,
         io_expect("iocount", io_on, ("COLD",))),
        ("kinds counted with the map off: MAP fails", "iocountoff", iocount_take(on=False, plant="offkinds"), 1,
         io_expect("iocountoff", io_off, ("MAP",))),
        ("no io-* lines (a kernel without the counters): every IOCOUNT row fails", "iocount",
         iocount_take(plant="none"), len(io_on), io_expect("iocount", io_on, io_on)),
        ("the rows' commit: no /proc/pax-io, the lines on /proc/pax-cpus: IOCOUNT-SPLIT alone fails", "iocount",
         iocount_take(src="cpus"), 1, io_expect("iocount", io_on, ("SPLIT",))),
        ("the same without the map: IOCOUNT-SPLIT alone fails", "iocountoff", iocount_take(on=False, src="cpus"), 1,
         io_expect("iocountoff", io_off, ("SPLIT",))),
        ("the plant: the lines on both files: IOCOUNT-SPLIT alone fails", "iocount", iocount_take(src="both"), 1,
         io_expect("iocount", io_on, ("SPLIT",))),
        ("/proc/pax-io short of its last line: IOCOUNT-SPLIT alone fails", "iocountoff",
         iocount_take(on=False, src="short"), 1, io_expect("iocountoff", io_off, ("SPLIT",))),
        ("the waits' lines still on /proc/pax-cpus (the layout before they moved): IOCOUNT-SPLIT alone fails",
         "iocount", iocount_take(src="car"), 1, io_expect("iocount", io_on, ("SPLIT",))),
        ("16 given-up devices listed and more: green", "iocount", iocount_take(src="given"), 0,
         io_expect("iocount", io_on, ())),
        ("17 given-up devices listed: IOCOUNT-SPLIT alone fails", "iocountoff", iocount_take(on=False, src="given17"), 1,
         io_expect("iocountoff", io_off, ("SPLIT",))),
        ("the rows' commit: /proc/meminfo has three lines: IOCOUNT-MEMORY alone fails", "iocount",
         iocount_take(mem="absent"), 1, io_expect("iocount", io_on, ("MEMORY",))),
        ("the plant: a volume's pages not counted: IOCOUNT-MEMORY alone fails", "iocountoff",
         iocount_take(on=False, mem="pages"), 1, io_expect("iocountoff", io_off, ("MEMORY",))),
        ("a removed file's pages still counted: IOCOUNT-MEMORY alone fails", "iocount",
         iocount_take(mem="kept"), 1, io_expect("iocount", io_on, ("MEMORY",))),
        ("half the block cache's buffers counted: IOCOUNT-MEMORY alone fails", "iocount",
         iocount_take(mem="buffers"), 1, io_expect("iocount", io_on, ("MEMORY",))),
        ("a swap line that is not 0: IOCOUNT-MEMORY alone fails", "iocountoff",
         iocount_take(on=False, mem="swap"), 1, io_expect("iocountoff", io_off, ("MEMORY",))),
    ]
    for title, row, text, failed, expect in iocases:
        good += check(rows, title, [text], 1, failed, expect, "iocount", row)
    er = load_expected_red()
    listed = er is not None and er.entry("mpx6-ext2-cache", hold) is not None and er.entry("mpx6-ext2-cache", hold).issue == 957
    print(("PASS" if listed else "FAIL") + f" ROWS-SELFTEST {hold} is listed in tests/expected-red.py, waiting on #957")
    good += listed
    rule = getattr(rows, "LATE_OUT", None), getattr(rows, "LATE_TAKES", None)
    frozen = rule == (OUT_KEY, TAKES) and not hasattr(rows, "LATE_BOUND_MS") and getattr(rows, "HOLD_MS", None) == HOLD_MS
    print(("PASS" if frozen else "FAIL") + f" ROWS-SELFTEST the rule's numbers in rows.py: trigger and takes {rule}, "
          f"want ({OUT_KEY!r}, {TAKES}), and no request bound (LATE_BOUND_MS "
          f"{'present' if hasattr(rows, 'LATE_BOUND_MS') else 'absent'}); the witness's hold "
          f"{getattr(rows, 'HOLD_MS', None)} ms, want {HOLD_MS}")
    # pax#957: the kernel prints every pair the judge reads (kernel/procfs's io-line, after budget-out)
    procfs = (HERE.parents[1] / "kernel/procfs/procfs.lu").read_text()
    pairs = SITE_KEYS + OWED_KEYS + (LAST_KEY,) + P2_KEYS + MIXED_KEYS
    unprinted = [k for k in pairs if procfs.count(f'" {k} "') != 1]
    same = (getattr(rows, "LATE_SITES", None), getattr(rows, "LATE_OWED", None), getattr(rows, "LATE_LAST", None),
            getattr(rows, "P2_ROLES", None), getattr(rows, "LATE_MIXED", None)) == (
        SITE_KEYS, OWED_KEYS, LAST_KEY, P2_KEYS, MIXED_KEYS)
    printed = not unprinted and same
    print(("PASS" if printed else "FAIL") + f" ROWS-SELFTEST the budget sites: rows.py reads {len(pairs)} pairs"
          + ("" if same else " (not the ones frozen here)") + "; kernel/procfs "
          + ("prints each once" if not unprinted else f"does not print {', '.join(unprinted)} (each once)"))
    good += printed
    # the counts' runs: COUNT_N calls each. At that N, DRIFT lookups of a pair of boots' own move a count by
    # DRIFT / N, which must leave the true count inside its band while one lookup a call more (or, for a stat, fewer)
    # still lands outside. FETCH-PREAD's true count is 0, its band's floor 0.0: no lookup fewer than none.
    fn, fsn = getattr(rows, "FETCH_N", None), getattr(rows, "FETCHSTAT_N", None)
    fband, sband = getattr(rows, "FETCH_BAND", (0.0, 0.0)), getattr(rows, "FETCHSTAT_BAND", (0.0, 0.0))

    def resolves(count, band, n, fewer):
        e = DRIFT / n if n else 1.0
        inside = band[0] <= count + e <= band[1] and (not fewer or band[0] <= count - e <= band[1])
        outside = count + 1 - e > band[1] and (not fewer or count - 1 + e < band[0])
        return inside and outside

    sized = (fn, fsn) == (COUNT_N, COUNT_N) and resolves(0, fband, fn, False) and resolves(2, sband, fsn, True)
    print(("PASS" if sized else "FAIL") + f" ROWS-SELFTEST the counts' runs: FETCH_N {fn} and FETCHSTAT_N {fsn}, want "
          f"{COUNT_N} each; there {DRIFT} lookups of the boots' own move a count by {DRIFT / COUNT_N:g}: 0 a read stays "
          f"in FETCH_BAND {fband} and 2 a call in FETCHSTAT_BAND {sband}, one lookup more (or fewer) lands outside")
    good += sized
    wt_good, wt_total = klockwt_cases(rows)
    mixed_good, mixed_total = klockwt_mixed(rows)
    bad_good, bad_total = klockwt_bad_receipts(rows)
    ovmf_good, ovmf_total = check_ovmf(rows)
    slow_good, slow_total = host_slow(rows)
    good += wt_good + check_coverage(rows) + mixed_good + bad_good + ovmf_good + slow_good
    total = len(cases) + 1 + len(witness) + 1 + 1 + wt_total + 2 + mixed_total + bad_total + ovmf_total + slow_total + len(fetch) + len(twin) + len(fault) + len(stat) + len(iocases) + len(readcoh) + len(readro) + 1 + 1
    good += frozen
    print(f"ROWS-SELFTEST cases={total} {'ok' if good == total else f'failed={total - good}'}")
    return 0 if good == total else 1


if __name__ == "__main__":
    sys.exit(main())
