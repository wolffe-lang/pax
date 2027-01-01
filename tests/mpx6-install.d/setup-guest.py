#!/usr/bin/env python3
"""pax-setup in a guest: an install stick's tree with its account and sudo's one rule, driven by setup-guest-witness.c.

    setup-guest.py REPO WORK INSTALLER TOOLS MOUNT KERNEL LIMINE WITNESS SETUP SUDO [ROW...]

Two starts have a stand-in for the installer, which says what it was given; one has the installer itself. Rows, in order:

S-same-tests    login and pax-setup tell an install stick by the same tests, letter for letter
S-choices       through the rule: the installer's own words, as root, with nothing of the caller's
S-review        the same for a review
S-clean         a noisy caller, through the rule and without sudo between: no variable, descriptor, signal, umask or directory of its reaches the installer
S-install       an install: its words, nothing for input, the report for both outputs, the lock, and no other descriptor
S-report        the report is root's and everybody may read it; the lock's file is root's alone; a report's name is used once
S-refuse-words  wrong words end with 2, and the installer is not started
S-refuse-user   without the rule: another program by sudo, and this one started directly
S-refuse-closed with 0, 1 or 2 closed it ends with 1 and makes no file
S-refuse-session  an install in the caller's session, or in one with a terminal, is refused
S-refuse-dir    the directory is a link, a file, another account's or open to others: refused, and nothing is written there
S-refuse-place  the file that names the account is missing, another's or open to others; /tmp has no sticky bit; an installed
                root is mounted: refused in every form
S-twice         a second install while one runs is refused
S-left          the installer has ended and a program of its own has not: refused until it has
S-zombie        an install that ended and was not collected holds nobody up
S-number        a number that is none in the lock's file: refused
S-race          of two at the same moment one installs, many times over
S-refuse-upgrade  under pax.upgrade every form is refused
S-real-choices  the installer's own list through the rule is the list that root gets
S-real-install  a whole install from the window: the window is killed meanwhile, a second one is refused, the install
                completes; every program of the installer's stays in its session and has the lock too
S-real-killed   the installer is killed while a program of its own is stopped: refused; that program gone: not any more
"""
import json
import os
import re
from pathlib import Path
import runpy
import shutil
import signal
import subprocess
import sys
import time

repo, work, installer, tools, mount, kernel, limine, witness, setup, sudo = map(Path, sys.argv[1:11])
only = set(sys.argv[11:])
D = runpy.run_path(str(repo / 'tests/mpx6-install.d/provenance.py'))['D']
inputs = work / 'inputs'
inputs.mkdir(parents=True)
PROGRAM = '/usr/share/pax-install/stick/pax-setup'
FILE = '/usr/share/pax-install/stick/user'
ID = '0' * 64
DONE = 'phase result: complete'


def data(name, text):
    path = inputs / name
    path.write_text(text, encoding='ascii')
    return path


sha = D['sha']
assets = {'/boot/pax': kernel, '/boot/limine/limine-bios.sys': limine / 'limine-bios.sys',
          '/boot/EFI/BOOT/BOOTX64.EFI': limine / 'BOOTX64.EFI'}
game = data('test-only', 'fixture: not a game binary\n')
archive = data('test-only.source.tar.gz', 'fixture: not a source archive\n')
engine = data('test-only.engine.source.tar.gz', 'fixture: not an engine archive\n')
none = '0' * 40
payload = {
    'games.txt': data('games.txt', f'test-only {none} {sha(archive)} test-only 0755 {none} {sha(engine)}\n'),
    'games.sha256': data('games.sha256', f'{sha(game)}  test-only\n'),
    'boot.sha256': data('boot.sha256', ''.join(f'{sha(p)}  {name}\n' for name, p in assets.items())),
    **{f'games/{p.name}': p for p in (game, archive, engine)}}
