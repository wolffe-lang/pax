#!/usr/bin/env python3
"""Require one judged L9 per requested boot and transport, or one judged L2 per boot and guarded load, including
empty logs."""
from collections import Counter
from itertools import product
from pathlib import Path
import argparse
import re


KINDS = {'L9': ('pipe', 'unix', 'pty'), 'L2': ('hole:1024', 'random:8', 'procmem:8')}


def check(text, boots, row):
    want = Counter(product(boots, KINDS[row]))
    seen = Counter()
    status = Counter()
    for verdict, boot, kind in re.findall(r'^mpx6-latency: (PASS|FAIL|SKIP) %s(?:-unmeasured)? ([^\s:]+):? (\S*?):?(?= |$)' % row, text, re.M):
        status[verdict] += 1
        if verdict == 'PASS':
            seen[boot, kind] += 1
    good = (seen == want and not status['SKIP'] and not status['FAIL'] and
            len(re.findall(r'^mpx6-latency: accel: kvm\b', text, re.M)) == 1)
    return good, (f"wanted {sum(want.values())}, passed {status['PASS']}, skipped {status['SKIP']}, "
                  f"failed {status['FAIL']}, missing {list((want - seen).elements())}, "
                  f"extra {list((seen - want).elements())}")


def selftest():
    boots = ['native-bios-1024', 'native-uefi-1024']
    for row, kinds in KINDS.items():
        lines = ['mpx6-latency: accel: kvm'] + [f'mpx6-latency: PASS {row} {b} {k}: measured'
                for b, k in product(boots, kinds)]
        good = '\n'.join(lines)
        assert check(good, boots, row)[0], row
        for bad in ('', good.replace('kvm', 'tcg'), good.replace('PASS', 'SKIP', 1),
                    good.replace('PASS', 'FAIL', 1), good.replace(kinds[1], kinds[0], 1),
                    good + '\n' + lines[-1], '\n'.join(lines[:-1]), '\n'.join(lines[:4]),
                    good + f'\nmpx6-latency: FAIL {row}-unmeasured {boots[0]}: three boots'):
            assert not check(bad, boots, row)[0], (row, bad)
        print(f'PASS {row}-COUNT selftest: absent, skipped, failed, unmeasured, duplicate, wrong accelerator and missing leg rejected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--selftest', action='store_true')
    parser.add_argument('--row', choices=list(KINDS), default='L9')
    parser.add_argument('--tier', choices=['native', 'release', 'both'], default='native')
    parser.add_argument('--firmware', choices=['bios', 'uefi', 'both'], default='both')
    parser.add_argument('log', type=Path, nargs='?')
    args = parser.parse_args()
    if args.selftest:
        selftest()
    else:
        if not args.log:
            parser.error('a log is required')
        tiers = ['native', 'release'] if args.tier == 'both' else [args.tier]
        legs = ['bios', 'uefi'] if args.firmware == 'both' else [args.firmware]
        ok, note = check(args.log.read_text(errors='replace'), [f'{t}-{f}-1024' for t, f in product(tiers, legs)], args.row)
        print(('PASS' if ok else 'FAIL') + f' {args.row}-COUNT: ' + note)
        raise SystemExit(0 if ok else 1)
