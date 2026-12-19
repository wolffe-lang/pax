#!/usr/bin/env python3
"""Control the hosted receipt check without building or booting an image."""
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PIN = '1' * 40
FIXTURE = (HERE / 'fixtures/hosted-receipts.txt').read_text()


def check(text, pin=PIN, usb='C0,C12', ps2='C0'):
    return subprocess.run([sys.executable, '-I', '-B', str(HERE / 'hosted-receipts.py'), pin, usb, ps2],
                          input=text, text=True, capture_output=True, check=False)


def main():
    want_usb = 'PASS W1-C12 bios usb: fixture\n'
    cases = (
        ('complete', lambda: check(FIXTURE.replace(want_usb, '')), 0, 'PASS hosted dev and Warren receipts'),
        ('missing row', lambda: check(FIXTURE.replace(want_usb, '')), 1, 'FAIL W1-C12: missing receipt'),
        ('duplicate row', lambda: check(FIXTURE.replace(want_usb, want_usb * 2)), 1, 'FAIL W1-C12: duplicate receipt'),
        ('wrong leg', lambda: check(FIXTURE.replace('W2-C0 uefi ps2', 'W2-C0 bios usb')), 1,
         'FAIL W2-C0: missing receipt'),
        ('reported red', lambda: check(FIXTURE + 'FAIL W1-C12 bios usb: fixture\n'), 1,
         'FAIL W1-C12: unexpected or failed receipt'),
        ('wrong keyboard default', lambda: check(FIXTURE.replace('asks C0,C12 on the usb', 'asks C0 on the usb')), 1,
         'FAIL W0 rows usb: missing receipt'),
        ('wrong revision', lambda: check(FIXTURE, pin='a' * 40), 1, 'FAIL W0 archive: missing receipt'),
        ('missing I0', lambda: check('\n'.join(FIXTURE.splitlines()[1:])), 1, 'FAIL I0: missing receipt'),
        ('missing I1', lambda: check(FIXTURE.replace('I1 PASS', 'I1 OMIT')), 1, 'FAIL I1: missing receipt'),
        ('no boots', lambda: check('\n'.join(FIXTURE.splitlines()[:6]) + '\n' + FIXTURE.splitlines()[-1].replace(
            'legs bios-usb,uefi-ps2,', 'legs ,')), 1, 'FAIL Warren summary: missing receipt'),
        ('duplicate default name', lambda: check(FIXTURE, usb='C0,C0'), 2, 'FAIL expected rows: invalid USB list'),
    )
    failed = False
    for name, run, want_exit, want_line in cases:
        got = run()
        if got.returncode == want_exit and want_line in got.stdout.splitlines():
            print(f'PASS hosted receipts self-test: {name}')
        else:
            failed = True
            print(f'FAIL hosted receipts self-test: {name}: exit {got.returncode}, wanted {want_exit}')
            print(got.stdout + got.stderr, end='')
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
