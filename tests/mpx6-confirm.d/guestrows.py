#!/usr/bin/env python3
"""The confirmed installer's earlier stages, one group at a time (tests/mpx6-confirm).

    guestrows.py REPO BIN PRIVATE PUBLIC --group GROUP [--dry]

GROUP is claim, custody, transport, readback, provenance, screens, phrase or accounts. Each row runs one driver
in its own session, as its own work directory under PRIVATE/GROUP. BIN holds the head's builds, as tests/mpx6-confirm
lays them out: bin/ (pax-install and every check mode the drivers start), dt/ (paxgpt, paxfat, paxext2, paxpart),
mount/, kernel.elf, limine/, and the native witnesses. A row's structured receipts (whole-image digests, halt
receipts, predictions) are copied to PUBLIC/GROUP/<row>; no console log, typed-input record or image is.

A row passes when its driver exits as the row says and prints each of the row's lines exactly once, with no FAIL
line the row does not name. Gate rows exit 0. Control rows (`control`) stay red by design: a witness of the guided
installer's legacy path, which these checks were written against, still reaching what the confirmed path refuses;
they exit 1 with their FAIL line, or 0 with an "OBSERVED EXPECTED RED" line. One line a row line:
  PASS I-confirm-<GROUP>/<row>: <line>        (a control's FAIL line reads "control stays red: <rule>: ...")
  FAIL I-confirm-<GROUP>/<row>: <rule>: <why> (the FAIL lines the guest or the driver printed instead)
  FAIL I-confirm-<GROUP>/<row>: harness: <why>
then `<group>: PASS` or `<group>: FAIL (N of M rows)`, and `TIME <row> <seconds> s of <bound>` per row.

The framebuffer screen rows run on TCG whatever the suite's accelerator, their bounds widened by TCG_FACTOR:
under KVM, QEMU 8.2 ended every one of them with an abort before the first prompt (the halt receipts of the
first whole-suite rehearsal). The serial rows keep the suite's accelerator.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
INSTALL = HERE.parent / 'mpx6-install.d'
PUBLIC = ('.sha256', 'halt.log', 'prediction.json', 'readback-fixtures.json', 'fixture-guid.txt', 'snapshot-guid.txt',
          'live-sizes.txt')
SHOWN = ('PASS ', 'FAIL ', 'VERIFIED ', 'PROVED ', 'OBSERVED ')
# A disk tool's own error line (they print no console, typed input or secret).
TOOL_LINE = re.compile(r'(paxfat|paxgpt|paxext2|paxpart|mkinitramfs|limine): \S')
# QEMU's own diagnostics: its messages (program-name prefix), KVM's, and a CPU state dump's register lines. Nothing
# else from its output file reaches a public receipt, so no console byte or typed input can (tail-selftest.py).
QEMU_LINE = re.compile(r'(qemu-system-x86_64: |qemu: |KVM[ :]|kvm[ :_]|[A-Z][A-Z0-9]{1,3} ?=[0-9a-f]{4,16}( |$))')
TCG_FACTOR = 4  # tests/mpx6-confirm's TCG_FACTOR; main() refuses a TCG suite whose factor differs

CLAIM_RED = {
    'claim': 'FAIL I-confirm-CLAIM: exclusivity did not cover the next operation',
    'order': 'FAIL I-confirm-CLAIM-ORDER: review facts were read without retained exclusive custody',
    'bound': 'FAIL I-confirm-BOUND: the GPT child was given a target pathname instead of the held description',
    'layout': 'FAIL I-confirm-LAYOUT: a changed validated layout passed the old commit check',
}
CUSTODY = {
    'order': ('I-confirm-CLAIM-ORDER', 'exclusive custody preceded the first review read'),
    'claim': ('I-confirm-CLAIM', 'custody held through observation and released on close'),
    'layout': ('I-confirm-LAYOUT', 'changed layout was refused by name before dispatch'),
    'bound': ('I-confirm-BOUND', 'child shared the held description and did not get a target pathname'),
}
STRICT = {'CLEAN': 'READBACK STRICT ACCEPT CLEAN', 'GPT': 'READBACK STRICT REJECT GPT: gpt_mismatch',
          'FAT': 'READBACK STRICT REJECT FAT: fat_mismatch', 'EXT3': 'READBACK STRICT REJECT EXT3: ext3_mismatch',
          'CONFIG': 'READBACK STRICT REJECT CONFIG: config_mismatch', 'BIOS': 'READBACK STRICT REJECT BIOS: bios_mismatch',
          'EFI-CONTROL': 'READBACK STRICT REJECT EFI-CONTROL: boot_mismatch'}
SCREEN = {'keys': 'I-confirm-KEYS', 'no-table': 'I-confirm-NO-TABLE', 'no-table-dirty': 'I-confirm-NO-TABLE-DIRTY',
          'second': 'I-confirm-SECOND'}
PROVENANCE = {'bios': 'PASS I-confirm-PROVENANCE-BIOS: kernel boot GUIDs match medium GPT; bios layout reached; images unchanged',
              'uefi': 'PASS I-confirm-PROVENANCE-UEFI: kernel boot GUIDs match medium GPT; uefi layout reached; images unchanged',
              'optical': 'PASS I-confirm-PROVENANCE: named provenance refusal before layout; images unchanged',
              'cleared': 'PASS I-confirm-PROVENANCE-MISSING: named provenance refusal before layout; images unchanged'}

def rows(group):
    """(row, driver, arguments after the common ones as a function of (b, work), lines, exit, control, keep, bound)."""
    out = []
    if group == 'claim':
        for case in ('held', 'wrong'):
            line = {'held': 'PASS I-confirm-HANDOFF-ABI: inherited block description shared offset and excluded claim and mount',
                    'wrong': 'PASS I-confirm-WRONG-DESCRIPTION-WITNESS: same block device, different description rejected'}[case]
            out.append((f'claim-{case}', INSTALL / 'claim.py', lambda b, w, c=case: [
                w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'claim-witness',
                b / 'adopt-diagnostic-native', '--case', c],
                (line, f'VERIFIED {case} ABI control and all attached images unchanged'), 0, False, False, 400))
        for case in ('claim', 'order', 'bound', 'layout'):
            out.append((f'claim-{case}-legacy', INSTALL / 'claim.py', lambda b, w, c=case: [
                w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'claim-witness',
                b / 'adopt-diagnostic-native', '--case', c],
                (f'PASS {case}-before-witness: real legacy call path reached, halt verified, both images unchanged',
                 CLAIM_RED[case]), 1, True, False, 400))
        for state in ('idle', 'mounted'):
            out.append((f'adopt-{state}', INSTALL / 'adopt-diagnostic.py', lambda b, w, s=state: [
                w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'adopt-diagnostic-native',
                '--state', s],
                (f'VERIFIED I-confirm-ADOPT-DIAGNOSTIC {state} eight open and adoption attempts; images unchanged',),
                0, False, False, 400))
    elif group == 'custody':
        for case, (row, passed) in CUSTODY.items():
            out.append((f'custody-{case}', INSTALL / 'custody.py', lambda b, w, c=case: [
                w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'claim-witness',
                '--case', c, '--mode', 'fixed'],
                (f'PASS {row}: {passed}', f'VERIFIED fixed {row} real witness and both images unchanged'), 0, False, False, 400))
        out.append(('last-write', INSTALL / 'last-write.py', lambda b, w: [
            w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'claim-witness',
            b / 'last-write-witness', '--mode', 'fixed'],
            ('PASS I-confirm-CUSTODY-LAST-WRITE-fixed-witness: both sectors durable, blocked before and through final readback, full deltas exact',
             'PASS I-confirm-CUSTODY-LAST-WRITE: claim held through the final durable write, readback and release'),
            0, False, False, 400))
    elif group == 'transport':
        for family in ('GPT', 'FAT', 'EXT3', 'BIOS'):
            out.append((f'transport-{family.lower()}-legacy', INSTALL / 'transport.py', lambda b, w, f=family: [
                w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'claim-witness',
                b / 'transport-observer', '--family', f],
                (f'PASS I-confirm-TRANSPORT-{family}-before-witness: exact argv receipts, real claim and halt, complete images unchanged',
                 f'FAIL I-confirm-TRANSPORT-{family}: the legacy producer received a target pathname and no mapped description'),
                1, True, False, 400))
        for family in ('GPT', 'FAT', 'EXT3', 'BIOS'):
            # BIOS: the confirmed writer's refusal of a BIOS target, by its exact words, before any spawn.
            out.append((f'mapped-{family.lower()}', INSTALL / 'mapped-writer.py', lambda b, w, f=family: [
                w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'claim-witness', '--family', f],
                (f'PROVED {family}: candidate; real guest halt, exact receipts and whole-image prediction',), 0, False, False, 600))
    elif group == 'readback':
        for strict in (True, False):
            kind = 'strict' if strict else 'legacy'
            def common(b, w, s=strict, k=kind):
                extra = ['--strict', '--contender', b / 'claim-witness'] if s else []
                return [w.parent / k, w.parent / f'{k}-records', b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf',
                        b / 'limine', b / ('readback-select-strict' if s else 'readback-select'), b / 'readback-root', *extra]
            out.append((f'readback-{kind}-setup', INSTALL / 'readback-baseline.py', lambda b, w, c=common: [*c(b, w), '--setup'],
                        ('VERIFIED real legacy tools, clean FAT/ext3 controls and all six independently prepared changes before any guest',),
                        0, False, True, 900))
            for row in ('CLEAN', 'GPT', 'FAT', 'EXT3', 'CONFIG', 'BIOS', 'EFI-CONTROL'):
                if strict:
                    lines = (f'VERIFIED strict fixed {row}: {STRICT[row]}', f'VERIFIED whole images {row.lower()}: unchanged at genuine guest halt')
                    control = False
                elif row in ('CLEAN', 'EFI-CONTROL'):
                    lines = ({'CLEAN': 'PASS I-confirm-READBACK-CLEAN: known-good image passed the legacy verifier',
                              'EFI-CONTROL': 'PASS I-confirm-READBACK-EFI-CONTROL: legacy hash rejected altered EFI bytes'}[row],
                             f'VERIFIED READBACK {row}: genuine guest halt and both complete images unchanged')
                    control = False
                else:
                    lines = (f'OBSERVED EXPECTED RED FAIL I-confirm-READBACK-{row}: legacy verifier accepted the independently damaged fixture',
                             f'VERIFIED READBACK {row}: genuine guest halt and both complete images unchanged')
                    control = True
                out.append((f'readback-{kind}-{row.lower()}', INSTALL / 'readback-baseline.py',
                            lambda b, w, c=common, r=row: [*c(b, w), '--case', r], lines, 0, control, True, 400))
            if strict:
                for fw in ('bios', 'uefi'):
                    out.append((f'readback-target-only-{fw}', INSTALL / 'readback-baseline.py',
                                lambda b, w, c=common, f=fw: [*c(b, w), '--boot-only', f],
                                (f'VERIFIED target-only {fw}: one target, correct ext3 root PARTUUID, root witness, clean guest halt',),
                                0, False, True, 400))
    elif group == 'provenance':
        for case, line in PROVENANCE.items():
            out.append((f'provenance-{case}', INSTALL / 'provenance.py', lambda b, w, c=case: [
                w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'provenance-witness',
                '--case', c, '--mode', 'fixed'], (line,), 0, False, False, 600))
        out.append(('provenance-parse', HERE / 'uichecks.py', lambda b, w: [
            w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'accounts-passwd-witness',
            '--case', 'provenance-parse'],
            ('PASS I-confirm-PROVENANCE-ORIGIN', 'PASS I-confirm-PROVENANCE-AMBIGUOUS', 'PASS I-confirm-PROVENANCE-IDENTITY',
             'PASS I-confirm-PROVENANCE-MALFORMED',
             'VERIFIED provenance-parse checker: 4 PASS lines in order, no FAIL, both whole images unchanged'),
            0, False, False, 400))
    elif group == 'screens':
        for case, row in SCREEN.items():
            for console in ('serial', 'framebuffer'):
                out.append((f'screen-{case}-{console}', INSTALL / 'confirm-screen.py', lambda b, w, c=case, s=console: [
                    w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine',
                    '--accel', 'tcg' if s == 'framebuffer' else os.environ.get('PAX_CONFIRM_ACCEL', 'kvm'),
                    '--mode', 'normal', '--case', c, '--console', s],
                    (f'PASS {row}: {console}; exact screen and all attached images unchanged',), 0, False, False, 400))
    elif group in ('phrase', 'accounts'):
        count = 5
        lines = {'phrase': (
            'PASS I-confirm-PHRASE: exact case and bytes; one retry; authorized receipt consumed',
            'PASS I-confirm-RETRY: blank, yes, token, altered spaces and overlong lines never select or earn a third try',
            'PASS I-confirm-CANCEL: q, EOF, back and changed layout invalidate the old challenge',
            'PASS I-confirm-FRESH: reviewed facts bind the code; an issued live-RAM code cannot be reserved twice',
            'PASS I-confirm-LINE: exact spaces, bounded drain, complete Enter and partial EOF'),
            'accounts': (
            'PASS I-confirm-PASSWD-WITNESS: root child changed only private scratch before deliberately returning failure',
            'PASS I-confirm-PASSWD-WITNESS: alex child changed only the expected staged field before returning success',
            'PASS I-confirm-ACCOUNT-EXPLICIT: failed password restored scratch; two explicit decisions precede review',
            'PASS I-confirm-ACCOUNT-LOCK: warning is exact, and back or EOF clears the review decisions',
            'PASS I-confirm-DONE: verified only; q or EOF returns to shell; no reboot path')}[group]
        out.append((group, HERE / 'uichecks.py', lambda b, w, g=group: [
            w, b / 'bin', b / 'dt', b / 'mount', b / 'kernel.elf', b / 'limine', b / 'accounts-passwd-witness', '--case', g],
            (*lines, f'VERIFIED {group} checker: {count} PASS lines in order, no FAIL, both whole images unchanged'),
            0, False, False, 400))
    else:
        raise SystemExit(f'guestrows.py: unknown group {group}')
    return out


def guest_reds(work):
    seen = []
    if work is not None and work.is_dir():
        for log in sorted(work.rglob('session.log')):
            for line in log.read_text(errors='replace').replace('\r', '').split('\n'):
                if line.startswith('FAIL I-confirm-') and line not in seen:
                    seen.append(line)
    return seen


def scan_dir(a, group, name, work):
    # The readback rows share their setup's work directory; each guest has its own directory in it.
    if group != 'readback':
        return work
    if name.startswith('readback-target-only-'):
        return a.private / group / 'strict' / ('boot-' + name.rsplit('-', 1)[1])
    kind, row = name.split('-', 2)[1:]
    return None if row == 'setup' else a.private / group / kind / ('guest-' + row)


def publish(src, dest, keep):
    if not src.is_dir():
        return
    for p in sorted(src.rglob('*')):
        if p.is_symlink() or not p.is_file():
            continue
        if p.name.endswith(PUBLIC) and not p.name.startswith('session.log') and p.stat().st_size <= 512 * 1024:
            q = dest / p.relative_to(src)
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, q)
        elif not keep and p.suffix in ('.img', '.iso'):
            p.unlink()


def tool_words(err, line):
    """The disk tool's own words after a driver's FAIL line: the multi-line setup error's tool line."""
    for s in err[err.index(line) + 1:]:
        if s.startswith('FAIL '):
            break
        if TOOL_LINE.match(s):
            return s.strip()[:120]
    return ''


