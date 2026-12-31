#!/usr/bin/env python3
"""finish-mount.py REPO WORK KERNEL WITNESS: an installed root cut by power mid-rename, then booted
again the way a finishing entry would (the stick's upgrade entry: the program as the initramfs,
`pax.upgrade`, the targets list, no root=). One disk of PAX's install layout for each root type
(ext2, ext3, ext4), cut at three points. Each cut prints one PASS or FAIL line and the facts seen."""
import os, re, shutil, signal, struct, subprocess, sys, time, uuid, zlib
from pathlib import Path

# finish-mount.py --mark LOG MARKER: the cut's own match on a log already taken, for a dry pass.
if sys.argv[1:2] != ['--mark']:
    repo, work, kernel, witness = (Path(a).resolve() for a in sys.argv[1:5])
MODEL, SERIAL = 'PAXFINISH', 'PAXFIN0001'
ESP = 4096
ROOT_SECTORS = 128 * 2048
ROOTS = {'ext2': 135168, 'ext3': 135168, 'ext4': 1052672}
FEATURES = {'ext2': 'none,filetype,sparse_super,large_file',
            'ext3': 'none,has_journal,filetype,sparse_super,large_file',
            'ext4': 'none,has_journal,filetype,extent,sparse_super,large_file'}


def run(*args, **kw):
    return subprocess.run([str(a) for a in args], check=True, capture_output=True, **kw)


def gpt(image, root):
    total = root + ROOT_SECTORS + 2048
    parts = [('C12A7328-F81F-11D2-BA4B-00A0C93EC93B', ESP, root - 1),
             ('0FC63DAF-8483-4772-8E79-3D69D8477DE4', root, root + ROOT_SECTORS - 1)]
    entries = bytearray(128 * 128)
    for i, (kind, first, last) in enumerate(parts):
        entries[i * 128:i * 128 + 56] = (uuid.UUID(kind).bytes_le + uuid.UUID(int=0x1000 + i).bytes_le
                                         + struct.pack('<QQQ', first, last, 0))

    def header(me, other, table):
        h = bytearray(struct.pack('<8sIIIIQQQQ16sQIII', b'EFI PART', 0x10000, 92, 0, 0, me, other, 34,
                                  total - 34, uuid.UUID(int=0x2000).bytes_le, table, 128, 128,
                                  zlib.crc32(entries)))
        h[16:20] = struct.pack('<I', zlib.crc32(h))
        return bytes(h)

    with open(image, 'wb') as f:
        f.truncate(total * 512)
        mbr = bytearray(512)
        mbr[446:462] = struct.pack('<B3sB3sII', 0, b'\0\2\0', 0xee, b'\xff\xff\xff', 1, total - 1)
        mbr[510:] = b'\x55\xaa'
        f.write(mbr)
        f.write(header(1, total - 1, 2).ljust(512, b'\0') + entries)
        f.seek((total - 33) * 512)
        f.write(entries + header(total - 1, 1, total - 33).ljust(512, b'\0'))


