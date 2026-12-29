#!/usr/bin/env python3
"""link-seed.py: a kernel linked in a drawn order (tools/build-kernel --link-seed N, --relink OBJDIR) is the same program at other addresses.

  link-seed.py OBJDIR WORK SRC [--release]   the rows below for the kernel built in OBJDIR from SRC; every link is made under WORK, OBJDIR is only read
  link-seed.py --selftest                    the judge's own proof, LINK-SEED-DRAW and LINK-SEED-SCRIPT

  LINK-SEED-DRAW     the draw of a seed, held to values written here, so every machine and every Python draws alike; seed 0 draws nothing
  LINK-SEED-SCRIPT   the tree's own boot/kernel.ld takes a drawn order: only its .text line changes, and what that line puts last stays last. A change to
                     that line the draw cannot follow is red here, before any build
  LINK-SEED-ZERO     linked again with seed 0, the kernel is OBJDIR's own, byte for byte
  LINK-SEED-SAME     the same seed gives the same bytes, in another directory too
  LINK-SEED-DIFFERS  eight seeds give eight kernels; at least half of the functions over all eight, and a quarter in each, stand elsewhere in their 64-byte line than in
                     seed 0's (a shift is a multiple of 16 bytes, so an object keeps its place in the line one time in four, and a release kernel has eight objects)
  LINK-SEED-CODE     every object's code is in each of the eight byte for byte, but for the fields the linker writes (the object's own relocations name
                     them). Bytes and not a disassembly: a native function keeps its jump tables in its code. The runtime archive is not read
  LINK-SEED-RECORD   OUTDIR/NAME.link names the seed, the order and the gaps, and its digest is the ELF's as it lies there
  RELINK-REFUSES     no objects, one changed since, another tier, another commit, a seed that is no number: refused by name, and no kernel written

Whether a drawn kernel behaves as the built one is LINK-SEED-BEHAVES, which tests/mpx6-smp boots (the drawn kind).
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SEEDS = range(1, 9)
DRAWS = {0: ([], []), 1: ([6, 4, 1, 0, 2, 7, 5, 3], [224, 576, 32, 96, 704, 16, 320, 432, 1008]),
         4294967295: None}  # drawn, and held to the form alone


class Code:
    """One object's section of code: its bytes, the fields the linker writes in it, its symbols and which of them are functions."""
    def __init__(self, name, data, fields, symbols, functions):
        self.name, self.data, self.fields, self.symbols, self.functions = name, data, fields, symbols, functions


def elf(path):
    """(bytes, sections as (name, type, flags, address, offset, size, link, info), symbols as (name, type, section, value))"""
    b = Path(path).read_bytes()
    if b[:6] != b'\x7fELF\x02\x01':
        raise ValueError(f'{path}: not an ELF64 little-endian file')
    at, (size, n, names) = struct.unpack_from('<Q', b, 0x28)[0], struct.unpack_from('<HHH', b, 0x3a)
    raw = [struct.unpack_from('<IIQQQQIIQQ', b, at + i * size) for i in range(n)]
    text = lambda o: b[o:b.index(b'\0', o)].decode()
    secs = [(text(raw[names][4] + r[0]), *r[1:8]) for r in raw]
    syms = []
    for _, kind, _, _, off, size, link, _ in secs:
        if kind == 2:  # SHT_SYMTAB
            for o in range(off, off + size, 24):
                name, info, _, sec, value = struct.unpack_from('<IBBHQ', b, o)
                syms.append((text(secs[link][4] + name), info & 15, sec, value))
    return b, secs, syms


def codes(path):
    """The Code of every section of an object that holds any."""
    b, secs, syms = elf(path)
    out = []
    for i, (name, kind, flags, _, off, size, _, _) in enumerate(secs):
        if kind != 1 or not flags & 4 or not size:  # SHT_PROGBITS, SHF_EXECINSTR
            continue
        fields = [(o, 8 if t & 0xffffffff in (1, 24, 25) else 4) for _, k, _, _, ro, rs, _, info in secs if k == 4 and info == i  # SHT_RELA; the 8-byte relocations
                  for o, t in [struct.unpack_from('<QQ', b, x) for x in range(ro, ro + rs, 24)]]
        mine = [(n, t, v) for n, t, s, v in syms if s == i and n and t != 3]
        out.append(Code(f'{Path(path).name} {name}', b[off:off + size], fields, {n: v for n, _, v in mine}, sorted({v for _, t, v in mine if t == 2})))
    return out


