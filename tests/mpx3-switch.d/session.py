#!/usr/bin/env python3
"""Press the terminal-switch keys and judge what two sessions read and what the screen shows.

  session.py --image ISO --output DIR --keyboard usb|ps2 [--fault] [--firmware F] [--accel A]
  session.py --selftest

A step's list is played in order: `x` a tap, `+x` and `-x` a key pressed and let go, `C2` Ctrl+Alt+F2, `A2` Alt+F2, a
number a pause in seconds, `=NAME` the whole screen, margins too, against the picture NAME, `~NAME` the same but for the
one cell the mouse's arrow is on; `serial` an S typed down COM1,
`unplug` the USB keyboard taken away with whatever is held, `button`, `letgo` and `move` the mouse. The pictures are
drawn here by tools/screen-ref from the bytes switchprobe writes, so nothing of the kernel's is compared with itself.
A row is `PASS NAME ...` or `FAIL NAME why` at column 0.

The probe's records are looked for anywhere in a line of the log: a drawing on terminal 1 goes to COM1 too and does not
end its line. --selftest also plays every step against a model of a guest, one that switches and one that does not.
"""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
DISPLAY = runpy.run_path(str(ROOT / 'tools/display-session'))
REF, W, H = DISPLAY['REF'], DISPLAY['W'], DISPLAY['H']
PRESS = rb'(\x1b\[<0;\d+;\d+M)'
CLICK = PRESS + rb'(\x1b\[<0;\d+;\d+m)'
AWAY = rb'a\x1b\[20;30R'    # the letter, then the cursor's place, asked for while terminal 2 is shown
NOTHING = rb''
nap = time.sleep
PATIENCE = 2    # seconds a picture has to become right
LONGEST = 380   # and a boot to end


def drawing(n):
    """switchprobe's `draw`, byte for byte."""
    return ('\x1b[?1000l\x1b[?1006l\x1b[r\x1b[0;37;4%dm\x1b[2J' % (4 if n == 1 else 2)
            + ''.join(f'\x1b[{r};1Hterminal {n} line {r}' for r in range(1, 38)) + '\x1b[20;30H').encode()


def placed(text):
    return b'\x1b7\x1b[5;1H' + text + b'\x1b8'


PICTURES = {'1': drawing(1), '2': drawing(2), '1-away': drawing(1) + placed(b'while away'),
            '1-one': drawing(1) + placed(b'from one'), '2-two': drawing(2) + placed(b'from two')}

