#!/usr/bin/env python3
"""What a read of /dev/mouse0 does to the machine's memory (pax#1132).

    mouse-memory.py KERNEL WORK [--accel auto|kvm|tcg] [--firmware bios|uefi]
    mouse-memory.py --selftest

Two boots of one QEMU usb-mouse, each with mouse-memory.c as its program:

    MOUSE-PAGE   the boot's first read of a record takes no memory, nor does the second, and the kernel counts as many
                 pages free after the program as before it
    MOUSE-FULL   the first read of a record comes when the machine has no page left: the program has mapped them all, and
                 /proc/meminfo cannot be opened for want of one, before the read and after it. The read gives the
                 record, and physical page 0, which no part of the kernel owns, holds what it held: looked at from the
                 host before the mouse moves, after the read, and after one more read with the memory given back.
                 Nothing is planted: this is the shipped kernel on a full machine. Before the fix the record went to that
                 page: with UEFI it was found there, and with BIOS, where the kernel does not map it, the kernel stopped
"""
import argparse
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
USB = runpy.run_path(str(HERE / 'arrival.py'))
ENOMEM = 12
LINE = re.compile(r'^MM (first|second|full|later) size=(-?\d+) before=(-?\d+) after=(-?\d+) record=([0-9a-f]{64})$', re.M)


def reads(text):
    return {m[1]: (int(m[2]), int(m[3]), int(m[4]), bytes.fromhex(m[5])) for m in LINE.finditer(text)}


def record(name, got):
    """What is wrong with a read ('' when it gave one record of the motion sent: 5 to the right)."""
    if name not in got:
        return f'no line of the {name} read'
    size, _, _, raw = got[name]
    if size != 32:
        return f'the {name} read answered {size}, 32 wanted'
    kind, x, y = raw[14], *struct.unpack('<ii', raw[16:24])
    return '' if (kind, x, y) == (1, 5, 0) else f'the {name} record is kind {kind}, x {x}, y {y}; 1, 5, 0 wanted'


def judge_page(text):
    got = reads(text)
    why = [record('first', got), record('second', got)]
    for name in ('first', 'second'):
        if name in got and got[name][1] != got[name][2]:
            why.append(f'the {name} read took {got[name][1] - got[name][2]} KiB')
    f = re.search(r'^user: frames free (\d+) before, .*, (\d+) after$', text, re.M)
    if not f:
        why.append('no line of the pages free at the end')
    elif f[1] != f[2]:
        why.append(f'{f[1]} pages free before the program, {f[2]} after')
    return [w for w in why if w]


def judge_full(text, looks):
    """`looks`: the first 64 words of physical page 0, before the mouse moved, after the read, after the later read."""
    stop = re.search(r'^PANIC .*$', text, re.M)
    if stop:
        filled = re.search(r'^MM filled .* meminfo=(-?\d+)$', text, re.M)
        state = 'before the machine was full' if not filled else f'with /proc/meminfo {filled[1]}, -{ENOMEM} on a full machine'
        return [f'the kernel stopped, {state}: {stop[0]}']
    got = reads(text)
    why = [record('full', got), record('later', got)]
    if 'full' in got and got['full'][1:3] != (-ENOMEM, -ENOMEM):
        why.append(f'the machine was not full: /proc/meminfo gave {got["full"][1:3]}, -{ENOMEM} wanted twice')
    if 'later' in got and got['later'][1] <= 0:
        why.append(f'the memory was not given back: /proc/meminfo gave {got["later"][1]}')
    if [len(k) for k in looks] != [64] * 3:
        return [w for w in why if w] + [f'physical page 0 read as {[len(k) for k in looks]} words, 64 three times wanted']
    for i, when in ((1, 'full'), (2, 'later')):
        changed = [k for k in range(64) if looks[i][k] != looks[i - 1][k]]
        if changed:
            own = when in got and struct.pack('<4Q', *looks[i][:4]) == got[when][3]
            why.append(f'physical page 0 changed at the {when} read, words {changed[:6]}' + (': the record itself' if own else ''))
    return [w for w in why if w]


class Guest(USB['Session']):
    def hmp(self, line):
        """The human monitor's answer: Session.execute gives none back."""
        self.sent += 1
        self.qmp.sendall((USB['json'].dumps(dict(execute='human-monitor-command', arguments={'command-line': line}, id=self.sent)) + '\n').encode())
        while True:
            reply = self.receive()
            if reply.get('id') == self.sent:
                return reply['return']

    def choose(self):
        """QEMU's pointer events to the usb-mouse, not to the PS/2 one."""
        found = [m[1] for m in re.finditer(r'^\W*Mouse #(\d+): .*HID Mouse', self.hmp('info mice'), re.M)]
        if len(found) != 1:
            raise RuntimeError(f'{len(found)} usb mice in `info mice`, 1 wanted')
        self.hmp(f'mouse_set {found[0]}')

    def move(self):
        self.execute('input-send-event', events=[{'type': 'rel', 'data': {'axis': 'x', 'value': 5}}])

    def look(self):
        return [int(w, 16) for ln in self.hmp('xp /64gx 0').splitlines() if ':' in ln
                for w in re.findall(r'0x([0-9a-f]+)', ln.split(':', 1)[1])]


