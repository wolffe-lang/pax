#!/usr/bin/env python3
"""Judge between-probe.h. A missing or malformed measurement is not a red
clock witness. No Linux assumption about the quantum of the coarse aliases.
"""
import re
import sys
from pathlib import Path

TICK = 10_000_000
PM = 3_579_545
TURN = 1 << 24


def check(condition, message):
    if not condition:
        raise ValueError(message)


def parse(text):
    values = {}
    check('PANIC' not in text and text.splitlines().count('BETWEEN done') == 1, 'boot did not finish')
    for line in text.splitlines():
        if not line.startswith('BETWEEN ') or line == 'BETWEEN done':
            continue
        check(re.fullmatch(r'BETWEEN [a-z]+(?: [0-9]+){5}', line), f'bad line {line!r}')
        _, kind, index, *fields = line.split()
        rows = values.setdefault(kind, {})
        check(int(index) not in rows, f'duplicate {kind} {index}')
        rows[int(index)] = tuple(map(int, fields))
    return values


def late(data):
    before, ceiling, seed, after = data['shift'][0]
    first, second, third, end = data['steps'][0]
    check(seed != 2**64-1 and 0 < first < 1000 and before <= ceiling, 'no AP check or no initial qualification')
    check(data['worker'].keys() == {0, 1}, 'need two workers')
    left, right = data['worker'].values()
    check(bin(left[0] | right[0]).count('1') == 2 and left[1] == right[1] == 32, 'need both processors')
    turn, answers, wakes, _ = data['group'][2]
    check(turn == 64 and answers - wakes >= 95000, 'no ordered exchange or no fast answers')
    return {'LATE-SEED': (ceiling <= seed <= after <= end, f'{before=} {ceiling=} {seed=} {after=} {end=}'),
            'LATE-STICKY': (second == third == TICK, f'steps {first} {second} {third}'),
            'HANDOFF': (not left[2] + right[2], f'{left[2]+right[2]} backwards in 100064 reads')}


