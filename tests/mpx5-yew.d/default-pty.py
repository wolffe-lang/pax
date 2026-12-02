#!/usr/bin/env python3
"""Exercise the default console command in a host PTY, not a framebuffer.

This fast integration row catches an editor pin/theme regression before the
real console matrix. It cannot prove keyboard delivery or framebuffer output.
"""
import argparse
import fcntl
import os
from pathlib import Path
import pty
import runpy
import select
import shlex
import struct
import subprocess
import termios
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ROW = runpy.run_path(str(HERE / 'colour.py'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--yew', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sample = args.out / 'keyword.lu'
    sample.write_bytes(ROW['SAMPLE'])
    home = args.out / 'home'
    home.mkdir(exist_ok=True)
    # Use the real console session command, including any planted theme flag,
    # without invoking a shell or inheriting a user's colour overrides.
    commands = (ROOT / 'user/console/yew-colour.keys').read_text().splitlines()
    command = next(line[5:] for line in commands if line.startswith('type env ') and 'TERM=linux yew ' in line)
    words = shlex.split(command)
    tail = words[words.index('yew') + 1:]
    assert tail[-1] == '/home/pax/keyword.lu'
    tail[-1] = str(sample.resolve())
    env = dict(HOME=str(home.resolve()), XDG_CONFIG_HOME=str(home.resolve() / 'config'),
               XDG_DATA_HOME=str(home.resolve() / 'data'), XDG_CACHE_HOME=str(home.resolve() / 'cache'),
               SHELL='/bin/sh', TERM='linux', PATH='/usr/bin:/bin',
               TMPDIR=os.environ['TMPDIR'], YEW_CLIPBOARD='none', YEW_TEST_FISH='')
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 50, 160, 0, 0))
    process = subprocess.Popen([str(args.yew.resolve()), *tail], cwd=args.out,
                               env=env, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    data = bytearray()
    deadline = time.monotonic() + 20
    seen = None
    passed = False
    try:
        while time.monotonic() < deadline and process.poll() is None:
            ready, _, _ = select.select([master], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                data.extend(chunk)
            if ROW['document_cells'](data) is not None:
                if seen is None:
                    seen = time.monotonic()
                if time.monotonic() - seen >= 1:
                    break
        (args.out / 'default.raw').write_bytes(data)
        passed = ROW['report_default'](data, 'console-pty')
        os.write(master, b'\x1b')
        # Drain redraws while allowing the standalone Escape to resolve, just
        # as the physical-key session waits before typing the command.
        stop = time.monotonic() + 1
        while time.monotonic() < stop:
            if select.select([master], [], [], 0.05)[0]:
                try:
                    os.read(master, 65536)
                except OSError:
                    break
        os.write(master, b':q!\r')
        stop = time.monotonic() + 10
        while process.poll() is None and time.monotonic() < stop:
            if select.select([master], [], [], 0.05)[0]:
                try:
                    os.read(master, 65536)
                except OSError:
                    break
        process.wait(timeout=2)
        if process.returncode != 0:
            print('FAIL yew-default-pty-exit status=' + str(process.returncode), flush=True)
            passed = False
    finally:
        os.close(master)
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
