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
RPERMIT-NOTIFY  every put_field of a duty word (Thread.state, pend, gpend, tracer) in kernel/sched is declared, site by
  site (function, field, its ordinal there, its target), in DUTY_SITES with its class, and each class is checked:
  notify, a call of reach, reach_sent, poke or smp.resched after the write in the same function (the writer's
  notification, which is what delivers a duty an answer committed without: the commit before the revoke, or the
  store-buffering case); self, the target is cur() or bound by `let T = cur()` (the running thread itself); clear,
  the value is 0 or masks bits off (nothing owed); and for a target that runs on no other processor, checked by its
  shape: guarded, the write lies under a test that the target's state is one no running thread has (an enclosing
  if or while whose condition holds only then, the else of `slot_word(T, W_CPU) != 0`, or an earlier exit of an
  enclosing block unless it is so); callers, the target is the function's parameter and every call passes cur(), a
  guarded argument, or the caller's own parameter so checked in turn; fresh, a slot just taken (free_slot, or a scan
  to a FREE one); ended, end_others or process_ends of the target came first (end_others notifies); next, the
  thread this processor takes off its run queue (take_next); registered, kmain's waiter (S_WAITER, set only beside
  its own BLOCKED, cleared at the wake). quiet and tracer stay by stated reason only (the boot; a tracer word, which
  owes nothing to the call in flight). An undeclared site, a declared one gone, a changed target, or a class its
  check refuses is red: a new writer of a duty cannot appear without its notification, a checked shape or a reason.
RPERMIT-REACH  from kernel/fastcall's `answer` through every function it reaches in kernel/, no call answers the
  shootdown mailbox or can (tlb, klock, vm, sched's run_next/yield/block/switch: the idle loop is reached only through
  run_next or with interrupts on), enables interrupts
  (sync.enable, sync.irq_restore), frees or allocates (frames, heap), logs (log) or waits (sync.relax in a loop).
  The same from every other function that opens a permit (kernel/user's `goes_back`, a memory call's end).
  Four stated exceptions: tlb.owes_line (two words compared, no lock taken), klock.held_here (a read of this processor's hold word, no lock taken) and frames.hhdm (a
  read of the direct map's base, written once at boot; kernel/paging's walks and the clock answer's stores reach it)
  are allowed, and panic.* is not followed (a panic never returns: the kernel stops).
RPERMIT-KEYS  W_KEYS (the key buckets a thread's last locked call looked at, cleared only when its next one begins) is
  read only where it cannot be stale: every read of it is in a function that nothing kernel/interrupts' pax_interrupt
  calls before klock.enter reaches (the NMI, the shootdown's answer, ap_early, the dispatch: so under the lock),
  and either under a test that its slot is in state PIPE (its wait began in its current locked call) or of the running
  thread itself (`let s = cur()`, or a parameter every caller passes so bound). W_KEYS, slot_word and put_slot_word
  stay private to kernel/sched, pax_slot_words is named by no other kernel/ source, every slot word index is a named
  W_ constant, and no two of those share a value.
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
ALLOW = {'klock.held_here', 'frames.hhdm', 'tlb.owes_line'}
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
                         'sched.wait_and_repeat', 'sched.wait_child', 'sched.wait_key', 'sched.wait_lock', 'sched.wait_other')},
    'sched.clear': 'a slot being reset: not running',
    'sched.end_others': 'each sibling after its put_field to DEAD, which revokes',
    'sched.futex_wake': 'a parked futex waiter: not running',
    'sched.trace_exit_thread': 'a stopped tracee (state TRACED): not running',
    'sched.wake_sleepers': 'a sleeping, futex or pipe waiter past its deadline: not running',
}


