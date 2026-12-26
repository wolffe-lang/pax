#!/usr/bin/env python3
"""tests/mpx6-services.d/units-selftest.py: units.py's rows against a simulated guest; no QEMU, no network.

Nine shapes of the guest:
  units   the units as they should be: every row green;
  none    no unit ships: alpha runs nothing and init runs the hooks: every row red but S12;
  group   burrowd's unit without `stop_scope = "main"`: a restart ends the open session: S6 alone red;
  five    the units with alpha's default burst of 5: S3 alone red;
  late    the units as they should be, but at the shutdown alpha sees logd end at the kernel's SIGTERM before it ends
          itself, as it does on one processor: every row green;
  stops, signals, starts   at the shutdown alpha stops logd, signals it, or starts it again: S5 alone red;
  sixteen  a machine with sixteen epoll objects, as before pax#1092: the program gets 9, burrowd its own: S10 alone red.
  starved  burrowd's first two starts after the kill fail: S10 alone red.
  over     the epoll objects are given back before burrowd answers: S10 alone red.
And the readings alone, on listings, replies and logs that must be refused, and on a boot whose host key line comes
before the login prompt, after it on its own line, not at all, or names another key than ssh is shown.
And the driver's `quit` (tests/mpx5-burrowd.d/rows.py) against a stand-in for QEMU's monitor.
Only UNITS-SELFTEST lines are printed: a simulated FAIL at column 0 would read as a red row of the suite.
Exit 0 when every shape reads as written here, 1 otherwise.
"""
import contextlib
import importlib.util
import io
import json
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('units', HERE / 'units.py')
U = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(U)
U.ENDS_FOR = 0
U.B.PASSWORDS.update(root='r', pax='p')
CLOCK = [0.0]


class FakeTime:
    """time, each reading a tenth of a second later."""
    @staticmethod
    def monotonic():
        CLOCK[0] += 0.1
        return CLOCK[0]


U.time = FakeTime


# What alpha says of logd between the shutdown's begin and its own end, by the guest's shape.
AT_THE_END = {
    'late': 'alpha: @9 > main-ended logd exit 0\nalpha: @9 logd: running -> backoff (exited 0; next start @1009)\n',
    'stops': 'alpha: @9 logd: running -> stopping\n',
    'signals': 'alpha: @9 logd: do signal group TERM\n',
    'starts': 'alpha: @9 logd: running -> backoff (exited 0; next start @1009)\nalpha: @1009 logd: backoff -> starting\n',
}


class Process:
    def poll(self):
        return None


class Con:
    def __init__(self, seen):
        self.seen, self.cursor, self.q = seen, 0, Process()

    def pump(self, _wait=0.1):
        pass

    def text(self):
        return self.seen.decode()

    def type(self, line, secret=False):
        self.seen += b'\r\nlogin: ' if not line else b'\r\nPassword: ' if not secret else b'\r\n$ '

    def wait(self, pattern, _timeout=0):
        m = re.compile(pattern.encode(), re.M).search(self.seen, self.cursor)
        if m:
            self.cursor = m.end()
        return m


class Session:
    """An ssh session left open: `one`, and `two` unless something ended it."""
    def __init__(self, guest):
        self.guest, self.returncode, self.stdout = guest, None, io.BytesIO(b'one\n')

    def poll(self):
        if self.guest.cut:
            self.returncode = 255
        return self.returncode

    def communicate(self, timeout=None):
        if self.poll() is None:
            self.returncode = 0
        return (b'two\n' if self.returncode == 0 else b''), b''

    def kill(self):
        self.returncode = -9

    def wait(self):
        pass


