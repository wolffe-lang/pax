#!/usr/bin/env python3
"""pax-upgrade and pax-install --upgrade under the one update lock (docs/BOOT.md, "One lock for an installed system").

    upgrade-lock.py BIN WORK DISKTOOLS REPO [--no-skip]     (tests/mpx6-install --only upgrade-lock)

BIN holds tools/mkinstall's shipped pax-upgrade and pax-install, and pax-upgrade-rows, the updater built for rows: it
takes a plain directory as the root and an image file as its disk (tests/target-lock.d/admission-rows.lu). pax-install
and reboot are stand-ins here, so what `apply` hands to its child is seen; the real pair runs in the guest rows. DISKTOOLS
has paxgpt, paxfat and paxext2. Rows of the shipped programs need root and print SKIP without it. The disk is
pax-boot.py's, the lock's files target-lock.d/cases.py's, the watched tools and the holder boot-lock.py's.
"""
from pathlib import Path
import fcntl
import os
import runpy
import shutil
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'target-lock.d'))
import cases  # noqa: E402

NO_SKIP = '--no-skip' in sys.argv
BIN, WORK, TOOLS, REPO = (Path(a).resolve() for a in [a for a in sys.argv[1:] if a != '--no-skip'][:4])
ROWS = BIN / 'pax-upgrade-rows'
sys.argv = ['boot-lock.py', str(BIN / 'pax-boot'), str(WORK), str(TOOLS)]
bl = runpy.run_path(str(HERE / 'boot-lock.py'))
sys.argv = ['pax-upgrade.py', *[str(x) for x in (ROWS, WORK, TOOLS, BIN / 'pax-install', REPO)]]
pu = runpy.run_path(str(HERE / 'pax-upgrade.py'))
pb, holder, other_free, let_go, until = (bl[x] for x in ('pb', 'holder', 'other_free', 'let_go', 'until'))
MODEL, SERIAL = pu['MODEL'], pu['SERIAL']
STAGE = 'var/lib/pax-upgrade'
CONF = '/boot/limine/limine.conf'
LOG = 'var/log/pax-upgrade.log'
UNCHECKED = 'pax-upgrade: not checked against a running update; only root gets a checked answer'
DAMAGED = 'updates are refused: recovery-needed: /etc/pax-install/package-state is damaged'
WRITERS = ('arm', 'disarm', 'clean', 'boot', 'apply')
failed, passed, skipped = [], 0, 0

STAND_IN = '''#!{python} -I
import os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
name = os.path.basename(sys.argv[0])
def what():
    try:
        s = os.fstat(8)
    except OSError:
        return 'none'
    for word, path in (('lock', '/../target/var/lib/pax-update/lock'), ('directory', '/../target')):
        try:
            t = os.stat(here + path)
        except OSError:
            continue
        if (s.st_dev, s.st_ino) == (t.st_dev, t.st_ino):
            return word
    return 'other'
with open(here + '/calls.log', 'a') as f:
    f.write(name + ' ' + (' '.join(sys.argv[1:2]) or '-') + ' ' + what() + '\\n')
with open(here + '/' + name + '.args', 'w') as f:
    f.write(' '.join(sys.argv[1:]))
while os.path.exists(here + '/hold-' + name):
    time.sleep(0.01)
sys.exit(int(open(here + '/' + name + '.exit').read()) if os.path.exists(here + '/' + name + '.exit') else 0)
'''


def say(name, ok, why=''):
    global passed
    if ok:
        passed += 1
        print(f'PASS {name}', flush=True)
    else:
        failed.append(name)
        print(f'FAIL {name}: {why}', flush=True)


def skip(name, why):
    global skipped
    skipped += 1
    print(f'SKIP {name}: {why}', flush=True)


