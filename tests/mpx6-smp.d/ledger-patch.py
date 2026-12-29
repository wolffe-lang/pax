#!/usr/bin/env python3
# tests/mpx6-smp.d/ledger-patch.py — the kernel lock's ledger lives in the test build alone (px166, stage 3). The
# shipped kernel's sources name no ledger; the test build (tools/build-kernel --test-words) applies
# tests/mpx6-smp.d/ledger.patch to its own copy of kernel/ (its hooks at each fresh take and release of the kernel
# lock, and /proc/pax-klock), beside tests/mpx6-smp.d/testwords.lu in kernel/testwords' place. Two rows:
#   LEDGER-PATCH      the patch touches kernel/interrupts, kernel/klock, kernel/procfs, (stage 3a's first unit)
#                     kernel/sync and (its second) kernel/user, kernel/tlb, kernel/sched, kernel/paging, kernel/heap,
#                     kernel/frames and kernel/vm, and (pax#849) kernel/block, whose waits for a disk give the
#                     lock back as a memory call's do, alone; every line it adds is one of the ledger's forms (a comment, `use testwords`, a
#                     `testwords.ledger_*` call, /proc/pax-klock's entry (and pax#957's /proc/pax-diskwait,
#                     `testwords.disk_text`); `use lockled`, `let t0 = lockled.now()`,
#                     `lockled.took(lock, t0)`, `lockled.gave(lock)`; stage 3a's second unit: `var spun: u64 = 0`,
#                     `spun += 1`, `lockled.took(lock, t0, spun)`, `use clock`, `testwords.ledger_clock(t2,
#                     clock.now_ns())`, `testwords.ledger_gave_call()`, `var holder: u64 = 0`, `holder = seen`,
#                     `lockled.took_tlb(w, t0, spun, holder)`,
#                     `lockled.gave_tlb(w)`, `lockled.at_switch(percpu.index())`, `lockled.mm_for(w, field(o,
#                     offset_of(Thread, owns)) * field(o, offset_of(Thread, cr3)))`, `lockled.at_table(pml4, va, tlb.user_of(pml4))`,
#                     `lockled.at_alloc()`, `lockled.gap_frames|gap_brk|gap_shoot|gap_entry|gap_restart()`; the memory call's
#                     entry: `lockled.mm_tried(round, w, h)`, `let tw = lockled.now()`, `lockled.mm_offwait(tw,
#                     round)`, `lockled.mm_fallback()`, `lockled.mm_deferred()`, `lockled.mm_healed()`; stage 3a.3's
#                     shared retry: `lockled.restart_tried(round, mm_same(s, tid, lead, owner, otid, cr3, epoch))` and
#                     `lockled.restart_waited(mm_same(s, tid, lead, owner, otid, cr3, epoch))`; pax#850's gate:
#                     `lockled.gate_waited()`; pax#851's overtakes in kernel/klock's `enter`: `let a0 =
#                     testwords.ledger_look(t)`, `testwords.ledger_overtaken(a0, 0|passes)`, and the turn stall's
#                     `testwords.ledger_drew(t)`; pax#767's
#                     `let pva = testwords.pick_force()`, `if pva != 0 { tlb.page(0, pva); testwords.pick_line() }`; pax#767 part 2's
#                     one block of the old placement walks, exact: ORACLE_TEXT (the work counter has a separate overlay), and every
#                     line it removes comes back with
#                     `|| e == PAXKLOCK` added or as procfs's entry count one higher; and it applies to the checkout's
#                     kernel/ with its context exact (git apply). So the test build adds no lock, no interrupt mask and
#                     no other path (but the one shootdown `pick_force` asks, only under `pax.pickshoot`), and a kernel
#                     change under one of its hunks is red here before any build.
#   LEDGER-BRACKETS   in the test build's kernel (the patch applied to a copy of kernel/), every place that gives the
#                     kernel lock back for a call (`klock.give_for_call()`) closes its ledger hold first
#                     (`testwords.ledger_gave_call()` right before it), and every retake (`klock.take_after_call()`) is
#                     counted from a reading of its own (`let X = testwords.ledger_now()` right before it, and
#                     `testwords.ledger_retook(X)` or `testwords.ledger_took_sys(nr, X)` right after it; blank and comment
#                     lines between are skipped), with as many gives as retakes in each function. A retake the ledger
#                     does not count makes klock-overtakes' `takes` and the ledger's `fresh` differ, and leaves the
#                     giving processor's hold open across time it did not hold the lock (pax#955: sched.mm_exit).
#   KERNEL-NO-LEDGER  kernel/ and boot/ name no ledger (`ledger_`, `klock-ledger`, `pax-klock`, `PAXKLOCK`), no lock
#                     rank (`lockled`, `smpdebug`, `rankflip`, `LOCK-RANK`) and (stage 3a, unit 2) no frames audit
#                     (`frameaudit`, `pax-frames`, `PAXFRAMES`) and (pax#957) no wait record's file (`disk_text`,
#                     `pax-diskwait`, `PAXDISKWAIT`): the shipped kernel is built from them as they are.
#   BUILD-KERNEL-TESTONLY  tools/build-kernel names the test-build modules (lockled, frameaudit) and the work-counter
#                     overlay inside its --test-words block alone, so the shipped kernel's build never runs those lines.
#   ledger-patch.py ROOT        the rows for a checkout (exit 1 if any is red)
#   ledger-patch.py --selftest  each row red and green on synthetic trees
import os, pathlib, re, shutil, subprocess, sys, tempfile

FILES = ('kernel/block/block.lu', 'kernel/execctx/execctx.lu', 'kernel/frames/frames.lu', 'kernel/heap/heap.lu', 'kernel/interrupts/interrupts.lu', 'kernel/klock/klock.lu',
         'kernel/paging/paging.lu', 'kernel/process/process.lu', 'kernel/procfs/procfs.lu', 'kernel/sched/sched.lu', 'kernel/sync/sync.lu',
         'kernel/tlb/tlb.lu', 'kernel/user/user.lu', 'kernel/vm/vm.lu')
