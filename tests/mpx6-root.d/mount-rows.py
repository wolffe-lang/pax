#!/usr/bin/env python3
"""Guest tests for the two commands. No host mounts, no shell, disposable file-backed devices.

mount-rows.py KERNEL WORK BIN [--firmware bios|uefi] [--only ROW ...]
BIN contains mount and umount. A missing command really does exec and return 127 in
our guest, so the same tests can run before the commands have been added.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOLS = ROOT / 'tools'
ROWS = ('FSTAB-parity', 'M01-list', 'M02-direct', 'M03-types', 'M04-ro', 'M05-table',
        'M06-nofail', 'M07-user', 'M08-busy', 'M09-clean', 'M14-errors')
V, M, U = '/dev/vda', '/mnt', '<unknown>'
LABEL = 'ABCDEFGHIJKLMNOP'
BOOT = (f' \t # comment\n\nLABEL={LABEL}\t/mnt  ext2 rw,ro,nosuid,nodev,noexec,sync,async,other,extra 0 2\n'
        'tmpfs /mem tmpfs mode=750,nosuid\n/dev/vdz /opt ext2 nofail\n'
        'vdy /req ext2\n/dev/vdz /bad unknown defaults\n/dev/vdb /short')
STATUS = (f'/mnt LABEL={LABEL} mounted vda\n/mem tmpfs mounted\n/opt /dev/vdz absent-optional\n'
          '/req vdy absent\n/bad /dev/vdz refused\n/short /dev/vdb refused\n')
USAGE = {'mount': 'usage: mount [-t TYPE] [-o ro,rw,nofail] [--] [[DEVICE] DIR]\n',
         'umount': 'usage: umount [--] DIR\n'}


class Case:
    def __init__(self):
        self.steps = []

    def do(self, *argv, rc=0, out='', err=''):
        self.steps.append((argv, rc, out, err))

    def call(self, *args, cmd='mount', user=False, rc=0, out='', err=''):
        self.do('user' if user else 'root', '/bin/' + cmd, *args, rc=rc, out=out, err=err)

    def no(self, reason, *args, dev=V, point=M, cmd='mount', user=False, rc=1):
        err = f'{cmd}: {dev} on {point}: {reason}\n' + (USAGE[cmd] if rc == 2 else '')
        self.call(*args, cmd=cmd, user=user, rc=rc, err=err)

    def off(self, path=M):
        self.call(path, cmd='umount')

    def table(self, text):
        self.do('table', '/etc/fstab', text.encode().hex())

    def listing(self, *extra, user=False):
        self.do('read', '/proc/self/mounts', out=('table', extra))
        self.call(user=user, out=('formatted', extra))

    def plan(self):
        return ''.join('\t'.join(v) + '\n' for v, *_ in self.steps)

    def judge(self, log):
        lines = [s for s in log.splitlines() if s.startswith('DRIVER ')]
        assert len(lines) == len(self.steps)+1 and lines[-1] == f'DRIVER done {len(self.steps)}', lines[-2:]
        table = ''
        failures = []
        for n, (argv, rc, out, err) in enumerate(self.steps, 1):
            match = re.fullmatch(r'DRIVER (\d+) (\d+) ([0-9a-f]*) ([0-9a-f]*)\.', lines[n-1])
            assert match and int(match[1]) == n, lines[n-1]
            got = (int(match[2]), bytes.fromhex(match[3]).decode(), bytes.fromhex(match[4]).decode())
            if isinstance(out, tuple):
                action, extra = out
                if action == 'table':
                    table = got[1]
                    base = table.splitlines()
                    if len(base) != 4+len(extra) or base[4:] != list(extra):
                        failures.append(f'{n} proc mounts: got {base[4:]!r}, want {list(extra)!r}')
                    assert [line.split()[1] for line in base[:4]] == ['/', '/dev', '/proc', '/sys'], base
                    assert all(len(line.split()) == 6 and line.endswith(' 0 0') for line in base)
                    out = table
                else:
                    out = ''.join(f'{dev} on {path} type {typ} ({opts})\n' for dev, path, typ, opts, _, _ in
                                  (s.split() for s in table.splitlines()))
            if got != (rc, out, err):
                failures.append(f'{n} {str(argv)[:110]}: got {got!r}, want {(rc,out,err)!r}')
        assert not failures, failures[:3]


def plan(row):
    c = Case()
    if row == 'FSTAB-parity':
        c.do('read', '/proc/pax-fstab', out=STATUS)
        c.do('read', '/proc/self/mounts', out=('table', (
            f'{V} /mnt ext2 ro,nosuid,nodev,noexec,relatime 0 0', 'tmpfs /mem tmpfs rw,nosuid,relatime,mode=750 0 0')))
        c.do('write', '/mnt/x', 'x', rc=30)
        c.do('write', '/opt/x', 'x')
        for point in ('req', 'bad', 'short'):
            c.do('write', '/' + point + '/x', 'x', rc=5)
    elif row == 'M01-list':
        c.listing()
        c.do('mkdir', '/mnt a')
        c.call(V, '/mnt a')
        c.listing('/dev/vda /mnt\\040a ext2 rw,relatime 0 0', user=True)
        c.off('/mnt a')
        c.listing(user=True)
    elif row == 'M02-direct':
        c.call('-o', 'ro,rw', V, M)
        c.do('write', '/mnt/n', 'original')
        c.no('device or mount point busy', V, M)
        c.off()
        c.no('not mounted', M, cmd='umount', dev=U)
        c.call('-t', 'ext2', '--', V, M)
        c.do('read', '/mnt/n', out='original')
        c.off()
    elif row == 'M03-types':
        c.no('invalid or unsupported ext3 file system', '-t', 'ext3', V, M)
        for disk, typ, mode in [('/dev/vdb', 'ext3', 'rw'), ('/dev/vdc', 'ext4', 'ro')]:
            for opts in [[], ['-t', typ]]:
                c.call(*opts, disk, M)
                c.listing(f'{disk} /mnt {typ} {mode},relatime 0 0')
                c.off()
        c.no('read-only tmpfs is not supported', '-t', 'tmpfs', '-o', 'ro', 'tmpfs', M, dev='tmpfs')
        c.call('-t', 'tmpfs', 'tmpfs', M)
        c.do('write', '/mnt/file', 'present')
        c.no('volume is busy', M, cmd='umount', dev='tmpfs')
        c.do('rm', '/mnt/file')
        c.off()
    elif row == 'M04-ro':
        c.call('-o', 'rw', '-o', 'ro', V, M)
        c.listing(f'{V} /mnt ext2 ro,relatime 0 0')
        c.do('write', '/mnt/no', 'no', rc=30)
        c.off()
    elif row == 'M05-table':
        spec = 'LABEL=' + LABEL
        c.table(f'\t# a comment\n\n{spec}\t/mnt  ext2\tdefaults,rw,ro,nosuid 0 2\n')
        c.no('read-only in /etc/fstab', '-o', 'ro,rw', M, dev=spec)
        c.no('type differs from /etc/fstab', '-t', 'ext3', M, dev=spec)
        c.call('-o', 'rw,ro', M)
        c.listing(f'{V} /mnt ext2 ro,nosuid,relatime 0 0')
        c.off()
        c.table('vda /mnt ext2 ro,rw')
        c.call(M)
        c.do('write', '/mnt/rw', 'rw')
        c.off()
        c.table(f'{V} /mnt ext2\n')
        c.call('-o', 'ro', M)
        c.do('write', '/mnt/f', 'no', rc=30)
        c.off()
        # EOF is a successful end of input even on an empty file or
        # exactly at the page boundary. The next byte is a refusal.
        entry = f'\n{V} /mnt ext2 ro'
        c.table('#'*(4096-len(entry))+entry)
        c.call(M)
        c.do('write', '/mnt/page', 'no', rc=30)
        c.off()
        for text, reason, dev in [('', 'no entry in /etc/fstab', U),
                                  ('/dev/vdz /other ext2', 'no entry in /etc/fstab', U),
                                  (f'{V} /mnt ext2\n'*2, 'more than one entry in /etc/fstab', V),
                                  (f'{V} /mnt', 'invalid entry in /etc/fstab', V),
                                  (f'{V} /mnt ext2 noexec', 'unsupported option noexec', V),
                                  ('UUID=abc /mnt ext2', 'invalid device', 'UUID=abc'),
                                  ('#'*4097, '/etc/fstab exceeds 4096 bytes', U)]:
            c.table(text)
            c.no(reason, M, dev=dev)
        c.do('rm', '/etc/fstab')
        c.no('cannot read /etc/fstab', M, dev=U)
    elif row == 'M06-nofail':
        for spec in ['/dev/vdz', 'LABEL=missing']:
            c.call('-o', 'nofail', spec, M)
            c.no('device not found', spec, M, dev=spec)
        c.table('/dev/vdz /mnt ext2 nofail')
        c.call(M)
        c.no('directory not found', '-o', 'nofail', V, '/missing', point='/missing')
        c.no('I/O error', '-o', 'nofail', '-t', 'ext2', V, M)
        c.no('invalid or unsupported ext2 file system', '-o', 'nofail', '-t', 'ext2', '/dev/vdb', M, dev='/dev/vdb')
        c.listing()
    elif row == 'M07-user':
        c.table(f'{V} /mnt ext2 defaults')
        c.no('root required', V, M, user=True)
        c.no('root required', M, user=True)
        c.no('root required', '-o', 'nofail', '/dev/vdz', M, user=True, dev='/dev/vdz')
        c.listing(user=True)
        c.call(V, M)
        c.no('root required', M, cmd='umount', user=True)
        c.listing(f'{V} /mnt ext2 rw,relatime 0 0', user=True)
        c.off()
    elif row == 'M08-busy':
        c.call(V, M)
        c.do('write', '/mnt/held', 'open')
        for start, finish in [(('hold', '/mnt/held'), ('drop', '-')), (('cd', M), ('cd', '/'))]:
            c.do(*start)
            c.no('volume is busy', M, cmd='umount')
            c.do('read', '/mnt/held', out='open')
            c.do(*finish)
        c.off()
        c.listing()
    elif row == 'M09-clean':
        c.call('LABEL='+LABEL, M)
        c.do('write', '/mnt/nonce', 'persist-before-halt')
        c.off()
        c.listing()
    elif row == 'M14-errors':
        for cmd in USAGE:
            c.call('--help', cmd=cmd, out=USAGE[cmd])
        c.no('invalid arguments', cmd='umount', point=U, dev=U, rc=2)
        c.no('invalid arguments', '-x', V, M, rc=2)
        c.no('unsupported option bind', '-o', 'bind', V, M)
        c.no('unsupported file system type fat', '-t', 'fat', V, M)
        c.no('invalid device; use /dev/vda', 'vda', M, dev='vda')
        c.no('invalid device', 'vdz', M, dev='vdz')
        c.no('not a block device', '/dev/null', M, dev='/dev/null')
        for spec in ['LABEL=', 'LABEL='+LABEL+'x']:
            c.no('invalid label', spec, M, dev=spec)
        c.no('device not found', 'LABEL=A', M, dev='LABEL=A')
        c.do('link', M, '/alias')
        for d in ['mnt', '/alias', '/mnt/..']:
            c.no('invalid directory', V, d, point=d)
        c.no('not a directory', V, '/etc/fstab', point='/etc/fstab')
        c.no('cannot mount here', V, '/', point='/')
        c.no('cannot unmount a system mount', '/', cmd='umount', point='/', dev='rootfs')
        c.listing()
    else:
        raise ValueError(row)
    return c


class Out(bytes):
    """A program's stdout, its stderr beside it as `.stderr`."""


