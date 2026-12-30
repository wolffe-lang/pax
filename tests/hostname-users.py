"""Offline PAX image tests. The only SSH destination is a disposable guest's loopback forward."""
from pathlib import Path
import csv
import hashlib
import os
import re
import runpy
import secrets
import select
import shutil
import socket
import struct
import subprocess as sp
import sys
import time

I, O = map(Path, sys.argv[1:])
W, R = O / 'work', O / 'work/repo'
ELF = W / 'kernel/kmain_console.elf'
OVMF = 'bios'
HEAD = (I / 'HEAD').read_text().strip()
MODE = (I / 'MODE').read_text().strip()
STAGE = I / 'stage'
SERIAL = 'HOSTNAME-TEST-DISK'
SIZE = 384 * 1024**2
LINES = runpy.run_path(str(R / 'tests/system-line.py'))
CLI = LINES['CLI']
RESULT = {}
FIXTURE_FAILURES = []
SHELL_READY = 'HOST-SHELL-READY'
PROMPT_END = r'[>$#] $'
ANSI = re.compile(rb'\x1b\[[0-?]*[ -/]*[@-~]')
USER = 'pax'
EXPECTED = ('PAX', '0.0.1', '#1 px12')
CPUS = (1,) if os.environ.get('PAX_HOSTNAME_DRAFT') == '1' else (1, 4)
# Short takes: the name that is not ASCII, and the two upgrades with the installs they start from; or the prompts alone.
SCOPE = os.environ.get('PAX_HOSTNAME_DRAFT_SCOPE', 'all')
if SCOPE not in ('all', 'utf8-upgrade', 'prompts'):
    sys.exit(f'unknown hostname rows {SCOPE}')


def check(args, **kw):
    return sp.run([str(x) for x in args], cwd=R, check=True, **kw)


def clean(data):
    return ANSI.sub(b'', data.replace(b'\r', b'')).decode('utf-8', 'replace')


def shell_mark(word):
    # A rendered cursor reply or redraw can precede stdout on the same row.
    # Markers must finish a line and never appear literally in typed commands.
    return re.escape(word) + r'\n'


