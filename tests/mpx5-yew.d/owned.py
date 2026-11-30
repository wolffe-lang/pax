#!/usr/bin/env python3
"""tests/mpx5-yew.d/owned.py — the owned console's rows on the session image
(notes/console-ownership.md), beside KLOG-FULLSCREEN-565 (ownership.py).

    owned.py refuse DIR        CONSOLE-OWNED-REFUSAL: a tty ioctl the console refuses by name,
                               asked by a full-screen program under `quiet`; its line (level 4)
                               on COM1 between the two pictures and in the ring (`<4>`), the
                               pictures byte-identical
    owned.py fatal DIR         CONSOLE-FATAL-DRAWS: a machine check while the probe owns the
                               screen; the halted screen holds `mce: bank 1 status …` and
                               `PANIC machine check vector 18 …` from column 0 in the default
                               colours (grey on black), the probe's marker still on its row
    owned.py loglevel DIR      CONSOLE-FATAL-LOGLEVEL: the same under `quiet loglevel=3`: the
                               panic on the screen although its level is not below 3
    owned.py unowned DIR       CONSOLE-UNOWNED-DRAWS: the session over, the kernel's closing lines
                               on the halted screen (`PAX: init /bin/as ended …`, then `halt`)
    owned.py inject SOCK DIR NAME   once DIR/dumps.txt names the picture NAME, QEMU's monitor on
                               SOCK (a third one, the row's own) gets `mce 0 1 0xb2… 0x5 0x0 0x0`
                               (tests/mpx6-nmi.d/inject.py's machine check: bank 1,
                               VAL|UC|EN|PCC, MCG status RIPV|MCIP)
    owned.py --selftest        every judge on synthetic screens drawn by tools/screen-ref: the
                               owned picture passes, the old overlay and each wrong picture fail

DIR holds serial.log, dumps.txt (tools/ps2-session's `NAME OFFSET` lines) and the pictures
(NAME.ppm; end.ppm is tools/qemu-halt's screendump of the halted machine). A picture is read
cell by cell: each 8x16 cell matched to the font's glyph in two of its colours, the colours
named by the PC palette (tools/screen-ref's). Each verdict is one line, `PASS ROW …` or
`FAIL ROW …` at column 0; exit 0 when the row held, 1 otherwise, 2 on a usage error.
"""
import re
import runpy
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REF = runpy.run_path(str(ROOT / 'tools/screen-ref'))
PALETTE = REF['PALETTE']
MARKER = 'KLOG_OWNER_MARKER'
HOLD_PAINT = b'\x1b[?1049h\x1b[?25l\x1b[0;31;44m\x1b[2J\x1b[2;7H' + MARKER.encode() + b'\x1b[2;7H'
REFUSAL = rb'user: klog-own pid ([0-9]+) syscall 16: refused: tty ioctl 0x000000000000541c, -ENOTTY\r\n'
MCE = 'mce 0 1 0xb200000000000000 0x5 0x0 0x0'

_glyphs = None


def glyph_table():
    global _glyphs
    if _glyphs is None:
        table = {}
        for cp, rows in sorted(REF['font_glyphs']().items()):
            if len(rows) == 16 and 32 <= cp < 127:
                table.setdefault(tuple(rows), cp)
        _glyphs = table
    return _glyphs


