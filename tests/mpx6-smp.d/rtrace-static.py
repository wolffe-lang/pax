#!/usr/bin/env python3
"""px259: RPERMIT-TRACE, the return permit's trace refusal against what the locked return does with trace_state, from
source alone (no build). A fast answer goes back to ring 3 without the locked return (kernel/trace's syscall_return,
kernel/signal's on_return and its restart_fixup). A thread with a tracer is refused for it (RP_TRACER), an owed exit
stop by RP_ENDED (sched.owes_exit_stop, the one sched helper of the return that reads a trace word); for any other
thread the permit must refuse while a trace_state word the locked return acts on is nonzero, and for no other word (a
fork's child keeps parent_tid for its life: refusing on it refuses every untraced process's lead).
  (a) the locked return's own trace_state reads, without a tracer: syscall_return's getters before its tracer gate
      (`if sched.tracer_of(s) == 0 { return f }`), on_return's and restart_fixup's getters, are exactly ACTED; a read
      of another word is red by name (ACTED grows with the return)
  (b) every kernel/trace function on_return calls acts only for a tracer: GATED functions open with
      `if sched.tracer_of(s) == 0` and return; pending_stop is called only under `if trace_state.pend_sig(`;
      signal_stop only under `sched.tracer_of(...) != 0`; any other call is red by name
  (c) kernel/trace_state has `pub fn return_duty(s: u64) -> bool`, reading the ACTED words and no other;
      sched.permit_refusal calls `trace_state.return_duty(c)`, never `trace_state.any(`, and calls owes_exit_stop()
Usage: rtrace-static.py ROOT | --selftest"""
import pathlib
import re
import sys

ACTED = ('phase', 'inject_sig', 'pend_sig', 'restart')
GATED = ('initial_stop', 'interrupt_stop')
TRACE, SIGNAL, STATE, SCHED = ('kernel/trace/trace.lu', 'kernel/signal/signal.lu', 'kernel/trace_state/trace_state.lu',
                               'kernel/sched/sched.lu')
GETTER = re.compile(r'\btrace_state\.(?!set_)([a-z_]+)\(')
FIELD = re.compile(r'offset_of\(TraceState, ([a-z_]+)\)')
GATE = 'if sched.tracer_of(s) == 0 { return f }'


def body(text, name):
    m = re.search(rf'^(?:pub )?fn {name}\(.*?^\}}', text or '', re.M | re.S)
    return m[0] if m else None


def fields(files):
    m = re.search(r'^struct TraceState \{(.*?)^\}', files.get(STATE, ''), re.M | re.S)
    return set(re.findall(r'^\s*([a-z_]+): u64,', m[1], re.M)) if m else set()


def judge(files):
    why = []
    words = fields(files)
    if not words:
        why.append(f'(a) no TraceState struct in {STATE}')
    reads = {}
    sr = body(files.get(TRACE), 'syscall_return')
    if sr is None:
        why.append('(a) no trace.syscall_return')
    elif GATE not in sr:
        why.append(f'(a) trace.syscall_return has no tracer gate (`{GATE}`)')
    else:
        reads['trace.syscall_return'] = set(GETTER.findall(sr.split(GATE, 1)[0]))
    for name in ('on_return', 'restart_fixup'):
        b = body(files.get(SIGNAL), name)
        if b is None:
            why.append(f'(a) no signal.{name}')
        else:
            reads[f'signal.{name}'] = set(GETTER.findall(b))
    for where, got in sorted(reads.items()):
        for w in sorted(got - set(ACTED)):
            if w in words:
                why.append(f'(a) {where} reads trace_state.{w} without a tracer: not among the refused words {ACTED}')
    seen = set().union(*reads.values()) if reads else set()
    for w in ACTED:
        if reads and w not in seen:
            why.append(f'(a) no locked return reads trace_state.{w}: ACTED names a word the return no longer acts on')
    on = body(files.get(SIGNAL), 'on_return') or ''
    lines = on.splitlines()
    for i, line in enumerate(lines):
        for f in re.findall(r'\btrace\.([a-z_]+)\(', line):
            guard = next((x for x in reversed(lines[:i + 1]) if x.strip().startswith('if ')), '')
            if f in GATED:
                g = body(files.get(TRACE), f)
                first = next((x for x in (g or '').splitlines() if x.strip().startswith('if ')), '')
                if 'sched.tracer_of(s) == 0' not in first or 'return' not in first:
                    why.append(f'(b) trace.{f} does not open with its tracer gate')
            elif f == 'pending_stop':
                if 'trace_state.pend_sig(' not in guard:
                    why.append('(b) on_return calls trace.pending_stop outside `if trace_state.pend_sig(`')
            elif f == 'signal_stop':
                if not re.search(r'tracer_of\([^)]*\)\)? != 0', guard):
                    why.append('(b) on_return calls trace.signal_stop outside a tracer test')
            else:
                why.append(f'(b) on_return calls trace.{f}, not classified')
    duty = body(files.get(STATE), 'return_duty')
    pr = body(files.get(SCHED), 'permit_refusal') or ''
    if duty is None:
        why.append('(c) no trace_state.return_duty')
    else:
        got = set(FIELD.findall(duty)) | (set(GETTER.findall(duty)) & words) | \
            {w for w in words if re.search(rf'\b{w}\(s\)', duty)}
        if got != set(ACTED):
            why.append(f'(c) trace_state.return_duty reads {sorted(got)}, want {sorted(ACTED)}')
    if 'trace_state.any(' in pr:
        why.append('(c) sched.permit_refusal reads trace_state.any (every word: a fork\'s parent_tid refuses an '
                   'untraced lead for its life)')
    if 'trace_state.return_duty(c)' not in pr:
        why.append('(c) sched.permit_refusal does not call trace_state.return_duty(c)')
    if 'owes_exit_stop()' not in pr:
        why.append('(c) sched.permit_refusal does not call owes_exit_stop() (the exit stop\'s trace word)')
    return why


