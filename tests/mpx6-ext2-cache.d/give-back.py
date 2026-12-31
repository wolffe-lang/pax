#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/give-back.py — what the disk cache gives back when it is asked, by the kernel's own code on
made-up files, run by the pinned reference interpreter (lupin), with no kernel, disk or QEMU.

kernel/tree's `back`, `give_back`, `cache_free`, `gives`, `leaf_at`, `cap_pages` and what keeps the count are taken out of the source as they
stand. Under them is one memory of words, in parts of 256, for the interpreter copies the list it writes to: the state, the inodes,
the index frames. The one change to their text is that
the memory is handed from call to call, for the interpreter keeps no such state in a module. The rule under test:

  fewer pages than were asked for means that no more can be had. The caller refuses a program's memory by it.

  GIVE-JUST-READ     15,289 pages, all read since the last look, 4,096 asked (a part of `fill`'s): 4,096 come
  GIVE-TOUCH         100 such pages in one file, 64 asked (a touch in kernel/vm), the walk beginning at another file: 64 come
  GIVE-ONE           one such page, one asked (`grab`, the tree at its limit), beginning at another file: it comes
  GIVE-MIDDLE        2,400 such pages, 512 asked, the last taking having stopped inside a file: 512 come
  GIVE-ALL           what there is and no more, when more is asked: 300 of 4,096, and nothing is left that counts
  GIVE-NONE          a file that is held, one with a page to write: none goes, nothing is changed, and the walk ends
  GIVE-CHANCE        a page not read since goes before one that was
  GIVE-LOOKS         4,000 pages just read, 256 asked: at most 5 pages looked at for each that is asked for and 2,048
                     more, for the kernel lock is held all the while. Entries of an index with no page come on top
  GIVE-NONE-MANY     2,000 files in memory and one of the disk that is held: none goes, and the files in memory are not
                     looked at one by one, for a write that a full file system refuses asks here every time
  GIVE-ONE-MANY      the same with one page to be had, the walk beginning far from it: the first asking gets it
  GIVE-CHAIN         six files of five pages in one chain, a page asked at a time: 30 come, then none
  GIVE-BEHIND        the last taking stopped in the second file of a chain: the pages before that place come as well
  COUNT-HOLD, COUNT-RELEASE, COUNT-PAGE, COUNT-RUN, COUNT-CUT, COUNT-MARK
                     the count of pages that give way (kernel/frames' `cover`) at each place that changes it: a first holder
                     and no other, the last one gone and no other, a page and a run of pages that come into a file nobody
                     holds, a file cut short, the mark that pages wait to be written set and taken away. After every walk
                     above and below it is what an independent count of the indexes finds
  COUNT-LOST         a count that is wrong and would fall below 0: it is set aside for good, said once, and what gives way
                     is found by a look at every file from then on, by the count's reader and by the walk
  GIVE-ANY           20 made-up tables, files in memory among them, the place where the last taking stopped made up too: as many come as asked for or as an independent count finds, whichever is less
In each a page goes only while readers are barred from its file, and each file's own count of its pages stays right.

  python3 -I -B tests/mpx6-ext2-cache.d/give-back.py LUPIN [TREE.lu]
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL = ('cap_pages', 'leaf_at', 'gives', 'cache_free', 'back', 'give_back', 'gives_walk', 'share', 'loose', 'moved', 'more_pages', 'hold', 'release', 'put_side')
HELP = ('chain', 'onward')  # and what they call, when the source has it
FAKES = '''
// words 0..: the state's; 100..: the volumes'; 400..: this program's own; 1024..: the chains of the disk's files by their
// first record + 1; 2048..: 64 an inode; then the index frames
const LOOKS: u64 = 400 // pages looked at
const PASSED: u64 = 406 // records asked whether they are a disk's file
const CHAINS: u64 = 407 // chains looked into
const GONE: u64 = 401 // pages given back
const BARRED: u64 = 402 // the inode whose readers are barred, plus 1
const NEXT: u64 = 403 // the first word not in use
const WRONG: u64 = 404 // the first thing that was wrong
const HELD: u64 = 405 // pages of an index that went
const COVER: u64 = 408 // the count kernel/frames keeps
const LOOSE: u64 = 409 // an index may be written with readers in: a page is put where none was
const HEADS: u64 = 1024
const INODES: u64 = 2048
const SIDE: u64 = 63
const LAST: u64 = 62 // the last page made
fn word(k: u64) -> u64 { mem[(k / 256) as int][(k % 256) as int] }
fn store(k: u64, v: u64) { mem[(k / 256) as int][(k % 256) as int] = v }
fn wrong(k: u64) { if word(WRONG) == 0 { store(WRONG, k) } }
fn st(w: u64) -> u64 { word(w) }
fn st_now(w: u64) -> u64 { word(w) }
fn vf(w: u64) -> u64 { word(100 + w) }
fn put_vf(w: u64, v: u64) { store(100 + w, v) }
fn ig(i: u64, w: u64) -> u64 { word(INODES + i * 64 + w) }
fn ig_now(i: u64, w: u64) -> u64 { ig(i, w) }
fn ip(i: u64, w: u64, v: u64) { store(INODES + i * 64 + w, v) }
fn iaddr(i: u64) -> u64 { (INODES + i * 64) * 8 }
fn hh() -> u64 { 0 }
fn rd_now(a: u64) -> u64 { word(a / 8) }
fn rd(a: u64) -> u64 {
    if a / 8 >= INODES && word(a / 8) != 0 { store(LOOKS, word(LOOKS) + 1) }
    if a / 8 >= HEADS && a / 8 < INODES { store(CHAINS, word(CHAINS) + 1) }
    word(a / 8)
}
fn wr_now(a: u64, v: u64) {
    // a record's side word is stored so too, whoever reads it; an entry of an index is not
    let side_word = a / 8 >= INODES && a / 8 < INODES + word(S_NEXT) * 64 && (a / 8 - INODES) % 64 == SIDE
    if word(BARRED) == 0 && word(LOOSE) == 0 && !side_word { wrong(11) }
    store(a / 8, v)
}
fn side(i: u64) -> u64 { ig(i, SIDE) }
fn side_addr(i: u64) -> u64 { iaddr(i) + SIDE * 8 }
fn wr(a: u64, v: u64) { store(a / 8, v) }
fn put_st(w: u64, v: u64) { store(w, v) }
fn cover() -> u64 { word(COVER) }
fn set_cover(n: u64) { store(COVER, n) }
const NO_COUNT: u64 = 0xffffffffffffffff
const SAID: u64 = 410 // how often the count was said to be wrong
fn count_lost(_n: u64, _was: u64) { store(SAID, word(SAID) + 1) }
fn gives_on() -> bool { false }
fn gives_compare(_count: u64, _walk: u64) {}
fn ip_now(i: u64, w: u64, v: u64) { ip(i, w, v) }
fn zero(_a: u64, _n: u64) {}
fn bcopy(_to: u64, _from: u64, _n: u64) {}
fn vfill(_i: u64, _pg: u64, _at: u64) -> bool { true }
fn grab() -> u64 { frame() }
fn give(pa: u64) { if pa == 0 { wrong(13) } }
/// The count set to what is there: the tables were made by hand.
fn settle() { set_cover(there(true)) }
fn vgone(_i: u64) { wrong(20) }
fn inode_free(_i: u64) { wrong(20) }
fn on_volume(i: u64) -> bool {
    store(PASSED, word(PASSED) + 1)
    (side(i) >> SD_VOL_SHIFT) & 0xf != 0
}
/// Record `i` stands for a disk's file, the first of chain `c`.
fn on_disk(i: u64, c: u64) {
    ip(i, SIDE, (side(i) & 0xffffffffffff) | (1 << SD_VOL_SHIFT) | (word(HEADS + c) << SD_NEXT_SHIFT))
    store(HEADS + c, i + 1)
}
/// `n` files in memory, from record `i` on.
fn in_memory(i: u64, n: u64) {
    var k = i
    while k < i + n {
        ip(k, I_MODE, S_IFREG)
        ip(k, I_BLOCKS, 1)
        k += 1
    }
    if word(S_NEXT) < i + n { store(S_NEXT, i + n) }
}
/// Where the last taking stopped: page `pg` of record `i`, the first of chain `i`.
fn stopped(i: u64, pg: u64) {
    put_vf(VF_HAND, i)
    put_vf(VF_PAGE, pg)
    put_vf(VF_FILE, i + 1)
}
fn is_regular(i: u64) -> bool { ig(i, I_MODE) & S_IFMT == S_IFREG }
fn give_as(pa: u64, _keep: bool) {
    if word(BARRED) == 0 { wrong(12) }
    if pa == 0 { wrong(13) }
    store(GONE, word(GONE) + 1)
}
fn cut(i: u64, size: u64) {
    if size != 0 || ig(i, I_BLOCKS) != 0 { wrong(14) }
    store(HELD, word(HELD) + 1)
    ip(i, I_DEPTH, 0)
    ip(i, I_ROOT, 0)
}
fn bar_readers(i: u64) {
    if word(BARRED) != 0 { wrong(15) }
    store(BARRED, i + 1)
}
fn unbar_readers(i: u64) {
    if word(BARRED) != i + 1 { wrong(16) }
    store(BARRED, 0)
}
fn frame() -> u64 {
    let f = word(NEXT)
    store(NEXT, f + PTRS)
    if f + PTRS > WORDS { wrong(17) }
    f * 8
}
/// The word of page `pg` of file `i`, its index made as deep as `d`.
fn slot(i: u64, d: u64, pg: u64) -> u64 {
    ip(i, I_DEPTH, d)
    if d == 0 { return iaddr(i) + I_ROOT * 8 }
    if ig(i, I_ROOT) == 0 {
        let r = frame()
        ip(i, I_ROOT, r)
    }
    let root = ig(i, I_ROOT)
    if d == 1 { return root + pg * 8 }
    let up = root + (pg / PTRS) * 8
    if rd_now(up) == 0 {
        let f = frame()
        store(up / 8, f)
    }
    rd_now(up) + (pg % PTRS) * 8
}
/// Page `pg` of file `i`, with the marks `marks`. A file is in the chain of its own number until it is told otherwise.
fn page(i: u64, d: u64, pg: u64, marks: u64) {
    if side(i) == 0 { on_disk(i, i % 1024) }
    let at = slot(i, d, pg)
    store(at / 8, (i * 65536 + pg + 1) * PAGE | marks)
    let had = ig(i, I_BLOCKS)
    ip(i, I_BLOCKS, had + 1)
    ip(i, I_MODE, S_IFREG)
    if pg > ig(i, LAST) { ip(i, LAST, pg) }
    if word(S_NEXT) <= i { store(S_NEXT, i + 1) }
}
fn file(i: u64, d: u64, n: u64, marks: u64) {
    var pg: u64 = 0
    while pg < n {
        page(i, d, pg, marks)
        pg += 1
    }
}
/// Pages in the index of file `i` that are not to be written, or (`all`) all of them.
fn count(i: u64, all: bool) -> u64 {
    let d = ig(i, I_DEPTH)
    let root = ig(i, I_ROOT)
    if root == 0 { return 0 }
    if d == 0 { return if all || root & SHARED_DIRTY == 0 { 1 } else { 0 } }
    var n: u64 = 0
    var a: u64 = 0
    while a * PTRS <= ig(i, LAST) {
        let f = if d == 1 { root } else { rd_now(root + a * 8) }
        var b: u64 = 0
        while f != 0 && b < PTRS && a * PTRS + b <= ig(i, LAST) {
            let v = rd_now(f + b * 8)
            if v != 0 && (all || v & SHARED_DIRTY == 0) { n += 1 }
            b += 1
        }
        a += 1
    }
    n
}
/// Pages that can be had, counted from the indexes themselves.
fn there(whole: bool) -> u64 {
    var n: u64 = 0
    var i: u64 = 0
    while i < word(S_NEXT) {
        if side(i) != 0 && ig(i, I_MODE) == S_IFREG && ig(i, I_REFS) == 0 && (!whole || side(i) & SD_SHARED == 0) { n += count(i, false) }
        i += 1
    }
    n
}
/// Whether each file has as many pages as it says.
fn books() {
    var i: u64 = 0
    while i < word(S_NEXT) {
        if side(i) != 0 && count(i, true) != ig(i, I_BLOCKS) { wrong(18) }
        i += 1
    }
    if cover() != there(true) { wrong(21) }
    if word(BARRED) != 0 { wrong(19) }
}
/// `n` pages asked for, `want` had: 0, or what was wrong.
fn asked(n: u64, want: u64) -> int {
    settle()
    let got = give_back(n)
    books()
    if got != want { return 1 }
    if word(GONE) != got { return 2 }
    if got < n && cache_free() != 0 { return 3 }
    word(WRONG) as int
}
'''
NEW = '''
    var mem: List[List[u64]] = []
    while (mem.len() as u64) * 256 < WORDS {
        var part: List[u64] = []
        while part.len() < 256 { (mut part).push(0) }
        (mut mem).push(part)
    }
    store(S_VOLF, 1)
    store(S_VLIVE, 1)
    store(NEXT, INODES + 64 * 64)
    put_vf(VF_HASH, HEADS * 8)
    put_vf(VF_HASH + 1, (HEADS + 512) * 8)
'''
FOUR = 'file(0, 2, 3823, REFERENCED)\n    file(1, 2, 3822, REFERENCED)\n    file(2, 2, 3822, REFERENCED)\n    file(3, 2, 3822, REFERENCED)\n'
# (name, words of memory, what its main does after the list is there; 0 is well)
CASES = (
    ('GIVE-JUST-READ', 40000, f'    {FOUR}    asked(4096, 4096)\n'),
    ('GIVE-TOUCH', 9000, '    file(1, 1, 100, REFERENCED)\n    asked(64, 64)\n'),
    ('GIVE-ONE', 9000, '    page(1, 0, 0, REFERENCED)\n    asked(1, 1)\n'),
    ('GIVE-MIDDLE', 12000, '    file(0, 2, 800, REFERENCED)\n    file(1, 2, 800, REFERENCED)\n    file(2, 2, 800, REFERENCED)\n    stopped(1, 600)\n    asked(512, 512)\n'),
    ('GIVE-ALL', 9000, '    file(0, 1, 200, REFERENCED)\n    file(1, 1, 99, 0)\n    page(2, 0, 0, REFERENCED)\n    asked(4096, 300)\n'),
    ('GIVE-NONE', 9000, '''    file(0, 1, 50, REFERENCED)
    ip(0, I_REFS, 1)
    file(1, 1, 50, 0)
    page(1, 1, 60, SHARED_DIRTY)
    ip(1, SIDE, side(1) | SD_SHARED)
    let r = asked(64, 0)
    if r != 0 { return r }
    if count(0, true) != 50 || count(1, true) != 51 { return 4 }
    0
'''),
    ('GIVE-CHANCE', 9000, '''    page(0, 1, 0, REFERENCED)
    page(0, 1, 1, 0)
    let r = asked(1, 1)
    if r != 0 { return r }
    if rd_now(slot(0, 1, 0)) == 0 { return 5 }
    if rd_now(slot(0, 1, 1)) != 0 { return 6 }
    0
'''),
    ('GIVE-LOOKS', 13000, '''    file(0, 2, 2000, REFERENCED)
    file(1, 2, 2000, REFERENCED)
    let r = asked(256, 256)
    if r != 0 { return r }
    if word(LOOKS) > 256 * 5 + 2048 { return 7 }
    0
'''),
    ('GIVE-NONE-MANY', 140000, '''    in_memory(1, 2000)
    page(0, 0, 0, 0)
    ip(0, I_REFS, 1)
    settle()
    let got = back(1, false, false)
    if got != 0 { return 1 }
    if word(PASSED) > 4 { return 9 }
    if word(CHAINS) > 2100 { return 10 }
    books()
    word(WRONG) as int
'''),
    ('GIVE-ONE-MANY', 140000, '''    in_memory(0, 2001)
    page(2001, 0, 0, REFERENCED)
    page(2002, 0, 0, 0)
    ip(2002, I_REFS, 1)
    settle()
    let got = back(1, false, false)
    if got != 1 { return 1 }
    if word(PASSED) > 8 { return 9 }
    books()
    word(WRONG) as int
'''),
    ('GIVE-CHAIN', 10000, '''    var i: u64 = 0
    while i < 6 {
        on_disk(i, 700)
        file(i, 1, 5, 0)
        i += 1
    }
    settle()
    var k: u64 = 0
    while k < 30 {
        if back(1, true, true) != 1 { return 1 }
        k += 1
    }
    if back(1, true, true) != 0 || cache_free() != 0 { return 3 }
    books()
    word(WRONG) as int
'''),
    ('GIVE-BEHIND', 9000, '''    on_disk(0, 5)
    on_disk(1, 5)
    file(0, 1, 3, 0)
    file(1, 1, 3, 0)
    put_vf(VF_HAND, 5)
    put_vf(VF_FILE, 1)
    put_vf(VF_PAGE, 2)
    asked(7, 6)
'''),
    ('COUNT-HOLD', 9000, '''    file(0, 1, 3, 0)
    settle()
    if cover() != 3 || cache_free() != 3 { return 21 }
    hold(0)
    if cover() != 0 { return 23 }
    hold(0)
    books()
    word(WRONG) as int
'''),
    ('COUNT-RELEASE', 9000, '''    in_memory(1, 1)
    ip(1, I_REFS, 1)
    ip(1, I_NLINK, 1)
    file(0, 1, 3, 0)
    ip(0, I_NLINK, 1)
    ip(0, I_REFS, 2)
    settle()
    release(1)
    release(0)
    if cover() != 0 { return 23 }
    release(0)
    if cover() != 3 { return 22 }
    release(0)
    books()
    word(WRONG) as int
'''),
    ('COUNT-PAGE', 9000, '''    file(0, 1, 3, 0)
    file(1, 1, 3, 0)
    ip(1, I_REFS, 1)
    settle()
    store(LOOSE, 1)
    ip(0, LAST, 9)
    ip(1, LAST, 9)
    if frame_for(0, 9) == 0 || frame_for(1, 9) == 0 || frame_for(0, 2) == 0 { return 1 }
    if cover() != 4 { return 22 }
    books()
    word(WRONG) as int
''', ('data_frame', 'frame_for')),
    ('COUNT-RUN', 26000, '''    file(0, 1, 3, 0)
    file(1, 1, 3, 0)
    ip(1, I_REFS, 1)
    settle()
    store(LOOSE, 1)
    var i: u64 = 0
    while i < 2 {
        let list = frame()
        var k: u64 = 0
        while k < PTRS {
            let f = if k < 4 || k >= RUN_PAGES && k < RUN_PAGES + RUN_INDEX { frame() } else { 0 }
            store(list / 8 + k, f)
            k += 1
        }
        ip(i, LAST, 8)
        install_run(i, 5, 4, list)
        i += 1
    }
    if cover() != 7 { return 22 }
    books()
    word(WRONG) as int
''', ('install_run', 'run_index')),
    ('COUNT-CUT', 9000, '''    file(0, 1, 10, 0)
    file(1, 1, 10, 0)
    ip(1, I_REFS, 1)
    page(2, 0, 0, 0)
    settle()
    if cover() != 11 { return 21 }
    bar_readers(0)
    cut(0, 4 * PAGE)
    if cover() != 5 { return 23 }
    cut(1, 0)
    if cover() != 5 { return 23 }
    cut(0, 0)
    cut(2, 0)
    unbar_readers(0)
    if cover() != 0 { return 23 }
    books()
    word(WRONG) as int
''', ('cut', 'free_leaves', 'frame_of')),
    ('COUNT-MARK', 9000, '''    file(0, 1, 3, 0)
    settle()
    page(0, 1, 6, SHARED_DIRTY)
    set_cover(4)
    put_side(0, side(0) | SD_SHARED)
    if cover() != 0 { return 23 }
    put_side(0, side(0) | SD_SHARED | (1 << SD_GEN_SHIFT))
    if cover() != 0 { return 23 }
    let at = slot(0, 1, 6)
    store(at / 8, rd_now(at) & !SHARED_DIRTY)
    put_side(0, side(0) & !SD_SHARED)
    if cover() != 4 { return 22 }
    books()
    word(WRONG) as int
'''),
    ('COUNT-LOST', 9000, '''    file(0, 1, 5, 0)
    file(1, 1, 3, 0)
    ip(0, I_NLINK, 1)
    set_cover(2)
    hold(0)
    if cover() != NO_COUNT || word(SAID) != 1 { return 24 }
    if cache_free() != 3 { return 25 }
    release(0)
    hold(1)
    if cover() != NO_COUNT || word(SAID) != 1 { return 24 }
    if cache_free() != 5 { return 25 }
    if give_back(9) != 5 || give_back(1) != 0 || cache_free() != 0 { return 25 }
    word(WRONG) as int
'''),
    ('GIVE-ANY', 18000, '''    var x: u64 = 20261227
    var round: u64 = 0
    while round < 20 {
        var k = INODES
        while k < word(NEXT) {
            store(k, 0)
            k += 1
        }
        k = 0
        while k < 3 {
            store(HEADS + k, 0)
            k += 1
        }
        store(S_VOLF, 1)
        store(S_VLIVE, 1)
        store(NEXT, INODES + 64 * 64)
        store(GONE, 0)
        var i: u64 = 0
        while i < 6 {
            x = (x * 1103515245 + 12345) % 2147483648
            let kind = (x / 65536) % 8
            let d = if kind == 0 { 0 } else if kind == 7 { 2 } else { 1 }
            if kind != 6 { on_disk(i, (x / 1024) % 3) } else { in_memory(i, 1) }
            var pg: u64 = 0
            while kind != 6 && pg < (if d == 0 { 1 } else { 12 }) {
                x = (x * 1103515245 + 12345) % 2147483648
                let r = (x / 65536) % 16
                if r >= 4 {
                    page(i, d, pg * (if d == 2 { 97 } else { 1 }), if r >= 8 { REFERENCED } else if r == 4 && kind == 5 { SHARED_DIRTY } else { 0 })
                    if r == 4 && kind == 5 { ip(i, SIDE, side(i) | SD_SHARED) }
                }
                pg += 1
            }
            if kind == 3 { ip(i, I_REFS, 1) }
            if kind == 4 && ig(i, I_MODE) != 0 { ip(i, I_MODE, S_IFDIR) }
            i += 1
        }
        x = (x * 1103515245 + 12345) % 2147483648
        put_vf(VF_HAND, (x / 65536) % 7)
        put_vf(VF_PAGE, (x / 1048576) % 14)
        put_vf(VF_FILE, (x / 8192) % 8)
        let n = 1 + (x / 4096) % 40
        let whole = (x / 512) % 2 == 0
        settle()
        let most = there(whole)
        if whole && gives_walk() != most { return 8 }
        let got = back(n, whole, true)
        books()
        if got != (if most < n { most } else { n }) { return 1 }
        if word(GONE) != got || there(whole) != most - got { return 2 }
        if word(WRONG) != 0 { return word(WRONG) as int }
        round += 1
    }
    0
'''))
SAYS = {20: 'a file with a name was removed', 21: 'the count of pages that give way is not what is there', 22: 'pages give way and are not counted', 23: 'pages are counted that do not give way', 1: 'not as many pages came as there were', 2: 'the pages that went are not those that were counted', 3: 'fewer came than were asked for, and some are left',
        24: 'a wrong count is used, or said more than once', 25: 'with a wrong count, what gives way is not found',
        4: 'a page went that must stay', 5: 'the page that was read went', 6: 'the page that was not read stayed', 7: 'too many looks', 9: 'files in memory were looked at', 10: 'too many chains were looked into', 8: '`cache_free` counts otherwise',
        11: 'an index written with readers in', 12: 'a page given back with readers in', 13: 'no page given back', 14: 'an index cut that is not empty', 18: "a file's count of its pages is wrong",
        15: 'readers barred twice', 16: 'readers let in that were not barred', 17: 'the case has too little memory', 19: 'readers left barred'}


def function(source, name):
    m = re.search(rf"^(?:pub )?fn {re.escape(name)}\(.*?^\}}\n", source, re.M | re.S)
    return m[0] if m else None


def program(source, words, more=()):
    """(the program but for its main, None) or (None, why)."""
    names = REAL + tuple(more)
    real = [function(source, n) for n in names]
    if None in real:
        return None, f'kernel/tree/tree.lu does not define fn {names[real.index(None)]}'
    fakes = FAKES
    for n in more:  # the kernel's own in place of this program's
        fakes = fakes.replace(function(fakes, n) or '\0', '')
    text = (fakes + '\n'.join(real + [h for h in (function(source, n) for n in HELP) if h])).replace('frames.', '').replace('testwords.', '')
    consts = ''
    for n in sorted(set(re.findall(r'\b[A-Z][A-Z0-9_]+\b', re.sub(r'//.*', '', text + NEW + ''.join(c[2] for c in CASES))))):
        if n in ('WORDS', 'NONE') or re.search(rf'^const {n}: ', text, re.M):
            continue
        m = re.search(rf'^(?:pub )?const {n}: u64 = ((?:0x)?[0-9a-f_]+)\b', source, re.M)
        if not m:
            return None, f'kernel/tree/tree.lu has no literal const {n}'
        consts += f'const {n}: u64 = {m[1]}\n'
    return consts + f'const WORDS: u64 = {words}\n' + text, None


def threaded(text):
    """The list `mem` handed to every function of the program and from each call to the next, as the last argument: what the
    others say is worked out before it is lent."""
    names = '|'.join(re.findall(r'^(?:pub )?fn (\w+)\(', text, re.M))
    out = list(text)
    for c in re.finditer(rf'(fn )?(?<![\w.])(?:{names})\(', re.sub(r'//.*', lambda k: ' ' * len(k[0]), text)):
        at, deep = c.end(), 1
        while deep:
            deep += {'(': 1, ')': -1}.get(text[at], 0)
            at += 1
        some = ', ' if text[c.end():at - 1].strip() else ''
        out[at - 1] = some + ('mut mem: List[List[u64]])' if c[1] else 'mut mem)')
    return ''.join(out)


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    source = Path(sys.argv[2] if len(sys.argv) == 3 else ROOT / 'kernel/tree/tree.lu').read_text()
    good = 0
    with tempfile.TemporaryDirectory(prefix='give-back-') as tmp:
        for name, words, body, *more in CASES:
            text, why = program(source, words, *more)
            if text:
                text = threaded(text + 'fn case() -> int {\n' + body + '}\n' + 'fn main() -> int {' + NEW + '    case()\n}\n').replace('fn main(mut mem: List[List[u64]])', 'fn main()')
                case = Path(tempfile.mkdtemp(dir=tmp)) / 'main.lu'  # the interpreter takes every file of a directory as one module
                case.write_text(text)
                p = subprocess.run([sys.argv[1], str(case)], capture_output=True, text=True, timeout=300)
                why = '' if p.returncode == 0 else SAYS.get(p.returncode, '') if not p.stderr.strip() else ''
                if p.returncode:
                    why = f'exit {p.returncode}' + (f', {why}' if why else '') + ''.join('\n    | ' + l[:300] for l in (p.stdout + p.stderr).strip().splitlines()[:6])
            print(f'{"FAIL" if why else "PASS"} GIVE-BACK {name}' + (f': {why}' if why else ''))
            good += not why
    print(f'GIVE-BACK cases={len(CASES)} {"ok" if good == len(CASES) else f"failed={len(CASES) - good}"}')
    return 0 if good == len(CASES) else 1


if __name__ == '__main__':
    sys.exit(main())
