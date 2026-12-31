#!/usr/bin/env python3
"""px115: the upgrade over ssh on an 860-shaped installed disk under QEMU (the contract's leg).

    ssh-upgrade.py REPO WORK DISK STICK BUILD FIRMWARE [ROWS]

DISK is an installed 860-shaped disk on the burrowd image (its burrowd and its /etc/pax-boot.d hooks are that
image's), STICK the stick of that image; both are copied and never written. BUILD holds the head's
tools/mkinstall output (pax-install, pax-upgrade), paxfat, and kernel.elf (tools/build-kernel's). FIRMWARE is bios or uefi.
Run inside the net rig container (QEMU, OVMF, the tap, dnsmasq, OpenSSH; PAX_SSH its bin directory). Offline first
(debugfs and mtools, black boxes): the head's pax-upgrade, pax-install, boot hook and entry onto the disk's root and
its kernel at the ESP's /boot/pax (the installed system that has pax-upgrade); wolf (uid 1000, group sudo) a
password made at run time (never written to a file, an argument vector or a log) and the client's key. The archive
sent is the stick's own, repacked: the head's kernel and tools, a marker, and an /etc/pax-release one second newer
than the disk's. The disk boots on ahci (a test model and serial) and igb on the tap; dnsmasq leases it an address.

Rows (ROWS a comma list; all by default), each PASS or FAIL by name, on FIRMWARE:
  S1 upgrade   receive over ssh, status, arm over ssh (sudo -k -S, --reboot); the staged boot (attempt 1 of 2,
               the root at /mnt/target by the arm's targets line, / the archive), apply, the reboot; burrowd answers;
               status says upgraded, then cleaned; the marker on the root, wolf's file kept, the staged files gone
  S2 fallback  received and armed, powered off; the staged archive changed on the host: the staged kernel refuses
               it (its sha256), the installed root boots, its hook disarms and reboots into its own kernel; status
               says why; no marker; the ESP's configuration the installer's again
  S3 cut-send  QEMU killed while the archive is being received: booted again, nothing received, the system as it
               was; sent again whole, received
  S4 cut-apply QEMU killed once the staged upgrade has begun writing: booted again, the second attempt finishes it
  S5 refusals  (px97g, with PAX_SSH_UPGRADE_SAME) over ssh on the disk as it is: the installed image's own archive
               received and armed: refused as the image already installed; the new archive by a digest that differs:
               refused, nothing kept; arm with no sudo: refused, it needs root; then nothing armed
  S5-esp       apply S5's refusal witness to an EFI partition with one free cluster; the receipt stays intact
  S6-removals  actual SSH receive/arm/disarm: missing components and kind refused without and armed with consent;
               also a path-only upgrade and the older-image and component-downgrade refusals
  S6-esp       re-run the short-ESP refusal with --allow-removals

px97g: the disk as an upgrade left it, and a built image's archive as it is. PAX_SSH_UPGRADE_DISK_AS_IS=1: DISK
already has pax-upgrade (an upgrade by a stick that brings it): nothing of the head's is planted (no tool, hook, entry
or kernel), only wolf's password, the client's key and wolf's file. PAX_SSH_UPGRADE_ARCHIVE=FILE: FILE is sent as
it is (a build's pax-dev-COMMIT.cpio), not the stick's repacked; the commit the rows hold is its /etc/pax-release's
kernel line, and the marker the rows look for is that line on the installed root. STICK and BUILD are then unread.
PAX_SSH_UPGRADE_SAME=FILE: the installed image's own archive, for S5.
"""
import warnings
warnings.simplefilter('ignore', DeprecationWarning)
import crypt
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from esp_fixture import limit_fat_free
import allow_removals_cases as allow

REPO, WORK, DISK, STICK, BUILD = map(Path, sys.argv[1:6])
AS_IS = os.environ.get('PAX_SSH_UPGRADE_DISK_AS_IS') == '1'
GIVEN = os.environ.get('PAX_SSH_UPGRADE_ARCHIVE', '')
SAME = os.environ.get('PAX_SSH_UPGRADE_SAME', '')
FW = sys.argv[6]
ROWS = sys.argv[7].split(',') if len(sys.argv) > 7 else ['S1', 'S2', 'S3', 'S4']
ROOT_AT, ESP_AT = 69206016, 2097152
TAP, HOST, GUEST, MAC = 'pxup0', '192.168.93.1', '192.168.93.20', '52:54:00:12:93:20'
MODEL, SERIAL = 'PX115 UPGRADE DISK', 'PX115-SSH-0001'
SSH = Path(os.environ.get('PAX_SSH', '/opt/openssh-10.2p1/bin'))
PW = secrets.token_hex(8)
OVMF_CODE = Path('/usr/share/OVMF/OVMF_CODE_4M.fd')
OVMF_VARS = Path('/usr/share/OVMF/OVMF_VARS_4M.fd')
MARKER = 'px115-ssh-upgrade-marker'
MARK_FILE = '/etc/px115-marker'
os.environ['MTOOLS_SKIP_CHECK'] = '1'
WORK.mkdir(parents=True, exist_ok=True)
bad = []
result = {'leg': 'px115 upgrade over ssh', 'firmware': FW, 'rows': {}}


