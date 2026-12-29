#!/usr/bin/env python3
"""px115: pax-upgrade's commands and refusals on Linux (tests/mpx6-install --only pax-upgrade).

    pax-upgrade.py PAX_UPGRADE WORK DISKTOOLS PAX_INSTALL REPO

PAX_UPGRADE and PAX_INSTALL are tools/mkinstall's (modes upgrade and install), DISKTOOLS holds
tools/mkdisktools' paxgpt and paxfat. The installed disk is an image made here as pax-install
makes one (paxgpt's three partitions, paxfat's ESP holding the installer's limine.conf, mke2fs's
ext2 at the root's offset), and the installed root a directory beside it (`--root`, `--disk`,
`--model`, `--serial`: the program's own options for these rows). The archives are newc files
made here. The ESP is read back with mtools (a black box). pax-install and reboot are stand-ins in
the tool directory, so `apply` and the boot hook are seen to call them. The rows run as root (run as
a user, this starts itself again under `sudo -n`), the user's commands as uid 1000 (setpriv), all in
a directory of their own under TMPDIR (default /var/tmp) that uid 1000 can reach (removed at the end; WORK keeps
rows.txt).

Rows, each PASS or FAIL by name:
  P1 receive         the archive received, read back, renamed beside its digest
  P2 receive-digest  a digest that differs: refused, nothing kept, the earlier one intact
  P3 receive-word    a digest that is not 64 hex digits: refused
  P4 receive-cut     half the bytes: refused as a digest that differs
  P5 arm-user        arm as uid 1000: refused, it needs root
  P6 arm-edited      an ESP limine.conf that is not the installer's text: refused
  P7 arm-serial      a disk with no serial: refused
  P8 arm-space       a root with too little space: refused
  P9 arm-digest      the received file changed after its receive: refused, removed
  P10 arm-older      an image built before the installed one: refused
  P11 arm-same       the image already installed: refused
  P12 arm-entry      an archive with no /usr/share/pax-upgrade/entry: refused
  P13 arm-newc       bytes that are no newc archive: refused
  P14 arm            armed: the archive root's 0600 and its digest, the record, the attempts
                     file, the ESP's kernel and targets line, the armed configuration exactly
  P15 arm-second     a second arm: refused
  P16 clean-armed    clean while armed: refused
  P17 status         status as the user: the armed line
  P18 disarm         the ESP's configuration byte for byte the installer's again
  P19 arm-staged     armed again from the archive left staged
  P20 boot-refused   the hook under a staged kernel's refusal (its letter planted): disarmed, the
                     reason by name, a reboot
  P21 boot-chosen    the hook with no letter: disarmed, no reboot
  P22 apply-refused  pax-install refusing before any write: disarmed, the record gone
  P23 apply-stopped  pax-install stopping after its record: still armed
  P24 boot-rearm     an upgrade cut after its ESP phase: armed again, a reboot
  P25 apply          pax-install done: the verdict, the record gone, the configuration put back
  P26 boot-clean     the first boot after: the staged files removed, the ESP's kernel emptied
  P27 boot-verdict   the verdict cut: written at the first boot, then the files removed
  P28 install-armed  pax-install's --armed with a typed line, a seed, or without --upgrade: usage
  P29 arm-ext3       (px162) an ext3 root (mke2fs -t ext3; the ESP holding the ext3 install's text): armed,
                     its installed entry the ext3 one, exactly
  P30 disarm-ext3    the ext3 root's configuration byte for byte its installer's again
  P31 arm-ext3-text  an ext3 root whose ESP holds the ext2 text: refused as not the installer's text
  P32 boot-mount-error  the staged mount's errno before the attempts file: logged, disarmed and rebooted
  P49 arm-one-entry  an ext3 root whose menu is from before the maintenance entry: armed, that menu below the armed entry
  P50 disarm-one-entry  that menu byte for byte again
  P51 arm-edited-maintenance  the second entry edited by hand: refused as not the installer's text
The ext2 rows (P6, P14, P18-P20, P25) hold the ext2 root's texts byte for byte as before.
"""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from esp_fixture import limit_fat_free
import allow_removals_cases as allow

PROG, WORK, DISKTOOLS, INSTALL, REPO = map(Path, sys.argv[1:6])
ROOT_START, ESP_START, ESP_BYTES, MIB = 69206016, 2097152, 67108864, 1 << 20
MODEL, SERIAL = 'PX115 test disk', 'PX115-0001'
STAGE = 'var/lib/pax-upgrade'
bad = []
os.environ['MTOOLS_SKIP_CHECK'] = '1'


def say(s):
    print(s, flush=True)


def row(name, ok, why=''):
    if ok:
        say(f'PASS {name}')
    else:
        bad.append(name)
        say(f'FAIL {name}: {why}')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def rb(p):
    """A file's bytes, or None when it is not there (a red take reads what was never written)."""
    try:
        return Path(p).read_bytes()
    except OSError:
        return None


def rt(p):
    b = rb(p)
    return '' if b is None else b.decode(errors='replace')


def run(argv, **kw):
    return subprocess.run([str(a) for a in argv], capture_output=True, text=True, **kw)


def must(argv, **kw):
    r = run(argv, **kw)
    if r.returncode:
        raise RuntimeError(f'{argv[:3]}: exit {r.returncode}: {r.stderr[-600:]}')
    return r


def as_root(argv, env):
    return ['env', '-i'] + [f'{k}={v}' for k, v in env.items()] + [str(a) for a in argv]


def as_user(argv, env):
    return ['setpriv', '--reuid=1000', '--regid=1000', '--clear-groups', 'env', '-i'] + \
        [f'{k}={v}' for k, v in env.items()] + [str(a) for a in argv]


def newc(rows):
    out = bytearray()
    for ino, (name, data) in enumerate(sorted(rows.items()) + [('TRAILER!!!', b'')], 1):
        mode = 0o40755 if data is None else 0o100644
        data = data or b''
        enc = name.encode() + b'\0'
        fields = [ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(enc), 0]
        out += b'070701' + b''.join(f'{n:08x}'.encode() for n in fields) + enc
        out += b'\0' * (-len(out) % 4)
        out += data
        out += b'\0' * (-len(out) % 4)
    return bytes(out)


