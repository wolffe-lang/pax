#!/usr/bin/env python3
"""Early package recovery in the real PID 1 and login on an ext3 guest root.

The test-only probe reports boot order and the volatile phase record. It never
installs anything and cannot stand in for the package transaction cut tests.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# The maintenance session's first line: every command it passes to /bin/pxg.
HELP = 'Maintenance: init, install, upgrade, remove, status, verify, rescue, exit, restart, poweroff. Root is /.'
# The rescue prompt's first line.
RESCUE_HELP = 'Package rescue: status, help, retry, restart, poweroff. For offline repair, boot rescue media.'
CASES = ['fresh', 'order', 'refusal', 'missing', 'invalid', 'handoff', 'auth', 'unconfigured', 'unsafe', 'retry', 'eof', 'interrupt', 'ordinary']
# `restart` and `poweroff`: each at each prompt, on a root with package state and on one without. At the rescue prompt
# of a root with state the recovery was refused, so work is waiting. Then: words after them, a recovery program that
# never ends (300 s), and login's own prompt when /bin/init is missing, with and without the programs it starts.
ENDS = [f'{word}-{prompt}-{state}' for word in ('restart', 'poweroff') for prompt in ('rescue', 'maintenance')
        for state in ('managed', 'none')]
ENDS += ['restart-stalled', 'restart-handoff', 'poweroff-handoff', 'restart-handoff-missing', 'poweroff-handoff-unsafe']
CASES += ENDS
WAITING = b'work that waits for recovery\n'
# What the recovery program says on its standard error, its exit, and the line a login must then show (None: the system
# must not start). `rescue` exits 10 when the root is whole and the kernel that was replaced could not be kept.
LOST = 'kernel-not-kept: pax-kernel 1-1, replaced by generation 4, was not kept: '
LINE = b'paxage: ' + LOST.encode() + b'io-read\n'
AROUND = b'rescue: finish t4\n%swarning: something else\n'
NOTICES = {
    'notice-10': (10, AROUND % LINE, LOST + 'io-read'),
    'notice-0': (0, AROUND % LINE, LOST + 'io-read'),
    'notice-10-unended': (10, LINE[:-1], LOST + 'io-read'),
    'notice-10-long': (10, LINE[:-1] + b'x' * 5000 + b'\n', (LOST + 'io-read' + 'x' * 5000)[:300] + ' ...'),
    'notice-10-control': (10, LINE[:-1] + b'\x1b[31m\x07\xc2\x9b2J\r%s\n', LOST + 'io-read?[31m???2J?%s'),
    'notice-10-flood': (10, b'rescue: a line of forty bytes, no more...\n' * 8000 + LINE, LOST + 'io-read'),
    'notice-10-none': (10, b'rescue: finish t4\n', None),
    'notice-10-inside': (10, b'warning: ' + LINE, None),
    'notice-10-empty': (10, b'', None),
    'notice-9': (9, LINE, None),
    'notice-1': (1, LINE, None),
    'notice-137': (137, LINE, None),
}
CASES += NOTICES
# This row starts the machine again. Root's shell there restarts it, so that all it wrote is on the disk: after a cut, a
# notice kept in the wrong place would be gone too, and the next start would prove nothing.
AGAIN = 'notice-10'
# A recovery program that is slower than init waits, then says more than a pipe holds (65536 bytes) and ends properly: its
# exit, what it says, and the notice in it. There is no login in such a start, and /run is empty at the next one.
FLOOD, FLOODS, LAST = 'rescue: a line of forty bytes, no more...', 4000, 'rescue: the last line'
TALK = f'{FLOOD}\n'.encode() * FLOODS + b'%s' + LAST.encode() + b'\n'
LATES = {'late-0': (0, TALK % b'', None), 'late-10': (10, TALK % LINE, LOST + 'io-read')}
CASES += LATES
SHOWN = 'PAX: '
DO = 'What to do: install the old kernel version again while it can still be fetched, or let the new kernel pass its trial.'


def judge(case, text):
    def need(ok, reason):
        if not ok:
            raise ValueError(reason)

    text = re.sub(r'\x1b\[[0-9;?=<>]*[A-Za-z]', '', text).replace('\r', '')
    need('PANIC' not in text and 'PROBE service dirty' not in text, 'panic or unrecovered startup')
    service = 'PROBE service clean'
    auth = 'Maintenance root password: '
    maintenance = 'Package maintenance> '
    rescue = 'Package rescue> '
    if case == 'ordinary':
        need(text.count(service) == 1 and text.count('pax login: ') == 2, 'wrong ordinary login count')
        need('Password: ' in text and 'Login incorrect' in text and 'not-the-test-password' not in text,
             'ordinary password read did not reject privately')
        need(rescue not in text and maintenance not in text, 'unexpected console')
        return
    if case in ('order', 'fresh'):
        seq = [service, 'pax login: ']
        if case == 'order':
            seq = ['PROBE rescue', 'init: package recovery complete'] + seq
        else:
            need('PROBE rescue' not in text, 'unexpected recovery')
        need(all(text.count(s) == 1 for s in seq), 'missing or repeated observation')
        need(all(text.index(a) < text.index(b) for a, b in zip(seq, seq[1:])), 'wrong startup order')
        need(all('\n' + s + '\n' in '\n' + text for s in seq[:-1]), 'not a complete line')
        need(rescue not in text and maintenance not in text, 'unexpected console')
        return
    need('PROBE service' not in text and 'login: ' not in text, 'ordinary startup escaped the gate')
    need('not-the-test-password' not in text, 'wrong answer echoed')
    if case in ('eof', 'interrupt', 'unconfigured'):
        need(text.count(auth) == 1 and text.index(auth) < text.index(rescue), 'wrong prompt sequence')
        need('Package rescue> status' in text, 'command echo was not restored')
    if case == 'retry':
        need(text.count('PROBE refuse') == 2 and text.count(rescue) == 2, 'retry did not repeat rescue')
        need(maintenance not in text and 'init: package recovery complete' not in text, 'failed retry admitted')
        return
    if case == 'auth':
        seq = [auth, 'init: maintenance authentication refused', rescue, auth, HELP, maintenance,
               'Unknown maintenance command', maintenance, 'PROBE upgrade molt', 'pxg exit 0', maintenance,
               'Maintenance always uses --root /', maintenance,
               'PROBE maintenance', 'pxg exit 0', maintenance, 'init: maintenance closed', rescue]
        need(text.count(maintenance) == 5 and text.count(auth) == 2, 'unexpected maintenance prompt')
        need(rescue + 'retry' in text and maintenance + 'status\n' in text, 'command echo did not resume')
        at = 0
        for s in seq:
            at = text.index(s, at) + len(s)
        return
    need(maintenance not in text and 'PROBE maintenance' not in text, 'maintenance was admitted')
    why = {'refusal': 'rescue exited 9', 'missing': 'missing or unsafe rescue program',
           'invalid': 'invalid package state', 'handoff': 'init unavailable',
           'unsafe': 'missing or unsafe rescue program',
           'unconfigured': 'maintenance authentication refused', 'eof': 'maintenance authentication refused',
           'interrupt': 'maintenance authentication refused'}[case]
    if case == 'refusal':
        need(text.count('PROBE refuse') == 1, 'no observed refusal')
    first = text.index(rescue)
    need('PROBE rescue' not in text and 'init: package recovery complete' not in text, 'contradictory recovery')
    answer = text.index('\nRecovery blocked: ' + why + '\n', first)
    need(text.index(rescue, answer) > answer, 'no second prompt')


def judge_end(case, text):
    """One start that ended by a word typed at a prompt, up to the kernel's last lines."""
    def need(ok, reason):
        if not ok:
            raise ValueError(reason)

    text = re.sub(r'\x1b\[[0-9;?=<>]*[A-Za-z]', '', text).replace('\r', '')
    word, prompt, *state = case.split('-')
    need('PANIC' not in text and 'PROBE service' not in text and 'login: ' not in text, 'panic or ordinary startup')
    need('not-the-test-password' not in text, 'wrong answer echoed')
    typed = ('Package maintenance> ' if prompt == 'maintenance' else 'Package rescue> ') + word
    need((HELP if prompt == 'maintenance' else RESCUE_HELP) in text, 'the prompt does not name the words')
    refused = typed + ' now\n' + word + ' takes no argument\n'
    need(text.count(refused) == 1, 'an argument was not refused by name')
    rest = text[text.index(refused) + len(refused):]
    need(rest.startswith(typed + '\n'), 'the word was not typed at that prompt')
    rest = rest[len(typed) + 1:]
    said = {'restart': 'Restarting.', 'poweroff': 'Powering off.'}[word]
    if state != ['none']:
        said += ' Package recovery runs again at the next start.'
    need(rest.startswith(said + '\n'), 'the prompt did not say what it does and when recovery runs')
    end = re.findall(r'^user: (\S+) pid \d+ reboot\(2\): (.*)$', rest, re.M)
    program = {'restart': 'reboot', 'poweroff': 'poweroff'}[word]
    if state in (['missing'], ['unsafe']):
        need(f'\nCannot {word}: /bin/{program} is missing or unsafe\nPackage rescue> ' in rest and not end,
             'a program that cannot be trusted was not named, or the prompt went away')
        return
    how = {'restart': 'restarting', 'poweroff': 'halting'}[word]
    who = program if prompt == 'handoff' else 'init'
    need(end == [(who, 'the volumes written and marked clean; ' + how)], f'no clean end by {who}: {end}')
    need('Cannot ' + word not in rest and 'Package rescue> ' not in rest and 'Package maintenance> ' not in rest,
         'the prompt came back')


