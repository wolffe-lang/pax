#!/usr/bin/env python3
"""Exercise the release console's packaged pxg on a disposable ext3 /home."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
PAX = HERE.parents[1]
CASE = HERE / 'pxg-molt'
ANCHOR = 'c770e228533144c436ae8e5ee8d62de0a74f56c5bf9e7aade0259701b7b2b0f3'
CAPTURE = '15225f5a429d85cf56a28aec8be3a1ae9c974aa40d008e11260a2aa7400d704f'
PAYLOAD = '94cedca3da4b5f80f9af4b8b1dfd0b3d49d43898a09729852d960785494776cb'
MANIFEST = '4d4cbd7b3baace66d0368450d6f732aacd3656583f6c968c37b132ac7c7b0e70'
BINARY = '15b9b221d6ba62b6d710d8b820c5caf4661e45942b4b28d2ead873c9588ee9c9'
PAYLOAD_PATH = 'targets/' + PAYLOAD + '.molt-0.1.0-1.payload.tar'
METADATA = ('metadata/1.root.json', 'metadata/timestamp.json',
            'metadata/7.snapshot.json', 'metadata/5.targets.json')
RECEIPTS = {
    'user': ('PXG-MOLT UID 1000 HOME /home/pax',),
    'anchor': (),
    'bootstrap': ('bootstrap ok',),
    'update': ('update ok',),
    'init': ('init ok',),
    'install': ('install ok generation=1',),
    'signed-objects': ('PXG-MOLT SIGNED OBJECTS OK',),
    'installed-bytes': ('verify ok', 'PXG-MOLT INSTALLED BYTES OK'),
    'execute': ('molt 0.1.0', 'PXG-MOLT EXECUTION OK'),
    'remove': ('remove ok generation=2', 'PXG-MOLT REMOVED OK'),
}


def need(condition, error):
    if not condition:
        raise ValueError(error)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_bytes(data, length, digest, what):
    need((len(data), sha(data)) == (length, digest), f'{what}: length or digest mismatch')


def read_anchor():
    anchor = (CASE/'1.root.json').read_bytes()
    check_bytes(anchor, 2305, ANCHOR, 'public root')
    return anchor


def read_capture(path, anchor):
    # Validate and read one snapshot of the artifact; never extract to the host.
    with path.open('rb') as stream:
        packed = stream.read(1 << 20)
    check_bytes(packed, 758914, CAPTURE, 'offline capture')
    with tarfile.open(fileobj=io.BytesIO(packed), mode='r:gz') as arc:
        members = arc.getmembers()
        need(len(members) == 29, 'offline capture member count')
        files = {}
        for member in members:
            need(member.isfile() and member.name not in files and 0 < member.size <= 1926656,
                 'offline capture member type, duplicate or size')
            files[member.name] = arc.extractfile(member).read()
    need(files[METADATA[0]] == anchor, 'offline capture root differs from the public pin')
    roles = [json.loads(files[name])['signed'] for name in METADATA]
    need([(r['_type'], r['version']) for r in roles] ==
         [('root', 1), ('timestamp', 23), ('snapshot', 7), ('targets', 5)],
         'offline capture metadata versions')
    for role, path, name in [(roles[1], METADATA[2], 'snapshot.json'),
                             (roles[2], METADATA[3], 'targets.json')]:
        entry = role['meta'][name]
        check_bytes(files[path], entry['length'], entry['hashes']['sha256'], name)
    expected = set(METADATA)
    for name, entry in roles[3]['targets'].items():
        digest = entry['hashes']['sha256']
        path = f'targets/{digest}.{name}'
        if entry['custom']['kind'] in ('manifest', 'buildinfo') or path == PAYLOAD_PATH:
            need(re.fullmatch(r'targets/[0-9a-f]{64}\.[a-zA-Z0-9_+.~-]+', path), 'offline target path')
            expected.add(path)
            check_bytes(files[path], entry['length'], digest, name)
    need(set(files) == expected and PAYLOAD_PATH in expected, 'offline target subset')
    manifest = files['targets/' + MANIFEST + '.molt-0.1.0-1.manifest']
    member_record = (f'file {{ path: "bin/molt", type: "file", mode: 493, owner: 0, group: 0, '
                     f'length: 1430088, sha256: "{BINARY}", target: "" }}').encode()
    need(manifest.count(member_record) == 1, 'molt executable record in signed manifest')
    with tarfile.open(fileobj=io.BytesIO(files[PAYLOAD_PATH]), mode='r:') as arc:
        members = [member for member in arc if member.name == 'bin/molt']
        need(len(members) == 1 and members[0].isfile(), 'molt executable tar member')
        check_bytes(arc.extractfile(members[0]).read(), 1430088, BINARY, 'molt executable')
    return files


def pins(name):
    return dict(line.split('=', 1) for line in (PAX/'user'/name).read_text().splitlines()
                if line and not line.startswith('#'))


def prepare(a, anchor, files):
    archive = a.console_cpio.read_bytes()
    need(sha(archive) == a.console_sha256, 'release console archive sha256 mismatch')
    cpio = runpy.run_path(str(PAX/'tools/distribution-root'))
    rows = cpio['read_cpio'](archive)
    pin_file = PAX/'user/pxg.pin'
    expected = f"pxg {pins('pxg.pin')['PXG_REV']} {sha(pin_file.read_bytes())}"
    stamp = rows['etc/pax-release'][3].decode().splitlines()
    need(stamp.count(expected) == 1, 'release console does not carry this checkout’s pxg pin')
    with a.kernel.open('rb') as kernel:
        digest = hashlib.file_digest(kernel, 'sha256').hexdigest()
    need([line.split()[-1] for line in stamp if line.startswith('kernel ')] == [digest],
         'console kernel does not match the release stamp')
    pxg = rows['bin/pxg']
    need(pxg[:3] == (0o100755, 0, 0) and pxg[3].startswith(b'\x7fELF'), 'image pxg mode or file type')
    need(sha(rows['etc/ssl/certs/ca-roots.der'][3]) == pins('roots.pin')['ROOTS_DER_SHA256'],
         'image DER bundle does not match this checkout’s roots pin')
    need(any(line.split()[:1] == [b'dhcp'] for line in rows['etc/pax-net'][3].splitlines()),
         'release console does not start DHCP')
    need(not any(name == 'pxg-molt' or name.startswith('pxg-molt/') for name in rows),
         'release console has a fixture path collision')
    rows.setdefault('home', (0o40755, 0, 0, b''))
    rows['etc/fstab'] = (0o100644, 0, 0, b'/dev/vda /home ext3 defaults 0 2\n')
    rows['etc/pax-run'] = (0o100644, 0, 0, b'/bin/sh /pxg-molt/run.sh\n')
    rows['pxg-molt'] = (0o40755, 0, 0, b'')
    rows['pxg-molt/1.root.json'] = (0o100644, 0, 0, anchor)
    rows['pxg-molt/check.sh'] = (0o100644, 0, 0, (CASE/'check.sh').read_bytes())
    mode = 'live' if a.live else 'offline'
    start = (f'unset ENV\n/bin/su -s /bin/sh pax /pxg-molt/check.sh {mode}\n'
             "result=$?\nprintf 'PXG-MOLT END=%s\\n' \"$result\"\nexit \"$result\"\n")
    rows['pxg-molt/run.sh'] = (0o100644, 0, 0, start.encode())
    if files:
        payload = files[PAYLOAD_PATH]
        files[PAYLOAD_PATH] = bytes([payload[0] ^ 1]) + payload[1:]
        for name in ('repo', 'repo/metadata', 'repo/targets'):
            rows['pxg-molt/'+name] = (0o40755, 0, 0, b'')
        for name, data in files.items():
            rows['pxg-molt/repo/'+name] = (0o100644, 0, 0, data)
    cpio['write_cpio'](rows, a.work/'guest.cpio')
    print(f'INPUT {expected} binary_sha256={sha(pxg[3])} kernel_sha256={digest}', flush=True)


def judge(text, live):
    text = re.sub(r'\x1b\[[0-9;?=<>]*[A-Za-z]', '', text).replace('\r', '')
    steps = re.split(r'^PXG-MOLT STEP ([a-z-]+)$', text, flags=re.M)
    names = steps[1::2]
    if re.findall(r'^PXG-MOLT END=([0-9]+)$', text, re.M) != ['0']:
        phase = names[-1] if names else 'boot/su'
        tail = steps[-1].strip().splitlines()[-18:]
        raise ValueError(f'phase={phase}: guest failed\n' + '\n'.join(tail))
    need('PANIC' not in text, 'guest panic')
    need(names == list(RECEIPTS), f'wrong guest phase set/order: {names}')
    for name, part in zip(names, steps[2::2]):
        observed = part.splitlines()
        for receipt in RECEIPTS[name]:
            need(observed.count(receipt) == 1, f'phase={name}: missing/duplicate {receipt!r}')
        if name in ('bootstrap', 'update', 'init', 'install'):
            need(observed.count('clock=system') == int(live), f'phase={name}: incorrect clock mode')
    need(re.search(r'^paxage \S+ \(pxg;', steps[2], re.M) is not None, 'image client version not observed')


def selftest():
    for live in (False, True):
        parts = []
        for name, receipts in RECEIPTS.items():
            lines = list(receipts)
            if name == 'user':
                lines.append('paxage 0.2.1 (pxg; witness)')
            if live and name in ('bootstrap', 'update', 'init', 'install'):
                lines.insert(0, 'clock=system')
            parts.append(f'PXG-MOLT STEP {name}\n' + ''.join(f'{line}\n' for line in lines))
        good = ''.join(parts) + 'PXG-MOLT END=0\n'
        judge(good.replace('\n', '\r\n'), live)
        for broken, wanted in (
            (good.replace('PXG-MOLT END=0', 'PXG-MOLT END=1'), 'phase=remove'),
            (good.replace('PXG-MOLT END=0\n', ''), 'phase=remove'),
            (good.replace('PXG-MOLT UID 1000 HOME /home/pax\n', ''), 'phase=user'),
            (good.replace('paxage 0.2.1 (pxg; witness)\n', ''), 'image client version'),
            (good.replace('update ok\n', ''), 'phase=update'),
            (good.replace('PXG-MOLT EXECUTION OK\n', ''), 'phase=execute'),
            (good.replace('PXG-MOLT STEP remove', 'PXG-MOLT STEP installed-bytes'), 'phase set/order'),
            (''.join(parts[:7]) + 'PXG-MOLT STEP installed-bytes\nPXG-MOLT CHECK bad bytes\nPXG-MOLT END=1\n',
             'phase=installed-bytes'),
            (''.join(parts[:5]) + 'PXG-MOLT STEP install\npaxage: target-hash\nPXG-MOLT END=1\n', 'phase=install'),
        ):
            try:
                judge(broken, live)
            except ValueError as e:
                need(wanted in str(e), str(e))
            else:
                raise ValueError(f'serial checker missed {wanted}')
    print('PASS pxg-molt-judge: both clock modes, failed phases and incomplete receipts')


def run(a):
    row = 'pxg-molt-live' if a.live else 'pxg-molt-offline'
    anchor = read_anchor()
    files = {} if a.live else read_capture(a.fixture, anchor)
    a.work.mkdir(mode=0o700)
    for path in ('home', 'tmp', 'home-tree', 'home-tree/pax'):
        (a.work/path).mkdir(mode=0o700 if path in ('home', 'tmp') else 0o755)
    env = os.environ | {'HOME': str(a.work/'home'), 'SHELL': '/bin/sh', 'TMPDIR': str(a.work/'tmp')}
    prepare(a, anchor, files)
    attrs = a.work/'home.attrs'
    attrs.write_text('/pax 0700 1000 1000\n')
    disk = a.work/'home.img'
    iso = a.work/'guest.iso'
    serial = a.work/'serial.log'
    with (a.work/'host.log').open('w') as log:
        def tool(name, *words, check=True):
            return subprocess.run([PAX/'tools'/name, *words], env=env, stdout=log,
                                  stderr=subprocess.STDOUT, check=check).returncode

        tool('mkdisk', '--journal', '--from', a.work/'home-tree', '--attrs', attrs, '128M', disk)
        tool('mkimage', '--conf', PAX/'boot/limine-initramfs-quiet.conf',
             '--add', a.work/'guest.cpio', 'initramfs.cpio', a.kernel, iso)
        qemu = ['--qemu', '-m', '--qemu', '2048M']
        if a.live:
            qemu += ['--qemu', '-netdev', '--qemu', 'user,id=n0',
                     '--qemu', '-device', '--qemu', 'virtio-net-pci,netdev=n0']
        # qemu-run defaults to -nic none: offline has no network device.
        status = tool('qemu-halt', '--firmware', a.firmware, '--accel', a.accel, '--serial', serial,
                      '--timeout', '360', '--elf', a.kernel, '--drive', disk,
                      '--marker', 'halt|PANIC .*', *qemu, iso, check=False)
    if serial.is_file():
        judge(serial.read_text(errors='replace'), a.live)
    need(status == 0 and serial.is_file(), f'QEMU halt proof failed (exit {status}); see host.log')
    print(f'PASS {row}: non-root trust, signed bytes, molt execution and removal; {serial}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--selftest', action='store_true')
    parser.add_argument('--check-capture', type=Path)
    parser.add_argument('--console-cpio', type=lambda s: Path(s).resolve())
    parser.add_argument('--console-sha256')
    parser.add_argument('--kernel', type=lambda s: Path(s).resolve())
    parser.add_argument('--work', type=lambda s: Path(s).resolve())
    parser.add_argument('--accel', choices=('auto', 'kvm', 'tcg'), default='auto')
    parser.add_argument('--firmware', choices=('bios', 'uefi'), default='bios')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--live', action='store_true')
    group.add_argument('--fixture', type=Path, help='offline capture archive; no guest networking')
    a = parser.parse_args()
    if a.selftest:
        selftest()
        return 0
    if a.check_capture:
        files = read_capture(a.check_capture, read_anchor())
        print(f'PASS pxg-molt-capture: {len(files)} files, exact signed metadata and molt bytes')
        return 0
    if not all((a.console_cpio, a.console_sha256, a.kernel, a.work, a.live or a.fixture)):
        parser.error('provide --console-cpio, --console-sha256, --kernel, --work and --fixture or --live')
    row = 'pxg-molt-live' if a.live else 'pxg-molt-offline'
    try:
        run(a)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        print(f'FAIL {row} {e}\nevidence: {a.work}', flush=True)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
