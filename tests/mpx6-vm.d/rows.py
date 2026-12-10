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
                        REST_KIB (1,116) plus 4 KiB for every page of the image's PT_LOAD segments and every page
                        table they need (a 2 MiB region each), exactly, read from IMAGES/bin's probes: 1,148, 2,172,
                        5,252 and 17,564 KiB for the probe as first linked (7 pages) and its 1, 4 and 16 MiB images
                        (every page of the image and the whole 1 MiB stack backed at the call). The probe's own size
                        moves the figures and not the gate; a change to what an exec takes re-cuts REST_KIB, red first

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
    ('vforkstack vmprobe', 'vforkstack', ['added', 'mdrop_kib', 'qdrop_kib', 'marks_ok', 'c_wait', 'p_wait']),
    ('base', 'base', ['memfree_kib', 'memavail_kib', 'rss_kib', 'minflt']),
]
# What each exec'd image's start takes on PAX, in KiB of MemFree (the `exec` rows' child_drop_kib), beyond the image
# itself: read on all four legs by this suite's first records, under TCG and KVM alike (1,148, 2,172, 5,252 and 17,564
# KiB for images of 7, 263, 1,031 and 4,103 pages in 1, 1, 3 and 9 page tables: 1,116 KiB each). VM-EXEC-FRAMES holds
# it exactly, the image's part read from the image (image_cost).
REST_KIB = 1116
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


def complete(parsed):
    """Problems with a run's rows against ROWS: missing, repeated, refused, a field missing or not a number."""
    problems = []
    want = [k for _a, k, _f in ROWS]
    got = [k for k, _f in parsed]
    for k in sorted(set(want)):
        if got.count(k) != want.count(k):
            problems.append(f'{k}: {got.count(k)} line(s), {want.count(k)} wanted')
    fields = {k: fl for _a, k, fl in ROWS}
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
            log = images / tier / f'vm-{leg}.serial.log'
            skip = images / tier / f'vm-{leg}.skip'
            tag = f'{tier} {leg}'
            if not log.exists():
                if skip.exists():
                    why = skip.read_text(errors='replace').strip() or 'skipped by the front'
                    out.append(('SKIP', 'V2', f'{tag}: {why}'))
                else:
                    out.append(('FAIL', 'V2', f'{tag}: no transcript and no skip (the boot did not run)'))
                continue
            legs_read += 1
            text = log.read_text(errors='replace')
            rcf = images / tier / f'vm-{leg}.serial.log.rc'
            rc = rcf.read_text().strip() if rcf.exists() else '?'
            out += check_pax(text, rc, tag, costs)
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
