#!/usr/bin/env python3
"""px259 (Car 3a): ACCT-DEFER-STATIC, the deferred charge's census, from kernel/ source alone (no build).
A fast return (a call answered before the kernel lock) keeps its CPU and system cycles in its processor's record
(percpu AC_SEQ, AC_SLOT, AC_CPU, AC_SYS); every locked reader folds or adds them.
  (a) kernel/sched has `pub fn fast_charge(`, and it writes nothing but its processor's AC_* words and ACCT_FROM: no
      thread field, slot word or group sum (`put_field`, `put_slot_word`, `ru_add`, `ru_put`)
  (b) kernel/sched has `fn fold_charge(`, and checkpoint, account and syscall_begins call it before they first read a
      time word (ACCT_FROM, Thread.cpu, Thread.sys, sysin)
  (b2) checkpoint_folded (checkpoint without its fold) is called only where this hold has folded already: by
      syscall_ends (its call's syscall_begins folded, or the switch back to it did, in account) and by account after
      its own fold_charge. Between that fold and the checkpoint the processor stays in the kernel, so no fast answer
      can leave a charge pending there
  (b3) the processor's running slot changes only where account has folded for the switch, so (b2)'s claim holds for
      a call that blocks and resumes: percpu.set_current is called only by sched.run_next, after its account(from, s),
      and by sched.start (the boot, before any thread); no other function writes percpu's CURRENT, but for the one
      declared exception, smp.make's write of IDLE_SLOT into an application processor's new record (its idle loop, no
      thread). A copy of that write anywhere else, another value there, or the exception gone is red
  (c) stat_ticks and usage, the readers a sibling's or another process's read reaches, call remote_charge (the pending
      charge of a thread current on another processor)
  (d) every function in kernel/ that touches Thread.cpu, Thread.sys, RU_CPU, RU_SYS or ACCT_FROM has a class below,
      with the reason it needs no pending charge; an unclassified one is red by function and line
  (e) no function but fast_charge, fold_charge and remote_charge touches an AC_* word
Usage: acct-static.py ROOT | --selftest"""
import pathlib
import re
import sys

TIME = re.compile(r'offset_of\(Thread, (?:cpu|sys)\)|\bRU_CPU\b|\bRU_SYS\b|\bACCT_FROM\b')
FIRST = re.compile(r'offset_of\(Thread, (?:cpu|sys|sysin)\)|\bACCT_FROM\b')
AC = re.compile(r'\bAC_(?:SEQ|SLOT|CPU|SYS)\b')
CHARGE = {'fast_charge', 'fold_charge', 'remote_charge'}
FOLDERS = ('checkpoint', 'account', 'syscall_begins')
FOLDED = ('syscall_ends', 'account')  # (b2): checkpoint_folded's only callers, each after a fold in its hold
# (b3): set_current's callers, each with its reason; CURRENT's one write outside set_current, declared
SWITCHERS = {('sched', 'run_next'): 'every switch, after its account(from, s), which folds',
             ('sched', 'start'): 'the boot: MAIN, before any thread runs or any fast answer'}
CURRENT_EXCEPTION = ('smp', 'make', 'percpu.IDLE_SLOT')  # an application processor's record made: its idle loop
SETCUR = re.compile(r'(?<![\w.])(?:percpu\.)?set_current\(')
CURWRITE = re.compile(r'(?<![\w.])(?:percpu\.)?put\([^,]+, (?:percpu\.)?CURRENT, ([^)\n]+)\)')
READERS = ('stat_ticks', 'usage')
CLASSES = {
    'checkpoint': 'folds first: the charge moved into the thread and group before its own',
    'account': 'folds first: a switch charges `from` after its pending charge',
    'syscall_begins': 'folds first: a locked call on this processor reads no pending charge after it',
    'pause_charge': 'this processor: closes the bracket by checkpoint, which folds',
    'resume_charge': 'this processor: reopens ACCT_FROM after a pause',
    'clear': 'a slot being reset: no processor runs it',
    'note_wait': 'this processor: a wait begins after account, which folded',
    'pending_charge': "this processor's open slice, read inside a locked call after syscall_begins folded",
    'task_state': 'reads ACCT_FROM as a state (a pause), not as time',
    'totals': 'an ended process: every thread folded at its last switch',
    'fold': 'an ended process reaped: every thread folded at its last switch',
    'stat_ticks': 'a reader: adds remote_charge',
    'usage': 'a reader: adds remote_charge for the group',
    'fast_charge': 'the charge itself',
    'fold_charge': 'the charge itself',
    'checkpoint_folded': "checkpoint's body: its callers folded first, (b2)",
    'remote_charge': 'the charge itself',
}
FN = re.compile(r'^(?:pub )?fn (\w+)\(', re.M)


