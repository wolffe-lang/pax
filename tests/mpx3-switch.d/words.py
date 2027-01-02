#!/usr/bin/env python3
"""tests/mpx3-switch.d/words.py: no two names for one word of the console's state (boot/console.S's pax_con_state).

    words.py CONSOLE.lu VTERM.lu        words.py --selftest CONSOLE.lu VTERM.lu

kernel/console names its words C_*, and kernel/vterm keeps its directory in three of the same 128. Prints PASS or FAIL,
exit 0 or 1."""
import re
import sys


def check(console, vterm):
    at = {}
    for n, v in re.findall(r'^(?:pub )?const (C_\w+): u64 = (\d+)\b', console, re.M) \
            + re.findall(r'^const (HEAD|COUNT|WATCHERS): u64 = (\d+)\b', vterm, re.M):
        at.setdefault(int(v), []).append(n)
    both = [f'{v}: {" and ".join(n)}' for v, n in sorted(at.items()) if len(n) > 1]
    past = [f'{v}: {n[0]}' for v, n in at.items() if v > 127]
    lost = {'HEAD', 'COUNT', 'WATCHERS', 'C_SEAT'} - {n for ns in at.values() for n in ns}
    return len(at), both + [f'{x} past the end' for x in past] + [f'no {n}' for n in sorted(lost)]


def main():
    console, vterm = (open(f).read() for f in sys.argv[-2:])
    if sys.argv[1] == '--selftest':
        seat = re.search(r'^const C_SEAT: u64 = (\d+)', console, re.M)[1]
        again = re.sub(r'^(const WATCHERS: u64 = )\d+', rf'\g<1>{seat}', vterm, flags=re.M)
        assert check(console, again)[1] == [f'{seat}: C_SEAT and WATCHERS']
        assert check(console, vterm.replace('const HEAD:', 'const TOP:'))[1] == ['no HEAD']
        print('PASS console words selftest: a word with two names is red, and so is a lost one')
        return 0
    n, bad = check(console, vterm)
    print(f'FAIL console words: {"; ".join(bad)}' if bad else f'PASS console words: {n} words, a name each')
    return bool(bad)


if __name__ == '__main__':
    sys.exit(main())
