#!/usr/bin/env python3
"""`pax-install --leaves-out PATH`: 0 when an install leaves PATH out, 1 when it copies it, 2 when it cannot say.

    leaves-out.py INSTALLER SNAPSHOT WORK

The build of an image asks this of the installer that goes into it. INSTALLER is the real program, SNAPSHOT the witness of
the walk that an install copies by: what the one answers has to be what the other does.
"""
from pathlib import Path
import ctypes
import os
import platform
import shlex
import shutil
import struct
import subprocess
import sys

installer, snapshot, work = (Path(p).resolve() for p in sys.argv[1:])
shutil.rmtree(work, ignore_errors=True)
work.mkdir(parents=True)
failed = []


def row(name, bad, what):
    print(('FAIL ' if bad else 'PASS ') + name + ': ' + what + (' (%s)' % '; '.join(map(str, bad[:8])) if bad else ''), flush=True)
    if bad:
        failed.append(name)


def ask(*words, **how):
    return subprocess.run([installer, *words], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, **how)


def wrong(want, paths):
    """The paths whose answer is another one, or comes with words."""
    bad = []
    for path in paths:
        out = ask('--leaves-out', path)
        if out.returncode != want or (want != 2 and (out.stdout or out.stderr)):
            bad.append('%r: %d %r' % (path, out.returncode, (out.stdout + out.stderr)[:80]))
    return bad


# The word itself. One that no installer knows stands for a question that an older one does not know.
for name, words in [('unknown-word', ['--leaves-what', '/etc/passwd']), ('no-path', ['--leaves-out']), ('two-paths', ['--leaves-out', '/etc/passwd', '/bin']),
                    ('other-order', ['/etc/passwd', '--leaves-out']), ('twice', ['--leaves-out', '/bin', '--leaves-out', '/bin']),
                    ('with-another', ['--check', '--leaves-out', '/bin'])]:
    out = ask(*words)
    row('I-ask-' + name, [] if out.returncode == 2 else ['exit %d' % out.returncode], ' '.join(words) + ' ends with 2')

row('I-ask-rule', wrong(0, ['/etc/sudoers.d/pax-setup']), "the install stick's own sudo rule: 0")
row('I-ask-copied', wrong(1, ['/etc/passwd', '/bin/pax-install', '/etc/sudoers.d/pax-setup.local', '/etc/sudoers.d/wheel', '/runner', '/var/log/other', '/no/such/path']),
    'what an install copies, whether it is here or not: 1')
row('I-ask-relative', wrong(2, ['', '.', 'etc/sudoers.d/pax-setup', './run/x', 'run/x']), 'a path that does not begin at the top: 2')
row('I-ask-dots', wrong(2, ['/etc/../run/x', '/run/../etc/passwd', '/..', '/run/..', '/run/./x', '/.', '/etc/sudoers.d/../sudoers.d/pax-setup']),
    'a path with .. or . for a name: 2, also where both readings agree')
row('I-ask-spelling', wrong(2, ['//run/x', '/run//x', '/run/', '/etc/sudoers.d/pax-setup/', '/run/a\nb', '/run/a\rb']),
    'a path that the walk never spells so: 2')
# The directory is carried, and nothing in it.
kept = ['/dev', '/proc', '/sys', '/tmp', '/run', '/var/run', '/mnt/target', '/usr/share/pax-install']
row('I-ask-contents', wrong(1, kept) + wrong(0, [d + '/x' for d in kept] + [d + '/x/y' for d in kept]), 'a directory whose contents are left out: 1 itself, 0 for what is in it')
row('I-ask-below', wrong(0, ['/Trash', '/Trash/files/x', '/var/lib/dhcp', '/var/lib/dhcp/pax.lease', '/.cache', '/.cache/a/b', '/var/log/btmp', '/var/log/kern.log.3']),
    'a path that is left out whole, and what is below it: 0')
# The ten directories in which something left out may appear (holds_left_out): each is copied itself.
ten = {'/': ('/.sh_history', '/other'), '/etc': ('/etc/resolv.conf', '/etc/other'),
       '/etc/burrowd': ('/etc/burrowd/ssh_host_ed25519_key', '/etc/burrowd/other'), '/etc/sudoers.d': ('/etc/sudoers.d/pax-setup', '/etc/sudoers.d/other'),
       '/run': ('/run/other', None), '/tmp': ('/tmp/other', None), '/var': (None, '/var/other'), '/var/lib': ('/var/lib/dhcp', '/var/lib/other'),
       '/var/log': ('/var/log/sudo.log', '/var/log/other'), '/var/run': ('/var/run/utmp', None)}
