#!/usr/bin/env python3
"""The whole apply path with a listener, in a guest, on a disposable disk."""
import json
from pathlib import Path
import runpy
import subprocess
import sys

repo, work, installer, tools, mount, kernel, limine, witness = map(Path, sys.argv[1:])
provenance = runpy.run_path(str(repo / 'tests/mpx6-install.d/provenance.py'))
D = provenance['D']
digests = provenance['E']['digests']
inputs = work / 'inputs'
inputs.mkdir(parents=True)
assets = {
    '/boot/pax': kernel,
    '/boot/limine/limine-bios.sys': limine / 'limine-bios.sys',
    '/boot/EFI/BOOT/BOOTX64.EFI': limine / 'BOOTX64.EFI',
}


def data(name, text):
    path = inputs / name
    path.write_text(text, encoding='ascii')
    return path


# The same small independent source and payload as the write-order row.
source = dict(assets)
source.update({
    '/boot/limine/limine.conf': data('limine.conf', 'replaced by pax-install\n'),
    '/etc/passwd': data('passwd', 'root:x:0:0:root:/:/bin/pelt\n'),
    '/etc/group': data('group', 'root:x:0:\n'),
    '/etc/pax-run': data('run', 'fixture, not for reboot\n'),
})
game = data('test-only', 'fixture: not a game binary\n')
archive = data('test-only.source.tar.gz', 'fixture: not a source archive\n')
engine = data('test-only.engine.source.tar.gz', 'fixture: not an engine archive\n')
sha = D['sha']
tracks = '0' * 40
payload = {
    '/games.txt': data('games.txt', f'test-only {tracks} {sha(archive)} test-only 0755 {tracks} {sha(engine)}\n'),
    '/games.sha256': data('games.sha256', f'{sha(game)}  test-only\n'),
    '/boot.sha256': data('boot.sha256', ''.join(f'{sha(p)}  {name}\n' for name, p in assets.items())),
    f'/games/{game.name}': game,
    f'/games/{archive.name}': archive,
    f'/games/{engine.name}': engine,
}
packed = inputs / 'packed'
packed.mkdir()
programs = {'pax-install': installer / 'pax-install', 'pax-progress': installer / 'pax-progress-guest',
            **{name: tools / name for name in ('paxfat', 'paxgpt', 'paxext2', 'limine')}}
for name, binary in programs.items():
    D['run']('strip', '-o', packed / name, binary)
extra = ['/tmp/:1777', '/source/home/:755', f'/bin/phase-progress={witness}:755', '/broken/:755',
         *(f'/bin/{name}={packed / name}:755' for name in ('pax-progress', 'limine', 'paxgpt', 'paxext2')),
         # Every tool but limine, so that the apply fails at that step.
         *(f'/broken/{name}={packed / name}:755' for name in ('paxfat', 'paxgpt', 'paxext2'))]
for root, tree in (('source', source), ('payload', payload)):
    dirs = {p.parent for name in tree for p in [Path(name)]}
    dirs.update(p for d in tuple(dirs) for p in d.parents)
    extra.extend(f'/{root}{directory}/:755'.replace('//', '/') for directory in sorted(dirs))
    extra.extend(f'/{root}{name}={path}:644' for name, path in tree.items())
here = work / 'progress'
stick, _, target, _, _, _ = D['fixture'](
    repo, here, packed, packed, mount, kernel, limine, visits=0,
    run_prefix='/bin/mount -t tmpfs tmpfs /tmp\n/bin/phase-progress\n', extra_paths=extra,
)

# One event pair for each phase of the apply, then the final readback.
JOBS = ['gpt', 'zero-bios', 'zero-esp', 'zero-root', 'zero-gap', 'fat',
        *(f'mkdir-{i}' for i in range(4)), *(f'copy-boot-{i}' for i in range(4)),
        'root', 'limine', 'verify-gpt', *(f'verify-boot-{i}' for i in range(4)), 'verify']


def expected(fail_at=None):
    out, last = [], None

    def event(phase, state, step, code='ok'):
        out.append({'v': 1, 'sequence': len(out) + 1, 'phase': phase, 'state': state, 'step': step,
                    'steps': len(JOBS), 'last_durable': last, 'code': code})
        # The one failure this row makes: the tool is not there.
        if state == 'failed':
            out[-1]['reason'] = 'spawn not_found'

    for step, job in enumerate(JOBS, 1):
        event(job, 'started', step)
        if job == fail_at:
            event(job, 'failed', step, 'command_failed')
            return out
        last = job
        event(job, 'durable', step)
    event('result', 'complete', len(JOBS))
    return out


def lines_after(lines, prefix):
    return [line[len(prefix):] for line in lines if line.startswith(prefix)]


def block(lines, name):
    """The installer's own console lines of one apply that must not vary."""
    begin = lines.index(f'APPLY-BEGIN {name}')
    end = next(i for i in range(begin, len(lines)) if lines[i].startswith(f'APPLY-END {name} '))
    return [line for line in lines[begin + 1:end] if line.startswith(('phase ', 'sha256 /dev/'))]


def ledger_failure(disk):
    """What the installer recorded on the target for the step that failed."""
    with disk.open('rb') as f:
        f.seek(65536)
        raw = f.read(65536).split(b'\0', 1)[0]
    failed = [e for e in map(json.loads, raw.splitlines()) if e['state'] == 'failed']
    return f"{failed[-1]['phase']}: {failed[-1]['detail']}" if failed else 'no failed step recorded'


