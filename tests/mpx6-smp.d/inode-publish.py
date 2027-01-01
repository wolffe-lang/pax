#!/usr/bin/env python3
"""READ-INODE-PUBLISH-STATIC: a read answered before the kernel lock meets an inode only once it is whole.
Such a read finds its inode's number in a descriptor and never asks the lock, so two words written on other processors
decide whether what it finds is there: the first number never used (kernel/tree's S_NEXT), which says how far the inode
table reaches, and the descriptor table's sequence word (kernel/files' A_FDSEQ), which says a descriptor is whole.
S_NEXT does not publish an inode: it moves before the new record's first store, because every store of a record goes
through a number below it. What publishes the inode is the sequence word's even store, made after all of it. A reader
that finds the descriptor has therefore the record, its table's frame and an S_NEXT above its number. The rules, from
the source alone:
  (a) S_NEXT's word has one name: no other S_ constant of kernel/tree has its number, every call of the state words'
      accessors names its word, and pax_tree_state is touched by those accessors alone, in boot/ only reserved;
  (b) every load of S_NEXT is st_now's (atomic, acquire or stronger) and its store put_st_now's (release or stronger);
  (c) it has one store, in page_take: one page of numbers more than it was, and only when the page taken lies past every
      other, so it never falls; after the page's address leads to its frame. A record is given out by place_take, from a
      page that was so taken, and inode_for stores nothing in it before;
  (d) install stores a descriptor's four words with put_now (release or stronger) between an odd and an even put_seq;
      every other store of one is put_now's; read_node loads the sequence word, then the words, then the sequence word
      again, all with now_at (acquire or stronger), and refuses one that is odd or has moved.
  (e) kernel/tree's read_ready asks a volume file's I_VW one question: whether the word is whole VW_TAG, held and no access time
      due. `vwords` clears that word before it waits for readers, so a second load inside one read can find 0 after a
      first that said due, and 0 has no due bit: the read would be answered and owe its access time for good.
What it cannot see: an address computed outside these forms, and that an inode is whole before its first install, which
READ-INODE-PUBLISH watches in a boot.
  inode-publish.py ROOT        the row for a checkout (exit 1 when red)
  inode-publish.py --selftest  each clause red and green on synthetic trees
No other kernel's source is read; the rules are this project's own."""
import pathlib
import re
import runpy
import shutil
import sys
import tempfile

parse = runpy.run_path(str(pathlib.Path(__file__).with_name('fs-census.py')))['parse']
STATE = {'st', 'put_st', 'st_now', 'put_st_now'}
WORD = re.compile(r'(?<![\w.])(st|put_st|st_now|put_st_now)\(\s*([^,()]*(?:\([^()]*\))?[^,()]*)')
LOADS, STORES = r'\.atomic_load\(Order\.(?:acquire|seq_cst)\)', r'\.atomic_store\(v, Order\.(?:release|seq_cst)\)'
D_STORE = re.compile(r'(?<![\w.])(\w+)\(\w+, fdw\([^)]*, (D_\w+)\), ')


def text(fns, key):
    return '\n'.join(c for _n, c in fns[key][2][1:]) if key in fns else ''


def accessor(fns, key, order, why, clause):
    t = text(fns, key)
    if not re.search(order, t) or 'volatile' in t:
        why.append(f'({clause}) {key[0]}.{key[1]} is not the one atomic access it has to be')


