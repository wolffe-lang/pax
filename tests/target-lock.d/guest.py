#!/usr/bin/env python3
"""The target lock on real mounts: a PAX guest with six installed-shaped disks (Linux, KVM or TCG).
Four are virtio, which is all the kernel brings up, and two are SATA beside the stick: sdb and sdc.

    guest.py PROBE PAXEXT2 STICK WORK [--fs ext3,ext4] [--firmware bios,uefi] [--cpus 4] [--accel kvm]

PROBE is tools/mktargetlock's static program, PAXEXT2 tools/mkdisktools', STICK a PAX live stick's image (its kernel
and Limine boot the guest; only a copy's boot menu is changed). Needs cc, mtools and qemu-system-x86_64, and OVMF for
uefi. guest.c is the guest's first program. The expected answers are below.
"""
from pathlib import Path
import argparse
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I leaves the script's own directory out
import cases  # noqa: E402

START, SIZE = 8192, 262144  # sectors: the root partition, 128 MiB
DISK = START + SIZE + 2048
A, B = cases.UUID, cases.OTHER
C, D, E, F = (f'{x * 8}-1234-4321-abcd-0123456789ab' for x in 'cdef')

WANT = {
    'running-root': f'proven vda2 vda {START} {SIZE} {A}',
    'running-admit': 'admitted complete vda2 vda',
    'mounted-root': f'proven vdb2 vdb {START} {SIZE} {B}',
    'mounted-admit': 'admitted complete vdb2 vdb',
    'copied-tree': 'refused 1 target-lock-foreign',
    'unmarked': 'admitted absent vdd2 vdd',
    'damaged-second-table': 'refused 1 target-disk-unproven',
    'enlarged-disk': 'admitted complete sdc2 sdc',
    'nested-state': 'complete',
    'nested-root': 'refused root-not-mount-point',
    'nested-admit': 'refused 1 target-disk-unproven',
    'inner-directory': 'refused root-not-mount-point',
    'held': '0',
    'nested-admit-while-held': 'refused 1 target-disk-unproven',
    'running-while-held': 'refused 7 locked',
    'other-disk-while-held': 'admitted complete vdb2 vdb',
    'running-after': 'admitted complete vda2 vda',
    'proof-again': 'same true other disk-node',
    'memory-root': 'refused mount-type',
    'covered-lock': 'malformed',
    'uncovered-lock': 'complete',
    'table-bytes': '4096',
    'cut-table': 'refused mount-table-cut',
    'whole-table-again': f'proven vda2 vda {START} {SIZE} {A}',
    'full-table-bytes': '4096 whole',
    'full-table': 'refused mount-table-cut',
    'root-inode': '2',
}


def run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True, stdin=subprocess.DEVNULL, timeout=300)


def marker(uuid):
    return f'pax-target-lock 1\npartuuid {uuid}\n'.encode()


def tree(path, uuid):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)
    if uuid:
        cases.sound(path)
        for p in ('var/lib/pax-update/target', 'etc/pax-install/target-lock'):
            cases.put(path / p, marker(uuid), 0o600 if p.startswith('var') else 0o644)
    else:
        cases.parents(path)
    return path


def disk(path, root, uuid, fs, paxext2, extra=0, break_second=False):
    """An installed-shaped disk: the table made here, the root written by PAX's own formatter."""
    array = cases.entries(root=uuid, first=START, last=START + SIZE - 1, esp=(4096, START - 1))
    sectors = DISK + extra
    head = cases.table(array, disk=DISK)
    if break_second:
        head[-cases.SECTOR + 40] ^= 1
    with open(path, 'wb') as f:
        f.write(head[:START * 512])
        f.seek((DISK - 33) * 512)
        f.write(head[-33 * 512:])
        f.truncate(sectors * 512)
    profile = ['--ext4-root'] if fs == 'ext4' else ['--journal', '4096']
    run(paxext2, '--from', root, '--label', 'pax-root', '--offset', START * 512, *profile, SIZE * 512, path)
    if path.stat().st_size != sectors * 512:
        raise SystemExit(f'guest.py: the formatter changed the size of {path}')


def firmware():
    for s in ('_4M', ''):
        pair = [Path(f'/usr/share/OVMF/OVMF_{x}{s}.fd') for x in ('CODE', 'VARS')]
        if all(p.is_file() for p in pair):
            return pair
    raise SystemExit('guest.py: no OVMF')


