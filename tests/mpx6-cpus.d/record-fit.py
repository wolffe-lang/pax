#!/usr/bin/env python3
"""CPU-RECORD-FIT: an application processor's record fits what kernel/smp maps for it.

kernel/smp's `make` backs an application processor's window with frames: the record at the window's start, then an
unmapped guard up to the idle stack at STACK_AT. The record is kernel/percpu's SIZE bytes. If SIZE passes the pages
mapped for it, the words past them fall in the guard, and the first application processor to touch one takes a page
fault, while a boot with one processor passes (the boot processor's record is boot/isr.S's pax_cpu0, SIZE bytes of
its own). This row reads the three sources, without a boot:

- kernel/percpu/percpu.lu: `pub const SIZE: u64 = N`, exactly once;
- boot/isr.S: `pax_cpu0:` and its `.zero N`, which must be SIZE;
- kernel/smp/smp.lu: PAGE and STACK_AT, and in `make` the record's mapping, `back(pml4, w, P)`. P is a number of
  pages, or `record_pages()`, whose body must be `(percpu.SIZE + PAGE - 1) / PAGE` (SIZE rounded up to whole pages).
  Any other form is a failure: the row says it cannot read the mapping.

It passes when SIZE fits the pages mapped and those pages leave at least one page of guard below the idle stack.

  record-fit.py ROOT          the row on the tree at ROOT: PASS or FAIL CPU-RECORD-FIT, exit 0 or 1
  record-fit.py --selftest    the row on canned sources: each case red or green as it should be
"""
import re
import sys
from pathlib import Path

FILES = ('kernel/percpu/percpu.lu', 'kernel/smp/smp.lu', 'boot/isr.S')
ROUNDED = '(percpu.SIZE + PAGE - 1) / PAGE'


def code_only(text):
    """`text` without // comments and string literals (doc comments name the old mapping)."""
    return re.sub(r'//[^\n]*|"(?:\\.|[^"\\])*"', '', text)


def const(text, name):
    m = re.findall(rf'^\s*(?:pub\s+)?const {name}: u64 = (0x[0-9a-fA-F]+|\d+)\b', text, re.M)
    return int(m[0], 0) if len(m) == 1 else None


def body(text, fn):
    """The text between `fn NAME(...) ... {` and its closing brace at the start of a line, or None."""
    m = re.search(rf'^\s*(?:pub\s+)?fn {fn}\([^)]*\)[^{{]*\{{(.*?)^\}}', text, re.M | re.S)
    return m[1] if m else None


def judge(percpu, smp, isr):
    """(figures, '') when the record fits; (figures or None, why) when it does not or cannot be read."""
    percpu, smp = code_only(percpu), code_only(smp)
    size = const(percpu, 'SIZE')
    if size is None:
        return None, 'kernel/percpu does not say SIZE exactly once'
    page, stack_at = const(smp, 'PAGE'), const(smp, 'STACK_AT')
    if page is None or stack_at is None:
        return None, 'kernel/smp does not say PAGE and STACK_AT exactly once each'
    make = body(smp, 'make')
    if make is None:
        return None, 'kernel/smp has no `make`'
    calls = re.findall(r'\bback\(pml4, w, ([^)]*\)?)\)', make)
    if len(calls) != 1:
        return None, f'`make` maps the record (`back(pml4, w, ...)`) {len(calls)} times, once wanted'
    arg = calls[0].strip()
    if re.fullmatch(r'\d+', arg):
        pages, how = int(arg), 'a fixed count'
    elif arg == 'record_pages()':
        rp = body(smp, 'record_pages')
        if rp is None or rp.strip() != ROUNDED:
            return None, f'`record_pages` is not `{ROUNDED}`'
        pages, how = (size + page - 1) // page, 'SIZE rounded up to whole pages'
    else:
        return None, f'the record is mapped by `back(pml4, w, {arg})`, a form this row cannot read'
    bss = re.findall(r'^pax_cpu0:\s*\n\s*\.zero (\d+)', isr, re.M)
    if len(bss) != 1:
        return None, f'boot/isr.S has {len(bss)} `pax_cpu0:` with its `.zero`, one wanted'
    f = dict(size=size, pages=pages, mapped=pages * page, bss=int(bss[0]), guard=(stack_at - pages * page) // page,
             how=how)
    why = []
    if size > f['mapped']:
        why.append(f'kernel/percpu\'s SIZE {size} is past the {f["mapped"]} bytes kernel/smp maps for an application '
                   f'processor\'s record ({how}): its words from {f["mapped"]} on fall in the unmapped guard, and the '
                   'first application processor to touch one faults')
    if f['guard'] < 1:
        why.append(f'the record\'s {pages} pages leave no page of guard below the idle stack at {stack_at:#x}')
    if f['bss'] != size:
        why.append(f'boot/isr.S\'s pax_cpu0 is {f["bss"]} bytes, SIZE is {size}')
    return f, '; '.join(why)


