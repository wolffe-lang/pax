"""A hidden session owns a different tty, input queue and cursor."""
from pathlib import Path
import re
import runpy
import sys

read_ppm = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/screen-ref'))['read_ppm']
ERRORS = {
    20: 'neither /dev/tty1 nor /dev/tty2 opens', 21: 'tty1 missing', 22: 'tty2 missing',
    23: 'tty1 not controlling or queues not empty', 24: 'tty1 reply not private',
    25: 'fork', 26: 'child did not exit normally', 27: 'tty1 owner or settings changed',
    28: 'tty1 reply or cursor changed', 30: 'setsid', 31: 'tty2 reopen', 32: 'tty2 not controlling',
    33: 'wrong controlling alias', 34: 'tty2 inherited tty1 modes', 35: 'tty2 modes', 36: 'tty2 winsize',
    37: 'wrong pending input before write', 38: 'hidden draw', 39: 'writev or poll on both',
    40: 'tty2 reply or poll after read', 41: 'sendfile', 42: 'cursor after sendfile',
}


def check(directory):
    log = (directory / 'serial.log').read_bytes().replace(b'\r', b'')
    ready, sep, rest = log.partition(b'lines: ready\n')
    checked, mark, rest = rest.partition(b'lines: checked\n')
    done, end, rest = rest.partition(b'lines: done\n')
    statuses = re.findall(rb'user: lines pid \d+ exit_group (\d+) after \d+ runs\n', rest)
    if not ready or not sep or not mark or not end or len(statuses) != 1:
        raise ValueError('missing guest or serial evidence')
    before = read_ppm(str(directory / 'lines-ready.ppm'))
    after = read_ppm(str(directory / 'lines-checked.ppm'))
    w, h, pixels = before
    if not w or not h or len(pixels) != 3 * w * h or len(set(pixels)) < 2 or before != after:
        raise ValueError('tty1 picture incomplete or changed')
    if int(statuses[0]):
        raise ValueError(ERRORS.get(int(statuses[0]), f'probe status {int(statuses[0])}'))
    if not re.search(rb'user: lines pid \d+ exit_group 0 after \d+ runs\n', checked):
        raise ValueError('no successful second session')
    if b'hidden-text' in checked or b'SECOND' in checked:
        raise ValueError('tty2 output on COM1')


if __name__ == '__main__':
    try:
        check(Path(sys.argv[1]))
    except (OSError, ValueError) as error:
        sys.exit(f'FAIL vt.lines {error}')
    print('PASS vt.lines two controlling sessions, private modes, poll, replies and pixels')
