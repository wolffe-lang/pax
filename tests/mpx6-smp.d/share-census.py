#!/usr/bin/env python3
# tests/mpx6-smp.d/share-census.py: SHARE-CENSUS. kernel/sched's `share` (on the way out of the kernel with threads
# queued) finds an idle processor with no RESCHED in flight from two masks kernel/smp keeps, not by reading every
# processor's record: bit i of the idle mask says processor i's CURRENT is an idle context, bit i of the poked mask
# that its POKED is set. That is right only if every write of CURRENT or POKED updates its mask. The census finds the
# writes itself, in kernel/**/*.lu (comments and strings blanked, as RET-CENSUS reads them) and boot/*.S, and keeps
# no list of sites:
#   (a) CURRENT is written only by kernel/percpu's `set_current` (called only by kernel/smp's `note_current`, which
#       calls `note_idle` after it) and by `percpu.put(R, percpu.CURRENT, V)` calls, each followed in its block, before
#       any return, by `note_idle(`.
#   (b) every `percpu.put(R, percpu.POKED, V)` is followed in its block, before any return, by `note_poked(`. So is every
#       call of a function of kernel/percpu that stores POKED itself (`put_poked`), and by `note_idle(` one that stores
#       CURRENT: the census finds them by reading kernel/percpu's raw stores, atomic ones too, and names none.
#       A raw store there it cannot read, or one to either word outside kernel/percpu, is red.
#   (c) every write of a record word at an offset that is not a named constant (`percpu.put` with a variable offset,
#       or kernel/percpu's own `put`) is in a function VAROFF names, with the reason it cannot be CURRENT or POKED.
#   (d) no GS-relative store in boot/*.S reaches byte 32 (CURRENT) or 216 (POKED) of the record; a GS-relative store
#       the census cannot decode is red.
#   (e) `share` reads no record (no `percpu.get(`, `percpu.poked(` or `smp.record(`) and reads both masks; `pax_cpu_masks` is named
#       only by kernel/smp's mask functions and its extern.
# Usage: share-census.py ROOT (exit 1 when red) | --selftest.
import importlib.util
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('ret_census', str(HERE / 'ret-census.py'))
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)

CURRENT, POKED = 32, 216
VAROFF = {  # (module, function): why its variable offset is never CURRENT or POKED
    ('percpu', 'put'): 'the record\'s writer itself: every other write goes through a caller the census reads',
    ('percpu', 'count'): 'a counter word: every caller names one (percpu.RESCHED, KTHREADS, ...), none CURRENT or POKED',
    ('percpu', 'boot_init'): 'zeroes CPU 0\'s record at boot, before any thread runs: CURRENT 0 (not idle), POKED 0, '
                             'the masks\' first state',
    ('futex', 'add'): 'the futex outcome counters (percpu.FX_*), past POKED',
    ('klock', 'took'): 'the held counter\'s takes by class (percpu.HELD_TAKES + 8 * class), past POKED',
    ('klock', 'closed'): 'the held counter\'s cycles by class (percpu.HELD_CYCLES + 8 * class), past POKED',
    ('fastcall', 'count'): 'the dispatch\'s counts (percpu.FA_ANSWERS, FA_REVOKED, FA_REFUSED + 8 * (cause - 1), '
                           'causes 1 to 9: 912 to 1000), past POKED',
}
MASK_FNS = {'idle_mask', 'poked_mask', 'note_idle', 'note_poked'}
RAW_STORE = re.compile(r'\(\(((?:[^();{}]|\(\))*)\) as \*u64\)\s*\.\s*(?:write_volatile|atomic_(?!load\b)\w+)\(')
ANY_STORE = re.compile(r'\.\s*(?:write_volatile|atomic_(?!load\b)\w+)\(')
STORES = {0x88, 0x89, 0xc6, 0xc7, 0x8f}  # mov r8/r to m, mov imm to m, pop m
LOADS = {0x8b, 0x83, 0x3b, 0x39, 0xff, 0x8a}  # mov m to r, cmp, push m (0xff /6) and the like: no write


