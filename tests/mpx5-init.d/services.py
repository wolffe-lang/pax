"""tests/mpx5-init.d/services.py — I30-I44: which boots start alpha, how init keeps it, and what
init still does while it waits.

rows.py runs these (`--rows services`, or with every other row); each case is a boot of its own, and a row is
judged once, when all its cases have been seen: one PASS or FAIL line a row.

What a boot starts is the kernel command line's first `pax.services=` word, else /etc/pax-services (one word),
else the hooks of /etc/pax-boot.d.

  I30 the word alpha: one process named alpha, its parent 1, its own process group, session 1 (pid 1's), 0 on
      /dev/null, 1 and 2 on /dev/kmsg; `alpha list --format=1` answers; the suite's hook (no unit has its name)
      ran once; pid 1 is /bin/init.
  I31 alpha killed by signal 9: another one starts at least 0.98 s and at most 10 s later by the machine's own
      clock (the start times in /proc/PID/stat), and no hook runs again. In a second boot its first run exits 0
      and its next exits 2: each is followed by another run.
  I32 no /bin/alpha, and one that is not executable: one line says so, the hooks run once, no alpha.
  I33 a first run that exits 1, and one that exits 2: one line, every hook runs once, those a unit replaces
      among them, and it is not started again.
  I34 no word and no file: no alpha, the hook once, and init says nothing of either.
  I35 `reboot -h`: alpha stops its units and exits 0 before the kernel's end line, and init does not start it
      again. Only the shell that `reboot` was typed at may need SIGKILL: an interactive shell does not end at
      SIGTERM (I12's end shows the same with no alpha). A boot of its own, so nothing I31 does reaches it.
  I36 a wrong word with a right one after it, and a wrong file: one line each, and the hooks. A word that only
      looks like it, and a second word, decide nothing.
  I37 a hook with a unit of its name, shipped or the machine's own, does not run; one without does.
  I38 a state file in /run/alpha is gone before alpha's first run.
  I39 `pax.maintenance=pxg` with the word: while the recovery console holds the boot, no alpha, no hook, no login.
  I40 no word, /etc/pax-services says alpha: one alpha.
  I41 the file says alpha and the word says hooks: no alpha, the hook once.
  I42 a session ends with a job in it that ignores SIGHUP, and alpha is killed at that moment: the job has its 2 s and
      then SIGKILL, this terminal's next login comes after it, and alpha, due again after 1 s, does not wait for it.
  I43 two logins end as they start, and alpha is killed with the second: the next login comes 2 s later, and alpha,
      due after 1 s, does not wait for it. In both, every orphan handed to init meanwhile is reaped within 1 s
      (waits.c looks from a session of its own, by the machine's clock).
  I44 alpha refuses after the first login, so the hooks its units replaced run then, and one of them does not end: a
      logout is followed by the next login meanwhile, and every one of those hooks ran once.

alpha is found by its name in /proc/PID/stat, between the parentheses. Every listing must hold pid 1's own name
too, so a listing that shows nothing is a failed reading, never "no alpha". I39 has no shell to ask: it reads the
serial log for alpha's first line, which I30 requires of the same kind of boot.

These boots hold only the programs they run (NEEDS), stripped as the images strip them, and cases with the same tree
share one archive: the whole suite's tree is 260 MB, and an archive of it for every boot took longer than the boots.
"""
import json
import os
import re
import time

R = None  # rows.py's own module: its console, its login, its verdict lines
QUIET = 1.5  # seconds without a byte before a prompt is typed at: alpha's records reach the wire between them
HOLD = 10  # seconds the recovery console is watched for what must not come
AGAIN = 3  # seconds after a fallback in which init would have said `again in`: it says so as alpha ends
NEEDS = 'init login pelt sh alpha waits cat kill ls mkdir sleep tr reboot pax-boot-status'.split()
MANAGER = rb'alpha: manager [0-9.]+ pid ([0-9]+) root /'
HOOKS = 'cat /var/log/init-hook.calls'
UNITS = (('shipped', '/usr/lib/alpha/units'), ('local', '/etc/alpha/units'))
# How many cases judge each row.
PARTS = {'I30': 1, 'I31': 2, 'I32': 2, 'I33': 2, 'I34': 1, 'I35': 1, 'I36': 3, 'I37': 1, 'I38': 1, 'I39': 1,
         'I40': 1, 'I41': 1, 'I42': 1, 'I43': 1, 'I44': 1}


