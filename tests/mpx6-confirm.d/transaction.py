#!/usr/bin/env python3
"""The confirmed transaction's rows (tests/mpx6-confirm, group transaction).

    transaction.py REPO BIN PRIVATE PUBLIC [--rows NAME[,NAME...]] [--dry]

BIN holds the head's builds (tests/mpx6-confirm names each): kernel.elf, pax-uefi-transaction-check, tx-pty,
tx-root, passwd, login, pelt, mount, umount, paxgpt, paxfat, paxext2, pax-install, pax-install-legacy (the
installer as it was before its upgrade-policy fix) and limine/ (BOOTX64.EFI, limine-bios.sys). Each row runs
in its own session under PRIVATE/<row>; only its structured receipts are copied to PUBLIC/<row>. Nothing a
guest's console printed is copied, so no terminal of a password step leaves PRIVATE.

One line a row result, on standard output and in PUBLIC/verdicts.txt:
  PASS I-confirm-TX/<row>: <witness>                 each witness the row must print, in order
  FAIL I-confirm-TX/<row>: <rule>: <why>             the rule the head broke, as the row named it
  FAIL I-confirm-TX/<row>: harness: <why>            anything else
then `transaction: PASS` or `transaction: FAIL (N of M rows)`. Exit 0 or 1. Each row also prints
`TIME <row> <seconds> s of <bound>` (and appends PUBLIC/times.txt): a measurement, never a required line.

PAX_CONFIRM_ACCEL (kvm or tcg) and PAX_CONFIRM_FACTOR (each bound's multiplier) reach every row.
--dry prints each row's command, bound and witnesses (WOULD CHECK) and runs nothing; it never prints PASS.
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
EPOCH = '1700000000'
NORMAL = 'VERIFIED candidate {}: guest evidence and whole-image digests'
# name, script, arguments' row, PTY case or installer, the witness lines in order
ROWS = (
    ('tx-upgrade-legacy-control', 'txupgrade.py', 'legacy', 'pax-install-legacy',
     ('CONTROL RED I-confirm-TX-UPGRADE: the installer before its policy fix reached the BIOS producer',)),
    ('tx-upgrade-fixed', 'txupgrade.py', 'fixed', 'pax-install',
     ('VERIFIED actual fixed pax-install upgrade without BIOS dispatch',)),
    ('tx-upgrade-guided-shape', 'txupgrade.py', 'guided-shape', 'pax-install',
     ('VERIFIED legacy-shape positive BIOS dispatch without BIOS mutation',)),
    ('tx-normal', 'txhost.py', 'normal', None,
     (NORMAL.format('normal'), 'CONTROL RED I-confirm-TX-BOOT: the altered EFI fallback failed the same target-only UEFI boot')),
    ('tx-stale', 'txhost.py', 'stale', None, ('TX STALE refused before writing',)),
    ('tx-cut-start', 'txhost.py', 'start-durable', None, (NORMAL.format('start-durable'),)),
    ('tx-cut-gpt', 'txhost.py', 'gpt-durable', None, (NORMAL.format('gpt-durable'),)),
    ('tx-cut-root', 'txhost.py', 'root-durable', None, (NORMAL.format('root-durable'),)),
    ('tx-done-keys', 'txhost.py', 'normal', 'done-keys', ('VERIFIED candidate done-keys: verified Done and caller return',)),
    ('tx-done-eof', 'txhost.py', 'normal', 'done-eof', ('VERIFIED candidate done-eof: verified Done and caller return',)),
    ('tx-locked-both', 'txhost.py', 'normal', 'locked-both',
     ('VERIFIED candidate locked-both: cancelled at the phrase with no disk written',)),
    ('tx-mismatch', 'txhost.py', 'normal', 'mismatch', ('VERIFIED candidate mismatch: cancelled at the phrase with no disk written',)),
    ('tx-cut-written', 'txhost.py', 'start-written', None,
     ('VERIFIED candidate start-written: unflushed start record recovered as captured, lost and torn without resume',)),
    ('tx-login', 'txhost.py', 'normal', 'host-secret',
     ('VERIFIED candidate host-secret: installed login accepts the set secret, refuses a wrong one, root witness reached',)),
    ('tx-reinstall', 'txhost.py', 'normal', 'reinstall',
     ('VERIFIED candidate reinstall: earlier unfinished install named under the review, a new attempt verified Done and '
      'cold boot, and a cut of that attempt holds only its own steps',)),
)
# Seconds on KVM; PAX_CONFIRM_FACTOR multiplies each. The reinstall boots five guests: the first attempt's cut,
# the reinstall, its cold boot, the cut of the new attempt and that cut's recovery.
SECONDS = {'txupgrade.py': 600, 'txhost.py': 1200}
ROW_SECONDS = {'tx-reinstall': 2700}
# A row's structured receipts: never a console log, a QEMU log or an image.
PUBLIC = frozenset(('qemu-actual.json', 'disk-hashes.json', 'cut-qmp.json', 'halt.log', 'gpt.txt', 'fat.fsck', 'ext3.fsck'))
WITNESS = ('VERIFIED ', 'TX STALE ', 'CONTROL RED ', 'FAIL I-confirm-')
BINS = ('kernel.elf', 'pax-uefi-transaction-check', 'tx-pty', 'tx-root', 'passwd', 'login', 'pelt', 'mount', 'umount',
        'paxgpt', 'paxfat', 'paxext2', 'pax-install', 'pax-install-legacy', 'limine/BOOTX64.EFI', 'limine/limine-bios.sys')


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def argv(a, name, script, row, case, qemu):
    b, out = a.bin, a.private / name
    if script == 'txupgrade.py':
        return [HERE / script, a.repo, out, b, b / 'kernel.elf', b / 'limine', b / case, b / 'pelt', b / 'mount', b / 'umount',
                qemu, '--row', row]
    args = [HERE / script, a.repo, out, b, b / 'kernel.elf', b / 'limine', b / 'pax-uefi-transaction-check', b / 'tx-pty',
            b / 'passwd', b / 'tx-root', b / 'mount', qemu, b / 'pelt',
            '--shell-sha256', 'DRY' if a.dry else sha(b / 'pelt'), '--row', row, '--login', b / 'login']
    if case:
        args += ['--pty-case', case]
    return args


def publish(a, name):
    src, dest = a.private / name, a.public / name
    if not src.is_dir():
        return
    for p in sorted(src.rglob('*')):
        if p.is_symlink() or not p.is_file():
            continue
        if (p.name in PUBLIC or (name == 'tx-normal' and p.name == 'session.log')) and p.stat().st_size <= 512 * 1024:
            q = dest / p.relative_to(src)
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, q)
        elif p.suffix == '.img':
            p.unlink()  # disk images stay nowhere once the row is scored: runner disk is bounded


def run_row(a, name, script, row, case, expected, qemu, factor):
    seconds = ROW_SECONDS.get(name, SECONDS[script]) * factor
    cmd = [sys.executable, '-I', *map(str, argv(a, name, script, row, case, qemu))]
    if a.dry:
        print(f'DRY {name}: bound {seconds} s: {" ".join(cmd)}')
        return [f'WOULD CHECK I-confirm-TX/{name}: {w}' for w in expected], True
    started = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        stdout, stderr = proc.communicate(timeout=seconds)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)  # the row's own session: its QEMU children end with it
        stdout, stderr = proc.communicate(timeout=30)
        rc = None
    elapsed = round(time.monotonic() - started)
    print(f'TIME {name} {elapsed} s of {seconds}', flush=True)
    with (a.public / 'times.txt').open('a') as f:
        f.write(f'{name} {elapsed} {seconds}\n')
    (a.private / f'{name}.row.log').write_bytes(stdout[-512 * 1024:] + stderr[-512 * 1024:])
    publish(a, name)
    seen = [s for s in stdout.decode(errors='replace').splitlines() if s.startswith(WITNESS)]
    if rc == 0 and tuple(seen) == expected:
        return [f'PASS I-confirm-TX/{name}: {w}' for w in expected], True
    reds = [s for s in seen if s.startswith('FAIL I-confirm-')]
    if rc == 1 and reds:
        return [f'FAIL I-confirm-TX/{name}: {s[len("FAIL "):]}' for s in reds], False
    why = [s for s in stderr.decode(errors='replace').splitlines() if s.startswith('HARNESS ')]
    if rc is None:
        reason = f'no result within {seconds} s'
    elif why:
        reason = why[-1][len('HARNESS '):][:300]
    else:
        reason = f'exit {rc}, witnesses {seen!r}'[:300]
    return [f'FAIL I-confirm-TX/{name}: harness: {reason}'], False


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('repo', 'bin', 'private', 'public'):
        p.add_argument(name, type=Path)
    p.add_argument('--rows', default='')
    p.add_argument('--dry', action='store_true')
    a = p.parse_args()
    # The rows' fixtures are made on the host with the disk tools, whose GUIDs and timestamps follow
    # SOURCE_DATE_EPOCH, and the rows compare them with GUIDs derived from this epoch.
    if os.environ.get('SOURCE_DATE_EPOCH') != EPOCH:
        sys.exit(f'transaction.py: SOURCE_DATE_EPOCH must be {EPOCH} (the rows\' fixture GUIDs follow it)')
    accel = os.environ.get('PAX_CONFIRM_ACCEL', '')
    factor = int(os.environ.get('PAX_CONFIRM_FACTOR', '0'))
    if accel not in ('kvm', 'tcg') or factor < 1:
        sys.exit('transaction.py: PAX_CONFIRM_ACCEL (kvm or tcg) and PAX_CONFIRM_FACTOR (1 or more) are required')
    names = [r[0] for r in ROWS]
    chosen = a.rows.split(',') if a.rows else names
    unknown = [n for n in chosen if n not in names]
    if unknown:
        sys.exit(f'transaction.py: unknown rows: {" ".join(unknown)}')
    qemu = shutil.which('qemu-system-x86_64') or 'qemu-system-x86_64'
    if not a.dry:
        missing = [n for n in BINS if not (a.bin / n).is_file()]
        if missing:
            sys.exit(f'transaction.py: missing builds: {" ".join(missing)}')
        if not shutil.which('qemu-system-x86_64'):
            sys.exit('transaction.py: no qemu-system-x86_64')
        for d in (a.private, a.public):
            d.mkdir(parents=True, exist_ok=True)
    lines, failed, total = [], 0, 0
    for name, script, row, case, expected in ROWS:
        if name not in chosen:
            continue
        total += 1
        got, ok = run_row(a, name, script, row, case, expected, qemu, factor)
        failed += 0 if ok else 1
        for line in got:
            print(line, flush=True)
        lines += got
    end = (f'transaction: DRY ({total} rows, none run)' if a.dry else 'transaction: PASS' if not failed else
           f'transaction: FAIL ({failed} of {total} rows)')
    print(end, flush=True)
    if not a.dry:
        (a.public / 'verdicts.txt').write_text('\n'.join(lines + [end]) + '\n')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
