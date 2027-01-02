"""tests/mpx5-init.d/second.py: a login on a text terminal's first use, keys pressed and text read off the screen.

rows.py runs these (`--rows second`, or with every other row). Root stays logged in on terminal 1 and is spoken to
through COM1, which is terminal 1's alone; everything on another terminal is typed at the keyboard and read from a
picture of the screen.

  login-second  Ctrl+Alt+F2, a name and a password give a shell on /dev/tty2: a session of its own, pid 1 its parent, the
                terminal its account's, 0600; terminal 1's shell is the same one.
  login-two     another account on terminal 3 can neither read nor write the first one's terminal, nor signal its shell.
  login-secret  half a password on terminal 4, away and back, the other half: it logs in, and no picture shows either.
  login-out     a logout on the terminal shown gives a new prompt there; on a hidden one nothing is started, and the key
                brings a prompt again. Terminal 1's shell is the same one throughout.
  login-quiet   ten idle seconds: pid 1 and its children start no process and use no processor time.
  login-message a warning in the kernel's log is on COM1 and changes neither terminal 1's shell nor a prompt elsewhere.
  login-leftover a job that ignores SIGHUP holds terminal 2's end for its 2 s and is then ended; a logout on terminal 1 in
                that time has its prompt before. What pid 1 says of terminal 2 is in the log, not over terminal 1.
  login-broken  a login killed on terminal 3 and then three times as it starts: pauses of 1, 2 and 4 s, and in the last a logout on
                terminal 1 has its prompt at once. What pid 1 says of it is in the log, not over terminal 1.
  login-watcher the child that waits for a switch is killed: there is another, and a terminal nobody has used gets a login.
  login-jobs    Ctrl+C, Ctrl+Z and `fg` on terminal 5.
  login-records `last` names the sessions of terminals 2 and 5, the one over and the other not.
  login-idle    a prompt left alone on a hidden terminal is gone after login's minute.
  login-many    50 logins and logouts over five terminals: the processes are the same at the end, pid 1 is as large, and
                the memory free is within what one login more costs.
  login-desktop from terminal 2 the display, the keys and the pointer are refused, EACCES, and the terminal stays as it
                was; the same account at terminal 1 has all three.
  login-cost    what it takes: at most 32 pages for the sleeping watcher; the pages of a terminal with a prompt and with a shell, all back at
                the end; one process a switch; and the time from the key to the prompt, ten times. The figures are printed.
  login-cut     the power is cut with an account on terminal 2, `/` on a disk: after the next boot `last` says it crashed
                then, and no session is still there.
  login-off     `pax.vts=1`: the key does nothing, and there is one login.
  login-old     the same, asked of a kernel or a pid 1 from before this (--rows second-old, not with every other row).

PAX_SECOND_BOOTS names the boots to run (`second second-cut`); empty, every one.
`second.py --selftest` plays the rows against a model of a machine that serves the terminals and one that does not.
"""
import os
import re
import runpy
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
R = None  # rows.py's own module
SEAT = runpy.run_path(str(Path(__file__).with_name('seat.py')))
SCREEN = runpy.run_path(str(ROOT / 'tests/mpx3-conspeed.d/screen-run.py'))
ROWS = ('login-quiet', 'login-second', 'login-two', 'login-secret', 'login-out', 'login-message', 'login-leftover', 'login-broken', 'login-watcher', 'login-jobs', 'login-records',
        'login-idle', 'login-many', 'login-desktop', 'login-cost', 'login-cut', 'login-off')
SHIFTED = dict(zip('>&$"|:_(){}?*~!', ('dot', '7', '4', 'apostrophe', 'backslash', 'semicolon', 'minus', '9', '0',
                                     'bracket_left', 'bracket_right', 'slash', '8', 'grave_accent', '1')))
PLAIN = {' ': 'spc', '/': 'slash', '-': 'minus', '.': 'dot', ';': 'semicolon', '=': 'equal', ',': 'comma'}
TTY = 4 << 8  # /proc/PID/stat's terminal number: major 4, the minor the terminal's
WAIT = 30


def codes(text):
    out = []
    for ch in text:
        if ch in SHIFTED:
            out.append(['shift', SHIFTED[ch]])
        elif ch.isupper():
            out.append(['shift', ch.lower()])
        else:
            out.append([PLAIN.get(ch, ch)])
    return out