class Book:
    def __init__(self):
        self.seen = {row: [] for row in PARTS}

    def add(self, row, why, said):
        """One case of `row`: `why` is what did not hold (empty: it held), `said` what was seen."""
        self.seen[row].append((list(why), said))

    def close(self):
        for row, parts in self.seen.items():
            why = [w for p in parts for w in p[0]]
            if len(parts) != PARTS[row]:
                why.append('%d of its %d cases were seen' % (len(parts), PARTS[row]))
            if why:
                R.bad(row, '; '.join(why))
            else:
                R.ok(row, '; '.join(p[1] for p in parts))


def after(con, start, pattern, timeout):
    """The first match of `pattern` after byte `start`, the cursor untouched."""
    rx = re.compile(pattern, re.M)
    end = time.monotonic() + timeout
    while True:
        m = rx.search(con.seen, start)
        if m or time.monotonic() >= end or not con.running():
            return m
        con.pump(0.1)


def settle(con, limit=60):
    end = time.monotonic() + limit
    size, since = len(con.seen), time.monotonic()
    while time.monotonic() < end and time.monotonic() - since < QUIET and con.running():
        con.pump(0.1)
        if len(con.seen) != size:
            size, since = len(con.seen), time.monotonic()


def enter(con):
    """Root's shell. An empty name first: the prompt is asked again, whole, whatever the log wrote after it."""
    if not after(con, 0, rb'login: ', 180):
        raise ValueError('no login: prompt: %r' % con.text(400))
    settle(con)
    con.cursor = len(con.seen)
    con.type('')
    if not con.wait(r'login: $', 30):
        raise ValueError('no second login: prompt: %r' % con.text(400))
    before = len(R.FAILS)
    if not R.login(con, 'root', 'I0', prompted=True):
        del R.FAILS[before:]
        raise ValueError('root did not log in: %r' % con.text(400))
    got = con.command('cat /proc/cmdline', 300)
    if got is None or got.split() != con.cmdline.split():
        raise ValueError('the kernel command line reads %r, not %r' % (got, con.cmdline))


def alphas(con, n):
    out = con.command('for d in /proc/[0-9]*; do if read l < "$d/stat"; then echo "${l%%)*}"; fi; done 2> /dev/null; '
                      'echo LISTED', n)
    lines = (out or '').splitlines()
    if not lines or lines[-1] != 'LISTED':
        raise ValueError('no whole listing of /proc: %r' % out)
    names = {}
    for line in lines[:-1]:
        m = re.fullmatch(r'([1-9][0-9]*) \((.*)', line)
        if not m or m.group(1) in names:
            raise ValueError('not a process: %r in %r' % (line, out))
        names[m.group(1)] = m.group(2)
    if names.get('1') != 'init':
        raise ValueError('the listing has no `1 (init`: %r' % out)
    return [int(p) for p, name in names.items() if name == 'alpha']


def one(why, pids):
    if len(pids) != 1:
        why.append('one alpha wanted, %r found' % pids)


def none(why, pids):
    if pids:
        why.append('no alpha wanted, %r found' % pids)


def once(why, con, n):
    got = con.command(HOOKS, n)
    if got != 'hook\n':
        why.append('the hook\'s calls: %r, not one' % got)


def replaced(con, n):
    return (con.command('if [ -f /var/log/replaced.calls ]; then cat /var/log/replaced.calls; fi', n) or '').split()