def boot(args, mode):
    d = args.work / mode
    d.mkdir()
    iso = USB['make_iso'](d, args.kernel, '/bin/mouse-memory ' + mode, [f'/bin/mouse-memory={args.work}/mouse-memory:755'])
    guest, looks = Guest(d, args, iso, ['-device', 'usb-mouse,id=mouse,bus=bus.0,port=1']), []
    try:
        guest.connect()
        guest.wait(r'^MM ready 0$', 120)
        guest.choose()
        if mode == 'full':
            looks.append(guest.look())
        guest.move()
        if mode == 'full':
            guest.wait(r'^MM look 0$')
            looks.append(guest.look())
            USB['os'].write(guest.keys, b'\r')
        guest.wait(r'^MM ready 1$')
        guest.move()
        guest.wait(r'^MM (second|later) .*$')
        if mode == 'full':
            looks.append(guest.look())
        guest.wait(r'^halt$')
        return guest.text(), looks
    except AssertionError:  # the kernel's PANIC line, which the judge reads
        if mode == 'page':
            raise
        return guest.text(), looks
    finally:
        guest.close()


def selftest():
    rec = struct.pack('<QIHBBiiHhI', 990014949, 1, 1, 1, 0, 5, 0, 0, 0, 1)
    ln = lambda name, before, after, size=32: f'MM {name} size={size} before={before} after={after} record={rec.hex()}\n'
    end = 'user: frames free 900 before, 700 with 1 processes, %d after\n'
    page = ln('first', 400, 400) + ln('second', 400, 400) + end % 900
    ok = judge_page(page) == []
    ok &= judge_page(page.replace('after=400', 'after=396', 1).replace('900 after', '899 after')) == \
        ['the first read took 4 KiB', '900 pages free before the program, 899 after']
    ok &= judge_page(page.replace('900 after', '899 after')) != [] and judge_page('') != []
    ok &= judge_page(page.replace(rec.hex(), bytes(32).hex(), 1)) != []
    full = ln('full', -12, -12) + ln('later', 400, 400)
    still, own = list(range(64)), list(struct.unpack('<4Q', rec)) + list(range(4, 64))
    ok &= judge_full(full, [still] * 3) == []
    ok &= judge_full(full, [still, own, own]) == ['physical page 0 changed at the full read, words [0, 1, 2, 3]: the record itself']
    ok &= judge_full(full, [still, still, own]) != [] and judge_full(full, [still, still[:63] + [9], still[:63] + [9]]) != []
    ok &= judge_full(ln('full', 8, -12) + ln('later', 400, 400), [still] * 3) != []
    ok &= judge_full(ln('full', -12, 4) + ln('later', 400, 400), [still] * 3) != []
    ok &= judge_full(ln('full', -12, -12, -12) + ln('later', 400, 400), [still] * 3) != []
    ok &= judge_full(full, [still, [], still]) != [] and judge_full('', [still] * 3) != []
    panic = 'PANIC page fault vector 14 error 0x2 cr2 0xffff800000000000\n'
    ok &= judge_full('MM filled mappings=3 holes=0 of 32 meminfo=-12\n' + panic, [still]) == \
        ['the kernel stopped, with /proc/meminfo -12, -12 on a full machine: ' + panic.strip()]
    ok &= judge_full(panic, []) == ['the kernel stopped, before the machine was full: ' + panic.strip()]
    print('PASS mouse-memory judge: 15 transcripts' if ok else 'FAIL mouse-memory judge')
    return 0 if ok else 1


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('kernel', type=Path)
    p.add_argument('work', type=Path)
    p.add_argument('--firmware', default='bios', choices=('bios', 'uefi'))
    p.add_argument('--accel', default='auto', choices=('auto', 'tcg', 'kvm'))
    args = p.parse_args()
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    subprocess.run(['cc', '-static', '-no-pie', '-O1', '-Wall', '-Wextra', '-o', args.work / 'mouse-memory', HERE / 'mouse-memory.c'], check=True)
    failed = 0
    for mode, row, detail in (('page', 'MOUSE-PAGE', 'no memory taken by a read, every page back at the end'),
                              ('full', 'MOUSE-FULL', 'a read on a full machine gives the record and leaves physical page 0 alone')):
        try:
            text, looks = boot(args, mode)
            why = judge_page(text) if mode == 'page' else judge_full(text, looks)
        except Exception as e:  # a session that did not get to its end is the row's red
            why = [f'the session: {e!r}']
        print(f'{"FAIL" if why else "PASS"} {row} {args.firmware}: {"; ".join(why) if why else detail}', flush=True)
        failed += bool(why)
    return int(failed != 0)


if __name__ == '__main__':
    sys.exit(selftest() if sys.argv[1:] == ['--selftest'] else main())
