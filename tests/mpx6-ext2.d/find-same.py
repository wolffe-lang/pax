#!/usr/bin/env python3
"""find-same.py: kernel/ext2's search for a free block (`xw_find`) as a program of this host, beside the search it was.

    find-same.py WOLF [EXT2.lu]          the FS rows, for the tree's kernel/ext2 or the one named
    find-same.py WOLF --plants           each row's fault put into a copy of kernel/ext2: every one must be seen
    find-same.py --source OUT [EXT2.lu]  the generated program alone

The functions are taken out of kernel/ext2/ext2.lu as they stand, with every function and constant of that file they use;
the cache, the journal's kept bitmaps and the volume's memory are stood in for here. `old_find` is the search as it was
before it kept notes: bit by bit, over the whole volume for a run of 128, then for one block.

  FS-same    random volumes, and on each a few hundred random calls: blocks looked for (with a run of 128, or one, some
             already chosen by the step) and taken; blocks freed one by one and in stretches, by each of the three ways
             kernel/ext2 gives a block back; commits that drop a kept bitmap or leave it with fewer bits; the volume
             mounted anew; a bitmap that cannot be read for one call, or that has the metadata and the journal as free. Wanted: each time the block the old search gives.
  FS-count   a group's free count smaller than what is free: another block may be chosen, but one is found whenever the
             old search finds one, and it is free.
  FS-cost    a file of 1024 blocks written into free pieces of 1, 8 and 64 blocks, on 4 groups and on 64: wanted, no
             more than PER_BLOCK lookups in the cache for a block and PER_GROUP for a group, once.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PER_BLOCK, PER_GROUP = 8, 4
ROOTS = ["xw_find", "xw_row", "xw_take", "xw_give", "bfree", "release_block", "xw_free_at"]
OPTIONAL = ["bare_drop"]
STUBS = {"vw", "put_vw", "base", "get", "r8", "w8", "r16", "w16", "r32", "w32", "rd", "wr", "d64", "put64", "frame", "corrupt", "dirty", "hold", "holds",
         "sb", "sb_dirty", "bs", "neg", "failed"}
OLD = '''
fn old_free_at(v: u64, b: u64, p: u64) -> bool {
    let first = vw(v, V_FIRST)
    if b < first || b >= vw(v, V_BLOCKS) || meta(v, b, 1) || j_holds(v, b, 1) || xw_chosen(p, b) {
        return false
    }
    let g = (b - first) / vw(v, V_BPG)
    let k = (b - first) % vw(v, V_BPG)
    let a = get(v, gd_word(v, g, GD_BBITMAP))
    if a == 0 {
        return false
    }
    let gu = j_guard(v, g)
    let both = if gu != 0 { r8(a + k / 8) | r8(gu + k / 8) } else { r8(a + k / 8) }
    both & (1 << (k % 8)) == 0
}

fn old_scan(v: u64, g: u64, from: u64, n: u64, want: u64, p: u64) -> u64 {
    let gs = vw(v, V_FIRST) + g * vw(v, V_BPG)
    let bm = gd_word(v, g, GD_BBITMAP)
    let gu = j_guard(v, g)
    var k = from
    while k < n {
        let a = get(v, bm)
        if a == 0 {
            return n
        }
        let both = if gu != 0 { r8(a + k / 8) | r8(gu + k / 8) } else { r8(a + k / 8) }
        if both == 0xff && k % 8 == 0 {
            k += 8
            continue
        }
        if both & (1 << (k % 8)) != 0 {
            k += 1
            continue
        }
        var j: u64 = 0
        var ok = true
        while ok && j < want {
            if k + j >= n || !old_free_at(v, gs + k + j, p) {
                ok = false
            } else {
                j += 1
            }
        }
        if ok {
            return k
        }
        k += if j > 0 { j } else { 1 }
    }
    n
}

fn old_find(v: u64, goal: u64, run: u64, p: u64) -> u64 {
    let first = vw(v, V_FIRST)
    let bpg = vw(v, V_BPG)
    let groups = vw(v, V_GROUPS)
    let at = if goal >= first && goal < vw(v, V_BLOCKS) { goal } else { first }
    var want = run
    var pass: u64 = 0
    while pass < 2 {
        var g = (at - first) / bpg
        var from = (at - first) % bpg
        var tried: u64 = 0
        while tried <= groups {
            let n = group_blocks(v, g)
            let k = old_scan(v, g, from, n, want, p)
            if k < n {
                return first + g * bpg + k
            }
            g = (g + 1) % groups
            from = 0
            tried += 1
        }
        want = 1
        pass += 1
    }
    0
}
'''
HARNESS = '''
extern "c" fn calloc(n: u64, size: u64) -> u64

var mem: u64 = 0          // the volume's words, then the guards' and the harness's own
var disk: u64 = 0         // the metadata blocks: 0 superblock, 1.. descriptors, then a bitmap a group at 64 + g
var lookups: u64 = 0
var unread: u64 = 0       // the block that cannot be read, or 0
var way: u64 = 0          // whether `holds`' and `active`'s answers are a journalled volume's (1) or a plain one's (0)
var torn: bool = false    // the bitmaps have the metadata and the journal as free: damage, never to be believed
var seed: u64 = 1

fn d64(a: u64) -> u64 { unsafe { (a as *u64).read_volatile() } }
fn put64(a: u64, x: u64) { unsafe { (a as *u64).write_volatile(x) } }
fn rd(a: u64) -> u64 { d64(a) }
fn wr(a: u64, x: u64) { put64(a, x) }
fn r8(a: u64) -> u64 { unsafe { (a as *u8).read_volatile() as u64 } }
fn w8(a: u64, x: u64) { unsafe { (a as *u8).write_volatile((x & 0xff) as u8) } }
fn r16(a: u64) -> u64 { r8(a) | r8(a + 1) << 8 }
fn w16(a: u64, x: u64) { w8(a, x)
    w8(a + 1, x >> 8) }
fn r32(a: u64) -> u64 { r16(a) | r16(a + 2) << 16 }
fn w32(a: u64, x: u64) { w16(a, x)
    w16(a + 2, x >> 16) }
fn base() -> u64 { unsafe { mem } }
fn vw(v: u64, w: u64) -> u64 { d64(base() + w * 8) }
fn put_vw(v: u64, w: u64, x: u64) { put64(base() + w * 8, x) }
fn bs(v: u64) -> u64 { 4096 }
fn neg(e: u64) -> u64 { 0xffffffffffffffff - e + 1 }
fn failed(r: u64) -> bool { r >= 0xfffffffffffff000 }
fn blk_at(b: u64) -> u64 { unsafe { disk } + b * 4096 }
fn get(v: u64, b: u64) -> u64 {
    unsafe {
        lookups = lookups + 1
        if b != 0 && b == unread { return 0 }
    }
    blk_at(b)
}
fn frame() -> u64 { unsafe { calloc(1, 4096) } }
fn f_hhdm() -> u64 { 0 }
fn f_free(pa: u64) {}
fn corrupt(v: u64, what: str, n: u64) { print("FS-CORRUPT {what} {n}") }
fn dirty(v: u64, b: u64, c: u64, a: u64) {}
fn hold(v: u64, x: u64) {}
fn holds(v: u64) -> bool { false }
fn sb(v: u64) -> u64 { blk_at(0) }
fn sb_dirty(v: u64, a: u64) {}

// The journal: for each group a kept bitmap (word 0, 0 none), the closing transaction's copy (1), whether the running
// transaction freed there (2). The words' rules are kernel/journal's protect, guards_close and guards_done.
fn gw(g: u64, k: u64) -> u64 { base() + 4096 + (g * 4 + k) * 8 }
fn j_guard(v: u64, g: u64) -> u64 { d64(gw(g, 0)) }
fn j_holds(v: u64, p: u64, n: u64) -> bool { p < 5000 && p + n > 4900 }
fn j_active(v: u64) -> bool { unsafe { way != 0 } }
fn j_freed(v: u64, b: u64) {}
fn copied(to: u64, a: u64, or_in: bool) {
    var o: u64 = 0
    while o < 4096 {
        put64(to + o, d64(a + o) | (if or_in { d64(to + o) } else { 0 }))
        o += 8
    }
}
fn j_protect(v: u64, g: u64, a: u64, bm: u64) -> bool {
    if d64(gw(g, 0)) == 0 {
        let f = frame()
        copied(f, a, false)
        put64(gw(g, 0), f)
    }
    put64(gw(g, 2), 1)
    true
}
fn j_x_free(v: u64, tok: u64, b: u64, g: u64, k: u64) -> u64 {
    let _p = j_protect(v, g, blk_at(64 + g), 64 + g)
    0
}
fn j_x_modify(v: u64, tok: u64, b: u64) -> u64 { blk_at(b) }
fn close_guards(groups: u64) {
    var g: u64 = 0
    while g < groups {
        if d64(gw(g, 0)) != 0 {
            copied(d64(gw(g, 0)), blk_at(64 + g), true)
            let f = frame()
            copied(f, blk_at(64 + g), false)
            put64(gw(g, 1), f)
            put64(gw(g, 2), 0)
        }
        g += 1
    }
}
fn done_guards(groups: u64) {
    var g: u64 = 0
    while g < groups {
        if d64(gw(g, 0)) != 0 {
            if d64(gw(g, 2)) == 0 { put64(gw(g, 0), 0) } else if d64(gw(g, 1)) != 0 { copied(d64(gw(g, 0)), d64(gw(g, 1)), false) }
            put64(gw(g, 1), 0)
        }
        g += 1
    }
}

fn rnd(n: u64) -> u64 {
    unsafe {
        seed = (seed * 1103515245 + 12345) % 2147483648
        (seed >> 8) % n
    }
}
fn used(b: u64) -> bool {
    let k = b - vw(0, V_FIRST)
    r8(blk_at(64 + k / vw(0, V_BPG)) + k % vw(0, V_BPG) / 8) & (1 << (k % 8)) != 0
}
fn occupy(b: u64) {
    let k = b - vw(0, V_FIRST)
    let a = blk_at(64 + k / vw(0, V_BPG)) + k % vw(0, V_BPG) / 8
    w8(a, r8(a) | (1 << (k % 8)))
}
/// A volume of `groups` groups of `bpg` blocks, the last cut to `short`, its free space by `kind`: 0 whole, 1 to 999
/// pieces of so many blocks with one used between two, 1000 up a mixture, 2000 up full but for a few.
fn volume(groups: u64, bpg: u64, short: u64, kind: u64) {
    unsafe {
        mem = calloc(16, 4096)
        disk = calloc(64 + groups, 4096)
        unread = 0
    }
    put_vw(0, V_GROUPS, groups)
    put_vw(0, V_BPG, bpg)
    put_vw(0, V_IPG, 256)
    put_vw(0, V_ISIZE, 256)
    put_vw(0, V_BS, 4096)
    put_vw(0, V_BLOCKS, groups * bpg - short)
    put_vw(0, V_GDT, 1)
    var g: u64 = 0
    while g < groups {
        let d = blk_at(1 + g * GD_SIZE / 4096) + g * GD_SIZE % 4096
        w32(d + GD_BBITMAP, 64 + g)
        g += 1
    }
    var b: u64 = 0
    var piece = if kind == 0 || kind >= 1000 { 1 } else { kind }
    var n: u64 = 0
    while b < groups * bpg {
        var full = b >= groups * bpg - short || (!unsafe { torn } && (meta(0, b, 1) || j_holds(0, b, 1)))
        if kind != 0 && !full {
            if n == piece {
                n = 0
                full = true
                if kind >= 1000 { piece = 1 + rnd(if rnd(4) == 0 { 300 } else { 20 }) }
            } else {
                n += 1
                full = kind >= 2000 && rnd(60) != 0
            }
        }
        if full { occupy(b) }
        b += 1
    }
    recount(groups)
}
fn recount(groups: u64) {
    var g: u64 = 0
    while g < groups {
        var n: u64 = 0
        var k: u64 = 0
        while k < group_blocks(0, g) {
            if r8(blk_at(64 + g) + k / 8) & (1 << (k % 8)) == 0 { n += 1 }
            k += 1
        }
        w16(blk_at(1 + g * GD_SIZE / 4096) + g * GD_SIZE % 4096 + GD_FREE_BLOCKS, n)
        g += 1
    }
}
/// The old search, whose lookups are not the kernel's.
fn before(goal: u64, run: u64, p: u64) -> u64 {
    let n = unsafe { lookups }
    let q = old_find(0, goal, run, p)
    unsafe { lookups = n }
    q
}

fn same(volumes: u64, calls: u64) -> int {
    var asked: u64 = 0
    var frees: u64 = 0
    var runs: u64 = 0
    var singles: u64 = 0
    var rows: u64 = 0
    let p = frame()
    var i: u64 = 0
    while i < volumes {
        let groups = 2 + rnd(5)
        let bpg: u64 = 2048
        let kind = if i % 5 == 0 { 0 } else if i % 5 == 1 { 1000 } else if i % 5 == 2 { 2000 } else { 1 + rnd(140) }
        unsafe { torn = i % 7 == 3 }
        volume(groups, bpg, rnd(1000), kind)
        unsafe { torn = false }
        let blocks = vw(0, V_BLOCKS)
        var last: u64 = 0
        var c: u64 = 0
        while c < calls {
            let what = rnd(20)
            if what < 13 {
                w32(p + XW_Q, 0)
                w32(p + XW_N, 0)
                let run = if rnd(4) == 0 { 1 } else { XW_RUN }
                let goal = if rnd(3) == 0 { rnd(blocks + 10) } else { last + 1 }
                if run == 1 && rnd(2) == 0 {
                    w32(p + XW_Q, before(goal, 1, p))
                    w32(p + XW_QN, 1)
                    w32(p + XW_N, 1)
                    w32(p + XW_N + 4, before(goal, 1, p))
                }
                if rnd(40) == 0 { unsafe { unread = 64 + rnd(groups) } }
                let want = before(goal, run, p)
                let got = xw_find(0, goal, run, p)
                unsafe { unread = 0 }
                asked += 1
                if got != want {
                    print("FAIL FS-same: volume {i} call {c}: {run} from {goal}: block {got}, the old search {want}")
                    return 1
                }
                if got != 0 {
                    w32(p + XW_Q, 0)
                    w32(p + XW_N, 0)
                    var n: u64 = 0
                    let most = 1 + rnd(200)
                    while n < most && got + n < blocks && old_free_at(0, got + n, p) {
                        // the blocks that lie free in a row from there: each free, and no more of them left out than a row
                        // that would touch the metadata or the journal, which is cut to its first block
                        let q = got + n
                        let m = xw_row(0, q, most - n)
                        var k: u64 = 0
                        while k < m && q + k < blocks && old_free_at(0, q + k, p) && (q + k) / bpg == q / bpg { k += 1 }
                        if m == 0 || k != m || (m > 1 && m < most - n && (q + m) / bpg == q / bpg && q + m < blocks && old_free_at(0, q + m, p)) {
                            print("FAIL FS-same: volume {i} call {c}: a row of {m} from block {q}, {most - n} asked for, {k} free")
                            return 1
                        }
                        if m > 1 { rows += 1 }
                        let r = xw_take(0, 1, q, m)
                        if r != 0 {
                            print("FAIL FS-same: volume {i} call {c}: block {q} and {m - 1} more not taken")
                            return 1
                        }
                        n += m
                    }
                    if run == XW_RUN { if n >= 128 { runs += 1 } else { singles += 1 } }
                    last = got + n - 1
                }
            } else if what < 17 {
                var b = rnd(blocks)
                var n = 1 + rnd(if rnd(2) == 0 { 4 } else { 400 })
                let by = rnd(3)
                while n > 0 && b < blocks {
                    if used(b) && !meta(0, b, 1) && !j_holds(0, b, 1) {
                        if by == 0 { let _r = xw_give(0, 1, b) } else {
                            unsafe { way = by - 1 }
                            if by == 2 { bfree(0, b) } else { release_block(0, b) }
                        }
                        frees += 1
                    }
                    b += 1
                    n -= 1
                }
            } else if what < 19 {
                if rnd(2) == 0 { close_guards(groups) } else { done_guards(groups) }
            } else if rnd(10) == 0 {
                close_guards(groups)
                done_guards(groups)
                REMOUNT
            }
            c += 1
        }
        i += 1
    }
    if frees < volumes || runs < volumes || singles < volumes {
        print("FAIL FS-same: the calls were not mixed: {runs} runs, {singles} short, {frees} freed")
        return 1
    }
    print("PASS FS-same: {asked} searches on {volumes} volumes, {runs} found a run, {singles} less, {frees} blocks freed between: the old search's block each time; {rows} rows of blocks taken at once")
    0
}

fn counted() -> int {
    let p = frame()
    var i: u64 = 0
    while i < 60 {
        volume(3, 2048, 0, if i % 2 == 0 { 0 } else { 1 + rnd(200) })
        let g = rnd(3)
        w16(blk_at(1) + g * GD_SIZE + GD_FREE_BLOCKS, rnd(3))
        var goal: u64 = rnd(6144)
        while true {
            let want = before(goal, XW_RUN, p)
            let got = xw_find(0, goal, XW_RUN, p)
            if (want == 0) != (got == 0) || (got != 0 && !old_free_at(0, got, p)) {
                print("FAIL FS-count: volume {i} from {goal}: block {got}, the old search {want}")
                return 1
            }
            if got == 0 { break }
            let _t = xw_take(0, 1, got, 1)
            goal = got + 1
        }
        i += 1
    }
    print("PASS FS-count: 60 volumes with a count too small, filled to the last block")
    0
}

fn cost(piece: u64, groups: u64) -> int {
    let p = frame()
    volume(groups, 32768, 0, piece)
    unsafe { lookups = 0 }
    var b: u64 = 0
    var last: u64 = 0
    var pieces: u64 = 0
    let most = 1024 * PER_BLOCK + groups * PER_GROUP
    while b < 1024 && unsafe { lookups } <= 4 * most {
        // `xw_alloc`'s two steps: the block after the last when it is free, else a search
        if last == 0 || !xw_free_at(0, last + 1, p) {
            last = xw_find(0, last + 1, XW_RUN, p)
            pieces += 1
        } else { last += 1 }
        let _t = xw_take(0, 1, last, 1)
        b += 1
    }
    let n = unsafe { lookups }
    let ok = n <= most
    let word = if ok { "PASS" } else { "FAIL" }
    print("{word} FS-cost pieces of {piece}, {groups} groups: {n} lookups for {b} blocks in {pieces} pieces (1024 blocks may take {most})")
    if ok { 0 } else { 1 }
}

fn main() -> int {
    var bad = same(100, 200) + counted()
    for groups in [4, 64] {
        for piece in [1, 8, 64] { bad += cost(piece as u64, groups as u64) }
    }
    print("FS-COMPLETE failed={bad}")
    if bad == 0 { 0 } else { 1 }
}
'''


def functions(text):
    return {m[2]: m[0] for m in re.finditer(r"^(pub )?fn (\w+)\(.*?^\}|^(?:pub )?fn (\w+)\(.*\}$", text, re.S | re.M) if m[2]}


def program(ext2):
    text = ext2.read_text()
    fns = functions(text)
    consts = {m[1]: m[0] for m in re.finditer(r"^(?:pub )?const (\w+): u64 = [^\n]*", text, re.M)}
    body = HARNESS + OLD
    take, seen = [r for r in ROOTS] + [f for f in OPTIONAL if f in fns] + ["group_blocks", "meta", "gd_word", "xw_chosen"], {}
    while take:
        f = take.pop()
        if f in seen or f in STUBS:
            continue
        if f not in fns:
            raise SystemExit(f"FS-ERROR kernel/ext2 has no function {f}")
        code = re.sub(r"\bjournal\.(\w+)", r"j_\1", fns[f]).replace("frames.hhdm()", "f_hhdm()").replace("frames.free(", "f_free(")
        seen[f] = code.replace("pub fn", "fn")
        take += [c for c in set(re.findall(r"\b(\w+)\(", code)) if c in fns]
    body += "\n" + "\n\n".join(seen[f] for f in sorted(seen)) + "\n"
    body = body.replace("REMOUNT", "bare_drop(0)" if "bare_drop" in seen else "")
    names, out = set(), ""
    todo = set(re.findall(r"\b[A-Z][A-Z0-9_]+\b", body))
    while todo:
        n = todo.pop()
        if n in consts and n not in names:
            names.add(n)
            todo |= set(re.findall(r"\b[A-Z][A-Z0-9_]+\b", consts[n].split("//")[0]))
    out = "".join(consts[n].replace("pub ", "").split("//")[0].rstrip() + "\n" for n in sorted(names))
    return out + f"const PER_BLOCK: u64 = {PER_BLOCK}\nconst PER_GROUP: u64 = {PER_GROUP}\n" + body


def ran(wolf, ext2, say=True):
    with tempfile.TemporaryDirectory() as t:
        src, exe = Path(t) / "find.lu", Path(t) / "find"
        src.write_text(program(ext2))
        b = subprocess.run([wolf, "build", "--release", src, "-o", exe], cwd=t, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if b.returncode or not exe.exists():
            print(f"FS-ERROR the program was not built: {b.stdout[-3000:]}")
            return 2, ""
        r = subprocess.run([exe], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=900)
        if say:
            print(r.stdout, end="", flush=True)
        if "FS-COMPLETE" not in r.stdout or "FS-CORRUPT" in r.stdout:
            print(f"FS-ERROR the program ended with {r.returncode}: {r.stdout[-400:]}")
            return 2, r.stdout
        return r.returncode, r.stdout


# row, what is forgotten, the text in kernel/ext2 and what stands there instead (every place it stands in)
PLANTS = [
    ("FS-same", "xw_give keeps the note", "    bare_clear(v, g)\n    bump(v, V_BFREE)", "    bump(v, V_BFREE)", 0),
    ("FS-same", "bfree keeps the note", "    bare_clear(v, g)\n    dirty(v, bm, C_MAP, a)", "    dirty(v, bm, C_MAP, a)", 0),
    ("FS-same", "release_block keeps the note", "    bare_clear(v, g)\n    dirty(v, bm, C_MAP, a)", "    dirty(v, bm, C_MAP, a)", 1),
    ("FS-same", "a group with a kept bitmap is noted", " && journal.guard(v, g) == 0 {\n", " {\n", 0),
    ("FS-same", "a group whose bitmap was not read is noted", "k == n && from == 0", "k >= n && from == 0", 0),
    ("FS-same", "a group looked through from its middle is noted", "k == n && from == 0", "k == n", 0),
    ("FS-same", "the journal's own blocks are taken", " && !journal.holds(v, gs + k, want)", "", 0),
    ("FS-count", "the one block is looked for by the count too", "if want != XW_RUN || (!bare(v, g) && xw_count_of(v, g) >= want) {",
     "if (want != XW_RUN || !bare(v, g)) && xw_count_of(v, g) >= want {", 0),
    ("FS-same", "a group's metadata is taken", "!meta(v, gs + k, want) && ", "", 0),
    ("FS-same", "a row goes on over a used block", "    let end = next_bit(a, journal.guard(v, g), k, if k + most < n { k + most } else { n }, false)", "    let end = if k + most < n { k + most } else { n }", 0),
    ("FS-same", "a row takes what the running transaction freed", "next_bit(a, journal.guard(v, g), k, if", "next_bit(a, 0, k, if", 0),
    ("FS-same", "a row runs on over the metadata or the journal", "if end - k > 1 && (meta(v, q, end - k) || journal.holds(v, q, end - k)) { 1 } else { end - k }", "end - k", 0),
    ("FS-cost", "no group is ever noted", "                bare_note(v, g)\n", "", 0),
]


def plants(wolf):
    text, missed = (ROOT / "kernel/ext2/ext2.lu").read_text(), 0
    for row, what, old, new, nth in PLANTS:
        at = -1
        for _ in range(nth + 1):
            at = text.find(old, at + 1)
        if at < 0:
            print(f"FS-ERROR the plant \"{what}\" finds no place")
            return 2
        with tempfile.TemporaryDirectory() as t:
            planted = Path(t) / "ext2.lu"
            planted.write_text(text[:at] + new + text[at + len(old):])
            rc, said = ran(wolf, planted, False)
        seen = rc == 1 and re.search(rf"^FAIL {row}\b.*$", said, re.M)
        missed += not seen
        print(f"{'PASS' if seen else 'FAIL'} FS-plant {what}: {seen[0] if seen else f'not seen by {row}'}", flush=True)
    print(f"FS-PLANTS {len(PLANTS)} missed={missed}")
    return 1 if missed else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) in (2, 3) and args[0] == "--source":
        Path(args[1]).write_text(program(Path(args[2]) if len(args) == 3 else ROOT / "kernel/ext2/ext2.lu"))
    elif len(args) in (1, 2) and not any(a.startswith("-") for a in args):
        sys.exit(ran(args[0], Path(args[1]) if len(args) == 2 else ROOT / "kernel/ext2/ext2.lu")[0])
    elif len(args) == 2 and args[1] == "--plants":
        sys.exit(plants(args[0]))
    else:
        sys.exit(__doc__)
