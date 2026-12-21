#!/usr/bin/env python3
"""px259 (Car 3b): the return permit's static rows, from kernel/ source alone (no build).
RPERMIT-PRODUCERS  every writer of a return duty revokes an open permit, by construction:
  (P1) Thread.state, pend, gpend and tracer appear only as the offset of a sched `field(` read or `put_field(` write
       (or in put_field's and revoke_written's own tests of `off`), and put_field calls revoke_written( after its
       store;
  (P2) kernel/smp's RESCHED sender (the function that sets another record's POKED) calls percpu.revoke( before ipi;
  (P3) every function that calls a trace_state setter is in TRACE_CALLERS with its reason (a traced slot: refused at
       the open, and attach is a put_field of tracer; or the thread itself, in its own locked call);
  (P4) every function that writes rst or W_KEYS is in OWN_WRITERS with its reason (the thread itself, or a slot that
       is not running);
  (P5) in sched.end_others, the one from-afar rst write to a possibly running thread, the put_field of the sibling's
       state to DEAD (which revokes) precedes the rst write;
  (V1) (Car 3c) sched.permit_refusal reads the journal veto (jdue.get();
  (V2) every kernel/journal function that writes J_RUN or J_ACTIVE (a boundary's due count, the volume's journal on)
       calls refresh( after its last such write, so the veto follows every change of what makes a boundary due.
RPERMIT-REACH  from kernel/fastcall's `answer` through every function it reaches in kernel/, no call answers the
  shootdown mailbox or can (tlb, klock, vm, sched's run_next/yield/block/switch: the idle loop is reached only through
  run_next or with interrupts on), enables interrupts
  (sync.enable, sync.irq_restore), frees or allocates (frames, heap), logs (log) or waits (sync.relax in a loop).
  Two stated exceptions: klock.held_here (a read of this processor's hold word, no lock taken) is allowed, and panic.*
  is not followed (a panic never returns: the kernel stops).
Usage: rpermit-static.py ROOT | --selftest"""
import pathlib
import re
import sys

DUTY = re.compile(r'offset_of\(Thread, (state|pend|gpend|tracer)\)')
FN = re.compile(r'^(?:pub )?(?:export )?fn (\w+)\(', re.M)
SETTER = re.compile(r'\btrace_state\.set_\w+\(')
OWN = re.compile(r'put_slot_word\([^,]+, W_KEYS|put_field\([^,]+, offset_of\(Thread, rst\)')
FORBID = re.compile(r'^(?:tlb|klock|vm|frames|heap|log|ipi)\.|^sched\.(?:run_next|yield\w*|block\w*|switch\w*)$|'
                    r'^sync\.(?:enable|irq_restore|relax)$')
ALLOW = {'klock.held_here'}
JRUN = re.compile(r'(?:put_jw|bump)\(v, J_(?:RUN|ACTIVE),')
# P3 and P4: filled site by site, each after reading it (px259, 2026-12-21); empty at the rows commit
SELF = 'the running thread itself, in its own locked call (its slot is cur() or self_slot())'
TRACED = 'a traced slot only: refused at the open, and attach is a put_field of tracer, which revokes'
NEW = 'a slot being made, not yet running'
TRACE_CALLERS = {
    **{k: SELF for k in ('sched.end_thread', 'sched.take_exit_stop', 'sched.trace_exec_tid', 'sched.trace_vfork_link',
                         'signal.enter', 'signal.on_return', 'signal.restart_fixup', 'signal.restart_handler',
                         'trace.async_snapshot', 'trace.before_exit', 'trace.blocked_view', 'trace.event_stop',
                         'trace.exception', 'trace.exec_stop', 'trace.fault_stop', 'trace.initial_stop',
                         'trace.pending_stop', 'trace.signal_stop', 'trace.signal_stop_now', 'trace.syscall_enter',
                         'trace.syscall_return', 'trace.syscall_stop', 'user.pax_trace_finish_syscall',
                         'user.pax_trace_resume_syscall', 'user.serve')},
    'sched.clone_current': NEW + ' (free_slot: the child)',
    'sched.trace_inherit': NEW + ' (the clone\'s child)',
    'sched.end_others': 'traced siblings only (tracer_of(t) != 0), each already put DEAD through put_field, which revokes',
    'sched.process_ends': 'the leader after end_others put every sibling DEAD through put_field (which revokes), or the '
                          'caller itself (finish: the only thread)',
    'sched.release_vfork': 'the vfork parent, waiting in VFORK (not running) until this release',
    'sched.trace_bind': 'attach: the put_field of tracer comes first, which revokes',
    'sched.trace_detach': 'detach: the put_field of tracer comes first, which revokes; the words it writes are cleared',
    'sched.trace_exit_thread': 'a stopped tracee (from trace_resume, state TRACED)',
    'sched.trace_finish_frame': 'only in a syscall-entry stop phase (traced): the thread itself, a VFORK-waiting parent '
                                'or a stopped tracee',
    'sched.trace_group_exit': 'traced siblings with the exit option only; a running one is sent RESCHED by reach, which '
                              'revokes (P2)',
    'sched.trace_interrupt': TRACED,
    'sched.trace_resume': 'a stopped tracee (state TRACED)',
    'trace.call': 'the tracer on its own tracee (tracer_of(target) is the caller): ' + TRACED,
    'trace.request_signal': 'the tracer injecting into its stopped tracee: ' + TRACED,
}
OWN_WRITERS = {
    **{k: SELF for k in ('sched.block_input', 'sched.block_pipe_eintr', 'sched.block_pipe_until', 'sched.end_thread',
                         'sched.end_with', 'sched.futex_wait', 'sched.self_rewound', 'sched.self_wait',
                         'sched.settle_keys', 'sched.sleep_current', 'sched.suspend_current', 'sched.syscall_begins',
                         'sched.wait_child', 'sched.wait_key', 'sched.wait_other')},
    'sched.clear': 'a slot being reset: not running',
    'sched.end_others': 'each sibling after its put_field to DEAD, which revokes',
    'sched.futex_wake': 'a parked futex waiter: not running',
    'sched.trace_exit_thread': 'a stopped tracee (state TRACED): not running',
    'sched.wake_sleepers': 'a sleeping, futex or pipe waiter past its deadline: not running',
}