FORMS = [
    r'',
    r'//.*',
    r'use testwords',
    r'(let \w+ = |n = )?testwords\.ledger_(now|took|gave|gave_call|text)\((unsafe \{ f as u64 \}, \w+|base)?\)( //.*)?',
    r'pub const PAXKLOCK: u64 = \d+',
    r'const G_PAXKLOCK: u64 = \d+( //.*)?',
    r'if e == PAXKLOCK \{ return ("pax-klock"|G_PAXKLOCK) \}( //.*)?',
    r'\} else if g == G_PAXKLOCK \{',
    r'use lockled',
    r'let t0 = lockled\.now\(\)',
    r'lockled\.(took\(lock, t0\)|gave\(lock\))',
    # stage 3a, unit 2: the failed looks and exchanges counted in a local of the hook's own, passed to lockled
    r'var spun: u64 = 0',
    r'spun \+= 1',
    r'lockled\.took\(lock, t0, spun\)',
    # stage 3a, unit 2: kernel/user's memory call, its fresh retake of the kernel lock keyed by the call's number
    r'testwords\.ledger_took_sys\(nr, t0\)',
    r'testwords\.ledger_retook\(t0\)',
    # pax#955: the thread exit's retake (sched.mm_exit), read into `tx` because its `t0` is the exit's start, which
    # mm_exit_late(t0) reads after the take
    r'testwords\.ledger_retook\(tx\)',
    # stage 3a, unit 2 (KLOCK-LEDGER (c)): CPU 0's tick hands testwords kernel/clock's reading between two TSC reads
    r'use clock',
    r'testwords\.ledger_clock\(t2, clock\.now_ns\(\)\)',
    # stage 3a, unit 2 (lockled's new words and kinds 4-6): kernel/tlb's spin for the shoot word and the mm class,
    # kernel/sched's switch and mm take, kernel/paging's user-half writes, the runtime's allocator
    # §13 (b), the holder's call word: the owner the spin last saw, in a local of the hook's own, passed to lockled
    r'var holder: u64 = 0',
    r'holder = seen',
    r'lockled\.took_tlb\(w, t0, spun, holder\)',
    r'lockled\.gave_tlb\(w\)',
    r'lockled\.at_switch\(percpu\.index\(\)\)',
    # the space the word's area owns (owns is 1 or 0): a vfork child's own word, borrowing its parent's space, records 0
    r'lockled\.mm_for\(w, field\(o, offset_of\(Thread, owns\)\) \* field\(o, offset_of\(Thread, cr3\)\)\)',
    r'lockled\.at_table\(pml4, va, tlb\.user_of\(pml4\)\)( //.*)?',
    r'lockled\.build_for\(ctx, (rd\(ctx, ROOT\)|root|0)\)',
    r'lockled\.build_register\(ctx, (root|0), (true|false)\)',
    r'lockled\.at_build\(ctx, rd\(ctx, ROOT\)\)',
    r'lockled\.at_alloc\(\)( //.*)?',
    # §8: the plants' forcing words, waited in lockled (kernel/frames' alloc, kernel/vm's brk, kernel/tlb's request)
    # amendment 12: and the guards', in kernel/sched's wait off the kernel lock (`pax.entrygap`, armed by the probe);
    # stage 3a.3: and MEM-RESTART's step's, the same gap in the same wait under the probe's restart mark
    r'lockled\.gap_(frames|brk|shoot|entry|restart)\(\)( //.*)?',
    # amendments 11 and 12: kernel/user's entry, each try counted in its round (`mm_tried`: a refusal or another word
    # after a wait), its waits off the kernel lock timed from a reading of its own and counted in their round, and its
    # fallback to the wait under the lock
    r'lockled\.mm_tried\(round, w, h\)',
    # stage 3a.3 (the restart witness): kernel/sched's shared retry, its try in its round and its retake after each
    # wait, each counted with the caller's identity as the hook itself recomputes it (MEM-RESTART's stale and refused)
    r'lockled\.restart_tried\(round, mm_same\(s, tid, lead, owner, otid, cr3, epoch\)\)',
    r'lockled\.restart_waited\(mm_same\(s, tid, lead, owner, otid, cr3, epoch\)\)',
    # pax#850: kernel/sched's gate, its waits off the kernel lock for a busy mm word counted as it takes the lock again
    r'lockled\.gate_waited\(\)',
    # pax#851: kernel/klock's `enter`, the acquisitions counted at an entry's first look and, holding the lock, the ones
    # others made meanwhile (with the times the entry was passed over: 0 before the fair lock)
    r'let a0 = testwords\.ledger_look\(t\)',
    # KLOCK-FREE-COUNT's turn stall (`pax.turnstall`): each ticket `enter` draws kept for the test kernel, the first
    # through ledger_look and a new one after a pass-over here
    r'testwords\.ledger_drew\(t\)',
    r'testwords\.ledger_overtaken\(a0, (0|passes)\)( //.*)?',
    # amendment 13: kernel/sched's try, a deferral to another thread's reservation and a stale reservation healed
    r'lockled\.mm_(deferred|healed)\(\)( //.*)?',
    r'let tw = lockled\.now\(\)',
    r'lockled\.mm_offwait\(tw, round\)',
    r'lockled\.mm_fallback\(\)',
    # stage 3a, unit 2: /proc/pax-frames, the frames audit (tests/mpx6-smp.d/frameaudit.lu), beside /proc/pax-klock
    r'use frameaudit',
    r'pub const PAXFRAMES: u64 = \d+',
    r'const G_PAXFRAMES: u64 = \d+( //.*)?',
    r'if e == PAXFRAMES \{ return ("pax-frames"|G_PAXFRAMES) \}( //.*)?',
    r'\} else if g == G_PAXFRAMES \{',
    r'n = frameaudit\.text\(base\)( //.*)?',
    # pax#957: /proc/pax-diskwait, the wait record (tests/mpx6-smp.d/testwords.lu's `disk_text`), beside them
    r'pub const PAXDISKWAIT: u64 = \d+',
    r'const G_PAXDISKWAIT: u64 = \d+( //.*)?',
    r'if e == PAXDISKWAIT \{ return ("pax-diskwait"|G_PAXDISKWAIT) \}( //.*)?',
    r'\} else if g == G_PAXDISKWAIT \{',
    r'n = testwords\.disk_text\(base\)( //.*)?',
    # pax#767: one timed kernel-half shootdown from an application processor's tick (`pick_force` returns 0 without
    # `pax.pickshoot`)
    r'let pva = testwords\.pick_force\(\)( //.*)?',
    r'if pva != 0 \{ tlb\.page\(0, pva\); testwords\.pick_line\(\) \}',
    # The placement oracle is checked as a contiguous block (ORACLE_LINES), not by form.
]
NAMES = re.compile(r'ledger_|klock-ledger|pax-klock|PAXKLOCK|lockled|smpdebug|rankflip|LOCK-RANK|frameaudit|pax-frames|PAXFRAMES|'
                   r'disk_text|pax-diskwait|PAXDISKWAIT')


def hunks(text):
    # the patch's files (from `+++ b/` lines) and its hunks as (file, [(kind, line)])
    files, out, cur, f = [], [], None, None
    for ln in text.splitlines():
        if ln.startswith('+++ '):
            f = ln[4:].split('\t')[0]
            f = f[2:] if f.startswith('b/') else f
            files.append(f)
            cur = None
        elif ln.startswith('--- ') or ln.startswith('diff ') or ln.startswith('index '):
            cur = None
        elif ln.startswith('@@'):
            cur = (f, [])
            out.append(cur)
        elif cur is not None and ln[:1] in (' ', '+', '-'):
            cur[1].append((ln[:1], ln[1:]))
    return files, out


def bump(r, a):
    m, n = re.fullmatch(r'pub const (ENTRIES|NONE): u64 = (\d+)', r.strip()), re.fullmatch(r'pub const (ENTRIES|NONE): u64 = (\d+)', a.strip())
    # stage 3a, unit 2: two test entries now, /proc/pax-klock and /proc/pax-frames; pax#957: three, /proc/pax-diskwait
    return bool(m and n and m[1] == n[1] and int(n[2]) == int(m[2]) + 3)


def check_patch(root):
    p = pathlib.Path(root) / 'tests/mpx6-smp.d/ledger.patch'
    if not p.exists():
        return ['no tests/mpx6-smp.d/ledger.patch']
    files, hs = hunks(p.read_text())
    why = []
    if sorted(set(files)) != sorted(FILES):
        why.append(f'it touches {sorted(set(files))}, want {sorted(FILES)}')
    for f, lines in hs:
        removed = [l for k, l in lines if k == '-']
        added = [l for k, l in lines if k == '+']
        paired = set()
        for r in removed:
            m = next((i for i, a in enumerate(added) if i not in paired and
                      (a.replace(' || e == PAXKLOCK', '').replace(' || e == PAXFRAMES', '').replace(' || e == PAXDISKWAIT', '') == r
                       and a != r
                       or bump(r, a) or f == 'kernel/vm/vm.lu'
                       and a == re.sub(r'^fn (pick|place)\(', r'fn \1_walk(', r) and a != r)), None)
            if m is None:
                why.append(f'{f}: a removed line not given back: {r.strip()[:80]!r}')
            else:
                paired.add(m)
        oracle = {'kernel/vm/vm.lu': ORACLE_TEXT, 'kernel/paging/paging.lu': PAGING_ORACLE_TEXT}.get(f)
        if oracle:
            block = oracle.splitlines()
            k = next((j for j in range(len(added) - len(block) + 1) if added[j:j + len(block)] == block), None)
            if k is not None:
                paired |= set(range(k, k + len(block)))
        for i, a in enumerate(added):
            if i in paired:
                continue
            if not any(re.fullmatch(form, a.strip()) for form in FORMS):
                why.append(f'{f}: an added line not of the ledger\'s forms: {a.strip()[:80]!r}')
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td) / 'copy'
        for f in FILES:
            src = pathlib.Path(root) / f
            if src.exists():
                (t / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, t / f)
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=td)
        r = subprocess.run(['git', 'apply', '--check', str(p.resolve())], cwd=t, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            why.append('it does not apply to kernel/ as it is: ' + ' '.join(r.stderr.split())[:160])
    return why


GIVE, TAKE = 'klock.give_for_call()', 'klock.take_after_call()'
FN = re.compile(r'\s*(?:pub\s+)?fn\s+(\w+)\s*\(')
NOW = re.compile(r'let (\w+) = testwords\.ledger_now\(\)')


def near(lines, i, step):
    # the nearest line before (step -1) or after (step 1) line i that is neither blank nor a comment
    j = i + step
    while 0 <= j < len(lines) and (not lines[j].strip() or lines[j].strip().startswith('//')):
        j += step
    return lines[j].strip() if 0 <= j < len(lines) else ''


def bracket_sites(top):
    # each give and retake under top/kernel: (kind, 'module:function', 'file:line', bracketed)
    found = []
    for p in sorted((pathlib.Path(top) / 'kernel').rglob('*.lu')):
        fn, lines = None, p.read_text(errors='replace').split('\n')
        for i, line in enumerate(lines):
            m = FN.match(line)
            if m:
                fn = m[1]
            s = line.strip()
            if s not in (GIVE, TAKE):
                continue
            if s == GIVE:
                ok = near(lines, i, -1) == 'testwords.ledger_gave_call()'
            else:
                r, after = NOW.fullmatch(near(lines, i, -1)), near(lines, i, 1)
                ok = bool(r) and (after == f'testwords.ledger_retook({r[1]})'
                                  or re.fullmatch(rf'testwords\.ledger_took_sys\(\w+, {r[1]}\)', after) is not None)
            found.append(('give' if s == GIVE else 'take', f'{p.parent.name}:{fn}', f'{p.relative_to(top)}:{i + 1}', ok))
    return found


def check_brackets(root):
    # LEDGER-BRACKETS: (faults, sites) for the test build's kernel, the patch applied to a copy of kernel/
    p = pathlib.Path(root) / 'tests/mpx6-smp.d/ledger.patch'
    if not p.exists():
        return ['no tests/mpx6-smp.d/ledger.patch'], []
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td) / 'copy'
        shutil.copytree(pathlib.Path(root) / 'kernel', t / 'kernel')
        env = dict(os.environ, GIT_CEILING_DIRECTORIES=td)
        r = subprocess.run(['git', 'apply', str(p.resolve())], cwd=t, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            return ['the patch does not apply to kernel/ as it is, so the test build cannot be read: '
                    + ' '.join(r.stderr.split())[:120]], []
        found = bracket_sites(t)
    why = []
    for kind, name, where, ok in found:
        if not ok and kind == 'give':
            why.append(f'{name}: the give at {where} does not close its ledger hold first (testwords.ledger_gave_call())')
        elif not ok:
            why.append(f'{name}: the retake at {where} is not counted from a reading of its own (let X = '
                       'testwords.ledger_now() before it; testwords.ledger_retook(X) or ledger_took_sys(nr, X) after it)')
    for name in sorted({z[1] for z in found}):
        g = sum(1 for z in found if z[1] == name and z[0] == 'give')
        k = sum(1 for z in found if z[1] == name and z[0] == 'take')
        if g != k:
            why.append(f'{name}: {g} give(s) and {k} retake(s)')
    if not found:
        why.append("no klock.give_for_call() or klock.take_after_call() in the test build's kernel: nothing to check")
    return why, found


def check_kernel(root):
    hits = []
    for d, pat in (('kernel', '*.lu'), ('boot', '*.S')):
        for f in sorted((pathlib.Path(root) / d).rglob(pat)):
            for i, ln in enumerate(f.read_text(errors='replace').splitlines(), 1):
                if NAMES.search(ln):
                    hits.append(f'{f.relative_to(root)}:{i}')
    return hits


def check_build_kernel_text(text):
    # BUILD-KERNEL-TESTONLY: every line of tools/build-kernel (but comments) that names a test-build module (lockled,
    # frameaudit) lies inside its `if [ "$testwords" = 1 ]; then` block, which ends at the first `fi` back at its
    # indentation: so a build without --test-words never runs one, and the shipped kernel's build is the same with them
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.strip() == 'if [ "$testwords" = 1 ]; then'), None)
    if start is None:
        return ['tools/build-kernel has no `if [ "$testwords" = 1 ]; then` block']
    ind = len(lines[start]) - len(lines[start].lstrip())
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() == 'fi' and
                len(lines[i]) - len(lines[i].lstrip()) == ind), None)
    if end is None:
        return ['tools/build-kernel\'s --test-words block has no `fi`']
    why = []
    for i, l in enumerate(lines):
        if l.strip().startswith('#') or not re.search(r'lockled|frameaudit|pickwork\.patch', l):
            continue
        if not start < i < end:
            why.append(f'tools/build-kernel:{i + 1} names a test-build module outside the --test-words block')
    return why


