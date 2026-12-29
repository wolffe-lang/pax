#!/usr/bin/env python3
# tests/mpx6-smp.d/ret-census.py: RET-CENSUS. The return's fast way (kernel/signal's `on_return` skips its walk when
# the running thread is untraced and its return word and its process's read clear) is right only if every write
# that can give one of the walk's checks something to find marks a word first. The census reads kernel/**/*.lu with
# comments and strings blanked and keeps no list of write sites. Each run it derives the following itself.
#   1. on_return's calls. Every call in its body has a role in CALLS (a new call is red until given one). The fast
#      check comes after `ended_here` and before every check, and returns `restart_fixup`. `ret_clear` comes after
#      every check, just before a `return restart_fixup`. Each "traced" check starts by returning 0 for an untraced
#      thread, and `ret_fast` reads `tracer`, so a traced thread always walks.
#   2. What the checks read. Every "check" call is followed through every function it calls, in any module, and each
#      Thread field (`offset_of(Thread, F)`) and TraceState field (`offset_of(TraceState, F)`) met on the way is
#      collected. A (check, field) pair is watched unless COVERED gives it a reason, so a check that starts reading
#      a new field makes that field watched with no edit here. Any other state a check reaches is red unless OUTSIDE
#      gives it a reason: a function of a module but these three, a scheduler word (`sv(S_X)`), or a raw read
#      outside the named accessors (RAW_OK). A failure path (NO_DESCEND) is not followed: it never returns.
#   3. Every write of a watched field. Thread fields are kernel/sched's alone: every `put_field`/`store_field` there
#      names `offset_of(Thread, F)`, a watched field is otherwise met only as `field`'s or `lw`'s offset, and the
#      table is reached raw only by RAW_THREADS. TraceState fields are kernel/trace_state's alone: they are written
#      only by its `put` (and `clear`'s zeroes), and each of its functions is read for the fields it writes and the
#      parameter that carries each value; every call of such a function elsewhere is a write.
#   4. Every write that can give a check work is followed in its own block, before any return, break or continue,
#      by `ret_mark(X)` or `ret_mark_group(X)`, X the written slot as the write spells it. A field in THREAD_SCOPED
#      takes either; any other watched field takes `ret_mark_group`, which marks the whole process. A write takes
#      work away, and needs no mark, only by a value form: zero for a field in ZERO_NONE that no check compares
#      `== 0`; bits cleared from the field's own value for a field in SELF_CLEAR; for rst a W_ value other than
#      W_SUSPEND while every check reads rst only as `== W_SUSPEND`. A write of sigmask may instead be followed at once by
#      the mark under one condition, spelt as PENDING spells it: a signal is pending for the written thread or its
#      process. With none pending no mask lets one through, and a signal raised later marks for itself.
#   5. The words. `pax_ret_words` is named only in kernel/sched's `ret_word`, `put_ret_word` and its extern;
#      `put_ret_word` is called only by `ret_mark`, `ret_mark_group` and `ret_clear`; `ret_clear` only by on_return.
# Usage: ret-census.py ROOT (exit 1 when red) | --selftest.
import pathlib
import re
import sys

CALLS = {  # on_return's calls: ahead of the fast way, the fast way, a check, a traced-only check, or an action
    'sched.ended_here': 'ahead', 'sched.leave_ended': 'ahead',
    'sched.ret_fast': 'fast', 'sched.ret_clear': 'fast',
    'sched.owes_exit_stop': 'check', 'trace_state.inject_sig': 'check', 'sched.kill_pending': 'check',
    'sched.signal_waits': 'check', 'sched.self_parks': 'check', 'trace_state.pend_sig': 'check',
    'sched.self_suspended': 'check',
    'trace.initial_stop': 'traced', 'trace.interrupt_stop': 'traced',
    'sched.self_slot': 'action', 'sched.take_exit_stop': 'action', 'trace_state.set_inject_sig': 'action',
    'sched.park_current': 'action', 'trace.pending_stop': 'action', 'sched.resuspend': 'action',
    'sched.mm_gate': 'action', 'sched.take_signal': 'action', 'sched.tracer_of': 'action',
    'trace.signal_stop': 'action',
    'klock.stray_stack': 'action',  # whose stack this is: only whether a delivery may wait off the kernel lock
    'word': 'action', 'inject': 'action', 'act': 'action', 'origin': 'action', 'restart_fixup': 'action',
}
COVERED = {  # (check, field): why no write of the field can give that check work the words do not show
    ('sched.owes_exit_stop', 'state'): 'the running thread past ended_here, checked ahead of the fast way, is RUNNING',
    ('sched.signal_waits', 'state'): 'read of other threads by taker, which decides only while the leader\'s gpend '
                                     'is not zero, and ret_clear keeps the process\'s word set while it is not',
    ('sched.signal_waits', 'tgid'): 'the thread\'s own is set where the thread is made, which marks it; other threads\' '
                                    'are taker\'s, only while gpend is not zero',
    ('sched.signal_waits', 'pid'): 'as state: taker\'s, only while gpend is not zero',
    ('sched.signal_waits', 'lead'): 'ret_fast reads the process\'s word through the same lead',
    ('sched.kill_pending', 'lead'): 'ret_fast reads the process\'s word through the same lead',
    ('sched.self_parks', 'lead'): 'ret_fast reads the process\'s word through the same lead',
    ('sched.self_parks', 'tgid'): 'read only while the leader\'s stopped is 1, and ret_clear keeps the process\'s '
                                  'word set while it is',
    ('sched.self_suspended', 'ssold'): 'the mask the walk restores, a value read once rst says W_SUSPEND',
}
OUTSIDE = {  # state outside Thread and TraceState a check reaches: why no change of it can give that check work
    'percpu.current': 'the running thread\'s slot, the one the fast check reads the words of',
    'testwords.stop_held': 'a test kernel\'s stop hold (never as shipped: the stub says no), read by self_parks only '
                           'while the leader\'s stopped is 1, when ret_clear keeps the process\'s word set',
    'sv.S_STARTED': 'the scheduler started: set once, before any thread returns to ring 3',
    'sv.S_TOP': 'one past the highest slot in use: taker\'s range, read only while gpend is not zero',
}
NO_DESCEND = {'panic'}  # a failure path: it never returns into a check's answer
RAW_OK = {'sched.field', 'sched.duty', 'sched.sv', 'trace_state.get', 'trace_state.address'}  # the accessors whose reads are named
THREAD_SCOPED = {'pend', 'sigmask', 'rst', 'TraceState.inject_sig', 'TraceState.pend_sig',
                 'TraceState.exit_pending'}
