#!/usr/bin/env python3
"""client-pair.py PROGRAM WORK: pair-upgrade.py's table on directories, with its own judge. PROGRAM is tools/mkinstall's
`client-pair`. The machine rows show the same on disks, with the real installer; these need no machine. WORK is taken away
afterwards, pass or fail: it holds links that loop, and whatever walks build/ and follows links stops on one."""
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import SimpleNamespace as NS
import hashlib
import os
import shutil
import stat
import subprocess as sp
import sys

sys.dont_write_bytecode = True
PAIR = SourceFileLoader('pair', str(Path(__file__).resolve().parent / 'pair-upgrade.py')).load_module()
PROGRAM, WORK = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
CLIENT, RECOVERY, STATE, RECORD = PAIR.CLIENT, PAIR.RECOVERY, PAIR.STATE, PAIR.RECORD
RELEASE = '1.2.3'
# What stands in for the image's client: it says its release and orders the table's three.
IMAGE = f"""#!/bin/sh
case "$*" in
    version) echo 'paxage {RELEASE} (pxg)' ;;
    'compare {RELEASE}-1 0.0.1-1') echo 1 ;;
    'compare {RELEASE}-1 {RELEASE}-1') echo 0 ;;
    'compare {RELEASE}-1 999.0.0-1') echo -1 ;;
    *) exit 9 ;;
esac
""".encode()
BODY = {'image': IMAGE, 'had': IMAGE + b'# had\n', 'trial': IMAGE + b'# trial\n', 'hand': IMAGE + b'# hand\n',
        'broken': b'no program\n' * 512}
SHA = {**{n: hashlib.sha256(b).hexdigest() for n, b in BODY.items()}, 'release': RELEASE}
rows = bad = 0


def say(name, codes, more=''):
    global rows, bad
    rows += 1
    bad += bool(codes)
    print(f'FAIL client-pair {name}: {" ".join(codes)}\n{more}' if codes else f'PASS client-pair {name}', flush=True)


def put(path, data, mode=0o755):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        return path.symlink_to(data)
    path.write_bytes(data)
    path.chmod(mode)


def look(root):
    """What the judge asks of a disk. An owner is always this user's here, and written as root."""
    files = {}
    for p in root.rglob('*'):
        s, name = p.lstat(), p.relative_to(root).as_posix()
        mode = stat.S_IMODE(s.st_mode)
        if p.is_symlink():
            files[name] = ('l', 0o777, 0, 0, os.readlink(p))
        elif p.is_file():
            files[name] = ('f', mode, 0, 0, hashlib.sha256(p.read_bytes()).hexdigest())
        elif name.startswith(STATE + '/'):
            files[name] = ('d', mode, 0, 0, '')
    return files


def manifest(path, sha, owner, line=None):
    path.write_text('pax-install manifest v1\ncommit c\nkernel k\nrelease r\nfiles f\nsource s\n' + (line + '\n' if line else '') + ''.join(
        f'f 0755 {owner.st_uid} {owner.st_gid} 1 {sha} /{n}\n' for n in (CLIENT, RECOVERY)))


def machine(name, c):
    d = WORK / name
    root = d / 'target'
    for n, what in PAIR.planted(c, SHA).items():
        if n != RECORD:
            source = {**c.there, CLIENT: c.client, RECOVERY: c.recovery}[n]
            put(root / n, what[4] if what[0] == 'l' else BODY[source], what[1])
    if not c.never:
        (root / STATE / 'transactions').mkdir(parents=True)
    text = PAIR.record_text(c.record, SHA, c.failed)
    if text is not None:
        put(root / RECORD, text, 0o600)
    for n in (CLIENT, RECOVERY):
        put(d / 'image' / n, IMAGE)
    owner = (d / 'image' / CLIENT).stat()
    manifest(d / 'old', SHA[c.shipped], owner, PAIR.named_line(c.named, SHA))
    manifest(d / 'new', SHA['image'], owner)
    (d / 'work').mkdir()
    return d


