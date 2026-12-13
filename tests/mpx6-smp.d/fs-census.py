#!/usr/bin/env python3
# tests/mpx6-smp.d/fs-census.py — FS-CENSUS: the file system's shared state, each item with its guard (SMP stage 3,
# the census that comes before the file system leaves the kernel lock). The file system (kernel/tree, files, volume,
# ext2, journal, block, pty, console and the disk drivers) runs under the one kernel lock and locks nothing itself, so
# every word it keeps is guarded by that lock today. notes/fs-census.tsv names each item, the census's row it belongs
# to, and its guard: `klock` (the kernel lock), `call` (one call's own scratch, which has to stop being global before
# any of it runs off the lock), `cpu` (one processor's own words, kernel/scratch) or `fs` (the file-system word, taken
# inside the kernel lock and by the paths that run without it). Five clauses:
#   (a) every item found here has exactly one line in the table, and every line is found: a new module var, extern
#       "c" let table or state word without a line is red, and so is a line for something gone (regenerate with
#       `fs-census.py --table . > notes/fs-census.tsv` and review the diff, as CPU-INVENTORY asks);
#   (b) a `cpu` item is reached only through a function that indexes it by `percpu.index()`, and each per-processor
#       table's reservation in boot/*.S is for kernel/smp's MAX processors, as kernel/scratch's CPUS says;
#   (c) no item the table marks `call` is still a module var, an extern "c" let table or a fixed word of a module's
#       state: a call's scratch is the call's own or its processor's;
#   (d) no item the table guards with `klock` is reached off the kernel lock: from the calls each give/take island
#       makes, the lines after a `klock.give_for_call()` up to the next `klock.take_after_call()` in its function, but
#       through the record paths EXEMPT names, which kernel/user's `mem_call` keeps under the lock in its fallback
#       (notes/smp-mm-lock.md). Every function with such a give is an island, and a give with no take after it in its
#       function is red; ISLANDS must each have one (`mem_call`'s memory calls; kernel/process's `build_exec` and
#       `free_exec`, an exec's memory-only build and the teardown of one never published). Each miss names its island;
#   (e) an item the table guards with `fs` (kernel/sync's file-system word, notes/smp-fs-lock.md) is touched only
#       inside an fs hold: on a line of its function between a `fsword.lock()` and the next `fsword.unlock(`, or in a
#       function that runs only inside one (every call to it is inside its caller's hold, or made by a function that
#       runs only inside one; a function nothing calls does not). Each miss names one path up the callers that call
#       outside a hold. The order (no mm word taken while fs is held) is the rank checker's, at run time.
# An item is a module var, an extern "c" let, a word constant in the word position of a module's accessor family
# (FAMILIES: `st(S_X)`, `ig(i, I_X)`, …), a constant added to a module's frame address (`base() + S_REQ * 8`), a whole
# buffer reached through its own accessors (WHOLE), or a word of kernel/scratch (`scratch.word(scratch.X)`). What it
# cannot see: an address computed outside these shapes, a word index passed as a parameter, a call by address.
#   fs-census.py ROOT          the row for a checkout (exit 1 when red)
#   fs-census.py --table ROOT  the table for a checkout, carrying each found item's row, guard and note from the
#                              committed one (`?` and klock for a new item)
#   fs-census.py --selftest    each clause red and green on synthetic trees
import pathlib, re, sys, tempfile

TABLE = 'notes/fs-census.tsv'
SCOPE = ('tree', 'files', 'volume', 'ext2', 'journal', 'block', 'pty', 'console', 'vblk', 'nvme', 'ahci',
         'usb_storage', 'virtio', 'scratch')
GUARDS = ('klock', 'call', 'cpu', 'fs', 'fsw')
# a writer accessor (the rest read): put and put_… in every family, tree's `ip`, and the bumps
WRITE_ACCS = ('put', 'ip', 'bump', 'bump_dw', 'kbump', 'ring_set')
# (e): the kinds no door serves, each with the functions whose touches are only that kind's records (kept under the
# kernel lock alone, no fs hold), each function with its own one-line reason, and the kind's reason. A kind the door
# serves is never on the list.
DOOR_KINDS = ('K_FILE', 'K_DIR', 'memory')
KIND_EXEMPT = {
    'volume': ({('tree', n): why for n, why in (
        # memory-only holds (fsword.lock_if): the word taken unless the call's inode is a volume's; unheld, the
        # change is a volume inode's, made through its volume
        ('write', 'a file\'s bytes and size: unheld only on a volume\'s file, written through the volume'),
        ('truncate', 'a file\'s size and frames: unheld only on a volume\'s file, cut through the volume'),
        ('punch', 'a hole in a file: unheld only on a volume\'s file, punched through the volume'),
        ('mkdir', 'a directory made in d: unheld only in a volume\'s directory, made by the volume'),
        ('rmdir', 'a directory removed from d: unheld only in a volume\'s directory, removed by the volume'),
        ('unlink', 'a name removed from d: unheld only in a volume\'s directory, removed by the volume'),
        ('symlink', 'a link made in d: unheld only in a volume\'s directory, made by the volume'),
        ('set_mode', 'an inode\'s mode: unheld only on a volume\'s inode, written to the volume'),
        ('set_times', 'an inode\'s times: unheld only on a volume\'s inode, written to the volume'),
        ('touch_read', 'an inode\'s access time at a read: unheld only on a volume\'s inode, written to the volume'),
        ('time', 'an inode\'s time stamped: unheld only on a volume\'s inode, read from the volume'),
        ('chown', 'an inode\'s owner: unheld only on a volume\'s inode, written to the volume'),
        ('create', 'a file made in d: unheld only in a volume\'s directory, made by the volume'),
        ('mkfifo', 'a fifo made in d: unheld only in a volume\'s directory, made by the volume'),
        ('mksock', 'a socket\'s name made in d: unheld only in a volume\'s directory, made by the volume'),
        ('link', 'a second name made in d: unheld only in a volume\'s directory, written by the volume'),
        ('rename', 'a name moved: unheld only when both directories are a volume\'s, moved by the volume'),
        ('release', 'an inode\'s count dropped: unheld only on a volume\'s inode, its record dropped by vdrop'),
        ('page', 'a file\'s page found or read: unheld only on a volume\'s file, read from its disk'),
        ('unmount', 'a mount taken down: unheld only for a volume\'s mount, its disk flushed'),
        # a volume's own paths: its inode records made, mounted, dropped
        ('vrec', 'finds or makes a volume inode\'s record, stamped with the call'),
        ('vroot_new', 'makes the record of a volume\'s root for its mount'),
        ('vdrop', 'drops a volume inode\'s record, written back to its volume first'),
        ('mount_as', 'mounts a volume over a directory: its root record made and attached'),
        ('mount_root_as', 'mounts a volume as /: its root record made and attached'))},
        'a volume inode\'s record: the door requires O_MEMORY before reading one, and a volume path waits '
        'on disk I/O, which no holder of fs may do'),
    'K_SYN': ({('files', 'syn_read'): 'a /proc or /sys file read: its position moved'},
              'a /proc or /sys file\'s position: the door falls back on any kind but a memory-tree file or directory'),
}
# module -> [(family, {accessor: word argument position, '+' prefixed for a writer}, constant prefix)]
FAMILIES = {
    'tree': [('state', {'st': 0, 'put_st': 0}, r'S_'), ('inode', {'ig': -1, 'ip': -2}, r'I_'),
             ('volf', {'vf': 0, 'put_vf': 0, 'mw': -1, 'put_mw': -2}, r'(VF_|M_)')],
    'block': [('state', {'st': 0, 'put_st': 0, 'counter': 0, 'kbump': 0}, r'(S_(?!PT_)|K_)'),
              ('ptable', {'pt': 0, 'put_pt': 0}, r'(S_PT_|H_P$|H_B$|HX_)'),
              ('device', {'dw': -1, 'put_dw': -2, 'bump_dw': -2}, r'D_'),
              ('buffer', {'hw': -1, 'put_hw': -2}, r'H_(KEY|PA|FLAGS|NEXT)$')],
    'ext2': [('volume', {'vw': -1, 'put_vw': -2, 'bump': -1}, r'V_')],
    'journal': [('record', {'jw': -1, 'put_jw': -2, 'bump': -2}, r'J_')],
    'files': [('area', {'get': -1, 'put': -2}, r'(A_|D_)'), ('ofile', {'ofw': -1, 'put_ofw': -2}, r'O_'),
              ('pipe', {'ppw': -1, 'put_ppw': -2}, r'P_')],
    'console': [('tty', {'sv': -1, 'put_sv': -2, 'bump': -1}, r'C_'),
                ('ptytab', {'pty_word': -1, 'put_pty_word': -2}, r'PT_')],
    'pty': [('ptytab', {'w': -1, 'put_w': -2}, r'PT_')],
}
# whole buffers reached through their own accessors: module -> {family: accessors}
WHOLE = {'tree': {'side': ('side', 'put_side')}, 'block': {'hash': ('bucket',)},
         'files': {'pipering': ('ring_byte', 'ring_set', 'ring_at'), 'kbuf': ('kb', 'put_kb', 'raw')},
         'console': {'ring': ('ring', 'put_ring'), 'queues': ('q_get', 'q_put')}}