def make_disk(image, kind):
    root = ROOTS[kind]
    gpt(image, root)
    tree = work / 'tree'
    shutil.rmtree(tree, ignore_errors=True)
    (tree / 't').mkdir(parents=True)
    extra = ['-J', 'size=16'] if kind != 'ext2' else []
    run('mke2fs', '-q', '-F', '-t', kind, '-O', FEATURES[kind], '-b', '4096', '-L', 'pax-root', *extra,
        '-d', tree, '-E', f'offset={root * 512}', image, ROOT_SECTORS // 8)


def make_iso(iso):
    limine = next((Path(os.environ['PAX_CACHE'])).glob('limine-*/limine')).parent
    top = work / 'iso'
    shutil.rmtree(top, ignore_errors=True)
    for d in ('boot/limine', 'EFI/BOOT', 'pax'):
        (top / d).mkdir(parents=True)
    (work / 'pax-run').write_text('/bin/finish-mount\n')
    run(repo / 'tools/mkinitramfs', top / 'boot/initramfs.cpio', f'/bin/finish-mount={witness}:755',
        f'/etc/pax-run={work}/pax-run:644')
    shutil.copy(kernel, top / 'boot/pax')
    (top / 'pax/install-targets').write_text(f'model={MODEL} serial={SERIAL}\n')
    (top / 'boot/limine/limine.conf').write_text(
        'timeout: 0\nquiet: yes\n\n/PAX finish\n    protocol: limine\n    path: boot():/boot/pax\n'
        '    cmdline: quiet pax.upgrade\n    module_path: boot():/boot/initramfs.cpio\n'
        '    module_path: boot():/pax/install-targets\n')
    for name in ('limine-bios.sys', 'limine-bios-cd.bin', 'limine-uefi-cd.bin'):
        shutil.copy(limine / name, top / 'boot/limine' / name)
    shutil.copy(limine / 'BOOTX64.EFI', top / 'EFI/BOOT/BOOTX64.EFI')
    run('xorriso', '-as', 'mkisofs', '-R', '-r', '-J', '-b', 'boot/limine/limine-bios-cd.bin', '-no-emul-boot',
        '-boot-load-size', '4', '-boot-info-table', '--efi-boot', 'boot/limine/limine-uefi-cd.bin',
        '-efi-boot-part', '--efi-boot-image', '--protective-msdos-label', top, '-o', iso)
    run(limine / 'limine', 'bios-install', iso)


def disk_args(image):
    # ide.0 holds the boot CD-ROM: one unit a port on q35.
    return ['-drive', f'file={image},if=none,id=d0,format=raw',
            '-device', f'ide-hd,bus=ide.1,drive=d0,model={MODEL},serial={SERIAL}']


def marked(text, marker):
    """Whether the serial text holds `marker` as a whole line's end (PAX ends a line in CR LF)."""
    return re.search(re.escape(marker) + r'\r?\n', text) is not None


def explain(serial):
    """What a boot that missed its mark left: its last 20 serial lines, and what QEMU said."""
    for path, count in ((serial, 20), (Path(f'{serial}.qemu.log'), 5)):
        lines = path.read_text(errors='replace').splitlines() if path.exists() else []
        print(f'--- {path.name}: {len(lines)} lines, the last {min(count, len(lines))}:')
        for line in lines[-count:]:
            print(f'  | {line.rstrip()[:240]}')


def cut(image, iso, serial, marker):
    """Boot, and kill QEMU (its own recorded pid) the moment the serial line `marker` appears."""
    pidfile = serial.with_suffix('.pid')
    pidfile.unlink(missing_ok=True)
    child = subprocess.Popen([str(a) for a in [repo / 'tools/qemu-run', '--firmware', 'bios', '--serial', serial,
                              '--timeout', '120', iso, '--', '-m', '1G', '-pidfile', pidfile, *disk_args(image)]],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    seen = False
    while child.poll() is None:
        text = serial.read_bytes().decode(errors='replace') if serial.exists() else ''
        if marked(text, marker):
            seen = True
            break
        if 'FAIL ' in text or 'PANIC' in text:
            break
        time.sleep(0.01)
    if child.poll() is None:
        os.kill(int(pidfile.read_text()), signal.SIGKILL)
    child.wait()
    if not seen:
        print(f'missed "{marker}" (qemu-run exit {child.returncode})')
        explain(serial)
    return seen


def facts(serial):
    text = serial.read_text(errors='replace')
    return [line.strip() for line in text.splitlines()
            if any(w in line for w in ('/mnt/target', 'recover', 'cleanly', 'FAIL ', 'PASS ', 'PANIC', 'ext2: ',
                                       'ext3: ', 'ext4: '))]


def main():
    iso = work / 'finish.iso'
    make_iso(iso)
    failed = 0
    for kind in ROOTS:
        for label, marker in (('early', 'CUT renamed 3'), ('middle', 'CUT renamed 117'),
                              ('writing', 'CUT junk 32')):
            row = f'{kind}-{label}'
            image = work / f'{row}.img'
            make_disk(image, kind)
            first, second = work / f'{row}.cut.log', work / f'{row}.finish.log'
            if not cut(image, iso, first, marker):
                print(f'FAIL {row}: the first boot never reached its cut')
                failed += 1
                continue
            halted = subprocess.run([str(a) for a in [repo / 'tools/qemu-halt', '--firmware', 'bios', '--serial',
                                     second, '--timeout', '150', '--elf', kernel, '--marker', 'halt|PANIC .*',
                                     *[x for arg in ['-m', '1G', *disk_args(image)] for x in ('--qemu', arg)], iso]],
                                    capture_output=True).returncode
            seen = facts(second)
            for line in seen:
                print(f'{row}| {line}')
            ok = halted == 0 and any(l.startswith('PASS finish-mount') for l in seen)
            if not ok:
                print(f'{row}: the second boot missed its mark (qemu-halt exit {halted})')
                explain(second)
            offset = ROOTS[kind] * 512
            check = subprocess.run(['e2fsck', '-fn', f'{image}?offset={offset}'], capture_output=True, text=True)
            print(f'{row}| e2fsck -fn exit {check.returncode}')
            for line in check.stdout.splitlines()[:12]:
                print(f'{row}|   {line}')
            # A full repair of a copy must not take a finished file away.
            copy = work / f'{row}.fsck.img'
            run('cp', '--sparse=always', image, copy)
            repair = subprocess.run(['e2fsck', '-fy', f'{copy}?offset={offset}'], capture_output=True, text=True)
            print(f'{row}| e2fsck -fy exit {repair.returncode}')
            lost = []
            for i in range(240):
                got = subprocess.run(['debugfs', '-R', f'cat /t/d{i % 3}/f{i}', f'{copy}?offset={offset}'],
                                     capture_output=True).stdout
                if not got.startswith(f'new {i}\n'.encode()) or len(got) != len(f'new {i}\n') << 11:
                    lost.append(i)
            copy.unlink()
            if lost:
                print(f'{row}| after e2fsck -fy not new: {len(lost)} files, first {lost[:5]}')
            ok = ok and not lost and repair.returncode in (0, 1)
            print(f'{"PASS" if ok else "FAIL"} {row}', flush=True)
            failed += not ok
            if ok:
                image.unlink()
    print(f'{"FAIL" if failed else "PASS"} finish-mount: {9 - failed} of 9 cuts finished')
    sys.exit(1 if failed else 0)


if sys.argv[1:2] == ['--mark']:
    log, marker = Path(sys.argv[2]), sys.argv[3]
    found = log.exists() and marked(log.read_bytes().decode(errors='replace'), marker)
    print(f'{"found" if found else "missed"} "{marker}" in {log}')
    if not found:
        explain(log)
    sys.exit(0 if found else 1)
main()
