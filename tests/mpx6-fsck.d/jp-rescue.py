#!/usr/bin/env python3
"""#604's JP-rescue: an ext3 root whose log is damaged, from the rescue entry, then from the normal one.

    jp-rescue.py REPO WORK FIRMWARES [ROW]     (as rescue.py: WORK holds kernel/, bin/fsck.ext2 and bore/)

ROW (default JP-rescue) names the printed rows and the work directory, WORK/ROW in lower case: the suite's
JP-rescue-late runs this file again, under a stand-in engine (engine-late-stderr).

The disk is tools/mkdisk's GPT disk with an ext3 root (its default) whose log tools/mkjournal writes on partition 2:
one committed transaction whose descriptor has no LAST_TAG, its one tag on /etc/motd's first block
(notes/ext3-replay.md, C7). The rescue entry (rescue.py's: `root=/dev/vda9`, the fsck.ext2 archive kept in memory,
its /etc/pax-run `/bin/fsck.ext2 -fy /dev/vda2`) must leave partition 2 byte for byte as it was, fsck.ext2 exiting 4:
today's fsck.ext2 refuses such a log, with no line (pax#606), and has no way to clear it. Then the normal entry
(`root=/dev/vda2 rw`, no initramfs) must still be refused: an `ext2: refused: vda2` line and the named root panic,
partition 2 still as it was, needs_recovery kept. Prints `PASS JP-rescue FW: ...` or `FAIL JP-rescue FW: ...` at
column 0. Exit 0 when every firmware held, 1 otherwise.
"""
from pathlib import Path
import hashlib
import struct
import subprocess
import sys

repo, work, firmwares = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].split(',')
row = sys.argv[4] if len(sys.argv) > 4 else 'JP-rescue'
r = work / row.lower()
r.mkdir(parents=True, exist_ok=True)
kernel = work / 'kernel/kmain_console.elf'
P2 = 135168 * 512  # partition 2's first byte (tools/mkdisk's GPT layout; rescue.py's partition())


def run(argv, log):
    p = subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (r / log).write_bytes(p.stdout)
    if p.returncode != 0:
        raise RuntimeError(f'{list(map(str, argv))} exit {p.returncode}: {p.stdout.decode(errors="replace")[-400:]}')
    return p.stdout.decode(errors='replace')


