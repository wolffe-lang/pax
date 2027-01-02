#!/usr/bin/env python3
"""TREE-BAR: every write in kernel/tree that a reader without the kernel lock could meet, declared site by site.
A small read answered before the kernel lock looks a file's page up and copies it with no lock held. What keeps that
sound is that kernel/tree, holding the kernel lock, first bars readers of the inode (`bar_readers(i)`: the inode marked,
then every reader already inside waited for) and lets them in again after (`unbar_readers(i)`). A reader that finds the
mark takes the locked path; it never waits. This row holds, from the source alone:
  (a) kernel/tree has the pair, bar_readers marks before it waits (sched.readers_gone), and nothing else writes the marks;
  (b) every write site of kernel/tree that a reader could meet is in SITES with its class, and every line of SITES is
      found. A site is a store of an inode word a read uses (WORDS, and every other name kernel/tree gives the same
      word: the number decides), a store whose word is no such name (`word`), a store in an index or leaf frame
      (`wr(`), a frame given back (`give(`; `give_as(`, or `frames.free_kept(` itself, when it is kept for a thread), a side word (`put_side(`), or bytes written (`bcopy(`, `zero(`, `from_user(`). The classes:
        barred   lies between bar_readers(X) and unbar_readers(X) in its function;
        within   its whole function runs barred: every call of it in kernel/tree is a barred line, or in a function
                 that is itself within;
        publish  one store that makes a finished page, table or size visible: a reader sees it or does not;
        fresh    a record, frame or list no descriptor names yet, or that was never published;
        dir      a directory's, a link's, a FIFO's or a mount's: such a read answers regular files alone;
        memory   a time of an inode in memory, in the place of a volume file's read words, which a read uses only for a
                 volume's file: its function has returned for a volume's inode, or is reached for one in memory alone;
        private  a buffer that is no page of a file (a caller's page, a user's page, a volume's block);
        held     bits a read does not use (the call stamp, the count of writable mappings, the shared and referenced marks, the chain, permissions);
  (c) no `return` leaves a barred stretch, and each bar_readers is matched in its function;
  (d) a barred stretch never gives the kernel lock back: no call on a barred line reaches klock.give_for_call,
      kernel/block's gap or breathe, or kernel/sched's run_next. A thread ended while it waited there would leave its
      inode barred for good;
  (e) the other two places a reader could be caught: kernel/files' `install`, which stores a descriptor's words one
      after another, moves the table's sequence word (A_FDSEQ) before the first and after the last, and no other
      function stores a descriptor's kind, node or open file, nor its flags but set_status (a descriptor with no open
      file) and fcntl (close-on-exec), which keep the access mode; kernel/sched's exec_alone waits for the readers
      (readers_gone) after end_others and before move_area.
What it cannot see: an address computed outside these forms, a call by address, a store through a shared mapping.
  tree-bar.py ROOT        the row for a checkout (exit 1 when red)
  tree-bar.py --selftest  each clause red and green on synthetic trees
No other kernel's source is read; the rules are this project's own."""
import collections
import pathlib
import re
import runpy
import shutil
import sys
import tempfile

parse = runpy.run_path(str(pathlib.Path(__file__).with_name('fs-census.py')))['parse']
WORDS = ('I_MODE', 'I_SIZE', 'I_ROOT', 'I_DEPTH', 'I_BACK', 'I_BACKLEN', 'I_VW', 'I_VSA', 'I_VSB')
INODE = r'(?<![\w.])ip(?:_now)?\((?:[^(),]|\((?:[^()]|\([^()]*\))*\))+, '  # ip( and its first argument, whatever it is
CONST = re.compile(r'^(?:pub )?const (I_[A-Z0-9_]+): u64 = (\d+)', re.M)
SITE = [('word', re.compile(INODE + r'(?!I_[A-Z0-9_]+,)')), ('wr', re.compile(r'(?<![\w.])wr(?:_now)?\(')), ('give', re.compile(r'(?<![\w.])(?:give(?:_as)?|frames\.free_kept)\(')),
    ('side', re.compile(r'(?<![\w.])put_side\(')), ('bytes', re.compile(r'(?<![\w.])(?:bcopy|zero|from_user)\('))]
