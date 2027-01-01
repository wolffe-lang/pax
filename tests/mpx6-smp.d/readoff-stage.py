#!/usr/bin/env python3
"""One disposable image from the normal test-words sources, never the shipping kernel: a small file read answered before
the kernel lock, by a test reader put in kernel/fastcall's dispatch. The shipped kernel answers no read there; this
reader exists to race the rest of the kernel, and it holds itself still at one chosen point so that a race happens:
  getppid with a0 = 0x5105fd40, a1 = point | cycles << 3, a2 = a page-aligned buffer, a3 (r10) = a descriptor
      up to 4,096 bytes from offset 0 of the regular file copied to the buffer, the count answered. -EAGAIN (the locked
      getppid's answer to the mark) when the reader refused: a descriptor, a page or an inode it may not use now.
      The point holds for those cycles; point 5 until a change is seen waiting for a reader, and at most so long by the TSC.
      The points: 1 a descriptor's flags read and its node not yet; 2 a file's index depth read and its root not yet;
      3 the page found and nothing copied; 4 half of it copied; 5 a word of the process area's first page about to be
      read, its translation dropped first; 0 none.
  getppid with a0 = 0x5105fd41 (i)   counter i: 0 the readers a change waited for (kernel/sched's readers_gone), 1 the
      reads refused because the descriptor table moved, 2 those refused because the inode was barred
Where the kernel answers pread64 itself (kernel/tree's `read_ready`), the same points are put in its own functions, so the
ordinary pread64 stands still there, for the readfast kind:
  getppid with a0 = 0x5105fd42, a1 = point | cycles << 3, a2 = until: the point every such answer stops at from now on (0
      none), for those cycles; or, at most so long, until (1) a change is seen waiting for a reader, or (2) the point is
      set again. So a slow host makes a row slower, not blind. Such a hold is counted in turns of 4,000 cycles, so it lasts
      longer by the clock where the host sets a virtual processor aside; point 5 alone ends by the TSC. Two points
      more: 6 a file's read words found held and its buffers not yet asked; 7 a record taken for a new inode and
      nothing written in it, its maker holding the kernel lock (for the cycles alone)
  getppid with a0 = 0x5105fd41 (i)   counter 3 the preads answered before the lock, 4 those tried there and refused, 5 the
      last inode record made + 1, 6 the first number never used, 7 and 8 the TSC where a maker stood still and went on
  getppid with a0 = 0x5105fd43, a1 = 0 this processor's timer ticks + 1, or 1 counter 7: answered before the lock, so that a
      program sees a maker stand while it holds the lock. -EAGAIN when refused there: ask again
A frame kernel/tree gives back is filled with 0x5a first, so a reader left on it is seen.
The reader uses what the tree has: kernel/tree's `barred` and kernel/files' A_FDSEQ where they exist, and nothing where
they do not. So on a tree without them it is a reader with no protection, and the rows are red by what it reads."""
import pathlib
import shutil
import sys