def qemu_tail(a, group, name, dirs):
    """QEMU's own last words on a failed row, from the QEMU output files qemu-run writes beside each console
    file: of each file's last 12 lines, only QEMU's own diagnostics (QEMU_LINE) and none naming a password, to
    PUBLIC/GROUP/<row>/qemu-tail.txt. Returns the last such line, or ''. run_row calls it on red rows only."""
    out, last = [], ''
    # A group's rows and their guests can share a directory (scan_dir): each file is read once.
    files = sorted({f for d in dirs if d and d.is_dir() for f in d.rglob('*.qemu.log')})
    for f in files:
        tail = [t[:300] for t in f.read_text(errors='replace').splitlines()[-12:]
                if QEMU_LINE.match(t) and 'password' not in t.lower()]
        if tail:
            out += [f'== {f.relative_to(a.private).as_posix()[:-len(".qemu.log")]} (QEMU stderr, last lines)', *tail]
            last = tail[-1]
    if out:
        q = a.public / group / name / 'qemu-tail.txt'
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text('\n'.join(out) + '\n')
    return last


def report(group, name, lines, control):
    tag = f'I-confirm-{group.upper()}/{name}'
    return [f'PASS {tag}: control stays red: {s[len("FAIL "):]}' if control and s.startswith('FAIL ') else f'PASS {tag}: {s}'
            for s in lines]


