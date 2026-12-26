#!/usr/bin/env python3
"""One disposable image from the normal test-words sources, never the shipping kernel: a small file read answered before
the kernel lock, by a test reader put in kernel/fastcall's dispatch. The shipped kernel answers no read there; this
reader exists to race the rest of the kernel, and it holds itself still at one chosen point so that a race happens:
  getppid with a0 = 0x5105fd40, a1 = point | cycles << 3, a2 = a page-aligned buffer, a3 (r10) = a descriptor
      up to 4,096 bytes from offset 0 of the regular file copied to the buffer, the count answered. -EAGAIN (the locked
      getppid's answer to the mark) when the reader refused: a descriptor, a page or an inode it may not use now.
      The points: 1 a descriptor's flags read and its node not yet; 2 a file's index depth read and its root not yet;
      3 the page found and nothing copied; 4 half of it copied; 5 a word of the process area's first page about to be
      read, its translation dropped first; 0 none.
  getppid with a0 = 0x5105fd41 (i)   counter i: 0 the readers a change waited for (kernel/sched's readers_gone), 1 the
      reads refused because the descriptor table moved, 2 those refused because the inode was barred
A frame kernel/tree gives back is filled with 0x5a first, so a reader left on it is seen.
The reader uses what the tree has: kernel/tree's `barred` and kernel/files' A_FDSEQ where they exist, and nothing where
they do not. So on a tree without them it is a reader with no protection, and the rows are red by what it reads."""
import pathlib
import shutil
import sys

PICK = 'fn pick(nr: u64, a0: u64, f: u64) -> u64 {\n'
PICK_NEW = PICK + '    if nr == 110 && a0 == 0x5105fd40 { return READ } // tests/mpx6-smp.d/readoff-stage.py\n'
COMPUTE = 'fn compute(which: u64, f: u64) -> (u64, bool, u64, u64, u64) {\n'
COMPUTE_NEW = COMPUTE + '''    if which == READ { // tests/mpx6-smp.d/readoff-stage.py
        let dst = target(paging.live(), word(f, 11), 4096)
        if dst == 0 { return (0, false, 0, 0, 0) }
        let ctl = word(f, W_RSI)
        let i = files.ro_fd(sched.proc_area(sched.self_slot()), word(f, 5), ctl & 7, ctl >> 3)
        if i == 0xffffffff { return (0, false, 0, 0, 0) }
        let n = tree.ro_read(i, dst, ctl & 7, ctl >> 3)
        return (n, n != 0, 0, 0, 0)
    }
'''
CONST = 'const TEST: u64 = 0xff'
FILES = '''
// --- the test reader (tests/mpx6-smp.d/readoff-stage.py) ---
extern "c" fn pax_invlpg(va: u64)
var ro_moved: u64 = 0
pub fn ro_seq() -> u64 {
    // # Safety: a test counter; its one reader at a time writes it.
    unsafe { ro_moved }
}
pub fn ro_fd(a: u64, fd: u64, at: u64, cyc: u64) -> u64 {
    if at == 5 {
        testwords.rp_spin(cyc)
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
WAITED = '            let n = percpu.get(r, percpu.RP_SECTIONS)\n'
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
    seq, bar, gone = 'A_FDSEQ' in text['files'], 'pub fn barred(' in text['tree'], 'pub fn readers_gone(' in text['sched']
    edit(out, 'kernel/fastcall/fastcall.lu', (PICK, PICK_NEW), (COMPUTE, COMPUTE_NEW),
         (CONST, 'const READ: u64 = 0xfe // tests/mpx6-smp.d/readoff-stage.py\n' + CONST))
    edit(out, 'kernel/files/files.lu', tail=FILES.replace('SEQ_OPEN', SEQ_OPEN if seq else '')
         .replace('SEQ_CLOSE', SEQ_CLOSE if seq else ''))
    edit(out, 'kernel/tree/tree.lu', (GIVE, GIVE_NEW), tail=TREE.replace('BARRED', BARRED if bar else ''))
    edit(out, 'kernel/sched/sched.lu', *([(WAITED, WAITED_NEW)] if gone else []), tail=SCHED)
    edit(out, 'kernel/user/user.lu', (ANCHOR, ANCHOR + MARKS))
    for m, mods in (('fastcall', ('files', 'tree')), ('files', ('testwords',)), ('tree', ('testwords',)),
                    ('user', ('files', 'sched', 'tree'))):
        p = out / f'kernel/{m}/{m}.lu'
        p.write_text(uses(p.read_text(), *mods))
    print(f'readoff-stage: the test reader staged; the tree has the descriptor sequence: {seq}, the bar: {bar}, the '
          f'wait: {gone}')


if __name__ == '__main__':
    stage(*map(pathlib.Path, sys.argv[1:]))