SCRATCH = ('scratch.word', 'scratch.put_word', 'scratch.addr')
RAW = re.compile(r'\bbase\([^()]*\)\s*\+\s*([A-Z][A-Z0-9_]*)\b')
# (d): the record paths `mem_call`'s fallback keeps under the kernel lock (an off-lock range overlaps no record and
# is private: kernel/user's `mem_call`, `vm.plain_range`), each a caller and the file-system callees it may reach
EXEMPT = {
    ('vm', 'map_free'): ({('tree', 'release')}, 'a record\'s free: off the lock only a range that overlaps no record'),
    ('vm', 'map_new'): ({('tree', 'hold')}, 'a file or shared record made: such an mmap stays under the lock'),
    ('vm', 'shared_anon'): ({('tree', 'anon'), ('tree', 'hold'), ('tree', 'release')},
                            'shared anonymous memory: MAP_SHARED stays under the lock'),
}
HEADER = [
    '# notes/fs-census.tsv: FS-CENSUS\'s table (tests/mpx6-smp.d/fs-census.py). One line an item of the file system\'s',
    '# shared state: the census row it belongs to, its module, its kind (var, extern, raw, or the accessor family of',
    '# its module, `*` a whole buffer), its name, and its guard: klock (the one kernel lock), call (one call\'s scratch,',
    '# still global) or cpu (one processor\'s own, kernel/scratch). Regenerate with `python3 -I tests/mpx6-smp.d/',
    '# fs-census.py --table . > notes/fs-census.tsv` and review the diff. State the method cannot see (a directory\'s',
    '# records, ext2\'s on-disk bytes in cached buffers, the words of other modules the file calls write) has no line.',
]
FN = re.compile(r'^(?:pub |export )*fn (\w+)')
CALL = re.compile(r'(?<![\w.])(\w+)\.(\w+)\(')
BARE = re.compile(r'(?<![\w.])(\w+)\(')
VAR = re.compile(r'^(?:pub\s+)?var\s+(\w+)\s*:')
EXTLET = re.compile(r'^extern\s+"c"\s+let\s+(\w+)\s*:')
CONST = re.compile(r'^(?:pub\s+)?const\s+([A-Z][A-Z0-9_]*)\s*:\s*\w+\s*=\s*([^/\n]*)')
KW = {'if', 'while', 'for', 'return', 'fn', 'let', 'var', 'match', 'else', 'unsafe', 'as', 'in', 'loop'}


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


def module_of(rel):
    parts = rel.split('/')
    return parts[1] if len(parts) == 3 else pathlib.Path(rel).stem


def parse(root):
    # (module, name) -> (file, line, [(line, code)]); module -> {'vars', 'externs', 'consts'}
    fns, decl = {}, {}
    for f in sorted(pathlib.Path(root, 'kernel').rglob('*.lu')):
        rel = f.relative_to(root).as_posix()
        mod, cur = module_of(rel), None
        d = decl.setdefault(mod, {'vars': {}, 'externs': {}, 'consts': {}, 'rel': rel})
        for n, line in enumerate(f.read_text(errors='replace').splitlines(), 1):
            for pat, key in ((VAR, 'vars'), (EXTLET, 'externs')):
                m = pat.match(line)
                if m:
                    d[key][m[1]] = n
            m = CONST.match(line)
            if m:
                d['consts'][m[1]] = (n, m[2].strip())
            m = FN.match(line)
            if m:
                cur = (mod, m[1])
                fns[cur] = (rel, n, [])
            elif line and not line[0].isspace() and not line.startswith(('//', '}', ')')):  # `) {` ends a long signature
                cur = None if not line.startswith(('#', '@')) else cur
            if cur is not None:
                fns[cur][2].append((n, code(line)))
    return fns, decl


