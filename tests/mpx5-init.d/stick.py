"""The install stick's own account at the console login (user/login/stick.lu): in without a password, and with the
screen, on a stick that was started to install and nowhere else. Each row that refuses is the same image, or the same
boot, with one thing other; "asked" means that login asked for a password as it does for anybody.

  stick.in          setup logs in without a password, with its own number and group and no other group
  stick.screen      its session may take the screen, the keys and the mouse
  stick.others      bob is asked
  stick.shell       login started by hand in root's shell asks: init did not start it
  stick.file-mode   the file that names the account, or its directory, may be written by others: asked
  stick.file-owner  the file is another account's: asked
  stick.file-words  the file holds more than the name: asked
  stick.number      setup has another number: asked
  stick.target      something is mounted at /mnt/target: asked; taken away again: in
  stick.upgrade     the kernel's command line has pax.upgrade: asked
  stick.password    root has a password: asked
  stick.own         setup has a password of its own, or a locked one, and root has none: asked
  stick.shadow      /etc/shadow is there and cannot be read: asked
  stick.group       /etc/group is there and cannot be read: asked
  stick.disk        the same tree as the root of a disk: asked
"""
import runpy
from pathlib import Path

FILE = '/usr/share/pax-install/stick/user'
PASSWD = ('root:x:0:0:root:/root:/bin/sh\nsetup:x:%d:%d:PAX setup:/run/user/1000:/bin/sh\n'
          'bob:x:1001:1001:bob:/home/bob:/bin/sh\nlobo:x:990:990:lobo:/srv/lobo:/bin/false\n')
GROUP = 'root:x:0:\nsetup:x:1000:\nbob:x:1001:\nlobo:x:990:\n'
seat = runpy.run_path(str(Path(__file__).with_name('seat.py')))


def tree(r, work, shadow):
    """The suite's files with the stick's accounts, its file and a place to mount; root has a password only with SHADOW."""
    texts = {'/etc/passwd': PASSWD % (1000, 1000), '/etc/group': GROUP,
             FILE: 'setup\n'}
    out = [l for l in r.files(work) if l.split('=')[0] not in texts and (shadow or not l.startswith('/etc/shadow='))]
    for path, text in texts.items():
        name = work / ('stick-' + Path(path).name)
        name.write_text(text)
        out.append('%s=%s:644' % (path, name))
    return out + ['/mnt/:755', '/mnt/target/:755', *('%s/:755' % p for p in (
        '/usr', '/usr/share', '/usr/share/pax-install', '/usr/share/pax-install/stick'))]


def attempt(con, name, here=False):
    """NAME typed at `login:`: 'in' at a prompt, 'asked' at a password's, which gets an empty line; else what was said."""
    if not here and not con.wait(r'login: $', 60):
        raise RuntimeError('no login: %r' % con.text(300))
    con.type(name)
    m = con.wait(r'\$ $|Password: $', 30)
    if not m:
        raise RuntimeError('neither a prompt nor a password: %r' % con.text(300))
    if m.group(0).startswith(b'Password'):
        con.type('')
        return 'asked'
    return 'in'


def hold(r, row, got, want, words):
    (r.ok if got == want else r.bad)(row, '%s: %s' % (words, got))


def as_root(con, *commands):
    """Root's commands in a session of its own, then `login:` again. Root has no password here."""
    got = attempt(con, 'root')
    if got != 'in':
        raise RuntimeError('root was not let in')
    for n, line in enumerate(commands):
        out = con.command(line + '; echo done=$?', 500 + n)
        if out is None or not out.rstrip().endswith('done=0'):
            raise RuntimeError('%s: %r' % (line, out))
    con.type('exit')


def readable(con):
    """What login reads before it lets setup in, as root's shell finds it: a session that init started on the console."""
    if attempt(con, 'root') != 'in':
        raise RuntimeError('root was not let in')
    where = FILE.rsplit('/', 1)[0]
    out = con.command('cut -d" " -f4-7 /proc/$$/stat; echo me=$$; cat /proc/cmdline /proc/self/mounts; ls -ldn /usr /usr/share %s/.. %s %s'
                      % (where, where, FILE), 2)
    con.type('exit')
    return 'root reads %r' % out


def leave(con, got):
    if got == 'in':
        con.type('exit')


def changed(r, con, row, words, change, back):
    """One thing other, tried, and put back."""
    as_root(con, *change)
    got = attempt(con, 'setup')
    hold(r, row, got, 'asked', words)
    leave(con, got)
    as_root(con, *back)


