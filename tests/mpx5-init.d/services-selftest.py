#!/usr/bin/env python3
"""tests/mpx5-init.d/services-selftest.py — the service rows (I30-I44, services.py) against a simulated machine,
no QEMU: what each case's boot would write, and what its shell would answer to the commands the rows type.

Six shapes of the machine:
  trunk  init reads no choice and runs every hook: red at every row that wants alpha or a line of init's;
  head   init as it should be: every row green;
  plant  init never starts alpha again: I31 red, and I42 and I43, which wait for it;
  stuck  init as it should be, but alpha does not end at SIGTERM: I35 alone red;
  waits  init as it should be, but it does nothing else while it hangs up a session or pauses: I42, I43 and
         I44 alone red;
  blind  init as it should be, but /proc lists no process: every row that asks who runs is red, the ones that want
         no alpha too.
And the driver's `quit` against a stand-in for QEMU's monitor (monitor.py).
Only SERVICES-SELFTEST lines are printed: a simulated shape's FAIL at column 0 would read as a red row of the
suite. Exit 0 when every shape reads as written here, 1 otherwise.
"""
import contextlib
import importlib.util
import io
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


rows, services = load('rows'), load('services')
services.R = rows
services.QUIET = services.HOLD = services.AGAIN = 0
ALPHA = 9
BUILTIN = 'echo exit if then else fi for do done while read kill'.split()


def stat(pid, name, ppid, pgid, sid, start):
    return '%d (%s) S %d %d %d 0 -1 0 0 0 0 0 1 1 0 0 20 0 1 0 %d 0 0\n' % (pid, name, ppid, pgid, sid, start)


