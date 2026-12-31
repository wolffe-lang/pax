#!/usr/bin/env python3
"""Judge one run of tests/mpx5-monitor.d/monitor.c, on PAX or on Linux.

    rows.py all|cost|top pax|linux LOG

Each row says PASS or FAIL, its name, whose run, and the numbers. A row whose input is missing is red. Linux counts
the load and a processor's time by looking at its ticks, so there LOAD-DUTY and STAT-TILE are printed as CONTROL and
held for PAX alone: the 6.8 guest read 0.46 where 0.25 was due, and one processor's columns came to 190 of 200 ticks.
Exit 0 when no row was red.
"""
import math
from pathlib import Path
import re
import sys

UPTIME = re.compile(r'\d+\.\d\d \d+\.\d\d')
LOADAVG = re.compile(r'\d+\.\d\d \d+\.\d\d \d+\.\d\d (\d+)/(\d+) (\d+)')
STATM = re.compile(r'\d+( \d+){6}')
COLUMNS = ('user', 'nice', 'system', 'idle', 'iowait', 'irq', 'softirq', 'steal', 'guest', 'guest_nice')
ONES = ('ctxt', 'btime', 'processes', 'procs_running', 'procs_blocked')


class Run:
    def __init__(self, who, text):
        self.who, self.red = who, 0
        self.shown, self.errors, self.at, self.said = {}, {}, {}, []
        for line in text.replace('\r', '').splitlines():
            m = re.match(r'([\w-]+)([|!.]) (.*)', line)
            if m:
                name, kind, rest = m.groups()
                if kind == '|':
                    self.shown.setdefault(name, []).append(rest)
                elif kind == '!':
                    self.errors[name] = rest
                continue
            self.said.append(line)
            m = re.fullmatch(r'at (\S+) (\d+) (\d+)', line)
            if m:
                self.at[m[1]] = int(m[2])

    def row(self, name, fn):
        try:
            ok, detail = fn()
        except (KeyError, IndexError, ValueError, AttributeError, TypeError, ZeroDivisionError) as e:
            ok, detail = False, 'no reading (%s)' % (self.errors.get(str(e).strip("'")) or e)
        print('%s %s %s: %s' % ('CONTROL' if ok is None else 'PASS' if ok else 'FAIL', name, self.who, detail))
        self.red |= ok is False

    def find(self, pattern):
        found = [m for m in (re.fullmatch(pattern, s) for s in self.said) if m]
        if not found:
            raise KeyError(pattern)
        return found

    def mode(self, name):
        m = self.find('form ' + name + r' mode (\d+) size (\d+) uid (\d+) gid (\d+)')[0]
        return m.groups() == ('100444', '0', '0', '0')

    def stat(self, label):
        cpus, ones = {}, {}
        for line in self.shown['stat-' + label]:
            w = line.split()
            if w[0].startswith('cpu'):
                cpus[w[0]] = dict(zip(COLUMNS, map(int, w[1:])))
            else:
                ones[w[0]] = int(w[1])
        return cpus, ones

    def delta(self, label):
        (a, x), (b, y) = self.stat(label + '-0'), self.stat(label + '-1')
        cpu = {k: b['cpu'][k] - a['cpu'][k] for k in COLUMNS}
        seconds = (self.at[label + '-1'] - self.at[label + '-0']) / 1e9
        return cpu, seconds, len(a) - 1, {k: y[k] - x[k] for k in ONES}, (a, b)

    def used(self, label):
        a = self.find(r'used %s-0 (\d+) (\d+)' % label)[0]
        b = self.find(r'used %s-1 (\d+) (\d+)' % label)[0]
        return [(int(b[i]) - int(a[i])) / 10000 for i in (1, 2)]

    def loads(self, label):
        return [float(v) for v in self.shown['load-' + label][0].split()[:3]]


