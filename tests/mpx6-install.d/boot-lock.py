#!/usr/bin/env python3
"""pax-boot under the one update lock (docs/BOOT.md, "One lock for an installed system").

    boot-lock.py PAX_BOOT WORK DISKTOOLS [--no-skip]     (tests/mpx6-install --only boot-lock)

PAX_BOOT is tools/mkpaxboot's shipped program. Beside it is pax-boot-rows, the same program built for rows: it accepts a
plain directory as a root and an image file as its disk, whose table it still reads and checks. Every row names which one
it runs. The shipped program is run on a directory only to show that it refuses one; its good answers need a mounted
disk, and those rows are the guest's. DISKTOOLS has paxgpt and paxfat. Rows of the shipped program need root and print
SKIP without it; --no-skip makes that a failure. The disks, the reader of the EFI partition and the root's shape are
pax-boot.py's, the lock's files are tests/target-lock.d/cases.py's, and holder.c there holds one lock alone.
"""
from pathlib import Path
import fcntl
import os
import runpy
import shutil
import signal
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'target-lock.d'))
import cases  # noqa: E402

NO_SKIP = '--no-skip' in sys.argv
ARGS = [a for a in sys.argv[1:] if a != '--no-skip']
SHIPPED, WORK, TOOLS = (Path(a).resolve() for a in ARGS[:3])
ROWS = SHIPPED.with_name('pax-boot-rows')
WRITERS = ('sync', 'boot', 'confirm', 'rollback', 'bios-install')
UNCHECKED = 'pax-boot: not checked against a running update; only root gets a checked answer'
failed, passed, skipped = [], 0, 0

sys.argv = ['pax-boot.py', str(ROWS), str(WORK / 'cases'), str(TOOLS)]
pb = runpy.run_path(str(HERE / 'pax-boot.py'))