def call_args(c, name):
    # the top-level argument lists of every call of `name(` on a code line
    out = []
    for m in re.finditer(r'(?<![\w.])' + re.escape(name) + r'\s*\(', c):
        depth, j, args, start = 1, m.end(), [], m.end()
        while j < len(c) and depth:
            if c[j] in '([':
                depth += 1
            elif c[j] in ')]':
                depth -= 1
            elif c[j] == ',' and depth == 1:
                args.append(c[start:j])
                start = j + 1
            j += 1
        args.append(c[start:j - 1])
        out.append(args)
    return out


def writer(acc):
    return acc.startswith('put_') or acc in WRITE_ACCS


def items(fns, decl, lines=None, writes=None):
    # (module, kind, name) -> {(module, function), …} that touch it, for the modules in SCOPE; `lines`, when given,
    # gets ((item, function) -> {the lines of the touches}) for clause (e); `writes` the same for the lines that
    # write the item (a writer accessor, or an assignment to a var)
    found = {}
    lines = {} if lines is None else lines
    writes = {} if writes is None else writes

    def touch(key, f, n=None, w=False):
        found.setdefault(key, set()).add(f)
        if n is not None:
            lines.setdefault((key, f), set()).add(n)
            if w:
                writes.setdefault((key, f), set()).add(n)

    for mod in SCOPE:
        d = decl.get(mod)
        if d is None:
            continue
        own = [(k, v) for k, v in fns.items() if k[0] == mod and v[0] == d['rel']]
        accessors = {a for fam in FAMILIES.get(mod, []) for a in fam[1]} | \
            {a for accs in WHOLE.get(mod, {}).values() for a in accs}
        for v in d['vars']:
            found.setdefault((mod, 'var', v), set())
        for e in d['externs']:
            found.setdefault((mod, 'extern', e), set())  # every extern "c" let is an item, data or entry alike
        for k, (_rel, _n, body) in own:
            for _n2, c in body[1:]:
                for v in d['vars']:
                    if re.search(r'\b' + v + r'\b', c):
                        touch((mod, 'var', v), k, _n2,
                              bool(re.search(r'\b' + v + r'\s*(\+|-|\||&|\^)?=(?!=)', c)))
                for e in d['externs']:
                    if re.search(r'\b' + e + r'\b', c):
                        touch((mod, 'extern', e), k, _n2)
            for _n2, c in body[1:]:
                for m in RAW.finditer(c):
                    if m[1] in d['consts']:
                        touch((mod, 'raw', m[1]), k, _n2)
                for acc in SCRATCH:
                    for args in call_args(c, acc):
                        for x in re.findall(r'\bscratch\.([A-Z][A-Z0-9_]*)\b', args[0]):
                            touch(('scratch', 'cpu', x), k, _n2)
                if mod == 'scratch':
                    for acc in ('word', 'put_word', 'addr'):
                        for args in call_args(c, acc):
                            for x in re.findall(r'\b([A-Z][A-Z0-9_]*)\b', args[0]):
                                if x in d['consts']:
                                    touch(('scratch', 'cpu', x), k, _n2)
                if k[1] in accessors:
                    continue
                for fam, accs, pre in FAMILIES.get(mod, []):
                    for acc, pos in accs.items():
                        for args in call_args(c, acc):
                            if len(args) < (pos + 1 if pos >= 0 else -pos):
                                continue
                            w = args[pos]
                            cs = [x for x in re.findall(r'\b([A-Z][A-Z0-9_]*)\b', w)
                                  if x in d['consts'] and re.match(pre, x)]
                            if not cs and re.fullmatch(r'\s*\d+\s*', w):
                                cs = ['#' + w.strip()]
                            for x in cs:
                                touch((mod, fam, x), k, _n2, writer(acc))
                for fam, accs in WHOLE.get(mod, {}).items():
                    if any(call_args(c, a) for a in accs):
                        touch((mod, fam, '*'), k, _n2, any(call_args(c, a) for a in accs if writer(a)))
    return found


def graph_of(fns):
    g = {}
    for (mod, name), (_r, _n, body) in fns.items():
        out = set()
        for _n2, c in body[1:]:
            for m in CALL.finditer(c):
                if (m[1], m[2]) in fns:
                    out.add((m[1], m[2]))
            for m in BARE.finditer(c):
                if (mod, m[1]) in fns and m[1] not in KW and m[1] != name:
                    out.add((mod, m[1]))
        g[(mod, name)] = out
    return g


def read_table(root):
    rows, bad = {}, []
    p = pathlib.Path(root, TABLE)
    if not p.exists():
        return rows, [f'no {TABLE}']
    for n, line in enumerate(p.read_text().splitlines(), 1):
        if not line.strip() or line.startswith('#') or line.startswith('row\t'):
            continue
        f = line.split('\t')
        if len(f) < 5 or f[4] not in GUARDS:
            bad.append(f'{TABLE}:{n}: not `row module kind name guard [note]`: {line!r}')
            continue
        key = (f[1], f[2], f[3])
        if key in rows:
            bad.append(f'{TABLE}:{n}: {".".join(key)} twice')
        rows[key] = (f[0], f[4], f[5] if len(f) > 5 else '')
    return rows, bad


def clause_a(found, table):
    misses = []
    for key in sorted(found):
        if key not in table:
            misses.append(f'{" ".join(key)}: no line in {TABLE}')
    for key in sorted(table):
        if key not in found:
            misses.append(f'{" ".join(key)}: a line in {TABLE} for an item not found')
    return misses


def reservation(root, label):
    # boot/*.S's `.zero SIZE * COUNT` after `label:` -> (SIZE, COUNT), or None
    for s in sorted(pathlib.Path(root, 'boot').glob('*.S')):
        lines = s.read_text(errors='replace').splitlines()
        for i, line in enumerate(lines):
            if line.strip().startswith(label + ':'):
                for nxt in lines[i:i + 3]:
                    m = re.search(r'\.zero\s+(\d+)\s*\*\s*(\d+)', nxt)
                    if m:
                        return int(m[1]), int(m[2])
                return None
    return None


def const_int(decl, mod, name):
    try:
        return int(decl[mod]['consts'][name][1].split()[0], 0)
    except (KeyError, ValueError, IndexError):
        return None


