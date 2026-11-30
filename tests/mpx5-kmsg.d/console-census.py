#!/usr/bin/env python3
"""tests/mpx5-kmsg.d/console-census.py — CONSOLE-WRITERS: every way a byte reaches
the screen, held to one choke point (the owned console, notes/console-ownership.md).

    console-census.py ROOT [--table FILE]    the tree's census against console-writers.txt
    console-census.py --selftest             the judge on synthetic trees, each break red by name

Every kernel line reaches the screen through kernel/log, and kernel/log decides at a
line's first byte whether it is drawn (a session owns the console: never; the machine
is dying: always; else by level). That holds only while kernel/log is the one path, so
this census fails by name when:

  (a) a drawing or wire primitive gains a caller the committed list does not have, or
      loses one it has (`screen.put`, `screen.pointer`, `screen.attach`,
      `screen.release`, `screen.batch_begin`/`batch_end`, `screen.panic_reset`,
      `serial.put`, `serial.put_wire`, `serial.put_tty`, `log.inject`, and the triage
      drawing calls), by call, file and function;
  (b) a second user of the framebuffer's address appears: a module calling
      `boot_info.fb_address`, naming boot/screen.S's `pax_screen_*` storage or
      boot/triage.S's drawing, or an assembly file naming Limine's framebuffer request,
      that the committed list does not have;
  (c) `log.fatal()` (the machine is dying: every line from here is drawn) is called by
      a function the committed list does not have, or a function that writes a
      `PANIC` line does not call it before its first line.

It then prints (d), not compared: every kernel line ending (`log.end()`, `log.line(`)
in the modules kernel/kmain_console.lu reaches by `use`, with its function, its level
(`log.at`, else none: stored at 4) and whether a `log.quiet()` test in its function
can keep it unwritten. That is the list of writers; the rule covers each of them at
the choke point, so a new one needs no entry. `--table FILE` writes it as TSV.

Comments are left out before matching; string literals are left out of (a) and (b)
and read for (c) alone. Exit 0 when (a)-(c) hold, 1 otherwise, 2 on a usage error.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECT = HERE / 'console-writers.txt'

PRIMS = {
    'screen': r'(put|pointer|attach|release|batch_begin|batch_end|panic_reset)',
    'serial': r'(put|put_wire|put_tty)',
    'log': r'(inject)',
    'triage': r'(step|halted|fatal)',
}
FN = re.compile(r'\bfn\s+(\w+)\s*\(')


def strip(text, keep_strings=False):
    """Comments (and, unless kept, string literals) blanked; newlines kept."""
    pat = r'//[^\n]*|/\*[\s\S]*?\*/' if keep_strings else r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"'
    return re.sub(pat, lambda m: ''.join('\n' if c == '\n' else ' ' for c in m[0]), text)


def functions(text):
    """(line number, function or '<module>', line) for each line, by brace depth: a
    function runs from its `fn` line to the line that closes its body (a signature
    over several lines included)."""
    fn, depth, pending, out = '<module>', 0, False, []
    for no, line in enumerate(text.splitlines(), 1):
        m = FN.search(line)
        if m and depth == 0 and not line.lstrip().startswith('extern'):
            fn, pending = m[1], True
        out.append((no, fn, line))
        depth += line.count('{') - line.count('}')
        if '{' in line:
            pending = False
        if depth <= 0:
            depth = 0
            if not pending:
                fn = '<module>'
    return out


def module_of(path):
    p = Path(path)
    return p.parent.name if p.parent.name != 'kernel' else p.stem


def census(files):
    """files: {relative path: text}. The (a)-(c) observations as sets of tuples."""
    calls, fb, fatal, panic_fns = set(), set(), set(), {}
    for path, text in sorted(files.items()):
        if path.endswith('.S'):
            code = strip(text.replace('#', '//'))
            if re.search(r'\blimine_framebuffer_request\b', code):
                fb.add(('limine_framebuffer_request', path, '-'))
            continue
        own = module_of(path)
        code = strip(text)
        for no, fn, line in functions(code):
            for mod, names in PRIMS.items():
                if mod == own:
                    continue
                for m in re.finditer(r'\b' + mod + r'\.' + names + r'\s*\(', line):
                    calls.add((mod + '.' + m[1], path, fn))
            if re.search(r'\bboot_info\.fb_address\s*\(', line):
                fb.add(('boot_info.fb_address', path, fn))
            if re.search(r'\blimine_framebuffer_request\b', line):
                fb.add(('limine_framebuffer_request', path, fn))
            if own != 'screen' and re.search(r'\bpax_screen_\w+', line):
                fb.add(('pax_screen_storage', path, fn))
            if own != 'triage' and re.search(r'\bpax_triage_(?:stripe|fatal|halted)\b', line):
                fb.add(('pax_triage_drawing', path, fn))
            if own != 'log' and re.search(r'\blog\.fatal\s*\(\s*\)', line):
                fatal.add(('log.fatal', path, fn))
        # (c): a PANIC line's function must call log.fatal() before its first log call.
        lit = strip(text, keep_strings=True)
        first_log, fatal_at = {}, {}
        for no, fn, line in functions(lit):
            if re.search(r'"PANIC\b', line):
                panic_fns.setdefault((path, fn), None)
            if re.search(r'\blog\.fatal\s*\(\s*\)', line):
                fatal_at.setdefault(fn, no)
            elif re.search(r'\blog\.(put|line|put_byte|dec|hex|hex_n|end)\s*\(', line):
                first_log.setdefault(fn, no)
        for (p, fn) in list(panic_fns):
            if p == path:
                panic_fns[(p, fn)] = (fatal_at.get(fn), first_log.get(fn))
    return calls, fb, fatal, panic_fns


def load_expect(text):
    want = {'call': set(), 'fb': set(), 'fatal': set()}
    for raw in text.splitlines():
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        kind, what, path, fn = line.split()
        if kind not in want:
            raise ValueError(f'unknown kind {kind!r} in {raw!r}')
        want[kind].add((what, path, fn))
    return want


def judge(files, expect_text):
    """The FAIL lines for a tree against an expectation (empty: it holds)."""
    calls, fb, fatal, panic_fns = census(files)
    want = load_expect(expect_text)
    fails = []
    for what, path, fn in sorted(calls - want['call']):
        fails.append(f'FAIL CONSOLE-WRITERS a second caller of {what}: {path} {fn}')
    for what, path, fn in sorted(want['call'] - calls):
        fails.append(f'FAIL CONSOLE-WRITERS listed caller gone: {what} from {path} {fn}')
    for what, path, fn in sorted(fb - want['fb']):
        fails.append(f'FAIL CONSOLE-WRITERS a second user of the framebuffer: {what} in {path} {fn}')
    for what, path, fn in sorted(want['fb'] - fb):
        fails.append(f'FAIL CONSOLE-WRITERS listed framebuffer user gone: {what} in {path} {fn}')
    for what, path, fn in sorted(fatal - want['fatal']):
        fails.append(f'FAIL CONSOLE-WRITERS log.fatal() outside the panic paths: {path} {fn}')
    for what, path, fn in sorted(want['fatal'] - fatal):
        fails.append(f'FAIL CONSOLE-WRITERS a panic path does not mark the machine as dying: {path} {fn}')
    for (path, fn), (at, first) in sorted(panic_fns.items(), key=lambda x: x[0]):
        if at is None or (first is not None and first < at):
            fails.append(f'FAIL CONSOLE-WRITERS writes a PANIC line before log.fatal(): {path} {fn}')
    return fails


def tree(root):
    files = {}
    for p in sorted((root / 'kernel').rglob('*.lu')):
        files[str(p.relative_to(root))] = p.read_text()
    for p in sorted((root / 'boot').glob('*.S')):
        files[str(p.relative_to(root))] = p.read_text()
    return files


def closure(root, start='kernel/kmain_console.lu'):
    seen, todo, out = set(), [start], []
    while todo:
        f = todo.pop(0)
        if f in seen:
            continue
        seen.add(f)
        p = root / f
        if not p.exists():
            continue
        out.append(f)
        for m in re.finditer(r'(?m)^use\s+(\w+)\s*$', p.read_text()):
            todo.append(f'kernel/{m[1]}/{m[1]}.lu')
    return sorted(out)


def lines_table(root):
    """(d): every kernel line ending in kmain_console's modules."""
    rows = []
    for f in closure(root):
        text = (root / f).read_text()
        lit = strip(text, keep_strings=True)
        code = strip(text)
        group, level, first, fn_lines = [], '-', '', functions(lit)
        quiet_fns = {fn for _, fn, line in fn_lines if 'log.quiet()' in line}
        for (no, fn, line), (_, _, cline) in zip(fn_lines, functions(code)):
            a = re.search(r'\blog\.at\(\s*([^)]*)\)', line)
            if a:
                level = a[1].replace('log.', '')
            p = re.search(r'\blog\.(?:put|line)\(\s*"((?:\\.|[^"\\])*)"', line)
            if p and not first:
                first = p[1]
            if re.search(r'\blog\.(end\(\)|line\()', cline):
                rows.append((f, no, fn, level, 'quiet-guard' if fn in quiet_fns else '-', first[:60]))
                level, first = '-', ''
            if FN.search(line):
                level, first = '-', ''
    return rows


