#!/usr/bin/env python3
"""Read-only checker qualification on suite-generated images, never a mounted root.

mke2fs/e2fsck are executable oracles, not implementation sources. Every case
keeps the raw oracle status. Policy differences name their reason explicitly,
and so does a check stricter than the oracle's -fn mode; both logs are kept.
--row selects aggregate rows for an isolated plant, never silently skips one.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ROWS = ('FR-clean-profile', 'FR-super-magic', 'FR-super-geometry',
        'FR-gdt-overlap', 'FR-block-bitmap', 'FR-inode-bitmap', 'FR-directory',
        'FR-duplicate-name', 'FR-link-count', 'FR-dirty-state',
        'FR-journal-pending', 'FR-unsupported', 'FR-unchanged', 'FR-verdict-set')
EPOCH = '1700000000'
EXPECTED = {
    'FR-clean-profile': {'clean-ext2-1024', 'clean-ext2-2048', 'clean-ext2-4096', 'clean-ext2-byte-names', 'clean-ext3'},
    'FR-super-magic': {'invalid-primary-magic'},
    'FR-super-geometry': {'zero-bpg', 'zero-ipg', 'inode-size', 'inode-count', 'truncated-image'},
    'FR-gdt-overlap': {'bitmap-overlap', 'table-outside-group'},
    'FR-block-bitmap': {'block-bit-cleared', 'block-bit-set'},
    'FR-inode-bitmap': {'inode-bit-cleared', 'inode-bit-set'},
    'FR-directory': {'bad-directory-record-oracle-adds-operational-error', 'bad-directory-inode',
                     'bad-directory-type', 'directory-size', 'wrong-dotdot'},
    'FR-duplicate-name': {'duplicate-name-valid-targets',
                          'duplicate-name-across-blocks-stricter-check-oracle-fn-clean'},
    'FR-link-count': {'link-count'},
    'FR-dirty-state': {'dirty-policy-refuses-oracle-home-clean', 'error-policy-refuses-oracle-home-clean'},
    'FR-journal-pending': {'pending-empty-policy-refuses-oracle-unreplayed-home-clean',
                           'pending-committed-policy-refuses-oracle-unreplayed-home-clean'},
    'FR-unsupported': {'unsupported-feature', 'pending-orphan-chain', 'indexed-directory', 'external-attributes'},
}


def manifest_ok(generated, results, selected):
    groups = {row: {c['name'] for c in generated if c['row'] == row} for row in EXPECTED}
    return (groups == EXPECTED and len(generated) == sum(map(len, EXPECTED.values()))
            and len(results) == len(selected)
            and {r['name'] for r in results} == {c['name'] for c in selected}
            and len({r['name'] for r in results}) == len(results))


def run(argv):
    return subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=120,
                          env={**os.environ, 'LC_ALL': 'C',
                               'E2FSPROGS_FAKE_TIME': EPOCH, 'SHELL': '/bin/sh'})


def require(argv):
    p = run(argv)
    if p.returncode:
        raise RuntimeError((argv, p.returncode, p.stdout[-600:], p.stderr[-600:]))
    return p


def stamp(path):
    st = path.stat()
    return (st.st_size, st.st_mtime_ns, st.st_ctime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest())


def cases(work):
    """Derive offsets from the generated layout; mutate one property per clone."""
    api = runpy.run_path(str(HERE / 'corpus.py'), run_name='readonly_fixture')
    Image = api['Image']
    source = work / 'source'
    source.mkdir()
    (source / 'alpha').write_bytes(bytes(8192))
    os.link(source / 'alpha', source / 'hardlink')
    (source / 'symlink').symlink_to('alpha')
    (source / 'indirect').write_bytes(b'indirect\n' * 32768)
    for i in range(400):
        (source / ('z' + str(i).zfill(5))).write_bytes(b'')
    api['make'](work, 'mke2fs', 72)
    base = (work / 'base.img').read_bytes()
    out = []

    def add(row, name, raw, status, finding, oracle=None, policy=False, stricter=False):
        path = work / (name + '.img')
        path.write_bytes(raw)
        out.append(dict(row=row, name=name, path=str(path), status=status,
                        finding=finding, oracle=oracle, policy=policy, stricter=stricter,
                        sha256=hashlib.sha256(raw).hexdigest()))

    def change(row, name, fn, status, finding, oracle=None, policy=False, stricter=False):
        im = Image(base)
        fn(im)
        add(row, name, bytes(im.b), status, finding, oracle, policy, stricter)

    bad = bytearray(base); bad[1080] = 0
    add('FR-clean-profile', 'clean-ext2-4096', bytes(bad), 0, '0 findings', 0)
    def byte_names(im):
        locations = {name: im.named(name)[1] for name in ('alpha', 'beta')}
        for name, key in [('alpha', b'\xffa'), ('beta', b'\xffb')]:
            at = locations[name]
            im.put(at + 6, len(key), 1)
            im.b[at + 8:at + 8 + len(key)] = key
    change('FR-clean-profile', 'clean-ext2-byte-names', byte_names, 0, '0 findings', 0)
    for bs in (1024, 2048):
        path = work / ('small-' + str(bs) + '.img')
        with path.open('wb') as f:
            f.truncate(16 << 20)
        require(['mke2fs', '-q', '-F', '-t', 'ext2', '-b', bs, '-I', '256',
                 '-O', 'filetype,sparse_super,large_file,^resize_inode,^dir_index', path])
        add('FR-clean-profile', 'clean-ext2-' + str(bs), path.read_bytes(), 0, '0 findings', 0)
    change('FR-super-magic', 'invalid-primary-magic', lambda im: im.put(1080, 0, 2),
           8, 'superblock magic')
    for name, offset, value, width in [('zero-bpg', 32, 0, 4),
                                       ('zero-ipg', 40, 0, 4),
                                       ('inode-size', 88, 127, 2),
                                       ('inode-count', 0, 1, 4)]:
        change('FR-super-geometry', name, lambda im, o=offset, v=value, w=width:
               im.put(1024 + o, v, w), 8, 'geometry')
    add('FR-super-geometry', 'truncated-image', base[:-4096], 8, 'truncated filesystem')
    change('FR-gdt-overlap', 'bitmap-overlap', lambda im:
           im.put(im.gdt + 4, im.u(im.gdt)), 8, 'group descriptor')
    change('FR-gdt-overlap', 'table-outside-group', lambda im:
           im.put(im.gdt + 8, im.u(1028)), 8, 'group descriptor')
    legacy_rows = {
        'FR-block-bitmap': [('block-bit-cleared', 'Block bitmap'), ('block-bit-set', 'Block bitmap')],
        'FR-inode-bitmap': [('inode-bit-cleared', 'Inode bitmap'), ('inode-bit-set', 'Inode bitmap')],
        'FR-directory': [('bad-directory-record', 'malformed record'),
                         ('bad-directory-inode', 'deleted/unused inode'),
                         ('bad-directory-type', 'incorrect filetype'),
                         ('directory-size', 'i_size')],
        'FR-link-count': [('link-count', 'ref count')],
    }
    for row, names in legacy_rows.items():
        for name, finding in names:
            # Pinned -fn sets its operational-error bit too (12 = 4|8);
            # PAX refuses the malformed record with 4 alone.
            odd = name == 'bad-directory-record'
            add(row, name + '-oracle-adds-operational-error' if odd else name,
                (work / (name + '.img')).read_bytes(), 4, finding, 12 if odd else 4)
    im = Image(base)
    branch = im.named('branch')[0]
    dotdot = next(at for text, _, at in im.entries(branch) if text == '..')
    change('FR-directory', 'wrong-dotdot', lambda x: x.put(dotdot, branch),
           4, "'..'", 4)

    def duplicate(im):
        _, at = im.named('alpha')
        im.put(at + 6, 4, 1)
        im.b[at + 8:at + 12] = b'beta'
    # References/allocation remain unchanged: a dedicated name check is required.
    change('FR-duplicate-name', 'duplicate-name-valid-targets', duplicate,
           4, 'duplicate name', 4)
    def cross_block(im):
        _, first = im.named('beta')
        _, last = im.named('z00399')
        assert first // im.bs != last // im.bs, 'fixture must span directory blocks'
        im.put(last + 6, 4, 1)
        im.b[last + 8:last + 12] = b'beta'
    # e2fsck(8): only -D detects duplicate names in a directory, which it
    # "normally does not enforce"; pinned -fn returns 0 here. PAX refuses.
    change('FR-duplicate-name', 'duplicate-name-across-blocks-stricter-check-oracle-fn-clean',
           cross_block, 4, 'duplicate name', 0, stricter=True)
    change('FR-dirty-state', 'dirty-policy-refuses-oracle-home-clean',
           lambda im: im.put(1082, 0, 2), 4, 'not clean', 0, True)
    change('FR-dirty-state', 'error-policy-refuses-oracle-home-clean',
           lambda im: im.put(1082, 3, 2), 4, 'records errors', 0, True)
    change('FR-unsupported', 'unsupported-feature',
           lambda im: im.put(1120, im.u(1120) | 128), 8, 'features')
    change('FR-unsupported', 'pending-orphan-chain', lambda im: im.put(1256, 12),
           4, 'orphan chain')
    change('FR-unsupported', 'indexed-directory',
           lambda im: im.put(im.ino(branch) + 32, 4096), 4, 'indexed directory')
    change('FR-unsupported', 'external-attributes',
           lambda im: im.put(im.ino(im.named('alpha')[0]) + 104, im.u(1028) - 1),
           4, 'external attribute')
    ext3 = work / 'journal-base.img'
    with ext3.open('wb') as f:
        f.truncate(32 << 20)
    require(['mke2fs', '-q', '-F', '-t', 'ext3', '-b', '4096',
             '-O', 'filetype,sparse_super,large_file,^resize_inode,^dir_index', ext3])
    add('FR-clean-profile', 'clean-ext3', ext3.read_bytes(), 0, '0 findings', 0)
    for name, spec in [
            ('pending-empty-policy-refuses-oracle-unreplayed-home-clean', 'start 1 0\nrecover\n'),
            ('pending-committed-policy-refuses-oracle-unreplayed-home-clean',
             'start 1 1\ntx\nwrite 8188 a1\ncommit\nrecover\n')]:
        image = work / (name + '.img')
        shutil.copyfile(ext3, image)
        recipe = work / (name + '.spec')
        recipe.write_text(spec)
        require([sys.executable, '-I', ROOT / 'tools/mkjournal', image, recipe])
        add('FR-journal-pending', name, image.read_bytes(), 4, 'needs recovery', 0, True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('checker', type=Path)
    ap.add_argument('work', type=Path)
    ap.add_argument('--row', action='append', choices=ROWS)
    a = ap.parse_args()
    a.checker = a.checker.resolve()
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=False)
    wanted = a.row or list(ROWS)
    generated = cases(a.work)
    (a.work / 'manifest.json').write_text(json.dumps(generated, indent=2) + '\n')
    # Evidence-only rows observe every case even when a plant selects only them.
    selected = [c for c in generated if c['row'] in wanted or
                any(r in wanted for r in ('FR-unchanged', 'FR-verdict-set'))]
    results = []
    for c in selected:
        path = Path(c['path'])
        try:
            oracle = a.work / (c['name'] + '.oracle.img')
            shutil.copyfile(path, oracle)
            before = stamp(path)
            en = run(['e2fsck', '-fn', oracle])
            wn = run([a.checker, '-fn', path])
            for phase, p in [('oracle', en), ('checker', wn)]:
                (a.work / (c['name'] + '.' + phase + '.stdout.log')).write_bytes(p.stdout)
                (a.work / (c['name'] + '.' + phase + '.stderr.log')).write_bytes(p.stderr)
            output = (wn.stdout + wn.stderr).decode(errors='replace')
            why = []
            if wn.returncode != c['status']:
                why.append(f"checker status {wn.returncode}, expected {c['status']}")
            if c['finding'] not in output:
                why.append('missing finding: ' + c['finding'])
            if c['oracle'] is not None and en.returncode != c['oracle']:
                why.append(f"oracle status {en.returncode}, expected {c['oracle']}")
            if c['policy'] and str(path) not in output:
                why.append('state refusal must name the device/image')
            enforced = None
            if c['stricter']:
                # -fn and -D are incompatible; the oracle's -D mode, on a
                # disposable clone only, must find what its -fn accepts.
                clone = a.work / (c['name'] + '.oracle-D.img')
                shutil.copyfile(path, clone)
                ed = run(['e2fsck', '-fyD', clone])
                (a.work / (c['name'] + '.oracle-D.stdout.log')).write_bytes(ed.stdout)
                (a.work / (c['name'] + '.oracle-D.stderr.log')).write_bytes(ed.stderr)
                enforced = ed.returncode
                if ed.returncode != 1 or b'non-unique filename' not in ed.stdout:
                    why.append(f'oracle -fyD status {ed.returncode} does not confirm the duplicate')
            unchanged = before == stamp(path)
            results.append(dict(name=c['name'], row=c['row'], pass_=not why,
                                errors=why, oracle_status=en.returncode,
                                checker_status=wn.returncode, unchanged=unchanged,
                                policy=c['policy'], stricter=c['stricter'],
                                oracle_enforced_status=enforced, output=output))
            print(('CASE_PASS ' if not why else 'CASE_FAIL ') + c['name'] + ': ' + '; '.join(why), flush=True)
        except Exception as e:
            results.append(dict(name=c['name'], row=c['row'], pass_=False,
                                errors=[repr(e)], unchanged=False))
            print('CASE_FAIL ' + c['name'] + ': ' + repr(e), flush=True)
    verdicts = {}
    for row in wanted:
        if row == 'FR-unchanged':
            okay = bool(results) and all(r['unchanged'] for r in results)
        elif row == 'FR-verdict-set':
            okay = manifest_ok(generated, results, selected)
        else:
            family = [r for r in results if r['row'] == row]
            okay = bool(family) and all(r['pass_'] for r in family)
        verdicts[row] = okay
        print(('PASS ' if okay else 'FAIL ') + row, flush=True)
    (a.work / 'results.json').write_text(json.dumps(dict(cases=results, verdicts=verdicts), indent=2) + '\n')
    return int(not all(verdicts.values()))


if __name__ == '__main__':
    raise SystemExit(main())