def job(line, pid):
    """What is wrong with alpha's stat line: parent 1, a group of its own, pid 1's session."""
    f = R.proc_fields((line or '').strip())
    if f[0] != str(pid) or f[1] not in ('S', 'R') or f[2:5] != ['1', str(pid), '1']:
        return ['not pid 1\'s job (parent 1, group %d, session 1): %r' % (pid, f[:5])], f
    return [], f


def started_and_killed(con, book):
    enter(con)
    pids = alphas(con, 301)
    why = []
    one(why, pids)
    if why:
        book.add('I30', why, '')
        book.add('I31', ['no one alpha to kill'], '')
        return
    pid = pids[0]
    why += job(con.command('cat /proc/%d/stat' % pid, 302), pid)[0]
    links = con.command('ls -l /proc/%d/fd/0 /proc/%d/fd/1 /proc/%d/fd/2' % (pid, pid, pid), 303) or ''
    for fd, target in (('0', '/dev/null'), ('1', '/dev/kmsg'), ('2', '/dev/kmsg')):
        if not re.search(r'/fd/%s -> %s$' % (fd, target), links, re.M):
            why.append('descriptor %s is not %s: %r' % (fd, target, links))
    reply = con.command('alpha list --format=1; echo RC=$?', 304) or ''
    try:
        lines = reply.splitlines()
        answer = json.loads(lines[-2])
        if lines[-1] != 'RC=0' or answer.get('ok') is not True or answer.get('units') != []:
            raise ValueError('not a list of no unit')
    except (IndexError, ValueError, AttributeError) as e:
        why.append('`alpha list --format=1`: %s: %r' % (e, reply))
    once(why, con, 305)
    if con.command("tr '\\0' ' ' < /proc/1/cmdline; echo", 306) != '/bin/init \n':
        why.append('pid 1 is not /bin/init')
    said = after(con, 0, MANAGER, 0)
    if not said or int(said.group(1)) != pid:
        why.append('alpha\'s first line does not name pid %d: %r' % (pid, said and said.group(0)))
    book.add('I30', why, 'alpha is pid %d: parent 1, its own group, session 1, 0 /dev/null, 1 and 2 /dev/kmsg; its '
                         'list answers; the hook ran once' % pid)
    # The start time of the `cat` that runs just before the kill is the clock the new alpha's start is read by.
    mark = len(con.seen)
    killed = (con.command('cat /proc/self/stat; kill -9 %d; echo RC=$?' % pid, 311) or '').splitlines()
    why = []
    # With more than one processor the kernel's and init's lines about the kill may come before the shell's own.
    said = [l for l in killed[1:] if not l.startswith(('user: alpha pid %d killed' % pid, 'init: /bin/alpha ended'))]
    if said != ['RC=0']:
        book.add('I31', ['the kill: %r' % killed], '')
        return
    t0 = int(R.proc_fields(killed[0])[20])
    if not after(con, mark, rb'init: /bin/alpha ended \(killed by signal 9\); again in 1 s', 15):
        why.append('init did not say that alpha was killed and starts again in 1 s')
    after(con, mark, MANAGER, 15)
    settle(con)
    pids = alphas(con, 312)
    one(why, pids)
    took = -1
    if len(pids) == 1:
        wrong, f = job(con.command('cat /proc/%d/stat' % pids[0], 313), pids[0])
        why += wrong
        took = (int(f[20]) - t0) * 10
        if pids[0] == pid or not 980 <= took <= 10000:
            why.append('alpha %d after %d, started %d ms after the kill, not 980 to 10000' % (pids[0], pid, took))
    once(why, con, 314)
    book.add('I31', why, 'killed, alpha was started again %d ms later, no hook with it' % took)


