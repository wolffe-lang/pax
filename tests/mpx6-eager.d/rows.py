#!/usr/bin/env python3
"""tests/mpx6-eager.d/rows.py — tests/mpx6-eager's rows: what an eager anonymous mapping costs PAX a page, and the
kernel's own counts of the work behind it (/proc/pax-vm), read from user/elf/eager.c's `EAGER` lines (pax#722).

  tests/mpx6-eager.d/rows.py IMAGES TIERS LEGS
  tests/mpx6-eager.d/rows.py --runlist      the run list, one probe command a line (@ where the probe is)

(tests/mpx6-eager runs it: IMAGES its build directory, TIERS and LEGS space-separated.) It reads
IMAGES/linux-before.txt and IMAGES/linux-after.txt (the probe run here, natively) and, per tier and firmware,
IMAGES/TIER/eager-LEG.serial.log with qemu-halt's status in .rc beside it. Gated rows:

  E1 TAG            Linux: every line of the run list's rows printed exactly once, every field a number, nothing
                    refused, and no /proc/pax-vm (paxvm=0 in every row that reads it)
  E2 TIER LEG       PAX: the same rows once each, every field a number, nothing refused, init ended with status 0,
                    no PANIC line (after each program it runs the kernel checks that every promise came back, and a
                    miss panics there: the run list stops), and
                    qemu-halt held the machine halted
  E-COUNTERS T L    /proc/pax-vm opens in every process and names every counter (COUNTERS, `name value` a line);
                    every count row read five times; and the counts the path does not change are exact: one 1 MiB
                    mmap zero-maps 256 pages, one 1 MiB munmap drops 256, written or not
  E-EXACT T L       MemFree in PAX's last `base` row equals the first's, and every `user: frames free A before, B
                    with n, C after` line has C = A: nothing the rows did kept a frame
  E-ZERO-REUSE T L  after 4 MiB mappings dirtied in each page's first and last eight bytes and unmapped until twice
                    MemFree went through them (every free frame handed out dirty, in any order the allocator
                    keeps), four fresh 1 MiB mappings read zero in every byte of their 1,024 pages, and so do the
                    256 pages of a 1 MiB MAP_NORESERVE mapping backed at their first touch and the 256 of a 1 MiB
                    PROT_NONE reservation made read-write by mprotect: since VM-PICK the eager mmap takes frames
                    zeroed by kernel/frames' alloc_zeroed, and those two are what kernel/vm's map_zero still backs
  E-RING T L        recently freed frames first (pax#722's per-processor ring): a 1 MiB mmap right after a 1 MiB
                    munmap is served at least 255 of its 256 frames by the ring (`ring_hits`, the greatest of the
                    count rows' five: the first follows no munmap), and none of the ring's entries was found
                    stale in those rounds (`ring_stale` 0: one processor, nothing else takes them). 255, not 256:
                    the reading the row subtracts took its /proc text frame from the full ring, the reading after
                    the mmap finds the ring empty and takes it from the bitmap, so one hit of the mmap's cancels
  E-SCAN-MAP T L    one 1 MiB mmap scans the reservations at most twice (`reserved_scans`, the least of five; a scan
                    a page before pax#722's VM-PICK: 256)
  E-WALKS-MAP T L   one 1 MiB mmap asks at most 4 walks from the root (every `walk_` counter, the least of five; a
                    walk a page twice over before: 512)
  PICK-SAME T L     the pick script's mappings land where the kernel always placed them, in pages below the first
                    mapping's top: PICK_GOLDEN (top-down from the cursor, a hole above it never reused, a MAP_FIXED
                    page or reservation below it stepped over whole)
  PICK-SCALE T L    a 128 MiB PROT_NONE mmap costs at most 4 times a 64 KiB one (the least of five cycles each): a
                    placement search no longer costs its range's pages
  E-WALKS-UNMAP T L one 1 MiB munmap asks at most 2 walks from the root, written or not (every `walk_` counter, the
                    least of five; three walks a page before pax#722's unmap run: 769)
  E-INVLPG-UNMAP T L
                    one 1 MiB munmap flushes this processor's translations once, whole, and with no single-page
                    INVLPG, written or not (`flushes` 1 and `invlpg` 0 in each of the five; 256 INVLPGs before)
  E-TABLES T L      VmPTE grows at most 8 KiB over 500 rounds of a 1 MiB mapping at fresh addresses: every page table
                    a round emptied is freed, and what is left is at most the page directory and the one above it
                    that 500 MiB of fresh addresses can add (a table every two rounds before: about 1,000 KiB)
  E-UNMAP-FAULTS T L
                    after a munmap of 257 pages (past a flush of single pages: more than 32) and of 5 (32 at most),
                    every page's read faults at its own address: no translation outlives the unmap, however it is
                    flushed
  E-TABLES-KEEP T L a page table whose span holds a range still to be backed is kept: unmapping the mapping beside a
                    MAP_NORESERVE range in one 2 MiB span leaves VmPTE as it was and frees no table (`tables_freed` 0,
                    or no such counter before pax#722's table freeing), and a touch of the range then takes no table
  E-TABLES-KEEP-STACK T L
                    the same on a charged range (strict commit): the stack exec made, each untouched page's
                    leaf marked promised. On a stack of its own the probe gives the exec stack's top 24 pages back to
                    their promises (MADV_DONTNEED), writes the lowest and unmaps it with the three above: the table,
                    holding promised leaves and nothing present, is kept (VmPTE as it was, `tables_freed` 0) and a
                    write to a promised page then takes no table. Kept twice over: munmap frees no table under a
                    reservation, and a table with a promised entry is not clear (kernel/paging's table_clear); a
                    kernel without both frees it, and the promises its leaves held are never given back

Printed (`~` lines, held to no bound here: each change to the path gates the rows it moves, as pax#722's plan says):

  ~E-WALKS-UNMAP    walks from the root (every `walk_` counter) one 1 MiB munmap asks, by kind, written or not
  ~E-INVLPG-UNMAP   local INVLPGs and whole flushes one 1 MiB munmap issues
  ~E-WALKS-MAP      walks from the root one 1 MiB mmap asks, by kind
  ~E-SCAN-MAP       the reservation scans (`reserved_scans`) one 1 MiB mmap makes
  ~E-FRAMES-MAP     the frames the allocator's bitmap scan hands one 1 MiB mmap
  ~E-TABLES         VmPTE's growth over 500 rounds of a 1 MiB mapping at fresh addresses, PAX beside Linux
  ~E-CYCLES         cycles a page of the map and the unmap in each order, and the exec round: a shape under TCG, a
                    timing only under KVM, PAX beside Linux

Exit 0 when every gated row held, 1 otherwise.
"""
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

