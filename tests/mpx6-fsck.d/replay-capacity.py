#!/usr/bin/env python3
"""F-journal-replay-16T: a journal replay at the largest size the capacity rows use, held to their memory bound.

    replay-capacity.py CHECKER WORK

The volume is capacity.py's 16 TiB less a block at 16 inodes a group (F-size-16T's: 4,294,967,295 blocks in
131,072 groups), made ext3 with a 64 MiB journal (16,384 blocks, mapped by 17 indirect blocks; mke2fs
allocates them, so the image stays inside the 2 GiB guard). tools/mkjournal writes one committed transaction:
a block of the last group (A1 bytes), a superblock copy with an earlier write time, and a copy of the
descriptor block holding the last group whose free block count is one too low; needs_recovery is set first.

fsck.ext2 -fy, run from peak.py under capacity.py's address-space cap, replays the log, repairs the count and
exits 1. Its peak resident set must be at most capacity.py's bound for the volume with its replay:

    the /bin/true floor + (ceil((B - first) / 8) + 80 G + 3 I L + I S + R + 32 MiB) / 1024   KiB
    R = 32 J + 16 (N + 1) + 4 K   (capacity.py's replay_bytes: the plan a replay holds through the passes)

with B blocks, G groups, I inodes a group of S bytes, L groups whose descriptors count an inode in use, J journal
blocks, N indirect blocks and K the block size. The plan, the replay term, the floor, the cap and the guard are
capacity.py's own functions, loaded from it, not copied. Then
e2fsck -fn and fsck.ext2 -fn are clean, A1 and the write time are on the disk, needs_recovery is clear and the
journal is empty. The bytes the replay read are printed beside capacity.py's read plan, not held to it.
capacity.py's F-journal-map keeps the 1 GiB journal's mapping case.
"""
import json
from pathlib import Path
import runpy
import struct
import subprocess
import sys

ROW = 'F-journal-replay-16T'
SIZE = (1 << 44) - 4096
MIB = 1 << 20

checker, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
here = Path(__file__).resolve().parent
repo = here.parents[1]
argv, sys.argv = sys.argv, [str(here / 'capacity.py'), str(checker), str(work)]
cap = runpy.run_path(str(here / 'capacity.py'), run_name='replay_capacity')
sys.argv = argv


def u32(path, at):
    return struct.unpack('<I', cap['read'](path, at, 4))[0]


def main():
    image = work / (ROW + '.img')
    try:
        cap['need_space'](image, SIZE, 'small')
        made = cap['make'](image, SIZE, True, 'small', 64)
        g, p = cap['geometry'](image), cap['plan'](image)
        assert (g['blocks'], g['groups'], g['first']) == (SIZE // 4096, 131072, 0), ('geometry', g)
        assert (p['journal_blocks'], p['journal_indirect']) == (16384, 17), ('the journal', p)
        es, _, esec, eout = cap['oracle'](ROW + '.e2fsck-fresh', ['-fn', image])
        assert es == 0, ('e2fsck -fn on the fresh volume', es, eout[-400:])
        api = runpy.run_path(str(repo / 'tools/mkjournal'), run_name='replay_capacity_mkjournal')
        v = api['Vol'](str(image), 0)
        try:
            last = g['groups'] - 1
            b = g['blocks'] - 4
            bb = u32(image, 4096 + last * 32)
            assert not v.block(bb)[(b - last * g['bpg']) // 8] >> ((b - last * g['bpg']) % 8) & 1, ('B in use', b)
            assert b not in v.map + v.inds, ('B is the journal\'s', b)
            jsb = v.map[0]
        finally:
            v.f.close()
        gdb, off = 1 + last * 32 // 4096, last * 32 % 4096
        count = struct.unpack('<H', cap['read'](image, gdb * 4096 + off + 12, 2))[0]
        assert count > 0, ('no free block in the last group',)
        wtime = cap['EPOCH'] - 100
        spec = work / (ROW + '.spec')
        spec.write_text('\n'.join(['start 1 1', 'recover', 'tx', f'write {b} a1',
                                   f'patch 0 1072 {wtime.to_bytes(4, "little").hex()}',
                                   f'patch {gdb} {off + 12} {(count - 1).to_bytes(2, "little").hex()}',
                                   'commit']) + '\n')
        m = subprocess.run([sys.executable, '-I', str(repo / 'tools/mkjournal'), str(image), str(spec)],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (work / (ROW + '.mkjournal.log')).write_bytes(m.stdout)
        assert m.returncode == 0, ('mkjournal', m.stdout[-400:])
        cap['guard'](image, 'mkjournal')
        ys, ypeak, ysec, yout, yread = cap['measured'](ROW + '.wolf-y', cap['cap_for'](g), [checker, '-fy', image],
                                                       reads=True)
        cap['guard'](image, 'fsck.ext2 -fy')
        assert ys == 1, ('fsck.ext2 -fy', ys, yout[-600:])
        assert b'Journal recovery complete' in yout, ('no replay reported', yout[-600:])
        assert f'Group {last}: summary field 12 should be {count}'.encode() in yout, ('no repair of the count',
                                                                                     yout[-600:])
        replay = cap['replay_bytes'](p, 4096)
        limit = cap['floor']() + (p['state_bytes'] + replay + 32 * MIB) // 1024
        assert ypeak <= limit, ('peak', ypeak, 'KiB over', limit, p)
        ev = cap['run'](['e2fsck', '-fn', image])
        (work / (ROW + '.e2fsck-after.log')).write_bytes(ev.stdout)
        assert ev.returncode == 0, ('e2fsck -fn after the replay', ev.returncode, ev.stdout[-600:])
        again = cap['run']([checker, '-fn', image])
        (work / (ROW + '.again.log')).write_bytes(again.stdout)
        assert again.returncode == 0 and cap['CLEAN'] in again.stdout, ('fsck.ext2 -fn after', again.returncode,
                                                                         again.stdout[-400:])
        assert cap['read'](image, b * 4096, 4096) == bytes([0xa1]) * 4096, ('A1 is not on the disk',)
        assert u32(image, 1024 + 48) == wtime, ('the logged write time is not on the disk',)
        assert not u32(image, 1024 + 96) & 4, ('needs_recovery still set',)
        assert struct.unpack('>I', cap['read'](image, jsb * 4096 + 28, 4))[0] == 0, ('the log is not empty',)
        cap['verdict'](ROW, 'PASS', json.dumps({
            'blocks': g['blocks'], 'groups': g['groups'], 'live_groups': p['live_groups'],
            'journal_blocks': p['journal_blocks'], 'journal_indirect_blocks': p['journal_indirect'],
            'planned_bytes': p['state_bytes'], 'replay_bytes': replay, 'peak_kib': ypeak, 'floor_kib': cap['floor'](), 'limit_kib': limit,
            'read_bytes': yread, 'planned_read_bytes': p['read_bytes'], 'repair_mode_seconds': ysec,
            'e2fsck_seconds': round(esec, 3), 'mke2fs_seconds': round(made, 3),
            'allocated_bytes': cap['allocated'](image)}))
    except Exception as e:  # every failure is this row's FAIL, never a silent stop
        cap['verdict'](ROW, 'FAIL', repr(e)[:600])
    finally:
        image.unlink(missing_ok=True)
    return 0 if cap['verdicts'].get(ROW) == ['PASS'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
