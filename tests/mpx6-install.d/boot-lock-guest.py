#!/usr/bin/env python3
"""The shipped pax-boot on two installed disks in a PAX guest (tests/mpx6-install --only boot-lock-guest).

    boot-lock-guest.py PAX_BOOT WORK DISKTOOLS STICK [--fs ext3,ext4] [--firmware bios,uefi]
                       [--session installed,rescue] [--accel kvm]

PAX_BOOT is tools/mkpaxboot's program with pax-boot-rows beside it, which only prepares the disks here. DISKTOOLS has
paxgpt, paxfat and paxext2. STICK is a PAX live stick's image: its kernel boots the guest. In the `installed` session
`/` is the first disk and the second is mounted beside it; in `rescue`, `/` is memory and both are mounted. Both disks
have the update lock. The first is in step; the second has a newer kernel package, so its boot files must be written.
"""
from pathlib import Path
import argparse
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'target-lock.d'))
import cases  # noqa: E402
import guest  # noqa: E402

UNCHECKED = 'pax-boot: not checked against a running update; only root gets a checked answer'
DAMAGED = 'pax-boot: updates are refused: recovery-needed: /etc/pax-install/package-state is damaged'
ROOT_MIB = 192
failed = 0


def say(name, ok, why=''):
    global failed
    failed += not ok
    print(f'{"PASS" if ok else "FAIL"} {name}{"" if ok else ": " + why}', flush=True)


def volume(pb, disk, root, img, fs, seed):
    """The root's files into the disk's second partition, by PAX's own formatter."""
    start = 514 * pb['MIB'] if fs == 'ext4' else pb['ROOT_START']
    profile = ['--ext4-root'] if fs == 'ext4' else ['--journal', '1024']
    pb['must']([pb['DISKTOOLS'] / 'paxext2', '--from', root, '--label', 'pax-root', '--seed', seed, *profile,
                '--offset', start, ROOT_MIB * pb['MIB'], img])


def installed(pb, name, fs, kernel, newer):
    """A disk as an install and its first sync leave it, marked; with `newer`, a later kernel package not synced."""
    c = pb['Case'](name, k1=kernel, profile=fs)
    c.d.joinpath('disk.img').unlink()
    c.uuid = pb['make_disk'](c.d, c.img, name, kernel, c.efi, c.bios, root_mib=ROOT_MIB, profile=fs)
    c.cmdline.write_text(f'quiet root=PARTUUID={c.uuid} rootfstype={fs} rw\n')
    for verb in ('sync', 'confirm'):
        r = c.action(verb)
        if r[0]:
            raise RuntimeError(f'{name}: {verb}: {r}')
    if newer:
        c.k['2-1'] = pb['blob']('kernel 2-1', 6 << 20)
        c.commit('2-1')
    root, n = c.root.path, c.root.generation
    cases.put(root / f'var/lib/paxage/generations/{n}/db.pxg', cases.database(n), 0o644)
    cases.put(root / 'var/lib/paxage/current', cases.current(n, cases.database(n)), 0o644)
    cases.sound(root)
    text = cases.MARKER.replace(cases.UUID.encode(), c.uuid.encode())
    cases.put(root / 'var/lib/pax-update/target', text, 0o600)
    cases.put(root / 'etc/pax-install/target-lock', text, 0o644)
    for d in ('dev', 'proc', 'sys', 'tmp', 'run', 'mnt', 'bin'):
        (root / d).mkdir(exist_ok=True)
    (root / 'tmp').chmod(0o1777)
    return c


def programs(pb, root, session, fs, work):
    for name, src in (('pax-boot', pb['SHIPPED']), ('paxfat', pb['DISKTOOLS'] / 'paxfat'),
                      ('paxgpt', pb['DISKTOOLS'] / 'paxgpt')):
        shutil.copyfile(src, root / 'bin' / name)
        (root / 'bin' / name).chmod(0o755)
    shutil.copyfile(work / 'guest', root / 'guest')
    (root / 'guest').chmod(0o755)
    (root / 'rows').write_text(f'{"/" if session == "installed" else "/mnt/a"} {fs}\n')
    (root / 'etc/pax-run').write_text('/guest\n')


