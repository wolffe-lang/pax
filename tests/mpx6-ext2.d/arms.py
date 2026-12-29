"""Five kernels, the same four rows, in rotation, on exactly four host processors under the emulator without KVM.
  arms.py run OUT          builds, boots until the clock's end, prints `GT READ ...` a boot and the judge's lines
  arms.py judge LOG...     the judge alone, over one run log or several together (the two runs' for the final word)
  arms.py commits         the five commits, for the fetch
  arms.py selftest         the judge on made-up readings"""
import os, pathlib, re, shutil, statistics, subprocess, sys, time
ORDER = os.environ.get('PAX_DIRHINT_BOOTS') or 'forward'               # forward or backward: the two runs' only difference
C = {'base': 'fb5ba47294934b1cd2e75dd69d25779a4684c7b4', 'moved-only': '5467e730fbce04f5d800c2684ffebd0b3b659663', 'step': '6c737148f95eba473a4c7068a892d3bcbe65962b', 'routine-last': 'ee4cebbcec4ae2e1c04e5236fbf81cfc5dd5d8ec', 'no-attributes': 'c11d30721427a6a8994420f749ac0ee975286a3b'}
LAST_START = 180 * 60                                                 # no boot begins later than this after the run's begin
LIMIT = 900                                                           # a row's limit in every arm, 240 as shipped
# row: (its script, the read whose time is taken)
ROWS = {'blk-3m-4': ('mapped', 'after1'), 'writes-6m-4': ('giveup', 'at0'), 'blk-3m-1': ('mapped', 'after1'), 'writes-6m-1': ('giveup', 'at0')}
OVER = 1e9
GOT = []                                                              # this run's own readings
FAST, LINE, ENOUGH = 1.0, 2.75, 3


def say(s):
    print(s, flush=True)


def kind(rs):
    """One arm's ratios of one row: FEW, NORMAL, DOUBLE or MIXED. A ratio under FAST is the row's fast mode and says nothing."""
    slow = [r for r in rs if r >= FAST]
    if len(slow) < ENOUGH:
        return 'FEW'
    high = sum(r >= LINE for r in slow)
    return 'DOUBLE' if high * 4 >= len(slow) * 3 else 'NORMAL' if high * 4 <= len(slow) else 'MIXED'


def judge(reads):
    """reads: [(arm, row, ms or OVER or None)]; (lines, decision)"""
    out, arms = [], {}
    for arm in C:
        kinds = []
        for name in ('blk-3m', 'writes-6m'):
            one = [v for a, r, v in reads if a == arm and r == name + '-1' and v and v != OVER]
            four = [v for a, r, v in reads if a == arm and r == name + '-4' and v]
            if not one:
                out.append(f'GT ARM {arm} {name}: no 1-processor time')
                kinds.append('FEW')
                continue
            m = statistics.median(one)
            rs = [OVER if v == OVER else v / m for v in four]
            kinds.append(kind(rs))
            out.append(f'GT ARM {arm} {name}: {kinds[-1]} 1p median {m / 1000:.1f} s of {len(one)}, ratios '
                       + (' '.join('OVER' if r == OVER else f'{r:.2f}' for r in sorted(rs)) or 'none'))
        known = {k for k in kinds if k != 'FEW'}
        arms[arm] = known.pop() if len(known) == 1 else 'FEW' if not known else 'MIXED'
    b, mo, st, la, no = (arms[a] for a in C)
    out.append('GT ARMS ' + ' '.join(f'{a}={k}' for a, k in arms.items()))
    if b == 'FEW' or st == 'FEW':
        d = 'TOO FEW: slow-mode readings of the base or the step'
    elif (b, st) != ('NORMAL', 'DOUBLE'):
        d = 'NOT REPRODUCED: the base is not normal or the step not double on this host, so no other arm says anything'
    elif 'FEW' in arms.values():
        d = 'TOO FEW: slow-mode readings of a comparison arm'
    elif 'MIXED' in arms.values():
        d = 'UNCLEAR: an arm reads both ways'
    elif no == 'DOUBLE':
        d = 'ELSEWHERE: slow without the attribute work too, so the pointer-time commit or the shifts it makes'
    elif (mo, la) == ('DOUBLE', 'NORMAL'):
        d = 'PLACEMENT: padding alone slows the base, and the routine linked last costs nothing'
    elif (mo, la) == ('NORMAL', 'DOUBLE'):
        d = 'ATTRIBUTES: padding costs nothing, and the attribute work is slow wherever its routine sits'
    else:
        d = f'UNCLEAR: moved-only {mo}, routine-last {la}, no-attributes {no}'
    return out, d


