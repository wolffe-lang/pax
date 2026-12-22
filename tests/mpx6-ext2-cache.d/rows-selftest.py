#!/usr/bin/env python3
"""rows.py's own proof for pax#957's host-fault rule and its witness: synthetic klock2 and klockhold takes (canned
serial texts, no QEMU, no disk) judged by the real `Suite.klock` and `Suite.klockhold`, each case with the lines it
must print and the number of takes it must ask for.

A row that counts waits under the kernel lock (IO-, SYNC-, META-, FLUSHER-, RAW-UNDER-KLOCK, LARGE-READ, LARGE-PREAD)
is judged only on a take whose window had no off-lock budget run out (churn's `klock-late` lines, their `budget-out`
count: a call that waited off the lock for a disk as long as it may, then went on to wait under it). Otherwise it is
HOST-FAULT, neither PASS nor FAIL, and the boot is taken again; after 5 takes it is HOST-UNSOUND, a failure. A
request's length alone never voids a window: it is reported. The numbers are the rule's own, frozen here apart from
rows.py's constants.

The witness, FLUSH-HOLD-klockhold, is an expected-red row tied to pax#957 (tests/expected-red.py's table), each
FLUSH held 1,000 ms (over the off-lock budget on any host whose TSC runs above 1.024 GHz). Red as predicted (at least
2 FLUSHes awaited under the lock, 2 of the waits in victim's drain, 1,000,000 us under the lock): XRED, not a failure
of the suite. It FAILs when green (the issue may be fixed: the row must change), when the hold was not in effect
(fewer than 2 FLUSHes held), when the hold kernel states another hold than the row's (or none: its line names the
kernel's own) or when it is red short of its prediction.

  python3 -I -B tests/mpx6-ext2-cache.d/rows-selftest.py
"""
import importlib.util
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


def take(rows, over=(), late_only=(), data_wait=(), no_late=False, out=(), no_out=False):
    """One klock2 take's serial text. `over`: the windows (by their closing phase) where one request took 100 ms (the
    64 ms bucket and below reached); `late_only`: windows with 500 ends first seen by a pump, none timed; `data_wait`:
    windows where a file's data was awaited under the lock; `out`: windows where a call's off-lock budget ran out;
    `no_late`: no klock-late lines at all; `no_out`: klock-late lines without the budget-out pair (an older kernel)."""
    lines = []
    under = off = 0
    data = 0
    ur = 0
    lat = dict.fromkeys(LATE_KEYS, 0)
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
        disk0 = reads.get(ph, 20 if ph not in ("start", "write", "small1", "small2") else 10)
        lines.append(f"klock: {ph} under-klock {under} under-klock-data {data} off-klock {off} exec-hold-max 1 "
                     f"exec-hold-last {hold_last.get(ph, 1)} exec-copy-last 1 disk0-reads {disk0}")
        lines.append(f"klock-under: {ph} data {data} meta-read {ur} meta-write 0 journal 0 flush 0 raw 0 other 0 usb 0")
        if not no_late:
            keys = [k for k in LATE_KEYS if not (no_out and k == "budget-out")]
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


