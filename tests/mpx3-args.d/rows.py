#!/usr/bin/env python3
"""tests/mpx3-args.d/rows.py — tests/mpx3-args' rows: how much a new program may be given (execve's limits on its
argument and environment strings), on PAX and on this host's Linux at the same 1 MiB stack limit, read from
user/elf/argprobe.c's and user/elf/argmax-libc.c's `ARGS` lines.
  tests/mpx3-args.d/rows.py IMAGES TIERS LEGS
(tests/mpx3-args runs it: IMAGES its build directory, TIERS and LEGS space-separated.) It reads IMAGES/linux-before.txt
and IMAGES/linux-after.txt (both programs run here, natively) and, per tier and firmware, IMAGES/TIER/args-LEG.serial.log
with qemu-halt's status in .rc beside it, or args-LEG.skip, the reason the front did not boot that leg (UEFI with no
OVMF). Gated rows:
  A1 TAG              Linux: every row printed once, every field there, no row refused by the probe itself, the stack
                      limit 1 MiB when the rows ran; and the two runs (before and after the boots) the same
  A2 TIER LEG         the same on PAX, init ended with status 0, and qemu-halt held the machine halted; a leg with
                      neither a transcript nor a skip did not run, and fails; so does a run with no leg read
  ARGS-LINUX T L      every row's answer and figures (answer, bytes, strings, fillers, tail, past) on PAX equal
                      Linux's: what execve accepts, the most it accepts and what it answers one byte or one string past,
                      through both `#!` shapes (with an argument and without), and at a page's edge (a string whose
                      NUL is a mapped page's last byte, and one whose NUL would be the next, unmapped, page's first)
  ARGS-INTACT T L     no program PAX or Linux started was given other bytes than sent (`corrupt`), on either side
  ARGS-SYSCONF T L    the C library's ARG_MAX (sysconf(_SC_ARG_MAX), from the stack limit) on PAX equals Linux's, and
                      the most execve takes on PAX equals Linux's at that limit: the number reported is the number
                      honoured
Printed (`~`): ~ARGS-LIMIT T L, the most bytes and strings accepted (argv of 4,095-byte strings), PAX beside Linux.
Exit 0 when every gated row held, 1 otherwise, 2 on a usage error.
"""
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

# Every row the probe prints (argprobe run), in its order, then argmax-libc's; the fields each must carry.
ROWS = [('stack', ['read', 'soft', 'hard', 'set', 'now'])] + [
    (f'size kib={k}', ['bytes', 'strings', 'answer']) for k in (60, 65, 128, 255, 1024, 2048)] + [
    (f'strlen len={n}', ['bytes', 'answer']) for n in (131071, 131072)] + [
    (f'total where={w} s={s}', ['fillers', 'tail', 'bytes', 'strings', 'past'])
    for w, s in (('argv', 4095), ('envp', 4095), ('argv', 7), ('argv', 0), ('longpath', 4095), ('script', 4095),
                 ('script0', 4095))] + [
    ('edge where=nul-last', ['answer']), ('edge where=nul-unmapped', ['answer']),
    ('fault', ['answer']), ('done', ['spawn']),
    ('sysconf', ['stack_soft', 'stack_hard', 'set', 'now', 'arg_max'])]
COMPARE = ('answer', 'bytes', 'strings', 'fillers', 'tail', 'past')
# Answers that say the probe itself could not take the row: never a measurement.
REFUSED = ('nohash', 'spawn-refused', 'other', 'none-accepted', 'no-limit-within-probe', 'too-big-for-probe',
           'no-script', 'no-page-for-probe')
STACK = 1048576
LINE = re.compile(r'^ARGS (\S+)((?: \S+=\S+)*)\s*$')
INIT_ENDED = re.compile(r'^PAX: init .* ended with status 0', re.M)


def key_of(row, f):
    if row == 'size':
        return f'size kib={f.get("kib", "?")}'
    if row == 'strlen':
        return f'strlen len={f.get("len", "?")}'
    if row == 'total':
        return f'total where={f.get("where", "?")} s={f.get("s", "?")}'
    if row == 'edge':
        return f'edge where={f.get("where", "?")}'
    return row


def parse(text):
    """Every `ARGS` line, in order: (key, {field: value}); a value is an int where it reads as one."""
    out = []
    for raw in text.replace('\r', '').splitlines():
        m = LINE.match(raw)
        if not m:
            continue
        f = {}
        for kv in m.group(2).split():
            k, v = kv.split('=', 1)
            f[k] = int(v) if re.fullmatch(r'-?\d+', v) else v
        out.append((key_of(m.group(1), f), f))
    return out


def complete(parsed):
    """Problems with one run's rows: missing, repeated, unknown, a field missing, a row the probe could not take, the
    stack limit not 1 MiB."""
    problems = []
    got = [k for k, _f in parsed]
    fields = dict(ROWS)
    for k, _fl in ROWS:
        if got.count(k) != 1:
            problems.append(f'{k}: {got.count(k)} line(s), 1 wanted')
    for k, f in parsed:
        if k not in fields:
            problems.append(f'an unknown row {k}')
            continue
        for name in fields[k]:
            if name not in f:
                problems.append(f'{k}: no {name}')
        for name in ('answer', 'past'):
            if f.get(name) in REFUSED:
                problems.append(f'{k}: {name}={f[name]}')
        if k in ('stack', 'sysconf') and f.get('now') != STACK:
            problems.append(f'{k}: the stack limit {f.get("now")} when the rows ran, {STACK} wanted')
    return problems


def corrupt(parsed):
    return [k for k, f in parsed if f.get('answer') == 'corrupt' or f.get('past') == 'corrupt']


def table(parsed):
    return {k: f for k, f in parsed}