# /proc/pax-vm's counters (kernel/paging, kernel/vm, kernel/frames; kernel/procfs's `paxvm`).
COUNTERS = ['walk_translate', 'walk_leaf', 'walk_next_leaf', 'walk_unmap', 'walk_map', 'walk_protect', 'invlpg',
            'reserved_scans', 'zero_maps', 'drops', 'frame_scans']
# E-TABLES's bound: the page directory and the table above it that 500 MiB of fresh addresses can add.
TABLES_KIB = 8
OPS = ['map', 'unmap', 'unmapw']
ORDERS = ['seq', 'alt', 'fixed']
REPS = 5
# PICK-SAME's golden: each mapping's offset in pages below the first one's top, as the kernel placed them before
# pax#722's VM-PICK (committed green at that base, read by reasoning from its `pick` and checked by its boot).
PICK_GOLDEN = {'a': 4, 'b': 6, 'r': 14, 'c': 15, 'f': 17, 'd': 19, 'e': 20, 'g': 23, 'h': 25, 'i': 26}
TABLE_ROUNDS = 500
SPLIT_ROUNDS = 20
EXEC_ROUNDS = 20

# The run list (tests/mpx6-eager writes it into /etc/pax-run, and runs it here for Linux), @ where the probe is.
RUNLIST = (['base', 'count', f'tables {TABLE_ROUNDS}', 'zero', 'pick @/eager', 'scale', 'faults', 'keep', 'keepstack']
           + [f'split {SPLIT_ROUNDS} {o}' for o in ORDERS]
           + [f'exec @/eager {EXEC_ROUNDS}', 'base'])

SPLIT_FIELDS = ['rounds', 'refused', 'pair_min', 'pair_median', 'map_min', 'map_median', 'touch_median', 'unmap_min',
                'unmap_median']