for path, (out, copied) in ten.items():
    row('I-ask-dir-' + (path.strip('/').replace('/', '-') or 'top'), wrong(1, [p for p in (path, copied) if p]) + wrong(0, [p for p in (out,) if p]),
        path + ' is copied' + (', ' + copied + ' too' if copied else '') + (', ' + out + ' is not' if out else ''))

# The answers against the walk itself, path by path.
tree = work / 'tree'
for path in [d + '/x/y' for d in kept] + [p for pair in ten.values() for p in pair if p and p not in ('/Trash', '/var/lib/dhcp')] + [
        '/Trash/files/x', '/var/lib/dhcp/pax.lease', '/etc/passwd', '/bin/tool', '/home/pax/.sh_history', '/runner/x', '/etc/resolv.conf.d/x', '/var/libx/x',
        '/var/log/wtmp', '/var/log/boot.log.1', '/var/log/boot.logs/x', '/etc/burrowd/ssh_host_ed25519_key.pub']:
    at = tree / path.lstrip('/')
    at.parent.mkdir(parents=True, exist_ok=True)
    at.write_text('x\n')
out = subprocess.run([snapshot, tree, work / 'copy', work / 'attrs'], capture_output=True, text=True)
assert out.returncode == 0, (out.stdout, out.stderr)
copied = {shlex.split(line)[0] for line in (work / 'attrs').read_text().splitlines()}
here = ['/'] + ['/' + str(p.relative_to(tree)) for p in sorted(tree.rglob('*'))]
bad = [p for p in here if ask('--leaves-out', p).returncode != (1 if p in copied else 0)]
row('I-ask-agrees', bad if 20 < len(copied) < len(here) - 20 else ['%d of %d copied' % (len(copied), len(here))],
    'of %d paths the walk copies %d, and the answer is the same for each' % (len(here), len(copied)))


def no_opening():
    """From here on a system call that opens a file ends the process (SIGSYS); x86-64 Linux. With close_fds Python itself would open one after this."""
    steps = [(0x20, 0, 0, 0)] + [(0x15, 0, 1, n) if k == 0 else (0x06, 0, 0, 0x80000000) for n in (2, 85, 257, 437) for k in (0, 1)] + [(0x06, 0, 0, 0x7fff0000)]
    code = ctypes.create_string_buffer(b''.join(struct.pack('=HBBI', *s) for s in steps))
    rule = ctypes.create_string_buffer(struct.pack('@HP', len(steps), ctypes.addressof(code)))
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) or libc.prctl(22, 2, rule, 0, 0):
        os._exit(99)


assert platform.machine() == 'x86_64', platform.machine()
bad = ['%s: %d' % (p, got) for p, want in [('/etc/sudoers.d/pax-setup', 0), ('/etc/passwd', 1), ('etc', 2)]
       if (got := ask('--leaves-out', p, preexec_fn=no_opening, close_fds=False).returncode) != want]
# The same program without the question does open files, so the trap is there.
trapped = ask('--check', preexec_fn=no_opening, close_fds=False).returncode
row('I-ask-opens-nothing', bad + ([] if trapped == -31 else ['--check was not stopped: %d' % trapped]), 'the answer is given where opening a file ends the program, and --check is ended there')
# No rights: another number, no group, no environment, a directory it cannot read.
if os.getuid() == 0:
    shut = work / 'shut'
    shut.mkdir(mode=0o700)
    program = Path('/tmp/leaves-out-%d' % os.getpid())
    shutil.copy(installer, program)
    program.chmod(0o755)
    try:
        bad = [p for p, want in [('/etc/sudoers.d/pax-setup', 0), ('/etc/passwd', 1)]
               if subprocess.run([program, '--leaves-out', p], cwd=shut, env={}, user=65534, group=65534, extra_groups=[], capture_output=True).returncode != want]
    finally:
        program.unlink()
    row('I-ask-no-rights', bad, 'the same answers for number 65534 with no group and no environment, in a directory that is closed to it')
else:
    bad = [p for p, want in [('/etc/sudoers.d/pax-setup', 0), ('/etc/passwd', 1)] if ask('--leaves-out', p, env={}).returncode != want]
    row('I-ask-no-rights', bad, 'the same answers for number %d with no environment' % os.getuid())
sys.exit('failed: ' + ', '.join(failed) if failed else 0)
