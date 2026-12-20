#!/usr/bin/env python3
"""rows.py's own proof (tests/mpx6-vm): synthetic transcripts in the probe's and the kernel's shapes, each with the
rows it must pass and the rows it must fail by name. No QEMU, no kernel: the parsing and the arithmetic only.

  python3 -I tests/mpx6-vm.d/rows-selftest.py

Every case prints `ok <case>` or `FAIL <case>: <why>`; the last line is `rows-selftest: N of M`, and the exit
status is 0 only when every case held. The last cases build the front's output tree and read it through rows.run: a
leg with neither a transcript nor the front's skip marker did not run, and fails V2; so does a run in which no PAX leg
was read at all. VM-EXEC-FRAMES is read against the images' own pages (rows.image_cost of an ELF's PT_LOAD
segments): the cases give each transcript the images it ran, as synthetic ELF headers.
"""
import importlib.util
import pathlib
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent


def load_rows():
    p = HERE / 'rows.py'
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location('mpx6_vm_rows', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# The lines a green probe prints, in the run list's order (the PAX shape: trunk's counts, read on the Mac, for the
# rows trunk had; the stack rows, the promise and MemAvailable as a kernel that charges an exec's stack and backs it
# at first touch prints them).
# The kernel's log line for each of the remapstack row's three refused calls (kernel/user's refusal_line).
REMAP_NAMED = ['user: vmprobe pid 41 syscall 25: refused: mremap of a stack (its untouched pages are promised; a moved '
               'or grown stack\'s would not be), -12'] * 3
PAX_GREEN = [
    'VM base memfree_kib=1486504 memavail_kib=1485484 rss_kib=1148 minflt=0',
    'VM zero stack_kib=1019 stack_nonzero=0 bss_kib=8 bss_nonzero=0',
    'VM touch mib=64 kind=eager map_drop_kib=65672 touch_drop_kib=0 unmap_back_kib=65536 map_minflt=0 '
    'touch_minflt=0 map_cycles=393903000 touch_cycles=3595000',
    'VM touch mib=64 kind=nores map_drop_kib=0 touch_drop_kib=65672 unmap_back_kib=65536 map_minflt=0 '
    'touch_minflt=0 map_cycles=205198000 touch_cycles=435092000',
    'VM fork mib=0 n=5 child_drop_kib=1148 child_minflt=0 child_rss_kib=1148 cycles_min=13742000 cycles_mean=14760600',
    'VM fork mib=16 n=5 child_drop_kib=17572 child_minflt=0 child_rss_kib=17532 cycles_min=80999000 cycles_mean=85290800',
    'VM fork mib=64 n=3 child_drop_kib=66820 child_minflt=0 child_rss_kib=66684 cycles_min=299713000 cycles_mean=300752333',
    'VM fork mib=256 n=2 child_drop_kib=263812 child_minflt=0 child_rss_kib=263292 cycles_min=1147508000 cycles_mean=1153490000',
    'VM exec image=vmprobe n=5 child_drop_kib=128 child_rss_kib=1052 child_promised_kib=2040 cycles_min=33443000 cycles_mean=34384200',
    'VM exec image=vp1 n=3 child_drop_kib=1152 child_rss_kib=2076 child_promised_kib=2040 cycles_min=40731000 cycles_mean=41040000',
    'VM exec image=vp4 n=3 child_drop_kib=4232 child_rss_kib=5156 child_promised_kib=2040 cycles_min=57206000 cycles_mean=59666666',
    'VM exec image=vp16 n=2 child_drop_kib=16544 child_rss_kib=17468 child_promised_kib=2040 cycles_min=137608000 cycles_mean=138822500',
    'VM faults kib=0 n=3 stack_drop_kib=0 stack_minflt=0 touch_cycles=1000',
    'VM faults kib=64 n=3 stack_drop_kib=0 stack_minflt=0 touch_cycles=61000',
    'VM churn kib=64 n=3000 refused=0 errno=0 memfree_drift_kib=384 rss_kib=1148',
    'VM stacks kib=8192 n=400 refused=0 errno=0 eager=0 memfree_drift_kib=1620 rss_kib=1148',
    'VM deepstack dig_status=11 dig_levels=260 dig_pages=256 alt_status=768 si_code=1 touch_kib=1020 '
    'promised_kib=1020 touch_cycles=2600000 alt_pages=256',
    'VM farstack near_status=0 near_drop_kib=4 far_status=11',
    'VM forkstack settid_ok=1 pages0=4 pages1=10 d0_kib=148 d1_kib=172 qrise_kib=984 added=8 c_mdrop_kib=32 '
    'c_qdrop_kib=32 qback_kib=0 c_wait=0 p_wait=0 outer_qback_kib=0',
    'VM vforkstack added=14 mdrop_kib=56 qdrop_kib=56 marks_ok=1 c_wait=0 p_wait=0 cut=0 cut_mdrop_kib=0 '
    'cut_qback_kib=4',
] + REMAP_NAMED + [
    'VM remapstack low_grow=-12 low_shrink=-12 touched_grow=-12 mdrop_kib=0 qdrop_kib=0 p_wait=0',
    'VM unmapcost kib=64 n=1000 r1_mib=8 r2_mib=128 refused=0 errno=0 r1_cycles=21000 r2_cycles=21900 ratio_x100=104',
    'VM waitcost n=20000 invariant=1 refused=0 timed_cycles=2500 untimed_cycles=2100 delta_cycles=400',
    'VM base memfree_kib=1486504 memavail_kib=1485484 rss_kib=1148 minflt=0',
]
# The Linux shape: the same rows, Linux's counts (a guest on the same emulator).
LINUX_GREEN = [
    'VM base memfree_kib=1429128 memavail_kib=2516004 rss_kib=36 minflt=8',
    'VM zero stack_kib=1019 stack_nonzero=0 bss_kib=8 bss_nonzero=0',
    'VM touch mib=64 kind=eager map_drop_kib=0 touch_drop_kib=64228 unmap_back_kib=8008 map_minflt=1 '
    'touch_minflt=16384 map_cycles=325000 touch_cycles=389363000',
    'VM touch mib=64 kind=nores map_drop_kib=0 touch_drop_kib=7788 unmap_back_kib=0 map_minflt=1 '
    'touch_minflt=16384 map_cycles=51000 touch_cycles=321062000',
    'VM fork mib=0 n=5 child_drop_kib=0 child_minflt=5 child_rss_kib=28 cycles_min=1472000 cycles_mean=1852000',
    'VM fork mib=16 n=5 child_drop_kib=0 child_minflt=6 child_rss_kib=16420 cycles_min=4000000 cycles_mean=4335200',
    'VM fork mib=64 n=3 child_drop_kib=0 child_minflt=5 child_rss_kib=65564 cycles_min=12316000 cycles_mean=12610666',
    'VM fork mib=256 n=2 child_drop_kib=0 child_minflt=6 child_rss_kib=262176 cycles_min=41603000 cycles_mean=42506500',
    'VM exec image=vmprobe n=5 child_drop_kib=0 child_rss_kib=28 child_promised_kib=-1086876 cycles_min=2016000 cycles_mean=2399000',
    'VM exec image=vp1 n=3 child_drop_kib=0 child_rss_kib=28 child_promised_kib=-1086876 cycles_min=2617000 cycles_mean=2869666',
    'VM exec image=vp4 n=3 child_drop_kib=0 child_rss_kib=28 child_promised_kib=-1086876 cycles_min=2020000 cycles_mean=2317000',
    'VM exec image=vp16 n=2 child_drop_kib=0 child_rss_kib=28 child_promised_kib=-1086876 cycles_min=2054000 cycles_mean=2078000',
    'VM faults kib=0 n=3 stack_drop_kib=0 stack_minflt=0 touch_cycles=900',
    'VM faults kib=64 n=3 stack_drop_kib=64 stack_minflt=16 touch_cycles=31000',
    'VM churn kib=64 n=3000 refused=0 errno=0 memfree_drift_kib=-16664 rss_kib=36',
    'VM stacks kib=8192 n=400 refused=0 errno=0 eager=0 memfree_drift_kib=0 rss_kib=36',
    'VM deepstack dig_status=11 dig_levels=259 dig_pages=256 alt_status=768 si_code=1 touch_kib=1016 '
    'promised_kib=-1086876 touch_cycles=5200000 alt_pages=256',
    'VM farstack near_status=0 near_drop_kib=8 far_status=11',
    'VM forkstack settid_ok=1 pages0=4 pages1=10 d0_kib=0 d1_kib=0 qrise_kib=0 added=8 c_mdrop_kib=0 '
    'c_qdrop_kib=0 qback_kib=0 c_wait=0 p_wait=0 outer_qback_kib=0',
    'VM vforkstack added=14 mdrop_kib=0 qdrop_kib=0 marks_ok=1 c_wait=0 p_wait=0 cut=0 cut_mdrop_kib=0 cut_qback_kib=0',
    'VM remapstack low_grow=-14 low_shrink=-14 touched_grow=-12 mdrop_kib=0 qdrop_kib=0 p_wait=0',
    'VM unmapcost kib=64 n=1000 r1_mib=8 r2_mib=128 refused=0 errno=0 r1_cycles=9000 r2_cycles=9100 ratio_x100=101',
    'VM waitcost n=20000 invariant=1 refused=0 timed_cycles=900 untimed_cycles=700 delta_cycles=200',
    'VM base memfree_kib=1293052 memavail_kib=2380120 rss_kib=36 minflt=8',
]
# The probes' images as tools/mkvmprobe built them for the counts above: (pages, page tables) of their PT_LOAD
# segments. vmprobe's three segments as linked; vp1, vp4 and vp16 one segment each of the same reach.
BASE_COSTS = {'vmprobe': (7, 1), 'vp1': (263, 1), 'vp4': (1031, 3), 'vp16': (4103, 9)}
LOADS = {'vmprobe': [(0x200000, 0x358), (0x201360, 0x2982), (0x204cf0, 0x2210)],
         'vp1': [(0x200000, 263 * 4096)], 'vp4': [(0x200000, 1031 * 4096)], 'vp16': [(0x200000, 4103 * 4096)]}


def elf(loads, extra=()):
    """A 64-bit little-endian ELF header and program headers: a PT_LOAD for each (vaddr, memsz), then `extra`
    (type, vaddr, memsz) entries of other types. No sections, no bytes: what rows.image_cost reads."""
    ph = [(1, va, sz) for va, sz in loads] + list(extra)
    head = b'\x7fELF' + bytes([2, 1, 1, 0]) + bytes(8)
    head += struct.pack('<HHIQQQIHHHHHH', 2, 62, 1, 0x200000, 64, 0, 0, 64, 56, len(ph), 64, 0, 0)
    for t, va, sz in ph:
        head += struct.pack('<IIQQQQQQ', t, 4, 0, va, va, sz, sz, 4096)
    return head


def with_costs(costs, more_pages):
    return {k: (p + more_pages, t) for k, (p, t) in costs.items()}


KERNEL_TAIL = ['user: frames free 371914 before, 371627 with 1 processes, 371914 after',
               'PAX: init /bin/vmprobe ended with status 0; nothing left to run', 'halt']


# The commit boot (a 256 MiB guest of its own, PAX only): its run list's lines as the charged stack prints them. The
# promise at the refusal is the waiting child's 255 pages and the row's own (250: it touched six), less the three
# frames the read left; MemAvailable then is those three.
COMMIT_GREEN = [
    'VM base memfree_kib=241000 memavail_kib=239980 rss_kib=1148 minflt=0',
    'VM commit exec_avail_kib=980 exec_errno=-12 exec_wait=0 exec_dfree_kib=0 exec_davail_kib=0 await_exec=1 '
    'refusal_errno=-12 holes=20 refusal_free_kib=2032 refusal_avail_kib=12 again_errno=-12 await_wait=0',
    'VM base memfree_kib=241000 memavail_kib=239980 rss_kib=1148 minflt=0',
]


def pax(lines, tail=None):
    """A PAX serial transcript: the kernel's lines interleaved as a boot prints them."""
    out = ['kernel: 9e8681be6be1aaa20e2f56945ef4eb5c9adfd87f sha256 0 bytes']
    for l in lines:
        out.append('user: exec pid 1 cr3 0x1 entry 0x2 rsp 0x3 argc 2 envc 4, 3 PT_LOAD: 0x200000-0x2003e5 r--')
        out.append(l)
        out.append('user: frames free 371914 before, 371627 with 1 processes, 371914 after')
    return '\r\n'.join(out + (KERNEL_TAIL if tail is None else tail)) + '\r\n'


def drop(lines, prefix):
    return [l for l in lines if not l.startswith(prefix)]


def swap(lines, old, new):
    return [l.replace(old, new) for l in lines]


CASES = [
    # (name, kind, transcript, rc, {row: True for PASS, False for FAIL})
    ('pax green', 'pax', pax(PAX_GREEN), '0', {'V2': True, 'VM-FRAMES-EXACT': True, 'VM-EXEC-FRAMES': True}),
    # VM-EXEC-FRAMES holds each image's start exactly: one frame either way is red, and so is the count of a stack
    # backed in full at the call (trunk's: the whole 1 MiB, 1,020 KiB more).
    ('pax: an exec one frame over (vmprobe)', 'pax', pax(swap(PAX_GREEN, 'image=vmprobe n=5 child_drop_kib=128',
                                                         'image=vmprobe n=5 child_drop_kib=132')), '0',
     {'V2': True, 'VM-EXEC-FRAMES': False}),
    ('pax: an exec one frame under (vp16)', 'pax', pax(swap(PAX_GREEN, 'child_drop_kib=16544', 'child_drop_kib=16540')),
     '0', {'V2': True, 'VM-EXEC-FRAMES': False}),
    ('pax: an exec row missing', 'pax', pax(drop(PAX_GREEN, 'VM exec image=vp4')), '0',
     {'V2': False, 'VM-EXEC-FRAMES': False}),
    ('pax: the stack backed in full at exec (1,148 KiB)', 'pax',
     pax(swap(PAX_GREEN, 'image=vmprobe n=5 child_drop_kib=128', 'image=vmprobe n=5 child_drop_kib=1148')), '0',
     {'V2': True, 'VM-EXEC-FRAMES': False}),
    ('pax: a row missing (the plant rowdrop)', 'pax', pax(drop(PAX_GREEN, 'VM stacks')), '0',
     {'V2': False, 'VM-FRAMES-EXACT': True}),
    ('pax: a row twice', 'pax', pax(PAX_GREEN + [PAX_GREEN[11]]), '0', {'V2': False}),
    ('pax: a field missing', 'pax', pax(swap(PAX_GREEN, ' child_drop_kib=66820', '')), '0', {'V2': False}),
    ('pax: a field not a number', 'pax', pax(swap(PAX_GREEN, 'child_drop_kib=1148 child_minflt', 'child_drop_kib=x child_minflt')),
     '0', {'V2': False}),
    ('pax: init did not end with status 0', 'pax',
     pax(PAX_GREEN, tail=['PAX: init /bin/vmprobe ended with status 1; nothing left to run', 'halt']), '0', {'V2': False}),
    ('pax: not halted', 'pax', pax(PAX_GREEN), '1', {'V2': False}),
    ('pax: MemFree moved between the base rows', 'pax',
     pax(PAX_GREEN[:-1] + ['VM base memfree_kib=1486400 memavail_kib=1485380 rss_kib=1148 minflt=0']), '0',
     {'V2': True, 'VM-FRAMES-EXACT': False}),
    ('pax: a refused row', 'pax', pax(swap(PAX_GREEN, 'VM fork mib=256 n=2 child_drop_kib',
                                         'VM fork mib=256 n=2 refused=1 child_drop_kib')), '0', {'V2': False}),
    # The exec counts follow the images' own pages: a probe four pages larger takes 16 KiB more an exec, and is green
    # there; the same transcript read against the smaller probe is red, and so is the larger probe with today's
    # counts. An image whose pages were not read (absent, not an ELF) is red by name.
    ('pax: the probe four pages larger, each exec 16 KiB more', 'pax',
     pax(swap(swap(swap(swap(PAX_GREEN, 'child_drop_kib=128 child_rss', 'child_drop_kib=144 child_rss'),
                         'child_drop_kib=1152', 'child_drop_kib=1168'), 'child_drop_kib=4232', 'child_drop_kib=4248'),
              'child_drop_kib=16544', 'child_drop_kib=16560')), '0',
     {'V2': True, 'VM-EXEC-FRAMES': True}, with_costs(BASE_COSTS, 4)),
    ('pax: the probe four pages larger, read against the smaller one', 'pax',
     pax(swap(swap(swap(swap(PAX_GREEN, 'child_drop_kib=128 child_rss', 'child_drop_kib=144 child_rss'),
                         'child_drop_kib=1152', 'child_drop_kib=1168'), 'child_drop_kib=4232', 'child_drop_kib=4248'),
              'child_drop_kib=16544', 'child_drop_kib=16560')), '0', {'V2': True, 'VM-EXEC-FRAMES': False}),
    ('pax: the probe four pages larger, the exec counts not', 'pax', pax(PAX_GREEN), '0',
     {'V2': True, 'VM-EXEC-FRAMES': False}, with_costs(BASE_COSTS, 4)),
    ('pax: an image not read', 'pax', pax(PAX_GREEN), '0', {'V2': True, 'VM-EXEC-FRAMES': False},
     {k: v for k, v in BASE_COSTS.items() if k != 'vp4'}),
    # The stack rows (the kernel that charges an exec's stack and backs it at first touch). Each red case is one
    # figure a kernel would print if that were wrong; the first four are trunk's (the stack backed at exec).
    ('pax: the stack rows green', 'pax', pax(PAX_GREEN), '0',
     {'STACK-DEEP': True, 'STACK-FAR': True, 'STACK-FORK': True, 'STACK-VFORK': True, 'VM-ZERO-START': True}),
    ('pax: the stack backed at exec: nothing for the touches to take', 'pax',
     pax(swap(PAX_GREEN, 'touch_kib=1020 promised_kib=1020', 'touch_kib=0 promised_kib=0')), '0',
     {'V2': True, 'STACK-DEEP': False}),
    ('pax: the stack backed at exec: the far touch took nothing', 'pax',
     pax(swap(PAX_GREEN, 'near_drop_kib=4', 'near_drop_kib=0')), '0', {'V2': True, 'STACK-FAR': False}),
    ('pax: the stack backed at exec: a fork copies it all and promises nothing', 'pax',
     pax(swap(swap(swap(PAX_GREEN, 'd1_kib=172 qrise_kib=984', 'd1_kib=148 qrise_kib=0'),
                   'c_mdrop_kib=32', 'c_mdrop_kib=0'), 'c_qdrop_kib=32', 'c_qdrop_kib=0')), '0',
     {'V2': True, 'STACK-FORK': False}),
    ('pax: the stack backed at exec: a vfork child\'s pages took nothing', 'pax',
     pax(swap(PAX_GREEN, 'mdrop_kib=56 qdrop_kib=56', 'mdrop_kib=0 qdrop_kib=0')), '0',
     {'V2': True, 'STACK-VFORK': False}),
    ('pax: the recursing child not killed', 'pax', pax(swap(PAX_GREEN, 'dig_status=11', 'dig_status=0')), '0',
     {'STACK-DEEP': False}),
    ('pax: the recursing child with a core bit', 'pax', pax(swap(PAX_GREEN, 'dig_status=11', 'dig_status=139')), '0',
     {'STACK-DEEP': False}),
    ('pax: the stack ended a page short of the reach', 'pax', pax(swap(PAX_GREEN, 'dig_pages=256', 'dig_pages=255')),
     '0', {'STACK-DEEP': False}),
    ('pax: the stack ran past the reach', 'pax', pax(swap(PAX_GREEN, 'alt_pages=256', 'alt_pages=257')), '0',
     {'STACK-DEEP': False}),
    ('pax: the handler on the alternate stack did not run', 'pax',
     pax(swap(PAX_GREEN, 'alt_status=768', 'alt_status=11')), '0', {'STACK-DEEP': False}),
    ('pax: the overflow named SEGV_ACCERR', 'pax', pax(swap(PAX_GREEN, 'si_code=1 ', 'si_code=2 ')), '0',
     {'STACK-DEEP': False}),
    ('pax: the touches took a page more than the stack', 'pax', pax(swap(PAX_GREEN, 'touch_kib=1020', 'touch_kib=1024')),
     '0', {'STACK-DEEP': False}),
    ('pax: a touch past the reach answered', 'pax', pax(swap(PAX_GREEN, 'far_status=11', 'far_status=0')), '0',
     {'STACK-FAR': False}),
    ('pax: the far touch took a page table too', 'pax', pax(swap(PAX_GREEN, 'near_drop_kib=4', 'near_drop_kib=8')), '0',
     {'STACK-FAR': False}),
    ('pax: the far touch refused', 'pax', pax(swap(PAX_GREEN, 'near_status=0 near_drop_kib=4', 'near_status=11 near_drop_kib=-1')),
     '0', {'STACK-FAR': False}),
    ('pax: the tid not written into the untouched page', 'pax', pax(swap(PAX_GREEN, 'settid_ok=1', 'settid_ok=0')), '0',
     {'STACK-FORK': False}),
    ('pax: a fork promised the parent\'s whole stack', 'pax', pax(swap(PAX_GREEN, 'qrise_kib=984', 'qrise_kib=1020')),
     '0', {'STACK-FORK': False}),
    ('pax: a fork copied a page the parent never touched', 'pax', pax(swap(PAX_GREEN, 'd1_kib=172', 'd1_kib=176')),
     '0', {'STACK-FORK': False}),
    ('pax: the child\'s touches backed without its promise', 'pax', pax(swap(PAX_GREEN, 'c_qdrop_kib=32', 'c_qdrop_kib=0')),
     '0', {'STACK-FORK': False}),
    ('pax: the child\'s promise not given back at its reap', 'pax', pax(swap(PAX_GREEN, 'qback_kib=0', 'qback_kib=952')),
     '0', {'STACK-FORK': False}),
    ('pax: the forking process\'s promise not given back', 'pax',
     pax(swap(PAX_GREEN, 'outer_qback_kib=0', 'outer_qback_kib=1020')), '0', {'STACK-FORK': False}),
    ('pax: the fork row\'s child ended badly', 'pax', pax(swap(PAX_GREEN, 'c_qdrop_kib=32 qback_kib=0 c_wait=0',
                                                                'c_qdrop_kib=32 qback_kib=0 c_wait=11')), '0',
     {'STACK-FORK': False}),
    ('pax: a vfork child\'s pages without its bytes', 'pax', pax(swap(PAX_GREEN, 'marks_ok=1', 'marks_ok=0')), '0',
     {'STACK-VFORK': False}),
    ('pax: a vfork child\'s pages took frames and no promise', 'pax',
     pax(swap(PAX_GREEN, 'mdrop_kib=56 qdrop_kib=56', 'mdrop_kib=56 qdrop_kib=0')), '0', {'STACK-VFORK': False}),
    ('pax: a vfork child that added no page', 'pax',
     pax(swap(PAX_GREEN, 'added=14 mdrop_kib=56 qdrop_kib=56', 'added=0 mdrop_kib=0 qdrop_kib=0')), '0',
     {'STACK-VFORK': False}),
    ('pax: a vfork child\'s munmap of its parent\'s stack refused', 'pax', pax(swap(PAX_GREEN, 'cut=0 ', 'cut=-12 ')),
     '0', {'STACK-VFORK': False}),
    ('pax: the vfork child\'s cut took a frame', 'pax', pax(swap(PAX_GREEN, 'cut_mdrop_kib=0', 'cut_mdrop_kib=4')),
     '0', {'STACK-VFORK': False}),
    ('pax: the vfork child\'s cut kept its page\'s promise', 'pax',
     pax(swap(PAX_GREEN, 'cut_qback_kib=4', 'cut_qback_kib=0')), '0', {'STACK-VFORK': False}),
    ('pax: the vfork child\'s cut gave its page\'s promise back twice', 'pax',
     pax(swap(PAX_GREEN, 'cut_qback_kib=4', 'cut_qback_kib=8')), '0', {'STACK-VFORK': False}),
    ('pax: an mremap of the stack applied', 'pax',
     pax(swap(PAX_GREEN, 'low_shrink=-12', 'low_shrink=140737487302656')), '0', {'STACK-REMAP': False}),
    ('pax: the stack\'s mremap refused, its name absent', 'pax',
     pax([l for l in PAX_GREEN if l not in REMAP_NAMED]), '0', {'STACK-REMAP': False}),
    ('pax: the stack\'s mremap named twice of three', 'pax', pax(PAX_GREEN[:PAX_GREEN.index(REMAP_NAMED[0])]
     + PAX_GREEN[PAX_GREEN.index(REMAP_NAMED[0]) + 1:]), '0', {'STACK-REMAP': False}),
    ('pax: a refused mremap moved MemFree', 'pax', pax(swap(PAX_GREEN, 'touched_grow=-12 mdrop_kib=0',
                                                              'touched_grow=-12 mdrop_kib=4')), '0',
     {'STACK-REMAP': False}),
    ('pax: a refused mremap gave a promise back', 'pax', pax(swap(PAX_GREEN, 'mdrop_kib=0 qdrop_kib=0 p_wait=0',
                                                                   'mdrop_kib=0 qdrop_kib=4 p_wait=0')), '0',
     {'STACK-REMAP': False}),
    ('pax: the touched page\'s mremap answered otherwise', 'pax',
     pax(swap(PAX_GREEN, 'touched_grow=-12', 'touched_grow=-14')), '0', {'STACK-REMAP': False}),
    ('pax: the remap row missing', 'pax', pax(drop(PAX_GREEN, 'VM remapstack')), '0',
     {'STACK-REMAP': False, 'V2': False}),
    ('pax: the vfork row without the cut\'s answer', 'pax',
     pax(swap(PAX_GREEN, ' cut=0 cut_mdrop_kib=0 cut_qback_kib=4', '')), '0', {'STACK-VFORK': False}),
    ('pax: a stack byte not zero', 'pax', pax(swap(PAX_GREEN, 'stack_nonzero=0', 'stack_nonzero=3')), '0',
     {'VM-ZERO-START': False}),
    ('pax: a bss byte not zero', 'pax', pax(swap(PAX_GREEN, 'bss_nonzero=0', 'bss_nonzero=1')), '0',
     {'VM-ZERO-START': False}),
    ('pax: the zero scan short of the reach', 'pax', pax(swap(PAX_GREEN, 'stack_kib=1019', 'stack_kib=12')), '0',
     {'VM-ZERO-START': False}),
    ('pax: the deep row missing', 'pax', pax(drop(PAX_GREEN, 'VM deepstack')), '0', {'V2': False, 'STACK-DEEP': False}),
    ('pax: the wait cost row missing', 'pax', pax(drop(PAX_GREEN, 'VM waitcost')), '0', {'V2': False}),
    ('pax: a wait cost call not answered -EAGAIN', 'pax', pax(swap(PAX_GREEN, 'invariant=1 refused=0', 'invariant=1 refused=3')),
     '0', {'V2': False}),
    ('linux green', 'linux', '\n'.join(LINUX_GREEN) + '\n', None, {'V1': True}),
    ('linux: a row missing', 'linux', '\n'.join(drop(LINUX_GREEN, 'VM exec image=vp4')) + '\n', None, {'V1': False}),
]


# The legs as the front leaves them: IMAGES/TIER/vm-LEG.serial.log with .rc beside it, or vm-LEG.skip (its reason)
# for a leg the front did not boot (UEFI with no OVMF). (name, the rows that must FAIL, {leg: ran|skipped|absent},
# whether a SKIP V2 line must name the reason)
LEGS_CASES = [
    ('both legs ran', set(), {'bios': 'ran', 'uefi': 'ran'}, False),
    ('a leg with no transcript and no skip', {'V2'}, {'bios': 'ran', 'uefi': 'absent'}, False),
    ('a leg the front skipped', set(), {'bios': 'ran', 'uefi': 'skipped'}, True),
    ('every leg skipped: no PAX leg read', {'V2'}, {'bios': 'skipped', 'uefi': 'skipped'}, False),
    ('a leg whose commit boot did not run', {'V2'}, {'bios': 'ran', 'uefi': 'commit absent'}, False),
]


def legs_case(rows, name, want, legs, skip_named):
    run = getattr(rows, 'run', None)
    if run is None:
        return f'rows.py has no run(IMAGES, TIERS, LEGS)'
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / 'linux-before.txt').write_text('\n'.join(LINUX_GREEN) + '\n')
        (d / 'linux-after.txt').write_text('\n'.join(LINUX_GREEN) + '\n')
        (d / 'bin').mkdir()
        for img, loads in LOADS.items():
            (d / 'bin' / img).write_bytes(elf(loads))
        (d / 'native').mkdir()
        for leg, how in legs.items():
            for boot, lines in (('vm', PAX_GREEN), ('vm-commit', COMMIT_GREEN)):
                if how == 'ran':
                    (d / 'native' / f'{boot}-{leg}.serial.log').write_text(pax(lines))
                    (d / 'native' / f'{boot}-{leg}.serial.log.rc').write_text('0\n')
                elif how == 'skipped':
                    (d / 'native' / f'{boot}-{leg}.skip').write_text('no OVMF\n')
                elif how == 'commit absent' and boot == 'vm':
                    (d / 'native' / f'{boot}-{leg}.serial.log').write_text(pax(lines))
                    (d / 'native' / f'{boot}-{leg}.serial.log.rc').write_text('0\n')
        results = run(d, ['native'], list(legs))
    failed = {row for status, row, _m in results if status == 'FAIL'}
    why = []
    if failed != want:
        why.append(f'FAIL rows {sorted(failed)}, wanted {sorted(want)}')
    if skip_named and not any(s == 'SKIP' and row == 'V2' and 'no OVMF' in m for s, row, m in results):
        why.append('no SKIP V2 line naming the reason')
    return '; '.join(why)


