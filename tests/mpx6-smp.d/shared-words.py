#!/usr/bin/env python3
"""SHARED-WORDS-STATIC: a call answered before the kernel lock (kernel/fastcall's `answer`) loads no word another processor
may be storing but by an atomic access, and the stores of those words are atomic too. wolf's memory model calls two
accesses that may meet a data race unless both are atomic; a volatile access is not (spec 02 mem.unsafe.volatile.2, spec
03 conc.mm.race.1). The functions looked at are RPERMIT-REACH's: every one reached from `answer`.
  (a) every volatile load they make is in SITES, by its function and its words, with the reason no store can meet it:
        own      a word only this processor or this thread stores while it answers;
        fixed    written before the first program, or before a descriptor could name what holds it, and never after;
        barred   stored only once every open permit has ended and new readers are refused (TREE-BAR, exec_alone);
        forward  an accessor that passes its own argument on: its callers are looked at instead;
        cold     reached by the names of the calls alone, never by an answer.
      A site not in SITES is red, and so is a line of SITES no source has;
  (b) every module variable they read is in VARS, with its reason;
  (c) the accessors of the words that are shared are atomic with the order in ATOMIC, both the load and the store:
      seq_cst where a miss on both sides would be wrong (a return duty: the reader opens its permit and then asks for the
      duty, the writer stores the duty, fences, and asks for the permit), acquire and release where a word shows
      something written before it, relaxed where the word says all there is;
  (d) nothing stores or loads such a word past its accessors (ONLY).
The page index, the open permits and their count are READ-SHARED-STATIC's; a descriptor's words READ-INODE-PUBLISH-STATIC's.
What it cannot see: an address computed outside these accessors, assembly, and a load through a shared mapping.
  shared-words.py ROOT        the row for a checkout (exit 1 when red)
  shared-words.py --selftest  each clause red and green on a synthetic tree
No other kernel's source is read; the rules are this project's own."""
import pathlib
import re
import runpy
import sys

RP = runpy.run_path(str(pathlib.Path(__file__).with_name('rpermit-static.py')))
CLASSES = ('own', 'fixed', 'barred', 'forward', 'cold')
CALL = re.compile(r'(?<![\w.])([a-z_]\w*)(?:\.([a-z_]\w*))?\s*\(')