class System:
    """An image-installed root and its disk, with a newer image received; `target` is the root as `apply` sees it."""

    def __init__(self, name, marked=True, received=True):
        self.d = WORK / 'systems' / name
        shutil.rmtree(self.d, ignore_errors=True)
        self.d.mkdir(parents=True)
        self.root, self.img, self.tools = self.d / 'root', self.d / 'disk.img', self.d / 'tools'
        for p in ('etc/pax-install', 'home', 'var/log', 'var/lib', 'mnt'):
            (self.root / p).mkdir(parents=True)
        for p in (self.root, *self.root.rglob('*')):
            p.chmod(0o755)
        self.uuid = pb['make_disk'](self.d, self.img, f'px284-{name}', pb['blob']('installed', 1 << 20),
                                    pb['blob']('efi', 65536), pb['blob']('bios', 65536), root_mib=64)
        pb['must']([TOOLS / 'paxext2', '--from', self.d / 'root/home', '--label', 'pax-root', '--seed', name,
                    '--journal', '1024', '--offset', pb['ROOT_START'], 64 << 20, self.img])
        self.installed_conf = pb['Esp'](self.img).read(CONF)
        (self.root / 'etc/fstab').write_text(f'PARTUUID={self.uuid} / ext3 rw 0 1\n')
        (self.root / 'etc/pax-release').write_text('kernel ' + 'a' * 40 + ' old\nsource-date-epoch 1000 -\n')
        entry = (REPO / 'user/install/pax-upgrade/entry').read_bytes()
        self.archive = pu['newc']({
            'boot': None, 'boot/pax': pb['blob']('new kernel', 200000), 'etc': None,
            'usr/share/pax-upgrade/entry': entry,
            'etc/pax-release': b'kernel ' + b'c' * 40 + b' new\nsource-date-epoch 2000 -\n'})
        self.tools.mkdir()
        for t in ('paxgpt', 'paxfat'):
            shutil.copyfile(TOOLS / t, self.tools / f'{t}.watched')
            (self.tools / f'{t}.watched').chmod(0o755)
            (self.tools / t).write_text(bl['WATCHER'].replace('{python}', sys.executable).replace('{name}', t))
            (self.tools / t).chmod(0o755)
        for t in ('pax-install', 'reboot'):
            (self.tools / t).write_text(STAND_IN.replace('{python}', sys.executable))
            (self.tools / t).chmod(0o755)
        (self.d / 'target').symlink_to('root')
        (self.d / 'staged/mnt').mkdir(parents=True)
        (self.d / 'staged/mnt/target').symlink_to(self.root)
        if marked:
            cases.sound(self.root)
            text = cases.MARKER.replace(cases.UUID.encode(), self.uuid.encode())
            cases.put(self.root / 'var/lib/pax-update/target', text, 0o600)
            cases.put(self.root / 'etc/pax-install/target-lock', text, 0o644)
        if received:
            r = self.run('receive', '--sha256', pb['sha'](self.archive), data=self.archive)
            assert r[0] == 0, r

    def argv(self, *cmd, program=ROWS):
        root = self.d / 'staged' if cmd[0] == 'apply' else self.root
        return [str(x) for x in (program, '--root', root, '--disk', self.img, '--model', MODEL, '--serial', SERIAL,
                                 '--tool-dir', self.tools, *cmd)]

    def start(self, *cmd, program=ROWS, stdin=subprocess.DEVNULL, **env):
        return subprocess.Popen(self.argv(*cmd, program=program), stdin=stdin, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env={**os.environ, 'HOME': str(self.root / 'home'),
                                                             'SUDO_USER': '', **env})

    def run(self, *cmd, program=ROWS, data=None, **env):
        p = self.start(*cmd, program=program, stdin=subprocess.PIPE if data else subprocess.DEVNULL, **env)
        try:
            out, err = p.communicate(data, timeout=60)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
            return -1, out.decode(), 'still running after 60 s: ' + err.decode()
        return p.returncode, out.decode(), err.decode()

    def conf(self):
        return pb['Esp'](self.img).read(CONF)

    def armed(self):
        return b'pax.staged=' in self.conf() and (self.root / STAGE / 'armed').exists()

    def shot(self):
        files = [(str(p), s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns) for p in sorted(self.root.rglob('*'))
                 for s in [p.lstat()]]
        scratch = sorted(p.name for p in Path('/tmp').glob('pax-upgrade-*'))
        return pb['sha'](self.img.read_bytes()), files, scratch

    def refused(self, name, cmd, code, *words, program=ROWS):
        before = self.shot()
        got = self.run(*cmd, program=program)
        why = [] if got[0] == code else [f'exit {got[0]}, wanted {code}']
        why += [f'{w!r} is not said' for w in words if w not in got[2]]
        if self.shot() != before:
            why.append('something was written')
        say(name, not why, f'{"; ".join(why)}: {(got[2] or got[1]).strip()[-300:]!r}')

    def calls(self):
        p = self.tools / 'calls.log'
        return [tuple(x.split()) for x in p.read_text().splitlines()] if p.exists() else []

    def lock(self):
        return self.root / 'var/lib/pax-update/lock'


