#!/usr/bin/env python3
"""MM-RETURN: a successful private anonymous mmap, and a munmap, enters the kernel lock once, not twice.

memret.c maps and unmaps single pages in 1, 4 and 16 processes, each with its own space, and reads /proc/pax-held between. Counts: the
host's speed decides none of them. For each call and number of processes:
  MM-RETURN-<map|unmap>-<processes>   second entries at most a tenth of the calls. Void when the calls themselves did not go right, or when
                                      their first entries are not as many as the calls, within a twentieth: then something else was counted
And what the calls do, whatever their way back (leg hit; two processors and more):
  MM-RETURN-INTERRUPTED  2,000 signals, one at a time, 300 stops, 300 attaches and 200 ends by another thread, each while a thread maps and
                         unmaps without a pause: every signal is handled, not one in a hundred later than the call it met, a stopped
                         process does nothing and goes on after, every end is the one asked for, and the space has not grown
  memret.py run OUT ISO SMP | judge OUT [ROW,ROW...] | --selftest      judge: exit 0 if exactly the rows named are red"""
import re
import subprocess
import sys
import time
from pathlib import Path

LINE = re.compile(r'MEMRET (map|unmap) processes (\d+) calls (\d+) first (\d+) second (\d+) all (\d+) bad (\d+)')


def rows(seen):
    """row -> (green, void, what it saw)"""
    if any(x.startswith(('PANIC ', 'MEMRET broken')) for x in seen) or 'MEMRET over' not in seen:
        return {}
    out = {}
    said = {}
    for x in seen:
        m = re.match(r'MEMRET (signals|stops|ends) (.*)', x)
        if m:
            said[m[1]] = {k: int(v) for k, v in re.findall(r'([a-z][a-z0-9-]*) (-?\d+)', m[2])} | {'say': m[2]}
    if 'ends' in said:
        a, b, c = said['signals'], said['stops'], said['ends']
        ok = (a['handled'] == a['sent'] and a['lost'] == a['bad'] == a['grown'] == 0 and a['late'] * 100 <= a['sent'] and b['went-on'] == b['traced'] == b['of']
              and b['moved'] == b['bad'] == 0 and b['mapped-50'] == 50 and c['right'] == c['of'] and c['bad'] == 0)
        out['MM-RETURN-INTERRUPTED'] = (ok, False, '; '.join(x['say'] for x in (a, b, c)))
    for m in filter(None, map(LINE.fullmatch, seen)):
        calls, first, second, _all, bad = map(int, m.groups()[2:])
        out[f'MM-RETURN-{m[1]}-{m[2]}'] = (second * 10 <= calls, bad != 0 or calls == 0 or abs(first - calls) * 20 > calls, f'{m[0][7:]}, {second / max(calls, 1):.3f} second entries a call')
    return out


def judge(seen, red):
    got = rows(seen)
    for r, (ok, void, saw) in got.items():
        print(('FAIL ' if void or not ok else 'PASS ') + f'{r}: {"void, " if void else ""}{saw}')
    return bool(got) and not any(v for _, v, _ in got.values()) and {r for r, (ok, _, _) in got.items() if not ok} == set(red)


def run(out, iso, smp):
    serial = out / 'serial'
    q = subprocess.Popen(['qemu-system-x86_64', '-machine', 'q35', '-cpu', 'max', '-accel', 'kvm', '-smp', smp, '-m', '4G', '-display', 'none', '-monitor', 'none', '-parallel', 'none',
                          '-nic', 'none', '-no-reboot', '-serial', f'file:{serial}', '-drive', f'file={iso},format=raw,media=cdrom,readonly=on', '-boot', 'd'],
                         stdout=(out / 'qemu.log').open('w'), stderr=subprocess.STDOUT)
    end, seen = time.monotonic() + 600, []
    while q.poll() is None and time.monotonic() < end and not any(x.startswith(('MEMRET over', 'MEMRET broken', 'PANIC ')) for x in seen):
        time.sleep(0.2)
        seen = lines(serial)
    q.kill()
    q.wait()
    print('\n'.join(x for x in lines(serial) if x.startswith(('MEMRET', 'PANIC'))))


def lines(serial):
    return serial.read_text(errors='replace').replace('\r', '').splitlines() if serial.exists() else []


def selftest():
    import contextlib
    import io
    one = lambda what, n, second, first=20000, bad=0: f'MEMRET {what} processes {n} calls 20000 first {first} second {second} all 50000 bad {bad}'
    good = [one('map', 1, 3), one('unmap', 1, 2000), 'MEMRET over']
    with contextlib.redirect_stdout(io.StringIO()):
        assert judge(good, ()) and not judge(good, ['MM-RETURN-map-1'])
        assert judge([one('map', 1, 20000)] + good[1:], ['MM-RETURN-map-1']) and judge([good[0], one('unmap', 1, 2001), good[2]], ['MM-RETURN-unmap-1'])
        assert not judge([one('map', 1, 3, bad=1)] + good[1:], ()) and not judge([one('map', 1, 3, first=18000)] + good[1:], ())
        hit = ['MEMRET signals sent 2000 handled 2000 lost 0 late 3 bad 0 grown 0', 'MEMRET stops of 300 went-on 300 traced 300 moved 0 bad 0 mapped-50 50', 'MEMRET ends of 200 right 200 bad 0']
        whole = [*hit, 'MEMRET over']
        assert judge(whole, ())
        for a, b, r in (('handled 2000', 'handled 1999', 'INTERRUPTED'), ('late 3', 'late 30', 'INTERRUPTED'),
                        ('grown 0', 'grown 7', 'INTERRUPTED'), ('went-on 300', 'went-on 299', 'INTERRUPTED'), ('moved 0', 'moved 1', 'INTERRUPTED'), ('mapped-50 50', 'mapped-50 100', 'INTERRUPTED'), ('right 200', 'right 199', 'INTERRUPTED')):
            assert judge([x.replace(a, b) for x in whole], ['MM-RETURN-' + r]), (a, b)
        assert not judge(good[:2], ()) and not judge(['PANIC x'] + good, ()) and not judge([], ())
    print('PASS MM-RETURN judge controls=17')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a == ['--selftest']:
        selftest()
    elif len(a) == 4 and a[0] == 'run':
        run(Path(a[1]), a[2], a[3])
    elif len(a) in (2, 3) and a[0] == 'judge':
        sys.exit(not judge(lines(Path(a[1]) / 'serial'), a[2].split(',') if len(a) == 3 and a[2] else ()))
    else:
        print(__doc__)
        sys.exit(2)