packed = inputs / 'packed'
packed.mkdir()
for name, binary in {'pax-install': installer / 'pax-install', **{n: tools / n for n in ('paxfat', 'paxgpt', 'paxext2', 'paxpart', 'limine')}}.items():
    D['run']('strip', '-o', packed / name, binary)
standing = inputs / 'standing'
standing.mkdir()
for p in packed.iterdir():
    shutil.copy2(p, standing / p.name)
shutil.copy2(witness, standing / 'pax-install')
SHIPPED = (repo / 'boot/install-targets').read_text()

# The stick's own tree is what an install copies, so it is a whole one.
tree = [f'{name}={path}:644' for name, path in assets.items()]
tree += ['/boot/limine/limine.conf=%s:644' % data('limine.conf', 'replaced by pax-install\n'),
         '/etc/passwd=%s:644' % data('passwd', 'root:x:0:0:root:/:/bin/pelt\nsetup:x:1000:1000:PAX setup:/run/user/1000:/bin/pelt\n'),
         '/etc/group=%s:644' % data('group', 'root:x:0:\nsetup:x:1000:\n'),
         '/etc/sudoers=%s:440' % (repo / 'user/sudo/sudoers'),
         '/etc/sudoers.d/pax-setup=%s:440' % data('rule', f'setup ALL=(root) NOPASSWD: {PROGRAM}\n'),
         f'{FILE}=%s:644' % data('user', 'setup\n'), f'{PROGRAM}={setup}:755', f'/bin/sudo={sudo}:4755',
         f'/bin/setup-witness={witness}:755', *(f'/bin/{n}={packed / n}:755' for n in ('limine', 'paxgpt', 'paxext2')),
         *(f'/usr/share/pax-install/{name}={path}:644' for name, path in payload.items())]
folders = {str(d) for line in tree for d in Path(line.split('=')[0]).parents} - {'/', '/bin'}
tree += [f'{d}/:755' for d in sorted(folders | {'/home', '/home/pax', '/run', '/var', '/var/run', '/var/log', '/mnt/target'})] + ['/tmp/:1777']


def stick_for(label, lines, real=False, words=''):
    """A stick that runs LINES, each with the witness's words, and the fixture's disks."""
    here = work / label
    rows = data(label + '.rows', '\n'.join(lines) + '\n')
    programs = packed if real else standing
    # The boot configuration is the fixture's; the kernel's own words go behind its `quiet`.
    conf = repo / 'boot/limine-initramfs.conf'
    disks = D['fixture'](repo, here, programs, packed, mount, kernel, limine, visits=0, paxpart=packed / 'paxpart', allow=SHIPPED,
                         run_prefix=f'/bin/setup-witness script /etc/rows {PATIENCE * 2 // 3}\n', extra_paths=[*tree, f'/etc/rows={rows}:644'])
    if words:
        text = conf.read_text() + f'\n    cmdline: quiet {words}\n'
        (here / 'limine.conf').write_text(text)
        D['run'](tools / 'paxfat', '--offset', 2 * 1048576, 'remove', disks[0], '/boot/limine/limine.conf')
        D['run'](tools / 'paxfat', '--offset', 2 * 1048576, 'copy', disks[0], here / 'limine.conf', '/boot/limine/limine.conf')
    return here, disks