def read_cells(w, h, px):
    """Rows of (code point, fg, bg): -1 a cell no glyph explains; a uniform cell a space
    whose fg is None. Colours are PALETTE indices (None for another colour)."""
    glyphs = glyph_table()
    idx = {v: i for i, v in enumerate(PALETTE)}
    out = []
    for r in range(h // 16):
        row = []
        for c in range(w // 8):
            seen = {}
            for y in range(16):
                o = ((r * 16 + y) * w + c * 8) * 3
                for x in range(8):
                    v = (px[o + x * 3] << 16) | (px[o + x * 3 + 1] << 8) | px[o + x * 3 + 2]
                    seen[v] = seen.get(v, 0) + 1
            if len(seen) == 1:
                row.append((32, None, idx.get(next(iter(seen)))))
                continue
            found = None
            for fg in seen:
                for bg in seen:
                    if fg == bg or found:
                        continue
                    bits = []
                    for y in range(16):
                        o = ((r * 16 + y) * w + c * 8) * 3
                        b = 0
                        for x in range(8):
                            v = (px[o + x * 3] << 16) | (px[o + x * 3 + 1] << 8) | px[o + x * 3 + 2]
                            if v == fg:
                                b |= 0x80 >> x
                            elif v != bg:
                                b = -1
                                break
                        if b < 0:
                            break
                        bits.append(b)
                    if len(bits) == 16 and tuple(bits) in glyphs:
                        found = (glyphs[tuple(bits)], idx.get(fg), idx.get(bg))
            row.append(found or (-1, None, None))
        out.append(row)
    return out


def text(row):
    return ''.join('�' if cp < 0 else chr(cp) for cp, _, _ in row).rstrip(' ')


def picture(path):
    w, h, px = REF['read_ppm'](str(path))
    return read_cells(w, h, px)


def dumps(d):
    out = {}
    f = Path(d) / 'dumps.txt'
    if f.exists():
        for line in f.read_text().splitlines():
            name, off = line.split()
            out[name] = int(off)
    return out


def ring_after_session(data):
    """The `<PRI>TEXT` lines run 2's `dmesg -r -t` printed."""
    m = re.search(rb'(?m)^run 2: /bin/dmesg -r -t\r?$', data)
    if not m:
        return None
    return [ln.rstrip(b'\r') for ln in data[m.end():].split(b'\n')]


def judge_refuse(data, marks, before, after):
    why = []
    if b'quiet' not in (re.search(rb'(?m)^KLOG-CMDLINE ([^\r\n]*)', data) or [b'', b''])[1].split():
        why.append('the boot is not quiet')
    if 'before' not in marks or 'after' not in marks:
        return why + ['no before or after picture']
    delta = data[marks['before']:marks['after']]
    m = re.fullmatch(REFUSAL, delta)
    if not m:
        why.append(f'between the pictures COM1 has {delta[:160]!r}, not the refusal line alone')
    if not (before.startswith(b'P6\n') and len(set(before[64:])) > 1):
        why.append('the first picture is blank')
    elif before != after:
        why.append('the owned screen changed between the pictures')
    ring = ring_after_session(data) or []
    if m and (b'<4>' + m[0].rstrip(b'\r\n')) not in ring:
        why.append('the refusal is not in the ring at <4>')
    # The probe writes its report right after the screen's restore, on that line (no anchor at a
    # line's start), and the tty maps its CR LF to CR CR LF.
    if not re.search(rb'(?m)KLOG-REFUSED r=-1 errno=25\r*$', data):
        why.append('the probe was not told -ENOTTY')
    return why


def judge_fatal(cells, data, loglevel):
    why = []
    words = (re.search(rb'(?m)^KLOG-CMDLINE ([^\r\n]*)', data) or [b'', b''])[1].split()
    if b'quiet' not in words or ((b'loglevel=3' in words) != loglevel):
        why.append(f'the command line is {b" ".join(words)!r}')
    if not re.search(rb'(?m)^PANIC machine check vector 18 ', data):
        why.append('no machine-check panic on COM1')
    rows = [text(r) for r in cells]
    panic = [i for i, t in enumerate(rows) if t.startswith('PANIC machine check vector 18 ')]
    if not panic:
        why.append('the screen holds no line starting `PANIC machine check vector 18` at column 0'
                   f' (rows with PANIC: {[t[:60] for t in rows if "PANIC" in t]})')
    else:
        r = panic[-1]
        span = len('PANIC machine check vector 18')
        cols = {(fg, bg) for cp, fg, bg in cells[r][:span] if cp != 32}
        if cols != {(7, 0)}:
            why.append(f'the panic line is drawn in {sorted(cols, key=str)}, not grey on black')
        if not any(t.startswith('mce: bank 1 status 0x') for t in rows[:r]):
            why.append('no `mce: bank 1 status` line above the panic')
    if len(rows) < 2 or rows[1][6:6 + len(MARKER)] != MARKER:
        why.append(f"the probe's marker row reads {rows[1][:40] if len(rows) > 1 else ''!r}: a line drew over it")
    return why


def judge_unowned(cells, data):
    why = []
    if not re.search(rb'(?m)^PAX: init /bin/as ended with status 0; nothing left to run\r?$', data):
        why.append('no closing line on COM1')
    rows = [t for t in (text(r) for r in cells) if t.strip()]
    if rows[-2:] != ['PAX: init /bin/as ended with status 0; nothing left to run', 'halt']:
        why.append(f'the halted screen ends {rows[-2:]!r}')
    return why


def say(row, why, ok_text):
    if why:
        print(f'FAIL {row} ' + '; '.join(why), flush=True)
        return 1
    print(f'PASS {row} {ok_text}', flush=True)
    return 0


def inject(sock, d, name, limit=420.0):
    t0 = time.time()
    while name not in dumps(d):
        if time.time() - t0 > limit:
            print(f'inject: no {name} picture in {limit:.0f} s', flush=True)
            return 1
        time.sleep(0.2)
    time.sleep(0.5)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    t1 = time.time()
    while True:
        try:
            s.connect(sock)
            break
        except OSError:
            if time.time() - t1 > 20:
                print(f'inject: no monitor at {sock}', flush=True)
                return 1
            time.sleep(0.2)
    s.settimeout(5)

    def until_prompt():
        got = b''
        try:
            while b'(qemu)' not in got:
                b = s.recv(4096)
                if not b:
                    break
                got += b
        except (socket.timeout, TimeoutError):
            pass
        return got
    until_prompt()
    s.sendall((MCE + '\n').encode())
    reply = until_prompt()
    print(f'inject: {MCE} sent after the {name} picture (dump offset {dumps(d)[name]}); monitor: '
          f'{reply.decode(errors="replace").strip()[:200]!r}', flush=True)
    s.close()
    return 0


def run(kind, d):
    d = Path(d)
    data = (d / 'serial.log').read_bytes() if (d / 'serial.log').exists() else b''
    if kind == 'refuse':
        try:
            before, after = (d / 'before.ppm').read_bytes(), (d / 'after.ppm').read_bytes()
        except OSError:
            before = after = b''
        return say('CONSOLE-OWNED-REFUSAL', judge_refuse(data, dumps(d), before, after),
                   'the owned screen unchanged; the refusal line on COM1 and in the ring at <4>')
    try:
        cells = picture(d / 'end.ppm')
    except OSError:
        cells = []
    if kind in ('fatal', 'loglevel'):
        row = 'CONSOLE-FATAL-DRAWS' if kind == 'fatal' else 'CONSOLE-FATAL-LOGLEVEL'
        why = judge_fatal(cells, data, kind == 'loglevel') if cells else ['no picture of the halted machine']
        return say(row, why, 'the panic from column 0 in grey on black, the bank line above it, the marker kept')
    if kind == 'unowned':
        why = judge_unowned(cells, data) if cells else ['no picture of the halted machine']
        return say('CONSOLE-UNOWNED-DRAWS', why, 'the closing lines drawn once no session owns the console')
    print(__doc__, file=sys.stderr)
    return 2


def render(feed, w=1280, h=800):
    t = REF['Term'](w // 8, h // 16)
    for b in feed:
        t.feed(b)
    return bytes(REF['render'](t, REF['font_glyphs'](), w, h))


def selftest():
    fails = 0

    def check(name, why, want_ok):
        nonlocal fails
        ok = (not why) == want_ok
        print(('PASS' if ok else 'FAIL') + f' owned-selftest {name}' + ('' if ok else f': {why}'))
        fails += not ok

    banks = b'mce: MCG_CAP 0x0000000000000c0a MCG_STATUS 0x0000000000000005\r\nmce: bank 1 status 0xb200000000000000\r\n'
    panic = b'PANIC machine check vector 18 error 0x0000000000000000 rip 0x1 rsp 0x2 frame 0x3\r\n'
    head = b'KLOG-CMDLINE quiet\r\n'
    head3 = b'KLOG-CMDLINE quiet loglevel=3\r\n'
    reset = b'\x1b[0m\x1b[?25h\r\n'  # what kernel/screen's panic_reset leaves, in terminal terms
    owned = render(HOLD_PAINT + reset + banks + panic)
    overlay = render(HOLD_PAINT + banks + panic)           # the trunk's: drawn at the cursor, in the pen
    hidden = render(HOLD_PAINT)                            # loglevel=3 at the trunk: nothing drawn
    cells = lambda px: read_cells(1280, 800, px)
    check('fatal-owned-panic-drawn', judge_fatal(cells(owned), head + banks + panic, False), True)
    check('fatal-old-overlay', judge_fatal(cells(overlay), head + banks + panic, False), False)
    check('fatal-not-drawn', judge_fatal(cells(hidden), head + banks + panic, False), False)
    check('loglevel-drawn', judge_fatal(cells(owned), head3 + banks + panic, True), True)
    check('loglevel-hidden', judge_fatal(cells(hidden), head3 + banks + panic, True), False)
    check('loglevel-wrong-command-line', judge_fatal(cells(owned), head + banks + panic, True), False)
    end = b'run: 2 commands\r\nPAX: init /bin/as ended with status 0; nothing left to run\r\nhalt\r\n'
    check('unowned-drawn', judge_unowned(cells(render(b'$ exit\r\n' + end)), end), True)
    check('unowned-missing', judge_unowned(cells(render(b'$ exit\r\nrun: 2 commands\r\n')), end), False)
    line = b'user: klog-own pid 7 syscall 16: refused: tty ioctl 0x000000000000541c, -ENOTTY\r\n'
    data = head + b'KLOG-META parent=7 child=0 rows=50 cols=160\r\nKLOG-MODE refuse\r\n' + HOLD_PAINT
    marks = {'before': len(data), 'after': len(data) + len(line)}
    data += line + b'KLOG-REFUSED r=-1 errno=25\r\nrun 2: /bin/dmesg -r -t\r\n<4>' + line
    pic = b'P6\n1280 800\n255\n' + render(HOLD_PAINT)
    drawn = b'P6\n1280 800\n255\n' + render(HOLD_PAINT + line)
    check('refuse-owned', judge_refuse(data, marks, pic, pic), True)
    check('refuse-drawn', judge_refuse(data, marks, pic, drawn), False)
    check('refuse-not-in-ring', judge_refuse(data.replace(b'<4>user', b'<6>user'), marks, pic, pic), False)
    check('refuse-extra-output', judge_refuse(data, dict(marks, after=marks['after'] + 5), pic, pic), False)
    # COM1 as the probe really writes it (a hosted run's refuse.serial.log): the report follows the
    # screen's restore on the same line, and the tty's newline mapping doubles its carriage return.
    told = b'\x1b[0m\x1b[?1049l\x1b[?25hKLOG-REFUSED r=-1 errno=25\r\r\n'
    real = data.replace(b'KLOG-REFUSED r=-1 errno=25\r\n', told)
    check('refuse-owned-as-written', judge_refuse(real, marks, pic, pic), True)
    check('refuse-wrong-errno', judge_refuse(real.replace(b'errno=25', b'errno=22'), marks, pic, pic), False)
    check('refuse-not-refused', judge_refuse(real.replace(b'r=-1 errno=25', b'r=0 errno=0'), marks, pic, pic), False)
    check('refuse-not-told', judge_refuse(real.replace(told, b'\x1b[0m\x1b[?1049l\x1b[?25h\r\n'), marks, pic, pic), False)
    print(('PASS' if not fails else 'FAIL') + ' owned-selftest every judge')
    return 1 if fails else 0


def main(argv):
    if argv[1:] == ['--selftest']:
        return selftest()
    if len(argv) == 5 and argv[1] == 'inject':
        return inject(argv[2], argv[3], argv[4])
    if len(argv) == 3:
        return run(argv[1], argv[2])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
