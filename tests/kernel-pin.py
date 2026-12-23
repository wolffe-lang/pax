#!/usr/bin/env python3
"""tests/kernel-pin.py — every place that names the kernel's compiler agrees with kernel/wolf.pin.

kernel/wolf.pin names the wolf release every kernel and the kernel's own user tools are built with (tools/fetch-wolf).
A few files state that release in prose or in a printed line, and nothing else holds them to the pin: a pin move that
misses one leaves the tour printing, or the README stating, a compiler the kernel is no longer built with. One row a
site, each read from the tree, no build and no network:

  KPIN-SHAPE    kernel/wolf.pin is a release pin: WOLF_VERSION, WOLF_URL (that version's x86_64 Linux archive on the
                wolf-lang releases), WOLF_SHA256 (64 hex), WOLF_PIN_COMMIT (40 hex), LUPIN_VERSION, LUPIN_SHA256
  KPIN-TOUR     kernel/pax_tour/pax_tour.lu prints `wolf VERSION, target x86_64-unknown-none` once (tests/tour holds
                the printed line to the pin too, but only after a build and a boot)
  KPIN-README   README.md's toolchain table: `| wolf | the build compiler (`kernel/wolf.pin`) | VERSION |`
  KPIN-KREADME  kernel/README.md: "`wolf.pin` names wolf: the VERSION release archive"
  KPIN-BOOT     docs/BOOT.md: "The pinned compiler is wolf VERSION"

  python3 -I -B tests/kernel-pin.py [ROOT]      the rows for a checkout (exit 1 when any is red)
  python3 -I -B tests/kernel-pin.py --selftest  each row red on a synthetic tree with its site stale, and green on one
                                                where every site agrees
"""
import re
import sys
import tempfile
from pathlib import Path

ROWS = ('KPIN-SHAPE', 'KPIN-TOUR', 'KPIN-README', 'KPIN-KREADME', 'KPIN-BOOT')
SITES = {
    'KPIN-TOUR': ('kernel/pax_tour/pax_tour.lu', r'log\.line\("wolf ([0-9][0-9A-Za-z.+-]*), target x86_64-unknown-none'),
    'KPIN-README': ('README.md', r'^\| wolf \| the build compiler \(`kernel/wolf\.pin`\) \| ([^ |]+) \|$'),
    'KPIN-KREADME': ('kernel/README.md', r'`wolf\.pin` names wolf: the ([^ ]+) release archive'),
    'KPIN-BOOT': ('docs/BOOT.md', r'The pinned compiler is wolf ([0-9][0-9A-Za-z.+-]*[0-9A-Za-z])'),
}
HEX = re.compile(r'^[0-9a-f]+$')
VERSION = re.compile(r'^[0-9]+\.[0-9]+\.[0-9]+$')


def read_pin(path):
    """KEY=VALUE lines of a pin file, comments and blank lines skipped (the file is sourced by tools/lib.sh)."""
    pin = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        pin[key.strip()] = value.strip()
    return pin


def shape(pin):
    """Why the pin is not a well-formed release pin, or '' when it is."""
    if pin.get('WOLF_LANG_COMMIT'):
        return 'a source pin (WOLF_LANG_COMMIT): the kernel is pinned to a release archive by digest'
    v = pin.get('WOLF_VERSION', '')
    if not VERSION.match(v):
        return f'WOLF_VERSION {v!r} is not MAJOR.MINOR.PATCH'
    url = f'https://github.com/wolffe-lang/wolf-lang/releases/download/v{v}/wolf-{v}-x86_64-unknown-linux-gnu.tar.gz'
    if pin.get('WOLF_URL') != url:
        return f'WOLF_URL is {pin.get("WOLF_URL")!r}, not {url!r}'
    for key, n in (('WOLF_SHA256', 64), ('WOLF_PIN_COMMIT', 40), ('LUPIN_SHA256', 64)):
        value = pin.get(key, '')
        if len(value) != n or not HEX.match(value):
            return f'{key} is not {n} lowercase hex'
    if not VERSION.match(pin.get('LUPIN_VERSION', '')):
        return f'LUPIN_VERSION {pin.get("LUPIN_VERSION")!r} is not MAJOR.MINOR.PATCH'
    return ''


def rows(root):
    """[(row, ok, detail)] for the tree at root, every row in ROWS order."""
    root = Path(root)
    out = []
    pin_path = root / 'kernel/wolf.pin'
    if not pin_path.is_file():
        return [(r, False, 'no kernel/wolf.pin') for r in ROWS]
    pin = read_pin(pin_path)
    why = shape(pin)
    out.append(('KPIN-SHAPE', not why, why or f'wolf {pin["WOLF_VERSION"]} by digest, lupin {pin["LUPIN_VERSION"]}'))
    want = pin.get('WOLF_VERSION', '')
    for row, (rel, pattern) in SITES.items():
        path = root / rel
        if not path.is_file():
            out.append((row, False, f'no {rel}'))
            continue
        found = re.findall(pattern, path.read_text(), re.M)
        if len(found) != 1:
            out.append((row, False, f'{rel} names the compiler {len(found)} times, 1 wanted'))
        elif found[0] != want:
            out.append((row, False, f'{rel} says wolf {found[0]}, kernel/wolf.pin says {want}'))
        else:
            out.append((row, True, f'{rel} says wolf {want}'))
    return out