def restarted(con, book):
    """The stand-in's first run exits 0, its second 2; its third is alpha."""
    after(con, 0, MANAGER, 30)
    enter(con)
    calls = replaced(con, 321)
    why = [] if calls == [] else ['hooks with a unit ran: %r' % calls]
    once(why, con, 322)
    book.add('I37', why, 'the hooks with a shipped and a local unit did not run, the one without ran once')
    state = con.command('cat /run/alpha-state', 323)
    book.add('I38', [] if state == 'clean\n' else ['before alpha\'s first run the state file was: %r' % state],
             'the state file left in /run/alpha was gone before alpha\'s first run')
    why = []
    one(why, alphas(con, 324))
    for line in (b'init: /bin/alpha ended (exit 0); again in 1 s\n', b'init: /bin/alpha ended (exit 2); again in 2 s\n'):
        if con.seen.count(line) != 1:
            why.append('%d times %r' % (con.seen.count(line), line.decode()))
    if calls:
        why.append('the hooks ran instead: %r' % calls)
    book.add('I31', why, 'a first run that exits 0 and a second that exits 2 are each followed by another')


def fallen_back(row, line, everything):
    def check(con, book):
        enter(con)
        end = time.monotonic() + AGAIN
        while time.monotonic() < end and con.running():
            con.pump(0.1)
        why = []
        none(why, alphas(con, 331))
        once(why, con, 332)
        got = len(re.findall(line, con.seen, re.M))
        if got != 1:
            why.append('init\'s line %r was there %d times' % (line.decode(), got))
        if everything and replaced(con, 333) != ['local', 'shipped']:
            why.append('the hooks a unit replaces did not run once each')
        if b'again in' in con.seen:
            why.append('init starts it again')
        book.add(row, why, '%s: the hooks ran once' % con.case)
    return check


def hooks_only(row, line=None):
    def check(con, book):
        enter(con)
        why = []
        none(why, alphas(con, 341))
        once(why, con, 342)
        if line is None and re.search(rb'init: [^\n]*(alpha|pax.services|pax-services)', con.seen, re.M):
            why.append('init spoke of alpha')
        if line is not None and con.seen.count(line) != 1:
            why.append('init\'s line %r was there %d times' % (line.decode(), con.seen.count(line)))
        book.add(row, why, '%s: no alpha, the hook once' % con.case)
    return check


def alpha_runs(row):
    def check(con, book):
        enter(con)
        why = []
        one(why, alphas(con, 351))
        once(why, con, 352)
        book.add(row, why, '%s: one alpha' % con.case)
    return check


def shut_down(con, book):
    enter(con)
    why = []
    one(why, alphas(con, 361))
    mark = len(con.seen)
    con.type('reboot -h')
    end = after(con, mark, rb'^PAX: the end: [^\n]*\n', 90)
    halt = after(con, mark, rb'^halt$', 60) if end else None
    if not end or not halt:
        why.append('no end line, or no halt after it')
    before = con.seen[mark:end.start()] if end else b''
    for want in (rb'alpha: @\d+ stopping every unit \(TERM\)\n', rb'alpha: @\d+ exit 0\n'):
        if not re.search(want, before):
            why.append('no %r before the kernel\'s end line' % want.decode())
    for line in re.findall(rb'PAX: SIGKILL at the end: ([^(\n]*)', con.seen[mark:]):
        forced = [n.decode() for n in re.findall(rb'(\S+) pid [0-9]+', line)]
        if forced != ['sh']:
            why.append('the end needed SIGKILL for %s' % (' '.join(forced) or line.decode()))
    if b'init: /bin/alpha' in con.seen[mark:]:
        why.append('init spoke of alpha during the end')
    book.add('I35', why, 'alpha stopped its units and exited 0, then %s' % (end.group(0).decode().strip() if end else ''))


def held_by_recovery(con, book):
    why = []
    if not after(con, 0, rb'Package rescue> ', 180):
        why.append('the recovery console did not hold the boot: %r' % con.text(400))
    end = time.monotonic() + HOLD
    while time.monotonic() < end and con.running():
        con.pump(0.1)
    for what, line in (('alpha', MANAGER), ('a hook', rb'svc: started'), ('a login', rb'login: ')):
        if re.search(line, con.seen):
            why.append('%s started' % what)
    if not con.running():
        why.append('the machine ended')
    book.add('I39', why, 'at the recovery console, %d s later: no alpha, no hook, no login' % HOLD)


