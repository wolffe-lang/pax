#!/usr/bin/env python3
"""The Linux bar's take, ordered, scored and sized (notes/linux-bar.md; its proof is bar-selftest.py).

  python3 -I bar.py order PLAN.json ORDER.json
  python3 -I bar.py score BOOTS.tsv --plan PLAN.json --order ORDER.json [--m 0.10] [--resamples 10000] [--seed 1]
  python3 -I bar.py size BOOTS.tsv --plan PLAN.json --workloads build,spin,null --out NEXT.json [--m 0.10]

PLAN.json, fixed before a take: {seed, workloads, aa: [workloads the A/A pairs are judged on], families: {NAME:
{kernel, images}}, cells: [{family, smp, boots}]}. A kernel (pax-release, pax-native, linux, linux-pv) with two families
is an A/A pair; a kernel with one family (linux-pv, the paravirtual side cell) is printed beside Linux, outside every
verdict.

`order` writes the boots in rounds: each round holds every cell that has boots left, once, in an order a random
generator seeded by the plan's seed draws; a cell's k-th boot boots its family's image k mod images.

`score` reads BOOTS.tsv (the take driver's: order index, family, kernel, image, smp, the serial's name, rows.py's exit,
tab-separated, in the order run) and each SERIAL.lb.json beside it (rows.py --bar's per-boot figures and rows). A boot
counts when rows.py read it green and its figures are there. Per boot and workload, log R = log(least of the three
N-worker batches' ticks / least of the three one-worker batches'); the one-job wall is the least one-job batch at one
processor. Intervals are a cluster bootstrap: each family's images drawn with replacement, then each drawn image's boots.
  - LB-ORDER: the boots ran as ORDER.json has them, every one of them.
  - LB-CELLS: every cell counted at least 0.85 of its planned boots; a cell under it is NOT-MEASURED (never a figure).
  - LB-AA-<KERNEL>: the two families' mean log R, their difference averaged over the processor counts both have, with a
    97.5% interval; the take is VOID when it excludes zero (one test a kernel: the contract's three, about 7.5%
    familywise).
  - SCORE lines, printed and never gated: LINUX-BAR-W and PAX-W (R(N), families pooled, 95%), PAX-OVER-LINUX-W (PAX's
    R(N) over Linux's, against 1 + m: `within` when the interval's top is at most 1 + m, `beyond` when its bottom is
    above, else `unsettled`), ONE-JOB-WALL, SPIN-FLOOR, PV-WORTH-*. The margin m is the score's argument, not the
    take's: a take is read again against another m with no boot.
Exit 0 a valid take; 1 VOID or a cell not measured; 2 a usage or input error.

`size` reads an earlier take (H1) and writes the next one's plan by the rule fixed before H1: per kernel with an A/A
pair and processor count, sd = the spread of log R (build) about its families' means; s_up = max(2%, 1.3 sd); Linux's
boots n_L = (1.96 s_up / 0.025)^2; a PAX kernel's n_P = s_up^2 / ((0.05 / 1.96)^2 - s_L,up^2 / n_L); each rounded up to
a multiple of six (two families of three images) and at least twelve. Minutes: each boot's H1 elapsed less the
batches of workloads the next plan drops, plus one second. At most 40 minutes is one hold, at most 80 two holds (each a
bootstrap block), and above 80 the processor counts that do not fit (16 first, then 8) are named not sized to fit:
the take is never shrunk.
"""
import argparse
import json
import math
import pathlib
import random
import sys

sys.dont_write_bytecode = True
CELL_FLOOR = 0.85
AA_LEVEL = 0.975
LEVEL = 0.95


def die(msg):
    print(f'bar.py: {msg}', file=sys.stderr)
    sys.exit(2)


def load(path):
    try:
        return json.loads(pathlib.Path(path).read_text())
    except (OSError, ValueError) as e:
        die(f'{path}: {e}')


def kernels_of(plan):
    k = {}
    for f, d in plan['families'].items():
        k.setdefault(d['kernel'], []).append(f)
    return k


# --- order ------------------------------------------------------------------------------------------------------------
def cmd_order(a):
    plan = load(a.plan)
    rng = random.Random(plan['seed'])
    left = {(c['family'], c['smp']): c['boots'] for c in plan['cells']}
    done = {k: 0 for k in left}
    out, i = [], 0
    while any(left.values()):
        rnd = [k for k in left if left[k] > 0]
        rng.shuffle(rnd)
        for k in rnd:
            i += 1
            fam = plan['families'][k[0]]
            out.append({'i': i, 'family': k[0], 'kernel': fam['kernel'], 'image': done[k] % fam.get('images', 3),
                        'smp': k[1]})
            done[k] += 1
            left[k] -= 1
    pathlib.Path(a.out).write_text(json.dumps(out, indent=0) + '\n')
    print(f'ORDER {len(out)} boots, seed {plan["seed"]}, {len(plan["cells"])} cells')
    return 0