def iocount_take(on=True, plant=None):
    """px261: one iocount (or, `on` False, iocountoff) boot's serial text from a counting model of a kernel that is
    right, `plant` one fault in it: `reread` (the map records no read), `hist` (a 12 KiB request counted in 8k),
    `evict` (one take-back with no reason), `offkinds` (kinds counted with the map off), `ahead` (a read-ahead block
    used twice), `none` (no io-* lines)."""
    c = {line: dict.fromkeys(keys, 0) for line, keys in IO_LINES.items()}
    c["io-map"]["on"] = 1 if on else 0
    lines = []

    def at(point):
        if plant == "none":
            return
        if on:
            c["io-map"]["frames"] = 9
        for line, keys in IO_LINES.items():
            lines.append(f"iocount: {point} {line} " + " ".join(f"{k} {c[line][k]}" for k in keys))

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
    io_reads(c, "meta", (8,), {"meta-cold": 1}, {"cold": 1}, on)
    io_reads(c, "queue", (256,) * 8, {"data-cold": 256}, {"cold": 8}, on)
    c["io-ahead"]["issued"] += 255
    c["io-ahead"]["used"] += 255 + (1 if plant == "ahead" else 0)
    c["io-cache"]["misses"] += 257
    lines.append("iocount: cold 1048576 bytes, 0 differ")
    at("cold")
    c["io-cache"]["taken"] += 600
    c["io-evict"]["clean-data"] += 590 - (1 if plant == "evict" else 0)
    c["io-evict"]["clean-meta"] += 10
    at("aw0")
    io_reads(c, "queue", (256,) * 28 + (128,) * 2, {"data-written": 928}, {"written": 30}, on, {"2m": 400, "8m": 528})
    c["io-cache"]["taken"] += 928
    c["io-evict"]["clean-data"] += 928
    lines.append("iocount: aw 4194304 bytes, 0 differ")
    at("aw")
    at("end")
    if plant == "offkinds" and not on:
        lines = [l.replace("io-kind meta-cold 0", "io-kind meta-cold 1") if " end io-kind " in l else l for l in lines]
    lines.append("iocount: end")
    lines.append("PAX: init /bin/churn ended with status 0; nothing left to run")
    return "\n".join(lines) + "\n"


HITS_KEYS = {  # px261 (1b): the io-h* lines and their keys, as kernel/procfs prints them
    "io-hits": ("ot", "sb", "gd", "in", "dr", "ix", "ex", "bm", "py", "dt", "pl", "jn"),
    "io-hcyc": ("ot", "sb", "gd", "in", "dr", "ix", "ex", "bm", "py", "dt", "pl", "jn", "ovh"),
    "io-hsamp": ("ot", "sb", "gd", "in", "dr", "ix", "ex", "bm", "py", "dt", "pl", "jn", "miss", "misses", "calls"),
    "io-hhist": ("64", "128", "256", "512", "1k", "2k", "4k", "8k", "16k", "more", "every", "khz"),
    "io-hsite": ("ic", "is", "iy", "fc", "fs", "fy", "mc", "ms", "my", "every"),
}


def hits_take(plant=None):
    """px261 (1b): one hits boot's serial text from a counting model of a kernel that is right, `plant` one fault in
    it: `inodetag` (inode_w's lookups counted as other), `books` (a hit in no class), `sample` (one sample too many),
    `none` (no io-h* lines: a kernel without them)."""
    c = {line: dict.fromkeys(keys, 0) for line, keys in HITS_KEYS.items()}
    cache = dict.fromkeys(IO_LINES["io-cache"], 0)
    c["io-hhist"]["every"], c["io-hhist"]["khz"], c["io-hsite"]["every"] = 1024, 2400000, 256
    lines = []

    def look(cls, n, hit=True):
        for _ in range(n):
            s = c["io-hsamp"]
            s["calls"] += 1
            if hit:
                k = "ot" if plant == "inodetag" and cls == "in" else cls
                c["io-hits"][k] += 1
                cache["hits"] += 1
                if s["calls"] % 1024 == 0:
                    s[k] += 1
                    c["io-hcyc"][k] += 230
                    c["io-hcyc"]["ovh"] += 30
                    c["io-hhist"]["256"] += 1
            else:
                s["misses"] += 1
                cache["misses"] += 1
                if s["calls"] % 1024 == 0:
                    s["miss"] += 1

    def site(k, n):
        for _ in range(n):
            c["io-hsite"][k + "c"] += 1
            if c["io-hsite"][k + "c"] % 256 == 0:
                c["io-hsite"][k + "s"] += 1
                c["io-hsite"][k + "y"] += 900

    def at(point):
        lines.append(f"iocount: {point} io-cache " + " ".join(f"{k} {cache[k]}" for k in IO_LINES["io-cache"]))
        if plant == "none":
            return
        for line, keys in HITS_KEYS.items():
            lines.append(f"iocount: {point} {line} " + " ".join(f"{k} {c[line][k]}" for k in keys))

    look("sb", 40)
    look("gd", 3000)
    look("in", 2600)
    look("dr", 1400)
    look("bm", 220)
    look("dr", 30, hit=False)
    site("i", 2600)
    site("f", 600)
    lines.append("hits: hd 12288 bytes")
    at("h0")
    for _ in range(2048):
        look("dr", 4)
        look("gd", 3)
        look("in", 3)
        site("f", 2)
        site("i", 3)
    at("h1")
    for _ in range(2048):
        look("dr", 1)
        look("gd", 10)
        look("in", 10)
        site("f", 2)
        site("i", 10)
    if plant == "books":
        cache["hits"] += 1
    if plant == "sample":
        c["io-hsamp"]["dr"] += 1
        c["io-hhist"]["256"] += 1
    at("h2")
    lines.append("hits: end")
    lines.append("PAX: init /bin/churn ended with status 0; nothing left to run")
    return "\n".join(lines) + "\n"


