#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/walks.py — the walks over the files of mounted disks look at those files alone, by the
kernel's own code on made-up tables, run by the pinned reference interpreter (lupin), with no kernel, disk or QEMU.

kernel/tree keeps one table of records: files in memory and the disks' files that are at hand. The walks below are asked
for the disks' files only, each while the kernel lock is held, some at every turn of the flusher. Their text is taken
out of the source as it stands (give-back.py's way); what they call is made up here.

  WALK-SYNC          writeback_vol: 3,000 files in memory, five of two disks: the marked ones of the one disk are
                     written, the first error is the answer, and no more than 60 records are looked at
  WALK-PENDING       shared_pending, the same table, the one marked file last: found, with as few looks
  WALK-CLEAN         writeback_vol and lost_vol with no record marked: none is looked at
  WALK-LOST          lost_vol, the same
  WALK-FORGET        vforget, the same: the read words of the one disk's regular files go
  WALK-EVICT         evict, the same: the records nobody holds go, a root, a held one and one of this call stay
  WALK-SHED          shed, the same, a folder numbered below its file: both go in two rounds; a held file is told
  WALK-ROUND         evict asked for one at a time goes round the table by number, from where it stopped
  WALK-NEXT          vrec_from against a count of the table itself, after 400 made-up changes, at 300 numbers and at the
                     edges of its words
  WALK-FREED         a walk that keeps a number and nothing else: the record there is freed while the walk rests. The
                     others come, in order, once each
  WALK-MOVED         the same, the record freed and made another disk's: this disk's walk passes it, that disk's finds it
  WALK-CHANGED       the same, the next record freed and one made between: the walk finds what is there when it comes

  python3 -I -B tests/mpx6-ext2-cache.d/walks.py LUPIN [TREE.lu]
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

REAL = ('put_side', 'side')
HELP = ('vrec_from', 'vmark', 'lowest', 'low_bit', 'set_add', 'set_del', 'set_next')  # and what the walks call, when the source has it
FAKES = '''
// words 0..: the state's; 512..: the volumes' frame; 1024..: this program's own; SIDES..: a side word a record;
// PAGES..: the two words at the head of a page of 32 records; SETS..: the sets of pages; INODES..: 8 words a record
const LOOKED: u64 = 1024 // side words read
const WRITTEN: u64 = 1025 // files written back, their numbers + 1 added up
const LOST: u64 = 1026 // files counted as lost, the same
const DROPS: u64 = 1027 // records dropped, the same
const LAST: u64 = 1028 // the last record dropped, plus 1
const FAILS: u64 = 1029 // the record whose write fails, plus 1
const INODES: u64 = 20480
const SIDES: u64 = 2048
const PAGES: u64 = 18432
const SETS: u64 = 19456
const volume_ROOT_INO: u64 = 2
fn word(k: u64) -> u64 { m[(k / 256) as int][(k % 256) as int] }
fn store(k: u64, v: u64) { m[(k / 256) as int][(k % 256) as int] = v }
fn st(w: u64) -> u64 { word(w) }
fn st_now(w: u64) -> u64 { word(w) }
fn put_st(w: u64, v: u64) { store(w, v) }
fn vf(w: u64) -> u64 { word(512 + w) }
fn put_vf(w: u64, v: u64) { store(512 + w, v) }
fn ig(i: u64, w: u64) -> u64 { if INODES + i * 8 + w < WORDS { word(INODES + i * 8 + w) } else { 1 } }
fn ip(i: u64, w: u64, v: u64) { if INODES + i * 8 + w < WORDS { store(INODES + i * 8 + w, v) } } // as `ig`: a small case has no inodes
fn ip_now(i: u64, w: u64, v: u64) { ip(i, w, v) }
fn rd(a: u64) -> u64 { word(a / 8) }
fn rd_now(a: u64) -> u64 { word(a / 8) }
fn wr_now(a: u64, v: u64) { store(a / 8, v) }
fn wr(a: u64, v: u64) { store(a / 8, v) }
fn iaddr(i: u64) -> u64 { // where its side word is, less where that is in a record
    store(LOOKED, word(LOOKED) + 1)
    (SIDES + i - I_SIDE) * 8
}
fn page_va(p: u64) -> u64 {
    store(LOOKED, word(LOOKED) + 1)
    (PAGES + p * 2) * 8
}
fn set_word(s: u64, l: u64, k: u64) -> u64 { (SETS + (l * 16 + k) * 4 + s) * 8 }
/// The table reaches record `i`, its whole page with it.
fn reach(i: u64) { if word(S_NEXT) <= i { store(S_NEXT, (i / 32 + 1) * 32) } }
fn is_regular(i: u64) -> bool { ig(i, I_MODE) == 1 }
fn volume_read_only(_v: u64) -> u64 { 0 }
fn volume_refusing(_v: u64) -> bool { false }
fn sum(w: u64, i: u64) { store(w, word(w) + i + 1) }
fn writeback(i: u64) -> u64 {
    sum(WRITTEN, i)
    if word(FAILS) == i + 1 { 5 } else { 0 }
}
fn shared_lost(i: u64, _left: bool) { sum(LOST, i) }
fn vdrop(i: u64) {
    sum(DROPS, i)
    store(LAST, i + 1)
    put_side(i, 0)
    ip(i, I_MODE, 0)
    // a file's folder is held by it: word 7, the folder + 1
    let p = ig(i, 7)
    if p != 0 { ip(p - 1, I_REFS, ig(p - 1, I_REFS) - 1) }
}
/// Record `i` made volume `v`'s file `ino`, last looked up in call `g`.
fn disk(i: u64, v: u64, ino: u64, g: u64) {
    put_side(i, ino | ((v + 1) << SD_VOL_SHIFT) | (g << SD_GEN_SHIFT))
    ip(i, I_MODE, 1)
    reach(i)
}
fn marked(i: u64) { put_side(i, side(i) | SD_SHARED) }
/// `n` files in memory, and in their midst records 3, 1500 and 2998 of volume 0, 64 and 2047 of volume 1.
fn table(n: u64) {
    var i: u64 = 0
    while i < n {
        store(INODES + i * 8 + I_MODE, 1)
        i += 1
    }
    reach(n - 1)
    disk(3, 0, 11, 0)
    disk(1500, 0, 12, 0)
    disk(2998, 0, 13, 0)
    disk(64, 1, 11, 0)
    disk(2047, 1, 12, 0)
    store(S_GEN, 5)
    store(LOOKED, 0)
}
/// 7 when more records were looked at than a walk of the disks' files needs.
fn few(r: int) -> int { if r != 0 { r } else if word(LOOKED) > 60 { 7 } else { 0 } }
'''
NEXT = '''
/// Volume `v`'s next record at or after number `i`, as a walk that keeps nothing but a number finds it.
fn at_or_after(v: u64, i: u64) -> u64 {
    var r = vrec_from(i)
    while r != NONE && (side(r) >> SD_VOL_SHIFT) & 0xf != v + 1 { r = vrec_from(r + 1) }
    r
}
/// Records 5, 63, 64, 4096 and 16383 of volume 0.
fn five() {
    disk(5, 0, 21, 0)
    disk(63, 0, 22, 0)
    disk(64, 0, 23, 0)
    disk(4096, 0, 24, 0)
    disk(16383, 0, 25, 0)
}
fn free(i: u64) { put_side(i, 0) }
'''
FEW = '    table(3000)\n'
# (name, the walks it needs, words of memory, what its main does; 0 is well)
CASES = (
    ('WALK-SYNC', ('writeback_vol',), 45000, FEW + '''    marked(3)
    marked(2998)
    marked(64)
    store(FAILS, 4)
    store(LOOKED, 0)
    if writeback_vol(0) != 5 { return 1 }
    if word(WRITTEN) != 4 + 2999 { return 2 }
    few(0)
'''),
    ('WALK-PENDING', ('shared_pending',), 45000, FEW + '''    if shared_pending() { return 1 }
    marked(2998)
    store(LOOKED, 0)
    if !shared_pending() { return 2 }
    few(0)
'''),
    ('WALK-CLEAN', ('writeback_vol', 'lost_vol'), 45000, FEW + '''    if writeback_vol(0) != 0 { return 1 }
    lost_vol(1)
    if word(WRITTEN) != 0 || word(LOST) != 0 { return 2 }
    if word(LOOKED) != 0 { return 3 }
    0
'''),
    ('WALK-LOST', ('lost_vol',), 45000, FEW + '''    marked(64)
    marked(2047)
    store(LOOKED, 0)
    lost_vol(1)
    if word(LOST) != 65 + 2048 { return 2 }
    few(0)
'''),
    ('WALK-FORGET', ('vforget',), 45000, FEW + '''    ip(3, I_VW, 9)
    ip(1500, I_VW, 9)
    ip(1500, I_MODE, 2)
    ip(64, I_VW, 9)
    ip(8, I_VW, 9)
    vforget(0)
    if ig(3, I_VW) != 0 { return 1 }
    if ig(1500, I_VW) != 9 || ig(64, I_VW) != 9 || ig(8, I_VW) != 9 { return 2 }
    few(0)
'''),
    ('WALK-EVICT', ('evict',), 45000, FEW + '''    ip(3, I_REFS, 1)
    disk(1500, 0, volume_ROOT_INO, 0)
    disk(2047, 1, 12, 5)
    store(LOOKED, 0)
    evict(100)
    if word(DROPS) != 65 + 2999 { return 2 }
    if word(S_VEVICT) != 2 { return 1 }
    few(0)
'''),
    ('WALK-SHED', ('shed',), 45000, FEW + '''    ip(3, I_REFS, 1)
    ip(2998, 7, 4)
    if shed(0, 1500) { return 1 }
    if word(DROPS) != 4 + 2999 { return 2 }
    let r = few(0)
    if r != 0 { return r }
    ip(64, I_REFS, 1)
    if !shed(1, 1500) { return 3 }
    if word(DROPS) != 4 + 2999 + 2048 { return 4 }
    0
'''),
    ('WALK-ROUND', ('evict',), 45000, FEW + '''    let order: List[u64] = [4, 65, 1501, 2048, 2999]
    var k: int = 0
    while k < 5 {
        evict(1)
        if word(LAST) != order[k] { return 1 }
        if k == 1 { disk(10, 0, 14, 0) }
        k += 1
    }
    evict(1)
    if word(LAST) != 11 { return 2 }
    evict(1)
    if word(S_VEVICT) != 6 { return 3 }
    0
'''),
    ('WALK-NEXT', (), 20480, '''    var x: u64 = 20261231
    var k: u64 = 0
    while k < 400 {
        x = (x * 1103515245 + 12345) % 2147483648
        let near = (x / 65536) % 3
        let i = if near == 0 { (x / 1024) % 16384 } else if near == 1 { (x / 1024) % 200 } else { 4000 + (x / 1024) % 200 }
        if (x / 262144) % 3 == 0 { free(i) } else { put_side(i, 30 | (((x / 4096) % 4 + 1) << SD_VOL_SHIFT)) }
        k += 1
    }
    let edges: List[u64] = [0, 1, 62, 63, 64, 65, 4031, 4032, 4095, 4096, 4097, 8191, 8192, 12288, 16319, 16320, 16382, 16383, 16384]
    k = 0
    while k < 319 {
        x = (x * 1103515245 + 12345) % 2147483648
        let i = if k < 19 { edges[k as int] } else { (x / 1024) % 16384 }
        var want = i
        while want < 16384 && (word(SIDES + want) >> SD_VOL_SHIFT) & 0xf == 0 { want += 1 }
        if vrec_from(i) != (if want < 16384 { want } else { NONE }) { return 1 }
        k += 1
    }
    k = 0
    while k < 16384 {
        if word(SIDES + k) != 0 { free(k) }
        k += 1
    }
    if vrec_from(0) != NONE { return 2 }
    put_side(16383, 30 | (1 << SD_VOL_SHIFT))
    if vrec_from(0) != 16383 { return 3 }
    0
'''),
    ('WALK-FREED', (), 20480, '''    five()
    let i = at_or_after(0, 6)
    if i != 63 { return 1 }
    free(63)
    if at_or_after(0, i) != 64 || at_or_after(0, i + 1) != 64 { return 2 }
    if at_or_after(0, 65) != 4096 { return 3 }
    free(4096)
    if at_or_after(0, 4096) != 16383 { return 4 }
    free(16383)
    if at_or_after(0, 16383) != NONE { return 5 }
    0
'''),
    ('WALK-MOVED', (), 20480, '''    five()
    let i = at_or_after(0, 64)
    if i != 64 { return 1 }
    free(64)
    disk(64, 1, 23, 0)
    if at_or_after(0, i) != 4096 || at_or_after(0, i + 1) != 4096 { return 2 }
    if at_or_after(1, 0) != 64 || at_or_after(1, 65) != NONE { return 3 }
    0
'''),
    ('WALK-CHANGED', (), 20480, '''    five()
    let i = at_or_after(0, 64)
    free(4096)
    disk(300, 0, 26, 0)
    if at_or_after(0, i + 1) != 300 { return 1 }
    if at_or_after(0, 301) != 16383 { return 2 }
    0
'''),
)


def program(source, walks, words, body):
    """(the program, None) or (None, why)."""
    names = REAL + walks + (() if walks else HELP[:1])
    real = [give_back.function(source, n) for n in names]
    if None in real:
        return None, f'kernel/tree/tree.lu does not define fn {names[real.index(None)]}'
    real += [h for h in (give_back.function(source, n) for n in HELP[not walks:]) if h]
    text = FAKES + ('' if walks else NEXT) + '\n'.join(real).replace('volume.', 'volume_')
    consts = ''
    for n in sorted(set(re.findall(r'\b[A-Z][A-Z0-9_]+\b', re.sub(r'//.*', '', text + body + ' S_VOLF')))):
        if n in ('WORDS', 'ROOT_INO') or re.search(rf'^const {n}: ', text, re.M):
            continue
        m = re.search(rf'^(?:pub )?const {n}: u64 = ((?:0x)?[0-9a-f_]+)\b', source, re.M)
        if not m:
            return None, f'kernel/tree/tree.lu has no literal const {n}'
        consts += f'const {n}: u64 = {m[1]}\n'
    new = '''
    var m: List[List[u64]] = []
    while (m.len() as u64) * 256 < WORDS {
        var part: List[u64] = []
        while part.len() < 256 { (mut part).push(0) }
        (mut m).push(part)
    }
    store(S_VOLF, 1)
''' + ('' if walks else '    reach(16383)\n')
    text = f'{consts}const WORDS: u64 = {words}\n{text}\nfn case() -> int {{\n{body}}}\nfn main() -> int {{{new}    case()\n}}\n'
    return give_back.threaded(text).replace('fn main(mut m: List[List[u64]])', 'fn main()'), None


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    source = Path(sys.argv[2] if len(sys.argv) == 3 else ROOT / 'kernel/tree/tree.lu').read_text()
    good = 0
    with tempfile.TemporaryDirectory(prefix='walks-') as tmp:
        for name, walks, words, body in CASES:
            text, why = program(source, walks, words, body)
            if text:
                case = Path(tempfile.mkdtemp(dir=tmp)) / 'main.lu'  # the interpreter takes every file of a directory as one module
                case.write_text(text)
                p = subprocess.run([sys.argv[1], str(case)], capture_output=True, text=True, timeout=300)
                why = ''
                if p.returncode:
                    said = (p.stdout + p.stderr).strip().splitlines()
                    why = 'files in memory were looked at' if p.returncode == 7 and not said else f'its check {p.returncode} failed'
                    why += ''.join('\n    | ' + l[:300] for l in said[:6])
            print(f'{"FAIL" if why else "PASS"} WALKS {name}' + (f': {why}' if why else ''))
            good += not why
    print(f'WALKS cases={len(CASES)} {"ok" if good == len(CASES) else f"failed={len(CASES) - good}"}')
    return 0 if good == len(CASES) else 1


if __name__ == '__main__':
    sys.exit(main())
