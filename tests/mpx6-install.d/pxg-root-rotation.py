#!/usr/bin/env python3
"""Exercise the built client's trust entry points; never sign production metadata."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
INITIAL = '2026-12-13T12:00:00Z'
ROTATION = '2026-12-14T12:00:00Z'
ANCHOR = 'usr/share/paxage/pax.root.json'


def require(condition, row, detail=''):
    if not condition:
        raise AssertionError(f'{row}: {detail}' if detail else row)


def client(pxg, row, *args, now=INITIAL, refusal=None):
    result = subprocess.run([pxg, *args, '--now', now], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=30, check=False)
    ok = (result.returncode == 0 and not result.stderr if refusal is None else
          result.returncode == 1 and not result.stdout and result.stderr.strip() == f'paxage: {refusal}')
    require(ok, row, f'exit={result.returncode} stdout={result.stdout!r} stderr={result.stderr!r}')


def active_generation(state):
    generation = json.loads((state / 'current').read_bytes())['generation']
    return state / f'g{generation}'


def trusted_root(state):
    return (active_generation(state) / 'root.json').read_bytes()


def signed_only_by(candidate, key_ids):
    # Only called on a root freshly generated in the disposable test-only repository.
    envelope = json.loads(candidate)
    envelope['signatures'] = [sig for sig in envelope['signatures'] if sig['keyid'] in key_ids]
    return json.dumps(envelope, separators=(',', ':'), sort_keys=True).encode()


def production_bootstrap(pxg, work, repo):
    # Read the same archive entry that the image would ship, not a second anchor copy.
    codec = runpy.run_path(str(ROOT / 'tools/distribution-root'))
    rows = {}
    codec['install_paxage_root'](rows)
    archive = work / 'anchor.cpio'
    codec['write_cpio'](rows, archive)
    packed = codec['read_cpio'](archive.read_bytes())
    check = runpy.run_path(str(ROOT / 'tests/distribution'))['check_paxage_root']
    check({name: ([0, mode, uid, gid], data) for name, (mode, uid, gid, data) in packed.items()})
    anchor = work / 'production.root.json'
    anchor.write_bytes(packed[ANCHOR][3])
    state = work / 'production-bootstrap-state'
    # Bootstrap itself reads only the pinned file. The disposable repo has no production keys or metadata.
    client(pxg, 'I-pxg-production-root-bootstrap', 'bootstrap', '--repo', repo, '--root', anchor, '--state', state)
    require(trusted_root(state) == anchor.read_bytes(), 'I-pxg-production-root-bootstrap', 'trusted bytes changed')
    print('PASS I-pxg-production-root-bootstrap')
    return json.loads(anchor.read_bytes())['signed']['roles']['root']


def package(pxg, work):
    source, output = work / 'package-source', work / 'package-out'
    source.mkdir()
    output.mkdir()
    (source / 'rotation.txt').write_text('test-only rotation fixture\n')
    info = work / 'rotation.buildinfo'
    info.write_text('buildinfo { test_only: true, name: "rotation", version: "1-1" }\n')
    digest = hashlib.sha256(info.read_bytes()).hexdigest()
    template = work / 'rotation.template'
    template.write_text(f'''manifest {{ schema: 1, features: [], name: "rotation", version: "1-1",
arch: "x86_64", slot: "default", license: "GPL-3.0-or-later",
sources: [source {{ name: "test-source", sha256: "{'0' * 64}", length: 0 }}],
buildinfo: "{digest}", installed_bytes: 0, installed_inodes: 0,
requires: [], optional: [], provides: [], conflicts: [], replaces: [], files: [], configs: [], actions: [] }}
''')
    result = subprocess.run([pxg, 'pack', source, template, output, '--epoch', '100'],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30, check=False)
    require(result.returncode == 0 and not result.stderr, 'I-pxg-root-rotation-fixture', result.stderr.strip())
    return output / 'rotation-1-1.manifest', info


def rehearsal(pxg, work, repo, policy):
    url = repo.as_uri()
    old_keys = work / 'old-test-only-keys'
    fixture = 'I-pxg-root-rotation-fixture'
    client(pxg, fixture, 'repo', 'keygen', '--keys', old_keys)
    client(pxg, fixture, 'repo', 'init', '--repo', url, '--keys', old_keys)
    root1 = repo / 'metadata/1.root.json'
    root2 = repo / 'metadata/2.root.json'
    old_bytes = root1.read_bytes()
    role = json.loads(old_bytes)['signed']['roles']['root']
    require((role['threshold'], len(role['keyids'])) == (policy['threshold'], len(policy['keyids'])),
            fixture, 'test anchor uses a different threshold policy')
    require(not set(role['keyids']) & set(policy['keyids']), fixture, 'test keys overlap production')
    manifest, info = package(pxg, work)
    client(pxg, fixture, 'repo', 'publish', '--repo', url, '--keys', old_keys, '--version', '1',
           '--manifest', manifest, '--buildinfo', info)
    state = work / 'rotation-state'
    client(pxg, fixture, 'bootstrap', '--repo', url, '--root', root1, '--state', state)
    client(pxg, fixture, 'update', '--repo', url, '--state', state)
    require(trusted_root(state) == old_bytes, fixture, 'initial update did not retain root 1')

    new_keys = work / 'new-test-only-keys'
    client(pxg, fixture, 'repo', 'keygen', '--keys', new_keys, now=ROTATION)
    client(pxg, fixture, 'repo', 'rotate', '--repo', url, '--old-keys', old_keys, '--keys', new_keys,
           '--version', '2', now=ROTATION)
    good = root2.read_bytes()
    new_role = json.loads(good)['signed']['roles']['root']
    old_ids = set(role['keyids'])
    new_ids = set(new_role['keyids'])
    require(not new_ids & (old_ids | set(policy['keyids'])), fixture, 'new root keys were not all replaced')
    require((new_role['threshold'], len(new_ids)) == (policy['threshold'], len(policy['keyids'])),
            fixture, 'new root uses a different threshold policy')
    client(pxg, fixture, 'repo', 'publish', '--repo', url, '--keys', new_keys, '--version', '2',
           '--root-version', '2', '--manifest', manifest, '--buildinfo', info, now=ROTATION)

    pointer = (state / 'current').read_bytes()
    for missing, signers in (('old', new_ids), ('new', old_ids)):
        row = f'I-pxg-root-rotation-{missing}-threshold'
        root2.write_bytes(signed_only_by(good, signers))
        client(pxg, row, 'update', '--repo', url, '--state', state, now=ROTATION,
               refusal=f'root: root-{missing}-threshold')
        require((state / 'current').read_bytes() == pointer and trusted_root(state) == old_bytes,
                row, 'refused update changed trusted state')
        print(f'PASS {row}')
    root2.write_bytes(signed_only_by(good, new_ids))

    client(pxg, 'I-pxg-root-rotation', 'update', '--repo', url, '--state', state, now=ROTATION)
    accepted = trusted_root(state)
    observed = json.loads(accepted)['signed']['version']
    require(observed == 2, 'I-pxg-root-rotation', f'expected trusted version 2, got {observed}')
    require(accepted == good, 'I-pxg-root-rotation', 'trusted bytes differ from version 2')
    for name, filename in (('timestamp', 'timestamp.json'), ('snapshot', '2.snapshot.json'), ('targets', '2.targets.json')):
        require((active_generation(state) / f'{name}.json').read_bytes() == (repo / 'metadata' / filename).read_bytes(),
                'I-pxg-root-rotation', f'trusted {name} did not advance')
    require(root1.read_bytes() == old_bytes, 'I-pxg-root-rotation', 'original anchor was modified')
    print('PASS I-pxg-root-rotation')


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: pxg-root-rotation.py PXG')
    pxg = Path(sys.argv[1]).resolve(strict=True)
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='pxg-root-rotation-') as temp:
        work = Path(temp).resolve()
        repo = work / 'test-only-repo'
        repo.mkdir()
        try:
            policy = production_bootstrap(pxg, work, repo.as_uri())
            rehearsal(pxg, work, repo, policy)
        except (AssertionError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            print(f'FAIL {error}')
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
