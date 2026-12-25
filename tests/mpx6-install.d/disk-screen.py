#!/usr/bin/env python3
"""The live stick layout from tools/mkdisk --usb, staged with the static disk
 tools as in pax-boot.py. Boot and type via the ordinary installer harness.
"""
import hashlib
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import sys

MIB = 1 << 20
ESP_MIB = 64  # the live stick's ESP, unless a caller asks for one that fits its files
TITLE = 'PAX installer / Choose a disk (read-only)'
PROMPT = 'Disk choice: '
KEYS = 'Keys: n/p next/previous, disk number selects, q quits.'
SAFE = 'Selectable for preview. Selecting does not write.'
LIVE = 'Not selectable: install medium.'
BASELINE = 'FAIL I-disk-screen-GOLDEN: first disk panel not reached'
PLANT = 'FAIL I-disk-screen-LIVE: install medium was not refused'
SELECT_LIVE = 'Selected /dev/sda for preview. No changes made.'
DISK_KEYS = '1\n\n3\nn\n2\nn\nx\nn\nn\nn\nn\np\np\n4\n^D\nq\n'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(*argv):
    p = subprocess.run(list(map(str, argv)), capture_output=True, text=True, timeout=180)
    if p.returncode:
        raise RuntimeError(f'{argv}: {p.returncode}\n{p.stdout[-4096:]}\n{p.stderr[-4096:]}')
    return p.stdout


