#!/usr/bin/env python3
"""READ-SHARED-STATIC: the words that decide which page a read before the lock copies, and how long that page lives, are
atomic on both sides. Two families, both stored on one processor while a read on another may load them:
  a file's page index (kernel/tree): the root, a table's entries and a page's marks. A finished page is shown by one
      store, and the read that loads that store must see the page's bytes: release and acquire. A page is taken away only
      with readers barred, but its marks change under them;
  the open permit (kernel/percpu's RP_WORD) and the count of permits ended (RP_SECTIONS). A writer raises an inode's bar and
      then asks whether a permit is open; a reader opens its permit and then asks for the bar. One of the two must see the
      other, so all four are sequentially consistent; and a writer that finds a permit closed must see every load made
      inside it as done: the close and the count are stored with release or stronger and loaded with acquire or stronger.
The rules, from the source alone:
  (a) kernel/tree's rd_now and ig_now load with acquire, wr_now and ip_now store with release, and I_ROOT is stored by ip_now
      alone; every store in a frame that is not wr_now's is in PLAIN, with why no read before the lock can meet it;
  (b) leaf_at finds a page's word by ig_now and rd_now, and ready_page loads that word once, by rd_now;
  (c) RP_WORD and RP_SECTIONS are named in kernel/percpu's accessors and in kernel/sched's three permit functions alone;
      `permit` loads the word sequentially consistent, `sections` acquires, `put_sections` releases; readers_gone fences, then
      asks `permit`, and waits on `permit` and `sections`; bar_word is stored and loaded sequentially consistent.
What it cannot see: an address computed outside these forms, and the threads' own words that a permit is refused by.
  read-shared.py ROOT        the row for a checkout (exit 1 when red)
  read-shared.py --selftest  each clause red and green on synthetic trees
No other kernel's source is read; the rules are this project's own."""
import collections
import pathlib
import re
import runpy
import shutil
import sys
import tempfile

parse = runpy.run_path(str(pathlib.Path(__file__).with_name('fs-census.py')))['parse']
LOAD, STORE = r'\.atomic_load\(Order\.(?:acquire|seq_cst)\)', r'\.atomic_store\(v, Order\.(?:release|seq_cst)\)'
SC_LOAD = r'\.atomic_load\(Order\.seq_cst\)'
# function -> how many plain stores in a frame it has: none is an index word a read before the lock can load
PLAIN = {'ip': 1,          # an inode's word: which of them may race is TREE-BAR's
         'put_vf': 1,      # the volume records' page
         'page_take': 1, 'place_take': 1, 'place_free': 1, 'vmark': 1,  # the head of a page of records, which no such read asks
         'set_add': 1, 'set_del': 1,  # the sets of those pages, the same
         'frame_for': 1,   # a new table's first entry, before the root names the table
         'install_run': 1, # the same
         'fill_run': 1,    # a list of frames no file has yet
         'vrec': 1, 'unhash': 1, 'vroot_new': 1}  # the hash of volume records
PERMITS = {('percpu', 'permit'), ('percpu', 'sections'), ('percpu', 'put_sections'), ('percpu', 'revoke'),
           ('sched', 'permit_open'), ('sched', 'permit_commit'), ('sched', 'permit_close')}


def text(fns, key):
    return '\n'.join(c for _n, c in fns[key][2][1:]) if key in fns else ''


def atomic(fns, key, order, clause, why):
    t = text(fns, key)
    if not re.search(order, t) or 'volatile' in t:
        why.append(f'({clause}) {key[0]}.{key[1]} is not the atomic access it has to be')


def clause_a(fns, why):
    for name, order in (('rd_now', LOAD), ('ig_now', r'\brd_now\('), ('wr_now', STORE), ('ip_now', r'\bwr_now\(')):
        atomic(fns, ('tree', name), order, 'a', why)
    plain = collections.Counter()
    for key in sorted(fns):
        if key[0] != 'tree' or fns[key][0] != 'kernel/tree/tree.lu':
            continue
        for line, c in fns[key][2][1:]:
            plain[key[1]] += len(re.findall(r'(?<![\w.])wr\(', c))
            if re.search(r'(?<![\w.])ip\([^,]+, I_ROOT,', c):
                why.append(f'(a) tree.{key[1]}: I_ROOT stored by ip, line {line}')
    for name in sorted(set(plain) | set(PLAIN)):
        if plain[name] != PLAIN.get(name, 0) and (plain[name] or name in PLAIN):
            why.append(f'(a) tree.{name}: {plain[name]} plain stores in a frame, {PLAIN.get(name, 0)} declared')


