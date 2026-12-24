#!/usr/bin/env python3
"""The room rows of /proc's per-processor files, and the frames they may take.

kernel/procfs makes a generated file's text when it is opened, into frames the open file holds: one frame for most
files, up to `frames_of`'s answer (at most TEXT_FRAMES) for the files that list every processor. A field added to a
processor's line makes every line longer, so these rows bound each such file from the source, without a boot, at
smp.MAX processors with every count at its widest:

- every number `put_dec` prints at DIGITS (20: a u64's most), but the processor's index (the processors' loop's own
  variable, and `total - i`) at the digits of smp.MAX - 1 and its APIC ID (`smp.apic_of(i)`, 32 bits) at APIC_DIGITS;
  `put_hex16` at 16, `put_b` at 1, `put_s` its string's bytes (or the longest of an `if`'s strings, or of the string
  literals a name function of the same file returns);
- each `if` its longest branch; a loop over a named constant (`while c < klock.CLASSES`) that many times; a loop that
  writes nothing, nothing; the processors' loop (`while i < total`, writing `cpu `) smp.MAX times; any other loop or
  call that writes the text cannot be bounded and fails the row by name.

PAXCPUS-ROOM (/proc/pax-cpus, `paxcpus`) and PAXHELD-ROOM (/proc/pax-held, `paxheld`) each pass when:
  the header's bytes and the longest processor line's bytes are the ones pinned in tests/mpx6-cpus.d/room.json (so a
  field added, removed or widened fails by name with the old and the new size, and the pin is updated knowingly);
  the processors' loop has no page cutoff and the file no `more` line (every processor's line is written); and the
  header, smp.MAX lines and one more line (the reserve) fit the file's frames (`PAXCPUS_FRAMES`, `PAXHELD_FRAMES`).
TEXT-FRAMES passes when `frames_of` answers 1 for every kind but the ones listed here, each of those at most
  TEXT_FRAMES, and those files' frame constants are its answers.
TEXT-KNOBS-SHIPPED passes when no source of the shipped kernel (kernel/, boot/) names the test build's knobs
  `pax.textpad` and `pax.textfail` (tests/mpx6-smp.d/testwords.lu alone reads them).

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
PROCFS, SMP, KLOCK = 'kernel/procfs/procfs.lu', 'kernel/smp/smp.lu', 'kernel/klock/klock.lu'
PINS = 'tests/mpx6-cpus.d/room.json'
FILES = (('PAXCPUS-ROOM', '/proc/pax-cpus', 'paxcpus', 'PAXCPUS_FRAMES'),
         ('PAXHELD-ROOM', '/proc/pax-held', 'paxheld', 'PAXHELD_FRAMES'))
MULTI = {'G_PAXCPUS': 'PAXCPUS_FRAMES', 'G_PAXHELD': 'PAXHELD_FRAMES'}   # the kinds that may take more than one frame
KNOBS = ('pax.textpad', 'pax.textfail')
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
    def __init__(self, procfs, smp, klock):
        self.ts = tokens(procfs)
        self.consts = {}
        for mod, src in (('', procfs), ('smp', smp), ('klock', klock)):
            for name, v in re.findall(r'^\s*(?:pub\s+)?const (\w+): u64 = (0x[0-9a-fA-F]+|\d+)\b', src, re.M):
                self.consts[(mod, name)] = int(v, 0)
        self.max = self.consts.get(('smp', 'MAX'))

    def names(self, fn):
        """The longest string a name function `fn` of procfs returns, when its body is only `if C { return "s" }`
        lines and a last string; else None."""
        body = [t for t in (function(self.ts, fn) or []) if t[0] != 'nl']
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
    def __init__(self, source, index=None):
        self.s, self.index, self.problems, self.loop = source, index, [], None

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
        self.problems.append(f'put_s of `{text(ts)}`, not a string it can bound')
        return 0

    def stmt(self, ts):
        at = assigns_n(ts)
        if at is None:
            return 0
        rhs = ts[at:]
        if rhs == [('id', 'n')] or (len(rhs) == 1 and rhs[0][0] == 'num'):
            return 0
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
        m = re.fullmatch(r'(\w+) < (?:(\w+) \. )?(\w+)', text(cond))
        return self.s.consts.get((m[2] or '', m[3])) if m else None

    def nodes(self, nodes):
        total = 0
        for node in nodes:
            if node[0] == 'stmt':
                total += self.stmt(node[1])
            elif node[0] == 'if':
                total += max([self.nodes(b) for b in node[1]] + [0])
            elif node[0] == 'while':
                cond, body = text(node[1]), node[2]
                proc = re.fullmatch(r'(\w+) < total(?: && n < PAGE - (\d+))?', cond)
                if proc and writes(body, 'cpu '):
                    if self.loop is not None or self.index is not None:
                        self.problems.append('more than one processors\' loop')
                        continue
                    line = Room(self.s, proc[1])
                    self.loop = dict(line=line.nodes(body), cutoff=proc[2], problems=line.problems)
                    continue
                k = self.count(node[1])
                if k is not None:
                    total += k * self.nodes(body)
                elif writes(body):
                    self.problems.append(f'a loop this row cannot bound: `while {cond}`')
        return total


def room(src, fn, frames_name, pin):
    """(figures, why) for one file: why '' when it passes."""
    body = function(src.ts, fn)
    if body is None or src.max is None:
        return None, f'{PROCFS} has no `{fn}`, or kernel/smp no `pub const MAX`'
    r = Room(src)
    nodes, _ = block(body, 0)
    head = r.nodes(nodes)
    if r.loop is None:
        return None, f'`{fn}` has no processors\' loop (`while i < total` writing `cpu `)'
    line = r.loop['line']
    frames, cap = src.consts.get(('', frames_name)), src.consts.get(('', 'TEXT_FRAMES'))
    f = dict(head=head, line=line, max=src.max, frames=frames, need=head + src.max * line + line)
    why = [f'the header: {p}' for p in r.problems] + [f'a processor\'s line: {p}' for p in r.loop['problems']]
    if pin is None:
        why.append(f'no pin in {PINS}')
    else:
        for key, new, what in (('header', head, 'header'), ('line', line, 'longest processor line')):
            if pin.get(key) != new:
                why.append(f'its {what} is {new} bytes at strict widths, pinned {pin.get(key)} ({PINS}): a field was '
                           'added, removed or widened; if meant, update the pin (the fit decides whether a frame must '
                           'be added)')
    if r.loop['cutoff']:
        why.append(f'the processors\' loop still stops at `n < PAGE - {r.loop["cutoff"]}`: a processor\'s line can be '
                   'left out')
    if ('str', 'more ') in body:
        why.append('it still writes a `more` line')
    if frames is None or cap is None:
        why.append(f'no `const {frames_name}` or `const TEXT_FRAMES` in {PROCFS}')
    else:
        if frames > cap:
            why.append(f'{frames_name} {frames} is past TEXT_FRAMES {cap}')
        if f['need'] > frames * PAGE:
            why.append(f'the header\'s {head} bytes, {src.max} processor lines of up to {line} and one more (the '
                       f'reserve) need {f["need"]} bytes, past {frames_name} {frames} x {PAGE} = {frames * PAGE}')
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


def judge(procfs, smp, klock, pins, shipped):
    src = Source(procfs, smp, klock)
    lines = []
    for row, path, fn, frames in FILES:
        f, why = room(src, fn, frames, pins.get(fn))
        if f is None:
            lines.append(f'FAIL {row} {why}')
            continue
        figures = (f'{path} at smp.MAX {f["max"]} processors, every count at {DIGITS} digits: header {f["head"]} '
                   f'bytes, processor line up to {f["line"]}, {f["need"]} bytes with a line of reserve, '
                   f'{f["frames"]} frames')
        lines.append(f'FAIL {row} {figures}: {why}' if why else
                     f'PASS {row} {figures} ({f["frames"] * PAGE - f["need"]} bytes to spare); the sizes as pinned')
    lines.append(frames_row(src))
    lines.append(knobs_row(shipped))
    return lines


def selftest():
    smp, klock = 'pub const MAX: u64 = 64\n', 'pub const CLASSES: u64 = 3\n'

    def procfs(cpus_line='', held_line='', cutoff='', more=False, cframes=5, hframes=6, cap=8, head='',
               frames_of=None, name=True):
        more_s = ('    if i < total {\n        n = put_s(base, n, "more ")\n        n = put_dec(base, n, total - i)\n'
                  '        n = put_b(base, n, 10)\n    }\n') if more else ''
        fo = frames_of or ('fn frames_of(g: u64) -> u64 {\n    if g == G_PAXCPUS { return PAXCPUS_FRAMES }\n'
                           '    if g == G_PAXHELD { return PAXHELD_FRAMES }\n    1\n}\n')
        nm = 'fn held_name(c: u64) -> str {\n    if c == klock.C_FILE { return " file " }\n    " other "\n}\n'
        return (f'const PAGE: u64 = 4096\nconst TEXT_FRAMES: u64 = {cap}\nconst PAXCPUS_FRAMES: u64 = {cframes}\n'
                f'const PAXHELD_FRAMES: u64 = {hframes}\n' + (nm if name else '') + fo +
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
    pins = {'paxcpus': {'header': 31, 'line': 30}, 'paxheld': {'header': 118, 'line': 7}}
    field = '        n = put_s(base, n, " x ")\n        n = put_dec(base, n, x)\n'
    fields14 = ''.join(field.replace(' x ', f' x{k:02d} ') for k in range(14))   # 14 x (5 + 20) = 350
    ok_ship = {'kernel/a.lu': 'x', 'boot/b.S': 'y'}
    cases = {  # name: (procfs, pins, shipped, {row: '' green, else a word of its failure})
        'green': (procfs(), pins, ok_ship, {'PAXCPUS-ROOM': '', 'PAXHELD-ROOM': '', 'TEXT-FRAMES': '',
                                           'TEXT-KNOBS-SHIPPED': ''}),
        'one field added': (procfs(cpus_line=field), pins, ok_ship,
                            {'PAXCPUS-ROOM': 'longest processor line is 53 bytes at strict widths, pinned 30',
                             'PAXHELD-ROOM': ''}),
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
                                  pins, ok_ship, {'TEXT-FRAMES': "this row lists ['G_PAXCPUS', 'G_PAXHELD']"}),
        'no frames_of': (procfs(frames_of='fn other() {}\n'), pins, ok_ship, {'TEXT-FRAMES': 'no `frames_of`'}),
        'a knob in the shipped kernel': (procfs(), pins, {'kernel/testwords/testwords.lu': 'word("pax.textpad=")'},
                                         {'TEXT-KNOBS-SHIPPED': 'names pax.textpad'}),
        'no pin': (procfs(), {'paxcpus': pins['paxcpus']}, ok_ship, {'PAXHELD-ROOM': 'no pin'}),
    }
    bad = []
    for name, (p, pn, sh, want) in cases.items():
        got = {re.match(r'(PASS|FAIL) (\S+)', x)[2]: x for x in judge(p, smp, klock, pn, sh)}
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
    lines = judge(*((root / f).read_text() for f in (PROCFS, SMP, KLOCK)), pins, shipped)
    print('\n'.join(lines))
    return 0 if all(x.startswith('PASS ') for x in lines) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