FIELDS = {
    'base': ['memfree_kib', 'vmpte_kib', 'paxvm', 'counters'],
    'count': ['paxvm', 'reps', 'refused'],
    'countmax': ['paxvm', 'reps', 'refused'],
    'tables': ['rounds', 'refused', 'vmpte_before_kib', 'vmpte_after_kib', 'growth_kib', 'memfree_before_kib',
               'memfree_after_kib'],
    'tsc': ['ns', 'cycles', 'hz', 'error'],
    'zero': ['memfree_kib', 'swept_mib', 'refused', 'checked_pages', 'nonzero_bytes', 'nonzero_pages', 'first_bad',
             'lazy_pages', 'lazy_nonzero_bytes', 'mprotect_pages', 'mprotect_nonzero_bytes'],
    'pick': ['refused', 'a', 'b', 'r', 'c', 'f', 'd', 'e', 'g', 'h', 'i'],
    'scale': ['small_cycles', 'large_cycles', 'ratio_x100', 'refused'],
    'faults': ['big_pages', 'big_faults', 'small_pages', 'small_faults', 'misaddressed', 'refused'],
    'keep': ['paxvm', 'vmpte_before_kib', 'vmpte_unmapped_kib', 'vmpte_touched_kib', 'tables_freed', 'refused'],
    'keepstack': ['paxvm', 'vmpte_before_kib', 'vmpte_unmapped_kib', 'vmpte_touched_kib', 'tables_freed', 'refused'],
    'vm': ['vmpte_kib', 'memfree_kib', 'paxvm'],
    'split': SPLIT_FIELDS,
    'dec': [f'd{i}' for i in range(10)],
    'exec': ['rounds', 'refused', 'cycles_min', 'cycles_median', 'cycles_mean', 'exec_median', 'reap_median'],
}


def wanted():
    """The keys the run list prints, in order."""
    out = []
    for r in RUNLIST:
        w = r.split()[0]
        if w == 'base':
            out.append('base')
        elif w == 'count':
            for op in OPS:
                out += [f'count {op}', f'countmax {op}']
        elif w in ('tables', 'zero', 'pick', 'scale', 'faults', 'keep', 'keepstack'):
            out.append(w)
        elif w == 'split':
            o = r.split()[2]
            out += ['tsc', f'vm {o} before', f'vm {o} after']
            for kind in ('untouched', 'touched'):
                out += [f'split {o} {kind}', f'dec {o} {kind} map', f'dec {o} {kind} unmap']
        elif w == 'exec':
            out += ['tsc', 'exec']
    return out


LINE = re.compile(r'^EAGER (\S+)((?: \S+=\S+)*)\s*$')
INIT_ENDED = re.compile(r'^PAX: init .* ended with status 0', re.M)
PANIC = re.compile(r'^PANIC .*$', re.M)
FRAMES_LINE = re.compile(r'^user: frames free (\d+) before, (\d+) with (\d+) processes, (\d+) after', re.M)


def key_of(row, f):
    if row in ('count', 'countmax'):
        return f'{row} {f.get("op", "?")}'
    if row == 'vm':
        return f'vm {f.get("order", "?")} {f.get("when", "?")}'
    if row == 'split':
        return f'split {f.get("order", "?")} {f.get("kind", "?")}'
    if row == 'dec':
        return f'dec {f.get("order", "?")} {f.get("kind", "?")} {f.get("part", "?")}'
    return row


def parse(text):
    """Every `EAGER` line, in order: (key, {field: value}); a value is an int where it reads as one."""
    out = []
    for raw in text.replace('\r', '').splitlines():
        m = LINE.match(raw)
        if not m:
            continue
        f = {'_row': m.group(1)}
        for kv in m.group(2).split():
            k, v = kv.split('=', 1)
            f[k] = int(v) if re.fullmatch(r'-?\d+', v) else v
        out.append((key_of(m.group(1), f), f))
    return out


def complete(parsed):
    """Problems with a run's rows against the run list: missing, repeated, refused, a field missing or not a number."""
    problems = []
    want = wanted()
    got = [k for k, _f in parsed]
    for k in sorted(set(want)):
        if got.count(k) != want.count(k):
            problems.append(f'{k}: {got.count(k)} line(s), {want.count(k)} wanted')
    for k, f in parsed:
        if k not in want:
            problems.append(f'an unknown row {k}')
            continue
        if f.get('refused', 0) != 0 or 'answer' in f or f.get('error', 0) != 0:
            problems.append(f'{k} refused: {dict((a, b) for a, b in f.items() if a != "_row")}')
        for name in FIELDS[f['_row']]:
            if name not in f:
                problems.append(f'{k}: no {name}')
            elif not isinstance(f[name], int):
                problems.append(f'{k}: {name}={f[name]} is not a number')
    return problems


