#!/usr/bin/env python3
"""The review list against real disks (docs/INSTALL-REVIEW.md), in guests.

review-guest.py REPO WORK INSTALLER TOOLS MOUNT KERNEL LIMINE WITNESS [ROW...]
With names it runs those rows, and I-review-list, whose id most of them use.

I-review-choices  the disks to choose from, with the same facts, and why one
                  cannot be chosen.
I-review-starts   where each partition begins, so that a disk can be drawn.
I-review-list     each disk with what is on it and what becomes of it.
I-review-names    a label of control bytes is written out, never passed on.
I-review-writes   the apply's writes, recorded under the disk, against the
                  list: none without an entry, no entry without one.
I-review-stick    the same apply's changes to the boot stick, against the list.
I-review-moved    the reviewed disk under another name is named, not used.
I-review-changed  a new partition table refuses the old review.
I-review-twin     two disks with the same facts are refused.
I-progress-file   an install told to report writes its events to a new file that
                  another user reads, and the disk is as without them.
I-progress-moved, I-progress-twin
                  a refused install says so in that file, with its code.
I-progress-taken  a file that is there already refuses the install.
I-person-plain    on a stick whose list names no disk, a person who agreed to
                  the review installs, and every other guard still refuses.
I-person-unsaid   without that word the same install is refused, as is one with
                  a typed line; the word for another review is no word.
I-person-listed   a list that names another disk still binds.
I-person-damaged  so does a list with a line that cannot be read.
I-person-serial   a disk that reports no serial number, and two such disks.
I-many-five       with five disks beside the stick each can be picked; the last is
                  installed on, and the other four keep every byte.
I-many-moved      the same five in another order after the review: nothing is
                  written, and the reviewed disk's new name is said.
I-many-alike      beside two disks that look alike a third is installed on, and
                  neither of the two is written.
I-review-refused  a disk that cannot be used, and a choice no plan can be made
                  from, are each also said to the person in one line.
"""
import json
import os
import re
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys

repo, work, installer, tools, mount, kernel, limine, witness = map(Path, sys.argv[1:9])
only = set(sys.argv[9:])
provenance = runpy.run_path(str(repo / 'tests/mpx6-install.d/provenance.py'))
D = provenance['D']
MIB = 1048576
LOG_OFFSET, LOG_BYTES = 65536, 65536
inputs = work / 'inputs'
inputs.mkdir(parents=True)
assets = {
    '/boot/pax': kernel,
    '/boot/limine/limine-bios.sys': limine / 'limine-bios.sys',
    '/boot/EFI/BOOT/BOOTX64.EFI': limine / 'BOOTX64.EFI',
}


def data(name, text):
    path = inputs / name
    path.write_text(text, encoding='ascii')
    return path


source = dict(assets)
source.update({
    '/boot/limine/limine.conf': data('limine.conf', 'replaced by pax-install\n'),
    '/etc/passwd': data('passwd', 'root:x:0:0:root:/:/bin/pelt\n'),
    '/etc/group': data('group', 'root:x:0:\n'),
    '/etc/pax-run': data('run', 'fixture, not for reboot\n'),
})
game = data('test-only', 'fixture: not a game binary\n')
archive = data('test-only.source.tar.gz', 'fixture: not a source archive\n')
engine = data('test-only.engine.source.tar.gz', 'fixture: not an engine archive\n')
sha = D['sha']
tracks = '0' * 40
payload = {
    '/games.txt': data('games.txt', f'test-only {tracks} {sha(archive)} test-only 0755 {tracks} {sha(engine)}\n'),
    '/games.sha256': data('games.sha256', f'{sha(game)}  test-only\n'),
    '/boot.sha256': data('boot.sha256', ''.join(f'{sha(p)}  {name}\n' for name, p in assets.items())),
    f'/games/{game.name}': game,
    f'/games/{archive.name}': archive,
    f'/games/{engine.name}': engine,
}
packed = inputs / 'packed'
packed.mkdir()
programs = {'pax-install': installer / 'pax-install',
            **{name: tools / name for name in ('paxfat', 'paxgpt', 'paxext2', 'paxpart', 'limine')}}
for name, binary in programs.items():
    D['run']('strip', '-o', packed / name, binary)
extra = ['/tmp/:1777', '/source/home/:755', f'/bin/review-witness={witness}:755',
         *(f'/bin/{name}={packed / name}:755' for name in ('limine', 'paxgpt', 'paxext2'))]
