#!/usr/bin/env python3
# tests/mpx6-smp.d/mm-census.py — MM-CENSUS (stage 3a, unit 2: the memory calls off the kernel lock). Each user
# space's page tables, and the vm words of every process area whose calls use it, are guarded by that space's mm word
# (`sched.mm_take`), and `brk`, private anonymous `mmap`, `munmap` and `mprotect` run holding it without the kernel
# lock. So every other place that touches a user space must take the word first. Two clauses:
#   (a) every call outside kernel/vm and kernel/paging to a function that reads or writes a user space's tables or an
#       area's vm words (WATCHED) sits in a function that calls `mm_take` before it, or is exempt by name (EXEMPT:
#       kernel-half unmaps, the free of a parked space, which no word guards; the test kernels, one processor);
#   (b) from `smp.stop_for_end()` to the halt (kernel/user's end, kmain_console's), no such call and no `mm_take` is
#       reached through the functions called there, followed module by module: a processor the end's STOP halted may
#       hold an mm word, so nothing after the STOP may wait for one.
#   (c) (after the first boots of the split, which panicked `overflow ./paging/paging.lu:623`) no module function
#       measures the frames it took by a difference of `frames.free_count()`: since this unit other processors
#       allocate and free frames off the kernel lock, so the count can rise inside the measure and the difference go
#       below zero (an overflow panic), or count another's frames as its own. Boot-only functions, which run before any
#       program on the boot processor alone, are exempt by name (COUNT_EXEMPT); the kernels' entry files apart.
#   (d) (pax#589's flood: the split made each pty byte take and give the word twice, 2.3x native and 5x release on
#       mpx7-mux's 50 MB flood) in kernel/console ONLY, no width-1 `uaccess.get(…, 1)` or `uaccess.put(…, …, 1)` runs
#       once a byte: none inside a `while`/`for` body or condition of a console function, nor inside a console function
#       called there (as `byte_in` was). Bytes move in runs, one take a run, as kernel/files' pipe_read moves them.
#       Its scope is kernel/console and nothing else. Run over the other modules, the same rule finds 27 sites in 16
#       functions. Direct, 23 in 13: kernel/files' getdents (a synthetic entry's name and type byte), /dev/kmsg's read
#       and its two writes, a /proc setting's write, a unix socket's path in and its address out, and SO_PEERCRED;
#       kernel/socket's address out; kernel/trace's FP registers; kernel/user's uname strings, prctl's name and
#       syslog_put. Through a helper, 4: syslog(2)'s READ and READ_ALL over syslog_put's records, sendmmsg over its
#       messages, and the system call loop's retry over dispatch (which reaches prctl). Each is bounded by its call
#       (the largest, READ_ALL, by kmsg's 128 KiB), none is a stream, and each is named in the PR with why it stays.
#       A width-1 put of a struct's byte field outside a loop is not this clause's.
# A call site added later without the word is red here before any build.
#   mm-census.py ROOT        the row for a checkout (exit 1 when red)
#   mm-census.py --selftest  each clause red and green on synthetic trees
import json, pathlib, re, runpy, sys, tempfile

