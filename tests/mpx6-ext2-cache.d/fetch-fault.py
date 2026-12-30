#!/usr/bin/env python3
"""The fetch-fault build: a COPY of kernel/ in which a read's inode block fails part-way through one call, so a row can
pin what the read answers then (tests/mpx6-ext2-cache's FETCH-EIO).

  fetch-fault.py KERNEL_DIR   apply to KERNEL_DIR's files, tree, volume, ext2 and block modules (a copy; never the
                              checkout's kernel/)
  fetch-fault.py --selftest

With `pax.ffino=N` on the kernel command line, the first read(2) or pread(2) of inode N of a volume to reach its copy
with the page at its offset already resident fails the inode's block there: just before kernel/files' `file_read`
hands the call to kernel/tree's `read` (after the call's size check, its first fetch of the inode). The inode table
block holding inode N has its buffer given back when it is clean, and from then on every read of that block from the
disk fails, as a disk answering EIO would: one in place (kernel/block's `cached`) and one through the disk's queue
(`reap`; a read asks for its inode there first since pax#970, and the row would have found a healthy disk). One line
says so:

  fetchfault: inode N block B fails from now (its buffer given back clean)
  fetchfault: inode N block B fails from now (not cached)
  fetchfault: inode N block B dirty: not failed           (nothing done; the row fails on it)

The page-resident condition keeps a read that waits for its pages off the lock (kernel/block's AGAIN, the call run
again) from being counted twice, and keeps the fault off a read whose copy would need the inode's block map. The call
goes on: whatever it asks of the inode from there finds the block failing, and so does every later call. Without the
word nothing changes. Every edit is made at an anchor that must be found exactly once inside the named function, or
the script exits 1 and nothing is written. A test build only: the shipped kernel/ is never patched.
"""
import sys
from pathlib import Path

MARK = "fetch-fault.py (tests/mpx6-ext2-cache): a test build only"