class Image:
    """A linked kernel: where its symbols are, and the bytes at an address."""
    def __init__(self, path):
        b, secs, syms = elf(path)
        self.parts, self.where = [(a, b[o:o + z]) for _, k, f, a, o, z, _, _ in secs if k == 1 and f & 4], {}
        for n, _, _, v in syms:
            self.where.setdefault(n, set()).add(v)

    def at(self, a, n):
        return next((d[a - s:a - s + n] for s, d in self.parts if s <= a and a + n <= s + len(d)), b'')

    def base(self, c):
        """Where the section lies: the one address every symbol of it agrees on, or None."""
        got = None
        for n, v in c.symbols.items():
            here = {a - v for a in self.where.get(n, ())}
            got = here if got is None else got & here
        return got.pop() if got and len(got) == 1 else None


def blank(c, b):
    b = bytearray(b)
    for o, n in c.fields:
        b[o:o + n] = bytes(n)
    return b


def differ(cs, x, y):
    """What the sections `cs` of the one program have otherwise in kernel y than in kernel x, the fields the linker writes aside."""
    out = []
    for c in cs:
        i, j = x.base(c), y.base(c)
        if i is None or j is None:
            out.append(f'{c.name} is not found whole in {"the built" if i is None else "the drawn"} kernel')
            continue
        p, q = blank(c, x.at(i, len(c.data))), blank(c, y.at(j, len(c.data)))
        if len(p) != len(c.data) or p != q:
            k = next((k for k, (m, n) in enumerate(zip(p, q)) if m != n), min(len(p), len(q)))
            near = max(((v, n) for n, v in c.symbols.items() if v <= k), default=(0, '?'))[1]
            out.append(f'{c.name} differs at {k:#x}, in {near}')
    return out


def moved(cs, x, y):
    """How many functions stand at another place in their 64-byte line in y than in x, of how many."""
    n = sum(len(c.functions) for c in cs)
    return sum(len(c.functions) for c in cs if None in (x.base(c), y.base(c)) or (x.base(c) - y.base(c)) % 64), n


def draw(seed, n):
    """tools/link-seed.py's draw, as it prints it: the order, then the gaps."""
    p = subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'tools/link-seed.py'), 'draw', str(seed), str(n)], capture_output=True, text=True)
    if p.returncode:
        raise ValueError(f'tools/link-seed.py draw {seed}: exit {p.returncode}: {(p.stderr.strip().splitlines() or ["nothing said"])[-1]}')
    return tuple([int(x) for x in line.split()[1:]] for line in p.stdout.splitlines())


def row_draw():
    why = []
    for seed, want in DRAWS.items():
        try:
            got = draw(seed, 8)
        except ValueError as e:
            return [str(e)]
        if want is not None and got != tuple(want):
            why.append(f'seed {seed} draws {got}, {want} wanted')
        elif want is None and (sorted(got[0]) != list(range(8)) or len(got[1]) != 9 or any(g % 16 or not 16 <= g <= 1024 for g in got[1])):
            why.append(f'seed {seed} draws no order of eight with nine gaps of 16 to 1,024: {got}')
    return why


def row_script():
    text = (ROOT / 'boot/kernel.ld').read_text()
    line = [x for x in text.splitlines() if re.match(r'\s*\.text\s*:', x)]
    if len(line) != 1:
        return [f'boot/kernel.ld has {len(line)} .text lines']
    names = [f'k.c{i:02}.o' for i in range(8)]
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / 'drawn.ld'
        p = subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'tools/link-seed.py'), 'script', '1', str(ROOT / 'boot/kernel.ld'), str(out), *names], capture_output=True, text=True)
        if p.returncode:
            return [(p.stderr.strip().splitlines() or ['nothing said'])[-1]]
        drawn = out.read_text()
    before, after = text.split(line[0])
    if not drawn.startswith(before) or not drawn.endswith(after):
        return ['the script changes outside its .text line']
    body = drawn[len(before):len(drawn) - len(after)]
    want = re.findall(r'(?<![\w/])\*\([^)]*\)', line[0])
    why = [] if re.findall(r'(?<![\w/])\*\([^)]*\)', body) == want else [f'its .text ends otherwise than in {" ".join(want)}']
    order = [int(x) for x in re.findall(r'\*/k\.c(\d\d)\.o\(', body)]
    return why + ([] if order == DRAWS[1][0] else [f'seed 1 orders the objects {order}'])


