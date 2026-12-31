#!/usr/bin/env python3
"""An image upgrade and the package client's two copies, in PAX guests. Linux/KVM, root, no network.

    pair-upgrade.py STICK WORK --bin DIR --client FILE [--rows one,613,ext4,staged]
    pair-upgrade.py STICK WORK --over NEWER --rows ext4
    pair-upgrade.py STICK WORK --bin DIR --client FILE --rows setup-one,setup-613
    pair-upgrade.py --selftest

STICK is a PAX live stick; it is copied, never written. DIR holds the pax-install (tools/mkinstall) that upgrades, with the
paxgpt, paxfat and paxext2 (tools/mkdisktools) it runs, the pax-finish and pax-finish-paxfat (tools/mkinstall finish) that
end a cut upgrade, and for `staged` the pax-upgrade too. FILE is the client the upgrading image brings: a static program that
this host can run too. Its release is read from it, so no row names one.

one     One row for each case of CASES, below: an installed disk whose packages the client itself set up, then only the two
        copies, the client's record and the manifest's rows changed. The upgrade decides about both copies as one.
613     STICK must be the 6.13 image. Its client 0.4.0 keeps no record of itself and knows no update lock. It installs
        packages on the running system. The machine's power is cut while it does, right before its commit and right after:
        flushdisk.py keeps every point at which that machine's disk was durable. `613-committed` has the rows after it only.
ext4    STICK must be the 6.13 image. A machine as many are: 6.13 on an ext4 root, and packages were never used there. The
        whole upgrade; and cuts of it at counted points of the disk (flushdisk.py): the last before it is decided, the first
        after, the middle and the last of the switch. What each left starts, and the upgrade run again ends it. The image
        that upgrades is NEWER, a stick with its own installer and client; without one, STICK with DIR's and FILE's and
        another kernel.
staged  A newer image through `pax-upgrade arm` and the staged start: the menu, the kernel and both copies afterwards.

Everything before a group's first row is done in named steps, each a row of its own, `...-prep-WHAT`, with a line `SEEN` that
says what it found. `setup-one` and `setup-613` do only these steps, and one pass through each kind of thing that follows.

A row prints `PASS NAME` or `FAIL NAME: CODES`, then what the machine said. CODES are the judge's words, below. The stopped
disk decides; of the console only the lines a person needs are asked for.
"""
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import SimpleNamespace as NS
import argparse
import hashlib
import os
import re
import runpy
import secrets
import select
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import time

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
CLIENT, RECOVERY = 'bin/pxg', 'usr/lib/pax-recovery/pxg'
STATE, RECORD = 'var/lib/paxage', 'var/lib/paxage/client'
MODEL, SERIAL = 'PAX PAIR DISK', 'PAX-PAIR-1'
PASSWORD = 'pair-' + secrets.token_hex(6)
MANY = 1500
PROMPT = r'root@\S* \S+# '
failed = 0

# --- the table ----------------------------------------------------------------------------------------------------------
# The contents by name: `image` is the client the image brings, `had` another client, `trial` a third, `hand` a program
# somebody made, `broken` no program at all. Releases by name: `older` and `newer` than the image's, `same`.


def case(want, client, recovery, record=None, shipped='image', there=(), kept=(), words=(), cut=False, never=False, named=None, failed=None):
    """What is on the disk (`shipped`: the client its manifest names; `there`: more files in /bin; `cut`: an upgrade by
    this image was cut there; `never`: packages were never set up, so /var/lib/paxage is not there; `named`: the
    client that the manifest's own line names, which no image up to 6.13 wrote; `failed`:
    the release and digest of the client that the record says failed its trial there), and what must come of it: `both` copies the image's, both `kept`, or `refused` with nothing
    written. `kept` names each file that keeps an old copy, with what is in it: a program somebody made is never thrown
    away, and a file that already has such a name is never written over."""
    return NS(want=want, client=client, recovery=recovery, record=record, shipped=shipped, there=dict(there), kept=dict(kept),
              words=words, cut=cut, never=never, named=named, failed=failed)


ONCE = r'^pax-install: upgrade refused: .*start the installed system once'
STAYS = r'^client: .*\bkept\b'
# The one line says what stays, which client failed, and how to try it again.
FAILED = r'^client: 0\.0\.1 is kept, both copies: .*[0-9]-1 failed its trial .*install pxg=[0-9.]+-1\b'
OLD, OLD_RECOVERY = CLIENT + '.pax-old', RECOVERY + '.pax-old'


def told(*names):
    """One line for each file that keeps an old copy, with its name."""
    return [rf'^client: .*/{re.escape(n)}$' for n in names]


CASES = {
    # No record: the client writes its first one when it replaces itself, not at a start. Most machines have none.
    'ONE-never': case('both', 'had', 'had', None, shipped='had', never=True),
    'ONE-never-current': case('both', 'image', 'image', None, never=True),
    'ONE-shipped': case('both', 'had', 'had', None, shipped='had'),
    'ONE-shipped-current': case('both', 'image', 'image', None),
    'ONE-current': case('both', 'image', 'image', ('same', 'image')),
    'ONE-newer': case('both', 'had', 'had', ('older', 'had'), words=[r'^client: .*\breplaced\b']),
    'ONE-same': case('kept', 'had', 'had', ('same', 'had'), words=[STAYS]),
    'ONE-older': case('kept', 'had', 'had', ('newer', 'had'), words=[STAYS]),
    'ONE-older-shipped': case('kept', 'had', 'had', ('newer', 'had'), shipped='had', words=[STAYS]),
    'ONE-trial': case('refused', 'trial', 'had', ('older', 'had', 0), shipped='had', words=[ONCE]),
    'ONE-trial-started': case('refused', 'trial', 'had', ('older', 'had', 1), shipped='had', words=[ONCE]),
    'ONE-record-later': case('kept', 'had', 'had', b'paxage-client 2\nsomething else\n', words=[STAYS]),
    'ONE-record-bad': case('kept', 'had', 'had', b'no record\n', words=[STAYS]),
    'ONE-damaged-newer': case('both', 'broken', 'had', ('older', 'had'), words=[r'^client: .*\breplaced\b']),
    'ONE-damaged-older': case('kept', 'broken', 'had', ('newer', 'had'), words=[STAYS + '.*next start']),
    'ONE-hand': case('both', 'hand', 'image', None, kept={OLD: 'hand'}, words=told(OLD)),
    'ONE-hand-taken': case('both', 'hand', 'image', None, there={OLD: 'trial'}, kept={OLD + '.2': 'hand'},
                           words=told(OLD + '.2')),
    'ONE-hand-link': case('both', 'hand', 'image', None, there={OLD: '/etc/motd'}, kept={OLD + '.2': 'hand'},
                          words=told(OLD + '.2')),
    'ONE-hand-there': case('both', 'hand', 'image', None, there={OLD: 'hand'}, kept={OLD: 'hand'}),
    'ONE-hand-recovery': case('both', 'image', 'hand', None, kept={OLD_RECOVERY: 'hand'}, words=told(OLD_RECOVERY)),
    'ONE-hand-recovery-taken': case('both', 'image', 'hand', None, there={OLD_RECOVERY: 'trial'},
                                    kept={OLD_RECOVERY + '.2': 'hand'}, words=told(OLD_RECOVERY + '.2')),
    'ONE-hand-both': case('both', 'hand', 'trial', None, kept={OLD: 'hand', OLD_RECOVERY: 'trial'},
                          words=told(OLD, OLD_RECOVERY)),
    'ONE-hand-both-taken': case('both', 'hand', 'trial', None, there={OLD: 'had', OLD_RECOVERY: 'trial'},
                                kept={OLD + '.2': 'hand', OLD_RECOVERY: 'trial'}, words=told(OLD + '.2')),
    'ONE-record-hand-recovery': case('both', 'had', 'hand', ('older', 'had'), kept={OLD_RECOVERY: 'hand'},
                                     words=[r'^client: .*\breplaced\b', *told(OLD_RECOVERY)]),
    # The record names a client that failed its trial on this very system.
    'ONE-failed-image': case('kept', 'had', 'had', ('older', 'had'), failed=('same', 'image'), words=[FAILED]),
    # The same release built again is other bytes, and has no trial here either.
    'ONE-failed-rebuilt': case('kept', 'had', 'had', ('older', 'had'), failed=('same', 'trial'), words=[FAILED]),
    'ONE-failed-renamed': case('kept', 'had', 'had', ('older', 'had'), failed=('older', 'image'), words=[FAILED]),
    'ONE-failed-trial': case('refused', 'trial', 'had', ('older', 'had', 0), shipped='had', failed=('same', 'image'), words=[ONCE]),
    'ONE-failed-image-damaged': case('kept', 'broken', 'had', ('older', 'had'), failed=('same', 'image'), words=[FAILED]),
    'ONE-failed-other': case('both', 'had', 'had', ('older', 'had'), failed=('older', 'trial'), words=[r'^client: .*\breplaced\b']),
    'ONE-failed-unreadable': case('kept', 'had', 'had', ('older', 'had'), failed=('same', 'no digest'), words=[STAYS + '.*' + RECORD]),
    # No record, and the manifest names the client that an image put there.
    'ONE-named-same': case('both', 'had', 'had', None, shipped='had', named=('same', 'had')),
    'ONE-named-older': case('both', 'had', 'had', None, shipped='had', named=('older', 'had')),
    'ONE-named-newer': case('kept', 'had', 'had', None, shipped='had', named=('newer', 'had'), words=[STAYS]),
    # An older image was here before and left the client; the manifest's rows are that image's.
    'ONE-named-newer-kept': case('kept', 'had', 'had', None, named=('newer', 'had'), words=[STAYS]),
    'ONE-named-older-kept': case('both', 'had', 'had', None, named=('older', 'had')),
    'ONE-named-newer-hand': case('kept', 'hand', 'had', None, shipped='had', named=('newer', 'had'), words=[STAYS]),
    'ONE-named-newer-hand-recovery': case('kept', 'had', 'hand', None, shipped='had', named=('newer', 'had'), words=[STAYS]),
    'ONE-named-newer-hand-both': case('kept', 'hand', 'trial', None, shipped='had', named=('newer', 'had'), words=[STAYS]),
    'ONE-named-older-hand-both': case('both', 'hand', 'trial', None, shipped='had', named=('older', 'had'),
                                      kept={OLD: 'hand', OLD_RECOVERY: 'trial'}, words=told(OLD, OLD_RECOVERY)),
    'ONE-named-damaged': case('refused', 'had', 'had', None, shipped='had', named='client 1.2.3',
                              words=[r'^pax-install: upgrade refused: .*manifest is unreadable']),
    'ONE-cut-pair': case('both', 'had', 'image', ('older', 'had'), cut=True),
    'ONE-cut-kept': case('both', 'hand', 'image', None, there={OLD: 'hand'}, kept={OLD: 'hand'}, cut=True),
}
SETUP_CASES = ['ONE-newer', 'ONE-trial', 'ONE-hand-both-taken']  # One that goes through, one refused, one that keeps old files.
HAND_MODE = 0o4755  # Of `hand` as /bin/pxg. The file that keeps it loses the set-ID bit.
BESIDE = (CLIENT + '.', RECOVERY + '.')