def clause_b(root, fns, decl, found, table):
    misses = []
    for key in sorted(found):
        if table.get(key, ('', 'klock'))[1] != 'cpu' or key[1] not in ('extern', 'var', 'raw'):
            continue
        for f in sorted(found[key]):
            body = '\n'.join(c for _n, c in fns[f][2])
            if 'percpu.index()' not in body:
                misses.append(f'{" ".join(key)}: {f[0]}.{f[1]} ({fns[f][0]}:{fns[f][1]}) reaches it without '
                              f'percpu.index()')
    roots = sorted(k[2] for k in found if k[1] == 'extern' and table.get(k, ('', 'klock'))[1] == 'cpu')
    most = const_int(decl, 'smp', 'MAX')
    if 'scratch' in decl:
        cpus = const_int(decl, 'scratch', 'CPUS')
        if cpus is None or cpus != most:
            misses.append(f'kernel/scratch CPUS {cpus} is not kernel/smp MAX {most}')
    for r in roots:
        res = reservation(root, r)
        if res is None or res[1] != most:
            misses.append(f'{r}: boot/*.S reserves {res and "%d * %d" % res} bytes, not SIZE * {most} (kernel/smp MAX)')
    return misses


def clause_c(found, table):
    what = {'var': 'a module var', 'extern': 'an extern "c" let table', 'raw': 'a fixed word of the module\'s frame'}
    misses = []
    for key in sorted(found, key=lambda k: (row_key(table.get(k, ('?',))[0]), k)):
        row, guard, _note = table.get(key, ('?', 'klock', ''))
        if guard == 'call' and key[0] != 'scratch':
            kind = what.get(key[1]) or ('one buffer every call shares' if key[2] == '*' else 'a fixed word of the module\'s state')
            misses.append((row, f'{row} {" ".join(key)}: call-scoped, still {kind}'))
    return misses


def row_key(r):
    # T1 < T2 < T10, B10a < B10b < B11
    m = re.fullmatch(r'([A-Z]+)(\d*)(\w*)', r)
    return (m[1], int(m[2] or 0), m[3]) if m else (r, 0, '')


# the islands that must exist: the memory calls off the kernel lock, an exec's memory-only build and the teardown of an
# unpublished one
ISLANDS = (('user', 'mem_call'), ('process', 'build_exec'), ('process', 'free_exec'))


def off_lock_islands(fns):
    # {island: the functions it calls off the kernel lock}, and what is wrong with the islands' shape: every function
    # with a `klock.give_for_call()` line is an island, from the lines after each give up to the next
    # `klock.take_after_call()` in that function
    islands, misses = {}, []
    for key in sorted(fns):
        lines = [c for _n, c in fns[key][2]]
        gives = [k for k, c in enumerate(lines) if 'klock.give_for_call()' in c]
        if not gives:
            continue
        starts = set()
        for i in gives:
            j = next((k for k in range(i + 1, len(lines)) if 'klock.take_after_call()' in lines[k]), None)
            if j is None:
                misses.append(f'{key[0]}.{key[1]}: a klock.give_for_call() with no klock.take_after_call() after it')
                continue
            for c in lines[i + 1:j]:
                for m in CALL.finditer(c):
                    if (m[1], m[2]) in fns:
                        starts.add((m[1], m[2]))
                for m in BARE.finditer(c):
                    if (key[0], m[1]) in fns and m[1] not in KW:
                        starts.add((key[0], m[1]))
        islands[key] = starts
    for key in ISLANDS:
        if key not in islands:
            misses.append(f'{key[0]}.{key[1]}: no klock.give_for_call() … klock.take_after_call() found')
    return islands, misses


def clause_d(fns, found, table):
    islands, misses = off_lock_islands(fns)
    g = graph_of(fns)
    # Unlike a give/take island, the file door has no initial lock.
    # Its only entry into the tree follows files.door's fs acquisition.
    if ('user', 'door') in fns:
        islands[('user','door')] = {('user','door')}
    for island in sorted(islands):
        starts = islands[island]
        prev = {s: None for s in starts}
        todo = list(sorted(starts))
        while todo:
            x = todo.pop(0)
            for y in sorted(g.get(x, ())):
                if y in prev or y in EXEMPT.get(x, (set(), ''))[0]:
                    continue
                prev[y] = x
                todo.append(y)
        for key in sorted(found):
            if table.get(key, ('', 'klock'))[1] != 'klock':
                continue
            hit = sorted(f for f in found[key] if f in prev)
            if island == ('user','door') and key == ('tree','extern','pax_tree_state'):
                # st computes addresses relative to a fixed symbol. Its only
                # admissible word here is S_TABLE, itself checked as fsw.
                for mod,name in prev:
                    if mod != 'tree':continue
                    for _,line in fns[mod,name][2][1:]:
                        if any(args != ['S_TABLE'] for args in call_args(line,'st')):
                            misses.append('tree.'+name+': door read other than S_TABLE: '+line)
                hit = [f for f in hit if f != ('tree','st')]
            if hit:
                path, x = [], hit[0]
                while x:
                    path.append(f'{x[0]}.{x[1]}')
                    x = prev[x]
                row = table.get(key, ('?',))[0]
                misses.append(f'{row} {" ".join(key)}: reached off the kernel lock from {island[0]}.{island[1]}: '
                              + ' <- '.join(path))
        if island == ('user','door'):
            # A locked caller may read fsw outside fs. A door may not.
            # Walk only unlocked edges; an explicitly held edge covers
            # every callee below it until the outer unlock.
            pending = [island]
            outside = set()
            sites = call_sites(fns)
            while pending:
                k = pending.pop()
                if k in outside:continue
                outside.add(k)
                for child in g.get(k, ()):
                    if any(parent == k and not held for parent,held in sites.get(child,())):
                        pending.append(child)
            for key,funcs in found.items():
                if table.get(key, ('',''))[1]=='fsw':
                    for mod,name in sorted(funcs & outside):
                        misses.append(f'{mod}.{name}: {key} read by the file door outside fs')
    return misses


HOLD_TAKE, HOLD_GIVE = 'fsword.lock()', 'fsword.unlock('
# a memory-only hold: taken unless the call's inode is a volume's; its function must be on KIND_EXEMPT's `volume`
HOLD_TAKE_IF = 'fsword.lock_if('


def holds_of(body):
    # the lines of a function's body inside its fs holds: after a `fsword.lock()` line, up to the next
    # `fsword.unlock(` line (a take with no give after it holds to the function's end)
    inside, on = set(), False
    for n, c in body[1:]:
        if HOLD_GIVE in c:
            on = False
            continue
        if on:
            inside.add(n)
        if HOLD_TAKE in c or HOLD_TAKE_IF in c:
            on = True
    return inside


