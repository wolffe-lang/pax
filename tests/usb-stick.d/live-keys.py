#!/usr/bin/env python3
"""The live medium's login prompt and the keys that are no part of a name.

    live-keys.py SHELL SCRIPT WORK [--no-stty]

SCRIPT is user/usb-login.sh, run whole by SHELL (pelt) on a pseudo-terminal
of this host, with the paths it uses put under WORK: a home, no boot hooks,
and in place of the root shell a program that says IN. Nothing of the host is
changed and no account is asked. Each row types some bytes before the prompt
and some after it. --no-stty is a medium without stty and cat, where what was
typed early cannot be dropped, only read past.

  L1 what was typed before the prompt is dropped
  L2 a key without a letter is no part of the name
  L3 another name is refused and the prompt comes again

Exit 0 when every row passed, 1 otherwise, 2 on a tool error.
"""
import os
from pathlib import Path
import pty
import select
import shutil
import sys
import time

ESC = b'\x1b'
DELETE = ESC + b'[3~'
KEYS = (('delete', DELETE), ('up', ESC + b'[A'), ('ctrl-right', ESC + b'[1;5C'), ('f1-screen', ESC + b'[[A'),
        ('f1-serial', ESC + b'OP'), ('f12', ESC + b'[24~'), ('escape', ESC), ('tab', b'\t'), ('ctrl-a', b'\x01'))
PROMPT = b'login: '
LIVE = b'You are running from PAX live media, not the installed system.'
PASSWORD = b'Sign in as root here. The live console does not ask for a password.'
UPGRADE = b'After signing in, run pax-install --upgrade to review the changes.'
IN = b'IN as root'
REFUSED = b'Only root is available on the live medium.'


def rows(stty):
    yield 'L1', 'delete', DELETE, b'root\r', IN
    if stty:
        yield 'L1', 'letters', b'abc', b'root\r', IN
        yield 'L1', 'line', b'nobody\r', b'root\r', IN
    for name, key in KEYS:
        yield 'L2', name + '-first', b'', key + b'root\r', IN
        yield 'L2', name + '-inside', b'', b'ro' + key + b'ot\r', IN
    yield 'L2', 'all', b'', b''.join(k for _, k in KEYS) + b'root\r', IN
    yield 'L3', 'nobody', b'', b'nobody\r', REFUSED
    yield 'L3', 'blank-kept', b'', b' root\r', REFUSED
    yield 'L3', 'only-a-key', b'', DELETE + b'\r', REFUSED


def placed(script, work, stty):
    text = script.read_text()
    for old, new, count in (
            ('cd /root ||', f'cd {work}/root ||', 1),
            ('exec /bin/pelt -i -m', 'echo "IN as $USER"; exit 0', 1),
            ('/proc/cmdline', f'{work}/cmdline', 1),
            ('/etc/pax-boot.d', f'{work}/none', None), ('/etc/shrc', f'{work}/none', None),
            ('/bin/pax-boot-status', f'{work}/none', None), ('/bin/chown', f'{work}/none', None),
            ('/bin/chmod', f'{work}/none', None),
            ('/bin/stty', shutil.which('stty') if stty else f'{work}/none', None),
            ('/bin/cat', shutil.which('cat') if stty else f'{work}/none', None)):
        if count and text.count(old) != count:
            print(f'live-keys: {script} no longer has {old!r} {count} time', file=sys.stderr)
            sys.exit(2)
        text = text.replace(old, new)
    # held until the row has typed its early bytes
    (work / 'login.sh').write_text(f'while [ ! -f {work}/go ]; do :; done\n' + text)


def run(shell, work, before, after, done):
    (work / 'go').unlink(missing_ok=True)
    pid, master = pty.fork()
    if pid == 0:
        os.execv(shell, [shell, str(work / 'login.sh')])
    seen = b''

    def until(what, seconds):
        nonlocal seen
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            if select.select([master], [], [], 0.05)[0]:
                try:
                    some = os.read(master, 4096)
                except OSError:
                    return
                if not some:
                    return
                seen += some

    if before:
        time.sleep(0.2)
        os.write(master, before)
        until(lambda: False, 0.2)
    (work / 'go').touch()
    until(lambda: PROMPT in seen, 10)
    at = len(seen)
    os.write(master, after)
    until(lambda: IN in seen[at:] or REFUSED in seen[at:], 10)
    if done == REFUSED:
        until(lambda: PROMPT in seen[seen.find(REFUSED):], 10)
    os.write(master, b'\x04')
    os.close(master)
    os.waitpid(pid, 0)
    return seen


def main():
    args = [a for a in sys.argv[1:] if a != '--no-stty']
    if len(args) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    shell, script, work = args[0], Path(args[1]), Path(args[2]).resolve()
    stty = '--no-stty' not in sys.argv
    (work / 'root').mkdir(parents=True, exist_ok=True)
    placed(script, work, stty)
    (work / 'cmdline').write_text('quiet pax.upgrade-extra\n')
    passed = failed = 0
    for group, name, before, after, want in rows(stty):
        seen = run(shell, work, before, after, want)
        first = [w for w in (IN, REFUSED) if w in seen]
        good = (first == [want] and (want == IN or seen.count(PROMPT) >= 2) and
                LIVE in seen and PASSWORD in seen and UPGRADE not in seen)
        passed += good
        failed += not good
        print(f'{"PASS" if good else "FAIL"} {group} {name}' + ('' if good else f': the terminal showed {seen!r}'), flush=True)
    (work / 'cmdline').write_text('quiet pax.upgrade\n')
    seen = run(shell, work, b'', b'root\r', IN)
    good = LIVE in seen and PASSWORD in seen and UPGRADE in seen and IN in seen and seen.index(UPGRADE) < seen.index(PROMPT)
    passed += good
    failed += not good
    print(f'{"PASS" if good else "FAIL"} L4 upgrade guidance precedes login only with the pax.upgrade boot word', flush=True)
    print(f'live-keys{"" if stty else " without stty"}: {passed} passed, {failed} failed')
    return 1 if failed else 0


sys.exit(main())
