#!/usr/bin/env python3
"""pax#957's hold build: kernel/block of a COPY of kernel/ made to hold each FLUSH's completion, two counts and the
hold itself on /proc/pax-io.

  flush-hold.py [--hold-ms N] KERNEL_DIR   apply to KERNEL_DIR/block/block.lu and KERNEL_DIR/procfs/procfs.lu (a
                                           copy; never the checkout's kernel/); N 1000 unless given
  flush-hold.py --runtime KERNEL_DIR       the same edits, each hold read from the kernel command line instead
                                           (the wait record's boots, tests/mpx6-ext2-cache.d/waitrec.py)
  flush-hold.py --selftest                 the edits on a small kernel made up here, and on this checkout's, nothing written

tests/mpx6-ext2-cache builds the klockhold boot's kernel (kmain_console) from that copy. Every edit is made at an
anchor that must be found exactly once, inside the named function, or the script exits 1 and nothing is written:

  - `hand` notes a FLUSH's release, N ms after its hand-over (the disk's request frame's word 78 for the request off
    the lock; a module word for a synchronous one);
  - `reap` does not take a held FLUSH as over before its release, polled or forced;
  - `waited` (the driver's wait, renamed `waited_driver`, then the hold) spins out what is left of the hold under the
    lock, so a forced reap and a synchronous FLUSH wait the whole of it;
  - `gap`'s spin goes on while the hold is ahead (within its own bound), and sees the request over only after it;
  - two counts, printed after /proc/pax-io's io-late pairs: `held`, the FLUSHes released 64 ms or more after their
    hand-over, and `victim`, the requests awaited under the kernel lock while `settle_disks` runs (`victim`'s path
    and no other: `count_under` while it runs; the shipped `settle_disks` renamed `settle_disks_all`); then
    `hold-ms`, the build's own N, so a row names the hold its kernel has and not one it assumes.

The disk's one request slot stays busy for the whole hold, as a host slow to flush the guest's image keeps it. Nothing
else changes; the shipped kernel/ is never patched.

--runtime (pax#957's wait record): FH_MS becomes `pax.fhold=MS` from the kernel command line (0 when absent), and one
more hold is added, `pax.mrhold=MS`: a SYNCHRONOUS METADATA READ (kernel/block's `request` with origin O_MREAD, noted
just before its hand-over) held that long after its hand-over in the same way, under the lock. The io-late line then
states both, `hold-ms` and `mread-ms`, and `mread-held`, the reads released FH_HELD_MS or more after their hand-over.
Without --runtime the output is the witness's, byte for byte.
"""
import hashlib
import re
import sys
from pathlib import Path

HOLD_MS = 1000  # the witness's (tests/mpx6-ext2-cache.d/rows.py's HOLD_MS)
# the witness's text, frozen: --runtime is made from it and must leave it as it is
WITNESS_SHA256 = "cbc6defa2427c2758276187aa142e9eb15ce7ed2d9097aa613e85fa7abf18435"

