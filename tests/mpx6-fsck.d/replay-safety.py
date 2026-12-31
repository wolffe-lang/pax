#!/usr/bin/env python3
"""Journal replay safety: a refusal writes nothing, and an accepted replay is verified before it is reported.

    replay-safety.py CHECKER WORK [--ext4] [--fault-checker FSCK_FAULT]

Every image is made by this script from a fresh mke2fs volume that e2fsck -fn finds clean, and is damaged
only through its log (tools/mkjournal), except invalid-gdt, whose descriptor is changed in place. Each log
first commits an ordinary write of A1 bytes to a free block B near the end of the volume, so a guard that
looks only at a transaction's last tag cannot pass. needs_recovery is set before any copy of the superblock
is logged, as a mounted volume's copies carry it.

e2fsck is a program run here, never read. It is the reference that each fresh volume is clean and the
independent recheck after a replay the checker accepts. On the damaged logs its -fn and -fy statuses are
logged, not required: it may replay, repair or remove the journal where this checker refuses.

Refusal rows. The checker's -fp and -fy, each on its own copy, exit with the row's status (4, unsupported; 8
for invalid-gdt), print the reason, never print "Journal recovery complete", and leave the whole image,
length included, byte for byte as it was. Its -fn leaves the image as it was and exits 0, 4 or that status.

  self-ind           a tag whose home is the journal inode's single indirect block (#607)
  self-dind          its double indirect block (a 2048-block journal, inode 8 mapped through it)
  self-dind-leaf     the indirect block under the double indirect one
  self-node          (--ext4) the external leaf of an extent-mapped journal's tree (#607)
  layout-grow        a logged superblock whose block count grew by 4096 (#608)
  layout-feature     a logged superblock with incompat 0x80 added (#608)
  layout-bitmap      a logged descriptor block moving group 0's block bitmap by one block (#608)
  layout-inode8      a logged inode table block moving inode 8's first block by one (#608; also --ext4)
  layout-previous    layout-grow's copy in an older transaction, a valid copy of the same block after it
  layout-later-group a logged descriptor block moving the last group's inode table (a four-group volume)
  late-orphan        a logged superblock whose orphan list names a file with a name, one that waits to be cut to its
                     size: the replayed volume's list is refused
  late-pass          a logged inode table block giving the root a fragment address: pass 1 refuses
  over-budget        a descriptor declaring more tags than the log has blocks left before it wraps onto its
                     own start: more than the journal holds, the only bound on a replay's plan
  invalid-gdt        no log: group 0's block bitmap is its inode bitmap; named as such, exit 8

Controls, which hold before and after the change:
  mutable            logged superblock, descriptor and inode table blocks changing only a write time and a
                     neighbouring inode's change time: replayed (exit 0 or 1), the logged bytes are on the
                     disk, then e2fsck -fn and the checker's -fn are clean (also --ext4)
  at-budget          the largest log the 1,024-block journal holds (1,018 tags in 1,022 of its 1,023 log
                     blocks, homes B-1017 to B): replayed, then clean
  replay-repair      the fault rows' log with the shipped checker: replayed, then the free block count the
                     logged superblock left wrong is repaired (exit 1), then clean

Fault rows (--fault-checker, ext3 only; fault-build.py). The log writes A1 to B, A2 to B+1 and a superblock
copy whose free block count is 0, so an ordinary repair follows the replay. A second run of the shipped
checker must then finish: exit 0 or 1, A1 and A2 on the disk, e2fsck -fn and the checker's -fn clean.
  fault-off          the fault build with no fault set: the shipped checker's status, output and bytes
  write-partial      the write of B+1 stores half of A2 and fails: exit 8, no recovery claimed, the log
                     kept (needs_recovery set, journal start 1)
  write-dropped      the write of B+1 is lost but reported done: exit 8, as the read-back finds it, no
                     recovery claimed, the log kept
  power-cut          the process ends at the final clean mark (exit 73): no recovery claimed; the replay is
                     on the disk, the log consumed (needs_recovery clear, journal start 0), the volume not
                     marked clean

Each row prints one line, `PASS journal-<row>: {json}` or `FAIL ...` (journal-ext4-<row> with --ext4). A FAIL
names in `why` what failed: setup (the row's image could not be made as described), lost (a second run
could not finish the replay), written (-fp or -fy changed a refused image), claimed (recovery reported),
unnamed (no reason), status, report-only (-fn changed the image or its status), state (what an
interrupted run left), retry, verify. WORK/results.json holds every row. The ext3 run keeps
WORK/self-ind.img and WORK/self-ind.sha256 for the guest row, pax-replay-safety.py.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import runpy
import shutil
import struct
import subprocess
import sys
import time

CLAIM = b'Journal recovery complete'
OVERWRITES = b'journal tag overwrites journal'
LAYOUT = b"changes the volume's layout"
CAPACITY = b'journal replay capacity'
# The checker's clock (E2FSPROGS_FAKE_TIME): one value for every run, so two runs can be compared byte for byte,
# and not in the future for e2fsck, which runs on the real clock as mke2fs did.
NOW = int(time.time())
A1, A2 = 'a1', 'a2'
EXT3 = ['self-ind', 'layout-grow', 'layout-feature', 'layout-bitmap', 'layout-inode8', 'layout-previous',
        'late-orphan', 'late-pass', 'over-budget', 'at-budget', 'invalid-gdt', 'mutable', 'self-dind',
        'self-dind-leaf', 'layout-later-group', 'replay-repair']
FAULTS = ['fault-off', 'write-partial', 'write-dropped', 'power-cut']
EXT4 = ['self-node', 'layout-inode8', 'mutable']


def le(n, width=4):
    return n.to_bytes(width, 'little').hex()


def word(b, at):
    return struct.unpack_from('<I', b, at)[0]


class Rows:
    def __init__(self, a):
        self.a = a
        self.root = Path(__file__).resolve().parents[2]
        self.work = a.work
        self.prefix = 'journal-ext4-' if a.ext4 else 'journal-'
        self.results = []
        self.api = runpy.run_path(str(self.root / 'tools/mkjournal'), run_name='replay_safety_mkjournal')
        self.corpus = runpy.run_path(str(Path(__file__).with_name('journal.py')), run_name='replay_safety_journal')

    def invoke(self, name, argv, fault=None, checker=False):
        env = {k: v for k, v in os.environ.items() if k != 'FSCK_TEST_FAULT'}
        env['LC_ALL'] = 'C'
        if checker:
            env['E2FSPROGS_FAKE_TIME'] = str(NOW)
        if fault:
            env['FSCK_TEST_FAULT'] = fault
        p = subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        (self.work / (name + '.log')).write_bytes(p.stdout)
        return p

    def checker(self, name, mode, image, program=None, fault=None):
        return self.invoke(name, [program or self.a.checker, '-' + mode, image], fault=fault, checker=True)

    def verdict(self, name, why, **fields):
        ok = not why
        row = {'case': self.prefix + name, 'pass': ok, 'why': sorted(why), **fields}
        self.results.append(row)
        print(('PASS ' if ok else 'FAIL ') + self.prefix + name + ': ' + json.dumps(row), flush=True)

    def row(self, name, body):
        """Run one row; anything that stops it before its verdict is its setup failure, never a silent stop."""
        try:
            body()
        except Exception as e:
            self.verdict(name, {'setup'}, error=repr(e)[:600])
        finally:
            for p in self.work.glob(name + '.*.img'):
                p.unlink()

    # Fixtures.

    def clean(self, path):
        p = self.invoke(path.stem + '.e2fsck-fresh', ['e2fsck', '-fn', path])
        assert p.returncode == 0, ('e2fsck -fn on the fresh volume', path.name, p.returncode, p.stdout[-600:])

    def volume(self, path):
        return self.api['Vol'](str(path), 0)

    def free(self, path, blocks):
        """Every block in BLOCKS is clear in its group's block bitmap, and none is the journal's."""
        v = self.volume(path)
        try:
            bpg = word(v.sb, 32)
            for n in blocks:
                g = (n - v.first) // bpg
                bb = word(v.block(v.first + 1 + g * 32 // v.bs), g * 32 % v.bs)
                i = n - v.first - g * bpg
                assert not v.block(bb)[i // 8] >> (i % 8) & 1, ('block in use', path.name, n)
                assert n not in v.map + v.inds + v.nodes, ('a journal block', path.name, n)
        finally:
            v.f.close()

    def mkfs(self, name, *args):
        path = self.work / (name + '.img')
        with path.open('wb') as f:
            f.truncate(32 * 1024 * 1024)
        p = self.invoke(name + '.mke2fs', ['mke2fs', '-q', '-F', '-t', 'ext3', '-b', '4096', *args, path, '8192'])
        assert p.returncode == 0, ('mke2fs', name, p.stdout[-400:])
        return path

    def logged(self, name, src, transactions, recover=True):
        """A copy of SRC whose log holds TRANSACTIONS (lists of mkjournal lines), the first beginning with A1's
        write to B: WORK/<name>.case.img."""
        image = self.work / (name + '.case.img')
        shutil.copyfile(src, image)
        lines = ['start 1 1'] + (['recover'] if recover else [])
        for k, tx in enumerate(transactions):
            lines += ['tx'] + ([f'write {self.b} {A1}'] if k == 0 else []) + list(tx) + ['commit']
        spec = self.work / (name + '.spec')
        spec.write_text('\n'.join(lines) + '\n')
        p = self.invoke(name + '.mkjournal', [sys.executable, '-I', self.root / 'tools/mkjournal', image, spec])
        assert p.returncode == 0, ('mkjournal', name, p.stdout[-400:])
        return image

    def external_leaf(self, path):
        """Remap a fresh 32 MiB ext3 volume's journal (one indirect block) as a depth-one extent tree whose leaf
        is that block: logical blocks 1 to 6 are permuted so the tree needs eight extents, more than the inode's
        four, and the extent feature is set. No block is allocated or freed, so no count changes."""
        v = self.volume(path)
        try:
            assert len(v.inds) == 1 and len(v.map) == 1024 and v.bs == 4096, ('journal shape', len(v.inds), len(v.map))
            order = v.map[:]
            order[1:7] = reversed(order[1:7])
            runs = []
            for i, p in enumerate(order):
                if not runs or p != order[i - 1] + 1:
                    runs.append([i, 1, 0, p])
                else:
                    runs[-1][1] += 1
            maximum = (v.bs - 12) // 12
            assert 4 < len(runs) <= maximum, ('extents', len(runs))
            leaf = struct.pack('<HHHHI', 0xf30a, len(runs), maximum, 0, 0)
            leaf += b''.join(struct.pack('<IHHI', *r) for r in runs)
            v.put(v.inds[0], leaf.ljust(v.bs, b'\0'))
            root = struct.pack('<HHHHIIIHH', 0xf30a, 1, 4, 1, 0, 0, v.inds[0], 0, 0).ljust(60, b'\0')
            raw = v.inode(v.jino)
            at = word(v.block(v.first + 1), 8) * v.bs + (v.jino - 1) * v.isize
            v.write_at(at + 32, struct.pack('<I', word(raw, 32) | 0x80000))
            v.write_at(at + 40, root)
            v.write_at(1024 + 96, struct.pack('<I', word(v.sb, 96) | 0x40))
            if v.sb[253] == 1:  # s_jnl_backup_type: the superblock's copy of the journal inode's i_block
                v.write_at(1024 + 268, root)
        finally:
            v.f.close()

    # Row shapes.

    def refusal(self, name, image, reason, status=4):
        before = image.read_bytes()
        ref = self.work / (name + '.oracle.img')
        oracle = {}
        for m in ('fn', 'fy'):
            shutil.copyfile(image, ref)
            oracle[m] = self.invoke(name + '.e2fsck-' + m, ['e2fsck', '-' + m, ref]).returncode
        modes, why = {}, set()
        for m in ('fn', 'fp', 'fy'):
            copy = self.work / (name + '.' + m + '.img')
            shutil.copyfile(image, copy)
            p = self.checker(name + '.' + m, m, copy)
            intact = copy.read_bytes() == before
            named, claimed = reason in p.stdout, CLAIM in p.stdout
            modes[m] = {'status': p.returncode, 'intact': intact, 'named': named, 'claimed': claimed}
            if m == 'fn':
                if not intact or p.returncode not in (0, 4, status):
                    why.add('report-only')
                continue
            if not intact:
                why.add('written')
            if claimed:
                why.add('claimed')
            if not named:
                why.add('unnamed')
            if p.returncode != status:
                why.add('status')
        self.verdict(name, why, status=status, reason=reason.decode(), modes=modes, e2fsck=oracle, bytes=len(before))

    def accepted(self, name, image, expect, statuses=(0, 1), program=None):
        """The checker's -fy replays IMAGE's log; EXPECT maps byte offsets to the bytes then on the disk."""
        p = self.checker(name + '.fy', 'fy', image, program)
        why = set()
        if p.returncode not in statuses:
            why.add('status')
        data = image.read_bytes()
        landed = {str(at): data[at:at + len(b)] == b for at, b in expect.items()}
        if not all(landed.values()):
            why.add('lost')
        after = self.invoke(name + '.e2fsck-after', ['e2fsck', '-fn', image])
        again = self.checker(name + '.again', 'fn', image, program)
        if after.returncode != 0 or again.returncode != 0:
            why.add('verify')
        self.verdict(name, why, status=p.returncode, landed=landed, verify=[after.returncode, again.returncode])

    def state(self, data):
        """What the disk says of the log: needs_recovery, the journal superblock's start, the volume's state."""
        js = struct.unpack_from('>I', data, self.jsb * 4096 + 28)[0]
        return {'recover': bool(word(data, 1120) & 4), 'start': js, 'clean': struct.unpack_from('<H', data, 1082)[0]}

    def fault(self, name, image, fault, witness):
        """FSCK_FAULT -fy with FAULT, then the shipped checker's -fy once more. WITNESS(seen) says whether what the
        interrupted run left (its status, B, B+1 and the state() of the log) is what it must have left."""
        before = image.read_bytes()
        first = self.checker(name + '.fy', 'fy', image, self.a.fault_checker, fault)
        data = image.read_bytes()
        why = set()
        seen = self.state(data)
        seen['status'] = first.returncode
        seen['b'] = 'a1' if data[self.b * 4096:(self.b + 1) * 4096] == bytes([0xa1]) * 4096 else 'other'
        b1 = data[(self.b + 1) * 4096:(self.b + 2) * 4096]
        seen['b1'] = ('a2' if b1 == bytes([0xa2]) * 4096 else 'half' if b1 == bytes([0xa2]) * 2048 +
                      before[(self.b + 1) * 4096 + 2048:(self.b + 2) * 4096] else
                      'old' if b1 == before[(self.b + 1) * 4096:(self.b + 2) * 4096] else 'other')
        if CLAIM in first.stdout:
            why.add('claimed')
        if not witness(seen):
            why.add('state')
        retry = self.checker(name + '.retry', 'fy', image)
        if retry.returncode not in (0, 1):
            why.add('retry')
        data = image.read_bytes()
        complete = (data[self.b * 4096:(self.b + 1) * 4096] == bytes([0xa1]) * 4096 and
                    data[(self.b + 1) * 4096:(self.b + 2) * 4096] == bytes([0xa2]) * 4096)
        if not complete:
            why.add('lost')
        after = self.invoke(name + '.e2fsck-after', ['e2fsck', '-fn', image])
        again = self.checker(name + '.again', 'fn', image)
        if after.returncode != 0 or again.returncode != 0:
            why.add('verify')
        self.verdict(name, why, fault=fault, left=seen, retry=retry.returncode, complete=complete,
                     verify=[after.returncode, again.returncode])

    # The rows.

    def ext3(self):
        a = self.a
        base = self.corpus['make_base'](self.work, False)
        self.clean(base)
        v = self.volume(base)
        bs, blocks = v.bs, base.stat().st_size // v.bs
        assert (bs, blocks, v.jino, len(v.inds)) == (4096, 8192, 8, 1), ('base', bs, blocks, v.jino, len(v.inds))
        gdt, sb = v.block(1), v.sb
        itable = word(gdt, 8)
        self.jsb = v.map[0]
        first8 = word(v.block(itable), 7 * v.isize + 40)  # inode 8's i_block[0]
        isize = v.isize
        v.f.close()
        self.b = blocks - 4
        self.free(base, [self.b, self.b + 1])
        grow = f'patch 0 1028 {le(blocks + 4096)}'
        mutable = f'patch 0 1072 {le(NOW - 100)}'
        layout = [
            ('layout-grow', [[grow]]),
            ('layout-feature', [[f'patch 0 1120 {le(word(sb, 96) | 0x80 | 0x4)}']]),
            ('layout-bitmap', [[f'patch 1 0 {le(word(gdt, 0) + 1)}']]),
            ('layout-inode8', [[f'patch {itable} {7 * isize + 40} {le(self.jsb + 1)}']]),
            ('layout-previous', [[grow], [mutable]]),
        ]

        def self_ind():
            image = self.logged('self-ind', base, [['write jind:0 ee']])
            shutil.copyfile(image, self.work / 'self-ind.img')
            (self.work / 'self-ind.sha256').write_text(hashlib.sha256(image.read_bytes()).hexdigest() + '\n')
            self.refusal('self-ind', image, OVERWRITES)
        self.row('self-ind', self_ind)

        def layout_row(name, txs):
            if name == 'layout-inode8':
                assert first8 == self.jsb, ("inode 8's first block is not the journal superblock", first8, self.jsb)
            self.refusal(name, self.logged(name, base, txs), LAYOUT)
        for name, txs in layout:
            self.row(name, lambda name=name, txs=txs: layout_row(name, txs))
        def late_orphan():
            v = self.volume(base)
            try:  # the first file (mode 0100000) with a name past the reserved inodes
                ino = next(n for n in range(12, 200) if (lambda i: struct.unpack_from('<H', i)[0] & 0xf000 == 0x8000 and
                           struct.unpack_from('<H', i, 26)[0])(v.block(itable + (n - 1) * isize // bs)[(n - 1) * isize % bs:]))
            finally:
                v.f.close()
            self.refusal('late-orphan', self.logged('late-orphan', base, [[f'patch 0 1256 {le(ino)}']]), b'waits to be cut to its size')
        self.row('late-orphan', late_orphan)
        # The root's i_faddr: pass 1 refuses it; inode 8's bytes in the same block are unchanged.
        self.row('late-pass', lambda: self.refusal(
            'late-pass', self.logged('late-pass', base, [[f'patch {itable} {isize + 112} 01000000']]),
            b'fragment address'))
        # The journal's own size is the plan's only bound: 1,018 tags fill its log (three descriptors and a
        # commit, 1,022 blocks); the block after them is the terminator mkjournal writes.
        full = [f'writes {self.b - 1017} 1017 a3']

        def full_log(name):
            image = self.logged(name, base, [full])
            v = self.volume(image)
            try:
                count, first = struct.unpack_from('>II', v.jblock(0), 16)
                assert (count, first) == (1024, 1), ('journal', count, first)
                d2 = v.jblock(1 + 509 + 509)
                assert struct.unpack_from('>II', d2, 0) == (0xc03b3998, 1), ('third descriptor',)
            finally:
                v.f.close()
            self.free(base, range(self.b - 1017, self.b))
            return image

        def over_budget():
            # The third descriptor (log block 1,019) declares 508 tags where 4 blocks are left before the log
            # wraps onto its own start: the walk passes the journal's 1,023 log blocks at the fifth tag.
            image = full_log('over-budget')
            v = self.volume(image)
            try:
                d = bytearray(v.jblock(1019))
                uuid = bytes(d[20:36])
                d[12:] = bytes(len(d) - 12)
                at = 12
                for k in range(508):
                    flags = (0 if k == 0 else 2) | (8 if k == 507 else 0)
                    struct.pack_into('>IHH', d, at, self.b, 0, flags)
                    at += 8
                    if k == 0:
                        d[at:at + 16] = uuid
                        at += 16
                v.jput(1019, bytes(d))
            finally:
                v.f.close()
            self.refusal('over-budget', image, CAPACITY)
        self.row('over-budget', over_budget)
        self.row('at-budget', lambda: self.accepted('at-budget', full_log('at-budget'), {
            self.b * bs: bytes([0xa1]) * bs, (self.b - 1017) * bs: bytes([0xa3]) * bs,
            (self.b - 1) * bs: bytes([0xa3]) * bs}))

        def invalid_gdt():
            image = self.work / 'invalid-gdt.case.img'
            shutil.copyfile(base, image)
            with image.open('r+b') as f:
                f.seek(bs)
                f.write(gdt[4:8])
            self.refusal('invalid-gdt', image, b'invalid: group 0', 8)
        self.row('invalid-gdt', invalid_gdt)
        self.row('mutable', lambda: self.accepted('mutable', self.logged('mutable', base, [[
            mutable, f'patch 1 12 {gdt[12:14].hex()}', f'patch {itable} {isize + 12} {le(NOW - 100)}']]),
            {self.b * bs: bytes([0xa1]) * bs, 1072: bytes.fromhex(le(NOW - 100)),
             itable * bs + isize + 12: bytes.fromhex(le(NOW - 100))}))

        # Four groups of 2048 blocks and a 2048-block journal, mapped through its double indirect block.
        def multi_rows():
            multi = self.mkfs('multi', '-g', '2048', '-J', 'size=8')
            self.clean(multi)
            m = self.volume(multi)
            groups = (word(m.sb, 4) - m.first + word(m.sb, 32) - 1) // word(m.sb, 32)
            assert (len(m.map), len(m.inds), groups) == (2048, 3, 4), ('multi', len(m.map), len(m.inds), groups)
            table3 = word(m.block(1), 3 * 32 + 8)
            m.f.close()
            self.free(multi, [self.b])
            return multi, table3
        made = {}

        def multi(name, txs, reason):
            if 'multi' not in made:
                made['multi'] = multi_rows()
            self.refusal(name, self.logged(name, made['multi'][0], txs(made['multi'][1])), reason)
        self.row('self-dind', lambda: multi('self-dind', lambda t: [['write jind:1 ee']], OVERWRITES))
        self.row('self-dind-leaf', lambda: multi('self-dind-leaf', lambda t: [['write jind:LAST ee']], OVERWRITES))
        self.row('layout-later-group', lambda: multi(
            'layout-later-group', lambda t: [[f'patch 1 {3 * 32 + 8} {le(t + 1)}']], LAYOUT))

        # The fault rows' log: A1 to B, A2 to B+1, and a superblock copy whose free block count is 0.
        def faulty():
            return self.logged('fault', base, [[f'write {self.b + 1} {A2}', 'patch 0 1036 00000000']])
        self.row('replay-repair', lambda: self.accepted(
            'replay-repair', faulty(), {self.b * bs: bytes([0xa1]) * bs, (self.b + 1) * bs: bytes([0xa2]) * bs},
            statuses=(1,)))
        if a.fault_checker:
            def fault_off():
                image = faulty()
                other = self.work / 'fault-off.shipped.img'
                shutil.copyfile(image, other)
                p = self.checker('fault-off.fault', 'fy', image, a.fault_checker)
                q = self.checker('fault-off.shipped', 'fy', other)
                why = set()
                if (p.returncode, p.stdout) != (q.returncode, q.stdout):
                    why.add('status')
                if image.read_bytes() != other.read_bytes():
                    why.add('state')
                self.verdict('fault-off', why, status=[p.returncode, q.returncode])
            self.row('fault-off', fault_off)
            at = (self.b + 1) * bs
            self.row('write-partial', lambda: self.fault('write-partial', faulty(), f'write-partial@{at}:{bs // 2}',
                     lambda s: s == {'status': 8, 'b': 'a1', 'b1': 'half', 'recover': True, 'start': 1,
                                     'clean': s['clean']}))
            self.row('write-dropped', lambda: self.fault('write-dropped', faulty(), f'write-dropped@{at}:{bs}',
                     lambda s: s == {'status': 8, 'b': 'a1', 'b1': 'old', 'recover': True, 'start': 1,
                                     'clean': s['clean']}))
            self.row('power-cut', lambda: self.fault('power-cut', faulty(), 'power-cut',
                     lambda s: s == {'status': 73, 'b': 'a1', 'b1': 'a2', 'recover': False, 'start': 0, 'clean': 0}))

    def ext4(self):
        base = self.corpus['make_base'](self.work, True)
        self.clean(base)
        v = self.volume(base)
        bs, blocks = v.bs, base.stat().st_size // v.bs
        assert (bs, blocks, v.jino, len(v.inds)) == (4096, 8192, 8, 0), ('base', bs, blocks, v.jino, len(v.inds))
        gdt = v.block(1)
        itable = word(gdt, 8)
        self.jsb = v.map[0]
        start = 7 * v.isize + 40 + 20  # the first extent's start, in the inode's own i_block
        first8 = word(v.block(itable), start)
        depth = struct.unpack_from('<H', v.block(itable), 7 * v.isize + 40 + 6)[0]
        isize = v.isize
        v.f.close()
        self.b = blocks - 4
        self.free(base, [self.b])

        def self_node():
            tree = self.mkfs('external')
            self.external_leaf(tree)
            self.clean(tree)
            t = self.volume(tree)
            assert len(t.nodes) == 1 and not t.inds, ('external leaf', t.nodes, t.inds)
            t.f.close()
            self.free(tree, [self.b])
            self.refusal('self-node', self.logged('self-node', tree, [['write jnode:0 ee']]), OVERWRITES)
        self.row('self-node', self_node)
        def layout_inode8():
            assert (depth, first8) == (0, self.jsb), ("inode 8's root is not one extent from the journal superblock",
                                                     depth, first8, self.jsb)
            self.refusal('layout-inode8', self.logged(
                'layout-inode8', base, [[f'patch {itable} {start} {le(self.jsb + 1)}']]), LAYOUT)
        self.row('layout-inode8', layout_inode8)
        self.row('mutable', lambda: self.accepted('mutable', self.logged('mutable', base, [[
            f'patch 0 1072 {le(NOW - 100)}', f'patch 1 12 {gdt[12:14].hex()}',
            f'patch {itable} {isize + 12} {le(NOW - 100)}']]),
            {self.b * bs: bytes([0xa1]) * bs, 1072: bytes.fromhex(le(NOW - 100)),
             itable * bs + isize + 12: bytes.fromhex(le(NOW - 100))}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('checker', type=Path)
    ap.add_argument('work', type=Path)
    ap.add_argument('--ext4', action='store_true')
    ap.add_argument('--fault-checker', type=Path, help="fault-build.py's FSCK_FAULT (ext3 only)")
    a = ap.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    rows = Rows(a)
    try:
        if a.ext4:
            rows.ext4()
        else:
            rows.ext3()
    except Exception as e:  # the base itself: every row is then unmade, and says so
        rows.verdict('base', {'setup'}, error=repr(e)[:600])
    for p in a.work.glob('*.case.img'):
        p.unlink()
    planned = EXT4 if a.ext4 else EXT3 + (FAULTS if a.fault_checker else [])
    seen = [r['case'][len(rows.prefix):] for r in rows.results]
    if sorted(seen) != sorted(planned):
        rows.verdict('rows', {'setup'}, planned=planned, seen=seen)
    (a.work / 'results.json').write_text(json.dumps(rows.results, indent=2) + '\n')
    failed = [r['case'] for r in rows.results if not r['pass']]
    print('replay-safety: %d pass, %d fail' % (len(rows.results) - len(failed), len(failed)), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
