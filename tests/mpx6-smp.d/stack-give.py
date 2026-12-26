#!/usr/bin/env python3
"""STACK-GIVE-STATIC (pax#1109): the kernel lock is never given back while its holder stands on another thread's stack, from
source alone. After a switch (kernel/sched's `run_next`) a processor runs on the outgoing thread's stack until boot/isr.S
loads the incoming one's; another processor may resume that thread, or free its stack, as soon as the lock is free.
  (a) kernel/klock's `stray_stack` is the test this row knows, and its window is kernel/sched's stacks: STACKS, SPAN, SLOTS;
      the test kernel's own copy (lockled.lu: STACKS, SPAN, STACK_SLOTS), which STACK-GIVE counts by, is the same
  (b) `release` is called by `give_for_call`, `leave`, `pax_klock_resumed` (boot/isr.S calls it on the frame it resumes) and
      `halt_given_back` (the machine's end) alone; the first two call `own_stack_only` before they give anything
  (c) what runs after a switch (kernel/signal's `on_return`, kernel/sched's `run_next`, kernel/user's `hand_back`, and all
      that kernel/user calls after `serve`, which may have switched) reaches a give by one way alone: `on_return`'s own call of
      kernel/sched's `mm_gate`, made only when `stray_stack` has just said no
  (d) each call of `run_next` is the last thing its function does: the frame goes back at once
  (e) this row read every function there is: one it cannot read could hide a give
  (f) the test kernel counts every give for a wait: ledger.patch puts `ledger_gave_call` on the line before each
      `give_for_call`, so STACK-GIVE cannot miss one added later
  (g) `stray_stack` is asked by `own_stack_only` and `on_return` alone: the gate, which most system calls pass, does not
      pay for a question only a delivery needs
Calls are followed by name (`module.function(` and `function(`), and `pax_call5`'s by the function it names. No other call
through an address is seen, nor what a caller between `run_next` and `on_return` does with the frame it was given.
Usage: stack-give.py ROOT | --selftest"""
import pathlib
import re
import sys

KLOCK, SCHED, LOCKLED = 'kernel/klock/klock.lu', 'kernel/sched/sched.lu', 'tests/mpx6-smp.d/lockled.lu'
LEDGER = 'tests/mpx6-smp.d/ledger.patch'
AFTER = (('signal', 'on_return'), ('sched', 'run_next'), ('user', 'hand_back'))
GIVES = (('klock', 'give_for_call'), ('klock', 'leave'), ('klock', 'halt_given_back'))
RELEASERS = {'give_for_call', 'leave', 'pax_klock_resumed', 'halt_given_back'}
STRAY = ('pub fn stray_stack() -> bool { let sp = unsafe { pax_rsp() } sp >= STACKS && sp - STACKS < SLOTS * SPAN && '
         '(sp - STACKS) / SPAN != percpu.current() }')
GUARDED = 'if !klock.stray_stack() && sched.mm_gate() {'
ASKERS = [('klock', 'own_stack_only'), ('signal', 'on_return')]
FN = re.compile(r'^(?:pub |export )*fn (\w+)\(', re.M)
ANY = re.compile(r'^[ \t]*(?:pub |export )*fn \w+\(', re.M)
QUIET = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])\'|//[^\n]*')
FIVE = re.compile(r'\bpax_call5\((?:(\w+) as u64)?')
CALL = re.compile(r'(?:\b(\w+)\.)?\b(\w+)\(')


def plain(text):
    """The source with its comments gone and its strings empty: a brace left is a block's."""
    return QUIET.sub(lambda m: '' if m[0][0] == '/' else '""', text)


def functions(files):
    """{(module, name): body}, comments, strings and spacing gone; a body ends where its first brace closes."""
    out = {}
    for path, text in files.items():
        mod, text = path.split('/')[-1][:-3], plain(text)
        for m in FN.finditer(text):
            end, depth = text.find('{', m.end()), 0
            while 0 <= end < len(text):
                depth += (text[end] == '{') - (text[end] == '}')
                end += 1
                if depth == 0:
                    out[mod, m[1]] = re.sub(r'\s+', ' ', text[m.start():end])
                    break
    return out


def called(fns, f, text):
    """The functions named by the calls in `text`, a part of `f`'s body; and the `pax_call5`s whose target is not a known one."""
    out = [((m[1] or f[0]), m[2]) for m in CALL.finditer(text)]
    lost = 0
    for m in FIVE.finditer(text):
        to = [k for k in fns if k[1] == m[1]]
        out += to
        lost += len(to) != 1
    return [c for c in out if c in fns], lost