class Kernel:
    def __init__(self, objs, work, src, flags):
        self.objs, self.work, self.src, self.flags, self.name = Path(objs), Path(work), src, flags, Path(src).stem
        self.own = self.objs / f'{self.name}.elf'
        shutil.rmtree(self.work, ignore_errors=True)
        self.work.mkdir(parents=True)

    def link(self, to, *args, objs=None, flags=None, env=None):
        """(exit, what it said, the ELF or None)"""
        out = self.work / to
        p = subprocess.run([str(ROOT / 'tools/build-kernel'), *(self.flags if flags is None else flags), '--src', self.src, '--relink', str(objs or self.objs), *args, str(out)],
                           cwd=ROOT, capture_output=True, text=True, env={**os.environ, **(env or {})})
        (out / f'{self.name}.elf.dis').unlink(missing_ok=True)  # the build's own check has read it, and there are many links
        elf = out / f'{self.name}.elf'
        return p.returncode, (p.stderr.strip().splitlines() or ['nothing said'])[-1], elf if elf.exists() else None

    def code(self):
        return [c for f in sorted(self.objs.glob('*.o')) if f.name == 'start.o' or f.name.startswith(self.name + '.') for c in codes(f)]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def judge(k):
    """[(row, what is wrong, what is right)]"""
    out, elfs = [], {}
    rc, said, elf = k.link('zero', '--link-seed', '0')
    out.append(('LINK-SEED-ZERO', [f'exit {rc}: {said}'] if rc or not elf else [] if elf.read_bytes() == k.own.read_bytes() else ['linked again with seed 0 it is another kernel'],
                'linked again with seed 0 the kernel is the built one, byte for byte'))
    why = []
    for s in SEEDS:
        rc, said, elf = k.link(f's{s}', '--link-seed', str(s))
        if rc or not elf:
            why.append(f'seed {s}: exit {rc}: {said}')
        else:
            elfs[s] = elf
    rc, said, elf = k.link('again/deeper', '--link-seed', '5')
    same = why[:1] or ([f'exit {rc}: {said}'] if rc or not elf else [] if elf.read_bytes() == elfs[5].read_bytes() else ['seed 5 gave other bytes in another directory'])
    out.append(('LINK-SEED-SAME', same, 'seed 5 gives the same bytes in two directories'))
    code, built = k.code(), Image(k.own)
    images = {} if why else {s: Image(e) for s, e in elfs.items()}
    far = {s: moved(code, built, m) for s, m in images.items()}
    diff = why[:2]
    if not why:
        a, b = (sum(x) for x in zip(*far.values()))
        diff = [] if len({sha(e) for e in [*elfs.values(), k.own]}) == 9 else ['two seeds, or a seed and the built kernel, are the same']
        diff += [f'seed {s}: {m} of {n} functions moved in their line, a quarter wanted' for s, (m, n) in far.items() if 4 * m < n]
        diff += [f'{a} of {b} functions moved in their line over all seeds, half wanted'] if 2 * a < b else []
    out.append(('LINK-SEED-DIFFERS', diff, 'eight seeds, eight kernels; functions elsewhere in their line: ' + ' '.join(f'{a}/{b}' for a, b in far.values())))
    bad = why[:1] or [f'seed {s}: {len(d)} sections are not the built kernel\'s: {"; ".join(d[:2])}' for s, m in images.items() for d in [differ(code, built, m)] if d]
    size, n = sum(len(c.data) for c in code), sum(len(c.functions) for c in code)
    if n < 1000:
        bad.append(f'only {n} functions read from the objects')
    out.append(('LINK-SEED-CODE', bad, f'the {size} bytes of code of {len(code)} sections, {n} functions, are the built kernel\'s under all eight seeds, but for the {sum(len(c.fields) for c in code)} fields the linker writes'))
    rec = why[:1]
    for s, e in ({} if why else elfs).items():
        f = e.with_suffix('.link')
        r = dict(x.split(' ', 1) for x in f.read_text().splitlines()) if f.exists() else {}
        n = len(r.get('order', '').split())
        if r.get('seed') != str(s) or r.get('sha256') != sha(e) or len(r.get('gaps', '').split()) != n + 1 or not n or not r.get('commit'):
            rec.append(f'seed {s}: ' + (f'its record says {({x: r[x][:20] for x in r})}, the ELF is {sha(e)[:20]}' if r else f'no {f.name}'))
    out.append(('LINK-SEED-RECORD', rec[:2], 'eight records name their seed, order, gaps and commit, and the digest of the ELF beside them: ' + ' '.join(f'{s}={sha(e)[:16]}' for s, e in elfs.items())))
    out.append(('RELINK-REFUSES', refusals(k), 'no objects, a changed object, another tier, another commit and a seed that is no number are each refused by name, and no kernel written'))
    return out


