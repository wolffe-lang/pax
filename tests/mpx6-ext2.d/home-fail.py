#!/usr/bin/env python3
"""#599: a /home that cannot be mounted must fail where programs and people can see it, never be replaced by memory.

    home-fail.py REPO KERNEL WORK [--firmware bios|uefi] [--auth DIR] [--init FILE]
    home-fail.py --selftest

KERNEL is the console kernel (tools/build-kernel's kmain_console.elf). Each row is a boot, or a part of one, of an
initramfs made here. A disk, when the row has one, is a fresh 32 MiB ext2 volume labelled pax-home, made by mke2fs
and checked clean by e2fsck -fn. A present disk that fails is made deterministically: QEMU's blkdebug answers every
read of the group descriptor block (sector 8, which only the mount reads; the disk's own probe reads block 0) with
EIO, so no host timing decides it.

The probe boots run homeprobe (built here, static) from /etc/pax-run: it prints, on the serial line, /proc/pax-fstab's
lines, a create and a mkdir below /home (a scripted writer, run before any login) and a listing of /. The login boots
are an installed system's console: /etc/pax-run is /bin/login (tools/mkauth's, or --auth's), which as pid 1 execs
/bin/init (tools/mkinit's, or --init), which starts login in a session of its own; every account's shell is homesh
(built here, static: a stand-in that reports the session it was given and answers one command a line, as mpx6-usb's
refusal-shell does), and the rows type at the console through COM1. Passwords are made at run time and hashed by
mkshadow (tools/mkauth's); none is written to a log or a result.

The visible line: for a required /home that did not mount, the kernel prints, before the first program, a line that
starts `fstab: /home is not mounted (`, and login prints it again at an affected login. Its wording is its own
change; SAID below is this file's copy of the start, so a new wording changes that one line here too.

Rows predicted RED on the unchanged kernel, then green (the reasons a verdict may carry are in brackets):
  HOME-present-bad          `/dev/vda /home ext2 defaults`, the disk present, its descriptors unreadable (EIO):
                            /proc/pax-fstab says `/home /dev/vda failed vda -5` [status]; the create and the mkdir
                            below /home fail with EIO (5), so nothing is written to memory in /home's place
                            [written]; the line is said [silent]
  HOME-present-bad-nofail   the same with nofail: a present device that fails is not an optional absence
  HOME-missing-required     no disk for that line: `/home /dev/vda absent`; create and mkdir fail with EIO; said
  HOME-usb-absent           `LABEL=pax-home /home ext2 defaults`, an xHCI controller and no disk: the line waits for
                            the USB disks and none brings it: `/home LABEL=pax-home absent`; EIO; said
  HOME-status               /home mounted, a required /mnt/x and an optional /mnt/y with no disk: one line each,
                            `/home /dev/vda mounted vda`, `/mnt/x /dev/vdb absent`, `/mnt/y /dev/vdc absent-optional`
  HOME-status-bound         29 `nofail` lines for disks that are not there: /proc/pax-fstab keeps the first 28
                            (kernel/fstab's STATUS_LINES), in order, `absent-optional` each, then `# 1 more lines,
                            not kept` [status]
  HOME-usb-late             `LABEL=pax-home /home ...` on a USB disk, mounted once the USB disks are attached:
                            `/home LABEL=pax-home mounted sda` [status]; the create lands on the disk [lost, refused]
                            and nothing is said [said]: no guard is left from before the disk came
  M12-login                 /home failed, pax refused. Root uses mount /dev/vdb /home, pax logs in, writes a
                            file there and leaves. Root unmounts /home; pax is refused again. The boot record
                            still describes the original failure throughout. No reboot. [session, place, lost]
  HOME-login-refused        /home failed and root able to log in: pax (home /home/pax) authenticates normally, is
                            told the line [label] and gets no session [session]: `login:` again
  HOME-recovery-session     /home failed and no account outside /home able to log in (root locked, pax in group sudo
                            with a password): pax authenticates normally and gets a labelled session: the line said
                            after the password [label], at / with HOME=/ [place], its own ids, uid and gid 1000,
                            groups 27 and 1000 [ids], no more rights: EACCES in / and /etc [rights], EIO at and
                            below its home [written], /tmp writable [usable]; root's try refused [setup]
  HOME-recovery-quiet       the same with `quiet` on the kernel command line
  HOME-recovery-sudo-other  HOME-recovery-session's machine plus lobo, an ordinary account (not in sudo) whose home
                            /var/lobo is outside /home, with a password: lobo cannot repair the machine, so pax (in
                            sudo) still gets the labelled session at / [label, place, session, ...as above]
  HOME-refused-sudo-other   the same machine with admin instead, a second sudo member whose home /var/admin is
                            outside /home, with a password: admin can repair it, so pax is told the line [label] and
                            refused [session]; admin then logs in [repairer]
  HOME-guard-ops            present-bad's /home, the archive's /home/kept/{a,b,c} and /home/kept/empty/: homeprobe
                            `ops` asks every call that changes the tree below /home, each by its own route (a name
                            below it; `..`; a symbolic link in /tmp to /home; a descriptor of /home for openat and
                            mkdirat; fchdir there and a relative name): open for writing, O_TRUNC, truncate, chmod,
                            chown, utimensat, unlink, rmdir, rename out and in, link out and in, symlink, mkfifo, a
                            socket's bind, a create and a stat: EIO each; /home itself lists empty (`.` and `..`),
                            chmod, chown and utimensat of it EIO, rmdir and rename of it EBUSY [ops]
  HOME-root-volume          `/` on a disk (root=/dev/vdb rw: an ext2 image made by mke2fs -d holding homeprobe and
                            the table), /home's disk present and failing: as HOME-present-bad, and debugfs finds no
                            probe-written or probe-dir in the root image's /home: nothing put on the system disk
                            [system-disk]
  MOUNT-gd-eio              a read error (blkdebug EIO) on the descriptor block: the kernel's line for the failed
                            mount says `not mounted, -5`, the disk's error, never a malformed volume's -22 [errno]
  MOUNT-root-eio            the same on the root inode's block (found by debugfs `imap <2>`)
  MOUNT-jsb-eio             an ext3 volume, the same on its journal's superblock (debugfs `bmap <8> 0`)
  MOUNT-jind-eio            an ext3 volume, the same on its journal's indirect block (debugfs `stat <8>`'s IND)
Controls, green before and after (what must not change):
  MOUNT-gd-bad              every read good, group 0's inode table set to 0 (debugfs `set_bg`): still -22
  MOUNT-root-bad            every read good, inode 2 made a regular file (debugfs `sif`): still -22
  MOUNT-jsb-bad             ext3, every read good, the journal superblock's magic zeroed (debugfs `zap_block`): -22
  MOUNT-jind-bad            ext3, every read good, the indirect block's first pointer 0xffffffff: still -22
  HOME-root-shell           /home failed: root reaches a shell at the console (homesh as a run-list command after
                            homeprobe: uid 0, a create in /root and in /tmp, a listing of / with home) [console], and
                            through login with its password (uid 0 at /root with HOME=/root, the same) [login]
  HOME-mounted              a good disk: the create lands on the disk (debugfs reads it back), the mkdir succeeds
  HOME-optional-unguarded   `nofail` and no disk (the diskless playground): create and mkdir succeed, in memory,
                            and nothing is said, exactly as before
  HOME-unconfigured         no /home line, no disk: create and mkdir succeed
  HOME-other-fails          HOME-status's boot: /home's create lands on its disk
  HOME-ls-root              HOME-present-bad's boot: a listing of / succeeds and shows home
  HOME-recovery-mount       HOME-guard-ops's boot, after its calls: mount(2) of a good disk (vdb) over the failed
                            /home answers 0 [mount] and a create below /home then lands on that disk (debugfs reads
                            it back) [lost]: the guard never stops a repair mount, and the mount ends it
Each prints `PASS <row>: {json}` or `FAIL <row>: {json}`, its reasons in `why` (`setup`: the row could not be run).
Exit 0 when every row passed, 1 otherwise. --selftest (no QEMU, no kernel) runs the judges on transcripts written
here, and the login rows' console on two FIFOs against a child that plays login; on a host with `cc`, homesh too.
"""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import select
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
EIO, EACCES = 5, 13
SAID = 'fstab: %s is not mounted ('
GD_READ = ('[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "8"\nimmediately = "off"\n')
# The MOUNT rows: (row, file system, how the block to fail is found or None, the debugfs -w damage or None, errno).
# A find is a debugfs request and the pattern its answer's block number is read with; a damage names the block it
# needs by the find of the same structure ({block}).
FIND = {'gd': None, 'root': ('imap <2>', r'located at block (\d+)'), 'jsb': ('bmap <8> 0', r'^(\d+)$'),
        'jind': ('stat <8>', r'\(IND\):(\d+)')}
