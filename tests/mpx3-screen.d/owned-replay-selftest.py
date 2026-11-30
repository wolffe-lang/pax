#!/usr/bin/env python3
"""tests/mpx3-screen.d/owned-replay-selftest.py — tools/screen-ref's owned view held to the
owned console (notes/console-ownership.md), on synthetic kmain_console logs.

Once a session owns the console, the kernel keeps its lines off the screen while COM1 still
gets them, so a replay of COM1 has to leave out exactly the kernel lines written inside a
session (`owned_view`, `--owned`), and nothing else. This self-test shows that the replay did
not simply learn to ignore the fault:

  O1  inside run 1's session the child's exec and exit lines are left out; the run's own exit
      line ends the session; the kernel's lines after it (`user: frames free …`) and between
      runs (`run 2: …`) are kept
  O2  a `quiet` run (no exec line) is a session to the next run line
  O3  a program's own output that merely looks like a word (`user: alice`) is kept
  O4  a panic's lines are kept wherever they are
  O5  the fixed screen (the kernel's line kept off) equals the owned replay and differs from the
      plain one (what the kernel change does to the old comparison)
  O6  the old fault (the kernel's line drawn inside the session) differs from the owned replay:
      a kernel line drawn on an owned screen still fails the comparison
  O7  --owned on the command line: the same picture as owned_view

Exit 0 when every case held, 1 otherwise. No QEMU, no kernel: python3 and tools/screen-ref.
"""
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REF = runpy.run_path(str(ROOT / 'tools/screen-ref'))
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('PASS ' if ok else 'FAIL ') + 'owned-replay ' + name + ('' if ok else ': ' + detail))
    fails += not ok


view = REF.get('owned_view')
if view is None:
    check('owned_view', False, 'tools/screen-ref has no owned_view')
    sys.exit(1)

HEAD = b'PAX: the console\r\nkernel: x\r\n'
CHILD_EXEC = b'user: exec pid 2 cr3 0x1 entry 0x2 rsp 0x3 argc 1 envc 1, 1 PT_LOAD\r\n'
CHILD_EXIT = b'user: cat pid 2 exit_group 0 after 3 runs\r\n'
OWN_EXEC = b'user: exec pid 1 cr3 0x1 entry 0x2 rsp 0x3 argc 1 envc 1, 1 PT_LOAD\r\n'
OWN_EXIT = b'user: pelt pid 1 exit_group 0 after 9 runs\r\n'
AFTER = b'user: frames free 10 before, 9 with 1 processes, 10 after\r\n'
log = (HEAD + b'run 1: /bin/pelt\r\n' + OWN_EXEC + b'$ cat x\r\n' + CHILD_EXEC + b'hello\r\n' + CHILD_EXIT
       + b'$ ' + OWN_EXIT + AFTER + b'run 2: /bin/true\r\nrun: 2 commands\r\nPAX: init /bin/pelt ended with status 0; nothing left to run\r\nhalt\r\n')
v = view(log)
check('O1 the session\'s kernel lines left out', CHILD_EXEC not in v and CHILD_EXIT not in v and OWN_EXEC not in v and OWN_EXIT not in v,
      repr(v))
check('O1 the program\'s own output kept', b'$ cat x\r\nhello\r\n$ ' in v, repr(v))
check('O1 the lines after the session kept', AFTER in v and b'run 2: /bin/true\r\n' in v and b'halt\r\n' in v, repr(v))
q = HEAD + b'run 1: /bin/probe\r\nPAINT' + b'user: probe pid 1 syscall 16: refused: tty ioctl 0x000000000000541c, -ENOTTY\r\n' + b'DONE\r\nrun 2: /bin/dmesg\r\nuser: dmesg pid 2 syscall 16: refused: x, -ENOTTY\r\n'
qv = view(q)
check('O2 a quiet run is a session to the next run line', b'refused: tty ioctl' not in qv and b'PAINTDONE' in qv, repr(qv))
p = HEAD + b'run 1: /bin/sh\r\n$ echo user: alice\r\nuser: alice\r\n$ '
check('O3 a program\'s look-alike kept', view(p).count(b'user: alice') == 2, repr(view(p)))
f = HEAD + b'run 1: /bin/sh\r\n$ mce: bank 1 status 0xb2\r\nPANIC machine check vector 18 error 0x0\r\n'
check('O4 a panic kept', b'PANIC machine check' in view(f) and b'mce: bank 1' in view(f), repr(view(f)))
check('O1 a slice keeps its offsets\' meaning', view(log, 0, log.index(CHILD_EXIT)) == view(log)[:len(view(log, 0, log.index(CHILD_EXIT)))],
      'slice differs')

glyphs = REF['font_glyphs']()


def picture(data):
    t = REF['Term'](80, 25)
    for b in data:
        t.feed(b)
    return bytes(REF['render'](t, glyphs, 640, 400))


start = log.index(b'PAX: the console')
fixed_screen = picture(view(log, start))          # what the kernel draws now
old_screen = picture(log[start:])                 # the old fault: every line drawn
check('O5 the fixed screen is the owned replay', fixed_screen == picture(view(log, start)))
check('O5 the plain replay differs from the fixed screen', picture(log[start:]) != fixed_screen)
check('O6 the old fault differs from the owned replay', old_screen != picture(view(log, start)))

with tempfile.TemporaryDirectory(prefix='owned-replay-') as d:
    lp, dump = Path(d) / 'serial.log', Path(d) / 'dump.ppm'
    lp.write_bytes(log)
    dump.write_bytes(b'P6\n640 400\n255\n' + fixed_screen)
    r = subprocess.run([sys.executable, str(ROOT / 'tools/screen-ref'), '--owned', '--from', 'PAX: the console', '--size', '640x400',
                        '--compare', str(dump), str(lp)], capture_output=True, text=True)
    check('O7 --owned compares the fixed screen identical', r.returncode == 0, r.stdout + r.stderr)
    r = subprocess.run([sys.executable, str(ROOT / 'tools/screen-ref'), '--from', 'PAX: the console', '--size', '640x400',
                        '--compare', str(dump), str(lp)], capture_output=True, text=True)
    check('O7 without --owned the same screen differs', r.returncode == 1, r.stdout + r.stderr)
    dump.write_bytes(b'P6\n640 400\n255\n' + old_screen)
    r = subprocess.run([sys.executable, str(ROOT / 'tools/screen-ref'), '--owned', '--from', 'PAX: the console', '--size', '640x400',
                        '--compare', str(dump), str(lp)], capture_output=True, text=True)
    check('O7 --owned fails the old fault', r.returncode == 1, r.stdout + r.stderr)

print(('PASS' if not fails else 'FAIL') + ' owned-replay every case')
sys.exit(1 if fails else 0)
