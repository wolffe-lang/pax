#!/usr/bin/env python3
"""PAXCPUS-ROOM: /proc/pax-cpus holds every processor's line, whatever the counts, at the processors the suites boot.

kernel/procfs's `paxcpus` writes /proc/pax-cpus into one page: its header lines, then one line a processor while the
line would start short of the page's reserve (`while i < total && n < PAGE - R`), then `more N` for the lines it left
out. A field added to a line makes every line longer; at 16 processors the last lines stop being written and the rows
that read every processor's line fail at a 16-processor boot (a hosted run lost cpu 15's line at 3,890 bytes). This
row bounds the text from the source, without a boot:

- every number `put_dec` prints at DIGITS (20: a u64's most), but the processor's index (the loop's own `i`, and
  `total - i` in the `more` line) at the digits of PROCESSORS - 1 and its APIC ID (`smp.apic_of(i)`, 32 bits) at
  APIC_DIGITS; `put_hex16` at 16, `put_b` at 1, `put_s` its string's bytes;
- each `if` its longest branch, whether or not the branches can meet (an over-estimate, never an under-estimate);
- the processors' loop PROCESSORS times; any other loop, or any other call that writes the page, cannot be bounded
  and fails the row by name.

It passes when the longest processor line fits the reserve R (a line written is never cut at the page's end), and the
PROCESSORS-th line starts before PAGE - R (every processor's line is written: no `more`).

  room.py ROOT          the row on the tree at ROOT: PASS or FAIL PAXCPUS-ROOM, exit 0 or 1
  room.py --selftest    the row on canned sources: each case red or green as it should be
"""
import re
import sys
from pathlib import Path

PROCESSORS = 16   # the most any suite boots (tests/mpx6-smp, tests/mpx6-firmware, mpx6-ext2-cache's klock boots)
DIGITS = 20       # a u64 printed in decimal, at its most
APIC_DIGITS = 10  # an APIC ID: 32 bits (x2APIC)
FILE = 'kernel/procfs/procfs.lu'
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


class Unbounded(Exception):
    pass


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
                if ts[j][1] in ('(', '{', '['):
                    depth += 1
                elif ts[j][1] in (')', '}', ']'):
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
            return ('if', branches, True), i
        return ('if', branches, False), i


def args(ts):
    """A call's arguments, split at top-level commas: `NAME ( a , b , c )` -> [[a], [b], [c]]."""
    out, cur, depth = [], [], 0
    for t in ts[2:-1]:
        if t[1] in ('(', '{', '[') and t[0] == 'op':
            depth += 1
        elif t[1] in (')', '}', ']') and t[0] == 'op':
            depth -= 1
        if depth == 0 and t == ('op', ','):
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    out.append(cur)
    return out


def string_bytes(ts):
    """A put_s argument's longest bytes: a string, or `if COND { "a" } else { "b" }` (one string each branch)."""
    if len(ts) == 1 and ts[0][0] == 'str':
        return len(ts[0][1].encode())
    if ts and ts[0] == ('id', 'if'):
        branches = re.findall(r"\{ ('(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\") \}", text(ts))
        strs = [v for k, v in ts if k == 'str']
        if len(branches) == len(strs) >= 2 and text(ts).count('{') == len(strs):
            return max(len(v.encode()) for v in strs)
    raise Unbounded(f'put_s of `{text(ts)}`, not a string')


