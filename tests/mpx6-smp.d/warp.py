#!/usr/bin/env python3
"""Judge the pair exchange or print the 1/16-worker experiment from one transcript.
A replay rejection is not an actual backwards clock observed on the machine.
"""
import runpy
import sys
from pathlib import Path
from statistics import median

parse = runpy.run_path(str(Path(__file__).with_name('between.py')))['parse']


def need(test, msg):
    if not test:
        raise ValueError(msg)


def warp(d):
    hz, virtual, invariant, tick = d['qualification'][8192]
    need(hz > 0 and tick == 10_000_000, 'rate or tick')
    for i in (0, 1):
        first, last, moves, _ = d['placement'][i]
        need(first == last and not moves, 'worker changed processors')
        least, low, high, bad = d['bracket'][i]
        need(not bad and least and 0 < low <= high, 'unplanted transfer was not strictly increasing')
    need(d['placement'][0][0] != d['placement'][1][0], 'same processor')
    x = d['bracket'][1][0]
    y = d['bracket'][0][0]
    gap, q, used, block = d['window'][0]
    need(q == (hz + 999_999_999) // 1_000_000_000 and 4096 <= used <= 8160 and block == 32,
         'need at least 4096 transfers within a tick')
    print(f'WARP hz={hz} hypervisor={virtual} invariant={invariant} constant-offset-bound=[-{y},+{x}] cycles '
          f'min-AB={x} min-BA={y} observed-AB={gap} within-tick-pairs={used}')
    for p, expected in enumerate((gap-q, gap+q, x-q)):
        step, backwards, worst, guarded = d['offset'][p]
        need(step == expected and not guarded and 0 <= backwards <= used and
             bool(backwards) == (step > gap) and worst == max(0, step-gap), f'wrong rejection for offset {p}')
        print(f'REPLAY offset={step} cycles unguarded-backwards={backwards} worst-cycles={worst} guarded-backwards={guarded}')
    print('PASS WARP-CONTROL ordered unplanted exchanges')
    print('PASS WARP-STEP below ordered, above backwards, maximum ordered in both')


def cost(d):
    need(len(d['machine']) == 1 and min(d['machine']) >= 16, 'need 16 active processors')
    ncpu = next(iter(d['machine']))
    virtual, invariant, _, _ = d['machine'][ncpu]
    print(f'COST processors={ncpu} hypervisor={virtual} invariant={invariant}')
    need(d['sample'].keys() == {10*n+r for n in (1, 16) for r in range(6)}, 'missing samples')
    for n in (1, 16):
        calls, answers, wakes, other = d['cost'][n]
        total = n * (18*calls+256)
        need(calls == 20_000 and total*0.95 <= answers-wakes <= total+100 and other <= total*0.05,
             f'wrong fast counts: {answers-wakes} fast {other} other out of {total}')
        raw, stamps, maximum, extra = [], [], [], []
        for r in range(6):
            a, b, c, wins = d['sample'][10*n+r]
            need(0 < wins <= n*calls and min(a, b, c) > 0, 'no actual writes or no measurement')
            raw.append(a / (calls*n))
            stamps.append(b / (calls*n))
            maximum.append(c / (calls*n))
            extra.append(100*(c-b)/a)
            print(f'COST n={n} round={r} bare={raw[-1]:.2f} stamp={stamps[-1]:.2f} maximum={maximum[-1]:.2f} '
                  f'writes={wins} increment={extra[-1]:.2f}%')
        print(f'COST n={n} medians bare={median(raw):.2f} stamp={median(stamps):.2f} maximum={median(maximum):.2f} '
              f'cycles/call paired-increment={median(extra):.2f}% fast={answers-wakes}/{total}')
        print(f'PASS COST-{n} all six orders')


if __name__ == '__main__':
    try:
        {'warp': warp, 'cost': cost}[sys.argv[1]](parse(Path(sys.argv[2]).read_text(errors='replace')))
    except (ValueError, KeyError) as e:
        sys.exit(f'FAIL CLOCK-EXPERIMENT {e}')
