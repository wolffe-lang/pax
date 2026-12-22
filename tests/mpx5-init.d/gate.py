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
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# The maintenance session's first line: every command it passes to /bin/pxg.
HELP = 'Maintenance: init, install, upgrade, remove, status, verify, rescue, exit. Root is /.'
CASES = ['fresh', 'order', 'refusal', 'missing', 'invalid', 'handoff', 'auth', 'unconfigured', 'unsafe', 'retry', 'eof', 'interrupt', 'ordinary']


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
    if case not in ('fresh', 'auth', 'unconfigured', 'eof', 'interrupt', 'ordinary'):
        state = tree / 'var/lib/paxage'
        if case == 'invalid':
            state.write_text('not a directory')
        else:
            state.mkdir(mode=0o700)
            (state / 'pending').touch()
    if case in ('refusal', 'retry'):
        (tree / 'refuse').touch()
    if case != 'handoff':
        shutil.copy2(options.bin / 'init', tree / 'bin/init')
    shutil.copy2(options.bin / 'login', tree / 'bin/login')
    shutil.copy2(options.bin / 'probe', tree / 'etc/pax-boot.d/observer')
    shutil.copy2(options.bin / 'probe', tree / 'bin/pxg')
    if case not in ('missing', 'fresh'):
        shutil.copy2(options.bin / 'probe', tree / 'usr/lib/pax-recovery/pxg')
    if case == 'unsafe':
        (tree / 'usr/lib/pax-recovery/pxg').chmod(0o777)
    password = secrets.token_hex(12)
    if case in ('auth', 'ordinary'):
        shadow = run([options.bin / 'mkshadow', '--cost', '14', '8', '1'], ('root ' + password + '\n').encode())
        (tree / 'etc/shadow').write_bytes(shadow)
        (tree / 'etc/shadow').chmod(0o600)
    # mke2fs -d takes uid/gid from this isolated container's uid 0 tree.
    disk = top / 'root.img'
    run(['mke2fs', '-t', 'ext3', '-b', '4096', '-q', '-F', '-d', tree, disk, '192M'])
    run(['e2fsck', '-fn', disk])
    conf = top / 'boot.conf'
    cmdline = 'quiet root=/dev/vda rw'
    if case in ('auth', 'unconfigured', 'eof', 'interrupt'):
        cmdline += ' pax.maintenance=pxg'
    conf.write_text('timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n    cmdline: ' + cmdline + '\n')
    iso = top / 'boot.iso'
    run([ROOT / 'tools/mkimage', '--conf', conf, options.elf, iso])
    con = console(top, iso, disk)
    try:
        def expect(pattern):
            if not con.wait(pattern, 60):
                raise ValueError('missing console receipt: ' + pattern)
        if case in ('order', 'fresh', 'ordinary'):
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
    judge(case, text)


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
