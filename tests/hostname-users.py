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
CLI = ('HOST-UNAME-A', 'HOST-UNAME-SR', 'HOST-UNAME-N', 'HOST-HOSTNAME')
RESULT = {}
FIXTURE_FAILURES = []
CURSOR_QUERY = b'\x1b[6n'
CURSOR_REPLY = b'\x1b[1;1R'
SHELL_READY = 'HOST-SHELL-READY'
ANSI = re.compile(rb'\x1b\[[0-?]*[ -/]*[@-~]')
USER = 'pax'
EXPECTED = {'PAX', '0.0.1', '#1 px12'}


def check(args, **kw):
    return sp.run([str(x) for x in args], cwd=R, check=True, **kw)


def clean(data):
    return ANSI.sub(b'', data.replace(b'\r', b'')).decode('utf-8', 'replace')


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
names = 'pelt sh uname hostname sudo burrowd burrow-keygen init passwd cat env echo stat id ls mkdir chmod true false sleep rm reboot poweroff mount paxgpt paxfat paxext2 paxpart pxg limine pax-boot-status pax-release logd dmesg readlink sha256sum wc'.split()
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
add(base, 'boot/pax', ELF.read_bytes(), 0o755)
add(base, 'usr/share/pax-install/boot.sha256', ''.join(digest(base[p][3]) + '  /' + p + '\n'
    for p in ('boot/pax', 'boot/limine/limine-bios.sys', 'boot/EFI/BOOT/BOOTX64.EFI')))
release = base['etc/pax-release'][3].decode().splitlines()
release = [line for line in release if not line.startswith(('kernel ', 'distribution '))]
release += [f'kernel {HEAD} {digest(base["boot/pax"][3])}', f'distribution {HEAD} unmerged']
add(base, 'etc/pax-release', '\n'.join(sorted(release)) + '\n')
add(base, 'etc/shrc', "unset HOSTNAME PS1\nset -o friendly\nprintf '%s\\n' '" + SHELL_READY + "'\n")
add(base, 'etc/sudoers', 'root ALL=(ALL) ALL\npax ALL=(ALL) NOPASSWD: ALL\n', 0o440)
add(base, 'etc/pax-install-targets', f'model= serial={SERIAL}\n')
add(base, 'etc/pax-net', 'dhcp wait=10\n')
for d, attrs in (('root', (0o40700, 0, 0, b'')), ('tmp', (0o41777, 0, 0, b'')), ('home/pax', (0o40750, 1000, 1000, b'')),
                 ('var/log', (0o40755, 0, 0, b'')), ('var/run', (0o40755, 0, 0, b'')), ('etc/pax-install', (0o40755, 0, 0, b''))):
    base[d] = attrs
# Only synthetic authentication inputs. No host identities, home, agent, or known-hosts.
password = secrets.token_urlsafe(12)
shadow = check([W / 'bin/mkshadow', '--cost', '14', '8', '1'],
               input=f'root !\npax {password}\n'.encode(), stdout=sp.PIPE).stdout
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
        self.cursor_queries = 0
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
                queries = self.data.count(CURSOR_QUERY)
                if queries != self.cursor_queries:
                    self.sock.sendall(CURSOR_REPLY * (queries - self.cursor_queries))
                    self.cursor_queries = queries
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
        at = self.cursor
        # Drain any terminal query before typing. Neither the prompt delimiter
        # nor the command acknowledgement depends on the hostname.
        try:
            self.until(r'[>$#] $', 5)
        except RuntimeError:
            pass
        # The literal echoed command has the marker split across two words.
        self.send("printf '%s%s=%s\\n' 'HOST-' 'PROMPT-UID' \"$(id -u)\"")
        proof = self.until(r'^HOST-PROMPT-UID=(\d+)$', 25)
        before = clean(self.data)[at:proof.start()]
        return proof[1] == uid and f'{actor}@{name} ' in before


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
        identity = re.findall(r'^kernel: [^\n]*; uts: (\S+) (\S+); version: ([^\n]+?); hostname: (\S+)', text, re.M)
        got = identity[0] if len(identity) == 1 else ('PAX', '0.0.1', '#1 px12', 'pax')
        sysname, rel, version, name = got
        row('HOST-CLI-IDENTITY', len(identity) == 1 and {sysname, rel, version} == EXPECTED and name == 'pax', cpu)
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
        answered = 0
        sent = False
        ready_at = None
        p = sp.Popen(argv, cwd=R, env={**os.environ, 'TERM': 'xterm'}, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT)
        try:
            end = min(until, time.monotonic() + 15)
            while time.monotonic() < end:
                ready, _, _ = select.select([p.stdout], [], [], 0.2)
                if ready:
                    chunk = os.read(p.stdout.fileno(), 32768)
                    if not chunk:
                        p.wait(timeout=3)
                        break
                    data += chunk
                    queries = data.count(CURSOR_QUERY)
                    if queries != answered:
                        p.stdin.write(CURSOR_REPLY * (queries - answered))
                        p.stdin.flush()
                        answered = queries
                    if ready_at is None and SHELL_READY in clean(data).splitlines():
                        ready_at = time.monotonic()
                if not sent and ready_at is not None and time.monotonic() - ready_at >= 0.25:
                    p.stdin.write(b"printf '%s%s=%s\\n' 'HOST-' 'PROMPT-UID' \"$(id -u)\"\nexit\n")
                    p.stdin.flush()
                    sent = True
            if p.poll() is not None and p.returncode == 0 and sent:
                return clean(data)
        except BrokenPipeError:
            pass
        finally:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=5)
            p.stdin.close()
            p.stdout.close()
        time.sleep(.3)
    (O / f'{g.tag}.ssh').write_text(clean(data))
    raise RuntimeError('guest SSH shell did not reach its identity-independent marker')


