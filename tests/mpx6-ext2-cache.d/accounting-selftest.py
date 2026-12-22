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
  CHAIN-*     kernel/block's `waited_data`, which `reap` asks about each request awaited under the kernel lock: whether
              it was a file-data wait (K_UNDER_DATA) and whether it was a chain request of entries of more than one
              origin. Consecutive chain entries go to the disk as one request; waited for itself, that request is
              one wait, of a file's data when ANY entry carried a file's data, not only its first (an indirect block
              written just before the data block after it). Behind a synchronous request (S_BEHIND) a wait stays
              the waiter's, as before (#966): the cases named -TODAY pin that rule as it is, not as it should be,
              and check the third answer, a file's data waited for behind a request of another origin (counted
              apart, `behind-data`, and in no row's verdict). The ring is synthetic: each case's entries and their
              origins are listed in the case. CHAIN-REAP checks that `reap` asks `waited_data`.

  python3 -I -B tests/mpx6-ext2-cache.d/accounting-selftest.py LUPIN
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
USER = ROOT / "kernel/user/user.lu"
BLOCK = ROOT / "kernel/block/block.lu"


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


ORIGINS = ("O_OTHER", "O_MREAD", "O_MWRITE", "O_JNL", "O_FLUSH", "O_RAW", "O_USB", "O_DATA")
# Synthetic requests, by the frame address `f` the cases pass: their entries' origins in order. Entry i of frame f is
# at address f * 16 + i; frame 9's entry 1 is a ring frame never taken (address 0), whose words, as on the machine,
# cannot be read: the stub traps.
RING = {1: ("O_MWRITE", "O_DATA"), 2: ("O_DATA", "O_DATA"), 3: ("O_JNL", "O_MWRITE"), 4: ("O_MWRITE", "O_MWRITE"),
        5: ("O_DATA", "O_MWRITE"), 6: ("O_MWRITE", "O_MWRITE", "O_DATA"), 9: ("O_MWRITE", None, "O_DATA")}
# (name, f, n, own, o, behind, want data, want mixed): waited_data(f, 0, n, own, o, behind)
# (name, f, n, own, o, behind, want data, want mixed, want hidden): waited_data(f, 0, n, own, o, behind)
CHAIN = (
    ("CHAIN-META-THEN-DATA metadata first, a file's data second, waited for itself: a data wait, mixed",
     1, 2, "O_MWRITE", "O_MWRITE", "0", True, True, False),
    ("CHAIN-DATA-ONLY a file's data in both: a data wait, not mixed", 2, 2, "O_DATA", "O_DATA", "0", True, False,
     False),
    ("CHAIN-JOURNAL-THEN-META the journal's then metadata: no data wait, mixed", 3, 2, "O_JNL", "O_JNL", "0", False,
     True, False),
    ("CHAIN-META-ONLY metadata in both: neither", 4, 2, "O_MWRITE", "O_MWRITE", "0", False, False, False),
    ("CHAIN-DATA-THEN-META a file's data first: a data wait, mixed", 5, 2, "O_DATA", "O_DATA", "0", True, True, False),
    ("CHAIN-DATA-LAST of three: a data wait, mixed", 6, 3, "O_MWRITE", "O_MWRITE", "0", True, True, False),
    ("CHAIN-ONE-ENTRY its first entry alone decides", 1, 1, "O_MWRITE", "O_MWRITE", "0", False, False, False),
    # The next two pin TODAY's rule for a wait behind a synchronous request (#966), not a desired one: the waiter's
    # origin decides, and a file's data the request carried is only counted apart, as file data waited for behind.
    ("CHAIN-BEHIND-META-READ-TODAY behind a metadata read: the waiter's wait, not a data wait; its file data counted "
     "as behind", 1, 2, "O_MWRITE", "O_MREAD", "O_MREAD + 1", False, True, True),
    ("CHAIN-ALONE-BEHIND-META-READ-TODAY one file-data request behind a metadata read: the waiter's wait, not a data "
     "wait; counted as behind", 2, 1, "O_DATA", "O_MREAD", "O_MREAD + 1", False, False, True),
    ("CHAIN-BEHIND-DATA behind a file's data write: the waiter's data wait", 4, 2, "O_MWRITE", "O_DATA", "O_DATA + 1",
     True, False, False),
    ("CHAIN-DATA-BEHIND-DATA a file's data behind a file's data write: a data wait, not hidden", 1, 2, "O_MWRITE",
     "O_DATA", "O_DATA + 1", True, True, False),
    ("CHAIN-RING-HOLE an entry whose ring frame was never taken is passed over", 9, 3, "O_MWRITE", "O_MWRITE", "0",
     True, True, False),
)


def constants(source, names):
    out = {}
    for n in names:
        m = re.search(rf"^(?:pub )?const {n}: u64 = (\d+)\b", source, re.M)
        if not m:
            return None, f"kernel/block/block.lu has no literal const {n}"
        out[n] = int(m[1])
    return out, None


def chain_program():
    """(the program text: the real `waited_data` on the synthetic ring, None) or (None, why)."""
    src = BLOCK.read_text()
    body = function(src, "waited_data")
    if body is None:
        return None, "kernel/block/block.lu does not define fn waited_data: reap decides by a request's first entry alone"
    c, why = constants(src, ORIGINS + ("E_TAG",))
    if c is None:
        return None, why
    decl = "".join(f"const {k}: u64 = {v}\n" for k, v in c.items())
    arms = []
    for f, entries in sorted(RING.items()):
        for i, o in enumerate(entries):
            if o is not None:
                arms.append(f"    if e == {f * 16 + i} {{ return {o} }}\n")
    ring = (f"fn ch_entry(f: u64, seq: u64) -> u64 {{\n    if f == 9 && seq == 1 {{ return 0 }}\n    f * 16 + seq\n}}\n"
            f"fn origin(e: u64) -> u64 {{\n{''.join(arms)}    999\n}}\n"
            f"fn ew(e: u64, w: u64) -> u64 {{\n    if e == 0 {{\n        let one: u64 = 1\n        return e - one\n    }}\n"
            f"    if w != E_TAG {{ return 0 }}\n    (e << 16) | (origin(e) << 8) | 1\n}}\n")
    return decl + ring + body, None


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
        prog, why = chain_program()
        for name, f, n, own, o, behind, data, mixed, hidden in CHAIN:
            total += 1
            if prog is None:
                print(f"FAIL ACCOUNTING-SELFTEST {name}: {why}")
                continue
            call = f"waited_data({f}, 0, {n}, {own}, {o}, {behind})"
            check = (f"fn main() -> int {{\n    let (data, mixed, hidden) = {call}\n"
                     f"    if {'!' if data else ''}data {{ return 1 }}\n"
                     f"    if {'!' if mixed else ''}mixed {{ return 2 }}\n"
                     f"    if {'!' if hidden else ''}hidden {{ return 3 }}\n    0\n}}\n")
            good += run(lupin, name, prog + check, tmp)
        total += 1
        reap = function(BLOCK.read_text(), "reap")
        asks = reap is not None and "waited_data(" in reap
        print(f"{'PASS' if asks else 'FAIL'} ACCOUNTING-SELFTEST CHAIN-REAP kernel/block's reap "
              + ("asks waited_data" if asks else "does not ask waited_data"))
        good += asks
    print(f"ACCOUNTING-SELFTEST cases={total} {'ok' if good == total else f'failed={total - good}'}")
    return 0 if good == total else 1


if __name__ == "__main__":
    sys.exit(main())
