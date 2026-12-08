#!/usr/bin/env python3
"""Offline offset/key controls for the existing console sender's records."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
plain = b'\x1b[?1049h\x1b[2J\x1b[4;5H\x1b[1;95mif\x1b[0;37m true { plain_word }'
REF = runpy.run_path(str(HERE.parents[1] / 'tools/screen-ref'))
GLYPHS = REF['font_glyphs']()


def screenshot(directory, data):
    term = REF['Term'](40, 8)
    for byte in data:
        term.feed(byte)
    term.visible = False
    pixels = REF['render'](term, GLYPHS, 320, 128)
    (directory / 'default.ppm').write_bytes(b'P6\n320 128\n255\n' + pixels)

colour = b'\x1b[?1049h\x1b[2J\x1b[4;5H\x1b[1;38;2;198;120;221mif\x1b[0;37m true { plain_word }'
failures = 0
for case in ('valid', 'missing-offset', 'stale-offset', 'ctrl-only', 'plain-shift-tab',
             'suffix', 'truncated', 'old-theme', 'wrong-framebuffer',
             'missing-framebuffer', 'truncated-framebuffer'):
    with tempfile.TemporaryDirectory(prefix='yew-console-fixture-', dir=os.environ['TMPDIR']) as temp:
        directory = Path(temp)
        keys = b'\x1b[1;7A\x1b[1;7B\x1b[Z\x1b[Z\t\t\x1b\t\t.'
        if case == 'ctrl-only':
            keys = keys.replace(b'\x1b[1;7A', b'\x1b[1;5A')
        elif case == 'plain-shift-tab':
            keys = keys.replace(b'\x1b[Z', b'\t')
        elif case == 'suffix':
            keys += b'x'
        elif case == 'truncated':
            keys = keys[:-2]
        default = plain.replace(b'95m', b'97m') if case == 'old-theme' else plain
        if case != 'missing-framebuffer':
            screenshot(directory, default.replace(b'95m', b'97m') if case == 'wrong-framebuffer' else default)
        if case == 'truncated-framebuffer':
            (directory / 'default.ppm').write_bytes(b'P6\n320 128\n255\n')
        before = b'P: typed: ' + keys.hex(' ').encode() + b'\r\n' + default
        full = before + b'\x1b[?1049l$ ' + colour
        (directory / 'serial.log').write_bytes(full)
        marks = f'default {len(before)}\n'
        if case != 'missing-offset':
            marks += f'colour {len(before) if case == "stale-offset" else len(full)}\n'
        (directory / 'dumps.txt').write_text(marks)
        result = subprocess.run([sys.executable, '-I', '-B', HERE / 'colour-results.py', directory, 'ps2'],
                                capture_output=True, text=True)
        good = (result.returncode == 0) == (case == 'valid')
        if case == 'missing-offset':
            good &= 'FAIL yew-colour-capture-ps2-colour' in result.stdout
        elif case == 'stale-offset':
            good &= 'FAIL yew-lu-keyword-colour-console-ps2' in result.stdout
        elif case == 'ctrl-only':
            good &= 'FAIL key-ctrl-alt-up-ps2' in result.stdout
        elif case == 'plain-shift-tab':
            good &= 'FAIL key-shift-tab-ps2' in result.stdout
        elif case == 'old-theme':
            good &= 'FAIL yew-lu-default-keyword-colour-console-ps2' in result.stdout
        elif case.endswith('framebuffer'):
            good &= 'FAIL yew-lu-default-framebuffer-colour-console-ps2' in result.stdout
        print(('PASS ' if good else 'FAIL ') + 'yew-console-record-' + case)
        failures += not good
raise SystemExit(int(bool(failures)))