def memory(r, work):
    image = r.iso(work, 'stick', 'quiet', r.archive(work, 'stick', tree(r, work, False)))
    con = r.Console(r.ARGS.out / 'boot-stick', image, seat=True)
    row = 'stick.in'
    try:
        got = attempt(con, 'setup')
        said = con.command('id', 1) if got == 'in' else ''
        want = 'uid=1000(setup) gid=1000(setup) groups=1000(setup)'
        facts = '' if got == 'in' else '; ' + readable(con)
        (r.ok if (said or '').strip() == want else r.bad)(row, 'setup is %s; id says %r%s' % (got, (said or '').strip(), facts))
        row = 'stick.screen'
        if got == 'in':
            seat['simple'](con, 'foreground')
            r.ok(row, 'the account without a password opened the three devices and held the screen')
            con.type('exit')
        else:
            r.bad(row, 'setup has no session')
        row = 'stick.others'
        got = attempt(con, 'bob')
        hold(r, row, got, 'asked', 'another account without a password')
        leave(con, got)
        row = 'stick.shell'
        if attempt(con, 'root') != 'in':
            raise RuntimeError('root was not let in')
        con.type('/bin/login setup')
        m = con.wait(r'\$ $|Password: $', 30)
        hold(r, row, 'asked' if m and m.group(0).startswith(b'Password') else 'in', 'asked', 'login typed in a shell')
        if m and m.group(0).startswith(b'Password'):
            con.raw(b'\x03')
            if not con.wait(r'\$ $', 30):
                raise RuntimeError('no prompt after the interrupted login: %r' % con.text(300))
        else:
            con.type('exit')
            con.wait(r'\$ $', 30)
        con.type('exit')
        row = 'stick.file-mode'
        changed(r, con, row, 'the file may be written by others', ['chmod 666 ' + FILE], ['chmod 644 ' + FILE])
        where = FILE.rsplit('/', 1)[0]
        changed(r, con, row, 'its directory may be', ['chmod 777 ' + where], ['chmod 755 ' + where])
        row = 'stick.file-owner'
        changed(r, con, row, 'the file is the account\'s own', ['chown 1000:1000 ' + FILE], ['chown 0:0 ' + FILE])
        row = 'stick.file-words'
        changed(r, con, row, 'two names in the file', ['echo bob >> ' + FILE], ['echo setup > ' + FILE])
        row = 'stick.number'
        changed(r, con, row, 'setup with the number 1002',
                ["printf '%s' > /etc/passwd" % (PASSWD % (1002, 1002)).replace('\n', '\\n')],
                ["printf '%s' > /etc/passwd" % (PASSWD % (1000, 1000)).replace('\n', '\\n')])
        row = 'stick.target'
        changed(r, con, row, 'a volume at /mnt/target', ['mount -t tmpfs tmpfs /mnt/target'], ['umount /mnt/target'])
        # Root has no line, so root still gets in without a password, and only the account's own line is other.
        row = 'stick.own'
        field = (work / 'shadow').read_text().split('\n')[0].split(':')[1]
        if not field.startswith('$'):
            raise RuntimeError('the suite made no password to take')
        for words, own in (('a password of its own', field), ('a locked password', '!')):
            changed(r, con, row, words, ["printf '%%s\\n' 'setup:%s:20000:0:99999:7:::' > /etc/shadow" % own, 'chmod 600 /etc/shadow'],
                    ['rm /etc/shadow'])
        # Whether an account that can reach root has a password is not known then.
        row = 'stick.shadow'
        changed(r, con, row, 'a directory for /etc/shadow', ['mkdir /etc/shadow'], ['rm -r /etc/shadow'])
        row = 'stick.group'
        changed(r, con, row, 'a directory for /etc/group', ['rm /etc/group', 'mkdir /etc/group'],
                ['rm -r /etc/group', "printf '%s' > /etc/group" % GROUP.replace('\n', '\\n')])
        # All is as it was: what was asked above was asked for the one thing that was other.
        hold(r, 'stick.back', attempt(con, 'setup'), 'in', 'everything put back')
    except Exception as e:
        r.bad(row, '%s: %s' % (type(e).__name__, e))
    finally:
        con.quit()


def once(r, row, words, out, image, drive=None):
    con = r.Console(r.ARGS.out / out, image, drive)
    try:
        hold(r, row, attempt(con, 'setup'), 'asked', words)
    except Exception as e:
        r.bad(row, '%s: %s' % (type(e).__name__, e))
    finally:
        con.quit()


def boots(r, work):
    memory(r, work)
    once(r, 'stick.upgrade', 'pax.upgrade on the command line', 'boot-stick-upgrade',
         r.iso(work, 'stick-upgrade', 'quiet pax.upgrade', work / 'stick.cpio'))
    once(r, 'stick.password', 'root has a password', 'boot-stick-password',
         r.iso(work, 'stick-password', 'quiet', r.archive(work, 'stick-password', tree(r, work, True))))
    plain = r.files
    row = 'stick.disk'
    try:
        listed = tree(r, work, False)
        r.files = lambda _work: listed
        drive = r.disk(work)
    except Exception as e:
        r.bad(row, 'the disk could not be made: %s: %s' % (type(e).__name__, e))
        return
    finally:
        r.files = plain
    once(r, row, 'the same tree on a disk', 'boot-stick-disk', r.iso(work, 'stick-disk', 'quiet root=/dev/vda rw'), str(drive))