def record_text(spec, sha, failed=None):
    """The client's record for `spec`: the accepted client, with an attempt the one on trial, and the one
    that failed: an image's client by its package, as only a package's client has a trial."""
    if spec is None or isinstance(spec, bytes):
        return spec
    release = {'older': '0.0.1', 'newer': '999.0.0', 'same': sha['release']}
    trial = f'999.0.1 {sha["trial"]}' if len(spec) == 3 else '-'
    return (f'paxage-client 1\nactive {release[spec[0]]} {sha[spec[1]]}\ntrial {trial}\n'
            f'attempt {spec[2] if len(spec) == 3 else 0}\n'
            + (f'failed {sha["release"] if failed[0] == "same" else "0.0.2"}-1 {sha.get(failed[1], failed[1])} exit-3\n' if failed else 'failed -\n')).encode()


def named_line(spec, sha):
    """The manifest's line about its client, without its end; None for no line."""
    if spec is None or isinstance(spec, str):
        return spec
    return f'client { {"older": "0.0.1", "newer": "999.0.0", "same": sha["release"]}[spec[0]]} {sha[spec[1]]}'


def judge(c, sha, before, after):
    """The codes of all that is wrong. `before` and `after`: `files` (path -> (type, mode, uid, gid, digest)) of the names
    looked at, `marks` (names in /etc/pax-install), `ships` (path -> digest in the manifest; `client` -> its line), `menu`; `after` also has
    `code`, `again` (the second run found nothing to do) and `said`."""
    bad, b, a = [], before.files, after.files
    old = {n for n in a if n.startswith(BESIDE)}
    if any(n.endswith('.pax-new') for n in old):
        bad.append('beside')
    if any(a.get(n) != b.get(n) for n in {*a, *b} if n.startswith(STATE)):
        bad.append('state')
    if not all(re.search(w, after.said, re.M) for w in c.words):
        bad.append('said')
    if c.want == 'refused':
        if after.code == 0:
            bad.append('not-refused')
        if (a, after.marks, after.ships, after.menu) != (b, before.marks, before.ships, before.menu):
            bad.append('written')
        return sorted(bad)
    if after.code != 0:
        bad.append('exit')
    if not after.again:
        bad.append('again')
    if any(after.ships.get(n) != sha['image'] for n in (CLIENT, RECOVERY)):
        bad.append('manifest')
    if after.ships.get('client') != (named_line(('same', 'image'), sha) if c.want == 'both' else before.ships.get('client')):
        bad.append('named')
    if after.marks & {'upgrading', 'previous', 'switch'}:
        bad.append('open')
    for n, code in ((CLIENT, 'client'), (RECOVERY, 'recovery')):
        if a.get(n) != (('f', 0o755, 0, 0, sha['image']) if c.want == 'both' else b[n]):
            bad.append(code)
    held = {n: r for n, r in a.items() if n in old and not n.endswith('.pax-new')}
    want = {n: ('f', 0o755, 0, 0, sha[what]) for n, what in c.kept.items()}
    want.update({n: b[n] for n in b if n.startswith(BESIDE)})
    if held != want:
        bad.append('old-copy')
    return sorted(bad)


def planted(c, sha):
    """The files a case puts on the disk, as the disk would show them."""
    def file(name, mode=0o755):
        return ('f', mode, 0, 0, sha[name])
    files = {CLIENT: file(c.client, HAND_MODE if c.client == 'hand' else 0o755), RECOVERY: file(c.recovery)}
    for n, what in c.there.items():
        files[n] = ('l', 0o777, 0, 0, what) if what.startswith('/') else file(what)
    text = record_text(c.record, sha, c.failed)
    if text is not None:
        files[RECORD] = ('f', 0o600, 0, 0, hashlib.sha256(text).hexdigest())
    return files


def exits(said):
    """How an upgrade ended, from its console. Of the two disks one is the stick itself, whose confirmation never fits."""
    codes = [int(x) for x in re.findall(r'^UPGRADE-EXIT-(\d+)$', said, re.M)]
    if len(codes) != 2:
        raise RuntimeError(f'the console has {len(codes)} exits of the two upgrades')
    return NS(code=0 if 0 in codes else 1, again=re.search(r'^AGAIN-EXIT-0$', said, re.M) is not None and 'No upgrade needed: ' in said,
              said=said)


def to_plant(c, body, sha, manifest):
    """The files that put a case on a disk, for Disk.put: `body` has the programs, `manifest` is the disk's own text."""
    source = {**c.there, CLIENT: c.client, RECOVERY: c.recovery}
    files = {n: what[4] if what[0] == 'l' else (body[source[n]], what[1])
             for n, what in planted(c, sha).items() if n != RECORD}
    text = record_text(c.record, sha, c.failed)
    files[RECORD] = None if text is None else (text, 0o600)
    line = named_line(c.named, sha)
    text = re.sub(r'^client .*\n', '', manifest, flags=re.M)
    text = re.sub(r'^(source .*\n)', rf'\g<1>{line}\n', text, count=1, flags=re.M) if line else text
    for path in (CLIENT, RECOVERY):
        text, n = re.subn(rf'^((?:\S+ ){{5}})\S+( /?{re.escape(path)})$', rf'\g<1>{sha[c.shipped]}\g<2>', text, flags=re.M)
        if n != 1:
            raise RuntimeError(f'the manifest has {n} rows for {path}')
    files['etc/pax-install/manifest'] = (text.encode(), 0o644)
    return files


def shipped_in(manifest):
    rows = [x.split(None, 6) for x in manifest.splitlines()]
    out = {r[6].lstrip('/'): r[5] for r in rows if len(r) == 7 and r[6].lstrip('/') in (CLIENT, RECOVERY)}
    return {**out, **{'client': x for x in manifest.splitlines() if x.startswith('client ')}}


# --- the programs and the disk --------------------------------------------------------------------------------------------

def say(ok, name, codes='', more=''):
    global failed
    failed += not ok
    print(f'PASS {name}' if ok else f'FAIL {name}: {codes}', flush=True)
    if not ok and more:
        print('\n'.join('  | ' + x for x in more.replace(PASSWORD, '[removed]').splitlines()[-14:]), flush=True)
    return ok


def run(*argv, codes=(0,), seconds=1800, **kw):
    p = sp.run([str(a) for a in argv], stdin=sp.DEVNULL, capture_output=True, timeout=seconds, **kw)
    if codes is not None and p.returncode not in codes:
        raise RuntimeError(f'{argv[0]} exited {p.returncode}: {(p.stdout + p.stderr)[-900:].decode(errors="replace")}')
    return p


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pieces(path, at, end, most=1 << 22):
    """What a sparse file holds between two places: (place, data). Holes are left out."""
    with path.open('rb') as f:
        while at < end:
            try:
                at = os.lseek(f.fileno(), at, os.SEEK_DATA)
            except OSError:  # Nothing but a hole up to the end of the file.
                return
            over = min(end, os.lseek(f.fileno(), at, os.SEEK_HOLE))
            while at < over:
                f.seek(at)
                data = f.read(min(most, over - at))
                yield at, data
                at += len(data)


class Stopped(Exception):
    """A step of the preparation failed; its own row has said why."""


def lay(path, epochs):
    """Everything that became durable up to a point, written over the disk as it was before: the last write of a sector."""
    last = {sector: data for epoch in epochs for sector, data in epoch}
    with path.open('r+b') as f:
        for sector in sorted(last):
            f.seek(sector * 512)
            f.write(last[sector])


