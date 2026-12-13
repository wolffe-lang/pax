#!/usr/bin/env python3
"""Pre-build witness for the counter-free test kernel. Optional --against takes a baseline tree."""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


VM = 'kernel/vm/vm.lu'
PAGING = 'kernel/paging/paging.lu'
HOT = {VM: ('pick', 'reserved_from', 'map_at'), PAGING: ('entry',)}
WORDS = re.compile(r'\btestwords\.(turn|cand|search_begin|search_end)\s*\(')
ALLOWED = re.compile(r'use testwords|testwords\.(?:turn|cand|search_begin)\(\)(?: //.*)?|'
                     r'testwords\.search_end\((?:true|false), n, r\)')


def copied(root, work):
    for file in HOT:
        dst = work / file
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / file, dst)


def apply(root, work, patch):
    # Use the same patch as the test build on the two modules this row checks.
    result = subprocess.run(['git', 'apply', *(f'--include={f}' for f in HOT),
                             str(root / 'tests/mpx6-smp.d' / patch)], cwd=work,
                            env={**os.environ, 'GIT_CEILING_DIRECTORIES': str(work.parent)},
                            text=True, capture_output=True)
    if result.returncode:
        raise ValueError(f'{patch}: {result.stderr.strip()}')


def body(text, name):
    fn = re.search(rf'^(?:pub )?fn {name}\(.*?^\}}$', text, re.M | re.S)
    if fn is None:
        raise ValueError(f'cannot locate {name}')
    return fn[0]


def bodies(root):
    found = {}
    for file, names in HOT.items():
        text = (root / file).read_text()
        for name in names:
            if name == 'pick' and re.search(r'^fn pick_walk\(', text, re.M):
                found[name] = body(text, 'pick_walk').replace('fn pick_walk(', 'fn pick(', 1)
            else:
                found[name] = body(text, name)
    return found


def check(root, against):
    with tempfile.TemporaryDirectory(prefix='pickwork-') as td:
        work = Path(td) / 'off'
        copied(root, work)
        apply(root, work, 'ledger.patch')
        off = bodies(work)
        shipped = bodies(root)
        leaks = [name for name, text in off.items() if WORDS.search(text)]
        if leaks:
            raise ValueError(f'ordinary test build has counter calls in {", ".join(leaks)}')
        if any(WORDS.search((work / f).read_text()) for f in HOT):
            raise ValueError('ordinary test build has another counter call in vm or paging')
        changed = [name for name in off if off[name] != shipped[name]]
        if changed:
            raise ValueError(f'ordinary test bodies differ from shipped: {", ".join(changed)}')
        if against is not None:
            base = Path(td) / 'base'
            copied(against, base)
            apply(against, base, 'ledger.patch')
            baseline = bodies(base)
            changed = [name for name in off if off[name] != baseline[name]]
            if changed:
                raise ValueError(f'ordinary test bodies differ from baseline: {", ".join(changed)}')

        overlay = root / 'tests/mpx6-smp.d/pickwork.patch'
        for line in overlay.read_text().splitlines():
            if line.startswith('+++ '):
                if line[4:] not in {f'b/{f}' for f in HOT}:
                    raise ValueError(f'counter overlay touches {line[4:]}')
            elif (line.startswith('-') and not line.startswith('--- ')
                  or line.startswith('+') and not ALLOWED.fullmatch(line[1:].strip())):
                raise ValueError(f'counter overlay changes more than a hook: {line}')
        apply(root, work, 'pickwork.patch')
        counted = bodies(work)
        pick_turns = 1 if 'while pg > lo' in counted['pick'] else 2
        for name, text in counted.items():
            want = Counter(turn=pick_turns, cand=1) if name == 'pick' else Counter(turn=1)
            if Counter(WORDS.findall(text)) != want:
                raise ValueError(f'counted test build lost a hook in {name}')
        vm_text = (work / VM).read_text()
        by_extent = re.search(r'^fn extent_taken\(', vm_text, re.M) is not None
        fixed = 'extent_taken' if by_extent else 'place_walk'
        if Counter(WORDS.findall(body(vm_text, fixed))) != Counter(turn=2 if by_extent else 1):
            raise ValueError(f'counted test build lost a hook in {fixed}')
        for name, flag in (('pick', 'false'), ('place', 'true')):
            wrapper = body(vm_text, name)
            if Counter(WORDS.findall(wrapper)) != Counter(search_begin=1, search_end=1) or not re.search(
                    rf'testwords\.search_begin\(\)\n    let r = {name}_walk\([^\n]*\)\n    testwords\.search_end\({flag}, n, r\)', wrapper):
                raise ValueError(f'counted test build does not bracket {name}')
        vm = Counter(WORDS.findall(vm_text))
        if vm != Counter(turn=pick_turns + 2 + (2 if by_extent else 1), cand=1, search_begin=2, search_end=2):
            raise ValueError(f'counted test build has the wrong vm hook counts: {dict(vm)}')
    baseline_note = '; identical to baseline test bodies' if against is not None else ''
    print('PASS PICKWORK-HOTPATH: ordinary test pick/reserved_from/map_at/entry match shipped, '
          f'zero counter hooks; counted build keeps the hooks{baseline_note}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--against', type=Path)
    args = parser.parse_args()
    try:
        check(args.root.resolve(), args.against.resolve() if args.against else None)
    except (ValueError, OSError) as exc:
        print(f'FAIL PICKWORK-HOTPATH: {exc}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
