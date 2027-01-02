#!/usr/bin/env python3
"""tests/mpx3-conspeed.d/visible.py: a byte to the terminal on the screen asks nothing about any other terminal.

    visible.py kernel/screen/screen.lu      visible.py --selftest

Every function of the module that `put`, `flush` or, for a numbered terminal, `line_byte` can reach is read, and none may name the terminal selected, whether it
is hidden, or which one is shown. Two are left out, neither on the way of an ordinary byte: `keep`, a line written while
the screen is busy, and `repaint_palette`, once for each change of the palette. Prints `PASS C12 ...` or `FAIL C12 ...`;
exit 0 or 1."""
from pathlib import Path
import re
import sys

ASKS = re.compile(r'\b(selected|hidden|select_line|rest|shown)\(|\bS_(HIDDEN|SHOWN)\b')
APART = {'keep', 'repaint_palette'}


def functions(text):
    lines = re.sub(r'//.*', '', text).split('\n')
    out = {}
    for i, line in enumerate(lines):
        m = re.match(r'(?:pub )?fn (\w+)\(', line)
        if m:
            end = i  # a function on one line ends there, any other at the next brace in the first column
            if not line.rstrip().endswith('}'):
                while not lines[end].startswith('}'):
                    end += 1
            out[m.group(1)] = '\n'.join(lines[i:end + 1])
    return out


def check(text):
    code = functions(text)
    todo, seen = ['put', 'flush'], set()
    if any(f not in code for f in todo):
        return None, []
    todo += [f for f in ['line_byte'] if f in code]
    while todo:
        f = todo.pop()
        if f in seen or f in APART:
            continue
        seen.add(f)
        body = code[f].split('{', 1)[1]
        todo += [g for g in re.findall(r'(?<![.\w])(\w+)\(', body) if g in code]
    return len(seen), sorted(f for f in seen if ASKS.search(code[f].split('{', 1)[1]))


def selftest():
    good = 'pub fn put(b: u8) {\n    cell(b) // selected()\n}\nfn cell(i: u64) -> u64 { i }\nfn flush() {\n    cell(1)\n}\n'
    late = good.replace('{ i }', '{ i + deep() }') + 'fn deep() -> u64 {\n    sv(S_HIDDEN)\n}\n'
    slow = good.replace('cell(b)', 'keep(b)') + 'fn keep(b: u8) {\n    select_line(0)\n}\n'
    assert check(good) == (3, [])
    assert check(late) == (4, ['deep'])
    assert check(slow)[1] == []
    assert check('fn cell() { 1 }')[0] is None
    print('PASS C12 selftest: a question two calls down is found, one in a comment or on the slow path is not')


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        selftest()
        sys.exit(0)
    n, asks = check(Path(sys.argv[1]).read_text())
    if n is None:
        print('FAIL C12 no put or no flush to read')
    elif asks:
        print(f'FAIL C12 on the way of a visible byte, {len(asks)} of {n} functions ask about another terminal: {" ".join(asks)}')
    else:
        print(f'PASS C12 the {n} functions a visible byte can reach ask nothing about another terminal')
    sys.exit(0 if n and not asks else 1)