# RPERMIT-NOTIFY: every duty write, read site by site (px259, 2026-12-23, at 54e52c5c8). (class, target, reason)
NOTIFY_CALL = re.compile(r'\b(?:reach|reach_sent|poke|smp\.resched)\(')
WAITER = 'a waiter made ready: blocked, so running on no processor'
DUTY_SITES = {
    'sched.raise_thread:pend#1': ('notify', 't', 'poke(l) reaches it if it runs elsewhere with the signal deliverable'),
    'sched.raise_group:gpend#1': ('notify', 'l', 'poke(l) reaches the signal\'s taker if it runs elsewhere'),
    'sched.end_others:state#1': ('notify', 't', 'reach(t) switches a running sibling off (kick)'),
    **{f'sched.{f}:state#1': ('self', 'c', 'the running thread itself') for f in (
        'preempt', 'switched', 'sleep_current', 'block_input', 'kick', 'yield', 'sleep', 'wait_down_to',
        'wait_pid_or_down', 'end_thread', 'vfork_wait', 'block_pipe_until', 'block_pipe_eintr', 'wait_child',
        'yield_current', 'futex_wait', 'park_current', 'suspend_current', 'resuspend', 'wait_and_repeat')},
    'sched.block_net:state#1': ('self', 'cur()', 'the running thread itself'),
    'sched.end_with:state#2': ('self', 'c', 'the running thread itself'),
    'sched.exec_alone:gpend#1': ('self', 'c', 'the running thread itself (it takes the leader\'s pending signals)'),
    'sched.take_signal:pend#1': ('self', 'c', 'the running thread itself, clearing the signal it takes'),
    'sched.trace_me:tracer#1': ('self', 'c', 'the running thread itself (PTRACE_TRACEME)'),
    'sched.clear:pend#1': ('clear', 's', 'a slot being reset'),
    'sched.clear:gpend#1': ('clear', 's', 'a slot being reset'),
    'sched.clear:tracer#1': ('clear', 's', 'a slot being reset'),
    'sched.process_ends:gpend#1': ('clear', 'l', 'the ending process\'s pending signals dropped'),
    'sched.discard:gpend#1': ('clear', 'l', 'signals discarded (ignored or continued)'),
    'sched.discard:pend#1': ('clear', 't', 'signals discarded (ignored or continued)'),
    'sched.take_signal:gpend#1': ('clear', 'l', 'the signal being taken'),
    'sched.zombie:tracer#1': ('clear', 's', 'a dead thread\'s tracer let go'),
    'sched.trace_release_owned:tracer#1': ('clear', 's', 'detach on the tracer\'s exit'),
    'sched.trace_death:tracer#1': ('clear', 's', 'detach on the tracer\'s death'),
    'sched.trace_detach:tracer#1': ('clear', 's', 'PTRACE_DETACH'),
    'sched.wake_urgent:state#1': ('callers', 's', WAITER),
    'sched.wake_timed:state#1': ('callers', 's', WAITER + ' (past its deadline)'),
    'sched.wake_sleepers:state#1': ('guarded', 'MAIN', 'the boot thread asleep'),
    'sched.run_next:state#1': ('next', 'n - 1', 'a queued thread of a stopped process, taken off the run queue'),
    'sched.run_next:state#2': ('next', 's', 'the thread this processor switches to: it runs here'),
    'sched.clear:state#1': ('quiet', 's', 'a slot being reset (FREE); its callers: start (the boot, every slot), reap '
                                          '(DEAD), a parent\'s end and trace_release_owned (ZOMBIE), zombie (a '
                                          'waited zombie, W_EXITED)'),
    'sched.start:state#1': ('quiet', 'MAIN', 'the boot, before any other processor runs'),
    'sched.start:state#2': ('quiet', 'IDLE', 'the boot, before any other processor runs'),
    'sched.reap:state#1': ('guarded', 's', 'an ended thread\'s slot (DEAD), held'),
    'sched.reap:state#2': ('guarded', 's', 'an ended thread\'s slot (DEAD), a zombie'),
    'sched.start_thread:state#1': ('fresh', 's', 'a new kernel thread'),
    'sched.wake_kmain:state#1': ('registered', 'w - 1', WAITER),
    'sched.thread_gone:state#1': ('registered', 'w - 1', WAITER + ' (for a thread\'s end)'),
    'sched.wake_waiter:state#1': ('guarded', 'p', WAITER + ' (a parent in wait4 or waitid)'),
    'sched.release_vfork:state#1': ('guarded', 'p', 'the vfork parent, waiting in VFORK'),
    'sched.end_with:state#1': ('ended', 'l', 'the leader, ended above by process_ends (end_others reached it) or held '
                                             'since its own exit'),
    'sched.exec_alone:state#1': ('ended', 'l', 'the old leader, ended above by end_others (which reached it)'),
    'sched.clone_current:state#1': ('fresh', 's', 'the new child'),
    'sched.clone_thread:state#1': ('fresh', 's', 'the new thread'),
    'sched.wake_obj:state#1': ('guarded', 's', WAITER + ' (a pipe or key waiter)'),
    'sched.retry_waiters:state#1': ('guarded', 's', WAITER + ' (a pipe waiter)'),
    'sched.interrupt:state#1': ('guarded', 't', 'its own guard writes only a thread in a waiting state (INPUT, PIPE, '
                                                'WAITING, SLEEPING, FUTEX, SUSPEND): poke\'s non-RUNNING target or '
                                                'wake_if_signalled\'s own caller, already set to wait'),
    'sched.unpark:state#1': ('guarded', 't', 'a STOPPED thread continued'),
    'sched.trace_resume:state#1': ('guarded', 's', 'a stopped tracee resumed'),
    'sched.trace_resume:state#2': ('guarded', 's', 'a stopped tracee resumed'),
    'sched.trace_exit_thread:state#1': ('callers', 's', 'a stopped tracee (from trace_resume)'),
    'sched.finish:state#1': ('callers', 'c', 'its one caller, exit, passes cur()'),
    'sched.trace_park:state#1': ('callers', 'c', 'its callers pass cur(), or a thread running nowhere: trace_group_exit '
                                                 'only when its W_CPU is 0 (else reach), release_vfork a VFORK or READY '
                                                 'parent, trace_resume a stopped tracee'),
    'sched.trace_inherit:tracer#1': ('tracer', 's', 'a new child inherits its parent\'s tracer'),
    'sched.trace_bind:tracer#1': ('tracer', 's', 'attach: owes nothing to a call in flight; a stop the tracer asks for '
                                                 'comes as a signal or an interrupt, which notifies'),
    'sched.exec_alone:tracer#1': ('tracer', 'u', 'the exec\'s own tracees renamed to its new thread id: traced before '
                                                 'and after'),
}


NONRUN = {'INPUT', 'PIPE', 'WAITING', 'SLEEPING', 'FUTEX', 'SUSPEND', 'BLOCKED', 'VFORK', 'STOPPED', 'TRACED', 'NET',
          'READY', 'DEAD', 'ZOMBIE', 'HELD', 'FREE'}  # states no running thread has (RUNNING is the one it has)
EXIT = re.compile(r'^(?:return\b|continue\b|panic\.fail\()')


