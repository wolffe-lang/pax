#!/usr/bin/env python3
"""How long the machine stands still while the flusher commits on a slow disk (pax#913, pax#957, pax#1248).

The kernel is the shipped one. What is slow is its disk: QEMU's AHCI disks are served over a unix socket by the NBD
server in this file, which holds each FLUSH for a set time before it answers, and keeps what was written since the last
FLUSH in memory only, so ending QEMU is a power cut. The guest's one program is tests/mpx6-ext2-cache.d/standstill.c.

Legs (processors, FLUSH held for):
  free-4, free-1   4 and 1, 0 ms: the rig's own floor
  held-4, held-1   4 and 1, 900 ms: a commit's two FLUSHes outlast the 1,000 rounds the flusher waited off the lock
  mapped           4, 900 ms: held-4 with a file changed through a shared mapping, larger than the block cache
  busy-1           1; no FLUSH held, each write takes 0.5 ms, and the flusher has 400 of them at a turn: a disk of 2,000
                   writes a second
  ticket, skip     4; /b's disk 400 ms, the others 0: a commit stays inside those rounds
  lost             4; /b's disk 125 s, from the guest's word on (a mount has FLUSHes of its own): past the 120 s the AHCI
                   driver gives a FLUSH
  wide             4, 0 ms: 24 MiB changed through a shared mapping, written by the flusher alone
Rows:
  FLUSHER-STANDSTILL-<leg>  the longest time between two ends of a small locked call made in a loop: under 10 ms
  FLUSHER-PROCESSOR-busy-1  the same longest time there: nothing waits for the lock, so what is longer than 10 ms is the flusher
                            keeping the one processor to itself while it waits
  FLUSHER-UNDER-<leg>       the flusher's budgets spent, and the FLUSHes and journal writes awaited under the kernel
                            lock, over the window: none. A count: the host cannot decide it
  FLUSHER-TYPING-<leg>      a USB key down or up every 25 ms, each press stamped by a program: the longest time between two
                            presses, less the 50 ms between them and what the host was late: under 10 ms
  FLUSHER-KEPT-<leg>        each file whose fsync answered 0 is on the disk after the cut, whole, and the volume is clean
  FLUSHER-TICKET            a volume unmounted while the flusher waits for its commit: no budget spent, and the next
                            volume committed within a second, in every round; at least one round met the wait
  SYNC-VOLUMES              sync(2) answered 0 while a volume before it was unmounted: the next volume's file is on its disk
                            after the cut
  FLUSHER-LOST              a FLUSH that never comes back is given up (the driver says so), the next volume is committed,
                            and an fsync on the lost one fails
  FLUSHER-RATE              the 24 MiB are on their way in under 2.5 s from the first write to the last: a turn of the
                            sync that finds the disk idle is not followed by a sleep. A time
tests/mpx6-ext2-cache's row `standstill` runs held-4, ticket, skip and lost and judges the counts; the times want a host
with nothing else on it.
A time is void, not red, when the same row of the free leg with as many processors is not under 10 ms.

  standstill.py run OUT ISO PROBE [LEG...]   boot the legs, OUT/<leg>/ each; then judge
  standstill.py judge OUT [ROW,ROW...]       exit 0 if exactly these rows are red (none, if absent) and none is void
  standstill.py serve-check OUT              QEMU opens a disk of this server (no kernel)
  standstill.py --selftest"""
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

LIMIT_US = 10000
WIDE = 24 << 20
SECONDS, ROUNDS, KEPT, KEPT_BYTES = 60, 4, 5, 65536
KEY_S = 0.025
WRITE_MS = {'busy-1': 0.5}
LEGS = {'free-4': (4, (0,)), 'held-4': (4, (900,)), 'free-1': (1, (0,)), 'held-1': (1, (900,)), 'mapped': (4, (900,)), 'busy-1': (1, (0,)), 'ticket': (4, (0, 400, 0)),
        'skip': (4, (0, 400, 0)), 'lost': (4, (0, 125000, 0)), 'wide': (4, (0,))}
