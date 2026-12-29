#!/usr/bin/env python3
"""px93: `pax-install --upgrade` on an 860-shaped disk under QEMU (contract item 5).

    upgrade.py REPO WORK OLD_STICK NEW_STICK [ROWS]

OLD_STICK is a staged install stick (pax-install-kasumi-9c88ec8a.img, its
line naming the target already); NEW_STICK the upgrade stick built from
the head (the dev variant, R-px93-D; its line written the same). Both are
copied into WORK first and never written. PAX_UPGRADE_SERIAL is the
target's serial (the one both lists name). The machine is metal.py's
kasumi: q35, OVMF, no serial port, the stick and the USB keyboard on one
xHCI, an NVMe and two SATA disks that are never targets (their allocated
extents hashed before and after every boot), and the target, an ide-hd
"Samsung SSD 860 EVO 1TB" of 1,000,204,886,016 sparse bytes. Screens are
read from PAX's exported cells by QMP memsave at the booted kernel's own
symbols; Limine's menu is seen by its green countdown line and the upgrade
entry chosen with Down and Enter, as a person at F8 would.

Rows (ROWS a comma list; all by default), in order, each PASS or FAIL by
name:
  U1 install   the old stick installs onto the target (user wolf, no games)
  U2 state     the installed system given a user's state, typed at its
               console: files in /home/wolf (one a 16 MB binary), a den
               repository with three commits, /etc/shrc edited, /etc/mine.conf,
               /usr/local/bin/hello, /etc/motd deleted
  U0 default   the new stick's default entry: nothing mounted at /mnt, the
               target byte-identical over the boot
  U8 refusals  a copy of the new stick whose list names a wrong serial: the
               kernel mounts nothing and pax-install refuses by name; on the
               right stick, an install with no matching baseline (its
               /etc/pax-release changed for the run and put back) refused by
               name, then the confirmation mistyped: cancelled, nothing written
  U3 upgrade   the upgrade entry, pax-install --upgrade, the line typed
  U4 after     every user file byte-identical, `den log` the same, /etc/shrc
               the user's with /etc/shrc.pax-new the new image's, every
               shipped path the new image's, the dropped ones gone, the
               manifest the host tool's, e2fsck -fn clean; the installed
               system boots with `kernel: <new commit>`; U4d also (px112)
               burrowd: /etc/burrowd/burrowd_config the new image's with
               `ListenAddress 0.0.0.0` (root's, 0644; px116: its SetEnv line,
               the dev /etc/shrc's exports, kept), its account appended
               to /etc/passwd and /etc/group once, and at the first boot the
               host key made (the console's line, root's 0600 on the disk,
               the same fingerprint) and burrowd listening on 0.0.0.0:22
  U5 compiler  on the upgraded system, /usr/bin/wolf builds a program that
               prints env_args() and it prints what the same program built
               by wolf on Linux prints (R-px93-D; given as PAX_UPGRADE_LINUX)
  U6 again     a second upgrade with the same stick: nothing to change, no
               file changed
  U7 cut       on a copy of U2's target: QEMU killed after 100 steps, the
               stick booted again and the upgrade re-run: it completes, and
               U4's file checks hold
  U13 sudo     (px103; px106, R-px106-6 B3 and R-px106-9) the installed disk booted, every account
               locked: wolf (uid 1000) refused at the console, root let in with no password and
               the console says so; wolf in group sudo (27) and `sudo -n /bin/id` refused (a
               password is required); root sets wolf's and its own password with passwd; booted
               again: no first-boot line, wolf logs in, sudo asks wolf's password, refuses a wrong
               one, runs /bin/id as root with the right one, `-n` runs within the timeout and is
               refused after `-k`, `sudo poweroff` asks again. On the disk /bin/sudo, /bin/su and
               /bin/passwd 04755, /bin/login 0755, /etc/sudoers 0440 root:root and the shipped
               bytes, /etc/group's sudo line naming wolf, /var/log/sudo.log 0600 root:root with the
               refusal and the run, /etc/shadow 0600 root:root (wolf's and root's lines $7$, every
               other locked). U13f after a fresh install from the new stick, U13d after the
               upgrade of the 8b4e98ae dev install (the 860's), U13a after the upgrade of the
               9c88ec8a install (both made before px106: the upgrade creates /etc/shadow, every
               account locked, and adds wolf to sudo).
  U14 session  (px103) the typed sudo session at the installed console (root, uid 1000, lobo),
               captured for sudo-compare.py; px106: root logs in with the password U13f set.
  U15 passwords (px106) a fresh install from the new stick that sets root's
               and wolf's passwords (made at run time) at the installer's
               questions: on the disk their lines are $7$ and lobo's locked;
               booted, login asks root's password (a wrong one: Login
               incorrect; the right one: the shell); the upgrade with the same
               stick keeps /etc/shadow byte for byte ("Existing passwords and account lock settings are kept."); booted again, login still asks.
Every boot: the NVMe, Steam and SanDisk images byte-identical.
"""
from pathlib import Path
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import upgrade_screen as us
import runpy
qmp_greeting = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/qmp_greeting.py'))['greeting']

DEFAULT_ROWS = ['U1', 'U2', 'U0', 'U8', 'U3', 'U4', 'U5', 'U6', 'U7',
                'U1d', 'U2d', 'U3d', 'U4d', 'U6d', 'U9', 'U10', 'U11', 'U12',
                'U13a', 'U13d', 'U13f', 'U14', 'U15']


def configure(argv):
    """Set the per-run inputs before running rows, including when imported."""
    global repo, work, old_src, new_src, ROWS, DEV_SRC, SERIAL, LINUX_ARGS, result, t_leg, DISKS, PW, FIRMWARE
    repo, work, old_src, new_src = map(Path, argv[:4])
    ROWS = argv[4].split(',') if len(argv) > 4 else list(DEFAULT_ROWS)
    DEV_SRC = Path(os.environ['PAX_UPGRADE_DEV_STICK']) if os.environ.get('PAX_UPGRADE_DEV_STICK') else None
    work.mkdir(parents=True, exist_ok=True)
    SERIAL = os.environ['PAX_UPGRADE_SERIAL']
    FIRMWARE = os.environ.get('PAX_UPGRADE_FIRMWARE', 'uefi')
    if FIRMWARE not in ('bios', 'uefi'):
        raise ValueError('PAX_UPGRADE_FIRMWARE must be bios or uefi')
    LINUX_ARGS = os.environ.get('PAX_UPGRADE_LINUX', '')
    result = {'leg': 'px93 upgrade', 'rows': {}}
    t_leg = time.monotonic()
    TARGET['serial'] = SERIAL
    DISKS = work/'disks'
    PW = {name: secrets.token_hex(6) for name in ('root', 'wolf', 'wrong')}
    WITNESS.clear()
    C.clear()


def log(s):
    print(time.strftime('%H:%M:%S ') + s, flush=True)


def save():
    (work/'result.json').write_text(json.dumps(result, indent=2) + '\n')


def fail(row, why):
    print(f'FAIL {row}: {why}', flush=True)
    result['failed'] = row
    save()
    sys.exit(1)


def passed(row, what):
    result['rows'][row] = what
    save()
    print(f'PASS {row}: {what}', flush=True)


def run(args, ok=True, row='U0-setup', **kw):
    p = subprocess.run([str(a) for a in args], capture_output=True, **kw)
    if ok and p.returncode != 0:
        fail(row, f'{args[0]} exited {p.returncode}: {p.stdout[-2000:]!r} {p.stderr[-2000:]!r}')
    return p