WITNESS = '''
// --- pax#957's witness (tests/mpx6-ext2-cache.d/flush-hold.py): a test build only --------------------------------
// Each FLUSH's completion held FH_MS after its hand-over: the disk's one request slot stays busy for it, as a host
// slow to flush its image would keep it. `held` counts the FLUSHes released FH_HELD_MS or more after their hand-over;
// `victim` the requests awaited under the lock while `settle_disks` runs (`victim`'s path alone).
const FH_MS: u64 = @HOLD@
const FH_HELD_MS: u64 = 64
const AIO_FH: u64 = 78 // the request frame's held FLUSH: its release (TSC), 0 none
var fh_sync_until: u64 = 0 // a synchronous FLUSH's release (TSC), 0 none
var fh_sync_t0: u64 = 0 // and its hand-over
var fh_held_n: u64 = 0
var fh_victim_n: u64 = 0
var fh_settling: u64 = 0

fn fh_cycles(ms: u64) -> u64 {
    identity.hz() / 1000 * ms
}

/// A request handed over: a FLUSH's release noted, FH_MS on (none without the TSC's rate).
fn fh_hand(disk: u64, r: u64) {
    let held = rd(r) == vblk.T_FLUSH && FH_MS != 0 && identity.hz() != 0
    let until = if held { tsc() + fh_cycles(FH_MS) } else { 0 }
    if r == dw(disk, D_AIO) {
        wr(r + AIO_FH * 8, until)
    } else {
        // # Safety: scalar module vars, under the kernel lock (a synchronous request is waited for under it).
        unsafe {
            fh_sync_until = until
            fh_sync_t0 = tsc()
        }
    }
}

/// Whether request frame `f`'s request is a FLUSH still held.
fn fh_ahead(f: u64) -> bool {
    let until = rd(f + AIO_FH * 8)
    until != 0 && tsc() < until
}

/// Before a gap gives the lock back: the held FLUSH's release, for its spin (0 none).
fn fh_watch(disk: u64) -> u64 {
    let f = dw(disk, D_AIO)
    if f == 0 || dw(disk, D_AIOBUSY) == 0 { 0 } else { rd(f + AIO_FH * 8) }
}

/// The driver's wait, then a held FLUSH's hold spun out (under the lock), the FLUSH counted when released
/// FH_HELD_MS or more after its hand-over.
fn waited(disk: u64, r: u64) -> u64 {
    let s = waited_driver(disk, r)
    let aio = r == dw(disk, D_AIO)
    // # Safety: scalar module vars, under the kernel lock.
    let until = if aio { rd(r + AIO_FH * 8) } else { unsafe { fh_sync_until } }
    if until != 0 {
        while tsc() < until {
            // # Safety: boot/sched.S's PAUSE; RET.
            unsafe { pax_pause() }
        }
        // # Safety: as above.
        let t0 = if aio { rd(r + AIO_T0 * 8) } else { unsafe { fh_sync_t0 } }
        if tsc() - t0 >= fh_cycles(FH_HELD_MS) {
            // # Safety: as above.
            unsafe { fh_held_n += 1 }
        }
        if aio {
            wr(r + AIO_FH * 8, 0)
        } else {
            // # Safety: as above.
            unsafe { fh_sync_until = 0 }
        }
    }
    s
}

/// A wait under the lock (`count_under`): counted in `victim` while `settle_disks` runs.
fn fh_under() {
    // # Safety: scalar module vars, under the kernel lock.
    unsafe {
        if fh_settling != 0 {
            fh_victim_n += 1
        }
    }
}

fn fh_settle(on: u64) {
    // # Safety: as above.
    unsafe { fh_settling = on }
}

/// `victim`'s wait for every disk's requests (the shipped `settle_disks`, renamed), its waits under the lock counted.
fn settle_disks() {
    fh_settle(1)
    settle_disks_all()
    fh_settle(0)
}

/// The witness's counts since the boot: (held, victim).
pub fn fh_counts() -> (u64, u64) {
    // # Safety: as above.
    unsafe { (fh_held_n, fh_victim_n) }
}

/// The build's hold, FH_MS: what the io-late line says, so no reader assumes it.
pub fn fh_hold_ms() -> u64 {
    FH_MS
}
'''