def session(cpu, kind, name):
    tag = f'{kind}-{cpu}'
    rows = dict(base)
    add(rows, 'etc/hostname', name + '\n', 0o644, 1000, 1000)
    add(rows, 'etc/pax-run', '/bin/login\n')
    add(rows, 'etc/shadow', shadow, 0o600)
    rows['home/pax/.ssh'] = (0o40700, 1000, 1000, b'')
    add(rows, 'home/pax/.ssh/authorized_keys', key.with_suffix('.pub').read_bytes(), 0o600, 1000, 1000)
    config = rows['etc/burrowd/burrowd_config'][3].decode()
    config = re.sub(r'(?m)^\s*ListenAddress\s+.*$', '', config)
    config = re.sub(r'(?m)^\s*SetEnv\s+.*$', '', config)
    add(rows, 'etc/burrowd/burrowd_config', 'ListenAddress 0.0.0.0\nSetEnv ENV=/etc/shrc\n' + config)
    image = iso(tag, rows)
    with Guest(tag, cpu, image, net=True) as g:
        got = g.until(r'^([^\n]+) login: $')[1]
        row(f'HOST-LOGIN-{kind}', got == name, cpu)
        g.send(USER)
        g.until(r'Password: $'); g.send(password)
        g.until(r'^HOST-SHELL-READY$', 30)
        # An ordinary edit of the file after boot must not become a second live source.
        g.send("printf 'wrong-live\\n' > /etc/hostname; exec /bin/pelt -i")
        g.until(r'^HOST-SHELL-READY$', 30)
        row(f'HOST-CONSOLE-{kind}', g.named_prompt(name), cpu)
        g.send("sudo /bin/pelt -c 'echo HOST-SUDO-READY; exec /bin/pelt -i'")
        g.until(r'^HOST-SUDO-READY$', 30)
        row(f'HOST-SUDO-{kind}', g.named_prompt(name, root=True), cpu)
        got = connect(g)
        (O / f'{tag}.ssh').write_text(got)
        row(f'HOST-SSH-{kind}', bool(re.search(r'(?m)^HOST-PROMPT-UID=1000$', got)) and f'pax@{name} ' in got, cpu)
        g.send('poweroff')
        g.until(r'reboot\(2\): the volumes written and marked clean; halting', 30)
        if g.proc.wait(timeout=30) != 0:
            raise RuntimeError(f'{g.tag}: poweroff did not exit cleanly')


def install_shell(rows):
    add(rows, 'etc/pax-run', '/bin/env PS1=HOSTNAME-TEST-SHELL> /bin/pelt -i\n')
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


