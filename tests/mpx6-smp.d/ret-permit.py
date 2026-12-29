#!/usr/bin/env python3
"""RET-PERMIT-AGREE: the return's two fast ways watch one set of duties.

kernel/signal's `on_return` skips its walk while the return words are clear (R1: `ret_fast`), and kernel/fastcall
answers a call before the kernel lock only while `permit_refusal` finds no return duty (the return permit). Each is
sound only if it sees every duty the locked return acts on. This row reads both from the source:
  - the walk's side: every field RET-CENSUS watches (its checks' reads, ret-census.py's `watched`), the fields
    `ret_fast` reads, and the checks on_return calls ahead of the fast way or as a check (ret-census.py's CALLS);
  - the permit's side: every Thread field `permit_refusal` reads, every sched check it calls, the TraceState words
    `trace_state.return_duty`'s getters read, and the processor's POKED, the journal's `jdue` and the caller's TF;
and holds them to AGREE, one entry a duty with the way each side covers it:
  both       both read it;
  both-call  both call the same check;
  walk-call  the walk watches it and the permit calls the check that reads it;
  walk       the walk alone reads it, and the entry says why the permit still refuses (its revoke, or a stricter test);
  permit     the permit alone reads it, and the entry says why the walk has no work for it.
It is red when either side reads a duty AGREE does not name (one fast way gained a duty the other lacks), when an
entry's way no longer holds, when an entry names a duty neither side reads, and when `stopped`'s cover is gone
(stop_proc's reach of a running thread, smp.resched's revoke).
  ret-permit.py ROOT | --selftest (its comparison on AGREE's own sides, each edited; its reader on canned shapes)
"""
import importlib.util
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('ret_census', str(HERE / 'ret-census.py'))
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)

S, SMP, TS = 'kernel/sched/sched.lu', 'kernel/smp/smp.lu', 'kernel/trace_state/trace_state.lu'
AGREE = {
    'pend': ('both', "RP_PENDING; kill_pending and signal_waits"),
    'gpend': ('both', "RP_PENDING, through the lead; kill_pending and signal_waits"),
    'tracer': ('both', "RP_TRACER; ret_fast takes no traced thread"),
    'rst': ('both', "RP_CALL refuses any rst but W_NONE; self_suspended reads it for W_SUSPEND"),
    'TraceState.inject_sig': ('both', "RP_TRACE through return_duty; the walk's inject_sig check"),
    'TraceState.pend_sig': ('both', "RP_TRACE through return_duty; the walk's pend_sig check"),
    'sched.ended_here': ('both-call', "RP_ENDED; on_return asks it ahead of the fast way"),
    'sched.owes_exit_stop': ('both-call', "RP_ENDED; the walk's exit stop check"),
    'TraceState.exit_pending': ('walk-call', "read by owes_exit_stop, which RP_ENDED calls"),
    'sigmask': ('walk', "the permit refuses any pending bit, masked ones included: a mask change gives no work while "
                        "pend and gpend are clear"),
    'stopped': ('walk', "stop_proc reaches each of the group's threads running elsewhere, and smp.resched revokes the "
                        "permit open there; run_next parks a stopped group's thread"),
    'TraceState.phase': ('permit', "set only by kernel/trace's tracing stops, and ret_fast takes no traced thread"),
    'TraceState.restart': ('permit', "set only by kernel/trace's tracing stops, and ret_fast takes no traced thread"),
    'rflags.TF': ('permit', "the step trap is the locked return's, not on_return's"),
    'percpu.POKED': ('permit', "a reschedule is the locked return's (run_next), not on_return's"),
    'jdue': ('permit', "a journal boundary is served at the locked entry, not by on_return"),
}


def body_of(src, name):
    m = re.search(r'(?m)^(?:pub\s+)?fn\s+' + name + r'\s*\(', src)
    if not m:
        return None
    i, d = src.find('{', m.end()), 0
    j = i
    while j < len(src):
        d += {'{': 1, '}': -1}.get(src[j], 0)
        if d == 0:
            return src[i:j + 1]
        j += 1
    return None