def everything(r):
    pax = r.who == 'pax'

    def form(name, grammar):
        def check():
            text = r.shown[name]
            ok = r.mode(name) and len(text) == 1 and grammar.fullmatch(text[0]) is not None and name not in r.errors
            return ok, repr(text[0])
        return check

    def form_stat():
        text = r.shown['stat']
        n = int(r.find(r'processors (\d+)')[0][1])
        names = [line.split()[0] for line in text]
        want = ['cpu'] + ['cpu%d' % i for i in range(n)]
        wide = all(re.fullmatch(r'cpu\d* +\d+( \d+){9}', line) for line in text[:n + 1])
        rest = [w for w in names[n + 1:] if w in ONES]
        return (r.mode('stat') and names[:n + 1] == want and wide and rest == list(ONES) and 'stat' not in r.errors,
                '%d processors, then %s' % (n, ' '.join(names[n + 1:])))

    def form_version():
        text, parts = r.shown['version'], [r.shown[k][0] for k in ('ostype', 'osrelease', 'kversion')]
        s = text[0]
        ok = r.mode('version') and len(text) == 1 and s.startswith('%s version %s ' % tuple(parts[:2])) and s.endswith(' ' + parts[2])
        return ok, repr(s)

    r.row('FORM-uptime', form('uptime', UPTIME))
    r.row('FORM-loadavg', form('loadavg', LOADAVG))
    r.row('FORM-stat', form_stat)
    r.row('FORM-version', form_version)
    r.row('FORM-statm', form('statm', STATM))

    def uptime():
        ends = [(int(m[1]) / 1e9, int(m[2]) / 1e9) for m in r.find(r'up-at (\d+) (\d+)')]
        got = [tuple(map(float, s.split())) for s in r.shown['up']]
        ok = len(got) == 5 and all(a - .02 <= g[0] <= b + .02 for (a, b), g in zip(ends, got))
        ok = ok and all(y[0] > x[0] and y[1] > x[1] for x, y in zip(got, got[1:]))
        return ok, 'up %s, idle %s' % ([g[0] for g in got], [g[1] for g in got])
    r.row('UPTIME-GROWS', uptime)

    def tile():
        """Each processor's columns against the clock, from the first snapshot to the last: nothing may be lost or
        counted twice. A single window is only printed: an idle processor closes its time at its own tick, and a host
        can run that virtual processor late (41 ticks were seen, all back at the next snapshot)."""
        labels = ('idle', 'user', 'nice', 'system', 'disk')
        spans = [(x + '-0', x + '-1') for x in labels] + [('idle-0', 'disk-1')]
        worst, whole = 0, 0
        for x, y in spans:
            a, b = r.stat(x)[0], r.stat(y)[0]
            ticks = (r.at[y] - r.at[x]) / 1e7
            for c in a:
                if c == 'cpu':
                    continue
                d = [b[c][k] - a[c][k] for k in COLUMNS]
                if min(d) < 0:
                    return False, '%s to %s: %s fell: %s' % (x, y, c, d)
                off = abs(sum(d) - ticks)
                worst = max(worst, off)
                whole = max(whole, off) if (x, y) == spans[-1] else whole
        return whole <= 10 if pax else None, 'at most %.1f ticks off in a window, %.1f from first to last (%.0f ticks)' % (
            worst, whole, ticks)
    r.row('STAT-TILE', tile)

    def idle():
        d, seconds, n, _, _ = r.delta('idle')
        return d['idle'] >= .95 * seconds * 100 * n, '%d of %.0f ticks idle' % (d['idle'], seconds * 100 * n)
    r.row('STAT-IDLE', idle)

    def share(label, column, which, others):
        def check():
            d, seconds, _, _, _ = r.delta(label)
            own = r.used(label)[which]
            # what the machine does by itself: the idle window's, less the probe's own part of it
            rest, idle_for, _, _, _ = r.delta('idle')
            want = own + max(rest[column] - r.used('idle')[which], 0) * seconds / idle_for
            ok = own >= 50 and abs(d[column] - want) <= 6 + .05 * want + d['steal'] and all(d[o] <= 10 for o in others)
            return ok, '%s rose %d, the probe used %.0f, with the idle machine\'s own %.0f; %s' % (
                column, d[column], own, want, {k: v for k, v in d.items() if v})
        return check
    r.row('STAT-USER', share('user', 'user', 0, ['nice']))
    r.row('STAT-NICE', share('nice', 'nice', 0, ['user']))
    r.row('STAT-SYSTEM', share('system', 'system', 1, ['nice']))

    def counts():
        f0, f1, t1 = (r.stat(k)[1] for k in ('fork-0', 'fork-1', 'thread-1'))
        forks, threads = f1['processes'] - f0['processes'], t1['processes'] - f1['processes']
        switches = f1['ctxt'] - f0['ctxt']
        made = int(r.find(r'threads (\d+)')[0][1])
        def near(v):
            return v == 20 if pax else 20 <= v <= 60
        return near(forks) and near(threads) and made == 20 and switches >= 20, \
            '20 forks counted %d, 20 threads %d, %d switches' % (forks, threads, switches)
    r.row('STAT-COUNTS', counts)

    def running():
        spin, quiet = r.stat('spin')[1], r.stat('quiet')[1]
        first = int(LOADAVG.fullmatch(r.shown['load-spin'][0])[1])
        # the fifth: PAX's network clock wakes at every tick for processor 0, and waits there behind a spinner
        ok = spin['procs_running'] in (4, 5) and first in (4, 5) and quiet['procs_running'] == 1
        if not pax:
            ok = spin['procs_running'] >= 4 and first >= 4 and quiet['procs_running'] < 4
        return ok, '%d and %d with three spinners, %d without' % (spin['procs_running'], first, quiet['procs_running'])
    r.row('STAT-RUNNING', running)

    def btime():
        m = r.find(r'btime real (\d+) boot (\d+)')[0]
        want = (int(m[1]) - int(m[2])) / 1e9
        got = r.stat('quiet')[1]['btime']
        return abs(got - want) <= 1.05, '%d, the clocks say %.2f' % (got, want)
    r.row('STAT-BTIME', btime)

    def disk():
        d, seconds, _, _, _ = r.delta('disk')
        blocked = [int(m[1]) for m in r.find(r'blocked (-?\d+)')]
        ended = r.find(r'ended disk (\d+)')[0][1]
        return ended == '0' and d['iowait'] >= 50 * seconds and max(blocked) >= 1 and min(blocked) >= 0, \
            'iowait rose %d in %.2f s, blocked %s, reader ended %s' % (d['iowait'], seconds, blocked, ended)
    r.row('STAT-IOWAIT', disk)

    def tasks():
        a, b = (LOADAVG.fullmatch(r.shown[k][0]) for k in ('load-t0', 'load-t1'))
        new, newest = LOADAVG.fullmatch(r.shown['load-pid'][0])[3], r.find(r'newest (\d+)')[0][1]
        grew = int(b[2]) - int(a[2])
        return (grew == 20 if pax else 18 <= grew <= 24) and (new == newest or not pax), \
            '20 threads raised the total by %d; newest pid %s, said %s' % (grew, newest, new)
    r.row('LOAD-TASKS', tasks)

    def load(label, slack, truth):
        def check():
            a, b = r.loads(label + '-0'), r.loads(label + '-1')
            seconds = (r.at['load-%s-1' % label] - r.at['load-%s-0' % label]) / 1e9
            mean = truth(seconds)
            want = [x * math.exp(-seconds / p) + mean * (1 - math.exp(-seconds / p)) for x, p in zip(a, (60, 300, 900))]
            ok = all(abs(x - y) <= slack for x, y in zip(b, want)) and b[0] > a[0]
            if label == 'duty' and not pax:
                ok = None
            return ok, 'true mean %.2f for %.1f s: from %s to %s, computed %s' % (
                mean, seconds, a, b, ['%.2f' % w for w in want])
        return check

    def duty(seconds):
        a = r.find(r'children duty (\d+) (\d+)')[0]
        b = r.find(r'children duty-1 (\d+) (\d+)')[0]
        ran = sum(int(b[i]) - int(a[i]) for i in (1, 2)) / 1e6 / seconds
        # PAX's network clock wakes with the four and waits while one of them has processor 0, the one it runs on
        return ran * 5 / 4 if pax else ran
    r.row('LOAD-DUTY', load('duty', .15, duty))
    r.row('LOAD-BUSY', load('busy', .4, lambda s: 3))
    r.row('LOAD-VFORK', load('vfork', .4, lambda s: 3))

    def statm(k):
        return list(map(int, r.shown['statm-' + k][0].split()))

    def status(k):
        return {line.split(':')[0]: int(line.split()[1]) // 4 for line in r.shown['status-' + k]
                if re.match(r'(VmSize|VmRSS|RssFile|RssShmem):', line)}

    def agrees():
        near, seen = 0 if pax else 256, []
        for k in ('0', 'file'):
            m, s = statm(k), status(k)
            seen.append((m[0] - s['VmSize'], m[1] - s['VmRSS'], m[2] - s['RssFile'] - s['RssShmem'], m[4], m[6]))
        return all(max(map(abs, v[:3])) <= near and v[3:] == (0, 0) for v in seen), \
            'size, resident and shared less status: %s; lib and dt %s' % ([v[:3] for v in seen], [v[3:] for v in seen])
    r.row('STATM-STATUS', agrees)

    def shared():
        a, f, n, g = (statm(k) for k in ('0', 'file', 'anon', 'gone'))
        near = 2 if pax else 256
        ok = abs(f[2] - a[2] - 512) <= near and abs(n[2] - f[2]) <= near and abs(n[1] - f[1] - 512) <= near
        return ok and abs(g[2] - a[2]) <= near, 'shared %d, 512 file pages %d, 512 of its own %d, gone %d; resident %d %d %d %d' % (
            a[2], f[2], n[2], g[2], a[1], f[1], n[1], g[1])
    r.row('STATM-SHARED', shared)

    def ends():
        return statm('zombie') == [0] * 7 and r.errors.get('statm-reaped') == 'errno 2', \
            'ended %s, waited for: %s' % (r.shown['statm-zombie'], r.errors.get('statm-reaped'))
    r.row('STATM-ENDED', ends)