WATCHED = {
    'paging': {'map_user', 'map_exact', 'unmap', 'unmap_batch', 'protect_user', 'protect_user_batch', 'drop_device', 'leaf', 'next_leaf', 'user_pages', 'table_pages', 'drop_tables', 'unlink_tables', 'free_tables', 'copy_user',
               'free_user', 'free_user_private', 'translate', 'user_ok', 'user_ok_write', 'user_leaf'},
    'vm': {'brk', 'mmap', 'mmap_file', 'map_image', 'fault_read', 'munmap', 'mprotect', 'madvise', 'mremap', 'plain_remap', 'mremap_plain', 'msync', 'fault', 'fault_trap',
           'inherit', 'map_device', 'no_device', 'drop_all', 'cut_maps', 'start', 'reserved', 'trace_address', 'remap_census'},
}
OWN = ('kernel/vm/', 'kernel/paging/')  # the word's holders by contract: their callers take it
EXEMPT = {
    ('sched', 'free_area'): 'a kernel-half unmap (the process area)',
    ('sched', 'free_stack'): 'a kernel-half unmap (a kernel stack)',
    ('sched', 'make_area'): 'a kernel-half unmap (the process area)',
    ('sched', 'make_stack'): 'a kernel-half unmap (a kernel stack)',
    ('sched', 'tables'): 'a kernel-half unmap',
    ('sched', 'reap_olds_as'): 'a parked space: no word guards it, freed under the kernel lock once no CR3 holds it',
    # spaces still being built, which no other thread can reach until the exec or the spawn hands them over
    ('user', 'must_map'): 'a built-in program\'s space, still being built',
    ('elf', 'page_at'): 'the exec\'s new space, still being built',
    ('process', 'map_stack'): 'the exec\'s new space, still being built',
    ('process', 'kva'): 'the exec\'s new space, still being built',
    ('process', 'exec_span'): 'a spawn: the new space and the new area, still being built',
    # spaces no thread can be in, nor take a word for
    ('sched', 'reap'): 'a space whose threads have all left their processors (the departure rule): no call holds its word',
    ('sched', 'park'): 'an exec\'s old space, parked: no word guards it (mm_take refuses its threads, ended in place)',
    # the kernel half, and a word its caller holds across modules
    ('sched', 'move_area'): 'a kernel-half unmap of the area\'s pages, its caller (process.run_file) holding the word',
    ('sched', 'exec_current'): 'called by process.run_file holding the area\'s word (mm_give_self after the move)',
    ('display', 'give_back'): 'called by sched.display_back alone, holding the word of the holder\'s space',
    ('files', 'display_map'): 'called by user.mmap_call_held alone, whose caller took the word',
    ('files', 'resize'): 'vm.cut_maps takes each space\'s word in turn (mm_take_end)',
    # the clock answer before the kernel lock (kernel/fastcall's header), where no mm word may be taken (every mm take is
    # under the kernel lock): one read of each level, interrupts off from the walk to the store and no shootdown
    # answered (RPERMIT-REACH), while every free of a user frame waits for this processor's answer (kernel/tlb) and
    # tables go only with their space
    ('fastcall', 'target'): 'the clock answer\'s walk: interrupts off and no shootdown answered until its store',
}
# helpers called with the word held: each holds no word itself, and every call to it in its own module sits after a
# `mm_take` in the calling function (or in another such helper); a call from outside its module is a miss
HELD = {
    ('uaccess', 'page_ok'): 'kernel/uaccess\'s public functions take the word around their checks and copies',
    ('uaccess', 'kaddr'): 'as page_ok',
    ('uaccess', 'get_any'): 'as page_ok: a number in one page or in two, by get_part',
    ('uaccess', 'get_part'): 'as page_ok: a number\'s part in one page, checked, looked up and read',
    ('uaccess', 'put_part'): 'as page_ok: a number\'s part in one page, checked, looked up and written',
}
TEST_KERNELS = re.compile(r'^kernel/kmain_(paging|sched)\.lu$')
# amendment 11: the memory call's entry (kernel/user's `mm_take_entry`) and `sched.mm_try`, which takes the word or
# says it is busy, are takes too
TAKE = re.compile(r'(?<![\w.])(?:(?:sched\.)?(?:mm_take(?:_end|_live|_entry)?|mm_try|mm_restart)|execctx\.require_space)\(')
FN = re.compile(r'^(?:pub |export )?fn (\w+)')
CALL = re.compile(r'(?<![\w.])(\w+)\.(\w+)\(')
BARE = re.compile(r'(?<![\w.])(\w+)\(')


def module_of(rel):
    parts = rel.split('/')
    return parts[1] if len(parts) == 3 else pathlib.Path(rel).stem