def first_of(n, reached):
    """The first of N points in order from which on `reached` holds; N when it never does."""
    low, high = 0, n
    while low < high:
        at = (low + high) // 2
        low, high = (low, at) if reached(at) else (at + 1, high)
    return low


def for_maintenance(menu):
    entry = re.search(rb'^/PAX .*\n(?:    .*\n)+', menu, re.M)[0].rstrip(b'\n')
    return b'timeout: 0\nserial: yes\n\n' + entry + b' pax.maintenance=pxg\n'


def step(name, act):
    """One step of a preparation. `act` returns what is wanted later and what it saw."""
    began = time.monotonic()
    try:
        got, saw = act()
    except (RuntimeError, OSError, ValueError, KeyError, sp.SubprocessError) as e:
        say(False, name, 'stopped', f'{type(e).__name__}: {e}')
        raise Stopped from e
    print(f'SEEN {name}: {saw} ({time.monotonic() - began:.0f} s)', flush=True)
    say(True, name)
    return got


def need(ok, why):
    if not ok:
        raise RuntimeError(why)


class Disk:
    """An installed disk's image: its root partition through debugfs, its boot partition through mtools."""

    def __init__(self, path):
        self.path = path
        with path.open('rb') as f:
            f.seek(512)
            f.seek(struct.unpack_from('<Q', f.read(92), 72)[0] * 512)
            esp, root = f.read(128), f.read(128)
        first, last = struct.unpack_from('<QQ', root, 32)
        self.span = first * 512, (last + 1) * 512
        self.esp = f'{path}@@{struct.unpack_from("<Q", esp, 32)[0] * 512}'
        self.root = f'{path}?offset={struct.unpack_from("<Q", root, 32)[0] * 512}'

    def copy(self, name):
        to = self.path.with_name(name + '.img')
        run('cp', '--sparse=always', self.path, to)
        return Disk(to)

    def settle(self):
        """Replay the journal of a machine that was cut, as its next start would. On a copy of the partition: after a
        replay e2fsck opens its file again, and then without the partition's place in the disk's image."""
        part, at = self.path.with_suffix('.root'), self.span[0]
        with part.open('wb') as to:
            to.truncate(self.span[1] - at)
            for here, data in pieces(self.path, *self.span):
                to.seek(here - at)
                to.write(data)
        run('e2fsck', '-fy', part, codes=(0, 1))
        with self.path.open('r+b') as disk:
            for here, data in pieces(part, 0, self.span[1] - at):
                disk.seek(at + here)
                if disk.read(len(data)) != data:
                    disk.seek(at + here)
                    disk.write(data)
        part.unlink()
        run('e2fsck', '-fn', self.root)
        return self

    def features(self):
        return re.search(r'^Filesystem features: *(.*)$', run('dumpe2fs', '-h', self.root).stdout.decode(errors='replace'), re.M)[1].split()

    def ask(self, line):
        return run('debugfs', '-R', line, self.root)

    def read(self, path):
        return self.ask(f'cat /{path}').stdout

    def names(self, path):
        """name -> (inode, mode with its type, uid, gid) of a directory; empty when it is not there."""
        rows = {}
        for x in self.ask(f'ls -p /{path}').stdout.decode(errors='replace').splitlines():
            f = x.split('/')
            if len(f) > 6 and f[1] != '0' and f[5] not in ('', '.', '..'):
                rows[f[5]] = (int(f[1]), int(f[2], 8), int(f[3]), int(f[4]))
        return rows

    def one(self, folder, name, row):
        _inode, mode, uid, gid = row
        kind = {0o10: 'f', 0o12: 'l', 0o4: 'd'}.get(mode >> 12, '?')
        what = ''
        if kind == 'f':
            what = digest(self.read(f'{folder}/{name}'))
        elif kind == 'l':
            m = re.search(r'Fast link dest: "(.*)"', self.ask(f'stat /{folder}/{name}').stdout.decode(errors='replace'))
            what = m[1] if m else '?'
        return kind, mode & 0o7777, uid, gid, what

    def tree(self, path):
        out = {}
        for n, row in self.names(path).items():
            out[f'{path}/{n}'] = one = self.one(path, n, row)
            if one[0] == 'd':
                out.update(self.tree(f'{path}/{n}'))
        return out

    def ships(self):
        return shipped_in(self.read('etc/pax-install/manifest').decode(errors='replace'))

    def menu(self):
        return run('mtype', '-i', self.esp, '::/boot/limine/limine.conf').stdout

    def look(self):
        files = {f'bin/{n}': self.one('bin', n, r) for n, r in self.names('bin').items() if n == 'pxg' or n.startswith('pxg.')}
        folder = RECOVERY.rpartition('/')[0]
        files.update({f'{folder}/{n}': self.one(folder, n, r) for n, r in self.names(folder).items()})
        files.update(self.tree(STATE))
        return NS(files=files, marks=set(self.names('etc/pax-install')), ships=self.ships(), menu=self.menu())

    def put(self, files, scratch):
        """Write files, links (a str) and removals (None) into the stopped root: path -> (data, mode) and so on."""
        scratch.mkdir(exist_ok=True)
        lines = []
        for n, (path, what) in enumerate(files.items()):
            folder, _, name = path.rpartition('/')
            if name in self.names(folder):
                lines.append(f'rm /{path}')
            if what is None:
                continue
            if isinstance(what, str):
                lines += [f'symlink /{path} {what}']
                continue
            data, mode = what
            source = data if isinstance(data, Path) else scratch / str(n)
            if source is not data:
                source.write_bytes(data)
            lines += [f'cd /{folder}', f'write {source} {name}', f'sif /{path} mode 0{0o100000 | mode:o}',
                      f'sif /{path} uid 0', f'sif /{path} gid 0']
        self.script(lines, scratch)
        shutil.rmtree(scratch)

    def script(self, lines, scratch):
        scratch.mkdir(exist_ok=True)
        (scratch / 'commands').write_text('\n'.join(lines) + '\n')
        p = run('debugfs', '-w', '-f', scratch / 'commands', self.root)
        wrong = [x for x in p.stderr.decode(errors='replace').splitlines()[1:] if x.strip()]
        if wrong:
            raise RuntimeError(f'debugfs: {wrong[:4]}')
        run('e2fsck', '-fn', self.root)

    def boot_text(self, text):
        f = self.path.with_suffix('.conf')
        f.write_bytes(text)
        run('mcopy', '-o', '-i', self.esp, f, '::/boot/limine/limine.conf')
        f.unlink()


# --- the machine ----------------------------------------------------------------------------------------------------------

class Guest:
    """One machine that ends where a restart would begin. Its console is COM1, on two FIFOs."""

    def __init__(self, k, name, disk, stick=None, blank=False, socket=None):
        self.k, self.name, self.d = k, name, k.work / f'm-{name}'
        shutil.rmtree(self.d, ignore_errors=True)
        self.d.mkdir()
        for f in ('com.in', 'com.out'):
            os.mkfifo(self.d / f, 0o600)
        self.r, self.w = os.open(self.d / 'com.out', os.O_RDWR | os.O_NONBLOCK), os.open(self.d / 'com.in', os.O_RDWR)
        self.raw = b''
        a = ['qemu-system-x86_64', '-machine', 'q35', '-cpu', 'max', '-accel', 'kvm', '-m', '6144', '-smp', '4', '-display', 'none',
             '-monitor', 'none', '-nic', 'none', '-no-reboot', '-serial', f'pipe:{self.d}/com', '-device', 'ahci,id=a']
        if stick:
            a += ['-drive', f'file={stick},if=none,id=s,format=raw', '-device', 'ide-hd,bus=a.0,drive=s,serial=PAXSTICK,bootindex=0']
        where = f'nbd+unix:///?socket={socket}' if socket else disk.path if isinstance(disk, Disk) else disk
        a += ['-drive', f'file={where},if=none,id=d,format=raw', '-device',
              f'virtio-blk-pci,drive=d,serial={SERIAL}' if blank else
              f'ide-hd,bus=a.1,drive=d,model={MODEL},serial={SERIAL}' + ('' if stick else ',bootindex=0')]
        self.q = sp.Popen(a, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=(k.logs / f'{name}.qemu.log').open('wb'))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.cut()

    def text(self):
        return re.sub(r'\x1b\[[0-9;?=<>]*[A-Za-z]', '', self.raw.decode('latin-1')).replace('\r', '')

    def pump(self):
        while select.select([self.r], [], [], 0.02)[0]:
            try:
                self.raw += os.read(self.r, 65536)
            except BlockingIOError:
                break

    def wait(self, pattern, seconds, start=0):
        """The first match after `start`; None after `seconds`, or once the machine has ended without it."""
        end = time.monotonic() + seconds
        while True:
            over = time.monotonic() > end or self.q.poll() is not None
            self.pump()
            m = re.compile(pattern, re.M).search(self.text(), start)
            if m or over:
                return m

    def need(self, pattern, seconds, start=0):
        if self.wait(pattern, seconds, start) is None:
            raise RuntimeError(f'{self.name}: no {pattern!r}: {self.text()[-900:].replace(PASSWORD, "[removed]")}')

    def end(self, seconds):
        """Wait until the machine ends by itself."""
        self.wait(r'(?!)', seconds)
        if self.q.poll() is None:
            raise RuntimeError(f'{self.name}: still running: {self.text()[-600:]}')

    def line(self, text):
        time.sleep(0.3)
        for b in text.encode() + b'\r':
            os.write(self.w, bytes([b]))
            time.sleep(0.01)

    def cut(self):
        """The power goes."""
        if self.w is None:
            return
        self.q.kill()
        self.q.wait()
        self.pump()
        os.close(self.r)
        os.close(self.w)
        self.w = None
        (self.k.logs / f'{self.name}.serial.log').write_bytes(self.raw.replace(PASSWORD.encode(), b'[removed]'))
        shutil.rmtree(self.d)

    def shell(self):
        """Root's own shell on an installed system."""
        self.need('pax login: ', 240)
        self.line('root')
        self.need('[Pp]assword: ', 60)
        at = len(self.text())
        self.line(PASSWORD)
        # Nothing is typed before the prompt is there: what comes early is read in part only. The command has no quotes, so that
        # none can stay open, and its own echo never looks like its answer.
        self.need(PROMPT, 180, at)
        for _ in range(5):
            at = len(self.text())
            self.line('echo READY-$?')
            if self.wait(r'^READY-\d+$', 20, at):
                return
        raise RuntimeError(f'{self.name}: no shell: {self.text()[-600:].replace(PASSWORD, "[removed]")}')

    def maintenance(self):
        self.need('Maintenance root password: ', 240)
        self.line(PASSWORD)
        self.need('^Package maintenance> ', 90)

    def pxg(self, line, seconds=300):
        """A command at the maintenance prompt: its exit and what it said."""
        at = len(self.text())
        self.line(line)
        self.need(r'^pxg exit -?\d+\n[\s\S]*?^Package maintenance> ', seconds, at)
        said = self.text()[at:]
        return int(re.search(r'^pxg exit (-?\d+)$', said, re.M)[1]), said


