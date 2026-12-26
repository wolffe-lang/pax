#!/usr/bin/env python3
"""tests/mpx6-services.d/units.py: burrowd and logd under alpha, from the units the images ship (user/units).

    units.py --images DIR --elf KERNEL.elf --tier T --leg bios|uefi --accel A --out DIR

DIR is tests/mpx6-services' second tree (files.txt, tools/mkshadow, burrowd_config, missing.txt): an installed
system's shape, /bin/login as pid 1, which execs /bin/init. The guest is on a tap in the rig's network, leased
192.168.89.20 (tests/mpx5-burrowd.d/rows.py's Console, Client and Net, imported), so the rig's ssh logs in as a
machine on the LAN would. An ext3 volume holds /var/log across the boots. Root's commands go over ssh through
`sudo -k -S`, so what they print is never mixed with the kernel's lines on the serial port.

Five boots:
  alpha      `pax.services=alpha`: S1, S8, S9, S4, S6, S2, S10, then `poweroff` for S5
  again      the same volume, `pax.services=alpha`: S5's records, then S7
  ends       /bin/burrowd and /bin/logd stand-ins that end at once: S3
  no-key     /bin/burrow-keygen a stand-in that fails: S11
  hooks      `pax.services=hooks`: S12

The rows, each `PASS <row> ...` or `FAIL <row> ...` at column 0:
  U0  the image: every program, unit and hook of the tree in it
  S1  burrowd-key done, burrowd and logd running, one process of each, alpha's own children; the host key made at
      this boot, its fingerprint on the console and the one ssh is shown; a command over ssh
  S2  burrowd killed with KILL, then with TERM: each time alpha waits at least 1 s and starts it again, a new
      pid, and ssh logs in
  S3  a burrowd that exits 0 at once and a logd that exits 1 at once: each started again after 1, 2, 4, 8, 16 and
      32 s, and neither ever `failed`
  S4  as pax: `alpha status` names the three units, `alpha restart logd` is denied; through sudo it is done, and
      logd has a new pid
  S5  `poweroff`: alpha stops burrowd, leaves logd and exits 0 before the kernel's end line, which kills neither
      alpha nor logd; at the next boot the last thing logd wrote is that the kernel's end stopped it
  S6  an ssh session open across `sudo alpha restart burrowd` goes on to its end
  S7  alpha killed: init starts it again, the new alpha refuses burrowd and logd (`from an earlier manager`), and
      the one burrowd and the one logd are the old ones, with ssh answering
  S8  a hook with no unit of its name runs once (it is called `pax-boot`, as the hook that confirms a new kernel
      is); the hooks burrowd and logd do not run
  S9  alpha's lines for the start of burrowd and logd are in /var/log/kern.log at the information level, which a
      quiet console does not draw (tests/mpx5-burrowd's B43 holds that)
  S10 512 epoll objects held by one program for 10 s and burrowd killed meanwhile: burrowd, which needs one of its
      own, is back at its first start and answers ssh while they are still held, and alpha is the same process
      after. (There were sixteen in the whole machine until pax#1092: one program could not have 512.)
  S11 no host key: burrowd-key `failed`, burrowd not started for that reason, root logs in at the console
  S12 the hooks chosen: both hooks run as before, no alpha, a command over ssh
Exit 0 when every row held, 1 otherwise, 3 when the rig cannot run here.
"""
import argparse
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
_spec = importlib.util.spec_from_file_location('burrowd_rows', ROOT / 'tests/mpx5-burrowd.d/rows.py')
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

AT = (B.GUEST, 22)
ROWS = ['U0'] + ['S%d' % n for n in range(1, 13)]
WAITS = [1000, 2000, 4000, 8000, 16000, 32000]
ENDS_FOR = 100  # seconds the `ends` boot is watched: the sixth wait begins 31 s after the first start
FAILS = []
SEEN = set()
ARGS = None


def say(line):
    print(line, flush=True)


def verdict(row, why, said):
    """One line a row: `why` is what did not hold (empty: it held)."""
    SEEN.add(row)
    if why:
        FAILS.append(row)
        say('FAIL %s %s' % (row, '; '.join(why)))
    else:
        say('PASS %s %s' % (row, said))


# ---------------------------------------------------------------- readings (units-selftest.py holds these)