def boot(o, work, stick, disks, fw, log):
    cmd = ['qemu-system-x86_64', '-machine', 'q35', '-accel', o.accel, '-m', '512M', '-smp', o.cpus, '-no-reboot',
           '-display', 'none', '-nic', 'none', '-monitor', 'none', '-serial', f'file:{log}',
           '-device', 'ahci,id=ahci', '-drive', f'file={stick},if=none,id=stick,format=raw,snapshot=on',
           '-device', 'ide-hd,bus=ahci.0,drive=stick,bootindex=0']
    if o.accel == 'kvm':
        cmd += ['-cpu', 'host']
    for i, d in enumerate(disks):
        device = 'virtio-blk-pci' if i < 4 else f'ide-hd,bus=ahci.{i - 3}'
        if getattr(o, 'sata', None):  # a caller whose disks need a model and a serial
            device = f'ide-hd,bus=ahci.{i + 1},model={o.sata[i][0]},serial={o.sata[i][1]}'
        cmd += ['-drive', f'file={d},if=none,id=d{i},format=raw', '-device', f'{device},drive=d{i}']
    if fw == 'uefi':
        code, plain = firmware()
        shutil.copyfile(plain, work / 'vars.fd')
        cmd += ['-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={code}',
                '-drive', f'if=pflash,format=raw,unit=1,file={work / "vars.fd"}']
    log.unlink(missing_ok=True)
    limit = time.monotonic() + (getattr(o, 'limit', 180) if o.accel == 'kvm' else 1800)
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL) as q:
        while q.poll() is None and time.monotonic() < limit:
            time.sleep(0.2)
        late = q.poll() is None
        if late:
            q.kill()
    return log.read_text(errors='replace').replace('\r', ''), late


def main():
    p = argparse.ArgumentParser()
    for name in ('probe', 'paxext2', 'stick', 'work'):
        p.add_argument(name, type=Path)
    p.add_argument('--fs', default='ext3,ext4')
    p.add_argument('--firmware', default='bios,uefi')
    p.add_argument('--cpus', default='4')
    p.add_argument('--accel', default='kvm')
    o = p.parse_args()
    work = o.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    run('cc', '-static', '-no-pie', '-Wall', '-Wextra', '-Werror', '-O1', Path(__file__).with_name('guest.c'),
        '-o', work / 'guest')
    stick = work / 'stick.img'
    shutil.copyfile(o.stick, stick)
    failed = 0
    for fs in o.fs.split(','):
        (work / 'limine.conf').write_text(
            'timeout: 0\n\n/Rows\n    protocol: limine\n    path: boot():/boot/pax\n'
            f'    cmdline: root=/dev/vda2 rootfstype={fs} rw init=/guest\n')
        run('mcopy', '-o', '-i', f'{stick}@@2097152', work / 'limine.conf', '::/boot/limine/limine.conf')
        first = tree(work / 'tree-a', A)
        for d in ('dev', 'proc', 'sys', 'tmp', 'run', 'mnt'):
            (first / d).mkdir()
        shutil.copyfile(work / 'guest', first / 'guest')
        shutil.copyfile(o.probe, first / 'probe')
        for x in ('guest', 'probe'):
            (first / x).chmod(0o755)
        (first / 'fs').write_text(fs + '\n')
        (first / 'etc/pax-run').write_text('/guest\n')
        (first / 'etc/fstab').write_text(f'/dev/vda2 / {fs} defaults 0 1\n')
        (first / 'nested').mkdir()
        cases.sound(first / 'nested')
        for fw in o.firmware.split(','):
            tag, disks = f'{fs}-{fw}', []
            for n, (root, uuid, more) in enumerate((
                    (first, A, {}), (tree(work / 'tree-b', B), B, {}), (tree(work / 'tree-c', A), C, {}),
                    (tree(work / 'tree-d', None), D, {}), (tree(work / 'tree-e', E), E, {'break_second': True}),
                    (tree(work / 'tree-f', F), F, {'extra': 65536}))):
                disks.append(work / f'disk-{n}.img')
                disk(disks[-1], root, uuid, fs, o.paxext2, **more)
            text, late = boot(o, work, stick, disks, fw, work / f'{tag}.serial')
            got = dict(m.groups() for m in re.finditer(r'^GUEST ([a-z-]+): (.*)$', text, re.M))
            for name, want in WANT.items():
                ok = got.get(name) == want
                failed += not ok
                print(f'{"PASS" if ok else "FAIL"} TL-guest {tag} {name}' +
                      ('' if ok else f': wanted {want!r}, got {got.get(name)!r}'), flush=True)
            other = [x for x in text.splitlines() if x.startswith('GUEST ') and ': errno' in x]
            whole = 'GUEST end' in text and not late and not other and 'PANIC' not in text
            failed += not whole
            print(f'{"PASS" if whole else "FAIL"} TL-guest {tag} whole-run' +
                  ('' if whole else f': {other} late={late}'), flush=True)
            for d in disks:
                d.unlink()
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