def rows(root):
    rc = 0
    why = check_patch(root)
    if why:
        print(f'FAIL LEDGER-PATCH: {"; ".join(why[:3])}' + (f' (and {len(why) - 3} more)' if len(why) > 3 else ''))
        rc = 1
    else:
        names = ', '.join(f.split('/')[1] for f in FILES)
        print(f'PASS LEDGER-PATCH: tests/mpx6-smp.d/ledger.patch touches kernel/ {names} alone, adds only the ledger\'s '
              f'forms, and applies to kernel/ as it is')
    why, found = check_brackets(root)
    gives, takes = [z for z in found if z[0] == 'give'], [z for z in found if z[0] == 'take']
    tally = (f'{sum(z[3] for z in gives)} of {len(gives)} gives and {sum(z[3] for z in takes)} of {len(takes)} retakes '
             'bracketed')
    if why:
        print(f'FAIL LEDGER-BRACKETS: {tally}; {"; ".join(why[:3])}' + (f' (and {len(why) - 3} more)' if len(why) > 3 else ''))
        rc = 1
    else:
        print(f'PASS LEDGER-BRACKETS: {tally}, in {len({z[1] for z in found})} functions '
              f'({", ".join(sorted({z[1] for z in found}))}): each give closes its ledger hold first and each retake '
              'is counted from a reading of its own, so klock-overtakes\' takes and the ledger\'s fresh agree')
    bk = pathlib.Path(root) / 'tools/build-kernel'
    bw = check_build_kernel_text(bk.read_text()) if bk.exists() else ['no tools/build-kernel']
    if bw:
        print(f'FAIL BUILD-KERNEL-TESTONLY: {"; ".join(bw[:3])}')
        rc = 1
    else:
        print('PASS BUILD-KERNEL-TESTONLY: tools/build-kernel keeps lockled, frameaudit and the work overlay inside '
              'its --test-words block; a shipped build never runs those lines')
    hits = check_kernel(root)
    if hits:
        print(f'FAIL KERNEL-NO-LEDGER: kernel/ or boot/ names the ledger at {hits[:4]}' + (f' and {len(hits) - 4} more' if len(hits) > 4 else ''))
        rc = 1
    else:
        print('PASS KERNEL-NO-LEDGER: kernel/ and boot/ name no ledger and no lock rank; the shipped kernel is built '
              'without them')
    return rc


# --- the self-test -------------------------------------------------------------------------------------------------
BASE = {
    'kernel/interrupts/interrupts.lu': 'fn pax_interrupt(f: *Frame) -> *Frame {\n    let fresh = klock.enter()\n    if fresh {\n'
                                       '        sched.ambient_resume()\n    }\n    f\n}\n',
    'kernel/klock/klock.lu': 'use percpu\n\npub fn leave() {\n    depth_down()\n    release()\n}\n',
    'kernel/procfs/procfs.lu': 'pub const ENTRIES: u64 = 69\npub const NONE: u64 = 69\n\npub fn fixed(e: u64) -> bool {\n'
                               '    e < PIDDIR || e == CMDLINE\n}\n\npub fn name(e: u64) -> str {\n    if e == CMDLINE { return "cmdline" }\n    ""\n}\n'
                               '\nfn make(g: u64) {\n    if g == G_A {\n        n = a(base)\n    }\n}\n',
    'kernel/sched/sched.lu': 'use tlb\n\nfn run_next() -> u64 {\n    switch()\n}\n\npub fn mm_take(s: u64) -> (u64, u64) {\n'
                             '    let w = own_area(o) + A_MM * 8\n    (w, tlb.lock(w))\n}\n',
    # stage 3a, unit 2: kernel/tlb's spin for the mm and shoot words, kernel/paging's user-half writes, the runtime's
    # allocator
    'kernel/tlb/tlb.lu': 'use percpu\n\npub fn lock(w: u64) -> u64 {\n    let saved = sync.irq_save()\n    while !held {\n'
                         '        let seen = load(w)\n        if !held {\n            answer()\n        }\n    }\n    saved\n}\n\n'
                         'pub fn unlock(w: u64, saved: u64) {\n'
                         '    store(w)\n    sync.irq_restore(saved)\n}\n',
    'kernel/paging/paging.lu': 'use tlb\n\npub fn map_user(pml4: u64, va: u64, pa: u64, flags: u64) -> u64 ! MapError {\n'
                               '    write(pml4, va, pa, flags)\n}\n',
    'kernel/heap/heap.lu': 'use sync\n\nexport fn wolf_alloc(size: i64, align: i64) -> *u8 {\n    alloc(size, align)\n}\n',
    # §8: the plants' gaps in kernel/frames and kernel/vm
    'kernel/frames/frames.lu': 'use sync\n\nfn claim_free() -> u64 {\n    let f = w * WORD_BITS + b\n    clear_bit(fmap, f)\n'
                               '    f * FRAME\n}\n',
    'kernel/vm/vm.lu': 'use paging\n\npub fn brk(a: u64, pml4: u64, addr: u64) -> u64 {\n    check(a)\n    pg = have\n    map(pg)\n}\n',
    'kernel/sync/sync.lu': 'extern "c" fn pax_pause()\n\npub fn acquire(lock: u64) -> u64 {\n    let saved = irq_save()\n'
                           '    spin(lock)\n    saved\n}\n\npub fn release(lock: u64, saved: u64) {\n    store(lock)\n'
                           '    irq_restore(saved)\n}\n',
    # stage 3a, unit 2: kernel/user's memory calls give the kernel lock back and take it again
    'kernel/user/user.lu': 'use testwords\n\nfn mem_call(nr: u64) -> u64 {\n    if off {\n        klock.give_for_call()\n    }\n'
                           '    call()\n    if off {\n        klock.take_after_call()\n        sched.ambient_resume()\n    }\n    0\n}\n',
}
HOOKED = {
    'kernel/interrupts/interrupts.lu': 'fn pax_interrupt(f: *Frame) -> *Frame {\n    // the ledger: the TSC before the take\n'
                                       '    let t0 = testwords.ledger_now()\n    let fresh = klock.enter()\n    if fresh {\n'
                                       '        // # Safety: the frame\'s address.\n        testwords.ledger_took(unsafe { f as u64 }, t0)\n'
                                       '        sched.ambient_resume()\n    }\n    f\n}\n',
    'kernel/klock/klock.lu': 'use percpu\nuse testwords\n\npub fn leave() {\n    depth_down()\n    testwords.ledger_gave()\n    release()\n}\n',
    # stage 3a, unit 2: /proc/pax-frames beside it, the frames audit's (tests/mpx6-smp.d/frameaudit.lu); pax#957:
    # /proc/pax-diskwait, the wait record's (tests/mpx6-smp.d/testwords.lu's `disk_text`)
    'kernel/procfs/procfs.lu': 'use frameaudit\n\npub const ENTRIES: u64 = 72\npub const NONE: u64 = 72\npub const PAXKLOCK: u64 = 69\n'
                               'pub const PAXFRAMES: u64 = 70\npub const PAXDISKWAIT: u64 = 71\n\npub fn fixed(e: u64) -> bool {\n'
                               '    e < PIDDIR || e == CMDLINE || e == PAXKLOCK || e == PAXFRAMES || e == PAXDISKWAIT\n}\n\n'
                               'pub fn name(e: u64) -> str {\n'
                               '    if e == CMDLINE { return "cmdline" }\n    if e == PAXKLOCK { return "pax-klock" }\n'
                               '    if e == PAXFRAMES { return "pax-frames" }\n    if e == PAXDISKWAIT { return "pax-diskwait" }\n'
                               '    ""\n}\n\nfn make(g: u64) {\n    if g == G_A {\n'
                               '        n = a(base)\n    } else if g == G_PAXFRAMES {\n        n = frameaudit.text(base)\n'
                               '    } else if g == G_PAXDISKWAIT {\n        n = testwords.disk_text(base)\n    }\n}\n',
    # px166 (stage 3a, unit 1): kernel/sync's hooks into the test build's lockled
    'kernel/sync/sync.lu': '// lockled: each word\'s acquisitions and ranks\nuse lockled\n\nextern "c" fn pax_pause()\n\n'
                           'pub fn acquire(lock: u64) -> u64 {\n    let saved = irq_save()\n    let t0 = lockled.now()\n'
                           '    spin(lock)\n    lockled.took(lock, t0)\n    saved\n}\n\npub fn release(lock: u64, saved: u64) {\n'
                           '    lockled.gave(lock)\n    store(lock)\n    irq_restore(saved)\n}\n',
    # stage 3a, unit 2: the hold closed as the memory call gives the lock back, a fresh one opened as it takes it again
    'kernel/user/user.lu': 'use testwords\n\nfn mem_call(nr: u64) -> u64 {\n    if off {\n        testwords.ledger_gave_call()\n'
                           '        klock.give_for_call()\n    }\n    call()\n    if off {\n        let t0 = testwords.ledger_now()\n'
                           '        klock.take_after_call()\n        testwords.ledger_took_sys(nr, t0)\n        sched.ambient_resume()\n'
                           '    }\n    0\n}\n',
    # stage 3a, unit 2: kind 4 at the switch, the mm word's recorded PML4 for kind 5
    'kernel/sched/sched.lu': 'use lockled\nuse tlb\n\nfn run_next() -> u64 {\n    lockled.at_switch(percpu.index())\n    switch()\n}\n\n'
                             'pub fn mm_take(s: u64) -> (u64, u64) {\n    let w = own_area(o) + A_MM * 8\n'
                             '    lockled.mm_for(w, field(o, offset_of(Thread, owns)) * field(o, offset_of(Thread, cr3)))\n    (w, tlb.lock(w))\n}\n',
    # the shoot word and the mm class counted as kernel/sync's words are
    'kernel/tlb/tlb.lu': 'use lockled\nuse percpu\n\npub fn lock(w: u64) -> u64 {\n    let saved = sync.irq_save()\n'
                         '    let t0 = lockled.now()\n    var spun: u64 = 0\n    var holder: u64 = 0\n    while !held {\n'
                         '        let seen = load(w)\n        if !held {\n            spun += 1\n            holder = seen\n'
                         '            answer()\n        }\n    }\n    lockled.took_tlb(w, t0, spun, holder)\n    saved\n}\n\n'
                         'pub fn unlock(w: u64, saved: u64) {\n    lockled.gave_tlb(w)\n    store(w)\n    sync.irq_restore(saved)\n}\n',
    # kind 5: a user-half write checked against the recorded PML4s, the space's other processors given
    'kernel/paging/paging.lu': 'use lockled\nuse tlb\n\npub fn map_user(pml4: u64, va: u64, pa: u64, flags: u64) -> u64 ! MapError {\n'
                               '    lockled.at_table(pml4, va, tlb.user_of(pml4)) // kind 5\n    write(pml4, va, pa, flags)\n}\n',
    # kind 6: the runtime's allocation without the kernel lock
    'kernel/heap/heap.lu': 'use lockled\nuse sync\n\nexport fn wolf_alloc(size: i64, align: i64) -> *u8 {\n    lockled.at_alloc()\n'
                           '    alloc(size, align)\n}\n',
    # §8: the framesgap and brkgap plants' forcing words, waited in lockled
    'kernel/frames/frames.lu': 'use lockled\nuse sync\n\nfn claim_free() -> u64 {\n    let f = w * WORD_BITS + b\n'
                               '    lockled.gap_frames() // pax.framesgap\n    clear_bit(fmap, f)\n    f * FRAME\n}\n',
    'kernel/vm/vm.lu': 'use lockled\nuse paging\n\npub fn brk(a: u64, pml4: u64, addr: u64) -> u64 {\n    check(a)\n'
                       '    lockled.gap_brk()\n    pg = have\n    map(pg)\n}\n',
}


