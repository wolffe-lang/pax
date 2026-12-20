#!/usr/bin/env python3
"""tests/mpx6-vm.d/rows.py — tests/mpx6-vm's rows: what fork, exec and anonymous memory cost, in frames and minor
faults, on PAX and on this host's Linux, read from user/elf/vmprobe.c's `VM` lines.

  tests/mpx6-vm.d/rows.py IMAGES TIERS LEGS

(tests/mpx6-vm runs it: IMAGES its build directory, TIERS and LEGS space-separated.) It reads
IMAGES/linux-before.txt and IMAGES/linux-after.txt (the probe run here, natively) and, per tier and firmware,
IMAGES/TIER/vm-LEG.serial.log with qemu-halt's status in .rc beside it, or vm-LEG.skip, the reason the front did
not boot that leg (UEFI with no OVMF). Gated rows:

  V1 TAG                every row of the run list printed exactly once by Linux, every field a number, none refused
  V2 TIER LEG           the same on PAX, init ended with status 0, and qemu-halt held the machine halted; a leg with
                        neither a transcript nor a skip did not run, and fails; so does a run with no PAX leg read
  VM-FRAMES-EXACT T L   MemFree in PAX's last `base` row equals the first's: nothing the rows did between them
                        (forks, execs, maps, unmaps, every process ended) kept a frame
  VM-EXEC-FRAMES T L    the free memory each exec'd image holds at its first instruction (`child_drop_kib`) is
                        REST_KIB (96) plus 4 KiB for every page of the image's PT_LOAD segments and every page table
                        they need (a 2 MiB region each), exactly, read from IMAGES/bin's probes: 128, 1,152, 4,232 and
                        16,544 KiB for the probe as first linked (7 pages) and its 1, 4 and 16 MiB images (every page
                        of the image backed at the call, and of the stack only the top page, which holds the initial
                        stack; the rest is charged, and backed at its first touch). It was 1,116 while the whole 1 MiB
                        stack was backed at the call. The probe's own size moves the figures and not the gate; a change
                        to what an exec takes re-cuts REST_KIB, red first

  VM-UNMAP-FLAT T L     one 64 KiB munmap (`unmapcost 64 1000 8 128`: 1,000 rounds of a mapping touched and unmapped,
                        the munmap alone timed, three passes with 8 MiB and with 128 MiB of anonymous memory resident
                        beside the probe, in turn) costs no more with 128 MiB resident than with 8: the ratio of the
                        two medians at most 1.50, gated under KVM (TCG's cycles are the emulator's: printed); Linux's
                        ratio printed beside

The stack rows (an exec's stack charged at the call and backed at first touch; the reach is the 256 pages, 1 MiB,
below the stack's top, and an exec backs the top page, which holds the probe's whole initial stack):

  STACK-DEEP T L        a child recursing in page-long frames is killed by SIGSEGV with no core bit, its deepest frame
                        in the reach's lowest page; a second, with a SIGSEGV handler on an alternate stack, ends there
                        too, the handler sees SEGV_MAPERR, and its stack's touches took exactly 1,020 KiB (255 pages)
  STACK-FAR T L         a first stack touch 1,008 KiB below the top answers and takes exactly 4 KiB; one 1,040 KiB
                        below (past the reach and its guard page) is killed by SIGSEGV
  STACK-FORK T L        a fork's child is the parent's present stack pages and no more (two depths of the parent's
                        stack: the copies differ by 4 KiB a page), is promised the parent's untouched pages (4 KiB
                        each), spends that promise at its own touches, and gives it back when reaped;
                        CLONE_CHILD_SETTID writes the tid into a stack page neither had touched
  STACK-VFORK T L       a vfork-style child's 16 levels on its parent's stack leave its bytes in every page it added,
                        and those pages took 4 KiB each of MemFree and of the promise; a second vfork-style child's
                        munmap of its parent's lowest stack page (never touched) succeeds, as on Linux, and gives that
                        page's promise back once: 4 KiB of the promise, nothing of MemFree (Linux's answer printed)
  STACK-REMAP T L       a fresh image's three mremaps of its own stack range, none allowed to move it (the reach's
                        lowest page grown in place, its lowest two pages shrunk to one, the deepest page its frames
                        touched grown in place) each answer -ENOMEM, the kernel's log names each ("refused: mremap of
                        a stack", three lines), and MemFree and the promise do not move (Linux applies such calls:
                        its answers printed, never compared)
  VM-ZERO-START T L     the probe the run list starts reads every byte of its stack below its frame, to the reach's
                        bottom, and of a bss buffer it has not written, as 0
  and beside Linux (the same answers: the signal, si_code, the far touch's two outcomes, the tid, the vfork child's
  bytes, the zeros; Linux's MemFree and promise, its vfork cut's and its stack mremaps' answers are printed, never
  compared)

The commit boot (TIER/vm-commit-LEG.serial.log, or vm-commit-LEG.skip; a 256 MiB guest of its own, PAX only: filling
this host's memory is not a row), its run list COMMIT_ROWS:

  V2 TIER LEG commit    every row once, init ended with status 0, halted
  STACK-COMMIT T L      with memory filled to under 1 MiB available, an exec is refused at the call (-ENOMEM, its
                        caller alive, MemFree and MemAvailable as before); with memory filled until a map is refused,
                        the refusal comes at the floor (MemAvailable a few frames) with the promises still free (at
                        least 1,020 KiB of MemFree beyond MemAvailable: the waiting child's stack), and one more map is
                        refused; then the child touches its whole stack and exits 0; the boot's two base rows equal in
                        MemFree and in MemAvailable. A row cut short is named: the last step the probe said it had
                        begun (`vmprobe: commit step N`, said only where memory is free), its watchdog's line when that
                        ended the row (it bounds the row at 300 s from inside the guest), the kernel's PANIC line, and
                        qemu-halt's reason when the boot did not halt within the front's 600 s

Printed (`~` lines, held to no bound here: the record of where PAX stands against Linux, each one gated by the PR
that changes it, as the VM contract's PR plan says):

  ~VM-FORK-FRAMES   the frames (KiB of MemFree) a fork's child holds at its first instruction, by the parent's
                    touched size
  ~VM-EXEC-FRAMES   the same figures beside Linux's, with the image's resident size
  ~VM-EXEC-FAULTS   an exec'd image touching 0 and 64 KiB of its stack below its frame, a page at a time: the
                    MemFree it took, its minor faults and the touch's cycles (what a first touch of a stack page costs
                    where the stack is backed at that touch, and what it costs where it was backed at exec)
  ~VM-TOUCH         an anonymous 64 MiB mapping: MemFree at the call and at a touch of every page, and minor faults
  ~VM-CHURN         MemFree held after 3,000 rounds of a 64 KiB map, touch, unmap (page tables kept)
  ~VM-STACKS        the same after 400 rounds of a task stack (MAP_NORESERVE, a guard, one page touched)
  ~VM-CYCLES        rdtsc cycles of each fork, exec and map row: a shape under TCG, a timing only under KVM
  ~VM-PROMISED      MemFree less MemAvailable (the frames promised to stacks not yet touched) at an exec'd image's
                    first instruction, and in STACK-DEEP's handler
  ~STACK-FAULT-COST the cycles STACK-DEEP's handler child took to touch its whole stack (faults on PAX's charged
                    stack, a page each)
  ~VM-WAIT-COST     what reckoning a relative timeout adds to a call: the median cycles of a FUTEX_WAIT answered
                    -EAGAIN with a 1 ms timeout less one with none, and whether CPUID says the TSC is invariant

Exit 0 when every gated row held, 1 otherwise.
"""
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

