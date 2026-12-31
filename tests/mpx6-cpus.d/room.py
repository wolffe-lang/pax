#!/usr/bin/env python3
"""The room rows of /proc's per-processor files, and the frames they may take.

kernel/procfs makes a generated file's text when it is opened, into frames the open file holds: one frame for most
files, up to `frames_of`'s answer (at most TEXT_FRAMES) for the files that list every processor. A field added to a
processor's line makes every line longer, so these rows bound each such file from the source, without a boot, at
smp.MAX processors with every count at its widest:

- every number `put_dec` prints at DIGITS (20: a u64's most), but the processor's index (the processors' loop's own
  variable, and `total - i`) at the digits of smp.MAX - 1 and its APIC ID (`smp.apic_of(i)`, 32 bits) at APIC_DIGITS;
  `put_hex16` at 16, `put_b` at 1, `put_s` its string's bytes (or the longest of an `if`'s strings, or of the string
  literals a name function returns: procfs's own, or another module's, followed through one module's call of the
  next); `io_line(base, n, NAME, LINE, KEYS)` its name, each key with a space before it and its count after another,
  and a newline; a writer of procfs's own (`n = F(base, n, ...)`, its body starting `var n = at`) its body's bound;
- each `if` its longest branch; a loop held below a named constant (`while c < klock.CLASSES`, or one of `a && b`)
  that many times; a loop that writes nothing, nothing; the file's repeated line's loop (the processors' `while
  i < total` writing `cpu `, smp.MAX times; pax-io's `while k < GIVEN_LINES` writing `io-given-up `, that many) apart;
  any other loop or call that writes the text cannot be bounded and fails the row by name.

PAXCPUS-ROOM (/proc/pax-cpus, `paxcpus`), PAXHELD-ROOM (/proc/pax-held, `paxheld`) and PAXIO-ROOM (/proc/pax-io,
  `paxio`) each pass when: the header's bytes and the longest repeated line's bytes are the ones pinned in
  tests/mpx6-cpus.d/room.json (so a field added, removed or widened fails by name with the old and the new size, and
  the pin is updated knowingly); the generator names no PAGE (no cutoff) and writes no `more` line; and the header,
  the repeated lines and one more (the reserve) fit the file's frames (`PAXCPUS_FRAMES`, `PAXHELD_FRAMES`,
  `PAXIO_FRAMES`). PAXIO-ROOM's given-up line takes a device name at DEV_NAME_MAX (136) bytes, kernel/block's stem
  (NAME_MAX, 128) with a `p` and the partition's digits: the row fails when block's stem differs from the pinned one.
TEXT-FRAMES passes when `frames_of` answers 1 for every kind but the ones listed here, each of those at most
  TEXT_FRAMES, and those files' frame constants are its answers.
TEXT-KNOBS-SHIPPED passes when no source of the shipped kernel (kernel/, boot/) names the test build's knobs
  `pax.textpad`, `pax.textfail` and `pax.givenfake` (tests/mpx6-smp.d/testwords.lu alone reads them).

  room.py ROOT          the rows on the tree at ROOT: PASS or FAIL each, exit 0 or 1
  room.py --selftest    the rows on canned sources: each case red or green as it should be
"""
import json
import re
import sys
from pathlib import Path

DIGITS = 20       # a u64 printed in decimal, at its most
APIC_DIGITS = 10  # an APIC ID: 32 bits (x2APIC)
PAGE = 4096
PROCFS = 'kernel/procfs/procfs.lu'
# the modules whose constants and name functions the rows read, by the name procfs calls them
MODULES = {'': PROCFS, 'smp': 'kernel/smp/smp.lu', 'klock': 'kernel/klock/klock.lu', 'volume': 'kernel/volume/volume.lu',
           'ext2': 'kernel/ext2/ext2.lu', 'block': 'kernel/block/block.lu'}
PINS = 'tests/mpx6-cpus.d/room.json'
# row, file, generator, its frames' constant, and its repeated line: the loop's bound (`total`: the processors, smp.MAX
# of them; else a constant of procfs) and the word its line starts with
FILES = (('PAXCPUS-ROOM', '/proc/pax-cpus', 'paxcpus', 'PAXCPUS_FRAMES', ('total', 'cpu ')),
         ('PAXHELD-ROOM', '/proc/pax-held', 'paxheld', 'PAXHELD_FRAMES', ('total', 'cpu ')),
         ('PAXIO-ROOM', '/proc/pax-io', 'paxio', 'PAXIO_FRAMES', ('GIVEN_LINES', 'io-given-up ')),
         ('STAT-ROOM', '/proc/stat', 'system_stat', 'STAT_FRAMES', ('total', 'cpu')))
