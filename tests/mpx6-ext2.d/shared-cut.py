#!/usr/bin/env python3
"""tests/mpx6-ext2's E13 (pax#912): writes through a shared file mapping reach the disk at the next flusher turn.

  shared-cut.py run REPO WORK [ROW...]   every row in ROWS, or those named; exit 1 if any row fails
  shared-cut.py selftest                 the judge, the page reader and the window arithmetic on fixtures,
                                         each with a planted failure through the same entry points

WORK holds what `shared-cut-row build` made: kernel.elf, shared-ext2.iso and shared-ext3.iso (pid 1 is
/bin/shared-cut /mnt/mode /mnt/f, with /dev/vda mounted at /mnt write-back as ext2 or ext3).

Each row is one boot on a fresh disk made by mke2fs -d. The disk holds /f (PAGES pages, page k all A(k)) and /mode
(the row's mode). The program checks A, calls sync(), makes the mode's writes and prints SHARED-CUT-READY, then
sleeps.

The volume is clean when the writes begin. The seed's access times are after its change times, so the program's
first reads leave every inode as it was (relatime's rule). Without that, on ext3 the read's access time joins the
journal, and the committed block then waits for a checkpoint that an idle volume never reaches. It counts as dirty,
so the flusher turns at every wake-up and carries the mapped pages out anyway (the first run of these rows). The
program sleeps 12 s after its sync. The row requires one whole flusher wake-up in that time with nothing written
(the pre window), and reports that window's turns.

The power is cut by the host, never by a timer:
- a hardware breakpoint at sched.sleep, kept only when the return address lies inside pax_flushd, stops the
  guest each time the flusher goes back to sleep;
- at each stop, gdb reads the serial file: a stop counts only if READY was already written when the guest
  stopped;
- at each stop it also reads fstab's `flushed` (the turns that ran), and the driver reads QEMU's
  query-blockstats for the disk (bytes written, writes, flushes) while the guest is stopped;
- window n is the time between counted stops n and n+1;
- at the row's cut stop the driver kills QEMU (SIGKILL) while the guest is stopped.

At each stop gdb also reads kernel/tree's count of records marked as written through a shared writable mapping
(S_SHARED, the count `shared_pending` starts from). A mode whose mapping stays open with its pages touched (MARKED)
must find exactly one marked record, /f, at every counted stop: the mark is what makes each flusher turn copy the
pages again, so a window with no turn is told apart from a mark never made or one cleared. Window 0, from the last
stop before READY to the first counted one, is reported beside the others (the first turn after the writes falls
in it); it decides nothing.

The host then reads /f from the image (debugfs), compares its inode and block list with the image before the
boot, and runs e2fsck on a copy: -fn (recorded), -fy, then -fn (must be clean).

Each row prints PASS or FAIL with its name, and an `E13-DATA {json}` line with what it saw.
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

PAGE = 4096
PAGES = 256
BOOT_LIMIT = 120     # seconds from QEMU's start to the first flusher stop
TOTAL_LIMIT = 300    # seconds from QEMU's start to the cut
EPOCH = '1700000000'  # E2FSPROGS_FAKE_TIME, in seconds (2023-11-14 22:13:20 UTC): the same disk bytes on every host
# The seed's times, set by debugfs after mke2fs -d (which copies the host files' own times, the host's today):
# modification and change times 2023-11-14 22:13:20, access time 2024-01-01, so the access time is after both and the
# program's reads change no inode. kernel/tree's touch_read updates the access time when it is not after the
# modification time or not after the change time (signed nanoseconds, kernel/ext2's decode of the time and its extra
# word); it has no rule against the clock, so the guest's own clock (the RTC, the host's today) plays no part.
SEED_CHANGED = '@1700000000'
SEED_ACCESSED = '@1704067200'


def pat_a(k): return 0x01 + k % 0x3f
def pat_b(k): return 0x41 + k % 0x3f
def pat_c(k): return 0x81 + k % 0x3f


PATTERNS = {'A': pat_a, 'B': pat_b, 'C': pat_c}

# mode, fs, processors, the counted stop that cuts, the pattern wanted on the disk, and what each window must show:
# turns (the flusher's `flushed` difference), and quiet (no byte written, no write, no flush) or cost (at least the
# file's bytes written: the recopy of #136, stage 1's known cost while a writable shared mapping is open).
ROWS = {
    'E13-MAPPED-ext2':       dict(mode='mapped', fs='ext2', cpus=1, cut=2, want='B', w1=dict(turns=1)),
    'E13-MAPPED-ext3':       dict(mode='mapped', fs='ext3', cpus=1, cut=2, want='B', w1=dict(turns=1)),
    'E13-UNMAPPED-ext2':     dict(mode='unmapped', fs='ext2', cpus=1, cut=3, want='B', w2=dict(turns=0, quiet=True)),
    'E13-UNMAPPED-ext3':     dict(mode='unmapped', fs='ext3', cpus=1, cut=3, want='B', w2=dict(turns=0, quiet=True)),
    'E13-AGAIN-1cpu':        dict(mode='again', fs='ext3', cpus=1, cut=2, want='C'),
    'E13-AGAIN-4cpu':        dict(mode='again', fs='ext3', cpus=4, cut=2, want='C'),
    'E13-WRITE-ext2':        dict(mode='write', fs='ext2', cpus=1, cut=2, want='B'),
    'E13-WRITE-ext3':        dict(mode='write', fs='ext3', cpus=1, cut=2, want='B'),
    'E13-QUIET-ext2':        dict(mode='quiet', fs='ext2', cpus=1, cut=2, want='A', w1=dict(turns=0, quiet=True)),
    'E13-QUIET-ext3':        dict(mode='quiet', fs='ext3', cpus=1, cut=2, want='A', w1=dict(turns=0, quiet=True)),
    'E13-QM-CLEAN-ext2':     dict(mode='qm-clean', fs='ext2', cpus=1, cut=2, want='B', w1=dict(turns=1, cost=True)),
    'E13-QM-CLEAN-ext3':     dict(mode='qm-clean', fs='ext3', cpus=1, cut=2, want='B', w1=dict(turns=1, cost=True)),
    'E13-QM-READ-ext3':      dict(mode='qm-read', fs='ext3', cpus=1, cut=2, want='A', w1=dict(turns=1, cost=True)),
    'E13-QM-UNTOUCHED-ext3': dict(mode='qm-untouched', fs='ext3', cpus=1, cut=2, want='A', w1=dict(turns=0, quiet=True)),
}

# Named only, never in the default set: the starting point the first run of these rows had. The seed's access time
# is left at its change time, so the program's first read changes the inode. On ext3 that block is then committed
# and waits for a checkpoint, and every flusher wake-up turns (an empty commit and a FLUSH). Four windows; logdump
# names the block.
DIAG = {
    'E13-DIAG-IDLE-ext3':    dict(mode='quiet', fs='ext3', cpus=1, cut=5, want='A', touch=True),
}

# The program's lines, by kind, in order, for each mode (BEGIN, SYNCED and READY carry fields checked below).
KINDS = {
    'mapped': ['BEGIN', 'SYNCED', 'WRITING', 'READY'],
    'unmapped': ['BEGIN', 'SYNCED', 'WRITING', 'UNMAPPED', 'READY'],
    'again': ['BEGIN', 'SYNCED', 'WRITING', 'MSYNC', 'WRITER', 'READY'],
    'write': ['BEGIN', 'SYNCED', 'WRITING', 'READY'],
    'quiet': ['BEGIN', 'SYNCED', 'WRITING', 'READY'],
    'qm-untouched': ['BEGIN', 'SYNCED', 'WRITING', 'READY'],
    'qm-clean': ['BEGIN', 'SYNCED', 'WRITING', 'MSYNC', 'READY'],
    'qm-read': ['BEGIN', 'SYNCED', 'WRITING', 'READ', 'READY'],
}
MOUNT = {'ext2': r'ext2, read-write, write-back', 'ext3': r'ext3, read-write, data=ordered(?!, write-through)'}
# The modes whose writable shared mapping of /f is still open at the cut, its pages touched (written, or read through
# a mapping that may write): kernel/tree marks the record (`shared_write`) and keeps the mark while such a mapping
# lives (`writeback`), so exactly one record is marked at every counted stop.
MARKED = ('mapped', 'again', 'qm-clean', 'qm-read')


def run(args, **kw):
    return subprocess.run([str(x) for x in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)


# --- the judge: pure functions of what a boot left, so the self-test reaches them unchanged -------------------------

def page_classes(data):
    """The pattern each page of /f holds: A, B or C when every byte is that pattern's, else '?'; '-' past the end."""
    out = []
    for k in range(PAGES):
        chunk = data[k * PAGE:(k + 1) * PAGE]
        if len(chunk) != PAGE:
            out.append('-')
            continue
        found = '?'
        for name, pat in PATTERNS.items():
            if chunk == bytes([pat(k)]) * PAGE:
                found = name
                break
        out.append(found)
    return out


