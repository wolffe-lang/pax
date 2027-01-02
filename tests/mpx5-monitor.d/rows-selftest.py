#!/usr/bin/env python3
"""rows.py on a made-up run: every row green on a true one, and each row red on the fault it is for."""
import contextlib
import io
from pathlib import Path
import runpy
import tempfile

rows = runpy.run_path(str(Path(__file__).with_name('rows.py')))


def stat(label, cpu, at, **ones):
    values = dict(ctxt=0, btime=1000, processes=5, procs_running=1, procs_blocked=0) | ones
    out = ['stat-%s| cpu  %s' % (label, ' '.join(str(2 * v) for v in cpu))]
    out += ['stat-%s| cpu%d %s' % (label, i, ' '.join(map(str, cpu))) for i in range(2)]
    out += ['stat-%s| %s %d' % (label, k, v) for k, v in values.items()]
    return out + ['at %s %d %d' % (label, at * 10**9, at * 10**9)]


def good():
    z = [0] * 6
    out = ['processors 2']
    for n in ('uptime', 'loadavg', 'stat', 'version', 'statm'):
        out.append('form %s mode 100444 size 0 uid 0 gid 0' % n)
    out += ['uptime| 9.10 17.00', 'loadavg| 0.00 0.01 0.05 1/9 12', 'version| PAX version 1 #1 x', 'statm| 9 8 7 0 0 2 0',
            'ostype| PAX', 'osrelease| 1', 'kversion| #1 x']
    out += [s.replace('stat-stat|', 'stat|') for s in stat('stat', [1, 0, 1, 9] + z, 1)][:-1]
    for i in range(5):
        out += ['up| %d.00 %d.00' % (i + 1, i + 5), 'up-at %d %d' % ((i + 1) * 10**9, (i + 1) * 10**9)]
    for label, more in (('idle', [0, 0, 0, 200]), ('user', [100, 0, 0, 100]), ('nice', [0, 100, 0, 100]), ('system', [0, 0, 100, 100])):
        ran = [2000000 * (label in ('user', 'nice')), 2000000 * (label == 'system')]
        out += ['used %s-0 0 0' % label, 'used %s-1 %d %d' % (label, *ran)]
        out += stat(label + '-0', [0] * 10, 10) + stat(label + '-1', more + z, 12)
    out += stat('fork-0', [0] * 10, 20) + stat('fork-1', [0] * 10, 21, processes=25, ctxt=50)
    out += ['load-t0| 0.00 0.00 0.00 1/9 30', 'load-t1| 0.00 0.00 0.00 1/29 50', 'threads 20']
    out += stat('thread-1', [0] * 10, 22, processes=45, ctxt=90)
    out += ['load-pid| 0.00 0.00 0.00 1/10 51', 'newest 51', 'load-spin| 0.00 0.00 0.00 4/12 54']
    out += stat('spin', [0] * 10, 23, procs_running=4) + stat('quiet', [0] * 10, 24) + ['least running 1']
    out += ['btime real 1024000000000 boot 24000000000']
    out += stat('disk-0', [0, 0, 0, 2000] + z, 30) + stat('disk-1', [0, 0, 0, 2100, 100] + [0] * 5, 32) + ['blocked 0', 'blocked 1', 'ended disk 0']
    for label, mean, secs in (('duty', .5, 45), ('busy', 3, 30), ('vfork', 3, 30)):
        e = [mean * (1 - 2.718281828 ** (-secs / p)) for p in (60, 300, 900)]
        out += ['load-%s-0| 0.00 0.00 0.00 1/9 60' % label, 'at load-%s-0 0 0' % label,
                'load-%s-1| %.2f %.2f %.2f 1/9 60' % (label, *e), 'at load-%s-1 %d 0' % (label, secs * 10**9)]
    out += ['children duty 0 0', 'children duty-1 22500000 0']
    status = lambda k, s, res, sh: ['status-%s| VmSize:\t%d kB' % (k, s * 4), 'status-%s| VmRSS:\t%d kB' % (k, res * 4),
                                    'status-%s| RssFile:\t0 kB' % k, 'status-%s| RssShmem:\t%d kB' % (k, sh * 4)]
    out += ['statm-0| 900 100 10 0 0 90 0'] + status('0', 900, 100, 10)
    out += ['statm-file| 1412 612 522 0 0 90 0'] + status('file', 1412, 612, 522)
    out += ['statm-anon| 1924 1124 522 0 0 602 0', 'statm-gone| 900 100 10 0 0 90 0', 'statm-zombie| 0 0 0 0 0 0 0',
            'statm-reaped! errno 2', 'monitor end']
    return '\n'.join(out) + '\n'


def costs(us=9.0, made=1000):
    out = ['cost made %d' % made, 'monitor end']
    for n in ('uptime', 'loadavg', 'stat', 'version', 'self/statm', 'self/status'):
        for t in (1, 1000):
            took = 12 if n == 'self/status' else us if t > 1 else 5
            out.append('cost /proc/%s threads %d bytes 9 median %.2f p99 1.00 max 1.00 us' % (n, t, took))
    return '\n'.join(out)