class Machine:
    def __init__(self, shape, case):
        self.shape = shape
        _, cmdline, self.kind, choice = case[:4]
        self.cmdline_text = cmdline
        self.seen, self.cursor, self.up = b'', 0, True
        self.pid, self.start = 0, 900
        self.replaced, self.state = [], None
        self.boot(cmdline.split(), choice)

    def out(self, text):
        self.seen += text.encode()

    # init, as each shape has it
    def boot(self, words, choice):
        if 'pax.maintenance=pxg' in words:
            self.out('Recovery blocked: missing or unsafe rescue program\nPackage rescue> ')
            return
        mode = 'hooks'
        if self.shape != 'trunk':
            named = [w[len('pax.services='):] for w in words if w.startswith('pax.services=')]
            if named:
                mode = named[0]
                if mode not in ('alpha', 'hooks'):
                    self.out('init: pax.services=%s is neither alpha nor hooks; the hooks run\n' % mode)
            elif choice is not None:
                mode = choice.strip()
                if mode not in ('alpha', 'hooks'):
                    self.out('init: /etc/pax-services says neither alpha nor hooks; the hooks run\n')
        units = self.kind in ('later', 'exits1', 'exits2')
        kept = False
        if mode == 'alpha':
            if self.kind == 'late':
                pass
            elif self.kind == 'none':
                self.out("init: there is no /bin/alpha; the boot's hooks run\n")
            elif self.kind == 'plain':
                self.out("init: /bin/alpha not started (denied); the boot's hooks run\n")
            elif units and self.kind != 'later':
                self.out("init: /bin/alpha ended with status %s at its start; the boot's hooks run\n" % self.kind[-1])
            else:
                kept = True
        if units and not kept:
            self.replaced = ['local', 'shipped']
        self.out('svc: started\n')
        if self.kind == 'later' and kept:
            self.state = 'clean'
            self.out('init: /bin/alpha ended (exit 0); again in 1 s\n')
            if self.shape != 'plant':
                self.out('init: /bin/alpha ended (exit 2); again in 2 s\n')
                self.alpha(ALPHA)
        elif kept:
            self.alpha(ALPHA)
        self.out('pax login: ')
        self.at = 'name'
        if self.pid:
            self.out('alpha: @4 stage early reached\n')  # the log writes after the prompt, as it may on the wire

    def alpha(self, pid):
        self.pid = pid
        self.out('alpha: manager 0.1.0 pid %d root /\n' % pid)

    # the console, as rows.Console has it
    def text(self, tail=600):
        return self.seen.decode()[-tail:]

    def running(self):
        return self.up

    def pump(self, wait=0.1):
        pass

    def wait(self, pattern, timeout=120):
        m = re.compile(pattern.encode() if isinstance(pattern, str) else pattern, re.M).search(self.seen, self.cursor)
        if m:
            self.cursor = m.end()
        return m

    def type(self, line):
        if self.at == 'shell':
            self.known(line)
        if self.at == 'name':
            self.out(line + '\n' + ('Password: ' if line else 'pax login: '))
            self.at = 'password' if line else 'name'
        elif self.at == 'password':
            assert line == rows.PASSWORDS['root']
            self.out('\n$ ')
            self.at = 'shell'
        elif line == ': > /run/refuse; while [ ! -f /run/late.ran ]; do sleep 1; done; exit':
            self.replaced = ['local', 'shipped']
            self.out(line + "\ninit: /bin/alpha ended with status 1 at its start; the boot's hooks run\n")
            if self.shape in ('waits', 'trunk'):
                self.out('init: /etc/pax-boot.d/shipped still runs after 10 s; left running\n')
            self.out('pax login: ')
            self.at = 'name'
        elif 'waits ' in line:
            hangup = line.startswith('waits stay & ')
            assert line == '%swaits %s /run/waits %d; exit' % ('waits stay & ' if hangup else '', 'hangup' if hangup else 'pause', self.pid)
            late = self.shape in ('waits', 'plant')
            if hangup:
                self.out('init: the session of pid 7: SIGKILL to 1 of 1 still there 2000 ms after its SIGHUP\n')
                self.waits = '0 leader 7\n1 killed-alpha 9\n%s%d orphans 30 unreaped 0 longest 25\nover\n' % (
                    '2015 stay-gone 20\n2040 login 41\n2045 alpha 40\n' if late else '1020 alpha 40\n2015 stay-gone 20\n2040 login 41\n', 2600)
            else:
                self.out('init: /bin/login ended within 2 s of its start; again in 2 s\n')
                self.waits = ('0 leader 7\n30 login 30\n31 killed-login 30\n1090 login 31\n1091 killed-login 31\n1091 killed-alpha 9\n'
                              '%s3600 orphans 36 unreaped 0 longest 55\nover\n' % (
                                  '3110 login 32\n3115 alpha 40\n' if late else '2110 alpha 40\n3110 login 32\n'))
            self.out('pax login: ')
            self.at = 'name'
        elif line == 'reboot -h':
            self.out(line + '\n')
            if self.pid:
                self.out('alpha: @90 stopping every unit (TERM)\n')
                if self.shape != 'stuck':
                    self.out('alpha: @91 exit 0\n')
            left = 'alpha pid 9, sh pid 10' if self.shape == 'stuck' else 'sh pid 10'
            self.out('PAX: SIGKILL at the end: %s (the 2000 ms grace ran in 1992 ms)\n' % left)
            self.out('PAX: the end: SIGTERM to 5 processes, 4 ended within 20 ms; SIGKILL to 1 after the 2000 ms grace\nhalt\n')
        else:
            raise AssertionError('typed %r' % line)

    def known(self, line):
        for w in re.findall(r'(?:^|[;&|] *|do |then )([a-z][a-z-]*)(?= |$)', line):
            assert w in BUILTIN or w in services.NEEDS, 'these boots have no %s' % w

    def command(self, line, n, timeout=120):
        self.known(line)
        if line == 'cat /proc/cmdline':
            return self.cmdline_text + '\n'
        if line.startswith('for d in /proc/'):
            if self.shape == 'blind':
                return 'LISTED\n'
            return '1 (init\n5 (sleep\n7 (sh\n' + ('%d (alpha\n' % self.pid if self.pid else '') + 'LISTED\n'
        if line == 'cat /var/log/init-hook.calls':
            return 'hook\n'
        if line.startswith('if [ -f /var/log/replaced.calls ]'):
            return ''.join(r + '\n' for r in self.replaced)
        if line == ': > /run/go':
            self.out('late: over\n')
            return ''
        if line == 'cat /run/waits':
            return self.waits
        if line == 'cat /run/alpha-state':
            return self.state + '\n' if self.state else 'cat: /run/alpha-state: No such file or directory\n'
        if line == "tr '\\0' ' ' < /proc/1/cmdline; echo":
            return '/bin/init \n'
        if line == 'alpha list --format=1; echo RC=$?':
            return '{"v":1,"ok":true,"units":[]}\nRC=0\n'
        if line.startswith('ls -l /proc/%d/fd/0 ' % self.pid):
            return ''.join('l-wx------ 1 root root 64 Dec 25 00:00 /proc/%d/fd/%d -> /dev/%s\n' % (self.pid, fd, dev)
                           for fd, dev in ((0, 'null'), (1, 'kmsg'), (2, 'kmsg')))
        if line == 'cat /proc/%d/stat' % self.pid:
            return stat(self.pid, 'alpha', 1, self.pid, 1, self.start)
        if line == 'cat /proc/self/stat; kill -9 %d; echo RC=$?' % self.pid:
            old, self.pid = self.pid, 0
            self.out('init: /bin/alpha ended (killed by signal 9); again in 1 s\n')
            if self.shape != 'plant':
                self.start = 2105
                self.alpha(old + 30)
            # as a machine with four processors printed it
            return (stat(30, 'cat', 7, 30, 7, 2000) + 'user: alpha pid %d killed: SIGKILL after 37 runs\n' % old
                    + 'RC=0\ninit: /bin/alpha ended (killed by signal 9); again in 1 s\n')
        raise AssertionError('command %r' % line)


