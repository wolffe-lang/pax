#!/usr/bin/env python3
"""fsck.ext2 on PAX at size: the checker run by PAX's own kernel, block drivers and memory, against volumes past
4 GiB, from a run list under KVM. No implementation source is used; mke2fs, e2fsck and debugfs are black boxes.

    pax-capacity.py REPO KERNEL CHECKER WORK

KERNEL is the console kernel (tools/build-kernel's kmain_console.elf); CHECKER the fsck.ext2 under test.

Rows (local-only: each writes no inode table, but reads every one through PAX's driver, and the largest wants a
4 GiB guest; they run with PAX_FSCK_LOCAL_BIG=1 and otherwise print SKIP and why; F-pax-local-skips asserts that):
  F-pax-500G    500 GB at the formatter's density (capacity.py's F-dense fixture), on virtio-blk, 2 GiB
  F-pax-owner   a 1 TB root's geometry (244,173,745 blocks, 61,046,784 inodes), on virtio-blk and on AHCI, 2 GiB
  F-pax-owner-ext3  the same root as ext3 (mke2fs's own 1 GiB journal, clean), on AHCI, 2 GiB
  F-pax-16T     16 TiB less a block at the formatter's density, on AHCI, 4 GiB
Each volume holds a small tree (mke2fs -d) and one set bit no file holds in its last group, far past the 4 GiB
mark; e2fsck -fn on it exits 4. One boot runs, through peakrun (a small static parent that prints a program's
status, seconds and peak resident set), a program that does nothing (the floor), then fsck.ext2 -fn, -fy and -fn on
the volume. A row passes when -fn exits 4 naming the last group's block bitmap, -fy exits 1, the last -fn exits 0
with no finding, e2fsck -fn on the host is then clean, and the first -fn's peak is at most PAX's floor plus the
checker's planned state (capacity.py's plan) plus 32 MiB. Each check's seconds are printed. A boot whose first
-fn is over that bound is stopped there, rather than left to run -fy and -fn as well.

No row fills the disk. Before a fixture is made, mke2fs's inode tables at the row's density are seen to stay holes
on an 8 GiB ext2 probe, and there must be room for the fixture and its planted copy at 2 GiB each. (An ext3
fixture's journal is allocated by mke2fs in full, 1 GiB at 1 TB; the 2 GiB guard holds it, and the
planted copy, being sparse, does not repeat it.) After every write to
an image (mke2fs, debugfs, a copy, a boot) it may hold at most 2 GiB of allocated blocks, or the row FAILs and
removes it. A copy is cp --sparse=always, its status checked.
"""
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import sys
import time

EPOCH = 1700000000
UUID = '72727272-7272-4272-8272-727272727272'
FEATURES = 'filetype,sparse_super,large_file,^resize_inode,^dir_index'
CLEAN = 'fsck.ext2: 0 findings, 0 planned repairs, 0 uncorrected'
MIB = 1 << 20
GIB = 1 << 30
ALLOC_CAP = 2 * GIB  # the most an image may hold (the 16T fixture holds 1.2 GB)
ROWS = ['F-pax-500G', 'F-pax-owner', 'F-pax-owner-ext3', 'F-pax-16T']

repo, kernel, checker, work = (Path(a).resolve() for a in sys.argv[1:5])
here = Path(__file__).resolve().parent
work.mkdir(parents=True, exist_ok=True)
local = os.environ.get('PAX_FSCK_LOCAL_BIG') == '1'
verdicts = {}


def verdict(row, kind, text):
    verdicts.setdefault(row, []).append(kind)
    print(f'{kind} {row}: {text}', flush=True)


def run(argv, log=None, cwd=None):
    p = subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=cwd,
                       env={**os.environ, 'LC_ALL': 'C', 'E2FSPROGS_FAKE_TIME': str(EPOCH)})
    if log:
        Path(log).write_bytes(p.stdout)
    return p