# STACK-COMMIT (rows.check_commit), each red case one figure wrong: (name, transcript, rc, {row: want}). The first
# two are trunk's kernel (no promise: the refusal comes with nothing held back) and the plant that backs a promised
# page through the floor (the waiting child killed at its first touch).
COMMIT_CASES = [
    ('commit green', pax(COMMIT_GREEN), '0', {'V2': True, 'STACK-COMMIT': True}),
    ('commit: no promise held at the refusal (trunk\'s kernel)', pax(swap(COMMIT_GREEN, 'refusal_free_kib=2032',
                                                                         'refusal_free_kib=12')), '0',
     {'V2': True, 'STACK-COMMIT': False}),
    ('commit: the waiting child killed at a touch (the plant)', pax(swap(COMMIT_GREEN, 'await_wait=0', 'await_wait=11')),
     '0', {'V2': True, 'STACK-COMMIT': False}),
    ('commit: the exec went through under the floor', pax(swap(COMMIT_GREEN, 'exec_errno=-12', 'exec_errno=1')), '0',
     {'STACK-COMMIT': False}),
    ('commit: the exec killed its caller', pax(swap(COMMIT_GREEN, 'exec_wait=0', 'exec_wait=11')), '0',
     {'STACK-COMMIT': False}),
    ('commit: the refused exec kept a frame', pax(swap(COMMIT_GREEN, 'exec_dfree_kib=0', 'exec_dfree_kib=4')), '0',
     {'STACK-COMMIT': False}),
    ('commit: the refused exec kept a promise', pax(swap(COMMIT_GREEN, 'exec_davail_kib=0', 'exec_davail_kib=1024')),
     '0', {'STACK-COMMIT': False}),
    ('commit: the exec asked with a megabyte available', pax(swap(COMMIT_GREEN, 'exec_avail_kib=980',
                                                                  'exec_avail_kib=1100')), '0', {'STACK-COMMIT': False}),
    ('commit: the waiting child\'s exec refused', pax(swap(COMMIT_GREEN, 'await_exec=1', 'await_exec=-12')), '0',
     {'STACK-COMMIT': False}),
    ('commit: nothing refused', pax(swap(COMMIT_GREEN, 'refusal_errno=-12', 'refusal_errno=0')), '0',
     {'STACK-COMMIT': False}),
    ('commit: the refusal not at the floor', pax(swap(COMMIT_GREEN, 'refusal_avail_kib=12', 'refusal_avail_kib=900')),
     '0', {'STACK-COMMIT': False}),
    ('commit: one more map after the refusal went through', pax(swap(COMMIT_GREEN, 'again_errno=-12', 'again_errno=0')),
     '0', {'STACK-COMMIT': False}),
    ('commit: MemAvailable not back at the end', pax(COMMIT_GREEN[:-1] + [
        'VM base memfree_kib=241000 memavail_kib=238960 rss_kib=1148 minflt=0']), '0', {'STACK-COMMIT': False}),
    ('commit: MemFree not back at the end', pax(COMMIT_GREEN[:-1] + [
        'VM base memfree_kib=240996 memavail_kib=239976 rss_kib=1148 minflt=0']), '0', {'STACK-COMMIT': False}),
    ('commit: the commit row missing', pax(drop(COMMIT_GREEN, 'VM commit')), '0', {'V2': False, 'STACK-COMMIT': False}),
    ('commit: the boot not halted', pax(COMMIT_GREEN), '1', {'V2': False}),
]

