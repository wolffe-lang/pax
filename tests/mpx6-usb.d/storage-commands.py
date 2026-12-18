#!/usr/bin/env python3
"""Mount commands across USB arrival, replacement and surprise removal.

Only ordinary files back these guests. Each media change waits for a guest
request and a QMP acknowledgement; the guest waits for the device node.
A successful unmount must leave clean media before guest shutdown.
"""
import argparse
import hashlib
from pathlib import Path
import re
import runpy
import shutil
import struct

HERE = Path(__file__).resolve().parent
ROOT_ROWS = HERE.parent/'mpx6-root.d'
mount = runpy.run_path(str(ROOT_ROWS/'mount-rows.py'))
usb = runpy.run_path(str(HERE/'arrival.py'))
LABEL = 'LABEL=ABCDEFGHIJKLMNOP'
ROWS = ('M10-usb', 'M11-home', 'M13-pull')
START = 1 << 20
SIZE = 32 << 20


def inventory(c, letters, sata=False):
    text = 'major minor  #blocks  name\n\n'
    if sata:
        text += f'{8:4}  {0:7} {32768:10} sda\n'
    for letter in letters:
        minor = 16 * (ord(letter) - ord('a'))
        text += f'{8:4}  {minor:7} {33792:10} sd{letter}\n{8:4}  {minor+1:7} {32768:10} sd{letter}1\n'
    c.do('read', '/proc/partitions', out=text)


def arrival(c, sata):
    first, second, third = 'bcd' if sata else 'abc'
    inventory(c, '', sata)
    for name, letter in [('a', first), ('b', second)]:
        dev = f'/dev/sd{letter}1'
        c.do('add', name, dev)
        inventory(c, letter, sata)
        c.listing()
        c.call(LABEL, '/mnt')
        c.listing(f'{dev} /mnt ext2 rw,relatime 0 0')
        c.do('read', '/mnt/origin', out='origin-'+name)
        c.do('write', '/mnt/nonce', 'landed-'+name)
        c.off()
        c.listing()
        if name == 'a':
            c.do('remove', name, dev)
            inventory(c, '', sata)
    c.do('add', 'c', f'/dev/sd{third}1')
    inventory(c, second+third, sata)
    c.no('label matches more than one device', LABEL, '/mnt', dev=LABEL)
    c.listing()


def home(c):
    history = f'/home {LABEL} absent\n'
    inventory(c, '')
    c.do('read', '/proc/pax-fstab', out=history)
    c.do('write', '/home/nonce', 'early', rc=5)
    c.no('device not found', 'LABEL=wrong', '/home', dev='LABEL=wrong', point='/home')
    c.do('write', '/home/nonce', 'wrong', rc=5)
    c.do('add', 'a', '/dev/sda1')
    inventory(c, 'a')
    c.listing()
    c.do('write', '/home/nonce', 'still-guarded', rc=5)
    c.call('/home')
    c.listing('/dev/sda1 /home ext2 rw,relatime 0 0')
    c.do('read', '/home/origin', out='origin-a')
    c.do('write', '/home/nonce', 'landed-a')
    c.do('read', '/proc/pax-fstab', out=history)
    c.off('/home')
    c.listing()
    c.do('read', '/home/nonce', rc=2)
    c.do('read', '/proc/pax-fstab', out=history)


def pull(c):
    dev = '/dev/sda1'
    live = f'{dev} /mnt ext2 rw,relatime 0 0'
    inventory(c, 'a')
    c.call(dev, '/mnt')
    c.listing(live)
    c.do('hold-write', '/mnt/origin')
    c.do('overwrite', 'before-a')
    c.do('fsync', '-')
    c.do('raw-open', dev)
    c.do('raw-read', '0')
    c.do('remove', 'a', dev)
    inventory(c, '')
    c.do('raw-read', '8192', rc=5)
    # Plain ext2, initramfs root, no boot disk mount: write-through.
    # A cached read, or a write-back write, need not report the pull.
    c.do('overwrite', 'absent-a', rc=5)
    c.do('fsync', '-', rc=5)
    c.no('volume is busy', '/mnt', cmd='umount', dev=dev)
    c.do('add', 'b', '/dev/sdb1')
    inventory(c, 'b')
    c.do('raw-read', '16384', rc=5)
    c.do('overwrite', 'not-on-b', rc=5)
    c.do('fsync', '-', rc=5)
    c.do('drop', '-')
    c.do('raw-close', '-')
    # pax#921: once nothing holds it, the pulled disk's volume unmounts (the kernel's line says what was lost), and
    # the mount point takes a mount again
    c.off()
    c.listing()
    c.call('-t', 'tmpfs', 'tmpfs', '/mnt')
    c.do('write', '/mnt/file', 'present')
    c.do('read', '/mnt/file', out='present')
    c.do('rm', '/mnt/file')
    c.off()
    c.listing()


