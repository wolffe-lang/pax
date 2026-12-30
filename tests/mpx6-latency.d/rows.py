#!/usr/bin/env python3
# rows.py — tests/mpx6-latency's rows (px131), from each boot's report
# (the probe's lines as the host's echo collected them, else the serial
# log).
#
#   rows.py --guard-loads MIB            the guard's run list for a boot of MIB MiB
#   rows.py --hop-loads                  L9's loads (px159), for the full table's list
#   rows.py --l6-again --images DIR BOOT...   the boots whose every L6 hold so far is unmeasured
#   rows.py --l2-again --images DIR BOOT...   the boots whose L2 series has no verdict yet
#   rows.py --l2-loads MIB   what one more boot of an L2 series runs
#   rows.py --accel A --images DIR --com1 0|1 BOOT...   the rows (BOOT is tier-firmware-mib)
#
# L1 every load's line, with samples; the end line; the instrument on.
# L2 each GUARD load, over a series of boots (#429): the host's worst ping
#    beside it within L2_PROMISE_US; the sleeper's worst lateness and the
#    loopback echo's worst round trip within BOUND times the same boot's `spin`
#    (the CPU's hog with no system call); no ping lost. L2_AGREE measured boots
#    that agree decide a load. A boot is unmeasured when its own idle or spin
#    breaks the promise, when a sleeper there woke later than L2_QUIET_WAKE_US,
#    or when the host's disk was stalled (IO_FULL_MAX); L2_UNMEASURED of those
#    are FAIL L2-unmeasured, exit 3 when that is the only red. Every boot's
#    figures are printed, with the instrument's longest interrupts-off stretch.
#    Under TCG SKIPPED by name (TCG's timings are the emulator's first). Each
#    PENDING load is measured the same way and printed as a `~L2` line naming
#    the work that will bound it, held to nothing until then.
# L4 the clocks: over each CLOCKED load's window, the time CLOCK_MONOTONIC
#    and CLOCK_REALTIME say passed, each within CLOCK_BOUND of the time-stamp
#    counter's (a clock that counts delivered ticks loses the time a long
#    call takes); under TCG too (the counter is the guest's own).
# L5 the network's wake-ups: beside `spin`, the host's ping's p99 at most
#    WAKE_BOUND times its p99 at `idle` (the device's interrupt, netd and the
#    echo run at once, not a quantum a hop); under TCG SKIPPED by name.
# L6 a hog under a ping flood offered at FLOOD_RATE datagrams a second
#    (`flood:R`, echo-host.py paces it): its ops (1 ms of CPU each) at least
#    FLOOD_SHARE of `spin`'s (device wake-ups that run at once must not
#    starve a CPU-bound process), the offered and answered rates printed. A
#    host that offered under OFFER_MIN of the rate is `unmeasured`, neither
#    a pass nor a failure: tests/mpx6-latency holds that boot's L6 again, a
#    fresh boot of `spin` and the paced flood, at most HOLDS holds in all; a
#    measured result is final at once; HOLDS unmeasured holds are
#    `FAIL L6-unmeasured`, a red under its own name. Under TCG SKIPPED by name.
# ~L6 the saturating flood (`flood`: as fast as the guest answers, 16 in
#    flight): its answered rate, the hog's share and the sleeper's worst,
#    bounded by nothing (the rate is the host's: its CPUs set it), so every
#    record carries the curve, on both tiers.
# L7 px131e: under the saturating flood (`flood`), the 1 ms sleeper's worst
#    wake at most STARVE_BOUND_US: a thread that the timer, not a device,
#    makes ready must not wait behind device wake-ups for as long as the
#    stream lasts. Under TCG SKIPPED by name.
# L8 px131e: under the same flood (`ctl`, echo-host.py floods its window
#    too), a command's round trip over a unix socket to a process that
#    answers it at most STARVE_BOUND_US: a control socket's command to a
#    server under its load (lobo's reload under mpx4-lobo's load). Under TCG
#    SKIPPED by name.
# L9 px159: a hop between two processes beside a CPU-bound one: for each of
#    a pipe, a unix socketpair and a pty, the paced one-byte round trip's p99
#    beside a hog (`hop:KIND+spin`) within the larger of HOP_BOUND times its
#    p99 with no hog (`hop:KIND`) and that p99 plus HOP_SLACK_US: the woken
#    reader of the object that changed runs at once, not after the hog's
#    quantum. Under TCG SKIPPED by name.
# L10 px159: a terminal multiplexer's frame (FRAME bytes) crosses an AF_UNIX
#    stream socket in one round trip: a non-blocking write of it on a fresh
#    socketpair and on a fresh connection to a path is taken whole, and one
#    read at the other end takes it whole (`latprobe-frame:`). Both tiers,
#    and the Linux column.
# L3 `~` lines: every load's figures (the measurement table's rows).
# Exit 0 when L1, L2, L4, L5, L6, L7, L8, L9 and L10 held; 3 when the only
# red is L6-unmeasured; 1 otherwise.
import re
import sys
from pathlib import Path