def line(f, why):
    if f is None or why:
        return f'FAIL CPU-RECORD-FIT {why}'
    return (f'PASS CPU-RECORD-FIT the record\'s {f["size"]} bytes fit the {f["mapped"]} kernel/smp maps for it '
            f'({f["pages"]} page{"s" if f["pages"] != 1 else ""}, {f["how"]}), boot/isr.S\'s pax_cpu0 '
            f'{f["bss"]}, {f["guard"]} page{"s" if f["guard"] != 1 else ""} of guard below the idle stack')


def selftest():
    def pc(n):
        return f'/// the record\'s size\npub const SIZE: u64 = {n} // was 512\n'

    def isr(n):
        return f'        .globl pax_cpu0\npax_cpu0:\n        .zero {n}      /* kernel/percpu\'s SIZE */\n'

    head = 'const STACK_AT: u64 = 0x8000\nconst STACK_BYTES: u64 = 0x4000\nconst PAGE: u64 = 4096\n'
    old = (head + '//! the record (`back(pml4, w, 1)`, one page)\nfn make(pml4: u64, i: u64) -> bool {\n'
           '    let w = window(i)\n    if !back(pml4, w, 1) || !back(pml4, w + STACK_AT, STACK_BYTES / PAGE) {\n'
           '        return false\n    }\n    true\n}\n')
    new = (head + '/// doc: was `back(pml4, w, 1)`\nfn record_pages() -> u64 {\n    (percpu.SIZE + PAGE - 1) / PAGE\n}\n'
           'fn make(pml4: u64, i: u64) -> bool {\n    let w = window(i)\n    if record_pages() * PAGE > STACK_AT - PAGE {\n'
           '        return false\n    }\n    if !back(pml4, w, record_pages()) || !back(pml4, w + STACK_AT, 4) {\n'
           '        return false\n    }\n    true\n}\n')
    other = new.replace('    (percpu.SIZE + PAGE - 1) / PAGE\n', '    2\n')
    odd = old.replace('back(pml4, w, 1)', 'back(pml4, w, n)', 1).replace('back(pml4, w, 1)', 'back(pml4, w, n)')
    twice = old.replace('    true\n}', '    let _ = back(pml4, w, 1)\n    true\n}')
    cases = {  # name: (percpu, smp, isr, wanted: '' green, else a word of the failure)
        'one-page-864': (pc(864), old, isr(864), ''),
        'one-page-4096': (pc(4096), old, isr(4096), ''),
        'one-page-4104': (pc(4104), old, isr(4104), 'past the 4096'),
        'rounded-4960': (pc(4960), new, isr(4960), ''),
        'rounded-28672': (pc(28672), new, isr(28672), ''),
        'rounded-28680': (pc(28680), new, isr(28680), 'no page of guard'),
        'stale-bss': (pc(4960), new, isr(864), 'pax_cpu0 is 864'),
        'record-pages-other': (pc(864), other, isr(864), 'is not'),
        'mapping-unread': (pc(864), odd, isr(864), 'cannot read'),
        'mapped-twice': (pc(864), twice, isr(864), '2 times'),
        'no-size': (pc(864).replace('SIZE', 'BYTES'), old, isr(864), 'SIZE exactly once'),
    }
    bad = []
    for name, (a, b, c, want) in cases.items():
        f, why = judge(a, b, c)
        got = line(f, why)
        ok = got.startswith('PASS ') if want == '' else (got.startswith('FAIL ') and want in got)
        if not ok:
            bad.append(f'{name}: {got}')
    if bad:
        print('FAIL CPU-RECORD-FIT-SELFTEST ' + ' | '.join(bad))
        return 1
    print(f'PASS CPU-RECORD-FIT-SELFTEST {len(cases)} cases, each red or green as it should be')
    return 0


def main(argv):
    if argv == ['--selftest']:
        return selftest()
    if len(argv) != 1:
        print(__doc__)
        return 2
    root = Path(argv[0])
    f, why = judge(*((root / n).read_text() for n in FILES))
    print(line(f, why))
    return 0 if f is not None and not why else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