# the accessors and the marks themselves
PLUMBING = {'wr', 'ip', 'wr_now', 'ip_now', 'put_side', 'give', 'give_as', 'bcopy', 'zero', 'from_user', 'to_user', 'put_st', 'put_vf', 'put_mw',
            'bar_readers', 'unbar_readers', 'put_bar'}
CLASSES = ('barred', 'within', 'publish', 'fresh', 'dir', 'memory', 'private', 'held')
B, W, P, F, D, M, V, H = CLASSES
GIVES = {('klock', 'give_for_call'), ('block', 'gap'), ('block', 'breathe'), ('sched', 'run_next')}
# function -> {site kind: the class of each of its sites, in the order of the source}
SITES = {
    'grab': {'bytes': [F]},
    'inode_for': {'word': [F], 'I_MODE': [F], 'I_ATIME': [F], 'I_MTIME': [F], 'I_CTIME': [F]},
    'set_add': {'wr': [H]},  # the head of a page of records and the sets of pages: no read uses them
    'set_del': {'wr': [H]},
    'table_page': {'bytes': [F], 'give': [F]},
    'page_take': {'wr': [F]},
    'page_give': {'give': [F]},  # no number in it is a descriptor's any more
    'place_take': {'wr': [H]},
    'place_free': {'wr': [H]},
    'vmark': {'wr': [H]},
    'map_hold': {'I_WRMAP': [H]},
    'map_release': {'I_WRMAP': [H]},
    'touch_read': {'I_ATIME': [M]},
    'touch_change': {'I_MTIME': [M], 'I_CTIME': [M]},
    'inode_free': {'I_MODE': [B], 'side': [B]},
    'mark_page': {'wr': [H]},
    'data_frame': {'give': [F], 'bytes': [F]},
    'frame_for': {'wr': [F, P, P], 'I_ROOT': [B, P, P], 'I_DEPTH': [B]},
    'free_leaves': {'give': [W], 'wr': [W]},
    'cut': {'give': [W] * 4, 'I_ROOT': [W] * 3, 'wr': [W], 'I_DEPTH': [W], 'bytes': [W], 'I_BACKLEN': [W]},
    'read_page': {'bytes': [V] * 3},
    'discard_run': {'give': [F] * 2},
    'install_run': {'wr': [F, P, P], 'I_ROOT': [B], 'I_DEPTH': [B], 'give': [F] * 2},
    'fill_run': {'wr': [F], 'bytes': [F]},
    'write_barred': {'bytes': [W] * 2, 'I_SIZE': [W]},
    'truncate_barred': {'I_SIZE': [W]},
    'zero_frames': {'bytes': [W]},
    'fill': {'bytes': [D]},
    'insert': {'I_SIZE': [D]},
    'remove': {'I_SIZE': [D]},
    'anon': {'I_SIZE': [F]},
    'target': {'bytes': [V]},
    'symlink': {'I_MTIME': [M], 'I_CTIME': [M]},
    'link': {'I_CTIME': [M]},
    'set_mode': {'I_MODE': [H], 'I_CTIME': [M]},
    'chown': {'I_MODE': [H], 'I_CTIME': [M]},
    'set_times': {'I_ATIME': [M], 'I_MTIME': [M], 'I_CTIME': [M]},
    'drop_file': {'I_CTIME': [M]},
    'drop_dir': {'I_CTIME': [M]},
    'rename': {'I_CTIME': [M]},
    'guard': {'I_GUARD': [D]},
    'unguard': {'I_GUARD': [D]},
    'stamp': {'side': [H]},
    'vframe': {'bytes': [F]},
    'vwords': {'I_VW': [P, B], 'I_SIZE': [B], 'I_VSA': [B], 'I_VSB': [B]},
    'vforget': {'I_VW': [P]},
    'vrec': {'side': [F], 'wr': [H]},
    'unhash': {'wr': [H]},
    'vdrop': {'side': [B], 'I_MODE': [B]},
    'back': {'wr': [H, B], 'give': [B]},
    'vfill': {'bytes': [V]},
    'shared_write': {'side': [H]},
    'writeback': {'bytes': [V], 'wr': [H], 'side': [H]},
    'vwrite': {'bytes': [W] * 3},
    'vroot_new': {'side': [D], 'wr': [H]},
    'attach': {'side': [D]},
    'unmount': {'I_MODE': [D], 'side': [D, D]},
    'adopt': {'I_MODE': [F], 'I_SIZE': [F], 'I_BACK': [F], 'I_BACKLEN': [F],
              'I_ATIME': [F] * 1, 'I_MTIME': [F] * 1, 'I_CTIME': [F] * 1},
}
# functions with no site of their own that must run barred too: they call the ones above
INSIDE = {'vtruncate'}