def check_linux(text, tag):
    parsed = parse(text)
    p = complete(parsed)
    pax = [k for k, f in parsed if 'paxvm' in f and f['paxvm'] != 0]
    if pax:
        p.append(f'/proc/pax-vm read on Linux in {pax[:3]}')
    if p:
        return [('FAIL', 'E1', f'linux {tag}: ' + '; '.join(p[:6]))]
    return [('PASS', 'E1', f'linux {tag}: every row once, every field a number, no /proc/pax-vm')]


def check_counters(parsed, tag):
    why = []
    bases = [f for k, f in parsed if k == 'base']
    for f in bases:
        if f.get('paxvm') != 1 or not isinstance(f.get('counters'), int) or f['counters'] < len(COUNTERS):
            why.append(f'a base row reads paxvm={f.get("paxvm")} counters={f.get("counters")}')
    if not bases:
        why.append('no base row')
    rows = {k: f for k, f in parsed}
    for op in OPS:
        for row in ('count', 'countmax'):
            f = rows.get(f'{row} {op}')
            if f is None:
                why.append(f'no {row} {op}')
                continue
            if f.get('paxvm') != 1 or f.get('reps') != REPS:
                why.append(f'{row} {op}: paxvm={f.get("paxvm")} reps={f.get("reps")} ({REPS} wanted)')
            gone = [c for c in COUNTERS if not isinstance(f.get(c), int)]
            if gone:
                why.append(f'{row} {op}: no {", ".join(gone)}')
    for op, name in (('map', 'zero_maps'), ('unmap', 'drops'), ('unmapw', 'drops')):
        got = [rows.get(f'{row} {op}', {}).get(name) for row in ('count', 'countmax')]
        if got != [256, 256]:
            why.append(f'{op}: {name} {got[0]} to {got[1]}, 256 wanted')
    if why:
        return ('FAIL', 'E-COUNTERS', f'{tag}: ' + '; '.join(why[:6]))
    return ('PASS', 'E-COUNTERS', f'{tag}: /proc/pax-vm names its {len(COUNTERS)} counters in every process; five '
                                  f'readings an operation; 256 pages zero-mapped a 1 MiB mmap, 256 dropped a munmap')


def check_exact(text, parsed, tag):
    bases = [f['memfree_kib'] for k, f in parsed if k == 'base' and isinstance(f.get('memfree_kib'), int)]
    lines = [tuple(int(x) for x in m.groups()) for m in FRAMES_LINE.finditer(text.replace('\r', ''))]
    kept = [l for l in lines if l[3] != l[0]]
    why = []
    if len(bases) != 2:
        why.append(f'{len(bases)} base row(s), 2 wanted')
    elif bases[0] != bases[1]:
        why.append(f'MemFree {bases[0]} KiB before the rows, {bases[1]} after ({bases[0] - bases[1]} KiB kept)')
    if not lines:
        why.append('no frames line')
    for l in kept[:3]:
        why.append(f'frames free {l[0]} before a program, {l[3]} after it')
    if why:
        return ('FAIL', 'E-EXACT', f'{tag}: ' + '; '.join(why))
    return ('PASS', 'E-EXACT', f'{tag}: MemFree {bases[0]} KiB before the rows and after them; {len(lines)} frames '
                               f'line(s), each program gave back what it took')