def permit_side(files, bad):
    src = rc.code_only(files[S]) if hasattr(rc, 'code_only') else files[S]
    b = body_of(src, 'permit_refusal')
    if b is None:
        bad.append('no permit_refusal in kernel/sched')
        return set(), set()
    fields = {f for f in re.findall(r'offset_of\(Thread, (\w+)\)', b) if f != 'lead'}
    calls = set()
    for m in rc.CALL_RE.finditer(b):
        mod, fn = m[1], m[2]
        if mod is None:
            if fn not in ('field', 'duty', 'cur', 'idle') and fn not in rc.KEYWORDS:
                calls.add('sched.' + fn)
        elif (mod, fn) == ('trace_state', 'return_duty'):
            ts = rc.code_only(files[TS]) if hasattr(rc, 'code_only') else files[TS]
            rd = body_of(ts, 'return_duty') or ''
            for g in re.findall(r'(?<![\w.])(\w+)\(', rd):
                gb = body_of(ts, g)
                w = re.search(r'offset_of\(TraceState, (\w+)\)', gb or '')
                if not w or not re.search(r'\{\s*get\(\w+, offset_of\(TraceState, \w+\)\)\s*\}$', gb):
                    bad.append(f'return_duty calls {g}, not a getter this row can read')
                else:
                    fields.add('TraceState.' + w[1])
        elif (mod, fn) == ('percpu', 'get'):
            for w in re.findall(r'percpu\.get\([^()]*(?:\([^()]*\))?[^()]*,\s*percpu\.(\w+)\)', b):
                fields.add('percpu.' + w)
        elif (mod, fn) == ('percpu', 'poked'):
            if not re.search(r'\+ POKED\) as \*u64\)\.atomic_load\(', body_of(rc.code_only(files.get('kernel/percpu/percpu.lu', '')), 'poked') or ''):
                bad.append('permit_refusal calls percpu.poked, which does not load POKED as this row reads it')
            fields.add('percpu.POKED')
        elif (mod, fn) == ('jdue', 'get'):
            fields.add('jdue')
        elif (mod, fn) != ('percpu', 'mine'):
            bad.append(f'permit_refusal calls {mod}.{fn}, which this row does not follow')
    if '0x100' in b:
        fields.add('rflags.TF')
    return fields, calls


def walk_side(files, bad):
    c = rc.Census(files)
    c.run()
    fields = set(c.watched)
    src = rc.code_only(files[S]) if hasattr(rc, 'code_only') else files[S]
    rf = body_of(src, 'ret_fast')
    if rf is None:
        bad.append('no ret_fast in kernel/sched')
    else:
        fields |= {f for f in re.findall(r'offset_of\(Thread, (\w+)\)', rf) if f != 'lead'}
    calls = {k for k, role in rc.CALLS.items() if role in ('ahead', 'check') and k.startswith('sched.')}
    return fields, calls


def compare(pf, pc, wf, wc, cover_ok, table=AGREE):
    """The faults of the two sides' duties against `table`: pf, pc the permit's fields and calls; wf, wc the walk's."""
    bad = []
    p, w = pf | pc, wf | {x for x in wc if x in table}
    for d in sorted(w - set(table)):
        bad.append(f'the walk reads {d}, which AGREE does not name: the permit is not told of it')
    for d in sorted(p - set(table)):
        bad.append(f'the permit refuses on {d}, which AGREE does not name: the return words may lack it')
    for d, (way, why) in sorted(table.items()):
        if d not in p and d not in w:
            bad.append(f'{d}: AGREE names it ({way}), but neither side reads it any more')
        elif way in ('both', 'both-call') and not (d in p and d in w):
            bad.append(f'{d}: {way}, but only the {"permit" if d in p else "walk"} reads it')
        elif way == 'walk' and d in p:
            bad.append(f'{d}: walk, but the permit reads it too: make it both')
        elif way == 'walk-call' and not (d in w and 'sched.owes_exit_stop' in pc):
            bad.append(f'{d}: walk-call, but the permit no longer calls the check that reads it')
        elif way == 'permit' and d in w:
            bad.append(f'{d}: permit, but the walk watches it too: make it both')
    if not cover_ok:
        bad.append("stopped: walk, but its cover is gone (stop_proc's reach_sent, smp.resched's percpu.revoke)")
    return bad, p, w