PICK = 'fn pick(nr: u64, a0: u64, f: u64) -> u64 {\n'
PICK_NEW = PICK + '    if nr == 110 && a0 == 0x5105fd40 { return STAGED } // tests/mpx6-smp.d/readoff-stage.py\n'
COMPUTE = 'fn compute(which: u64, f: u64) -> (u64, bool, u64, u64, u64) {\n'
COMPUTE_NEW = COMPUTE + '''    if which == STAGED { // tests/mpx6-smp.d/readoff-stage.py
        let dst = target(paging.live(), word(f, 11), 4096)
        if dst == 0 { return (0, false, 0, 0, 0) }
        let ctl = word(f, W_RSI)
        let i = files.ro_fd(sched.proc_area(sched.self_slot()), word(f, 5), ctl & 7, ctl >> 3)
        if i == 0xffffffff { return (0, false, 0, 0, 0) }
        let n = tree.ro_read(i, dst, ctl & 7, ctl >> 3)
        return (n, n != 0, 0, 0, 0)
    }
'''
LOOK_PICK = '    if nr == 110 && a0 == 0x5105fd43 { return LOOK } // tests/mpx6-smp.d/readoff-stage.py\n'
LOOK_COMPUTE = '    if which == LOOK { return (tree.rf_look(word(f, W_RSI)), true, 0, 0, 0) }\n'
LOOK = 'const LOOK: u64 = 0xfd // tests/mpx6-smp.d/readoff-stage.py\n'
CONST = 'const TEST: u64 = 0xff'
FILES = '''
// --- the test reader (tests/mpx6-smp.d/readoff-stage.py) ---
extern "c" fn pax_invlpg(va: u64)
extern "c" fn pax_rdtsc() -> u64
var ro_moved: u64 = 0
pub fn ro_seq() -> u64 {
    // # Safety: a test counter; its one reader at a time writes it.
    unsafe { ro_moved }
}
pub fn ro_fd(a: u64, fd: u64, at: u64, cyc: u64) -> u64 {
    if at == 5 {
        let seen = sched.ro_waits()
        // # Safety: boot/fpu.S's RDTSC.
        let end = unsafe { pax_rdtsc() } + cyc
        // # Safety: as above.
        while sched.ro_waits() == seen && unsafe { pax_rdtsc() } < end {
            testwords.rp_spin(4000)
        }
        // # Safety: INVLPG of the area's first page: no memory touched.
        unsafe { pax_invlpg(a) }
        if get(a, A_CWD) == 0xffffffffffffffff { return tree.NONE }
    }
    if fd >= FDS { return tree.NONE }
SEQ_OPEN    let k = get(a, fdw(fd, D_KIND))
    let fl = get(a, fdw(fd, D_FLAGS))
    if at == 1 { testwords.rp_spin(cyc) }
    let n = get(a, fdw(fd, D_NODE))
SEQ_CLOSE    if k != K_FILE || fl & O_ACCMODE == O_WRONLY || ty(n) != T_INO { return tree.NONE }
    rf(n)
}
'''
SEQ_OPEN = '    let s = get(a, A_FDSEQ)\n'
SEQ_CLOSE = '''    if s % 2 != 0 || get(a, A_FDSEQ) != s {
        // # Safety: as `ro_seq`.
        unsafe { ro_moved = ro_moved + 1 }
        return tree.NONE
    }
'''
TREE = '''
// --- the test reader (tests/mpx6-smp.d/readoff-stage.py) ---
var ro_kept: u64 = 0
pub fn ro_barred() -> u64 {
    // # Safety: a test counter; its one reader at a time writes it.
    unsafe { ro_kept }
}
pub fn ro_read(i: u64, dst: u64, at: u64, cyc: u64) -> u64 {
BARRED    if ig(i, I_MODE) & S_IFMT != S_IFREG { return 0 }
    let size = ig(i, I_SIZE)
    let n = if size < PAGE { size } else { PAGE }
    let d = ig(i, I_DEPTH)
    if at == 2 { testwords.rp_spin(cyc) }
    let root = ig(i, I_ROOT)
    if root == 0 || n < 2 { return 0 }
    var pa = root & FRAME_MASK
    var k = d
    while k > 0 {
        pa = rd(pa + hh()) & FRAME_MASK
        if pa == 0 { return 0 }
        k -= 1
    }
    if at == 3 { testwords.rp_spin(cyc) }
    let half = n / 2
    bcopy(dst, pa + hh(), half)
    if at == 4 { testwords.rp_spin(cyc) }
    bcopy(dst + half, pa + hh() + half, n - half)
    n
}
'''
BARRED = '''    if barred(i) {
        // # Safety: as `ro_barred`.
        unsafe { ro_kept = ro_kept + 1 }
        return 0
    }
'''
GIVE = 'fn give(pa: u64) {\n'
GIVE_NEW = GIVE + '''    var q: u64 = 0 // tests/mpx6-smp.d/readoff-stage.py: a reader left on this frame sees the pattern
    while q < PTRS {
        wr(pa + hh() + q * 8, 0x5a5a5a5a5a5a5a5a)
        q += 1
    }
'''
WAITED = '            let n = percpu.sections(r)\n'
WAITED_NEW = WAITED + '''            // # Safety: a test counter, under the kernel lock (tests/mpx6-smp.d/readoff-stage.py).
            unsafe { ro_waited = ro_waited + 1 }
'''
SCHED = '''
// --- the test reader's count (tests/mpx6-smp.d/readoff-stage.py) ---
var ro_waited: u64 = 0
pub fn ro_waits() -> u64 {
    // # Safety: a test counter, written under the kernel lock.
    unsafe { ro_waited }
}
'''
REAL_TREE = '''
// --- the kernel's own answer, held still (tests/mpx6-smp.d/readoff-stage.py) ---
extern "c" fn pax_invlpg(va: u64)
extern "c" let pax_rf_words: *u64
// the counts and the armed point, shared by several processors: words of their own (boot/tree.S, staged)
const RF_YES: u64 = 0
const RF_NO: u64 = 1
const RF_CTL: u64 = 2
const RF_UNTIL: u64 = 3
const RF_MADE: u64 = 4 // the last record made, + 1
const RF_FROM: u64 = 5 // the TSC where its making stood still at point 7, and where it went on
const RF_TO: u64 = 6
extern "c" fn pax_rdtsc() -> u64
fn rf_cell(i: u64) -> *u64 {
    // # Safety: the cast only; word i < 8 of the staged pax_rf_words.
    unsafe { (pax_rf_words as u64 + i * 8) as *u64 }
}
fn rf_put(i: u64, v: u64) {
    // # Safety: as `rf_cell`; one aligned word.
    unsafe { rf_cell(i).atomic_store(v, Order.seq_cst) }
}
/// Record `i` is taken for a new inode, nothing written in it yet: under the kernel lock, so for the cycles alone.
fn rf_making(i: u64) {
    rf_put(RF_MADE, i + 1)
    let c = rf_word(RF_CTL)
    if c & 7 != 7 { return }
    // # Safety: boot/fpu.S's RDTSC.
    rf_put(RF_FROM, unsafe { pax_rdtsc() })
    testwords.rp_spin(c >> 3)
    // # Safety: as above.
    rf_put(RF_TO, unsafe { pax_rdtsc() })
}
/// This processor's ticks, or where the last maker stood still: for a caller without the kernel lock.
pub fn rf_look(what: u64) -> u64 {
    if what != 0 { return rf_word(RF_FROM) }
    if percpu.index() == 0 { timer.ticks() + 1 } else { percpu.get(percpu.mine(), percpu.TICKS) + 1 }
}
fn rf_due() -> bool {
    let _held = rf_at(6)
    true
}
pub fn rf_arm(v: u64, until: u64) {
    rf_put(RF_UNTIL, until)
    rf_put(RF_CTL, v)
}
fn rf_word(i: u64) -> u64 {
    // # Safety: as `bar_word`.
    unsafe { rf_cell(i).atomic_load(Order.seq_cst) }
}
pub fn rf_tried(i: u64) -> u64 {
    if i == 3 { return st_now(S_NEXT) }
    rf_word(if i == 0 { RF_YES } else if i == 1 { RF_NO } else if i == 2 { RF_MADE } else if i == 4 { RF_FROM } else { RF_TO })
}
pub fn rf_count(yes: bool) {
    // # Safety: as `bar_word`.
    let _n = unsafe { rf_cell(if yes { RF_YES } else { RF_NO }).atomic_add(1, Order.seq_cst) }
}
/// Stand still when this is the armed point and this processor holds an open permit (never a locked caller).
pub fn rf_at(at: u64) -> bool {
    let c = rf_word(RF_CTL)
    if c & 7 != at || percpu.permit(percpu.mine()) == 0 { return false }
    let until = rf_word(RF_UNTIL)
    if until == 0 {
        testwords.rp_spin(c >> 3)
        return true
    }
    let seen = sched.ro_waits()
    if at == 5 {
        // # Safety: boot/fpu.S's RDTSC.
        let end = unsafe { pax_rdtsc() } + (c >> 3)
        // # Safety: as above.
        while sched.ro_waits() == seen && unsafe { pax_rdtsc() } < end {
            testwords.rp_spin(4000)
        }
        return true
    }
    var left = c >> 3
    while left > 4000 && (if until == 1 { sched.ro_waits() == seen } else { rf_word(RF_CTL) == c }) {
        testwords.rp_spin(4000)
        left -= 4000
    }
    true
}
pub fn rf_area(a: u64) -> bool {
    if !rf_at(5) { return false }
    // # Safety: INVLPG of the area's first page: no memory touched.
    unsafe { pax_invlpg(a) }
    true
}
pub fn rf_copy(dst: u64, src: u64, n: u64) {
    let half = n / 2
    bcopy(dst, src, half)
    let _torn = rf_at(4)
    bcopy(dst + half, src + half, n - half)
}
'''
REAL = {  # the points in the kernel's own functions: (its text, the same held still)
    'fastcall': [('    if which == READ {\n        count(if outcome == 0', '    if which == READ {\n        tree.rf_count(outcome == 0)\n        count(if outcome == 0'),
                 ('    let run = if s2 == 0 { k }', '    let _held = tree.rf_at(3)\n    let run = if s2 == 0 { k }'),
                 ('unsafe { pax_tree_copy(d, s, c) }', 'tree.rf_copy(d, s, c)')],
    'files': [('    let s = now_at(a, A_FDSEQ)\n', '    if tree.rf_area(a) && get(a, A_CWD) == 0xffffffffffffffff { return tree.NONE }\n    let s = now_at(a, A_FDSEQ)\n'),
              ('    let n = now_at(a, fdw(fd, D_NODE))\n', '    let _held = tree.rf_at(1)\n    let n = now_at(a, fdw(fd, D_NODE))\n    if s % 2 != 0 || now_at(a, A_FDSEQ) != s {\n        // # Safety: as `ro_seq`.\n        unsafe { ro_moved = ro_moved + 1 }\n    }\n')],
    'tree': [('pub fn read_ready(i: u64, off: u64, n: u64) -> (u64, u64, u64) {\n', 'pub fn read_ready(i: u64, off: u64, n: u64) -> (u64, u64, u64) {\n    if barred(i) {\n        // # Safety: as `ro_barred`.\n        unsafe { ro_kept = ro_kept + 1 }\n    }\n'),
             ('    let d = ig(i, I_DEPTH)\n    let root = ig_now(i, I_ROOT)\n    if root == 0 || pg >= cap_pages(d) { return 0 }\n',
              '    let d = ig(i, I_DEPTH)\n    let _held = rf_at(2)\n    let root = ig_now(i, I_ROOT)\n    if root == 0 || pg >= cap_pages(d) { return 0 }\n'),
             ('ig_now(i, I_VW) & !VW_DUE == VW_TAG && volume.inode_held(', 'ig_now(i, I_VW) & !VW_DUE == VW_TAG && rf_due() && volume.inode_held('),
             ('    let i = place_take(over)\n    if i == NONE { return NONE }\n', '    let i = place_take(over)\n    if i == NONE { return NONE }\n    rf_making(i)\n')]}