class Room:
    def __init__(self, index=None):
        self.index = index        # the processors' loop variable, inside its body
        self.problems = []

    def width(self, expr):
        t = text(expr)
        if self.index and t == self.index:
            return len(str(PROCESSORS - 1))
        if self.index and t in (f'total - {self.index}',):
            return len(str(PROCESSORS))
        if self.index and t == f'smp . apic_of ( {self.index} )':
            return APIC_DIGITS
        return DIGITS

    def stmt(self, ts):
        if len(ts) < 3 or ts[0] != ('id', 'n') or ts[1] != ('op', '='):
            return 0
        rhs = ts[2:]
        if rhs == [('id', 'n')]:
            return 0
        if len(rhs) >= 3 and rhs[0][0] == 'id' and rhs[1] == ('op', '('):
            name, a = rhs[0][1], args(rhs)
            if name == 'put_s' and len(a) == 3:
                try:
                    return string_bytes(a[2])
                except Unbounded as e:
                    self.problems.append(str(e))
                    return 0
            if name == 'put_dec' and len(a) == 3:
                return self.width(a[2])
            if name == 'put_b' and len(a) == 3:
                return 1
            if name == 'put_hex16' and len(a) == 3:
                return 16
        self.problems.append(f'`{text(ts)}` writes the page by a call this row cannot bound')
        return 0

    def nodes(self, nodes):
        total = 0
        for node in nodes:
            if node[0] == 'stmt':
                total += self.stmt(node[1])
            elif node[0] == 'if':
                total += max([self.nodes(b) for b in node[1]] + [0])
            elif node[0] == 'while':
                self.problems.append(f'a loop this row cannot bound: `while {text(node[1])}`')
        return total


def judge(src):
    """(figures, why): why '' when every processor's line fits, else the reasons."""
    ts = tokens(src)
    page = re.findall(r'^\s*const PAGE: u64 = (\d+)\b', src, re.M)
    body = function(ts, 'paxcpus')
    if body is None or len(page) != 1:
        return None, f'{FILE} has no `paxcpus`, or not one `const PAGE`'
    page = int(page[0])
    nodes, _ = block(body, 0)
    loops = []
    for k, node in enumerate(nodes):
        if node[0] == 'while':
            m = re.fullmatch(r'(\w+) < total && n < PAGE - (\d+)', text(node[1]))
            first = next((x for x in node[2] if x[0] == 'stmt'), None)
            if m and first and text(first[1]) == "n = put_s ( base , n , 'cpu ' )":
                loops.append((k, m[1], int(m[2])))
    if len(loops) != 1:
        return None, f'`paxcpus` has {len(loops)} processors\' loops (`while i < total && n < PAGE - R` writing ' \
                     '`cpu `), one wanted'
    k, index, reserve = loops[0]
    head = Room()
    h = head.nodes(nodes[:k])
    line = Room(index)
    l = line.nodes(nodes[k][2])
    f = dict(page=page, reserve=reserve, head=h, line=l, start=h + (PROCESSORS - 1) * l, total=h + PROCESSORS * l)
    why = [f'the header: {p}' for p in head.problems] + [f'a processor\'s line: {p}' for p in line.problems]
    if l > reserve:
        why.append(f'the longest processor line, {l} bytes, is past the {reserve}-byte reserve: a line started just '
                   f'short of {page - reserve} is cut at the page\'s end')
    if f['start'] >= page - reserve:
        why.append(f'the header\'s {h} bytes and {PROCESSORS - 1} processor lines of up to {l} put the '
                   f'{PROCESSORS}th line at byte {f["start"]}, not short of {page - reserve} (PAGE - {reserve}): '
                   f'it is not written ({f["total"]} bytes wanted, {page} in the page)')
    return f, '; '.join(why)


def line(f, why):
    if f is None:
        return f'FAIL PAXCPUS-ROOM {why}'
    figures = (f'{PROCESSORS} processors, every count at {DIGITS} digits: header {f["head"]} bytes, processor line up '
               f'to {f["line"]} (reserve {f["reserve"]}), the {PROCESSORS}th line at {f["start"]} (cutoff '
               f'{f["page"] - f["reserve"]}), {f["total"]} of {f["page"]} bytes')
    if why:
        return f'FAIL PAXCPUS-ROOM {figures}: {why}'
    return (f'PASS PAXCPUS-ROOM {figures}: every processor\'s line written, none cut '
            f'({f["page"] - f["reserve"] - f["start"]} bytes to spare at the cutoff)')