MULTI = {'G_PAXCPUS': 'PAXCPUS_FRAMES', 'G_PAXHELD': 'PAXHELD_FRAMES', 'G_PAXIO': 'PAXIO_FRAMES', 'G_SYSTEM': 'STAT_FRAMES'}  # more than one frame
KNOBS = ('pax.textpad', 'pax.textfail', 'pax.givenfake')
WRITERS = ('put_s', 'put_dec', 'put_b', 'put_hex16')


def tokens(src):
    """The source's tokens: ('nl', '\\n'), ('str', decoded), ('num', int), ('id', name), ('op', text). Comments go."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c == '\n':
            out.append(('nl', '\n'))
            i += 1
        elif c in ' \t\r':
            i += 1
        elif src.startswith('//', i):
            while i < n and src[i] != '\n':
                i += 1
        elif c == '"':
            j, s = i + 1, []
            while j < n and src[j] != '"':
                if src[j] == '\\' and j + 1 < n:
                    s.append({'n': '\n', 't': '\t', 'r': '\r', '0': '\0', '\\': '\\', '"': '"'}.get(src[j + 1], src[j + 1]))
                    j += 2
                else:
                    s.append(src[j])
                    j += 1
            out.append(('str', ''.join(s)))
            i = j + 1
        elif c.isdigit():
            m = re.match(r'0x[0-9a-fA-F_]+|\d[\d_]*', src[i:])
            out.append(('num', int(m[0].replace('_', ''), 0)))
            i += len(m[0])
        elif c.isalpha() or c == '_':
            m = re.match(r'[A-Za-z_][A-Za-z0-9_]*', src[i:])
            out.append(('id', m[0]))
            i += len(m[0])
        else:
            two = src[i:i + 2]
            if two in ('&&', '||', '==', '!=', '<=', '>=', '->', '+=', '-=', '<<', '>>'):
                out.append(('op', two))
                i += 2
            else:
                out.append(('op', c))
                i += 1
    return out


def text(ts):
    return ' '.join(str(v) if k != 'str' else repr(v) for k, v in ts)


def function(ts, name):
    """The tokens of `fn NAME(...) ... { BODY }`'s body, or None."""
    for k in range(len(ts) - 2):
        if ts[k] == ('id', 'fn') and ts[k + 1] == ('id', name) and ts[k + 2] == ('op', '('):
            j = k + 3
            while j < len(ts) and ts[j] != ('op', '{'):
                j += 1
            depth, e = 0, j
            while e < len(ts):
                if ts[e] == ('op', '{'):
                    depth += 1
                elif ts[e] == ('op', '}'):
                    depth -= 1
                    if depth == 0:
                        return ts[j + 1:e]
                e += 1
    return None


def block(ts, i):
    """Statements from ts[i] up to the closing `}` (or the end): ([node], index after)."""
    nodes = []
    while i < len(ts):
        k, v = ts[i]
        if k == 'nl' or (k, v) == ('op', ';'):
            i += 1
        elif (k, v) == ('op', '}'):
            return nodes, i + 1
        elif (k, v) == ('id', 'if'):
            node, i = if_chain(ts, i)
            nodes.append(node)
        elif (k, v) == ('id', 'while'):
            j = i + 1
            while ts[j] != ('op', '{'):
                j += 1
            body, e = block(ts, j + 1)
            nodes.append(('while', ts[i + 1:j], body))
            i = e
        else:
            j, depth = i, 0
            while j < len(ts) and not (depth == 0 and ts[j][0] == 'nl'):
                if ts[j][0] == 'op' and ts[j][1] in ('(', '{', '['):
                    depth += 1
                elif ts[j][0] == 'op' and ts[j][1] in (')', '}', ']'):
                    if depth == 0:
                        break
                    depth -= 1
                j += 1
            nodes.append(('stmt', ts[i:j]))
            i = j
    return nodes, i


def if_chain(ts, i):
    branches = []
    while True:
        j = i + 1
        while ts[j] != ('op', '{'):
            j += 1
        body, i = block(ts, j + 1)
        branches.append(body)
        k = i
        while k < len(ts) and ts[k][0] == 'nl':
            k += 1
        if k < len(ts) and ts[k] == ('id', 'else'):
            if ts[k + 1] == ('id', 'if'):
                i = k + 1
                continue
            body, i = block(ts, k + 2)
            branches.append(body)
        return ('if', branches), i


def args(ts):
    """A call's arguments, split at top-level commas: `NAME ( a , b , c )` -> [[a], [b], [c]]."""
    out, cur, depth = [], [], 0
    for t in ts[2:-1]:
        if t[0] == 'nl':
            continue
        if t[0] == 'op' and t[1] in ('(', '{', '['):
            depth += 1
        elif t[0] == 'op' and t[1] in (')', '}', ']'):
            depth -= 1
        if depth == 0 and t == ('op', ','):
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    out.append(cur)
    return out