for root, tree in (('source', source), ('payload', payload)):
    dirs = {p.parent for name in tree for p in [Path(name)]}
    dirs.update(p for d in tuple(dirs) for p in d.parents)
    extra.extend(f'/{root}{directory}/:755'.replace('//', '/') for directory in sorted(dirs))
    extra.extend(f'/{root}{name}={path}:644' for name, path in tree.items())


def stick_for(label, commands, allow=None):
    """A live stick whose run list is COMMANDS, and the fixture's disks."""
    here = work / label
    disks = D['fixture'](repo, here, packed, packed, mount, kernel, limine, visits=0,
                         paxpart=packed / 'paxpart', allow=allow,
                         run_prefix='/bin/mount -t tmpfs tmpfs /tmp\n' + commands, extra_paths=extra)
    return here, disks


def boot(here, stick, drives, extra_qemu=()):
    """Boot STICK with DRIVES [(image, serial)] as virtio disks vda, vdb, ...; a serial of None is not reported."""
    log = here / 'session.log'
    args = []
    for image, serial in drives:
        args += ['--drive', str(image) if serial is None else f'{image};serial={serial}']
    with (here / 'halt.log').open('wb') as halt:
        booted = subprocess.run([str(repo / 'tools/qemu-halt'), '--firmware', 'bios', '--elf', str(kernel),
                                 '--accel', 'auto', '--serial', str(log), '--timeout', '1200', '--marker', 'halt',
                                 '--no-screen', '--boot-ahci', '--qemu', '-m', '--qemu', '512M',
                                 *args, *extra_qemu, str(stick)], stdout=halt, stderr=halt, timeout=1500)
    text = log.read_text(errors='replace').replace('\r\n', '\n') if log.is_file() else ''
    if 'PAX_SCREEN_RECORDS' in os.environ:
        out = Path(os.environ['PAX_SCREEN_RECORDS']) / here.name
        out.mkdir(parents=True, exist_ok=True)
        (out / 'session.log').write_text(text)
    if booted.returncode or 'qemu-halt: HALTED in pax_halt' not in (here / 'halt.log').read_text():
        raise RuntimeError(f'no verified halt: {(here / "halt.log").read_text()[-600:]!r}')
    return text


def records(text):
    return [json.loads(line) for line in text.split('\n') if line.startswith('{"v":1,"record":')]


def said(text):
    return [line for line in text.split('\n') if line.startswith('pax-install: ')]


REVIEW = '/bin/pax-install --review --target {disk} --seed transcript --user pax --games no\n'
INSTALL = ('/bin/pax-install --install --target {disk} --reviewed {id} --seed transcript --user pax --games no '
           '--source /source --payload /payload\n')
CHOICES = '/bin/pax-install --choices\n'
failures = []


def row(name, body):
    if only and name not in only | {'I-review-list'}:
        return
    try:
        print(f'PASS {name}: {body()}', flush=True)
    except (AssertionError, OSError, RuntimeError, ValueError, KeyError, IndexError,
            subprocess.TimeoutExpired) as error:
        failures.append(name)
        print(f'FAIL {name}: {str(error)[:700]}', flush=True)


# The fixture's disks, the one with two named volumes first: it is the target.
here, (stick, empty, two, mbr, damaged, mounted) = stick_for('list', REVIEW.format(disk='vda'))
# The second volume's label is someone else's bytes: an escape, a screen
# clear and a byte that is not UTF-8 (ext2's s_volume_name, 120 into the
# superblock).
with two.open('r+b') as f:
    f.seek(17 * MIB + 1024 + 120)
    f.write(b'Pr\x1b[2J\xff'.ljust(16, b'\0'))
pristine = work / 'pristine.img'
shutil.copyfile(two, pristine)
reviewed = {}