def selftest():
    def src(head='', line='', reserve=240, extra_loop=False, page=4096, call=''):
        loop = (f'    while i < total && n < PAGE - {reserve} {{\n'
                '        n = put_s(base, n, "cpu ")\n        n = put_dec(base, n, i)\n'
                '        n = put_s(base, n, " apic ")\n        n = put_dec(base, n, smp.apic_of(i))\n'
                '        if i == 0 {\n            n = put_s(base, n, if i == 0 { " boot current " } else { " runs " })\n'
                '        } else if r == 0 {\n            n = put_s(base, n, " parked")\n        } else {\n'
                '            n = put_s(base, n, " never entered")\n        }\n'
                f'{line}        n = put_b(base, n, 10)\n        i += 1\n    }}\n')
        more = ('    if i < total {\n        n = put_s(base, n, "more ")\n        n = put_dec(base, n, total - i)\n'
                '        n = put_b(base, n, 10)\n    }\n    n\n')
        given = '    while gd < block.count() && n < PAGE - 160 {\n        gd += 1\n    }\n' if extra_loop else ''
        return (f'const PAGE: u64 = {page}\n/// doc: `while i < total && n < PAGE - 9`\nfn other() {{}}\n'
                'fn paxcpus(base: u64) -> u64 {\n    var n: u64 = 0\n    n = put_s(base, n, "available ")  // a comment\n'
                f'    n = put_dec(base, n, smp.total())\n    n = put_b(base, n, 10)\n{head}{given}{call}'
                '    let total = smp.total()\n    var i: u64 = 0\n' + loop + more + '}\n')
    # the canned line: "cpu " 4 + 2 + " apic " 6 + 10 + " boot current " 14 + "\n" 1 = 37; the header 10 + 20 + 1 = 31
    counters = ''.join(f'        n = put_s(base, n, " k{k} ")\n        n = put_dec(base, n, percpu.get(r, {k}))\n'
                       for k in range(8))   # 8 x (4 + 20) = 192: a line of 229
    cases = {  # name: (source, wanted: '' green, else a word of the failure)
        'small': (src(), ''),
        'counters': (src(line=counters), ''),
        'one-more-counter': (src(line=counters + '        n = put_s(base, n, " x ")\n        n = put_dec(base, n, x)\n'),
                             'past the 240-byte reserve'),
        'line-past-reserve': (src(line=counters, reserve=200), 'past the 200-byte reserve'),
        'header-grows': (src(head='    n = put_s(base, n, "' + 'h' * 400 + '")\n', line=counters), 'is not written'),
        'unbounded-loop': (src(extra_loop=True), 'cannot bound: `while gd'),
        'unknown-call': (src(call='    n = io_line(base, n, "io-reads", 1, "meta")\n'), 'by a call this row cannot bound'),
        'no-loop': (src().replace('while i < total', 'while i < count'), "0 processors' loops"),
        'no-function': (src().replace('fn paxcpus', 'fn paxcpu'), 'no `paxcpus`'),
    }
    bad = []
    for name, (s, want) in cases.items():
        f, why = judge(s)
        got = line(f, why)
        ok = got.startswith('PASS ') if want == '' else (got.startswith('FAIL ') and want in got)
        if not ok:
            bad.append(f'{name}: {got}')
    f, _ = judge(src())
    if not f or (f['head'], f['line']) != (31, 37):
        bad.append(f'small: the figures {f and (f["head"], f["line"])}, want (31, 37)')
    if bad:
        print('FAIL PAXCPUS-ROOM-SELFTEST ' + ' | '.join(bad))
        return 1
    print(f'PASS PAXCPUS-ROOM-SELFTEST {len(cases) + 1} cases, each red or green as it should be')
    return 0


def main(argv):
    if argv == ['--selftest']:
        return selftest()
    if len(argv) != 1:
        print(__doc__)
        return 2
    f, why = judge((Path(argv[0]) / FILE).read_text())
    print(line(f, why))
    return 0 if f is not None and not why else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