def run(argv, log):
    """argv's stdout (an Out), its stderr kept apart: a container engine (tools/e2fs) forwards the two in no fixed
    order, so debugfs's banner can come before or after the file it was asked to cat. The log keeps both."""
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)  # PLANT: merged again
    err = p.stderr or b''
    log.write_bytes(p.stdout + (b'\n--- stderr ---\n' + err if err else b''))
    if p.returncode:
        raise RuntimeError(f'{argv[0]}: {p.returncode}: {p.stdout[-600:]!r} stderr {err[-600:]!r}')
    out = Out(p.stdout)
    out.stderr = err
    return out


def e2fs(image, text, *argv):
    native = os.environ.get('PAX_E2FS_NATIVE') == '1'
    prefix = [] if native else [TOOLS/'e2fs', image.parent]
    return run([*prefix, *argv, image], image.with_suffix('.'+text+'.log'))


def disk(d, name, typ='ext2', tree=None):
    image = d / (name+'.img')
    with image.open('xb') as f:
        f.truncate(32 << 20)
    if typ == 'blank':
        return image
    options = []
    if typ == 'ext4':
        options += ['-I', '256', '-O', '^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,'
                    '^ext_attr,^resize_inode,^dir_index,^orphan_file,^has_journal']
    if tree:
        options += ['-E', 'root_owner=0:0', '-d', tree]
    e2fs(image, 'format', 'mke2fs', '-q', '-F', '-t', typ, '-b', '4096', '-L', LABEL if name == 'a' else name, *options)
    e2fs(image, 'fresh', 'e2fsck', '-fn')
    return image