def gs_lines(path, text):
    """[(line, bytes)] of every `.byte 0x65, ...` line in an assembly file (GS-prefixed instructions written as bytes)
    and [(line, text)] of every mnemonic with a %gs: memory operand outside comments."""
    out, mn = [], []
    for no, line in enumerate(text.splitlines(), 1):
        code = re.sub(r'/\*.*?\*/|#.*$', '', line)
        m = re.match(r'\s*\.byte\s+(0x65\s*,[^/]*)', code)
        if m:
            out.append((no, [int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]+', m[1])]))
        elif '%gs:' in code:
            mn.append((no, code.strip()))
    return out, mn


def setters(pc, bad):
    """{function of kernel/percpu: the word it stores}, for CURRENT and POKED, from its raw stores."""
    out = {}
    for name, a, b, _ in pc.fns:
        body, where, read = pc.clean[a:b + 1], f'{pc.path}:{pc.line(a)} {name}', 0
        for m in RAW_STORE.finditer(body):
            read += 1
            word = re.fullmatch(r'\w+(?:\(\))? \+ ([A-Z][A-Z0-9_]*)', m[1].strip())
            if word and word[1] in ('CURRENT', 'POKED'):
                out[name] = word[1]
            elif not word and not m[1].startswith('pax_ap_boot ') and ('percpu', name) not in VAROFF:
                bad.append(f'{where}: a raw store at `{m[1].strip()}`, which the census cannot read')
        if len(ANY_STORE.findall(body)) > read:
            for w in re.findall(r'(?<![\w.])(CURRENT|POKED)\b', body):
                bad.append(f'{where}: names {w} and stores in a way the census cannot read')
    return out


def census(files):
    srcs = {p: rc.Src(p, t) for p, t in files.items() if p.endswith('.lu')}
    bad = []
    pc = srcs.get('kernel/percpu/percpu.lu')
    smp = srcs.get('kernel/smp/smp.lu')
    sched = srcs.get('kernel/sched/sched.lu')
    if not (pc and smp and sched):
        return ['kernel/percpu, kernel/smp or kernel/sched missing']
    own = setters(pc, bad)
    for s in srcs.values():
        for m in re.finditer(r'(?<![\w.])(percpu\.)?(\w+)\(', s.clean) if own else ():
            if m[2] not in own or (m[1] is None) != (s is pc) or s.clean[max(0, m.start() - 3):m.start()] == 'fn ':
                continue
            fn, note = s.fn_at(m.start()), {'CURRENT': 'note_idle', 'POKED': 'note_poked'}[own[m[2]]]
            if not follows(s, m.end(), fn, note + '('):
                bad.append(f'{s.path}:{s.line(m.start())} {fn[0]}: {own[m[2]]} written with no {note}( after it in its block')
        for m in RAW_STORE.finditer(s.clean) if s is not pc else ():
            word = re.search(r'\bpercpu\.(CURRENT|POKED)\b', m[1])
            if word:
                bad.append(f'{s.path}:{s.line(m.start())} {s.fn_at(m.start())[0]}: a raw store to the record\'s {word[1]} outside kernel/percpu')
    for s in srcs.values():
        mod = s.mod
        for m in re.finditer(r'(?<![\w.])(percpu\.)?(put|set_current)\(', s.clean):
            if m[1] is None and mod != 'percpu':
                continue  # another module's own `put`
            fn = s.fn_at(m.start())
            if s.clean[max(0, m.start() - 3):m.start()] == 'fn ':
                continue
            args = rc.args_at(s.clean, m.end())
            where = f'{s.path}:{s.line(m.start())} {fn[0]}'
            if m[2] == 'set_current':
                if not (mod == 'smp' and fn[0] == 'note_current'):
                    bad.append(f'{where}: set_current called outside kernel/smp\'s note_current')
                elif not follows(s, m.end(), fn, 'note_idle('):
                    bad.append(f'{where}: note_current writes CURRENT with no note_idle( after it')
                continue
            if len(args) != 3:
                bad.append(f'{where}: a put the census cannot read')
                continue
            off = args[1]
            name = re.fullmatch(r'(?:percpu\.)?([A-Z][A-Z0-9_]*)', off)
            if not name:
                if (mod, fn[0]) not in VAROFF:
                    bad.append(f'{where}: a record word written at offset `{off}`, which the census cannot read')
                continue
            if name[1] == 'CURRENT':
                if mod == 'percpu' and fn[0] == 'set_current':
                    continue
                if not follows(s, m.end(), fn, 'note_idle('):
                    bad.append(f'{where}: CURRENT written with no note_idle( after it in its block')
            elif name[1] == 'POKED':
                if not follows(s, m.end(), fn, 'note_poked('):
                    bad.append(f'{where}: POKED written with no note_poked( after it in its block')
    # (d) the assembly's GS-relative stores
    for p, t in files.items():
        if not p.endswith('.S'):
            continue
        blines, mn = gs_lines(p, t)
        for no, b in blines:
            i = 1
            while i < len(b) and 0x40 <= b[i] <= 0x4f:
                i += 1  # REX
            op = b[i] if i < len(b) else None
            if op in LOADS:
                continue
            if op not in STORES or i + 3 >= len(b) or b[i + 1] & 0xc7 != 0x04 or b[i + 2] != 0x25:
                bad.append(f'{p}:{no}: a GS-relative instruction the census cannot read as a load or a store')
                continue
            disp = int.from_bytes(bytes(b[i + 3:i + 7]), 'little')
            if disp in (CURRENT, POKED):
                bad.append(f'{p}:{no}: a GS-relative store to the record\'s byte {disp} (CURRENT or POKED) from assembly')
        for no, code in mn:
            m = re.search(r'%gs:(\w+)\s*$', code)
            if m and m[1] in ('32', '0x20', '216', '0xd8'):
                bad.append(f'{p}:{no}: `{code}` stores to the record\'s CURRENT or POKED from assembly')
    # (e) share reads the masks, not the records; the masks named only by their functions
    b = sched.body('share')
    if b is None:
        bad.append('kernel/sched/sched.lu: no share')
    else:
        for what in ('percpu.get(', 'percpu.poked(', 'smp.record('):
            if what in b:
                bad.append(f'share reads a processor\'s record (`{what}`): the walk the masks replace')
        for what in ('smp.idle_mask(', 'smp.poked_mask('):
            if what not in b:
                bad.append(f'share does not read `{what}`')
    for f in sorted(MASK_FNS | {'note_current'}):
        if smp.body(f) is None:
            bad.append(f'kernel/smp/smp.lu: no `{f}`')
    for s in srcs.values():
        for m in re.finditer(r'\bpax_cpu_masks\b', s.clean):
            fn = s.fn_at(m.start())[0]
            ext = s.text.splitlines()[s.line(m.start()) - 1].lstrip().startswith('extern')
            if not (s is smp and (fn in MASK_FNS or ext)):
                bad.append(f'{s.path}:{s.line(m.start())} {fn}: pax_cpu_masks named outside kernel/smp\'s mask functions')
    return bad


def follows(src, at, fn, call):
    """`call` follows offset `at` in its block, before any return, break or continue."""
    text, depth, i = src.clean, 0, at
    while i < len(text) and i <= fn[2]:
        ch = text[i]
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth < 0:
                return False
        if depth == 0 and text.startswith(call, i) and not (text[i - 1].isalnum() or text[i - 1] == '_'):
            return True
        for stop in ('return', 'break', 'continue'):
            if rc.word_at(text, i, stop) and not text[i + len(stop):i + len(stop) + 1].isalnum():
                return False
        i += 1
    return False


def tree(root):
    root = pathlib.Path(root)
    out = {str(p.relative_to(root)): p.read_text(errors='replace') for p in sorted((root / 'kernel').rglob('*.lu'))}
    out.update({str(p.relative_to(root)): p.read_text(errors='replace') for p in sorted((root / 'boot').glob('*.S'))})
    return out


PERCPU = '''pub const CURRENT: u64 = 32
pub const POKED: u64 = 216
pub const RESCHED: u64 = 64
pub fn put(rec: u64, off: u64, v: u64) {
    unsafe { ((rec + off) as *u64).write_volatile(v) }
}
pub fn poked(rec: u64) -> u64 {
    unsafe { ((rec + POKED) as *u64).atomic_load(Order.relaxed) }
}
pub fn put_poked(rec: u64, v: u64) {
    unsafe { ((rec + POKED) as *u64).atomic_store(v, Order.relaxed) }
}
pub fn set_current(s: u64) {
    put(mine(), CURRENT, s)
}
pub fn count(off: u64) {
    let r = mine()
    put(r, off, get(r, off) + 1)
}
'''
SMP = '''extern "c" let pax_cpu_masks: *u64
pub fn idle_mask() -> u64 { unsafe { pax_cpu_masks.read_volatile() } }
pub fn poked_mask() -> u64 { unsafe { (pax_cpu_masks as u64 + 8) as *u64).read_volatile() } }
fn note_idle(i: u64, on: bool) { let _m = pax_cpu_masks }
fn note_poked(i: u64, on: bool) { let _m = pax_cpu_masks }
pub fn note_current(s: u64, idle: bool) {
    percpu.set_current(s)
    note_idle(percpu.index(), idle)
}
fn make(i: u64, w: u64) {
    percpu.put(w, percpu.CURRENT, percpu.IDLE_SLOT)
    note_idle(i, true)
}
pub fn resched(i: u64) {
    percpu.put_poked(record(i), 1)
    note_poked(i, true)
    apic.send_fixed(apic_of(i), 0xf1)
}
pub fn took_resched() {
    percpu.count(percpu.RESCHED)
    percpu.put_poked(percpu.mine(), 0)
    note_poked(percpu.index(), false)
}
'''
SCHED = '''fn run_next() -> u64 {
    smp.note_current(s, idle(s))
}
pub fn share() {
    let m = smp.idle_mask() & !smp.poked_mask()
}
'''
ASM = '''        .byte   0x65, 0x48, 0x8b, 0x14, 0x25, 0x20, 0x00, 0x00, 0x00 /* movq    %gs:32, %rdx */
        .byte   0x65, 0x48, 0x89, 0x24, 0x25, 0x18, 0x00, 0x00, 0x00 /* movq    %rsp, %gs:24 */
'''
P, M, D, A = 'kernel/percpu/percpu.lu', 'kernel/smp/smp.lu', 'kernel/sched/sched.lu', 'boot/x.S'
CASES = [
    ('every write updates its mask: green', [], None),
    ('a POKED set with no note_poked: red', [(M, '    note_poked(i, true)\n', '')], 'resched: POKED written with no note_poked'),
    ('a POKED clear with no note_poked: red', [(M, '    note_poked(percpu.index(), false)\n', '')],
     'took_resched: POKED written with no note_poked'),
    ('the update before the write: red', [(M, '    percpu.put_poked(record(i), 1)\n    note_poked(i, true)\n',
                                           '    note_poked(i, true)\n    percpu.put_poked(record(i), 1)\n')], 'resched: POKED written'),
    ('the update past a return: red', [(M, '    percpu.put(w, percpu.CURRENT, percpu.IDLE_SLOT)\n',
                                        '    percpu.put(w, percpu.CURRENT, percpu.IDLE_SLOT)\n    if i == 9 { return }\n')],
     'make: CURRENT written with no note_idle'),
    ('a CURRENT write elsewhere with no note_idle: red', [(D, 'pub fn share() {\n', 'fn boot() {\n    percpu.put(percpu.mine(), percpu.CURRENT, 0)\n}\npub fn share() {\n')],
     'boot: CURRENT written with no note_idle'),
    ('set_current called from sched: red', [(D, '    smp.note_current(s, idle(s))\n', '    percpu.set_current(s)\n')],
     'set_current called outside kernel/smp'),
    ('note_current with no note_idle: red', [(M, '    note_idle(percpu.index(), idle)\n', '')], 'note_current writes CURRENT with no note_idle'),
    ('a record word at a variable offset outside VAROFF: red', [(D, 'pub fn share() {\n', 'fn poke_at(k: u64) {\n    percpu.put(percpu.mine(), k, 1)\n}\npub fn share() {\n')],
     'written at offset `k`'),
    ('a counter at a variable offset in VAROFF: green', [], None),
    ('an assembly store to CURRENT: red', [(A, '0x65, 0x48, 0x89, 0x24, 0x25, 0x18,', '0x65, 0x48, 0x89, 0x24, 0x25, 0x20,')],
     'store to the record\'s byte 32'),
    ('an assembly store to POKED: red', [(A, '0x65, 0x48, 0x89, 0x24, 0x25, 0x18,', '0x65, 0x48, 0x89, 0x24, 0x25, 0xd8,')],
     'store to the record\'s byte 216'),
    ('an assembly GS form the census cannot read: red', [(A, '0x65, 0x48, 0x89, 0x24, 0x25, 0x18,', '0x65, 0x48, 0x0f, 0x24, 0x25, 0x18,')],
     'cannot read as a load or a store'),
    ('share walks the records again: red', [(D, '    let m = smp.idle_mask() & !smp.poked_mask()\n',
                                             '    let m = smp.idle_mask() & !smp.poked_mask()\n    let r = percpu.get(smp.record(1), percpu.CURRENT)\n')],
     'share reads a processor\'s record'),
    ('share not reading the poked mask: red', [(D, ' & !smp.poked_mask()', '')], 'share does not read `smp.poked_mask(`'),
    ('the masks named elsewhere: red', [(D, 'pub fn share() {\n', 'pub fn share() {\n    let _w = pax_cpu_masks\n')],
     'pax_cpu_masks named outside'),
    ('a POKED set by the plain put, with its update: green', [(M, '    percpu.put_poked(record(i), 1)\n', '    percpu.put(record(i), percpu.POKED, 1)\n')], None),
    ('a POKED set by the plain put with no note_poked: red', [(M, '    percpu.put_poked(record(i), 1)\n    note_poked(i, true)\n',
                                                               '    percpu.put(record(i), percpu.POKED, 1)\n')], 'resched: POKED written with no note_poked'),
    ('a new setter of CURRENT called with no note_idle: red', [(P, 'pub fn count(', 'pub fn put_running(rec: u64, v: u64) {\n    unsafe { ((rec + CURRENT) as *u64).atomic_store(v, Order.release) }\n}\npub fn count('),
                                                                (D, 'pub fn share() {\n', 'fn boot() {\n    percpu.put_running(percpu.mine(), 0)\n}\npub fn share() {\n')],
     'boot: CURRENT written with no note_idle'),
    ('a setter that exchanges POKED, called with no note_poked: red', [(P, 'pub fn count(', 'pub fn take_poked(rec: u64) -> u64 {\n    unsafe { ((rec + POKED) as *u64).atomic_xchg(0, Order.seq_cst) }\n}\npub fn count('),
                                                                        (D, 'pub fn share() {\n', 'fn boot() {\n    let _p = percpu.take_poked(percpu.mine())\n}\npub fn share() {\n')],
     'boot: POKED written with no note_poked'),
    ('a setter that stores through a pointer it names: red', [(P, 'pub fn count(', 'pub fn hide(rec: u64) {\n    let p = (rec + POKED) as *u64\n    unsafe { p.atomic_store(1, Order.relaxed) }\n}\npub fn count(')],
     'hide: names POKED and stores in a way the census cannot read'),
    ('a raw store of a record word at a variable offset in kernel/percpu: red', [(P, 'pub fn count(', 'pub fn put_at(rec: u64, k: u64) {\n    unsafe { ((rec + k) as *u64).atomic_store(1, Order.relaxed) }\n}\npub fn count(')],
     'put_at: a raw store at `rec + k`'),
    ('a raw store to POKED outside kernel/percpu: red', [(D, 'pub fn share() {\n', 'fn boot() {\n    unsafe { ((percpu.mine() + percpu.POKED) as *u64).atomic_store(1, Order.relaxed) }\n}\npub fn share() {\n')],
     'boot: a raw store to the record\'s POKED outside kernel/percpu'),
    ('share asks a record by its own accessor: red', [(D, '    let m = smp.idle_mask() & !smp.poked_mask()\n',
                                                        '    let m = smp.idle_mask() & !smp.poked_mask()\n    let r = percpu.poked(m)\n')],
     'share reads a processor\'s record (`percpu.poked(`)'),
    ('a comment naming a write is not one: green', [(D, 'pub fn share() {\n', 'pub fn share() {\n    // percpu.put(r, percpu.POKED, 1)\n')], None),
]


def selftest():
    base = {P: PERCPU, M: SMP, D: SCHED, A: ASM}
    ok = 0
    for name, edits, want in CASES:
        files = dict(base)
        for path, old, new in edits:
            assert files[path].count(old) == 1, (name, old)
            files[path] = files[path].replace(old, new)
        got = census(files)
        good = (not got) if want is None else any(want in g for g in got)
        ok += good
        print(f'{"PASS" if good else "FAIL"} SHARE-CENSUS-SELFTEST {name}: {got[0] if got else "green"}'[:300])
    print(f'share-census-selftest: {ok} of {len(CASES)} as wanted')
    return 0 if ok == len(CASES) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: share-census.py ROOT | --selftest')
    bad = census(tree(sys.argv[1]))
    if bad:
        print(f'FAIL SHARE-CENSUS: {len(bad)} faults: ' + ' | '.join(bad[:3]) + (' ...' if len(bad) > 3 else ''))
        for x in bad:
            print(f'INFO SHARE-CENSUS: {x}')
        sys.exit(1)
    print('PASS SHARE-CENSUS: every write of CURRENT and POKED updates its mask, and share reads the masks, no record')