def config_text(uuid, profile='ext2', entries=2):
    """The installer's menu. An ext3 or ext4 root's has the maintenance entry second; `entries=1` is what installers
    wrote before it had one."""
    if profile in ('ext3', 'ext4') and entries == 2:
        entry = f'    protocol: limine\n    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype={profile} rw'
        return (f'timeout: 5\ndefault_entry: 1\nverbose: yes\nserial: yes\n\n/PAX {profile}\n{entry}\n\n'
                f'/PAX package maintenance\n{entry} pax.maintenance=pxg\n')
    if profile in ('ext3', 'ext4'):
        return (f'timeout: 5\nverbose: yes\nserial: yes\n\n/PAX {profile}\n    protocol: limine\n'
                f'    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype={profile} rw\n')
    return ('timeout: 5\nverbose: yes\nserial: yes\n\n/PAX ext2 developer preview\n    protocol: limine\n'
            f'    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype=ext2 rw\n')


def make_disk(img, root_mib, seed, profile='ext2', text=None, entries=2):
    start = 514 * MIB if profile == 'ext4' else ROOT_START
    first = start // 512
    last = (start + root_mib * MIB) // 512 - 1
    with open(img, 'wb') as f:
        f.truncate(start + root_mib * MIB + MIB)
    must([DISKTOOLS / 'paxgpt', '--seed', seed, img, f'1:esp:4096:{first - 1}:esp', f'2:linux:{first}:{last}:root',
          '3:bios:2048:4095:bios'])
    must([DISKTOOLS / 'paxfat', '--offset', ESP_START, '--seed', seed, 'mkfs', img, start - ESP_START])
    for d in ('/boot', '/boot/limine'):
        must([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'mkdir', img, d])
    dump = must([DISKTOOLS / 'paxgpt', '--dump', img]).stdout
    uuid = next(w.split('=', 1)[1].lower() for line in dump.splitlines() if line.startswith(f'{img}2 :')
                for w in (x.strip() for x in line.split(',')) if w.startswith('uuid='))
    conf = T / f'{img.stem}.conf'
    conf.write_text(config_text(uuid, text or profile, entries))
    must([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'copy', img, conf, '/boot/limine/limine.conf'])
    if profile == 'ext4':
        must([DISKTOOLS / 'paxext2', '--ext4-root', '--offset', start, root_mib * MIB, img])
    else:
        must(['mke2fs', '-q', '-F', '-t', profile, '-b', '4096', '-L', 'pax-root', '-E', f'offset={start}', img,
              str(root_mib * 256)])
    return uuid


def esp(img, path):
    r = subprocess.run(['mtype', '-i', f'{img}@@{ESP_START}', f'::{path}'], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def esp_bytes(img, path):
    out = T / 'esp-read'
    if out.exists():
        out.unlink()
    r = run(['mcopy', '-n', '-i', f'{img}@@{ESP_START}', f'::{path}', out])
    return out.read_bytes() if r.returncode == 0 else None


T = Path('/nonexistent')


def profile_rows():
    """Fixed archive and disk seed: the complete generated entries have stable hashes."""
    global T
    previous = T
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='profiles-', dir=WORK) as temp:
        T = Path(temp)
        try:
            profile_cases()
        finally:
            T = previous


def profile_cases():
    template = (REPO / 'user/install/pax-upgrade/entry').read_text()
    archive = newc({'boot': None, 'boot/pax': b'kernel payload', 'etc': None,
                    'etc/pax-release': b'kernel new test\nsource-date-epoch 2 -\n',
                    'usr/share/pax-upgrade/entry': template.encode()})
    digest = sha(archive)
    for profile, declared in [('ext2', 'ext2'), ('ext3', 'ext3'), ('ext4', 'ext4'), ('ext4', 'ext3')]:
        name = 'PU-profile-' + (profile if declared == profile else 'disagree')
        root = T / name
        for d in ('etc', 'var/lib', 'var/log', 'home'):
            (root / d).mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, HOME=str(root / 'home'), SUDO_USER='', SHELL='/bin/sh')
        disk = root / 'disk.img'
        uuid = make_disk(disk, 64, 'boot-profile', profile)
        (root / 'etc/pax-release').write_text('kernel old test\nsource-date-epoch 1 -\n')
        (root / 'etc/fstab').write_text(f'PARTUUID={uuid} / {declared} rw 0 1\ntmpfs /tmp tmpfs nosuid,nodev 0 0\n')
        args = [PROG, '--root', root, '--disk', disk, '--tool-dir', DISKTOOLS, '--model', MODEL, '--serial', SERIAL]
        received = subprocess.run([*args, 'receive', '--sha256', digest], input=archive, capture_output=True, env=env)
        if received.returncode:
            raise ValueError(received.stderr)
        def snapshot():
            files = {}
            for file in root.rglob('*'):
                if file.is_file():
                    with file.open('rb') as f:
                        files[file.relative_to(root)] = hashlib.file_digest(f, 'sha256').hexdigest()
            return files
        before = snapshot() if declared != profile else None
        r = run([*args, 'arm'], env=env)
        if declared != profile:
            row(name, r.returncode == 1 and 'fstab root type disagrees with the superblock' in r.stderr
                and before == snapshot(), f'exit {r.returncode} {r.stderr.strip()}')
            continue
        # The legacy staged boot asks for ext2 on both ext2 and ext3.
        first = template.replace('@PARTUUID@', uuid).replace('@SHA256@', digest)
        if profile == 'ext4':
            first = first.replace('rootfstype=ext2', 'rootfstype=ext4')
        want = ('timeout: 5\ndefault_entry: 1\n\n' + first + '\n' + config_text(uuid, profile).split('\n\n', 1)[1]).encode()
        got = esp(disk, '/boot/limine/limine.conf') or b''
        say(f'DIGEST {name} {sha(got)}')
        row(name, r.returncode == 0 and got == want,
            f'configuration sha256 {sha(got)}; exit {r.returncode} {r.stderr.strip()}')


