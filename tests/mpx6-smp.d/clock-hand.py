#!/usr/bin/env python3
# tests/mpx6-smp.d/clock-hand.py — pax#849: the block cache's clock hand (kernel/block's S_HAND) is moved by more than
# one taker (`hand_pick`, the eviction a read or a new block waits for; `take_clean`, a prefetch's, which waits for
# nothing). A dirty buffer the hand reaches must be written (or queued) as the hand passes, or the hand left on it for
# a taker that writes: a taker that passes dirty buffers by leaves them dirty while the cache turns over around them,
# and a home write that failed is never tried again (mpx6-journal J11's JF-cache-EIO saw no retry). One row:
#   CLOCK-HAND  in kernel/block/block.lu, every function that moves the hand (`put_st(S_HAND, …)`) says what it does
#               with a dirty buffer (names B_DIRTY), writes or queues the ones it may (`write_slot(` or `enqueue(`;
#               `take_clean` stops at the others, the hand left on them for `hand_pick`), and takes no buffer by a
#               test that passes every dirty one by (`f & (… B_DIRTY …) == 0`).
#   clock-hand.py ROOT        the row for a checkout (exit 1 when red)
#   clock-hand.py --selftest  the row red and green on synthetic functions
import pathlib, re, sys

FILE = 'kernel/block/block.lu'


def functions(text):
    """(name, body) of every top-level function."""
    out, name, body = [], None, []
    for line in text.splitlines():
        m = re.match(r'(?:pub )?fn (\w+)\s*\(', line)
        if m and name is None:
            name, body = m[1], [line]
            continue
        if name is not None:
            body.append(line)
            if line == '}':
                out.append((name, '\n'.join(body)))
                name = None
    return out


def code(body):
    return '\n'.join(l.split('//')[0] for l in body.splitlines())


def check_text(text):
    why = []
    takers = [(n, code(b)) for n, b in functions(text) if 'put_st(S_HAND' in code(b)]
    if not takers:
        why.append('no function moves the clock hand (put_st(S_HAND, …))')
    for n, c in takers:
        if re.search(r'f\s*&\s*\([^)]*\bB_DIRTY\b[^)]*\)\s*==\s*0', c):
            why.append(f'{n}: takes a buffer only when it is clean (f & (… B_DIRTY …) == 0), passing every dirty one by')
            continue
        if 'B_DIRTY' not in c:
            why.append(f'{n}: moves the clock hand without saying what it does with a dirty buffer')
            continue
        if not ('write_slot(' in c or 'enqueue(' in c):
            why.append(f'{n}: neither writes (write_slot) nor queues (enqueue) the dirty buffers the hand reaches')
    return why, [n for n, _ in takers]


def rows(root):
    p = pathlib.Path(root) / FILE
    why, takers = check_text(p.read_text())
    if why:
        print('FAIL CLOCK-HAND: ' + '; '.join(why))
        return 1
    print(f'PASS CLOCK-HAND: {len(takers)} functions move the clock hand ({", ".join(takers)}); each writes, queues or '
          f'stops at a dirty buffer it reaches, none passes them by')
    return 0


HAND = ('fn hand_pick(made: u64) -> u64 {\n    let s = st(S_HAND) % made\n    put_st(S_HAND, s + 1)\n'
        '    let f = hw(s, H_FLAGS)\n    if f & B_DIRTY != 0 {\n        let w = write_slot(s)\n    }\n    s\n}\n')
CLEAN_RED = ('fn take_clean() -> u64 {\n    let s = st(S_HAND) % made\n    put_st(S_HAND, s + 1)\n'
             '    let f = hw(s, H_FLAGS)\n    if f & (B_JRUN | B_RESV | BUSY | B_DIRTY) == 0 {\n        return s\n    }\n    NB\n}\n')
CLEAN_GREEN = ('fn take_clean() -> u64 {\n    let s = st(S_HAND) % made\n    let f = hw(s, H_FLAGS)\n'
               '    if f & B_DIRTY != 0 {\n        if queued {\n            put_st(S_HAND, s + 1)\n            enqueue(s, B_WQ)\n'
               '        } else {\n            return NB // the hand left on it\n        }\n    }\n    s\n}\n')
CLEAN_SILENT = ('fn take_clean() -> u64 {\n    let s = st(S_HAND) % made\n    put_st(S_HAND, s + 1)\n    s\n}\n')
CLEAN_NOWRITE = ('fn take_clean() -> u64 {\n    let s = st(S_HAND) % made\n    put_st(S_HAND, s + 1)\n'
                 '    if hw(s, H_FLAGS) & B_DIRTY != 0 {\n        return NB\n    }\n    s\n}\n')
COMMENTED = ('fn take_clean() -> u64 {\n    let s = st(S_HAND) % made\n    put_st(S_HAND, s + 1) // B_DIRTY enqueue(\n'
             '    s\n}\n')


def selftest():
    cases = [
        ('trunk\'s hand alone: green', HAND, True, None),
        ('a prefetch take that passes dirty buffers by (pax#849 at e6015abb): red', HAND + '\n' + CLEAN_RED, False,
         r'take_clean: takes a buffer only when it is clean'),
        ('a take that queues or stops at a dirty buffer: green', HAND + '\n' + CLEAN_GREEN, True, None),
        ('a take that never names a dirty buffer: red', HAND + '\n' + CLEAN_SILENT, False, r'without saying what it does'),
        ('a take that neither writes nor queues: red', HAND + '\n' + CLEAN_NOWRITE, False, r'neither writes'),
        ('a dirty buffer named in a comment only: red', HAND + '\n' + COMMENTED, False, r'without saying what it does'),
        ('nothing moves the hand: red', 'fn other() {\n    x\n}\n', False, r'no function moves'),
    ]
    good = 0
    for name, text, want, says in cases:
        why, _ = check_text(text)
        ok = (not why) == want and (says is None or any(re.search(says, w) for w in why))
        good += ok
        print(f'{"PASS" if ok else "FAIL"} CLOCK-HAND-SELFTEST {name}' + ('' if ok else f': {why}'))
    print(f'clock-hand-selftest: {good} of {len(cases)} as wanted')
    return 0 if good == len(cases) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: clock-hand.py ROOT | --selftest')
    sys.exit(rows(sys.argv[1]))