# A commit boot cut short says why by name (rows.check_commit with qemu-halt's reason): (name, transcript, rc, the
# reason qemu-halt gave or None, the row, the words its FAIL line must carry). The probe says each step where memory
# is still free (`vmprobe: commit step N: ...`), and its watchdog says when it ended the row.
STEPS = ['vmprobe: commit step 1: eager maps to under 1 MiB available, then an exec',
         'vmprobe: commit step 2: a child exec\'d to wait', 'vmprobe: commit step 3: eager maps to the floor']
HUNG = 'qemu-halt: NOT HALTED: no line matching /halt|PANIC .*/ within 600s'
COMMIT_NAMED = [
    ('commit named: the boot did not halt in its time', pax(COMMIT_GREEN[:1] + STEPS, tail=[]), '1', HUNG, 'V2',
     ['within 600s']),
    ('commit named: the row cut short at the floor, the boot hung', pax(COMMIT_GREEN[:1] + STEPS, tail=[]), '1', HUNG,
     'STACK-COMMIT', ['step 3', 'within 600s']),
    ('commit named: the watchdog ended the row', pax(COMMIT_GREEN[:1] + STEPS + [
        'vmprobe: commit: the watchdog ended the row: it had not ended within its limit'] + COMMIT_GREEN[2:]), '0', None,
     'STACK-COMMIT', ['step 3', 'watchdog']),
    ('commit named: the probe killed before its first step', pax(COMMIT_GREEN[:1] + COMMIT_GREEN[2:]), '0', None,
     'STACK-COMMIT', ['no step']),
    ('commit named: the kernel panicked at the floor', pax(COMMIT_GREEN[:1] + STEPS, tail=[
        'PANIC frames: a promised frame with nothing promised']), '0', None, 'STACK-COMMIT',
     ['step 3', 'PANIC frames: a promised frame with nothing promised']),
]