def row(key, passed, cpu):
    if (cpu, key) in RESULT:
        raise RuntimeError(f'duplicate row {cpu=} {key=}')
    RESULT[cpu, key] = bool(passed)
    print(f'{"PASS" if passed else "FAIL"} {key} cpus={cpu}', flush=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def add(rows, path, data, mode=0o644, uid=0, gid=0):
    if isinstance(data, str):
        data = data.encode()
    if path in rows and rows[path] is None:
        raise RuntimeError(f'missing source attributes: {path}')
    for d in reversed(Path(path).parents):
        if d.as_posix() != '.':
            rows.setdefault(d.as_posix(), (0o40755, 0, 0, b''))
    rows[path] = (0o100000 | mode, uid, gid, data)


def seal_files(rows):
    rows.pop('etc/pax-files.sha256', None)
    add(rows, 'etc/pax-files.sha256', ''.join(f'{digest(rec[3])}  {n}\n' for n, rec in sorted(rows.items())
                                              if rec[0] & 0o170000 != 0o040000))


mods = runpy.run_path(str(R / 'tools/distribution-root'))
all_rows = mods['read_cpio']((STAGE / 'pax-dev-d9b733da.cpio').read_bytes())
with (STAGE / 'dev.package-map.tsv').open() as package_map:
    title = package_map.readline().rstrip()
    records = {r['path']: r for r in csv.DictReader(package_map, delimiter='\t')}
    for n in ('bin/pelt', 'bin/uname', 'bin/hostname', 'bin/sudo', 'bin/burrowd'):
        if n not in all_rows or n not in records:
            raise RuntimeError(f'input {n} not inventoried by {title}')
        print('SEED', n, records[n]['input'], digest(all_rows[n][3]))
names = 'pelt sh uname hostname sudo burrowd burrow-keygen init passwd cat env echo stat stty id ls mkdir chmod true false sleep rm reboot poweroff mount paxgpt paxfat paxext2 paxpart pxg limine pax-boot-status pax-release logd dmesg readlink sha256sum wc'.split()
paths = set('bin/' + n for n in names) | {'etc/passwd', 'etc/group', 'etc/motd', 'etc/login.defs', 'etc/pax-release',
    'etc/burrowd/burrowd_config', 'etc/pax-boot.d/burrowd', 'boot/limine/limine.conf', 'boot/limine/limine-bios.sys',
    'boot/EFI/BOOT/BOOTX64.EFI'}
selected = paths | {'bin', 'etc', 'boot', 'home', 'root', 'var', 'run', 'tmp'}
# The installer verifies its complete game catalog even when the user declines games.
selected |= {p for p in all_rows if p.startswith('usr/share/pax-install/')}
parents = {str(d) for p in selected for d in Path(p).parents if d != Path('.')}
base = {p: all_rows[p] for p in selected | parents if p in all_rows}
del all_rows
for n in ('bin/pelt', 'bin/sh', 'bin/burrowd', 'bin/sudo', 'bin/uname', 'bin/hostname', 'bin/paxgpt', 'bin/paxfat',
          'bin/paxext2', 'bin/limine', 'etc/passwd', 'etc/group', 'etc/pax-release', 'etc/pax-boot.d/burrowd'):
    if n not in base:
        raise RuntimeError(f'seed omitted required /{n}')
for n in ('login', 'pax-install', 'pax-upgrade'):
    add(base, 'bin/' + n, (W / 'bin' / n).read_bytes(), 0o755)
mode, uid, gid, _ = base['bin/sudo']
if not mode & 0o4000 or uid != 0 or gid != 0:
    raise RuntimeError('the shipped sudo has an unexpected owner or mode')
base['bin/sudo'] = (mode, uid, gid, (W / 'bin/sudo').read_bytes())
print('BUILT bin/sudo', digest(base['bin/sudo'][3]))
add(base, 'boot/pax', ELF.read_bytes(), 0o755)
add(base, 'usr/share/pax-install/boot.sha256', ''.join(digest(base[p][3]) + '  /' + p + '\n'
    for p in ('boot/pax', 'boot/limine/limine-bios.sys', 'boot/EFI/BOOT/BOOTX64.EFI')))
release = base['etc/pax-release'][3].decode().splitlines()
release = [line for line in release if not line.startswith(('kernel ', 'distribution '))]
release += [f'kernel {HEAD} {digest(base["boot/pax"][3])}', f'distribution {HEAD} unmerged']
add(base, 'etc/pax-release', '\n'.join(sorted(release)) + '\n')
add(base, 'etc/shrc', "unset HOSTNAME\n[ ! -x /bin/stty ] || /bin/stty rows 24 cols 80 2>/dev/null\n"
    "set -o friendly -o prompt_friendly\nprintf '%s %s\\n' '" + SHELL_READY + "' \"$(id -u)\"\n")
add(base, 'etc/sudoers', 'root ALL=(ALL) ALL\npax ALL=(ALL) NOPASSWD: ALL\n', 0o440)
add(base, 'etc/pax-install-targets', f'model= serial={SERIAL}\n')
add(base, 'etc/pax-net', 'dhcp wait=10\n')
for d, attrs in (('root', (0o40700, 0, 0, b'')), ('tmp', (0o41777, 0, 0, b'')), ('home/pax', (0o40750, 1000, 1000, b'')),
                 ('var/log', (0o40755, 0, 0, b'')), ('var/run', (0o40755, 0, 0, b'')), ('etc/pax-install', (0o40755, 0, 0, b''))):
    base[d] = attrs
# Only synthetic authentication inputs. No host identities, home, agent, or known-hosts.
password = secrets.token_urlsafe(12)
shadow = check([W / 'bin/mkshadow', '--cost', '14', '8', '1'],
               input=f'root {password}\npax {password}\n'.encode(), stdout=sp.PIPE).stdout
key = W / 'guest-key'
check(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', key])


def iso(tag, rows, words=''):
    d = W / tag
    d.mkdir()
    conf, archive, image = [d / n for n in ('limine.conf', 'root.cpio', 'root.iso')]
    conf.write_text('timeout: 0\nserial: yes\n/PAX test\n    protocol: limine\n    path: boot():/boot/pax\n'
                    + '    module_path: boot():/boot/root.cpio\n' + f'    cmdline: quiet pax.nobeep pax.nomarks {words}\n')
    seal_files(rows)
    mods['write_cpio'](rows, archive)
    with (O / (tag + '.image.log')).open('wb') as out:
        check([R / 'tools/mkimage', '--conf', conf, '--add', archive, 'root.cpio', ELF, image],
              stdout=out, stderr=sp.STDOUT)
    return image


class Guest:
    def __init__(self, tag, cpu, image, *, target=None, boot_disk=False, net=False):
        self.tag = tag
        self.log = O / f'{tag}.serial'
        self.data = bytearray()
        self.cursor = 0
        self.port = None
        self.sockpath = W / 'com1.sock'
        self.sockpath.unlink(missing_ok=True)
        self.debug = (O / f'{tag}.qemu').open('wb')
        args = [R / 'tools/qemu-run', '--accel', 'kvm', '--firmware', OVMF, '--timeout', '300', '--no-screen',
                '--serial', W / 'unused.serial', '--serial-chardev', f'socket,path={self.sockpath},server=on,wait=on']
        if target is not None:
            if boot_disk:
                args += ['--boot-disk']
            else:
                args += ['--drive', f'{target};serial={SERIAL}']
        args += [image, '--', '-smp', cpu, '-m', '1024']
        if net:
            with socket.socket() as reserve:
                reserve.bind(('127.0.0.1', 0))
                self.port = reserve.getsockname()[1]
            args += ['-netdev', f'user,id=guestnet,hostfwd=tcp:127.0.0.1:{self.port}-:22', '-device', 'virtio-net-pci,netdev=guestnet']
        self.proc = sp.Popen([str(x) for x in args], cwd=R, stdin=sp.DEVNULL, stdout=self.debug, stderr=sp.STDOUT)

    def __enter__(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(.2)
        self.out = self.log.open('wb')
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.proc.poll() is None:
            try:
                self.sock.connect(str(self.sockpath))
                return self
            except (FileNotFoundError, ConnectionRefusedError):
                time.sleep(.1)
        self.__exit__(None, None, None)
        raise RuntimeError(f'{self.tag}: no serial socket')

    def __exit__(self, *_):
        self.sock.close()
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=12)
        self.out.close()
        self.debug.close()

    def until(self, expr, seconds=60):
        p = re.compile(expr, re.M)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            m = p.search(clean(self.data), self.cursor)
            if m:
                self.cursor = m.end()
                return m
            try:
                d = self.sock.recv(32768)
                if not d:
                    break
                self.data += d
                self.out.write(d)
                self.out.flush()
            except TimeoutError:
                if self.proc.poll() is not None:
                    break
        raise RuntimeError(f'{self.tag}: did not see {expr!r}: {clean(self.data)[-450:]!r}; see {self.log.name}')

    def send(self, line):
        for octet in line.encode() + b'\r':
            self.sock.sendall(bytes([octet]))
            time.sleep(.012)

    def named_prompt(self, name, root=False):
        actor, uid = ('root', '0') if root else ('pax', '1000')
        self.until(shell_mark(f'{SHELL_READY} {uid}'), 30)
        at = self.cursor
        self.until(PROMPT_END, 25)
        return f'{actor}@{name} ' in clean(self.data)[at:self.cursor]


def cli(cpu):
    rows = dict(base)
    command = ''
    for label, app in zip(CLI, ('uname -a', 'uname -sr', 'uname -n', 'hostname')):
        command += f'u=$({app}); printf "{label} %s %s\\n" "$?" "$u"\n'
    add(rows, 'etc/pax-run', '/bin/pelt /cli\n')
    add(rows, 'cli', command + 'exit 0\n')
    image = iso(f'cli-{cpu}', rows, 'nonet')
    with Guest(f'cli-{cpu}', cpu, image) as g:
        g.until('^halt$')
        text = clean(g.data)
        lines = text.encode().splitlines()
        system = LINES['fields'](lines)
        sysname, rel, version, name = [part.decode() for part in system[:4]] if system else (*EXPECTED, 'pax')
        row('HOST-CLI-IDENTITY', system is not None and (sysname, rel, version) == EXPECTED and name == 'pax'
            and LINES['ordered'](lines), cpu)
        want = (f'{sysname} {name} {rel} {version} x86_64 GNU/Linux', f'{sysname} {rel}', name, name)
        for label, value in zip(CLI, want):
            row(label, text.splitlines().count(f'{label} 0 {value}') == 1, cpu)


def connect(g):
    argv = ['ssh', '-F', '/dev/null', '-tt', '-o', 'BatchMode=yes', '-o', 'IdentityAgent=none', '-o', 'IdentitiesOnly=yes',
            '-o', 'StrictHostKeyChecking=accept-new', '-o', f'UserKnownHostsFile={W / (g.tag + ".known_hosts")}', '-o', 'GlobalKnownHostsFile=/dev/null',
            '-o', 'ConnectTimeout=3', '-i', str(key), '-p', str(g.port), USER + '@127.0.0.1']
    until = time.monotonic() + 45
    while time.monotonic() < until:
        data = bytearray()
        p = sp.Popen(argv, cwd=R, env={**os.environ, 'TERM': 'xterm'}, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT)
        try:
            end = min(until, time.monotonic() + 15)
            while time.monotonic() < end:
                ready, _, _ = select.select([p.stdout], [], [], 0.2)
                if not ready:
                    continue
                chunk = os.read(p.stdout.fileno(), 32768)
                if not chunk:
                    p.wait(timeout=3)
                    break
                data += chunk
                text = clean(data)
                shell = re.search(shell_mark(f'{SHELL_READY} 1000'), text)
                if shell and re.search(PROMPT_END, text[shell.end():]):
                    return bytes(data), text[shell.end():]
        finally:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=5)
            p.stdin.close()
            p.stdout.close()
        time.sleep(.3)
    (O / f'{g.tag}.ssh').write_bytes(data)
    raise RuntimeError('guest SSH shell did not render a prompt after its identity-independent marker')


def login(g, actor):
    got = g.until(r'^([^\n]+) login: $')[1]
    g.send(actor)
    g.until(r'Password: $')
    g.send(password)
    return got


def session(cpu, kind, name):
    tag = f'{kind}-{cpu}'
    rows = dict(base)
    add(rows, 'etc/hostname', name + '\n', 0o644, 1000, 1000)
    add(rows, 'etc/pax-run', '/bin/login\n')
    add(rows, 'etc/shadow', shadow, 0o600)
    # The first shell changes the persistent file only after boot and login.
    # Console and SSH observe the running name, with HOSTNAME unset.
    # So does root's shell under sudo: a prompt that shows the name took it from
    # the kernel, not from the file it falls back to when the kernel serves none.
    shrc = "printf 'wrong-live\\n' > /etc/hostname\n" + rows['etc/shrc'][3].decode()
    add(rows, 'etc/shrc', shrc)
    rows['home/pax/.ssh'] = (0o40700, 1000, 1000, b'')
    add(rows, 'home/pax/.ssh/authorized_keys', key.with_suffix('.pub').read_bytes(), 0o600, 1000, 1000)
    config = rows['etc/burrowd/burrowd_config'][3].decode()
    config = re.sub(r'(?m)^\s*ListenAddress\s+.*$', '', config)
    config = re.sub(r'(?m)^\s*SetEnv\s+.*$', '', config)
    add(rows, 'etc/burrowd/burrowd_config', 'ListenAddress 0.0.0.0\nSetEnv ENV=/etc/shrc\n' + config)
    image = iso(tag, rows)
    with Guest(tag, cpu, image, net=True) as g:
        row(f'HOST-LOGIN-{kind}', login(g, USER) == name, cpu)
        row(f'HOST-CONSOLE-{kind}', g.named_prompt(name), cpu)
        raw, prompt = connect(g)
        (O / f'{tag}.ssh').write_bytes(raw)
        row(f'HOST-SSH-{kind}', f'pax@{name} ' in prompt, cpu)
    # A separate disposable boot runs sudo from startup. No hostname test
    # types into the interactive editor or fakes a prompt by setting PS1.
    sudo_tag = f'sudo-{tag}'
    add(rows, 'etc/sudo-rc', shrc)
    add(rows, 'etc/shrc', 'exec /bin/sudo /bin/env ENV=/etc/sudo-rc /bin/pelt -i\n')
    image = iso(sudo_tag, rows, 'nonet')
    with Guest(sudo_tag, cpu, image) as g:
        login(g, USER)
        row(f'HOST-SUDO-{kind}', g.named_prompt(name, root=True), cpu)


def fixture_script(rows, script):
    # Leave stdin attached to the console for pax-install while taking the
    # fixed command sequence out of pelt's interactive line editor.
    add(rows, 'etc/pax-run', '/bin/pelt /hostname-fixture\n')
    add(rows, 'hostname-fixture', script + '\nrc=$?\nprintf "INSTALL-RC %s\\n" "$rc"\npoweroff\nexit "$rc"\n')
    return rows


def fs_copy(tag, disk, update=None):
    dest = W / 'root.img'
    with disk.open('r+b') as f:
        f.seek(512)
        gpt = f.read(512)
        if gpt[:8] != b'EFI PART':
            raise RuntimeError(f'{tag}: no GPT')
        at, stride = struct.unpack_from('<QI', gpt, 72)[0], struct.unpack_from('<I', gpt, 84)[0]
        f.seek(at * 512 + stride)
        begin, end = struct.unpack_from('<QQ', f.read(stride), 32)
        if not 0 < begin <= end < SIZE // 512:
            raise RuntimeError(f'{tag}: bad GPT root')
        f.seek(begin * 512)
        with dest.open('wb') as out:
            left = (end - begin + 1) * 512
            while left:
                data = f.read(min(left, 1 << 20))
                if not data:
                    raise RuntimeError('short root image')
                out.write(data)
                left -= len(data)
        if update:
            update(dest)
            f.seek(begin * 512)
            with dest.open('rb') as src:
                shutil.copyfileobj(src, f, 1 << 20)
    return dest


def debug(image, what, write=False):
    return check(['debugfs', *(['-w'] if write else []), '-R', what, image], stdout=sp.PIPE, stderr=sp.PIPE).stdout


def recorded(root, want):
    # The installed manifest's row: the installer's own file, its size and digest as it is on the disk, or none.
    lines = [l for l in debug(root, 'cat /etc/pax-install/manifest').decode().splitlines() if l.endswith(' /etc/hostname')]
    fields = lines[0].split(' ') if len(lines) == 1 else ['']
    size, sha = (str(len(want)), digest(want)) if want else ('0', '-')
    return fields[0] == 'g' and fields[4:6] == [size, sha]


def install(cpu, kind):
    tag = f'install-{kind}-{cpu}'
    command = '/bin/pax-install --allow-list /etc/pax-install-targets'
    if kind == 'scripted':
        token = f'ERASE /dev/vda 254:0-seq1 {SIZE} hostname-proof ext3'
        command += ' --install --target vda --seed hostname-proof --user pax --games no --confirm ' + repr(token)
    elif kind == 'piped':
        command = "printf '%s\\n' 1 pax n yes n n no | " + command
    guided = kind in ('custom', 'default')
    rows = fixture_script(dict(base), command)
    # No package client, daemons, or test passwords at the installer console.
    image = iso(tag, rows, 'nonet')
    target = W / f'{tag}.img'
    with target.open('wb') as f: f.truncate(SIZE)
    with Guest(tag, cpu, image, target=target) as g:
        if guided:
            g.until(r'Target number[^\n]*pax-install> $'); g.send('1')
            g.until(r'New user name[^\n]*pax-install> $'); g.send('pax')
            question = g.until(r'(System hostname[^\n]*|Install the lair[^\n]*)pax-install> $')[1]
            if question.startswith('System hostname'):
                if kind == 'custom':
                    g.send('not/a-name')
                    a = g.until(r'(?:Use [^\n]*|Type yes to install[^\n]*|Install the lair[^\n]*)')
                    row('HOST-INSTALL-REJECT', a[0].startswith('Use ') and '64' in a[0] and 'letters' in a[0], cpu)
                    g.until(r'System hostname[^\n]*pax-install> $'); g.send('desk-rig')
                else:
                    g.send('')
                g.until(r'Install the lair[^\n]*pax-install> $')
            elif kind == 'custom':
                row('HOST-INSTALL-REJECT', False, cpu)
            row('HOST-INSTALL-QUESTION-' + kind, question.startswith('System hostname'), cpu)
            g.send('n')
            g.until(r'Type yes to install[^\n]*pax-install> $'); g.send('yes')
            for who in ('root', 'pax'):
                g.until(r'Set a password for ' + who + r' now[^\n]*pax-install> $'); g.send('n')
        g.until(r'Installation complete', 100)
        if guided:
            g.until(r'Type reboot[^\n]*pax-install> $'); g.send('no')
        else:
            key = 'HOST-INSTALL-NO-QUESTION' if kind == 'scripted' else 'HOST-INSTALL-PIPED-NO-QUESTION'
            row(key, 'System hostname' not in clean(g.data), cpu)
        g.until(shell_mark('INSTALL-RC 0'))
        g.until(r'reboot\(2\): the volumes written and marked clean; halting', 30)
        if g.proc.wait(timeout=30) != 0:
            raise RuntimeError(f'{g.tag}: poweroff did not exit cleanly')
    root = fs_copy(tag, target)
    want = b'desk-rig\n' if kind == 'custom' else b'pax\n'
    meta = debug(root, 'stat /etc/hostname')
    owned = re.search(rb'Mode:\s+0644\b', meta) and re.search(rb'User:\s+0\s+Group:\s+0\b', meta)
    row('HOST-INSTALL-' + kind.upper(), debug(root, 'cat /etc/hostname') == want and owned, cpu)
    row('HOST-INSTALL-MANIFEST-' + kind, recorded(root, want), cpu)
    return target


def upgrade(cpu, kind, disk):
    tag = f'upgrade-{kind}-{cpu}'
    def edit(root):
        debug(root, 'rm /etc/hostname', write=True)
        if kind == 'present':
            manual = W / 'manual-name'
            manual.write_bytes(b'kept_name\n')
            debug(root, f'write {manual} /etc/hostname', write=True)
            if debug(root, 'cat /etc/hostname') != b'kept_name\n':
                raise RuntimeError(f'{tag}: fixture did not persist')
    fs_copy(tag, disk, edit)
    fresh = fixture_script(dict(base), "mkdir -p /mnt/target && mount -t ext3 /dev/vda2 /mnt/target && "
                           "pax-install --upgrade --seed hostname-proof --allow-list /etc/pax-install-targets "
                           "--confirm 'UPGRADE /dev/vda  " + SERIAL + " hostname-proof'")
    add(fresh, 'etc/hostname', 'incoming\n')
    add(fresh, 'etc/motd', 'Hostname upgrade fixture, second image.\n')
    image = iso(tag, fresh, 'nonet')
    with Guest(tag, cpu, image, target=disk) as g:
        g.until(r'Upgrade complete on /dev/vda\.', 100)
        g.until(r'Shut down, remove the USB stick, then start from the upgraded disk\.')
        g.until(r'Type poweroff to shut down,[^\n]*pax-install> $'); g.send('')
        g.until(shell_mark('INSTALL-RC 0'))
        g.until(r'reboot\(2\): the volumes written and marked clean; halting', 30)
        if g.proc.wait(timeout=30) != 0:
            raise RuntimeError(f'{g.tag}: poweroff did not exit cleanly')
    root = fs_copy(tag, disk)
    got = debug(root, 'cat /etc/hostname')
    sidecar = debug(root, 'stat /etc/hostname.pax-new')
    row('HOST-UPGRADE-MANIFEST-' + kind, recorded(root, b'kept_name\n' if kind == 'present' else b''), cpu)
    if kind == 'present':
        row('HOST-UPGRADE-PRESERVE', got == b'kept_name\n' and not sidecar, cpu)
        return
    no_file = not debug(root, 'stat /etc/hostname') and not sidecar
    # A scripted fresh install leaves passwords locked. Install a disposable
    # root credential after inspecting the upgraded file state, not before.
    def unlock(img):
        f = W / 'shadow-for-boot'
        f.write_bytes(shadow)
        debug(img, 'rm /etc/shadow', write=True)
        debug(img, f'write {f} /etc/shadow', write=True)
        debug(img, 'set_inode_field /etc/shadow mode 0100600', write=True)
        if debug(img, 'cat /etc/shadow') != shadow:
            raise RuntimeError(f'{tag}: did not stage disposable root credentials')
    fs_copy(tag, disk, unlock)
    with Guest(tag + '-boot', cpu, disk, target=disk, boot_disk=True) as g:
        host = login(g, 'root')
        prompt = g.named_prompt('pax', root=True)
        row('HOST-UPGRADE-ABSENT', no_file and host == 'pax' and prompt, cpu)


def attempt(label, cpu, fn, *args):
    try:
        return fn(cpu, *args)
    except (RuntimeError, ValueError, OSError, sp.SubprocessError) as err:
        FIXTURE_FAILURES.append((cpu, label))
        print(f'FAIL HOST-FIXTURE-{label} cpus={cpu}: {err}', flush=True)
        return None


def wanted(label):
    if SCOPE == 'prompts':
        return label in ('underscore', 'utf8')
    return SCOPE == 'all' or label in ('utf8', 'scripted', 'custom', 'upgrade-present', 'upgrade-absent')


for cpu in CPUS:
    before = len(FIXTURE_FAILURES)
    disks = {}
    for label, fn, args in (('cli', cli, ()), ('underscore', session, ('underscore', 'desk_node')),
                            ('utf8', session, ('utf8', 'café')), ('scripted', install, ('scripted',)),
                            ('piped', install, ('piped',)), ('custom', install, ('custom',)),
                            ('default', install, ('default',))):
        if wanted(label):
            disks[label] = attempt(label, cpu, fn, *args)
    for label, disk, name in (('present', 'custom', 'PRESERVE'), ('absent', 'scripted', 'ABSENT')):
        if disk not in disks:
            continue
        if disks[disk] is not None:
            attempt('upgrade-' + label, cpu, upgrade, label, disks[disk])
        else:
            print(f'NOT-RUN HOST-UPGRADE-{name} cpus={cpu}: {disk} install fixture failed')
    if len(FIXTURE_FAILURES) == before:
        print(f'PASS HOST-COMPLETE cpus={cpu}')
if FIXTURE_FAILURES:
    sys.exit(f'Guest fixtures did not all complete: {FIXTURE_FAILURES!r}')
expected = {'HOST-CLI-IDENTITY', *CLI, 'HOST-INSTALL-NO-QUESTION', 'HOST-INSTALL-REJECT',
            'HOST-INSTALL-QUESTION-custom', 'HOST-INSTALL-QUESTION-default',
            'HOST-INSTALL-CUSTOM', 'HOST-INSTALL-DEFAULT', 'HOST-INSTALL-SCRIPTED',
            'HOST-INSTALL-PIPED', 'HOST-INSTALL-PIPED-NO-QUESTION',
            'HOST-UPGRADE-PRESERVE', 'HOST-UPGRADE-ABSENT',
            'HOST-UPGRADE-MANIFEST-present', 'HOST-UPGRADE-MANIFEST-absent'}
expected |= {'HOST-INSTALL-MANIFEST-' + kind for kind in ('scripted', 'piped', 'custom', 'default')}
expected |= {f'HOST-{group}-{kind}' for group in ('LOGIN', 'CONSOLE', 'SSH', 'SUDO')
             for kind in ('underscore', 'utf8')}
if SCOPE == 'prompts':
    expected = {name for name in expected if name.endswith(('-underscore', '-utf8'))}
elif SCOPE != 'all':
    expected = {name for name in expected if name.endswith(('-utf8', '-custom', '-scripted', '-SCRIPTED', '-CUSTOM', '-REJECT'))
                or name.startswith('HOST-UPGRADE-') or name == 'HOST-INSTALL-NO-QUESTION'}
if RESULT.keys() != {(cpu, name) for cpu in CPUS for name in expected}:
    sys.exit('hostname verdict table incomplete or has an unexpected row')
if MODE == 'red':
    for (cpu, name), passed in RESULT.items():
        control = name in ('HOST-INSTALL-NO-QUESTION', 'HOST-INSTALL-PIPED-NO-QUESTION')
        if passed != control:
            sys.exit(f'Unexpected baseline outcome {name} {cpu}: {passed}')
    print('PASS HOST-EXPECTED-BASELINE-RED')
elif MODE == 'green' and all(RESULT.values()):
    print('PASS HOST-ALL-GUEST-ROWS')
else:
    sys.exit(1)