def program_lines(serial_text):
    """The program's SHARED-CUT- lines, in order, as (kind, fields)."""
    out = []
    for line in serial_text.replace('\r', '').splitlines():
        m = re.match(r'^SHARED-CUT-([A-Z]+)(?: (.*))?$', line.strip())
        if m:
            out.append((m[1], m[2] or ''))
    return out


def windows(hits):
    """The counted stops (READY already written when the guest stopped), and each window between two of them:
    turns, and the disk's bytes written, writes and flushes."""
    counted = [h for h in hits if h['ready']]
    out = []
    for a, b in zip(counted, counted[1:]):
        out.append(dict(turns=b['flushed'] - a['flushed'],
                        wr_bytes=b['stats']['wr_bytes'] - a['stats']['wr_bytes'],
                        wr_operations=b['stats']['wr_operations'] - a['stats']['wr_operations'],
                        flush_operations=b['stats']['flush_operations'] - a['stats']['flush_operations']))
    return counted, out


def window0(hits):
    """Window 0: from the last stop before the first counted one (WRITING written, READY not yet) to that counted
    stop: its turns, bytes written, writes and flushes; None when no stop fell after WRITING and before READY."""
    first = next((i for i, h in enumerate(hits) if h['ready']), None)
    if not first or not hits[first - 1].get('writing'):
        return None
    a, b = hits[first - 1], hits[first]
    return dict(turns=b['flushed'] - a['flushed'],
                wr_bytes=b['stats']['wr_bytes'] - a['stats']['wr_bytes'],
                wr_operations=b['stats']['wr_operations'] - a['stats']['wr_operations'],
                flush_operations=b['stats']['flush_operations'] - a['stats']['flush_operations'])


def pre_window(hits):
    """The last whole flusher wake-up after the sync and before the writes (both of its stops after SYNCED and before
    WRITING was written): its turns, bytes written, writes and flushes; None when there was none."""
    pre = [h for h in hits if h.get('synced') and not h.get('writing')]
    if len(pre) < 2:
        return None
    a, b = pre[-2], pre[-1]
    return dict(turns=b['flushed'] - a['flushed'],
                wr_bytes=b['stats']['wr_bytes'] - a['stats']['wr_bytes'],
                wr_operations=b['stats']['wr_operations'] - a['stats']['wr_operations'],
                flush_operations=b['stats']['flush_operations'] - a['stats']['flush_operations'])