def esp_fit_mib(*paths):
    """64 MiB, or the next multiple of 64 MiB that holds these files with 4 MiB to spare (both FATs, the
    directories, cluster rounding)."""
    need = sum(Path(p).stat().st_size for p in paths) + 4 * MIB
    return max(ESP_MIB, -(-need // (ESP_MIB * MIB)) * ESP_MIB)


def size_image(path, mib):
    with path.open('wb') as f:
        f.truncate(mib * MIB)


def page(number, dev, model, serial, mib, table, disposition, *parts):
    return '\n'.join((TITLE, f'Disk {number} of 6: /dev/{dev}', f'Size: {mib} MiB ({mib * MIB} bytes)',
                      f'Model: {model}', f'Serial: {serial}', f'Partition table: {table}', disposition,
                      *parts, KEYS, PROMPT))


def goldens():
    ordinary = 'Not reported'
    return (
        page(1, 'sda', '"QEMU HARDDISK"', '"paxboot"', 67, 'GPT', LIVE,
             '  1. 64 MiB, name "esp", FAT32 label "PAX-ESP"',
             '  3. 1 MiB, name "bios", filesystem not recognized'),
        page(2, 'sdb', '"SCREEN MOUNTED"', '"SCREEN-MOUNTED"', 256, 'GPT',
             'Not selectable: contains a mounted filesystem.',
             '  1. 16 MiB, name "data", ext2 label "Mounted"'),
        page(3, 'vda', ordinary, '"SCREEN-EMPTY"', 256, 'none detected', SAFE,
             '  No partitions listed.'),
        page(4, 'vdb', ordinary, '"SCREEN-DATA"', 256, 'GPT', SAFE,
             '  1. 16 MiB, name "data", ext2 label "Archive"'),
        page(5, 'vdc', ordinary, '"SCREEN-MBR"', 256, 'MBR', SAFE,
             '  1. 16 MiB, type 0x83, ext3 label "Work"'),
        page(6, 'vdd', ordinary, '"SCREEN-DAMAGED"', 256, 'damaged or unsupported',
             'Not selectable: partition table could not be verified.', '  No partitions listed.'),
    )


def panels(text):
    # The console may echo the typed answer after the prompt. Match the
    # whole panel byte for byte, not merely individual lines somewhere.
    return re.findall(re.escape(TITLE) + r'\n.*?\n' + re.escape(PROMPT), text, re.S)


def fixture(repo, work, installer, dt, mount, kernel, limine, *, screen="disks", visits=3, paxpart=None,
            run_prefix='/bin/mount -o ro /dev/sdb1 /mnt\n', extra_paths=(), include_installer=True, esp_mib=ESP_MIB):
    # esp_mib='fit': an ESP sized to the files it holds (esp_fit_mib); every other caller keeps 64 MiB.
    work.mkdir(parents=True, exist_ok=False)
    (work/'allow').write_text('model=QEMU HARDDISK serial=paxboot\n' + ''.join(
        f'model= serial=SCREEN-{name}\n' for name in ('EMPTY', 'DATA', 'MBR', 'DAMAGED', 'MOUNTED')))
    command = f'/bin/pax-install --{screen}'
    # Keep the scratch directory out of this initramfs on purpose. The
    # read-only preview must not need one to inspect the actual live ESP.
    (work/'run').write_text(run_prefix + (command + '\n') * visits)
    (work/'limine.conf').write_text((repo/'boot/limine-initramfs.conf').read_text() + '\n    cmdline: quiet\n')
    extra = [f'/bin/paxpart={paxpart}:755'] if paxpart else []
    executable = (['/bin/pax-install='+str(installer/'pax-install')+':755',
                   '/bin/paxfat='+str(dt/'paxfat')+':755'] if include_installer else [])
    run(repo/'tools/mkinitramfs', work/'initramfs.cpio', *executable,
        '/bin/mount='+str(mount/'mount')+':755',
        '/etc/pax-run='+str(work/'run')+':644', '/mnt/:755', *extra, *extra_paths)
    copies = ((limine/'BOOTX64.EFI', '/EFI/BOOT/BOOTX64.EFI'),
              (limine/'limine-bios.sys', '/boot/limine/limine-bios.sys'),
              (work/'limine.conf', '/boot/limine/limine.conf'),
              (kernel, '/boot/pax'), (work/'initramfs.cpio', '/boot/initramfs.cpio'),
              (work/'allow', '/pax/install-targets'))
    esp = esp_fit_mib(*(source for source, _ in copies)) if esp_mib == 'fit' else esp_mib
    stick = work/'live.img'
    size_image(stick, esp + 3)
    run(dt/'paxgpt', '--seed', 'screen-live', stick, f'1:esp:4096:{4096 + esp * 2048 - 1}:esp', '3:bios:2048:4095:bios')

    def fat(*args):
        return run(dt/'paxfat', '--offset', 2*MIB, *args)

    fat('mkfs', stick, esp*MIB, 'PAX-ESP')
    for d in ('/EFI', '/EFI/BOOT', '/boot', '/boot/limine', '/pax', '/pax/logs'):
        fat('mkdir', stick, d)
    for source, dest in copies:
        fat('copy', stick, source, dest)
    run(limine/'limine', 'bios-install', stick, '3')

    empty, data, mbr, damaged, mounted = [work/(n+'.img') for n in ('empty', 'data', 'mbr', 'damaged', 'mounted')]
    for p in (empty, data, mbr, mounted):
        size_image(p, 256)
    for p, label in ((data, 'Archive'), (mounted, 'Mounted')):
        additional = ['2:linux:34816:67583:work'] if paxpart and p == data else []
        run(dt/'paxgpt', '--seed', 'screen-'+p.stem, p, '1:linux:2048:34815:data', *additional)
        if additional:
            run(dt/'paxext2', '--offset', 17*MIB, '--label', 'Projects', '--journal', 1024, 16*MIB, p)
        run(dt/'paxext2', '--offset', MIB, '--label', label, 16*MIB, p)
    sector = bytearray(512)
    sector[450] = 0x83
    struct.pack_into('<II', sector, 454, 2048, 32768)
    sector[510:] = b'\x55\xaa'
    with mbr.open('r+b') as f:
        f.write(sector)
    run(dt/'paxext2', '--offset', MIB, '--label', 'Work', '--journal', 1024, 16*MIB, mbr)
    runpy.run_path(str(Path(__file__).with_name('part-draft.py')))['image'](damaged, split=True)
    return stick, empty, data, mbr, damaged, mounted


def boot_session(repo, here, kernel, disks, leg, accel, keys=None, *, seconds=45):
    log = here/'session.log'
    halt = here/'halt.log'
    args = ['--no-screen'] if leg == 'serial' else ['--no-serial', '--keyboard', 'ps2']
    for disk in disks[1:-1]:
        args.extend(('--drive', f'{disk};serial=SCREEN-{disk.stem.upper()}'))
    # The guest exposed only four of the five virtio devices in the first
    # take. Keep those four for the other fixtures; the mounted disk is sdb.
    args.extend(('--ahci', f'{disks[-1]},serial=SCREEN-MOUNTED,model=SCREEN MOUNTED'))
    if leg == 'framebuffer':
        args.extend(('--cmd', f'screendump {here}/framebuffer.ppm'))
    if keys is not None:
        args.extend(('--type', str(keys), '--prompt', PROMPT))
    with halt.open('wb') as f:
        boot = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                               '--elf', str(kernel), '--accel', accel, '--serial', str(log),
                               '--timeout', str(seconds), '--marker', 'halt', *args, str(disks[0])],
                              stdout=f, stderr=f, timeout=600)
    text = log.read_text(errors='replace').replace('\r\n', '\n')
    meta = log.with_suffix('.log.meta')
    receipt = halt.read_text(errors='replace').strip()
    actual = next((l.split(': ', 1)[1] for l in meta.read_text().splitlines() if l.startswith('accel: ')), 'unknown') if meta.is_file() else 'unknown'
    print(f'GUEST {leg} accel={actual} qemu-halt={boot.returncode} log={log}', flush=True)
    print(receipt, flush=True)
    ok = boot.returncode == 0 and actual in ('kvm', 'tcg') and (accel == 'auto' or actual == accel) and 'qemu-halt: HALTED' in receipt
    return ok, text


def publish_guest(leg, here):
    # The sealed runner returns records/ only. Keep the child transcript,
    # exact typed bytes, accelerator command, halt result and disk digests.
    if 'PAX_SCREEN_RECORDS' not in os.environ:
        return
    out = Path(os.environ['PAX_SCREEN_RECORDS']) / leg
    out.mkdir(parents=True, exist_ok=True)
    for name in ('keys', 'session.log', 'session.log.meta', 'session.log.typed',
                 'session.log.halt', 'session.log.qemu.log', 'halt.log',
                 'before.sha256', 'after.sha256', 'framebuffer.ppm'):
        source = here/name
        if source.is_file():
            shutil.copyfile(source, out/name)