BASE['kernel/execctx/execctx.lu'] = 'use tlb\n\npub fn hold(ctx: u64) -> u64 {\n    let saved = tlb.lock(ctx)\n    saved\n}\n\npub fn require_word(ctx: u64) {\n    live(ctx)\n    check(ctx)\n}\n'
HOOKED['kernel/execctx/execctx.lu'] = 'use lockled\nuse tlb\n\npub fn hold(ctx: u64) -> u64 {\n    let saved = tlb.lock(ctx)\n    lockled.build_for(ctx, rd(ctx, ROOT))\n    saved\n}\n\npub fn require_word(ctx: u64) {\n    live(ctx)\n    lockled.at_build(ctx, rd(ctx, ROOT))\n    check(ctx)\n}\n'


# pax#849: kernel/block's wait for a disk gives the lock back and takes it again, hooked as build_exec's is
BASE['kernel/block/block.lu'] = 'use sync\n\npub fn gap(disk: u64) -> bool {\n    klock.give_for_call()\n    spin(disk)\n    klock.take_after_call()\n    sched.ambient_resume()\n    true\n}\n'
HOOKED['kernel/block/block.lu'] = 'use sync\nuse testwords\n\npub fn gap(disk: u64) -> bool {\n    testwords.ledger_gave_call()\n    klock.give_for_call()\n    spin(disk)\n    let t0 = testwords.ledger_now()\n    klock.take_after_call()\n    testwords.ledger_retook(t0)\n    sched.ambient_resume()\n    true\n}\n'


BASE['kernel/process/process.lu'] = 'use testwords\n\nfn build_exec() {\n    klock.give_for_call()\n    memory()\n    klock.take_after_call()\n    sched.ambient_resume()\n}\n'
HOOKED['kernel/process/process.lu'] = 'use testwords\n\nfn build_exec() {\n    testwords.ledger_gave_call()\n    klock.give_for_call()\n    memory()\n    let t0 = testwords.ledger_now()\n    klock.take_after_call()\n    testwords.ledger_retook(t0)\n    sched.ambient_resume()\n}\n'


def make(td, base, hooked, kernel=None):
    # ROOT with kernel/ as `kernel` (base unless given) and the patch from `base` to `hooked`
    root = pathlib.Path(td) / 'root'
    a, b = pathlib.Path(td) / 'a', pathlib.Path(td) / 'b'
    for d in (root, a, b):
        shutil.rmtree(d, ignore_errors=True)
    for f, s in (kernel or base).items():
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text(s)
    for d, files in ((a, base), (b, {**base, **hooked})):
        for f, s in files.items():
            (d / f).parent.mkdir(parents=True, exist_ok=True)
            (d / f).write_text(s)
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=td)
    r = subprocess.run(['git', 'diff', '--no-index', '--no-prefix', 'a', 'b'], cwd=td, env=env, capture_output=True, text=True)
    # with --no-prefix, the directories a and b give the patch the paths a/kernel/... and b/kernel/..., as `git diff`
    # writes them in a checkout
    patch = r.stdout
    (root / 'tests/mpx6-smp.d').mkdir(parents=True, exist_ok=True)
    (root / 'tests/mpx6-smp.d/ledger.patch').write_text(patch)
    return root


PAGING_ORACLE_TEXT = '''/// Test-only: the placement oracle requires no 1 GiB or 2 MiB user leaves. Inspect present user tables only.
pub fn pick_has_large(pml4: u64) -> bool {
    var i: u64 = 0
    while i < KERNEL_FIRST {
        let e4 = entry(pml4, i)
        if e4 & P != 0 {
            var j: u64 = 0
            while j < ENTRIES {
                let e3 = entry(e4 & ADDR, j)
                if e3 & P != 0 {
                    if e3 & PS != 0 {
                        return true
                    }
                    var k: u64 = 0
                    while k < ENTRIES {
                        let e2 = entry(e3 & ADDR, k)
                        if e2 & P != 0 && e2 & PS != 0 {
                            return true
                        }
                        k += 1
                    }
                }
                j += 1
            }
        }
        i += 1
    }
    false
}

'''