ZERO_NONE = {'pend', 'gpend', 'stopped', 'rst', 'TraceState.inject_sig', 'TraceState.pend_sig',
             'TraceState.exit_pending'}
SELF_CLEAR = {'pend', 'gpend'}
READERS = ('field', 'lw', 'duty')  # duty: `field` loaded atomically, for a word another processor may be storing
RAW_THREADS = {'field', 'duty', 'store_field', 'start', 'name_at'}  # start: the layout check's size; name_at: xname0's address
WORD_FNS = {'ret_word', 'put_ret_word'}
WORD_WRITERS = {'ret_mark', 'ret_mark_group', 'ret_clear'}
KEYWORDS = {'if', 'while', 'return', 'for', 'match', 'fn', 'let', 'var', 'else', 'unsafe', 'size_of', 'offset_of'}
CALL_RE = re.compile(r'(?<![\w.])(?:(\w+)\.)?(\w+)\(')


def code_only(text):
    """Comments and string literals blanked, line breaks kept."""
    pat = r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"'
    return re.sub(pat, lambda m: ''.join('\n' if c == '\n' else ' ' for c in m[0]), text)


def word_at(text, i, word):
    return text.startswith(word, i) and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in '_.'))


class Src:
    def __init__(self, path, text):
        self.path, self.text = path, text
        self.mod = pathlib.PurePosixPath(path).parent.name
        self.clean = code_only(text)
        self.fns = []  # (name, start offset, end offset, params)
        head = re.compile(r'(?:pub\s+)?(?:export\s+)?fn\s+(\w+)\s*\(([^)]*)\)')
        depth, i, n = 0, 0, len(self.clean)
        while i < n:
            if depth == 0 and (i == 0 or self.clean[i - 1] in '\n '):
                m = head.match(self.clean, i)
                if m:
                    end, d = self.clean.find('{', m.end()), 0
                    while end < n:
                        d += {'{': 1, '}': -1}.get(self.clean[end], 0)
                        if d == 0:
                            break
                        end += 1
                    params = [p.split(':')[0].strip() for p in m[2].split(',') if p.strip()]
                    self.fns.append((m[1], i, end, params))
                    i = end + 1
                    continue
            depth += {'{': 1, '}': -1}.get(self.clean[i], 0)
            i += 1

    def line(self, i):
        return self.clean.count('\n', 0, i) + 1

    def fn_at(self, i):
        for f in self.fns:
            if f[1] <= i <= f[2]:
                return f
        return (None, 0, 0, [])

    def body(self, name):
        for f in self.fns:
            if f[0] == name:
                return self.clean[f[1]:f[2] + 1]
        return None


def args_at(text, i):
    """The arguments of the call whose opening parenthesis is at i - 1."""
    depth, cur, out = 1, '', []
    while i < len(text):
        ch = text[i]
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
            if depth == 0:
                break
        if ch == ',' and depth == 1:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
        i += 1
    out.append(' '.join(cur.split()))
    return [' '.join(a.split()) for a in out]


def enclosing_call(text, i):
    """The call whose argument list holds offset i, and that argument's index: (name, index, opening offset)."""
    depth, commas = 0, 0
    while i > 0:
        i -= 1
        ch = text[i]
        if ch in ')]}':
            depth += 1
        elif ch in '([{':
            if depth == 0:
                if ch != '(':
                    return None, 0, 0
                m = re.search(r'([\w.]+)\s*$', text[:i])
                return (m[1] if m else None), commas, i + 1
            depth -= 1
        elif ch == ',' and depth == 0:
            commas += 1
    return None, 0, 0


def pending_marked(text, at, slot):
    """The write whose field stands at offset `at` ends its line, and the next statement is
    `if (slot's pend | its leader's gpend) != 0 { ret_mark(slot) }`."""
    s = re.escape(slot)
    return bool(re.match(rf'offset_of\(Thread, sigmask\), [^\n]*\)[ ]*\n\s*if \(field\({s}, offset_of\(Thread, pend\)\) \| '
                         rf'field\(field\({s}, offset_of\(Thread, lead\)\), offset_of\(Thread, gpend\)\)\) != 0 '
                         rf'\{{\s*ret_mark\({s}\)\s*\}}', text[at:]))


def marked(text, at, slot, marks):
    """A mark of `slot` follows offset `at` in the same block, before any return, break or continue."""
    depth, i = 0, at
    while i < len(text):
        ch = text[i]
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth < 0:
                return False
        if depth == 0:
            for mk in marks:
                for name in (mk, 'sched.' + mk):
                    if word_at(text, i, name + '('):
                        if args_at(text, i + len(name) + 1)[0] == slot:
                            return True
        for stop in ('return', 'break', 'continue'):
            if word_at(text, i, stop) and not (text[i + len(stop):i + len(stop) + 1].isalnum()):
                return False
        i += 1
    return False