# The guarded loads: the worst of the measurement table that a user can
# cause at will whose fix has landed (notes/px131-long-kernel-paths.md):
# munmap of a terabyte where nothing is mapped, getrandom of 8 MiB and a
# read of 8 MiB of /proc/self/mem.
def guard(mib):
    return ['hole:1024', 'random:8', 'procmem:8']


# The worst that are measured but not yet bounded, each with the work that
# will bound it: the console's write (the console's own lane), a large
# write to a file of the tree and fork of a large process (structural:
# the note's proposals).
def pending(mib):
    return [('console:65536', 'the console write drawn in bounded pieces (its own lane)'),
            ('write:%d' % (mib // 16), 'a file write in bounded pieces (proposal)'),
            ('fork:%d' % (mib // 8), 'fork without the eager copy (proposal)')]

BOUND = 3.0  # the worst beside a guarded load, over the worst beside `spin`
# L2's promise (#429): the host's worst ping beside a guarded load, in us.
# PROVISIONAL: to be set from repeated boots on a quiet host.
L2_PROMISE_US = 15000
L2_AGREE = 2       # measured boots that must agree on a load
L2_UNMEASURED = 3  # boots at most whose host could not measure it
# A sleeper beside `spin` waits at most the hog's 20 ms quantum and a tick:
# later than that and the host held the whole guest.
L2_QUIET_WAKE_US = 30000
IO_FULL_MAX = 8.0  # /proc/pressure/io's `full avg60`, in percent: the disk was stalled

# L4's loads (long calls with interrupts off at this head: the clocks must
# keep the counter's time across them) and its bound: a clock's elapsed
# time within 2 % of the counter's over a window of SECONDS (a tick is 0.3 %
# of 3 s).
def clocked(mib):
    return ['console:65536', 'write:%d' % (mib // 16)]

CLOCK_BOUND = 0.02
WAKE_BOUND = 3.0   # L5: the ping's p99 beside `spin`, over its p99 at `idle`
FLOOD_SHARE = 0.5  # L6: the paced flood's ops over `spin`'s
# L6's offered rate (decision 21): every take so far delivered at least
# 8,300 answered pings a second to its saturating flood, the slowest a light
# slot of two CPUs beside heavy jobs; half of that, so any slot offers it
# with room. The native kernel's hog keeps about 0.95 of its share there.
FLOOD_RATE = 4000
OFFER_MIN = 0.9  # L6: below this share of FLOOD_RATE offered, the rig did not deliver it: unmeasured
HOLDS = 3        # L6: holds at most, while unmeasured
# L7, L8 (px131e): the worst a thread that is not a device's may wait beside
# the saturating flood. A thread the tick or another process makes ready waits
# at most a quantum (20 ms) before urgent wake-ups stop going ahead of it, then
# its turn among those ready: a few quanta; 100 ms is five.
STARVE_BOUND_US = 100000
# L9 (px159): the hop's p99 beside a hog over its p99 with none, or that p99
# plus a slack for anything (a host's stall, an interrupts-off stretch of the
# probes beside it), whichever is larger. Before the fix a hop waits most of
# the hog's 20 ms quantum each way.
HOP_KINDS = ('pipe', 'unix', 'pty')
HOP_BOUND = 3.0
HOP_SLACK_US = 2000
# L10 (px159): a terminal multiplexer's frame, 19 KiB (warren's at 160x50)
FRAME = 19456


def hop_loads():
    """L9's loads: each kind with no hog, then beside one."""
    return [l for k in HOP_KINDS for l in ('hop:%s' % k, 'hop:%s+spin' % k)]


def guard_loads(mib):
    """The guard's run list: idle, spin, the paced and the saturating
    floods, the guarded and the pending loads, then the hops (px159)."""
    return ['idle', 'spin', 'flood:%d' % FLOOD_RATE, 'flood', 'ctl'] + guard(mib) + [p for p, _ in pending(mib)] + hop_loads()

LINE = re.compile(r'^latprobe (\S+): wake n (\d+) p50 (\d+) p99 (\d+) max (\d+); lo n (\d+) p50 (\d+) max (\d+) lost (\d+); '
                  r'(?:net n (\d+) p50 (\d+) max (\d+) lost (\d+)|net -); ops (\d+) max (\d+); '
                  r'(?:irqoff (\d+) vector 0x([0-9a-f]+) nr (\d+); schedgap (\d+); ticks (\d+) of (\d+); sys (.*)|irqoff -.*)$')


HOST = re.compile(r'^hostnet (\S+): n (\d+) p50 (\d+) p99 (\d+) max (\d+) lost (\d+)(?: sent (\d+) secs ([0-9.]+))?$')
CLOCKS = re.compile(r'; clocks mono (-?\d+) real (-?\d+) tsc (\d+)$')
OPS = re.compile(r'latprobe-ops (\S+): n (\d+) p50 (\d+) p99 (\d+) max (\d+)$')
FRAME_LINE = re.compile(r'latprobe-frame: socketpair sent (-?\d+) read (-?\d+); path sent (-?\d+) read (-?\d+)$')


def parse_frame(text):
    """L10's line: (socketpair sent, read, path sent, read), or None."""
    for l in text.replace('\r', '').splitlines():
        m = FRAME_LINE.search(l.strip())
        if m:
            return tuple(int(x) for x in m.groups())
    return None


def parse(text):
    out = {}
    host = {}
    ops = {}
    for l in text.replace('\r', '').splitlines():
        o = OPS.search(l.strip())
        if o:
            ops[o.group(1)] = [int(x) for x in o.groups()[1:]]
            continue
        # a serial log's line may follow a console flood's bytes
        i = l.find('latprobe ')
        if i > 0 and not l.startswith('hostnet'):
            l = l[i:]
        h = HOST.match(l.strip())
        if h:
            g = h.groups()
            host[g[0]] = [int(x) for x in g[1:6]] + [int(g[6]) if g[6] else None, float(g[7]) if g[7] else None]
            continue
        l = l.strip()
        c = CLOCKS.search(l)
        if c:
            l = l[:c.start()]
        m = LINE.match(l)
        if not m:
            continue
        g = m.groups()
        num = lambda i: int(g[i]) if g[i] is not None else None
        out[g[0]] = dict(wn=num(1), w50=num(2), w99=num(3), wmax=num(4), ln=num(5), l50=num(6), lmax=num(7), llost=num(8),
                         nn=num(9), n50=num(10), nmax=num(11), nlost=num(12), ops=num(13), opmax=num(14),
                         irq=num(15), vec=g[16], nr=num(17), gap=num(18), td=num(19), te=num(20), sys=g[21],
                         mono=int(c.group(1)) if c else None, real=int(c.group(2)) if c else None, tsc=int(c.group(3)) if c else None,
                         sent=None, secs=None)
    for k, (n, p50, p99, mx, lost, sent, secs) in host.items():
        if k in out:
            out[k].update(nn=n, n50=p50, n99=p99, nmax=mx, nlost=lost, sent=sent, secs=secs)
    for k, (n, p50, p99, mx) in ops.items():
        if k in out:
            out[k].update(on=n, o50=p50, o99=p99, omax=mx)
    return out


def hop_limit(base99):
    """L9's limit for a hop's p99 beside the hog, from its p99 with none."""
    return max(HOP_BOUND * max(base99, 1), base99 + HOP_SLACK_US)


def hop_rows(boot, accel, rows, want):
    """L9: each kind's hop beside the hog against the same with none.
    Returns (fail, lines)."""
    fail, lines = 0, []
    for k in HOP_KINDS:
        a, b = 'hop:%s' % k, 'hop:%s+spin' % k
        if a not in want and b not in want:
            continue
        r0, r1 = rows.get(a), rows.get(b)
        if not r0 or not r1 or r0.get('o99') is None or r1.get('o99') is None or not r0['on'] or not r1['on']:
            lines.append('FAIL L9 %s %s: no %s or %s round trips' % (boot, k, a, b))
            fail = 1
            continue
        limit = hop_limit(r0['o99'])
        text = ('a byte\'s round trip over a %s beside a CPU-bound process p99 %d us (p50 %d, max %d, n %d), '
                'with none p99 %d us (p50 %d, max %d, n %d)'
                % (k, r1['o99'], r1['o50'], r1['omax'], r1['on'], r0['o99'], r0['o50'], r0['omax'], r0['on']))
        if accel != 'kvm':
            lines.append('SKIP L9 %s %s reason=%s: %s' % (boot, k, accel, text))
        elif r1['o99'] <= limit:
            lines.append('PASS L9 %s %s: %s; limit %d us' % (boot, k, text, limit))
        else:
            lines.append('FAIL L9 %s %s: %s; limit %d us' % (boot, k, text, limit))
            fail = 1
    return fail, lines


def frame_row(boot, frame):
    """L10: (fail, line) from parse_frame's tuple (None: no line)."""
    if frame is None:
        return 1, 'FAIL L10 %s: no latprobe-frame line' % boot
    ps, pr, cs, cr = frame
    text = ('a %d-byte write without waiting: a socketpair took %d and one read gave %d; a path connection took %d '
            'and one read gave %d' % (FRAME, ps, pr, cs, cr))
    if frame == (FRAME, FRAME, FRAME, FRAME):
        return 0, 'PASS L10 %s: %s' % (boot, text)
    return 1, 'FAIL L10 %s: %s; wanted %d each' % (boot, text, FRAME)


def say(s):
    print('mpx6-latency: ' + s, flush=True)


def l2_parts(r, base):
    """L2's columns for a load: (name, the worst beside the load, the limit).
    The sleeper and the loopback echo: BOUND times the same boot's `spin`.
    The host's ping: L2_PROMISE_US, whatever the boot's other pings were."""
    parts = [('wake', r['wmax'], BOUND * max(base['wmax'], 1)),
             ('lo', r['lmax'], BOUND * max(base['lmax'], 1))]
    if r['nmax'] is not None:
        parts.append(('net', r['nmax'], L2_PROMISE_US))
    return parts


def l2_text(r, base):
    lost = r['llost'] + (r['nlost'] or 0)
    return '%s us; lost %d; irqoff %s us, nr %s' % (
        ', '.join('%s %d of %d' % p for p in l2_parts(r, base)), lost, r['irq'], r['nr'])


def l2_kept(r, base):
    return r['llost'] + (r['nlost'] or 0) == 0 and all(v <= limit for _, v, limit in l2_parts(r, base))


def l2_noise(rows, full):
    """Why this boot's host could not measure L2, or None."""
    for name in ('idle', 'spin'):
        r = rows[name]
        if (r['nmax'] or 0) >= L2_PROMISE_US:
            return "the host's worst ping beside %s was %d us, at or over the promise itself" % (name, r['nmax'])
        if r['wmax'] > L2_QUIET_WAKE_US:
            return "%s's sleeper woke %d us late, over %d" % (name, r['wmax'], L2_QUIET_WAKE_US)
    worst = max([f for f in full if f is not None], default=None, key=float)
    if worst is not None and float(worst) >= IO_FULL_MAX:
        return "the host's disk was stalled: full avg60 %s, bound %.0f" % (worst, IO_FULL_MAX)
    return None


def l2_judge(boot, accel, takes, loads):
    """L2 for one boot's series. `takes`: each boot's (rows, (the disk's full
    avg60 before it, after it)). Returns ('pass' | 'fail' | 'unmeasured' |
    'again' | 'skip', lines). Two measured boots that agree decide a load; a
    boot whose host could not measure is printed and set aside, and the third
    of those ends the series. A host's slow moment does not come back with the
    load; a long path in the kernel does."""
    lines, votes, unmeasured = [], {g: [] for g in loads}, 0
    for n, (rows, full) in enumerate(takes, 1):
        gone = [g for g in loads if rows.get(g) is None]
        if gone or not rows.get('idle') or not rows.get('spin'):
            return 'fail', lines + ['FAIL L2 %s %s: no line (or no idle or spin beside it) in boot %d' % (boot, g, n) for g in gone or loads]
        base = rows['spin']
        if accel != 'kvm':
            return 'skip', ['SKIP L2 %s %s reason=%s: %s' % (boot, g, accel, l2_text(rows[g], base)) for g in loads]
        why = l2_noise(rows, full)
        disk = 'disk pressure unread' if full[0] is None or full[1] is None else 'disk full avg60 %s to %s' % tuple(full)
        lines.append('~L2 %s boot %d: %s; net idle %s us, spin %s us; %s' % (
            boot, n, 'unmeasured: ' + why if why else 'measured', rows['idle']['nmax'], base['nmax'], disk))
        for g in loads:
            kept = l2_kept(rows[g], base)
            lines.append('~L2 %s boot %d %s: %s; %s' % (boot, n, g, l2_text(rows[g], base), 'set aside' if why else 'kept' if kept else 'broken'))
            if not why:
                votes[g].append(kept)
        unmeasured += why is not None
    broken = [g for g in loads if votes[g].count(False) >= L2_AGREE]
    kept = [g for g in loads if votes[g].count(True) >= L2_AGREE]
    done = len(broken) + len(kept) == len(loads)
    if not done and unmeasured < L2_UNMEASURED:
        return 'again', lines
    for g in loads if done else broken:
        lines.append('%s L2 %s %s: broken in %d of %d measured boots; the ping within %d us, the sleeper and the loopback echo within %.0f x spin' % (
            'FAIL' if g in broken else 'PASS', boot, g, votes[g].count(False), len(votes[g]), L2_PROMISE_US, BOUND))
    if not done:
        lines.append('FAIL L2-unmeasured %s: %d boots whose host could not measure it; no verdict on the kernel' % (boot, unmeasured))
    return 'fail' if broken else 'pass' if done else 'unmeasured', lines


def l2_takes(images, tier, boot):
    """The series on disk: the boot, then BOOT-l2-2, BOOT-l2-3, and so on."""
    out = []
    for n in range(1, L2_UNMEASURED + 2 * L2_AGREE):
        b = images / tier / (boot if n == 1 else '%s-l2-%d' % (boot, n))
        if not (b / 'report.txt').exists():
            break
        p = b / 'io-pressure.txt'
        full = dict(l.split() for l in p.read_text().splitlines() if len(l.split()) == 2) if p.exists() else {}
        rows = parse((b / 'report.txt').read_text(errors='replace'))
        if not rows and (b / 'serial.log').exists():
            rows = parse((b / 'serial.log').read_text(errors='replace'))
        out.append((rows, tuple(full.get(k) if re.fullmatch(r'[0-9.]+', full.get(k, '')) else None for k in ('before', 'after'))))
    return out


def l2_loads(mib):
    """What one more boot of a series runs."""
    return ['idle', 'spin'] + guard(mib)


def l6_verdict(spin, fl):
    """L6 at the paced flood: ('pass' | 'fail' | 'unmeasured', its text)."""
    share = fl['ops'] / max(spin['ops'], 1)
    secs, sent = fl.get('secs'), fl.get('sent')
    if not secs or sent is None:
        return 'unmeasured', 'flood:%d %d ops of 1 ms, spin %d: %.2f; the host counted no offered datagrams' % (
            FLOOD_RATE, fl['ops'], spin['ops'], share)
    offered, answered = sent / secs, (fl.get('nn') or 0) / secs
    text = 'flood:%d %d ops of 1 ms, spin %d: %.2f; offered %.0f a second, answered %.0f (the 5 ms pings too), lost %s, p50 %s us' % (
        FLOOD_RATE, fl['ops'], spin['ops'], share, offered, answered, fl.get('nlost'), fl.get('n50'))
    if offered < OFFER_MIN * FLOOD_RATE:
        return 'unmeasured', text + '; the host offered under %.0f %% of %d a second' % (OFFER_MIN * 100, FLOOD_RATE)
    return ('pass' if share >= FLOOD_SHARE else 'fail'), text


def l6_holds(boot, results):
    """L6 over a boot's holds in order, each l6_verdict's (state, text):
    the first measured one decides; each unmeasured hold before it is a
    NOTE; HOLDS unmeasured holds are FAIL L6-unmeasured. Returns (the
    verdict, the lines to say)."""
    lines = []
    for i, (state, text) in enumerate(results):
        hold = i + 1
        if state == 'unmeasured':
            lines.append('NOTE L6 %s: unmeasured, hold %d of %d: %s%s'
                         % (boot, hold, HOLDS, text, '; held again, a fresh boot' if hold < HOLDS else ''))
            continue
        lines.append('%s L6 %s: %s; bound %.2f%s' % ('PASS' if state == 'pass' else 'FAIL', boot, text, FLOOD_SHARE,
                                                    ' (hold %d of %d)' % (hold, HOLDS) if hold > 1 else ''))
        return state, lines
    lines.append('FAIL L6-unmeasured %s: the host offered under %.0f %% of %d datagrams a second in %d of %d holds'
                 % (boot, OFFER_MIN * 100, FLOOD_RATE, len(results), HOLDS))
    return 'unmeasured', lines


def l6_again(results):
    """Hold L6 again: every hold so far unmeasured, and fewer than HOLDS."""
    return 0 < len(results) < HOLDS and all(state == 'unmeasured' for state, _ in results)


def flood_curve(boot, spin, fl):
    """~L6: the saturating flood's figures, bounded by nothing."""
    secs = fl.get('secs')
    rate = '%.0f a second (offered %.0f)' % ((fl.get('nn') or 0) / secs, (fl.get('sent') or 0) / secs) if secs else '-'
    return ('~L6 %s flood: answered %s, the hog %.2f of spin\'s ops (%d of %d), the sleeper\'s worst %d us, lost %s; '
            'bounded by nothing (the saturating flood: the host sets its rate)'
            % (boot, rate, fl['ops'] / max(spin['ops'], 1), fl['ops'], spin['ops'], fl['wmax'], fl.get('nlost')))


def starve_rows(boot, accel, rows, want):
    """L7: the sleeper's worst wake beside the saturating flood; L8: the
    `ctl` load's worst round trip beside it. Returns (fail, lines)."""
    fail, lines = 0, []
    for row, load, key, what in (('L7', 'flood', 'wmax', 'the 1 ms sleeper\'s worst wake'),
                                 ('L8', 'ctl', 'opmax', 'a command\'s worst round trip over a unix socket')):
        r = rows.get(load)
        if r is None:
            if load in want:
                lines.append('FAIL %s %s: no %s line' % (row, boot, load))
                fail = 1
            continue
        text = '%s beside the saturating flood %d us (%s ops)' % (what, r[key], r['ops'])
        if accel != 'kvm':
            lines.append('SKIP %s %s reason=%s: %s' % (row, boot, accel, text))
        elif r[key] <= STARVE_BOUND_US:
            lines.append('PASS %s %s: %s; bound %d us' % (row, boot, text, STARVE_BOUND_US))
        else:
            lines.append('FAIL %s %s: %s; bound %d us' % (row, boot, text, STARVE_BOUND_US))
            fail = 1
    return fail, lines


def clock_rows(boot, tier, mib, rows, want):
    """L4: each clocked load's two clocks against the counter."""
    fail = 0
    for g in clocked(mib):
        r = rows.get(g)
        if r is None:
            if g in want and tier != 'linux':
                say('FAIL L4 %s %s: no line' % (boot, g))
                fail = 1
            continue
        if r['tsc'] is None:
            say('FAIL L4 %s %s: no clocks in the line' % (boot, g))
            fail = 1
            continue
        t = max(r['tsc'], 1)
        km, kr = r['mono'] / t, r['real'] / t
        txt = 'CLOCK_MONOTONIC %d us, CLOCK_REALTIME %d us of the counter\'s %d us: %.3f and %.3f' % (r['mono'], r['real'], t, km, kr)
        if abs(km - 1) <= CLOCK_BOUND and abs(kr - 1) <= CLOCK_BOUND:
            say('PASS L4 %s %s: %s; bound %.0f %%' % (boot, g, txt, CLOCK_BOUND * 100))
        else:
            say('FAIL L4 %s %s: %s; bound %.0f %% (irqoff %s us)' % (boot, g, txt, CLOCK_BOUND * 100, r['irq']))
            fail = 1
    return fail


def l6_results(images, tier, boot):
    """The paced flood's verdicts over a boot's holds (its directory, then
    BOOT-hold2, BOOT-hold3), each against the same hold's `spin`."""
    out = []
    for hold in range(1, HOLDS + 1):
        b = images / tier / (boot if hold == 1 else '%s-hold%d' % (boot, hold))
        if not b.exists():
            break
        rep = (b / 'report.txt').read_text(errors='replace') if (b / 'report.txt').exists() else ''
        ser = (b / 'serial.log').read_text(errors='replace') if (b / 'serial.log').exists() else ''
        rows = parse(rep) or parse(ser)
        s, f = rows.get('spin'), rows.get('flood:%d' % FLOOD_RATE)
        out.append(l6_verdict(s, f) if s and f else ('unmeasured', 'no spin or flood:%d line in hold %d' % (FLOOD_RATE, hold)))
    return out


def wake_rows(boot, tier, accel, rows, want, images):
    """L5: the host's ping beside `spin` against `idle`; L6: the paced flood
    against `spin`, over its holds; ~L6: the saturating flood. Returns
    (fail, unmeasured)."""
    fail = 0
    paced = 'flood:%d' % FLOOD_RATE
    s = rows.get('spin')
    if tier != 'linux' and s and rows.get('flood'):
        say(flood_curve(boot, s, rows['flood']))
    if tier == 'linux' or paced not in want:
        return 0, 0
    i = rows.get('idle')
    if not (i and s and rows.get(paced)) or i.get('n99') is None or s.get('n99') is None:
        say('FAIL L5 %s: no idle, spin or %s line with the host\'s pings' % (boot, paced))
        return 1, 0
    r5 = s['n99'] / max(i['n99'], 1)
    t5 = 'the ping beside spin p99 %d us (p50 %d), at idle p99 %d us (p50 %d): %.2f' % (s['n99'], s['n50'], i['n99'], i['n50'], r5)
    if accel != 'kvm':
        say('SKIP L5 %s reason=%s: %s' % (boot, accel, t5))
        say('SKIP L6 %s reason=%s: %s' % (boot, accel, l6_verdict(s, rows[paced])[1]))
        return 0, 0
    if r5 <= WAKE_BOUND:
        say('PASS L5 %s: %s; bound %.1f' % (boot, t5, WAKE_BOUND))
    else:
        say('FAIL L5 %s: %s; bound %.1f' % (boot, t5, WAKE_BOUND))
        fail = 1
    verdict, lines = l6_holds(boot, l6_results(images, tier, boot))
    for line in lines:
        say(line)
    return fail | (verdict == 'fail'), int(verdict == 'unmeasured')


def main(argv):
    if argv[:1] == ['--guard-loads']:
        print(' '.join(guard_loads(int(argv[1]))))
        return 0
    if argv[:1] == ['--hop-loads']:
        print(' '.join(hop_loads()))
        return 0
    if argv[:1] == ['--l2-loads']:
        print(' '.join(l2_loads(int(argv[1]))))
        return 0
    if argv[:1] == ['--l2-again']:
        # the boots whose series has no verdict yet (one that ran no guarded load has no L2)
        images = Path(argv[argv.index('--images') + 1])
        for boot in argv[argv.index('--images') + 2:]:
            tier, _, mib = boot.split('-')
            run = images / tier / boot / 'pax-run'
            loads = [g for g in guard(int(mib)) if run.exists() and g in run.read_text().split()[7:]]
            if tier != 'linux' and loads and l2_judge(boot, 'kvm', l2_takes(images, tier, boot), loads)[0] == 'again':
                print(boot)
        return 0
    if argv[:1] == ['--l6-again']:
        images = Path(argv[argv.index('--images') + 1])
        for boot in argv[argv.index('--images') + 2:]:
            tier = boot.split('-')[0]
            run = images / tier / boot / 'pax-run'
            # only a boot that ran the offered flood (a run list of other loads has no L6)
            if tier != 'linux' and run.exists() and 'flood:%d' % FLOOD_RATE in run.read_text().split()[7:] \
                    and l6_again(l6_results(images, tier, boot)):
                print(boot)
        return 0
    accel = argv[argv.index('--accel') + 1]
    images = Path(argv[argv.index('--images') + 1])
    boots = [a for a in argv[argv.index('--com1') + 2:]]
    fail = unmeasured = 0
    for boot in boots:
        tier, leg, mib = boot.split('-')
        b = images / tier / boot
        if not b.exists():
            continue
        rep = (b / 'report.txt').read_text(errors='replace') if (b / 'report.txt').exists() else ''
        ser = (b / 'serial.log').read_text(errors='replace') if (b / 'serial.log').exists() else ''
        rows = parse(rep) or parse(ser)
        want = (b / 'pax-run').read_text().split()[7:] if (b / 'pax-run').exists() else []
        ended = 'latprobe: end' in rep or 'latprobe: end' in ser
        rc = (b / 'rc').read_text().strip() if (b / 'rc').exists() else '?'
        missing = [w for w in want if w not in rows]
        thin = [k for k, r in rows.items() if r['wn'] == 0 or r['ln'] == 0]
        instr = tier == 'linux' or (all(r['irq'] is not None for r in rows.values()) and rows)
        if missing or thin or not ended or not instr:
            say('FAIL L1 %s: lines %d of %d (missing %s), no samples %s, end line %s, instrument %s, exit %s'
                % (boot, len(rows), len(want), ' '.join(missing) or '-', ' '.join(thin) or '-', ended, 'on' if instr else 'off', rc))
            fail = 1
        else:
            say('PASS L1 %s: %d loads, each with samples, the end line%s (exit %s)'
                % (boot, len(rows), '' if tier == 'linux' else ', the instrument on', rc))
        base = rows.get('spin')
        todo = {p: why for p, why in pending(int(mib))}
        for g in ([] if tier == 'linux' else todo):
            if rows.get(g) and base:
                say('~L2 %s %s: %s; not bounded until %s' % (boot, g, l2_text(rows[g], base), todo[g]))
        guarded = [g for g in guard(int(mib)) if g in want]
        if tier != 'linux' and guarded:
            verdict, lines = l2_judge(boot, accel, l2_takes(images, tier, boot), guarded)
            for line in lines:
                say(line)
            if verdict == 'again':
                say('FAIL L2 %s: the series ended before two measured boots agreed' % boot)
            fail |= verdict in ('fail', 'again')
            unmeasured |= verdict == 'unmeasured'
        fail |= clock_rows(boot, tier, int(mib), rows, want)
        f, u = wake_rows(boot, tier, accel, rows, want, images)
        fail |= f
        unmeasured |= u
        if tier != 'linux':
            f, lines = starve_rows(boot, accel, rows, want)
            for line in lines:
                say(line)
            fail |= f
        # px159: L9 and L10; the Linux column's are printed, held to nothing
        f, lines = hop_rows(boot, accel, rows, want)
        f10, line10 = frame_row(boot, parse_frame(rep) or parse_frame(ser))
        for line in lines + [line10]:
            say(line if tier != 'linux' else '~' + line.split(' ', 1)[1])
        if tier != 'linux':
            fail |= f | f10
        for k, r in rows.items():
            say('~L3 %s %s: wake p50 %s p99 %s max %s; lo p50 %s max %s lost %s; net p50 %s max %s lost %s; ops %s max %s; '
                'irqoff %s vec 0x%s nr %s; schedgap %s; ticks %s of %s; sys %s; clocks mono %s real %s tsc %s'
                % (boot, k, r['w50'], r['w99'], r['wmax'], r['l50'], r['lmax'], r['llost'], r['n50'], r['nmax'], r['nlost'],
                   r['ops'], r['opmax'], r['irq'], r['vec'], r['nr'], r['gap'], r['td'], r['te'], r['sys'], r['mono'], r['real'], r['tsc']))
    return 1 if fail else (3 if unmeasured else 0)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
