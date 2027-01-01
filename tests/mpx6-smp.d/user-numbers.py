#!/usr/bin/env python3
"""tests/mpx6-smp.d/user-numbers.py — a number written to or read from a program's memory: the bytes it must touch, and how
often the page tables are asked, by the kernel's own code on two made-up pages, run by the pinned reference interpreter
(lupin), with no kernel or QEMU.

kernel/uaccess's `put_held`, `get64_held`, `get_held` and what they call are taken out of the source as they stand
(tests/mpx6-ext2-cache.d/give-back.py's way). What is made up: the two pages, neighbors to the program, their frames far
apart; the check of a page, its lookup, and each load and store. Every number of 0 to 8 bytes is put and got from 9 bytes
before the page end to 1 after it, with each of the two pages present, missing, read-only, or missing until it is asked for.
A plain model, a byte at a time, says what has to come out.

  NUM-PUT         memory is as the model's, every other byte as before; each store follows a check of its own page that
                  allowed it and that page's lookup, with no check of another between
  NUM-GET         the same of the answer and the loads, and nothing is stored; an 8-byte number by `get64_held` too
  NUM-PUT-ONCE    at most one check and one lookup for each page a number lies in
  NUM-GET-ONCE    the same
  NUM-WHOLE       a number of 2, 4 or 8 bytes at a multiple of its width is one access of that width

  python3 -I -B tests/mpx6-smp.d/user-numbers.py LUPIN [UACCESS.lu]
"""
import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location('give_back', HERE.parent / 'mpx6-ext2-cache.d/give-back.py')
give_back = importlib.util.module_from_spec(spec)
spec.loader.exec_module(give_back)