def call_sites(fns):
    # callee -> [(caller, whether the call is on a line inside the caller's fs hold)]
    sites = {}
    for (mod, name), (_r, _n, body) in fns.items():
        inside = holds_of(body)
        for n, c in body[1:]:
            outs = {(m[1], m[2]) for m in CALL.finditer(c) if (m[1], m[2]) in fns}
            outs |= {(mod, m[1]) for m in BARE.finditer(c) if (mod, m[1]) in fns and m[1] not in KW and m[1] != name}
            for y in outs:
                sites.setdefault(y, []).append(((mod, name), n in inside))
    return sites


def covered(fns, sites):
    # the functions that run only inside an fs hold: every call to them is inside its caller's hold or made by a
    # function that is itself covered (the greatest such set); a function nothing calls is not covered
    cov = {k: bool(sites.get(k)) for k in fns}
    changed = True
    while changed:
        changed = False
        for k in fns:
            if cov[k] and any(not ins and not cov[c] for c, ins in sites.get(k, ())):
                cov[k] = False
                changed = True
    return cov


def clause_e(fns, found, table, lines, writes=None):
    # (e): every item the table guards with `fs` is touched only inside an fs hold: on a line inside its own
    # function's hold, or in a function that runs only inside one (`covered`). Each miss names the item and one
    # path up the callers that call outside a hold.
    # `fsw` items: the same for the lines that write them; reads may be under the kernel lock alone. A function on
    # KIND_EXEMPT's list keeps its touches out of (e); the list names no kind the door serves and no missing function,
    # and each function on it carries its own one-line reason.
    # A call made by a function on the list is that kind's (a volume-listed function runs on a volume's records):
    # for `covered` it counts as inside a hold.
    writes = {} if writes is None else writes
    misses = []
    exempt = set()
    for kind, (fs_, _why) in sorted(KIND_EXEMPT.items()):
        if kind in DOOR_KINDS:
            misses.append(f'kind {kind}: a kind the door serves is never exempt')
            continue
        for f in sorted(fs_):
            if f not in fns:
                misses.append(f'kind {kind}: {f[0]}.{f[1]} is no function')
            why = fs_.get(f) if isinstance(fs_, dict) else None
            if not isinstance(why, str) or not why.strip() or '\n' in why:
                misses.append(f'kind {kind}: {f[0]}.{f[1]} carries no one-line reason of its own')
            exempt.add(f)
    sites = {y: [(c, ins or c in exempt) for c, ins in v] for y, v in call_sites(fns).items()}
    cov = covered(fns, sites)
    vol = KIND_EXEMPT.get('volume', (set(), ''))[0]
    for k in sorted(fns):
        if k not in vol and any(HOLD_TAKE_IF in c for _n, c in fns[k][2][1:]):
            misses.append(f'{k[0]}.{k[1]}: a memory-only hold (fsword.lock_if) not on the volume list')
    for key in sorted(found):
        guard = table.get(key, ('', 'klock'))[1]
        if guard not in ('fs', 'fsw'):
            continue
        for f in sorted(found[key]):
            ls = (lines if guard == 'fs' else writes).get((key, f), set())
            if guard == 'fsw' and not ls or f in exempt:
                continue
            if cov[f] or (ls and ls <= holds_of(fns[f][2])):
                continue
            path, x, seen = [f'{f[0]}.{f[1]}'], f, {f}
            while True:
                nxt = next((c for c, ins in sorted(sites.get(x, ())) if not ins and not cov[c] and c not in seen),
                           None)
                if nxt is None:
                    break
                path.append(f'{nxt[0]}.{nxt[1]}')
                seen.add(nxt)
                x = nxt
            how = 'reached' if guard == 'fs' else 'written'
            misses.append(f'{table[key][0]} {" ".join(key)}: {how} outside an fs hold: ' + ' <- '.join(path))
    return misses


def check(root):
    fns, decl = parse(root)
    lines, writes = {}, {}
    found = items(fns, decl, lines, writes)
    table, bad = read_table(root)
    a = bad + clause_a(found, table)
    b = clause_b(root, fns, decl, found, table)
    c = clause_c(found, table)
    d = clause_d(fns, found, table)
    e = clause_e(fns, found, table, lines, writes)
    return found, table, a, b, c, d, e


def rows(root):
    found, table, a, b, c, d, e = check(root)
    red = []
    for name, misses in (('a', a), ('b', b), ('c', [m for _r, m in c]), ('d', d), ('e', e)):
        if misses:
            print(f'FAIL FS-CENSUS-{name}: {len(misses)}')
            for m in misses:
                print(f'  ({name}) {m}')
            red.append(name)
    if red:
        crow = sorted({r for r, _m in c}, key=row_key)
        print(f'FAIL FS-CENSUS: clauses {" ".join(red)} red; {len(found)} items, {len(table)} lines'
              + (f'; (c) {len(c)} call-scoped items in {len(crow)} rows still global ({" ".join(crow)})' if c else ''))
        return 1
    guards = {g: sum(1 for k in found if table[k][1] == g) for g in GUARDS}
    islands = sorted(f'{m}.{n}' for m, n in off_lock_islands(parse(root)[0])[0])
    print(f'PASS FS-CENSUS: (a) {len(found)} items, each with its line ({guards["klock"]} klock, {guards["call"]} call, '
          f'{guards["cpu"]} cpu, {guards["fs"]} fs, {guards["fsw"]} fsw); (b) every cpu item indexed by the processor; (c) no call-scoped '
          f'item global; (d) nothing guarded by the kernel lock reached off it from the {len(islands)} give/take '
          f'islands ({", ".join(islands)}; {len(EXEMPT)} record paths exempt by name); (e) every fs item touched '
          f'inside an fs hold, every fsw item written inside one ({len(KIND_EXEMPT)} kinds no door serves exempt: '
          f'{", ".join(sorted(KIND_EXEMPT)) or "none"})')
    return 0


def table_text(root):
    fns, decl = parse(root)
    found = items(fns, decl)
    old, _bad = read_table(root)
    out = HEADER + ['row\tmodule\tkind\tname\tguard\tnote']
    for key in sorted(found, key=lambda k: (row_key(old.get(k, ('?',))[0]), k)):
        row, guard, note = old.get(key, ('?', 'klock', 'new: give it its row and guard'))
        out.append('\t'.join((row,) + key + (guard, note)))
    return '\n'.join(out) + '\n'


