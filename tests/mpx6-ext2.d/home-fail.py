#!/usr/bin/env python3
"""#599: a /home that cannot be mounted must fail where programs can see it, not be replaced by memory.

    home-fail.py REPO KERNEL WORK

KERNEL is the console kernel (tools/build-kernel's kmain_console.elf). Each row is one boot: the initramfs holds
the row's /etc/fstab and homeprobe (built here, static) as the run list's one command; a disk, when the row has
one, is a fresh 32 MiB ext2 volume made by mke2fs and checked clean by e2fsck -fn. A present disk that fails is
made deterministically: QEMU's blkdebug answers every read of the group descriptor block (sector 8, which only the
mount reads; the disk's own probe reads block 0) with EIO, so no host timing decides it. homeprobe prints, on the serial line, /proc/pax-fstab's lines, a create and a mkdir below /home (a
scripted writer, run before any login) and a listing of /.

Rows predicted RED on the unchanged kernel, then green:
  HOME-present-bad          `/dev/vda /home ext2 defaults`, the disk present, its descriptors unreadable (EIO):
                            /proc/pax-fstab says `/home /dev/vda failed vda -5`; the create and the mkdir below
                            /home fail with EIO (5): nothing is written to memory in /home's place
  HOME-present-bad-nofail   the same with nofail: a present device that fails is not an optional absence
  HOME-missing-required     no disk for that line: `/home /dev/vda absent`; create and mkdir fail with EIO
  HOME-status               /home mounted and a required /mnt/x with no disk: `/home /dev/vda mounted vda` and
                            `/mnt/x /dev/vdb absent`, one line each
Controls, green before and after (what must not change):
  HOME-mounted              a good disk: the create lands on the disk (debugfs reads it back), the mkdir succeeds
  HOME-optional-unguarded   `nofail` and no disk (the diskless playground): create and mkdir succeed, in memory
  HOME-unconfigured         no /home line, no disk: create and mkdir succeed
  HOME-other-fails          /home mounted, a required /mnt/x with no disk: /home's create lands on its disk
  HOME-ls-root              HOME-present-bad's boot: a listing of / succeeds and shows home
Each prints `PASS <row>: {json}` or `FAIL <row>: {json}` with `why`. Not yet here (next): root's shell and the
recovery session through the shipped login, a deferred USB /home, the visible wording, and quiet boots.
"""
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import time

repo, kernel, work = (Path(a).resolve() for a in sys.argv[1:4])
here = Path(__file__).resolve().parent
EIO = 5
GD_READ = ('[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "8"\nimmediately = "off"\n')
results = []


def run(argv, log=None):
    argv = [str(x) for x in argv]
    if argv[0] in ('mke2fs', 'e2fsck', 'debugfs') and os.environ.get('PAX_E2FS_NATIVE') != '1':
        argv = [str(repo / 'tools/e2fs'), str(Path(argv[-1]).parent), *argv]
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if log:
        (work / log).write_bytes(p.stdout)
    return p


def disk(name):
    path = work / (name + '.img')
    with path.open('wb') as f:
        f.truncate(32 << 20)
    p = run(['mke2fs', '-q', '-F', '-t', 'ext2', '-b', '4096', '-L', 'pax-home', path], name + '.mke2fs.log')
    assert p.returncode == 0, ('mke2fs', p.stdout[-300:])
    p = run(['e2fsck', '-fn', path], name + '.fresh.log')
    assert p.returncode == 0, ('e2fsck -fn on the fresh disk', p.stdout[-300:])
    return path


