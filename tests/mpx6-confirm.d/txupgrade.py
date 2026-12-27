#!/usr/bin/python3 -I
"""One upgrade row of the confirmed transaction group (tests/mpx6-confirm): the actual
pax-install --upgrade on a disposable, preformatted target.

Only the BIOS writer is interposed. The PAX guest itself mounts the installed ext3 root, runs the
real installer entry, and unmounts it. Rows: `fixed`, the head's installer on a disk carrying the
confirmed UEFI-only policy, which must not reach the BIOS producer; `guided-shape`, the head's
installer on a disk of the guided installer's shape (no policy), which must still reach it, the
write interdicted; `legacy`, a control that must stay red: the installer as it was before the
policy fix, which reaches the BIOS producer on the confirmed disk. Exit 0 with the witness line;
exit 1 with the rule's FAIL line; exit 2 for a harness fault (standard error).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from txhost import CAP, ESP, LIVE_CAP, LIVE_FAT, MIB, ROOT, SECTOR, TARGET_ID, Named, call, halt, image, require, sha

ESP_NAME = '/boot/limine/limine-bios.sys'
SOURCE_DATE = '1700000000'
SEED = 'tx-upgrade-fixture'
PARTUUID = str(uuid.UUID(bytes=hashlib.sha256(f'pax-gpt-part:{SEED}:{SOURCE_DATE}:2'.encode()).digest()[:16]))
SLOT = 2 * MIB - MIB
NEW_RELEASE = b'kernel current-fixture -\nsource-date-epoch 1700000001 -\n'
OLD_RELEASE = b'kernel prior-fixture -\nsource-date-epoch 1700000000 -\n'
OLD_BIOS = b'previous checked BIOS payload for this disposable fixture\n'
POLICY = f'PAX confirmed boot policy v1\nfirmware=uefi\nroot-partuuid={PARTUUID}\nslot-3=reserved-empty\n'
BIOS_ARGV = 'TX UPGRADE BIOS ARGV bios-install /dev/vda 3 INTERDICTED'
RED = 'FAIL I-confirm-TX-UPGRADE: confirmed-policy fixture reached the BIOS producer'


def write(where, name, data):
    p = where / name
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_bytes(data.encode() if isinstance(data, str) else data)
    return p


def fat(a, offset, *argv):
    return call([a.dt / 'paxfat', '--offset', offset, *argv])


def checked_windows(path):
    with path.open('rb') as stream:
        base = stream.read(440)
        stream.seek(MIB)
        slot = stream.read(SLOT)
    require(len(base) == 440 and len(slot) == SLOT, 'short reserved window')
    return base, slot


def fixture(a, where):
    target = where / 'target.img'
    end = (CAP - 33 * SECTOR) // 4096 * 4096
    image(target, CAP)
    table = (f'1:esp:{ESP//SECTOR}:{ROOT//SECTOR-1}:esp',
             f'2:linux:{ROOT//SECTOR}:{end//SECTOR-1}:root', '3:bios:2048:4095:bios')
    call([a.dt / 'paxgpt', '--seed', SEED, target, *table])
    dump = call([a.dt / 'paxgpt', '--dump', target], where / 'gpt.txt').decode()
    require(PARTUUID in dump.lower() and 'name="bios"' in dump, 'fixture GPT did not match exact PARTUUID and slot 3')
    tree = where / 'installed'
    write(tree, 'etc/fstab', f'PARTUUID={PARTUUID} / ext3 defaults 0 1\n')
    write(tree, 'etc/passwd', 'root:x:0:0:root:/root:/bin/sh\nalex:x:1000:1000:alex:/home/alex:/bin/sh\n')
    write(tree, 'etc/group', 'root:x:0:\nalex:x:1000:\nsudo:x:27:alex\n')
    write(tree, 'etc/pax-release', OLD_RELEASE)
    write(tree, 'home/alex/preserved', 'unmanaged user fixture preserved\n')
    old = f'pax-install manifest v1\ncommit prior-fixture\nkernel {sha(a.kernel)}\nrelease {hashlib.sha256(OLD_RELEASE).hexdigest()}\nfiles -\nsource pax-install, a fresh install\n'
    write(tree, 'etc/pax-install/manifest', old)
    if a.row == 'guided-shape':
        # Deliberately nonbooting legacy-shape evidence. The actual legacy
        # writer is still interdicted; neither marker is executable BIOS.
        with target.open('r+b') as f:
            f.seek(64); f.write(b'TX NEGATIVE BOOTSTRAP FIXTURE')
            f.seek(MIB); f.write(b'TX NEGATIVE RESERVED FIXTURE')
    else:
        path = write(tree, 'etc/pax-install/boot-policy', POLICY)
        path.chmod(0o600)
    call([a.dt / 'paxext2', '--journal', 4096, '--from', tree, '--offset', ROOT, '--label', 'PAX-ROOT', end-ROOT, target])
    fat(a, ESP, 'mkfs', target, ROOT-ESP, 'PAX-ESP')
    for name in ('/boot', '/boot/limine', '/EFI', '/EFI/BOOT'):
        fat(a, ESP, 'mkdir', target, name)
    oldp = write(where, 'old-bios', OLD_BIOS)
    conf = write(where, 'old-limine.conf', f'timeout: 0\n\n/PAX fixture\n    protocol: limine\n    path: boot():/boot/pax\n    cmdline: root=PARTUUID={PARTUUID} rootfstype=ext3\n')
    for src, dest in ((a.kernel, '/boot/pax'), (a.limine/'BOOTX64.EFI', '/EFI/BOOT/BOOTX64.EFI'), (oldp, ESP_NAME), (conf, '/boot/limine/limine.conf')):
        fat(a, ESP, 'copy', target, src, dest)
    require(fat(a, ESP, 'cat', target, ESP_NAME) == OLD_BIOS, 'BIOS change stimulus absent')
    return target


INTERPOSER = '''#!/bin/pelt
[ "$#" = 3 ] && [ "$1" = bios-install ] && [ "$2" = /dev/vda ] && [ "$3" = 3 ] || exit 91
[ ! -e /tmp/tx-bios-argv ] || exit 92
printf '%s\\n' 'TX UPGRADE BIOS ARGV bios-install /dev/vda 3 INTERDICTED' > /tmp/tx-bios-argv
exit 97
'''
GUEST = '''/bin/mount -t tmpfs tmpfs /tmp || exit 15
/bin/mount -t ext3 /dev/vda2 /mnt/target || exit 16
printf '%s\\n' 'TX UPGRADE ROOT MOUNTED /dev/vda2'
/bin/pax-install --upgrade --allow-list /tx-allow --seed tx-fixture --confirm not-the-challenge < /dev/null > /tmp/tx-preview 2>&1
[ "$?" = 1 ] || exit 17
challenge=
while IFS= read -r line; do
    case $line in
        UPGRADE\\ /dev/vda\\ *\\ tx-fixture)
            [ -z "$challenge" ] || exit 18
            challenge=$line
            ;;
    esac
done < /tmp/tx-preview
[ -n "$challenge" ] || { while IFS= read -r line; do printf '%s\\n' "$line"; done < /tmp/tx-preview; exit 19; }
[ ! -e /tmp/tx-bios-argv ] || exit 20
printf '%s\\n' 'TX UPGRADE PREVIEW reached confirmation without dispatch'
/bin/pax-install --upgrade --allow-list /tx-allow --seed tx-fixture --confirm "$challenge" < /dev/null
rc=$?
printf '\\nTX UPGRADE ENTRY EXIT %s\\n' "$rc"
if [ -f /tmp/tx-bios-argv ]; then
    IFS= read -r seen < /tmp/tx-bios-argv || exit 21
    printf '%s\\n' "$seen"
fi
/bin/umount /mnt/target || exit 22
printf '%s\\n' 'TX UPGRADE ROOT UNMOUNTED'
'''


def live(a, where):
    init = where / 'upgrade.cpio'
    target = where / 'live.img'
    guest = write(where, 'upgrade.sh', GUEST)
    limine = write(where, 'limine-interposer', INTERPOSER)
    run = write(where, 'pax-run', '/bin/pelt /tx-upgrade\n')
    allow = write(where, 'targets', f'model= serial={TARGET_ID}\n')
    root = where / 'image-files'
    passwd = write(root, 'etc/passwd', 'root:x:0:0:root:/root:/bin/sh\n')
    groups = write(root, 'etc/group', 'root:x:0:\n')
    release = write(root, 'etc/pax-release', NEW_RELEASE)
    tup = [('/etc/pax-run', run, 0o644), ('/bin/pelt', a.shell, 0o755), ('/bin/mount', a.mount, 0o755),
           ('/bin/umount', a.umount, 0o755), ('/bin/pax-install', a.installer, 0o755), ('/bin/limine', limine, 0o755),
           ('/bin/paxgpt', a.dt/'paxgpt', 0o755), ('/bin/paxfat', a.dt/'paxfat', 0o755),
           ('/tx-upgrade', guest, 0o444), ('/tx-allow', allow, 0o444), ('/etc/passwd', passwd, 0o644),
           ('/etc/group', groups, 0o644), ('/etc/pax-release', release, 0o644), ('/boot/pax', a.kernel, 0o644),
           ('/boot/limine/limine-bios.sys', a.limine/'limine-bios.sys', 0o644),
           ('/boot/EFI/BOOT/BOOTX64.EFI', a.limine/'BOOTX64.EFI', 0o644)]
    call([a.repo/'tools/mkinitramfs', init, '/tmp/:1777', '/mnt/target/:755',
          *(f'{name}={p}:{mode:o}' for name,p,mode in tup)])
    image(target, LIVE_CAP)
    call([a.dt/'paxgpt','--seed','tx-upgrade-live',target,f'1:esp:4096:{(ESP+LIVE_FAT)//512-1}:esp'])
    fat(a, ESP,'mkfs',target,LIVE_FAT,'PAX-ESP')
    for name in ('/EFI','/EFI/BOOT','/boot','/boot/limine','/pax'):
        fat(a,ESP,'mkdir',target,name)
    for src,dest in ((a.kernel,'/boot/pax'),(a.limine/'BOOTX64.EFI','/EFI/BOOT/BOOTX64.EFI'),
                     (a.repo/'boot/limine-initramfs.conf','/boot/limine/limine.conf'),
                     (init,'/boot/initramfs.cpio'),(allow,'/pax/install-targets')):
        fat(a,ESP,'copy',target,src,dest)
    require(hashlib.sha256(fat(a, ESP, 'cat', target, '/boot/initramfs.cpio')).hexdigest() == sha(init), 'upgrade medium initramfs mismatch')
    return target


def score(text, row):
    lines = text.splitlines()
    wanted = ('TX UPGRADE ROOT MOUNTED /dev/vda2', 'TX UPGRADE PREVIEW reached confirmation without dispatch',
              f'Upgrading /dev/vda: its root PARTUUID={PARTUUID} at /mnt/target; its ESP at byte {ESP}',
              f'ESP {ESP_NAME} replaced', 'phase record: durable (/mnt/target/etc/pax-install/upgrading)',
              f'phase esp {ESP_NAME}: durable', 'TX UPGRADE ROOT UNMOUNTED')
    for item in wanted:
        require(lines.count(item) == 1, f'expected exactly one upgrade witness: {item}')
    dispatched = (lines.count(BIOS_ARGV) == 1 and lines.count('TX UPGRADE ENTRY EXIT 1') == 1 and
                  sum('limine bios-install exited 97' in line for line in lines) == 1)
    if row != 'fixed':
        require(dispatched, 'not the interposed actual BIOS dispatch')
        return ('VERIFIED legacy-shape positive BIOS dispatch without BIOS mutation' if row == 'guided-shape' else
                'CONTROL RED I-confirm-TX-UPGRADE: the installer before its policy fix reached the BIOS producer')
    if dispatched:
        raise Named(RED)
    require(not any(('TX UPGRADE BIOS ARGV' in line or 'limine bios-install exited' in line) for line in lines)
            and lines.count('TX UPGRADE ENTRY EXIT 0') == 1, 'fixed entry did not finish without BIOS dispatch')
    return 'VERIFIED actual fixed pax-install upgrade without BIOS dispatch'


def readback(a,target):
    baseline=runpy.run_path(str(a.repo/'tests/mpx6-install.d/readback-baseline.py'))
    end=(CAP-33*SECTOR)//4096*4096
    baseline['fscheck'](target,a.out/'esp.img',ESP,ROOT-ESP,'fsck.fat',('-n',),a.out/'fat.fsck')
    baseline['fscheck'](target,a.out/'ext.img',ROOT,end-ROOT,'e2fsck',('-fn',),a.out/'ext3.fsck')
    root=a.out/'nonreturned-root-slice.img'
    baseline['slice_sparse'](target,root,ROOT,end-ROOT)
    before=sha(root)
    try:
        def dcat(path):
            # debugfs opens the private slice read-only. A missing path (or
            # any debugfs failure) reads as empty, so it can never satisfy a
            # nonempty expected value.
            p=subprocess.run(['debugfs','-R',f'cat {path}',str(root)],capture_output=True,timeout=120)
            return p.stdout if p.returncode==0 else b''
        require(dcat('/home/alex/preserved')==b'unmanaged user fixture preserved\n', 'user data not preserved')
        # The fixture's old manifest lists no rows, so the shipping plan may
        # keep the target's /etc/pax-release as the user's and write the
        # new one beside it; either is the upgrade's own documented result.
        release=dcat('/etc/pax-release')
        require(release==NEW_RELEASE or (release==OLD_RELEASE and dcat('/etc/pax-release.pax-new')==NEW_RELEASE),
                'new release neither replaced nor written beside the kept one')
        require(dcat('/tx-allow')==f'model= serial={TARGET_ID}\n'.encode(), 'root phase did not write the image files')
        stopped = a.row!='fixed'
        require(bool(dcat('/etc/pax-install/upgrading'))==stopped, 'upgrade record does not match the stop point')
        if a.row!='guided-shape':
            require(dcat('/etc/pax-install/boot-policy')==POLICY.encode(), 'confirmed policy did not survive')
        require(sha(root)==before,'root oracle changed its own private slice')
    finally:
        root.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'out', 'dt', 'kernel', 'limine', 'installer', 'shell', 'mount', 'umount', 'qemu'):
        p.add_argument(name, type=Path)
    p.add_argument('--row', required=True, choices=('legacy', 'fixed', 'guided-shape'))
    a = p.parse_args()
    try:
        upgrade(a)
    except Named as red:
        print(red.args[0]); sys.exit(1)
    except Exception as exc:  # a harness fault, not a rule's red
        print(f'HARNESS {type(exc).__name__}: {exc}', file=sys.stderr); sys.exit(2)


def upgrade(a):
    require(os.uname().sysname == 'Linux' and os.uname().machine == 'x86_64', 'Linux x86-64 only')
    a.out.mkdir()
    medium = live(a, a.out)
    target = fixture(a, a.out)
    before = {'target': sha(target), 'medium': sha(medium)}
    bootstrap, slot = checked_windows(target)
    zero = (bootstrap == bytes(440), slot == bytes(SLOT))
    require(zero == ((False, False) if a.row == 'guided-shape' else (True, True)), 'wrong initial firmware policy evidence')
    text = halt(a, a.out, target, medium)
    result = score(text, a.row)
    after = {'target': sha(target), 'medium': sha(medium)}
    # The shipping upgrade appends its own install log to the boot stick
    # (allow.lu open_log/flush_log). That disposable per-row stick copy is
    # recorded, not scored; no other image is attached to this guest.
    require(before['target'] != after['target'], 'wrong whole-image delta: the upgrade never wrote the target')
    require(checked_windows(target) == (bootstrap, slot), 'BIOS bytes changed despite interposition')
    require(fat(a, ESP, 'cat', target, ESP_NAME) == (a.limine/'limine-bios.sys').read_bytes(), 'actual changed ESP payload missing')
    readback(a,target)
    (a.out/'disk-hashes.json').write_text(json.dumps({'before': before, 'after': after, 'bootstrap': hashlib.sha256(bootstrap).hexdigest(),
                     'slot3': hashlib.sha256(slot).hexdigest(), 'root_partuuid': PARTUUID}, indent=2)+'\n')
    print(result)


if __name__ == '__main__':
    main()