def code(line):
    # the line without its comment (`//` outside a string) and without its strings
    out, q, i = [], False, 0
    while i < len(line):
        ch = line[i]
        if ch == '"' and (i == 0 or line[i - 1] != '\\'):
            q = not q
        elif not q and line.startswith('//', i):
            break
        elif not q:
            out.append(ch)
        i += 1
    return ''.join(out)


COUNT_EXEMPT = {
    ('heap', 'start'): 'the heap brought up at the boot, before any other processor runs',
    ('smp', 'start_aps'): 'the application processors started at the boot, before any program',
    ('paging', 'report'): 'the boot\'s switch line, before any program',
}
COUNT_DIFF = re.compile(r'-\s*frames\.free_count\(\)|frames\.free_count\(\)\s*-')


def clause_c(fns):
    # every difference of frames.free_count() in a module function not exempt by name
    found = []
    for (mod, name), (rel, _n, body) in sorted(fns.items()):
        if not re.match(r'^kernel/[^/]+/[^/]+\.lu$', rel) or (mod, name) in COUNT_EXEMPT:
            continue
        for n, c in body:
            if COUNT_DIFF.search(c):
                found.append(f'{mod}.{name} ({rel}:{n})')
    return found


def functions(root):
    # Brace-delimited bodies, including formatter-wrapped signatures and
    # complete one-line functions. A column-zero closing parameter/return
    # list is not a new top-level declaration.
    fns = {}
    for f in sorted(pathlib.Path(root, 'kernel').rglob('*.lu')):
        rel = f.relative_to(root).as_posix()
        mod, cur, depth, entered = module_of(rel), None, 0, False
        for n, line in enumerate(f.read_text(errors='replace').splitlines(), 1):
            c = code(line)
            m = FN.match(c)
            if m:
                cur = (mod, m[1])
                fns[cur] = (rel, n, [])
                depth, entered = 0, False
            if cur is not None:
                fns[cur][2].append((n, c))
                entered = entered or '{' in c
                depth += c.count('{') - c.count('}')
                if entered and depth == 0:
                    cur = None
    return fns


def watched_calls(c):
    return [(m[1], m[2]) for m in CALL.finditer(c) if m[2] in WATCHED.get(m[1], ())]


HELD_BODIES = set()  # the `*_held` bodies that touch a user space (filled by clause_a)


def held(mod, name):
    # a named helper, or a body named `*_held` that touches a user space (its module's wrapper takes the word and
    # calls it); other functions with that suffix (ext2's, the test kernels') are not this rule's
    return (mod, name) in HELD or (mod, name) in HELD_BODIES


def clause_a(fns):
    HELD_BODIES.clear()
    # a `*_held` body that touches a user space, or calls a held helper or body of its module (to a fixed point)
    grew = True
    while grew:
        grew = False
        for k, (_r, _n, body) in fns.items():
            if k in HELD_BODIES or not k[1].endswith('_held'):
                continue
            if any(watched_calls(c) or any((k[0], m[1]) in HELD or (k[0], m[1]) in HELD_BODIES
                                          for m in BARE.finditer(c)) for _n2, c in body):
                HELD_BODIES.add(k)
                grew = True
    sites, misses = 0, []
    for (mod, name), (rel, _n, body) in sorted(fns.items()):
        if rel.startswith(OWN) or TEST_KERNELS.match(rel) or (mod, name) in EXEMPT:
            continue
        # a call to a held helper: the caller must have taken the word first (or be a held helper itself)
        taken = held(mod, name)
        for n, c in body:
            for m in BARE.finditer(c):
                if (mod, m[1]) in fns and held(mod, m[1]) and not taken and m[1] != name:
                    misses.append(f'{mod}.{name} -> {mod}.{m[1]} (held by its callers) ({rel}:{n})')
            if TAKE.search(c):
                taken = True
        for m2 in [m for _n, c in body for m in CALL.finditer(c)]:
            if (m2[1], m2[2]) in fns and held(m2[1], m2[2]) and m2[1] != mod:
                misses.append(f'{mod}.{name} -> {m2[1]}.{m2[2]} (held by its callers, from outside its module) ({rel})')
        if held(mod, name):
            sites += sum(len(watched_calls(c)) for _n, c in body)
            continue
        taken = False
        for n, c in body:
            for call in watched_calls(c):
                sites += 1
                if not taken:
                    misses.append(f'{mod}.{name} -> {call[0]}.{call[1]} ({rel}:{n})')
            if TAKE.search(c):
                taken = True
    return sites, misses