class Census:
    def __init__(self, files):
        self.srcs = {p: Src(p, t) for p, t in sorted(files.items())}
        self.bad, self.watched, self.check_names, self.outside = [], {}, [], set()
        self.by_mod = {}
        for s in self.srcs.values():
            self.by_mod.setdefault(s.mod, []).append(s)

    def find(self, mod, name):
        for s in self.by_mod.get(mod, ()):
            b = s.body(name)
            if b is not None:
                return s, b
        return None, None

    def reach(self, mod, name, seen):
        """Every (module, function) `mod.name` calls, itself included, through every call; a call into OUTSIDE or
        NO_DESCEND is recorded in self.outside and not followed."""
        if (mod, name) in seen:
            return
        if f'{mod}.{name}' in OUTSIDE or mod in NO_DESCEND:
            self.outside.add(f'{mod}.{name}')
            return
        _, b = self.find(mod, name)
        if b is None:
            return
        seen.add((mod, name))
        for m in CALL_RE.finditer(b):
            if m[2] not in KEYWORDS:
                self.reach(m[1] or mod, m[2], seen)

    def reads(self, mod, name):
        seen = set()
        self.reach(mod, name, seen)
        out = set()
        for k in seen:
            b = self.find(*k)[1]
            out |= set(re.findall(r'offset_of\(Thread, (\w+)\)', b))
            out |= {'TraceState.' + f for f in re.findall(r'offset_of\(TraceState, (\w+)\)', b)}
        return out, seen

    def run(self):
        sig = self.srcs.get('kernel/signal/signal.lu')
        self.sched = self.srcs.get('kernel/sched/sched.lu')
        self.ts = self.srcs.get('kernel/trace_state/trace_state.lu')
        if not (sig and self.sched and self.ts):
            return ['kernel/signal, kernel/sched or kernel/trace_state missing']
        self.calls(sig)
        self.value_rules()
        self.thread_writes()
        self.trace_writes()
        self.words()
        return self.bad

    def calls(self, sig):
        b = sig.body('on_return')
        if b is None:
            self.bad.append('kernel/signal/signal.lu: no on_return')
            return
        pos = {}
        for m in CALL_RE.finditer(b):
            if m[2] in KEYWORDS or (m[1] is None and m[2] == 'on_return'):
                continue
            name = f'{m[1]}.{m[2]}' if m[1] else m[2]
            if name not in CALLS:
                self.bad.append(f'on_return calls {name}, which has no role in the census')
                continue
            pos.setdefault(name, []).append(m.start())
        checks = [n for n in pos if CALLS[n] in ('check', 'traced')]
        first = min((p for n in checks for p in pos[n]), default=len(b))
        last = max((p for n in checks for p in pos[n]), default=0)
        fast = pos.get('sched.ret_fast', [])
        if len(fast) != 1:
            self.bad.append(f'on_return calls ret_fast {len(fast)} times, once wanted')
        else:
            line = b[b.rfind('\n', 0, fast[0]) + 1:b.find('\n', fast[0])]
            if not (min(pos.get('sched.ended_here', [len(b)])) < fast[0] < first):
                self.bad.append('on_return: ret_fast is not after ended_here and before every check')
            if 'return restart_fixup(' not in line:
                self.bad.append('on_return: the fast way does not return restart_fixup')
        clear = pos.get('sched.ret_clear', [])
        if len(clear) != 1:
            self.bad.append(f'on_return calls ret_clear {len(clear)} times, once wanted')
        elif not (clear[0] > last and re.match(r'sched\.ret_clear\(\)\s*return restart_fixup\(', b[clear[0]:])):
            self.bad.append('on_return: ret_clear is not after every check, just before a return restart_fixup')
        for n in checks:
            if CALLS[n] == 'traced':
                tb = self.find(*n.split('.'))[1]
                if tb is None or not re.search(r'^[^{]*\{\s*let (\w+) = sched\.self_slot\(\)\s*if sched\.tracer_of\(\1\) == 0 \|\|[^\n{]*\{ return 0 \}', tb):
                    self.bad.append(f'{n} does not start by returning 0 for an untraced thread')
        fb = self.sched.body('ret_fast')
        if fb is not None and 'offset_of(Thread, tracer)' not in fb and 'tracer_of(' not in fb:
            self.bad.append('ret_fast does not read tracer: a traced thread could take the fast way')
        self.check_names = [n for n in checks if CALLS[n] == 'check']
        self.check_fns = set()
        for n in self.check_names:
            got, seen = self.reads(*n.split('.'))
            self.check_fns |= seen
            for f in got:
                if (n, f) not in COVERED:
                    self.watched.setdefault(f, set()).add(n.split('.')[1])
        # every other state a check reaches has a role: a function of another module, a scheduler word, a raw read
        for mod, fn in sorted(self.check_fns):
            name, b = f'{mod}.{fn}', self.find(mod, fn)[1]
            if mod not in ('sched', 'trace_state', 'trace'):
                self.bad.append(f'a check reaches {name}, state the census does not follow: give it a role in OUTSIDE')
            for m in re.finditer(r'\bsv\((S_\w+)\)', b):
                if f'sv.{m[1]}' not in OUTSIDE:
                    self.bad.append(f'a check reaches {name}, which reads the scheduler word {m[1]}: give it a role in OUTSIDE')
            if 'unsafe' in b and name not in RAW_OK:
                self.bad.append(f'a check reaches {name}, which reads memory raw: give it a role in OUTSIDE')

    def value_rules(self):
        bodies = [self.find(*k)[1] for k in self.check_fns]
        rst = [m[1] for b in bodies for m in re.finditer(r'offset_of\(Thread, rst\)\)(.{0,14})', b)]
        self.rst_ok = all(r.lstrip().startswith('== W_SUSPEND') for r in rst)
        self.zero_ok = {}
        for f in ZERO_NONE:
            g = f.split('.')[-1]
            if f.startswith('TraceState.'):
                pat = rf'trace_state\.{g}\([^()]*(?:\(\))?\) == 0\b|offset_of\(TraceState, {g}\)\) == 0\b'
            else:
                pat = rf'offset_of\(Thread, {g}\)\) == 0\b'
            self.zero_ok[f] = not any(re.search(pat, b) for b in bodies)

    def takes_away(self, f, v):
        if f in ZERO_NONE and v == '0':
            return self.zero_ok[f]
        if f in SELF_CLEAR and re.fullmatch(rf'field\((\w+), offset_of\(Thread, {f}\)\) & !(\w+|\w+\(\w+\)|\([^()]*\))', v):
            return True
        if f == 'rst' and self.rst_ok:
            return bool(re.fullmatch(r'W_\w+|if [^{}]+ \{ W_\w+ \} else \{ W_\w+ \}', v)) and 'W_SUSPEND' not in v
        return False

    def need(self, src, at, f, slot, v, what):
        if f not in self.watched or self.takes_away(f, v):
            return
        marks = ('ret_mark', 'ret_mark_group') if f in THREAD_SCOPED else ('ret_mark_group',)
        if f == 'sigmask' and pending_marked(src.clean, at, slot):
            return
        if not marked(src.clean, at, slot, marks):
            fn = src.fn_at(at)[0]
            self.bad.append(f'{src.path}:{src.line(at)} {fn}: {what} can give {", ".join(sorted(self.watched[f]))} '
                            f'work, and no `{"` or `".join(m + "(" + slot + ")" for m in marks)}` follows it')

    def thread_writes(self):
        sched = self.sched
        for s in self.srcs.values():
            for m in re.finditer(r'offset_of\(Thread, (\w+)\)', s.clean):
                if s is not sched:
                    self.bad.append(f'{s.path}:{s.line(m.start())}: a Thread field named outside kernel/sched')
                    continue
                call, idx, opened = enclosing_call(s.clean, m.start())
                if call in ('put_field', 'store_field') and idx == 1:
                    args = args_at(s.clean, opened)
                    if len(args) != 3:
                        self.bad.append(f'{s.path}:{s.line(m.start())}: a {call} the census cannot read')
                    else:
                        self.need(s, m.start(), m[1], args[0], args[2], f'Thread.{m[1]} = {args[2]}')
                elif m[1] in self.watched and not (call in READERS and idx == 1) and \
                        not re.search(r'\b\w+ == $', s.clean[max(0, m.start() - 40):m.start()]):
                    # `off == offset_of(Thread, f)` names a field without reading or writing it (a classifier
                    # such as revoke_written's): the writes it sorts are put_field's, which the census reads
                    self.bad.append(f'{s.path}:{s.line(m.start())} {s.fn_at(m.start())[0]}: Thread.{m[1]} met as '
                                    f'argument {idx} of {call}, neither a read nor a write the census can read')
        for m in re.finditer(r'\b(put_field|store_field)\(', sched.clean):
            fn = sched.fn_at(m.start())[0]
            if sched.clean[max(0, m.start() - 3):m.start()] == 'fn ':
                continue
            args = args_at(sched.clean, m.end())
            if fn == 'put_field' and m[1] == 'store_field' and args == ['s', 'off', 'v']:
                continue
            if len(args) != 3 or not re.fullmatch(r'offset_of\(Thread, \w+\)', args[1]):
                self.bad.append(f'{sched.path}:{sched.line(m.start())} {fn}: a {m[1]} whose offset the census '
                                f'cannot read: {args[1] if len(args) > 1 else "?"}')
        for f in ('field', 'duty'):
            if re.search(r'\.\s*(?:write_volatile|atomic_(?!load\b)\w+)\(', sched.body(f) or ''):
                self.bad.append(f'{sched.path}: {f} stores to the thread table: a read is wanted of it')
        for s in self.srcs.values():
            for m in re.finditer(r'\bpax_threads\b', s.clean):
                fn = s.fn_at(m.start())[0]
                if s is sched and (fn in RAW_THREADS or s.text.splitlines()[s.line(m.start()) - 1].lstrip().startswith('extern')):
                    continue
                self.bad.append(f'{s.path}:{s.line(m.start())} {fn}: the thread table reached raw')

    def trace_writes(self):
        ts, writers = self.ts, {}
        getters = {name for name, a, b, params in ts.fns
                   if re.search(r'\{\s*get\(\w+, offset_of\(TraceState, \w+\)\)\s*\}$', ts.clean[a:b + 1])}
        for name, a, b, params in ts.fns:
            body = ts.clean[a:b + 1]
            if name != 'put':
                for m in re.finditer(r'(?<![\w.])put\(', body):
                    args = args_at(body, m.end())
                    f = re.fullmatch(r'offset_of\(TraceState, (\w+)\)', args[1]) if len(args) == 3 else None
                    if not f:
                        self.bad.append(f'{ts.path}: {name} writes a TraceState field the census cannot read')
                        continue
                    writers.setdefault(name, []).append(('TraceState.' + f[1], params.index(args[2]) if args[2] in params else None, args[2]))
            for m in re.finditer(r'\.\s*(?:write_volatile|atomic_(?!load\b)\w+)\(([^()]*)\)', body):
                if not (name == 'put' or (name == 'clear' and m[1].split(',')[0].strip() == '0')):
                    self.bad.append(f'{ts.path}: {name} writes the trace table raw')
            for m in CALL_RE.finditer(body):
                if m[1] is None and m[2] != name and m[2] in {f[0] for f in ts.fns} and m[2] != 'put' and m[2] != 'get' and m[2] != 'address' and m[2] not in getters:
                    self.bad.append(f'{ts.path}: {name} calls {m[2]}, which the census does not follow')
        for s in self.srcs.values():
            if s is ts:
                continue
            for m in re.finditer(r'offset_of\(TraceState,', s.clean):
                self.bad.append(f'{s.path}:{s.line(m.start())}: a TraceState field named outside kernel/trace_state')
            for m in re.finditer(r'(?<![\w.])trace_state\.(\w+)\(', s.clean):
                for f, idx, fixed in writers.get(m[1], ()):
                    args = args_at(s.clean, m.end())
                    v = args[idx] if idx is not None and idx < len(args) else fixed
                    self.need(s, m.start(), f, args[0], v, f'trace_state.{m[1]}({", ".join(args)})')

    def words(self):
        sched = self.sched
        for f in sorted(WORD_FNS | WORD_WRITERS | {'ret_fast'}):
            if sched.body(f) is None:
                self.bad.append(f'kernel/sched/sched.lu: no `{f}`')
        # the process's word may clear only while no watched field outside THREAD_SCOPED gives work: ret_clear reads each
        cb = sched.body('ret_clear')
        if cb is not None:
            for f in sorted(self.watched):
                if f not in THREAD_SCOPED and f'offset_of(Thread, {f})' not in cb:
                    self.bad.append(f'ret_clear does not read {f}: the process\'s word could clear while it gives work')
        for s in self.srcs.values():
            for m in re.finditer(r'\bpax_ret_words\b', s.clean):
                fn = s.fn_at(m.start())[0]
                ext = s.text.splitlines()[s.line(m.start()) - 1].lstrip().startswith('extern')
                if not (s is sched and (fn in WORD_FNS or ext)):
                    self.bad.append(f'{s.path}:{s.line(m.start())} {fn}: pax_ret_words named outside ret_word and put_ret_word')
            for name, allowed in (('put_ret_word', WORD_WRITERS), ('ret_clear', None)):
                for m in re.finditer(rf'(?<![\w.])(?:sched\.)?{name}\(', s.clean):
                    if s.clean[max(0, m.start() - 3):m.start()] == 'fn ':
                        continue
                    fn = s.fn_at(m.start())[0]
                    ok = (s is sched and fn in allowed) if allowed else (s.path == 'kernel/signal/signal.lu' and fn == 'on_return')
                    if not ok:
                        self.bad.append(f'{s.path}:{s.line(m.start())} {fn}: {name} called where the census does not allow it')