def words(root, why):
    """The names of every inode word a read uses: WORDS, and any other constant of kernel/tree with the number of one."""
    src = pathlib.Path(root, 'kernel/tree/tree.lu')
    number = {m[1]: int(m[2]) for m in CONST.finditer(src.read_text() if src.exists() else '')}
    why += [f'(b) kernel/tree has no number for {w}' for w in WORDS if w not in number]
    used = {number[w] for w in WORDS if w in number}
    return sorted(set(WORDS) | {w for w, n in number.items() if n in used})


BAR = re.compile(r'(?<![\w.])bar_readers\((\w+)\)')
UNBAR = re.compile(r'(?<![\w.])unbar_readers\((\w+)\)')
CALLS = re.compile(r'(?<![\w.])(?:(\w+)\.)?(\w+)\(')


def body(fns, key):
    """A function's (line, code) lines, its declaration left out (an inline body kept)."""
    if key not in fns:
        return []
    lines = fns[key][2]
    n, first = lines[0]
    return [(n, first.split('{', 1)[1] if '{' in first else '')] + lines[1:]


def text_of(fns, key):
    return '\n'.join(c for _n, c in body(fns, key))


def stretches(lines, why, name):
    """{index of a barred line: the inode's name}; a bar or unbar out of place goes to `why`."""
    out, open_, at = {}, None, 0
    for k, (n, c) in enumerate(lines):
        b, u = BAR.search(c), UNBAR.search(c)
        if b:
            if open_:
                why.append(f'(c) tree.{name}: bar_readers at line {n} inside another')
            open_, at = b[1], n
        elif u:
            if u[1] != open_:
                why.append(f'(c) tree.{name}: unbar_readers({u[1]}) at line {n} ends no bar_readers({u[1]})')
            open_ = None
        elif open_:
            out[k] = open_
            if re.search(r'\breturn\b', c):
                why.append(f'(c) tree.{name}: a return at line {n} leaves readers barred')
    if open_:
        why.append(f'(c) tree.{name}: bar_readers at line {at} is never undone')
    return out


def clause_a(fns, why):
    for name in ('bar_readers', 'unbar_readers', 'barred'):
        if ('tree', name) not in fns:
            why.append(f'(a) kernel/tree has no {name}')
    b = text_of(fns, ('tree', 'bar_readers'))
    if b:
        store, wait = b.find('put_bar('), b.find('sched.readers_gone()')
        if store < 0 or wait < 0 or wait < store:
            why.append('(a) tree.bar_readers does not mark the inode and then wait for the readers inside')
    for key in sorted(fns):
        text = text_of(fns, key)
        if key[0] == 'tree' and key[1] not in ('bar_readers', 'unbar_readers', 'put_bar') and 'put_bar(' in text:
            why.append(f'(a) tree.{key[1]} writes a mark itself')
        if key[1] != 'bar_word' and re.search(r'\bI_BAR\b', text):
            why.append(f'(a) {key[0]}.{key[1]} names the marks')