# (function, accessor, its arguments): (class, reason)
FRAME = 'the frame of the call being answered, on this processor\'s stack'
SEAT = 'this processor\'s own record: only it stores the word, interrupts off'
DISKS = 'the disk table\'s frames, taken when a disk is brought up, before a volume can be mounted from it'
MOUNT = 'set by the mount, before a file of the volume can be opened; a volume with a file open is not let go'
TABLES = 'the tree\'s own frames, taken before the first inode that uses them is named'
SITES = {
    ('fastcall.answer', 'fastcall.word', 'f, W_RAX'): ('own', FRAME),
    ('fastcall.answer', 'fastcall.word', 'f, W_RDI'): ('own', FRAME),
    ('fastcall.answer', 'fastcall.word', 'f, W_RFLAGS'): ('own', FRAME),
    ('fastcall.clock_compute', 'fastcall.word', 'f, W_RDI'): ('own', FRAME),
    ('fastcall.clock_compute', 'fastcall.word', 'f, W_RSI'): ('own', FRAME),
    ('fastcall.read', 'fastcall.word', 'f, W_RDI'): ('own', FRAME),
    ('fastcall.read', 'fastcall.word', 'f, W_RSI'): ('own', FRAME),
    ('fastcall.read', 'fastcall.word', 'f, W_RDX'): ('own', FRAME),
    ('fastcall.read', 'fastcall.word', 'f, W_R10'): ('own', FRAME),
    ('fastcall.wake_call', 'fastcall.word', 'f, W_RSI'): ('own', FRAME),
    ('fastcall.wake_call', 'fastcall.word', 'f, W_RDX'): ('own', FRAME),
    ('fastcall.wake_call', 'fastcall.word', 'f, W_R9'): ('own', FRAME),
    ('fastcall.wake_compute', 'fastcall.word', 'f, W_RDI'): ('own', FRAME),
    ('fastcall.count', 'percpu.get', 'r, off'): ('own', SEAT),
    ('percpu.current', 'percpu.get', 'mine(), CURRENT'): ('own', SEAT),
    ('sched.fast_charge', 'percpu.get', 'r, percpu.AC_SEQ'): ('own', SEAT),
    ('sched.fast_charge', 'percpu.get', 'r, percpu.ACCT_FROM'): ('own', SEAT),
    ('sched.fast_charge', 'percpu.get', 'r, percpu.AC_CPU'): ('own', SEAT),
    ('sched.fast_charge', 'percpu.get', 'r, percpu.AC_SYS'): ('own', SEAT),
    ('sched.permit_refusal', 'sched.field', 'c, offset_of(Thread, lead)'):
        ('barred', 'the running thread\'s lead moves in its own exec, or once exec_alone has waited for the readers'),
    ('sched.proc_area', 'sched.field', 's, offset_of(Thread, lead)'): ('barred', 'as in permit_refusal'),
    ('sched.has_area', 'sched.slot_word', 's, W_AREA'): ('barred', 'a process\'s area moves in exec_alone, after the readers are gone'),
    ('sched.put_field', 'sched.field', 's, off'): ('cold', 'no answer changes a thread\'s state; the store of the call\'s number alone is reached'),
    ('sched.futex_detach', 'sched.field', 's, offset_of(Thread, fkey)'): ('cold', 'reached from put_field\'s change of a state'),
    ('sched.futex_detach', 'sched.field', 's, offset_of(Thread, cr3)'): ('cold', 'reached from put_field\'s change of a state'),
    ('sched.futex_detach', 'sched.field', 's, offset_of(Thread, flinks)'): ('cold', 'reached from put_field\'s change of a state'),
    ('sched.futex_detach', 'sched.field', 'p, offset_of(Thread, flinks)'): ('cold', 'reached from put_field\'s change of a state'),
    ('sched.futex_detach', 'sched.field', 't, offset_of(Thread, flinks)'): ('cold', 'reached from put_field\'s change of a state'),
    ('sched.futex_detach', 'sched.slot_word', 'b, W_FBUCKET'): ('cold', 'reached from put_field\'s change of a state'),
    ('load.moves', 'load.word', 'THREADS'): ('cold', 'reached from put_field\'s change of a state'),
    ('load.moves', 'load.word', 'RUNNABLE'): ('cold', 'reached from put_field\'s change of a state'),
    ('load.moves', 'load.word', 'SUSPENDED'): ('cold', 'reached from put_field\'s change of a state'),
    ('load.sum', 'load.word', 'LAST'): ('cold', 'reached from put_field\'s change of a state'),
    ('load.sum', 'load.word', 'AREA'): ('cold', 'reached from put_field\'s change of a state'),
    ('load.sum', 'load.word', 'RUNNABLE'): ('cold', 'reached from put_field\'s change of a state'),
    ('load.sum', 'load.word', 'SUSPENDED'): ('cold', 'reached from put_field\'s change of a state'),
    ('sched.revoke_written', 'sched.slot_word', 's, W_CPU'): ('cold', 'reached from put_field\'s store of a return duty'),
    ('sched.revoke_written', 'sched.field', '(w >> 2) - 1, offset_of(Thread, lead)'): ('cold', 'reached from put_field\'s store of a return duty'),
    ('user.wall_ns', 'user.state', 'U_EPOCH'): ('fixed', 'written once, by the start, before the first program'),
    ('block.hdr', 'block.st', 'S_HDRS + s / HPF'): ('fixed', 'the cache\'s headers, taken once, when it is made'),
    ('block.rec', 'block.st', 'S_DEVF + k * DEVF + slot / DPF'): ('fixed', DISKS),
    ('ext2.bs', 'ext2.vw', 'v, V_BS'): ('fixed', MOUNT),
    ('ext2.gd_block', 'ext2.vw', 'v, V_GDT'): ('fixed', MOUNT),
    ('ext2.inode_held', 'ext2.vw', 'v, V_INODES'): ('fixed', MOUNT),
    ('ext2.inode_held', 'ext2.vw', 'v, V_DEV'): ('fixed', MOUNT),
    ('ext2.inode_held', 'ext2.vw', 'v, V_IPG'): ('fixed', MOUNT),
    ('tree.iaddr', 'tree.st', 'S_TABLE'): ('fixed', TABLES),
    ('tree.iaddr', 'tree.rd', 'st(S_TABLE) + hh() + (i / IPF) * 8'): ('fixed', TABLES),
    ('tree.vf', 'tree.st', 'S_VOLF'): ('fixed', TABLES),
    ('tree.vf', 'tree.rd', 'f + hh() + w * 8'): ('forward', 'the volume records\' words'),
    ('tree.side_addr', 'tree.vf', 'VF_SIDE + i / SIDE_PER'): ('fixed', TABLES),
    ('tree.ig', 'tree.rd', 'iaddr(i) + w * 8'): ('forward', 'an inode\'s word'),
    ('tree.leaf_at', 'tree.ig', 'i, I_DEPTH'): ('barred', 'the index\'s depth'),
    ('tree.read_ready', 'tree.ig', 'i, I_SIZE'): ('barred', 'a volume file\'s size as `vwords` keeps it'),
    ('tree.vheld', 'tree.ig', 'i, I_VSA'): ('barred', 'the stamp `vwords` keeps'),
    ('tree.vheld', 'tree.ig', 'i, I_VSB'): ('barred', 'the stamp `vwords` keeps'),
}
FORWARD = {'tree.vf', 'tree.ig'}
VARS = {
    ('block.base', 'state'): 'the cache\'s state frame, taken once, when it is made',
    ('ext2.base', 'state'): 'the volumes\' frame, taken once, by the first mount',
    ('sched.fcount_drop', 'fcount_sum'): 'the kernel lock\'s: reached from put_field\'s change of a state, never by an answer',
    ('smp.bound', 'made'): 'written by the start of the processors, before one is released',
    ('smp.bound', 'cap'): 'written by the start of the processors, before one is released',
    ('smp.record', 'made'): 'written by the start of the processors, before one is released',
}
LD = {'relaxed': r'\.atomic_load\(Order\.\w+\)', 'acquire': r'\.atomic_load\(Order\.(?:acquire|seq_cst)\)', 'seq_cst': r'\.atomic_load\(Order\.seq_cst\)'}
ST = {'relaxed': r'\.atomic_store\(\w+, Order\.\w+\)', 'release': r'\.atomic_store\(\w+, Order\.(?:release|seq_cst)\)'}
# accessor: (what its body has to hold, the word)
ATOMIC = {
    'sched.duty': (LD['seq_cst'], 'a return duty'),
    'sched.store_field': (ST['release'], 'a return duty'),
    'trace_state.get': (LD['acquire'], 'a trace word'),
    'trace_state.put': (ST['release'], 'a trace word'),
    'percpu.poked': (r'POKED.*' + LD['relaxed'], 'the reschedule in flight'),
    'percpu.put_poked': (r'POKED.*' + ST['relaxed'], 'the reschedule in flight'),
    'jdue.get': (r'pax_journal_due' + LD['relaxed'], 'the journal\'s veto'),
    'jdue.set': (r'pax_journal_due' + ST['relaxed'], 'the journal\'s veto'),
    'timer.count': (r'pax_tick_count' + LD['relaxed'], 'the tick count'),
    'timer.set_count': (r'pax_tick_count' + ST['relaxed'], 'the tick count'),
    'paging.entry': (LD['acquire'], 'a page-table entry'),
    'paging.set_entry': (ST['release'], 'a page-table entry'),
    'sched.fcount_peek': (LD['seq_cst'], 'a count of futex waiters'),
    'sched.fcount_take': (r'\.atomic_add\(1, Order\.seq_cst\)', 'a count of futex waiters'),
    'sched.fcount_drop': (r'\.atomic_store\(v - 1, Order\.release\)', 'a count of futex waiters'),
    'tree.side': (r'\brd_now\(a\)', 'an inode\'s volume record'),
    'tree.put_side': (r'\bwr_now\(a, v\)', 'an inode\'s volume record'),
    'tree.is_regular': (r'\big_now\(i, I_MODE\)', 'an inode\'s mode'),
    'tree.vheld': (r'\big_now\(i, I_VW\)', 'a volume file\'s read words'),
    'tree.read_ready': (r'\big_now\(i, I_VW\)', 'a volume file\'s read words'),
    'block.wr_now': (ST['release'], 'a buffer\'s or a disk\'s word'),
    'block.put_hw': (r'\bwr_now\(', 'a cached block\'s flags and key'),
    'block.put_dw': (r'\bwr_now\(', 'a disk\'s presence'),
    'block.dw_now': (LD['acquire'], 'a disk\'s presence'),
    'block.present': (r'\bdw_now\(d, D_PRESENT\)', 'a disk\'s presence'),
    'block.st_now': (LD['acquire'], 'the disk count'),
    'block.put_st': (ST['release'], 'the disk count'),
    'block.disks': (r'\bst_now\(S_DISKS\)', 'the disk count'),
}
# (module or None for all of kernel/, what may not be there, but in these functions, why it is wrong)
ONLY = [
    ('tree', re.compile(r'(?<![\w.])ip\([^,]+, I_(?:MODE|VW),'), (), 'an inode\'s mode or read words stored by ip'),
    (None, re.compile(r'\bPOKED\b'), ('percpu.poked', 'percpu.put_poked'), 'POKED named outside its accessors'),
    (None, re.compile(r'\bpax_journal_due\b'), ('jdue.get', 'jdue.set'), 'the veto named outside its accessors'),
    ('sched', re.compile(r'\bpax_threads\b.*\.write_volatile\('), (), 'a thread\'s word stored volatile'),
    ('sched', re.compile(r'(?<![\w.])field\([^()]*, offset_of\(Thread, (?:state|pend|gpend|tracer|rst)\)\)'), None, 'a return duty loaded by field'),
]