def dense_ipg(size, groups):
    """paxext2's inodes a group, as capacity.py's F-dense fixtures take it."""
    ratio = 4096 if size < 512 * MIB else 16384 if size < 4 << 40 else 32768
    return ((size // ratio + groups - 1) // groups + 15) // 16 * 16


def read(path, at, n):
    with open(path, 'rb') as f:
        f.seek(at)
        b = f.read(n)
    assert len(b) == n, ('short read', path, at, n)
    return b


def plan(path):
    """capacity.py's plan: the checker's state in bytes, and the last group's number and its first block."""
    sb = read(path, 1024, 1024)
    inodes, blocks, first, logbs, bpg, ipg = (struct.unpack_from('<I', sb, at)[0] for at in (0, 4, 20, 24, 32, 40))
    isize = struct.unpack_from('<H', sb, 88)[0]
    bs = 1024 << logbs
    groups = (blocks - first + bpg - 1) // bpg
    gd = read(path, (first + 1) * bs, groups * 32)
    live = sum(1 for g in range(groups) if struct.unpack_from('<H', gd, g * 32 + 14)[0] < ipg)
    last = groups - 1
    return {'groups': groups, 'inodes': inodes, 'blocks': blocks, 'live_groups': live, 'last': last,
            'state_bytes': (blocks - first + 7) // 8 + 80 * groups + 3 * ipg * live + ipg * isize,
            'last_first': first + last * bpg}


def spare_block(image, p):
    """A block of the last group that no file holds, from its end back (mke2fs -d fills groups from their start)."""
    for b in range(p['blocks'] - 1, p['blocks'] - 65, -1):
        if b <= p['last_first']:
            break
        out = run(['debugfs', '-R', 'testb %d' % b, image]).stdout.decode(errors='replace')
        if 'not in use' in out:
            return b
    raise AssertionError(('no free block at the end of the last group', p))


def tree(root):
    root.mkdir(parents=True, exist_ok=True)
    for d in range(20):
        sub = root / ('d%02d' % d)
        sub.mkdir(exist_ok=True)
        for f in range(5):
            (sub / ('f%d' % f)).write_bytes(bytes(((d * 31 + f * 7 + i) % 251) + 1 for i in range((f + 1) * 4096)))


def allocated(path):
    return path.stat().st_blocks * 512


def guard(path, what):
    """At most ALLOC_CAP bytes allocated in PATH after WHAT wrote it, or the row FAILs (and its finally
    removes the image) rather than filling the disk."""
    got = allocated(path)
    assert got <= ALLOC_CAP, ('allocated', path.name, got, 'bytes after', what, 'over', ALLOC_CAP)


def copy_sparse(src, dst):
    free = shutil.disk_usage(dst.parent).free
    assert free > allocated(src) + 2 * GIB, ('space for a copy', str(dst.parent), free, allocated(src))
    p = run(['cp', '--sparse=always', src, dst])
    assert p.returncode == 0, ('cp', p.returncode, p.stdout[-300:])
    guard(dst, 'cp --sparse=always')


def mke2fs(image, size, density, ext3, src=None):
    image.unlink(missing_ok=True)
    with image.open('wb') as f:
        f.truncate(size)
    blocks = size // 4096
    groups = (blocks + 32767) // 32768
    argv = ['mke2fs', '-q', '-F', '-t', 'ext3' if ext3 else 'ext2', '-b', '4096', '-I', '256', '-U', UUID,
            *(['-d', src] if src else [])]
    if density == 'dense':
        argv += ['-O', FEATURES + ',^ext_attr', '-g', '32768', '-N', str(groups * dense_ipg(size, groups)),
                 '-E', 'hash_seed=' + UUID]
    else:  # mke2fs's own density, as capacity.py's owner rows (whose ext3 journal is allocated, as here)
        argv += ['-O', FEATURES, '-E', 'lazy_itable_init=0,' + ('lazy_journal_init=1,' if ext3 else '')
                 + 'hash_seed=' + UUID]
    p = run([*argv, image], work / (image.stem + '.mke2fs.log'))
    assert p.returncode == 0, ('mke2fs', p.returncode, p.stdout[-400:])
    guard(image, 'mke2fs')


HOLES = {}


def tables_stay_holes(density):
    """Whether mke2fs leaves the inode tables as holes at DENSITY, seen on an 8 GiB ext2 probe whose tables are
    128 MiB: a host whose mke2fs writes them would fill its disk at the rows' sizes. ext2, because an ext3 probe's
    journal is allocated whatever the tables do."""
    if density not in HOLES:
        probe = work / 'holes-probe.img'
        try:
            mke2fs(probe, 8 << 30, density, False)
            HOLES[density] = allocated(probe) * 8 < (8 << 30) // 16384 * 256
        finally:
            probe.unlink(missing_ok=True)
    return HOLES[density]


def make(image, size, density, src, ext3=False):
    assert tables_stay_holes(density), ('mke2fs writes the inode tables here: the fixture would not be sparse',
                                        density)
    free = shutil.disk_usage(work).free
    assert free > 2 * ALLOC_CAP + 2 * GIB, ('space for the fixture and its planted copy', str(work), free)
    mke2fs(image, size, density, ext3, src)


def static(name, source):
    out = work / name
    p = run(['cc', '-static', '-O2', '-Wall', '-Wextra', '-Werror', '-o', out, source])
    assert p.returncode == 0, ('cc', name, p.stdout[-400:])
    return out


PEAK = re.compile(r'PEAKRUN status=(\S+) seconds=(\S+) maxrss_kib=(\S+) argv=(.*)')


def boot(label, image, dev, controller, memory, peakrun, nothing, cap, over):
    """One boot of the run list; OVER(runs so far) names a verdict that stops it early, or None."""
    runlist = work / (label + '.pax-run')
    runlist.write_text(''.join('/bin/peakrun %s\n' % c for c in [
        '/bin/nothing', '/bin/fsck.ext2 -fn ' + dev, '/bin/fsck.ext2 -fy ' + dev, '/bin/fsck.ext2 -fn ' + dev]))
    fstab = work / 'fstab'
    fstab.write_text('# nothing is mounted\n')
    cpio, iso = work / (label + '.cpio'), work / (label + '.iso')
    p = run([repo / 'tools/mkinitramfs', cpio, '/bin/peakrun=%s:755' % peakrun, '/bin/nothing=%s:755' % nothing,
             '/bin/fsck.ext2=%s:755' % checker, '/etc/pax-run=%s:644' % runlist, '/etc/fstab=%s:644' % fstab],
            work / (label + '.cpio.log'))
    assert p.returncode == 0, ('mkinitramfs', p.stdout[-400:])
    p = run([repo / 'tools/mkimage', '--conf', repo / 'boot/limine-initramfs.conf', '--add', cpio, 'initramfs.cpio',
             kernel, iso], work / (label + '.iso.log'))
    assert p.returncode == 0, ('mkimage', p.stdout[-400:])
    serial = work / (label + '.serial')
    sock = str(work / (label + '.qmp'))
    serial.write_bytes(b'')
    disk = ['--drive', str(image)] if controller == 'virtio' else ['--ahci', '%s,serial=PAXFSCK0001,model=PAXFSCKDISK' % image]
    cmd = [repo / 'tools/qemu-run', '--accel', 'kvm', '--firmware', 'bios', '--serial', serial, '--timeout',
           str(cap + 60), *disk, iso, '--', '-m', memory, '-qmp', 'unix:%s,server=on,wait=off' % sock]
    q = subprocess.Popen([str(x) for x in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    quit_qmp = runpy.run_path(str(here / 'monitor.py'))['quit_qmp']
    start = time.monotonic()
    ended, stopped = False, None
    try:
        while time.monotonic() - start < cap and q.poll() is None:
            seen = serial.read_bytes().replace(b'\r', b'')
            if b'\nhalt\n' in seen:
                ended = True
                break
            stopped = over([m.groups() for m in map(PEAK.search, seen.decode(errors='replace').splitlines()) if m])
            if stopped:
                break
            time.sleep(0.5)
    finally:
        if q.poll() is None:
            try:
                quit_qmp(sock, str(work / (label + '.qmp.log')))
            except Exception:
                q.kill()
        try:
            out, _ = q.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            q.kill()
            out, _ = q.communicate(timeout=60)
        (work / (label + '.runner.log')).write_bytes(out or b'')
    text = serial.read_text(errors='replace').replace('\r', '')
    assert not stopped, stopped
    assert ended, ('no halt within the cap', cap, text.strip().splitlines()[-6:])
    runs = [m.groups() for m in map(PEAK.search, text.splitlines()) if m]
    assert len(runs) == 4, ('peakrun lines', len(runs), text.strip().splitlines()[-6:])
    return runs, text


def row(name, size, density, boots, peakrun, nothing, src, ext3=False):
    image = work / (name + '.img')
    try:
        make(image, size, density, src, ext3)
        p = plan(image)
        if density == 'default':
            assert (p['blocks'], p['inodes']) == (244173745, 61046784), ('owner geometry', p)
        spare = spare_block(image, p)
        pd = run(['debugfs', '-w', '-R', 'setb %d' % spare, image], work / (name + '.plant.log'))
        guard(image, 'debugfs setb')
        assert pd.returncode == 0, ('debugfs setb', pd.stdout[-300:])
        e = run(['e2fsck', '-fn', image], work / (name + '.e2fsck-planted.log'))
        assert e.returncode == 4, ('e2fsck -fn on the planted volume', e.returncode, e.stdout[-400:])
        figures = {'groups': p['groups'], 'inodes': p['inodes'], 'live_groups': p['live_groups'],
                   'planned_bytes': p['state_bytes'], 'planted_block': spare, 'group': p['last']}
        extra = (p['state_bytes'] + 32 * MIB) // 1024

        def over(runs):  # the first -fn's peak, as soon as its line is out
            if len(runs) >= 2 and int(runs[1][2]) > int(runs[0][2]) + extra:
                return ('peak on PAX', int(runs[1][2]), 'KiB over', int(runs[0][2]) + extra, figures)
            return None
        for controller, memory in boots:
            label = '%s-%s' % (name, controller)
            if controller != boots[0][0]:  # every boot after the first starts from the same planted volume
                copy_sparse(work / (name + '.planted.img'), image)
            else:
                copy_sparse(image, work / (name + '.planted.img'))
            dev = '/dev/vda' if controller == 'virtio' else '/dev/sda'
            try:
                runs, text = boot(label, image, dev, controller, memory, peakrun, nothing, 5400, over)
            finally:
                guard(image, 'the boot on PAX')
            floor, n1, y, n2 = runs
            want = f'Block bitmap differences in group {p["last"]}'
            assert n1[0] == '4' and want in text, ('fsck.ext2 -fn on PAX', n1, want)
            assert y[0] == '1', ('fsck.ext2 -fy on PAX', y)
            assert n2[0] == '0' and CLEAN in text, ('fsck.ext2 -fn after the repair', n2)
            e = run(['e2fsck', '-fn', image], work / (label + '.e2fsck-after.log'))
            assert e.returncode == 0, ('e2fsck -fn after PAX repaired', e.returncode, e.stdout[-400:])
            bound = int(floor[2]) + extra
            assert int(n1[2]) <= bound, ('peak on PAX', int(n1[2]), 'KiB over', bound, figures)
            figures[controller] = {'floor_kib': int(floor[2]), 'check_peak_kib': int(n1[2]), 'check_seconds': float(n1[1]),
                                   'repair_seconds': float(y[1]), 'recheck_seconds': float(n2[1]), 'memory': memory}
        verdict(name, 'PASS', json.dumps(figures))
    except Exception as err:  # every failure is this row's FAIL, never a silent stop
        verdict(name, 'FAIL', repr(err)[:600])
    finally:
        image.unlink(missing_ok=True)
        (work / (name + '.planted.img')).unlink(missing_ok=True)


def main():
    if local:
        src = work / 'tree'
        tree(src)
        nothing_c = work / 'nothing.c'
        nothing_c.write_text('int main(void) { return 0; }\n')
        peakrun, nothing = static('peakrun', here / 'peakrun.c'), static('nothing', nothing_c)
        row('F-pax-500G', 500000000000, 'dense', [('virtio', '2G')], peakrun, nothing, src)
        row('F-pax-owner', 244173745 * 4096, 'default', [('virtio', '2G'), ('ahci', '2G')], peakrun, nothing, src)
        row('F-pax-owner-ext3', 244173745 * 4096, 'default', [('ahci', '2G')], peakrun, nothing, src, ext3=True)
        row('F-pax-16T', (1 << 44) - 4096, 'dense', [('ahci', '4G')], peakrun, nothing, src)
    else:
        for name in ROWS:
            verdict(name, 'SKIP', 'local-only: PAX reads every inode table under KVM; run with PAX_FSCK_LOCAL_BIG=1')
    missing = [r for r in ROWS if len(verdicts.get(r, [])) != 1]
    skipped = sorted(r for r in ROWS if verdicts.get(r) == ['SKIP'])
    want = [] if local else sorted(ROWS)
    if missing or skipped != want:
        verdict('F-pax-local-skips', 'FAIL', json.dumps({'without_one_verdict': missing, 'skipped': skipped, 'expected': want}))
    else:
        verdict('F-pax-local-skips', 'PASS', json.dumps({'skipped': skipped, 'local': local}))
    failed = [r for r, v in verdicts.items() if 'FAIL' in v]
    print(f'pax-capacity: {sum(v == ["PASS"] for v in verdicts.values())} pass, {len(skipped)} skip, {len(failed)} fail',
          flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