def boot(args, row, on_disk=False):
    name = row + ('-root' if on_disk else '')
    d = args.work / name
    d.mkdir()
    c = plan(row)
    tree = d/'tree'
    for folder in ('bin', 'etc', 'tmp', 'mnt', 'mem', 'opt', 'req', 'bad', 'short', 'dev', 'proc', 'sys'):
        (tree/folder).mkdir(parents=True)
    (tree/'etc/pax-run').write_text('/bin/mount-driver\n')
    (tree/'etc/mount-plan').write_text(c.plan())
    (tree/'etc/fstab').write_text(BOOT if row == 'FSTAB-parity' else '# initial table\n')
    shutil.copy(args.work/'mount-driver', tree/'bin/mount-driver')
    for cmd in USAGE:
        if (args.bin/cmd).is_file():
            shutil.copy(args.bin/cmd, tree/'bin'/cmd)
    members = []
    for p in sorted(tree.rglob('*')):
        path = '/' + str(p.relative_to(tree))
        members.append(path+'/' if p.is_dir() else f'{path}={p}:{p.stat().st_mode & 0o777:o}')
    drives = [disk(d, 'a')]
    if on_disk:
        drives.append(disk(d, 'root', tree=tree))
    if row == 'M03-types':
        drives.extend([disk(d, 'b', 'ext3'), disk(d, 'c', 'ext4')])
    if row == 'M06-nofail':
        drives.append(disk(d, 'b', 'blank'))
    before = hashlib.sha256(drives[0].read_bytes()).digest()
    iso, cpio, serial = d/'boot.iso', d/'rows.cpio', d/'serial.log'
    conf = ROOT/'boot/limine-initramfs.conf'
    if on_disk:
        conf = d/'root.conf'
        conf.write_text('timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
                        '    cmdline: root=/dev/vdb rw\n    module_path: boot():/boot/initramfs.cpio\n')
    run([TOOLS/'mkinitramfs', cpio, *members], d/'cpio.log')
    run([TOOLS/'mkimage', '--conf', conf, '--add', cpio, 'initramfs.cpio', args.kernel, iso], d/'iso.log')
    argv = [TOOLS/'qemu-run', '--firmware', args.firmware, '--accel', args.accel, '--timeout', '180', '--serial', serial]
    for device in drives:
        argv += ['--drive', device]
    with tempfile.TemporaryDirectory() as temp, (d/'qemu.log').open('w') as log:
        address = str(Path(temp)/'qmp')
        argv += [iso, '--', '-m', '512M', '-qmp', 'unix:'+address+',server=on,wait=off']
        if row == 'M06-nofail':
            cfg = d/'fault.cfg'
            cfg.write_text('[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "8"\nimmediately = "off"\n')
            argv += ['-set', f'drive.d0.file=blkdebug:{cfg}:{drives[0]}']
        serial.touch()
        q = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        end = time.monotonic()+145
        try:
            while q.poll() is None and time.monotonic() < end:
                text = serial.read_bytes().replace(b'\r', b'')
                if re.search(rb'^(DRIVER (done|error) .*|PANIC .*|halt)\n', text, re.M):
                    break
                time.sleep(.15)
        finally:
            try:
                if q.poll() is None:
                    runpy.run_path(str(HERE.parent/'mpx6-fsck.d/monitor.py'))['quit_qmp'](address, d/'qmp.log')
            finally:
                status = q.wait(timeout=190)
    text = serial.read_bytes().replace(b'\r', b'').decode(errors='replace')
    assert status == 0 and 'PANIC ' not in text and '\nhalt\n' not in text, (status, text[-300:])
    if on_disk:
        assert 'root: /dev/vdb (vdb) on /:' in text
    if row == 'FSTAB-parity':
        assert 'ignored: other and 1 more' in text and 'fstab: tmpfs on /mem:' in text
    if row == 'M04-ro':
        assert hashlib.sha256(drives[0].read_bytes()).digest() == before, 'read-only mount wrote disk'
    if row == 'M09-clean':
        e2fs(drives[0], 'after', 'e2fsck', '-fn')
        assert re.search(rb'^Filesystem state:\s+clean$', e2fs(drives[0], 'header', 'dumpe2fs', '-h'), re.M)
        nonce = e2fs(drives[0], 'readback', 'debugfs', '-R', 'cat /nonce')
        assert nonce.endswith(b'persist-before-halt'), (nonce[-120:], nonce.stderr[-200:])
    c.judge(text)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel', type=Path)
    p.add_argument('work', type=Path)
    p.add_argument('bin', type=Path)
    p.add_argument('--firmware', default='bios', choices=['bios', 'uefi'])
    p.add_argument('--accel', default='auto', choices=['auto', 'kvm', 'tcg'])
    p.add_argument('--only', nargs='+', choices=ROWS)
    args = p.parse_args()
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    run(['cc', '-O1', '-static', '-no-pie', '-Wall', '-Wextra', '-Werror', HERE/'mount-driver.c', '-o',
         args.work/'mount-driver'], args.work/'cc.log')
    rows = args.only or ROWS
    assert len(rows) == len(set(rows)) and rows and __debug__
    failed = 0
    for row in rows:
        try:
            boot(args, row)
            if row == 'M01-list':
                boot(args, row, True)
        except Exception as e:
            print('FAIL', row, str(repr(e))[:900], flush=True)
            failed += 1
        else:
            print('PASS', row, flush=True)
    print(f'mount rows: ran={len(rows)} failed={failed}', flush=True)
    return int(failed != 0)


if __name__ == '__main__':
    raise SystemExit(main())