# The answers the stack rows compare with Linux's (rows.check_versus): (name, PAX lines, Linux lines, {row: want}).
# Linux's figures that are not answers (its MemFree, its promise) are printed, never compared.
STACK_ROWS = ('STACK-DEEP', 'STACK-FAR', 'STACK-FORK', 'STACK-VFORK', 'STACK-REMAP', 'VM-ZERO-START')
VERSUS_CASES = [
    ('versus: the answers equal', PAX_GREEN, LINUX_GREEN, {r: True for r in STACK_ROWS}),
    ('versus: Linux named the overflow otherwise', PAX_GREEN, swap(LINUX_GREEN, 'si_code=1 ', 'si_code=2 '),
     {'STACK-DEEP': False, 'STACK-FAR': True}),
    ('versus: Linux did not kill the recursing child', PAX_GREEN, swap(LINUX_GREEN, 'dig_status=11', 'dig_status=0'),
     {'STACK-DEEP': False}),
    ('versus: Linux wrote a core (the signal is the answer)', PAX_GREEN,
     swap(LINUX_GREEN, 'dig_status=11', 'dig_status=139'), {'STACK-DEEP': True}),
    ('versus: Linux answered the touch past the reach', PAX_GREEN, swap(LINUX_GREEN, 'far_status=11', 'far_status=0'),
     {'STACK-FAR': False}),
    ('versus: Linux refused the far touch', PAX_GREEN, swap(LINUX_GREEN, 'near_status=0', 'near_status=11'),
     {'STACK-FAR': False}),
    ('versus: Linux did not write the tid', PAX_GREEN, swap(LINUX_GREEN, 'settid_ok=1', 'settid_ok=0'),
     {'STACK-FORK': False}),
    ('versus: Linux\'s vfork child left no bytes', PAX_GREEN, swap(LINUX_GREEN, 'marks_ok=1', 'marks_ok=0'),
     {'STACK-VFORK': False}),
    ('versus: Linux answered the vfork child\'s cut otherwise (printed, never compared)', PAX_GREEN,
     swap(LINUX_GREEN, 'cut=0 ', 'cut=-22 '), {'STACK-VFORK': True}),
    ('versus: Linux read a byte not zero', PAX_GREEN, swap(LINUX_GREEN, 'stack_nonzero=0', 'stack_nonzero=1'),
     {'VM-ZERO-START': False}),
    ('versus: Linux applied the stack\'s mremap (printed, never compared)', PAX_GREEN,
     swap(LINUX_GREEN, 'low_shrink=-14', 'low_shrink=140737487302656'), {'STACK-REMAP': True}),
    ('versus: no Linux run to compare', PAX_GREEN, [], {r: False for r in STACK_ROWS}),
]