def clause_b(fns, why):
    t = text(fns, ('tree', 'leaf_at'))
    if not re.search(r'let root = ig_now\(i, I_ROOT\)', t) or not re.search(r'let mid = rd_now\(', t) or re.search(r'(?<![\w.])rd\(', t):
        why.append('(b) tree.leaf_at does not find a page\'s word by atomic loads')
    t = text(fns, ('tree', 'ready_page'))
    if len(re.findall(r'rd_now\(at\)', t)) != 1 or re.search(r'(?<![\w.])(?:rd|frame_of)\(', t):
        why.append('(b) tree.ready_page does not load the page\'s word once, by rd_now')


def clause_c(fns, why):
    atomic(fns, ('percpu', 'permit'), r'RP_WORD.*' + SC_LOAD, 'c', why)
    atomic(fns, ('percpu', 'sections'), r'RP_SECTIONS.*' + LOAD, 'c', why)
    atomic(fns, ('percpu', 'put_sections'), r'RP_SECTIONS.*' + STORE, 'c', why)
    atomic(fns, ('tree', 'barred'), SC_LOAD, 'c', why)
    atomic(fns, ('tree', 'put_bar'), r'\.atomic_store\(\w+, Order\.seq_cst\)', 'c', why)
    atomic(fns, ('sched', 'permit_open'), r'RP_WORD.*\.atomic_store\(.*Order\.seq_cst\)', 'c', why)
    for key in sorted(fns):
        for line, c in fns[key][2][1:]:
            if re.search(r'\bRP_(?:WORD|SECTIONS)\b', c) and key not in PERMITS:
                why.append(f'(c) {key[0]}.{key[1]} names a permit\'s word itself, line {line}')
    t = text(fns, ('sched', 'readers_gone'))
    fence, first, loop = t.find('percpu.fence()'), t.find('percpu.permit(r)'), t.find('while percpu.permit(r)')
    if not 0 <= fence < first < loop or 'percpu.sections(r) == n' not in t[loop:]:
        why.append('(c) sched.readers_gone does not fence, ask for the permit, and wait on it and its count')


def evaluate(root):
    fns, _decl = parse(root)
    why = []
    clause_a(fns, why)
    clause_b(fns, why)
    clause_c(fns, why)
    return why


def row(root):
    why = evaluate(root)
    print('FAIL READ-SHARED-STATIC: ' + '; '.join(why) if why else
          'PASS READ-SHARED-STATIC: a file\'s page index and marks, and the open permits and their count, are atomic wherever a read before '
          f'the lock and a writer may meet; {sum(PLAIN.values())} plain stores in kernel/tree\'s frames, none of them such a word')
    return 1 if why else 0


# --- the self-test: a synthetic tree, green, and each clause seen red on it ----------------------------------------------
TREE, PERCPU, SCHED = 'kernel/tree/tree.lu', 'kernel/percpu/percpu.lu', 'kernel/sched/sched.lu'
GOOD = {TREE: '''fn rd_now(a: u64) -> u64 {
    unsafe { (a as *u64).atomic_load(Order.acquire) }
}
fn wr_now(a: u64, v: u64) {
    unsafe { (a as *u64).atomic_store(v, Order.release) }
}
fn ig_now(i: u64, w: u64) -> u64 {
    rd_now(iaddr(i) + w * 8)
}
fn ip_now(i: u64, w: u64, v: u64) {
    wr_now(iaddr(i) + w * 8, v)
}
fn put_bar(i: u64, n: u64) {
    unsafe { bar_word(i).atomic_store(n, Order.seq_cst) }
}
pub fn barred(i: u64) -> bool {
    unsafe { bar_word(i).atomic_load(Order.seq_cst) != 0 }
}
fn leaf_at(i: u64, pg: u64) -> u64 {
    let root = ig_now(i, I_ROOT)
    let mid = rd_now(root + hh() + (pg / PTRS) * 8)
    mid + hh() + (pg % PTRS) * 8
}
fn ready_page(i: u64, pg: u64) -> u64 {
    let at = leaf_at(i, pg)
    let leaf = rd_now(at)
    leaf & FRAME_MASK
}
fn mark_page(i: u64, tag: u64) {
    let at = leaf_at(i, 0)
    wr_now(at, rd(at) | tag)
}
fn cut(i: u64) {
    ip_now(i, I_ROOT, 0)
}
''' + ''.join(f'fn {k}(a: u64) {{\n' + '    wr(a, 0)\n' * n + '}\n' for k, n in PLAIN.items()), PERCPU: '''pub fn permit(rec: u64) -> u64 {
    unsafe { ((rec + RP_WORD) as *u64).atomic_load(Order.seq_cst) }
}
pub fn sections(rec: u64) -> u64 {
    unsafe { ((rec + RP_SECTIONS) as *u64).atomic_load(Order.acquire) }
}
pub fn put_sections(rec: u64, v: u64) {
    unsafe { ((rec + RP_SECTIONS) as *u64).atomic_store(v, Order.release) }
}
''', SCHED: '''pub fn permit_open() -> u64 {
    unsafe { ((percpu.mine() + percpu.RP_WORD) as *u64).atomic_store(5, Order.seq_cst) }
    1
}
fn section_ended() {
    percpu.put_sections(r, percpu.sections(r) + 1)
}
pub fn readers_gone() {
    percpu.fence()
    if percpu.permit(r) != 0 {
        let n = percpu.sections(r)
        while percpu.permit(r) != 0 && percpu.sections(r) == n {
            sync.relax()
        }
    }
}
'''}


