#!/usr/bin/env python3
"""Cut inside ext2.wrun for the real installer's burrowd.pax-tmp.

Capture the exact volume/inode from ext2.add, then break at the first
ext2.wrun of that inode at or past CUT_AT (6 MiB, inside the double
indirect blocks), never on serial output or a timer. Every block a write
makes comes from wrun, whether its caller asks there or through ext2.wspan.
Resume the same put_file
operation after reboot. All filesystem inspection before the resume is
read-only. Repair is tested only afterwards, on a separate scratch copy.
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

repo, work = map(Path, sys.argv[1:3])
firmware = sys.argv[3]
assert firmware in ('bios', 'uefi')
leg = work / ('cut-' + firmware)
leg.mkdir(exist_ok=False)
failed = []
CUT_AT = 6 * 1024 * 1024
# pax#575: the cut phase waits by progress. gdb appends a line to cut.stops at every stop of either breakpoint; the
# row fails by name when no stop comes within BOOT_LIMIT of QEMU's start, when stops have begun and then none comes
# for QUIET_LIMIT, or when the trigger has not come TOTAL_LIMIT after QEMU's start. A slow host stretches the stops
# but keeps them coming; a stopped guest or debugger is named, with its state, before the power is cut.
BOOT_LIMIT = 220
QUIET_LIMIT = 60
TOTAL_LIMIT = 900


def run(args, **kw):
    return subprocess.run([str(x) for x in args], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, **kw)


def row(name, ok, detail):
    print(('PASS ' if ok else 'FAIL ') + name + ': ' + detail, flush=True)
    if not ok:
        failed.append(name)


def debug(image, command, write=False):
    p = run(['debugfs', *(['-w'] if write else []), '-R', command, image])
    assert p.returncode == 0, p.stdout
    return p.stdout


def fsck(image, name):
    p = run(['e2fsck', '-fn', image])
    (leg / (name + '.fsck')).write_text(p.stdout)
    # Fail closed: every substantive diagnostic must be a leak: a block or
    # inode marked in use that nothing holds ("-" in a bitmap difference),
    # an orphan inode, or a free count. A "+" difference (in use, marked
    # free), i_blocks, i_size, a directory entry, a duplicate name, a link
    # count or a multiply-claimed block is damage, never a leak.
    allowed = [r'e2fsck .*', r'Pass [1-5]: .*',
               r'\S+: \d+/\d+ files .*', r'\S+: \d+/\d+ files, .*',
               r'.*: \*+ WARNING: Filesystem still has errors \*+',
               r'(Block|Inode) bitmap differences:( +-(\d+|\(\d+--\d+\)))+',
               r'Free (blocks|inodes) count wrong( for group #\d+)? \(\d+, counted=\d+\)\.',
               r'Fix\? no', r'Unattached inode \d+',
               r'Connect to /lost\+found\? no', r'Unattached zero-length inode \d+\.  Clear\? no']
    unexpected = [l for l in p.stdout.splitlines() if l.strip() and
                  not any(re.fullmatch(a, l) for a in allowed)]
    row('write-cut-' + name + '-leaks-only', p.returncode in (0, 4) and not unexpected,
        'e2fsck exit %d; unexpected=%r' % (p.returncode, unexpected))


def names(image, name, require_tmp=False):
    listing = debug(image, 'ls -l /bin')
    (leg / (name + '.directory')).write_text(listing)
    entries = re.findall(r'^\s*(\d+)\s+(\d+)\s+\([^)]*\).*?\s(\S+)\s*$', listing, re.M)
    seen = set()
    good = bool(entries)
    found_tmp = False
    for ino, mode, filename in entries:
        if filename in ('.', '..'):
            continue
        if filename in seen:
            good = False
        seen.add(filename)
        st = debug(image, 'stat <' + ino + '>')
        bit = debug(image, 'testi <' + ino + '>')
        (leg / (name + '.inode-' + ino)).write_text(st + bit)
        good = good and int(mode, 8) != 0 and 'is marked in use' in bit
        good = good and bool(re.search(r'Links:\s+[1-9]\d*', st))
        if filename == 'burrowd.pax-tmp':
            found_tmp = True
            size = re.search(r'Size:\s+(\d+)', st)
            good = good and size is not None and int(size[1]) < 16777216
    row('write-cut-' + name + '-names', good and (found_tmp or not require_tmp),
        'no duplicate, zero or unused inode names; temporary present=' + str(found_tmp))


image = leg / 'root.img'
with image.open('wb') as f:
    f.truncate(64 * 1024 * 1024)
p = run(['mke2fs', '-q', '-F', '-t', 'ext2', '-b', '4096', '-I', '256',
         '-O', 'filetype,sparse_super,large_file,^resize_inode,^dir_index,^ext_attr', image])
assert p.returncode == 0, p.stdout
old = leg / 'old'
old.write_text('previous burrowd\n')
debug(image, 'mkdir /bin', True)
debug(image, 'write %s /bin/burrowd' % old, True)
assert run(['e2fsck', '-fn', image]).returncode == 0
symbols = run(['nm', work / 'kernel.elf'], check=True).stdout

def symbol(stem):
    found = re.findall(r'^([0-9a-f]+) T _Wext2\.' + stem + r'\$\S+$', symbols, re.M)
    assert len(found) == 1, (stem, found)
    return int(found[0], 16)

# An ephemeral loopback port, not a shared service or a fixed pool port.
with socket.socket() as s:
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
serial = leg / 'cut.serial'
pidfile = leg / 'qemu.pid'
args = [repo / 'tools/qemu-run', '--firmware', firmware, '--serial', serial,
        '--timeout', str(TOTAL_LIMIT + 60), work / 'write-cut.iso', '--', '-m', '1G',
        '-drive', 'file=%s,if=none,id=d0,format=raw' % image,
        '-device', 'virtio-blk-pci,drive=d0', '-gdb', 'tcp:127.0.0.1:%d' % port,
        '-S', '-pidfile', pidfile]
(leg / 'command.json').write_text(json.dumps([str(x) for x in args], indent=2))
trigger = leg / 'trigger.json'
done = leg / 'cut.done'
stops = leg / 'cut.stops'
script = leg / 'cut.gdb'
script.write_text('''set confirm off
set pagination off
set architecture i386:x86-64
file %s
target remote 127.0.0.1:%d
python
import gdb, json, time
from pathlib import Path
wanted = b'burrowd.pax-tmp'
captured = {}
def reg(name): return int(gdb.parse_and_eval('$' + name)) & ((1 << 64) - 1)
def note(kind, detail):
    # One line a stop, for the harness's progress: the kind, the time, the temporary's offset or the capture.
    with open(%r, 'a') as f:
        f.write(kind + ' ' + repr(time.time()) + ' ' + detail + '\\n')
class Write(gdb.Breakpoint):
    def stop(self):
        # Native wolf puts the tuple's hidden result pointer last (r8).
        mine = bool(captured) and reg('rdi') == captured['volume'] and reg('rsi') == captured['inode']
        off = reg('rdx') if mine else 0
        note('wrun', str(off) if mine else '-')
        if mine and off >= %d:
            captured['offset'] = off
            captured['pc'] = reg('rip')
            Path(%r).write_text(json.dumps(captured))
            return True
        return False
class Add(gdb.Breakpoint):
    def stop(self):
        # gdb forbids changing breakpoints inside stop(): the first capture
        # holds, later adds are passed over.
        first = not captured
        if not captured and reg('rcx') == len(wanted) and bytes(gdb.selected_inferior().read_memory(reg('rdx'), len(wanted))) == wanted:
            captured.update(volume=reg('rdi'), inode=reg('r8'), name=wanted.decode())
        note('add', 'captured' if first and captured else '-')
        return False
Write('*0x%x', type=gdb.BP_HARDWARE_BREAKPOINT)
Add('*0x%x', type=gdb.BP_HARDWARE_BREAKPOINT)
end
continue
python
# Remain stopped. Exiting/detaching here could resume the guest before
# the harness cuts power and would turn this into a timing-based row.
while not Path(%r).exists(): time.sleep(.1)
end
quit
''' % (work / 'kernel.elf', port, str(stops), CUT_AT, str(trigger), symbol('wrun'), symbol('add'), str(done)))
def stop_counts():
    """cut.stops summed: ext2.wrun and ext2.add stops, the capture, the temporary's highest offset, the last stop."""
    try:
        lines = [l.split() for l in stops.read_text().splitlines()]
    except OSError:
        lines = []
    w = [l for l in lines if l[0] == 'wrun']
    offs = [int(l[2]) for l in w if l[2] != '-']
    last = max((float(l[1]) for l in lines), default=None)
    return 'wrun %d, add %d, captured %s, highest offset %s, last stop %s' % (
        len(w), len(lines) - len(w), 'yes' if any(l[2] == 'captured' for l in lines if l[0] == 'add') else 'no',
        max(offs) if offs else 'none', ('%.1f s ago' % (time.time() - last)) if last else 'none')


