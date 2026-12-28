#!/usr/bin/env python3
"""The shipped pax-upgrade and pax-install on two installed disks in a PAX guest (--only upgrade-lock-guest).

    upgrade-lock-guest.py BIN WORK DISKTOOLS STICK PROBE [--fs ext3,ext4] [--firmware bios,uefi]
                          [--session installed,rescue] [--accel kvm]

BIN holds the shipped pax-upgrade and pax-install (tools/mkinstall). DISKTOOLS has paxgpt, paxfat and paxext2. STICK is
a PAX live stick's image: its kernel boots the guest. PROBE is tools/mktargetlock's program, for enrollment, which no
shipped program does. Both disks are SATA ones with a model and a serial, as `arm` needs, and hold what an image install
leaves; a newer image's archive is received on each. In the `installed` session `/` is the first disk and the second is
mounted at /mnt/b. In `rescue`, `/` is memory, the first disk is at /mnt/target as a staged boot has it, and the second
has no lock yet. A whole upgrade is not run here: `apply`'s pax-install stops, by name, at an install without a
manifest, which it can only reach after it took over the lock. Whole upgrades are upgrade.py's and ssh-upgrade.py's.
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

ROOT_MIB = 192
LOCK = 'var/lib/pax-update/lock'
UPDATE_LOCK = 'locked: another program holds the update lock'
UNCHECKED = 'pax-upgrade: not checked against a running update; only root gets a checked answer'
DAMAGED = 'updates are refused: recovery-needed: /etc/pax-install/package-state is damaged'
NEW = 'kernel ' + 'c' * 40 + ' new\nsource-date-epoch 2000 -\n'
NO_MANIFEST = 'has no manifest and matches no baseline'
failed = 0


def say(name, ok, why=''):
    global failed
    failed += not ok
    print(f'{"PASS" if ok else "FAIL"} {name}{"" if ok else ": " + why}', flush=True)


def installed(pb, pu, d, name, fs, kernel, marked, packages=False):
    """A disk as an image install leaves it, with a newer image received by root and, with `packages`, the package
    tool's state at rest: (image, tree, PARTUUID)."""
    root, img = d / f'{name}-root', d / f'{name}.img'
    for p in ('etc/pax-install', 'var/lib', 'var/log', 'root/.pax-upgrade', 'dev', 'proc', 'sys', 'tmp', 'mnt', 'bin'):
        (root / p).mkdir(parents=True)
    for p in (root, *root.rglob('*')):
        p.chmod(0o755)
    (root / 'tmp').chmod(0o1777)
    work = d / f'{name}-work'
    work.mkdir()
    uuid = pb['make_disk'](work, img, f'px284-{name}', kernel, pb['blob']('efi', 65536), pb['blob']('bios', 65536),
                           root_mib=ROOT_MIB, profile=fs)
    (root / 'etc/fstab').write_text(f'PARTUUID={uuid} / {fs} rw 0 1\n')
    (root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/pelt\n')
    (root / 'etc/group').write_text('root:x:0:\n')
    (root / 'etc/pax-release').write_text('kernel ' + 'a' * 40 + ' old\nsource-date-epoch 1000 -\n')
    archive = pu['newc']({'boot': None, 'boot/pax': pb['blob']('new kernel', 400000), 'etc': None,
                          'etc/pax-release': NEW.encode(), 'usr/share/pax-upgrade/entry':
                          (HERE.parents[1] / 'user/install/pax-upgrade/entry').read_bytes()})
    (root / 'root/.pax-upgrade/received').write_bytes(archive)
    (root / 'root/.pax-upgrade/received.sha256').write_text(f'{pb["sha"](archive)} {len(archive)}\n')
    if marked:
        cases.sound(root)
        text = cases.MARKER.replace(cases.UUID.encode(), uuid.encode())
        cases.put(root / 'var/lib/pax-update/target', text, 0o600)
        cases.put(root / 'etc/pax-install/target-lock', text, 0o644)
    if packages:
        state = root / 'var/lib/paxage'
        for p in ('', 'generations', 'generations/3', 'transactions'):
            (state / p).mkdir()
            (state / p).chmod(0o755)
        cases.put(state / 'generations/3/db.pxg', cases.database(3), 0o644)
        cases.put(state / 'current', cases.current(3, cases.database(3)), 0o644)
    return img, root, uuid


def script(session, fs, uuids):
    up, install = '/bin/pax-upgrade', '/bin/pax-install'
    if session == 'installed':
        a, b = '', '/mnt/b'
        other = f'0 {b}/root {up} --root {b}'
        lines = [f'mount /dev/sdc2 {b} {fs}', f'release at-once /{LOCK} 5000', f'ask status 0 /root {up} status',
                 f'ask status-user 1000 /root {up} status',
                 f'ask arm-user 1000 /root {up} arm', f'hold /{LOCK} exclusive', 'try only-the-lock /',
                 *(f'ask held-{v} 0 /root {up} {v}' for v in ('arm', 'disarm', 'clean', 'boot', 'status')),
                 f'ask held-other-disk {other} status', 'drop', f'hold {b}/{LOCK} exclusive',
                 f'ask other-held {other} arm',
                 'drop', f'ask wrong-disk 0 {b}/root {up} --root {b} --disk /dev/sdb arm',
                 'empty /etc/pax-install/package-state', f'ask damaged-arm 0 /root {up} arm',
                 f'ask damaged-status 0 /root {up} status', f'ask damaged-status-user 1000 /root {up} status',
                 'remove /etc/pax-install/package-state', f'sample arm /{LOCK} 0 /root {up} arm',
                 f'ask armed-status 0 /root {up} status', f'sample boot /{LOCK} 0 /root {up} boot',
                 f'ask other-arm {other} arm',
                 f'ask enroll-running 0 / /bin/probe enroll-target {b} yes', f'umount {b}']
    else:
        a, b = '/mnt/target', '/mnt/b'
        lock = f'{a}/{LOCK}'
        first = f'0 {a}/root {up} --root {a}'
        record = f'{a}/var/lib/pax-upgrade/armed'
        lines = [f'ask not-mounted 0 / {install} --upgrade', f'mount /dev/sdb2 {a} {fs}', f'mount /dev/sdc2 {b} {fs}',
                 f'ask arm {first} arm',
                 f'hold {lock} exclusive', f'try only-the-lock {a}', f'ask held-apply 0 / {up} apply',
                 f'ask held-install 0 / {install} --upgrade',
                 'drop', f'ask given-nothing 0 / {install} --upgrade --armed {record} --held-lock',
                 f'ask held-lock-alone 0 / {install} --upgrade --held-lock',
                 f'orphan stopped /pax-install 0 / {up} apply', f'try orphan-lock {lock}', f'try orphan-directory {a}',
                 f'ask orphan-next {first} disarm', f'go orphan {lock}', f'ask again {first} arm',
                 f'sample apply {lock} 0 / {up} apply',
                 f'ask nothing-armed {first} disarm', f'ask rearm {first} arm',
                 f'empty {a}/etc/pax-install/package-state', f'ask damaged-install 0 / {install} --upgrade',
                 f'empty {a}/etc/pax-install/upgrading', f'ask damaged-resume 0 / {install} --upgrade --armed {record}',
                 f'empty {a}/var/lib/paxage/transactions/t9',
                 f'ask begun-damaged-resume 0 / {install} --upgrade --armed {record}',
                 f'remove {a}/etc/pax-install/package-state',
                 f'ask begun-resume 0 / {install} --upgrade --armed {record}',
                 f'remove {a}/var/lib/paxage/transactions/t9', f'remove {a}/var/lib/paxage/current',
                 f'empty {a}/var/lib/paxage/current',
                 f'ask bad-records-resume 0 / {install} --upgrade --armed {record}',
                 f'remove {a}/etc/pax-install/upgrading',
                 f'ask bad-records-install 0 / {install} --upgrade --armed {record}',
                 f'ask bad-records-status {first} status',
                 f'ask bad-records-status-user 1000 / {up} --root {a} status',
                 f'ask disarm-again {first} disarm',
                 f'ask unmarked-arm 0 {b}/root {up} --root {b} arm',
                 f'ask unmarked-disarm 0 {b}/root {up} --root {b} disarm',
                 f'ask enroll-elsewhere 0 / /bin/probe enroll-target {b} yes', f'umount {b}', f'umount {a}',
                 f'mount /dev/sdc2 {a} {fs}', f'ask enroll-user 1000 / /bin/probe enroll-target {a} yes',
                 f'ask enroll-not-asked 0 / /bin/probe enroll-target {a}',
                 f'ask enroll 0 / /bin/probe enroll-target {a} yes', f'ask enrolled 0 / /bin/probe state {a}',
                 f'umount {a}', f'mount /dev/sdc2 {a} {fs}', f'ask enrolled-again 0 / /bin/probe enroll-target {a} yes',
                 f'ask admitted 0 / /bin/probe admit {a} exclusive mounted', f'umount {a}']
    return '\n'.join(lines) + '\n'


def judge(tag, text, session):
    said, out = {}, {}
    for line in text.splitlines():
        if m := re.match(r'SAID ([a-z-]+): (.*)', line):
            said.setdefault(m[1], []).append(m[2])
        elif m := re.match(r'(EXIT|HELD|TRY|GAPS|LATE|ORPHAN|THEN) (\S+): (.*)$', line):
            out[m[1], m[2]] = m[3]

    def row(name, code, *words, absent=()):
        got = '\n'.join(said.get(name, []))
        say(f'UG {tag} {name}', out.get(('EXIT', name)) == str(code) and all(w in got for w in words) and
            not any(w in got for w in absent),
            f'exit {out.get(("EXIT", name))}, wanted {code} with {words}: {got[-400:]!r}')

    def fact(kind, name, want):
        say(f'UG {tag} {name}-{kind.lower()}', out.get((kind, name)) == want, f'{out.get((kind, name))}, wanted {want}')
    if session == 'installed':
        row('status', 0, 'received: ', absent=('not checked', 'refused'))
        row('status-user', 0, UNCHECKED)
        row('arm-user', 1, 'it needs root', absent=('target-lock',))
        # A lock that its holder has closed is free for the next program at once, on another processor too.
        fact('LATE', 'at-once', '0 of 10000')
        fact('TRY', 'only-the-lock', '0')
        for v in ('arm', 'disarm', 'clean', 'boot', 'status'):
            row(f'held-{v}', 7, UPDATE_LOCK)
        row('held-other-disk', 0, 'received: ')
        row('other-held', 7, UPDATE_LOCK)
        row('wrong-disk', 1, 'target-disk-mismatch')
        row('damaged-arm', 1, 'recovery-needed', 'package-state is damaged')
        row('damaged-status', 1, DAMAGED)
        row('damaged-status-user', 1, UNCHECKED, DAMAGED)
        row('arm', 0, 'pax-upgrade: armed: the next boot upgrades /dev/sdb')
        fact('GAPS', 'arm', 'none')
        row('armed-status', 0, ' armed to ')
        row('boot', 0, 'the armed upgrade was not applied')
        fact('GAPS', 'boot', 'none')
        row('other-arm', 0, 'pax-upgrade: armed: the next boot upgrades /dev/sdc')
        row('enroll-running', 0, 'refused 1 target-lock-session')
    else:
        # Nothing is mounted yet: what a person needs to hear is how to allow a disk, not that a lock cannot be read.
        row('not-mounted', 1, 'upgrade refused: no PAX boot stick among the disks', 'To allow a disk',
            absent=('target-',))
        row('arm', 0, 'pax-upgrade: armed: the next boot upgrades /dev/sdb')
        fact('TRY', 'only-the-lock', '0')
        row('held-apply', 7, UPDATE_LOCK)
        row('held-install', 7, UPDATE_LOCK)
        row('given-nothing', 1, 'target-lock-handoff')
        row('held-lock-alone', 2, 'usage')
        fact('ORPHAN', 'stopped', 'T')
        fact('TRY', 'orphan-lock', '1')
        fact('TRY', 'orphan-directory', '0')
        row('orphan-next', 7, UPDATE_LOCK)
        fact('THEN', 'orphan', '0')
        row('again', 1, 'an upgrade is armed already')
        row('apply', 1, NO_MANIFEST, 'before any write', absent=('target-lock', 'locked'))
        fact('GAPS', 'apply', 'none')
        row('nothing-armed', 0, 'nothing is armed')
        row('rearm', 0, 'pax-upgrade: armed: the next boot upgrades /dev/sdb')
        # Damaged package state stops a new upgrade, and never the end of one that was cut.
        row('damaged-install', 1, 'recovery-needed', 'package-state is damaged', absent=('manifest',))
        row('damaged-resume', 1, 'upgrading is unreadable', absent=('recovery-needed',))
        # Package work that was begun is ended first: it would put its old files over the new image's.
        for name in ('begun-damaged-resume', 'begun-resume'):
            row(name, 1, 'recovery-needed', 'pxg rescue --root /mnt/target', absent=('manifest', 'unreadable'))
        row('bad-records-resume', 1, 'upgrading is unreadable', absent=('recovery-needed',))
        row('bad-records-install', 1, 'recovery-needed', 'current-invalid', absent=('manifest',))
        row('bad-records-status', 1, 'updates are refused: recovery-needed: ', 'current-invalid')
        row('bad-records-status-user', 1, UNCHECKED, 'updates are refused: recovery-needed: ', 'current-invalid')
        row('disarm-again', 0, 'disarmed')
        row('unmarked-arm', 0, 'pax-upgrade: armed: the next boot upgrades /dev/sdc')
        row('unmarked-disarm', 0, 'disarmed')
        row('enroll-elsewhere', 0, 'refused 1 target-lock-session')
        row('enroll-user', 0, 'refused 1 target-lock-session')
        row('enroll-not-asked', 0, 'refused 1 boot-unsettled')
        row('enroll', 0, 'held complete')
        row('enrolled', 0, 'complete')
        row('enrolled-again', 0, 'held complete')
        row('admitted', 0, 'admitted complete sdc2 sdc')
    trouble = re.findall(r'^TROUBLE .*$', text, re.M)
    say(f'UG {tag} whole-run', 'SCRIPT end' in text and not trouble and 'PANIC' not in text, f'{trouble}')


def main():
    p = argparse.ArgumentParser()
    for name in ('bin', 'work', 'disktools', 'stick', 'probe'):
        p.add_argument(name, type=lambda x: Path(x).resolve())
    p.add_argument('--fs', default='ext3,ext4')
    p.add_argument('--firmware', default='bios,uefi')
    p.add_argument('--session', default='installed,rescue')
    p.add_argument('--accel', default='kvm')
    p.add_argument('--cpus', default='4')
    p.add_argument('--limit', default=600, type=int, help='seconds a guest may take')
    o = p.parse_args()
    o.sata = [('PX284 first', 'PX284-A'), ('PX284 second', 'PX284-B')]
    work = o.work
    work.mkdir(parents=True, exist_ok=True)
    guest.run('cc', '-static', '-no-pie', '-Wall', '-Wextra', '-Werror', '-O1', HERE.parent / 'target-lock.d/script.c',
              '-o', work / 'guest')
    sys.argv = ['pax-boot.py', str(o.bin / 'pax-boot'), str(work / 'cases'), str(o.disktools)]
    pb = runpy.run_path(str(HERE / 'pax-boot.py'))
    sys.argv = ['pax-upgrade.py', *map(str, (o.bin / 'pax-upgrade', work, o.disktools, o.bin / 'pax-install', HERE))]
    pu = runpy.run_path(str(HERE / 'pax-upgrade.py'))
    subprocess.run(['mcopy', '-n', '-i', f'{o.stick}@@2097152', '::/boot/pax', str(work / 'kernel')], check=True,
                   timeout=120)
    kernel = (work / 'kernel').read_bytes()
    tools = {'pax-upgrade': o.bin / 'pax-upgrade', 'pax-install': o.bin / 'pax-install', 'probe': o.probe,
             'paxgpt': o.disktools / 'paxgpt', 'paxfat': o.disktools / 'paxfat'}
    for fs in o.fs.split(','):
        for session in o.session.split(','):
            d = work / f'{session}-{fs}'
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir()
            a, ra, ua = installed(pb, pu, d, 'a', fs, kernel, True, session == 'rescue')
            b, rb, ub = installed(pb, pu, d, 'b', fs, kernel, session == 'installed')
            stick = d / 'stick.img'
            shutil.copyfile(o.stick, stick)
            fat = f'{stick}@@2097152'
            top = ra
            entry, module = f'root=/dev/sdb2 rootfstype={fs} rw quiet init=/guest', ''
            if session == 'rescue':
                top = d / 'memory'
                for x in ('bin', 'etc'):
                    (top / x).mkdir(parents=True)
                (top / 'etc/pax-release').write_text(NEW)
                (top / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/pelt\n')
                (top / 'etc/group').write_text('root:x:0:\n')
                entry, module = 'quiet', '    module_path: boot():/boot/rows.cpio\n'
            for name, src in tools.items():
                shutil.copyfile(src, top / 'bin' / name)
                (top / 'bin' / name).chmod(0o755)
            shutil.copyfile(work / 'guest', top / 'guest')
            (top / 'guest').chmod(0o755)
            (top / 'etc/pax-run').write_text('/guest\n')
            (top / 'script').write_text(script(session, fs, (ua, ub)))
            if session == 'rescue':
                args = [f'/{x.relative_to(top)}={x}' for x in sorted(top.rglob('*')) if x.is_file()]
                guest.run(sys.executable, '-I', '-B', HERE.parents[1] / 'tools/mkinitramfs', d / 'rows.cpio', '/dev/',
                          '/proc/', '/sys/', '/tmp/:1777', '/mnt/', *args)
                guest.run('mdel', '-i', fat, '::/boot/initramfs.cpio')
                guest.run('mcopy', '-i', fat, d / 'rows.cpio', '::/boot/rows.cpio')
            conf = d / 'limine.conf'
            conf.write_text(f'timeout: 0\n\n/Rows\n    protocol: limine\n    path: boot():/boot/pax\n{module}'
                            f'    cmdline: {entry}\n')
            guest.run('mcopy', '-o', '-i', fat, conf, '::/boot/limine/limine.conf')
            start = 514 * pb['MIB'] if fs == 'ext4' else pb['ROOT_START']
            for fw in o.firmware.split(','):
                tag, disks = f'{session}-{fs}-{fw}', []
                for name, img, root in (('a', a, ra), ('b', b, rb)):
                    disks.append(d / f'{name}-{fw}.img')
                    shutil.copyfile(img, disks[-1])
                    profile = ['--ext4-root'] if fs == 'ext4' else ['--journal', '1024']
                    pb['must']([o.disktools / 'paxext2', '--from', root, '--label', 'pax-root', '--seed', name,
                                *profile, '--offset', start, ROOT_MIB * pb['MIB'], disks[-1]])
                text, late = guest.boot(o, d, stick, disks, fw, work / f'{tag}.serial')
                judge(tag, text, session)
                say(f'UG {tag} ended', not late, 'the guest did not end')
                conf_a, conf_b = (pb['Esp'](x).read('/boot/limine/limine.conf') for x in disks)
                plain = [pb['config_text'](u, fs).encode() for u in (ua, ub)]
                say(f'UG {tag} first-disk-menu', conf_a == plain[0], f'{conf_a!r}')
                second = conf_b.endswith(plain[1].split(b'\n\n', 1)[1]) and b'pax.staged=' in conf_b \
                    if session == 'installed' else conf_b == plain[1]
                say(f'UG {tag} second-disk-menu', second, f'{conf_b!r}')
                for x in disks:
                    x.unlink()
            shutil.rmtree(d)
    print(f'upgrade-lock guest rows: {failed} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