FILES_AT = "    tree.read(pml4, i, off, buf, k"  # the line's start: its size argument is the fix's
FILES_ADD = f"    tree.ff_hook(i, off) // {MARK}\n"
TREE_TAIL = f"""
// --- {MARK} ---
/// The fetch-fault build's hook (kernel/files' `file_read`, just before `read`): volume inode `i`, read at `off`,
/// counted when that offset's page is resident.
pub fn ff_hook(i: u64, off: u64) {{
    if on_volume(i) && frame_of(i, off / PAGE) != 0 {{
        volume.ff_hook(vol(i), vino(i))
    }}
}}
"""
VOLUME_TAIL = f"""
// --- {MARK} ---
/// kernel/ext2's `ff_hook`, as it is there.
pub fn ff_hook(v: u64, ino: u64) {{
    ext2.ff_hook(v, ino)
}}
"""
EXT2_USE_AT = "use block\n"
EXT2_USE = "use boot_info // " + MARK + "\n"
EXT2_TAIL = f"""
// --- {MARK} ---
var ff_init: u64 = 0 // the command line read once (1)
var ff_ino: u64 = 0 // pax.ffino's inode (0: none)
var ff_fired: u64 = 0 // the block failed, or found dirty (1)

/// `pax.ffino=N`'s whole number, 0 when absent or not digits alone.
fn ff_word() -> u64 {{
    let (a, n) = boot_info.cmdline_value("pax.ffino")
    if n == 0 || n > 9 {{
        return 0
    }}
    var v: u64 = 0
    var k: u64 = 0
    while k < n {{
        // # Safety: a byte of Limine's command line, inside the word found (kernel/boot_info's `cmdline_value`).
        let d = unsafe {{ ((a + k) as *u8).read_volatile() as u64 }}
        if d < 48 || d > 57 {{
            return 0
        }}
        v = v * 10 + (d - 48)
        k += 1
    }}
    v
}}

/// A read of inode `ino` of volume `v` about to copy from a resident page: the first of inode pax.ffino's fails its
/// inode table block from now on (kernel/block's `ff_fail`), and says so.
pub fn ff_hook(v: u64, ino: u64) {{
    // # Safety: scalar module vars, under the kernel lock (a read holds it).
    let due = unsafe {{
        if ff_init == 0 {{
            ff_ino = ff_word()
            ff_init = 1
        }}
        ff_fired == 0 && ff_ino != 0 && ino == ff_ino
    }}
    if !due {{
        return
    }}
    // # Safety: as above.
    unsafe {{ ff_fired = 1 }}
    let (b, _o) = iloc(v, ino)
    let r = block.ff_fail(vw(v, V_DEV), b, bs(v))
    log.put("fetchfault: inode ")
    log.dec(ino as int)
    log.put(" block ")
    log.dec(b as int)
    log.put(if r == 0 {{ " fails from now (its buffer given back clean)" }} else if r == 1 {{ " fails from now (not cached)" }} else {{ " dirty: not failed" }})
    log.end()
}}
"""
BLOCK_AT = "    let v = victim()\n"
BLOCK_ADD = f"    if ff_fails(d, blk) {{ return 0 }} // {MARK}\n"
BLOCK_REAP_AT = "    let s = waited(disk, f)\n"
BLOCK_REAP = f"    let s = ff_reaped(disk, f, waited(disk, f)) // {MARK}\n"
BLOCK_TAIL = f"""
// --- {MARK} ---
var ff_on: u64 = 0 // a block fails (1)
var ff_dev: u64 = 0
var ff_blk: u64 = 0
var ff_bsize: u64 = 0

/// Block `blk` (of `bsize` bytes) of disk `d` fails every read from the disk from now on, as a disk answering EIO
/// (`cached`'s answer to a failed read, 0); its buffer given back first when it is clean (as `stray` gives one back).
/// 0 given back, 1 not cached, 2 dirty (nothing done).
pub fn ff_fail(d: u64, blk: u64, bsize: u64) -> u64 {{
    let s = find(key(d, bsize, blk))
    if s != NB && hw(s, H_FLAGS) & (B_DIRTY | B_JRUN | B_JCOM | B_RESV | BUSY | B_SN) != 0 {{
        return 2
    }}
    if s != NB {{
        unhash(s)
        put_hw(s, H_FLAGS, 0)
    }}
    // # Safety: scalar module vars, under the kernel lock.
    unsafe {{
        ff_dev = d
        ff_blk = blk
        ff_bsize = bsize
        ff_on = 1
    }}
    if s != NB {{ 0 }} else {{ 1 }}
}}

/// Whether block `blk` of disk `d` is the one `ff_fail` made fail.
fn ff_fails(d: u64, blk: u64) -> bool {{
    // # Safety: as `ff_fail`'s.
    unsafe {{ ff_on != 0 && ff_dev == d && ff_blk == blk }}
}}

/// What the queue's request `f` of disk `disk` ended with, `s`: an I/O error when it read the block `ff_fail` made fail,
/// alone or among others, as a disk refuses the whole request.
fn ff_reaped(disk: u64, f: u64, s: u64) -> u64 {{
    if dw(disk, D_AIOOP) != vblk.T_IN || rd(f + AIO_KIND * 8) == 1 {{
        return s // a write, a flush, or the chain's (a node's raw reads)
    }}
    // # Safety: as `ff_fail`'s.
    let (on, d, blk, bsize) = unsafe {{ (ff_on, ff_dev, ff_blk, ff_bsize) }}
    if on == 0 || d != dw(disk, D_AIODEV) {{
        return s
    }}
    let per = bsize / 512
    let at = dw(d, D_START) + blk * per
    if at < rd(f + 8) + rd(f + 16) && rd(f + 8) < at + per {{ vblk.S_IOERR }} else {{ s }}
}}
"""


def span(lines, name):
    """The lines of fn `name` (its signature to its closing brace at column 0): (first, last) indices."""
    starts = [i for i, l in enumerate(lines) if l.startswith((f"fn {name}(", f"pub fn {name}("))]
    if len(starts) != 1:
        raise ValueError(f"fn {name} found {len(starts)} times")
    a = starts[0]
    for b in range(a + 1, len(lines)):
        if lines[b].rstrip("\n") == "}":
            return a, b
    raise ValueError(f"fn {name} has no closing brace")


