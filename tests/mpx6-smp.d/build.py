#!/usr/bin/env python3
"""SMP-BUILD's boot, timed from outside (the processor census's method): tools/qemu-halt boots the fixture's
image at `-smp N` with 2 GiB, and each BENCH BEGIN/END line is stamped by the host's monotonic clock as
it lands in the serial log (2 ms observation grain; the times include fork, exec and wait, and the
markers' own serial cost, the same in both batches). The stamps go to SERIAL.times as JSON
([round, jobs, seconds], …, the build's batches) and SERIAL.mtimes ([round, jobs, workload, seconds], every batch,
a mix's tagged `mix=W`); rows.py --kind build judges them with the transcript.

  python3 -I tests/mpx6-smp.d/build.py FIRMWARE N TIMEOUT ELF ISO SERIAL [--end halt|poweroff]
      [--pin CPUS --house CPUS] [--topology SOCKETS,CORES,THREADS] [--qemu ARG]...

The Linux bar's options (notes/linux-bar.md):
  --end poweroff   the guest powers the machine off (the Linux guest's first process does): tools/qemu-run boots it
                   and QEMU's exit is the end; ELF is not read (give `-`)
  --pin CPUS --house CPUS   QEMU is named with its threads' names (`-name lb,debug-threads=on`); this script and
                   everything it starts run on the housekeeping CPUs (HOUSE), and each `CPU k/KVM` thread is moved to
                   the k-th of CPUS as soon as it exists, every other QEMU thread kept on HOUSE (each BEGIN checks
                   again). SERIAL.pin holds each QEMU thread's affinity read back from /proc after the pinning and at
                   BENCH DONE, and this script's own; SERIAL.quiet each host processor's busy and total jiffies
                   (/proc/stat) at each batch's BEGIN and END stamp; SERIAL.host QEMU's AnonHugePages and the package
                   temperature at the start and the end
  --topology S,C,T `-smp N,sockets=S,cores=C,threads=T`
  --qemu ARG       one more QEMU argument, after the ones above (`-cpu max,kvm=off`)

Exit: tools/qemu-halt's status (0 when the kernel halted after the bench), or tools/qemu-run's (0 when the guest
powered off).
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True
pos = sys.argv[1:7]
if len(pos) != 6:
    sys.exit(__doc__)
fw, n, timeout, elf, iso, serial = pos
end, pin, house, topo, extra = 'halt', None, None, None, []
rest = sys.argv[7:]
while rest:
    k = rest[0]
    if k in ('--end', '--pin', '--house', '--topology', '--qemu') and len(rest) > 1:
        v, rest = rest[1], rest[2:]
        if k == '--end':
            end = v
        elif k == '--pin':
            pin = v
        elif k == '--house':
            house = v
        elif k == '--topology':
            topo = v
        else:
            extra.append(v)
    else:
        sys.exit(f'build.py: not an option: {k}')
if end not in ('halt', 'poweroff') or (pin is None) != (house is None):
    sys.exit('build.py: --end halt|poweroff; --pin and --house go together')


def cpus(s):
    out = []
    for part in s.split(','):
        lo, _, hi = part.partition('-')
        out += range(int(lo), int(hi or lo) + 1)
    return out


S = cpus(pin) if pin else []
H = set(cpus(house)) if house else set()
if pin and len(S) != int(n):
    sys.exit(f'build.py: --pin names {len(S)} CPUs for {n} processors')
root = Path(__file__).resolve().parent.parent.parent
log = Path(serial)
smp = n if not topo else f'{n},sockets={topo.split(",")[0]},cores={topo.split(",")[1]},threads={topo.split(",")[2]}'
qargs = ['-smp', smp, '-m', '2048'] + (['-name', 'lb,debug-threads=on'] if pin else []) + extra
if end == 'halt':
    cmd = [str(root / 'tools/qemu-halt'), '--firmware', fw, '--timeout', timeout, '--no-screen', '--serial', serial,
           '--elf', elf, '--marker', 'halt'] + [x for q in qargs for x in ('--qemu', q)] + [iso]
else:
    cmd = [str(root / 'tools/qemu-run'), '--firmware', fw, '--timeout', timeout, '--no-screen', '--serial', serial,
           iso, '--'] + qargs


def stat():
    """{cpu: [busy, total]} jiffies from /proc/stat (the host's, inside a container too)."""
    out = {}
    with open('/proc/stat') as f:
        for line in f:
            m = re.match(r'cpu(\d+) (.*)', line)
            if m:
                v = [int(x) for x in m[2].split()]
                busy = v[0] + v[1] + v[2] + v[5] + v[6] + (v[7] if len(v) > 7 else 0)  # user nice system irq softirq steal
                out[m[1]] = [busy, busy + v[3] + v[4]]
    return out


def allowed(path):
    try:
        m = re.search(r'^Cpus_allowed_list:\s*(\S+)$', Path(path).read_text(), re.M)
        return m[1] if m else '?'
    except OSError:
        return '?'


def descendants(top):
    kids = {}
    for p in Path('/proc').iterdir():
        if p.name.isdigit():
            try:
                ppid = int(p.joinpath('stat').read_text().rsplit(')', 1)[1].split()[1])
            except (OSError, IndexError, ValueError):
                continue
            kids.setdefault(ppid, []).append(int(p.name))
    out, todo = [], [top]
    while todo:
        x = todo.pop()
        for c in kids.get(x, []):
            out.append(c)
            todo.append(c)
    return out


def qemu_pid(top):
    for p in descendants(top):
        try:
            if Path(f'/proc/{p}/comm').read_text().startswith('qemu-system'):
                return p
        except OSError:
            pass
    return None


def threads(q):
    out = []
    for t in sorted(Path(f'/proc/{q}/task').iterdir(), key=lambda p: int(p.name)):
        try:
            out.append((int(t.name), t.joinpath('comm').read_text().strip()))
        except OSError:
            pass
    return out


def place(q):
    """vCPU k to S[k], every other thread to H; True once all N vCPU threads were found and placed."""
    found = 0
    for tid, name in threads(q):
        m = re.fullmatch(r'CPU (\d+)/KVM', name)
        try:
            if m and int(m[1]) < len(S):
                os.sched_setaffinity(tid, {S[int(m[1])]})
                found += 1
            elif not m and not set(os.sched_getaffinity(tid)) <= H:
                os.sched_setaffinity(tid, H)
        except OSError:
            pass
    return found == len(S)


def snapshot(q, at):
    th = [{'tid': tid, 'name': name, 'allowed': allowed(f'/proc/{q}/task/{tid}/status')} for tid, name in threads(q)] \
        if q else []
    return {'at': at, 'threads': th}


def host_facts():
    f = {}
    for h in Path('/sys/class/hwmon').glob('hwmon*'):
        try:
            if h.joinpath('name').read_text().strip() == 'coretemp':
                f['package_c'] = int(h.joinpath('temp1_input').read_text()) / 1000
        except (OSError, ValueError):
            pass
    return f


if pin:
    os.sched_setaffinity(0, H)  # this script, qemu-halt or qemu-run, and QEMU's threads until moved
seen, begins, times, mtimes = 0, {}, [], []
quiet = {'cpus': sorted(int(c) for c in stat()), 'batches': []} if pin else None
pinfile = {'self': allowed('/proc/self/status'), 'snapshots': []}
hostf = {'start': host_facts()}
qpid, placed, buf, off = None, False, '', 0
start = last = time.monotonic()
with open(serial + '.qemu', 'w') as f:
    p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT)
    while True:
        if pin and not placed:
            qpid = qpid or qemu_pid(p.pid)
            if qpid and place(qpid):
                placed = True
                pinfile['snapshots'].append(snapshot(qpid, 'pinned'))
            elif time.monotonic() - start > 20:
                placed = True  # never found: SERIAL.pin says what there was, and LB-PIN is red
                pinfile['snapshots'].append(snapshot(qpid, 'pinned'))
        if log.exists():
            with log.open('rb') as fh:
                fh.seek(off)
                data = fh.read()
            off += len(data)
            buf += data.decode(errors='replace').replace('\r', '')
            *lines, buf = buf.split('\n')
            for line in lines:
                m = re.fullmatch(r'BENCH (BEGIN|END) round=(\d+) jobs=(\d+)(?: mix=(\S+))?(.*)', line)
                if not m:
                    if line == 'BENCH DONE' and pin:
                        pinfile['snapshots'].append(snapshot(qpid, 'done'))
                        if qpid:
                            try:
                                sm = Path(f'/proc/{qpid}/smaps_rollup').read_text()
                                hostf['anon_huge_kib'] = int(re.search(r'^AnonHugePages:\s+(\d+)', sm, re.M)[1])
                                hostf['rss_kib'] = int(re.search(r'^Rss:\s+(\d+)', sm, re.M)[1])
                            except (OSError, TypeError):
                                pass
                        hostf['done'] = host_facts()
                    continue
                now, key = time.monotonic(), (int(m[2]), int(m[3]), m[4] or 'build')
                if m[1] == 'BEGIN':
                    begins[key] = (now, stat() if pin else None)
                    if pin and qpid:
                        place(qpid)
                elif key in begins:
                    t0, s0 = begins.pop(key)
                    secs = round(now - t0, 6)
                    if key[2] == 'build':
                        times.append([key[0], key[1], secs])
                    mtimes.append([key[0], key[1], key[2], secs])
                    if pin:
                        quiet['batches'].append({'key': list(key), 'begin': s0, 'end': stat()})
        if p.poll() is not None:
            break
        if time.monotonic() - last >= 60:
            print(f'mpx6-smp: build boot at {n} running {time.monotonic() - start:.0f} s', flush=True)
            last = time.monotonic()
        try:
            p.wait(timeout=0.002)
        except subprocess.TimeoutExpired:
            pass
Path(serial + '.times').write_text(json.dumps(times))
Path(serial + '.mtimes').write_text(json.dumps(mtimes))
if pin:
    Path(serial + '.pin').write_text(json.dumps(pinfile))
    Path(serial + '.quiet').write_text(json.dumps(quiet))
    Path(serial + '.host').write_text(json.dumps(hostf))
sys.exit(p.returncode)