# (row, step): what the host does, what terminal 1 reads, what terminal 2 reads (whole, as patterns).
STEPS = {
    ('start', 0): (['=1'], NOTHING, NOTHING),
    ('switch-go', 0): (['C2', '=2'], NOTHING, NOTHING),
    ('switch-go', 1): (['C1', '=1'], NOTHING, NOTHING),
    ('switch-text', 0): (['A2', '=2', 'A1', '=1'], NOTHING, NOTHING),
    ('switch-same', 0): (['C1', 'A1', '=1', 'C2', 'C2', 'A2', '=2', 'C1', '=1'], NOTHING, NOTHING),
    ('switch-none', 0): (['C3', 'A3', 'C7', 'A7', 'C12', 'A12', '=1', 'a'], rb'a', NOTHING),
    ('switch-type', 0): (['a', 'C2', '=2', 'b', 'A1', 'c', '=1'], rb'ac', rb'b'),
    ('switch-held', 0): (['+x', .1, 'C2', 1.2, '=2', '-x', 'y', 'C1', '=1'], rb'x', rb'y'),
    ('switch-repeat', 0): (['+ctrl', '+alt', '+f2', 1.2, '=2', '-f2', '-alt', '-ctrl', '+ctrl', '+alt', '+f1', '-ctrl', '-alt', 1.2, '-f1', '=1'],
                           NOTHING, NOTHING),
    ('switch-chain', 0): (['+ctrl', '+alt', 'f2', 'c', 'f1', '=1', 'f2', '=2', '-alt', '-ctrl', 'c', 'C1', '=1'], NOTHING, rb'cc'),
    ('switch-secret', 0): (['h', 'u', 'n', 'C2', '=2', 'x', 'y', '=2', 'A1', '=1', 't', 'e', 'r', 'ret', '=1'], rb'hunter\n', rb'xy'),
    ('switch-away', 0): (['a', 'C2', '=2', 1.5, '=2', 'C1', '=1-away'], AWAY, NOTHING),
    ('switch-mouse', 0): (['move', 'button', .1, 'C2', 'move', 'letgo', 'move', '~2'], PRESS, NOTHING),
    ('switch-mouse', 1): (['button', 'letgo', .1, 'C1'], NOTHING, CLICK),
    ('switch-serial', 0): (['C2', '=2', 'serial', '=2'], rb'S', NOTHING),
    ('switch-serial', 1): (['=2-two', 'C1', '=1-one'], NOTHING, NOTHING),
    ('switch-message', 0): (['C2', '=2'], NOTHING, NOTHING),
    ('switch-message', 1): (['=2', 'C1', '=1'], NOTHING, NOTHING),
    ('switch-desk', 0): (['C2', 'A2'], NOTHING, NOTHING),
    ('switch-desk', 1): (['=1', 'C2', '=2', 'C1', '=1'], NOTHING, NOTHING),
    ('switch-busy', 0): (['+alt', *['f2', 'f1'] * 50, '-alt'], NOTHING, NOTHING),
    ('switch-busy', 1): (['=1', 'C2', '=2', 'C1', '=1'], NOTHING, NOTHING),
    ('switch-gone', 0): (['C2', '=2'], NOTHING, NOTHING),
    ('switch-gone', 1): (['=1', 'z'], rb'z', NOTHING),
    ('switch-gone', 2): (['C2', '=2', 'C1', '=1'], NOTHING, NOTHING),
    ('switch-unplug', 0): ([], NOTHING, NOTHING),
    ('switch-fault', 0): (['C2', '=2'], NOTHING, NOTHING),
}
USB = {('switch-unplug', 0): (['+ctrl', '+alt', 'unplug', .5, 'c', 'C2', '=2', 'C1', '=1'], rb'c', NOTHING)}
PS2 = {('start', 0): (['unplug', .5, '=1', 'a'], rb'a', NOTHING)}
SAYS = {
    'start': 'terminal 1 is on the screen and the keyboard is its own',
    'switch-go': 'Ctrl+Alt+F2 shows terminal 2 whole, Ctrl+Alt+F1 terminal 1 as it was',
    'switch-text': 'Alt+F2 and Alt+F1 do the same between text terminals',
    'switch-same': 'the shown terminal\'s own keys change nothing',
    'switch-none': 'a terminal nobody has open, one past the last and the desktop\'s number change nothing',
    'switch-type': 'each letter reaches the terminal shown when it was pressed',
    'switch-held': 'a key held across the switch repeats on neither side',
    'switch-repeat': 'the chord held, or let go in another order, switches once and types nothing',
    'switch-chain': 'Ctrl and Alt held through several switches count as up on the terminal shown',
    'switch-secret': 'half a password waits on its own terminal and is on neither picture',
    'switch-away': 'a hidden program draws and gets its own answers',
    'switch-mouse': 'a button held across the switch is told to neither side, a new click to the shown one',
    'switch-serial': 'COM1 stays terminal 1\'s, both ways',
    'switch-message': 'a warning is in the log and not over terminal 2',
    'switch-desk': 'a program holding the display keeps it, and the terminals are whole after',
    'switch-busy': '100 switches under two writers leave both terminals whole and no page behind',
    'switch-gone': 'the shown terminal\'s session ends: terminal 1 is back, and a new session is clean',
    'switch-unplug': 'a keyboard taken away with Ctrl and Alt down leaves neither held',
    'switch-fault': 'a fault while terminal 2 is shown is readable and stays',
}


def steps_of(keyboard, fault):
    if fault:
        return {k: v for k, v in STEPS.items() if k[0] == 'switch-fault'}
    out = {k: v for k, v in STEPS.items() if k[0] != 'switch-fault'}
    out.update(USB if keyboard == 'usb' else PS2)
    if keyboard == 'ps2':
        del out['switch-unplug', 0]  # the USB keyboard is gone from the start: the probe's step is let pass
    return out


