#!/usr/bin/env python3
# tests/mpx6-smp.d/detail-patch.py — the kernel lock's detail is a build of its own (tools/build-kernel
# --klock-detail), off by default: tests/mpx6-smp.d/detail.patch applied to a copy of kernel/ and boot/. Rows:
#   DETAIL-PATCH      the patch applies to kernel/ and boot/ as they are (git apply --check, its context exact),
#                     and touches nothing outside them;
#   KERNEL-NO-DETAIL  the shipped tree holds none of it: no `pax-calls` and no `klock-held walks` in kernel/.
# Usage: detail-patch.py ROOT (exit 1 if a row is red) | --selftest.
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile


def rows(root):
    root = pathlib.Path(root)
    out = []
    p = root / 'tests/mpx6-smp.d/detail.patch'
    if not p.exists():
        out.append(('FAIL', 'DETAIL-PATCH', 'no tests/mpx6-smp.d/detail.patch'))
    else:
        text = p.read_text()
        files = re.findall(r'^diff --git a/(\S+) b/', text, re.M)
        outside = [f for f in files if not (f.startswith('kernel/') or f.startswith('boot/'))]
        with tempfile.TemporaryDirectory() as t:
            for d in ('kernel', 'boot'):
                shutil.copytree(root / d, pathlib.Path(t) / d)
            r = subprocess.run(['git', 'apply', '--check', str(p.resolve())], cwd=t, capture_output=True, text=True,
                               env={**os.environ, 'GIT_CEILING_DIRECTORIES': t})
        if not files:
            out.append(('FAIL', 'DETAIL-PATCH', 'the patch names no file'))
        elif outside:
            out.append(('FAIL', 'DETAIL-PATCH', f'touches {outside} outside kernel/ and boot/'))
        elif r.returncode:
            out.append(('FAIL', 'DETAIL-PATCH', 'does not apply: ' + r.stderr.strip().splitlines()[0]))
        else:
            out.append(('PASS', 'DETAIL-PATCH', f'applies to kernel/ and boot/ exactly, {len(files)} files: '
                        + ' '.join(sorted(files))))
    hits = []
    for f in sorted((root / 'kernel').rglob('*.lu')):
        s = f.read_text(errors='replace')
        for w in ('pax-calls', 'klock-held walks'):
            if w in s:
                hits.append(f'{f.relative_to(root)} ({w})')
    out.append(('FAIL', 'KERNEL-NO-DETAIL', 'the shipped tree holds the detail: ' + ', '.join(hits)) if hits else
               ('PASS', 'KERNEL-NO-DETAIL', 'no `pax-calls` and no `klock-held walks` in kernel/'))
    return out


def selftest():
    ok = 0
    cases = []
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        (t / 'kernel/k').mkdir(parents=True)
        (t / 'boot').mkdir()
        (t / 'tests/mpx6-smp.d').mkdir(parents=True)
        (t / 'kernel/k/k.lu').write_text('a\nb\nc\n')
        (t / 'boot/b.S').write_text('x\n')
        good = ('diff --git a/kernel/k/k.lu b/kernel/k/k.lu\n--- a/kernel/k/k.lu\n+++ b/kernel/k/k.lu\n'
                '@@ -1,3 +1,4 @@\n a\n+d\n b\n c\n')
        P = t / 'tests/mpx6-smp.d/detail.patch'
        P.write_text(good)
        cases.append(('applies: green', rows(t), {'DETAIL-PATCH': 'PASS', 'KERNEL-NO-DETAIL': 'PASS'}))
        P.write_text(good.replace(' b\n c\n', ' b\n z\n'))
        cases.append(('context not the tree\'s: red', rows(t), {'DETAIL-PATCH': 'FAIL'}))
        P.write_text(good.replace('kernel/k/k.lu', 'tools/t'))
        cases.append(('outside kernel/ and boot/: red', rows(t), {'DETAIL-PATCH': 'FAIL'}))
        P.unlink()
        cases.append(('no patch: red', rows(t), {'DETAIL-PATCH': 'FAIL'}))
        P.write_text(good)
        (t / 'kernel/k/k.lu').write_text('a\nb\nc\n// /proc/pax-calls\n')
        cases.append(('the shipped tree holds the detail: red', rows(t), {'KERNEL-NO-DETAIL': 'FAIL'}))
    for name, got, want in cases:
        g = {row: st for st, row, _ in got}
        good = all(g.get(k) == v for k, v in want.items())
        ok += good
        print(f'{"PASS" if good else "FAIL"} DETAIL-PATCH-SELFTEST {name}: {g}')
    print(f'detail-patch-selftest: {ok} of {len(cases)} as wanted')
    return 0 if ok == len(cases) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: detail-patch.py ROOT | --selftest')
    bad = 0
    for st, row, why in rows(sys.argv[1]):
        print(f'{st} {row}: {why}')
        bad += st == 'FAIL'
    sys.exit(1 if bad else 0)