WORDS_AT = '        .p2align 6\n        .globl pax_scratch\npax_scratch:\n'
REAL_MARKS = ('\n        if a0 == 0x5105fd43 { return 0xfffffffffffffff5 }'
              '\n        if a0 == 0x5105fd42 { tree.rf_arm(a1, a2); return 0 }'
              '\n        if a0 == 0x5105fd41 && a1 >= 3 { return tree.rf_tried(a1 - 3) }')
ANCHOR = '    if nr == SYS_GETPPID {'
MARKS = ('\n        if a0 == 0x5105fd40 { return 0xfffffffffffffff5 }'
         '\n        if a0 == 0x5105fd41 { return if a1 == 0 { sched.ro_waits() } else if a1 == 1 { files.ro_seq() } '
         'else { tree.ro_barred() } }')


def one(text, old, new, what):
    if text.count(old) != 1:
        raise ValueError(f'{what}: expected one {old!r}, found {text.count(old)}')
    return text.replace(old, new)


def edit(out, rel, *pairs, tail=''):
    p = out / rel
    text = p.read_text()
    for old, new in pairs:
        text = one(text, old, new, rel)
    p.write_text(text + tail)


def uses(text, *mods):
    for m in mods:
        if f'\nuse {m}\n' not in text:
            text = text.replace('\nuse ', f'\nuse {m}\nuse ', 1)
    return text


