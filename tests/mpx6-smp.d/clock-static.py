#!/usr/bin/env python3
"""CLOCK-FAST-STATIC: the clock answer, kernel/fastcall's dispatch answering clock_gettime (228), time (201) and
gettimeofday (96) before the kernel lock. Six clauses, read from the source:
  (a) the dispatch answers the three calls: kernel/fastcall holds SYS_CLOCK_GETTIME 228, SYS_TIME 201 and
      SYS_GETTIMEOFDAY 96, and its `pick` names each.
  (b) one value for both paths: kernel/user's `clock_ns` is the clocks' value; user's clock_gettime, time and
      gettimeofday each call it, kernel/fastcall calls `user.clock_ns` and names no `timer.`, `U_EPOCH` or
      `pax_syscall_state` itself, and outside kernel/user's clock_ns, wall_ns and the two deadlines (sleep_until's, and
      serve's for a futex wait on the wall clock) nothing calls now_ns or wall_ns.
  (c) the value's two words: the functions clock_ns reaches in kernel/user call no other module's function but
      timer.ticks and read no syscall-state word but U_EPOCH; the only writes of U_EPOCH in kernel/ (a
      `put_state(U_EPOCH` or a store at pax_syscall_state + 48) are in user.start, before the first program.
  (d) the tick word: in kernel/ only timer's set_count stores pax_tick_count, and only timer.start and timer.tick
      call set_count.
  (e) the answer stores only after its commit: nothing kernel/fastcall's `compute` reaches, in any module, stores
      (write_volatile, an atomic store, exchange, add or compare-and-swap, a copy, zero or fill routine of boot/,
      percpu.put, put_state, set_entry) or counts (fastcall's `count`), but for percpu.fence, the wake answer's full
      fence, and fastcall's `read_copy`, a read's bytes to its caller's buffer: called by `read` alone, once, to
      addresses `target` alone gave. The walk ends at panic.fail, which does not return.
  (f) one length of a tick (pax#1193): kernel/timer's PERIOD_NS, the period its count follows kernel/clock in. A
      constant elsewhere in kernel/ that says a tick's length (NS_PER_TICK, or any that a tick count is multiplied by)
      has that value, and a bare number divides it (a tick is 10 ms, or 2,500 times 4 us): another one makes every clock run fast or slow by the difference.
  clock-static.py ROOT        the row for a checkout (exit 1 when red)
  clock-static.py --selftest  each clause red and green on synthetic trees
No other kernel's source is read; the rules are this project's own (kernel/fastcall's header)."""
import pathlib
import re
import runpy
import shutil
import sys
import tempfile

CENSUS = runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
functions = CENSUS['functions']
CALL = re.compile(r'(?<![\w.])(?:(\w+)\.)?(\w+)\(')
STORE = re.compile(r'\.write_volatile\(|\.atomic_(?:store|swap|exchange|add|sub|cas|or|and|xor)\w*\(|(?<![\w.])percpu\.put\(|'
                   r'(?<![\w.])(?:put_state|set_entry|pax_\w+_(?:copy|zero|fill))\(')
NUMS = {'SYS_CLOCK_GETTIME': 228, 'SYS_TIME': 201, 'SYS_GETTIMEOFDAY': 96}


def body(fns, key):
    return '\n'.join(c for _n, c in fns[key][2][1:]) if key in fns else ''


def head_and_body(fns, key):
    return '\n'.join(c for _n, c in fns[key][2]) if key in fns else ''


def reach(fns, start, mods):
    """Every function of `mods` reached from `start` through calls (a bare call is its own module's)."""
    seen, todo = set(), [start]
    while todo:
        k = todo.pop()
        if k in seen or k not in fns or k[0] not in mods or k == ('panic', 'fail'):
            continue
        seen.add(k)
        for m in CALL.finditer(body(fns, k)):
            todo.append((m[1] or k[0], m[2]))
    return seen


def source(root, rel):
    p = pathlib.Path(root, rel)
    return p.read_text(errors='replace') if p.exists() else ''


def clause_a(root, fns):
    why = []
    text = source(root, 'kernel/fastcall/fastcall.lu')
    for name, n in NUMS.items():
        if not re.search(rf'^\s*const {name}: u64 = {n}\b', text, re.M):
            why.append(f'(a) no {name} {n} in kernel/fastcall')
        elif not re.search(rf'\b{name}\b', body(fns, ('fastcall', 'pick'))):
            why.append(f'(a) fastcall.pick does not name {name}')
    return why