def check(text, failure, accel):
    lines = text.split('\n')
    if text.count('PROGRESS-DRYRUN-EXIT-0\n') != 1 or text.count('PROGRESS-EXIT-0\n') != 1:
        raise RuntimeError(f'the guest program did not finish; output ends with {text[-2500:]!r}')
    for name, outcome, lost in (('prior', 'ok', 'false'), ('quiet', 'ok', 'false'), ('whole', 'ok', 'false'), ('cut', 'ok', 'true'),
                                ('broken', 'command_failed', 'false')):
        want = f'APPLY-END {name} outcome={outcome} lost={lost}'
        if lines.count(want) != 1:
            raise RuntimeError(f'{name}: expected {want!r}, saw {lines_after(lines, f"APPLY-END {name} ")}')
    whole = lines_after(lines, 'EVENT whole ')
    got = [json.loads(line) for line in whole]
    if got != expected():
        first = next((i for i, (a, b) in enumerate(zip(got, expected())) if a != b), min(len(got), len(expected())))
        raise RuntimeError(f'whole: {len(got)} events, {len(expected())} expected; first difference at {first}: '
                           f'{got[first:first + 1]}')
    print(f'PASS I-apply-path-events: {len(got)} events, {len(JOBS)} steps, verify durable, then complete '
          f'(accel {accel})', flush=True)
    broken = [json.loads(line) for line in lines_after(lines, 'EVENT broken ')]
    if broken != expected('limine') or not failure.startswith('limine: spawn '):
        said = [line for line in lines if line.startswith(('user: ', 'pax-install: '))]
        raise RuntimeError(f'broken: {len(broken)} events; last {broken[-2:]}; the ledger says {failure!r}; '
                           f'the console says {said}')
    print(f'PASS I-apply-path-failed: a missing tool ends the events at a failed limine step, root durable '
          f'(accel {accel})', flush=True)
    disks = {name: lines_after(lines, f'DISK {name} ') for name in ('quiet', 'whole', 'cut')}
    if len({tuple(v) for v in disks.values()}) != 1 or len(disks['quiet'][0]) != 64:
        raise RuntimeError(f'first MiB differs with the listener: {disks}')
    console = block(lines, 'quiet')
    # For the record: the blank-disk install's lines that an installed disk does not repeat.
    for line in block(lines, 'prior'):
        if line not in console:
            print(f'NOTE blank disk only: {line}', flush=True)
    for name in ('whole', 'cut'):
        if block(lines, name) != console:
            differ = sorted(set(block(lines, name)) ^ set(console))
            raise RuntimeError(f'{name}: lines differ from the run with no listener: {differ}')
    if not any(line.startswith('phase result: complete') for line in console):
        raise RuntimeError('the run with no listener did not report completion')
    room = sum(len(line) + 1 for line in whole[:7]) + 20
    want = f'CUT room={room} size=1073741824 equal=true'
    if lines.count(want) != 1:
        raise RuntimeError(f'cut: expected {want!r}, saw {lines_after(lines, "CUT ")}')
    print(f'PASS I-apply-path-lost: the sink took 7 events and 20 bytes of {len(whole)}, then failed; '
          f'the install completed with the same {len(console)} lines and first MiB (accel {accel})', flush=True)


images = (stick, target)
log = here / 'session.log'
try:
    before = digests(here, 'before.sha256', images)
    # The row is about the order of events, not speed: hardware virtualisation
    # where this user may use it, emulation otherwise, and the receipt says which.
    with (here / 'halt.log').open('wb') as halt:
        booted = subprocess.run([str(repo / 'tools/qemu-halt'), '--firmware', 'bios', '--elf', str(kernel),
                                 '--accel', 'auto', '--serial', str(log), '--timeout', '1200', '--marker', 'halt',
                                 '--no-screen', '--boot-ahci', '--drive', f'{target};serial=SCREEN-DATA',
                                 str(stick)], stdout=halt, stderr=halt, timeout=1500)
    if booted.returncode or 'qemu-halt: HALTED in pax_halt' not in (here / 'halt.log').read_text():
        raise RuntimeError(f'no verified halt: {(here / "halt.log").read_text(errors="replace")[-600:]!r}')
    meta = log.with_suffix('.log.meta').read_text().splitlines()
    accel = next((line.split(': ', 1)[1] for line in meta if line.startswith('accel: ')), None)
    if accel not in ('kvm', 'tcg'):
        raise RuntimeError(f'the boot receipt names no accelerator: {accel!r}')
    if before[target.name] == digests(here, 'after.sha256', images)[target.name]:
        raise RuntimeError('the target did not change')
    # The last apply was the one with a tool missing: its record is on the disk.
    failure = ledger_failure(target)
    print(f'LEDGER {failure}', flush=True)
    check(log.read_text(errors='replace').replace('\r\n', '\n'), failure, accel)
except (OSError, RuntimeError, ValueError, StopIteration, subprocess.TimeoutExpired) as error:
    print(f'FAIL I-apply-path: {error}', flush=True)
    sys.exit(1)
finally:
    D['publish_guest']('progress', here)