PROFILE = '^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,^ext_attr,^resize_inode,^dir_index,^orphan_file'
PAGE = 4096
# --- the disk ----------------------------------------------------------------------------------------------------
# The NBD protocol's fixed newstyle handshake and simple replies (the protocol's own document, doc/proto.md).
OPT_MAGIC, REPLY_MAGIC, REQUEST, SIMPLE = 0x49484156454F5054, 0x3E889045565A9, 0x25609513, 0x67446698
HAS_FLAGS, SEND_FLUSH = 1, 4


class Disk:
    """One client, one request at a time. `log`: (start, end) of each FLUSH that had something to write."""

    def __init__(self, image, path, hold_ms, write_ms=0):
        self.f = open(image, 'r+b', buffering=0)
        self.size = os.fstat(self.f.fileno()).st_size
        self.write_s = write_ms / 1000
        self.hold, self.pages, self.log, self.writes, self.error = hold_ms / 1000, {}, [], 0, None
        self.when = []  # (time, bytes) of each write
        self.s = socket.socket(socket.AF_UNIX)
        self.s.bind(path)
        self.s.listen(1)
        self.t = threading.Thread(target=self.serve, daemon=True)
        self.t.start()

    def take(self, n):
        b = bytearray()
        while len(b) < n:
            x = self.c.recv(n - len(b))
            if not x:
                raise EOFError
            b += x
        return bytes(b)

    def serve(self):
        try:
            self.c, _ = self.s.accept()
            if self.handshake():
                while self.one():
                    pass
        except (EOFError, ConnectionError):
            pass
        except Exception as e:  # said by the leg: a disk that failed is no verdict on the kernel
            self.error = repr(e)
            self.c.close()

    def handshake(self):
        self.c.sendall(b'NBDMAGIC' + struct.pack('>QH', OPT_MAGIC, 3))
        flags, = struct.unpack('>I', self.take(4))
        while True:
            magic, opt, n = struct.unpack('>QII', self.take(16))
            if magic != OPT_MAGIC:
                raise ValueError('option magic')
            self.take(n)
            say = lambda kind, data=b'': self.c.sendall(struct.pack('>QIII', REPLY_MAGIC, opt, kind, len(data)) + data)
            if opt in (6, 7):  # INFO, GO
                say(3, struct.pack('>HQH', 0, self.size, HAS_FLAGS | SEND_FLUSH))
                say(1)
                if opt == 7:
                    return True
            elif opt == 1:  # EXPORT_NAME
                self.c.sendall(struct.pack('>QH', self.size, HAS_FLAGS | SEND_FLUSH) + (b'' if flags & 2 else bytes(124)))
                return True
            elif opt == 2:  # ABORT
                say(1)
                return False
            else:
                say(0x80000001)  # not supported

    def page(self, k):
        got = self.pages.get(k)
        return got if got is not None else os.pread(self.f.fileno(), PAGE, k * PAGE).ljust(PAGE, b'\0')

    def read(self, at, n):
        first, last = at // PAGE, (at + n - 1) // PAGE
        return b''.join(self.page(k) for k in range(first, last + 1))[at - first * PAGE:][:n]

    def write(self, at, data):
        end = time.monotonic() + self.write_s
        done = 0
        while done < len(data):
            k, o = divmod(at + done, PAGE)
            piece = data[done:done + PAGE - o]
            old = self.page(k) if len(piece) < PAGE else b''
            self.pages[k] = piece if len(piece) == PAGE else old[:o] + piece + old[o + len(piece):]
            done += len(piece)
        self.writes += 1
        self.when.append((time.monotonic(), len(data)))
        while time.monotonic() < end: # a sleep this short is longer than asked
            pass

    def flush(self):
        t = time.monotonic()
        if self.pages and self.hold:
            time.sleep(self.hold)
        some = bool(self.pages)
        for k, b in self.pages.items():
            os.pwrite(self.f.fileno(), b[:max(0, self.size - k * PAGE)], k * PAGE)
        self.pages = {}
        if some:
            self.log.append((t, time.monotonic()))

    def one(self):
        magic, _flags, kind, handle, at, n = struct.unpack('>IHHQQI', self.take(28))
        if magic != REQUEST:
            raise ValueError('request magic')
        data, err = b'', 0
        if kind == 2:
            return False
        body = self.take(n) if kind == 1 else b''
        if kind in (0, 1) and (n == 0 or at + n > self.size):
            err = 22
        elif kind == 0:
            data = self.read(at, n)
        elif kind == 1:
            self.write(at, body)
        elif kind == 3:
            self.flush()
        else:
            err = 95
        self.c.sendall(struct.pack('>IIQ', SIMPLE, err, handle) + data)
        return True


