#!/usr/bin/env python3
"""tests/mpx3-screen's colour rows (px226): what the screen does with each
colour form, held to xterm's colours as written here (the cube's levels
0, 95, 135, 175, 215, 255, the greys 8 + 10 i, RGB as given), not read
from tools/screen-ref.

  colours.py cells LOG
      V11: the `cell: <sgr> <fg> <bg>` lines kmain_screen printed (its
      probe row read back from the screen's grid, kernel/screen's
      `cell_colour`), each colour `p` (one of the sixteen) or `d` (a direct
      colour) and its 0xRRGGBB, equal to PROBES line for line.
  colours.py pixels DUMP GRID
      V10: the same probe row in the screendump: the row the reference grid
      (tools/screen-ref --grid) shows starting `probes:`, probe i at column
      7 + i, each cell's pixels its foreground where the font's glyph is set
      and its background elsewhere (a full block shows the foreground alone,
      a space the background alone, an `X` both).
  colours.py printf DUMP GRID
      V12: pelt's printf row (user/console/pelt-colour.keys): the row
      starting `rgb:`, its cells 4, 5 and 6 a block in the default colour
      (aaaaaa), a block in 38;2;1;2;3 (010203) and a space in 48;5;196
      (ff0000).
Prints a PASS or FAIL line a probe and a last line; exit 0 when every
probe held, 1 otherwise, 2 on a usage error or an unreadable input."""
import pathlib
import re
import runpy
import sys

here = pathlib.Path(__file__).resolve().parent
ref = runpy.run_path(str(here.parents[1] / 'tools/screen-ref'))

BLOCK, SPACE, X = 0x2588, 0x20, 0x58
# kmain_screen's probes, in its order: the SGR after SGR 0, what it is
# written on, and the colours the cell holds (`p`/`d` and 0xRRGGBB).
PROBES = [
    ('38;2;255;0;0', BLOCK, 'dff0000', 'p000000'),
    ('38;2;1;2;3', BLOCK, 'd010203', 'p000000'),
    ('38;2;170;170;170', BLOCK, 'daaaaaa', 'p000000'),   # the default's pixels, not the default
    ('48;2;0;0;255', SPACE, 'paaaaaa', 'd0000ff'),
    ('48;2;18;52;86', SPACE, 'paaaaaa', 'd123456'),
    ('38;5;1', BLOCK, 'paa0000', 'p000000'),            # 0-15: the palette's
    ('38;5;9', BLOCK, 'pff5555', 'p000000'),
    ('48;5;9', SPACE, 'paaaaaa', 'pff5555'),            # bright, as xterm's
    ('38;5;16', BLOCK, 'd000000', 'p000000'),
    ('38;5;21', BLOCK, 'd0000ff', 'p000000'),
    ('38;5;46', BLOCK, 'd00ff00', 'p000000'),
    ('38;5;196', BLOCK, 'dff0000', 'p000000'),
    ('38;5;231', BLOCK, 'dffffff', 'p000000'),
    ('38;5;232', BLOCK, 'd080808', 'p000000'),
    ('38;5;244', BLOCK, 'd808080', 'p000000'),
    ('38;5;255', BLOCK, 'deeeeee', 'p000000'),
    ('48;5;17', SPACE, 'paaaaaa', 'd00005f'),
    ('48;5;250', SPACE, 'paaaaaa', 'dbcbcbc'),
    ('38;2;255;0;0;39', BLOCK, 'paaaaaa', 'p000000'),   # 39: the default again, bold untouched
    ('48;2;0;0;255;49', SPACE, 'paaaaaa', 'p000000'),
    ('38;2;255;128;0;48;2;0;64;0;7', X, 'd004000', 'dff8000'),  # inverse swaps two direct colours whole
    ('1;38;2;0;128;255', BLOCK, 'd0080ff', 'p000000'),  # bold leaves a direct colour
    ('1;31', BLOCK, 'pff5555', 'p000000'),              # and brightens the sixteen as before
    ('31;7', X, 'p000000', 'paa0000'),
    ('1;7;48;2;10;20;30', X, 'd0a141e', 'paaaaaa'),
    ('58;2;1;2;3', BLOCK, 'paaaaaa', 'p000000'),        # the underline's colour: read, not drawn
    ('58;5;196', BLOCK, 'paaaaaa', 'p000000'),
    ('4:3', BLOCK, 'p00aaaa', 'p000000'),               # 4:n the underline's style: underline's colour
    ('4:3;24', BLOCK, 'paaaaaa', 'p000000'),
    ('2;38;2;200;100;50', BLOCK, 'd854221', 'p000000'),  # dim over a direct colour: 2/3 of each channel
    ('58:2::1:2:3', BLOCK, 'paaaaaa', 'p000000'),       # 58's colon form, read whole
    ('3;38;2;200;100;50', BLOCK, 'dc86432', 'p000000'),  # italic keeps a direct colour
    ('4;38;2;200;100;50', X, 'dc86432+u', 'p000000'),    # underline keeps it, and lights row 15
    ('38;2;1;2;3;4:3', SPACE, 'd010203+u', 'p000000'),   # 4:3 the same, on a space: row 15 alone
]
UL_ROW = 15  # the underline row's glyph row


