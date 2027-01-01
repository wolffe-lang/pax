#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/table.py — the table of files in memory grows with memory and gives it back, by the kernel's own code
on made-up memory, run by the pinned reference interpreter (lupin), with no kernel or QEMU.

kernel/tree's `inode_new` and `inode_free`, and what they call to find a record's address and a place for a new one, are
taken out of the source as they stand (tests/mpx6-ext2-cache.d/give-back.py's way). Under them are frames of made-up
memory, one address space, and a count of every frame taken and given.

  TABLE-MANY      700 files at once: each gets a number of its own, and its record holds what was put in it. The interpreter
                  stops a program long before 16,384 files, so a source that bounds their number by MAX_INODES is run with
                  that constant at 512; the true numbers are for a guest
  TABLE-COUNT     6,000 files cost at most 165 bytes each, all of it counted in what the tree holds
  TABLE-BACK      1,000 files made and removed: at most one page of records is still held, and after a second round no more; the
                  second round's numbers go no higher than the first's
  TABLE-READERS   a page goes back only after the readers without the kernel lock are gone
  TABLE-EDGE      a file made and removed 100 times where a page is just full: at most one page is taken for it
  TABLE-HOLE      40 files in the middle removed and 40 made: the numbers go no higher, and no other record changes
  TABLE-LIVES     whether a number has a file can be asked when the file is gone, and when its page is gone too
  TABLE-REFUSED   no frame to be had: no file, nothing counted; with a frame again, the file is made

  python3 -I -B tests/mpx6-ext2-cache.d/table.py LUPIN [TREE.lu]
"""
import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location('give_back', HERE / 'give-back.py')
give_back = importlib.util.module_from_spec(spec)
spec.loader.exec_module(give_back)

REAL = ('known', 'iaddr', 'ig', 'ip', 'ip_now', 'inode_new', 'pack', 'inode_free', 'put_side', 'side')
# what they call in a tree whose table grows, when the source has it: a page of records taken and given back, and the sets
HELP = ('side_addr', 'vmark', 'low_bit', 'set_word', 'set_add', 'set_del', 'set_next', 'page_va', 'table_page', 'sets_reach', 'page_take',
        'page_give', 'place_take', 'place_free', 'inode_for')
FAKES = '''
// words 0..: the state's; 64..: this program's own; MAP..: the frame + 1 under each page of the table's addresses; then the
// frames
const TAKEN: u64 = 64 // frames taken
const HELD_NOW: u64 = 65 // and not given back
const EMPTY: u64 = 66 // no frame is to be had
const FREED: u64 = 67 // a file went since the readers were last waited for
const WRONG: u64 = 68
const TOP: u64 = 69 // frames ever used
const FREE: u64 = 70 // a frame given back + 1, its first word the next
const MAP: u64 = 256
const PAGES: u64 = 1024 // of the table; those of its sets follow, 512
const FRAMES: u64 = 2048
const hh_: u64 = 0
fn word(k: u64) -> u64 { m[(k / 256) as int][(k % 256) as int] }
fn store(k: u64, v: u64) { m[(k / 256) as int][(k % 256) as int] = v }
fn st(w: u64) -> u64 { word(w) }
fn st_now(w: u64) -> u64 { word(w) }
fn put_st(w: u64, v: u64) { store(w, v) }
fn put_st_now(w: u64, v: u64) { store(w, v) }
fn hh() -> u64 { 0 }
fn now() -> u64 { 7 }
fn wrong(k: u64) { if word(WRONG) == 0 { store(WRONG, k) } }
/// Which word of MAP an address of the table or of its sets goes by.
fn slot(a: u64) -> u64 {
    let p = if a >= SETS_TOP { PAGES + (a - SETS_TOP) / PAGE } else { (a - TABLE_VA) / PAGE }
    if p >= PAGES + 512 || (a < SETS_TOP && p >= PAGES) {
        wrong(20)
        return PAGES + 511
    }
    p
}
/// The word at address `a`: of a frame, or through the table's own addresses.
fn at(a: u64) -> u64 {
    if a >= TABLE_VA {
        let p = slot(a)
        if word(MAP + p) == 0 {
            wrong(20)
            return 63
        }
        return FRAMES + (word(MAP + p) - 1) * 512 + a % PAGE / 8
    }
    if a < PAGE { wrong(21) }
    FRAMES + (a / PAGE - 1) * 512 + a % PAGE / 8
}
fn rd(a: u64) -> u64 { word(at(a)) }
fn wr(a: u64, v: u64) { store(at(a), v) }
fn rd_now(a: u64) -> u64 { rd(a) }
fn wr_now(a: u64, v: u64) { wr(a, v) }
/// A zeroed frame, its address, or 0.
fn grab() -> u64 {
    if word(EMPTY) != 0 { return 0 }
    var f = word(FREE)
    if f != 0 {
        store(FREE, word(FRAMES + (f - 1) * 512))
    } else {
        f = word(TOP) + 1
        store(TOP, f)
    }
    var k: u64 = 0
    while k < 512 {
        store(FRAMES + (f - 1) * 512 + k, 0)
        k += 1
    }
    store(TAKEN, word(TAKEN) + 1)
    store(HELD_NOW, word(HELD_NOW) + 1)
    store(S_HELD, word(S_HELD) + 1)
    f * PAGE
}
fn give(pa: u64) {
    let f = pa / PAGE
    store(FRAMES + (f - 1) * 512, word(FREE))
    store(FREE, f)
    store(HELD_NOW, word(HELD_NOW) - 1)
    store(S_HELD, word(S_HELD) - 1)
}
/// The table's address `va` leads to the frame at `pa`; and no more, answering the frame.
fn table_map(va: u64, pa: u64) -> bool {
    let p = slot(va)
    if word(MAP + p) != 0 { wrong(22) }
    store(MAP + p, pa / PAGE)
    true
}
fn table_unmap(va: u64) -> u64 {
    let p = slot(va)
    if word(FREED) != 0 { wrong(23) }
    let f = word(MAP + p)
    if f == 0 { wrong(24) }
    store(MAP + p, 0)
    f * PAGE
}
fn table_there(va: u64) -> bool { word(MAP + slot(va)) != 0 }
fn zero(_a: u64, _n: u64) { wrong(29) }
fn sched_readers_gone() { store(FREED, 0) }
fn vf(w: u64) -> u64 { if st(S_VOLF) == 0 { 0 } else { wrong(25); 0 } }
fn put_vf(_w: u64, _v: u64) { wrong(26) }
fn panic_fail(_s: str, _v: u64) { wrong(27) }
fn bar_readers(_i: u64) { }
fn unbar_readers(_i: u64) { store(FREED, 1) }
fn cut(_i: u64, _size: u64) { }
fn release(_i: u64) { }
fn known_number(i: u64) -> bool { i < st(S_NEXT) }
/// A file that is `who`'s, or NONE.
fn file(who: u64) -> u64 { inode_new(S_IFREG, who, who + 1) }
fn whose(i: u64) -> u64 {
    if ig(i, I_OWNER) >> 32 != (ig(i, I_OWNER) & 0xffffffff) + 1 || ig(i, I_MODE) != S_IFREG { wrong(28) }
    ig(i, I_OWNER) & 0xffffffff
}
fn well(r: int) -> int { if r != 0 { r } else { word(WRONG) as int } }
'''
SETUP = '''    store(S_CAP, 1000000)
    store(FIRST, grab()) // the word today's table has its root frame in; page 0 is no frame
    let root = file(1)
    if root != 0 { return 99 }
'''
CASES = (
    ('TABLE-MANY', 200, '''    var made: List[u64] = []
    var k: u64 = 0
    while k < 700 {
        let i = file(k + 100)
        if i == NONE { return 1 }
        (mut made).push(i)
        k += 1
    }
    k = 0
    while k < 700 {
        if whose(made[k as int]) != k + 100 { return 2 }
        k += 1
    }
    if word(S_LIVE) != 701 { return 3 }
    well(0)
'''),
    ('TABLE-COUNT', 400, '''    let before = word(S_HELD)
    var k: u64 = 0
    while k < 6000 {
        if file(5) == NONE { return 1 }
        k += 1
    }
    if (word(S_HELD) - before) * PAGE > 6000 * 165 { return 2 }
    if word(S_HELD) != word(HELD_NOW) { return 3 }
    well(0)
'''),
    ('TABLE-BACK', 200, '''    let one = file(9)
    inode_free(one)
    let before = word(HELD_NOW)
    var after: u64 = 0
    var top: u64 = 0
    var turn: u64 = 0
    while turn < 2 {
        var made: List[u64] = []
        var k: u64 = 0
        while k < 1000 {
            (mut made).push(file(k + 100))
            k += 1
        }
        // not in the order they were made: every third, then the others
        var from: u64 = 0
        while from < 3 {
            k = from
            while k < 1000 {
                inode_free(made[k as int])
                k += 3
            }
            from += 1
        }
        if word(HELD_NOW) > before + 1 { return 1 }
        if turn == 1 && word(HELD_NOW) != after { return 2 }
        if turn == 1 && word(S_NEXT) != top { return 4 }
        top = word(S_NEXT)
        after = word(HELD_NOW)
        turn += 1
    }
    if word(S_LIVE) != 1 || whose(0) != 1 { return 3 }
    well(0)
'''),
    ('TABLE-READERS', 200, '''    var made: List[u64] = []
    var k: u64 = 0
    while k < 200 {
        (mut made).push(file(k + 100))
        k += 1
    }
    let had = word(HELD_NOW)
    k = 0
    while k < 200 {
        inode_free(made[k as int])
        k += 1
    }
    if word(HELD_NOW) >= had { return 1 }
    well(0)
'''),
    ('TABLE-EDGE', 200, '''    // until the next file takes a page
    var had = word(TAKEN)
    var last: u64 = 0
    while word(TAKEN) == had || word(S_LIVE) < 60 {
        had = word(TAKEN)
        last = file(3)
    }
    inode_free(last)
    let taken = word(TAKEN)
    var k: u64 = 0
    while k < 100 {
        let i = file(4)
        if i == NONE { return 1 }
        inode_free(i)
        k += 1
    }
    if word(TAKEN) > taken + 1 { return 2 }
    well(0)
'''),
    ('TABLE-HOLE', 200, '''    var made: List[u64] = []
    var k: u64 = 0
    while k < 300 {
        (mut made).push(file(k + 100))
        k += 1
    }
    let top = word(S_NEXT)
    k = 100
    while k < 140 {
        inode_free(made[k as int])
        k += 1
    }
    k = 100
    while k < 140 {
        made[k as int] = file(k + 100)
        k += 1
    }
    if word(S_NEXT) != top { return 1 }
    k = 0
    while k < 300 {
        if whose(made[k as int]) != k + 100 { return 2 }
        k += 1
    }
    well(0)
'''),
    ('TABLE-LIVES', 200, '''    var made: List[u64] = []
    var k: u64 = 0
    while k < 200 {
        (mut made).push(file(k + 100))
        k += 1
    }
    let last = made[199]
    inode_free(made[10])
    if lives(made[10]) || !lives(made[9]) || !lives(made[11]) || !lives(0) { return 1 }
    k = 20
    while k < 200 {
        inode_free(made[k as int])
        if lives(made[k as int]) { return 2 }
        k += 1
    }
    if lives(last) || lives(word(S_NEXT)) || lives(NONE) || !lives(made[19]) { return 3 }
    let i = file(5)
    if i != made[10] || !lives(i) { return 4 }
    well(0)
'''),
    ('TABLE-REFUSED', 200, '''    store(EMPTY, 1)
    var k: u64 = 0
    var last: u64 = 0
    while k < 40 && last != NONE {
        last = file(3)
        k += 1
    }
    if last != NONE { return 1 }
    if word(S_LIVE) != k { return 2 }
    let next = word(S_NEXT)
    if file(3) != NONE || word(S_NEXT) != next { return 3 }
    store(EMPTY, 0)
    let i = file(77)
    if i == NONE || whose(i) != 77 { return 4 }
    well(0)
'''),
)
SAYS = {20: 'an address of the table with no page under it', 21: 'an address below the first frame', 22: 'a page of the table mapped twice',
        23: 'a page given back before the readers were gone', 24: 'a page given back twice', 27: 'the kernel would have stopped',
        28: 'a record holds what was not put in it', 99: 'the root is not number 0'}


def program(source, frames, body, lowered=False, more=()):
    """(the program, None) or (None, why). `lowered`: MAX_INODES, if the source has it, at 512."""
    names = REAL + more
    real = [give_back.function(source, n) for n in names]
    if None in real:
        return None, f'kernel/tree/tree.lu does not define fn {names[real.index(None)]}'
    real += [h for h in (give_back.function(source, n) for n in HELP) if h]
    text = FAKES + '\n'.join(real).replace('panic.fail(', 'panic_fail(').replace('sched.readers_gone(', 'sched_readers_gone(')
    text = text.replace('frames.alloc_for(sched.self_root()) else 0', '0')  # only for a volume's record past the tree's share: not asked here
    code = text + SETUP + body
    if 'const TABLE_VA:' not in source:
        text = 'const TABLE_VA: u64 = 0xffffc80000000000\nconst SETS_TOP: u64 = 0xffffc88000000000\n' + text  # today's table has no addresses of its own
    first = re.search(r'^const S_TABLE: u64 = (\d+)', source, re.M)
    text = f'const FIRST: u64 = {first[1] if first else 71}\n' + text
    consts = ''
    for n in sorted(set(re.findall(r'(?<!\w)[A-Z][A-Z0-9_]+\b', re.sub(r'//.*|"[^"]*"', '', code)))):
        if n == 'WORDS' or re.search(rf'^const {n}: ', text, re.M):
            continue
        m = re.search(rf'^(?:pub )?const {n}: u64 = ((?:0x)?[0-9a-f_]+)\b', source, re.M)
        if not m:
            return None, f'kernel/tree/tree.lu has no literal const {n}'
        consts += f'const {n}: u64 = {512 if lowered and n == "MAX_INODES" else m[1]}\n'
    new = f'''
    var m: List[List[u64]] = []
    while m.len() < {8 + frames * 2} {{
        var part: List[u64] = []
        while part.len() < 256 {{ (mut part).push(0) }}
        (mut m).push(part)
    }}
'''
    text = f'{consts}{text}\nfn case() -> int {{\n{SETUP}{body}}}\nfn main() -> int {{{new}    case()\n}}\n'
    return give_back.threaded(text).replace('fn main(mut m: List[List[u64]])', 'fn main()'), None


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    source = Path(sys.argv[2] if len(sys.argv) == 3 else ROOT / 'kernel/tree/tree.lu').read_text()
    good = 0
    with tempfile.TemporaryDirectory(prefix='table-') as tmp:
        for name, frames, body in CASES:
            text, why = program(source, frames, body, name == 'TABLE-MANY', ('lives',) if name == 'TABLE-LIVES' else ())
            if text:
                case = Path(tempfile.mkdtemp(dir=tmp)) / 'main.lu'  # the interpreter takes every file of a directory as one module
                case.write_text(text)
                p = subprocess.run([sys.argv[1], str(case)], capture_output=True, text=True, timeout=300)
                why = ''
                if p.returncode:
                    said = (p.stdout + p.stderr).strip().splitlines()
                    why = f'its check {p.returncode} failed' + (f', {SAYS[p.returncode]}' if p.returncode in SAYS and not said else '')
                    why += ''.join('\n    | ' + l[:300] for l in said[:6])
            print(f'{"FAIL" if why else "PASS"} TABLE {name}' + (f': {why}' if why else ''))
            good += not why
    print(f'TABLE cases={len(CASES)} {"ok" if good == len(CASES) else f"failed={len(CASES) - good}"}')
    return 0 if good == len(CASES) else 1


if __name__ == '__main__':
    sys.exit(main())