def units_of(reply):
    """name -> status object, from what `alpha list --format=1` printed."""
    lines = reply.decode(errors='replace').splitlines()
    if not lines:
        raise ValueError('alpha list printed nothing')
    answer = json.loads(lines[-1])
    if answer.get('ok') is not True or not isinstance(answer.get('units'), list):
        raise ValueError('not a list of units: %r' % lines[-1][:200])
    return {u['name']: u for u in answer['units']}


def processes(text):
    """[(pid, name, parent, group)] of the /proc/PID/stat lines `text` holds before its LISTED; the listing must
    name pid 1 as init."""
    lines = text.decode(errors='replace').splitlines()
    if not lines or lines[-1] != 'LISTED':
        raise ValueError('no whole listing of /proc: %r' % lines[-3:])
    out = []
    for line in lines[:-1]:
        head, _, rest = line.rpartition(') ')
        pid, _, name = head.partition(' (')
        f = rest.split()
        if not pid.isdigit() or len(f) < 4 or not f[1].isdigit() or not f[2].isdigit():
            raise ValueError('not a stat line: %r' % line)
        out.append((int(pid), name, int(f[1]), int(f[2])))
    if (1, 'init') not in [p[:2] for p in out]:
        raise ValueError('the listing has no `1 (init`')
    return out


def leaders(procs, name, parents):
    """The pids of the processes `name` that lead their group and have one of `parents`."""
    return [p for p, n, parent, group in procs if n == name and p == group and parent in parents]


def backoffs(seen, unit):
    """[(the end's cause, the wait in ms)] of each line of alpha's that puts `unit` in backoff."""
    rx = rb'alpha: @(\d+) ' + re.escape(unit.encode()) + rb': [a-z]+ -> backoff \((.*?); next start @(\d+)\)'
    return [(m.group(2).decode(), int(m.group(3)) - int(m.group(1))) for m in re.finditer(rx, seen)]


def last_end(kern):
    """logd's own last line of the boot before the newest one in kern.log, or ''."""
    own = [l for l in kern.splitlines() if ' == ' in l]
    marks = [i for i, l in enumerate(own) if ' == boot ' in l]
    if len(marks) < 2:
        raise ValueError('kern.log has %d boot markers, not two or more' % len(marks))
    before = own[marks[-2] + 1:marks[-1]]
    return before[-1] if before else ''


# ---------------------------------------------------------------- the guest