def choices():
    # Four disks beside the stick: PAX takes no more of one kind.
    there, (stick2, other, two2, mbr2, damaged2, _mounted) = stick_for('choices', CHOICES + REVIEW.format(disk='vda'))
    images = (two2, other, mbr2, damaged2, stick2)
    before = [D['sha'](p) for p in images]
    text = boot(there, stick2, [(two2, 'SCREEN-DATA'), (other, 'STRANGER'), (mbr2, 'SCREEN-MBR'),
                                (damaged2, 'SCREEN-DAMAGED')])
    assert [D['sha'](p) for p in images] == before, 'the list of choices wrote to a disk'
    both = records(text)
    kinds = [r['record'] for r in both]
    assert 'choices' in kinds and 'review' in kinds, f'no list of choices: {kinds[:3]}, {said(text)}'
    got, review = both[kinds.index('choices'):kinds.index('review')], both[kinds.index('review'):]
    assert got[0] == {'v': 1, 'record': 'choices'}, got[0]
    disks = [r for r in got if r['record'] == 'disk']
    assert got[-1] == {'v': 1, 'record': 'end', 'disks': len(disks)}, got[-1]
    assert {r['record'] for r in got[1:-1]} == {'disk', 'volume'}, kinds
    can = {r['disk']: (r['can'], r['because']) for r in disks}
    listed_ = (True, 'on the install allow-list')
    want = {'vda': listed_, 'vdb': (False, 'not on the install allow-list'), 'vdc': listed_, 'vdd': listed_,
            'sda': (False, 'a PAX live medium (the boot stick, or a copy of it)')}
    assert can == want, can
    # The same facts as the review gives, disk by disk; only what becomes of them is not said.
    def facts(rows):
        return sorted(json.dumps({k: v for k, v in r.items() if k not in ('fate', 'because', 'can')}, sort_keys=True)
                      for r in rows if r['record'] in ('disk', 'volume'))
    assert facts(got) == facts(review), 'the choices and the review tell different facts'
    assert not any('fate' in r for r in got), 'a choice names a fate'
    table = {r['disk']: r['table'] for r in disks}
    assert table['vdd'] == 'unreadable' and table['vda'] == 'gpt' and table['vdc'] == 'mbr', table
    return f'{len(disks)} disks, {sum(c for c, _ in can.values())} can be chosen; the facts of the review; nothing written'


def listed():
    before = [D['sha'](p) for p in (two, empty, mbr, stick)]
    text = boot(here, stick, [(two, 'SCREEN-DATA'), (empty, 'SCREEN-EMPTY'), (mbr, 'SCREEN-MBR')])
    assert [D['sha'](p) for p in (two, empty, mbr, stick)] == before, 'a review wrote to a disk'
    reviewed['text'] = text
    got = records(text)
    assert got and got[0]['record'] == 'review' and len(got[0]['id']) == 64, f'no review: {said(text)}'
    reviewed['id'] = got[0]['id']
    assert got[-1] == {'v': 1, 'record': 'end', 'writes': sum(r['record'] == 'write' for r in got)}, got[-1]
    disks = {r['disk']: r for r in got if r['record'] == 'disk'}
    assert got[1]['record'] == 'disk' and got[1]['disk'] == 'vda', 'the target is not first'
    want = {'vda': ('SCREEN-DATA', 'erased'), 'vdb': ('SCREEN-EMPTY', 'kept'), 'vdc': ('SCREEN-MBR', 'kept'),
            'sda': ('paxboot', 'kept')}
    for name, (serial, fate) in want.items():
        d = disks[name]
        assert (d['serial'], d['fate']) == (serial, fate) and d['size'] and d['because'], d
    assert disks['vda']['table'] == 'gpt' and disks['vda']['table_id'] and disks['vdc']['table'] == 'mbr', disks
    volumes = [(r['disk'], r['slot'], r['system'], r['name'], r['fate']) for r in got if r['record'] == 'volume']
    for wanted in (('vda', 1, 'ext2', 'Archive', 'lost'), ('vdc', 1, 'ext3', 'Work', 'kept')):
        assert wanted in volumes, f'{wanted} not among {volumes}'
    assert any(v[:2] == ('vda', 2) for v in volumes), volumes
    # A size beside every byte count, in the unit the installer uses elsewhere.
    sized = [r for r in got if r['record'] in ('disk', 'volume', 'write')]
    unit = re.compile(r'\d+\.\d (GB|TB)|less than 0\.1 GB')
    assert all(unit.fullmatch(r.get('size', '')) for r in sized), [r.get('size') for r in sized]
    reviewed['writes'] = [r for r in got if r['record'] == 'write']
    return f'{len(disks)} disks, {len(volumes)} volumes, {len(reviewed["writes"])} writes; nothing written'