def strip(body):
    """A function's body without its signature and its comments, on one line."""
    inner = body[body.index('{') + 1:] if '{' in body else ''
    return ' '.join(re.sub(r'(^|\s)//.*', '', l).strip() for l in inner.splitlines()).strip()


def closing(t, at):
    """The arguments of the call whose `(` is at `at`."""
    d = 0
    for j in range(at, len(t)):
        d += (t[j] == '(') - (t[j] == ')')
        if d == 0:
            return t[at + 1:j]
    return t[at + 1:]


def evaluate(files, sites=SITES, forward=FORWARD, varz=VARS, atomic=ATOMIC):
    fns = {k: strip(b) for k, b in RP['functions'](files).items()}
    _why, seen = RP['reach'](RP['functions'](files))
    if not seen:
        return ['no kernel/fastcall answer'], 0
    why, found, read = [], set(), set()
    loads = {f'{m}.{n}' for m, n in fns if re.search(r'\bread_volatile\(', fns[(m, n)])} | forward
    variables = {}
    for path, text in files.items():
        variables[pathlib.PurePath(path).parent.name] = set(re.findall(r'^(?:pub )?var (\w+):', text, re.M))
    for name in seen:
        mod, fn = name.split('.')
        t = fns[(mod, fn)]
        for m in CALL.finditer(t):
            to = f'{m[1]}.{m[2]}' if m[2] else f'{mod}.{m[1]}'
            if to in loads and m[1] != 'panic':  # a panic never returns
                found.add((name, to, closing(t, m.end() - 1)))
        if name in atomic and re.search(r'_volatile\(', t):
            why.append(f'(c) {name}: {atomic[name][1]} by a volatile access')
        for u in re.finditer(r'unsafe \{([^{}]*)\}', t):
            read |= {(name, w) for w in re.findall(r'(?<![\w.])([a-z_]\w*)\b(?!\s*\()', u[1]) if w in variables.get(mod, ())}
    why += [f'(a) {f} loads {a}({x}) volatile, with no reason' for f, a, x in sorted(found - set(sites))]
    why += [f'(a) stale: {f} has no {a}({x})' for f, a, x in sorted(set(sites) - found)]
    why += [f'(a) {s}: no such class {c[0]}' for s, c in sites.items() if c[0] not in CLASSES]
    why += [f'(b) {f} reads the module variable {v}, with no reason' for f, v in sorted(read - set(varz))]
    why += [f'(b) stale: {f} reads no {v}' for f, v in sorted(set(varz) - read)]
    for name, (want, word) in atomic.items():
        t = fns.get(tuple(name.split('.')), '')
        if not re.search(want, t):
            why.append(f'(c) {name}: {word} is not accessed as it has to be')
    for mod, bad, but, what in ONLY:
        for (m, n), t in sorted(fns.items()):
            if (mod and m != mod) or (but is None and f'{m}.{n}' not in seen) or f'{m}.{n}' in (but or ()):
                continue
            hits = [x for x in bad.finditer(t)]
            if hits and not (but is None and all((f'{m}.{n}', 'sched.field', h[0][6:-1]) in sites for h in hits)):
                why.append(f'(d) {m}.{n}: {what}')
    return why, len(found)


