#!/usr/bin/env python3
"""The qemu-tail receipt's self-test (tests/mpx6-confirm's artifacts group).

    tail-selftest.py SCRATCH [--dry]

guestrows.py publishes qemu-tail.txt, QEMU's own last lines, for a red row only. This drives guestrows' own run_row
with two stand-in drivers in SCRATCH (an empty directory it makes; nothing boots): each leaves a QEMU output file
holding QEMU's own lines among console lines, a password prompt and a typed credential. The green row must publish no
qemu-tail.txt; the red row must publish QEMU's lines and none of the others, and its FAIL line must not carry the
credential either. Prints one PASS or FAIL I-confirm-SELFTEST line a rule; exit 0 or 1.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import sys
import types

HERE = Path(__file__).resolve().parent
CREDENTIAL = 'Tr0ub4dor-and-3-horses'
QEMU_OWN = ('qemu-system-x86_64: ../accel/kvm/kvm-all.c:1601: kvm_cpu_exec: Assertion `ret == 0\' failed.',
            'RAX=0000000000000000 RBX=ffffffff8000021e RCX=0000000000000000 RDX=0000000000000000')
OTHERS = ('PAX installer / Choose a disk (read-only)', 'New password: ' + CREDENTIAL, CREDENTIAL,
          'Retype new password: ', f'login: root {CREDENTIAL}')
DRIVER = '''import sys
from pathlib import Path
work = Path(sys.argv[2]); d = work / 'case' / 'console'; d.mkdir(parents=True)
(d / 'serial.qemu.log').write_text(sys.argv[3])
if sys.argv[4] == 'green':
    print('VERIFIED stand-in row')
    sys.exit(0)
print('FAIL I-confirm-SETUP: stand-in: not a verified halt', file=sys.stderr)
sys.exit(2)
'''


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('scratch', type=Path)
    p.add_argument('--dry', action='store_true')
    a = p.parse_args()
    if a.dry:
        print('WOULD CHECK I-confirm-SELFTEST: qemu-tail.txt holds only QEMU\'s own lines, on red rows only')
        return 0
    a.scratch.mkdir(parents=True)
    spec = importlib.util.spec_from_file_location('guestrows', HERE / 'guestrows.py')
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    driver = a.scratch / 'stand-in.py'
    driver.write_text(DRIVER)
    text = '\n'.join((OTHERS[0], QEMU_OWN[0], *OTHERS[1:3], QEMU_OWN[1], *OTHERS[3:])) + '\n'
    ns = types.SimpleNamespace(repo=a.scratch, bin=a.scratch / 'bin', private=a.scratch / 'private',
                               public=a.scratch / 'public', dry=False)
    for d in (ns.private / 'screens', ns.public / 'screens'):
        d.mkdir(parents=True)
    os.environ.setdefault('PAX_CONFIRM_ACCEL', 'kvm')
    fails = 0

    def rule(ok, words):
        nonlocal fails
        print(f'{"PASS" if ok else "FAIL"} I-confirm-SELFTEST: {words}', flush=True)
        fails += not ok

    got = {}
    for kind in ('green', 'red'):
        row = (f'stand-in-{kind}', driver, lambda b, w, k=kind: [w, text, k], ('VERIFIED stand-in row',), 0, False, False, 60)
        got[kind] = g.run_row(ns, 'screens', row, 1)
    tails = {k: ns.public / 'screens' / f'stand-in-{k}' / 'qemu-tail.txt' for k in got}
    rule(got['green'][1] and not tails['green'].exists(), 'a green row publishes no qemu-tail.txt')
    body = tails['red'].read_text() if tails['red'].is_file() else ''
    kept = [s for s in body.splitlines() if not s.startswith('== ')]
    rule(not got['red'][1] and kept == list(QEMU_OWN), 'a red row\'s qemu-tail.txt holds QEMU\'s own lines and no other')
    line = ' '.join(got['red'][0])
    rule(CREDENTIAL not in body and CREDENTIAL not in line and 'password' not in body.lower(),
         'a typed credential and a password prompt reach neither qemu-tail.txt nor the FAIL line')
    rule(f'qemu: {QEMU_OWN[1]}' in line, 'the red row\'s FAIL line names QEMU\'s last own line')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