class Guest(U.Guest):
    def __init__(self, shape, boot):
        self.shape, self.boot, self.key, self.cut = shape, boot, '256 SHA256:x', False
        self.next, self.t, self.alpha_pid = 40, 100, 4
        self.has = shape != 'none' and boot != 'hooks'
        self.pids = {'burrowd': 20, 'logd': 21}
        self.kern = "w == boot 1 started w\nw == end of boot 1 started w: SIGTERM from the kernel's end; 3 records\n"
        self.kern += 'w == boot 2 started w\n'
        self.failed = None
        self.con = Con(b'')
        self.client = self
        s = '' if boot == 'hooks' else 'alpha: manager 0.1.0 pid 4 root /\n'
        if not self.has:
            s += 'burrowd: started; its log is /x\nlogd: started; the kernel\'s log is /x\n'
        elif boot == 'ends':
            for name, cause in (('burrowd', 'exited 0'), ('logd', 'exited 1')):
                for n in range(4 if shape == 'five' else 7):
                    s += 'alpha: @%d %s: running -> backoff (%s; next start @%d)\n' % (n, name, cause, n + 1000 * 2 ** n)
                if shape == 'five':
                    s += 'alpha: @9 %s: running -> failed (burst: 5 starts within 1min)\n' % name
        elif boot == 'no-key':
            s += 'burrowd: no host key could be made at /x; not started\n'
            s += 'alpha: @9 burrowd: waiting -> inactive (needs burrowd-key, which failed)\n'
        else:
            for name in self.pids:
                self.kern += 'w [ 1.000000] daemon.info #7 alpha: @9 %s: starting -> running\n' % name
        self.out(s + 'login: ')

    def out(self, text):
        self.con.seen += text.encode()

    def rest(self, seconds):
        pass

    def start(self, name):
        self.next += 1
        self.pids[name] = self.next

    def listing(self):
        alpha = [] if self.boot == 'hooks' else [(self.alpha_pid, 'alpha', 1, self.alpha_pid)]
        parent = self.alpha_pid if self.failed is None else 1
        rows = [(1, 'init', 0, 1)] + alpha + [(p, n, parent, p) for n, p in self.pids.items()]
        return ''.join('%d (%s) S %d %d 1 0 -1\n' % r for r in rows) + 'LISTED\n'

    def objects(self):
        out = [] if not self.has else [dict(name='burrowd-key', state='done', cause='', main_pid=0)]
        for n, p in self.pids.items() if self.has else ():
            out.append(dict(name=n, state='failed' if self.failed else 'running', cause=self.failed or '', main_pid=p))
        return out

    def ssh(self, cmd, timeout=60, data=None):
        root = data is not None
        if root:
            cmd = re.search(r"sh -c '(.*)'$", cmd).group(1)
        if cmd == 'id -u':
            return 0, b'1000\n', b''
        if cmd == 'alpha list --format=1':
            return 0, json.dumps(dict(v=1, ok=True, units=self.objects())).encode() + b'\n', b''
        if cmd == 'alpha status':
            return 0, ''.join('%s: %s, pid 1\n' % (u['name'], u['state']) for u in self.objects()).encode(), b''
        if cmd.startswith('for d in'):
            return 0, self.listing().encode(), b''
        if cmd == 'cat /run/pax-boot.calls':
            return 0, b'ran\n', b''
        if cmd.startswith('cat /var/log/kern.log'):
            return 0, self.kern.encode(), b''
        if cmd == 'cat /run/epollhold.txt':
            held = b'held 9 errno 23 kill 0\n' if self.shape == 'sixteen' else b'held 512 errno 0 kill 0\n'
            return 0, held + b'over\n' * (self.shape == 'over'), b''
        m = re.fullmatch(r'alpha restart (\w+)', cmd)
        if m and not self.has:
            return 1, b'', b'alpha: unknown-unit: no unit\n'
        if m and not root:
            return 1, b'', b'alpha: denied: only uid 0 may restart a unit\n'
        if m:
            self.start(m.group(1))
            self.cut = self.shape == 'group' and m.group(1) == 'burrowd'
            return 0, b'', b''
        m = re.fullmatch(r'kill -(\d+) (\d+)', cmd)
        if m and int(m.group(2)) == self.alpha_pid:
            self.alpha_pid = 30
            self.out('init: /bin/alpha ended (killed by signal 9); again in 1 s\nalpha: manager 0.1.0 pid 30 root /\n')
            self.failed = 'refused: its process group 20 from an earlier manager still has members'
            return 0, b'', b''
        if m:
            self.out('alpha: @%d burrowd: running -> backoff (%s; next start @%d)\n'
                     % (self.t, 'killed by signal KILL' if m.group(1) == '9' else 'exited 0', self.t + 1000))
            self.start('burrowd')
            return 0, b'', b''
        if cmd.startswith('/root/rows/epollhold 10 '):
            for n, cause in enumerate(['killed by signal KILL'] + ['exited 1'] * 2 * (self.shape == 'starved')):
                self.out('alpha: @%d burrowd: running -> backoff (%s; next start @%d)\n' % (self.t, cause, self.t + 1000 * 2 ** n))
            self.start('burrowd')
            return 0, b'', b''
        if cmd == '/bin/poweroff':
            if self.has:
                self.out('alpha: @9 burrowd: running -> stopping\n')
            self.out(AT_THE_END.get(self.shape, ''))
            self.out('alpha: @9 exit 0\nPAX: the end: 9 ended\nhalt\n')
            return 255, b'', b''
        raise AssertionError('the simulated guest has no answer to %r' % cmd)

    def ssh_start(self, _where, _args):
        self.cut = False
        return Session(self)