def row(root):
    why, n = evaluate(RP['tree'](root))
    print('FAIL SHARED-WORDS-STATIC: ' + '; '.join(why) if why else
          f'PASS SHARED-WORDS-STATIC: every word a call answered before the lock shares with another processor is atomic on both '
          f'sides ({len(ATOMIC)} accessors); its other {n} loads are of words no store can meet, each with its reason')
    return 1 if why else 0


# --- the self-test: a synthetic tree, green, and each clause seen red on it ----------------------------------------------
FAST, SCHED, TREE, JDUE, PCPU = (f'kernel/{m}/{m}.lu' for m in ('fastcall', 'sched', 'tree', 'jdue', 'percpu'))
GOOD = {
    FAST: '''fn word(f: u64, i: u64) -> u64 {
    // read_volatile( in a comment is no load
    unsafe { ((f + i * 8) as *u64).read_volatile() }
}
pub fn answer(f: u64) -> u64 {
    let n = word(f, 3)
    sched.refusal(n) | tree.kind(n) | jdue.get()
}
''', SCHED: '''var made: u64 = 0
fn field(s: u64, off: int) -> u64 {
    unsafe { ((pax_threads as u64 + s) as *u64).read_volatile() }
}
fn duty(s: u64, off: int) -> u64 {
    unsafe { ((pax_threads as u64 + s) as *u64).atomic_load(Order.seq_cst) }
}
fn store_field(s: u64, off: int, v: u64) {
    unsafe { ((pax_threads as u64 + s) as *u64).atomic_store(v, Order.release) }
}
pub fn refusal(c: u64) -> u64 {
    if unsafe { made } == 0 || percpu.poked(c) != 0 { return 1 }
    duty(field(c, offset_of(Thread, lead)), offset_of(Thread, pend))
}
pub fn locked(c: u64) -> u64 {
    field(c, offset_of(Thread, state))
}
''', TREE: '''fn ig(i: u64, w: u64) -> u64 {
    unsafe { ((i + w * 8) as *u64).read_volatile() }
}
fn ig_now(i: u64, w: u64) -> u64 {
    unsafe { ((i + w * 8) as *u64).atomic_load(Order.acquire) }
}
pub fn kind(i: u64) -> u64 {
    ig_now(i, I_MODE)
}
fn set_mode(i: u64) {
    ip_now(i, I_MODE, 0)
}
''', JDUE: '''pub fn get() -> u64 {
    unsafe { pax_journal_due.atomic_load(Order.relaxed) }
}
''', PCPU: '''pub fn poked(rec: u64) -> u64 {
    unsafe { ((rec + POKED) as *u64).atomic_load(Order.relaxed) }
}
'''}
GSITES = {('fastcall.answer', 'fastcall.word', 'f, 3'): ('own', 'x'),
          ('sched.refusal', 'sched.field', 'c, offset_of(Thread, lead)'): ('barred', 'x')}