def report(root):
    bad = 0
    for row, ok, detail in rows(root):
        print(f'{"PASS" if ok else "FAIL"} {row}: {detail}')
        bad += not ok
    print(f'kernel-pin: {len(ROWS) - bad} of {len(ROWS)} rows green')
    return 1 if bad else 0


# --- the self-test -------------------------------------------------------------------------------------------------
GOOD_PIN = ('# a comment\nWOLF_VERSION=9.8.7\n'
            'WOLF_URL=https://github.com/wolffe-lang/wolf-lang/releases/download/v9.8.7/wolf-9.8.7-x86_64-unknown-linux-gnu.tar.gz\n'
            f'WOLF_SHA256={"a" * 64}\nWOLF_PIN_COMMIT={"b" * 40}\nLUPIN_VERSION=0.1.99\nLUPIN_SHA256={"c" * 64}\n')
GOOD = {
    'kernel/pax_tour/pax_tour.lu': '    log.line("wolf 9.8.7, target x86_64-unknown-none; every line below is printed by this kernel")\n',
    'README.md': '| Program | What it is | Pin |\n|---|---|---|\n| wolf | the build compiler (`kernel/wolf.pin`) | 9.8.7 |\n'
                 '| wolf, dev | the dev image\'s compiler | 0.2.39 |\n',
    'kernel/README.md': '- `wolf.pin` names wolf: the 9.8.7 release archive by digest (and its history)\n',
    'docs/BOOT.md': 'The pinned compiler is wolf 9.8.7, which has the seam.\n',
}
STALE = {
    'KPIN-TOUR': ('kernel/pax_tour/pax_tour.lu', '9.8.7, target', '9.8.6, target'),
    'KPIN-README': ('README.md', '| 9.8.7 |', '| 9.8.6 |'),
    'KPIN-KREADME': ('kernel/README.md', 'the 9.8.7 release', 'the 9.8.6 release'),
    'KPIN-BOOT': ('docs/BOOT.md', 'wolf 9.8.7,', 'wolf 9.8.6,'),
}


def tree(base, pin=GOOD_PIN, edit=None, drop=None):
    for rel, text in GOOD.items():
        if rel == drop:
            continue
        if edit and edit[0] == rel:
            assert edit[1] in text, edit
            text = text.replace(edit[1], edit[2])
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (base / 'kernel').mkdir(exist_ok=True)
    (base / 'kernel/wolf.pin').write_text(pin)
    return base


def selftest():
    cases = 0

    def expect(name, root, red):
        nonlocal cases
        got = {r for r, ok, _ in rows(root) if not ok}
        if got != set(red):
            sys.exit(f'kernel-pin selftest: {name}: red {sorted(got)}, wanted {sorted(red)}')
        cases += 1

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        expect('every site agrees', tree(t / 'good'), [])
        for row, (rel, old, new) in STALE.items():
            expect(f'{row} stale', tree(t / row, edit=(rel, old, new)), [row])
            expect(f'{row} missing', tree(t / (row + '-gone'), drop=rel), [row])
        doubled = tree(t / 'doubled')
        p = doubled / 'docs/BOOT.md'
        p.write_text(p.read_text() * 2)
        expect('a site named twice', doubled, ['KPIN-BOOT'])
        moved = GOOD_PIN.replace('9.8.7', '9.8.8')
        expect('the pin moved alone', tree(t / 'moved', pin=moved), list(STALE))
        src = f'WOLF_LANG_COMMIT={"d" * 40}\nLUPIN_VERSION=0.1.99\nLUPIN_SHA256={"c" * 64}\n'
        expect('a source pin', tree(t / 'source', pin=src), ROWS)
        expect('a short digest', tree(t / 'short', pin=GOOD_PIN.replace('a' * 64, 'a' * 63)), ['KPIN-SHAPE'])
        expect('another release URL', tree(t / 'url', pin=GOOD_PIN.replace('/v9.8.7/', '/v9.8.6/')), ['KPIN-SHAPE'])
    print(f'kernel-pin selftest: {cases} cases ok')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) > 2:
        sys.exit('usage: kernel-pin.py [ROOT] | --selftest')
    sys.exit(report(sys.argv[1] if len(sys.argv) == 2 else Path(__file__).resolve().parents[1]))
