#!/usr/bin/env python3
"""Every CI job that reaches tools/disktools restores its packages from a cache keyed on the pin (pax#699).
tools/disktools fetches the packages user/disktools.pin names (fdisk, libfdisk1, dosfstools and their libraries) into
$PAX_CACHE/disktools-<digest of the pin>/debs, from archive.ubuntu.com and then Launchpad, each by its sha256. The
pinned fdisk and libfdisk1 have left archive.ubuntu.com's pool, so a job that fetches them depends on Launchpad alone,
and on 2026-12-08 a Launchpad outage turned unrelated pull requests red before any row ran. A job that restores the
packages from a cache fetches nothing, and tools/disktools still hashes every package against the pin before it
unpacks one, so a restored cache can only hold bytes the pin names. Only `debs/` is cached, never the unpacked root.
    python3 -I tests/ci-caches.py [WORKFLOW]   every job that reaches tools/disktools
    python3 -I tests/ci-caches.py --selftest   the check's own proof
A job reaches tools/disktools when its steps name it, or name a tracked file under tools/ or tests/ that does (the
closure, through test helpers in a `.d` directory whose test names them). Files that name it only as data (the CI
planner and its map, the budget data, this check) are not callers.
Rows (one word names each, so a plant's record can be held to it by name):
  disktools-cache/<job>   the job has an actions/cache step whose path is `.pax-cache/disktools-*/debs` and whose key
                          is `disktools-${{ hashFiles('user/disktools.pin') }}`
  disktools-cache/reach   the closure found the callers (a check that finds none checks nothing)
Ends `ci-caches: N of M rows FAIL` (exit 1) or `ci-caches: all M rows PASS` (exit 0).
"""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github/workflows/ci.yml'
TOOL = 'tools/disktools'
CACHE_PATH = '.pax-cache/disktools-*/debs'
CACHE_KEY = "disktools-${{ hashFiles('user/disktools.pin') }}"
# Files that name tools/disktools, or a caller of it, only as data, never to run it.
NOT_CALLERS = {
    'tools/ci-plan': 'the planner maps paths to suites',
    'tools/ci-tiers.map': 'the map the planner reads',
    'tools/ci-covered': 'reads the map',
    'tests/ci-plan': "the planner's rows",
    'tests/ci-caches.py': 'this check',
    'tests/ci-budgets.py': "names the journal's suite to find its jobs in the workflow, never runs it (pax#846)",
    'tests/fetch-retry-selftest': 'lists the fetch sites it checks, tools/disktools among them',
    'tests/tool-bytecode-selftest': 'copies tools/mkdisk to show loading it writes no bytecode; builds no disk',
}
# Data, never run: a file with one of these suffixes calls nothing.
DATA = ('.txt', '.json', '.md', '.tsv', '.csv', '.conf', '.pin', '.list', '.map', '.expected')


def jobs(text):
    """Each job of the workflow's `jobs:` map and its body."""
    body = text.split('\njobs:\n', 1)[1]
    return [(m[1], m[2]) for m in
            re.finditer(r'^  ([A-Za-z0-9_-]+):[ \t]*\n((?:(?:    .*|[ \t]*)\n)*)', body, re.M)]


def names(text, path):
    """Whether TEXT names PATH as a path (not as part of a longer name)."""
    return re.search(r'(?<![\w.-])' + re.escape(path) + r'(?![\w.-])', text) is not None


def code(text):
    """TEXT without its comment lines: a path named in a comment is not a call."""
    return '\n'.join(l for l in text.splitlines() if not l.lstrip().startswith('#'))


def names_any(text, paths):
    """Whether TEXT names any of PATHS: as a path (`tools/mkdisk`), or, for a tool, as its own name joined to the
    tools directory on one line (`os.path.join(HERE, "disktools")`, `TOOLS / "disktools"`). One search per form."""
    alt = '|'.join(re.escape(p) for p in sorted(paths, key=len, reverse=True))
    if re.search(r'(?<![\w.-])(?:' + alt + r')(?![\w.-])', text):
        return True
    tools = [p[len('tools/'):] for p in paths if p.startswith('tools/') and '/' not in p[len('tools/'):]]
    if not tools:
        return False
    alt = '|'.join(re.escape(t) for t in sorted(tools, key=len, reverse=True))
    return re.search(r'\b(?:HERE|TOOLS|tools)\b[^\n]{0,40}["\'](?:' + alt + r')["\']', text) is not None


def reach(files):
    """The tracked files that run tools/disktools, directly or through one another. FILES: {path: text}."""
    found = {TOOL}
    frontier = {TOOL}
    while frontier:
        new = set()
        for path, text in files.items():
            if path in found or path in NOT_CALLERS or path.startswith('tests/ci-budgets.d/'):
                continue
            if names_any(text, frontier):
                new.add(path)
        for path in found | new:
            m = re.match(r'(tests/[^/]+)\.d/(.+)$', path)
            if m and m[1] in files and m[1] not in found | new and m[1] not in NOT_CALLERS:
                if names(files[m[1]], path) or Path(m[2]).name in files[m[1]]:
                    new.add(m[1])
        found |= new
        frontier = new
    return found


