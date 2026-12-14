#!/usr/bin/env python3
"""Exercise px68's unchanged replay corpus against userspace fsck and e2fsck.

--ext4 (X3): the same corpus on an ext4 base (mke2fs -t ext4 with every default feature but
ext3's and `extent` off, derived from dumpe2fs -h), whose journal inode is extent-mapped; the
rows are then journal-ext4-<case>.
"""
from pathlib import Path
import argparse
import json
import os
import runpy
import shutil
import subprocess


def run(argv):
    return subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, env={**os.environ, 'LC_ALL': 'C'})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('checker', type=Path)
    ap.add_argument('work', type=Path)
    ap.add_argument('--ext4', action='store_true')
    a = ap.parse_args()
    root = Path(__file__).resolve().parents[2]
    a.work.mkdir(parents=True, exist_ok=True)
    base = a.work / 'base.img'
    with base.open('wb') as f:
        f.truncate(32 * 1024 * 1024)
    if a.ext4:
        probe = a.work / 'defaults.img'
        with probe.open('wb') as f:
            f.truncate(32 * 1024 * 1024)
        assert run(['mke2fs', '-q', '-F', '-t', 'ext4', '-b', '4096', probe]).returncode == 0
        line = [l for l in run(['dumpe2fs', '-h', probe]).stdout.decode().splitlines() if l.startswith('Filesystem features:')]
        have = set(line[0].split(':', 1)[1].split()) if line else set()
        keep = {'extent', 'filetype', 'has_journal', 'large_file', 'sparse_super'}
        opts = ','.join(sorted('^' + x for x in have - keep) + sorted(keep - have))
        p = run(['mke2fs', '-q', '-F', '-t', 'ext4', '-O', opts, '-b', '4096', base])
    else:
        p = run(['mke2fs', '-q', '-F', '-t', 'ext3', '-b', '4096', base])
    assert p.returncode == 0, p.stdout
    api = runpy.run_path(str(root / 'tools/mkjournal'), run_name='px72_mkjournal')
    v = api['Vol'](str(base), 0)
    size, blocks = len(v.map), len(base.read_bytes()) // 4096
    v.f.close()
    results = []
    for row in (root / 'tests/mpx6-journal.d/replays').read_text().splitlines():
        if not row or row.startswith('#'):
            continue
        name, spec = row.split('|')
        for key, value in [('B1', blocks - 4), ('B2', blocks - 3), ('B3', blocks - 2), ('MAX2', size - 2)]:
            spec = spec.replace('@' + key, str(value))
        path = a.work / (name + '.spec')
        path.write_text(spec.replace(' ', '\n').replace('_', ' ') + '\n')
        damaged = a.work / (name + '.img')
        shutil.copyfile(base, damaged)
        p = run(['python3', '-I', root / 'tools/mkjournal', damaged, path])
        assert p.returncode == 0, p.stdout
        oracle, wolf = a.work / (name + '.oracle.img'), a.work / (name + '.wolf.img')
        shutil.copyfile(damaged, oracle)
        shutil.copyfile(damaged, wolf)
        original = damaged.read_bytes()
        en = run(['e2fsck', '-fn', oracle])
        wn = run([a.checker, '-fn', wolf])
        unchanged = wolf.read_bytes() == original
        ep = run(['e2fsck', '-fy', oracle])
        wp = run([a.checker, '-fy', wolf])
        vp = run(['e2fsck', '-fn', wolf])
        for phase, p in [('oracle-report', en), ('wolf-report', wn), ('oracle', ep), ('wolf', wp), ('verify', vp)]:
            (a.work / (name + '.' + phase + '.log')).write_bytes(p.stdout)
        eb, wb = oracle.read_bytes(), wolf.read_bytes()
        diffs = [i for i in range(len(eb)) if eb[i] != wb[i]]
        # Only wall-clock check/write timestamps and the mount counter are
        # non-layout choices; retain every other differing offset as a RED.
        unexpected = [i for i in diffs if not (1072 <= i < 1078 or 1088 <= i < 1092)]
        pending = int.from_bytes(original[1120:1124], 'little') & 4 != 0
        # These crafted home trees are consistent without replay. PAX's
        # report-only policy still refuses a pending recovery, explicitly.
        report_expected = 4 if pending else en.returncode
        policy = pending and en.returncode == 0
        okay = len(eb) == len(wb) and unchanged and en.returncode in (0, 4) and wn.returncode == report_expected and ep.returncode == wp.returncode and vp.returncode == 0 and not unexpected
        result = {'case': name, 'report_unchanged': unchanged, 'oracle_report': en.returncode, 'wolf_report': wn.returncode, 'oracle_rc': ep.returncode, 'wolf_rc': wp.returncode,
                  'verify_rc': vp.returncode, 'byte_differences': len(diffs),
                  'unexpected_offsets': unexpected[:30], 'pass': okay}
        result['report_expected'] = report_expected
        result['report_policy'] = 'pending-recovery-refuses-oracle-home-clean' if policy else None
        results.append(result)
        suffix = '-policy-pending-recovery-refuses-oracle-home-clean' if policy else ''
        print(('PASS ' if okay else 'FAIL ') + ('journal-ext4-' if a.ext4 else 'journal-') + name + suffix + ': ' + json.dumps(result), flush=True)
    (a.work / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    return int(any(not row['pass'] for row in results))


if __name__ == '__main__':
    raise SystemExit(main())