def starts():
    volumes = {(r['disk'], r['slot']): r for r in records(reviewed.get('text', '')) if r['record'] == 'volume'}
    assert volumes, 'there is no list to read'
    got = {k: r.get('start') for k, r in volumes.items()}
    # As the fixture made them: a mebibyte in, 17 mebibytes in, and the stick's first partition at two.
    want = {('vda', 1): str(MIB), ('vda', 2): str(17 * MIB), ('vdc', 1): str(MIB), ('sda', 1): str(2 * MIB)}
    assert {k: got.get(k) for k in want} == want, got
    assert all(int(got[k]) + int(r['bytes']) <= int(d['bytes']) for k, r in volumes.items()
               for d in records(reviewed['text']) if d['record'] == 'disk' and d['disk'] == k[0]), got
    return f'{len(got)} partitions, each with its place on its disk'


def names():
    lines = [line for line in reviewed.get('text', '').split('\n') if line.startswith('{"v":1,"record":')]
    assert lines, 'there is no list to read'
    assert all(32 <= ord(c) <= 126 for line in lines for c in line), 'a byte that is not printable in the list'
    label = [r['name'] for r in map(json.loads, lines) if r['record'] == 'volume' and (r['disk'], r['slot']) == ('vda', 2)]
    assert [n.lower() for n in label] == ['pr\\x1b[2j\\xff'], f'the label reads {label!r}'
    return 'an escape and a byte that is not UTF-8 are written out; every line is printable'


def replay(path):
    """The recorded writes, in order: (offset, data) from a blklogwrites log."""
    with path.open('rb') as f:
        magic, version, entries, sector = struct.unpack('<QQQI', f.read(28))
        assert magic == 0x6a736677736872 and version == 1, (magic, version)
        at = sector
        for _ in range(entries):
            f.seek(at)
            where, count, flags, _length = struct.unpack('<QQQQ', f.read(32))
            at += sector
            if flags & 4:  # discard: no data follows
                yield where * sector, None, count * sector
                continue
            if count:
                f.seek(at)
                yield where * sector, f.read(count * sector), count * sector
                at += count * sector


def phased(path):
    """Each write with the phase the install record shows open at its time."""
    log = bytearray(LOG_BYTES)
    phase = None
    for offset, payload_bytes, size in replay(path):
        if LOG_OFFSET <= offset < LOG_OFFSET + LOG_BYTES:
            assert offset + size <= LOG_OFFSET + LOG_BYTES, ('a write runs past the record', offset, size)
            log[offset - LOG_OFFSET:offset - LOG_OFFSET + size] = payload_bytes
            yield 'log', offset, size
            lines = bytes(log).split(b'\0', 1)[0].split(b'\n')
            if len(lines) > 1:
                last = json.loads(lines[-2])
                phase = last['phase'] if last['state'] == 'started' else None
            continue
        yield phase, offset, size


def unreviewable(label, disk, user, code, line):
    commands = f'/bin/pax-install --review --target {disk} --seed transcript --user {user} --games no\n'
    there, (stick2, *_rest) = stick_for(label, commands)
    before = D['sha'](two)
    text = boot(there, stick2, [(two, 'SCREEN-DATA')])
    assert D['sha'](two) == before, 'the disk was written'
    got = records(text)
    assert [(r['record'], r.get('code')) for r in got] == [('refused', code)], got
    assert said(text) == [line], f'the person is told {said(text)}'
    return line


def refused_disk():
    return unreviewable('unusable', 'sda', 'pax', 'disk',
                        'pax-install: cannot review /dev/sda: a PAX live medium (the boot stick, or a copy of it); '
                        'choose a disk that pax-install --check does not refuse, then run the review again.')


def refused_plan():
    return unreviewable('no-plan', 'vda', 'root', 'plan',
                        'pax-install: cannot plan an install on /dev/vda: the user name, seed or games answer is not '
                        'accepted; correct it and run the review again.')


def writes():
    there, (stick2, *_rest) = stick_for('writes', '/bin/review-witness\n')
    target = there / 'recorded.img'
    shutil.copyfile(pristine, target)
    log = there / 'writes.log'
    log.touch()
    qemu = []
    for word in ('-blockdev', f'driver=blklogwrites,node-name=rec,file.driver=file,file.filename={target},'
                              f'log.driver=file,log.filename={log}',
                 '-device', 'virtio-blk-pci,drive=rec,serial=SCREEN-DATA'):
        qemu += ['--qemu', word]
    shutil.copyfile(stick2, there / 'stick-before.img')
    text = boot(there, stick2, [], qemu)
    reviewed['stick'] = (there / 'stick-before.img', stick2, records(text))
    assert 'REVIEW-INSTALL-EXIT-0\n' in text, f'the install did not finish: {said(text)}'
    seen = list(phased(log))
    phases = {p for p, _, _ in seen}
    listing = records(text)
    entries = {r['phase']: [(int(a), int(a) + int(n)) for a, n in r['ranges']]
               for r in listing if r['record'] == 'write' and r['disk'] == 'vda'}
    assert entries, f'no review list: {len(seen)} writes in {len(phases)} phases were recorded'
    stray = [(p, o, n) for p, o, n in seen
             if p not in entries or not any(a <= o and o + n <= b for a, b in entries[p])]
    assert not stray, f'{len(stray)} writes without an entry, first {stray[:4]}'
    silent = [p for p in entries if p not in phases]
    assert not silent, f'entries with no write: {silent}'
    return f'{len(seen)} writes, each inside an entry; {len(entries)} entries, each written'