def sha(p):
    with open(p, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def extents_sha(p):
    h = hashlib.sha256()
    size = p.stat().st_size
    h.update(b'size %d\n' % size)
    with open(p, 'rb') as f:
        at = 0
        while at < size:
            try:
                data = os.lseek(f.fileno(), at, os.SEEK_DATA)
            except OSError:
                break
            hole = os.lseek(f.fileno(), data, os.SEEK_HOLE)
            h.update(b'extent %d %d\n' % (data, hole - data))
            f.seek(data)
            left = hole - data
            while left:
                b = f.read(min(left, 1 << 20))
                if not b:
                    break
                h.update(b)
                left -= len(b)
            at = hole
    return h.hexdigest()


def esp_range(img):
    with open(img, 'rb') as f:
        f.seek(512)
        h = f.read(92)
        f.seek(struct.unpack_from('<Q', h, 72)[0] * 512)
        e = f.read(128)
    first, last = struct.unpack_from('<QQ', e, 32)
    return first * 512, (last - first + 1) * 512


def esp_get(img, path, out):
    off, _n = esp_range(img)
    run(['mcopy', '-n', '-i', f'{img}@@{off}', '::' + path, out], env={'MTOOLS_SKIP_CHECK': '1', 'PATH': '/usr/bin:/bin'})
    return Path(out)


def symbols(elf):
    out = run(['nm', elf]).stdout.decode()
    return {p[2]: int(p[0], 16) for p in (l.split() for l in out.splitlines()) if len(p) == 3}


def screen_layout(sym):
    """The booted kernel's screen grids, (one grid's bytes, a cell's
    bytes): the two grids end where pax_screen_early begins, 256 x 128
    four-byte cells before px129, 320 x 128 four-byte cells before pax#118, 320 x
    128 eight-byte cells since (the glyph's low byte in the cell's)."""
    grid = (sym['pax_screen_early'] - sym['pax_screen_cells']) // 2
    return grid, (8 if grid == 320 * 128 * 8 else 4)


# --- the disks (metal.py's kasumi, px86's 860) ---------------------------------

TARGET = {'model': 'Samsung SSD 860 EVO 1TB', 'bytes': 1000204886016, 'size': '1.0 TB'}
TARGET_MODEL = TARGET['model'][:16].rstrip()
STEAM = {'model': 'Samsung SSD 870 EVO 4TB', 'serial': 'S6PXNM0T700001', 'bytes': 4000787030016}
SANDISK = {'model': 'SanDisk SDSSDH3 512G', 'serial': '2104AB401234', 'bytes': 512110190592}
NVME = {'serial': 'S6Z1NJ0W000001', 'bytes': 1000204886016}
ROOT_START = 69206016


def foreign_disk(path, spec, parts):
    with open(path, 'wb') as f:
        f.truncate(spec['bytes'])
    sectors = spec['bytes'] // 512
    table = []
    for k, (kind, first, last) in enumerate(parts, 1):
        last = sectors - 34 if last is None else last
        table.append(f'{k}:{kind}:{first}:{last}')
    run([repo/'tools/mkgpt', '--label', path.stem, path, *table])
    with open(path, 'r+b') as f:
        for k, (kind, first, last) in enumerate(parts, 1):
            last = sectors - 34 if last is None else last
            for at in (first, (first + last) // 2, last - 2047):
                f.seek(at * 512)
                f.write(hashlib.shake_256(f'px78 {path.stem} {k} {at}'.encode()).digest(1 << 20))




def make_disks(size=None, used=None):
    if DISKS.exists():
        shutil.rmtree(DISKS)
    DISKS.mkdir()
    gib = 2097152
    foreign_disk(DISKS/'nvme.img', NVME, [('esp', 2048, 2048 + gib - 1), ('linux', 2048 + gib, None)])
    foreign_disk(DISKS/'steam.img', STEAM, [('linux', 2048, None)])
    q = SANDISK['bytes'] // 512 // 4
    foreign_disk(DISKS/'sandisk.img', SANDISK, [('linux', 2048, q - 1), ('linux', q, 2 * q - 1), ('linux', 2 * q, 3 * q - 1), ('linux', 3 * q, None)])
    with open(DISKS/'target.img', 'wb') as f:
        f.truncate(size or TARGET['bytes'])
    if used:
        log(run([repo/'tools/used-disk', 'make', DISKS/'target.img', used]).stdout.decode().strip())


def witnesses():
    return {n: extents_sha(DISKS/(n + '.img')) for n in ('nvme', 'steam', 'sandisk')}


WITNESS = {}


def check_witnesses(row):
    now = witnesses()
    if now != WITNESS:
        fail(row, f'a disk that is never a target changed: {now} vs {WITNESS}')


# --- QEMU (metal.py's Machine, the symbols per boot) ----------------------------

class QMP:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(str(path))
        self.f = self.s.makefile('rb')
        qmp_greeting(self.f, self.s)
        self.i = 0
        self.call('qmp_capabilities')

    def call(self, name, args=None):
        self.i += 1
        self.s.sendall((json.dumps({'execute': name, 'arguments': args or {}, 'id': self.i}) + '\n').encode())
        while True:
            line = self.f.readline()
            if not line:
                raise RuntimeError('QMP closed')
            r = json.loads(line)
            if r.get('id') == self.i:
                if 'error' in r:
                    raise RuntimeError(r)
                return r.get('return')

    def hmp(self, s):
        return self.call('human-monitor-command', {'command-line': s})


SHIFTED = {':': 'semicolon', '>': 'dot', '<': 'comma', '_': 'minus', '+': 'equal', '"': 'apostrophe', '!': '1',
           '@': '2', '#': '3', '$': '4', '%': '5', '^': '6', '&': '7', '*': '8', '(': '9', ')': '0', '?': 'slash',
           '|': 'backslash', '~': 'grave_accent', '{': 'bracket_left', '}': 'bracket_right'}
PLAIN = {' ': 'spc', '-': 'minus', '=': 'equal', '/': 'slash', '.': 'dot', ',': 'comma', ';': 'semicolon',
         "'": 'apostrophe', '\n': 'ret', '[': 'bracket_left', ']': 'bracket_right', '\\': 'backslash',
         '`': 'grave_accent'}
STOPPED = r'^(pax-install: (stopped|refused|cancelled|upgrade (stopped|refused|cancelled))|install log: stopped|target log:|usage: pax-install)'
USAGE = r'^usage: pax-install'
PROMPT = r'^.*[$#] *$'


class Machine:
    def __init__(self, name, sym, stick, *, installed_only=False):
        if installed_only and stick is not None:
            raise ValueError('an installed-only boot cannot also attach the USB stick')
        self.name = name
        self.sym = sym
        self.dir = work/name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.dir.mkdir()
        self.sock = self.dir/'qmp.sock'
        # BIOS installer/upgrade rows do not exercise SMM. Do not let a
        # screen memsave during firmware's SMM trip QEMU's address-space assertion.
        machine = 'q35,smm=off' if FIRMWARE == 'bios' else 'q35'
        a = ['qemu-system-x86_64', '-machine', machine, '-cpu', 'max', '-m', '4096M', '-accel', 'kvm',
             '-display', 'none', '-serial', 'none', '-parallel', 'none', '-nic', 'none', '-no-reboot']
        if FIRMWARE == 'uefi':
            code = os.environ.get('PAX_OVMF_CODE', '/usr/share/OVMF/OVMF_CODE_4M.fd')
            vars_fd = self.dir/'vars.fd'
            shutil.copyfile(os.environ.get('PAX_OVMF_VARS', '/usr/share/OVMF/OVMF_VARS_4M.fd'), vars_fd)
            a += ['-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={code}',
                  '-drive', f'if=pflash,format=raw,unit=1,file={vars_fd}']
        a += ['-device', 'qemu-xhci,id=xhci']
        if stick:
            a += ['-drive', f'file={stick},if=none,id=stick,format=raw',
                  '-device', 'usb-storage,bus=xhci.0,drive=stick,removable=on,bootindex=0']
        a += ['-device', 'usb-kbd,bus=xhci.0']
        if not installed_only:
            a += ['-drive', f'file={DISKS/"nvme.img"},if=none,id=nv,format=raw', '-device', f'nvme,serial={NVME["serial"]},drive=nv',
                  '-drive', f'file={DISKS/"steam.img"},if=none,id=sa,format=raw',
                  '-device', f'ide-hd,bus=ide.0,drive=sa,model={STEAM["model"]},serial={STEAM["serial"]}',
                  '-drive', f'file={DISKS/"sandisk.img"},if=none,id=sb,format=raw',
                  '-device', f'ide-hd,bus=ide.1,drive=sb,model={SANDISK["model"]},serial={SANDISK["serial"]}']
        a += ['-drive', f'file={DISKS/"target.img"},if=none,id=sc,format=raw,discard=unmap,detect-zeroes=unmap',
              '-device', f'ide-hd,bus=ide.2,drive=sc,model={TARGET["model"]},serial={TARGET["serial"]}' + ('' if stick else ',bootindex=0'),
              '-qmp', f'unix:{self.sock},server=on,wait=off']
        (self.dir/'command.json').write_text(json.dumps([str(x) for x in a], indent=2) + '\n')
        self.qlog = (self.dir/'qemu.log').open('wb')
        self.t0 = time.monotonic()
        self.p = subprocess.Popen([str(x) for x in a], stdin=subprocess.DEVNULL, stdout=self.qlog, stderr=subprocess.STDOUT)
        try:
            us.wait_for_socket(self.sock, self.p, name)
        except us.SocketWait as error:
            fail(name, f'{error}: ' + (self.dir/'qemu.log').read_text(errors='replace')[-2000:])
        self.q = QMP(self.sock)
        self.shots = 0
        self.cols = 0
        self.since = None

    def mark(self, line):
        """Remember the line about to be typed and how many echoes of it the screen already holds."""
        self.since = us.Baseline(line, us.echo_count(self.unwrapped(self.screen()), line))

    def arm(self):
        """The line is typed and Enter not yet pressed: its echo is the screen's last, whatever scrolls later."""
        self.since.armed(self.unwrapped(self.screen()))

    def run(self, cmd):
        """Type a command whose output the next waits read alone."""
        self.mark(cmd)
        self.type(cmd)
        self.arm()
        self.type('\n')

    def screen(self):
        self.q.call('stop')
        try:
            st = self.dir/'state.bin'
            if self.q.hmp(f'memsave 0x{self.sym["pax_screen_state"]:x} 552 "{st}"'):
                return ''
            state = struct.unpack('<69Q', st.read_bytes())
            cols, rows = state[5], state[6]
            grid, cb = screen_layout(self.sym)
            if not (state[0] and 1 <= cols <= grid // (128 * cb) and 1 <= rows <= 128):
                return ''
            at = self.sym['pax_screen_cells'] + (grid if state[60] else 0)
            cf = self.dir/'cells.bin'
            if self.q.hmp(f'memsave 0x{at:x} {cols * rows * cb} "{cf}"'):
                return ''
            cells = struct.unpack('<' + str(cols * rows) + ('Q' if cb == 8 else 'I'), cf.read_bytes())
            lines = [''.join(chr(v & 255) if 32 <= v & 255 < 127 else ' ' for v in cells[y * cols:(y + 1) * cols]) for y in range(rows)]
            self.cols = cols
            return '\n'.join(l.rstrip() for l in lines).rstrip() + '\n'
        finally:
            self.q.call('cont')

    def unwrapped(self, text):
        out = []
        full = False
        for line in text.split('\n'):
            if out and full:
                out[-1] += line
            else:
                out.append(line)
            full = self.cols > 0 and len(line) == self.cols
        return '\n'.join(out)

    def bench_failure(self, row, pattern, screen, error=None):
        code = self.p.poll()
        detail = (self.dir/'qemu.log').read_text(errors='replace').strip()[-1600:]
        if code is not None:
            why = f'QEMU ended (exit {code})'
        else:
            why = f'QEMU monitor could not read the screen ({error})'
        fail(row, f'test bench: {why} before /{pattern}/; qemu: {detail or "no diagnostic"}; last screen:\n{screen}')

    def wait(self, pattern, row, timeout=300, last=False, bad=None):
        end = time.monotonic() + timeout
        text = ''
        while time.monotonic() < end:
            if self.p.poll() is not None:
                self.bench_failure(row, pattern, text)
            try:
                text = self.screen()
            except (OSError, RuntimeError) as error:
                self.bench_failure(row, pattern, text, error)
            flat = self.unwrapped(text)
            # After a command typed by run(), only what follows its last echo counts: a
            # previous run's lines may still be on the screen.
            if self.since:
                scoped = self.since.scope(flat)
                flat = text = scoped if scoped is not None else ''
            look = text.rstrip('\n').split('\n')[-1] if last else flat
            if re.search(pattern, look, re.M):
                return text
            if bad and re.search(bad, flat, re.M):
                self.shot('bad')
                fail(row, f'/{bad}/ on the screen before /{pattern}/; screen:\n{text}')
            time.sleep(.3)
        self.shot('timeout')
        fail(row, f'no /{pattern}/ on the screen in {timeout} s; screen:\n{text}')

    def ppm(self, name):
        p = self.dir/f'{name}.ppm'
        self.q.call('screendump', {'filename': str(p)})
        data = p.read_bytes()
        m = re.match(rb'P6\s+(\d+)\s+(\d+)\s+255\s', data)
        w, h = map(int, m.groups())
        return w, h, data[m.end():]

    def shot(self, name):
        self.shots += 1
        (self.dir/f'{self.shots:02d}-{name}.txt').write_text(self.screen())

    def key(self, k, down):
        self.q.call('input-send-event', {'events': [{'type': 'key', 'data': {'down': down, 'key': {'type': 'qcode', 'data': k}}}]})

    def tap(self, k):
        self.key(k, True)
        time.sleep(.05)
        self.key(k, False)
        time.sleep(.05)

    def type(self, s):
        for c in s:
            shift = c in SHIFTED or c.isupper()
            k = SHIFTED.get(c) or PLAIN.get(c) or c.lower()
            if shift:
                self.key('shift', True)
            self.key(k, True)
            time.sleep(.05)
            self.key(k, False)
            if shift:
                self.key('shift', False)
            time.sleep(.05)

    def command(self, line, row, timeout=300):
        self.mark(line)
        self.type(line)
        self.arm()
        self.type('\n')
        time.sleep(.5)
        return self.wait(PROMPT, row, timeout, last=True)

    def vcommand(self, line, row, timeout=300, prompt=None):
        """px103: type the line, read it back from the screen, and only then press Enter: a key the
        keyboard dropped (seen under host load: 'su wof') fails the row by name before anything runs.
        Its echo is found by the line's own text, as run()'s and command()'s: the prompt may be pelt's friendly one."""
        self.mark(line)
        self.type(line)
        time.sleep(.3)
        self.arm()
        shown = [l for l in self.unwrapped(self.screen()).split('\n') if l.strip()]
        if not shown or not shown[-1].rstrip().endswith(line):
            fail(row, f'keys dropped before Enter: typed {line!r}, the screen shows {shown[-1:]!r}')
        self.type('\n')
        time.sleep(.5)
        return self.wait(prompt or PROMPT, row, timeout, last=True)

    def upgrade_entry(self, row):
        """Limine's menu (its green countdown line at the screen's foot,
        px77c's sign), then Down and Enter: the second entry."""
        end = time.monotonic() + 300
        while time.monotonic() < end:
            if self.p.poll() is not None:
                fail(row, 'QEMU ended before Limine\'s menu')
            w, h, raw = self.ppm('menu')
            for y in range(h - 60, h - 8, 2):
                r = raw[y * w * 3:(y + 1) * w * 3]
                if any(r[x + 1] > 150 and r[x] < 80 and r[x + 2] < 80 for x in range(0, w * 3, 6)):
                    self.tap('down')
                    time.sleep(.3)
                    self.tap('ret')
                    return
            time.sleep(.2)
        fail(row, 'no Limine menu in 300 s')

    def ended(self, row, timeout=300):
        try:
            self.p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.shot('no-poweroff')
            fail(row, 'QEMU did not end (no ACPI power-off)')
        self.qlog.close()
        return self.p.returncode

    def cut(self):
        self.p.kill()
        self.p.wait()
        self.qlog.close()

    def kill(self):
        if self.p.poll() is None:
            try:
                self.q.call('quit')
            except Exception:
                pass
            try:
                self.p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()


def need(text, needle, row):
    if needle not in text:
        fail(row, f'missing {needle!r} on the screen:\n{text}')


def login(m, row, timeout=900, password=None, first_boot=None, user='root', prompt=None):
    """root's login (or `user`'s): the stick's live entry (`login: `) or, px106, the installed
    /bin/login (`pax login: `), with the password when one is set; first_boot True needs /bin/login's
    first-boot line (no account that can reach root has a password), False its absence."""
    s = m.wait(r'^(\S+ )?login: *$', row, timeout)
    m.type(user + '\n')
    if password is not None:
        m.wait(r'Password: *$', row, 120, last=True)
        m.type(password + '\n')
    t = m.wait(prompt or PROMPT, row, 300, last=True)
    seen = FIRST_BOOT in m.unwrapped(t)
    if first_boot is True and not seen:
        fail(row, 'no first-boot line: root was let in with no password and nothing said so')
    if first_boot is False and seen:
        fail(row, 'the first-boot line with a password set: the door is open')
    return s


FIRST_BOOT = 'PAX: no password is set for root or for group sudo, so root logs in without one; set one with passwd.'


# The installed user's login shell starts friendly: its prompt (`wolf@? ~> `) ends `>`.
UPROMPT = r'^.*[$#>] *$'


def set_password(m, row, who, pw, prompt=PROMPT):
    """`passwd WHO` typed as root at the console, the new password twice (made at run time)."""
    m.type(f'passwd {who}\n')
    m.wait(r'New password: *$', row, 120, last=True)
    m.type(pw + '\n')
    m.wait(r'Retype new password: *$', row, 120, last=True)
    m.type(pw + '\n')
    t = m.wait(prompt, row, 120, last=True)
    need(m.unwrapped(t), 'passwd: password updated successfully', row)


def poweroff(m, row):
    m.type('poweroff\n')
    if m.ended(row) != 0:
        fail(row, 'QEMU did not exit 0 at power-off')


# --- the target's root, read on the host ----------------------------------------

def root_image(out):
    rb = min((TARGET['bytes'] - 33 * 512) // 4096 * 4096 - ROOT_START, 17592186040320)
    with open(DISKS/'target.img', 'rb') as f, open(out, 'wb') as o:
        o.truncate(rb)
        at, end = ROOT_START, ROOT_START + rb
        while at < end:
            try:
                data = os.lseek(f.fileno(), at, os.SEEK_DATA)
            except OSError:
                break
            if data >= end:
                break
            hole = min(os.lseek(f.fileno(), data, os.SEEK_HOLE), end)
            f.seek(data)
            o.seek(data - ROOT_START)
            left = hole - data
            while left:
                b = f.read(min(left, 1 << 20))
                o.write(b)
                left -= len(b)
            at = hole
    return out


def tree(name, row):
    """The target root's every path: kind, mode and sha256 (rdump by
    debugfs, a black box), and e2fsck -fn's verdict."""
    img = root_image(work/f'{name}-root.img')
    out = work/f'{name}-tree'
    if out.exists():
        run(['chmod', '-R', 'u+w', out], row=row)  # the root's 0555 directories, dumped as they are
        shutil.rmtree(out)
    out.mkdir()
    run(['debugfs', '-R', f'rdump / {out}', img], row=row)
    fsck = run(['e2fsck', '-fn', img], ok=False)
    (work/f'{name}-e2fsck.txt').write_bytes(fsck.stdout + fsck.stderr)
    # The modes and owners debugfs knows, path by path (ls -l per directory).
    rows = {}
    kids = list(out.iterdir())
    top = kids[0] if len(kids) == 1 and not (out/'etc').exists() else out
    for p in sorted(top.rglob('*')):
        rel = '/' + p.relative_to(top).as_posix()
        if p.is_symlink():
            t = os.readlink(p).encode()
            rows[rel] = ('l', 0, hashlib.sha256(t).hexdigest())
        elif p.is_dir():
            rows[rel] = ('d', p.stat().st_mode & 0o7777, '-')
        else:
            rows[rel] = ('f', p.stat().st_mode & 0o7777, sha(p))
    # rdump (run as the host's user) drops the set-ID bits: those paths' modes are debugfs's stat (px103).
    for rel, (k, mode, _d) in C.get('new_rows', {}).items():
        if k == 'f' and mode & 0o7000 and rel in rows:
            rows[rel] = (rows[rel][0], debugfs_stat(img, rel, row)[1], rows[rel][2])
    img.unlink()
    (work/f'{name}-tree.json').write_text(json.dumps(rows, indent=1, sort_keys=True) + '\n')
    return rows, fsck.returncode, (fsck.stdout + fsck.stderr).decode(errors='replace')


def manifest_rows(text):
    rows = {}
    for line in text.splitlines()[6:]:
        if line.startswith('client '):
            continue
        k, mode, uid, gid, size, digest, path = line.split(' ', 6)
        rows[path] = (k, int(mode, 8), digest)
    return rows


def user_paths(rows):
    return {p: v for p, v in rows.items() if p == '/home' or p.startswith('/home/') or p.startswith('/usr/local') or p == '/etc/mine.conf'
            or p == '/var/log/boot.log'}  # px118


# --- the leg ---------------------------------------------------------------------


C = {}


def sticks():
    """The sticks copied in and checked; the new stick's manifest by the host tool."""
    pairs = [('old', old_src), ('new', new_src)] + ([('dev', DEV_SRC)] if DEV_SRC else [])
    for name, src in pairs:
        d = work/f'{name}-stick.img'
        shutil.copyfile(src, d)
        d.chmod(0o644)
        if sha(d) != sha(src):
            fail('U0-setup', f'the copy of {src} differs')
        result[f'{name}_stick'] = sha(src)
        C[name] = d
        C['sym_' + name] = symbols(esp_get(d, '/boot/pax', work/f'{name}-kernel.elf'))
        listed = run(['mtype', '-i', f'{d}@@{esp_range(d)[0]}', '::/pax/install-targets'], env={'MTOOLS_SKIP_CHECK': '1', 'PATH': '/usr/bin:/bin'}).stdout.decode()
        if listed.splitlines().count(f'model={TARGET_MODEL} serial={SERIAL}') != 1:
            fail('U0-setup', f'{d.name} does not list the target exactly once')
    cpio = esp_get(C['new'], '/boot/initramfs.cpio', work/'new-initramfs.cpio')
    text = run(['python3', '-I', repo/'tools/install-manifest', '--cpio', cpio, work/'new-kernel.elf', 'the new stick']).stdout.decode()
    cpio.unlink()
    (work/'new-stick.manifest').write_text(text)
    C['new_rows'] = manifest_rows(text)
    C['new_commit'] = text.splitlines()[1].split()[1]
    log(f'new commit {C["new_commit"]}; {len(C["new_rows"])} rows in its manifest')


def disks(size=None, used=None):
    make_disks(size, used)
    WITNESS.clear()
    WITNESS.update(witnesses())
    result.setdefault('witnesses', []).append(dict(WITNESS))


def answer_public(m, line, row):
    """Only submit a visible answer after its full echo; retry one lost key."""
    if not line:
        m.tap('ret')
        return
    for attempt in range(2):
        m.type(line)
        time.sleep(.3)
        shown = m.unwrapped(m.screen()).rstrip().splitlines()
        if shown and shown[-1].endswith(line):
            m.tap('ret')
            return
        if not attempt:
            log(f'{row}: guest echo differed; clearing and typing the answer once more')
            m.key('ctrl', True)
            m.tap('u')
            m.key('ctrl', False)
    fail(row, 'guest echo still differed before Enter')


def install_from(stick, sym, name, row, passwords=None):
    """The stick's guided install onto /dev/sdc: user wolf, no games, yes; px106: a stick that asks
    for root's and wolf's passwords is answered n (both locked), or y with `passwords` (made at run time)."""
    m = Machine(name, sym, stick)
    try:
        login(m, row)
        answer_public(m, 'pax-install', row)
        page = m.unwrapped(m.wait(r'pax-install> *$', row, 600, last=True, bad=STOPPED))
        num = re.search(r'^[> ] (\d+)\. /dev/sdc ', page, re.M)
        if not num:
            fail(row, 'the target is not on the page:\n' + page)
        answer_public(m, num.group(1), row)
        # Older sticks offered a profile here. The current installer takes
        # the profile from its options (ext3 by default) and asks for the user.
        profile = r'Root file system \(Enter takes ext3\)'
        user = r'New user name'
        question = m.wait(rf'^ *(?:{profile}|{user}).*pax-install> *$', row, 120, last=True, bad=STOPPED)
        if re.search(profile, question.rstrip().splitlines()[-1]):
            answer_public(m, '', row)
            m.wait(rf'^ *{user}.*pax-install> *$', row, 120, last=True, bad=STOPPED)
        answer_public(m, 'wolf', row)
        hostname = r'System hostname \[pax\]'
        games = r'Install the lair'
        question = m.wait(rf'^ *(?:{hostname}|{games}).*pax-install> *$', row, 120, last=True, bad=STOPPED)
        if re.search(hostname, question.rstrip().splitlines()[-1]):
            answer_public(m, '', row)
            m.wait(rf'^ *{games}.*pax-install> *$', row, 120, last=True, bad=STOPPED)
        answer_public(m, 'n', row)
        m.wait(r'Type yes to install; anything else cancels: pax-install> *$', row, 300, last=True, bad=STOPPED)
        answer_public(m, 'yes', row)
        t = time.monotonic()
        s = m.wait(r'(Set a password for root now\? .*pax-install> *$|^Installation complete)', row, 3600, bad=STOPPED)
        if re.search(r'Set a password for root now\?', m.unwrapped(s)):
            for who in ('root', 'wolf'):
                m.wait(rf'Set a password for {who} now\? .*pax-install> *$', row, 120, last=True, bad=STOPPED)
                pw = (passwords or {}).get(who)
                answer_public(m, 'y' if pw else 'n', row)
                if pw:
                    m.wait(r'New password: *$', row, 120, last=True)
                    m.type(pw + '\n')
                    m.wait(r'Retype new password: *$', row, 120, last=True)
                    m.type(pw + '\n')
                    m.wait(rf"{who}'s password is set", row, 300, bad=STOPPED + rf"|{who} is locked")
            t = time.monotonic()
            m.wait(r'^Installation complete', row, 3600, bad=STOPPED)
        elif passwords:
            fail(row, 'the stick asked for no password')
        secs = round(time.monotonic() - t, 2)
        m.wait(r'poweroff to power off', row, 120)
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    return secs


STATE = ['mkdir -p /home/wolf/notes /usr/local/bin',
         "printf '%s\\n' '{nonce} notes' > /home/wolf/notes/a.txt",
         "printf 'line one\\nline two\\n' > /home/wolf/notes/b.txt",
         'cp /bin/den /home/wolf/den-copy',
         "printf '# px93: the user changed this file\\nexport PX93=yes\\n' >> /etc/shrc",
         "printf 'mine {nonce}\\n' > /etc/mine.conf",
         "printf '#!/bin/sh\\necho hello from /usr/local\\n' > /usr/local/bin/hello",
         'chmod 755 /usr/local/bin/hello',
         'rm /etc/motd',
         # px118: the boot log (user/bootlog) is the machine's own: an upgrade keeps it byte for byte
         'mkdir -p /var/log',
         "printf '== boot 7, {nonce}\\nprevious: boot 6 completed\\n' >> /var/log/boot.log",
         'cd /home/wolf',
         'export GIT_AUTHOR_NAME=Wolf GIT_AUTHOR_EMAIL=wolf@pax.invalid GIT_COMMITTER_NAME=Wolf GIT_COMMITTER_EMAIL=wolf@pax.invalid TZ=UTC',
         'den init repo', 'cd repo',
         "printf 'one\\n' > a.txt", 'den add a.txt', "den commit -m 'first'",
         "printf 'two\\n' >> a.txt", 'den add a.txt', "den commit -m 'second'",
         "printf 'three\\n' > b.txt", 'den add b.txt', "den commit -m 'third'",
         'den log > /root/den-log-before.txt; echo den-log=$?']
ARGS_SRC = "printf 'fn main() {\\n    for a in env_args() { print(\"arg: {a}\") }\\n}\\n' > main.lu"
ARGS_OUT = b'arg: one\narg: two words\n'


def state(sym, name, row, wolf_program=False):
    """A user's state, typed at the installed console (and, on a dev install, a
    program built there by /usr/bin/wolf, its source, binary and output under
    /home/wolf/args); the root's tree read on the host."""
    nonce = 'px93-' + secrets.token_hex(6)
    m = Machine(name, sym, None)
    try:
        login(m, row)
        if wolf_program:
            for c in ['mkdir -p /home/wolf/args', 'cd /home/wolf/args', ARGS_SRC,
                      'wolf build --no-cache main.lu -o args; echo build=$?']:
                s = m.command(c, row, 900)
            need(m.unwrapped(s), 'build=0', row)
            s = m.command("./args one 'two words' > out.txt; echo run=$?; cd /", row)
            need(m.unwrapped(s), 'run=0', row)
        for c in STATE:
            s = m.command(c.replace('{nonce}', nonce), row, 300)
        need(m.unwrapped(s), 'den-log=0', row)
        m.command('cd /', row)
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    before, rc, text = tree(name, row)
    if rc != 0:
        fail(row, 'e2fsck -fn after the user state: ' + text[-2000:])
    den = (work/f'{name}-tree/root/den-log-before.txt').read_text()
    if den.count('\ncommit ') + den.startswith('commit ') != 3:
        fail(row, 'den log does not show three commits:\n' + den)
    for p in ('/home/wolf/notes/a.txt', '/home/wolf/den-copy', '/etc/mine.conf', '/usr/local/bin/hello', '/home/wolf/repo/.git', '/var/log/boot.log') + \
            (('/home/wolf/args/main.lu', '/home/wolf/args/args', '/home/wolf/args/out.txt') if wolf_program else ()):
        if p not in before:
            fail(row, f'{p} is not on the target')
    if wolf_program and (work/f'{name}-tree/home/wolf/args/out.txt').read_bytes() != ARGS_OUT:
        fail(row, 'the program built on the target printed ' + repr((work/f'{name}-tree/home/wolf/args/out.txt').read_bytes()))
    if '/etc/motd' in before:
        fail(row, '/etc/motd is still there')
    return before, den


def token_of(flat, row):
    t = re.search(r'^(UPGRADE /dev/sdc .*\S)\s*$', flat, re.M)
    if not t:
        fail(row, 'no UPGRADE line:\n' + flat)
    return t.group(1)


def upgrade_confirmation(m, row):
    page = m.wait(r'^UPGRADE /dev/sdc .*$', row, 900, bad=STOPPED)
    flat = m.unwrapped(page)
    for line in ('No upgrade writes to the target start until you confirm.',
                 'Keep this stick connected. If interrupted, use it again to finish.',
                 'Type the line exactly and press Enter. Blank input cancels:'):
        need(flat, line, row)
    return flat


def upgrade_exit_prompt(m, row):
    s = m.wait(r'^Type poweroff to shut down, or press Enter to stay at the USB shell:', row, 120)
    flat = m.unwrapped(s)
    for line in ('Shut down, remove the USB stick, then start from the upgraded disk.',
                 'Or type reboot and select the installed disk in the boot menu.'):
        need(flat, line, row)


def upgrade(m, row, needles):
    """pax-install --upgrade in a booted upgrade entry: the plan, its needles,
    the line typed, complete."""
    m.run('pax-install --upgrade')
    flat = upgrade_confirmation(m, row)
    (work/f'{row}-plan.txt').write_text(flat)
    for n in needles:
        need(flat, n, row)
    token = token_of(flat, row)
    if not token.startswith(f'UPGRADE /dev/sdc {TARGET_MODEL} {SERIAL} '):
        fail(row, 'the line does not name the disk: ' + token)
    m.wait(r'pax-install> *$', row, 60, last=True)
    m.type(token + '\n')
    t = time.monotonic()
    m.wait(r'^Upgrade complete', row, 3600, bad=STOPPED)
    secs = round(time.monotonic() - t, 2)
    upgrade_exit_prompt(m, row)
    m.shot('complete')
    return secs


def after(name, row, before, base_name, fsck_required=True):
    new_rows = C['new_rows']
    rows, rc, text = tree(name, row)
    for p, v in user_paths(before).items():
        if rows.get(p) != v:
            fail(row, f'the user path {p} changed: {before.get(p)} -> {rows.get(p)}')
    if rows.get('/etc/shrc') != before['/etc/shrc']:
        fail(row, '/etc/shrc is not the user\'s')
    if rows.get('/etc/shrc.pax-new', ('',))[2:] != (new_rows['/etc/shrc'][2],):
        fail(row, f'/etc/shrc.pax-new is not the new image\'s: {rows.get("/etc/shrc.pax-new")}')
    wrong_rows = []
    for p, (k, mode, digest) in new_rows.items():
        if k == 'g' or p == '/etc/shrc':
            continue
        got = rows.get(p)
        if got is None or (k == 'd' and got[0] != 'd') or (k != 'd' and (got[0], got[2]) != (k, digest)) or (k == 'f' and got[1] != mode):
            wrong_rows.append((p, got, (k, mode, digest)))
    if wrong_rows:
        fail(row, f'{len(wrong_rows)} shipped path(s) not the new image\'s: {wrong_rows[:8]}')
    base = manifest_rows((repo/f'user/install/baselines/{base_name}.manifest').read_text())
    left = [p for p in base if p not in new_rows and base[p][0] in 'fl' and p in rows]
    if left:
        fail(row, f'dropped shipped paths still there: {left[:8]}')
    mtext = (work/f'{name}-tree/etc/pax-install/manifest').read_text()
    # Files by kind, mode and sha256; a link by its target; a directory by its kind (PAX's lstat and the
    # archive's header may spell a link's or a directory's mode differently: never a file's).
    def key(v):
        return v if v[0] == 'f' else (v[0], v[2]) if v[0] == 'l' else (v[0],)
    mine = {p: key(v) for p, v in manifest_rows(mtext).items() if v[0] != 'g'}
    host = {p: key(v) for p, v in new_rows.items() if v[0] != 'g'}
    if mine != host:
        diff = sorted(set(mine.items()) ^ set(host.items()))[:8]
        fail(row, f'the target\'s manifest differs from tools/install-manifest\'s: {diff}')
    if rc != 0 and fsck_required:
        fail(row, 'e2fsck -fn: ' + text[-3000:])
    return rows, rc


def again(name, row, prev, expect='No upgrade needed: /dev/sdc already has this image.', needles=()):
    """The upgrade entry once more: nothing to change, and no path changed."""
    m = Machine(name, C['sym_new'], C['new'])
    try:
        m.upgrade_entry(row)
        login(m, row)
        m.run('pax-install --upgrade')
        s = m.wait('^' + re.escape(expect), row, 900, bad=r'^UPGRADE /dev/sdc|' + STOPPED)
        for n in needles:
            need(m.unwrapped(s), n, row)
        m.wait(PROMPT, row, 60, last=True)
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    rows, rc, text = tree(name, row)
    if prev is not None and rows != prev:
        diff = sorted(set(rows.items()) ^ set(prev.items()))[:8]
        fail(row, f'the run changed paths: {diff}')
    return rows


def boot_after(name, row, den_before, extra=(), screens=None):
    """The upgraded disk booted alone: its kernel line names the new commit,
    den log is the same, and `extra` commands' outputs saved under /root.
    `screens`, a list, gets the console as it stood at the login prompt."""
    m = Machine(name, C['sym_new'], None)
    try:
        s = login(m, row)
        need(m.unwrapped(s), f'kernel: {C["new_commit"]}', row)
        if screens is not None:
            screens.append(m.unwrapped(s))
        s = m.command('cd /home/wolf/repo && den log > /root/den-log-after.txt; echo den-log=$?; cd /', row)
        need(m.unwrapped(s), 'den-log=0', row)
        for c, want in extra:
            s = m.command(c, row, 900)
            need(m.unwrapped(s), want, row)
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    rows, rc, text = tree(name, row)
    if (work/f'{name}-tree/root/den-log-after.txt').read_text() != den_before:
        fail(row, 'den log differs after the upgrade')
    return rows


def tree_text(name, path):
    """A file of tree(name)'s dump (debugfs rdump, as tree() reads it), as text; '' when absent."""
    out = work/f'{name}-tree'
    kids = list(out.iterdir())
    top = kids[0] if len(kids) == 1 and not (out/'etc').exists() else out
    p = top/path.lstrip('/')
    return p.read_text(errors='replace') if p.is_file() else ''


BURROWD_ACCOUNT = 'burrowd:x:989:989:burrowd:/nonexistent:/bin/false'
BURROWD_GROUP = 'burrowd:x:989:'


def burrowd_after(upgraded, booted, screen, row):
    """px112 (R-px112-9, C; R-px112-10; R-px112-8): what an upgrade leaves for burrowd, the ssh
    server. On the upgraded root (tree `upgraded`): /etc/burrowd/burrowd_config the new image's with
    its ListenAddress line `ListenAddress 0.0.0.0` (the installer's text: an installed system listens
    on the LAN), root's 0644; the worker's account appended to /etc/passwd and /etc/group, once
    each. At the first boot after it (`screen`, the console at the login prompt): the boot hook made
    the host key (`burrowd: host key 256 SHA256:… (made at this boot)`) and started burrowd; on the
    disk after that boot (tree `booted`): the key root's 0600 beside its .pub, whose fingerprint is
    the console's, and burrowd's log (0600) names the key and `listening on 0.0.0.0:22`."""
    # px116 (pax#334): the new dev image's text is tools/system-env's, its SetEnv line the dev
    # /etc/shrc's exports; the upgrade keeps that line with the LAN's ListenAddress.
    shrc = subprocess.run([sys.executable, '-I', str(repo/'tools/system-env'), 'shrc', 'dev'], check=True,
                          capture_output=True, text=True).stdout
    (work/'u4d-shrc').write_text(shrc)
    shipped = subprocess.run([sys.executable, '-I', str(repo/'tools/system-env'), 'burrowd-config', str(work/'u4d-shrc')],
                             check=True, capture_output=True, text=True).stdout
    want = ''.join(('ListenAddress 0.0.0.0' if l.split()[:1] == ['ListenAddress'] else l) + '\n' for l in shipped.splitlines())
    rows = json.loads((work/f'{upgraded}-tree.json').read_text())
    got = rows.get('/etc/burrowd/burrowd_config')
    if got != ['f', 0o644, hashlib.sha256(want.encode()).hexdigest()]:
        fail(row, f'/etc/burrowd/burrowd_config is {got}, not the new image\'s with ListenAddress 0.0.0.0 '
                  f'({tree_text(upgraded, "/etc/burrowd/burrowd_config")[:300]!r})')
    for path, line in (('/etc/passwd', BURROWD_ACCOUNT), ('/etc/group', BURROWD_GROUP)):
        lines = tree_text(upgraded, path).splitlines()
        if [l for l in lines if l.split(':')[0] == 'burrowd'] != [line]:
            fail(row, f'{path} has no single appended line {line!r}: {lines[-4:]}')
    m = re.search(r'^burrowd: host key 256 (SHA256:[A-Za-z0-9+/]{43}) .*\(made at this boot\)$', screen, re.M)
    if not m:
        tail = [l for l in screen.splitlines() if 'burrowd' in l]
        fail(row, f'the first boot after the upgrade printed no host key made at this boot: {tail}')
    need(screen, 'burrowd: started; its log is /var/log/burrowd.log', row)
    after = json.loads((work/f'{booted}-tree.json').read_text())
    key, pub = after.get('/etc/burrowd/ssh_host_ed25519_key'), after.get('/etc/burrowd/ssh_host_ed25519_key.pub')
    if not key or key[:2] != ['f', 0o600] or not pub or pub[0] != 'f':
        fail(row, f'the host key after the first boot: {key}, its .pub {pub}')
    blob = base64.b64decode(tree_text(booted, '/etc/burrowd/ssh_host_ed25519_key.pub').split()[1])
    fp = 'SHA256:' + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip('=')
    if fp != m.group(1):
        fail(row, f'the key on the disk is {fp}; the console said {m.group(1)}')
    logrow = after.get('/var/log/burrowd.log')
    text = tree_text(booted, '/var/log/burrowd.log')
    if not logrow or logrow[:2] != ['f', 0o600] or f'host key 256 {fp}' not in text or 'listening on 0.0.0.0:22' not in text:
        fail(row, f'/var/log/burrowd.log {logrow}: {text[-400:]!r}')
    return fp


# --- px103: sudo on the installed disk -------------------------------------------

def debugfs_stat(img, path, row):
    """(type, mode, uid, gid) of a path on an ext2 image, by debugfs's stat (a black box)."""
    out = run(['debugfs', '-R', f'stat {path}', img], row=row).stdout.decode(errors='replace')
    m = re.search(r'Type: (\w+)\s+Mode:\s+(\d+)\s+Flags:.*?\nGeneration.*?\nUser:\s+(\d+)\s+Group:\s+(\d+)', out, re.S)
    if not m:
        fail(row, f'debugfs has no stat for {path}: {out[:300]!r}')
    return m.group(1), int(m.group(2), 8), int(m.group(3)), int(m.group(4))


def debugfs_cat(img, path, row):
    return run(['debugfs', '-R', f'cat {path}', img], row=row).stdout


def sudo_boot(name, row):
    """px103's U13, px106 (R-px106-6 B3, R-px106-9): the installed disk booted alone, every account locked.
    Boot 1: the user (wolf, uid 1000) is refused at the console (`Login incorrect`); root comes in with no
    password and the console says so; the user is in group sudo (`27(sudo)`) and `sudo -n` refuses (`a
    password is required`); root sets the user's password and its own (made at run time) with passwd.
    Boot 2: the first-boot line is gone; the user logs in with the password; sudo asks for it (`[sudo]
    password for wolf: `), refuses a wrong one (`Sorry, try again.`) and runs /bin/id as root with the
    right one; within the timeout `sudo -n` runs, after `sudo -k` it refuses; `sudo poweroff` asks again.
    Then the disk read on the host: the programs' modes and owners, /etc/sudoers' bytes, /etc/group's sudo
    line, the log's lines, /etc/shadow (the user's and root's lines `$7$`, every other locked)."""
    user = 'wolf'
    upw, rpw = secrets.token_hex(6), secrets.token_hex(6)
    m = Machine(name, C['sym_new'], None)
    try:
        s0 = m.wait(r'^(\S+ )?login: *$', row, 900)
        need(m.unwrapped(s0), f'kernel: {C["new_commit"]}', row)
        m.type(user + '\n')
        m.wait(r'Password: *$', row, 120, last=True)
        m.type(PW['wrong'] + '\n')
        m.wait(r'^Login incorrect', row, 120)
        login(m, row, timeout=120, first_boot=True)
        for c, want in [(f"/bin/su {user} -c '/bin/id' > /root/w0.txt 2>&1; echo w0=$?", 'w0=0'),
                        (f"/bin/su {user} -c '/bin/sudo -n /bin/id' > /root/w1.txt 2>&1; echo w1=$?", 'w1=1')]:
            s = m.vcommand(c, row, 300)
            need(m.unwrapped(s), want, row)
        set_password(m, row, user, upw)
        set_password(m, row, 'root', rpw)
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    C['root_pw'] = rpw  # the rows after this one log in as root with it (U14 on U13f's disk)
    m = Machine(name + '-2', C['sym_new'], None)
    try:
        login(m, row, password=upw, first_boot=False, user=user, prompt=UPROMPT)
        m.vcommand('set +o friendly', row, 60, prompt=UPROMPT)
        m.type(f'/bin/sudo /bin/id > /home/{user}/w2.txt 2>&1; echo w2=$?\n')
        m.wait(rf'\[sudo\] password for {user}: *$', row, 120, last=True)
        m.type(PW['wrong'] + '\n')
        m.wait(r'^Sorry, try again\.', row, 120)
        m.wait(rf'\[sudo\] password for {user}: *$', row, 120, last=True)
        m.type(upw + '\n')
        t = m.wait(PROMPT, row, 300, last=True)
        need(m.unwrapped(t), 'w2=0', row)
        for c, want in [(f'/bin/sudo -n /bin/id > /home/{user}/w3.txt 2>&1; echo w3=$?', 'w3=0'),
                        (f'/bin/sudo -k; /bin/sudo -n /bin/id > /home/{user}/w4.txt 2>&1; echo w4=$?', 'w4=1')]:
            s = m.vcommand(c, row, 300)
            need(m.unwrapped(s), want, row)
        m.type('/bin/sudo /bin/poweroff\n')
        m.wait(rf'\[sudo\] password for {user}: *$', row, 120, last=True)
        m.type(upw + '\n')
        if m.ended(row) != 0:
            fail(row, 'QEMU did not exit 0 at sudo poweroff')
    finally:
        m.kill()
    check_witnesses(row)
    img = root_image(work/f'{name}-root.img')
    try:
        have = {p: debugfs_stat(img, p, row) for p in ('/bin/sudo', '/etc/sudoers', '/var/log', '/bin/su', '/bin/passwd', '/bin/login', '/etc/shadow')}
        for p, want in (('/bin/sudo', ('regular', 0o4755, 0, 0)), ('/etc/sudoers', ('regular', 0o440, 0, 0)),
                        ('/var/log', ('directory', 0o755, 0, 0)), ('/bin/su', ('regular', 0o4755, 0, 0)),
                        ('/bin/passwd', ('regular', 0o4755, 0, 0)), ('/bin/login', ('regular', 0o755, 0, 0)),
                        ('/etc/shadow', ('regular', 0o600, 0, 0))):
            if have[p] != want:
                fail(row, f'{p} on the disk is {have[p]} (type, mode, uid, gid); want {want}')
        if debugfs_cat(img, '/etc/sudoers', row) != (repo/'user/sudo/sudoers').read_bytes():
            fail(row, '/etc/sudoers on the disk is not user/sudo/sudoers')
        want_sha = C['new_rows']['/bin/sudo'][2]
        if hashlib.sha256(debugfs_cat(img, '/bin/sudo', row)).hexdigest() != want_sha:
            fail(row, '/bin/sudo on the disk is not the new image\'s')
        logst = debugfs_stat(img, '/var/log/sudo.log', row)
        if logst != ('regular', 0o600, 0, 0):
            fail(row, f'/var/log/sudo.log is {logst}; want regular 0600 0 0')
        text = debugfs_cat(img, '/var/log/sudo.log', row).decode(errors='replace')
        shadow = debugfs_cat(img, '/etc/shadow', row).decode(errors='replace')
        group = debugfs_cat(img, '/etc/group', row).decode(errors='replace')
        accounts = [l.split(':')[0] for l in debugfs_cat(img, '/etc/passwd', row).decode(errors='replace').splitlines() if l.count(':') >= 6]
        w = {k: debugfs_cat(img, p, row).decode(errors='replace') for k, p in
             (('w0', '/root/w0.txt'), ('w1', '/root/w1.txt'), ('w2', f'/home/{user}/w2.txt'), ('w3', f'/home/{user}/w3.txt'), ('w4', f'/home/{user}/w4.txt'))}
    finally:
        img.unlink()
    if not re.match(rf'uid=1000\({user}\) .*27\(sudo\)', w['w0']):
        fail(row, f'su {user} -c /bin/id printed {w["w0"]!r} (no 27(sudo))')
    if w['w1'] != 'sudo: a password is required\n':
        fail(row, f'sudo -n /bin/id as uid 1000 with no password set printed {w["w1"]!r}')
    for k in ('w2', 'w3'):
        if not re.match(r'uid=0\(root\) gid=0\(root\) ', w[k]):
            fail(row, f'{k}: sudo /bin/id as uid 1000 printed {w[k]!r}')
    if w['w4'] != 'sudo: a password is required\n':
        fail(row, f'sudo -n /bin/id after sudo -k printed {w["w4"]!r}')
    if not re.search(rf'^sudo:[^:]*:27:([^:\n]*,)?{user}(,[^:\n]*)?$', group, re.M):
        fail(row, f'/etc/group has no sudo line (gid 27) naming {user}: {group!r}')
    flat = text.replace('\n    ', ' ')
    for why, what in (('a password is required ; ', 'the refused sudo -n'), ('', 'the allowed /bin/id')):
        if not re.search(rf'^\w{{3}} [ \d]\d \d\d:\d\d:\d\d : {user} : {why}(TTY=\S+ ; )?PWD=\S+ ; USER=root ; COMMAND=/bin/id$', flat, re.M):
            fail(row, f'/var/log/sudo.log has no line for {what}: {text!r}')
    lines = {l.split(':')[0]: l.split(':') for l in shadow.splitlines() if l.count(':') == 8}
    if sorted(lines) != sorted(accounts):
        fail(row, f'/etc/shadow is not one line an account ({accounts}): {sorted(lines)}')
    for n, f in lines.items():
        if (n in (user, 'root')) != f[1].startswith('$7$') or (n not in (user, 'root') and f[1] not in ('*', '!')):
            fail(row, f'/etc/shadow: {n} is {f[1][:3]!r}; want $7$ for {user} and root, every other locked')
    return have, w['w2'].strip(), text.strip()


def passed_sudo(name, row, what, fresh=False):
    have, out, log_text = sudo_boot(name, row)
    log(f'{row}: {out}')
    log(f'{row}: {log_text}')
    (work/f'{row}.txt').write_text(f'{what}\nstat (type, mode, uid, gid): {have}\nsudo /bin/id as uid 1000: {out}\n/var/log/sudo.log:\n{log_text}\n')
    passed(row, f'{what}: booted, every account locked: wolf refused at the console, root let in with no password and the console said so; '
           f'wolf in group sudo (27), sudo -n refused (a password is required); root set wolf\'s password and its own; booted again: no '
           f'first-boot line, wolf logged in, sudo asked wolf\'s password, refused a wrong one, ran /bin/id as root ({out!r}), -n ran '
           f'within the timeout, refused after -k, and sudo poweroff asked again; /bin/sudo, /bin/su, /bin/passwd 04755, /bin/login 0755, '
           f'/etc/sudoers 0440 (user/sudo/sudoers\' bytes), /etc/shadow 0600 0:0 (wolf\'s and root\'s lines $7$), /var/log/sudo.log 0600 '
           f'with the refusal and the run')


SESSION = Path(__file__).resolve().parent/'sudo-session.txt'


def session_lines():
    out, who = {}, None
    for l in SESSION.read_text().splitlines():
        if l.startswith('#') or not l.strip():
            continue
        if l.startswith('['):
            who = l.strip('[]')
            out[who] = []
        else:
            out[who].append(l)
    return out


def typed(line, out):
    return f'{line} >> {out} 2>&1; echo rc=$? >> {out}'


def sudo_session(name, row):
    """px103 item 5: the typed sessions of tests/mpx6-install.d/sudo-session.txt at the installed console,
    as root, as uid 1000 (su wolf) and as lobo (sudo -u lobo /bin/sudo); the captures read from the disk."""
    lines = session_lines()
    m = Machine(name, C['sym_new'], None)
    try:
        login(m, row, password=C.get('root_pw'))  # px106: U13f set root's password on this disk
        # pelt's friendly mode shows a history line's rest after the typed text (U13f typed `/bin/su wolf -c
        # ...` on this disk), which vcommand's read-back would take for dropped keys: off in each shell first.
        m.vcommand('set +o friendly', row, 60)
        for l in lines['root']:
            m.vcommand(typed(l, '/root/s-root.txt'), row, 300)
        # wolf's login shell starts friendly too: its prompt `wolf@? ~> ` ends `>`, not PROMPT's `$` or `#`.
        m.vcommand('/bin/su wolf', row, 120, prompt=r'^.*[$#>] *$')
        m.vcommand('set +o friendly', row, 60)
        for l in lines['wolf']:
            m.vcommand(typed(l, '/tmp/s-wolf.txt'), row, 300)
        m.vcommand('exit', row, 60)
        m.vcommand('cp /tmp/s-wolf.txt /root/s-wolf.txt; echo cp=$?', row, 60)
        for l in lines['lobo']:
            m.vcommand(typed('sudo -n -u lobo /bin/sudo -n ' + l, '/root/s-lobo.txt'), row, 300)
        m.vcommand('cp /var/log/sudo.log /root/s-log.txt; echo log=$?', row, 60)
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    img = root_image(work/f'{name}-root.img')
    outd = work/'session-pax'
    outd.mkdir(exist_ok=True)
    try:
        for f in ('s-root', 's-wolf', 's-lobo', 's-log'):
            (outd/(f + '.txt')).write_bytes(debugfs_cat(img, f'/root/{f}.txt', row))
    finally:
        img.unlink()
    for f in ('s-root', 's-wolf', 's-lobo', 's-log'):
        if not (outd/(f + '.txt')).stat().st_size:
            fail(row, f'{f}.txt is empty')
    return outd


def track_a():
    """The 860 as px92's 9c88ec8a stick left it, upgraded (U1-U8)."""
    old, new, new_rows, new_commit = C['old'], C['new'], C['new_rows'], C['new_commit']
    sym_old, sym_new = C['sym_old'], C['sym_new']
    disks()
    result['install_seconds'] = install_from(old, sym_old, 'u1-install', 'U1-install')
    passed('U1-install', f'the old stick installed the target in {result["install_seconds"]} s')
    run(['cp', '--sparse=always', DISKS/'target.img', work/'u1-target.img'], row='U1-install')
    before, den_before = state(sym_old, 'u2', 'U2-state')
    run(['cp', '--sparse=always', DISKS/'target.img', work/'u2-target.img'], row='U2-state')
    passed('U2-state', f'{len(user_paths(before))} user paths, den log with three commits, /etc/shrc edited, /etc/motd deleted; e2fsck -fn clean')
    # An independent old install, without U2's user-created /var, must gain the
    # shipped log directory in the upgrade and write a boot log on first boot.
    row = 'U-var-log'
    run(['cp', '--sparse=always', work/'u1-target.img', DISKS/'target.img'], row=row)
    old_rows, rc, text = tree('u-var-before', row)
    if rc != 0 or '/var' in old_rows:
        fail(row, f'old install must have no /var and a clean filesystem: rc={rc}, /var={old_rows.get("/var")}')
    m = Machine('u-var-upgrade', sym_new, new)
    try:
        m.upgrade_entry(row)
        login(m, row)
        upgrade(m, row, ['from the baseline 9c88ec8a.manifest'])
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    upgraded, rc, text = tree('u-var-upgraded', row)
    if rc != 0 or upgraded.get('/var/log', ('',))[0] != 'd':
        fail(row, f'upgrade did not create /var/log as a directory: rc={rc}, row={upgraded.get("/var/log")}')
    m = Machine('u-var-boot', sym_new, None)
    try:
        screen = login(m, row)
        need(m.unwrapped(screen), f'kernel: {new_commit}', row)
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    booted, rc, text = tree('u-var-booted', row)
    log_text = tree_text('u-var-booted', '/var/log/boot.log')
    if rc != 0 or booted.get('/var/log/boot.log', ('',))[0] != 'f' or '== boot ' not in log_text:
        fail(row, f'new system did not write its boot log: rc={rc}, log={log_text[-400:]!r}')
    passed(row, 'upgrade created /var/log on an old install without /var; the new system wrote its boot log')
    run(['cp', '--sparse=always', work/'u2-target.img', DISKS/'target.img'], row=row)
    if set(ROWS) == {'U1', 'U2', 'UVAR'}:
        return
    # U0: the new stick's default entry mounts nothing and writes nothing.
    t0 = extents_sha(DISKS/'target.img')
    m = Machine('u0-default', sym_new, new)
    try:
        login(m, 'U0-default')
        s = m.command('[ -e /mnt ]; echo mnt=$?', 'U0-default')
        flat = m.unwrapped(s)
        need(flat, 'mnt=1', 'U0-default')
        if 'upgrade: ' in flat:
            fail('U0-default', 'an upgrade: line under the default entry')
        poweroff(m, 'U0-default')
    finally:
        m.kill()
    check_witnesses('U0-default')
    if extents_sha(DISKS/'target.img') != t0:
        fail('U0-default', 'the target changed under the default entry')
    passed('U0-default', 'the live entry: no /mnt, the target byte-identical over the boot')

    # U8: the refusals.
    wrong = work/'wrong-serial-stick.img'
    shutil.copyfile(new, wrong)
    off = esp_range(wrong)[0]
    lst = work/'wrong-list'
    lst.write_text(run(['mtype', '-i', f'{wrong}@@{off}', '::/pax/install-targets'], env={'MTOOLS_SKIP_CHECK': '1', 'PATH': '/usr/bin:/bin'}).stdout.decode()
                   .replace(f'serial={SERIAL}', 'serial=S599NZFNB00000X'))
    run(['mcopy', '-o', '-i', f'{wrong}@@{off}', lst, '::/pax/install-targets'], env={'MTOOLS_SKIP_CHECK': '1', 'PATH': '/usr/bin:/bin'})
    t0 = extents_sha(DISKS/'target.img')
    m = Machine('u8-wrong-serial', sym_new, wrong)
    try:
        m.upgrade_entry('U8-wrong-serial')
        login(m, 'U8-wrong-serial')
        m.run('pax-install --upgrade')
        s = m.wait(r'^pax-install: upgrade refused: ', 'U8-wrong-serial', 600, bad=USAGE)
        need(m.unwrapped(s), 'pax-install: upgrade refused: no disk here is on the install allow-list', 'U8-wrong-serial')
        m.wait(PROMPT, 'U8-wrong-serial', 60, last=True)
        s = m.command('[ -e /mnt/target ]; echo t=$?', 'U8-wrong-serial')
        need(m.unwrapped(s), 't=1', 'U8-wrong-serial')
        poweroff(m, 'U8-wrong-serial')
    finally:
        m.kill()
    check_witnesses('U8-wrong-serial')
    if extents_sha(DISKS/'target.img') != t0:
        fail('U8-wrong-serial', 'the target changed')
    wrong.unlink()
    passed('U8-wrong-serial', 'the list naming another serial: nothing mounted, pax-install refused by name, the target byte-identical')

    # U3 (with U8's two in-guest refusals first): the upgrade.
    m = Machine('u3-upgrade', sym_new, new)
    try:
        m.upgrade_entry('U3-upgrade')
        login(m, 'U3-upgrade')
        s = m.command('cat /proc/self/mounts; echo end', 'U3-upgrade')
        need(m.unwrapped(s), '/mnt/target ext2', 'U3-upgrade')
        # No baseline: the target's /etc/pax-release changed for one run.
        m.command('cp /mnt/target/etc/pax-release /root/pr; echo changed >> /mnt/target/etc/pax-release', 'U8-no-baseline')
        m.run('pax-install --upgrade')
        s = m.wait(r'^pax-install: upgrade refused: ', 'U8-no-baseline', 900, bad=USAGE)
        need(m.unwrapped(s), 'has no manifest and matches no baseline this stick carries', 'U8-no-baseline')
        m.wait(PROMPT, 'U8-no-baseline', 60, last=True)
        s = m.command('cat /root/pr > /mnt/target/etc/pax-release; [ -e /mnt/target/etc/pax-install ]; echo p=$?', 'U8-no-baseline')
        need(m.unwrapped(s), 'p=1', 'U8-no-baseline')
        passed('U8-no-baseline', 'an install matching no baseline refused by name, before any write')
        # The confirmation mistyped.
        m.run('pax-install --upgrade')
        s = m.wait(r'^UPGRADE /dev/sdc .*$', 'U8-mistyped', 900, bad=STOPPED)
        token = token_of(m.unwrapped(s), 'U8-mistyped')
        m.wait(r'pax-install> *$', 'U8-mistyped', 60, last=True)
        m.type(token[:-1] + ('0' if token[-1] != '0' else '1') + '\n')
        s = m.wait(r'^Upgrade cancelled\.', 'U8-mistyped', 120)
        need(m.unwrapped(s), 'This run did not write to the installed files or EFI partition.', 'U8-mistyped')
        m.wait(PROMPT, 'U8-mistyped', 60, last=True)
        s = m.command('[ -e /mnt/target/etc/pax-install ]; echo p=$?', 'U8-mistyped')
        need(m.unwrapped(s), 'p=1', 'U8-mistyped')
        passed('U8-mistyped', 'the line mistyped by one character: cancelled by name; /etc/pax-install not made')
        result['upgrade_seconds'] = upgrade(m, 'U3-upgrade', ['Installed image: ', 'from the baseline 9c88ec8a.manifest', 'Save USB copy beside your file: /etc/shrc.pax-new'])
        poweroff(m, 'U3-upgrade')
    finally:
        m.kill()
    check_witnesses('U3-upgrade')
    passed('U3-upgrade', f'the upgrade entry, the plan from the 9c88ec8a baseline, the line typed; complete in {result["upgrade_seconds"]} s')
    after('u4', 'U4-after', before, '9c88ec8a')
    extra = []
    if 'U5' in ROWS:
        extra = [('mkdir -p /root/args && cd /root/args', ''), (ARGS_SRC, ''),
                 ('env PATH=/usr/bin:/bin WOLF_STD=/usr/share/wolf/compiler-std wolf build --no-cache main.lu -o args; echo build=$?', 'build=0'),
                 ("./args one 'two words' > out.txt; echo run=$?; cd /", 'run=0')]
    rows5 = boot_after('u5', 'U4-after', den_before, extra)
    passed('U4-after', f'every user path byte-identical ({len(user_paths(before))}), den log the same, /etc/shrc yours and /etc/shrc.pax-new the new image\'s, '
           f'{len(new_rows)} shipped rows the new image\'s, the dropped gone, the manifest the host tool\'s, e2fsck -fn clean; booted with kernel: {new_commit[:8]}')
    if 'U5' in ROWS:
        got = (work/'u5-tree/root/args/out.txt').read_bytes()
        want = Path(LINUX_ARGS).read_bytes() if LINUX_ARGS else ARGS_OUT
        if got != want:
            fail('U5-compiler', f'PAX printed {got!r}, Linux {want!r}')
        passed('U5-compiler', f'/usr/bin/wolf built env_args() on PAX; it printed {got!r}, the same bytes as on Linux')
    again('u6', 'U6-again', rows5)
    passed('U6-again', 'the second upgrade: "No upgrade needed", every path as it was')
    if 'U13a' in ROWS:
        passed_sudo('u13a', 'U13a-sudo-upgrade-9c88ec8a', 'the 9c88ec8a install, upgraded')
    # U7: a power cut mid-upgrade on a copy of U2's target.
    if 'U7' in ROWS:
        run(['cp', '--sparse=always', work/'u2-target.img', DISKS/'target.img'], row='U7-cut')
        m = Machine('u7-cut', sym_new, new)
        try:
            m.upgrade_entry('U7-cut')
            login(m, 'U7-cut')
            m.run('pax-install --upgrade')
            s = m.wait(r'^UPGRADE /dev/sdc .*$', 'U7-cut', 900, bad=STOPPED)
            token = re.search(r'^(UPGRADE /dev/sdc .*\S)\s*$', m.unwrapped(s), re.M).group(1)
            m.wait(r'pax-install> *$', 'U7-cut', 60, last=True)
            m.type(token + '\n')
            m.wait(r'^Updating installed files: 100 of [0-9]+ steps complete\.', 'U7-cut', 1800, bad=STOPPED)
            m.shot('before-cut')
            m.cut()
        finally:
            m.kill()
        log('QEMU killed at 100 steps')
        m = Machine('u7-again', sym_new, new)
        try:
            m.upgrade_entry('U7-again')
            login(m, 'U7-again')
            m.run('pax-install --upgrade')
            s = m.wait(r'^UPGRADE /dev/sdc .*$', 'U7-again', 900, bad=STOPPED)
            flat = m.unwrapped(s)
            (work/'u7-plan.txt').write_text(flat)
            need(flat, "Identified from the interrupted upgrade record.", 'U7-again')
            need(flat, 'This stick matches. Review the remaining changes before finishing.', 'U7-again')
            token = re.search(r'^(UPGRADE /dev/sdc .*\S)\s*$', flat, re.M).group(1)
            m.wait(r'pax-install> *$', 'U7-again', 60, last=True)
            m.type(token + '\n')
            m.wait(r'^Upgrade complete', 'U7-again', 3600, bad=STOPPED)
            upgrade_exit_prompt(m, 'U7-again')
            poweroff(m, 'U7-again')
        finally:
            m.kill()
        check_witnesses('U7-again')
        _r, rc7 = after('u7', 'U7-cut', before, '9c88ec8a', fsck_required=False)
        verdict = 'clean' if rc7 == 0 else 'exit %d (%s)' % (rc7, ' | '.join(l for l in (work/'u7-e2fsck.txt').read_text().splitlines() if l and not l.startswith(('Pass ', 'e2fsck ')))[:600])
        result['u7_e2fsck'] = verdict
        passed('U7-cut', f'killed after 100 steps, re-run from the record: complete; every user path byte-identical, every shipped path the new image\'s; e2fsck -fn {verdict}')


def track_d():
    """The 860 as it is now: px92's dev stick 8b4e98ae's install, a user's state and
    a wolf program built on it, upgraded (U1d-U6d)."""
    if not DEV_SRC:
        fail('U1d-install', 'PAX_UPGRADE_DEV_STICK names no stick')
    disks()
    secs = install_from(C['dev'], C['sym_dev'], 'u1d-install', 'U1d-install')
    passed('U1d-install', f'the 8b4e98ae dev stick installed the target in {secs} s')
    before, den_before = state(C['sym_dev'], 'u2d', 'U2d-state', wolf_program=True)
    passed('U2d-state', f'{len(user_paths(before))} user paths, /usr/bin/wolf built /home/wolf/args/args on the target and it printed its two arguments; den log with three commits, /etc/shrc edited, /etc/motd deleted; e2fsck -fn clean')
    m = Machine('u3d-upgrade', C['sym_new'], C['new'])
    try:
        m.upgrade_entry('U3d-upgrade')
        login(m, 'U3d-upgrade')
        secs = upgrade(m, 'U3d-upgrade', ['Installed image: 8b4e98ae', 'from the baseline 8b4e98ae.manifest', 'Save USB copy beside your file: /etc/shrc.pax-new'])
        poweroff(m, 'U3d-upgrade')
    finally:
        m.kill()
    check_witnesses('U3d-upgrade')
    passed('U3d-upgrade', f'the plan from the 8b4e98ae baseline, the line typed; complete in {secs} s')
    after('u4d', 'U4d-after', before, '8b4e98ae')
    screens = []
    rows = boot_after('u4d-boot', 'U4d-after', den_before,
                      [("/home/wolf/args/args one 'two words' > /root/args-after.txt; echo run=$?", 'run=0')], screens)
    if (work/'u4d-boot-tree/root/args-after.txt').read_bytes() != ARGS_OUT:
        fail('U4d-after', 'the program built before the upgrade prints otherwise after it')
    fp = burrowd_after('u4d', 'u4d-boot', screens[0], 'U4d-after')
    passed('U4d-after', f'every user path byte-identical ({len(user_paths(before))}: the program\'s source, binary and output among them), the program still prints its arguments, '
           f'/etc/shrc yours and /etc/shrc.pax-new the new image\'s, every shipped path the new image\'s, the manifest the host tool\'s, e2fsck -fn clean; booted with kernel: {C["new_commit"][:8]}; '
           f'burrowd: its configuration the LAN\'s (ListenAddress 0.0.0.0), its account appended, the host key made at the first boot ({fp}, root\'s 0600, the console\'s fingerprint), listening on 0.0.0.0:22')
    again('u6d', 'U6d-again', rows)
    passed('U6d-again', 'the second upgrade of the dev install: "No upgrade needed", every path as it was')
    if 'U13d' in ROWS:
        passed_sudo('u13d', 'U13d-sudo-upgrade-8b4e98ae', 'the 8b4e98ae dev install (the 860\'s), upgraded')


def track_x():
    """A fresh install from the new stick upgraded with no baseline (U9); the
    refusals that need their own disk: not PAX's (U10), too little space (U11);
    a generated file in an earlier installer's text regenerated, the user's kept (U12)."""
    if 'U9' in ROWS:
        u9()
    if 'U10' in ROWS:
        u10()
    if 'U11' in ROWS:
        u11()
    if 'U12' in ROWS:
        u12()
    if 'U15' in ROWS:
        u15()


def u9():
    disks()
    secs = install_from(C['new'], C['sym_new'], 'u9-install', 'U9-fresh')
    rows, rc, text = tree('u9-installed', 'U9-fresh')
    if '/etc/pax-install/manifest' not in rows or rc != 0:
        fail('U9-fresh', f'the fresh install has no /etc/pax-install/manifest, or e2fsck -fn exit {rc}')
    again('u9-again', 'U9-fresh', rows, needles=[f'Installed image: {C["new_commit"]}'])
    if 'U13f' in ROWS:
        passed_sudo('u13f', 'U13f-sudo-fresh', 'a fresh install from the new stick', fresh=True)
    if 'U14' in ROWS:
        outd = sudo_session('u14', 'U14-sudo-session')
        passed('U14-sudo-session', f'typed at the installed console as root, uid 1000 and lobo; captures in {outd.name}/')
    passed('U9-fresh', f'the new stick installed the target in {secs} s with its own /etc/pax-install/manifest; the upgrade with the same stick read it, no baseline: "No upgrade needed", every path as it was')


def u15():
    """px106: a fresh install with root's and wolf's passwords; login asks; an upgrade keeps shadow."""
    row = 'U15-passwords'
    disks()
    secs = install_from(C['new'], C['sym_new'], 'u15-install', row, passwords={'root': PW['root'], 'wolf': PW['wolf']})
    img = root_image(work/'u15-root.img')
    try:
        st = debugfs_stat(img, '/etc/shadow', row)
        shadow0 = debugfs_cat(img, '/etc/shadow', row)
    finally:
        img.unlink()
    if st != ('regular', 0o600, 0, 0):
        fail(row, f'/etc/shadow is {st}; want regular 0600 0 0')
    f = {l.split(':')[0]: l.split(':')[1] for l in shadow0.decode(errors='replace').splitlines() if l.count(':') == 8}
    if not (f.get('root', '').startswith('$7$') and f.get('wolf', '').startswith('$7$') and f.get('lobo') == '!'):
        fail(row, f'the passwords are not $7$ lines, or lobo is not locked: {[(n, v[:4]) for n, v in f.items()]}')
    def boot(name):
        m = Machine(name, C['sym_new'], None)
        try:
            m.wait(r'^(\S+ )?login: *$', row, 900)
            m.type('root\n')
            m.wait(r'Password: *$', row, 120, last=True)
            m.type(PW['wrong'] + '\n')
            s = m.wait(r'^Login incorrect', row, 120)
            if FIRST_BOOT in m.unwrapped(s):
                fail(row, 'the first-boot line with passwords set')
            login(m, row, timeout=120, password=PW['root'], first_boot=False)
            s = m.command('id -u; echo id=$?', row)
            need(m.unwrapped(s), 'id=0', row)
            poweroff(m, row)
        finally:
            m.kill()
        check_witnesses(row)
    boot('u15-boot')
    rows0, _rc, _t = tree('u15-before', row)
    again('u15-again', row, rows0, needles=['Existing passwords and account lock settings are kept.'])
    img = root_image(work/'u15-root.img')
    try:
        shadow1 = debugfs_cat(img, '/etc/shadow', row)
    finally:
        img.unlink()
    if shadow1 != shadow0:
        fail(row, 'the upgrade changed /etc/shadow')
    boot('u15-boot-after')
    passed(row, f'installed in {secs} s with root\'s and wolf\'s passwords set at the questions ($7$ lines, lobo locked, 0600 0:0); '
           f'login asked root\'s password (a wrong one: Login incorrect), before and after an upgrade that kept /etc/shadow byte for byte')


def u10():
    disks(used='fat32')
    t0 = extents_sha(DISKS/'target.img')
    m = Machine('u10-not-pax', C['sym_new'], C['new'])
    try:
        m.upgrade_entry('U10-not-pax')
        login(m, 'U10-not-pax')
        m.run('pax-install --upgrade')
        s = m.wait(r'^pax-install: upgrade refused: ', 'U10-not-pax', 600, bad=USAGE)
        need(m.unwrapped(s), 'pax-install: upgrade refused: /dev/sdc holds ', 'U10-not-pax')
        need(m.unwrapped(s), 'not a PAX install', 'U10-not-pax')
        m.wait(PROMPT, 'U10-not-pax', 60, last=True)
        s = m.command('[ -e /mnt/target ]; echo t=$?', 'U10-not-pax')
        need(m.unwrapped(s), 't=1', 'U10-not-pax')
        poweroff(m, 'U10-not-pax')
    finally:
        m.kill()
    check_witnesses('U10-not-pax')
    if extents_sha(DISKS/'target.img') != t0:
        fail('U10-not-pax', 'the used disk changed')
    passed('U10-not-pax', 'a listed disk holding an older system (tools/used-disk fat32): nothing mounted, pax-install refused by name (not a PAX install), the disk byte-identical')


def u11():
    disks(size=1073741824)
    install_from(C['old'], C['sym_old'], 'u11-install', 'U11-no-space')
    m = Machine('u11-no-space', C['sym_new'], C['new'])
    try:
        m.upgrade_entry('U11-no-space')
        login(m, 'U11-no-space')
        s = m.command('dd if=/dev/zero of=/mnt/target/home/wolf/fill bs=1048576 count=4000; echo dd=$?', 'U11-no-space', 900)
        m.run('pax-install --upgrade')
        s = m.wait(r'^pax-install: upgrade refused: ', 'U11-no-space', 900, bad=r'^UPGRADE /dev/sdc|' + USAGE)
        need(m.unwrapped(s), "pax-install: upgrade refused: too little space on /dev/sdc's root", 'U11-no-space')
        m.wait(PROMPT, 'U11-no-space', 60, last=True)
        s = m.command('[ -e /mnt/target/etc/pax-install ]; echo p=$?', 'U11-no-space')
        need(m.unwrapped(s), 'p=1', 'U11-no-space')
        poweroff(m, 'U11-no-space')
    finally:
        m.kill()
    check_witnesses('U11-no-space')
    passed('U11-no-space', 'a 1 GiB 860 from the old stick, its root filled by a user file: pax-install refused by name (too little space), /etc/pax-install not made')


U12_OLD = "printf '# px93 U12: an earlier installer wrote this login\\nexec /bin/pelt -i -m\\n' > /mnt/target/etc/pax-login; echo w=$?"
U12_LINE = b'# px93 U12: the user own line\n'


def u12():
    """R-px93-9: a generated file holding the text an earlier installer wrote
    (its manifest's row says so) is the installer's: regenerated, nothing
    beside it. The same file edited by its user is kept, the new text beside
    it as .pax-new; and a third run changes nothing, so the manifest the
    upgrade wrote records the installer's text, not the user's."""
    row = 'U12-installer-text'
    disks()
    install_from(C['new'], C['sym_new'], 'u12-install', row)
    rows, rc, text = tree('u12-installed', row)
    want = rows.get('/etc/pax-login', ('', 0, ''))[2]
    if rc != 0 or not want or '/etc/pax-install/manifest' not in rows:
        fail(row, f'the fresh install: e2fsck -fn exit {rc}, /etc/pax-login {want!r}')
    # The earlier installer's text, and the install's manifest naming it as the installer's.
    m = Machine('u12-upgrade', C['sym_new'], C['new'])
    try:
        m.upgrade_entry(row)
        login(m, row)
        s = m.command(U12_OLD, row)
        need(m.unwrapped(s), 'w=0', row)
        s = m.command("grep -v ' /etc/pax-login$' /mnt/target/etc/pax-install/manifest > /root/m.u12; echo g=$?", row)
        need(m.unwrapped(s), 'g=0', row)
        s = m.command("d=$(sha256sum /mnt/target/etc/pax-login | cut -d' ' -f1); printf 'g 0644 0 0 0 %s /etc/pax-login\\n' \"$d\" >> /root/m.u12; cat /root/m.u12 > /mnt/target/etc/pax-install/manifest; echo m=$?", row)
        need(m.unwrapped(s), 'm=0', row)
        upgrade(m, 'U12-old-text', ['Write configuration: /etc/pax-login (the installed login: an earlier installer'])
        plan = (work/'U12-old-text-plan.txt').read_text()
        if 'Keep: /etc/pax-login' in plan or '/etc/pax-login.pax-new' in plan:
            fail(row, 'the earlier installer\'s text was kept as the user\'s:\n' + plan)
        poweroff(m, row)  # the answer to pax-install's reboot-or-power-off question
    finally:
        m.kill()
    check_witnesses(row)
    rows, rc, text = tree('u12-regenerated', row)
    if rows.get('/etc/pax-login', ('', 0, ''))[2] != want or '/etc/pax-login.pax-new' in rows:
        fail(row, f'after the first upgrade /etc/pax-login is {rows.get("/etc/pax-login")}, not the installer\'s {want}, or a .pax-new is beside it')
    # The upgraded disk alone, root logged in at its console (px106: by /bin/login).
    b = Machine('u12-boot', C['sym_new'], None)
    try:
        login(b, row)
        s = b.command('echo in=$?', row)
        need(b.unwrapped(s), 'in=0', row)
        poweroff(b, row)
    finally:
        b.kill()
    check_witnesses(row)
    # The user's edit: kept, the new text beside it.
    m = Machine('u12-edited', C['sym_new'], C['new'])
    try:
        m.upgrade_entry(row)
        login(m, row)
        s = m.command("printf '# px93 U12: the user own line\\n' >> /mnt/target/etc/pax-login; echo e=$?", row)
        need(m.unwrapped(s), 'e=0', row)
        upgrade(m, 'U12-edited', ['Keep: /etc/pax-login (the installed login: yours kept)', 'Save new configuration beside yours: /etc/pax-login.pax-new (the installed login)'])
        poweroff(m, row)
    finally:
        m.kill()
    check_witnesses(row)
    rows, rc, text = tree('u12-edited', row)
    # Once more: nothing to change, so the manifest records the installer's text, not the user's.
    again('u12-again', row, rows)
    top = work/'u12-again-tree'
    kids = list(top.iterdir())
    top = kids[0] if len(kids) == 1 and not (top/'etc').exists() else top
    login_now = (top/'etc/pax-login').read_bytes()
    beside = (top/'etc/pax-login.pax-new').read_bytes() if (top/'etc/pax-login.pax-new').exists() else b''
    if hashlib.sha256(beside).hexdigest() != want:
        fail(row, f'/etc/pax-login.pax-new is not the installer\'s text: {hashlib.sha256(beside).hexdigest()}')
    if login_now != beside + U12_LINE:
        fail(row, '/etc/pax-login is not the regenerated text with the user\'s line')
    mrow = manifest_rows((top/'etc/pax-install/manifest').read_text()).get('/etc/pax-login')
    if mrow is None or mrow[2] != want:
        fail(row, f'the manifest\'s /etc/pax-login row is not the installer\'s text: {mrow}')
    if rc != 0:
        fail(row, f'e2fsck -fn exit {rc}:\n{text}')
    passed(row, 'an earlier installer\'s /etc/pax-login (the manifest\'s row) regenerated, nothing beside it, and root logged in at the upgraded disk\'s console (px106: /bin/login, which /etc/pax-run names; /etc/pax-login only starts it); the user\'s edit kept with /etc/pax-login.pax-new the new text; a third run "No upgrade needed"; the manifest records the installer\'s text; e2fsck -fn clean')


def main():
    sticks()
    if 'U1' in ROWS:
        track_a()
    if 'U1d' in ROWS:
        track_d()
    if any(r in ROWS for r in ('U9', 'U10', 'U11', 'U12', 'U15')):
        track_x()
    result['leg_seconds'] = round(time.monotonic() - t_leg, 2)
    save()
    print(f'PASS U-all: the upgrade leg ({",".join(ROWS)}) in {result["leg_seconds"]} s', flush=True)


if __name__ == '__main__':
    configure(sys.argv[1:])
    main()