def selftest():
    ok = []
    with tempfile.TemporaryDirectory() as td:
        def run(name, files, want, says=None, kinds=None):
            root = pathlib.Path(td) / str(len(ok))
            for rel, body in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(body)
            g = globals()
            old = g.get('KIND_EXEMPT')
            g['KIND_EXEMPT'] = {} if kinds is None else kinds  # the fixtures' trees name none of the kernel's
            try:
                _f, _t, a, b, c, d, e = check(root)
            finally:
                g['KIND_EXEMPT'] = old
            got = {'a': not a, 'b': not b, 'c': not c, 'd': not d, 'e': not e}
            text = a + b + [m for _r, m in c] + d + e
            good = got == want and (says is None or any(re.search(says, x) for x in text))
            ok.append(good)
            print(f'{"PASS" if good else "FAIL"} FS-CENSUS-SELFTEST {name}: '
                  + ', '.join(f'({k}) {"green" if v else "red"}' for k, v in got.items())
                  + ('' if good else f'; {text[:3]}'))
        GREEN = {'a': True, 'b': True, 'c': True, 'd': True, 'e': True}
        USER = ('fn mem_call(nr: u64) -> u64 {\n    let w = mm_take_entry(nr)\n    if off {\n'
                '        klock.give_for_call()\n    }\n    let r = vm.brk(a)\n    sched.mm_give(w)\n    if off {\n'
                '        klock.take_after_call()\n    }\n    r\n}\n')
        SMP = 'pub const MAX: u64 = 4\n'
        TREE = ('var count: u64 = 0\n\nfn st(i: u64) -> u64 {\n    0\n}\n\npub fn refuse() {\n'
                '    let n = st(S_REFUSED)\n}\n\nconst S_REFUSED: u64 = 7\n')
        TAB = ('row\tmodule\tkind\tname\tguard\tnote\nT1\ttree\tstate\tS_REFUSED\tklock\tbooks\n'
               'T1\ttree\tvar\tcount\tklock\tbooks\n')
        VM = 'pub fn brk(a: u64) -> u64 {\n    0\n}\n'
        # an exec's memory-only build and its teardown, each a give/take island; a call after the take is locked again
        PROC = ('fn build_exec(ctx: u64, off: bool) -> bool {\n    let saved = execctx.hold(ctx)\n    if off {\n'
                '        klock.give_for_call()\n    }\n    let good = exec_memory(ctx)\n    execctx.release(ctx, saved)\n'
                '    if off {\n        klock.take_after_call()\n        sched.ambient_resume()\n    }\n    good\n}\n\n'
                'fn exec_memory(ctx: u64) -> bool {\n    true\n}\n\n'
                'fn free_exec(ctx: u64) {\n    let saved = execctx.hold(ctx)\n    klock.give_for_call()\n'
                '    free_exec_memory(ctx)\n    execctx.release(ctx, saved)\n    klock.take_after_call()\n'
                '    drop_prepared_file(ctx)\n}\n\nfn free_exec_memory(ctx: u64) {\n}\n\n'
                'fn drop_prepared_file(ctx: u64) {\n    tree.refuse()\n}\n')
        BASE = {'kernel/user/user.lu': USER, 'kernel/smp/smp.lu': SMP, 'kernel/tree/tree.lu': TREE,
                'kernel/vm/vm.lu': VM, 'kernel/process/process.lu': PROC, TABLE: TAB}
        run('every item with its line: green', BASE, GREEN)
        run('(a) a new var with no line: red, by name', {**BASE, 'kernel/tree/tree.lu': TREE + 'var extra: u64 = 0\n'},
            {**GREEN, 'a': False}, says=r'^tree var extra: no line')
        run('(a) a line for an item gone: red', {**BASE, TABLE: TAB + 'T1\ttree\tvar\tgone\tklock\tx\n'},
            {**GREEN, 'a': False}, says=r'^tree var gone: a line .* not found')
        run('(a) a guard that is no guard: red', {**BASE, TABLE: TAB.replace('klock\tbooks\nT1\ttree\tvar', 'locked\tbooks\nT1\ttree\tvar')},
            {**GREEN, 'a': False}, says=r'not `row module kind name guard')
        KB = ('extern "c" let pax_kbuf: *u8\n\nfn raw() -> u64 {\n    unsafe { pax_kbuf as u64 }\n}\n\n'
              'fn kb(i: u64) -> u64 {\n    raw() + i\n}\n\nfn walk() -> u64 {\n    kb(0)\n}\n')
        KBTAB = TAB + 'F9\tfiles\textern\tpax_kbuf\t{g}\tscratch\nF9\tfiles\tkbuf\t*\t{g}\tscratch\n'
        run('(c) a call-scoped table still global: red, by row', {**BASE, 'kernel/files/files.lu': KB,
            TABLE: KBTAB.format(g='call')}, {**GREEN, 'c': False}, says=r'^F9 files extern pax_kbuf: call-scoped')
        PKB = KB.replace('unsafe { pax_kbuf as u64 }', 'unsafe { pax_kbuf as u64 } + percpu.index() * 8192')
        S = 'pax_kbuf:\n        .zero 8192 * {n}\n'
        run('(b) a per-processor table indexed by the processor, reserved for MAX: green', {**BASE,
            'kernel/files/files.lu': PKB, TABLE: KBTAB.format(g='cpu'), 'boot/user.S': S.format(n=4)}, GREEN)
        run('(b) the same table reached without the processor\'s index: red', {**BASE,
            'kernel/files/files.lu': KB, TABLE: KBTAB.format(g='cpu'), 'boot/user.S': S.format(n=4)},
            {**GREEN, 'b': False}, says=r'^files extern pax_kbuf: files\.raw .* without percpu\.index\(\)')
        run('(b) the table reserved for fewer processors than MAX: red', {**BASE,
            'kernel/files/files.lu': PKB, TABLE: KBTAB.format(g='cpu'), 'boot/user.S': S.format(n=2)},
            {**GREEN, 'b': False}, says=r'^pax_kbuf: boot/\*\.S reserves 8192 \* 2')
        SC = ('pub const CPUS: u64 = {n}\npub const FDL: u64 = 0\nextern "c" let pax_scratch: *u64\n\n'
              'pub fn word(k: u64) -> u64 {{\n    unsafe {{ ((pax_scratch as u64 + percpu.index() * 1024 + k * 8) as *u64)'
              '.read_volatile() }}\n}}\n')
        F = 'fn note() -> u64 {\n    scratch.word(scratch.FDL)\n}\n'
        STAB = TAB + 'F10\tscratch\textern\tpax_scratch\tcpu\tx\nF10\tscratch\tcpu\tFDL\tcpu\tx\n'
        SS = 'pax_scratch:\n        .zero 1024 * 4\n'
        run('(b) kernel/scratch\'s words, its CPUS kernel/smp\'s MAX: green', {**BASE, 'kernel/scratch/scratch.lu':
            SC.format(n=4), 'kernel/files/files.lu': F, TABLE: STAB, 'boot/tree.S': SS}, GREEN)
        run('(b) kernel/scratch\'s CPUS not MAX: red', {**BASE, 'kernel/scratch/scratch.lu': SC.format(n=8),
            'kernel/files/files.lu': F, TABLE: STAB, 'boot/tree.S': SS}, {**GREEN, 'b': False},
            says=r'^kernel/scratch CPUS 8 is not kernel/smp MAX 4')
        run('(d) a klock item reached between the give and the take: red, with its path', {**BASE,
            'kernel/user/user.lu': USER.replace('let r = vm.brk(a)', 'let r = vm.brk(a)\n    tree.refuse()')},
            {**GREEN, 'd': False}, says=r'^T1 tree state S_REFUSED: reached off .* tree\.refuse')
        run('(d) the same call before the give: green', {**BASE,
            'kernel/user/user.lu': USER.replace('let w = mm_take_entry(nr)', 'let w = mm_take_entry(nr)\n    tree.refuse()')},
            GREEN)
        run('(d) reached through vm only by a record path exempt by name: green', {**BASE,
            'kernel/vm/vm.lu': 'pub fn brk(a: u64) -> u64 {\n    map_free(a)\n}\n\nfn map_free(a: u64) {\n    tree.release(a)\n}\n',
            'kernel/tree/tree.lu': TREE + '\npub fn release(i: u64) {\n    refuse()\n}\n'}, GREEN)
        run('(d) the same reach through a path not exempt: red', {**BASE,
            'kernel/vm/vm.lu': 'pub fn brk(a: u64) -> u64 {\n    drop(a)\n}\n\nfn drop(a: u64) {\n    tree.release(a)\n}\n',
            'kernel/tree/tree.lu': TREE + '\npub fn release(i: u64) {\n    refuse()\n}\n'}, {**GREEN, 'd': False},
            says=r'tree\.refuse <- tree\.release <- vm\.drop <- vm\.brk')
        run('(d) no give and take found: red', {**BASE, 'kernel/user/user.lu': 'fn mem_call() {\n}\n'},
            {**GREEN, 'd': False}, says=r'^user\.mem_call: no klock')
        run('(d) a klock item reached in the exec build\'s island: red, with its island and path', {**BASE,
            'kernel/process/process.lu': PROC.replace('fn exec_memory(ctx: u64) -> bool {\n    true', 'fn exec_memory(ctx: u64) -> bool {\n    tree.refuse()\n    true')},
            {**GREEN, 'd': False}, says=r'^T1 tree state S_REFUSED: reached off the kernel lock from process\.build_exec: tree\.refuse <- process\.exec_memory$')
        run('(d) a klock item reached in the exec teardown\'s island: red', {**BASE,
            'kernel/process/process.lu': PROC.replace('fn free_exec_memory(ctx: u64) {\n', 'fn free_exec_memory(ctx: u64) {\n    tree.refuse()\n')},
            {**GREEN, 'd': False}, says=r'reached off the kernel lock from process\.free_exec: tree\.refuse <- process\.free_exec_memory$')
        run('(d) a new island in another module, walked: red', {**BASE, 'kernel/sched/sched.lu':
            'fn wait() {\n    klock.give_for_call()\n    pause()\n    klock.take_after_call()\n}\n\nfn pause() {\n    tree.refuse()\n}\n'},
            {**GREEN, 'd': False}, says=r'reached off the kernel lock from sched\.wait: tree\.refuse <- sched\.pause$')
        run('(d) a give with no take after it in its function: red', {**BASE, 'kernel/sched/sched.lu':
            'fn wait() {\n    klock.give_for_call()\n    pause()\n}\n\nfn pause() {\n}\n'},
            {**GREEN, 'd': False}, says=r'^sched\.wait: a klock\.give_for_call\(\) with no klock\.take_after_call\(\) after it$')
        run('(d) the exec build with no island: red', {**BASE,
            'kernel/process/process.lu': PROC.replace('        klock.give_for_call()\n    }\n    let good', '    }\n    let good')},
            {**GREEN, 'd': False}, says=r'^process\.build_exec: no klock')
        run('(d) the same call after the island\'s take, and in a function with no island: green', {**BASE,
            'kernel/sched/sched.lu': 'fn locked() {\n    tree.refuse()\n}\n'}, GREEN)
        run('a word in a comment or a string is not an item: green', {**BASE, 'kernel/tree/tree.lu': TREE +
            '\nfn quiet() {\n    // st(S_HIDDEN) once\n    log.put("st(S_HIDDEN)")\n}\n\nconst S_HIDDEN: u64 = 9\n'}, GREEN)
        run('a raw word of the module\'s frame is an item: (a) red without its line', {**BASE,
            'kernel/block/block.lu': 'const S_REQ: u64 = 128\n\nfn base() -> u64 {\n    0\n}\n\nfn request() {\n'
            '    let r = base() + S_REQ * 8\n}\n'}, {**GREEN, 'a': False}, says=r'^block raw S_REQ: no line')
        FSTAB = TAB.replace('S_REFUSED\tklock', 'S_REFUSED\tfs')
        HELD = PROC.replace('fn drop_prepared_file(ctx: u64) {\n    tree.refuse()\n}',
                            'fn drop_prepared_file(ctx: u64) {\n    let s = fsword.lock()\n    tree.refuse()\n'
                            '    fsword.unlock(s)\n}')
        run('(e) an fs item reached outside any fs hold: red, with its path', {**BASE, TABLE: FSTAB},
            {**GREEN, 'e': False},
            says=r'^T1 tree state S_REFUSED: reached outside an fs hold: tree\.refuse <- process\.drop_prepared_file '
                 r'<- process\.free_exec$')
        run('(e) its every caller inside a hold: green', {**BASE, TABLE: FSTAB, 'kernel/process/process.lu': HELD},
            GREEN)
        run('(e) one more call after the give: red', {**BASE, TABLE: FSTAB, 'kernel/process/process.lu':
            HELD.replace('    fsword.unlock(s)\n}', '    fsword.unlock(s)\n    tree.refuse()\n}')}, {**GREEN, 'e': False},
            says=r'^T1 tree state S_REFUSED: reached outside an fs hold: tree\.refuse <- process\.drop_prepared_file')
        run('(e) the touch inside its own function\'s hold: green', {**BASE, TABLE: FSTAB, 'kernel/tree/tree.lu':
            TREE.replace('    let n = st(S_REFUSED)\n', '    let s = fsword.lock()\n    let n = st(S_REFUSED)\n'
                         '    fsword.unlock(s)\n')}, GREEN)
        run('(e) a klock item is (d)\'s, not (e)\'s: green outside any hold', BASE, GREEN)
        run('(e) a hold in a function whose signature spans lines: green (its body read past `) {`)', {**BASE, TABLE: FSTAB,
            'kernel/process/process.lu': HELD.replace('fn drop_prepared_file(ctx: u64) {',
                                                      'fn drop_prepared_file(\n    ctx: u64,\n) {')}, GREEN)
        # `fsw`: writes inside a hold, reads under the kernel lock alone; a writer is an accessor named put_… (or
        # tree's `ip`), or an assignment to a var
        FSWTAB = TAB.replace('S_REFUSED\tklock', 'S_REFUSED\tfsw')
        WTREE = TREE + '\nfn put_st(i: u64, v: u64) {\n}\n\npub fn bump() {\n    put_st(S_REFUSED, 1)\n}\n'
        run('(e) fsw: a read outside any hold: green', {**BASE, TABLE: FSWTAB}, GREEN)
        file_door = USER + 'fn door() {\n    tree.refuse()\n}\n'
        run('door: an fsw read outside a hold: red',
            {**BASE,TABLE:FSWTAB,'kernel/user/user.lu':file_door},{**GREEN,'d':False},says='read by the file door')
        run('door: the same read under fs: green', {**BASE,TABLE:FSWTAB,'kernel/user/user.lu':
            file_door.replace('    tree.refuse()', '    let f = fsword.lock()\n    tree.refuse()\n    fsword.unlock(f)')}, GREEN)
        run('door: a klock item under fs is still forbidden',
            {**BASE,'kernel/user/user.lu':file_door},{**GREEN,'d':False},says='from user.door')
        run('(e) fsw: a write outside any hold: red', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': WTREE},
            {**GREEN, 'e': False}, says=r'^T1 tree state S_REFUSED: written outside an fs hold: tree\.bump$')
        run('(e) fsw: the write inside its own function\'s hold: green', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu':
            WTREE.replace('    put_st(S_REFUSED, 1)\n', '    let s = fsword.lock()\n    put_st(S_REFUSED, 1)\n'
                          '    fsword.unlock(s)\n')}, GREEN)
        run('(e) fsw: a var assigned outside any hold: red', {**BASE, TABLE: TAB.replace('count\tklock', 'count\tfsw'),
            'kernel/tree/tree.lu': TREE + '\npub fn more() {\n    count = count + 1\n}\n'}, {**GREEN, 'e': False},
            says=r'^T1 tree var count: written outside an fs hold: tree\.more$')
        # the kinds no door serves: a function on the list keeps its touches under the kernel lock alone
        run('(e) a write in a function of an exempt kind: green', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': WTREE},
            GREEN, kinds={'K_MEM': ({('tree', 'bump'): 'bumps a /proc/<pid>/mem record\'s count'}, 'a /proc/<pid>/mem record: no door serves it')})
        run('(e) a door-served kind on the exemption list: red', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': WTREE},
            {**GREEN, 'e': False}, says=r'^kind K_FILE: a kind the door serves is never exempt$',
            kinds={'K_FILE': ({('tree', 'bump'): 'a regular file\'s count'}, 'a regular file')})
        run('(e) an exempt function that is not in the tree: red', {**BASE, TABLE: FSWTAB},
            {**GREEN, 'e': False}, says=r'^kind K_MEM: tree\.gone is no function$',
            kinds={'K_MEM': ({('tree', 'gone'): 'a record gone'}, 'a /proc/<pid>/mem record')})
        # a memory-only hold (`fsword.lock_if(mem)`): its function must be on the volume kind's list
        MEMHOLD = WTREE.replace('pub fn bump() {\n    put_st(S_REFUSED, 1)\n}',
                                'pub fn bump() {\n    let s = fsword.lock_if(!on_volume(0))\n    put_st(S_REFUSED, 1)\n'
                                '    fsword.unlock(s)\n}\n\nfn on_volume(i: u64) -> bool {\n    false\n}')
        run('(e) a memory-only hold on the volume list: green', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': MEMHOLD},
            GREEN, kinds={'volume': ({('tree', 'bump'): 'memory-only hold: the word taken unless the inode is a volume\'s'},
                                'a volume inode\'s record: the door falls back first')})
        run('(e) a memory-only hold off the volume list: red', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': MEMHOLD},
            {**GREEN, 'e': False}, says=r'^tree\.bump: a memory-only hold \(fsword\.lock_if\) not on the volume list$',
            kinds={})
        run('(e) a write in a function called only from a volume-listed one: green (a volume record\'s)',
            {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': WTREE + '\npub fn vpath() {\n    bump()\n}\n'}, GREEN,
            kinds={'volume': ({('tree', 'vpath'): 'a volume\'s own path'}, 'a volume inode\'s record: the door falls back first')})
        run('(e) the same function called from an unlisted one too: red', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu':
            WTREE + '\npub fn vpath() {\n    bump()\n}\n\npub fn mpath() {\n    bump()\n}\n'}, {**GREEN, 'e': False},
            says=r'^T1 tree state S_REFUSED: written outside an fs hold: tree\.bump <- tree\.mpath$',
            kinds={'volume': ({('tree', 'vpath'): 'a volume\'s own path'}, 'a volume inode\'s record: the door falls back first')})
        # each listed function carries its own one-line reason
        run('(e) a listed function without its own reason: red', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': MEMHOLD},
            {**GREEN, 'e': False}, says=r'^kind volume: tree\.bump carries no one-line reason of its own$',
            kinds={'volume': ({('tree', 'bump')}, 'a volume inode\'s record: the door falls back first')})
        run('(e) a listed function whose reason spans lines: red', {**BASE, TABLE: FSWTAB, 'kernel/tree/tree.lu': MEMHOLD},
            {**GREEN, 'e': False}, says=r'^kind volume: tree\.bump carries no one-line reason of its own$',
            kinds={'volume': ({('tree', 'bump'): 'one\ntwo'}, 'a volume inode\'s record: the door falls back first')})
    bad = ok.count(False)
    print(f'fs-census-selftest: {len(ok) - bad} of {len(ok)} as wanted')
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) == 3 and sys.argv[1] == '--table':
        sys.stdout.write(table_text(sys.argv[2]))
        sys.exit(0)
    if len(sys.argv) != 2:
        sys.exit('usage: fs-census.py ROOT | --table ROOT | --selftest')
    sys.exit(rows(sys.argv[1]))