def insert_before(text, fn, starts):
    """`text` with the line beginning `starts`, found once inside fn `fn`, given a line before it (returned with it)."""
    lines = text.splitlines(keepends=True)
    a, b = span(lines, fn)
    hits = [i for i in range(a, b + 1) if lines[i].startswith(starts)]
    if len(hits) != 1:
        raise ValueError(f"fn {fn}: anchor {starts.strip()!r} found {len(hits)} times")
    return lines, hits[0]


def apply(files, tree, volume, ext2, block):
    """The five modules' texts with the fetch-fault build's edits, or ValueError naming what failed."""
    for t in (files, tree, volume, ext2, block):
        if MARK in t:
            raise ValueError("already has the fetch-fault build")
    lines, i = insert_before(files, "file_read", FILES_AT)
    lines.insert(i, FILES_ADD)
    files = "".join(lines)
    lines, i = insert_before(block, "cached", BLOCK_AT)
    if lines[i] != BLOCK_AT:
        raise ValueError(f"fn cached: anchor {BLOCK_AT.strip()!r} is not the whole line")
    lines.insert(i, BLOCK_ADD)
    lines, i = insert_before("".join(lines), "reap", BLOCK_REAP_AT)
    if lines[i] != BLOCK_REAP_AT:
        raise ValueError(f"fn reap: anchor {BLOCK_REAP_AT.strip()!r} is not the whole line")
    lines[i] = BLOCK_REAP
    block = "".join(lines)
    if ext2.count(EXT2_USE_AT) != 1 or "use boot_info" in ext2:
        raise ValueError("ext2: `use block` not found once, or boot_info already used")
    ext2 = ext2.replace(EXT2_USE_AT, EXT2_USE_AT + EXT2_USE, 1)
    for t, name in ((ext2, "iloc"), (block, "find"), (block, "unhash"), (tree, "frame_of"), (tree, "on_volume")):
        span(t.splitlines(keepends=True), name)  # each is there, once
    return files, tree + TREE_TAIL, volume + VOLUME_TAIL, ext2 + EXT2_TAIL, block + BLOCK_TAIL


PATHS = ("files/files.lu", "tree/tree.lu", "volume/volume.lu", "ext2/ext2.lu", "block/block.lu")

SHAPES = (
    "fn file_read(pml4: u64, node: u64, off: u64, buf: u64, n: u64) -> u64 {\n    let i = rf(node)\n"
    "    let size = tree.size_checked(i)\n    if off >= size || n == 0 {\n        return 0\n    }\n"
    "    tree.read(pml4, i, off, buf, k, size) // the size checked above\n}\n",
    "pub fn on_volume(i: u64) -> bool {\n    true\n}\nfn frame_of(i: u64, pg: u64) -> u64 {\n    0\n}\n",
    "pub fn size(v: u64, ino: u64) -> u64 {\n    0\n}\n",
    "use block\nuse log\nfn iloc(v: u64, ino: u64) -> (u64, u64) {\n    (0, 0)\n}\n",
    "fn find(k: u64) -> u64 {\n    0\n}\nfn unhash(s: u64) {\n}\n"
    "fn cached(d: u64, blk: u64, bsize: u64, data: bool, purpose: u64) -> u64 {\n    let k = key(d, bsize, blk)\n"
    "    let v = victim()\n    0\n}\n"
    "fn reap(disk: u64, force: bool) -> bool {\n    let tw = tsc()\n    let s = waited(disk, f)\n    true\n}\n",
)