def hashed(password):
    """crypt(5)'s $7$ form at N = 2^14, r = 8, p = 1."""
    letters = './0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
    salt = ''.join(secrets.choice(letters) for _ in range(22))
    raw, out = hashlib.scrypt(password.encode(), salt=salt.encode(), n=2 ** 14, r=8, p=1, dklen=32), ''
    for i in range(0, 32, 3):
        value = int.from_bytes(raw[i:i + 3], 'little')
        out += ''.join(letters[value >> 6 * k & 63] for k in range(len(raw[i:i + 3]) + 1))
    return f'$7$C6..../....{salt}${out}'


INSTALL = """printf 'model= serial={serial}\\n' > /tmp/targets
/bin/pax-install --dry-run {common} > /tmp/plan
tok=
while IFS= read -r line; do
    case $line in
        "confirmation "*) tok=${{line#confirmation }} ;;
    esac
done < /tmp/plan
/bin/pax-install --install {common} --confirm "$tok"
echo INSTALL-EXIT-$?
/bin/poweroff
"""
UPGRADE = """printf 'model={model} serial={serial}\\n' > /tmp/targets
for d in sda sdb; do
    /bin/pax-install --upgrade --allow-list /tmp/targets --seed s1 --confirm "UPGRADE /dev/$d {model} {serial} s1" < /dev/null
    rc=$?
    echo
    echo UPGRADE-EXIT-$rc
done
/bin/pax-install --upgrade --allow-list /tmp/targets --seed s1 --confirm none < /dev/null
rc=$?
echo
echo AGAIN-EXIT-$rc
/bin/poweroff
"""