def callees(fns, mod, c):
    out = []
    for m in CALL.finditer(c):
        if (m[1], m[2]) in fns:
            out.append((m[1], m[2]))
    for m in BARE.finditer(c):
        if (mod, m[1]) in fns:
            out.append((mod, m[1]))
    return out


def clause_b(fns):
    found, ends = [], 0
    for (mod, name), (rel, _n, body) in sorted(fns.items()):
        after = None
        for i, (n, c) in enumerate(body):
            if 'smp.stop_for_end()' in c:
                after = body[i + 1:]
                ends += 1
                break
        if after is None:
            continue
        seen, todo = set(), [((mod, name), c, [f'{mod}.{name}']) for _n2, c in after]
        while todo:
            (m0, _f0), c, path = todo.pop()
            for call in watched_calls(c):
                found.append(' -> '.join(path + [f'{call[0]}.{call[1]}']))
            if TAKE.search(c):
                found.append(' -> '.join(path + ['mm_take']))
            for k in callees(fns, m0, c):
                if k in seen or fns[k][0].startswith(OWN) and k[1] not in WATCHED.get(k[0], ()):
                    continue
                seen.add(k)
                for _n3, c2 in fns[k][2]:
                    todo.append((k, c2, path + [f'{k[0]}.{k[1]}']))
    return ends, sorted(set(found))


WIDTH1 = re.compile(r'(?<![\w.])uaccess\.(get|put)\(')
LOOP = re.compile(r'^\s*(?:while|for)\b')


def width1_calls(c):
    # the uaccess.get/put calls on a code line whose last argument is the width 1
    out = []
    for m in WIDTH1.finditer(c):
        depth, i, args, start = 1, m.end(), [], m.end()
        while i < len(c) and depth:
            if c[i] in '([':
                depth += 1
            elif c[i] in ')]':
                depth -= 1
                if not depth:
                    args.append(c[start:i])
            elif c[i] == ',' and depth == 1:
                args.append(c[start:i])
                start = i + 1
            i += 1
        if args and args[-1].strip() == '1':
            out.append(m[1])
    return out


def clause_d(fns):
    # kernel/console's functions: the width-1 user copies that run once a byte (see the header), one string a site
    con = {k: v for k, v in fns.items() if v[0].startswith('kernel/console/')}
    helpers = {k for k, (_r, _n, body) in con.items() if any(width1_calls(c) for _n2, c in body)}
    grew = True
    while grew:  # a console function calling such a helper is one too
        grew = False
        for k, (_r, _n, body) in con.items():
            if k not in helpers and any((k[0], m[1]) in helpers and m[1] != k[1] for _n2, c in body for m in BARE.finditer(c)):
                helpers.add(k)
                grew = True
    sites = []
    for (mod, name), (rel, _n, body) in sorted(con.items()):
        stack = []  # one entry an open brace: whether it opened a loop's body
        for n, c in body:
            header = bool(LOOP.match(c))
            if header or any(stack):
                if width1_calls(c):
                    sites.append(f'{mod}.{name} ({rel}:{n})')
                for m in BARE.finditer(c):
                    if (mod, m[1]) in helpers and m[1] != name and m[1] not in ('while', 'for', 'if'):
                        sites.append(f'{mod}.{name} -> {mod}.{m[1]} ({rel}:{n})')
            first = header
            for ch in c:
                if ch == '{':
                    stack.append(first)
                    first = False
                elif ch == '}' and stack:
                    stack.pop()
    return sites