def boot(here, stick, drives):
    log = here / 'session.log'
    args = [word for image, serial in drives for word in ('--drive', f'{image};serial={serial}')]
    with (here / 'halt.log').open('wb') as halt:
        guest = subprocess.Popen([str(repo / 'tools/qemu-halt'), '--firmware', 'bios', '--elf', str(kernel), '--accel', 'auto',
                                 '--serial', str(log), '--timeout', '1200', '--marker', 'halt', '--no-screen', '--boot-ahci',
                                 '--qemu', '-m', '--qemu', '1024M', *args, str(stick)], stdout=halt, stderr=halt, start_new_session=True)
        # A guest that says nothing for so long stands still. The witness gives up sooner, and then says what it saw.
        size, since = -1, time.monotonic()
        while guest.poll() is None:
            now = log.stat().st_size if log.is_file() else 0
            if now != size:
                size, since = now, time.monotonic()
            elif time.monotonic() - since > PATIENCE:
                for how in (signal.SIGTERM, signal.SIGKILL):
                    try:
                        os.killpg(guest.pid, how)
                    except (ProcessLookupError, PermissionError):   # all of it has ended
                        pass
                    time.sleep(3)
                guest.wait(timeout=30)
            time.sleep(.5)
    text = log.read_text(errors='replace').replace('\r\n', '\n') if log.is_file() else ''
    if 'PAX_SCREEN_RECORDS' in os.environ:
        out = Path(os.environ['PAX_SCREEN_RECORDS']) / here.name
        out.mkdir(parents=True, exist_ok=True)
        (out / 'session.log').write_text(text)
    last = [line for line in text.split('\n') if line and not line.startswith('SHOW|')][-8:]
    if 'WITNESS-ERROR' in text:
        raise RuntimeError('the witness gave up: %r' % [line for line in text.split('\n') if line.startswith(('WITNESS', 'PROCESS'))][:24])
    if guest.returncode or 'qemu-halt: HALTED in pax_halt' not in (here / 'halt.log').read_text():
        raise RuntimeError(f'no verified halt, the last lines are {last}; {(here / "halt.log").read_text()[-200:]!r}')
    if 'WITNESS-SCRIPT-DONE\n' not in text:
        raise RuntimeError(f'the witness did not finish, the last lines are {last}')
    return text


failures = []
PATIENCE = 180 if os.access('/dev/kvm', os.W_OK) else 900   # seconds without a word from the guest


def row(name, body):
    if only and name not in only:
        return
    try:
        print(f'PASS {name}: {body()}', flush=True)
    except (AssertionError, OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError, subprocess.TimeoutExpired) as error:
        failures.append(name)
        print(f'FAIL {name}: {str(error)[:900]}', flush=True)


def exits(text, label):
    got = re.findall(r'^%s exit=(\d+)$' % re.escape(label), text, re.M)
    assert got, f'{label} did not run'
    return [int(n) for n in got]


def said(text, label):
    return re.findall(r'^%s\| (.*)$' % re.escape(label), text, re.M)


def told(text, label, code, words):
    """LABEL ended with CODE, said WORDS in one line, and the installer was not started."""
    lines = said(text, label)
    assert exits(text, label) == [code] * len(exits(text, label)), f'{label} ended with {exits(text, label)}: {lines[:3]}'
    assert not any(line.startswith('words ') for line in lines), f'{label} started the installer'
    assert len(lines) == len(exits(text, label)) and all(words in line for line in lines), f'{label} said {lines[:3]}'


def install(report, user='pax', disk='vda'):
    return f'--install --target {disk} --user {user} --games no --reviewed {ID} --person-agreed {ID} --report {report}'


def given(lines):
    """What the stand-in says, without the numbers that differ."""
    return [re.sub(r'(--seed )[0-9a-f]{64}', r'\1SEED', line) for line in lines]


CLEAN = ['environment PATH=/bin HOME=/ TERM=dumb', 'directory /', 'umask 022', 'ids 0 0 0 0']
QUIET = ['SigBlk:\t0000000000000000', 'SigIgn:\t0000000000000000']
WRONG = ['--upgrade', '--choices --choices', '--choices --tool-dir /tmp', '--review --target vda --user pax', '--review --target /dev/vda --user pax --games no',
         '--review --user pax --target vda --games no', '--review --target vda --user root --games no', '--review --target=vda --user pax --games no x',
         install('install-1-1') + ' --seed x', install('install-1-1').replace('--report', '--progress'), install('../x-1-1'),
         install('install-1-1').replace(ID, 'A' * 64), install('install-1-1').replace('--person-agreed ' + ID, '--person-agreed ' + '1' * 64),
         '--guided-install', '--dry-run', '-h']