def tree(root):
    root = pathlib.Path(root)
    return {p: (root / p).read_text() for p in (TRACE, SIGNAL, STATE, SCHED) if (root / p).exists()}


GOOD = {
    STATE: '''struct TraceState {
    options: u64,
    phase: u64,
    restart: u64,
    inject_sig: u64,
    pend_sig: u64,
    parent_tid: u64,
}

pub fn return_duty(s: u64) -> bool {
    (get(s, offset_of(TraceState, phase)) | get(s, offset_of(TraceState, inject_sig)) |
        get(s, offset_of(TraceState, pend_sig)) | get(s, offset_of(TraceState, restart))) != 0
}
''',
    TRACE: '''pub fn syscall_return(f: u64) -> u64 {
    let s = sched.self_slot()
    let completed = trace_state.phase(s) == 2
    if completed { trace_state.set_phase(s, 0) }
    if sched.tracer_of(s) == 0 { return f }
    if completed && trace_state.mode(s) == 1 { return syscall_stop(f, 3) }
}

pub fn initial_stop(f: u64) -> u64 {
    let s = sched.self_slot()
    if sched.tracer_of(s) == 0 || trace_state.initial(s) != 1 || sched.kill_pending() { return 0 }
    trace_state.set_initial(s, 2)
}

pub fn interrupt_stop(f: u64) -> u64 {
    let s = sched.self_slot()
    if sched.tracer_of(s) == 0 || trace_state.control(s) & trace_state.INTERRUPT == 0 { return 0 }
}
''',
    SIGNAL: '''pub fn on_return(f: u64) -> u64 {
    var g = f
    while guard < 256 {
        let injected = trace_state.inject_sig(sched.self_slot())
        if injected != 0 && !sched.kill_pending() {
            g = inject(g, injected)
        }
        let initial = trace.initial_stop(g)
        if !sched.signal_waits() {
            let interrupted = trace.interrupt_stop(g)
        }
        if trace_state.pend_sig(sched.self_slot()) != 0 {
            g = trace.pending_stop(g)
        }
        if sig != SIGKILL && sched.tracer_of(sched.self_slot()) != 0 {
            g = trace.signal_stop(g, sig, code, uid << 32 | pid, status, info)
        }
    }
}

fn restart_fixup(f: u64) -> u64 {
    let s = sched.self_slot()
    let code = trace_state.restart(s)
    if code == 0 { return f }
}
''',
    SCHED: '''pub fn permit_refusal(rflags: u64) -> u64 {
    if ended_here() || owes_exit_stop() {
        return RP_ENDED
    }
    if trace_state.return_duty(c) {
        return RP_TRACE
    }
    0
}
''',
}


