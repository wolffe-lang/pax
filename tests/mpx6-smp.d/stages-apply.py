#!/usr/bin/env python3
# tests/mpx6-smp.d/stages-apply.py — every image that tests/mpx6-smp builds from a changed copy of the kernel can be
# staged from the kernel as it is. No compiler, and a second or two, so the plan job runs it on every run. Row:
#   STAGES-APPLY  the test tree is made as tools/build-kernel --test-words makes it (kernel/ and boot/ copied, testwords,
#                 lockled and frameaudit in place, ledger.patch and record-tail.patch applied), and each *-stage.py here,
#                 found by its name, ends with 0 on that tree and says what WHOLE has for it, word for word.
#                 And the two images that a patch alone makes: detail.patch applies to kernel/ and boot/ as they are
#                 (--klock-detail), pickwork.patch to the test tree (--test-pickwork). A *.patch here that is in none of
#                 these ways is red.
# The words matter: a stage may end with 0 on a tree it does not know and put in a hook that answers -ENOSYS, or one for an
# older tree. Its boots are red then, but only where the suite runs. A new stage that says something needs its line in WHOLE.
# It does not show that a staged tree compiles.
# Usage: stages-apply.py ROOT (exit 1 if the row is red) | --selftest.
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = 'tests/mpx6-smp.d'
WHOLE = {  # what a stage says when it has staged all it has; a stage that is not here says nothing
    'acct': 'acct-stage: the deferred charge hook',
    'rp3b': 'rp3b-stage: a held store leaves at the permit\'s open: 1, at the wake\'s fence: 1\n'
            'rp3b-stage: a memory call\'s commit held when marked: 1\n'
            'rp3b-stage: the test answer in the dispatch',
    'readoff': 'readoff-stage: the test reader staged; the tree has the descriptor sequence: True, the bar: True, the wait: True, '
               'an answer of its own held still: True',
}
TEST, DETAIL, PICKWORK = ('ledger.patch', 'record-tail.patch'), 'detail.patch', 'pickwork.patch'


def patched(root, tree, p):
    """The patch `p` on the copy at `tree`, its context exact, as tools/build-kernel does it; what went wrong, or ''."""
    r = subprocess.run(['git', 'apply', str((root / HERE / p).resolve())], cwd=tree, capture_output=True, text=True,
                       env={**os.environ, 'GIT_CEILING_DIRECTORIES': str(tree.parent.resolve())})
    return f'{p} does not apply: ' + (r.stderr.strip().splitlines() or ['?'])[0] if r.returncode else ''


def test_tree(root, tw):
    """tools/build-kernel --test-words' tree at `tw`; what went wrong, or ''."""
    shutil.copytree(root / 'kernel', tw / 'kernel', symlinks=True)
    shutil.copytree(root / 'boot', tw / 'boot')
    for m in ('testwords', 'lockled', 'frameaudit'):
        (tw / 'kernel' / m).mkdir(exist_ok=True)
        shutil.copyfile(root / HERE / f'{m}.lu', tw / 'kernel' / m / f'{m}.lu')
    return next(filter(None, (patched(root, tw, p) for p in TEST)), '')


def row(root, whole=WHOLE):
    """(whether it is green, what the row says)."""
    root = pathlib.Path(root)
    stages = sorted((root / HERE).glob('*-stage.py'))
    names = [s.name[:-len('-stage.py')] for s in stages]
    if not stages:
        return False, f'no *-stage.py in {HERE}'
    why = [f'WHOLE has {n}, and there is no {n}-stage.py' for n in sorted(set(whole) - set(names))]
    with tempfile.TemporaryDirectory(prefix='stages-') as t:
        t = pathlib.Path(t)
        known = {*TEST, DETAIL, PICKWORK}
        why += [f'{p.name} is in no way that this row knows' for p in sorted((root / HERE).glob('*.patch')) if p.name not in known]
        for d in ('kernel', 'boot'):
            shutil.copytree(root / d, t / 'klock-detail' / d, symlinks=True)
        why += filter(None, [patched(root, t / 'klock-detail', DETAIL)])
        bad = test_tree(root, t / 'test-words')
        if bad:
            return False, '; '.join(why + [bad])
        for n, s in zip(names, stages):
            r = subprocess.run([sys.executable, '-I', '-B', str(s.resolve()), str(t / 'test-words'), str(t / n)], capture_output=True, text=True)
            said, want = r.stdout.strip(), whole.get(n, '')
            if r.returncode:
                why.append(f'{n} does not apply: ' + (r.stderr.strip().splitlines() or [f'exit {r.returncode}'])[-1])
            elif said != want:
                why.append(f'{n} applies but says {said!r}, not {want!r}')
            elif not (t / n / 'kernel').is_dir():
                why.append(f'{n} left no kernel/')
        why += filter(None, [patched(root, t / 'test-words', PICKWORK)])  # last: the stages take the tree without it
    return not why, '; '.join(why) or f'{len(names)} stages apply whole to the test tree of this kernel: ' + ' '.join(names) + f'; {DETAIL} and {PICKWORK} apply'


