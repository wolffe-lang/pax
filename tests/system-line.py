#!/usr/bin/env python3
"""The three lines before a console boot's first program, read from its serial log.

    system: PAX 0.0.1; version: #1 px12; hostname: pax[; /etc/hostname: REASON, using pax]
    kernel: COMMIT sha256 DIGEST, N bytes
    boot: N ms from the kernel's entry to its first program; ...

The first is what uname(2) answers, and stands once. The second is the line
under the banner again, byte for byte: people read it from a photograph of the
screen. tests/hostname-rows.py, tests/hostname-users.py and
tests/distribution-boot read these lines through this file.

    system-line.py --selftest    each reader red on a line that is missing, stands twice or is another
"""
from pathlib import Path
import re
import runpy
import sys

SYSTEM = re.compile(rb'system: ([^ ;]+) ([^ ;]+); version: ([^;]+); hostname: ([^ ;]*)(?:; /etc/hostname: ([^;]+), using pax)?')
BOOT = re.compile(rb"boot: \d+ ms from the kernel's entry to its first program; ")
CLI = ('HOST-UNAME-A', 'HOST-UNAME-SR', 'HOST-UNAME-N', 'HOST-HOSTNAME')


def fields(lines):
    """(system, release, version, hostname, reason or None) of the one system line, or None."""
    found = [line for line in lines if line.startswith(b'system: ')]
    match = SYSTEM.fullmatch(found[0]) if len(found) == 1 else None
    return match.groups() if match else None


def ordered(lines):
    """Whether the banner's kernel line stands again, the same, between the system line and the boot line."""
    kernel = [line for line in lines if line.startswith(b'kernel: ')]
    boot = [i for i, line in enumerate(lines) if BOOT.match(line)]
    if len(kernel) != 2 or len(boot) != 1 or boot[0] < 2:
        return False
    at = boot[0]
    return kernel[0] == kernel[1] == lines[at - 1] and lines.index(kernel[0]) < at - 2 and lines[at - 2].startswith(b'system: ')


def applets(lines):
    """[(row, passed)] for the four commands a guest ran and printed as `ROW STATUS TEXT`; None without a system line."""
    named = fields(lines)
    if named is None:
        return None
    system, release, version, host, _ = named
    want = (b' '.join([system, host, release, version, b'x86_64 GNU/Linux']), system + b' ' + release, host, host)
    return [(row, lines.count(row.encode() + b' 0 ' + text) == 1) for row, text in zip(CLI, want)]


def selftest():
    system = b'system: PAX 0.0.1; version: #1 px12; hostname: desk'
    kernel = b'kernel: 0123 sha256 abcd, 5 bytes'
    boot = b"boot: 9 ms from the kernel's entry to its first program; the console drew for 0 ms of it"
    said = [row.encode() + b' 0 ' + text for row, text in zip(CLI, (
        b'PAX desk 0.0.1 #1 px12 x86_64 GNU/Linux', b'PAX 0.0.1', b'desk', b'desk'))]
    probe = [b'PASS ' + n for n in (b'HOST-BOOT-UNAME', b'HOST-BOOT-PROC', b'HOST-OSTYPE', b'HOST-OSRELEASE', b'HOST-VERSION')]
    tail = [b'run 1: /bin/x', *said, *probe, b'HOST-UTS-SR=PAX 0.0.1',
            b'processors: available 1, active 1; none idle', b'PAX: init /bin/hostname-probe ended with status 0; nothing left to run']
    head = [b'PAX: the console', kernel, b'memory: 1']
    reason = b'; /etc/hostname: invalid name, using pax'
    judge = runpy.run_path(str(Path(__file__).with_name('hostname-rows.py')))['judge']
    bad = 0

    def case(name, middle, want):
        # want: the system line is read, the order holds, the guest rows that fail
        nonlocal bad
        lines = head + middle + tail
        rows = applets(lines)
        failed = {row for row, ok in judge(lines, 'selftest', '1', 'desk', '0') if not ok}
        got = (fields(lines) is not None, ordered(lines), rows is not None and all(ok for _, ok in rows), failed)
        ok = got == want
        bad += not ok
        print(f'{"PASS" if ok else "FAIL"} SYSTEM-LINE-{name}' + ('' if ok else f': {got}, wanted {want}'))

    both = {'HOST-IDENTITY', 'HOST-KERNEL-LINE'}
    case('good', [system, kernel, boot], (True, True, True, set()))
    case('missing', [kernel, boot], (False, False, False, both | {'HOST-FALLBACK'}))
    case('twice', [system, system, kernel, boot], (False, True, False, {'HOST-IDENTITY', 'HOST-FALLBACK'}))
    case('twice-apart', [system, kernel, boot, system], (False, True, False, {'HOST-IDENTITY', 'HOST-FALLBACK'}))
    case('on-the-kernel-line', [kernel + b'; uts: PAX 0.0.1; version: #1 px12; hostname: desk', boot],
         (False, False, False, both | {'HOST-FALLBACK'}))
    case('kernel-line-longer', [system, kernel + b'; hostname: desk', boot], (True, False, True, {'HOST-KERNEL-LINE'}))
    case('kernel-line-missing', [system, boot], (True, False, True, {'HOST-KERNEL-LINE'}))
    case('after-the-kernel-line', [kernel, system, boot], (True, False, True, {'HOST-KERNEL-LINE'}))
    case('another-name', [system.replace(b'desk', b'other'), kernel, boot], (True, True, False, {'HOST-IDENTITY'}))
    case('reason-unwanted', [system + reason, kernel, boot], (True, True, True, {'HOST-FALLBACK'}))
    print('PASS SYSTEM-LINE-SELFTEST' if not bad else 'FAIL SYSTEM-LINE-SELFTEST')
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] != ['--selftest']:
        sys.exit(__doc__)
    sys.exit(selftest())