def clause_a(root, fns, decl, why):
    consts = decl.get('tree', {}).get('consts', {})
    number = {k: v[1].split()[0] for k, v in consts.items() if k.startswith('S_') and v[1].split()[:1]}
    n = number.get('S_NEXT')
    if n is None:
        why.append('(a) kernel/tree has no S_NEXT')
        return
    for k in sorted(number):
        if k != 'S_NEXT' and number[k] == n and k in state_names(fns):
            why.append(f'(a) tree.{k} names S_NEXT\'s word')
    for key in sorted(fns):
        rel, _line, body = fns[key]
        for line, c in body[1:]:
            if 'pax_tree_state' in c and not (key[0] == 'tree' and key[1] in STATE):
                why.append(f'(a) {key[0]}.{key[1]} reaches pax_tree_state itself, line {line}')
            if key[0] == 'tree' and rel == 'kernel/tree/tree.lu' and key[1] not in STATE:
                for m in WORD.finditer(c):
                    if m[2].strip() not in number:
                        why.append(f'(a) tree.{key[1]}: {m[1]} of a word with no name, `{m[2].strip()}`, line {line}')
    for f in sorted(pathlib.Path(root, 'boot').glob('*.S')):
        src = re.sub(r'/\*.*?\*/', lambda m: '\n' * m[0].count('\n'), f.read_text(errors='replace'), flags=re.S)
        for i, c in enumerate(src.splitlines(), 1):
            if 'pax_tree_state' in c and not re.fullmatch(r'\s*(?:\.globl\s+pax_tree_state|pax_tree_state:)\s*', c):
                why.append(f'(a) boot/{f.name} line {i} reaches pax_tree_state')


def state_names(fns):
    return {m[2].strip() for key in fns if key[0] == 'tree' for _n, c in fns[key][2][1:] for m in WORD.finditer(c)}


def clause_b(fns, why):
    accessor(fns, ('tree', 'st_now'), LOADS, why, 'b')
    accessor(fns, ('tree', 'put_st_now'), STORES, why, 'b')
    for key in sorted(fns):
        if key[0] == 'tree':
            for line, c in fns[key][2][1:]:
                for m in WORD.finditer(c):
                    if m[2].strip() == 'S_NEXT' and not m[1].endswith('_now'):
                        why.append(f'(b) tree.{key[1]}: {m[1]} of S_NEXT, line {line}, is not atomic')


def clause_c(fns, why):
    stores = [key[1] for key in sorted(fns) if key[0] == 'tree' for _n, c in fns[key][2][1:]
              for _m in re.finditer(r'(?<![\w.])put_st(?:_now)?\(S_NEXT,', c)]
    if stores != ['page_take']:
        why.append(f'(c) S_NEXT is stored in {" ".join(stores) or "no function"}: once, in page_take, wanted')
        return
    t = text(fns, ('tree', 'page_take'))
    pages = re.search(r'let pages = st_now\(S_NEXT\) / NUM\n', t)
    there = re.search(r'if !table_page\(page_va\(p\), over\) \{ return NONE \}', t)
    raise_ = re.search(r'if p == pages \{ put_st_now\(S_NEXT, \(p \+ 1\) \* NUM\) \}', t)
    if not pages or not raise_ or re.search(r'(?<!\w)p (?:[-+]?=) ', t[there.end():raise_.start()] if there and raise_ else ''):
        why.append('(c) tree.page_take does not raise S_NEXT by the one page past every other')
        return
    if not there or not there.start() < raise_.start():
        why.append('(c) tree.page_take raises S_NEXT before the page is there')
    t = text(fns, ('tree', 'inode_for'))
    take = re.search(r'let i = place_take\(over\)\n\s*if i == NONE \{ return NONE \}', t)
    first = re.search(r'(?<![\w.])(?:ip|ip_now|put_side)\(i,', t)
    if not take or not first or not take.end() <= first.start():
        why.append('(c) tree.inode_for stores a record before it has its place')


