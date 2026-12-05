#!/usr/bin/env python3
"""seed-readonly.py META NAME — is the seed attached read-only, on its own drive, once? (QG-seed-readonly)

META is a take's serial.log.meta. Its `cmd:` line is QEMU's command line as qemu-run wrote it, each word
quoted with printf %q, so a comma inside a word reads `\\,`. The line is read as words, not matched as text.
NAME (the seed image's file name) must appear in exactly one word. That word must be the value of a -drive whose
file= is NAME, and whose options include readonly=on. The CD-ROM's drive carries readonly=on too, so the option
must be on the seed's own drive.
Exit 0 when it is, 1 when not or when META cannot be read."""
import shlex
import sys


def main(argv):
    if len(argv) != 2:
        print('usage: seed-readonly.py META NAME', file=sys.stderr)
        return 2
    meta, name = argv
    try:
        with open(meta) as f:
            line = next(l[len('cmd:'):] for l in f if l.startswith('cmd:'))
        words = shlex.split(line)
    except (OSError, StopIteration, ValueError):
        return 1
    naming = [i for i, w in enumerate(words) if name in w]
    if len(naming) != 1 or naming[0] == 0 or words[naming[0] - 1] != '-drive':
        return 1
    opts = words[naming[0]].split(',')
    files = [o[len('file='):] for o in opts if o.startswith('file=')]
    if len(files) != 1 or files[0].rsplit('/', 1)[-1] != name:
        return 1
    return 0 if 'readonly=on' in opts else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