def install(cpu, kind, no_hostname=False):
    tag = f'install-{kind}-{cpu}'
    rows = install_shell(dict(base))
    # No package client, daemons, or test passwords at the installer console.
    image = iso(tag, rows, 'nonet')
    target = W / f'{tag}.img'
    with target.open('wb') as f: f.truncate(SIZE)
    with Guest(tag, cpu, image, target=target) as g:
        g.until(r'HOSTNAME-TEST-SHELL> ?$')
        if kind == 'scripted':
            token = f'ERASE /dev/vda 254:0-seq1 {SIZE} hostname-proof ext3'
            g.send('pax-install --install --target vda --seed hostname-proof --user pax --games no --allow-list /etc/pax-install-targets --confirm ' + repr(token))
        else:
            g.send('pax-install --allow-list /etc/pax-install-targets')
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
        if kind != 'scripted':
            g.until(r'Type reboot[^\n]*pax-install> $'); g.send('no')
        else:
            row('HOST-INSTALL-NO-QUESTION', not re.search(r'^System hostname', clean(g.data), re.M), cpu)
        g.until(r'HOSTNAME-TEST-SHELL> ?$'); g.send('poweroff')
        g.until(r'reboot\(2\): the volumes written and marked clean; halting', 30)
        if g.proc.wait(timeout=30) != 0:
            raise RuntimeError(f'{g.tag}: poweroff did not exit cleanly')
    root = fs_copy(tag, target)
    want = b'desk-rig\n' if kind == 'custom' else b'pax\n'
    row('HOST-INSTALL-' + kind.upper(), debug(root, 'cat /etc/hostname') == want, cpu)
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
    fresh = install_shell(dict(base))
    add(fresh, 'etc/hostname', 'incoming\n')
    image = iso(tag, fresh, 'nonet')
    with Guest(tag, cpu, image, target=disk) as g:
        g.until(r'HOSTNAME-TEST-SHELL> ?$')
        g.send("mkdir -p /mnt/target && mount -t ext3 /dev/vda2 /mnt/target; printf 'MOUNT-STATUS %s\\n' \"$?\"")
        g.until(r'^MOUNT-STATUS 0$')
        g.until(r'HOSTNAME-TEST-SHELL> ?$')
        g.send("pax-install --upgrade --seed hostname-proof --allow-list /etc/pax-install-targets --confirm 'UPGRADE /dev/vda  " + SERIAL + " hostname-proof'")
        g.until(r'Upgrade complete:', 100)
        g.until(r'HOSTNAME-TEST-SHELL> ?$'); g.send('poweroff')
        g.until(r'reboot\(2\): the volumes written and marked clean; halting', 30)
        if g.proc.wait(timeout=30) != 0:
            raise RuntimeError(f'{g.tag}: poweroff did not exit cleanly')
    root = fs_copy(tag, disk)
    got = debug(root, 'cat /etc/hostname')
    sidecar = debug(root, 'stat /etc/hostname.pax-new')
    if kind == 'present':
        row('HOST-UPGRADE-PRESERVE', got == b'kept_name\n' and not sidecar, cpu)
        return
    no_file = not debug(root, 'stat /etc/hostname') and not sidecar
    with Guest(tag + '-boot', cpu, disk, target=disk, boot_disk=True) as g:
        host = g.until(r'^([^\n]+) login: $')[1]
        g.send('root')
        g.until(r'^HOST-SHELL-READY$', 30)
        prompt = g.named_prompt('pax', root=True)
        row('HOST-UPGRADE-ABSENT', no_file and host == 'pax' and prompt, cpu)
        g.send('poweroff')
        g.until(r'reboot\(2\): the volumes written and marked clean; halting', 30)
        if g.proc.wait(timeout=30) != 0:
            raise RuntimeError(f'{g.tag}: poweroff did not exit cleanly')


def attempt(label, cpu, fn, *args):
    try:
        return fn(cpu, *args)
    except (RuntimeError, ValueError, OSError, sp.SubprocessError) as err:
        FIXTURE_FAILURES.append((cpu, label))
        print(f'FAIL HOST-FIXTURE-{label} cpus={cpu}: {err}', flush=True)
        return None


for cpu in (1, 4):
    before = len(FIXTURE_FAILURES)
    attempt('cli', cpu, cli)
    attempt('underscore', cpu, session, 'underscore', 'desk_node')
    attempt('utf8', cpu, session, 'utf8', 'café')
    scripted = attempt('scripted', cpu, install, 'scripted')
    custom = attempt('custom', cpu, install, 'custom')
    attempt('default', cpu, install, 'default')
    if custom is not None:
        attempt('upgrade-present', cpu, upgrade, 'present', custom)
    else:
        print(f'NOT-RUN HOST-UPGRADE-PRESERVE cpus={cpu}: custom install fixture failed')
    if scripted is not None:
        attempt('upgrade-absent', cpu, upgrade, 'absent', scripted)
    else:
        print(f'NOT-RUN HOST-UPGRADE-ABSENT cpus={cpu}: scripted install fixture failed')
    if len(FIXTURE_FAILURES) == before:
        print(f'PASS HOST-COMPLETE cpus={cpu}')
if FIXTURE_FAILURES:
    sys.exit(f'Guest fixtures did not all complete: {FIXTURE_FAILURES!r}')
if MODE == 'red':
    # The seed and old kernel can run all groups; old feature results must
    # be red, while the scripted no-new-question control must still pass.
    for cpu in (1, 4):
        for name in ('HOST-CLI-IDENTITY', *CLI, 'HOST-LOGIN-underscore', 'HOST-LOGIN-utf8', 'HOST-CONSOLE-underscore',
                     'HOST-CONSOLE-utf8', 'HOST-SSH-underscore', 'HOST-SSH-utf8', 'HOST-INSTALL-REJECT',
                     'HOST-INSTALL-QUESTION-custom', 'HOST-INSTALL-CUSTOM', 'HOST-INSTALL-SCRIPTED', 'HOST-UPGRADE-ABSENT'):
            if RESULT.get((cpu, name)) is not False:
                sys.exit(f'Unexpected baseline outcome {name} {cpu}')
        if not RESULT.get((cpu, 'HOST-INSTALL-NO-QUESTION')):
            sys.exit('scripted installer control did not hold')
    print('PASS HOST-EXPECTED-BASELINE-RED')
elif MODE == 'green' and RESULT and all(RESULT.values()):
    print('PASS HOST-ALL-GUEST-ROWS')
else:
    sys.exit(1)
