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


def fetch_take(n, hits, different=0, books=True):
    """A canned boot of `churn fetch FILE n`: its probe lines, init's end, the halt, and the books with `hits`."""
    text = f"fetch: {n} reads of 128 bytes, {different} different in 40 ms\nfetch: end\n"
    text += "PAX: init /bin/churn ended with status 0; nothing left to run\n"
    if books:
        text += (f"block: vda: 120 reads (960 sectors), 3 writes (24 sectors), 0 flushes, 0 errors, 0 refused; cache 512 "
                 f"buffers, {hits} hits, 120 misses, 0 taken back, 0 fresh, 0 written again while dirty, 0 dirty, "
                 f"policy write-back\n")
    return text + "halt\n"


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
            self.left = list(takes)
            self.boots = 0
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
    n = getattr(rows, "FETCH_N", 100000)
    fetch = [
        ("a read's lookups at 4: FETCH-PREAD passes", [fetch_take(0, 9000), fetch_take(n, 9000 + 4 * n)], 2, 0,
         {"FETCH-PREAD": ["PASS"]}),
        ("a read's lookups at 16 (eight inode fetches, the kernel before the change): FAIL",
         [fetch_take(0, 9000), fetch_take(n, 9000 + 16 * n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("6 a read (the size fetched again in kernel/tree's read): FAIL",
         [fetch_take(0, 9000), fetch_take(n, 9000 + 6 * n)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("a read that answered other bytes: FAIL, whatever the lookups",
         [fetch_take(0, 9000), fetch_take(n, 9000 + 4 * n, different=1)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
        ("no books line: FAIL", [fetch_take(0, 9000), fetch_take(n, 0, books=False)], 2, 1, {"FETCH-PREAD": ["FAIL"]}),
    ]
    for title, takes, boots, failed, expect in fetch:
        good += check(rows, title, takes, boots, failed, expect, "fetch", "fetch")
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
    ]
    for title, takes, dbg, boots, failed, expect in stat:
        DEBUGFS["text"] = dbg
        good += check(rows, title, takes, boots, failed, expect, "fetchstat", "fetchstat")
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
    total = len(cases) + 1 + len(witness) + len(fetch) + len(fault) + len(stat) + 1
    good += frozen
    print(f"ROWS-SELFTEST cases={total} {'ok' if good == total else f'failed={total - good}'}")
    return 0 if good == total else 1


if __name__ == "__main__":
    sys.exit(main())