def partition(image, out):
    with image.open('rb') as src, out.open('wb') as dst:
        src.seek(P2)
        size = ((image.stat().st_size // 512 - 34 - 135168) // 8) * 4096
        for _ in range(size // 4096):
            dst.write(src.read(4096))
    return out


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def recovering(part):
    with part.open('rb') as f:
        f.seek(1024 + 0x60)
        return bool(struct.unpack('<I', f.read(4))[0] & 0x4)


def configure(image, conf):
    run([repo/'tools/disktools', r, 'mcopy', '-o', '-i', str(image) + '@@2097152', conf, '::/boot/limine/limine.conf'],
        image.stem + '.select.log')


def boot(image, serial):
    """The disk's entry to its halt or its panic: the serial's text, carriage returns removed."""
    p = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', fw, '--serial', str(serial), '--timeout', '300',
                        '--qemu', '-m', '--qemu', '512M', '--elf', str(kernel), '--marker', 'halt|PANIC .*',
                        '--boot-disk', str(image)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (Path(str(serial) + '.verdict')).write_bytes(p.stdout)
    return serial.read_text(errors='replace').replace('\r', '') if serial.exists() else ''


(r / 'motd').write_text('px604: /etc/motd on a root whose log is damaged\n')
(r / 'root.run').write_text('/bin/cat /etc/motd\n')
(r / 'rescue.run').write_text('/bin/fsck.ext2 -fy /dev/vda2\n')
(r / 'root.conf').write_text('timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
                             '    cmdline: root=/dev/vda2 rw\n')
(r / 'rescue.conf').write_text('timeout: 0\nquiet: yes\n/PAX rescue\n    protocol: limine\n    path: boot():/boot/pax\n'
                               '    cmdline: root=/dev/vda9\n    module_path: boot():/boot/initramfs.cpio\n')
run([repo/'tools/mkinitramfs', r/'root.cpio', '/bin/cat=' + str(work/'bore/cat') + ':755',
     '/etc/motd=' + str(r/'motd') + ':644', '/etc/pax-run=' + str(r/'root.run') + ':644',
     '/etc/fstab=' + str(repo/'user/fstab-root') + ':644'], 'root-cpio.log')
run([repo/'tools/mkinitramfs', r/'rescue.cpio', '/bin/fsck.ext2=' + str(work/'bin/fsck.ext2') + ':755',
     '/etc/pax-run=' + str(r/'rescue.run') + ':644'], 'rescue-cpio.log')
run([repo/'tools/mkdisk', '--gpt', '--kernel', kernel, '--root', r/'root.cpio', '--initramfs', r/'rescue.cpio',
     '--conf', r/'root.conf', '256M', r/'base.img'], 'disk.log')
p2 = partition(r/'base.img', r/'base.p2')
# The block from debugfs's stdout alone: the engine forwards stdout and stderr (the banner) with no order between
# them, so a merged read may end with the banner (#758). Exactly one decimal word, or a FAIL line.
bmap = subprocess.run([str(repo/'tools/e2fs'), str(r), 'debugfs', '-R', 'bmap /etc/motd 0', str(p2)],
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
(r / 'motd-bmap.log').write_bytes(bmap.stdout)
(r / 'motd-bmap.err').write_bytes(bmap.stderr)
words = bmap.stdout.decode(errors='replace').split()
if bmap.returncode != 0 or len(words) != 1 or not (words[0].isascii() and words[0].isdigit()):
    for fw in firmwares:
        print(f'FAIL {row} {fw}: debugfs bmap answered {bmap.stdout[:80]!r} (exit {bmap.returncode}, '
              f'stderr {bmap.stderr[:80]!r})', flush=True)
    sys.exit(1)
motd = words[0]
(r / 'c7.spec').write_text(f'start 1 1\ntx\nwrite {motd} 6a\nnolast\ncommit\nrecover\n')
run(['python3', '-I', repo/'tools/mkjournal', r/'base.img', '--offset', str(P2), r/'c7.spec'], 'mkjournal.log')

failed = False
for fw in firmwares:
    image = r / (fw + '.img')
    image.write_bytes((r/'base.img').read_bytes())
    before = digest(partition(image, r/(fw + '.before.p2')))
    why = []
    configure(image, r/'rescue.conf')
    text = boot(image, r/(fw + '.rescue.serial'))
    if 'fsck.ext2 pid 1 exit_group 4' not in text:
        why.append('the rescue: no fsck.ext2 exit 4 (' + next((l for l in text.splitlines() if 'fsck.ext2' in l), 'no line')[:120] + ')')
    if digest(partition(image, r/(fw + '.rescued.p2'))) != before:
        why.append('the rescue changed partition 2')
    configure(image, r/'root.conf')
    text = boot(image, r/(fw + '.root.serial'))
    if not any(l.startswith('ext2: refused: vda2') for l in text.splitlines()):
        why.append('the normal entry: no ext2: refused: vda2 line')
    if 'PANIC root: no root file system' not in text:
        why.append('the normal entry: no root panic (' + next((l for l in text.splitlines() if l.startswith('root: ')), 'no root: line')[:120] + ')')
    after = partition(image, r/(fw + '.after.p2'))
    if digest(after) != before:
        why.append('partition 2 changed')
    if not recovering(after):
        why.append('needs_recovery cleared')
    if why:
        failed = True
        print(f'FAIL {row} {fw}: ' + '; '.join(why), flush=True)
    else:
        print(f'PASS {row} {fw}: fsck.ext2 refused the damaged log (exit 4, partition 2 as it was); the normal '
              'entry still refused by name, the root panic; needs_recovery kept', flush=True)
sys.exit(1 if failed else 0)