def timeline(text):
    """waits.c's file: {event: [ms, ...]} and (orphans, unreaped, longest)."""
    lines = (text or '').splitlines()
    if not lines or lines[-1] != 'over':
        raise ValueError('no whole timeline: %r' % text)
    at = {}
    for line in lines[:-2]:
        m = re.fullmatch(r'(\d+) ([a-z-]+) (\d+)', line)
        if not m:
            raise ValueError('not an event: %r' % line)
        at.setdefault(m.group(2), []).append(int(m.group(1)))
    m = re.fullmatch(r'\d+ orphans (\d+) unreaped (\d+) longest (\d+)', lines[-2])
    if not m:
        raise ValueError('no count of orphans: %r' % lines[-2])
    return at, tuple(int(x) for x in m.groups())


def waited(row, mode, line):
    """A session's end (`hangup`) or two logins that end at once (`pause`), with alpha killed at its beginning."""
    def check(con, book):
        enter(con)
        pids = alphas(con, 371)
        why = []
        one(why, pids)
        if why:
            book.add(row, why, '')
            return
        mark = len(con.seen)
        con.type('%swaits %s /run/waits %d; exit' % ('waits stay & ' if mode == 'hangup' else '', mode, pids[0]))
        said = after(con, mark, line, 60)
        if not said:
            raise ValueError('init did not say %r: %r' % (line.decode(), con.text(400)))
        after(con, said.end(), rb'login: ', 60)
        enter(con)
        text = ''
        for n in range(372, 412):  # the watcher writes its file as it ends
            text = con.command('cat /run/waits', n) or ''
            if text.endswith(('over\n', 'cut\n')):
                break
        for event in text.splitlines():
            R.say('%s timeline: %s' % (row, event))
        at, (orphans, unreaped, longest) = timeline(text)
        alpha = at['alpha'][0] - at['killed-alpha'][0]
        if mode == 'hangup':
            end, login = at['stay-gone'][0], at['login'][0]
            if not 1900 <= end <= 6000:
                why.append('the job that ignores SIGHUP was gone after %d ms, not 2000' % end)
            if login < end:
                why.append('the next login came %d ms before its terminal was free' % (end - login))
        else:
            end = login = at['login'][2] - at['killed-login'][1]
            if not 1900 <= end <= 10000:
                why.append('the login after the second came after %d ms, not 2000' % end)
        if alpha < 950:
            why.append('alpha started again after %d ms, not 1000' % alpha)
        if at['alpha'][0] >= (at['stay-gone'][0] if mode == 'hangup' else at['login'][2]):
            why.append('alpha, due after 1000 ms, started again after %d: it waited for the terminal' % alpha)
        if not orphans or unreaped or longest >= 1000:
            why.append('%d orphans, %d not reaped, one for %d ms' % (orphans, unreaped, longest))
        book.add(row, why, 'the terminal waited %d ms, alpha %d; %d orphans reaped, %d ms at most' % (end, alpha, orphans, longest))
    return check


STILL = rb'init: /etc/pax-boot.d/shipped still runs after 10 s; left running'


def refused_late(con, book):
    enter(con)
    why = []
    if re.search(EXIT % 1, con.seen, re.M) or replaced(con, 422):
        why.append('a hook with a unit ran before alpha refused')
    mark = len(con.seen)
    con.type('touch /run/refuse; while [ ! -f /run/late.ran ]; do sleep 1; done; exit')
    said = after(con, mark, EXIT % 1, 60)
    if not said:
        raise ValueError('init did not say that alpha refused: %r' % con.text(400))
    prompt = after(con, said.end(), rb'login: ', 60)
    still = re.search(STILL, con.seen[mark:])
    if not prompt or (still and mark + still.start() < prompt.start()):
        why.append('the next login waited for the hook that does not end')
    enter(con)
    con.command('touch /run/go', 423)
    if not after(con, mark, rb'late: over', 30):
        why.append('the hook that waited never ended')
    if replaced(con, 424) != ['local', 'shipped']:
        why.append('the hooks a unit replaces did not run once each')
    once(why, con, 425)
    book.add('I44', why, 'a login while the hook still ran; the hooks ran once each')