class A:
    tier, leg = 'sim', 'sim'


def take(shape):
    rows.ARGS = A()
    rows.FAILS.clear()
    rows.PASSWORDS.update(root='r-pw')
    # `after` waits for what a boot writes; a simulated boot has written all it will.
    services.after = lambda con, start, pattern, timeout: re.compile(pattern, re.M).search(con.seen, start)
    book = services.Book()
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        for case in services.cases():
            services.judge(Machine(shape, case), case, book)
        book.close()
    lines = [l for l in said.getvalue().splitlines() if ' timeline: ' not in l]
    return set(rows.FAILS), len(lines), lines


ALL = set(services.PARTS)
WANT = {
    'trunk': {'I30', 'I31', 'I32', 'I33', 'I35', 'I36', 'I37', 'I38', 'I40', 'I42', 'I43', 'I44'},
    'head': set(),
    'plant': {'I31', 'I42', 'I43'},
    'waits': {'I42', 'I43', 'I44'},
    'stuck': {'I35'},
    'blind': ALL - {'I37', 'I38', 'I39', 'I44'},
}
bad = 0
for shape, want in WANT.items():
    got, count, lines = take(shape)
    held = got == want and count == len(ALL)
    bad += not held
    print('%s SERVICES-SELFTEST %s: %d lines, red %s (want %s)' % ('PASS' if held else 'FAIL', shape, count,
          ' '.join(sorted(got)) or 'none', ' '.join(sorted(want)) or 'none'), flush=True)
    if not held or '-v' in sys.argv[1:]:
        for line in lines:
            print('  | ' + line)
with tempfile.TemporaryDirectory() as scratch:
    wrong = load('monitor').quits(rows.Console, pathlib.Path(scratch))
print('%s SERVICES-SELFTEST the driver ends QEMU%s' % ('FAIL' if wrong else 'PASS', ': ' + wrong if wrong else ''), flush=True)
print('services-selftest: %d of %d shapes as written' % (len(WANT) - bad, len(WANT)))
sys.exit(1 if bad or wrong else 0)
