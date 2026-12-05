#!/usr/bin/env python3
"""GUEST-LINK: before any build, compile and link every freestanding guest program tests/mpx6-smp builds (its
`gcc -nostdlib ...` lines, read from the suite itself with their continuations), with the suite's own flags and
-Werror=implicit-function-declaration, into a temporary directory. A call to a function that does not exist then
fails here, by program and symbol, instead of inside the build after the kernels. The compiler is gcc when it
targets x86-64 Linux; PAX_GUEST_CC names another (a cross clang with its linker, say). With neither the check says
NOT-RUN and why, never PASS."""
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile

EXTRA = ['-Werror=implicit-function-declaration']


def commands(driver):
    """(output name, flags, source) for each freestanding guest build line in the suite's text."""
    text = re.sub(r'\\\n\s*', ' ', driver)
    found = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith('gcc -nostdlib '):
            continue
        t = shlex.split(s)
        i = t.index('-o')
        out, src = t[i + 1], t[-1]
        if not (out.startswith('$work/') and src.startswith('tests/mpx6-smp.d/') and src.endswith('.c')):
            raise ValueError('unreadable guest build line: ' + s)
        flags = [x for j, x in enumerate(t[1:-1], 1) if j not in (i, i + 1)]
        found.append((out[len('$work/'):], flags, src))
    return found


def toolchain():
    named = os.environ.get('PAX_GUEST_CC', '').strip()
    if named:
        return shlex.split(named), 'PAX_GUEST_CC'
    try:
        machine = subprocess.run(['gcc', '-dumpmachine'], capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        machine = ''
    if re.match(r'x86_64-.*linux', machine):
        return ['gcc'], 'gcc ' + machine
    return None, 'gcc ' + (machine or 'absent')


def elf_exec(path):
    """A 64-bit little-endian x86-64 ELF of type EXEC (static, not position independent)."""
    try:
        b = path.read_bytes()[:20]
    except OSError:
        return False
    return (len(b) == 20 and b[:4] == b'\x7fELF' and b[4] == 2 and b[5] == 1
            and int.from_bytes(b[16:18], 'little') == 2 and int.from_bytes(b[18:20], 'little') == 62)


def build(cc, flags, src, out, root):
    """None when the program compiles, links and is a static x86-64 executable; else why, by its diagnostics."""
    try:
        r = subprocess.run(cc + flags + EXTRA + ['-o', str(out), str(root / src)], capture_output=True, text=True,
                           timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return type(e).__name__ + ' ' + str(e)
    if r.returncode != 0:
        lines = [l.strip() for l in (r.stdout + r.stderr).splitlines()
                 if re.search(r'error|undefined reference|undefined symbol', l)]
        return 'exit ' + str(r.returncode) + ': ' + ('; '.join(lines[:4]) or (r.stdout + r.stderr).strip()[-300:])
    if not elf_exec(out):
        return 'not a static x86-64 ELF executable'
    return None


def check(root):
    root = pathlib.Path(root)
    try:
        cmds = commands((root / 'tests/mpx6-smp').read_text())
    except (OSError, ValueError) as e:
        print('FAIL GUEST-LINK: ' + type(e).__name__ + ' ' + str(e))
        return 1
    names = [o for o, _, _ in cmds]
    if 'smpprobe' not in names:
        print('FAIL GUEST-LINK: the suite builds no smpprobe from tests/mpx6-smp.d/probe.c')
        return 1
    cc, what = toolchain()
    if cc is None:
        print('NOT-RUN GUEST-LINK: no x86-64 Linux guest compiler (' + what + '); PAX_GUEST_CC names one')
        return 0
    print('INFO GUEST-LINK toolchain: ' + what)
    bad = []
    with tempfile.TemporaryDirectory() as td:
        for out, flags, src in cmds:
            why = build(cc, flags, src, pathlib.Path(td) / out, root)
            if why:
                bad.append(out + ' (' + src + '): ' + why)
    if bad:
        print('FAIL GUEST-LINK: ' + '; '.join(bad))
        return 1
    print('PASS GUEST-LINK: ' + str(len(cmds)) + ' freestanding guest programs (' + ', '.join(names) +
          ") compile and link with the suite's own flags and -Werror=implicit-function-declaration; each a static "
          'x86-64 ELF executable')
    return 0


def selftest():
    d = ('x\n        gcc -nostdlib -static -O2 -Wall \\\n            -o "$work/smpprobe" tests/mpx6-smp.d/probe.c\n'
         '  gcc -nostdlib -static -DEX_TAG=65 -o "$work/smpexeca" tests/mpx6-smp.d/execsig.c\n'
         '  gcc -O2 -static -Wall -Wextra -o "$b/bench" tests/mpx6-smp.d/bench.c\n')
    assert commands(d) == [('smpprobe', ['-nostdlib', '-static', '-O2', '-Wall'], 'tests/mpx6-smp.d/probe.c'),
                           ('smpexeca', ['-nostdlib', '-static', '-DEX_TAG=65'], 'tests/mpx6-smp.d/execsig.c')]
    try:
        commands('gcc -nostdlib -o "$elsewhere/x" tests/mpx6-smp.d/x.c\n')
    except ValueError:
        pass
    else:
        raise AssertionError('an unreadable guest line was accepted')
    cc, what = toolchain()
    parsed = 'suite command parsing (continuations, defines, hosted builds left out, unreadable lines refused)'
    if cc is None:
        print('PASS GUEST-LINK-SELFTEST: ' + parsed + '; NOT-RUN compile controls: no x86-64 Linux guest compiler (' +
              what + ')')
        return
    flags = ['-nostdlib', '-static', '-ffreestanding', '-fno-stack-protector', '-fno-pie', '-no-pie', '-O2',
             '-mgeneral-regs-only', '-Wall']
    cases = (('good', 'void _start(void) { for (;;) {} }\n', True),
             ('undeclared', 'void _start(void) { missing(); for (;;) {} }\n', False),
             ('undefined', 'void missing(void);\nvoid _start(void) { missing(); for (;;) {} }\n', False))
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        (root / 'tests/mpx6-smp.d').mkdir(parents=True)
        for name, src, good in cases:
            (root / 'tests/mpx6-smp.d' / (name + '.c')).write_text(src)
            why = build(cc, flags, 'tests/mpx6-smp.d/' + name + '.c', root / name, root)
            assert (why is None) == good, (name, why)
    print('PASS GUEST-LINK-SELFTEST: ' + parsed + '; a freestanding program links, an undeclared and an undefined '
          'function are each refused')


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        selftest()
        sys.exit(0)
    sys.exit(check(sys.argv[1]))