# --- the machine -------------------------------------------------------------------------------------------------
class Qmp:
    def __init__(self, path):
        for _ in range(200):
            self.s = socket.socket(socket.AF_UNIX)
            try:
                self.s.connect(path)
                break
            except OSError:
                self.s.close()
                time.sleep(0.05)
        self.s.settimeout(20)
        self.f = self.s.makefile('rw')
        self.f.readline()
        self('qmp_capabilities')

    def __call__(self, what, **args):
        self.f.write(json.dumps({'execute': what, 'arguments': args}) + '\n')
        self.f.flush()
        while True:
            r = json.loads(self.f.readline())
            if 'error' in r:
                raise ValueError(f'{what}: {r["error"]}')
            if 'return' in r:
                return r['return']


class Typist(threading.Thread):
    """The key `a` down and up, 25 ms apart, while `on`; `late`: the longest time between two presses."""

    def __init__(self, qmp):
        super().__init__(daemon=True)
        self.q, self.on, self.late, self.sent, self.error = qmp, True, 0.0, 0, None

    def run(self):
        last, next_, down = None, time.monotonic(), True
        try:
            while self.on:
                self.q('input-send-event', events=[{'type': 'key', 'data': {'down': down, 'key': {'type': 'qcode', 'data': 'a'}}}])
                now = time.monotonic()
                if down:
                    self.sent += 1
                    self.late = max(self.late, now - last if last else 0)
                    last = now
                down = not down
                next_ = max(next_ + KEY_S, now)
                time.sleep(max(0, next_ - time.monotonic()))
        except (OSError, ValueError) as e:
            self.error = repr(e)


