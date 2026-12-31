"""The console login's display: real login, Pelt job control, QEMU input and pixels.

Use COM1 for synchronization only. A displayed solid colour and a successful
keyboard command after recovery are independent of the probe's exit status.
"""
import json
import socket
import time
import runpy
from pathlib import Path
qmp_greeting = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/qmp_greeting.py'))['greeting']


class Monitor:
    def __init__(self, con):
        self.con = con
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(15)
        self.sock.connect(str(con.out / 'seat.qmp'))
        self.rx = self.sock.makefile('rb')
        qmp_greeting(self.rx, self.sock)
        self.call('qmp_capabilities')

    def close(self):
        self.rx.close()
        self.sock.close()

    def call(self, name, **args):
        self.sock.sendall(json.dumps({'execute': name, 'arguments': args}).encode() + b'\n')
        while True:
            reply = json.loads(self.rx.readline())
            if 'error' in reply:
                raise RuntimeError(reply['error'])
            if 'return' in reply:
                return reply['return']

    def keys(self, codes):
        for code in codes:
            for down in (True, False):
                seq = code if down else reversed(code)
                for name in seq:
                    self.call('input-send-event', events=[{'type': 'key', 'data': {
                        'down': down, 'key': {'type': 'qcode', 'data': name}}}])
                    time.sleep(.04)

    def move(self):
        for _ in range(4):
            self.call('input-send-event', events=[{'type': 'rel', 'data': {'axis': a, 'value': 8}} for a in 'xy'])
            time.sleep(.05)

    def picture(self, name, held):
        path = (self.con.out / (name + '.ppm')).resolve()
        self.call('screendump', filename=str(path))
        magic, wh, depth, rgb = path.read_bytes().split(b'\n', 3)
        w, h = map(int, wh.split())
        if magic != b'P6' or depth != b'255' or len(rgb) != w*h*3:
            raise RuntimeError('incomplete screendump')
        if held:
            if rgb != bytes((35, 101, 177)) * (w*h):
                raise RuntimeError('not the mapped picture')
        elif bytes((35, 101, 177)) * w in rgb[:w*(h//16*16)*3] or len(set(rgb)) == 1:
            raise RuntimeError('no text screen after release')
        return rgb


def need(con, marker, timeout=30):
    # Whole lines only: COM1 arrives a few bytes at a time, and in multiline
    # mode `$` also matches at the end of what has arrived so far.
    event = con.wait('^SEAT error [^\\n]*\\n|^' + marker + '\\n', timeout)
    if not event or event[0] != marker.encode() + b'\n':
        raise RuntimeError('wanted %s: %s' % (marker, event[0].decode().rstrip() if event else 'missing'))


def simple(con, mode):
    con.type('/bin/seat ' + mode)
    need(con, 'SEAT ok ' + mode)
    if not con.wait(r'\$ $', 15):
        raise RuntimeError('no prompt after ' + mode)


def again(r, con):
    con.type('exit')
    if not r.login(con, 'pax', 'seat.relogin'):
        raise RuntimeError('no successor')


def typing(con, mon, row):
    before = mon.picture(row + '-before', False)
    mon.keys([[c] for c in 'echo'] + [['spc']] + [[c] for c in 'back'] + [['ret']])
    need(con, 'back', 10)
    if not con.wait(r'\$ $', 10) or mon.picture(row + '-after', False) == before:
        raise RuntimeError('no visible keyboard response')


def recover(r, con, mon, how):
    logout = how == 'logout'
    con.type(('exec ' if logout else '') + '/bin/seat return ' + how)
    need(con, 'SEAT painted')
    mon.picture(how + '-held', True)
    if how == 'chord':
        mon.keys([['ctrl', 'alt', 'backspace']])
    else:
        con.type('')
    if logout:
        need(con, 'SEAT unmapped')
        if not r.login(con, 'pax', 'return.logout'):
            raise RuntimeError('no login after leader exit')
    else:
        need(con, 'SEAT ok return')
        if not con.wait(r'\$ $', 15):
            raise RuntimeError('no recovered prompt')
    typing(con, mon, how)
    simple(con, 'foreground')


def raw(con, mon, mode='input'):
    if mode == 'next':
        con.type('/bin/seat next')
        need(con, 'SEAT next')
        need(con, 'SEAT survivor')
    else:
        con.type('/bin/seat ' + mode)
        if mode == 'input':
            need(con, 'SEAT before')
            mon.move()
            con.type('')
        need(con, 'SEAT during')
    mon.keys([['a']])
    mon.move()
    con.type('')
    need(con, 'SEAT ok ' + mode)
    if not con.wait(r'\$ $', 15):
        raise RuntimeError('no prompt after input')


def boot(r, work, trial):
    image = r.iso(work, 'trial', 'quiet pax.noblock') if trial else work / 'image.iso'
    con = r.Console(r.ARGS.out / ('trial' if trial else 'seat'), image, seat=True)
    row, mon = ('seat.trial' if trial else 'seat.root'), None
    try:
        if not r.login(con, 'root', row):
            return
        if trial:
            simple(con, 'trial')
            r.ok(row, 'one image opens, drops IDs, holds and presents')
            return
        simple(con, 'root')
        r.ok(row, 'unchanged diagnostics')
        row = 'seat.euid'
        simple(con, 'aside')
        r.ok(row, "root's hold outlives a change of the effective ID alone")
        row = 'seat.ids'
        simple(con, 'dropped')
        r.ok(row, "root's hold ends when the holder has no root ID left")
        row = 'seat.no-login'
        con.type('exec /bin/login -f pax')
        if not con.wait(r'\$ $', 15):
            raise RuntimeError('forced login did not start a shell')
        simple(con, 'forced')
        r.ok(row, 'forced login is not an authenticated seat')
        again(r, con)
        row = 'seat.other'
        con.type('sudo -u bob /bin/seat other')
        if not con.wait(r'\[sudo\] password for pax: $', 15):
            raise RuntimeError('sudo did not prompt')
        con.type(r.PASSWORDS['pax'])
        need(con, 'SEAT ok other', 60)
        if not con.wait(r'\$ $', 10):
            raise RuntimeError('no prompt after sudo')
        r.ok(row, 'different account in the same console session refused')
        row = 'seat.open'
        con.type('/bin/seat open')
        for device in ('display0', 'keys0', 'mouse0'):
            seen = con.wait(r'^SEAT open /dev/%s (\d+)\n' % device, 10)
            if not seen:
                raise RuntimeError('no open result for ' + device)
            errno = int(seen[1])
            (r.bad if errno else r.ok)('seat.open.' + device, 'foreground open errno=%d' % errno)
        need(con, 'SEAT ok open')
        if not con.wait(r'\$ $', 10):
            raise RuntimeError('no prompt after opens')
        for mode in ('pty', 'separate', 'foreground', 'background', 'switch', 'pass', 'exclusive', 'spawn'):
            row = 'seat.' + mode
            simple(con, mode)
            r.ok(row, 'console login, foreground and device checks')
        mon = Monitor(con)
        row = 'seat.input'
        raw(con, mon)
        r.ok(row, 'keyboard and pointer during the hold')
        row = 'seat.late'
        raw(con, mon, 'late')
        r.ok(row, 'both watched only once the screen is held and mapped')
        for how in ('release', 'close', 'exit', 'exec', 'kill', 'crash', 'chord', 'detach', 'logout'):
            row = 'return.' + how
            recover(r, con, mon, how)
            r.ok(row, 'draw, text restored, keyboard command, fresh hold')
        row = 'seat.stale'
        simple(con, 'survive')
        again(r, con)
        raw(con, mon, 'next')
        r.ok(row, 'next login took the devices and read its own events')
    except Exception as e:
        r.bad(row, '%s: %s' % (type(e).__name__, e))
    finally:
        if mon:
            mon.close()
        con.quit()


def second(r, con):
    """One console session, two logins: root's leader runs login again."""
    row = 'seat.arm'
    try:
        if not r.login(con, 'pax', row):
            return
        con.type('sudo /bin/seat not-leader')
        if not con.wait(r'\[sudo\] password for pax: $', 15):
            raise RuntimeError('sudo did not prompt')
        con.type(r.PASSWORDS['pax'])
        need(con, 'SEAT ok not-leader', 60)
        if not con.wait(r'\$ $', 10):
            raise RuntimeError('no prompt after sudo')
        simple(con, 'foreground')
        r.ok(row, 'only the session leader registers a login, and the refused calls cost it nothing')
        row = 'seat.again'
        simple(con, 'linger')
        con.type('exec sudo /bin/login') # asks again only if the last answer has expired
        asked = con.wait(r'login: $|\[sudo\] password for pax: $', 30)
        if asked and asked[0].startswith(b'[sudo]'):
            con.type(r.PASSWORDS['pax'])
            asked = con.wait(r'login: $', 60)
        if not asked:
            raise RuntimeError('no second login prompt')
        if not r.login(con, 'bob', row, prompted=True):
            return
        simple(con, 'second')
        r.ok(row, "the second login has the devices, the first account's job in its session has nothing")
    except Exception as e:
        r.bad(row, '%s: %s' % (type(e).__name__, e))


def main_thread(r, con):
    """The readers of a job whose main thread ended just before the session's leader."""
    row, mon = 'seat.gone', None
    try:
        if not r.login(con, 'pax', row):
            return
        con.type('exec /bin/seat gone')
        if not r.login(con, 'pax', row):
            return
        mon = Monitor(con)
        raw(con, mon, 'next')
        r.ok(row, 'the next login opened both input devices and read its own events')
    except Exception as e:
        r.bad(row, '%s: %s' % (type(e).__name__, e))
    finally:
        if mon:
            mon.close()


def boots(r, work):
    boot(r, work, False)
    boot(r, work, True)
    for name, rows in (('second', second), ('gone', main_thread)):
        con = r.Console(r.ARGS.out / name, work / 'image.iso', seat=True)
        try:
            rows(r, con)
        finally:
            con.quit()