# The run list (tests/mpx6-vm writes it into /etc/pax-run, and runs it here for Linux): each row's key and the
# fields its line must carry. `base` comes first and last.
ROWS = [
    ('base', 'base', ['memfree_kib', 'memavail_kib', 'rss_kib', 'minflt']),
    ('zero', 'zero', ['stack_kib', 'stack_nonzero', 'bss_kib', 'bss_nonzero']),
    ('touch 64', 'touch eager', ['mib', 'map_drop_kib', 'touch_drop_kib', 'unmap_back_kib', 'map_minflt',
                                 'touch_minflt', 'map_cycles', 'touch_cycles']),
    ('touch 64 nores', 'touch nores', ['mib', 'map_drop_kib', 'touch_drop_kib', 'unmap_back_kib', 'map_minflt',
                                       'touch_minflt', 'map_cycles', 'touch_cycles']),
] + [(f'fork {m} {n}', f'fork {m}', ['mib', 'n', 'child_drop_kib', 'child_minflt', 'child_rss_kib', 'cycles_min',
                                      'cycles_mean']) for m, n in ((0, 5), (16, 5), (64, 3), (256, 2))] + [
    (f'exec {img} {n}', f'exec {img}', ['n', 'child_drop_kib', 'child_rss_kib', 'child_promised_kib', 'cycles_min',
                                         'cycles_mean'])
    for img, n in (('vmprobe', 5), ('vp1', 3), ('vp4', 3), ('vp16', 2))] + [
    (f'faults vmprobe {k} 3', f'faults {k}', ['kib', 'n', 'stack_drop_kib', 'stack_minflt', 'touch_cycles'])
    for k in (0, 64)] + [
    ('churn 64 3000', 'churn', ['kib', 'n', 'refused', 'errno', 'memfree_drift_kib', 'rss_kib']),
    ('stacks 8192 400', 'stacks', ['kib', 'n', 'refused', 'errno', 'eager', 'memfree_drift_kib', 'rss_kib']),
    ('deepstack vmprobe', 'deepstack', ['dig_status', 'dig_levels', 'dig_pages', 'alt_status', 'si_code', 'touch_kib',
                                        'promised_kib', 'touch_cycles', 'alt_pages']),
    ('farstack vmprobe', 'farstack', ['near_status', 'near_drop_kib', 'far_status']),
    ('forkstack vmprobe', 'forkstack', ['settid_ok', 'pages0', 'pages1', 'd0_kib', 'd1_kib', 'qrise_kib', 'added',
                                        'c_mdrop_kib', 'c_qdrop_kib', 'qback_kib', 'c_wait', 'p_wait',
                                        'outer_qback_kib']),
    ('vforkstack vmprobe', 'vforkstack', ['added', 'mdrop_kib', 'qdrop_kib', 'marks_ok', 'c_wait', 'p_wait', 'cut',
                                          'cut_mdrop_kib', 'cut_qback_kib']),
    ('remapstack vmprobe', 'remapstack', ['low_grow', 'low_shrink', 'touched_grow', 'mdrop_kib', 'qdrop_kib', 'p_wait']),
    ('unmapcost 64 1000 8 128', 'unmapcost', ['kib', 'n', 'r1_mib', 'r2_mib', 'refused', 'errno', 'r1_cycles',
                                            'r2_cycles', 'ratio_x100']),
    ('waitcost 20000', 'waitcost', ['n', 'invariant', 'refused', 'timed_cycles', 'untimed_cycles', 'delta_cycles']),
    ('base', 'base', ['memfree_kib', 'memavail_kib', 'rss_kib', 'minflt']),
]
# The commit boot's run list (tests/mpx6-vm writes it into the commit image's /etc/pax-run).
COMMIT_ROWS = [
    ('base', 'base', ['memfree_kib', 'memavail_kib', 'rss_kib', 'minflt']),
    ('commit vmprobe', 'commit', ['exec_avail_kib', 'exec_errno', 'exec_wait', 'exec_dfree_kib', 'exec_davail_kib',
                                  'await_exec', 'refusal_errno', 'holes', 'refusal_free_kib', 'refusal_avail_kib',
                                  'again_errno', 'await_wait']),
    ('base', 'base', ['memfree_kib', 'memavail_kib', 'rss_kib', 'minflt']),
]
# What each exec'd image's start takes on PAX, in KiB of MemFree (the `exec` rows' child_drop_kib), beyond the image
# itself. Read on all four legs by this suite's first records, under TCG and KVM alike, while an exec backed its whole
# 1 MiB stack: 1,148, 2,172, 5,252 and 17,564 KiB for images of 7, 263, 1,031 and 4,103 pages in 1, 1, 3 and 9 page
# tables, 1,116 KiB each. With the stack charged at the call and only its top page backed, 1,020 KiB less: 96.
# VM-EXEC-FRAMES holds it exactly, the image's part read from the image (image_cost).
REST_KIB = 96
IMAGES = ('vmprobe', 'vp1', 'vp4', 'vp16')