def allow_rows():
    """One clean root/ESP per case; actual arm and receive, never boot the staged fixture."""
    tools = T / 'allow-tools'
    tools.mkdir()
    for name in ('paxgpt', 'paxfat'):
        shutil.copy(DISKTOOLS / name, tools / name)
    reboot = tools / 'reboot'
    reboot.write_text('#!/bin/sh\necho reboot >> "$(dirname "$0")/reboots"\n')
    reboot.chmod(0o755)
    program = tools / 'pax-upgrade'  # a user runs `receive`: the build directory may be closed to them
    shutil.copy(PROG, program)
    program.chmod(0o755)
    image = T / 'allow-base.img'
    uuid = make_disk(image, 64, 'allow-removals-rows', 'ext3')
    kernel = b'arm fixture kernel\n' * 10000
    entry = (REPO / 'user/install/pax-upgrade/entry').read_bytes()
    for case in allow.CASES:
        w = T / case.name
        root = w / 'root'
        home = root / 'home/wolf'
        receipt = home / '.pax-upgrade'
        stage = root / STAGE
        for p in (home, root / 'etc', root / 'var/lib', root / 'var/log'):
            p.mkdir(parents=True, exist_ok=True)
        os.chown(home, 1000, 1000)
        (root / 'etc/fstab').write_text(f'PARTUUID={uuid} / ext3 rw 0 1\n')
        (root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\nwolf:x:1000:1000:wolf:/home/wolf:/bin/sh\n')
        files = allow.installed(not case.unknown)
        if case.trial:
            (root / 'var/lib/paxage').mkdir(mode=0o700)
            files[allow.CLIENT_RECORD] = b'not a client record\n' if case.trial == 'malformed' else allow.record(case.trial == 'open')
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if name == allow.CLIENT_RECORD:
                path.chmod(0o600)
        disk = w / 'disk.img'
        must(['cp', '--sparse=always', image, disk])
        if case.variant == 'no-space':
            limit_fat_free(disk, ESP_START, 1)
        rows_ = allow.incoming(case.variant, kernel, entry)
        archive = newc(rows_) if rows_ is not None else b'not a newc archive\n'
        archive_file = w / 'image.cpio'
        archive_file.write_bytes(archive)
        argv = [program, '--root', root, '--disk', disk, '--model', MODEL, '--serial', SERIAL, '--tool-dir', tools]
        received = subprocess.run(as_user([*argv, 'receive', '--sha256', sha(archive)], {'HOME': home, 'PATH': '/usr/bin:/bin'}),
                                  input=archive, capture_output=True)
        if received.returncode != 0:
            row(case.name, False, f'receive setup failed: {received.stderr.decode(errors="replace")}')
            continue
        before = {path.name: path.read_bytes() for path in receipt.iterdir()}
        with disk.open('rb') as f:
            disk_before = hashlib.file_digest(f, 'sha256').hexdigest()
        (tools / 'reboots').unlink(missing_ok=True)
        r = run(as_root([*argv, 'arm', *case.args], {'HOME': str(root / 'home'), 'SUDO_USER': 'wolf', 'PATH': '/usr/bin:/bin'}))
        why = allow.messages(case, r.returncode, r.stdout, r.stderr)
        if not why and any(rb(root / p) != data for p, data in files.items()):
            why = 'installed files or the client trial record changed'
        if not why and case.receipt == 'armed':
            if not (stage / 'armed').is_file() or rb(stage / 'staged/archive') != archive or (receipt / 'received').exists():
                why = 'the arm record, staged payload, or receipt movement is wrong'
        elif not why:
            with disk.open('rb') as f:
                same = disk_before == hashlib.file_digest(f, 'sha256').hexdigest()
            after = {path.name: path.read_bytes() for path in receipt.iterdir()}
            if not same or stage.exists() or after != (before if case.receipt == 'received' else {}):
                why = 'a refusal changed the disk, staging area, or receipt unexpectedly'
        if not why and ((tools / 'reboots').exists() != (case.code == 0 and allow.BOOT in case.args)):
            why = 'the reboot stand-in was or was not called unexpectedly'
        row(case.name, not why, f'{why}: stdout={r.stdout.strip()!r}; stderr={r.stderr.strip()!r}')
        shutil.rmtree(w)


def main():
    global T
    T = Path(tempfile.mkdtemp(prefix='pax-upgrade-rows-', dir=os.environ.get('TMPDIR', '/var/tmp')))
    T.chmod(0o755)
    try:
        if sys.argv[6:] == ['--allow-rows']:
            allow_rows()
            return int(bool(bad))
        status = rows()
        allow_rows()
        profile_rows()
        return int(bool(status or bad))
    finally:
        WORK.mkdir(parents=True, exist_ok=True)
        (T / 'rows.txt').write_text(''.join(f'FAIL {b}\n' for b in bad) or 'every row held\n')
        shutil.rmtree(T, ignore_errors=True)


def rows():
    # The tool directory: the real paxgpt and paxfat; pax-install and reboot stand-ins.
    tools = T / 'tools'
    tools.mkdir()
    for t in ('paxgpt', 'paxfat'):
        shutil.copy(DISKTOOLS / t, tools / t)
    (tools / 'reboot').write_text('#!/bin/sh\necho reboot >> "$(dirname "$0")/reboots"\n')
    (tools / 'pax-install').write_text(
        '#!/bin/sh\nd=$(dirname "$0")\necho "$@" >> "$d/pax-install.args"\nmode=$(cat "$d/pax-install.mode")\n'
        'case $mode in ok) exit 0 ;; refuse) exit 1 ;; stop) mkdir -p "$(cat "$d/target")/etc/pax-install"; '
        ': > "$(cat "$d/target")/etc/pax-install/upgrading"; exit 1 ;; esac\nexit 3\n')
    for t in ('reboot', 'pax-install'):
        (tools / t).chmod(0o755)
    # The installed root and its disk.
    R = T / 'root'
    for d in ('etc', 'home/wolf', 'var/log', 'var/lib', 'mnt'):
        (R / d).mkdir(parents=True, exist_ok=True)
    disk = T / 'disk.img'
    uuid = make_disk(disk, 64, 'px115-rows')
    (R / 'etc/fstab').write_text(f'PARTUUID={uuid} / ext2 rw 0 1\ntmpfs /tmp tmpfs nosuid,nodev 0 0\n')
    old_rel = 'kernel ' + 'a' * 40 + ' ' + 'b' * 64 + '\nsource-date-epoch 1000 -\n'
    (R / 'etc/pax-release').write_text(old_rel)
    (R / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\nwolf:x:1000:1000:wolf:/home/wolf:/bin/sh\n')
    os.chown(R / 'home/wolf', 1000, 1000)
    shutil.copy(PROG, T / 'pax-upgrade')
    small = T / 'small.img'
    make_disk(small, 8, 'px115-rows')  # the same seed: the same PARTUUID, the same fstab line
    edited = T / 'edited.img'
    shutil.copy(disk, edited)
    mine = T / 'mine.conf'
    mine.write_text(config_text(uuid) + '# mine\n')
    must([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'replace', edited, mine, '/boot/limine/limine.conf'])
    installer_conf = esp(disk, '/boot/limine/limine.conf')
    # The archives.
    kernel = os.urandom(200000)
    entry = (REPO / 'user/install/pax-upgrade/entry').read_bytes()
    new_rel = 'kernel ' + 'c' * 40 + ' ' + 'd' * 64 + '\nsource-date-epoch 2000 -\n'
    base = {'boot': None, 'boot/pax': kernel, 'etc': None, 'usr/share/pax-upgrade': None,
            'usr/share/pax-upgrade/entry': entry, 'var': None, 'var/filler': os.urandom(1 << 20)}
    arch = {}
    for name, rel, with_entry in (('new', new_rel, True), ('older', old_rel.replace('1000', '500').replace('a' * 40, 'e' * 40), True),
                                  ('same', old_rel, True), ('noentry', new_rel, False)):
        rows = dict(base, **{'etc/pax-release': rel.encode()})
        if not with_entry:
            del rows['usr/share/pax-upgrade/entry']
        arch[name] = T / f'{name}.cpio'
        arch[name].write_bytes(newc(rows))
    arch['big'] = T / 'big.cpio'
    arch['big'].write_bytes(newc(dict(base, **{'etc/pax-release': new_rel.encode(), 'var/pad': os.urandom(12 * MIB)})))
    arch['junk'] = T / 'junk.cpio'
    arch['junk'].write_bytes(os.urandom(300000))
    for p in list(arch.values()) + [tools, R, T]:
        p.chmod(0o755) if p.is_dir() else p.chmod(0o644)
    home = R / 'home/wolf'
    rdir = home / '.pax-upgrade'
    uenv = {'HOME': home, 'PATH': '/usr/bin:/bin'}
    renv = {'HOME': '/root', 'SUDO_USER': 'wolf', 'PATH': '/usr/bin:/bin'}
    opts = ['--root', R, '--disk', disk, '--model', MODEL, '--serial', SERIAL, '--tool-dir', tools]

    def up(cmd, disk_=None, serial=SERIAL, user=False, stdin=None, root=None):
        o = ['--root', root or R, '--disk', disk_ or disk, '--model', MODEL, '--serial', serial, '--tool-dir', tools]
        argv = [T / 'pax-upgrade'] + o + cmd
        argv = as_user(argv, uenv) if user else as_root(argv, renv)
        with open(stdin, 'rb') if stdin else open(os.devnull, 'rb') as f:
            return subprocess.run(argv, stdin=f, capture_output=True, text=True)

    def receive(name, digest=None, data=None):
        src = arch[name]
        if data is not None:
            src = T / 'part.cpio'
            src.write_bytes(data)
            src.chmod(0o644)
        return up(['receive', '--sha256', digest or sha(arch[name].read_bytes())], user=True, stdin=src)

    def says(r, text):
        return text in r.stdout + r.stderr

    def log():
        p = R / 'var/log/pax-upgrade.log'
        return p.read_text() if p.exists() else ''

    def reboots():
        p = tools / 'reboots'
        n = len(p.read_text().splitlines()) if p.exists() else 0
        return n

    new_sha = sha(arch['new'].read_bytes())
    # P1-P4: receive.
    r = receive('new')
    got = rb(rdir / 'received') or b''
    row('P1 receive', r.returncode == 0 and got == arch['new'].read_bytes() and
        rt(rdir / 'received.sha256') == f'{new_sha} {len(got)}\n' and not (rdir / 'incoming').exists(),
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    r = receive('older', digest=new_sha)
    row('P2 receive-digest', r.returncode == 1 and says(r, f'not {new_sha}; nothing kept') and
        rb(rdir / 'received') == arch['new'].read_bytes() and not (rdir / 'incoming').exists(),
        f'exit {r.returncode}: {r.stderr}')
    r = up(['receive', '--sha256', 'abc'], user=True, stdin=arch['new'])
    row('P3 receive-word', r.returncode == 1 and says(r, '64 lowercase hex digits'), f'exit {r.returncode}: {r.stderr}')
    half = arch['new'].read_bytes()[:150000]
    r = receive('new', data=half)
    row('P4 receive-cut', r.returncode == 1 and says(r, f'the {len(half)} bytes that arrived have sha256 {sha(half)}') and
        rb(rdir / 'received') == arch['new'].read_bytes(), f'exit {r.returncode}: {r.stderr}')
    # P5-P13: arm's refusals, each before the configuration is touched.
    r = up(['arm'], user=True)
    row('P5 arm-user', r.returncode == 1 and says(r, 'arm refused: it needs root'), f'exit {r.returncode}: {r.stderr}')
    r = up(['arm'], disk_=edited)
    row('P6 arm-edited', r.returncode == 1 and says(r, "limine.conf is not the installer's text") and
        esp(edited, '/boot/limine/limine.conf') == mine.read_bytes(), f'exit {r.returncode}: {r.stderr}')
    r = up(['arm'], serial='')
    row('P7 arm-serial', r.returncode == 1 and says(r, 'reports no model or no serial'), f'exit {r.returncode}: {r.stderr}')
    r = up(['arm'], disk_=small)
    row('P8 arm-space', r.returncode == 1 and says(r, 'too little space') and (rdir / 'received').exists(),
        f'exit {r.returncode}: {r.stderr}')
    # One byte changed in place after the receive (an x where the archive's last file ends).
    at = len(arch['new'].read_bytes()) - 200
    ch = 'y' if arch['new'].read_bytes()[at] == ord('x') else 'x'
    subprocess.run(as_root(['sh', '-c', f'printf {ch} | dd of={rdir / "received"} bs=1 seek={at} conv=notrunc 2>/dev/null'], renv))
    r = up(['arm'])
    row('P9 arm-digest', r.returncode == 1 and says(r, f'not the {new_sha} it was received with; removed') and
        not (R / STAGE / 'staged/archive').exists(), f'exit {r.returncode}: {r.stderr}')
    for name, rid, text in (('older', 'P10 arm-older', 'an older image'), ('same', 'P11 arm-same', 'the image already installed'),
                            ('noentry', 'P12 arm-entry', 'carries no /usr/share/pax-upgrade/entry'),
                            ('junk', 'P13 arm-newc', 'not a newc archive')):
        rr = receive(name)
        r = up(['arm'])
        row(rid, rr.returncode == 0 and r.returncode == 1 and says(r, text) and not (R / STAGE / 'staged/archive').exists() and
            esp(disk, '/boot/limine/limine.conf') == installer_conf, f'exit {r.returncode}: {r.stdout}{r.stderr}')
        # A refusal that did not happen leaves an arm; taken back, so each row stands alone (a plant is red at its own).
        if (R / STAGE / 'armed').exists():
            up(['disarm'])
            up(['clean'])
    # P33: if the last planned ESP replacement is one cluster short, arm
    # refuses before moving the receipt, making a record or touching the disk.
    # With exactly enough space the same archive is accepted (P34).
    def disk_sha(img):
        with img.open('rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest()

    conf = ('timeout: 5\ndefault_entry: 1\n\n' +
            entry.decode().replace('@PARTUUID@', uuid).replace('@SHA256@', new_sha) + '\n' +
            config_text(uuid).split('\n\n', 1)[1]).encode()
    # Kernel, each of the two missing parent directories, the targets file,
    # then the configuration written beside its old chain.
    esp_need = (len(kernel) + 511) // 512 + 3 + (len(conf) + 511) // 512
    for rid, count in [('P33 arm-esp-short', esp_need - 1), ('P34 arm-esp-exact', esp_need)]:
        cramped = T / ('cramped-' + str(count) + '.img')
        shutil.copyfile(disk, cramped)
        limit_fat_free(cramped, ESP_START, count)
        received = receive('new')
        receipt = {p.name: p.read_bytes() for p in rdir.iterdir()}
        before = disk_sha(cramped)
        r = up(['arm'], disk_=cramped)
        st = R / STAGE
        reason = f"{cramped}'s EFI partition: esp-space: need {esp_need * 512} bytes, have {count * 512}"
        if count < esp_need:
            ok = (r.returncode == 1 and says(r, reason) and disk_sha(cramped) == before and
                  receipt == {p.name: p.read_bytes() for p in rdir.iterdir()} and
                  not (st / 'armed').exists() and not (st / 'staged/archive').exists())
        else:
            ok = (r.returncode == 0 and (st / 'armed').exists() and
                  esp_bytes(cramped, '/pax-upgrade/pax') == kernel and
                  esp(cramped, '/boot/limine/limine.conf') == conf)
        row(rid, received.returncode == 0 and ok, f'exit {r.returncode}: {r.stdout}{r.stderr}')
        if (st / 'armed').exists():
            up(['disarm'], disk_=cramped)
        up(['clean'], disk_=cramped)
        cramped.unlink()
    # Refuse kind changes and component removals before staging or EFI writes.
    refusal_disk = T / 'impact.img'
    impact_base = 'wolf compiler sha\nligature linker sha\nstd library sha\n'
    installed = old_rel + 'image-kind dev -\n' + impact_base
    newer = new_rel + 'image-kind dev -\n' + impact_base
    without = newer.replace('wolf compiler sha\n', '')
    other = newer.replace('image-kind dev -', 'image-kind release -')
    installed_manifest = R / 'etc/pax-install/manifest'
    installed_manifest.parent.mkdir()
    installed_manifest.write_text('pax-install manifest v1\ncommit old\nkernel -\nrelease -\nfiles -\nsource test\n'
                                  'f 0755 0 0 1 - /usr/bin/warren\nf 0755 0 0 1 - /bin/fsck.ext2\n'
                                  'g 0644 0 0 1 - /etc/fstab\n')
    for rid, old_id, new_id, args, should_arm, words in [
        ('P35 arm-missing-component', installed, without, [], False, ['component missing from the new image: wolf']),
        ('P36 arm-other-kind', installed, other, [], False, ['the installed image is development; the new image is release']),
        ('P37 arm-removals', installed, other.replace('wolf compiler sha\n', ''), [], False,
         ['component missing from the new image: wolf', 'path dropped by the new image: /usr/bin/warren',
          'path dropped by the new image: /bin/fsck.ext2']),
        ('P38 arm-unknown-legacy-kind', installed.replace('image-kind dev -\n', ''), newer, [], True,
         ['the installed image does not say whether it is a development or a release image']),
        ('P39 arm-normal-newer', installed, newer, [], True, []),
    ]:
        (R / 'etc/pax-release').write_text(old_id)
        shutil.copyfile(disk, refusal_disk)
        arch['impact'] = T / 'impact.cpio'
        arch['impact'].write_bytes(newc(dict(base, **{'etc/pax-release': new_id.encode()})))
        rr = receive('impact')
        receipt = {f.name: f.read_bytes() for f in rdir.iterdir()}
        before = disk_sha(refusal_disk)
        r = up(['arm', *args], disk_=refusal_disk)
        staged = R / STAGE / 'staged/archive'
        armed = R / STAGE / 'armed'
        ok = rr.returncode == 0 and all(says(r, w) for w in words) and not says(r, 'path dropped by the new image: /etc/fstab')
        if should_arm:
            ok = ok and r.returncode == 0 and armed.exists() and staged.exists()
        else:
            ok = (ok and r.returncode == 1 and says(r, 'pax-upgrade: arm refused:') and not armed.exists() and not staged.exists()
                  and disk_sha(refusal_disk) == before and receipt == {f.name: f.read_bytes() for f in rdir.iterdir()})
        row(rid, ok, f'exit {r.returncode}: {r.stdout}{r.stderr}')
        if armed.exists():
            up(['disarm'], disk_=refusal_disk)
        up(['clean'], disk_=refusal_disk)
        refusal_disk.unlink()
    installed_manifest.unlink()
    installed_manifest.parent.rmdir()
    (R / 'etc/pax-release').write_text(old_rel)
    # Order belongs to individual component streams, not the image epoch.
    order_path = 'etc/pax-release-order'
    old_revisions = {'wolf': '1' * 40, 'pelt': '2' * 40}
    new_revisions = {'wolf': '3' * 40, 'pelt': '4' * 40}
    urls = {'wolf': 'https://github.com/wolffe-lang/wolf-lang', 'pelt': 'https://github.com/wolffe-lang/pelt'}

    def component_release(rel, revs):
        return (rel + 'image-kind dev -\n' + ''.join(f'{n} {rev} {"b" * 64}\n' for n, rev in sorted(revs.items()))).encode()

    def order(revs, counts, aliases=False):
        if counts is None:
            return None
        return ('pax-release-order v1\n' + ''.join(
            f'{n} {rev} {urls["pelt" if aliases else n]}#{"off-trunk" if counts[n] is None else "refs/heads/trunk"} '
            f'{"-" if counts[n] is None else counts[n]}\n' for n, rev in sorted(revs.items()))).encode()

    installed_order = R / order_path
    original_disk_sha = disk_sha(disk)
    for rid, old_counts, newer_ids, new_counts, should_arm, words in [
        ('P40 arm-all-older', {'wolf': 10, 'pelt': 20}, new_revisions, {'wolf': 9, 'pelt': 19}, False,
         [f'component downgrade: wolf {old_revisions["wolf"]} (10) -> {new_revisions["wolf"]} (9)',
          f'component downgrade: pelt {old_revisions["pelt"]} (20) -> {new_revisions["pelt"]} (19)']),
        ('P41 arm-one-older', {'wolf': 10, 'pelt': 20}, new_revisions, {'wolf': 9, 'pelt': 21}, False,
         [f'component downgrade: wolf {old_revisions["wolf"]} (10) -> {new_revisions["wolf"]} (9)']),
        ('P42 arm-rebuilt-same-order', {'wolf': 10, 'pelt': 20}, old_revisions, {'wolf': 10, 'pelt': 20}, True,
         ['component order: 0 older, 2 unchanged, 0 newer, 0 unknown']),
        ('P43 arm-legacy-order-unknown', None, new_revisions, None, True,
         ['component order unknown: wolf', 'component order unknown: pelt']),
        ('P44 arm-off-trunk-order-unknown', {'wolf': 10, 'pelt': 20}, new_revisions, {'wolf': None, 'pelt': 21}, True,
         ['component order unknown: wolf', 'component order: 0 older, 0 unchanged, 1 newer, 1 unknown']),
        ('P45 arm-invalid-reused-sequence', {'wolf': 10, 'pelt': 20}, new_revisions, {'wolf': 10, 'pelt': 21}, False,
         ['invalid component order: wolf reuses sequence 10']),
        ('P46 arm-components-newer', {'wolf': 10, 'pelt': 20}, new_revisions, {'wolf': 11, 'pelt': 21}, True,
         ['component order: 0 older, 0 unchanged, 2 newer, 0 unknown']),
        ('P47 arm-invalid-stream-aliases', {'wolf': 10, 'pelt': 10}, new_revisions, {'wolf': 10, 'pelt': 10}, False,
         [f"invalid component order: the new image's {urls['pelt']}#refs/heads/trunk sequence 10 names "
          f'{new_revisions["pelt"]} (pelt) and {new_revisions["wolf"]} (wolf)']),
        ('P48 arm-legal-stream-aliases', {'wolf': 10, 'pelt': 10}, {'wolf': '2' * 40, 'pelt': '2' * 40},
         {'wolf': 10, 'pelt': 10}, True, ['component order: 0 older, 2 unchanged, 0 newer, 0 unknown']),
    ]:
        aliases = rid.startswith(('P47 ', 'P48 '))
        installed_ids = {'wolf': '2' * 40, 'pelt': '2' * 40} if aliases else old_revisions
        (R / 'etc/pax-release').write_bytes(component_release(old_rel, installed_ids))
        installed_order.unlink(missing_ok=True)
        if old_counts is not None:
            installed_order.write_bytes(order(installed_ids, old_counts, aliases))
        candidate = dict(base, **{'etc/pax-release': component_release(new_rel, newer_ids)})
        if new_counts is not None:
            candidate[order_path] = order(newer_ids, new_counts, aliases)
        order_disk = T / 'order.img'
        must(['cp', '--sparse=always', disk, order_disk])
        arch['order'] = T / 'order.cpio'
        arch['order'].write_bytes(newc(candidate))
        rr = receive('order')
        receipt = {f.name: f.read_bytes() for f in rdir.iterdir()}
        before = disk_sha(order_disk)
        r = up(['arm'], disk_=order_disk)
        staged = R / STAGE / 'staged/archive'
        armed = R / STAGE / 'armed'
        ok = rr.returncode == 0 and all(says(r, word) for word in words)
        if should_arm:
            ok = ok and r.returncode == 0 and armed.exists() and staged.exists()
        else:
            ok = (ok and r.returncode == 1 and says(r, 'pax-upgrade: arm refused:') and not armed.exists() and not staged.exists()
                  and disk_sha(order_disk) == before and receipt == {f.name: f.read_bytes() for f in rdir.iterdir()})
        row(rid, ok, f'exit {r.returncode}: {r.stdout}{r.stderr}')
        if armed.exists():
            up(['disarm'], disk_=order_disk)
        up(['clean'], disk_=order_disk)
        order_disk.unlink()
    installed_order.unlink(missing_ok=True)
    (R / 'etc/pax-release').write_text(old_rel)
    assert disk_sha(disk) == original_disk_sha
    # P14: armed.
    receive('new')
    r = up(['arm'])
    st = R / STAGE
    staged = st / 'staged/archive'
    s = os.stat(staged) if staged.exists() else None
    conf = esp(disk, '/boot/limine/limine.conf') or b''
    want = ('timeout: 5\ndefault_entry: 1\n\n' +
            entry.decode().replace('@PARTUUID@', uuid).replace('@SHA256@', new_sha) + '\n' +
            config_text(uuid).split('\n\n', 1)[1]).encode()
    rec = rt(st / 'armed')
    checks = {
        'exit 0': r.returncode == 0,
        'the archive root\'s 0600 and its digest': s is not None and s.st_uid == 0 and s.st_mode & 0o777 == 0o600 and sha(staged.read_bytes()) == new_sha,
        'the stage 0700': st.exists() and (st.stat().st_mode & 0o777) == 0o700,
        'nothing left received': not (rdir / 'received').exists(),
        'the attempts file': rb(st / 'attempts') == b'00000000',
        'the record': rec.startswith(f'pax-upgrade armed v1\nsha256 {new_sha}\n') and f'\npartuuid {uuid}\n' in rec and
                      f'\nmodel {MODEL}\nserial {SERIAL}\n' in rec and f'\nrelease {sha(new_rel.encode())}\n' in rec and
                      '\nto ' + 'c' * 40 + '\n' in rec and '\nbuilt 2000\n' in rec,
        'the ESP kernel': esp_bytes(disk, '/pax-upgrade/pax') == kernel,
        'the targets line': esp(disk, '/pax/install-targets') == f'model={MODEL} serial={SERIAL}\n'.encode(),
        'the armed configuration': conf == want,
        'the log': ' armed to ' + 'c' * 40 in log(),
    }
    row('P14 arm', all(checks.values()), f'{[k for k, v in checks.items() if not v]}: {r.stdout}{r.stderr}\n{conf.decode(errors="replace")}')
    receive('new')
    r = up(['arm'])
    row('P15 arm-second', r.returncode == 1 and says(r, 'an upgrade is armed already'), f'exit {r.returncode}: {r.stderr}')
    r = up(['clean'])
    row('P16 clean-armed', r.returncode == 1 and says(r, 'clean refused: an upgrade is armed') and staged.exists(),
        f'exit {r.returncode}: {r.stderr}')
    r = up(['status'], user=True)
    row('P17 status', r.returncode == 0 and 'state: ' in r.stdout and ' armed to ' in r.stdout and
        f'received: {rdir}/received' in r.stdout, f'exit {r.returncode}: {r.stdout}{r.stderr}')
    r = up(['disarm'])
    row('P18 disarm', r.returncode == 0 and esp(disk, '/boot/limine/limine.conf') == installer_conf and
        not (st / 'armed').exists() and not (st / 'attempts').exists() and staged.exists() and ' disarmed ' in log(),
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    subprocess.run(as_root(['rm', '-f', rdir / 'received', rdir / 'received.sha256'], renv))
    r = up(['arm'])
    row('P19 arm-staged', r.returncode == 0 and esp(disk, '/boot/limine/limine.conf') == want and (st / 'armed').exists(),
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    # P20, P21: the boot hook under the installed root while armed.
    subprocess.run(as_root(['sh', '-c', f'printf 1000000D > {st / "attempts"}'], renv))
    n = reboots()
    r = up(['boot'])
    row('P20 boot-refused', r.returncode == 0 and esp(disk, '/boot/limine/limine.conf') == installer_conf and
        not (st / 'armed').exists() and reboots() == n + 1 and " not-applied the staged archive's sha256 was not the armed one; disarmed" in log(),
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    up(['arm'])
    n = reboots()
    r = up(['boot'])
    row('P21 boot-chosen', r.returncode == 0 and esp(disk, '/boot/limine/limine.conf') == installer_conf and
        reboots() == n and 'chosen at the menu' in (log().splitlines() or [''])[-1], f'exit {r.returncode}: {r.stdout}{r.stderr}')
    # An early mount failure precedes the attempts-file lookup. Only
    # this boot's report can distinguish it from choosing the old entry.
    (R / 'proc').mkdir(exist_ok=True)
    (R / 'proc/pax-boot').write_text('boot 9\nstaged-mount-error 22\n')
    up(['arm'])
    n = reboots()
    r = up(['boot'])
    diagnosis = 'the staged root did not mount (errno 22)'
    row('P32 boot-mount-error', r.returncode == 0 and diagnosis in r.stdout and diagnosis in (log().splitlines() or [''])[-1]
        and 'chosen at the menu' not in r.stdout and reboots() == n + 1 and not (st / 'armed').exists()
        and esp(disk, '/boot/limine/limine.conf') == installer_conf, f'exit {r.returncode}: {r.stdout}{r.stderr}')
    (R / 'proc/pax-boot').unlink()
    # P22-P27: apply (its root at --root A, A/mnt/target the installed root) and the hook after it.
    A = T / 'applyroot'
    (A / 'mnt').mkdir(parents=True)
    (A / 'mnt/target').symlink_to(R)
    (tools / 'target').write_text(str(R))

    def apply(mode):
        (tools / 'pax-install.mode').write_text(mode)
        return up(['apply'], root=A)

    up(['arm'])
    r = apply('refuse')
    row('P22 apply-refused', r.returncode == 1 and esp(disk, '/boot/limine/limine.conf') == installer_conf and
        not (st / 'armed').exists() and ' refused pax-install --upgrade exited 1 before any write' in log() and
        rt(tools / 'pax-install.args').splitlines()[-1:] == [f'--upgrade --armed {A}/mnt/target/{STAGE}/armed'],
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    up(['arm'])
    r = apply('stop')
    row('P23 apply-stopped', r.returncode == 1 and esp(disk, '/boot/limine/limine.conf') == want and
        (st / 'armed').exists() and ' stopped pax-install --upgrade exited 1 after its writes began' in log(),
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    # The upgrade's ESP phase wrote the installer's configuration, and then the power went.
    conf_file = T / 'installer.conf'
    conf_file.write_bytes(installer_conf)
    must(as_root([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'replace', disk, conf_file, '/boot/limine/limine.conf'], renv))
    n = reboots()
    r = up(['boot'])
    row('P24 boot-rearm', r.returncode == 0 and esp(disk, '/boot/limine/limine.conf') == want and reboots() == n + 1 and
        ' re-armed ' in log(), f'exit {r.returncode}: {r.stdout}{r.stderr}')
    subprocess.run(as_root(['rm', '-f', R / 'etc/pax-install/upgrading'], renv))
    r = apply('ok')
    row('P25 apply', r.returncode == 0 and esp(disk, '/boot/limine/limine.conf') == installer_conf and
        not (st / 'armed').exists() and ' upgraded to ' in (log().splitlines() or [''])[-1], f'exit {r.returncode}: {r.stdout}{r.stderr}')
    r = up(['boot'])
    row('P26 boot-clean', r.returncode == 0 and not staged.exists() and esp_bytes(disk, '/pax-upgrade/pax') == b'' and
        ' cleaned after the upgrade' in log(), f'exit {r.returncode}: {r.stdout}{r.stderr}')
    receive('new')
    up(['arm'])
    must(as_root([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'replace', disk, conf_file, '/boot/limine/limine.conf'], renv))
    (R / 'etc/pax-release').write_text(new_rel)
    r = up(['boot'])
    lines = [''] * 2 + log().splitlines()
    row('P27 boot-verdict', r.returncode == 0 and 'the verdict written at its first boot' in lines[-2] and
        ' cleaned after the upgrade' in lines[-1] and not (st / 'armed').exists() and not staged.exists(),
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    (R / 'etc/pax-release').write_text(old_rel)
    ok = True
    for argv in (['--upgrade', '--armed', 'R', '--seed', 's', '--confirm', 'c'], ['--armed', 'R'],
                 ['--upgrade', '--armed', 'R', '--allow-list', 'L']):
        r = run([INSTALL] + argv)
        ok = ok and r.returncode == 2 and 'usage: pax-install' in r.stderr
    row('P28 install-armed', ok, 'a usage refusal was not exit 2')
    # px162: an ext3 root, the installer's default since px162: its own texts, read from its superblock.
    disk3 = T / 'disk3.img'
    make_disk(disk3, 64, 'px115-rows', 'ext3')  # the same seed: the same PARTUUID and fstab line
    wrong3 = T / 'wrong3.img'
    make_disk(wrong3, 64, 'px115-rows', 'ext3', text='ext2')
    fstab2 = (R / 'etc/fstab').read_text()
    (R / 'etc/fstab').write_text(f'PARTUUID={uuid} / ext3 rw 0 1\ntmpfs /tmp tmpfs nosuid,nodev 0 0\n')
    installer3 = esp(disk3, '/boot/limine/limine.conf')
    want3 = ('timeout: 5\ndefault_entry: 1\n\n' +
             entry.decode().replace('@PARTUUID@', uuid).replace('@SHA256@', new_sha) + '\n' +
             config_text(uuid, 'ext3').split('\n\n', 1)[1]).encode()
    receive('new')
    r = up(['arm'], disk_=disk3)
    conf3 = esp(disk3, '/boot/limine/limine.conf') or b''
    row('P29 arm-ext3', r.returncode == 0 and installer3 == config_text(uuid, 'ext3').encode() and conf3 == want3,
        f'exit {r.returncode}: {r.stdout}{r.stderr}\n{conf3.decode(errors="replace")}')
    r = up(['disarm'], disk_=disk3)
    row('P30 disarm-ext3', r.returncode == 0 and esp(disk3, '/boot/limine/limine.conf') == installer3 and
        not (st / 'armed').exists(), f'exit {r.returncode}: {r.stdout}{r.stderr}')
    up(['clean'], disk_=disk3)
    receive('new')
    r = up(['arm'], disk_=wrong3)
    row('P31 arm-ext3-text', r.returncode == 1 and says(r, "limine.conf is not the installer's text") and
        esp(wrong3, '/boot/limine/limine.conf') == config_text(uuid, 'ext2').encode(), f'exit {r.returncode}: {r.stderr}')
    # The menu of installers before the maintenance entry: armed as it is, and put back as it was. An upgrade that was cut
    # or refused can leave it beside a newer pax-upgrade.
    before3 = T / 'before3.img'
    make_disk(before3, 64, 'px115-rows', 'ext3', entries=1)
    one = config_text(uuid, 'ext3', 1).encode()
    receive('new')
    r = up(['arm'], disk_=before3)
    want1 = want3.split(b'\n/PAX ext3\n')[0] + b'\n' + one.split(b'\n\n', 1)[1]
    got1 = esp(before3, '/boot/limine/limine.conf') or b''
    row('P49 arm-one-entry', r.returncode == 0 and got1 == want1, f'exit {r.returncode}: {r.stderr}\n{got1.decode(errors="replace")}')
    r = up(['disarm'], disk_=before3)
    row('P50 disarm-one-entry', r.returncode == 0 and esp(before3, '/boot/limine/limine.conf') == one,
        f'exit {r.returncode}: {r.stdout}{r.stderr}')
    up(['clean'], disk_=before3)
    # Edited in the second entry alone: still the owner's text, never merged.
    edited = T / 'edited.conf'
    edited.write_bytes(config_text(uuid, 'ext3').encode().replace(b'pax.maintenance=pxg', b'pax.maintenance=pxg quiet'))
    must([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'replace', disk3, edited, '/boot/limine/limine.conf'])
    receive('new')
    r = up(['arm'], disk_=disk3)
    row('P51 arm-edited-maintenance', r.returncode == 1 and says(r, "limine.conf is not the installer's text") and
        esp(disk3, '/boot/limine/limine.conf') == edited.read_bytes(), f'exit {r.returncode}: {r.stderr}')
    (R / 'etc/fstab').write_text(fstab2)
    say(f'pax-upgrade rows: {51 - len(bad)} of 51 held' + (f'; failed: {", ".join(bad)}' if bad else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[6:] == ['--profiles']:
        if os.geteuid() != 0: sys.exit('profiles require the isolated root test environment')
        profile_rows()
        sys.exit(int(bool(bad)))
    if sys.argv[6:] == ['--allow-rows'] and os.geteuid() != 0:
        sys.exit('allow-removals rows require the isolated root test environment')
    if os.geteuid() != 0:
        os.execvp('sudo', ['sudo', '-n', sys.executable, '-I', *sys.argv])
    sys.exit(main())