class Bench:
    """What every row needs: the stick's archive, the programs, and the machines' logs."""

    def __init__(self, o):
        self.o, self.work, self.logs = o, o.work, o.work / 'logs'
        self.logs.mkdir(parents=True)
        self.composer = SourceFileLoader('composer', str(REPO / 'tools/distribution-root')).load_module()
        run('mcopy', '-n', '-i', f'{o.stick}@@2097152', '::/boot/initramfs.cpio', self.work / 'image.cpio')
        self.image = self.composer.read_cpio((self.work / 'image.cpio').read_bytes())
        (self.work / 'image.cpio').unlink()
        self.over = None
        if o.over:
            run('mcopy', '-n', '-i', f'{o.over}@@2097152', '::/boot/initramfs.cpio', self.work / 'over.cpio')
            self.over = self.composer.read_cpio((self.work / 'over.cpio').read_bytes())
            (self.work / 'over.cpio').unlink()
            o.client = self.work / 'over-client'
            o.client.write_bytes(self.over[CLIENT][3])
            o.client.chmod(0o755)
        brought = o.client.read_bytes()
        said = run(o.client, 'version').stdout.decode().split()
        self.release = said[1]
        # Four bytes more or less at a program's end change what it is and not what it does.
        self.body = {'image': brought, 'had': brought + b'had\n', 'trial': brought + b'try\n', 'hand': brought + b'own\n',
                     'broken': b'no program\n' * 512}
        self.sha = {**{n: digest(b) for n, b in self.body.items()}, 'release': self.release}
        self.programs = {f'bin/{p.name}': p.read_bytes() for p in o.bin.iterdir()
                         if p.name in ('pax-install', 'pax-upgrade', 'paxgpt', 'paxfat', 'paxext2',
                                      'pax-finish', 'pax-finish-paxfat')} if o.bin else {}
        print(f'CLIENT the image brings {self.release} {self.sha["image"]}', flush=True)

    def rows(self, own=False, newer=False, over=False):
        """The archive's files: with this tree's programs and --client's client, or STICK's `own`. `newer` has another
        kernel and a release one second later. `over` is --over's image as it is, where one was given."""
        if over and self.over:
            return dict(self.over)
        rows, newer = dict(self.image), newer or over
        if not own:
            for n, data in {**self.programs, CLIENT: self.body['image'], RECOVERY: self.body['image']}.items():
                rows[n] = (0o100755, 0, 0, data)
        if newer:
            kernel = rows['boot/pax'][3] + bytes(4096)
            rows['boot/pax'] = (*rows['boot/pax'][:3], kernel)
            text = rows['etc/pax-release'][3].decode()
            text = re.sub(r'^kernel .*$', f'kernel {"e" * 40} {digest(kernel)}', text, flags=re.M)
            text = re.sub(r'^(source-date-epoch )(\d+)', lambda m: f'{m[1]}{int(m[2]) + 1}', text, flags=re.M)
            rows['etc/pax-release'] = (*rows['etc/pax-release'][:3], text.encode())
        return rows

    def archive(self, rows, out, script=None):
        rows = dict(rows)
        if script:
            rows['pair-run'], rows['etc/pax-run'] = (0o100644, 0, 0, script.encode()), (0o100644, 0, 0, b'/bin/sh /pair-run\n')
        listed = 'etc/pax-files.sha256'
        rows[listed] = (*rows[listed][:3], ''.join(f'{digest(d)}  {n}\n' for n, (m, _u, _g, d) in sorted(rows.items())
                        if m & 0o170000 != 0o040000 and n not in (listed, 'pair-run', 'etc/pax-run')).encode())
        self.composer.write_cpio(rows, out)
        return out

    def stick(self, name, script, upgrade, **kw):
        out, at = self.work / f'{name}.stick', '@@2097152'
        archive = self.archive(self.rows(**kw), self.work / 'initramfs.cpio', script)
        run('cp', '--sparse=always', self.o.over if kw.get('over') and self.over else self.o.stick, out)
        out.chmod(0o600)
        run('mdel', '-i', f'{out}{at}', '::/boot/initramfs.cpio')
        run('mcopy', '-n', '-i', f'{out}{at}', archive, '::/boot/initramfs.cpio')
        archive.unlink()
        for path, text in (('/pax/install-targets', f'model={MODEL} serial={SERIAL}\n'), ('/boot/limine/limine.conf',
                           'timeout: 0\nserial: yes\n\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
                           '    module_path: boot():/boot/initramfs.cpio\n' + ('    module_path: boot():/pax/install-targets\n'
                           '    cmdline: quiet pax.upgrade\n' if upgrade else '    cmdline: quiet\n'))):
            (self.work / 'text').write_text(text)
            run('mcopy', '-o', '-i', f'{out}{at}', self.work / 'text', f'::{path}')
        return out

    def installed(self, name, kind='ext3', **kw):
        """A fresh install by the stick, with root's password set and a signed repository on it."""
        more = ' --ext4-preview' if kind == 'ext4' else ''
        s = self.stick(name, INSTALL.format(serial=SERIAL, common='--target vda --seed pair --user pax --games no --allow-list '
                                            '/tmp/targets' + more), False, **kw)
        path = self.work / f'{name}.img'
        with path.open('wb') as f:
            f.truncate(4 << 30)
        with Guest(self, f'{name}-install', path, s, blank=True) as g:
            g.need(r'^INSTALL-EXIT-0$', 1200)
            g.end(90)
        s.unlink()
        d = Disk(path)
        shadow = [x.split(':') for x in d.read('etc/shadow').decode().splitlines()]
        text = ''.join(':'.join([r[0], hashed(PASSWORD), *r[2:]] if r[0] == 'root' else r) + '\n' for r in shadow)
        d.put({'etc/shadow': (text.encode(), 0o600)}, self.work / 'put')
        lines, repo = ['mkdir /px-repo'], self.repo
        for p in sorted(repo.rglob('*')):
            to = '/px-repo/' + p.relative_to(repo).as_posix()
            folder, _, base = to.rpartition('/')
            lines += [f'mkdir {to}'] if p.is_dir() else [f'cd {folder}', f'write {p} {base}', f'sif {to} mode 0100644']
            lines += [f'sif {to} uid 0', f'sif {to} gid 0']
        d.script(lines, self.work / 'put')
        shutil.rmtree(self.work / 'put')
        return d

    def upgrade(self, name, disk, stick):
        """The stick's upgrade entry, twice: the first run's exit, whether the second had nothing to do, and the console."""
        with Guest(self, name, disk, stick) as g:
            g.need(r'^AGAIN-EXIT-\d+$', 1200)
            g.end(90)
            said = g.text()
        return exits(said)

    def maintain(self, name, disk, session):
        """A maintenance start of the installed system, whatever its menu; its power is cut when `session` returns. The
        menu is put back afterwards."""
        menu = disk.menu()
        disk.boot_text(for_maintenance(menu))
        with Guest(self, name, disk) as g:
            g.maintenance()
            answer = session(g)
        disk.boot_text(menu)
        return answer

    def points(self, name, disk, session):
        """The same with a disk that tells when it was durable: a function that makes the disk as a cut right after point N
        leaves it, and how many points there are."""
        menu = disk.menu()
        disk.boot_text(for_maintenance(menu))
        first, socket = disk.copy(name + '-first'), self.work / 'disk.nbd'
        flushed = runpy.run_path(str(REPO / 'tests/mpx6-install.d/flushdisk.py'))['FlushDisk'](disk.path, socket)
        flushed.start()
        with Guest(self, name, disk, socket=socket) as g:
            g.maintenance()
            session(g)
        flushed.join(60)
        need(not flushed.is_alive() and not flushed.error, f'the disk that keeps its points: {flushed.error or "did not end"}')

        def cut(n, to):
            d = first.copy(to)
            lay(d.path, flushed.epochs[:n + 1])
            d.boot_text(menu)
            return d
        return cut, len(flushed.epochs), first

    def switched(self, name, disk, stick):
        """The stick's upgrade on a disk that tells when it was durable. `cut(N, name)` is the disk as a cut right after point
        N leaves it; `decided` is the first point whose boot configuration runs the finisher, `back` the first after it
        that has the installed system's again."""
        first, socket = disk.copy(name + '-first'), self.work / 'disk.nbd'
        flushed = runpy.run_path(str(REPO / 'tests/mpx6-install.d/flushdisk.py'))['FlushDisk'](disk.path, socket)
        flushed.start()
        with Guest(self, name, disk, stick, socket=socket) as g:
            g.need(r'^AGAIN-EXIT-\d+$', 1200)
            g.end(90)
            said = g.text()
        flushed.join(60)
        need(not flushed.is_alive() and not flushed.error, f'the disk that keeps its points: {flushed.error or "did not end"}')
        need(exits(said).code == 0, f'the upgrade failed: {said[-900:]}')
        points, walk, decided, back = flushed.epochs, first.copy(name + '-walk'), None, None
        for i, epoch in enumerate(points):
            lay(walk.path, [epoch])
            if not any(sector * 512 < walk.span[0] for sector, _ in epoch):
                continue
            menu = run('mtype', '-i', walk.esp, '::/boot/limine/limine.conf', codes=None).stdout
            if decided is None and b'finish.cpio' in menu:
                decided = i
            elif decided is not None and back is None and menu and b'finish.cpio' not in menu:
                back = i
        walk.path.unlink()
        need(decided and back, f'of {len(points)} points {decided} decides and {back} is the end')

        def cut(n, to):
            d = first.copy(to)
            lay(d.path, points[:n + 1])
            return d
        return NS(cut=cut, decided=decided, back=back, points=len(points), said=said, first=first)

    def power_on(self, name, disk):
        """The machine after a cut: whether it had an upgrade to finish first, and what it said until it had started."""
        with Guest(self, name + '-power-on', disk) as g:
            seen = g.wait(r'pax login: |^The upgrade is finished\. Starting the new system\.$', 600)
            need(seen, f'{name}: neither a login nor the end of the upgrade: {g.text()[-900:]}')
            finished = seen[0].startswith('The upgrade')
            if finished:
                g.end(60)
            said = g.text()
        return finished, said + self.start(name, disk)

    def start(self, name, disk):
        """An ordinary start to a login and an ordered end: what it said."""
        with Guest(self, name, disk) as g:
            g.shell()
            g.line('poweroff')
            g.end(120)
            return g.text()

    def repository(self, client):
        """Three signed packages, made with the client that will install them: `one`, `two` and the large `many`. Not as
        root, for whom the client signs nothing."""
        w = self.work / 'packages'
        w.mkdir()
        user = dict(user=1000, group=1000, extra_groups=[]) if os.geteuid() == 0 else {}
        repo, keys = w / 'repo', w / 'keys'

        def pxg(*argv):
            if user:
                run('chown', '-R', '1000:1000', w)
            return run(client, *argv, **user)
        pxg('repo', 'keygen', '--keys', keys)
        pxg('repo', 'init', '--repo', repo.as_uri(), '--keys', keys)
        listed = []
        for name, count in (('one', 3), ('two', 3), ('many', MANY)):
            files = [f'usr/share/{name}/f{n:04}' for n in range(count)]
            for f in files:
                (w / name / f).parent.mkdir(parents=True, exist_ok=True)
                (w / name / f).write_text(f'{f}\n' * 20)
            info = w / f'{name}.buildinfo'
            info.write_text(f'buildinfo {{ test_only: true, name: "{name}", version: "1-1" }}\n')
            template = w / f'{name}.template'
            template.write_text(
                f'manifest {{ schema: 1, features: [], name: "{name}", version: "1-1", arch: "x86_64", slot: "default", '
                f'license: "GPL-3.0-or-later", sources: [source {{ name: "t", sha256: "{"0" * 64}", length: 0 }}], '
                f'buildinfo: "{digest(info.read_bytes())}", installed_bytes: 0, installed_inodes: 0, requires: [], optional: [], '
                'provides: [], conflicts: [], replaces: [], files: [], configs: [], actions: [] }\n')
            out = w / 'out'
            out.mkdir(exist_ok=True)
            pxg('pack', w / name, template, out, '--epoch', '100')
            listed += ['--manifest', out / f'{name}-1-1.manifest', '--buildinfo', info]
        pxg('repo', 'publish', '--repo', repo.as_uri(), '--keys', keys, '--version', '1', *listed)
        if list(repo.rglob('*.key')):
            raise RuntimeError('a private key in the repository')
        self.repo = repo

    INIT = 'init --repo file:///px-repo --pinned-root /px-repo/metadata/1.root.json --arch x86_64 --slot default'

    def packages(self, g):
        for line, answer in ((self.INIT, 'init ok'), ('install one', 'install ok generation=1')):
            code, said = g.pxg(line)
            if code or answer not in said:
                raise RuntimeError(f'{line}: exit {code}: {said[-600:]}')


# --- the rows -------------------------------------------------------------------------------------------------------------

def attempt(name, row, *args):
    """A row that cannot be finished is red under its own name, and the others still run."""
    try:
        row(name, *args)
    except (RuntimeError, OSError, ValueError, sp.SubprocessError) as e:
        say(False, name, 'stopped', str(e))


def copies(disk):
    """Both copies of the client, the manifest's rows for them and the names in /etc/pax-install, in short."""
    now = disk.look()
    two = [now.files[n] for n in (CLIENT, RECOVERY)]
    return f'copies {two[0][4][:8]} {two[1][4][:8]} mode {two[0][1]:o} {two[1][1]:o}, manifest {now.ships}, there {sorted(now.marks)}'


def prepare_one(k, p='ONE'):
    def installed():
        d = k.installed('one')
        return d, copies(d)

    def never():
        k.start('one-never', base)
        d = base.copy('never')
        need(not any(n.startswith(STATE) for n in d.look().files), 'a start without packages made package state')
        return d, 'a start reaches a login and makes no package state'

    def packages():
        k.maintain('one-packages', base, k.packages)
        k.start('one-first', base)
        there = base.look().files
        need(f'{STATE}/current' in there, 'no package state')
        need(RECORD not in there, f'an ordinary start made a record: {base.read(RECORD)!r}')
        return None, f'{sum(n.startswith(STATE) for n in there)} names of package state, no record; {base.read(STATE + "/current").decode()[:60]!r}'

    def marks():
        """What an upgrade by an earlier image, cut while it wrote, left in /etc/pax-install: this image's own records, from
        the last point before it decides."""
        whole = base.copy('half')
        whole.put({'etc/motd': None}, k.work / 'put')
        at = k.switched('one-half', whole, stick)
        half = at.cut(at.decided - 1, 'half-cut').settle()
        for d in (whole, at.first):
            d.path.unlink()
        out = {f'etc/pax-install/{n}': (half.read(f'etc/pax-install/{n}'), 0o644) for n in ('upgrading', 'previous')}
        half.path.unlink()
        need(all(data for data, _ in out.values()), 'the cut upgrade left no record')
        return out, f'{at.points} durable points, {at.decided} decides, {at.back} is the end; ' + ', '.join(f'{n} {len(data)} bytes' for n, (data, _) in out.items())

    step(p + '-prep-packages-made', lambda: (k.repository(k.o.client), f'{sum(f.is_file() for f in k.repo.rglob("*"))} files'))
    base = step(p + '-prep-installed', installed)
    need_line = named_line(('same', 'image'), k.sha)
    step(p + '-prep-named', lambda: (need(base.ships().get('client') == need_line, f'{base.ships()}'), base.ships()['client']))
    never = step(p + '-prep-never', never)
    step(p + '-prep-packages', packages)
    stick = step(p + '-prep-stick', lambda: (k.stick('one-up', UPGRADE.format(model=MODEL, serial=SERIAL), True), 'made'))
    marks = step(p + '-prep-cut', marks)
    return base, never, stick, marks