def clause_b(fns, names, why):
    site = [(w, re.compile(INODE + w + ',')) for w in names] + SITE
    barred, found, lines_of = {}, collections.defaultdict(dict), {}
    tree = sorted(k[1] for k in fns if k[0] == 'tree' and fns[k][0] == 'kernel/tree/tree.lu')
    for name in tree:
        lines = lines_of[name] = body(fns, ('tree', name))
        barred[name] = stretches(lines, why, name)
        if name in PLUMBING:
            continue
        for kind, pat in site:
            at = [k for k, (_n, c) in enumerate(lines) for _m in pat.finditer(c)]
            if at:
                found[name][kind] = at
    count = collections.Counter()
    whole = {f for f, d in SITES.items() if any(W in v for v in d.values())} | INSIDE
    for name in sorted(set(found) | set(SITES)):
        want, got = SITES.get(name, {}), found.get(name, {})
        for kind in sorted(set(want) | set(got)):
            w, g = want.get(kind, []), got.get(kind, [])
            if len(w) != len(g):
                where = ', '.join(str(lines_of[name][k][0]) for k in g) if g else 'nowhere'
                why.append(f'(b) tree.{name}: {len(g)} {kind} sites (line {where}), {len(w)} declared')
                continue
            for cls, k in zip(w, g):
                count[cls] += 1
                if cls == B and k not in barred[name]:
                    why.append(f'(b) tree.{name}: {kind} at line {lines_of[name][k][0]} is not between bar_readers and '
                               'unbar_readers')
    for callee in sorted(whole):
        for name in tree:
            for k, (n, c) in enumerate(lines_of[name]):
                if name != callee and re.search(rf'(?<![\w.]){callee}\(', c) and k not in barred[name] and name not in whole:
                    why.append(f'(b) tree.{name}: {callee}, whose writes need readers barred, called at line {n} with '
                               'none barred')
    return barred, lines_of, count


def clause_d(fns, barred, lines_of, why):
    edges = {}

    def calls(mod, code):
        return [(m[1] or mod, m[2]) for m in CALLS.finditer(code)]

    def path_to_give(start):
        todo, seen = [(start, (start,))], set()
        while todo:
            key, path = todo.pop()
            if key in GIVES:
                return path
            if key in seen or key not in fns:
                continue
            seen.add(key)
            if key not in edges:
                edges[key] = sorted(set(calls(key[0], text_of(fns, key))))
            todo += [(k, path + (k,)) for k in edges[key]]
        return None
    said = set()
    for name in sorted(barred):
        for k in sorted(barred[name]):
            n, c = lines_of[name][k]
            for key in calls('tree', c):
                path = None if (name, key) in said else path_to_give(key)
                if path:
                    said.add((name, key))
                    why.append(f'(d) tree.{name}: line {n} can give the kernel lock back with readers barred: '
                               + ' -> '.join('.'.join(p) for p in path))


def clause_e(fns, why):
    text = text_of(fns, ('files', 'install'))
    seq = [m.start() for m in re.finditer(r'put\(a, A_FDSEQ,|put_seq\(a,', text)]
    words = [m.start() for m in re.finditer(r'put(?:_now)?\(a, fdw\(fd, D_\w+\),', text)]
    if len(seq) != 2 or not words or not seq[0] < words[0] or not words[-1] < seq[1]:
        why.append('(e) files.install stores a descriptor\'s words with no sequence word moved before and after')
    for key in sorted(fns):
        if key[0] == 'files' and key[1] not in ('install', 'set_status', 'fcntl') and \
                re.search(r'put(?:_now)?\(\w+, fdw\([^)]*, D_FLAGS\),', text_of(fns, key)):
            why.append(f'(e) files.{key[1]} stores a descriptor\'s flags outside install, set_status and fcntl')
        if key[0] == 'files' and key[1] != 'install' and \
                re.search(r'put(?:_now)?\(\w+, fdw\([^)]*, D_(?:KIND|NODE|OF)\),', text_of(fns, key)):
            why.append(f'(e) files.{key[1]} stores a descriptor\'s kind, node or open file outside install')
    text = text_of(fns, ('sched', 'exec_alone'))
    end, gone, move = (text.find(x) for x in ('end_others(', 'readers_gone()', 'move_area('))
    if not 0 <= end < gone < move:
        why.append('(e) sched.exec_alone moves the process area without waiting for the readers inside it')


def evaluate(root):
    fns, _decl = parse(root)
    why = []
    clause_a(fns, why)
    barred, lines_of, count = clause_b(fns, words(root, why), why)
    clause_d(fns, barred, lines_of, why)
    clause_e(fns, why)
    return why, count


