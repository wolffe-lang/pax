#!/usr/bin/env python3
"""What keys do at a name prompt and at a password prompt, on this host.

    keys.py WOLF TREE WORK

TREE is a PAX checkout. A small program is built around its
user/auth/secret.lu, whole, and run on a pseudo-terminal (or a pipe). It
reads one answer as the account programs do and prints the bytes it was
given. No account, policy or real password is read. A row types some bytes
before the prompt, some after it, and holds both the answer and what the
terminal showed after the prompt.

  name      login's name (the echo on)
  password  login's password (secret_password)
  ask       passwd's, su's and sudo's password (secret_ask)
  read      a read whose prompt the caller wrote (secret_read: sudo -S)

N9 is input typed before the prompt: dropped by the first three, kept by
`read`. A sequence cut in two by the prompt leaves nothing in a name.
N10 is a key without a letter in a name: it adds nothing and leaves nothing on
the line, so the line shows what is read. N11 is the same keys in a password: every
byte counts and none is shown. N12 is Backspace, ^W and ^U: whole letters.
N13 is input that is no terminal: byte for byte. Exit 0 when every row
passed, 1 otherwise, 2 on a tool error.
"""
import os
from pathlib import Path
import pty
import re
import select
import subprocess
import sys
import termios
import time

ESC = b'\x1b'
E = 'é'.encode()
EURO = '€'.encode()
WIDE = '\U00010400'.encode()
DELETE = ESC + b'[3~'
# What a key sends: the screen's keyboard (kernel/console) or a serial terminal.
KEYS = (
    ('delete', DELETE), ('insert', ESC + b'[2~'), ('home', ESC + b'[1~'), ('end', ESC + b'[4~'),
    ('page-up', ESC + b'[5~'), ('page-down', ESC + b'[6~'),
    ('up', ESC + b'[A'), ('down', ESC + b'[B'), ('right', ESC + b'[C'), ('left', ESC + b'[D'),
    ('ctrl-right', ESC + b'[1;5C'), ('back-tab', ESC + b'[Z'), ('keypad-centre', ESC + b'[G'),
    ('f1-screen', ESC + b'[[A'), ('f5-screen', ESC + b'[[E'), ('f1-serial', ESC + b'OP'), ('f4-serial', ESC + b'OS'),
    ('f6', ESC + b'[17~'), ('f12', ESC + b'[24~'), ('escape', ESC), ('tab', b'\t'), ('ctrl-a', b'\x01'),
    ('ctrl-z', b'\x1a'), ('nul', b'\0'),
)
ROWS = []  # group, row, what, typed before the prompt, typed after it, the answer, what is shown


def row(group, name, what, before, after, want, shown=None):
    if shown is None:
        shown = want if what == 'name' else b''
    ROWS.append((group, name, what, before, after, want, shown))


def rub(letters):
    return b'\b \b' * letters


for what in ('name', 'password', 'ask'):
    for name, early in (('delete', DELETE), ('letters', b'abc'), ('line', b'early\r'),
                        ('lines', b'one\rtwo\rthree'), ('utf8', E)):
        row('N9', name, what, early, b'root\r', b'root')
row('N9', 'cut-after-escape', 'name', ESC, b'[3~root\r', b'root')
row('N9', 'cut-in-parameters', 'name', ESC + b'[1', b'5~root\r', b'root')
row('N9', 'kept', 'read', b'abc', b'root\r', b'abcroot')


def flash(key):
    """What a key shows for a moment: the letter O of ESC O, until the byte after it says that it was a key's."""
    return b'O' + rub(1) if key.startswith(ESC + b'O') else b''


for name, key in KEYS:
    row('N10', name + '-first', 'name', b'', key + b'root\r', b'root', flash(key) + b'root')
    row('N10', name + '-inside', 'name', b'', b'ro' + key + b'ot\r', b'root', b'ro' + flash(key) + b'ot')
    row('N11', name, 'password', b'', key + b'root\r', key + b'root')
    row('N11', name, 'ask', b'', b'ro' + key + b'ot\r', b'ro' + key + b'ot')