FIXTURE = {
    'kernel/log/log.lu': 'use serial\nuse screen\nfn emit(b: u8) {\n    serial.put(b)\n    serial.put_wire(b)\n    screen.panic_reset()\n}\npub fn fatal() {\n}\n',
    'kernel/serial/serial.lu': 'use screen\npub fn put(b: u8) {\n    screen.put(b)\n}\npub fn put_tty(b: u8) {\n    screen.put(b)\n}\n',
    'kernel/screen/screen.lu': 'extern "c" let pax_screen_state: *u64\npub fn put(b: u8) {\n}\n',
    'kernel/fb/fb.lu': 'pub fn start() {\n    let va = boot_info.fb_address()\n    screen.attach(va)\n}\n',
    'kernel/user/user.lu': 'fn write() {\n    serial.put_tty(1)\n}\n',
    'kernel/panic/panic.lu': 'pub fn fail(what: str) {\n    log.fatal()\n    log.put("PANIC ")\n    log.end()\n}\n',
    'kernel/dhcp/dhcp.lu': 'fn nak() {\n    log.put("NAK")\n    log.end()\n}\n',
    'boot/start.S': '        .globl limine_framebuffer_request\nlimine_framebuffer_request:\n',
}
FIXTURE_EXPECT = """
call serial.put kernel/log/log.lu emit
call serial.put_wire kernel/log/log.lu emit
call screen.panic_reset kernel/log/log.lu emit
call screen.put kernel/serial/serial.lu put
call screen.put kernel/serial/serial.lu put_tty
call screen.attach kernel/fb/fb.lu start
call serial.put_tty kernel/user/user.lu write
fb boot_info.fb_address kernel/fb/fb.lu start
fb limine_framebuffer_request boot/start.S -
fatal log.fatal kernel/panic/panic.lu fail
"""