def rows(root):
    why, count = evaluate(root)
    if why:
        print('FAIL TREE-BAR: ' + '; '.join(why))
        return 1
    print(f'PASS TREE-BAR: {sum(count.values())} write sites of kernel/tree declared: '
          + ', '.join(f'{count[c]} {c}' for c in CLASSES)
          + '; no barred stretch gives the kernel lock back; the descriptor table moves its sequence word; an exec waits '
          'for the readers before it moves the area')
    return 0


# --- the self-test: a synthetic tree, green, and each clause seen red on it ----------------------------------------------
TREE = 'kernel/tree/tree.lu'
FILES = 'kernel/files/files.lu'
SCHED = 'kernel/sched/sched.lu'
BLOCK = 'kernel/block/block.lu'


def good():
    """A tree with every declared site in its declared place."""
    line = {'word': 'ip(i, w, 0)', 'wr': 'wr(at, 0)', 'give': 'give(pa)', 'side': 'put_side(i, 0)', 'bytes': 'zero(dst, 8)'}
    out = [f'const {w}: u64 = {n}' for n, w in enumerate(WORDS)] + ['const I_NLINK: u64 = 90', 'const I_SHARED: u64 = 1']
    out += ['use sched', 'extern "c" let pax_tree_bars: *u64', 'fn put_bar(i: u64, n: u64) {',
           '    unsafe { ((pax_tree_bars as u64 + i * 8) as *u64).write_volatile(n) }', '}',
           'pub fn barred(i: u64) -> bool {', '    unsafe { ((pax_tree_bars as u64 + i * 8) as *u64).read_volatile() != 0 }',
           '}', 'fn bar_readers(i: u64) {', '    put_bar(i, 1)', '    sched.readers_gone()', '}',
           'fn unbar_readers(i: u64) {', '    put_bar(i, 0)', '}',
           'pub fn write(i: u64) {', '    bar_readers(i)', '    write_barred(i)', '    vwrite(i)', '    truncate_barred(i)',
           '    vtruncate(i)', '    zero_frames(i)', '    cut(i)', '    unbar_readers(i)', '}',
           'fn vtruncate(i: u64) {', '    cut(i)', '}']
    used = {k for kinds in SITES.values() for k in kinds if k.startswith('I_')} - set(WORDS)
    out[:0] = [f'const {w}: u64 = 0' for w in sorted(used)]
    for name, kinds in SITES.items():
        sites = [(kind, n, cls, line.get(kind, f'ip(i, {kind}, 0)'))
                 for kind, classes in kinds.items() for n, cls in enumerate(classes)]
        bar = [s for s in sites if s[2] == B]
        # each kind keeps the source's order: its unbarred sites before a barred one, the barred, then the rest
        first = [s for s in sites if s[2] != B and any(s[0] == b[0] and s[1] < b[1] for b in bar)]
        rest = [s for s in sites if s[2] != B and s not in first]
        out.append(f'fn {name}(i: u64) {{')
        out += ['    ' + s[3] for s in first]
        if bar:
            out += ['    bar_readers(i)'] + ['    ' + s[3] for s in bar] + ['    unbar_readers(i)']
        out += ['    ' + s[3] for s in rest] + (['    free_leaves(i)'] if name == 'cut' else []) + ['}']
    return {TREE: '\n'.join(out) + '\n',
            FILES: 'fn install(a: u64, fd: u64) {\n    put(a, A_FDSEQ, get(a, A_FDSEQ) + 1)\n    put(a, fdw(fd, D_KIND), 1)\n'
                   '    put(a, fdw(fd, D_NODE), 2)\n    put(a, A_FDSEQ, get(a, A_FDSEQ) + 1)\n}\n'
                   'fn set_status(a: u64, fd: u64) {\n    put(a, fdw(fd, D_FLAGS), 1)\n}\n',
            BLOCK: 'pub fn gap(d: u64) {\n    klock.give_for_call()\n}\npub fn get(d: u64) {\n}\n',
            SCHED: 'pub fn readers_gone() {\n}\npub fn exec_alone() {\n    end_others(1)\n    readers_gone()\n    move_area(1)\n}\n'}


