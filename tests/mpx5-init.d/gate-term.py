#!/usr/bin/env python3
"""Check that both login paths use the protected reader. With --wolf, also
exercise the reader on a PTY using only synthetic, single-byte inputs.
The real signal case runs only in the disposable Linux test container.
The host interrupt probe reports the requested signals without sending any.
"""
import argparse
import os
from pathlib import Path
import pty
import re
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import unittest

ROOT = Path(__file__).resolve().parents[2]
LOGIN = (ROOT / 'user/login/login.lu').read_text()
INIT = (ROOT / 'user/init/init.lu').read_text()
GATE = (ROOT / 'user/init/gate.lu').read_text()
READER = (ROOT / 'user/auth/secret.lu').read_text()


def fn(src, name):
    return src.split('\nfn ' + name + '(', 1)[1].split('\n}', 1)[0]


class Binding(unittest.TestCase):
    def test_maintenance_input(self):
        # A plain spawn gives the child an empty stdin. A late answer would
        # then go to the rescue console, which is supposed to echo commands.
        self.assertRegex(fn(GATE, 'package_session'),
                         r'os_spawn_fds\(LOGIN,\s*\["--package-auth"\],\s*\[0,\s*0\]\)')

    def test_ordinary_input(self):
        # Exec with no remap inherits init's session terminal.
        self.assertIn('os_exec(prog[0], prog, env_vars(), List[int]())', fn(INIT, 'start'))

    def protected(self, name, prompt):
        body = fn(LOGIN, name)
        self.assertNotIn(f'print_raw("{prompt}")', body)
        self.assertIn(f'secret_password("{prompt}",', body)
        self.assertIn('secret_line(0, 1, false, deadline_ms, prompt, true)', fn(READER, 'secret_password'))
        reader = fn(READER, 'secret_line')
        order = ['os_term_mode(fd)', 'm.echo = false', 'os_term_set_mode(fd, term.pack(m))',
                 'secret_drop(fd, deadline_ms)', 'secret_put(out, prompt)', 'fs_read_chunk(fd, 1)',
                 'os_term_set_mode(fd, saved)', 'os_signal_default(signal.interrupt())',
                 'os_signal_raise(signal.interrupt())']
        indices = []
        for part in order:  # each one after the one before it
            indices.append(reader.index(part, indices[-1] if indices else 0))
        self.assertNotIn('return ', reader[indices[4]:indices[6]])

    def test_maintenance_prompt(self):
        self.protected('maintenance_auth', 'Maintenance root password: ')

    def test_ordinary_prompt(self):
        self.protected('session', 'Password: ')