def selftest():
    def run(name, change, want):
        files = dict(FIXTURE)
        change(files)
        got = judge(files, FIXTURE_EXPECT)
        ok = (not got) if want is None else any(want in g for g in got)
        print(f'{"PASS" if ok else "FAIL"} console-census-selftest {name}' + ('' if ok else f': {got}'))
        return ok

    def edit(path, old, new):
        def f(files):
            assert old in files[path], (path, old)
            files[path] = files[path].replace(old, new, 1)
        return f

    def add(path, text):
        def f(files):
            files[path] = files.get(path, '') + text
        return f

    cases = [
        ('fixture-holds', lambda f: None, None),
        ('a-second-serial-put', add('kernel/dhcp/dhcp.lu', 'fn raw() {\n    serial.put(1)\n}\n'),
         'a second caller of serial.put: kernel/dhcp/dhcp.lu raw'),
        ('a-second-caller-inside-log', add('kernel/log/log.lu', 'pub fn raw(b: u8) {\n    serial.put(b)\n}\n'),
         'a second caller of serial.put: kernel/log/log.lu raw'),
        ('a-second-screen-put', add('kernel/user/user.lu', 'fn draw() {\n    screen.put(65)\n}\n'),
         'a second caller of screen.put: kernel/user/user.lu draw'),
        ('a-caller-gone', edit('kernel/user/user.lu', 'serial.put_tty(1)', 'let _x = 1'),
         'listed caller gone: serial.put_tty from kernel/user/user.lu write'),
        ('a-second-framebuffer-user', add('kernel/dhcp/dhcp.lu', 'fn peek() {\n    let a = boot_info.fb_address()\n}\n'),
         'a second user of the framebuffer: boot_info.fb_address in kernel/dhcp/dhcp.lu peek'),
        ('screen-storage-elsewhere', add('kernel/user/user.lu', 'extern "c" let pax_screen_cells: *u64\n'),
         'a second user of the framebuffer: pax_screen_storage in kernel/user/user.lu'),
        ('another-assembly-framebuffer', add('boot/other.S', '        movq limine_framebuffer_request+40(%rip), %rax\n'),
         'a second user of the framebuffer: limine_framebuffer_request in boot/other.S'),
        ('fatal-outside', edit('kernel/dhcp/dhcp.lu', '    log.put("NAK")', '    log.fatal()\n    log.put("NAK")'),
         'log.fatal() outside the panic paths: kernel/dhcp/dhcp.lu nak'),
        ('panic-path-unmarked', edit('kernel/panic/panic.lu', '    log.fatal()\n', ''),
         'a panic path does not mark the machine as dying: kernel/panic/panic.lu fail'),
        ('panic-line-before-fatal', edit('kernel/panic/panic.lu', '    log.fatal()\n    log.put("PANIC ")\n',
                                         '    log.put("PANIC ")\n    log.fatal()\n'),
         'writes a PANIC line before log.fatal(): kernel/panic/panic.lu fail'),
        ('a-new-panic-line', add('kernel/dhcp/dhcp.lu', 'fn die() {\n    log.put("PANIC dhcp")\n    log.end()\n}\n'),
         'writes a PANIC line before log.fatal(): kernel/dhcp/dhcp.lu die'),
        ('comments-ignored', add('kernel/dhcp/dhcp.lu', '// serial.put(1) and screen.put(2) in prose\n'), None),
        ('strings-ignored', add('kernel/dhcp/dhcp.lu', 'fn say() {\n    log.put("serial.put(1)")\n    log.end()\n}\n'), None),
    ]
    good = all([run(*c) for c in cases])
    print(('PASS' if good else 'FAIL') + f' console-census-selftest {len(cases)} cases')
    return 0 if good else 1


def main(argv):
    if argv[1:] == ['--selftest']:
        return selftest()
    if len(argv) not in (2, 4) or (len(argv) == 4 and argv[2] != '--table'):
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    root = Path(argv[1]).resolve()
    fails = judge(tree(root), EXPECT.read_text())
    for f in fails:
        print(f)
    rows = lines_table(root)
    if len(argv) == 4:
        with open(argv[3], 'w') as w:
            w.write('file\tline\tfunction\tlevel\tquiet\tfirst literal\n')
            for r in rows:
                w.write('%s\t%d\t%s\t%s\t%s\t%s\n' % r)
    mods = len({r[0] for r in rows})
    quiet = sum(1 for r in rows if r[4] != '-')
    print(f'console-census: {len(rows)} kernel line endings in {mods} files of kmain_console\'s modules, '
          f'{quiet} in a function that tests quiet (the writers; not compared)')
    if fails:
        return 1
    calls, fb, fatal, _ = census(tree(root))
    print(f'PASS CONSOLE-WRITERS {len(calls)} primitive callers, {len(fb)} framebuffer users and '
          f'{len(fatal)} panic paths as listed; kernel/log is the one path for kernel lines')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