def judge(name, spec, obs):
    """(ok, reasons, data) for row `name`: obs holds serial (the serial text), mounted (bool), cut (the counted stop
    the power was cut at, or None), hits (every stop), image (the bytes of /f after the cut, or None), inode_same,
    blocks_same, fsck_first, fsck_after (exit codes)."""
    reasons = []
    lines = program_lines(obs['serial'])
    kinds = [k for k, _ in lines]
    want = KINDS[spec['mode']]
    if kinds != want:
        reasons.append('program lines %r, want %r' % (kinds, want))
    for kind, fields in lines:
        if kind == 'BEGIN' and not re.fullmatch(r'mode=%s pages=%d inode=\d+' % (re.escape(spec['mode']), PAGES), fields):
            reasons.append('BEGIN %r' % fields)
        if kind == 'READY' and fields != 'mode=' + spec['mode']:
            reasons.append('READY %r' % fields)
        if kind == 'WRITER' and not re.fullmatch(r'tid=\d+ pages=%d' % PAGES, fields):
            reasons.append('WRITER %r' % fields)
        if kind == 'READ' and not re.fullmatch(r'pages=%d sum=%d' % (PAGES, sum(pat_a(k) * PAGE for k in range(PAGES))), fields):
            reasons.append('READ %r' % fields)
    if not obs['mounted']:
        reasons.append('no `fstab: /dev/vda on /mnt: %s` line' % MOUNT[spec['fs']])
    counted, wins = windows(obs['hits'])
    if obs['cut'] != spec['cut'] or len(counted) != spec['cut']:
        reasons.append('cut at counted stop %r with %d counted, want %d' % (obs['cut'], len(counted), spec['cut']))
    classes = page_classes(obs['image']) if obs['image'] is not None else ['-'] * PAGES
    tally = {c: classes.count(c) for c in sorted(set(classes))}
    if classes.count(spec['want']) != PAGES:
        reasons.append('the disk holds %s, want %s on all %d pages' % (tally, spec['want'], PAGES))
    for n in (1, 2):
        rule = spec.get('w%d' % n)
        if rule is None:
            continue
        if len(wins) < n:
            reasons.append('window %d missing' % n)
            continue
        w = wins[n - 1]
        if w['turns'] != rule['turns']:
            reasons.append('window %d: %d turns, want %d' % (n, w['turns'], rule['turns']))
        if rule.get('quiet') and (w['wr_bytes'], w['wr_operations'], w['flush_operations']) != (0, 0, 0):
            reasons.append('window %d not quiet: %r' % (n, w))
        if rule.get('cost') and w['wr_bytes'] < PAGES * PAGE:
            reasons.append('window %d: %d bytes written, want the recopy (>= %d)' % (n, w['wr_bytes'], PAGES * PAGE))
    marks = [h.get('shared') for h in counted]
    for i, m in enumerate(marks, 1):
        if m is None:
            reasons.append('counted stop %d: no count of marked records read' % i)
        elif spec['mode'] in MARKED and m != 1:
            reasons.append('counted stop %d: %d records marked as written through a shared mapping, want 1 (/f, its '
                           'mapping open and its pages touched)' % (i, m))
    pre = pre_window(obs['hits'])
    if pre is None:
        reasons.append('no whole flusher wake-up between the sync and the writes')
    elif pre['wr_bytes'] or pre['wr_operations']:
        reasons.append('not clean before the writes: %r' % pre)
    if not obs['inode_same'] or not obs['blocks_same']:
        reasons.append('/f moved: inode same %s, blocks same %s' % (obs['inode_same'], obs['blocks_same']))
    if obs['fsck_after'] != 0:
        reasons.append('e2fsck -fn after -fy: exit %r' % obs['fsck_after'])
    data = dict(row=name, mode=spec['mode'], fs=spec['fs'], cpus=spec['cpus'], pages=tally, windows=wins, pre=pre,
                w0=window0(obs['hits']), marks=marks, marks_all=[h.get('shared') for h in obs['hits']],
                logged=obs.get('logged'), imap=obs.get('imap'),
                cut=obs['cut'], counted=len(counted), stops=len(obs['hits']), fsck_first=obs['fsck_first'],
                fsck_after=obs['fsck_after'], lines=kinds)
    return not reasons, reasons, data


# --- one boot -------------------------------------------------------------------------------------------------------

def symbols(kernel):
    """The flusher's bounds, sched.sleep's entry, fstab's `flushed` and kernel/tree's state words, each exactly once,
    from nm."""
    return parse_symbols(run(['nm', '-n', kernel], check=True).stdout)


def shared_word(tree_source):
    """kernel/tree's S_SHARED, the state word that counts the records marked as written through a shared writable
    mapping, read from the source the kernel was built from (one declaration, a literal)."""
    hit = re.findall(r'^const S_SHARED: u64 = (\d+)\b', tree_source, re.M)
    assert len(hit) == 1, 'S_SHARED declared %d times in kernel/tree/tree.lu' % len(hit)
    return int(hit[0])


def parse_symbols(text):
    rows = [l.split() for l in text.splitlines() if len(l.split()) == 3]
    def one(pattern, kinds):
        hit = [r for r in rows if r[1] in kinds and re.fullmatch(pattern, r[2])]
        assert len(hit) == 1, (pattern, hit)
        return hit[0]
    sleep = one(r'_Wsched\.sleep\$[0-9a-f]+', 'Tt')
    flushd = one(r'pax_flushd', 'Tt')
    flushed = one(r'_Wfstab\.flushed(?:[.$][0-9a-z]+)?', 'bBdD')
    state = one(r'pax_tree_state', 'bBdD')
    lo = int(flushd[0], 16)
    after = [int(r[0], 16) for r in rows if r[1] in 'Tt' and int(r[0], 16) > lo]
    assert after, 'nothing follows pax_flushd'
    return dict(sleep=int(sleep[0], 16), lo=lo, hi=min(after), flushed=int(flushed[0], 16), tree_state=int(state[0], 16))


def make_disk(leg, spec):
    seed = leg / 'seed'
    seed.mkdir()
    (seed / 'f').write_bytes(b''.join(bytes([pat_a(k)]) * PAGE for k in range(PAGES)))
    (seed / 'mode').write_text(spec['mode'] + '\n')
    image = leg / 'disk.img'
    with image.open('wb') as f:
        f.truncate(32 * 1024 * 1024)
    extra = ['-J', 'size=4'] if spec['fs'] == 'ext3' else []
    p = run(['mke2fs', '-q', '-F', '-t', spec['fs'], '-b', '4096', '-I', '256', *extra,
             '-O', '^resize_inode,^dir_index', '-E', 'lazy_itable_init=0', '-d', seed, image],
            env={**os.environ, 'E2FSPROGS_FAKE_TIME': EPOCH})
    assert p.returncode == 0, p.stdout
    if not spec.get('touch'):
        set_seed_times(leg, image, SEED_ACCESSED, SEED_CHANGED)
        ok, detail = seed_times(image)
        assert ok, 'the seed times: %r' % detail
    return image