def clause_d(fns, why):
    accessor(fns, ('files', 'now_at'), LOADS, why, 'd')
    accessor(fns, ('files', 'put_now'), STORES, why, 'd')
    accessor(fns, ('files', 'put_seq'), r'\.atomic_store\(v, Order\.seq_cst\)', why, 'd')
    for key in sorted(fns):
        if key[0] == 'files':
            for line, c in fns[key][2][1:]:
                for m in D_STORE.finditer(c):
                    if m[1] != 'put_now':
                        why.append(f'(d) files.{key[1]}: {m[1]} of {m[2]}, line {line}, is not atomic')
    t = text(fns, ('files', 'install'))
    odd, even = t.find('put_seq(a, q + 1)'), t.find('put_seq(a, q + 2)')
    at = {m[2]: m.start() for m in D_STORE.finditer(t)}
    if set(at) != {'D_KIND', 'D_NODE', 'D_OF', 'D_FLAGS'} or not 0 <= odd < min(at.values()) or not max(at.values()) < even:
        why.append('(d) files.install does not store the four words between an odd and an even sequence')
    t = text(fns, ('files', 'read_node'))
    first = re.search(r'let s = now_at\(a, A_FDSEQ\)', t)
    words = [m.start() for m in re.finditer(r'now_at\(a, fdw\(fd, D_\w+\)\)', t)]
    again = re.search(r'if s % 2 != 0 \|\| now_at\(a, A_FDSEQ\) != s \{\s*return tree\.NONE', t)
    if not first or not words or not again or not first.start() < words[0] or not words[-1] < again.start() or 'get(a' in t:
        why.append('(d) files.read_node does not read the sequence word before and after the words, or takes one that moved')


def clause_e(fns, why):
    t = text(fns, ('tree', 'read_ready'))
    if t.count('I_VW') != 1 or not re.search(r'\|\| ig_now\(i, I_VW\) != VW_TAG \|\| !vheld\(i\) \{', t):
        why.append('(e) tree.read_ready does not decide on I_VW by one load of the whole word, before vheld')


def evaluate(root):
    fns, decl = parse(root)
    why = []
    clause_a(root, fns, decl, why)
    clause_b(fns, why)
    clause_c(fns, why)
    clause_d(fns, why)
    clause_e(fns, why)
    return why


def row(root):
    why = evaluate(root)
    print('FAIL READ-INODE-PUBLISH-STATIC: ' + '; '.join(why) if why else
          'PASS READ-INODE-PUBLISH-STATIC: the first number past the table has one name, atomic loads and one store, which only raises it, after '
          'the table reaches there; a descriptor is stored whole between an odd and an even sequence, and read between two loads of it; '
          'whether an access time is due is read once')
    return 1 if why else 0


