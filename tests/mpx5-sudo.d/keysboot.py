#!/usr/bin/env python3
"""Keys without a letter, and keys pressed early, at PAX's own login and sudo.

    keysboot.py --iso ISO --passwords FILE --out DIR --firmware bios|uefi --keyboard serial|ps2 [--id TEXT]

One boot of tests/mpx5-sudo's `login` image (/bin/login as pid 1), typed at
through COM1 or through the machine's PS/2 keyboard (QEMU's sendkey), where a
key is the key itself: the kernel makes its sequence. Every step waits for the
prompt it answers, except the ones that are early on purpose. What a line
shows is read back from COM1 with its backspaces applied.

  K1  Delete while the machine starts, then `bob`: the line shows `bob` alone.
  K2  bob's right password with a Delete before it is refused.
  K3  `early` and Enter typed while login holds its refusal back: the next
      prompt is empty and no password is asked.
  K4  Delete, Up, F1, Escape and Tab in and around `bob` (and over COM1 an é
      and Backspace): the line shows `bob`, and his password lets him in.
  K5  sudo: a wrong password, `zz` typed while sudo holds its refusal back,
      then the right one at the second prompt: the command runs.
  K6  init ends and the machine halts.

A row that fails does not stop the ones after it: the next one starts at a
prompt of its own. Exit 0 when every row passed, 1 otherwise. No password is
printed.
"""
import argparse
import os
from pathlib import Path
import re
import select
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SERIAL = {'delete': b'\x1b[3~', 'up': b'\x1b[A', 'f1': b'\x1bOP', 'esc': b'\x1b', 'tab': b'\t', 'ret': b'\r'}
LOGIN = r'pax login: '  # after the echo of a key typed before it, too
ASKED = r'^Password: '
# What a program sends the screen and shows no letter for: the shell asks where the cursor is (ESC [ 6 n) before
# its prompt. The forms are tools/lib.sh's (serial_norm).
UNSEEN = re.compile(rb'\x1b\[[0-9;?=<>]*[A-Za-z]|\x1b[()][A-Za-z0-9]|\x1b[c78DEHM=>]|\r')
PART = re.compile(rb'\x1b(?:\[[0-9;?=<>]*|[()])?$')


class Key(str):
    pass


DELETE, UP, F1, ESCAPE, TAB, ENTER = (Key(k) for k in ('delete', 'up', 'f1', 'esc', 'tab', 'ret'))


def rendered(text):
    """What a line shows: `\\b \\b` takes the last letter off."""
    text = text.replace('\b \b', '\b')
    out = []
    for c in text:
        if c == '\b':
            out = out[:-1]
        else:
            out.append(c)
    return ''.join(out)


