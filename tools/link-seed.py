#!/usr/bin/env python3
"""link-seed.py: the order and the gaps a seed gives a kernel's link (tools/build-kernel --link-seed).

  link-seed.py draw SEED COUNT                      `order I...` and `gaps N...` for COUNT objects, both empty for seed 0
  link-seed.py script SEED KERNEL.LD OUT.LD OBJ...  the linker script for these objects, and on stdout the same two lines with the objects in the order's place

One kernel linked in another order is the same program at other addresses, and may still be several percent faster or slower. So one link of each of two kernels does
not say which kernel is faster. Link each with several seeds, and compare drawn links with drawn links alone, never with the built kernel (seed 0): the gaps cost
something in themselves (pax#1128).

The draw is SHA-256 of a fixed text with the seed and a number: the same on every machine and under every Python. Objects are ordered by their digests; a gap is 16 to
1,024 bytes of text, a multiple of 16, one before each object and one after the last. boot/start.S's object, the assembly objects and the runtime archive keep their
places.
"""
import hashlib
from pathlib import Path
import re
import sys

TEXT = re.compile(r'^    \.text : \{ \*\(\.text \.text\.\*\)((?: \*\([\w. *]+\))*) \} :text(?: +/\*[^\n]*\*/)?\n', re.M)  # what follows the first pattern is linked last


def draw(seed, count):
    if not 0 <= seed < 1 << 32:
        raise ValueError(f'a seed is 0 to {(1 << 32) - 1}, not {seed}')
    if seed == 0:
        return [], []
    d = lambda what: hashlib.sha256(f'pax link {seed} {what}'.encode()).hexdigest()
    return sorted(range(count), key=lambda i: d(f'order {i}')), [16 * (int(d(f'gap {i}'), 16) % 64 + 1) for i in range(count + 1)]


def script(text, order, gaps, names):
    """boot/kernel.ld with its one .text line spelt out: the assembly first as before, then each object in the order with its gap before it,
    then whatever the line puts after all other code."""
    lines = list(TEXT.finditer(text))
    if len(lines) != 1:
        raise ValueError(f'the linker script has {len(lines)} lines of the form `.text : {{ *(.text .text.*) ... }} :text`, one wanted: the drawn link knows no other')
    stem = names[0].split('.')[0]
    if len(set(names)) != len(names) or any(set(n) & set('*?[]{} "') for n in names):
        raise ValueError('the objects\' names do not tell them apart in a linker script')
    s = f'    .text : {{\n        */start.o(.text .text.*)\n        */{stem}.asm-*.o(.text .text.*)\n'
    s += ''.join(f'        . += {g}; */{names[i]}(.text .text.*)\n' for i, g in zip(order, gaps))
    return text[:lines[0].start()] + s + f'        . += {gaps[-1]}; *(.text .text.*){lines[0][1]}\n    }} :text\n' + text[lines[0].end():]


def main(a):
    if a[:1] == ['draw'] and len(a) == 3:
        order, gaps = draw(int(a[1]), int(a[2]))
        print('order', *order)
        print('gaps', *gaps)
    elif a[:1] == ['script'] and len(a) > 4:
        objects = sorted((Path(o).name for o in a[4:]), key=str.encode)  # by name: a shell's own order changes with its locale
        order, gaps = draw(int(a[1]), len(objects))
        turn = len(str(Path(a[3]).resolve())) % len(objects)
        order = order[turn:] + order[:turn]
        if not order:
            raise ValueError('seed 0 is boot/kernel.ld as it stands')
        Path(a[3]).write_text(script(Path(a[2]).read_text(), order, gaps, objects))
        print('order', *(objects[i] for i in order))
        print('gaps', *gaps)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except ValueError as e:
        sys.exit(f'link-seed: {e}')
