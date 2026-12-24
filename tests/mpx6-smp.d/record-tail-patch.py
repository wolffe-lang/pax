#!/usr/bin/env python3
# tests/mpx6-smp.d/record-tail-patch.py — the test build's record tail (tests/mpx6-smp.d/record-tail.patch, applied by
# tools/build-kernel --test-words after ledger.patch, to its own copies of kernel/ and boot/): the record a page longer,
# its last word on its second page, each application processor's store there at its entry and the boot processor's
# read-back in kernel/smp's private-state check (SMP-RECORD-TAIL judges the boots). Rows:
#   RECORD-TAIL-PATCH  the patch touches kernel/percpu/percpu.lu, kernel/smp/smp.lu and boot/isr.S alone, none of
#                      ledger.patch's files, and applies to kernel/ and boot/ as they are (git apply --check, its context
#                      exact); what it adds keeps the tail on the second page: SIZE the shipped SIZE and 4096 more,
#                      pax_cpu0's `.zero` that SIZE, TAIL that SIZE less 8;
#   KERNEL-NO-TAIL     the shipped tree holds none of it: no `cpus: record tails` in kernel/ and no TAIL in kernel/percpu.
# Usage: record-tail-patch.py ROOT (exit 1 if a row is red) | --selftest.
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

FILES = ['boot/isr.S', 'kernel/percpu/percpu.lu', 'kernel/smp/smp.lu']


def sizes(root, text):
    """(why) the added lines' SIZE, `.zero` and TAIL against the tree's SIZE."""
    m = re.findall(r'^pub const SIZE: u64 = (\d+)', (root / 'kernel/percpu/percpu.lu').read_text(), re.M)
    if len(m) != 1:
        return 'kernel/percpu does not say SIZE once'
    shipped = int(m[0])
    s = re.findall(r'^\+pub const SIZE: u64 = (\d+)', text, re.M)
    z = re.findall(r'^\+\s+\.zero (\d+)\s+/\* kernel/percpu\'s SIZE', text, re.M)
    t = re.findall(r'^\+pub const TAIL: u64 = (\d+)', text, re.M)
    if len(s) != 1 or len(z) != 1 or len(t) != 1:
        return f'the patch sets SIZE {len(s)}, pax_cpu0\'s .zero {len(z)} and TAIL {len(t)} times, once each wanted'
    size, zero, tail = int(s[0]), int(z[0]), int(t[0])
    if size != shipped + 4096 or zero != size or tail != size - 8 or tail < 4096:
        return (f'SIZE {size}, .zero {zero}, TAIL {tail}: SIZE {shipped + 4096} (the shipped {shipped} and a page), '
                f'.zero the same and TAIL {shipped + 4088} wanted, the tail past the first page')
    return ''


def rows(root):
    root = pathlib.Path(root)
    out = []
    p = root / 'tests/mpx6-smp.d/record-tail.patch'
    if not p.exists():
        out.append(('FAIL', 'RECORD-TAIL-PATCH', 'no tests/mpx6-smp.d/record-tail.patch'))
    else:
        text = p.read_text()
        files = sorted(set(re.findall(r'^diff --git a/(\S+) b/', text, re.M)))
        lp = root / 'tests/mpx6-smp.d/ledger.patch'
        ledger = set(re.findall(r'^diff --git a/(\S+) b/', lp.read_text(), re.M)) if lp.exists() else set()
        with tempfile.TemporaryDirectory() as t:
            for d in ('kernel', 'boot'):
                shutil.copytree(root / d, pathlib.Path(t) / d)
            r = subprocess.run(['git', 'apply', '--check', str(p.resolve())], cwd=t, capture_output=True, text=True,
                               env={**os.environ, 'GIT_CEILING_DIRECTORIES': t})
        why = sizes(root, text) if files == FILES else ''
        if files != FILES:
            out.append(('FAIL', 'RECORD-TAIL-PATCH', f'touches {files}, {FILES} alone wanted'))
        elif ledger & set(files):
            out.append(('FAIL', 'RECORD-TAIL-PATCH', f'shares {sorted(ledger & set(files))} with ledger.patch'))
        elif r.returncode:
            out.append(('FAIL', 'RECORD-TAIL-PATCH', 'does not apply: ' + (r.stderr.strip().splitlines() or ['?'])[0]))
        elif why:
            out.append(('FAIL', 'RECORD-TAIL-PATCH', why))
        else:
            out.append(('PASS', 'RECORD-TAIL-PATCH', f'applies to kernel/ and boot/ exactly, {len(files)} files: '
                        + ' '.join(files) + '; the record a page longer, its tail on the second page'))
    hits = []
    for f in sorted((root / 'kernel').rglob('*.lu')):
        s = f.read_text(errors='replace')
        if 'cpus: record tails' in s:
            hits.append(f'{f.relative_to(root)} (cpus: record tails)')
    pc = root / 'kernel/percpu/percpu.lu'
    if pc.exists() and re.search(r'^pub const TAIL: u64', pc.read_text(), re.M):
        hits.append('kernel/percpu/percpu.lu (TAIL)')
    out.append(('FAIL', 'KERNEL-NO-TAIL', 'the shipped tree holds the record tail: ' + ', '.join(hits)) if hits else
               ('PASS', 'KERNEL-NO-TAIL', 'no `cpus: record tails` in kernel/ and no TAIL in kernel/percpu'))
    return out