def clause_b(fns):
    why = []
    if ('user', 'clock_ns') not in fns:
        return ['(b) no user.clock_ns: the clocks\' value is computed in kernel/user\'s handlers alone']
    for h in ('clock_gettime', 'time', 'gettimeofday'):
        if not re.search(r'(?<![\w.])clock_ns\(', body(fns, ('user', h))):
            why.append(f'(b) user.{h} does not take its value from clock_ns')
    fast = [k for k in fns if k[0] == 'fastcall']
    if not any(re.search(r'(?<![\w.])user\.clock_ns\(', body(fns, k)) for k in fast):
        why.append('(b) kernel/fastcall does not call user.clock_ns')
    for k in sorted(fast):
        b = body(fns, k)
        for word in ('timer.', 'U_EPOCH', 'pax_syscall_state'):
            if word in b:
                why.append(f'(b) fastcall.{k[1]} reads the clock itself ({word})')
    # the deadlines are not answers: a sleep's (sleep_until) and a futex wait's on the wall clock (serve passes
    # wall_ns to futex.call)
    allowed = {('user', 'clock_ns'), ('user', 'wall_ns'), ('user', 'sleep_until'), ('user', 'serve')}
    for k in sorted(fns):
        if k in allowed or not fns[k][0].startswith('kernel/'):
            continue
        for m in CALL.finditer(body(fns, k)):
            mod = m[1] or k[0]
            if mod == 'user' and m[2] in ('now_ns', 'wall_ns'):
                why.append(f'(b) {k[0]}.{k[1]} calls {m[2]} outside clock_ns')
    return why


def clause_c(root, fns):
    why = []
    if ('user', 'clock_ns') in fns:
        for k in sorted(reach(fns, ('user', 'clock_ns'), {'user'})):
            b = body(fns, k)
            for m in CALL.finditer(b):
                if m[1] and m[1] != 'user' and (m[1], m[2]) != ('timer', 'ticks'):
                    why.append(f'(c) user.{k[1]} (reached from clock_ns) calls {m[1]}.{m[2]}')
            for m in re.finditer(r'(?<![\w.])state\((\w+)\)', b):
                if m[1] != 'U_EPOCH':
                    why.append(f'(c) user.{k[1]} (reached from clock_ns) reads state({m[1]})')
    for k in sorted(fns):
        rel = fns[k][0]
        if not rel.startswith('kernel/'):
            continue
        b = body(fns, k)
        epoch = re.search(r'(?<![\w.])put_state\(U_EPOCH\b', b) or \
            re.search(r'pax_syscall_state as u64 \+ 48\)[^\n]*write_volatile', b)
        if epoch and k != ('user', 'start'):
            why.append(f'(c) {k[0]}.{k[1]} writes U_EPOCH ({rel})')
    return why


def clause_d(fns):
    why = []
    for k in sorted(fns):
        if not fns[k][0].startswith('kernel/'):
            continue
        b = body(fns, k)
        if re.search(r'pax_tick_count[^\n]*\.(?:write_volatile|atomic_(?!load\b)\w+)\(', b) and k != ('timer', 'set_count'):
            why.append(f'(d) {k[0]}.{k[1]} stores pax_tick_count')
        if k[0] == 'timer' and re.search(r'(?<![\w.])set_count\(', b) and k[1] not in ('start', 'tick', 'set_count'):
            why.append(f'(d) timer.{k[1]} calls set_count')
        if k[0] != 'timer' and re.search(r'(?<![\w.])timer\.set_count\(', b):
            why.append(f'(d) {k[0]}.{k[1]} calls timer.set_count')
    return why