def sound():
    s = System('sound')
    r = s.run('arm')
    say('UL-sound arm', r[0] == 0 and s.armed(), f'{r}')
    say('UL-sound free-after', cases.free(s.lock()) and cases.free(s.root), 'a lock outlived the program')
    r = s.run('disarm')
    say('UL-sound disarm', r[0] == 0 and s.conf() == s.installed_conf, f'{r}')
    r = s.run('clean')
    say('UL-sound clean', r[0] == 0 and not (s.root / STAGE / 'staged/archive').exists(), f'{r}')
    s = System('sound-boot')
    s.run('arm')
    r = s.run('boot')  # chosen at the menu: the installed system runs while armed
    say('UL-sound boot', r[0] == 0 and s.conf() == s.installed_conf and not s.armed(), f'{r}')


def held():
    s = System('held')
    s.run('arm')
    for verb in WRITERS:
        for what, word in (('lock', 'holds the update lock'), ('claim', 'has locked the root directory')):
            p = holder(s, what)
            alone = other_free(p)
            s.refused(f'UL-refuse {verb}-{what}', [verb], 7, 'locked', word)
            say(f'UL-refuse {verb}-{what}-alone', alone, 'the other lock was not free')
            let_go(p)
    s = System('held-never-staged', received=False)
    p = holder(s, 'lock')
    s.refused('UL-refuse boot-never-staged', ['boot'], 7, 'locked')
    let_go(p)