# --- the boots and their figures ----------------------------------------------------------------------------------
def read_boots(path):
    base = pathlib.Path(path).parent
    boots = []
    for n, line in enumerate(pathlib.Path(path).read_text().splitlines(), 1):
        if not line.strip():
            continue
        f = line.split('\t')
        if len(f) != 7:
            die(f'{path}:{n}: {len(f)} fields, want 7')
        i, fam, kernel, image, smp, name, rc = f
        b = {'i': int(i), 'family': fam, 'kernel': kernel, 'image': int(image), 'smp': int(smp), 'name': name,
             'rc': int(rc), 'lb': None}
        p = base / f'{name}.lb.json'
        if p.exists():
            try:
                b['lb'] = json.loads(p.read_text())
            except ValueError:
                b['lb'] = None
        boots.append(b)
    return boots


def counted(b):
    return b['rc'] == 0 and b['lb'] is not None and b['lb'].get('counted') is True


def log_r(b, w):
    t = (b['lb'] or {}).get('ticks', {}).get(w)
    if not t or not t.get('one') or not t.get('many'):
        return None
    return math.log(min(t['many']) / min(t['one']))


def log_one(b, w='build'):
    t = (b['lb'] or {}).get('ticks', {}).get(w)
    if not t or not t.get('one'):
        return None
    return math.log(min(t['one']))


def groups(boots, fam, smp, fn):
    """{image: [values]} of the counted boots of one family at one processor count."""
    g = {}
    for b in boots:
        if b['family'] == fam and b['smp'] == smp and counted(b):
            v = fn(b)
            if v is not None:
                g.setdefault(b['image'], []).append(v)
    return g


def flat(g):
    return [v for vs in g.values() for v in vs]


def resample(g, rng):
    imgs = list(g)
    out = []
    for _ in imgs:
        vs = g[rng.choice(imgs)]
        out.extend(rng.choice(vs) for _ in vs)
    return out


def mean(v):
    return sum(v) / len(v)


def interval(reps, level):
    reps = sorted(reps)
    lo = reps[int(math.floor((1 - level) / 2 * (len(reps) - 1)))]
    hi = reps[int(math.ceil((1 - (1 - level) / 2) * (len(reps) - 1)))]
    return lo, hi


def pooled(boots, fams, smp, fn):
    gs = [g for g in (groups(boots, f, smp, fn) for f in fams) if g]
    return gs


def pooled_point(gs):
    v = [x for g in gs for x in flat(g)]
    return mean(v) if v else None


def pooled_rep(gs, rng):
    v = [x for g in gs for x in resample(g, rng)]
    return mean(v)