def run_row(a, group, row, factor):
    name, driver, args, lines, want_rc, control, keep, seconds = row
    work = a.private / group / name
    cmd = [sys.executable, '-I', str(driver), str(a.repo), *map(str, args(a.bin, work))]
    # A row that names its own accelerator (the framebuffer rows: TCG) runs with that accelerator's factor.
    env = dict(os.environ)
    if '--accel' in cmd and cmd[cmd.index('--accel') + 1] != env['PAX_CONFIRM_ACCEL']:
        own = cmd[cmd.index('--accel') + 1]
        factor = TCG_FACTOR if own == 'tcg' else 1
        env.update(PAX_CONFIRM_ACCEL=own, PAX_CONFIRM_FACTOR=str(factor))
    seconds *= factor
    if a.dry:
        print(f'DRY {name}: bound {seconds} s, exit {want_rc}: {" ".join(cmd)}')
        return [f'WOULD CHECK I-confirm-{group.upper()}/{name}: {s}' for s in lines], True
    started = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, env=env)
    try:
        stdout, stderr = proc.communicate(timeout=seconds)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        stdout, stderr = proc.communicate(timeout=30)
        rc = None
    elapsed = round(time.monotonic() - started)
    print(f'TIME {name} {elapsed} s of {seconds}', flush=True)
    with (a.public / group / 'times.txt').open('a') as f:
        f.write(f'{name} {elapsed} {seconds}\n')
    (a.private / group / f'{name}.row.log').write_bytes(stdout[-512 * 1024:] + stderr[-512 * 1024:])
    if group != 'readback':
        publish(work, a.public / group / name, keep)
    out = [s for s in stdout.decode(errors='replace').splitlines() if s.startswith(SHOWN)]
    fails = [s for s in out if s.startswith('FAIL ')]
    if rc == want_rc and all(out.count(s) == 1 for s in lines) and all(s in lines for s in fails):
        return report(group, name, lines, control), True
    err = stderr.decode(errors='replace').splitlines()
    why = [s for s in err if s.startswith('FAIL ')]
    # A driver's own named verdict on standard error (not its -SETUP fault line) is a rule's red too.
    named = [s for s in why if s.startswith('FAIL I-confirm-') and not s.split(':', 1)[0].endswith('-SETUP')]
    reds = [s for s in fails if s not in lines] + [s for s in guest_reds(scan_dir(a, group, name, work))
                                                   if s not in lines and s not in fails] + named
    if reds:
        return [f'FAIL I-confirm-{group.upper()}/{name}: {s[len("FAIL "):][:300]}' for s in dict.fromkeys(reds)], False
    reason = (f'no result within {seconds} s' if rc is None else why[-1][len('FAIL '):] if why else
              f'exit {rc} (wanted {want_rc}), lines {out!r}')
    # The cause first, so the 300-character line keeps it: the disk tool's words, then QEMU's last line.
    tool = tool_words(err, why[-1]) if why and rc is not None else ''
    qemu = qemu_tail(a, group, name, (work, scan_dir(a, group, name, work)))
    cause = ''.join(f'{t}; ' for t in (tool, f'qemu: {qemu}' if qemu else '') if t)
    return [f'FAIL I-confirm-{group.upper()}/{name}: harness: {(cause + reason)[:300]}'], False


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('repo', 'bin', 'private', 'public'):
        p.add_argument(name, type=Path)
    p.add_argument('--group', required=True)
    p.add_argument('--dry', action='store_true')
    a = p.parse_args()
    accel = os.environ.get('PAX_CONFIRM_ACCEL', '')
    factor = int(os.environ.get('PAX_CONFIRM_FACTOR', '0'))
    if accel not in ('kvm', 'tcg') or factor < 1:
        sys.exit('guestrows.py: PAX_CONFIRM_ACCEL (kvm or tcg) and PAX_CONFIRM_FACTOR (1 or more) are required')
    if accel == 'tcg' and factor != TCG_FACTOR:
        sys.exit(f'guestrows.py: a TCG suite\'s factor is {TCG_FACTOR} here, not {factor}')
    if os.environ.get('SOURCE_DATE_EPOCH') != '1700000000':
        sys.exit('guestrows.py: SOURCE_DATE_EPOCH must be 1700000000 (the fixtures\' GUIDs follow it)')
    if 'PAX_SCREEN_RECORDS' in os.environ:
        sys.exit('guestrows.py: PAX_SCREEN_RECORDS would copy console logs out of PRIVATE; unset it')
    table = rows(a.group)
    if not a.dry:
        (a.private / a.group).mkdir(parents=True, exist_ok=True)
        (a.public / a.group).mkdir(parents=True, exist_ok=True)
        if a.group == 'readback':
            for k in ('strict', 'legacy'):
                (a.private / a.group / f'{k}-records').mkdir(exist_ok=True)
    lines, failed = [], 0
    for row in table:
        got, ok = run_row(a, a.group, row, factor)
        failed += 0 if ok else 1
        for line in got:
            print(line, flush=True)
        lines += got
    if not a.dry and a.group == 'readback':
        publish(a.private / a.group, a.public / a.group, keep=True)
        for p_ in (a.private / a.group).rglob('*'):
            if p_.is_file() and p_.suffix in ('.img', '.iso'):
                p_.unlink()
    end = (f'{a.group}: DRY ({len(table)} rows, none run)' if a.dry else f'{a.group}: PASS' if not failed else
           f'{a.group}: FAIL ({failed} of {len(table)} rows)')
    print(end, flush=True)
    if not a.dry:
        (a.public / a.group / 'verdicts.txt').write_text('\n'.join(lines + [end]) + '\n')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