def functions(files):
    """{(module, name): body} for every top-level fn; a body ends at the next `}` in column 0."""
    out = {}
    for path, text in files.items():
        mod = pathlib.PurePath(path).parent.name
        lines = text.splitlines()
        i = 0
        while i < len(lines):
            m = FN.match(lines[i])
            if m:
                j = i
                one = lines[i].count('{') > 0 and lines[i].count('{') == lines[i].count('}')  # `fn f() -> T { x }`
                while not one and j < len(lines) and lines[j] != '}':
                    j += 1
                out[(mod, m[1])] = '\n'.join(lines[i:j + 1])
                i = j
            i += 1
    return out


def callee(text, pos):
    """The name of the innermost call whose parentheses enclose `pos` (`mod.fn` or `fn`), or ''."""
    depth = 0
    for k in range(pos - 1, -1, -1):
        ch = text[k]
        if ch == ')':
            depth += 1
        elif ch == '(':
            if depth == 0:
                m = re.search(r'([A-Za-z_][\w.]*)\s*$', text[:k])
                return m[1] if m else ''
            depth -= 1
    return ''


def producers(fns, tc=None, ow=None):
    tc = TRACE_CALLERS if tc is None else tc
    ow = OWN_WRITERS if ow is None else ow
    why = []
    for (mod, name), body in sorted(fns.items()):
        for d in DUTY.finditer(body):
            c = callee(body, d.start())
            inside_put = name in ('put_field', 'revoke_written') and mod == 'sched' and \
                re.search(r'\boff == $', body[:d.start()])
            if c not in ('field', 'put_field') and not inside_put:
                why.append(f'(P1) {mod}.{name} uses Thread.{d[1]} outside field and put_field')
        poke = re.search(r'percpu\.put\(record\(\w+\), percpu\.POKED, 1\)', body) if mod == 'smp' else None
        if poke and not 0 <= body.find('percpu.revoke(') < poke.start():
            why.append(f'(P2) smp.{name} sends RESCHED without percpu.revoke before it')
        if SETTER.search(body) and f'{mod}.{name}' not in tc:
            why.append(f'(P3) {mod}.{name} calls a trace_state setter with no reason')
        if OWN.search(body) and f'{mod}.{name}' not in ow:
            why.append(f'(P4) {mod}.{name} writes rst or W_KEYS with no reason')
    eo = fns.get(('sched', 'end_others'), '')
    dead = re.search(r'put_field\((\w+), offset_of\(Thread, state\), DEAD\)', eo)
    rst = re.search(r'put_field\((\w+), offset_of\(Thread, rst\)', eo)
    if rst and (not dead or dead.start() > rst.start() or dead[1] != rst[1]):
        why.append('(P5) sched.end_others writes rst before its put_field to DEAD')
    if 'jdue.get(' not in fns.get(('sched', 'permit_refusal'), ''):
        why.append('(V1) sched.permit_refusal reads no journal veto (no jdue.get call)')
    for (mod, name), body in sorted(fns.items()):
        if mod != 'journal' or name == 'refresh':
            continue
        last = max((m.end() for m in JRUN.finditer(body)), default=-1)
        if last >= 0 and body.find('refresh(', last) < 0:
            why.append(f'(V2) journal.{name} writes J_RUN or J_ACTIVE with no refresh after it')
    calls = {f'{m}.{n}' for (m, n), b in fns.items() if SETTER.search(b)}
    writes = {f'{m}.{n}' for (m, n), b in fns.items() if OWN.search(b)}
    why += [f'(P3) stale entry {k}: it calls no trace_state setter' for k in sorted(set(tc) - calls)]
    why += [f'(P4) stale entry {k}: it writes neither rst nor W_KEYS' for k in sorted(set(ow) - writes)]
    put = fns.get(('sched', 'put_field'), '')
    if 'revoke_written(' not in put:
        why.append('(P1) sched.put_field revokes no open permit (no revoke_written call)')
    return why