def reds(shape):
    U.FAILS.clear()
    U.SEEN.clear()
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        g = Guest(shape, 'alpha')
        for row, check in (('S1', U.s1), ('S8', U.s8), ('S9', U.s9), ('S4', U.s4), ('S6', U.s6), ('S2', U.s2),
                           ('S10', U.s10)):
            U.judge(row, check, g, [])
        ended = U.s5_end(g)
        g = Guest(shape, 'again')
        U.judge('S5', U.s5, g, ended)
        U.judge('S7', U.s7, g)
        for boot, row, check in (('ends', 'S3', U.s3), ('no-key', 'S11', U.s11), ('hooks', 'S12', U.s12)):
            U.judge(row, check, Guest(shape, boot), [])
    return sorted(U.FAILS, key=lambda r: int(r[1:])), said.getvalue()


def came_up(serial, shown):
    """What Guest.up says of a boot that wrote `serial`, with ssh shown the key whose fingerprint is `shown`."""
    g = Guest('units', 'alpha')
    g.con = Con(serial.encode())
    g.con.silent = lambda: ''

    class Answer:
        stdout = ('256 %s x (ED25519)\n' % shown).encode()

    with tempfile.TemporaryDirectory() as scratch:
        g.dir = pathlib.Path(scratch)
        g.kh = g.dir / 'known_hosts'

        def ssh(argv, **_):
            (g.dir / 'seen_hosts').write_text('192.168.89.20 ssh-ed25519 AAAA\n')
        keep = U.subprocess.run, U.B.run
        try:
            U.subprocess.run, U.B.run = ssh, lambda argv, **_: Answer
            return U.Guest.up(g)
        finally:
            U.subprocess.run, U.B.run = keep


def refused(name, f, *args):
    try:
        got = f(*args)
    except (ValueError, KeyError):
        return []
    return ['%s was read as %r' % (name, got)]


def main():
    bad = []
    everything = ['S%d' % n for n in range(1, 12)]
    for shape, want in (('units', []), ('none', everything), ('group', ['S6']), ('five', ['S3']),
                        ('late', []), ('stops', ['S5']), ('signals', ['S5']), ('starts', ['S5']), ('sixteen', ['S10']),
                        ('starved', ['S10']), ('over', ['S10'])):
        got, said = reds(shape)
        print('UNITS-SELFTEST %s %s: red %s' % ('PASS' if got == want else 'FAIL', shape, ' '.join(got) or 'none'))
        if got != want:
            bad.append(shape)
            print(''.join('UNITS-SELFTEST   %s\n' % l for l in said.splitlines()), end='')
    why = refused('an empty reply', U.units_of, b'')
    why += refused('a refusal', U.units_of, b'{"v":1,"ok":false,"error":"denied","text":"x"}\n')
    why += refused('a listing cut short', U.processes, b'1 (init) S 0 1 1\n')
    why += refused('a listing with no init', U.processes, b'2 (alpha) S 1 2 1\nLISTED\n')
    why += refused('a kern.log of one boot', U.last_end, 'w == boot 1 started w\n')
    if U.processes(b'1 (init) S 0 1 1\n7 (a) b) S 1 7 1\nLISTED\n')[1] != (7, 'a) b', 1, 7):
        why.append('a name with a parenthesis is misread')
    if U.last_end('w == boot 1 x\nw == logd stopped by SIGTERM from pid 7; x\nw == boot 2 x\n').split(' == ')[1][:12] != 'logd stopped':
        why.append('logd\'s last line is misread')
    key, other = 'SHA256:' + 'a' * 43, 'SHA256:' + 'b' * 43
    line = 'burrowd: host key 256 %s (made at this boot)\n' % key
    for name, serial, shown, good in (('key then prompt', line + 'pax login: ', key, True), ('prompt then key', 'pax login: ' + line, key, True),
                                      ('no key', 'pax login: ', key, False), ('no prompt', line, key, False),
                                      ('another key', line + 'pax login: ', other, False),
                                      ('an old key', line.replace(' (made at this boot)', ' ') + 'pax login: ', key, False)):
        got = came_up(serial, shown)
        if bool(got) == good:
            why.append('a boot with %s reads as %r' % (name, got))
    print('UNITS-SELFTEST %s the readings%s' % ('FAIL' if why else 'PASS', ': ' + '; '.join(why) if why else ''))
    spec = importlib.util.spec_from_file_location('monitor', HERE.parent / 'mpx5-init.d/monitor.py')
    monitor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(monitor)
    U.B.tap_released = lambda timeout=30: []
    with tempfile.TemporaryDirectory() as scratch:
        wrong = monitor.quits(U.B.Console, pathlib.Path(scratch))
    print('UNITS-SELFTEST %s the driver ends QEMU%s' % ('FAIL' if wrong else 'PASS', ': ' + wrong if wrong else ''))
    return 1 if bad or why or wrong else 0


if __name__ == '__main__':
    sys.exit(main())
