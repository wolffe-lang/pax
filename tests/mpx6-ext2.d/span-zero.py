#!/usr/bin/env python3
"""pax#652's SPAN-ZERO: a file span that came back empty ends the loop that asked for it.

  span-zero.py ROOT        the row for a checkout (exit 1 when red)
  span-zero.py --selftest  the checker on made-up functions, then every zero test in ROOT's kernel/ (this checkout's)
                           taken out in turn: each one taken out must be refused

kernel/tree's `span` (and kernel/volume's and kernel/ext2's span readers under it) answers a count of 0 when a
file's block cannot be had: a device error, a block pointer past the volume's end, no buffer. A caller that adds
that count to its progress and asks again never ends, with the kernel lock held (pax#652: sendfile's targets,
file_put under sendfile and copy_file_range, the kernel's ELF load). In every .lu file under kernel/ (test kernels
too), each `let (ADDR, COUNT) = <reader>(...)` inside a `while` loop must be followed, before COUNT is used in any
other way, by `if COUNT == 0 { ... }` whose block leaves (break or return), or by an `if` that compares COUNT and
uses the span only under it (a test kernel's `if a != 0 && n == BS`). A call outside a loop is asked once.
Readers: tree.span, span (inside kernel/tree), volume.rspan, volume.payload_span, ext2.rspan, rspan and
payload_span (inside kernel/ext2). One caller is excused by name, with why: kernel/tree's `target`, which reaches
`span` only for a file in memory (a volume's file returns earlier through kernel/volume), whose span is never empty
inside its size.

Prints `PASS SPAN-ZERO ...` or one `FAIL SPAN-ZERO: <file>:<function>: ...` line a site. Exit 0 or 1.
"""
import pathlib
import re
import sys

FN = re.compile(r'^(?:pub )?fn (\w+)\s*\(')
CALL = re.compile(r'let \((\w+),\s*(\w+)\)\s*=\s*((?:tree\.|volume\.|ext2\.)?(?:span|rspan|payload_span))\(')
LOCAL_OK = {'span': 'tree/tree.lu', 'rspan': 'ext2/ext2.lu', 'payload_span': 'ext2/ext2.lu'}
EXCUSED = {('tree/tree.lu', 'target'): "a file in memory: a volume's file returned earlier through kernel/volume"}


def code(text):
    out = []
    for line in text.splitlines():
        cut, quoted = len(line), False
        for i, ch in enumerate(line):
            if ch == '"':
                quoted = not quoted
            elif not quoted and line.startswith('//', i):
                cut = i
                break
        out.append(line[:cut])
    return '\n'.join(out)


def functions(text):
    """[(name, body)] of the top-level functions (to the first `}` at column 0), comments stripped."""
    out, name, body = [], None, []
    for line in code(text).splitlines():
        m = FN.match(line)
        if name is None and m:
            name, body = m[1], [line]
            continue
        if name is not None:
            body.append(line)
            if line == '}':
                out.append((name, '\n'.join(body)))
                name = None
    return out


def block(text, start):
    """The text of the brace block opening at or after `start`, and the index past it."""
    i = text.index('{', start)
    depth, j = 0, i
    while j < len(text):
        depth += {'{': 1, '}': -1}.get(text[j], 0)
        j += 1
        if depth == 0:
            break
    return text[i:j], j


def in_loop(body, at):
    """Whether position `at` of `body` lies inside a `while` block."""
    for m in re.finditer(r'\bwhile\b', body[:at]):
        _blk, end = block(body, m.start())
        if end > at:
            return True
    return False


def sites(path, text):
    """[(function, reader, count, guard, ok, why)] for every span call inside a loop in `text` (`path` under
    kernel/); guard is 'zero' (`if COUNT == 0 {` that leaves), 'gate' (the span used only under an `if` that
    compares COUNT) or ''."""
    out = []
    for name, body in functions(text):
        for m in CALL.finditer(body):
            reader, count = m[3], m[2]
            if '.' not in reader and LOCAL_OK.get(reader) != path:
                continue  # a name of the same spelling in another module is not a span reader
            if not in_loop(body, m.start()):
                continue  # one call, one answer: no loop asks again
            rest = body[m.end():]
            depth, k = 1, 0  # the call's own argument list ends at its matching parenthesis
            while k < len(rest) and depth:
                depth += {'(': 1, ')': -1}.get(rest[k], 0)
                k += 1
            after = rest[k:]
            use = re.search(r'\b' + re.escape(count) + r'\b', after)
            guard, why = '', 'its count is never looked at'
            if use:
                stmt = after[after[:use.start()].rfind('\n') + 1:]
                first = ' '.join(stmt.split('\n', 1)[0].split())
                if re.match(r'\s*if ' + re.escape(count) + r' == 0 \{', stmt):
                    blk, _ = block(stmt, 0)
                    if re.search(r'\b(break|return)\b', blk):
                        guard, why = 'zero', ''
                    else:
                        why = 'its zero test does not leave the loop'
                elif re.match(r'if .*\b' + re.escape(count) + r'\s*(==|!=)\s*\w', first):
                    guard, why = 'gate', ''
                else:
                    why = f'`{count}` used before a test against 0: {first}'
            out.append((name, reader, count, guard, bool(guard), why))
    return out


