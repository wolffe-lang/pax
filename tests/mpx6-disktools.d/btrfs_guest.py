#!/usr/bin/env python3
"""`paxbtrfs list` on PAX: btrfs_guest.py fixture|digests|check|selftest DIR [PROGRAMS MKFS_BTRFS]

fixture: DIR/a.img, a volume on a whole disk; DIR/b.img, a disk with a volume in its first partition; DIR/want, the list.
check: DIR/serial.log against them. B-PAX: the lists, a disk with no volume, no write and no flush. B-HELD: a disk held
by an exclusive open, and a partition whose disk is held, are refused as in use.
"""
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import btrfs

FIRST = 2048
RUNS = ['/bin/paxbtrfs list /dev/vda', '/bin/paxbtrfs list /dev/vdb1', '/bin/paxbtrfs list --nologreplay /dev/vda', '/bin/paxbtrfs list /dev/vdb',
        '/bin/heldopen /dev/vda /bin/paxbtrfs list /dev/vda', '/bin/heldopen /dev/vdb /bin/paxbtrfs list /dev/vdb1']


def fixture(d, programs, mkfs):
    r = btrfs.Rows('none', d / 'made', mkfs)
    r.work.mkdir(parents=True)
    made = r.subvols()
    size = made.stat().st_size
    made.rename(d / 'a.img')
    b = d / 'b.img'
    subprocess.run([str(programs / 'paxgpt'), '--seed', 'btrfs-guest', '--size', f'{(size >> 20) + 2}M', str(b),
                    f'1:linux:{FIRST}:{FIRST + size // 512 - 1}:volume'], check=True, stdout=subprocess.DEVNULL)
    with open(d / 'a.img', 'rb') as f, open(b, 'r+b') as g:
        while c := f.read(1 << 20):
            at = f.tell() - len(c) + FIRST * 512
            if c != bytes(len(c)):
                g.seek(at)
                g.write(c)
    (d / 'want').write_bytes(btrfs.listing(btrfs.Image(d / 'a.img').subvolumes()))
    (d / 'run').write_text(''.join(x + '\n' for x in RUNS))


def digests(d):
    for n in ('a.img', 'b.img'):
        print(n, btrfs.sha(d / n))


def verdicts(log, want):
    """[(row, None or why it is red)] from the serial log's bytes."""
    log = log.replace(b'\r', b'')
    parts = re.split(rb'^run (\d+): (.*)$', log, flags=re.M)
    runs = {int(parts[i]): (parts[i + 1].decode(), parts[i + 2]) for i in range(1, len(parts) - 2, 3)}

    def pax():
        for k, (cmd, text) in runs.items():
            if k <= len(RUNS) and cmd != RUNS[k - 1]:
                return f'run {k} is {cmd}'
        if len(runs) < len(RUNS):
            return f'{len(runs)} of {len(RUNS)} runs'
        for k in (1, 2, 3):
            got = b''.join(x + b'\n' for x in runs[k][1].split(b'\n') if re.match(rb'ID FLAGS PATH$|\d+ \S+ /', x))
            if got != want or b' exit_group 0 ' not in runs[k][1]:
                return f'{runs[k][0]}: {got!r}'
        if b'paxbtrfs: /dev/vdb: no btrfs superblock\n' not in runs[4][1]:
            return f'{runs[4][0]}: {runs[4][1][:200]!r}'
        for disk in (b'vda', b'vdb'):
            m = re.search(rb'^block: ' + disk + rb': (\d+) reads \(\d+ sectors\), (\d+) writes \((\d+) sectors\), (\d+) flushes, (\d+) errors', log, re.M)
            if not m or int(m.group(1)) == 0 or any(int(m.group(i)) for i in (2, 3, 4, 5)):
                return f'{disk.decode()}: {m.group(0) if m else "no line of its reads and writes"}'
        return None

    def held():
        for k, disk in ((5, b'/dev/vda'), (6, b'/dev/vdb1')):
            if k not in runs or b'paxbtrfs: ' + disk + b': is in use\n' not in runs[k][1] or b' exit_group 1 ' not in runs[k][1]:
                return f'{RUNS[k - 1]}: {runs[k][1][:300] if k in runs else "not run"!r}'
        return None
    return [('B-PAX', pax()), ('B-HELD', held())]


def check(d):
    red = 0
    for row, why in verdicts((d / 'serial.log').read_bytes(), (d / 'want').read_bytes()):
        print(f'PASS {row}' if why is None else f'FAIL {row}: {why}')
        red |= why is not None
    return red


def selftest():
    """A made-up log that is right, and one fault at a time."""
    want = b'ID FLAGS PATH\n5 - /\n256 default /sub1\n'
    end = b'user: paxbtrfs pid 2 exit_group %d after 3 runs\n'
    body = [want + end % 0] * 3 + [b'paxbtrfs: /dev/vdb: no btrfs superblock\n' + end % 1, b'paxbtrfs: /dev/vda: is in use\n' + end % 1,
                                   b'paxbtrfs: /dev/vdb1: is in use\n' + end % 1]
    books = b''.join(b'block: %s: 7 reads (99 sectors), 0 writes (0 sectors), 0 flushes, 0 errors, 0 refused\n' % x for x in (b'vda', b'vdb'))
    good = b''.join(b'run %d: %s\n' % (i + 1, c.encode()) + t for i, (c, t) in enumerate(zip(RUNS, body))) + b'run: 6 commands\n' + books
    good = good.replace(b'\n', b'\r\n')

    def red(log):
        return [r for r, why in verdicts(log, want) if why]
    cases = [(good, []), (good.replace(b'256 default /sub1', b'256 - /sub1', 1), ['B-PAX']), (good.replace(b'0 writes (0', b'1 writes (8', 1), ['B-PAX']),
             (good.replace(b'0 flushes', b'1 flushes'), ['B-PAX']), (good.replace(b'/dev/vdb1: is in use', b'/dev/vdb1: cannot be opened'), ['B-HELD']),
             (good.replace(b'/dev/vda: is in use\r\n', want.replace(b'\n', b'\r\n')), ['B-HELD']), (good.replace(b'no btrfs superblock', b'is in use'), ['B-PAX']),
             (b'', ['B-PAX', 'B-HELD'])]
    for log, expect in cases:
        if red(log) != expect:
            print(f'FAIL btrfs_guest selftest: {red(log)}, not {expect}')
            return 1
    print(f'PASS btrfs_guest selftest: {len(cases)} cases')
    return 0


if __name__ == '__main__':
    mode, *rest = sys.argv[1:]
    if mode == 'selftest':
        sys.exit(selftest())
    where = Path(rest[0]).resolve()
    if mode == 'fixture':
        fixture(where, Path(rest[1]).resolve(), rest[2])
    elif mode == 'digests':
        digests(where)
    else:
        sys.exit(check(where))