# --- the self-test: a synthetic tree, green, and each clause seen red on it ----------------------------------------------
TREE, FILES, BOOT = 'kernel/tree/tree.lu', 'kernel/files/files.lu', 'boot/tree.S'
GOOD = {TREE: '''extern "c" let pax_tree_state: *u64
const S_LIVE: u64 = 5
const S_NEXT: u64 = 6
const S_TABLE: u64 = 7
const SD_BIT: u64 = 6
fn st(i: u64) -> u64 {
    unsafe { ((pax_tree_state as u64 + i * 8) as *u64).read_volatile() }
}
fn put_st(i: u64, v: u64) {
    unsafe { ((pax_tree_state as u64 + i * 8) as *u64).write_volatile(v) }
}
fn st_now(i: u64) -> u64 {
    unsafe { ((pax_tree_state as u64 + i * 8) as *u64).atomic_load(Order.acquire) }
}
fn put_st_now(i: u64, v: u64) {
    unsafe { ((pax_tree_state as u64 + i * 8) as *u64).atomic_store(v, Order.release) }
}
fn known(i: u64) {
    if i >= st_now(S_NEXT) { panic.fail("tree: no inode", i) }
}
pub fn read_ready(i: u64, off: u64, n: u64) -> (u64, u64, u64) {
    if barred(i) || !on_volume(i) || !is_regular(i) || ig_now(i, I_VW) != VW_TAG || !vheld(i) {
        return (0, 0, 0)
    }
    (n, off, 0)
}
fn page_take(over: bool) -> u64 {
    let pages = st_now(S_NEXT) / NUM
    var p = set_next(SET_GONE, 0)
    if p == NONE { p = pages }
    if !table_page(page_va(p), over) { return NONE }
    if p == pages { put_st_now(S_NEXT, (p + 1) * NUM) } else { set_del(SET_GONE, p) }
    p
}
fn inode_for(mode: u64, over: bool) -> u64 {
    let i = place_take(over)
    if i == NONE { return NONE }
    ip_now(i, I_MODE, mode)
    put_st(S_LIVE, st(S_LIVE) + 1)
    i
}
fn inode_free(i: u64) {
    place_free(i)
}
''', FILES: '''fn now_at(a: u64, i: u64) -> u64 {
    unsafe { ((a + i * 8) as *u64).atomic_load(Order.acquire) }
}
fn put_now(a: u64, i: u64, v: u64) {
    unsafe { ((a + i * 8) as *u64).atomic_store(v, Order.release) }
}
fn put_seq(a: u64, v: u64) {
    unsafe { ((a + A_FDSEQ * 8) as *u64).atomic_store(v, Order.seq_cst) }
}
pub fn read_node(a: u64, fd: u64) -> u64 {
    let s = now_at(a, A_FDSEQ)
    let k = now_at(a, fdw(fd, D_KIND))
    let n = now_at(a, fdw(fd, D_NODE))
    if s % 2 != 0 || now_at(a, A_FDSEQ) != s {
        return tree.NONE
    }
    rf(n)
}
fn install(a: u64, fd: u64, k: u64, node: u64, o: u64, flags: u64) {
    let q = get(a, A_FDSEQ)
    put_seq(a, q + 1)
    put_now(a, fdw(fd, D_KIND), k)
    put_now(a, fdw(fd, D_NODE), node)
    put_now(a, fdw(fd, D_OF), o)
    put_now(a, fdw(fd, D_FLAGS), flags)
    put_seq(a, q + 2)
}
fn set_status(a: u64, fd: u64) {
    put_now(a, fdw(fd, D_FLAGS), 1)
}
''', BOOT: '''/* pax_tree_state: the tree's words */
        .globl pax_tree_state
pax_tree_state:
        .zero 256
'''}