def clause_e(fns):
    why = []
    if ('fastcall', 'compute') not in fns:
        return ['(e) no fastcall.compute']
    copy = ('fastcall', 'read_copy')
    if copy in fns:
        for k in sorted(fns):
            n = len(re.findall(r'(?<![\w])read_copy\(', body(fns, k)))
            if n and (k != ('fastcall', 'read') or n != 1):
                why.append(f'(e) {k[0]}.{k[1]} calls fastcall.read_copy, which fastcall.read alone may, once')
        read = body(fns, ('fastcall', 'read'))
        to = re.search(r'(?<![\w])read_copy\((\w+), \w+, (\w+),', read)
        for d in to.groups() if to else ():
            for m in re.finditer(rf'(?<![\w]){d}(?:: u64)? = (?!=)([^\n]*)', read):
                if not re.match(r'(?:0|target\(pml4, .*\))$', m[1]):
                    why.append(f'(e) fastcall.read gives read_copy a destination not from target ({d} = {m[1]})')
        if not to:
            why.append('(e) fastcall.read does not name its two destinations to read_copy')
    for k in sorted(reach(fns, ('fastcall', 'compute'), {k[0] for k in fns})):
        if k == copy:
            continue
        b = body(fns, k)
        if k == ('percpu', 'fence'):
            # The walk reaches the definition. Ignore only this zero-add, not other stores in the function.
            b = b.replace('((mine() + FENCE_WORD) as *u64).atomic_add(0, Order.seq_cst)', '', 1)
        m = STORE.search(b) or (re.search(r'(?<![\w.])count\(', b) if k[0] == 'fastcall' else None)
        if m:
            why.append(f'(e) {k[0]}.{k[1]}, reached from fastcall.compute, stores before the commit ({m[0].strip(".(")})')
    return why


CONST = re.compile(r'^(?:pub )?const (\w+): u64 = (\d+)\b', re.M)
TIMES = re.compile(r'(?<![\w.])(?:timer\.)?ticks\(\) \* (?:(\w+)\.)?(\w+)')


def clause_f(root):
    why = []
    period = dict(CONST.findall(source(root, 'kernel/timer/timer.lu'))).get('PERIOD_NS')
    if period is None:
        return ['(f) no PERIOD_NS in kernel/timer']
    for p in sorted(pathlib.Path(root, 'kernel').glob('*/*.lu')):
        mod, text = p.stem, p.read_text(errors='replace')
        code = re.sub(r'//.*', '', text)
        have = dict(CONST.findall(code))
        names = {n for n in have if n in ('NS_PER_TICK', 'MONO_NS')}
        for m in TIMES.finditer(code):
            if (m[1] or mod, m[2]) == ('timer', 'PERIOD_NS'):
                continue
            if m[1] is None and m[2].isdigit() and int(period) % int(m[2]) == 0:
                continue  # whole units of another size: xhci's milliseconds, tcp's 4 us
            if m[1] is None and m[2] in have:
                names.add(m[2])
            else:
                why.append(f'(f) {mod} multiplies the tick count by {m[0].split("* ")[1]}, not by timer.PERIOD_NS')
        why += [f'(f) {mod}.{n} is {have[n]} ns, the tick {period}' for n in sorted(names) if have[n] != period]
    return why


def evaluate(root):
    fns = functions(root)
    return clause_a(root, fns) + clause_b(fns) + clause_c(root, fns) + clause_d(fns) + clause_e(fns) + clause_f(root)


def rows(root):
    why = evaluate(root)
    if why:
        print('FAIL CLOCK-FAST-STATIC: ' + '; '.join(why))
        return 1
    print('PASS CLOCK-FAST-STATIC: (a) kernel/fastcall answers clock_gettime, time and gettimeofday; (b) both paths take '
          'the value from user.clock_ns; (c) it reads the tick count and U_EPOCH alone, and U_EPOCH is written by '
          'user.start alone; (d) the tick count is stored by timer\'s tick and start alone; (e) nothing the compute '
          'reaches stores before the commit; (f) a tick has one length, timer.PERIOD_NS')
    return 0


