#!/usr/bin/env python3
"""Read the existing sender's offsets, not an arbitrary earlier coloured frame."""
from pathlib import Path
import re
import runpy
import sys

ROW = runpy.run_path(str(Path(__file__).with_name('colour.py')))


def report_keys(data, route):
    match = re.search(rb'P: typed: ([0-9a-f ]+)\r?\n', data)
    got = bytes.fromhex(match[1].decode()) if match else b''
    expected = [('ctrl-alt-up', b'\x1b[1;7A'), ('ctrl-alt-down', b'\x1b[1;7B'),
                ('shift-tab', b'\x1b[Z'), ('right-shift-tab', b'\x1b[Z'),
                ('tab', b'\t'), ('ctrl-tab', b'\t'), ('alt-tab', b'\x1b\t'),
                ('ctrl-shift-tab', b'\t')]
    if route == 'ssh':
        # The SSH transport still sends only its existing Ctrl+Alt guards.
        expected = expected[:2]
    complete = len(got) == sum(len(value) for _, value in expected) + 1 and got[-1:] == b'.'
    passed = True
    offset = 0
    for name, want in expected:
        value = got[offset:offset + len(want)]
        offset += len(want)
        good = complete and value == want
        print(('PASS ' if good else 'FAIL ') + f'key-{name}-{route} got={value.hex()}', flush=True)
        passed = good and passed
    return passed


def main():
    directory, adapter = Path(sys.argv[1]), sys.argv[2]
    data = (directory / 'serial.log').read_bytes()
    passed = report_keys(data, adapter)
    marks = {}
    if (directory / 'dumps.txt').exists():
        for line in (directory / 'dumps.txt').read_text().splitlines():
            name, offset = line.split()
            marks[name] = int(offset)
    for name in ('default', 'colour'):
        if name not in marks or not 0 < marks[name] <= len(data):
            print(f'FAIL yew-colour-capture-{adapter}-{name} missing/invalid snapshot offset', flush=True)
            passed = False
            continue
        sample = data[:marks[name]]
        (directory / (name + '.raw')).write_bytes(sample)
        if name == 'default':
            passed = ROW['report_default'](sample, 'console-' + adapter) and passed
            passed = ROW['report_default_screen'](directory / 'default.ppm', 'console-' + adapter) and passed
        else:
            passed = ROW['report_colour'](sample, 'console-' + adapter) and passed
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