row('N10', 'every-key', 'name', b'', b''.join(k for _, k in KEYS) + b'root\r', b'root',
    b''.join(flash(k) for _, k in KEYS) + b'root')
row('N10', 'alt-letter', 'name', b'', ESC + b'xy\r', b'xy')
for name, key in (('up', b'A'), ('home', b'H'), ('f1', b'P')):
    row('N10', 'application-' + name, 'name', b'', ESC + b'O' + key + b'root\r', b'root', b'O' + rub(1) + b'root')
row('N10', 'escape-then-capital-o', 'name', b'', ESC + b'Oscar\r', b'Oscar')
row('N10', 'escape-then-only-o', 'name', b'', ESC + b'O\r', b'O')
row('N10', 'unfinished-then-enter', 'name', b'', b'root' + ESC + b'[3\r', b'root')
row('N10', 'unfinished-then-backspace', 'name', b'', b'roots' + ESC + b'[3\x7f\r', b'root', b'roots' + rub(1))
row('N10', 'unfinished-then-kill', 'name', b'', b'ab' + ESC + b'[\x15root\r', b'root', b'ab' + rub(2) + b'root')
row('N10', 'unfinished-then-utf8', 'name', b'', ESC + b'[' + E + b'\r', E)
for what in ('name', 'password', 'ask', 'read'):
    for name, typed, want, shown in (
            ('two-bytes', E + b'\x7froot', b'root', E + rub(1) + b'root'),
            ('three-bytes', b'r' + EURO + b'\x08oot', b'root', b'r' + EURO + rub(1) + b'oot'),
            ('four-bytes', b'r' + WIDE + b'\x7foot', b'root', b'r' + WIDE + rub(1) + b'oot'),
            ('one-of-two', E + E + b'\x7f', E, E + E + rub(1)),
            ('ascii-after-utf8', E + b'a\x7f', E, E + b'a' + rub(1)),
            ('word', b'a ' + E + b'b\x17c', b'a c', b'a ' + E + b'b' + rub(2) + b'c'),
            ('line', E + EURO + b'\x15root', b'root', E + EURO + rub(2) + b'root'),
            ('empty', b'\x7f\x7froot', b'root', b'root'),
            ('utf8-kept', b'caf' + E, b'caf' + E, b'caf' + E)):
        row('N12', name, what, b'', typed + b'\r', want, shown if what == 'name' else b'')
ODD = DELETE + b'ro\x7f\x15\x03\x04' + E + b'\tot'
for what in ('name', 'read'):
    row('N13', 'pipe', what, None, ODD + b'\nnext\n', ODD)

# The program says `ready` and waits until the file `go` is there, so that a
# row's early bytes are typed before it asks. A reader with no name prompt of its own is
# asked as login asked it before it had one.
PROBE = '''
fn main() -> int {
    let what = env_args()[0]
    let tty = os_isatty(0) else false
    fs_write(2, "ready\\n") else |_| { return 7 }
    while !fs_exists(env_args()[1]) { time_sleep_ms(2) }
    var got = ""
    if what == "name" {
        @BEFORE@
        got = @NAME@ else |_| { return 5 }
    }
    if what == "password" { got = secret_password("Ask: ", 9000) else |_| { return 5 } }
    if what == "ask" { got = secret_ask(0, "Ask: ") else |_| { return 5 } }
    if what == "read" {
        print_raw("Ask: ")
        got = secret_read(0, if tty then 1 else -1, false, 0) else |_| { return 5 }
    }
    var o = "bytes"
    for b in got.bytes() { o += " {b as int}" }
    fs_write(2, o + "\\n") else |_| { return 7 }
    0
}
'''