def functions(files):
    """{(path, name): (first line, body text)} for every top-level fn (its body ends at the next `}` in column 0)."""
    out = {}
    for path, text in files.items():
        lines = text.splitlines()
        i = 0
        while i < len(lines):
            m = FN.match(lines[i])
            if m:
                j = i
                one = lines[i].count('{') > 0 and lines[i].count('{') == lines[i].count('}')  # `fn f() -> T { x }`
                while not one and j < len(lines) and lines[j] != '}':
                    j += 1
                out[(path, m[1])] = (i + 1, '\n'.join(lines[i:j + 1]))
                i = j
            i += 1
    return out


def judge(files):
    fns = functions(files)
    sched = {name: body for (path, name), (_, body) in fns.items() if path.endswith('kernel/sched/sched.lu')}
    why = []
    fc = sched.get('fast_charge')
    if fc is None:
        why.append('(a) no fast_charge in kernel/sched')
    else:
        puts = re.findall(r'percpu\.put\([^,]+, percpu\.(\w+)', fc)
        bad = sorted({p for p in puts if p not in ('AC_SEQ', 'AC_SLOT', 'AC_CPU', 'AC_SYS', 'ACCT_FROM')})
        if bad or re.search(r'\b(?:put_field|put_slot_word|ru_add|ru_put)\(', fc):
            why.append(f'(a) fast_charge writes more than its processor\'s charge ({bad or "a thread or group word"})')
    if 'fold_charge' not in sched:
        why.append('(b) no fold_charge in kernel/sched')
    else:
        for name in FOLDERS:
            body = sched.get(name, '')
            first = FIRST.search(body)
            call = body.find('fold_charge(')
            if not body or call < 0 or (first and first.start() < call):
                why.append(f'(b) {name} reads a time word before fold_charge')
    for (path, name), (line, body) in sorted(fns.items()):
        call = body.find('checkpoint_folded(')
        if call < 0 or name == 'checkpoint_folded' or (name == 'checkpoint' and path.endswith('kernel/sched/sched.lu')):
            continue
        fold = body.find('fold_charge(')
        if not path.endswith('kernel/sched/sched.lu') or name not in FOLDED or \
                (name == 'account' and not 0 <= fold < call):
            why.append(f'(b2) {name} calls checkpoint_folded with no fold of its hold before it ({path}:{line})')
    exception = 0
    for (path, name), (line, body) in sorted(fns.items()):
        mod = pathlib.PurePath(path).parent.name
        if mod == 'percpu' and name == 'set_current':
            continue
        for m in SETCUR.finditer(body):
            if body[:m.start()].rstrip().endswith('fn'):
                continue
            if (mod, name) not in SWITCHERS:
                why.append(f'(b3) {mod}.{name} sets the running slot outside run_next and start ({path}:{line})')
            elif name == 'run_next' and not 0 <= body.find('account(') < m.start():
                why.append('(b3) sched.run_next sets the running slot before its account')
        for m in CURWRITE.finditer(body):
            if (mod, name, m[1].strip()) == CURRENT_EXCEPTION:
                exception += 1
            else:
                why.append(f'(b3) {mod}.{name} writes CURRENT ({m[1].strip()}) outside set_current ({path}:{line})')
    if exception != 1:
        why.append(f'(b3) the declared write of CURRENT (smp.make, IDLE_SLOT) found {exception} times, not once')
    for name in READERS:
        if 'remote_charge(' not in sched.get(name, ''):
            why.append(f'(c) {name} reads Thread.sys without the pending charge (no remote_charge call)')
    for (path, name), (line, body) in sorted(fns.items()):
        if TIME.search(body) and name not in CLASSES:
            why.append(f'(d) {name} touches a time word with no class ({path}:{line})')
        if AC.search(body) and name not in CHARGE:
            why.append(f'(e) {name} touches the deferred charge ({path}:{line})')
    return why