def one(k, only=None, p='ONE'):
    base, never, stick, marks = prepare_one(k, p)

    def plant(c, name):
        d = (never if c.never else base).copy(name)
        files = to_plant(c, k.body, k.sha, d.read('etc/pax-install/manifest').decode())
        d.put({**files, **(marks if c.cut else {})}, k.work / 'put')
        before = d.look()
        got = {n: r for n, r in before.files.items() if n in files or n == RECORD}
        if got != planted(c, k.sha):
            raise RuntimeError(f'planted {planted(c, k.sha)}, found {got}')
        return d, before

    def row(name, c):
        d, before = plant(c, name)
        try:
            after = k.upgrade(name, d, stick)
            after.__dict__.update(d.look().__dict__)
            codes = judge(c, k.sha, before, after)
            told = '\n'.join(x for x in after.said.splitlines() if re.search(r'pxg|client|refused|EXIT|needed|complete', x))
            say(not codes, name, ' '.join(codes), told)
            if not codes and name in ('ONE-never', 'ONE-shipped', 'ONE-newer', 'ONE-damaged-newer', 'ONE-hand'):
                attempt(name + '-start', started, d, c)
        finally:
            d.path.unlink()

    def started(name, d, c):
        """The first start after the upgrade: the client brings a record that is there up to date, and makes none."""
        said = k.start(name, d)
        files = d.look().files
        want = record_text(('same', 'image'), k.sha) if c.record else None
        codes = [] if files.get(RECORD) == (('f', 0o600, 0, 0, digest(want)) if want else None) else ['record']
        codes += ['state-made'] if c.never and any(n.startswith(STATE) for n in files) else []
        codes += ['blocked'] if 'Recovery blocked' in said else []
        say(not codes, name, ' '.join(codes), said)

    def cut(name):
        """The power goes right before the upgrade decides, and right after. Both copies are old then, or both new."""
        c = CASES['ONE-newer']
        d, before = plant(c, name)
        at = k.switched(name, d, stick)
        for what, n in (('prepared', at.decided - 1), ('decided', at.decided)):
            x = at.cut(n, f'{name}-{what}')
            finished, said = k.power_on(f'{name}-{what}', x)
            now = x.look()
            pair = [now.files[p][4] for p in (CLIENT, RECOVERY)]
            codes = [] if finished == (what == 'decided') else ['finisher']
            codes += [] if pair == [k.sha['image' if finished else 'had']] * 2 else ['pair']
            codes += [] if now.menu == before.menu else ['menu']
            codes += [] if not finished or not now.marks & {'upgrading', 'previous', 'switch'} else ['open']
            say(not codes, f'{name}-{what}', ' '.join(codes), said)
            x.path.unlink()
        for x in (d, at.first):
            x.path.unlink()

    for name in only or CASES:
        attempt(name, row, CASES[name])
    if not only:
        attempt('ONE-cut', cut)
    stick.unlink()
    base.path.unlink()
    never.path.unlink()


def work_of(disk):
    """How far an install of `many` over generation 1 has come on a disk whose power was cut."""
    d = disk.copy('looked-at').settle()
    try:
        at = re.search(rb'generation: (\d+)', d.read(f'{STATE}/current'))
        if at and at[1] == b'2':
            return 'committed' if 't2' in d.names(f'{STATE}/transactions') else 'finished'
        return 'waiting' if 'intent' in d.names(f'{STATE}/transactions/t2') else 'early'
    finally:
        d.path.unlink()


