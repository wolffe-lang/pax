#!/usr/bin/env python3
"""Count candidate inspections in the actual scheduler loop of a test-only copy.

The counters use a private page, not a thread or scheduler slot. One lookup
is used by both explicit wakes and clear-child-tid. Keep their costs separate.
Collect waiter and pipe census and selected thread ids only for the probe.
"""
from pathlib import Path
import shutil
import sys

STATE = '''
// One page for the test, accessed under the kernel lock after start.
// 0..4: wakes, selected, scans, visits and peak. 5: clear-child-tid
// active. 6..7: child calls and visits. 8..71: last 64 selected tids.
var fx_page: u64 = 0

fn fx_start() {
    let pa = frames.alloc() else 0
    if pa == 0 { panic.fail("futex probe: no page", pa) }
    // # Safety: initialized once at start with interrupts off.
    unsafe { fx_page = pa + frames.hhdm() }
    var i: u64 = 0
    while i < PAGE / 8 {
        fx_set(i, 0)
        i += 1
    }
}

pub fn fx_read(i: u64) -> u64 {
    if i >= PAGE / 8 { panic.fail("futex probe: read index", i) }
    // # Safety: the reserved frame through the HHDM, bounded above.
    unsafe { ((fx_page + i * 8) as *u64).read_volatile() }
}

fn fx_set(i: u64, value: u64) {
    if i >= PAGE / 8 { panic.fail("futex probe: write index", i) }
    // # Safety: the same reserved frame, initialized before the first write.
    unsafe { ((fx_page + i * 8) as *u64).write_volatile(value) }
}

pub fn fx_child(value: u64) { fx_set(5, value) }

fn fx_selected(s: u64, previous: u64) {
    if fx_read(5) == 0 {
        fx_set(8 + (fx_read(1) + previous) % 64, field(s, offset_of(Thread, pid)))
    }
}

fn fx_record(woke: u64, scans: u64, visits: u64) {
    if fx_read(5) != 0 {
        fx_set(6, fx_read(6) + 1)
        fx_set(7, fx_read(7) + visits)
        fx_set(75, fx_read(75) + woke)
        return
    }
    fx_set(0, fx_read(0) + 1)
    fx_set(1, fx_read(1) + woke)
    fx_set(2, fx_read(2) + scans)
    fx_set(3, fx_read(3) + visits)
    if visits > fx_read(4) { fx_set(4, visits) }
}

pub fn fx_snapshot() -> (u64, u64, u64, u64, u64) {
    fx_validate()
    let leader = field(cur(), offset_of(Thread, lead))
    var sleepers: u64 = 0
    var pipes: u64 = 0
    var first_shared = SLOTS // the bucket of the group's first shared waiter's key (SLOTS: none), for the mixed phase
    var slot = FIRST
    while slot < top() {
        if field(slot, offset_of(Thread, lead)) == leader {
            let kind = field(slot, offset_of(Thread, state))
            if kind == FUTEX { sleepers += 1 }
            if kind == PIPE { pipes += 1 }
            if kind == FUTEX && first_shared == SLOTS && field(slot, offset_of(Thread, fkey)) & 1 == 0 {
                first_shared = futex_bucket(field(slot, offset_of(Thread, fkey)))
            }
        }
        slot += 1
    }
    let peak = fx_read(4)
    fx_set(4, 0)
    (top() - FIRST, sleepers, pipes, peak, first_shared)
}
'''