def picture(name, cache={}):
    if name not in cache:
        glyphs = REF['font_glyphs']()
        term = REF['Term'](W // 8, H // 16, {c for c in glyphs if c >= 256})
        for b in PICTURES[name]:
            term.feed(b)
        cache[name] = bytes(REF['render'](term, glyphs, W, H))
    return cache[name]


def one_cell(px, want):
    """Whether two pictures differ inside one 8 by 16 cell of the grid alone."""
    return len({(i // 3 % W // 8, i // 3 // W // 16) for i in range(0, len(want), 3) if px[i:i + 3] != want[i:i + 3]}) == 1


def judge(steps, log, shots, last=None):
    """{row: [what is wrong]}. `shots`: (row, step, nth, picture's name, what differs); `last`: the fault's two pictures."""
    text = log.replace(b'\r', b'').decode('latin-1')
    got = {(m[1], int(m[2])): [b'' if h == '-' else bytes.fromhex(h) for h in m.groups()[2:]]
           for m in re.finditer(r'VTGOT (\S+) (\d+) one=(\S+) two=(\S+)$', text, re.M)}
    why = {row: [] for row, _ in steps}
    for (row, k), (acts, *want) in steps.items():
        read = got.get((row, k))
        if read is None:
            why[row].append(f'step {k} was not reached')
            continue
        for n, (r, w) in enumerate(zip(read, want), 1):
            if not re.fullmatch(w, r):
                why[row].append(f'step {k}: terminal {n} read {r!r}, {w!r} wanted')
        taken = [s for s in shots if s[:2] == (row, k)]
        if len(taken) != sum(isinstance(a, str) and a[0] in '=~' for a in acts):
            why[row].append(f'step {k}: {len(taken)} pictures taken')
        why[row] += [f'step {k}: picture {n} is not terminal {name}: {bad}' for _, _, n, name, bad in taken if bad]
    if 'switch-serial' in why:
        if b'from one' not in log:
            why['switch-serial'].append("terminal 1's output is not on COM1")
        if b'from two' in log or b'terminal 2 line' in log:
            why['switch-serial'].append("terminal 2's output is on COM1")
        if not re.search(r'VTWARNING over terminal 2$', text, re.M):
            why['switch-message'].append('the warning is not in the log')
        if not re.search(r'VTDESK 0$', text, re.M):
            why['switch-desk'].append('the program no longer held the display')
        away = re.search(r'VTAWAY (\d+)$', text, re.M)
        if not away or int(away[1]) != 16:
            why['switch-desk'].append(f'a hold asked for from behind terminal 2 answered errno {away[1] if away else "nothing"}, 16 (busy) wanted')
        two = re.search(r'VTFROM2 (.*)$', text, re.M)
        if not two or two[1] != 'nr=1026 user=13 root=16':  # 4:2; EACCES at the open; EBUSY at the hold
            why['switch-desk'].append(f'terminal 2\'s own session met {two[1] if two else "nothing"}, nr=1026 user=13 root=16 wanted')
        kept = re.search(r'VTPAGES (-?\d+)$', text, re.M)
        if not kept or int(kept[1]):
            why['switch-busy'].append(f'{kept[1] if kept else "no count of"} pages kept')
    if 'switch-fault' in why:
        why['switch-fault'] += last if last is not None else ['no picture after the fault']
    elif not re.search(r'VTDONE$', text, re.M):
        error = re.search(r'(VTERR .*|PANIC .*)$', text, re.M)
        why[list(why)[-1]].append(f'the probe did not finish: {error[1] if error else "no reason said"}')
    return why


def play(m, out, steps):
    shots, handled, start = [], set(), time.monotonic()
    held = '+ctrl +alt'.split()

    def shot(row, k, name, arrow=False):
        nth = sum(s[:2] == (row, k) for s in shots) + 1
        until = time.monotonic() + PATIENCE
        nap(.25)
        while True:
            m.dump('now.ppm')
            w, h, px = REF['read_ppm'](str(out / 'now.ppm'))
            bad = DISPLAY['differs'](px, picture(name)) if (w, h) == (W, H) else f'{w}x{h}'
            if arrow and (w, h) == (W, H) and one_cell(px, picture(name)):
                bad = ''
            if not bad or time.monotonic() > until:
                break
            nap(.1)
        (out / 'now.ppm').rename(out / f'{row}-{k}-{nth}.ppm')
        shots.append((row, k, nth, name, bad))
        (out / 'shots.json').write_text(json.dumps(shots))

    def act(row, k, a):
        if isinstance(a, float):
            nap(a)
        elif a[0] in '=~':
            shot(row, k, a[1:], a[0] == '~')
        elif a[0] in '+-':
            m.key(a)
        elif a[0] in 'CA':
            mods = held if a[0] == 'C' else held[1:]
            for s in [*mods, f'+f{a[1:]}', f'-f{a[1:]}', *('-' + s[1:] for s in reversed(mods))]:
                m.key(s)
        elif a == 'serial':
            os.write(m.line, b'S')
        elif a == 'unplug':
            m.execute('device_del', id='pax-usb-kbd')
        elif a in ('button', 'letgo'):
            m.execute('input-send-event', events=[{'type': 'btn', 'data': {'down': a == 'button', 'button': 'left'}}])
            nap(.05)
        elif a == 'move':
            m.mouse()
        else:
            m.key('+' + a)
            m.key('-' + a)

    m.connect()
    while time.monotonic() - start < LONGEST:
        text = m.text()
        for s in re.finditer(rb'VTREADY (\S+) (\d+)\r?\n', text, re.M):
            key = (s[1].decode(), int(s[2]))
            if key in handled:
                continue
            handled.add(key)
            for a in steps.get(key, [()])[0]:
                act(*key, a)
            nap(.1)
            os.write(m.line, b'\x1d')
        if re.search(rb'VTDONE|VTERR', text) or re.search(DISPLAY['PANIC'], text, re.M) or m.proc.poll() is not None:
            break
        nap(.01)
    return shots


def after_fault(m, out):
    """The report on a clean screen, as the log has it, and still a second later."""
    until = time.monotonic() + 20
    while not re.search(DISPLAY['PANIC'], m.text(), re.M):
        if time.monotonic() > until:
            return ['no fault']
        time.sleep(.05)
    pictures = []
    for k in (1, 2):
        time.sleep(1)
        end = m.settled()
        m.dump(f'fault-{k}.ppm')
        pictures.append(REF['read_ppm'](str(out / f'fault-{k}.ppm'))[2])
    bad = DISPLAY['differs'](pictures[0], DISPLAY['Console'](m.text()).picture(end))
    return [f'after the fault: {bad}'] * bool(bad) + ['the screen changed afterwards'] * (pictures[0] != pictures[1])


def tell(why, where):
    for row, bad in why.items():
        print(f'FAIL {row} {where}: {"; ".join(bad)}' if bad else f'PASS {row} {where}: {SAYS[row]}', flush=True)
    red = [row for row, bad in why.items() if bad]
    print(f'{"FAIL" if red else "PASS"} switch-session {where}: {len(why) - len(red)} of {len(why)} rows', flush=True)
    return bool(red)


class Model:
    """A guest as switchprobe is, behind the calls `play` makes. `able`: whether its kernel has the switch keys."""

    def __init__(self, out, steps, able):
        self.out, self.steps, self.able = out, list(steps), able
        self.near, self.line = os.pipe()
        os.set_blocking(self.near, False)
        self.log, self.shown, self.down, self.dropped = b'PAX: the console\r\n', 1, [], set()
        self.at, self.fault = -1, list(steps) == [('switch-fault', 0)]
        self.proc = type('Proc', (), {'poll': lambda self: None})()

    def connect(self):
        self.next()

    def record(self, line):
        self.log += line + b'\r\n'

    def next(self):
        if self.at >= 0:
            self.record(b'VTGOT %s %d one=%s two=%s' % (*self.name, *(g.hex().encode() or b'-' for g in self.got)))
        self.at += 1
        if self.at == len(self.steps):
            self.record(b'PANIC a test' if self.fault else b'VTDONE')
            return
        row, k = step = self.steps[self.at]
        self.name, self.got = (row.encode(), k), [b'', b'']
        self.shown = 1 if step == ('switch-gone', 1) else self.shown
        self.log += drawing(1)  # its line left open, as the probe leaves it
        self.log += placed(b'from one') if step == ('switch-serial', 1) else b''
        said = {('switch-message', 1): b'VTWARNING over terminal 2\r\nVTAWAY 16\r\nVTFROM2 nr=1026 user=13 root=16', ('switch-desk', 1): b'VTDESK 0', ('switch-busy', 1): b'VTPAGES 0'}
        if step in said:
            self.record(said[step])
        self.record(b'VTREADY %s %d' % self.name)

    def text(self):
        try:
            for b in os.read(self.near, 64):
                if b == 0x1d:
                    self.next()
                else:
                    self.got[0] += bytes([b])
        except BlockingIOError:
            pass
        return self.log

    def key(self, step):
        name = step[1:]
        if step[0] == '-':
            if name in self.down:
                self.down.remove(name)
            self.dropped.discard(name)
            return
        self.down.append(name)
        if re.fullmatch(r'f\d+', name):
            n = int(name[1:])
            if 'alt' in self.down and self.able and n in (1, 2) and n != self.shown and self.name != (b'switch-desk', 0):
                self.shown, self.dropped = n, set(self.down)
        elif name not in ('ctrl', 'alt') and not {'ctrl', 'alt'} & (set(self.down) - self.dropped):
            self.got[self.shown - 1] += b'\n' if name == 'ret' else name.encode()
            if self.name == (b'switch-away', 0):
                self.got[0] += b'\x1b[20;30R'

    def mouse(self):
        pass

    def execute(self, call, **arguments):
        if call == 'device_del':
            self.down, self.dropped = [], set()
            return
        down = arguments['events'][0]['data']['down']
        if down:
            self.held_on = self.shown
        if self.name == (b'switch-mouse', self.shown - 1) and self.held_on == self.shown:
            self.got[self.shown - 1] += b'\x1b[<0;5;6' + (b'M' if down else b'm')

    def dump(self, name):
        step = (self.name[0].decode(), self.name[1])
        one = {('switch-away', 0): '1-away', ('switch-serial', 1): '1-one'}.get(step, '1')
        two = '2-two' if step == ('switch-serial', 1) else '2'
        px = bytearray(picture(one if self.shown == 1 else two))
        if step == ('switch-mouse', 0):
            px[:3] = b'\xff\xff\xff'  # the arrow
        (self.out / name).write_bytes(b'P6\n%d %d\n255\n' % (W, H) + px)


def rehearse():
    """The driver itself, every step, against both models: which rows are red without the keys, and why."""
    global nap, PATIENCE, LONGEST
    nap, PATIENCE, LONGEST = (lambda s: None), 0, 30
    for keyboard, fault in (('usb', False), ('ps2', False), ('usb', True)):
        for able in (True, False):
            steps = steps_of(keyboard, fault)
            with tempfile.TemporaryDirectory() as d:
                m = Model(Path(d), steps, able)
                shots = play(m, Path(d), steps)
                why = judge(steps, m.log, shots, [])
            red = {row for row, bad in why.items() if bad}
            want = set() if able else set(why) - {'start', 'switch-none'}
            odd = [row for row in red if 'is not terminal 2' not in ' '.join(why[row])
                   or re.search('not reached|did not finish', ' '.join(why[row]))]
            if red != want or odd:
                sys.exit(f'FAIL switch-session rehearsal: {keyboard} able={able}: { {r: why[r] for r in (red ^ want) | set(odd)} }')
    print('PASS switch-session rehearsal: 6 model boots, red without the keys in every row but start and switch-none')


def selftest():
    """Every row says no to a fault of its own, and only that row."""
    sample = {NOTHING: b'', PRESS: b'\x1b[<0;5;6M', CLICK: b'\x1b[<0;5;6M\x1b[<0;5;6m', AWAY: b'a\x1b[20;30R'}
    sessions = 0

    def boot(keyboard='usb', fault=False, read={}, shown={}, drop=None, swap=(b'', b''), last=()):
        steps = steps_of(keyboard, fault)
        log, shots = [b'terminal 1 line 1', b'from one', b'VTWARNING over terminal 2', b'VTAWAY 16', b'VTFROM2 nr=1026 user=13 root=16', b'VTDESK 0', b'VTPAGES 0'], []
        for (row, k), (acts, *want) in steps.items():
            r = read.get((row, k), [sample.get(w, w.replace(rb'\n', b'\n')) for w in want])
            log.append(b'VTGOT %s %d one=%s two=%s' % (row.encode(), k, *(x.hex().encode() or b'-' for x in r)))
            names = [a[1:] for a in acts if isinstance(a, str) and a[0] in '=~']
            shots += [(row, k, n, name, shown.get((row, k, n), '')) for n, name in enumerate(names, 1)]
        log.append(b'VTDONE')
        data = b'\r\n'.join(x for x in log if drop is None or not x.startswith(drop)) + b'\r\n'
        return {r for r, bad in judge(steps, data.replace(*swap) if swap[0] else data, shots, list(last)).items() if bad}

    def expect(want, **fault):
        nonlocal sessions
        sessions += 1
        got = boot(**fault)
        if got != want:
            sys.exit(f'FAIL switch-session judge: {fault}: red {sorted(got)}, {sorted(want)} wanted')

    for keyboard in ('usb', 'ps2'):
        expect(set(), keyboard=keyboard)
        for (row, k), (acts, *_) in steps_of(keyboard, False).items():
            expect({row}, keyboard=keyboard, read={(row, k): [b'?', b'']})
            expect({row}, keyboard=keyboard, read={(row, k): [b'', b'?']})
            if any(isinstance(a, str) and a[0] in '=~' for a in acts):
                expect({row}, keyboard=keyboard, shown={(row, k, 1): '9 pixels'})
    expect({'switch-held'}, read={('switch-held', 0): [b'x', b'xxy']})
    expect({'switch-chain'}, read={('switch-chain', 0): [b'', b'\x1b\x03c']})
    expect({'switch-mouse'}, read={('switch-mouse', 0): [b'\x1b[<0;5;6M\x1b[<0;5;6m', b'']})
    expect({'switch-serial'}, swap=(b'from one', b'from two'))
    expect({'switch-message'}, drop=b'VTWARNING')
    expect({'switch-desk'}, swap=(b'VTDESK 0', b'VTDESK 1'))
    expect({'switch-desk'}, swap=(b'VTAWAY 16', b'VTAWAY 19'))
    expect({'switch-desk'}, swap=(b'user=13', b'user=0'))
    expect({'switch-busy'}, swap=(b'VTPAGES 0', b'VTPAGES 2'))
    expect({'switch-unplug'}, drop=b'VTDONE')
    expect({'switch-away'}, drop=b'VTGOT switch-away 0')
    expect(set(), fault=True)
    expect({'switch-fault'}, fault=True, last=['after the fault: 9 pixels'])
    names = {picture(n) for n in PICTURES}
    if len(names) != len(PICTURES) or set(SAYS) != {r for r, _ in STEPS}:
        sys.exit('FAIL switch-session judge: two pictures are the same, or a row says nothing')
    print(f'PASS switch-session judge: {sessions} sessions, {len(SAYS)} rows')
    rehearse()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--image')
    ap.add_argument('--output')
    ap.add_argument('--keyboard', choices=('usb', 'ps2'), default='usb')
    ap.add_argument('--fault', action='store_true')
    ap.add_argument('--firmware', default='bios')
    ap.add_argument('--accel', default='auto')
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    args.drive = None
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('PAX_SMP', '4')
    steps = steps_of(args.keyboard, args.fault)
    where = f'{"fault" if args.fault else args.keyboard} {args.firmware} {args.accel}'
    m, shots, last = DISPLAY['Machine'](args, out), [], None
    try:
        shots = play(m, out, steps)
        if args.fault:
            last = after_fault(m, out)
        m.settled()
        if m.proc.poll() is None:
            m.execute('quit')
            m.proc.wait(timeout=10)
    except (RuntimeError, OSError, ValueError, KeyError) as e:
        print(f'FAIL switch-session {where}: the session: {e}')
        return 1
    finally:
        m.close()
    return tell(judge(steps, m.text(), shots, last), where)


if __name__ == '__main__':
    sys.exit(main())