# --runtime: the holds from the kernel command line, and the synchronous metadata read's hold
RUNTIME_HEAD = """var fh_rt_init: u64 = 0 // --runtime: the command line read once (1)
var fh_rt_fh: u64 = 0 // pax.fhold's MS
var fh_rt_mr: u64 = 0 // pax.mrhold's MS
var fh_req_origin: u64 = 255 // the synchronous request's origin, noted before its hand-over (255 none)
var fh_mr_n: u64 = 0
var fh_sync_mr: u64 = 0 // the synchronous request held is a metadata read (1)

/// A command-line word's whole number of milliseconds (`pax.fhold=MS`), 0 when absent or not digits alone.
fn fh_word(w: str) -> u64 {
    let (a, n) = boot_info.cmdline_value(w)
    if n == 0 || n > 6 {
        return 0
    }
    var v: u64 = 0
    var k: u64 = 0
    while k < n {
        // # Safety: a byte of Limine's command line, inside the word found (kernel/boot_info's `cmdline_value`).
        let d = unsafe { ((a + k) as *u8).read_volatile() as u64 }
        if d < 48 || d > 57 {
            return 0
        }
        v = v * 10 + (d - 48)
        k += 1
    }
    v
}

fn fh_rt() {
    // # Safety: scalar module vars, under the kernel lock (every hand-over is made holding it).
    unsafe {
        if fh_rt_init == 0 {
            fh_rt_fh = fh_word("pax.fhold")
            fh_rt_mr = fh_word("pax.mrhold")
            fh_rt_init = 1
        }
    }
}

/// The FLUSH hold, from `pax.fhold` (0 none).
fn fh_ms() -> u64 {
    fh_rt()
    // # Safety: as `fh_rt`.
    unsafe { fh_rt_fh }
}

/// The synchronous metadata read's hold, from `pax.mrhold` (0 none).
pub fn fh_mread_ms() -> u64 {
    fh_rt()
    // # Safety: as `fh_rt`.
    unsafe { fh_rt_mr }
}

/// `request`'s origin, just before its hand-over.
fn fh_note(o: u64) {
    // # Safety: as `fh_rt`.
    unsafe { fh_req_origin = o }
}

/// The synchronous metadata reads released FH_HELD_MS or more after their hand-over.
pub fn fh_mread_held() -> u64 {
    // # Safety: as `fh_rt`.
    unsafe { fh_mr_n }
}
"""
RUNTIME_HAND = """/// A request handed over: a FLUSH's release noted, fh_ms() on, and a synchronous metadata read's, fh_mread_ms() on
/// (none without the TSC's rate).
fn fh_hand(disk: u64, r: u64) {
    let fl = rd(r) == vblk.T_FLUSH && fh_ms() != 0 && identity.hz() != 0
    // # Safety: as `fh_rt`.
    let ro = unsafe { fh_req_origin }
    let mr = r != dw(disk, D_AIO) && rd(r) == vblk.T_IN && ro == O_MREAD && fh_mread_ms() != 0 && identity.hz() != 0
    let until = if fl { tsc() + fh_cycles(fh_ms()) } else if mr { tsc() + fh_cycles(fh_mread_ms()) } else { 0 }
    if r == dw(disk, D_AIO) {
        wr(r + AIO_FH * 8, until)
    } else {
        // # Safety: scalar module vars, under the kernel lock (a synchronous request is waited for under it).
        unsafe {
            fh_sync_until = until
            fh_sync_t0 = tsc()
            fh_sync_mr = if mr { 1 } else { 0 }
            fh_req_origin = 255
        }
    }
}
"""
RUNTIME_EDITS = (
    ("request", "hand(disk, r)", "before", "    fh_note(origin) // pax#957 wait record: the hold's origin\n", "first"),
)

# block.lu: (function, anchor line (stripped), where: before|after|replace, text, which: first|last)
EDITS = (
    ("hand", "fn hand(disk: u64, r: u64) {", "after", "    fh_hand(disk, r) // pax#957 witness\n", "first"),
    ("waited", "fn waited(disk: u64, r: u64) -> u64 {", "replace",
     "fn waited_driver(disk: u64, r: u64) -> u64 { // pax#957 witness: `waited` holds a FLUSH after it\n", "first"),
    ("reap", "if !force && !done && !lost(disk, f) {", "before",
     "    if done && fh_ahead(f) { done = false } // pax#957 witness: a held FLUSH is not over\n", "first"),
    ("gap", "let (h1, h2) = probe(disk)", "after", "    let fh_gap = fh_watch(disk) // pax#957 witness\n", "first"),
    ("gap", "while what & SOON == 0 && !done_at(drv, h1, h2) {", "replace",
     "    while what & SOON == 0 && (!done_at(drv, h1, h2) || tsc() < fh_gap) { // pax#957 witness: a held FLUSH is not over\n", "first"),
    ("gap", "let seen = if done_at(drv, h1, h2) { tsc() } else { 0 }", "replace",
     "    let seen = if done_at(drv, h1, h2) && tsc() >= fh_gap { tsc() } else { 0 } // pax#957 witness\n", "first"),
    ("count_under", "kbump(K_UNDER, 1)", "before", "    fh_under() // pax#957 witness\n", "first"),
    ("settle_disks", "fn settle_disks() {", "replace",
     "fn settle_disks_all() { // pax#957 witness: `settle_disks` marks its waits as `victim`'s\n", "first"),
)

# procfs.lu: after the io-late line's longest-us pair, the witness's two counts and its hold (a unique line)
PROCFS_AT = "    n = put_dec(base, n, block.lat(block.LAT_LONGEST_US))\n"
PROCFS_ADD = ("    let (fh_h, fh_v) = block.fh_counts() // pax#957 witness (tests/mpx6-ext2-cache.d/flush-hold.py)\n"
              "    n = put_s(base, n, \" held \")\n"
              "    n = put_dec(base, n, fh_h)\n"
              "    n = put_s(base, n, \" victim \")\n"
              "    n = put_dec(base, n, fh_v)\n"
              "    n = put_s(base, n, \" hold-ms \")\n"
              "    n = put_dec(base, n, block.fh_hold_ms())\n")