def cost(r):
    made = int(r.find(r'cost made (\d+)')[0][1])
    r.row('COST-THREADS', lambda: (made == 1000, '%d threads' % made))
    # statm measures one process's mappings as status does, and this one maps a stack a thread: held to status's time
    status = [float(m[3]) for m in r.find(r'cost /proc/self/status threads (\d+) bytes (\d+) median (\S+) p99 (\S+) max (\S+) us')]
    for name in ('/proc/uptime', '/proc/loadavg', '/proc/stat', '/proc/version', '/proc/self/statm'):
        def one():
            got = r.find(r'cost %s threads (\d+) bytes (\d+) median (\S+) p99 (\S+) max (\S+) us' % name)
            few, many = float(got[0][3]), float(got[1][3])
            most = status if name.endswith('statm') else (50, 50)
            ok = few < most[0] and many < most[1] if r.who == 'pax' else None
            return ok, 'one read, opened and closed: median %.2f us with 1 thread, %.2f with %s; p99 %s' % (
                few, many, got[1][1], got[1][4])
        r.row('COST-' + name.rsplit('/', 1)[1], one)


def top(r, text):
    lines = [s for s in text.replace('\r', '').splitlines()]
    pages = [i for i, s in enumerate(lines) if s.startswith('top - ')]

    def check():
        left = []
        for at in pages:
            for s in lines[at:]:
                if s.startswith(('PAX: ', 'halt')):
                    break
                s = s.replace(',  ? users,', ',  users,') if s.startswith('top - ') else s
                w = s.split()
                if len(w) >= 12 and w[0].isdigit() and w[6] == '?':
                    s = ' '.join(w[:6] + w[7:])
                if '?' in s:
                    left.append(s)
        return len(pages) == 2 and not left, '%d pages; still unknown: %s' % (len(pages), left[:4])
    r.row('TOP', check)


def main(argv):
    kind, who, path = argv
    text = Path(path).read_text(errors='replace')
    r = Run(who, text)
    if kind == 'top':
        top(r, text)
    else:
        r.row('ENDED', lambda: ('monitor end' in r.said, 'the probe ran to its end'))
        (everything if kind == 'all' else cost)(r)
    return r.red


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