def check(texts):
    bad, n, guarded = [], 0, 0
    for path, text in sorted(texts.items()):
        for name, reader, count, _guard, ok, why in sites(path, text):
            n += 1
            if ok:
                guarded += 1
            elif (path, name) not in EXCUSED:
                bad.append(f'{path}:{name}: `{reader}`: {why}')
    return bad, n, guarded


def sources(root):
    k = pathlib.Path(root) / 'kernel'
    return {str(p.relative_to(k)): p.read_text() for p in sorted(k.rglob('*.lu'))}


def selftest(root):
    bad = []
    made = {
        'files/files.lu': 'fn ok(i: u64) -> u64 {\n    while done < k {\n        let (src, c) = tree.span(i, off, k)\n'
                          '        if c == 0 {\n            break\n        }\n        done += c\n    }\n    done\n}\n'
                          'fn spins(i: u64) -> u64 {\n    while done < k {\n        let (src, c) = tree.span(i, off, k)\n'
                          '        put(src, c)\n        done += c\n    }\n    done\n}\n'
                          'fn late(i: u64) -> u64 {\n    while done < k {\n        let (src, c) = tree.span(i, off, k)\n'
                          '        done += c\n        if c == 0 {\n            break\n        }\n    }\n    done\n}\n'
                          'fn stays(i: u64) -> u64 {\n    while done < k {\n        let (src, c) = tree.span(i, off, k)\n'
                          '        if c == 0 {\n            x = 1\n        }\n        done += c\n    }\n    done\n}\n'
                          'fn other(i: u64) -> u64 {\n    let (a, b) = span(i, 0, 1)\n    a + b\n}\n',
        'tree/tree.lu': 'pub fn target(i: u64) -> u64 {\n    while done < k {\n        let (src, c) = span(i, done, k)\n'
                        '        bcopy(d, src, c)\n        done += c\n    }\n    done\n}\n',
    }
    got, n, _g = check(made)
    want = {'files/files.lu:spins', 'files/files.lu:late', 'files/files.lu:stays'}
    if {g.split(': `')[0] for g in got} != want or n != 5:
        bad.append(f'made-up functions: {got} ({n} sites)')
    # every zero test of this checkout taken out in turn
    texts = sources(root)
    _b, n, guarded = check(texts)
    if guarded < 5:
        bad.append(f'only {guarded} guarded span calls found in kernel/ ({n} calls): the census reads nothing')
    planted, zero = 0, sum(1 for p, t in texts.items() for x in sites(p, t) if x[3] == 'zero')
    for path, text in texts.items():
        for m in re.finditer(r'(?m)^(\s*)if (\w+) == 0 \{', text):
            prev = text[:m.start()].rstrip().rsplit('\n', 1)[-1]  # the zero test right after its span call
            cm = CALL.search(prev)
            if not cm or cm[2] != m[2]:
                continue
            _blk, end = block(text, m.start())
            mutated = dict(texts)
            mutated[path] = text[:m.start()] + text[end:]
            if not set(check(mutated)[0]) - set(check(texts)[0]):
                if any(x[3] == 'zero' for x in sites(path, text) if x[2] == m[2]):
                    bad.append(f'taking out the zero test at {path}:{text[:m.start()].count(chr(10)) + 1} was not refused')
                continue
            planted += 1
    if planted != zero:
        bad.append(f'{planted} zero tests refused when taken out, {zero} found: a guard not right after its call')
    return bad, planted


def main(argv):
    if len(argv) == 2 and argv[1] == '--selftest':
        root = pathlib.Path(__file__).resolve().parents[2]
        bad, planted = selftest(root)
        for b in bad:
            print('span-zero selftest: FAIL ' + b)
        print(f'span-zero selftest: {"FAIL" if bad else "ok"} (five made-up callers; {planted} zero tests of kernel/ each refused when taken out)')
        return 1 if bad else 0
    if len(argv) != 2:
        print('usage: span-zero.py ROOT | --selftest', file=sys.stderr)
        return 2
    bad, n, guarded = check(sources(argv[1]))
    if bad:
        for b in bad:
            print('FAIL SPAN-ZERO: ' + b)
        return 1
    print(f'PASS SPAN-ZERO: {n} span calls in kernel/, {guarded} leave at a count of 0, '
          f'{n - guarded} excused by name ({", ".join(f"{p}:{f}" for p, f in EXCUSED)})')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