def selftest():
    ok = 0
    cases = []
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        for d in ('kernel/percpu', 'kernel/smp', 'boot', 'tests/mpx6-smp.d'):
            (t / d).mkdir(parents=True)
        (t / 'kernel/percpu/percpu.lu').write_text('a\npub const SIZE: u64 = 864 // x\nb\n')
        (t / 'kernel/smp/smp.lu').write_text('c\nd\ne\n')
        (t / 'boot/isr.S').write_text("pax_cpu0:\n        .zero 864       /* kernel/percpu's SIZE */\nf\n")
        (t / 'tests/mpx6-smp.d/ledger.patch').write_text('diff --git a/kernel/klock/klock.lu b/kernel/klock/klock.lu\n')

        def patch(size=4960, zero=4960, tail=4952, smp='kernel/smp/smp.lu', ctx=' d\n'):
            zline = f"+        .zero {zero}".ljust(25) + "/* kernel/percpu's SIZE */\n"
            return ("diff --git a/boot/isr.S b/boot/isr.S\n--- a/boot/isr.S\n+++ b/boot/isr.S\n@@ -1,3 +1,3 @@\n pax_cpu0:\n"
                    "-        .zero 864       /* kernel/percpu's SIZE */\n" + zline + " f\n"
                    "diff --git a/kernel/percpu/percpu.lu b/kernel/percpu/percpu.lu\n--- a/kernel/percpu/percpu.lu\n"
                    "+++ b/kernel/percpu/percpu.lu\n@@ -1,3 +1,4 @@\n a\n-pub const SIZE: u64 = 864 // x\n"
                    f"+pub const SIZE: u64 = {size} // y\n+pub const TAIL: u64 = {tail}\n b\n"
                    f"diff --git a/{smp} b/{smp}\n--- a/{smp}\n+++ b/{smp}\n@@ -1,3 +1,4 @@\n c\n{ctx}+    tail()\n e\n")
        P = t / 'tests/mpx6-smp.d/record-tail.patch'
        P.write_text(patch())
        cases.append(('applies: green', rows(t), {'RECORD-TAIL-PATCH': 'PASS', 'KERNEL-NO-TAIL': 'PASS'}))
        P.write_text(patch(ctx=' z\n'))
        cases.append(('context not the tree\'s: red', rows(t), {'RECORD-TAIL-PATCH': 'FAIL'}))
        P.write_text(patch(smp='kernel/klock/klock.lu'))
        cases.append(('another file, one of ledger.patch\'s: red', rows(t), {'RECORD-TAIL-PATCH': 'FAIL'}))
        P.write_text(patch(size=4096, zero=4096, tail=4088))
        cases.append(('the tail on the first page: red', rows(t), {'RECORD-TAIL-PATCH': 'FAIL'}))
        P.write_text(patch(zero=864))
        cases.append(('pax_cpu0 not grown with SIZE: red', rows(t), {'RECORD-TAIL-PATCH': 'FAIL'}))
        P.unlink()
        cases.append(('no patch: red', rows(t), {'RECORD-TAIL-PATCH': 'FAIL'}))
        P.write_text(patch())
        (t / 'kernel/smp/smp.lu').write_text('c\nd\ne\n// "cpus: record tails: "\n')
        cases.append(('the shipped tree prints the tails: red', rows(t), {'KERNEL-NO-TAIL': 'FAIL'}))
    for name, got, want in cases:
        g = {row: st for st, row, _ in got}
        good = all(g.get(k) == v for k, v in want.items())
        ok += good
        print(f'{"PASS" if good else "FAIL"} RECORD-TAIL-PATCH-SELFTEST {name}: {g}')
    print(f'record-tail-patch-selftest: {ok} of {len(cases)} as wanted')
    return 0 if ok == len(cases) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: record-tail-patch.py ROOT | --selftest')
    bad = 0
    for st, row, why in rows(sys.argv[1]):
        print(f'{st} {row}: {why}')
        bad += st == 'FAIL'
    sys.exit(1 if bad else 0)