def selftest():
    def stage(old, new, said=''):
        return ('import pathlib, shutil, sys\na, b = map(pathlib.Path, sys.argv[1:])\nshutil.copytree(a, b)\n'
                f'p = b / "kernel/m/m.lu"\nt = p.read_text()\nif t.count({old!r}) != 1:\n    raise ValueError("m: expected one " + {old!r})\n'
                f'p.write_text(t.replace({old!r}, {new!r}))\n' + (f'print({said!r})\n' if said else ''))
    hook = ('import pathlib, shutil, sys\na, b = map(pathlib.Path, sys.argv[1:])\nshutil.copytree(a, b)\n'
            'print("two: the hook" if "fn two(" in (b / "kernel/m/m.lu").read_text() else "two: not in this tree")\n')
    patch = 'diff --git a/{0} b/{0}\n--- a/{0}\n+++ b/{0}\n@@ -1,2 +1,3 @@\n {1}\n+x\n {2}\n'
    good = {
        'kernel/m/m.lu': 'fn one(a: u64) {\n}\nfn two() {\n}\n', 'kernel/k/k.lu': 'a\nb\n', 'kernel/d/d.lu': 'e\nf\n', 'kernel/w/w.lu': 'g\nh\n', 'boot/b.S': 'c\nd\n',
        f'{HERE}/testwords.lu': 't\n', f'{HERE}/lockled.lu': 'l\n', f'{HERE}/frameaudit.lu': 'f\n',
        f'{HERE}/ledger.patch': patch.format('kernel/k/k.lu', 'a', 'b'), f'{HERE}/record-tail.patch': patch.format('boot/b.S', 'c', 'd'),
        f'{HERE}/detail.patch': patch.format('kernel/d/d.lu', 'e', 'f'), f'{HERE}/pickwork.patch': patch.format('kernel/w/w.lu', 'g', 'h'),
        f'{HERE}/one-stage.py': stage('fn one(a: u64) {', 'fn one(a: u64) { // staged'), f'{HERE}/two-stage.py': hook}
    whole = {'two': 'two: the hook'}
    cases = [  # what is changed in the tree (None: the file is gone), and the text wanted of a red row
        ('green', {}, None),
        ('a function has a word more', {'kernel/m/m.lu': 'fn one(a: u64, root: bool) {\n}\nfn two() {\n}\n'}, 'one does not apply: ValueError: m: expected one'),
        ('a stage that ends with 0 and puts in nothing', {'kernel/m/m.lu': 'fn one(a: u64) {\n}\nfn too() {\n}\n'}, "two applies but says 'two: not in this tree'"),
        ('a new stage that applies and says nothing', {f'{HERE}/three-stage.py': stage('fn two() {', 'fn two() { // 3')}, None),
        ('a new stage that does not apply', {f'{HERE}/three-stage.py': stage('fn three() {', '')}, 'three does not apply'),
        ('a new stage whose words nobody wrote down', {f'{HERE}/three-stage.py': stage('fn two() {', '', 'three: staged')}, "three applies but says 'three: staged', not ''"),
        ('a stage is gone', {f'{HERE}/two-stage.py': None}, 'there is no two-stage.py'),
        ('no stage at all', {f'{HERE}/one-stage.py': None, f'{HERE}/two-stage.py': None}, 'no *-stage.py'),
        ('the ledger does not apply', {'kernel/k/k.lu': 'a\nz\n'}, 'ledger.patch does not apply'),
        ('the record tail does not apply', {'boot/b.S': 'z\nd\n'}, 'record-tail.patch does not apply'),
        ('the detail does not apply', {'kernel/d/d.lu': 'e\nz\n'}, 'detail.patch does not apply'),
        ('the detail is told of when the ledger fails too', {'kernel/d/d.lu': 'e\nz\n', 'kernel/k/k.lu': 'a\nz\n'}, 'detail.patch does not apply: error: patch failed: kernel/d/d.lu:1; ledger.patch'),
        ('the work counter does not apply', {'kernel/w/w.lu': 'g\nz\n'}, 'pickwork.patch does not apply'),
        ('the work counter goes on the test tree', {f'{HERE}/pickwork.patch': 'diff --git a/kernel/k/k.lu b/kernel/k/k.lu\n--- a/kernel/k/k.lu\n+++ b/kernel/k/k.lu\n@@ -1,3 +1,4 @@\n a\n x\n+y\n b\n'}, None),
        ('the detail goes on the kernel as it is', {f'{HERE}/detail.patch': 'diff --git a/kernel/k/k.lu b/kernel/k/k.lu\n--- a/kernel/k/k.lu\n+++ b/kernel/k/k.lu\n@@ -1,3 +1,4 @@\n a\n x\n+y\n b\n'}, 'detail.patch does not apply'),
        ('a patch is gone', {f'{HERE}/pickwork.patch': None}, 'pickwork.patch does not apply'),
        ('a patch nobody named', {f'{HERE}/fifth.patch': 'x\n'}, 'fifth.patch is in no way'),
        ('a stage that leaves nothing', {f'{HERE}/one-stage.py': 'pass\n'}, 'one left no kernel/'),
    ]
    bad = 0
    for name, change, want in cases:
        with tempfile.TemporaryDirectory(prefix='stages-') as t:
            for rel, text in {**good, **change}.items():
                if text is not None:
                    p = pathlib.Path(t, rel)
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(text)
            ok, said = row(t, whole)
        if ok != (want is None) or (want and want not in said):
            bad += 1
            print(f'FAIL STAGES-APPLY-SELFTEST {name}: {"green" if ok else "red"}: {said}')
    print(f'{"FAIL" if bad else "PASS"} STAGES-APPLY-SELFTEST: {len(cases) - bad} of {len(cases)} cases')
    return 1 if bad else 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: stages-apply.py ROOT | --selftest')
    green, what = row(sys.argv[1])
    print(f'{"PASS" if green else "FAIL"} STAGES-APPLY: {what}')
    sys.exit(0 if green else 1)
