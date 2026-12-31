#!/usr/bin/env python3
"""The room check on disposable disks (#932): a payload that does not fit
refuses before the first write, with what is needed and what there is; the
size it names installs and checks clean; one block less refuses again.

fit-guest.py REPO WORK INSTALLER TOOLS MOUNT KERNEL LIMINE WITNESS [ext3|ext4] [bios|uefi]
An ext4 root takes the witness built with -DFIT_EXT4."""
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

repo, work, installer, tools, mount, kernel, limine, witness = map(Path, sys.argv[1:9])
profile, firmware = (sys.argv[9:11] + ['ext3', 'bios'][len(sys.argv[9:11]):])
assert profile in ('ext3', 'ext4') and firmware in ('bios', 'uefi'), (profile, firmware)
provenance = runpy.run_path(str(repo / 'tests/mpx6-install.d/provenance.py'))
D = provenance['D']
digests = provenance['E']['digests']
MIB = 1048576
# The root starts after the EFI partition, which ext4 makes larger.
ROOT_START = 2 * MIB + (512 if profile == 'ext4' else 64) * MIB
FLOOR = ROOT_START + 64 * MIB + 33 * 512  # the geometry floor, rounded as the plan rounds it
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
programs = {'pax-install': installer / 'pax-install',
            **{name: tools / name for name in ('paxfat', 'paxgpt', 'paxext2', 'limine')}}
for name, binary in programs.items():
    D['run']('strip', '-o', packed / name, binary)
extra = ['/tmp/:1777', '/source/home/:755', f'/bin/phase-fit={witness}:755',
         *(f'/bin/{name}={packed / name}:755' for name in ('limine', 'paxgpt', 'paxext2'))]
for root, tree in (('source', source), ('payload', payload)):
    dirs = {p.parent for name in tree for p in [Path(name)]}
    dirs.update(p for d in tuple(dirs) for p in d.parents)
    extra.extend(f'/{root}{directory}/:755'.replace('//', '/') for directory in sorted(dirs))
    extra.extend(f'/{root}{name}={path}:644' for name, path in tree.items())
here = work / 'fit'
stick, _, target, _, _, _ = D['fixture'](
    repo, here, packed, packed, mount, kernel, limine, visits=0,
    run_prefix='/bin/mount -t tmpfs tmpfs /tmp\n/bin/phase-fit\n', extra_paths=extra,
)


def blank(size):
    """A used disk: old bytes at the front, where a write would show."""
    target.unlink()
    with target.open('wb') as f:
        f.write(b'\xa5' * (2 * MIB))
        f.truncate(size)


ACCEL = set()


def boot(label, size):
    blank(size)
    before = digests(here, f'before-{label}.sha256', (target,))
    log = here / f'session-{label}.log'
    with (here / f'halt-{label}.log').open('wb') as halt:
        booted = subprocess.run([str(repo / 'tools/qemu-halt'), '--firmware', firmware, '--elf', str(kernel),
                                 '--accel', 'auto', '--serial', str(log), '--timeout', '1200', '--marker', 'halt',
                                 '--no-screen', '--boot-ahci', '--drive', f'{target};serial=SCREEN-DATA',
                                 # The row holds the payload twice in memory (the source and the staged
                                 # copy), and UEFI firmware keeps some: 256 MiB is not enough there.
                                 '--qemu', '-m', '--qemu', '512M',
                                 str(stick)], stdout=halt, stderr=halt, timeout=1500)
    text = log.read_text(errors='replace').replace('\r\n', '\n')
    if 'PAX_SCREEN_RECORDS' in os.environ:
        out = Path(os.environ['PAX_SCREEN_RECORDS']) / 'fit'
        out.mkdir(parents=True, exist_ok=True)
        (out / log.name).write_text(text)
    if booted.returncode or 'qemu-halt: HALTED in pax_halt' not in (here / f'halt-{label}.log').read_text():
        raise RuntimeError(f'{label}: no verified halt: {(here / f"halt-{label}.log").read_text()[-600:]!r}')
    meta = log.with_suffix('.log.meta').read_text().splitlines()
    ACCEL.update(line.split(': ', 1)[1] for line in meta if line.startswith('accel: '))
    for line in text.split('\n'):
        if line.startswith('memory: '):
            print(f'{label}: guest {line}', flush=True)
    stopped = [line for line in text.split('\n') if line.startswith('pax-install: staging ')]
    if stopped:
        raise RuntimeError(f'{label}: the install stopped before the room check was reached: {stopped}')
    if text.count('FIT-DRYRUN-EXIT-0\n') != 1:
        raise RuntimeError(f'{label}: the dry run failed: {text[-2000:]!r}')
    unchanged = before == digests(here, f'after-{label}.sha256', (target,))
    return text, unchanged


def refusal(label, text, unchanged, size):
    said = {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(
        r'^pax-install: refused before writes: the (disk|root) needs (\d+) bytes and has (\d+)$', text, re.M)}
    if 'FIT-INSTALL-EXIT-1\n' not in text or set(said) != {'disk', 'root'}:
        raise RuntimeError(f'{label}: no refusal with the two numbers: {text[-2500:]!r}')
    if said['disk'][1] != size or said['disk'][0] <= size or said['root'][0] <= said['root'][1]:
        raise RuntimeError(f'{label}: the numbers {said}')
    if not unchanged or 'phase gpt' in text:
        raise RuntimeError(f'{label}: the target changed')
    return said


try:
    text, unchanged = boot('floor', FLOOR)
    first = refusal('floor', text, unchanged, FLOOR)
    smallest = first['disk'][0]
    print(f'PASS I-fit-refused: the floor disk refuses before any write; root needs {first["root"][0]} and has '
          f'{first["root"][1]}, disk needs {smallest} and has {FLOOR} ({profile}, {firmware}, accel '
          f'{", ".join(sorted(ACCEL))})', flush=True)

    text, unchanged = boot('exact', smallest)
    if 'FIT-INSTALL-EXIT-0\n' not in text or 'refused before writes' in text or unchanged:
        raise RuntimeError(f'exact: the size named does not install: {text[-2500:]!r}')
    if 'room check could not be made' in text:
        raise RuntimeError('exact: the check did not run')
    root = work / 'root.img'
    with target.open('rb') as f, root.open('wb') as out:
        f.seek(ROOT_START)
        left = first['root'][0]
        while left:
            block = f.read(min(left, MIB))
            out.write(block)
            left -= len(block)
    checked = subprocess.run(['e2fsck', '-fn', str(root)], capture_output=True, timeout=200)
    print(checked.stdout.decode(errors='replace').strip().split('\n')[-1], flush=True)
    if checked.returncode:
        raise RuntimeError(f'exact: e2fsck exit {checked.returncode}: {checked.stdout[-1500:]!r}')
    root.unlink()
    print(f'PASS I-fit-exact: a disk of {smallest} bytes installs and its root passes e2fsck -fn '
          f'({profile}, {firmware})', flush=True)

    text, unchanged = boot('short', smallest - 4096)
    second = refusal('short', text, unchanged, smallest - 4096)
    if second['disk'][0] != smallest:
        raise RuntimeError(f'short: it names {second["disk"][0]}, the first run named {smallest}')
    print(f'PASS I-fit-short: one block less refuses again with the same smallest disk; unchanged '
          f'({profile}, {firmware})', flush=True)
except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
    print(f'FAIL I-fit: {error}', flush=True)
    sys.exit(1)