def stick_writes():
    before, after, listing = reviewed['stick']
    old, new = before.read_bytes(), after.read_bytes()
    assert len(old) == len(new), 'the boot stick changed size'
    changed = [a for a in range(0, len(old), 512) if old[a:a + 512] != new[a:a + 512]]
    assert changed, 'the install left no log on the boot stick'
    name = [r['disk'] for r in listing if r['record'] == 'disk' and r['because'] == 'the boot stick']
    assert len(name) == 1, f'the list names {len(name)} boot sticks'
    ranges = [(int(a), int(a) + int(n)) for r in listing if r['record'] == 'write' and r['disk'] == name[0]
              for a, n in r['ranges']]
    assert ranges, f'the list has no write for the boot stick; {len(changed)} of its sectors changed'
    stray = [a for a in changed if not any(x <= a and a + 512 <= y for x, y in ranges)]
    assert not stray, f'{len(stray)} changed sectors of the boot stick are outside its write, first at {stray[:4]}'
    return f'{len(changed)} sectors of the boot stick changed, each inside its write'


def refused(label, commands, drives, want, watched):
    there, (stick2, *_rest) = stick_for(label, commands)
    before = D['sha'](watched)
    text = boot(there, stick2, drives)
    assert D['sha'](watched) == before, 'the disk was written'
    lines = said(text)
    assert any(all(w in line for w in want) for line in lines), f'wanted {want}: {lines}'
    return lines[0]


def review_id():
    # A made-up id is refused as "changed" for any disk, which says nothing.
    assert 'id' in reviewed, 'the review gave no id to hold an install to'
    return reviewed['id']


def moved():
    return refused('moved', INSTALL.format(disk='vda', id=review_id()),
                   [(empty, 'SCREEN-EMPTY'), (two, 'SCREEN-DATA')], ['is now /dev/vdb'], two)


def changed():
    other = work / 'other-table.img'
    with other.open('wb') as f:
        f.truncate(pristine.stat().st_size)
    D['run'](tools / 'paxgpt', '--seed', 'screen-another', other, '1:linux:2048:34815:data',
             '2:linux:34816:67583:work')
    return refused('changed', INSTALL.format(disk='vda', id=review_id()), [(other, 'SCREEN-DATA')],
                   ['changed since it was reviewed'], other)


def twin():
    first, second = work / 'twin-a.img', work / 'twin-b.img'
    shutil.copyfile(pristine, first)
    shutil.copyfile(pristine, second)
    return refused('twin', INSTALL.format(disk='vda', id=review_id()),
                   [(first, 'SCREEN-DATA'), (second, 'SCREEN-DATA')], ['cannot be told apart'], first)


# One pair of events for each phase of an ext3 install, then the last one.
PHASES = ['gpt', 'zero-bios', 'zero-esp', 'zero-root', 'zero-gap', 'fat', *(f'mkdir-{i}' for i in range(4)),
          *(f'copy-boot-{i}' for i in range(4)), 'root', 'limine', 'verify-gpt', *(f'verify-boot-{i}' for i in range(4)),
          'verify']


def reporting(label, disk, drives, before=''):
    """An install of DISK that reports to a file, and what user 1000 reads there."""
    command = INSTALL.format(disk=disk, id=review_id()).rstrip('\n') + ' --progress /tmp/progress.jsonl\n'
    there, (stick2, *_rest) = stick_for(label, before + command + '/bin/review-witness --events /tmp/progress.jsonl\n')
    text = boot(there, stick2, drives)
    assert text.count('EVENTS-AS-1000\n') == 1, f'user 1000 could not read the file: {said(text)}'
    return text, [json.loads(line[6:]) for line in text.split('\n') if line.startswith('EVENT ')]


