#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/accounting-selftest.py — the kernel's own accounting code for the off-lock budgets, run on
synthetic inputs by the pinned reference interpreter (lupin), with no kernel, disk or QEMU.

Each case takes the code it tests out of the kernel's source as it stands, puts it in a small program of its own and
runs that program; one program a case, so a trap in one hides nothing in another. A case FAILs when its program
exits nonzero (a check's own number, or the interpreter's trap) or the code it needs is not in the source.

  BOUNDARY-*  the call number kernel/user's `serve` gives `budget_out_at` for a journal boundary's spent budget
              (the expression at that call site, with any function it calls): the raw system call number register
              plus one for a number up to 2^32 - 1, 0 above it. The register is the caller's: all ones must not
              overflow (wolf traps on overflow in every profile), and no number above the range is recorded.

  python3 -I -B tests/mpx6-ext2-cache.d/accounting-selftest.py LUPIN
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
USER = ROOT / "kernel/user/user.lu"


def function(source, name):
    """Top-level `fn name(` (pub or not) through its closing brace at column 0, or None."""
    m = re.search(rf"^(?:pub )?fn {re.escape(name)}\(.*?^\}}\n", source, re.M | re.S)
    return m.group(0) if m else None


def boundary_encoding():
    """(the program text defining `encode(nr)` as serve's BO_BOUNDARY call site computes it, None) or (None, why)."""
    src = USER.read_text()
    sites = re.findall(r"block\.budget_out_at\(block\.BO_BOUNDARY, ([^\n]*?)\)\s*//", src)
    if len(sites) != 1:
        return None, f"kernel/user/user.lu has {len(sites)} BO_BOUNDARY budget_out_at call sites, want 1"
    expr = sites[0]
    helpers = []
    for name in sorted(set(re.findall(r"\b([a-z_][a-z0-9_]*)\(", expr))):
        body = function(src, name)
        if body is None:
            return None, f"the BO_BOUNDARY call site calls {name}, which kernel/user/user.lu does not define"
        helpers.append(body)
    return "\n".join(helpers) + f"\nfn encode(nr: u64) -> u64 {{\n    {expr}\n}}\n", None


BOUNDARY = (
    ("BOUNDARY-IN-RANGE call numbers 0, 1 and 2^32 - 1 recorded as the number + 1", """
fn main() -> int {
    if encode(0) != 1 { return 1 }
    if encode(1) != 2 { return 2 }
    if encode(4294967295) != 4294967296 { return 3 }
    0
}
"""),
    ("BOUNDARY-PAST-RANGE call number 2^32 recorded as 0, no call", """
fn main() -> int {
    if encode(4294967296) != 0 { return 1 }
    0
}
"""),
    ("BOUNDARY-ALL-ONES call number 2^64 - 1 recorded as 0, without overflow", """
fn main() -> int {
    if encode(0xffffffffffffffff) != 0 { return 1 }
    0
}
"""),
)


def run(lupin, name, text, tmp):
    # a directory of its own: the interpreter takes every file of a directory as one module
    case = Path(tempfile.mkdtemp(dir=tmp))
    path = case / "main.lu"
    path.write_text(text)
    p = subprocess.run([lupin, str(path)], capture_output=True, text=True, timeout=60)
    ok = p.returncode == 0
    print(f"{'PASS' if ok else 'FAIL'} ACCOUNTING-SELFTEST {name}: exit {p.returncode}")
    if not ok:
        for line in (p.stdout + p.stderr).strip().splitlines()[:12]:
            print("    | " + line)
    return ok


def main():
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    lupin = sys.argv[1]
    good = total = 0
    with tempfile.TemporaryDirectory(prefix="ext2-accounting-") as tmp:
        prog, why = boundary_encoding()
        for name, main_text in BOUNDARY:
            total += 1
            if prog is None:
                print(f"FAIL ACCOUNTING-SELFTEST {name}: {why}")
                continue
            good += run(lupin, name, prog + main_text, tmp)
    print(f"ACCOUNTING-SELFTEST cases={total} {'ok' if good == total else f'failed={total - good}'}")
    return 0 if good == total else 1


if __name__ == "__main__":
    sys.exit(main())
