#!/usr/bin/env python3
"""An offline kernel transaction must leave rescue on the confirmed kernel.

python3 -I kernel-rescue.py WORK LIMINE BIN A.elf B.elf FIXTURES [--selftest]

FIXTURES/{1,2} are two signed test repositories with a common root, each
carrying one pax-kernel (1-1 or 2-1). A is the normal console build, B a
second bootable build. Boot A from an ISO to manage a separate ext3 target.
The test rescue archive runs the real banner and pxg, not a repair shell.
Before the fix only K-RESCUE-A should fail, once on each firmware: the
archive and transaction must work even when rescue mistakenly boots B.
"""
import argparse
import hashlib
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / 'tools'
FIRMWARE = ('bios', 'uefi')
ROOT_BYTES = 192 << 20
ARCHIVE = '/boot/pax-rescue-1-1.cpio'
NOW = '2026-11-09T00:00:00Z'
CLIENT = 'paxage 0.3.0 (pxg; format v1, file trust, pack and stage, linux transactions)'
BANNER = 'PAX rescue 1-1: / is this archive, in memory'
MOUNT = 'fstab: /dev/vda2 on /mnt/target: ext3, read-write, data=ordered'


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(*args):
    p = subprocess.run(list(map(str, args)), capture_output=True, timeout=520)
    if p.returncode:
        raise RuntimeError(f'{args[0]} exited {p.returncode}: {(p.stdout + p.stderr)[-800:]!r}')
    return p.stdout


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def archive(top, name, commands, programs, extra):
    rows = write(top / (name + '.run'), ('\n'.join(commands) + '\n').encode())
    cpio = top / (name + '.cpio')
    run(TOOLS / 'mkinitramfs', cpio, '/dev/', '/proc/', '/sys/', '/tmp/:1777', '/mnt/target/',
        f'/etc/pax-run={rows}:644', *(f'/bin/{p.name}={p}:755' for p in programs), *extra)
    return cpio


def prepare(args, n):
    repo = args.fixtures / str(n)
    pinned = args.fixtures / '1/metadata/1.root.json'
    need((repo / 'metadata/1.root.json').read_bytes() == pinned.read_bytes(), 'different test trust roots')
    now = f'--now {NOW}'
    target = '--root /mnt/target'
    boot = f'/bin/pax-boot {target} --disk /dev/vda'
    if n == 1:
        steps = [f'/bin/pxg init {target} --repo file:///repo --pinned-root /root.json '
                 f'--arch x86_64 --slot default {now}', f'/bin/pxg install {target} pax-kernel=1-1 {now}']
    else:
        steps = [f'/bin/pxg upgrade {target} {now}']
    steps += [f'/bin/pxg verify {target}', f'{boot} sync']
    if n == 1:
        steps.append(f'{boot} confirm')
    files = [f'/root.json={pinned}:644', f'/etc/fstab={args.work / "fstab"}:644']
    for sub in ('metadata', 'targets'):
        for p in sorted((repo / sub).iterdir()):
            need(p.is_file() and not p.is_symlink(), f'unexpected repository input {p}')
            files.append(f'/repo/{sub}/{p.name}={p}:644')
    prog = [args.bin / x for x in ('pxg', 'pax-boot', 'paxgpt', 'paxfat')]
    cpio = archive(args.work, f'phase{n}', steps, prog, files)
    iso = args.work / f'phase{n}.iso'
    run(TOOLS / 'mkimage', '--conf', TOOLS.parent / 'boot/limine-initramfs-quiet.conf',
        '--add', cpio, 'initramfs.cpio', args.a, iso)
    manifest, = (repo / 'targets').glob(f'*.pax-kernel-{n}-1.manifest')
    data = manifest.read_bytes()
    need(manifest.name.startswith(sha(data) + '.'), 'manifest filename digest')
    return iso, data


def receipts(text, expected):
    lines = text.splitlines()
    need(not any(x in text for x in ('PANIC', 'PAX: writing the volumes at the end:', ' refused: ',
                                     'ended without an exit status')), 'guest error')
    at = -1
    for s in expected:
        need(lines.count(s) == 1 and lines.index(s) > at, f'missing, repeated or out of order: {s}')
        at = lines.index(s)


def stage(args, fw, disk, d, n, iso, ha):
    serial = d / f'commit{n}.serial'
    run(TOOLS / 'qemu-halt', '--firmware', fw, '--accel', 'kvm', '--serial', serial,
        '--timeout', '420', '--elf', args.a, '--drive', disk, '--marker', 'halt|PANIC .*',
        '--qemu', '-m', '--qemu', '2048M', iso)
    text = serial.read_text(errors='replace').replace('\r', '')
    need(set(boot['KERNEL_LINE'].findall(text)) == {ha}, 'setup kernel is not A')
    if n == 1:
        expect = ['init ok', 'install ok generation=1', 'verify ok', 'boot PAX 1-1 default, PAX rescue 1-1',
                  f'pax-boot: confirmed PAX 1-1 (sha256 {ha[:16]})']
    else:
        expect = ['upgrade ok generation=2', 'verify ok',
                  'boot PAX 2-1 default (trial), PAX 1-1 previous, PAX rescue 1-1']
    receipts(text, [MOUNT, *expect, 'PAX: init /bin/pxg ended with status 0; nothing left to run', 'halt'])