# --- the self-test: a synthetic tree each clause sees red, and the green one --------------------------------------------
GOOD = {
    'kernel/fastcall/fastcall.lu': '''use paging
use percpu
use user
const SYS_FUTEX: u64 = 202
const SYS_CLOCK_GETTIME: u64 = 228
const SYS_TIME: u64 = 201
const SYS_GETTIMEOFDAY: u64 = 96
fn count(off: u64) {
    percpu.put(percpu.mine(), off, 1)
}
fn pick(nr: u64, a0: u64, f: u64) -> u64 {
    if nr == SYS_CLOCK_GETTIME || nr == SYS_TIME || nr == SYS_GETTIMEOFDAY {
        return 2
    }
    if nr != SYS_FUTEX {
        return 0
    }
    1
}
fn target(pml4: u64, va: u64, len: u64) -> u64 {
    let e = paging.user_leaf(pml4, va)
    if e == 0 { return 0 }
    paging.leaf_kva(e, va)
}
fn compute(which: u64, f: u64) -> (u64, u64, u64, u64, u64) {
    if which == 1 {
        percpu.fence()
        return (0, 0, 0, 0, 0)
    }
    let d = target(paging.live(), f, 16)
    (0, 0, d, 0, user.clock_ns(f))
}
fn store(kva: u64, v: u64) {
    unsafe { (kva as *u64).write_volatile(v) }
}
fn after_commit(which: u64, d1: u64, d2: u64, ns: u64) {
    store(d1, ns)
    count(8)
}
''',
    'kernel/user/user.lu': '''use timer
const U_EPOCH: u64 = 6
fn state(i: u64) -> u64 {
    unsafe { ((pax_syscall_state as u64 + i * 8) as *u64).read_volatile() }
}
fn put_state(i: u64, v: u64) {
    unsafe { ((pax_syscall_state as u64 + i * 8) as *u64).write_volatile(v) }
}
pub fn start() {
    put_state(U_EPOCH, 5)
}
fn now_ns() -> u64 {
    timer.ticks() * timer.PERIOD_NS
}
fn wall_ns() -> u64 {
    state(U_EPOCH) * 1000 + now_ns()
}
fn is_wall(clk: u64) -> bool {
    clk == 0
}
pub fn clock_ns(clk: u64) -> u64 {
    if is_wall(clk) { wall_ns() } else { now_ns() }
}
fn clock_gettime(clk: u64, tp: u64) -> u64 {
    let ns = clock_ns(clk)
    0
}
fn time(tloc: u64) -> u64 {
    clock_ns(0)
}
fn gettimeofday(tv: u64, tz: u64) -> u64 {
    let ns = clock_ns(0)
    0
}
fn sleep_until(req: u64) -> u64 {
    now_ns() + wall_ns()
}
''',
    'kernel/timer/timer.lu': '''pub const PERIOD_NS: u64 = 10000000
fn count() -> u64 {
    unsafe { pax_tick_count.read_volatile() }
}
fn set_count(v: u64) {
    unsafe { pax_tick_count.write_volatile(v) }
}
pub fn start() {
    set_count(0)
}
pub fn tick() {
    set_count(count() + 1)
}
pub fn ticks() -> u64 {
    count()
}
''',
    'kernel/paging/paging.lu': '''fn entry(t: u64, i: u64) -> u64 {
    unsafe { ((t + i * 8) as *u64).read_volatile() }
}
fn set_entry(t: u64, i: u64, v: u64) {
    unsafe { ((t + i * 8) as *u64).write_volatile(v) }
}
pub fn user_leaf(pml4: u64, va: u64) -> u64 {
    entry(pml4, 0)
}
pub fn leaf_kva(e: u64, va: u64) -> u64 {
    e + va
}
pub fn live() -> u64 {
    0
}
''',
    'kernel/kmsg/kmsg.lu': '''const NS_PER_TICK: u64 = 10000000 // timer.PERIOD_NS
fn stamp() -> u64 {
    unsafe { pax_tick_count.read_volatile() }
}
''',
}


