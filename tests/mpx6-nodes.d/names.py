#!/usr/bin/env python3
"""tests/mpx6-nodes.d/names.py — the names and numbers of disks past the 26th letter and past the 16th `sd` disk, by the
kernel's own code on made-up records, run by the pinned reference interpreter (lupin), with no kernel, disk or QEMU.

kernel/block's naming functions, kernel/fstab's match of the install list and user/mount's check of a name are taken out
of the sources as they stand (tests/mpx6-ext2-cache.d/give-back.py's way). The values wanted are those Linux 6.8.0-31 gave
its disks in a guest with 33 virtio disks, 300 SCSI disks and 256 namespaces (black-box: /sys, /proc/partitions, /dev);
`zz`, `aaa` and what follows are the same rule carried on.

  NAME-LETTERS    vda, vdz, vdaa, vdaz, vdba, vdkn, vdzz, vdaaa; sd the same; with a partition too
  NAME-FOUND      each of those names, and /dev/ before it, leads back to its disk and its partition
  NAME-NVME       nvme0n256, nvme10n1 and their partitions, there and back
  NAME-REFUSED    what is no disk's name leads to none: a digit first, a leading zero, a capital, a name too long to count
  NUMBER-SD       16 disks a major, 8, 65 to 71, 128 to 135, then 8 again from minor 256: the 257th is 8:256
  NUMBER-VD       254, 16 minors a disk, on past 255: the 33rd is 254:512
  NUMBER-PART     a partition's number follows its disk's: 8:257, 254:513; past the 15th it is on 259
  NUMBER-LINES    /proc/partitions' lines for vdaa, vdag, sdiw and a partition of each: the major and the minor are whole, and
                  they are what a program takes out of st_rdev of the node with that name (the guest that shows it with
                  real nodes needs more than 26 disks, which PAX does not take yet)
  TARGETS         the install list names disk 70 of 80, and disks 3 and 70, one of them on two lines
  MOUNT-NAMES     mount takes vdaa1, sdkn and nvme0n256p1 for disks, and not vd1, vdaa0, sdA or vda1b

  python3 -I -B tests/mpx6-nodes.d/names.py LUPIN [ROOT]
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

BLOCK, FSTAB, MOUNT, FILES = 'kernel/block/block.lu', 'kernel/fstab/fstab.lu', 'user/mount/common.lu', 'kernel/files/files.lu'
NAMING = ('digits', 'stem_set', 'stem_dec', 'make_stem', 'stem_len', 'stem_byte', 'psep', 'pdigits', 'name_len', 'name_byte',
          'dec_at', 'part_of', 'by_name', 'by_nvme_name', 'add_part_on')
HELP = ('letters',)
FAKES = '''
// words 0..: this program's own; BYTES..: the name asked for, a byte a word; RECS..: two records a disk, the disk's and
// its partition's
const DISKS_UP: u64 = 0
const GEN: u64 = 1
const EXT: u64 = 2 // the next minor on 259
const BYTES: u64 = 16
const RECS: u64 = 512
fn word(k: u64) -> u64 { m[(k / 256) as int][(k % 256) as int] }
fn store(k: u64, v: u64) { m[(k / 256) as int][(k % 256) as int] = v }
fn st(_w: u64) -> u64 { word(GEN) }
fn put_st(_w: u64, v: u64) { store(GEN, v) }
fn b8(a: u64) -> u64 { word(BYTES + a) }
fn dw(d: u64, w: u64) -> u64 { if d % DPD > 1 { 0 } else { word(RECS + (d / DPD * 2 + d % DPD) * 64 + w) } }
fn put_dw(d: u64, w: u64, v: u64) { store(RECS + (d / DPD * 2 + d % DPD) * 64 + w, v) }
fn disks() -> u64 { word(DISKS_UP) }
fn count() -> u64 { disks() * DPD }
fn present(d: u64) -> bool { d < count() && dw(d, D_PRESENT) == 1 }
fn discoverable(d: u64) -> bool { present(d) }
fn disk_of(d: u64) -> u64 { d / DPD * DPD }
fn partno(d: u64) -> u64 { if present(d) { dw(d, D_PARTNO) } else { 0 } }
fn lost_drop(_d: u64) { }
fn ext_minor() -> u64 {
    store(EXT, word(EXT) + 1)
    word(EXT) - 1
}
/// The next disk, driver `drv`'s number `n` (an `sd` disk's letter): its device.
fn disk(drv: u64, n: u64) -> u64 {
    let d = disks() * DPD
    store(DISKS_UP, disks() + 1)
    put_dw(d, D_PRESENT, 1)
    put_dw(d, D_DISK, d)
    put_dw(d, D_DRV, drv)
    put_dw(d, D_UNIT, n)
    put_dw(d, D_LETTER, n)
    d
}
/// Whether device `d` is called `s`.
fn called(d: u64, s: str) -> bool {
    var i: u64 = 0
    for c in s.bytes() {
        if name_byte(d, i) != c as int as u64 { return false }
        i += 1
    }
    name_len(d) == i && name_byte(d, i) == 0
}
// what the writer of /proc/partitions calls
const TEXT: u64 = 4096
const scratch_SK_POS: u64 = 8
const scratch_SK_OFF: u64 = 9
const scratch_SK_N: u64 = 10
const scratch_SK_DST: u64 = 11
fn scratch_word(k: u64) -> u64 { word(k) }
fn scratch_put_word(k: u64, v: u64) { store(k, v) }
fn base() -> u64 { 1 }
fn put_b8(a: u64, v: u64) { store(TEXT + a, v) }
/// The device that the name `s` leads to.
fn found(s: str) -> u64 {
    var i: u64 = 0
    for c in s.bytes() {
        store(BYTES + i, c as int as u64)
        i += 1
    }
    by_name(0, i)
}
'''
WANT = ((0, 'a'), (1, 'b'), (25, 'z'), (26, 'aa'), (32, 'ag'), (51, 'az'), (52, 'ba'), (299, 'kn'), (701, 'zz'), (702, 'aaa'), (18278, 'aaaa'))
SD = ((0, 8, 0), (1, 8, 16), (15, 8, 240), (16, 65, 0), (17, 65, 16), (32, 66, 0), (48, 67, 0), (64, 68, 0), (80, 69, 0), (96, 70, 0),
      (112, 71, 0), (127, 71, 240), (128, 128, 0), (144, 129, 0), (160, 130, 0), (176, 131, 0), (192, 132, 0), (208, 133, 0),
      (224, 134, 0), (240, 135, 0), (255, 135, 240), (256, 8, 256), (257, 8, 272), (272, 65, 256), (288, 66, 256), (299, 66, 432))
VD = ((0, 0), (1, 16), (15, 240), (16, 256), (32, 512), (299, 4784))


def lettered(check):
    out, k = '', 0
    for drv, p in (('DRV_VIRTIO', 'vd'), ('DRV_USB', 'sd')):
        for n, l in WANT:
            k += 1
            out += f'    d = disk({drv}, {n})\n    make_stem(d)\n    let p{k} = add_part_on(d / DPD, 1, 64, 1024, KIND_GPT)\n'
            out += check(k, p + l)
    return '    var d: u64 = 0\n' + out + '    0\n'


CASES = (
    ('NAME-LETTERS', (), lettered(lambda k, s: f'    if !called(d, "{s}") {{ return {k} }}\n    if !called(p{k}, "{s}1") {{ return {k + 50} }}\n')),
    ('NAME-FOUND', (), lettered(lambda k, s: f'    if found("{s}") != d || found("/dev/{s}") != d {{ return {k} }}\n    if found("{s}1") != p{k} || found("/dev/{s}1") != p{k} {{ return {k + 50} }}\n    if found("{s}2") != DEVS {{ return {k + 100} }}\n')),
    ('NAME-NVME', (), '''    let a = disk(DRV_NVME, 0)
    put_dw(a, D_NSO, 256)
    make_stem(a)
    let b = disk(DRV_NVME, 1)
    put_dw(b, D_CTRL, 10)
    put_dw(b, D_NSO, 1)
    make_stem(b)
    let p = add_part_on(0, 12, 64, 1024, KIND_GPT)
    if !called(a, "nvme0n256") || !called(b, "nvme10n1") || !called(p, "nvme0n256p12") { return 1 }
    if found("nvme0n256") != a || found("/dev/nvme10n1") != b || found("nvme0n256p12") != p { return 2 }
    if found("nvme0n25") != DEVS || found("nvme1n1") != DEVS || found("nvme0n256p1") != DEVS { return 3 }
    0
'''),
    ('NAME-REFUSED', (), '''    var n: u64 = 0
    while n < 30 {
        make_stem(disk(DRV_VIRTIO, n))
        n += 1
    }
    make_stem(disk(DRV_USB, 0))
    if found("vdad") != 29 * DPD { return 1 }
    let none: List[str] = ["vd", "vd1", "vdA", "vdaA", "vda0", "vda01", "vdaa0", "vda1b", "vdae", "hda", "sdb", "sdaa", "vd[", "vdaaaaaaaaaaaaaaaaaaaaaaaaaaa", "vdzzzzzzzzzzzzzzzzzzzzzzz", "/dev/vd", "vd/a"]
    for s in none { if found(s) != DEVS { return 2 } }
    0
'''),
    ('NUMBER-SD', ('own_numbers',), ''.join(f'    if own_numbers(DRV_USB, {n}) != ({a}, {b}) || own_numbers(DRV_AHCI, {n}) != ({a}, {b}) {{ return {i + 1} }}\n' for i, (n, a, b) in enumerate(SD)) + '    0\n'),
    ('NUMBER-VD', ('own_numbers',), ''.join(f'    if own_numbers(DRV_VIRTIO, {n}) != (254, {b}) {{ return {i + 1} }}\n' for i, (n, b) in enumerate(VD)) + '    0\n'),
    ('NUMBER-PART', (), '''    let s = disk(DRV_USB, 256)
    put_dw(s, D_MAJOR, 8)
    put_dw(s, D_MINOR, 256)
    let v = disk(DRV_VIRTIO, 32)
    put_dw(v, D_MAJOR, 254)
    put_dw(v, D_MINOR, 512)
    let w = disk(DRV_AHCI, 17)
    put_dw(w, D_MAJOR, 65)
    put_dw(w, D_MINOR, 16)
    let x = disk(DRV_AHCI, 18)
    put_dw(x, D_MAJOR, 65)
    put_dw(x, D_MINOR, 32)
    let a = add_part_on(0, 1, 64, 1024, KIND_GPT)
    let b = add_part_on(1, 1, 64, 1024, KIND_GPT)
    let c = add_part_on(2, 15, 64, 1024, KIND_GPT)
    let e = add_part_on(3, 16, 64, 1024, KIND_GPT)
    if dw(a, D_MAJOR) != 8 || dw(a, D_MINOR) != 257 { return 1 }
    if dw(b, D_MAJOR) != 254 || dw(b, D_MINOR) != 513 { return 2 }
    if dw(c, D_MAJOR) != 65 || dw(c, D_MINOR) != 31 { return 3 }
    if dw(e, D_MAJOR) != 259 || dw(e, D_MINOR) != 0 { return 4 }
    0
'''),
    ('NUMBER-LINES', ('own_numbers', 'numbers', 'next_part', 'sk', 'sk_str', 'sk_num', 'partitions_slice', 'files:dev_t'), '''    let drvs: List[u64] = [DRV_VIRTIO, DRV_VIRTIO, DRV_USB]
    let nums: List[u64] = [26, 32, 256]
    var k: u64 = 0
    while k < 3 {
        let d = disk(drvs[k as int], nums[k as int])
        let (ma, mo) = own_numbers(drvs[k as int], nums[k as int])
        put_dw(d, D_MAJOR, ma)
        put_dw(d, D_MINOR, mo)
        put_dw(d, D_SECTORS, 8192)
        make_stem(d)
        let _p = add_part_on(k, 1, 64, 1024, KIND_GPT)
        k += 1
    }
    let n = partitions_slice(0, 0, 2000)
    // past the header and its empty line; a line is major, minor, blocks, name
    var at: u64 = 28
    var lines: u64 = 0
    while at < n {
        var v: List[u64] = [0, 0, 0]
        var f: int = 0
        while f < 3 {
            while word(TEXT + at) == 32 { at += 1 }
            while word(TEXT + at) >= 48 && word(TEXT + at) <= 57 {
                v[f] = v[f] * 10 + word(TEXT + at) - 48
                at += 1
            }
            f += 1
        }
        if word(TEXT + at) != 32 { return 1 }
        at += 1
        var l: u64 = 0
        while word(TEXT + at) != 10 && at < n {
            store(BYTES + l, word(TEXT + at))
            l += 1
            at += 1
        }
        at += 1
        let d = by_name(0, l)
        if d == DEVS { return 2 }
        // the node's st_rdev, and the pair a C library's major() and minor() take out of it
        let (a, b) = numbers(d)
        let rdev = dev_t(a, b)
        if v[0] != ((rdev >> 8) & 0xfff) || v[1] != ((rdev & 0xff) | ((rdev >> 12) & 0xffffff00)) { return 3 }
        if v[2] != (if l == 5 { 512 } else { 4096 }) { return 4 }
        lines += 1
    }
    if lines != 6 { return 5 }
    let (x, y) = numbers(found("sdiw1"))
    if x != 8 || y != 257 || found("vdag") != DPD || found("vdaa") != 0 { return 6 }
    0
'''),
)
# kernel/fstab's list, against 80 disks whose model is `M` and whose serial is their number + 10
TARGETS = ('space', 'is', 'target_line', 'on_list', 'ident_is')
LIST_FAKES = '''
const DEVS: u64 = 99999
fn byte(a: u64) -> u64 { t[a as int] as int as u64 }
fn block_identity_len(_d: u64, sn: bool) -> u64 { if sn { 2 } else { 1 } }
fn block_identity_byte(d: u64, sn: bool, i: u64) -> u64 { if !sn { 77 } else if i == 0 { 48 + (d + 10) / 10 } else { 48 + (d + 10) % 10 } }
/// How many of the 80 disks the list names, and the first.
fn listed() -> (u64, u64) {
    var n: u64 = 0
    var first = DEVS
    var d: u64 = 0
    while d < 80 {
        if on_list(d, 0, t.len as u64) {
            n += 1
            if first == DEVS { first = d }
        }
        d += 1
    }
    (n, first)
}
'''
LISTS = (('# a comment\\nmodel=M serial=80\\n', 1, 70), ('model=M serial=80\\n\\n model=M serial=13 \\nmodel=M  serial=80', 2, 3), ('model=X serial=80\\n', 0, 99999),
         ('model=M serial=89\\n', 1, 79))
MOUNTS = (('vda', 1), ('vdz9', 1), ('vdaa', 1), ('vdaa1', 1), ('sdkn', 1), ('sdaaa12', 1), ('nvme0n1', 1), ('nvme0n256p1', 1), ('nvme10n1', 1),
          ('vd', 0), ('vd1', 0), ('vdA', 0), ('vdaA', 0), ('sdA', 0), ('vda0', 0), ('vdaa0', 0), ('vda1b', 0), ('hda', 0), ('nvme0n0', 0), ('nvme0', 0))


def consts(text, source):
    out = ''
    for n in sorted(set(re.findall(r'(?<!\w)[A-Z][A-Z0-9_]+\b', re.sub(r'"[^"]*"|//.*', '', text)))):
        if re.search(rf'^const {n}: ', text, re.M):
            continue
        m = re.search(rf'^(?:pub )?const {n}: u64 = ((?:0x)?[0-9a-f_]+)\b', source, re.M)
        if not m:
            return None, f'no literal const {n}'
        out += f'const {n}: u64 = {m[1]}\n'
    return out, None


def taken(source, names, where):
    got = [give_back.function(source, n) for n in names]
    if None in got:
        return None, f'{where} does not define fn {names[got.index(None)]}'
    return '\n'.join(got), None


def naming(root, need, body):
    source = (root / BLOCK).read_text()
    real, why = taken(source, NAMING + tuple(n for n in need if ':' not in n), BLOCK)
    if why:
        return None, why
    more, why = taken((root / FILES).read_text(), tuple(n[6:] for n in need if ':' in n), FILES)
    if why:
        return None, why
    real = (real + '\n' + more).replace('scratch.', 'scratch_')
    # a local called `m` would hide the list every function is handed
    text = FAKES + re.sub(r'\bm\b', 'mi', real + '\n'.join(h for h in (give_back.function(source, n) for n in HELP) if h))
    head, why = consts(text + body, source)
    if why:
        return None, why
    new = '    var m: List[List[u64]] = []\n    while m.len() < 24 {\n        var part: List[u64] = []\n        while part.len() < 256 { (mut part).push(0) }\n        (mut m).push(part)\n    }\n'
    text = f'{head}{text}\nfn case() -> int {{\n{body}}}\nfn main() -> int {{\n{new}    case()\n}}\n'
    return give_back.threaded(text).replace('fn main(mut m: List[List[u64]])', 'fn main()'), None


def targets(root):
    source = (root / FSTAB).read_text()
    real, why = taken(source, TARGETS, FSTAB)
    if why:
        return None, why
    real = LIST_FAKES + real.replace('block.', 'block_')
    head, why = consts(real, source)
    if why:
        return None, why
    names = '|'.join(re.findall(r'^(?:pub )?fn (\w+)\(', real, re.M))
    real = re.sub(rf'(fn )?(?<![\w.])({names})\((\)?)', lambda c: f"{c[1] or ''}{c[2]}(t{': str' if c[1] else ''}{')' if c[3] else ', '}", real)
    tests = ''.join(f'    if listed("{s}") != ({n}, {d}) {{ return {i + 1} }}\n' for i, (s, n, d) in enumerate(LISTS))
    return f'{head}{real}\nfn main() -> int {{\n{tests}    0\n}}\n'.replace('t[a as int] as int', 't.bytes()[a as int] as int'), None


def mounts(root):
    real, why = taken((root / MOUNT).read_text(), ('digits', 'disk_name'), MOUNT)
    if why:
        return None, why
    tests = ''.join(f'    if {"!" if ok else ""}disk_name("{s}") {{ return {i + 1} }}\n' for i, (s, ok) in enumerate(MOUNTS))
    return f'{real}\nfn main() -> int {{\n{tests}    0\n}}\n', None


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    root = Path(sys.argv[2]) if len(sys.argv) == 3 else ROOT
    cases = [(n, naming(root, need, body)) for n, need, body in CASES] + [('TARGETS', targets(root)), ('MOUNT-NAMES', mounts(root))]
    good = 0
    with tempfile.TemporaryDirectory(prefix='names-') as tmp:
        for name, (text, why) in cases:
            if text:
                case = Path(tempfile.mkdtemp(dir=tmp)) / 'main.lu'  # the interpreter takes every file of a directory as one module
                case.write_text(text)
                p = subprocess.run([sys.argv[1], str(case)], capture_output=True, text=True, timeout=300)
                why = ''
                if p.returncode:
                    why = f'its check {p.returncode} failed' + ''.join('\n    | ' + l[:300] for l in (p.stdout + p.stderr).strip().splitlines()[:6])
            print(f'{"FAIL" if why else "PASS"} NAMES {name}' + (f': {why}' if why else ''))
            good += not why
    print(f'NAMES cases={len(cases)} {"ok" if good == len(cases) else f"failed={len(cases) - good}"}')
    return 0 if good == len(cases) else 1


if __name__ == '__main__':
    sys.exit(main())
