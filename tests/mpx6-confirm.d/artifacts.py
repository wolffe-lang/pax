#!/usr/bin/env python3
"""The confirmed suite's last row: what CI uploads holds nothing a guest's console or a password step printed.

    artifacts.py PUBLIC [--dry]

Scans every file under PUBLIC (the half of the suite's work directory the job uploads). Fails on a console log,
QEMU log, serial FIFO, typed-input record or key file by name; on a disk or ISO image or an initramfs; and on any
file holding a password prompt (passwd's and login's). Prints the count it scanned, then
  PASS I-confirm-ARTIFACTS: no console log, typed input, image or password prompt in the public files
or one FAIL I-confirm-ARTIFACTS line per finding. Exit 0 or 1.
"""
import argparse
from pathlib import Path
import sys

NAMES = ('session.log', 'qemu.log', 'serial', 'keys')
SUFFIXES = ('.img', '.iso', '.cpio', '.typed', '.in')
PROMPTS = (b'New password: ', b'Retype new password: ', b'Current password: ', b'Password: ')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('public', type=Path)
    p.add_argument('--dry', action='store_true')
    a = p.parse_args()
    if a.dry:
        print(f'WOULD CHECK I-confirm-ARTIFACTS: every file under {a.public}')
        return 0
    files = sorted(f for f in a.public.rglob('*') if f.is_file() or f.is_symlink())
    findings = []
    for f in files:
        rel = f.relative_to(a.public).as_posix()
        if f.is_symlink():
            findings.append(f'{rel} is a link')
        elif f.name.startswith(NAMES) or f.name.endswith(SUFFIXES):
            findings.append(f'{rel} is a console, input or image file by its name')
        elif any(s in f.read_bytes() for s in PROMPTS):
            findings.append(f'{rel} holds a password prompt')
    for why in findings:
        print(f'FAIL I-confirm-ARTIFACTS: {why}', flush=True)
    if findings:
        return 1
    print(f'ARTIFACTS scanned {len(files)} public files', flush=True)
    print('PASS I-confirm-ARTIFACTS: no console log, typed input, image or password prompt in the public files', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
