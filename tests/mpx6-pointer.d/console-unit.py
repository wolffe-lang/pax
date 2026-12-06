#!/usr/bin/env python3
"""Execute the console's actual mouse policy and SGR encoder on the host.

Extract complete functions, not a second mouse encoder. The fixture replaces
hardware, tty storage and scheduler observations. It is not a driver/boot test.
Use an explicitly verified compiler at kernel/wolf.pin's version and commit.
"""
import argparse
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def function(text, name):
    start = text.index(f'fn {name}(')
    opening = text.index('{', start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


STUBS = '''
var protocol: u64 = 1003
var encoding: u64 = 1006
var keys: u64 = 0
var old_buttons: u64 = 0
var old_cell: u64 = 0
var position: u64 = 0
var event_buttons: u64 = 0
var dx: u64 = 0
var dy: u64 = 0
var alive: bool = true
var foreground: bool = true
var queued: u64 = 0
var wire: u64 = 0
var head: u64 = 0
var count: u64 = 0
fn sv(_t: u64, slot: u64) -> u64 {
    // # Safety: the fixture is single-threaded and owns all state.
    unsafe {
        if slot == C_KEYS { return keys }
        if slot == C_PBTN { return old_buttons }
        if slot == C_PCELL { return old_cell }
        if slot == C_PXY { return position }
        if slot == C_PSEEN || slot == C_MOWNER { return 1 }
        if slot == C_E { return queued }
        0
    }
}
fn put_sv(_t: u64, slot: u64, value: u64) {
    // # Safety: the fixture is single-threaded and owns all state.
    unsafe {
        if slot == C_PBTN { old_buttons = value }
        if slot == C_PCELL { old_cell = value }
        if slot == C_PXY { position = value }
    }
}
fn input(_t: u64, value: u64) {
    // # Safety: the fixture is single-threaded and owns the capture.
    unsafe {
        wire = ((wire & 0x00ffffffffffffff) << 8) | value
        if count < 8 { head = wire }
        count += 1
    }
}
fn bump(_t: u64, _slot: u64) {}
fn base(_t: u64) -> u64 { 0 }
fn lflag(_t: u64, _flag: u64) -> bool { false }
fn screen_cols() -> u64 { 80 }
fn screen_rows() -> u64 { 25 }
fn screen_scale() -> u64 { 1 }
// # Safety: the single-threaded fixture owns the observed mode state.
fn screen_mouse_protocol() -> u64 { unsafe { protocol } }
// # Safety: the single-threaded fixture owns the observed mode state.
fn screen_mouse_encoding() -> u64 { unsafe { encoding } }
fn screen_mouse_sets() -> u64 { 0 }
// # Safety: the single-threaded fixture owns the observed mode state.
fn screen_mouse_reset() { unsafe { protocol = 0; encoding = 0 } }
const sched_SLOTS: u64 = 64
// # Safety: the single-threaded fixture owns the scheduler observation.
fn sched_proc_slot(_pid: u64) -> u64 { unsafe { if alive { 0 } else { sched_SLOTS } } }
fn sched_proc_word(_slot: u64, field: u64) -> u64 {
    // # Safety: the single-threaded fixture owns the scheduler observation.
    unsafe { if field == 9 { if foreground { 1 } else { 2 } } else { 0 } }
}
fn sched_tty_pgrp_of(_tty: u64) -> u64 { 1 }
fn held(_dev: u64, buttons: u64, _gone: bool) -> u64 { buttons }
fn rd32(address: u64) -> u64 {
    // # Safety: the fixture is single-threaded and owns the event.
    unsafe {
        let offset = address - C_MREC * 8
        if offset == mouse_R_DEV { return 1 | (1 << 16) }
        if offset == mouse_R_X { return dx }
        if offset == mouse_R_Y { return dy }
        if offset == mouse_R_BUTTONS { return event_buttons }
        0
    }
}
'''


def source():
    text = (ROOT / 'kernel/console/console.lu').read_text()
    constants = '\n'.join(re.findall(
        r'^(?:pub )?(const (?:CON|K_\w+|C_\w+|RING|LINE_MAX|ICANON):[^\n]+)', text, re.M))
    mouse = (ROOT / 'kernel/mouse/mouse.lu').read_text()
    constants += '\n' + '\n'.join(re.findall(
        r'^pub (const (?:R_\w+|ABS|NEW|GONE):[^\n]+)', mouse, re.M))
    constants = re.sub(r'\b(R_\w+|ABS|NEW|GONE)\b', r'mouse_\1', constants)
    helpers = '\n'.join(function(text, name) for name in (
        'reporting', 'signed', 'slt', 'nudge', 'lowest', 'mods', 'digits',
        'input_num', 'sgr_report', 'pointer_record'))
    helpers = re.sub(r'\b(screen|sched|mouse)\.', r'\1_', helpers)
    body = ['fn main() -> int {', '// # Safety: this fixture owns all state.',
            'unsafe {', 'var failures: int = 0']
    # name, protocol, encoding, keys, old buttons, new buttons, dx, bytes
    sgr = lambda cb, col=3, end='M': f'\x1b[<{cb};{col};3{end}'.encode()
    cases = [
        ('normal-click', 1000, 1006, 0, 0, 1, 0, sgr(0)),
        ('normal-no-motion', 1000, 1006, 0, 0, 0, 8, b''),
        ('normal-no-drag', 1000, 1006, 0, 1, 1, 8, b''),
        ('button-no-hover', 1002, 1006, 0, 0, 0, 8, b''),
        ('button-drag', 1002, 1006, 0, 1, 1, 8, sgr(32, 4)),
        ('all-motion', 1003, 1006, 0, 0, 0, 8, sgr(35, 4)),
        ('right-drag', 1003, 1006, 0, 2, 2, 8, sgr(34, 4)),
        ('right-press', 1003, 1006, 0, 0, 2, 0, sgr(2)),
        ('right-release', 1003, 1006, 0, 2, 0, 0, sgr(2, end='m')),
        ('alt-click', 1002, 1006, 64, 0, 1, 0, sgr(8)),
        ('right-alt-click', 1002, 1006, 128, 0, 1, 0, sgr(8)),
        ('shift-ctrl-click', 1002, 1006, 1 | 4, 0, 1, 0, sgr(20)),
    ]
    for protocol in (0, 9, 1001):
        cases.append((f'unserved-{protocol}', protocol, 1006, 0, 0, 1, 0, b''))
    for encoding in (0, 1005, 1015, 1016):
        cases.append((f'unserved-encoding-{encoding}', 1003, encoding, 0, 0, 1, 0, b''))
    for name, protocol, encoding, keys, old, new, dx, expected in cases:
        body += ['old_cell = 2 | (2 << 32); position = 16 | (32 << 32)',
                 f'protocol = {protocol}; encoding = {encoding}; keys = {keys}',
                 f'old_buttons = {old}; event_buttons = {new}; dx = {dx}',
                 'wire = 0; head = 0; count = 0; queued = 0; alive = true; foreground = true',
                 'pointer_record()',
                 f'if count == {len(expected)} && head == {int.from_bytes(expected[:8], "big")} && wire == {int.from_bytes(expected[-8:], "big")} {{',
                 f'print("PASS mouse-{name}")', '} else {',
                 f'print("FAIL mouse-{name}"); failures += 1', '}']
    for name, setup in [('owner-gone', 'alive = false'),
                        ('background', 'foreground = false'),
                        ('whole-report-capacity', 'queued = RING - 2')]:
        body += ['protocol = 1003; encoding = 1006; keys = 0; old_buttons = 0; event_buttons = 1',
                 'dx = 0; wire = 0; head = 0; count = 0; queued = 0; alive = true; foreground = true',
                 setup, 'pointer_record()',
                 f'if count == 0 {{ print("PASS mouse-{name}") }}',
                 f'else {{ print("FAIL mouse-{name}"); failures += 1 }}']
    body += ['if failures > 0 { 1 } else { 0 }', '}', '}']
    return constants + '\n' + STUBS + helpers + '\n' + '\n'.join(body) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wolf', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    entry = args.out / 'mouse.lu'
    entry.write_text(source())
    (args.out / 'wolf.pkg').write_text('pkg { name: "console-mouse-test" version: "0.1.0" capabilities: [unsafe] }\n')
    binary = args.out / 'mouse'
    subprocess.run([str(args.wolf), 'build', '--no-cache', str(entry), '-o', str(binary)], check=True)
    return subprocess.run([str(binary)], check=False).returncode


if __name__ == '__main__':
    raise SystemExit(main())