def judge_notice(case, text, again=False):
    """One start after the recovery program's answer, with root's login. `again`: the start after it."""
    def need(ok, reason):
        if not ok:
            raise ValueError(reason)

    code, said, line = NOTICES[case]
    raw, text = text, re.sub(r'\x1b\[[0-9;?=<>]*[A-Za-z]', '', text).replace('\r', '')
    need('PANIC' not in text, 'panic')
    if line is None:
        need('PROBE service' not in text and 'login: ' not in text, 'the system started')
        need(DO not in text, 'a notice of a start that did not happen')
        need(f'\nRecovery blocked: rescue exited {code}\nPackage rescue> ' in text, 'not blocked by the exit')
        return
    need('Package rescue> ' not in text and 'Recovery blocked' not in text, 'blocked')
    seq = ['PROBE rescue', 'init: package recovery complete', 'PROBE service clean', 'pax login: ', 'Password: ']
    seq += [] if again else [f'\n{SHOWN}{line}\n{DO}\n']
    seq += ['reboot(2): the volumes written and marked clean; restarting' if case == AGAIN else 'login: failed to execute /bin/sh']
    at = 0
    for s in seq:
        need(s in text[at:], f'missing or late: {s!r}')
        at = text.index(s, at) + len(s)
    need(text.count(DO) == int(not again) and text.count(SHOWN + 'kernel-not-kept') == int(not again), 'the notice is not there once')
    if case in ('notice-10', 'notice-0') and not again:
        need(all('\n' + x + '\n' in '\n' + text for x in said.decode().splitlines()), 'a line of the recovery program was swallowed')
    if case == 'notice-10-control' and not again:
        shown = raw[raw.index(SHOWN + 'kernel-not-kept'):].splitlines()[0]
        need(re.fullmatch('[ -~]+', shown), 'the notice moves the terminal')