def assigns_n(ts):
    """Where the statement's right-hand side starts when it sets `n` (`n = …`, `var n = …`, `let n = …`), else None."""
    if ts[:3] in ([('id', 'var'), ('id', 'n'), ('op', '=')], [('id', 'let'), ('id', 'n'), ('op', '=')]):
        return 3
    if ts[:2] == [('id', 'n'), ('op', '=')]:
        return 2
    return None


def writes(nodes, word=None):
    """Whether a statement in `nodes` (or below) sets `n` by a call (writes the text); with `word`, one writing it."""
    for node in nodes:
        if node[0] == 'stmt':
            at = assigns_n(node[1])
            if at is not None and len(node[1]) > at + 1 and node[1][at + 1] == ('op', '(') and \
                    (word is None or ('str', word) in node[1]):
                return True
        elif node[0] == 'if' and any(writes(b, word) for b in node[1]):
            return True
        elif node[0] == 'while' and writes(node[2], word):
            return True
    return False


class Source:
    def __init__(self, mods):
        """mods: {module name as procfs calls it ('' procfs itself): its source}."""
        self.mods = {m: tokens(src) for m, src in mods.items()}
        self.ts = self.mods['']
        self.consts = {}
        for mod, src in mods.items():
            for name, v in re.findall(r'^\s*(?:pub\s+)?const (\w+): u64 = (0x[0-9a-fA-F]+|\d+)\b', src, re.M):
                self.consts[(mod, name)] = int(v, 0)
        self.max = self.consts.get(('smp', 'MAX'))
        self.lets = {}

    def names(self, fn, mod='', depth=0):
        """The longest string a name function `mod.fn` returns, when its body is only `if C { return "s" }` lines and a
        last string, or one call of another module's name function with the same argument; else None."""
        body = [t for t in (function(self.mods.get(mod, []), fn) or []) if t[0] != 'nl']
        m = re.fullmatch(r'(\w+) \. (\w+) \( (\w+) \)', text(body))
        if m and depth < 3:
            return self.names(m[2], m[1], depth + 1)
        strs, i = [], 0
        while i < len(body) and body[i] == ('id', 'if'):
            j = i + 1
            while j < len(body) and body[j] not in (('op', '{'), ('op', '}')):
                j += 1
            if body[j:j + 4] != [('op', '{'), ('id', 'return'), body[j + 2] if j + 2 < len(body) else None, ('op', '}')] \
                    or body[j + 2][0] != 'str':
                return None
            strs.append(body[j + 2][1])
            i = j + 4
        if i != len(body) - 1 or body[i][0] != 'str':
            return None
        strs.append(body[i][1])
        return max(len(x.encode()) for x in strs)