def image(d, name):
    tree = d/name/'tree'
    tree.mkdir(parents=True)
    (tree/'origin').write_text('origin-'+name)
    volume = mount['disk'](tree.parent, 'a', tree=tree)
    assert volume.stat().st_size == SIZE
    raw = d/(name+'.raw')
    mbr = bytearray(512)
    mbr[450] = 0x83
    struct.pack_into('<II', mbr, 454, START//512, SIZE//512)
    mbr[510:] = b'\x55\xaa'
    with raw.open('xb') as out, volume.open('rb') as src:
        out.write(mbr)
        out.seek(START)
        shutil.copyfileobj(src, out)
    volume.unlink()
    return raw


def inspect(raw, nonce):
    volume = raw.parent/raw.stem/'after.img'
    with raw.open('rb') as src, volume.open('xb') as out:
        src.seek(START)
        shutil.copyfileobj(src, out)
    assert volume.stat().st_size == SIZE
    e2fs = mount['e2fs']
    e2fs(volume, 'fsck', 'e2fsck', '-fn')
    assert re.search(rb'^Filesystem state:\s+clean$', e2fs(volume, 'header', 'dumpe2fs', '-h'), re.M)
    for key in (['origin', 'nonce'] if nonce else ['origin']):
        want = ('landed-' if key == 'nonce' else 'origin-') + raw.stem
        data = e2fs(volume, key, 'debugfs', '-R', 'cat /'+key)  # stdout alone (mount-rows' run)
        assert data.splitlines()[-1:] == [want.encode()], (raw.stem, key, data[-120:], data.stderr[-200:])
    volume.unlink()


def boot(args, row, sata=False):
    d = args.work/(row+('-sata' if sata else ''))
    d.mkdir()
    c = mount['Case']()
    table = '# initramfs root\n'
    if row == 'M10-usb':
        arrival(c, sata)
        names = 'abc'
    elif row == 'M11-home':
        home(c)
        names = 'a'
        table = f'{LABEL} /home ext2 defaults 0 2\n'
    elif row == 'M13-pull':
        pull(c)
        names = 'ab'
    else:
        raise ValueError(row)
    (d/'fstab').write_text(table)
    (d/'plan').write_text(c.plan())
    files = ['/mnt/', '/home/', f'/etc/fstab={d}/fstab:644', f'/etc/mount-plan={d}/plan:644',
             f'/bin/mount-driver={args.work}/mount-driver:755', f'/bin/mount={args.bin}/mount:755',
             f'/bin/umount={args.bin}/umount:755']
    iso = usb['make_iso'](d, args.kernel, '/bin/mount-driver', files)
    disks = {name: image(d, name) for name in names}
    devices = []
    if sata:
        disk = mount['disk'](d, 'sata', typ='blank')
        devices += ['-device', 'ahci,id=sata', '-drive', f'file={disk},format=raw,if=none,id=base',
                    '-device', 'ide-hd,bus=sata.0,drive=base,serial=paxahci0,model=PAX-SATA-disk']
    for name, raw in disks.items():
        devices += ['-drive', f'file={raw},format=raw,if=none,id=drive{name}']
    if row == 'M13-pull':
        devices += ['-device', 'usb-storage,id=diska,bus=bus.0,port=1,drive=drivea,removable=on']
        before = hashlib.sha256(disks['b'].read_bytes()).hexdigest()
    guest = usb['Session'](d, args, iso, devices)
    try:
        guest.connect()
        for argv, *_ in c.steps:
            if argv[0] in ('add', 'remove'):
                action, name, _ = argv
                guest.wait(f'^MEDIA {action}-{name}$')
                if action == 'add':
                    guest.plug(name, names.index(name)+1)
                else:
                    guest.execute('device_del', id='disk'+name)
        guest.wait(f'^DRIVER done {len(c.steps)}$')
    finally:
        guest.close()
    text = guest.text()
    assert '\nhalt\n' not in text and 'PANIC ' not in text
    assert len(re.findall(r'^xhci: storage .* Bulk-Only$', text, re.M)) == len(names)
    c.judge(text)
    if row == 'M13-pull':
        lines = re.findall(r'^ext2: sda1: unmounted with its disk gone; .*$', text, re.M)
        assert len(lines) == 1 and len(lines[0]) <= 300, ('unmount line', lines[:2])
        after = hashlib.sha256(disks['b'].read_bytes()).hexdigest()
        (d/'replacement.txt').write_text(f'before {before}\nafter  {after}\n')
        assert before == after, 'replacement disk was changed'
        inspect(disks['b'], False)  # Nothing promises the pulled disk is clean.
    else:
        for name, raw in disks.items():
            inspect(raw, name != 'c')
    for raw in disks.values():
        raw.unlink()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel', type=Path)
    p.add_argument('work', type=Path)
    p.add_argument('bin', type=Path)
    p.add_argument('--firmware', default='bios', choices=('bios', 'uefi'))
    p.add_argument('--accel', default='auto', choices=('auto', 'tcg', 'kvm'))
    p.add_argument('--only', nargs='+', choices=ROWS)
    args = p.parse_args()
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    mount['run'](['cc', '-O1', '-static', '-no-pie', '-Wall', '-Wextra', '-Werror', ROOT_ROWS/'mount-driver.c',
                  '-o', args.work/'mount-driver'], args.work/'cc.log')
    rows = args.only or ROWS
    assert rows and len(set(rows)) == len(rows)
    failed = 0
    for row in rows:
        errors = []
        for sata in ([False, True] if row == 'M10-usb' else [False]):
            try:
                boot(args, row, sata)
            except Exception as exc:
                errors.append(('sata' if sata else 'usb', repr(exc)[:900]))
        print('FAIL' if errors else 'PASS', row, *errors, flush=True)
        failed += bool(errors)
    print(f'USB commands: ran={len(rows)} failed={failed}', flush=True)
    return int(failed != 0)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('assertions disabled')
    raise SystemExit(main())