# paxfat, limine and paxgpt as the program starts them here: each call says whether descriptor 8 is the update lock,
# and a writing call waits while the file `hold` is there. Then the real tool runs in its place.
WATCHER = '''#!{python} -I
import os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
verb = next((a for a in sys.argv[1:] if a in ('copy', 'replace', 'remove', 'mkdir', 'cat', 'ls', 'free', '--dump',
                                              'bios-install')), '?')
try:
    held, lock = os.fstat(8), os.stat(here + '/../root/var/lib/pax-update/lock')
    eight = 'lock' if (held.st_dev, held.st_ino) == (lock.st_dev, lock.st_ino) else 'other'
except OSError:
    eight = 'none'
with open(here + '/calls.log', 'a') as f:
    f.write('{name} ' + verb + ' ' + eight + '\\n')
while verb in ('copy', 'replace', 'remove', 'bios-install') and os.path.exists(here + '/hold'):
    time.sleep(0.01)
real = here + '/{name}.watched'
if os.path.exists(real):
    os.execv(real, [real] + sys.argv[1:])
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


class Disk:
    """One disk and its root, its boot files in step at generation 2 (2-1 on trial, 1-1 before it), marked or not."""
    env = {}

    def __init__(self, name, marked=True, version='2-1'):
        self.c = c = pb['Case'](name)
        self.root = c.root.path
        for d in ('', 'var', 'var/lib', 'etc'):
            (self.root / d).mkdir(exist_ok=True)
            (self.root / d).chmod(0o755)
        self.setup = [c.action()]
        if version != '1-1':
            c.commit(version)
            self.setup.append(c.action())
        self.packages()
        if marked:
            self.mark()
        self.tmp = c.d / 'tmp'
        self.tmp.mkdir()

    def packages(self):
        """The generation as the package tool writes it, nothing unfinished."""
        n, state = self.c.root.generation, self.root / 'var/lib/paxage'
        cases.put(state / f'generations/{n}/db.pxg', cases.database(n), 0o644)
        cases.put(state / 'current', cases.current(n, cases.database(n)), 0o644)

    def mark(self, uuid=None):
        cases.sound(self.root)
        text = cases.MARKER.replace(cases.UUID.encode(), (uuid or self.c.uuid).encode())
        cases.put(self.root / 'var/lib/pax-update/target', text, 0o600)
        cases.put(self.root / 'etc/pax-install/target-lock', text, 0o644)

    def argv(self, verb, program=ROWS):
        c = self.c
        return [str(x) for x in (program, '--root', self.root, '--disk', c.img, '--tool-dir', c.tools, '--cmdline',
                                 c.cmdline, verb)]

    def start(self, verb, program=ROWS, **env):
        return subprocess.Popen(self.argv(verb, program), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True,
                                env={**os.environ, 'TMPDIR': str(self.tmp), **self.env, **env})

    def run(self, verb, program=ROWS, **env):
        p = self.start(verb, program, **env)
        try:
            out, err = p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
            return -1, out, 'still running after 60 s: ' + err
        return p.returncode, out, err

    def shot(self):
        """Everything a refusal must leave alone: the disk, and each name under the root and the scratch directory."""
        files = []
        for base in (self.root, self.tmp):
            for p in sorted(base.rglob('*')):
                s = p.lstat()
                files.append((str(p), s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns))
        return self.c.digest(), files

    def refused(self, name, verb, code, *words, program=ROWS):
        before = self.shot()
        got = self.run(verb, program)
        why = []
        if got[0] != code:
            why.append(f'exit {got[0]}, wanted {code}')
        why += [f'{w!r} is not said' for w in words if w not in got[2]]
        if self.shot() != before:
            why.append('something was written')
        say(name, not why, f'{"; ".join(why)}: {(got[2] or got[1]).strip()[-300:]!r}')

    def watch(self):
        for name in ('paxfat', 'paxgpt', 'limine'):
            tool = self.c.tools / name
            tool.rename(self.c.tools / f'{name}.watched')
            tool.write_text(WATCHER.replace('{python}', sys.executable).replace('{name}', name))
            tool.chmod(0o755)

    def calls(self):
        p = self.c.tools / 'calls.log'
        return [tuple(x.split()) for x in p.read_text().splitlines()] if p.exists() else []

    def lock(self):
        return self.root / 'var/lib/pax-update/lock'


def holder(disk, what, how='exclusive'):
    p = subprocess.Popen([WORK / 'holder', disk.root, what, how], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         bufsize=0)
    assert p.stdout.readline() == b'held\n'
    return p


def other_free(p):
    p.stdin.write(b'\n')
    return p.stdout.readline() == b'free\n'


def let_go(p):
    p.stdin.close()
    p.wait(10)
    p.stdout.close()


def until(test, seconds=30):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if test():
            return True
        time.sleep(0.005)
    return False


def setup_rows():
    d = Disk('BL-setup')
    say('BL-setup', all(r and r[0] == 0 for r in d.setup) and (d.root / 'var/lib/pax-boot/state').is_file(),
        f'{d.setup}')
    r = d.run('sync')
    say('BL-sound sync', r[0] == 0 and 'in step' in r[1], f'{r}')
    r = d.run('boot')
    say('BL-sound boot', r[0] == 0 and 'confirmed PAX' in r[1], f'{r}')
    say('BL-sound free-after', cases.free(d.lock()) and cases.free(d.root), 'a lock outlived the program')
    say('BL-sound no-scratch', not list(d.tmp.iterdir()), f'{list(d.tmp.iterdir())}')


def contention():
    d = Disk('BL-held')
    for verb in WRITERS:
        for what, word in (('lock', 'holds the update lock'), ('claim', 'has locked the root directory')):
            p = holder(d, what)
            alone = other_free(p)
            d.refused(f'BL-refuse {verb}-{what}', verb, 7, 'locked', word)
            say(f'BL-refuse {verb}-{what}-alone', alone, 'the other lock was not free')
            let_go(p)
    p = holder(d, 'lock', 'shared')
    d.refused('BL-refuse sync-beside-reader', 'sync', 7, 'locked')
    r = d.run('status')
    say('BL-status beside-reader', r[0] == 0 and 'default PAX' in r[1], f'{r}')
    let_go(p)
    for what in ('lock', 'claim'):
        p = holder(d, what)
        d.refused(f'BL-status beside-writer-{what}', 'status', 7, 'locked')
        let_go(p)


def whole_run():
    """The lock is held from before the first tool to the end, `boot`'s sync and confirm in one hold."""
    d = Disk('BL-hold')
    d.c.commit('3-1')
    d.packages()
    d.watch()
    (d.c.tools / 'hold').touch()
    p = d.start('boot')
    began = until(lambda: any(x[1] in ('copy', 'replace', 'remove') for x in d.calls()))
    gaps, stop = [], threading.Event()

    def sample():
        fd = os.open(d.lock(), os.O_RDONLY)
        while not stop.is_set():
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            fcntl.flock(fd, fcntl.LOCK_UN)
            time.sleep(0.05)
            if p.poll() is None and not stop.is_set():
                gaps.append(time.monotonic())
        os.close(fd)
    t = threading.Thread(target=sample)
    if began and d.lock().exists():
        t.start()
    (d.c.tools / 'hold').unlink()
    out, err = p.communicate(timeout=120)
    stop.set()
    if t.ident:
        t.join()
    say('BL-one-hold boot', p.returncode == 0 and began and t.ident and not gaps,
        f'exit {p.returncode}, began {began}, {len(gaps)} moments without the lock: {(err or out)[-200:]!r}')
    writers = [x for x in d.calls() if x[1] in ('copy', 'replace', 'remove')]
    readers = [x for x in d.calls() if x[1] in ('cat', 'ls', 'free', '--dump')]
    say('BL-fd8 writers', len(writers) > 1 and all(x[2] == 'lock' for x in writers), f'{writers}')
    say('BL-fd8 readers', readers and all(x[2] == 'none' for x in readers), f'{set(readers)}')
    d.c.commit('3-1', bios=pb['blob']('limine-bios.sys 2', 69632))
    d.packages()
    (d.c.tools / 'calls.log').unlink()
    r = d.run('bios-install')
    say('BL-fd8 limine', r[0] == 0 and ('limine', 'bios-install', 'lock') in d.calls(), f'{r} {d.calls()}')


def orphan(kind=''):
    """The program killed while its tool is about to write: the tool alone keeps the next writer out. On a root without
    the update lock it does so with the root directory, or on the running root with pax-boot's own lock."""
    tag, own = f'BL-child {kind and kind + "-"}', 'var/lib/pax-boot/lock'
    lock, word = {'': ('var/lib/pax-update/lock', 'holds the update lock'),
                  'unmarked-mounted': ('', 'has locked the root directory'),
                  'unmarked-running': (own, 'another pax-boot holds')}[kind]
    d = Disk(f'BL-child{kind}', marked=not kind)
    lock = d.root / lock
    if kind == 'unmarked-running':
        d.env = {'TARGET_ROWS_RUNNING': '1'}
    others = [x for x in (d.root, d.root / own) if x != lock]
    d.c.commit('3-1')
    d.packages()
    d.watch()
    (d.c.tools / 'hold').touch()
    p = d.start('sync')
    began = until(lambda: any(x[1] in ('copy', 'replace', 'remove') for x in d.calls()))
    p.send_signal(signal.SIGKILL)
    p.communicate()
    held = began and not cases.free(lock) and all(cases.free(x) for x in others)
    say(f'{tag}holds-alone', held, f'began {began}: its lock was free, or another was not')
    d.refused(f'{tag}next-writer', 'sync', 7, word)
    (d.c.tools / 'hold').unlink()
    say(f'{tag}then-free', until(lambda: cases.free(lock)), 'the lock outlived the tool')
    r = d.run('sync')
    why = pb['check_entries'](d.c, [('PAX 3-1', '/boot/pax-3-1', d.c.k['3-1']),
                                    ('PAX 2-1 (previous kernel)', '/boot/pax-2-1', d.c.k['2-1'])]) if r[0] == 0 else r
    say(f'{tag}converges', not why, f'{why}')


def orphan_unmarked_mounted():
    orphan('unmarked-mounted')


def orphan_unmarked_running():
    orphan('unmarked-running')


def status_refused(d, name, word, user=False, seen=True):
    """`status` exits 1 whenever it says that updates are refused, and says why, to root and to anybody else."""
    r = d.run('status', **({'TARGET_ROWS_USER': '1'} if user else {}))
    lines = r[1].splitlines()
    first = not user or lines[:1] == [UNCHECKED]
    said = any(x.startswith('pax-boot: updates are refused: ') and word in x for x in lines)
    say(f'BL-status {name}', first and said == seen and r[0] == (1 if seen else 0), f'{r}')


def states():
    """Each unsound lock is refused by its word, by every writer, with nothing written."""
    lib, etc = 'var/lib/pax-update', 'etc/pax-install'
    broken = (
        ('incomplete', lambda r: [shutil.rmtree(r / lib), (r / etc / 'target-lock').unlink(),
                                  (r / f'{lib}.new').mkdir(0o700)], 'target-lock-incomplete'),
        ('malformed', lambda r: (r / lib / 'lock').chmod(0o644), 'target-lock-malformed'),
        ('lost', lambda r: [shutil.rmtree(r / lib), (r / etc / 'target-lock').unlink(),
                            cases.put(r / etc / 'package-state', cases.EVIDENCE, 0o644)], 'target-lock-malformed'),
        ('version', lambda r: [cases.put(r / p, cases.MARKER.replace(b'lock 1', b'lock 2'), m) for p, m in
                               ((f'{lib}/target', 0o600), (f'{etc}/target-lock', 0o644))], 'target-lock-version'),
        ('foreign', lambda r: [cases.put(r / p, cases.MARKER, m) for p, m in
                               ((f'{lib}/target', 0o600), (f'{etc}/target-lock', 0o644))], 'target-lock-foreign'),
    )
    for name, change, word in broken:
        d = Disk(f'BL-{name}')
        change(d.root)
        for verb in WRITERS + ('status',):
            d.refused(f'BL-state {name}-{verb}', verb, 1, word)
        # Another user cannot read the disk, so a marker that names another one stays unseen, in an answer that says it is
        # not checked.
        status_refused(d, f'{name}-user', word, user=True, seen=name != 'foreign')
    for name, change, word in (
            ('second-table', lambda f, n: (f.seek(n - 512 + 40), f.write(b'\xa5')), 'table-backup'),
            ('first-table', lambda f, n: (f.seek(512 + 40), f.write(b'\xa5')), 'table-primary')):
        d = Disk(f'BL-{name}')
        with open(d.c.img, 'r+b') as f:
            change(f, d.c.img.stat().st_size)
        for verb in ('sync', 'boot', 'status'):
            d.refused(f'BL-state {name}-{verb}', verb, 1, 'target-disk-unproven', word)


def package_state():
    """Unfinished or unsound package work stops every writer; the same on an unmarked root is as it was."""
    state = 'var/lib/paxage'
    blocked = (
        ('committed', lambda r: (r / state / 'transactions/t2').mkdir(), 'transactions/t2'),
        ('in-flight', lambda r: (r / state / 'transactions/t3').mkdir(), 'transactions/t3'),
        ('no-transactions', lambda r: (r / state / 'transactions').rmdir(), 'transactions'),
        ('no-current', lambda r: (r / state / 'current').unlink(), 'current'),
        ('digest', lambda r: cases.put(r / state / 'generations/2/db.pxg', cases.database(2) + b' ', 0o644),
         'database-invalid'),
        ('no-state', lambda r: shutil.rmtree(r / state), 'var/lib/paxage is missing'),
        ('no-state-no-kernel', lambda r: [shutil.rmtree(r / state), shutil.rmtree(r / 'usr/lib/pax'),
                                          cases.put(r / 'etc/pax-install/package-state', cases.EVIDENCE, 0o644)],
         'var/lib/paxage is missing'),
        ('evidence', lambda r: cases.put(r / 'etc/pax-install/package-state', b'', 0o644), 'package-state is damaged'),
    )
    for name, change, word in blocked:
        d = Disk(f'BL-pkg-{name}')
        change(d.root)
        for verb in WRITERS:
            d.refused(f'BL-pkg {name}-{verb}', verb, 1, 'recovery-needed', word)
        status_refused(d, f'{name}-root', word)
        status_refused(d, f'{name}-user', word, user=True)
    d = Disk('BL-pkg-never')
    shutil.rmtree(d.root / state)
    shutil.rmtree(d.root / 'usr/lib/pax')
    r = d.run('boot')
    say('BL-pkg never-boot', r == (0, '', ''), f'{r}')
    d.refused('BL-pkg never-sync', 'sync', 1, 'no-kernel-package')
    # The lock files are lost, and only the package tool's record says that there was a lock: never in silence.
    d = Disk('BL-lost', marked=False)
    shutil.rmtree(d.root / 'usr/lib/pax')
    (d.root / 'etc/pax-install').mkdir(exist_ok=True)
    cases.put(d.root / 'etc/pax-install/package-state', cases.EVIDENCE, 0o644)
    d.refused('BL-pkg lost-lock-boot', 'boot', 1, 'target-lock-malformed')
    # Not an installed PAX disk, no lock and no kernel package: the boot hook has nothing to do and nothing to say.
    d = Disk('BL-elsewhere', marked=False)
    shutil.rmtree(d.root / 'usr/lib/pax')
    with open(d.c.img, 'r+b') as f:
        f.write(bytes(40 * 512))
    r = d.run('boot')
    say('BL-pkg elsewhere-boot', r == (0, '', ''), f'{r}')
    d = Disk('BL-pkg-unmarked', marked=False)
    (d.root / state / 'transactions/t2').mkdir()
    r = d.run('sync')
    say('BL-pkg unmarked-committed', r[0] == 0, f'{r}')


def private_lock():
    for marked in (True, False):
        kind = 'marked' if marked else 'unmarked'
        d = Disk(f'BL-private-{kind}', marked=marked)
        lock = d.root / 'var/lib/pax-boot/lock'
        say(f'BL-private {kind}-there', lock.is_file(), 'pax-boot left no lock of its own')
        fd = os.open(lock, os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
        d.refused(f'BL-private {kind}-held', 'sync', 7, 'locked', 'another pax-boot')
        os.close(fd)
        lock.unlink()
        lock.symlink_to('state')
        d.refused(f'BL-private {kind}-link', 'sync', 1, 'boot-lock')
        lock.unlink()
        lock.mkdir()
        d.refused(f'BL-private {kind}-directory', 'sync', 1, 'boot-lock')
        names = [p.name for p in d.root.rglob('*') if p.name.startswith(('pax-update', 'target-lock'))]
        say(f'BL-private {kind}-creates-no-lock', bool(names) == marked, f'{names}')


def status():
    d = Disk('BL-status')
    damaged = d.root / 'etc/pax-install/package-state'
    r = d.run('status')
    lines = r[1].splitlines()
    say('BL-status checked', r[0] == 0 and 'not checked' not in r[1] and 'refused' not in r[1] and
        any(x.startswith('settled no: ') for x in lines), f'{r}')
    r = d.run('status', TARGET_ROWS_USER='1')
    lines = r[1].splitlines()
    say('BL-status labelled', r[0] == 0 and lines[:1] == [UNCHECKED] and 'sudo' not in r[1] and
        not any(x.startswith('settled') for x in lines) and 'default PAX 2-1' in r[1], f'{r}')
    p = holder(d, 'lock')
    r = d.run('status', TARGET_ROWS_USER='1')
    say('BL-status labelled-beside-writer', r[0] == 0 and r[1].splitlines()[:1] == [UNCHECKED], f'{r}')
    let_go(p)
    cases.put(damaged, b'', 0o644)
    word = 'pax-boot: updates are refused: recovery-needed: /etc/pax-install/package-state is damaged'
    before = d.shot()
    r = d.run('status')
    say('BL-status damaged-checked', r[0] == 1 and word in r[1].splitlines() and 'default PAX 2-1' in r[1], f'{r}')
    r = d.run('status', TARGET_ROWS_USER='1')
    say('BL-status damaged-labelled', r[0] == 1 and r[1].splitlines()[:2] == [UNCHECKED, word] and
        'sudo' not in r[1], f'{r}')
    say('BL-status writes-nothing', d.shot() == before, 'status wrote something')
    d.refused('BL-owner sync', 'sync', 1, 'recovery-needed')
    before = d.shot()
    r = d.run('sync', TARGET_ROWS_USER='1')
    say('BL-owner not-root', r[0] == 1 and 'not root' in r[2] and 'target-lock' not in r[2] and d.shot() == before,
        f'{r}')


def settled():
    """The one good answer, and each of its conditions made false."""
    def fresh(name):
        d = Disk(name)
        d.c.boot_into('2-1')
        r = d.run('boot')
        assert r[0] == 0, r
        facts = d.c.cmdline.with_suffix('.facts')
        facts.write_text(f'kernel-sha256 {pb["sha"](d.c.k["2-1"])}\n')
        return d, facts

    def state_line(d, old, new):
        p = d.root / 'var/lib/pax-boot/state'
        s = p.read_text()
        line = next(x for x in s.splitlines() if x.startswith(old))
        p.write_text(s.replace(line + '\n', new + '\n'))

    def answer(d):
        r = d.run('status')
        return next((x for x in r[1].splitlines() if x.startswith('settled')), f'{r}')
    d, facts = fresh('BL-settled')
    got = answer(d)
    say('BL-settled yes', got == 'settled yes', got)
    other = 'f' * 64
    for name, change, word in (
            ('trial', lambda d, f: state_line(d, 'trial ', f'trial {other}'), 'on trial'),
            ('pending', lambda d, f: state_line(d, 'pending ', f'pending {other}'), 'pending'),
            ('confirmed', lambda d, f: state_line(d, 'confirmed ', f'confirmed {other}'), 'confirmed'),
            ('attempts', lambda d, f: (d.root / 'var/lib/pax-boot/attempts').write_text('00000000'), 'attempts'),
            ('menu', lambda d, f: state_line(d, 'conf ', f'conf {other}'), 'menu'),
            ('root-kernel', lambda d, f: (d.c.commit('3-1'), d.packages()), 'kernel'),
            ('other-kernel-runs', lambda d, f: f.write_text(f'kernel-sha256 {other}\n'), 'running kernel'),
            ('unmeasured', lambda d, f: f.unlink(), 'running kernel'),
            ('armed', lambda d, f: d.c.root.put('var/lib/pax-upgrade/armed', b'x'), 'image upgrade'),
            ('upgrading', lambda d, f: d.c.root.put('etc/pax-install/upgrading', b'x'), 'image upgrade'),
            ('no-state', lambda d, f: (d.root / 'var/lib/pax-boot/state').unlink(), 'state'),
            ('unfinished', lambda d, f: (d.root / 'var/lib/paxage/transactions/t2').mkdir(), 'transactions/t2')):
        d, facts = fresh(f'BL-settled-{name}')
        change(d, facts)
        got = answer(d)
        say(f'BL-settled not-{name}', got.startswith('settled no: ') and word in got, got)
    d, facts = fresh('BL-settled-leftovers')
    d.c.root.put('var/lib/pax-upgrade/attempts', b'11100000')
    got = answer(d)
    say('BL-settled leftover-attempts', got == 'settled yes', got)


def shipped():
    """The shipped program: no plain directory, no image file, whoever holds what."""
    names = [f'BL-shipped {x}' for x in ('held', 'directory', 'unmarked-directory', 'owner', 'status-directory')]
    if os.geteuid():
        for n in names:
            skip(n, 'needs root')
        return
    d = Disk('BL-shipped')
    for p in [d.root, *d.root.rglob('*')]:
        os.chown(p, 0, 0, follow_symlinks=False)
    p = holder(d, 'lock')
    d.refused(names[0], 'sync', 7, 'holds the update lock', program=SHIPPED)
    let_go(p)
    d.refused(names[1], 'sync', 1, 'target-disk-unproven', program=SHIPPED)
    d.refused(names[4], 'status', 1, 'target-disk-unproven', program=SHIPPED)
    os.chown(d.lock(), 1000, 1000)
    d.refused(names[3], 'sync', 1, 'target-lock-malformed', program=SHIPPED)
    d = Disk('BL-shipped-unmarked', marked=False)
    d.refused(names[2], 'sync', 1, 'target-disk-unproven', program=SHIPPED)


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / 'cases').mkdir(parents=True)
    os.environ['SOURCE_DATE_EPOCH'] = '1700000000'
    subprocess.run(['cc', '-std=c11', '-D_GNU_SOURCE', '-D_DARWIN_C_SOURCE', '-Wall', '-Wextra', '-Werror',
                    str(HERE.parent / 'target-lock.d/holder.c'), '-o', str(WORK / 'holder')], check=True, timeout=60)
    for f in (setup_rows, contention, whole_run, orphan, orphan_unmarked_mounted, orphan_unmarked_running, states,
              package_state, private_lock, status, settled, shipped):
        try:
            f()
        except Exception as e:  # a harness error is a red row by name, never a pass
            say(f'BL-harness {f.__name__}', False, f'{type(e).__name__}: {e}')
    print(f'boot-lock rows: {passed} passed, {len(failed)} failed, {skipped} skipped')
    return 1 if failed or (skipped and NO_SKIP) else 0


if __name__ == '__main__':
    sys.exit(main())