FELL = rb"init: [^\n]*/bin/alpha[^\n]*; the boot's hooks run\n"
EXIT = rb"init: /bin/alpha ended with status %d at its start; the boot's hooks run\n"
WORD = b'init: pax.services=wrong is neither alpha nor hooks; the hooks run\n'
FILE = b'init: /etc/pax-services says neither alpha nor hooks; the hooks run\n'


def cases():
    """(name, the kernel command line, the tree's /bin/alpha, /etc/pax-services or None, the check, its rows)."""
    word = 'quiet pax.services=alpha'
    return [
        ('alpha', word, 'real', None, started_and_killed, ('I30', 'I31')),
        ('restarted', word, 'later', None, restarted, ('I31', 'I37', 'I38')),
        ('no-alpha', word, 'none', None, fallen_back('I32', FELL, False), ('I32',)),
        ('not-executable', word, 'plain', None, fallen_back('I32', FELL, False), ('I32',)),
        ('exits-1', word, 'exits1', None, fallen_back('I33', EXIT % 1, True), ('I33',)),
        ('exits-2', word, 'exits2', None, fallen_back('I33', EXIT % 2, True), ('I33',)),
        ('no-word', 'quiet', 'real', None, hooks_only('I34'), ('I34',)),
        ('shutdown', word, 'real', None, shut_down, ('I35',)),
        ('wrong-word', 'quiet pax.services=wrong pax.services=alpha', 'real', None, hooks_only('I36', WORD), ('I36',)),
        ('first-word', 'quiet xpax.services=hooks pax.services=alpha pax.services=hooks', 'real', None, alpha_runs('I36'),
         ('I36',)),
        ('wrong-file', 'quiet', 'real', 'wrong\n', hooks_only('I36', FILE), ('I36',)),
        ('maintenance', word + ' pax.maintenance=pxg', 'real', None, held_by_recovery, ('I39',)),
        ('file', 'quiet', 'real', 'alpha\n', alpha_runs('I40'), ('I40',)),
        ('word-over-file', 'quiet pax.services=hooks', 'real', 'alpha\n', hooks_only('I41'), ('I41',)),
        ('hangup', word, 'real', None, waited('I42', 'hangup', rb'init: the session of pid \d+: SIGKILL to 1 of '), ('I42',)),
        ('pause', word, 'real', None, waited('I43', 'pause', rb'init: /bin/login ended within 2 s of its start; again in 2 s'), ('I43',)),
        ('refused-late', word, 'late', None, refused_late, ('I44',)),
    ]


LATER = """#!/bin/pelt
# tests/mpx5-init: alpha's stand-in. Its first run exits 0, its second 2, and from the third it is alpha.
n=0
[ ! -f /run/alpha-runs ] || read n < /run/alpha-runs
n=$((n + 1))
echo $n > /run/alpha-runs
if [ $n = 1 ]; then
    if [ -f /run/alpha/state ]; then echo stale; else echo clean; fi > /run/alpha-state
    exit 0
fi
[ $n != 2 ] || exit 2
exec /usr/lib/fixture/alpha "$@"
"""
REFUSES = """#!/bin/pelt
# tests/mpx5-init: alpha's stand-in. It refuses once /run/refuse is there.
while [ ! -f /run/refuse ]; do /bin/sleep 1; done
exit 1
"""
HELD = """#!/bin/pelt
# tests/mpx5-init: a hook that ends only once /run/go is there.
echo shipped >> /var/log/replaced.calls
echo ran > /run/late.ran
while [ ! -f /run/go ]; do /bin/sleep 1; done
echo "late: over"
"""
STATUS = """#!/bin/pelt
# tests/mpx5-init: runs once a boot, before the services. It leaves a state file as an earlier alpha would.
echo "$*" >> /var/log/init-boot.calls
/bin/mkdir -p /run/alpha
echo stale > /run/alpha/state
"""