def rows(root):
    fns = functions(root)
    sites, misses = clause_a(fns)
    ends, found = clause_b(fns)
    counts = clause_c(fns)
    per_byte = clause_d(fns)
    policy = runpy.run_path(str(pathlib.Path(__file__).with_name('mm-contexts.py')))
    path = pathlib.Path(root, 'notes/mm-contexts.json')
    try:
        declarations = json.loads(path.read_text())
        contexts, context_errors = policy['judge'](fns, declarations)
    except (OSError, ValueError, TypeError):
        contexts, context_errors = {}, ['missing or malformed context declarations']
    why = []
    if context_errors:
        why.append('(f) ' + '; '.join(context_errors[:12]))
    if per_byte:
        why.append(f'(d) {len(per_byte)} width-1 user copies run once a byte in kernel/console\'s loops (a take and a give '
                   f'of the space\'s mm word a byte): ' + '; '.join(per_byte[:8]))
    if counts:
        why.append(f'(c) {len(counts)} functions measure their frames by a difference of frames.free_count(), which other '
                   f'processors move off the kernel lock: ' + '; '.join(counts[:8]))
    if misses:
        why.append(f'(a) {len(misses)} calls ({sites} sites in all) touch a user space without the space\'s mm word first: '
                   + '; '.join(misses[:12]) + (f'; and {len(misses) - 12} more' if len(misses) > 12 else ''))
    if not ends:
        why.append('(b) no `smp.stop_for_end()` found')
    if found:
        why.append(f'(b) after the end\'s STOP: ' + '; '.join(found[:6]))
    if why:
        print('FAIL MM-CENSUS: ' + ' | '.join(why))
        return 1
    print(f'PASS MM-CENSUS: (a) all {sites} calls that touch a user space outside kernel/vm and kernel/paging take the '
          f'space\'s mm word first ({len(EXEMPT)} functions exempt by name, the test kernels apart); (b) after the end\'s '
          f'STOP ({ends} places) no such call and no mm_take is reached; (c) no module function measures its frames by '
          f'the free count\'s difference ({len(COUNT_EXEMPT)} boot-only functions exempt by name); (d) no width-1 user copy '
          f'runs once a byte in kernel/console (that module alone); (f) {len(contexts)} acquisition/access contexts '
          f'classified with their effect closures')
    return 0