def threads(pid):
    """Each thread of process `pid` from /proc: state, wait channel, CPU and guest milliseconds (Linux only)."""
    out, hz = {}, os.sysconf('SC_CLK_TCK')
    for t in sorted(Path('/proc/%d/task' % pid).iterdir(), key=lambda x: int(x.name)):
        try:
            f = t.joinpath('stat').read_text()
            f = f[f.rindex(')') + 2:].split()
            wchan = t.joinpath('wchan').read_text().strip() or '0'
        except (OSError, ValueError):
            continue
        out[int(t.name)] = (f[0], wchan, (int(f[11]) + int(f[12])) * 1000 // hz, int(f[40]) * 1000 // hz)
    return out


def stall_state(qpid, gpid):
    """Before the power is cut: the stops, gdb and its link to the stub, QEMU's vCPU threads (the ones with guest
    time; QEMU names no threads without debug-threads) twice 2 s apart, and the serial's last lines. Reads only."""
    print('write-cut: no cut; the state before the power is cut:', flush=True)
    print('  stops: ' + stop_counts(), flush=True)
    if not Path('/proc/self/stat').exists():
        print('  no /proc on this host: no gdb or vCPU state', flush=True)
    else:  # each reading on its own: the state is evidence, never the verdict
        try:
            st = Path('/proc/%d/stat' % gpid).read_text()
            print('  gdb: pid %d state %s wchan %s' % (gpid, st[st.rindex(')') + 2:].split()[0],
                                                       Path('/proc/%d/wchan' % gpid).read_text().strip() or '0'),
                  flush=True)
        except (OSError, ValueError) as e:
            print('  gdb unreadable: %r' % e, flush=True)
        try:
            sockets = {}
            for who, pid in (('gdb', gpid), ('qemu', qpid)):
                for fd in Path('/proc/%d/fd' % pid).iterdir():
                    m = re.fullmatch(r'socket:\[(\d+)\]', os.readlink(fd)) if fd.is_symlink() else None
                    if m:
                        sockets[m[1]] = who
            for line in Path('/proc/%d/net/tcp' % gpid).read_text().splitlines()[1:]:
                f = line.split()
                ends = [int(x.rsplit(':', 1)[1], 16) for x in f[1:3]]
                if port in ends:
                    tx, rx = (int(x, 16) for x in f[4].split(':'))
                    print('  stub link: %s end %d>%d %s, %d bytes unsent, %d unread' % (
                        sockets.get(f[9], 'no process'), ends[0], ends[1],
                        {'01': 'established', '0A': 'listening', '08': 'closing (peer closed)'}.get(f[3], 'state ' + f[3]),
                        tx, rx), flush=True)
        except (OSError, ValueError) as e:
            print('  stub link unreadable: %r' % e, flush=True)
        try:
            before = threads(qpid)
            time.sleep(2)
            after = threads(qpid)
            for tid in sorted(after):
                if after[tid][3] > 0 and tid in before:
                    print('  vcpu thread %d: %s/%s then %s/%s, %d ms CPU and %d ms guest in 2 s' % (
                        tid, before[tid][0], before[tid][1], after[tid][0], after[tid][1],
                        after[tid][2] - before[tid][2], after[tid][3] - before[tid][3]), flush=True)
            if not any(t[3] > 0 for t in after.values()):
                print('  no QEMU thread has guest time; every thread:', flush=True)
                for tid in sorted(after):
                    if tid in before:
                        print('  thread %d: %s/%s then %s/%s, %d ms CPU in 2 s' % (
                            tid, before[tid][0], before[tid][1], after[tid][0], after[tid][1],
                            after[tid][2] - before[tid][2]), flush=True)
        except (OSError, ValueError) as e:
            print('  vCPU threads unreadable: %r' % e, flush=True)
    text = serial.read_text(errors='replace') if serial.exists() else ''
    for line in [l for l in text.replace('\r', '').splitlines() if l.strip()][-8:]:
        print('  serial: ' + line[:200], flush=True)


qlog = (leg / 'runner.log').open('wb')
glog = (leg / 'gdb.log').open('wb')
q = subprocess.Popen([str(x) for x in args], stdout=qlog, stderr=subprocess.STDOUT)
(leg / 'runner.pid').write_text(str(q.pid) + '\n')
g = None
stopped = None  # (row, why) when the cut phase is named a failure
try:
    start = time.monotonic()
    while not pidfile.exists():
        assert q.poll() is None, 'QEMU runner stopped before startup'
        assert time.monotonic() < start + BOOT_LIMIT, 'QEMU pidfile timeout'
        time.sleep(.1)
    g = subprocess.Popen(['gdb', '-q', '-nx', '-batch', '-x', str(script)], stdout=glog, stderr=subprocess.STDOUT)
    (leg / 'gdb.pid').write_text(str(g.pid) + '\n')
    next_note = time.monotonic()
    size, changed = 0, None
    while not trigger.exists():
        assert q.poll() is None and g.poll() is None, 'runner/debugger stopped before the write trigger'
        now = time.monotonic()
        grown = stops.stat().st_size if stops.exists() else 0
        if grown != size:
            size, changed = grown, now
        if changed is None and now - start >= BOOT_LIMIT:
            stopped = ('write-cut-boot', 'no stop at ext2.add or ext2.wrun within %d s of QEMU starting' % BOOT_LIMIT)
        elif changed is not None and now - changed >= QUIET_LIMIT:
            stopped = ('write-cut-progress', 'no ext2.add or ext2.wrun stop for %d s' % QUIET_LIMIT)
        elif now - start >= TOTAL_LIMIT:
            stopped = ('write-cut-progress', 'no trigger within %d s of QEMU starting, the stops still coming' % TOTAL_LIMIT)
        if stopped:
            stall_state(int(pidfile.read_text()), g.pid)
            break
        if now >= next_note:
            print('write-cut: waiting for burrowd.pax-tmp ext2.wrun at %d bytes (%s)' % (CUT_AT, stop_counts()), flush=True)
            next_note = now + 20
        time.sleep(.1)
    if not stopped:  # else the finally below cuts the power and names the row
        observed = json.loads(trigger.read_text())
        assert observed['name'] == 'burrowd.pax-tmp' and observed['offset'] >= CUT_AT
        # Only this row's QEMU, recorded in its own pidfile at launch.
        qemu_pid = int(pidfile.read_text())
        os.kill(qemu_pid, signal.SIGKILL)
        q.wait(timeout=15)
        done.write_text('power cut while stopped inside ext2.wrun\n')
        g.wait(timeout=15)
        row('write-cut-trigger', True, json.dumps(observed, sort_keys=True))
finally:
    done.touch()
    if q.poll() is None:
        # Our wrapper owns its QEMU and handles TERM by ending and waiting
        # on that one child; no search through the host process table.
        q.terminate()
        q.wait(timeout=15)
    if g is not None and g.poll() is None:
        g.terminate()
        g.wait(timeout=15)
    qlog.close()
    glog.close()
    if stopped:
        row(stopped[0], False, '%s (%s); the state before the cut is above' % (stopped[1], stop_counts()))
        sys.exit(1)

# The temporary's name is on the disk only once an ordered write has put
# its inode there first; either state must hold the invariants, and the
# resume must clean the leftover or create afresh (its row says which).
names(image, 'cut')
fsck(image, 'cut')
# No repair or image mutation between the cut and this reboot.
resume = leg / 'resume.serial'
p = run([repo / 'tools/qemu-halt', '--firmware', firmware, '--serial', resume,
         '--timeout', '240', '--elf', work / 'kernel.elf', '--marker', 'halt|PANIC .*',
         '--qemu', '-m', '--qemu', '1G', '--qemu', '-drive',
         '--qemu', 'file=%s,if=none,id=d0,format=raw' % image,
         '--qemu', '-device', '--qemu', 'virtio-blk-pci,drive=d0', work / 'write-cut.iso'])
(leg / 'resume.verdict').write_text(p.stdout)
text = resume.read_text(errors='replace')
finished = 'PASS upgrade-replace: /bin/burrowd digest ' in text
stopped = ('pax-install: cannot inspect temporary path /mnt/bin/burrowd.pax-tmp: filesystem damage or I/O error; stop retrying, power off, boot recovery media, leave the target root partition unmounted and run e2fsck -f on it, then retry the upgrade' in text)
row('write-cut-resume', p.returncode == 0 and (finished or stopped),
    'finished=' + str(finished) + ' exact-stop=' + str(stopped))
if finished:
    out = leg / 'burrowd'
    debug(image, 'dump /bin/burrowd %s' % out)
    row('write-cut-replaced-bytes', out.read_bytes() == (work / 'source').read_bytes(), 'replaced file equals source')
names(image, 'resumed')
fsck(image, 'resumed')
# Verify repairability without laundering the cut or resumed verdict.
repaired = leg / 'repair-copy.img'
shutil.copyfile(image, repaired)
p = run(['e2fsck', '-fy', repaired])
(leg / 'repair.fsck').write_text(p.stdout)
check = run(['e2fsck', '-fn', repaired])
(leg / 'repaired.fsck').write_text(check.stdout)
row('write-cut-repair-clean', p.returncode in (0, 1) and check.returncode == 0,
    'repair copy: -fy exit %d, -fn exit %d' % (p.returncode, check.returncode))
stats = debug(image, 'stats')
row('write-cut-unclean-preserved', bool(re.search(r'Filesystem state:\s+not clean', stats)),
    'unclean cut root was not marked clean on resumed unmount')

# A leftover that a sync did put on the disk: a valid, partial temporary (3
# MiB of other bytes) beside the old /bin/burrowd on a clean root, made
# offline. The same put_file must remove it through tmp_of and finish, on a
# root e2fsck finds clean after, with no name twice.
left = leg / 'leftover.img'
with left.open('wb') as f:
    f.truncate(64 * 1024 * 1024)
p = run(['mke2fs', '-q', '-F', '-t', 'ext2', '-b', '4096', '-I', '256',
         '-O', 'filetype,sparse_super,large_file,^resize_inode,^dir_index,^ext_attr', left])
assert p.returncode == 0, p.stdout
partial = leg / 'partial'
partial.write_bytes(bytes(range(255, -1, -1)) * (3 * 4096))
debug(left, 'mkdir /bin', True)
debug(left, 'write %s /bin/burrowd' % old, True)
debug(left, 'write %s /bin/burrowd.pax-tmp' % partial, True)
assert run(['e2fsck', '-fn', left]).returncode == 0
names(left, 'leftover', require_tmp=True)
lserial = leg / 'leftover.serial'
p = run([repo / 'tools/qemu-halt', '--firmware', firmware, '--serial', lserial,
         '--timeout', '240', '--elf', work / 'kernel.elf', '--marker', 'halt|PANIC .*',
         '--qemu', '-m', '--qemu', '1G', '--qemu', '-drive',
         '--qemu', 'file=%s,if=none,id=d0,format=raw' % left,
         '--qemu', '-device', '--qemu', 'virtio-blk-pci,drive=d0', work / 'write-cut.iso'])
(leg / 'leftover.verdict').write_text(p.stdout)
ltext = lserial.read_text(errors='replace')
row('write-cut-leftover-resume', p.returncode == 0 and 'PASS upgrade-replace: /bin/burrowd digest ' in ltext,
    'the leftover temporary removed by tmp_of, the replace finished')
out = leg / 'leftover-burrowd'
debug(left, 'dump /bin/burrowd %s' % out)
row('write-cut-leftover-bytes', out.read_bytes() == (work / 'source').read_bytes(), 'replaced file equals source')
names(left, 'leftover-after')
lf = run(['e2fsck', '-fn', left])
(leg / 'leftover-after.fsck').write_text(lf.stdout)
row('write-cut-leftover-clean', lf.returncode == 0, 'e2fsck -fn exit %d after the leftover was removed and the replace synced' % lf.returncode)
sys.exit(1 if failed else 0)
