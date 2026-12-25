#!/usr/bin/env python3
"""The typed phrase's and the account choices' checkers in a disposable PAX guest (tests/mpx6-confirm).

    uichecks.py REPO WORK CHECKER DT MOUNT KERNEL LIMINE WITNESS --case phrase|accounts|provenance-parse

CHECKER holds pax-phrase-check, pax-accounts-check and pax-provenance-check (tools/mkinstall OUT MODE, from
tests/mpx6-install.d/phrase-check.lu, accounts-check.lu and provenance-check.lu, the boot-record parser's four
synthetic-record rules). WITNESS is the accounts checker's /bin/passwd: the
protocol witness tests/mpx6-install.d/accounts-passwd-witness.c, never a real password source. The guest mounts a
tmpfs on /tmp, runs the checker once from its live stick beside one disposable data disk, under BIOS on the suite's
accelerator; nothing is typed. Exit 0 after the case's PASS lines, each exactly once and in order, with no FAIL line
and both whole images unchanged; 1 when the guest printed a FAIL line (each is echoed); 2 for a harness fault.
"""
import argparse
from pathlib import Path
import runpy
import subprocess
import sys

INSTALL = Path(__file__).resolve().parent.parent / 'mpx6-install.d'
D = runpy.run_path(str(INSTALL / 'disk-screen.py'))
C = runpy.run_path(str(INSTALL / 'claim.py'))
E = runpy.run_path(str(INSTALL / 'confirm-screen.py'))
CASES = {
    'provenance-parse': ('pax-provenance-check', (
        'PASS I-confirm-PROVENANCE-ORIGIN',
        'PASS I-confirm-PROVENANCE-AMBIGUOUS',
        'PASS I-confirm-PROVENANCE-IDENTITY',
        'PASS I-confirm-PROVENANCE-MALFORMED')),
    'phrase': ('pax-phrase-check', (
        'PASS I-confirm-PHRASE: exact case and bytes; one retry; authorized receipt consumed',
        'PASS I-confirm-RETRY: blank, yes, token, altered spaces and overlong lines never select or earn a third try',
        'PASS I-confirm-CANCEL: q, EOF, back and changed layout invalidate the old challenge',
        'PASS I-confirm-FRESH: reviewed facts bind the code; an issued live-RAM code cannot be reserved twice',
        'PASS I-confirm-LINE: exact spaces, bounded drain, complete Enter and partial EOF')),
    'accounts': ('pax-accounts-check', (
        'PASS I-confirm-PASSWD-WITNESS: root child changed only private scratch before deliberately returning failure',
        'PASS I-confirm-PASSWD-WITNESS: alex child changed only the expected staged field before returning success',
        'PASS I-confirm-ACCOUNT-EXPLICIT: failed password restored scratch; two explicit decisions precede review',
        'PASS I-confirm-ACCOUNT-LOCK: warning is exact, and back or EOF clears the review decisions',
        'PASS I-confirm-DONE: verified only; q or EOF returns to shell; no reboot path')),
}


def run_lines(case, program):
    if case == 'provenance-parse':
        return ''.join(f'/bin/{program} {rule}\n' for rule in ('origin', 'ambiguous', 'identity', 'malformed'))
    return f'/bin/{program}\n'


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('repo', 'work', 'checker', 'dt', 'mount', 'kernel', 'limine', 'witness'):
        p.add_argument(name, type=Path)
    p.add_argument('--case', choices=tuple(CASES), required=True)
    a = p.parse_args()
    program, wanted = CASES[a.case]
    here = a.work / a.case
    extra = [f'/bin/{program}={a.checker / program}:755', '/tmp/:1777']
    if a.case == 'accounts':
        extra.append(f'/bin/passwd={a.witness}:755')
    stick, _, disk, _, _, _ = D['fixture'](
        a.repo, here, a.checker, a.dt, a.mount, a.kernel, a.limine, visits=0, include_installer=False,
        run_prefix=f'/bin/mount -t tmpfs tmpfs /tmp\n{run_lines(a.case, program)}', extra_paths=tuple(extra))
    before = E['digests'](here, 'before.sha256', (stick, disk))
    text = C['boot'](a.repo, here, stick, disk, a.kernel)
    after = E['digests'](here, 'after.sha256', (stick, disk))
    lines = text.splitlines()
    fails = [s for s in lines if s.startswith('FAIL ')]
    if fails:
        for s in fails:
            print(s, flush=True)
        return 1
    if after != before:
        raise RuntimeError('a whole image changed')
    seen = [s for s in lines if s.startswith('PASS ')]
    if seen != list(wanted):
        raise RuntimeError(f'the PASS lines differ from the {len(wanted)} expected: {seen!r}')
    for s in wanted:
        print(s, flush=True)
    print(f'VERIFIED {a.case} checker: {len(wanted)} PASS lines in order, no FAIL, both whole images unchanged', flush=True)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (AssertionError, OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f'FAIL I-confirm-UI-SETUP: {error}', file=sys.stderr, flush=True)
        sys.exit(2)