def die(msg):
    sys.stderr.write('colours.py: %s\n' % msg)
    sys.exit(2)


def rgb(word):
    return int(word[1:7], 16)


def cells(log):
    data = pathlib.Path(log).read_bytes().replace(b'\r', b'').decode('utf-8', 'replace')
    got = re.findall(r'^cell: (\S+) (\S+) (\S+)$', data, re.M)
    bad = 0
    for i, (sgr, _on, fg, bg) in enumerate(PROBES):
        if i >= len(got):
            print('FAIL V11 %s: no readback line' % sgr)
            bad += 1
            continue
        g = got[i]
        if g == (sgr, fg, bg):
            print('PASS V11 %s: %s %s' % (sgr, fg, bg))
        else:
            print('FAIL V11 %s: the cell holds %s, want %s %s' % (sgr, ' '.join(g), fg, bg))
            bad += 1
    if len(got) > len(PROBES):
        print('FAIL V11: %d readback lines, %d probes' % (len(got), len(PROBES)))
        bad += 1
    print('V11: %d of %d probes\' cells hold their colours' % (max(0, len(PROBES) - bad), len(PROBES)))
    return bad == 0


def cell_pixels(w, px, row, col):
    out = []
    for y in range(16):
        o = ((row * 16 + y) * w + col * 8) * 3
        out.append([(px[o + x * 3] << 16) | (px[o + x * 3 + 1] << 8) | px[o + x * 3 + 2] for x in range(8)])
    return out


def held(w, h, px, glyphs, row, col, cp, fg, bg, ul=False):
    """None when cell (row, col) is code point cp in fg on bg, pixel for
    pixel (with `ul`, its glyph's underline row lit); else what differs."""
    if (row + 1) * 16 > h or (col + 1) * 8 > w:
        return 'outside the dump'
    bits = list(glyphs[cp])
    if ul:
        bits[UL_ROW] = 0xFF
    pix = cell_pixels(w, px, row, col)
    seen = {}
    for y in range(16):
        for x in range(8):
            want = fg if bits[y] & (0x80 >> x) else bg
            if pix[y][x] != want:
                seen.setdefault((pix[y][x], want), 0)
                seen[(pix[y][x], want)] += 1
    if not seen:
        return None
    return ', '.join('%d pixels %06x, want %06x' % (n, g, wnt) for (g, wnt), n in sorted(seen.items()))


def find_row(grid, prefix):
    rows = pathlib.Path(grid).read_text(encoding='utf-8').splitlines()
    at = [i for i, r in enumerate(rows) if r.startswith(prefix)]
    return at[-1] if at else None


def pixels(dump, grid):
    w, h, px = ref['read_ppm'](dump)
    glyphs = ref['font_glyphs']()
    r = find_row(grid, 'probes:')
    if r is None:
        print('FAIL V10: no `probes:` row on the reference\'s screen')
        return False
    bad = 0
    for i, (sgr, on, fg, bg) in enumerate(PROBES):
        why = held(w, h, px, glyphs, r, 7 + i, on, rgb(fg), rgb(bg), fg.endswith('+u'))
        if why is None:
            print('PASS V10 %s: row %d column %d drawn %s on %s' % (sgr, r, 7 + i, fg[1:], bg[1:]))
        else:
            print('FAIL V10 %s: row %d column %d: %s' % (sgr, r, 7 + i, why))
            bad += 1
    print('V10: %d of %d probes drawn in their colours' % (len(PROBES) - bad, len(PROBES)))
    return bad == 0


def printf(dump, grid):
    w, h, px = ref['read_ppm'](dump)
    glyphs = ref['font_glyphs']()
    r = find_row(grid, 'rgb:')
    if r is None:
        print('FAIL V12: no `rgb:` row on the reference\'s screen')
        return False
    bad = 0
    for col, cp, fg, bg, what in ((4, BLOCK, 0xaaaaaa, 0x000000, 'the default'), (5, BLOCK, 0x010203, 0x000000, '38;2;1;2;3'),
                                  (6, SPACE, 0x010203, 0xff0000, '48;5;196')):
        why = held(w, h, px, glyphs, r, col, cp, fg, bg)
        if why is None:
            print('PASS V12 %s: row %d column %d' % (what, r, col))
        else:
            print('FAIL V12 %s: row %d column %d: %s' % (what, r, col, why))
            bad += 1
    print('V12: %d of 3 printf cells drawn in their colours' % (3 - bad))
    return bad == 0


def main():
    a = sys.argv[1:]
    try:
        if a[:1] == ['cells'] and len(a) == 2:
            ok = cells(a[1])
        elif a[:1] == ['pixels'] and len(a) == 3:
            ok = pixels(a[1], a[2])
        elif a[:1] == ['printf'] and len(a) == 3:
            ok = printf(a[1], a[2])
        else:
            die(__doc__.strip().splitlines()[0])
    except OSError as e:
        die(str(e))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
