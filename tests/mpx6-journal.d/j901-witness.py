#!/usr/bin/env python3
"""pax#901's witness build: kernel/block of a COPY of kernel/ given test-only witness lines and words.

  j901-witness.py KERNEL_DIR      apply to KERNEL_DIR/block/block.lu (a copy; never the checkout's kernel/)
  j901-witness.py --selftest

tests/mpx6-journal builds the J901 rows' kernel (kmain_console) from that copy. Every edit is made at an anchor
that must be found exactly once, inside the named function, or the script exits 1 and nothing is written:

  - each failed command at its completion, in the three places the block layer finishes one (`request`, R;
    `flush`, F; `reap`, Q), says so: `J901W fail site=R|F|Q op=in|out|flush dev=NAME sector=S n=N origin=O
    chain=C data=D`, then `J901W books dev=NAME errors=E plan=P faults=J claim=K` for every device on that disk
    (E the device's error count, P its checked planning read errors, J device word 41, K its claim). At R and F
    the line comes after the error is counted, at Q before the request's buffers or chain entries are settled;
    a command that succeeds prints nothing;
  - four words of the kernel command line, each off unless given: `j901.nop1` (no call starts as P1: every
    read and write of a file is made under the kernel lock), `j901.synchand` (the clock hand writes dirty file
    data itself rather than queue it), `j901.wb` (the cache's policy write-back from the first call on, as
    kernel/fstab sets it for a mounted root) and `j901.nochain` (no disk gets its chain ring: every request
    synchronous).

Nothing else changes. The words select paths the shipped kernel has; the lines only report.
"""
import re
import sys
from pathlib import Path

USE = "use timer\n"

WITNESS = '''
// --- pax#901's witness (tests/mpx6-journal.d/j901-witness.py): a test build only --------------------------

/// A failed command at its completion: where (1 R, 2 F, 3 Q), what, and the books of every device on its disk.
fn j901w(site: u64, op: u64, d: u64, at: u64, n: u64, o: u64, flags: u64) {
    log.put("J901W fail site=")
    log.put(if site == 1 { "R" } else if site == 2 { "F" } else { "Q" })
    log.put(" op=")
    log.put(if op == vblk.T_IN { "in" } else if op == vblk.T_OUT { "out" } else if op == vblk.T_FLUSH { "flush" } else { "other" })
    log.put(" dev=")
    put_name(d)
    log.put(" sector=")
    log.dec(at as int)
    log.put(" n=")
    log.dec(n as int)
    log.put(" origin=")
    log.dec(o as int)
    log.put(" chain=")
    log.dec((flags & 1) as int)
    log.put(" data=")
    log.dec(((flags >> 1) & 1) as int)
    log.end()
    let disk = dw(d, D_DISK)
    var x = disk
    while x < disk + DPD && x < count() {
        if present(x) {
            log.put("J901W books dev=")
            put_name(x)
            log.put(" errors=")
            log.dec(dw(x, D_ERRORS) as int)
            log.put(" plan=")
            log.dec(dw(x, D_PLAN_READ_ERRORS) as int)
            log.put(" faults=")
            log.dec(dw(x, 41) as int)
            log.put(" claim=")
            log.dec(dw(x, D_CLAIM) as int)
            log.end()
        }
        x += 1
    }
}

/// The flags `j901w` prints for a request finished at Q: 1 a chain's, 2 the cache's file data (AIO_DATA).
fn j901f(chain: bool, data: u64) -> u64 {
    let c = if chain { 1 } else { 0 }
    let k = if data != 0 { 2 } else { 0 }
    c | k
}
'''

# (function, anchor line (stripped), where: before|after|replace, text, which: first|last)
EDITS = (
    ("p1", "pub fn p1() -> bool {", "after",
     '    if boot_info.cmdline_has("j901.nop1") { return false } // pax#901 witness\n', "first"),
    ("p1_begin", "pub fn p1_begin(p1: bool) {", "after",
     '    if boot_info.cmdline_has("j901.wb") && base() != 0 { put_st(S_POLICY, WRITE_BACK) } // pax#901 witness\n',
     "first"),
    ("ring_frame", "fn ring_frame(disk: u64, k: u64) -> u64 {", "after",
     '    if boot_info.cmdline_has("j901.nochain") { return 0 } // pax#901 witness\n', "first"),
    ("hand_pick", "if wb && f & (B_DATA | B_META | B_JMETA) == B_DATA && queues(disk_of_slot(s)) {", "replace",
     '                if wb && !boot_info.cmdline_has("j901.synchand") && f & (B_DATA | B_META | B_JMETA) == B_DATA && '
     'queues(disk_of_slot(s)) { // pax#901 witness\n', "first"),
    ("request", "return neg(EIO)", "before",
     '        j901w(1, op, d, dw(d, D_START) + sector, n, origin, 0) // pax#901 witness\n', "last"),
    ("flush", "return neg(EIO)", "before",
     '        j901w(2, vblk.T_FLUSH, disk, 0, 0, O_FLUSH, 0) // pax#901 witness\n', "last"),
    ("reap", "if chain {", "before",
     '    if s != vblk.S_OK { j901w(3, op, d, rd(f + 8), rd(f + 16), own, j901f(chain, rd(f + AIO_DATA * 8))) }'
     ' // pax#901 witness\n', "first"),
)