def run_case(rows, takes, method="klock", row="klock2"):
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

        def boot(self, row, run_line, disk=None, *a, **k):
            self.boots += 1
            text = self.left.pop(0) if self.left else ""
            return Path("/nonexistent/disk.img"), text, 0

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


def check(rows, title, takes, want_boots, want_failed, expect, method="klock", row="klock2"):
    """`expect`: {row: [words in order]} for the lines naming it (PASS, FAIL, HOST-FAULT, HOST-UNSOUND, XRED)."""
    try:
        said, boots, failed = run_case(rows, takes, method, row)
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
    print(("PASS" if not why else "FAIL") + f" ROWS-SELFTEST {title}" + ("" if not why else ": " + "; ".join(why)))
    if why:
        for line in said:
            print("    | " + line[:220])
    return not why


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
    ]
    good = sum(check(rows, *c) for c in cases)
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
    # px261: the counters' rows on canned iocount and iocountoff boots, right and with one fault each
    io_on = ("HIST", "BOOKS", "REREAD", "COLD", "AFTERWRITE", "EVICT", "MAP")
    io_off = ("HIST", "BOOKS", "COLD", "AFTERWRITE", "EVICT", "MAP")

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
    ]
    for title, row, text, failed, expect in iocases:
        good += check(rows, title, [text], 1, failed, expect, "iocount", row)
    hit_rows = ("BOOKS", "SAMPLE", "DIR", "INODE", "COST")

    def hit_expect(red=()):
        return {f"HITS-{n}-hits": ["FAIL" if n in red else "PASS"] for n in hit_rows}

    hitcases = [  # px261 (1b)
        ("hits, the lookups counted right: every HITS row passes", hits_take(), 0, hit_expect()),
        ("the plant: inode_w's lookups untagged: HITS-INODE alone fails", hits_take("inodetag"), 1,
         hit_expect(("INODE",))),
        ("a hit in no class: HITS-BOOKS alone fails", hits_take("books"), 1, hit_expect(("BOOKS",))),
        ("one sample too many: HITS-SAMPLE alone fails", hits_take("sample"), 1, hit_expect(("SAMPLE",))),
        ("no io-h* lines (a kernel without them): every HITS row fails", hits_take("none"), len(hit_rows),
         hit_expect(hit_rows)),
    ]
    for title, text, failed, expect in hitcases:
        good += check(rows, title, [text], 1, failed, expect, "hits", "hits")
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
    total = len(cases) + 1 + len(witness) + 1 + len(iocases) + len(hitcases)
    good += frozen
    print(f"ROWS-SELFTEST cases={total} {'ok' if good == total else f'failed={total - good}'}")
    return 0 if good == total else 1


if __name__ == "__main__":
    sys.exit(main())
