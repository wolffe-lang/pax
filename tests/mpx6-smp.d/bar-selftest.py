#!/usr/bin/env python3
"""bar.py's own proof (notes/linux-bar.md): synthetic takes, each scored, sized or ordered by bar.py, with the rows it
must pass and fail by name and the figures it must print. No QEMU and no kernel: the order, the per-boot figures'
reading, the cluster bootstrap's arithmetic and the pre-registered rules alone.

  python3 -I tests/mpx6-smp.d/bar-selftest.py
"""
import json
import math
import pathlib
import random
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
BAR = HERE / 'bar.py'
TSC = 3000000000

FAMS = {'P': 'pax-release', 'P2': 'pax-release', 'L': 'linux', 'L2': 'linux'}
NATIVE = {'Pn': 'pax-native', 'Pn2': 'pax-native'}
TRUE_R = {'pax-release': {1: 4.0, 4: 1.80, 8: 3.0, 16: 6.0}, 'pax-native': {1: 4.0, 4: 2.0},
          'linux': {1: 4.0, 4: 1.06, 8: 1.12, 16: 1.65}, 'linux-pv': {1: 4.0, 16: 1.60}}
ONE_MS = {'pax-release': 170.0, 'pax-native': 185.0, 'linux': 135.0, 'linux-pv': 130.0}
SPIN_R = {1: 4.0, 4: 1.02, 8: 1.05, 16: 1.7}


def plan(fams, smps, boots, works=('build', 'spin', 'null'), seed=7, extra=None):
    cells = [{'family': f, 'smp': n, 'boots': boots} for f in fams for n in smps if n in TRUE_R[fams[f]]]
    cells += extra or []
    return {'seed': seed, 'workloads': list(works), 'aa': ['build'],
            'families': {f: {'kernel': k, 'images': 3} for f, k in fams.items()}, 'cells': cells}


def boot_json(kernel, n, rng, sd=0.03, shift=0.0, counted=True, works=('build', 'spin', 'null'), elapsed=9.0,
              batch=None):
    def walls(one_ms, r):
        one = [one_ms * (1 + 0.01 * k) for k in range(3)]
        return {'one': [int(x * TSC / 1000) for x in one],
                'many': [int(x * r * TSC / 1000) for x in one]}
    t = {}
    for w in works:
        if w == 'build':
            r = math.exp(math.log(TRUE_R[kernel][n]) + shift + rng.gauss(0, sd))
            t[w] = walls(ONE_MS[kernel] * math.exp(rng.gauss(0, sd / 2)), r)
        elif w == 'spin':
            t[w] = walls(100.0, SPIN_R[n] * math.exp(rng.gauss(0, 0.005)))
        elif w == 'null':
            t[w] = walls(1.0, 1.1)
        else:
            t[w] = walls(60.0, 1.3 if kernel.startswith('linux') else 5.0)
    rows = {'SMP-BUILD': 'pass', 'LB-QUIET': 'pass' if counted else 'fail'}
    return {'kernel': 'linux' if kernel.startswith('linux') else 'pax', 'smp': n, 'jobs': max(4, n), 'tsc_hz': TSC,
            'ticks': t, 'rows': rows, 'counted': counted, 'elapsed': elapsed,
            'batch_secs': batch or {w: 0.5 for w in works}}


