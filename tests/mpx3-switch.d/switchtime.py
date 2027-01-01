#!/usr/bin/env python3
"""switchtime.py: press Ctrl+Alt+F2 and Ctrl+Alt+F1 at a guest running switchtime.c and read what each switch took.

    switchtime.py run SCREEN-RUN.py OUT LABEL -- QEMU ARGS...   (a monitor and a serial file are added)
    switchtime.py --selftest

OUT.serial is the guest's serial line. The picture before the keys, after one switch and after the way back are kept, and
the second must differ from the first and the third equal it: the keys do switch. Prints `SWITCH LABEL ...`, exit 0, when
the program saw as many switches as there were keys; `INVALID LABEL ...`, exit 1, otherwise.

The machine under the guest takes time from the loop too, now and then, in gaps far shorter than a switch's. A switch is a
group whose longest gap is at least half the middle group's; the others are counted and the longest of them is told.
`switchtime.py judge OUT.serial LABEL` reads a serial file again."""
from pathlib import Path
from statistics import median
import re
import runpy
import subprocess
import sys
import time

KEYS, HOLD = 12, 0.4


def judge(text, keys=KEYS):
    lines = re.findall(r'^st: .*$', text.replace('\r', ''), re.M)
    text = '\n'.join(lines)
    if 'st: done' not in lines or 'FAIL' in text:
        return None, 'the program did not finish: ' + (lines[-1] if lines else 'no line')
    grid = re.search(r'^st: grid (\d+x\d+), /proc/fb: (.*)$', text, re.M)
    quiet = re.search(r'^st: quiet took ([\d.]+) us in \d+ gaps, longest ([\d.]+) us, of (\d+) ms$', text, re.M)
    each = [(float(a), float(b)) for a, b in re.findall(r'^st: switch at \d+ ms: ([\d.]+) us, longest ([\d.]+) us$', text, re.M)]
    if not grid or not quiet:
        return None, 'a line is missing'
    half = median(b for _, b in each) / 2 if each else 0
    other = [b for _, b in each if b < half]
    each = [(a, b) for a, b in each if b >= half]
    if len(each) != keys:
        return None, f'{len(each)} switches seen for {keys} keys'
    idle = float(quiet[1]) / float(quiet[3]) * 200  # what 200 ms lose with no key
    took = [a - idle for a, _ in each]
    return (f'{median(took) / 1000:.3f} ms a switch ({min(took) / 1000:.3f} to {max(took) / 1000:.3f}), longest gap '
            f'{median(b for _, b in each) / 1000:.3f} ms, {keys} switches, grid {grid[1]}, 200 ms with no key lose '
            f'{idle / 1000:.3f} ms, framebuffer {grid[2]}, {len(other)} other gaps'
            + (f' of at most {max(other) / 1000:.3f} ms' if other else '')), ''


def run(helper, out, label, argv):
    monitor = runpy.run_path(helper)['Monitor']
    serial, sock = Path(out + '.serial'), out + '.mon'
    for p in (serial, Path(sock)):
        p.unlink(missing_ok=True)
    log = open(out + '.qemu.log', 'wb')
    p = subprocess.Popen([*argv, '-serial', f'file:{serial}', '-monitor', f'unix:{sock},server=on,wait=off'], stdout=log,
                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def wait(line, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end and p.poll() is None:
            if serial.exists() and re.search(rf'^st: {line}\r?$', serial.read_text(errors='replace'), re.M):
                return True
            time.sleep(0.05)
        return False

    try:
        m = monitor(sock, 30)

        def picture(name):
            shot = Path(f'{out}.{name}.ppm')
            m.cmd(f'screendump {shot}')
            return shot.read_bytes()

        if not wait('quiet', 90):
            return None, 'never ready'
        if not wait('switches', 60):
            return None, 'the quiet stretch never ended'
        time.sleep(2.0)  # the text is written, the loop runs
        for k in range(KEYS):
            m.cmd(f'sendkey ctrl-alt-f{2 - k % 2}')
            time.sleep(HOLD)
        if not wait('done', 30):
            return None, 'never done'
        # The program is over, so taking pictures costs its figures nothing.
        first = picture('1')
        m.cmd('sendkey ctrl-alt-f2'); time.sleep(HOLD)
        second = picture('2')
        m.cmd('sendkey ctrl-alt-f1'); time.sleep(HOLD)
        if second == first or picture('3') != first:
            return None, 'the pictures do not follow the keys'
        return judge(serial.read_text(errors='replace'))
    except (OSError, EOFError) as e:
        return None, f'the monitor: {e}'
    finally:
        p.kill()
        p.wait()


def selftest():
    good = ('st: grid 320x90, /proc/fb: none\nst: ready\nst: quiet\nst: quiet took 300.0 us in 60 gaps, longest 9.0 us, of 6000 ms\n'
            'st: switches\nst: switches took 9 us in 2 gaps, longest 4 us, of 6000 ms\n'
            'st: switch at 500 ms: 2010.0 us, longest 1990.0 us\nst: switch at 900 ms: 2030.0 us, longest 2000.0 us\nst: done\n')
    assert judge(good, 2)[0].startswith('2.010 ms a switch (2.000 to 2.020), longest gap 1.995 ms')
    assert judge(good, 3)[1] == '2 switches seen for 3 keys'
    noisy = good.replace('st: done', 'st: switch at 1200 ms: 900.0 us, longest 60.0 us\nst: done')
    assert judge(noisy, 2)[0].endswith('1 other gaps of at most 0.060 ms') and judge(noisy, 3)[1] == '2 switches seen for 3 keys'
    assert judge(good.replace('st: done\n', ''), 2)[0] is None
    print('PASS switchtime selftest')


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        selftest()
    elif sys.argv[1] == 'judge':
        said, why = judge(Path(sys.argv[2]).read_text(errors='replace'))
        print(f'SWITCH {sys.argv[3]} {said}' if said else f'INVALID {sys.argv[3]} {why}')
        sys.exit(0 if said else 1)
    else:
        at = sys.argv.index('--')
        said, why = run(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[at + 1:])
        print(f'SWITCH {sys.argv[4]} {said}' if said else f'INVALID {sys.argv[4]} {why}')
        sys.exit(0 if said else 1)