def waits(pid, into):
    """The host's part: each processor thread's longest wait for a real one (Linux's schedstat), sampled."""
    seen = {}
    while True:
        try:
            for t in Path(f'/proc/{pid}/task').iterdir():
                if not re.fullmatch(r'CPU \d+/KVM', (t / 'comm').read_text().strip()):
                    continue
                w = int((t / 'schedstat').read_text().split()[1])
                if into['on'] and t.name in seen:
                    into['us'] = max(into['us'], (w - seen[t.name]) // 1000)
                seen[t.name] = w
        except (OSError, ValueError, IndexError):
            return
        time.sleep(0.05)


def argv(*cmd):
    """The command; e2fsprogs from the image tools/e2fs pins, as the suite's other rows, unless PAX_E2FS_NATIVE=1. Its last word is
    the volume's file, in whose directory everything it names is."""
    cmd = [str(c) for c in cmd]
    if cmd[0] in ('mke2fs', 'debugfs', 'e2fsck') and os.environ.get('PAX_E2FS_NATIVE') != '1':
        return [str(Path(__file__).resolve().parents[2] / 'tools/e2fs'), str(Path(cmd[-1]).resolve().parent), *cmd]
    return cmd


def accel():
    """KVM where the host has it, else QEMU's own emulation: the counts are the same, the times are not judged there.
    PAX_SLOWDISK_ACCEL names one."""
    return os.environ.get('PAX_SLOWDISK_ACCEL') or ('kvm' if os.access('/dev/kvm', os.R_OK | os.W_OK) else 'tcg')


def sh(*cmd, ok=(0,)):
    r = subprocess.run(argv(*cmd), capture_output=True, text=True)
    if r.returncode not in ok:
        raise RuntimeError(f'{cmd[0]} exit {r.returncode}: {(r.stdout + r.stderr)[-600:]}')
    return r.stdout


def volume(image, mib, root=None):
    with open(image, 'wb') as f:
        f.truncate(mib << 20)
    sh('mke2fs', '-q', '-F', '-t', 'ext4', '-b', PAGE, '-I', 256, '-O', PROFILE, '-J', 'size=16', '-E', 'nodiscard,root_owner=0:0',
       *(['-d', root] if root else []), image)


def lines(serial):
    return serial.read_text(errors='replace').replace('\r', '').splitlines() if serial.exists() else []


def leg(out, iso, probe, name):
    smp, holds = LEGS[name]
    d = out / name
    root = d / 'root'
    for x in ('etc', 'dev', 'proc', 'sys', 'tmp', 'run'):
        (root / x).mkdir(parents=True)
    (root / 'standstill').write_bytes(Path(probe).read_bytes())
    (root / 'standstill').chmod(0o755)
    (root / 'etc/pax-run').write_text('/standstill ' + {'ticket': f'ticket {ROUNDS}', 'skip': 'skip', 'lost': 'lost', 'wide': 'wide', 'mapped': f'mapped {SECONDS}', 'busy-1': f'busy {SECONDS}'}.get(name, f'window {SECONDS}') + '\n')
    disks, args = [], []
    for k, hold in enumerate(holds):
        image = d / f'disk{k}.img'
        volume(image, 256 if k == 0 else 64, root if k == 0 else None)
        disks.append(Disk(image, str(d / f'nbd{k}'), 0 if name == 'lost' else hold, WRITE_MS.get(name, 0)))
        args += ['-drive', f'file=nbd:unix:{d}/nbd{k},if=none,id=d{k},format=raw', '-device', f'ahci,id=c{k}', '-device', f'ide-hd,bus=c{k}.0,drive=d{k}']
    serial = d / 'serial'
    cmd = ['qemu-system-x86_64', '-name', 'pax,debug-threads=on', '-machine', 'q35', '-cpu', 'max', '-accel', accel(), '-m', '2G', '-smp', str(smp),
           '-display', 'none', '-monitor', 'none', '-parallel', 'none', '-nic', 'none', '-no-reboot', '-serial', f'file:{serial}',
           '-qmp', f'unix:{d}/qmp,server=on,wait=off', '-drive', f'file={iso},format=raw,media=cdrom,readonly=on', '-boot', 'd',
           '-device', 'qemu-xhci,id=x', '-device', 'usb-kbd,bus=x.0', *args]
    facts = {'smp': smp, 'held-ms': list(holds)}
    host = {'on': False, 'us': 0}
    q = subprocess.Popen(cmd, stdout=(d / 'qemu.log').open('w'), stderr=subprocess.STDOUT)
    typist = None
    try:
        threading.Thread(target=waits, args=(q.pid, host), daemon=True).start()
        qmp = Qmp(str(d / 'qmp'))
        end = time.monotonic() + 420
        while True:
            seen = lines(serial)
            if name == 'wide' and 'STAND wide' in seen and not host['on']:
                host['on'], facts['from'] = True, time.monotonic()
            if name == 'lost' and 'STAND hold' in seen:
                disks[1].hold = holds[1] / 1000
                host['on'] = True
            if 'STAND type' in seen and typist is None:
                host['on'] = True
                typist = Typist(qmp)
                typist.start()
            if 'STAND typed-over' in seen and typist and typist.on:
                typist.on = host['on'] = False
            bad = [x for x in seen if x.startswith(('PANIC ', 'STAND broken'))]
            if 'STAND cut' in seen or bad:
                facts['bad'] = bad
                break
            if q.poll() is not None or time.monotonic() > end:
                facts['bad'] = ['QEMU ended' if q.poll() is not None else 'no end in 420 s']
                break
            time.sleep(0.05)
    finally:
        q.kill()
        q.wait()
    if typist:
        typist.on = False
        typist.join(5)
        facts |= {'sent': typist.sent, 'host-press-us': int(typist.late * 1e6)}
    facts['host-wait-us'] = host['us']
    facts['flushes'] = [len(x.log) for x in disks]
    facts['writes'] = [x.writes for x in disks]
    facts['bad'] += [f'disk: {x.error}' for x in disks if x.error] + ([f'typist: {typist.error}'] if typist and typist.error else [])
    if name == 'wide':
        since = facts.pop('from', 1e18)
        some, done = [x for x in disks[0].when if x[0] > since], 0
        for t, n in some:
            done += n
            if done >= WIDE:
                facts['wide-us'] = int((t - some[0][0]) * 1e6)
                break
        facts['wide-bytes'] = done
    elif not facts['bad'] and len(holds) == 1:
        facts['kept'], facts['clean'] = after(d / 'disk0.img', FILES | ({'/mapped': b'M' * MAPPED} if name == 'mapped' else {}))
    if not facts['bad'] and name == 'skip':
        facts['kept'], facts['clean'] = after(d / 'disk2.img', {'/f0': b'a' * PAGE})
    (d / 'facts.json').write_text(json.dumps(facts, sort_keys=True) + '\n')
    for x in disks:
        x.f.close()
        Path(x.f.name).unlink()
    for x in [d / 'qmp', *d.glob('nbd*')]:
        x.unlink(missing_ok=True)
    shutil.rmtree(root)


FILES, MAPPED = {f'/kept{i}': bytes([65 + i]) * KEPT_BYTES for i in range(KEPT)}, 8 << 20


def after(image, files):
    """The disk as the cut left it: its log replayed by e2fsprogs, then (files kept whole, clean)."""
    first = subprocess.run(argv('e2fsck', '-p', image), capture_output=True, text=True).returncode
    clean = first in (0, 1) and subprocess.run(argv('e2fsck', '-fn', image), capture_output=True).returncode == 0
    kept = 0
    for path, data in files.items():
        r = subprocess.run(argv('debugfs', '-R', f'cat {path}', image), capture_output=True)
        kept += r.stdout == data
    return kept, clean


# --- the rows ----------------------------------------------------------------------------------------------------
def numbers(seen, head):
    for x in seen:
        if x.startswith(head + ' '):
            return {k: int(v) for k, v in re.findall(r'([\w-]+) (\d+)', x[len('STAND '):])}
    return None


def rows(legs):
    """legs: name -> (serial's lines, facts). row -> (green, void, what it saw)"""
    out = {}
    floor = {}
    for name in ('free-4', 'free-1', 'held-4', 'held-1', 'mapped', 'busy-1'):
        if name not in legs:
            continue
        seen, facts = legs[name]
        calls, keys = numbers(seen, 'STAND calls'), numbers(seen, 'STAND keys')
        a, b = numbers(seen, 'STAND before'), numbers(seen, 'STAND after')
        if facts['bad'] or not (calls and keys and a and b):
            why = '; '.join(facts['bad']) or 'a line is missing'
            for r in ('PROCESSOR' if name == 'busy-1' else 'STANDSTILL', 'UNDER', 'TYPING', 'KEPT'):
                out[f'FLUSHER-{r}-{name}'] = (False, True, why)
            continue
        host = f"host-wait-us {facts['host-wait-us']}"
        still = calls['longest-us']
        extra = max(0, keys['longest-gap-us'] - max(int(2e6 * KEY_S), facts['host-press-us']))
        if name.startswith('free'):
            floor['still' + name[-1]], floor['typed' + name[-1]] = still, extra
        void = lambda what: floor.get(what + str(facts['smp']), LIMIT_US) >= LIMIT_US
        kind = 'PROCESSOR' if name == 'busy-1' else 'STANDSTILL'
        few = name == 'busy-1' and facts['writes'][0] < 3000  # the flusher had its hundreds of requests
        out[f'FLUSHER-{kind}-{name}'] = (still < LIMIT_US and calls['calls'] > 0, few or void('still'),
                                            f"longest-us {still} over-10ms {calls['over-10ms']} calls {calls['calls']} writes {facts['writes'][0]} {host}")
        out[f'FLUSHER-TYPING-{name}'] = (extra < LIMIT_US and keys['keys'] > 100, void('typed'),
                                        f"extra-us {extra} keys {keys['keys']} sent {facts['sent']} host-press-us {facts['host-press-us']} {host}")
        moved = {k: b[k] - a[k] for k in ('budget', 'flush', 'journal', 'data', 'meta-read', 'meta-write', 'under-us')}
        flushed = facts['flushes'][0] >= 10  # the flusher had commits to write
        out[f'FLUSHER-UNDER-{name}'] = (moved['budget'] == moved['flush'] == moved['journal'] == 0, not flushed,
                                       ' '.join(f'{k} {v}' for k, v in moved.items()) + f" flushes {facts['flushes'][0]}")
        said = sum(x.startswith('STAND kept ') for x in seen)
        out[f'FLUSHER-KEPT-{name}'] = (said == facts['kept'] == KEPT + (name == 'mapped') and facts['clean'], False,
                                      f"synced {said} kept {facts['kept']} clean {int(facts['clean'])}")
    if 'ticket' in legs:
        seen, facts = legs['ticket']
        got = [numbers([x], 'STAND ticket') for x in seen if x.startswith('STAND ticket ')]
        met = [g for g in got if g['unmount-us'] >= 100000]
        ok = len(got) == ROUNDS and all(g['budget'] == 0 and g['next'] == 1 and g['next-us'] < 1000000 for g in got)
        out['FLUSHER-TICKET'] = (ok, bool(facts['bad']) and not got or not met, '; '.join(facts['bad'] + [
            f"round {g['ticket']}: budget {g['budget']} unmount-us {g['unmount-us']} next {g['next']} next-us {g['next-us']} lent {g['lent']}" for g in got]))
    if 'skip' in legs:
        seen, facts = legs['skip']
        g = numbers(seen, 'STAND skip')
        if facts['bad'] or not g:
            out['SYNC-VOLUMES'] = (False, True, '; '.join(facts['bad']) or 'a line is missing')
        else:
            out['SYNC-VOLUMES'] = (facts['kept'] == 1 and facts['clean'], bool(g['early']) or not g['during'] or g['unmount-us'] < 100000,
                                   f"kept {facts['kept']} clean {int(facts['clean'])} early {g['early']} during {g['during']} unmount-us {g['unmount-us']}")
    if 'lost' in legs:
        seen, facts = legs['lost']
        g = numbers(seen, 'STAND lost')
        said = sum('FLUSH CACHE EXT failed: command timeout' in x for x in seen)
        if facts['bad'] or not g:
            out['FLUSHER-LOST'] = (False, True, '; '.join(facts['bad']) or 'a line is missing')
        else:
            out['FLUSHER-LOST'] = (g['next'] == 1 and g['errno'] != 0 and said == 1, False,
                                   f"next {g['next']} errno {g['errno']} given-up {said} longest-us {g['longest-us']} host-wait-us {facts['host-wait-us']}")
    if 'wide' in legs:
        facts = legs['wide'][1]
        us = facts.get('wide-us')
        out['FLUSHER-RATE'] = (us is not None and us < 2500000, bool(facts['bad']) or facts['host-wait-us'] > 100000,
                               '; '.join(facts['bad']) or f"took-us {us} bytes {facts['wide-bytes']} host-wait-us {facts['host-wait-us']}")
    return out


def judge(legs, red):
    got = rows(legs)
    if set(red) - set(got):
        raise ValueError(f'no such row: {sorted(set(red) - set(got))}')
    for r, (ok, void, saw) in got.items():
        print(('VOID ' if void else 'ok   ' if ok else 'RED  ') + f'{r}: {saw}')
    return bool(got) and not any(v for _, v, _ in got.values()) and {r for r, (ok, _, _) in got.items() if not ok} == set(red)


def load(out):
    return {n: (lines(out / n / 'serial'), json.loads((out / n / 'facts.json').read_text())) for n in LEGS if (out / n / 'facts.json').exists()}


# --- without a kernel --------------------------------------------------------------------------------------------
def serve_check(out):
    d = out / 'serve-check'
    d.mkdir()
    with open(d / 'image', 'wb') as f:
        f.truncate(1 << 20)
    disk = Disk(d / 'image', str(d / 'nbd'), 0)
    q = subprocess.Popen(['qemu-system-x86_64', '-machine', 'none', '-display', 'none', '-qmp', f'unix:{d}/qmp,server=on,wait=off',
                          '-drive', f'file=nbd:unix:{d}/nbd,if=none,id=d0,format=raw'])
    try:
        qmp = Qmp(str(d / 'qmp'))
        size = qmp('query-block')[0]['inserted']['image']['virtual-size']
        assert size == 1 << 20 and disk.error is None, (size, disk.error)
        qmp('quit')
        assert q.wait(20) == 0
    finally:
        if q.poll() is None:
            q.kill()
    print('PASS NBD disk opened by QEMU')


def client(path):
    c = socket.socket(socket.AF_UNIX)
    c.connect(path)

    def read(n):
        b = b''
        while len(b) < n:
            x = c.recv(n - len(b))
            assert x, 'the disk hung up'
            b += x
        return b
    assert read(18) == b'NBDMAGIC' + struct.pack('>QH', OPT_MAGIC, 3)
    c.sendall(struct.pack('>I', 3) + struct.pack('>QII', OPT_MAGIC, 8, 0))
    assert struct.unpack('>QIII', read(20)) == (REPLY_MAGIC, 8, 0x80000001, 0)
    c.sendall(struct.pack('>QII', OPT_MAGIC, 7, 6) + struct.pack('>IH', 0, 0))
    assert struct.unpack('>QIII', read(20))[2:] == (3, 12)
    size = struct.unpack('>HQH', read(12))[1]
    assert struct.unpack('>QIII', read(20))[2:] == (1, 0)

    def ask(kind, at=0, n=0, data=b''):
        c.sendall(struct.pack('>IHHQQI', REQUEST, 0, kind, 7, at, n or len(data)) + data)
        magic, err, handle = struct.unpack('>IIQ', read(16))
        assert (magic, handle) == (SIMPLE, 7)
        return err, read(n) if kind == 0 and not err else b''
    return size, ask


def fixture(**change):
    """Legs as a kernel without the wait would leave them."""
    legs = {}
    for name in ('free-4', 'free-1', 'held-4', 'held-1', 'mapped', 'busy-1'):
        seen = ['STAND before budget 0 flush 2 journal 1 data 5 meta-read 7 meta-write 1 under-us 100', 'STAND after budget 0 flush 2 journal 1 data 6 meta-read 7 meta-write 1 under-us 150',
                'STAND calls 900000 over-10ms 0 longest-us 800 700 1 1 1 1 1 1', 'STAND keys 1200 longest-gap-us 51000'] + [f'STAND kept {i}' for i in range(KEPT)]
        legs[name] = [seen, {'bad': [], 'host-wait-us': 90, 'host-press-us': 50400, 'sent': 1200, 'flushes': [24], 'writes': [4400], 'kept': KEPT, 'clean': True, 'smp': 1 if name[-1] == '1' else 4}]
    legs['mapped'][0].append('STAND kept mapped')
    legs['mapped'][1]['kept'] += 1
    legs['ticket'] = [[f'STAND ticket {i} budget 0 unmount-us 900000 next 1 next-us 3000 lent 65' for i in range(ROUNDS)], {'bad': []}]
    legs['skip'] = [['STAND skip early 0 during 1 unmount-us 1900000'], {'bad': [], 'kept': 1, 'clean': True}]
    legs['lost'] = [['ahci1: port 0: FLUSH CACHE EXT failed: command timeout; -EIO', 'STAND lost next 1 errno 5 longest-us 900 calls 9'], {'bad': [], 'host-wait-us': 9}]
    legs['wide'] = [[], {'bad': [], 'host-wait-us': 9, 'wide-us': 900000, 'wide-bytes': WIDE}]
    for name, edit in change.items():
        edit(legs[name.replace('_', '-')])
    return legs


def selftest(tmp):
    def sub(old, new):
        def edit(l):
            before = '\n'.join(l[0])
            assert old in before, old
            l[0] = before.replace(old, new, 1).split('\n')
        return edit
    fact = lambda **kw: lambda l: l[1].update({k.replace('_', '-'): v for k, v in kw.items()})
    assert judge(fixture(), ())
    for change, row in ((dict(held_4=sub('longest-us 800', 'longest-us 10000')), 'FLUSHER-STANDSTILL-held-4'),
                        (dict(busy_1=sub('longest-us 800', 'longest-us 260000')), 'FLUSHER-PROCESSOR-busy-1'),
                        (dict(held_1=sub('after budget 0', 'after budget 1')), 'FLUSHER-UNDER-held-1'),
                        (dict(held_4=sub('after budget 0 flush 2', 'after budget 0 flush 3')), 'FLUSHER-UNDER-held-4'),
                        (dict(held_4=sub('gap-us 51000', 'gap-us 70000')), 'FLUSHER-TYPING-held-4'),
                        (dict(held_4=fact(kept=4)), 'FLUSHER-KEPT-held-4'), (dict(held_1=fact(clean=False)), 'FLUSHER-KEPT-held-1'),
                        (dict(ticket=sub('ticket 2 budget 0', 'ticket 2 budget 1')), 'FLUSHER-TICKET'),
                        (dict(ticket=sub('next 1', 'next 0')), 'FLUSHER-TICKET'), (dict(skip=fact(kept=0)), 'SYNC-VOLUMES'),
                        (dict(lost=sub('errno 5', 'errno 0')), 'FLUSHER-LOST'), (dict(lost=sub('command timeout', 'x')), 'FLUSHER-LOST'),
                        (dict(wide=fact(wide_us=4100000)), 'FLUSHER-RATE'), (dict(wide=fact(wide_us=None, wide_bytes=9)), 'FLUSHER-RATE')):
        legs = fixture(**change)
        assert judge(legs, [row]) and not judge(legs, ()), row
    for change in (dict(free_4=sub('longest-us 800', 'longest-us 12000')), dict(held_4=fact(flushes=[3])), dict(held_4=fact(bad=['PANIC x'])),
                   dict(skip=sub('early 0', 'early 1')),
                   dict(busy_1=fact(writes=[100]))):
        legs = fixture(**change)
        assert not judge(legs, ()) and any(v for _, v, _ in rows(legs).values())
    image, path = tmp / 'image', tmp / 'n'
    image.write_bytes(bytes(3 * PAGE))
    disk = Disk(image, str(path), 120)
    size, ask = client(str(path))
    assert size == 3 * PAGE
    assert ask(1, 4000, data=b'x' * 200) == (0, b'') and ask(0, 3999, 202) == (0, b'\0' + b'x' * 200 + b'\0')
    assert image.read_bytes() == bytes(3 * PAGE)  # a power cut here loses it
    t = time.monotonic()
    assert ask(3) == (0, b'') and time.monotonic() - t >= 0.12
    assert image.read_bytes()[4000:4200] == b'x' * 200 and len(disk.log) == 1
    assert ask(3) == (0, b'') and len(disk.log) == 1 and ask(0, 3 * PAGE - 1, 2)[0] == 22 and disk.error is None
    print('PASS FLUSHER judge controls=14 voids=5, disk held, lost before a FLUSH and kept after one')


def main(a):
    if a == ['--selftest']:
        import tempfile
        with tempfile.TemporaryDirectory(prefix='st-') as t:
            selftest(Path(t))
        return 0
    if len(a) == 2 and a[0] == 'serve-check':
        serve_check(Path(a[1]))
        return 0
    if len(a) >= 4 and a[0] == 'run':
        for name in a[4:] or LEGS:
            print('START', name, flush=True)
            leg(Path(a[1]), a[2], a[3], name)
            print('END', name, (Path(a[1]) / name / 'facts.json').read_text().strip(), flush=True)
        return 0
    if len(a) in (2, 3) and a[0] == 'judge':
        return 0 if judge(load(Path(a[1])), a[2].split(',') if len(a) == 3 else ()) else 1
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
