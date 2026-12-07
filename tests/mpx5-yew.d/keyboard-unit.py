#!/usr/bin/env python3
"""Run the console's actual shared key table with isolated state and input.

No mapping is reimplemented: extract the complete keyboard helpers and event
handler from console.lu. Only the unrelated timer reference is stubbed. This
host row complements, and does not replace, PS/2 and USB typed QEMU sessions.
The arrow chords of the PS/2 census in tests/mpx5-yew (Y3) are replayed too,
so an encoding change and a stale census entry disagree here before a boot.
Pass an explicitly verified Wolf binary; never select a compiler from PATH.
"""
import argparse
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
# Set-1 key codes (0x100 for the E0 prefix) of the QEMU key names that the
# Y3 census in tests/mpx5-yew types for its arrow chords.
CENSUS_KEYS = {'shift': 0x2a, 'ctrl': 0x1d, 'alt': 0x38, 'alt_r': 0x138,
               'up': 0x148, 'down': 0x150, 'right': 0x14d, 'left': 0x14b}
STUBS = '''
var ps2_keys: u64 = 0
var usb_keys: u64 = 0
var entry: u64 = 0
var wire: u64 = 0
var count: u64 = 0
fn sv(_t: u64, slot: u64) -> u64 {
    // # Safety: the harness runs on one thread and owns this isolated state.
    unsafe { match slot { 0 => 1, 14 => ps2_keys, 30 => usb_keys, 29 => entry, _ => 0 } }
}
fn put_sv(_t: u64, slot: u64, value: u64) {
    // # Safety: the harness runs on one thread and owns this isolated state.
    unsafe {
        if slot == 14 { ps2_keys = value }
        if slot == 30 { usb_keys = value }
        if slot == 29 { entry = value }
    }
}
fn input(_t: u64, value: u64) {
    // # Safety: only the single-threaded harness writes the capture.
    unsafe { wire = (wire << 8) | value; count += 1 }
}
fn bump(_t: u64, _slot: u64) {}
fn pointer_drain() {}
fn typed_at(_source: u64) {}
fn ticks() -> u64 { 0 }
'''


def census():
    """The Y3 census's arrow chords, each pressed in order as `sendkey` does."""
    text = (ROOT / 'tests/mpx5-yew').read_text()
    table = re.search(r'^PS2_TABLE="([^"]*)"', text, re.M).group(1).split()
    cases = []
    for entry in table:
        chord, _, want = entry.partition(':')
        *modifiers, key = chord.split('-')
        if key in ('up', 'down', 'right', 'left') and all(m in CENSUS_KEYS for m in modifiers):
            wire = bytes.fromhex(want)
            cases.append((f'census-{chord}', [CENSUS_KEYS[m] for m in modifiers],
                          CENSUS_KEYS[key], int.from_bytes(wire, 'big'), len(wire)))
    held = {m for _name, modifiers, *_rest in cases for m in modifiers}
    missing = sorted(k for k in ('shift', 'ctrl', 'alt', 'alt_r') if CENSUS_KEYS[k] not in held)
    if missing:
        raise SystemExit(f'the Y3 census has no arrow chord with {", ".join(missing)}')
    return cases


def source():
    text = (ROOT / 'kernel/console/console.lu').read_text()
    constants = '\n'.join(re.findall(r'^(?:pub )?(const (?:CON|K_\w+|C_\w+):[^\n]+)', text, re.M))
    helpers = text[text.index('fn key_base('):text.index('/// One byte from the i8042')]
    event = text[text.index('pub fn key_event('):text.index('/// Wait for the i8042')]
    event = event.replace('timer.ticks()', 'ticks()').replace('pub fn key_event', 'fn key_event')
    body = ['fn main() -> int {', '// # Safety: no other thread uses this test state.',
            'unsafe {', 'var failures: int = 0']
    cases = [('shift-tab', [0x2a], 0x1b5b5a, 3),
             ('right-shift-tab', [0x36], 0x1b5b5a, 3),
             ('tab', [], 9, 1), ('ctrl-tab', [0x1d], 9, 1),
             ('alt-tab', [0x38], 0x1b09, 2),
             ('ctrl-shift-tab', [0x1d, 0x2a], 9, 1),
             ('alt-shift-tab', [0x38, 0x2a], 0, 0),
             ('altgr-shift-tab', [0x138, 0x2a], 9, 1)]
    cases = [(name, modifiers, 15, expected, length)
             for name, modifiers, expected, length in cases]
    for direction, code, final in [('up', 0x148, 'A'), ('down', 0x150, 'B'),
                                   ('right', 0x14d, 'C'), ('left', 0x14b, 'D')]:
        for name, modifiers, parameter in [('plain', [], 1), ('shift', [0x2a], 2),
                ('alt', [0x38], 3), ('right-alt', [0x138], 3),
                ('ctrl', [0x1d], 5), ('ctrl-alt', [0x1d, 0x38], 7),
                ('ctrl-right-alt', [0x11d, 0x138], 7),
                ('shift-ctrl-alt', [0x36, 0x11d, 0x38], 8)]:
            wire = ('\x1b[' + (f'1;{parameter}' if parameter > 1 else '') + final).encode()
            cases.append((f'{name}-{direction}', modifiers, code,
                          int.from_bytes(wire, 'big'), len(wire)))
    cases += [('alt-shift-a', [0x38, 0x2a], 0x1e, 0x1b41, 2),
              ('altgr-2', [0x138], 3, 64, 1),
              ('altgr-a-entry', [0x138], 0x1e, 0, 0)]
    for adapter in ('ps2', 'usb'):
        usb = 'true' if adapter == 'usb' else 'false'
        for name, modifiers, key, expected, length in cases + (census() if adapter == 'ps2' else []):
            body += ['ps2_keys = 0; usb_keys = 0; entry = 0; wire = 0; count = 0']
            body += [f'key_event({code}, true, {usb})' for code in modifiers]
            body += [f'key_event({key}, true, {usb})', f'key_event({key}, false, {usb})',
                     f'if wire == {expected} && count == {length} {{',
                     f'print("PASS key-{name}-{adapter}")', '} else {',
                     f'print("FAIL key-{name}-{adapter}"); failures += 1', '}']
            body += [f'key_event({code}, false, {usb})' for code in reversed(modifiers)]
            body += ['wire = 0; count = 0', f'key_event(15, true, {usb})',
                     'if wire == 9 && count == 1 {',
                     f'print("PASS key-release-{name}-{adapter}")', '} else {',
                     f'print("FAIL key-release-{name}-{adapter}"); failures += 1', '}']
    # A modifier held on one adapter must still affect the other adapter.
    body += ['ps2_keys = 0; usb_keys = 0; wire = 0; count = 0',
             'key_event(54, true, false); key_event(15, true, true)',
             'if wire == 0x1b5b5a && count == 3 { print("PASS key-cross-adapter-shift-tab") }',
             'else { print("FAIL key-cross-adapter-shift-tab"); failures += 1 }',
             'if failures > 0 { 1 } else { 0 }', '}', '}']
    return constants + '\n' + STUBS + helpers + event + '\n'.join(body) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wolf', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    entry = args.out / 'keyboard.lu'
    entry.write_text(source())
    (args.out / 'wolf.pkg').write_text('pkg { name: "console-keyboard-test" version: "0.1.0" capabilities: [unsafe] }\n')
    binary = args.out / 'keyboard'
    subprocess.run([str(args.wolf), 'build', '--no-cache', str(entry), '-o', str(binary)], check=True)
    return subprocess.run([str(binary)], check=False).returncode


if __name__ == '__main__':
    raise SystemExit(main())