def selftest():
    cases = [
        ('green', [], ''),
        ('the index loaded volatile (the parent)', [(TREE, '.atomic_load(Order.acquire) }\n}\nfn wr_now', '.read_volatile() }\n}\nfn wr_now')], '(a) tree.rd_now'),
        ('a relaxed store of a page', [(TREE, 'atomic_store(v, Order.release)', 'atomic_store(v, Order.relaxed)')], '(a) tree.wr_now'),
        ('a mark stored plain (the parent)', [(TREE, '    wr_now(at, rd(at) | tag)\n', '    wr(at, rd(at) | tag)\n')], '(a) tree.mark_page: 1 plain stores in a frame, 0 declared'),
        ('a declared plain store gone', [(TREE, 'fn vrec(a: u64) {\n    wr(a, 0)\n', 'fn vrec(a: u64) {\n')], '(a) tree.vrec: 0 plain stores in a frame, 1 declared'),
        ('the root stored plain (the parent)', [(TREE, 'ip_now(i, I_ROOT, 0)', 'ip(i, I_ROOT, 0)')], '(a) tree.cut: I_ROOT stored by ip'),
        ('the root loaded plain', [(TREE, 'let root = ig_now(', 'let root = ig(')], '(b) tree.leaf_at'),
        ('a table entry loaded plain', [(TREE, 'let mid = rd_now(', 'let mid = rd(')], '(b) tree.leaf_at'),
        ('the page word loaded twice', [(TREE, '    leaf & FRAME_MASK\n', '    if rd_now(at) & REFERENCED == 0 { return 0 }\n    leaf & FRAME_MASK\n')], '(b) tree.ready_page'),
        ('the page word loaded plain', [(TREE, 'let leaf = rd_now(at)', 'let leaf = rd(at)')], '(b) tree.ready_page'),
        ('the permit loaded volatile (the parent)', [(PERCPU, '.atomic_load(Order.seq_cst)', '.read_volatile()')], '(c) percpu.permit'),
        ('the permit only acquired', [(PERCPU, 'atomic_load(Order.seq_cst)', 'atomic_load(Order.acquire)')], '(c) percpu.permit'),
        ('the count stored relaxed', [(PERCPU, 'atomic_store(v, Order.release)', 'atomic_store(v, Order.relaxed)')], '(c) percpu.put_sections'),
        ('the count loaded relaxed', [(PERCPU, 'atomic_load(Order.acquire)', 'atomic_load(Order.relaxed)')], '(c) percpu.sections'),
        ('a permit read by get (the parent)', [(SCHED, '        while percpu.permit(r) != 0', '        let w = percpu.get(r, percpu.RP_WORD)\n        while percpu.permit(r) != 0')], '(c) sched.readers_gone names'),
        ('no fence', [(SCHED, '    percpu.fence()\n', '')], '(c) sched.readers_gone does not fence'),
        ('the count not watched', [(SCHED, ' && percpu.sections(r) == n', '')], '(c) sched.readers_gone does not fence'),
        ('the bar only acquired', [(TREE, 'bar_word(i).atomic_load(Order.seq_cst)', 'bar_word(i).atomic_load(Order.acquire)')], '(c) tree.barred'),
        ('the permit opened with release', [(SCHED, 'atomic_store(5, Order.seq_cst)', 'atomic_store(5, Order.release)')], '(c) sched.permit_open'),
    ]
    bad = 0
    for name, edits, want in cases:
        files = dict(GOOD)
        for path, old, new in edits:
            assert files[path].count(old) >= 1, (name, old)
            files[path] = files[path].replace(old, new, 1)
        d = tempfile.mkdtemp(prefix='read-shared-')
        try:
            for rel, s in files.items():
                p = pathlib.Path(d, rel)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(s)
            why = evaluate(d)
        finally:
            shutil.rmtree(d)
        if not (not why if not want else any(want in w for w in why) and all(w[:3] == want[:3] for w in why)):
            bad += 1
            print(f'FAIL READ-SHARED-STATIC-SELFTEST {name}: got {"; ".join(why) or "green"}, want {want or "green"}')
    print(f'{"FAIL" if bad else "PASS"} READ-SHARED-STATIC-SELFTEST: {len(cases) - bad} of {len(cases)} cases')
    return 1 if bad else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(selftest() if sys.argv[1] == '--selftest' else row(sys.argv[1]))