def selftest():
    ok = []
    with tempfile.TemporaryDirectory() as td:
        def run(name, files, want_a, want_b, says=None, want_d=None):
            root = pathlib.Path(td) / str(len(ok))
            for rel, body in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(body)
            fns = functions(root)
            _s, misses = clause_a(fns)
            ends, found = clause_b(fns)
            counts = clause_c(fns)  # stage 3a, unit 2: (c) is red with (a) in these cases
            # (d), kernel/console's per-byte user copies: judged only where a case says what it wants
            per_byte = globals()['clause_d'](fns) if 'clause_d' in globals() else None
            ga, gb = not misses and not counts, bool(ends) and not found
            gd = None if per_byte is None else not per_byte
            good = ga == want_a and gb == want_b and (want_d is None or gd == want_d) and \
                (says is None or any(re.search(says, x) for x in misses + found + counts + (per_byte or [])))
            ok.append(good)
            print(f'{"PASS" if good else "FAIL"} MM-CENSUS-SELFTEST {name}: (a) {"green" if ga else "red"}, (b) '
                  f'{"green" if gb else "red"}' + ('' if want_d is None else
                                                  f', (d) {"no clause" if gd is None else "green" if gd else "red"}')
                  + ('' if good else f'; {misses[:2]} {found[:2]} {(per_byte or [])[:2]}'))
        END = {'kernel/user/user.lu': 'fn the_end() {\n    smp.stop_for_end()\n    halt_volumes_here()\n}\n\n'
                                      'fn halt_volumes_here() {\n    tree.halt_volumes()\n}\n',
               'kernel/tree/tree.lu': 'pub fn halt_volumes() -> u64 {\n    write_all()\n    0\n}\n\nfn write_all() {\n}\n'}
        run('a site after mm_take: green', {**END, 'kernel/futex/futex.lu':
            'fn key(a: u64) -> u64 {\n    let t = sched.mm_take(cur())\n    let p = paging.translate(a)\n    p\n}\n'}, True, True)
        # amendment 11: the memory call's entry takes its word by `mm_take_entry` (kernel/user: `sched.mm_try`, and
        # when the word is busy the kernel lock given back for the wait), and `sched.mm_try` takes it or says busy
        run('a site after the memory call\'s entry, mm_take_entry: green', {**END, 'kernel/user/user.lu':
            END['kernel/user/user.lu'] + '\nfn mem_call(nr: u64) -> u64 {\n    let (w, saved) = mm_take_entry(nr)\n'
            '    vm.munmap(a, p, x, y)\n}\n'}, True, True)
        run('a site after sched.mm_try: green', {**END, 'kernel/futex/futex.lu':
            'fn key(a: u64) -> u64 {\n    let (w, s, busy) = sched.mm_try(cur())\n    let p = paging.translate(a)\n    p\n}\n'},
            True, True)
        run('a site after a bare busy check: red', {**END, 'kernel/futex/futex.lu':
            'fn key(a: u64) -> u64 {\n    let b = tlb.holds(w)\n    let p = paging.translate(a)\n    p\n}\n'}, False, True,
            says=r'^futex\.key -> paging\.translate')
        run('a site without the word: red, by module and function', {**END, 'kernel/futex/futex.lu':
            'fn key(a: u64) -> u64 {\n    let p = paging.translate(a)\n    p\n}\n'}, False, True,
            says=r'^futex\.key -> paging\.translate \(kernel/futex/futex\.lu:2\)$')
        run('the word taken after the call: red', {**END, 'kernel/procfs/procfs.lu':
            'fn stat(c: u64) {\n    let n = paging.user_pages(c)\n    let t = sched.mm_take(s)\n}\n'}, False, True,
            says=r'^procfs\.stat -> paging\.user_pages')
        run('a kernel-half unmap exempt by name: green', {**END, 'kernel/sched/sched.lu':
            'fn free_stack(s: u64) {\n    paging.unmap(kpml4, va)\n}\n'}, True, True)
        run('the clock answer\'s walk exempt by name: green', {**END, 'kernel/fastcall/fastcall.lu':
            'fn target(p: u64, va: u64) -> u64 {\n    paging.user_leaf(p, va)\n}\n'}, True, True)
        run('the same walk elsewhere without the word: red', {**END, 'kernel/user/user.lu':
            END['kernel/user/user.lu'] + '\nfn clock_target(p: u64, va: u64) -> u64 {\n    paging.user_leaf(p, va)\n}\n'},
            False, True, says=r'^user\.clock_target -> paging\.user_leaf')
        run('the same call in a function not exempt: red', {**END, 'kernel/sched/sched.lu':
            'fn usage() {\n    paging.user_pages(c)\n}\n'}, False, True, says=r'^sched\.usage -> paging\.user_pages')
        run('kernel/vm itself is the holder\'s: not counted', {**END, 'kernel/vm/vm.lu':
            'pub fn brk(a: u64) {\n    paging.map_user(p, va, f)\n}\n'}, True, True)
        run('a call in a comment is not a call: green', {**END, 'kernel/files/files.lu':
            'fn close_all() {\n    // vm.drop_all(a, p) once the word is taken\n    let s = "vm.drop_all("\n}\n'}, True, True)
        # (c): the frames a function took, by the free count's difference
        run('(c) a map measuring its tables by the free count\'s difference: red', {**END, 'kernel/paging/paging.lu':
            'pub fn map_user(pml4: u64, va: u64) -> u64 {\n    let before = frames.free_count()\n    descend(pml4, va)\n'
            '    before - frames.free_count()\n}\n'}, False, True, says=r'^paging\.map_user \(kernel/paging/paging\.lu:4\)$')
        run('(c) the same count kept by the map itself: green', {**END, 'kernel/paging/paging.lu':
            'pub fn map_user(pml4: u64, va: u64) -> u64 {\n    let n = fresh(pml4, va)\n    descend(pml4, va)\n    n\n}\n'},
            True, True)
        run('(c) a boot-only measure exempt by name: green', {**END, 'kernel/heap/heap.lu':
            'pub fn start() {\n    let before = frames.free_count()\n    let taken = before - frames.free_count()\n}\n'},
            True, True)
        run('(c) the free count read, not differenced: green', {**END, 'kernel/procfs/procfs.lu':
            'fn meminfo(base: u64) {\n    put_kb(base, frames.free_count() * 4)\n}\n'}, True, True)
        run('a test kernel exempt: green', {**END, 'kernel/kmain_paging.lu': 'fn kmain() {\n    paging.unmap(p, va)\n}\n'},
            True, True)
        run('the end reaches vm.drop_all through two calls: (b) red', {
            'kernel/user/user.lu': 'fn the_end() {\n    smp.stop_for_end()\n    files.flush_all()\n}\n',
            'kernel/files/files.lu': 'pub fn flush_all() {\n    close_all()\n}\n\n'
                                     'fn close_all() {\n    let t = sched.mm_take(cur())\n    vm.drop_all(a, p)\n}\n'}, True, False,
            says=r'user\.the_end -> files\.flush_all -> (files\.close_all -> vm\.drop_all|mm_take)')
        # a helper named as called with the word held: green when every caller in its module takes the word first
        HELPER = {**END, 'kernel/uaccess/uaccess.lu': 'fn page_ok(p: u64, pg: u64) -> bool {\n    paging.user_ok(p, pg)\n}\n\n'
                  'pub fn readable(p: u64, va: u64) -> bool {\n    let t = sched.mm_take(sched.self_slot())\n    page_ok(p, va)\n}\n'}
        run('a helper held by its callers, every caller taking the word: green', HELPER, True, True)
        run('a helper held by its callers, one caller not taking it: red, by the caller', {**HELPER,
            'kernel/uaccess/uaccess.lu': HELPER['kernel/uaccess/uaccess.lu'] + '\npub fn writable(p: u64, va: u64) -> bool {\n'
            '    page_ok(p, va)\n}\n'}, False, True, says=r'^uaccess\.writable -> uaccess\.page_ok \(held by its callers\)')
        run('a body named *_held, its caller taking the word: green', {**END, 'kernel/procfs/procfs.lu':
            'fn stat_held(c: u64) -> u64 {\n    paging.user_pages(c)\n}\n\nfn stat(c: u64) -> u64 {\n'
            '    let t = sched.mm_take(s)\n    stat_held(c)\n}\n'}, True, True)
        run('no end found: (b) red', {'kernel/futex/futex.lu': 'fn key() {\n}\n'}, True, False)
        # (d) (#589's pty runs): in kernel/console, no width-1 uaccess.get or uaccess.put runs once a byte: none inside a
        # loop's body (its condition included), nor inside a console function called there. Outside kernel/console the
        # clause does not look (the smaller per-byte sites elsewhere are named in the PR, each left for its reason).
        OQ = ('pub fn oq_take(t: u64, pml4: u64, buf: u64, k: u64) -> u64 {\n    var j: u64 = 0\n    while j < k {\n'
              '        uaccess.put(pml4, buf + j, q_get(t, j), 1)\n        j += 1\n    }\n    k\n}\n')
        run('(d) a width-1 put inside a loop in kernel/console: red, by function and line',
            {**END, 'kernel/console/console.lu': OQ}, True, True, want_d=False,
            says=r'^console\.oq_take \(kernel/console/console\.lu:4\)$')
        run('(d) a console helper\'s width-1 get, called inside a loop: red, by the loop\'s line',
            {**END, 'kernel/console/console.lu': 'fn byte_in(pml4: u64, va: u64) -> u64 {\n    uaccess.get(pml4, va, 1)\n}\n\n'
             'fn master_in(t: u64, pml4: u64, buf: u64, k: u64) -> u64 {\n    var j: u64 = 0\n    while j < k {\n'
             '        q_put(t, j, byte_in(pml4, buf + j))\n        j += 1\n    }\n    k\n}\n'}, True, True, want_d=False,
            says=r'^console\.master_in -> console\.byte_in \(kernel/console/console\.lu:8\)$')
        run('(d) a width-1 get in a loop\'s condition: red',
            {**END, 'kernel/console/console.lu': 'fn skip(pml4: u64, buf: u64, k: u64) -> u64 {\n    var i: u64 = 0\n'
             '    while i < k && uaccess.get(pml4, buf + i, 1) == 32 {\n        i += 1\n    }\n    i\n}\n'}, True, True,
            want_d=False, says=r'^console\.skip \(kernel/console/console\.lu:3\)$')
        run('(d) a width-1 put outside any loop (a struct\'s byte field): green',
            {**END, 'kernel/console/console.lu': 'fn tcgets(t: u64, pml4: u64, arg: u64) {\n'
             '    uaccess.put(pml4, arg + 16, sv(t, 3), 1)\n    uaccess.put(pml4, arg + 17, sv(t, 4), 8)\n}\n'}, True, True,
            want_d=True)
        run('(d) a width-4 put inside a loop: green (not this clause\'s)',
            {**END, 'kernel/console/console.lu': 'fn words(pml4: u64, buf: u64, k: u64) {\n    var j: u64 = 0\n'
             '    while j < k {\n        uaccess.put(pml4, buf + j * 4, j, 4)\n        j += 1\n    }\n}\n'}, True, True,
            want_d=True)
        run('(d) a run copied by copy_out inside a loop: green',
            {**END, 'kernel/console/console.lu': 'pub fn oq_take(t: u64, pml4: u64, buf: u64, k: u64) -> u64 {\n'
             '    var j: u64 = 0\n    while j < k {\n        let c = run_len(t, j, k)\n'
             '        let _ok = uaccess.copy_out(pml4, buf + j, q_at(t, j), c)\n        j += c\n    }\n    k\n}\n'},
            True, True, want_d=True)
        run('(d) the same per-byte loop outside kernel/console: green (outside the clause\'s scope)',
            {**END, 'kernel/files/files.lu': OQ.replace('oq_take', 'kmsg_read')}, True, True, want_d=True)
        run('a wrapped function signature cannot hide an unguarded table walk', {**END,
            'kernel/procfs/procfs.lu': 'fn stat(\n    pml4: u64,\n) -> (\n    u64,\n    u64,\n) {\n'
                                     '    paging.user_pages(pml4)\n    (0, 0)\n}\n'}, False, True,
            says=r'^procfs\.stat -> paging\.user_pages')
        run('shared pre-effect entry guards a fault classification', {**END,
            'kernel/signal/signal.lu': 'pub fn fault() {\n    let t = sched.mm_restart()\n    vm.reserved(a, addr)\n}\n'},
            True, True)
        run('a checked private-build word guards its actual new space', {**END,
            'kernel/elf/elf.lu': 'pub fn page_exec() {\n    execctx.require_space(ctx, pml4)\n    paging.map_user(pml4, va, pa, flags)\n}\n'},
            True, True)
        run('private root teardown without its build word: red', {**END,
            'kernel/process/process.lu': 'fn drop_exec_root() {\n    paging.free_user_private(root, ctx)\n}\n'}, False, True)
        run('private root teardown with its actual checked build word: green', {**END,
            'kernel/process/process.lu': 'fn drop_exec_root() {\n    execctx.require_space(ctx, root)\n    paging.free_user_private(root, ctx)\n}\n'}, True, True)
    bad = ok.count(False)
    print(f'mm-census-selftest: {len(ok) - bad} of {len(ok)} as wanted')
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: mm-census.py ROOT | --selftest')
    sys.exit(rows(sys.argv[1]))