def reached(fns, start):
    """{function: its caller} for everything called from `start`, by name."""
    seen, todo = {start: None}, [start]
    for f in todo:
        for c in called(fns, f, fns[f])[0]:
            if c not in seen:
                seen[c] = f
                todo.append(c)
    return seen


def const(text, name):
    m = re.search(rf'^(?:pub )?const {name}: u64 = (\w+)', text, re.M)
    return int(m[1], 0) if m else None


def judge(files):
    fns, why = functions({p: t for p, t in files.items() if p.startswith('kernel/')}), []
    klock, sched = files.get(KLOCK, ''), files.get(SCHED, '')
    asked = [k for k, b in sorted(fns.items()) if k[1] != 'stray_stack' and re.search(r'\bstray_stack\(', b)]
    if asked != ASKERS:
        why.append('(g) stray_stack is asked by ' + ', '.join('.'.join(k) for k in asked) + '; wanted: ' + ', '.join('.'.join(k) for k in ASKERS))
    if ('signal', 'on_return') in fns:  # the one way that may give: its call is taken out of the walk
        fns['signal', 'on_return'] = fns['signal', 'on_return'].replace(GUARDED, 'if false {')
    if fns.get(('klock', 'stray_stack')) != STRAY:
        why.append('(a) klock.stray_stack is ' + ('absent' if ('klock', 'stray_stack') not in fns else 'not the test this row knows'))
    for n in ('STACKS', 'SPAN', 'SLOTS'):
        a, b = const(klock, n), const(sched, n)
        if a is None or a != b:
            why.append(f'(a) {n} is {a} in klock and {b} in sched')
        c = const(files.get(LOCKLED, ''), 'STACK_SLOTS' if n == 'SLOTS' else n)
        if c != b:
            why.append(f'(a) {n} is {c} in the test kernel\'s lockled and {b} in sched')
    got = {n for (m, n), b in fns.items() if m == 'klock' and n != 'release' and re.search(r'\brelease\(\)', b)}
    if got != RELEASERS:
        why.append(f'(b) release is called by {sorted(got)}, known: {sorted(RELEASERS)}')
    for n in ('give_for_call', 'leave'):
        b = fns.get(('klock', n), '')
        i, j = b.find('own_stack_only()'), b.find('put_depth(0)')
        if i < 0 or not i < j:
            why.append(f'(b) klock.{n} does not check its stack before it gives the lock')
    if not re.search(r'if stray_stack\(\) \{ panic\.fail\(', fns.get(('klock', 'own_stack_only'), '')):
        why.append('(b) klock.own_stack_only does not stop on a stray stack')
    after = list(AFTER)
    for k, b in sorted(fns.items()):
        if k[0] == 'user' and k[1] != 'serve' and re.search(r'\bserve\(', b):
            after += [c for c in called(fns, k, b[b.index('serve(') + 6:])[0] if c not in after]
    for start in after:
        if start not in fns:
            why.append(f'(c) no {".".join(start)}')
            continue
        seen = reached(fns, start)
        for g in GIVES:
            for f in sorted(k for k in seen if k != g and re.search(rf'\b{g[0]}\.{g[1]}\(', fns[k])):
                path = [f]
                while seen[path[-1]]:
                    path.append(seen[path[-1]])
                why.append('(c) after a switch the lock can be given on the old stack: ' + ' > '.join('.'.join(p) for p in reversed(path)))
    for k, b in sorted(fns.items()):
        if called(fns, k, b)[1]:
            why.append(f'(c) {".".join(k)} calls through an address this row cannot follow')
    for k, b in sorted(fns.items()):
        if k[0] == 'sched' and k[1] != 'run_next' and len(re.findall(r'\brun_next\(', b)) != len(re.findall(r'\brun_next\(\) \}', b)):
            why.append(f'(d) {".".join(k)} does something after run_next has switched')
    there = sum(len(ANY.findall(plain(x))) for p, x in files.items() if p.startswith('kernel/'))
    if there != len(fns):
        why.append(f'(e) {there} functions in the kernel, {len(fns)} read')
    gives = {}
    for p, x in files.items():
        n = len(re.findall(r'\bklock\.give_for_call\(', plain(x))) if p.startswith('kernel/') else 0
        if n:
            gives[p] = n
    counted, at = {}, None
    lines = files.get(LEDGER, '').split('\n')
    for i, line in enumerate(lines):
        if line.startswith('+++ b/'):
            at = line[6:]
        if re.match(r'\+\s*testwords\.ledger_gave_call\(\)$', line) and re.match(r'[ +]\s*klock\.give_for_call\(\)', lines[i + 1]):
            counted[at] = counted.get(at, 0) + 1
    for p in sorted(set(gives) | set(counted)):
        if gives.get(p, 0) != counted.get(p, 0):
            why.append(f'(f) {p}: {gives.get(p, 0)} gives for a wait, {counted.get(p, 0)} counted right before them in ledger.patch')
    return why


