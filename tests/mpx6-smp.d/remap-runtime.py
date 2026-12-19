"""Independent remap windows; elapsed time is reported, never the ownership test."""
import re

ROWS = ('MM-MREMAP-OFFLOCK', 'MEM-MREMAP-WORK', 'MEM-MREMAP-MOVE', 'MEM-MREMAP-RACES')
KEYS = ('mode cpu root stages locked off wrong active slots steps zeros mapped injected ranges singles '
        'answered dst peer key second timeout published refused holds longest compared mismatch room address picks').split()
GROUP = {'owner': 0, 'growth': 1, 'sparse': 1, 'plain': 1, 'oracle': 1,
         'move': 2, 'shrink': 2, 'rollback': 2, 'race': 3}


def evaluate(text, kvm):
    errors = {r: [] for r in ROWS}
    observed = {}
    for line in text.splitlines():
        if not line.startswith('SMP-REMAP '):
            continue
        bits = line.split()
        kind = bits[1]
        if kind in ('hz', 'refusals', 'frames', 'protection'):
            continue
        i = GROUP.get(kind, 0)
        if (kind not in GROUP or len(bits) != 5 + len(KEYS) or not all(x.isdecimal() for x in bits[2:])):
            errors[ROWS[i]].append('malformed: ' + line[:80])
            continue
        sample, good, pages, *raw = map(int, bits[2:])
        if (kind, sample) in observed or not good == 1:
            errors[ROWS[i]].append(f'{kind} {sample}: duplicate or bad guest result')
        observed[kind, sample] = (pages, dict(zip(KEYS, raw)))

    def check(kind, sample, pages, mode, stages, predicate):
        bad = errors[ROWS[GROUP[kind]]]
        if (kind, sample) not in observed:
            bad.append(f'missing {kind} {sample}')
            return
        n, m = observed.pop((kind, sample))
        if (n != pages or m['mode'] != mode or m['stages'] & stages != stages or
                not 1 <= m['cpu'] <= 4 or not m['root'] or m['wrong'] or m['active'] or not predicate(m)):
            bad.append(f'{kind} {sample}: pages {n} {m}')

    def off(m):
        return m['off'] and not m['locked']

    for i, (n, mode, stages) in enumerate([(1, 1, 1), (3, 2, 21), (1, 3, 3), (3, 4, 61),
                                           (1, 5, 1), (1, 6, 1), (1, 6, 1), (1, 7, 1)], 1):
        check('owner', i, n, mode, stages, off if i <= 4 else lambda m: m['locked'] and not m['off'])
    if re.findall(r'^SMP-REMAP refusals (.*)$', text, re.M) != ['8']:
        errors[ROWS[0]].append('invalid flag, address, target or length result')
    sizes = (1, 256, 16384, 16777216 if kvm else 262144)
    for i, n in enumerate(sizes):
        check('growth', i, n, 10, 5, lambda m: off(m) and 0 < m['slots'] <= 4096 and not m['zeros'])
        if i:
            check('sparse', i - 1, n, 17, 45, lambda m: off(m) and m['steps'] == m['mapped'] == 2 and not m['zeros'])
    check('plain', 0, 257, 10, 1, lambda m: 0 < m['slots'] <= 4096)
    for seed in (1, 2, 3):
        check('oracle', seed, 64, 8, 61, lambda m: m['compared'] == 64 and m['room'] == 48 and
              m['picks'] == 8 and not m['mismatch'])
    timing = ''
    for i, n in enumerate((1, 32, 33, 256, 257, 1024, 8192)):
        chunks = (n + 255) // 256
        if i == 6 and ('move', i) in observed:
            m = observed['move', i][1]
            hz = re.findall(r'^SMP-REMAP hz (\d+)$', text, re.M)
            if len(hz) != 1 or not int(hz[0]) or not m['holds'] or not m['longest']:
                errors[ROWS[2]].append('missing calibrated hold')
            else:
                timing = f"longest sys:25 {m['longest']} cycles at {hz[0]} Hz = {1000*m['longest']/int(hz[0]):.4f} ms"
        check('move', i, n, 9 if i == 6 else 11, 61,
              lambda m: m['ranges'] == 2 * chunks and not m['singles'] and m['answered'] and
              m['mapped'] == n and m['zeros'] == (n if i == 6 else 1))
    check('shrink', 0, 1024, 12, 3, lambda m: m['ranges'] == 4 and not m['singles'] and m['answered'])
    for mode in (13, 14, 15):
        check('rollback', mode, 300, mode, 29 if mode == 15 else 61,
              lambda m: m['injected'] == 1 and m['address'] and m['mapped'] == {13: 256, 14: 258, 15: 0}[mode]
              and m['zeros'] == (258 if mode == 15 else 300))
    free = re.findall(r'^SMP-REMAP frames (\d+) (\d+) (\d+)$', text, re.M)
    if len(free) != 1 or free[0][0] != free[0][1] or not int(free[0][0]) or int(free[0][2]):
        errors[ROWS[2]].append('frames not restored after reap: ' + str(free))
    if text.splitlines().count('SMP-REMAP protection kept') != 1:
        errors[ROWS[2]].append('missing protection control')
    audit = re.findall(r'^frames-audit spaces (\d+) leaves (\d+) unmarked 0 doubled 0 outside 0 exempt \d+$', text, re.M)
    if len(audit) != 1 or not all(map(int, audit[0])):
        errors[ROWS[2]].append('missing or dirty frame audit')
    for i, key in enumerate((526, 11, 57, 59, 59, 526, 526), 20):
        check('race', i, 19, i, 45, lambda m: off(m) and m['dst'] and 1 <= m['peer'] <= 4 and
              m['peer'] != m['cpu'] and m['key'] == key and not m['timeout'] and
              (i != 24 or (1 <= m['second'] <= 4 and m['second'] not in (m['peer'], m['cpu']) and
                           m['published'] and m['refused'])))
    for kind, sample in observed:
        errors[ROWS[GROUP[kind]]].append(f'unexpected {kind} {sample}')
    if text.splitlines().count('SMP-PROBE done') != 1 or not re.search(r'^halt$', text, re.M):
        for row in ROWS:
            errors[row].append('incomplete guest')
    return errors, timing