def judge(data, mode, policy=None):
    if mode == "late": return late(data)
    result = {}

    def row(name, ok, detail):
        result[name] = (ok, detail)

    host = mode == 'linux'
    pm = mode == 'pm'
    n = 4 if pm else 0 if host else int(mode)
    ids = set(range(12)) - ({8, 9, 10} if host else set())
    if policy is None:
        policy = 'tick' if pm or data.get('res', {}).get(1, (None,))[-1] == TICK else 'fine'
    check(policy in ('tick', 'fine'), 'unknown clock policy')
    short = {1} if pm else ids - ({5, 6} if host else set())
    check(data['short'].keys() == short, 'short-loop clock set')
    for c, (samples, advanced, back, minimum) in data['short'].items():
        check(32 <= samples <= 64 and advanced <= samples, f'clock {c}: need 32 short intervals')
        coarse = not host and policy == 'tick' and c not in (2, 3)
        moves = advanced == 0 if coarse else advanced * 2 >= samples and 0 < minimum < TICK
        row(f'SHORT-{c}', moves and not back,
            f'{advanced}/{samples} advanced within one tick, {back} backwards, min {minimum} ns')
    if not pm:
        check(data['res'].keys() == ids, 'resolution clock set')
        for c, (rc, nil, sec, ns) in data['res'].items():
            want = 0 < ns < 1000
            if host and c in (5, 6): want = 0 < ns < 1_000_000_000
            if not host and policy == 'tick' and c not in (2, 3): want = ns == TICK
            row(f'RES-{c}', not (rc or nil or sec) and want,
                f'errno {rc}, null errno {nil}, resolution {sec}s {ns}ns')
        row('RES-ERRNO', data['errno'][0] == (22, 14, 42, 21), str(data['errno'][0]))
        idle, busy = data['sleep'][0], data['sleep'][1]
        check(all(x[0] >= 90_000_000 for x in (idle, busy)), 'sleep did not span 90 ms')
        row('CPU-SLEEP', idle[1] < idle[0] // 4 and max(idle[2], busy[2]) < min(idle[0], busy[0]) // 4,
            f'wall/process/thread ns alone {idle[:3]} with sibling {busy[:3]}')
        begin, end, group0, group1 = data['spin'][0]
        row('CPU-SPIN', busy[0] // 2 < end - begin < 2 * busy[0] and busy[0] // 2 < busy[1] <= busy[3]
            and busy[1] - busy[2] > busy[0] // 3 and group1 - group0 >= (end - begin) * 9 // 10,
            f'spinner {end-begin} ns in group {group1-group0} ns, parent wall/process/thread/after join {busy}')
    else:
        check(data['fallback'].keys() == {0} and data['fallback'][0][0] == TURN - 1,
              'need invariant bit cleared and a 24-bit counter')
        row('PIVOT', data['pivot'][0] == (0, 0, 0, 0), f"failed vector {data['pivot'][0][0]}")
        row('PM-FALLBACK', data['fallback'][0][1:] == (0, 0, TICK), str(data['fallback'][0]))
        for i, name in enumerate(('MOUSE', 'KEYS')):
            fine, outside, step, _ = data['input'][i]
            row(name, fine == 0 and outside == 0 and step == TICK,
                f'{fine} off tick, {outside} outside, step {step}')
        a, b, hz, mask = data['wrap'][0]
        check(mask == TURN - 1 and hz > 0 and data['drift'].keys() == set(range(1, 13)), 'PM control coverage')
        mono, firmware, ticks, cycles = data['drift'][12]
        check(cycles >= hz * 55, 'short PM run')
        elapsed = cycles * 1_000_000_000 // hz
        expected = firmware * PM // (TURN * 1_000_000_000)
        row('PM-WRAP', b-a in (expected, expected+1) and abs(elapsed-firmware) < elapsed // 20,
            f'{b-a} turns, firmware {firmware} ns, cycles imply {elapsed} ns')
        gap = max(max(abs(m-f), abs(m-t*TICK)) for m, f, t, _ in data['drift'].values())
        row('DRIFT', gap <= 3*TICK, f'maximum tick or reference error {gap} ns over {mono} ns')
        wraps, delta, duration, rate = data['race'][4]
        check(rate == hz and 0 < duration < 2 * hz, 'PM race must fit in less than half a wrap')
        predicted = duration * 1_000_000_000 // hz
        row('PM-SHARED', wraps <= 1 and abs(delta-predicted) < 50_000_000,
            f'{wraps} turns, advanced {delta} ns in {predicted} ns by cycles')
    if not host:
        check(data['worker'].keys() == set(range(n)), 'worker coverage')
        workers = data['worker'].values()
        seen = 0
        for mask, rounds, _, _ in workers:
            check(mask and rounds == 32, 'all 32 rounds per worker')
            seen |= mask
        cpus = bin(seen).count('1')
        check(cpus >= max(1, n // 2), f'only {cpus} CPUs observed across {n} workers')
        turn, answers, wakes, other = data['group'][n]
        if not pm:
            row('HANDOFF', turn == 32*n and not any(w[2] for w in workers), f'{turn} turns and {50000*n} bounded reads on {cpus} observed CPUs, {sum(w[2] for w in workers)} backwards')
            check(all(w[3] > 0 for w in workers), 'missing cycle count')
            costs = [w[3] // 50000 for w in workers]
            row('FAST', 0.95 * 50000*n < answers-wakes <= 50100*n and other < 0.05 * 50000*n,
                f'{answers-wakes} fast, {other} other, cycles/call by thread {costs}')
    return result


if __name__ == '__main__':
    try:
        serial = Path(sys.argv[2]).read_text(errors='replace')
        policy = sys.argv[3] if len(sys.argv) == 4 else None
        if policy is None and sys.argv[1] != 'linux':
            matches = re.findall(r'^time source: (tick|fine) ', serial, re.M)
            check(len(matches) == 1, 'missing or duplicate boot clock policy')
            policy = matches[0]
        rows = judge(parse(serial), sys.argv[1], policy)
    except (ValueError, KeyError) as e:
        sys.exit(f'INCOMPLETE {e}')
    for key, (ok, detail) in rows.items():
        print('PASS' if ok else 'FAIL', 'BETWEEN-' + key, detail)
    sys.exit(0 if all(ok for ok, _ in rows.values()) else 1)