def reach(fns):
    if ('fastcall', 'answer') not in fns:
        return ['no kernel/fastcall answer (the dispatch)'], []
    seen, todo, why = set(), [('fastcall', 'answer')], []
    while todo:
        mod, name = todo.pop()
        if (mod, name) in seen:
            continue
        seen.add((mod, name))
        body = fns[(mod, name)]
        inner = body[body.index('{') + 1:] if '{' in body else ''  # past the signature: a one-line body's calls count
        for m in re.finditer(r'(?<![\w.])([a-z_]\w*)(?:\.([a-z_]\w*))?\s*\(', inner):
            tgt = (m[1], m[2]) if m[2] else (mod, m[1])
            full = f'{tgt[0]}.{tgt[1]}'
            if full in ALLOW or tgt[0] == 'panic':
                continue
            if FORBID.search(full):
                why.append(f'{mod}.{name} -> {full}')
            elif tgt in fns:
                todo.append(tgt)
    return sorted(set(why)), sorted(f'{m}.{n}' for m, n in seen)


def judge(files, tc=None, ow=None):
    fns = functions(files)
    return producers(fns, {} if tc is None else tc, {} if ow is None else ow), reach(fns)[0]


def tree(root):
    root = pathlib.Path(root)
    return {str(p.relative_to(root)): p.read_text() for p in sorted(root.glob('kernel/**/*.lu'))}


GOOD = {
    'kernel/sched/sched.lu': '''pub fn put_field(s: u64, off: u64, v: u64) {
    if off == offset_of(Thread, state) && v != 1 {
        x()
    }
    revoke_written(s, off)
}
fn revoke_written(s: u64, off: u64) {
    percpu.revoke(r, s)
}
pub fn raise(t: u64) {
    put_field(t, offset_of(Thread, pend), field(t, offset_of(Thread, pend)) | 1)
}
''',
    'kernel/smp/smp.lu': '''pub fn reach(i: u64) {
    percpu.revoke(record(i), 0)
    percpu.put(record(i), percpu.POKED, 1)
    ipi.send(i)
}
''',
    'kernel/sched/refusal.lu': '''pub fn permit_refusal(r: u64) -> u64 {
    jdue.get()
}
''',
    'kernel/fastcall/fastcall.lu': '''pub fn answer(f: u64) -> u64 {
    let ok = sched.permit_open()
    percpu.put(r, 1, 2)
    0
}
''',
    'kernel/percpu/percpu.lu': '''pub fn put(r: u64, o: u64, v: u64) {
    w(r)
}
''',
}


