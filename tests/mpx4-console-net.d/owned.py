#!/usr/bin/env python3
"""tests/mpx4-console-net.d/owned.py — CONSOLE-OWNED-NAK (the `owned` way; pax#569,
notes/console-ownership.md): kmain_console booted `quiet`, its lease from dnsmasq on a tap,
and tools/dhcp-wire's `nak` scenario (configuration A, then B once the first `bound` is
printed: the renewal at T1 is refused). Run 1 is the full-screen probe (`/bin/klog-own hold`),
which owns the console while the lease is refused and taken again; run 2 is `/bin/dmesg -r -t`.

    owned.py LOG DIR       the row on one boot (DIR: tools/ps2-session's dumps.txt, before.ppm,
                           after.ppm); `PASS CONSOLE-OWNED-NAK …` or `FAIL CONSOLE-OWNED-NAK …`
    owned.py --selftest    the judge on synthetic logs and pictures

Held: the probe's first picture is taken before the refusal and its second after the new
lease's `ip:` line; between the two, COM1 holds `NAK from server`, `unbound:`, `bound
192.168.89.1xx` (configuration B's range) and `ip: 192.168.89.1xx`, in that order; the two
pictures are byte-identical and not blank; and the ring (dmesg's `<PRI>TEXT`, after `run 2:`)
holds the four lines at <4>. A refusal before the first picture is the setup's failure (the
probe did not paint before the renewal), said so by name.
"""
import re
import sys
from pathlib import Path

LINES = [
    ('NAK', rb'dhcp: \+[0-9]+\.[0-9]+ s NAK from server 192\.168\.89\.1 xid 0x[0-9a-f]{8}: "[^"\r\n]*"'),
    ('unbound', rb'dhcp: \+[0-9]+\.[0-9]+ s unbound: ip 0\.0\.0\.0 netmask 0\.0\.0\.0 gateway 0\.0\.0\.0; /etc/resolv\.conf: no servers'),
    ('bound', rb'dhcp: \+[0-9]+\.[0-9]+ s bound 192\.168\.89\.1[0-4][0-9] netmask 255\.255\.255\.0 gateway 192\.168\.89\.1; /etc/resolv\.conf: [^\r\n]*'),
    ('ip', rb'ip: 192\.168\.89\.1[0-4][0-9] netmask 255\.255\.255\.0 gateway 192\.168\.89\.1, MTU 1500[^\r\n]*'),
]


def judge(data, marks, before, after):
    why = []
    if 'before' not in marks or 'after' not in marks:
        return ['no before or after picture']
    b, a = marks['before'], marks['after']
    at = []
    for name, rx in LINES:
        m = re.search(rx + rb'\r?\n', data)  # a kernel line starts wherever the probe's cursor was: no ^
        if not m:
            why.append(f'no {name} line on COM1')
            return why
        at.append((name, m.start(), m.group(0)))
    if at[0][1] < b:
        why.append('setup: the renewal was refused before the probe\'s first picture (the probe did not paint in time)')
        return why
    if [x[1] for x in at] != sorted(x[1] for x in at) or at[-1][1] >= a:
        why.append('the four lines are not between the pictures in order: ' + ', '.join(f'{n}@{p}' for n, p, _ in at) + f' (pictures at {b} and {a})')
    if not (before.startswith(b'P6\n') and len(set(before[64:])) > 1):
        why.append('the first picture is blank')
    elif before != after:
        why.append('the owned screen changed between the pictures (the refusal\'s lines drawn over the probe)')
    m = re.search(rb'(?m)^run 2: /bin/dmesg -r -t\r?$', data)
    ring = [ln.rstrip(b'\r') for ln in data[m.end():].split(b'\n')] if m else []
    for name, _, text in at:
        if b'<4>' + text.rstrip(b'\r\n') not in ring:
            why.append(f'the {name} line is not in the ring at <4>')
    return why


def marks_of(d):
    out = {}
    f = Path(d) / 'dumps.txt'
    if f.exists():
        for line in f.read_text().splitlines():
            n, o = line.split()
            out[n] = int(o)
    return out


def selftest():
    fails = 0
    nak = b'dhcp: +12.34 s NAK from server 192.168.89.1 xid 0x1234abcd: "lease not found"\r\n'
    unb = b'dhcp: +12.34 s unbound: ip 0.0.0.0 netmask 0.0.0.0 gateway 0.0.0.0; /etc/resolv.conf: no servers\r\n'
    bnd = b'dhcp: +12.61 s bound 192.168.89.117 netmask 255.255.255.0 gateway 192.168.89.1; /etc/resolv.conf: nameserver 192.168.89.55\r\n'
    ipl = b'ip: 192.168.89.117 netmask 255.255.255.0 gateway 192.168.89.1, MTU 1500, TTL 64, DF set, no fragments either way\r\n'
    head = b'dhcp: +0.50 s bound 192.168.89.57 netmask 255.255.255.0 gateway 192.168.89.1; /etc/resolv.conf: nameserver 192.168.89.53\r\nrun 1: /bin/klog-own hold\r\nKLOG_OWNER_MARKER'
    pic = b'P6\n16 16\n255\n' + bytes(range(256)) * 3
    other = pic[:-1] + b'\x00'

    def log(ring=True):
        d = head
        b = len(d)
        d += nak + unb + bnd + ipl
        a = len(d)
        d += b'run 2: /bin/dmesg -r -t\r\n'
        if ring:
            for x in (nak, unb, bnd, ipl):
                d += b'<4>' + x
        return d, {'before': b, 'after': a}

    def check(name, why, want_ok):
        nonlocal fails
        ok = (not why) == want_ok
        print(('PASS' if ok else 'FAIL') + f' owned-nak-selftest {name}' + ('' if ok else f': {why}'))
        fails += not ok
    d, m = log()
    check('owned-screen-unchanged', judge(d, m, pic, pic), True)
    check('drawn-over-the-probe', judge(d, m, pic, other), False)
    check('not-in-the-ring', judge(*log(ring=False), pic, pic), False)
    check('renewal-before-the-paint', judge(d, {'before': len(head) + 5, 'after': m['after']}, pic, pic), False)
    check('no-second-picture', judge(d, {'before': m['before']}, pic, pic), False)
    check('blank-picture', judge(d, m, b'P6\n16 16\n255\n' + bytes(768), b'P6\n16 16\n255\n' + bytes(768)), False)
    print(('PASS' if not fails else 'FAIL') + ' owned-nak-selftest every case')
    return 1 if fails else 0


def main(argv):
    if argv[1:] == ['--selftest']:
        return selftest()
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    d = Path(argv[2])
    data = Path(argv[1]).read_bytes() if Path(argv[1]).exists() else b''
    try:
        before, after = (d / 'before.ppm').read_bytes(), (d / 'after.ppm').read_bytes()
    except OSError:
        before = after = b''
    why = judge(data, marks_of(d), before, after)
    if why:
        print('FAIL CONSOLE-OWNED-NAK ' + '; '.join(why), flush=True)
        return 1
    print('PASS CONSOLE-OWNED-NAK the refusal, unbound, bound and ip lines on COM1 and in the ring at <4>; the owned screen byte-identical', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
