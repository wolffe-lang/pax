#!/usr/bin/env python3
"""The same report-only checker on read-only, unmounted PAX secondary disks.

Run by mpx6-fsck's planned tier/firmware legs. No automatic root repair.
"""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import sys

repo, work, tier = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
firmwares = sys.argv[4].split(',')
d = Path(__file__).resolve().parent
fixtures = json.loads((work / 'readonly/manifest.json').read_text())
# One witness per structural family, plus every changed recovery-state policy.
selected = {'clean-ext2-4096', 'invalid-primary-magic', 'zero-bpg', 'bitmap-overlap',
            'block-bit-cleared', 'inode-bit-cleared',
            'bad-directory-record-oracle-adds-operational-error',
            'duplicate-name-valid-targets', 'link-count', 'unsupported-feature'}
selected.update(c['name'] for c in fixtures if c['policy'])
p = work / tier / 'readonly-pax'
p.mkdir(parents=True, exist_ok=True)
(p / 'run').write_text('/bin/fsck.ext2 -fn /dev/vdb\n')


def run(argv, log):
    q = subprocess.run([str(x) for x in argv], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=600)
    log.write_bytes(q.stdout)
    assert q.returncode == 0, (argv, q.returncode, q.stdout[-600:])


run([repo / 'tools/mkinitramfs', p / 'init.cpio',
     '/bin/fsck.ext2=' + str(work / 'bin/fsck.ext2') + ':755',
     '/etc/pax-run=' + str(p / 'run') + ':644'], p / 'cpio.log')
run([repo / 'tools/mkdisk', '--gpt', '--kernel',
     work / tier / 'kernel/kmain_console.elf', '--initramfs', p / 'init.cpio',
     '128M', p / 'boot.img'], p / 'disk.log')
results = []
for fw in firmwares:
    for case in fixtures:
        if case['name'] not in selected:
            continue
        name = case['name'] + '-' + tier + '-' + fw
        target = p / (name + '.img')
        source = work / 'readonly' / (case['name'] + '.img')
        shutil.copyfile(source, target)
        before = hashlib.sha256(target.read_bytes()).hexdigest()
        serial = p / (name + '.serial')
        run([sys.executable, '-I', d / 'boot.py', repo, p / 'boot.img', serial,
             fw, 'halt', str(target) + ',ro'], p / (name + '.boot.log'))
        text = serial.read_text()
        match = re.search(r'fsck.ext2 pid 1 exit_group (\d+)', text)
        okay = bool(match) and int(match[1]) == case['status'] and case['finding'] in text
        if case['policy']:
            okay = okay and '/dev/vdb' in text
        unchanged = before == hashlib.sha256(target.read_bytes()).hexdigest()
        okay = okay and unchanged
        results.append(dict(name=name, status=int(match[1]) if match else None,
                            expected=case['status'], unchanged=unchanged, pass_=okay))
        print(('PASS ' if okay else 'FAIL ') + 'PAX-' + case['row'] + '-' + name, flush=True)
        target.unlink()
assert len(results) == len(selected) * len(firmwares), 'missing or duplicate guest fixture'
(p / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
(p / 'sums.txt').write_text('checker ' + hashlib.sha256((work / 'bin/fsck.ext2').read_bytes()).hexdigest() + '\n')
raise SystemExit(int(any(not r['pass_'] for r in results)))