REPORT = '''    n = put_s(base, n, "futex-work")
    var fi: u64 = 0
    while fi < 4 {
        // a wake answered before the kernel lock is one call and one scan with no visit
        let fx_fast = if fi == 0 || fi == 2 { fa_sum(percpu.FA_WAKES) } else { 0 }
        n = put_dec(base, put_b(base, n, 32), sched.fx_read(fi) + fx_fast)
        fi += 1
    }
    n = put_b(base, n, 10)
    let (fx_high, fx_sleep, fx_pipes, fx_peak, fx_shared) = sched.fx_snapshot()
    n = put_dec(base, put_s(base, n, "futex-state "), fx_high)
    n = put_dec(base, put_b(base, n, 32), fx_sleep)
    n = put_dec(base, put_b(base, n, 32), fx_pipes)
    n = put_dec(base, put_b(base, n, 32), fx_peak)
    n = put_dec(base, put_b(base, n, 32), fx_shared)
    n = put_b(base, n, 10)
    n = put_s(base, n, "futex-check")
    n = put_dec(base, put_b(base, n, 32), sched.fx_read(6))
    n = put_dec(base, put_b(base, n, 32), sched.fx_read(7))
    n = put_dec(base, put_b(base, n, 32), sched.fx_read(72))
    n = put_dec(base, put_b(base, n, 32), sched.fx_read(73))
    n = put_dec(base, put_b(base, n, 32), sched.fx_read(74))
    n = put_dec(base, put_b(base, n, 32), sched.fx_read(75))
    n = put_b(base, n, 10)
    n = put_s(base, n, "futex-order")
    var fj: u64 = 0
    while fj < 64 {
        n = put_dec(base, put_b(base, n, 32), sched.fx_read(8 + fj))
        fj += 1
    }
    n = put_b(base, n, 10)
'''


def one(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'expected one {old!r}, found {text.count(old)}')
    return text.replace(old, new)


def one_in(text, head, old, new):
    """`one`, inside the function whose first line starts with `head` (one such line, its body to the first line that
    is `}` alone): the marker is that function's, whatever other functions hold the same line."""
    if text.count('\n' + head) != 1:
        raise ValueError(f'expected one function {head!r}, found {text.count(chr(10) + head)}')
    start = text.index('\n' + head) + 1
    end = text.index('\n}\n', start) + 3
    return text[:start] + one(text[start:end], old, new) + text[end:]


def instrument(s):
    start = s.index('pub fn futex_wake(')
    end = s.index('\n}', start)
    body = s[start:end]
    body = one(body, '    var woke: u64 = 0', '''    var fx_visits: u64 = 0
    var fx_scans: u64 = 0
    var woke: u64 = 0''')
    loop = '    while link != 0 && woke < n {'
    body = one(body, loop, '    if n != 0 { fx_scans += 1 }\n' + loop + '\n        fx_visits += 1')
    candidate = '        let best = futex_slot(link)'
    body = one(body, candidate, candidate + '''
        if field(best, offset_of(Thread, fkey)) != key { fx_set(74, fx_read(74) + 1) }''')
    slot = '        let bf = field(best, offset_of(Thread, frame))'
    body = one(body, slot, '        fx_selected(best, woke)\n' + slot)
    body = one(body, '\n    woke', '\n    fx_record(woke, fx_scans, fx_visits)\n    woke')
    s = s[:start] + body + s[end:] + STATE + Path(__file__).with_name('futex-check.lu').read_text()
    return one(s, '    put_sv(S_TOP, FIRST) //', '    fx_start()\n    fx_fixture()\n    put_sv(S_TOP, FIRST) //')


def stage(root, out):
    out.mkdir(parents=True, exist_ok=False)
    tree = out / 'kernel'
    shutil.copytree(root / 'kernel', tree)
    for part in ('boot', 'user'):
        (out / part).symlink_to(root / part, target_is_directory=True)
    sched = tree / 'sched/sched.lu'
    sched.write_text(instrument(sched.read_text()))
    fut = tree / 'futex/futex.lu'
    child = '        let _n = sched.futex_wake(k, MATCH_ANY, 1)'
    fut.write_text(one(fut.read_text(), child, '        sched.fx_child(1)\n' + child + '\n        sched.fx_child(0)'))
    proc = tree / 'procfs/procfs.lu'
    marker = '    let total = smp.total()'
    proc.write_text(one_in(proc.read_text(), 'fn paxcpus(', marker, REPORT + marker))


if __name__ == '__main__':
    stage(Path(__file__).resolve().parents[2], Path(sys.argv[1]).resolve())