def children():
    """Who gets descriptor 8, and that the lock is held from the first tool to the last write after the child."""
    s = System('children')
    r = s.run('arm', '--reboot')
    calls = s.calls()
    writers = [c for c in calls if c[1] in ('copy', 'replace', 'remove')]
    readers = [c for c in calls if c[1] in ('cat', 'ls', 'free', '--dump')]
    say('UL-fd8 writers', r[0] == 0 and len(writers) > 2 and all(c[2] == 'lock' for c in writers), f'{r} {writers}')
    say('UL-fd8 mkdir', any(c[1] == 'mkdir' for c in calls) and
        all(c[2] == 'lock' for c in calls if c[1] == 'mkdir'), f'{calls}')
    say('UL-fd8 readers', bool(readers) and all(c[2] == 'none' for c in readers), f'{set(readers)}')
    say('UL-fd8 reboot', ('reboot', '-', 'none') in calls, f'{calls}')
    (s.tools / 'hold-pax-install').touch()
    p = s.start('apply')
    began = until(lambda: any(c[0] == 'pax-install' for c in s.calls()))
    gaps, stop = [], threading.Event()

    def sample():
        fd = os.open(s.lock(), os.O_RDONLY)
        while not stop.is_set():
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            fcntl.flock(fd, fcntl.LOCK_UN)
            time.sleep(0.05)
            if p.poll() is None and not stop.is_set():
                gaps.append(1)
        os.close(fd)
    t = threading.Thread(target=sample)
    if began:
        t.start()
    (s.tools / 'hold-pax-install').unlink()
    out, err = p.communicate(timeout=60)
    stop.set()
    if t.ident:
        t.join()
    say('UL-one-hold apply', p.returncode == 0 and began and not gaps, f'exit {p.returncode}, {len(gaps)} gaps: {err}')
    say('UL-fd8 pax-install', ('pax-install', '--upgrade', 'lock') in s.calls(), f'{s.calls()}')
    args = (s.tools / 'pax-install.args').read_text().split() if (s.tools / 'pax-install.args').exists() else []
    say('UL-fd8 held-lock-said', args[:2] == ['--upgrade', '--armed'] and args[-1:] == ['--held-lock'], f'{args}')
    say('UL-sound apply', s.conf() == s.installed_conf and not s.armed(), 'the menu was not put back')
    # A root without the lock: the claim is what protects it, so the child gets that.
    s = System('children-unmarked', marked=False)
    s.run('arm')
    r = s.run('apply')
    say('UL-fd8 pax-install-unmarked', r[0] == 0 and ('pax-install', '--upgrade', 'directory') in s.calls(),
        f'{r} {s.calls()}')
    # The next writer beside that child, while its parent lives and after it was killed.
    for name in ('alive', 'killed'):
        s = System(f'unmarked-{name}', marked=False)
        s.run('arm')
        (s.tools / 'hold-pax-install').touch()
        p = s.start('apply')
        began = until(lambda: any(c[0] == 'pax-install' for c in s.calls()))
        if name == 'killed':
            p.kill()
            p.wait()
        s.refused(f'UL-child unmarked-{name}', ['disarm'], 7, 'has locked the root directory')
        (s.tools / 'hold-pax-install').unlink()
        say(f'UL-child unmarked-{name}-then-free', began and until(lambda: cases.free(s.root)), 'the claim stayed')
        if name == 'alive':
            p.communicate()
    # The parent killed while its child runs: the child alone keeps the next writer out.
    s = System('orphan')
    s.run('arm')
    (s.tools / 'hold-pax-install').touch()
    p = s.start('apply')
    began = until(lambda: any(c[0] == 'pax-install' for c in s.calls()))
    p.kill()
    p.wait()  # its output stays open in the child
    say('UL-child holds-alone', began and not cases.free(s.lock()) and cases.free(s.root), f'began {began}')
    s.refused('UL-child next-writer', ['disarm'], 7, 'holds the update lock')
    (s.tools / 'hold-pax-install').unlink()
    say('UL-child then-free', until(lambda: cases.free(s.lock())), 'the lock outlived the child')


def status_refused(s, name, word, user=False):
    """`status` exits 1 whenever updates are refused, and says why, to root and to anybody else."""
    r = s.run('status', **({'TARGET_ROWS_USER': '1'} if user else {}))
    lines = r[1].splitlines()
    first = not user or lines[:1] == [UNCHECKED]
    said = any(x.startswith('pax-upgrade: updates are refused: ') and word in x for x in lines)
    say(name, first and said and r[0] == 1, f'{r}')


def states():
    lib, etc = 'var/lib/pax-update', 'etc/pax-install'
    for name, change, word in (
            ('malformed', lambda r: (r / lib / 'lock').chmod(0o644), 'target-lock-malformed'),
            ('lost', lambda r: [shutil.rmtree(r / lib), (r / etc / 'target-lock').unlink(),
                                cases.put(r / etc / 'package-state', cases.EVIDENCE, 0o644)], 'target-lock-malformed'),
            ('foreign', lambda r: [cases.put(r / p, cases.MARKER, m) for p, m in
                                   ((f'{lib}/target', 0o600), (f'{etc}/target-lock', 0o644))], 'target-lock-foreign')):
        s = System(f'state-{name}')
        s.run('arm')
        change(s.root)
        for verb in WRITERS:
            s.refused(f'UL-state {name}-{verb}', [verb], 1, word)
        status_refused(s, f'UL-state {name}-status', word)
        if name != 'foreign':  # only root can read the disk
            status_refused(s, f'UL-state {name}-status-user', word, user=True)
    s = System('state-table')
    s.run('arm')
    with open(s.img, 'r+b') as f:
        f.seek(s.img.stat().st_size - 512 + 40)
        f.write(b'\xa5')
    for verb in WRITERS:
        s.refused(f'UL-state second-table-{verb}', [verb], 1, 'target-disk-unproven', 'table-backup')