def judge_late(case, text):
    """One start whose recovery program went on after the time limit, up to the restart typed at the prompt."""
    def need(ok, reason):
        if not ok:
            raise ValueError(reason)

    code, _, line = LATES[case]
    text = re.sub(r'\x1b\[[0-9;?=<>]*[A-Za-z]', '', text).replace('\r', '')
    blocked = '\nRecovery blocked: rescue timed out; reboot required\n'
    ended = f'\ninit: rescue exited {code} after the time limit; reboot required\n'
    lost = f'\n{SHOWN}{line}\n{DO}\ninit: this notice came after the time limit; no login will show it\n'
    need('PANIC' not in text and 'PROBE service' not in text and 'login: ' not in text, 'panic or ordinary startup')
    need('PROBE rescue' in text, 'the recovery program stopped in the middle of its work')
    need(text.count(FLOOD) == FLOODS and text.count('\n' + LAST + '\n') == 1, 'a line of the recovery program was swallowed')
    seq = [blocked, 'Package rescue> status', blocked, 'Package rescue> ', FLOOD, '\n' + LAST + '\n', 'PROBE rescue', ended,
           *([lost] if line else []), 'Package rescue> status', blocked, 'Package rescue> restart']
    at = 0
    for s in seq:
        need(s in text[at:], f'missing or late: {s!r}')
        at = text.index(s, at) + len(s) - s.endswith('\n')
    need(line or DO not in text, 'a notice that nobody gave')