def tree(root):
    root = pathlib.Path(root)
    return {str(p.relative_to(root)): p.read_text() for p in sorted(root.glob('kernel/**/*.lu'))}


GOOD = {
    'kernel/sched/sched.lu': '''pub fn fast_charge(entry: u64) {
    percpu.put(r, percpu.AC_SEQ, 1)
    percpu.put(r, percpu.ACCT_FROM, now)
}
fn fold_charge() {
    let x = percpu.get(r, percpu.AC_SYS)
}
fn remote_charge(s: u64) -> u64 {
    percpu.get(r, percpu.AC_CPU)
}
fn checkpoint(c: u64) {
    fold_charge()
    let was = percpu.get(r, percpu.ACCT_FROM)
}
fn checkpoint_folded(c: u64) {
    let was = percpu.get(r, percpu.ACCT_FROM)
}
fn account(from: u64) {
    fold_charge()
    checkpoint_folded(from)
    put_field(from, offset_of(Thread, cpu), 1)
}
pub fn syscall_ends(c: u64) {
    checkpoint_folded(c)
}
fn run_next() -> u64 {
    account(from, s)
    percpu.set_current(s)
}
pub fn start(pml4: u64) {
    percpu.set_current(MAIN)
}
pub fn syscall_begins() {
    fold_charge()
    put_field(c, offset_of(Thread, sysin), tsc())
}
pub fn stat_ticks(s: u64) {
    let sys = field(s, offset_of(Thread, sys)) + remote_charge(s)
}
pub fn usage(which: u64) {
    let x = ru_get(a, RU_SYS) + remote_charge(c)
}
''',
    'kernel/percpu/percpu.lu': '''pub fn set_current(s: u64) {
    put(mine(), CURRENT, s)
}
''',
    'kernel/smp/smp.lu': '''fn make(pml4: u64, i: u64) -> bool {
    percpu.put(w, percpu.CURRENT, percpu.IDLE_SLOT)
}
''',
}