def census(files):
    return Census(files).run()


def tree(root):
    root = pathlib.Path(root)
    return {str(p.relative_to(root)): p.read_text(errors='replace') for p in sorted((root / 'kernel').rglob('*.lu'))}


# The self-test's kernel: the shapes of the real one, every write marked as the census wants.
SCHED = '''extern "c" let pax_threads: *u64
extern "c" let pax_ret_words: *u64
fn field(s: u64, off: int) -> u64 {
    if s >= 1024 { panic.fail(s) }
    unsafe { ((pax_threads as u64 + s * 512 + off as u64) as *u64).read_volatile() }
}
fn sv(i: u64) -> u64 {
    unsafe { ((pax_sched_state as u64 + i * 8) as *u64).read_volatile() }
}
fn raw_word(s: u64) -> u64 {
    unsafe { ((s * 8) as *u64).read_volatile() }
}
fn put_field(s: u64, off: int, v: u64) {
    store_field(s, off, v)
}
fn store_field(s: u64, off: int, v: u64) {
    unsafe { ((pax_threads as u64 + s * 512 + off as u64) as *u64).write_volatile(v) }
}
fn ret_word(s: u64) -> u64 {
    unsafe { ((pax_ret_words as u64 + s * 8) as *u64).read_volatile() }
}
fn put_ret_word(s: u64, v: u64) {
    unsafe { ((pax_ret_words as u64 + s * 8) as *u64).write_volatile(v) }
}
pub fn ret_mark(t: u64) {
    put_ret_word(t, ret_word(t) | 1)
}
pub fn ret_mark_group(t: u64) {
    let l = field(t, offset_of(Thread, lead))
    put_ret_word(l, ret_word(l) | 2)
}
pub fn ret_clear() {
    let l = field(cur(), offset_of(Thread, lead))
    put_ret_word(cur(), 0)
    if field(l, offset_of(Thread, gpend)) == 0 && field(l, offset_of(Thread, stopped)) != 1 { put_ret_word(l, 0) }
}
pub fn ret_fast() -> bool {
    field(cur(), offset_of(Thread, tracer)) == 0 && ret_word(cur()) == 0
}
fn cur() -> u64 { 2 }
pub fn self_slot() -> u64 { cur() }
pub fn tracer_of(s: u64) -> u64 { field(s, offset_of(Thread, tracer)) }
pub fn ended_here() -> bool { field(cur(), offset_of(Thread, state)) == 0 }
pub fn signal_waits() -> bool {
    if sv(S_STARTED) == 0 { return false }
    let c = cur()
    let l = field(c, offset_of(Thread, lead))
    (field(c, offset_of(Thread, pend)) | field(l, offset_of(Thread, gpend))) & !field(c, offset_of(Thread, sigmask)) != 0
}
pub fn self_parks() -> bool {
    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1
}
pub fn self_suspended() -> (bool, u64) {
    (field(cur(), offset_of(Thread, rst)) == W_SUSPEND, field(cur(), offset_of(Thread, ssold)))
}
pub fn owes_exit_stop() -> bool {
    trace_state.exit_pending(cur()) == 4
}
pub fn raise_thread(t: u64, sig: u64) {
    put_field(t, offset_of(Thread, pend), field(t, offset_of(Thread, pend)) | bit(sig))
    ret_mark(t)
}
pub fn raise_group(l: u64, sig: u64) {
    put_field(l, offset_of(Thread, gpend), field(l, offset_of(Thread, gpend)) | bit(sig))
    ret_mark_group(l)
}
pub fn take_signal() -> u64 {
    let c = cur()
    put_field(c, offset_of(Thread, pend), field(c, offset_of(Thread, pend)) & !bit(3))
    3
}
fn clear_slot(s: u64) {
    put_field(s, offset_of(Thread, pend), 0)
    put_field(s, offset_of(Thread, fbits), 7)
}
fn sleep_current(c: u64) {
    put_field(c, offset_of(Thread, rst), W_SLEEP)
}
fn suspend_current(c: u64, m: u64) {
    put_field(c, offset_of(Thread, ssold), field(c, offset_of(Thread, sigmask)))
    put_field(c, offset_of(Thread, sigmask), m)
    ret_mark(c)
    put_field(c, offset_of(Thread, rst), W_SUSPEND)
    ret_mark(c)
}
fn stop_proc(l: u64) {
    put_field(l, offset_of(Thread, stopped), 1)
    ret_mark_group(l)
}
fn continue_proc(l: u64) {
    put_field(l, offset_of(Thread, stopped), 0)
}
fn group_exit(t: u64) {
    // put_field(t, offset_of(Thread, pend), 1) is not a write
    trace_state.set_exit_pending(t, 4)
    ret_mark(t)
}
'''
SIGNAL = '''pub fn on_return(f: u64) -> u64 {
    var g = f
    if sched.ended_here() { return g }
    if sched.ret_fast() { return restart_fixup(g) }
    if sched.owes_exit_stop() { return g }
    let injected = trace_state.inject_sig(sched.self_slot())
    if injected != 0 {
        trace_state.set_inject_sig(sched.self_slot(), 0)
        return inject(g, injected)
    }
    let initial = trace.initial_stop(g)
    if initial != 0 { return initial }
    if sched.self_parks() { return sched.park_current(g) }
    if trace_state.pend_sig(sched.self_slot()) != 0 { return trace.pending_stop(g) }
    if !sched.signal_waits() {
        let (susp, _was) = sched.self_suspended()
        if susp { return sched.resuspend(g) }
        sched.ret_clear()
        return restart_fixup(g)
    }
    act(g, sched.take_signal())
}
'''
TRACE = '''pub fn initial_stop(f: u64) -> u64 {
    let s = sched.self_slot()
    if sched.tracer_of(s) == 0 || trace_state.initial(s) != 1 { return 0 }
    trace_state.set_initial(s, 2)
    f
}
fn request_signal(s: u64, sig: u64) {
    trace_state.set_inject_sig(s, 0)
    trace_state.set_inject_sig(s, sig)
    sched.ret_mark(s)
}
fn interrupt(s: u64) {
    trace_state.set_control(s, trace_state.control(s) | trace_state.INTERRUPT)
}
'''
TRACE_STATE = '''fn get(s: u64, off: int) -> u64 {
    unsafe { ((s + off as u64) as *u64).read_volatile() }
}
fn put(s: u64, off: int, value: u64) {
    unsafe { ((s + off as u64) as *u64).write_volatile(value) }
}
pub fn clear(s: u64) {
    unsafe { (s as *u64).write_volatile(0) }
}
pub fn exit_pending(s: u64) -> u64 { get(s, offset_of(TraceState, exit_pending)) }
pub fn set_exit_pending(s: u64, v: u64) { put(s, offset_of(TraceState, exit_pending), v) }
pub fn inject_sig(s: u64) -> u64 { get(s, offset_of(TraceState, inject_sig)) }
pub fn set_inject_sig(s: u64, v: u64) { put(s, offset_of(TraceState, inject_sig), v) }
pub fn initial(s: u64) -> u64 { get(s, offset_of(TraceState, initial)) }
pub fn set_initial(s: u64, v: u64) { put(s, offset_of(TraceState, initial), v) }
pub fn control(s: u64) -> u64 { get(s, offset_of(TraceState, control)) }
pub fn set_control(s: u64, v: u64) { put(s, offset_of(TraceState, control), v) }
pub fn pend_sig(s: u64) -> u64 { get(s, offset_of(TraceState, pend_sig)) }
pub fn set_pend(s: u64, sig: u64, code: u64) {
    put(s, offset_of(TraceState, pend_code), code)
    put(s, offset_of(TraceState, pend_sig), sig)
}
'''
PANIC = '''pub fn fail(s: u64) {
    unsafe { (s as *u64).write_volatile(0) }
}
'''
CLOCK = '''pub fn now() -> u64 { 5 }
'''
S, G, T, TS = 'kernel/sched/sched.lu', 'kernel/signal/signal.lu', 'kernel/trace/trace.lu', 'kernel/trace_state/trace_state.lu'
P, C = 'kernel/panic/panic.lu', 'kernel/clock/clock.lu'
CASES = [  # (name, [(file, old, new)], a fault's words, or None for green)
    ('every write marked: green', [], None),
    ('raise_thread unmarked: red', [(S, '    ret_mark(t)\n}\npub fn raise_group', '}\npub fn raise_group')], 'raise_thread: Thread.pend'),
    ('the mark before the write: red', [(S, '    put_field(t, offset_of(Thread, pend), field(t, offset_of(Thread, pend)) | bit(sig))\n    ret_mark(t)\n',
                                         '    ret_mark(t)\n    put_field(t, offset_of(Thread, pend), field(t, offset_of(Thread, pend)) | bit(sig))\n')], 'raise_thread: Thread.pend'),
    ('another slot marked: red', [(S, '    ret_mark(t)\n}\npub fn raise_group', '    ret_mark(cur())\n}\npub fn raise_group')], 'raise_thread: Thread.pend'),
    ('a mark past an early return: red', [(S, '    ret_mark(t)\n}\npub fn raise_group', '    if sig == 9 { return }\n    ret_mark(t)\n}\npub fn raise_group')], 'raise_thread: Thread.pend'),
    ('a mark only on one branch: red', [(S, '    ret_mark(t)\n}\npub fn raise_group', '    if sig == 9 { ret_mark(t) }\n}\npub fn raise_group')], 'raise_thread: Thread.pend'),
    ('a group field with the thread\'s mark: red', [(S, '    ret_mark_group(l)\n}\npub fn take_signal', '    ret_mark(l)\n}\npub fn take_signal')], 'raise_group: Thread.gpend'),
    ('stopped = 1 unmarked: red', [(S, '    put_field(l, offset_of(Thread, stopped), 1)\n    ret_mark_group(l)\n', '    put_field(l, offset_of(Thread, stopped), 1)\n')], 'stop_proc: Thread.stopped'),
    ('rst = W_SUSPEND unmarked: red', [(S, '    put_field(c, offset_of(Thread, rst), W_SUSPEND)\n    ret_mark(c)\n', '    put_field(c, offset_of(Thread, rst), W_SUSPEND)\n')], 'suspend_current: Thread.rst'),
    ('rst from a variable unmarked: red', [(S, 'offset_of(Thread, rst), W_SLEEP)', 'offset_of(Thread, rst), w)')], 'sleep_current: Thread.rst'),
    ('sigmask = 0 unmarked: red', [(S, '    put_field(s, offset_of(Thread, pend), 0)\n', '    put_field(s, offset_of(Thread, pend), 0)\n    put_field(s, offset_of(Thread, sigmask), 0)\n')], 'clear_slot: Thread.sigmask'),
    ('a check that reads pend as == 0 voids the zero form: red', [(S, '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1\n',
                                                                    '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1 && field(cur(), offset_of(Thread, pend)) == 0\n')], 'clear_slot: Thread.pend = 0'),
    ('a check that reads rst otherwise voids the W_ form: red', [(S, 'offset_of(Thread, rst)) == W_SUSPEND,', 'offset_of(Thread, rst)) != W_NONE,')], 'sleep_current: Thread.rst'),
    ('a check that starts reading a new field: red', [(S, '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1\n',
                                                       '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1 || field(cur(), offset_of(Thread, fbits)) != 0\n')], 'clear_slot: Thread.fbits'),
    ('a watched field passed to another helper: red', [(S, '    ret_mark(t)\n}\npub fn raise_group', '    ret_mark(t)\n    poke(t, offset_of(Thread, sigmask))\n}\npub fn raise_group')], 'neither a read nor a write'),
    ('a put_field with a variable offset: red', [(S, 'fn sleep_current(c: u64) {\n', 'fn sleep_current(c: u64) {\n    put_field(c, off, 1)\n')], 'whose offset the census cannot read'),
    ('the thread table reached raw: red', [(S, 'fn cur() -> u64 { 2 }', 'fn cur() -> u64 { pax_threads as u64 }')], 'the thread table reached raw'),
    ('a Thread field named outside kernel/sched: red', [(T, 'fn interrupt(s: u64) {\n', 'fn interrupt(s: u64) {\n    let _o = offset_of(Thread, pend)\n')], 'Thread field named outside'),
    ('a tracer signal given unmarked: red', [(T, '    sched.ret_mark(s)\n', '')], 'request_signal: trace_state.set_inject_sig(s, sig)'),
    ('an exit stop owed unmarked: red', [(S, '    trace_state.set_exit_pending(t, 4)\n    ret_mark(t)\n', '    trace_state.set_exit_pending(t, 4)\n')], 'group_exit: trace_state.set_exit_pending'),
    ('a traced-only field given unmarked: green', [], None),
    ('a new trace setter with a fixed value: red', [(TS, 'pub fn pend_sig(', 'pub fn bump(s: u64) { put(s, offset_of(TraceState, inject_sig), 5) }\npub fn pend_sig('),
                                                    (T, 'fn interrupt(s: u64) {\n', 'fn interrupt(s: u64) {\n    trace_state.bump(s)\n')], 'interrupt: trace_state.bump(s)'),
    ('set_pend\'s signal given unmarked: red', [(T, 'fn interrupt(s: u64) {\n', 'fn interrupt(s: u64) {\n    trace_state.set_pend(s, 5, 0)\n')], 'interrupt: trace_state.set_pend(s, 5, 0)'),
    ('set_pend of 0 needs none: green', [(T, 'fn interrupt(s: u64) {\n', 'fn interrupt(s: u64) {\n    trace_state.set_pend(s, 0, 0)\n')], None),
    ('a TraceState field named outside kernel/trace_state: red', [(T, 'fn interrupt(s: u64) {\n', 'fn interrupt(s: u64) {\n    let _o = offset_of(TraceState, pend_sig)\n')], 'TraceState field named outside'),
    ('the trace table written raw: red', [(TS, 'pub fn clear(s: u64) {\n    unsafe { (s as *u64).write_volatile(0) }', 'pub fn clear(s: u64) {\n    unsafe { (s as *u64).write_volatile(9) }')], 'clear writes the trace table raw'),
    ('a new call in on_return: red', [(G, '    if sched.owes_exit_stop() { return g }\n', '    if sched.owes_exit_stop() { return g }\n    if sched.new_check() { return g }\n')], 'on_return calls sched.new_check'),
    ('the fast way after a check: red', [(G, '    if sched.ret_fast() { return restart_fixup(g) }\n    if sched.owes_exit_stop() { return g }\n',
                                          '    if sched.owes_exit_stop() { return g }\n    if sched.ret_fast() { return restart_fixup(g) }\n')], 'ret_fast is not after ended_here'),
    ('ret_fast not reading tracer: red', [(S, '    field(cur(), offset_of(Thread, tracer)) == 0 && ret_word(cur()) == 0', '    ret_word(cur()) == 0')], 'ret_fast does not read tracer'),
    ('a traced check not testing the tracer first: red', [(T, 'if sched.tracer_of(s) == 0 || trace_state.initial(s) != 1 { return 0 }', 'if trace_state.initial(s) != 1 { return 0 }')], 'trace.initial_stop does not start'),
    ('ret_clear ahead of a check: red', [(G, '        sched.ret_clear()\n        return restart_fixup(g)\n', '        return restart_fixup(g)\n'),
                                         (G, '    if sched.ended_here() { return g }\n', '    if sched.ended_here() { return g }\n    sched.ret_clear()\n')], 'ret_clear is not after every check'),
    ('ret_clear called elsewhere: red', [(T, 'fn interrupt(s: u64) {\n', 'fn interrupt(s: u64) {\n    sched.ret_clear()\n')], 'ret_clear called where'),
    ('put_ret_word called elsewhere: red', [(S, 'fn sleep_current(c: u64) {\n', 'fn sleep_current(c: u64) {\n    put_ret_word(c, 0)\n')], 'put_ret_word called where'),
    ('the words named elsewhere: red', [(S, 'fn cur() -> u64 { 2 }', 'fn cur() -> u64 { pax_ret_words as u64 }')], 'pax_ret_words named outside'),
    ('no ret_mark_group: red', [(S, 'pub fn ret_mark_group(t: u64) {', 'pub fn ret_mark_groups(t: u64) {')], 'no `ret_mark_group`'),
    ('the process\'s word cleared without reading stopped: red', [(S, ' && field(l, offset_of(Thread, stopped)) != 1', '')],
     'ret_clear does not read stopped'),
    ('a failure path is not followed (panic\'s raw write): green', [], None),
    ('a check reads a scheduler word with no role: red', [(S, 'if sv(S_STARTED) == 0', 'if sv(S_NEW) == 0')],
     'reads the scheduler word S_NEW'),
    ('a check reaches another module\'s state: red', [(S, '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1\n',
                                                     '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1 && clock.now() > 3\n')],
     'a check reaches clock.now'),
    ('a check reads memory raw: red', [(S, '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1\n',
                                        '    field(field(cur(), offset_of(Thread, lead)), offset_of(Thread, stopped)) == 1 && raw_word(cur()) == 0\n')],
     'a check reaches sched.raw_word, which reads memory raw'),
    ('an offset compared in a classifier (revoke_written\'s shape): green',
     [(S, 'fn put_field(s: u64, off: int, v: u64) {\n', 'fn sorts(off: int) -> bool {\n    off == offset_of(Thread, pend)\n}\nfn put_field(s: u64, off: int, v: u64) {\n')], None),
    ('a trace_state function that calls its getters (return_duty\'s shape): green',
     [(TS, 'pub fn inject_sig(s: u64) -> u64 { get(s, offset_of(TraceState, inject_sig)) }\n',
       'pub fn inject_sig(s: u64) -> u64 { get(s, offset_of(TraceState, inject_sig)) }\npub fn duty(s: u64) -> bool {\n    inject_sig(s) | exit_pending(s) != 0\n}\n')], None),
    ('a duty read through `duty` (permit_refusal\'s shape): green', [(S, 'fn cur() -> u64 { 2 }', 'fn duty(s: u64, off: int) -> u64 {\n    unsafe { ((pax_threads as u64 + s * 512 + off as u64) as *u64).atomic_load(Order.seq_cst) }\n}\n'
                                                                     'fn refusal() -> bool { duty(cur(), offset_of(Thread, pend)) != 0 }\nfn cur() -> u64 { 2 }'),
                                                                    (S, '    trace_state.exit_pending(cur()) == 4\n', '    trace_state.exit_pending(cur()) == 4 && duty(cur(), offset_of(Thread, state)) == 2\n')], None),
    ('`duty` that stores: red', [(S, 'fn cur() -> u64 { 2 }', 'fn duty(s: u64, off: int) -> u64 {\n    unsafe { ((pax_threads as u64 + s * 512 + off as u64) as *u64).atomic_xchg(0, Order.seq_cst) }\n}\nfn cur() -> u64 { 2 }')],
     'duty stores to the thread table'),
    ('the trace table written raw by an atomic store: red', [(TS, 'pub fn clear(s: u64) {\n    unsafe { (s as *u64).write_volatile(0) }', 'pub fn clear(s: u64) {\n    unsafe { (s as *u64).atomic_store(9, Order.release) }')],
     'clear writes the trace table raw'),
    ('the trace table\'s own put and clear, atomic: green', [(TS, '((s + off as u64) as *u64).write_volatile(value)', '((s + off as u64) as *u64).atomic_store(value, Order.release)'),
                                                             (TS, 'pub fn clear(s: u64) {\n    unsafe { (s as *u64).write_volatile(0) }', 'pub fn clear(s: u64) {\n    unsafe { (s as *u64).atomic_store(0, Order.release) }')], None),
    ('a mask written, marked when a signal is pending for the thread or its process: green', [(S, 'fn cur() -> u64 { 2 }', 'fn set_self_sigmask(v: u64) {\n    let c = cur()\n    put_field(c, offset_of(Thread, sigmask), v)\n    if (field(c, offset_of(Thread, pend)) | field(field(c, offset_of(Thread, lead)), offset_of(Thread, gpend))) != 0 {\n        ret_mark(c)\n    }\n}\nfn cur() -> u64 { 2 }')], None),
    ('a mask written, the process\'s pending signals not asked: red', [(S, 'fn cur() -> u64 { 2 }', 'fn set_self_sigmask(v: u64) {\n    let c = cur()\n    put_field(c, offset_of(Thread, sigmask), v)\n    if field(c, offset_of(Thread, pend)) != 0 {\n        ret_mark(c)\n    }\n}\nfn cur() -> u64 { 2 }')],
     'set_self_sigmask: Thread.sigmask'),
    ('a mask written, another thread\'s pending signals asked: red', [(S, 'fn cur() -> u64 { 2 }', 'fn set_self_sigmask(v: u64) {\n    let c = cur()\n    put_field(c, offset_of(Thread, sigmask), v)\n    if (field(l, offset_of(Thread, pend)) | field(field(c, offset_of(Thread, lead)), offset_of(Thread, gpend))) != 0 {\n        ret_mark(c)\n    }\n}\nfn cur() -> u64 { 2 }')],
     'set_self_sigmask: Thread.sigmask'),
    ('a mask written, the condition turned about: red', [(S, 'fn cur() -> u64 { 2 }', 'fn set_self_sigmask(v: u64) {\n    let c = cur()\n    put_field(c, offset_of(Thread, sigmask), v)\n    if (field(c, offset_of(Thread, pend)) | field(field(c, offset_of(Thread, lead)), offset_of(Thread, gpend))) == 0 {\n        ret_mark(c)\n    }\n}\nfn cur() -> u64 { 2 }')], 'set_self_sigmask: Thread.sigmask'),
    ('a pending signal written, marked under that condition: red', [(S, 'fn cur() -> u64 { 2 }', 'fn set_self_sigmask(v: u64) {\n    let c = cur()\n    put_field(c, offset_of(Thread, pend), v)\n    if (field(c, offset_of(Thread, pend)) | field(field(c, offset_of(Thread, lead)), offset_of(Thread, gpend))) != 0 {\n        ret_mark(c)\n    }\n}\nfn cur() -> u64 { 2 }')],
     'set_self_sigmask: Thread.pend'),
    ('a trace_state function that calls a setter: red',
     [(TS, 'pub fn inject_sig(s: u64) -> u64 { get(s, offset_of(TraceState, inject_sig)) }\n',
       'pub fn inject_sig(s: u64) -> u64 { get(s, offset_of(TraceState, inject_sig)) }\npub fn both(s: u64) {\n    set_inject_sig(s, 0)\n}\n')],
     'both calls set_inject_sig, which the census does not follow'),
]