state = {}


def first():
    lines = ['run choices ur --choices', 'run review ur --review --target vda --user pax --games yes', 'run noisy urn --choices', 'run noisy-direct pn --choices',
             f'run install usr {install("install-1-1")}', 'show /run/pax-setup/install-1-1.out', 'show /run/pax-setup', 'show /run/pax-setup/lock',
             f'run again usr {install("install-1-1")}', f'run noisy-install usrn {install("install-1-2")}', 'show /run/pax-setup/install-1-2.out']
    lines += [f'run wrong ur {w}' for w in WRONG]
    lines += ['run direct up --choices', 'run other u /bin/sudo -n /bin/pax-install --choices', f'run named u /bin/sudo -n /bin/setup-witness show {FILE}']
    lines += [f'run closed{n} sp{n} {install(f"install-2-{n}")}' for n in '012'] + ['run closed-list p0 --choices']
    lines += [f'show /run/pax-setup/install-2-{n}.out' for n in '012']
    lines += [f'run same urg {install("install-3-1")}', f'run terminal usrt {install("install-3-2")}', 'show /run/pax-setup/install-3-1.out', 'show /run/pax-setup/install-3-2.out']
    # One after the other: an install that goes on for four seconds, and one that leaves a program behind for five.
    lines += [f'run stays usrw {install("install-4-1", "stays")}', f'run busy usr {install("install-4-2")}', 'do sleep 5', f'run free usr {install("install-4-3")}',
              f'run leaves usr {install("install-5-1", "leaves-one")}', f'run left usr {install("install-5-2")}', 'do sleep 6', f'run ended usr {install("install-5-3")}',
              'zombie zombie', 'race race 40']
    for text in ('x', '-7', '1'):
        lines += [f'do file /run/pax-setup/lock {text}', f'run number usr {install("install-6-1")}']
    lines += ['do rm /run/pax-setup/lock', 'do file /tmp/mine 77', 'do chmod /tmp/mine 666', 'do link /run/pax-setup/lock /tmp/mine', f'run lock-link usr {install("install-6-2")}', 'show /tmp/mine']
    here, (stick, _empty, two, *_rest) = stick_for('standing', lines)
    state['first'] = boot(here, stick, [(two, 'SETUP-DATA')])


def second():
    install_ = install('install-1-1')
    lines = ['do mkdir /tmp/away 777', 'do chown /tmp/away 1000', 'do link /run/pax-setup /tmp/away', f'run dir usr {install_}', 'show /tmp/away/lock', 'do rm /run/pax-setup',
             'do file /run/pax-setup x', f'run dir usr {install_}', 'do rm /run/pax-setup',
             'do mkdir /run/pax-setup 755', 'do chown /run/pax-setup 1000', f'run dir usr {install_}', 'do chown /run/pax-setup 0',
             'do chmod /run/pax-setup 777', f'run dir usr {install_}', 'show /run/pax-setup/lock', 'do rm /run/pax-setup']
    every = ['run place ur --choices', 'run place ur --review --target vda --user pax --games no', f'run place usr {install_}']
    lines += [f'do chmod {FILE} 666', *every, f'do chmod {FILE} 644', f'do chown {FILE} 1000', *every, f'do chown {FILE} 0',
              f'do chmod /usr/share/pax-install/stick 777', *every, f'do chmod /usr/share/pax-install/stick 755',
              'do chmod /tmp 777', *every, 'do chmod /tmp 1777',
              f'do rm {FILE}', *every, f'do file {FILE} setup', 'run mount - /bin/mount -t tmpfs tmpfs /mnt/target', *every, 'show /run/pax-setup']
    here, (stick, _empty, two, *_rest) = stick_for('refusing', lines)
    state['second'] = boot(here, stick, [(two, 'SETUP-DATA')])