def span(lines, name):
    """The [first, last] line indices of top-level `fn name(` (pub or not) through its closing `}` at column 0."""
    starts = [i for i, l in enumerate(lines) if re.match(rf"^(pub )?fn {re.escape(name)}\(", l)]
    if len(starts) != 1:
        raise ValueError(f"fn {name}: {len(starts)} definitions")
    for j in range(starts[0] + 1, len(lines)):
        if lines[j].rstrip("\n") == "}":
            return starts[0], j
    raise ValueError(f"fn {name}: no closing brace")


def apply(text):
    """`text` (block.lu) with the witness: the new text, or ValueError naming the anchor that failed."""
    if "j901w(" in text or "j901." in text:
        raise ValueError("already has the witness")
    lines = text.splitlines(keepends=True)
    planned = []
    for name, anchor, where, add, which in EDITS:
        a, b = span(lines, name)
        hits = [i for i in range(a, b + 1) if lines[i].strip() == anchor]
        if not hits or (which == "first" and len(hits) != 1):
            raise ValueError(f"fn {name}: anchor {anchor!r} found {len(hits)} times")
        planned.append((hits[0] if which == "first" else hits[-1], where, add))
    for i, where, add in sorted(planned, reverse=True):
        if where == "after":
            lines.insert(i + 1, add)
        elif where == "before":
            lines.insert(i, add)
        else:
            lines[i] = add
    out = "".join(lines)
    if out.count(USE) != 1:
        raise ValueError("no single `use timer` line to follow")
    out = out.replace(USE, USE + "use boot_info // pax#901 witness\n")
    return out + WITNESS


def selftest():
    """The edits against a small block.lu of the same shapes, then each anchor broken in turn, every occurrence
    inside its function (a planted miss): each must be refused, and a second application too."""
    base = (
        "use log\nuse timer\n"
        "fn ring_frame(disk: u64, k: u64) -> u64 {\n    zeroed()\n}\n"
        "pub fn p1() -> bool {\n    x\n}\n"
        "pub fn p1_begin(p1: bool) {\n    y\n}\n"
        "fn hand_pick(made: u64) -> u64 {\n"
        "                if wb && f & (B_DATA | B_META | B_JMETA) == B_DATA && queues(disk_of_slot(s)) {\n"
        "                }\n}\n"
        "fn request(d: u64) -> u64 {\n    if a {\n        return neg(EIO)\n    }\n"
        "    if s != vblk.S_OK {\n        return neg(EIO)\n    }\n    0\n}\n"
        "pub fn flush(d: u64) -> u64 {\n    if s != vblk.S_OK {\n        return neg(EIO)\n    }\n    0\n}\n"
        "fn reap(disk: u64, force: bool) -> bool {\n    if chain {\n        ch_reaped(f, true)\n    }\n}\n")
    bad = []
    try:
        out = apply(base)
    except ValueError as e:
        return [f"the good shape refused: {e}"]
    lines = out.splitlines()
    a, b = span([l + "\n" for l in lines], "request")
    body = lines[a:b + 1]
    last = max(i for i, l in enumerate(body) if l.strip() == "return neg(EIO)")
    if not body[last - 1].strip().startswith("j901w(1,") or sum(l.strip().startswith("j901w(") for l in body) != 1:
        bad.append("R's line is not just before the failure's return")
    for want in ("j901.nop1", "j901.wb", "j901.nochain", "j901.synchand", "j901w(2,", "j901w(3,", "use boot_info",
                 "fn j901w(", "fn j901f("):
        if want not in out:
            bad.append("missing " + want)
    for name, anchor, *_ in EDITS:
        src = base.splitlines(keepends=True)
        a, b = span(src, name)
        for i in range(a, b + 1):
            if src[i].strip() == anchor:
                src[i] = src[i].replace(anchor, anchor + " broken")
        try:
            apply("".join(src))
            bad.append(f"a missing {name} anchor was not refused")
        except ValueError:
            pass
    try:
        apply(out)
        bad.append("a second application was not refused")
    except ValueError:
        pass
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("j901-witness selftest: FAIL " + b)
        print(f"j901-witness selftest: {'FAIL' if bad else 'ok'} ({len(EDITS)} anchors, each refused when missing)")
        return 1 if bad else 0
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    path = Path(argv[1]) / "block" / "block.lu"
    try:
        out = apply(path.read_text())
    except ValueError as e:
        print(f"j901-witness: {path}: {e}", file=sys.stderr)
        return 1
    path.write_text(out)
    print(f"j901-witness: {path}: {len(EDITS)} edits and the witness")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