MOUNT_ROWS = [('MOUNT-gd-eio', 'ext2', 'gd', None, 5), ('MOUNT-root-eio', 'ext2', 'root', None, 5),
              ('MOUNT-jsb-eio', 'ext3', 'jsb', None, 5), ('MOUNT-jind-eio', 'ext3', 'jind', None, 5),
              ('MOUNT-gd-bad', 'ext2', None, 'set_bg 0 inode_table 0', 22),
              ('MOUNT-root-bad', 'ext2', None, 'sif <2> mode 0100644', 22),
              ('MOUNT-jsb-bad', 'ext3', 'jsb', 'zap_block -o 0 -l 4 -p 0 {block}', 22),
              ('MOUNT-jind-bad', 'ext3', 'jind', 'zap_block -o 0 -l 4 -p 255 {block}', 22)]


def rule_at(block, bs=4096):
    """GD_READ moved to the first sector of `block` (4 KiB blocks: 8 sectors a block)."""
    return GD_READ.replace('sector = "8"', 'sector = "%d"' % (block * bs // 512))


def find_block(image, what, log=None):
    """The block debugfs names for structure `what` (FIND) on `image`: an int, or an AssertionError with its words."""
    if FIND[what] is None:
        return 1  # the descriptor table follows the superblock's block 0 (4 KiB blocks)
    req, pattern = FIND[what]
    p = run(['debugfs', '-R', req, image], log)
    m = re.search(pattern, p.stdout.decode(errors='replace'), re.M)
    assert p.returncode == 0 and m, ('debugfs ' + req, p.shown.decode(errors='replace')[-300:])
    return int(m[1])


# HOME-guard-ops: what each of homeprobe's `ops` answers when /home's required mount failed (its errno; 0 for the
# probe's own setup in /tmp, opening /home itself and entering it); `ls-home` also lists 2 entries, `.` and `..`.
EBUSY = 16
OPS_WANT = {'src': 0, 'src2': 0, 'tmp-link': 0, 'open-write': EIO, 'open-trunc': EIO, 'truncate': EIO, 'chmod': EIO,
            'chown': EIO, 'utimes': EIO, 'unlink': EIO, 'rmdir': EIO, 'rename-out': EIO, 'rename-in': EIO,
            'link-in': EIO, 'link-out': EIO, 'symlink': EIO, 'mkfifo': EIO, 'bind': EIO, 'dotdot-tmp': EIO,
            'dotdot-home': EIO, 'via-link': EIO, 'stat-below': EIO, 'dirfd': 0, 'openat': EIO, 'mkdirat': EIO,
            'fchdir': 0, 'fchdir-create': EIO, 'fchdir-back': 0, 'ls-home': 0, 'chmod-point': EIO, 'chown-point': EIO,
            'utimes-point': EIO, 'rmdir-point': EBUSY, 'rename-point': EBUSY}
KEPT = ('a', 'b', 'c')  # the archive's /home/kept/ files, beside /home/kept/empty/
# HOME-root-volume's boot entry: `/` is the second disk (vdb), read-write; the initramfs stays Limine's module.
ROOT_CONF = ('timeout: 0\nquiet: yes\n\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
             '    cmdline: root=/dev/vdb rw\n    module_path: boot():/boot/initramfs.cpio\n')
ROOT_SAID = r'^root: /dev/vdb \(vdb\) on /: '


def judge_ops(probe):
    """HOME-guard-ops: each op as OPS_WANT has it, /home listed with 2 entries, no rename of /home to undo: (reasons,
    the ops that differ with what they answered)."""
    ops = probe['ops']
    wrong = {}
    for name, want in OPS_WANT.items():
        got = fields(ops.get(name, '')).get('errno')
        if got != str(want):
            wrong[name] = got
    if fields(ops.get('ls-home', '')).get('entries') != '2':
        wrong['ls-home entries'] = fields(ops.get('ls-home', '')).get('entries')
    if 'rename-point-back' in ops:
        wrong['rename-point-back'] = fields(ops['rename-point-back']).get('errno')
    return ({'ops'} if wrong else set()), wrong


def judge_repair(probe, landed):
    """HOME-recovery-mount: the mount over /home answered 0, the create after it 0, and it is on that disk."""
    ops = probe['ops']
    why = set()
    if fields(ops.get('mount', '')).get('errno') != '0':
        why.add('mount')
    if fields(ops.get('create-after-mount', '')).get('errno') != '0' or landed is not True:
        why.add('lost')
    return why


BOUND = 28  # kernel/fstab's STATUS_LINES
BOUND_FSTAB = ''.join('/dev/vdq\t/mnt/p%d\text2\tdefaults,nofail\t0\t0\n' % i for i in range(BOUND + 1))


def judge_bound(probe):
    """The table at its bound: the first BOUND lines in order, then the count of the one not kept."""
    want = ['/mnt/p%d /dev/vdq absent-optional' % i for i in range(BOUND)] + ['# 1 more lines, not kept']
    return set() if probe['fstab-lines'] == want else {'status'}


def judge_errno(probe, want, point='/home'):
    """The kernel's line for the failed mount says -`want`."""
    line = 'fstab: /dev/vda on %s: not mounted, -%d' % (point, want)
    return set() if line in probe['fstab-log'] else {'errno'}
HOME_LINE = '/dev/vda\t/home\text2\tdefaults\t0\t2\n'
NOFAIL_LINE = '/dev/vda\t/home\text2\tdefaults,nofail\t0\t2\n'
LABEL_LINE = 'LABEL=pax-home\t/home\text2\tdefaults\t0\t2\n'
OTHER = HOME_LINE + '/dev/vdb\t/mnt/x\text2\tdefaults\t0\t2\n/dev/vdc\t/mnt/y\text2\tdefaults,nofail\t0\t2\n'
PASSWD = 'root:x:0:0:root:/root:/bin/homesh\npax:x:1000:1000:pax:/home/pax:/bin/homesh\n'
GROUP = 'root:x:0:\nsudo:x:27:pax\npax:x:1000:\n'
ROOT_CMDS = ('create /root/session-written', 'create /tmp/session-written', 'ls /')
PAX_CMDS = ('create /home/pax/session-written', 'stat /home/pax', 'create /etc/session-written',
            'create /session-written', 'create /tmp/session-written')
PROMPT = r'^\S+ login: '  # `HOST login: ` at a line's start; never login's own `login: <why>` lines
REPO = WORK = KERNEL = None
ARGS = None
SECRETS = []
results = []


class RowError(Exception):
    pass


def run(argv, log=None, data=None):
    """argv run, its stdout and stderr apart: a container engine (tools/e2fs) forwards the two in no fixed order, so
    debugfs's banner can come before or after what it was asked to read. `p.shown`, both (stdout, then stderr after
    a marker line), is for a failure's words and the log."""
    argv = [str(x) for x in argv]
    if argv[0] in ('mke2fs', 'e2fsck', 'debugfs') and os.environ.get('PAX_E2FS_NATIVE') != '1':
        argv = [str(REPO / 'tools/e2fs'), str(Path(argv[-1]).parent), *argv]
    p = subprocess.run(argv, input=data, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)  # PLANT: merged again
    p.shown = p.stdout + (b'\n--- stderr ---\n' + p.stderr if p.stderr else b'')
    if log:
        (WORK / log).write_bytes(p.shown)
    return p


def disk(name, fstype='ext2'):
    path = WORK / (name + '.img')
    with path.open('wb') as f:
        f.truncate(32 << 20)
    p = run(['mke2fs', '-q', '-F', '-t', fstype, '-b', '4096', '-L', 'pax-home', path], name + '.mke2fs.log')
    assert p.returncode == 0, ('mke2fs', p.shown[-300:])
    p = run(['e2fsck', '-fn', path], name + '.fresh.log')
    assert p.returncode == 0, ('e2fsck -fn on the fresh disk', p.shown[-300:])
    return path


def usb(image=None):
    """QEMU's xHCI, with `image` as a USB mass-storage disk on it (sda) when one is given."""
    args = ['-device', 'qemu-xhci,id=xh']
    if image is not None:
        args += ['-drive', 'file=%s,if=none,id=u0,format=raw' % image, '-device', 'usb-storage,bus=xh.0,drive=u0']
    return args


def kept_files(d):
    """HOME-guard-ops's archive entries below /home: /home/kept/ with KEPT's files (one line each) and empty/."""
    out = ['/home/kept/:755', '/home/kept/empty/:755']
    for k in KEPT:
        (d / ('kept-' + k)).write_text(k + '\n')
        out.append('/home/kept/%s=%s:644' % (k, d / ('kept-' + k)))
    return out


def root_image(name, fstab, runlist):
    """An ext2 image that is `/` (HOME-root-volume): mke2fs -d of a tree made under WORK (tools/e2fs reaches it
    there), holding /bin/homeprobe, /etc/fstab, /etc/pax-run, /home, /tmp and /root; e2fsck -fn clean."""
    tree = WORK / (name + '-tree')
    for part, mode in (('bin', 0o755), ('etc', 0o755), ('home', 0o755), ('tmp', 0o1777), ('root', 0o700)):
        (tree / part).mkdir(parents=True)
        os.chmod(tree / part, mode)
    probe = WORK / 'homeprobe'
    shutil.copyfile(probe, tree / 'bin/homeprobe')
    os.chmod(tree / 'bin/homeprobe', 0o755)
    (tree / 'etc/fstab').write_text(fstab)
    (tree / 'etc/pax-run').write_text(runlist)
    path = WORK / (name + '.img')
    with path.open('wb') as f:
        f.truncate(32 << 20)
    p = run(['mke2fs', '-q', '-F', '-t', 'ext2', '-b', '4096', '-L', 'pax-root', '-E', 'root_owner=0:0', '-d', tree,
             path], name + '.mke2fs.log')
    assert p.returncode == 0, ('mke2fs -d', p.shown[-300:])
    p = run(['e2fsck', '-fn', path], name + '.fresh.log')
    assert p.returncode == 0, ('e2fsck -fn on the root image', p.shown[-300:])
    return path


def found_in(image, directory, names, log=None):
    """Which of `names` debugfs's `ls -l DIRECTORY` of `image` lists (a name ends its line)."""
    p = run(['debugfs', '-R', 'ls -l ' + directory, image], log)
    text = p.stdout.decode(errors='replace')
    # The listing is stdout's: `.` must be in it, so a listing that went elsewhere cannot read as "nothing found".
    assert (p.returncode == 0 and b'File not found' not in p.shown and re.search(r'\s\.[ \t]*$', text, re.M)), \
        ('debugfs ls -l ' + directory, p.shown.decode(errors='replace')[-300:])
    return [n for n in names if re.search(r'\s%s[ \t]*$' % re.escape(n), text, re.M)]


def fields(text):
    """`k=v k=v ...` as a dict (words without `=` left out)."""
    return dict(w.split('=', 1) for w in text.split() if '=' in w)


def parse_probe(text):
    """homeprobe's PROBE lines as a dict (key: the word after PROBE, value: the rest; `ops`: each `PROBE op NAME
    ...` by its name); every `fstab:` line; the whole text."""
    probe = {'fstab-lines': [], 'ops': {}, 'text': text}
    for line in text.splitlines():
        m = re.match(r'PROBE (\S+) ?(.*)$', line)
        if m and m[1] == 'fstab-line':
            probe['fstab-lines'].append(m[2])
        elif m and m[1] == 'op':
            name, _, rest = m[2].partition(' ')
            probe['ops'][name] = rest
        elif m:
            probe[m[1]] = m[2]
    probe['fstab-log'] = [l for l in text.splitlines() if l.startswith('fstab:')]
    return probe


def parse_sh(text):
    """homesh's lines: `start` (its fields), and each answer by its command (`create PATH`: its fields)."""
    sh = {}
    for line in text.splitlines():
        m = re.match(r'SH start (.*)$', line)
        if m:
            sh['start'] = fields(m[1])
            continue
        m = re.match(r'SH (create|mkdir|stat|ls) (\S+) (errno=.*)$', line)
        if m:
            sh[m[1] + ' ' + m[2]] = fields(m[3])
        elif line == 'SH exit':
            sh['exit'] = True
    return sh


def said(text, point='/home'):
    return any(SAID % point in line for line in text.splitlines())


def errno_of(probe, key):
    m = re.match(r'errno=(-?\d+)', probe.get(key, ''))
    return int(m[1]) if m else None


def verdict(row, why, **kw):
    r = {'case': row, 'pass': not why, 'why': sorted(why), **kw}
    text = json.dumps(r)
    for s in SECRETS:
        text = text.replace(s, '<password>')
    r = json.loads(text)
    results.append(r)
    print(('PASS ' if r['pass'] else 'FAIL ') + row + ': ' + text, flush=True)


def judge_guarded(probe, line):
    """A failed required /home: its status line, both writes refused with EIO, the line said."""
    why = set()
    if line not in probe['fstab-lines']:
        why.add('status')
    if errno_of(probe, 'create') != EIO or errno_of(probe, 'mkdir') != EIO:
        why.add('written')
    if not said(probe['text']):
        why.add('silent')
    return why


def judge_usable(probe, landed=None, line=None):
    """/home usable as before: create and mkdir succeed (and land on the disk when there is one), nothing said of
    /home, and its status line when one is asked for."""
    why = set()
    if errno_of(probe, 'create') != 0 or errno_of(probe, 'mkdir') != 0:
        why.add('refused')
    if landed is False:
        why.add('lost')
    if said(probe['text']):
        why.add('said')
    if line is not None and line not in probe['fstab-lines']:
        why.add('status')
    return why


def judge_root_console(sh):
    """The console's root shell (homesh report, a run-list command): root, its creates, a listing with home."""
    s = sh.get('start') or {}
    ok = (s.get('uid'), s.get('euid')) == ('0', '0') and sh.get('exit') is True
    for c in ('create /root/console-written', 'create /tmp/console-written'):
        ok = ok and (sh.get(c) or {}).get('errno') == '0'
    ls = sh.get('ls /') or {}
    ok = ok and ls.get('errno') == '0' and ls.get('home') == '1'
    return set() if ok else {'console'}


def judge_root_login(root):
    """Root through login: a shell, uid 0 at /root with HOME=/root, its creates, a listing with home."""
    s = root.get('start')
    if s is None:
        return {'login'}
    ok = (s.get('uid'), s.get('euid'), s.get('cwd'), s.get('home')) == ('0', '0', '/root', '/root')
    for c in ROOT_CMDS[:2]:
        ok = ok and (root.get(c) or {}).get('errno') == '0'
    ls = root.get('ls /') or {}
    ok = ok and ls.get('errno') == '0' and ls.get('home') == '1'
    return set() if ok else {'login'}


def judge_refused(pax):
    """An affected login while root can log in: told the line, no session."""
    why = set()
    if pax.get('start') is not None:
        why.add('session')
    if not said(pax.get('shown', '')):
        why.add('label')
    return why


def judge_recovery(out):
    """An affected login while no account outside /home can: a labelled session at / with HOME=/, the account's own
    ids and rights, EIO at and below its home, /tmp writable; root's own try refused."""
    why = set()
    if (out.get('root') or {}).get('start') is not None:
        why.add('setup')
    pax = out.get('pax') or {}
    if not said(pax.get('shown', '')):
        why.add('label')
    s = pax.get('start')
    if s is None:
        return why | {'session'}
    if s.get('cwd') != '/' or s.get('home') != '/':
        why.add('place')
    if (s.get('uid'), s.get('euid'), s.get('gid'), s.get('egid'), s.get('groups')) != ('1000',) * 4 + ('27,1000',):
        why.add('ids')

    def e(c):
        return (pax.get(c) or {}).get('errno')
    if e('create /home/pax/session-written') != str(EIO) or e('stat /home/pax') != str(EIO):
        why.add('written')
    if e('create /etc/session-written') != str(EACCES) or e('create /session-written') != str(EACCES):
        why.add('rights')
    if e('create /tmp/session-written') != '0':
        why.add('usable')
    return why


def boot(name, fstab, drives=(), rule=None, extra=(), runlist='/bin/homeprobe\n', files=(), conf=None):
    """One probe boot: its serial text, parsed (parse_probe). `files`: more of mkinitramfs's entries; `conf`: a
    Limine configuration instead of boot/limine-initramfs.conf."""
    d = WORK / name
    d.mkdir()
    (d / 'fstab').write_text(fstab)
    (d / 'pax-run').write_text(runlist)
    cpio, iso = d / 'initramfs.cpio', d / 'boot.iso'
    p = run([REPO / 'tools/mkinitramfs', cpio, '/bin/', '/etc/', '/home/', '/mnt/', '/mnt/x/', '/mnt/y/', '/root/:700',
             '/tmp/:1777', '/bin/homeprobe=%s:755' % (WORK / 'homeprobe'), '/bin/homesh=%s:755' % (WORK / 'homesh'),
             '/etc/pax-run=%s:644' % (d / 'pax-run'), '/etc/fstab=%s:644' % (d / 'fstab'), *files], name + '.cpio.log')
    assert p.returncode == 0, ('mkinitramfs', p.shown[-300:])
    p = run([REPO / 'tools/mkimage', '--conf', conf or REPO / 'boot/limine-initramfs.conf', '--add', cpio,
             'initramfs.cpio', KERNEL, iso], name + '.iso.log')
    assert p.returncode == 0, ('mkimage', p.shown[-300:])
    serial, sock = d / 'serial.txt', str(d / 'qmp.sock')
    serial.write_bytes(b'')
    cmd = [REPO / 'tools/qemu-run', '--accel', 'auto', '--firmware', ARGS.firmware, '--serial', serial,
           '--timeout', '300']
    for drive in drives:
        cmd += ['--drive', drive]
    cmd += [iso, '--', '-m', '512M', '-qmp', 'unix:%s,server=on,wait=off' % sock, *extra]
    if rule:
        cfg = d / 'blkdebug.cfg'
        cfg.write_text(rule)
        cmd += ['-set', 'drive.d0.file=blkdebug:%s:%s' % (cfg, drives[0])]
    q = subprocess.Popen([str(x) for x in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    quit_qmp = runpy.run_path(str(HERE.parent / 'mpx6-fsck.d/monitor.py'))['quit_qmp']
    start, ended = time.monotonic(), False
    try:
        while time.monotonic() - start < 240 and q.poll() is None:
            if b'\nhalt\n' in serial.read_bytes().replace(b'\r', b''):
                ended = True
                break
            time.sleep(0.5)
    finally:
        if q.poll() is None:
            try:
                quit_qmp(sock, str(d / 'qmp.log'))
            except Exception:
                q.kill()
        try:
            out, _ = q.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            q.kill()
            out, _ = q.communicate(timeout=60)
        (d / 'runner.log').write_bytes(out or b'')
    text = serial.read_text(errors='replace').replace('\r', '')
    if not ended and b'\nhalt\n' in serial.read_bytes().replace(b'\r', b''):
        ended = True
    assert ended and 'PROBE DONE' in text, ('no probe report and halt', text.strip().splitlines()[-6:])
    return parse_probe(text)


class Console:
    """A program's COM1 on two FIFOs (mpx5-init's console): the transcript read as it comes, a line typed a byte
    every 20 ms. `argv` is the program, given the FIFOs' paths by `make(out, into, monitor)`."""

    def __init__(self, d, make):
        self.out_fifo, self.in_fifo, self.mon = d / 'com1.out', d / 'com1.in', d / 'monitor'
        for f in (self.out_fifo, self.in_fifo):
            os.mkfifo(f, 0o600)
        self.rfd = os.open(self.out_fifo, os.O_RDWR | os.O_NONBLOCK)
        self.wfd = os.open(self.in_fifo, os.O_RDWR)
        self.log = open(d / 'serial.log', 'wb')
        self.runner = open(d / 'runner.log', 'wb')
        self.seen, self.cursor = b'', 0
        argv = make(self.out_fifo, self.in_fifo, self.mon)
        self.q = subprocess.Popen([str(x) for x in argv], stdin=subprocess.DEVNULL, stdout=self.runner,
                                  stderr=subprocess.STDOUT)

    def pump(self, wait=0.1):
        r, _, _ = select.select([self.rfd], [], [], wait)
        if not r:
            return
        try:
            data = os.read(self.rfd, 65536)
        except BlockingIOError:
            return
        if data:
            self.log.write(data)
            self.log.flush()
            self.seen += data.replace(b'\r', b'')

    def text(self, tail=600):
        return self.seen.decode(errors='replace')[-tail:]

    def wait(self, pattern, timeout=120):
        """The first match after the cursor; the cursor moves past it. None after `timeout` seconds or the
        program's end."""
        rx = re.compile(pattern.encode(), re.M)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            m = rx.search(self.seen, self.cursor)
            if m:
                self.cursor = m.end()
                return m
            if self.q.poll() is not None:
                self.pump(0.2)
                m = rx.search(self.seen, self.cursor)
                if m:
                    self.cursor = m.end()
                return m
            self.pump(0.1)
        return None

    def type(self, line):
        time.sleep(0.2)
        for ch in line.encode() + b'\r':
            os.write(self.wfd, bytes([ch]))
            time.sleep(0.02)

    def quit(self, *, qmp=True):
        # An immediate close after writing HMP quit can lose the request.
        # Require both the monitor acknowledgement and the runner's exit.
        try:
            if qmp:
                quit_qmp = runpy.run_path(str(HERE.parent / 'mpx6-fsck.d/monitor.py'))['quit_qmp']
                quit_qmp(str(self.mon), self.mon.parent / 'qmp.log')
            status = self.q.wait(timeout=30)
            if status:
                raise RowError('console runner exit %d' % status)
        finally:
            if self.q.poll() is None:
                self.q.terminate()
                self.q.wait(timeout=30)
            self.pump(0.2)
            self.log.close()
            self.runner.close()
            os.close(self.rfd)
            os.close(self.wfd)


def log_in(con, who, password, prompted=False):
    """`who` at `login:` with `password`: {'shown': what the console showed after the password, up to the shell's
    start line or the next `login:`; 'start': the start line's fields, or None when no shell started}, and whether
    the next `login:` was read."""
    if not prompted and not con.wait(PROMPT, 120):
        raise RowError('no login prompt for %s: %r' % (who, con.text(400)))
    con.type(who)
    if not con.wait(r'Password: ', 30):
        raise RowError('no Password: prompt for %s: %r' % (who, con.text(400)))
    at = con.cursor
    con.type(password)
    m = con.wait(r'^SH start ([^\n]*)\n|' + PROMPT, 120)
    if not m:
        raise RowError('%s: neither a shell nor login: again: %r' % (who, con.text(400)))
    shown = con.seen[at:m.start()].decode(errors='replace')
    if m.group(0).startswith(b'SH start'):
        return {'shown': shown, 'start': fields(m.group(1).decode(errors='replace'))}, False
    return {'shown': shown, 'start': None}, True


def ask(con, cmd, timeout=60):
    """One command to homesh: its answer's fields (errno=N ...), or None."""
    verb, path = cmd.split(' ', 1)
    con.type(cmd)
    m = con.wait(r'^SH %s %s (errno=[^\n]*)\n' % (verb, re.escape(path)), timeout)
    return fields(m.group(1).decode(errors='replace')) if m else None


def end_session(con):
    con.type('exit')
    if not con.wait(r'^SH exit\n', 30):
        raise RowError('the shell did not end: %r' % con.text(400))


def script_root_can(con, pw):
    """Root has a password: pax first (refused, or at the unchanged kernel a session), then root's session."""
    out = {}
    out['pax'], prompted = log_in(con, 'pax', pw['pax'])
    if out['pax']['start'] is not None:
        out['pax']['create /home/pax/session-written'] = ask(con, 'create /home/pax/session-written')
        end_session(con)
        prompted = False
    out['root'], _ = log_in(con, 'root', pw['root'], prompted)
    if out['root']['start'] is not None:
        for c in ROOT_CMDS:
            out['root'][c] = ask(con, c)
        end_session(con)
    return out


def script_no_root(con, pw):
    """Root locked: root's try with a password of no account (refused), then pax's session."""
    out = {}
    wrong = secrets.token_urlsafe(18)
    SECRETS.append(wrong)
    out['root'], prompted = log_in(con, 'root', wrong)
    if out['root']['start'] is not None:
        end_session(con)
        prompted = False
    out['pax'], _ = log_in(con, 'pax', pw['pax'], prompted)
    if out['pax']['start'] is not None:
        for c in PAX_CMDS:
            out['pax'][c] = ask(con, c)
        end_session(con)
    return out


def script_sudo_other(con, pw, other='admin'):
    """Root locked, a second sudo member outside /home: pax first (refused, or a session), then that member's
    session."""
    out = {}
    out['pax'], prompted = log_in(con, 'pax', pw['pax'])
    if out['pax']['start'] is not None:
        out['pax']['create /home/pax/session-written'] = ask(con, 'create /home/pax/session-written')
        end_session(con)
        prompted = False
    out['other'], _ = log_in(con, other, pw['other'], prompted)
    if out['other']['start'] is not None:
        end_session(con)
    return out


def judge_repairer(out):
    """HOME-refused-sudo-other: pax told and refused, and the repairer (uid 1001) logs in."""
    s = (out.get('other') or {}).get('start') or {}
    return judge_refused(out.get('pax') or {}) | (set() if s.get('uid') == '1001' else {'repairer'})


def script_repair(con, pw):
    out = {}
    prompted = False
    for stage in ('before', 'mount', 'after', 'umount', 'detached'):
        root = stage in ('mount', 'umount')
        account = 'root' if root else 'pax'
        reply, prompted = log_in(con, account, pw[account], prompted)
        out[stage] = reply
        if reply['start'] is None:
            continue
        if root:
            reply['history-before'] = ask(con, 'history /home')
            con.type(stage + ' /home')
            result = con.wait(r'^SH %s /home status=(-?\d+)\n' % stage)
            if not result:
                raise RowError('no command receipt for ' + stage)
            reply['status'] = int(result[1])
            reply['history-after'] = ask(con, 'history /home')
        elif stage == 'after':
            reply['write'] = ask(con, 'create /home/pax/after-repair')
        end_session(con)
    return out


def judge_login_repair(out, landed):
    why = set()
    for name in ('before', 'detached'):
        if judge_refused(out.get(name, {})):
            why.add(name)
    for name in ('mount', 'umount'):
        reply = out.get(name, {})
        if (reply.get('start') or {}).get('euid') != '0' or reply.get('status') != 0:
            why.add(name)
        if any((reply.get('history-'+k) or {}).get('errno') != '0' for k in ('before', 'after')):
            why.add('history')
    reply = out.get('after', {})
    shell = reply.get('start')
    if not shell or said(reply.get('shown', '')):
        why.add('session')
    if shell:
        if (shell.get('uid'), shell.get('euid'), shell.get('gid'), shell.get('egid'), shell.get('groups')) != ('1000',)*4 + ('27,1000',):
            why.add('ids')
        if (shell.get('cwd'), shell.get('home')) != ('/home/pax', '/home/pax'):
            why.add('place')
        if (reply.get('write') or {}).get('errno') != '0' or not landed:
            why.add('lost')
    return why


def login_repair():
    fresh = disk('repair-home')
    for cmd in ['mkdir /pax', 'sif /pax uid 1000', 'sif /pax gid 1000']:
        p = run(['debugfs', '-w', '-R', cmd, fresh])
        assert p.returncode == 0, p.shown
    assert run(['e2fsck', '-fn', fresh]).returncode == 0
    out = login_boot('login-repair', True, False, script_repair, repair=fresh)
    landed = found_in(fresh, '/pax', ['after-repair'], 'repair-readback.log') == ['after-repair']
    assert run(['e2fsck', '-fn', fresh], 'repair.fsck.log').returncode == 0
    verdict('M12-login', judge_login_repair(out, landed), landed=landed,
            sessions={key: {k: v for k, v in out[key].items() if k != 'shown'}
                      for key in ('before', 'mount', 'after', 'umount', 'detached')})


def login_boot(name, root_can, quiet, script, other=None, repair=None):
    """One boot of an installed system's console with /home's disk present and failing (GD_READ): the run list
    /bin/login, init its pid 1, every account's shell homesh; `script(con, passwords)` types at it. `other`: (NAME,
    in sudo) adds an account, uid and gid 1001, home /var/NAME (outside /home), with a password."""
    d = WORK / name
    d.mkdir()
    pw = {'pax': secrets.token_urlsafe(18)}
    lines = 'pax %s\n' % pw['pax']
    passwd, group, homes = PASSWD, GROUP, []
    if other:
        oname, osudo = other
        pw['other'] = secrets.token_urlsafe(18)
        lines += '%s %s\n' % (oname, pw['other'])
        passwd += '%s:x:1001:1001:%s:/var/%s:/bin/homesh\n' % (oname, oname, oname)
        group = group.replace('sudo:x:27:pax\n', 'sudo:x:27:pax,%s\n' % oname if osudo else 'sudo:x:27:pax\n')
        group += '%s:x:1001:\n' % oname
        homes = ['/var/%s/:750:1001:1001' % oname]
    if repair:
        homes += ['/bin/%s=%s:755' % (cmd, ARGS.commands / cmd) for cmd in ('mount', 'umount')]
    if root_can:
        pw['root'] = secrets.token_urlsafe(18)
        lines = 'root %s\n' % pw['root'] + lines
    else:
        lines = 'root !\n' + lines
    SECRETS.extend(pw.values())
    p = subprocess.run([str(ARGS.auth / 'mkshadow'), '--cost', '14', '8', '1'], input=lines.encode(),
                       capture_output=True, timeout=600)
    assert p.returncode == 0, ('mkshadow', p.returncode, p.stderr.decode(errors='replace')[-300:])
    shadow = d / 'shadow'
    shadow.write_bytes(p.stdout)
    os.chmod(shadow, 0o600)
    for f, text in (('passwd', passwd), ('group', group), ('fstab', HOME_LINE), ('pax-run', '/bin/login\n')):
        (d / f).write_text(text)
    cpio, iso = d / 'initramfs.cpio', d / 'boot.iso'
    p = run([REPO / 'tools/mkinitramfs', cpio, '/bin/', '/etc/', '/home/:755', '/home/pax/:750:1000:1000', '/root/:700',
             '/run/:755', '/tmp/:1777', '/var/:755', '/var/log/:755', '/var/run/:755', *homes,
             '/bin/login=%s:755' % (ARGS.auth / 'login'), '/bin/init=%s:755' % ARGS.init,
             '/bin/homesh=%s:755' % (WORK / 'homesh'), '/etc/pax-run=%s:644' % (d / 'pax-run'),
             '/etc/fstab=%s:644' % (d / 'fstab'), '/etc/passwd=%s:644' % (d / 'passwd'),
             '/etc/group=%s:644' % (d / 'group'), '/etc/shadow=%s:600' % shadow], name + '.cpio.log')
    assert p.returncode == 0, ('mkinitramfs', p.shown[-300:])
    conf = REPO / ('boot/limine-initramfs-quiet.conf' if quiet else 'boot/limine-initramfs.conf')
    p = run([REPO / 'tools/mkimage', '--conf', conf, '--add', cpio, 'initramfs.cpio', KERNEL, iso], name + '.iso.log')
    assert p.returncode == 0, ('mkimage', p.shown[-300:])
    image = disk(name)
    cfg = d / 'blkdebug.cfg'
    cfg.write_text(GD_READ)

    def make(out, into, mon):
        return [REPO / 'tools/qemu-run', '--firmware', ARGS.firmware, '--accel', 'auto', '--timeout', '600',
                '--serial', out, '--serial-input', into, '--drive', image, *(['--drive', repair] if repair else []), iso, '--',
                '-qmp', 'unix:%s,server=on,wait=off' % mon, '-m', '768M',
                '-set', 'drive.d0.file=blkdebug:%s:%s' % (cfg, image)]
    con = Console(d, make)
    try:
        out = script(con, pw)
        out['quiet'] = quiet
        first = re.search(PROMPT.encode(), con.seen, re.M)
        out['kernel-said'] = said(con.seen[:first.start() if first else len(con.seen)].decode(errors='replace'))
        return out
    finally:
        con.quit()


def row(name, body):
    try:
        body()
    except Exception as e:  # every failure is this row's FAIL, never a silent stop
        verdict(name, {'setup'}, error=repr(e)[:600])


def build(out):
    """homeprobe and homesh (static), and, unless given, login and mkshadow (tools/mkauth) and init (tools/mkinit).
    Every error is printed; the rows that need a missing program fail `setup` by name."""
    for prog in ('homeprobe', 'homesh'):
        p = subprocess.run(['cc', '-static', '-O2', '-Wall', '-Wextra', '-Werror', '-o', str(out / prog),
                            str(HERE / (prog + '.c'))], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print('home-fail: cc %s: exit %d %s' % (prog, p.returncode, p.stdout.decode(errors='replace')), flush=True)
    if ARGS.auth is None:
        ARGS.auth = out / 'auth'
        p = subprocess.run([str(REPO / 'tools/mkauth'), str(ARGS.auth), 'login', 'mkshadow'], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
        (out / 'mkauth.log').write_bytes(p.stdout)
        print('home-fail: tools/mkauth login mkshadow: exit %d' % p.returncode, flush=True)
        if p.returncode:
            print(p.stdout.decode(errors='replace')[-4000:], flush=True)
    if ARGS.init is None:
        p = subprocess.run([str(REPO / 'tools/mkinit'), str(out / 'init')], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT)
        (out / 'mkinit.log').write_bytes(p.stdout)
        print('home-fail: tools/mkinit: exit %d' % p.returncode, flush=True)
        if p.returncode:
            print(p.stdout.decode(errors='replace')[-4000:], flush=True)
        ARGS.init = out / 'init' / 'init'


def main():
    global REPO, WORK, KERNEL
    REPO, KERNEL, WORK = (Path(p).resolve() for p in (ARGS.repo, ARGS.kernel, ARGS.work))
    ARGS.auth = Path(ARGS.auth).resolve() if ARGS.auth else None
    ARGS.init = Path(ARGS.init).resolve() if ARGS.init else None
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    build(WORK)
    if ARGS.commands:
        ARGS.commands = Path(ARGS.commands).resolve()
    else:
        ARGS.commands = WORK / 'commands'
        p = run([REPO/'tools/mkmount', ARGS.commands], 'mkmount.log')
        assert p.returncode == 0, ('mkmount', p.shown[-500:])
    row('M12-login', login_repair)
    if ARGS.repair_only:
        (WORK / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
        return int(len(results) != 1 or not results[0]['pass'])
    for prog in ('homeprobe', 'homesh'):
        assert (WORK / prog).is_file(), 'cc ' + prog
    bad = {}

    def present_bad():
        bad['probe'] = boot('HOME-present-bad', HOME_LINE, [disk('present-bad')], GD_READ,
                            runlist='/bin/homeprobe\n/bin/homesh report\n')
        p = bad['probe']
        verdict('HOME-present-bad', judge_guarded(p, '/home /dev/vda failed vda -5'), create=errno_of(p, 'create'),
                mkdir=errno_of(p, 'mkdir'), lines=p['fstab-lines'], log=p['fstab-log'])
    row('HOME-present-bad', present_bad)

    def guarded(name, fstab, drives, rule, line, extra=()):
        p = boot(name, fstab, drives, rule, extra)
        verdict(name, judge_guarded(p, line), create=errno_of(p, 'create'), mkdir=errno_of(p, 'mkdir'),
                lines=p['fstab-lines'], log=p['fstab-log'])
    row('HOME-present-bad-nofail', lambda: guarded('HOME-present-bad-nofail', NOFAIL_LINE, [disk('present-bad-nofail')],
                                                   GD_READ, '/home /dev/vda failed vda -5'))
    row('HOME-missing-required', lambda: guarded('HOME-missing-required', HOME_LINE, [], None, '/home /dev/vda absent'))
    row('HOME-usb-absent', lambda: guarded('HOME-usb-absent', LABEL_LINE, [], None, '/home LABEL=pax-home absent',
                                           usb()))

    def ls_root():
        probe = bad['probe']
        ok = probe.get('ls-root', '').startswith('errno=0') and probe.get('ls-root', '').endswith('home=1')
        verdict('HOME-ls-root', set() if ok else {'refused'}, ls=probe.get('ls-root'))
    row('HOME-ls-root', ls_root)

    def usable(name, fstab, image=None, drives=(), extra=(), line=None):
        p = boot(name, fstab, drives, None, extra)
        landed = None
        if image is not None:
            r = run(['debugfs', '-R', 'cat /probe-written', image], name + '.debugfs.log')
            landed = r.returncode == 0 and r.stdout.endswith(b'x')
        verdict(name, judge_usable(p, landed, line), create=errno_of(p, 'create'), mkdir=errno_of(p, 'mkdir'),
                landed=landed, lines=p['fstab-lines'], log=p['fstab-log'])
        return p

    def mounted():
        image = disk('mounted')
        usable('HOME-mounted', HOME_LINE, image, [image])
    row('HOME-mounted', mounted)
    row('HOME-optional-unguarded', lambda: usable('HOME-optional-unguarded', NOFAIL_LINE))
    row('HOME-unconfigured', lambda: usable('HOME-unconfigured', '# no /home line\n'))
    seen = {}

    def other_fails():
        image = disk('other-fails')
        seen['probe'] = usable('HOME-other-fails', OTHER, image, [image])
    row('HOME-other-fails', other_fails)

    def status():
        probe = seen['probe']
        want = ['/home /dev/vda mounted vda', '/mnt/x /dev/vdb absent', '/mnt/y /dev/vdc absent-optional']
        missing = [w for w in want if w not in probe['fstab-lines']]
        verdict('HOME-status', {'status'} if missing else set(), missing=missing, lines=probe['fstab-lines'])
    row('HOME-status', status)

    def status_bound():
        p = boot('HOME-status-bound', BOUND_FSTAB, [])
        verdict('HOME-status-bound', judge_bound(p), lines=p['fstab-lines'])
    row('HOME-status-bound', status_bound)

    def usb_late():
        image = disk('usb-late')
        usable('HOME-usb-late', LABEL_LINE, image, extra=usb(image), line='/home LABEL=pax-home mounted sda')
    row('HOME-usb-late', usb_late)
    ops_seen = {}

    def guard_ops():
        failing, good = disk('guard-ops'), disk('repair')
        d = WORK / 'kept'
        d.mkdir()
        p = boot('HOME-guard-ops', HOME_LINE, [failing, good], GD_READ, runlist='/bin/homeprobe ops /dev/vdb\n',
                 files=kept_files(d))
        r = run(['debugfs', '-R', 'cat /after-mount', good], 'repair.debugfs.log')
        ops_seen.update(probe=p, landed=r.returncode == 0 and r.stdout.endswith(b'y'))
        why, wrong = judge_ops(p)
        verdict('HOME-guard-ops', why, wrong=wrong, ops=p['ops'], log=p['fstab-log'])
    row('HOME-guard-ops', guard_ops)

    def repair():
        p = ops_seen['probe']
        verdict('HOME-recovery-mount', judge_repair(p, ops_seen['landed']), mount=p['ops'].get('mount'),
                create=p['ops'].get('create-after-mount'), landed=ops_seen['landed'])
    row('HOME-recovery-mount', repair)

    def root_volume():
        home = disk('root-volume-home')
        root = root_image('root-volume-disk', HOME_LINE, '/bin/homeprobe\n')
        conf = WORK / 'root-volume.conf'
        conf.write_text(ROOT_CONF)
        p = boot('HOME-root-volume', HOME_LINE, [home, root], GD_READ, conf=conf)
        if not re.search(ROOT_SAID, p['text'], re.M):
            raise RowError('`/` is not vdb: %r' % [l for l in p['text'].splitlines() if l.startswith('root:')])
        landed = found_in(root, '/home', ['probe-written', 'probe-dir'], 'root-volume.debugfs.log')
        why = judge_guarded(p, '/home /dev/vda failed vda -5') | ({'system-disk'} if landed else set())
        verdict('HOME-root-volume', why, create=errno_of(p, 'create'), mkdir=errno_of(p, 'mkdir'), on_root=landed,
                lines=p['fstab-lines'], log=p['fstab-log'])
    row('HOME-root-volume', root_volume)

    def mount_row(name, fstype, what, damage, want):
        image = disk(name, fstype)
        block = find_block(image, what, name + '.find.log') if what else None
        if damage:
            r = run(['debugfs', '-w', '-R', damage.format(block=block), image], name + '.damage.log')
            assert r.returncode == 0, ('debugfs -w ' + damage, r.shown[-300:])
        rule = rule_at(block) if not damage else None
        p = boot(name, '/dev/vda\t/home\t%s\tdefaults\t0\t2\n' % fstype, [image], rule)
        verdict(name, judge_errno(p, want), block=block, sector=None if damage else block * 8, log=p['fstab-log'])
    for case in MOUNT_ROWS:
        row(case[0], lambda case=case: mount_row(*case))
    s1 = {}

    def login_refused():
        s1['out'] = login_boot('login-root-can', True, False, script_root_can)
        pax = s1['out']['pax']
        verdict('HOME-login-refused', judge_refused(pax), shell=pax['start'], shown=pax['shown'][-600:],
                create=pax.get('create /home/pax/session-written'))
    row('HOME-login-refused', login_refused)

    def root_shell():
        why = judge_root_console(parse_sh(bad['probe']['text'])) if 'probe' in bad else {'console'}
        root = s1['out']['root'] if 'out' in s1 else {}
        why |= judge_root_login(root)
        verdict('HOME-root-shell', why, console=parse_sh(bad['probe']['text']) if 'probe' in bad else None,
                login={k: v for k, v in root.items() if k != 'shown'})
    row('HOME-root-shell', root_shell)

    def recovery(name, quiet):
        out = login_boot(name, False, quiet, script_no_root)
        pax = out['pax']
        verdict(name, judge_recovery(out), root_shell=out['root']['start'], shell=pax['start'],
                shown=pax['shown'][-600:], answers={c: pax.get(c) for c in PAX_CMDS}, quiet=quiet,
                kernel_said=out['kernel-said'])
    row('HOME-recovery-session', lambda: recovery('HOME-recovery-session', False))
    row('HOME-recovery-quiet', lambda: recovery('HOME-recovery-quiet', True))

    def recovery_sudo_other():
        out = login_boot('login-sudo-other', False, False, script_no_root, other=('lobo', False))
        pax = out['pax']
        verdict('HOME-recovery-sudo-other', judge_recovery(out), root_shell=out['root']['start'], shell=pax['start'],
                shown=pax['shown'][-600:], answers={c: pax.get(c) for c in PAX_CMDS})
    row('HOME-recovery-sudo-other', recovery_sudo_other)

    def refused_sudo_other():
        out = login_boot('login-second-sudo', False, False, script_sudo_other, other=('admin', True))
        pax = out['pax']
        verdict('HOME-refused-sudo-other', judge_repairer(out), shell=pax['start'], shown=pax['shown'][-600:],
                create=pax.get('create /home/pax/session-written'), repairer=out['other']['start'])
    row('HOME-refused-sudo-other', refused_sudo_other)
    for img in WORK.glob('*.img'):
        img.unlink()
    (WORK / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    failed = [r['case'] for r in results if not r['pass']]
    print('home-fail: %d pass, %d fail' % (len(results) - len(failed), len(failed)), flush=True)
    return 1 if failed else 0


# --- the self-test: the judges on transcripts written here, the console on FIFOs, homesh's own lines ---------------

FAKE_LOGIN = r'''
import os, sys
out = os.open(sys.argv[1], os.O_WRONLY)
inp = open(sys.argv[2], 'rb', buffering=0)
label, mode = sys.argv[3], sys.argv[4]
def say(s):
    os.write(out, s.encode().replace(b'\n', b'\r\n'))
def line():
    b = b''
    while not b.endswith(b'\r'):
        c = inp.read(1)
        if not c:
            sys.exit(0)
        b += c
    return b[:-1].decode()
for turn in range(2):
    say('pax login: ')
    name = line()
    say(name + '\nPassword: ')
    if line() != 'right' or (mode == 'no-root' and name == 'root'):
        say('\nLogin incorrect\n')
        continue
    if mode in ('root-can', 'sudo-other') and name == 'pax':
        say('\n' + label + '\nLog in as root to repair it.\n')
        continue
    ids = 'uid=0 euid=0 gid=0 egid=0 groups=0 cwd=/root home=/root' if name == 'root' else \
        'uid=1001 euid=1001 gid=1001 egid=1001 groups=27,1001 cwd=/var/admin home=/var/admin' if name == 'admin' else \
        'uid=1000 euid=1000 gid=1000 egid=1000 groups=27,1000 cwd=/ home=/'
    say('\n' + (label + '\n' if name == 'pax' else '') + 'SH start argv0=-homesh ' + ids + '\n')
    while True:
        c = line()
        say(c + '\n')
        if c == 'exit':
            say('SH exit\n')
            break
        verb, path = c.split(' ', 1)
        e = 5 if path.startswith('/home') else 0 if name == 'root' else 13 if path.count('/') == 1 or \
            path.startswith('/etc') else 0
        say('SH %s %s errno=%d%s\n' % (verb, path, e, ' entries=11 home=1' if verb == 'ls' else ''))
'''


def selftest():
    global REPO
    REPO = HERE.parent.parent
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append('%s: got %r, want %r' % (name, got, want))
        print('selftest %s %s: %r' % ('ok' if got == want else 'BAD', name, got), flush=True)
    said_line = SAID % '/home' + '/dev/vda on vda: -5, an I/O error); nothing can be saved under /home until it is'
    trunk = parse_probe('fstab: /dev/vda on /home: not mounted, -5\nPROBE fstab errno=2\nPROBE create errno=0\n'
                        'PROBE mkdir errno=0\nPROBE ls-root errno=0 entries=9 home=1\nPROBE DONE\n')
    fixed = parse_probe(said_line + '\nPROBE fstab errno=0\nPROBE fstab-line /home /dev/vda failed vda -5\n'
                        'PROBE create errno=5\nPROBE mkdir errno=5\nPROBE ls-root errno=0 entries=9 home=1\n'
                        'PROBE DONE\n')
    check('guarded trunk', judge_guarded(trunk, '/home /dev/vda failed vda -5'), {'status', 'written', 'silent'})
    check('guarded fixed', judge_guarded(fixed, '/home /dev/vda failed vda -5'), set())
    check('guarded wrong line', judge_guarded(fixed, '/home /dev/vda absent'), {'status'})
    ok = parse_probe('PROBE fstab errno=0\nPROBE fstab-line /home LABEL=pax-home mounted sda\nPROBE create errno=0\n'
                     'PROBE mkdir errno=0\nPROBE DONE\n')
    check('usable trunk usb-late', judge_usable(parse_probe('PROBE fstab errno=2\nPROBE create errno=0\n'
                                                            'PROBE mkdir errno=0\n'), True,
                                                '/home LABEL=pax-home mounted sda'), {'status'})
    check('usable fixed usb-late', judge_usable(ok, True, '/home LABEL=pax-home mounted sda'), set())
    check('usable lost and said', judge_usable(parse_probe(said_line + '\nPROBE create errno=0\nPROBE mkdir errno=0\n'),
                                               False), {'lost', 'said'})
    check('usable refused', judge_usable(fixed), {'refused', 'said'})
    report = ('SH start argv0=/bin/homesh uid=0 euid=0 gid=0 egid=0 groups=0 cwd=/ home=/\n'
              'SH create /root/console-written errno=0\nSH create /tmp/console-written errno=0\n'
              'SH ls / errno=0 entries=11 home=1\nSH exit\n')
    check('root console', judge_root_console(parse_sh(fixed['text'] + report)), set())
    check('root console no exit', judge_root_console(parse_sh(report.replace('SH exit\n', ''))), {'console'})
    check('root console no home', judge_root_console(parse_sh(report.replace('home=1', 'home=0'))), {'console'})
    root = {'start': fields('argv0=-homesh uid=0 euid=0 gid=0 egid=0 groups=0 cwd=/root home=/root'),
            'create /root/session-written': {'errno': '0'}, 'create /tmp/session-written': {'errno': '0'},
            'ls /': {'errno': '0', 'entries': '11', 'home': '1'}}
    check('root login', judge_root_login(root), set())
    check('root login none', judge_root_login({'start': None}), {'login'})
    check('root login at /', judge_root_login(dict(root, start=dict(root['start'], cwd='/'))), {'login'})
    check('refused trunk', judge_refused({'shown': '\n', 'start': fields('uid=1000 cwd=/home/pax home=/home/pax')}),
          {'session', 'label'})
    check('refused fixed', judge_refused({'shown': '\n' + said_line + '\nLog in as root to repair it.\n',
                                          'start': None}), set())
    pax_trunk = {'shown': '\n', 'start': fields('argv0=-homesh uid=1000 euid=1000 gid=1000 egid=1000 groups=27,1000 '
                                                'cwd=/home/pax home=/home/pax'),
                 'create /home/pax/session-written': {'errno': '0'}, 'stat /home/pax': {'errno': '0'},
                 'create /etc/session-written': {'errno': '13'}, 'create /session-written': {'errno': '13'},
                 'create /tmp/session-written': {'errno': '0'}}
    refused = {'shown': said_line, 'start': None}
    repaired = {'before': refused, 'detached': refused,
                'after': dict(pax_trunk, write={'errno': '0'})}
    for key in ('mount', 'umount'):
        repaired[key] = {'start': root['start'], 'status': 0,
                         'history-before': {'errno': '0'}, 'history-after': {'errno': '0'}}
    check('repair login', judge_login_repair(repaired, True), set())
    check('repair lost', judge_login_repair(repaired, False), {'lost'})
    check('repair ignored', judge_login_repair(dict(repaired, after=refused), False), {'session'})
    check('repair not mounted', judge_login_repair(dict(repaired, mount=dict(repaired['mount'], status=1)), True), {'mount'})
    check('repair stale', judge_login_repair(dict(repaired, detached=pax_trunk), True), {'detached'})
    check('repair history', judge_login_repair(dict(repaired, mount=dict(repaired['mount'], **{'history-after': None})), True), {'history'})
    pax_fixed = dict(pax_trunk, shown='\nNo directory, logging in with HOME=/\n' + said_line + '\n',
                     start=dict(pax_trunk['start'], cwd='/', home='/'),
                     **{'create /home/pax/session-written': {'errno': '5'}, 'stat /home/pax': {'errno': '5'}})
    check('recovery trunk', judge_recovery({'root': {'start': None}, 'pax': pax_trunk}), {'label', 'place', 'written'})
    check('recovery fixed', judge_recovery({'root': {'start': None}, 'pax': pax_fixed}), set())
    check('recovery root got in', judge_recovery({'root': {'start': {}}, 'pax': pax_fixed}), {'setup'})
    check('recovery more rights', judge_recovery({'root': {'start': None}, 'pax': dict(
        pax_fixed, start=dict(pax_fixed['start'], euid='0'), **{'create /etc/session-written': {'errno': '0'}})}),
        {'ids', 'rights'})
    check('recovery no session', judge_recovery({'root': {'start': None}, 'pax': {'shown': said_line, 'start': None}}),
          {'session'})
    # The console's own machinery (FIFOs, the cursor, log_in, ask, end_session) against a child playing login.
    for mode, script in (('no-root', script_no_root), ('root-can', script_root_can), ('sudo-other', script_sudo_other)):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            con = Console(d, lambda out, into, mon: [sys.executable, '-I', '-c', FAKE_LOGIN, out, into, said_line,
                                                     mode])
            try:
                got = script(con, {'pax': 'right', 'root': 'right', 'other': 'right'})
            finally:
                con.quit(qmp=False)
            if mode == 'no-root':
                check('console root refused', got['root']['start'], None)
                check('console label', said(got['pax']['shown']), True)
                check('console recovery', judge_recovery(got), set())
            elif mode == 'root-can':
                check('console pax refused', judge_refused(got['pax']), set())
                check('console root login', judge_root_login(got['root']), set())
            else:
                check('console second sudo', judge_repairer(got), set())
                check('console second sudo none', judge_repairer({'pax': got['pax'], 'other': {'start': None}}),
                      {'repairer'})
            check('console %s: no password in the log' % mode, b'right' in (d / 'serial.log').read_bytes(), False)
    # The MOUNT rows' rule and judge, and (with native e2fsprogs: PAX_E2FS_NATIVE=1) every debugfs request and
    # damage they make, on a fresh ext3 volume of their own size.
    bound_text = ''.join('PROBE fstab-line /mnt/p%d /dev/vdq absent-optional\n' % i for i in range(BOUND))
    check('bound fixed', judge_bound(parse_probe(bound_text + 'PROBE fstab-line # 1 more lines, not kept\n')), set())
    check('bound trunk', judge_bound(parse_probe('PROBE fstab errno=2\n')), {'status'})
    kept29 = bound_text + 'PROBE fstab-line /mnt/p28 /dev/vdq absent-optional\n'
    check('bound kept 29', judge_bound(parse_probe(kept29)), {'status'})
    check('bound fstab fits a page', len(BOUND_FSTAB) < 4096, True)
    check('rule_at 1 is GD_READ', rule_at(1), GD_READ)
    check('rule_at 1234', 'sector = "9872"' in rule_at(1234), True)
    trunk_line = parse_probe('fstab: /dev/vda on /home: not mounted, -22\nPROBE DONE\n')
    check('errno trunk eio', judge_errno(trunk_line, 5), {'errno'})
    check('errno trunk bad', judge_errno(trunk_line, 22), set())
    check('errno fixed eio', judge_errno(parse_probe('fstab: /dev/vda on /home: not mounted, -5\n'), 5), set())
    # HOME-guard-ops and HOME-recovery-mount: transcripts in homeprobe.c's own formats (`PROBE op %s errno=%d`,
    # `PROBE op ls-home errno=%d entries=%d`), as the guarded kernel and as one with no guard would answer.
    def op_lines(answers, listed):
        return ''.join('PROBE op ls-home errno=0 entries=%d\n' % listed if k == 'ls-home' else
                       'PROBE op %s errno=%d\n' % (k, v) for k, v in answers)
    after = ('PROBE op mount errno=0\nPROBE op create-after-mount errno=0\n')
    guarded_ops = parse_probe('PROBE create errno=5\n' + op_lines(OPS_WANT.items(), 2) + after + 'PROBE DONE\n')
    check('ops parsed', (len(guarded_ops['ops']), guarded_ops['ops'].get('rmdir-point')),
          (len(OPS_WANT) + 2, 'errno=16'))
    check('ops guarded', judge_ops(guarded_ops), (set(), {}))
    open_ops = [(k, 0) for k in OPS_WANT]
    open_ops = [(k, 39 if k == 'rmdir-point' else v) for k, v in open_ops] + [('rename-point-back', 0)]
    got_why, got_wrong = judge_ops(parse_probe(op_lines(open_ops, 9) + after))
    check('ops unguarded', (got_why, sorted(got_wrong)),
          ({'ops'}, sorted([k for k, v in OPS_WANT.items() if v != 0] + ['ls-home entries', 'rename-point-back'])))
    check('ops none', judge_ops(parse_probe('PROBE DONE\n'))[0], {'ops'})
    check('repair', judge_repair(guarded_ops, True), set())
    check('repair not landed', judge_repair(guarded_ops, False), {'lost'})
    check('repair refused', judge_repair(parse_probe('PROBE op mount errno=16\nPROBE op create-after-mount errno=5\n'),
                                         False), {'mount', 'lost'})
    check('root conf', ('    cmdline: root=/dev/vdb rw\n' in ROOT_CONF, ROOT_CONF.count('module_path: ')), (True, 1))
    check('root said', bool(re.search(ROOT_SAID, 'x\nroot: /dev/vdb (vdb) on /: ext2, read-write, write-back\n', re.M)),
          True)
    if os.environ.get('PAX_E2FS_NATIVE') == '1' and shutil.which('mke2fs') and shutil.which('debugfs'):
        global WORK
        with tempfile.TemporaryDirectory() as t:
            WORK = Path(t)
            image = disk('st', 'ext3')
            found = {w: find_block(image, w) for w in FIND}
            check('debugfs finds', all(isinstance(v, int) and v > 1 for k, v in found.items() if k != 'gd'), True)
            print('selftest: blocks %s' % sorted(found.items()), flush=True)
            for name, fstype, what, damage, want in MOUNT_ROWS:
                if damage:
                    c = WORK / (name + '.img')
                    shutil.copyfile(image, c)
                    r = run(['debugfs', '-w', '-R', damage.format(block=found.get(what)), c])
                    check('damage ' + name, r.returncode, 0)
                    c.unlink()
            # HOME-root-volume's image and its check, on real mke2fs -d and debugfs output.
            (WORK / 'homeprobe').write_bytes(b'\x7fELF stand-in\n')
            root = root_image('st-root', HOME_LINE, '/bin/homeprobe\n')
            check('root image fresh', found_in(root, '/home', ['probe-written', 'probe-dir']), [])
            r = run(['debugfs', '-R', 'cat /etc/fstab', root])
            check('root image fstab', r.stdout.decode(errors='replace').endswith(HOME_LINE), True)
            r = run(['debugfs', '-w', '-R', 'mkdir /home/probe-dir', root])
            check('root image mkdir', r.returncode, 0)
            check('root image found', found_in(root, '/home', ['probe-written', 'probe-dir']), ['probe-dir'])
    else:
        print('selftest: debugfs rows not rehearsed here (needs PAX_E2FS_NATIVE=1 and e2fsprogs): the kit runs them',
              flush=True)
    # homesh's own lines, where it can be built (Linux with a C compiler): every command, parsed back.
    if shutil.which('cc') and sys.platform.startswith('linux'):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            p = subprocess.run(['cc', '-static', '-O2', '-Wall', '-Wextra', '-Werror', '-o', str(d / 'homesh'),
                                str(HERE / 'homesh.c')], capture_output=True)
            check('cc homesh', (p.returncode, p.stderr.decode(errors='replace')), (0, ''))
            p = subprocess.run(['cc', '-static', '-O2', '-Wall', '-Wextra', '-Werror', '-o', str(d / 'homeprobe'),
                                str(HERE / 'homeprobe.c')], capture_output=True)
            check('cc homeprobe', (p.returncode, p.stderr.decode(errors='replace')), (0, ''))
            cmds = 'create {0}/f\nstat {0}/f\nmkdir {0}/g\nls {0}\nstat {0}/none\ncreate {0}/none/f\nbogus\nexit\n'
            p = subprocess.run([str(d / 'homesh')], input=cmds.format(d).encode(), capture_output=True,
                               cwd=str(d), env={'HOME': str(d), 'PATH': '/usr/bin:/bin'})
            sh = parse_sh(p.stdout.decode())
            check('homesh exit', (p.returncode, sh.get('exit')), (0, True))
            check('homesh start', sorted(sh.get('start', {})), sorted(['argv0', 'uid', 'euid', 'gid', 'egid', 'groups',
                                                                       'cwd', 'home']))
            check('homesh cwd home', (sh['start'].get('cwd'), sh['start'].get('home')), (str(d), str(d)))
            check('homesh answers', [(sh.get(k) or {}).get('errno') for k in (
                'create %s/f' % d, 'stat %s/f' % d, 'mkdir %s/g' % d, 'ls %s' % d, 'stat %s/none' % d,
                'create %s/none/f' % d)], ['0', '0', '0', '0', '2', '2'])
            check('homesh ls', (sh.get('ls %s' % d) or {}).get('entries'), '6')  # . .. homesh homeprobe f g
            check('homesh bad', b'SH bad bogus' in p.stdout, True)
    else:
        print('selftest: homesh not built here (needs Linux and cc): the kit runs it', flush=True)
    print('home-fail selftest: %d bad' % len(fails), flush=True)
    for f in fails:
        print('  ' + f, flush=True)
    return 1 if fails else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        raise SystemExit(selftest())
    ap = argparse.ArgumentParser(description='#599 rows')
    ap.add_argument('repo')
    ap.add_argument('kernel')
    ap.add_argument('work')
    ap.add_argument('--firmware', default='bios', choices=('bios', 'uefi'))
    ap.add_argument('--commands', help='directory holding mount and umount from tools/mkmount')
    ap.add_argument('--repair-only', action='store_true', help='run only the repair login row')
    ap.add_argument('--auth', help="a directory with login and mkshadow (tools/mkauth's); built here when absent")
    ap.add_argument('--init', help="/bin/init (tools/mkinit's); built here when absent")
    ARGS = ap.parse_args()
    raise SystemExit(main())