GVARS = {('sched.refusal', 'made'): 'x'}
GATOMIC = {k: ATOMIC[k] for k in ('sched.duty', 'sched.store_field', 'jdue.get', 'percpu.poked')} | {'tree.kind': (r'\big_now\(i, I_MODE\)', 'a mode')}


def selftest():
    cases = [
        ('green', [], {}, []),
        ('a mode loaded volatile', [(TREE, '    ig_now(i, I_MODE)', '    ig(i, I_MODE)')], {}, ['(a) tree.kind loads tree.ig(i, I_MODE)', '(c) tree.kind: a mode is not']),
        ('a second volatile load', [(FAST, '    let n = word(f, 3)\n', '    let n = word(f, 3) + word(f, 4)\n')], {}, ['(a) fastcall.answer loads fastcall.word(f, 4)']),
        ('a declared load gone', [(FAST, 'word(f, 3)\n', 'f\n')], {}, ['(a) stale: fastcall.answer']),
        ('a class that is none', [], {('fastcall.answer', 'fastcall.word', 'f, 3'): ('luck', 'x')}, ['no such class luck']),
        ('a duty by field', [(SCHED, '    duty(field(c, offset_of(Thread, lead)), offset_of(Thread, pend))', '    duty(field(c, offset_of(Thread, lead)), 0) | field(c, offset_of(Thread, pend))')],
         {}, ['(a) sched.refusal loads sched.field(c, offset_of(Thread, pend))', '(d) sched.refusal: a return duty loaded by field']),
        ('a duty only acquired', [(SCHED, 'atomic_load(Order.seq_cst)', 'atomic_load(Order.acquire)')], {}, ['(c) sched.duty: a return duty is not']),
        ('a duty stored volatile', [(SCHED, '.atomic_store(v, Order.release)', '.write_volatile(v)')], {}, ['(c) sched.store_field: a return duty is not', '(d) sched.store_field: a thread\'s word stored volatile']),
        ('a duty stored relaxed', [(SCHED, 'atomic_store(v, Order.release)', 'atomic_store(v, Order.relaxed)')], {}, ['(c) sched.store_field: a return duty is not']),
        ('the veto a module variable', [(JDUE, 'pub fn get', 'var due: u64 = 0\npub fn get'), (JDUE, 'pax_journal_due.atomic_load(Order.relaxed)', 'due')], {},
         ['(b) jdue.get reads the module variable due', '(c) jdue.get: the journal\'s veto is not']),
        ('a declared variable gone', [(SCHED, 'unsafe { made } == 0 || ', '')], {}, ['(b) stale: sched.refusal reads no made']),
        ('the poke read past its accessor', [(SCHED, 'percpu.poked(c)', 'percpu.take(c + percpu.POKED)')], {}, ['(d) sched.refusal: POKED named']),
        ('a mode stored by ip', [(TREE, '    ip_now(i, I_MODE, 0)', '    ip(i, I_MODE, 0)')], {}, ['(d) tree.set_mode: an inode\'s mode']),
        ('no answer', [(FAST, 'pub fn answer', 'pub fn other')], {}, ['no kernel/fastcall answer']),
    ]
    bad = 0
    for name, edits, more, want in cases:
        files = dict(GOOD)
        for path, old, new in edits:
            assert files[path].count(old) == 1, (name, old)
            files[path] = files[path].replace(old, new)
        why, _n = evaluate(files, {**GSITES, **more}, {'none.none'}, GVARS, GATOMIC)
        if len(why) != len(want) or not all(any(w in x for x in why) for w in want):
            bad += 1
            print(f'FAIL SHARED-WORDS-STATIC-SELFTEST {name}: got {"; ".join(why) or "green"}, want {"; ".join(want) or "green"}')
    print(f'{"FAIL" if bad else "PASS"} SHARED-WORDS-STATIC-SELFTEST: {len(cases) - bad} of {len(cases)} cases')
    return 1 if bad else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(selftest() if sys.argv[1] == '--selftest' else row(sys.argv[1]))