def image_cost(path):
    """(pages, page tables) an ELF image's PT_LOAD segments take at exec: kernel/elf backs every page each segment
    spans, and each 2 MiB region they touch needs a page table. None when the file is not a 64-bit little-endian
    ELF."""
    try:
        b = Path(path).read_bytes()
    except OSError:
        return None
    if len(b) < 64 or b[:4] != b'\x7fELF' or b[4] != 2 or b[5] != 1:
        return None
    phoff = int.from_bytes(b[32:40], 'little')
    phent = int.from_bytes(b[54:56], 'little')
    phnum = int.from_bytes(b[56:58], 'little')
    pages = set()
    for i in range(phnum):
        o = phoff + i * phent
        if o + 56 > len(b):
            return None
        if int.from_bytes(b[o:o + 4], 'little') != 1:
            continue
        va = int.from_bytes(b[o + 16:o + 24], 'little')
        sz = int.from_bytes(b[o + 40:o + 48], 'little')
        pages.update(range(va // 4096, (va + sz + 4095) // 4096))
    return len(pages), len({p // 512 for p in pages})


def exec_kib(costs):
    """Each image's wanted child_drop_kib, from its (pages, page tables); an image not read is absent."""
    return {img: REST_KIB + 4 * (p + t) for img, (p, t) in costs.items()}
LINE = re.compile(r'^VM (\S+)((?: \S+=\S+)*)\s*$')
INIT_ENDED = re.compile(r'^PAX: init .* ended with status 0', re.M)


def key_of(row, f):
    if row == 'touch':
        return f'touch {f.get("kind", "?")}'
    if row == 'fork':
        return f'fork {f.get("mib", "?")}'
    if row == 'exec':
        return f'exec {f.get("image", "?")}'
    if row == 'faults':
        return f'faults {f.get("kib", "?")}'
    return row


def parse(text):
    """Every `VM` line, in order: (key, {field: value}); a value is an int where it reads as one."""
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


def complete(parsed, rows=None):
    """Problems with a run's rows against ROWS (or another run list): missing, repeated, refused, a field missing
    or not a number."""
    rows = ROWS if rows is None else rows
    problems = []
    want = [k for _a, k, _f in rows]
    got = [k for k, _f in parsed]
    for k in sorted(set(want)):
        if got.count(k) != want.count(k):
            problems.append(f'{k}: {got.count(k)} line(s), {want.count(k)} wanted')
    fields = {k: fl for _a, k, fl in rows}
    for k, f in parsed:
        if k not in fields:
            problems.append(f'an unknown row {k}')
            continue
        if f.get('refused', 0) not in (0,) or 'fork_errno' in f or 'status' in f:
            problems.append(f'{k} refused: {f}')
        for name in fields[k]:
            if name not in f:
                problems.append(f'{k}: no {name}')
            elif not isinstance(f[name], int):
                problems.append(f'{k}: {name}={f[name]} is not a number')
    return problems


def check_linux(text, tag):
    p = complete(parse(text))
    if p:
        return [('FAIL', 'V1', f'linux {tag}: ' + '; '.join(p[:6]))]
    return [('PASS', 'V1', f'linux {tag}: every row once, every field a number')]


def check_pax(text, rc, tag, costs):
    """The gated rows of one PAX leg's transcript, `rc` qemu-halt's status ('0' when HALTED), `costs` each image's
    (pages, page tables) as image_cost read them."""
    parsed = parse(text)
    out = []
    p = complete(parsed)
    ended = INIT_ENDED.search(text.replace('\r', '')) is not None
    if p or not ended or rc != '0':
        why = '; '.join(p[:6]) or ''
        out.append(('FAIL', 'V2', f'{tag}: {why} init ended 0: {ended}, qemu-halt {rc}'))
    else:
        out.append(('PASS', 'V2', f'{tag}: every row once, init ended with status 0, halted'))
    bases = [f['memfree_kib'] for k, f in parsed if k == 'base' and isinstance(f.get('memfree_kib'), int)]
    if len(bases) == 2 and bases[0] == bases[1]:
        out.append(('PASS', 'VM-FRAMES-EXACT', f'{tag}: MemFree {bases[0]} KiB before the rows and after them'))
    elif len(bases) == 2:
        out.append(('FAIL', 'VM-FRAMES-EXACT', f'{tag}: MemFree {bases[0]} KiB before the rows, {bases[1]} after '
                                                f'({bases[0] - bases[1]} KiB kept)'))
    else:
        out.append(('FAIL', 'VM-FRAMES-EXACT', f'{tag}: {len(bases)} base row(s), 2 wanted'))
    got = {k: f.get('child_drop_kib') for k, f in parsed if k.startswith('exec ')}
    want = exec_kib(costs)
    wrong = [f'{img}: its image was not read' for img in IMAGES if img not in want]
    wrong += [f'{img} {got.get("exec " + img, "absent")} KiB, {kib} wanted ({REST_KIB} + 4 x {costs[img][0]} pages '
              f'+ 4 x {costs[img][1]} tables)' for img, kib in want.items() if got.get(f'exec {img}') != kib]
    if wrong:
        out.append(('FAIL', 'VM-EXEC-FRAMES', f'{tag}: ' + '; '.join(wrong)))
    else:
        out.append(('PASS', 'VM-EXEC-FRAMES', f'{tag}: ' + ', '.join(f'{img} {want[img]}' for img in IMAGES)
                    + f' KiB at each image\'s start ({REST_KIB} KiB beyond its pages and tables)'))
    return out + check_stack(parsed, tag, text)


# VM-UNMAP-FLAT's bound: one 64 KiB munmap with 128 MiB resident against one with 8 MiB, in hundredths. Nothing on
# munmap's path depends on the rest of the space (the range's own pages and tables, its records and reservations,
# the resident count's one word), so the two cost the same within noise; a walk of the whole space at each munmap (the
# peak's count before kernel/paging kept it) adds about 60 page tables' reads at 128 MiB and reads several times the
# 8 MiB cost. 1.50: half again for a shared host's noise, which the three alternating passes and the medians already
# damp.
UNMAP_FLAT_X100 = 150
REACH_PAGES = 256
STACK_ROWS = ('STACK-DEEP', 'STACK-FAR', 'STACK-FORK', 'STACK-VFORK', 'STACK-REMAP', 'VM-ZERO-START')
REMAP_NAMED = re.compile(r'refused: mremap of a stack')


def num(f, k):
    v = (f or {}).get(k)
    return v if isinstance(v, int) else None


def verdicts(out, row, tag, conds, what):
    """One gated row from (holds, why) pairs: PASS with `what`, or FAIL naming every pair that did not hold."""
    bad = [why for ok, why in conds if not ok]
    out.append(('FAIL', row, f'{tag}: ' + '; '.join(bad)) if bad else ('PASS', row, f'{tag}: {what}'))


def check_stack(parsed, tag, text=''):
    """The stack rows' PAX figures (`text`, the leg's transcript: the kernel's refusal lines STACK-REMAP counts)."""
    P = {k: f for k, f in parsed}
    out = []
    d = P.get('deepstack')
    g = lambda k: num(d, k)
    verdicts(out, 'STACK-DEEP', tag, [
        (d is not None, 'no deepstack line'),
        (g('dig_status') == 11, f'the recursing child\'s status {g("dig_status")}, 11 wanted (SIGSEGV, no core bit)'),
        (g('dig_pages') == REACH_PAGES, f'its deepest frame in page {g("dig_pages")} from the top, {REACH_PAGES} wanted'),
        (g('alt_status') == 3 << 8, f'the handler child\'s status {g("alt_status")}, {3 << 8} wanted (exit 3)'),
        (g('si_code') == 1, f'si_code {g("si_code")}, 1 wanted (SEGV_MAPERR)'),
        (g('alt_pages') == REACH_PAGES, f'the handler child ended in page {g("alt_pages")}, {REACH_PAGES} wanted'),
        (g('touch_kib') == 4 * (REACH_PAGES - 1), f'its touches took {g("touch_kib")} KiB, {4 * (REACH_PAGES - 1)} wanted'),
    ], f'killed in the reach\'s lowest page; the handler saw SEGV_MAPERR; the touches took {4 * (REACH_PAGES - 1)} KiB')
    f = P.get('farstack')
    g = lambda k: num(f, k)
    verdicts(out, 'STACK-FAR', tag, [
        (f is not None, 'no farstack line'),
        (g('near_status') == 0, f'the touch 1,008 KiB below the top: status {g("near_status")}, 0 wanted'),
        (g('near_drop_kib') == 4, f'the touch 1,008 KiB below took {g("near_drop_kib")} KiB, 4 wanted'),
        (g('far_status') == 11, f'the touch 1,040 KiB below: status {g("far_status")}, 11 wanted (SIGSEGV)'),
    ], 'a touch 1,008 KiB below the top took 4 KiB; one 1,040 KiB below was killed by SIGSEGV')
    k = P.get('forkstack')
    g = lambda x: num(k, x)
    p0, p1, added = g('pages0'), g('pages1'), g('added')
    ok = None not in (p0, p1, added)
    verdicts(out, 'STACK-FORK', tag, [
        (k is not None, 'no forkstack line'),
        (g('settid_ok') == 1, f'settid_ok {g("settid_ok")}: the tid not in the child\'s untouched page'),
        (g('c_wait') == 0 and g('p_wait') == 0, f'a child ended with status {g("c_wait")}, {g("p_wait")}'),
        (ok and p1 > p0 >= 1, f'the parent\'s present stack pages {p0} then {p1}'),
        (ok and g('d1_kib') is not None and g('d0_kib') is not None and g('d1_kib') - g('d0_kib') == 4 * (p1 - p0),
         f'the copies took {g("d0_kib")} and {g("d1_kib")} KiB, {4 * (p1 - p0) if ok else "?"} KiB apart wanted'),
        (ok and g('qrise_kib') == 4 * (REACH_PAGES - p1),
         f'the child was promised {g("qrise_kib")} KiB, {4 * (REACH_PAGES - p1) if ok else "?"} wanted'),
        (ok and added >= 1 and g('c_mdrop_kib') == 4 * added and g('c_qdrop_kib') == 4 * added,
         f'the child\'s {added} pages took {g("c_mdrop_kib")} KiB of MemFree and {g("c_qdrop_kib")} of the promise'),
        (g('qback_kib') == 0, f'the promise {g("qback_kib")} KiB above the parent\'s after the child\'s reap'),
        (g('outer_qback_kib') == 0, f'the promise {g("outer_qback_kib")} KiB above the row\'s after the parent\'s reap'),
    ], f'the fork copied the present pages only ({p0} and {p1}), promised the rest, every promise given back')
    v = P.get('vforkstack')
    g = lambda x: num(v, x)
    added = g('added')
    verdicts(out, 'STACK-VFORK', tag, [
        (v is not None, 'no vforkstack line'),
        (g('c_wait') == 0 and g('p_wait') == 0, f'a child ended with status {g("c_wait")}, {g("p_wait")}'),
        (g('marks_ok') == 1, 'a page the child added without its bytes'),
        (added is not None and added >= 1, f'the child added {added} pages'),
        (added is not None and g('mdrop_kib') == 4 * added and g('qdrop_kib') == 4 * added,
         f'its {added} pages took {g("mdrop_kib")} KiB of MemFree and {g("qdrop_kib")} of the promise'),
        (g('cut') == 0, f'a vfork child\'s munmap of its parent\'s lowest stack page answered {g("cut")}, 0 wanted'),
        (g('cut_mdrop_kib') == 0 and g('cut_qback_kib') == 4,
         f'the cut took {g("cut_mdrop_kib")} KiB of MemFree and gave {g("cut_qback_kib")} of the promise back, 0 and 4 '
         f'wanted (the page\'s promise once)'),
    ], f'the child\'s {added} pages hold its bytes; 4 KiB each of MemFree and of the promise; a second child\'s cut of '
       f'the lowest page applied, its promise given back once')
    m = P.get('remapstack')
    g = lambda x: num(m, x)
    named = len(REMAP_NAMED.findall(text))
    verdicts(out, 'STACK-REMAP', tag, [
        (m is not None, 'no remapstack line'),
        (g('p_wait') == 0, f'the row\'s image ended with status {g("p_wait")}'),
        (g('low_grow') == -12 and g('low_shrink') == -12 and g('touched_grow') == -12,
         f'the stack\'s mremaps answered {g("low_grow")}, {g("low_shrink")} and {g("touched_grow")}, -12 each wanted'),
        (named == 3, f'the kernel named {named} of them "mremap of a stack", 3 wanted'),
        (g('mdrop_kib') == 0 and g('qdrop_kib') == 0,
         f'MemFree moved {g("mdrop_kib")} KiB and the promise {g("qdrop_kib")} across them, 0 and 0 wanted'),
    ], 'three mremaps of the stack (an untouched page grown, two shrunk to one, a touched page grown) refused by name, '
       'nothing moved')
    z = P.get('zero')
    g = lambda x: num(z, x)
    verdicts(out, 'VM-ZERO-START', tag, [
        (z is not None, 'no zero line'),
        (g('stack_nonzero') == 0, f'{g("stack_nonzero")} stack words not zero'),
        (g('stack_kib') is not None and g('stack_kib') >= 4 * REACH_PAGES - 24,
         f'the stack read for {g("stack_kib")} KiB, the reach wanted'),
        (g('bss_nonzero') == 0 and g('bss_kib') == 8, f'bss {g("bss_kib")} KiB read, {g("bss_nonzero")} bytes not zero'),
    ], f'{g("stack_kib")} KiB of stack and {g("bss_kib")} KiB of bss read as zero')
    return out


COMMIT_STEP = re.compile(r'^vmprobe: commit step (\d+)', re.M)
WATCHDOG = 'vmprobe: commit: the watchdog ended the row'


def check_commit(text, rc, tag, why=None):
    """The commit boot's transcript: V2 for its run list, and STACK-COMMIT. `why` is qemu-halt's reason when the boot
    did not halt (its NOT HALTED line), named in both rows' FAIL lines."""
    text = text.replace('\r', '')
    parsed = parse(text)
    out = []
    p = complete(parsed, COMMIT_ROWS)
    ended = INIT_ENDED.search(text) is not None
    boot = f'; {why}' if why and rc != '0' else ''
    if p or not ended or rc != '0':
        out.append(('FAIL', 'V2', f'{tag} commit: ' + '; '.join(p[:6] + [f'init ended 0: {ended}, qemu-halt {rc}'])
                    + boot))
    else:
        out.append(('PASS', 'V2', f'{tag} commit: every row once, init ended with status 0, halted'))
    c = next((f for k, f in parsed if k == 'commit'), None)
    steps = COMMIT_STEP.findall(text)
    panic = re.search(r'^PANIC .*$', text, re.M)
    cut = (f'no commit line: the probe\'s last step {steps[-1]}' if steps else 'no commit line: no step said (the probe '
           'ended before its first)') + (', ended by its watchdog' if WATCHDOG in text else '') \
        + (f'; the kernel: {panic.group(0).strip()}' if panic else '') + boot
    g = lambda x: num(c, x)
    bases = [f for k, f in parsed if k == 'base']
    b = lambda i, x: num(bases[i], x) if len(bases) == 2 else None
    free, avail = g('refusal_free_kib'), g('refusal_avail_kib')
    held = None if None in (free, avail) else free - avail
    back = len(bases) == 2 and b(0, 'memfree_kib') == b(1, 'memfree_kib') and b(0, 'memavail_kib') == b(1, 'memavail_kib')
    bmsg = (f'the base rows: MemFree {b(0, "memfree_kib")} then {b(1, "memfree_kib")}, MemAvailable '
            f'{b(0, "memavail_kib")} then {b(1, "memavail_kib")}' if len(bases) == 2
            else f'{len(bases)} base rows, 2 wanted')
    if c is None:  # cut short: where, and nothing the absent line would have said
        verdicts(out, 'STACK-COMMIT', tag, [(False, cut)] + ([] if len(bases) == 2 else [(False, bmsg)]), '')
        return out
    verdicts(out, 'STACK-COMMIT', tag, [
        (g('exec_avail_kib') is not None and 0 <= g('exec_avail_kib') < 1024,
         f'the exec asked with {g("exec_avail_kib")} KiB available, under 1,024 wanted'),
        (g('exec_errno') == -12, f'the exec answered {g("exec_errno")}, -12 wanted at the call (1: it went through)'),
        (g('exec_wait') == 0, f'the exec\'s caller ended with status {g("exec_wait")}, 0 wanted'),
        (g('exec_dfree_kib') == 0 and g('exec_davail_kib') == 0,
         f'the refused exec moved MemFree {g("exec_dfree_kib")} KiB and MemAvailable {g("exec_davail_kib")} KiB'),
        (g('await_exec') == 1, f'the waiting child\'s exec answered {g("await_exec")}, 1 wanted (it went through)'),
        (g('refusal_errno') == -12, f'the filling maps ended with {g("refusal_errno")}, -12 wanted'),
        (g('again_errno') == -12, f'one more map after the read answered {g("again_errno")}, -12 wanted'),
        (avail is not None and 0 <= avail <= 16, f'MemAvailable at the refusal {avail} KiB, the floor wanted'),
        (held is not None and held >= 1020,
         f'MemFree at the refusal {free} KiB, {avail} available: {held} KiB held for promises, at least 1,020 wanted'),
        (g('await_wait') == 0, f'the waiting child ended with status {g("await_wait")}, 0 wanted (every touch kept)'),
        (back, bmsg),
    ], f'the exec refused at the call; the refusal at the floor with {held} KiB promised; the child\'s every touch '
       f'kept; MemFree and MemAvailable back')
    return out


def check_unmap(pax, linux, tag, accel):
    """VM-UNMAP-FLAT: PAX's 64 KiB munmap no dearer with 128 MiB resident than with 8 MiB (the ratio of the medians at
    most UNMAP_FLAT_X100 hundredths), gated under KVM alone (under TCG every cycle is the emulator's: printed); Linux's
    ratio printed beside."""
    f = next((x for k, x in pax if k == 'unmapcost'), None)
    lf = next((x for k, x in linux if k == 'unmapcost'), None)
    g = lambda k: num(f, k)
    if f is None:
        return [('FAIL', 'VM-UNMAP-FLAT', f'{tag}: no unmapcost line')]
    r = g('ratio_x100')
    lr = num(lf, 'ratio_x100')
    txt = (f'one {g("kib")} KiB munmap took {g("r1_cycles")} cycles with {g("r1_mib")} MiB resident and '
           f'{g("r2_cycles")} with {g("r2_mib")} MiB: {r / 100 if r is not None else "?"} times, '
           f'{UNMAP_FLAT_X100 / 100} at most; Linux {lr / 100 if lr is not None else "-"} times '
           f'({num(lf, "r1_cycles")} and {num(lf, "r2_cycles")} cycles, printed)')
    if accel != 'kvm':
        return [('PASS', 'VM-UNMAP-FLAT', f'{tag}: {txt} ({accel or "no accelerator said"}: printed, not gated; the '
                                          'bound is held under KVM)')]
    if r is None or r < 0 or r > UNMAP_FLAT_X100:
        return [('FAIL', 'VM-UNMAP-FLAT', f'{tag}: {txt}')]
    return [('PASS', 'VM-UNMAP-FLAT', f'{tag}: {txt}')]


def check_versus(pax, linux, tag):
    """The stack rows' answers beside Linux's (its MemFree and promise are not answers: never compared)."""
    out = []
    if not linux:
        return [('FAIL', r, f'{tag}: no Linux run to compare') for r in STACK_ROWS]
    P = {k: f for k, f in pax}
    L = {k: f for k, f in linux}
    p = lambda key, x: num(P.get(key), x)
    l = lambda key, x: num(L.get(key), x)
    sig = lambda v: None if v is None else v & 0x7f
    verdicts(out, 'STACK-DEEP', tag + ' beside Linux', [
        (sig(l('deepstack', 'dig_status')) == 11, f'Linux\'s recursing child: status {l("deepstack", "dig_status")}'),
        (l('deepstack', 'alt_status') == 3 << 8, f'Linux\'s handler child: status {l("deepstack", "alt_status")}'),
        (l('deepstack', 'si_code') == p('deepstack', 'si_code'),
         f'si_code PAX {p("deepstack", "si_code")}, Linux {l("deepstack", "si_code")}'),
    ], f'SIGSEGV and si_code {l("deepstack", "si_code")} on both')
    verdicts(out, 'STACK-FAR', tag + ' beside Linux', [
        (l('farstack', 'near_status') == p('farstack', 'near_status'),
         f'the touch 1,008 KiB below: PAX {p("farstack", "near_status")}, Linux {l("farstack", "near_status")}'),
        (sig(l('farstack', 'far_status')) == sig(p('farstack', 'far_status')),
         f'the touch 1,040 KiB below: PAX {p("farstack", "far_status")}, Linux {l("farstack", "far_status")}'),
    ], 'both touches answered as Linux answers them')
    verdicts(out, 'STACK-FORK', tag + ' beside Linux', [
        (l('forkstack', 'settid_ok') == 1, f'Linux\'s settid_ok {l("forkstack", "settid_ok")}'),
    ], 'the tid written on both')
    verdicts(out, 'STACK-VFORK', tag + ' beside Linux', [
        (l('vforkstack', 'marks_ok') == 1 and (l('vforkstack', 'added') or 0) >= 1,
         f'Linux\'s vfork child: {l("vforkstack", "added")} pages added, marks_ok {l("vforkstack", "marks_ok")}'),
    ], f'the child\'s bytes in its parent\'s pages on both; the cut: PAX {p("vforkstack", "cut")}, '
       f'Linux {l("vforkstack", "cut")} (printed)')
    verdicts(out, 'STACK-REMAP', tag + ' beside Linux', [
        (l('remapstack', 'low_grow') is not None, 'no Linux remapstack line'),
    ], 'the stack\'s mremaps: PAX ' + ', '.join(str(p('remapstack', k)) for k in ('low_grow', 'low_shrink', 'touched_grow'))
       + '; Linux ' + ', '.join(str(l('remapstack', k)) for k in ('low_grow', 'low_shrink', 'touched_grow')) + ' (printed)')
    verdicts(out, 'VM-ZERO-START', tag + ' beside Linux', [
        (l('zero', 'stack_nonzero') == 0 and l('zero', 'bss_nonzero') == 0,
         f'Linux read {l("zero", "stack_nonzero")} stack words and {l("zero", "bss_nonzero")} bss bytes not zero'),
    ], 'zeros on both')
    return out


def tilde_lines(pax, linux, tag):
    """The printed families, PAX's figure beside Linux's (Linux's from its better run)."""
    P = {k: f for k, f in pax}
    L = {k: f for k, f in linux}
    out = []

    def both(row, key, field):
        a, b = P.get(key, {}).get(field, '-'), L.get(key, {}).get(field, '-')
        return f'pax={a} linux={b}'
    for m in (0, 16, 64, 256):
        out.append(f'~VM-FORK-FRAMES {tag} mib={m}: child_drop_kib {both("f", f"fork {m}", "child_drop_kib")}; '
                   f'child_minflt {both("f", f"fork {m}", "child_minflt")}')
    for img in ('vmprobe', 'vp1', 'vp4', 'vp16'):
        out.append(f'~VM-EXEC-FRAMES {tag} image={img}: child_drop_kib {both("e", f"exec {img}", "child_drop_kib")}; '
                   f'child_rss_kib {both("e", f"exec {img}", "child_rss_kib")}')
    for k in (0, 64):
        out.append(f'~VM-EXEC-FAULTS {tag} kib={k}: stack_drop_kib {both("q", f"faults {k}", "stack_drop_kib")}; '
                   f'stack_minflt {both("q", f"faults {k}", "stack_minflt")}; '
                   f'touch_cycles {both("q", f"faults {k}", "touch_cycles")}')
    for kind in ('eager', 'nores'):
        k = f'touch {kind}'
        out.append(f'~VM-TOUCH {tag} {kind}: map_drop_kib {both("t", k, "map_drop_kib")}; touch_drop_kib '
                   f'{both("t", k, "touch_drop_kib")}; touch_minflt {both("t", k, "touch_minflt")}')
    out.append(f'~VM-CHURN {tag}: memfree_drift_kib {both("c", "churn", "memfree_drift_kib")}')
    out.append(f'~VM-STACKS {tag}: memfree_drift_kib {both("s", "stacks", "memfree_drift_kib")}; eager '
               f'{both("s", "stacks", "eager")}')
    for img in ('vmprobe', 'vp1', 'vp4', 'vp16'):
        out.append(f'~VM-PROMISED {tag} image={img}: child_promised_kib {both("p", f"exec {img}", "child_promised_kib")}')
    out.append(f'~VM-PROMISED {tag} deepstack: promised_kib {both("p", "deepstack", "promised_kib")}')
    out.append(f'~STACK-FAULT-COST {tag}: touch_cycles {both("d", "deepstack", "touch_cycles")}; touch_kib '
               f'{both("d", "deepstack", "touch_kib")}')
    out.append(f'~VM-WAIT-COST {tag}: delta_cycles {both("w", "waitcost", "delta_cycles")}; timed_cycles '
               f'{both("w", "waitcost", "timed_cycles")}; untimed_cycles {both("w", "waitcost", "untimed_cycles")}; '
               f'invariant {both("w", "waitcost", "invariant")}')
    cyc = []
    for k in ('fork 0', 'fork 256', 'exec vmprobe', 'exec vp16'):
        cyc.append(f'{k} {both("y", k, "cycles_min")}')
    out.append(f'~VM-CYCLES {tag}: ' + '; '.join(cyc))
    return out


def run(images, tiers, legs):
    """Every row of one run of the front, read from its output tree, in the order main prints them:
    (status, row, message), status PASS, FAIL, SKIP or `~` (a printed family). A leg the front did not boot has
    TIER/vm-LEG.skip (its reason) and is reported SKIP; a leg with neither a transcript nor a skip did not run, and
    fails V2; so does a run in which no PAX leg was read at all."""
    out = []
    linux_best = None
    for tag in ('before', 'after'):
        f = images / f'linux-{tag}.txt'
        text = f.read_text(errors='replace') if f.exists() else ''
        out += check_linux(text, tag)
        if linux_best is None and not complete(parse(text)):
            linux_best = parse(text)
    costs = {}
    for img in IMAGES:
        c = image_cost(images / 'bin' / img)
        if c is not None:
            costs[img] = c
    legs_read = 0
    for tier in tiers:
        for leg in legs:
            tag = f'{tier} {leg}'
            for boot in ('vm', 'vm-commit'):
                log = images / tier / f'{boot}-{leg}.serial.log'
                skip = images / tier / f'{boot}-{leg}.skip'
                what = tag if boot == 'vm' else f'{tag} commit'
                if not log.exists():
                    if skip.exists():
                        why = skip.read_text(errors='replace').strip() or 'skipped by the front'
                        out.append(('SKIP', 'V2', f'{what}: {why}'))
                    else:
                        out.append(('FAIL', 'V2', f'{what}: no transcript and no skip (the boot did not run)'))
                    continue
                text = log.read_text(errors='replace')
                rcf = images / tier / f'{boot}-{leg}.serial.log.rc'
                rc = rcf.read_text().strip() if rcf.exists() else '?'
                if boot == 'vm-commit':
                    vf = images / tier / f'{boot}-{leg}.serial.log.verdict'
                    vt = vf.read_text(errors='replace') if vf.exists() else ''
                    why = next((l.strip() for l in vt.splitlines() if 'NOT HALTED' in l), None)
                    out += check_commit(text, rc, tag, why)
                    continue
                legs_read += 1
                out += check_pax(text, rc, tag, costs)
                meta = images / tier / f'{boot}-{leg}.serial.log.meta'
                am = re.search(r'^accel: (\w+)', meta.read_text(errors='replace'), re.M) if meta.exists() else None
                out += check_unmap(parse(text), linux_best or [], tag, am[1] if am else '')
                out += check_versus(parse(text), linux_best or [], tag)
                for line in tilde_lines(parse(text), linux_best or [], tag):
                    name, _, rest = line[1:].partition(' ')
                    out.append(('~', name, rest))
    if legs_read == 0:
        out.append(('FAIL', 'V2', f'no PAX leg was read (tiers {" ".join(tiers)}, legs {" ".join(legs)})'))
    return out


def main(argv):
    if len(argv) != 4:
        print('usage: rows.py IMAGES TIERS LEGS', file=sys.stderr)
        return 2
    images, tiers, legs = Path(argv[1]), argv[2].split(), argv[3].split()
    fail = 0
    for status, row, msg in run(images, tiers, legs):
        fail |= status == 'FAIL'
        print(f'mpx6-vm: ~{row} {msg}' if status == '~' else f'mpx6-vm: {status} {row} {msg}', flush=True)
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
