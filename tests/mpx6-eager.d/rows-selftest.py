#!/usr/bin/env python3
"""rows.py's own proof (tests/mpx6-eager): synthetic transcripts in the probe's and the kernel's shapes, each with
the rows it must pass and the rows it must fail by name. No QEMU, no kernel: the parsing and the arithmetic only.
The figures are shapes, not measurements (the counts are those pax#722's reading of the path predicts).

  python3 -I tests/mpx6-eager.d/rows-selftest.py

Every case prints `ok <case>` or `FAIL <case>: <why>`; the last line is `rows-selftest: N of M`, and the exit
status is 0 only when every case held.
"""
import importlib.util
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent


def load_rows():
    p = HERE / 'rows.py'
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location('mpx6_eager_rows', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def counts(**over):
    c = dict(walk_translate=0, walk_leaf=0, walk_next_leaf=0, walk_unmap=0, walk_map=0, walk_protect=0, invlpg=0,
             reserved_scans=0, zero_maps=0, drops=0, frame_scans=0, ring_hits=0, ring_stale=0)
    c.update(over)
    return ' '.join(f'{k}={v}' for k, v in c.items())


# After pax#722's VM-PICK and map_run: one walk to place, one to map the run, one reservation scan.
MAP = dict(walk_last_leaf=1, walk_map_zero_run=1, reserved_scans=1, zero_maps=256, frame_scans=0)
# Before it (the base to C2): a walk and a reservation scan a page to place, a walk a page to map.
MAP_BASE = dict(walk_translate=256, walk_map=256, reserved_scans=256, zero_maps=256, frame_scans=256)
PICK = 'EAGER pick refused=0 a=4 b=6 r=14 c=15 f=17 d=19 e=20 g=23 h=25 i=26'
SCALE = 'EAGER scale small_cycles=40000 large_cycles=52000 ratio_x100=130 refused=0'
# After pax#722's unmap run: one walk to the page table, one flush, the emptied table freed.
UNMAP = dict(walk_unmap_run=1, drops=256, flushes=1, tables_freed=1)
# Before it (the base to C3): three walks a page, an INVLPG a page.
UNMAP_BASE = dict(walk_leaf=256, walk_next_leaf=257, walk_unmap=256, invlpg=256, drops=256)
FAULTS = 'EAGER faults big_pages=257 big_faults=257 small_pages=5 small_faults=5 misaddressed=0 refused=0'
KEEP = 'EAGER keep paxvm=1 vmpte_before_kib=40 vmpte_unmapped_kib=40 vmpte_touched_kib=40 tables_freed=0 refused=0'
KEEPSTACK = ('EAGER keepstack paxvm=1 vmpte_before_kib=44 vmpte_unmapped_kib=44 vmpte_touched_kib=44 tables_freed=0 '
             'refused=0')
# The stack's table freed under its promises (both of pax#722's keeps gone): the unmap frees it, the touch takes one,
# and the kernel's check when that program ends finds promises nothing gives back: it panics there, so the run list
# stops after keepstack (card D5's reading: no line after keepstack's, one base row, init never ended).
KEEPSTACK_FREED = ('EAGER keepstack paxvm=1 vmpte_before_kib=44 vmpte_unmapped_kib=40 vmpte_touched_kib=44 '
                   'tables_freed=1 refused=0')
PROMISES_PANIC = ['PANIC frames: promises outstanding with no process 0x00000000000000fc']
INIT_ENDED = 'PAX: init /bin/eager ended with status 0; nothing left to run'


def cut_after(lines, prefix):
    """The lines up to the first that starts with prefix, it included: a run list stopped there."""
    k = next(i for i, l in enumerate(lines) if l.startswith(prefix))
    return lines[:k + 1]


def split(o, mib_map, mib_unmap):
    out = ['EAGER tsc ns=200003020 cycles=704206462 hz=3521032310 error=0',
           f'EAGER vm order={o} when=before vmpte_kib=28 memfree_kib=1555404 paxvm=1',
           f'EAGER vm order={o} when=after vmpte_kib=68 memfree_kib=1555364 paxvm=1']
    for kind in ('untouched', 'touched'):
        out.append(f'EAGER split order={o} kind={kind} rounds=20 refused=0 pair_min=2248244 pair_median=3180570 '
                   f'map_min=1715664 map_median={mib_map} touch_median=32 unmap_min=463802 unmap_median={mib_unmap}')
        for part in ('map', 'unmap'):
            out.append(f'EAGER dec order={o} kind={kind} part={part} ' + ' '.join(f'd{i}={mib_map}' for i in range(10)))
    return out


def green(paxvm=True, pickbase=False, unmapbase=False):
    """The lines a green probe prints, in the run list's order; with paxvm False, a kernel with no /proc/pax-vm; with
    pickbase, the map before pax#722's VM-PICK; with unmapbase, the unmap before its unmap run and table freeing."""
    um = UNMAP_BASE if unmapbase else UNMAP
    pv = 1 if paxvm else 0
    base = f'EAGER base memfree_kib=1555404 vmpte_kib=28 paxvm={pv} counters={11 if paxvm else 0}'
    out = [base]
    for op, c in (('map', MAP_BASE if pickbase else MAP), ('unmap', um), ('unmapw', um)):
        if paxvm:
            out.append(f'EAGER count op={op} paxvm=1 reps=5 refused=0 {counts(**c)}')
            hi = dict(c, frame_scans=c['frame_scans'] + 1, ring_hits=256) if op == 'map' else c
            out.append(f'EAGER countmax op={op} paxvm=1 reps=5 refused=0 {counts(**hi)}')
        else:
            out.append(f'EAGER count op={op} paxvm=0 reps=0 refused=0')
            out.append(f'EAGER countmax op={op} paxvm=0 reps=0 refused=0')
    out.append('EAGER tables rounds=500 refused=0 vmpte_before_kib=28 '
               + ('vmpte_after_kib=1036 growth_kib=1008 ' if unmapbase else 'vmpte_after_kib=32 growth_kib=4 ')
               + 'memfree_before_kib=1555300 memfree_after_kib=1554296')
    out.append('EAGER zero memfree_kib=1554296 swept_mib=3036 refused=0 checked_pages=1024 nonzero_bytes=0 '
               'nonzero_pages=0 first_bad=-1 lazy_pages=256 lazy_nonzero_bytes=0 mprotect_pages=256 '
               'mprotect_nonzero_bytes=0')
    out.append(PICK)
    out.append(SCALE.replace('ratio_x100=130', 'ratio_x100=204800') if pickbase else SCALE)
    out.append(FAULTS)
    out.append(KEEP.replace('tables_freed=0', 'tables_freed=-1') if unmapbase or not paxvm else KEEP)
    out.append(KEEPSTACK.replace('tables_freed=0', 'tables_freed=-1') if unmapbase or not paxvm else KEEPSTACK)
    out += split('seq', 1980534, 1281140) + split('alt', 1015990, 2108710) + split('fixed', 1051022, 313006)
    out += ['EAGER tsc ns=200003020 cycles=704206462 hz=3521032310 error=0',
            'EAGER exec rounds=20 refused=0 cycles_min=1641956 cycles_median=1715664 cycles_mean=1720000 '
            'exec_median=900000 reap_median=800000 spawn=clone-vfork']
    out.append(base)
    if not paxvm:
        out = [l.replace(' paxvm=1', ' paxvm=0') for l in out]
    return out


FRAMES = 'user: frames free 388851 before, 388500 with 1 processes, 388851 after'
TAIL = ['PAX: init /bin/eager ended with status 0; nothing left to run', 'halt']


def pax(lines, frames=None, tail=None):
    out = ['kernel: 97ca9fe46456868be167eaab1db040ec3a2d08ef sha256 0 bytes', 'run 1: /bin/eager base']
    out += lines
    out += [FRAMES] * 8 if frames is None else frames
    return '\r\n'.join(out + (TAIL if tail is None else tail)) + '\r\n'


def linux(lines):
    return '\n'.join(lines) + '\n'


def drop(lines, prefix):
    return [l for l in lines if not l.startswith(prefix)]


def swap(lines, old, new, n=None):
    out, done = [], 0
    for l in lines:
        if old in l and (n is None or done < n):
            l = l.replace(old, new)
            done += 1
        out.append(l)
    return out


G = green()
B = green(paxvm=False)
LG = [l.replace('1555404', '7911232') for l in B]

CASES = [
    # (name, kind, transcript, rc, {row: True for PASS, False for FAIL})
    ('pax green', 'pax', pax(G), '0', {'E2': True, 'E-COUNTERS': True, 'E-EXACT': True, 'E-ZERO-REUSE': True,
                                    'E-RING': True, 'E-SCAN-MAP': True, 'E-WALKS-MAP': True, 'PICK-SAME': True,
                                    'PICK-SCALE': True, 'E-WALKS-UNMAP': True, 'E-INVLPG-UNMAP': True,
                                    'E-TABLES': True, 'E-UNMAP-FAULTS': True, 'E-TABLES-KEEP': True,
                                    'E-TABLES-KEEP-STACK': True}),
    ('pax before VM-PICK (the base to C2): E-SCAN-MAP, E-WALKS-MAP and PICK-SCALE red, PICK-SAME green', 'pax',
     pax(green(pickbase=True)), '0', {'E2': True, 'E-COUNTERS': True, 'E-SCAN-MAP': False, 'E-WALKS-MAP': False,
                                      'PICK-SAME': True, 'PICK-SCALE': False}),
    ('pax before the unmap run (C3\'s head): E-WALKS-UNMAP, E-INVLPG-UNMAP and E-TABLES red, the rest green', 'pax',
     pax(green(unmapbase=True)), '0',
     {'E2': True, 'E-COUNTERS': True, 'E-EXACT': True, 'E-ZERO-REUSE': True, 'E-RING': True, 'E-SCAN-MAP': True,
      'E-WALKS-MAP': True, 'PICK-SAME': True, 'PICK-SCALE': True, 'E-UNMAP-FAULTS': True, 'E-TABLES-KEEP': True,
      'E-TABLES-KEEP-STACK': True, 'E-WALKS-UNMAP': (False, '769 walks', None), 'E-INVLPG-UNMAP': (False, 'no flushes counter', None),
      'E-TABLES': (False, 'grew 1008 KiB', None)}),
    ('pax: the unmapped pages\' translations kept, the plant noflush\'s shape', 'pax',
     pax(swap(G, 'big_faults=257', 'big_faults=31')), '0', {'E2': True, 'E-UNMAP-FAULTS': (False, '31 of 257', None)}),
    ('pax: a 5-page munmap whose pages still read', 'pax', pax(swap(G, 'small_faults=5', 'small_faults=0')), '0',
     {'E-UNMAP-FAULTS': False}),
    ('pax: a big munmap a single-page flush covers (32 pages)', 'pax',
     pax(swap(G, 'big_pages=257 big_faults=257', 'big_pages=32 big_faults=32')), '0', {'E-UNMAP-FAULTS': False}),
    ('pax: a fault at another address', 'pax', pax(swap(G, 'misaddressed=0', 'misaddressed=1')), '0',
     {'E-UNMAP-FAULTS': False}),
    ('pax: the emptied tables kept, the plant tableskeep\'s shape', 'pax',
     pax(swap(G, 'vmpte_after_kib=32 growth_kib=4', 'vmpte_after_kib=1036 growth_kib=1008')), '0',
     {'E2': True, 'E-TABLES': False, 'E-TABLES-KEEP': True, 'E-WALKS-UNMAP': True, 'E-INVLPG-UNMAP': True}),
    ('pax: a table under a range still to be backed freed, the plant tablesunderrange\'s shape', 'pax',
     pax(swap(G, 'vmpte_unmapped_kib=40 vmpte_touched_kib=40 tables_freed=0',
              'vmpte_unmapped_kib=36 vmpte_touched_kib=40 tables_freed=1')), '0',
     {'E2': True, 'E-TABLES-KEEP': (False, '36 after it', None), 'E-TABLES': True, 'E-TABLES-KEEP-STACK': True}),
    # The exec stack's keep (strict commit's charged range): kept twice over (no table freed under a reservation; a table
    # with a promised entry not clear). Without both, the plant tablesstack's shape: the NORESERVE keep red as
    # above, the stack's table freed, and the promises its leaves held never given back: the kernel's check panics
    # when keepstack ends and the run list stops there, so E-EXACT has one base row (stackunderrange at the stack
    # row's commit, tablesstack at the head; card D5 read it so).
    ('pax: both keeps gone, the run cut after keepstack by the promises panic (stackunderrange, tablesstack)', 'pax',
     pax(cut_after([KEEPSTACK_FREED if l == KEEPSTACK else l for l in swap(G, 'vmpte_unmapped_kib=40 vmpte_touched_kib=40 tables_freed=0',
                                                                           'vmpte_unmapped_kib=36 vmpte_touched_kib=40 tables_freed=1')],
                   'EAGER keepstack'), tail=PROMISES_PANIC), '0',
     {'E2': (False, 'promises outstanding', None), 'E-EXACT': (False, '1 base row(s), 2 wanted', None),
      'E-TABLES-KEEP': False, 'E-TABLES': True, 'E-COUNTERS': True,
      'E-TABLES-KEEP-STACK': (False, 'the exec stack, promised: VmPTE 44 KiB before the unmap, 40 after it', None)}),
    ('pax: every row, init ended 0, halted, then a PANIC line: E2 red by the PANIC line alone', 'pax',
     pax(G, tail=[INIT_ENDED] + PROMISES_PANIC), '0', {'E2': (False, 'PANIC frames: promises outstanding', None),
                                                        'E-TABLES-KEEP-STACK': True, 'E-EXACT': True}),
    ('pax: the stack\'s write took a table', 'pax',
     pax(swap(G, 'vmpte_touched_kib=44', 'vmpte_touched_kib=48')), '0', {'E-TABLES-KEEP-STACK': False, 'E-TABLES-KEEP': True}),
    ('pax: the keepstack row missing', 'pax', pax(drop(G, 'EAGER keepstack')), '0',
     {'E2': False, 'E-TABLES-KEEP-STACK': False}),
    ('pax: the range\'s touch took a table', 'pax',
     pax(swap(G, 'vmpte_touched_kib=40', 'vmpte_touched_kib=44')), '0', {'E-TABLES-KEEP': False}),
    ('pax: a table freed with VmPTE unmoved', 'pax', pax(swap(G, 'tables_freed=0 refused', 'tables_freed=1 refused')),
     '0', {'E-TABLES-KEEP': False}),
    ('pax: two flushes for one munmap', 'pax',
     pax([l.replace('flushes=1', 'flushes=2') if l.startswith('EAGER countmax op=unmapw') else l for l in G]), '0',
     {'E-INVLPG-UNMAP': (False, 'flushes 1 to 2', None)}),
    ('pax: a flush and an INVLPG a page', 'pax',
     pax([l.replace('invlpg=0', 'invlpg=256') if 'op=unmap ' in l else l for l in G]), '0', {'E-INVLPG-UNMAP': False}),
    ('pax: three walks for one munmap', 'pax',
     pax([l.replace('walk_unmap_run=1', 'walk_unmap_run=3') if l.startswith('EAGER count op=unmap ') else l for l in G]),
     '0', {'E-WALKS-UNMAP': False}),
    ('pax: VmPTE grew 12 KiB', 'pax', pax(swap(G, 'vmpte_after_kib=32 growth_kib=4', 'vmpte_after_kib=40 growth_kib=12')),
     '0', {'E-TABLES': False}),
    ('pax: the faults row refused', 'pax', pax(swap(G, 'misaddressed=0 refused=0', 'misaddressed=0 refused=1')), '0',
     {'E2': False}),
    ('pax: a mapping placed one page off (the plant pickedge\'s shape)', 'pax', pax(swap(G, ' h=25 ', ' h=24 ')), '0',
     {'E2': True, 'PICK-SAME': False}),
    ('pax: the pick script refused a mapping', 'pax', pax(swap(G, ' i=26', ' i=-1')), '0', {'PICK-SAME': False}),
    ('pax: three reservation scans for one mmap', 'pax', pax(swap(G, 'reserved_scans=1 ', 'reserved_scans=3 ', 1)), '0',
     {'E-SCAN-MAP': False}),
    ('pax with no ring (the base, C0 and C1): E-RING red, the rest green', 'pax',
     pax([l.replace(' ring_hits=256', '').replace(' ring_hits=0', '').replace(' ring_stale=0', '') for l in G]), '0',
     {'E2': True, 'E-COUNTERS': True, 'E-EXACT': True, 'E-ZERO-REUSE': True, 'E-RING': False}),
    ('pax: the ring served 200 of 256', 'pax', pax(swap(G, 'ring_hits=256', 'ring_hits=200')), '0', {'E-RING': False}),
    ('pax: the ring served 254 of 256 (one fewer than the reading explains)', 'pax',
     pax(swap(G, 'ring_hits=256', 'ring_hits=254')), '0', {'E-RING': False}),
    ('pax: the ring served 255 of 256 (the reading\'s own frame)', 'pax', pax(swap(G, 'ring_hits=256', 'ring_hits=255')), '0',
     {'E-RING': True}),
    ('pax: a stale ring entry on one processor', 'pax',
     pax([l.replace('ring_stale=0', 'ring_stale=1') if l.startswith('EAGER count op=map') else l for l in G]), '0',
     {'E-RING': False}),
    ('pax at the base: no /proc/pax-vm (E-COUNTERS red, the rest green)', 'pax', pax(B), '0',
     {'E2': True, 'E-COUNTERS': False, 'E-EXACT': True}),
    ('pax: a counter missing from every count row', 'pax', pax(swap(G, ' walk_protect=0', '')), '0',
     {'E2': True, 'E-COUNTERS': False}),
    ('pax: a counter missing from /proc/pax-vm (counters=10)', 'pax', pax(swap(G, 'counters=11', 'counters=10')), '0',
     {'E-COUNTERS': False}),
    ('pax: one page of the map not counted', 'pax', pax(swap(G, 'zero_maps=256', 'zero_maps=255', 1)), '0',
     {'E2': True, 'E-COUNTERS': False}),
    ('pax: the written unmap drops nothing', 'pax',
     pax([l.replace('drops=256', 'drops=0') if 'op=unmapw' in l else l for l in G]), '0', {'E-COUNTERS': False}),
    ('pax: four readings, five wanted', 'pax', pax(swap(G, 'reps=5', 'reps=4', 1)), '0', {'E-COUNTERS': False}),
    ('pax: MemFree moved between the base rows', 'pax',
     pax(G[:-1] + [G[-1].replace('memfree_kib=1555404', 'memfree_kib=1555400')]), '0',
     {'E2': True, 'E-COUNTERS': True, 'E-EXACT': False}),
    ('pax: a program kept frames', 'pax',
     pax(G, frames=[FRAMES] * 7 + ['user: frames free 388851 before, 388500 with 1 processes, 388850 after']), '0',
     {'E2': True, 'E-EXACT': False}),
    ('pax: no frames line', 'pax', pax(G, frames=[]), '0', {'E-EXACT': False}),
    ('pax: a row missing', 'pax', pax(drop(G, 'EAGER tables')), '0', {'E2': False, 'E-EXACT': True}),
    ('pax: a row twice', 'pax', pax(G + [G[1]]), '0', {'E2': False}),
    ('pax: a field missing', 'pax', pax(swap(G, ' growth_kib=4', '')), '0', {'E2': False}),
    ('pax: a field not a number', 'pax', pax(swap(G, 'growth_kib=4', 'growth_kib=x')), '0', {'E2': False}),
    ('pax: the tables rounds refused', 'pax', pax(swap(G, 'rounds=500 refused=0', 'rounds=500 refused=3')), '0',
     {'E2': False}),
    ('pax: the clock refused', 'pax', pax(swap(G, 'error=0', 'error=-22', 1)), '0', {'E2': False}),
    ('pax: an order refused', 'pax', pax(G + ['EAGER split order=fixed answer=no-first-mapping']), '0', {'E2': False}),
    ('pax: init did not end with status 0', 'pax',
     pax(G, tail=['PAX: init /bin/eager ended with status 1; nothing left to run', 'halt']), '0', {'E2': False}),
    ('pax: not halted', 'pax', pax(G), '1', {'E2': False}),
    ('pax: the zeroing eight bytes short of a page, the plant zeroshort\'s shape', 'pax',
     pax(swap(G, 'nonzero_bytes=0 nonzero_pages=0 first_bad=-1', 'nonzero_bytes=8192 nonzero_pages=1024 first_bad=4088')),
     '0', {'E2': True, 'E-ZERO-REUSE': False, 'E-EXACT': True}),
    ('pax: the sweep short of twice MemFree', 'pax', pax(swap(G, 'swept_mib=3036', 'swept_mib=2000')), '0',
     {'E-ZERO-REUSE': False}),
    # The zero row as the probe printed it at pax#722's C1 head (the first boot of it): every byte zero, the sweep
    # 1.8 MiB short of twice MemFree because the probe floored MemFree to whole MiB before doubling it. Red for the
    # sweep alone, and the same line 4 MiB further green: the row is right, the probe was short.
    ('pax: the probe\'s first boot, every byte zero and the sweep floored short of twice MemFree', 'pax',
     pax(swap(G, 'memfree_kib=1554296 swept_mib=3036', 'memfree_kib=1555372 swept_mib=3036')), '0',
     {'E-ZERO-REUSE': (False, '3036 MiB swept', 'not zero')}),
    ('pax: the same MemFree, swept 3040 MiB', 'pax',
     pax(swap(G, 'memfree_kib=1554296 swept_mib=3036', 'memfree_kib=1555372 swept_mib=3040')), '0',
     {'E-ZERO-REUSE': True}),
    ('pax: the same boot with the zeroing short, red for both', 'pax',
     pax(swap(swap(G, 'memfree_kib=1554296 swept_mib=3036', 'memfree_kib=1555372 swept_mib=3036'),
              'nonzero_bytes=0 nonzero_pages=0 first_bad=-1', 'nonzero_bytes=8192 nonzero_pages=1024 first_bad=4088')),
     '0', {'E-ZERO-REUSE': (False, '8192 bytes not zero in 1024 pages', None)}),
    ('pax: fewer pages read', 'pax', pax(swap(G, 'checked_pages=1024', 'checked_pages=768')), '0',
     {'E-ZERO-REUSE': False}),
    # pax#722: since VM-PICK the eager mmap takes alloc_zeroed's frames, and kernel/vm's map_zero backs only a
    # MAP_NORESERVE page at its touch and a reservation made read-write. The plant zeroshort (map_zero eight bytes
    # short) at the final head: the eager pages zero, each of map_zero's 512 pages eight bytes short. Red.
    ('pax: zeroshort at the final head, the eager pages zero and map_zero\'s pages eight bytes short', 'pax',
     pax(swap(G, 'lazy_nonzero_bytes=0 mprotect_pages=256 mprotect_nonzero_bytes=0',
              'lazy_nonzero_bytes=2048 mprotect_pages=256 mprotect_nonzero_bytes=2048')), '0',
     {'E2': True, 'E-ZERO-REUSE': (False, '2048 bytes not zero in the reserved pages made read-write', None)}),
    ('pax: map_zero short on the mprotect path alone', 'pax',
     pax(swap(G, 'mprotect_nonzero_bytes=0', 'mprotect_nonzero_bytes=8')), '0', {'E-ZERO-REUSE': False}),
    ('pax: fewer MAP_NORESERVE pages read', 'pax', pax(swap(G, 'lazy_pages=256', 'lazy_pages=255')), '0',
     {'E-ZERO-REUSE': False}),
    # The zero line as the probe printed it before this row read map_zero's pages (REC's record at the final head,
    # zeroshort applied, green): it lacks the two parts, so E2 and the row are red until the probe prints them.
    ('pax: the probe before it read map_zero\'s pages', 'pax',
     pax(swap(G, ' lazy_pages=256 lazy_nonzero_bytes=0 mprotect_pages=256 mprotect_nonzero_bytes=0', '')), '0',
     {'E2': False, 'E-ZERO-REUSE': (False, 'None MAP_NORESERVE pages', None)}),
    ('linux green', 'linux', linux(LG), None, {'E1': True}),
    ('linux: a /proc/pax-vm read', 'linux', linux(swap(LG, 'paxvm=0', 'paxvm=1', 1)), None, {'E1': False}),
    ('linux: a row missing', 'linux', linux(drop(LG, 'EAGER exec')), None, {'E1': False}),
]


def sweep_short():
    """None when user/elf/eager.c's zero sweep reaches twice MemFree (or ZERO_CAP_MIB) for every MemFree tried, else
    why not. The target expression is read from the source and evaluated over integers only: names `fr`, numbers,
    + - * >> and brackets (the `(u64)` casts dropped); anything else is a refusal, never an evaluation."""
    import ast
    import re
    src = (HERE.parent.parent / 'user/elf/eager.c').read_text()
    m = re.search(r'u64 want = fr > 0 \? (.+?) : 0,', src)
    chunk = re.search(r'#define ZERO_CHUNK \((\d+)UL << 20\)', src)
    cap = re.search(r'#define ZERO_CAP_MIB (\d+)UL', src)
    if not (m and chunk and cap):
        return 'the sweep target, ZERO_CHUNK or ZERO_CAP_MIB is not where the selftest reads it'
    expr = m.group(1).replace('(u64)', '')
    try:
        tree = ast.parse(expr, mode='eval')
    except SyntaxError:
        return f'the sweep target {expr!r} does not read as integer arithmetic'
    ok = (ast.Expression, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.RShift, ast.Name, ast.Load, ast.Constant)
    if not all(isinstance(n, ok) for n in ast.walk(tree)) or \
            any(isinstance(n, ast.Name) and n.id != 'fr' for n in ast.walk(tree)) or \
            any(isinstance(n, ast.Constant) and not isinstance(n.value, int) for n in ast.walk(tree)):
        return f'the sweep target {expr!r} is more than integer arithmetic on fr'
    code = compile(tree, 'sweep', 'eval')
    step, top = int(chunk.group(1)), int(cap.group(1))
    for fr in (1555372, 1, 1023, 1024, 1025, 1048576, 1554296, 1555404, 2097151, 2097152, 4000000):
        want = min(eval(code, {'__builtins__': {}}, {'fr': fr}), top)
        swept = 0
        while swept < want:
            swept += step
        if not (swept * 1024 >= 2 * fr or swept >= top):
            return f'MemFree {fr} KiB: the probe sweeps {swept} MiB, short of twice MemFree ({2 * fr} KiB)'
    return None


def main():
    rows = load_rows()
    total = len(CASES) + 4
    good = 0
    if rows is None:
        print('FAIL rows-selftest: tests/mpx6-eager.d/rows.py is not there (the rows are not written yet)')
        print(f'rows-selftest: 0 of {total}')
        return 1
    for name, kind, text, rc, want in CASES:
        got = rows.check_pax(text, rc, 'case') if kind == 'pax' else rows.check_linux(text, 'case')
        verdicts = {}
        for status, row, _msg in got:
            if status in ('PASS', 'FAIL'):
                verdicts[row] = verdicts.get(row, True) and status == 'PASS'
        texts = {}
        for status, row, msg in got:
            texts[row] = texts.get(row, '') + ' ' + msg
        bad = []
        for r, w in want.items():
            w, must, mustnot = w if isinstance(w, tuple) else (w, None, None)
            if verdicts.get(r) is not w:
                bad.append(f'{r} {"PASS" if verdicts.get(r) else "FAIL" if r in verdicts else "absent"}, wanted '
                           f'{"PASS" if w else "FAIL"}')
            elif must and must not in texts.get(r, ''):
                bad.append(f'{r} does not say {must!r}')
            elif mustnot and mustnot in texts.get(r, ''):
                bad.append(f'{r} says {mustnot!r}')
        if bad:
            print(f'FAIL {name}: ' + '; '.join(bad))
        else:
            print(f'ok {name}')
            good += 1
    # The run list the driver writes is the one the rows read.
    if rows.wanted() == [rows.key_of(r, f) for r, f in [(f['_row'], f) for _k, f in rows.parse(linux(G))]]:
        print('ok the synthetic transcript is the run list, row for row')
        good += 1
    else:
        print('FAIL the synthetic transcript is the run list, row for row')
    # The printed families: each `~` line names its row; the unmap's walks summed by kind.
    tl = rows.tilde_lines(rows.parse(pax(G)), rows.parse(linux(LG)), 'native bios')
    names = {l.split()[0].lstrip('~') for l in tl}
    want = {'E-WALKS-UNMAP', 'E-INVLPG-UNMAP', 'E-WALKS-MAP', 'E-SCAN-MAP', 'E-FRAMES-MAP', 'E-TABLES', 'E-CYCLES'}
    if names >= want and all(l.startswith('~') for l in tl):
        print('ok the printed families')
        good += 1
    else:
        print(f'FAIL the printed families: {sorted(want - names)} missing')
    # the base's unmap (three walks a page), as the printed family sums it
    tlb = rows.tilde_lines(rows.parse(pax(green(unmapbase=True))), rows.parse(linux(LG)), 'native bios')
    walk = [l for l in tlb if l.startswith('~E-WALKS-UNMAP') and 'op=unmap:' in l]
    if walk and ': 769 (' in walk[0] and 'next_leaf=257' in walk[0]:
        print('ok the unmap walks summed by kind')
        good += 1
    else:
        print(f'FAIL the unmap walks summed by kind: {walk}')
    # The probe's sweep target, read from its source (it runs only inside PAX): whatever MemFree reads, the 4 MiB
    # chunks it sweeps reach twice MemFree, or the cap. Its first form floored MemFree to whole MiB first.
    why = sweep_short()
    if why:
        print(f'FAIL the probe sweeps twice MemFree: {why}')
    else:
        print('ok the probe sweeps twice MemFree')
        good += 1
    print(f'rows-selftest: {good} of {total}')
    return 0 if good == total else 1


if __name__ == '__main__':
    sys.exit(main())