def tree(edits):
    files = dict(GOOD)
    for path, (old, new) in edits.items():
        if old is None:
            files[path] = new
        else:
            assert old in files[path], (path, old)
            files[path] = files[path].replace(old, new, 1)
    d = tempfile.mkdtemp(prefix='clock-static-')
    for rel, text in files.items():
        p = pathlib.Path(d, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return d


READ = '''fn read(f: u64) -> u64 {
    let pml4 = paging.live()
    let d1 = target(pml4, f, 16)
    var d2: u64 = 0
    if f != 0 {
        d2 = target(pml4, f + 16, 16)
    }
    read_copy(d1, 16, d2, f, f, 16)
    16
}
fn read_copy(d1: u64, room: u64, d2: u64, s1: u64, s2: u64, k: u64) {
    unsafe { pax_tree_copy(d1, s1, k) }
}
fn compute('''


def selftest():
    F, U, T, P = 'kernel/fastcall/fastcall.lu', 'kernel/user/user.lu', 'kernel/timer/timer.lu', 'kernel/paging/paging.lu'
    cases = [
        ('green', {}, []),
        ('no clock constant (the parent)', {F: ('const SYS_TIME: u64 = 201\n', '')}, ['(a) no SYS_TIME 201']),
        ('pick misses a call', {F: ('|| nr == SYS_GETTIMEOFDAY ', '')}, ['(a) fastcall.pick does not name SYS_GETTIMEOFDAY']),
        ('no value function (the parent)', {U: ('pub fn clock_ns(clk: u64) -> u64 {\n    if is_wall(clk) { wall_ns() } else { now_ns() }\n}\n', ''),
                                            F: ('user.clock_ns(f)', '0')},
         ['(b) no user.clock_ns']),
        ('a handler with its own value', {U: ('fn time(tloc: u64) -> u64 {\n    clock_ns(0)', 'fn time(tloc: u64) -> u64 {\n    wall_ns()')},
         ['(b) user.time does not take its value from clock_ns', '(b) user.time calls wall_ns outside clock_ns']),
        ('the fast path reads the tick itself', {F: ('user.clock_ns(f)', 'timer.ticks() * timer.PERIOD_NS')},
         ['(b) kernel/fastcall does not call user.clock_ns', '(b) fastcall.compute reads the clock itself (timer.)']),
        ('the value reads a processor\'s own count', {U: ('    timer.ticks() * timer.PERIOD_NS', '    percpu.get(percpu.mine(), 9) * 10')},
         ['(c) user.now_ns (reached from clock_ns) calls percpu.get', '(c) user.now_ns (reached from clock_ns) calls percpu.mine']),
        ('the value reads another state word', {U: ('    state(U_EPOCH) * 1000', '    state(7) * 1000')},
         ['(c) user.wall_ns (reached from clock_ns) reads state(7)']),
        ('a second epoch writer', {U: ('fn sleep_until(req: u64) -> u64 {\n', 'fn sleep_until(req: u64) -> u64 {\n    put_state(U_EPOCH, req)\n')},
         ['(c) user.sleep_until writes U_EPOCH']),
        ('a raw epoch store', {'kernel/tree/tree.lu': (None, 'fn set_epoch(v: u64) {\n    unsafe { ((pax_syscall_state as u64 + 48) as *u64).write_volatile(v) }\n}\n')},
         ['(c) tree.set_epoch writes U_EPOCH']),
        ('a second tick writer', {'kernel/kmsg/kmsg.lu': ('pax_tick_count.read_volatile()', 'pax_tick_count.write_volatile(0)')},
         ['(d) kmsg.stamp stores pax_tick_count']),
        ('a second tick writer, atomic', {'kernel/kmsg/kmsg.lu': ('pax_tick_count.read_volatile()', 'pax_tick_count.atomic_add(1, Order.relaxed)')},
         ['(d) kmsg.stamp stores pax_tick_count']),
        ('an atomic load is no store', {'kernel/kmsg/kmsg.lu': ('pax_tick_count.read_volatile()', 'pax_tick_count.atomic_load(Order.relaxed)')}, []),
        ('set_count called elsewhere', {T: ('pub fn ticks() -> u64 {\n    count()', 'pub fn ticks() -> u64 {\n    set_count(1)\n    count()')},
         ['(d) timer.ticks calls set_count', '(e) timer.set_count, reached from fastcall.compute, stores before the commit']),
        ('the old timer\'s tick for a clock', {U: ('timer.ticks() * timer.PERIOD_NS', 'timer.ticks() * NS_PER_TICK'),
                                               'kernel/tree/tree.lu': (None, 'const NS_PER_TICK: u64 = 10000151 // the PIT\'s\n')},
         ['(f) user multiplies the tick count by NS_PER_TICK', '(f) tree.NS_PER_TICK is 10000151 ns, the tick 10000000']),
        ('a tick length under another name', {T: ('pub fn ticks()', 'const MONO: u64 = 10000151\npub fn mono_ns() -> u64 {\n    ticks() * MONO\n}\npub fn ticks()')},
         ['(f) timer.MONO is 10000151 ns, the tick 10000000']),
        ('a tick in milliseconds', {T: ('pub fn ticks()', 'pub fn ms() -> u64 {\n    ticks() * 10\n}\npub fn ticks()')}, []),
        ('a tick of eleven milliseconds', {T: ('pub fn ticks()', 'pub fn ms() -> u64 {\n    ticks() * 11\n}\npub fn ticks()')},
         ['(f) timer multiplies the tick count by 11']),
        ('kmsg\'s own constant moves', {'kernel/kmsg/kmsg.lu': ('10000000', '10000001')}, ['(f) kmsg.NS_PER_TICK is 10000001 ns']),
        ('no period in the timer', {T: ('pub const PERIOD_NS: u64 = 10000000\n', '')}, ['(f) no PERIOD_NS in kernel/timer']),
        ('a store before the commit', {F: ('    let d = target(paging.live(), f, 16)\n', '    let d = target(paging.live(), f, 16)\n    store(d, 1)\n')},
         ['(e) fastcall.store, reached from fastcall.compute, stores before the commit']),
        ('a copy routine before the commit', {F: ('    let d = target(paging.live(), f, 16)\n', '    let d = target(paging.live(), f, 16)\n    unsafe { pax_tree_copy(d, f, 16) }\n')},
         ['(e) fastcall.compute, reached from fastcall.compute, stores before the commit']),
        ('a store in a module the compute has not used before', {F: ('    let d = target(paging.live(), f, 16)\n', '    let d = target(paging.live(), f, 16)\n    tree.mark(d)\n'),
                                                               'kernel/tree/tree.lu': (None, 'pub fn mark(a: u64) {\n    unsafe { (a as *u64).write_volatile(1) }\n}\n')},
         ['(e) tree.mark, reached from fastcall.compute, stores before the commit']),
        ('a read copies to its buffer', {F: ('fn compute(', READ), 'kernel/log/log.lu': (None, 'pub fn put() {\n}\n')}, []),
        ('a read copies to another place', {F: ('fn compute(', READ.replace('d2 = target(pml4, f + 16, 16)', 'd2 = f'))},
         ['(e) fastcall.read gives read_copy a destination not from target (d2 = f)']),
        ('the copy called from elsewhere', {F: ('fn compute(', READ.replace('fn compute(', 'fn other(f: u64) {\n    read_copy(f, 1, f, f, f, 1)\n}\nfn compute('))},
         ['(e) fastcall.other calls fastcall.read_copy']),
        ('a store past a panic', {F: ('    let d = target(paging.live(), f, 16)\n', '    let d = target(paging.live(), f, 16)\n    panic.fail(d)\n'),
                                  'kernel/panic/panic.lu': (None, 'pub fn fail(a: u64) {\n    unsafe { (a as *u64).write_volatile(1) }\n}\n')}, []),
        ('the full fence', {'kernel/percpu/percpu.lu': (None, 'pub fn fence() {\n    let _o = unsafe { ((mine() + FENCE_WORD) as *u64).atomic_add(0, Order.seq_cst) }\n}\n')}, []),
        ('a counter instead of a fence', {'kernel/percpu/percpu.lu': (None, 'pub fn fence() {\n    let _o = unsafe { ((mine() + FENCE_WORD) as *u64).atomic_add(1, Order.seq_cst) }\n}\n')},
         ['(e) percpu.fence, reached from fastcall.compute, stores before the commit']),
        ('a second write beside the fence', {'kernel/percpu/percpu.lu': (None, 'pub fn fence() {\n    let _o = unsafe { ((mine() + FENCE_WORD) as *u64).atomic_add(0, Order.seq_cst) }\n    unsafe { (mine() as *u64).write_volatile(1) }\n}\n')},
         ['(e) percpu.fence, reached from fastcall.compute, stores before the commit']),
        ('a count before the commit', {F: ('        percpu.fence()\n', '        percpu.fence()\n        count(8)\n')},
         ['(e) fastcall.compute, reached from fastcall.compute, stores before the commit',
          '(e) fastcall.count, reached from fastcall.compute, stores before the commit']),
        ('the walk writes an entry', {P: ('    entry(pml4, 0)', '    set_entry(pml4, 0, 1)\n    entry(pml4, 0)')},
         ['(e) paging.user_leaf, reached from fastcall.compute, stores before the commit',
          '(e) paging.set_entry, reached from fastcall.compute, stores before the commit']),
    ]
    bad = []
    for name, edits, want in cases:
        d = tree(edits)
        try:
            got = evaluate(d)
        finally:
            shutil.rmtree(d)
        missing = [w for w in want if not any(g.startswith(w) for g in got)]
        extra = [g for g in got if not any(g.startswith(w) for w in want)]
        if missing or extra or bool(got) != bool(want):
            bad.append(f'{name}: missing {missing} extra {extra}')
    if bad:
        print('FAIL CLOCK-STATIC-SELFTEST: ' + ' | '.join(bad))
        return 1
    print(f'PASS CLOCK-STATIC-SELFTEST: {len(cases)} of {len(cases)} cases as expected')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) == 2:
        sys.exit(rows(sys.argv[1]))
    sys.exit(__doc__)