def check_root(disk, d, n, manifest, kernel, ha, rescue, menu):
    root = d / 'root.img'
    with disk.open('rb') as src, root.open('wb') as dst:
        src.seek(boot['ROOT_START'])
        for _ in range(ROOT_BYTES >> 20):
            dst.write(src.read(1 << 20))
    need(root.stat().st_size == ROOT_BYTES, 'short partition')
    run('e2fsck', '-fn', root)

    def read(rel):
        return run('debugfs', '-R', f'cat /{rel}', root)

    base = f'var/lib/paxage/generations/{n}'
    db = read(base + '/db.pxg')
    pointer = read('var/lib/paxage/current')
    need(pointer == (f'current {{ schema: 1, features: [], generation: {n}, database: "{sha(db)}", '
                     f'transaction: "t{n}" }}\n').encode(), 'current does not commit this database')
    owned = (f'installed {{ name: "pax-kernel", version: "{n}-1", arch: "x86_64", slot: "default", '
             f'reason: "explicit", manifest: "{sha(manifest)}" }}')
    need(f'packages: [{owned}]' in db.decode() and b'ownership: "privileged"' in db, 'wrong installed package')
    need(read(f'{base}/manifests/{sha(manifest)}') == manifest, 'installed manifest differs from signed target')
    need(read(f'usr/lib/pax/kernel/{n}-1/pax') == kernel, 'installed kernel differs from build')
    state = read('var/lib/pax-boot/state')
    write(d / f'state{n}.txt', state)
    write(d / f'current{n}.txt', pointer)
    write(d / f'db{n}.txt', db)
    path = '/boot/pax' if n == 1 else '/boot/pax-2-1'
    trial = '-' if n == 1 else sha(kernel)
    for line in (f'generation {n}', f'default {n}-1 {sha(kernel)} {path}', f'confirmed {ha}', f'trial {trial}',
                 f'rescue 1-1 {sha(rescue)} {ARCHIVE}', f'conf {sha(menu)}', 'pending -'):
        need(state.decode().splitlines().count(line) == 1, 'missing receipt ' + line)
    if n == 2:
        need(f'previous 1-1 {ha} /boot/pax' in state.decode().splitlines(), 'lost confirmed kernel')
        need(read('var/lib/pax-boot/attempts') == b'00000000', 'trial counter not fresh')
    print(f'EVIDENCE {d.name} generation={n} db={sha(db)} manifest={sha(manifest)} kernel={sha(kernel)} '
          f'archive={sha(rescue)} menu={sha(menu)}', flush=True)


def inspect(disk, d, n, uuid, manifest, a, b, rescue, *, extra=''):
    esp = boot['Esp'](disk)
    try:
        menu = esp.read('/boot/limine/limine.conf')
        write(d / f'menu{n}.txt', menu)
        need(esp.read('/boot/pax') == a and esp.read(ARCHIVE) == rescue, 'A or archive changed')
        need(esp.free() * esp.cb >= 8 << 20, 'reserve lost')
        if n == 2:
            need(esp.read('/boot/pax-2-1') == b, 'candidate bytes')
        text = menu.decode()
        entries = boot['limine_entries'](text)
        base = f'quiet root=PARTUUID={uuid} rootfstype=ext3 rw{extra} pax.kernel='
        old = ('PAX 1-1' + (' (previous kernel)' if n == 2 else ''), 'boot():/boot/pax', base + sha(a)[:16])
        new = ('PAX 2-1', 'boot():/boot/pax-2-1', base + sha(b)[:16] + ' pax.trial=3')
        need(entries[:-1] == ([old] if n == 1 else [new, old]), f'wrong kernel menu {entries!r}')
        r = boot['entry_fields'](text, 'PAX rescue')
        need(entries[-1][0] == 'PAX rescue 1-1' and r['module_path'] == 'boot():' + ARCHIVE, 'archive entry')
        path = boot['esp_path'](r['path'])
        choices = {'/boot/pax': sha(a)}
        if n == 2:
            choices['/boot/pax-2-1'] = sha(b)
        selected = choices[path]
        need(r['cmdline'] == f'pax.rescue pax.kernel={selected[:16]}', 'wrong rescue flags or kernel ID')
    finally:
        esp.f.close()
    check_root(disk, d, n, manifest, a if n == 1 else b, sha(a), rescue, menu)
    return selected


def rescue_boot(d, disk, fw):
    machine = boot['Machine'](d, fw, disk)
    try:
        need(machine.wait('PAX rescue 1-1', 120), 'no rescue choice on the serial port')
        for key in ('down', 'down', 'ret'):
            machine.hmp('sendkey ' + key)
        need(machine.wait(r'^halt$', 240), 'rescue did not finish')
    finally:
        machine.quit()
    return machine.text()