def code(files, path):
    return rc.code_only(files[path])


def agree(files):
    bad = []
    pf, pc = permit_side(files, bad)
    wf, wc = walk_side(files, bad)
    stop, res = body_of(code(files, S), 'stop_proc') or '', body_of(code(files, SMP), 'resched') or ''
    more, p, w = compare(pf, pc, wf, wc, 'reach_sent(' in stop and 'percpu.revoke(' in res)
    return bad + more, p, w


def tree(root):
    root = pathlib.Path(root)
    return {str(p.relative_to(root)): p.read_text(errors='replace') for p in sorted((root / 'kernel').rglob('*.lu'))}


# The self-test's sides: the duties as AGREE pairs them (the tree's own state never enters), then each edited.
def sides():
    pf = {d for d, (way, _) in AGREE.items() if way in ('both', 'permit')}
    pc = {d for d, (way, _) in AGREE.items() if way == 'both-call'}
    wf = {d for d, (way, _) in AGREE.items() if way in ('both', 'walk', 'walk-call')}
    wc = set(pc) | {'sched.kill_pending', 'sched.self_parks'}  # the walk's other checks enter by their fields
    return pf, pc, wf, wc


CASES = [  # (name, edit of (pf, pc, wf, wc, cover_ok), a fault's words, or None for green)
    ('the sides as AGREE pairs them: green', lambda pf, pc, wf, wc, c: None, None),
    ('the permit refuses on a field the walk does not read: red', lambda pf, pc, wf, wc, c: pf.add('wcont'),
     'the permit refuses on wcont'),
    ('the permit no longer reads pend: red', lambda pf, pc, wf, wc, c: pf.discard('pend'),
     'pend: both, but only the walk reads it'),
    ('the permit gains a trace word: red', lambda pf, pc, wf, wc, c: pf.add('TraceState.mode'),
     'the permit refuses on TraceState.mode'),
    ('the permit stops calling owes_exit_stop: red', lambda pf, pc, wf, wc, c: pc.discard('sched.owes_exit_stop'),
     'TraceState.exit_pending: walk-call, but the permit no longer calls the check that reads it'),
    ('a walk check reads a field the permit does not: red', lambda pf, pc, wf, wc, c: wf.add('ssold'),
     'the walk reads ssold, which AGREE does not name'),
    ('the walk watches a permit-only duty: red', lambda pf, pc, wf, wc, c: wf.add('TraceState.phase'),
     'TraceState.phase: permit, but the walk watches it too'),
    ('a duty neither side reads: red', lambda pf, pc, wf, wc, c: (pf.discard('jdue'), wf.discard('jdue')),
     'jdue: AGREE names it (permit), but neither side reads it any more'),
]
COVER_CASE = ('the reschedule no longer revokes: red', "stopped: walk, but its cover is gone")
# the readers, on texts of the real shapes: what permit_side and the cover's test read from them
PARSE = {
    S: '''pub fn permit_refusal(rflags: u64) -> u64 {
    let c = cur()
    let l = field(c, offset_of(Thread, lead))
    if (field(c, offset_of(Thread, pend)) | field(l, offset_of(Thread, gpend))) != 0 {
        return RP_PENDING
    }
    if (rflags & 0x100) != 0 {
        return RP_STEP
    }
    if ended_here() || owes_exit_stop() {
        return RP_ENDED
    }
    if trace_state.return_duty(c) {
        return RP_TRACE
    }
    if percpu.get(percpu.mine(), percpu.POKED) != 0 {
        return RP_RESCHED
    }
    if jdue.get() != 0 {
        return RP_VETO
    }
    0
}
''',
    TS: '''pub fn phase(s: u64) -> u64 { get(s, offset_of(TraceState, phase)) }
pub fn return_duty(s: u64) -> bool {
    phase(s) != 0
}
''',
}