def check_zero(parsed, tag):
    f = {k: v for k, v in parsed}.get('zero')
    if f is None:
        return ('FAIL', 'E-ZERO-REUSE', f'{tag}: no zero row')
    why = []
    mf, sw = f.get('memfree_kib'), f.get('swept_mib')
    if not (isinstance(mf, int) and isinstance(sw, int) and (sw * 1024 >= 2 * mf or sw >= 4096)):
        why.append(f'{sw} MiB swept, twice MemFree ({mf} KiB) or 4096 wanted')
    if f.get('checked_pages') != 1024:
        why.append(f'{f.get("checked_pages")} pages read, 1024 wanted')
    if f.get('nonzero_bytes') != 0:
        why.append(f'{f.get("nonzero_bytes")} bytes not zero in {f.get("nonzero_pages")} pages, the first at '
                   f'{f.get("first_bad")}')
    # pax#722: the pages kernel/vm's map_zero backs (a MAP_NORESERVE page at its first touch, a reservation made
    # read-write by mprotect), read the same way: VM-PICK moved the eager mmap and brk to alloc_zeroed's frames
    for part, name in (('lazy', 'MAP_NORESERVE pages backed at their touch'), ('mprotect', 'reserved pages made read-write')):
        if f.get(f'{part}_pages') != 256:
            why.append(f'{f.get(f"{part}_pages")} {name} read, 256 wanted')
        elif f.get(f'{part}_nonzero_bytes') != 0:
            why.append(f'{f.get(f"{part}_nonzero_bytes")} bytes not zero in the {name}')
    if why:
        return ('FAIL', 'E-ZERO-REUSE', f'{tag}: ' + '; '.join(why))
    return ('PASS', 'E-ZERO-REUSE', f'{tag}: {sw} MiB of mappings dirtied and freed, then 1,024 fresh pages read zero '
                                    'in every byte, and 256 MAP_NORESERVE pages at their touch and 256 reserved pages '
                                    'made read-write')


def check_ring(parsed, tag):
    rows = {k: f for k, f in parsed}
    hi, lo = rows.get('countmax map', {}), rows.get('count map', {})
    hits, stale = hi.get('ring_hits'), lo.get('ring_stale')
    if not isinstance(hits, int) or not isinstance(stale, int):
        return ('FAIL', 'E-RING', f'{tag}: /proc/pax-vm has no ring_hits or ring_stale (no ring)')
    if hits < 255 or stale != 0:
        return ('FAIL', 'E-RING', f'{tag}: a 1 MiB mmap after a munmap got {hits} of 256 frames from the ring, '
                                  f'{stale} stale entries at the least')
    return ('PASS', 'E-RING', f'{tag}: a 1 MiB mmap after a munmap got {hits} of 256 frames from the ring, none stale')


def check_pick(parsed, tag):
    rows = {k: f for k, f in parsed}
    out = []
    lo = rows.get('count map', {})
    scans, walks = lo.get('reserved_scans'), walks_of(lo)
    if isinstance(scans, int) and scans <= 2:
        out.append(('PASS', 'E-SCAN-MAP', f'{tag}: one 1 MiB mmap scanned the reservations {scans} time(s)'))
    else:
        out.append(('FAIL', 'E-SCAN-MAP', f'{tag}: one 1 MiB mmap scanned the reservations {scans} times (2 at most)'))
    if walks is not None and walks <= 4:
        out.append(('PASS', 'E-WALKS-MAP', f'{tag}: one 1 MiB mmap asked {walks} walk(s) from the root ({kinds(lo)})'))
    else:
        out.append(('FAIL', 'E-WALKS-MAP', f'{tag}: one 1 MiB mmap asked {walks} walks from the root (4 at most; {kinds(lo)})'))
    pk = rows.get('pick')
    got = {k: pk.get(k) for k in PICK_GOLDEN} if pk else None
    if pk and pk.get('refused') == 0 and got == PICK_GOLDEN:
        out.append(('PASS', 'PICK-SAME', f'{tag}: every mapping where the kernel always placed it ({" ".join(f"{k}={v}" for k, v in got.items())})'))
    else:
        out.append(('FAIL', 'PICK-SAME', f'{tag}: {got} against {PICK_GOLDEN}'))
    sc = rows.get('scale', {})
    ratio = sc.get('ratio_x100')
    if isinstance(ratio, int) and 0 < ratio <= 400 and sc.get('refused') == 0:
        out.append(('PASS', 'PICK-SCALE', f'{tag}: 128 MiB PROT_NONE costs {ratio / 100:.2f} times 64 KiB'))
    else:
        out.append(('FAIL', 'PICK-SCALE', f'{tag}: 128 MiB PROT_NONE costs {ratio}/100 times 64 KiB (4 at most), refused '
                                         f'{sc.get("refused")}'))
    return out