def third():
    lines = ['run upgrade ur --choices', 'run upgrade ur --review --target vda --user pax --games no', f'run upgrade usr {install("install-1-1")}', 'show /run/pax-setup']
    here, (stick, _empty, two, *_rest) = stick_for('upgrading', lines, words='pax.upgrade')
    state['third'] = boot(here, stick, [(two, 'SETUP-DATA')])


def fourth():
    lines = ['run root - /bin/pax-install --choices', 'run rule ur --choices', 'install real vda', 'killed killed vdb']
    here, (stick, _empty, two, mbr, *_rest) = stick_for('real', lines, real=True)
    other = here / 'other.img'
    shutil.copyfile(two, other)
    images = {'vda': two, 'vdb': other, 'vdc': mbr}
    state['before'] = {name: sha(p) for name, p in images.items()}
    state['fourth'] = boot(here, stick, [(p, 'SETUP-' + name.upper()) for name, p in images.items()])
    state['after'] = {name: sha(p) for name, p in images.items()}


def need(name):
    if name not in state:
        state[name] = None
        try:
            {'first': first, 'second': second, 'third': third, 'fourth': fourth}[name]()
        except Exception as error:
            state[name + '-why'] = f'{type(error).__name__}: {error}'
    assert state[name], f'the start gave nothing to judge: {state.get(name + "-why")}'
    return state[name]


def same_tests():
    def functions(path):
        text = (repo / path).read_text()
        return {n: re.search(r'^((?:///[^\n]*\n)*fn %s\(.*?^})$' % n, text, re.M | re.S)[1] for n in ('memory_root', 'to_install', 'only_roots')}
    a, b = functions('user/login/stick.lu'), functions('user/setup/place.lu')
    assert a == b, [n for n in a if a[n] != b[n]]
    files = [re.search(r'^const STICK_FILE: str = (.*)$', (repo / p).read_text(), re.M)[1] for p in ('user/login/stick.lu', 'user/setup/place.lu')]
    assert files[0] == files[1], files
    return f'{len(a)} tests and the file that names the account'


def handed(label, words):
    text = need('first')
    lines = said(text, label)
    assert exits(text, label) == [0], lines[:4]
    assert lines[:5] == ['words ' + words, *CLEAN], lines[:5]
    assert lines[6:8] == QUIET, lines[6:8]
    assert lines[8:] == ['descriptor 0 ' + lines[8].split()[-1], 'descriptor 1 pipe', 'descriptor 2 pipe'], lines[8:]
    return lines[0]


def clean():
    first_ = handed('noisy', '/bin/pax-install --choices')
    handed('noisy-direct', '/bin/pax-install --choices')   # sudo cleans too; here nobody did before
    got = shown(need('first'), '/run/pax-setup/install-1-2.out')[1]
    assert got[1:5] == CLEAN and got[6:8] == QUIET and got[8:] == descriptors('install-1-2'), got
    return first_ + ', and the same for an install'


def shown(text, path):
    at = re.search(r'^SHOW %s: (.*)\n((?:SHOW\| .*\n)*)' % re.escape(path), text, re.M)
    assert at, f'{path} was not looked at'
    return at[1], [line[6:] for line in at[2].splitlines()]


def descriptors(report):
    return ['descriptor 0 /dev/null', f'descriptor 1 /run/pax-setup/{report}.out', f'descriptor 2 /run/pax-setup/{report}.out',
            'descriptor 3 /run/pax-setup/lock']


def installed():
    text = need('first')
    assert exits(text, 'install') == [0] and not said(text, 'install'), said(text, 'install')
    _mode, lines = shown(text, '/run/pax-setup/install-1-1.out')
    want = (f'words /bin/pax-install --install --target vda --user pax --games no --reviewed {ID} --person-agreed {ID} --seed SEED '
            '--progress /run/pax-setup/install-1-1.progress')
    assert given(lines)[0] == want, lines[0]
    assert lines[1:6] == [*CLEAN, 'session own'] and lines[6:8] == QUIET, lines[1:8]
    assert lines[8:] == descriptors('install-1-1'), lines[8:]
    seeds = {re.search(r'--seed ([0-9a-f]{64}) ', shown(text, f'/run/pax-setup/install-1-{n}.out')[1][0])[1] for n in '12'}
    assert len(seeds) == 2, 'two installs had the same seed'
    return 'its own seed, nothing for input, the report for both outputs, and the lock'


