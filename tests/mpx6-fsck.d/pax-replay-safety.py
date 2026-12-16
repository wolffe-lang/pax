#!/usr/bin/env python3
"""PAX-journal-self-ind: the checker run by PAX refuses replay-safety.py's self-ind log as it does on Linux.

    pax-replay-safety.py REPO KERNEL CHECKER SAFETY_WORK

SAFETY_WORK is replay-safety.py's ext3 WORK, which keeps self-ind.img (a log whose committed transaction writes
an ordinary block, then the journal inode's single indirect block) and its sha256. One boot of the console
kernel (KERNEL, tools/build-kernel's kmain_console.elf) runs `/bin/fsck.ext2 -fy /dev/vda` from its run list,
with a copy of that image as its only disk and nothing mounted. The row passes when the checker exits 4,
prints "journal tag overwrites journal", never prints "Journal recovery complete", and the copy is then the
same bytes, length included, as the image was.
"""
import hashlib
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import time

ROW = 'PAX-journal-self-ind'
EXIT = re.compile(r'fsck\.ext2 pid 1 exit_group (\d+)')

repo, kernel, checker, safety = (Path(a).resolve() for a in sys.argv[1:5])
here = Path(__file__).resolve().parent
work = safety / 'pax'


def run(argv, log):
    p = subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (work / log).write_bytes(p.stdout)
    return p


def boot(image):
    runlist, fstab = work / 'pax-run', work / 'fstab'
    runlist.write_text('/bin/fsck.ext2 -fy /dev/vda\n')
    fstab.write_text('# nothing is mounted\n')
    cpio, iso = work / 'initramfs.cpio', work / 'boot.iso'
    p = run([repo / 'tools/mkinitramfs', cpio, '/bin/fsck.ext2=%s:755' % checker, '/etc/pax-run=%s:644' % runlist,
             '/etc/fstab=%s:644' % fstab], 'cpio.log')
    assert p.returncode == 0, ('mkinitramfs', p.stdout[-400:])
    p = run([repo / 'tools/mkimage', '--conf', repo / 'boot/limine-initramfs.conf', '--add', cpio, 'initramfs.cpio',
             kernel, iso], 'iso.log')
    assert p.returncode == 0, ('mkimage', p.stdout[-400:])
    serial, sock = work / 'self-ind.serial', str(work / 'qmp.sock')
    serial.write_bytes(b'')
    cmd = [repo / 'tools/qemu-run', '--accel', 'auto', '--firmware', 'bios', '--serial', serial, '--timeout', '300',
           '--drive', image, iso, '--', '-m', '512M', '-qmp', 'unix:%s,server=on,wait=off' % sock]
    q = subprocess.Popen([str(x) for x in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    quit_qmp = runpy.run_path(str(here / 'monitor.py'))['quit_qmp']
    start, ended = time.monotonic(), False
    try:
        while time.monotonic() - start < 240 and q.poll() is None:
            if b'\nhalt\n' in serial.read_bytes().replace(b'\r', b''):
                ended = True
                break
            time.sleep(0.5)
    finally:
        if q.poll() is None:
            try:
                quit_qmp(sock, str(work / 'qmp.log'))
            except Exception:
                q.kill()
        try:
            out, _ = q.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            q.kill()
            out, _ = q.communicate(timeout=60)
        (work / 'runner.log').write_bytes(out or b'')
    text = serial.read_text(errors='replace').replace('\r', '')
    assert ended, ('no halt', text.strip().splitlines()[-6:])
    return text


def main():
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    image = work / 'self-ind.img'
    try:
        source = safety / 'self-ind.img'
        want = (safety / 'self-ind.sha256').read_text().split()[0]
        before = source.read_bytes()
        assert hashlib.sha256(before).hexdigest() == want, ('self-ind.img is not the image replay-safety.py made',)
        shutil.copyfile(source, image)
        text = boot(image)
        meta = Path(str(work / 'self-ind.serial') + '.meta')
        accel = [l for l in (meta.read_text().splitlines() if meta.exists() else []) if l.startswith('accel:')]
        codes = EXIT.findall(text)
        intact = image.read_bytes() == before
        named = 'journal tag overwrites journal' in text
        claimed = 'Journal recovery complete' in text
        why = set()
        if not intact:
            why.add('written')
        if claimed:
            why.add('claimed')
        if not named:
            why.add('unnamed')
        if codes != ['4']:
            why.add('status')
        row = {'case': ROW, 'pass': not why, 'why': sorted(why), 'status': codes, 'intact': intact, 'named': named,
               'claimed': claimed, 'accel': accel, 'bytes': len(before)}
    except Exception as e:  # every failure is this row's FAIL, never a silent stop
        row = {'case': ROW, 'pass': False, 'why': ['setup'], 'error': repr(e)[:600]}
    finally:
        image.unlink(missing_ok=True)
    (work / 'results.json').write_text(json.dumps([row], indent=2) + '\n')
    print(('PASS ' if row['pass'] else 'FAIL ') + ROW + ': ' + json.dumps(row), flush=True)
    return 0 if row['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