def check_unmap(parsed, tag):
    rows = {k: f for k, f in parsed}
    out = []
    why = []
    for op in ('unmap', 'unmapw'):
        lo = rows.get(f'count {op}', {})
        w = walks_of(lo)
        if w is None or w > 2:
            why.append(f'op={op} {w} walks ({kinds(lo)})')
    if why:
        out.append(('FAIL', 'E-WALKS-UNMAP', f'{tag}: one 1 MiB munmap asked from the root (2 at most): ' + '; '.join(why)))
    else:
        out.append(('PASS', 'E-WALKS-UNMAP', f'{tag}: one 1 MiB munmap asked at most 2 walks from the root, written or not'))
    why = []
    for op in ('unmap', 'unmapw'):
        lo, hi = rows.get(f'count {op}', {}), rows.get(f'countmax {op}', {})
        fl = [lo.get('flushes'), hi.get('flushes')]
        inv = [lo.get('invlpg'), hi.get('invlpg')]
        if not all(isinstance(x, int) for x in fl):
            why.append(f'op={op} no flushes counter (no flush a chunk), invlpg {inv[0]} to {inv[1]}')
        elif fl != [1, 1] or inv != [0, 0]:
            why.append(f'op={op} flushes {fl[0]} to {fl[1]}, invlpg {inv[0]} to {inv[1]}')
    if why:
        out.append(('FAIL', 'E-INVLPG-UNMAP', f'{tag}: one whole flush and no INVLPG wanted: ' + '; '.join(why)))
    else:
        out.append(('PASS', 'E-INVLPG-UNMAP', f'{tag}: one 1 MiB munmap flushed once, whole, with no INVLPG'))
    g = rows.get('tables', {}).get('growth_kib')
    if isinstance(g, int) and g <= TABLES_KIB:
        out.append(('PASS', 'E-TABLES', f'{tag}: VmPTE grew {g} KiB over {TABLE_ROUNDS} rounds'))
    else:
        out.append(('FAIL', 'E-TABLES', f'{tag}: VmPTE grew {g} KiB over {TABLE_ROUNDS} rounds ({TABLES_KIB} at most)'))
    f = rows.get('faults', {})
    why = []
    for size, fits in (('big', lambda n: n > 32), ('small', lambda n: 0 < n <= 32)):
        n, got = f.get(f'{size}_pages'), f.get(f'{size}_faults')
        if not isinstance(n, int) or not fits(n) or got != n:
            why.append(f'{got} of {n} reads faulted after the {size} munmap')
    if f.get('misaddressed') != 0:
        why.append(f'{f.get("misaddressed")} faults at another address')
    if why:
        out.append(('FAIL', 'E-UNMAP-FAULTS', f'{tag}: ' + '; '.join(why)))
    else:
        out.append(('PASS', 'E-UNMAP-FAULTS', f'{tag}: every read after the {f["big_pages"]}-page and the '
                                              f'{f["small_pages"]}-page munmap faulted at its own address'))
    for key, row, what in (('keep', 'E-TABLES-KEEP', 'a MAP_NORESERVE range'),
                           ('keepstack', 'E-TABLES-KEEP-STACK', 'the exec stack, promised')):
        k = rows.get(key, {})
        p0, p1, p2, fr = (k.get(x) for x in ('vmpte_before_kib', 'vmpte_unmapped_kib', 'vmpte_touched_kib', 'tables_freed'))
        if isinstance(p0, int) and p0 > 0 and p1 == p0 and p2 == p0 and fr in (0, -1):
            out.append(('PASS', row, f'{tag}: {what}: VmPTE {p0} KiB before the unmap, after it and after the touch; '
                                     f'tables freed {fr if fr == 0 else "(no counter)"}'))
        else:
            out.append(('FAIL', row, f'{tag}: {what}: VmPTE {p0} KiB before the unmap, {p1} after it, {p2} after the '
                                     f'touch; tables freed {fr}'))
    return out


def walks_of(f):
    w = [v for k, v in f.items() if k.startswith('walk_') and isinstance(v, int)]
    return sum(w) if w else None


def check_pax(text, rc, tag):
    """The gated rows of one PAX leg's transcript, `rc` qemu-halt's status ('0' when HALTED)."""
    parsed = parse(text)
    out = []
    p = complete(parsed)
    ended = INIT_ENDED.search(text.replace('\r', '')) is not None
    panic = PANIC.search(text.replace('\r', ''))
    if p or not ended or rc != '0' or panic:
        why = '; '.join(p[:6]) or ''
        out.append(('FAIL', 'E2', f'{tag}: {why} init ended 0: {ended}, qemu-halt {rc}'
                                  + (f'; the kernel: {panic.group(0).strip()}' if panic else '')))
    else:
        out.append(('PASS', 'E2', f'{tag}: every row once, init ended with status 0, no panic, halted'))
    out.append(check_counters(parsed, tag))
    out.append(check_exact(text, parsed, tag))
    out.append(check_zero(parsed, tag))
    out.append(check_ring(parsed, tag))
    out += check_pick(parsed, tag)
    out += check_unmap(parsed, tag)
    return out