def selftest():
    def edit(old, new, path='kernel/sched/sched.lu'):
        return {**GOOD, path: GOOD[path].replace(old, new, 1)}
    cases = [
        ('green', GOOD, []),
        ('the rows commit', {'kernel/sched/sched.lu': 'pub fn stat_ticks(s: u64) {\n    field(s, offset_of(Thread, sys))\n}\n'
                             'pub fn usage(w: u64) {\n    ru_get(a, RU_SYS)\n}\n'},
         ['(a) no fast_charge', '(b) no fold_charge', '(b3) the declared write', '(c) stat_ticks', '(c) usage']),
        ('a reader without the pending charge', edit(' + remote_charge(s)', ''), ['(c) stat_ticks']),
        ('a fold too late', edit('    fold_charge()\n    let was', '    let was = 0\n    let w = percpu.get(r, percpu.ACCT_FROM)\n    fold_charge()\n    let was'),
         ['(b) checkpoint']),
        ('no fold at a call', edit('    fold_charge()\n    put_field(c, offset_of(Thread, sysin)', '    put_field(c, offset_of(Thread, sysin)'),
         ['(b) syscall_begins']),
        ('the fast path writes a thread', edit('    percpu.put(r, percpu.ACCT_FROM, now)', '    put_field(c, offset_of(Thread, sys), 1)'),
         ['(a) fast_charge writes']),
        ('the fast path writes another word', edit('percpu.ACCT_FROM, now', 'percpu.CURRENT, now'),
         ['(a) fast_charge writes', '(b3) sched.fast_charge writes CURRENT']),
        ('an unclassified reader', {**GOOD, 'kernel/procfs/procfs.lu': 'fn peek(s: u64) {\n    sched.field(s, offset_of(Thread, cpu))\n}\n'},
         ['(d) peek']),
        ('a one-line function before a reader', {**GOOD, 'kernel/procfs/procfs.lu': 'fn one(s: u64) -> u64 { s }\n'
                                                 'fn peek(s: u64) {\n    sched.field(s, offset_of(Thread, cpu))\n}\n'},
         ['(d) peek']),
        ('a tick checkpoint with no fold (the control)', edit('pub fn syscall_ends(c: u64) {',
                                                              'pub fn preempt(f: u64) {\n    checkpoint_folded(c)\n}\n'
                                                              'pub fn syscall_ends(c: u64) {'), ['(b2) preempt']),
        ('account checkpoints before its fold', edit('    fold_charge()\n    checkpoint_folded(from)',
                                                     '    checkpoint_folded(from)\n    fold_charge()'),
         ['(b2) account']),
        ('a second switch (the control)', edit('pub fn start(pml4: u64) {',
                                               'pub fn hand_off(s: u64) {\n    percpu.set_current(s)\n}\npub fn start(pml4: u64) {'),
         ['(b3) sched.hand_off sets the running slot']),
        ('run_next sets the slot before its account', edit('    account(from, s)\n    percpu.set_current(s)',
                                                           '    percpu.set_current(s)\n    account(from, s)'),
         ['(b3) sched.run_next sets the running slot before']),
        ('a copy of the idle write elsewhere', {**GOOD, 'kernel/tlb/tlb.lu': 'fn park(w: u64) {\n    '
                                                'percpu.put(w, percpu.CURRENT, percpu.IDLE_SLOT)\n}\n'},
         ['(b3) tlb.park writes CURRENT']),
        ('the idle write sets a thread', edit('percpu.CURRENT, percpu.IDLE_SLOT', 'percpu.CURRENT, MAIN', 'kernel/smp/smp.lu'),
         ['(b3) smp.make writes CURRENT', '(b3) the declared write']),
        ('the idle write gone', edit('    percpu.put(w, percpu.CURRENT, percpu.IDLE_SLOT)\n', '', 'kernel/smp/smp.lu'),
         ['(b3) the declared write']),
        ('a raw CURRENT write in sched', edit('pub fn start(pml4: u64) {',
                                              'pub fn steal(s: u64) {\n    percpu.put(r, percpu.CURRENT, s)\n}\n'
                                              'pub fn start(pml4: u64) {'),
         ['(b3) sched.steal writes CURRENT']),
        ('another function touches the charge', edit('fn account(from: u64) {', 'fn account(from: u64) {\n    percpu.put(r, percpu.AC_SYS, 0)'),
         ['(e) account']),
    ]
    bad = []
    for name, files, want in cases:
        got = judge(files)
        if len(got) != len(want) or any(not g.startswith(w) for g, w in zip(sorted(got), sorted(want))):
            bad.append(f'{name}: {got}')
    if bad:
        print('FAIL ACCT-STATIC-SELFTEST: ' + '; '.join(bad))
        return 1
    print(f'PASS ACCT-STATIC-SELFTEST: {len(cases)} of {len(cases)} cases as expected')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    why = judge(tree(sys.argv[1]))
    print(f'FAIL ACCT-DEFER-STATIC: {"; ".join(why)}' if why else
          'PASS ACCT-DEFER-STATIC: the fast charge writes its processor\'s words alone; checkpoint, account and '
          'syscall_begins fold first, and checkpoint_folded only after a fold; the running slot set only by '
          'run_next after its account and by start (CURRENT\'s one other write declared); stat_ticks and usage add the '
          'pending charge; every time word reader classified')
    sys.exit(1 if why else 0)