REAL = ('put_held', 'get64_held', 'get_held')
HELP = ('part', 'put_part', 'get_part', 'get_any')  # and what they call, when the source has it
FAKES = '''
const PAGE: u64 = 4096
const VA: u64 = 0x400000 // the first page; the second follows it
const FRAME0: u64 = 0x90000 // their frames
const FRAME1: u64 = 0x30000
const GOOD: u64 = 0 // what a page is
const GONE: u64 = 1
const RO: u64 = 2
const LATER: u64 = 3 // missing until asked for
const V: u64 = 0x8877665544332211
// words 0, 1: what the two pages are; 2, 3: checks of each; 4, 5: lookups of each; 6: the page last checked and allowed, + 1;
// 7: for a store; 8: the page looked up since, + 1; 9: accesses; 10: the width of the last; 11: what was wrong first;
// 12: stores; 64..: a cell a byte, 48 from the first frame's offset 4064 on, 48 from 16 before the second frame's start
const CELLS: u64 = 64
fn word(k: u64) -> u64 { m[0][k as int] }
fn store(k: u64, v: u64) { m[0][k as int] = v }
fn wrong(k: u64) { if word(11) == 0 { store(11, k) } }
fn which(va: u64) -> u64 { if va < VA + PAGE { 0 } else { 1 } }
fn allowed(pg: u64, write: bool) -> bool { word(pg) == GOOD || word(pg) == LATER || (word(pg) == RO && !write) }
fn page_ok(_pml4: u64, pg: u64, write: bool) -> bool {
    if pg % PAGE != 0 { wrong(1) }
    let w = which(pg)
    store(2 + w, word(2 + w) + 1)
    store(6, if allowed(w, write) { w + 1 } else { 0 })
    store(7, if write { 1 } else { 0 })
    store(8, 0)
    allowed(w, write)
}
fn kaddr(_pml4: u64, va: u64) -> u64 {
    let w = which(va)
    store(4 + w, word(4 + w) + 1)
    if word(6) != w + 1 { wrong(2) }
    store(8, w + 1)
    (if w == 0 { FRAME0 } else { FRAME1 }) + va % PAGE
}
/// The cell of the byte at kernel address `a`, or 0, no byte of either page or near it.
fn cell(a: u64) -> u64 {
    if a >= FRAME0 + 4064 && a < FRAME0 + 4112 { return CELLS + a - FRAME0 - 4064 }
    if a + 16 >= FRAME1 && a < FRAME1 + 32 { return CELLS + 48 + a + 16 - FRAME1 }
    0
}
fn touch(a: u64, n: u64, write: bool) {
    let w: u64 = if a >= FRAME0 && a + n <= FRAME0 + PAGE { 0 } else if a >= FRAME1 && a + n <= FRAME1 + PAGE { 1 } else { 9 }
    if w == 9 { wrong(3) }
    if word(6) != w + 1 || (write && word(7) == 0) { wrong(4) }
    if word(8) != w + 1 { wrong(5) }
    store(9, word(9) + 1)
    store(10, n)
}
fn wr_n(a: u64, v: u64, n: u64) {
    touch(a, n, true)
    store(12, word(12) + 1)
    var k: u64 = 0
    while k < n {
        let c = cell(a + k)
        if c == 0 { wrong(3) } else { store(c, (v >> (8 * k)) & 0xff) }
        k += 1
    }
}
fn rd_n(a: u64, n: u64) -> u64 {
    touch(a, n, false)
    var v: u64 = 0
    var k: u64 = 0
    while k < n {
        let c = cell(a + k)
        if c == 0 { wrong(3) } else { v = v | (word(c) << (8 * k)) }
        k += 1
    }
    v
}
/// The two pages as `s` says, all counts nothing, every cell a byte of its own.
fn anew(s: u64) {
    var k: u64 = 2
    while k < 13 { store(k, 0); k += 1 }
    store(0, s % 4)
    store(1, s / 4)
    k = 0
    while k < 96 { store(CELLS + k, 0x80 + k); k += 1 }
}
/// The cell of the program's byte `va`.
fn mine(va: u64) -> u64 { if which(va) == 0 { CELLS + va % PAGE - 4064 } else { CELLS + 64 + va % PAGE } }
/// What is wrong with memory after `put` of `n` bytes at `va`, by the model.
fn put_well(va: u64, n: u64) -> int {
    var k: u64 = 0
    while k < n {
        let c = mine(va + k)
        let want = if allowed(which(va + k), true) { (V >> (8 * k)) & 0xff } else { 0x80 + c - CELLS }
        if word(c) != want { return if want == 0x80 + c - CELLS { 12 } else { 11 } }
        store(c, 0x80 + c - CELLS)
        k += 1
    }
    k = 0
    while k < 96 {
        if word(CELLS + k) != 0x80 + k { return 13 }
        k += 1
    }
    word(11) as int
}
fn got(va: u64, n: u64) -> u64 {
    var v: u64 = 0
    var k: u64 = 0
    while k < n {
        if allowed(which(va + k), false) { v = v | (word(mine(va + k)) << (8 * k)) }
        k += 1
    }
    v
}
/// Whether each page the number lies in was asked about and looked up once at the most, and no other at all.
fn once(va: u64, n: u64) -> bool {
    var w: u64 = 0
    while w < 2 {
        let most: u64 = if n != 0 && (which(va) == w || which(va + n - 1) == w) { 1 } else { 0 }
        if word(2 + w) > most || word(4 + w) > most { return false }
        w += 1
    }
    true
}
'''
EVERY = '''    var s: u64 = 0
    while s < 16 {
        var at: u64 = VA + 4087
        while at < VA + 4098 {
            var n: u64 = 0
            while n < 9 {
                anew(s)
%s                n += 1
            }
            at += 1
        }
        s += 1
    }
    0
'''
CASES = (
    ('NUM-PUT', EVERY % '''                put_held(1, at, V, n)
                let r = put_well(at, n)
                if r != 0 { return r }
'''),
    ('NUM-GET', EVERY % '''                if get_held(1, at, n) != got(at, n) { return 14 }
                if n == 8 && get64_held(1, at) != got(at, n) { return 14 }
                if word(12) != 0 { return 15 }
                if word(11) != 0 { return word(11) as int }
'''),
    ('NUM-PUT-ONCE', EVERY % '''                put_held(1, at, V, n)
                if !once(at, n) { return 16 }
'''),
    ('NUM-GET-ONCE', EVERY % '''                let _a = get_held(1, at, n)
                if !once(at, n) { return 16 }
                anew(s)
                let _b = get64_held(1, at)
                if !once(at, 8) { return 16 }
'''),
    ('NUM-WHOLE', EVERY % '''                if (n == 2 || n == 4 || n == 8) && at % n == 0 && allowed(which(at), true) {
                    put_held(1, at, V, n)
                    if word(9) != 1 || word(10) != n { return 17 }
                    anew(s)
                    let _a = get_held(1, at, n)
                    if word(9) != 1 || word(10) != n { return 17 }
                    anew(s)
                    if n == 8 {
                        let _b = get64_held(1, at)
                        if word(9) != 1 || word(10) != n { return 17 }
                    }
                }
'''),
)
SAYS = {1: 'a check of what is no page', 2: 'a lookup of a page that was not checked, or was refused', 3: 'an access outside the two pages',
        4: 'an access to a page whose last check was not for it, or refused it', 5: 'an access through an address of another page',
        11: 'a byte that had to be written was not, or not rightly', 12: 'a byte of a page that is gone or read-only was written',
        13: 'a byte beside the number was written', 14: 'the number read is not the one there', 15: 'a read stored something',
        16: 'a page was checked or looked up more than once', 17: 'a number at a multiple of its width was not one access'}


