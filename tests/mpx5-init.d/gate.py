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


def run(args, data=b''):
    return subprocess.run(list(map(str, args)), input=data, capture_output=True, check=True, timeout=180).stdout


def boot(options, case, console):
    top = options.out / case
    top.mkdir(parents=True)
    tree = top / 'tree'
    for d in ('run', 'dev', 'proc', 'sys', 'root', 'tmp', 'var/lib', 'var/log', 'var/run',
              'etc/pax-boot.d', 'usr/lib/pax-recovery', 'bin'):
        (tree / d).mkdir(parents=True, exist_ok=True)
    (tree / 'etc/pax-run').write_text('/bin/login\n')
    (tree / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
    (tree / 'etc/group').write_text('root:x:0:\n')
    (tree / 'etc/hostname').write_text('pax\n')
    ends = case.split('-') if case in ENDS else ['', '', '']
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
    shutil.copy2(options.bin / 'login', tree / 'bin/login')
    shutil.copy2(options.bin / 'probe', tree / 'etc/pax-boot.d/observer')
    shutil.copy2(options.bin / 'probe', tree / 'bin/pxg')
    if case not in ('missing', 'fresh'):
        shutil.copy2(options.bin / 'probe', tree / 'usr/lib/pax-recovery/pxg')
    if case == 'unsafe':
        (tree / 'usr/lib/pax-recovery/pxg').chmod(0o777)
    password = secrets.token_hex(12)
    if case in ('auth', 'ordinary') or ends[1] == 'maintenance':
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
                over = time.monotonic() + 60
                while con.running() and time.monotonic() < over:
                    con.pump(0.2)
                if con.running():
                    raise ValueError('the machine did not end')
                for _ in range(5):
                    con.pump(0.1)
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