PROCFS_RT = ("    n = put_s(base, n, \" mread-ms \") // pax#957 wait record (flush-hold.py --runtime)\n"
             "    n = put_dec(base, n, block.fh_mread_ms())\n"
             "    n = put_s(base, n, \" mread-held \")\n"
             "    n = put_dec(base, n, block.fh_mread_held())\n")


def span(lines, name):
    """The [first, last] line indices of top-level `fn name(` (pub or not) through its closing `}` at column 0."""
    starts = [i for i, l in enumerate(lines) if re.match(rf"^(pub )?fn {re.escape(name)}\(", l)]
    if len(starts) != 1:
        raise ValueError(f"fn {name}: {len(starts)} definitions")
    for j in range(starts[0] + 1, len(lines)):
        if lines[j].rstrip("\n") == "}":
            return starts[0], j
    raise ValueError(f"fn {name}: no closing brace")


HAND_RE = re.compile(r"/// A request handed over: .*?\nfn fh_hand\(disk: u64, r: u64\) \{\n.*?\n\}\n", re.S)
HELD_LINE = "            unsafe { fh_held_n += 1 }\n"
HELD_RT = "            unsafe { if !aio && fh_sync_mr != 0 { fh_mr_n += 1 } else { fh_held_n += 1 } }\n"


def runtime_text(witness):
    """The witness's text in its --runtime form: FH_MS read from `pax.fhold`, the metadata read's hold added."""
    if witness.count("const FH_MS: u64 = @HOLD@\n") != 1 or len(HAND_RE.findall(witness)) != 1 or \
            witness.count(HELD_LINE) != 1:
        raise ValueError("the witness's text has changed: its runtime form cannot be made")
    w = witness.replace("const FH_MS: u64 = @HOLD@\n", RUNTIME_HEAD)
    w = HAND_RE.sub(lambda m: RUNTIME_HAND, w)
    w = w.replace(HELD_LINE, HELD_RT)
    return re.sub(r"\bFH_MS\b", "fh_ms()", w)


def apply(block, procfs, hold, runtime=False):
    """(block.lu, procfs.lu) with the witness, FLUSHes held `hold` ms (or, `runtime`, each hold read from the kernel
    command line): the new texts, or ValueError naming the anchor that failed."""
    if "fh_hand(" in block or "fh_counts" in procfs:
        raise ValueError("already has the witness")
    if not isinstance(hold, int) or hold < 0:
        raise ValueError(f"the hold {hold!r} is not a whole number of milliseconds")
    if "fn tsc() -> u64 {" not in block or "use identity" not in block or "AIO_T0" not in block:
        raise ValueError("no request latency words (pax#957's io-late line) to build on")
    if runtime:
        uses = [l for l in block.splitlines(keepends=True) if l.startswith("use identity")]
        if len(uses) != 1 or "use boot_info" in block:
            raise ValueError("--runtime: `use identity` not found once, or block already uses boot_info")
        block = block.replace(uses[0], uses[0] + "use boot_info // pax#957 wait record (flush-hold.py --runtime)\n", 1)
    lines = block.splitlines(keepends=True)
    planned = []
    for name, anchor, where, add, which in EDITS + (RUNTIME_EDITS if runtime else ()):
        a, b = span(lines, name)
        hits = [i for i in range(a, b + 1) if lines[i].strip() == anchor]
        if not hits or (which == "first" and len(hits) != 1):
            raise ValueError(f"fn {name}: anchor {anchor!r} found {len(hits)} times")
        planned.append((hits[0] if which == "first" else hits[-1], where, add))
    for i, where, add in sorted(planned, key=lambda p: p[0], reverse=True):
        if where == "after":
            lines.insert(i + 1, add)
        elif where == "before":
            lines.insert(i, add)
        else:
            lines[i] = add
    if procfs.count(PROCFS_AT) != 1:
        raise ValueError(f"procfs: the io-late line's last pair found {procfs.count(PROCFS_AT)} times")
    witness = runtime_text(WITNESS) if runtime else WITNESS.replace("@HOLD@", str(hold))
    return "".join(lines) + witness, procfs.replace(PROCFS_AT, PROCFS_AT + PROCFS_ADD + (PROCFS_RT if runtime else ""))