class Room:
    def __init__(self, source, index=None, spec=('total', 'cpu '), depth=0):
        self.s, self.index, self.spec, self.depth, self.problems, self.loop = source, index, spec, depth, [], None

    def width(self, expr):
        t = text(expr)
        if self.index and t == self.index:
            return len(str(self.s.max - 1))
        if self.index and t == f'total - {self.index}':
            return len(str(self.s.max))
        if self.index and t == f'smp . apic_of ( {self.index} )':
            return APIC_DIGITS
        return DIGITS

    def string(self, ts):
        if len(ts) == 1 and ts[0][0] == 'str':
            return len(ts[0][1].encode())
        if ts and ts[0] == ('id', 'if'):
            strs = [v for k, v in ts if k == 'str']
            if len(strs) >= 2 and text(ts).count('{') == len(strs) and \
                    len(re.findall(r"\{ '(?:[^'\\]|\\.)*' \}", text(ts))) == len(strs):
                return max(len(v.encode()) for v in strs)
        if len(ts) >= 3 and ts[0][0] == 'id' and ts[1] == ('op', '('):
            b = self.s.names(ts[0][1])
            if b is not None:
                return b
        if len(ts) >= 5 and ts[0][0] == 'id' and ts[1] == ('op', '.') and ts[3] == ('op', '('):
            b = self.s.names(ts[2][1], ts[0][1])
            if b is not None:
                return b
        self.problems.append(f'put_s of `{text(ts)}`, not a string it can bound')
        return 0

    def stmt(self, ts):
        at = assigns_n(ts)
        if at is None:
            return 0
        rhs = ts[at:]
        if rhs in ([('id', 'n')], [('id', 'at')]) or (len(rhs) == 1 and rhs[0][0] == 'num'):
            return 0
        if len(rhs) >= 3 and rhs[0] == ('id', 'io_line') and rhs[1] == ('op', '('):
            # io_line(base, n, NAME, LINE, KEYS): NAME, then each word of KEYS with a space before it and its count
            # after another, then a newline
            a = [[(('str', self.s.lets[t[1]]) if t[0] == 'id' and t[1] in self.s.lets else t) for t in x]
                 for x in args(rhs)]           # a string `let` of the generator's stands for its literal
            if len(a) == 5 and len(a[2]) == 1 and a[2][0][0] == 'str' and len(a[4]) == 1 and a[4][0][0] == 'str':
                return len(a[2][0][1].encode()) + sum(2 + len(w.encode()) + DIGITS for w in a[4][0][1].split()) + 1
        if len(rhs) >= 3 and rhs[0][0] == 'id' and rhs[1] == ('op', '(') and rhs[0][1] not in WRITERS and \
                self.depth < 3 and len(args(rhs)) >= 2 and args(rhs)[1] == [('id', 'n')]:
            body = function(self.s.ts, rhs[0][1])       # a writer of procfs's own: its body bounded the same way
            if body is not None and assigns_n([t for t in body if t[0] != 'nl'][:4]) is not None:
                inner = Room(self.s, None, self.spec, self.depth + 1)
                b = inner.nodes(block(body, 0)[0])
                self.problems += [f'{rhs[0][1]}: {x}' for x in inner.problems]
                return b
        if len(rhs) >= 3 and rhs[0][0] == 'id' and rhs[1] == ('op', '('):
            name, a = rhs[0][1], args(rhs)
            if len(a) == 3 and name == 'put_s':
                return self.string(a[2])
            if len(a) == 3 and name == 'put_dec':
                return self.width(a[2])
            if len(a) == 3 and name == 'put_b':
                return 1
            if len(a) == 3 and name == 'put_hex16':
                return 16
        self.problems.append(f'`{text(ts)}` writes the text by a call this row cannot bound')
        return 0

    def count(self, cond):
        """A loop's most turns: the least named constant one of its conditions (`a && b`) holds its variable below."""
        got = []
        for part in text(cond).split(' && '):
            m = re.fullmatch(r'(\w+) < (?:(\w+) \. )?(\w+)', part)
            if m and (m[2] or '', m[3]) in self.s.consts:
                got.append(self.s.consts[(m[2] or '', m[3])])
        return min(got) if got else None

    def nodes(self, nodes):
        total = 0
        for node in nodes:
            if node[0] == 'stmt':
                total += self.stmt(node[1])
            elif node[0] == 'if':
                total += max([self.nodes(b) for b in node[1]] + [0])
            elif node[0] == 'while':
                cond, body = text(node[1]), node[2]
                bound, word = self.spec
                rep = re.fullmatch(rf'(\w+) < {bound}(?: && n < PAGE - (\d+))?', cond)
                if rep and writes(body, word) and self.depth == 0:
                    if self.loop is not None or self.index is not None:
                        self.problems.append('more than one loop of the repeated line')
                        continue
                    line = Room(self.s, rep[1] if bound == 'total' else None, self.spec, 1)
                    self.loop = dict(line=line.nodes(body), cutoff=rep[2], problems=line.problems)
                    continue
                k = self.count(node[1])
                if k is not None:
                    total += k * self.nodes(body)
                elif writes(body):
                    self.problems.append(f'a loop this row cannot bound: `while {cond}`')
        return total