def report():
    text = need('first')
    modes = [shown(text, p)[0] for p in ('/run/pax-setup', '/run/pax-setup/install-1-1.out', '/run/pax-setup/lock')]
    assert modes == ['0:0 0755', '0:0 0644', '0:0 0600'], modes
    told(text, 'again', 1, 'install-1-1.out is there already')
    return 'directory 0755, report 0644, lock 0600; the same name again is refused'


def refuse_words():
    text = need('first')
    told(text, 'wrong', 2, 'pax-setup: wrong words')
    assert len(exits(text, 'wrong')) == len(WRONG)
    return f'{len(WRONG)} lists'


def refuse_user():
    text = need('first')
    told(text, 'direct', 1, "pax-setup: this needs the install stick's rule")
    for label in ('other', 'named'):
        assert exits(text, label) == [1] and any('password is required' in line for line in said(text, label)), (label, said(text, label))
    return 'directly: no rule; by sudo: no other program'


def refuse_closed():
    text = need('first')
    for label in ('closed0', 'closed1', 'closed2', 'closed-list'):
        assert exits(text, label) == [1] and not said(text, label), (label, exits(text, label), said(text, label))
    assert all(shown(text, f'/run/pax-setup/install-2-{n}.out')[0] == 'none' for n in '012'), 'a report was made'
    return 'each of the three, and a list'


def refuse_session():
    text = need('first')
    for label in ('same', 'terminal'):
        told(text, label, 1, 'session of its own, without a terminal')
    assert all(shown(text, f'/run/pax-setup/install-3-{n}.out')[0] == 'none' for n in '12'), 'a report was made'
    return "the caller's session, and one with a terminal"


def refuse_dir():
    text = need('second')
    told(text, 'dir', 1, "/run/pax-setup is not a directory of root's alone")
    assert len(exits(text, 'dir')) == 4
    assert all(shown(text, p)[0] == 'none' for p in ('/tmp/away/lock', '/run/pax-setup/lock')), 'something was written'
    told(need('first'), 'lock-link', 1, 'cannot tell whether an install is running')
    assert shown(need('first'), '/tmp/mine')[1] == ['77'], 'the file behind the link was written'
    return "a link, a file, another account's, one open to others, and a link for the lock"


def refuse_place():
    text = need('second')
    told(text, 'place', 1, 'pax-setup: this is not an install stick')
    assert exits(text, 'mount') == [0], said(text, 'mount')
    assert len(exits(text, 'place')) == 18
    assert re.findall(r'^SHOW /run/pax-setup: (.*)$', text, re.M)[-1] == 'none', 'the directory was made'
    return 'six ways of not being one, in three forms each'


def refuse_upgrade():
    text = need('third')
    told(text, 'upgrade', 1, 'pax-setup: this is not an install stick')
    assert len(exits(text, 'upgrade')) == 3 and shown(text, '/run/pax-setup')[0] == 'none'
    return 'all three forms'


def twice():
    text = need('first')
    assert 'stays started\n' in text
    told(text, 'busy', 1, 'pax-setup: an install is running')
    assert exits(text, 'free') == [0], said(text, 'free')
    return 'refused meanwhile, accepted after'


def left():
    text = need('first')
    assert exits(text, 'leaves') == [0], said(text, 'leaves')
    told(text, 'left', 1, 'pax-setup: an install is running')
    assert exits(text, 'ended') == [0], said(text, 'ended')
    return 'refused while a program of the last one goes on, accepted after'


