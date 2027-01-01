#!/usr/bin/env python3
"""rows.py's own proof: synthetic transcripts in the probe's and the kernel's shapes, each with
the rows it must pass and the rows it must fail by name: stage 2 green; stage 1 as it is (every row of
the default kind red at the gate, the guards green); and each plant's shape (one break in a green
kernel). No QEMU, no kernel: the parsing and the arithmetic only, and one read of bench.c (pax#735: each OUTPUT
line written in one write).

  python3 -I tests/mpx6-smp.d/rows-selftest.py
"""
import json
import pathlib
import re
import runpy
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
KTEXT = 0xffffffff80005000
SYMS = {'pax_ap_halt': (0xffffffff80001000, 0x10), 'pax_ap_park': (0xffffffff80000ff0, 0x10)}


# --- /proc/pax-cpus ------------------------------------------------------------------------------
def proc(n, active=None, started=None, stage=2, cur=None, user=100, tlb=5, cap=None, kthreads=None, heap=0,
         klock=(), overs=0, pc=200000, wevery=8, wtimed=None):
    """n processors. Stage 2: `runs` lines (cap: those past it on stage 1's idle line), `kthreads` 0 unless
    the dict says otherwise for a processor; stage 1: idle lines. `klock`: the kernel lock's wait counters, a dict of
    processor: (wait, free, waits), 0 0 0 for the others, after `klock passovers OVERS pass-cycles PC`; None: a kernel
    before the counters (no words, no line). `wevery`: the `klock wait-every` line (None: none); each processor's
    `klock-timed` ceil(waits / wevery) unless `wtimed` (a dict) says otherwise, and none at all with wtimed False."""
    active = n if active is None else active
    started = n if started is None else started
    head = f'available {n}\nactive {active}\nsource ACPI MADT\nonline-capable 0\ndisabled 0\n'
    idle = 0 if stage == 2 and not cap else (started - 1 if stage == 1 else n - cap)
    body = f'started {started}\nidle {idle}\n'
    if heap is not None:  # the kernel's word: whether its heap was started (0: the runtime can allocate nothing)
        body += f'heap-started {heap}\n'
    cur = cur or {}
    if klock is not None:
        body += f'klock passovers {overs} pass-cycles {pc}\n'
        if wevery is not None:
            body += f'klock wait-every {wevery}\n'

    def kw(i):
        if klock is None:
            return ''
        w = dict(klock).get(i, (0, 0, 0))
        t = '' if wtimed is False else f' klock-timed {(wtimed or {}).get(i, -(-w[2] // (wevery or 1)))}'
        return f' klock-wait {w[0]} klock-free {w[1]} klock-waits {w[2]}{t}'
    for i in range(n):
        c = cur.get(i, 'pid 1' if i == 0 else ('idle' if stage == 1 or (cap and i >= cap) else f'pid {100 + i}'))
        if i >= started:
            body += f'cpu {i} apic {i} parked\n'
        elif stage == 1 or (cap and i >= cap):
            body += (f'cpu {i} apic {i} boot current {c} ticks 300 nmis 0{kw(i)}\n' if i == 0 else
                     f'cpu {i} apic {i} idle current idle ticks 300 wakes 301 nmis 0{kw(i)}\n')
        else:
            k = (kthreads or {}).get(i, 0)
            body += (f'cpu {i} apic {i} {"boot" if i == 0 else "runs"} current {c} ticks 300 user {user} resched 4 '
                     f'kthreads {k} tlb {tlb}{"" if i == 0 else " wakes 302"} nmis 0{kw(i)}\n')
    return head + body


LOCK_RE = r' klock-wait \d+ klock-free \d+ klock-waits \d+(?: klock-timed \d+)?'


def block(tagname, p):
    """The probe's copy of /proc/pax-cpus `p` and its read of /proc/pax-held beside it: each processor's wait counters
    for the kernel lock (written on `p`'s lines by `proc`) on its pax-held line instead."""
    held = ''.join(f'cpu {m[1]} takes 0 timed 0 cycles 0 inner 0 0 0 0{"".join(re.findall(LOCK_RE, m[2]))}\n'
                   for m in re.finditer(r'^cpu (\d+) apic \d+ (?:boot|runs|idle) (.*)$', p, re.M))
    return (f'SMP-PROC {tagname} begin\n{re.sub(LOCK_RE, "", p)}SMP-PROC {tagname} end\n'
            f'SMP-LOCKS {tagname} begin\n{held}SMP-LOCKS {tagname} end\n')


def online(n):
    return '0' if n == 1 else f'0-{n - 1}'


def active_line(n, stage=2, cap=None):
    k = cap or n
    if stage == 1:
        return 'SMP-ACTIVE online 0 affinity-ret 8 mask 0x1 setaffinity-ret -38 cpus-allowed 1 cpus-allowed-list 0\n'
    return (f'SMP-ACTIVE online {online(k)} affinity-ret 8 mask {hex((1 << k) - 1)} setaffinity-ret 0 '
            f'cpus-allowed {format((1 << k) - 1, "x")} cpus-allowed-list {online(k)}\n')


def run_lines(n, stage=2, rounds=3, ratio=1.05, cap=None, user=None, seen=None, wcpu=990000):
    out = f'SMP-RUN jobs {n} loops 300000000\n'
    for r in range(rounds):
        pids = [200 + 10 * r + i for i in range(n)]
        out += f'SMP-RUN round {r} lone wall-us 1000000 cpu-us 1000000 status 0x0\n'
        runners = cap or n
        for k in range(4):
            cells = []
            for i in range(n):
                if stage == 1:
                    cells.append(f'{i}:{pids[k % n]}' if i == 0 else f'{i}:i')
                elif i >= runners or (seen is not None and i not in seen):
                    cells.append(f'{i}:i')
                elif i == k % runners:
                    cells.append(f'{i}:99')  # the sampler, where it ran this time
                else:
                    cells.append(f'{i}:{pids[(i + k) % n]}')
            out += f'SMP-RUN round {r} sample {k} ' + ' '.join(cells) + '\n'
        out += f'SMP-RUN round {r} workers ' + ' '.join(map(str, pids)) + '\n'
        wall = int(1000000 * (n if stage == 1 else ratio * (n / runners)))
        out += f'SMP-RUN round {r} jobs {n} wall-us {wall} cpu-us ' + ','.join([str(wcpu)] * n) + ' bad-status 0\n'
        phase = wall // 10000
        if user is not None:
            gains = user
        elif stage == 1:
            gains = ['-'] * n
        else:
            gains = [f'+{phase - 2}' if i < runners else '-' for i in range(n)]
        out += f'SMP-RUN round {r} phase-ticks {phase} user-ticks ' + ' '.join(f'{i}:{g}' for i, g in enumerate(gains)) + '\n'
    return out + 'SMP-RUN done\n'


def tlb_lines(stage=2, faulted='yes', lat=40, stale=0, tlb='+1', bfault='no'):
    b = '-' if stage == 1 else '1'
    t = '-' if stage == 1 else tlb
    out = ''
    for r in range(5):
        out += (f'SMP-TLB protect {r} faulted {faulted} latency-us {lat if faulted == "yes" else "-"} call-us 30 mprotect 0 '
                f'a-cpu 0 b-cpu {b} tlb {t} reads 1000\n')
    for r in range(5):
        if bfault == 'yes':  # tlb1b's own lines (B dead in h_segv: no count, no reads), with the fault named
            out += f'SMP-TLB replace {r} stale - reads 0 fixed yes b-fault yes a-cpu 0 b-cpu {b} tlb {t}\n'
        else:
            out += f'SMP-TLB replace {r} stale {stale} reads 200000 fixed yes b-fault no a-cpu 0 b-cpu {b} tlb {t}\n'
    return out + 'SMP-TLB done\n'


def stop_lines(held='yes', stop_us=None, rounds=5, pid=30, status='0x137f'):
    # pax#616: the five stop rounds; `held` one word for all or a list a round, `stop_us` the kill-to-status times
    held = held if isinstance(held, list) else [held] * rounds
    stop_us = stop_us or [80] * rounds
    return ''.join(f'SMP-SIGNAL stop {r} pid {pid} status {status} stop-us {stop_us[r]} cont status 0xffff held {held[r]} '
                   f'resumed yes w-cpu 1 p-cpu 0\n' for r in range(rounds))


def decided_lines(pid=30, sig=19, pairs=None, rounds=5):
    # the test kernel's line for each stop it decides: (running elsewhere, RESCHEDs sent) a stop
    return ''.join(f'testwords: stop pid {pid} sig {sig} running-elsewhere {r} resched-sent {k}\n'
                   for r, k in (pairs or [(1, 1)] * rounds))


def signal_lines(stage=2, usr1=None, kill=None, tgk=None, tid='yes', kill_status='0x9', resched='0:1 1:23 2:0 3:0',
                 held='yes', sleeper=None, ten=None, sleeper_status='0x0', stops=None):
    w = '-' if stage == 1 else '1'
    usr1 = usr1 or [30] * 9
    kill = kill or [50] * 5
    tgk = tgk or [30] * 9
    out = ''.join(f'SMP-SIGNAL usr1 {k} latency-us {v} w-cpu {w} p-cpu 0\n' for k, v in enumerate(usr1))
    out += stops if stops is not None else stop_lines(held)
    out += ''.join(f'SMP-SIGNAL kill {k} latency-us {v} status {kill_status} w-cpu {w} p-cpu 0\n' for k, v in enumerate(kill))
    out += ''.join(f'SMP-SIGNAL tgkill {k} latency-us {v} tid-ok {tid} t-cpu {w} m-cpu 0\n' for k, v in enumerate(tgk))
    out += 'SMP-SIGNAL tgkill-status 0x0\n'
    # the sleeper: a SIGUSR1 to a process whose main thread blocks it, its second thread asleep (`-` the sleeper's cpu)
    if sleeper != 'none':
        out += ''.join(f'SMP-SIGNAL sleeper {k} latency-us {v} s-cpu - p-cpu 0\n' for k, v in enumerate(sleeper or [40] * 30))
        for r, t in enumerate(ten or [10] * 20):
            # a round: taken, the worst send-to-handler time, and the kernel's counts across it (set, merged, took,
            # sleeps entered with one pending); a round of ten taken is ten set, none merged
            n, worst, merged, slept = (t, 40, 0, 0) if isinstance(t, int) else t
            out += (f'SMP-SIGNAL sleeper-ten round {r} taken {n} worst-us {worst} set {10 - merged} merged {merged} '
                    f'took {n} slept-pending {slept}\n')
        out += f'SMP-SIGNAL sleeper-status {sleeper_status}\n'
    out += f'SMP-SIGNAL resched {resched}\n' if resched is not None else ''
    return out + 'SMP-SIGNAL done\n'


def exit_lines(n, stage=2, statuses=('0x700', '0x700', '0x800', '0x800'), after=200000, stopped='none', back=None,
               left=None, settled=True):
    # each exec round: the group's VmRSS before its exec (`rss-kb`), MemFree when its wait4 returned (`waited-kb`) and
    # once its threads were off every processor and a reap had run (`settled-kb`), the settling's wait (`settle-ms`)
    # and the round's threads still current when it ended (`left`); back: the kB each round's settle gave back, five
    # values; left: five values; settled False prints the rounds without them (a probe from before the settled reading)
    run = 1 if stage == 1 else min(4, n)
    back, left = back or (0,) * 5, left or (0,) * 5
    out = ''.join(f'SMP-EXIT group {r} exiter {"main" if r < 2 else "sibling"} status {s} running {run} of 4\n'
                  for r, s in enumerate(statuses))
    for r in range(5):
        out += f'SMP-EXIT exec-child pid {40 + r}\n'
        out += f'SMP-EXIT exec {r} {"measured" if r else "warm"} status 0x900 running {run} of 4'
        kb = after if r == 4 else 200000
        if settled:
            out += (f' rss-kb 1316 waited-kb {kb - back[r]} settled-kb {kb} settle-ms {2000 if left[r] else 3}'
                    f' left {left[r]}')
        out += '\n'
    return out + f'SMP-EXIT frames-kb before 200000 after {after}\nSMP-EXIT stopped {stopped}\nSMP-EXIT done\n'


def wait_lines(n, stage=2, right=16, cpus=None, ticks='seen', resched=None, sampler=None, cpu=2800000):
    # ticks: each processor's ring-3 ticks gained while the children ran (the kernel's counters): 'seen' gives +30 to
    # each processor the sampler saw and +0 to the rest; a list gives them one by one; None prints no line (a probe
    # from before the counters)
    cpus = cpus or ('0' if stage == 1 else ','.join(str(i) for i in range(min(n, 16))))
    out = f'SMP-WAIT statuses right {right} of 16 cpu-us {cpu} expected-us 2720000 cpus {cpus}\n'
    if ticks == 'seen':
        seen = {int(x) for x in cpus.split(',')}
        ticks = ['+30' if i in seen else '+0' for i in range(n)]
    if ticks is not None:
        out += 'SMP-WAIT user-ticks' + ''.join(f' {i}:{d}' for i, d in enumerate(ticks)) + '\n'
    # resched: each processor's RESCHEDs taken while the children ran (a list); sampler: (samples, the processors it
    # sat on, each processor's idle samples): printed as INFO, never judged
    if resched is not None:
        out += 'SMP-WAIT resched' + ''.join(f' {i}:{d}' for i, d in enumerate(resched)) + '\n'
    if sampler is not None:
        k, on, idle = sampler
        out += f'SMP-WAIT samples {k} sampler-on {",".join(str(i) for i in on) or "-"} idle' + ''.join(f' {i}:{c}' for i, c in enumerate(idle)) + '\n'
    return out + 'SMP-WAIT done\n'


def tail():
    return 'SMP-PROBE done\nuser: smpprobe pid 1 exit_group 0 after 9000 runs\nrun: 1 commands\nPAX: init /bin/smpprobe ended with status 0; nothing left to run\nhalt\n'


def head(mode='rows'):
    return f'PAX: the console\nSMP-PROBE start mode {mode} pid 1\nSMP-PROBE tsc-hz 3000000000 loops-per-ms 300000\n'


def rows_text(n, stage=2, **kw):
    p = proc(n, active=1 if stage == 1 else n, stage=stage, kthreads=kw.get('kthreads'), heap=kw.get('heap', 0))
    t = head() + block('start', p) + active_line(n, stage)
    t += kw.get('run', run_lines(n, stage))
    t += kw.get('tlb', tlb_lines(stage))
    t += kw.get('signal', signal_lines(stage))
    t += kw.get('exit', exit_lines(n, stage))
    t += kw.get('wait', wait_lines(n, stage))
    return t + kw.get('extra', '') + block('end', p) + tail()


ALL6 = {'SMP-ACTIVE', 'SMP-RUN', 'SMP-TLB', 'SMP-SIGNAL', 'SMP-EXIT', 'SMP-WAIT'}
cases = []  # (name, text, args, meta, dumps, files, passes, fails)
KVM, TCG = 'accel: kvm\n', 'accel: tcg\n'


def case(name, text, args, passes, fails, meta=KVM, dumps=(), files=None, why=None, says=None, noread=()):
    # why: a regular expression some `FAIL ROW …` line must match (the red for the reason named, not only the row);
    # says: one some line of the row's output must match (what a green row prints, such as the processors it missed)
    cases.append((name, text, args, meta, list(dumps), files or {}, set(passes), set(fails), why, says, set(noread)))


# --- the default kind ----------------------------------------------------------------------------
for n in (2, 4, 16):
    case(f'stage 2 green at {n}', rows_text(n), ['--kind', 'rows', '--smp', str(n)], ALL6 | {'SMP-PAGE'}, set())
    case(f'stage 1 at {n}: every row red at the gate', rows_text(n, stage=1), ['--kind', 'rows', '--smp', str(n)],
         set(), ALL6)


def cut(p, last):
    # /proc/pax-cpus whose page ran out: the processors' lines after cpu `last` not written, `more N` for them
    kept = [x for x in p.splitlines(keepends=True) if not (x.startswith('cpu ') and int(x.split()[1]) > last)]
    return ''.join(kept) + f'more {sum(1 for x in p.splitlines() if x.startswith("cpu ")) - last - 1}\n'


# SMP-PAGE: /proc/pax-cpus is one page, and the processors' lines it cannot hold are counted by `more N`. A read the
# probe copied that ends so, or the probe's own word that one of its parsed reads did, is red by name (pax#1005 alone
# above the lock counters at 16 processors: reads ending `more 1` and `more 2`).
p16 = proc(16)
case('the page ran out in a copied read', rows_text(16).replace(block('end', p16), block('end', cut(p16, 13))),
     ['--kind', 'rows', '--smp', '16'], ALL6, {'SMP-PAGE'},
     why=r'^FAIL SMP-PAGE smp=16: /proc/pax-cpus ran out of its page: `end` \(\d+ bytes\) ends at cpu 13 with `more 2`')
case("the page ran out in one of the probe's own reads", rows_text(4, extra='SMP-PAGE more 1 bytes 3890 last cpu 14\n'),
     ['--kind', 'rows', '--smp', '4'], ALL6, {'SMP-PAGE'},
     why=r'^FAIL SMP-PAGE smp=4: /proc/pax-cpus ran out of its page: the probe: more 1 bytes 3890 last cpu 14')
case('stage 2 green under TCG', rows_text(4), ['--kind', 'rows', '--smp', '4'], ALL6, set(), meta=TCG)
# the CPU shares (each worker 0.8 of the lone, the children 0.8 of their work): the work is a loop count calibrated at
# boot, so its CPU time is the processor's speed at the time; under TCG the guest's TSC follows the host's clock, and on
# a shared host that speed moves within a boot (the hosted job at one head: the lone read 361, 889 and 475 ms for one
# second of work). Gated where the timed bounds are, printed elsewhere with the reason; every run says its accelerator
# and the host's processors.
low = dict(run=run_lines(2, wcpu=350000), wait=wait_lines(2, cpu=1100000))
case('low CPU shares under TCG: printed, not gated', rows_text(2, **low), ['--kind', 'rows', '--smp', '2', '--host-cpus', '4'],
     ALL6, set(), meta=TCG, says=r"^PASS SMP-RUN smp=2: .*tcg: not gated: CPU time of fixed work follows the host's speed under TCG")
case("low CPU shares under TCG: the children's said so", rows_text(2, **low), ['--kind', 'rows', '--smp', '2', '--host-cpus', '4'],
     ALL6, set(), meta=TCG, says=r"^PASS SMP-WAIT smp=2: the children's CPU 1100000 us .*tcg: not gated: CPU time of fixed work follows the host's speed under TCG")
case('low CPU shares under KVM: red', rows_text(2, **low), ['--kind', 'rows', '--smp', '2', '--host-cpus', '4'],
     ALL6 - {'SMP-RUN', 'SMP-WAIT'}, {'SMP-RUN', 'SMP-WAIT'}, why=r"the children's CPU 1100000 us against 2720000 us")
case('every run says its accelerator and the host\'s processors', rows_text(2), ['--kind', 'rows', '--smp', '2', '--host-cpus', '4'],
     ALL6, set(), says=r'^INFO SMP-HOST smp=2: accel kvm, 4 host CPUs for 2 processors')
case('the plant tlb: B reads on past PROT_NONE', rows_text(4, tlb=tlb_lines(faulted='no')),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-TLB'}, {'SMP-TLB'})
case('a stale read after the new page', rows_text(4, tlb=tlb_lines(stale=1734)), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-TLB'}, {'SMP-TLB'})
case('B took SIGSEGV on the page A replaced, present when the fault was routed', rows_text(4, tlb=tlb_lines(bfault='yes')),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-TLB'}, {'SMP-TLB'}, why=r'B took SIGSEGV on a page present at routing')
case('a stale read after the new page, named so', rows_text(4, tlb=tlb_lines(stale=1734)), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-TLB'}, {'SMP-TLB'}, why=r'B read the old page after the new one was written')
case('no shootdown counted', rows_text(4, tlb=tlb_lines(tlb='+0')), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-TLB'}, {'SMP-TLB'})
case('slow faults under KVM', rows_text(4, tlb=tlb_lines(lat=4000)), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-TLB'}, {'SMP-TLB'})
case('slow faults under TCG: printed, not gated', rows_text(4, tlb=tlb_lines(lat=4000)), ['--kind', 'rows', '--smp', '4'],
     ALL6, set(), meta=TCG)
tick = [3000, 7000, 500, 9000, 4000, 6000, 8000, 2500, 1000]
case('the plant resched: signals wait for the tick', rows_text(4, signal=signal_lines(usr1=tick, tgk=tick)),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'})
case('the plant resched under TCG: printed, not gated', rows_text(4, signal=signal_lines(usr1=tick, tgk=tick)),
     ['--kind', 'rows', '--smp', '4'], ALL6, set(), meta=TCG)
case('no RESCHED taken where the targets ran', rows_text(4, signal=signal_lines(resched='0:1 1:0 2:0 3:0')),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'})
case('no resched line', rows_text(4, signal=signal_lines(resched=None)), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'})
# the sleeper (tests/mpx3-threads' takers at four processors): a process-directed SIGUSR1 that only a sleeping second
# thread may take, woken where it can run; and ten 5 ms apart, each taken before the next comes (not queued: one
# still pending is taken once)
case('the sleeper woken within a tick: green', rows_text(4, signal=signal_lines()), ['--kind', 'rows', '--smp', '4'],
     ALL6, set())
case('the sleeper waits for a tick: red', rows_text(4, signal=signal_lines(sleeper=[40] * 27 + [9000, 40, 40])),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'sleeper: the worst 9000 us')
case('the sleeper waits for a tick under TCG: printed, not gated', rows_text(4, signal=signal_lines(sleeper=[40] * 27 + [9000, 40, 40])),
     ['--kind', 'rows', '--smp', '4'], ALL6, set(), meta=TCG)
case('the sleeper: one of 30 at 3 ms, within the bound', rows_text(4, signal=signal_lines(sleeper=[40] * 29 + [3000])),
     ['--kind', 'rows', '--smp', '4'], ALL6, set())
case('the sleeper: four of 30 over 2 ms: red', rows_text(4, signal=signal_lines(sleeper=[40] * 26 + [3000] * 4)),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'sleeper: 26 of 30 within 2 ms')
# ten 5 ms apart, twenty rounds: each SIGUSR1 handled before the next is sent (a pending signal ends the sleeper's
# interruptible sleep at once, so its delivery is bounded far below the 5 ms between sends); a round that loses one to
# a merge, its predecessor handled late, is red under the timed bounds and printed otherwise
LOST = [10] * 19 + [(9, 9800, 1, 1)]
case('a round loses one: merged into a pending one after a sleep entered with it pending: red', rows_text(4, signal=signal_lines(ten=LOST)),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'round 19: taken 9 of ten, the worst 9800 us')
case('a round loses one under TCG: printed, not gated', rows_text(4, signal=signal_lines(ten=LOST)),
     ['--kind', 'rows', '--smp', '4'], ALL6, set(), meta=TCG)
case('a round of ten, one late: red', rows_text(4, signal=signal_lines(ten=[10] * 19 + [(10, 6000, 0, 1)])),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'round 19: taken 10 of ten, the worst 6000 us')
case('the sleeper never woken', rows_text(4, signal=signal_lines(sleeper=[40] * 29 + ['-'])), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'never ran')
case('no sleeper lines', rows_text(4, signal=signal_lines(sleeper='none')), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'sleeper')
case('the sleeper\'s process ended badly', rows_text(4, signal=signal_lines(sleeper_status='0x8b')),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'sleeper process ended')
case('SIGSTOP not held: the target spun on after its stop status (its processor had nothing else to take)',
     rows_text(4, signal=signal_lines(held='no')), ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'},
     why=r'SIGSTOP not held')
# pax#616: five stop rounds, each held; the report within 2 ms in 4 of 5 where the timed bounds are held; in a test
# kernel (its decision lines) each stop's RESCHEDs sent equal to the process's threads running elsewhere
case('one stop round (a probe from before the five): red', rows_text(4, signal=signal_lines(stops=stop_lines(rounds=1))),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'stop rounds 1, want 5')
case('the fourth stop not held: red', rows_text(4, signal=signal_lines(held=['yes', 'yes', 'yes', 'no', 'yes'])),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'SIGSTOP not held.*\(1 of 5 so\)')
late_tick = [9000, 7000, 500, 8000, 6000]
case('stops reported a tick late under KVM: red', rows_text(4, signal=signal_lines(stops=stop_lines(stop_us=late_tick))),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'stop: 1 of 5 reported within 2 ms')
case('stops reported a tick late under TCG: printed', rows_text(4, signal=signal_lines(stops=stop_lines(stop_us=late_tick))),
     ['--kind', 'rows', '--smp', '4'], ALL6, set(), meta=TCG, says=r'stop reported after \[9000, 7000, 500, 8000, 6000\] us')
case('a shipped kernel: the counted stop not asked', rows_text(4), ['--kind', 'rows', '--smp', '4'], ALL6, set(),
     says=r'^PASS SMP-SIGNAL smp=4: .*the counted stop not asked')
case('a test kernel whose stops sent no RESCHED (stopreach): red', rows_text(4, extra=decided_lines(pairs=[(1, 0)] * 5)),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'}, why=r'a stop sent 0 RESCHEDs with 1 of')
case('one slow signal of nine is allowed', rows_text(4, signal=signal_lines(usr1=[30] * 8 + [5000])),
     ['--kind', 'rows', '--smp', '4'], ALL6, set())
case('tgkill on the wrong thread', rows_text(4, signal=signal_lines(tid='no')), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'})
case('a wrong SIGKILL status', rows_text(4, signal=signal_lines(kill_status='0xf')), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'})
case('N workers at 1.8 times one under KVM', rows_text(4, run=run_lines(4, ratio=1.8)), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-RUN'}, {'SMP-RUN'})
case('N workers at 1.8 times one under TCG: printed', rows_text(4, run=run_lines(4, ratio=1.8)),
     ['--kind', 'rows', '--smp', '4'], ALL6, set(), meta=TCG)
case('a processor gains no ring-3 tick', rows_text(4, run=run_lines(4, user=['+100', '+100', '+3', '+100'])),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-RUN'}, {'SMP-RUN'})
case('a wrong exit_group status', rows_text(4, exit=exit_lines(4, statuses=('0x700', '0x700', '0x800', '0x9'))),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-EXIT'}, {'SMP-EXIT'})
case('the exec rounds lose frames', rows_text(4, exit=exit_lines(4, after=199000)), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-EXIT'}, {'SMP-EXIT'})
case('a processor stopped', rows_text(4, exit=exit_lines(4, stopped='3')), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-EXIT'}, {'SMP-EXIT'})
# dev-final4's boot at 16 read MemFree 1368 kB short 50 ms after the last exec round. The exec parks the space it left
# while an ended sibling's processor still holds it in CR3 (kernel/sched's leave_space), and the kernel frees a parked
# space at its next reap (a fork, a clone, a wait), which the last round's wait4 may run before that processor has
# switched. So each round is read twice: when its wait4 returns, and once its threads are off every processor and a
# wait4 with no child to wait for has run the reap. The settled readings are judged; what each settle gave back is
# printed.
case('frames out at a round\'s wait4, given back once its threads were off every processor and a reap ran',
     rows_text(16, exit=exit_lines(16, back=(0, 0, 0, 0, 1368))), ['--kind', 'rows', '--smp', '16'], ALL6, set(),
     says=r'^PASS SMP-EXIT smp=16: MemFree before 200000 kB, after 200000 kB, each read once the round\'s threads were '
          r'off every processor and a reap had run \(settled in at most 3 ms\); given back by each round\'s settle '
          r'\[0, 0, 0, 0, 1368\] kB; the group\'s VmRSS before each exec \[1316, 1316, 1316, 1316, 1316\] kB')
case('frames short even once settled', rows_text(16, exit=exit_lines(16, after=198632)), ['--kind', 'rows', '--smp', '16'],
     ALL6 - {'SMP-EXIT'}, {'SMP-EXIT'},
     why=r'MemFree around the four exec rounds: frames-kb before 200000 after 198632 \(within 64 kB, each read once settled\)')
case('a round\'s thread still current on a processor 2 s after its wait4',
     rows_text(16, exit=exit_lines(16, left=(0, 0, 1, 0, 0))), ['--kind', 'rows', '--smp', '16'],
     ALL6 - {'SMP-EXIT'}, {'SMP-EXIT'}, why=r'exec round 2: 1 of its threads still current on a processor 2000 ms after its wait4')
case('no settled reading (a probe from before it)', rows_text(4, exit=exit_lines(4, settled=False)),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-EXIT'}, {'SMP-EXIT'},
     why=r'exec round 0: no settled MemFree reading \(`settled-kb`, `left`\)')
case('a wrong wait status', rows_text(4, wait=wait_lines(4, right=15)), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-WAIT'}, {'SMP-WAIT'})
case('children on one processor', rows_text(4, wait=wait_lines(4, cpus='0')), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-WAIT'}, {'SMP-WAIT'})
# SMP-WAIT counts the processors the children ran on from the kernel's ring-3 ticks, not from the sampler, which never
# sees a child on the processor it runs on itself (dev-final3's boot at 16: the sampler missed 0, its own, and 8, idle)
all16 = ','.join(str(i) for i in range(16))
case("the sampler misses its own processor and an idle one; the kernel's ticks count fifteen",
     rows_text(16, wait=wait_lines(16, cpus=','.join(str(i) for i in range(16) if i not in (0, 8)),
                                   ticks=['+0' if i == 8 else '+30' for i in range(16)])),
     ['--kind', 'rows', '--smp', '16'], ALL6, set(), says=r'^PASS SMP-WAIT .*missed \[8\]')
case("the kernel's ticks count fourteen though the sampler saw sixteen",
     rows_text(16, wait=wait_lines(16, cpus=all16, ticks=['+0' if i in (0, 8) else '+30' for i in range(16)])),
     ['--kind', 'rows', '--smp', '16'], ALL6 - {'SMP-WAIT'}, {'SMP-WAIT'}, why=r'ran on 14 processors')
case('a processor with one ring-3 tick did not run the children (the sampler or the parent may take a tick)',
     rows_text(4, wait=wait_lines(4, ticks=['+30', '+30', '+1', '+1'])), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-WAIT'}, {'SMP-WAIT'}, why=r'ran on 2 processors')
# what settles a processor the ticks find starved (dev-final3, df3-retake and rows16: 8, twice missed, once 2 ticks):
# whether share() sent it a RESCHED and it found nothing, or never sent it one; and where the sampler sat
case("SMP-WAIT prints each processor's RESCHEDs over the children's window, where the sampler sat and how often each idled",
     rows_text(16, wait=wait_lines(16, cpus=','.join(str(i) for i in range(16) if i not in (0, 8)),
                                   ticks=['+0' if i == 8 else '+30' for i in range(16)],
                                   resched=['+0' if i == 8 else '+3' for i in range(16)],
                                   sampler=(48, [0], [0] * 8 + [48] + [0] * 7))),
     ['--kind', 'rows', '--smp', '16'], ALL6, set(),
     says=r'^PASS SMP-WAIT .*missed \[8\].*RESCHEDs taken 0:\+3 .*8:\+0 .*the sampler sat on \[0\] in 48 samples.*idle in samples .*8:48')
case("no SMP-WAIT user-ticks line (a probe from before the kernel's counters)", rows_text(4, wait=wait_lines(4, ticks=None)),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-WAIT'}, {'SMP-WAIT'}, why=r'no SMP-WAIT user-ticks line')
case('a kernel panic mid-run', rows_text(4, extra='PANIC page fault vector 14 error 0x0 rip 0xffffffff80012345 rsp 0xffffd00000027f00 frame 0xffffd00000027e40 cr2 0x0\n'),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-RUN', 'SMP-EXIT'}, {'SMP-RUN', 'SMP-EXIT'})
t = rows_text(4)
case('the probe died after SMP-RUN', t[:t.index('SMP-TLB protect 0')] + 'user: smpprobe pid 1 killed: page fault vector 14\nhalt\n',
     ['--kind', 'rows', '--smp', '4'], {'SMP-ACTIVE'}, ALL6 - {'SMP-ACTIVE'})
case('a wrong online list', rows_text(4).replace('online 0-3', 'online 0-2'), ['--kind', 'rows', '--smp', '4'],
     ALL6 - {'SMP-ACTIVE'}, {'SMP-ACTIVE'})
case('sched_setaffinity refused', rows_text(4).replace('setaffinity-ret 0', 'setaffinity-ret -38'),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-ACTIVE'}, {'SMP-ACTIVE'})
case('status still says one processor', rows_text(4).replace('cpus-allowed f cpus-allowed-list 0-3', 'cpus-allowed 1 cpus-allowed-list 0'),
     ['--kind', 'rows', '--smp', '4'], ALL6 - {'SMP-ACTIVE'}, {'SMP-ACTIVE'})

# Timed bounds hold only where the boot's processors fit the take's host CPUs: 16 virtual processors on four host
# threads run the 16 workers four at a time whatever the kernel does, and a target's virtual processor may wait for one.
case('16 workers at 4x on 4 host CPUs under KVM: printed, not gated', rows_text(16, run=run_lines(16, ratio=4.0)),
     ['--kind', 'rows', '--smp', '16', '--host-cpus', '4'], ALL6, set())
case('16 workers at 4x on 20 host CPUs under KVM: red', rows_text(16, run=run_lines(16, ratio=4.0)),
     ['--kind', 'rows', '--smp', '16', '--host-cpus', '20'], ALL6 - {'SMP-RUN'}, {'SMP-RUN'})
# SMP-RUN's two checks that depend on the host running every virtual processor (each processor's ring-3 ticks at least
# half the phase's; workers seen on N-1 processors) hold only where the processors fit the host's CPUs, under KVM or TCG
# alike (the hosted job: 16 under TCG on four threads); at 2 and 4 on four they hold.
few = run_lines(16, user=['+20'] * 16, seen={1, 2, 3, 4})
case('16 under TCG on 4 host CPUs: ring-3 ticks under half, workers on four: printed, not gated', rows_text(16, run=few),
     ['--kind', 'rows', '--smp', '16', '--host-cpus', '4'], ALL6, set(), meta=TCG)
case('16 under KVM on 4 host CPUs: the same, printed', rows_text(16, run=few),
     ['--kind', 'rows', '--smp', '16', '--host-cpus', '4'], ALL6, set())
case('16 under TCG on 20 host CPUs: the same, red', rows_text(16, run=few),
     ['--kind', 'rows', '--smp', '16', '--host-cpus', '20'], ALL6 - {'SMP-RUN'}, {'SMP-RUN'}, meta=TCG,
     why=r'gained fewer than half')
case('4 under TCG on 4 host CPUs: a processor under half its ring-3 ticks, red',
     rows_text(4, run=run_lines(4, user=['+100', '+100', '+20', '+100'])), ['--kind', 'rows', '--smp', '4', '--host-cpus', '4'],
     ALL6 - {'SMP-RUN'}, {'SMP-RUN'}, meta=TCG, why=r'gained fewer than half')
case('signals over a tick at 16 on 4 host CPUs: printed, not gated', rows_text(16, signal=signal_lines(usr1=tick, tgk=tick)),
     ['--kind', 'rows', '--smp', '16', '--host-cpus', '4'], ALL6, set())
case('signals over a tick at 4 on 4 host CPUs: red', rows_text(4, signal=signal_lines(usr1=tick, tgk=tick)),
     ['--kind', 'rows', '--smp', '4', '--host-cpus', '4'], ALL6 - {'SMP-SIGNAL'}, {'SMP-SIGNAL'})

# --- the stress ----------------------------------------------------------------------------------
def stress_text(stage=2, extra='', lost=0, done=True, gains=None):
    n = 4
    p = proc(n, active=1 if stage == 1 else n, stage=stage)
    t = head('stress') + block('start', p)
    names = []
    for i in range(4):
        t += f'SMP-LOCK forkwait {i} rounds 5000 wrong 0\n'
        names.append('forkwait')
    for i in range(2):
        t += f'SMP-LOCK pipe {i} rounds 90000 wrong 0\n'
        names.append('pipe')
    for i in range(2):
        t += f'SMP-LOCK futex {i} rounds 80000 thread-rounds 80000 wrong 0\n'
        names.append('futex')
    t += 'SMP-LOCK churn ops 20000 reader-reads 900000 wrong 0\n'
    t += f'SMP-LOCK kill sent 30000 got {30000 - lost} lost {lost}\n'
    names += ['churn', 'kill']
    t += extra
    t += ''.join(f'SMP-LOCK component {nm} pid {10 + i} status {"0x100" if nm == "kill" and lost else "0x0"}\n'
                 for i, nm in enumerate(names))
    g = gains or (['-'] * 4 if stage == 1 else ['+1900'] * 4)
    t += 'SMP-LOCK user-ticks ' + ' '.join(f'{i}:{x}' for i, x in enumerate(g)) + '\n'
    t += block('stress', p)
    if done:
        t += 'SMP-LOCK done\n' + tail()
    return t


sa = ['--kind', 'stress', '--smp', '4', '--boot', '3']
case('stress green', stress_text(), sa, {'SMP-LOCK'}, set())
case('stress at stage 1: red at the gate', stress_text(stage=1), sa, set(), {'SMP-LOCK'})
# kernel/sched's duplicate-running check (`take_next`): a slot the queue hands back that a processor still runs;
# SMP-DUP carries that line verbatim in every kind (the W_CPU plant's name), and no other panic is it
DUP = 'PANIC sched: slot 12 running on two processors: state 1, cpu 0, taken from the queue by cpu 2\n'
case('the plant lock: a slot on two processors, the boot dies', stress_text(extra=DUP, done=False), sa, set(),
     {'SMP-LOCK', 'SMP-DUP'})
case('a slot on two processors in a rows boot', head('rows') + DUP, ['--kind', 'rows', '--smp', '4'], set(),
     ALL6 | {'SMP-DUP'})
case('a slot on two processors in a cap2 boot', head('cap') + DUP, ['--kind', 'cap2', '--smp', '4', '--cap', '2'], set(),
     {'SMP-CAP', 'SMP-DUP', 'SMP-DEAD'})
case('a slot on two processors at one processor', head('one') + DUP, ['--kind', 'one', '--smp', '1'], set(),
     {'SMP-ONE', 'SMP-DUP', 'SMP-REFUSE', 'KLOCK-WAIT-ZERO'})  # the boot dies before the probe's refusals and reads
case('a lost signal in the storm', stress_text(lost=1), sa, set(), {'SMP-LOCK'})
# the kernel lock's door (kernel/interrupts): a processor carrying the lock into ring 3 panics by name, and
# SMP-KLOCK carries that line; another panic (the slot on two processors, above) is not the lock's door
KLOCK = 'PANIC klock: entered from ring 3 holding it, cpu  0x0000000000000000\n'
case('the lock plant in a stress boot: red by the door\'s line', stress_text(extra=KLOCK, done=False), sa, set(),
     {'SMP-LOCK', 'SMP-KLOCK'})
case('the lock plant in a rows boot: the probe stops at its first entry', head('rows') + KLOCK,
     ['--kind', 'rows', '--smp', '4'], set(), ALL6 | {'SMP-KLOCK'})
case('the lock plant at one processor', head('one') + KLOCK, ['--kind', 'one', '--smp', '1'], set(),
     {'SMP-ONE', 'SMP-KLOCK', 'SMP-REFUSE', 'KLOCK-WAIT-ZERO'})  # the boot dies before the probe's refusals and reads
# contract §3.7 (c) as amended: the console kernel starts no heap, so the runtime can allocate nothing on any
# processor, locked or not; every /proc/pax-cpus says `heap-started 0` and an allocation panics by name
HEAP = 'PANIC heap: alloc before heap.start, asked 0x0000000000000010\n'
case('the heap not started, said in every /proc/pax-cpus', rows_text(4), ['--kind', 'rows', '--smp', '4'],
     ALL6 | {'SMP-NOHEAP'}, set())
case('stress: the heap not started', stress_text(), sa, {'SMP-LOCK', 'SMP-NOHEAP'}, set())
case('the plant apalloc in a stress boot: an application processor allocates before the lock',
     stress_text(extra=HEAP, done=False), sa, set(), {'SMP-LOCK', 'SMP-NOHEAP'}, why=r'PANIC heap: alloc before heap\.start')
case('the plant apalloc in a rows boot: the boot dies at an application processor\'s first entry', head('rows') + HEAP,
     ['--kind', 'rows', '--smp', '4'], set(), ALL6 | {'SMP-NOHEAP'}, why=r'SMP-NOHEAP .*PANIC heap: alloc before heap\.start')
case('a kernel whose heap was started', rows_text(4, heap=1), ['--kind', 'rows', '--smp', '4'], ALL6, {'SMP-NOHEAP'},
     why=r'SMP-NOHEAP .*heap-started 1')
case('a /proc/pax-cpus that does not say whether the heap was started', rows_text(4, heap=None),
     ['--kind', 'rows', '--smp', '4'], ALL6, {'SMP-NOHEAP'})
case('a processor out of the stress', stress_text(gains=['+1900', '+1900', '+0', '+1900']), sa, set(), {'SMP-LOCK'})
case('a program killed by a fault', stress_text(extra='user: smpprobe pid 17 killed: page fault vector 14 error 0x4 rip 0x401000 after 3 runs\n'),
     sa, set(), {'SMP-LOCK'})
case('a component hung past the deadline, ended by the probe',
     stress_text(extra='SMP-LOCK component futex pid 16 hung 30 s past the deadline: SIGKILL\n'), sa, set(), {'SMP-LOCK'})
case('SIGKILL and SIGTERM deaths are expected', stress_text(extra='user: smpprobe pid 17 killed: SIGKILL after 3 runs\n'),
     sa, {'SMP-LOCK'}, set())


# --- the ends ------------------------------------------------------------------------------------
def regs(k, rip, hlt=1, rfl=0x2):
    return f'CPU#{k}\nRAX=0000000000000000\nRIP={rip:016x} RFL={rfl:08x} [-------] CPL=0 II=0 A20=1 SMM=0 HLT={hlt}\n'


def end_text(how, stage=2, order='right', hup=False):
    n = 4
    p = proc(n, active=1 if stage == 1 else n, stage=stage)
    t = head('end') + block('start', p)
    t += f'SMP-END spinners 4 on cpus {"0" if stage == 1 else "0,1,2,3"}\nSMP-END asking reboot(2) {how}\n'
    stop = 'cpus: 3 application processors stopped for the end\n' if stage == 2 else ''
    the_end = 'PAX: the end: SIGTERM to 5 processes, 5 ended within 0 ms\n'
    if hup:  # the controlling process (pid 1) ends by SIGTERM and its terminal's hangup ends the spinners (rel2's lines)
        the_end = ('user: smpprobe pid 1 killed: SIGTERM after 27 runs\n'
                   + ''.join(f'user: smpprobe pid {p} killed: SIGHUP after 2 runs\n' for p in (4, 2, 3)) + the_end)
    line = f'user: smpprobe pid 1 reboot(2): the volumes written and marked clean; {"restarting" if how == "restart" else "halting"}\n'
    t += (stop + the_end if order == 'early' else the_end + stop) + line
    return t + ('halt\n' if how == 'halt' else '')


halted = regs(0, KTEXT, rfl=0x2) + ''.join(regs(k, KTEXT + 0x40, rfl=0x2) for k in range(1, 4))
idle_dump = regs(0, KTEXT, rfl=0x2) + ''.join(regs(k, SYMS['pax_ap_halt'][0] + 3, rfl=0x246) for k in range(1, 4))
case('end halt green', end_text('halt'), ['--kind', 'end-halt', '--smp', '4'], {'SMP-END'}, set(), dumps=[halted] * 3)
# the end's own SIGHUP: pid 1, the controlling process, ends first, and its terminal's hangup reaches the spinners in its
# foreground group before their SIGTERM (a lower signal number is taken first); a SIGHUP kill before the end asks is red
case('end halt: the spinners ended by the terminal\'s hangup', end_text('halt', hup=True), ['--kind', 'end-halt', '--smp', '4'],
     {'SMP-END'}, set(), dumps=[halted] * 3)
case('end halt: a program killed by SIGHUP before the end',
     end_text('halt').replace('SMP-END asking', 'user: smpprobe pid 7 killed: SIGHUP after 3 runs\nSMP-END asking'),
     ['--kind', 'end-halt', '--smp', '4'], set(), {'SMP-END'}, dumps=[halted] * 3, why=r'killed: SIGHUP')
# the STOP step's test kinds (a test build) and the shipped kernel given the test words
NOOFF = 'poweroff: not done (pax.nopoweroff, a test kernel)\n'
case('end-nooff green', end_text('halt') + NOOFF, ['--kind', 'end-nooff', '--smp', '4'], {'SMP-END-NOOFF'}, set(),
     dumps=[halted] * 3)
case('end-nooff: the power-off done after all', end_text('halt'), ['--kind', 'end-nooff', '--smp', '4'], set(),
     {'SMP-END-NOOFF'}, dumps=[halted] * 3)
case('end-nooff: processors ticking after the end', end_text('halt') + NOOFF, ['--kind', 'end-nooff', '--smp', '4'],
     set(), {'SMP-END-NOOFF'}, dumps=[idle_dump] * 3)
P1 = 'SMP-PANIC spinners 4\nPANIC testwords: a test panic, cpu  0x0000000000000001\n'
P2 = P1 + "PANIC cpu 2 (a second panic, cpu 1's first): testwords: a test panic, cpu  0x0000000000000002\n"
case('panic green', head('spin') + P1, ['--kind', 'panic', '--smp', '4'], {'SMP-PANIC-STOP'}, set(), dumps=[halted] * 3)
case('panic: a processor spinning on', head('spin') + P1, ['--kind', 'panic', '--smp', '4'], set(), {'SMP-PANIC-STOP'},
     dumps=[idle_dump] * 3)
case('panic: a late processor named', head('spin') + P1 + 'cpus: cpu 3 did not stop for the panic\n',
     ['--kind', 'panic', '--smp', '4'], set(), {'SMP-PANIC-STOP'}, dumps=[halted] * 3)
case('panic under TCG: printed, not gated', head('spin') + P1 + 'cpus: cpu 3 did not stop for the panic\n',
     ['--kind', 'panic', '--smp', '4'], {'SMP-PANIC-STOP'}, set(), meta=TCG, dumps=[halted] * 3)
case('panic2 green', head('spin') + P2, ['--kind', 'panic2', '--smp', '4'], {'SMP-PANIC-TWO'}, set(), dumps=[halted] * 3)
case('panic2: the two lines interleaved (a timed-out wait): read by their texts',
     head('spin') + 'SMP-PANIC spinners 4\nPANIC testwPANIC cpu 2 (a second panic, cpu 1\'s first): testwords: a test panic, '
     'cpu  0x2\nords: a test panic, cpu  0x0000000000000001\n', ['--kind', 'panic2', '--smp', '4'], set(), {'SMP-PANIC-TWO'},
     dumps=[halted] * 3)
case('panic2: the two lines interleaved, each text whole', head('spin') + 'SMP-PANIC spinners 4\nPANIC testwords: a test '
     "panic, cpu  0x1PANIC cpu 2 (a second panic, cpu 1's first): testwords: a test panic, cpu  0x2\n",
     ['--kind', 'panic2', '--smp', '4'], {'SMP-PANIC-TWO'}, set(), dumps=[halted] * 3)
case('panic2: the second panic printed in full (two owners)', head('spin') + P1 + P1.split('\n')[1] + '\n',
     ['--kind', 'panic2', '--smp', '4'], set(), {'SMP-PANIC-TWO'}, dumps=[halted] * 3)
# pax#594: the panic2 boot forced by `pax.panicslow` (CPU 1 busy, interrupts off, when op 3 comes) and the two targets'
# rendezvous; the race it closes (CPU 2's STOP takes CPU 1's unread op 3: one panic, CPU 1 late), the forcing missing,
# and a rendezvous whose bound passed (one panic alone: printed under TCG, red under KVM)
PSL = 'testwords: pax.panicslow=200 (a test kernel): cpu 1 busy that long, interrupts off, when op 3 comes\n'
PSF = 'testwords: panicslow: cpu 1 busy 200 ms, interrupts off; op 3 to cpus 1 and 2\n'
P2A = ['--kind', 'panic2', '--smp', '4']
P2T = P2.split('\n', 1)[1]  # the two panics' lines, without the spinners' line
ALONE = 'testwords: a test panic alone (the other target was not in within 1000 ms), cpu '
SPIN = 'SMP-PANIC spinners 4\n'
case('panic2 forced, the two met: green', head('spin') + PSL + SPIN + PSF + P2T, P2A, {'SMP-PANIC-TWO'}, set(),
     dumps=[halted] * 3)
case('panic2 forced, the race (no rendezvous): one panic, cpu 1 late',
     head('spin') + PSL + SPIN + PSF + 'PANIC testwords: a test panic, cpu  0x0000000000000002\n'
     'cpus: cpu 1 did not stop for the panic\n', P2A, set(), {'SMP-PANIC-TWO'}, dumps=[halted] * 3,
     why=r'1 first and 0 second test panics, want 1 and 1')
case('panic2: pax.panicslow given, not forced',
     head('spin') + PSL + SPIN + 'testwords: panicslow: not forced (cpu 1 not busy within 1000 ms)\n' + P2T, P2A,
     set(), {'SMP-PANIC-TWO'}, dumps=[halted] * 3, why=r'not forced')
case('panic2: pax.panicslow given, no panicslow line', head('spin') + PSL + P2, P2A, set(), {'SMP-PANIC-TWO'},
     dumps=[halted] * 3, why=r'no `testwords: panicslow` line')
case('panic2: the rendezvous timed out under TCG: printed, one panic alone',
     head('spin') + SPIN + 'PANIC ' + ALONE + ' 0x0000000000000002\n', P2A, {'SMP-PANIC-TWO'}, set(), meta=TCG,
     dumps=[halted] * 3, says=r'the rendezvous timed out, one test panic alone')
case('panic2: timed out under TCG, the other in later and second',
     head('spin') + SPIN + 'PANIC ' + ALONE + ' 0x0000000000000002\n'
     "PANIC cpu 1 (a second panic, cpu 2's first): testwords: a test panic, cpu  0x0000000000000001\n", P2A,
     {'SMP-PANIC-TWO'}, set(), meta=TCG, dumps=[halted] * 3)
case('panic2: the rendezvous timed out under KVM: red',
     head('spin') + SPIN + 'PANIC ' + ALONE + ' 0x0000000000000002\n', P2A, set(), {'SMP-PANIC-TWO'},
     dumps=[halted] * 3, why=r'the rendezvous timed out under KVM')
case('panic2: two alone under TCG (cannot be: the second in sees both): red',
     head('spin') + SPIN + 'PANIC ' + ALONE + ' 0x0000000000000002\n'
     "PANIC cpu 1 (a second panic, cpu 2's first): " + ALONE + ' 0x0000000000000001\n', P2A, set(), {'SMP-PANIC-TWO'},
     meta=TCG, dumps=[halted] * 3, why=r'want one owner and one alone')
# amendment 15 (MEM-PANIC-STOP, the panicbusy kind): A (cpu 1) busy under the kernel lock, B (cpu 2) waiting on it off
# the lock, op 3 to C (cpu 3); the head's shape, then each break: stopdeaf's (B late; B's second panic), the forcing's
PBL = ('testwords: panicbusy: cpu 1 busy under the kernel lock, interrupts off; a request waits on it from cpu 2; op 3 '
       'to cpu 3\n')
PBP = 'PANIC testwords: a test panic, cpu  0x0000000000000003\n'
PBA = ['--kind', 'panicbusy', '--smp', '4']
case('panicbusy green', head('panicbusy') + PBL + PBP + 'panic: halt\n', PBA, {'MEM-PANIC-STOP'}, set(),
     dumps=[halted] * 3, says=r'cpu 2 stopped, no second panic')
case('panicbusy: the busy processor late, printed (it answers when its call ends)',
     head('panicbusy') + PBL + PBP + 'cpus: cpu 1 did not stop for the panic\npanic: halt\n', PBA, {'MEM-PANIC-STOP'},
     set(), dumps=[halted] * 3, says=r'the busy cpu 1 late')
case("panicbusy: the requester did not stop (stopdeaf's shape: its wait answers no STOP)",
     head('panicbusy') + PBL + PBP + 'cpus: cpu 2 did not stop for the panic\npanic: halt\n', PBA, set(),
     {'MEM-PANIC-STOP'}, dumps=[halted] * 3, why=r'the requester, cpu 2, did not stop for the panic')
case("panicbusy: the requester under TCG did not stop: red there too (no timing in it)",
     head('panicbusy') + PBL + PBP + 'cpus: cpu 2 did not stop for the panic\npanic: halt\n', PBA, set(),
     {'MEM-PANIC-STOP'}, meta=TCG, dumps=[halted] * 3, why=r'the requester, cpu 2')
case("panicbusy: the requester's second panic (a STOPPED target not counted as answered)",
     head('panicbusy') + PBL + PBP + 'panic: halt\n' + "PANIC cpu 2 (a second panic, cpu 3's first): cpus: a processor "
     'did not answer a shootdown in 1 s, cpu  0x0000000000000001\n', PBA, set(), {'MEM-PANIC-STOP'}, dumps=[halted] * 3,
     why=r'a second panic')
case('panicbusy: not forced (no request waited on the busy processor)',
     head('panicbusy') + 'testwords: panicbusy: cpu 1 busy under the kernel lock, interrupts off; no request waits on '
     'it: no op sent\nSMP-MEM panicbusy: the busy round came back: no panic\n', PBA, set(), {'MEM-PANIC-STOP'},
     why=r'not forced')
case('panicbusy: no panicbusy line (the word not given)',
     head('panicbusy') + 'SMP-MEM panicbusy: the busy round came back: no panic\n', PBA, set(), {'MEM-PANIC-STOP'},
     why=r'no `testwords: panicbusy` line')
case('panicbusy: two test panics', head('panicbusy') + PBL + PBP + PBP + 'panic: halt\n', PBA, set(), {'MEM-PANIC-STOP'},
     dumps=[halted] * 3, why=r'2 test panics')
case('panicbusy: no `panic: halt`', head('panicbusy') + PBL + PBP, PBA, set(), {'MEM-PANIC-STOP'}, dumps=[halted] * 3,
     why=r'no `panic: halt`')
case('panicbusy: another processor late', head('panicbusy') + PBL + PBP + 'cpus: cpu 0 did not stop for the panic\n'
     'panic: halt\n', PBA, set(), {'MEM-PANIC-STOP'}, dumps=[halted] * 3, why=r'late for the panic\'s stop: \[0\]')
case('panicbusy under TCG: another processor late, printed', head('panicbusy') + PBL + PBP +
     'cpus: cpu 0 did not stop for the panic\npanic: halt\n', PBA, {'MEM-PANIC-STOP'}, set(), meta=TCG, dumps=[halted] * 3)
case('panicbusy: a processor running on in the last dump', head('panicbusy') + PBL + PBP + 'panic: halt\n', PBA, set(),
     {'MEM-PANIC-STOP'}, dumps=[idle_dump] * 3, why=r'not every processor halted')
# pax#767: pickdeaf, one mmap whose placement search must answer a shootdown (the probe's size, the test word, the line)
PDS = 'testwords: pax.smpdebug (a test kernel): lock-ranks checked\n'
PDW = 'testwords: pax.pickshoot=50 (a test kernel): one kernel-half shootdown from an application processor\'s tick under the kernel lock into another\'s mmap off the lock, timed\n'
PDB = 'SMP-PICKDEAF begin size 1099511627776\n'
def pd_text(n, shot='testwords: pickshoot: cpu 0 sys:9 off the lock, mm held, seen 50 ms; answered after 120000 cycles\n',
            call='SMP-PICKDEAF size 1099511627776 mmap-us 12000000 ret -12\n', word=PDW, extra='', begin=PDB, at='in'):
    # at: where the forcing word's timing line falls against the probe's start line and its end line: 'in' (between: the
    # call the row judges), 'before' (an earlier mmap's search was shot), 'after' (the line after the call returned)
    mid = {'in': begin + shot + call, 'before': shot + begin + call, 'after': begin + call + shot}[at]
    return head('pickdeaf') + PDS + block('start', proc(n)) + active_line(n) + word + mid + extra + 'SMP-END asking reboot(2) halt\nhalt\n'
PDA = ['--kind', 'pickdeaf', '--smp', '4', '--lockled']
PDK, PDT = 'MEM-PICK-ANSWER', 'MEM-PICK-ANSWER-TCG'
# pax#830: a KVM boot's pickdeaf answer is read only with the guest's RAM preallocated (`-mem-prealloc` on qemu-run's
# `cmd:` line): otherwise the shot lands in the map loop's first touch of guest memory, which the host serves, and the
# cycle count times the host. Every KVM pickdeaf case below carries that meta unless it names its own.
PDPRE = KVM + 'cmd: qemu-system-x86_64 -machine q35 -accel kvm -smp 4 -m 512 -mem-prealloc\n'
PDNOPRE = KVM + 'cmd: qemu-system-x86_64 -machine q35 -accel kvm -smp 4 -m 512\n'
def pcase(*args, **kw):
    kw.setdefault('meta', PDPRE)
    case(*args, **kw)
pcase('pickdeaf green under KVM', pd_text(4), PDA, {PDK, 'LOCK-RANK-CLEAN'}, set(), says=r'cpu 0 answered after 120000 cycles')
pcase('pickdeaf green under TCG: the TCG row judged, the KVM row not asked', pd_text(4, call='SMP-PICKDEAF size 1073741824 mmap-us 9000000 ret -12\n',
     shot='testwords: pickshoot: cpu 0 sys:9 off the lock, mm held, seen 50 ms; answered after 150000000 cycles\n'), PDA,
     {PDT, 'LOCK-RANK-CLEAN'}, set(), meta=TCG)
pcase('pickdeaf: 1.5e8 cycles is red under KVM (bound 1e7)', pd_text(4, shot='testwords: pickshoot: cpu 0 sys:9 off the lock, mm held, seen 50 ms; answered after 150000000 cycles\n'),
     PDA, {'LOCK-RANK-CLEAN'}, {PDK}, why=r'waited 150000000 cycles')
pcase('pickdeaf: 3e8 cycles is red under TCG (bound 2e8)', pd_text(4, shot='testwords: pickshoot: cpu 0 sys:9 off the lock, mm held, seen 50 ms; answered after 300000000 cycles\n'),
     PDA, {'LOCK-RANK-CLEAN'}, {PDT}, meta=TCG, why=r'waited 300000000 cycles')
PDP = ('tlb: SHOOT-BOUND racy-read target=0 requester=2 waited=4000000838 klock=2 words=shoot:2 | cpu=0 key=sys:9 open=0 mm_held=1 holds=mm spin=- | cpu=2 key=sys:9 open=1 mm_held=0 holds=shoot spin=-\n'
       'PANIC cpus: a processor did not answer a shootdown in 1 s, cpu  0x0000000000000000\npanic: halt\n')
pcase('pickdeaf: the panic (the red before the fix) names the row, KVM', head('pickdeaf') + PDS + block('start', proc(4)) + active_line(4) + PDW + PDP,
     PDA, {'LOCK-RANK-CLEAN'}, {PDK}, why=r'the kernel said: .*SHOOT-BOUND|the kernel said: PANIC')
pcase('pickdeaf: the panic names the row, TCG', head('pickdeaf') + PDS + block('start', proc(4)) + active_line(4) + PDW + PDP,
     PDA, {'LOCK-RANK-CLEAN'}, {PDT}, meta=TCG, why=r'no `testwords: pickshoot:` line')
pcase('pickdeaf: no test word (unforced)', pd_text(4, word=''), PDA, {'LOCK-RANK-CLEAN'}, {PDK}, why=r'unforced')
pcase('pickdeaf: two shootdown lines', pd_text(4, extra='testwords: pickshoot: cpu 0 sys:9 off the lock, mm held, seen 50 ms; answered after 1 cycles\n', shot='testwords: pickshoot: cpu 0 sys:9 off the lock, mm held, seen 50 ms; answered after 1 cycles\n'),
     PDA, {'LOCK-RANK-CLEAN'}, {PDK}, why=r'2 pickshoot lines')
pcase('pickdeaf: the call returned a pointer, not -ENOMEM', pd_text(4, call='SMP-PICKDEAF size 1099511627776 mmap-us 1 ret 140737488347136\n'),
     PDA, {'LOCK-RANK-CLEAN'}, {PDK}, why=r'want -12')
pcase('pickdeaf: the call never came back', pd_text(4, call=''), PDA, {'LOCK-RANK-CLEAN'}, {PDK}, why=r'no `SMP-PICKDEAF` line')
# a misfire: the forcing word fired in an earlier mmap of the target (its search had finished, the map loop answered within
# milliseconds), so a small cycle count says nothing of the placement walk. Not a reading: neither the pass nor the fix's red.
PDM = 'testwords: pickshoot: cpu 0 sys:9 off the lock, mm held, seen 50 ms; answered after 3000000 cycles\n'
pcase('pickdeaf misfire: the shot before the probe\'s start line is no reading, not green (KVM)', pd_text(4, shot=PDM, at='before'), PDA,
     {'LOCK-RANK-CLEAN'}, set(), noread={PDK}, why=None)
pcase('pickdeaf misfire: the shot after the call\'s line is no reading, not green (KVM)', pd_text(4, shot=PDM, at='after'), PDA,
     {'LOCK-RANK-CLEAN'}, set(), noread={PDK})
pcase('pickdeaf misfire: the shot before the start line is no reading, not green (TCG)', pd_text(4, shot=PDM, at='before'), PDA,
     {'LOCK-RANK-CLEAN'}, set(), meta=TCG, noread={PDT})
pcase('pickdeaf misfire: a late answer outside the call is no reading, not the fix\'s red', pd_text(4, shot=PDM.replace('3000000', '300000000'), at='before'),
     PDA, {'LOCK-RANK-CLEAN'}, set(), noread={PDK})
pcase('pickdeaf: no start line from the probe is no reading', pd_text(4, begin=''), PDA, {'LOCK-RANK-CLEAN'}, set(), noread={PDK})
pcase('pickdeaf under KVM without preallocated guest RAM: red, the host first touch is timed', pd_text(4), PDA,
      {'LOCK-RANK-CLEAN'}, {PDK}, meta=PDNOPRE, why=r'guest RAM not preallocated')
pcase('pickdeaf under KVM with no cmd line in the meta: red, preallocation unproven', pd_text(4), PDA,
      {'LOCK-RANK-CLEAN'}, {PDK}, meta=KVM, why=r'guest RAM not preallocated')
# pax#767, part 2: the placement search's work in loop turns (placework, pickwork) and the old walk's oracle (picksame)
PWW = 'testwords: pax.pickwork/pax.picksame (a test kernel): the placement search counted in loop turns\n'
PW_K = [4096, 1 << 20, 1 << 30, 64 << 30]
PW_T = [4096, 1 << 20, 64 << 20, 1 << 30]
def pw_text(kind, rungs, turns=lambda n: 700, word=PWW, begin=True, results=True, only=None, pick_ret=None, fixed_ret=None):
    name = 'PLACE' if kind == 'placework' else 'PICK'
    out = ''
    for n in rungs:
        t = turns(n)
        if kind == 'placework':
            out += f'testwords: pickwork kind pick n 4096 ret 140737488277504 candidates 1 turns 300 cycles 9000\n'
            out += f'testwords: pickwork kind place n {n} ret 100000 candidates 0 turns {t} cycles 40000\n' * 2
            if results:
                r = fixed_ret if fixed_ret is not None else 100000
                out += f'SMP-PLACEWORK size {n} at 100000 noreplace {r} fixed {r}\n'
        else:
            out += f'testwords: pickwork kind pick n {n} ret 140737488277504 candidates 1 turns {t} cycles 40000\n'
            if results:
                r = pick_ret if pick_ret is not None else 140737488277504
                out += f'SMP-PICKWORK size {n} ret {r}\n'
    b = f'SMP-{name}WORK begin\n' if begin else ''
    return head(kind) + PDS + block('start', proc(4)) + active_line(4) + word + b + out + f'SMP-{name}WORK end\n' + 'SMP-END asking reboot(2) halt\nhalt\n'
for kd, nm in (('placework', 'PLACE'), ('pickwork', 'PICK')):
    ar = ['--kind', kd, '--smp', '4', '--lockled']
    rk, rt = f'MEM-{nm}-WORK', f'MEM-{nm}-WORK-TCG'
    if kd == 'placework':
        case('placework green under KVM', pw_text(kd, PW_K), ar, {rk, 'LOCK-RANK-CLEAN'}, set(), says=r'size 68719476736 ret 100000 candidates 0 turns 700')
        case('placework green under TCG: the TCG row judged', pw_text(kd, PW_T), ar, {rt, 'LOCK-RANK-CLEAN'}, set(), meta=TCG)
        case('placework: 66,048 turns at 1 MiB is red (the page loop)', pw_text(kd, PW_K, turns=lambda n: 700 if n == 4096 else 258 * (n // 4096)), ar,
             {'LOCK-RANK-CLEAN'}, {rk}, why=r'size 1048576: 66048 turns, more than 4096')
        case('placework: the 4 KiB rung alone at 4,000 turns is green', pw_text(kd, PW_K, turns=lambda n: 4000), ar, {rk, 'LOCK-RANK-CLEAN'}, set())
        case('placework: 4,097 turns is red', pw_text(kd, PW_K, turns=lambda n: 4097), ar, {'LOCK-RANK-CLEAN'}, {rk}, why=r'4097 turns')
        case('placework: the fixed call refused is red', pw_text(kd, PW_K, fixed_ret=-17), ar, {'LOCK-RANK-CLEAN'}, {rk}, why=r'did not both return the range')
        case('placework: a rung missing a place line is red', pw_text(kd, PW_K[:3]), ar, {'LOCK-RANK-CLEAN'}, {rk}, why=r'probe result lines, want 4')
        case('placework misfire: no counter line in the window is no reading', pw_text(kd, []) , ar, {'LOCK-RANK-CLEAN'}, set(), noread={rk})
        case('placework misfire: no begin line is no reading', pw_text(kd, PW_K, begin=False), ar, {'LOCK-RANK-CLEAN'}, set(), noread={rk})
    else:
        case('pickwork green under KVM', pw_text(kd, PW_K), ar, {rk, 'LOCK-RANK-CLEAN'}, set(),
             says=r'size 68719476736 ret 140737488277504 candidates 1 turns 700')
        case('pickwork green under TCG', pw_text(kd, PW_T), ar, {rt, 'LOCK-RANK-CLEAN'}, set(), meta=TCG)
        case('pickwork old page walk red under KVM', pw_text(kd, PW_K, turns=lambda n: 257 * (n // 4096)), ar,
             {'LOCK-RANK-CLEAN'}, {rk}, why=r'size 68719476736: 4311744512 turns')
        case('pickwork old page walk red under TCG', pw_text(kd, PW_T, turns=lambda n: 257 * (n // 4096)), ar,
             {'LOCK-RANK-CLEAN'}, {rt}, meta=TCG, why=r'size 1073741824: 67371008 turns')
        case('pickwork: top-to-bottom ratio alone is red', pw_text(kd, PW_K, turns=lambda n: 1401 if n == PW_K[-1] else 700), ar,
             {'LOCK-RANK-CLEAN'}, {rk}, why=r'exceeds twice 4 KiB')
        case('pickwork: two candidates are red', pw_text(kd, PW_K).replace('candidates 1', 'candidates 2', 1), ar,
             {'LOCK-RANK-CLEAN'}, {rk}, why=r'2 candidates')
        case('pickwork: a failed map is red', pw_text(kd, PW_K, pick_ret=-12), ar, {'LOCK-RANK-CLEAN'}, {rk}, why=r'the map failed')
        case('pickwork: the probe and counter disagree', pw_text(kd, PW_K, pick_ret=8192), ar, {'LOCK-RANK-CLEAN'}, {rk},
             why=r'returned different addresses')
        case('pickwork misfire: no counter line is no reading', pw_text(kd, []), ar, {'LOCK-RANK-CLEAN'}, set(), noread={rk})

PCA = ['--kind', 'pickclash', '--smp', '4', '--lockled']
PCR = 'MEM-PICK-CLASH'

def pc_text(size=1 << 30, turns=6000, installed=8, candidates=9, delta=0, counter=True):
    cursor = 0x7f0000000000 - 4096
    ret = cursor - 8 * (size // 2 + 4096) - size + delta
    start = head('pickclash') + PDS + block('start', proc(4)) + active_line(4) + PWW
    start += f'SMP-PICKCLASH begin size {size} cursor {cursor} installed {installed}\n'
    if counter:
        start += f'testwords: pickwork kind pick n {size} ret {ret} candidates {candidates} turns {turns} cycles 79000\n'
    return start + f'SMP-PICKCLASH end ret {ret}\nSMP-END asking reboot(2) halt\nhalt\n'

case('pickclash green under KVM at the work bound', pc_text(turns=36864), PCA, {PCR, 'LOCK-RANK-CLEAN'}, set(),
     says=r'candidates 9 turns 36864')
case('pickclash green under TCG', pc_text(size=1 << 26), PCA, {PCR, 'LOCK-RANK-CLEAN'}, set(), meta=TCG)
case('pickclash old work red', pc_text(turns=500_000_000), PCA, {'LOCK-RANK-CLEAN'}, {PCR}, why=r'500000000 turns')
case('pickclash: wrong address red even if the counter agrees', pc_text(delta=-4096), PCA, {'LOCK-RANK-CLEAN'}, {PCR}, why=r'counter .* probe .* want')
case('pickclash: missing obstacle red', pc_text(installed=7), PCA, {'LOCK-RANK-CLEAN'}, {PCR}, why=r'not the eight-obstacle fixture')
case('pickclash: too few candidates red', pc_text(candidates=8), PCA, {'LOCK-RANK-CLEAN'}, {PCR}, why=r'8 candidates')
case('pickclash: missing counter is no reading', pc_text(counter=False), PCA, {'LOCK-RANK-CLEAN'}, set(), noread={PCR})
def ps_text(seeds=(1, 2, 3), per=1300, miss=0, word=PWW, begin=True, mism='', lazy=True):
    out, calls = '', 20
    for sd in seeds:
        if begin:
            out += f'SMP-PICKFUZZ seed {sd} begin steps 2000\n'
        if lazy:
            out += f'SMP-PICKFUZZ seed {sd} lazy at 262144 installed 262144 picked 258048\n'
        for k in range(per // 64):
            calls += 64
            out += f'testwords: picksame calls {calls} mismatches {miss}\n'
        out += mism + f'SMP-PICKFUZZ seed {sd} end\n'
    return head('picksame') + PDS + block('start', proc(4)) + active_line(4) + word + out + 'SMP-END asking reboot(2) halt\nhalt\n'
PSA = ['--kind', 'picksame', '--smp', '4', '--lockled']
case('picksame green under KVM', ps_text(), PSA, {'MEM-PICK-SAME', 'LOCK-RANK-CLEAN'}, set(), says=r'seed 1: 1300 calls compared')
case('picksame green under TCG', ps_text(), PSA, {'MEM-PICK-SAME-TCG', 'LOCK-RANK-CLEAN'}, set(), meta=TCG)
case('picksame: a mismatch is red', ps_text(miss=1, mism='testwords: picksame MISMATCH kind place expected 100 got 200\n'), PSA, {'LOCK-RANK-CLEAN'}, {'MEM-PICK-SAME'}, why=r'mismatches, the first')
case('picksame: missing lazy witness is red', ps_text(lazy=False), PSA, {'LOCK-RANK-CLEAN'}, {'MEM-PICK-SAME'}, why=r'no unique lazy reservation witness')
case('picksame: under 1,000 calls a seed is red', ps_text(per=640), PSA, {'LOCK-RANK-CLEAN'}, {'MEM-PICK-SAME'}, why=r'seed 1: 660 calls compared, want at least 1000')
case('picksame: a seed missing is red', ps_text(seeds=(1, 2)), PSA, {'LOCK-RANK-CLEAN'}, {'MEM-PICK-SAME'}, why=r'seed 3: no begin and end lines')
case('picksame misfire: no oracle line is no reading', head('picksame') + PDS + block('start', proc(4)) + active_line(4) + PWW + 'SMP-PICKFUZZ seed 1 begin steps 2000\nSMP-PICKFUZZ seed 1 end\nSMP-END asking reboot(2) halt\nhalt\n', PSA, {'LOCK-RANK-CLEAN'}, set(), noread={'MEM-PICK-SAME'})
# The resident count's check (MEM-RSS-CHECK, the rsscheck kind): the test kernel compares each read of a space's count
# with its page walk, and each free with the leaves it found; each probe step followed by the running counts
RSSW = 'testwords: pax.rsscheck (a test kernel): every resident count read is compared with the page walk\n'
RSS_STEPS = ['eager', 'lazy', 'brk', 'fixed', 'madvise', 'stack', 'mremap', 'prot', 'file', 'truncate', 'vfork-exec',
             'exec', 'shared', 'fork', 'settid', 'threads', 'procfs']


def rss_text(per=70, frees=6, miss=0, steps=RSS_STEPS, bad=None, flat=None, stop=None, word=True, done=True):
    out, n = 'SMP-RSS start pid 1\ntestwords: rsscheck comparisons 0 frees 0 mismatches 0\n', 0
    for i, st in enumerate(steps):
        if stop == st:
            out += ('PANIC testwords: rsscheck MISMATCH at a read: the count kept against the page walk, '
                    'count<<32|walk 0x0000004d0000004c\n')
            return head('rsscheck') + PDS + (RSSW if word else '') + block('start', proc(4)) + out
        out += f'SMP-RSS step {st} ' + ('bad munmap' if st == bad else 'ok') + '\n'
        n += 0 if st == flat else per
        out += f'testwords: rsscheck comparisons {n} frees {frees if i == len(steps) - 1 else min(i, frees)} mismatches {miss}\n'
    end = 'SMP-RSS done\n' + tail() if done else ''
    return head('rsscheck') + PDS + (RSSW if word else '') + block('start', proc(4)) + out + end
# pax#1109 (STACK-GIVE, the stackgive kind)
SGA = ['--kind', 'stackgive', '--smp', '4', '--lockled']
SGP = {'STACK-GIVE', 'LOCK-RANK-CLEAN'}
SGN = ['block', 'tick', 'exit', 'die', 'end']


def sg_text(stray={}, busy={}, own=2, done={}, cut='', at='', tail='', word=True):
    """A boot: `stray` and `busy` by shape (0 and 38 by default), `cut` a shape that ends the boot with `at`."""
    out = head('stackgive') + (PDS if word else '') + block('start', proc(4))
    for s in SGN:
        out += f'STACK-GIVE shape {s} begins\n'
        k = stray.get(s, 0)
        out += ''.join(f"testwords: stackgive: give {i + 1} of the kernel lock on another thread's stack, cpu {i % 4}\n" for i in range(min(k, 3)))
        if s == cut:
            return out + at
        b = busy.get(s, 0 if k else 38)
        if word:
            out += (f'testwords: stackgive own 0x{own:016x} stray 0x{k:016x} switched-in 0x{44:016x} exposed 0x{39:016x} '
                    f'takes 0x{50:016x} busy 0x{b:016x} cycles 0x{b * 9000:016x} longest 0x{9999:016x}\n')
        out += f'STACK-GIVE shape {s} rounds 40 done {done.get(s, 40)}\n'
    return out + 'STACK-GIVE done\n' + tail + block('end', proc(4)) + 'SMP-PROBE done\nhalt\n'


SGR = SGP - {'STACK-GIVE'}
SGALL = {s: 39 for s in SGN}
SGUARD = "PANIC klock: given back on another thread's stack, cpu  0x0000000000000003\npanic: halt\n"
case('stackgive green', sg_text(), SGA, SGP, set(), says=r"block: 0 gives on another thread's stack; 38 forced cases")
case('stackgive green under TCG', sg_text(), SGA, SGP, set(), meta=TCG)
case('stackgive: gives on another stack in every shape: red by their number', sg_text(stray=SGALL), SGA, SGR, {'STACK-GIVE'},
     why=r"195 gives of the kernel lock on another thread's stack, 0 wanted; block: 39 gives")
case('stackgive: one such give in one shape is red', sg_text(stray={'die': 1}, busy={'die': 38}), SGA, SGR, {'STACK-GIVE'},
     why=r'1 gives of the kernel lock .*; die: 1 gives')
case('stackgive: a boot that dies of one still has its number', sg_text(stray={'tick': 9}, cut='tick',
     at='PANIC page fault vector 14 error 0x10 rip 0x2 rsp 0x1 frame 0x1 cr2 0x2\n'), SGA, SGR, {'STACK-GIVE'},
     why=r'3 gives of the kernel lock .*the kernel said: .*PANIC page fault.*tick: cut short, at least 3 gives')
case("stackgive: the shipped guard's panic is red, not a boot that never ran", sg_text(stray={'block': 1}, cut='block', at=SGUARD),
     SGA, SGR, {'STACK-GIVE', 'SMP-KLOCK'}, why=r"1 gives .*the kernel stopped itself at such a give: .*klock: given back on another thread's stack, cpu  0x0+3")
case("stackgive: the guard's panic with no count before it is red", sg_text(cut='block', at=SGUARD), SGA, SGR, {'STACK-GIVE', 'SMP-KLOCK'},
     why=r'the kernel stopped itself at such a give')
case('stackgive: a shape that forced too little is red, no give or not', sg_text(busy={'exit': 19}), SGA, SGR, {'STACK-GIVE'},
     why=r'exit: NOT-FORCED: 19 forced cases, at least 20 wanted')
case('stackgive: a look that saw no give at all is red', sg_text(own=0), SGA, SGR, {'STACK-GIVE'}, why=r'the look proved nothing')
case('stackgive: a round whose signal did nothing is red', sg_text(done={'end': 39}), SGA, SGR, {'STACK-GIVE'}, why=r'end: 39 of 40 rounds did their work')
case('stackgive: a boot that went quiet is red', sg_text(cut='exit'), SGA, SGR, {'STACK-GIVE'}, why=r'exit: cut short.*die: never began.*no `STACK-GIVE done`')
case('stackgive on a kernel that is no test kernel is no reading', sg_text(word=False), SGA, set(), {'LOCK-RANK-CLEAN'}, noread={'STACK-GIVE'})
# pax#1112 (WAIT-NOTICE, the exitnotice kind)
NTA = ['--kind', 'exitnotice', '--smp', '4', '--lockled']
NXR = {'waitid': 'WAITID-NOTICE', 'proc': 'TRACE-NOTICE-PROC', 'thread': 'TRACE-NOTICE-THREAD', 'block': 'TRACE-NOTICE-BLOCK', 'heir': 'NOTICE-HEIR'}
NXS = set(NXR.values()) | {'NOTICE-PROMPT'}
NTP = {'WAIT-NOTICE', 'LOCK-RANK-CLEAN'} | NXS
NTR = NTP - {'WAIT-NOTICE'}


def nx_text(row='', kinds=('two',), forced=25, done=True, word=True, **bad):
    """The `EXIT-TOLD` rounds, all right but `row`'s, whose rounds of `kinds` have the fields `bad` otherwise."""
    out = ''
    for i, name in enumerate(NXR):
        for k, n in (('one', 3), ('two', 25)):
            for r in range(n):
                pid = 1000 + 100 * i + r + (50 if k == 'two' else 0)
                d = dict(setup=0, signals=2 if name == 'heir' else 0 if name == 'block' else 1, asks=2 if name == 'heir' else 0 if name == 'block' else 1,
                         answer=pid + 9000 * (name == 'thread'), status='0x500', collected='yes', pasks=1, panswer=pid, pstatus='0x500', cpu=1)
                if name == row and k in kinds:
                    d.update(bad)
                if name not in ('proc', 'block'):
                    d.update(pasks=0, panswer=0, pstatus='0x0')
                out += (f'EXIT-TOLD {name} {k} {r} child {pid} asked-for {pid + 9000 * (name == "thread")} setup {d["setup"]} signals {d["signals"]} asks {d["asks"]} '
                        f'answer {d["answer"]} status {d["status"]} collected {d["collected"]} after-ms 201 parent-asks {d["pasks"]} parent-answer {d["panswer"]} '
                        f'parent-status {d["pstatus"]} cpu {d["cpu"]}\n')
                if k == 'two' and word and (r < forced or name != row):
                    out += f'testwords: a slow leave, cpu 1, slot 9, tgid {pid}\n'
    return out + ('EXIT-TOLD done\n' if done else '')


def np_text(shapes=(), forced=15, done=True, word=True, skipped=(900, 19), **bad):
    """The `EXIT-PROMPT` rounds, all right but those of `shapes`, which have the fields `bad` otherwise and `forced` held."""
    out = ''
    for i, shape in enumerate(('calls', 'spins')):
        for r in range(15):
            pid, mine = 3000 + 100 * i + r, shape in shapes
            d = dict(told='yes', answer=pid, status='0x500', signals=1, skipped=skipped[i])
            if mine:
                d.update(bad)
            out += (f'EXIT-PROMPT {shape} {r} child {pid} told {d["told"]} answer {d["answer"]} status {d["status"]} signals {d["signals"]} '
                    f'skipped {d["skipped"]} after-ms 201 cpu 1\n')
            if word and (r < forced or not mine):
                out += f'testwords: a slow leave, cpu 1, slot 9, tgid {pid}\n'
    return out + ('EXIT-PROMPT done\n' if done else '')


def nt_text(early=(), early_one=(), forced=30, word=True, cut=None, more=None, untold=(), untold_one=(), silent=(), silent_one=(), prompt=None, **bad):
    """A boot; `early` the two-thread rounds answered 0 at the signal, `forced` how many had a thread held, `untold` the
    rounds whose wait ran out before the child had ended, `silent` those whose wait ran out with the child there to collect
    and no signal, sent only once the parent asked, `bad` a field of round two 7 written otherwise."""
    out = (('testwords: pax.slowleave=200 (a test kernel): a thread ended in place held 20 ticks on its application '
            'processor before it is switched off\n') if word else '') + head('exitnotice') + PDS + block('start', proc(4))
    for k, n in (('one', 5), ('two', 30)):
        for r in range(n):
            if cut == (k, r):
                return out
            pid = 100 + r + (50 if k == 'two' else 0)
            e = r in (early if k == 'two' else early_one)
            d = dict(told='yes', answer=0 if e else pid, status='0x500', signals=1)
            if r in (untold if k == 'two' else untold_one):
                d.update(told='no', answer=0)
            if r in (silent if k == 'two' else silent_one):
                d.update(told='no')
            if k == 'two' and r == 7:
                d.update(bad)
            out += (f'WAIT-NOTICE {k} {r} child {pid} told {d["told"]} answer {d["answer"]} status {d["status"]} collected yes late-ms '
                    f'{200 if e else 0} signals {d["signals"]} cpu {1 if k == "two" else -1}\n')
            if k == 'two' and r < forced and word:
                out += f'testwords: a slow leave, cpu 1, slot 9, tgid {pid}\n'
    return out + 'WAIT-NOTICE done\n' + (nx_text(word=word) if more is None else more) + (np_text(word=word) if prompt is None else prompt) + block('end', proc(4)) + 'SMP-PROBE done\nhalt\n'


case('exitnotice green', nt_text(), NTA, NTP, set(), says=r'30 of 30 rounds forced .*, 5 control rounds')
case('exitnotice green under TCG', nt_text(), NTA, NTP, set(), meta=TCG)
case('exitnotice: every forced round answered 0 at the signal: red by the number', nt_text(early=range(30)), NTA, NTR, {'WAIT-NOTICE'},
     why=r'30 of 30 forced: SIGCHLD came and wait4 answered 0; the child was there 200 to 200 ms later, with no second signal in 30')
case('exitnotice: one such round is red', nt_text(early=(4,)), NTA, NTR, {'WAIT-NOTICE'}, why=r'1 of 30 forced')
case('exitnotice: one in the control is red', nt_text(early_one=(1,)), NTA, NTR, {'WAIT-NOTICE'}, why=r'1 of 5 control')
case('exitnotice: too few rounds forced is red, right answers or not', nt_text(forced=19), NTA, NTR, {'WAIT-NOTICE'},
     why=r'NOT-FORCED: 19 rounds had a thread of the child held, at least 20 wanted')
case('exitnotice: a second signal is red', nt_text(signals=2), NTA, NTR, {'WAIT-NOTICE'}, why=r'forced: two 7 .*signals 2')
case('exitnotice: a signal that never came is red', nt_text(told='no', signals=0), NTA, NTR, {'WAIT-NOTICE'},
     why=r'1 of 30 forced: no SIGCHLD came .*told no .*signals 0')
case('exitnotice: no signal, and no child at the question either, is red', nt_text(told='no', answer=0, signals=0), NTA, NTR, {'WAIT-NOTICE'},
     why=r'forced: two 7 .*told no answer 0 .*signals 0')
case('exitnotice: a signal sent only once the parent asked is red', nt_text(silent=range(30)), NTA, NTR, {'WAIT-NOTICE'},
     why=r'30 of 30 forced: no SIGCHLD came though the child could be collected')
case('exitnotice: one round so silent is red', nt_text(silent=(4,)), NTA, NTR, {'WAIT-NOTICE'}, why=r'1 of 30 forced: no SIGCHLD came')
case('exitnotice: one such in the control is red', nt_text(silent_one=(1,)), NTA, NTR, {'WAIT-NOTICE'}, why=r'1 of 5 control: no SIGCHLD came')
case('exitnotice: one such beside rounds not read is red', nt_text(silent=(20,), untold=range(11)), NTA, NTR, {'WAIT-NOTICE'},
     why=r'1 of 19 forced: no SIGCHLD came')
case('exitnotice: a wait that ran out before the signal is no reading of its round, the others judged', nt_text(untold=(3, 9)), NTA, NTP, set(),
     says=r'28 of 28 rounds forced .*; 2 rounds not read')
case('exitnotice: such rounds never make the fault', nt_text(early=(4,), untold=(3, 9)), NTA, NTR, {'WAIT-NOTICE'}, why=r'1 of 28 forced: SIGCHLD came')
case('exitnotice: too few rounds left by them is no reading', nt_text(untold=range(11)), NTA, NTR, set(), noread={'WAIT-NOTICE'})
case('exitnotice: too few left, and the fault in one: red', nt_text(early=(20,), untold=range(11)), NTA, NTR, {'WAIT-NOTICE'}, why=r'1 of 19 forced: SIGCHLD came')
case('exitnotice: a control round not read is no reading', nt_text(untold_one=(2,)), NTA, NTR, set(), noread={'WAIT-NOTICE'})
case('exitnotice: a wrong status is red', nt_text(status='0x0'), NTA, NTR, {'WAIT-NOTICE'}, why=r'forced: two 7 .*status 0x0')
case('exitnotice: a boot cut short is red', nt_text(cut=('two', 11)), NTA, NTR - NXS, {'WAIT-NOTICE'} | NXS, why=r'11 of 30 `two` rounds; no `WAIT-NOTICE done`')
case('exitnotice on a kernel without the word is no reading', nt_text(word=False), NTA, NTR - NXS, set(), noread={'WAIT-NOTICE'} | NXS)
NPR = NTP - {'NOTICE-PROMPT'}
case('exitprompt: a kernel that skips no look is green too', nt_text(prompt=np_text(skipped=(-1, -1))), NTA, NTP, set(),
     says=r'calls: 15 of 15 rounds forced, this kernel skips no look; spins: 15 of 15')
case('exitprompt: green says the looks skipped', nt_text(), NTA, NTP, set(), says=r'calls: 15 of 15 rounds forced, 900 looks skipped at least; spins: .*19 looks')
for _s in ('calls', 'spins'):
    case(f'exitprompt {_s}: a signal never taken by a running parent is red alone', nt_text(prompt=np_text((_s,), told='no', signals=0, answer=0)), NTA, NPR,
         {'NOTICE-PROMPT'}, why=rf'15 of 15 {_s}: the running parent never took a SIGCHLD')
    case(f'exitprompt {_s}: answered 0 on the signal is red', nt_text(prompt=np_text((_s,), answer=0)), NTA, NPR, {'NOTICE-PROMPT'},
         why=rf'15 of 15 {_s}: SIGCHLD came and wait4 answered 0')
    case(f'exitprompt {_s}: a second signal is red', nt_text(prompt=np_text((_s,), signals=2)), NTA, NPR, {'NOTICE-PROMPT'}, why=r'more than one signal')
    case(f'exitprompt {_s}: taken after the wait ran out is red', nt_text(prompt=np_text((_s,), told='no', signals=1)), NTA, NPR, {'NOTICE-PROMPT'}, why=r'took it late')
    case(f'exitprompt {_s}: a wrong status is red', nt_text(prompt=np_text((_s,), status='0x0')), NTA, NPR, {'NOTICE-PROMPT'}, why=r'a wrong answer')
    case(f'exitprompt {_s}: too few held is red', nt_text(prompt=np_text((_s,), forced=9)), NTA, NPR, {'NOTICE-PROMPT'}, why=rf'{_s}: NOT-FORCED: 9 rounds')
    case(f'exitprompt {_s}: looks counted and none skipped is red', nt_text(prompt=np_text(skipped=(0, 0))), NTA, NPR, {'NOTICE-PROMPT'},
         why=rf'{_s}: NOT-FORCED: 15 rounds had a thread of the child held, 0 of them with at least')
case('exitprompt: cut short is red', nt_text(prompt=np_text(done=False)), NTA, NPR, {'NOTICE-PROMPT'}, why=r'no `EXIT-PROMPT done`')
case('exitprompt: no line at all is red', nt_text(prompt=''), NTA, NPR, {'NOTICE-PROMPT'}, why=r'0 of 15 `calls` rounds')
for _n, _r in NXR.items():
    if _n == 'block':
        case('exitnotice: a tracer asleep in wait4 and never woken is red', nt_text(more=nx_text(_n, answer=0, status='0x0', collected='no')), NTA, NTP - {_r}, {_r},
             why=r'TRACE-NOTICE-BLOCK .*25 of 25 forced: the tracer asleep in wait4 was never woken')
    else:
        case(f'exitnotice {_n}: every question answered 0 is red alone', nt_text(more=nx_text(_n, answer=0)), NTA, NTP - {_r}, {_r},
             why=rf'{_r} .*25 of 25 forced: every question asked on a signal was answered 0')
        case(f'exitnotice {_n}: no signal at all is red alone', nt_text(more=nx_text(_n, signals=0, asks=0, answer=0)), NTA, NTP - {_r}, {_r},
             why=rf'{_r} .*25 of 25 forced: no SIGCHLD came')
    case(f'exitnotice {_n}: a wrong status is red', nt_text(more=nx_text(_n, status='0x0')), NTA, NTP - {_r}, {_r}, why=rf'{_r} .*a wrong answer')
    case(f'exitnotice {_n}: a control round gone wrong is red', nt_text(more=nx_text(_n, ('one',), answer=0)), NTA, NTP - {_r}, {_r}, why=rf'{_r} .*3 of 3 control')
    case(f'exitnotice {_n}: another thread of the child held, never the wanted one, forces nothing', nt_text(more=nx_text(_n, cpu=-1)), NTA, NTP - {_r}, {_r},
         why=rf'{_r} .*NOT-FORCED: 0 rounds')
    case(f'exitnotice {_n}: too few rounds forced is red', nt_text(more=nx_text(_n, forced=19)), NTA, NTP - {_r}, {_r}, why=rf'{_r} .*NOT-FORCED: 19')
for _n in ('proc', 'block'):
    case(f'exitnotice {_n}: a parent not told after the tracer is red', nt_text(more=nx_text(_n, panswer=0)), NTA, NTP - {NXR[_n]}, {NXR[_n]},
         why=r'the parent was not told, or not answered')
case('exitnotice proc: two signals for one end is red', nt_text(more=nx_text('proc', signals=2)), NTA, NTP - {'TRACE-NOTICE-PROC'}, {'TRACE-NOTICE-PROC'},
     why=r'more than one signal for one end')
case('exitnotice proc: a tracer that could not seize is red', nt_text(more=nx_text('proc', setup=-1)), NTA, NTP - {'TRACE-NOTICE-PROC'}, {'TRACE-NOTICE-PROC'},
     why=r'could not seize')
case('exitnotice: the later rounds cut short are red', nt_text(more=nx_text(done=False)), NTA, NTR - NXS | {'WAIT-NOTICE'}, set(NXR.values()), why=r'no `EXIT-TOLD done`')
RSA = ['--kind', 'rsscheck', '--smp', '4', '--lockled']
RSP = {'MEM-RSS-CHECK', 'LOCK-RANK-CLEAN', 'SMP-PIN', 'SMP-NOHEAP'}
case('rsscheck green', rss_text(), RSA, RSP, set(), says=r'1190 reads of the count compared with the walk and 6 frees')
case('rsscheck green under TCG', rss_text(), RSA, RSP, set(), meta=TCG)
case('rsscheck before the count: no comparison is red', rss_text(per=0, frees=0), RSA, RSP - {'MEM-RSS-CHECK'},
     {'MEM-RSS-CHECK'}, why=r'step eager: 0 comparisons, not above the 0 before it')
case('rsscheck: a difference stops the kernel, red by name', rss_text(stop='eager'), RSA, RSP - {'MEM-RSS-CHECK'},
     {'MEM-RSS-CHECK'}, why=r'the kernel found a difference: PANIC testwords: rsscheck MISMATCH at a read: .* 0x0000004d0000004c')
case('rsscheck: a step that made no comparison is red', rss_text(flat='prot'), RSA, RSP - {'MEM-RSS-CHECK'},
     {'MEM-RSS-CHECK'}, why=r'step prot: 490 comparisons, not above the 490 before it')
case('rsscheck: a bad step is red', rss_text(bad='mremap'), RSA, RSP - {'MEM-RSS-CHECK'}, {'MEM-RSS-CHECK'},
     why=r'step mremap: bad munmap')
case('rsscheck: a step missing is red', rss_text(steps=[x for x in RSS_STEPS if x != 'file']), RSA,
     RSP - {'MEM-RSS-CHECK'}, {'MEM-RSS-CHECK'}, why=r'steps said 16 of 17')
case('rsscheck: a counted difference is red', rss_text(miss=1), RSA, RSP - {'MEM-RSS-CHECK'}, {'MEM-RSS-CHECK'},
     why=r'1 differences counted')
case('rsscheck: too few comparisons is red', rss_text(per=58), RSA, RSP - {'MEM-RSS-CHECK'}, {'MEM-RSS-CHECK'},
     why=r'986 comparisons, at least 1000 wanted')
case('rsscheck: too few frees is red', rss_text(frees=5), RSA, RSP - {'MEM-RSS-CHECK'}, {'MEM-RSS-CHECK'},
     why=r'5 frees compared, at least 6 wanted')
case('rsscheck: no end is red', rss_text(done=False), RSA, {'LOCK-RANK-CLEAN', 'SMP-PIN', 'SMP-NOHEAP'},
     {'MEM-RSS-CHECK'}, why=r'no `SMP-RSS done` line')
case('rsscheck misfire: no word line is no reading', rss_text(word=False), RSA, {'LOCK-RANK-CLEAN'}, set(),
     noread={'MEM-RSS-CHECK'})
# A relative wait's tick from the TSC (TSC-AFTER, TSC-AFTER-FALLBACK, the tscwait kind's two boots)
TSCW = "testwords: pax.tscafter (a test kernel): each relative wait's tick reckoned by the clock and by the TSC, compared\n"


def tsc_text(kind='tscwait', calls=2003, fast=1990, early=0, late=3, latemax=1, workers=4, monoearly=0, refused=0,
             word=True, start=True, bad=0, panic=''):
    out = (head(kind) + PDS + (TSCW if word else '') + block('start', proc(4)) +
           ('SMP-TSC start invariant 0 tsc-hz 2200000000\n' if start else '') +
           'testwords: tscafter calls 3 fast 0 early 0 late 0 latemax 0\n')
    for w in range(workers):
        out += f'SMP-TSC worker {w} waits 500 mono-early {monoearly if w == 1 else 0} refused {refused if w == 2 else 0} late-max-us 9800\n'
    out += panic
    out += f'testwords: tscafter calls {calls + 3} fast {fast} early {early} late {late} latemax {latemax}\n'
    return out + f'SMP-TSC done workers 4 bad {bad}\n' + tail()
TWA = ['--kind', 'tscwait', '--smp', '4', '--lockled']
TFA = ['--kind', 'tscfallback', '--smp', '4', '--lockled']
TWP = {'LOCK-RANK-CLEAN', 'SMP-PIN', 'SMP-NOHEAP'}
FB = dict(kind='tscfallback', fast=0, late=0, latemax=0)
case('tscafter green', tsc_text(), TWA, TWP | {'TSC-AFTER'}, set(), says=r'2003 relative waits reckoned both ways, 1990 answered by the TSC')
case('tscafter green under TCG', tsc_text(), TWA, TWP | {'TSC-AFTER'}, set(), meta=TCG)
case('tscafter before the TSC path: no call compared is red', tsc_text(calls=0, fast=0, late=0, latemax=0), TWA, TWP,
     {'TSC-AFTER'}, why=r'0 calls compared, at least 2000 wanted')
case('tscafter: an early answer is red (the negative margin)', tsc_text(early=37), TWA, TWP, {'TSC-AFTER'},
     why=r"37 answers before the clock's")
case('tscafter: two ticks late is red', tsc_text(latemax=2), TWA, TWP, {'TSC-AFTER'}, why=r'an answer 2 ticks after')
case('tscafter: too many late is red', tsc_text(late=41), TWA, TWP, {'TSC-AFTER'}, why=r'41 of 2006 answers after')
case('tscafter: at the late bound is green', tsc_text(late=40), TWA, TWP | {'TSC-AFTER'}, set())
case('tscafter: the fast path not taken is red', tsc_text(fast=900, late=0, latemax=0), TWA, TWP, {'TSC-AFTER'},
     why=r'900 of 2003 calls answered by the TSC')
case('tscafter: a worker short by CLOCK_MONOTONIC is red', tsc_text(monoearly=1), TWA, TWP, {'TSC-AFTER'},
     why=r'worker 1: 500 waits, 1 short')
case('tscafter: a refused wait is red', tsc_text(refused=2), TWA, TWP, {'TSC-AFTER'}, why=r'worker 2: 500 waits, 0 short by CLOCK_MONOTONIC, 2 refused')
case('tscafter: a worker missing is red', tsc_text(workers=3), TWA, TWP, {'TSC-AFTER'}, why=r'3 worker lines, 4 wanted')
case('tscafter: a worker that ended badly is red', tsc_text(bad=1), TWA, TWP, {'TSC-AFTER'}, why=r'no `SMP-TSC done` line')
case('tscafter: a panic is red', tsc_text(panic='PANIC testwords: something\n'), TWA, TWP, {'TSC-AFTER'},
     why=r'the kernel said: PANIC testwords: something')
case('tscafter misfire: no word line is no reading', tsc_text(word=False), TWA, {'LOCK-RANK-CLEAN'}, set(),
     noread={'TSC-AFTER'})
case('tscafter fallback green', tsc_text(**FB), TFA, TWP | {'TSC-AFTER-FALLBACK'}, set(), says=r'0 answered by the TSC')
case('tscafter fallback: a TSC answer is red', tsc_text(kind='tscfallback', fast=5, late=0, latemax=0), TFA, TWP,
     {'TSC-AFTER-FALLBACK'}, why=r"5 answered by the TSC, 0 late: every answer the clock's wanted")
case('tscafter fallback: an early answer is red', tsc_text(kind='tscfallback', fast=0, early=1, late=0, latemax=0),
     TFA, TWP, {'TSC-AFTER-FALLBACK'}, why=r"1 answers before the clock's")
case('tscafter fallback before the TSC path: no call compared is red', tsc_text(calls=0, **FB), TFA, TWP,
     {'TSC-AFTER-FALLBACK'}, why=r'0 calls compared')
# The cache attributes (SMP-PAT, the pat kind): processor 1 given the power-on PAT, named, set, and all alike after
PTW = 'testwords: pax.patwrong (a test kernel): cpu 1 given pat 0x0007040600070406 before it checks its own\n'
PTC = "cpus: cpu 1 came with pat 0x0007040600070406, set to the boot processor's\n"


def pat_text(word=PTW, came=PTC, reset=1, on=4, pat='0x0000010500070406', extra=''):
    same = f'cpus: cache attributes the same on {on} processors ({reset} set), pat {pat}\n' if on else ''
    return word + came + same + head('end') + extra + 'SMP-END asking reboot(2) halt\nhalt\n'


PTA = ['--kind', 'pat', '--smp', '4']
case('pat green', pat_text(), PTA, {'SMP-PAT'}, set(), says=r'1 processor\(s\) named and set, 4 the same after')
case('pat: others the bootloader left are named too', pat_text(came=PTC + PTC.replace('cpu 1', 'cpu 3'), reset=2), PTA,
     {'SMP-PAT'}, set(), says=r'2 processor\(s\) named and set')
case('pat before the check: nothing said is red', pat_text(came='', on=0), PTA, set(), {'SMP-PAT'},
     why=r'cpu 1 not named once .*0 lines saying 4 processors the same')
case('pat: named but not alike after is red', pat_text(on=0), PTA, set(), {'SMP-PAT'}, why=r'0 lines saying 4')
case('pat: the wrong value kept is red', pat_text(came='', reset=0), PTA, set(), {'SMP-PAT'}, why=r'cpu 1 not named once')
case('pat: one said set and none counted is red', pat_text(reset=0), PTA, set(), {'SMP-PAT'}, why=r'0 said set, 1 named')
case('pat: all set to the power-on value is red', pat_text(pat='0x0007040600070406'), PTA, set(), {'SMP-PAT'},
     why=r'agree on the power-on value')
case('pat: a panic is red', pat_text(extra='PANIC something\n'), PTA, set(), {'SMP-PAT'}, why=r'the kernel said: PANIC')
case('pat misfire: no word line is no reading', pat_text(word=''), PTA, set(), set(), noread={'SMP-PAT'})
# The zeroing check (the ZERO-* rows, the zerocheck kind at 1 and at 16 processors): the test kernel fills each page it
# is about to zero for a process first and counts each zeroing by its site; the probe reads every page it is handed at
# its first read, a worker a processor (zero-probe.h)
ZW = ('testwords: pax.zerocheck (a test kernel): every page zeroed for a process first filled with 0x5a, every new page '
      'table read\n')
ZSITES = ['vm', 'madvise', 'exec', 'load', 'stack', 'table']
ZSTEPS = {'bss': 50, 'stack': 64, 'mmap': 486, 'brk': 80, 'reuse': 256, 'dontneed': 16}
ZALL = {'ZERO-MMAP', 'ZERO-BRK', 'ZERO-STACK', 'ZERO-BSS', 'ZERO-REUSE', 'ZERO-DONTNEED', 'ZERO-TABLES'}
ZVM = {'ZERO-MMAP', 'ZERO-BRK', 'ZERO-REUSE'}
ZGUARD = {'LOCK-RANK-CLEAN', 'SMP-PIN', 'SMP-NOHEAP'}


def zero_text(n=16, bad=(), failed=(), pages=None, missing=(), dirty=0, tables=900, fills=None, word=True,
              done=True, status=(), panic=''):
    """bad: steps whose pages hold 0x5a (a plant's tail), as STEP or STEP@WORKER; failed, missing: STEP@WORKER;
    pages: {STEP: pages read a worker}; fills: {SITE: the kernel's count}; status: workers that ended otherwise."""
    counts = {**dict(vm=12000 + 700 * n, madvise=16 * n, exec=40 * n, load=60, stack=70 * n, table=tables), **(fills or {})}

    def report():
        return ('testwords: zerocheck' + ''.join(f' {s} {counts[s]}' for s in ZSITES) +
                f'\ntestwords: zerocheck tables {tables} dirty {dirty} first-entry {256 if dirty else "none"}\n')

    def line(step, w):
        key = f'{step}@{w}'
        if key in missing:
            return ''
        if key in failed:
            return f'SMP-ZERO step {step} worker {w} failed mmap\n'
        k = (pages or {}).get(step, ZSTEPS[step])
        if step in bad or key in bad:
            return f'SMP-ZERO step {step} worker {w} pages {k} bad {k * 8} first 0x7f0000010fc0 value 0x5a5a5a5a5a5a5a5a\n'
        return f'SMP-ZERO step {step} worker {w} pages {k} bad 0\n'
    out = (head('zerocheck') + PDS + (ZW if word else '') + block('start', proc(n)) +
           f'SMP-ZERO start pid 1 workers {n}\n' + line('bss', 0) + report())
    for w in range(1, n + 1):
        out += ''.join(line(st, w) for st in ZSTEPS)
    out += panic
    out += ''.join(f'SMP-ZERO worker {w} pid {w + 40} status 0xb wait {w + 40}\n' for w in status)
    out += report()
    return out + ('SMP-ZERO done\n' if done else '') + tail()


for n in (1, 16):
    ZA = ['--kind', 'zerocheck', '--smp', str(n), '--lockled']
    ZG = ZGUARD if n > 1 else ZGUARD - {'SMP-PIN'}  # SMP-PIN silent with no application processor
    z = f'zerocheck at {n}'
    case(f'{z} green', zero_text(n), ZA, ZG | ZALL, set(),
         says=rf'^PASS ZERO-MMAP .*mmap: {486 * n} pages read by {n} workers, 0 words not 0; {12000 + 700 * n} filled at vm')
    case(f'{z} green, the bss row', zero_text(n), ZA, ZG | ZALL, set(),
         says=rf'^PASS ZERO-BSS .*bss: {50 * (n + 1)} pages read by {n + 1} workers, 0 words not 0; {40 * n} filled at exec, 60 filled at load')
    case(f'{z} green under TCG', zero_text(n), ZA, ZG | ZALL, set(), meta=TCG)
    case(f'{z}: plant mmap, a MAP_NORESERVE page 64 bytes short', zero_text(n, bad=('mmap',)), ZA, ZG | ZALL - {'ZERO-MMAP'},
         {'ZERO-MMAP'}, why=r'^FAIL ZERO-MMAP .*worker 1: 3888 words not 0 in 486 pages, the first 0x7f0000010fc0 0x5a5a5a5a5a5a5a5a')
    case(f'{z}: plant brk tail', zero_text(n, bad=('brk',)), ZA, ZG | ZALL - {'ZERO-BRK'}, {'ZERO-BRK'})
    case(f'{z}: plant reuse tail', zero_text(n, bad=('reuse',)), ZA, ZG | ZALL - {'ZERO-REUSE'}, {'ZERO-REUSE'})
    case(f'{z}: plant exec tail, execve\'s pages 64 bytes short', zero_text(n, bad=tuple(f'bss@{w}' for w in range(1, n + 1))),
         ZA, ZG | ZALL - {'ZERO-BSS'}, {'ZERO-BSS'}, why=r'^FAIL ZERO-BSS .*worker 1: 400 words not 0 in 50 pages')
    case(f'{z}: plant table half, page tables half zeroed', zero_text(n, dirty=850), ZA, ZG | ZALL - {'ZERO-TABLES'},
         {'ZERO-TABLES'}, why=r'850 of 900 new page tables not zero after their zeroing, the first at entry 256')
    case(f'{z}: plant dontneed tail', zero_text(n, bad=('dontneed',)), ZA, ZG | ZALL - {'ZERO-DONTNEED'},
         {'ZERO-DONTNEED'})
    case(f'{z}: plant stack tail, a promised page 64 bytes short', zero_text(n, bad=('stack',)), ZA,
         ZG | ZALL - {'ZERO-STACK'}, {'ZERO-STACK'})
    case(f'{z}: the kernel-started image\'s bss not zero is red', zero_text(n, bad=('bss@0',)), ZA,
         ZG | ZALL - {'ZERO-BSS'}, {'ZERO-BSS'}, why=r'worker 0: 400 words not 0')
    case(f'{z}: a step that failed is red', zero_text(n, failed=(f'brk@{n}',)), ZA, ZG | ZALL - {'ZERO-BRK'},
         {'ZERO-BRK'}, why=rf'worker {n} failed: mmap')
    case(f'{z}: a worker\'s step missing is red', zero_text(n, missing=(f'reuse@{n}',)), ZA,
         ZG | ZALL - {'ZERO-REUSE'}, {'ZERO-REUSE'}, why=rf'no line from worker {n} \(1 of {n} missing\)')
    case(f'{z}: too few pages read is red', zero_text(n, pages={'mmap': 480}), ZA, ZG | ZALL - {'ZERO-MMAP'},
         {'ZERO-MMAP'}, why=r'480 pages read, at least 486 wanted')
    case(f'{z}: a site\'s fill unseen is red: the stack', zero_text(n, fills={'stack': 10}), ZA,
         ZG | ZALL - {'ZERO-STACK'}, {'ZERO-STACK'}, why=rf'10 pages filled at the stack site, at least {64 * n} wanted')
    case(f'{z}: a site\'s fill unseen is red: kernel/vm, three rows', zero_text(n, fills={'vm': 0}), ZA,
         ZG | ZALL - ZVM, ZVM, why=rf'0 pages filled at the vm site, at least {500 * n} wanted')
    case(f'{z}: a site\'s fill unseen is red: the loader', zero_text(n, fills={'load': 31}), ZA,
         ZG | ZALL - {'ZERO-BSS'}, {'ZERO-BSS'}, why=r'31 pages filled at the load site, at least 32 wanted')
    case(f'{z}: a site\'s fill unseen is red: MADV_DONTNEED', zero_text(n, fills={'madvise': 16 * n - 1}), ZA,
         ZG | ZALL - {'ZERO-DONTNEED'}, {'ZERO-DONTNEED'})
    case(f'{z}: too few tables read is red, and their fills too', zero_text(n, tables=9), ZA,
         ZG | ZALL - {'ZERO-TABLES'}, {'ZERO-TABLES'},
         why=rf'9 page tables read, at least {4 * n + 16} wanted; 9 pages filled at the table site')
    case(f'{z}: a worker that ended otherwise makes every row red', zero_text(n, status=(1,)), ZA, ZG, ZALL,
         why=r'worker 1 ended with status 0xb')
    case(f'{z}: a panic makes every row red', zero_text(n, panic='PANIC testwords: something\n'), ZA, ZG, ZALL,
         why=r'the kernel said: PANIC testwords: something')
    case(f'{z}: no end is red', zero_text(n, done=False), ZA, ZG, ZALL, why=r'no `SMP-ZERO done` line')
    case(f'{z} misfire: no word line is no reading', zero_text(n, word=False), ZA, {'LOCK-RANK-CLEAN'}, set(), noread=ZALL)

# The test build's record tails (SMP-RECORD-TAIL; tests/mpx6-smp.d/record-tail.patch): a record of two pages, each
# application processor's own store on the second, every one read back by the boot processor; judged in a test-built
# kind's boot at 2 processors or more once the bring-up printed its line
RT_IDLE = ('cpus: application processors idle 15 of 15 in 2 ms, 88 KiB each (1332 KiB with their tables); 16 processors '
           'run threads\n')


def rt_line(k=15, m=15, at=4952, pages=2):
    return f"cpus: record tails: {k} of {m} read back, each its processor's index, at byte {at} of records of {pages} pages\n"


def rt_text(tails=None, idle=RT_IDLE):
    return zero_text(16).replace('PAX: the console\n', 'PAX: the console\n' + idle + (rt_line() if tails is None else tails), 1)


RTA = ['--kind', 'zerocheck', '--smp', '16', '--lockled']
RTG = ZGUARD | ZALL
case('record tails green at 16', rt_text(), RTA, RTG | {'SMP-RECORD-TAIL'}, set(),
     says=r'^PASS SMP-RECORD-TAIL .*15 of 15 application processors stored their index at byte 4952 of their records, on '
          r'the second of 2 pages, and the boot processor read every one back')
case('record tails: the line missing after the bring-up is red', rt_text(tails=''), RTA, RTG, {'SMP-RECORD-TAIL'},
     why=r'0 `cpus: record tails:` lines after the bring-up')
case('record tails: one not read back is red', rt_text(tails=rt_line(k=14)), RTA, RTG, {'SMP-RECORD-TAIL'},
     why=r'14 of 15 tails read back')
case('record tails: too few windows is red', rt_text(tails=rt_line(k=3, m=3)), RTA, RTG, {'SMP-RECORD-TAIL'},
     why=r'3 windows read, 15 wanted')
case('record tails: a tail on the first page is red', rt_text(tails=rt_line(at=4088, pages=1)), RTA, RTG,
     {'SMP-RECORD-TAIL'}, why=r'the tail at byte 4088 of records of 1 pages, not past the first page')
case('record tails: two lines are red', rt_text(tails=rt_line() * 2), RTA, RTG, {'SMP-RECORD-TAIL'},
     why=r'2 `cpus: record tails:` lines')
case('record tails: no bring-up line, not judged', rt_text(tails='', idle=''), RTA, RTG, set())
case('record tails: a shipped kind is not judged', rows_text(4).replace(
     'PAX: the console\n', 'PAX: the console\n' + RT_IDLE.replace('15 of 15', '3 of 3'), 1), ['--kind', 'rows', '--smp', '4'],
     ALL6, set())
TW = 'testwords: pax.nopoweroff ignored (not a test kernel)\ntestwords: pax.panictest ignored (not a test kernel)\n'
# px166 (stage 3, the lock's ledger): the probe opens /proc/pax-klock before the end; the shipped kernel has none (the
# ledger and its file live in the test build alone), so the open fails with ENOENT
KF = 'SMP-KLOCKFILE begin\nopen failed, errno 2\nSMP-KLOCKFILE end\n'
TW += KF
case('testwords green', head('end') + TW, ['--kind', 'testwords', '--smp', '4', '--qemu-status', '0'], {'SMP-TESTWORDS'}, set())
case('testwords: /proc/pax-klock never read', head('end') + TW.replace(KF, ''),
     ['--kind', 'testwords', '--smp', '4', '--qemu-status', '0'], set(), {'SMP-TESTWORDS'}, why=r'no /proc/pax-klock read')
case('testwords: the shipped kernel keeps a ledger', head('end') + TW.replace('open failed, errno 2\n',
     'klock-ledger tsc 1000\ncpu 0 spin 1 fresh 1 contended 0 hold 0 closed 0 longest 0 key boot\n'),
     ['--kind', 'testwords', '--smp', '4', '--qemu-status', '0'], set(), {'SMP-TESTWORDS'},
     why=r'the shipped kernel has /proc/pax-klock: .*klock-ledger tsc 1000')
case('testwords: the shipped kernel keeps the file\'s one line (the ledger\'s stubs shipped)', head('end') +
     TW.replace('open failed, errno 2\n', 'klock-ledger: not a test kernel\n'),
     ['--kind', 'testwords', '--smp', '4', '--qemu-status', '0'], set(), {'SMP-TESTWORDS'},
     why=r'the shipped kernel has /proc/pax-klock: .*not a test kernel')
case('testwords: /proc/pax-klock refused otherwise (EACCES)', head('end') + TW.replace('errno 2\n', 'errno 13\n'),
     ['--kind', 'testwords', '--smp', '4', '--qemu-status', '0'], set(), {'SMP-TESTWORDS'},
     why=r'/proc/pax-klock: open failed, errno 13, not ENOENT')
case('testwords: a word not reported', head('end') + TW.split('\n')[0] + '\n',
     ['--kind', 'testwords', '--smp', '4', '--qemu-status', '0'], set(), {'SMP-TESTWORDS'})
case('testwords: the power-off skipped', head('end') + TW, ['--kind', 'testwords', '--smp', '4', '--qemu-status', '1'],
     set(), {'SMP-TESTWORDS'})
# the shipped ELF holds a test mark: the test op or test panic by name (the native tier), or the test op's static
# `fired`, which the release tier's inlining keeps where it removes both names
for mark in ('_Wtestwords.fire$d0d02dc177140c90', '_Wtestwords.test_panic$be7c8dfa707358fc', '_Wtestwords.fired.s334a994a33b36f9'):
    case(f'testwords: the shipped ELF holds {mark.split("$")[0].split(".s3")[0]}', head('end') + TW,
         ['--kind', 'testwords', '--smp', '4', '--qemu-status', '0'], set(), {'SMP-TESTWORDS'},
         files={'syms': [mark]}, why=r'test symbols')
case('end halt at stage 1: no stop line, APs idle with IF set', end_text('halt', stage=1), ['--kind', 'end-halt', '--smp', '4'],
     set(), {'SMP-END'}, dumps=[idle_dump] * 3)
case('the plant end: the line gone, APs idle', end_text('halt').replace('cpus: 3 application processors stopped for the end\n', ''),
     ['--kind', 'end-halt', '--smp', '4'], set(), {'SMP-END'}, dumps=[idle_dump] * 3)
case('the stop line before the processes end', end_text('halt', order='early'), ['--kind', 'end-halt', '--smp', '4'],
     set(), {'SMP-END'}, dumps=[halted] * 3)
case('end power-off green', end_text('poweroff'), ['--kind', 'end-poweroff', '--smp', '4', '--qemu-status', '0'], {'SMP-END'}, set())
case('end power-off hung', end_text('poweroff'), ['--kind', 'end-poweroff', '--smp', '4', '--qemu-status', '124'], set(), {'SMP-END'})
case('end restart green', end_text('restart'), ['--kind', 'end-reboot', '--smp', '4', '--qemu-status', '0'], {'SMP-END'}, set())


# --- one processor, the cap ----------------------------------------------------------------------
def refuse_lines(write_ro='yes', fetch_nx='yes', kernel_read='yes'):
    st = {'yes': '0xb00', 'no': '0x0'}
    return ''.join(f'SMP-REFUSE {w} refused {v} status {st[v]}\n' for w, v in
                   (('write-ro', write_ro), ('fetch-nx', fetch_nx), ('kernel-read', kernel_read))) + 'SMP-REFUSE done\n'


def one_text(n, cmdline_parked=False, stage=1, boot_line=None, mode='one', refuse=None, klock=(), overs=0):
    p = proc(n, active=1, started=1 if cmdline_parked or n == 1 else n, stage=1, klock=klock, overs=overs)
    t = 'PAX: the console\n' + (boot_line + '\n' if boot_line else '') + head(mode)[len('PAX: the console\n'):]
    return t + block('start', p) + active_line(1, 1) + (refuse_lines() if refuse is None else refuse) + block('end', p) + tail()


parked = regs(0, KTEXT) + ''.join(regs(k, 0xffff80000009f000) for k in range(1, 4))
nosmp_line = 'cpus: application processors left parked 3 of 3 (nosmp)'
case('nosmp green (stage 1)', one_text(4, True, boot_line=nosmp_line), ['--kind', 'nosmp', '--smp', '4'],
     {'SMP-NOSMP'}, set(), dumps=[parked] * 3)
case('nosmp with processors in the kernel', one_text(4, True, boot_line=nosmp_line), ['--kind', 'nosmp', '--smp', '4'],
     set(), {'SMP-NOSMP'}, dumps=[idle_dump] * 3)
held = regs(0, KTEXT) + ''.join(regs(k, SYMS['pax_ap_park'][0] + 3, rfl=0x2) for k in range(1, 4))
case('nosmp under TCG: halted in the park', one_text(4, True, boot_line=nosmp_line), ['--kind', 'nosmp', '--smp', '4'],
     {'SMP-NOSMP'}, set(), meta=TCG, dumps=[held] * 3)
case('nosmp under KVM: halted in the park is in the kernel', one_text(4, True, boot_line=nosmp_line),
     ['--kind', 'nosmp', '--smp', '4'], set(), {'SMP-NOSMP'}, dumps=[held] * 3)
case('one green (stage 1)', one_text(1), ['--kind', 'one', '--smp', '1'], {'SMP-ONE', 'SMP-REFUSE'}, set())
# SMP-REFUSE: the refusals kernel/vm keeps beside its retry of a fault on a page present at routing
case('a write to a read-only page not refused', one_text(1, refuse=refuse_lines(write_ro='no')),
     ['--kind', 'one', '--smp', '1'], {'SMP-ONE'}, {'SMP-REFUSE'}, why=r'write-ro not refused')
case('a fetch from a page without PROT_EXEC not refused', one_text(1, refuse=refuse_lines(fetch_nx='no')),
     ['--kind', 'one', '--smp', '1'], {'SMP-ONE'}, {'SMP-REFUSE'}, why=r'fetch-nx not refused')
case('a read of the kernel half not refused', one_text(1, refuse=refuse_lines(kernel_read='no')),
     ['--kind', 'one', '--smp', '1'], {'SMP-ONE'}, {'SMP-REFUSE'}, why=r'kernel-read not refused')
case('no refusal lines at all', one_text(1, refuse=''), ['--kind', 'one', '--smp', '1'], {'SMP-ONE'}, {'SMP-REFUSE'})
case('one with a cpus: line', one_text(1, boot_line='cpus: application processors idle 0 of 0'),
     ['--kind', 'one', '--smp', '1'], set(), {'SMP-ONE'})
case('cap1 green (stage 1 ignores the word)', one_text(4), ['--kind', 'cap1', '--smp', '4', '--cap', '1'], {'SMP-CAP'}, set())


def dead_lines(statuses=('0x700',) * 3, revived=(0, 0, 0), running=(2, 2, 2), done=True):
    t = ''.join(f'SMP-DEAD round {r} status {s} running {g} revived {v}\n'
                for r, (s, g, v) in enumerate(zip(statuses, running, revived)))
    return t + ('SMP-DEAD done\n' if done else '')


def cap2_text(stage=2, kthreads=None, dead=None):
    p = proc(4, active=1 if stage == 1 else 2, stage=stage, cap=None if stage == 1 else 2, kthreads=kthreads)
    t = head('cap') + block('start', p) + active_line(4, stage, cap=2)
    t += run_lines(4, stage, rounds=1, cap=None if stage == 1 else 2)
    if stage == 2:
        t += dead_lines() if dead is None else dead
    return t + block('end', p) + tail()


case('cap2 green', cap2_text(), ['--kind', 'cap2', '--smp', '4', '--cap', '2'], {'SMP-CAP', 'SMP-PIN', 'SMP-DEAD'}, set())
# SMP-DEAD: a thread another processor's exit_group ended while it ran is never run again (kernel/sched's
# `preempt` and `kick` switch a DEAD thread off; before them it was queued again, or resumed, and ran on)
case('a thread of the ended group current again', cap2_text(dead=dead_lines(revived=(0, 3, 0))),
     ['--kind', 'cap2', '--smp', '4', '--cap', '2'], {'SMP-CAP'}, {'SMP-DEAD'})
case('an exit_group with no status in 2 s', cap2_text(dead=dead_lines(statuses=('0xdead',), revived=(10,), running=(2,))),
     ['--kind', 'cap2', '--smp', '4', '--cap', '2'], {'SMP-CAP'}, {'SMP-DEAD'})
# SMP-PARK: exec's parked-space table (two at once; one word a slot, the first form, could not)
PARK = 'sched: parked spaces: 2 held parked at once, 0 left once let go\n'
case('the parked-space check green', PARK + cap2_text(), ['--kind', 'cap2', '--smp', '4', '--cap', '2'],
     {'SMP-CAP', 'SMP-DEAD', 'SMP-PARK'}, set())
case('one space parked where two were', PARK.replace(': 2 held', ': 1 held') + cap2_text(),
     ['--kind', 'cap2', '--smp', '4', '--cap', '2'], {'SMP-CAP', 'SMP-DEAD'}, {'SMP-PARK'})
case('the table full at the second park', 'PANIC sched: more parked spaces than other processors (a kernel bug), slot 0\n'
     + cap2_text(), ['--kind', 'cap2', '--smp', '4', '--cap', '2'], {'SMP-CAP'}, {'SMP-PARK', 'SMP-DEAD'})
case('the group never on the second processor', cap2_text(dead=dead_lines(running=(2, 1, 2))),
     ['--kind', 'cap2', '--smp', '4', '--cap', '2'], {'SMP-CAP'}, {'SMP-DEAD'})
# kernel threads run on CPU 0 alone (stage 2's amendment to its contract's §3.6): an application processor's
# `runs` line counts none (`kthreads 0`); CPU 0's may count any number
case('a kernel thread on an application processor in a cap2 boot', cap2_text(kthreads={1: 3}),
     ['--kind', 'cap2', '--smp', '4', '--cap', '2'], {'SMP-CAP'}, {'SMP-PIN'})
case('a kernel thread on an application processor in a rows boot', rows_text(4, kthreads={2: 1}),
     ['--kind', 'rows', '--smp', '4'], ALL6, {'SMP-PIN'})
case('kernel threads on CPU 0 alone', rows_text(4, kthreads={0: 250}), ['--kind', 'rows', '--smp', '4'],
     ALL6 | {'SMP-PIN'}, set())
case('a runs line with no kthreads count', rows_text(4).replace(' kthreads 0', ''), ['--kind', 'rows', '--smp', '4'],
     ALL6, {'SMP-PIN'})
case('cap2 at stage 1: red', cap2_text(stage=1), ['--kind', 'cap2', '--smp', '4', '--cap', '2'], set(), {'SMP-CAP', 'SMP-DEAD'})
t = re.sub(r'^(SMP-RUN round 0 sample 1 .*) 3:i$', r'\1 3:201', cap2_text(), flags=re.M)
case('cap2 with a worker past the cap', t, ['--kind', 'cap2', '--smp', '4', '--cap', '2'], set(), {'SMP-CAP'})



# --- the traced group's exit and the interrupt (kind trace) -------------------------------------
# dev-final5's mpx5-trace hang at four processors: exit_group with PTRACE_O_TRACEEXIT parked the group's other
# traced thread for its PTRACE_EVENT_EXIT from the exiting thread's processor while it ran on another (kernel/sched's
# `trace_group_exit`): no RESCHED, no frame; it ran on, and its own futex call overwrote the stop. The kind's two rows:
# SMP-TRACE-EXIT, ten rounds (spinning and in a system-call loop, in turn) of a traced group whose second thread runs on
# another processor when the leader exits; SMP-TRACE-INT, nine PTRACE_INTERRUPTs of a seized tracee running on another
# processor, each stop's latency (8 of 9 within 2 ms under KVM; a tracee told nothing stops at its processor's tick).
def trace_exit_lines(n, rounds=10, tcpu=None, done=True, bad=None):
    # bad: {round: {field: value}}, the round's line as the probe prints it otherwise
    out = ''
    for r in range(rounds):
        f = dict(variant='spin' if r % 2 == 0 else 'yield', tcpu=(1 if n > 1 else -1) if tcpu is None else tcpu,
                 stops=2, leader='0x6057f', thread='0x6057f', ran=0, cur='-', deaths=2, st='0x2500 0x2500',
                 echild=-10, failed='none')
        f.update((bad or {}).get(r, {}))
        out += (f'SMP-TRACE-EXIT round {r} {f["variant"]} thread-cpu {f["tcpu"]} exit-stops {f["stops"]} '
                f'leader {f["leader"]} thread {f["thread"]} ran-after {f["ran"]} current-after {f["cur"]} '
                f'deaths {f["deaths"]} statuses {f["st"]} echild {f["echild"]} failed-at {f["failed"]}\n')
    return out + ('SMP-TRACE-EXIT done\n' if done else '')


def trace_int_lines(us=None, status='0x80057f', ran='yes', cpu=1, done=True):
    us = us or [40, 35, 31, 30, 33, 29, 31, 30, 32]
    out = f'SMP-TRACE-INT seize 0 cpu {cpu}\n'
    for k, u in enumerate(us):
        out += f'SMP-TRACE-INT round {k} cpu {cpu} req 0 status {status} us {u} cont 0 ran {ran}\n'
    return out + ('SMP-TRACE-INT done\n' if done else '')


# df6-2b3ac6fd's smp4-jobs line 89 (`SIGSTOP to it: it runs on yes`) at four processors: SMP-STOPWRITE, 24 stops of a
# process writing a pipe a byte a call on another processor; drained at once (settle 0) one byte may follow the stop,
# the write in progress when it came; drained 50 ms on (settle 50) none, and no ring-3 turn.
def stopwrite_lines(n, rounds=24, done=True, bad=None):
    # bad: {round: {field: value}}, the round's line as the probe prints it otherwise
    out = ''
    for r in range(rounds):
        settle = 50 if r % 2 else 0
        f = dict(settle=settle, wc=1 if n > 1 else '-', mc=0, looks=1, b=1 if settle == 0 and r % 4 == 2 else 0, t=0,
                 st='0x137f', ct='0xffff', again=1400, db=0)
        f.update((bad or {}).get(r, {}))
        out += (f'SMP-STOPWRITE round {r} settle {f["settle"]} writer-cpu {f["wc"]} me-cpu {f["mc"]} looks {f["looks"]} '
                f'bytes-after {f["b"]} turns-after {f["t"]} stop-status {f["st"]} cont-status {f["ct"]} '
                f'bytes-resumed {f["again"]} drains-bounded {f["db"]}\n')
    return out + ('SMP-STOPWRITE done\n' if done else '')


# pax#1015: SMP-STOPWRITE-BOUND, the rounds' drain against a writer that keeps the pipe full (64 KiB a call, back to
# back, on processor 1; the drainer on processor 0): it must return by itself within 1 s. One that reads until the pipe
# is empty never returns; the probe ends it after 5 s and says `ended no`. Not run at one processor.
def bound_lines(n, ended='yes', ms=201, nbytes=8192, written=73728, fc=1, dc=0, done=True):
    if n == 1:
        return 'SMP-STOPWRITE-BOUND one processor: not run\n'
    out = f'SMP-STOPWRITE-BOUND filler-cpu {fc} drainer-cpu {dc} ended {ended} ms {ms} bytes {nbytes} written {written}\n'
    return out + ('SMP-STOPWRITE-BOUND done\n' if done else '')


def trace_text(n, exit=None, intr=None, active=None, sw=None, bound=None):
    p = proc(n, active=active)
    t = head('trace') + block('start', p) + active_line(n)
    t += trace_exit_lines(n) if exit is None else exit
    t += (trace_int_lines(cpu=1 if n > 1 else -1) if intr is None else intr)
    t += stopwrite_lines(n) if sw is None else sw
    t += bound_lines(n) if bound is None else bound
    return t + block('end', p) + tail()


TR3 = {'SMP-TRACE-EXIT', 'SMP-TRACE-INT', 'SMP-STOPWRITE'}
TR = TR3 | {'SMP-STOPWRITE-BOUND'}
for n in (2, 4, 16):
    case(f'trace green at {n}', trace_text(n), ['--kind', 'trace', '--smp', str(n)], TR, set(),
         says=r'^PASS SMP-TRACE-EXIT smp=%d trace: 10 rounds \(5 spinning, 5 in a system-call loop\)' % n)
case('trace at 1: the exit green, the interrupt not asked', trace_text(1), ['--kind', 'trace', '--smp', '1'],
     {'SMP-TRACE-EXIT'}, set(), says=r'^NOT-ASKED SMP-TRACE-INT smp=1 trace: one processor')
farpark = {r: (dict(ran=41233 + r, cur=1) if r % 2 == 0 else dict(stops=1, thread='-', ran='-', deaths=0, st='-',
               echild='-', failed='exit')) for r in range(10)}
case('the far park: a spinning thread runs on past its reported stop, a looping one loses it',
     trace_text(4, exit=trace_exit_lines(4, bad=farpark)), ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-INT'},
     {'SMP-TRACE-EXIT'}, why=r'round 0 \(spin\): the thread made 41233 spins in the 20 ms after its PTRACE_EVENT_EXIT '
                             r'stop was reported \(current on processor 1\)')
case('a looping thread\'s stop never reported', trace_text(4, exit=trace_exit_lines(4, bad={1: farpark[1]})),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-INT'}, {'SMP-TRACE-EXIT'},
     why=r'round 1 \(yield\): 1 PTRACE_EVENT_EXIT stop of 2 reported within 2 s \(the thread\'s missing\)')
case('the thread not on another processor at its group\'s exit', trace_text(4, exit=trace_exit_lines(4, bad={0: dict(tcpu=-1)})),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-INT'}, {'SMP-TRACE-EXIT'},
     why=r'round 0 \(spin\): the thread was not seen on another processor before its group\'s exit \(the case not set up\)')
case('a death not reported after the CONTs', trace_text(4, exit=trace_exit_lines(4, bad={2: dict(deaths=1, st='0x2500 -')})),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-INT'}, {'SMP-TRACE-EXIT'},
     why=r'round 2 \(spin\): 1 death of 2 reported within 2 s of the CONTs')
case('a round that never began (the clone not reported)', trace_text(4, exit=trace_exit_lines(4, bad={3: dict(
     stops=0, leader='-', thread='-', ran='-', deaths=0, st='-', echild='-', failed='clone')})),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-INT'}, {'SMP-TRACE-EXIT'}, why=r'round 3 \(yield\): failed at the clone')
case('the probe stopped inside the exit rounds', trace_text(4, exit=trace_exit_lines(4, rounds=4, done=False)),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-INT'}, {'SMP-TRACE-EXIT'},
     why=r'4 rounds of 10 and no `SMP-TRACE-EXIT done`')
tick = [3000, 7000, 500, 9000, 4000, 6000, 8000, 2500, 1000]
case('interrupts stopped at the tick, not at once (no RESCHED)', trace_text(4, intr=trace_int_lines(us=tick)),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-EXIT'}, {'SMP-TRACE-INT'},
     why=r'2 of 9 PTRACE_INTERRUPT stops within 2 ms \(8 wanted under KVM\)')
case('interrupts at the tick under TCG: printed, not gated', trace_text(4, intr=trace_int_lines(us=tick)),
     ['--kind', 'trace', '--smp', '4'], TR, set(), meta=TCG)
case('an interrupt stop of the wrong kind', trace_text(4, intr=trace_int_lines(status='0x137f')),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-EXIT'}, {'SMP-TRACE-INT'},
     why=r'round 0: status 0x137f, want 0x80057f \(PTRACE_EVENT_STOP\)')
case('a tracee not running again after its CONT', trace_text(4, intr=trace_int_lines(ran='no')),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-EXIT'}, {'SMP-TRACE-INT'}, why=r'round 0: not running 20 ms after its CONT')
case('the tracee never on another processor', trace_text(4, intr=trace_int_lines(cpu=-1)),
     ['--kind', 'trace', '--smp', '4'], {'SMP-TRACE-EXIT'}, {'SMP-TRACE-INT'},
     why=r'round 0: the tracee not seen on another processor before its interrupt')
case('one processor runs threads: the four red at the gate', trace_text(4, active=1), ['--kind', 'trace', '--smp', '4'],
     set(), TR, why=r'active 1 of 4')
# trace74's red point: the unfixed kernel panicked in most boots at 2 and 4 after a lost stop (a kernel page fault),
# the rounds after it never printed; the rows name the kernel's line, whatever else the boot printed
PAN = 'PANIC page fault vector 14 error 0x0000000000000000 rip 0xffffffff8016fbfc rsp 0xffffd0000003f960 cr2 0x0000000000000098\n'
case('a kernel panic in a trace boot: the four red by its line', trace_text(4).replace('SMP-TRACE-INT done\n', 'SMP-TRACE-INT done\n' + PAN),
     ['--kind', 'trace', '--smp', '4'], set(), TR, why=r'the kernel said: \[\'PANIC page fault vector 14')
TX = {'SMP-TRACE-EXIT', 'SMP-TRACE-INT'}
SW = ['--kind', 'trace', '--smp', '4']
for n in (1, 2, 4, 16):
    case(f'stop-write green at {n}', trace_text(n), ['--kind', 'trace', '--smp', str(n)], {'SMP-STOPWRITE'}, set(),
         says=r'^PASS SMP-STOPWRITE smp=%d trace: 24 stops .* \(6 of 12 a write in progress\)' % n)
# the plant stoprun (signal.on_return's park skipped): a stopped process's thread runs on in ring 3 while nothing else
# is queued on its processor, writing a pipe's worth in the 300 ms
stoprun = {r: dict(b=65536, t=900 + r) for r in range(24)}
case('the plant stoprun: the writer runs on after its stop', trace_text(4, sw=stopwrite_lines(4, bad=stoprun)), SW, TX,
     {'SMP-STOPWRITE'}, why=r'round 0 \(settle 0 ms\): 65536 bytes written after the stop \(at most the one write in progress\)')
case('two writes after a stop drained at once', trace_text(4, sw=stopwrite_lines(4, bad={4: dict(b=2)})), SW, TX,
     {'SMP-STOPWRITE'}, why=r'round 4 \(settle 0 ms\): 2 bytes written after the stop')
case('a byte after the stop had taken effect', trace_text(4, sw=stopwrite_lines(4, bad={3: dict(b=1)})), SW, TX,
     {'SMP-STOPWRITE'}, why=r'round 3 \(settle 50 ms\): 1 bytes and 0 ring-3 turns after the stop had taken effect')
case('a ring-3 turn after the stop had taken effect', trace_text(4, sw=stopwrite_lines(4, bad={5: dict(t=1)})), SW, TX,
     {'SMP-STOPWRITE'}, why=r'round 5 \(settle 50 ms\): 0 bytes and 1 ring-3 turns after the stop had taken effect')
case('the writer not on another processor before its stop', trace_text(4, sw=stopwrite_lines(4, bad={0: dict(wc='-', looks=200)})),
     SW, TX, {'SMP-STOPWRITE'}, why=r'round 0 \(settle 0 ms\): the writer not seen on another processor in 2 s of '
                                   r'looking \(200 looks; the case not set up\)')
case('the writer on the prober\'s own processor', trace_text(4, sw=stopwrite_lines(4, bad={2: dict(wc=0, looks=200)})),
     SW, TX, {'SMP-STOPWRITE'}, why=r'round 2 \(settle 0 ms\): the writer not seen on another processor')
# df7-0ec7099b's red at two processors: round 0's writer not seen elsewhere in 20 looks; the set-up now looks for 2 s,
# the looks printed: a set-up that took many is green and says so
case('a set-up that took 37 looks: green, its looks said', trace_text(2, sw=stopwrite_lines(2, bad={0: dict(looks=37)})),
     ['--kind', 'trace', '--smp', '2'], {'SMP-STOPWRITE'}, set(),
     says=r'^PASS SMP-STOPWRITE smp=2 trace: .* the set-up\'s looks most 37, 1 rounds more than one')
# the plant pinned: the application processors take no process's thread, every one on the boot processor; each row's
# set-up names it, never a pass
pinned = {r: dict(wc=0, looks=200) for r in range(24)}
pinned_tx = {r: dict(tcpu=-1) for r in range(10)}
case('the plant pinned: no thread ever on another processor, every set-up named',
     trace_text(4, exit=trace_exit_lines(4, bad=pinned_tx), intr=trace_int_lines(cpu=-1), sw=stopwrite_lines(4, bad=pinned)),
     SW, set(), TR3, why=r'round 0 \(settle 0 ms\): the writer not seen on another processor in 2 s of looking \(200 looks')
case('a stop not reported', trace_text(4, sw=stopwrite_lines(4, bad={6: dict(st='-')})), SW, TX, {'SMP-STOPWRITE'},
     why=r'round 6 \(settle 0 ms\): stop status - and continue status 0xffff')
case('the writer not writing again after SIGCONT', trace_text(4, sw=stopwrite_lines(4, bad={7: dict(again=0)})), SW, TX,
     {'SMP-STOPWRITE'}, why=r'round 7 \(settle 50 ms\): no byte in the 30 ms after SIGCONT')
case('the probe stopped inside the stop rounds', trace_text(4, sw=stopwrite_lines(4, rounds=10, done=False)), SW, TX,
     {'SMP-STOPWRITE'}, why=r'10 rounds of 24 and no `SMP-STOPWRITE done`')
case('a stop-write round under TCG: judged the same', trace_text(4, sw=stopwrite_lines(4, bad={4: dict(b=2)})), SW, TX,
     {'SMP-STOPWRITE'}, meta=TCG, why=r'round 4 \(settle 0 ms\): 2 bytes written after the stop')
# pax#1015: a round whose reader and writer handed the kernel lock back and forth, each read finding the byte just
# written: its drains ended at their 200 ms bound, the round judged as any other and the count said
lockstep = {r: dict(db=2, again=9400) for r in (6, 7, 8)}
case('drains that ended at their bound: green, counted', trace_text(2, sw=stopwrite_lines(2, bad=lockstep)),
     ['--kind', 'trace', '--smp', '2'], {'SMP-STOPWRITE'}, set(),
     says=r'^PASS SMP-STOPWRITE smp=2 trace: .*drains ended at their bound, the pipe never empty: 6 in 3 rounds$')
case('no drain at its bound: said so', trace_text(2), ['--kind', 'trace', '--smp', '2'], {'SMP-STOPWRITE'}, set(),
     says=r'^PASS SMP-STOPWRITE smp=2 trace: .*drains ended at their bound, the pipe never empty: 0 in 0 rounds$')
for n in (2, 4, 16):
    case(f'the drain against a full pipe returned by itself at {n}: green, its time said', trace_text(n),
         ['--kind', 'trace', '--smp', str(n)], {'SMP-STOPWRITE-BOUND'}, set(),
         says=r'^PASS SMP-STOPWRITE-BOUND smp=%d trace: .* the filler on processor 1, the drainer on 0, 8192 bytes in 201 ms, '
              r'73728 written' % n)
case('the drain against a full pipe at one processor: not asked', trace_text(1), ['--kind', 'trace', '--smp', '1'],
     {'SMP-STOPWRITE'}, set(), says=r'^NOT-ASKED SMP-STOPWRITE-BOUND smp=1 trace: one processor')
# pax#1015's red: the rounds' drain read until the pipe was empty; against a writer that keeps it full it never returns
case('the drain that reads until the pipe is empty: never returns against a full pipe',
     trace_text(4, bound=bound_lines(4, ended='no', ms='-', nbytes='-', written=96468992)), SW, TX | {'SMP-STOPWRITE'},
     {'SMP-STOPWRITE-BOUND'}, why=r'the drain against a writer that keeps the pipe full did not return within 5 s '
                                  r'\(the filler wrote 96468992 bytes meanwhile\)')
case('the same under TCG: judged the same', trace_text(4, bound=bound_lines(4, ended='no', ms='-', nbytes='-')), SW,
     TX | {'SMP-STOPWRITE'}, {'SMP-STOPWRITE-BOUND'}, meta=TCG, why=r'did not return within 5 s')
case('a drain that returned after 3 s', trace_text(4, bound=bound_lines(4, ms=3000)), SW, TX | {'SMP-STOPWRITE'},
     {'SMP-STOPWRITE-BOUND'}, why=r'the drain returned after 3000 ms \(1000 at most\)')
case('no drain line', trace_text(4, bound=''), SW, TX | {'SMP-STOPWRITE'}, {'SMP-STOPWRITE-BOUND'},
     why=r'0 drains of 1 and no `SMP-STOPWRITE-BOUND done`')


# --- the leave kind (SMP-EXEC-LEAVE): a test kernel's `pax.slowleave=MS` holds each application processor whose thread
# was ended in place before it switches it off; the rounds' statuses, the holds' lines, and no panic. The red the rows
# at 4 on two host CPUs met at f4942845: `PANIC sched: no process area for slot 0x…06` after an exec round's child line.
SLOW_WORD = ('testwords: pax.slowleave=200 (a test kernel): a thread ended in place held 20 ticks on its application '
             'processor before it is switched off\n')


def settle_lines(n, rounds=20, held=(0, 2, 3, 5, 8), short=(), left=(), st='0x900', late=480000, keys=True,
                 mcpu=lambda r: 1, mkey=True, looks=lambda r: (40, 30), lkey=True):
    """The leave mode's exec-settle rounds (the exec'ing sibling waits to see the main thread current on an application
    processor, each round's MemFree read at its wait4, settled, and 500 ms on): `held` the rounds whose wait4 came back
    with the space the exec left still parked (1392 kB out), `short` those whose settled reading is still out (the
    settle read too soon), `left` those with a thread still current when the settle gave up; keys=False: a line with no
    MemFree readings; `mcpu(r)` the processor the main thread was seen on at round r's exec (-1: not seen on an
    application processor in 2 s); mkey=False: a line without it; `looks(r)` the main thread's looks before go and those
    that found it on CPU 0 (pax#911); lkey=False: a line without them."""
    run = min(4, n)
    out = ''
    for r in range(rounds):
        waited = late - 1392 if r in held else late
        settled = late - 1392 if r in short else late
        ms = 2000 if r in left else 200 if r in held and r not in short else 0
        mem = (f' waited-kb {waited} settled-kb {settled} late-kb {late} settle-ms {ms} left {1 if r in left else 0}'
               if keys else '')
        mem += f' main-cpu {mcpu(r)}' if mkey else ''
        mem += f' looks {looks(r)[0]} main0 {looks(r)[1]}' if lkey else ''
        out += f'SMP-EXIT exec-child pid {300 + 4 * r}\nSMP-LEAVE exec-settle {r} status {st} running {run} of 4{mem}\n'
    return out


def leave_lines(n, leader=('0xa00',) * 4, execs=30, kills=5, exec_st='0x900', kill_st='0x9', done=True, stop_after=None,
                settles=None):
    """The probe's SMP-LEAVE lines; stop_after: the transcript ends after that many exec rounds' child lines (a panic's
    or a hang's place), with no done; settles: the exec-settle rounds' lines (`settle_lines(n)` when None)."""
    run = min(4, n)
    out = ''.join(f'SMP-LEAVE leader-exit {r} status {st} running {run} of 4\n' for r, st in enumerate(leader))
    for r in range(execs):
        out += f'SMP-EXIT exec-child pid {60 + 4 * r}\n'
        if stop_after is not None and r >= stop_after:
            return out
        out += f'SMP-LEAVE exec {r} status {exec_st} running {run} of 4\n'
    for r in range(kills):
        out += f'SMP-EXIT exec-child pid {200 + 4 * r}\nSMP-LEAVE exec-kill {r} status {kill_st} running {run} of 4\n'
    out += settle_lines(n) if settles is None else settles
    return out + ('SMP-LEAVE done\n' if done else '')


def leave_text(n, word=True, slows=12, lines=None, extra='', end=True, tgid=lambda i: 0 if i % 3 == 0 else 60 + 4 * i):
    t = (SLOW_WORD if word else '') + head('leave') + block('start', proc(n)) + active_line(n)
    t += ''.join(f'testwords: a slow leave, cpu {1 + i % (n - 1)}, slot {5 + i % 3}, tgid {tgid(i)}\n' for i in range(slows))
    t += (lines if lines is not None else leave_lines(n)) + extra
    return t + (block('end', proc(n)) + tail() if end else '')


PANIC6 = 'PANIC sched: no process area for slot 0x0000000000000006\npanic: halt\n'
for n in (2, 4):
    case(f'leave green at {n}', leave_text(n), ['--kind', 'leave', '--smp', str(n)], {'SMP-EXEC-LEAVE'}, set(),
         says=rf'^PASS SMP-EXEC-LEAVE smp={n} leave: 4 leader-exit, 30 exec, 5 exec-kill and 20 exec-settle rounds')
    # The rows at 4 on two host CPUs at b06378bb: the last exec round read MemFree 1392 kB short once settled, `left
    # 0`. An exec gives its old leader's pid to the caller (kernel/sched's exec_alone), and /proc/pax-cpus names a
    # processor still running that thread `current kernel`; the settle looked for the group's thread ids alone, so it
    # read while that processor's CR3 still held the space the exec had parked. The exec-settle rounds open that window
    # on purpose: the main thread says go only once a look shows it current on an application processor, where the
    # test word holds it, with the exec'ing sibling current beside it (`main-cpu`). Left to the scheduler, boots under
    # KVM at 2 never had it there at the exec (no hold of a thread with tgid 0 in 40 rounds over two boots).
    case(f'leave at {n}: an exec-settle round read MemFree with the space the exec left still parked',
         leave_text(n, lines=leave_lines(n, settles=settle_lines(n, short=(3,)))), ['--kind', 'leave', '--smp', str(n)],
         set(), {'SMP-EXEC-LEAVE'},
         why=r'exec-settle round 3: MemFree settled 478608 kB, 1392 kB below the reading 500 ms on \(480000 kB\)')
    case(f'leave at {n}: the exec\'d leader collected while a sibling\'s processor held it (the panic at 4 on two host CPUs)',
         leave_text(n, lines=leave_lines(n, stop_after=1), extra=PANIC6, end=False), ['--kind', 'leave', '--smp', str(n)],
         set(), {'SMP-EXEC-LEAVE'}, why=r'the kernel said: \[.PANIC sched: no process area for slot 0x0000000000000006')
case('leave under TCG: judged the same', leave_text(4), ['--kind', 'leave', '--smp', '4'], {'SMP-EXEC-LEAVE'}, set(), meta=TCG)
case('leave: the parent never woken after a hold (a hang: no more rounds, no done)',
     leave_text(4, lines=leave_lines(4, stop_after=3), end=False), ['--kind', 'leave', '--smp', '4'], set(),
     {'SMP-EXEC-LEAVE'}, why=r'1 of 3 exec rounds, 0 of 0 exec-kill|no `SMP-LEAVE done`')
case('leave: a shipped kernel (the word not taken)', leave_text(4, word=False, slows=0), ['--kind', 'leave', '--smp', '4'],
     set(), {'SMP-EXEC-LEAVE'}, why=r'no `testwords: pax.slowleave=')
case('leave: the word taken but no processor held', leave_text(4, slows=0), ['--kind', 'leave', '--smp', '4'], set(),
     {'SMP-EXEC-LEAVE'}, why=r'0 slow leaves')
case('leave at 2: holds only of threads with no process (an exec\'s old leader, charged nothing)',
     leave_text(2, tgid=lambda i: 0), ['--kind', 'leave', '--smp', '2'], set(), {'SMP-EXEC-LEAVE'},
     why=r'12 slow leaves, none of a thread with a tgid')
case('leave green at 2 says how many holds were of a thread with a tgid', leave_text(2), ['--kind', 'leave', '--smp', '2'],
     {'SMP-EXEC-LEAVE'}, set(), says=r'12 slow leaves, 8 of a thread with a tgid')
case('leave at 2: the leader check\'s panic is the row\'s red',
     leave_text(2, lines=leave_lines(2, stop_after=2), extra="PANIC sched: a thread's leader is another process's, slot 0x0000000000000007\npanic: halt\n", end=False),
     ['--kind', 'leave', '--smp', '2'], set(), {'SMP-EXEC-LEAVE'}, why=r"the kernel said: \[.PANIC sched: a thread's leader is another process's")
case('leave: an exec round with the wrong status', leave_text(4, lines=leave_lines(4, exec_st='0xdead')),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'}, why=r'exec round 0: status 0xdead, want 0x900')
case('leave: an exec-kill round not killed', leave_text(4, lines=leave_lines(4, kill_st='0x900')),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'}, why=r'exec-kill round 0: status 0x900, want 0x9')
case('leave: a leader round with the wrong status', leave_text(4, lines=leave_lines(4, leader=('0xa00', '0x0', '0xa00', '0xa00'))),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'}, why=r'leader-exit round 1: status 0x0, want 0xa00')
case('leave: an exec-child line missing', leave_text(4, lines=leave_lines(4).replace('SMP-EXIT exec-child pid 64\n', '')),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'}, why=r'54 exec-child lines for 55 execs')
case('leave at 2: no exec-settle round\'s wait4 came back with the space still held (the window never opened)',
     leave_text(2, lines=leave_lines(2, settles=settle_lines(2, held=()))), ['--kind', 'leave', '--smp', '2'], set(),
     {'SMP-EXEC-LEAVE'}, why=r'NOT-FORCED: 0 of 20 exec-settle rounds opened at 2, want 5')
case('leave at 4: no exec-settle round held at its wait4: printed, not wanted (the siblings beside the exec are held too)',
     leave_text(4, lines=leave_lines(4, settles=settle_lines(4, held=()))), ['--kind', 'leave', '--smp', '4'],
     {'SMP-EXEC-LEAVE'}, set(), says=r'the space the exec left still held at the wait4 in 0 of 20')
case('leave at 2 says the rounds held at their wait4 and the settle\'s longest wait',
     leave_text(2), ['--kind', 'leave', '--smp', '2'], {'SMP-EXEC-LEAVE'}, set(),
     says=r'the space the exec left still held at the wait4 in 5 of 20, each settled reading within 64 kB of the '
          r'reading 500 ms on \(settled in at most 200 ms\)')
case('leave: an exec-settle round with a thread still current when the settle gave up',
     leave_text(4, lines=leave_lines(4, settles=settle_lines(4, left=(5,)))), ['--kind', 'leave', '--smp', '4'], set(),
     {'SMP-EXEC-LEAVE'}, why=r'exec-settle round 5: 1 of its threads still current on a processor 2000 ms after its wait4')
case('leave: no exec-settle rounds (a probe from before them)', leave_text(4, lines=leave_lines(4, settles='')),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'}, why=r'0 of 20 exec-settle')
case('leave: an exec-settle round with the wrong status', leave_text(4, lines=leave_lines(4, settles=settle_lines(4, st='0x0'))),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'}, why=r'exec-settle round 0: status 0x0, want 0x900')
case('leave: an exec-settle round with no MemFree readings', leave_text(4, lines=leave_lines(4, settles=settle_lines(4, keys=False))),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'},
     why=r'exec-settle round 0: no MemFree readings \(`waited-kb`, `settled-kb`, `late-kb`, `settle-ms`, `left`\)')
case('leave at 2 says in how many rounds the main thread was on an application processor at the exec',
     leave_text(2, lines=leave_lines(2, settles=settle_lines(2, mcpu=lambda r: -1 if r in (4, 9) else 1))),
     ['--kind', 'leave', '--smp', '2'], {'SMP-EXEC-LEAVE'}, set(),
     says=r'the main thread on an application processor at the exec in 18 of 20, the space the exec left still held at '
          r'the wait4 in 5 of 20')
case('leave at 2: the main thread never on an application processor at the exec (the window never opened)',
     leave_text(2, lines=leave_lines(2, settles=settle_lines(2, held=(), mcpu=lambda r: -1))),
     ['--kind', 'leave', '--smp', '2'], set(), {'SMP-EXEC-LEAVE'},
     why=r'NOT-FORCED: 0 of 20 exec-settle rounds opened at 2, want 5 .*\(the main thread on an application processor at '
         r'the exec in 0 of 20\)')
# At 2 the probe goes on past twenty exec-settle rounds until five have opened, sixty at most; fewer than five opened is
# NOT-FORCED, a named red: too few rounds held the old leader across the wait4 to judge the settle by (twenty boots under
# KVM at 2 opened 8 to 16 of 20 at 2ef2f9d6's fix head, one under TCG 2 of 20). At 4 the rounds stay twenty, the count
# printed.
case('leave at 2: the rounds go on past twenty until five have opened (here 26)',
     leave_text(2, lines=leave_lines(2, settles=settle_lines(2, rounds=26, held=(3, 9, 15, 21, 25)))),
     ['--kind', 'leave', '--smp', '2'], {'SMP-EXEC-LEAVE'}, set(), says=r'still held at the wait4 in 5 of 26')
case('leave at 2: NOT-FORCED when sixty rounds open four',
     leave_text(2, lines=leave_lines(2, settles=settle_lines(2, rounds=60, held=(1, 2, 3, 4)))),
     ['--kind', 'leave', '--smp', '2'], set(), {'SMP-EXEC-LEAVE'}, why=r'NOT-FORCED: 4 of 60 exec-settle rounds opened at 2, want 5')
case('leave at 2: more than sixty exec-settle rounds', leave_text(2, lines=leave_lines(2, settles=settle_lines(2, rounds=61))),
     ['--kind', 'leave', '--smp', '2'], set(), {'SMP-EXEC-LEAVE'}, why=r'61 of 20 to 60 exec-settle')
case('leave at 4: the exec-settle rounds stay twenty', leave_text(4, lines=leave_lines(4, settles=settle_lines(4, rounds=21))),
     ['--kind', 'leave', '--smp', '4'], set(), {'SMP-EXEC-LEAVE'}, why=r'21 of 20 exec-settle')
# pax#911: each exec-settle round says where the main thread's looks before go found it (`looks N main0 Z`), so a
# NOT-FORCED says why the rounds did not place it.
case('leave: an exec-settle round that does not say where its looks found the main thread (a probe from before pax#911)',
     leave_text(2, lines=leave_lines(2, settles=settle_lines(2, lkey=False))), ['--kind', 'leave', '--smp', '2'], set(),
     {'SMP-EXEC-LEAVE'}, why=r'exec-settle round 0: no `looks` and `main0` \(the main thread\'s looks before go, and those '
                             r'that found it on CPU 0\), nor in rounds')
case('leave at 2: NOT-FORCED says where the looks found the main thread',
     leave_text(2, lines=leave_lines(2, settles=settle_lines(2, rounds=60, held=(1, 2, 3, 4), looks=lambda r: (70, 69)))),
     ['--kind', 'leave', '--smp', '2'], set(), {'SMP-EXEC-LEAVE'},
     why=r'NOT-FORCED: 4 of 60 .*\(its looks found it on CPU 0 in 4140 of 4200\)')
case('leave green at 2 says where the looks found the main thread', leave_text(2), ['--kind', 'leave', '--smp', '2'],
     {'SMP-EXEC-LEAVE'}, set(), says=r'its looks found it on CPU 0 in 600 of 800; no panic')
case('leave: an exec-settle round that does not say where the main thread was (a probe from before the look)',
     leave_text(4, lines=leave_lines(4, settles=settle_lines(4, mkey=False))), ['--kind', 'leave', '--smp', '4'], set(),
     {'SMP-EXEC-LEAVE'}, why=r'exec-settle round 0: no `main-cpu` \(where the main thread ran at the exec\), nor in rounds')


# --- the share kind (SMP-SHARE): N + 1 threads spin on N processors, each counting its own progress, three rounds of a
# second; each thread's part of a round's progress against the fair 1/(N + 1). A processor that kept one thread while the
# other two took turns on CPU 0 would give that thread 1/2 of the progress and the other two 1/4 each, 0.75 of fair. The
# looks (/proc/pax-cpus after each 10 ms sleep) are said as what they are: samples taken at timer wakes, never where a
# thread lives (a fair boot under KVM at 2 saw one thread opposite the looker in every look while each made a third of
# the progress).
# px166 (11-26): each thread's processor time over the round as well (`round R time I cpu-us U wall-us W`, getrusage(RUSAGE_THREAD)
# at the round's edges): `cpu` gives each thread's part of a processor (default an even N/(N + 1) each), None in the
# list leaves that thread's time line out, and cpu=False leaves every time line out (a probe from before).
def share_lines(n, rounds=3, counts=None, looks=None, procs=None, done=True, cpu=None):
    out = ''
    for r in range(rounds):
        c = counts(r) if counts else [1000000] * (n + 1)
        out += f'SMP-SHARE round {r} threads {len(c)} processors {procs or n} looks 99 ms 1000\n'
        fr = cpu(r) if callable(cpu) else [n / len(c)] * len(c)
        for i, ci in enumerate(c):
            lk = looks(r, i) if looks else [99 // (n + 1)] * n
            out += f'SMP-SHARE round {r} thread {i} count {ci} on ' + ','.join(f'{k}:{v}' for k, v in enumerate(lk)) + '\n'
            if cpu is not False and fr[i] is not None:
                out += f'SMP-SHARE round {r} time {i} cpu-us {int(fr[i] * 1000000)} wall-us 1000000\n'
        for k in range(procs or n):
            out += f'SMP-SHARE round {r} cpu {k} user +100 resched +0\n'
    return out + ('SMP-SHARE done\n' if done else '')


def share_text(n, lines=None, end=True):
    p = proc(n)
    t = head('share') + block('start', p) + active_line(n) + (lines if lines is not None else share_lines(n))
    return t + (block('end', p) + tail() if end else '')


KEPT = dict(counts=lambda r: [2000000, 1000000, 1000000], looks=lambda r, i: [0, 99] if i == 0 else [49, 0],
            cpu=lambda r: [1.0, 0.5, 0.5])
SH2 = ['--kind', 'share', '--smp', '2', '--host-cpus', '2']
case('share at 2 under KVM, a host CPU for each: fair, gated, green', share_text(2), SH2, {'SMP-SHARE'}, set(),
     says=r'^PASS SMP-SHARE smp=2 share: 3 rounds of 3 threads on 2 processors, every thread at least 1.00 of its fair share '
          r'of processor time \(its progress at least 1.00\)')
case('share at 2 under KVM: a processor that keeps one thread while the other two share CPU 0: red',
     share_text(2, lines=share_lines(2, **KEPT)), SH2, set(), {'SMP-SHARE'},
     why=r'round 0: thread 1 had 0.75 of its fair share of processor time \(1/3\), under 0.85 \(its progress 0.75\); '
         r'looks by processor 0:49,1:0')
case('share at 2: the looks are said as samples at timer wakes, by processor, beside the parts',
     share_text(2, lines=share_lines(2, **KEPT)), SH2, set(), {'SMP-SHARE'},
     says=r"^INFO SMP-SHARE smp=2 share: round 0: .* \[1.5, 0.75, 0.75\]; the looks \(samples at timer wakes, one phase of "
          r"the turn, not where a thread lives\) by processor \['0:0,1:99', '0:49,1:0', '0:49,1:0'\]")
case('share at 2 under TCG: printed, not gated', share_text(2, lines=share_lines(2, **KEPT)), SH2, {'SMP-SHARE'}, set(),
     meta=TCG, says=r"^PASS SMP-SHARE smp=2 share: .*0.75 of its fair share of processor time \(printed\).*tcg: not gated")
case('share at 4 on two host CPUs: printed, not gated',
     share_text(4, lines=share_lines(4, counts=lambda r: [2, 2, 2, 1, 1])), ['--kind', 'share', '--smp', '4', '--host-cpus', '2'],
     {'SMP-SHARE'}, set(), says=r'kvm: not gated: 4 processors on 2 host CPUs')
case('share: a thread with no progress is red, gated or not', share_text(2, lines=share_lines(2, counts=lambda r: [5, 0, 5])),
     SH2, set(), {'SMP-SHARE'}, meta=TCG, why=r'round 0: thread 1 made no progress')
case('share: two rounds and no done', share_text(2, lines=share_lines(2, rounds=2, done=False)), SH2, set(), {'SMP-SHARE'},
     why=r'2 of 3 rounds, no `SMP-SHARE done`')
# px166 (11-26): the row holds each thread's part of processor time, not of progress. rec-01a976f6's release UEFI boot
# at 4 on six host threads (three cores) had every processor's ring-3 ticks equal (100-102 a round) and one thread alone
# on a processor that ran 1.6 times as fast as the other three: progress 1.73 for it and 0.80-0.84 for the rest, time
# about 1.25 and 0.94. A floor on progress cannot hold where the processors differ in speed; a floor on time can.
SH4 = ['--kind', 'share', '--smp', '4', '--host-cpus', '6']
FAST = dict(counts=lambda r: [820, 800, 1730, 840, 810], looks=lambda r, i: [0, 0, 0, 0] if i == 2 else [13, 13, 13, 0],
            cpu=lambda r: [0.75, 0.75, 1.0, 0.75, 0.75])
case('share at 4: time even, progress uneven (one processor faster than the rest): green, the progress printed',
     share_text(4, lines=share_lines(4, **FAST)), SH4, {'SMP-SHARE'}, set(),
     says=r'^PASS SMP-SHARE smp=4 share: 3 rounds of 5 threads on 4 processors, every thread at least 0.94 of its fair share '
          r'of processor time \(its progress at least 0.80\);')
case('share at 4: the progress said beside the time, by thread',
     share_text(4, lines=share_lines(4, **FAST)), SH4, {'SMP-SHARE'}, set(),
     says=r"round 0: each thread's part of processor time against the fair 1/5 \[0.94, 0.94, 1.25, 0.94, 0.94\], "
          r"of the progress \[0.82, 0.8, 1.73, 0.84, 0.81\]")
case('share at 4: progress even, three processors keeping a thread each and two threads sharing CPU 0: red at 0.62',
     share_text(4, lines=share_lines(4, cpu=lambda r: [1.0, 1.0, 1.0, 0.5, 0.5])), SH4, set(), {'SMP-SHARE'},
     why=r'round 0: thread 3 had 0.62 of its fair share of processor time \(1/5\), under 0.85 \(its progress 1.00\)')
case('share: no time lines (a probe from before): red, gated or not',
     share_text(2, lines=share_lines(2, cpu=False)), SH2, set(), {'SMP-SHARE'}, meta=TCG,
     why=r'round 0: 0 time lines for 3 threads')
case('share: one thread without its time line: red',
     share_text(2, lines=share_lines(2, cpu=lambda r: [0.667, 0.667, None])), SH2, set(), {'SMP-SHARE'},
     why=r'round 0: 2 time lines for 3 threads')
case('share at 2 where one processor runs threads (stage 1)', share_text(2, lines=share_lines(2, procs=1, counts=lambda r: [1, 1])),
     SH2, set(), {'SMP-SHARE'}, why=r'round 0: 2 threads on 1 processors that run threads, want 3 on 2')


# --- SIG-PROMPT: the sigprompt kind ---------------------------------------------------------------
# A signal raised on one processor is taken at the target thread's next return to ring 3: 20 raises of each of four
# cases, the getppid loop's handler at most 2 calls past the count read as the raise returned, the spinner's within 1 ms
# (timed). sp_lines: `late(case, k)` the calls past (the loop) or the microseconds (the spinner), None for `taken no`;
# `tid`/`sig` change what one sample says.
SP_SIG = {'call thread': 10, 'call process': 12, 'spin thread': 10, 'spin process': 12}


def sp_lines(late=lambda c, k: 1 if c.startswith('call') else 40, samples=20, status='0x0', tid=None, sig=None,
             cases=tuple(SP_SIG), done=True):
    out = ''
    for c in cases:
        for k in range(samples):
            v = late(c, k)
            if v is None:
                out += f'SMP-SIGPROMPT {c} {k} taken no\n'
                continue
            ok_tid = 'no' if tid == (c, k) else 'yes'
            s = sig[1] if sig and sig[0] == (c, k) else SP_SIG[c]
            if c.startswith('call'):
                before = 1000 * k + 5000
                out += f'SMP-SIGPROMPT {c} {k} before {before} after {before + 1} at {before + 1 + v} tid-ok {ok_tid} sig {s}\n'
            else:
                out += f'SMP-SIGPROMPT {c} {k} latency-us {v} tid-ok {ok_tid} sig {s}\n'
    return out + (f'SMP-SIGPROMPT done samples {samples} status {status}\n' if done else '')


def sp_text(n=4, **kw):
    p = proc(n)
    return head('sigprompt') + block('start', p) + active_line(n) + sp_lines(**kw) + block('end', p) + tail()


SPK = ['--kind', 'sigprompt', '--smp', '4', '--host-cpus', '8']
SPR = {'SIG-PROMPT'}
case('sigprompt: every raise taken at the next return: SIG-PROMPT green', sp_text(), SPK, SPR, set(),
     says=r'^PASS SIG-PROMPT smp=4 sigprompt: 20 raises of each, every one taken by the second thread as sent: in the '
          r'getppid loop at most 1 calls past the raise\'s return \(2 allowed\), at the spinner within 40 us \(1000 allowed\)')
case('sigprompt: 2 calls past (the bound): green', sp_text(late=lambda c, k: 2 if c.startswith('call') else 40), SPK, SPR,
     set())
case('sigprompt: 3 calls past in the loop, the process\'s signal: red',
     sp_text(late=lambda c, k: 3 if (c, k) == ('call process', 7) else 1 if c.startswith('call') else 40), SPK, set(), SPR,
     why=r'call process 7: taken at call 12004, 3 past the 12001 read as the raise returned \(12000 before it\), 2 at most')
case('sigprompt: a process\'s signal never taken in the loop (the plant nogroup): red',
     sp_text(late=lambda c, k: None if c == 'call process' else 1 if c.startswith('call') else 40), SPK, set(), SPR,
     why=r'call process 0: no handler ran within a second of the raise')
case('sigprompt: the spinner\'s process signal 1500 us late under KVM: red',
     sp_text(late=lambda c, k: 1500 if (c, k) == ('spin process', 3) else 1 if c.startswith('call') else 40), SPK, set(),
     SPR, why=r'spin process 3: taken 1500 us after the raise, 1000 at most')
case('sigprompt: the spinner 1500 us late under TCG: printed, not gated',
     sp_text(late=lambda c, k: 1500 if c.startswith('spin') else 1), SPK, SPR, set(), meta=TCG,
     says=r'^PASS SIG-PROMPT smp=4 sigprompt: .* at the spinner within 1500 us \(printed: ')
case('sigprompt: the loop 3 calls past under TCG: red still (a count, not a time)',
     sp_text(late=lambda c, k: 3 if (c, k) == ('call thread', 0) else 1 if c.startswith('call') else 40), SPK, set(), SPR,
     meta=TCG, why=r'call thread 0: taken at call 5004, 3 past')
case('sigprompt: the leader took the process\'s signal: red', sp_text(tid=('call process', 2)), SPK, set(), SPR,
     why=r'call process 2: taken by another thread or as another signal')
case('sigprompt: another signal taken: red', sp_text(sig=(('spin thread', 4), 12)), SPK, set(), SPR,
     why=r'spin thread 4: taken by another thread or as another signal')
case('sigprompt: a case cut short: red', sp_text(cases=('call thread', 'call process', 'spin thread')), SPK, set(), SPR,
     why=r'spin process: 0 raises printed of 20')
case('sigprompt: the process ended badly: red', sp_text(status='0x100'), SPK, set(), SPR,
     why=r'the process ended with status 0x100, 0x0 wanted')
case('sigprompt: the probe never finished: red', sp_text(done=False), SPK, set(), SPR, why=r'no `SMP-SIGPROMPT done`')



# --- pax#852: the wake kind ------------------------------------------------------------------------
# SLEEP-TICKS, WAKE-DISPATCHES and URGENT-RESCHED count events (tick boundaries, dispatches, RESCHEDs), so each holds
# under TCG as under KVM. Trunk's shape: a 1 ms sleep crosses 2 boundaries (sleep_until's extra tick), a timed wake
# waits behind the N queued spinners (the tail), and an urgent wake with every processor busy sends no RESCHED. Each
# plant's shape reddens its own row alone.
WAKE3 = {'SLEEP-TICKS', 'WAKE-DISPATCHES', 'URGENT-RESCHED'}


def wake_kline(tid, timed=40, gaps=(40, 0, 0, 0, 0, 0), gmax=None, urgent=40, busy=40, idle=0, disp=4000, tail=None):
    # tail: the line's tail part (kernel/sched's `tail_why` counts), a dict of n, kernel, norate, short, burst, starved
    # and us (least, most); None leaves it out, as before it was said
    reps = (0, 1, 2, 5, 12, 20)
    gsum = sum(r * g for r, g in zip(reps, gaps))
    gmax = max((r for r, g in zip(reps, gaps) if g), default=0) if gmax is None else gmax
    tl = '' if tail is None else (
        f' tail {tail["n"]} kernel {tail.get("kernel", 0)} norate {tail.get("norate", 0)} short {tail.get("short", 0)} '
        f'burst {tail.get("burst", 0)} starved {tail.get("starved", 0)} burst-us {tail.get("us", (0, 0))[0]}-'
        f'{tail.get("us", (0, 0))[1]}' + ('' if 'bonly' not in tail else
        f' burst-only {tail["bonly"]} none {tail.get("none", 0)} urgent-gap-max {tail.get("umax", 0)}'))
    return (f'testwords: wake tid {tid} timed {timed} gap-sum {gsum} gap-max {gmax} gaps 0:{gaps[0]} 1:{gaps[1]} '
            f'2:{gaps[2]} 3-7:{gaps[3]} 8-15:{gaps[4]} 16+:{gaps[5]} urgent {urgent} resched-busy {busy} '
            f'resched-idle {idle} dispatches {disp}{tl}\n')


def tail_gaps(n, k):
    """k timed wakes behind n queued spinners: every gap n (the 3-7 bucket at 4, 16+ at 16)."""
    return (0, 0, 0, k, 0, 0) if n < 8 else (0, 0, 0, 0, 0, k)


WK_GREEN_T = dict(timed=40, gaps=(38, 2, 0, 0, 0, 0), urgent=40, busy=3)
WK_GREEN_F = dict(timed=20, gaps=(20, 0, 0, 0, 0, 0), urgent=20, busy=20)
WK_GREEN_P = dict(timed=0, gaps=(0,) * 6, urgent=40, busy=40)


def wake_text(n, sleep=(0, 20, 0, 0), timeout=None, futex=None, pty=None, spin=None, done=True, kernel=True,
              pty_line='SMP-WAKE phase pty tid 203 rounds 40 read 40 done yes\n'):
    p = proc(n)
    t = head('wake') + 'testwords: pax.smpdebug (a test kernel): lock-ranks checked\n' + block('start', p) + active_line(n)
    least = next((i for i, v in enumerate(sleep) if v), 0)
    t += f'SMP-WAKE sleep rounds 20 ticks 0:{sleep[0]} 1:{sleep[1]} 2:{sleep[2]} 3+:{sleep[3]} min {least}\n'
    k = min(2 * n, 32)
    t += spin if spin is not None else f'SMP-WAKE spinners {k} started {k} processors {n}\n'
    t += (wake_kline(201, **(timeout or WK_GREEN_T)) if kernel else '') + 'SMP-WAKE phase timeout tid 201 rounds 40 slept 40 done yes\n'
    t += (wake_kline(202, **(futex or WK_GREEN_F)) if kernel else '') + 'SMP-WAKE phase futex tid 202 rounds 20 woken 20 done yes\n'
    t += (wake_kline(203, **(pty or WK_GREEN_P)) if kernel else '') + pty_line
    return t + ('SMP-WAKE done\n' + block('end', p) + tail() if done else '')


def wake_trunk(n):
    return dict(sleep=(0, 0, 20, 0), timeout=dict(timed=40, gaps=tail_gaps(n, 40), urgent=0, busy=0),
                futex=dict(timed=20, gaps=tail_gaps(n, 20), urgent=0, busy=0), pty=dict(WK_GREEN_P, busy=0))


def wk(n):
    return ['--kind', 'wake', '--smp', str(n), '--lockled']


for n in (4, 16):
    case(f'wake at {n}: every row green', wake_text(n), wk(n), WAKE3 | {'LOCK-RANK-CLEAN'}, set(),
         says=rf'^PASS WAKE-DISPATCHES smp={n} wake: beside {min(2 * n, 32)} spinners on {n} processors, a thread woken')
    case(f'wake at {n}: trunk (the extra tick, the tail, no RESCHED for a busy processor): all three red',
         wake_text(n, **wake_trunk(n)), wk(n), {'LOCK-RANK-CLEAN'}, WAKE3)
case('wake at 16 under TCG: green (the rows count, they do not time)', wake_text(16), wk(16), WAKE3, set(), meta=TCG)
case('wake at 16, trunk: the tail named by its dispatches', wake_text(16, **wake_trunk(16)), wk(16), set(), WAKE3,
     why=r'timeout: up to 20 dispatches between a timed wake and the woken thread\'s run \(mean 20.0\), want at most 1')
case('wake, trunk: the extra tick named', wake_text(4, **wake_trunk(4)), wk(4), set(), WAKE3,
     why=r'a 1 ms sleep started just after a tick crossed at least 2 tick boundaries, want 1')
case('wake, trunk: no RESCHED for a busy processor named', wake_text(4, **wake_trunk(4)), wk(4), set(), WAKE3,
     why=r'0 RESCHEDs to busy processors for 40 urgent wakes with every processor busy, want exactly one each')
# the plants' shapes, each one break in a green head
case('wake, the plant after_ns (the extra tick back): SLEEP-TICKS alone', wake_text(4, sleep=(0, 0, 20, 0)), wk(4),
     WAKE3 - {'SLEEP-TICKS'}, {'SLEEP-TICKS'})
case('wake, the plant interactive (timed wakes at the tail): WAKE-DISPATCHES alone',
     wake_text(16, timeout=dict(timed=40, gaps=tail_gaps(16, 40), urgent=0, busy=0),
               futex=dict(timed=20, gaps=tail_gaps(16, 20), urgent=0, busy=0)), wk(16),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'})
case('wake, the plant share (no RESCHED for a busy processor): URGENT-RESCHED alone, timed wakes still at the head',
     wake_text(16, timeout=dict(WK_GREEN_T, busy=0), futex=dict(WK_GREEN_F, busy=0), pty=dict(WK_GREEN_P, busy=0)),
     wk(16), WAKE3 - {'URGENT-RESCHED'}, {'URGENT-RESCHED'})
# the rows' own reds
case('wake: a 1 ms sleep that crossed no tick boundary (short against the clock): red', wake_text(4, sleep=(1, 19, 0, 0)),
     wk(4), WAKE3 - {'SLEEP-TICKS'}, {'SLEEP-TICKS'}, why=r'1 1 ms sleeps crossed no tick boundary')
case('wake: one gap of 1 (another urgent thread first) is green', wake_text(4, futex=dict(WK_GREEN_F, gaps=(19, 1, 0, 0, 0, 0))),
     wk(4), WAKE3, set())
case('wake: a gap of 2 is red', wake_text(4, futex=dict(WK_GREEN_F, gaps=(19, 0, 1, 0, 0, 0))), wk(4),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, why=r'futex: up to 2 dispatches')
case('wake: two RESCHEDs for one urgent wake: red', wake_text(4, pty=dict(WK_GREEN_P, busy=80)), wk(4),
     WAKE3 - {'URGENT-RESCHED'}, {'URGENT-RESCHED'}, why=r'80 RESCHEDs to busy processors for 40 urgent wakes')
case('wake: an idle processor in the pty scene: red, named', wake_text(4, pty=dict(WK_GREEN_P, busy=39, idle=1)), wk(4),
     WAKE3 - {'URGENT-RESCHED'}, {'URGENT-RESCHED'}, why=r'1 RESCHEDs for the reader went to an idle processor')
case('wake: too few urgent wakes of the reader: red', wake_text(4, pty=dict(WK_GREEN_P, urgent=9, busy=9)), wk(4),
     WAKE3 - {'URGENT-RESCHED'}, {'URGENT-RESCHED'}, why=r'9 urgent wakes of the reader, want at least 20')
case('wake: too few timed wakes seen: red', wake_text(4, timeout=dict(WK_GREEN_T, timed=5, gaps=(5, 0, 0, 0, 0, 0))),
     wk(4), WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, why=r'timeout: 5 timed wakes and 5 runs after one')
case('wake: the shipped kernel (no counts said): both counted rows red', wake_text(4, kernel=False), wk(4),
     {'SLEEP-TICKS'}, {'WAKE-DISPATCHES', 'URGENT-RESCHED'}, why=r'no `testwords: wake tid 201` line')
case('wake: fewer spinners than 2N: red', wake_text(4, spin='SMP-WAKE spinners 8 started 5 processors 4\n'), wk(4),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, why=r'5 of 8 spinners started on 4 processors, want 8 on 4')
case('wake: the pty refused: red', wake_text(4, pty_line='SMP-WAKE phase pty refused -2\n'), wk(4),
     WAKE3 - {'URGENT-RESCHED'}, {'URGENT-RESCHED'}, why=r'the pty was refused \(-2\)')
case('wake: no done: every row red', wake_text(4, done=False), wk(4), set(), WAKE3, why=r'no `SMP-WAKE done`')
# the tail part (why a timed wake joined the tail, kernel/sched's `tail_why`): printed, never judged, but timed = urgent +
# tail or the test kernel's counts are named
case('wake: the tail part, every wake urgent: green, tail 0 printed',
     wake_text(4, timeout=dict(WK_GREEN_T, tail=dict(n=0)), futex=dict(WK_GREEN_F, tail=dict(n=0))), wk(4), WAKE3, set(),
     says=r'^PASS WAKE-DISPATCHES smp=4 wake: .*timeout: .*urgent 40; tail 0: kernel thread 0, no TSC rate 0, short wait 0, '
          r'burst 0, starved 0;')
case('wake at 16: nine timed wakes at the tail for their runs: red by the gaps, the reasons printed',
     wake_text(16, timeout=dict(timed=40, gaps=(31, 0, 0, 0, 0, 9), urgent=31, busy=0,
                                tail=dict(n=9, burst=9, starved=2, us=(1043, 5210)))), wk(16),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, why=r'timeout: up to 20 dispatches',
     says=r'^INFO WAKE-DISPATCHES smp=16 wake: timeout: .*urgent 31; tail 9: kernel thread 0, no TSC rate 0, short wait 0, '
          r'burst 9 \(runs 1043-5210 us\), starved 2$')
# pax#852, the diagnostic's counts: under TCG at 16 the tail wakes were px131e's bound on a stalled host (14 of 16, now
# counted only when an urgent thread ran in the wait) and two kept by a run of 3 ms of TSC before the wait. Where timed
# bounds are not gated such a burst-only tail is printed, up to a quarter of the phase; placement is gated everywhere
WK_BURST2 = dict(timed=40, gaps=(38, 0, 0, 0, 0, 2), urgent=38, busy=0,
                 tail=dict(n=2, burst=2, us=(2787, 3228), bonly=2, none=0, umax=0))
case('wake at 16 under TCG: two timed wakes kept at the tail by their run alone: printed, not gated',
     wake_text(16, timeout=WK_BURST2), wk(16), WAKE3, set(), meta=TCG,
     says=r'^PASS WAKE-DISPATCHES smp=16 wake: .*timeout: 2 timed wakes kept the tail for their run before the wait '
          r'alone \(2787-3228 us of TSC\), printed, not gated: timed bounds printed, not gated: tcg')
case('wake at 16 under KVM: the same two: red (the run is gated where timed bounds are)',
     wake_text(16, timeout=WK_BURST2), wk(16), WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'},
     why=r'timeout: up to 20 dispatches between a timed wake and the woken thread\'s run')
case('wake at 16 under TCG: two kept at the tail by the starvation bound: red',
     wake_text(16, timeout=dict(WK_BURST2, tail=dict(n=2, starved=2, bonly=0, none=0, umax=0))), wk(16),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, meta=TCG, why=r'timeout: up to 20 dispatches')
case('wake under TCG: an urgent timed wake taken three dispatches late: red',
     wake_text(4, timeout=dict(WK_GREEN_T, gaps=(37, 2, 0, 1, 0, 0), tail=dict(n=0, bonly=0, none=0, umax=5))), wk(4),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, meta=TCG,
     why=r'timeout: a timed wake that joined urgent waited 5 dispatches, want at most 1')
case('wake under TCG: the plant interactive\'s shape (every timed wake at the tail, no reason named): red',
     wake_text(16, timeout=dict(timed=40, gaps=tail_gaps(16, 40), urgent=0, busy=0,
                                tail=dict(n=40, bonly=0, none=40, umax=0)),
               futex=dict(timed=20, gaps=tail_gaps(16, 20), urgent=0, busy=0, tail=dict(n=20, bonly=0, none=20, umax=0))),
     wk(16), WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, meta=TCG,
     why=r'timeout: 40 timed wakes joined the tail with no reason')
case('wake under KVM on 4 host CPUs: more than a quarter kept at the tail by their run alone: red, named',
     wake_text(16, timeout=dict(timed=40, gaps=(28, 0, 0, 0, 0, 12), urgent=28, busy=0,
                                tail=dict(n=12, burst=12, us=(1100, 9000), bonly=12, none=0, umax=0))),
     wk(16) + ['--host-cpus', '4'], WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'},
     why=r'\(12 kept the tail for their run alone: more than a quarter of 40\)')
# under TCG the guest's TSC follows the host's clock while it emulates: a run before the wait reads 1 ms or more for a
# short kernel path, so a tail wake kept by that alone is printed without a cap, as long as the credit was granted to
# some timed wake of the phase; every other reason stays red there (hosted, the train's top: 10 of 20 at 4, runs of
# 1.4 to 1.5 ms of TSC)
case('wake at 4 under TCG: half the futex wakes kept for their run alone: printed, not capped',
     wake_text(4, futex=dict(timed=20, gaps=(10, 0, 0, 10, 0, 0), urgent=10, busy=10,
                             tail=dict(n=10, burst=10, us=(1368, 1541), bonly=10, none=0, umax=0))), wk(4), WAKE3, set(),
     meta=TCG, says=r'^INFO WAKE-DISPATCHES smp=4 wake: TSC-only exemptions 10 \(timeout 0, futex 10\); printed, not '
                    r'capped while some timed wake joins urgent: timed bounds printed, not gated: tcg$')
case('wake at 4 under TCG: every futex wake kept for its run alone (the credit never granted): red',
     wake_text(4, futex=dict(timed=20, gaps=(0, 0, 0, 20, 0, 0), urgent=0, busy=0,
                             tail=dict(n=20, burst=20, us=(1368, 1541), bonly=20, none=0, umax=0))), wk(4),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, meta=TCG,
     why=r'futex: up to 5 dispatches .*\(all 20 kept the tail for their run alone: no timed wake joined urgent')
case('wake at 4 under TCG: a starved tail among those kept for their run: red (the bound is never excused)',
     wake_text(4, futex=dict(timed=20, gaps=(17, 0, 0, 3, 0, 0), urgent=17, busy=17,
                             tail=dict(n=3, burst=2, starved=1, us=(1368, 1541), bonly=2, none=0, umax=0))), wk(4),
     WAKE3 - {'WAKE-DISPATCHES'}, {'WAKE-DISPATCHES'}, meta=TCG, why=r'futex: up to 5 dispatches')
# every wake boot says how much the TSC-only allowance absorbed: 0 and none allowed where timed bounds are gated
case('wake at 16 under TCG: the two exemptions counted',
     wake_text(16, timeout=WK_BURST2), wk(16), WAKE3, set(), meta=TCG,
     says=r'^INFO WAKE-DISPATCHES smp=16 wake: TSC-only exemptions 2 \(timeout 2, futex 0\); printed, not capped while '
          r'some timed wake joins urgent: timed bounds printed, not gated: tcg$')
case('wake at 4 under KVM: no exemption, none allowed',
     wake_text(4, timeout=dict(WK_GREEN_T, tail=dict(n=0, bonly=0, none=0, umax=0))), wk(4), WAKE3, set(),
     says=r'^INFO WAKE-DISPATCHES smp=4 wake: TSC-only exemptions 0 \(timeout 0, futex 0\); none allowed: timed bounds '
          r'gated$')
case('wake at 16 under KVM on 4 host CPUs: timed bounds not gated, the two exemptions counted',
     wake_text(16, timeout=WK_BURST2), wk(16) + ['--host-cpus', '4'], WAKE3, set(),
     says=r'^INFO WAKE-DISPATCHES smp=16 wake: TSC-only exemptions 2 \(timeout 2, futex 0\); allowed up to a quarter of '
          r'a phase: timed bounds printed, not gated: 16 processors on 4 host CPUs$')
case('wake: timed wakes neither urgent nor at the tail: red, the counts named',
     wake_text(4, futex=dict(WK_GREEN_F, tail=dict(n=2, short=2))), wk(4), WAKE3 - {'WAKE-DISPATCHES'},
     {'WAKE-DISPATCHES'}, why=r"futex: 20 timed wakes, 20 urgent and 2 at the tail: the test kernel's counts disagree")


# --- SMP-BUILD -------------------------------------------------------------------------------------
EXPECTED = {'pack-8ae042682afb5156b4b5a80bc241260795144d29.pack': '8ae042682afb5156b4b5a80bc241260795144d29',
            'pack-8ae042682afb5156b4b5a80bc241260795144d29.idx': 'c219e2f6ef55933c2050bc2356210dff1d746e4b'}


def build_text(active, wrong=False):
    t = f'BENCH TSC-HZ 3000000000\nBENCH ACTIVE {active}\n'
    for r in range(3):
        for j in (1, 4):
            t += f'BENCH BEGIN round={r} jobs={j}\nBENCH END round={r} jobs={j} user_us=1 sys_us=1 maxrss_kib=44136 guest_wall_us=203000\n'
            for k in range(j):
                for name, d in EXPECTED.items():
                    t += f'OUTPUT /bench/r{r}-j{j}-{k} {name} trailer-sha1={"0" * 40 if wrong and r == 2 else d}\n'
    return t + f'BENCH ACTIVE {active}\nBENCH DONE\nhalt\n'


def times(one, four):
    return json.dumps([[r, 1, one + r * 0.01] for r in range(3)] + [[r, 4, four + r * 0.01] for r in range(3)])


ba = ['--kind', 'build', '--smp', '4', '--expected', 'expected.json']
case('build at 4, gated, 1.3x under KVM', build_text(4), ba + ['--scaling', 'gate'], {'SMP-BUILD'}, set(),
     files={'times': times(0.203, 0.264)})
case('build at 4, gated, 1.9x under KVM', build_text(4), ba + ['--scaling', 'gate'], set(), {'SMP-BUILD'},
     files={'times': times(0.203, 0.386)})
case('build at 4, reported, 1.9x', build_text(4), ba + ['--scaling', 'report'], {'SMP-BUILD'}, set(),
     files={'times': times(0.203, 0.386)})
case('build at 4, gated under TCG', build_text(4), ba + ['--scaling', 'gate'], set(), {'SMP-BUILD'}, meta=TCG,
     files={'times': times(0.203, 0.264)})
case('build at stage 1: one processor runs the jobs', build_text(1), ba + ['--scaling', 'report'], set(), {'SMP-BUILD'},
     files={'times': times(0.203, 0.876)})
case('build at 4, gated, on 2 host CPUs', build_text(4), ba + ['--scaling', 'gate', '--host-cpus', '2'], set(), {'SMP-BUILD'},
     files={'times': times(0.203, 0.264)})
case('build at 1: the figures alone', build_text(1), ['--kind', 'build', '--smp', '1', '--expected', 'expected.json'],
     {'SMP-BUILD'}, set(), files={'times': times(0.203, 0.876)})
case('build with an output not the oracle\'s', build_text(4, wrong=True), ba + ['--scaling', 'report'], set(), {'SMP-BUILD'},
     files={'times': times(0.203, 0.264)})
# pax#735: a test kernel's one console line printed between two of bench's writes of one OUTPUT line (a record's
# 4-processor build log, lines 6639-6640): the 30th output whole in the guest, split on the transcript; the row names
# the line, not only the count
TORN = ('OUTPUT /bench/r0-j4-2 pack-8ae042682afb5156b4b5a80bc241260795144d29.pack trailer-sha1=testwords: the TSC runs '
        'at 3609501379 Hz against kernel/clock over 1004 ms (a test kernel): the known hold is timed at it\n'
        '8ae042682afb5156b4b5a80bc241260795144d29\n')
case('build with an OUTPUT line split by a kernel console line (pax#735)',
     build_text(4).replace('OUTPUT /bench/r0-j4-2 pack-8ae042682afb5156b4b5a80bc241260795144d29.pack trailer-sha1='
                           '8ae042682afb5156b4b5a80bc241260795144d29\n', TORN, 1),
     ba + ['--scaling', 'report'], set(), {'SMP-BUILD'}, files={'times': times(0.203, 0.264)},
     why=r"OUTPUT line\(s\) not whole.*trailer-sha1=testwords: the TSC runs at")

# --- px166 (stage 3, the lock's ledger): the ledger kind, the build batches' snapshots, SMP-BUILD-COST ---------------
# /proc/pax-klock as a test kernel writes it: the TSC at the read; per processor its spin, fresh acquisitions, contended
# ones, hold cycles, holds closed and longest hold with its key; per key its holds' cycles and count, the switched and
# kernel-thread holds' cycles, its entries' spin, and its longest hold since the boot. HZ is the probe's TSC rate
# (head()'s 3 GHz).
HZ = 3000000000


def klock(tsc, cpus, keys):
    t = f'klock-ledger tsc {tsc}\n'
    for i, c in enumerate(cpus):
        t += (f'cpu {i} spin {c["spin"]} fresh {c["fresh"]} contended {c.get("cont", 0)} hold {c["hold"]} closed '
              f'{c["closed"]} longest {c.get("longest", 0)} key {c.get("lkey", "boot")}'
              # stage 3a, unit 2: the longest single wait since the boot, where the kernel writes it
              + (f' longwait {c["longwait"]}' if 'longwait' in c else '') + '\n')
    for name, k in keys.items():
        # the kernel's line: a key's holds (cycles, count), its entries' spin (cycles, takes), its longest hold
        # (cycles, since the boot; 400000 unless given), then the cycles of the switched and kernel-thread holds among
        # them, said only when either is not 0 (the page holds every key's line so)
        pl, sw, kt, sp = k[:4]
        lg = k[4] if len(k) > 4 else 400000
        t += (f'key {name} hold {pl[0] + sw[0] + kt[0]} {pl[1] + sw[1] + kt[1]} spin {sp[0]} {sp[1]} longest {lg}'
              + (f' switched {sw[0]} kthread {kt[0]}' if sw[0] or kt[0] else '') + '\n')
    return t


def ledger_snaps(n, secs=3.0, reader=(0, 1), spin=0.33, hold=0.15, test=(3, 0.020), drop=None, extra=0, kth=0.0,
                 c0=None):
    # two reads `secs` apart: each processor spins `spin` of the window and holds `hold` of it; the holds split over
    # keys (sys:1 half, trap:14 a third, vec:32 the rest less the known hold `test` = (count, seconds each)); `reader`
    # names the processor each read ran on (its own hold open); `drop` = (cpu, k) closes k fewer holds there at the
    # second read; `extra` adds that many cycles to the keys' holds at the second read (they no longer sum); `kth` the
    # part of vec:32's hold cycles a kernel thread ran in; `c0` = (seconds, key) CPU 0's longest hold
    w = int(secs * HZ)
    snaps = []
    for r in (0, 1):
        tsc = 10 ** 9 + r * w
        cpus = []
        for i in range(n):
            fresh = 1000 + r * 50000
            closed = fresh - (1 if i == reader[r] else 0) - (drop[1] if drop and r == 1 and i == drop[0] else 0)
            cpus.append(dict(spin=int(r * spin * w), fresh=fresh, cont=r * 9000, hold=int(r * hold * w), closed=closed,
                             longest=int(test[1] * HZ * 1.02) if (i == 0 and test[0]) else 400000,
                             lkey='test' if (i == 0 and test[0]) else 'sys:1'))
            if i == 0 and c0:
                cpus[0].update(longest=int(c0[0] * HZ), lkey=c0[1])
        tot = sum(c['hold'] for c in cpus)
        tc = int(r * test[0] * test[1] * HZ)
        # the counts: every hold closed in the window under one key (the processors close 50000 each)
        keys = {'sys:1': ((tot // 2, r * 25000 * n), (0, 0), (0, 0), (int(r * spin * w * n * 0.6), r * 25000 * n)),
                'trap:14': ((tot // 3, r * 15000 * n), (0, 0), (0, 0), (int(r * spin * w * n * 0.4), r * 15000 * n)),
                'vec:32': ((int((tot - tot // 2 - tot // 3 - tc) * (1 - kth)) + (extra if r else 0), r * (10000 * n - test[0])),
                           (0, 0), (int((tot - tot // 2 - tot // 3 - tc) * kth), 0), (0, 0))}
        if test[0]:
            keys['test'] = ((tc, r * test[0]), (0, 0), (0, 0), (0, 0), int(test[1] * HZ * 1.02))
        snaps.append(klock(tsc, cpus, keys))
    return snaps


def ledger_text(n, snaps=None, secs=3.0, done=True, reads=2, **kw):
    p = proc(n)
    snaps = snaps or ledger_snaps(n, secs=secs, **kw)
    t = head('ledger') + block('start', p) + active_line(n)
    for r in range(reads):
        t += f'SMP-LEDGER read {r} begin\n{snaps[r]}SMP-LEDGER read {r} end\n'
        if r == 0:
            t += f'SMP-LEDGER load workers {n} ms {int(secs * 1000)}\n'
    t += 'SMP-LEDGER done\n' if done else ''
    return t + block('end', p) + tail()


LG4 = ['--kind', 'ledger', '--smp', '4', '--host-cpus', '6']
LG2 = ['--kind', 'ledger', '--smp', '2', '--host-cpus', '6']
LEDGER3 = {'KLOCK-LEDGER', 'KLOCK-WAIT', 'KLOCK-HOLDS'}
case('ledger at 4: closure, exclusion and the known hold: green, the spin and the holds printed', ledger_text(4), LG4,
     LEDGER3, set(), says=r'^PASS KLOCK-LEDGER smp=4 ledger: \(a\) every hold closed but the reader\'s own; \(b\) the '
     r'processors held the lock 0\.60 of the 3000 ms window; \(c\) the known hold 3 times, 20\.0 ms each')
case('ledger at 2: green', ledger_text(2), LG2, LEDGER3, set())
case('ledger: the spin printed by processor', ledger_text(4), LG4, LEDGER3, set(),
     says=r"^PASS KLOCK-WAIT smp=4 ledger: spin over the window's wall by processor \[33\.0, 33\.0, 33\.0, 33\.0\]% \(printed\)")
case('ledger: the holds printed by key, the largest first', ledger_text(4), LG4, LEDGER3, set(),
     says=r'^PASS KLOCK-HOLDS smp=4 ledger: .*sys:1 0\.50 of the holds')
case('ledger: a key\'s kernel-thread part, said after its longest hold, printed', ledger_text(4, kth=0.5), LG4, LEDGER3,
     set(), says=r'^PASS KLOCK-HOLDS smp=4 ledger: .*vec:32 0\.\d\d of the holds, \d+ at [0-9.]+ us, longest since the boot '
                 r'0\.13 ms, kthread 0\.50')
case('ledger: each key\'s longest hold printed beside its share, count and mean', ledger_text(4), LG4, LEDGER3, set(),
     says=r'^PASS KLOCK-HOLDS smp=4 ledger: .*sys:1 0\.50 of the holds, 100000 at [0-9.]+ us, longest since the boot '
          r'0\.13 ms;.*test 0\.\d\d of the holds, 3 at 20000\.0 us, longest since the boot 20\.40 ms')
case('ledger: the shipped kernel\'s line, no ledger: red', ledger_text(4, snaps=['klock-ledger: not a test kernel\n'] * 2),
     LG4, set(), {'KLOCK-LEDGER'}, why=r'no ledger in /proc/pax-klock')
case('ledger: a processor closes fewer holds than it took: red by (a)', ledger_text(4, drop=(2, 40000)), LG4,
     {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'}, why=r'\(a\) closure: read 1: cpu 2 took 51000 and closed 11000')
case('ledger: the keys\' holds do not sum to the processors\': red by (a)', ledger_text(4, extra=5000000), LG4,
     {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'}, why=r"\(a\) closure: the keys' holds .* the processors' ")
case('ledger: the processors held the lock longer than the window: red by (b)', ledger_text(4, hold=0.30), LG4,
     {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'}, why=r'\(b\) exclusion: the processors held the lock 1\.20 of the window')
case('ledger: no known hold counted: red by (c)', ledger_text(4, test=(0, 0.020)), LG4,
     {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'}, why=r'\(c\) the known hold: 0 of 2-4')
case('ledger: the known hold counted short (15 ms) under KVM: red by (c)', ledger_text(4, test=(3, 0.015)), LG4,
     {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'}, why=r'\(c\) the known hold: 3 of 2-4, 15\.0 ms each \(want 19\.0-21\.0\)')
case('ledger: the known hold counted short under TCG: printed, (a) and (b) still held', ledger_text(4, test=(3, 0.015)),
     LG4, LEDGER3, set(), meta=TCG, says=r'^PASS KLOCK-LEDGER smp=4 ledger: .*15\.0 ms each \(printed: tcg\)')
case('ledger: CPU 0\'s longest hold kmain\'s first (`boot`, 320 ms), which the longest must leave out: red by (c)',
     ledger_text(4, c0=(0.320, 'boot')), LG4, {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'},
     why=r"\(c\) cpu 0's longest hold is kmain's first \(`boot`, 320\.0 ms\)")
case('ledger: CPU 0\'s longest a system call\'s 30 ms, past the known hold: green', ledger_text(4, c0=(0.030, 'sys:9')),
     LG4, LEDGER3, set())
# KLOCK-LEDGER (c), stage 3a, unit 2: the test kernel times the known hold at its own TSC rate, measured at the boot
# against the HPET, and says it (`klock-ledger hz H`); the `test` key says its shortest hold. (c) then gates the count and
# the SHORTEST hold within 19.0-21.0 ms at that rate (a host's stall only lengthens a hold); the longest is printed. A
# probe whose own rate came out 2.6 % low (a busy host) no longer moves it.
def khz(snaps, shortest_ms, hz=HZ):
    out = []
    for x in snaps:
        x = re.sub(r'^(klock-ledger tsc \d+)$', rf'\1\nklock-ledger hz {hz}', x, flags=re.M)
        x = re.sub(r'^(key test hold \d+ \d+ spin \d+ \d+ longest \d+)', rf'\1 shortest {int(shortest_ms * HZ / 1000)}', x,
                   flags=re.M)
        out.append(x)
    return out


case('ledger: the known hold at the kernel\'s own rate, the shortest within the band: green', ledger_text(
     4, snaps=khz(ledger_snaps(4), 20.0)), LG4, LEDGER3, set(),
     says=r'^PASS KLOCK-LEDGER smp=4 ledger: .*\(c\) the known hold 3 times, the shortest 20\.0 ms at the kernel\'s '
          r'3\.000 GHz, the longest 20\.4 ms')
case('ledger: the probe\'s rate 2.6 % low (a busy host): the kernel\'s rate used, still green', ledger_text(
     4, snaps=khz(ledger_snaps(4), 20.0)).replace('SMP-PROBE tsc-hz 3000000000', 'SMP-PROBE tsc-hz 2922000000'), LG4,
     LEDGER3, set(), says=r'\(c\) the known hold 3 times, the shortest 20\.0 ms at the kernel\'s 3\.000 GHz')
case('ledger: a ledger that under-counts the known hold (the shortest 18.0 ms): red by (c)', ledger_text(
     4, snaps=khz(ledger_snaps(4), 18.0)), LG4, {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'},
     why=r'\(c\) the known hold: the shortest 18\.0 ms \(want 19\.0-21\.0 at the kernel\'s 3\.000 GHz\)')
case('ledger: a ledger that over-counts the known hold (the shortest 21.5 ms): red by (c)', ledger_text(
     4, snaps=khz(ledger_snaps(4), 21.5)), LG4, {'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'KLOCK-LEDGER'},
     why=r'\(c\) the known hold: the shortest 21\.5 ms \(want 19\.0-21\.0 at the kernel\'s 3\.000 GHz\)')
case('ledger: one read and no done: red', ledger_text(4, reads=1, done=False), LG4, set(), {'KLOCK-LEDGER'},
     why=r'1 of 2 reads of /proc/pax-klock, no `SMP-LEDGER done`')

# --- px166 (stage 3a, unit 1): lock ranks under pax.smpdebug, and the ledger per lock word ---------------------------
# The test build's lockled counts every kernel/sync word's acquisitions per processor and, with `pax.smpdebug`, checks
# their ranks. /proc/pax-klock gains `lock-ranks checked|off` and one line per word and processor that took it:
# `lock WORD cpu C took N gave G contended K spin S hold H longest L`. The suite passes --lockled to the test-built
# kinds, whose boots all have `pax.smpdebug`: each says `lock-ranks checked` at its start and names no LOCK-RANK
# (LOCK-RANK-CLEAN); in the ledger kind every word is given back as often as taken at each read (KLOCK-LEDGER (d)) and
# each word's spin is printed (LOCK-WAIT). The rank kind adds `pax.rankflip`: CPU 0's tick takes console and then net,
# out of order, once; the next fresh take of the kernel lock names it and panics (LOCK-RANK).
SMPDEBUG = 'testwords: pax.smpdebug (a test kernel): lock-ranks checked\n'
RANKFLIP = 'testwords: pax.rankflip (a test kernel): CPU 0 takes console and then net once, a second after its ticks begin\n'
FLIPPED = 'testwords: LOCK-RANK cpu 0 took net (rank 15) holding console (rank 20)\n'
RANKPANIC = 'PANIC lock rank: a word taken out of order, cpu  0x0000000000000000\n'


def lock_lines(n, r, secs=3.0, words=('console',), short=None, spin=0.0, cont=0, ranks='checked'):
    # the lock ledger at read r: each processor took each word 100 + 400 r times and gave it back as often (`short` =
    # (read, cpu, k): k fewer given back there), spun `spin` of the window and was contended `cont` times by read 1
    w = int(secs * HZ)
    t = f'lock-ranks {ranks}\n'
    for word in words:
        for i in range(n):
            took = 100 + 400 * r
            gave = took - (short[2] if short and short[0] == r and short[1] == i else 0)
            t += (f'lock {word} cpu {i} took {took} gave {gave} contended {r * cont} spin {int(r * spin * w)} '
                  f'hold {int(r * 0.001 * w)} longest 30000\n')
    return t


def lock_snaps(n, **kw):
    return [s + lock_lines(n, r, **kw) for r, s in enumerate(ledger_snaps(n))]


LK4 = LG4 + ['--lockled']
LOCKS = LEDGER3 | {'LOCK-WAIT', 'LOCK-RANK-CLEAN'}
case('lock ledger at 4: every word given back as often as taken, ranks checked: green', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps(4)), LK4, LOCKS, set(),
     says=r'^PASS KLOCK-LEDGER smp=4 ledger: .*; \(d\) every word given back as often as taken \(1 word, 4 processors\)')
case('lock ledger: each word\'s spin over the window, contended and taken, printed', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps(4)), LK4, LOCKS, set(),
     says=r'^PASS LOCK-WAIT smp=4 ledger: console spin 0\.00% of the window, 0 contended, 1600 taken \(printed\)')
case('lock ledger: a contended word is printed, never gated here', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps(4, spin=0.02, cont=5)), LK4, LOCKS, set(),
     says=r'^PASS LOCK-WAIT smp=4 ledger: console spin 8\.00% of the window, 20 contended, 1600 taken \(printed\)')
case('lock ledger: a word not given back at a read: red by (d)', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps(4, short=(1, 2, 1))), LK4, LOCKS - {'KLOCK-LEDGER'}, {'KLOCK-LEDGER'},
     why=r'\(d\) a word not given back: read 1: console cpu 2 took 500 and gave 499')
case('lock ledger: none in /proc/pax-klock where the test build should have it: red by (d)', SMPDEBUG + ledger_text(4),
     LK4, LOCKS - {'KLOCK-LEDGER', 'LOCK-WAIT'}, {'KLOCK-LEDGER'}, why=r'\(d\) no lock ledger in /proc/pax-klock')
case('lock ledger: the ranks off in /proc/pax-klock: red by (d)', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps(4, ranks='off')), LK4, LOCKS - {'KLOCK-LEDGER'}, {'KLOCK-LEDGER'},
     why=r'\(d\) /proc/pax-klock says `lock-ranks off`')
case('ledger with the lock ledger: no `lock-ranks checked` at the start: LOCK-RANK-CLEAN red', ledger_text(
     4, snaps=lock_snaps(4)), LK4, LOCKS - {'LOCK-RANK-CLEAN'}, {'LOCK-RANK-CLEAN'},
     why=r'no `testwords: pax\.smpdebug \(a test kernel\): lock-ranks checked` line')
case('ledger: a LOCK-RANK named in a boot that should have none: red', SMPDEBUG +
     'testwords: LOCK-RANK cpu 1 took console (rank 20) holding heap (rank 21)\n' + ledger_text(4, snaps=lock_snaps(4)),
     LK4, LOCKS - {'LOCK-RANK-CLEAN'}, {'LOCK-RANK-CLEAN'},
     why=r'a LOCK-RANK line: testwords: LOCK-RANK cpu 1 took console \(rank 20\) holding heap \(rank 21\)')
case('ledger without --lockled: the lock ledger not asked (a checkout before it)', ledger_text(4), LG4, LEDGER3, set())


# --- stage 3a, unit 2: the ledger's contended count, the slow takes and the longest single wait ----------------------
# A take is contended when its first look found the word held or its first exchange failed (`spun` > 0 in kernel/sync's
# hook); a take over 10,000 cycles with neither is slow (the host took the processor between the two reads, not a
# wait). Each word and processor also keeps its longest single wait, and `lockall` lines sum each word over the
# processors first (the page holds them at any count; the per-processor lines follow while they fit). The kernel
# lock's cpu lines gain the longest single wait too.
def lock_lines2(n, r, secs=3.0, words=('console',), spin=0.0, cont=0, slow=0, longwait=30000, lwcpu=2, short=None,
                percpu=True, who=None, mmcall=None, mmspin=None, mmoff=None):
    # stage 3a, unit 2 (§13 (b), the holder's call word): `who` = (the waiter's call, the holder's processor, its call
    # or None) on the mm line's longest wait; `mmcall` = {key: (cycles, holds)}, the mm class's holds by the holder's
    # call, at the second read (0 at the first)
    w = int(secs * HZ)
    t = 'lock-ranks checked\n'
    for word in words:
        took = (100 + 400 * r) * n
        gave = took - (short[2] if short and short[0] == r else 0)
        t += (f'lockall {word} took {took} gave {gave} contended {r * cont * n} slow {r * slow * n} '
              f'spin {int(r * spin * w) * n} hold {int(r * 0.001 * w) * n} longest 30000 longwait {longwait} '
              f'cpu {lwcpu}' + (f' in {who[0]} holder {who[1]}' + (f' {who[2]}' if who[2] else '')
                                if who and word == 'mm' else '') + '\n')
    for k, (cy, hn) in (mmcall or {}).items():
        t += f'mmcall {k} hold {r * cy} {r * hn}\n'
    # amendment 11: the mm class's spin under the kernel lock by the waiter's call (`mmspin` = (memory calls, other) as
    # parts of the window, by the second read), and the memory calls' entries' waits off the lock (`mmoff`)
    if mmspin is not None:
        # Fixture order is memory-entry, other, fault, exec; the last two default to zero.
        fe = (tuple(mmspin) + (0.0, 0.0))[2:4]
        t += (f'mmspin mem {int(r * mmspin[0] * w)} fault {int(r * fe[0] * w)} exec {int(r * fe[1] * w)} '
              f'other {int(r * mmspin[1] * w)}\n')
    t += 'mmobserver nonmem 0 active 0\n'
    if mmoff is not None:
        o = dict(waits=0, cycles=0, longest=0, rounds=0, fallbacks=0)
        o.update(mmoff)
        t += (f'mmoff waits {r * o["waits"]} cycles {r * o["cycles"]} longest {o["longest"] if r else 0} '
              f'rounds {o["rounds"] if r else 0} fallbacks {r * o["fallbacks"]}'
              # amendment 12: the entries refused after a wait and those that took another word, where given
              + (f' refused {r * o["refused"]} moved {r * o["moved"]}' if 'refused' in o else '')
              # amendment 13: the entries served at each round, the tries after a wait not served, the deferrals to a
              # reservation and the stale reservations healed, where given
              + (' served ' + ' '.join(str(r * x) for x in o['served']) + f' lost {r * o["lost"]} deferred '
                 f'{r * o["deferred"]} healed {r * o["healed"]}' if o.get('served') is not None else '') + '\n')
    if percpu:
        for word in words:
            for i in range(n):
                took = 100 + 400 * r
                gave = took - (short[2] if short and short[0] == r and short[1] == i else 0)
                t += (f'lock {word} cpu {i} took {took} gave {gave} contended {r * cont} spin {int(r * spin * w)} '
                      f'hold {int(r * 0.001 * w)} longest 30000 slow {r * slow} '
                      f'longwait {longwait if i == lwcpu else 3000}\n')
    return t


def lock_snaps2(n, lw=None, **kw):
    snaps = ledger_snaps(n)
    if lw is not None:  # the kernel lock's longest single wait on cpu lw[0], lw[1] cycles, in the second read; lw[2]:
        # stage 3a, unit 2 (§13 (b)), the line's ` in KEY holder H[ KEY]` tail
        snaps[1] = re.sub(rf'^(cpu {lw[0]} .* key \S+)$', rf'\1 longwait {lw[1]}' + (lw[2] if len(lw) > 2 else ''),
                          snaps[1], flags=re.M)
    return [s + lock_lines2(n, r, **kw) for r, s in enumerate(snaps)]


case('lock ledger, unit 2: contended, slow and the longest single wait printed', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps2(4, spin=0.02, cont=5, slow=1)), LK4, LOCKS, set(),
     says=r'^PASS LOCK-WAIT smp=4 ledger: console spin 8\.00% of the window, 20 contended, 4 slow, 1600 taken, '
          r'longest single wait 10\.0 us \(cpu 2\) \(printed\)')
case('lock ledger, unit 2: the per-processor lines left out by the page, said; (d) on the sums',
     SMPDEBUG + ledger_text(4, snaps=[x.replace('lock-ranks checked\n', 'lock-ranks checked\n') + 'lock-cpus left out\n'
                                      for x in lock_snaps2(4, percpu=False)]), LK4, LOCKS, set(),
     says=r'^PASS KLOCK-LEDGER smp=4 ledger: .*\(d\) every word given back as often as taken \(1 word, 4 processors; '
          r'the sums: the per-processor lines left out by the page\)')
case('lock ledger, unit 2: the lockall lines alone (the page held no per-processor line): the same figures, green',
     SMPDEBUG + ledger_text(4, snaps=lock_snaps2(4, spin=0.02, cont=5, slow=1, percpu=False)), LK4, LOCKS, set(),
     says=r'^PASS LOCK-WAIT smp=4 ledger: console spin 8\.00% of the window, 20 contended, 4 slow, 1600 taken')
case('lock ledger, unit 2: a word not given back in the lockall sum: red by (d)', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps2(4, short=(1, 2, 1), percpu=False)), LK4, LOCKS - {'KLOCK-LEDGER'}, {'KLOCK-LEDGER'},
     why=r'\(d\) a word not given back: read 1: console took 2000 and gave 1999')
# Stage 3a, unit 2 (§13 (b), the holder's call word): a longest wait is said with the call it was made in and its
# holder's processor and call, where the kernel writes them (the mm line's from kernel/tlb's spin, the kernel lock's
# from its holder as the wait began); a holder whose hold had closed is named without a call
case('lock ledger, unit 2: the mm word\'s longest wait names the waiter\'s call and the holder\'s', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps2(4, words=('console', 'mm'), who=('sys:12', 0, 'sys:11'))), LK4, LOCKS, set(),
     says=r'^PASS LOCK-WAIT smp=4 ledger: .*; mm spin .*, longest single wait 10\.0 us \(cpu 2, in sys:12; the holder cpu 0 '
          r'in sys:11\)')
case('lock ledger, unit 2: the mm word\'s holder seen with its hold closed: the holder alone', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps2(4, words=('console', 'mm'), who=('sys:12', 0, None))), LK4, LOCKS, set(),
     says=r'^PASS LOCK-WAIT smp=4 ledger: .*; mm spin .*, longest single wait 10\.0 us \(cpu 2, in sys:12; the holder cpu 0\)')
case('lock ledger, unit 2: the kernel lock\'s longest wait names the waiter\'s call and the holder\'s',
     SMPDEBUG + ledger_text(4, snaps=lock_snaps2(4, lw=(3, 45000, ' in sys:9 holder 1 sys:12'))), LK4, LOCKS, set(),
     says=r'^PASS KLOCK-WAIT smp=4 ledger: .*longest single wait since the boot 15\.0 us \(cpu 3, in sys:9; the holder cpu 1 '
          r'in sys:12\)')
case('ledger, unit 2: the kernel lock\'s longest single wait printed with KLOCK-WAIT', SMPDEBUG + ledger_text(
     4, snaps=lock_snaps2(4, lw=(3, 45000))), LK4, LOCKS, set(),
     says=r"^PASS KLOCK-WAIT smp=4 ledger: spin over the window's wall by processor \[33\.0, 33\.0, 33\.0, 33\.0\]%; longest single "
          r'wait since the boot 15\.0 us \(cpu 3\) \(printed\)')
for n in (2, 4):
    case(f'leave at {n} with the ranks checked: LOCK-RANK-CLEAN green', SMPDEBUG + leave_text(n),
         ['--kind', 'leave', '--smp', str(n), '--lockled'], {'SMP-EXEC-LEAVE', 'LOCK-RANK-CLEAN'}, set())
case('panic with the ranks checked: the test panic is no LOCK-RANK', SMPDEBUG + head('spin') + P1,
     ['--kind', 'panic', '--smp', '4', '--lockled'], {'SMP-PANIC-STOP', 'LOCK-RANK-CLEAN'}, set(), dumps=[halted] * 3)
case('panic without `lock-ranks checked`: LOCK-RANK-CLEAN red', head('spin') + P1,
     ['--kind', 'panic', '--smp', '4', '--lockled'], {'SMP-PANIC-STOP'}, {'LOCK-RANK-CLEAN'}, dumps=[halted] * 3)
RK = ['--kind', 'rank', '--smp', '2']
case('rank: the flip named and the panic after it: green', SMPDEBUG + RANKFLIP + head('stress') + FLIPPED + RANKPANIC,
     RK, {'LOCK-RANK'}, set(),
     says=r'^PASS LOCK-RANK smp=2 rank: `pax\.rankflip` named: cpu 0 took net \(rank 15\) holding console \(rank 20\), '
          r'then the panic')
case('rank: no LOCK-RANK line, the boot ran to its end: red', SMPDEBUG + RANKFLIP + head('stress') + tail(), RK, set(),
     {'LOCK-RANK'}, why=r'no LOCK-RANK line')
case('rank: the words named the wrong way round: red', SMPDEBUG + RANKFLIP + head('stress') +
     'testwords: LOCK-RANK cpu 0 took console (rank 20) holding net (rank 15)\n' + RANKPANIC, RK, set(), {'LOCK-RANK'},
     why=r'the LOCK-RANK line names .*, want cpu 0 took net \(rank 15\) holding console \(rank 20\)')
case('rank: no `lock-ranks checked` at the start: red', RANKFLIP + head('stress') + FLIPPED + RANKPANIC, RK, set(),
     {'LOCK-RANK'}, why=r'no `testwords: pax\.smpdebug \(a test kernel\): lock-ranks checked` line')
case('rank: no `pax.rankflip` at the start: red', SMPDEBUG + head('stress') + FLIPPED + RANKPANIC, RK, set(),
     {'LOCK-RANK'}, why=r'no `testwords: pax\.rankflip \(a test kernel\)` line')
case('rank: named but no panic after it: red', SMPDEBUG + RANKFLIP + head('stress') + FLIPPED + tail(), RK, set(),
     {'LOCK-RANK'}, why=r'no `PANIC lock rank: ` after it')
case('rank: another panic as well: red', SMPDEBUG + RANKFLIP + head('stress') + FLIPPED + RANKPANIC +
     'PANIC klock: entered from ring 3 holding it, cpu  0x0000000000000001\n', RK, set(), {'LOCK-RANK', 'SMP-KLOCK'},
     why=r'the kernel said: \[.PANIC klock: entered from ring 3')


def build_klock_text(active=4, jobs=4, nocpu=False, window=False, locks=False, mmcall=None, hold4=0.2, mmspin=None):
    # the build boot with the test kernel: bench reads /proc/pax-klock before and after each batch; `nocpu`: the ledger
    # without its cpu lines, as the test kernel writes it at one processor (it counts no processors before
    # kernel/smp starts the others). Stage 3a, unit 2: `locks`, the lock ledger's lines in each read (frames and mm,
    # the mm line's longest wait with its calls); `mmcall`, the mm class's holds by call at the most jobs' reads;
    # `hold4`, each processor's hold over the most jobs' windows (the lock's use there is `active` times it)
    t = f'BENCH TSC-HZ {HZ}\nBENCH ACTIVE {active}\n'
    base = 10 ** 9
    for r in range(3):
        for j in (1, jobs):
            w = int((0.2 if j == 1 else 0.4) * HZ)
            sp = 0.01 if j == 1 else 0.40
            b = ledger_snaps(active, secs=w / HZ, spin=sp, hold=0.2 if j == 1 else hold4, test=(0, 0))
            if locks:
                b = [x + lock_lines2(active, k, secs=w / HZ, words=('frames', 'mm'), spin=0.01, cont=3, longwait=900000,
                                     lwcpu=1, percpu=False, who=('sys:12', 0, 'sys:9'),
                                     mmcall=mmcall if j == jobs else None, mmspin=mmspin) for k, x in enumerate(b)]
            if nocpu:
                b = [''.join(ln for ln in x.splitlines(True) if not ln.startswith('cpu ')) for x in b]
            if window:  # stage 3a, unit 2 (pax#572): `longest since-read`
                b = [re.sub(r'^(klock-ledger tsc \d+)$', r'\1\nlongest since-read', x, flags=re.M) for x in b]
            t += f'BENCH KLOCK round={r} jobs={j} at=before begin\n{b[0]}BENCH KLOCK round={r} jobs={j} at=before end\n'
            t += f'BENCH BEGIN round={r} jobs={j}\nBENCH END round={r} jobs={j} user_us=1 sys_us=1 maxrss_kib=44136 guest_wall_us=203000\n'
            for k in range(j):
                for name, d in EXPECTED.items():
                    t += f'OUTPUT /bench/r{r}-j{j}-{k} {name} trailer-sha1={d}\n'
            t += f'BENCH KLOCK round={r} jobs={j} at=after begin\n{b[1]}BENCH KLOCK round={r} jobs={j} at=after end\n'
    return t + f'BENCH ACTIVE {active}\nBENCH DONE\nhalt\n'


case('build at 4 on the test kernel: the batches\' spin and holds printed by job count', build_klock_text(),
     ba + ['--scaling', 'report'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, set(), files={'times': times(0.203, 0.386)},
     says=r"^PASS KLOCK-WAIT smp=4: one job: spin over the batches' wall by processor \[1\.0, 1\.0, 1\.0, 1\.0\]%; four jobs: "
          r'\[40\.0, 40\.0, 40\.0, 40\.0\]% \(printed\)')
case('build at 1 on the test kernel: no cpu lines, said so; the keys\' shares of their own holds',
     build_klock_text(active=1, nocpu=True), ['--kind', 'build', '--smp', '1', '--expected', 'expected.json'],
     {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, set(), files={'times': times(0.203, 0.876)},
     says=r'^PASS KLOCK-WAIT smp=1: one processor: the ledger writes no cpu lines there, so no spin \(printed\)')
case('build at 1 on the test kernel: the holds by key, the lock\'s use not said', build_klock_text(active=1, nocpu=True),
     ['--kind', 'build', '--smp', '1', '--expected', 'expected.json'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, set(),
     files={'times': times(0.203, 0.876)},
     says=r'^PASS KLOCK-HOLDS smp=1: one job: no cpu lines \(one processor\), the lock\'s use not said; sys:1 0\.50 of the holds')
case('build at 4 on the shipped kernel: no ledger rows', build_text(4), ba + ['--scaling', 'report'], {'SMP-BUILD'}, set(),
     files={'times': times(0.203, 0.386)})


# SMP-BUILD-COST: the build image booted with the head's shipped kernel and with trunk's in turn, three each; the list
# names each boot's serial (its .times beside it)
def cost_files(head1, head4, trunk1, trunk4):
    files = {'list': ''.join(f'{w} cost-{w}-{i}.log\n' for i in range(3) for w in ('head', 'trunk'))}
    for w, (one, four) in (('head', (head1, head4)), ('trunk', (trunk1, trunk4))):
        for i in range(3):
            files[f'cost-{w}-{i}.log'] = build_text(4)
            files[f'cost-{w}-{i}.log.times'] = json.dumps([[r, 1, one[i] + r * 0.01] for r in range(3)] +
                                                          [[r, 4, four[i] + r * 0.01] for r in range(3)])
    return files


CA = ['--kind', 'build-cost', '--smp', '4', '--expected', 'expected.json']
case('build cost: the head within the noise of trunk', 'see the list\n', CA, {'SMP-BUILD-COST'}, set(),
     files={'extra': cost_files((0.181, 0.185, 0.190), (0.398, 0.405, 0.412), (0.180, 0.186, 0.190), (0.396, 0.404, 0.415))},
     says=r'^PASS SMP-BUILD-COST smp=4: one job head 181 ms trunk 180 ms, four jobs head 398 ms trunk 396 ms \(each the '
          r'least of three boots\); noise one job 6%, four jobs 5% \(the larger spread\); within the noise \(printed\)')
case('build cost: the head slower than the noise allows: printed so', 'see the list\n', CA, {'SMP-BUILD-COST'}, set(),
     files={'extra': cost_files((0.200, 0.203, 0.205), (0.450, 0.455, 0.460), (0.180, 0.182, 0.184), (0.396, 0.399, 0.402))},
     says=r'^PASS SMP-BUILD-COST smp=4: .*OUTSIDE the noise: the head slower by 11% at one job, 14% at four \(printed\)')
case('build cost: a boot missing its figures: red', 'see the list\n', CA, set(), {'SMP-BUILD-COST'},
     files={'extra': {k: v for k, v in cost_files((0.18,) * 3, (0.4,) * 3, (0.18,) * 3, (0.4,) * 3).items()
                      if k != 'cost-trunk-2.log.times'}}, why=r'cost-trunk-2\.log: no batch figures')

# --- stage 3a, unit 2: the memory calls off the kernel lock --------------------------------------------------------
# MM-OFF-KLOCK in the build on the test kernel, red at every checkout before the split: brk (sys:12) and mmap (sys:9)
# under 0.05 of the kernel lock's hold cycles at the most jobs. On the shipped kernel's build there is no ledger: not
# asked. In the ledger kind the same row's munmap (sys:11) under 0.05 was the split's prediction, falsified at its first
# readings (0.09-0.10 at 2 and 4: off the lock munmap holds it twice a call, each hold about a getpid's, and the rest of
# that load is as small). It is printed there as a named miss (`MISS MM-OFF-KLOCK`), never red. What the split changes
# is claimed by two rows, each red at the trunk's reading: MM-MUNMAP-HOLD, munmap's kernel lock time a call at most
# three getpid holds (at 2 and 4), and MM-KLOCK-USE, the lock held under 0.35 of the window at 2 (printed at 4).
def mm_snaps(n, keys, secs=3.0, test=(3, 0.0203)):
    # the ledger kind's two reads with the window's keys as given (name: (holds, us each)), the known hold among them;
    # the processors' holds and closes split evenly and sum to the keys' (closure), each read's reader's hold open
    w = int(secs * HZ)
    win = {k: (int(c * us * HZ / 1e6), c) for k, (c, us) in {**keys, 'test': (test[0], test[1] * 1e6)}.items()}
    tot, cnt = sum(x[0] for x in win.values()), sum(x[1] for x in win.values())
    snaps = []
    for r in (0, 1):
        cpus = []
        for i in range(n):
            h, c = tot // n + (tot % n if i == 0 else 0), cnt // n + (cnt % n if i == 0 else 0)
            fresh = 1000 + r * c
            cpus.append(dict(spin=int(r * 0.03 * w), fresh=fresh, hold=r * h, closed=fresh - (1 if i == r else 0),
                             longest=int(test[1] * HZ * 1.02) if i == 0 else 400000,
                             lkey='test' if i == 0 else 'sys:39'))
        snaps.append(klock(10 ** 9 + r * w, cpus, {k: ((r * cy, r * c), (0, 0), (0, 0), (0, r * c))
                                                    + ((int(test[1] * HZ * 1.02),) if k == 'test' else ())
                                                    for k, (cy, c) in win.items()}))
    return snaps


# The readings: the trunk's at 2 (the record before the split), the split's at 2 and 4 (its third reading)
TRUNK2 = {'sys:39': (182952, 0.9), 'sys:11': (22869, 108.6), 'sys:9': (22869, 6.4), 'sys:1': (22873, 2.1),
          'sys:0': (22871, 1.4)}
SPLIT2 = {'sys:39': (271432, 0.8), 'sys:1': (33933, 2.4), 'sys:0': (33931, 1.9), 'sys:11': (67858, 0.7),
          'sys:9': (67858, 0.6)}
SPLIT4 = {'sys:39': (444160, 1.1), 'sys:1': (55524, 3.0), 'sys:0': (55522, 2.5), 'sys:11': (111040, 0.9),
          'sys:9': (111040, 0.8)}
MM2 = LEDGER3 | {'MM-MUNMAP-HOLD', 'MM-KLOCK-USE'}
case('ledger at 2, the trunk\'s reading (munmap under the lock, 108.6 us a call): MM-MUNMAP-HOLD red; MM-OFF-KLOCK '
     'printed as a miss', ledger_text(2, snaps=mm_snaps(2, TRUNK2)), LG2, LEDGER3, {'MM-MUNMAP-HOLD', 'MM-KLOCK-USE'},
     why=r'^FAIL MM-MUNMAP-HOLD smp=2 ledger: munmap \(sys:11\) 108\.6 us under the kernel lock a call \(22869 holds over '
         r'22869 calls\), 120\.\d\d getpid holds \(0\.9 us each\) \(3 at most\)$',
     says=r'^MISS MM-OFF-KLOCK smp=2 ledger: munmap \(sys:11\) 0\.85 of the kernel lock\'s hold cycles over the window '
          r'\(0\.05 at most: ')
case('ledger at 2, the trunk\'s reading (the lock held 0.98 of the window): MM-KLOCK-USE red',
     ledger_text(2, snaps=mm_snaps(2, TRUNK2)), LG2, LEDGER3, {'MM-MUNMAP-HOLD', 'MM-KLOCK-USE'},
     why=r'^FAIL MM-KLOCK-USE smp=2 ledger: the kernel lock held 0\.98 of the 3000 ms window \(under 0\.35 at 2\)$')
case('ledger at 2, the split\'s reading (two holds a call, 0.7 us each): both green; MM-OFF-KLOCK printed as a miss, '
     'not red', ledger_text(2, snaps=mm_snaps(2, SPLIT2)), LG2, MM2, set(),
     says=r'^MISS MM-OFF-KLOCK smp=2 ledger: munmap \(sys:11\) 0\.09 of the kernel lock\'s hold cycles over the window '
          r'\(0\.05 at most: the prediction notes/smp-mm-lock\.md made for the split, falsified; printed, not gated\)$')
case('ledger at 2, the split\'s reading: munmap 1.75 getpid holds a call, said',
     ledger_text(2, snaps=mm_snaps(2, SPLIT2)), LG2, MM2, set(),
     says=r'^PASS MM-MUNMAP-HOLD smp=2 ledger: munmap \(sys:11\) 1\.4 us under the kernel lock a call \(67858 holds over '
          r'33929 calls\), 1\.75 getpid holds \(0\.8 us each\) \(3 at most\)$')
case('ledger at 2, the split\'s reading: the lock held 0.17 of the window, said',
     ledger_text(2, snaps=mm_snaps(2, SPLIT2)), LG2, MM2, set(),
     says=r'^PASS MM-KLOCK-USE smp=2 ledger: the kernel lock held 0\.17 of the 3000 ms window \(under 0\.35 at 2\)$')
case('ledger at 4, the split\'s reading: MM-MUNMAP-HOLD green (1.64), MM-KLOCK-USE printed at 4 (0.35)',
     ledger_text(4, snaps=mm_snaps(4, SPLIT4)), LG4, LEDGER3 | {'MM-MUNMAP-HOLD', 'MM-KLOCK-USE'}, set(),
     says=r'^PASS MM-KLOCK-USE smp=4 ledger: the kernel lock held 0\.35 of the 3000 ms window \(printed at 4; the '
          r'bound, 0\.35, is at 2\)$')
case('ledger at 4: munmap\'s hold a call past three getpid holds: MM-MUNMAP-HOLD red',
     ledger_text(4, snaps=mm_snaps(4, {**SPLIT4, 'sys:11': (111040, 1.8)})), LG4,
     LEDGER3 | {'MM-KLOCK-USE'}, {'MM-MUNMAP-HOLD'}, why=r'MM-MUNMAP-HOLD smp=4 ledger: .*, 3\.27 getpid holds .*\(3 at most\)')
case('ledger at 2: the lock held 0.40 of the window (faults under it): MM-KLOCK-USE red',
     ledger_text(2, snaps=mm_snaps(2, {**SPLIT2, 'trap:14': (135716, 5.0)})), LG2, LEDGER3 | {'MM-MUNMAP-HOLD'},
     {'MM-KLOCK-USE'}, why=r'MM-KLOCK-USE smp=2 ledger: the kernel lock held 0\.40 of the 3000 ms window')
case('ledger at 2 under TCG: the lock held 0.40 of the window: MM-KLOCK-USE printed, not gated',
     ledger_text(2, snaps=mm_snaps(2, {**SPLIT2, 'trap:14': (135716, 5.0)})), LG2, MM2, set(), meta=TCG,
     says=r'^PASS MM-KLOCK-USE smp=2 ledger: the kernel lock held 0\.40 .*timed bounds printed, not gated: tcg')
case('ledger: munmap holds half the kernel lock, no getpid to count its calls by: MM-MUNMAP-HOLD red; MM-OFF-KLOCK '
     'printed as a miss', ledger_text(4, snaps=[x.replace('key sys:1 ', 'key sys:11 ') for x in ledger_snaps(4)]), LG4,
     LEDGER3, {'MM-MUNMAP-HOLD'}, why=r'MM-MUNMAP-HOLD .*no getpid \(sys:39\) holds in the window to count munmap',
     says=r'^MISS MM-OFF-KLOCK smp=4 ledger: munmap \(sys:11\) 0\.50 of the kernel lock\'s hold cycles over the window')
case('ledger: no munmap among the keys: MM-OFF-KLOCK green', ledger_text(4), LG4, LEDGER3 | {'MM-OFF-KLOCK'}, set(),
     says=r'^PASS MM-OFF-KLOCK smp=4 ledger: munmap \(sys:11\) 0\.00 of the kernel lock\'s hold cycles over the window')
case('ledger: no munmap among the keys: MM-MUNMAP-HOLD green, no hold', ledger_text(4), LG4,
     LEDGER3 | {'MM-MUNMAP-HOLD'}, set(),
     says=r'^PASS MM-MUNMAP-HOLD smp=4 ledger: munmap \(sys:11\) never held the kernel lock in the window$')
# Stage 3a, unit 2 (the split's first full reading): /proc/pax-klock is one page, and a read whose keys did not fit
# says `more N`. A key it left out is no key with no holds: MM-OFF-KLOCK cannot read a share without its key (and with
# it, the left-out keys make the share an upper bound), and KLOCK-LEDGER's closure and known hold cannot be summed.
def dropped(snaps, n, drop=('sys:1', 'test'), add=''):
    out = []
    for i, x in enumerate(snaps):
        if i == 1:
            x = ''.join(l for l in x.splitlines(True) if not any(l.startswith(f'key {k} ') for k in drop)) + f'more {n}\n'
        out.append(x + add)
    return out


TINY11 = 'key sys:11 hold 3000 10 spin 0 0 longest 400\n'
case('ledger: the page left out 14 keys, munmap\'s among them: MM-OFF-KLOCK unreadable, printed as a miss',
     ledger_text(4, snaps=dropped([x.replace('key sys:1 ', 'key sys:11 ') for x in ledger_snaps(4)], 14,
                                  drop=('sys:11', 'test'))), LG4, {'KLOCK-WAIT', 'KLOCK-HOLDS'},
     {'MM-MUNMAP-HOLD', 'KLOCK-LEDGER'},
     says=r'^MISS MM-OFF-KLOCK smp=4 ledger: the page left out 14 keys at the window\'s end, munmap \(sys:11\) among them: '
          r'its share cannot be read$')
case('ledger: the page left out 14 keys and kept neither munmap\'s nor getpid\'s: MM-MUNMAP-HOLD red, unreadable (not 0)',
     ledger_text(4, snaps=dropped([x.replace('key sys:1 ', 'key sys:11 ') for x in ledger_snaps(4)], 14,
                                  drop=('sys:11', 'test'))), LG4, {'KLOCK-WAIT', 'KLOCK-HOLDS'},
     {'MM-MUNMAP-HOLD', 'KLOCK-LEDGER'},
     why=r'MM-MUNMAP-HOLD .*the page left out 14 keys at the window\'s end and kept no munmap \(sys:11\) and no getpid '
         r'\(sys:39\): munmap\'s hold a call cannot be read')
case('ledger at 2, the split\'s reading: the page left out getpid\'s key: MM-MUNMAP-HOLD red, unreadable',
     ledger_text(2, snaps=dropped(mm_snaps(2, SPLIT2), 5, drop=('sys:39',))), LG2, {'MM-KLOCK-USE'},
     {'MM-MUNMAP-HOLD', 'KLOCK-LEDGER'},
     why=r'MM-MUNMAP-HOLD .*the page left out 5 keys at the window\'s end and kept no getpid \(sys:39\)')
case('ledger: the page left out 14 keys: KLOCK-LEDGER red by the page, not by a closure it cannot sum',
     ledger_text(4, snaps=dropped(ledger_snaps(4), 14)), LG4, {'KLOCK-WAIT', 'KLOCK-HOLDS'},
     {'KLOCK-LEDGER', 'MM-MUNMAP-HOLD'},
     why=r'KLOCK-LEDGER .*\(a\) the page left out 14 keys at read 1: the keys\' holds cannot be summed against the '
         r'processors\'; \(c\) the known hold\'s key left out by the page')
case('ledger: the page left out 3 keys, munmap\'s kept and tiny: MM-OFF-KLOCK green as an upper bound',
     ledger_text(4, snaps=dropped(ledger_snaps(4), 3, drop=('trap:14',), add=TINY11)), LG4,
     {'KLOCK-WAIT', 'KLOCK-HOLDS', 'MM-OFF-KLOCK', 'MM-MUNMAP-HOLD'}, {'KLOCK-LEDGER'},
     says=r'^PASS MM-OFF-KLOCK smp=4 ledger: munmap \(sys:11\) 0\.00 of the kernel lock\'s hold cycles over the window '
          r'\(under 0\.05; an upper bound: the page left out 3 keys\)')
case('build at 4 on the test kernel: mmap holds half the kernel lock at four jobs: MM-OFF-KLOCK red',
     build_klock_text().replace('key sys:1 ', 'key sys:9 '), ba + ['--scaling', 'report'],
     {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, {'MM-OFF-KLOCK'}, files={'times': times(0.203, 0.386)},
     why=r'four jobs: brk \(sys:12\) and mmap \(sys:9\) 0\.50 of the kernel lock\'s hold cycles \(0\.05 at most\)')
case('build at 1 on the test kernel, mmap half the holds: MM-OFF-KLOCK not asked (the bound is four jobs\')',
     build_klock_text(active=1, nocpu=True).replace('key sys:1 ', 'key sys:9 '), ['--kind', 'build', '--smp', '1', '--expected',
     'expected.json'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, set(), files={'times': times(0.203, 0.876)},
     says=r'^NOT-ASKED MM-OFF-KLOCK smp=1: one processor, one job: the bound is four jobs\'')
case('build at 4 on the test kernel counting since the read: the batches\' longest holds in the window, said so',
     build_klock_text(window=True), ba + ['--scaling', 'report'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, set(),
     files={'times': times(0.203, 0.386)}, says=r'^PASS KLOCK-HOLDS smp=4: one job: .*longest in the window 0\.13 ms')
case('build at 4 on the test kernel: neither among the keys: MM-OFF-KLOCK green', build_klock_text(),
     ba + ['--scaling', 'report'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS', 'MM-OFF-KLOCK'}, set(),
     files={'times': times(0.203, 0.386)})
# Stage 3a, unit 2 (the dev take before the record): the build on the test kernel prints LOCK-WAIT over the most jobs'
# batches (the mm word's longest wait with its calls), the mm class's holds by the holder's call with the mean mmap
# hold against the split's prediction (within 20% of 3.7-5.3 ms, falsified at twice that), and the lock's use there
# against the split's other prediction (0.15-0.35, falsified over 0.5), printed as a named miss (`MISS MM-BUILD-USE`)
# when over it
BLOCKS = {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS', 'LOCK-WAIT'}
MMC = {'sys:9': (int(0.0042 * HZ) * 500, 500), 'sys:12': (int(0.0008 * HZ) * 200, 200)}
case('build at 4 on the test kernel: LOCK-WAIT printed over the most jobs, the mm word\'s longest wait with its calls',
     build_klock_text(locks=True), ba + ['--scaling', 'report'], BLOCKS, set(), files={'times': times(0.203, 0.386)},
     says=r'^PASS LOCK-WAIT smp=4: four jobs: frames spin [0-9.]+% of the window, 36 contended, 0 slow, 4800 taken, .*; mm spin '
          r'.*, longest single wait 300\.0 us \(cpu 1, in sys:12; the holder cpu 0 in sys:9\)')
case('build at 4 on the test kernel: the mm holds by call, the mean mmap hold against the prediction',
     build_klock_text(locks=True, mmcall=MMC), ba + ['--scaling', 'report'], BLOCKS, set(),
     files={'times': times(0.203, 0.386)},
     says=r'^PASS LOCK-WAIT smp=4: four jobs: .*; the mm holds by call: mmap \(sys:9\) 1500 at 4\.20 ms, brk \(sys:12\) 600 at '
          r'0\.80 ms; the mean mmap hold 4\.20 ms \(the prediction: within 20% of 3\.7-5\.3 ms, 2\.96-6\.36: held; falsified '
          r'at twice 3\.7-5\.3, 7\.4-10\.6: no\) \(printed\)$')
case('build at 4 on the test kernel: the mean mmap hold doubled, said',
     build_klock_text(locks=True, mmcall={'sys:9': (int(0.012 * HZ) * 500, 500)}), ba + ['--scaling', 'report'], BLOCKS,
     set(), files={'times': times(0.203, 0.386)},
     says=r'the mean mmap hold 12\.00 ms \(the prediction: within 20% of 3\.7-5\.3 ms, 2\.96-6\.36: NOT held; falsified at '
          r'twice 3\.7-5\.3, 7\.4-10\.6: yes\)')
case('build at 4 on the test kernel: no mmap among the mm holds, said', build_klock_text(locks=True),
     ba + ['--scaling', 'report'], BLOCKS, set(), files={'times': times(0.203, 0.386)},
     says=r'^PASS LOCK-WAIT smp=4: four jobs: .*; no mm hold by call \(no mmcall line\): the mean mmap hold not read '
          r'\(printed\)$')
case('build at 4 on the test kernel: the lock held 0.80 of the batches\' window: MM-BUILD-USE printed as a named miss',
     build_klock_text(), ba + ['--scaling', 'report'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, set(),
     files={'times': times(0.203, 0.386)},
     says=r'^MISS MM-BUILD-USE smp=4: four jobs: the kernel lock held 0\.80 of the batches\' window \(0\.15-0\.35 predicted, '
          r'falsified over 0\.5: the prediction notes/smp-mm-lock\.md made for the split, falsified; printed, not gated\)$')
case('build at 4 on the test kernel: the lock held 0.40: MM-BUILD-USE printed, its prediction not falsified',
     build_klock_text(hold4=0.1), ba + ['--scaling', 'report'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS', 'MM-BUILD-USE'},
     set(), files={'times': times(0.203, 0.386)},
     says=r'^PASS MM-BUILD-USE smp=4: four jobs: the kernel lock held 0\.40 of the batches\' window \(0\.15-0\.35 predicted, '
          r'falsified over 0\.5; printed, not gated\)$')
case('build at 1 on the test kernel: MM-BUILD-USE not asked', build_klock_text(active=1, nocpu=True),
     ['--kind', 'build', '--smp', '1', '--expected', 'expected.json'], {'SMP-BUILD', 'KLOCK-WAIT', 'KLOCK-HOLDS'}, set(),
     files={'times': times(0.203, 0.876)}, says=r'^NOT-ASKED MM-BUILD-USE smp=1: one processor')


# The memory kind (the test build, `pax.smpdebug`, at 2 and 16): N churner processes (every second one with a second
# thread) for 2 s, each thread mapping, unmapping, protecting and (the main thread) moving the break, writing its own
# stamp in every page and checking it before each unmap; free memory read settled before and after. Then two threads
# racing brk; 64 TLB rounds (a reader loads a page on one processor, its sibling unmaps it on another and says so, the
# reader's next load must fault); one thread's eager 64 MiB mmap while its sibling calls brk (printed); and the end
# asked while another process's two threads unmap pages (every processor stopped, no panic).
SERVED0 = dict(served=(0, 0, 0, 0), lost=0, deferred=0, healed=0)


def mem_lines(n, r, spin=0.0, longwait=30000, klw=60000, words=('console', 'heap'), mm=None, mmspin=(0.0, 0.0),
              mmoff=None):
    # amendment 11: `mmspin` and `mmoff` lines by default (no spin, no waits), as the instrumented test kernel writes
    # them; mmspin None leaves the line out
    t = ledger_snaps(n)[min(r, 1)]
    t = re.sub(r'^(cpu \d+ .* key \S+)$', rf'\1 longwait {klw}', t, flags=re.M)
    # amendment 13: the round counts by default (none waited); `served=None` leaves them out (a kernel before them)
    mo = {**SERVED0, **({} if mmoff is None else mmoff)}
    if mm:  # stage 3a, unit 2: the mm word too, its longest wait mm[0] cycles with its calls mm[1]
        return t + lock_lines2(n, min(r, 1), words=words + ('mm',), spin=spin, longwait=mm[0], percpu=False, who=mm[1],
                               mmspin=mmspin, mmoff=mo)
    return t + lock_lines2(n, min(r, 1), words=words, spin=spin, longwait=longwait, percpu=False, mmspin=mmspin,
                           mmoff=mo)


# Stage 3a, unit 2: the plants' forcing words on the memory kind's command line, as the test words say them
FORCED = ('testwords: pax.framesgap=20 (a test kernel): kernel/frames\' alloc off the kernel lock waits that many us '
          'between finding a free bit and claiming it\n'
          'testwords: pax.brkgap=200 (a test kernel): kernel/vm\'s brk waits that many us between checking its pages '
          'and mapping them\n'
          'testwords: pax.shootslow=100 (a test kernel): each shootdown request waits that many us between its sends '
          'and its wait\n'
          # amendment 12: the guards' forcing word, armed by the probe in their steps alone
          'testwords: pax.entrygap=500 (a test kernel): each turn of a memory call\'s wait off the kernel lock waits '
          'that many us more, while the probe has it armed\n')


def win(body, on):
    # stage 3a, unit 2 (pax#572): the test kernel's `longest since-read` line, its longest holds and waits counted since
    # the previous read of /proc/pax-klock, not since the boot
    return re.sub(r'^(klock-ledger tsc \d+)$', r'\1\nlongest since-read', body, flags=re.M) if on else body


# Stage 3a, unit 2, amendment 2 (MEM-SHOOT-BUSY): the test build given `pax.slowcall=2500` makes getppid with the
# probe's mark busy-wait 2500 ms under the kernel lock, interrupts off; thread A enters it 1 ms after thread B begins
# unmapping 4096 pages off the kernel lock. The shootdown's bound is TSC cycles (4 * 10^9, 1 s at 4 GHz, 1.33 s at the
# self-test's 3 GHz), so the case is forced only where A's call and B's munmap both pass that many cycles. The kernel's
# wait for A's answer goes past the bound and is said; the probe says B's munmap, A's slow call and their processors.
SLOWCALL = ('testwords: pax.slowcall=2500 (a test kernel): getppid(0x5105ca11) busy-waits that long under the kernel '
            'lock, interrupts off\n')


def busy_lines(b):
    d = dict(us=2499000, ret='ok', slow=2500000, a=1, b=0, cyc=7497000000, wcpu=None, said=True, line=True)
    d.update(b or {})
    t = ''
    if d['said']:
        t += (f'tlb: a shootdown waited {d["cyc"]} cycles for cpu {d["a"] if d["wcpu"] is None else d["wcpu"]}, busy '
              f'under the kernel lock\n')
    if d['line']:
        t += (f'SMP-MEM busy pages 4096 munmap-us {d["us"]} munmap-ret {d["ret"]} slow-us {d["slow"]} a-cpu {d["a"]} '
              f'b-cpu {d["b"]}\n')
    return t


# Amendment 12: the memory kind's guards, after MEM-SHOOT-BUSY's line: the step's reads of /proc/pax-klock (klock 4 and
# 5 around vforkwait, 5 and 6 around execwait), each with the `mmoff` line's counts, and the steps' own lines. `g`:
# vfork (rounds, done, calls, bad), exec (rounds, ok, calls), moved and refused (each step's), the lines left out
# (`cut`: 'vfork' or 'exec', the step's line; 'old': no refused or moved in the mmoff lines), and `fault`, a PANIC line
# written in place of the exec step's line and everything after it
def guard_lines(g, forced):
    d = dict(vfork=(6, 6, 2400, 0), exec=(6, 6, 1800), moved=4 if forced else 0, refused=3 if forced else 0, cut=(),
             fault=None, waits=(40, 30), started=None, most=24)
    d.update(g or {})

    def read(k, waits, refused, moved):
        tail = '' if 'old' in d['cut'] else f' refused {refused} moved {moved}'
        return (f'SMP-MEM klock {k} begin\nlock-ranks checked\nmmoff waits {waits} cycles {waits * 900000} longest 4000000 '
                f'rounds 2 fallbacks 0{tail}\nSMP-MEM klock {k} end\n')
    t = read(4, 100, 5, 7)
    if 'vfork' not in d['cut']:
        # `started`: the probe's count of the children that began (each round's group ends only after its child's
        # start); None, a line without it
        st = '' if d['started'] is None else f' started {d["started"]}'
        # `most`: the bound the probe goes on to while no round has hit the window; None, a line without it
        mo = '' if d['most'] is None else f' of at most {d["most"]}'
        t += 'SMP-MEM vforkwait rounds {}{} done {}{} calls {} bad {}\n'.format(d['vfork'][0], mo, d['vfork'][1], st,
                                                                               *d['vfork'][2:])
    t += read(5, 100 + d['waits'][0], 5, 7 + d['moved'])
    if d['fault']:
        return t + d['fault'] + '\n'
    t += ''.join(f'SMP-MEM execwait child pid {40 + i}\n' for i in range(d['exec'][1]))
    if 'window' not in d['cut']:
        for i, start, refused in d.get('again', ()):
            t += f'SMP-MEM execwait retry {i} start-ms {start} refused {refused}\n'
        t += 'SMP-MEM execwait window-ms {} elapsed-ms {} first-six {} bad {}\n'.format(
            d.get('budget', 15000), d.get('elapsed', 0), d.get('first', d['refused']), d.get('ebad', 0))
    if 'exec' not in d['cut']:
        t += 'SMP-MEM execwait rounds {} exec-ok {} calls {}\n'.format(*d['exec'])
    t += read(6, 100 + d['waits'][0] + d['waits'][1], 5 + d['refused'], 7 + d['moved'])
    return t


# Stage 3a.3: MEM-RESTART's step, after the guards: its reads of /proc/pax-klock (klock 9 and 10), each with the
# `mmrestart` line's counts (the shared retry's waits, the callers refused after a wait and the tries made after a wait
# with an identity that no longer held, each since the boot), the exec'd programs' lines (odd rounds) and the step's own
# line. `g`: the line's counts, the step's waits and refused, stale at each read, `kids` (the child lines, the execs by
# default), `cut` ('line': no step line; 'old': no `mmrestart` line in the reads) and `fault`, a PANIC line written in
# place of the step's lines and everything after them. Forced above two processors the probe counts the refusals after
# every round, names the start of each round after the sixth and ends with its window line (`budget`, `elapsed`, `first6`,
# `wbad`; `starts`, each later round's start in milliseconds). Unforced at four it keeps the receipts under its cap.
def restart_lines(g, forced, n):
    d = dict(rounds=6, ended=3, execs=3, bytes=180, read_bad=0, stats=170, stat_bad=0, opens=150, open_bad=0, lists=140,
             list_bad=0, waits=60, refused=4 if forced else 0, stale=(0, 0), kids=None, cut=(), fault=None)
    timed = forced and n > 2
    if timed:
        refused = (g or {}).get('refused', d['refused'])
        rounds = (g or {}).get('rounds', (2 if n == 4 else 6) if refused else 9)
        first = (g or {}).get('first', 1 if refused else 0)
        starts = {r: (r - 7) * 300 for r in range(7, rounds + 1)}
        d.update(rounds=rounds, ended=(rounds + 1) // 2, execs=rounds // 2, starts=starts, budget=15000, wbad=0,
                 elapsed=0 if rounds <= 6 else starts[rounds] + 200 if refused else 15020, first6=None,
                 samples=[(r, refused if first and r >= first else 0) for r in range(1, rounds + 1)])
    elif n == 4:
        refused = (g or {}).get('refused', d['refused'])
        rounds = (g or {}).get('rounds', 2 if refused else 24)
        first = (g or {}).get('first', 1 if refused else 0)
        d.update(rounds=rounds, ended=(rounds + 1) // 2, execs=rounds // 2, cap=24,
                 samples=[(r, refused if first and r >= first else 0) for r in range(1, rounds + 1)])
    d.update(g or {})

    def read(k, waits, refused, stale):
        tail = '' if 'old' in d['cut'] else f'mmrestart waits {waits} refused {refused} stale {stale}\n'
        return f'SMP-MEM klock {k} begin\nlock-ranks checked\n{tail}SMP-MEM klock {k} end\n'
    t = read(9, 20, 1, d['stale'][0])
    if d['fault']:
        return t + d['fault'] + '\n'
    t += ''.join(f'SMP-MEM restart child pid {60 + i}\n' for i in range(d['execs'] if d['kids'] is None else d['kids']))
    if n == 4 and not timed and 'retry' not in d['cut']:
        t += f'SMP-MEM restart retry cap {d["cap"]}\n'
        t += ''.join(f'SMP-MEM restart retry {r} refused {v}\n' for r, v in d['samples'])
    if timed and 'retry' not in d['cut']:
        for r, v in d['samples']:
            start = f' start-ms {d["starts"][r]}' if r in d['starts'] else ''
            t += f'SMP-MEM restart retry {r}{start} refused {v}\n'
    if timed and 'window' not in d['cut']:
        first6 = d['samples'][min(6, len(d['samples'])) - 1][1] if d['first6'] is None else d['first6']
        t += (f'SMP-MEM restart window-ms {d["budget"]} elapsed-ms {d["elapsed"]} first-six {first6} '
              f'bad {d["wbad"]}\n')
    if d.get('stray'):
        t += d['stray']
    if 'line' not in d['cut']:
        t += (f'SMP-MEM restart rounds {d["rounds"]} ended {d["ended"]} execs {d["execs"]} bytes {d["bytes"]} '
              f'read-bad {d["read_bad"]} stats {d["stats"]} stat-bad {d["stat_bad"]} opens {d["opens"]} '
              f'open-bad {d["open_bad"]} lists {d["lists"]} list-bad {d["list_bad"]}\n')
    t += read(10, 20 + d['waits'], 1 + d['refused'], d['stale'][1])
    return t



PTY_CASES = ('wrap-oq', 'wrap-iq', 'wrap-ring', 'split-read', 'split-write', 'zero', 'onlcr-edge', 'onlcr-room',
             'isig-mid')


def pty_lines(g):
    # the probe's `SMP-MEM ptyrun` lines: `wrong` {case: what the probe says}, `cut` the cases left out
    d = dict(wrong={}, cut=())
    d.update(g or {})
    shown = [c for c in PTY_CASES if c not in d['cut']]
    t = ''.join(f'SMP-MEM ptyrun {c} ' + (f'WRONG {d["wrong"][c]}' if c in d['wrong'] else 'ok') + '\n' for c in shown)
    return t + f'SMP-MEM ptyrun cases {len(shown)} ok {sum(1 for c in shown if c not in d["wrong"])}\n'


# --- the stop kinds (pax#616): the test kernel, stop-plain (no word) and stop-late (`pax.stoplate=20`) -------------------
def tty_lines(held=('yes', 'yes'), status=None, sigs=(21, 22), pid=40, done=True):
    status = status or [f'0x{(g << 8) | 0x7f:x}' for g in sigs]
    out = ''.join(f'SMP-STOP-TTY round {r} sig {g} pid {pid} status {status[r]} held {held[r]} resumed yes\n'
                  for r, g in enumerate(sigs))
    return out + ('SMP-STOP-TTY done\n' if done else '')


def stop_plain_text(stops=None, decided=None, tty=None, tty_decided=None):
    t = head() + 'testwords: pax.smpdebug (a test kernel): lock-ranks checked\n'
    t += stops if stops is not None else stop_lines()
    t += 'SMP-SIGNAL done\n'
    t += decided if decided is not None else decided_lines()
    t += tty if tty is not None else tty_lines()
    t += tty_decided if tty_decided is not None else (decided_lines(40, 21, [(2, 2)]) + decided_lines(40, 22, [(2, 2)]))
    return t + tail()


def seam_lines(rows=None):
    rows = rows or [('T', '0', 'T', '0x137f')] * 3
    return ''.join(f'SMP-STOP-SEAM round {r} pid 31 at-once {a} wait {w} reported {b} status {st}\n'
                   for r, (a, w, b, st) in enumerate(rows)) + 'SMP-STOP-SEAM done\n'


def cont_lines(rows=None):
    rows = rows or [('none', 'none')] * 3
    return ''.join(f'SMP-STOP-CONT round {r} pid 32 sigchld {c} waitid {w}\n' for r, (c, w) in enumerate(rows)) + \
        'SMP-STOP-CONT done\n'


def stop_late_text(word=True, stops=None, decided=None, seam=None, cont=None, seam_decided=None, cont_decided=None):
    t = head() + 'testwords: pax.smpdebug (a test kernel): lock-ranks checked\n'
    if word:
        t += 'testwords: pax.stoplate=20 ms (a test kernel): a stopped process\'s running threads stay running 20 ms\n'
    t += stops if stops is not None else stop_lines(stop_us=[24000, 21000, 29000, 20500, 26000])
    t += 'SMP-SIGNAL done\n'
    t += decided if decided is not None else decided_lines()
    t += seam if seam is not None else seam_lines()
    t += seam_decided if seam_decided is not None else decided_lines(31, 19, [(1, 1)] * 3)
    t += cont if cont is not None else cont_lines()
    t += cont_decided if cont_decided is not None else decided_lines(32, 19, [(1, 1)] * 3)
    return t + tail()


PLAIN, LATE = {'SMP-SIGNAL', 'SMP-STOP-TTY'}, {'SMP-SIGNAL-LATE', 'SMP-STOP-SEAM', 'SMP-STOP-CONT'}
for n in (2, 4):
    case(f'stop-plain green at {n}', stop_plain_text(), ['--kind', 'stop-plain', '--smp', str(n)], PLAIN, set())
    case(f'stop-late green at {n} (the fix)', stop_late_text(), ['--kind', 'stop-late', '--smp', str(n)], LATE, set())
case('stop-plain: the plant stopreach, no RESCHED for any stop: red in both rows',
     stop_plain_text(decided=decided_lines(pairs=[(1, 0)] * 5),
                     tty_decided=decided_lines(40, 21, [(2, 0)]) + decided_lines(40, 22, [(2, 0)])),
     ['--kind', 'stop-plain', '--smp', '4'], set(), PLAIN, why=r'a stop sent 0 RESCHEDs with 1 of')
case('stop-plain: stopreach under TCG is red too (a count, not a time)',
     stop_plain_text(decided=decided_lines(pairs=[(1, 0)] * 5),
                     tty_decided=decided_lines(40, 21, [(2, 0)]) + decided_lines(40, 22, [(2, 0)])),
     ['--kind', 'stop-plain', '--smp', '4'], set(), PLAIN, meta=TCG, why=r'a stop sent 0 RESCHEDs')
case('stop-plain: one RESCHED short of two threads running elsewhere: red',
     stop_plain_text(tty_decided=decided_lines(40, 21, [(2, 1)]) + decided_lines(40, 22, [(2, 2)])),
     ['--kind', 'stop-plain', '--smp', '4'], {'SMP-SIGNAL'}, {'SMP-STOP-TTY'}, why=r'signal 21: a stop sent 1 RESCHEDs with 2')
case('stop-plain: nothing running elsewhere, none sent: green',
     stop_plain_text(decided=decided_lines(pairs=[(0, 0)] * 5)), ['--kind', 'stop-plain', '--smp', '2'], PLAIN, set())
case('stop-plain: a decision line missing: red', stop_plain_text(decided=decided_lines(pairs=[(1, 1)] * 4)),
     ['--kind', 'stop-plain', '--smp', '4'], {'SMP-STOP-TTY'}, {'SMP-SIGNAL'}, why=r'4 decision lines for pid 30 sig 19, want 5')
case('stop-plain: a background thread ran on after SIGTTIN\'s status: red', stop_plain_text(tty=tty_lines(held=('no', 'yes'))),
     ['--kind', 'stop-plain', '--smp', '4'], {'SMP-SIGNAL'}, {'SMP-STOP-TTY'}, why=r'signal 21: not held')
case('stop-plain: SIGTTOU stopped with the wrong status: red', stop_plain_text(tty=tty_lines(status=['0x157f', '0x137f'])),
     ['--kind', 'stop-plain', '--smp', '4'], {'SMP-SIGNAL'}, {'SMP-STOP-TTY'}, why=r'signal 22: the stop and continue')
case('stop-plain: no SIGTTOU round: red', stop_plain_text(tty=tty_lines(sigs=(21,), held=('yes',))),
     ['--kind', 'stop-plain', '--smp', '4'], {'SMP-SIGNAL'}, {'SMP-STOP-TTY'}, why=r'want SIGTTIN then SIGTTOU')
trunk_late = dict(stops=stop_lines(held='no', stop_us=[120, 90, 150, 80, 110]),
                  seam=seam_lines([('T', '0x137f', 'T', '0x137f')] * 3),
                  cont=cont_lines([('CLD_STOPPED/19', 'CLD_CONTINUED')] * 3))
case('stop-late at trunk: the report made at the decision, every row red', stop_late_text(**trunk_late),
     ['--kind', 'stop-late', '--smp', '4'], set(), LATE, why=r'SIGSTOP not held.*\(5 of 5 so\)')
case('stop-late at trunk: reported inside the window, named so', stop_late_text(**trunk_late),
     ['--kind', 'stop-late', '--smp', '4'], set(), LATE, why=r'a stop reported 120 us after its kill, inside the word')
case('stop-late at trunk: wait4 reported the stop inside the window', stop_late_text(**trunk_late),
     ['--kind', 'stop-late', '--smp', '4'], set(), LATE, why=r'inside the window /proc said T and wait4 0x137f')
case('stop-late at trunk: the early continue told the parent', stop_late_text(**trunk_late),
     ['--kind', 'stop-late', '--smp', '4'], set(), LATE, why=r'a SIGCONT inside the window told the parent: SIGCHLD CLD_STOPPED/19')
case('stop-late without the word\'s line: unforced, red', stop_late_text(word=False),
     ['--kind', 'stop-late', '--smp', '4'], LATE - {'SMP-SIGNAL-LATE'}, {'SMP-SIGNAL-LATE'}, why=r'the word did not act')
case('stop-late: /proc read R inside the window: red', stop_late_text(seam=seam_lines([('R', '0', 'T', '0x137f')] * 3)),
     ['--kind', 'stop-late', '--smp', '4'], LATE - {'SMP-STOP-SEAM'}, {'SMP-STOP-SEAM'}, why=r'/proc said R and wait4 0')
case('stop-late: a continue reported after an early SIGCONT: red', stop_late_text(cont=cont_lines([('none', 'CLD_CONTINUED')] * 3)),
     ['--kind', 'stop-late', '--smp', '4'], LATE - {'SMP-STOP-CONT'}, {'SMP-STOP-CONT'}, why=r'waitid CLD_CONTINUED')
case('stop-late: the plant stopreach sends no RESCHED: red by the count', stop_late_text(decided=decided_lines(pairs=[(1, 0)] * 5)),
     ['--kind', 'stop-late', '--smp', '4'], LATE - {'SMP-SIGNAL-LATE'}, {'SMP-SIGNAL-LATE'}, why=r'a stop sent 0 RESCHEDs')
# a stop decided with nothing of the process running elsewhere is told at once, rightly: its round is printed, not
# judged against the window; too few rounds in the window is red
case('stop-late: two stops decided with nothing elsewhere, told at once: not judged, green',
     stop_late_text(stops=stop_lines(stop_us=[24000, 90, 29000, 120, 26000]),
                    decided=decided_lines(pairs=[(1, 1), (0, 0), (1, 1), (0, 0), (1, 1)])),
     ['--kind', 'stop-late', '--smp', '4'], LATE, set(), says=r'2 of 5 stops decided with nothing running elsewhere')
case('stop-late: three stops decided with nothing elsewhere: the window not reached, red',
     stop_late_text(stops=stop_lines(stop_us=[24000, 90, 29000, 120, 110]),
                    decided=decided_lines(pairs=[(1, 1), (0, 0), (1, 1), (0, 0), (0, 0)])),
     ['--kind', 'stop-late', '--smp', '4'], LATE - {'SMP-SIGNAL-LATE'}, {'SMP-SIGNAL-LATE'}, why=r'2 of 5 stops decided with a thread')
case('stop-late: a seam round decided with nothing elsewhere, reported at once: not judged, green',
     stop_late_text(seam=seam_lines([('T', '0', 'T', '0x137f'), ('T', '0x137f', 'T', '0x137f'), ('T', '0', 'T', '0x137f')]),
                    seam_decided=decided_lines(31, 19, [(1, 1), (0, 0), (1, 1)])),
     ['--kind', 'stop-late', '--smp', '4'], LATE, set())
case('stop-late: one seam round of three in the window: red',
     stop_late_text(seam_decided=decided_lines(31, 19, [(1, 1), (0, 0), (0, 0)])),
     ['--kind', 'stop-late', '--smp', '4'], LATE - {'SMP-STOP-SEAM'}, {'SMP-STOP-SEAM'}, why=r'1 of 3 seam rounds decided')
case('stop-late: a continue round decided with nothing elsewhere, its continue told: not judged, green',
     stop_late_text(cont=cont_lines([('none', 'none'), ('CLD_STOPPED/19+1', 'CLD_CONTINUED'), ('none', 'none')]),
                    cont_decided=decided_lines(32, 19, [(1, 1), (0, 0), (1, 1)])),
     ['--kind', 'stop-late', '--smp', '4'], LATE, set())


# A present 1024-page munmap with a sibling on another processor. Reads 7 and 8
# bracket the call; the request and release counters must both advance together.
def batch_lines(b):
    d = dict(asked=4, pages=1024, us=2100, ret='ok', a=1, b=0, cut=(), repeat=False, duplicate=False, reversed=False)
    d.update(b or {})

    def read(k, took, gave):
        return (f'SMP-MEM klock {k} begin\nlock-ranks checked\nlockall shoot took {took} gave {gave} contended 0 slow 0 '
                f'spin 0 hold 0 longest 0 longwait 0 cpu 0\nSMP-MEM klock {k} end\n')
    before = '' if 'before' in d['cut'] else read(7, 5000, 5000)
    after = '' if 'after' in d['cut'] else read(8, 5000 + d['asked'], 5000 + d.get('gave', d['asked']))
    if 'counts' in d['cut']:
        before = before.replace('lockall shoot', 'lockall absent')
        after = after.replace('lockall shoot', 'lockall absent')
    t = after + before if d['reversed'] else before + after
    if d['duplicate']:
        t += before
    line = (f'SMP-MEM batch pages {d["pages"]} munmap-us {d["us"]} munmap-ret {d["ret"]} a-cpu {d["a"]} '
            f'b-cpu {d["b"]}\n')
    if 'line' not in d['cut']:
        t += line * (2 if d['repeat'] else 1)
    return t


# pax#850 (MM-SPIN-UNDER-KLOCK): the copy convoy, after MEM-SHOOT-BATCH's step: reads 11 and 12 around it, each with
# the mm class's `lockall` line (`waits`: its contended takes between them) and the `mmspin` line, then the step's line.
# `gate`: the fix's `mmgate waits` at the two reads (None leaves the line out, as trunk writes the reads); `cut`
# ('line': no step line; 'reads': no reads); `fault`, a PANIC line in place of the step's lines and all after them.
def copy_lines(c):
    d = dict(waits=0, maps=8, clock=4000, tod=4000, pipe=4000, poll=4000, ioctl=4000, sleep=4000, a=('1', '1'),
             b=('0', '0'), gate=None, cut=(), fault=None)
    d.update(c or {})

    def read(k, took, cont, other, gate):
        g = '' if gate is None else f'mmgate waits {gate}\n'
        return (f'SMP-MEM klock {k} begin\nlock-ranks checked\nlockall mm took {took} gave {took} contended {cont} '
                f'slow 0 spin {other} hold 900000 longest 9000 longwait 40000 cpu 1\nmmspin mem 0 fault 0 exec 0 '
                f'other {other}\n{g}SMP-MEM klock {k} end\n')
    if d['fault']:
        return d['fault'] + '\n'
    gb, ge = d['gate'] if d['gate'] is not None else (None, None)
    t = '' if 'reads' in d['cut'] else read(11, 5000, 3, 70000, gb)
    if 'line' not in d['cut']:
        t += (f'SMP-MEM copyconvoy maps {d["maps"]} clock {d["clock"]} tod {d["tod"]} pipe {d["pipe"]} poll {d["poll"]} '
              f'ioctl {d["ioctl"]} sleep {d["sleep"]} a-cpu {d["a"][0]} {d["a"][1]} b-cpu {d["b"][0]} {d["b"][1]}\n')
    if 'reads' not in d['cut']:
        t += read(12, 5000 + 24000, 3 + d['waits'], 70000 + 900000 * d['waits'], ge)
    return t


# pax#851 (KLOCK-OVERTAKES): after the copy convoy, reads 13 and 14 around a getppid thread a processor, each with the
# test build's `klock-overtakes` line (since the boot), then the step's line. `mx` None: n - 1 (a fair lock's bound);
# `cut` ('line', 'reads', 'old': reads without the overtakes line).
def overtake_lines(n, o):
    d = dict(mx=None, passed=0, pmax=0, takes=900000, calls=400000, running=n, threads=n, cut=(), overs='same')
    d.update(o or {})
    mx = n - 1 if d['mx'] is None else d['mx']

    def read(k, m, p, q, t):
        # pax#851's fix adds ` overs O` (kernel/klock's pass-overs): by default as many as the entries passed over; None
        # leaves it out (the red row's own commit, before the fix)
        o = '' if d['overs'] is None else f' overs {p if d["overs"] == "same" else d["overs"]}'
        line = '' if 'old' in d['cut'] else f'klock-overtakes max {m} passed {p} passed-max {q} takes {t}{o}\n'
        return f'SMP-MEM klock {k} begin\nklock-ledger tsc {k * 1000000}\n{line}SMP-MEM klock {k} end\n'
    t = '' if 'reads' in d['cut'] else read(13, min(mx, 3), 0, 0, 500000)
    if 'line' not in d['cut']:
        t += f'SMP-MEM overtakes threads {d["threads"]} calls {d["calls"]} running {d["running"]}\n'
    if 'reads' not in d['cut']:
        t += read(14, mx, d['passed'], d['pmax'], d['takes'])
    return t


# The kernel lock's wait counters (KLOCK-WAIT-COUNT, KLOCK-FREE-COUNT), after the overtakes: the reads around A's slow
# call (B's processor's counters before and after), the step's line, then /proc/pax-klock 15, the reads around the
# stall rounds (A's processor's), the rounds' line and /proc/pax-klock 16 with the test kernel's `turnstall` counts. By
# default green: a 2.5 s call, B's processor waiting 5 ms less; 20 rounds sent of a 60,000-cycle stall under a
# 200,000-cycle bound, A's processor free 0.9 of 20 x 60,000. `cut`: 'ts' (no turnstall line), 'old' (a kernel
# before the counters: no words).
def klock_lines(n, o):
    d = dict(d=int(2.5 * HZ), dw=None, df=1000, dk=3, a=(0, 0), b=(1, 1), calls=90000, cut=(), stall=60000, sent=20,
             none=0, late=0, pc=200000, ff=None, fw=None, overs=0, rounds=20)
    d.update(o or {})
    ms = HZ // 1000
    dw = d['d'] - 5 * ms if d['dw'] is None else d['dw']
    (a0, a1), (b0, b1) = d['a'], d['b']
    old = 'old' in d['cut']
    base = (1000000, 2000, 50)
    ka = None if old else {b0: base}
    kb = None if old else {b0: (base[0] + dw, base[1] + d['df'], base[2] + d['dk'])}
    t = block('klockwait-1', proc(n, klock=ka, pc=d['pc'])) + block('klockwait-2', proc(n, klock=kb, pc=d['pc']))
    t += f'SMP-MEM klockwait slow-cycles {d["d"]} hz {HZ} a-cpu {a0} {a1} b-cpu {b0} {b1} calls {d["calls"]}\n'
    each = min(d['stall'], d['pc'])
    ff = d['sent'] * each * 9 // 10 if d['ff'] is None else d['ff']
    fw = ff + 100000 if d['fw'] is None else d['fw']

    def ts(sent, none, late):
        return '' if 'ts' in d['cut'] else f'turnstall cycles {d["stall"]} sent {sent} none {none} late {late}\n'
    t += f'SMP-MEM klock 15 begin\nklock-ledger tsc 1000\n{ts(0, 0, 0)}SMP-MEM klock 15 end\n'
    fa = None if old else {a0: (3000000, 4000, 70)}
    fb = None if old else {a0: (3000000 + fw, 4000 + ff, 70 + d['sent'])}
    t += block('klockfree-1', proc(n, klock=fa, pc=d['pc'])) + block('klockfree-2', proc(n, klock=fb, overs=d['overs'], pc=d['pc']))
    t += f'SMP-MEM klockfree rounds {d["rounds"]} hz {HZ} a-cpu {a0} {a1} b-cpu {b0} {b1} calls {d["calls"]}\n'
    t += f'SMP-MEM klock 16 begin\nklock-ledger tsc 2000\n{ts(d["sent"], d["none"], d["late"])}SMP-MEM klock 16 end\n'
    return t


def mem_text(n, before=400000, after=None, corrupt=0, failed=0, missing=0, left=0, brk=None, tlb=None, convoy=True,
             stop=True, bad='', klw=(60000, 60000), slow=None, window=False, busy=None, slowcall=True, keys2=None,
             vfork=None, audit=None, forced=False, mm=None, cv=None, cvklw=89100000, mmspin=(0.0, 0.0), mmoff=None,
             guards=None, pty=None, batch=None, restart=None, stackonce=None, copy=None, overtakes=None, klk=None,
             ready=None):
    # stage 3a, unit 2: `forced`, the plants' forcing words on the command line (their testwords lines); `mm` =
    # (longwait cycles, who), the mm word among the churn's lock lines with its longest wait and that wait's calls;
    # `cv` = (mmap us, brk us), the convoy's figures; `cvklw`, the convoy window's longest kernel lock wait (cycles)
    after = before if after is None else after
    procs, threads = n, n + n // 2
    p = proc(n)
    t = SMPDEBUG + (SLOWCALL if slowcall else '') + (FORCED if forced else '') + head('memory') + block('start', p)
    t += active_line(n)
    if pty is not False:  # #589's pty runs, first in the memory step: each case's line, then the count
        t += pty_lines(pty)
    t += f'SMP-MEM churn before free-kb {before}\n'
    t += f'SMP-MEM klock 0 begin\n{win(mem_lines(n, 0, klw=klw[0], mm=mm, mmspin=mmspin, mmoff=mmoff), window)}SMP-MEM klock 0 end\n'
    # stage 3a, unit 2 (§7): the frames audit, read halfway through the churn (/proc/pax-frames, the test build's)
    if audit is not False:
        au = dict(spaces=n + 1, leaves=4200, unmarked=0, doubled=0, outside=0, exempt=37)
        au.update(audit or {})
        body = au.pop('body', None) or (f'frames-audit spaces {au["spaces"]} leaves {au["leaves"]} unmarked {au["unmarked"]} '
                                        f'doubled {au["doubled"]} outside {au["outside"]} exempt {au["exempt"]}\n')
        t += f'SMP-MEM audit begin\n{body}SMP-MEM audit end\n'
    if ready is not False:  # the release once every churner thread is set up: (ready, of)
        rr = ready or (threads, threads)
        t += f'SMP-MEM churn ready {rr[0]} of {rr[1]} waited-ms 40\n'
    k = 0
    for i in range(procs):
        for j in range(2 if i % 2 else 1):
            if k >= threads - missing:
                break
            c = corrupt if k == 1 else 0
            t += (f'SMP-MEM churner pid {10 + i} tid {100 + k} ops 900 mmap 300 munmap 280 mprotect 200 '
                  f'brk {120 if j == 0 else 0} corrupt {c} failed {failed if k == 0 else 0}'
                  + (f' slowest {slow[k]}' if slow and k in slow else '') + '\n')
            k += 1
    t += f'SMP-MEM churn processes {procs} threads {threads} ms 2000\n'
    t += f'SMP-MEM churn after free-kb {after} settle-ms 20 left {left}\n'
    t += f'SMP-MEM klock 1 begin\n{win(mem_lines(n, 1, klw=klw[1], mm=mm, mmspin=mmspin, mmoff=mmoff), window)}SMP-MEM klock 1 end\n'
    b = dict(before=300000, after=300000, pages=40, below=40, above='yes')
    b.update(brk or {})
    t += f'SMP-MEM brk before free-kb {b["before"]}\n'
    t += (f'SMP-MEM brk rounds 3000 base 0x601000 final 0x629000 pages {b["pages"]} below-ok {b["below"]} '
          f'above-faulted {b["above"]}\n')
    t += f'SMP-MEM brk after free-kb {b["after"]} settle-ms 10 left 0\n'
    if stackonce is not False:  # px203: STACK-SMP-ONCE, a thread a processor over 64 untouched stack pages
        so = dict(threads=n, pages=64, marks=n * 64, of=n * 64, free=256, promise=256)
        so.update(stackonce or {})
        t += (f'SMP-MEM stackonce threads {so["threads"]} pages {so["pages"]} marks {so["marks"]} of {so["of"]} '
              f'free-drop-kb {so["free"]} promise-drop-kb {so["promise"]}\n')
    tl = dict(rounds=64, faulted=64, stale=0, timeout=0, apart=60, ranges=True, unmaps='6 6 6 6 5 5', protects='5 5 5 5 5 5')
    tl.update(tlb or {})
    t += ''.join(f'SMP-MEM tlb rounds {tl["rounds"]} faulted {tl["faulted"]} stale {tl["stale"]} timeout {tl["timeout"]} '
                 f'apart {tl["apart"]}\n' for _ in [0])
    if tl['ranges']:
        t += f'SMP-MEM tlb-ranges pages 1 32 33 256 257 1024 unmaps {tl["unmaps"]} protects {tl["protects"]}\n'
    if convoy:
        t += f'SMP-MEM klock 2 begin\n{win(mem_lines(n, 1, klw=klw[1]), window)}SMP-MEM klock 2 end\n'
        mu, bu = cv or (30000, 29700)
        t += f'SMP-MEM convoy mmap-us {mu} mmap-ret ok brk-us {bu} brk-late-us 200 a-cpu 0 b-cpu 1\n'
        k3 = mem_lines(n, 1, klw=cvklw)
        if keys2:
            k3 = k3.replace('key sys:1 ', f'key {keys2} ')
        t += f'SMP-MEM klock 3 begin\n{win(k3, window)}SMP-MEM klock 3 end\n'
    if vfork is not False:  # §4's case for kind 5: a vfork child's brk under its parent's word
        v = dict(rounds=200, ok=200, bad=0, ops=900)
        v.update(vfork or {})
        t += f'SMP-MEM vfork rounds {v["rounds"]} ok {v["ok"]} bad {v["bad"]} churn-ops {v["ops"]}\n'
    if busy is not False:
        t += busy_lines(busy)
    if batch is not False:
        t += batch_lines(batch)
    if copy is not False:  # pax#850: the copy convoy, before the guards
        t += copy_lines(copy)
        if copy and copy.get('fault'):
            return t
    if overtakes is not False:  # pax#851: a getppid thread a processor, after the copy convoy
        t += overtake_lines(n, overtakes)
    if klk is not False:  # the kernel lock's wait counters, after the overtakes
        t += klock_lines(n, klk)
    if guards is not False:  # amendment 12: the entry's wait as its space passes (vforkwait) and as its area moves
        t += guard_lines(guards, forced)
    # stage 3a.3: the shared retry's step, after the guards (a fault in their step ends the boot before it)
    if restart is not False and not (guards and guards.get('fault')):
        t += restart_lines(restart, forced, n)
    t += bad
    t += 'SMP-MEM end workers 1 threads 2\nSMP-END asking reboot(2) halt\n'
    t += (f'cpus: {n - 1} application processors stopped for the end\n' if stop else '')
    t += 'PAX: the end: SIGTERM to 2 processes, 2 ended within 0 ms\n'
    t += 'user: smpprobe pid 1 reboot(2): the volumes written and marked clean; halting\nhalt\n'
    return t


MEM = {'MEM-FRAMES-EXACT', 'MEM-BRK-ONE', 'MEM-TLB', 'MEM-CONVOY', 'MEM-END', 'LOCK-WAIT', 'KLOCK-WAIT', 'LOCK-RANK-CLEAN',
       'MEM-SHOOT-BATCH', 'STACK-SMP-ONCE'}
for n in (2, 16):
    case(f'memory at {n}: every row green', mem_text(n), ['--kind', 'memory', '--smp', str(n), '--lockled'], MEM, set())
MM2 = ['--kind', 'memory', '--smp', '2', '--lockled']
case('memory: green, what MEM-FRAMES-EXACT read said', mem_text(2), MM2, MEM, set(),
     says=r'^PASS MEM-FRAMES-EXACT smp=2 memory: free memory 400000 kB before the churn and after it \(settled in 20 ms\); '
          r'3 threads of 2 processes, 2700 calls, no stamp of another found')
case('memory: free memory 4 kB short after the churn: MEM-FRAMES-EXACT red (framesgap\'s shape)',
     mem_text(2, after=399996), MM2, MEM - {'MEM-FRAMES-EXACT'}, {'MEM-FRAMES-EXACT'},
     why=r'free memory after the churn 399996 kB, before it 400000 kB: 4 kB lost')
case('memory: free memory 4 kB more after the churn (a frame freed twice): red', mem_text(2, after=400004), MM2,
     MEM - {'MEM-FRAMES-EXACT'}, {'MEM-FRAMES-EXACT'}, why=r'4 kB gained')
case('memory: a churner found another\'s stamp: red', mem_text(2, corrupt=3), MM2, MEM - {'MEM-FRAMES-EXACT'},
     {'MEM-FRAMES-EXACT'}, why=r'a churner found another\'s stamp in its pages: pid 11 tid 101 corrupt 3')
case('memory: a churner line missing: red', mem_text(2, missing=1), MM2, MEM - {'MEM-FRAMES-EXACT'},
     {'MEM-FRAMES-EXACT'}, why=r'2 of 3 churner lines')
case('memory: the churners released before any was ready (the plant\'s shape): red',
     mem_text(2, ready=(0, 3)), MM2, MEM - {'MEM-FRAMES-EXACT'}, {'MEM-FRAMES-EXACT'},
     why=r'released before every churner was ready: 0 of 3')
case('memory: no churn ready line (a probe before the release): red', mem_text(2, ready=False), MM2,
     MEM - {'MEM-FRAMES-EXACT'}, {'MEM-FRAMES-EXACT'}, why=r'0 `churn ready` lines, want 1')
case('memory: a churner\'s call failed: red', mem_text(2, failed=2), MM2, MEM - {'MEM-FRAMES-EXACT'},
     {'MEM-FRAMES-EXACT'}, why=r'a churner\'s calls failed: pid 10 tid 100 failed 2')
case('memory: the churners still on a processor after 2 s: red', mem_text(2, left=1), MM2, MEM - {'MEM-FRAMES-EXACT'},
     {'MEM-FRAMES-EXACT'}, why=r'1 processors still ran a churner after the settle')
case('memory: a page under the final break not mapped: MEM-BRK-ONE red', mem_text(2, brk=dict(below=39)), MM2,
     MEM - {'MEM-BRK-ONE'}, {'MEM-BRK-ONE'}, why=r'39 of the 40 pages under the final break read and written')
case('memory: the page above the final break mapped: MEM-BRK-ONE red', mem_text(2, brk=dict(above='no')), MM2,
     MEM - {'MEM-BRK-ONE'}, {'MEM-BRK-ONE'}, why=r'the page above the final break did not fault')
case('memory: a frame lost to the brk race: MEM-BRK-ONE red (brkgap\'s shape)', mem_text(2, brk=dict(after=299996)),
     MM2, MEM - {'MEM-BRK-ONE'}, {'MEM-BRK-ONE'}, why=r'free memory after the race 299996 kB, before it 300000 kB')
# px203: STACK-SMP-ONCE, the stack's untouched pages backed once each by racing threads
case('memory: a stack page backed twice loses a mark: STACK-SMP-ONCE red', mem_text(16, stackonce=dict(marks=1023, free=260)),
     ['--kind', 'memory', '--smp', '16', '--lockled'], MEM - {'STACK-SMP-ONCE'}, {'STACK-SMP-ONCE'},
     why=r'1023 of the 1024 marks in the stack pages')
case('memory: the stack backed at exec (the base kernel): STACK-SMP-ONCE red', mem_text(2, stackonce=dict(free=0, promise=0)),
     MM2, MEM - {'STACK-SMP-ONCE'}, {'STACK-SMP-ONCE'}, why=r'MemFree fell 0 kB, 256 wanted')
case('memory: the stack\'s frames taken past the promise: STACK-SMP-ONCE red', mem_text(2, stackonce=dict(promise=0)), MM2,
     MEM - {'STACK-SMP-ONCE'}, {'STACK-SMP-ONCE'}, why=r'the promise fell 0 kB, 256 wanted')
case('memory: one thread alone: STACK-SMP-ONCE red', mem_text(2, stackonce=dict(threads=1, marks=64, of=64)), MM2,
     MEM - {'STACK-SMP-ONCE'}, {'STACK-SMP-ONCE'}, why=r'1 threads over 64 pages')
case('memory: no stackonce line: STACK-SMP-ONCE red', mem_text(2, stackonce=False), MM2, MEM - {'STACK-SMP-ONCE'},
     {'STACK-SMP-ONCE'}, why=r'no `SMP-MEM stackonce` line')
for name, change in (
        ('missing range coverage', dict(ranges=False)),
        ('missing long tail unmap', dict(unmaps='6 6 6 6 5 0')),
        ('missing reload protection', dict(protects='5 5 0 5 5 5')),
        ('wrong unmap distribution', dict(unmaps='7 5 6 6 5 5'))):
    case(f'memory: {name}: MEM-TLB red', mem_text(2, tlb=change), MM2,
         MEM - {'MEM-TLB'}, {'MEM-TLB'}, why=r'range coverage')
case('memory: a stale read after the unmap: MEM-TLB red (noshoot\'s shape)', mem_text(2, tlb=dict(faulted=61, stale=3)),
     MM2, MEM - {'MEM-TLB'}, {'MEM-TLB'}, why=r'3 of 64 rounds read the page after its mapping change returned')
case('memory: a round neither faulted nor read: MEM-TLB red', mem_text(2, tlb=dict(faulted=63, timeout=1)), MM2,
     MEM - {'MEM-TLB'}, {'MEM-TLB'}, why=r'1 rounds neither faulted nor read in 5 s')
case('memory: TLB green, the rounds said', mem_text(2), MM2, MEM, set(),
     says=r'^PASS MEM-TLB smp=2 memory: 64 rounds, each reader\'s load after the mapping change faulted; reader and unmapper seen '
          r'on two processors in 60')
case('memory: the convoy printed, the sibling\'s wait against the mmap', mem_text(2), MM2, MEM, set(),
     says=r'^PASS MEM-CONVOY smp=2 memory: the eager 64 MiB mmap took 30\.0 ms; its sibling\'s brk, 0\.2 ms after it '
          r'began, waited 29\.7 ms \(0\.99 of it\); the longest kernel lock wait since the boot 29\.70 ms \(cpu \d+\)')
case('memory: no convoy line: MEM-CONVOY red', mem_text(2, convoy=False), MM2, MEM - {'MEM-CONVOY'}, {'MEM-CONVOY'},
     why=r'no `SMP-MEM convoy` line')
case('memory: the end with every processor stopped and no panic: MEM-END green', mem_text(16),
     ['--kind', 'memory', '--smp', '16', '--lockled'], MEM, set(),
     says=r'^PASS MEM-END smp=16 memory: the end asked while another process unmapped: 15 application processors stopped')
case('memory: no stop line at the end: MEM-END red', mem_text(2, stop=False), MM2, MEM - {'MEM-END'}, {'MEM-END'},
     why=r'no `cpus: 1 application processors stopped for the end`')
# These cases are committed before the batch row is implemented.
for n, args in ((2, MM2), (16, ['--kind', 'memory', '--smp', '16', '--lockled'])):
    case(f'memory {n}: four requests for 1024 pages: MEM-SHOOT-BATCH green', mem_text(n), args, MEM, set(),
         says=r'^PASS MEM-SHOOT-BATCH .*1024 pages unmapped in 2\.1 ms asked 4 shootdown requests \(at most 4\)')
    case(f'memory {n}: one request per page: MEM-SHOOT-BATCH red', mem_text(n, batch=dict(asked=1024)), args,
         MEM - {'MEM-SHOOT-BATCH'}, {'MEM-SHOOT-BATCH'}, why=r'asked 1024 shootdown requests \(at most 4')
for name, change, why in (
        ('one request over the bound', dict(asked=5), r'asked 5 shootdown requests'),
        ('no request', dict(asked=0), r'not forced:.*no shootdown request'),
        ('counter moved backwards', dict(asked=-1), r'counters moved backwards'),
        ('request not released', dict(gave=3), r'request/release deltas differ'),
        ('release without request', dict(gave=5), r'request/release deltas differ'),
        ('wrong page count', dict(pages=1023), r'1023 pages, want 1024'),
        ('no pages', dict(pages=0), r'0 pages, want 1024'),
        ('same processor', dict(a=0, b=0), r'not forced:.*distinct processors'),
        ('sibling processor missing', dict(a='-'), r'not forced:.*distinct processors'),
        ('sibling processor negative', dict(a=-1), r'not forced:.*distinct processors'),
        ('sibling processor outside guest', dict(a=2), r'not forced:.*distinct processors'),
        ('caller processor outside guest', dict(b=2), r'not forced:.*distinct processors'),
        ('processor malformed', dict(a='bad'), r'not forced:.*distinct processors'),
        ('munmap failed', dict(ret='errno-12'), r'the munmap failed: errno-12'),
        ('batch line missing', dict(cut=('line',)), r'exactly one `SMP-MEM batch` line'),
        ('batch line repeated', dict(repeat=True), r'exactly one `SMP-MEM batch` line'),
        ('before read missing', dict(cut=('before',)), r'exactly one ordered pair.*7 and 8'),
        ('after read missing', dict(cut=('after',)), r'exactly one ordered pair.*7 and 8'),
        ('before read repeated', dict(duplicate=True), r'exactly one ordered pair.*7 and 8'),
        ('reads reversed', dict(reversed=True), r'exactly one ordered pair.*7 and 8'),
        ('shoot counter missing', dict(cut=('counts',)), r'no shoot word counts')):
    case(f'memory: {name}: MEM-SHOOT-BATCH red', mem_text(2, batch=change), MM2,
         MEM - {'MEM-SHOOT-BATCH'}, {'MEM-SHOOT-BATCH'}, why=why)
case('memory: one request for the whole range: MEM-SHOOT-BATCH green', mem_text(2, batch=dict(asked=1)), MM2, MEM, set(),
     says=r'^PASS MEM-SHOOT-BATCH .*asked 1 shootdown requests')

case('memory: a shootdown not answered: MEM-END red (a bad line at the end)',
     mem_text(2, bad='PANIC cpus: a processor did not answer a shootdown in 1 s, cpu  0x0000000000000001\n'), MM2,
     MEM - {'MEM-END'}, {'MEM-END'}, why=r'the kernel said: .*did not answer a shootdown')
case('memory: the churn\'s longest waits printed against the prediction for the head', mem_text(2), MM2, MEM, set(),
     says=r'^PASS KLOCK-WAIT smp=2 memory: the churn: spin over the window\'s wall by processor \[33\.0, 33\.0\]%; longest '
          r'single wait since the boot 0\.02 ms \(cpu \d\), within the prediction for the head \(6 ms at 2\)')
case('memory: a churn wait past the prediction is said so, still printed', mem_text(2, klw=(60000, 30000000)), MM2,
     MEM, set(), says=r'^PASS KLOCK-WAIT smp=2 memory: .*longest single wait since the boot 10\.00 ms \(cpu \d\), past '
                      r'the prediction for the head \(6 ms at 2\)')
case('memory: no mm word in this kernel, said', mem_text(2), MM2, MEM, set(),
     says=r'^PASS LOCK-WAIT smp=2 memory: the churn: console spin .*; no mm word \(the kernel lock serializes the calls\)')
# pax#572: one mmap held the kernel lock 293-337 ms in the churn at trunk. Each churner thread names its slowest call
# (the call, its pages, its microseconds, the APIC ID it ran on before and after, CPUID's), and the memory kind prints
# KLOCK-HOLDS over the churn's window; the test kernel counts its longest holds and waits since the previous read
# (`longest since-read`), so the boot's first hold no longer stands in a window's longest.
case('memory: the slowest call named in MEM-FRAMES-EXACT\'s text', mem_text(2, slow={0: 'mmap pages 1024 us 337000 apic 0 0',
     1: 'munmap pages 3 us 90 apic 1 1'}), MM2, MEM, set(),
     says=r'^PASS MEM-FRAMES-EXACT smp=2 memory: .*; the slowest call: mmap of 1024 pages, 337\.0 ms \(pid 10 tid 100\), on '
          r'apic 0 before it and apic 0 after')
case('memory: the churn\'s holds printed by key over the window', mem_text(2, window=True), MM2, MEM | {'KLOCK-HOLDS'},
     set(), says=r'^PASS KLOCK-HOLDS smp=2 memory: the churn: the lock held 0\.30 of the window; sys:1 0\.50 of the holds.*'
                 r'longest in the window')
case('memory: the longest wait counted since the read, said so', mem_text(2, window=True), MM2, MEM, set(),
     says=r'^PASS KLOCK-WAIT smp=2 memory: the churn: .*longest single wait in the window 0\.02 ms \(cpu \d\), within the '
          r'prediction for the head \(6 ms at 2\)')
case('ledger: the longest wait since the read: the window\'s, not the boot\'s', SMPDEBUG + ledger_text(4, snaps=[
     win(x, True) for x in lock_snaps2(4, lw=(3, 45000))]), LK4, LOCKS, set(),
     says=r"^PASS KLOCK-WAIT smp=4 ledger: spin over the window's wall by processor \[33\.0, 33\.0, 33\.0, 33\.0\]%; longest single "
          r'wait in the window 15\.0 us \(cpu 3\) \(printed\)')
case('ledger: each word\'s longest wait since the read said so', SMPDEBUG + ledger_text(4, snaps=[
     win(x, True) for x in lock_snaps2(4, spin=0.02, cont=5, slow=1)]), LK4, LOCKS, set(),
     says=r'^PASS LOCK-WAIT smp=4 ledger: console spin 8\.00% .*, longest single wait in the window 10\.0 us \(cpu 2\)')
# Stage 3a, unit 2, amendment 2: MEM-SHOOT-BUSY, a shootdown that reaches a sibling inside a long kernel-lock call;
# SHOOT-EXPOSURE (printed), the longest kernel lock hold of a call other than the memory calls over each window.
MEMB = MEM | {'MEM-SHOOT-BUSY'}
case('memory: a shootdown waits past 1 s for a sibling busy under the kernel lock, said: MEM-SHOOT-BUSY green',
     mem_text(2), MM2, MEMB, set(),
     says=r'^PASS MEM-SHOOT-BUSY smp=2 memory: B\'s munmap of 4096 pages returned after 2499\.0 ms while A \(cpu 1\) was '
          r'2500\.0 ms in a kernel-lock call; the kernel waited 2499\.0 ms for cpu 1, busy under the kernel lock, and '
          r'did not panic')
case('memory: the requester panics at 1 s (the head before the fix): MEM-SHOOT-BUSY red',
     mem_text(2, busy=dict(said=False, line=False), stop=False,
              bad='PANIC cpus: a processor did not answer a shootdown in 1 s, cpu  0x0000000000000001\n'),
     MM2, MEM - {'MEM-END'}, {'MEM-SHOOT-BUSY', 'MEM-END'},
     why=r'MEM-SHOOT-BUSY .*the kernel panicked: PANIC cpus: a processor did not answer a shootdown in 1 s')
case('memory: no busy line: MEM-SHOOT-BUSY red', mem_text(2, busy=dict(line=False)), MM2, MEM, {'MEM-SHOOT-BUSY'},
     why=r'no `SMP-MEM busy` line')
case('memory: the busy case\'s munmap failed: red', mem_text(2, busy=dict(ret='errno-22')), MM2, MEM,
     {'MEM-SHOOT-BUSY'}, why=r'B\'s munmap failed: errno-22')
case('memory: A and B on one processor: not forced, red', mem_text(2, busy=dict(a=0, b=0, said=False, us=9000)), MM2,
     MEM, {'MEM-SHOOT-BUSY'}, why=r'not forced: A and B both on cpu 0')
case('memory: the munmap ended before the slow call mattered: not forced, red',
     mem_text(2, busy=dict(us=4000, said=False)), MM2, MEM, {'MEM-SHOOT-BUSY'},
     why=r'not forced: B\'s munmap took 4\.0 ms, under the shootdown\'s bound \(4000000000 cycles, 1333\.3 ms here\)')
case('memory: the slow call shorter than 1 s: not forced, red', mem_text(2, busy=dict(slow=900000, said=False,
     us=899000)), MM2, MEM, {'MEM-SHOOT-BUSY'},
     why=r'not forced: A\'s call held 900\.0 ms, under the shootdown\'s bound \(4000000000 cycles, 1333\.3 ms here\)')
case('memory: the slow call past 1 s but under the bound\'s cycles at this rate: not forced, red',
     mem_text(2, busy=dict(slow=1200000, said=False, us=1199000)), MM2, MEM, {'MEM-SHOOT-BUSY'},
     why=r'not forced: A\'s call held 1200\.0 ms, under the shootdown\'s bound \(4000000000 cycles, 1333\.3 ms here\)')
case('memory: a long wait with no line from the kernel: red', mem_text(2, busy=dict(said=False)), MM2, MEM,
     {'MEM-SHOOT-BUSY'}, why=r'no `tlb: a shootdown waited \.\.\. busy under the kernel lock` line for cpu 1')
case('memory: the kernel\'s line names another processor: red', mem_text(2, busy=dict(wcpu=0)), MM2, MEM,
     {'MEM-SHOOT-BUSY'}, why=r'no `tlb: a shootdown waited \.\.\. busy under the kernel lock` line for cpu 1')
case('memory: pax.slowcall not taken (a shipped kernel?): red', mem_text(2, slowcall=False), MM2, MEM,
     {'MEM-SHOOT-BUSY'}, why=r'no `testwords: pax\.slowcall=MS \(a test kernel\)` line')
case('memory: SHOOT-EXPOSURE printed over the churn and the convoy, the memory calls left out',
     mem_text(2, keys2='sys:11'), MM2, MEMB | {'SHOOT-EXPOSURE'}, set(),
     says=r'^PASS SHOOT-EXPOSURE smp=2 memory: the churn: the longest hold of a call other than the memory calls '
          r'0\.13 ms \((sys:1|trap:14|vec:32)\), since the boot, 0\.0001 of the 1 s bound; the convoy: 0\.13 ms '
          r'\((trap:14|vec:32)\)')
case('memory: SHOOT-EXPOSURE in the window, said so', mem_text(2, window=True), MM2, MEMB | {'SHOOT-EXPOSURE'}, set(),
     says=r'^PASS SHOOT-EXPOSURE smp=2 memory: the churn: .*, in the window,')
case('ledger: SHOOT-EXPOSURE printed, the known hold and the boot left out', ledger_text(4), LG4,
     LEDGER3 | {'SHOOT-EXPOSURE'}, set(),
     says=r'^PASS SHOOT-EXPOSURE smp=4 ledger: the window: the longest hold of a call other than the memory calls '
          r'0\.13 ms \((sys:1|trap:14|vec:32)\), since the boot, 0\.0001 of the 1 s bound \(printed\)')
# The convoy's longest wait, where the kernel counts since the previous read, is the convoy window's, said so
case('memory: the convoy\'s longest wait in its window, said so', mem_text(2, window=True), MM2, MEM, set(),
     says=r'^PASS MEM-CONVOY smp=2 memory: .*; the longest kernel lock wait in the convoy\'s window 29\.70 ms \(cpu \d+\)')
# Stage 3a, unit 2 (§13 (b) read where it was meant): a boot whose command line carries the plants' forcing words
# (pax.framesgap, pax.brkgap, pax.shootslow; a green head must be green with them) prints the churn's waits and the
# convoy without judging them against the head's prediction, and says why; a boot without them judges each clause,
# the convoy's three (the mmap's 15-60 ms at 2, the sibling's wait and the longest kernel lock wait each 0.5-1.5 of
# it). The longest mm wait names the waiter's call and the holder's, where the kernel writes them.
case('memory: the longest single mm wait names its calls', mem_text(2, mm=(15000000, ('sys:12', 0, 'sys:11'))), MM2,
     MEM, set(), says=r'^PASS LOCK-WAIT smp=2 memory: .*; the longest single mm wait 5\.00 ms \(cpu 2, in sys:12; the holder '
                      r'cpu 0 in sys:11\), within the prediction for the head \(5 ms at 2\) \(printed\)$')
case('memory with the forcing words: the churn\'s kernel lock wait printed, not judged',
     mem_text(2, forced=True, klw=(60000, 30000000), mm=(90000000, ('sys:12', 0, 'sys:12'))), MM2, MEM, set(),
     says=r'^PASS KLOCK-WAIT smp=2 memory: .*longest single wait since the boot 10\.00 ms \(cpu \d\) \(printed: the boot '
          r'carries the plants\' forcing words \(pax\.framesgap=20, pax\.brkgap=200, pax\.shootslow=100, pax\.entrygap=500\); the head\'s '
          r'prediction is judged in the boots without them\)$')
case('memory with the forcing words: the longest mm wait printed, not judged',
     mem_text(2, forced=True, mm=(90000000, ('sys:12', 0, 'sys:12'))), MM2, MEM, set(),
     says=r'^PASS LOCK-WAIT smp=2 memory: .*; the longest single mm wait 30\.00 ms \(cpu 2, in sys:12; the holder cpu 0 in '
          r'sys:12\) \(printed: the boot carries the plants\' forcing words \(pax\.framesgap=20, pax\.brkgap=200, '
          r'pax\.shootslow=100, pax\.entrygap=500\); the head\'s prediction is judged in the boots without them\)$')
case('memory with the forcing words: the convoy printed, not judged',
     mem_text(2, forced=True, cv=(356700, 356500), cvklw=25410000), MM2, MEM, set(),
     says=r'^PASS MEM-CONVOY smp=2 memory: the eager 64 MiB mmap took 356\.7 ms; .* \(printed: the boot carries the plants\' '
          r'forcing words \(pax\.framesgap=20, pax\.brkgap=200, pax\.shootslow=100, pax\.entrygap=500\); the head\'s prediction is judged in '
          r'the boots without them\)$')
case('memory without them: the convoy judged clause by clause, the mmap and the kernel lock wait NOT held',
     mem_text(2, cv=(356700, 356500), cvklw=25410000), MM2, MEM, set(),
     says=r'^PASS MEM-CONVOY smp=2 memory: .*\(printed: the head\'s prediction: the mmap 15-60 ms at 2: NOT held; the '
          r'sibling\'s wait 0\.5-1\.5 of it: held \(1\.00\); the longest kernel lock wait over it 0\.02, printed, not judged at 2 '
          r'\(no third processor to wait in a convoy\)\)$')
case('memory without them: the convoy as predicted, every clause held', mem_text(2), MM2, MEM, set(),
     says=r'^PASS MEM-CONVOY smp=2 memory: .*\(printed: the head\'s prediction: the mmap 15-60 ms at 2: held; the sibling\'s '
          r'wait 0\.5-1\.5 of it: held \(0\.99\); the longest kernel lock wait over it 0\.99, printed, not judged at 2 \(no third '
          r'processor to wait in a convoy\)\)$')
# Amendment 11 (the memory call's entry tries its space's mm word, and when it is busy gives the kernel lock back
# before it waits): MM-ENTRY-OFFLOCK, gated in the memory kind, holds the memory calls' entries' spin for an mm word
# under the kernel lock (`mmspin mem`, over the window's wall) under 1%, and prints their waits off the lock (`mmoff`:
# waits, the longest, the most rounds an entry took, the fallbacks to a wait under the lock) and the spin by the
# waiter's call. The head before the change spins there most of the window at 16. KLOCK-WAIT is said to a tenth of a
# percent (the build's 30.003% read `30` against `over 30`).
MMO = dict(waits=900, cycles=int(0.0025 * HZ) * 300, longest=int(0.0025 * HZ), rounds=2, fallbacks=0)
case('memory: the entries spun 30% of the window for an mm word under the kernel lock: MM-ENTRY-OFFLOCK and midcall red',
     mem_text(2, mmspin=(0.30, 0.02)), MM2, MEM, {'MM-ENTRY-OFFLOCK', 'MM-MIDCALL-OFFLOCK'},
     why=r'^FAIL MM-ENTRY-OFFLOCK smp=2 memory: the memory calls\' entries spun 30\.00% of the window for an mm word under '
         r'the kernel lock \(under 1%\)')
case('memory: the entries spun 0.05%: entry green, midcall at one percent red',
     mem_text(2, mmspin=(0.0005, 0.01), mmoff=MMO), MM2, MEM | {'MM-ENTRY-OFFLOCK'}, {'MM-MIDCALL-OFFLOCK'},
     says=r'^PASS MM-ENTRY-OFFLOCK smp=2 memory: the memory calls\' entries spun 0\.05% of the window for an mm word under '
          r'the kernel lock \(under 1%\); off the lock: 900 waits, the longest 2\.50 ms, at most 2 rounds, 0 fallbacks; the '
          r'mm spin under the lock by the waiter\'s call: the memory calls 0\.05%, faults 0\.00%, execve 0\.00%, other 1\.00%$')
# (amendment 13: the same boot is red at MM-ENTRY-ROUNDS, a fallback at 2)
case('memory: an entry fell back to waiting under the lock: said, still green below 1%',
     mem_text(2, mmspin=(0.0005, 0.0), mmoff={**MMO, 'fallbacks': 3, 'rounds': 4}), MM2, MEM | {'MM-ENTRY-OFFLOCK'},
     {'MM-ENTRY-ROUNDS'}, says=r'^PASS MM-ENTRY-OFFLOCK smp=2 memory: .*at most 4 rounds, 3 fallbacks')
# Amendment 13: MM-ENTRY-ROUNDS, the round each entry was served at over the churn (the waiter reserves the word's next
# entry, under the kernel lock): red in a boot without the forcing words when 1% or more of the entries that waited
# reached round 4 (served there, or fell back), or at 2 on any fallback; the tries after a wait not served, the
# deferrals to a reservation and the stale reservations healed printed
M16 = ['--kind', 'memory', '--smp', '16', '--lockled']
RD = dict(waits=1100, cycles=int(0.002 * HZ) * 1100, longest=int(0.3 * HZ), rounds=4, fallbacks=0,
          served=(5000, 800, 100, 2), lost=110, deferred=700, healed=3)
case('memory at 16: 2 of 902 waiting entries reached round 4: MM-ENTRY-ROUNDS green, the counts said',
     mem_text(16, mmoff=RD), M16, MEM | {'MM-ENTRY-ROUNDS'}, set(),
     says=r'^PASS MM-ENTRY-ROUNDS smp=16 memory: the churn: the entries served at round 1, 2, 3, 4: 5000, 800, 100, 2, '
          r'0 fallbacks; of the 902 that waited 2 reached round 4 \(0\.22%, under 1%\); 110 tries after a wait not served, '
          r'700 deferrals to a reservation, 3 stale reservations healed$')
case('memory at 16: 25 of 925 reached round 4: MM-ENTRY-ROUNDS red', mem_text(16, mmoff={**RD, 'served': (5000, 800, 100, 20),
     'fallbacks': 5}), M16, MEM, {'MM-ENTRY-ROUNDS'},
     why=r'^FAIL MM-ENTRY-ROUNDS smp=16 memory: 25 of the 925 entries that waited reached round 4 \(2\.70%, 1% or more\)')
case('memory at 2: one fallback in 2001 waiting entries: MM-ENTRY-ROUNDS red (none at 2)',
     mem_text(2, mmoff={**RD, 'served': (9000, 2000, 0, 0), 'fallbacks': 1}), MM2, MEM, {'MM-ENTRY-ROUNDS'},
     why=r'1 fallbacks at 2 \(none predicted\)')
case('memory (forced) at 16: 5% reached round 4: printed, not judged', mem_text(16, forced=True, mmoff={**RD,
     'served': (5000, 800, 100, 45), 'fallbacks': 5}), M16, MEM | {'MM-ENTRY-ROUNDS'}, set(),
     says=r'^PASS MM-ENTRY-ROUNDS smp=16 memory: .*reached round 4 \(5\.26%, under 1%: NOT held\).*\(printed: the boot '
          r'carries the plants\' forcing words')
case('memory: no entry waited off the lock: MM-ENTRY-ROUNDS green, said', mem_text(2), MM2, MEM | {'MM-ENTRY-ROUNDS'},
     set(), says=r'^PASS MM-ENTRY-ROUNDS smp=2 memory: the churn: no entry waited off the lock; the entries served at round '
                 r'1, 2, 3, 4: 0, 0, 0, 0, 0 fallbacks')
case('memory: no round counts on the mmoff line (a kernel before them): MM-ENTRY-ROUNDS red, unread',
     mem_text(2, mmoff={'served': None}), MM2, MEM, {'MM-ENTRY-ROUNDS'},
     why=r'no `served` counts on the `mmoff` line around the churn')
case('memory: no mmspin line in a test kernel: MM-ENTRY-OFFLOCK red, unread', mem_text(2, mmspin=None), MM2, MEM,
     {'MM-ENTRY-OFFLOCK', 'MM-MIDCALL-OFFLOCK'}, why=r'MM-ENTRY-OFFLOCK smp=2 memory: no `mmspin` line in /proc/pax-klock around the churn')
case('memory at 16: the entries spun 60% (the convoy): MM-ENTRY-OFFLOCK red', mem_text(16, mmspin=(0.60, 0.05)),
     ['--kind', 'memory', '--smp', '16', '--lockled'], MEM, {'MM-ENTRY-OFFLOCK', 'MM-MIDCALL-OFFLOCK'},
     why=r'the memory calls\' entries spun 60\.00% of the window')
case('build at 4 on the test kernel: the entries\' mm spin 0.5% of the window: printed, the red take\'s prediction held',
     build_klock_text(locks=True, mmspin=(0.005, 0.11)), ba + ['--scaling', 'report'], BLOCKS | {'MM-ENTRY-OFFLOCK'}, set(),
     files={'times': times(0.203, 0.386)},
     says=r'^PASS MM-ENTRY-OFFLOCK smp=4: four jobs: the memory calls\' entries spun 0\.50% of the batches\' window for an mm '
          r'word under the kernel lock; the mm spin under the lock by the waiter\'s call: the memory calls 0\.50%, faults '
          r'0\.00%, execve 0\.00%, other 11\.00% \(printed: the prediction under 1%: held\)$')
case('build at 4 on the test kernel: the entries\' mm spin 2% of the window: printed, NOT held, not red',
     build_klock_text(locks=True, mmspin=(0.02, 0.10)), ba + ['--scaling', 'report'], BLOCKS | {'MM-ENTRY-OFFLOCK'}, set(),
     files={'times': times(0.203, 0.386)}, says=r'^PASS MM-ENTRY-OFFLOCK smp=4: .*\(printed: the prediction under 1%: NOT held\)$')
case('ledger: KLOCK-WAIT to a tenth of a percent (30.003% reads 30.0)', ledger_text(4, spin=0.30003), LG4, LEDGER3, set(),
     says=r"^PASS KLOCK-WAIT smp=4 ledger: spin over the window's wall by processor \[30\.0, 30\.0, 30\.0, 30\.0\]%")
case('memory at 16 without them: the convoy\'s mmap time predicted at 2 alone', mem_text(16),
     ['--kind', 'memory', '--smp', '16', '--lockled'], MEM, set(),
     says=r'^PASS MEM-CONVOY smp=16 memory: .*\(printed: the head\'s prediction: the mmap\'s time is predicted at 2 alone; '
          r'the sibling\'s wait 0\.5-1\.5 of it: held')
# Stage 3a, unit 2 (lockled's new words): shoot, frames and the mm class are taken off the kernel lock too, so a read
# can find one held on a processor (took one more than gave), which (d) says and passes; two more, or a word only the
# kernel lock's holder takes, stays red. Kinds 4, 5 and 6 are LOCK-RANK lines, red at LOCK-RANK-CLEAN.
case('lock ledger, unit 2: an mm word held off the kernel lock at a read (one more taken): (d) green, said',
     SMPDEBUG + ledger_text(4, snaps=lock_snaps2(4, words=('console', 'mm'), short=(1, 2, 1))).replace(
         'lock console cpu 2 took 500 gave 499', 'lock console cpu 2 took 500 gave 500').replace(
         'lockall console took 2000 gave 1999', 'lockall console took 2000 gave 2000'), LK4, LOCKS, set(),
     says=r'^PASS KLOCK-LEDGER smp=4 ledger: .*\(d\) every word given back as often as taken .*; at read 1 mm held '
          r'off the kernel lock on cpu 2')
case('lock ledger, unit 2: an mm word two more taken than given: red by (d)',
     SMPDEBUG + ledger_text(4, snaps=lock_snaps2(4, words=('mm',), short=(1, 2, 2))), LK4, LOCKS - {'KLOCK-LEDGER'},
     {'KLOCK-LEDGER'}, why=r'\(d\) a word not given back: read 1: mm cpu 2 took 500 and gave 498')
for k, line in ((4, 'cpu 1 switched threads holding mm (rank 16)'),
                (5, 'cpu 1 wrote a user page table of the space at 0x0000000000123000 holding no mm word for it'),
                (6, 'cpu 1 allocated from the runtime holding no kernel lock')):
    case(f'memory: a kind {k} line: LOCK-RANK-CLEAN red', mem_text(2, bad=f'testwords: LOCK-RANK {line}\n'), MM2,
         MEM - {'LOCK-RANK-CLEAN'}, {'LOCK-RANK-CLEAN'}, why=r'a LOCK-RANK line: testwords: LOCK-RANK ' + re.escape(line))
# Stage 3a, unit 2 (§4): MEM-VFORK, a vfork child (on a stack of its own) moving the break 200 times, 16 pages each
# written and read back, while its parent's other thread maps and unmaps: the child takes its parent's word (a wrong word
# is kind 5, at LOCK-RANK-CLEAN), and every round's pages are its own.
case('memory: a vfork child\'s brk under its parent\'s word while a sibling churns: MEM-VFORK green', mem_text(2), MM2,
     MEM | {'MEM-VFORK'}, set(),
     says=r'^PASS MEM-VFORK smp=2 memory: a vfork child moved the break 200 times \(16 pages each, written and read back\) '
          r'while its parent\'s other thread made 900 calls')
case('memory: a vfork round\'s page read back wrong: red', mem_text(2, vfork=dict(ok=199, bad=1)), MM2, MEM,
     {'MEM-VFORK'}, why=r'199 of 200 vfork rounds read back their pages \(1 bad\)')
case('memory: the vfork churner made no call: not forced, red', mem_text(2, vfork=dict(ops=0)), MM2, MEM, {'MEM-VFORK'},
     why=r'the parent\'s other thread made no call while the child ran: not forced')
case('memory: no vfork line: red', mem_text(2, vfork=False), MM2, MEM, {'MEM-VFORK'}, why=r'no `SMP-MEM vfork` line')
# Amendment 12: the guards of the entry's wait off the kernel lock. MEM-VFORK-WAIT: a vfork child's calls through its
# parent's group's end, its wait ending at its own word (`moved`); MEM-EXEC-WAIT: a sibling's exec ending a waiter in
# place and moving the area under it (`refused`). Each forced by `pax.entrygap` in the memory image; printed in memplain.
GUARDS = {'MEM-VFORK-WAIT', 'MEM-EXEC-WAIT'}
# the note a guard's line at 2 carries under TCG (printed there, not judged); under KVM at 2 it is judged and carries none
VNOTE = (r"\(the window printed at 2 under TCG, not judged: two processors hold the holder and the vfork child, so "
         r"whether the group\'s end lands inside the child\'s wait off the lock is the scheduler\'s interleaving there; "
         r"judged at 16, and at 2 under KVM\)")
case('memory (forced) at 16: both guards green, the window hit', mem_text(16, forced=True), M16, MEM | GUARDS, set(),
     says=r'^PASS MEM-VFORK-WAIT smp=16 memory: 6 rounds: each vfork child made its calls through its parent\'s group\'s '
          r'end \(2400 calls, none failed\); off the lock 40 waits, 4 ended at the child\'s own word$')
# MEM-VFORK-WAIT's window at two processors, as MEM-EXEC-WAIT's: the holder and the vfork child fill both, so whether
# the group's end (a sibling's exit_group, or in odd rounds the holder's own straight after a grow) lands inside the
# child's wait off the lock is the scheduler's interleaving under TCG (a hosted boot read moved 0 at 2). Under KVM it is
# hit every time (32 of 32 forced boots at 2 in the KVM records, moved 3). So at 2 the count is judged under KVM and
# printed under TCG with that reason; at 16 it is judged. A child that does not finish, a failed call, a panic or a fault
# stays red at 2 under either.
case('memory (forced) at 2 under KVM: MEM-VFORK-WAIT judged, the window hit, no note', mem_text(2, forced=True),
     MM2, MEM | GUARDS, set(),
     says=r'^PASS MEM-VFORK-WAIT smp=2 memory: 6 rounds: each vfork child made its calls through its parent\'s group\'s '
          r'end \(2400 calls, none failed\); off the lock 40 waits, 4 ended at the child\'s own word$')
case('memory (forced) at 2 under KVM: no child\'s wait ended at its own word: MEM-VFORK-WAIT red, not forced',
     mem_text(2, forced=True, guards=dict(vfork=(24, 24, 9600, 0), moved=0)), MM2, MEM | {'MEM-EXEC-WAIT'},
     {'MEM-VFORK-WAIT'}, why=r'^FAIL MEM-VFORK-WAIT smp=2 memory: not forced in 24 rounds: no vfork child\'s wait off '
                             r'the lock ended at its own word \(moved 0, 40 waits\)')
case('memory (forced) at 2 under TCG: MEM-VFORK-WAIT said, its window printed with the reason, not judged',
     mem_text(2, forced=True), MM2, MEM | GUARDS, set(), meta=TCG,
     says=r'^PASS MEM-VFORK-WAIT smp=2 memory: 6 rounds: each vfork child made its calls through its parent\'s group\'s '
          r'end \(2400 calls, none failed\); off the lock 40 waits, 4 ended at the child\'s own word ' + VNOTE + '$')
case('memory (forced) at 2 under TCG: no child\'s wait ended at its own word: printed with the reason, not judged',
     mem_text(2, forced=True, guards=dict(vfork=(24, 24, 9600, 0), moved=0)), MM2, MEM | GUARDS, set(), meta=TCG,
     says=r'^PASS MEM-VFORK-WAIT smp=2 memory: .*0 ended at the child\'s own word ' + VNOTE + '$')
case('memory (forced) at 16: MEM-EXEC-WAIT said', mem_text(16, forced=True), M16, MEM | GUARDS, set(),
     says=r'^PASS MEM-EXEC-WAIT smp=16 memory: 6 rounds: each sibling\'s exec ran \(the child\'s line, status 9\) while '
          r'its siblings called \(1800 calls\); off the lock 30 waits, 3 refused after a wait \(ended in place by the '
          r'exec\), no fault$')
# MEM-EXEC-WAIT's window at two processors: the holder and the waiter fill both, so the exec'ing sibling runs only on a
# processor one of them gives up at a tick, and whether its exec ends the waiter inside a wait off the lock is the
# scheduler's interleaving under TCG (a hosted run read refused 0 in both boots at 2, 3 and 4 at 16). Under KVM it is
# hit every time (32 of 32 forced boots at 2, refused 5-6). So at 2 the count is judged under KVM and printed under TCG
# with that reason; at 16, where spare processors run the exec beside both, it is judged. A missing exec, a panic or a
# fault stays red at 2 under either.
# The split exec (stage 3a.3): the exec gives its space's word back before it builds and takes it again only to publish,
# in the same kernel-lock hold, so at two processors no waiter can be inside a wait off the lock when the exec ends it:
# that needs the holder, the waiter and the exec on three processors at once (a KVM take at 2 read refused 0 of 546
# waits; at 16, 6). So at 2 the count is printed with that reason under KVM and TCG alike, never skipped; at 4 and 16 it
# is judged. A missing exec, a panic or a fault stays red at 2.
XNOTE = (r"\(printed at 2, not judged: the exec gives its space\'s word back before it builds and takes it again only "
         r"to publish, in the same kernel lock hold, so at two processors no waiter can be inside a wait off the lock when "
         r"the exec ends it; judged at 4 and 16\)")
M4 = ['--kind', 'memory', '--smp', '4', '--lockled']
case('memory (forced) at 2 under KVM: MEM-EXEC-WAIT printed with the split exec\'s reason, not judged',
     mem_text(2, forced=True), MM2, MEM | GUARDS, set(),
     says=r'^PASS MEM-EXEC-WAIT smp=2 memory: 6 rounds: each sibling\'s exec ran \(the child\'s line, status 9\) while '
          r'its siblings called \(1800 calls\); off the lock 30 waits, 3 refused after a wait \(ended in place by the '
          r'exec\), no fault ' + XNOTE + '$')
case('memory (forced) at 2 under KVM: no waiter refused after a wait: printed with the reason, not judged',
     mem_text(2, forced=True, guards=dict(refused=0)), MM2, MEM | GUARDS, set(),
     says=r'^PASS MEM-EXEC-WAIT smp=2 memory: .*0 refused after a wait \(ended in place by the exec\), no fault ' + XNOTE
          + '$')
case('memory (forced) at 4: both guards judged, the window hit', mem_text(4, forced=True), M4, MEM | GUARDS, set(),
     says=r'^PASS MEM-EXEC-WAIT smp=4 memory: 6 rounds: each sibling\'s exec ran \(the child\'s line, status 9\) while '
          r'its siblings called \(1800 calls\); off the lock 30 waits, 3 refused after a wait \(ended in place by the '
          r'exec\), no fault$')
case('memory (forced) at 4: no waiter refused after a wait: MEM-EXEC-WAIT red, not forced',
     mem_text(4, forced=True, guards=dict(refused=0, exec=(7, 7, 2200), elapsed=15020, again=[(7, 0, 0)])), M4, MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'},
     why=r'^FAIL MEM-EXEC-WAIT smp=4 memory: not forced in 15000 ms after six rounds: no waiter was ended in place while it waited off the lock '
         r'\(refused 0, 30 waits\)')
# One receipt per added round; no unobserved retries or retries after a hit.
EW_LATE = dict(exec=(8, 8, 2250), first=0, refused=1, elapsed=630, again=[(7, 0, 0), (8, 310, 1)])
case('exec window: the eighth round met the waiter', mem_text(16, forced=True, guards=EW_LATE), M16, MEM | GUARDS, set(),
     says=r'^PASS MEM-EXEC-WAIT smp=16 memory: 8 rounds: .*first six missed, hit in round 8 after 630 ms')
for name, fields, reason in [
        ('early stop', dict(exec=(6, 6, 1800), refused=0, again=[]), 'stopped before the 15000 ms window ended'),
        ('wrong bound', dict(budget=14999), 'window is 14999 ms'),
        ('no receipt', dict(cut=('window',)), 'missing or duplicate window line'),
        ('missing round', dict(again=[(8, 310, 1)]), 'receipts do not cover'),
        ('extra after hit', dict(again=[(7, 0, 1), (8, 310, 1)]), 'continued after a refusal'),
        ('late start', dict(again=[(7, 0, 0), (8, 15000, 1)], elapsed=15230), 'outside the window'),
        ('clock regressed', dict(again=[(7, 20, 0), (8, 10, 1)]), 'outside the window'),
        ('counter unreadable', dict(again=[(7, 0, -1), (8, 310, 1)]), 'unreadable'),
        ('ledger disagrees', dict(refused=2), 'ledger has 2'),
        ('failed waiter call', dict(ebad=1), '1 failed waiter call'),
        ('late exec failed', dict(exec=(8, 7, 2250)), '7 of 8 execs ran'),
        ('short run', dict(exec=(5, 5, 1800), again=[]), 'only 5 rounds'),
        ('retry without a miss', dict(first=1), 'continued after a refusal')]:
    case('exec window: '+name, mem_text(4, forced=True, guards={**EW_LATE, **fields}), M4,
         MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'}, why=reason)
case('exec window: no retry at two', mem_text(2, forced=True, guards=EW_LATE), MM2,
     MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'}, why='unexpected retry')
case('exec window: no retry without entrygap', mem_text(16, guards=EW_LATE), M16,
     MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'}, why='unexpected retry')
case('memory (forced) at 2 under TCG: MEM-EXEC-WAIT said, its window printed with the reason, not judged',
     mem_text(2, forced=True), MM2, MEM | GUARDS, set(), meta=TCG,
     says=r'^PASS MEM-EXEC-WAIT smp=2 memory: 6 rounds: each sibling\'s exec ran \(the child\'s line, status 9\) while '
          r'its siblings called \(1800 calls\); off the lock 30 waits, 3 refused after a wait \(ended in place by the '
          r'exec\), no fault ' + XNOTE + '$')
case('memory (forced) at 2 under TCG: no waiter refused after a wait: printed with the reason, not judged',
     mem_text(2, forced=True, guards=dict(refused=0)), MM2, MEM | GUARDS, set(), meta=TCG,
     says=r'^PASS MEM-EXEC-WAIT smp=2 memory: .*0 refused after a wait \(ended in place by the exec\), no fault ' + XNOTE
          + '$')
case('memplain at 2 under KVM (no entrygap): the guards green at 0, printed unforced',
     mem_text(2, guards=dict(moved=0, refused=0)), ['--kind', 'memory', '--smp', '2', '--lockled'], MEM | GUARDS, set(),
     says=r'^PASS MEM-EXEC-WAIT smp=2 memory: .*0 refused after a wait .*\(printed: the boot has no `pax\.entrygap`, so '
          r'the window is not forced\)$')
case('memplain (no entrygap): the guards green, their windows printed, not judged', mem_text(16), ['--kind', 'memory',
     '--smp', '16', '--lockled'], MEM | GUARDS, set(),
     says=r'^PASS MEM-EXEC-WAIT smp=16 memory: .*0 refused after a wait .*\(printed: the boot has no `pax\.entrygap`, so '
          r'the window is not forced\)$')
case('memory (forced) at 16: no child\'s wait ended at its own word: MEM-VFORK-WAIT red, not forced',
     mem_text(16, forced=True, guards=dict(vfork=(24, 24, 9600, 0), moved=0)), M16, MEM | {'MEM-EXEC-WAIT'},
     {'MEM-VFORK-WAIT'}, why=r'^FAIL MEM-VFORK-WAIT smp=16 memory: not forced in 24 rounds: no vfork child\'s wait off '
                             r'the lock ended at its own word \(moved 0, 40 waits\)$')
# The rounds go on while none has hit the window, 24 at most: whether one lands is the host's scheduling, and six rounds
# missed it now and then on the hosted runners at 4. The probe reads the kernel's own count (`mmoff ... moved`) after its
# sixth round and after each further one. A window first hit later is green, its rounds named; a stop with no hit before
# the bound is the probe's fault and red as one; a failed call or a child that did not finish is red however many ran.
case('memory (forced) at 4: the window first hit in the ninth round: green, nine rounds named', mem_text(4, forced=True,
     guards=dict(vfork=(9, 9, 3600, 0), started=9, moved=1)), M4, MEM | GUARDS, set(),
     says=r'^PASS MEM-VFORK-WAIT smp=4 memory: 9 rounds: each vfork child made its calls through its parent\'s group\'s '
          r'end \(3600 calls, none failed\); off the lock 40 waits, 1 ended at the child\'s own word \(the first six '
          r'rounds missed the window\)$')
case('memory (forced) at 4: the window hit in the last round of the bound: green', mem_text(4, forced=True,
     guards=dict(vfork=(24, 24, 9600, 0), moved=1)), M4, MEM | GUARDS, set())
case('memory (forced) at 4: six rounds, no hit, and the probe stopped: red, the stop named', mem_text(4, forced=True,
     guards=dict(moved=0)), M4, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'},
     why=r'^FAIL MEM-VFORK-WAIT smp=4 memory: the probe stopped after 6 of 24 rounds with the window not hit \(moved 0, '
         r'40 waits\)$')
case('memory (forced) at 4: a call failed in a later round: red, the window hit or not', mem_text(4, forced=True,
     guards=dict(vfork=(9, 9, 3600, 1), moved=1)), M4, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'},
     why=r'^FAIL MEM-VFORK-WAIT smp=4 memory: 1 of the children\'s 3600 calls failed$')
case('memory (forced) at 4: a child of a later round did not finish: red', mem_text(4, forced=True,
     guards=dict(vfork=(9, 8, 3200, 0), started=9, moved=1)), M4, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'},
     why=r'8 of 9 vfork children finished \(9 started\)$')
case('memory (forced) at 4: fewer than six rounds: red', mem_text(4, forced=True, guards=dict(vfork=(5, 5, 2000, 0))),
     M4, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'}, why=r'5 rounds, not the 6 to 24 asked for$')
case('memory (forced) at 4: past the bound: red', mem_text(4, forced=True, guards=dict(vfork=(25, 25, 9600, 0))),
     M4, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'}, why=r'25 rounds, not the 6 to 24 asked for$')
case('memory (forced) at 4: the probe\'s bound is not the judge\'s: red', mem_text(4, forced=True,
     guards=dict(most=6, moved=0)), M4, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'},
     why=r'the probe goes on to at most 6 rounds, the judge asks for 24')
case('memory (forced) at 4: a line without its bound (a probe before it): red', mem_text(4, forced=True,
     guards=dict(most=None)), M4, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'}, why=r'no `SMP-MEM vforkwait` line')
case('memplain at 16: no gap, six rounds and no hit: green, printed', mem_text(16, guards=dict(moved=0)), ['--kind',
     'memory', '--smp', '16', '--lockled'], MEM | GUARDS, set(),
     says=r'^PASS MEM-VFORK-WAIT smp=16 memory: 6 rounds: .*, 0 ended at the child\'s own word \(printed: the boot has no ')
case('memory (forced) at 16: no waiter refused after a wait: MEM-EXEC-WAIT red, not forced',
     mem_text(16, forced=True, guards=dict(refused=0, exec=(7, 7, 2200), elapsed=15020, again=[(7, 0, 0)])), M16, MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'},
     why=r'^FAIL MEM-EXEC-WAIT smp=16 memory: not forced in 15000 ms after six rounds: no waiter was ended in place while it waited off the lock '
         r'\(refused 0, 30 waits\)')
case('memory (forced): a vfork child\'s call failed: red', mem_text(2, forced=True, guards=dict(vfork=(6, 6, 2400, 2))),
     MM2, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'}, why=r'2 of the children\'s 2400 calls failed')
case('memory (forced): a vfork child did not finish: red', mem_text(2, forced=True, guards=dict(vfork=(6, 5, 2000, 0))),
     MM2, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'}, why=r'5 of 6 vfork children finished')
# the probe says how many children started: a round's group ends only after its child's start (its flag, bounded),
# so a round whose child never started is named as such, apart from a child that started and did not finish
case('memory (forced) at 16: the vforkwait line says the children started: green', mem_text(16, forced=True,
     guards=dict(started=6)), M16, MEM | GUARDS, set(),
     says=r'^PASS MEM-VFORK-WAIT smp=16 memory: 6 rounds: each vfork child made its calls through its parent\'s '
          r'group\'s end \(2400 calls, none failed\); off the lock 40 waits, 4 ended at the child\'s own word$')
case('memory (forced): a round\'s child never started (its group ended first): red, named',
     mem_text(2, forced=True, guards=dict(vfork=(6, 5, 2000, 0), started=5)), MM2, MEM | {'MEM-EXEC-WAIT'},
     {'MEM-VFORK-WAIT'}, why=r'5 of 6 vfork children finished \(5 started: a round\'s group ended before its child '
                             r'existed\)')
case('memory (forced): a child started and did not finish: red, named', mem_text(2, forced=True,
     guards=dict(vfork=(6, 5, 2000, 0), started=6)), MM2, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'},
     why=r'5 of 6 vfork children finished \(6 started\)$')
case('memory (forced): no child started: red, named', mem_text(16, forced=True,
     guards=dict(vfork=(6, 0, 0, 0), started=0, moved=0)), M16, MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'},
     why=r'0 of 6 vfork children finished \(0 started: a round\'s group ended before its child existed\)')
case('exec window: a failed first child has no sixth sample yet',
     mem_text(4, forced=True, guards=dict(exec=(1, 0, 11), first=-1, refused=0)), M4,
     MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'}, why=r'0 of 1 execs ran \(status 9\), 0 child lines$')
case('exec window: no waiter exists during a closed control',
     mem_text(16, forced=True, guards=dict(exec=(7, 7, 0), first=0, refused=0, elapsed=15050, again=[(7, 0, 0)])), M16,
     MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'}, why=r'not forced in 15000 ms after six rounds')
case('exec window: a print-only boot reported a retry interval',
     mem_text(16, guards=dict(elapsed=20)), M16, MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'}, why='unexpected retry')
case('memory (forced): an exec did not run: red', mem_text(2, forced=True, guards=dict(exec=(6, 5, 1800))), MM2,
     MEM | {'MEM-VFORK-WAIT'}, {'MEM-EXEC-WAIT'}, why=r'5 of 6 execs ran \(status 9\)')
case('memory (forced): no vforkwait line: red', mem_text(2, forced=True, guards=dict(cut=('vfork',))), MM2,
     MEM | {'MEM-EXEC-WAIT'}, {'MEM-VFORK-WAIT'}, why=r'no `SMP-MEM vforkwait` line')
case('memory (forced): an mmoff line without refused and moved (a kernel before them): both red, unread',
     mem_text(2, forced=True, guards=dict(cut=('old',))), MM2, MEM, GUARDS,
     why=r'no `refused R moved M` in the `mmoff` line of the step\'s reads')
# the pollarea plant's shape (amendment 11's poll of the area's word): the vfork guard green, then a kernel fault in the
# exec round ends the boot there
PF = 'PANIC page fault: cpu 1, ring 0, address 0xffffd04000adbe38 (not present), rip 0xffffffff80123456'
case('memory (forced): the pollarea plant\'s shape: MEM-VFORK-WAIT green, MEM-EXEC-WAIT red by the fault',
     mem_text(2, forced=True, guards=dict(fault=PF)), MM2, {'MEM-VFORK-WAIT', 'MEM-FRAMES-EXACT', 'MEM-TLB'},
     {'MEM-EXEC-WAIT', 'MEM-END', 'MEM-RESTART'}, why=r'^FAIL MEM-EXEC-WAIT smp=2 memory: the kernel panicked: PANIC page fault: ')
# Stage 3a.3, MEM-RESTART: the shared pre-effect retry (kernel/sched's `mm_restart`) for a regular file's read, a stat,
# an open and a directory's listing, each waiting off the kernel lock behind a sibling's brk while the group ends (even
# rounds) or a sibling execs (odd rounds, the area moves). The test build counts, at each retake after a wait, a caller
# whose identity no longer holds (refused there, before any effect) and, at each try after a wait, one made with an
# identity that no longer held (stale: the check skipped). Red everywhere: any stale try, a byte consumed and not
# delivered or delivered twice, a second descriptor, a listing that differs, a failed call, a round that neither ended
# nor exec'd, a class of call not made. Forced (`pax.entrygap`, the step's own arm) and judged at 4 and 16: some caller
# refused after a wait. At 2 the count is printed with the reason (the group's end and the exec each need a third
# processor while the holder holds and the caller waits); in memplain it is printed, not forced.
RESTART = {'MEM-RESTART'}
RNOTE = (r"\(printed at 2, not judged: the group\'s end and the sibling\'s exec each need a third processor while the "
         r"holder holds the word and the caller waits off the lock; judged at 4 and 16\)")
RSAYS = (r'6 rounds \(3 groups ended, 3 execs\): a file read a byte at a time \(180 bytes, each delivered once, in order\), '
         r'170 stats, 150 opens \(one descriptor number\) and 140 listings \(each the same\), none failed; the shared '
         r'retry waited 60 times off the lock, 4 callers refused after a wait, no try after a wait with a stale identity')
case('memory (forced) at 4: MEM-RESTART judged, callers refused after a wait, no stale try', mem_text(4, forced=True), M4,
     MEM | GUARDS | RESTART, set(), says=r'^PASS MEM-RESTART smp=4 memory: 2 rounds \(1 groups ended, 1 execs\): .*; '
     r'first refusal in round 1$')
case('memory (forced) at 4: MEM-RESTART stops at its first refusal inside the six rounds',
     mem_text(4, forced=True, restart=dict(rounds=5, first=5)), M4, MEM | GUARDS | RESTART, set(),
     says=r'^PASS MEM-RESTART smp=4 memory: 5 rounds .*; first refusal in round 5$')
# After six clean misses the forced step goes on by the guest's clock, at four as at sixteen
for n, args in ((4, M4), (16, M16)):
    for hit in (7, 40):
        case(f'restart window at {n}: round {hit} met a caller',
             mem_text(n, forced=True, restart=dict(rounds=hit, first=hit)), args, MEM | GUARDS | RESTART, set(),
             says=rf'^PASS MEM-RESTART smp={n} memory: {hit} rounds .*\(first six missed, hit in round {hit} after '
                  rf'{(hit - 7) * 300 + 200} ms\)')
    case(f'restart window at {n}: a round admitted before the mark finishes after it',
         mem_text(n, forced=True, restart=dict(rounds=8, first=8, elapsed=15300, starts={7: 0, 8: 14999})), args,
         MEM | GUARDS | RESTART, set(), says=rf'^PASS MEM-RESTART smp={n} memory: 8 rounds ')
    for name, change, why in (
            ('the window passed with no refusal', dict(refused=0),
             r'not forced in 15000 ms after six rounds: no caller of the shared retry was ended while it waited off the '
             r'lock \(refused 0, 60 waits\), 9 rounds, 15020 ms of retries'),
            ('six rounds and no retry', dict(refused=0, rounds=6),
             r'stopped before the 15000 ms window ended \(0 ms, 6 rounds\)'),
            ('gave up early', dict(refused=0, elapsed=14000),
             r'stopped before the 15000 ms window ended \(14000 ms, 9 rounds\)'),
            ('went on after a refusal', dict(rounds=9, first=7), 'first refusal in round 7, stopped after 9 rounds, want 7'),
            ('no window line', dict(cut=('window',)), 'missing or duplicate window line'),
            ('a longer window', dict(refused=0, budget=20000), 'window is 20000 ms, want 15000 ms'),
            ('a failed call before a retry', dict(rounds=8, first=8, wbad=1), '1 failed call'),
            ('a retry with no start', dict(rounds=8, first=8, starts={7: 0}),
             'retry starts do not cover rounds 7 through 8'),
            ('a retry started after the mark', dict(rounds=8, first=8, elapsed=15300, starts={7: 0, 8: 15000}),
             'retry start outside the window or out of order'),
            ('starts out of order', dict(rounds=8, first=8, starts={7: 900, 8: 300}),
             'retry start outside the window or out of order'),
            ('time reported with no retry', dict(elapsed=40), 'retry time reported without a retry'),
            ('the sixth count disagrees', dict(rounds=8, first=8, first6=2),
             'first-six says 2 refusals, the receipts say 0'),
            ('missing retry receipts', dict(cut=('retry',)), 'retry receipts do not cover rounds 1 through'),
            ('decreasing refusals', dict(samples=[(r, 5 if r == 1 else 4) for r in range(1, 3 if n == 4 else 7)]),
             'retry refusal count decreased'),
            ('ledger mismatch', dict(samples=[(r, 3) for r in range(1, 3 if n == 4 else 7)]),
             'last retry receipt has 3 refusals, ledger has 4'),
            ('unreadable counter', dict(samples=[(r, -1) for r in range(1, 3 if n == 4 else 7)]),
             'could not read the retry refusal counter')):
        case(f'restart window at {n} red: {name}', mem_text(n, forced=True, restart=change), args, MEM | GUARDS, RESTART,
             why=rf'^FAIL MEM-RESTART smp={n} memory: .*' + why)
case('restart window at 16 red: a refusal in round 1 and a seventh round',
     mem_text(16, forced=True, restart=dict(rounds=7)), M16, MEM | GUARDS, RESTART,
     why=r'^FAIL MEM-RESTART smp=16 memory: .*first refusal in round 1, stopped after 7 rounds, want 6')
# Unforced at four processors the step is as it was: two rounds at least, 24 at most, stopped by a refusal
for name, change, why in (
        ('the short cap even after a refusal', dict(cap=6), 'retry cap 6, want exactly 24'),
        ('over budget', dict(rounds=25, first=25), '25 rounds, want 2 to 24'),
        ('before the exec round', dict(rounds=1), '1 rounds, want 2 to 24'),
        ('gave up early without overlap', dict(rounds=6, refused=0), 'stopped at 6 rounds without a refusal, want 24'),
        ('did not stop on overlap', dict(rounds=3), 'first refusal in round 1, stopped after 3 rounds, want 2'),
        ('missing retry receipts', dict(cut=('retry',)), 'no one `SMP-MEM restart retry cap` line'),
        ('duplicate round receipt', dict(samples=[(1, 4), (1, 4)]), 'retry receipts do not cover rounds 1 through 2'),
        ('decreasing refusals', dict(samples=[(1, 5), (2, 4)]), 'retry refusal count decreased'),
        ('ledger mismatch', dict(samples=[(1, 3), (2, 3)]), 'last retry receipt has 3 refusals, ledger has 4')):
    case(f'memplain at 4: MEM-RESTART red: {name}', mem_text(4, restart=dict(dict(refused=4), **change)), M4, MEM, RESTART,
         why=r'^FAIL MEM-RESTART smp=4 memory: .*' + why)
for n, args, forced in ((16, M16, False), (2, MM2, True), (4, M4, False)):
    case(f'restart at {n}{" forced" if forced else " unforced"}: a window line where none belongs',
         mem_text(n, forced=forced, restart=dict(stray='SMP-MEM restart window-ms 15000 elapsed-ms 0 first-six 0 bad 0\n')),
         args, MEM | (GUARDS if forced else set()), RESTART,
         why=rf'^FAIL MEM-RESTART smp={n} memory: .*unexpected retry window where the window is only printed')

case('memory (forced) at 16: MEM-RESTART judged and green', mem_text(16, forced=True), M16, MEM | GUARDS | RESTART, set(),
     says=r'^PASS MEM-RESTART smp=16 memory: ' + RSAYS + '$')
case('memory (forced) at 2: MEM-RESTART printed with its reason, not judged', mem_text(2, forced=True), MM2,
     MEM | GUARDS | RESTART, set(), says=r'^PASS MEM-RESTART smp=2 memory: ' + RSAYS + ' ' + RNOTE + '$')
case('memory (forced) at 2: no caller refused after a wait: printed with the reason, not judged',
     mem_text(2, forced=True, restart=dict(refused=0)), MM2, MEM | GUARDS | RESTART, set(),
     says=r'^PASS MEM-RESTART smp=2 memory: .*, 0 callers refused after a wait, .* ' + RNOTE + '$')
case('memplain at 16: MEM-RESTART printed, not forced', mem_text(16), M16, MEM | RESTART, set(),
     says=r'^PASS MEM-RESTART smp=16 memory: .*, 0 callers refused after a wait, no try after a wait with a stale identity '
          r'\(printed: the boot has no `pax\.entrygap`, so the window is not forced\)$')
for n, args in ((4, M4), (16, M16)):
    case(f'memory (forced) at {n}: no caller refused after a wait: MEM-RESTART red, not forced',
         mem_text(n, forced=True, restart=dict(refused=0)), args, MEM | GUARDS, RESTART,
         why=rf'^FAIL MEM-RESTART smp={n} memory: not forced in 15000 ms after six rounds: no caller of the shared retry '
             r'was ended while it waited off the lock \(refused 0, 60 waits\)')
    case(f'memory (forced) at {n}: tries after a wait with a stale identity (the midstale shape): MEM-RESTART red',
         mem_text(n, forced=True, restart=dict(stale=(0, 3))), args, MEM | GUARDS, RESTART,
         why=rf'^FAIL MEM-RESTART smp={n} memory: 3 tries after a wait made with an identity that no longer held')
case('memory (forced) at 2: a stale try is red at 2 as well', mem_text(2, forced=True, restart=dict(stale=(0, 1))), MM2,
     MEM | GUARDS, RESTART, why=r'^FAIL MEM-RESTART smp=2 memory: 1 tries after a wait made with an identity that no longer held')
case('memplain at 16: a stale try is red unforced as well', mem_text(16, restart=dict(stale=(2, 2))), M16, MEM, RESTART,
     why=r'^FAIL MEM-RESTART smp=16 memory: 2 tries after a wait made with an identity that no longer held')
for name, change, why in (
        ('a byte consumed and not delivered, or delivered twice', dict(read_bad=1), r'1 rounds\' file reads not each delivered once'),
        ('a stat that failed or differed', dict(stat_bad=2), r'2 stats failed or differed'),
        ('a second descriptor (an open made twice)', dict(open_bad=1), r'1 opens failed or returned another descriptor'),
        ('a listing that differed', dict(list_bad=3), r'3 listings failed or differed'),
        ('a group that did not end', dict(ended=2), r'2 of 3 groups ended \(status 5\), 3 of 3 execs ran \(status 9\)'),
        ('an exec that did not run', dict(execs=2, kids=2), r'3 of 3 groups ended \(status 5\), 2 of 3 execs ran'),
        ('an exec\'s child line missing', dict(kids=2), r'2 child lines for 3 execs'),
        ('no listing made', dict(lists=0), r'no listing made'),
        ('no byte read', dict(bytes=0), r'no byte read'),
        ('no step line', dict(cut=('line',)), r'no `SMP-MEM restart` line'),
        ('no `mmrestart` line (a kernel before the witness)', dict(cut=('old',)), r'no `mmrestart` line in the step\'s reads')):
    case(f'memory (forced) at 16: {name}: MEM-RESTART red', mem_text(16, forced=True, restart=change), M16,
         MEM | GUARDS, RESTART, why=r'^FAIL MEM-RESTART smp=16 memory: .*' + why)
case('memory (forced) at 16: a fault in the step: MEM-RESTART red by it (and MEM-END)',
     mem_text(16, forced=True, restart=dict(fault=PF)), M16, (MEM - {'MEM-END'}) | GUARDS, RESTART | {'MEM-END'},
     why=r'^FAIL MEM-RESTART smp=16 memory: the kernel panicked: PANIC page fault: ')
# pax#850, MM-SPIN-UNDER-KLOCK: the copy convoy's window. Thread A's memory calls hold its space's mm word off the
# kernel lock while thread B copies to and from its own memory; the mm class's contended takes between reads 11 and 12
# are waits for a busy word with the kernel lock held (every mm take is under it). Red on any (trunk: about one per
# off-lock call of A); red when not forced; the fix's gate waits printed where the kernel writes them.
SPIN = {'MM-SPIN-UNDER-KLOCK'}
for n, args in ((2, MM2), (16, M16)):
    case(f'memory at {n}: the copy convoy made no wait under the kernel lock: MM-SPIN-UNDER-KLOCK green',
         mem_text(n, copy=dict(gate=(10, 34))), args, MEM | SPIN, set(),
         says=r'^PASS MM-SPIN-UNDER-KLOCK smp=\d+ memory: 0 of 24000 mm takes over the window found the word busy .*'
              r"the gate's waits off the lock 24$")
    case(f'memory at {n}: trunk\'s shape, 16 waits for the busy word under the kernel lock: red',
         mem_text(n, copy=dict(waits=16)), args, MEM, SPIN,
         why=r'^FAIL MM-SPIN-UNDER-KLOCK .*: 16 waits for a busy mm word with the kernel lock held, 0 wanted')
case('memory: the copy convoy green on a kernel before the gate (no `mmgate` line): green, nothing printed for it',
     mem_text(2), MM2, MEM | SPIN, set(), says=r'^PASS MM-SPIN-UNDER-KLOCK smp=2 memory: .*other 0$')
for name, change, why in (
        ('A and B on one processor at both looks', dict(a=('1', '1'), b=('1', '1')), r'never seen on two processors'),
        ('neither look found A', dict(a=('-', '-')), r'never seen on two processors'),
        ('A mapped twice', dict(maps=2), r'A mapped 2 times, 4 at least wanted'),
        ('no ioctl made', dict(ioctl=0), r'no ioctl made'),
        ('no pipe round made', dict(pipe=0), r'no pipe made'),
        ('no step line', dict(cut=('line',)), r'no `SMP-MEM copyconvoy` line'),
        ('no reads around it', dict(cut=('reads',)), r'no lock ledger read around the copy convoy')):
    case(f'memory at 16: {name}: MM-SPIN-UNDER-KLOCK red', mem_text(16, copy=change), M16, MEM, SPIN,
         why=r'^FAIL MM-SPIN-UNDER-KLOCK smp=16 memory: .*' + why)
case('memory at 16: one look apart is enough: green', mem_text(16, copy=dict(a=('3', '-'), b=('0', '0'))), M16,
     MEM | SPIN, set())
case('memory at 16: a fault in the copy convoy: MM-SPIN-UNDER-KLOCK red by it (and every step after it)',
     mem_text(16, copy=dict(fault=PF)), M16, MEM - {'MEM-END'},
     SPIN | {'KLOCK-OVERTAKES', 'KLOCK-WAIT-COUNT', 'KLOCK-FREE-COUNT'} | GUARDS | RESTART | {'MEM-END'},
     why=r'^FAIL MM-SPIN-UNDER-KLOCK smp=16 memory: the kernel panicked: PANIC page fault: ')
# The kernel lock's wait counters. KLOCK-WAIT-COUNT: B's processor waits about as long as A's slow call (D - 20 ms to
# D + 20 ms + D / 50 under KVM), one entry more at least, D / 100 free at most; KLOCK-FREE-COUNT: A's processor free
# min(stall, bound) a round sent (half to that plus 5 us), judged at 2 under KVM; KLOCK-WAIT-ZERO: one processor, every
# counter 0.
KWC, KFC, KWZ = {'KLOCK-WAIT-COUNT'}, {'KLOCK-FREE-COUNT'}, {'KLOCK-WAIT-ZERO'}
ms3 = HZ // 1000
for n, args in ((2, MM2), (16, M16)):
    case(f'memory at {n}: the counters green', mem_text(n), args, MEM | KWC | KFC, set(),
         says=rf'^PASS KLOCK-WAIT-COUNT smp={n} memory: B\'s processor 1 waited {int(2.5 * HZ) - 5 * ms3} cycles')
case('memory at 2: a kernel before the counters: both red', mem_text(2, klk=dict(cut=('old',))), MM2, MEM, KWC | KFC,
     why=r'^FAIL KLOCK-WAIT-COUNT smp=2 memory: no klock-wait words on the lines of processors \[0, 1\]')
case('memory at 2: the wait never added (the skip-wait-add control): both red', mem_text(2, klk=dict(dw=0, df=0, fw=0)),
     MM2, MEM, KWC | KFC, why=r'^FAIL KLOCK-FREE-COUNT smp=2 memory: more cycles free than waited')
case('memory at 2: the wait never added, its own row named', mem_text(2, klk=dict(dw=0, df=0, fw=0)), MM2, MEM,
     KWC | KFC, why=r'^FAIL KLOCK-WAIT-COUNT smp=2 memory: waited 0 cycles, outside ')
case('memory at 2: waited 30 ms short of the call: red', mem_text(2, klk=dict(dw=int(2.5 * HZ) - 30 * ms3)), MM2,
     MEM | KFC, KWC, why=r'^FAIL KLOCK-WAIT-COUNT smp=2 memory: waited \d+ cycles, outside ')
case('memory at 2: waited 30 ms short under TCG: printed', mem_text(2, klk=dict(dw=int(2.5 * HZ) - 30 * ms3)), MM2,
     MEM - {'MEM-CONVOY', 'MEM-TLB'} | KWC | KFC, set(), meta=TCG, says=r'^PASS KLOCK-WAIT-COUNT smp=2 memory: .*outside .*tcg')
case('memory at 2: held time counted free: red', mem_text(2, klk=dict(df=int(0.5 * HZ))), MM2, MEM | KFC, KWC,
     why=r'free while the lock was held')
case('memory at 2: no entry counted as waiting: red', mem_text(2, klk=dict(dk=0)), MM2, MEM | KFC, KWC,
     why=r'counted no entry that waited')
case('memory at 2: A and B on one processor: not forced, red', mem_text(2, klk=dict(b=(0, 0))), MM2, MEM, KWC | KFC,
     why=r'not forced: A on 0/0 and B on 0/0')
case('memory at 2: no slow call held (no pax.slowcall): red', mem_text(2, klk=dict(d=5 * ms3, dw=5 * ms3)), MM2,
     MEM | KFC, KWC, why=r'no `pax.slowcall` held it 1 s')
case('memory at 2: no turnstall line (no pax.turnstall): KLOCK-FREE-COUNT red', mem_text(2, klk=dict(cut=('ts',))),
     MM2, MEM | KWC, KFC, why=r'no `turnstall` line')
case('memory at 2: half the rounds found no waiter on the next turn: red', mem_text(2, klk=dict(sent=8, none=12)),
     MM2, MEM | KWC, KFC, why=r'not forced: 8 of 20 rounds stalled a waiter \(12 with none')
case('memory at 2: free a quarter of the stall: red', mem_text(2, klk=dict(ff=20 * 15000)), MM2, MEM | KWC, KFC,
     why=r'^FAIL KLOCK-FREE-COUNT smp=2 memory: free 300000 cycles, outside 600000 to ')
case('memory at 2: free past the bound under a 20,000-cycle bound: red', mem_text(2, klk=dict(pc=20000, ff=20 * 60000)),
     MM2, MEM | KWC, KFC, why=r'free 1200000 cycles, outside 200000 to ')
case('memory at 2: free at the 20,000-cycle bound: green', mem_text(2, klk=dict(pc=20000, overs=20)), MM2,
     MEM | KWC | KFC, set(), says=r'the bound 20000: 20000 a round expected')
case('memory at 16: free a quarter of the stall: printed, judged at 2', mem_text(16, klk=dict(ff=20 * 15000)), M16,
     MEM | KWC | KFC, set(), says=r'^PASS KLOCK-FREE-COUNT smp=16 memory: .*\(printed: judged at 2; free 300000')
case('memory at 2: free a quarter under TCG: printed', mem_text(2, klk=dict(ff=20 * 15000)), MM2,
     MEM - {'MEM-CONVOY', 'MEM-TLB'} | KWC | KFC, set(), meta=TCG)
O1 = ['--kind', 'one', '--smp', '1']
OD = ['--kind', 'detail', '--smp', '1']
NS4 = ['--kind', 'nosmp', '--smp', '4']
case('one processor: every counter 0: KLOCK-WAIT-ZERO green', one_text(1), O1, KWZ | {'SMP-ONE', 'SMP-REFUSE'}, set(),
     says=r'^PASS KLOCK-WAIT-ZERO smp=1 one: every wait counter 0 and no turn passed over in each of 2 reads')
case('nosmp: every counter 0: KLOCK-WAIT-ZERO green', one_text(4, True, boot_line=nosmp_line), NS4,
     KWZ | {'SMP-NOSMP'}, set(), dumps=[parked] * 3)
case('one processor: a kernel before the counters: KLOCK-WAIT-ZERO red', one_text(1, klock=None), O1,
     {'SMP-ONE', 'SMP-REFUSE'}, KWZ, why=r'no klock-wait words on processors \[0\]')
case('one processor: uncontended entries counted (the count-uncontended control): red', one_text(1, klock={0: (5200, 0, 17)}),
     O1, {'SMP-ONE', 'SMP-REFUSE'}, KWZ, why=r'cpu 0 klock-wait 5200 klock-free 0 klock-waits 17')
case('nosmp: uncontended entries counted: red', one_text(4, True, boot_line=nosmp_line, klock={0: (0, 0, 3)}), NS4,
     {'SMP-NOSMP'}, KWZ, dumps=[parked] * 3, why=r'cpu 0 klock-wait 0 klock-free 0 klock-waits 3')
case('one processor: a turn passed over: red', one_text(1, overs=1), O1, {'SMP-ONE', 'SMP-REFUSE'}, KWZ,
     why=r'1 turns passed over')
# pax#851, KLOCK-OVERTAKES: a getppid thread a processor; the test build's largest count of acquisitions others made
# while one entry waited for the kernel lock (since the boot) against a fair lock's bound, N - 1; entries a fair lock
# passed over (their processor gone past the hand-off's bound) counted apart and printed. Judged at 16, printed at 2
# and 4; red when not forced.
OVT = {'KLOCK-OVERTAKES'}
case('memory at 16: 15 acquisitions at most passed one entry: KLOCK-OVERTAKES green', mem_text(16), M16, MEM | OVT,
     set(), says=r'^PASS KLOCK-OVERTAKES smp=16 memory: the most acquisitions others made while one entry waited for the '
                 r'kernel lock: 15 \(since the boot; a fair lock\'s bound at 16 is 15\)')
case('memory at 16: trunk\'s shape, 412 acquisitions passed one entry: red', mem_text(16, overtakes=dict(mx=412)), M16,
     MEM, OVT, why=r'^FAIL KLOCK-OVERTAKES smp=16 memory: 412 acquisitions passed one waiting entry, 15 at most')
case('memory at 16: one past the bound: red', mem_text(16, overtakes=dict(mx=16)), M16, MEM, OVT,
     why=r'16 acquisitions passed one waiting entry, 15 at most')
case('memory at 16: passed-over entries printed apart, the rest bounded: green',
     mem_text(16, overtakes=dict(passed=37, pmax=88)), M16, MEM | OVT, set(),
     says=r'^PASS KLOCK-OVERTAKES .*; 37 entries passed over \(their most 88\)')
case('memory at 16: the plant\'s shape, claims out of turn counted as passed over, no pass-over made: red',
     mem_text(16, overtakes=dict(mx=4, passed=60000, pmax=900, overs=0)), M16, MEM, OVT,
     why=r'60000 entries passed over but 0 turns passed over: entries claimed out of their turn')
case('memory at 16: a kernel before the pass-over count (the red row\'s commit): its clause not read, green at the bound',
     mem_text(16, overtakes=dict(overs=None)), M16, MEM | OVT, set())
case('memory at 16: more pass-overs than entries passed over (pass-overs racing a late claim): green',
     mem_text(16, overtakes=dict(passed=3, pmax=40, overs=9)), M16, MEM | OVT, set(),
     says=r'; 9 turns passed over$')
case('memory at 2: over the bound, printed, not judged', mem_text(2, overtakes=dict(mx=7)), MM2, MEM | OVT, set(),
     says=r'^PASS KLOCK-OVERTAKES smp=2 memory: .*\(7 acquisitions passed one waiting entry, 1 at most; printed: '
          r'judged at 16\)$')
case('memory at 4: within the bound, printed', mem_text(4), M4, MEM | OVT, set(),
     says=r'^PASS KLOCK-OVERTAKES smp=4 memory: .*\(printed: judged at 16\)$')
for name, change, why in (
        ('3 of 16 threads seen running', dict(running=3), r'not forced: 3 of 16 threads seen running, 8 at least wanted'),
        ('no getppid call', dict(calls=0), r'not forced: no getppid call made'),
        ('no step line', dict(cut=('line',)), r'no `SMP-MEM overtakes` line'),
        ('no reads', dict(cut=('reads',)), r'no `klock-overtakes` line in the read after the step'),
        ('a kernel before the counter', dict(cut=('old',)), r'no `klock-overtakes` line in the read after the step')):
    case(f'memory at 16: {name}: KLOCK-OVERTAKES red', mem_text(16, overtakes=change), M16, MEM, OVT,
         why=r'^FAIL KLOCK-OVERTAKES smp=16 memory: .*' + why)
# #589's pty runs (MEM-PTY-RUNS): kernel/console moves a pty's bytes to and from user memory in runs, one take of the
# space's mm word a run. The probe's cases, each `ok` or WRONG with what it found: OQ's, IQ's and the slave's ring's runs
# across their frames' edges and their ends; a buffer one of whose pages is PROT_NONE refused whole (-EFAULT, nothing
# moved, read and write); a zero-length call; ONLCR at a run's first and last byte, and at the last byte of room; a ^C
# in the middle of a master's write. Not timed: judged at 2 and 16 alike.
PTY = {'MEM-PTY-RUNS'}
case('memory: the pty runs, every case ok: MEM-PTY-RUNS green', mem_text(2), MM2, MEM | PTY, set(),
     says=r'^PASS MEM-PTY-RUNS smp=2 memory: 9 cases, each ok: ')
case('memory at 16: the pty runs green', mem_text(16), M16, MEM | PTY, set(),
     says=r'^PASS MEM-PTY-RUNS smp=16 memory: 9 cases, each ok')
case('memory: a byte wrong across OQ\'s frame edge: MEM-PTY-RUNS red, by case and what it read',
     mem_text(2, pty=dict(wrong={'wrap-oq': 'byte 20481 read 0x12 want 0x34'})), MM2, MEM, PTY,
     why=r'^FAIL MEM-PTY-RUNS smp=2 memory: wrap-oq: byte 20481 read 0x12 want 0x34')
case('memory: two cases wrong: both named', mem_text(2, pty=dict(wrong={'onlcr-edge': 'read 5c 72 61', 'zero': 'read 3'})),
     MM2, MEM, PTY, why=r'zero: read 3.*onlcr-edge: read 5c 72 61|onlcr-edge: read 5c 72 61.*zero: read 3')
case('memory: a case\'s line missing: red, by name', mem_text(2, pty=dict(cut=('onlcr-edge',))), MM2, MEM, PTY,
     why=r'no `SMP-MEM ptyrun onlcr-edge` line')
case('memory: no ptyrun lines: red', mem_text(2, pty=False), MM2, MEM, PTY, why=r'no `SMP-MEM ptyrun cases` line')
# Stage 3a, unit 2 (§7): MEM-FRAMES-EXACT's audit (/proc/pax-frames, read halfway through the churn): every user leaf's
# frame marked used in kernel/frames, none in two leaves but a file's (BORROWED) or a copy-on-write one's.
case('memory: the frames audit clean halfway through the churn: said in MEM-FRAMES-EXACT', mem_text(2), MM2, MEM, set(),
     says=r'^PASS MEM-FRAMES-EXACT smp=2 memory: .*; the audit halfway: 4200 leaves in 3 spaces, every frame marked used, '
          r'none in two leaves \(37 a file\'s or copy-on-write\)')
case('memory: a leaf\'s frame free in kernel/frames: MEM-FRAMES-EXACT red', mem_text(2, audit=dict(unmarked=2)), MM2,
     MEM - {'MEM-FRAMES-EXACT'}, {'MEM-FRAMES-EXACT'}, why=r'the audit: 2 leaves map a frame kernel/frames holds free')
case('memory: a frame in two leaves: MEM-FRAMES-EXACT red (framesgap\'s shape)', mem_text(2, audit=dict(doubled=1)), MM2,
     MEM - {'MEM-FRAMES-EXACT'}, {'MEM-FRAMES-EXACT'}, why=r'the audit: 1 frames in two leaves')
case('memory: a leaf outside the frames\' span: MEM-FRAMES-EXACT red', mem_text(2, audit=dict(outside=1)), MM2,
     MEM - {'MEM-FRAMES-EXACT'}, {'MEM-FRAMES-EXACT'}, why=r'the audit: 1 leaves map a frame outside kernel/frames\' span')
case('memory: the audit refused: MEM-FRAMES-EXACT red', mem_text(2, audit=dict(
     body='frames-audit: refused: kernel/frames\' header is not as the audit reads it\n')), MM2, MEM - {'MEM-FRAMES-EXACT'},
     {'MEM-FRAMES-EXACT'}, why=r'the audit: frames-audit: refused: kernel/frames\' header')
case('memory: no audit: MEM-FRAMES-EXACT red', mem_text(2, audit=False), MM2, MEM - {'MEM-FRAMES-EXACT'},
     {'MEM-FRAMES-EXACT'}, why=r'no frames audit \(`SMP-MEM audit`\)')
case('memory without `lock-ranks checked`: LOCK-RANK-CLEAN red', mem_text(2).replace(SMPDEBUG, ''), MM2,
     MEM - {'LOCK-RANK-CLEAN'}, {'LOCK-RANK-CLEAN'}, why=r'no `testwords: pax\.smpdebug')


# --- pax#631: MEM-VFORK-EXEC, a vfork child's exec beside a sibling of its parent taking the space's mm word --------
VX = 50


def vx_round(r, pid=None, status='0x0', ops=40):
    return f'SMP-MEM vforkexec round {r} pid {pid if pid is not None else 40 + r} status {status} churn-ops {ops}\n'


def vforkexec_text(n, rounds=VX, done=True, ok=None, statuses=None, begin=True, panic=''):
    p = proc(n)
    t = head('vforkexec') + block('start', p) + active_line(n)
    if begin:
        t += f'SMP-MEM vforkexec begin rounds {VX}\n'
        for r in range(rounds):
            t += vx_round(r, status=(statuses or {}).get(r, '0x0'))
    t += panic
    if not done:
        return t  # the boot went quiet: no `done`, no end, no halt
    good = ok if ok is not None else sum(1 for r in range(rounds) if (statuses or {}).get(r, '0x0') == '0x0')
    t += f'SMP-MEM vforkexec done rounds {rounds} ok {good}\n'
    return t + block('end', p) + tail()


def vx_args(n, halted=1, bound=180):
    return ['--kind', 'vforkexec', '--smp', str(n), '--halted', str(halted), '--bound', str(bound)]


VXR = {'MEM-VFORK-EXEC'}
for n in (1, 2, 16):
    case(f'vforkexec: {VX} of {VX} rounds at {n}: green', vforkexec_text(n), vx_args(n), VXR, set())
case('vforkexec: the boot went quiet inside round 3 and hit the row\'s deadline: red by the row, not a lost boot',
     vforkexec_text(2, rounds=3, done=False), vx_args(2, halted=0), set(), VXR,
     why=r"the row's deadline of 180 s passed inside round 3 of 50: rounds 0-2 ended")
case('vforkexec: quiet before any round ended: red, round 0 named', vforkexec_text(16, rounds=0, done=False),
     vx_args(16, halted=0), set(), VXR, why=r"the row's deadline of 180 s passed inside round 0 of 50: no round ended")
case('vforkexec: the rounds never began: red', vforkexec_text(2, begin=False, done=False), vx_args(2, halted=0), set(), VXR,
     why=r'no `SMP-MEM vforkexec begin`')
case('vforkexec: a child that did not exit 0: red', vforkexec_text(2, statuses={7: '0x4200'}), vx_args(2), set(), VXR,
     why=r'49 of 50 rounds ended with the child.s exit 0')
case('vforkexec: too few rounds: red', vforkexec_text(4, rounds=49), vx_args(4), set(), VXR,
     why=r'49 rounds, want 50')
case('vforkexec: a kernel panic in the rounds: red', vforkexec_text(2, rounds=5, done=False,
     panic='PANIC tlb: an mm word given back by a processor that holds none, cpu 1\n'), vx_args(2, halted=0), set(), VXR,
     why=r'the kernel said: \[.PANIC tlb')
case('vforkexec: quiet at one processor too: red (no word to meet there, so not this hang)',
     vforkexec_text(1, rounds=4, done=False), vx_args(1, halted=0), set(), VXR,
     why=r"the row's deadline of 180 s passed inside round 4 of 50")
case('vforkexec: halted but no `done`: red', vforkexec_text(2, rounds=50, done=False) + block('end', proc(2)) + tail(),
     vx_args(2), set(), VXR, why=r'no `SMP-MEM vforkexec done`')



# Strict midcall gate: fault + exec + other, excluding memory-call entry spin.
MID = 'MM-MIDCALL-OFFLOCK'

def mid_backwards(t, build=False):
    start = 'BENCH KLOCK round=0 jobs=4 at=before begin' if build else 'SMP-MEM klock 0 begin'
    stop = 'BENCH KLOCK round=0 jobs=4 at=before end' if build else 'SMP-MEM klock 0 end'
    a, b = t.index(start), t.index(stop)
    part = re.sub(r'(^mmspin mem \d+ fault \d+ exec \d+ other )\d+', r'\g<1>1000000000000000', t[a:b], flags=re.M)
    return t[:a] + part + t[b:]

def mid_duplicate(t):
    return re.sub(r'^(mmspin .*)$', r'\1\n\1', t, flags=re.M)

def mid_build_missing(t):
    return re.sub(r'^BENCH KLOCK round=1 jobs=4 at=(before|after) begin\n.*?^BENCH KLOCK round=1 jobs=4 at=\1 end\n', '', t, flags=re.M | re.S)

def mid_build_duplicate(t):
    m = re.search(r'^BENCH KLOCK round=0 jobs=4 at=before begin\n.*?^BENCH KLOCK round=0 jobs=4 at=before end\n', t, re.M | re.S)
    assert m
    return t[:m.start()] + m[0] + t[m.start():]

def mid_build_zero_window(t):
    before = re.search(r'^BENCH KLOCK round=0 jobs=4 at=before begin\n(.*?)^BENCH KLOCK round=0 jobs=4 at=before end', t, re.M | re.S)
    after = re.search(r'^BENCH KLOCK round=0 jobs=4 at=after begin\n(.*?)^BENCH KLOCK round=0 jobs=4 at=after end', t, re.M | re.S)
    stamp = re.search(r'^klock-ledger tsc (\d+)$', before[1], re.M)[1]
    changed = re.sub(r'(^klock-ledger tsc )\d+', r'\g<1>' + stamp, after[0], flags=re.M)
    return t[:after.start()] + changed + t[after.end():]

for n, args in ((2, MM2), (16, M16)):
    case(f'midcall {n}: below one percent: green', mem_text(n, mmspin=(0, 0.005)), args, MEM | {MID}, set(),
         says=r'^PASS MM-MIDCALL-OFFLOCK .*0\.500000%.*under 1%')
    case(f'midcall {n}: exactly one percent: red', mem_text(n, mmspin=(0, 0.01)), args, MEM, {MID},
         why=r'^FAIL MM-MIDCALL-OFFLOCK .*1\.000000%.*under 1%')
case('midcall: just below one percent is not rounded into failure', mem_text(2, mmspin=(0, 0.0099995)), MM2,
     MEM | {MID}, set(), says=r'0\.999950%')
case('midcall: faults and exec count with other', mem_text(2, mmspin=(0, 0.004, 0.002, 0.006)), MM2,
     MEM, {MID}, why=r'1\.200000%')
case('midcall: memory-entry spin is excluded', mem_text(2, mmspin=(0.02, 0.002)), MM2, MEM | {MID},
     {'MM-ENTRY-OFFLOCK'}, says=r'^PASS MM-MIDCALL-OFFLOCK .*0\.200000%')
case('midcall: forcing prints a measurement, not a performance gate', mem_text(16, forced=True, mmspin=(0, 0.02)),
     M16, MEM | {MID}, set(), says=r'^PASS MM-MIDCALL-OFFLOCK .*2\.000000%.*printed.*forcing')
case('midcall: missing counters are red', mem_text(2, mmspin=None), MM2, MEM,
     {'MM-ENTRY-OFFLOCK', MID}, why=r'^FAIL MM-MIDCALL-OFFLOCK .*unique.*mmspin')
case('midcall: duplicate counters are red', mid_duplicate(mem_text(2)), MM2, MEM, {MID},
     why=r'^FAIL MM-MIDCALL-OFFLOCK .*unique.*mmspin')
case('midcall: a counter regression is red', mid_backwards(mem_text(2)), MM2, MEM, {MID},
     why=r'^FAIL MM-MIDCALL-OFFLOCK .*backwards')
case('midcall: oversubscription does not disable the share gate', mem_text(16, mmspin=(0, 0.02)),
     M16 + ['--host-cpus', '6'], MEM, {MID}, why=r'^FAIL MM-MIDCALL-OFFLOCK .*2\.000000%')
case('midcall: TCG does not disable the share gate', mem_text(2, mmspin=(0, 0.02)), MM2,
     MEM, {MID}, meta=TCG, why=r'^FAIL MM-MIDCALL-OFFLOCK .*2\.000000%')

MIBA = ba + ['--midcall', '--scaling', 'report']
MIFILES = {'times': times(0.203, 0.386)}
case('midcall build: below the bound over every window', build_klock_text(locks=True, mmspin=(0, 0.005)),
     MIBA, BLOCKS | {MID}, set(), files=MIFILES, says=r'^PASS MM-MIDCALL-OFFLOCK .*four jobs.*0\.500000%')
case('midcall build: exactly one percent is red', build_klock_text(locks=True, mmspin=(0, 0.01)),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*1\.000000%')
case('midcall build: large locked spin is red', build_klock_text(locks=True, mmspin=(0, 0.1915)),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*19\.150000%')
case('midcall build: fault and exec are included', build_klock_text(locks=True, mmspin=(0, 0.004, 0.002, 0.006)),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*1\.200000%')
case('midcall build: entry spin is excluded', build_klock_text(locks=True, mmspin=(0.02, 0.002)),
     MIBA, BLOCKS | {MID}, set(), files=MIFILES, says=r'^PASS MM-MIDCALL-OFFLOCK .*0\.200000%')
case('midcall build: missing mmspin is not a shipped build', build_klock_text(locks=True, mmspin=None),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*unique.*mmspin')
case('midcall build: missing all snapshots is red when requested', build_text(4), MIBA,
     {'SMP-BUILD'}, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*three.*windows')
case('midcall build: missing one round is red', mid_build_missing(build_klock_text(locks=True, mmspin=(0, 0.002))),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*three.*windows')
case('midcall build: repeated round is red', mid_build_duplicate(build_klock_text(locks=True, mmspin=(0, 0.002))),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*three.*windows')
case('midcall build: duplicate counters are red', mid_duplicate(build_klock_text(locks=True, mmspin=(0, 0.002))),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*unique.*mmspin')
case('midcall build: backwards counter is red', mid_backwards(build_klock_text(locks=True, mmspin=(0, 0.002)), True),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*backwards')
case('midcall build: zero-duration window is red', mid_build_zero_window(build_klock_text(locks=True, mmspin=(0, 0.002))),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*positive.*window')
case('midcall build: one processor is explicitly not asked', build_klock_text(active=1, nocpu=True),
     ['--kind', 'build', '--smp', '1', '--midcall', '--expected', 'expected.json'], {'SMP-BUILD'}, set(), files=MIFILES,
     says=r'^NOT-ASKED MM-MIDCALL-OFFLOCK .*one processor')
case('midcall build: shipped/unrequested is not asked', build_text(4), ba, {'SMP-BUILD'}, set(), files=MIFILES,
     says=r'^NOT-ASKED MM-MIDCALL-OFFLOCK .*not requested')


def mid_build_reversed(t):
    b = re.search(r'^BENCH KLOCK round=0 jobs=4 at=before begin\n.*?^BENCH KLOCK round=0 jobs=4 at=before end\n', t, re.M | re.S)
    e = re.search(r'^BENCH KLOCK round=0 jobs=4 at=after begin\n.*?^BENCH KLOCK round=0 jobs=4 at=after end\n', t, re.M | re.S)
    assert b and e
    return t[:b.start()] + e[0] + t[b.end():e.start()] + b[0] + t[e.end():]

def mid_build_small_regression(t):
    b = re.search(r'^BENCH KLOCK round=0 jobs=4 at=before begin\n.*?^BENCH KLOCK round=0 jobs=4 at=before end\n', t, re.M | re.S)
    e = re.search(r'^BENCH KLOCK round=0 jobs=4 at=after begin\n.*?^BENCH KLOCK round=0 jobs=4 at=after end\n', t, re.M | re.S)
    value = int(re.search(r'^mmspin mem \d+ fault \d+ exec \d+ other (\d+)$', e[0], re.M)[1]) + 1
    changed = re.sub(r'(^mmspin mem \d+ fault \d+ exec \d+ other )\d+', r'\g<1>' + str(value), b[0], flags=re.M)
    return t[:b.start()] + changed + t[b.end():]

case('midcall build: out-of-order reads are red', mid_build_reversed(build_klock_text(locks=True, mmspin=(0, 0.002))),
     MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*positive ordered window')
case('midcall build: a regressed window cannot cancel into positive aggregate',
     mid_build_small_regression(build_klock_text(locks=True, mmspin=(0, 0.002))), MIBA, BLOCKS, {MID}, files=MIFILES,
     why=r'^FAIL MM-MIDCALL-OFFLOCK .*backwards')


for edge in ('begin', 'end'):
    case('midcall build: unmatched extra ' + edge + ' is red',
         build_klock_text(locks=True, mmspin=(0, 0.002)) + f'BENCH KLOCK round=0 jobs=4 at=before {edge}\n',
         MIBA, BLOCKS, {MID}, files=MIFILES, why=r'^FAIL MM-MIDCALL-OFFLOCK .*positive ordered window')
case('midcall: forcing cannot excuse missing counters', mem_text(16, forced=True, mmspin=None), M16,
     MEM, {'MM-ENTRY-OFFLOCK', MID}, why=r'^FAIL MM-MIDCALL-OFFLOCK .*unique.*mmspin')

# Exact exec-island evidence is exercised through the real rows.py CLI.
EXLIB = runpy.run_path(str(HERE / 'exec-runtime.py'))
EXROWS = set(EXLIB['ROWS'])
def ex_case(label, n, body, why=None):
    result = EXLIB['evaluate'](body, n)
    failed = {k for k,v in result.items() if v}
    passed = {k for k,v in result.items() if v == []} | {'SMP-ACTIVE','LOCK-RANK-CLEAN'}
    text = head('execspace') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body + block('end', proc(n)) + tail()
    case('execspace: '+label, text, ['--kind','execspace','--smp',str(n),'--lockled'], passed, failed, why=why)
for n in (1,2,16):
    ex_case('synthetic complete evidence at '+str(n), n, EXLIB['fixture'](n))
for old,new,label in (
    ('execprobe pair 3','execprobe pair 1','missing overlap'),
    ('tag A ok 1','tag B ok 1','file-selected tag mismatch'),
    ('alloc index 16 ret -12','alloc index 16 ret 0','last allocation did not fail'),
    ('failed 131071','failed 65535','incomplete failure mask'),
    ('free-after 100000','free-after 99999','frame leak'),
    ('death done pid 42 status 0x9','death done pid 42 status 0x4600','dead caller published'),
    ('active 0','active 1','unquiescent snapshot'),
    ('off 562','off 50','locked image work'),
    ('timeouts 0','timeouts 1','forcing timed out'),
    ('SMP-EXEC-PROC pair-after end','missing','missing raw snapshot')):
    ex_case(label,2,EXLIB['fixture'](2).replace(old,new,1))

# Observer accounting controls, committed before the implementation. Gross
# counters are retained. The 88,204,650 credit below is a SYNTHETIC annotation
# of the independently identified single audit wait, not an old measured total.
def observer_credit(t, credit, before=0, active=0):
    for index in (0,1):
        start=t.index('SMP-MEM klock '+str(index)+' begin')
        stop=t.index('SMP-MEM klock '+str(index)+' end',start)
        part=t[start:stop]
        value=before if index==0 else credit
        part=re.sub(r'^mmobserver .*$', 'mmobserver nonmem '+str(value)+' active '+str(active),part,flags=re.M)
        t=t[:start]+part+t[stop:]
    return t

def observer_hosted(credit):
    t=mem_text(16, mmspin=(0,0))
    stamps=(10090759646,18593161608)
    counts=((2007946,662086,0,22977092),(13774044,662086,0,130217916))
    for index in (0,1):
        start=t.index('SMP-MEM klock '+str(index)+' begin');stop=t.index('SMP-MEM klock '+str(index)+' end',start)
        part=t[start:stop];part=re.sub(r'^klock-ledger tsc \d+$','klock-ledger tsc '+str(stamps[index]),part,flags=re.M)
        a,b,c,d=counts[index];part=re.sub(r'^mmspin .*$',f'mmspin mem {a} fault {b} exec {c} other {d}',part,flags=re.M)
        t=t[:start]+part+t[stop:]
    return observer_credit(t,credit)

case('observer control: actual attempt-1 gross window remains red without observer credit', observer_hosted(0), M16,
     MEM, {MID}, why=r'^FAIL MM-MIDCALL-OFFLOCK .*1\.261300%')
case('observer control: only known audit wait leaves eligible production cycles', observer_hosted(88204650), M16,
     MEM|{MID},set(),says=r'INFO MM-OBSERVER-WAIT .*gross-spin-cycles 107240824.*observer-cycles 88204650.*eligible-spin-cycles 19036174')
for label,transform in (
    ('missing',lambda t:re.sub(r'^mmobserver .*\n','',t,flags=re.M)),
    ('duplicate',lambda t:re.sub(r'^(mmobserver .*)$',r'\1\n\1',t,flags=re.M)),
    ('backwards',lambda t:observer_credit(t,0,before=1)),
    ('active',lambda t:observer_credit(t,0,active=1)),
    ('more than gross',lambda t:observer_credit(t,1))):
    case('observer control: '+label+' evidence fails closed',transform(mem_text(2,mmspin=(0,0))),MM2,
         MEM,{MID},why=r'^FAIL MM-MIDCALL-OFFLOCK .*observer')
# The existing exactly-1% and missing-mmspin cases above stay untouched.
# A separate non-observer wait must not be removed along with the audit.
case('observer control: eligible production at exactly one percent is still red',
     observer_credit(mem_text(2,mmspin=(0,0.02)),int(0.01*3*HZ)),MM2,MEM,{MID},
     why=r'^FAIL MM-MIDCALL-OFFLOCK .*1\.000000%')
# Prospective midlocked sensitivity: observer credit must never blind locked
# stat acquisition. This is a parser control, not a native plant execution.
case('observer midlocked control: locked stat wait remains red in build',
     build_klock_text(locks=True,mmspin=(0,0.1338)),MIBA,BLOCKS,{MID},files=MIFILES,
     why=r'^FAIL MM-MIDCALL-OFFLOCK .*13\.38')

# Raw observer-zero sigprocmask spike replay from the failed native main.
# Fields are exact elapsed cycles/deltas, while unrelated build data remains
# synthetic. Neither source fix nor observer accounting may waive these reds.
SIGMASK_SPIKES=(
 ('sample1 BIOS',[(1391277436,(81960,0,13512,1812290)),(1551170826,(77106,0,11976,124796784)),(1530394198,(90350,0,11410,2016378))],r'2\.876523%'),
 ('sample2 UEFI',[(1822905504,(78532,0,10792,159549578)),(1455951538,(86992,0,9748,1827344)),(1898893788,(100894,0,25834,2014978))],r'3\.156549%'))
def sigmask_replay(windows):
    t=build_klock_text(locks=True,mmspin=(0,0))
    for rnd,(wall,delta) in enumerate(windows):
        for side in ('before','after'):
            tag=f'BENCH KLOCK round={rnd} jobs=4 at={side}'
            a=t.index(tag+' begin');b=t.index(tag+' end',a);part=t[a:b]
            stamp=1000000000000+rnd*100000000000+(wall if side=='after' else 0)
            part=re.sub(r'^klock-ledger tsc \d+$','klock-ledger tsc '+str(stamp),part,flags=re.M)
            mem,fault,exe,other=delta if side=='after' else (0,0,0,0)
            part=re.sub(r'^mmspin .*$',f'mmspin mem {mem} fault {fault} exec {exe} other {other}',part,flags=re.M)
            t=t[:a]+part+t[b:]
    return t
for name,windows,pct in SIGMASK_SPIKES:
    case('sigmask production spike: '+name+' remains strict red, no observer credit',sigmask_replay(windows),MIBA,
         BLOCKS,{MID},files=MIFILES,why=r'^FAIL MM-MIDCALL-OFFLOCK .*'+pct)

# The owncall witness is checked through the real CLI, not only its pure
# parser; no compiler or guest is executed by these fixtures.
OCLIB=runpy.run_path(str(HERE/'owncall-runtime.py'))
def oc_case(label,n,body):
    result=OCLIB['evaluate'](body,n);passed={k for k,v in result.items() if v==[]}|{'SMP-ACTIVE','LOCK-RANK-CLEAN'};failed={k for k,v in result.items() if v}
    serial=head('owncall')+SMPDEBUG+block('start',proc(n))+active_line(n)+body+block('end',proc(n))+tail()
    case('owncall: '+label,serial,['--kind','owncall','--smp',str(n),'--lockled'],passed,failed)
for n in (1,4,16):oc_case('synthetic complete evidence '+str(n),n,OCLIB['fixture'](n))
for old,new,label in (
 ('good 8','good 7','ordinary semantics'),('plain ok 1','plain ok 0','unforced result'),
 ('success seen 1','success seen 0','forcing absent'),('success seen 1 before-copy 1','success seen 1 before-copy 0','early output'),
 ('pulses 8','pulses 0','no independent service'),('ret 0 ok 1','ret 0 ok 0','forced result'),
 ('ok 1 waits 1','ok 1 waits 0','no offlock wait'),('returned 0','returned 1','ended caller resumed'),
 ('untouched 1','untouched 0','ended output modified'),('refused 1 stale 0 status 0x500','refused 0 stale 0 status 0x500','no ended caller refusal'),
 ('status 0x500','status 0x9','killed from outside'),('-success-inwait end','-success-inwait missing','raw marker absent')):
    oc_case(label,4,OCLIB['fixture'](4).replace(old,new,1))
# pax#1055: MEM-OWNCALL-ENDED scores a refusal only on an armed round, its caller seen waiting by its key. The
# expectations are written here, not read back from the judge: the unarmed shape the hosted runners printed (seen 0,
# status 0x0) and a round never armed in its tries are forcing failures in their own words; the armed round whose
# caller returned unrefused (status 0x500, seen under KVM) is still the refusal's red, in the words it had.
OC_GREEN={'SMP-ACTIVE','LOCK-RANK-CLEAN','MEM-OWNCALL-COPY','MM-OWNCALL-OFFLOCK'}
def oc_expect(label,n,body,ended_green,why=None):
    serial=head('owncall')+SMPDEBUG+block('start',proc(n))+active_line(n)+body+block('end',proc(n))+tail()
    case('owncall: '+label,serial,['--kind','owncall','--smp',str(n),'--lockled'],
         OC_GREEN|({'MEM-OWNCALL-ENDED'} if ended_green else set()),set() if ended_green else {'MEM-OWNCALL-ENDED'},why=why)
for n in (4,16):
    oc_expect(f'unarmed ended round at {n}: a forcing failure, not a refusal',n,OCLIB['ended_variant'](OCLIB['fixture'](n),'getcwd','unarmed'),
              False,why=rf'^FAIL MEM-OWNCALL-ENDED smp={n} owncall: getcwd: not armed: ended with its caller not seen waiting')
    oc_expect(f'never armed in 4 tries at {n}: a forcing failure',n,OCLIB['ended_variant'](OCLIB['fixture'](n),'uname','exhausted'),
              False,why=rf'^FAIL MEM-OWNCALL-ENDED smp={n} owncall: uname: not armed: the caller was not seen waiting by its key in 4 tries')
    oc_expect(f'armed on its third try at {n}: green',n,OCLIB['ended_variant'](OCLIB['fixture'](n),'sigprocmask','third'),True)
    oc_expect(f'armed, ended in place and not refused at {n}: the refusal red',n,OCLIB['ended_variant'](OCLIB['fixture'](n),'sigaltstack','returned'),
              False,why=rf'^FAIL MEM-OWNCALL-ENDED smp={n} owncall: sigaltstack: caller ended in place by its group was not refused before output/effect, or resumed \(still waiting by its key 45 us before its group was ended, not yet back from its call\)')
    oc_expect(f'armed, the end sent long after the caller was last seen waiting, its group gone by itself, at {n}: still the refusal red, said late',n,
              OCLIB['ended_variant'](OCLIB['fixture'](n),'readlinkat','endlate'),False,
              why=rf'^FAIL MEM-OWNCALL-ENDED smp={n} owncall: readlinkat: caller ended in place by its group was not refused before output/effect, or resumed \(last seen waiting 3000000 us before its end was sent, and its group had exited by itself: the end came late\)')
    # under emulation the read before the end takes tens of ms of its own: the end's times run from that read's end, and
    # the line between a fault and a late end is a tenth of the boot's hold word (pax.brkgap), not one accelerator's
    oc_expect(f'armed, a 54 ms read before the end and the ender 600 us after it, not refused, at {n}: the fault\'s words',n,
              OCLIB['ended_variant'](OCLIB['fixture'](n),'getcwd','slowread'),False,
              why=rf'^FAIL MEM-OWNCALL-ENDED smp={n} owncall: getcwd: caller ended in place by its group was not refused before output/effect, or resumed \(still waiting by its key 600 us before its group was ended, not yet back from its call\)')
    oc_expect(f'armed, a 54 ms read before the end and the ender 12 ms after it, not refused, at {n}: said late',n,
              OCLIB['ended_variant'](OCLIB['fixture'](n),'uname','slowlate'),False,
              why=rf'^FAIL MEM-OWNCALL-ENDED smp={n} owncall: uname: caller ended in place by its group was not refused before output/effect, or resumed \(last seen waiting 12000 us before its group was ended, past a tenth of its 100000 us hold: the end came late\)')

RM = runpy.run_path(str(HERE / 'remap-runtime.py'))
for name, meta, edit, failure in (
        ('green', KVM, None, set()), ('emulated', TCG, None, set()),
        ('locked', KVM, ('owner 1', 'locked', 1), {0}), ('wrong word', KVM, ('owner 3', 'wrong', 1), {0}),
        ('scan', KVM, ('growth 1', 'slots', 65536), {1}), ('oracle', KVM, ('oracle 2', 'mismatch', 1), {1}),
        ('singles', KVM, ('move 4', 'singles', 257), {2}), ('no answers', KVM, ('shrink 0', 'answered', 0), {2}),
        ('no time', KVM, ('move 6', 'longest', 0), {2}), ('no injection', KVM, ('rollback 14', 'injected', 0), {2}),
        ('unforced', KVM, ('race 23', 'peer', 0), {3}), ('not ended', KVM, ('race 24', 'refused', 0), {3}),
        ('leak', KVM, 'leak', {2}), ('lost protection', KVM, 'protect', {2}),
        ('missing', KVM, 'missing', set(range(4))), ('duplicate', KVM, 'duplicate', set(range(4)))):
    body = RM['fixture'](meta == KVM)
    if isinstance(edit, tuple):
        prefix, field, value = edit
        src = next(line for line in body.splitlines() if line.startswith('SMP-REMAP ' + prefix + ' '))
        split = src.split()
        split[5 + RM['KEYS'].index(field)] = str(value)
        body = body.replace(src, ' '.join(split))
    elif edit == 'leak':
        body = body.replace('frames 200000 200000', 'frames 200000 199996')
    elif edit == 'protect':
        body = body.replace('protection kept', 'protection lost')
    elif edit:
        body = body * (2 if edit == 'duplicate' else 0)
    fails = {RM['ROWS'][i] for i in failure}
    serial = head('remap') + SMPDEBUG + block('start', proc(4)) + active_line(4) + body + block('end', proc(4)) + tail()
    case('remap: ' + name, serial, ['--kind', 'remap', '--smp', '4', '--lockled'],
         (set(RM['ROWS']) - fails) | {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, fails, meta=meta)

# px259 (Car 3a): the deferred charge's rows through the parser (tests/mpx6-smp.d/acct-runtime.py): green, red in every
# row by name before the charge exists, and red by the control's remote read that skips the pending charge
AC = runpy.run_path(str(HERE / 'acct-runtime.py'))
for name, body, fails, why in (
        ('the charge folded once', AC['fixture'](), set(), None),
        ('no deferred charge (the rows commit)', 'SMP-ACCT absent: the kernel answered ENOSYS\n', set(AC['ROWS']),
         r'^FAIL ACCT-DEFER-SELF smp=N acct: the kernel answered ENOSYS \(no deferred charge\)$'),
        ('a remote read missed it (the control)', AC['fixture'](remote=('task 0 30', 'task 0 0')), {'ACCT-DEFER-REMOTE'},
         r'^FAIL ACCT-DEFER-REMOTE smp=N acct: a remote read missed the deferred charge \(task \+0 ticks, want at least '
         r'29\)$')):
    for n in (4, 16):
        serial = head('acct') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body + block('end', proc(n)) + tail()
        case(f'acct at {n}: ' + name, serial, ['--kind', 'acct', '--smp', str(n), '--lockled'],
             (set(AC['ROWS']) - fails) | {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, fails,
             why=why.replace('smp=N', f'smp={n}') if why else None)

# px259 (Car 3b): the return permit's rows through the parser (tests/mpx6-smp.d/rp3b-runtime.py): green, red in both by
# name before the dispatch exists, red by the norevoke control's early commits, green by a late one alone; red in
# RPERMIT-COUNTS alone by the dispatch's refusals counted one cause off (the control) and by a probe without the counts
RP = runpy.run_path(str(HERE / 'rp3b-runtime.py'))
WO = runpy.run_path(str(HERE / 'worder-runtime.py'))
MB = runpy.run_path(str(HERE / 'memcall-runtime.py'))
wogood = WO['fixture']() + MB['back_fixture']()
for name, body, fails, why in (
        ('the permit arbitrated', RP['fixture'](), set(), None),
        ('no dispatch (the rows commit)', 'SMP-RP3B absent: the kernel answered ENOSYS\n', set(RP['ROWS']),
         r'^FAIL RPERMIT-RACE smp=N rp3b: no fast answer \(ENOSYS\)$'),
        ('a commit after a raise (the control)', RP['fixture'](race=('bad 0', 'bad 4'), race2=('early 0', 'early 4')),
         {'RPERMIT-RACE'}, r'^FAIL RPERMIT-RACE smp=N rp3b: 4 early commits: a duty write after the open had returned '
                           r'from put_field, its revoke done, before the commit \(bad 4, late 0\)'),
        ('a writer preempted between its stamp and its revoke (bad and late, no early)',
         RP['fixture'](race=('bad 0', 'bad 1'), race2=('late 0', 'late 1')), set(), None),
        ('no journal veto (the 3c rows commit)', RP['fixture']().replace(
            'SMP-RP3B veto set-tries 200 refused-veto 200 committed-while-set 0 committed-after-clear 198',
            'SMP-RP3B veto absent: the kernel answered ENOSYS'), {'RPERMIT-VETO'},
         r'^FAIL RPERMIT-VETO smp=N rp3b: no journal veto \(ENOSYS\)$'),
        ('the end held in its third try, two missed', RP['endtries'](2) + RP['fixture'](), set(), None),
        ('the end never held in its bound (a forcing failure)', RP['endtries'](RP['TRIES']) + RP['fixture']().replace(
            'SMP-RP3B end committed 3 revoked 1 bad 0 duties 2 status 2304 early 0 late 0 returned 2 gapmax 700',
            f"SMP-RP3B endtry none held in {RP['TRIES']} tries"), {'RPERMIT-END'},
         rf"^FAIL RPERMIT-END smp=N rp3b: not held: no try held at the end in {RP['TRIES']} tries \(a forcing failure, "
         r'not a kernel fault\)$'),
        ('the dispatch\'s refusals one cause off (the control)',
         RP['fixture'](fast=('revoked 901 refused pending 100 tracer 12 step 0 ended 3 call 0 trace 0 resched 40 veto 200 '
                             'waiters 100', 'revoked 1001 refused pending 0 tracer 100 step 12 ended 0 call 3 trace 0 '
                                            'resched 0 veto 40 waiters 200')), {'RPERMIT-COUNTS'},
         r'^FAIL RPERMIT-COUNTS smp=N rp3b: fast revoked 1001 against 901 revoked tries; fast refused pending 0 against '
         r'100 tries refused for it; fast refused tracer 100 against 12 tries refused for it; '),
        ('an untraced fork refused for its bookkeeping (the control: every trace word read)',
         RP['fixture'](untraced=('committed 998 revoked 0 refused 2 refused-trace 0',
                                 'committed 0 revoked 0 refused 1000 refused-trace 1000')), {'RPERMIT-UNTRACED'},
         r'^FAIL RPERMIT-UNTRACED smp=N rp3b: 1000 of 1000 tries refused for a trace word in an untraced forked process'),
        ('a probe without the counts (the car\'s rows commit)',
         RP['fixture']().replace('SMP-RP3B all ', 'SMP-RP3B every ').replace('SMP-RP3B fast ', 'SMP-RP3B quick '),
         {'RPERMIT-COUNTS'},
         r'^FAIL RPERMIT-COUNTS smp=N rp3b: missing, duplicate or malformed all line; missing, duplicate or malformed '
         r'fast line$')):
    for n in (4, 16):
        serial = head('rp3b') + SMPDEBUG + block('start', proc(n)) + active_line(n) + wogood + body + block('end', proc(n)) + tail()
        case(f'rp3b at {n}: ' + name, serial, ['--kind', 'rp3b', '--smp', str(n), '--lockled'],
             (set(RP['ROWS']) - fails) | {'WAKE-ORDER', 'MEM-BACK-SIGNAL', 'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, fails,
             why=why.replace('smp=N', f'smp={n}') if why else None)
for name, body, why in (
        ('no wake answered (the rows commit)', WO['fixture'](first=(10, 0, 10, 0, 0, 0)), r'^FAIL WAKE-ORDER smp=4 rp3b: first: 0 of 10 rounds held'),
        ('no barrier before the count is read (the control)', WO['fixture'](after=(10, 10, 0, 0, 10, 0)),
         r'^FAIL WAKE-ORDER smp=4 rp3b: after: 10 of 10 waiters slept through the wake, come in after the wake read the count')):
    serial = head('rp3b') + SMPDEBUG + block('start', proc(4)) + active_line(4) + body + MB['back_fixture']() + RP['fixture']() + block('end', proc(4)) + tail()
    case('rp3b: ' + name, serial, ['--kind', 'rp3b', '--smp', '4', '--lockled'], set(RP['ROWS']) | {'MEM-BACK-SIGNAL', 'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, {'WAKE-ORDER'}, why=why)
# a memory call's end with a signal raised inside it: red while every call ends under the lock, and by a commit not asked
for name, body, why in (
        ('every memory call takes the lock again (the rows commit)', MB['back_fixture'](800, 200, idle=200),
         r'^FAIL MEM-BACK-SIGNAL smp=4 rp3b: quiet: 800 second takes of the kernel lock for 800 memory calls, at most 40 wanted'),
        ('a commit that is not asked (the control)', MB['back_fixture'](signal=0),
         r'^FAIL MEM-BACK-SIGNAL smp=4 rp3b: signal: 0 of the 200 calls with a signal raised inside ended under the lock')):
    serial = head('rp3b') + SMPDEBUG + block('start', proc(4)) + active_line(4) + WO['fixture']() + body + RP['fixture']() + block('end', proc(4)) + tail()
    case('rp3b: ' + name, serial, ['--kind', 'rp3b', '--smp', '4', '--lockled'],
         set(RP['ROWS']) | {'WAKE-ORDER', 'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, {'MEM-BACK-SIGNAL'}, why=why)

# the clock answer's rows through the parser (tests/mpx6-smp.d/clock-runtime.py): green, every row red by its exposure
# before the answer exists (the rows commit), red by the read-only control's store, and red by a forked process's
# calls refused for a trace word
CL = runpy.run_path(str(HERE / 'clock-runtime.py'))
FW = runpy.run_path(str(HERE / 'fwake-runtime.py'))
fwgood, FWROWS = FW['fixture'](), set(FW['ROWS'])
for name, body, fails, why in (
        ('answered before the lock', CL['fixture'](), set(), None),
        ('no clock answer (the rows commit)', CL['parent_fixture'](), set(CL['ROWS']),
         r'^FAIL CLOCK-FAST-TAKEN smp=N clock: took the kernel lock 160004 times over 160000 clock calls'),
        ('a read-only page written (the control)', CL['fixture'](a=(
            'case read-only calls 100 ok 100 other 100 answers 0 unchanged 1',
            'case read-only calls 100 ok 0 other 0 answers 100 unchanged 0')), {'CLOCK-FAST-REFUSE'},
         r'^FAIL CLOCK-FAST-REFUSE smp=N clock: case read-only: 100 of 100 calls not answered as the locked path'),
        ('a forked process refused for a trace word (the trace-any control)', CL['fixture'](a=(
            'forked calls 20000 bad 0 other 1 answers 20000 trace 0',
            'forked calls 20000 bad 0 other 20001 answers 0 trace 20000')), {'CLOCK-FAST-FORKED'},
         r"^FAIL CLOCK-FAST-FORKED smp=N clock: 20000 of 20000 calls refused for a trace word in a forked and exec'd")):
    for n in (4, 16):
        serial = head('clock') + block('start', proc(n)) + active_line(n) + body + fwgood + block('end', proc(n)) + tail()
        case(f'clock at {n}: ' + name, serial, ['--kind', 'clock', '--smp', str(n)],
             (set(CL['ROWS']) - fails) | FWROWS | {'SMP-ACTIVE'}, fails, why=why.replace('smp=N', f'smp={n}') if why else None)

# a file read with no kernel lock held, through the parser (tests/mpx6-smp.d/readoff-runtime.py): green; on a kernel with
# nothing to keep a reader and a change apart every race red, exec's by the kernel page fault that ends the boot; and one
# race's bad answers red in its own row alone
RO = runpy.run_path(str(HERE / 'readoff-runtime.py'))
for name, body, fails, why in (
        ('the reader and every change kept apart', RO['fixture'](), set(), None),
        ('nothing keeps them apart (the rows commit)', RO['bare'](), set(RO['ROWS']) - {'READ-SHORT-PROMISE'},
         r"^FAIL READ-RACE-DUP smp=N readoff: 200 answers with bytes that are not the file's"),
        ('growth not barred (a control)', RO['fixture'](grow=('bad 0 waits 196', 'bad 190 waits 0')),
         {'READ-RACE-GROW'}, r"^FAIL READ-RACE-GROW smp=N readoff: 190 answers with bytes that are not the file's"),
        ("an exec that did not wait (a control: the kernel's page fault)",
         RO['fixture']().split('SMP-READOFF exec rounds')[0] + RO['FAULT'], {'READ-RACE-EXEC'},
         r'^FAIL READ-RACE-EXEC smp=N readoff: missing, duplicate or malformed exec line; the boot stopped here'),
        ("an exec that did not wait, on an application processor: it stops and the boot goes on",
         RO['fixture'](exec=('ended 10 waits 10 last 0', 'ended 2 waits 0 last -1')).replace('exec begin\n', 'exec begin\n' + RO['STOPPED']),
         {'READ-RACE-EXEC'}, r'^FAIL READ-RACE-EXEC smp=N readoff: 2 of 10 execs .*the kernel saying: cpus: cpu 9 stopped: vector 14')):
    for n in (4, 16):
        serial = head('readoff') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body
        serial += '' if RO['FAULT'] in body else block('end', proc(n)) + tail()
        case(f'readoff at {n}: ' + name, serial, ['--kind', 'readoff', '--smp', str(n), '--lockled'],
             (set(RO['ROWS']) - fails) | {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, fails,
             why=why.replace('smp=N', f'smp={n}') if why else None)

# the readfast kind: the kernel's own answer, green; and a kernel that answers no read before the lock
MIX = 'PAIR-MIX rounds 4096 reads 4096 observed 4096 wakes 4096 clocks 4096 bad 0\n'
for name, body, fails, why in (
        ('every small read answered', MIX + RO['fast_fixture'](), set(), None),
        ('mixed calls absent', RO['fast_fixture'](), {'PAIR-MIX'}, r'^FAIL PAIR-MIX smp=N readfast: missing'),
        ('mixed calls twice', MIX * 2 + RO['fast_fixture'](), {'PAIR-MIX'}, r'^FAIL PAIR-MIX smp=N readfast: duplicate'),
        ('mixed call gave a wrong answer', MIX.replace('bad 0', 'bad 1') + RO['fast_fixture'](), {'PAIR-MIX'}, None),
        ('mixed calls counted twice', MIX.replace('clocks 4096', 'clocks 8192') + RO['fast_fixture'](), {'PAIR-MIX'}, None),
        ('reads tallied elsewhere', MIX.replace('observed 4096', 'observed 4095') + RO['fast_fixture'](), {'PAIR-MIX'}, None),
        ('too few fast wakes', MIX.replace('wakes 4096', 'wakes 4054') + RO['fast_fixture'](), {'PAIR-MIX'}, None),
        ('at the floor', MIX.replace('wakes 4096', 'wakes 4055') + RO['fast_fixture'](), set(), None),
        ('none answered (the rows commit)', MIX + RO['never'](), set(RO['FAST_ROWS']) - RO['NEVER_GREEN'],
         r'^FAIL READ-TAKEN smp=N readfast: 0 of 10000 calls answered before the lock')):
    for n in (4, 16):
        serial = head('readfast') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body + block('end', proc(n)) + tail()
        case(f'readfast at {n}: ' + name, serial, ['--kind', 'readfast', '--smp', str(n), '--lockled'],
             ((set(RO['FAST_ROWS']) | {'PAIR-MIX'}) - fails) | {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, fails,
             why=why.replace('smp=N', f'smp={n}') if why else None)

# CLOCK-FAST-UNMAP where the run's timed bounds are printed, not gated (the hosted jobs: 16 under TCG on four host
# CPUs, runs 51618273666 and 51651172106, 49 and 19 rounds a second): the step runs on until its floors are met, and
# floors met past the 20 s bound are printed on its green row; the same red where the run is timed; a stalled second,
# the 120 s cap and an older probe's short line red on every accelerator
def clock16(body):
    return head('clock') + block('start', proc(16)) + active_line(16) + body + fwgood + block('end', proc(16)) + tail()


CLG = (set(CL['ROWS']) | FWROWS | {'SMP-ACTIVE'})
CLSTALL = CL['slow'](d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'floors-ms - elapsed-ms 10000 bound 0'),
                     e=('unmap-persec 4400 4550', 'unmap-persec ' + ' '.join(['19'] * 9 + ['0'])), a=('rounds 9000', 'rounds 171'))
CLCAP = CL['slow'](d=('floors-ms 2010 elapsed-ms 2010 bound 0', 'floors-ms - elapsed-ms 120000 bound 1'),
                   a=('rounds 9000', 'rounds 990'), e=('unmap-persec 4400 4550', 'unmap-persec ' + ' '.join(['8'] * 120)))
case('clock at 16 under TCG on 4 host CPUs: the unmap floors met at 53 s, printed', clock16(CL['slow']()),
     ['--kind', 'clock', '--smp', '16', '--host-cpus', '4'], CLG, set(), meta=TCG,
     says=r'^PASS CLOCK-FAST-UNMAP smp=16 clock: printed, not gated: its floors met at 53210 ms, past its 20 s bound, '
          r'every second making rounds .*timed bounds printed, not gated: tcg\)')
case('clock at 16 under KVM on 4 host CPUs: the same, printed', clock16(CL['slow']()),
     ['--kind', 'clock', '--smp', '16', '--host-cpus', '4'], CLG, set(),
     says=r'^PASS CLOCK-FAST-UNMAP smp=16 clock: printed, not gated: .*16 processors on 4 host CPUs\)')
case('clock at 16 under KVM, timed: the same red', clock16(CL['slow']()),
     ['--kind', 'clock', '--smp', '16', '--host-cpus', '16'], CLG - {'CLOCK-FAST-UNMAP'}, {'CLOCK-FAST-UNMAP'},
     why=r'^FAIL CLOCK-FAST-UNMAP smp=16 clock: met its floors at 53210 ms, past its 20 s bound on a timed run')
case('clock at 16 under TCG: a stalled second red', clock16(CLSTALL),
     ['--kind', 'clock', '--smp', '16', '--host-cpus', '4'], CLG - {'CLOCK-FAST-UNMAP'}, {'CLOCK-FAST-UNMAP'}, meta=TCG,
     why=r'^FAIL CLOCK-FAST-UNMAP smp=16 clock: a round stalled: no round in second 10 of 10')
case('clock at 16 under TCG: the 120 s cap met before its floors red', clock16(CLCAP),
     ['--kind', 'clock', '--smp', '16', '--host-cpus', '4'], CLG - {'CLOCK-FAST-UNMAP'}, {'CLOCK-FAST-UNMAP'}, meta=TCG,
     why=r'^FAIL CLOCK-FAST-UNMAP smp=16 clock: met its 120 s cap before its floors \(990 rounds of 1000')
case("clock at 16 under TCG: an older probe's line at its 20 s bound, the rounds and answers short, red (run 51651172106)",
     clock16(CL['fixture'](**CL['OLD_SHORT'])),
     ['--kind', 'clock', '--smp', '16', '--host-cpus', '4'], CLG - {'CLOCK-FAST-UNMAP'}, {'CLOCK-FAST-UNMAP'}, meta=TCG,
     why=r'^FAIL CLOCK-FAST-UNMAP smp=16 clock: met its 20 s bound before its floors \(381 rounds of 1000, 2198 reads')

# the wake answer's rows in the clock kind's boots: red before it, and by one lost wake
for name, body, fails, why in (
        ('no wake answered (the rows commit)', FW['fixture'](False), FWROWS,
         r'^FAIL WAKE-FAST-TAKEN smp=4 clock: answered 0 of 100000 wakes that found nobody, 99000 wanted'),
        ('one lost wake', FW['fixture'](edit=[('woken 40000 lost 0', 'woken 40000 lost 1')]), {'WAKE-FAST-NOLOST'},
         r'^FAIL WAKE-FAST-NOLOST smp=4 clock: apart: 1 wakes lost in 90000 rounds')):
    serial = head('clock') + block('start', proc(4)) + active_line(4) + CL['fixture']() + body + block('end', proc(4)) + tail()
    case('clock: ' + name, serial, ['--kind', 'clock', '--smp', '4'], set(CL['ROWS']) | (FWROWS - fails) | {'SMP-ACTIVE'}, fails, why=why)

# pax#898: name every rejection through the real parser.
FX = runpy.run_path(str(HERE / 'futexoff-runtime.py'))
fxgood = FX['fixture']()
FKR = runpy.run_path(str(HERE / 'fkey-runtime.py'))
FCR = runpy.run_path(str(HERE / 'fcount-runtime.py'))
fkgood = FKR['fixture']() + FCR['fixture']()
FKROWS = set(FKR['ROWS']) | set(FCR['ROWS'])
for label, body, failrows in (
        ('valid', fxgood, set()),
        ('locked fallback and reservation bypass', FX['fixture'](True), set(FX['ROWS'][:2])),
        ('missing samples', '', set(FX['ROWS'])),
        ('duplicate samples', fxgood * 2, set(FX['ROWS'])),
        ('hold at the limit', fxgood.replace(' 300 30000 ', ' 300 60000000 ', 1), {'MM-FUTEX-OFFLOCK'}),
        ('torn match', fxgood.replace('again 8192 match 0', 'again 8191 match 1'), {'MM-FUTEX-ATOMIC'}),
        ('no race', fxgood.replace('progress 1', 'progress 0'), {'MM-FUTEX-ATOMIC'}),
        ('bad edge', fxgood.replace('edges 1', 'edges 0'), {'MM-FUTEX-ATOMIC'}),
        ('short race', fxgood.replace('again 8192', 'again 8191'), {'MM-FUTEX-ATOMIC'}),
        ('no FIFO', fxgood.replace('fifo 1', 'fifo 0'), {'MM-FUTEX-PARK'}),
        ('watchdog not crossed', fxgood.replace('33000000000', '30000000000'), {'MM-FUTEX-LATE'}),
        ('no contenders', fxgood.replace(' 5 0 0 1 1 0 ', ' 0 0 0 1 1 0 '), {'MM-FUTEX-RESERVE'})):
    serial = head('futexoff') + SMPDEBUG + block('start', proc(4)) + active_line(4) + body + fkgood + block('end', proc(4)) + tail()
    case('futexoff: ' + label, serial, ['--kind', 'futexoff', '--smp', '4', '--lockled'],
         (set(FX['ROWS']) - failrows) | FKROWS | {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, failrows)
# what names a private futex: the four rows green, red while the key is the page frame, red with no lines; the count of
# its waiters: red in a kernel without it, and by one count left behind
for label, body, failrows, why in (
        ('a private futex keyed by its page frame', FKR['fixture'](True) + FCR['fixture'](), set(FKR['ROWS']),
         r'^FAIL WAKE-COW smp=4 futexoff: the wake after the first store to the page found 0, want 1'),
        ('no private-key lines', FCR['fixture'](), set(FKR['ROWS']), r'^FAIL WAKE-ALIAS smp=4 futexoff: 0 `SMP-FKEY alias` lines, one wanted'),
        ('no count of the waiters', FKR['fixture']() + FCR['fixture'](line=False), {'FUTEX-COUNT'},
         r'^FAIL FUTEX-COUNT smp=4 futexoff: no `futex counts` line in /proc/pax-cpus'),
        ('a count left behind at EAGAIN', FKR['fixture']() + FCR['fixture']({'eagain': (20, 0)}), {'FUTEX-COUNT'},
         r'^FAIL FUTEX-COUNT smp=4 futexoff: eagain: the table counts 20, 0 threads wait'),
        ('a waiter found through a new page of another process',
         fkgood.replace('other parked 1 found 0 timed-out 16', 'other parked 1 found 1 timed-out 15'), {'WAKE-REUSE'},
         r'^FAIL WAKE-REUSE smp=4 futexoff: reuse other: private wakes on new pages found 1 waiters')):
    serial = head('futexoff') + SMPDEBUG + block('start', proc(4)) + active_line(4) + fxgood + body + block('end', proc(4)) + tail()
    case('futexoff: ' + label, serial, ['--kind', 'futexoff', '--smp', '4', '--lockled'],
         set(FX['ROWS']) | (FKROWS - failrows) | {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}, failrows, why=why)
case('one: a private futex keyed by its page frame', one_text(1, refuse=refuse_lines() + FKR['fixture'](True) + FCR['fixture']()),
     ['--kind', 'one', '--smp', '1'], {'SMP-ONE', 'SMP-REFUSE', 'FUTEX-COUNT'}, set(FKR['ROWS']),
     why=r'^FAIL WAKE-ALIAS smp=1 one: a private wake through a second mapping of the word found 1, want 0')

# memory calls on one processor, through the real CLI: green, red while each takes the kernel lock again, red by one answer
MCR = runpy.run_path(str(HERE / 'memcall-runtime.py'))
for label, body, failrows, why in (
        ('no second take', MCR['fixture'](), set(), None),
        ('a second take each', MCR['fixture'](3000), {'MEM-NO-RETAKE'},
         r'^FAIL MEM-NO-RETAKE smp=1 one: 3000 second takes of the kernel lock for 3000 memory calls, at most 60 wanted'),
        ('the break as it was', MCR['fixture'](edit={'brk-up': 0}), {'MEM-SAME'}, r'^FAIL MEM-SAME smp=1 one: brk-up: 0, 8192 wanted')):
    case('one: memory calls: ' + label, one_text(1, refuse=refuse_lines() + body), ['--kind', 'one', '--smp', '1'],
         {'SMP-ONE', 'SMP-REFUSE'} | (set(MCR['ROWS']) - failrows), failrows, why=why)

# pax#734: the exitoff kind through the real CLI (tests/mpx6-smp.d/exitoff-runtime.py's rounds; hz 3e9 from head()):
# MM-EXIT-OFFLOCK red at trunk's shape (the exit spins under the kernel lock for the hold), MEM-EXIT-CTID's exactly-once
XOLIB = runpy.run_path(str(HERE / 'exitoff-runtime.py'))
def xo_case(label, n, body, why=None):
    result = XOLIB['evaluate'](body, n, 3000000000)
    passed = {k for k, v in result.items() if v == []} | {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}
    failed = {k for k, v in result.items() if v}
    serial = head('exitoff') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body + block('end', proc(n)) + tail()
    case('exitoff: ' + label, serial, ['--kind', 'exitoff', '--smp', str(n), '--lockled'], passed, failed, why=why)
XOF = XOLIB['fixture']
for n in (1, 4, 16):
    xo_case(f'the exit waits off the lock at {n}', n, XOF(n))
xo_case('trunk: the exit spins under the kernel lock for the hold', 4, XOF(4, spin=270000000, wait=280000000),
        why=r'^FAIL MM-EXIT-OFFLOCK .*spun for the word under the kernel lock 1 ms or more in 64 of 64 rounds')
xo_case('a spin of exactly 1 ms in one round', 16, XOF(16).replace('round 7 done 1 read 1 spin-cycles 30000 ',
        'round 7 done 1 read 1 spin-cycles 3000000 ', 1), why=r'^FAIL MM-EXIT-OFFLOCK .*in 1 of 64 rounds')
# pax#1053: the 1 ms bound is held where the boot's timed bounds are (KVM, no more processors than the host's). Elsewhere the
# host may stop a processor inside a short spin (three hosted boots under TCG, 16 processors on 4: 1.13, 1.33 and 2.05 ms in one
# round each, every other round far under 1 ms), so 1 ms is printed and 10 ms is held, a tenth of the hold: a spin through
# the hold is still red. And 1 ms in more than 3 of the 64 rounds is red: a host's stop met one round in each of those three
# boots, a slower exit would meet many. The 3 rests on those three boots alone. Expectations written here, not taken from
# the evaluator.
XO_ALL = {'SMP-ACTIVE', 'LOCK-RANK-CLEAN', 'MM-EXIT-OFFLOCK', 'MEM-EXIT-CTID', 'MEM-EXIT-RACE'}
def xo_spin(label, cycles, meta, host, why=None, says=None, rounds=(13,), n=16):
    body = XOF(n)
    for k in rounds:
        body = body.replace(f'round {k} done 1 read 1 spin-cycles 30000 ', f'round {k} done 1 read 1 spin-cycles {cycles} ', 1)
    serial = head('exitoff') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body + block('end', proc(n)) + tail()
    red = {'MM-EXIT-OFFLOCK'} if why else set()
    case('exitoff: ' + label, serial, ['--kind', 'exitoff', '--smp', str(n), '--lockled', '--host-cpus', str(host)], XO_ALL - red, red,
         meta=meta, why=why, says=says)
XO_1MS = r'^FAIL MM-EXIT-OFFLOCK .*under the kernel lock 1 ms or more in 1 of 64 rounds \(the longest 1\.33 ms, round 13\)'
XO_10MS = r'^FAIL MM-EXIT-OFFLOCK .*under the kernel lock 10 ms or more in %s of 64 rounds'
XO_SAID = r'^PASS MM-EXIT-OFFLOCK .*1 ms or more in 1 of 64 rounds, the longest %s ms \(3 such rounds at most, 10 ms held: timed bounds printed, not gated'
xo_spin('a 1.33 ms spin in one round under TCG: printed, green', 3990000, TCG, 4, says=XO_SAID % r'1\.330')
xo_spin('the same under KVM, a processor each: red', 3990000, KVM, 16, why=XO_1MS)
xo_spin('a 50 ms spin in one round under TCG: red', 150000000, TCG, 4, why=XO_10MS % 1)
xo_spin('the same 1.33 ms under KVM, 16 processors on 4: printed, green', 3990000, KVM, 4, says=XO_SAID % r'1\.330')
xo_spin('a spin of exactly 10 ms under TCG: red', 30000000, TCG, 4, why=XO_10MS % 1)
xo_spin('a 9.9 ms spin in one round under TCG: printed, green', 29700000, TCG, 4, says=XO_SAID % r'9\.900')
XO_MANY = r'^FAIL MM-EXIT-OFFLOCK .*under the kernel lock 1 ms or more in %s of 64 rounds, at most 3 wanted \(the longest %s ms'
xo_spin('a 1.33 ms spin in three rounds under TCG: printed, green', 3990000, TCG, 4, rounds=(5, 13, 40),
        says=r'^PASS MM-EXIT-OFFLOCK .*1 ms or more in 3 of 64 rounds, the longest 1\.330 ms')
xo_spin('a 1.33 ms spin in four rounds under TCG: red', 3990000, TCG, 4, rounds=(5, 13, 40, 63), why=XO_MANY % (4, r'1\.33'))
xo_spin('a 1.33 ms spin in four rounds under KVM, 16 processors on 4: red', 3990000, KVM, 4, rounds=(5, 13, 40, 63),
        why=XO_MANY % (4, r'1\.33'))
xo_spin('a 2 ms spin in every round under TCG: red', 6000000, TCG, 4, rounds=range(64), n=4, why=XO_MANY % (64, r'2\.00'))
xo_spin('a spin for the whole hold in every round under TCG: red', 270000000, TCG, 4, why=XO_10MS % 64, rounds=range(64), n=4)
xo_case('the hold not met', 4, XOF(4, wait=30000000), why=r'^FAIL MM-EXIT-OFFLOCK .*40 ms or more in 0 of 64 rounds')
def xo_miss(body, rounds):
    for k in rounds:
        body = body.replace(f'round {k} done 1 read 1 spin-cycles 30000 wait-cycles 270000000 ',
                            f'round {k} done 1 read 1 spin-cycles 30000 wait-cycles 100000000 ', 1)
    return body
xo_case('four rounds missed the hold', 4, xo_miss(XOF(4), (1, 2, 3, 4)))
xo_case('five rounds missed the hold', 4, xo_miss(XOF(4), (1, 2, 3, 4, 5)), why=r'in 59 of 64 rounds, want 60')
for old, new, label in (('woken 1', 'woken 2', 'a second wake'), ('second -110', 'second 0', 'a wake of the canary'),
                        ('canary 0x5105e817', 'canary 0x0', 'a second zero'), ('other 0', 'other 1', 'a failed wait')):
    xo_case(label, 4, XOF(4).replace(old, new, 1), why=r'^FAIL MEM-EXIT-CTID ')
xo_case('a round missing', 16, XOF(16).replace('SMP-EXITOFF round 63 ', 'SMP-EXITOFF rnd 63 ', 1))
xo_case('a round not finished', 4, XOF(4).replace('round 9 done 1', 'round 9 done 0', 1))
xo_case('no not-asked line at 1', 1, '')
# pax#734, the first real-hardware dry: a test kernel makes no brk hold until CPU 0's tick has timed the TSC against its
# clock (a second or more after boot), and under KVM the first rounds ran before it. The probe now waits for the rate
# (`klock-ledger hz` in /proc/pax-klock) and says so; without that line neither row that needs the hold may pass.
# Expectations written here, not taken from the evaluator.
XO_LIVE = re.compile(r'^SMP-EXITOFF hold-live .*\n', re.M)
XO_NEEDS_HOLD = {'MM-EXIT-OFFLOCK', 'MEM-EXIT-RACE'}
XO_NOT_HOLD = {'SMP-ACTIVE', 'LOCK-RANK-CLEAN', 'MEM-EXIT-CTID'}
def xo_serial(n, body):
    return head('exitoff') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body + block('end', proc(n)) + tail()
for n in (4, 16):
    case(f'exitoff: no hold-live line at {n}', xo_serial(n, XO_LIVE.sub('', XOF(n))),
         ['--kind', 'exitoff', '--smp', str(n), '--lockled'], XO_NOT_HOLD, XO_NEEDS_HOLD,
         why=r'^FAIL MM-EXIT-OFFLOCK .*no `SMP-EXITOFF hold-live hz` line')
case('exitoff: the rate never measured (hold-live none)', xo_serial(16, XO_LIVE.sub('', XOF(16)).replace(
         'SMP-EXITOFF begin rounds', 'SMP-EXITOFF hold-live none waited-ms 10000\nSMP-EXITOFF begin rounds', 1)),
     ['--kind', 'exitoff', '--smp', '16', '--lockled'], XO_NOT_HOLD, XO_NEEDS_HOLD,
     why=r'^FAIL MEM-EXIT-RACE .*no `SMP-EXITOFF hold-live hz` line')
# the dry's own reading at 16 (spin bound 0.009 ms, the least wait off the lock 0.0 ms, median 90.1 ms, rounds 0-6 with
# no hold; its race rounds as read there, group refused 8, exec committed 8, unmap no wake 8): still red, the threshold kept
# at 60 of 64, and only by MM-EXIT-OFFLOCK
def xo_dry16():
    body = XOF(16, spin=27000, wait=270327000, exec_='committed')
    for k in range(7):
        body = body.replace(f'round {k} done 1 read 1 spin-cycles 27000 wait-cycles 270327000 hold-cycles 300000000 ',
                            f'round {k} done 1 read 1 spin-cycles 27000 wait-cycles 57000 hold-cycles 90000 ', 1)
    return body
case('exitoff: the first real-hardware dry at 16, rounds 0-6 before the hold', xo_serial(16, xo_dry16()),
     ['--kind', 'exitoff', '--smp', '16', '--lockled'], XO_NOT_HOLD | {'MEM-EXIT-RACE'}, {'MM-EXIT-OFFLOCK'},
     why=r'^FAIL MM-EXIT-OFFLOCK .*in 57 of 64 rounds, want 60: the hold was not met \(rounds \[0, 1, 2, 3, 4, 5, 6\]')

# pax#734 (F3): MEM-EXIT-RACE, the exitoff boot's race rounds (exitoff-runtime.py's race_fixture), each expectation
# written here rather than taken from the evaluator: the group's end and an exec inside the exit's wait end it in place
# before its commit (its word, on a page the parent reads after the child is gone, untouched and no wake), an unmap of
# its word's page first leaves no wake; trunk's shape (the exit commits first) red by name
XR_OTHERS = {'SMP-ACTIVE', 'LOCK-RANK-CLEAN', 'MM-EXIT-OFFLOCK', 'MEM-EXIT-CTID'}
def xr_case(label, n, body, race, why=None, says=None):
    passes = XR_OTHERS | ({'MEM-EXIT-RACE'} if race else set()) if n >= 4 else {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'}
    serial = head('exitoff') + SMPDEBUG + block('start', proc(n)) + active_line(n) + body + block('end', proc(n)) + tail()
    case('exitoff race: ' + label, serial, ['--kind', 'exitoff', '--smp', str(n), '--lockled'], passes,
         {'MEM-EXIT-RACE'} if race is False else set(), why=why, says=says)
# The exec clause, restated after the first KVM dry (cases committed before the evaluator's change): an exec takes the
# space's word twice, once to read its arguments (then given back) and once to commit, and an exit that meets the first
# take reserves the word, so in this round shape (exec 5 ms into the hold, the exit at 15 ms) the exit commits between
# the two takes: exactly once, before exec's commit, and exec then commits (0x700). A refusal there would be exec's
# commit first, which this shape does not produce; refusal is shown by the group rounds. The dry's race readings at 4
# and at 16 (group refused 8 of 8, exec committed 8 of 8 with status 0x700, unmap no wake in 8 of 8): green.
for n in (4, 16):
    xr_case(f'the first KVM dry\'s race readings at {n}: group refused, exec committed before its commit', n,
            XOF(n, exec_='committed'), True,
            says=r'^PASS MEM-EXIT-RACE .*group: refused 8 of 8, committed 0; exec: refused 0 of 8, committed 8; '
                 r'unmap: no wake in 8 of 8')
xr_case('under four processors: not asked', 1, XOF(1), None, says=r'^NOT-ASKED MEM-EXIT-RACE ')
xr_case('no race not-asked line at 1', 1, XOF(1).replace('SMP-EXITRACE not-asked', 'SMP-EXITRACE skipped', 1), False,
        why=r'^FAIL MEM-EXIT-RACE .*no `SMP-EXITRACE not-asked` line')
xr_case('trunk: the exit commits before the group ends', 4, XOF(4, group='committed'), False,
        why=r'^FAIL MEM-EXIT-RACE .*group: the exit was never ended in place before its commit \(refused in 0 of 8')
xr_case('trunk: the exit commits before the group ends and before the exec', 4,
        XOF(4, group='committed', exec_='committed'), False,
        why=r'^FAIL MEM-EXIT-RACE smp=4 exitoff: group: the exit was never ended in place before its commit '
            r'\(refused in 0 of 8 rounds, want 8; committed in 8\)$')
# the exec clause's reds: the exit never committed (ended in place: exec's commit first) in every round or in one, and
# committed after exec's commit (its word untouched through both of the parent's waits, zeroed only once the exec'd
# image had exited); committed twice is the second wake and the second zero below
xr_case('exec: the exit ended in place in every round, never committed', 16, XOF(16, exec_='refused'), False,
        why=r'^FAIL MEM-EXIT-RACE .*exec: the exit was ended in place in 8 of 8 rounds, want 0: in this shape it commits '
            r'between exec\'s two takes of the word, before exec\'s commit \(committed in 0\)')
# the fix's plant (the exit's take put back under the kernel lock, before its wait): the exit spins for the hold and
# commits before the group's end and the exec, so exactly these two rows are red and MEM-EXIT-CTID stays green; its
# unmap rounds wake their waiter (the locked spin ignores the unmap's reservation), as the first KVM dry read
for n in (4, 16):
    case(f'exitoff plant: the exit taken under the kernel lock at {n}',
         head('exitoff') + SMPDEBUG + block('start', proc(n)) + active_line(n) +
         XOF(n, spin=270000000, wait=280000000, group='committed', exec_='committed', unmap='woken') +
         block('end', proc(n)) + tail(),
         ['--kind', 'exitoff', '--smp', str(n), '--lockled'], {'SMP-ACTIVE', 'LOCK-RANK-CLEAN', 'MEM-EXIT-CTID'},
         {'MM-EXIT-OFFLOCK', 'MEM-EXIT-RACE'},
         why=r'^FAIL MM-EXIT-OFFLOCK .*spun for the word under the kernel lock 1 ms or more in 64 of 64 rounds')
xr_case('one group round committed', 4, XOF(4, group=['refused'] * 7 + ['committed']), False,
        why=r'group: the exit ended in place in 7 of 8 rounds, want 8')
xr_case('exec refused in one round of eight', 4, XOF(4, exec_=['committed'] * 7 + ['refused']), False,
        why=r'^FAIL MEM-EXIT-RACE .*exec: the exit was ended in place in 1 of 8 rounds, want 0: .*\(committed in 7\)')
def xr_sub(body, kind, k, old, new):
    tag = f'SMP-EXITRACE round {kind} {k} '
    i = body.index(tag)
    j = body.index('\n', i)
    assert old in body[i:j], (kind, k, old)
    return body[:i] + body[i:j].replace(old, new, 1) + body[j:]
X4 = C4 = XOF(4, exec_='committed')
for base, kind, k, old, new, label, why in (
        (X4, 'group', 2, 'wait -110 word 0xce', 'wait -110 word 0x0', 'zeroed without a wake', r'group round 2: not exactly once'),
        (C4, 'exec', 3, 'second -110', 'second 0', 'a second wake', r'exec round 3: not exactly once'),
        (C4, 'exec', 3, 'after 0x5105e817', 'after 0x0', 'a second zero', r'exec round 3: not exactly once'),
        (X4, 'group', 5, 'final 0xd7', 'final 0x0', 'a zero after a refusal', r'group round 5: not exactly once'),
        (C4, 'exec', 1, 'wait 0 word 0x0', 'wait -11 word 0x0', 'the parent not parked before the exit',
         r'exec round 1: not exactly once'),
        (X4, 'group', 0, 'status 0x500', 'status 0x0', "the group's end not seen", r'group round 0: status 0x0, want 0x500'),
        (X4, 'exec', 6, 'status 0x700', 'status 0x4200', 'the exec failed', r'exec round 6: status 0x4200, want 0x700'),
        (C4, 'exec', 2, 'wait 0 word 0x0 second -110 after 0x5105e817 final 0x5105e817',
         'wait -110 word 0xcf second -110 after 0xcf final 0x0', 'the exit committed after exec\'s commit',
         r'exec round 2: the exit committed after exec\'s commit: its word untouched through both waits, zeroed only '
         r'after the exec\'d image exited \(final 0x0\)'),
        (X4, 'unmap', 4, 'jwait -110', 'jwait 0', 'a wake after the unmap', r'unmap round 4: the waiter returned 0'),
        (X4, 'unmap', 4, 'unmapped 0', 'unmapped -22', 'the unmap refused', r'unmap round 4 attempt 1: munmap returned -22'),
        (X4, 'unmap', 7, 'status 0x0', 'status 0xb', 'the group killed by a fault',
         r'unmap round 7 attempt 1: status 0xb, want 0x0'),
        (X4, 'group', 1, 'ready 1', 'ready 0', 'a round not started', r'group round 1: did not start')):
    xr_case(label, 4, xr_sub(base, kind, k, old, new), False, why=why)
xr_case('an unmap round with a group round\'s tail', 4, xr_sub(X4, 'unmap', 2,
        'jwait -110 unmapped 0 attempt 1 parked 1 formed 1 seen-after-start 20000000 jback-after-start 3000000000',
        'wait -110 word 0xd0 second -110 after 0xd0 final 0xd0'), False, why=r'unmap round 2: the wrong record')
# pax#910: the unmap round's order made, not timed: the waiter seen asleep before the hold, the exit let go only once
# the munmap is seen waiting (`formed 1`); an attempt not formed is tried again, and only formed attempts are held to
# the no-wake rule
xr_case('the plant\'s shape: the exit let go at the hold\'s start, a formed attempt woken', 4,
        XOF(4, exec_='committed', unmap='woken'), False,
        why=r'unmap round 0: the waiter returned 0, want -110 \(formed: the munmap was seen waiting')
xr_case('an unformed attempt woken, then a formed one quiet: green', 16,
        XOF(16, exec_='committed', unmap=['retried'] * 3 + ['quiet'] * 5), True,
        says=r'^PASS MEM-EXIT-RACE .*unmap: no wake in 8 of 8 formed rounds \(formed at the first attempt in 5, never in 0;')
# a round never formed in six attempts says nothing about the kernel: printed, not judged; but at least 7 of 8 must form
xr_case('a round never formed in six attempts: printed, not judged', 4,
        XOF(4, exec_='committed', unmap=['quiet'] * 7 + ['never']), True,
        says=r'^PASS MEM-EXIT-RACE .*unmap: no wake in 7 of 7 formed rounds \(formed at the first attempt in 7, never in 1;')
xr_case('two rounds never formed: under the floor', 4,
        XOF(4, exec_='committed', unmap=['never'] + ['quiet'] * 6 + ['never']), False,
        why=r'unmap: 6 of 8 rounds formed, want 7: rounds \[0, 7\] never saw the munmap waiting in 6 attempts')
xr_case('a round left unformed after two attempts', 4, XOF(4, exec_='committed').replace(
        'jwait -110 unmapped 0 attempt 1 parked 1 formed 1 seen-after-start 20000000 jback-after-start 3000000000\n'
        'SMP-EXITRACE round group 1 ',
        'jwait -110 unmapped 0 attempt 1 parked 1 formed 0 seen-after-start 0 jback-after-start 3000000000\n'
        'SMP-EXITRACE round unmap 0 ready 1 tid 202 status 0x0 exit-after-start 45000000 call-after-start 15000000 '
        'call-ret-after-start 300000000 hold-cycles 300000000 jwait -110 unmapped 0 attempt 2 parked 1 formed 0 '
        'seen-after-start 0 jback-after-start 3000000000\nSMP-EXITRACE round group 1 ', 1), False,
        why=r'unmap round 0: stopped after 2 attempts, none formed, want 6')
xr_case('the waiter not seen asleep before the hold', 4, XOF(4, exec_='committed', unmap=['unparked'] + ['quiet'] * 7),
        False, why=r'unmap round 0 attempt 1: the waiter was not seen asleep in its wait before the hold')
xr_case('a seventh attempt', 4, XOF(4, exec_='committed').replace(
        'jwait -110 unmapped 0 attempt 1 parked 1 formed 1 seen-after-start 20000000 jback-after-start 3000000000\n'
        'SMP-EXITRACE round group 1 ',
        'jwait -110 unmapped 0 attempt 1 parked 1 formed 0 seen-after-start 0 jback-after-start 3000000000\n'
        + ''.join(f'SMP-EXITRACE round unmap 0 ready 1 tid 202 status 0x0 exit-after-start 45000000 call-after-start '
                  f'15000000 call-ret-after-start 300000000 hold-cycles 300000000 jwait -110 unmapped 0 attempt {a} '
                  f'parked 1 formed {int(a == 7)} seen-after-start 0 jback-after-start 3000000000\n' for a in range(2, 8))
        + 'SMP-EXITRACE round group 1 ', 1), False, why=r'an unmap round up to 6 attempts')
xr_case('a race round missing', 16, XOF(16).replace('SMP-EXITRACE round exec 7 ', 'SMP-EXITRACE rnd exec 7 ', 1), False,
        why=r'^FAIL MEM-EXIT-RACE .*rounds 0-7 of each kind once')
xr_case('the race rounds not done', 4, XOF(4).replace('SMP-EXITRACE done\n', '', 1), False,
        why=r'^FAIL MEM-EXIT-RACE .*one `done`')
# a fault in the unmap's child (the exit's word written after its page went): the kernel's kill line reds every row
case('exitoff race: a kill line in an unmap round', head('exitoff') + SMPDEBUG + block('start', proc(4)) + active_line(4) +
     X4.replace('SMP-EXITRACE round unmap 3 ', 'user: smpprobe pid 77 killed: SIGSEGV at 0x7000\nSMP-EXITRACE round unmap 3 ', 1) +
     block('end', proc(4)) + tail(), ['--kind', 'exitoff', '--smp', '4', '--lockled'], {'SMP-ACTIVE', 'LOCK-RANK-CLEAN'},
     {'MM-EXIT-OFFLOCK', 'MEM-EXIT-CTID', 'MEM-EXIT-RACE'}, why=r'^FAIL MEM-EXIT-RACE .*the kernel said: .*killed: SIGSEGV')

# KLOCK-WAIT-SAMPLE: the wait counters time one waited entry in `klock wait-every`, exactly; silent before the counters
KWS = {'KLOCK-WAIT-SAMPLE'}
case('one: the wait sample line and words: KLOCK-WAIT-SAMPLE green', one_text(1, klock={0: (0, 0, 0)}), O1,
     KWS | KWZ | {'SMP-ONE', 'SMP-REFUSE'}, set(), says=r'^PASS KLOCK-WAIT-SAMPLE smp=1 one: 2 reads, every 8')
case('one: a kernel before the wait counters: KLOCK-WAIT-SAMPLE silent', one_text(1, klock=None), O1,
     {'SMP-ONE', 'SMP-REFUSE'}, KWZ)
case('one: 17 waits, 3 timed at every 8: KLOCK-WAIT-SAMPLE green (KLOCK-WAIT-ZERO red)',
     one_text(1, klock={0: (5200, 0, 17)}), O1, KWS | {'SMP-ONE', 'SMP-REFUSE'}, KWZ,
     says=r'^PASS KLOCK-WAIT-SAMPLE smp=1 one: 2 reads, every 8: .*\(17 waits at `end`\)')
case('one: every wait timed under every 8 (the every-wait control): KLOCK-WAIT-SAMPLE red',
     one_text(1, klock={0: (5200, 0, 17)}).replace(' klock-timed 3', ' klock-timed 17'), O1, {'SMP-ONE', 'SMP-REFUSE'},
     KWZ | KWS, why=r'`start` \(every 8\): cpu 0 timed 17 of 17 waits \(want 3\)')
case('one: no `klock wait-every` line (a kernel before the sample): KLOCK-WAIT-SAMPLE red',
     one_text(1, klock={0: (0, 0, 0)}).replace('klock wait-every 8\n', ''), O1, KWZ | {'SMP-ONE', 'SMP-REFUSE'}, KWS,
     why=r'`start`: no `klock wait-every` line')
case('one: no klock-timed word: KLOCK-WAIT-SAMPLE red',
     one_text(1, klock={0: (0, 0, 0)}).replace(' klock-timed 0', ''), O1, KWZ | {'SMP-ONE', 'SMP-REFUSE'}, KWS,
     why=r'cpu 0 has no klock-timed word')

# --- the kernel lock's held counter, /proc/pax-held (kernel/klock, shipped) ----------------------------------------
# KLOCK-HELD-SAMPLE (every read): each processor's timed takes ceil(takes / every); KLOCK-HELD-LEDGER (the ledger kind,
# every take timed): the counter against the ledger over the window. HCLS: the classes as the kernel prints them.
HCLS = ('file', 'memory', 'futex', 'process', 'other', 'fault', 'tick', 'interrupt', 'retake')


def held_file(cpus, classes, every=8, timed=None, cycles=None, inner=(0, 0, 0, 0), hz=HZ, ncpus=None, cut=()):
    # cpus: [(takes, timed, cycles, (disk, shoot, mmspin, kthread))]; classes: {class: takes} (the rest 0); the timed
    # total the processors' unless given; `cut` drops the lines whose start it names
    t = f'klock-held every {every} hz {hz} cpus {len(cpus) if ncpus is None else ncpus}\n'
    t += 'klock-held takes ' + ' '.join(f'{c} {classes.get(c, 0)}' for c in HCLS) + '\n'
    cyc = cycles or {'file': sum(c[2] for c in cpus)}
    t += 'klock-held cycles ' + ' '.join(f'{c} {cyc.get(c, 0)}' for c in HCLS) + '\n'
    t += (f'klock-held timed {sum(c[1] for c in cpus) if timed is None else timed} inner disk {inner[0]} shoot '
          f'{inner[1]} mmspin {inner[2]} kthread {inner[3]}\n')
    t += ''.join(f'cpu {i} takes {c[0]} timed {c[1]} cycles {c[2]} inner {c[3][0]} {c[3][1]} {c[3][2]} {c[3][3]}\n'
                 for i, c in enumerate(cpus))
    return ''.join(x + '\n' for x in t.splitlines() if not any(x.startswith(k) for k in cut))


def hblock(tag, body):
    return f'SMP-HELD {tag} missing errno 2\n' if body is None else f'SMP-HELD {tag} begin\n{body}SMP-HELD {tag} end\n'


def sample(takes, every=8):
    return [(k, -(-k // every), 1000 * k, (0, 0, 0, 0)) for k in takes]


def with_held(text, blocks):
    # the probe's reads at its start (after the start census) and at its end (before `SMP-PROBE done`)
    i = text.index('SMP-PROC start end\n') + len('SMP-PROC start end\n')
    text = text[:i] + blocks[0] + text[i:]
    return text.replace('SMP-PROBE done\n', blocks[-1] + 'SMP-PROBE done\n', 1) if len(blocks) > 1 else text


HS = {'KLOCK-HELD-SAMPLE'}
ONE_HELD = [hblock('start', held_file(sample([4003]), {'other': 4003})),
            hblock('end', held_file(sample([9177]), {'other': 4003, 'file': 5174}))]
case('one: the held counter times one take in 8: KLOCK-HELD-SAMPLE green', with_held(one_text(1), ONE_HELD), O1,
     HS | KWZ | {'SMP-ONE', 'SMP-REFUSE'}, set(),
     says=r"^PASS KLOCK-HELD-SAMPLE smp=1 one: 2 reads, every 8: each processor's timed takes ceil\(takes / every\) "
          r"\(9177 takes and 1148 timed at `end`\)")
case('nosmp: one processor counted: green', with_held(one_text(4, True, boot_line=nosmp_line), ONE_HELD), NS4,
     HS | KWZ | {'SMP-NOSMP'}, set(), dumps=[parked] * 3)
case('one: no /proc/pax-held (a kernel before the counter): KLOCK-HELD-SAMPLE red',
     with_held(one_text(1), [hblock('start', None), hblock('end', None)]), O1, KWZ | {'SMP-ONE', 'SMP-REFUSE'}, HS,
     why=r'`start`: the file is missing \(missing errno 2\)')
case('one: every take timed under every 8 (the every-take control): red',
     with_held(one_text(1), [hblock('start', held_file([(4003, 4003, 9, (0,) * 4)], {'other': 4003}))]), O1,
     KWZ | {'SMP-ONE', 'SMP-REFUSE'}, HS, why=r'`start` \(every 8\): cpu 0 timed 4003 of 4003 takes \(want 501\)')
case('one: the first take not timed (the countdown starts at 1): red',
     with_held(one_text(1), [hblock('start', held_file([(4001, 500, 9, (0,) * 4)], {'other': 4001}))]), O1,
     KWZ | {'SMP-ONE', 'SMP-REFUSE'}, HS, why=r'cpu 0 timed 500 of 4001 takes \(want 501\)')
case('one: the classes\' takes short of the processors\': red',
     with_held(one_text(1), [hblock('start', held_file(sample([4003]), {'other': 4000}))]), O1,
     KWZ | {'SMP-ONE', 'SMP-REFUSE'}, HS, why=r"the processors' takes 4003 and timed against the totals' 4000")
case('one: a processor line missing: red',
     with_held(one_text(1), [hblock('start', held_file(sample([4003]), {'other': 4003}, cut=('cpu 0',)))]), O1,
     KWZ | {'SMP-ONE', 'SMP-REFUSE'}, HS, why=r'0 processor lines for `cpus 1`')
case('one: no inner line: red',
     with_held(one_text(1), [hblock('start', held_file(sample([4003]), {'other': 4003}, cut=('klock-held timed',)))]),
     O1, KWZ | {'SMP-ONE', 'SMP-REFUSE'}, HS, why=r'no `klock-held timed` line')


# KLOCK-HELD-FUTEX (the probe's `one` mode): the futex outcomes over the window between the reads `futex-0` and
# `futex-1`, exactly 100 wakes with no waiter, 50 waits whose word differed, 10 deadlines passed, 3 parked and timed
# out. FX: the outcomes as the kernel prints them.
FX = ('wake0', 'wake', 'woken', 'eagain', 'passed', 'parked', 'timedout', 'error', 'scanned')
FXW = dict(wake0=100, eagain=50, passed=10, parked=3, timedout=3)


def fx_file(takes, fx):
    # a held read with the futex line (`fx` a dict of outcome counts, the rest 0; None: no futex line)
    t = held_file(sample([takes]), {'other': takes})
    return t if fx is None else t + 'klock-held futex ' + ' '.join(f'{k} {fx.get(k, 0)}' for k in FX) + '\n'


def fx_text(d=FXW, base=None, done=True, reads=('futex-0', 'futex-1'), n=1, nosmp=False, missing=()):
    # one_text with the probe's futex step after SMP-REFUSE: the two reads, `d` the window's counts on top of `base`
    b = base or dict(wake0=7, woken=2, wake=2, eagain=1)
    e = {k: b.get(k, 0) + d.get(k, 0) for k in FX}
    blocks = {'futex-0': hblock('futex-0', fx_file(4100, b)), 'futex-1': hblock('futex-1', fx_file(4400, e))}
    step = ''.join(hblock(r, None) if r in missing else blocks[r] for r in reads)
    step += 'SMP-FUTEX done wake0 100 eagain 50 passed 10 parked 3 timedout 3\n' if done else ''
    t = one_text(n, nosmp, boot_line=nosmp_line if nosmp else None, refuse=refuse_lines() + step)
    return with_held(t, ONE_HELD)


FXR = {'KLOCK-HELD-FUTEX'}
ONE_OK = HS | KWZ | {'SMP-ONE', 'SMP-REFUSE'}
case('one: the futex outcomes over the window exact: KLOCK-HELD-FUTEX green', fx_text(), O1, ONE_OK | FXR, set(),
     says=r'^PASS KLOCK-HELD-FUTEX smp=1 one: over the window: 100 wakes with no waiter, 50 waits whose word differed')
case('nosmp: the futex outcomes exact: green', fx_text(n=4, nosmp=True), NS4, HS | KWZ | {'SMP-NOSMP'} | FXR, set(),
     dumps=[parked] * 3)
case('one: a kernel before the futex counter (no futex line): red',
     with_held(one_text(1, refuse=refuse_lines() + hblock('futex-0', fx_file(4100, None)) +
                        hblock('futex-1', fx_file(4400, None)) + 'SMP-FUTEX done\n'), ONE_HELD), O1, ONE_OK, FXR,
     why=r'`futex-0`: no `klock-held futex` line')
case('one: a wait whose word differed counted as a wake with no waiter (the control): red',
     fx_text(dict(FXW, wake0=150, eagain=0)), O1, ONE_OK, FXR,
     why=r'over the window wake0 150 \(want 100\), eagain 0 \(want 50\)$')
case('one: a passed deadline parked and timed out: red', fx_text(dict(FXW, passed=0, parked=13, timedout=13)), O1,
     ONE_OK, FXR, why=r'passed 0 \(want 10\), parked 13 \(want 3\), timedout 13 \(want 3\)')
case('one: a wake walked a link with no waiter: red', fx_text(dict(FXW, scanned=1)), O1, ONE_OK, FXR,
     why=r'scanned 1 \(want 0\)')
case('one: the second read missing: red', fx_text(reads=('futex-0',)), O1, ONE_OK, FXR, why=r'no `futex-1` read')
case('one: the second read refused (the file missing): red, KLOCK-HELD-SAMPLE too', fx_text(missing=('futex-1',)), O1,
     ONE_OK - HS, FXR | HS, why=r'`futex-1`: the file is missing \(missing errno 2\)')
case('one: the futex step did not finish: red', fx_text(done=False), O1, ONE_OK, FXR, why=r'no `SMP-FUTEX done`')
case('one: a probe before the futex step: KLOCK-HELD-FUTEX silent (in neither set)', with_held(one_text(1), ONE_HELD), O1,
     ONE_OK, set())


# RET-FAST (the probe's `one` mode, after its futex step): the return's fast way over 2,000 getppid calls between the
# reads `ret-0` and `ret-1`: the `klock-held ret-ways` line's fast count grown by 95% of them at least (1,900).
def rf_text(fast=1990, full=12, done=True, reads=('ret-0', 'ret-1'), lines=(True, True), calls=2000, **kw):
    # fx_text with the probe's return step after its futex step: the two reads, `fast` and `full` the window's counts
    base = (5000, 300)
    ways = {'ret-0': base, 'ret-1': (base[0] + fast, base[1] + full)}
    step = ''
    for i, r in enumerate(reads):
        takes = 4500 + 100 * i
        body = held_file(sample([takes]), {'other': takes})
        if lines[i]:
            body += f'klock-held ret-ways fast {ways[r][0]} full {ways[r][1]}\n'
        step += hblock(r, body)
    step += f'SMP-RETFAST done calls {calls}\n' if done else ''
    mark = 'SMP-FUTEX done wake0 100 eagain 50 passed 10 parked 3 timedout 3\n'
    t = fx_text(**kw)
    assert t.count(mark) == 1
    return t.replace(mark, mark + step)


RFR = {'RET-FAST'}
case('one: 1990 of 2000 calls returned fast: RET-FAST green', rf_text(), O1, ONE_OK | FXR | RFR, set(),
     says=r'^PASS RET-FAST smp=1 one: over the window 1990 returns fast and 12 walked for 2000 calls \(at least 1900')
case('nosmp: the fast way taken: green', rf_text(n=4, nosmp=True), NS4, HS | KWZ | {'SMP-NOSMP'} | FXR | RFR, set(),
     dumps=[parked] * 3)
case('one: exactly 1900 fast (the bound): green', rf_text(fast=1900, full=100), O1, ONE_OK | FXR | RFR, set())
case('one: 1899 fast (one under the bound): red', rf_text(fast=1899, full=101), O1, ONE_OK | FXR, RFR,
     why=r'over the window 1899 returns fast and 101 walked for 2000 calls: fewer than 1900 fast$')
case('one: the walk run for every return (the plant nofast): red', rf_text(fast=0, full=2010), O1, ONE_OK | FXR, RFR,
     why=r'0 returns fast and 2010 walked')
case('one: a kernel before the fast way (no ret-ways line): red', rf_text(lines=(False, False)), O1, ONE_OK | FXR, RFR,
     why=r'`ret-0`: no `klock-held ret-ways` line')
case('one: the second read missing: red', rf_text(reads=('ret-0',)), O1, ONE_OK | FXR, RFR, why=r'no `ret-1` read')
case('one: the return step did not finish: red', rf_text(done=False), O1, ONE_OK | FXR, RFR,
     why=r'no `SMP-RETFAST done calls N`')


# RET-MASK (the probe's `one` mode, after its return step): 2,000 mask changes with nothing pending between the reads
# `mask-0` and `mask-1`, then 20 signals raised while blocked, the thread's own and the process's in turn.
def rm_text(fast=1990, full=12, done=True, reads=('mask-0', 'mask-1'), lines=True, samples=20, bad=None, **kw):
    base = (9000, 400)
    ways = {'mask-0': base, 'mask-1': (base[0] + fast, base[1] + full)}
    step = ''
    for i, r in enumerate(reads):
        takes = 7500 + 100 * i
        body = held_file(sample([takes]), {'other': takes})
        if lines:
            body += f'klock-held ret-ways fast {ways[r][0]} full {ways[r][1]}\n'
        step += hblock(r, body)
    for k in range(samples):
        held, after = (bad[1:] if bad and bad[0] == k else (0, 1))
        step += f'SMP-RETMASK sample {k} {"process" if k % 2 else "thread"} start {k} held {k + held} after {k + after}\n'
    step += 'SMP-RETMASK done calls 2000\n' if done else ''
    mark = 'SMP-RETFAST done calls 2000\n'
    t = rf_text(**kw)
    assert t.count(mark) == 1
    return t.replace(mark, mark + step)


RMR = {'RET-MASK'}
case('one: 1990 of 2000 mask changes returned fast, 20 raises taken: RET-MASK green', rm_text(), O1, ONE_OK | FXR | RFR | RMR, set(),
     says=r'^PASS RET-MASK smp=1 one: over the window 1990 returns fast and 12 walked for 2000 mask changes')
case('one: exactly 1900 mask changes fast (the bound): green', rm_text(fast=1900, full=100), O1, ONE_OK | FXR | RFR | RMR, set())
case('one: 1899 mask changes fast: red', rm_text(fast=1899, full=101), O1, ONE_OK | FXR | RFR, RMR, why=r'fewer than 1900 fast')
case('one: every mask change walks (a mark after each): red', rm_text(fast=6, full=2000), O1, ONE_OK | FXR | RFR, RMR,
     why=r'6 returns fast and 2000 walked')
case('one: a thread\'s signal not taken once unblocked (the plant nomask): red', rm_text(bad=(4, 0, 0)), O1, ONE_OK | FXR | RFR, RMR,
     why=r'raise 4 \(thread\): not taken')
case('one: a process\'s signal not taken once unblocked: red', rm_text(bad=(5, 0, 0)), O1, ONE_OK | FXR | RFR, RMR,
     why=r'raise 5 \(process\): not taken')
case('one: two signals taken at one unblocking call: red', rm_text(bad=(5, 0, 2)), O1, ONE_OK | FXR | RFR, RMR,
     why=r'raise 5 \(process\): 2 signals taken at the unblocking call, one wanted')
case('one: a signal taken while blocked: red', rm_text(bad=(7, 1, 1)), O1, ONE_OK | FXR | RFR, RMR, why=r'raise 7 \(process\): taken while blocked')
case('one: nineteen raises printed: red', rm_text(samples=19), O1, ONE_OK | FXR | RFR, RMR, why=r'19 raises printed in order, 20 wanted')
case('one: the second mask read missing: red', rm_text(reads=('mask-0',)), O1, ONE_OK | FXR | RFR, RMR, why=r'no `mask-1` read')
case('one: the mask step did not finish: red', rm_text(done=False), O1, ONE_OK | FXR | RFR, RMR, why=r'no `SMP-RETMASK done calls N`')


# KLOCK-HELD-CALLS, KLOCK-HELD-HIST and KLOCK-HELD-INNER: /proc/pax-calls read right after each /proc/pax-held read
# (`SMP-CALLS <tag>`), and the held reads' walks and segments lines. CC: the call classes as the kernel prints them;
# CCLS: the class of each call number used here (held_class's sets).
CC = ('file', 'memory', 'futex', 'process', 'other')
CCLS = {0: 'file', 2: 'file', 9: 'memory', 39: 'other', 57: 'process', 202: 'futex'}


def calls_file(calls, timed, hist, ncpus=1, fix=None, more=''):
    # calls: {nr: (takes, path, copy, cycles)}; the header's takes by class the calls' (other 100 more: takes outside
    # a call), then `fix` over them; hist: {class: (longest, {bucket: count})}
    takes = dict.fromkeys(CC, 0)
    for nr, e in calls.items():
        takes[CCLS[nr]] += e[0]
    takes['other'] += 100
    takes.update(fix or {})
    t = f'klock-calls every 8 hz {HZ} cpus {ncpus} timed {timed} takes ' + ' '.join(f'{c} {takes[c]}' for c in CC)
    t += '\n' + ''.join(f'call {nr} {a} {pa} {u} {c}\n' for nr, (a, pa, u, c) in sorted(calls.items()))
    t += ''.join(f'hist {cl} longest {lg}' + ''.join(f' {b}:{n}' for b, n in sorted(bk.items())) + '\n'
                 for cl, (lg, bk) in hist.items())
    return t + more


def cblock(tag, body):
    return f'SMP-CALLS {tag} missing errno 2\n' if body is None else f'SMP-CALLS {tag} begin\n{body}SMP-CALLS {tag} end\n'


def with_calls(text, blocks):
    # each `SMP-CALLS <tag>` block right after the `SMP-HELD <tag>` read
    for tag, body in blocks.items():
        m = re.search(rf'^SMP-HELD {re.escape(tag)} (?:end|missing errno \d+)\n', text, re.M)
        text = text[:m.end()] + cblock(tag, body) + text[m.end():]
    return text


def with_inner(text, path=1000, copy=500, n=100, claim=800, release=1200, tags=None, reads=(3, 300, 10, 10, 10),
               rhist='6:3', ret=(50, 100, 200, 300)):
    # the walks and segments lines in every held read (`tags`: only those), after its `klock-held timed` line
    def one(m):
        if tags is not None and m[1] not in tags:
            return m[0]
        return m[0].replace('\nklock-held timed', '\nklock-held walks path %d copy %d\nklock-held segments n %d '
                            'claim-dispatch %d end-release %d\nklock-held reads n %d bytes %d writable %d lookup %d '
                            'copy %d\nklock-held read-hist %s\nklock-held return n %d signal %d handback %d release %d'
                            '\nklock-held timed' % ((path, copy, n, claim, release) + reads + (rhist,) +
                                                   (ret or (0, 0, 0, 0))), 1).replace(
            '' if ret else '\nklock-held return n 0 signal 0 handback 0 release 0', '')
    return re.sub(r'^SMP-HELD (\S+) begin\n.*?^SMP-HELD \1 end\n', one, text, flags=re.M | re.S)


C_START = {39: (3903, 0, 400, 3000), 2: (0, 0, 0, 0)}
C_END = {39: (3903, 0, 400, 3000), 0: (5000, 0, 9000, 90000), 2: (174, 2000, 300, 7000)}
H_START = {'other': (3000, {11: 500})}
H_END = {'other': (3000, {11: 500}), 'file': (5000, {12: 600, 9: 47})}
CALLS_OK = {'start': calls_file(C_START, 501, H_START), 'end': calls_file(C_END, 1148, H_END)}
CS = {'KLOCK-HELD-CALLS', 'KLOCK-HELD-HIST', 'KLOCK-HELD-INNER'}


def calls_text(blocks=None, inner=True, **kw):
    t = with_held(one_text(1), ONE_HELD)
    return with_calls(with_inner(t, **kw) if inner else t, dict(CALLS_OK, **(blocks or {})))


case('one: the per-call table, the histograms and the inner timers whole: green', calls_text(), OD, ONE_OK | CS, set(),
     says=r"^PASS KLOCK-HELD-CALLS smp=1 detail: 2 reads: the calls' takes by class the header's.*\(3 call numbers at `end`\)")
case('nosmp: a kernel with the detail (the switch left on): KLOCK-DETAIL-OFF red',
     with_calls(with_inner(with_held(one_text(4, True, boot_line=nosmp_line), ONE_HELD)), CALLS_OK), NS4,
     HS | KWZ | {'SMP-NOSMP'}, {'KLOCK-DETAIL-OFF'}, dumps=[parked] * 3, why=r'`start`: /proc/pax-calls read')
case('nosmp: no /proc/pax-calls and no detail line: KLOCK-DETAIL-OFF green',
     with_calls(with_held(one_text(4, True, boot_line=nosmp_line), ONE_HELD), {'start': None, 'end': None}), NS4,
     HS | KWZ | {'SMP-NOSMP', 'KLOCK-DETAIL-OFF'}, set(), dumps=[parked] * 3)
case('one: no /proc/pax-calls but a walks line in /proc/pax-held: KLOCK-DETAIL-OFF red',
     with_calls(with_inner(with_held(one_text(1), ONE_HELD)), {'start': None, 'end': None}), O1,
     ONE_OK, {'KLOCK-DETAIL-OFF'}, why=r'`start`: a `walks` line in /proc/pax-held')
case('detail: a file read count off its histogram: INNER red', calls_text(rhist='6:2'), OD,
     ONE_OK | CS - {'KLOCK-HELD-INNER'}, {'KLOCK-HELD-INNER'}, why=r'2 reads binned for 3 counted')
case('detail: the return path split over its end-release cycles: INNER red', calls_text(ret=(50, 1000, 200, 300)), OD,
     ONE_OK | CS - {'KLOCK-HELD-INNER'}, {'KLOCK-HELD-INNER'}, why=r"the return path's 50 splits")
case('detail: no return line: INNER red', calls_text(ret=None), OD,
     ONE_OK | CS - {'KLOCK-HELD-INNER'}, {'KLOCK-HELD-INNER'}, why=r'no `klock-held return` line')
case('one: a kernel before the per-call table (no /proc/pax-calls, no walks): the three red',
     calls_text({'start': None, 'end': None}, inner=False), OD, ONE_OK, CS,
     why=r'`start`: the file is missing \(missing errno 2\)')
case('one: the file calls\' takes not counted (the control): KLOCK-HELD-CALLS red',
     calls_text({'end': calls_file({39: C_END[39]}, 1148, H_END, fix={'file': 5174})}), OD,
     ONE_OK | CS - {'KLOCK-HELD-CALLS'}, {'KLOCK-HELD-CALLS'}, why=r"the calls' takes by class file 0 \(the header's 5174\)")
case('one: a call\'s path and copy over its held cycles: red',
     calls_text({'end': calls_file({**C_END, 2: (174, 6000, 1500, 7000)}, 1148, H_END)}), OD,
     ONE_OK | CS - {'KLOCK-HELD-CALLS'}, {'KLOCK-HELD-CALLS'}, why=r'call 2 path 6000 \+ copy 1500 over its cycles 7000')
case('one: the page ran out of call lines: CALLS and HIST red',
     calls_text({'end': calls_file(C_END, 1148, H_END, more='calls-more 4\n')}), OD, ONE_OK | {'KLOCK-HELD-INNER'},
     CS - {'KLOCK-HELD-INNER'}, why=r'`end`: the page ran out \(calls-more 4\)')
case('one: fewer holds binned than timed takes less one a processor: HIST red',
     calls_text({'end': calls_file(C_END, 1148, {'file': (5000, {12: 600})})}), OD,
     ONE_OK | CS - {'KLOCK-HELD-HIST'}, {'KLOCK-HELD-HIST'}, why=r'`end`: 600 holds binned for 1148 timed takes')
case('one: every hold binned 8 (the control): HIST red',
     calls_text({'end': calls_file(C_END, 1148, {'other': (3000, {8: 500}), 'file': (5000, {8: 647})})}), OD,
     ONE_OK | CS - {'KLOCK-HELD-HIST'}, {'KLOCK-HELD-HIST'}, why=r"`end`: file's longest hold 5000 above its highest bucket 8")
case('one: a longest hold in the open top bucket: green',
     calls_text({'end': calls_file(C_END, 1148, {'other': (3000, {11: 500}), 'file': (2 ** 45, {39: 647})})}), OD,
     ONE_OK | CS, set())
case('one: no walks line in a held read: INNER red', calls_text(tags=('start',)), OD, ONE_OK | CS - {'KLOCK-HELD-INNER'},
     {'KLOCK-HELD-INNER'}, why=r'`end`: no `klock-held walks` line')
case('one: the walk timer never closed (the control: path over the held cycles): INNER red', calls_text(path=10 ** 12),
     OD, ONE_OK | CS - {'KLOCK-HELD-INNER'}, {'KLOCK-HELD-INNER'},
     why=r'`start`: path 1000000000000 \+ copy 500 over the held cycles 4003000')
case('one: no walk, copy or segment timed by the last read, one take in 8 timed: green (a sample may miss them)',
     calls_text(n=0, path=0, copy=0, ret=(0, 0, 0, 0)), OD, ONE_OK | CS, set())
ONE_HELD1 = [hblock('start', held_file(sample([4003], 1), {'other': 4003}, every=1)),
             hblock('end', held_file(sample([9177], 1), {'other': 4003, 'file': 5174}, every=1))]


def calls_text1(**kw):
    return with_calls(with_inner(with_held(one_text(1), ONE_HELD1), **kw), CALLS_OK)


case('every take timed: walks, copies and segments above 0 at the last read: green', calls_text1(), OD, ONE_OK | CS,
     set())
case('every take timed: no segment at the last read: INNER red', calls_text1(n=0, ret=(0, 0, 0, 0)), OD,
     ONE_OK | CS - {'KLOCK-HELD-INNER'}, {'KLOCK-HELD-INNER'}, why=r'`end` \(the last read\): segments 0')
case('every take timed: no path walk timed by the last read: INNER red', calls_text1(path=0), OD,
     ONE_OK | CS - {'KLOCK-HELD-INNER'}, {'KLOCK-HELD-INNER'}, why=r'`end` \(the last read\): path 0')
case('one: more segments than timed takes: INNER red', calls_text(n=600), OD, ONE_OK | CS - {'KLOCK-HELD-INNER'},
     {'KLOCK-HELD-INNER'}, why=r'`start`: 600 segments for 501 timed takes')


def fxc_text(futex_takes=63):
    t = with_inner(fx_text())
    c0 = {**C_START, 202: (40, 0, 0, 900)}
    c1 = {**C_START, 202: (40 + futex_takes, 0, 0, 900 + 20 * futex_takes)}
    return with_calls(t, dict(CALLS_OK, **{'futex-0': calls_file(c0, 520, {'other': (3000, {11: 520})}, fix={'other': 4003}),
                                           'futex-1': calls_file(c1, 540, {'other': (3000, {11: 540})},
                                                                 fix={'other': 4003})}))


case('one: call 202 took the lock 63 times over the futex window: green', fxc_text(), OD, ONE_OK | CS | FXR, set())
case('one: the empty wakes back on the lock: CALLS red', fxc_text(163), OD, ONE_OK | FXR | CS - {'KLOCK-HELD-CALLS'},
     {'KLOCK-HELD-CALLS'}, why=r'call 202 took the lock 163 times over the futex window and 100 wakes woke no one \(want 63 and 100\)')
case('one: 62 futex takes over the window: CALLS red', fxc_text(62), OD, ONE_OK | FXR | CS - {'KLOCK-HELD-CALLS'},
     {'KLOCK-HELD-CALLS'}, why=r'call 202 took the lock 62 times over the futex window')


def hl_snaps(n, **kw):
    # ledger_snaps' reads with vec:32's entries counted (10,000 a processor over the window), so the keys' takes sum to
    # the processors' fresh acquisitions over it: sys:1 25,000, trap:14 15,000, vec:32 10,000 a processor
    s0, s1 = ledger_snaps(n, **kw)
    s1 = re.sub(r'^(key vec:32 hold \d+ \d+ spin) 0 0', rf'\1 0 {10000 * n}', s1, flags=re.M)
    return [s0, s1]


def hl_reads(n, every=1, takes=lambda i, r: 1000 + r * 50000, cyc=None, classes=None, inner=None, retake=0):
    # the counter beside each ledger read: each processor's takes its fresh acquisitions (every one timed), its held
    # cycles the ledger's hold plus 600 a take (the claim to the release store), the classes by key; `retake` of the
    # window's memory takes counted as retakes (and the ledger's sys:9 has them)
    w = int(3.0 * HZ)
    out = []
    for r in (0, 1):
        cpus = []
        for i in range(n):
            k = takes(i, r)
            hold = int(r * 0.15 * w)
            c = cyc(i, r, hold, k) if cyc else hold + 600 * k
            cpus.append((k, -(-k // every), c, inner(i, r) if inner else (0, 0, 0, 0)))
        cl = (classes(r) if classes else
              {'other': 1000 * n, 'file': r * 25000 * n, 'fault': r * 15000 * n, 'tick': r * 10000 * n - r * retake,
               'retake': r * retake})
        out.append(held_file(cpus, cl, every=every))
    return out


def hl_text(n, held=None, snaps=None, pairs=(30000, 30000)):
    # each ledger read's held read after it, and the probe's `SMP-LEDGER pair R cycles P` (the TSC over the two reads,
    # made before either is printed: 30,000 cycles, 10 us, unless given; None leaves the line out)
    snaps = snaps or hl_snaps(n)
    held = hl_reads(n) if held is None else held
    t = ledger_text(n, snaps=snaps)
    for r in (0, 1):
        t = t.replace(f'SMP-LEDGER read {r} end\n', f'SMP-LEDGER read {r} end\n' + hblock(f'ledger-{r}', held[r]) +
                      ('' if pairs[r] is None else f'SMP-LEDGER pair {r} cycles {pairs[r]}\n'), 1)
    return t


HL = {'KLOCK-HELD-LEDGER'}
case('ledger at 4: the held counter meets the ledger hold for hold: green', hl_text(4), LG4, LEDGER3 | HL | HS, set(),
     says=r"^PASS KLOCK-HELD-LEDGER smp=4 ledger: 200000 takes over 4 processors, held 5520000000 cycles against the "
          r"ledger's 5400000000 \(\+2\.2%\); classes file 100000, fault 60000, tick 40000; the ledger's excess 0 against "
          r"0 retakes")
case('ledger at 2: green', hl_text(2), LG2, LEDGER3 | HL | HS, set())
case('ledger: retakes the ledger keys by their call, the excess the counter\'s retakes: green',
     hl_text(4, held=hl_reads(4, retake=4000)),
     LG4, LEDGER3 | HL | HS, set(), says=r'classes file 100000, fault 60000, tick 36000, retake 4000; the ledger.s excess '
     r'4000 against 4000 retakes')
case('ledger: no held read beside the ledger\'s (the file missing): red', hl_text(4, held=[None, None]), LG4,
     LEDGER3, HL | HS, why=r'^FAIL KLOCK-HELD-LEDGER smp=4 ledger: the held reads beside the ledger.s: ledger-0 the file '
     r'is missing')
case('ledger: every 8, not every take timed: red', hl_text(4, held=hl_reads(4, every=8)), LG4, LEDGER3 | HS, HL,
     why=r'`every 8`: the ledger kind.s `pax.heldevery=1` did not reach kernel/klock')
case('ledger: a processor\'s takes 100 off the ledger\'s: red by (a)',
     hl_text(4, held=hl_reads(4, takes=lambda i, r: 1000 + r * 50000 + (100 if (i, r) == (2, 1) else 0),
                             classes=lambda r: {'other': 4000 + 100 * r, 'file': r * 100000, 'fault': r * 60000,
                                                'tick': r * 40000})),
     LG4, LEDGER3 | HS, HL, why=r'\(a\) cpu 2: 50100 takes counted, the ledger 50000')
case('ledger: no held cycles added (the not-closed control): red by (b)',
     hl_text(4, held=hl_reads(4, cyc=lambda i, r, h, k: 0)), LG4, LEDGER3 | HS, HL,
     why=r'\(b\) cpu 0: 0 cycles held, the ledger 1350000000')
case('ledger: the held cycles a wait long (the spin counted too): red by (b)',
     hl_text(4, held=hl_reads(4, cyc=lambda i, r, h, k: h + 600 * k + r * int(0.33 * 3.0 * HZ))), LG4, LEDGER3 | HS, HL,
     why=r'\(b\) cpu 0: 4350000000 cycles held, the ledger 1350000000 \(50000 takes\)')
# The hosted runners' TCG boots (pax#1001's first hosted run): 22,600 to 30,400 cycles a take between the ledger's close and
# the release store at 4 processors, against 1,200 under KVM. The per-take allowance is a timed bound (printed, not gated,
# where the run is not timed); the lock's exclusion (no two processors hold it at once, so the counter's holds fit the
# window) is gated everywhere.
case('ledger: 30,000 cycles a take over the ledger under KVM: red by (b)',
     hl_text(2, held=hl_reads(2, cyc=lambda i, r, h, k: h + 30000 * k)), LG2, LEDGER3 | HS, HL,
     why=r'\(b\) cpu 0: 2850000000 cycles held, the ledger 1350000000 \(50000 takes\)')
case('ledger: 30,000 cycles a take over the ledger under TCG: printed, green',
     hl_text(2, held=hl_reads(2, cyc=lambda i, r, h, k: h + 30000 * k)), LG2, LEDGER3 | HL | HS, set(), meta=TCG,
     says=r'^PASS KLOCK-HELD-LEDGER smp=2 ledger: .*the counter.s holds 0\.63 of the window; over 20000 cycles a take '
          r'beyond the ledger.s at cpu 0 30000, cpu 1 30000 \(timed bounds printed, not gated: tcg\)')
case('ledger: the held cycles a wait long under TCG: red by (b) exclusion',
     hl_text(4, held=hl_reads(4, cyc=lambda i, r, h, k: h + 600 * k + r * int(0.33 * 3.0 * HZ))), LG4, LEDGER3 | HS, HL,
     meta=TCG, why=r'\(b\) exclusion: the counter.s holds 1\.93 of the 3000 ms window')
case('ledger: every take classed other (the one-class control): red by (c)',
     hl_text(4, held=hl_reads(4, classes=lambda r: {'other': 4000 + r * 200000})), LG4, LEDGER3 | HS, HL,
     why=r'\(c\) other: the counter 200000 takes, the ledger.s keys 0')
case('ledger: a fault classed tick: red by (c)',
     hl_text(4, held=hl_reads(4, classes=lambda r: {'other': 4000, 'file': r * 100000, 'tick': r * 100000})), LG4,
     LEDGER3 | HS, HL, why=r'\(c\) tick: the counter 100000 takes, the ledger.s keys 40000')
case('ledger: a disk wait over the processor\'s held cycles: red by (d)',
     hl_text(4, held=hl_reads(4, inner=lambda i, r: (r * 3 * 10 ** 9 if i == 1 else 0, 0, 0, 0))), LG4, LEDGER3 | HS, HL,
     why=r'\(d\) cpu 1: disk 3000000000 cycles waited holding, over its 1380000000 held')
# (b)'s two windows: the ledger's from read 0 to read 1, the counter's from the held read after each. The probe reads
# each pair before printing either and says the TSC over the pair; the windows then differ by the holds closed inside
# a pair, which fit in it. A probe that printed between them put the ledger's console write in the gap (456,482,770
# cycles, 169 ms, on a nested host): read 0's in the ledger's window alone and read 1's in the counter's alone, which
# cancel on one processor; the probe woke from wait4 on another (cpu 2 here, the reader at read 1), and cpu 0's
# ledger then carried a write its counter did not.
WRITE = 456482770
moved = dict(snaps=hl_snaps(4, reader=(0, 2)),
             held=hl_reads(4, cyc=lambda i, r, h, k: h + 600 * k + r * (-WRITE if i == 0 else WRITE if i == 2 else 0)))
case('ledger: the reads paired, the reader on cpu 0 then cpu 1: green, the pairs and the readers printed', hl_text(4),
     LG4, LEDGER3 | HL | HS, set(),
     says=r'^PASS KLOCK-HELD-LEDGER smp=4 ledger: .*; each held read beside its ledger read within 30000 and 30000 '
          r'cycles, the reader on cpu 0 then cpu 1$')
case('ledger: a console write in the ledger\'s window alone at cpu 0 and in the counter\'s alone at cpu 2, the pair '
     '10 us: red by (b)', hl_text(4, **moved), LG4, LEDGER3 | HS, HL,
     why=r'^FAIL KLOCK-HELD-LEDGER smp=4 ledger: \(b\) cpu 0: 923517230 cycles held, the ledger 1350000000 '
         r'\(50000 takes\)$')
case('ledger: the same write inside a pair that spans it (a probe that printed between its reads and timed it): '
     'green', hl_text(4, pairs=(WRITE + 3000000, WRITE + 3000000), **moved), LG4, LEDGER3 | HL | HS, set(),
     says=r'within 459482770 and 459482770 cycles, the reader on cpu 0 then cpu 2$')
case('ledger: the same write, a pair 1 ms short of it beyond the counter\'s margin and the 2 ms (417,482,770 cycles): '
     'red by (b)', hl_text(4, pairs=(WRITE - 30000000 - 6000000 - 3000000, 30000), **moved), LG4, LEDGER3 | HS, HL,
     why=r'\(b\) cpu 0: 923517230 cycles held, the ledger 1350000000')
case('ledger: no pair line after read 1 (a probe that prints between its reads): red',
     hl_text(4, pairs=(30000, None)), LG4, LEDGER3 | HS, HL,
     why=r'^FAIL KLOCK-HELD-LEDGER smp=4 ledger: no `SMP-LEDGER pair 1 cycles` line')
case('ledger: inner waits inside the held cycles: green',
     hl_text(4, held=hl_reads(4, inner=lambda i, r: (0, r * 10 ** 6, r * 10 ** 7, r * 10 ** 8))), LG4,
     LEDGER3 | HL | HS, set())
case('ledger: a probe from before the counter (no held read at all): not judged', ledger_text(4), LG4, LEDGER3, set())

bad = 0
with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    (td / 'nm.txt').write_text(''.join(f'{v[0]:016x} {v[1]:016x} T {k}\n' for k, v in SYMS.items()))
    (td / 'expected.json').write_text(json.dumps(EXPECTED))
    for name, text, args, meta, dumps, files, passes, fails, why, says, noread in cases:
        s = td / 'serial.log'
        s.write_text(text)
        for suffix in ('.cmd2', '.cmd5', '.cmd8', '.meta', '.times'):
            (td / f'serial.log{suffix}').unlink(missing_ok=True)
        for k, d in zip((2, 5, 8), dumps):
            (td / f'serial.log.cmd{k}').write_text(d)
        if meta:
            (td / 'serial.log.meta').write_text(meta)
        if 'times' in files:
            (td / 'serial.log.times').write_text(files['times'])
        for old in td.glob('cost-*'):  # px166: files beside the serial (SMP-BUILD-COST's boots), each case its own
            old.unlink()
        for k, v in files.get('extra', {}).items():
            (td / k).write_text(v)
        if 'list' in files.get('extra', {}):
            s.write_text(files['extra']['list'])
        argv = [x if x != 'expected.json' else str(td / 'expected.json') for x in args]
        nm = td / 'nm.txt'
        if 'syms' in files:  # the ELF's symbols and these besides (a shipped kernel holding a test mark)
            nm = td / 'nm-case.txt'
            nm.write_text((td / 'nm.txt').read_text() + ''.join(f'{0xffffffff80600000:016x} {8:016x} B {k}\n' for k in files['syms']))
        r = subprocess.run([sys.executable, '-I', '-B', str(HERE / 'rows.py'), str(s), *argv, '--symbols', str(nm)],
                           capture_output=True, text=True)
        got_pass = set(re.findall(r'^PASS (\S+)', r.stdout, re.M))
        got_fail = set(re.findall(r'^FAIL (\S+)', r.stdout, re.M))
        got_none = set(re.findall(r'^NO-READING (\S+)', r.stdout, re.M))
        wrong = (passes - got_pass) | (fails - got_fail) | (got_fail - fails) | (passes & got_fail) | (noread ^ got_none) | (noread & got_pass)
        code_ok = r.returncode == (1 if fails else 3 if noread else 0)
        why_ok = why is None or any(re.search(why, x) for x in re.findall(r'^FAIL .*$', r.stdout, re.M))
        says_ok = says is None or re.search(says, r.stdout, re.M) is not None
        if wrong or not code_ok or r.stderr or not why_ok or not says_ok:
            bad += 1
            print(f'FAIL ROWS-SELFTEST {name}: want pass {sorted(passes)} fail {sorted(fails)}'
                  f'{"" if why is None else f" by {why!r}"}{"" if says is None else f", saying {says!r}"}; '
                  f'got pass {sorted(got_pass)} fail {sorted(got_fail)} no-reading {sorted(got_none)} exit {r.returncode}')
            print(r.stdout + r.stderr)
        else:
            print(f'PASS ROWS-SELFTEST {name}: fails {sorted(got_fail) or "none"}')
# pax#735: bench.c writes each OUTPUT line in one call, one write(2). A kernel console line can land between two
# writes of one line (the case above); one write is not split (the kernel lock: the tick that prints the console line
# waits for the system call), and how many writes one printf makes on an unbuffered stdout is the C library's choice.
# identity() formats the whole line, its newline in the same format, into one buffer, and its only output call writes
# that buffer.
src = (HERE / 'bench.c').read_text()
m = re.search(r'static void identity\(const char \*dir\) \{\n(.*?)\n\}\n', src, re.S)
calls = re.findall(r'\b(printf|puts|fputs|fwrite|putchar|putc|fputc|dprintf|write)\s*\(', m[1]) if m else []
fmt = re.search(r'\bsnprintf\((\w+), sizeof \1, "OUTPUT %s %s trailer-sha1=%s\\n"', m[1]) if m else None
whole = fmt is not None and re.search(r'\bwrite\(1, ' + re.escape(fmt[1]) + r', ', m[1]) is not None
if m and calls == ['write'] and whole:
    print('PASS ROWS-SELFTEST bench writes each OUTPUT line in one call: identity() formats the whole line and writes '
          'it in one write')
else:
    bad += 1
    print(f'FAIL ROWS-SELFTEST bench writes each OUTPUT line in one call: identity() '
          f'{"not found" if not m else f"makes {len(calls)} output call(s) {calls}, the whole line in one: {whole}"}')
# The zeroing check's sites: the shipped kernel's inert words name them as the test build's do, number for number (the
# kernel passes the shipped names; the test build counts by its own)
zc = lambda f: sorted(re.findall(r'^pub const (ZS_\w+): u64 = (\d+)$', f.read_text(), re.M))
ztest, zship = zc(HERE / 'testwords.lu'), zc(HERE.parents[1] / 'kernel' / 'testwords' / 'testwords.lu')
if ztest and ztest == zship:
    print(f'PASS ROWS-SELFTEST the zeroing check\'s sites: the shipped words name the test build\'s {len(ztest)}, number for number')
else:
    bad += 1
    print(f'FAIL ROWS-SELFTEST the zeroing check\'s sites: test build {ztest}, shipped {zship}')
print(f'rows-selftest: {len(cases) + 2 - bad} of {len(cases) + 2} cases as expected')
sys.exit(1 if bad else 0)
