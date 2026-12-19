#!/usr/bin/env python3
"""Two gates: host PROG WORK DISKTOOLS, or signed INPUTS WORK on a KVM runner."""
from collections import Counter
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
FW = ('bios', 'uefi')
HOST = ['K-ROLLBACK-REPLAY-host', 'K-OTHER-arm', 'K-OTHER-confirm'] + [
    'K-GUARD-' + case for case in ('pre-switch', 'pending', 'generation', 'disk', 'archive', 'kernel', 'menu')]
CONFIRM = ['KU-confirm-published', 'KU-confirm-cleanup']
RESCUE = [f'K-{case}-{fw}' for fw in FW for case in ('COMMIT', 'ARCHIVE', 'RESCUE-A')]
REPLAY = HOST + [f'K-{case}-{fw}' for fw in FW for case in
                 ('ROLLBACK-CUT', 'ROLLBACK-REPLAY', 'RECEIPT-publish', 'RECEIPT-after', 'FOURTH', 'SWEEP')]


def judge(lines, rc, expected):
    rows = Counter(line.split()[1].rstrip(':') for line in lines if line.startswith(('PASS K-', 'PASS KU-')))
    if rc or rows != Counter(expected) or any(line.startswith(('FAIL ', 'ERROR ', 'SKIP ')) for line in lines):
        raise ValueError(f'exit={rc}, missing={Counter(expected) - rows}, unexpected={rows - Counter(expected)}')
    if expected == REPLAY:
        for fw in FW:
            count, = [int(m[1]) for line in lines if (m := re.fullmatch(f'PASS K-SWEEP-{fw} groups=([0-9]+)', line))]
            prefix = [int(line.split()[2]) for line in lines if line.startswith(f'PREFIX {fw} ')]
            if count < 38 or prefix != list(range(count)):
                raise ValueError(f'{fw}: incomplete durable prefixes')


def host(prog, work, tools):
    # Reuse the exact rollback entry and its whole-disk comparison. It needs
    # no package publisher, kernel build, network or virtual machine.
    work.mkdir()
    sys.argv = ['pax-boot.py', str(prog), str(work), str(tools)]
    pb = runpy.run_path(str(HERE / 'pax-boot.py'))
    kr = runpy.run_path(str(HERE / 'kernel-rescue.py'), init_globals={'boot': pb})
    context = dict(pb=pb, kr=kr, sha=kr['sha'], need=kr['need'], run=kr['run'])
    code = runpy.run_path(str(HERE / 'rollback-replay.py'), init_globals=context)
    ok = code['host']()
    if not ok or code['failures']:
        raise ValueError('host replay or input checks failed')


def group(name, args, expected):
    start = time.monotonic()
    proc = subprocess.Popen(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = []
    for line in proc.stdout:
        print(line, end='', flush=True)
        lines.append(line.rstrip('\n'))
    rc = proc.wait()
    print(f'K-TIME {name} elapsed={time.monotonic()-start:.3f}s exit={rc}', flush=True)
    judge(lines, rc, expected)
    print(f'PASS K-CI-{name} rows={len(expected)}', flush=True)


def selftest():
    for expected in (HOST, RESCUE, REPLAY, CONFIRM):
        lines = ['PASS ' + name + (' groups=38' if name.startswith('K-SWEEP-') else '') for name in expected]
        if expected == REPLAY:
            lines += [f'PREFIX {fw} {i} sectors=8' for fw in FW for i in range(38)]
        judge(lines, 0, expected)
        for bad, rc in ((lines, 1), (lines[:-1], 0), (lines * 2, 0), (lines + ['FAIL planted'], 0)):
            try:
                judge(bad, rc, expected)
            except ValueError:
                continue
            raise ValueError('accepted incomplete gate evidence')
    print('PASS K-CI-judge missing, repeated and failed rows refused')


def main(args):
    if args == ['--selftest']:
        selftest()
    elif len(args) == 4 and args[0] == '_host':
        host(*map(Path, args[1:]))
    elif len(args) == 4 and args[0] == 'host':
        group('host', [sys.executable, '-I', '-B', __file__, '_host', *args[1:]], HOST)
    elif len(args) == 3 and args[0] == 'signed':
        for name, expected in [('kernel-rescue', RESCUE), ('rollback-replay', REPLAY),
                               ('confirm-replay', CONFIRM)]:
            group(name, ['bash', HERE.parent / 'mpx6-install', '--only', name, '--firmware', 'both',
                         '--inputs', args[1], '--work', args[2]], expected)
        print('PASS K-CI-sweep both firmware traces complete')
    else:
        raise ValueError(__doc__)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ValueError, OSError) as error:
        print(f'FAIL K-CI {error}', file=sys.stderr)
        sys.exit(1)