def readings(text):
    got = []
    for a, r, v in re.findall(r'^GT READ \d+ (\S+) (\S+) (\S+) ', text, re.M):
        got.append((a, r, OVER if v == 'OVER' else None if v == 'BROKEN' else int(v)))
    return got


def tell(reads):
    lines, d = judge(reads)
    for ln in lines:
        say(ln)
    say('GT DECISION ' + d)


def four_cpus():
    """Four processors: two cores with both their threads where the host has threads (a hosted runner's shape), else any four."""
    have = sorted(os.sched_getaffinity(0))
    pairs = []
    for c in have:
        try:
            s = pathlib.Path(f'/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list').read_text().strip()
        except OSError:
            s = str(c)
        mates = []
        for part in s.split(','):
            a, _, b = part.partition('-')
            mates += range(int(a), int(b or a) + 1)
        if len(mates) == 2 and mates[0] == c and all(m in have for m in mates):
            pairs.append(mates)
    if len(pairs) >= 2:
        return pairs[-2] + pairs[-1], 'two cores, both threads of each'
    return have[-4:], 'four processors, no thread pairs seen'


def fake_row(arm, row, n):
    one = {'blk-3m-1': 50000, 'writes-6m-1': 42000}.get(row)
    if one:
        return one
    base = 50000 if row.startswith('blk') else 42000
    slow = arm in ('step', 'moved-only')
    return int(base * (0.2 if (n + len(arm)) % 5 == 0 else 3.4 if slow else 1.8))


def boot(out, arm, tree, elf, row, n, cpus, fake):
    script, read = ROWS[row]
    t = time.time()
    work = out / 'work' / 'rows' / f'{n:02d}-{arm}-{row}'
    if fake and os.environ['GT_REHEARSE'] == 'broken':
        say(f'GT READ {n} {arm} {row} BROKEN wall=0s')
        return False
    if fake:
        v = fake_row(arm, row, n)
        GOT.append((arm, row, v))
        say(f'GT READ {n} {arm} {row} {v} wall=0s')
        return True
    work.parent.mkdir(exist_ok=True)
    cmd = ['taskset', '-c', ','.join(map(str, cpus)), sys.executable, '-I', str(tree / f'tests/mpx6-ext2.d/{script}.py'), str(elf), str(work),
           '--label', arm, '--rows', row, '--firmware', 'bios', '--accel', 'tcg']
    log = out / 'logs' / f'{n:02d}-{arm}-{row}.log'
    with open(log, 'w') as f:
        try:
            subprocess.run(cmd, cwd=tree, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=2 * LIMIT + 200,
                           env=dict(os.environ, PAX_BUILD=str(out / 'work' / f'build-{arm}')))
        except subprocess.TimeoutExpired:
            f.write('GT: the row script never ended\n')
    wall, text = time.time() - t, log.read_text(errors='replace')
    serials = sorted(work.glob('**/serial.log'))
    said = b''.join(p.read_bytes() for p in serials).replace(b'\r', b'').decode(errors='replace')
    commit = set(re.findall(r'^kernel: ([0-9a-f]{40}) ', said, re.M))
    m = re.search(rf'^OTHER-{read} \S+ {row} \w+ .*?at_ms=(\d+)', text, re.M)
    v = m[1] if m else 'OVER' if wall >= LIMIT - 15 and 'PANIC' not in said else 'BROKEN'
    if commit != {C[arm]}:
        v = 'BROKEN'
    GOT.append((arm, row, OVER if v == 'OVER' else None if v == 'BROKEN' else int(v)))
    end = re.findall(r'^(?:PASS|FAIL) .*$', text, re.M)
    given = sum(int(x) for x in re.findall(r'^block: vda: (\d+) blocks given up', said, re.M))
    say(f'GT READ {n} {arm} {row} {v} wall={wall:.0f}s {end[-1].split()[0] if end else "NO-VERDICT"} given={given} load={os.getloadavg()[0]:.1f}'
        + ('' if commit == {C[arm]} else f' commit={sorted(commit)}'))
    for p in serials:
        shutil.copy(p, out / 'serial' / f'{n:02d}-{arm}-{row}.serial.log')
    if v == 'BROKEN':
        say('  ' + '\n  '.join((text.splitlines() + said.splitlines()[-6:])[-16:]))
    shutil.rmtree(work, ignore_errors=True)
    return v != 'BROKEN'