def selftest():
    def edit(path, old, new):
        f = dict(GOOD)
        f[path] = f[path].replace(old, new, 1)
        return f
    cases = [
        ('green', GOOD, [], []),
        ('a raw duty write', edit('kernel/sched/sched.lu', 'pub fn raise(t: u64) {', 'pub fn raise(t: u64) {\n    w(t + offset_of(Thread, gpend))'),
         ['(P1) sched.raise'], []),
        ('put_field without the revoke', edit('kernel/sched/sched.lu', '    revoke_written(s, off)\n', ''), ['(P1) sched.put_field revokes'], []),
        ('an unread trace_state caller', edit('kernel/sched/sched.lu', 'pub fn raise(t: u64) {', 'pub fn raise(t: u64) {\n    trace_state.set_phase(t, 0)'),
         ['(P3) sched.raise'], []),
        ('an unread rst writer', edit('kernel/sched/sched.lu', 'pub fn raise(t: u64) {', 'pub fn raise(t: u64) {\n    put_field(t, offset_of(Thread, rst), 0)'),
         ['(P4) sched.raise'], []),
        ('a mailbox answer reached', edit('kernel/percpu/percpu.lu', '    w(r)', '    tlb.answer()'), [], ['percpu.put -> tlb.answer']),
        ('interrupts enabled', edit('kernel/fastcall/fastcall.lu', '    0\n}', '    sync.enable()\n    0\n}'), [], ['fastcall.answer -> sync.enable']),
        ('no dispatch', {k: v for k, v in GOOD.items() if 'fastcall' not in k}, [], ['no kernel/fastcall']),
        ('a one-line function before a writer', edit('kernel/sched/sched.lu', 'pub fn raise(t: u64) {',
                                                     'pub fn one(s: u64) -> u64 { field(s, 0) }\npub fn raise(t: u64) {\n    trace_state.set_phase(t, 0)'),
         ['(P3) sched.raise'], []),
        ('end_others clears rst first', {**GOOD, 'kernel/sched/sched.lu': GOOD['kernel/sched/sched.lu'] +
                                         'fn end_others(l: u64) {\n    put_field(t, offset_of(Thread, rst), W_NONE)\n'
                                         '    put_field(t, offset_of(Thread, state), DEAD)\n}\n'},
         ['(P5) sched.end_others', '(P4) sched.end_others'], []),
        ('a forbidden call inside a one-line function', edit('kernel/fastcall/fastcall.lu', '    0\n}', '    one()\n    0\n}\n'
                                                         'fn one() { tlb.answer() }'), [], ['fastcall.one -> tlb.answer']),
        ('a journal write with no refresh', {**GOOD, 'kernel/journal/journal.lu': 'fn join(v: u64) {\n    bump(v, J_RUN, 1)\n}\n'},
         ['(V2) journal.join'], []),
        ('a refresh before the write', {**GOOD, 'kernel/journal/journal.lu': 'fn join(v: u64) {\n    refresh()\n    bump(v, J_RUN, 1)\n}\n'},
         ['(V2) journal.join'], []),
        ('a stale reason', {**GOOD, 'kernel/signal/signal.lu': 'fn enter(f: u64) {\n    x()\n}\n'}, ['(P3) stale entry signal.enter'], [],
         {'signal.enter': 'self'}),
        ('RESCHED without the revoke', edit('kernel/smp/smp.lu', '    percpu.revoke(record(i), 0)\n', ''), ['(P2) smp.reach'], []),
        ('the revoke after the POKED store', edit('kernel/smp/smp.lu', '    percpu.revoke(record(i), 0)\n    percpu.put(record(i), percpu.POKED, 1)\n',
                                                  '    percpu.put(record(i), percpu.POKED, 1)\n    percpu.revoke(record(i), 0)\n'), ['(P2) smp.reach'], []),
    ]
    bad = []
    for name, files, wp, wr, *tc in cases:
        p, r = judge(files, tc[0] if tc else None)
        okp = len(p) == len(wp) and all(any(x.startswith(w) for x in p) for w in wp)
        okr = len(r) == len(wr) and all(any(x.startswith(w) for x in r) for w in wr)
        if not (okp and okr):
            bad.append(f'{name}: {p} {r}')
    if bad:
        print('FAIL RPERMIT-STATIC-SELFTEST: ' + '; '.join(bad))
        return 1
    print(f'PASS RPERMIT-STATIC-SELFTEST: {len(cases)} of {len(cases)} cases as expected')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    fns = functions(tree(sys.argv[1]))
    p = producers(fns)
    rwhy, seen = reach(fns)
    print(f'FAIL RPERMIT-PRODUCERS: {len(p)} sites: ' + '; '.join(p) if p else
          'PASS RPERMIT-PRODUCERS: every duty word written through put_field, which revokes; RESCHED revokes; every '
          'trace_state caller and rst/W_KEYS writer classified')
    print(f'FAIL RPERMIT-REACH: ' + '; '.join(rwhy) if rwhy else
          f'PASS RPERMIT-REACH: {len(seen)} functions reached from fastcall.answer, none answers the mailbox, enables '
          'interrupts, frees, allocates, logs or waits')
    sys.exit(1 if p or rwhy else 0)