def blank(text):
    """`text` with comments and string literals blanked (same length), so braces in them count for nothing."""
    out, i, n = list(text), 0, len(text)
    while i < n:
        if text.startswith('//', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
            out[i:j] = ' ' * (j - i)
            i = j
        elif text[i] == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            out[i:j + 1] = ' ' * (j + 1 - i)
            i = j + 1
        else:
            i += 1
    return ''.join(out)


def blocks(code):
    """[(open, close, header)] of every {...} in blanked `code`; header: the text from the last line break, `;`, `{` or
    `}` before the brace."""
    stack, out = [], []
    for i, ch in enumerate(code):
        if ch == '{':
            j = max(code.rfind('\n', 0, i), code.rfind(';', 0, i), code.rfind('{', 0, i), code.rfind('}', 0, i))
            stack.append((i, code[j + 1:i].strip()))
        elif ch == '}' and stack:
            o, h = stack.pop()
            out.append((o, i, h))
    return sorted(out)


def split_top(expr, op):
    """`expr` split at its top-level `op` (|| or &&)."""
    parts, depth, cur, i = [], 0, '', 0
    while i < len(expr):
        if expr[i] in '([':
            depth += 1
        elif expr[i] in ')]':
            depth -= 1
        if depth == 0 and expr.startswith(op, i):
            parts.append(cur.strip())
            cur, i = '', i + len(op)
            continue
        cur += expr[i]
        i += 1
    return parts + [cur.strip()]


def unwrap(expr):
    while expr.startswith('(') and expr.endswith(')') and len(split_top(expr[1:-1], '||')) >= 1:
        depth = 0
        for k, ch in enumerate(expr):
            depth += (ch == '(') - (ch == ')')
            if depth == 0 and k < len(expr) - 1:
                return expr
        expr = expr[1:-1].strip()
    return expr


def state_exprs(code, target):
    """The expressions that read `target`'s state: the field read and every `let V = …` of it."""
    f = f'field({target}, offset_of(Thread, state))'
    return {f} | set(re.findall(rf'\blet (\w+) = {re.escape(f)}', code))


def holds(cond, sx, target):
    """Whether `cond` holds only while the target runs on no processor: each top-level || alternative has a && part
    that is `S == X` with S its state and X a state no running thread has, or `slot_word(T, W_CPU) == 0`."""
    cond = unwrap(cond.strip())
    alts = split_top(cond, '||')
    if len(alts) > 1:
        return all(holds(a, sx, target) for a in alts)
    parts = split_top(cond, '&&')
    if len(parts) > 1:
        return any(holds(x, sx, target) for x in parts)
    m = re.fullmatch(r'(.+?) == (\w+)', cond)
    if m and m[1].strip() in sx and m[2] in NONRUN:
        return True
    return cond == f'slot_word({target}, W_CPU) == 0'


def fails_unless(cond, sx, target):
    """Whether an exit taken on `cond` leaves the target running on no processor: a top-level || alternative is
    `S != X` with X a state no running thread has, or `slot_word(T, W_CPU) != 0`."""
    for a in split_top(unwrap(cond.strip()), '||'):
        m = re.fullmatch(r'(.+?) != (\w+)', unwrap(a))
        if m and m[1].strip() in sx and m[2] in NONRUN or unwrap(a) == f'slot_word({target}, W_CPU) != 0':
            return True
    return False


def off_cpu(code, pos, target):
    """How the write at `pos` is guarded for `target` (a description), or ''."""
    sx = state_exprs(code[:pos], target)
    bs = blocks(code)
    inside = [b for b in bs if b[0] < pos < b[1]]
    for o, c, h in inside:
        m = re.match(r'(?:else )?(?:if|while) (.+)$', h, re.S)
        if m and holds(m[1], sx, target):
            return f'under `{h[:60]}`'
        if h == 'else':
            before = [b for b in bs if b[1] < o and code[b[1] + 1:o].strip() == 'else']
            if before and re.fullmatch(rf'if slot_word\({re.escape(target)}, W_CPU\) != 0', before[-1][2]):
                return 'in the else of a running test'
    scopes = [(-1, len(code))] + [(o, c) for o, c, _h in inside]
    for so, sc in scopes:
        for o, c, h in bs:
            if not (so < o and c < pos and c < sc):
                continue
            if any(x[0] < o and c < x[1] and so < x[0] for x in bs if x != (o, c, h)):
                continue  # not a direct child of this scope
            m = re.match(r'if (.+)$', h, re.S)
            if m and EXIT.match(code[o + 1:c].strip()) and fails_unless(m[1], sx, target):
                return f'after `{h[:60]}` exits'
    return ''


def callers_ok(fns, fname, index, depth=0):
    """[] when every call of sched's `fname` passes, at argument `index`, cur(), a guarded argument, or its caller's own
    parameter whose calls pass so in turn; else the reasons."""
    if depth > 3:
        return [f'{fname}: calls nested past three']
    why, calls = [], 0
    for (mod, name), body in sorted(fns.items()):
        code = blank(body)
        pat = rf'(?<![\w.]){fname}\(' if mod == 'sched' else rf'\bsched\.{fname}\('
        for m in re.finditer(pat, code):
            if code[:m.start()].rstrip().endswith('fn'):
                continue
            a = args(code, m.end())
            if index >= len(a):
                continue
            calls += 1
            arg = a[index]
            if arg == 'cur()' or re.search(rf'\blet {re.escape(arg)} = cur\(\)', code[:m.start()]):
                continue
            if re.fullmatch(r'\w+', arg) and off_cpu(code, m.start(), arg):
                continue
            params = re.match(r'(?:pub )?(?:export )?fn \w+\(([^)]*)\)', code)
            names = [x.split(':')[0].strip() for x in params[1].split(',')] if params and params[1].strip() else []
            if arg in names and mod == 'sched' and not re.search(rf'\b(?:let|var) {re.escape(arg)}\b|\b{re.escape(arg)} = ',
                                                                 code[:m.start()]):
                sub = callers_ok(fns, name, names.index(arg), depth + 1)
                if not sub:
                    continue
                why.append(f'{mod}.{name} calls {fname} with {arg}, neither cur() nor guarded (its own callers: '
                           + '; '.join(sub) + ')')
                continue
            why.append(f'{mod}.{name} calls {fname} with {arg}, neither cur() nor guarded')
    return why if calls else [f'no call of {fname} found']


def shape(fns, key, cls, target, body, end):
    """'' when the site's class holds by its shape, else why not."""
    code = blank(body)
    pos = end
    name = key.split(':')[0].split('.', 1)[1]
    if cls == 'guarded':
        return '' if off_cpu(code, pos, target) else f'{key}: target {target} is not under a test that it is not running'
    if cls == 'callers':
        params = re.match(r'(?:pub )?(?:export )?fn \w+\(([^)]*)\)', code)
        names = [x.split(':')[0].strip() for x in params[1].split(',')] if params and params[1].strip() else []
        if target not in names:
            return f'{key}: target {target} is not a parameter'
        why = callers_ok(fns, name, names.index(target))
        return f'{key}: ' + '; '.join(why) if why else ''
    if cls == 'fresh':
        pre = code[:pos]
        ok = re.search(rf'\blet {re.escape(target)} = free_slot\(\)', pre) or re.search(
            rf'while {re.escape(target)} < SLOTS && field\({re.escape(target)}, offset_of\(Thread, state\)\) != FREE', pre)
        return '' if ok else f'{key}: target {target} is not a slot just taken'
    if cls == 'ended':
        ok = re.search(rf'\b(?:end_others|process_ends)\({re.escape(target)},', code[:pos])
        return '' if ok else f'{key}: no end_others or process_ends of {target} before the write'
    if cls == 'next':
        pre = code[:pos]
        took = re.search(r'\b(?:var )?n = take_next\(\)', pre)
        ok = took and (target == 'n - 1' or re.search(rf'\blet {re.escape(target)} = if n == 0 \{{ idle_slot\(\) \}} '
                                                      r'else \{ n - 1 \}', pre))
        return '' if ok else f'{key}: target {target} is not the thread taken off this processor\'s run queue'
    if cls == 'registered':
        ok = target == 'w - 1' and re.search(r'\blet w = sv\(S_WAITER\)', code[:pos]) and \
            re.search(r'put_sv\(S_WAITER, 0\)', code[pos:])
        if not ok:
            return f'{key}: not S_WAITER\'s slot, cleared after the wake'
        for (mod, fn), b in fns.items():
            for m in re.finditer(r'put_sv\(S_WAITER, (\w+) \+ 1\)', blank(b)):
                v = m[1]
                rest = blank(b)[m.end():]
                if not (re.search(rf'\blet {v} = cur\(\)', blank(b)[:m.start()]) and
                        re.search(rf'put_field\({v}, offset_of\(Thread, state\), BLOCKED\)', rest)):
                    return f'{key}: {mod}.{fn} sets S_WAITER to a slot not its own BLOCKED self'
        return ''
    return ''


def duty_sites(fns):
    """[(key, target, value, body, end)] for every put_field of a duty word in kernel/sched."""
    out = []
    for (mod, name), body in sorted(fns.items()):
        if mod != 'sched' or name in ('put_field', 'revoke_written'):
            continue
        seen = {}
        for m in re.finditer(r'\bput_field\(', body):
            a = args(body, m.end())
            d = re.fullmatch(r'offset_of\(Thread, (state|pend|gpend|tracer)\)', a[1]) if len(a) == 3 else None
            if d:
                seen[d[1]] = seen.get(d[1], 0) + 1
                out.append((f'sched.{name}:{d[1]}#{seen[d[1]]}', a[0], a[2], body, m.end()))
    return out


def notify(fns, table=None):
    """RPERMIT-NOTIFY's reasons (empty: green) and the count by class."""
    table = DUTY_SITES if table is None else table
    why, count = [], {}
    sites = duty_sites(fns)
    for key, target, value, body, end in sites:
        if key not in table:
            why.append(f'{key} (target {target}) writes a duty word and is not declared: its notification or a reason')
            continue
        cls, want, _reason = table[key]
        count[cls] = count.get(cls, 0) + 1
        if target != want:
            why.append(f'{key} writes target {target}, declared {want}')
        elif cls == 'notify' and not NOTIFY_CALL.search(body[end:]):
            why.append(f'{key}: no reach, reach_sent, poke or smp.resched after the write')
        elif cls == 'self' and target != 'cur()' and not re.search(rf'\blet {re.escape(target)} = cur\(\)', body):
            why.append(f'{key}: target {target} is not bound to cur()')
        elif cls == 'clear' and value != '0' and '& !' not in value:
            why.append(f'{key}: value {value} does not clear')
        elif cls in ('guarded', 'callers', 'fresh', 'ended', 'next', 'registered'):
            w = shape(fns, key, cls, target, body, end)
            if w:
                why.append(w)
    gone = sorted(set(table) - {k for k, *_ in sites})
    why += [f'{k} declared but no longer written' for k in gone]
    return why, count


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
            if c not in ('field', 'duty', 'put_field') and not inside_put:
                why.append(f'(P1) {mod}.{name} uses Thread.{d[1]} outside field, duty and put_field')
        poke = re.search(r'percpu\.put_poked\(record\(\w+\), 1\)', body) if mod == 'smp' else None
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
    openers = [k for k, b in sorted(fns.items()) if 'sched.permit_open(' in b]  # a memory call's end opens one too
    seen, todo, why = set(), [('fastcall', 'answer')] + [k for k in openers if k != ('fastcall', 'answer')], []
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


SLOTCALL = re.compile(r'(?<![\w.])(put_)?slot_word\(')
PIPETEST = r'(?:field\({s}, offset_of\(Thread, state\)\)|{v}) == PIPE'


def args(text, start):
    """The top-level arguments of the call whose `(` is at text[start - 1]."""
    out, depth, cur = [], 0, ''
    for ch in text[start:]:
        if ch == ')' and depth == 0:
            return out + [cur.strip()]
        if ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
            continue
        depth += (ch == '(') - (ch == ')')
        cur += ch
    return out + [cur.strip()]


def pipe_test(body, s):
    """The pattern of a test that slot `s` is in state PIPE (its state read inline or through a `let`)."""
    v = re.search(rf'let (\w+) = field\({re.escape(s)}, offset_of\(Thread, state\)\)', body)
    return re.compile(PIPETEST.format(s=re.escape(s), v=re.escape(v[1]) if v else '(?!x)x'))


def guarded(body, pos, s):
    """A read at `pos` of slot `s`'s W_KEYS lies inside `if <a PIPE test of s, no ||> {`, on its line or enclosing it."""
    test = pipe_test(body, s)
    line_start = body.rfind('\n', 0, pos) + 1
    m = re.search(r'\bif ([^{}]*)\{\s*$', body[line_start:pos])
    if m and test.search(m[1]) and '||' not in m[1]:
        return True
    lines = body[:line_start].splitlines()
    ind = len(body[line_start:]) - len(body[line_start:].lstrip(' '))
    for ln in reversed(lines):
        if not ln.strip():
            continue
        li = len(ln) - len(ln.lstrip(' '))
        if li >= ind:
            continue
        ind = li
        m = re.match(r'\s*if (.*)\{\s*$', ln)
        if m and test.search(m[1]) and '||' not in m[1]:
            return True
    return False


def own(fns, mod, name, s):
    """Slot `s` in mod.name is the running thread: `let s = cur()`, or a parameter every caller passes so bound."""
    body = fns[(mod, name)]
    if re.search(rf'let {re.escape(s)} = cur\(\)', body):
        return True
    sig = re.match(r'[^(]*\(([^)]*)\)', body)
    params = [a.split(':')[0].strip() for a in sig[1].split(',')] if sig and sig[1].strip() else []
    if s not in params:
        return False
    k, callers = params.index(s), 0
    for (m2, n2), b in fns.items():
        pat = rf'(?<![\w.]){name}\(' if m2 == mod else rf'(?<![\w.]){mod}\.{name}\('
        for c in re.finditer(pat, b):
            if (m2, n2) == (mod, name) and c.start() == b.find(name + '('):
                continue  # the signature
            a = args(b, c.end())
            v = a[k] if k < len(a) else ''
            if v != 'cur()' and not re.search(rf'let {re.escape(v)} = cur\(\)', b):
                return False
            callers += 1
    return callers > 0


def lockless(fns):
    """{function: the root it is reached from} for every call pax_interrupt makes before klock.enter (or, in a tree
    without kernel/interrupts, fastcall.answer alone), followed through every function it reaches in kernel/."""
    pi = fns.get(('interrupts', 'pax_interrupt'))
    if pi and 'klock.enter(' in pi:
        head = pi[pi.index('{') + 1:pi.index('klock.enter(')]
        roots = [(m[1], m[2]) if m[2] else ('interrupts', m[1])
                 for m in re.finditer(r'(?<![\w.])([a-z_]\w*)(?:\.([a-z_]\w*))?\s*\(', head)]
    else:
        roots = [('fastcall', 'answer')]
    seen = {}
    for root in roots:
        todo = [root]
        while todo:
            mod, name = todo.pop()
            if (mod, name) in seen or (mod, name) not in fns or mod == 'panic':
                continue
            seen[(mod, name)] = f'{root[0]}.{root[1]}'
            body = fns[(mod, name)]
            inner = body[body.index('{') + 1:] if '{' in body else ''
            for m in re.finditer(r'(?<![\w.])([a-z_]\w*)(?:\.([a-z_]\w*))?\s*\(', inner):
                todo.append((m[1], m[2]) if m[2] else (mod, m[1]))
    return {f'{m}.{n}': r for (m, n), r in seen.items()}


def keys(fns, files):
    why, ok = [], []
    sched = files.get('kernel/sched/sched.lu', '')
    for pat, what in ((r'^pub const W_KEYS\b', 'W_KEYS is pub'), (r'^pub fn slot_word\(', 'slot_word is pub'),
                      (r'^pub fn put_slot_word\(', 'put_slot_word is pub')):
        if re.search(pat, sched, re.M):
            why.append(f'(K) {what}: a reader outside kernel/sched would escape this census')
    for path, text in sorted(files.items()):
        if path != 'kernel/sched/sched.lu' and 'pax_slot_words' in text:
            why.append(f'(K) {path} names pax_slot_words')
    consts = dict(re.findall(r'^(?:pub )?const (W_[A-Z]+): u64 = (\d+)', sched, re.M))
    used = {}
    unlocked = lockless(fns)
    for (mod, name), body in sorted(fns.items()):
        if mod == 'sched' and name in ('slot_word', 'put_slot_word'):
            continue
        for m in SLOTCALL.finditer(body):
            a = args(body, m.end())
            idx = a[1] if len(a) > 1 else ''
            if idx not in consts:
                why.append(f'(K) {mod}.{name} indexes a slot word by {idx!r}, not a named W_ constant of kernel/sched')
                continue
            used[idx] = consts[idx]
            if idx != 'W_KEYS' or m[1]:
                continue
            s, at = a[0], f'{mod}.{name}'
            if at in unlocked:
                why.append(f'(K) {at} reads W_KEYS of {s} before the lock (reached from {unlocked[at]})')
            elif guarded(body, m.start(), s):
                ok.append(f'{at} (PIPE)')
            elif own(fns, mod, name, s):
                ok.append(f'{at} (own)')
            else:
                why.append(f'(K) {at} reads W_KEYS of {s}: not under a PIPE test, not the running thread\'s own')
    vals = {}
    for k, v in sorted(used.items()):
        vals.setdefault(v, []).append(k)
    why += [f'(K) slot word indexes {", ".join(ks)} share the value {v}' for v, ks in sorted(vals.items()) if len(ks) > 1]
    return why, ok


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
    percpu.put_poked(record(i), 1)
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


KEYS_GOOD = '''const W_KEYS: u64 = 2
const W_CPU: u64 = 3
fn slot_word(s: u64, i: u64) -> u64 {
    r(s, i)
}
fn put_slot_word(s: u64, i: u64, v: u64) {
    w(s, i, v)
}
pub fn wake_obj(k: u64) {
    var s: u64 = 1
    while s < 9 {
        if field(s, offset_of(Thread, state)) == PIPE {
            let w = slot_word(s, W_KEYS)
            x(w)
        }
        s += 1
    }
}
pub fn wake_input() {
    let st = field(s, offset_of(Thread, state))
    let w = if st == PIPE { slot_word(s, W_KEYS) } else { 0 }
}
fn settle_keys(c: u64) {
    let w = slot_word(c, W_KEYS)
}
pub fn block_pipe_until(f: u64) {
    let c = cur()
    settle_keys(c)
}
pub fn wait_key(i: u64) {
    let c = cur()
    put_slot_word(c, W_KEYS, slot_word(c, W_KEYS) | i)
}
pub fn where(s: u64) -> u64 {
    slot_word(s, W_CPU)
}
'''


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
        ('the direct map\'s base read', edit('kernel/fastcall/fastcall.lu', '    0\n}', '    frames.hhdm()\n    0\n}'), [], []),
        ('a frame allocated', edit('kernel/fastcall/fastcall.lu', '    0\n}', '    frames.alloc()\n    0\n}'), [], ['fastcall.answer -> frames.alloc']),
        ('another opener that logs', {**GOOD, 'kernel/user/user.lu': 'fn back(f: u64) -> bool {\n    let s = sched.permit_open()\n    log.line("x")\n    s != 0\n}\n'}, [], ['user.back -> log.line']),
        ('another opener, clean', {**GOOD, 'kernel/user/user.lu': 'fn back(f: u64) -> bool {\n    let s = sched.permit_open()\n    !tlb.owes_line() && s != 0\n}\n'}, [], []),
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
        ('the revoke after the POKED store', edit('kernel/smp/smp.lu', '    percpu.revoke(record(i), 0)\n    percpu.put_poked(record(i), 1)\n',
                                                  '    percpu.put_poked(record(i), 1)\n    percpu.revoke(record(i), 0)\n'), ['(P2) smp.reach'], []),
    ]
    ks = GOOD['kernel/sched/sched.lu'] + KEYS_GOOD
    kgood = {**GOOD, 'kernel/sched/sched.lu': ks}

    def kedit(old, new, path='kernel/sched/sched.lu'):
        f = dict(kgood)
        assert f[path].count(old) == 1, old
        f[path] = f[path].replace(old, new)
        return f
    kcases = [
        ('keys green', kgood, []),
        ('an unguarded reader', {**kgood, 'kernel/sched/sched.lu': ks + 'pub fn peek(s: u64) -> u64 {\n    slot_word(s, W_KEYS)\n}\n'},
         ['(K) sched.peek reads W_KEYS of s: not under']),
        ('a read in the else branch', kedit('            let w = slot_word(s, W_KEYS)\n            x(w)\n        }\n',
                                            '            x(0)\n        } else {\n            let w = slot_word(s, W_KEYS)\n        }\n'),
         ['(K) sched.wake_obj reads W_KEYS of s: not under']),
        ('a guard with ||', kedit('== PIPE {\n', '== PIPE || s == 1 {\n'), ['(K) sched.wake_obj reads W_KEYS of s: not under']),
        ('a guard on another slot', kedit('if field(s, offset_of(Thread, state)) == PIPE {', 'if field(t, offset_of(Thread, state)) == PIPE {'),
         ['(K) sched.wake_obj reads W_KEYS of s: not under']),
        ('a reader the dispatch reaches', {**kedit('    jdue.get()\n', '    let c = cur()\n    jdue.get() + slot_word(c, W_KEYS)\n',
                                                   'kernel/sched/refusal.lu'),
                                           'kernel/fastcall/fastcall.lu': GOOD['kernel/fastcall/fastcall.lu'].replace(
                                               '    let ok = sched.permit_open()\n', '    let ok = sched.permit_refusal(0)\n')},
         ['(K) sched.permit_refusal reads W_KEYS of c before the lock']),
        ('a caller passing another slot', kedit('    settle_keys(c)\n', '    settle_keys(f)\n'),
         ['(K) sched.settle_keys reads W_KEYS of c: not under']),
        ('W_KEYS made pub', kedit('\nconst W_KEYS', '\npub const W_KEYS'), ['(K) W_KEYS is pub']),
        ('a literal index', {**kgood, 'kernel/sched/sched.lu': ks + 'fn odd(s: u64) -> u64 {\n    slot_word(s, 2)\n}\n'},
         ["(K) sched.odd indexes a slot word by '2'"]),
        ('two indexes of one value', {**kgood, 'kernel/sched/sched.lu': ks + 'const W_ALIAS: u64 = 2\n'
                                      'fn odd(s: u64) -> u64 {\n    let c = cur()\n    slot_word(c, W_ALIAS)\n}\n'},
         ['(K) slot word indexes W_ALIAS, W_KEYS share the value 2']),
        ('a reader the NMI reaches', {**kgood, 'kernel/interrupts/interrupts.lu':
                                      'export fn pax_interrupt(f: u64) -> u64 {\n    if v == 2 {\n        nmi(f)\n'
                                      '        return f\n    }\n    let a = fastcall.answer(f)\n    let fresh = klock.enter()\n'
                                      '    sched.wake_input()\n    f\n}\nfn nmi(f: u64) {\n    sched.wake_obj(1)\n}\n'},
         ['(K) sched.wake_obj reads W_KEYS of s before the lock (reached from interrupts.nmi)']),
        ('the words named elsewhere', {**kgood, 'kernel/files/files.lu': 'extern "c" let pax_slot_words: *u64\n'},
         ['(K) kernel/files/files.lu names pax_slot_words']),
    ]
    nsched = (
        'pub fn raise(t: u64) {\n    put_field(t, offset_of(Thread, pend), field(t, offset_of(Thread, pend)) | 1)\n'
        '    put_info(t)\n    poke(l)\n}\n'
        'fn nap() {\n    let c = cur()\n    put_field(c, offset_of(Thread, state), SLEEPING)\n}\n'
        'fn drop(t: u64) {\n    put_field(t, offset_of(Thread, pend), field(t, offset_of(Thread, pend)) & !1)\n}\n'
        'fn wake(s: u64) {\n    put_field(s, offset_of(Thread, state), READY)\n}\n'
        'fn wake_all(l: u64) {\n    var t: u64 = 1\n    while t < 9 {\n'
        '        if field(t, offset_of(Thread, lead)) == l && field(t, offset_of(Thread, state)) == STOPPED {\n'
        '            put_field(t, offset_of(Thread, state), READY) // a guard\n        }\n        t += 1\n    }\n}\n'
        'fn resume(s: u64) {\n    if s >= 9 || field(s, offset_of(Thread, state)) != TRACED { return }\n'
        '    put_field(s, offset_of(Thread, state), READY)\n}\n'
        'fn ready(s: u64) {\n    put_field(s, offset_of(Thread, state), READY)\n}\n'
        'fn wake_net() {\n    var s: u64 = 1\n    while s < 9 {\n'
        '        let st = field(s, offset_of(Thread, state))\n        if st == NET || st == PIPE {\n'
        '            ready(s)\n        }\n        s += 1\n    }\n}\n'
        'fn park_other(t: u64) {\n    if slot_word(t, W_CPU) != 0 {\n        reach(t)\n    } else {\n'
        '        ready(t)\n    }\n}\n'
        'fn self_ready() {\n    let c = cur()\n    ready(c)\n}\n'
        'fn spawn() {\n    let s = free_slot()\n    put_field(s, offset_of(Thread, state), READY)\n}\n'
        'fn end_all(l: u64) {\n    end_others(l, 0, 0)\n    put_field(l, offset_of(Thread, state), DEAD)\n}\n'
        'fn wait_floor() {\n    let c = cur()\n    put_sv(S_WAITER, c + 1)\n'
        '    put_field(c, offset_of(Thread, state), BLOCKED)\n}\n'
        'fn gone() {\n    let w = sv(S_WAITER)\n    if w != 0 {\n        put_field(w - 1, offset_of(Thread, state), READY)\n'
        '        put_sv(S_WAITER, 0)\n    }\n}\n')
    ntable = {'sched.raise:pend#1': ('notify', 't', 'r'), 'sched.nap:state#1': ('self', 'c', 'r'),
              'sched.drop:pend#1': ('clear', 't', 'r'), 'sched.wake:state#1': ('quiet', 's', 'r'),
              'sched.wake_all:state#1': ('guarded', 't', 'r'), 'sched.resume:state#1': ('guarded', 's', 'r'),
              'sched.ready:state#1': ('callers', 's', 'r'), 'sched.spawn:state#1': ('fresh', 's', 'r'),
              'sched.end_all:state#1': ('ended', 'l', 'r'), 'sched.wait_floor:state#1': ('self', 'c', 'r'),
              'sched.gone:state#1': ('registered', 'w - 1', 'r')}

    def nedit(old, new):
        return {'kernel/sched/sched.lu': nsched.replace(old, new, 1)}
    ncases = [
        ('notify: green', {'kernel/sched/sched.lu': nsched}, []),
        ('notify: the raise without its poke (a lost signal)', nedit('    poke(l)\n', ''),
         ['sched.raise:pend#1: no reach']),
        ('notify: the poke before the write',
         {'kernel/sched/sched.lu': nsched.replace('pub fn raise(t: u64) {\n', 'pub fn raise(t: u64) {\n    poke(l)\n', 1)
          .replace('    put_info(t)\n    poke(l)\n', '    put_info(t)\n', 1)}, ['sched.raise:pend#1: no reach']),
        ('notify: a new duty writer with no notification', nedit(
            '    put_field(s, offset_of(Thread, state), READY)\n',
            '    put_field(s, offset_of(Thread, state), READY)\n    put_field(s, offset_of(Thread, gpend), 4)\n'),
         ['sched.wake:gpend#1 (target s) writes a duty word and is not declared']),
        ('notify: a second pend write in the raise', nedit('    put_info(t)\n', '    put_info(t)\n    put_field(t, offset_of('
                                                         'Thread, pend), 2)\n'),
         ['sched.raise:pend#2 (target t) writes a duty word and is not declared']),
        ('notify: a self write of another thread', nedit('    let c = cur()\n', '    let c = next()\n'),
         ['sched.nap:state#1: target c is not bound to cur()']),
        ('notify: a clear that sets', nedit('& !1)', '| 1)'), ['sched.drop:pend#1: value']),
        ('notify: the target changed', nedit('    put_field(s, offset_of(Thread, state), READY)',
                                             '    put_field(s + 1, offset_of(Thread, state), READY)'),
         ['sched.wake:state#1 writes target s + 1, declared s']),
        ('notify: a declared writer gone', nedit('fn wake(s: u64) {\n    put_field(s, offset_of(Thread, state), READY)\n',
                                                 'fn wake(s: u64) {\n    x(s)\n'),
         ['sched.wake:state#1 declared but no longer written']),
        ('shape: a guard removed (wake_all writes every thread of the group)',
         nedit(' && field(t, offset_of(Thread, state)) == STOPPED {', ' {'),
         ['sched.wake_all:state#1: target t is not under a test that it is not running']),
        ('shape: a guard that admits a running thread', nedit('== STOPPED {', '!= READY {'),
         ['sched.wake_all:state#1: target t is not under a test']),
        ('shape: one alternative of the guard unguarded', nedit('if st == NET || st == PIPE {', 'if st == NET || x == 1 {'),
         ['sched.ready:state#1: sched.wake_net calls ready with s, neither cur() nor guarded']),
        ('shape: an early exit removed', nedit('    if s >= 9 || field(s, offset_of(Thread, state)) != TRACED { return }\n', ''),
         ['sched.resume:state#1: target s is not under a test']),
        ('shape: an early exit that falls through', nedit('!= TRACED { return }', '!= TRACED { x() }'),
         ['sched.resume:state#1: target s is not under a test']),
        ('shape: the running branch, not the else', nedit('        reach(t)\n    } else {\n        ready(t)\n',
                                                          '        ready(t)\n    } else {\n        reach(t)\n'),
         ['sched.ready:state#1: sched.park_other calls ready with t, neither cur() nor guarded']),
        ('shape: a caller passing another thread', nedit('    let c = cur()\n    ready(c)\n', '    let c = next()\n    ready(c)\n'),
         ['sched.ready:state#1: sched.self_ready calls ready with c, neither cur() nor guarded']),
        ('shape: not a fresh slot', nedit('let s = free_slot()', 'let s = pick()'),
         ['sched.spawn:state#1: target s is not a slot just taken']),
        ('shape: not ended first', nedit('    end_others(l, 0, 0)\n', ''),
         ['sched.end_all:state#1: no end_others or process_ends of l before the write']),
        ('shape: a waiter registered without its BLOCKED', nedit('    put_field(c, offset_of(Thread, state), BLOCKED)\n', ''),
         ['sched.wait_floor:state#1 declared but no longer written',
          "sched.gone:state#1: sched.wait_floor sets S_WAITER to a slot not its own BLOCKED self"]),
        ('shape: a wake that leaves S_WAITER set', nedit('        put_sv(S_WAITER, 0)\n', ''),
         ["sched.gone:state#1: not S_WAITER's slot, cleared after the wake"]),
    ]
    bad = []
    for name, files, wn in ncases:
        n, _count = notify(functions(files), ntable)
        if len(n) != len(wn) or not all(any(x.startswith(w) for x in n) for w in wn):
            bad.append(f'{name}: {n}')
    for name, files, wk in kcases:
        k, ok = keys(functions(files), files)
        if len(k) != len(wk) or not all(any(x.startswith(w) for x in k) for w in wk) or (not wk and len(ok) != 4):
            bad.append(f'{name}: {k} {ok}')
    for name, files, wp, wr, *tc in cases:
        p, r = judge(files, tc[0] if tc else None)
        okp = len(p) == len(wp) and all(any(x.startswith(w) for x in p) for w in wp)
        okr = len(r) == len(wr) and all(any(x.startswith(w) for x in r) for w in wr)
        if not (okp and okr):
            bad.append(f'{name}: {p} {r}')
    if bad:
        print('FAIL RPERMIT-STATIC-SELFTEST: ' + '; '.join(bad))
        return 1
    total = len(cases) + len(kcases) + len(ncases)
    print(f'PASS RPERMIT-STATIC-SELFTEST: {total} of {total} cases as expected')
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
          f'PASS RPERMIT-REACH: {len(seen)} functions reached from fastcall.answer and every other opener of a permit, none answers the mailbox, enables '
          'interrupts, frees, allocates, logs or waits')
    kwhy, kok = keys(fns, tree(sys.argv[1]))
    print(f'FAIL RPERMIT-KEYS: ' + '; '.join(kwhy) if kwhy else
          f'PASS RPERMIT-KEYS: {len(kok)} reads of W_KEYS, each under the lock and never stale: ' + ', '.join(kok))
    nwhy, ncount = notify(fns)
    print(f'FAIL RPERMIT-NOTIFY: ' + '; '.join(nwhy) if nwhy else
          f'PASS RPERMIT-NOTIFY: {sum(ncount.values())} duty writes, each declared: ' +
          ', '.join(f'{ncount[c]} {c}' for c in ('notify', 'self', 'clear', 'guarded', 'callers', 'fresh', 'ended',
                                                    'next', 'registered', 'quiet', 'tracer') if c in ncount) +
          ' (each class checked by its shape but quiet and tracer, by their reasons)')
    sys.exit(1 if p or rwhy or kwhy or nwhy else 0)
