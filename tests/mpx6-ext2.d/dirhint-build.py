#!/usr/bin/env python3
"""The directory hints' test builds: a COPY of kernel/ whose kernel/ext2 holds the hints to fewer pages, so
dirhint.py's --build rows can pin what a lookup answers when its hints cannot be had (tests/mpx6-ext2's E17).

  dirhint-build.py KERNEL_DIR cap      every table and index frame together at most 2 pages (DH_CAP)
  dirhint-build.py KERNEL_DIR refuse   every hint page refused (DH_FLOOR above any machine's free frames)
  dirhint-build.py --selftest

Each edit is made at an anchor that must be found exactly once in KERNEL_DIR/ext2/ext2.lu, or the script exits 1
and nothing is written. A test build only: the shipped kernel/ is never patched.
"""
import sys
import tempfile
from pathlib import Path

MARK = "dirhint-build.py (tests/mpx6-ext2): a test build only"
EDITS = {
    "cap": ("const DH_CAP: u64 = 4096 //", f"const DH_CAP: u64 = 2 // {MARK};"),
    "refuse": ("const DH_FLOOR: u64 = 16384 //", f"const DH_FLOOR: u64 = 0xffffffffffffffff // {MARK};"),
}


def apply(kernel_dir, kind):
    path = Path(kernel_dir) / "ext2/ext2.lu"
    src = path.read_text()
    old, new = EDITS[kind]
    n = src.count(old)
    if n != 1:
        return f"{path}: the anchor `{old}` is there {n} times, want once"
    path.write_text(src.replace(old, new))
    return None


def selftest():
    ok = True
    root = Path(__file__).resolve().parents[2]
    for kind in EDITS:
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "ext2").mkdir()
            (Path(t) / "ext2/ext2.lu").write_text((root / "kernel/ext2/ext2.lu").read_text())
            why = apply(t, kind)
            got = (Path(t) / "ext2/ext2.lu").read_text()
            good = why is None and EDITS[kind][1] in got and EDITS[kind][0] not in got
            print(f"{'PASS' if good else 'FAIL'} DIRHINT-BUILD {kind}: {why or 'the anchor found once, edited'}")
            ok = ok and good
            again = apply(t, kind)  # a planted failure: the anchor gone, nothing written
            refused = again is not None and (Path(t) / "ext2/ext2.lu").read_text() == got
            print(f"{'PASS' if refused else 'FAIL'} DIRHINT-BUILD {kind}-again: "
                  f"{'a second edit refused' if refused else 'a second edit was not refused'}")
            ok = ok and refused
    return 0 if ok else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    if len(sys.argv) != 3 or sys.argv[2] not in EDITS:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        sys.exit(2)
    why = apply(sys.argv[1], sys.argv[2])
    if why:
        print(why, file=sys.stderr)
        sys.exit(1)