class Guest:
    """One boot: its console, and the ssh of the rig."""

    def __init__(self, out, name, iso, vol, client):
        self.dir = out / name
        self.dir.mkdir()
        self.con = B.Console(self.dir, iso, vol)
        self.client = client
        self.key = None

    def after(self, start, pattern, timeout):
        """The first match of `pattern` after byte `start` of the serial log, or None."""
        rx = re.compile(pattern, re.M)
        end = time.monotonic() + timeout
        while True:
            m = rx.search(self.con.seen, start)
            if m or time.monotonic() >= end or self.con.q.poll() is not None:
                return m
            self.con.pump(0.1)

    def mark(self):
        self.con.pump(0.2)
        return len(self.con.seen)

    def rest(self, seconds):
        """The serial port read for `seconds`."""
        end = time.monotonic() + seconds
        while time.monotonic() < end and self.con.q.poll() is None:
            self.con.pump(0.1)

    def up(self):
        """The host key's line and the login prompt, in either order (under alpha init does not wait for the units, so
        the line may follow the prompt on its own line), and the key ssh is shown; what was wrong, as a list."""
        m = self.after(0, rb'burrowd: host key (256 SHA256:[A-Za-z0-9+/]{43}) ([^\n]*)\n', 300)
        if not m:
            return [self.con.silent() or 'no host key line on the console: %r' % self.con.text()[-400:]]
        self.key = m.group(1).decode()
        why = [] if m.group(2).endswith(b'(made at this boot)') else ['the host key was not made at this boot']
        if not self.after(0, rb'login: ', 120):
            why.append('no login: prompt')
        seen = self.client.dir / 'seen_hosts'
        for _ in range(30):  # ssh itself, not ssh-keyscan, which offers no strict key exchange (the burrowd suite's B1)
            seen.unlink(missing_ok=True)
            subprocess.run(['ssh', '-F', '/dev/null', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=accept-new',
                            '-o', 'HashKnownHosts=no', '-o', 'UserKnownHostsFile=%s' % seen, '-o',
                            'GlobalKnownHostsFile=/dev/null', '-o', 'PubkeyAuthentication=no', '-o', 'PasswordAuthentication=no',
                            '-o', 'KbdInteractiveAuthentication=no', '-o', 'ConnectTimeout=5', 'nobody@' + B.GUEST, 'true'],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
            lines = seen.read_text().splitlines() if seen.exists() else []
            if lines and lines[0].split()[1:2] == ['ssh-ed25519']:
                break
            self.rest(1)
        else:
            return why + ['ssh was shown no ed25519 key at %s:22' % B.GUEST]
        self.client.kh.write_text(lines[0] + '\n')
        pub = self.client.dir / 'guest.pub'
        pub.write_text(' '.join(lines[0].split()[1:3]) + '\n')
        shown = '256 ' + B.run(['ssh-keygen', '-l', '-E', 'sha256', '-f', pub]).stdout.decode().split()[1]
        if shown != self.key:
            why.append('the console says %s, ssh is shown %s' % (self.key, shown))
        return why

    def ssh(self, cmd, timeout=60, data=None):
        """`cmd` as pax; (status, stdout, stderr), the status None when it took too long."""
        self.con.pump(0.1)
        try:
            return self.client.ssh(AT, [cmd], timeout=timeout, data=data)
        except subprocess.TimeoutExpired:
            return None, b'', b'[row: timed out]'
        finally:
            self.con.pump(0.1)

    def root(self, cmd, timeout=90):
        """`cmd` (no single quote in it) as root, through sudo over ssh."""
        return self.ssh("sudo -k -S -p '' sh -c '%s'" % cmd, timeout, (B.PASSWORDS['pax'] + '\n').encode())

    def units(self):
        r = self.ssh('alpha list --format=1')
        if r[0] != 0:
            raise ValueError('alpha list: %s' % B.show(r))
        return units_of(r[1])

    def settled(self, wants, timeout=90):
        """alpha's units once each NAME of `wants` is in its state, or as they are after `timeout` s."""
        end = time.monotonic() + timeout
        while True:
            got, last = {}, None
            try:
                got = self.units()
            except (ValueError, KeyError) as e:
                last = e
            if last is None and all(got.get(n, {}).get('state') == s for n, s in wants.items()):
                return got
            if time.monotonic() >= end:
                if last is not None:
                    raise last
                return got
            self.rest(0.5)

    def processes(self):
        return processes(self.ssh('for d in /proc/[0-9]*; do if read l < $d/stat; then echo "$l"; fi; done '
                                  '2> /dev/null; echo LISTED')[1])

    def alpha(self, procs=None):
        found = leaders(procs or self.processes(), 'alpha', (1,))
        if len(found) != 1:
            raise ValueError('one alpha under pid 1 wanted, %r found' % found)
        return found[0]


def state(units, name):
    u = units.get(name)
    return 'no unit' if u is None else '%s (%s)' % (u['state'], u['cause'])


def wanted(units, wants):
    """What is wrong with the units' states."""
    return ['%s is %s, not %s' % (n, state(units, n), s) for n, s in wants.items()
            if units.get(n, {}).get('state') != s]


ALL = {'burrowd-key': 'done', 'burrowd': 'running', 'logd': 'running'}
HOOKS_SAY = (b'burrowd: started; its log is', b"logd: started; the kernel's log is")


def logs_in(g, what='id over ssh'):
    r = g.ssh('id -u')
    return [] if r[:2] == (0, b'1000\n') else ['%s: %s' % (what, B.show(r))]


def moved(g, name, old, timeout=60):
    """`name`'s main pid once it is running with another than `old`, or 0."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            u = g.units().get(name, {})
            if u.get('state') == 'running' and u.get('main_pid') not in (0, None, old):
                return u['main_pid']
        except (ValueError, KeyError):
            pass
        g.rest(0.5)
    return 0


# ---------------------------------------------------------------- the rows: each (what did not hold, what was seen)

def s1(g, said):
    units = g.settled(ALL)
    why = list(said) + wanted(units, ALL)
    procs = g.processes()
    alpha = g.alpha(procs)
    for name in ('burrowd', 'logd'):
        found, main = leaders(procs, name, (alpha,)), units.get(name, {}).get('main_pid')
        if found != [main]:
            why.append('%s: alpha\'s children are %r, its status names pid %s' % (name, found, main))
    why += logs_in(g)
    return why, 'burrowd-key done, one burrowd and one logd under alpha, %s made and shown, ssh logs in' % g.key


def s8(g, _):
    r = g.ssh('cat /run/pax-boot.calls')
    why = [] if r[:2] == (0, b'ran\n') else ['the hook with no unit: %s, not one run' % B.show(r)]
    why += ['a replaced hook ran: %r' % line.decode() for line in HOOKS_SAY if line in g.con.seen]
    return why, 'the hook pax-boot ran once, the hooks burrowd and logd did not'


def s9(g, _):
    want = {n: re.compile(r' daemon\.info #\d+ alpha: @\d+ %s: [a-z]+ -> running$' % n, re.M) for n in ('burrowd', 'logd')}
    lacks = list(want)
    for _ in range(10):  # logd writes what it read within a second
        text = g.root('cat /var/log/kern.log')[1].decode(errors='replace')
        lacks = [n for n, rx in want.items() if not rx.search(text)]
        if not lacks:
            break
        g.rest(1)
    return ['kern.log has no information line for the start of %s' % n for n in lacks], \
        'both starts are in kern.log at the information level'


def s4(g, _):
    why = []
    r = g.ssh('alpha status')
    text = r[1].decode(errors='replace')
    if r[0] != 0 or [n for n, s in ALL.items() if not re.search(r'^%s: %s\b' % (n, s), text, re.M)]:
        why.append('alpha status as pax: %s' % B.show(r))
    old = g.units().get('logd', {}).get('main_pid')
    r = g.ssh('alpha restart logd')
    if r[0] != 1 or not r[2].startswith(b'alpha: denied: '):
        why.append('alpha restart logd as pax: %s' % B.show(r))
    r = g.root('alpha restart logd')
    if r[0] != 0:
        why.append('alpha restart logd through sudo: %s' % B.show(r))
    new = moved(g, 'logd', old)
    if not old or not new:
        why.append('logd was pid %s, then %s' % (old, new))
    return why, 'status answers pax, a restart is denied to pax and done through sudo (logd %s, then %s)' % (old, new)


def s6(g, _):
    old = g.units().get('burrowd', {}).get('main_pid')
    p = g.client.ssh_start(AT, ['echo one; sleep 60; echo two'])
    try:
        first = p.stdout.readline()
        if first != b'one\n':
            return ['the session did not start: %r' % first], ''
        g.root('alpha restart burrowd')  # through a session the restart must leave alone too: not judged here
        new = moved(g, 'burrowd', old, 40)
        why = [] if old and new else ['burrowd was pid %s, then %s' % (old, new)]
        if p.poll() is not None:
            why.append('the open session had ended (status %s) by the time burrowd was back' % p.returncode)
        out, err = p.communicate(timeout=120)
        if (p.returncode, out) != (0, b'two\n'):
            why.append('the open session: status %s, then %r, %r' % (p.returncode, out, err[-200:]))
        return why, 'burrowd %s, then %s; the session opened before went on to its end' % (old, new)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


def s2(g, _):
    why, told = [], []
    for number, ends in ((9, ('killed by signal KILL',)), (15, ('killed by signal TERM', 'exited 0'))):
        pid = g.units().get('burrowd', {}).get('main_pid')
        if not pid:
            why.append('alpha runs no burrowd to kill')
            continue
        mark = g.mark()
        g.root('kill -%d %d' % (number, pid))
        g.after(mark, rb'burrowd: [a-z]+ -> backoff [^\n]*\n', 20)
        got = backoffs(g.con.seen[mark:], 'burrowd')
        if len(got) != 1 or got[0][0] not in ends or got[0][1] < 1000:
            why.append('kill -%d: alpha put burrowd in backoff as %r, not once for 1000 ms or more' % (number, got))
        new = moved(g, 'burrowd', pid)
        if not new:
            why.append('kill -%d: burrowd %d did not come back' % (number, pid))
        why += logs_in(g, 'ssh after kill -%d' % number)
        told += ['%s, again after %d ms' % one for one in got]
    return why, '; '.join(told)


def s10(g, _):
    alpha = g.alpha()
    pid = g.units().get('burrowd', {}).get('main_pid')
    if not pid:
        return ['alpha runs no burrowd to kill'], ''
    mark = g.mark()
    # S2 has just killed burrowd twice, so alpha waits 4 s before this start: the hold is 10 s.
    g.root('/root/rows/epollhold 10 %d < /dev/null > /dev/null 2>&1 &' % pid)
    new = moved(g, 'burrowd', pid, 150)
    why = [] if new else ['burrowd did not come back']
    r = g.root('cat /run/epollhold.txt')  # over ssh, so burrowd has answered by now
    m = re.fullmatch(rb'held (512) errno 0 kill 0\n(over\n)?', r[1])
    if not m:
        why.append('one program was not given 512 epoll objects: %s' % B.show(r))
    elif m.group(2):
        why.append('the 512 were given back before burrowd answered: the row shows nothing')
    g.rest(2)
    if new and g.units().get('burrowd', {}).get('main_pid') != new:
        why.append('burrowd %d did not stay' % new)
    ends = backoffs(g.con.seen[mark:], 'burrowd')
    if len(ends) != 1 or ends[0][0] != 'killed by signal KILL':
        why.append('burrowd was not back at its first start: alpha put it in backoff as %r' % ends)
    now = g.alpha()
    if now != alpha or b'init: /bin/alpha ended' in g.con.seen[mark:]:
        why.append('alpha did not live through it: pid %d, then %d' % (alpha, now))
    return why, '%s objects held, burrowd answering meanwhile; alpha is still pid %d, burrowd %d, then %d' % (
        m.group(1).decode() if m else 'no', alpha, pid, new)


def s5_end(g):
    """`poweroff` at the first boot; what did not hold."""
    mark = g.mark()
    g.root('/bin/poweroff', 30)
    end = g.after(mark, rb'PAX: the end: [^\n]*\n', 120)
    why = [] if end else ['no end line of the kernel\'s']
    before = g.con.seen[mark:end.start()] if end else g.con.seen[mark:]
    for what, rx in (('stop of burrowd', rb'alpha: @\d+ burrowd: running -> stopping'), ('end', rb'alpha: @\d+ exit 0\n')):
        if not re.search(rx, before):
            why.append('alpha\'s %s is not before the kernel\'s end line' % what)
    # The kernel's end signals logd too: alpha may see logd end by itself before it ends, and that is no fault.
    for what, rx in (('stopped logd', rb'running -> stopping'), ('sent logd a signal', rb'do signal '),
                     ('started logd again', rb'[a-z]+ -> starting')):
        if re.search(rb'alpha: @\d+ logd: ' + rx, before):
            why.append('alpha %s' % what)
    g.after(mark, rb'^halt$', 60)
    for line in re.findall(rb'PAX: SIGKILL at the end: ([^\n]*)', g.con.seen[mark:]):
        if re.search(rb'\b(alpha|logd) pid ', line):
            why.append('the end needed SIGKILL: %s' % line.decode(errors='replace'))
    return why


def s5(g, before):
    r = g.root('cat /var/log/kern.log.1 /var/log/kern.log 2> /dev/null')
    line = last_end(r[1].decode(errors='replace'))
    why = list(before)
    if "SIGTERM from the kernel's end" not in line:
        why.append('logd\'s last line of the boot before: %r' % line)
    return why, 'alpha stopped burrowd, left logd and exited 0; logd\'s last line names the kernel\'s end'


def s7(g, _):
    units = g.settled(ALL)
    why = wanted(units, ALL)
    old = {n: units.get(n, {}).get('main_pid') for n in ('burrowd', 'logd')}
    alpha = g.alpha()
    mark = g.mark()
    g.root('kill -9 %d' % alpha)
    if not g.after(mark, rb'init: /bin/alpha ended \(killed by signal 9\); again in 1 s', 20):
        why.append('init did not say it starts alpha again')
    g.after(mark, rb'alpha: manager [0-9.]+ pid \d+ root /', 20)
    units = g.settled({'burrowd': 'failed', 'logd': 'failed'}, 30)
    procs = g.processes()
    now = g.alpha(procs)
    if now == alpha:
        why.append('alpha is still pid %d' % alpha)
    for name, pid in old.items():
        if not re.search(r'refused: its process group \d+ from an earlier manager still has members', state(units, name)):
            why.append('%s is %s' % (name, state(units, name)))
        found = leaders(procs, name, (1, now))
        if found != [pid]:
            why.append('%s runs as %r, not %s alone' % (name, found, pid))
    why += logs_in(g)
    return why, 'alpha %d, then %d, which starts no second burrowd or logd; ssh still answers' % (alpha, now)


def s3(g, _):
    if not g.after(0, rb'login: ', 300):
        return ['no login: prompt: %r' % g.con.text()[-300:]], ''
    names = (('burrowd', 'exited 0'), ('logd', 'exited 1'))
    end = time.monotonic() + ENDS_FOR
    while time.monotonic() < end and g.con.q.poll() is None:
        g.con.pump(0.2)
        if all(len(backoffs(g.con.seen, n)) >= len(WAITS) for n, _ in names):
            break
    g.rest(1)
    why = []
    for name, cause in names:
        got = backoffs(g.con.seen, name)
        if got[:len(WAITS)] != [(cause, w) for w in WAITS]:
            why.append('%s: %r' % (name, got))
        if re.search(rb'%s: [a-z]+ -> (failed|inactive)' % name.encode(), g.con.seen):
            why.append('alpha gave %s up' % name)
    return why, 'burrowd (exit 0) and logd (exit 1) started again after %s s' % ', '.join(str(w // 1000) for w in WAITS)


def s11(g, _):
    if not g.after(0, rb'burrowd: no host key could be made at ', 300):
        return ['the console does not say that no key could be made: %r' % g.con.text()[-300:]], ''
    why = []
    if not g.after(0, rb'burrowd: [a-z]+ -> inactive \(needs burrowd-key, which failed\)', 30):
        why.append('alpha does not say why burrowd is not started')
    if re.search(rb'alpha: @\d+ burrowd: pid ', g.con.seen):
        why.append('burrowd was started')
    if not g.after(0, rb'login: ', 120):
        return why + ['no login: prompt'], ''
    g.rest(3)
    g.con.cursor = len(g.con.seen)
    g.con.type('')
    for what, wait, typed in (('login:', r'login: $', 'root'), ('Password:', r'Password: $', B.PASSWORDS['root'])):
        if not g.con.wait(wait, 60):
            return why + ['no %s prompt' % what], ''
        g.con.type(typed, secret=what == 'Password:')
    if not g.con.wait(r'[$#] $', 60):
        why.append('root did not log in')
    return why, 'burrowd-key failed, burrowd was not started and says so, root logged in'


def s12(g, said):
    why = list(said)
    why += ['no line %r' % line.decode() for line in HOOKS_SAY if not g.after(0, re.escape(line), 30)]
    if leaders(g.processes(), 'alpha', (1,)) or b'alpha: manager ' in g.con.seen:
        why.append('an alpha runs')
    why += logs_in(g)
    return why, 'both hooks ran, no alpha, ssh logs in'


def judge(row, check, g, given=None):
    """`check` at the guest; whatever stops it is the row's failure."""
    try:
        why, said = check(g, given)
    except Exception as e:
        why, said = ['%s: %s' % (type(e).__name__, e)], ''
    verdict(row, why, said)


# ---------------------------------------------------------------- the image

def tree(work, client, swap):
    """The tree's files, programs stripped once, those of `swap` (a guest path -> a script) in place of its own."""
    out = []
    for line in (ARGS.images / 'files.txt').read_text().splitlines():
        path, eq, rest = line.partition('=')
        if not line or path in swap:
            continue
        if eq and path.startswith('/bin/') and '->' not in path:
            src, _, spec = rest.partition(':')
            with open(src, 'rb') as f:
                elf = f.read(4) == b'\x7fELF'
            if elf:
                stripped = work / ('bin-' + path[len('/bin/'):])
                if not stripped.exists():
                    B.run(['strip', '-o', stripped, src])
                line = '%s=%s:%s' % (path, stripped, spec)
        out.append(line)
    for path, text in swap.items():
        f = work / ('swap-' + path.strip('/').replace('/', '-'))
        f.write_text(text)
        out.append('%s=%s:755' % (path, f))
    keys = work / 'authorized_keys'
    keys.write_text(client.pub('pax'))
    config = work / 'burrowd_config'
    config.write_text('\n'.join('ListenAddress 0.0.0.0' if l.split()[:1] == ['ListenAddress'] else l
                                for l in (ARGS.images / 'burrowd_config').read_text().splitlines()) + '\n')
    return out + ['/etc/shadow=%s:600' % (work / 'shadow'), '/home/pax/.ssh/:700:1000:1000',
                  '/home/pax/.ssh/authorized_keys=%s:600:1000:1000' % keys, '/etc/burrowd/burrowd_config=%s:644' % config]


def archive(work, name, files):
    B.run([ROOT / 'tools/mkinitramfs', work / (name + '.cpio')] + files, timeout=B.MKINITRAMFS_BOUND)
    return work / (name + '.cpio')


def image(work, name, cpio, word):
    text = (ROOT / 'boot/limine-initramfs-quiet.conf').read_text()
    conf = work / (name + '.conf')
    conf.write_text(text.replace('cmdline: quiet', 'cmdline: quiet ' + word))
    if conf.read_text() == text:
        raise ValueError('boot/limine-initramfs-quiet.conf has no `cmdline: quiet`')
    iso = work / (name + '.iso')
    B.run([ROOT / 'tools/mkimage', '--conf', conf, '--add', cpio, 'initramfs.cpio', ARGS.elf, iso])
    return iso


def end_at_once(status):
    return '#!/bin/pelt\n# tests/mpx6-services: a stand-in that ends at once.\nexit %d\n' % status


def boots(out, work, client, vol):
    whole = archive(work, 'whole', tree(work, client, {}))
    ends = archive(work, 'ends', tree(work, client, {'/bin/burrowd': end_at_once(0), '/bin/logd': end_at_once(1)}))
    nokey = archive(work, 'no-key', tree(work, client, {'/bin/burrow-keygen': end_at_once(1)}))
    on = 'pax.services=alpha'
    ended = ['the first boot did not get to its end']

    def boot(name, cpio, word, body, halt=5):
        g = None
        try:
            g = Guest(out, name, image(work, name, cpio, word), vol, client)
            body(g)
        except Exception as e:  # no image or no machine: the rows it owes are red by their absence
            say('boot %s: %s: %s' % (name, type(e).__name__, e))
        finally:
            if g is not None:
                g.con.quit(halt)

    def first(g):
        judge('S1', s1, g, g.up())
        for row, check in (('S8', s8), ('S9', s9), ('S4', s4), ('S6', s6), ('S2', s2), ('S10', s10)):
            judge(row, check, g)
        ended[:] = s5_end(g)

    def second(g):
        judge('S5', s5, g, ended + g.up())
        judge('S7', s7, g)

    boot('alpha', whole, on, first, 60)
    boot('again', whole, on, second)
    boot('ends', ends, on, lambda g: judge('S3', s3, g))
    boot('no-key', nokey, on, lambda g: judge('S11', s11, g))
    boot('hooks', whole, 'pax.services=hooks', lambda g: judge('S12', s12, g, g.up()))


def main():
    global ARGS
    a = argparse.ArgumentParser()
    for k in ('images', 'elf', 'tier', 'leg', 'accel', 'out'):
        a.add_argument('--' + k, required=True)
    ARGS = a.parse_args()
    ARGS.images = pathlib.Path(ARGS.images)
    B.ARGS = ARGS
    out = pathlib.Path(ARGS.out)
    why = B.rig_missing()
    if why:
        say('SKIP the rig: %s' % ', '.join(why))
        return 3
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    os.chmod(out, 0o711)
    work = out / 'work'
    work.mkdir()
    missing = (ARGS.images / 'missing.txt').read_text().strip()
    verdict('U0', ['the tree has no %s' % missing] if missing else [], 'every program, unit and hook is in the tree')
    client = B.Client(out)
    B.make_shadow(work)
    vol = work / 'log.img'
    B.run(['mke2fs', '-q', '-t', 'ext3', '-L', 'services-log', '-E', 'root_owner=0:0', vol, '32M'],
          env=dict(PATH='/usr/sbin:/sbin:/usr/bin:/bin', E2FSPROGS_FAKE_TIME='1700000000'))
    net = B.Net(out)
    try:
        boots(out, work, client, vol)
    finally:
        net.close()
        for f in list(work.glob('*.iso')) + list(work.glob('*.cpio')):
            f.unlink()
    for row in ROWS:
        if row not in SEEN:
            verdict(row, ['its boot did not get to it'], '')
    say('mpx6-services units %s %s: %s' % (ARGS.tier, ARGS.leg, 'FAIL ' + ' '.join(FAILS) if FAILS else 'PASS'))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