def boot(name, fstab, drives, rule=None):
    """One boot; the probe's PROBE lines as a dict (key: the word after PROBE, value: the rest)."""
    d = work / name
    d.mkdir()
    (d / 'fstab').write_text(fstab)
    (d / 'pax-run').write_text('/bin/homeprobe\n')
    cpio, iso = d / 'initramfs.cpio', d / 'boot.iso'
    p = run([repo / 'tools/mkinitramfs', cpio, '/bin/', '/etc/', '/home/', '/mnt/', '/mnt/x/',
             '/bin/homeprobe=%s:755' % (work / 'homeprobe'),
             '/etc/pax-run=%s:644' % (d / 'pax-run'), '/etc/fstab=%s:644' % (d / 'fstab')], name + '.cpio.log')
    assert p.returncode == 0, ('mkinitramfs', p.stdout[-300:])
    p = run([repo / 'tools/mkimage', '--conf', repo / 'boot/limine-initramfs.conf', '--add', cpio, 'initramfs.cpio',
             kernel, iso], name + '.iso.log')
    assert p.returncode == 0, ('mkimage', p.stdout[-300:])
    serial, sock = d / 'serial.txt', str(d / 'qmp.sock')
    serial.write_bytes(b'')
    cmd = [repo / 'tools/qemu-run', '--accel', 'auto', '--firmware', 'bios', '--serial', serial, '--timeout', '300']
    for drive in drives:
        cmd += ['--drive', drive]
    cmd += [iso, '--', '-m', '512M', '-qmp', 'unix:%s,server=on,wait=off' % sock]
    if rule:
        cfg = d / 'blkdebug.cfg'
        cfg.write_text(rule)
        cmd += ['-set', 'drive.d0.file=blkdebug:%s:%s' % (cfg, drives[0])]
    q = subprocess.Popen([str(x) for x in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    quit_qmp = runpy.run_path(str(here.parent / 'mpx6-fsck.d/monitor.py'))['quit_qmp']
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
                quit_qmp(sock, str(d / 'qmp.log'))
            except Exception:
                q.kill()
        try:
            out, _ = q.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            q.kill()
            out, _ = q.communicate(timeout=60)
        (d / 'runner.log').write_bytes(out or b'')
    text = serial.read_text(errors='replace').replace('\r', '')
    assert ended and 'PROBE DONE' in text, ('no probe report and halt', text.strip().splitlines()[-6:])
    probe = {'fstab-lines': []}
    for line in text.splitlines():
        m = re.match(r'PROBE (\S+) ?(.*)$', line)
        if m and m[1] == 'fstab-line':
            probe['fstab-lines'].append(m[2])
        elif m:
            probe[m[1]] = m[2]
    probe['fstab-log'] = [l for l in text.splitlines() if l.startswith('fstab:')]
    return probe


def errno_of(probe, key):
    m = re.match(r'errno=(-?\d+)', probe.get(key, ''))
    return int(m[1]) if m else None


def verdict(row, why, **fields):
    r = {'case': row, 'pass': not why, 'why': sorted(why), **fields}
    results.append(r)
    print(('PASS ' if r['pass'] else 'FAIL ') + row + ': ' + json.dumps(r), flush=True)


def guarded(row, probe, line):
    """A failed required /home: its status line, and both writes refused with EIO."""
    why = set()
    if line not in probe['fstab-lines']:
        why.add('status')
    if errno_of(probe, 'create') != EIO or errno_of(probe, 'mkdir') != EIO:
        why.add('written')
    verdict(row, why, create=errno_of(probe, 'create'), mkdir=errno_of(probe, 'mkdir'), lines=probe['fstab-lines'],
            log=probe['fstab-log'])


def usable(row, probe, image=None):
    """/home usable as today: create and mkdir succeed (and land on the disk when there is one)."""
    why = set()
    if errno_of(probe, 'create') != 0 or errno_of(probe, 'mkdir') != 0:
        why.add('refused')
    landed = None
    if image is not None:
        p = run(['debugfs', '-R', 'cat /probe-written', image], row + '.debugfs.log')
        landed = p.returncode == 0 and p.stdout.endswith(b'x')
        if not landed:
            why.add('lost')
    verdict(row, why, create=errno_of(probe, 'create'), mkdir=errno_of(probe, 'mkdir'), landed=landed)


def row(name, body):
    try:
        body()
    except Exception as e:  # every failure is this row's FAIL, never a silent stop
        verdict(name, {'setup'}, error=repr(e)[:600])


def main():
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    p = subprocess.run(['cc', '-static', '-O2', '-Wall', '-Wextra', '-Werror', '-o', str(work / 'homeprobe'),
                        str(here / 'homeprobe.c')], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert p.returncode == 0, ('cc homeprobe', p.stdout.decode(errors='replace'))
    home = '/dev/vda\t/home\text2\tdefaults\t0\t2\n'
    nofail = '/dev/vda\t/home\text2\tdefaults,nofail\t0\t2\n'
    other = home + '/dev/vdb\t/mnt/x\text2\tdefaults\t0\t2\n'
    bad = {}

    def present_bad():
        bad['probe'] = boot('HOME-present-bad', home, [disk('present-bad')], GD_READ)
        guarded('HOME-present-bad', bad['probe'], '/home /dev/vda failed vda -5')
    row('HOME-present-bad', present_bad)
    row('HOME-present-bad-nofail', lambda: guarded('HOME-present-bad-nofail', boot(
        'HOME-present-bad-nofail', nofail, [disk('present-bad-nofail')], GD_READ), '/home /dev/vda failed vda -5'))
    row('HOME-missing-required', lambda: guarded('HOME-missing-required', boot('HOME-missing-required', home, []),
                                                 '/home /dev/vda absent'))

    def ls_root():
        probe = bad.get('probe') or boot('HOME-ls-root', home, [disk('ls-root')], GD_READ)
        ok = probe.get('ls-root', '').startswith('errno=0') and probe.get('ls-root', '').endswith('home=1')
        verdict('HOME-ls-root', set() if ok else {'refused'}, ls=probe.get('ls-root'))
    row('HOME-ls-root', ls_root)

    def mounted():
        image = disk('mounted')
        usable('HOME-mounted', boot('HOME-mounted', home, [image]), image)
    row('HOME-mounted', mounted)
    row('HOME-optional-unguarded', lambda: usable('HOME-optional-unguarded', boot('HOME-optional-unguarded', nofail, [])))
    row('HOME-unconfigured', lambda: usable('HOME-unconfigured', boot('HOME-unconfigured', '# no /home line\n', [])))
    seen = {}

    def other_fails():
        image = disk('other-fails')
        seen['probe'] = boot('HOME-other-fails', other, [image])
        usable('HOME-other-fails', seen['probe'], image)
    row('HOME-other-fails', other_fails)

    def status():
        probe = seen.get('probe') or boot('HOME-status', other, [disk('status')])
        want = ['/home /dev/vda mounted vda', '/mnt/x /dev/vdb absent']
        missing = [w for w in want if w not in probe['fstab-lines']]
        verdict('HOME-status', {'status'} if missing else set(), missing=missing, lines=probe['fstab-lines'])
    row('HOME-status', status)
    for img in work.glob('*.img'):
        img.unlink()
    (work / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    failed = [r['case'] for r in results if not r['pass']]
    print('home-fail: %d pass, %d fail' % (len(results) - len(failed), len(failed)), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
