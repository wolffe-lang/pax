#!/usr/bin/env python3
"""FUTEX-COUNT-STATIC: the count of private futex waiters, from source alone. A wake that finds the count zero may answer
that nobody waits, so a waiter must be counted before it looks at its word for the last time, and until it has left.
  (a) kernel/sched has `const FCOUNTS: u64 = 65536` and boot/sched.S reserves `pax_futex_counts:` as FCOUNTS words
  (b) `fcount_slot` masks its mix with `FCOUNTS - 1` and with nothing else (a narrower mask makes unrelated words share)
  (c) `fcount_take` raises the slot by a sequentially consistent atomic_add: on x86-64 a locked instruction, so the count
      is visible before the caller's next load
  (d) kernel/futex's `prepare` takes the count once, before its one compare of the word, and drops it on each of the two
      returns between that compare and the park
  (e) `futex_detach`, which every way out of a futex wait goes through, drops it for a private key
  (f) `fcount_snapshot`, read under the kernel lock, walks no slot
  (g) no other kernel source names the table, take or drop
Usage: fcount-static.py ROOT | --selftest"""
import pathlib
import re
import sys

SCHED, FUTEX, ASM = 'kernel/sched/sched.lu', 'kernel/futex/futex.lu', 'boot/sched.S'
WANT = 65536
COMPARE = 'uaccess.get(pml4, uaddr, 4)'


def code(text):
    return re.sub(r'//.*', '', text)


def body(text, name):
    m = re.search(rf'^(?:pub )?fn {name}\(.*?^\}}', text, re.M | re.S)
    return m[0] if m else ''


def judge(files):
    sched, futex, asm = code(files.get(SCHED, '')), code(files.get(FUTEX, '')), files.get(ASM, '')
    why = []
    m = re.findall(r'^const FCOUNTS: u64 = (\d+)\s*$', sched, re.M)
    if m != [str(WANT)]:
        why.append(f'(a) FCOUNTS is {m or "absent"}, want {WANT}')
    r = re.findall(r'^pax_futex_counts:\n\s*\.zero (\d+) \* 8\b', asm, re.M)
    if r != [str(WANT)]:
        why.append(f'(a) {ASM} reserves {r or "no"} words at pax_futex_counts, want {WANT}')
    masks = re.findall(r'&\s*([^)\n]+?)\)', body(sched, 'fcount_slot'))
    if masks != ['FCOUNTS - 1']:
        why.append(f'(b) fcount_slot masks with {masks or "nothing"}, not FCOUNTS - 1 alone')
    if len(re.findall(r'\.atomic_add\(1, Order\.seq_cst\)', body(sched, 'fcount_take'))) != 1:
        why.append('(c) fcount_take does not raise the slot by one atomic_add(1, Order.seq_cst)')
    p = body(futex, 'prepare')
    take, look = p.find('sched.fcount_take('), p.find(COMPARE)
    if p.count('sched.fcount_take(') != 1 or p.count(COMPARE) != 1 or not 0 <= take < look:
        why.append('(d) prepare does not take the count once, before its one compare of the word')
    after = p[look:] if look >= 0 else ''
    parts = [s for s in re.split(r'(?<=, 0, 0, 0\))', after) if 'return (answer(f, ' in s]
    if len(parts) != 2 or any(s.count('sched.fcount_drop(') != 1 for s in parts) or p.count('sched.fcount_drop(') != 2:
        why.append('(d) a return between the compare and the park does not drop the count exactly once')
    if len(re.findall(r'if key & 1 == 1 \{\s*fcount_drop\(', body(sched, 'futex_detach'))) != 1:
        why.append('(e) futex_detach does not drop the count of a private key')
    snap = body(sched, 'fcount_snapshot')
    if not snap or 'FCOUNTS' in snap or 'fcount_at(' in snap or 'pax_futex_counts' in snap:
        why.append('(f) fcount_snapshot is absent or walks the table')
    for path, text in sorted(files.items()):
        t = code(text)
        if path.endswith('.lu') and path not in (SCHED, FUTEX) and re.search(r'pax_futex_counts|fcount_(?:take|drop)\(', t):
            why.append(f'(g) {path} names the count table, take or drop')
    return why


