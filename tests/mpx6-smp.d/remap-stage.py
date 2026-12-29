#!/usr/bin/env python3
"""Add witnesses only to a disposable copy of the normal SMP test tree."""
from pathlib import Path
import shutil
import sys


def stage(src, out):
    if not (src / 'kernel/lockled/lockled.lu').is_file() or out.exists():
        raise ValueError('need a ledger tree and fresh destination')
    shutil.copytree(src, out, symlinks=True)

    def path(m):
        return out / 'kernel' / m / (m + '.lu')

    def edit(m, old, new, fn=None):
        text = path(m).read_text()
        a = text.index('fn ' + fn + '(') if fn else 0
        b = text.index('\n}', a) if fn else len(text)
        if text[a:b].count(old) != 1:
            raise ValueError(f'{m}.{fn}: expected one {old!r}')
        path(m).write_text(text[:a] + text[a:b].replace(old, new) + text[b:])

    def after(m, old, extra, fn=None):
        edit(m, old, old + '\n' + extra, fn)

    with path('lockled').open('a') as f:
        f.write('''
/// Bit zero: the kernel lock. Bit one: the word guarding this very root.
pub fn remap_words(root: u64) -> u64 {
    let c = percpu.index()
    var bits: u64 = if kernel_owned(c) { 1 } else { 0 }
    var i: u64 = 0
    while i < rd(own(c, MPN)) {
        if rd(own(c, MP + i)) == root { bits = bits | 2 }
        i += 1
    }
    bits
}
''')
    with path('testwords').open('a') as f:
        f.write(Path(__file__).with_name('remap.lu').read_text())
    after('user', '    if nr == SYS_GETPPID {', '''        if a0 == 0x5105dd00 {
            if a1 == 32 { return testwords.rm_start(a2) }
            return testwords.rm_read(a1)
        }''')
    after('user', '        sched.mm_wait_free(h, g, t)', '        testwords.rm_linger(nr)', 'mm_take_entry')
    after('user', '        if h == 0 {', '''            if nr == SYS_MREMAP && w == 0 && testwords.rm_read(0) == 24 {
                testwords.rm_put(22, 1)
            }''', 'mm_take_entry')
    edit('sched', '                return (w, 0, h, g, 0)', '''                testwords.rm_busy(h, field(o, offset_of(Thread, cr3)))
                return (w, 0, h, g, 0)''')
    after('process', '    sched.exec_alone()', '    if testwords.rm_read(0) == 24 { testwords.rm_put(21, 1) }')
    after('tlb', '    if sent == 0 {', '        testwords.rm_request(pml4, op == RANGE, 0)', 'request')
    edit('tlb', '    if long_cyc != 0 {', '    testwords.rm_request(pml4, op == RANGE, sent)\n    if long_cyc != 0 {', 'request')
    after('testwords', '    cput(c, C_OPEN, 0)', '''    if key == 25 && rm_read(0) == 9 {
        rm_put(23, rm_read(23) + 1)
        if d > rm_read(24) { rm_put(24, d) }
    }''')
    # Slot turns count only while a marked search runs. Do not count setup,
    # teardown, the reference walk, or ordinary test images' hot paths.
    for fn, loop in [('map_at', 'r < top'), ('reserved_from', 'i < RESV'), ('resv_at', 'i < RESV'),
                     ('extent_taken', 'i < RESV'), ('extent_taken', 'r < top')]:
        after('vm', f'    while {loop} {{', '        if testwords.rm_read(7) == 1 { testwords.rm_count(8) }', fn)
    text = path('vm').read_text()
    start = text.index('fn classify(')
    old = text[start:text.index('\n}', start)+2]
    # The small reference classifier deliberately keeps the old page walk.
    oracle = Path(__file__).with_name('remap-oracle.lu').read_text()
    edit('vm', old, oracle + '\n' + old)
    edit('vm', '    let (kind, which, lf) = classify(a, pml4, old, os)', '''    testwords.rm_stage(1, pml4)
    testwords.rm_put(7, 1)
    let (kind, which, lf) = classify(a, pml4, old, os)
    testwords.rm_put(7, 0)
    if testwords.rm_read(0) == 8 {
        let (okind, oi, oflags) = reference_classify(a, pml4, old, os)
        testwords.rm_count(25)
        if kind != okind || which != oi || lf != oflags { testwords.rm_count(26) }
    }''')
    after('vm', '    if ns < os {', '        testwords.rm_stage(2, pml4)')
    after('vm', '    // Larger: in place when every page up to the new size is free.', '''    testwords.rm_stage(4, pml4)
    testwords.rm_put(7, 1)''')
    edit('vm', '    if room {', '''    testwords.rm_put(7, 0)
    if testwords.rm_read(0) == 8 {
        var possible = ns <= paging.USER_TOP - old
        var pg0 = old + os
        while possible && pg0 < old + ns {
            if taken(a, pml4, pg0) { possible = false }
            pg0 += PAGE
        }
        if possible != room { testwords.rm_count(26) }
        testwords.rm_count(27)
    }
    if room {''')
    edit('vm', '    let va = pick(a, pml4, ns)', '''    testwords.rm_stage(8, pml4)
    let predicted = if testwords.rm_read(0) == 8 { same_pick(a, pml4, ns) } else { 0 }
    let va = pick(a, pml4, ns)
    testwords.rm_put(28, va)
    if testwords.rm_read(0) == 8 {
        if predicted != va { testwords.rm_count(26) }
        testwords.rm_count(29)
    }''')
    after('vm', 'fn map_run(pml4: u64, lo: u64, hi: u64, lf: u64, root: bool) -> bool {', '    testwords.rm_stage(16, pml4)')
    edit('vm', 'if !map_like(pml4, pg, lf, root) {', 'if testwords.rm_fail(true) || !map_like(pml4, pg, lf, root) {', 'map_run')
    after('vm', 'fn move_pages(pml4: u64, from: u64, to: u64, n: u64, keep: u64, root: bool) -> bool {', '    testwords.rm_stage(32, pml4)')
    if 'fn stage_move(' in text:
        after('vm', '    while pg < hi {', '        testwords.rm_count(9)', 'stage_move')
        edit('vm', 'if !stage_leaf(', 'if testwords.rm_fail(false) || !stage_leaf(', 'stage_move')
        after('vm', '    if !stage_move(pml4, from, to, n, root) { return false }', '    testwords.rm_pause(to)')
    else:
        after('vm', '    var k: u64 = 0', '    testwords.rm_pause(to)', 'move_pages')
        after('vm', '    while k < n {', '        testwords.rm_count(9)', 'move_pages')
        edit('vm', 'if !put_leaf(pml4, to + k, pa, lf & !paging.US)',
             'if testwords.rm_fail(false) || !put_leaf(pml4, to + k, pa, lf & !paging.US)', 'move_pages')


if __name__ == '__main__':
    stage(*map(Path, sys.argv[1:]))