# VM-UNMAP-FLAT (rows.check_unmap): (name, PAX lines, Linux lines, accelerator, PASS wanted). The red is the walk of
# the whole space at each munmap: the cost grows with the resident set (a ratio of 5 at 128 MiB against 8).
WALKED = 'r1_cycles=22000 r2_cycles=110000 ratio_x100=500'
FLAT = 'r1_cycles=21000 r2_cycles=21900 ratio_x100=104'
UNMAP_CASES = [
    ('unmap flat under KVM', PAX_GREEN, LINUX_GREEN, 'kvm', True),
    ('unmap: the walk at each munmap under KVM is red', swap(PAX_GREEN, FLAT, WALKED), LINUX_GREEN, 'kvm', False),
    ('unmap: at the bound, 1.50, is green', swap(PAX_GREEN, FLAT, 'r1_cycles=20000 r2_cycles=30000 ratio_x100=150'),
     LINUX_GREEN, 'kvm', True),
    ('unmap: past the bound, 1.51, is red', swap(PAX_GREEN, FLAT, 'r1_cycles=20000 r2_cycles=30200 ratio_x100=151'),
     LINUX_GREEN, 'kvm', False),
    ('unmap: the walk under TCG is printed, not gated', swap(PAX_GREEN, FLAT, WALKED), LINUX_GREEN, 'tcg', True),
    ('unmap: no unmapcost line is red', drop(PAX_GREEN, 'VM unmapcost'), LINUX_GREEN, 'kvm', False),
    ('unmap: no ratio (no 8 MiB samples) is red', swap(PAX_GREEN, FLAT, 'r1_cycles=0 r2_cycles=21900 ratio_x100=-1'),
     LINUX_GREEN, 'kvm', False),
]