def selftest():
    anon, free = 'fn anon(i: u64) {\n', 'fn inode_free(i: u64) {\n    bar_readers(i)\n'
    tail = '    ip(i, I_MODE, 0)\n    put_side(i, 0)\n    unbar_readers(i)\n}\nfn mark_page'
    last = '    put(a, fdw(fd, D_NODE), 2)\n    put(a, A_FDSEQ, get(a, A_FDSEQ) + 1)\n'
    freer = next(f for f, d in SITES.items() if d.get('give') == [B])  # it gives a page of a file back, readers barred
    inside, after = '    give(pa)\n    unbar_readers(i)\n', '    unbar_readers(i)\n    {}\n'
    out_of_it = [f'(b) tree.{freer}: give at line', 'is not between bar_readers and unbar_readers']
    cases = [
        ('green', [], []),
        ('a page given back with readers let in', [(TREE, inside, after.format('give(pa)'))], out_of_it),
        ('kept for a thread, readers barred', [(TREE, inside, inside.replace('give(pa)', 'give_as(pa, true)'))], []),
        ('kept for a thread, with readers let in', [(TREE, inside, after.format('give_as(pa, true)'))], out_of_it),
        ('kept past the tree\'s own function, with readers let in', [(TREE, inside, after.format('frames.free_kept(pa)'))], out_of_it),
        ('a new site that keeps', [(TREE, anon, anon + '    give_as(pa, true)\n')], ['(b) tree.anon: 1 give sites (line', '0 declared']),
        ('a new site that keeps, past the tree\'s own function', [(TREE, anon, anon + '    frames.free_kept(pa)\n')], ['(b) tree.anon: 1 give sites (line', '0 declared']),
        ('no bars (the parent)', [(TREE, 'fn bar_readers(i: u64) {\n    put_bar(i, 1)\n    sched.readers_gone()\n}\n', '')],
         ['(a) kernel/tree has no bar_readers']),
        ('the wait before the mark', [(TREE, '    put_bar(i, 1)\n    sched.readers_gone()\n', '    sched.readers_gone()\n    put_bar(i, 1)\n')],
         ['(a) tree.bar_readers does not mark the inode and then wait']),
        ('no wait', [(TREE, '    sched.readers_gone()\n', '')], ['(a) tree.bar_readers does not mark the inode and then wait']),
        ('a mark written elsewhere', [(TREE, anon, anon + '    put_bar(i, 0)\n')], ['(a) tree.anon writes a mark itself']),
        ('a new write site', [(TREE, anon, anon + '    give(pa)\n')], ['(b) tree.anon: 1 give sites (line', '0 declared']),
        ('a new function that writes', [(TREE, anon, 'fn shrink(i: u64) {\n    ip(i, I_SIZE, 0)\n}\n' + anon)],
         ['(b) tree.shrink: 1 I_SIZE sites']),
        ('a word a read uses, by its other name', [(TREE, anon, anon + '    ip(i, I_SHARED, 0)\n')], ['(b) tree.anon: 1 I_SHARED sites']),
        ('a word no read uses', [(TREE, anon, anon + '    ip(i, I_NLINK, 0)\n')], []),
        ('a word named by no constant', [(TREE, anon, anon + '    ip(i, w, 0)\n')], ['(b) tree.anon: 1 word sites']),
        ('a word by its number', [(TREE, anon, anon + '    ip(i, 1, 0)\n')], ['(b) tree.anon: 1 word sites']),
        ('an inode that is not a plain name', [(TREE, anon, anon + '    ip(rd32(r) - 1, I_SIZE, 0)\n')], ['(b) tree.anon: 2 I_SIZE sites']),
        ('a word with no number', [(TREE, 'const I_SIZE: u64 = 1\n', '')], ['(b) kernel/tree has no number for I_SIZE']),
        ('a declared site gone', [(TREE, anon + '    ip(i, I_SIZE, 0)\n', anon)],
         ['(b) tree.anon: 0 I_SIZE sites (line nowhere), 1 declared']),
        ('the bar taken off a free', [(TREE, free + '    ip(i, I_MODE, 0)\n    put_side(i, 0)\n    unbar_readers(i)\n',
                                       'fn inode_free(i: u64) {\n    ip(i, I_MODE, 0)\n    put_side(i, 0)\n')],
         ['(b) tree.inode_free: I_MODE at line', 'is not between bar_readers and unbar_readers']),
        ('a barred helper called bare', [(TREE, anon, anon + '    free_leaves(i)\n')],
         ['(b) tree.anon: free_leaves, whose writes need readers barred']),
        ('a truncate with readers let in', [(TREE, anon, anon + '    vtruncate(i)\n')],
         ['(b) tree.anon: vtruncate, whose writes need readers barred']),
        ('a write with readers let in', [(TREE, '    bar_readers(i)\n    write_barred(i)\n', '    write_barred(i)\n    bar_readers(i)\n')],
         ['(b) tree.write: write_barred, whose writes need readers barred']),
        ('a return inside', [(TREE, free, free + '    if i == 0 { return }\n')], ['(c) tree.inode_free: a return at line']),
        ('never undone', [(TREE, tail, '    ip(i, I_MODE, 0)\n    put_side(i, 0)\n}\nfn mark_page')], ['(c) tree.inode_free: bar_readers at line']),
        ('another inode let in', [(TREE, tail, tail.replace('unbar_readers(i)', 'unbar_readers(j)'))],
         ['(c) tree.inode_free: unbar_readers(j)']),
        ('the lock given back while barred', [(TREE, free, free + '    block.gap(i)\n')],
         ['(d) tree.inode_free: line', 'block.gap']),
        ('given back through a helper', [(TREE, anon, 'fn helper(i: u64) {\n    block.gap(i)\n}\n' + anon),
                                         (TREE, free, free + '    helper(i)\n')],
         ['(d) tree.inode_free: line', 'tree.helper -> block.gap']),
        ('a disk asked under the lock is no fault', [(TREE, free, free + '    block.get(i)\n')], []),
        ('no descriptor sequence (the parent)', [(FILES, '    put(a, A_FDSEQ, get(a, A_FDSEQ) + 1)\n', '')], ['(e) files.install stores']),
        ('the sequence moved once', [(FILES, last, '    put(a, fdw(fd, D_NODE), 2)\n')], ['(e) files.install stores']),
        ('a word after the sequence', [(FILES, last, '    put(a, A_FDSEQ, get(a, A_FDSEQ) + 1)\n    put(a, fdw(fd, D_NODE), 2)\n')],
         ['(e) files.install stores']),
        ('a kind stored elsewhere', [(FILES, 'fn set_status(a: u64, fd: u64) {\n', 'fn set_status(a: u64, fd: u64) {\n    put(a, fdw(fd, D_KIND), 1)\n')],
         ['(e) files.set_status stores a descriptor\'s kind']),
        ('flags stored elsewhere', [(FILES, 'fn set_status(', 'fn set_other(')], ['(e) files.set_other stores a descriptor\'s flags']),
        ('the sequence stored atomically', [(FILES, 'put(a, A_FDSEQ, ', 'put_seq(a, ')], []),
        ('exec does not wait (the parent)', [(SCHED, '    readers_gone()\n', '')], ['(e) sched.exec_alone moves']),
        ('exec waits too late', [(SCHED, '    readers_gone()\n    move_area(1)\n', '    move_area(1)\n    readers_gone()\n')],
         ['(e) sched.exec_alone moves']),
    ]
    bad = 0
    for name, edits, want in cases:
        files = good()
        for path, old, new in edits:
            assert old in files[path], (name, old)
            files[path] = files[path].replace(old, new)
        d = tempfile.mkdtemp(prefix='tree-bar-')
        try:
            for rel, text in files.items():
                p = pathlib.Path(d, rel)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            why, _count = evaluate(d)
        finally:
            shutil.rmtree(d)
        text = '; '.join(why)
        # a red case is red for its own reasons: every wanted text there, and no other clause
        letters = {w[:3] for w in want if w.startswith('(')}
        ok = not why if not want else all(w in text for w in want) and all(w[:3] in letters for w in why)
        if not ok:
            bad += 1
            print(f'FAIL TREE-BAR-SELFTEST {name}: got {text or "green"}, want {want or "green"}')
    print(f'{"FAIL" if bad else "PASS"} TREE-BAR-SELFTEST: {len(cases) - bad} of {len(cases)} cases')
    return 1 if bad else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(selftest() if sys.argv[1] == '--selftest' else rows(sys.argv[1]))