class Guest:
    """One boot: COM1, the keyboard and the screen."""

    def __init__(self, con):
        self.con, self.mon, self.n, self.shots = con, SEAT['Monitor'](con), 500, 0
        self.glyphs = SCREEN['load_font'](ROOT / 'font/spleen-8x16.bdf')
        self.seen = ''

    def key(self, n):
        self.mon.keys([['ctrl', 'alt', 'f%d' % n]])

    def type(self, text, enter=True):
        self.mon.keys(codes(text) + ([['ret']] if enter else []))

    def text(self):
        path = (self.con.out / 'second.ppm').resolve()
        self.mon.call('screendump', filename=str(path))
        self.shots += 1
        text = SCREEN['screen_text'](path, self.glyphs)
        self.seen += text
        return text

    def see(self, pattern, seconds=WAIT):
        """The screen's text once `pattern` is in it, or None."""
        end = time.monotonic() + seconds
        while True:
            self.con.pump(0)
            text = self.text()
            if re.search(pattern, text, re.M):
                return text
            if time.monotonic() >= end or not self.con.running():
                return None
            time.sleep(.2)

    def root(self, line):
        assert not line.rstrip().endswith('&'), 'a `;` follows it'
        self.n += 1
        got = self.con.command(line, self.n)
        if got is None:
            raise ValueError('root\'s shell on terminal 1 did not answer %r: %r' % (line, self.con.text(300)))
        return got

    def leave(self, line):
        """A last line for the shell on terminal 1."""
        self.con.type(line)
        self.mark = len(self.con.seen)

    def console_prompt(self, seconds=WAIT):
        self.con.cursor = self.mark
        return self.con.wait(r'login: $', seconds)

    def console_login(self):
        before = len(R.FAILS)
        good = R.login(self.con, 'root', 'login', prompted=True)
        del R.FAILS[before:]
        return good

    def logged(self, pattern):
        self.con.pump(0)
        return re.search(pattern.encode(), self.con.seen, re.M)

    def sleep(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.con.pump(.1)


def processes(g):
    """{pid: (name, state, parent, session, terminal)}, as root reads them."""
    text = g.root('for d in /proc/[0-9]*; do if read l < "$d/stat"; then echo "$l"; fi; done 2> /dev/null; echo LISTED')
    lines = text.splitlines()
    if not lines or lines[-1] != 'LISTED':
        raise ValueError('no whole listing of /proc: %r' % text[-200:])
    out = {}
    for line in lines[:-1]:
        m = re.match(r'(\d+) \((.*)\) (\S) (\d+) \d+ (\d+) (-?\d+) ', line)
        if not m:
            raise ValueError('not a process: %r' % line)
        out[int(m[1])] = (m[2], m[3], int(m[4]), int(m[5]), int(m[6]))
    if out.get(1, ('',))[0] != 'init':
        raise ValueError('the listing has no init: %r' % text[:200])
    return out


def on(g, n):
    """The processes whose terminal is n."""
    return {p: v for p, v in processes(g).items() if v[4] == TTY + n and v[1] != 'Z'}


def leader(g, n):
    found = [p for p, v in on(g, n).items() if v[3] == p]
    return found[0] if len(found) == 1 else None


def prompt(g, n):
    g.key(n)
    if not g.see(r'login:$'):
        raise ValueError('terminal %d shows no login prompt: %r' % (n, g.text()[-200:]))


def login(g, who, halves=None):
    """A name and a password at the prompt on the screen; `halves` is played between the password's two halves."""
    word = R.PASSWORDS[who]
    g.type(who)
    if not g.see(r'login: %s\nPassword:$' % who):
        raise ValueError('no password prompt: %r' % g.text()[-200:])
    half = len(word) // 2
    g.type(word[:half], enter=False)
    if halves:
        halves()
    g.type(word[half:])
    if not g.see(r'\$$', 60):
        raise ValueError('%s did not log in: %r' % (who, g.text()[-200:]))


def spent(g):
    """The ticks pid 1 and its children but the login shell have used, and the number a new process gets."""
    out = g.root('for p in /proc/[0-9]*; do if read l < "$p/stat"; then echo "$l"; fi; done 2> /dev/null; echo LISTED; sh -c "echo \\$\\$"').split('\n')
    at = out.index('LISTED')
    ticks = {}
    for line in out[:at]:
        f = line[line.rindex(')') + 2:].split(' ')
        pid = int(line.split(' ', 1)[0])
        if pid == 1 or f[1] == '1' and f[3] == '1':
            ticks[pid] = int(f[11]) + int(f[12])
    return ticks, int(out[at + 1])


def quiet(g, state):
    was, pid = spent(g)
    g.sleep(10)
    now, next_ = spent(g)
    why = []
    if next_ - pid > 3:
        why.append('%d processes were started in ten idle seconds' % (next_ - pid - 1))
    if sorted(was) != sorted(now):
        why.append('pid 1\'s children were %r and are %r' % (sorted(was), sorted(now)))
    used = sum(now.values()) - sum(was.values())
    if used > 1:
        why.append('pid 1 and its children used %d ticks' % used)
    return why, 'pid 1 and %d children: no process started, %d ticks' % (len(now) - 1, used)


def first(g, state):
    prompt(g, 2)
    login(g, 'pax')
    g.type('tty')
    why = []
    if not g.see(r'^/dev/tty2$'):
        why.append('`tty` did not say /dev/tty2: %r' % g.text()[-200:])
    pid = leader(g, 2)
    if pid is None:
        raise ValueError('terminal 2 has no one session: %r' % on(g, 2))
    name, _, parent, session, _ = processes(g)[pid]
    if parent != 1 or name == 'login':
        why.append('its leader is %s, parent %d' % (name, parent))
    at = g.root('stat -c "%u %a" /dev/tty2')
    if at != '1000 600\n':
        why.append('/dev/tty2 is %r, not 1000 600' % at)
    if g.root('echo $$') != state['shell']:
        why.append('terminal 1 has another shell')
    state['pax'] = pid
    return why, 'a shell on /dev/tty2, pid %d, its own session, the terminal the account\'s' % pid


def two(g, state):
    prompt(g, 3)
    login(g, 'bob')
    why = []
    for what, line in (('read', 'cat /dev/tty2'), ('write', 'echo no > /dev/tty2'), ('signal', 'kill -9 %d' % state['pax'])):
        g.type('%s; echo %s=$?' % (line, what))
        text = g.see(r'^%s=\d+$' % what)
        if not text or re.search(r'^%s=0$' % what, text, re.M):
            why.append('%s: %r' % (what, (text or g.text())[-160:]))
    if leader(g, 2) != state['pax']:
        why.append('terminal 2\'s shell is gone')
    return why, 'bob on terminal 3 was refused to read, write and signal'


def secret(g, state):
    prompt(g, 4)

    def away():
        g.key(1)
        g.sleep(1)
        g.key(4)
        if not g.see(r'Password:$'):
            raise ValueError('the password prompt was not there after coming back')
    login(g, 'pax', away)
    word = R.PASSWORDS['pax']
    why = ['a picture shows half the password'] if word[:len(word) // 2] in g.seen or word[len(word) // 2:] in g.seen else []
    return why, 'half typed, away and back, the other half: logged in; %d pictures show neither' % g.shots


def out(g, state):
    prompt(g, 5)
    login(g, 'pax')
    was = leader(g, 5)
    g.type('exit')
    why = []
    if not g.see(r'^\S+ login:$') or leader(g, 5) in (None, was):
        why.append('no new prompt on the terminal shown')
    login(g, 'pax')
    g.type('sleep 3; exit')
    g.key(1)
    g.sleep(8)
    left = on(g, 5)
    if left:
        why.append('a hidden terminal whose session ended has %r' % left)
    prompt(g, 5)
    if g.root('echo $$') != state['shell']:
        why.append('terminal 1 has another shell')
    return why, 'a prompt at once where shown, no process where hidden, and a prompt again at the key'


def again(g, state):
    """Terminal 1's logout is under way: its prompt, and root logged in there again."""
    if not g.console_login():
        raise ValueError('root did not log in on terminal 1 again')
    state['shell'] = g.root('echo $$')


def message(g, state):
    why = []
    for n in (1, 2):
        if n == 2:
            prompt(g, 2)
        g.root('(sleep 3; echo "<4>a warning $((40 + %d))" > /dev/kmsg) & true' % n)
        g.sleep(1)
        before = g.text()
        g.sleep(4)
        if not g.logged(r'a warning %d$' % (40 + n)):
            why.append('the warning is not on COM1')
        if g.text() != before:
            why.append('terminal %d is changed by it' % n)
    g.key(1)
    return why, 'on COM1 twice, over neither a shell nor a prompt'


SAID = r'init: the session of pid \d+: SIGKILL to 1 of 1 still there'


def leftover(g, state):
    prompt(g, 2)
    login(g, 'pax')
    pid = leader(g, 2)
    g.leave('while kill -0 %d 2> /dev/null; do :; done; exit' % pid)
    g.type('waits stay & exit')
    if not g.console_prompt():
        raise ValueError('no prompt on terminal 1')
    why = ['terminal 1\'s logout waited for terminal 2\'s job'] if g.logged(SAID) else []
    g.sleep(4)
    if not g.logged(SAID):
        why.append('pid 1 did not say that it ended the job')
    g.key(1)
    g.sleep(1)
    if 'SIGKILL' in g.text():
        why.append('pid 1 said so over terminal 1')
    again(g, state)
    if [v for v in processes(g).values() if v[0] == 'waits']:
        why.append('the job is still there')
    return why, 'terminal 1 had its prompt while the job had its 2 s; then it was ended'


KILLER = ('n=0; while [ $n -lt 4 ]; do for d in /proc/[0-9]*; do if read l < "$d/stat"; then case "$l" in *"(login) "*" %d "*) '
          'kill -9 ${l%%%% *}; n=$((n + 1));; esac; fi; done 2> /dev/null; sleep 1; done; exit')


def broken(g, state):
    prompt(g, 3)
    g.leave(KILLER % (TTY + 3))
    if not g.console_prompt(40):
        raise ValueError('no prompt on terminal 1')
    why = []
    if re.search('login:', g.text()):
        why.append('terminal 1\'s logout waited for terminal 3\'s pause')
    for n in (1, 2, 4):
        if not g.logged(r'init: /bin/login on tty3 ended within 2 s of its start; again in %d s' % n):
            why.append('no pause of %d s' % n)
    if not g.see(r'login:$', 15):
        why.append('no prompt on terminal 3 after its pause')
    g.key(1)
    g.sleep(1)
    if 'tty3' in g.text():
        why.append('pid 1 said so over terminal 1')
    again(g, state)
    return why, 'pauses of 1, 2 and 4 s on terminal 3, and terminal 1 had its prompt in the last'


def watcher(g, state):
    def waits():
        return [p for p, v in processes(g).items() if v[0] == 'init' and v[2] == 1]
    was = waits()
    if len(was) != 1:
        raise ValueError('not one child of pid 1 waits for a switch: %r' % was)
    g.root('kill -9 %d' % was[0])
    g.sleep(3)
    now = waits()
    why = [] if len(now) == 1 and now != was else ['after %r there is %r' % (was, now)]
    prompt(g, 4)
    g.key(1)
    return why, 'killed, there was another, and terminal 4 had a login'


def jobs(g, state):
    prompt(g, 5)
    login(g, 'pax')
    why = []
    g.type('sleep 1000')
    g.sleep(1)
    g.mon.keys([['ctrl', 'c']])
    g.type('echo cut=$((6 * 7))')
    if not g.see(r'^cut=42$'):
        why.append('Ctrl+C did not end the program')
    g.type('sleep 1001')
    g.sleep(1)
    g.mon.keys([['ctrl', 'z']])
    g.type('jobs; echo stop=$((6 * 8))')
    text = g.see(r'^stop=48$')
    if not text or not re.search(r'[Ss]topped.*sleep 1001', text):
        why.append('Ctrl+Z did not stop it: %r' % (text or g.text())[-200:])
    g.type('fg')
    g.sleep(1)
    g.mon.keys([['ctrl', 'c']])
    g.type('jobs; echo left=$((6 * 9))')
    text = g.see(r'^left=54$')
    if not text or re.search(r'[Ss]topped.*sleep 1001', text.split('stop=48')[-1]):
        why.append('`fg` did not bring it back: %r' % (text or g.text())[-200:])
    g.key(1)
    return why, 'a program cut, one stopped and brought back'


def records(g, state):
    text = g.root('last -R -e --time-format iso')
    why = []
    two, five = (re.findall(r'^pax +%s +(.*)$' % t, text, re.M) for t in ('tty2', 'tty5'))
    if len(two) != 1 or 'still logged in' in two[0] or 'logout' not in two[0] and ' - ' not in two[0]:
        why.append('terminal 2: %r' % two)
    if len(five) != 1 or 'still logged in' not in five[0]:
        why.append('terminal 5: %r' % five)
    return why, 'pax on tty2 ended, on tty5 still logged in'


def idle(g, state):
    prompt(g, 6)
    g.key(1)
    g.sleep(75)
    left = on(g, 6)
    return ['still there: %r' % left] if left else [], 'gone after login\'s minute'


def free(g):
    return int(re.search(r'^MemFree:\s+(\d+) kB$', g.root('cat /proc/meminfo'), re.M)[1])


def size(g, pid='1'):
    """A process's pages in memory: pid 1's, or with `$$` those of root's shell on terminal 1."""
    return int(g.root('cat /proc/%s/stat' % pid).rsplit(')', 1)[1].split()[21])


def many(g, state):
    def names():
        return sorted(v[0] for v in processes(g).values() if v[0] not in ('cat', 'sleep') and v[1] != 'Z')
    for n in range(2, 7): # each terminal once, so that what a first use keeps is there before
        once(g, n)
    g.sleep(3)
    was, had, big = names(), free(g), size(g)
    once(g, 2)
    g.sleep(3)
    step = max(0, had - free(g))
    began = time.monotonic()
    for i in range(50):
        once(g, 2 + i % 5)
    took = time.monotonic() - began
    g.sleep(3)
    now, has, grown = names(), free(g), size(g) - big
    why = [] if was == now else ['the processes were %r and are %r' % (was, now)]
    if grown > 8:
        why.append('pid 1 has %d pages more than its %d' % (grown, big))
    if had - has > step + 256:
        why.append('%d kB less memory is free, %d after one login' % (had - has, step))
    return why, '50 logins and logouts in %d s: the same %d processes, pid 1 %+d pages, %d kB less free' % (took, len(now), grown, had - has)


def once(g, n):
    prompt(g, n)
    login(g, 'pax' if n % 2 else 'bob')
    g.type('sleep 1; exit') # over once it is hidden: no prompt is left behind
    g.key(1)


def desktop(g, state):
    prompt(g, 2)
    login(g, 'pax')
    g.type('/bin/seat open; echo asked=$?')
    text = g.see(r'^asked=\d+$')
    got = re.findall(r'^SEAT open /dev/(\w+) (\d+)$', text or '', re.M)
    why = [] if got == [('display0', '13'), ('keys0', '13'), ('mouse0', '13')] else ['from terminal 2: %r' % got]
    g.type('echo still=$((6 * 7))')
    if not g.see(r'^still=42$'):
        why.append('terminal 2 does not answer after it')
    g.key(1)
    g.leave('exit')
    if not g.console_prompt() or not R.login(g.con, 'pax', 'login-desktop', prompted=True):
        raise ValueError('no login of the account on terminal 1')
    g.con.type('/bin/seat open')
    for name in ('display0', 'keys0', 'mouse0'):
        m = g.con.wait(r'^SEAT open /dev/%s (\d+)\n' % name, 15)
        if not m or m[1] != b'0':
            why.append('from terminal 1 %s: %r' % (name, m and m[1]))
    return why, 'refused from terminal 2, given at terminal 1'


def worded(rgb, width):
    """Whether the first line of a picture has more on it than a cursor in its first cell."""
    return any(len({rgb[at + 24 * k:at + 24 * k + 3] for k in range(1, 12)} | {rgb[at + 3 * x:at + 3 * x + 3] for x in range(8, 96)}) > 1
               for at in range(0, 16 * width * 3, width * 3))


def prompt_time(g, n):
    """Seconds from the key of terminal n, which has no login, to its prompt's first picture; and between pictures."""
    def event(name, down):
        g.mon.call('input-send-event', events=[{'type': 'key', 'data': {'down': down, 'key': {'type': 'qcode', 'data': name}}}])

    def picture():
        g.mon.call('screendump', filename=str(path))
        _, wh, _, rgb = path.read_bytes().split(b'\n', 3)
        return rgb, int(wh.split()[0])
    path = (g.con.out / 'second.ppm').resolve()
    g.key(1)
    g.sleep(.5)
    before, _ = picture() # terminal 1's: the prompt of another terminal would look like the one waited for
    for name in ('ctrl', 'alt'):
        event(name, True)
        time.sleep(.05)
    began, took, looks = time.monotonic(), None, 0
    event('f%d' % n, True)
    while took is None and time.monotonic() - began < WAIT:
        rgb, width = picture()
        looks += 1
        if rgb != before and worded(rgb, width):
            took = time.monotonic() - began
    for name in ('f%d' % n, 'alt', 'ctrl'):
        event(name, False)
        time.sleep(.05)
    if took is None:
        raise ValueError('no prompt on terminal %d: %r' % (n, g.text()[-200:]))
    return took, took / looks


def cost(g, state):
    once(g, 2) # so that what a first use keeps is there before
    g.sleep(3)
    watch = [p for p, v in processes(g).items() if v[0] == 'init' and v[2] == 1]
    if len(watch) != 1:
        raise ValueError('not one watcher: %r' % watch)
    two = [int(k) for k in re.findall(r'^MemFree:\s+(\d+) kB$', g.root('cat /proc/meminfo; kill -9 %d; sleep 0; cat /proc/meminfo' % watch[0]), re.M)]
    g.sleep(3)
    own = size(g, '$$') # the rows type into this shell, and what it keeps of that is no login's
    start = free(g)
    prompt(g, 2)
    at_prompt = free(g)
    login(g, 'pax')
    at_shell = free(g)
    why = []
    asleep = (two[1] - two[0]) // 4
    if asleep > 32:
        why.append('the watcher holds %d pages' % asleep)
    _, pid = spent(g)
    _, next_ = spent(g)
    for i in range(10):
        g.key(1 + i % 2)
        g.sleep(.3)
    ticks, after = spent(g)
    forks = (after - next_) - (next_ - pid)
    if forks > 10:
        why.append('%d processes for 10 switches' % forks)
    g.key(2)
    g.type('sleep 1; exit')
    g.key(1)
    g.sleep(4)
    end = free(g)
    own = size(g, '$$') - own
    lost = start - end - 4 * own
    if lost > 64:
        why.append('%d kB are not back, and %d pages more are in root\'s shell' % (lost, own))
    times, every = [], []
    for turn in range(2):
        for n in range(2, 7):
            took, look = prompt_time(g, n)
            times.append(took)
            every.append(look)
        g.key(1)
        g.sleep(.5)
        g.root('kill -9 %s' % ' '.join(str(p) for p, v in processes(g).items() if v[0] == 'login'))
        g.sleep(1)
    times.sort()
    said = ('watcher %d pages; a prompt %d, a shell %d, %+d at the end and %+d in root\'s own shell; %d processes for 10 switches; key to prompt '
                 '%.0f ms in the middle of ten, %.0f to %.0f, looked at every %.0f ms' % (
                     asleep, (start - at_prompt) // 4, (start - at_shell) // 4, lost // 4, own, forks,
                     (times[4] + times[5]) * 500, times[0] * 1000, times[-1] * 1000, max(every) * 1000))
    R.say('login-cost: %s' % said)
    return why, said


def cut(module, work):
    """Two boots of one disk: the first ends with QEMU's `quit`, as a machine whose power goes."""
    img = R.disk(work)
    image = R.iso(work, 'second-cut', 'quiet root=/dev/vda rw')
    con = R.Console(R.ARGS.out / 'boot-second-cut', image, str(img), seat=True)
    g = None
    try:
        if not R.login(con, 'root', 'login-cut'):
            return
        g = Guest(con)
        prompt(g, 2)
        login(g, 'pax')
        g.sleep(15) # the journal's own time to write
    finally:
        if g:
            g.mon.close()
        con.quit()
    con = R.Console(R.ARGS.out / 'boot-second-cut-after', image, str(img))
    try:
        if not R.login(con, 'root', 'login-cut'):
            return
        text = con.command('last -R -e --time-format iso', 901) or ''
    finally:
        con.quit()
    lines = [l for l in text.splitlines() if l.startswith('pax ')]
    if len(lines) != 1 or ' tty2 ' not in lines[0] or 'crash' not in lines[0]:
        R.bad('login-cut', 'after the cut: %r' % text)
    else:
        R.ok('login-cut', ' '.join(lines[0].split()))


def play(g, rows):
    state = {}
    for row, check in rows:
        try:
            if 'shell' not in state:
                state['shell'] = g.root('echo $$')
            why, said = check(g, state)
        except Exception as e:
            why, said = ['%s: %s' % (type(e).__name__, e)], ''
        if why:
            R.bad(row, '; '.join(why))
        else:
            R.ok(row, said)


def off(g, state):
    before = g.text()
    g.key(2)
    g.sleep(3)
    why = [] if g.text() == before else ['the key changed the screen']
    logins = [p for p, v in processes(g).items() if v[0] == 'login' or v[3] == p and v[2] == 1 and v[4] > 0]
    if len(logins) != 1:
        why.append('%d sessions on terminals, not 1' % len(logins))
    return why, 'one session, and the key does nothing'


BOOTS = (('second', 'quiet', (('login-quiet', quiet), ('login-second', first), ('login-two', two), ('login-secret', secret), ('login-out', out))),
         ('second-more', 'quiet', (('login-message', message), ('login-leftover', leftover), ('login-broken', broken),
                                   ('login-watcher', watcher), ('login-jobs', jobs), ('login-records', records), ('login-idle', idle))),
         ('second-many', 'quiet', (('login-many', many),)),
         ('second-desktop', 'quiet', (('login-desktop', desktop),)),
         ('second-cost', 'quiet', (('login-cost', cost),)),
         ('second-off', 'quiet pax.vts=1', (('login-off', off),)))
OLD = (('second-old', 'quiet', (('login-old', off),)),)


def boots(module, work, old=False):
    global R
    R = module
    wanted = os.environ.get('PAX_SECOND_BOOTS', '').split()
    for name, cmdline, rows in OLD if old else BOOTS:
        if wanted and name not in wanted:
            continue
        con = g = None
        try:
            con = R.Console(R.ARGS.out / ('boot-' + name), R.iso(work, name, cmdline), seat=True)
            before = len(R.FAILS)
            if not R.login(con, 'root', rows[0][0]):
                del R.FAILS[before:]
                raise ValueError('root did not log in on terminal 1')
            g = Guest(con)
            play(g, rows)
        except Exception as e:
            for row, _ in rows:
                R.bad(row, '%s: %s' % (type(e).__name__, e))
        finally:
            if g:
                g.mon.close()
            if con:
                con.quit()
    if old or wanted and 'second-cut' not in wanted:
        return
    if not all(shutil.which(t) for t in ('mke2fs', 'debugfs', 'e2fsck')):
        R.say('SKIPPED LOUDLY login-cut: no mke2fs, debugfs or e2fsck on this host')
        return
    try:
        cut(module, work)
    except Exception as e:
        R.bad('login-cut', '%s: %s' % (type(e).__name__, e))


class Model:
    """A machine with pid 1 as it should be (`head`), as it is with nobody serving the terminals (`today`), or with one
    fault: `busy` starts a watcher again and again, `open` leaves a terminal open to all, `started` starts a login where nobody looks, `loud` echoes a password."""

    def __init__(self, shape, vts=6):
        self.shape, self.vts, self.now, self.shown, self.pid, self.shots, self.seen = shape, vts, 0, 1, 20, 0, ''
        self.t = {1: {'text': ['pax login: root', 'Password:', '$'], 'who': 'root', 'pid': 7, 'at': 'shell', 'line': ''}}
        self.last = []

    def fresh(self, n):
        self.pid += 1
        self.t[n] = {'text': ['pax login:'], 'who': None, 'pid': self.pid, 'at': 'name', 'line': ''}

    def key(self, n):
        if n == 1:
            self.shown = 1
        elif self.shape != 'today' and n <= self.vts:
            if n not in self.t:
                self.fresh(n)
            self.shown = n

    def end(self, n):
        if n == self.shown or self.shape == 'started':
            self.fresh(n)
        else:
            del self.t[n]

    def type(self, text, enter=True):
        t = self.t[self.shown]
        t['line'] += text
        if t['at'] != 'password' or self.shape == 'loud':
            t['text'][-1] += (' ' if t['at'] != 'password' and not t['text'][-1].count(' root') else '') + text
        if not enter:
            return
        line, t['line'] = t['line'], ''
        if t['at'] == 'name':
            t.update(at='password', name=line)
            t['text'].append('Password:')
        elif t['at'] == 'password':
            good = line == R.PASSWORDS[t['name']]
            t.update(at='shell' if good else 'name', who=t['name'] if good else None)
            t['text'] += ['$'] if good else ['', 'Login incorrect', 'pax login:']
        elif line == 'exit':
            self.end(self.shown)
        elif line == 'sleep 3; exit':
            self.last.append((self.now + 3, self.shown))
        elif line == 'tty':
            t['text'] += ['/dev/tty%d' % self.shown, '$']
        else:
            m = re.match(r'(.*); echo (\w+)=\$\?$', line)
            assert m, line
            ok = self.shape == 'open' and m[2] != 'signal'
            t['text'] += ['%s=%d' % (m[2], 0 if ok else 1), '$']

    def text(self):
        self.shots += 1
        text = '\n'.join(self.t[self.shown]['text']) + '\n'
        self.seen += text
        return text

    def see(self, pattern, seconds=WAIT):
        text = self.text()
        return text if re.search(pattern, text, re.M) else None

    def sleep(self, seconds):
        self.now += seconds
        for when, n in [x for x in self.last if x[0] <= self.now]:
            self.end(n)
        self.last = [x for x in self.last if x[0] > self.now]

    def root(self, line):
        if line == 'echo $$':
            return '7\n'
        if line.startswith('stat -c'):
            return '1000 600\n' if self.shape != 'open' else '1000 622\n'
        if line.startswith('for p in /proc/'):
            self.pid += 1 + (900 if self.shape == 'busy' and self.now else 0)
            return '1 (init) S 0 1 1 0 -1 0 0 0 0 0 %d 4 0\n5 (init) S 1 1 1 0 -1 0 0 0 0 0 0 0 0\nLISTED\n%d\n' % (self.now * 40 if self.shape == 'busy' else 3, self.pid)
        assert line.startswith('for d in /proc/'), line
        return '1 (init) S 0 1 1 0 -1 \n' + ''.join('%d (%s) S 1 %d %d %d -1 \n' % (
            t['pid'], 'sh' if t['who'] else 'login', t['pid'], t['pid'], 1088 if n == 1 else TTY + n)
            for n, t in self.t.items()) + 'LISTED\n'


def selftest():
    global R
    fails, want = [], {'head': set(), 'today': {'login-second', 'login-two', 'login-secret', 'login-out'}, 'busy': {'login-quiet'}, 'open': {'login-second', 'login-two'},
                       'started': {'login-out'}, 'loud': {'login-secret'}}

    class Rows:
        PASSWORDS = {'root': 'r', 'pax': 'aB-c_dEfGh12', 'bob': 'Zz9_-xYw0000'}
        ok = staticmethod(lambda row, why: None)
        bad = staticmethod(lambda row, why: fails.append((row, why)))
    R, bad = Rows, 0
    for shape in want:
        fails.clear()
        play(Model(shape), BOOTS[0][2])
        play(Model(shape, 1), BOOTS[-1][2])
        got = {row for row, _ in fails}
        bad += got != want[shape]
        print('%s SECOND-SELFTEST %s: red %s' % ('PASS' if got == want[shape] else 'FAIL', shape, ' '.join(sorted(got)) or 'none'))
        if got != want[shape] or '-v' in sys.argv:
            for row, why in fails:
                print('  | %s: %s' % (row, why))
    for word in Rows.PASSWORDS.values():
        codes(word)
    return bad


if __name__ == '__main__':
    sys.exit(1 if selftest() else 0)