def room(src, fn, frames_name, pin, spec=('total', 'cpu ')):
    """(figures, why) for one file: why '' when it passes."""
    body = function(src.ts, fn)
    count = src.max if spec[0] == 'total' else src.consts.get(('', spec[0]))
    if body is None or count is None:
        return None, f'{PROCFS} has no `{fn}`, or no `{"smp.MAX" if spec[0] == "total" else spec[0]}`'
    src.lets = {body[i + 1][1]: body[i + 3][1] for i in range(len(body) - 3)
                if body[i] == ('id', 'let') and body[i + 2] == ('op', '=') and body[i + 3][0] == 'str'}
    r = Room(src, None, spec)
    nodes, _ = block(body, 0)
    head = r.nodes(nodes)
    if r.loop is None:
        return None, f'`{fn}` has no loop of its repeated line (`while i < {spec[0]}` writing `{spec[1]}`)'
    line = r.loop['line']
    frames, cap = src.consts.get(('', frames_name)), src.consts.get(('', 'TEXT_FRAMES'))
    f = dict(head=head, line=line, max=count, frames=frames, need=head + count * line + line)
    why = [f'the header: {p}' for p in r.problems] + [f'a repeated line: {p}' for p in r.loop['problems']]
    if pin is None:
        why.append(f'no pin in {PINS}')
    else:
        for key, new, what in (('header', head, 'header'), ('line', line, f'longest `{spec[1].strip()}` line')):
            if pin.get(key) != new:
                why.append(f'its {what} is {new} bytes at strict widths, pinned {pin.get(key)} ({PINS}): a field was '
                           'added, removed or widened; if meant, update the pin (the fit decides whether a frame must '
                           'be added)')
    if r.loop['cutoff']:
        why.append(f'the loop of its repeated line still stops at `n < PAGE - {r.loop["cutoff"]}`: a line can be '
                   'left out')
    elif ('id', 'PAGE') in body:
        why.append('it still names PAGE: a cutoff')
    if ('str', 'more ') in body:
        why.append('it still writes a `more` line')
    if spec[0] == 'GIVEN_LINES':
        # the given-up line's bound takes a device name at DEV_NAME_MAX bytes: kernel/block's stem (NAME_MAX) as pinned,
        # a `p` and the partition's digits; a stem of another size changes the bound, so the pin says it
        stem, pinned = src.consts.get(('block', 'NAME_MAX')), (pin or {}).get('stem')
        if stem != pinned:
            why.append(f'kernel/block\'s NAME_MAX (a device name\'s stem) is {stem}, pinned {pinned} ({PINS}): '
                       'DEV_NAME_MAX and this row\'s bound rest on it')
    if frames is None or cap is None:
        why.append(f'no `const {frames_name}` or `const TEXT_FRAMES` in {PROCFS}')
    else:
        if frames > cap:
            why.append(f'{frames_name} {frames} is past TEXT_FRAMES {cap}')
        if f['need'] > frames * PAGE:
            why.append(f'the header\'s {head} bytes, {count} lines of up to {line} and one more (the reserve) need '
                       f'{f["need"]} bytes, past {frames_name} {frames} x {PAGE} = {frames * PAGE}')
    return f, '; '.join(why)


def frames_row(src):
    body = function(src.ts, 'frames_of')
    cap = src.consts.get(('', 'TEXT_FRAMES'))
    if body is None or cap is None:
        return f'FAIL TEXT-FRAMES {PROCFS} has no `frames_of`, or no `const TEXT_FRAMES`'
    t = text(body)
    pairs = re.findall(r'if g == (\w+) \{ return (\w+) \}', t)
    why = []
    if not re.search(r'(^|\n) *1\s*$', t):
        why.append('its last answer (every other kind) is not 1')
    if dict(pairs) != MULTI:
        why.append(f'it answers more than one frame for {sorted(dict(pairs))}, this row lists {sorted(MULTI)}')
    for g, c in pairs:
        v = src.consts.get(('', c))
        if v is None or not 1 < v <= cap:
            why.append(f'{g}\'s {c} is {v}, not between 2 and TEXT_FRAMES {cap}')
    if why:
        return 'FAIL TEXT-FRAMES ' + '; '.join(why)
    listed = ', '.join(g + ' ' + str(src.consts[('', c)]) for g, c in pairs)
    return f'PASS TEXT-FRAMES frames_of answers 1 but for {listed}, each within TEXT_FRAMES {cap}'


def knobs_row(sources):
    """sources: {path: text} of the shipped kernel's sources."""
    hits = [f'{p} names {k}' for p, s in sorted(sources.items()) for k in KNOBS if k in s]
    if hits:
        return 'FAIL TEXT-KNOBS-SHIPPED the shipped kernel\'s sources name the test build\'s knobs: ' + '; '.join(hits[:6])
    return f'PASS TEXT-KNOBS-SHIPPED none of {len(sources)} shipped sources names {" or ".join(KNOBS)}'


def judge(mods, pins, shipped):
    """mods: {module: source} as MODULES names them; pins: room.json's; shipped: {path: text} of kernel/ and boot/."""
    src = Source(mods)
    lines = []
    for row, path, fn, frames, spec in FILES:
        f, why = room(src, fn, frames, pins.get(fn), spec)
        if f is None:
            lines.append(f'FAIL {row} {why}')
            continue
        what = (f'at smp.MAX {f["max"]} processors' if spec[0] == 'total' else f'with {f["max"]} `{spec[1].strip()}` lines')
        figures = (f'{path} {what}, every count at {DIGITS} digits: header {f["head"]} bytes, the repeated line up to '
                   f'{f["line"]}, {f["need"]} bytes with a line of reserve, {f["frames"]} frames')
        lines.append(f'FAIL {row} {figures}: {why}' if why else
                     f'PASS {row} {figures} ({f["frames"] * PAGE - f["need"]} bytes to spare); the sizes as pinned')
    lines.append(frames_row(src))
    lines.append(knobs_row(shipped))
    return lines