def zombie():
    text = need('first')
    assert 'zombie the first one ended with 0 and is not collected\n' in text and exits(text, 'zombie') == [0], said(text, 'zombie')
    return 'accepted'


def number():
    text = need('first')
    told(text, 'number', 1, 'cannot tell whether an install is running')
    return f'{len(exits(text, "number"))} numbers that are none'


def race():
    text = need('first')
    assert 'race one=40 other=0\n' in text, re.findall(r'^race .*$', text, re.M)[:5]
    return '40 times one of two'


def real_choices():
    text = need('fourth')
    a, b = said(text, 'root'), said(text, 'rule')
    assert exits(text, 'rule') == exits(text, 'root') and a == b and any('"record":"choices"' in line for line in a), (a[:2], b[:2])
    return f'{len(a)} records, the same'


def real_install():
    text = need('fourth')
    assert 'real the installer is pax-install, session own, lock open\n' in text, re.findall(r'^real .*$', text, re.M)[:5]
    assert 'real the window is gone, the installer is alive\n' in text, re.findall(r'^real the window.*$', text, re.M)
    told(text, 'second', 1, 'pax-setup: an install is running')
    programs = re.findall(r'^real program (\S+) session=(\S+) lock=(\S+)$', text, re.M)
    # Each has the lock as well: what wolf itself did not open, it does not close for a program that it starts.
    assert len({n for n, _, _ in programs}) > 1 and all((s, k) == ('same', 'open') for _, s, k in programs), programs
    end = re.search(r'^real polls=(\d+) second=1 lock-free-while-it-ran=(\d+) lock-free-after=(\d)$', text, re.M)
    assert end and end[2] == '0' and end[3] == '1', end and end[0]
    _mode, out = shown(text, '/run/pax-setup/install-1-1.out')
    assert any(line.startswith(DONE) for line in out), f'the install did not finish: {out[-3:]}'
    mode, events = shown(text, '/run/pax-setup/install-1-1.progress')
    last = json.loads(events[-1])
    assert mode == '0:0 0644' and (last['phase'], last['state']) == ('result', 'complete'), (mode, last)
    assert state['after']['vda'] != state['before']['vda'] and state['after']['vdc'] == state['before']['vdc'], 'not the one disk'
    return f"{len(events)} events; looked at {end[1]} times: {', '.join(sorted({n for n, _, _ in programs}))} in its session, each with the lock"


def real_killed():
    text = need('fourth')
    stopped = re.search(r'^killed stopped (\S+)$', text, re.M)
    assert stopped and stopped[1] != 'pax-install' and 'killed the installer is gone, the lock is held by the stopped one\n' in text, re.findall(r'^killed .*$', text, re.M)
    told(text, 'while-stopped', 1, 'pax-setup: an install is running')
    _mode, out = shown(text, '/run/pax-setup/install-2-3.out')
    assert not said(text, 'after') and out, 'the next install did not reach the installer'
    return f'{stopped[1]} was stopped; refused until it was gone'


row('S-same-tests', same_tests)
row('S-choices', lambda: handed('choices', '/bin/pax-install --choices'))
row('S-review', lambda: handed('review', '/bin/pax-install --review --target vda --user pax --games yes'))
row('S-clean', clean)
row('S-install', installed)
row('S-report', report)
row('S-refuse-words', refuse_words)
row('S-refuse-user', refuse_user)
row('S-refuse-closed', refuse_closed)
row('S-refuse-session', refuse_session)
row('S-refuse-dir', refuse_dir)
row('S-refuse-place', refuse_place)
row('S-twice', twice)
row('S-left', left)
row('S-zombie', zombie)
row('S-number', number)
row('S-race', race)
row('S-refuse-upgrade', refuse_upgrade)
row('S-real-choices', real_choices)
row('S-real-install', real_install)
row('S-real-killed', real_killed)
sys.exit(1 if failures else 0)