def upgrade(d, *more):
    p = sp.run([PROGRAM, d / 'image', d / 'old', d / 'new', d / 'work', str(os.getuid()), *map(str, more)], cwd=d,
               stdin=sp.DEVNULL, capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


def ended(d):
    """ONE-hand-both to its end: both copies the image's, one kept copy of each file, and nothing else."""
    return {n: r[4] for n, r in look(d / 'target').items() if r[0] == 'f'} == {
        CLIENT: SHA['image'], RECOVERY: SHA['image'], CLIENT + '.pax-old': SHA['hand'], RECOVERY + '.pax-old': SHA['trial']}


def judged(name, c, change=None, words=()):
    d = machine(name, c)
    if change:
        change(d)
    root, before, ships = d / 'target', look(d / 'target'), PAIR.shipped_in((d / 'old').read_text())
    code, said = upgrade(d)
    after, shipped = look(root), PAIR.shipped_in((d / 'old').read_text())
    _, again = upgrade(d)
    codes = PAIR.judge(c, SHA, NS(files=before, marks=set(), ships=ships, menu=b''),
                       NS(files=after, marks=set(), ships=shipped, menu=b'', code=code, said=said,
                          again='Nothing to change: ' in again and look(root) == after))
    codes += [] if all(w in said for w in words) else ['words']
    say(name, codes, said + again)
    return said


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    os.umask(0o022)
    for name, c in PAIR.CASES.items():
        judged(name, c)

    # Before the switch every file is as it was: what is new has a name of its own. The next upgrade takes such names away.
    d = machine('prepared', PAIR.CASES['ONE-hand-both'])
    before = look(d / 'target')
    code, said = upgrade(d, 'prepare')
    now = look(d / 'target')
    new = {n for n in now if n not in before}
    say('prepared', [] if code == 0 and new == {n + '.pax-tmp' for n in (CLIENT, RECOVERY, CLIENT + '.pax-old', RECOVERY + '.pax-old')} and
        {n: r for n, r in now.items() if n not in new} == before else ['written'], said + str(sorted(new)))
    (d / 'target' / (CLIENT + '.pax-tmp')).write_bytes(b'half')
    code, said = upgrade(d)
    say('prepared-again', [] if code == 0 and ended(d) else ['files'], said)
    # A plan alone writes nothing.
    d = machine('plan', PAIR.CASES['ONE-hand-both'])
    before = look(d / 'target')
    code, said = upgrade(d, 'plan')
    say('plan', [] if code == 0 and look(d / 'target') == before else ['written'], said)

    case, shipped = PAIR.case, PAIR.CASES['ONE-shipped']
    refused = case('refused', 'had', 'had', None, shipped='had', words=[PAIR.ONCE])
    judged('unfinished', refused, lambda d: (d / 'target' / STATE / 'transactions/t2').mkdir(),
           words=[f'/{STATE}/transactions/t2'])
    judged('unfinished-link', refused, lambda d: ((d / 'target' / STATE / 'transactions').rmdir(),
                                                  (d / 'target' / STATE / 'transactions').symlink_to('/tmp')))
    judged('empty-record', shipped, lambda d: put(d / 'target' / RECORD, b'', 0o600))
    judged('no-recovery-copy', shipped, lambda d: (d / 'target' / RECOVERY).unlink())
    judged('mode-only', shipped, lambda d: (d / 'target' / CLIENT).chmod(0o775))
    kept = case('kept', 'had', 'had', ('older', 'had'), words=[PAIR.STAYS])
    judged('open-record', kept, lambda d: (d / 'target' / RECORD).chmod(0o644))
    judged('silent-image', kept, lambda d: put(d / 'image' / CLIENT, b'#!/bin/sh\nexit 3\n'))
    # An image whose client does not say what it is never replaces one.
    judged('silent-image-no-record', case('kept', 'had', 'had', None, shipped='had', words=[PAIR.STAYS]),
           lambda d: put(d / 'image' / CLIENT, b'#!/bin/sh\nexit 3\n'))
    judged('hand-is-a-link', case('both', 'had', 'had', None, shipped='had'), lambda d: (
        (d / 'target' / CLIENT).unlink(), (d / 'target' / CLIENT).symlink_to('/opt/pxg'),
        (d / 'target' / (CLIENT + '.pax-old')).symlink_to('/opt/pxg')), words=[f'/{CLIENT}.pax-old\n'])
    d = machine('hand-is-a-directory', shipped)
    (d / 'target' / CLIENT).unlink()
    (d / 'target' / CLIENT).mkdir()
    before = look(d / 'target')
    code, said = upgrade(d)
    say('hand-is-a-directory', [] if code == 1 and 'neither a file nor a link' in said and look(d / 'target') == before else ['refusal'],
        said)
    # A copy that cannot be looked at is never taken for one that is not there: a link that loops, in place of its directory.
    for what, path in (('recovery', RECOVERY), ('client', CLIENT)):
        d = machine(f'unreadable-{what}', shipped)
        folder = (d / 'target' / path).parent
        shutil.rmtree(folder)
        folder.symlink_to(folder.name)
        before = look(d / 'target')
        code, said = upgrade(d)
        say(f'unreadable-{what}', [] if code == 1 and f'/{path} cannot be read: ' in said and look(d / 'target') == before else ['refusal'],
            said)
    # A file of the user's where the recovery copy's directory goes: named, and nothing is written.
    d = machine('under-a-file', shipped)
    folder = (d / 'target' / RECOVERY).parent
    shutil.rmtree(folder)
    folder.write_bytes(b'mine')
    before = look(d / 'target')
    code, said = upgrade(d)
    say('under-a-file', [] if code == 1 and f'/{RECOVERY} has a file for a directory' in said and look(d / 'target') == before else ['refusal'],
        said)
    # The switch cut after each of its steps, then done from the first: it ends the same.
    for cut in range(1, 4):
        d = machine(f'cut-{cut}', PAIR.CASES['ONE-hand-both'])
        code, said = upgrade(d, 'cut', cut)
        say(f'cut-{cut}', [] if code == 0 and ended(d) else ['files'], said)
    print(f'{"FAIL" if bad else "PASS"} client-pair: {rows} rows, {bad} wrong')
    return int(bool(bad))


if __name__ == '__main__':
    try:
        code = main()
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
    sys.exit(code)