def run(args, data=b'', codes=(0,)):
    p = subprocess.run(list(map(str, args)), input=data, capture_output=True, timeout=180)
    if p.returncode not in codes:
        raise subprocess.CalledProcessError(p.returncode, args, p.stdout, p.stderr)
    return p.stdout


def boot(options, case, console):
    top = options.out / case
    top.mkdir(parents=True)
    tree = top / 'tree'
    for d in ('run', 'dev', 'proc', 'sys', 'root', 'tmp', 'var/lib', 'var/log', 'var/run',
              'etc/pax-boot.d', 'usr/lib/pax-recovery', 'bin'):
        (tree / d).mkdir(parents=True, exist_ok=True)
    (tree / 'etc/pax-run').write_text('/bin/login\n')
    (tree / 'etc/passwd').write_text(f'root:x:0:0:root:/root:{"/bin/reboot" if case == AGAIN else "/bin/sh"}\n')
    (tree / 'etc/group').write_text('root:x:0:\n')
    (tree / 'etc/hostname').write_text('pax\n')
    ends = case.split('-') if case in ENDS else ['', '', '']
    if case in NOTICES or case in LATES:
        (tree / 'answer').write_bytes(b'%d\n%s' % {**NOTICES, **LATES}[case][:2])
    if case in LATES:
        (tree / 'late').touch()
    if case not in ('fresh', 'auth', 'unconfigured', 'eof', 'interrupt', 'ordinary') and ends[-1] != 'none':
        state = tree / 'var/lib/paxage'
        if case == 'invalid':
            state.write_text('not a directory')
        else:
            state.mkdir(mode=0o700)
            (state / 'pending').write_bytes(WAITING if case in ENDS else b'')
    if case in ('refusal', 'retry') or ends[1:] == ['rescue', 'managed']:
        (tree / 'refuse').touch()
    if ends[1] == 'stalled':
        (tree / 'stall').touch()
    if 'handoff' not in case:
        shutil.copy2(options.bin / 'init', tree / 'bin/init')
    if ends[1] == 'handoff' and ends[-1] != 'missing':
        for name in ('reboot', 'poweroff'):
            shutil.copy2(options.bin / 'reboot', tree / 'bin' / name)
            (tree / 'bin' / name).chmod(0o777 if ends[-1] == 'unsafe' else 0o755)
    if case == AGAIN:
        shutil.copy2(options.bin / 'reboot', tree / 'bin/reboot')
    shutil.copy2(options.bin / 'login', tree / 'bin/login')
    shutil.copy2(options.bin / 'probe', tree / 'etc/pax-boot.d/observer')
    shutil.copy2(options.bin / 'probe', tree / 'bin/pxg')
    if case not in ('missing', 'fresh'):
        shutil.copy2(options.bin / 'probe', tree / 'usr/lib/pax-recovery/pxg')
    if case == 'unsafe':
        (tree / 'usr/lib/pax-recovery/pxg').chmod(0o777)
    password = secrets.token_hex(12)
    if case in ('auth', 'ordinary', *NOTICES) or ends[1] == 'maintenance':
        shadow = run([options.bin / 'mkshadow', '--cost', '14', '8', '1'], ('root ' + password + '\n').encode())
        (tree / 'etc/shadow').write_bytes(shadow)
        (tree / 'etc/shadow').chmod(0o600)
    # mke2fs -d takes uid/gid from this isolated container's uid 0 tree.
    disk = top / 'root.img'
    run(['mke2fs', '-t', 'ext3', '-b', '4096', '-q', '-F', '-d', tree, disk, '192M'])
    run(['e2fsck', '-fn', disk])
    conf = top / 'boot.conf'
    cmdline = 'quiet root=/dev/vda rw'
    if case in ('auth', 'unconfigured', 'eof', 'interrupt') or ends[1] == 'maintenance' or ends[-1] == 'none':
        cmdline += ' pax.maintenance=pxg'
    conf.write_text('timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n    cmdline: ' + cmdline + '\n')
    iso = top / 'boot.iso'
    run([ROOT / 'tools/mkimage', '--conf', conf, options.elf, iso])
    con = console(top, iso, disk)

    def login(con):
        """Root's login. This root has no shell, so what login says after the password is the end of it; or it restarts."""
        for wait, answer in (('pax login: ', 'root'), ('Password: ', password)):
            if not con.wait(wait, 60):
                raise ValueError('missing console receipt: ' + wait)
            con.type(answer)
        if case == AGAIN:
            if not con.wait(r'reboot\(2\): the volumes written', 60):
                raise ValueError('the session did not restart the machine')
            ended(con)
        elif not con.wait('login: failed to execute /bin/sh', 60):
            raise ValueError('no session was tried')

    def ended(con):
        over = time.monotonic() + 60
        while con.running() and time.monotonic() < over:
            con.pump(0.2)
        if con.running():
            raise ValueError('the machine did not end')
        for _ in range(5):
            con.pump(0.1)
    try:
        def expect(pattern):
            if not con.wait(pattern, 60):
                raise ValueError('missing console receipt: ' + pattern)
        if case in ENDS:
            if ends[1] == 'maintenance' or ends[-1] == 'none':
                expect('Maintenance root password: ')
                con.type(password if ends[1] == 'maintenance' else 'not-the-test-password')
            prompt = 'Package maintenance> ' if ends[1] == 'maintenance' else 'Package rescue> '
            # init waits 300 s for a recovery program before it opens the prompt.
            if not con.wait(prompt, 360 if ends[1] == 'stalled' else 60):
                raise ValueError('missing console receipt: ' + prompt)
            con.type(ends[0] + ' now')
            expect('takes no argument')
            expect(prompt)
            con.type(ends[0])
            if ends[-1] in ('missing', 'unsafe'):
                expect('Cannot ' + ends[0])
                expect(prompt)
            else:
                expect(r'reboot\(2\): the volumes written')
                ended(con)
        elif case in LATES:
            if not con.wait('Package rescue> ', 360):
                raise ValueError('missing console receipt: Package rescue> ')
            # The prompt answers while the program still works, and after it.
            con.type('status')
            expect('Recovery blocked: ')
            if not con.wait('PROBE rescue', 180):
                raise ValueError('the recovery program stopped in the middle of its work')
            expect('init: rescue exited ')
            expect('Package rescue> ')
            con.type('status')
            expect('Recovery blocked: ')
            expect('Package rescue> ')
            con.type('restart')
            expect(r'reboot\(2\): the volumes written')
        elif case in NOTICES and NOTICES[case][2] is not None:
            login(con)
        elif case in ('order', 'fresh', 'ordinary'):
            expect('pax login: ')
            if case == 'ordinary':
                con.type('root')
                expect('Password: ')
                con.type('not-the-test-password')
                expect('Login incorrect')
                expect('pax login: ')
        else:
            if case in ('auth', 'unconfigured', 'eof', 'interrupt'):
                expect('Maintenance root password: ')
                if case == 'eof':
                    con.raw(b'\x04')
                elif case == 'interrupt':
                    con.raw(b'\x03')
                else:
                    con.type('not-the-test-password')
            expect('Package rescue> ')
            if case == 'auth':
                if b'not-the-test-password' in con.seen:
                    raise ValueError('wrong input reached the command console')
                con.type('retry')
                expect('Maintenance root password: ')
                con.type(password)
                expect('Package maintenance> ')
                for cmd, answer in [('autoremove', 'Unknown maintenance command'),
                                    ('upgrade molt', 'PROBE upgrade molt'),
                                    ('status --root /elsewhere', 'Maintenance always uses --root /'),
                                    ('status', 'PROBE maintenance')]:
                    con.type(cmd)
                    expect(answer)
                    expect('Package maintenance> ')
                con.type('exit')
                expect('Package rescue> ')
            else:
                con.type('retry' if case == 'retry' else 'status')
                expect('Package rescue> ')
    finally:
        con.quit()
        # Never export raw terminal bytes if the guest echoed a test input.
        serial = top / 'serial.log'
        data = serial.read_bytes()
        if password.encode() in data:
            serial.write_bytes(data.replace(password.encode(), b'[removed]'))
            raise ValueError('guest echoed the disposable input')
    text = data.decode(errors='replace')
    if not re.search(r'^root: .* on /: ext3, read-write, data=ordered\r?$', text, re.M):
        raise ValueError('no writable ordered ext3 root receipt')
    if case in LATES:
        judge_late(case, text)
        run(['e2fsck', '-fn', disk])
        for name in ('answer', 'late'):
            run(['debugfs', '-w', '-R', 'rm /' + name, disk])
        con = console(top / 'next', iso, disk)
        try:
            if not con.wait('pax login: ', 60):
                raise ValueError('the next start did not reach the login')
        finally:
            con.quit()
        judge('order', (top / 'next/serial.log').read_bytes().decode(errors='replace'))
        return
    if case in NOTICES:
        judge_notice(case, text)
        if case != AGAIN:
            return
        # The next start has nothing to say, and says nothing.
        run(['e2fsck', '-fn', disk])
        run(['debugfs', '-w', '-R', 'rm /answer', disk])
        con = console(top / 'next', iso, disk)
        try:
            login(con)
        finally:
            con.quit()
        judge_notice(case, (top / 'next/serial.log').read_bytes().decode(errors='replace'), again=True)
        return
    if case not in ENDS:
        judge(case, text)
        return
    judge_end(case, text)
    if ends[-1] in ('missing', 'unsafe'):
        return
    # The next start needs no repair, and what waited for recovery is as it was.
    head = run(['dumpe2fs', '-h', disk]).decode()
    if 'needs_recovery' in head or not re.search(r'^Filesystem state: +clean$', head, re.M):
        raise ValueError('the root was not left clean')
    run(['e2fsck', '-fn', disk])
    if ends[1:] != ['rescue', 'managed']:
        return
    if run(['debugfs', '-R', 'cat /var/lib/paxage/pending', disk]) != WAITING:
        raise ValueError('work that waited for recovery was changed')
    # With its cause gone, the next start recovers it before anything else.
    run(['debugfs', '-w', '-R', 'rm /refuse', disk])
    con = console(top / 'next', iso, disk)
    try:
        if not con.wait('pax login: ', 60):
            raise ValueError('the next start did not reach the login')
    finally:
        con.quit()
    judge('order', (top / 'next/serial.log').read_bytes().decode(errors='replace'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bin', type=Path, required=True)
    ap.add_argument('--elf', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--leg', choices=['bios', 'uefi'], required=True)
    ap.add_argument('--case', choices=CASES)
    options = ap.parse_args()
    if os.geteuid() != 0 or not os.path.exists('/dev/kvm'):
        raise SystemExit('requires container root and KVM')
    spec = importlib.util.spec_from_file_location('init_rows', HERE / 'rows.py')
    rows = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rows)
    rows.ARGS = SimpleNamespace(leg=options.leg, accel='kvm')
    red = 0
    for case in ([options.case] if options.case else CASES):
        label = f'PXG-GATE-{case}-{options.leg}'
        try:
            boot(options, case, rows.Console)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            print('FAIL', label, str(exc), flush=True)
            red += 1
        else:
            print('PASS', label, flush=True)
    return int(red != 0)


if __name__ == '__main__':
    sys.exit(main())