def take(td, pl, sd=0.03, shifts=None, void=None, swap=False, drop=None, elapsed=None, seed=1):
    """Order PL with bar.py, write each boot's .lb.json and the boots list as the take driver would."""
    td.mkdir(parents=True, exist_ok=True)
    (td / 'plan.json').write_text(json.dumps(pl))
    r = subprocess.run([sys.executable, '-I', '-B', str(BAR), 'order', str(td / 'plan.json'), str(td / 'order.json')],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None, r
    order = json.loads((td / 'order.json').read_text())
    rng = random.Random(seed)
    voided = {}
    lines = []
    for b in order:
        f, n = b['family'], b['smp']
        k = pl['families'][f]['kernel']
        key = (f, n)
        cnt = True
        if void and key in void and voided.get(key, 0) < void[key]:
            voided[key] = voided.get(key, 0) + 1
            cnt = False
        if drop and b['i'] in drop:
            continue
        el = (elapsed or {}).get(k, 9.0)
        j = boot_json(k, n, rng, sd=sd, shift=(shifts or {}).get(f, 0.0), counted=cnt, works=pl['workloads'], elapsed=el)
        name = f'boot-{b["i"]}-{f}-{b["image"]}-{n}.log'
        (td / f'{name}.lb.json').write_text(json.dumps(j))
        lines.append([b['i'], f, k, b['image'], n, name, 0 if cnt else 1])
    if swap:
        lines[2], lines[3] = lines[3], lines[2]
    (td / 'boots.tsv').write_text(''.join('\t'.join(map(str, x)) + '\n' for x in lines))
    return order, None


def score(td, *args):
    return subprocess.run([sys.executable, '-I', '-B', str(BAR), 'score', str(td / 'boots.tsv'), '--plan',
                           str(td / 'plan.json'), '--order', str(td / 'order.json'), '--resamples', '2000', *args],
                          capture_output=True, text=True)


cases = []


def case(name, fn):
    cases.append((name, fn))


def rows(out, kind):
    return set(re.findall(rf'^{kind} (\S+)', out, re.M))


def want(r, passes=(), fails=(), says=(), code=None):
    """None when R reads as wanted, else why not."""
    got_p, got_f = rows(r.stdout, 'PASS'), rows(r.stdout, 'FAIL')
    why = []
    if set(passes) - got_p:
        why.append(f'missing PASS {sorted(set(passes) - got_p)}')
    if set(fails) - got_f:
        why.append(f'missing FAIL {sorted(set(fails) - got_f)}')
    if got_f - set(fails):
        why.append(f'unexpected FAIL {sorted(got_f - set(fails))}')
    for s in says:
        if not re.search(s, r.stdout, re.M):
            why.append(f'no line matching {s!r}')
    if code is not None and r.returncode != code:
        why.append(f'exit {r.returncode}, want {code}')
    if r.stderr:
        why.append(f'stderr: {r.stderr.strip()[:300]}')
    return '; '.join(why) or None


ALLFAM = dict(FAMS, **NATIVE)
SMPS = (1, 4, 8, 16)
CLEAN_ROWS = ('LB-ORDER', 'LB-CELLS', 'LB-AA-LINUX', 'LB-AA-PAX-RELEASE', 'LB-AA-PAX-NATIVE')


def t_order(td):
    pl = plan(ALLFAM, SMPS, 6)
    o1, r = take(td / 'a', pl)
    if o1 is None:
        return f'order failed: {r.stdout}{r.stderr}'
    o2, _ = take(td / 'b', pl)
    o3, _ = take(td / 'c', dict(pl, seed=8))
    why = []
    if o1 != o2:
        why.append('one seed, two orders')
    if o1 == o3:
        why.append('two seeds, one order')
    want_n = sum(c['boots'] for c in pl['cells'])
    if len(o1) != want_n or [b['i'] for b in o1] != list(range(1, want_n + 1)):
        why.append(f'{len(o1)} boots numbered {o1[:1]}…, want {want_n} from 1')
    per = {}
    for b in o1:
        per.setdefault((b['family'], b['smp']), []).append(b['image'])
    for c in pl['cells']:
        imgs = per.get((c['family'], c['smp']), [])
        if sorted(imgs) != sorted(k % 3 for k in range(c['boots'])):
            why.append(f'{c["family"]} at {c["smp"]}: images {imgs}, want each of three in turn')
    # every cell once in each round: the first round holds one boot of every cell
    first = {(b['family'], b['smp']) for b in o1[:len(pl['cells'])]}
    if len(first) != len(pl['cells']):
        why.append('the first round does not hold every cell once')
    return '; '.join(why) or None


case('order: one seed one order, every cell its boots, images in turn, every cell once a round', t_order)


def t_clean(td):
    take(td, plan(ALLFAM, SMPS, 6), sd=0.03)
    r = score(td)
    return want(r, passes=CLEAN_ROWS, code=0, says=(
        r'^SCORE LINUX-BAR-BUILD smp=4: linux 1\.0\dx \(95% 1\.0\d-1\.\d\dx\)',
        r'^SCORE PAX-BUILD smp=16: pax-release [56]\.\d\dx',
        r'^SCORE PAX-OVER-LINUX-BUILD smp=4: pax-release over linux 1\.[67]\dx .*m 0\.10: beyond',
        r'^SCORE ONE-JOB-WALL smp=1: pax-release over linux 1\.2\dx',
        r'^SCORE SPIN-FLOOR smp=16: linux 1\.[67]\dx .*pax-release 1\.[67]\dx',
        r'^SCORE PAX-OVER-LINUX-BUILD smp=4: pax-native over linux'))


case('score: a clean take: every check green, the figures where they were drawn', t_clean)


def t_aa(td):
    take(td, plan(ALLFAM, SMPS, 6), sd=0.02, shifts={'L2': 0.08})
    r = score(td)
    return want(r, passes=('LB-ORDER', 'LB-CELLS', 'LB-AA-PAX-RELEASE', 'LB-AA-PAX-NATIVE'), fails=('LB-AA-LINUX',),
                code=1, says=(r'^FAIL LB-AA-LINUX build: VOID: L2 over L 1\.(0[6-9]|10)x', r'^VOID '))


case('score: one Linux family 8% slower than the other: LB-AA-LINUX red, the take VOID', t_aa)


def t_aa_small(td):
    take(td, plan(ALLFAM, SMPS, 6), sd=0.03, shifts={'P2': 0.002})
    return want(score(td), passes=CLEAN_ROWS, code=0)


case('score: a 0.2% family shift is inside the A/A interval', t_aa_small)


def t_cells(td):
    take(td, plan(ALLFAM, SMPS, 6), void={('L', 16): 2})
    r = score(td)
    return want(r, passes=('LB-ORDER',), fails=('LB-CELLS',), code=1,
                says=(r'^FAIL LB-CELLS cells=\d+: L at 16: 4 of 6 counted \(0\.85 wanted\)', r'^NOT-MEASURED .*L at 16'))


case('score: two of six boots void in one cell: LB-CELLS red, that cell not measured', t_cells)


def t_cells_one(td):
    take(td, plan(ALLFAM, SMPS, 12), void={('P', 8): 1})
    return want(score(td), passes=CLEAN_ROWS, code=0, says=(r'^PASS LB-CELLS cells=\d+: .*P at 8 11 of 12',))


case('score: one of twelve void is under the bound', t_cells_one)


def t_order_bad(td):
    take(td, plan(ALLFAM, SMPS, 6), swap=True)
    return want(score(td), fails=('LB-ORDER',), code=1, says=(r'^FAIL LB-ORDER seed=\d+: boot 3 ran',))


case('score: two boots run out of the seeded order: LB-ORDER red', t_order_bad)


def t_missing(td):
    take(td, plan(ALLFAM, SMPS, 6), drop={5})
    return want(score(td), fails=('LB-ORDER', 'LB-CELLS'), code=1, says=(r'^FAIL LB-ORDER seed=\d+: .*boot 5 .*not run',))


case('score: a boot that never ran: LB-ORDER red', t_missing)


def t_margin(td):
    pl = plan(FAMS, (1, 4), 12)
    take(td, pl, sd=0.01)
    why = []
    for m, verdict in (('0.10', 'beyond'), ('0.90', 'within'), ('0.70', 'unsettled')):
        r = score(td, '--m', m)
        w = want(r, code=0, says=(rf'^SCORE PAX-OVER-LINUX-BUILD smp=4: .* m {m}: {verdict}',))
        if w:
            why.append(f'm {m}: {w}')
    return '; '.join(why) or None


case('score: the margin is the score\'s: one take read against 0.10, 0.90 and 0.70 (beyond, within, unsettled)', t_margin)


def t_pv(td):
    pl = plan(FAMS, SMPS, 6, extra=[{'family': 'Lpv', 'smp': n, 'boots': 3} for n in (1, 16)])
    pl['families']['Lpv'] = {'kernel': 'linux-pv', 'images': 3}
    take(td, pl)
    return want(score(td), passes=('LB-ORDER', 'LB-CELLS', 'LB-AA-LINUX', 'LB-AA-PAX-RELEASE'), code=0,
                says=(r'^SCORE PV-WORTH-BUILD smp=16: linux-pv over linux 0\.9\dx',
                      r'^SCORE PV-WORTH-ONE-JOB smp=1: linux-pv over linux 0\.9\dx'))


case('score: the paravirtual-on side cell printed against Linux, outside every verdict', t_pv)


def t_size(td):
    take(td / 'h1', plan(ALLFAM, SMPS, 3), sd=0.04, elapsed={'linux': 8.0, 'pax-release': 12.0, 'pax-native': 10.0})
    r = subprocess.run([sys.executable, '-I', '-B', str(BAR), 'size', str(td / 'h1' / 'boots.tsv'), '--plan',
                        str(td / 'h1' / 'plan.json'), '--workloads', 'build,spin,null', '--out', str(td / 'h2.json')],
                       capture_output=True, text=True)
    w = want(r, code=0, says=(r'^SIZE linux smp=4: sd \d\.\d+% .* boots 1[2-9]|^SIZE linux smp=4: sd \d\.\d+% .* boots [2-9]\d',
                              r'^SIZE-TOTAL \d+ boots, about \d+(\.\d)? minutes'))
    if w:
        return w
    h2 = json.loads((td / 'h2.json').read_text())
    why = []
    if h2['workloads'] != ['build', 'spin', 'null']:
        why.append(f'workloads {h2["workloads"]}')
    for c in h2['cells']:
        if c['boots'] % 3 or c['boots'] < 6:
            why.append(f'{c["family"]} at {c["smp"]}: {c["boots"]} boots, want a multiple of three and six or more')
    # the rule, recomputed here from the same sd the tool printed
    for m in re.finditer(r'^SIZE (\S+) smp=(\d+): sd (\d+\.\d+)% .*boots (\d+)$', r.stdout, re.M):
        kernel, n, sd, boots = m[1], int(m[2]), float(m[3]) / 100, int(m[4])
        up = max(0.02, 1.3 * sd)
        if kernel == 'linux':
            need = math.ceil((1.96 * up / 0.025) ** 2)
            need = max(12, -(-need // 6) * 6)
            if boots != need:
                why.append(f'linux at {n}: {boots} boots, the rule says {need}')
    if h2.get('seed') == 7:
        why.append('H2 kept H1\'s seed')
    return '; '.join(why) or None


case('size: H1\'s spreads give H2\'s boots by the pre-registered rule, in families\' multiples', t_size)


def t_size_split(td):
    take(td / 'h1', plan(ALLFAM, SMPS, 3), sd=0.09, elapsed={'linux': 30.0, 'pax-release': 40.0, 'pax-native': 30.0})
    r = subprocess.run([sys.executable, '-I', '-B', str(BAR), 'size', str(td / 'h1' / 'boots.tsv'), '--plan',
                        str(td / 'h1' / 'plan.json'), '--workloads', 'build,spin,null', '--out', str(td / 'h2.json')],
                       capture_output=True, text=True)
    return want(r, code=0, says=(r'^SIZE-HOLDS (2 holds of at most 40 minutes|over 80 minutes: not sized to fit: )',))


case('size: a take that does not fit one hold says how it splits, never shrinks', t_size_split)

bad = 0
with tempfile.TemporaryDirectory() as td:
    for k, (name, fn) in enumerate(cases):
        d = pathlib.Path(td) / f'case{k}'
        try:
            why = fn(d) if BAR.exists() else 'no bar.py'
        except Exception as e:  # a case that cannot run is a red case, said by name
            why = f'{type(e).__name__}: {e}'
        if why:
            bad += 1
            print(f'FAIL BAR-SELFTEST {name}: {why}')
        else:
            print(f'PASS BAR-SELFTEST {name}')
print(f'bar-selftest: {len(cases) - bad} of {len(cases)} cases as expected')
sys.exit(1 if bad else 0)