def ext4(k):
    def first():
        said = k.start('ext4-6.13', base)
        seen, kind = base.look(), base.features()
        need('extent' in kind or 'extents' in kind, f'the root is no ext4: {kind}')
        need(not any(n.startswith(STATE) for n in seen.files), f'package state on a machine without packages: {sorted(seen.files)}')
        need('pax login: ' in said, 'no login')
        return seen, f'6.13 starts to a login on ext4; {copies(base)}; no package state'

    def installed():
        d = k.installed('ext4', 'ext4', own=True)
        return d, copies(d)

    step('EXT4-prep-client', lambda: (client_613(k), '0.4.0 on the image'))
    step('EXT4-prep-packages-made', lambda: (k.repository(k.o.client), 'made'))
    base = step('EXT4-prep-installed', installed)
    old = step('EXT4-prep-first', first)
    stick = step('EXT4-prep-stick', lambda: (k.stick('ext4-up', UPGRADE.format(model=MODEL, serial=SERIAL), True, over=True), 'made'))
    kernel = digest(k.rows(over=True)['boot/pax'][3])

    def on_esp(d):
        return digest(run('mtype', '-i', d.esp, '::/boot/pax').stdout)

    def clean(d):
        """Whether the file system is whole, asked without repairing it."""
        p = run('e2fsck', '-fn', d.root, codes=None)
        return ([], '') if p.returncode == 0 else (['fsck'], f'\ne2fsck {p.returncode}: ' + p.stdout.decode(errors='replace')[-700:])

    def ended(name, d):
        """The upgrade to its end, and the first start after it. No e2fsck before: PAX replays its own journal."""
        after = k.upgrade(name, d, stick)
        codes, why = clean(d)
        after.__dict__.update(d.look().__dict__)
        codes += judge(case('both', 'had', 'had'), k.sha, old, after)
        codes += [] if on_esp(d) == kernel else ['kernel']
        said = k.start(name + '-start', d)
        codes += [c for c in clean(d)[0] if c not in codes]
        codes += ['blocked'] if 'Recovery blocked' in said else []
        # A start without packages makes no package state, and so no record either.
        codes += ['state-made'] if any(n.startswith(STATE) for n in d.look().files) else []
        return codes, after.said + said + why

    def whole(name):
        d = base.copy(name)
        codes, said = ended(name, d)
        say(not codes, name, ' '.join(codes), said)
        k.maintain(name + '-packages', d, k.packages)
        said, files = k.start(name + '-after', d), d.look().files
        codes = [] if f'{STATE}/current' in files and len(d.names('usr/share/one')) == 3 else ['packages']
        codes += ['record'] if RECORD in files else []
        codes += ['blocked'] if 'Recovery blocked' in said else []
        say(not codes, name + '-packages', ' '.join(codes), said)
        d.path.unlink()

    def cuts():
        d = base.copy('ext4-points')
        at = k.switched('ext4-points', d, stick)
        d.path.unlink()
        return at, f'{at.points} durable points, {at.decided} decides, {at.back} is the end'

    def cut(name, n):
        d = at.cut(n, name)
        other = d.copy(name + '-as-left')
        finished, said = k.power_on(name + '-as-left', other)
        codes, why = clean(other)
        now = other.look()
        codes += ['blocked'] if 'Recovery blocked' in said else []
        codes += [] if finished == (n >= at.decided) else ['finisher']
        # Whole or not at all: both copies and the kernel are the old image's or the new one's.
        pair = [now.files[p][4] for p in (RECOVERY, CLIENT)]
        codes += [] if pair == ([k.sha['image']] * 2 if finished else [old.files[p][4] for p in (RECOVERY, CLIENT)]) else ['pair']
        codes += [] if (on_esp(other) == kernel) == finished else ['kernel']
        codes += ['open'] if finished and now.marks & {'upgrading', 'previous', 'switch'} else []
        say(not codes, name + '-as-left', ' '.join(codes), said + why)
        other.path.unlink()
        codes, said = ended(name + '-again', d)
        say(not codes, name, ' '.join(codes), said)
        d.path.unlink()

    attempt('EXT4-whole', whole)
    at = step('EXT4-prep-cuts', cuts)
    for what, n in (('prepared', at.decided - 1), ('decided', at.decided), ('half', (at.decided + at.back) // 2), ('last', at.back - 1)):
        attempt(f'EXT4-cut-{what}', cut, n)
    at.first.path.unlink()
    stick.unlink()
    base.path.unlink()


def client_613(k):
    """The client of the 6.13 image, as a file."""
    own = k.work / 'own-client'
    own.write_bytes(k.image[CLIENT][3])
    own.chmod(0o755)
    said = run(own, 'version').stdout.split()[1].decode()
    need(k.image[RECOVERY][3] == own.read_bytes() and said == '0.4.0', f'STICK is not the 6.13 image: client {said}')
    need(k.body['image'] != own.read_bytes(), 'the image that upgrades has the client that the 6.13 image has')
    return own


def prepare_613(k, p='ONE-613'):
    def client():
        own = client_613(k)
        return own, f'0.4.0, {own.stat().st_size} bytes, {digest(own.read_bytes())[:8]}, both copies'

    def installed():
        d = k.installed('from-613', own=True)
        return d, copies(d)

    def packages():
        k.maintain('613-packages', base, k.packages)
        dirty = 'needs_recovery' in base.features()
        base.settle()
        there = base.look().files
        need(f'{STATE}/current' in there, 'no package state after the replay')
        need(RECORD not in there, '0.4.0 has a client record')
        return None, f'journal to replay: {dirty}; {base.read(STATE + "/current").decode()[:60]!r}, usr/share/one {len(base.names("usr/share/one"))} files, no record'

    own = step(p + '-prep-client', client)
    step(p + '-prep-packages-made', lambda: (k.repository(own), f'{sum(f.is_file() for f in k.repo.rglob("*"))} files'))
    base = step(p + '-prep-installed', installed)
    step(p + '-prep-packages', packages)
    stick = step(p + '-prep-stick', lambda: (k.stick('613-up', UPGRADE.format(model=MODEL, serial=SERIAL), True), 'made'))
    return own, base, stick


def from_613(k, setup=False, committed=False):
    own, base, stick = prepare_613(k, 'SETUP-613' if setup else 'ONE-613')
    plain = case('both', 'image', 'image')

    def through(name, d, unchanged=('usr/share/one',)):
        """The upgrade of a system at rest, judged as every other; the packages' own files too."""
        before, owned = d.look(), {p: d.tree(p) for p in unchanged}
        after = k.upgrade(name, d, stick)
        after.__dict__.update(d.look().__dict__)
        codes = judge(plain, k.sha, before, after)
        codes += [] if owned == {p: d.tree(p) for p in unchanged} and all(owned.values()) else ['package-files']
        return codes, after.said

    def healthy(name, d, *more):
        """An ordinary start reaches a login; then the client that is there now finds the state whole and works on."""
        said = k.start(name + '-login', d)
        codes = ['blocked'] if 'Recovery blocked' in said else []

        def session(g):
            out = []
            for line, answer in (('verify', 'verify ok'), *more):
                code, text = g.pxg(line)
                if code or answer not in text:
                    out.append((line.split()[0], text))
            return out
        wrong = k.maintain(name + '-after', d, session)
        return codes + [w for w, _ in wrong], said + ''.join(t for _, t in wrong)

    def state(name):
        d = base.copy(name)
        codes, said = through(name, d)
        say(not codes, name, ' '.join(codes), said)
        if not setup:
            codes, said = healthy(name, d, ('install two', 'install ok generation=2'))
            say(not codes, name + '-works', ' '.join(codes), said)
        d.path.unlink()

    def cuts():
        """0.4.0 installs `many`. The disk as a cut leaves it right after the commit is durable, and the point before that."""
        def session(g):
            code, said = g.pxg('install many', 1200)
            need(not code and 'install ok generation=2' in said, said[-600:])
        d = base.copy('613-points')
        cut, n, first = k.points('613-points', d, session)
        d.path.unlink()
        stages = {}

        def stage(at):
            if at not in stages:
                x = cut(at, '613-at')
                stages[at] = work_of(x)
                x.path.unlink()
            return stages[at]
        at = first_of(n, lambda i: stage(i) in ('committed', 'finished'))
        need(0 < at < n, f'the commit is at none of the {n} points: {stages}')
        until = at
        while until < n and until < at + 12 and stage(until) == 'committed':
            until += 1
        seen = f'{n} durable points; before {at} {stage(at - 1)}, from {at} {stage(at)}, at {min(until, n - 1)} {stage(min(until, n - 1))}'
        found = {stage(i): cut(i, f'613-{what}') for what, i in (('before', at - 1), ('after', at))}
        first.path.unlink()
        return found, seen

    def refused(name, d):
        x = d.copy(name)
        before = d.copy('before').settle()
        seen = before.look()
        before.path.unlink()
        after = k.upgrade(name, x, stick)
        x.settle()
        after.__dict__.update(x.look().__dict__)
        codes = judge(case('refused', None, None, words=[ONCE]), k.sha, seen, after)
        say(not codes, name, ' '.join(codes), after.said)
        x.path.unlink()

    def waiting(name, d):
        said = k.start(name, d)
        codes = [] if not d.names('usr/share/many') and 'Recovery blocked' not in said else ['not-undone']
        more, text = through(name + '-upgrade', d)
        say(not codes + more, name, ' '.join(codes + more), said + text)

    def forwards(name, d, client):
        d.settle()
        if client:
            d.put({n: (k.body['image'], 0o755) for n in (CLIENT, RECOVERY)}, k.work / 'put')
        codes, said = healthy(name, d)
        codes += [] if len(d.settle().names('usr/share/many')) == MANY else ['not-all-files']
        codes += [] if not d.names(f'{STATE}/transactions') else ['left-over']
        say(not codes, name, ' '.join(codes), said)

    def back(name):
        """6.13's own stick on a system of this image: its reader takes no line that it does not know, so it refuses."""
        d = k.installed('from-new')
        before = d.look()
        old = k.stick('613-own', UPGRADE.format(model=MODEL, serial=SERIAL), True, own=True)
        after = k.upgrade(name, d, old)
        old.unlink()
        after.__dict__.update(d.look().__dict__)
        codes = judge(case('refused', None, None, words=CASES['ONE-named-damaged'].words), k.sha, before, after)
        codes += [] if before.ships.get('client') else ['named']
        say(not codes, name, ' '.join(codes), after.said)
        said = k.start(name + '-start', d)
        say('Recovery blocked' not in said, name + '-start', 'blocked', said)
        d.path.unlink()

    if setup:
        step('SETUP-613-cut', cuts)
        attempt('SETUP-613-state', state)
        return
    if not committed:
        attempt('ONE-613-state', state)
        attempt('ONE-613-back', back)
    found = step('ONE-613-prep-cuts', cuts)
    for at in ('committed',) if committed else ('waiting', 'committed'):
        say(at in found, f'ONE-613-cut-{at}', 'never-hit')
    if 'waiting' in found and not committed:
        attempt('ONE-613-waiting', refused, found['waiting'])
        attempt('ONE-613-waiting-then', waiting, found['waiting'])
    if 'committed' in found:
        attempt('ONE-613-committed', refused, found['committed'])
        attempt('ONE-613-committed-new', forwards, found['committed'].copy('other'), True)
        attempt('ONE-613-committed-old', forwards, found['committed'], False)
    for f in (*k.work.glob('*.img'), stick):
        f.unlink()


def received_at(home):
    """Where pax-upgrade looks for what root received, as Disk.put names it. An installed root's home is `/`."""
    return os.path.normpath(f'/{home}/.pax-upgrade').lstrip('/')


def staged(k):
    k.repository(k.o.client)
    d = k.installed('staged')
    archive = k.archive(k.rows(newer=True), k.work / 'newer.cpio')
    kernel = k.rows(newer=True)['boot/pax'][3]
    home = next(x.split(':')[5] for x in d.read('etc/passwd').decode().splitlines() if x.startswith('root:'))
    h = hashlib.sha256()
    with archive.open('rb') as f:
        for piece in iter(lambda: f.read(1 << 20), b''):
            h.update(piece)
    at = received_at(home)
    d.script([f'mkdir /{at}', f'sif /{at} mode 040700'], k.work / 'put')
    d.put({f'{at}/received': (archive, 0o600),
           f'{at}/received.sha256': (f'{h.hexdigest()} {archive.stat().st_size}\n'.encode(), 0o600)}, k.work / 'put')
    archive.unlink()
    before = d.menu()

    def row(name):
        with Guest(k, 'staged-arm', d) as g:
            g.shell()
            at = len(g.text())
            g.line('pax-upgrade arm --reboot')
            g.need(r'^pax-upgrade: armed: ', 300, at)
            g.end(120)
        with Guest(k, 'staged-apply', d) as g:
            g.need(r'^pax-upgrade apply: upgraded to e{40}', 1500)
            g.end(120)
        said = k.start('staged-first', d)
        codes = [] if 'pax-upgrade: the upgrade is done; removed' in said else ['not-done']
        menu = d.menu()
        titles = [x for x in menu.decode().splitlines() if x.startswith('/')]
        # The kernel changed and nothing else about the start did, so the menu is what the installer wrote.
        codes += [] if menu == before and d.read('boot/limine/limine.conf') == before else ['menu']
        codes += [] if titles == ['/PAX ext3', '/PAX package maintenance'] else ['entry']
        codes += [] if re.findall(r'^    path: (.*)$', menu.decode(), re.M) == ['boot():/boot/pax'] * len(titles) else ['path']
        codes += [] if digest(run('mtype', '-i', d.esp, '::/boot/pax').stdout) == digest(kernel) else ['kernel']
        files = d.look().files
        codes += [] if all(files.get(n) == ('f', 0o755, 0, 0, k.sha['image']) for n in (CLIENT, RECOVERY)) else ['pair']
        say(not codes, name, ' '.join(codes), said + menu.decode())
    attempt('STAGED-entry', row)
    d.path.unlink()


# --- the judge's own test ---------------------------------------------------------------------------------------------------

def selftest():
    """Each row passes on what the table asks for, and names each single way to miss it."""
    sha = {n: digest(n.encode()) for n in ('image', 'had', 'trial', 'hand', 'broken')}
    sha['release'] = '1.2.3'
    held = {f'{STATE}/current': ('f', 0o600, 0, 0, 'c' * 64)}
    lines = {FAILED: 'client: 0.0.1 is kept, both copies: X 1.2.3-1 failed its trial X: install pxg=1.2.3-1',
             STAYS + '.*' + RECORD: f'client: X kept: /{RECORD}', CASES['ONE-named-damaged'].words[0]: 'pax-install: upgrade refused: X/manifest is unreadable', ONCE: 'pax-install: upgrade refused: X: start the installed system once, then upgrade',
             STAYS: 'client: X kept', STAYS + '.*next start': 'client: X kept; the next start puts it back',
             r'^client: .*\breplaced\b': 'client: X replaced',
             **{told(n)[0]: f'client: X /{n}' for o in (OLD, OLD_RECOVERY) for n in (o, o + '.2')}}
    bad = tried = 0

    def check(name, codes, want):
        nonlocal bad, tried
        tried += 1
        if codes != want:
            bad += 1
            print(f'FAIL PAIR-judge {name}: {codes}, wanted {want}')
    for name, c in CASES.items():
        before = NS(files={**held, **planted(c, sha)}, marks={'manifest'} | ({'upgrading', 'previous'} if c.cut else set()),
                    ships={**{n: sha[c.shipped] for n in (CLIENT, RECOVERY)}, **({'client': named_line(c.named, sha)} if c.named else {})},
                    menu=b'm')

        def good():
            files = dict(before.files)
            if c.want == 'both':
                files.update({n: ('f', 0o755, 0, 0, sha['image']) for n in (CLIENT, RECOVERY)})
            files.update({n: ('f', 0o755, 0, 0, sha[what]) for n, what in c.kept.items() if n not in files})
            done = c.want != 'refused'
            return NS(files=files, marks={'manifest', 'upgrade-1.txt'} if done else set(before.marks), menu=b'm', code=int(not done),
                      ships={**before.ships, CLIENT: sha['image'], RECOVERY: sha['image'], **({} if c.want == 'kept' else {
                          'client': named_line(('same', 'image'), sha)})} if done else before.ships, again=done,
                      said='\n'.join(lines[w] for w in c.words))
        check(name, judge(c, sha, before, good()), [])
        other = ('f', 0o755, 0, 0, 'd' * 64)
        for path, code in ((CLIENT, 'client'), (RECOVERY, 'recovery'), (CLIENT + '.pax-new', 'beside'),
                           (RECOVERY + '.pax-new', 'beside'), (RECORD, 'state'), (f'{STATE}/current', 'state'),
                           (OLD, 'old-copy'), (OLD + '.7', 'old-copy'), (OLD_RECOVERY, 'old-copy')):
            a = good()
            a.files[path] = other
            codes = judge(c, sha, before, a)
            check(f'{name} {path}', code in codes if c.want != 'refused' else 'written' in codes, True)
        for key, value, code in (('code', int(c.want != 'refused'), 'exit' if c.want != 'refused' else 'not-refused'),
                                 ('again', False, 'again'), ('said', '', 'said'), ('ships', {'client': good().ships.get('client')}, 'manifest'),
                                 ('ships', {**good().ships, 'client': 'client 7 x'}, 'named'),
                                 ('marks', {'manifest', 'upgrading'}, 'open'),
                                 ('marks', {'manifest', 'switch'}, 'open')):
            a = good()
            setattr(a, key, value)
            if key == 'said' and not c.words or key == 'again' and c.want == 'refused':
                continue
            check(f'{name} {key}', judge(c, sha, before, a),
                  ['written'] if c.want == 'refused' and key in ('ships', 'marks') else [code])
    # What a row puts on its disk is what its plan says is there.
    text = 'pax-install manifest v1\nsource s\nclient 7 x\n' + ''.join(f'f 0755 0 0 5 {"a" * 64} /{n}\n' for n in (CLIENT, RECOVERY))
    for name, c in CASES.items():
        files = to_plant(c, {n: n.encode() for n in sha}, sha, text)
        seen = {n: ('l', 0o777, 0, 0, w) if isinstance(w, str) else ('f', w[1], 0, 0, digest(w[0])) for n, w in files.items() if w}
        ships = shipped_in(files['etc/pax-install/manifest'][0].decode())
        del seen['etc/pax-install/manifest']
        check(f'{name} on the disk', (seen, ships), (planted(c, sha), {
            **{n: sha[c.shipped] for n in (CLIENT, RECOVERY)}, **({'client': named_line(c.named, sha)} if c.named else {})}))
    check('home', [received_at(h) for h in ('/', '/root', '/root/')], ['.pax-upgrade', 'root/.pax-upgrade', 'root/.pax-upgrade'])
    # A finished upgrade leaves the cursor behind the installer's last question; the script's own line end comes first.
    end = 'Type reboot to reboot now: pax-install> \nUPGRADE-EXIT-{}\nNo upgrade needed: X\n\nAGAIN-EXIT-0\n'
    for name, said, code in (('stick first', 'x\n\nUPGRADE-EXIT-1\n' + end.format(0), 0), ('refused', '\nUPGRADE-EXIT-1\n' + end.format(1), 1)):
        got = exits(said)
        check(f'exits, {name}', (got.code, got.again), (code, True))
    try:
        exits('pax-install> UPGRADE-EXIT-0\n\nAGAIN-EXIT-0\n')
        check('exits, one missing', 'read', 'refused')
    except RuntimeError:
        check('exits, one missing', 'refused', 'refused')
    # A shell's prompt, as consoles showed it; not what is typed at it, nor the login's own lines.
    for text, there in (('Password: \nroot@? /# ', True), ("'-root@? /# echo", True), ('pax login: root\nPassword: ', False), ('> poweroff', False)):
        check(f'prompt {text[-12:]!r}', re.search(PROMPT, text) is not None, there)
    check('the probe', (re.search(r'^READY-\d+$', 'root@? /# echo READY-$?', re.M), bool(re.search(r'^READY-\d+$', 'echo READY-$?\nREADY-0', re.M))), (None, True))
    # A cut is found by asking few of many points, and a disk at a point has the last durable write of each sector.
    for n, at in ((1, 0), (5000, 0), (5000, 3333), (5000, 5000)):
        asked = []
        check(f'point {at} of {n}', (first_of(n, lambda i: asked.append(i) or i >= at), len(asked) < 15), (at, True))
    with tempfile.TemporaryDirectory() as t:
        f, line = Path(t) / 'disk', [[(1, b'a' * 512)], [(3, b'b' * 512), (1, b'c' * 512)], [(2, b'd' * 512)]]
        f.write_bytes(bytes(2048))
        lay(f, line[:2])
        check('a disk at a point', f.read_bytes(), bytes(512) + b'c' * 512 + bytes(512) + b'b' * 512)
    # A sparse file comes back in pieces, with its holes left out.
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / 'sparse'
        with f.open('wb') as out:
            out.truncate(64 << 20)
            for at in (0, 9 << 20, (40 << 20) + 5):
                out.seek(at)
                out.write(b'data')
        back = bytearray(64 << 20)
        for at, data in pieces(f, 0, 64 << 20, 1 << 20):
            back[at:at + len(data)] = data
        check('pieces', bytes(back) == f.read_bytes(), True)
        check('pieces, a part', b''.join(d for _, d in pieces(f, 9 << 20, (9 << 20) + 4)), b'data')
    # A record is spelled as the client spells it, or the client itself would call it damaged.
    check('record', record_text(('older', 'had', 1), sha), f'paxage-client 1\nactive 0.0.1 {sha["had"]}\ntrial 999.0.1 '
          f'{sha["trial"]}\nattempt 1\nfailed -\n'.encode())
    print(f'{"FAIL" if bad else "PASS"} PAIR-judge: {len(CASES)} rows, {tried} checks, {bad} wrong')
    return int(bool(bad))


def main():
    if sys.argv[1:] == ['--selftest']:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for n in ('stick', 'work'):
        ap.add_argument(n, type=lambda p: Path(p).resolve())
    for n in ('bin', 'client', 'over'):
        ap.add_argument('--' + n, type=lambda p: Path(p).resolve())
    ap.add_argument('--rows', default='one,613,ext4,staged')
    o = ap.parse_args()
    if o.over and o.rows != 'ext4' or not o.over and not (o.bin and o.client):
        ap.error('--over is for --rows ext4 alone, and every other run needs --bin and --client')
    if os.geteuid() != 0 or not os.access('/dev/kvm', os.W_OK):
        ap.error('needs root and /dev/kvm')
    os.environ.update(MTOOLS_SKIP_CHECK='1', LC_ALL='C')
    os.umask(0o022)
    for group in o.rows.split(','):
        part = argparse.Namespace(**{**vars(o), 'work': o.work / group})
        began = time.monotonic()
        try:
            {'one': one, '613': from_613, 'setup-one': lambda k: one(k, SETUP_CASES, 'SETUP-ONE'),
             'setup-613': lambda k: from_613(k, True),
             '613-committed': lambda k: from_613(k, committed=True), 'ext4': ext4, 'staged': staged}[group](Bench(part))
        except Stopped:
            pass
        except (RuntimeError, OSError, ValueError, sp.SubprocessError) as e:
            say(False, f'PAIR-{group}', 'stopped', str(e))
        print(f'TIME {group} {time.monotonic() - began:.0f} s', flush=True)
    print(f'pair-upgrade: {failed} red', flush=True)
    return int(bool(failed))


if __name__ == '__main__':
    sys.exit(main())
