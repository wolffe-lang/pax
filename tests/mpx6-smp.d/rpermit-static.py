#!/usr/bin/env python3
"""px259 (Car 3b): the return permit's static rows, from kernel/ source alone (no build).
RPERMIT-PRODUCERS  every writer of a return duty revokes an open permit, by construction:
  (P1) Thread.state, pend, gpend and tracer appear only as the offset of a sched `field(` read or `put_field(` write
       (or in put_field's own test of `off`), and put_field calls revoke_written( after its store;
  (P2) kernel/smp's RESCHED sender (the function that sets another record's POKED) calls percpu.revoke( before ipi;
  (P3) every function that calls a trace_state setter is in TRACE_CALLERS with its reason (a traced slot: refused at
       the open, and attach is a put_field of tracer; or the thread itself, in its own locked call);
  (P4) every function that writes rst or W_KEYS is in OWN_WRITERS with its reason (the thread itself, or a slot that
       is not running).
RPERMIT-REACH  from kernel/fastcall's `answer` through every function it reaches in kernel/, no call answers the
  shootdown mailbox or can (tlb, klock, vm, sched's run_next/yield/block/switch/idle), enables interrupts
  (sync.enable, sync.irq_restore), frees or allocates (frames, heap), logs (log) or waits (sync.relax in a loop).
Usage: rpermit-static.py ROOT | --selftest"""
import pathlib
import re
import sys

DUTY = re.compile(r'offset_of\(Thread, (state|pend|gpend|tracer)\)')
FN = re.compile(r'^(?:pub )?(?:export )?fn (\w+)\(', re.M)
SETTER = re.compile(r'\btrace_state\.set_\w+\(')
OWN = re.compile(r'put_slot_word\([^,]+, W_KEYS|put_field\([^,]+, offset_of\(Thread, rst\)')
FORBID = re.compile(r'^(?:tlb|klock|vm|frames|heap|log|ipi)\.|^sched\.(?:run_next|yield\w*|block\w*|switch\w*|idle\w*)$|'
                    r'^sync\.(?:enable|irq_restore|relax)$')
# P3 and P4: filled site by site, each after reading it; empty at the rows commit, so every site is red until read
TRACE_CALLERS = {}
OWN_WRITERS = {}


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
                while j < len(lines) and lines[j] != '}':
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


def producers(fns):
    why = []
    for (mod, name), body in sorted(fns.items()):
        for d in DUTY.finditer(body):
            c = callee(body, d.start())
            inside_put = name == 'put_field' and mod == 'sched' and re.search(r'\boff == $', body[:d.start()])
            if c not in ('field', 'put_field') and not inside_put:
                why.append(f'(P1) {mod}.{name} uses Thread.{d[1]} outside field and put_field')
        poke = re.search(r'percpu\.put\(record\(\w+\), percpu\.POKED, 1\)', body) if mod == 'smp' else None
        if poke and not 0 <= body.find('percpu.revoke(') < poke.start():
            why.append(f'(P2) smp.{name} sends RESCHED without percpu.revoke before it')
        if SETTER.search(body) and f'{mod}.{name}' not in TRACE_CALLERS:
            why.append(f'(P3) {mod}.{name} calls a trace_state setter with no reason')
        if OWN.search(body) and f'{mod}.{name}' not in OWN_WRITERS:
            why.append(f'(P4) {mod}.{name} writes rst or W_KEYS with no reason')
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
        for m in re.finditer(r'(?<![\w.])([a-z_]\w*)(?:\.([a-z_]\w*))?\s*\(', body.split('\n', 1)[1] if '\n' in body else ''):
            tgt = (m[1], m[2]) if m[2] else (mod, m[1])
            full = f'{tgt[0]}.{tgt[1]}'
            if FORBID.search(full):
                why.append(f'{mod}.{name} -> {full}')
            elif tgt in fns:
                todo.append(tgt)
    return sorted(set(why)), sorted(f'{m}.{n}' for m, n in seen)


def judge(files):
    fns = functions(files)
    return producers(fns), reach(fns)[0]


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
        ('RESCHED without the revoke', edit('kernel/smp/smp.lu', '    percpu.revoke(record(i), 0)\n', ''), ['(P2) smp.reach'], []),
        ('the revoke after the POKED store', edit('kernel/smp/smp.lu', '    percpu.revoke(record(i), 0)\n    percpu.put(record(i), percpu.POKED, 1)\n',
                                                  '    percpu.put(record(i), percpu.POKED, 1)\n    percpu.revoke(record(i), 0)\n'), ['(P2) smp.reach'], []),
    ]
    bad = []
    for name, files, wp, wr in cases:
        p, r = judge(files)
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
