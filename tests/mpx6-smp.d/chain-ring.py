#!/usr/bin/env python3
# tests/mpx6-smp.d/chain-ring.py — a disk's chain (kernel/block) keeps its entries in a ring of CH_FRAMES frames, 64
# entries a frame. pax#849: taken lazily, a frame the first time an entry lands in it and never given back, the ring
# grew a page every 64 entries until 2048 had been appended since boot: memory a long soak saw leave between two of its
# readings (mpx5-users U4 on the root-on-disk leg). pax#907: reserved whole at the disk's first use but kept with gaps
# when a frame could not be had, the missing frame was taken when the chain reached it, and when that failed too a
# FLUSH or a MARK was not appended and nothing said so: a journal commit counted before its blocks were on the disk.
# One row:
#   CHAIN-RING  in kernel/block/block.lu, `ring_up` reserves a disk's ring whole or not at all: a loop to CH_FRAMES
#               that takes each frame through `ring_frame` and stores it in CH_RING, gives back every frame taken
#               (`frames.free`) when one cannot be had, and publishes the disk's chain frame (D_AIO) once, after the
#               loop. Only the disks' bring-up (`start`, `usb_disk`) calls `ring_up`; nothing else takes a ring frame:
#               `ring_frame` is called by `ring_up` alone, and `aio` and `ch_put` take no frame at all.
#   chain-ring.py ROOT        the row for a checkout (exit 1 when red)
#   chain-ring.py --selftest  the row red and green on synthetic functions
import pathlib, re, sys

FILE = 'kernel/block/block.lu'
TAKES = re.compile(r'\b(?:ring_frame|zeroed|frames\.alloc)\s*\(')
FN = re.compile(r'^(?:pub )?fn (\w+)\s*\(')


def code(text):
    """The text without its comments (`//` to the line's end; no string here holds `//`)."""
    return '\n'.join(line.split('//')[0] for line in text.splitlines())


def functions(text):
    """{name: body} of every top-level function (its lines to the first `}` at column 0)."""
    out, name, body = {}, None, []
    for line in code(text).splitlines():
        m = FN.match(line)
        if name is None and m:
            name, body = m[1], [line]
            continue
        if name is not None:
            body.append(line)
            if line == '}':
                out[name] = '\n'.join(body)
                name = None
    return out


def block_end(body, start):
    """The index just past the brace block that opens at or after `start`."""
    i = body.index('{', start)
    depth = 0
    while i < len(body):
        depth += {'{': 1, '}': -1}.get(body[i], 0)
        i += 1
        if depth == 0:
            return i
    return len(body)


def callers(fns, callee):
    return sorted(n for n, b in fns.items() if n != callee and re.search(r'(?<![\w.])' + callee + r'\s*\(', b))


def check_text(text):
    fns = functions(text)
    why = []
    up = fns.get('ring_up')
    if up is None:
        why.append('no fn ring_up in kernel/block/block.lu')
    else:
        loop = re.search(r'while\s+(\w+)\s*<\s*CH_FRAMES\b', up)
        if not loop:
            why.append('ring_up reserves no ring: no loop to CH_FRAMES')
        else:
            end = block_end(up, loop.end())
            inner = up[loop.start():end]
            if not re.search(r'(?<![\w.])ring_frame\s*\(', inner) or 'CH_RING' not in inner:
                why.append('ring_up\'s loop takes no frame through ring_frame into CH_RING')
            if not re.search(r'frames\.free\s*\(', inner):
                why.append('ring_up keeps a ring with gaps: no frame given back when one cannot be had')
            pub = [m.start() for m in re.finditer(r'put_dw\(\s*\w+\s*,\s*D_AIO\s*,', up)]
            if len(pub) != 1:
                why.append(f'ring_up publishes D_AIO {len(pub)} times, not once')
            elif pub[0] < end:
                why.append('ring_up publishes D_AIO before its ring is whole')
        bad = [n for n in callers(fns, 'ring_up') if n not in ('start', 'usb_disk')]
        if bad:
            why.append('ring_up called outside the disks\' bring-up: ' + ', '.join(bad))
        if not callers(fns, 'ring_up'):
            why.append('nothing calls ring_up')
    for name in ('aio', 'ch_put'):
        body = fns.get(name)
        if body is None:
            why.append(f'no fn {name}')
        elif TAKES.search(body):
            why.append(f'{name} takes a frame: {TAKES.search(body)[0].strip()}')
    other = [n for n in callers(fns, 'ring_frame') if n != 'ring_up']
    if other:
        why.append('ring_frame called outside ring_up: ' + ', '.join(other))
    return why


def rows(root):
    why = check_text((pathlib.Path(root) / FILE).read_text())
    if why:
        print('FAIL CHAIN-RING: ' + '; '.join(why))
        return 1
    print('PASS CHAIN-RING: a disk\'s chain ring reserved whole or not at all at its bring-up (ring_up, D_AIO published '
          'after the loop, every frame given back on a refusal); aio and ch_put take no frame')
    return 0


START = ('pub fn start(pml4: u64) -> u64 {\n    ring_up(0)\n    0\n}\n'
         'fn usb_disk(u: u64) -> bool {\n    ring_up(u)\n    true\n}\n')