def judge(tag, text, a, b, k1, sha):
    said, ended = {}, {}
    for line in text.splitlines():
        if m := re.match(r'SAID ([a-z-]+): (.*)', line):
            said.setdefault(m[1], []).append(m[2])
        elif m := re.match(r'EXIT ([a-z-]+): (\d+)$', line):
            ended[m[1]] = int(m[2])
    rescue = tag.startswith('rescue')
    nested = 'target-disk-unproven: root-not-mount-point'

    def row(name, code, *words, absent=()):
        got = '\n'.join(said.get(name, []))
        say(f'BG {tag} {name}', ended.get(name) == code and all(w in got for w in words) and
            not any(w in got for w in absent), f'exit {ended.get(name)}, wanted {code} with {words}: {got[-400:]!r}')
    settled = 'settled no: the running kernel' if rescue else 'settled yes'
    row('status', 0, 'in step', 'default PAX 1-1', '' if rescue else settled, absent=(UNCHECKED, 'refused'))
    row('status-user', 0, UNCHECKED, 'default PAX 1-1', absent=('settled', 'sudo'))
    row('sync-user', 1, 'not root', absent=('target-lock',))
    row('in-step', 0, 'in step')
    row('other-disk', 1, 'target-disk-mismatch')
    row('nested', 1, nested)
    say(f'BG {tag} only-the-lock-held', 'HELD lock 0 directory 0' in text, 'the holder did not hold the lock alone')
    for name in ('held-sync', 'held-boot', 'held-status'):
        row(name, 7, 'locked: another program holds the update lock')
    row('held-other', 0, 'in step')
    say(f'BG {tag} shared', 'SHARED lock 0' in text, 'the shared lock was not taken')
    row('shared-status', 0, 'default PAX 1-1')
    row('shared-sync', 7, 'locked: another program holds the update lock')
    row('damaged-sync', 1, 'recovery-needed', 'package-state is damaged')
    row('damaged-status', 1, DAMAGED, 'default PAX 1-1')
    row('damaged-status-user', 1, UNCHECKED, DAMAGED, absent=('sudo',))
    say(f'BG {tag} orphan-stopped', bool(re.search(r'^ORPHAN paxfat (copy|replace|remove) state [Tt]$', text, re.M)),
        'no real paxfat was stopped at its work: ' + ' '.join(re.findall(r'^ORPHAN .*$', text, re.M)))
    say(f'BG {tag} orphan-holds-alone', 'ORPHAN lock 1 directory 0' in text, 'the lock was free or the directory held')
    row('orphan-next', 7, 'locked: another program holds the update lock')
    say(f'BG {tag} orphan-lets-go', 'ORPHAN then 0' in text, 'the lock stayed held')
    row('orphan-after', 0, 'boot PAX 2-1 default (trial), PAX 1-1 previous')
    row('last-status', 0, 'in step', 'default PAX 2-1', 'trial PAX 2-1')
    trouble = re.findall(r'^TROUBLE .*$', text, re.M)
    say(f'BG {tag} whole-run', 'ROWS end' in text and not trouble and 'PANIC' not in text, f'{trouble}')