def package_state():
    """No new image over unfinished or damaged package state; undoing an arm stays possible."""
    for name, change, word in (
            ('evidence', lambda r: cases.put(r / 'etc/pax-install/package-state', b'', 0o644),
             'package-state is damaged'),
            ('unfinished', lambda r: (cases.packaged(r) / 'transactions/t4').mkdir(), 'transactions/t4'),
            ('no-transactions', lambda r: (cases.packaged(r) / 'transactions').rmdir(), 'transactions'),
            ('no-current', lambda r: (cases.packaged(r) / 'current').unlink(), 'current')):
        s = System(f'pkg-{name}')
        keep = {p: (s.root / p).read_bytes() for p in ('var/lib/pax-update/target', 'etc/pax-install/target-lock')}
        if name != 'evidence':
            shutil.rmtree(s.root / 'var/lib/pax-update')
        change(s.root)
        cases.put(s.root / 'var/lib/pax-update/target', keep['var/lib/pax-update/target'], 0o600)
        cases.put(s.root / 'etc/pax-install/target-lock', keep['etc/pax-install/target-lock'], 0o644)
        s.refused(f'UL-pkg {name}-arm', ['arm'], 1, 'recovery-needed', word)
        status_refused(s, f'UL-pkg {name}-status', word)
        status_refused(s, f'UL-pkg {name}-status-user', word, user=True)
    s = System('pkg-armed')
    s.run('arm')
    cases.put(s.root / 'etc/pax-install/package-state', b'', 0o644)
    r = s.run('disarm')
    say('UL-pkg armed-then-disarm', r[0] == 0 and s.conf() == s.installed_conf, f'{r}')


def status():
    s = System('status')
    r = s.run('status')
    say('UL-status checked', r[0] == 0 and 'received: ' in r[1] and 'not checked' not in r[1] and 'refused' not in r[1],
        f'{r}')
    r = s.run('status', TARGET_ROWS_USER='1')
    say('UL-status labelled', r[0] == 0 and r[1].splitlines()[:1] == [UNCHECKED] and 'received: ' in r[1], f'{r}')
    p = holder(s, 'lock')
    r = s.run('status', TARGET_ROWS_USER='1')
    say('UL-status labelled-beside-writer', r[0] == 0 and 'received: ' in r[1], f'{r}')
    r = s.run('status')
    say('UL-status beside-writer', r[0] == 7 and 'locked' in r[2], f'{r}')
    let_go(p)
    cases.put(s.root / 'etc/pax-install/package-state', b'', 0o644)
    before = s.shot()
    r = s.run('status')
    say('UL-status damaged-checked', r[0] == 1 and f'pax-upgrade: {DAMAGED}' in r[1].splitlines() and
        'received: ' in r[1], f'{r}')
    r = s.run('status', TARGET_ROWS_USER='1')
    say('UL-status damaged-labelled', r[0] == 1 and r[1].splitlines()[:2] == [UNCHECKED, f'pax-upgrade: {DAMAGED}'],
        f'{r}')
    say('UL-status writes-nothing', s.shot() == before, 'status wrote something')
    before = s.shot()
    for verb in WRITERS:
        r = s.run(verb, TARGET_ROWS_USER='1')
        ok = r[0] == (0 if verb == 'boot' else 1) and 'target-lock' not in r[2] and s.shot() == before
        say(f'UL-owner {verb}', ok, f'{r}')
    # Its lock files are lost, and only the package tool's record says that there was a lock: never in silence.
    s = System('lost', marked=False, received=False)
    cases.put(s.root / 'etc/pax-install/package-state', cases.EVIDENCE, 0o644)
    s.refused('UL-boot lost-lock', ['boot'], 1, 'target-lock-malformed')
    # A machine that is not an installed PAX: its boot hook has nothing to do and nothing to say.
    s = System('elsewhere', marked=False, received=False)
    with open(s.img, 'r+b') as f:
        f.write(bytes(40 * 512))
    r = s.run('boot')
    say('UL-boot not-installed', r == (0, '', ''), f'{r}')