def log(msg):
    line = f'{time.strftime("%H:%M:%S")} {msg}'
    assert PW not in line
    print(line, flush=True)


def row(name, ok, what):
    result['rows'][name] = {'ok': ok, 'what': what}
    if ok:
        print(f'PASS {name} {FW}: {what}', flush=True)
    else:
        bad.append(name)
        print(f'FAIL {name} {FW}: {what}', flush=True)
    (WORK / f'result-{FW}.json').write_text(json.dumps(result, indent=1))


def run(argv, data=None, check=True, timeout=900, **kw):
    r = subprocess.run([str(x) for x in argv], input=data, capture_output=True, timeout=timeout, **kw)
    if check and r.returncode:
        raise RuntimeError(f'{argv[:3]}: exit {r.returncode}: {r.stderr.decode(errors="replace")[-400:]}')
    return r


def sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for blk in iter(lambda: f.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest()


# --- the archive -----------------------------------------------------------------------------------------------

def read_newc(blob):
    rows, off = [], 0
    while True:
        h = blob[off:off + 110]
        assert h[:6] == b'070701', 'not newc'
        f = [int(h[i:i + 8], 16) for i in range(6, 110, 8)]
        name = blob[off + 110:off + 110 + f[11] - 1].decode()
        start = (off + 110 + f[11] + 3) & ~3
        data = blob[start:start + f[6]]
        off = (start + f[6] + 3) & ~3
        if name == 'TRAILER!!!':
            return rows
        rows.append([name, f[1], f[2], f[3], data])


def write_newc(rows, out):
    with open(out, 'wb') as o:
        for ino, (name, mode, uid, gid, data) in enumerate(rows + [['TRAILER!!!', 0, 0, 0, b'']], 1):
            enc = name.encode() + b'\0'
            fields = [ino, mode, uid, gid, 2 if mode & 0o170000 == 0o040000 else 1, 0, len(data), 0, 0, 0, 0, len(enc), 0]
            o.write(b'070701' + b''.join(f'{n:08x}'.encode() for n in fields) + enc)
            o.write(b'\0' * (-o.tell() % 4))
            o.write(data)
            o.write(b'\0' * (-o.tell() % 4))


def kernel_line(archive):
    """The `kernel COMMIT SHA256` line of an archive's /etc/pax-release."""
    by = {r[0].lstrip('./'): r for r in read_newc(Path(archive).read_bytes())}
    return next(l for l in by['etc/pax-release'][4].decode().splitlines() if l.startswith('kernel '))


def make_archive(epoch):
    """The stick's own archive with the head's kernel, pax-install, pax-upgrade, hook and entry, the marker, and
    a pax-release one second newer than the disk's. px97g: PAX_SSH_UPGRADE_ARCHIVE's file as it is."""
    if GIVEN:
        global MARKER, MARK_FILE
        line = kernel_line(GIVEN)
        MARKER, MARK_FILE = line, '/etc/pax-release'
        return Path(GIVEN), sha_file(Path(GIVEN)), line.split()[1]
    src = WORK / 'stick-initramfs.cpio'
    if not src.exists():
        run(['mcopy', '-n', '-i', f'{STICK}@@{ESP_AT}', '::/boot/initramfs.cpio', src])
    rows = read_newc(src.read_bytes())
    by = {r[0].lstrip('./'): r for r in rows}
    kernel = (BUILD / 'kernel.elf').read_bytes()
    commit = run(['git', '-C', REPO, 'rev-parse', 'HEAD']).stdout.decode().strip()
    rel = by['etc/pax-release'][4].decode().splitlines()
    rel = [f'kernel {commit} {hashlib.sha256(kernel).hexdigest()}' if l.startswith('kernel ') else
           f'source-date-epoch {epoch} -' if l.startswith('source-date-epoch ') else l for l in rel]
    put = {'boot/pax': (0o100644, kernel), 'bin/pax-install': (0o100755, (BUILD / 'pax-install').read_bytes()),
           'bin/pax-upgrade': (0o100755, (BUILD / 'pax-upgrade').read_bytes()),
           'bin/paxfat': (0o100755, (BUILD / 'paxfat').read_bytes()),
           'etc/pax-boot.d/pax-upgrade': (0o100755, (REPO / 'user/install/pax-upgrade/boot-hook').read_bytes()),
           'usr/share/pax-upgrade/entry': (0o100644, (REPO / 'user/install/pax-upgrade/entry').read_bytes()),
           'etc/px115-marker': (0o100644, (MARKER + '\n').encode()),
           'etc/pax-release': (0o100644, ('\n'.join(rel) + '\n').encode())}
    for d in ('usr/share/pax-upgrade', 'etc/pax-boot.d'):
        if d not in by:
            rows.append([d, 0o40755, 0, 0, b''])
            by[d] = rows[-1]
    for name, (mode, data) in put.items():
        if name in by:
            by[name][1], by[name][4] = mode, data
        else:
            rows.append([name, mode, 0, 0, data])
    out = WORK / 'sent.cpio'
    write_newc(rows, out)
    return out, sha_file(out), commit


# --- the disk --------------------------------------------------------------------------------------------------

def debugfs(img, cmds, write=True):
    f = WORK / 'debugfs.cmds'
    f.write_text('\n'.join(cmds) + '\n')
    r = run(['debugfs'] + (['-w'] if write else []) + ['-f', f, f'{img}?offset={ROOT_AT}'])
    f.unlink()
    err = r.stderr.decode(errors='replace')
    if re.search(r'\bfile (?:already )?exists\b', err, re.I) or (write and
            ('Could not' in err or 'not found' in err.replace('File not found by ext2_lookup', ''))):
        raise RuntimeError('debugfs: ' + err[-600:])
    return r.stdout.decode(errors='replace')


def cat(img, path):
    return run(['debugfs', '-R', f'cat {path}', f'{img}?offset={ROOT_AT}']).stdout


def exists(img, path):
    return 'File not found' not in run(['debugfs', '-R', f'stat {path}', f'{img}?offset={ROOT_AT}'], check=False).stderr.decode(errors='replace')


def esp_text(img, path):
    r = run(['mtype', '-i', f'{img}@@{ESP_AT}', f'::{path}'], check=False)
    return r.stdout.decode(errors='replace') if r.returncode == 0 else None


def replace_disk_file(img, source, path, mode):
    # debugfs write never overwrites. Refuse a failed replacement even if the
    # batch itself returned 0, and read back the exact bytes from the disk.
    cmds = [f'rm {path}'] if exists(img, path) else []
    debugfs(img, cmds + [f'write {source} {path}', f'sif {path} mode {mode}'])
    want = source.read_bytes()
    got = cat(img, path)
    if got != want:
        raise RuntimeError(f'{path} read-back sha256 {hashlib.sha256(got).hexdigest()} != {hashlib.sha256(want).hexdigest()}')


def prepare(name, pub):
    """A copy of DISK with the head's tools, wolf's password and the client's key, and a file of wolf's."""
    img = WORK / f'{name}.img'
    if img.exists():
        img.unlink()
    run(['cp', '--sparse=always', DISK, img], timeout=1800)
    t = WORK / 'plant'
    t.mkdir(exist_ok=True)
    if AS_IS and not exists(img, '/bin/pax-upgrade'):
        raise RuntimeError('PAX_SSH_UPGRADE_DISK_AS_IS: the disk has no /bin/pax-upgrade')
    if not AS_IS:
        for directory in ('/etc/pax-boot.d', '/usr/share/pax-upgrade'):
            if not exists(img, directory):
                debugfs(img, [f'mkdir {directory}'])
        for source, path, mode in [
            (BUILD / 'pax-install', '/bin/pax-install', '0100755'),
            (BUILD / 'pax-upgrade', '/bin/pax-upgrade', '0100755'),
            (BUILD / 'paxfat', '/bin/paxfat', '0100755'),
            (REPO / 'user/install/pax-upgrade/boot-hook', '/etc/pax-boot.d/pax-upgrade', '0100755'),
            (REPO / 'user/install/pax-upgrade/entry', '/usr/share/pax-upgrade/entry', '0100644'),
        ]:
            replace_disk_file(img, source, path, mode)
        run(['mcopy', '-o', '-i', f'{img}@@{ESP_AT}', BUILD / 'kernel.elf', '::/boot/pax'])
    (t / 'notes').write_text(f"wolf's own file {name}\n")
    shadow = cat(img, '/etc/shadow').decode()
    salt = ''.join(secrets.choice('./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz') for _ in range(16))
    h = crypt.crypt(PW, '$7$F6..../....' + salt + '$')
    assert h and h.startswith('$7$F6..../....'), 'the C library made no $7$ hash'
    lines = [':'.join([f[0], h] + f[2:]) if f[0] == 'wolf' else l for l in shadow.splitlines() for f in [l.split(':')]]
    shadow_file = t / 'shadow'
    fd = os.open(shadow_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, ('\n'.join(lines) + '\n').encode())
    finally:
        os.close(fd)
    try:
        replace_disk_file(img, shadow_file, '/etc/shadow', '0100600')
    finally:
        shadow_file.unlink()
    (t / 'keys').write_text(pub)
    if not exists(img, '/home/wolf/.ssh'):
        debugfs(img, ['mkdir /home/wolf/.ssh'])
    debugfs(img, ['sif /home/wolf/.ssh mode 040700', 'sif /home/wolf/.ssh uid 1000', 'sif /home/wolf/.ssh gid 1000'])
    for source, path, mode in [
        (t/'keys', '/home/wolf/.ssh/authorized_keys', '0100600'),
        (t/'notes', '/home/wolf/px115-notes.txt', '0100644'),
    ]:
        replace_disk_file(img, source, path, mode)
        debugfs(img, [f'sif {path} uid 1000', f'sif {path} gid 1000'])
    return img


# --- the machine -----------------------------------------------------------------------------------------------

class Net:
    def __init__(self):
        subprocess.run(['ip', 'link', 'del', TAP], capture_output=True)
        run(['ip', 'tuntap', 'add', 'dev', TAP, 'mode', 'tap'])
        run(['ip', 'addr', 'add', HOST + '/24', 'dev', TAP])
        run(['ip', 'link', 'set', TAP, 'up'])
        self.log = WORK / 'dnsmasq.log'
        self.log.write_text('')
        self.p = subprocess.Popen(['dnsmasq', '--no-daemon', '--user=root', '--port=0', '--interface=' + TAP,
                                   '--bind-interfaces', '--dhcp-authoritative', '--leasefile-ro',
                                   f'--dhcp-range={GUEST},{GUEST},255.255.255.0,2m', f'--dhcp-host={MAC},{GUEST}',
                                   '--dhcp-option=3,' + HOST, '--log-dhcp', '--log-facility=' + str(self.log)],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def close(self):
        self.p.terminate()
        self.p.wait(timeout=10)
        subprocess.run(['ip', 'link', 'del', TAP], capture_output=True)


class Machine:
    """The disk alone on ahci, igb on the tap, the serial port to a file; QEMU runs across the guest's reboots."""

    def __init__(self, img, name):
        self.serial = WORK / f'{name}.serial'
        self.serial.write_bytes(b'')
        a = ['qemu-system-x86_64', '-enable-kvm', '-machine', 'q35', '-cpu', 'host', '-smp', '2', '-m', '4096',
             '-drive', f'file={img},if=none,id=d0,format=raw,cache=unsafe',
             '-device', 'ahci,id=ahci0', '-device', f'ide-hd,drive=d0,bus=ahci0.0,model={MODEL},serial={SERIAL}',
             '-netdev', f'tap,id=n0,ifname={TAP},script=no,downscript=no', '-device', f'igb,netdev=n0,mac={MAC}',
             '-display', 'none', '-serial', f'file:{self.serial}', '-monitor', 'none']
        if FW == 'uefi':
            vars_fd = WORK / f'{name}-vars.fd'
            shutil.copy(OVMF_VARS, vars_fd)
            a += ['-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={OVMF_CODE}',
                  '-drive', f'if=pflash,format=raw,unit=1,file={vars_fd}']
        self.q = subprocess.Popen(a, stdin=subprocess.DEVNULL, stdout=open(WORK / f'{name}.qemu', 'wb'),
                                  stderr=subprocess.STDOUT)

    def text(self):
        return re.sub(r'\x1b\[[0-9;?=]*[A-Za-z]', '', self.serial.read_bytes().decode('latin-1')).replace('\r', '')

    def wait(self, pattern, timeout, after=0):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            m = re.search(pattern, self.text()[after:], re.M)
            if m:
                return True
            if self.q.poll() is not None:
                return False
            time.sleep(1)
        return False

    def kill(self):
        if self.q.poll() is None:
            self.q.kill()
        self.q.wait()


def ssh_base(key, kh):
    return [SSH / 'ssh', '-F', 'none', '-o', f'UserKnownHostsFile={kh}', '-o', 'StrictHostKeyChecking=no',
            '-o', 'IdentitiesOnly=yes', '-o', 'BatchMode=yes', '-o', 'PreferredAuthentications=publickey',
            '-o', 'ConnectTimeout=20', '-o', 'IgnoreUnknown=WarnWeakCrypto', '-o', 'WarnWeakCrypto=no',
            '-i', key, f'wolf@{GUEST}']


def env():
    return dict(PATH='/usr/bin:/bin', HOME=str(WORK / 'client'), LC_ALL='C')


def ssh(base, cmd, data=None, timeout=900):
    return subprocess.run([str(x) for x in base + [cmd]], input=data, capture_output=True, env=env(), timeout=timeout)


def answers(timeout):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            s = socket.create_connection((GUEST, 22), timeout=3)
            b = s.recv(64)
            s.close()
            if b.startswith(b'SSH-'):
                return True
        except OSError:
            pass
        time.sleep(2)
    return False


def send(base, archive, digest, timeout=1800):
    with open(archive, 'rb') as f:
        return subprocess.run([str(x) for x in base + [f'pax-upgrade receive --sha256 {digest}']], stdin=f,
                              capture_output=True, env=env(), timeout=timeout)


def root(base, cmd):
    return ssh(base, f"sudo -k -S -p '' {cmd}", data=(PW + '\n').encode())


# --- the rows --------------------------------------------------------------------------------------------------

def main():
    cdir = WORK / 'client'
    if cdir.exists():
        shutil.rmtree(cdir)
    cdir.mkdir(mode=0o700)
    key, kh = cdir / 'id_ed25519', cdir / 'known_hosts'
    run([SSH / 'ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'px115-leg', '-f', key])
    pub = Path(str(key) + '.pub').read_text()
    base = ssh_base(key, kh)
    old_rel = cat(DISK, '/etc/pax-release').decode()
    old_epoch = int(next(l.split()[1] for l in old_rel.splitlines() if l.startswith('source-date-epoch ')))
    archive, digest, commit = make_archive(old_epoch + 1)
    log(f'the archive sent: {archive.stat().st_size} bytes, sha256 {digest}, kernel {commit}')
    result.update(archive_sha256=digest, archive_bytes=archive.stat().st_size, commit=commit)
    net = Net()
    try:
        for r in ROWS:
            t0 = time.monotonic()
            try:
                {'S1': s1, 'S2': s2, 'S3': s3, 'S4': s4, 'S5': s5, 'S5-esp': s5_esp,
                 'S6-removals': s6_removals, 'S6-esp': s6_esp}[r](base, pub, archive, digest, commit)
            except Exception as e:
                row(r, False, f'stopped: {e!r}')
            log(f'{r} took {time.monotonic() - t0:.0f} s')
    finally:
        net.close()
    print(f'ssh-upgrade {FW}: ' + ('FAIL ' + ','.join(bad) if bad else 'PASS'), flush=True)
    return 1 if bad else 0


def boot(img, name):
    m = Machine(img, name)
    if not answers(300):
        m.kill()
        raise RuntimeError('burrowd never answered on port 22; the serial log\'s last lines: ' +
                           ' | '.join(m.text().strip().split('\n')[-6:]))
    return m


def finish(m, base):
    root(base, '/bin/pelt -c poweroff')
    t0 = time.monotonic()
    while m.q.poll() is None and time.monotonic() - t0 < 120:
        time.sleep(1)
    m.kill()


def s1(base, pub, archive, digest, commit, name='S1'):
    img = prepare(f's1-{FW}', pub)
    m = boot(img, f's1-{FW}')
    try:
        t = time.monotonic()
        r = send(base, archive, digest)
        secs = time.monotonic() - t
        st = ssh(base, 'pax-upgrade status').stdout.decode(errors='replace')
        if r.returncode != 0 or f'sha256 {digest}' not in st:
            return row(name, False, f'receive exit {r.returncode}: {r.stderr.decode(errors="replace")[-300:]} | {st}')
        mark = len(m.text())
        # The arm's own lines may not reach this side before its reboot; the serial log decides.
        a = root(base, 'pax-upgrade arm --reboot')
        armed = a.stdout.decode(errors='replace') + a.stderr.decode(errors='replace')
        # The kernel's line shows the model cut short; the serial names the disk.
        steps = [r'staged: attempt 1 of 2', r'staged: / is the staged archive',
                 r'upgrade: /pax/install-targets names .*serial "' + re.escape(SERIAL) + '"',
                 r'upgrade: PARTUUID=\S+ \(\w+\) on /mnt/target: ext2, read-write', r'pax-upgrade apply: upgraded to ' + commit,
                 r'pax-upgrade: the upgrade is done; removed']
        for s in steps:
            if not m.wait(s, 1800, after=mark):
                return row(name, False, f'no {s!r} on the serial log (the arm said {armed[-300:]!r}); its last lines: ' +
                           ' | '.join(m.text().strip().split('\n')[-8:]))
        if not answers(600):
            return row(name, False, 'burrowd never answered after the upgrade')
        time.sleep(3)
        st = ssh(base, f'pax-upgrade status; cat {MARK_FILE}; cat /home/wolf/px115-notes.txt').stdout.decode(errors='replace')
        ls = root(base, '/bin/pelt -c "ls /var/lib/pax-upgrade /var/lib/pax-upgrade/staged"').stdout.decode(errors='replace')
        ok = (' upgraded to ' + commit in st and ' cleaned after the upgrade' in st and MARKER in st and
              f"wolf's own file s1-{FW}" in st and 'archive' not in ls)
        row(name, ok, f'{archive.stat().st_size} bytes received in {secs:.0f} s, armed, the staged boot upgraded the root '
                      f'and rebooted into it, burrowd answered; status: {st.strip().splitlines()[-4:]}; stage: {ls.split()}')
    finally:
        finish(m, base)
        img.unlink()


def s2(base, pub, archive, digest, commit):
    img = prepare(f's2-{FW}', pub)
    m = boot(img, f's2-{FW}')
    try:
        r = send(base, archive, digest)
        a = root(base, 'pax-upgrade arm')
        if r.returncode != 0 or 'pax-upgrade: armed' not in a.stdout.decode(errors='replace'):
            return row('S2', False, f'receive {r.returncode} / arm: {a.stdout.decode(errors="replace")}{a.stderr.decode(errors="replace")}')
    finally:
        finish(m, base)
    # The staged archive changed while the machine was off: one byte of its first file's name, in place.
    staged = WORK / 'staged-copy'
    debugfs(img, [f'dump /var/lib/pax-upgrade/staged/archive {staged}'], write=False)
    b = bytearray(staged.read_bytes())
    b[200] ^= 1
    staged.write_bytes(bytes(b))
    debugfs(img, ['cd /var/lib/pax-upgrade/staged', 'rm archive', f'write {staged} archive',
                  'sif /var/lib/pax-upgrade/staged/archive mode 0100600'])
    staged.unlink()
    m = Machine(img, f's2b-{FW}')
    try:
        # The fallback boot starts burrowd before its hook reboots: the second boot's burrowd is the one asked.
        m.wait(r"pax-upgrade: rebooting into the installed system's own kernel", 900)
        mark = len(m.text())
        m.wait(r'burrowd: started', 900, after=mark)
        if not answers(300):
            raise RuntimeError('burrowd never answered after the fallback')
        text = m.text()
        st = ssh(base, f'pax-upgrade status; ls {MARK_FILE}' if not GIVEN else 'pax-upgrade status; cat /etc/pax-release').stdout.decode(errors='replace')
        ok = ("staged: the archive's sha256 is not pax.staged='s" in text and
              "pax-upgrade: rebooting into the installed system's own kernel" in text and
              " not-applied the staged archive's sha256 was not the armed one; disarmed" in st and
              (MARK_FILE not in st if not GIVEN else MARKER not in st))
        row('S2', ok, f'the staged kernel refused the changed archive, the installed system disarmed and rebooted; status: '
                      f'{st.strip().splitlines()[:2]}')
    finally:
        finish(m, base)
    conf = esp_text(img, '/boot/limine/limine.conf') or ''
    if 'pax.staged=' in conf or (exists(img, MARK_FILE) if not GIVEN else MARKER in (cat(img, MARK_FILE) or b'').decode(errors='replace')):
        row('S2', False, 'after it: the ESP still armed, or the marker on the root')
    img.unlink()


def s3(base, pub, archive, digest, commit):
    img = prepare(f's3-{FW}', pub)
    m = boot(img, f's3-{FW}')
    with open(archive, 'rb') as f:
        p = subprocess.Popen([str(x) for x in base + [f'pax-upgrade receive --sha256 {digest}']], stdin=f,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env())
        time.sleep(20)
        m.kill()
        p.kill()
        p.wait()
    m = boot(img, f's3b-{FW}')
    try:
        st = ssh(base, 'pax-upgrade status').stdout.decode(errors='replace')
        before = 'received: nothing' in st
        r = send(base, archive, digest)
        st2 = ssh(base, 'pax-upgrade status').stdout.decode(errors='replace')
        row('S3', before and r.returncode == 0 and f'sha256 {digest}' in st2,
            f'the power cut 20 s into the send left nothing received ({st.strip().splitlines()[:1]}); sent again: '
            f'{st2.strip().splitlines()[:1]}')
    finally:
        finish(m, base)
        img.unlink()


def s4(base, pub, archive, digest, commit):
    img = prepare(f's4-{FW}', pub)
    m = boot(img, f's4-{FW}')
    r = send(base, archive, digest)
    mark = len(m.text())
    root(base, 'pax-upgrade arm --reboot')
    if r.returncode != 0:
        m.kill()
        return row('S4', False, 'the receive failed')
    cut = m.wait(r'phase record: durable', 1800, after=mark)
    time.sleep(3)
    m.kill()
    if not cut:
        return row('S4', False, 'the staged upgrade never began writing')
    m = Machine(img, f's4b-{FW}')
    try:
        steps = [r'staged: attempt 2 of 2', r'pax-upgrade apply: upgraded to ' + commit,
                 r'pax-upgrade: the upgrade is done; removed']
        for s in steps:
            if not m.wait(s, 1800):
                return row('S4', False, f'no {s!r} after the cut; its last lines: ' + ' | '.join(m.text().strip().split('\n')[-8:]))
        if not answers(600):
            return row('S4', False, 'burrowd never answered after the second attempt')
        time.sleep(5)
        st = ssh(base, f'pax-upgrade status; cat {MARK_FILE}').stdout.decode(errors='replace')
        row('S4', ' upgraded to ' + commit in st and MARKER in st,
            f'cut once the upgrade had written its record; the second staged boot finished it; {st.strip().splitlines()[-3:]}')
    finally:
        finish(m, base)
        img.unlink()


def s5(base, pub, archive, digest, commit):
    """px97g: the refusals over ssh on the disk as it is (PAX_SSH_UPGRADE_SAME: the installed image's own archive)."""
    if not SAME:
        return row('S5', False, 'PAX_SSH_UPGRADE_SAME names no archive')
    img = prepare(f's5-{FW}', pub)
    m = boot(img, f's5-{FW}')
    said = []
    try:
        same = Path(SAME)
        r = send(base, same, sha_file(same))
        a = root(base, 'pax-upgrade arm')
        t1 = a.stdout.decode(errors='replace') + a.stderr.decode(errors='replace')
        said.append(t1.strip())
        ok1 = r.returncode == 0 and 'pax-upgrade: arm refused: the archive is the image already installed' in t1
        wrong = ('0' if digest[0] != '0' else '1') + digest[1:]
        r2 = send(base, archive, wrong)
        t2 = r2.stdout.decode(errors='replace') + r2.stderr.decode(errors='replace')
        said.append(t2.strip())
        st2 = ssh(base, 'pax-upgrade status').stdout.decode(errors='replace')
        ok2 = r2.returncode != 0 and 'pax-upgrade: receive refused: ' in t2 and 'nothing kept' in t2 and 'received: nothing' in st2
        r3 = send(base, archive, digest)
        a3 = ssh(base, 'pax-upgrade arm')
        t3 = a3.stdout.decode(errors='replace') + a3.stderr.decode(errors='replace')
        said.append(t3.strip())
        ok3 = r3.returncode == 0 and a3.returncode != 0 and 'pax-upgrade: arm refused: it needs root' in t3
        st = ssh(base, 'pax-upgrade status').stdout.decode(errors='replace')
        row('S5', ok1 and ok2 and ok3, f'the installed image\'s own archive refused as the same image; a digest that '
                                       f'differs refused, nothing kept; arm with no sudo refused; said: {said}; status: {st.strip().splitlines()[:3]}')
    finally:
        finish(m, base)
        img.unlink()


def s6_esp(base, pub, archive, digest, commit):
    s5_esp(base, pub, archive, digest, commit, consent=True)


def s5_esp(base, pub, archive, digest, commit, consent=False):
    """The arm cannot make its staged kernel on this ESP, even with a valid receipt."""
    name = 'S6-esp' if consent else 'S5-esp'
    img = prepare(f'{name.lower()}-{FW}', pub)
    limit_fat_free(img, ESP_AT, 1)

    def esp_digest(copy_to=None):
        h = hashlib.sha256()
        with img.open('rb') as f:
            f.seek(ESP_AT)
            left = ROOT_AT - ESP_AT
            while left:
                data = f.read(min(left, 1 << 20))
                assert data, 'short ESP'
                h.update(data)
                if copy_to is not None:
                    copy_to.write(data)
                left -= len(data)
        return h.hexdigest()

    def changed_sector(baseline):
        with baseline.open('rb') as prior, img.open('rb') as disk:
            disk.seek(ESP_AT)
            for base in range(0, ROOT_AT - ESP_AT, 1 << 20):
                x = prior.read(1 << 20)
                y = disk.read(len(x))
                if x != y:
                    return (ESP_AT + base + next(j for j, pair in enumerate(zip(x, y)) if pair[0] != pair[1])) // 512
        return 'none'

    baseline = WORK / f'{name}-{FW}.esp.before'
    try:
        with baseline.open('xb') as saved:
            before = esp_digest(saved)
        m = boot(img, f'{name.lower()}-{FW}')
        try:
            if not AS_IS:
                for program in ('pax-upgrade', 'paxfat'):
                    witness = root(base, f'/bin/sha256sum /bin/{program}')
                    want = sha_file(BUILD / program)
                    got = witness.stdout.decode(errors='replace').split()[:1]
                    if witness.returncode != 0 or got != [want]:
                        return row(name, False, f'{program} at boot does not match the built executable; got {got}, expected {want}')
                    log(f'{name} {FW}: running /bin/{program} sha256 {want} matches the build')
            r = send(base, archive, digest)
            a = root(base, 'pax-upgrade arm' + (' --allow-removals' if consent else ''))
            said = (a.stdout + a.stderr).decode(errors='replace')
            st = ssh(base, 'pax-upgrade status').stdout.decode(errors='replace')
        finally:
            finish(m, base)
        after = esp_digest()
        receipt = exists(img, '/home/wolf/.pax-upgrade/received') and any(
            line.startswith('received: ') and f'sha256 {digest}' in line for line in st.splitlines())
        stages = [p for p in ('armed', 'attempts', 'limine.conf.armed', 'staged/archive')
                  if exists(img, f'/var/lib/pax-upgrade/{p}')]
        log(f'{name} {FW}: ESP sha256 before={before} after={after}; '
            f'first changed LBA={changed_sector(baseline) if before != after else "none"}; '
            f'receipt retained={receipt}; stage files={stages}')
        refusal = re.search(r"pax-upgrade: arm refused: /dev/\w+'s EFI partition: esp-space: need (\d+) bytes, have 512", said)
        ok = (r.returncode == 0 and a.returncode == 1 and refusal and int(refusal[1]) > 512 and allow.OPT not in said and
              receipt and before == after and not stages)
        if ok:
            row(name, True, f'ESP unchanged, receipt retained, no stage; arm said: {said.strip()}')
        else:
            row(name, False, f'receive={r.returncode} arm={a.returncode} ESP unchanged={before == after} '
                f'receipt retained={receipt} stage files={stages}; arm said: {said.strip()}')
    finally:
        baseline.unlink(missing_ok=True)
        img.unlink()


def s6_removals(base, pub, _archive, _digest, _commit):
    """Arm, not apply: each accepted fixture is disarmed before the next row."""
    name = 'S6-removals'
    img = prepare(f's6-removals-{FW}', pub)
    work = WORK / 's6-ids'
    work.mkdir()
    if not exists(img, '/etc/pax-install'):
        debugfs(img, ['mkdir /etc/pax-install'])
    for path, data in allow.installed().items():
        if path in (allow.CLIENT, allow.RESCUE):
            continue  # never replace the guest's package client with test bytes
        src = work / Path(path).name
        src.write_bytes(data)
        replace_disk_file(img, src, '/' + path, '0100644')

    def fat_digest():
        h = hashlib.sha256()
        with img.open('rb') as f:
            f.seek(ESP_AT)
            left = ROOT_AT - ESP_AT
            while left:
                data = f.read(min(left, 1 << 20))
                if not data:
                    raise RuntimeError('short EFI partition')
                h.update(data)
                left -= len(data)
        return h.hexdigest()

    def stage():
        r = root(base, "/bin/pelt -c 'cd /var/lib/pax-upgrade 2>/dev/null || exit 0; "
                 "for f in armed attempts limine.conf.armed staged/archive; do [ ! -e \"$f\" ] || echo \"$f\"; done'")
        if r.returncode != 0:
            raise RuntimeError('cannot inspect the stage over SSH')
        return r.stdout.decode(errors='replace').splitlines()

    m = boot(img, f's6-removals-{FW}')
    try:
        pinned = root(base, '/bin/sha256sum /bin/pax-upgrade')
        if pinned.returncode != 0 or pinned.stdout.decode().split()[:1] != [sha_file(BUILD / 'pax-upgrade')]:
            return row(name, False, 'running pax-upgrade does not match the built executable')
        wanted = {f'A{i:02d}' for i in range(1, 8)}
        for case in allow.CASES:
            if case.name.split('-', 1)[0] not in wanted:
                continue
            if stage():
                raise RuntimeError(f'{case.name}: stage present before receive')
            inputs = allow.incoming(case.variant, (BUILD / 'kernel.elf').read_bytes(),
                                    (REPO / 'user/install/pax-upgrade/entry').read_bytes())
            assert inputs is not None
            image = work / 'receipt.cpio'
            write_newc([[p, 0o100644, 0, 0, data] for p, data in sorted(inputs.items())], image)
            digest = sha_file(image)
            sent = send(base, image, digest)
            if sent.returncode != 0:
                raise RuntimeError(f'{case.name}: receive failed')
            before = fat_digest()
            command = 'pax-upgrade arm ' + ' '.join(case.args)
            result = root(base, command)
            out, err = (b.decode(errors='replace') for b in (result.stdout, result.stderr))
            why = allow.messages(case, result.returncode, out, err)
            staged = stage()
            got = ssh(base, '/bin/sha256sum /home/wolf/.pax-upgrade/received')
            retained = got.returncode == 0 and got.stdout.decode().split()[:1] == [digest]
            receipt_sum = ssh(base, '/bin/cat /home/wolf/.pax-upgrade/received.sha256')
            if case.receipt == 'armed':
                if not {'armed', 'staged/archive'}.issubset(staged) or retained:
                    why = why or 'accepted arm is missing its record or archive'
            elif staged or fat_digest() != before or retained != (case.receipt == 'received'):
                why = why or 'refusal changed EFI, staging, or the receipt unexpectedly'
            elif case.receipt == 'received' and (receipt_sum.returncode != 0 or receipt_sum.stdout.decode().split()[:1] != [digest]):
                why = why or 'refusal changed the receipt digest file'
            row(case.name, not why, why + f'\nstdout: {out.strip()}\nstderr: {err.strip()}' if why else
                ('armed after the expected diagnostics' if case.receipt == 'armed' else
                 'refused by name; EFI unchanged and no stage files'))
            if 'armed' in staged and root(base, 'pax-upgrade disarm').returncode != 0:
                raise RuntimeError(f'{case.name}: disarm failed')
            if root(base, 'pax-upgrade clean').returncode != 0:
                raise RuntimeError(f'{case.name}: clean failed')
    finally:
        finish(m, base)
        img.unlink(missing_ok=True)


if __name__ == '__main__':
    sys.exit(main())