GOOD = {KLOCK: '''const STACKS: u64 = 0xffffd00000000000
const SPAN: u64 = 65536
const SLOTS: u64 = 1024
fn release() {
    turn()
}
pub fn stray_stack() -> bool {
    // # Safety: a read
    let sp = unsafe { pax_rsp() }
    sp >= STACKS && sp - STACKS < SLOTS * SPAN && (sp - STACKS) / SPAN != percpu.current()
}
fn own_stack_only() {
    if stray_stack() {
        panic.fail("x", 1)
    }
}
export fn pax_klock_resumed(v: u64) {
    release()
}
pub fn leave() {
    own_stack_only()
    put_depth(0)
    release()
}
pub fn give_for_call() {
    own_stack_only()
    put_depth(0)
    release()
}
pub fn halt_given_back() {
    release()
}
''', SCHED: '''const STACKS: u64 = 0xffffd00000000000 // slot 416
const SPAN: u64 = 65536
pub const SLOTS: u64 = 1024
pub fn mm_gate() -> bool {
    klock.give_for_call()
    true
}
pub fn mm_restart() {
    klock.give_for_call()
}
fn run_next() -> u64 {
    pick()
}
pub fn park(f: u64) -> u64 {
    if f == 0 { return run_next() }
    run_next()
}
pub fn syscall_ends(c: u64) { note(c) }
''', 'kernel/signal/signal.lu': '''fn die() {
    files.close_all()
}
pub fn on_return(f: u64) -> u64 {
    if !klock.stray_stack() && sched.mm_gate() {
        return f
    }
    die()
}
pub fn sigprocmask() {
    sched.mm_restart()
}
''', 'kernel/files/files.lu': '''pub fn close_all() {
    drop_one()
}
fn drop_one() {
    block.mark()
    usb_storage.live(1)
}
''', 'kernel/block/block.lu': '''pub fn mark() {
    pump()
}
pub fn gap() {
    klock.give_for_call()
}
''', 'kernel/user/user.lu': '''pub fn hand_back(h: u64) -> u64 {
    klock.leave_at_resume()
    h
}
fn serve(f: u64) -> u64 {
    klock.give_for_call()
    sched.park(f)
}
pub fn syscall(f: u64) -> u64 {
    let g = serve(f)
    sched.syscall_ends(1)
    g
}
''', 'kernel/usb_storage/usb_storage.lu': '''fn live(d: u64) -> bool {
    unsafe { pax_call5(pax_xhci_live as u64, d, 0, 0, 0, 0) } != 0
}
''', 'kernel/xhci/xhci.lu': '''export fn pax_xhci_live(d: u64) -> u64 { if d == 0 { 1 } else { 0 } }
export fn pax_xhci_other(d: u64) -> u64 {
    d
}
''', LEDGER: '''+++ b/kernel/block/block.lu
@@ -4,1 +4,2 @@
+    testwords.ledger_gave_call()
     klock.give_for_call()
+++ b/kernel/sched/sched.lu
@@ -7,1 +7,2 @@
+    testwords.ledger_gave_call()
     klock.give_for_call()
@@ -11,1 +12,2 @@
+    testwords.ledger_gave_call()
     klock.give_for_call()
+++ b/kernel/user/user.lu
@@ -6,1 +6,2 @@
+    testwords.ledger_gave_call()
     klock.give_for_call()
''', LOCKLED: '''const STACKS: u64 = 0xffffd00000000000
const SPAN: u64 = 65536
const STACK_SLOTS: u64 = 1024
'''}