def small(work):
    """rows.py's files, of /bin only what these boots run, each program stripped once."""
    out = []
    for line in R.files(work):
        if line.startswith('/bin/'):
            path, rest = line.split('=', 1)
            name, (src, _, spec) = path[len('/bin/'):], rest.partition(':')
            if name not in NEEDS:
                continue
            with open(src, 'rb') as f:
                elf = f.read(4) == b'\x7fELF'
            if elf:
                stripped = work / ('services-bin-' + name)
                if not stripped.exists():
                    R.run(['strip', '-o', stripped, src])
                line = '%s=%s:%s' % (path, stripped, spec)
        out.append(line)
    return out


def tree(work, alpha, choice):
    """rows.py's files with this case's /bin/alpha, its units and hooks, and its /etc/pax-services."""
    def put(path, name, text, mode):
        f = work / ('services-' + name)
        f.write_text(text)
        out.append('%s=%s:%s' % (path, f, mode))

    out = small(work)
    real = next((l for l in out if l.startswith('/bin/alpha=')), None)
    if choice is not None:
        put('/etc/pax-services', 'choice-' + choice.strip(), choice, '644')
    if alpha == 'real':
        return out
    out = [l for l in out if not l.startswith('/bin/alpha=')]
    if alpha == 'plain':
        put('/bin/alpha', 'plain', '#!/bin/pelt\nexit 2\n', '644')
    if alpha in ('later', 'exits1', 'exits2', 'late'):
        for name, where in UNITS:
            put('%s/%s.unit' % (where, name), name + '.unit',
                'alpha = 1\nenable = false\n\n[run]\nexec = ["/bin/sleep", "1"]\n', '644')
            put('/etc/pax-boot.d/' + name, name + ('.held' if alpha == 'late' else '.hook'),
                HELD if alpha == 'late' and name == 'shipped' else '#!/bin/pelt\necho %s >> /var/log/replaced.calls\n' % name, '755')
    if alpha == 'late':
        put('/bin/alpha', 'late', REFUSES, '755')
    if alpha in ('exits1', 'exits2'):
        put('/bin/alpha', alpha, '#!/bin/pelt\nexit %s\n' % alpha[-1], '755')
    if alpha == 'later':
        if real is None:
            raise ValueError('the tree has no /bin/alpha')
        out.append(real.replace('/bin/alpha=', '/usr/lib/fixture/alpha=', 1))
        put('/bin/alpha', 'later', LATER, '755')
        out = [l for l in out if not l.startswith('/bin/pax-boot-status=')]
        put('/bin/pax-boot-status', 'status', STATUS, '755')
    return out


def judge(con, case, book):
    """One case at its console: whatever stops it is a red part of each of its rows."""
    name, cmdline, _alpha, _choice, check, rows = case
    con.case, con.cmdline = name, cmdline
    before = {row: len(book.seen[row]) for row in rows}
    try:
        check(con, book)
    except Exception as e:
        for row in rows:
            if len(book.seen[row]) == before[row]:
                book.add(row, ['%s: %s: %s' % (name, type(e).__name__, e)], '')


def boots(module, work):
    global R
    R = module
    book = Book()
    archives = {}
    for case in cases():
        name, cmdline, alpha, choice = case[:4]
        con = image = None
        try:
            if (alpha, choice) not in archives:
                archives[alpha, choice] = R.archive(work, 'services-tree-%d' % len(archives), tree(work, alpha, choice))
            image = R.iso(work, 'services-' + name, cmdline, archives[alpha, choice])
            con = R.Console(R.ARGS.out / ('boot-services-' + name), image)
            judge(con, case, book)
        except Exception as e:  # no image or no machine: the rows it owes are red by their count
            R.say('services %s: %s: %s' % (name, type(e).__name__, e))
        finally:
            if con is not None:
                con.quit()
            if (work / ('services-%s.iso' % name)).exists():
                os.unlink(work / ('services-%s.iso' % name))
    for f in archives.values():
        os.unlink(f)
    book.close()