ORACLE_TEXT = '''// The test build's old page walks are pure: no cursor write or shootdown. Compare against the actual
// `pick` (including calls made directly by mremap) and the fixed placement walk.
fn same_aligned(a: u64) -> bool {
    var i: u64 = 0
    while i < RESV {
        let lo = get(a, A_RESV + i * 2)
        if lo != 0 && (lo % PAGE != 0 || hi_of(a, i) % PAGE != 0) {
            return false
        }
        i += 1
    }
    var r: u64 = 0
    while r < get(a, A_MAPS_TOP) {
        let lo = mw(a, r, M_LO)
        if lo != 0 && (lo % PAGE != 0 || mw(a, r, M_HI) % PAGE != 0) {
            return false
        }
        r += 1
    }
    true
}

fn same_pick(a: u64, pml4: u64, n: u64) -> u64 {
    var top = get(a, A_MMAP)
    if top == 0 {
        top = MMAP_TOP
    }
    var again = top != MMAP_TOP
    while top >= LOW + n || again {
        if top < LOW + n {
            again = false
            top = MMAP_TOP
            continue
        }
        let lo = top - n
        var pg = top
        var clash: u64 = 0
        while pg > lo && clash == 0 {
            pg -= PAGE
            if mapped(pml4, pg) != 0 {
                clash = pg + 1
            } else {
                let rl = reserved_from(a, pg)
                if rl != 0 {
                    clash = rl + 1
                } else {
                    let r = map_at(a, pg)
                    if r != MAPS {
                        clash = mw(a, r, M_LO) + 1
                    }
                }
            }
        }
        if clash == 0 {
            return lo
        }
        top = clash - 1
    }
    0
}

fn same_fixed(a: u64, pml4: u64, addr: u64, n: u64, flags: u64, extra: u64) -> u64 {
    if !testwords.same_on() {
        return 1
    }
    if !same_aligned(a) || paging.pick_has_large(pml4) {
        return 5
    }
    if addr % PAGE != 0 {
        return NEG_EINVAL
    }
    if addr < LOW || addr >= paging.USER_TOP || n > paging.USER_TOP - addr {
        return NEG_ENOMEM
    }
    var pg = addr
    var over = false
    while pg < addr + n {
        if taken(a, pml4, pg) && flags & MAP_FIXED_NOREPLACE != 0 && flags & MAP_FIXED == 0 {
            return NEG_EEXIST
        }
        if !over && mapped(pml4, pg) != 0 {
            over = true
        }
        pg += PAGE
    }
    if over != (paging.next_leaf(pml4, addr, addr + n) < addr + n) {
        return 3
    }
    if !splits_ok(a, addr, addr + n, extra) {
        return NEG_ENOMEM
    }
    addr
}

fn pick(a: u64, pml4: u64, n: u64) -> u64 {
    var exp: u64 = 1
    if testwords.same_on() {
        exp = if !same_aligned(a) || paging.pick_has_large(pml4) { 5 } else { same_pick(a, pml4, n) }
    }
    let r = pick_walk(a, pml4, n)
    testwords.same_check(exp, r, false)
    r
}

fn place(a: u64, pml4: u64, addr: u64, n: u64, flags: u64, extra: u64) -> u64 {
    if flags & (MAP_FIXED | MAP_FIXED_NOREPLACE) == 0 {
        return place_walk(a, pml4, addr, n, flags, extra)
    }
    let exp = same_fixed(a, pml4, addr, n, flags, extra)
    let r = place_walk(a, pml4, addr, n, flags, extra)
    testwords.same_check(exp, r, true)
    r
}

'''