def plain(text):
    """The source's loads and stores as calls of the made-up ones."""
    text = re.sub(r'unsafe \{ \((.+?) as \*u(8|16|32|64)\)\.write_volatile\((.+)\) \}', lambda k: f'wr_n({k[1]}, {k[3]}, {int(k[2]) // 8})', text)
    text = re.sub(r'unsafe \{ \((.+?) as \*u(8|16|32|64)\)\.read_volatile\(\)( as u64)? \}', lambda k: f'rd_n({k[1]}, {int(k[2]) // 8})', text)
    return re.sub(r' as u(8|16|32)\b', '', text).replace(': u8', ': u64')


def program(source, body):
    """(the program, None) or (None, why)."""
    real = [give_back.function(source, n) for n in REAL]
    if None in real:
        return None, f'kernel/uaccess/uaccess.lu does not define fn {REAL[real.index(None)]}'
    text = plain('\n'.join(real + [h for h in (give_back.function(source, n) for n in HELP) if h]))
    if 'volatile' in re.sub(r'//.*', '', text):
        return None, 'a load or store in a form this row does not know'
    text = f'''{FAKES}{text}
fn case() -> int {{
{body}}}
fn main() -> int {{
    var m: List[List[u64]] = []
    var part_: List[u64] = []
    while part_.len() < 160 {{ (mut part_).push(0) }}
    (mut m).push(part_)
    case()
}}
'''
    return give_back.threaded(text).replace('fn main(mut m: List[List[u64]])', 'fn main()'), None


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    source = Path(sys.argv[2] if len(sys.argv) == 3 else ROOT / 'kernel/uaccess/uaccess.lu').read_text()
    good = 0
    with tempfile.TemporaryDirectory(prefix='numbers-') as tmp:
        for name, body in CASES:
            text, why = program(source, body)
            if text:
                case = Path(tempfile.mkdtemp(dir=tmp)) / 'main.lu'  # the interpreter takes every file of a directory as one module
                case.write_text(text)
                p = subprocess.run([sys.argv[1], str(case)], capture_output=True, text=True, timeout=300)
                why = ''
                if p.returncode:
                    said = (p.stdout + p.stderr).strip().splitlines()
                    why = SAYS.get(p.returncode, f'its check {p.returncode} failed') if not said else f'exit {p.returncode}'
                    why += ''.join('\n    | ' + l[:300] for l in said[:6])
            print(f'{"FAIL" if why else "PASS"} NUMBERS {name}' + (f': {why}' if why else ''))
            good += not why
    print(f'NUMBERS cases={len(CASES)} {"ok" if good == len(CASES) else f"failed={len(CASES) - good}"}')
    return 0 if good == len(CASES) else 1


if __name__ == '__main__':
    sys.exit(main())