def exercise(binary, label, data, expected, report=False):
    master, slave = pty.openpty()
    try:
        saved = termios.tcgetattr(slave)
        saved[3] |= termios.ECHO | termios.ICANON | termios.ISIG
        termios.tcsetattr(slave, termios.TCSANOW, saved)
        before = termios.tcgetattr(slave)
        errors = subprocess.PIPE if report else slave
        with subprocess.Popen([binary], stdin=slave, stdout=slave, stderr=errors) as proc:
            if not select.select([master], [], [], 5)[0] or os.read(master, 128) != b'Answer: ':
                raise ValueError(label + ': no prompt')
            if termios.tcgetattr(slave)[3] & (termios.ECHO | termios.ICANON | termios.ISIG):
                raise ValueError(label + ': input not protected at prompt')
            if data:
                os.write(master, data)
            rc = proc.wait(timeout=8)
            if report:
                observed = proc.stderr.read().splitlines()
        if rc not in expected:
            raise ValueError(f'{label}: wrong exit {rc}')
        while select.select([master], [], [], 0)[0]:
            if os.read(master, 4096).strip(b'\r\n'):
                raise ValueError(label + ': unexpected terminal echo')
        after = termios.tcgetattr(slave)
        if after[3] & (termios.ECHO | termios.ICANON | termios.ISIG) != before[3] & (termios.ECHO | termios.ICANON | termios.ISIG):
            raise ValueError(label + ': terminal flags not restored on return')
        # Darwin sets PENDIN when switching back to canonical mode. Make a
        # real command read to clear that transient state, rather than masking
        # any flags. Both the echo and the complete saved mode must return.
        os.write(master, b'next\r')
        if not select.select([slave], [], [], 2)[0] or os.read(slave, 64) != b'next\n':
            raise ValueError(label + ': next command not read normally')
        if not select.select([master], [], [], 2)[0] or os.read(master, 64).rstrip(b'\r\n') != b'next':
            raise ValueError(label + ': command echo did not resume')
        after = termios.tcgetattr(slave)
        if after != before:
            fields = [(i, a, b) for i, (a, b) in enumerate(zip(before, after)) if a != b]
            raise ValueError(f'{label}: terminal not restored: {fields!r}')
        if report:
            print('interrupt target:', ', '.join(row.decode() for row in observed), flush=True)
            if observed != [b'default number=2 echo=2', b'raise number=2 echo=2']:
                raise ValueError(f'{label}: expected restored ECHO and SIGINT at both calls; got {observed!r}')
        print('PASS terminal-' + label, flush=True)
    finally:
        os.close(master)
        os.close(slave)


def interrupt_target(wolf, work):
    # Leave the line discipline, byte read, branch and restore intact. Replace
    # only the two signal operations with observations of the host number
    # their actual Wolf arguments name; the child never signals anything.
    reader = READER
    for op in ['default', 'raise']:
        call = f'os_signal_{op}('
        if reader.count(call) != 1:
            raise ValueError(f'expected exactly one {call} call')
        reader = reader.replace(call, f'observe_{op}(')
        reader += '''
fn observe_OP(meaning: int) -> () ! {io} {
    let number = os_signal_number(meaning) else -1
    let mode = os_term_mode(0) else -1
    let echo = mode & 2
    fs_write(2, "OP number={number} echo={echo}\\n") else |_| { return io }
}
'''.replace('OP', op)
    (work / 'secret.lu').write_text(reader)
    observed = work / 'observe'
    subprocess.run([wolf, 'build', '--no-cache', '--deny-warnings', work / 'probe.lu', '-o', observed], check=True)
    exercise(observed, 'interrupt-target', b'\x03', [5], report=True)


def terminal(wolf, interrupt):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        shutil.copyfile(ROOT / 'user/auth/secret.lu', work / 'secret.lu')
        # This is only the input routine, not a login. No account files are
        # opened. A comparison distinguishes a complete answer from a mismatch.
        (work / 'probe.lu').write_text('''fn main() -> int {
    let value = secret_password("Answer: ", 1500) else |e| match e {
        eof => { return 3 },
        timeout => { return 4 },
        interrupted => { return 5 },
        io => { return 6 },
    }
    if value == "q" { return 0 }
    1
}
''')
        binary = work / 'probe'
        subprocess.run([wolf, 'build', '--no-cache', '--deny-warnings', work / 'probe.lu', '-o', binary], check=True)
        for label, data, expected in [('success', b'q\r', [0]), ('wrong', b'z\r', [1]),
                                      ('eof', b'\x04', [3]), ('timeout', b'', [4])]:
            exercise(binary, label, data, expected)
        interrupt_target(wolf, work)
        if interrupt:
            exercise(binary, 'interrupt', b'\x03', [-2, 5, 130])
        p = subprocess.run([binary], stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
        if p.returncode != 6 or p.stdout or p.stderr:
            raise ValueError('non-terminal must refuse before prompting')
        print('PASS terminal-no-input', flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--wolf', type=Path)
    ap.add_argument('--interrupt', action='store_true')
    args = ap.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Binding)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        sys.exit(1)
    if args.wolf:
        terminal(args.wolf.resolve(), args.interrupt)