def walks(f):
    return sum(v for k, v in f.items() if k.startswith('walk_') and isinstance(v, int))


def kinds(f):
    return ' '.join(f'{k[5:]}={v}' for k, v in f.items() if k.startswith('walk_') and isinstance(v, int) and v)


def tilde_lines(pax, linux, tag):
    """The printed families: PAX's counts, and PAX's figures beside Linux's (Linux's from its first complete run)."""
    P = {k: f for k, f in pax}
    L = {k: f for k, f in linux}
    out = []

    def rng(op, name):
        lo, hi = P.get(f'count {op}', {}), P.get(f'countmax {op}', {})
        a = walks(lo) if name == 'walks' else lo.get(name, '-')
        b = walks(hi) if name == 'walks' else hi.get(name, '-')
        return f'{a}' if a == b else f'{a}-{b}'
    for op in ('unmap', 'unmapw'):
        out.append(f'~E-WALKS-UNMAP {tag} op={op}: {rng(op, "walks")} ({kinds(P.get(f"count {op}", {}))})')
        out.append(f'~E-INVLPG-UNMAP {tag} op={op}: invlpg {rng(op, "invlpg")} flushes {rng(op, "flushes")}')
    out.append(f'~E-WALKS-MAP {tag}: {rng("map", "walks")} ({kinds(P.get("count map", {}))})')
    out.append(f'~E-SCAN-MAP {tag}: reserved_scans {rng("map", "reserved_scans")}')
    out.append(f'~E-FRAMES-MAP {tag}: frame_scans {rng("map", "frame_scans")}')
    out.append(f'~E-TABLES {tag} rounds={TABLE_ROUNDS}: growth_kib pax={P.get("tables", {}).get("growth_kib", "-")} '
               f'linux={L.get("tables", {}).get("growth_kib", "-")}')

    def per_page(d, k, field):
        v = d.get(k, {}).get(field)
        return v // 256 if isinstance(v, int) else '-'
    for o in ORDERS:
        for kind in ('untouched', 'touched'):
            k = f'split {o} {kind}'
            out.append(f'~E-CYCLES {tag} {o} {kind}: map pax={per_page(P, k, "map_median")} '
                       f'linux={per_page(L, k, "map_median")}; unmap pax={per_page(P, k, "unmap_median")} '
                       f'linux={per_page(L, k, "unmap_median")} (cycles a page, medians)')
    out.append(f'~E-CYCLES {tag} exec: pax={P.get("exec", {}).get("cycles_median", "-")} '
               f'linux={L.get("exec", {}).get("cycles_median", "-")} (cycles a round, medians)')
    return out


def main(argv):
    if argv[1:] == ['--runlist']:
        print('\n'.join(RUNLIST))
        return 0
    if len(argv) != 4:
        print('usage: rows.py IMAGES TIERS LEGS | rows.py --runlist', file=sys.stderr)
        return 2
    images, tiers, legs = Path(argv[1]), argv[2].split(), argv[3].split()
    fail = 0

    def say(s):
        print('mpx6-eager: ' + s, flush=True)
    linux_first = None
    for tag in ('before', 'after'):
        f = images / f'linux-{tag}.txt'
        text = f.read_text(errors='replace') if f.exists() else ''
        for status, row, msg in check_linux(text, tag):
            say(f'{status} {row} {msg}')
            fail |= status == 'FAIL'
        if linux_first is None and not complete(parse(text)):
            linux_first = parse(text)
    for tier in tiers:
        for leg in legs:
            log = images / tier / f'eager-{leg}.serial.log'
            if not log.exists():
                continue
            text = log.read_text(errors='replace')
            rcf = images / tier / f'eager-{leg}.serial.log.rc'
            rc = rcf.read_text().strip() if rcf.exists() else '?'
            tag = f'{tier} {leg}'
            for status, row, msg in check_pax(text, rc, tag):
                say(f'{status} {row} {msg}')
                fail |= status == 'FAIL'
            for l in tilde_lines(parse(text), linux_first or [], tag):
                say(l)
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