SHAPE_BLOCK = (
    "use timer\nuse identity\nconst AIO_T0: u64 = 76\n"
    "fn tsc() -> u64 {\n    0\n}\n"
    "fn count_under(disk: u64, o: u64) {\n    kbump(K_UNDER, 1)\n}\n"
    "fn hand(disk: u64, r: u64) {\n    x\n}\n"
    "fn request(d: u64, op: u64) -> u64 {\n    let origin = o\n    hand(disk, r)\n    0\n}\n"
    "fn waited(disk: u64, r: u64) -> u64 {\n    if a {\n        b\n    } else {\n        c\n    }\n}\n"
    "fn reap(disk: u64, force: bool) -> bool {\n    var done = d\n    if !force && !done && !lost(disk, f) {\n        return false\n"
    "    }\n    true\n}\n"
    "fn settle_disks() {\n    var k: u64 = 0\n    while k < disks() {\n        k += 1\n    }\n}\n"
    "pub fn gap(what: u64) -> bool {\n    let (h1, h2) = probe(disk)\n    while what & SOON == 0 && !done_at(drv, h1, h2) {\n"
    "        p\n    }\n    let seen = if done_at(drv, h1, h2) { tsc() } else { 0 }\n    true\n}\n")
SHAPE_PROCFS = "fn pax_cpus() {\n    n = put_dec(base, n, block.lat(block.LAT_LONGEST_US))\n    n = put_b(base, n, 10)\n}\n"