HEAD = '    PID USER      PR  NI    VIRT    RES    SHR S  %CPU  %MEM     TIME+ COMMAND\n'
PAGE = ('top - 1:00:00 up 3 min,  ? users,  load average: 0.00, 0.00, 0.00\n%Cpu(s):  0.0 us, 0.0 sy\n' + HEAD
        + '      1 root      20   0    2844    988      ? S   0.0   0.0   0:00.00 init\n')


def judge(kind, text, who='pax'):
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as said:
        path = Path(d) / 'log'
        path.write_text(text)
        rc = rows['main']([kind, who, str(path)])
    red = [s.split()[1] for s in said.getvalue().splitlines() if s.startswith('FAIL')]
    assert bool(red) == bool(rc), said.getvalue()
    return red


def swap(old, new, count=-1):
    text = good()
    assert old in text, old
    return text.replace(old, new, count)


for kind, text in (('all', good()), ('cost', costs()), ('top', PAGE + PAGE)):
    assert judge(kind, text) == [], (kind, judge(kind, text))
for name, text in (
        ('ENDED', swap('monitor end', '')),
        ('FORM-uptime', swap('uptime| 9.10 17.00', 'uptime| 9.1 17.00')),
        ('FORM-uptime', swap('form uptime mode 100444', 'form uptime mode 100644')),
        ('FORM-loadavg', swap('1/9 12', '9 12')),
        ('FORM-stat', swap('stat| btime 1000\n', '', 1)),
        ('FORM-version', swap('version| PAX version 1', 'version| PAX version 2')),
        ('FORM-statm', swap('statm| 9 8 7 0 0 2 0', 'statm| 9 8 7 0 0 2')),
        ('UPTIME-GROWS', swap('up| 3.00', 'up| 2.90')),
        ('UPTIME-GROWS', swap('up| 3.00 7.00', 'up| 3.00 6.00')),
        ('STAT-TILE', swap('stat-disk-1| cpu1 0 0 0 2100 100', 'stat-disk-1| cpu1 0 0 0 2089 100')),
        ('STAT-TILE', swap('stat-user-1| cpu1 100 0 0 100', 'stat-user-1| cpu1 100 0 0 -1')),
        ('STAT-IDLE', swap('stat-idle-1| cpu  0 0 0 400', 'stat-idle-1| cpu  0 0 40 360')),
        ('STAT-USER', swap('stat-user-1| cpu  200 0 0', 'stat-user-1| cpu  0 0 200')),
        ('STAT-NICE', swap('stat-nice-1| cpu  0 200', 'stat-nice-1| cpu  200 0')),
        ('STAT-SYSTEM', swap('stat-system-1| cpu  0 0 200', 'stat-system-1| cpu  200 0 0')),
        ('STAT-COUNTS', swap('stat-fork-1| processes 25', 'stat-fork-1| processes 24')),
        ('STAT-RUNNING', swap('stat-spin| procs_running 4', 'stat-spin| procs_running 6')),
        ('STAT-RUNNING', swap('least running 1', 'least running 2')),
        ('STAT-BTIME', swap('stat-quiet| btime 1000', 'stat-quiet| btime 1010')),
        ('STAT-IOWAIT', swap('stat-disk-1| cpu  0 0 0 4200 200', 'stat-disk-1| cpu  0 0 0 4400 0')),
        ('STAT-TILE', swap('stat-disk-1| cpu1 0 0 0 2100 100', 'stat-disk-1| cpu1 0 0 0 2100 0')),
        ('STAT-IOWAIT', swap('blocked 1', 'blocked 0')),
        ('LOAD-TASKS', swap('newest 51', 'newest 50')),
        ('LOAD-DUTY', swap('load-duty-1| 0.26', 'load-duty-1| 2.11')),
        ('LOAD-BUSY', swap('load-busy-1| 1.18', 'load-busy-1| 0.40')),
        ('LOAD-VFORK', swap('load-vfork-1| 1.18', 'load-vfork-1| 0.00')),
        ('STATM-STATUS', swap('statm-0| 900 100 10', 'statm-0| 900 100 0')),
        ('STATM-SHARED', swap('statm-anon| 1924 1124 522', 'statm-anon| 1924 1124 1034')),
        ('STATM-ENDED', swap('statm-reaped! errno 2', 'statm-reaped! errno 3'))):
    assert name in judge('all', text), (name, judge('all', text))
assert len(judge('cost', costs(60))) == 5 and judge('cost', costs(13)) == ['COST-statm'] and judge('cost', costs(made=512)) == ['COST-THREADS']
assert judge('top', PAGE) == ['TOP'] and judge('top', PAGE + PAGE.replace('3 min', '?')) == ['TOP']
assert judge('top', PAGE + PAGE.replace('0:00.00 init', '? init')) == ['TOP']
assert len(judge('all', 'nothing\n')) == 23, judge('all', 'nothing\n')
assert judge('all', swap('stat-disk-1| cpu1 0 0 0 2100 100', 'stat-disk-1| cpu1 0 0 0 2089 100'), 'linux') == []
print('PASS rows-selftest: every row green on a true run and red on its own fault')