def run(out):
    out = pathlib.Path(out)
    fake, t0 = bool(os.environ.get('GT_REHEARSE')), float(os.environ['GT_BEGAN'])
    (out / 'logs').mkdir()
    (out / 'serial').mkdir()
    pax, trees, elves = out / 'work/pax', {}, {}
    for arm, c in C.items():
        trees[arm] = tree = out / 'work' / f'tree-{arm}'
        subprocess.run(['git', 'worktree', 'add', '-q', '--detach', str(tree), c], cwd=pax, check=True)
        t = time.time()
        if not fake:
            env = dict(os.environ, PAX_BUILD=str(out / 'work' / f'build-{arm}'))
            with open(out / 'logs' / f'build-{arm}.log', 'w') as f:
                ok = subprocess.run(['bash', '-c', 'tools/fetch-limine && mkdir -p "$PAX_BUILD/native" && tools/build-kernel --src "$PWD/kernel/kmain_console.lu" "$PAX_BUILD/native"'],
                                    cwd=tree, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).returncode == 0
            elves[arm] = out / 'work' / f'build-{arm}' / 'native/kmain_console.elf'
            if not ok or not elves[arm].is_file():
                say(f'GT BUILD {arm} failed\n  ' + '\n  '.join((out / 'logs' / f'build-{arm}.log').read_text(errors='replace').splitlines()[-20:]))
                return 1
            shutil.copy(elves[arm], out / 'serial' / f'{arm}.elf')
        # after the build, so that the kernel names a clean commit: the rows' limit, the same in every arm
        p = tree / 'tests/mpx6-ext2.d/mapped.py'
        s = p.read_text()
        if s.count('\nBOOT_S = 240\n') != 1:
            say(f'GT BUILD {arm}: no limit of 240 to change')
            return 1
        p.write_text(s.replace('\nBOOT_S = 240\n', f'\nBOOT_S = {LIMIT}\n'))
        say(f'GT BUILD {arm} {c[:9]} {time.time() - t:.0f}s')
    say('GT BUILT 5 of 5')
    cpus, how = ([0, 1, 2, 3], 'made up') if fake else four_cpus()
    if len(cpus) != 4:
        say('GT HOST not four processors to run on')
        return 1
    say(f'GT CPUS {",".join(map(str, cpus))}: {how}')
    arms = list(C) if ORDER == 'forward' else list(C)[::-1]
    n, rnd, fine, full, inrow = 0, 0, True, 0, 0
    while True:
        k = rnd % len(arms)
        turns = [(a, r) for a in arms[k:] + arms[:k] for r in (list(ROWS) if rnd % 2 == 0 else list(ROWS)[:2])]
        for arm, row in turns:
            if (n >= 80) if fake else (time.time() - t0 > LAST_START):
                break
            n += 1
            good = boot(out, arm, trees[arm], elves.get(arm), row, n, cpus, fake)
            fine, inrow = fine and good, 0 if good else inrow + 1
            if inrow == 3:
                say(f'GT STOPPED after boot {n}: three in a row broke, so nothing is judged')
                return 1
        else:
            full += 1
            rnd += 1
            continue
        break
    say(f'GT ROUNDS {full} whole, {n} boots, {time.time() - t0:.0f}s since the begin')
    tell(GOT)
    if fine:
        say('GT MEASURED every boot named its own commit and gave a time or passed the limit')
    return 0 if fine else 1