def selftest():
    """The edits against a small block.lu and procfs.lu of the same shapes, then each anchor broken in turn, every
    occurrence inside its function (a planted miss): each must be refused, and a second application, a tree without
    the latency words and a negative hold too."""
    bad = []
    try:
        blk, pfs = apply(SHAPE_BLOCK, SHAPE_PROCFS, 100)
    except ValueError as e:
        return [f"the good shape refused: {e}"]
    for want in ("    fh_hand(disk, r) // pax#957 witness\n", "fn waited_driver(disk: u64, r: u64) -> u64 {",
                 "fn waited(disk: u64, r: u64) -> u64 {\n    let s = waited_driver(disk, r)",
                 "    if done && fh_ahead(f) { done = false }", "    let fh_gap = fh_watch(disk)",
                 "while what & SOON == 0 && (!done_at(drv, h1, h2) || tsc() < fh_gap) {", "if done_at(drv, h1, h2) && tsc() >= fh_gap",
                 "    fh_under() // pax#957 witness\n    kbump(K_UNDER, 1)", "const FH_MS: u64 = 100\n",
                 "fn settle_disks_all() {", "fn settle_disks() {\n    fh_settle(1)\n    settle_disks_all()\n"):
        if want not in blk:
            bad.append("missing " + want.strip().splitlines()[0])
    a, b = span(blk.splitlines(keepends=True), "reap")
    body = blk.splitlines()[a:b + 1]
    i = next(k for k, l in enumerate(body) if l.strip() == "if !force && !done && !lost(disk, f) {")
    if not body[i - 1].strip().startswith("if done && fh_ahead(f)"):
        bad.append("the reap line is not just before the poll's return")
    if "block.fh_counts()" not in pfs or pfs.index("block.fh_counts()") < pfs.index("LAT_LONGEST_US"):
        bad.append("procfs's pairs are not after longest-us")
    if '" hold-ms "' not in pfs or "block.fh_hold_ms()" not in pfs or "pub fn fh_hold_ms() -> u64 {" not in blk:
        bad.append("the io-late line does not state the build's own hold (hold-ms)")
    if HOLD_MS != 1000:
        bad.append(f"the default hold is {HOLD_MS} ms, not the witness's 1,000")
    if "const FH_MS: u64 = 0\n" not in apply(SHAPE_BLOCK, SHAPE_PROCFS, 0)[0]:
        bad.append("a hold of 0 ms is not written as given")
    if hashlib.sha256(WITNESS.encode()).hexdigest() != WITNESS_SHA256:
        bad.append("the witness's text is not as frozen (WITNESS_SHA256): the witness changed")
    for word in ("fh_word", "pax.fhold", "mread", "boot_info", "fh_note"):
        if word in blk or word in pfs:
            bad.append(f"the witness form names the runtime's {word}")
    try:
        rb, rp = apply(SHAPE_BLOCK, SHAPE_PROCFS, HOLD_MS, runtime=True)
    except ValueError as e:
        rb, rp = "", ""
        bad.append(f"the runtime form refused: {e}")
    for want in ("use boot_info", 'fh_word("pax.fhold")', 'fh_word("pax.mrhold")', "fh_note(origin)",
                 "fn fh_hand(disk: u64, r: u64) {\n    let fl = ", "ro == O_MREAD", "fh_mr_n += 1",
                 "pub fn fh_hold_ms() -> u64 {\n    fh_ms()\n}", "fh_mread_ms()", "fh_mread_held()"):
        if want not in rb + rp:
            bad.append("the runtime form lacks " + want.splitlines()[0])
    if re.search(r"\bFH_MS\b", rb) or "const FH_MS" in rb:
        bad.append("the runtime form still holds FH_MS")
    if rb:
        rl = rb.splitlines()
        i = rl.index("    hand(disk, r)")
        if not rl[i - 1].strip().startswith("fh_note(origin)"):
            bad.append("the origin is not noted just before request's hand-over")
    if rp and rp.index("mread-ms") < rp.index("hold-ms"):
        bad.append("mread-ms is not after hold-ms")
    for what, args in (("the runtime form twice", (rb, rp, HOLD_MS, True)),
                       ("a request without its hand-over", (SHAPE_BLOCK.replace("    hand(disk, r)\n    0", "    0"),
                                                             SHAPE_PROCFS, HOLD_MS, True))):
        try:
            apply(*args)
            bad.append(f"{what} was not refused")
        except ValueError:
            pass
    for name, anchor, *_ in EDITS:
        src = SHAPE_BLOCK.splitlines(keepends=True)
        a, b = span(src, name)
        for i in range(a, b + 1):
            if src[i].strip() == anchor:
                src[i] = src[i].replace(anchor, anchor + " broken")
        try:
            apply("".join(src), SHAPE_PROCFS, 100)
            bad.append(f"a missing {name} anchor {anchor!r} was not refused")
        except ValueError:
            pass
    # the kernel as it is, not only its shape: the edits must find their places in this checkout too, in both forms
    kernel = Path(__file__).resolve().parents[2] / "kernel"
    for runtime in (False, True):
        try:
            real, _p = apply((kernel / "block/block.lu").read_text(), (kernel / "procfs/procfs.lu").read_text(), HOLD_MS, runtime)
            if real.count("// pax#957 witness") < len(EDITS):
                bad.append("this checkout's kernel/block lacks an edit")
        except (ValueError, OSError) as e:
            bad.append(f"this checkout's kernel, {'the runtime form' if runtime else 'the witness'}: {e}")
    for what, args in (("a second application", (blk, pfs, 100)),
                       ("procfs without the io-late pair", (SHAPE_BLOCK, SHAPE_PROCFS.replace("LAT_LONGEST_US", "X"), 100)),
                       ("a tree without the latency words", (SHAPE_BLOCK.replace("use identity\n", ""), SHAPE_PROCFS, 100)),
                       ("a negative hold", (SHAPE_BLOCK, SHAPE_PROCFS, -1))):
        try:
            apply(*args)
            bad.append(f"{what} was not refused")
        except ValueError:
            pass
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("flush-hold selftest: FAIL " + b)
        print(f"flush-hold selftest: {'FAIL' if bad else 'ok'} ({len(EDITS)} anchors, each refused when missing, tried on this checkout's kernel)")
        return 1 if bad else 0
    args = argv[1:]
    hold, runtime = HOLD_MS, False
    if len(args) == 3 and args[0] == "--hold-ms" and args[1].isdigit():
        hold, args = int(args[1]), args[2:]
    elif len(args) == 2 and args[0] == "--runtime":
        runtime, args = True, args[1:]
    if len(args) != 1:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    kdir = Path(args[0])
    bp, pp = kdir / "block" / "block.lu", kdir / "procfs" / "procfs.lu"
    try:
        blk, pfs = apply(bp.read_text(), pp.read_text(), hold, runtime)
    except (ValueError, OSError) as e:
        print(f"flush-hold: {kdir}: {e}", file=sys.stderr)
        return 1
    bp.write_text(blk)
    pp.write_text(pfs)
    if runtime:
        print(f"flush-hold: {kdir}: {len(EDITS) + len(RUNTIME_EDITS)} edits, the witness in its runtime form: each "
              "FLUSH held pax.fhold ms, each synchronous metadata read pax.mrhold ms (0 when not given)")
    else:
        print(f"flush-hold: {kdir}: {len(EDITS)} edits, the witness, its two counts and its hold; each FLUSH held "
              f"{hold} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
