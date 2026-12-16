#!/usr/bin/env python3
# tests/mpx6-smp.d/chain-ring.py — pax#849: a disk's chain (kernel/block) keeps its entries in a ring of CH_FRAMES
# frames, 64 entries a frame. Taken lazily, a frame the first time an entry lands in it and never given back, the ring
# grew a page every 64 entries until 2048 had been appended since boot: memory a long soak saw leave between two of its
# readings (mpx5-users U4 on the root-on-disk leg). One row:
#   CHAIN-RING  in kernel/block/block.lu, `aio`, in the branch that makes a disk's chain frame (`if f == 0`), reserves
#               the whole ring: a loop to CH_FRAMES that stores each frame in CH_RING. The ring is bounded and taken
#               before anything runs; `ch_put` takes a frame only when that reservation could not have it.
#   chain-ring.py ROOT        the row for a checkout (exit 1 when red)
#   chain-ring.py --selftest  the row red and green on synthetic functions
import pathlib, re, sys

FILE = 'kernel/block/block.lu'


def function(text, name):
    lines, body, inside = text.splitlines(), [], False
    for line in lines:
        if not inside and re.match(r'(?:pub )?fn ' + name + r'\s*\(', line):
            inside = True
        if inside:
            body.append(line.split('//')[0])
            if line == '}':
                break
    return '\n'.join(body) if inside else None


def made_branch(body):
    """The text of `aio`'s `if f == 0 {` branch, to its closing brace."""
    m = re.search(r'if\s+f\s*==\s*0\s*\{', body)
    if not m:
        return None
    depth, i = 1, m.end()
    while i < len(body) and depth:
        depth += {'{': 1, '}': -1}.get(body[i], 0)
        i += 1
    return body[m.end():i - 1]


def check_text(text):
    body = function(text, 'aio')
    if body is None:
        return ['no fn aio in kernel/block/block.lu']
    branch = made_branch(body)
    if branch is None:
        return ['aio has no `if f == 0` branch making the chain frame']
    why = []
    if not re.search(r'while\s+\w+\s*<\s*CH_FRAMES\b', branch):
        why.append('aio reserves no ring: no loop to CH_FRAMES where it makes the chain frame')
    elif not re.search(r'CH_RING', branch):
        why.append('aio loops to CH_FRAMES but stores no frame in CH_RING')
    return why


def rows(root):
    why = check_text((pathlib.Path(root) / FILE).read_text())
    if why:
        print('FAIL CHAIN-RING: ' + '; '.join(why))
        return 1
    print('PASS CHAIN-RING: aio reserves the whole chain ring (CH_FRAMES frames in CH_RING) when it makes a disk\'s '
          'chain frame; none is taken later while the ring is whole')
    return 0


LAZY = ('fn aio(disk: u64) -> u64 {\n    var f = dw(disk, D_AIO)\n    if f == 0 {\n        let pa = zeroed()\n'
        '        f = pa + hh()\n        put_dw(disk, D_AIO, f)\n    }\n    f\n}\n')
WHOLE = ('fn aio(disk: u64) -> u64 {\n    var f = dw(disk, D_AIO)\n    if f == 0 {\n        let pa = zeroed()\n'
         '        f = pa + hh()\n        var k: u64 = 0\n        while k < CH_FRAMES {\n            let r = zeroed()\n'
         '            if r != 0 {\n                wr(f + (CH_RING + k) * 8, r + hh())\n            }\n            k += 1\n'
         '        }\n    }\n    f\n}\n')


def selftest():
    cases = [
        ('the lazy ring (pax#849 at b0d13bde): red', LAZY, False, r'reserves no ring'),
        ('the ring reserved whole: green', WHOLE, True, None),
        ('the reservation bound 0 (the plant): red', WHOLE.replace('k < CH_FRAMES', 'k < 0'), False, r'reserves no ring'),
        ('a loop that stores nothing: red', WHOLE.replace('CH_RING + k', 'k'), False, r'stores no frame'),
        ('the loop outside the making branch: red',
         LAZY.replace('    f\n}\n', '    var k: u64 = 0\n    while k < CH_FRAMES {\n        wr(f + (CH_RING + k) * 8, 0)\n'
                      '        k += 1\n    }\n    f\n}\n'), False, r'reserves no ring'),
        ('a loop named in a comment only: red', LAZY.replace('        put_dw(', '        // while k < CH_FRAMES CH_RING\n        put_dw('),
         False, r'reserves no ring'),
        ('no aio: red', 'fn other() {\n}\n', False, r'no fn aio'),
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