def selftest():
    def made(**slow):
        out = []
        for arm in C:
            r = slow[arm.replace('-', '_')]
            for name in ('blk-3m', 'writes-6m'):
                out += [(arm, name + '-1', 50000)] * 2 + [(arm, name + '-4', x if x in (OVER, None) else int(50000 * x)) for x in r]
        return out
    N, D, F = [1.7, 2.3, 0.2, 1.8], [3.3, 3.6, 0.1, OVER], [0.2, 0.3, 0.1, 1.8]
    want = [(dict(base=N, moved_only=D, step=D, routine_last=N, no_attributes=N), 'PLACEMENT'),
            (dict(base=N, moved_only=N, step=D, routine_last=D, no_attributes=N), 'ATTRIBUTES'),
            (dict(base=N, moved_only=N, step=D, routine_last=D, no_attributes=D), 'ELSEWHERE'),
            (dict(base=N, moved_only=D, step=D, routine_last=N, no_attributes=D), 'ELSEWHERE'),
            (dict(base=N, moved_only=N, step=N, routine_last=N, no_attributes=N), 'NOT REPRODUCED'),
            (dict(base=D, moved_only=D, step=D, routine_last=D, no_attributes=D), 'NOT REPRODUCED'),
            (dict(base=N, moved_only=D, step=D, routine_last=D, no_attributes=N), 'UNCLEAR'),
            (dict(base=N, moved_only=N, step=D, routine_last=N, no_attributes=N), 'UNCLEAR'),
            (dict(base=N, moved_only=[1.7, 1.8, 3.4, 3.5], step=D, routine_last=N, no_attributes=N), 'UNCLEAR'),
            (dict(base=F, moved_only=D, step=D, routine_last=N, no_attributes=N), 'TOO FEW'),
            (dict(base=N, moved_only=F, step=D, routine_last=N, no_attributes=N), 'TOO FEW')]
    bad = [f'{w} read as {judge(made(**k))[1]}' for k, w in want if not judge(made(**k))[1].startswith(w + ':')]
    t = 'GT READ 1 base blk-3m-4 90000 wall=1s\nGT READ 2 step blk-3m-4 OVER wall=901s\nGT READ 3 step blk-3m-1 BROKEN wall=3s\n'
    if readings(t) != [('base', 'blk-3m-4', 90000), ('step', 'blk-3m-4', OVER), ('step', 'blk-3m-1', None)]:
        bad.append('the readings')
    if 'no 1-processor time' not in ' '.join(judge([('base', 'blk-3m-4', 5)])[0]):
        bad.append('a ratio without its 1-processor time')
    for b in bad:
        say('GT SELFTEST arms: ' + b)
    say('GT SELFTEST arms FAILED' if bad else 'GT SELFTEST arms ok')
    return int(bool(bad))


if __name__ == '__main__':
    if ORDER not in ('forward', 'backward'):
        sys.exit('arms: the order is forward or backward')
    if sys.argv[1] == 'commits':
        print(*C.values())
        sys.exit(0)
    if sys.argv[1] == 'selftest':
        sys.exit(selftest())
    if sys.argv[1] == 'judge':
        tell([x for p in sys.argv[2:] for x in readings(pathlib.Path(p).read_text(errors='replace'))])
        sys.exit(0)
    sys.exit(run(sys.argv[2]))
