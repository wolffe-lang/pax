#!/usr/bin/env python3
"""client-pair.py PROGRAM WORK: pair-upgrade.py's table on directories, with its own judge. PROGRAM is tools/mkinstall's
`client-pair`. The machine rows show the same on disks, with the real installer; these need no machine."""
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


def manifest(path, sha, owner):
    path.write_text('pax-install manifest v1\ncommit c\nkernel k\nrelease r\nfiles f\nsource s\n' + ''.join(
        f'f 0755 {owner.st_uid} {owner.st_gid} 1 {sha} /{n}\n' for n in (CLIENT, RECOVERY)))


def machine(name, c):
    d = WORK / name
    root = d / 'root'
    for n, what in PAIR.planted(c, SHA).items():
        if n != RECORD:
            source = {**c.there, CLIENT: c.client, RECOVERY: c.recovery}[n]
            put(root / n, what[4] if what[0] == 'l' else BODY[source], what[1])
    (root / STATE / 'transactions').mkdir(parents=True)
    text = PAIR.record_text(c.record, SHA)
    if text is not None:
        put(root / RECORD, text, 0o600)
    for n in (CLIENT, RECOVERY):
        put(d / 'image' / n, IMAGE)
    owner = (d / 'image' / CLIENT).stat()
    manifest(d / 'old', SHA[c.shipped], owner)
    manifest(d / 'new', SHA['image'], owner)
    (d / 'work').mkdir()
    return d


def upgrade(d, *more):
    p = sp.run([PROGRAM, d / 'root', d / 'image', d / 'old', d / 'new', d / 'work', str(os.getuid()), *more],
               stdin=sp.DEVNULL, capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


def judged(name, c, change=None, words=()):
    d = machine(name, c)
    if change:
        change(d)
    root, before = d / 'root', look(d / 'root')
    code, said = upgrade(d)
    after = look(root)
    _, again = upgrade(d)
    ships = {n: SHA['image'] for n in (CLIENT, RECOVERY)} if c.want != 'refused' else {}
    codes = PAIR.judge(c, SHA, NS(files=before, marks=set(), ships={}, menu=b''),
                       NS(files=after, marks=set(), ships=ships, menu=b'', code=code, said=said,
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

    # The order: each act is a line, the recovery copy's before the client's and an old file's before both.
    d = machine('order', PAIR.CASES['ONE-hand-both'])
    said = [x for x in upgrade(d)[1].splitlines() if x.endswith('is written') or ' is at ' in x]
    say('order', [] if said == [f'client: the old file is at /{RECOVERY}.pax-old', f'client: the old file is at /{CLIENT}.pax-old',
                                'client: the recovery copy is written', f'client: /{CLIENT} is written'] else ['order'], '\n'.join(said))
    # A plan alone writes nothing.
    d = machine('plan', PAIR.CASES['ONE-hand-both'])
    before = look(d / 'root')
    code, said = upgrade(d, 'plan')
    say('plan', [] if code == 0 and look(d / 'root') == before else ['written'], said)

    case, shipped = PAIR.case, PAIR.CASES['ONE-shipped']
    refused = case('refused', 'had', 'had', None, shipped='had', words=[PAIR.ONCE])
    judged('unfinished', refused, lambda d: (d / 'root' / STATE / 'transactions/t2').mkdir(),
           words=[f'/{STATE}/transactions/t2'])
    judged('unfinished-link', refused, lambda d: ((d / 'root' / STATE / 'transactions').rmdir(),
                                                  (d / 'root' / STATE / 'transactions').symlink_to('/tmp')))
    judged('never-packages', shipped, lambda d: shutil.rmtree(d / 'root/var'))
    judged('empty-record', shipped, lambda d: put(d / 'root' / RECORD, b'', 0o600))
    judged('no-recovery-copy', shipped, lambda d: (d / 'root' / RECOVERY).unlink())
    judged('mode-only', shipped, lambda d: (d / 'root' / CLIENT).chmod(0o775))
    kept = case('kept', 'had', 'had', ('older', 'had'), words=[PAIR.STAYS])
    judged('open-record', kept, lambda d: (d / 'root' / RECORD).chmod(0o644))
    judged('silent-image', kept, lambda d: put(d / 'image' / CLIENT, b'#!/bin/sh\nexit 3\n'))
    judged('hand-is-a-link', case('both', 'had', 'had', None, shipped='had'), lambda d: (
        (d / 'root' / CLIENT).unlink(), (d / 'root' / CLIENT).symlink_to('/opt/pxg'),
        (d / 'root' / (CLIENT + '.pax-old')).symlink_to('/opt/pxg')), words=[f'/{CLIENT}.pax-old\n'])
    d = machine('hand-is-a-directory', shipped)
    (d / 'root' / CLIENT).unlink()
    (d / 'root' / CLIENT).mkdir()
    before = look(d / 'root')
    code, said = upgrade(d)
    say('hand-is-a-directory', [] if code == 1 and 'neither a file nor a link' in said and look(d / 'root') == before else ['refusal'],
        said)
    # Stopped after each act and run again, it ends the same, with one kept copy of each file.
    c = PAIR.CASES['ONE-hand-both']
    for cut in range(1, 4):
        d = machine(f'cut-{cut}', c)
        root, moves = d / 'root', ((RECOVERY, RECOVERY + '.pax-old', None), (CLIENT, CLIENT + '.pax-old', None), (None, RECOVERY, IMAGE))
        for source, to, data in moves[:cut]:
            put(root / to, data or (root / source).read_bytes())
        code, said = upgrade(d)
        files = {n: r[4] for n, r in look(root).items() if r[0] == 'f'}
        say(f'cut-{cut}', [] if code == 0 and files == {
            CLIENT: SHA['image'], RECOVERY: SHA['image'], CLIENT + '.pax-old': SHA['hand'], RECOVERY + '.pax-old': SHA['trial']}
            else ['files'], said + str(files))
    print(f'{"FAIL" if bad else "PASS"} client-pair: {rows} rows, {bad} wrong')
    return int(bool(bad))


if __name__ == '__main__':
    sys.exit(main())