def selftest():
    smp, klock = 'pub const MAX: u64 = 64\n', 'pub const CLASSES: u64 = 3\n'

    vol = 'pub const DIR_COUNTS: u64 = 2\npub fn dir_name(k: u64) -> str {\n    ext2.dir_name(k)\n}\n'
    ext2 = 'pub fn dir_name(k: u64) -> str {\n    if k == DC_LOOKUPS { return "lookups" }\n    "peak-pages"\n}\n'

    blk = 'const NAME_MAX: u64 = 128 // bytes\n'

    def procfs(cpus_line='', held_line='', cutoff='', more=False, cframes=5, hframes=6, cap=8, head='',
               frames_of=None, name=True, io_head='', given=16, devname='        n = put_dev_name(base, n, best)\n'):
        more_s = ('    if i < total {\n        n = put_s(base, n, "more ")\n        n = put_dec(base, n, total - i)\n'
                  '        n = put_b(base, n, 10)\n    }\n') if more else ''
        fo = frames_of or ('fn frames_of(g: u64) -> u64 {\n    if g == G_PAXCPUS { return PAXCPUS_FRAMES }\n'
                           '    if g == G_PAXHELD { return PAXHELD_FRAMES }\n    if g == G_PAXIO { return PAXIO_FRAMES }\n'
                           '    if g == G_SYSTEM { return STAT_FRAMES }\n'
                           '    1\n}\n')
        io = ('fn put_dev_name(base: u64, at: u64, d: u64) -> u64 {\n    var n = at\n    if d >= block.count() {\n'
              '        n = put_s(base, n, "fake")\n        n = put_dec(base, n, d - block.count())\n    } else {\n'
              '        var i: u64 = 0\n        while i < block.name_len(d) && i < DEV_NAME_MAX {\n'
              '            n = put_b(base, n, block.name_byte(d, i))\n            i += 1\n        }\n    }\n    n\n}\n'
              'fn paxio(base: u64) -> u64 {\n    var n: u64 = 0\n'
              '    n = io_line(base, n, "io-reads", block.L_READS, "meta data")\n' + io_head +
              '    n = put_s(base, n, "ext2-dir")\n    var d: u64 = 0\n    while d < volume.DIR_COUNTS {\n'
              '        n = put_b(base, n, 32)\n        n = put_s(base, n, volume.dir_name(d))\n'
              '        n = put_b(base, n, 32)\n        n = put_dec(base, n, volume.dir_count(d))\n        d += 1\n    }\n'
              '    n = put_b(base, n, 10)\n    var k: u64 = 0\n    while k < GIVEN_LINES {\n        var best = devs\n'
              '        var x: u64 = 0\n        while x < devs {\n            if given_of(x) > 0 { best = x }\n'
              '            x += 1\n        }\n        if best != devs {\n            n = put_s(base, n, "io-given-up ")\n'
              '    ' + devname + '            n = put_b(base, n, 32)\n            n = put_dec(base, n, given_of(best))\n'
              '            n = put_b(base, n, 10)\n        }\n        k += 1\n    }\n'
              '    n = put_s(base, n, "io-given-up-total ")\n    n = put_dec(base, n, all)\n    n = put_b(base, n, 10)\n'
              '    n\n}\n')
        nm = 'fn held_name(c: u64) -> str {\n    if c == klock.C_FILE { return " file " }\n    " other "\n}\n'
        return (f'const PAGE: u64 = 4096\nconst TEXT_FRAMES: u64 = {cap}\nconst PAXCPUS_FRAMES: u64 = {cframes}\n'
                f'const PAXHELD_FRAMES: u64 = {hframes}\nconst PAXIO_FRAMES: u64 = 2\nconst STAT_FRAMES: u64 = 2\nconst GIVEN_LINES: u64 = {given}\n'
                'const DEV_NAME_MAX: u64 = 136\n' + (nm if name else '') + fo + io +
                'fn put_times(base: u64, at: u64, i: u64) -> u64 {\n    var n = at\n    n = put_dec(base, n, time_of(i))\n'
                '    n = put_b(base, n, 10)\n    n\n}\n'
                'fn system_stat(base: u64) -> u64 {\n    var n = put_s(base, 0, "cpu ")\n    n = put_times(base, n, smp.MAX)\n'
                '    let total = smp.bound()\n    var i: u64 = 0\n    while i < total {\n        n = put_s(base, n, "cpu")\n'
                '        n = put_dec(base, n, i)\n        n = put_times(base, n, i)\n        i += 1\n    }\n    n\n}\n'
                'fn paxcpus(base: u64) -> u64 {\n    var n: u64 = 0\n    n = put_s(base, n, "available ")\n'
                f'    n = put_dec(base, n, smp.total())\n    n = put_b(base, n, 10)\n{head}'
                '    let total = smp.total()\n    var i: u64 = 0\n'
                f'    while i < total{cutoff} {{\n        n = put_s(base, n, "cpu ")\n        n = put_dec(base, n, i)\n'
                '        n = put_s(base, n, " apic ")\n        n = put_dec(base, n, smp.apic_of(i))\n'
                '        if i == 0 {\n            n = put_s(base, n, if i == 0 { " boot " } else { " runs " })\n'
                '        } else {\n            n = put_s(base, n, " parked")\n        }\n'
                f'{cpus_line}        n = put_b(base, n, 10)\n        i += 1\n    }}\n{more_s}    n\n}}\n'
                'fn paxheld(base: u64) -> u64 {\n    let total = smp.total()\n    var cpus: u64 = 0\n    var i: u64 = 0\n'
                '    while i < total {\n        if held_cpu(i) { cpus += 1 }\n        i += 1\n    }\n'
                '    var n = put_s(base, 0, "klock-held cpus ")\n    n = put_dec(base, n, cpus)\n'
                '    var c: u64 = 0\n    while c < klock.CLASSES {\n        n = put_s(base, n, held_name(c))\n'
                '        n = put_dec(base, n, c)\n        c += 1\n    }\n    n = put_b(base, n, 10)\n    i = 0\n'
                '    while i < total {\n        if held_cpu(i) {\n            n = put_s(base, n, "cpu ")\n'
                f'            n = put_dec(base, n, i)\n{held_line}            n = put_b(base, n, 10)\n        }}\n'
                '        i += 1\n    }\n    n\n}\n')
    # paxcpus: header 10 + 20 + 1 = 31; line 4 + 2 + 6 + 10 + 7 + 1 = 30. paxheld: header 16 + 20 + 3 x (7 + 20) + 1 = 118;
    # line 4 + 2 + 1 = 7
    # paxio: header 8 + 26 + 26 + 1 (io_line) + 8 + 2 x (1 + 10 + 1 + 20) + 1 + 18 + 20 + 1 = 173; the given-up line
    # 12 + 136 (DEV_NAME_MAX) + 1 + 20 + 1 = 170
    pins = {'paxcpus': {'header': 31, 'line': 30}, 'paxheld': {'header': 118, 'line': 7},
            'paxio': {'header': 173, 'line': 170, 'stem': 128}, 'system_stat': {'header': 25, 'line': 26}}
    field = '        n = put_s(base, n, " x ")\n        n = put_dec(base, n, x)\n'
    fields14 = ''.join(field.replace(' x ', f' x{k:02d} ') for k in range(14))   # 14 x (5 + 20) = 350
    ok_ship = {'kernel/a.lu': 'x', 'boot/b.S': 'y'}
    cases = {  # name: (procfs, pins, shipped, {row: '' green, else a word of its failure})
        'block\'s name stem changed': (procfs(), {**pins, 'paxio': {'header': 173, 'line': 170, 'stem': 160}}, ok_ship,
                                       {'PAXIO-ROOM': 'NAME_MAX (a device name\'s stem) is 128, pinned 160'}),
        'green': (procfs(), pins, ok_ship, {'PAXCPUS-ROOM': '', 'PAXHELD-ROOM': '', 'PAXIO-ROOM': '', 'STAT-ROOM': '', 'TEXT-FRAMES': '',
                                           'TEXT-KNOBS-SHIPPED': ''}),
        'a device name past any bound': (procfs(devname='        n = block.name_into(best, base, n, 4096)\n'), pins, ok_ship,
                                         {'PAXIO-ROOM': 'by a call this row cannot bound', 'PAXCPUS-ROOM': ''}),
        'a page cutoff left in pax-io': (procfs(io_head='    if n < PAGE - 400 {\n        n = put_b(base, n, 10)\n    }\n'),
                                         {**pins, 'paxio': {'header': 174, 'line': 170}}, ok_ship,
                                         {'PAXIO-ROOM': 'still names PAGE'}),
        'too many given-up lines': (procfs(given=64), pins, ok_ship, {'PAXIO-ROOM': 'past PAXIO_FRAMES 2 x 4096'}),
        'a given-up line widened': (procfs(), {**pins, 'paxio': {'header': 173, 'line': 150}}, ok_ship,
                                    {'PAXIO-ROOM': 'line is 170 bytes at strict widths, pinned 150'}),
        'one field added': (procfs(cpus_line=field), pins, ok_ship,
                            {'PAXCPUS-ROOM': 'longest `cpu` line is 53 bytes at strict widths, pinned 30',
                             'PAXHELD-ROOM': ''}),
        'a processor column pinned short': (procfs(), {**pins, 'system_stat': {'header': 25, 'line': 5}}, ok_ship,
                                            {'STAT-ROOM': 'line is 26 bytes at strict widths, pinned 5'}),
        'a held field added': (procfs(held_line='    ' + field.replace('\n        ', '\n            ')), pins, ok_ship,
                               {'PAXHELD-ROOM': 'is 30 bytes at strict widths, pinned 7', 'PAXCPUS-ROOM': ''}),
        'a header field removed': (procfs(), {**pins, 'paxcpus': {'header': 40, 'line': 30}}, ok_ship,
                                   {'PAXCPUS-ROOM': 'header is 31 bytes at strict widths, pinned 40'}),
        'the fit': (procfs(cpus_line=fields14), {**pins, 'paxcpus': {'header': 31, 'line': 380}}, ok_ship,
                    {'PAXCPUS-ROOM': 'past PAXCPUS_FRAMES 5 x 4096'}),
        'a page cutoff': (procfs(cutoff=' && n < PAGE - 240'), pins, ok_ship, {'PAXCPUS-ROOM': 'still stops at'}),
        'a more line': (procfs(more=True), pins, ok_ship, {'PAXCPUS-ROOM': 'still writes a `more` line'}),
        'an unbounded loop': (procfs(head='    while gd < block.count() {\n        n = put_b(base, n, 32)\n        gd += 1\n    }\n'),
                              pins, ok_ship, {'PAXCPUS-ROOM': 'cannot bound: `while gd'}),
        'a call it cannot bound': (procfs(head='    n = block.name_into(0, base, n, 4096)\n'), pins, ok_ship,
                                   {'PAXCPUS-ROOM': 'by a call this row cannot bound'}),
        'no name function': (procfs(name=False), pins, ok_ship, {'PAXHELD-ROOM': 'not a string it can bound'}),
        'frames past the cap': (procfs(hframes=9), pins, ok_ship,
                                {'PAXHELD-ROOM': 'PAXHELD_FRAMES 9 is past TEXT_FRAMES 8', 'TEXT-FRAMES': 'not between 2'}),
        'another kind opted in': (procfs(frames_of='fn frames_of(g: u64) -> u64 {\n    if g == G_PAXCPUS { return PAXCPUS_FRAMES }\n'
                                         '    if g == G_PAXHELD { return PAXHELD_FRAMES }\n'
                                         '    if g == G_MOUNTS { return PAXCPUS_FRAMES }\n    1\n}\n'),
                                  pins, ok_ship, {'TEXT-FRAMES': "this row lists ['G_PAXCPUS', 'G_PAXHELD', 'G_PAXIO', 'G_SYSTEM']"}),
        'no frames_of': (procfs(frames_of='fn other() {}\n'), pins, ok_ship, {'TEXT-FRAMES': 'no `frames_of`'}),
        'a knob in the shipped kernel': (procfs(), pins, {'kernel/testwords/testwords.lu': 'word("pax.textpad=")'},
                                         {'TEXT-KNOBS-SHIPPED': 'names pax.textpad'}),
        'no pin': (procfs(), {'paxcpus': pins['paxcpus']}, ok_ship, {'PAXHELD-ROOM': 'no pin'}),
    }
    bad = []
    for name, (p, pn, sh, want) in cases.items():
        mods = {'': p, 'smp': smp, 'klock': klock, 'volume': vol, 'ext2': ext2, 'block': blk}
        got = {re.match(r'(PASS|FAIL) (\S+)', x)[2]: x for x in judge(mods, pn, sh)}
        for row, w in want.items():
            g = got.get(row, '')
            if not (g.startswith('PASS ') if w == '' else (g.startswith('FAIL ') and w in g)):
                bad.append(f'{name}: {row}: {g or "no line"}')
    if bad:
        print('FAIL ROOM-SELFTEST ' + ' | '.join(bad))
        return 1
    print(f'PASS ROOM-SELFTEST {len(cases)} cases, each row red or green as it should be')
    return 0


def main(argv):
    if argv == ['--selftest']:
        return selftest()
    if len(argv) != 1:
        print(__doc__)
        return 2
    root = Path(argv[0])
    pins = json.loads((root / PINS).read_text()) if (root / PINS).exists() else {}
    shipped = {str(p.relative_to(root)): p.read_text(errors='replace') for d in ('kernel', 'boot')
               for p in sorted((root / d).rglob('*')) if p.is_file() and p.suffix in ('.lu', '.S', '.s', '.ld', '.pkg', '.conf')}
    lines = judge({m: (root / f).read_text() for m, f in MODULES.items()}, pins, shipped)
    print('\n'.join(lines))
    return 0 if all(x.startswith('PASS ') for x in lines) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