def selftest():
    def edit(path, a, b):
        assert GOOD[path].count(a) >= 1, a
        return {**GOOD, path: GOOD[path].replace(a, b, 1)}
    sig, guarded = 'kernel/signal/signal.lu', '!klock.stray_stack() && sched.mm_gate()'
    cases = [('green', GOOD, ''), ('the gate as it was, nobody asks', edit(sig, guarded, 'sched.mm_gate()'), 'cg'),
             ('the question after the gate', edit(sig, guarded, 'sched.mm_gate() && !klock.stray_stack()'), 'c'),
             ('the question turned round', edit(sig, guarded, 'klock.stray_stack() && sched.mm_gate()'), 'c'),
             ('either, not both', edit(sig, guarded, '!klock.stray_stack() || sched.mm_gate()'), 'c'),
             ('the question in a comment', edit(sig, 'if ' + guarded + ' {', '/' + '/ if ' + guarded + ' {\n    if sched.mm_gate() {'), 'cg'),
             ('a second call of the gate', edit(sig, '    die()\n', '    sched.mm_gate()\n    die()\n'), 'c'),
             ('the question in the gate as well', edit(SCHED, 'mm_gate() -> bool {\n', 'mm_gate() -> bool {\n    if klock.stray_stack() { return false }\n'), 'g'),
             ('a give in a file\'s close', edit('kernel/block/block.lu', '    pump()\n', '    gap()\n'), 'c'),
             ('a wait at a process\'s end', edit('kernel/signal/signal.lu', '    files.close_all()\n', '    sched.mm_restart()\n'), 'c'),
             ('a give in the switch', edit(SCHED, '    pick()\n', '    klock.leave()\n'), 'c'),
             ('no check in give_for_call', edit(KLOCK, 'give_for_call() {\n    own_stack_only()\n', 'give_for_call() {\n'), 'b'),
             ('no check in leave', edit(KLOCK, 'leave() {\n    own_stack_only()\n', 'leave() {\n'), 'b'),
             ('the check after the give', edit(KLOCK, 'leave() {\n    own_stack_only()\n    put_depth(0)\n    release()\n',
                                               'leave() {\n    put_depth(0)\n    release()\n    own_stack_only()\n'), 'b'),
             ('a check that says nothing', edit(KLOCK, 'panic.fail("x", 1)', 'note()'), 'b'),
             ('another release', edit(KLOCK, 'fn own_stack_only() {', 'pub fn lend() {\n    release()\n}\nfn own_stack_only() {'), 'b'),
             ('the test turned round', edit(KLOCK, '/ SPAN != percpu', '/ SPAN == percpu'), 'a'),
             ('more slots in sched alone', edit(SCHED, 'SLOTS: u64 = 1024', 'SLOTS: u64 = 2048'), 'a'),
             ('the test kernel counts by another span', edit(LOCKLED, '65536', '32768'), 'a'),
             ('a give in a function written on one line', edit('kernel/block/block.lu', 'pub fn mark() {\n    pump()\n}', 'pub fn mark() { gap() }'), 'c'),
             ('a give in the function after a one-line one', edit('kernel/block/block.lu', 'pub fn mark() {\n    pump()\n}',
                                                                  'fn one() -> u64 { 1 }\npub fn mark() {\n    gap()\n}'), 'c'),
             ('a brace in a string and in a comment', edit('kernel/block/block.lu', '    pump()\n', '    say("}") // }\n    gap()\n'), 'c'),
             ('a give behind a call through an address', edit('kernel/xhci/xhci.lu', '{ if d == 0 { 1 } else { 0 } }', '{ block.gap() 1 }'), 'c'),
             ('an address the row cannot follow', edit('kernel/usb_storage/usb_storage.lu', 'pax_xhci_live as u64', 'handler'), 'c'),
             ('a give after a call has switched', edit('kernel/user/user.lu', '    sched.syscall_ends(1)\n', '    sched.mm_restart()\n'), 'c'),
             ('a function the row cannot read', edit('kernel/xhci/xhci.lu', 'export fn pax_xhci_other', '  fn pax_xhci_other'), 'e'),
             ('work after a switch', edit(SCHED, 'return run_next() }', 'let g = run_next() note(g) return g }'), 'd'),
             ('a give with no count before it', edit(LEDGER, '+++ b/kernel/user/user.lu\n@@ -6,1 +6,2 @@\n+    testwords.ledger_gave_call()\n', ''), 'f'),
             ('a count that is not right before its give', edit(LEDGER, '+    testwords.ledger_gave_call()\n', '+    testwords.ledger_gave_call()\n     note()\n'), 'f'),
             ('no test at all', edit(KLOCK, 'pub fn stray_stack()', 'pub fn other_test()'), 'a')]
    bad = []
    for name, files, want in cases:
        got = ''.join(sorted({w[1] for w in judge(files)}))
        if got != want:
            bad.append(f'{name}: {got or "green"}, want {want or "green"}')
    print(('FAIL' if bad else 'PASS') + f' STACK-GIVE-STATIC-SELFTEST: {len(cases) - len(bad)} of {len(cases)} cases' + ''.join('; ' + b for b in bad))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = pathlib.Path(sys.argv[1])
    why = judge({str(p.relative_to(root)): p.read_text() for p in sorted((root / 'kernel').rglob('*.lu')) if not p.name.startswith('kmain')} |
                {p: (root / p).read_text() for p in (LOCKLED, LEDGER)})
    print('FAIL STACK-GIVE-STATIC: ' + '; '.join(why) if why else
          'PASS STACK-GIVE-STATIC: after a switch the kernel lock is given on the resumed frame alone; every other give checks its stack')
    sys.exit(1 if why else 0)