# --- score -----------------------------------------------------------------------------------------------------------
def cmd_score(a):
    plan, order = load(a.plan), load(a.order)
    boots = read_boots(a.boots)
    rng = random.Random(a.seed)
    m = a.m
    lm = math.log(1 + m)
    void, notmeasured = [], []
    kern = kernels_of(plan)

    # LB-ORDER
    want = {o['i']: o for o in order}
    ran = [b['i'] for b in boots]
    probs = []
    for i in sorted(set(want) - set(ran)):
        o = want[i]
        probs.append(f'boot {i} ({o["family"]} image {o["image"]} at {o["smp"]}) not run')
    for p, b in enumerate(boots, 1):
        o = want.get(b['i'])
        if o is None:
            probs.append(f'boot {p} ran a boot the order does not have ({b["i"]})')
        elif (o['family'], o['image'], o['smp']) != (b['family'], b['image'], b['smp']):
            probs.append(f'boot {p} ran {b["family"]} image {b["image"]} at {b["smp"]}, the order has '
                         f'{o["family"]} image {o["image"]} at {o["smp"]}')
    # in order: the p-th boot run is the order's first boot not yet run (a boot never run is said above, not again)
    due = [i for i in sorted(want) if i in set(ran)]
    for p, (i, d) in enumerate(zip(ran, due), 1):
        if i != d:
            probs.append(f'boot {p} ran the order\'s boot {i} where its boot {d} was due')
            break
    if probs:
        print(f'FAIL LB-ORDER seed={plan["seed"]}: {"; ".join(probs[:4])}' + (f'; and {len(probs) - 4} more' if len(probs) > 4 else ''))
        void.append('LB-ORDER')
    else:
        print(f'PASS LB-ORDER seed={plan["seed"]}: {len(boots)} boots in the seeded order')

    # LB-CELLS
    short, fewest = [], None
    for c in plan['cells']:
        n = sum(1 for b in boots if b['family'] == c['family'] and b['smp'] == c['smp'] and counted(b))
        share = n / c['boots'] if c['boots'] else 1.0
        if fewest is None or share < fewest[0]:
            fewest = (share, f'{c["family"]} at {c["smp"]} {n} of {c["boots"]}')
        if share < CELL_FLOOR:
            short.append(f'{c["family"]} at {c["smp"]}: {n} of {c["boots"]} counted ({CELL_FLOOR} wanted)')
            notmeasured.append((c['family'], c['smp']))
    if short:
        print(f'FAIL LB-CELLS cells={len(plan["cells"])}: {"; ".join(short)}')
        for f, n in notmeasured:
            print(f'NOT-MEASURED {f} at {n}: under {CELL_FLOOR} of its boots counted; no figure')
    else:
        print(f'PASS LB-CELLS cells={len(plan["cells"])}: every cell counted {CELL_FLOOR} or more of its boots; the fewest {fewest[1]}')
    nm = set(notmeasured)

    # LB-AA-<KERNEL>
    for kernel, fams in kern.items():
        if len(fams) != 2:
            continue
        f1, f2 = fams
        smps = sorted({c['smp'] for c in plan['cells'] if c['family'] in fams})
        for w in plan.get('aa', ['build']):
            pairs = []
            for n in smps:
                g1 = groups(boots, f1, n, lambda b, w=w: log_r(b, w))
                g2 = groups(boots, f2, n, lambda b, w=w: log_r(b, w))
                if g1 and g2 and (f1, n) not in nm and (f2, n) not in nm:
                    pairs.append((g1, g2))
            row = f'LB-AA-{kernel.upper()}' + ('' if w == 'build' else f'-{w.upper()}')
            if not pairs:
                print(f'FAIL {row} {w}: no processor count with both families counted')
                void.append(row)
                continue
            d = mean([mean(flat(g2)) - mean(flat(g1)) for g1, g2 in pairs])
            reps = [mean([mean(resample(g2, rng)) - mean(resample(g1, rng)) for g1, g2 in pairs])
                    for _ in range(a.resamples)]
            lo, hi = interval(reps, AA_LEVEL)
            fig = (f'{f2} over {f1} {math.exp(d):.2f}x (97.5% {math.exp(lo):.3f}-{math.exp(hi):.3f}x), '
                   f'pooled over smp {",".join(str(n) for n in smps)}')
            if lo > 0 or hi < 0:
                print(f'FAIL {row} {w}: VOID: {fig}: the interval excludes 1')
                void.append(row)
            else:
                print(f'PASS {row} {w}: {fig}: inside')

    # SCORE lines
    linux = kern.get('linux', [])
    paxes = [k for k in ('pax-release', 'pax-native') if k in kern]
    smps_all = sorted({c['smp'] for c in plan['cells']})

    def ok_fams(fams, n):
        return [f for f in fams if (f, n) not in nm]

    def figure(fams, n, fn):
        gs = pooled(boots, ok_fams(fams, n), n, fn)
        if not gs:
            return None
        pt = pooled_point(gs)
        reps = [pooled_rep(gs, rng) for _ in range(a.resamples)]
        lo, hi = interval(reps, LEVEL)
        return pt, lo, hi, sum(len(flat(g)) for g in gs), gs

    def diff(ga, gb):
        pt = pooled_point(ga) - pooled_point(gb)
        reps = [pooled_rep(ga, rng) - pooled_rep(gb, rng) for _ in range(a.resamples)]
        lo, hi = interval(reps, LEVEL)
        return pt, lo, hi

    def x(v):
        return math.exp(v)

    works = [w for w in plan['workloads'] if w not in ('null', 'spin')]
    for w in works:
        W = w.upper()
        for n in smps_all:
            fn = (lambda b, w=w: log_r(b, w))
            lf = figure(linux, n, fn) if linux else None
            ctrl = ' (the serial control: four jobs at one processor)' if n == 1 else ''
            if lf:
                print(f'SCORE LINUX-BAR-{W} smp={n}: linux {x(lf[0]):.2f}x (95% {x(lf[1]):.2f}-{x(lf[2]):.2f}x), '
                      f'{lf[3]} boots{ctrl}')
            for k in paxes:
                pf = figure(kern[k], n, fn)
                if not pf:
                    continue
                print(f'SCORE PAX-{W} smp={n}: {k} {x(pf[0]):.2f}x (95% {x(pf[1]):.2f}-{x(pf[2]):.2f}x), {pf[3]} boots{ctrl}')
                if lf and n > 1:
                    d, lo, hi = diff(pf[4], lf[4])
                    verdict = 'within' if hi <= lm else ('beyond' if lo > lm else 'unsettled')
                    print(f'SCORE PAX-OVER-LINUX-{W} smp={n}: {k} over linux {x(d):.2f}x (95% {x(lo):.2f}-{x(hi):.2f}x), '
                          f'm {m:.2f}: {verdict}')
        if w == 'build' and 1 in smps_all and linux:
            lg = pooled(boots, ok_fams(linux, 1), 1, log_one)
            for k in paxes:
                pg = pooled(boots, ok_fams(kern[k], 1), 1, log_one)
                if lg and pg:
                    d, lo, hi = diff(pg, lg)
                    hz = boots[0]['lb']['tsc_hz'] if boots and boots[0]['lb'] else 1
                    print(f'SCORE ONE-JOB-WALL smp=1: {k} over linux {x(d):.2f}x (95% {x(lo):.2f}-{x(hi):.2f}x), '
                          f'{1000 * x(pooled_point(pg)) / hz:.0f} ms against {1000 * x(pooled_point(lg)) / hz:.0f} ms')
    if 'spin' in plan['workloads']:
        for n in smps_all:
            parts = []
            for k in (['linux'] if linux else []) + paxes:
                f = figure(kern[k], n, lambda b: log_r(b, 'spin'))
                if f:
                    parts.append(f'{k} {x(f[0]):.2f}x (95% {x(f[1]):.2f}-{x(f[2]):.2f}x)')
            if parts:
                print(f'SCORE SPIN-FLOOR smp={n}: {"; ".join(parts)}')
    if 'linux-pv' in kern and linux:
        pv = kern['linux-pv']
        for n in smps_all:
            ga = pooled(boots, ok_fams(pv, n), n, lambda b: log_r(b, 'build'))
            gb = pooled(boots, ok_fams(linux, n), n, lambda b: log_r(b, 'build'))
            if ga and gb:
                d, lo, hi = diff(ga, gb)
                print(f'SCORE PV-WORTH-BUILD smp={n}: linux-pv over linux {x(d):.2f}x (95% {x(lo):.2f}-{x(hi):.2f}x), '
                      f'R(N) with the paravirtual paths over without; outside every verdict')
        ga = pooled(boots, ok_fams(pv, 1), 1, log_one)
        gb = pooled(boots, ok_fams(linux, 1), 1, log_one)
        if ga and gb:
            d, lo, hi = diff(ga, gb)
            print(f'SCORE PV-WORTH-ONE-JOB smp=1: linux-pv over linux {x(d):.2f}x (95% {x(lo):.2f}-{x(hi):.2f}x), '
                  f'one job\'s wall; outside every verdict')
    if void:
        print(f'VOID the take: {", ".join(void)}')
    return 1 if void or notmeasured else 0