def stage(src, out):
    if not (src / 'kernel/lockled/lockled.lu').is_file() or out.exists():
        raise ValueError('need test-words source and a fresh destination')
    shutil.copytree(src, out, symlinks=True)
    text = {m: (out / f'kernel/{m}/{m}.lu').read_text() for m in ('tree', 'files', 'sched')}
    real = 'pub fn read_ready(' in text['tree']
    seq, bar, gone = 'A_FDSEQ' in text['files'], 'pub fn barred(' in text['tree'], 'pub fn readers_gone(' in text['sched']
    edit(out, 'kernel/fastcall/fastcall.lu', (PICK, PICK_NEW + (LOOK_PICK if real else '')),
         (COMPUTE, COMPUTE_NEW + (LOOK_COMPUTE if real else '')), (CONST, (LOOK if real else '') + 'const STAGED: u64 = 0xfe // tests/mpx6-smp.d/readoff-stage.py\n' + CONST))
    edit(out, 'kernel/files/files.lu', tail=FILES.replace('SEQ_OPEN', SEQ_OPEN if seq else '')
         .replace('SEQ_CLOSE', SEQ_CLOSE if seq else ''))
    edit(out, 'kernel/tree/tree.lu', (GIVE, GIVE_NEW), tail=TREE.replace('BARRED', BARRED if bar else ''))
    edit(out, 'kernel/sched/sched.lu', *([(WAITED, WAITED_NEW)] if gone else []), tail=SCHED)
    if real:
        for m, pairs in REAL.items():
            edit(out, f'kernel/{m}/{m}.lu', *pairs)
        edit(out, 'kernel/tree/tree.lu', tail=REAL_TREE)
        edit(out, 'boot/tree.S', (WORDS_AT, WORDS_AT.replace('pax_scratch', 'pax_rf_words') + '        .zero 64\n        .p2align 6\n' + WORDS_AT[WORDS_AT.index('        .globl'):]))
    edit(out, 'kernel/user/user.lu', (ANCHOR, ANCHOR + (REAL_MARKS if real else '') + MARKS))
    for m, mods in (('fastcall', ('files', 'tree')), ('files', ('testwords',)), ('tree', ('percpu', 'testwords') if real else ('testwords',)),
                    ('user', ('files', 'sched', 'tree'))):
        p = out / f'kernel/{m}/{m}.lu'
        p.write_text(uses(p.read_text(), *mods))
    print(f'readoff-stage: the test reader staged; the tree has the descriptor sequence: {seq}, the bar: {bar}, the '
          f'wait: {gone}, an answer of its own held still: {real}')


if __name__ == '__main__':
    stage(*map(pathlib.Path, sys.argv[1:]))