def proof(mode, text, halted, unchanged, typed):
    if not halted:
        return 'guest did not reach a verified halt'
    if not unchanged:
        return 'a fixture image changed'
    if mode == 'before':
        if 'usage: pax-install ' not in text or panels(text):
            return 'no old installer usage without the disk panel'
        return ''
    want = goldens()[0].replace(LIVE, SAFE)
    if (panels(text) != [want] or text.count(SELECT_LIVE) != 1 or
        text.index(SELECT_LIVE) < text.index(PROMPT) or typed != 'step 1: 1\n  bytes 2\n'):
        return 'missing positive witness that key 1 selected the actual live disk'
    return ''


def check(repo, work, installer, dt, mount, kernel, limine, accel, mode):
    work.mkdir(parents=True, exist_ok=False)
    failures = []

    def row(name, ok, text):
        print(f'{"PASS" if ok else "FAIL"} {name}: {text}', flush=True)
        if not ok:
            failures.append(name)

    for leg in (('serial', 'framebuffer') if mode == 'normal' else ('serial',)):
        here = work/leg
        disks = fixture(repo, here, installer, dt, mount, kernel, limine, visits=3 if mode == 'normal' else 1)
        before = {p.name: sha(p) for p in disks}
        (here/'before.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in before.items()))
        keys = None
        if mode != 'before':
            keys = here/'keys'
            keys.write_text('1\n' if mode == 'plant' else DISK_KEYS)
        try:
            boot, text = boot_session(repo, here, kernel, disks, leg, accel, keys)
            after = {p.name: sha(p) for p in disks}
            (here/'after.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in after.items()))
        finally:
            publish_guest(leg, here)
        typed = here/'session.log.typed'
        if mode != 'normal':
            issue = proof(mode, text, boot, after == before, typed.read_text() if typed.is_file() else '')
            if issue:
                row('I-disk-screen-CONTROL', False, issue)
            else:
                print(f'PASS I-disk-screen-{mode}-witness: verified halt, positive witness and six unchanged images', flush=True)
                print(BASELINE if mode == 'before' else PLANT, flush=True)
                failures.append(mode)
            break
        refused = 'Disk 1 is not selectable: install medium.\n' in text
        row('I-disk-screen-LIVE', refused, f'{leg} refuses its own boot disk' if refused else 'install medium was not refused')
        wanted = [goldens()[i-1] for i in (1, 1, 1, 1, 2, 2, 3, 3, 4, 5, 6, 6, 5, 4, 1, 1)]
        keys_ok = all(s in text for s in ('No disk selected. Type the displayed disk number.',
            'That disk is not shown. Use n or p to find it.', 'Use n, p, q or the displayed disk number.',
            'Disk 2 is not selectable: contains a mounted filesystem.',
            'Already at the last page.', 'Selected /dev/vdb for preview. No changes made.')) and text.count('No disk selected. No changes made.') == 2
        row('I-disk-screen-GOLDEN', panels(text) == wanted,
            f'{leg} exact panels' if panels(text) == wanted else f'{leg} panel text or order changed')
        row('I-disk-screen-KEYS', boot and keys_ok and (leg != 'framebuffer' or (here/'framebuffer.ppm').is_file()),
            f'{leg} no default; bounded paging, refusals, selection and EOF')
        row('I-disk-screen-DIGEST', after == before, f'{leg} all six images byte-identical')
    return bool(failures)


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        original = goldens()
        assert len(set(original)) == 6
        assert panels('\n'.join(original)) == list(original)
        assert panels(original[0].replace(LIVE, SAFE)) != [original[0]]
        old = 'usage: pax-install [--inventory]\nhalt\n'
        selected = original[0].replace(LIVE, SAFE) + '1\n' + SELECT_LIVE + '\nhalt\n'
        typed = 'step 1: 1\n  bytes 2\n'
        assert not proof('before', old, True, True, '')
        assert proof('before', old, False, True, '')
        assert proof('before', 'halt\n', True, True, '')
        assert proof('before', old + selected, True, True, '')
        assert not proof('plant', selected, True, True, typed)
        assert proof('plant', selected.replace(SELECT_LIVE, 'Disk 1 is not selectable: disk handle could not be retained.'), True, True, typed)
        assert proof('plant', selected, True, True, 'step 1: q\n  bytes 2\n')
        assert proof('plant', selected, False, True, typed)
        assert proof('plant', selected, True, False, typed)
        assert proof('plant', selected.replace('/dev/sda for preview', '/dev/vda for preview'), True, True, typed)
        print('PASS I-disk-screen-selftest: baseline and live mutation positive witnesses with negative stubs')
    else:
        try:
            sys.exit(check(*map(Path, sys.argv[1:8]), sys.argv[8], sys.argv[9]))
        except Exception as error:
            print('FAIL I-disk-screen-SETUP:', error, flush=True)
            raise