def shipped():
    names = [f'UL-shipped {x}' for x in ('held', 'directory', 'install-directory', 'install-nothing',
                                         'install-held-lock-alone', 'install-given-nothing')]
    if os.geteuid() or sys.platform != 'linux':
        for n in names:
            skip(n, 'needs root on Linux')
        return
    s = System('shipped')
    for p in [s.root, *s.root.rglob('*')]:
        os.chown(p, 0, 0, follow_symlinks=False)
    p = holder(s, 'lock')
    s.refused(names[0], ['arm'], 7, 'holds the update lock', program=BIN / 'pax-upgrade')
    let_go(p)
    s.refused(names[1], ['arm'], 1, 'target-disk-unproven', program=BIN / 'pax-upgrade')
    target = Path('/mnt/target')
    if target.exists():
        for n in names[2:]:
            skip(n, '/mnt/target is there on this host')
        return

    def install(name, code, word, *more):
        before, scratch = s.shot(), sorted(Path('/tmp').glob('pax-install-*'))
        r = subprocess.run([BIN / 'pax-install', '--upgrade', *more], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=60)
        same = s.shot() == before and scratch == sorted(Path('/tmp').glob('pax-install-*'))
        say(name, r.returncode == code and word in r.stderr and same, f'exit {r.returncode}, same {same}: {r.stderr!r}')

    def not_mounted(name):
        """Nothing is mounted there: the installer says what it always said, about disks and its list, not about a lock."""
        before = s.shot()
        r = subprocess.run([BIN / 'pax-install', '--upgrade'], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=60)
        say(name, r.returncode == 1 and 'pax-install: ' in r.stderr and 'target-' not in r.stderr and s.shot() == before,
            f'exit {r.returncode}: {r.stderr!r}')
    not_mounted(names[3])
    shutil.copytree(s.root, target, symlinks=True)
    try:
        for a, b in ((s.root / x, target / x) for x in ('var/lib/pax-update', 'var/lib/pax-update/lock')):
            shutil.copystat(a, b)
        not_mounted(names[2])
        install(names[4], 2, 'usage', '--held-lock')
        install(names[5], 1, 'target-lock-handoff', '--armed', f'{target}/{STAGE}/armed', '--held-lock')
    finally:
        shutil.rmtree(target)


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / 'cases').mkdir(parents=True)
    os.environ['SOURCE_DATE_EPOCH'] = '1700000000'
    subprocess.run(['cc', '-std=c11', '-D_GNU_SOURCE', '-D_DARWIN_C_SOURCE', '-Wall', '-Wextra', '-Werror',
                    str(HERE.parent / 'target-lock.d/holder.c'), '-o', str(WORK / 'holder')], check=True, timeout=60)
    for f in (sound, held, children, states, package_state, status, shipped):
        try:
            f()
        except Exception as e:  # a harness error is a red row by name, never a pass
            say(f'UL-harness {f.__name__}', False, f'{type(e).__name__}: {e}')
    print(f'upgrade-lock rows: {passed} passed, {len(failed)} failed, {skipped} skipped')
    return 1 if failed or (skipped and NO_SKIP) else 0


if __name__ == '__main__':
    sys.exit(main())