def selftest():
    base = {S: SCHED, G: SIGNAL, T: TRACE, TS: TRACE_STATE, P: PANIC, C: CLOCK}
    ok = 0
    for name, edits, want in CASES:
        files = dict(base)
        for path, old, new in edits:
            assert files[path].count(old) == 1, (name, old)
            files[path] = files[path].replace(old, new)
        got = census(files)
        good = (not got) if want is None else any(want in g for g in got)
        ok += good
        print(f'{"PASS" if good else "FAIL"} RET-CENSUS-SELFTEST {name}: {got[0] if got else "green"}'[:300])
    print(f'ret-census-selftest: {ok} of {len(CASES)} as wanted')
    return 0 if ok == len(CASES) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: ret-census.py ROOT | --selftest')
    c = Census(tree(sys.argv[1]))
    bad = c.run()
    watched = ', '.join(f'{f} by {"/".join(sorted(n))}' for f, n in sorted(c.watched.items()))
    if bad:
        print(f'FAIL RET-CENSUS: {len(bad)} faults: ' + ' | '.join(bad[:3]) + (' ...' if len(bad) > 3 else ''))
        for b in bad:
            print(f'INFO RET-CENSUS: {b}')
        print(f'INFO RET-CENSUS: watched: {watched}')
        sys.exit(1)
    print(f'PASS RET-CENSUS: every write that can give the return walk work marks the return words; watched: {watched}')