def selftest():
    """The edits against small modules of the same shapes (and the old read's call, without its size argument);
    each anchor broken in turn (refused), a second application (refused), and the build's lines present."""
    bad = []
    try:
        out = apply(*SHAPES)
    except ValueError as e:
        return [f"the good shape refused: {e}"]
    files, tree, volume, ext2, block = out
    want = (("files", files, f"    tree.ff_hook(i, off) // {MARK}\n    tree.read(pml4, i, off, buf, k, size)"),
            ("block", block, f"    if ff_fails(d, blk) {{ return 0 }} // {MARK}\n    let v = victim()"),
            ("block", block, f"    let tw = tsc()\n    let s = ff_reaped(disk, f, waited(disk, f)) // {MARK}\n    true"),
            ("block", block, "fn ff_reaped(disk: u64, f: u64, s: u64) -> u64 {"),
            ("ext2", ext2, "use block\nuse boot_info // fetch-fault.py"), ("ext2", ext2, "pub fn ff_hook(v: u64, ino: u64) {"),
            ("ext2", ext2, '"pax.ffino"'), ("ext2", ext2, " fails from now (its buffer given back clean)"),
            ("ext2", ext2, "ff_fired == 0 && ff_ino != 0 && ino == ff_ino"),
            ("tree", tree, "if on_volume(i) && frame_of(i, off / PAGE) != 0 {"),
            ("tree", tree, "volume.ff_hook(vol(i), vino(i))"), ("volume", volume, "    ext2.ff_hook(v, ino)"),
            ("block", block, "pub fn ff_fail(d: u64, blk: u64, bsize: u64) -> u64 {"))
    for name, text, w in want:
        if w not in text:
            bad.append(f"{name}: missing {w.splitlines()[0]!r}")
    old = list(SHAPES)
    old[0] = old[0].replace("    tree.read(pml4, i, off, buf, k, size) // the size checked above\n",
                            "    tree.read(pml4, i, off, buf, k)\n")
    try:
        if f"    tree.ff_hook(i, off) // {MARK}\n    tree.read(pml4, i, off, buf, k)\n" not in apply(*old)[0]:
            bad.append("the old read's call (no size argument): the hook not just before it")
    except ValueError as e:
        bad.append(f"the old read's call refused: {e}")
    breaks = ((0, "    tree.read(pml4, i, off, buf, k, size)", "    tree.read_at(pml4, i, off, buf, k, size)"),
              (0, "fn file_read(", "fn read_file("), (4, "    let v = victim()\n", "    let w = victim()\n"),
              (4, "fn cached(", "fn cache_get("), (4, "fn reap(", "fn reaped("),
              (4, "    let s = waited(disk, f)\n", "    let s = waited(disk, f) + 0\n"), (3, "use block\n", "use blocks\n"), (3, "fn iloc(", "fn locate("),
              (4, "fn find(", "fn lookup("), (4, "fn unhash(", "fn unhashed("), (1, "fn frame_of(", "fn frame_at("),
              (1, "pub fn on_volume(", "pub fn on_vol("))
    for k, was, now in breaks:
        shapes = list(SHAPES)
        shapes[k] = shapes[k].replace(was, now)
        try:
            apply(*shapes)
            bad.append(f"a broken anchor accepted: {was.strip()!r} in {PATHS[k]}")
        except ValueError:
            pass
    twice = list(SHAPES)
    twice[0] = twice[0].replace("    tree.read(pml4, i, off, buf, k, size) // the size checked above\n",
                                "    tree.read(pml4, i, off, buf, k, size)\n    tree.read(pml4, i, off, buf, k, size)\n")
    try:
        apply(*twice)
        bad.append("a read's call found twice accepted")
    except ValueError:
        pass
    try:
        apply(*out)
        bad.append("a second application accepted")
    except ValueError:
        pass
    return bad


def main():
    if sys.argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("FAIL FETCH-FAULT-SELFTEST " + b)
        print("fetch-fault-selftest: " + ("ok" if not bad else f"{len(bad)} failed"))
        return 1 if bad else 0
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    k = Path(sys.argv[1])
    texts = [(k / p).read_text() for p in PATHS]
    try:
        out = apply(*texts)
    except ValueError as e:
        print(f"fetch-fault.py: {e}")
        return 1
    for p, t in zip(PATHS, out):
        (k / p).write_text(t)
    print(f"fetch-fault.py: applied to {k} ({', '.join(PATHS)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