# rows.image_cost on the probe's own shapes: (name, ELF bytes, (pages, page tables) or None).
COST_CASES = [
    ('image cost: the probe as linked (three segments, seven pages)', elf(LOADS['vmprobe']), (7, 1)),
    ('image cost: a segment across two 2 MiB regions', elf([(0x3ff000, 0x2000)]), (2, 2)),
    ('image cost: only PT_LOAD counts', elf(LOADS['vmprobe'], extra=[(0x6474e551, 0, 0), (4, 0x200000, 0x40)]), (7, 1)),
    ('image cost: not an ELF', b'#!/bin/sh\n', None),
]


def main():
    rows = load_rows()
    total = (len(CASES) + 3 + len(LEGS_CASES) + len(COST_CASES) + len(VERSUS_CASES) + 1 + len(COMMIT_CASES)
             + len(COMMIT_NAMED) + len(UNMAP_CASES))
    good = 0
    if rows is None:
        print('FAIL rows-selftest: tests/mpx6-vm.d/rows.py is not there (the rows are not written yet)')
        print(f'rows-selftest: 0 of {total}')
        return 1
    for case in CASES:
        name, kind, text, rc, want = case[:5]
        costs = case[5] if len(case) > 5 else BASE_COSTS
        try:
            got = rows.check_pax(text, rc, 'case', costs) if kind == 'pax' else rows.check_linux(text, 'case')
        except TypeError as e:
            print(f'FAIL {name}: rows.check_pax takes no image costs ({e})')
            continue
        verdicts = {}
        for status, row, _msg in got:
            if status in ('PASS', 'FAIL'):
                verdicts[row] = verdicts.get(row, True) and status == 'PASS'
        bad = [f'{r} {"PASS" if verdicts.get(r) else "FAIL" if r in verdicts else "absent"}, wanted {"PASS" if w else "FAIL"}'
               for r, w in want.items() if verdicts.get(r) is not w]
        if bad:
            print(f'FAIL {name}: ' + '; '.join(bad))
        else:
            print(f'ok {name}')
            good += 1
    # The printed families: each `~` line names its row and carries both kernels' figures.
    tl = rows.tilde_lines(rows.parse(pax(PAX_GREEN)), rows.parse('\n'.join(LINUX_GREEN)), 'native bios')
    names = {l.split()[0].lstrip('~') for l in tl}
    wanted = {'VM-FORK-FRAMES', 'VM-EXEC-FRAMES', 'VM-EXEC-FAULTS', 'VM-TOUCH', 'VM-CHURN', 'VM-STACKS',
              'VM-PROMISED', 'STACK-FAULT-COST', 'VM-WAIT-COST'}
    if names >= wanted and all(l.startswith('~') for l in tl):
        print('ok the printed families')
        good += 1
    else:
        print(f'FAIL the printed families: {sorted(wanted - names)} missing')
    fork = [l for l in tl if l.startswith('~VM-FORK-FRAMES')]
    if any('mib=64' in l and 'pax=66820' in l and 'linux=0' in l for l in fork):
        print('ok the fork figures at 64 MiB')
        good += 1
    else:
        print(f'FAIL the fork figures at 64 MiB: {fork}')
    for name, want, legs, skip_named in LEGS_CASES:
        why = legs_case(rows, name, want, legs, skip_named)
        if why:
            print(f'FAIL {name}: {why}')
        else:
            print(f'ok {name}')
            good += 1
    for name, data, want in COST_CASES:
        cost = getattr(rows, 'image_cost', None)
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / 'image'
            f.write_bytes(data)
            got = cost(f) if cost else 'rows.py has no image_cost'
        if got == want:
            print(f'ok {name}')
            good += 1
        else:
            print(f'FAIL {name}: {got}, wanted {want}')
    for name, pl, ll, want in VERSUS_CASES:
        versus = getattr(rows, 'check_versus', None)
        if versus is None:
            print(f'FAIL {name}: rows.py has no check_versus')
            continue
        verdicts = {}
        for status, row, _msg in versus(rows.parse(pax(pl)), rows.parse('\n'.join(ll)), 'case'):
            if status in ('PASS', 'FAIL'):
                verdicts[row] = verdicts.get(row, True) and status == 'PASS'
        bad = [f'{r} {"PASS" if verdicts.get(r) else "FAIL" if r in verdicts else "absent"}, wanted {"PASS" if w else "FAIL"}'
               for r, w in want.items() if verdicts.get(r) is not w]
        if bad:
            print(f'FAIL {name}: ' + '; '.join(bad))
        else:
            print(f'ok {name}')
            good += 1
    for name, text, rc, want in COMMIT_CASES:
        commit = getattr(rows, 'check_commit', None)
        if commit is None:
            print(f'FAIL {name}: rows.py has no check_commit')
            continue
        verdicts = {}
        for status, row, _msg in commit(text, rc, 'case'):
            if status in ('PASS', 'FAIL'):
                verdicts[row] = verdicts.get(row, True) and status == 'PASS'
        bad = [f'{r} {"PASS" if verdicts.get(r) else "FAIL" if r in verdicts else "absent"}, wanted {"PASS" if w else "FAIL"}'
               for r, w in want.items() if verdicts.get(r) is not w]
        if bad:
            print(f'FAIL {name}: ' + '; '.join(bad))
        else:
            print(f'ok {name}')
            good += 1
    for name, text, rc, why, row, words in COMMIT_NAMED:
        commit = getattr(rows, 'check_commit', None)
        try:
            got = commit(text, rc, 'case', why) if commit else []
        except TypeError as e:
            print(f'FAIL {name}: rows.check_commit takes no reason ({e})')
            continue
        lines = [m for st_, r, m in got if st_ == 'FAIL' and r == row]
        if len(lines) == 1 and all(w in lines[0] for w in words):
            print(f'ok {name}')
            good += 1
        else:
            print(f'FAIL {name}: {row} FAIL lines {lines}, each of {words} wanted in one')
    for name, pl, ll, accel, want in UNMAP_CASES:
        unmap = getattr(rows, 'check_unmap', None)
        got = unmap(rows.parse(pax(pl)), rows.parse('\n'.join(ll)), 'case', accel) if unmap else []
        status = [st_ for st_, r, _m in got if r == 'VM-UNMAP-FLAT']
        if status == (['PASS'] if want else ['FAIL']):
            print(f'ok {name}')
            good += 1
        else:
            print(f'FAIL {name}: VM-UNMAP-FLAT {status}, wanted {"PASS" if want else "FAIL"}: {got}')
    prom = [l for l in tl if l.startswith('~VM-PROMISED')]
    if any('image=vmprobe' in l and 'pax=2040' in l for l in prom) and any('deepstack' in l and 'pax=1020' in l for l in prom):
        print('ok the promise at an exec\'s start and in the handler')
        good += 1
    else:
        print(f'FAIL the promise at an exec\'s start and in the handler: {prom}')
    faults = [l for l in tl if l.startswith('~VM-EXEC-FAULTS')]
    if any('kib=64' in l and 'stack_minflt pax=0 linux=16' in l and 'stack_drop_kib pax=0 linux=64' in l for l in faults):
        print('ok the stack faults at 64 KiB, both kernels')
        good += 1
    else:
        print(f'FAIL the stack faults at 64 KiB, both kernels: {faults}')
    print(f'rows-selftest: {good} of {total}')
    return 0 if good == total else 1


if __name__ == '__main__':
    sys.exit(main())
