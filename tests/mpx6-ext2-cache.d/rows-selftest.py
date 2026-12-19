#!/usr/bin/env python3
"""rows.py's own proof for pax#957's host-fault rule: synthetic klock2 takes (canned serial texts, no QEMU, no disk)
judged by the real `Suite.klock`, each case with the lines it must print and the number of takes it must ask for.

A row that counts waits under the kernel lock (IO-, SYNC-, META-, FLUSHER-, RAW-UNDER-KLOCK, LARGE-READ, LARGE-PREAD)
is judged only on a take whose window saw no request take 64 ms or more (churn's `klock-late` lines). Otherwise it
is HOST-FAULT, neither PASS nor FAIL, and the boot is taken again; after 5 takes it is HOST-UNSOUND, a failure. The
numbers are the rule's own, frozen here apart from rows.py's constants.

  python3 -I -B tests/mpx6-ext2-cache.d/rows-selftest.py
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOUND_MS, TAKES = 64, 5
COVERED = ("IO-UNDER-KLOCK-klock2", "SYNC-UNDER-KLOCK-klock2", "META-UNDER-KLOCK-klock2", "FLUSHER-UNDER-KLOCK-klock2",
           "RAW-UNDER-KLOCK-klock2", "LARGE-READ-klock2", "LARGE-PREAD-klock2")
# each covered row's window: the phase before it and its own
WINDOW = {"IO-UNDER-KLOCK-klock2": "write", "SYNC-UNDER-KLOCK-klock2": "sync", "META-UNDER-KLOCK-klock2": "meta",
          "FLUSHER-UNDER-KLOCK-klock2": "flusher", "RAW-UNDER-KLOCK-klock2": "raw", "LARGE-READ-klock2": "read",
          "LARGE-PREAD-klock2": "pread"}
PHASES = ("start", "write", "small1", "exec1", "small2", "exec2", "sync0", "fsync", "fdatasync", "syncfs", "sync",
          "meta0", "made", "meta", "flusher0", "flusher", "raw0", "raw", "read0", "read", "pread0", "pread")
LATE_KEYS = ("seen", "over-16ms", "over-64ms", "over-256ms", "over-1024ms", "late", "under-us", "longest-us")


def load_rows():
    spec = importlib.util.spec_from_file_location("ext2_cache_rows", HERE / "rows.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def take(rows, over=(), late_only=(), data_wait=(), no_late=False):
    """One klock2 take's serial text. `over`: the windows (by their closing phase) where one request took 100 ms (the
    64 ms bucket and below reached); `late_only`: windows with 500 ends first seen by a pump, none timed; `data_wait`:
    windows where a file's data was awaited under the lock; `no_late`: no klock-late lines at all."""
    out = []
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
        disk0 = reads.get(ph, 20 if ph not in ("start", "write", "small1", "small2") else 10)
        out.append(f"klock: {ph} under-klock {under} under-klock-data {data} off-klock {off} exec-hold-max 1 "
                   f"exec-hold-last {hold_last.get(ph, 1)} exec-copy-last 1 disk0-reads {disk0}")
        out.append(f"klock-under: {ph} data {data} meta-read {ur} meta-write 0 journal 0 flush 0 raw 0 other 0 usb 0")
        if not no_late:
            out.append(f"klock-late: {ph} " + " ".join(f"{k} {lat[k]}" for k in LATE_KEYS))
        if ph == "write":
            out.append("klock: wrote 2 x 32 MiB in 130 ms")
        if ph in ("small1", "small2", "exec1", "exec2"):
            k = ph[-1]
            out.append(f"klock: {'small' if ph.startswith('small') else 'exec'} {k} status 0 in 10 ms")
        if ph == "raw":
            out.append("klock: raw wrote 4195304 bytes, read them back, 0 pieces differ")
        if ph in ("read", "pread"):
            at = rows.LARGE_AT[ph]
            end = 19 if ph == "pread" else at + rows.LARGE_SIZE
            out.append(f"klock: large {ph} count {rows.LARGE_SIZE} offset {end} adler {CHECKS[ph]}")
    out.append("klock: coherent fork cow truncate busy=1")
    out.append("klock: end")
    out.append("PAX: init /bin/churn ended with status 0; nothing left to run")
    return "\n".join(out) + "\n"


CHECKS = {"read": "0badc0de", "pread": "0ddba11c"}


def run_case(rows, takes):
    """The real Suite.klock on klock2 with `takes` (serial texts, one a boot): (lines said, boots asked for, failed)."""
    said = []

    class Canned(rows.Suite):
        def __init__(self):  # none of Suite's build: no directory, no disk, no kernel
            self.tier, self.fw = "native", "bios"
            self.failed = 0
            self.klock_disks = {"ext2": Path("/nonexistent/klock-ext2.img")}
            self.large_checks = dict(CHECKS)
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
        s.klock("klock2")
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


def check(rows, title, takes, want_boots, want_failed, expect):
    """`expect`: {row: [words in order]} for the lines naming it (PASS, FAIL, HOST-FAULT, HOST-UNSOUND)."""
    said, boots, failed = run_case(rows, takes)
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
    cases = [
        ("every window inside the bound: one take, each covered row judged", [take(rows)], 1, 0, covered_pass),
        ("ends seen late, none timed over the bound: judged", [take(rows, late_only=("write", "flusher"))], 1, 0,
         covered_pass),
        ("a data wait under the lock inside the bound: a kernel FAIL, no second take",
         [take(rows, data_wait=("write",))], 1, 1, dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["FAIL"]})),
        ("the write window over the bound once: HOST-FAULT, taken again, then judged",
         [take(rows, over=("write",)), take(rows)], 2, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"]})),
        ("a data wait in a window over the bound: HOST-FAULT, never FAIL; judged on the sound take",
         [take(rows, over=("write",), data_wait=("write",)), take(rows)], 2, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"]})),
        ("the flusher window over the bound in all 5 takes: HOST-UNSOUND, a failure, never PASS or FAIL",
         [take(rows, over=("flusher",)) for _ in range(TAKES)], TAKES, 1,
         dict(covered_pass, **{"FLUSHER-UNDER-KLOCK-klock2": ["HOST-FAULT"] * TAKES + ["HOST-UNSOUND"]})),
        ("no klock-late lines: every covered row FAILs, none sound by default",
         [take(rows, no_late=True)], 1, len(COVERED), {n: ["FAIL"] for n in COVERED}),
        ("two windows over the bound in turn: each judged on its own first sound take",
         [take(rows, over=("write", "raw")), take(rows, over=("raw",)), take(rows)], 3, 0,
         dict(covered_pass, **{"IO-UNDER-KLOCK-klock2": ["HOST-FAULT", "PASS"],
                               "RAW-UNDER-KLOCK-klock2": ["HOST-FAULT", "HOST-FAULT", "PASS"]})),
    ]
    good = sum(check(rows, *c) for c in cases)
    rule = getattr(rows, "LATE_BOUND_MS", None), getattr(rows, "LATE_TAKES", None)
    frozen = rule == (BOUND_MS, TAKES)
    print(("PASS" if frozen else "FAIL") + f" ROWS-SELFTEST the rule's numbers in rows.py: bound and takes {rule}, "
          f"want ({BOUND_MS}, {TAKES})")
    total = len(cases) + 1
    good += frozen
    print(f"ROWS-SELFTEST cases={total} {'ok' if good == total else f'failed={total - good}'}")
    return 0 if good == total else 1


if __name__ == "__main__":
    sys.exit(main())