def archive_identity(text, selected):
    receipts(text, [BANNER, 'nothing of a disk is mounted', 'exit halts the machine.', CLIENT,
                    'PAX: init /bin/pax-rescue ended with status 0; nothing left to run', 'halt'])
    mounts = [s.split() for s in text.splitlines() if s.startswith('mount: ')]
    need(mounts and all(len(m) >= 4 and m[3] not in ('ext2', 'ext3', 'ext4') for m in mounts), 'disk mount')
    kernels = set(boot['KERNEL_LINE'].findall(text))
    need(kernels == {selected}, 'booted kernel disagrees with rescue entry')
    return selected


def verdict(fw, a, b, observed):
    need(a != b and observed in (a, b), 'kernel identity ambiguous')
    print(f'EVIDENCE {fw} A={a} B={b} selected-and-booted={observed}', flush=True)
    if observed != a:
        print(f'FAIL K-RESCUE-A-{fw}', flush=True)
        return False
    print(f'PASS K-RESCUE-A-{fw}', flush=True)
    return True


def leg(args, fw, inputs, a, b, rescue):
    d = args.work / fw
    d.mkdir()
    disk = d / 'disk.img'
    efi, bios = [(args.limine / p).read_bytes() for p in ('BOOTX64.EFI', 'limine-bios.sys')]
    uuid = boot['make_disk'](d, disk, f'kernel-rescue-{fw}', a, efi, bios, root_mib=ROOT_BYTES >> 20)
    run(args.limine / 'limine', 'bios-install', disk, '3')
    tree = d / 'tree'
    write(tree / 'usr/lib/limine/BOOTX64.EFI', efi)
    write(tree / 'usr/lib/limine/limine-bios.sys', bios)
    write(tree / 'usr/lib/pax-rescue/1-1/pax-rescue.cpio', rescue)
    run(args.bin / 'paxext2', '--from', tree, '--label', 'pax-root', '--seed', f'rescue-{fw}',
        '--journal', '1024', '--offset', boot['ROOT_START'], ROOT_BYTES, disk)
    for n, (iso, manifest) in enumerate(inputs, 1):
        stage(args, fw, disk, d, n, iso, sha(a))
        selected = inspect(disk, d, n, uuid, manifest, a, b, rescue)
    print(f'PASS K-COMMIT-{fw}', flush=True)
    seen = archive_identity(rescue_boot(d, disk, fw), selected)
    print(f'PASS K-ARCHIVE-{fw}', flush=True)
    return verdict(fw, sha(a), sha(b), seen)


def selftest():
    a, b = 'a' * 64, 'b' * 64
    text = (f'kernel: abc sha256 {b}, 414 bytes\nPAX rescue 1-1: / is this archive, in memory\n'
            'nothing of a disk is mounted\nmount: proc /proc proc rw 0 0\nexit halts the machine.\n'
            'paxage 0.3.0 (pxg; format v1, file trust, pack and stage, linux transactions)\n'
            'PAX: init /bin/pax-rescue ended with status 0; nothing left to run\nhalt\n')
    for bad in (text.replace('proc rw', 'ext3 rw'), text.replace(b, a), text.replace('0.3.0', '0.2.1'),
                text.replace('halt\n', ''), text.replace('mounted\n', 'mounted\nnothing of a disk is mounted\n')):
        try:
            archive_identity(bad, b)
        except ValueError:
            continue
        raise ValueError('accepted invalid rescue witness')
    need(verdict('control', a, b, archive_identity(text.replace(b, a), a)), 'control')
    return int(not verdict('plant', a, b, archive_identity(text, b)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('work', 'limine', 'bin', 'a', 'b', 'fixtures'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--selftest', action='store_true')
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    args.work.mkdir()
    a, b = args.a.read_bytes(), args.b.read_bytes()
    need(a != b and a.startswith(b'\x7fELF') and b.startswith(b'\x7fELF'), 'need two distinct kernels')
    write(args.work / 'fstab', b'/dev/vda2 /mnt/target ext3 defaults 0 2\n')
    release = write(args.work / 'release', b'PAX rescue 1-1\nScripted test archive\n')
    rescue = archive(args.work, 'rescue', ['/bin/pax-rescue banner', '/bin/pxg version'],
                     [args.bin / p for p in ('pax-rescue', 'paxgpt', 'pxg')],
                     [f'/etc/pax-rescue-release={release}:644']).read_bytes()
    inputs = [prepare(args, n) for n in (1, 2)]
    failed = False
    for fw in FIRMWARE:
        try:
            if not leg(args, fw, inputs, a, b, rescue):
                failed = True
        except Exception as exc:
            print(f'ERROR K-SETUP-{fw} {exc!r}', flush=True)
            failed = True
    return int(failed)


if __name__ == '__main__':
    # pax-boot.py uses argv[3] as the disk-tool directory when loaded.
    boot = runpy.run_path(str(HERE / 'pax-boot.py'))
    sys.exit(main())