def fixture(kvm=True):
    lines = ['SMP-REMAP frames 200000 200000 0', 'SMP-REMAP protection kept',
             'SMP-REMAP refusals 8', 'SMP-REMAP hz 3000000000',
             'frames-audit spaces 1 leaves 9 unmarked 0 doubled 0 outside 0 exempt 1']

    def add(kind, i, n, mode, stages, **values):
        d = dict(mode=mode, cpu=1, root=8192, stages=stages, off=1)
        d.update(values)
        lines.append(f'SMP-REMAP {kind} {i} 1 {n} ' + ' '.join(str(d.get(k, 0)) for k in KEYS))

    for i, (mode, n, s) in enumerate(((1, 1, 1), (2, 3, 21), (3, 1, 3), (4, 3, 61), (5, 1, 1),
                                      (6, 1, 1), (6, 1, 1), (7, 1, 1)), 1):
        add('owner', i, n, mode, s, off=int(i < 5), locked=int(i >= 5))
    for i, n in enumerate((1, 256, 16384, 16777216 if kvm else 262144)):
        add('growth', i, n, 10, 5, slots=260)
        if i:
            add('sparse', i-1, n, 17, 45, steps=2, mapped=2)
    add('plain', 0, 257, 10, 1, slots=512)
    for i in range(1, 4):
        add('oracle', i, 64, 8, 61, compared=64, room=48, picks=8)
    for i, n in enumerate((1, 32, 33, 256, 257, 1024, 8192)):
        add('move', i, n, 9 if i == 6 else 11, 61, ranges=2*((n+255)//256), answered=1,
            mapped=n, zeros=n if i == 6 else 1, holds=2, longest=39000)
    add('shrink', 0, 1024, 12, 3, ranges=4, answered=4)
    for i in (13, 14, 15):
        add('rollback', i, 300, i, 61, injected=1, address=4096, mapped={13: 256, 14: 258, 15: 0}[i],
            zeros=258 if i == 15 else 300)
    for i, key in enumerate((526, 11, 57, 59, 59, 526, 526), 20):
        add('race', i, 19, i, 45, dst=4096, peer=2, key=key, second=3, published=1, refused=1)
    return '\n'.join(lines) + '\n'