def build(wolf, tree, work):
    work.mkdir(parents=True, exist_ok=True)
    reader = (tree / 'user/auth/secret.lu').read_text()
    (work / 'secret.lu').write_text(reader)
    before, name = 'print_raw("Ask: ")', 'secret_read(0, 1, true, 9000)'
    if '\nfn secret_name(' in reader:
        before, name = '', 'secret_name("Ask: ", 9000)'
    (work / 'keys.lu').write_text(PROBE.replace('@BEFORE@', before).replace('@NAME@', name))
    if subprocess.run([wolf, 'build', '--no-cache', 'keys.lu', '-o', 'keys'], cwd=work).returncode != 0:
        print('keys: wolf build failed', file=sys.stderr)
        sys.exit(2)
    return str(work / 'keys')


def read_until(got, name, done, seconds=10):
    """Read every descriptor of `got` ({descriptor: bytes}) until `done` of the one named: a program that
    puts its terminal's mode back waits until what it wrote there has been read."""
    end = time.monotonic() + seconds
    open_ones = set(got)
    while not done(got[name]) and name in open_ones and time.monotonic() < end:
        for fd in select.select(list(open_ones), [], [], 0.05)[0]:
            try:
                some = os.read(fd, 4096)
            except OSError:  # a terminal whose other side has closed
                some = b''
            got[fd] += some
            if not some:
                open_ones.discard(fd)


def run(exe, what, before, after):
    """(the answer, or how it ended; what was shown after the prompt)"""
    piped = before is None
    go = Path(exe).with_name('go')
    go.unlink(missing_ok=True)
    err_r, err_w = os.pipe()
    if piped:
        stdin, feed = os.pipe()
        screen, stdout = os.pipe()
        os.write(feed, after)
        os.close(feed)
    else:
        screen, stdin = pty.openpty()
        stdout = stdin
    pid = os.fork()
    if pid == 0:
        os.setsid()
        for k, fd in enumerate((stdin, stdout, err_w)):
            os.dup2(fd, 40 + k)
        for k in range(3):
            os.dup2(40 + k, k)
        os.closerange(3, 64)
        os.execv(exe, [exe, what, str(go)])
    for fd in {err_w} | ({stdin, stdout} if piped else set()):
        os.close(fd)
    got = {err_r: b'', screen: b''}
    read_until(got, err_r, lambda b: b.endswith(b'ready\n'))
    if before:
        os.write(screen, before)
        # its echo is back: the terminal has it, and only now is the program let on
        read_until(got, screen, lambda b: len(b) >= len(before), 3)
        read_until(got, screen, lambda b: False, 0.05)
        got[screen] = b''
    go.touch()
    read_until(got, screen, lambda b: b'Ask: ' in b)
    if not piped:
        # a prompt its caller wrote (`read`) is there before the echo is off
        read_until(got, screen, lambda b: not termios.tcgetattr(stdin)[3] & termios.ECHO)
        for k in range(len(after)):
            os.write(screen, after[k:k + 1])
    read_until(got, err_r, lambda b: b'bytes' in b and b.endswith(b'\n'), 12)
    if not piped:
        read_until(got, screen, lambda b: b.endswith(b'\r\n'), 2)
    status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    for fd in {err_r, screen} | (set() if piped else {stdin}):
        os.close(fd)
    found = re.search(rb'^bytes((?: \d+)*)$', got[err_r], re.M)
    answer = bytes(int(n) for n in found[1].split()) if found else f'exit {status}'
    return answer, got[screen].split(b'Ask: ', 1)[-1].replace(b'\r\n', b'\n').removesuffix(b'\n')


def main():
    if len(sys.argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    exe = build(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]).resolve())
    failed = 0
    for group, name, what, before, after, want, shown in ROWS:
        got, seen = run(exe, what, before, after)
        good = got == want and (before is None or seen == shown)
        failed += not good
        said = '' if good else f': read {got!r}, shown {seen!r}; wanted {want!r}, {shown!r}'
        print(f'{"PASS" if good else "FAIL"} {group} {what} {name}{said}', flush=True)
    print(f'keys: {len(ROWS) - failed} passed, {failed} failed')
    return 1 if failed else 0


sys.exit(main())