def set_seed_times(leg, image, accessed, changed):
    """/f's and /mode's modification and change times to `changed`, their access time to `accessed` (debugfs)."""
    cmds = leg / 'times.debugfs'
    cmds.write_text(''.join('set_inode_field /%s %s %s\n' % (n, field, t) for n in ('f', 'mode')
                            for field, t in (('mtime', changed), ('ctime', changed), ('atime', accessed))))
    q = subprocess.run(['debugfs', '-w', '-f', str(cmds), str(image)], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
    assert q.returncode == 0, q.stdout


def seed_times(image):
    """(whether /f's and /mode's access times are after both their modification and change times, as the guest
    decodes them, and the times read)."""
    out = {}
    for n in ('f', 'mode'):
        out[n] = inode_times(dbg(image, 'stat /' + n)[1])
    return all(t is not None and t['atime'] > t['mtime'] and t['atime'] > t['ctime'] for t in out.values()), out


TIME = re.compile(r'^\s*(atime|mtime|ctime):\s+0x([0-9a-f]+)(?::([0-9a-f]+))?', re.M)


def decode(lo, ex):
    """kernel/ext2's decode: the low 32 bits of the seconds and the extra word (2 epoch bits, then the
    nanoseconds) as signed nanoseconds."""
    epoch, nsec = ex & 3, (ex >> 2) % 1000000000
    if lo & 0x80000000:
        if epoch == 0:
            return -((0x100000000 - lo) * 1000000000 - nsec)
        return (lo + ((epoch - 1) << 32)) * 1000000000 + nsec
    return (lo + (epoch << 32)) * 1000000000 + nsec


def inode_times(stat_text):
    """atime, mtime and ctime from debugfs stat, in nanoseconds as the guest decodes them (the extra word 0 when the
    inode keeps none), or None when one is missing."""
    t = {k: decode(int(lo, 16), int(ex, 16) if ex else 0) for k, lo, ex in TIME.findall(stat_text)}
    return t if set(t) == {'atime', 'mtime', 'ctime'} else None


LOGGED = re.compile(r'FS block (\d+) logged at')


def logged_blocks(logdump_text):
    """The file system blocks debugfs logdump finds in the journal's log, in order."""
    return [int(x) for x in LOGGED.findall(logdump_text)]


def dbg(image, command):
    """debugfs's answer alone (stdout): its banner and complaints go to stderr, kept apart."""
    p = subprocess.run(['debugfs', '-R', command, str(image)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return p.returncode, p.stdout, p.stderr


DATA_RUN = re.compile(r'\((\d+)(?:-(\d+))?\)(?:\[u\])?:(\d+)(?:-(\d+))?')
MAP_RUN = re.compile(r'\((?:IND|DIND|TIND|ETB\d*)\)(?:\[u\])?:(\d+)')


def stat_map(text):
    """debugfs stat's BLOCKS (or EXTENTS) map: (data block of file block 0, 1, ..., the map's own blocks: the
    indirect blocks or extent tree blocks), or None when there is no map or its file blocks have a gap. debugfs
    `blocks` lists both kinds together, so a 1 MiB file of 4 KiB blocks lists 257 (256 data and one indirect)."""
    m = re.search(r'^(BLOCKS|EXTENTS):\n(.*?)(?:^TOTAL: \d+|\Z)', text, re.M | re.S)
    if not m:
        return None
    body = m[2]
    data = {}
    for d in DATA_RUN.finditer(body):
        lo, hi, first = int(d[1]), int(d[2] or d[1]), int(d[3])
        if d[4] is not None and int(d[4]) - first != hi - lo:
            return None
        for k in range(hi - lo + 1):
            data[lo + k] = first + k
    if sorted(data) != list(range(len(data))):
        return None
    return [data[k] for k in range(len(data))], sorted(int(x) for x in MAP_RUN.findall(body))


def inode_and_blocks(image, out):
    """/f's inode number and its block map ((data by file block), (map blocks)), each None when unreadable. The
    map from `stat` must agree with `blocks`' list: exactly its data and map blocks, nothing else."""
    r1, st, e1 = dbg(image, 'stat /f')
    r2, bl, e2 = dbg(image, 'blocks /f')
    out.write_text('== stat /f exit %d\n%s%s\n== blocks /f exit %d\n%s%s' % (r1, st, e1, r2, bl, e2))
    ino = re.search(r'Inode:\s+(\d+)', st)
    parsed = stat_map(st) if r1 == 0 else None
    listed = sorted(int(x) for x in bl.split()) if r2 == 0 and re.fullmatch(r'[\d\s]*', bl) else None
    if parsed is None or listed is None or listed != sorted(parsed[0] + parsed[1]):
        return (int(ino[1]) if ino and r1 == 0 else None), None
    return (int(ino[1]) if ino and r1 == 0 else None), (tuple(parsed[0]), tuple(parsed[1]))


def qmp_stats(sock_path):
    """The disk's counters from query-blockstats (device d0): bytes written, writes and flushes."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(10)
    s.connect(str(sock_path))
    f = s.makefile('rwb')
    def reply():
        while True:
            m = json.loads(f.readline())
            if 'return' in m or 'error' in m:
                return m
    json.loads(f.readline())  # the greeting
    for cmd in ('qmp_capabilities', 'query-blockstats'):
        f.write((json.dumps({'execute': cmd}) + '\n').encode())
        f.flush()
        m = reply()
        assert 'return' in m, m
    s.close()
    disks = [d for d in m['return'] if d.get('device') == 'd0' or d.get('qdev', '').endswith('d0')]
    assert len(disks) == 1, m['return']
    st = disks[0]['stats']
    return {k: st[k] for k in ('wr_bytes', 'wr_operations', 'flush_operations', 'rd_bytes')}


GDB = r'''set confirm off
set pagination off
set architecture i386:x86-64
file %(kernel)s
target remote 127.0.0.1:%(port)d
python
import gdb, json, time
from pathlib import Path
SERIAL, HITS, GO = Path(%(serial)r), Path(%(hits)r), Path(%(go)r)
LO, HI, FLUSHED, SHARED = %(lo)d, %(hi)d, %(flushed)d, %(shared)d
def reg(n): return int(gdb.parse_and_eval('$' + n)) & ((1 << 64) - 1)
def u64(a): return int.from_bytes(bytes(gdb.selected_inferior().read_memory(a, 8)), 'little')
class Sleep(gdb.Breakpoint):
    def stop(self):
        # The flusher's call: its return address inside pax_flushd. Every other sleeper runs on.
        return LO <= u64(reg('rsp')) < HI
Sleep('*%(sleep)d', type=gdb.BP_HARDWARE_BREAKPOINT)
n = 0
while True:
    gdb.execute('continue')
    n += 1
    # Read before anything else: READY counts only if it was written before this stop.
    text = SERIAL.read_bytes()
    marks = dict(synced=b'SHARED-CUT-SYNCED' in text, writing=b'SHARED-CUT-WRITING' in text,
                 ready=b'SHARED-CUT-READY' in text)
    with HITS.open('a') as f:
        f.write(json.dumps(dict(n=n, flushed=u64(FLUSHED), shared=u64(SHARED), t=time.time(), **marks)) + '\n')
    go = GO / str(n)
    while not go.exists():
        time.sleep(.05)
    if go.read_text().strip() == 'hold':
        # Stay stopped: the driver cuts the power with the guest frozen here.
        while True:
            time.sleep(1)
end
'''


def boot(repo, work, name, spec, leg):
    """One row's boot: (observations, notes). Raises on a harness fault (the row then fails with it)."""
    image = make_disk(leg, spec)
    ino0, blocks0 = inode_and_blocks(image, leg / 'before.debugfs')
    assert ino0 is not None and blocks0 is not None and len(blocks0[0]) == PAGES and len(set(blocks0[0])) == PAGES, (
        'the seed /f: inode %r, data blocks %r (no hole: every file block mapped)' % (
            ino0, None if blocks0 is None else len(blocks0[0])))
    assert run(['e2fsck', '-fn', image]).returncode == 0, 'the seed disk is not clean'
    sym = symbols(work / 'kernel.elf')
    shared = sym['tree_state'] + 8 * (shared_word((repo / 'kernel/tree/tree.lu').read_text()) - 1)  # plant: S_GUARDS
    with socket.socket() as s:  # an ephemeral loopback port, not a fixed or shared one
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    serial, pidfile, sock = leg / 'serial', leg / 'qemu.pid', leg / 'qmp.sock'
    hits_file, go = leg / 'hits.jsonl', leg / 'go'
    go.mkdir()
    args = [repo / 'tools/qemu-run', '--firmware', 'bios', '--serial', serial, '--timeout', str(TOTAL_LIMIT + 60),
            work / ('shared-%s.iso' % spec['fs']), '--', '-m', '1G', '-smp', str(spec['cpus']),
            '-drive', 'file=%s,if=none,id=d0,format=raw' % image, '-device', 'virtio-blk-pci,drive=d0',
            '-gdb', 'tcp:127.0.0.1:%d' % port, '-S', '-pidfile', pidfile,
            '-qmp', 'unix:%s,server=on,wait=off' % sock]
    (leg / 'command.json').write_text(json.dumps([str(x) for x in args], indent=2))
    script = leg / 'cut.gdb'
    script.write_text(GDB % dict(kernel=work / 'kernel.elf', port=port, serial=str(serial), hits=str(hits_file),
                                 go=str(go), lo=sym['lo'], hi=sym['hi'], flushed=sym['flushed'], sleep=sym['sleep'],
                                 shared=shared))
    qlog, glog = (leg / 'runner.log').open('wb'), (leg / 'gdb.log').open('wb')
    q = subprocess.Popen([str(x) for x in args], stdout=qlog, stderr=subprocess.STDOUT)
    g = None
    hits, cut, why = [], None, None
    try:
        start = time.monotonic()
        while not pidfile.exists():
            assert q.poll() is None, 'the QEMU runner stopped before startup'
            assert time.monotonic() < start + BOOT_LIMIT, 'no QEMU pidfile'
            time.sleep(.1)
        g = subprocess.Popen(['gdb', '-q', '-nx', '-batch', '-x', str(script)], stdout=glog, stderr=subprocess.STDOUT)
        counted = 0
        while cut is None:
            if q.poll() is not None or g.poll() is not None:
                why = 'QEMU or gdb ended before the cut (runner %r, gdb %r)' % (q.poll(), g.poll())
                break
            elapsed = time.monotonic() - start
            # Whole lines only: a line gdb is still writing waits for the next look.
            seen = hits_file.read_text().split('\n')[:-1] if hits_file.exists() else []
            if len(seen) > len(hits):
                h = json.loads(seen[len(hits)])
                assert h['n'] == len(hits) + 1, h
                h['stats'] = qmp_stats(sock)
                hits.append(h)
                counted += h['ready']
                if h['ready'] and counted == spec['cut']:
                    (go / str(h['n'])).write_text('hold\n')
                    os.kill(int(pidfile.read_text()), signal.SIGKILL)  # this row's QEMU, from its own pidfile
                    q.wait(timeout=30)
                    cut = counted
                else:
                    (go / str(h['n'])).write_text('go\n')
                continue
            if not hits and elapsed > BOOT_LIMIT:
                why = 'no flusher stop within %d s' % BOOT_LIMIT
                break
            if elapsed > TOTAL_LIMIT:
                why = 'no cut within %d s (%d stops, %d counted)' % (TOTAL_LIMIT, len(hits), counted)
                break
            time.sleep(.05)
    finally:
        if q.poll() is None:
            q.terminate()  # our wrapper ends its own QEMU on TERM
            q.wait(timeout=30)
        if g is not None and g.poll() is None:
            g.terminate()
            g.wait(timeout=30)
        qlog.close()
        glog.close()
    (leg / 'hits.json').write_text(json.dumps(hits, indent=1))
    text = serial.read_text(errors='replace') if serial.exists() else ''
    mounted = re.search(r'^fstab: /dev/vda( \(vda\))? on /mnt: %s' % MOUNT[spec['fs']],
                        text.replace('\r', ''), re.M) is not None
    data = None
    ino1, blocks1, first, after, logged, imap = None, None, None, None, None, None
    if cut is not None:
        out = leg / 'f.after'
        r, so, se = dbg(image, 'dump /f %s' % out)
        (leg / 'dump.debugfs').write_text('exit %d\n%s%s' % (r, so, se))
        data = out.read_bytes() if out.exists() else None
        ino1, blocks1 = inode_and_blocks(image, leg / 'after.debugfs')
        r, lg, le = dbg(image, 'logdump')
        (leg / 'logdump.txt').write_text('exit %d\n%s%s' % (r, lg, le))
        logged = logged_blocks(lg) if r == 0 else None
        r, im, ie = dbg(image, 'imap /f')
        imap = im.strip() if r == 0 else None
        copy = leg / 'fsck.img'
        shutil.copyfile(image, copy)
        p1 = run(['e2fsck', '-fn', copy])
        p2 = run(['e2fsck', '-fy', copy])
        p3 = run(['e2fsck', '-fn', copy])
        (leg / 'fsck.log').write_text('\n'.join('== %s exit %d\n%s' % (k, p.returncode, p.stdout)
                                                for k, p in (('-fn', p1), ('-fy', p2), ('-fn after', p3))))
        first, after = p1.returncode, p3.returncode
        copy.unlink()
    obs = dict(serial=text, mounted=mounted, cut=cut, hits=hits, image=data, logged=logged, imap=imap,
               inode_same=ino1 == ino0, blocks_same=blocks1 is not None and blocks1 == blocks0,
               fsck_first=first, fsck_after=after)
    return obs, why


def run_rows(repo, work, names):
    failed = []
    for name in names:
        spec = ROWS.get(name) or DIAG[name]
        leg = work / name
        if leg.exists():
            shutil.rmtree(leg)
        leg.mkdir(parents=True)
        try:
            obs, why = boot(repo, work, name, spec, leg)
        except Exception as e:  # a harness fault fails the row by name, never silently
            print('FAIL %s: harness: %r' % (name, e), flush=True)
            failed.append(name)
            continue
        ok, reasons, data = judge(name, spec, obs)
        if why:
            ok = False
            reasons.insert(0, why)
        print('E13-DATA ' + json.dumps(data, sort_keys=True), flush=True)
        w = data['windows']
        print('%s %s: %s; windows %s' % ('PASS' if ok else 'FAIL', name,
                                         'want %s on %d pages, found %s' % (spec['want'], PAGES, data['pages'])
                                         if ok else '; '.join(reasons),
                                         ' | '.join('%d turns %d bytes %d writes %d flushes' % (
                                             x['turns'], x['wr_bytes'], x['wr_operations'], x['flush_operations'])
                                             for x in w) or 'none'), flush=True)
        if not ok:
            failed.append(name)
    print('E13-ROWS ran=%d failed=%d%s' % (len(names), len(failed), (' ' + ' '.join(failed)) if failed else ''), flush=True)
    return 1 if failed else 0


# --- the self-test --------------------------------------------------------------------------------------------------

def selftest():
    def stats(b, w, fl): return dict(wr_bytes=b, wr_operations=w, flush_operations=fl, rd_bytes=0)
    def hit(n, ready, flushed, b, w, fl, synced=True, writing=None, shared=0):
        h = dict(n=n, ready=ready, synced=synced, writing=ready if writing is None else writing, flushed=flushed,
                 stats=stats(b, w, fl))
        if shared is not None:  # None: a driver that read no count
            h['shared'] = shared
        return h
    # Two stops after the sync and before the writes, nothing between them: the clean start every row requires.
    PRE = [hit(-2, False, 0, 0, 0, 0, writing=False), hit(-1, False, 0, 0, 0, 0, writing=False)]
    def image(p): return b''.join(bytes([PATTERNS[p](k)]) * PAGE for k in range(PAGES))
    def serial(mode, extra=()):
        lines = ['fstab: /dev/vda on /mnt: ext3, read-write, data=ordered',
                 'SHARED-CUT-BEGIN mode=%s pages=%d inode=12' % (mode, PAGES), 'SHARED-CUT-SYNCED',
                 'SHARED-CUT-WRITING', *extra,
                 'SHARED-CUT-READY mode=%s' % mode]
        return '\r\n'.join(lines) + '\r\n'
    def obs(mode, hits, img, cut, extra=(), pre=None):
        return dict(serial=serial(mode, extra), mounted=True, cut=cut, hits=(PRE if pre is None else pre) + hits,
                    image=img, inode_same=True, blocks_same=True, fsck_first=1, fsck_after=0)
    good = obs('mapped', [hit(1, False, 0, 0, 0, 0), hit(2, True, 3, 10, 1, 1, shared=1),
                          hit(3, True, 4, 10 + PAGES * PAGE, 9, 3, shared=1)], image('B'), 2)
    SUM = sum(pat_a(k) * PAGE for k in range(PAGES))
    cases = [
        ('mapped fixed', 'E13-MAPPED-ext3', good, True),
        ('mapped today: A on disk, no turn', 'E13-MAPPED-ext3',
         dict(good, image=image('A'), hits=PRE + [hit(1, True, 3, 0, 0, 0), hit(2, True, 3, 0, 0, 0)]), False),
        ('mapped: written to before the writes', 'E13-MAPPED-ext3',
         obs('mapped', [hit(2, True, 3, 10, 1, 1), hit(3, True, 4, 10 + PAGES * PAGE, 9, 3)], image('B'), 2,
             pre=[hit(-2, False, 0, 0, 0, 0, writing=False), hit(-1, False, 1, 4096, 1, 1, writing=False)]), False),
        ('mapped: no whole wake-up before the writes', 'E13-MAPPED-ext3',
         obs('mapped', [hit(2, True, 3, 10, 1, 1), hit(3, True, 4, 10 + PAGES * PAGE, 9, 3)], image('B'), 2,
             pre=[hit(-1, False, 0, 0, 0, 0, writing=False)]), False),
        ('quiet: a turn and a flush before the writes, nothing written (the always-open plant)', 'E13-QUIET-ext2',
         obs('quiet', [hit(1, True, 0, 0, 0, 0), hit(2, True, 0, 0, 0, 0)], image('A'), 2,
             pre=[hit(-2, False, 0, 0, 0, 0, writing=False), hit(-1, False, 1, 0, 0, 1, writing=False)]), True),
        ('mapped: one page wrong', 'E13-MAPPED-ext3',
         dict(good, image=image('B')[:PAGE] + image('A')[PAGE:2 * PAGE] + image('B')[2 * PAGE:]), False),
        ('mapped: an ERROR line', 'E13-MAPPED-ext3',
         dict(good, serial=serial('mapped', ['SHARED-CUT-ERROR step=mmap errno=12'])), False),
        ('mapped: cut early', 'E13-MAPPED-ext3', dict(good, cut=1), False),
        ('mapped: no mount line', 'E13-MAPPED-ext3', dict(good, mounted=False), False),
        ('mapped: /f moved', 'E13-MAPPED-ext3', dict(good, blocks_same=False), False),
        ('mapped: fsck not clean after -fy', 'E13-MAPPED-ext3', dict(good, fsck_after=4), False),
        ('unmapped fixed: window 2 quiet', 'E13-UNMAPPED-ext3',
         obs('unmapped', [hit(1, True, 2, 5, 1, 1), hit(2, True, 3, 5 + PAGES * PAGE, 8, 3), hit(3, True, 3, 5 + PAGES * PAGE, 8, 3)],
             image('B'), 3, ['SHARED-CUT-UNMAPPED']), True),
        ('unmapped: the gate stays open (P-OPEN)', 'E13-UNMAPPED-ext3',
         obs('unmapped', [hit(1, True, 2, 5, 1, 1), hit(2, True, 3, 9, 2, 2), hit(3, True, 4, 9, 2, 3)],
             image('B'), 3, ['SHARED-CUT-UNMAPPED']), False),
        ('quiet', 'E13-QUIET-ext2', obs('quiet', [hit(1, True, 0, 0, 0, 0), hit(2, True, 0, 0, 0, 0)], image('A'), 2), True),
        ('quiet: a flush in the window', 'E13-QUIET-ext2',
         obs('quiet', [hit(1, True, 0, 0, 0, 0), hit(2, True, 0, 0, 0, 1)], image('A'), 2), False),
        ('qm-clean: the recopy measured', 'E13-QM-CLEAN-ext3',
         obs('qm-clean', [hit(1, True, 1, 0, 0, 0, shared=1), hit(2, True, 2, PAGES * PAGE + 8192, 12, 3, shared=1)],
             image('B'), 2, ['SHARED-CUT-MSYNC']), True),
        ('qm-clean today: no turn', 'E13-QM-CLEAN-ext3',
         obs('qm-clean', [hit(1, True, 1, 0, 0, 0), hit(2, True, 1, 0, 0, 0)], image('B'), 2, ['SHARED-CUT-MSYNC']), False),
        ('again: C', 'E13-AGAIN-4cpu',
         obs('again', [hit(1, True, 1, 0, 0, 0, shared=1), hit(2, True, 2, 1, 1, 1, shared=1)], image('C'), 2,
             ['SHARED-CUT-MSYNC', 'SHARED-CUT-WRITER tid=2 pages=%d' % PAGES]), True),
        ('again today: B', 'E13-AGAIN-4cpu',
         obs('again', [hit(1, True, 1, 0, 0, 0), hit(2, True, 1, 0, 0, 0)], image('B'), 2,
             ['SHARED-CUT-MSYNC', 'SHARED-CUT-WRITER tid=2 pages=%d' % PAGES]), False),
        ('qm-read: the sum', 'E13-QM-READ-ext3',
         obs('qm-read', [hit(1, True, 1, 0, 0, 0, shared=1), hit(2, True, 2, PAGES * PAGE, 9, 2, shared=1)], image('A'),
             2, ['SHARED-CUT-READ pages=%d sum=%d' % (PAGES, SUM)]), True),
        ('qm-read: no record marked, no turn, nothing written (the shape of a failed take)', 'E13-QM-READ-ext3',
         obs('qm-read', [hit(1, True, 1, 0, 0, 0), hit(2, True, 1, 0, 0, 0)], image('A'), 2,
             ['SHARED-CUT-READ pages=%d sum=%d' % (PAGES, SUM)]), False),
        ('qm-read: the recopy made, the mark gone at counted stop 2', 'E13-QM-READ-ext3',
         obs('qm-read', [hit(1, True, 1, 0, 0, 0, shared=1), hit(2, True, 2, PAGES * PAGE, 9, 2, shared=0)],
             image('A'), 2, ['SHARED-CUT-READ pages=%d sum=%d' % (PAGES, SUM)]), False),
        ('qm-read: no count read (a driver before it)', 'E13-QM-READ-ext3',
         obs('qm-read', [hit(1, True, 1, 0, 0, 0, shared=None), hit(2, True, 2, PAGES * PAGE, 9, 2, shared=None)],
             image('A'), 2, ['SHARED-CUT-READ pages=%d sum=%d' % (PAGES, SUM)]), False),
        ('mapped: two records marked', 'E13-MAPPED-ext3',
         dict(good, hits=PRE + [hit(1, False, 0, 0, 0, 0), hit(2, True, 3, 10, 1, 1, shared=2),
                                hit(3, True, 4, 10 + PAGES * PAGE, 9, 3, shared=2)]), False),
        ('qm-untouched: no record marked, none wanted', 'E13-QM-UNTOUCHED-ext3',
         obs('qm-untouched', [hit(1, True, 0, 0, 0, 0), hit(2, True, 0, 0, 0, 0)], image('A'), 2), True),
        ('quiet: no count read (a driver before it)', 'E13-QUIET-ext2',
         obs('quiet', [hit(1, True, 0, 0, 0, 0, shared=None), hit(2, True, 0, 0, 0, 0, shared=None)], image('A'), 2),
         False),
        ('qm-read: a wrong sum', 'E13-QM-READ-ext3',
         obs('qm-read', [hit(1, True, 1, 0, 0, 0), hit(2, True, 2, PAGES * PAGE, 9, 2)], image('A'), 2,
             ['SHARED-CUT-READ pages=%d sum=1' % PAGES]), False),
    ]
    bad = []
    for label, name, o, want in cases:
        ok, reasons, _ = judge(name, ROWS[name], o)
        if ok != want:
            bad.append((label, ok, reasons))
    # The page reader and the window arithmetic on their own.
    if page_classes(image('A'))[:3] != ['A'] * 3 or page_classes(b'')[0] != '-':
        bad.append(('page_classes', None, None))
    if len({pat_a(k) for k in range(PAGES)} & {pat_b(k) for k in range(PAGES)}) or 0 in {pat_a(k) for k in range(PAGES)}:
        bad.append(('patterns overlap or hold zero', None, None))
    if pre_window(PRE + [hit(1, True, 9, 9, 9, 9)]) != dict(turns=0, wr_bytes=0, wr_operations=0, flush_operations=0):
        bad.append(('pre_window', pre_window(PRE), None))
    w0 = window0(PRE + [hit(1, False, 2, 5, 1, 1, writing=True), hit(2, True, 3, 5 + PAGES * PAGE, 9, 2)])
    if w0 != dict(turns=1, wr_bytes=PAGES * PAGE, wr_operations=8, flush_operations=1):
        bad.append(('window0', w0, None))
    if window0(PRE + [hit(1, True, 9, 9, 9, 9)]) is not None or window0(PRE) is not None:
        bad.append(('window0 with no stop between WRITING and READY not None', None, None))
    st = ' atime: 0x65920080:00000000 -- Mon Jan  1 00:00:00 2024\n ctime: 0x6553f100:00000000 -- x\n mtime: 0x6553f100 -- x\n'
    G = 1000000000
    if inode_times(st) != dict(atime=0x65920080 * G, ctime=0x6553f100 * G, mtime=0x6553f100 * G) or inode_times(' atime: 0x1\n'):
        bad.append(('inode_times', inode_times(st), None))
    # The extra word: nanoseconds above the 2 epoch bits; epoch 1 adds 2^32 s; a negative time before 1970.
    if (decode(0x6553f100, (5 << 2) | 1) != (0x6553f100 + (1 << 32)) * G + 5 or decode(0xffffffff, 0) != -G
            or decode(0x10, 7 << 2) != 16 * G + 7):
        bad.append(('decode', None, None))
    # take 2's bad seed: the access time set, the change times left at the host's today (refused).
    host = ' atime: 0x65920080:00000000 -- x\n ctime: 0x6b24f861:3b9ac9fc -- x\n mtime: 0x6b24f861:3b9ac9fc -- x\n'
    t = inode_times(host)
    if t is None or t['atime'] > t['mtime']:
        bad.append(('a host-dated seed not refused', t, None))
    if logged_blocks('  FS block 41 logged at journal block 2 (flags 0x8)\n  FS block 1 logged at journal block 3\n') != [41, 1]:
        bad.append(('logged_blocks', None, None))
    counted, w = windows([hit(1, False, 0, 0, 0, 0), hit(2, True, 5, 7, 1, 1), hit(3, True, 6, 9, 2, 1)])
    if len(counted) != 2 or w != [dict(turns=1, wr_bytes=2, wr_operations=1, flush_operations=0)]:
        bad.append(('windows', counted, w))
    if set(KINDS) != {s['mode'] for s in ROWS.values()} or len(ROWS) != 14:
        bad.append(('rows', len(ROWS), None))
    # nm -n's lines as a kernel has them, and the same with the flusher's symbol twice (planted).
    nm = '\n'.join(['ffffffff80124720 T _Wsched.sleep$6549953948ec31ef', 'ffffffff80124900 T _Wsched.sleep_current$0fdb',
                    'ffffffff80176720 T pax_flushd', 'ffffffff80176b70 T _Wfstab.tmpfs_line$5b73',
                    'ffffffff807aa638 B _Wfstab.flushed.s0c119b23b7863c0', 'ffffffff807aa640 b _Wfstab.flushed_not',
                    'ffffffff807b1000 B pax_tree_state'])
    sym = parse_symbols(nm)
    if sym != dict(sleep=0xffffffff80124720, lo=0xffffffff80176720, hi=0xffffffff80176b70, flushed=0xffffffff807aa638,
                   tree_state=0xffffffff807b1000):
        bad.append(('symbols', sym, None))
    try:
        parse_symbols(nm + '\nffffffff80176f00 T pax_flushd')
        bad.append(('planted second pax_flushd not refused', None, None))
    except AssertionError:
        pass
    # debugfs stat's map: the indirect block counted apart from the data (a 1 MiB file lists 257 in `blocks`).
    smap = 'Inode: 12   Type: regular\nBLOCKS:\n(0-11):1234-1245, (IND):1246, (12-255):1247-1490\nTOTAL: 257\n\n'
    got = stat_map(smap)
    if got is None or got[0] != list(range(1234, 1246)) + list(range(1247, 1491)) or got[1] != [1246]:
        bad.append(('stat map', None if got is None else (len(got[0]), got[1]), None))
    if stat_map('BLOCKS:\n(0-11):1234-1245, (IND):1246, (13-255):1248-1490\nTOTAL: 256\n') is not None:
        bad.append(('stat map with a hole not refused', None, None))
    if stat_map('Inode: 12\nSize: 0\n') is not None:
        bad.append(('no map not refused', None, None))
    if stat_map('EXTENTS:\n(ETB0):50, (0-1):60-61, (2)[u]:70\n') != ([60, 61, 70], [50]):
        bad.append(('stat map, extents', stat_map('EXTENTS:\n(ETB0):50, (0-1):60-61, (2)[u]:70\n'), None))
    # Each stop's record must carry the count of marked records, or every row FAILs (counted stop N: no count).
    if 'shared=' not in GDB:
        bad.append(('the gdb script reads no count of marked records', None, None))
    # The gdb script's Python, rendered as a boot renders it, must compile.
    if shared_word('const S_GUARDS: u64 = 23 // x\nconst S_SHARED: u64 = 24 // pax#912\n') != 24:
        bad.append(('shared_word', None, None))
    for text in ('const S_GUARDS: u64 = 23\n', 'const S_SHARED: u64 = 24\nconst S_SHARED: u64 = 25\n'):
        try:
            shared_word(text)
            bad.append(('S_SHARED missing or twice, not refused', text, None))
        except AssertionError:
            pass
    script = GDB % dict(kernel='/k.elf', port=1, serial='/s', hits='/h', go='/g', lo=1, hi=2, flushed=3, sleep=4,
                        shared=5)
    body = script.split('\npython\n', 1)[1].rsplit('\nend\n', 1)[0]
    try:
        compile(body, 'cut.gdb', 'exec')
    except SyntaxError as e:
        bad.append(('gdb script', repr(e), None))
    for b in bad:
        print('E13-SELFTEST FAIL %r' % (b,), flush=True)
    print('E13-SELFTEST cases=%d planted=%d %s' % (len(cases), sum(1 for c in cases if not c[3]),
                                                   'ok' if not bad else 'FAILED'), flush=True)
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:2] == ['selftest'] and len(sys.argv) == 2:
        sys.exit(selftest())
    if sys.argv[1:2] == ['run'] and len(sys.argv) >= 4:
        repo, work = Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
        names = sys.argv[4:] or list(ROWS)
        unknown = [n for n in names if n not in ROWS and n not in DIAG]
        if unknown:
            sys.exit('unknown rows: %s' % ' '.join(unknown))
        if selftest():
            sys.exit(1)
        sys.exit(run_rows(repo, work, names))
    sys.exit(__doc__)