def progress_file():
    target = work / 'reported.img'
    shutil.copyfile(pristine, target)
    text, got = reporting('progress', 'vda', [(target, 'SCREEN-DATA')])
    want = []
    for step, phase in enumerate(PHASES, 1):
        want += [(phase, 'started', step), (phase, 'durable', step)]
    want.append(('result', 'complete', len(PHASES)))
    assert [(e['phase'], e['state'], e['step']) for e in got] == want, [(e['phase'], e['state']) for e in got[-3:]]
    assert [e['sequence'] for e in got] == list(range(1, len(got) + 1)), 'the sequence has a hole'
    assert {(e['v'], e['steps'], e['code']) for e in got} == {(1, len(PHASES), 'ok')}, got[0]
    # The console tells what it tells without the file: the install of the same disk from its review.
    plain = work / 'unreported.img'
    shutil.copyfile(pristine, plain)
    there, (stick2, *_rest) = stick_for('no-progress', INSTALL.format(disk='vda', id=review_id()))
    other = boot(there, stick2, [(plain, 'SCREEN-DATA')])
    phases = [[line for line in t.split('\n') if line.startswith('phase ')] for t in (text, other)]
    assert phases[0] and phases[0] == phases[1], sorted(set(phases[0]) ^ set(phases[1]))[:4]
    with target.open('rb') as a, plain.open('rb') as b:
        assert a.read(MIB) == b.read(MIB), 'the first MiB of the disk is another with the file'
    return f'{len(got)} events of {len(PHASES)} steps, read by user 1000; the same console and first MiB without them'


def progress_refused(label, disk, drives, code, words, watched):
    before = D['sha'](watched)
    _text, got = reporting(label, disk, drives)
    assert D['sha'](watched) == before, 'the disk was written'
    assert [(e['phase'], e['state'], e['step'], e['code'], e['last_durable']) for e in got] == [
        ('prepare', 'failed', 0, code, None)], got
    assert words in got[0]['reason'], got[0]
    return f"{code}: {got[0]['reason']}"


def progress_moved():
    return progress_refused('progress-moved', 'vda', [(empty, 'SCREEN-EMPTY'), (two, 'SCREEN-DATA')], 'moved',
                            'is now /dev/vdb', two)


def progress_twin():
    first, second = work / 'twin-c.img', work / 'twin-d.img'
    shutil.copyfile(pristine, first)
    shutil.copyfile(pristine, second)
    return progress_refused('progress-twin', 'vda', [(first, 'SCREEN-DATA'), (second, 'SCREEN-DATA')], 'twin',
                            'cannot be told apart', first)


def progress_taken():
    before = D['sha'](two)
    text, got = reporting('progress-taken', 'vda', [(two, 'SCREEN-DATA')],
                          '/bin/review-witness --make /tmp/progress.jsonl\n')
    assert D['sha'](two) == before, 'the disk was written'
    assert got == [], 'a file of somebody else was written'
    line = 'pax-install: refused before writes: the progress file /tmp/progress.jsonl cannot be made: exists'
    assert line in said(text), said(text)
    return line


SHIPPED = (repo / 'boot/install-targets').read_text()
AGREED = INSTALL.rstrip('\n') + ' --person-agreed {id}\n'
DONE = 'phase result: complete'


def person_plain():
    # The stick as it is shipped. vdb is mounted and vdc can only be read; the stick is the fourth guard.
    target = work / 'person.img'
    shutil.copyfile(pristine, target)
    commands = (f'/bin/mount -o ro /dev/vdb1 /mnt\n{CHOICES}' + REVIEW.format(disk='vda') + REVIEW.format(disk='vdb')
                + REVIEW.format(disk='vdc') + REVIEW.format(disk='sda') + AGREED.format(disk='vda', id=review_id()))
    there, (stick2, empty2, _two, _mbr, _damaged, mounted2) = stick_for('person', commands, SHIPPED)
    before = [D['sha'](p) for p in (mounted2, empty2)]
    drives = [(target, 'SCREEN-DATA'), (mounted2, 'SCREEN-MOUNTED'), (Path(f'{empty2},ro'), 'SCREEN-EMPTY')]
    text = boot(there, stick2, drives)
    assert [D['sha'](p) for p in (mounted2, empty2)] == before, 'another disk was written'
    got = records(text)
    can = {r['disk']: (r['can'], r['because']) for r in got if r['record'] == 'disk' and 'can' in r}
    assert can == {'vda': (True, 'the install allow-list names no disk, so a person can confirm it'), 'vdb': (False, 'mounted'),
                   'vdc': (False, 'read-only'), 'sda': (False, 'a PAX live medium (the boot stick, or a copy of it)')}, can
    heads = [(r['record'], r.get('confirm'), r.get('reason')) for r in got if r['record'] in ('review', 'refused')]
    assert heads == [('review', 'person', None), ('refused', None, 'mounted'), ('refused', None, 'read-only'),
                     ('refused', None, 'a PAX live medium (the boot stick, or a copy of it)')], heads
    assert any(line.startswith(DONE) for line in text.split('\n')), f'the install did not finish: {said(text)}'
    return 'installed with the shipped list; a mounted disk, a read-only disk and the stick are refused'