# the same permit through the atomic accessors: `duty` for the thread's fields, `percpu.poked` for POKED
PERCPU = 'kernel/percpu/percpu.lu'
ATOMIC = {**PARSE, S: PARSE[S].replace('(field(c, offset_of(Thread, pend)) | field(l, offset_of(Thread, gpend)))',
                                       '(duty(c, offset_of(Thread, pend)) | duty(l, offset_of(Thread, gpend)))')
          .replace('percpu.get(percpu.mine(), percpu.POKED)', 'percpu.poked(percpu.mine())'),
          PERCPU: 'pub fn poked(rec: u64) -> u64 {\n    unsafe { ((rec + POKED) as *u64).atomic_load(Order.relaxed) }\n}\n'}


def selftest():
    ok, n = 0, 0
    for name, edit, want in CASES:
        pf, pc, wf, wc = sides()
        edit(pf, pc, wf, wc, True)
        got = compare(pf, pc, wf, wc, True)[0]
        good = (not got) if want is None else any(want in g for g in got)
        ok, n = ok + good, n + 1
        print(f'{"PASS" if good else "FAIL"} RET-PERMIT-SELFTEST {name}: {got[0] if got else "green"}'[:300])
    pf, pc, wf, wc = sides()
    got = compare(pf, pc, wf, wc, False)[0]
    good = any(COVER_CASE[1] in g for g in got)
    ok, n = ok + good, n + 1
    print(f'{"PASS" if good else "FAIL"} RET-PERMIT-SELFTEST {COVER_CASE[0]}: {got[0] if got else "green"}'[:300])
    bad = []
    f, c = permit_side(PARSE, bad)
    want = ({'pend', 'gpend', 'rflags.TF', 'TraceState.phase', 'percpu.POKED', 'jdue'}, {'sched.ended_here', 'sched.owes_exit_stop'})
    good = (f, c) == want and not bad
    ok, n = ok + good, n + 1
    print(f'{"PASS" if good else "FAIL"} RET-PERMIT-SELFTEST the permit\'s reader on its own shapes: {sorted(f)} {sorted(c)} {bad}'[:300])
    for name, files, wanted in (('the atomic accessors', ATOMIC, None),
                                ('percpu.poked that reads another word: red', {**ATOMIC, PERCPU: ATOMIC[PERCPU].replace('POKED', 'RESCHED')}, 'percpu.poked')):
        bad = []
        f, c = permit_side(files, bad)
        good = ((f, c) == want and not bad) if wanted is None else any(wanted in x for x in bad)
        ok, n = ok + good, n + 1
        print(f'{"PASS" if good else "FAIL"} RET-PERMIT-SELFTEST the permit\'s reader, {name}: {sorted(f)} {sorted(c)} {bad}'[:300])
    print(f'ret-permit-selftest: {ok} of {n} as wanted')
    return 0 if ok == n else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: ret-permit.py ROOT | --selftest')
    bad, p, w = agree(tree(sys.argv[1]))
    if bad:
        print(f'FAIL RET-PERMIT-AGREE: {len(bad)} faults: ' + ' | '.join(bad[:3]))
        for b in bad:
            print(f'INFO RET-PERMIT-AGREE: {b}')
        sys.exit(1)
    print(f'PASS RET-PERMIT-AGREE: the walk ({len(w)} duties) and the permit ({len(p)}) agree duty for duty: '
          + '; '.join(f'{d} {AGREE[d][0]}' for d in sorted(AGREE)))