AIO = 'fn aio(disk: u64) -> u64 {\n    dw(disk, D_AIO)\n}\n'
PUT = ('fn ch_put(disk: u64, op: u64) -> u64 {\n    let f = aio(disk)\n    if f == 0 {\n        return 0\n    }\n'
       '    if rd(f + (CH_RING + 1) * 8) == 0 {\n        return 0\n    }\n    1\n}\n')
LOOP = ('    var k: u64 = 0\n    while k < CH_FRAMES {\n        let r = ring_frame(disk, k)\n        if r == 0 {\n'
        '            var j: u64 = 0\n            while j < k {\n                frames.free(rd(f + (CH_RING + j) * 8) - hh())\n'
        '                j += 1\n            }\n            frames.free(pa)\n            return\n        }\n'
        '        wr(f + (CH_RING + k) * 8, r + hh())\n        k += 1\n    }\n')
HEAD = 'fn ring_up(disk: u64) {\n    let pa = zeroed()\n    if pa == 0 {\n        return\n    }\n    let f = pa + hh()\n'
UP = HEAD + LOOP + '    put_dw(disk, D_AIO, f)\n}\n'
WHOLE = START + AIO + PUT + UP
# pax#849's ring (b0d13bde to pax#907): reserved at the first use, kept with gaps, a missing frame taken by ch_put
PARTIAL = ('fn aio(disk: u64) -> u64 {\n    var f = dw(disk, D_AIO)\n    if f == 0 {\n        let pa = zeroed()\n'
           '        f = pa + hh()\n        put_dw(disk, D_AIO, f)\n        var k: u64 = 0\n        while k < CH_FRAMES {\n'
           '            let r = ring_frame(disk, k)\n            if r != 0 {\n                wr(f + (CH_RING + k) * 8, r + hh())\n'
           '            }\n            k += 1\n        }\n    }\n    f\n}\n'
           'fn ch_put(disk: u64, op: u64) -> u64 {\n    let f = aio(disk)\n    if rd(f + CH_RING * 8) == 0 {\n'
           '        let pa2 = ring_frame(disk, 0)\n    }\n    1\n}\n')


def selftest():
    cases = [
        ('pax#849\'s ring, kept with gaps (pax#907\'s base): red', PARTIAL, False, r'no fn ring_up'),
        ('pax#849\'s ring: its frames taken in aio and ch_put: red', PARTIAL, False, r'ch_put takes a frame'),
        ('the ring whole or none: green', WHOLE, True, None),
        ('the reservation bound 0: red', WHOLE.replace('k < CH_FRAMES', 'k < 0'), False, r'no loop to CH_FRAMES'),
        ('a refusal keeps what was taken (the gaps): red',
         START + AIO + PUT + HEAD + LOOP.replace('frames.free(', 'drop(') + '    put_dw(disk, D_AIO, f)\n}\n',
         False, r'keeps a ring with gaps'),
        ('D_AIO published before the loop: red',
         START + AIO + PUT + HEAD + '    put_dw(disk, D_AIO, f)\n' + LOOP + '}\n', False, r'before its ring is whole'),
        ('D_AIO published twice: red', START + AIO + PUT + HEAD + LOOP + '    put_dw(disk, D_AIO, f)\n'
         '    put_dw(disk, D_AIO, f)\n}\n', False, r'2 times'),
        ('a frame taken in ch_put: red', WHOLE.replace('        return 0\n    }\n    1\n}\n',
                                                         '        let pa2 = ring_frame(disk, 1)\n    }\n    1\n}\n'),
         False, r'ch_put takes a frame'),
        ('a frame taken in aio: red', WHOLE.replace('    dw(disk, D_AIO)\n', '    let z = zeroed()\n    dw(disk, D_AIO)\n'),
         False, r'aio takes a frame'),
        ('ring_up from a call\'s path: red', WHOLE + 'fn queues(disk: u64) -> bool {\n    ring_up(disk)\n    true\n}\n',
         False, r'outside the disks\' bring-up: queues'),
        ('ring_frame outside ring_up: red', WHOLE + 'fn snap(s: u64) -> bool {\n    let x = ring_frame(0, s)\n    true\n}\n',
         False, r'ring_frame called outside ring_up: snap'),
        ('a loop named in a comment only: red',
         START + AIO + PUT + HEAD + LOOP.replace('    while k < CH_FRAMES {', '    // while k < CH_FRAMES\n    if k < 1 {')
         + '    put_dw(disk, D_AIO, f)\n}\n', False, r'no loop to CH_FRAMES'),
        ('nothing calls ring_up: red', AIO + PUT + UP, False, r'nothing calls ring_up'),
    ]
    good = 0
    for name, text, want, says in cases:
        why = check_text(text)
        ok = (not why) == want and (says is None or any(re.search(says, w) for w in why))
        good += ok
        print(f'{"PASS" if ok else "FAIL"} CHAIN-RING-SELFTEST {name}' + ('' if ok else f': {why}'))
    print(f'chain-ring-selftest: {good} of {len(cases)} as wanted')
    return 0 if good == len(cases) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: chain-ring.py ROOT | --selftest')
    sys.exit(rows(sys.argv[1]))