def person_unsaid():
    typed = ('/bin/pax-install --install --target vda --confirm yes --seed transcript --user pax --games no '
             '--source /source --payload /payload\n')
    other = AGREED.format(disk='vda', id=review_id()).replace(f'--person-agreed {review_id()}', '--person-agreed ' + '0' * 64)
    there, (stick2, *_rest) = stick_for('unsaid', INSTALL.format(disk='vda', id=review_id()) + other + typed, SHIPPED)
    before = D['sha'](two)
    text = boot(there, stick2, [(two, 'SCREEN-DATA')])
    assert D['sha'](two) == before, 'the disk was written'
    lines = [line for line in text.split('\n') if line.startswith(('pax-install: ', 'usage: pax-install'))]
    want = 'pax-install: refused: no usable install allow-list ('
    assert len(lines) == 3 and lines[0].startswith(want) and lines[1].startswith('usage: ') and lines[2].startswith(want), lines
    return 'a review alone, the word for another review and a typed line are refused'


def person_bound(label, allow, reason):
    there, (stick2, *_rest) = stick_for(label, CHOICES + AGREED.format(disk='vda', id=review_id()), allow)
    before = D['sha'](two)
    text = boot(there, stick2, [(two, 'SCREEN-DATA')])
    assert D['sha'](two) == before, 'the disk was written'
    can = {r['disk']: r['can'] for r in records(text) if r['record'] == 'disk'}
    assert can == {'vda': False, 'sda': False}, can
    lines = said(text)
    assert len(lines) == 1 and lines[0].startswith('pax-install: refused: ') and reason in lines[0], lines
    return lines[0]


def person_listed():
    return person_bound('listed', SHIPPED + 'model= serial=SCREEN-OTHER\n', 'not on the install allow-list: /dev/vda')


def person_damaged():
    return person_bound('damaged-list', SHIPPED + 'serial=SCREEN-DATA\n', 'the list refuses every disk')


def person_serial():
    # No serial number: the id is another one, so it is asked for first.
    there, (stick2, *_rest) = stick_for('no-serial', REVIEW.format(disk='vda'), SHIPPED)
    text = boot(there, stick2, [(two, None)])
    got = [r for r in records(text) if r['record'] == 'review']
    assert len(got) == 1 and got[0]['confirm'] == 'person' and got[0]['id'] != review_id(), said(text)
    agreed = AGREED.format(disk='vda', id=got[0]['id'])
    target, first, second = (work / f'no-serial-{n}.img' for n in 'abc')
    for path in (target, first, second):
        shutil.copyfile(pristine, path)
    there, (stick2, *_rest) = stick_for('no-serial-install', agreed, SHIPPED)
    text = boot(there, stick2, [(target, None)])
    assert any(line.startswith(DONE) for line in text.split('\n')), f'the install did not finish: {said(text)}'
    there, (stick2, *_rest) = stick_for('no-serial-twin', agreed, SHIPPED)
    before = D['sha'](first), D['sha'](second)
    text = boot(there, stick2, [(first, None), (second, None)])
    assert (D['sha'](first), D['sha'](second)) == before, 'a disk was written'
    assert any('cannot be told apart' in line for line in said(text)), said(text)
    return 'one is installed after the person agreed; of two that look alike neither is written'


def five(there):
    """Five disks that differ, in the order they are attached; PAX takes four virtio disks, so the last is an NVMe one."""
    images = []
    for n in range(5):
        path = work / f'{there}-{n}.img'
        shutil.copyfile(pristine, path)
        with path.open('r+b') as f:
            f.seek(200 * MIB)
            f.write(f'disk {n}\n'.encode())
        images.append(path)
    return images