def selftest():
    there = '    if !table_page(page_va(p), over) { return NONE }\n'
    up = '    if p == pages { put_st_now(S_NEXT, (p + 1) * NUM) } else { set_del(SET_GONE, p) }\n'
    free = 'fn inode_free(i: u64) {\n'
    cases = [
        ('green', [], ''),
        ('the bound under another name', [(TREE, 'const S_TABLE', 'const S_HIGH: u64 = 6\nconst S_TABLE'), (TREE, free, free + '    put_st(S_HIGH, 0)\n')],
         "(a) tree.S_HIGH names S_NEXT's word"),
        ('a word given by its number', [(TREE, free, free + '    put_st(6, 0)\n')], '(a) tree.inode_free: put_st of a word with no name, `6`'),
        ('a word given by a variable', [(TREE, free, free + '    put_st(i, 0)\n')], '(a) tree.inode_free: put_st of a word with no name, `i`'),
        ('the words cleared from elsewhere', [(TREE, free, free + '    zero(pax_tree_state as u64, 256)\n')], '(a) tree.inode_free reaches pax_tree_state itself'),
        ('the words written in assembly', [(BOOT, '        .zero 256\n', '        .zero 256\n        movq $0, pax_tree_state+48(%rip)\n')], '(a) boot/tree.S line 5 reaches'),
        ('a volatile load of the bound (the parent)', [(TREE, 'if i >= st_now(S_NEXT)', 'if i >= st(S_NEXT)')], '(b) tree.known: st of S_NEXT'),
        ('the load made volatile inside', [(TREE, '.atomic_load(Order.acquire)', '.read_volatile()')], '(b) tree.st_now is not'),
        ('a relaxed load', [(TREE, 'atomic_load(Order.acquire)', 'atomic_load(Order.relaxed)')], '(b) tree.st_now is not'),
        ('a relaxed store', [(TREE, 'atomic_store(v, Order.release)', 'atomic_store(v, Order.relaxed)')], '(b) tree.put_st_now is not'),
        ('raised before the table reaches there', [(TREE, there + up, up + there)], '(c) tree.page_take raises S_NEXT before the page'),
        ('raised for a page taken again', [(TREE, up, '    put_st_now(S_NEXT, (p + 1) * NUM)\n')], '(c) tree.page_take does not raise'),
        ('lowered when a record goes', [(TREE, free, free + '    put_st_now(S_NEXT, i)\n')], '(c) S_NEXT is stored in inode_free page_take'),
        ('raised to another number', [(TREE, '(p + 1) * NUM', 'p * NUM')], '(c) tree.page_take does not raise'),
        ('the page changed on the way', [(TREE, up, '    p -= 1\n' + up)], '(c) tree.page_take does not raise'),
        ('the page not asked for', [(TREE, there, '')], '(c) tree.page_take raises S_NEXT before the page'),
        ('a record written before it has its place', [(TREE, '    let i = place_take(over)\n', '    ip(i, I_MODE, 0)\n    let i = place_take(over)\n')], '(c) tree.inode_for stores a record before'),
        ('a descriptor word stored volatile (the parent)', [(FILES, 'put_now(a, fdw(fd, D_NODE), node)', 'put(a, fdw(fd, D_NODE), node)')], '(d) files.install: put of D_NODE'),
        ('flags stored volatile elsewhere', [(FILES, 'put_now(a, fdw(fd, D_FLAGS), 1)', 'put(a, fdw(fd, D_FLAGS), 1)')], '(d) files.set_status: put of D_FLAGS'),
        ('a word stored after the even sequence', [(FILES, '    put_now(a, fdw(fd, D_OF), o)\n', ''), (FILES, '    put_seq(a, q + 2)\n', '    put_seq(a, q + 2)\n    put_now(a, fdw(fd, D_OF), o)\n')],
         '(d) files.install does not store the four words'),
        ('never made even', [(FILES, '    put_seq(a, q + 2)\n', '')], '(d) files.install does not store the four words'),
        ('no second load of the sequence', [(FILES, ' || now_at(a, A_FDSEQ) != s', '')], '(d) files.read_node does not read'),
        ('an odd sequence taken', [(FILES, 's % 2 != 0 || ', '')], '(d) files.read_node does not read'),
        ('a word read after the check', [(FILES, '    rf(n)\n', '    rf(now_at(a, fdw(fd, D_NODE)))\n')], '(d) files.read_node does not read'),
        ('the due bit loaded again (the parent)', [(TREE, 'ig_now(i, I_VW) != VW_TAG || !vheld(i)', '!vheld(i) || ig(i, I_VW) & VW_DUE != 0')], '(e) tree.read_ready'),
        ('the word asked twice', [(TREE, '    (n, off, 0)\n', '    if ig(i, I_VW) & VW_DUE != 0 { return (0, 0, 0) }\n    (n, off, 0)\n')], '(e) tree.read_ready'),
        ('the sequence stored weaker', [(FILES, 'atomic_store(v, Order.seq_cst)', 'atomic_store(v, Order.release)')], '(d) files.put_seq is not'),
    ]
    bad = 0
    for name, edits, want in cases:
        files = dict(GOOD)
        for path, old, new in edits:
            assert files[path].count(old) >= 1, (name, old)
            files[path] = files[path].replace(old, new, 1)
        d = tempfile.mkdtemp(prefix='inode-publish-')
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
            print(f'FAIL READ-INODE-PUBLISH-STATIC-SELFTEST {name}: got {"; ".join(why) or "green"}, want {want or "green"}')
    print(f'{"FAIL" if bad else "PASS"} READ-INODE-PUBLISH-STATIC-SELFTEST: {len(cases) - bad} of {len(cases)} cases')
    return 1 if bad else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(selftest() if sys.argv[1] == '--selftest' else row(sys.argv[1]))