def cache_steps(job_body):
    """The text of each actions/cache step of a job."""
    return [m[0] for m in re.finditer(r'^      - uses: actions/cache@\S+\n(?:(?:        .*|[ \t]*)\n)*', job_body, re.M)]


def has_store_cache(job_body):
    for step in cache_steps(job_body):
        key = re.search(r'^          key:[ \t]*(.*?)[ \t]*$', step, re.M)
        paths = re.search(r'^          path:[ \t]*(.*?)\n((?:            .*\n)*)', step, re.M)
        listed = []
        if paths:
            listed = [paths[1]] if paths[1] not in ('|', '>') else [l.strip() for l in paths[2].splitlines()]
        if key and key[1] == CACHE_KEY and CACHE_PATH in listed:
            return True
    return False


def check(text, callers):
    rows = []
    for job, body in jobs(text):
        if not names_any(code(body), callers):
            continue
        ok = has_store_cache(body)
        rows.append((ok, '%s disktools-cache/%s%s' % (
            'PASS' if ok else 'FAIL', job, ' restores %s by the pin' % CACHE_PATH if ok else
            ' reaches tools/disktools but restores no %s keyed %s (pax#699)' % (CACHE_PATH, CACHE_KEY))))
    return rows


def tracked():
    out = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-z', 'tools', 'tests'], capture_output=True, check=True)
    files = {}
    for p in out.stdout.decode().split('\0'):
        if p and not p.endswith(DATA):
            f = ROOT / p
            try:
                if f.stat().st_size <= 2 << 20:
                    files[p] = code(f.read_text(errors='replace'))
            except OSError:
                pass
    return files


def selftest():
    step = ('      - uses: actions/cache@v4\n        with:\n          path: |\n            .pax-cache/limine-*\n'
            '            %s\n          key: %s\n') % (CACHE_PATH, CACHE_KEY)
    flow = ('name: t\non: push\njobs:\n'
            '  direct:\n    runs-on: ubuntu-24.04\n    steps:\n' + step + '      - run: tools/disktools sfdisk --help\n\n'
            '  through:\n    runs-on: ubuntu-24.04\n    steps:\n' + step.replace('|\n            .pax-cache/limine-*\n            ', '') +
            '      - run: tests/disk-row\n'
            '  missing:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: tools/mkdisk out\n'
            '  other-path:\n    runs-on: ubuntu-24.04\n    steps:\n' + step.replace(CACHE_PATH, '.pax-cache/disktools-*') +
            '      - run: tools/disktools x\n'
            '  other-key:\n    runs-on: ubuntu-24.04\n    steps:\n' + step.replace(CACHE_KEY, 'disktools-1') +
            '      - run: tools/disktools x\n'
            '  unrelated:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: tools/mkdisktools out\n')
    files = {'tools/disktools': '', 'tools/mkdisk': '"$PAX_ROOT/tools/disktools" sfdisk',
             'tests/disk-row': 'run(ROOT / "tests/disk-row.d/part.py")', 'tests/disk-row.d/part.py': 'tools/mkdisk',
             'tools/ci-plan': 'tools/disktools census', 'tools/mkdisktools': 'make the disk tools',
             'tools/root-crash': 'dt = os.path.join(HERE, "disktools")',
             'tools/qemu-run': '# a disk made by tools/mkdisk --gpt',
             'tools/distribution-root': "put(name, (identity/'disktools'/name).read_bytes())"}
    callers = reach({p: code(t) for p, t in files.items()})
    want_callers = {'tools/disktools', 'tools/mkdisk', 'tests/disk-row.d/part.py', 'tests/disk-row', 'tools/root-crash'}
    got = {line.split()[1][len('disktools-cache/'):]: ok for ok, line in check(flow, callers)}
    want = {'direct': True, 'through': True, 'missing': False, 'other-path': False, 'other-key': False}
    cases = [('reach', callers == want_callers, '%s' % sorted(callers)), ('jobs', got == want, '%s' % got)]
    failed = False
    for name, ok, detail in cases:
        print('%s disktools-cache/selftest %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': ' + detail))
        failed |= not ok
    return failed


def main(argv):
    if argv == ['--selftest']:
        return 1 if selftest() else 0
    workflow = Path(argv[0]) if argv else WORKFLOW
    callers = reach(tracked())
    rows = check(workflow.read_text(), callers)
    rows.append((len(callers) > 1, '%s disktools-cache/reach %d files run tools/disktools, %d jobs reach it' % (
        'PASS' if len(callers) > 1 else 'FAIL', len(callers) - 1, len(rows))))
    for _, line in rows:
        print(line)
    bad = sum(not ok for ok, _ in rows)
    print('ci-caches: %d of %d rows FAIL' % (bad, len(rows)) if bad else 'ci-caches: all %d rows PASS' % len(rows))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