class Machine:
    def __init__(self, args):
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        self.keyboard = args.keyboard
        self.ends = [out / name for name in ('com1.out', 'com1.in', 'monitor')]
        for path in self.ends:
            path.unlink(missing_ok=True)
        os.mkfifo(self.ends[0], 0o600)
        os.mkfifo(self.ends[1], 0o600)
        self.rfd = os.open(self.ends[0], os.O_RDWR | os.O_NONBLOCK)
        self.wfd = os.open(self.ends[1], os.O_RDWR)
        self.log = open(out / 'serial.log', 'wb')
        self.held = b''  # the start of a sequence whose end has not come
        self.seen = b''
        self.at = 0
        self.monitor = None
        cmd = [ROOT / 'tools/qemu-run', '--firmware', args.firmware, '--timeout', '900', '--serial', self.ends[0],
               '--serial-input', self.ends[1], args.iso, '--', '-monitor', f'unix:{self.ends[2]},server=on,wait=off', '-m', '512M']
        self.q = subprocess.Popen([str(x) for x in cmd], stdin=subprocess.DEVNULL, stdout=open(out / 'qemu.log', 'wb'),
                                  stderr=subprocess.STDOUT)

    def pump(self, seconds=0.05):
        if select.select([self.rfd], [], [], seconds)[0]:
            try:
                some = os.read(self.rfd, 65536)
            except BlockingIOError:
                return
            self.log.write(some)
            self.log.flush()
            some = self.held + some
            part = PART.search(some)
            self.held = part[0] if part else b''
            self.seen += UNSEEN.sub(b'', some[:len(some) - len(self.held)])

    def wait(self, pattern, seconds=300):
        """The first match after the last one, or None. Bytes that are no text do not stop it."""
        rx = re.compile(pattern.encode(), re.M)
        end = time.monotonic() + seconds
        while True:
            found = rx.search(self.seen, self.at)
            if found:
                self.at = found.end()
                return found
            if self.q.poll() is not None or time.monotonic() > end:
                return None
            self.pump()

    def hold(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.pump()

    def sendkey(self, name):
        if self.monitor is None:
            self.monitor = socket.socket(socket.AF_UNIX)
            self.monitor.settimeout(30)
            self.monitor.connect(str(self.ends[2]))
            self.answer()
        self.monitor.sendall(f'sendkey {name}\n'.encode())
        self.answer()

    def answer(self):
        got = b''
        while not got.endswith(b'(qemu) '):
            some = self.monitor.recv(4096)
            if not some:
                raise OSError('the monitor closed')
            got += some

    def press(self, *items):
        """Text letter by letter, a Key as the key."""
        for item in items:
            for one in ([item] if isinstance(item, Key) else item):
                if self.keyboard == 'serial':
                    data = SERIAL[one] if isinstance(one, Key) else one.encode()
                    for k in range(len(data)):
                        os.write(self.wfd, data[k:k + 1])
                        time.sleep(0.005)
                    self.hold(0.03)
                else:
                    self.sendkey(one if isinstance(one, Key) else {' ': 'spc', '-': 'minus'}.get(one, one))
                    self.hold(0.15)  # a sendkey holds its key 100 ms

    def line(self):
        """What the line at the cursor shows, once its Enter has moved the terminal on."""
        found = self.wait(r'[^\n]*\n', 30)
        return rendered(found[0].decode(errors='replace').rstrip('\n')) if found else 'nothing'

    def end(self):
        if self.q.poll() is None:
            self.q.terminate()
        self.q.wait(timeout=60)
        self.pump(0.2)
        self.log.close()
        for path in self.ends:
            path.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('iso', 'passwords', 'out', 'firmware', 'keyboard'):
        ap.add_argument('--' + name, required=True)
    ap.add_argument('--id', default='')
    args = ap.parse_args()
    if args.keyboard not in ('serial', 'ps2'):
        ap.error('--keyboard takes serial or ps2')
    words = dict(line.split(' ', 1) for line in Path(args.passwords).read_text().splitlines())
    right, wrong = words['bob'], words['wrong']
    failed = []
    said = set()

    def row(name, good, text):
        said.add(name)
        if not good:
            failed.append(name)
        for word in words.values():
            text = text.replace(word, '<password>')
        print(f'{"PASS" if good else "FAIL"} {name} {args.id} {args.keyboard}: {text}', flush=True)
        return good

    m = Machine(args)
    try:
        # the console takes keys from here on, and login is not up yet
        if not m.wait(r'^console: ', 300):
            row('K1', False, 'the console never started')
            return 1
        m.press(DELETE)
        if not m.wait(LOGIN):
            row('K1', False, 'no login prompt')
            return 1
        m.hold(0.3)
        m.press('bob', ENTER)
        got = m.line()
        row('K1', got == 'bob', f'Delete while the machine starts, then the name: the line shows {got!r}')

        if not m.wait(ASKED, 30):
            row('K2', False, 'no password prompt')
            return 1
        m.press(DELETE, right, ENTER)
        m.hold(0.5)  # login holds its answer back 3 s
        m.press('early', ENTER)
        found = m.wait(r'^Login incorrect$|\$ $', 60)
        refused = bool(found) and found[0] == b'Login incorrect'
        row('K2', refused, 'a Delete before the right password: ' + ('refused' if refused else 'let in, or no answer'))

        if not m.wait(LOGIN, 30):
            row('K3', False, 'no second login prompt')
            return 1
        m.hold(2)
        rest = rendered(m.seen[m.at:].decode(errors='replace'))
        if not row('K3', rest == '', f'a line typed while the refusal is held back: the next prompt shows {rest!r}'):
            m.press(ENTER)  # the password it asked for
            if not m.wait(LOGIN, 60):
                return 1

        extra = ['é\x7f'] if args.keyboard == 'serial' else []
        m.press(DELETE, UP, 'b', F1, *extra, ESCAPE, 'o', TAB, 'b', DELETE, ENTER)
        got = m.line()
        if m.wait(ASKED, 30):
            m.press(right, ENTER)
        found = m.wait(r'^Login incorrect$|^\$ ', 60)
        there = bool(found) and found[0] == b'$ '
        row('K4', got == 'bob' and there, f'keys without a letter in the name: the line shows {got!r}, ' + ('let in' if there else 'not let in'))
        if not there:
            if not m.wait(LOGIN, 30):
                return 1
            m.press('bob', ENTER)
            if not m.wait(ASKED, 30):
                return 1
            m.press(right, ENTER)
            if not m.wait(r'^\$ ', 60):
                return 1

        m.press('sudo id -u', ENTER)
        asked = r'^\[sudo\] password for bob: '
        if not m.wait(asked, 60):
            row('K5', False, 'sudo asked for no password')
            return 1
        m.press(wrong, ENTER)
        m.hold(0.5)  # sudo holds its answer back 2 s
        m.press('zz')
        if not m.wait(asked, 60):
            row('K5', False, 'no second sudo prompt')
            return 1
        m.press(right, ENTER)
        found = m.wait(r'^0$|' + asked + r'|^sudo: ', 60)
        ran = bool(found) and found[0] == b'0'
        row('K5', ran, 'two letters typed while sudo holds its refusal back, then the right password: ' + ('the command ran' if ran else 'not accepted'))
        if not ran:
            m.press(right, ENTER)
        if not m.wait(r'\$ ', 60):
            return 1
        m.press('exit', ENTER)
        ended = m.wait(r'^PAX: init /bin/login ended with status 0; nothing left to run$', 60)
        halted = ended and m.wait(r'^halt$', 60)
        row('K6', bool(halted), 'init ended with status 0 and the machine halted' if halted else 'the machine did not end')
    finally:
        m.end()
        for name in ('K1', 'K2', 'K3', 'K4', 'K5', 'K6'):
            if name not in said:
                row(name, False, 'not reached: ' + repr(m.seen[-300:].decode(errors='replace')))
    return 1 if failed else 0


sys.exit(main())