def main():
    p = argparse.ArgumentParser()
    for name in ('pax_boot', 'work', 'disktools', 'stick'):
        p.add_argument(name, type=Path)
    p.add_argument('--fs', default='ext3,ext4')
    p.add_argument('--firmware', default='bios,uefi')
    p.add_argument('--session', default='installed,rescue')
    p.add_argument('--accel', default='kvm')
    p.add_argument('--cpus', default='4')
    p.add_argument('--limit', default=600, type=int, help='seconds a guest may take')
    o = p.parse_args()
    o.pax_boot, o.work, o.disktools, o.stick = (x.resolve() for x in (o.pax_boot, o.work, o.disktools, o.stick))
    work = o.work
    work.mkdir(parents=True, exist_ok=True)
    guest.run('cc', '-static', '-no-pie', '-Wall', '-Wextra', '-Werror', '-O1', HERE / 'boot-lock-guest.c', '-o',
              work / 'guest')
    sys.argv = ['pax-boot.py', str(o.pax_boot), str(work / 'cases'), str(o.disktools)]
    pb = runpy.run_path(str(HERE / 'pax-boot.py'))
    kernel_file = work / 'kernel'
    subprocess.run(['mcopy', '-n', '-i', f'{o.stick}@@2097152', '::/boot/pax', str(kernel_file)], check=True,
                   timeout=120)
    k1 = kernel_file.read_bytes()
    word = f'pax.kernel={pb["sha"](k1)[:16]}'
    for fs in o.fs.split(','):
        a = installed(pb, f'BG-a-{fs}', fs, k1, False)
        b = installed(pb, f'BG-b-{fs}', fs, pb['blob']('k', 1 << 20), True)
        for session in o.session.split(','):
            stick = work / 'stick.img'
            shutil.copyfile(o.stick, stick)
            fat = f'{stick}@@2097152'
            entry = f'root=/dev/vda2 rootfstype={fs} rw quiet init=/guest {word}'
            module = ''
            root = a.root.path
            nested = root / 'nested'
            shutil.rmtree(nested, ignore_errors=True)
            shutil.copytree(root, nested, ignore=shutil.ignore_patterns('nested', 'bin', 'usr', 'guest'))
            if session == 'installed':
                programs(pb, root, session, fs, work)
            else:
                memory = work / 'memory'
                shutil.rmtree(memory, ignore_errors=True)
                for d in ('bin', 'etc'):
                    (memory / d).mkdir(parents=True)
                programs(pb, memory, session, fs, work)
                args = [f'/{p.relative_to(memory)}={p}' for p in sorted(memory.rglob('*')) if p.is_file()]
                guest.run(sys.executable, '-I', '-B', HERE.parents[1] / 'tools/mkinitramfs', work / 'rows.cpio',
                          '/dev/', '/proc/', '/sys/', '/tmp/:1777', '/mnt/', *args)
                guest.run('mdel', '-i', fat, '::/boot/initramfs.cpio')
                guest.run('mcopy', '-i', fat, work / 'rows.cpio', '::/boot/rows.cpio')
                entry, module = f'quiet {word}', '    module_path: boot():/boot/rows.cpio\n'
            conf = work / 'limine.conf'
            conf.write_text(f'timeout: 0\n\n/Rows\n    protocol: limine\n    path: boot():/boot/pax\n{module}'
                            f'    cmdline: {entry}\n')
            guest.run('mcopy', '-o', '-i', fat, conf, '::/boot/limine/limine.conf')
            for fw in o.firmware.split(','):
                tag, disks = f'{session}-{fs}-{fw}', []
                for c in (a, b):
                    img = work / f'{c.d.name}.img'
                    shutil.copyfile(c.img, img)
                    volume(pb, c, c.root.path, img, fs, c.d.name)
                    disks.append(img)
                before = pb['sha'](disks[0].read_bytes()[:pb['ROOT_START']])
                text, late = guest.boot(o, work, stick, disks, fw, work / f'{tag}.serial')
                judge(tag, text, a, b, k1, pb['sha'])
                say(f'BG {tag} ended', not late, 'the guest did not end')
                say(f'BG {tag} first-disk-untouched', pb['sha'](disks[0].read_bytes()[:pb['ROOT_START']]) == before,
                    'something was written before the first disk\'s root partition')
                b.img = disks[1]
                why = pb['check_entries'](b, [('PAX 2-1', '/boot/pax-2-1', b.k['2-1']),
                                              ('PAX 1-1 (previous kernel)', '/boot/pax', b.k['1-1'])])
                say(f'BG {tag} second-disk-written', not why, why)
                b.img = b.d / 'disk.img'
                for img in disks:
                    img.unlink()
    print(f'boot-lock guest rows: {failed} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