def selftest():
    def edit(path, old, new):
        assert old in GOOD[path], old
        return {**GOOD, path: GOOD[path].replace(old, new, 1)}
    any_fn = 'pub fn any(s: u64) -> bool {\n    seen\n}\n'
    head = {**GOOD, STATE: GOOD[STATE].split('pub fn return_duty')[0] + any_fn,
            SCHED: GOOD[SCHED].replace('trace_state.return_duty(c)', 'trace_state.any(c)')}
    cases = [
        ('green', GOOD, []),
        ('the trace rows commit: every word refused', head,
         ['(c) no trace_state.return_duty', '(c) sched.permit_refusal does not call',
          '(c) sched.permit_refusal reads trace_state.any']),
        ('restart dropped (the control)', edit(STATE, ' |\n        get(s, offset_of(TraceState, pend_sig)) | get(s, offset_of(TraceState, restart)))',
                                               ' |\n        get(s, offset_of(TraceState, pend_sig)))'),
         ['(c) trace_state.return_duty reads']),
        ('parent_tid refused too', edit(STATE, 'get(s, offset_of(TraceState, restart)))',
                                        'get(s, offset_of(TraceState, restart)) | get(s, offset_of(TraceState, parent_tid)))'),
         ['(c) trace_state.return_duty reads']),
        ('the return reads another word', edit(SIGNAL, '    let code = trace_state.restart(s)\n',
                                               '    let code = trace_state.restart(s) | trace_state.options(s)\n'),
         ['(a) signal.restart_fixup reads trace_state.options']),
        ('syscall_return reads before its gate', edit(TRACE, '    if completed { trace_state.set_phase(s, 0) }\n',
                                                      '    if completed { trace_state.set_phase(s, 0) }\n    let o = trace_state.options(s)\n'),
         ['(a) trace.syscall_return reads trace_state.options']),
        ('a read after the gate is not the return\'s', edit(TRACE, '    if completed && trace_state.mode(s) == 1',
                                                            '    let o = trace_state.options(s)\n    if completed && trace_state.mode(s) == 1'), []),
        ('no gate in syscall_return', edit(TRACE, '    if sched.tracer_of(s) == 0 { return f }\n', ''),
         ['(a) no locked return reads trace_state.phase', '(a) trace.syscall_return has no tracer gate']),
        ('the return stops acting on restart', edit(SIGNAL, '    let code = trace_state.restart(s)\n', '    let code = 0\n'),
         ['(a) no locked return reads trace_state.restart']),
        ('an ungated stop', edit(TRACE, '    if sched.tracer_of(s) == 0 || trace_state.initial(s) != 1',
                                 '    if trace_state.initial(s) != 1'), ['(b) trace.initial_stop']),
        ('pending_stop unguarded', edit(SIGNAL, '        if trace_state.pend_sig(sched.self_slot()) != 0 {\n',
                                        '        if trace_state.pend_sig(sched.self_slot()) != 0 {\n        }\n'
                                        '        if sched.signal_waits() {\n'), ['(b) on_return calls trace.pending_stop']),
        ('a new trace call', edit(SIGNAL, '        let initial = trace.initial_stop(g)\n',
                                  '        let initial = trace.initial_stop(g)\n        let x = trace.exec_stop(g)\n'),
         ['(b) on_return calls trace.exec_stop']),
        ('no exit stop refusal', edit(SCHED, 'if ended_here() || owes_exit_stop() {', 'if ended_here() {'),
         ['(c) sched.permit_refusal does not call owes_exit_stop']),
    ]
    bad = []
    for name, files, want in cases:
        got = judge(files)
        if len(got) != len(want) or any(not g.startswith(w) for g, w in zip(sorted(got), sorted(want))):
            bad.append(f'{name}: {got}')
    if bad:
        print('FAIL RTRACE-STATIC-SELFTEST: ' + '; '.join(bad))
        return 1
    print(f'PASS RTRACE-STATIC-SELFTEST: {len(cases)} of {len(cases)} cases as expected')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    why = judge(tree(sys.argv[1]))
    print(f'FAIL RPERMIT-TRACE: {"; ".join(why)}' if why else
          'PASS RPERMIT-TRACE: the permit refuses on the trace words the locked return acts on without a tracer '
          f'({", ".join(ACTED)}) and on no other; every trace stop on_return calls is gated; owed exit stops refused')
    sys.exit(1 if why else 0)