def refusals(k):
    why, empty, torn = [], k.work / 'empty', k.work / 'torn'
    empty.mkdir()
    shutil.copytree(k.objs, torn, ignore=lambda d, names: [n for n in names if (Path(d) / n).is_dir() or not re.search(r'\.(o|a|objects)$', n)])
    victim = sorted(p for p in torn.glob(f'{k.name}.*.o') if '.asm-' not in p.name)[0]
    victim.write_bytes(victim.read_bytes() + b'\0')
    other = [f for f in k.flags if f != '--release'] if '--release' in k.flags else [*k.flags, '--release']
    for what, args, more, word in (('no objects', ['--link-seed', '1'], dict(objs=empty), 'no objects'), ('a changed object', ['--link-seed', '1'], dict(objs=torn), 'changed'),
                                   ('another tier', ['--link-seed', '1'], dict(flags=other), 'tier'),
                                   ('another commit', ['--link-seed', '1'], dict(env={'PAX_KERNEL_COMMIT': '0' * 40}), 'commit'),
                                   ('a seed that is no number', ['--link-seed', 'seven'], {}, 'seed'), ('a seed past 32 bits', ['--link-seed', '4294967296'], {}, 'seed')):
        rc, said, elf = k.link('refused-' + what.replace(' ', '-'), *args, **more)
        if not rc or elf or word not in said or 'unknown option' in said:
            why.append(f'{what}: exit {rc}, ' + ('a kernel written, ' if elf else '') + f'said `{said[:140]}`')
    return why


def report(rows):
    for name, why, right in rows:
        print(f'FAIL {name}: ' + '; '.join(why[:3]) if why else f'PASS {name}: {right}')
    return any(why for _, why, _ in rows)


# --- the judge's own proof ----------------------------------------------------------------------------------------------

def made(at, code, field=b'\1\2\3\4'):
    """A kernel in memory: section `a` of two functions with one field the linker writes, and after it section `b`."""
    k = Image.__new__(Image)
    text = code[:4] + field + code[8:]
    k.parts, k.where = [(at, text), (at + 0x1000, b'\xc3' * 16)], {'f': {at}, 'g': {at + 16}, 'h': {at + 0x1000}}
    return k


def selftest():
    bad, body = [], bytes(range(0x40, 0x60))
    cs = [Code('a', body, [(4, 4)], {'f': 0, 'g': 16}, [0, 16]), Code('b', b'\xc3' * 16, [], {'h': 0}, [0])]
    want = lambda name, ok: bad.append(name) if not ok else None
    x = made(0x1000, body)
    want('moved by 16, the same code', not differ(cs, x, made(0x2010, body, b'\5\6\7\x08')) and moved(cs, x, made(0x2010, body)) == (3, 3))
    want('moved by a whole line', moved(cs, x, made(0x2040, body)) == (0, 3))
    want('one byte changed is seen, and named', differ(cs, x, made(0x2010, body[:20] + b'\0' + body[21:])) == ['a differs at 0x14, in g'])
    want('the byte before the field is read', len(differ(cs, x, made(0x2010, body[:3] + b'\0' + body[4:]))) == 1)
    gone = made(0x2010, body)
    del gone.where['g']
    want('a function gone is seen', differ(cs, x, gone) == ['a is not found whole in the drawn kernel'])
    torn = made(0x2010, body)
    torn.where['g'] = {0x2024}
    want('a section torn in two is seen', len(differ(cs, x, torn)) == 1)
    short = made(0x2010, body)
    short.parts[0] = (0x2010, body[:24])
    want('a section cut short is seen', len(differ(cs, x, short)) == 1)
    for x in bad:
        print('FAIL LINK-SEED-SELFTEST:', x)
    if not bad:
        print('PASS LINK-SEED-SELFTEST: code is compared but for what the linker writes; one byte changed, a function gone, a section torn or cut short is seen')
    return report([('LINK-SEED-DRAW', row_draw(), 'seeds 0 and 1 draw what is written here; the last seed draws an order of eight and nine gaps'),
                   ('LINK-SEED-SCRIPT', row_script(), 'boot/kernel.ld takes the order of seed 1 in its .text line alone, and what that line ends with stays last')]) or bool(bad)


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    sys.exit(report(judge(Kernel(*sys.argv[1:4], sys.argv[4:]))))