def tree(root):
    root = pathlib.Path(root)
    files = {str(p.relative_to(root)): p.read_text() for p in sorted((root / 'kernel').rglob('*.lu'))}
    files[ASM] = (root / ASM).read_text()
    return files


GOOD = {SCHED: '''const FCOUNTS: u64 = 65536
fn fcount_slot(cr3: u64, uaddr: u64) -> u64 {
    (mix & FCOUNTS - 1)
}
pub fn fcount_take(cr3: u64, uaddr: u64) {
    let _old = unsafe { fcount_at(cr3, uaddr).atomic_add(1, Order.seq_cst) }
}
pub fn fcount_snapshot() -> (u64, u64) {
    while s < top() { s += 1 }
}
fn futex_detach(s: u64) {
    let key = field(s, offset_of(Thread, fkey))
    if key & 1 == 1 {
        fcount_drop(field(s, offset_of(Thread, cr3)), key - 1)
    }
}
''', FUTEX: '''fn prepare(f: u64) -> (u64, u64, u64, u64) {
    if private {
        sched.fcount_take(pml4, uaddr)
    }
    if uaccess.get(pml4, uaddr, 4) != val & 0xffffffff {
        if private { sched.fcount_drop(pml4, uaddr) }
        return (answer(f, NEG_EAGAIN), 0, 0, 0)
    }
    if passed {
        if private { sched.fcount_drop(pml4, uaddr) }
        return (answer(f, NEG_ETIMEDOUT), 0, 0, 0)
    }
    (0, key(pml4, uaddr, private), bits, until)
}
''', ASM: 'pax_futex_counts:\n        .zero 65536 * 8 /* words */\n', 'kernel/fastcall/fastcall.lu': 'fn pick() {\n}\n'}


def selftest():
    def edit(path, old, new):
        assert old in GOOD[path], old
        return {**GOOD, path: GOOD[path].replace(old, new, 1)}
    take = '    if private {\n        sched.fcount_take(pml4, uaddr)\n    }\n'
    drop = '        if private { sched.fcount_drop(pml4, uaddr) }\n'
    late = edit(FUTEX, take, '')
    late[FUTEX] = late[FUTEX].replace('    (0, key(', take + '    (0, key(')
    cases = [('green', GOOD, ''), ('no count at all', {SCHED: '', FUTEX: 'fn prepare(f: u64) {\n    uaccess.get(pml4, uaddr, 4)\n}\n'}, 'aabcddef'),
             ('1,024 slots', edit(SCHED, '65536', '1024'), 'a'), ('the table short', edit(ASM, '65536', '1024'), 'a'),
             ('a literal mask', edit(SCHED, 'FCOUNTS - 1)', '1023)'), 'b'), ('a relaxed raise', edit(SCHED, 'seq_cst', 'relaxed'), 'c'),
             ('counted after the compare', late, 'd'), ('kept at EAGAIN', edit(FUTEX, drop, ''), 'd'),
             ('named in a comment only', edit(FUTEX, take, '    // sched.fcount_take(pml4, uaddr)\n'), 'd'),
             ('kept at the end', edit(SCHED, 'if key & 1 == 1', 'if key == 1'), 'e'),
             ('a walk', edit(SCHED, 'while s < top()', 'while s < FCOUNTS'), 'f'),
             ('dropped elsewhere', edit('kernel/fastcall/fastcall.lu', 'fn pick() {\n', 'fn pick() {\n    sched.fcount_drop(a, b)\n'), 'g')]
    bad = []
    for name, files, want in cases:
        got = ''.join(w[1] for w in judge(files))
        if got != want:
            bad.append(f'{name}: {got or "green"}, want {want or "green"}')
    print(('FAIL' if bad else 'PASS') + f' FCOUNT-STATIC-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases' +
          ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    why = judge(tree(sys.argv[1]))
    print('FAIL FUTEX-COUNT-STATIC: ' + '; '.join(why) if why else
          f'PASS FUTEX-COUNT-STATIC: {WANT} count slots; a private waiter counted before its last compare and dropped once on '
          'every way out; the snapshot walks no slot')
    sys.exit(1 if why else 0)