def selftest():
    cases = []
    with tempfile.TemporaryDirectory() as td:
        def run(name, base, hooked, want_patch, want_kernel, kernel=None, drop_patch=False, says=None):
            root = make(td, base, hooked, kernel)
            if drop_patch:
                (root / 'tests/mpx6-smp.d/ledger.patch').unlink()
            wp, wk = check_patch(root), check_kernel(root)
            ok = (not wp) == want_patch and (not wk) == want_kernel and (says is None or any(re.search(says, w) for w in wp + wk))
            cases.append(ok)
            print(f'{"PASS" if ok else "FAIL"} LEDGER-PATCH-SELFTEST {name}: patch {"green" if not wp else "red"}, kernel '
                  f'{"green" if not wk else "red"}' + ('' if ok else f'; {wp[:2]} {wk[:2]}'))
        run('the ledger as a patch on a clean kernel: both green', BASE, HOOKED, True, True)
        run('exec retake invents another class: red', BASE, {**HOOKED, 'kernel/process/process.lu': HOOKED['kernel/process/process.lu'].replace('ledger_retook(t0)', 'ledger_took_sys(59, t0)')}, False, True, says=r"not of the ledger's forms")
        run('exec retake uses a constant time: red', BASE, {**HOOKED, 'kernel/process/process.lu': HOOKED['kernel/process/process.lu'].replace('ledger_retook(t0)', 'ledger_retook(0)')}, False, True, says=r"not of the ledger's forms")
        run('exec hook removes memory work: red', BASE, {**HOOKED, 'kernel/process/process.lu': HOOKED['kernel/process/process.lu'].replace('    memory()\n','')}, False, True, says=r'a removed line not given back')
        run('exec source changed under its hook: red', BASE, HOOKED, False, True, kernel={**BASE, 'kernel/process/process.lu': BASE['kernel/process/process.lu'].replace('memory()', 'other_memory()')}, says=r'does not apply')
        run('the patch reaches kernel/elf too: red', {**BASE, 'kernel/elf/elf.lu': 'pub fn load() {\n    read()\n}\n'},
            {**HOOKED, 'kernel/elf/elf.lu': 'pub fn load() {\n    testwords.ledger_gave()\n    read()\n}\n'}, False, True,
            says=r'it touches')
        run('the patch takes the lock itself: red', BASE, {**HOOKED, 'kernel/klock/klock.lu': HOOKED['kernel/klock/klock.lu'].replace(
            '    testwords.ledger_gave()\n', '    testwords.ledger_gave()\n    klock.enter()\n')}, False, True, says=r"not of the ledger's forms")
        run('the patch masks interrupts: red', BASE, {**HOOKED, 'kernel/interrupts/interrupts.lu': HOOKED['kernel/interrupts/interrupts.lu'].replace(
            '    let t0 = testwords.ledger_now()\n', '    let t0 = testwords.ledger_now()\n    pax_cli()\n')}, False, True, says=r"not of the ledger's forms")
        run('the patch drops a kernel line: red', BASE, {**HOOKED, 'kernel/klock/klock.lu': HOOKED['kernel/klock/klock.lu'].replace('    depth_down()\n', '')},
            False, True, says=r'a removed line not given back')
        run('kernel/klock changed under a hunk: red before any build', BASE, HOOKED, False, True,
            kernel={**BASE, 'kernel/klock/klock.lu': BASE['kernel/klock/klock.lu'].replace('    depth_down()\n', '    depth_down_now()\n')},
            says=r'does not apply')
        run('no patch: red', BASE, HOOKED, False, True, drop_patch=True, says=r'no tests/mpx6-smp\.d/ledger\.patch')
        run('kernel/ still calls the ledger: red', BASE, HOOKED, False, False,
            kernel={**BASE, 'kernel/klock/klock.lu': HOOKED['kernel/klock/klock.lu']}, says=r'kernel/klock/klock\.lu:\d')
        run('kernel/ names /proc/pax-klock elsewhere: red', BASE, HOOKED, True, False,
            kernel={**BASE, 'kernel/elf/elf.lu': 'pub fn load() {\n    read() // pax-klock\n}\n'},
            says=r'kernel/elf/elf\.lu:2')
        # px166 (stage 3a, unit 1): kernel/sync's hooks, and the names of the lock ranks
        run('the patch takes a second lock in kernel/sync: red', BASE, {**HOOKED, 'kernel/sync/sync.lu': HOOKED['kernel/sync/sync.lu'].replace(
            '    lockled.took(lock, t0)\n', '    lockled.took(lock, t0)\n    spin(lock + 8)\n')}, False, True, says=r"not of the ledger's forms")
        run('the patch masks interrupts in kernel/sync: red', BASE, {**HOOKED, 'kernel/sync/sync.lu': HOOKED['kernel/sync/sync.lu'].replace(
            '    lockled.gave(lock)\n', '    lockled.gave(lock)\n    pax_cli()\n')}, False, True, says=r"not of the ledger's forms")
        run('the patch moves the release store: red', BASE, {**HOOKED, 'kernel/sync/sync.lu': HOOKED['kernel/sync/sync.lu'].replace(
            '    store(lock)\n    irq_restore(saved)\n', '    irq_restore(saved)\n')}, False, True, says=r'a removed line not given back')
        # stage 3a, unit 2: the hook counts the failed looks and exchanges (`spun`), lockled's contended count
        SPUN = HOOKED['kernel/sync/sync.lu'].replace('    let t0 = lockled.now()\n', '    let t0 = lockled.now()\n    var spun: u64 = 0\n').replace(
            '    spin(lock)\n', '    spin(lock)\n    spun += 1\n').replace('lockled.took(lock, t0)', 'lockled.took(lock, t0, spun)')
        run('the hook counts failed exchanges (spun): green', BASE, {**HOOKED, 'kernel/sync/sync.lu': SPUN}, True, True)
        run('the hook sets spun to a constant: red', BASE, {**HOOKED, 'kernel/sync/sync.lu': SPUN.replace('    spun += 1\n', '    spun = 5\n')},
            False, True, says=r"not of the ledger's forms")
        run('the hook passes lockled a constant for spun: red', BASE, {**HOOKED, 'kernel/sync/sync.lu': SPUN.replace(
            'lockled.took(lock, t0, spun)', 'lockled.took(lock, t0, 1)')}, False, True, says=r"not of the ledger's forms")
        run('the memory call\'s retake keyed by another than its call: red', BASE, {**HOOKED, 'kernel/user/user.lu':
            HOOKED['kernel/user/user.lu'].replace('ledger_took_sys(nr, t0)', 'ledger_took_sys(0, t0)')}, False, True,
            says=r"not of the ledger's forms")
        # stage 3a, unit 2 (KLOCK-LEDGER (c), amendment 3): CPU 0's tick hands testwords kernel/clock's reading between
        # two TSC reads (testwords sits below kernel/clock: its own `use clock` would close an import cycle through tlb)
        CLOCK = 'use clock\n' + HOOKED['kernel/interrupts/interrupts.lu'].replace('    let t0 = testwords.ledger_now()\n',
            '    let t2 = testwords.ledger_now()\n    testwords.ledger_clock(t2, clock.now_ns())\n    let t0 = testwords.ledger_now()\n')
        run('the tick hands testwords the clock\'s reading: green', BASE, {**HOOKED, 'kernel/interrupts/interrupts.lu': CLOCK},
            True, True)
        run('the tick hands testwords a constant for the clock: red', BASE, {**HOOKED, 'kernel/interrupts/interrupts.lu':
            CLOCK.replace('clock.now_ns()', '5')}, False, True, says=r"not of the ledger's forms")
        run('the patch imports another module: red', BASE, {**HOOKED, 'kernel/interrupts/interrupts.lu':
            CLOCK.replace('use clock', 'use paging')}, False, True, says=r"not of the ledger's forms")
        # stage 3a, unit 2 (lockled's new words and kinds 4-6): each hook in its one form
        run('the tlb hook passes lockled a constant for spun: red', BASE, {**HOOKED, 'kernel/tlb/tlb.lu':
            HOOKED['kernel/tlb/tlb.lu'].replace('took_tlb(w, t0, spun, holder)', 'took_tlb(w, t0, 0, holder)')}, False,
            True, says=r"not of the ledger's forms")
        # stage 3a, unit 2 (§13 (b), the holder's call word): the holder the spin last saw, passed as it was seen
        run('the tlb hook passes lockled a constant for the holder: red', BASE, {**HOOKED, 'kernel/tlb/tlb.lu':
            HOOKED['kernel/tlb/tlb.lu'].replace('took_tlb(w, t0, spun, holder)', 'took_tlb(w, t0, spun, 1)')}, False,
            True, says=r"not of the ledger's forms")
        run('the tlb hook keeps a holder it did not see: red', BASE, {**HOOKED, 'kernel/tlb/tlb.lu':
            HOOKED['kernel/tlb/tlb.lu'].replace('            holder = seen\n', '            holder = 2\n')}, False, True,
            says=r"not of the ledger's forms")
        run('the tlb hook takes a second word: red', BASE, {**HOOKED, 'kernel/tlb/tlb.lu':
            HOOKED['kernel/tlb/tlb.lu'].replace('    lockled.gave_tlb(w)\n', '    lockled.gave_tlb(w)\n    lock(w + 8)\n')},
            False, True, says=r"not of the ledger's forms")
        run('mm_for records a PML4 other than the owner\'s: red', BASE, {**HOOKED, 'kernel/sched/sched.lu':
            HOOKED['kernel/sched/sched.lu'].replace('field(o, offset_of(Thread, cr3))', 'field(s, offset_of(Thread, cr3))')},
            False, True, says=r"not of the ledger's forms")
        run('mm_for records the cr3 whether or not the area owns it (a vfork child\'s own word passes): red', BASE,
            {**HOOKED, 'kernel/sched/sched.lu': HOOKED['kernel/sched/sched.lu'].replace(
                'field(o, offset_of(Thread, owns)) * field(o, offset_of(Thread, cr3))', 'field(o, offset_of(Thread, cr3))')},
            False, True, says=r"not of the ledger's forms")
        run('kind 5\'s hook told no other processor runs the space: red', BASE, {**HOOKED, 'kernel/paging/paging.lu':
            HOOKED['kernel/paging/paging.lu'].replace('tlb.user_of(pml4)', '0')}, False, True,
            says=r"not of the ledger's forms")
        run('the frames gap hook takes the frames word itself: red', BASE, {**HOOKED, 'kernel/frames/frames.lu':
            HOOKED['kernel/frames/frames.lu'].replace('    lockled.gap_frames() // pax.framesgap\n',
                                                      '    lockled.gap_frames() // pax.framesgap\n    sync.acquire(sync.frames())\n')},
            False, True, says=r"not of the ledger's forms")
        run('the memory call\'s release by the plain hook (no mm exception): green', BASE, {**HOOKED, 'kernel/user/user.lu':
            HOOKED['kernel/user/user.lu'].replace('ledger_gave_call()', 'ledger_gave()')}, True, True)
        # amendments 11 and 12: the memory call's entry tries its word (two looks and a take that cannot wait), and while
        # it is busy gives the kernel lock back, waits off it for the holder's give, and takes it again; after its rounds
        # it waits under the lock. The wait's turn gains the guards' forcing gap (`pax.entrygap`)
        WAIT_B = ('pub fn mm_wait_free(h: u64, g: u64) {\n    while !done {\n        done = tlb.gives(h - 1) != g\n'
                  '        if !done {\n            tlb.answer()\n            sync.relax()\n        }\n    }\n}\n')
        WAIT_H = WAIT_B.replace('            sync.relax()\n', '            sync.relax()\n            lockled.gap_entry()\n')
        ENTRY_B = ('fn mm_take_entry(nr: u64) -> (u64, u64) {\n    while round <= ROUNDS {\n'
                   '        let (w, saved, h, g) = sched.mm_try(sched.self_slot())\n        if h == 0 {\n'
                   '            return (w, saved)\n        }\n        klock.give_for_call()\n'
                   '        sched.mm_wait_free(h, g)\n        klock.take_after_call()\n        sched.ambient_resume()\n'
                   '        round += 1\n    }\n    sched.mm_take(sched.self_slot())\n}\n')
        ENTRY_H = ('fn mm_take_entry(nr: u64) -> (u64, u64) {\n    while round <= ROUNDS {\n'
                   '        let (w, saved, h, g) = sched.mm_try(sched.self_slot())\n        lockled.mm_tried(round, w, h)\n'
                   '        if h == 0 {\n            return (w, saved)\n        }\n        testwords.ledger_gave_call()\n'
                   '        klock.give_for_call()\n        let tw = lockled.now()\n        sched.mm_wait_free(h, g)\n'
                   '        lockled.mm_offwait(tw, round)\n        let t0 = testwords.ledger_now()\n'
                   '        klock.take_after_call()\n        testwords.ledger_took_sys(nr, t0)\n        sched.ambient_resume()\n'
                   '        round += 1\n    }\n    lockled.mm_fallback()\n    sched.mm_take(sched.self_slot())\n}\n')
        TB = {**BASE, 'kernel/sched/sched.lu': BASE['kernel/sched/sched.lu'] + '\n' + WAIT_B,
              'kernel/user/user.lu': BASE['kernel/user/user.lu'] + '\n' + ENTRY_B}
        TH = {**HOOKED, 'kernel/sched/sched.lu': HOOKED['kernel/sched/sched.lu'] + '\n' + WAIT_H,
              'kernel/user/user.lu': 'use lockled\n' + HOOKED['kernel/user/user.lu'] + '\n' + ENTRY_H}
        run('the entry\'s tries counted, its waits off the lock timed and gapped, its fallback counted: green', TB, TH,
            True, True)
        run('the entry\'s try counted in a constant round: red', TB, {**TH, 'kernel/user/user.lu': TH['kernel/user/user.lu'].replace(
            'mm_tried(round, w, h)', 'mm_tried(2, w, h)')}, False, True, says=r"not of the ledger's forms")
        run('the entry\'s try counted as refused whatever it took: red', TB, {**TH, 'kernel/user/user.lu':
            TH['kernel/user/user.lu'].replace('mm_tried(round, w, h)', 'mm_tried(round, 0, h)')}, False, True,
            says=r"not of the ledger's forms")
        run('the wait\'s gap hook takes a word: red', TB, {**TH, 'kernel/sched/sched.lu': TH['kernel/sched/sched.lu'].replace(
            '            lockled.gap_entry()\n', '            lockled.gap_entry()\n            tlb.lock(w)\n')}, False, True,
            says=r"not of the ledger's forms")
        run('the entry\'s wait timed from a constant: red', TB, {**TH, 'kernel/user/user.lu': TH['kernel/user/user.lu'].replace(
            'mm_offwait(tw, round)', 'mm_offwait(0, round)')}, False, True, says=r"not of the ledger's forms")
        run('the entry\'s wait counted in a constant round: red', TB, {**TH, 'kernel/user/user.lu': TH['kernel/user/user.lu'].replace(
            'mm_offwait(tw, round)', 'mm_offwait(tw, 1)')}, False, True, says=r"not of the ledger's forms")
        run('the entry\'s hook waits a second time: red', TB, {**TH, 'kernel/user/user.lu': TH['kernel/user/user.lu'].replace(
            '    lockled.mm_fallback()\n', '    lockled.mm_fallback()\n    sched.mm_wait_free(h, g)\n')}, False, True,
            says=r"not of the ledger's forms")
        run('the entry\'s fallback counted with the word taken by the hook: red', TB, {**TH, 'kernel/user/user.lu':
            TH['kernel/user/user.lu'].replace('    lockled.mm_fallback()\n', '    lockled.mm_fallback()\n    tlb.lock(w)\n')},
            False, True, says=r"not of the ledger's forms")
        # amendment 13: kernel/sched's try reserves the word's next entry for its waiter; a deferral to a reservation
        # and a stale reservation healed are counted
        TRY_B = ('pub fn mm_try_at(s: u64, last: bool) -> (u64, u64, u64, u64, u64) {\n    if stale(r) {\n'
                 '        put(na, 0)\n    }\n    if free && r != me {\n        return (w, 0, x, g, t)\n    }\n'
                 '    (w, tlb.lock(w), 0, 0, 0)\n}\n')
        TRY_H = TRY_B.replace('    if stale(r) {\n', '    if stale(r) {\n        lockled.mm_healed()\n').replace(
            '        return (w, 0, x, g, t)\n', '        lockled.mm_deferred()\n        return (w, 0, x, g, t)\n')
        RB = {**TB, 'kernel/sched/sched.lu': TB['kernel/sched/sched.lu'] + '\n' + TRY_B}
        RH = {**TH, 'kernel/sched/sched.lu': TH['kernel/sched/sched.lu'] + '\n' + TRY_H}
        run('the try\'s deferrals and healed reservations counted: green', RB, RH, True, True)
        run('the healed hook clears the reservation itself: red', RB, {**RH, 'kernel/sched/sched.lu':
            RH['kernel/sched/sched.lu'].replace('        lockled.mm_healed()\n', '        lockled.mm_healed()\n        put(na, 0)\n')},
            False, True, says=r"not of the ledger's forms")
        run('the deferral hook takes the word: red', RB, {**RH, 'kernel/sched/sched.lu': RH['kernel/sched/sched.lu'].replace(
            '        lockled.mm_deferred()\n', '        lockled.mm_deferred()\n        tlb.lock(w)\n')}, False, True,
            says=r"not of the ledger's forms")
        # stage 3a, unit 2 (the frames audit): its procfs entry in the patch's forms, its name kept out of kernel/
        run('the frames audit\'s entry generated by another module: red', BASE, {**HOOKED, 'kernel/procfs/procfs.lu':
            HOOKED['kernel/procfs/procfs.lu'].replace('frameaudit.text(base)', 'vm.audit(base)')}, False, True,
            says=r"not of the ledger's forms")
        # pax#957: the wait record's entry in the patch's forms, generated by the test words alone
        run('the wait record\'s entry generated by another module: red', BASE, {**HOOKED, 'kernel/procfs/procfs.lu':
            HOOKED['kernel/procfs/procfs.lu'].replace('testwords.disk_text(base)', 'block.disk_text(base)')}, False, True,
            says=r"not of the ledger's forms")
        run('one entry too few for the three test files: red', BASE, {**HOOKED, 'kernel/procfs/procfs.lu':
            HOOKED['kernel/procfs/procfs.lu'].replace('ENTRIES: u64 = 72', 'ENTRIES: u64 = 71')}, False, True,
            says=r"a removed line not given back")
        for word in ('frameaudit', 'pax-frames', 'PAXFRAMES', 'disk_text', 'pax-diskwait', 'PAXDISKWAIT'):
            run(f'kernel/ names {word}: red', BASE, HOOKED, True, False,
                kernel={**BASE, 'kernel/elf/elf.lu': f'pub fn load() {{\n    read() // {word}\n}}\n'},
                says=r'kernel/elf/elf\.lu:2')
        # BUILD-KERNEL-TESTONLY: tools/build-kernel names the test build's modules inside its --test-words block alone
        BK = ('tier=native testwords=0\nif [ "$testwords" = 1 ]; then\n    tw=$out/test-words\n'
              '    mkdir "$tw/kernel/lockled" && cp "$PAX_ROOT/tests/mpx6-smp.d/lockled.lu" "$tw/kernel/lockled/lockled.lu"\n'
              '    mkdir "$tw/kernel/frameaudit" && cp "$PAX_ROOT/tests/mpx6-smp.d/frameaudit.lu" "$tw/kernel/frameaudit/frameaudit.lu"\n'
              '    srcdir=$tw/kernel\nfi\nbuild "$srcdir"\n')
        for name, text, want in (
                ('the test modules copied inside the --test-words block: green', BK, True),
                ('the frames audit copied outside it (into every build): red',
                 BK.replace('    srcdir=$tw/kernel\nfi\n', '    srcdir=$tw/kernel\nfi\ncp "$PAX_ROOT/tests/mpx6-smp.d/frameaudit.lu" "$srcdir/frameaudit.lu"\n'), False),
                ('the work overlay applied outside it: red', BK + 'git apply pickwork.patch\n', False),
                ('no --test-words block: red', BK.replace('if [ "$testwords" = 1 ]; then', 'if true; then'), False)):
            w = check_build_kernel_text(text)
            ok = (not w) == want
            cases.append(ok)
            print(f'{"PASS" if ok else "FAIL"} LEDGER-PATCH-SELFTEST BUILD-KERNEL-TESTONLY {name}: {"green" if not w else "red"}'
                  + ('' if ok else f'; {w[:2]}'))
        for word in ('lockled', 'smpdebug', 'rankflip', 'LOCK-RANK'):
            run(f'kernel/ names {word}: red', BASE, HOOKED, True, False,
                kernel={**BASE, 'kernel/elf/elf.lu': f'pub fn load() {{\n    read() // {word}\n}}\n'},
                says=r'kernel/elf/elf\.lu:2')
        retry_b = '\nfn mm_restart() {\n    klock.give_for_call()\n    wait()\n    klock.take_after_call()\n}\n'
        retry_h = '\nfn mm_restart() {\n    testwords.ledger_gave_call()\n    klock.give_for_call()\n    wait()\n    let t0 = testwords.ledger_now()\n    klock.take_after_call()\n    testwords.ledger_retook(t0)\n}\n'
        rb={**BASE,'kernel/sched/sched.lu':BASE['kernel/sched/sched.lu']+retry_b}
        rh={**HOOKED,'kernel/sched/sched.lu':HOOKED['kernel/sched/sched.lu']+retry_h}
        run('generic retry restores the existing entry key: green',rb,rh,True,True)
        run('generic retry retimed from a constant: red',rb,{**rh,'kernel/sched/sched.lu':rh['kernel/sched/sched.lu'].replace('ledger_retook(t0)','ledger_retook(0)')},False,True)
        exec_b = 'use tlb\n\npub fn hold(ctx: u64) -> u64 {\n    let saved = tlb.lock(ctx)\n    saved\n}\n\npub fn require_word(ctx: u64) {\n    live(ctx)\n    check(ctx)\n}\n'
        exec_h = 'use lockled\nuse tlb\n\npub fn hold(ctx: u64) -> u64 {\n    let saved = tlb.lock(ctx)\n    lockled.build_for(ctx, rd(ctx, ROOT))\n    saved\n}\n\npub fn require_word(ctx: u64) {\n    live(ctx)\n    lockled.at_build(ctx, rd(ctx, ROOT))\n    check(ctx)\n}\n'
        eb={**BASE,'kernel/execctx/execctx.lu':exec_b}
        eh={**HOOKED,'kernel/execctx/execctx.lu':exec_h}
        run('private exec word registration and assertion: green',eb,eh,True,True)
        run('private exec registered through another word: red',eb,{**eh,'kernel/execctx/execctx.lu':exec_h.replace('build_for(ctx, rd(ctx, ROOT))','build_for(oldword, rd(ctx, ROOT))')},False,True)
        # stage 3a.3 (the restart witness): the shared retry's try after a wait and its retake each count the caller's
        # identity as the hook itself recomputes it (MEM-RESTART's stale and refused), never a value of its own
        same = 'mm_same(s, tid, lead, owner, otid, cr3, epoch)'
        rw_b = ('\npub fn mm_restart() -> (u64, u64) {\n    while round <= MM_RESTART_ROUNDS {\n        if !' + same + ' {\n'
                '            return (0, 0)\n        }\n        let (w, saved, h, g, t) = mm_try(s)\n        if h == 0 {\n'
                '            return (w, saved)\n        }\n        klock.give_for_call()\n        mm_wait_free(h, g, t)\n'
                '        klock.take_after_call()\n        ambient_resume()\n        round += 1\n    }\n    mm_take_last(s)\n}\n')
        rw_h = rw_b.replace('        let (w, saved, h, g, t) = mm_try(s)\n',
                            '        let (w, saved, h, g, t) = mm_try(s)\n        lockled.restart_tried(round, ' + same + ')\n').replace(
            '        ambient_resume()\n', '        ambient_resume()\n        lockled.restart_waited(' + same + ')\n')
        wb = {**BASE, 'kernel/sched/sched.lu': BASE['kernel/sched/sched.lu'] + rw_b}
        wh = {**HOOKED, 'kernel/sched/sched.lu': HOOKED['kernel/sched/sched.lu'] + rw_h}
        run('the restart witness recomputes the identity at the try and at the retake: green', wb, wh, True, True)
        for name, old, new in (
                ('the restart try counted with a constant identity', 'restart_tried(round, ' + same + ')', 'restart_tried(round, true)'),
                ('the restart try counted in a constant round', 'restart_tried(round, ' + same + ')', 'restart_tried(2, ' + same + ')'),
                ('the restart retake counted with a constant identity', 'restart_waited(' + same + ')', 'restart_waited(true)'),
                ('the restart retake checked against another space', 'restart_waited(' + same + ')',
                 'restart_waited(mm_same(s, tid, lead, owner, otid, 0, epoch))'),
                ('the restart hook refuses the caller itself', '        lockled.restart_tried(round, ' + same + ')\n',
                 '        lockled.restart_tried(round, ' + same + ')\n        return (0, 0)\n')):
            run(f'{name}: red', wb, {**wh, 'kernel/sched/sched.lu': wh['kernel/sched/sched.lu'].replace(old, new)}, False,
                True, says=r"not of the ledger's forms")
        # stage 3a.3: the step's own gap in the same wait (`pax.entrygap` under the restart mark), beside the guards'
        GAP_R = TH['kernel/sched/sched.lu'].replace('            lockled.gap_entry()\n',
                                                    '            lockled.gap_entry()\n            lockled.gap_restart()\n')
        run('the wait\'s restart gap beside the guards\': green', TB, {**TH, 'kernel/sched/sched.lu': GAP_R}, True, True)
        run('the wait\'s restart gap takes a word: red', TB, {**TH, 'kernel/sched/sched.lu': GAP_R.replace(
            '            lockled.gap_restart()\n', '            lockled.gap_restart()\n            tlb.lock(w)\n')}, False,
            True, says=r"not of the ledger's forms")
        # pax#767: one timed kernel-half shootdown from an application processor's tick, in its one form
        AP_B = '\nfn ap() {\n    smp.ap_tick(true)\n    return 0\n}\n'
        AP_H = AP_B.replace('    return 0\n', '    let pva = testwords.pick_force()\n    if pva != 0 { tlb.page(0, pva); testwords.pick_line() }\n'
                            '    return 0\n')
        AB = {**BASE, 'kernel/interrupts/interrupts.lu': BASE['kernel/interrupts/interrupts.lu'] + AP_B}
        AH = {**HOOKED, 'kernel/interrupts/interrupts.lu': HOOKED['kernel/interrupts/interrupts.lu'] + AP_H}
        run('the timed shootdown from an application processor\'s tick: green', AB, AH, True, True)
        run('the shootdown unconditional: red', AB, {**AH, 'kernel/interrupts/interrupts.lu': AH[
            'kernel/interrupts/interrupts.lu'].replace('if pva != 0 { tlb.page(0, pva); testwords.pick_line() }', 'tlb.page(0, pva)')},
            False, True, says=r"not of the ledger's forms")
        run('the line before its shootdown: red', AB, {**AH, 'kernel/interrupts/interrupts.lu': AH[
            'kernel/interrupts/interrupts.lu'].replace('tlb.page(0, pva); testwords.pick_line()', 'testwords.pick_line(); tlb.page(0, pva)')},
            False, True, says=r"not of the ledger's forms")
        run('the shootdown takes a word: red', AB, {**AH, 'kernel/interrupts/interrupts.lu': AH[
            'kernel/interrupts/interrupts.lu'].replace('    return 0\n', '    tlb.lock(sync.shoot())\n    return 0\n')},
            False, True, says=r"not of the ledger's forms")
        # The ordinary test kernel admits the oracle block, not work-count hooks in its loops.
        VB = {**BASE, 'kernel/vm/vm.lu': 'use paging\n\nfn reserved_from(a: u64) -> u64 {\n    while i < RESV {\n        i += 1\n    }\n    0\n}\n\n'
                                          'fn place(a: u64, pml4: u64, addr: u64, n: u64, flags: u64, extra: u64) -> u64 {\n    walk()\n}\n\n'
                                          '/// `mmap(addr, len, prot, flags, fd, off)` of anonymous memory\nfn mmap() {\n}\n'}
        VH = VB['kernel/vm/vm.lu'].replace('use paging\n', 'use paging\nuse testwords\n').replace(
            'fn place(', 'fn place_walk(').replace('/// `mmap(addr', ORACLE_TEXT + '/// `mmap(addr')
        run('the oracle block in vm: green', VB, {**HOOKED, 'kernel/vm/vm.lu': VH}, True, True)
        run('a work counter in the ordinary test build: red', VB, {**HOOKED, 'kernel/vm/vm.lu': VH.replace(
            '    while i < RESV {\n', '    while i < RESV {\n        testwords.turn()\n')},
            False, True, says=r"not of the ledger's forms")
        run('the oracle walk changed by a line: red', VB, {**HOOKED, 'kernel/vm/vm.lu': VH.replace(
            '            pg -= PAGE\n', '            pg -= PAGE\n            pg -= PAGE\n', 1)}, False, True, says=r"not of the ledger's forms")
        run('the wrapper skips the walk: red', VB, {**HOOKED, 'kernel/vm/vm.lu': VH.replace(
            '    let r = place_walk(a, pml4, addr, n, flags, extra)\n', '    let r = 0\n')}, False, True, says=r"not of the ledger's forms")
        paging = 'kernel/paging/paging.lu'
        with_guard = {**HOOKED, paging: HOOKED[paging] + PAGING_ORACLE_TEXT}
        run('the user large-page guard is read-only: green', BASE, with_guard, True, True)
        run('the user large-page guard skips a slot: red', BASE, {**with_guard, paging: with_guard[paging].replace(
            'while i < KERNEL_FIRST', 'while i + 1 < KERNEL_FIRST')}, False, True, says=r"not of the ledger's forms")
        run('place renamed to something else: red', VB, {**HOOKED, 'kernel/vm/vm.lu': VH.replace('fn place_walk(', 'fn place_other(')},
            False, True, says=r'a removed line not given back')

        # LEDGER-BRACKETS (pax#955): every give closes its ledger hold first, every retake is counted from its own
        # reading, in the test build's kernel; the patch row's verdict is named beside each case
        def runb(name, base, hooked, want, kernel=None, count=None, says=None, patch=True):
            root = make(td, base, hooked, kernel)
            why, found = check_brackets(root)
            wp = check_patch(root)
            ok = (not why) == want and (not wp) == patch and (count is None or len(found) == 2 * count) and (
                says is None or any(re.search(says, w) for w in why))
            cases.append(ok)
            print(f'{"PASS" if ok else "FAIL"} LEDGER-BRACKETS-SELFTEST {name}: brackets {"green" if not why else "red"}, '
                  f'{len(found)} sites, patch {"green" if not wp else "red"}' + ('' if ok else f'; {why[:2]} {wp[:2]}'))
        P = 'kernel/process/process.lu'
        B = 'kernel/block/block.lu'
        S = 'kernel/sched/sched.lu'
        runb('every pair bracketed (gap, build_exec, mem_call): green, 3 pairs', BASE, HOOKED, True, count=3)
        runb('a give that does not close its hold first: red', BASE, {**HOOKED, P: HOOKED[P].replace(
            '    testwords.ledger_gave_call()\n', '')}, False, says=r'^process:build_exec: the give')
        runb('a retake without its reading: red', BASE, {**HOOKED, P: HOOKED[P].replace(
            '    let t0 = testwords.ledger_now()\n', '')}, False, says=r'^process:build_exec: the retake')
        runb('a retake the ledger does not count: red', BASE, {**HOOKED, B: HOOKED[B].replace(
            '    testwords.ledger_retook(t0)\n', '')}, False, says=r'^block:gap: the retake')
        # the thread exit's wait off the lock, as kernel/sched has it (pax#955)
        MMX = ('\npub fn mm_exit() -> (u64, u64, u64) {\n    let t0 = tsc()\n    while !ended_here() {\n'
               '        let (w, saved, h, g, t) = mm_try(cur())\n        if h == 0 {\n            return (MM_EXIT_TAKEN, w, saved)\n'
               '        }\n        klock.give_for_call()\n        mm_wait_free(h, g, t)\n        klock.take_after_call()\n'
               '        ambient_resume()\n        if mm_exit_late(t0) {\n            fail()\n        }\n    }\n'
               '    (MM_EXIT_ENDED, 0, 0)\n}\n')
        MMXH = MMX.replace('        klock.give_for_call()\n', '        testwords.ledger_gave_call()\n        klock.give_for_call()\n').replace(
            '        klock.take_after_call()\n', '        let tx = testwords.ledger_now()\n        klock.take_after_call()\n'
            '        testwords.ledger_retook(tx)\n')
        XB = {**BASE, S: BASE[S] + MMX}
        runb('the thread exit\'s pair left out of the patch (pax#955): red, naming sched:mm_exit, the patch row green',
             XB, {**HOOKED, S: HOOKED[S] + MMX}, False, says=r'^sched:mm_exit: the give')
        runb('the thread exit\'s pair bracketed, its reading named tx: green, 4 pairs', XB, {**HOOKED, S: HOOKED[S] + MMXH},
             True, count=4)
        runb('the exit\'s retake counted from t0, the exit\'s own start: red', XB, {**HOOKED, S: HOOKED[S] + MMXH.replace(
            'ledger_retook(tx)', 'ledger_retook(t0)')}, False, says=r'^sched:mm_exit: the retake')
        runb('a give with no retake in its function: red', BASE, HOOKED, False,
             kernel={**BASE, 'kernel/elf/elf.lu': 'pub fn load() {\n    testwords.ledger_gave_call()\n    klock.give_for_call()\n'
                     '    read()\n}\n'}, says=r'^elf:load: 1 give\(s\) and 0 retake')
        runb('a patch that does not apply: red, and says so', BASE, HOOKED, False, patch=False,
             kernel={**BASE, P: BASE[P].replace('memory()', 'other_memory()')}, says=r'does not apply')
        NOPAIR = (B, P, 'kernel/user/user.lu')
        runb('no give or retake anywhere: red', {k: v for k, v in BASE.items() if k not in NOPAIR},
             {k: v for k, v in HOOKED.items() if k not in NOPAIR}, False, patch=False, says=r'nothing to check')
    bad = cases.count(False)
    print(f'ledger-patch-selftest: {len(cases) - bad} of {len(cases)} as wanted')
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: ledger-patch.py ROOT | --selftest')
    sys.exit(rows(sys.argv[1]))
