#!/usr/bin/env python3
"""QJ-selftest: tools/qual-judge says no, by class, with no QEMU.

Every case is a serial log and a QEMU record written here, each with the
class and exit status the judge must give. The passing take is built
first; every other case is that take with one thing taken away, moved or
changed, so a judge that cannot fail is caught by name.

    python3 -I tests/qual-judge-selftest.d/rows.py WORKDIR
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
JUDGE = HERE.parent.parent / 'tools' / 'qual-judge'
COMMIT = '6987dd3fd8470640371e2c3e707864eb1f76c71f'
KSHA = '654844da63805e133850cedebb645eca4a351c0e372d46d78594b24e02ccdccc'
KBYTES = 2916440
NONCE = '0123456789abcdef0123456789abcdef'
MSHA = 'a' * 64
TSHA = 'b' * 64
BUDGET = 60


def sha(b):
    return hashlib.sha256(b).hexdigest()


def result_text(code, reason, out, err, nonce=NONCE):
    return (f'nonce={nonce}\nmanifest={MSHA}\ntask={TSHA}\nbudget={BUDGET}\n'
            f'clock_start=1796000000\nclock_end=1796000002\nexit={code}\nreason={reason}\n'
            f'stdout={len(out)} {sha(out)}\nstderr={len(err)} {sha(err)}\n').encode()


def take(code=0, reason='exited', out=b'hello\x00\xff tail', err=b'', nonce=NONCE, status=0,
         drop=(), extra_after=None, replace=None, net_line=None, kernel_sha=KSHA, run_line=None):
    """The passing take's serial and meta, with named parts left out (`drop`),
    a line added after a named part (`extra_after`), or one part's line
    replaced (`replace`: {part: line})."""
    res = result_text(code, reason, out, err, nonce)
    parts = []

    def add(name, *lines):
        parts.append((name, list(lines)))

    add('firmware', 'SeaBIOS (version 1.16.3)', '\033cBooting from DVD/CD...\r')
    add('kernel1', f'kernel: {COMMIT} sha256 {kernel_sha}, {KBYTES} bytes')
    add('net', net_line or 'net: no virtio network device among 6 PCI functions; the network is off')
    add('kernel2', f'kernel: {COMMIT} sha256 {kernel_sha}, {KBYTES} bytes')
    add('run', run_line or 'run 1: /bin/sh /etc/paxq/run')
    add('ready', f'PAXQ v1 ready {COMMIT}')
    add('seed', f'PAXQ v1 seed {nonce} {MSHA} {TSHA} {BUDGET}')
    add('disk-seed', f'PAXQ v1 disk {nonce} seed /dev/vda 254:0 ext2 ro jbd2=none')
    add('disk-out', f'PAXQ v1 disk {nonce} out /dev/vdb 254:16 ext2 rw jbd2=none')
    add('disk-work', f'PAXQ v1 disk {nonce} work none')
    add('clock', f'PAXQ v1 clock {nonce} 1796000000')
    add('start', f'PAXQ v1 start {nonce}')
    add('exit', f'PAXQ v1 exit {nonce} {code} {reason}')
    for name, data in (('stdout', out), ('stderr', err), ('result', res)):
        lines = [f'PAXQ v1 file {nonce} {name} {len(data)} {sha(data)}']
        lines += base64.encodebytes(data).decode().splitlines()
        lines.append(f'PAXQ v1 file-end {nonce} {name}')
        add('file-' + name, *lines)
    add('end', f'PAXQ v1 end {nonce} {sha(res)}')
    add('kend', 'user: poweroff pid 1 reboot(2): the volumes written and marked clean',
        'poweroff: ACPI S5 types 5/5')
    out_lines = []
    for name, lines in parts:
        if name in drop:
            continue
        if replace and name in replace:
            lines = replace[name] if isinstance(replace[name], list) else [replace[name]]
        out_lines += lines
        if extra_after and name in extra_after:
            out_lines += extra_after[name]
    serial = '\r\n'.join(out_lines) + '\r\n'
    meta = ('cmd: qemu-system-x86_64 -machine q35 -nic none -drive file=pax-qual.iso,format=raw,media=cdrom,readonly=on '
            '-drive file=seed.img,if=none,id=d0,format=raw,readonly=on -device virtio-blk-pci,drive=d0\n'
            f'accel: kvm\nelapsed: 3.2s\nstatus: {status}\n')
    return serial, meta


def manifest():
    return {'schema': 'pax-qual-guest/1', 'pax_commit': COMMIT, 'protocol': 'PAXQ v1',
            'kernel': {'sha256': KSHA, 'bytes': KBYTES, 'commit': COMMIT, 'tier': 'release'}}


def record(nonce=NONCE, profile='net=none work=none'):
    return {'schema': 'pax-qual-seed/1', 'nonce': nonce, 'manifest_sha256': MSHA, 'task_sha256': TSHA,
            'budget': BUDGET, 'profile': profile}


def cases():
    other = 'fedcba9876543210fedcba9876543210'
    pan = ['PANIC page_fault kernel/user/user.lu:100']
    yield 'pass', take(), record(), 'TASK-PASSED', 0
    yield 'fail-3', take(code=3), record(), 'TASK-FAILED', 1
    yield 'budget', take(code=124, reason='budget'), record(), 'TASK-FAILED', 1
    yield 'crlf-escapes', take(out=b'', err=b'\x1b[31mred\x1b[0m'), record(), 'TASK-PASSED', 0
    yield 'not-booted', take(drop=('kernel1', 'kernel2', 'net', 'run', 'ready', 'seed', 'disk-seed', 'disk-out',
                                   'disk-work', 'clock', 'start', 'exit', 'file-stdout', 'file-stderr',
                                   'file-result', 'end', 'kend'), status=124), record(), 'NOT-RUN NOT-BOOTED', 3
    yield 'wrong-kernel', take(kernel_sha='c' * 64), record(), 'NOT-RUN WRONG-KERNEL', 3
    yield 'one-kernel-line', take(drop=('kernel2',)), record(), 'NOT-RUN WRONG-KERNEL', 3
    yield 'no-runner', take(run_line='run 1: /bin/pelt'), record(), 'NOT-RUN NO-RUNNER', 3
    yield 'no-ready', take(drop=('ready',)), record(), 'NOT-RUN NO-RUNNER', 3
    yield 'refused-no-seed', take(replace={'seed': 'PAXQ v1 refused - no-seed'},
                                  drop=('disk-seed', 'disk-out', 'disk-work', 'clock', 'start', 'exit',
                                        'file-stdout', 'file-stderr', 'file-result', 'end')), \
        record(), 'NOT-RUN NOT-SEEDED', 3
    yield 'refused-manifest', take(replace={'seed': f'PAXQ v1 refused {NONCE} seed-manifest'},
                                   drop=('disk-seed', 'disk-out', 'disk-work', 'clock', 'start', 'exit',
                                         'file-stdout', 'file-stderr', 'file-result', 'end')), \
        record(), 'NOT-RUN NOT-SEEDED', 3
    yield 'other-nonce', take(), record(nonce=other), 'NOT-RUN SEED-MISMATCH', 3
    yield 'other-manifest', take(replace={'seed': f'PAXQ v1 seed {NONCE} {"d" * 64} {TSHA} {BUDGET}'}), \
        record(), 'NOT-RUN SEED-MISMATCH', 3
    yield 'seed-rw', take(replace={'disk-seed': f'PAXQ v1 disk {NONCE} seed /dev/vda 254:0 ext2 rw jbd2=none'}), \
        record(), 'NOT-RUN PROFILE-BREACH', 3
    yield 'net-breach', take(net_line='net: virtio-net 1af4:1000 at 00:02.0, MAC 52:54:00:12:34:56'), \
        record(), 'NOT-RUN PROFILE-BREACH', 3
    yield 'work-missing', take(), record(profile='net=none work=ext3'), 'NOT-RUN PROFILE-BREACH', 3
    yield 'guest-fault', take(drop=('exit', 'file-stdout', 'file-stderr', 'file-result', 'end', 'kend'),
                              extra_after={'start': pan}, status=124), record(), 'NOT-RUN GUEST-FAULT', 3
    yield 'host-timeout', take(drop=('exit', 'file-stdout', 'file-stderr', 'file-result', 'end', 'kend'),
                               status=124), record(), 'NOT-RUN HOST-TIMEOUT', 3
    yield 'aborted', take(drop=('exit', 'file-stdout', 'file-stderr', 'file-result', 'end', 'kend'),
                          status=143), record(), 'NOT-RUN ABORTED', 3
    yield 'not-finished', take(drop=('exit', 'file-stdout', 'file-stderr', 'file-result', 'end', 'kend')), \
        record(), 'NOT-RUN NOT-FINISHED', 3
    yield 'no-end', take(drop=('end',)), record(), 'NOT-RUN UNCLEAN-END', 3
    yield 'no-poweroff', take(drop=('kend',), status=124), record(), 'NOT-RUN UNCLEAN-END', 3
    yield 'status-1', take(status=1), record(), 'NOT-RUN UNCLEAN-END', 3
    yield 'duplicate-exit', take(extra_after={'exit': [f'PAXQ v1 exit {NONCE} 0 exited']}), record(), \
        'NOT-RUN FRAMING', 3
    yield 'exit-before-start', take(drop=('start',), extra_after={'exit': [f'PAXQ v1 start {NONCE}']}), record(), \
        'NOT-RUN FRAMING', 3
    yield 'malformed', take(extra_after={'clock': ['PAXQ v1 clock']}), record(), 'NOT-RUN FRAMING', 3
    yield 'split-line', take(replace={'start': ['PAXQ v1 sta', f'rt {NONCE}']}), record(), 'NOT-RUN FRAMING', 3
    yield 'stdout-digest', take(replace={'file-stdout': [f'PAXQ v1 file {NONCE} stdout 12 {"e" * 64}',
                                                         base64.b64encode(b'hello\x00\xff tail').decode(),
                                                         f'PAXQ v1 file-end {NONCE} stdout']}), \
        record(), 'NOT-RUN FRAMING', 3
    yield 'result-exit-differs', take(replace={'exit': f'PAXQ v1 exit {NONCE} 7 exited'}), record(), \
        'NOT-RUN FRAMING', 3
    yield 'alive-between', take(extra_after={'start': [f'PAXQ v1 alive {NONCE} 30', f'PAXQ v1 alive {NONCE} 60']}), \
        record(), 'TASK-PASSED', 0
    yield 'alive-after-exit', take(extra_after={'exit': [f'PAXQ v1 alive {NONCE} 30']}), record(), \
        'NOT-RUN FRAMING', 3


def main():
    work = Path(sys.argv[1])
    work.mkdir(parents=True, exist_ok=True)
    if not JUDGE.is_file():
        print('FAIL QJ-selftest: no tools/qual-judge')
        return 1
    (work / 'manifest.json').write_text(json.dumps(manifest()))
    bad = n = 0
    for name, (serial, meta), rec, want_class, want_exit in cases():
        n += 1
        d = work / name
        d.mkdir(exist_ok=True)
        (d / 'serial.log').write_bytes(serial.encode())
        (d / 'serial.log.meta').write_text(meta)
        (d / 'seed.json').write_text(json.dumps(rec))
        p = subprocess.run([sys.executable, '-I', str(JUDGE), '--manifest', str(work / 'manifest.json'),
                            '--seed-record', str(d / 'seed.json'), '--serial', str(d / 'serial.log'),
                            '--meta', str(d / 'serial.log.meta'), '--out', str(d / 'verdict.json')],
                           capture_output=True, text=True, env={'PATH': os.environ.get('PATH', '/usr/bin:/bin')})
        got_class = None
        try:
            v = json.loads((d / 'verdict.json').read_text())
            got_class = v['class'] + ('' if v['class'].startswith('TASK') else ' ' + v['reason'])
        except (OSError, ValueError, KeyError):
            pass
        if p.returncode == want_exit and got_class == want_class:
            print(f'  ok {name}: {want_class}, exit {want_exit}')
        else:
            bad += 1
            print(f'FAIL QJ-selftest: {name}: want {want_class} exit {want_exit}, got {got_class} exit {p.returncode}'
                  f' {p.stderr.strip()[:200]}')
    if bad:
        print(f'FAIL QJ-selftest: {bad} of {n} cases')
        return 1
    print(f'PASS QJ-selftest: {n} cases, each its class and exit status')
    return 0


if __name__ == '__main__':
    sys.exit(main())