def limit(f):
    if not f or not isinstance(f.get('bytes'), int) or not isinstance(f.get('strings'), int):
        return None
    return f['bytes'], f['strings']


def check_linux(before, after):
    out = []
    pb, pa = complete(before), complete(after)
    for tag, p in (('before', pb), ('after', pa)):
        if p:
            out.append(('FAIL', 'A1', f'linux {tag}: ' + '; '.join(p[:6])))
        else:
            out.append(('PASS', 'A1', f'linux {tag}: every row once, every field there, the stack limit 1 MiB'))
    if not pb and not pa:
        tb, ta = table(before), table(after)
        moved = [k for k, _fl in ROWS if k not in ('stack', 'sysconf', 'done')
                 and any(tb[k].get(c) != ta[k].get(c) for c in COMPARE)]
        if moved:
            out.append(('FAIL', 'A1', 'linux: the runs before and after the boots differ at ' + ', '.join(moved)))
        else:
            out.append(('PASS', 'A1', 'linux: the runs before and after the boots answer the same'))
    return out


def check_pax(text, rc, linux, tag):
    """The gated rows of one PAX leg's transcript against Linux's rows; `rc` qemu-halt's status ('0' when HALTED)."""
    parsed = parse(text)
    out = []
    p = complete(parsed)
    ended = INIT_ENDED.search(text.replace('\r', '')) is not None
    if p or not ended or rc != '0':
        out.append(('FAIL', 'A2', f'{tag}: {"; ".join(p[:6])} init ended 0: {ended}, qemu-halt {rc}'))
    else:
        out.append(('PASS', 'A2', f'{tag}: every row once, init ended with status 0, halted'))
    P, L = table(parsed), table(linux)
    diff = []
    for k, _fl in ROWS:
        if k in ('stack', 'sysconf', 'done'):
            continue
        if k not in P or k not in L:
            diff.append(f'{k}: not read')
            continue
        d = [f'{c} {P[k].get(c)} (linux {L[k].get(c)})' for c in COMPARE if P[k].get(c) != L[k].get(c)]
        if d:
            diff.append(f'{k}: ' + ', '.join(d))
    if diff:
        out.append(('FAIL', 'ARGS-LINUX', f'{tag}: {len(diff)} row(s) differ from Linux at 1 MiB: ' + '; '.join(diff)))
    else:
        out.append(('PASS', 'ARGS-LINUX', f'{tag}: every row as Linux answers it at a 1 MiB stack limit'))
    bad = corrupt(parsed) + [f'linux {k}' for k in corrupt(linux)]
    if bad:
        out.append(('FAIL', 'ARGS-INTACT', f'{tag}: a program was given other bytes than sent: ' + ', '.join(bad)))
    else:
        out.append(('PASS', 'ARGS-INTACT', f'{tag}: every program started was given exactly the bytes sent'))
    ps, ls = P.get('sysconf', {}).get('arg_max'), L.get('sysconf', {}).get('arg_max')
    pl, ll = limit(P.get('total where=argv s=4095')), limit(L.get('total where=argv s=4095'))
    if ps is None or ls is None or ps != ls or pl is None or pl != ll:
        out.append(('FAIL', 'ARGS-SYSCONF', f'{tag}: sysconf(_SC_ARG_MAX) {ps} (linux {ls}); the most execve takes, '
                                            f'bytes and strings, {pl} (linux {ll})'))
    else:
        out.append(('PASS', 'ARGS-SYSCONF', f'{tag}: sysconf(_SC_ARG_MAX) {ps} as on Linux, and execve takes as much '
                                            f'as Linux does there ({pl[0]} bytes in {pl[1]} strings)'))
    out.append(('~', 'ARGS-LIMIT', f'{tag}: the most accepted (argv of 4,095-byte strings): pax {pl} linux {ll}'))
    return out


def run(images, tiers, legs):
    """Every row of one run of the front, read from its output tree. A leg the front did not boot has
    TIER/args-LEG.skip (its reason) and is reported SKIP; a leg with neither a transcript nor a skip did not run, and
    fails A2; so does a run in which no leg was read at all."""
    def read(p):
        return p.read_text(errors='replace') if p.exists() else ''
    out = []
    before, after = parse(read(images / 'linux-before.txt')), parse(read(images / 'linux-after.txt'))
    out += check_linux(before, after)
    legs_read = 0
    for tier in tiers:
        for leg in legs:
            log = images / tier / f'args-{leg}.serial.log'
            skip = images / tier / f'args-{leg}.skip'
            if not log.exists():
                if skip.exists():
                    out.append(('SKIP', 'A2', f'{tier} {leg}: {read(skip).strip() or "skipped by the front"}'))
                else:
                    out.append(('FAIL', 'A2', f'{tier} {leg}: no transcript and no skip (the boot did not run)'))
                continue
            legs_read += 1
            rcf = Path(str(log) + '.rc')
            rc = rcf.read_text().strip() if rcf.exists() else '?'
            out += check_pax(read(log), rc, before, f'{tier} {leg}')
    if legs_read == 0:
        out.append(('FAIL', 'A2', f'no PAX leg was read (tiers {" ".join(tiers)}, legs {" ".join(legs)})'))
    return out


def main(argv):
    if len(argv) != 4:
        print('usage: rows.py IMAGES TIERS LEGS', file=sys.stderr)
        return 2
    images, tiers, legs = Path(argv[1]), argv[2].split(), argv[3].split()
    fail = 0
    for status, row, msg in run(images, tiers, legs):
        if status == 'FAIL':
            fail = 1
        print(f'~{row} {msg}' if status == '~' else f'{status} {row} {msg}', flush=True)
    return fail


if __name__ == '__main__':
    sys.exit(main(sys.argv))