# --- size ------------------------------------------------------------------------------------------------------------
def cmd_size(a):
    plan = load(a.plan)
    boots = read_boots(a.boots)
    kern = kernels_of(plan)
    works = [w for w in a.workloads.split(',') if w]
    pairs = {k: f for k, f in kern.items() if len(f) == 2}
    if 'linux' not in pairs:
        die('the earlier take has no Linux pair to size from')

    def spread(fams, n):
        res, k = [], 0
        for f in fams:
            v = flat(groups(boots, f, n, lambda b: log_r(b, 'build')))
            if v:
                mu = mean(v)
                res += [x - mu for x in v]
                k += 1
        dof = len(res) - k
        if dof < 1:
            return None, len(res)
        return round(math.sqrt(sum(r * r for r in res) / dof), 6), len(res)

    def roundup(n):
        return max(12, -(-n // 6) * 6)

    def boot_secs(kernel, n):
        s = [b['lb'].get('elapsed', 0.0) - sum(v for w, v in b['lb'].get('batch_secs', {}).items() if w not in works)
             for b in boots if b['kernel'] == kernel and b['smp'] == n and counted(b)]
        return (mean(s) if s else 30.0) + 1.0

    smps = sorted({c['smp'] for c in plan['cells'] if plan['families'][c['family']]['kernel'] in pairs})
    count, secs = {}, {}
    sl = {}
    for n in smps:
        sd, nb = spread(pairs['linux'], n)
        up = max(0.02, 1.3 * (sd if sd is not None else 0.10))
        need = roundup(math.ceil((1.96 * up / 0.025) ** 2))
        sl[n] = (up, need)
        count[('linux', n)] = need
        secs[('linux', n)] = need * boot_secs('linux', n)
        print(f'SIZE linux smp={n}: sd {100 * (sd if sd is not None else 0.10):.4f}%'
              f'{" (no spread: 10% assumed)" if sd is None else ""} from {nb} boots, s_up {100 * up:.2f}%, '
              f'about {boot_secs("linux", n):.1f} s a boot, boots {need}')
    for k in ('pax-release', 'pax-native'):
        if k not in pairs:
            continue
        for n in smps:
            if not any(c['smp'] == n and c['family'] in pairs[k] for c in plan['cells']):
                continue
            sd, nb = spread(pairs[k], n)
            up = max(0.02, 1.3 * (sd if sd is not None else 0.10))
            lu, ln = sl.get(n, sl[min(sl)])
            denom = (0.05 / 1.96) ** 2 - lu * lu / ln
            need = roundup(math.ceil(up * up / denom))
            count[(k, n)] = need
            secs[(k, n)] = need * boot_secs(k, n)
            print(f'SIZE {k} smp={n}: sd {100 * (sd if sd is not None else 0.10):.4f}%'
                  f'{" (no spread: 10% assumed)" if sd is None else ""} from {nb} boots, s_up {100 * up:.2f}%, '
                  f'about {boot_secs(k, n):.1f} s a boot, boots {need}')
    total = sum(secs.values()) / 60
    dropped = []
    keep = dict(count)
    if total > 80:
        for n in sorted(smps, reverse=True):
            if n == 1 or sum(v for (k, nn), v in secs.items() if (k, nn) in keep) / 60 <= 80:
                break
            for key in [k for k in keep if k[1] == n]:
                del keep[key]
            dropped.append(n)
    kept_min = sum(v for key, v in secs.items() if key in keep) / 60
    print(f'SIZE-TOTAL {sum(count.values())} boots, about {total:.1f} minutes')
    if total <= 40:
        print('SIZE-HOLDS one hold of at most 40 minutes')
    elif total <= 80:
        print('SIZE-HOLDS 2 holds of at most 40 minutes, each a bootstrap block, announced')
    else:
        print(f'SIZE-HOLDS over 80 minutes: not sized to fit: smp {", ".join(map(str, dropped))}; the rest '
              f'{kept_min:.1f} minutes in {1 if kept_min <= 40 else 2} hold(s)')
    cells = []
    for (k, n), v in keep.items():
        for f in pairs[k]:
            cells.append({'family': f, 'smp': n, 'boots': v // 2})
    nxt = {'seed': plan['seed'] * 1000 + 2, 'workloads': works, 'aa': plan.get('aa', ['build']),
           'families': {f: d for f, d in plan['families'].items() if d['kernel'] in pairs},
           'cells': cells, 'sized_from': str(a.boots), 'm': a.m,
           'holds': 1 if kept_min <= 40 else 2}
    pathlib.Path(a.out).write_text(json.dumps(nxt, indent=1) + '\n')
    return 0


def main():
    ap = argparse.ArgumentParser(description='The Linux bar: order, score and size a take')
    sub = ap.add_subparsers(dest='cmd', required=True)
    o = sub.add_parser('order')
    o.add_argument('plan')
    o.add_argument('out')
    s = sub.add_parser('score')
    s.add_argument('boots')
    s.add_argument('--plan', required=True)
    s.add_argument('--order', required=True)
    s.add_argument('--m', type=float, default=0.10)
    s.add_argument('--resamples', type=int, default=10000)
    s.add_argument('--seed', type=int, default=1)
    z = sub.add_parser('size')
    z.add_argument('boots')
    z.add_argument('--plan', required=True)
    z.add_argument('--workloads', required=True)
    z.add_argument('--out', required=True)
    z.add_argument('--m', type=float, default=0.10)
    a = ap.parse_args()
    if a.cmd == 'order':
        return cmd_order(a)
    if a.cmd == 'score':
        return cmd_score(a)
    return cmd_size(a)


if __name__ == '__main__':
    sys.exit(main())