def many_five():
    names_ = ['vda', 'vdb', 'vdc', 'vdd', 'nvme0n1']
    images = five('five')
    drives = [(image, f'MANY-{n}') for n, image in enumerate(images[:4])]
    nvme = ('--nvme', f'{images[4]};serial=MANY-4')
    there, (stick2, *_rest) = stick_for('five-review', CHOICES + ''.join(REVIEW.format(disk=d) for d in names_), SHIPPED)
    before = [D['sha'](p) for p in images]
    text = boot(there, stick2, drives, nvme)
    assert [D['sha'](p) for p in images] == before, 'a review wrote to a disk'
    can = {r['disk']: r['can'] for r in records(text) if r['record'] == 'disk' and 'can' in r}
    assert can == {**dict.fromkeys(names_, True), 'sda': False}, can
    ids = [r['id'] for r in records(text) if r['record'] == 'review']
    assert len(set(ids)) == 5, f'{len(set(ids))} reviews: {said(text)}'
    reviewed['five'] = ids
    there, (stick2, *_rest) = stick_for('five-install', AGREED.format(disk=names_[4], id=ids[4]), SHIPPED)
    text = boot(there, stick2, drives, nvme)
    after = [D['sha'](p) for p in images]
    assert after[:4] == before[:4], f'another disk was written: {[n for n, a, b in zip(names_, before, after) if a != b]}'
    assert any(line.startswith(DONE) for line in text.split('\n')), f'the install did not finish: {said(text)}'
    assert after[4] != before[4], 'the picked disk was not written'
    return 'each of five can be picked; the fifth is installed on, the other four are the same byte for byte'


def many_moved():
    assert 'five' in reviewed, 'the five disks were not reviewed'
    images = five('five-moved')
    # The third disk has the first one's name now, and the first one the second's.
    order = [2, 0, 1, 3]
    drives = [(images[n], f'MANY-{n}') for n in order]
    there, (stick2, *_rest) = stick_for('five-moved', AGREED.format(disk='vda', id=reviewed['five'][0]), SHIPPED)
    before = [D['sha'](p) for p in images]
    text = boot(there, stick2, drives, ('--nvme', f'{images[4]};serial=MANY-4'))
    assert [D['sha'](p) for p in images] == before, 'a disk was written'
    assert any('is now /dev/vdb' in line for line in said(text)), said(text)
    return said(text)[0]


def many_alike():
    first, second, third = (work / f'alike-{n}.img' for n in 'abc')
    for path in (first, second, third):
        shutil.copyfile(pristine, path)
    drives = [(first, 'MANY-SAME'), (second, 'MANY-SAME'), (third, 'MANY-OTHER')]
    there, (stick2, *_rest) = stick_for('alike-review', REVIEW.format(disk='vda') + REVIEW.format(disk='vdc'), SHIPPED)
    ids = [r['id'] for r in records(boot(there, stick2, drives)) if r['record'] == 'review']
    assert len(ids) == 2, ids
    there, (stick2, *_rest) = stick_for('alike-install', ''.join(
        AGREED.format(disk=d, id=i) for d, i in (('vda', ids[0]), ('vdb', ids[0]), ('vdc', ids[1]))), SHIPPED)
    before = D['sha'](first), D['sha'](second)
    text = boot(there, stick2, drives)
    assert (D['sha'](first), D['sha'](second)) == before, 'one of the two was written'
    assert sum('cannot be told apart' in line for line in said(text)) == 2, said(text)
    assert any(line.startswith(DONE) for line in text.split('\n')), f'the third was not installed on: {said(text)}'
    return 'neither of two that look alike is written; the third is installed on'


row('I-review-choices', choices)
row('I-review-list', listed)
row('I-review-starts', starts)
row('I-review-names', names)
row('I-review-writes', writes)
row('I-review-stick', stick_writes)
row('I-review-moved', moved)
row('I-review-changed', changed)
row('I-review-twin', twin)
row('I-progress-file', progress_file)
row('I-progress-moved', progress_moved)
row('I-progress-twin', progress_twin)
row('I-progress-taken', progress_taken)
row('I-person-plain', person_plain)
row('I-person-unsaid', person_unsaid)
row('I-person-listed', person_listed)
row('I-person-damaged', person_damaged)
row('I-person-serial', person_serial)
row('I-many-five', many_five)
row('I-many-moved', many_moved)
row('I-many-alike', many_alike)
row('I-review-refused-disk', refused_disk)
row('I-review-refused-plan', refused_plan)
sys.exit(1 if failures else 0)
