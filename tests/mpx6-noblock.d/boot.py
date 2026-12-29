"""UEFI live USB regression. Every writable device is a fresh regular file."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
SECTOR = 512
ESP_START, ESP_END = 2048, 2048 + 34 * 2048 - 1
LOG_START = ESP_END + 1
AHCI_PART_START = 2048
INTERNAL = ('virtio', 'nvme', 'ahci')
REJECT = b'pax.noblock: invalid option; use one bare lowercase pax.noblock'
ROWS = (
    ('N1', 1, 'pax.noblock', 'guard'), ('N4', 4, 'pax.noblock', 'guard'),
    ('ordinary', 1, '', 'normal'), ('legacy', 1, 'triage noblock', 'legacy'),
    ('bad-prefix', 1, 'pax.noblockx', 'bad'),
    ('bad-transpose', 1, 'pax.noblcok', 'bad'),
    ('bad-duplicate', 1, 'pax.noblock pax.noblock', 'bad'),
    ('bad-upper', 1, 'PAX.NOBLOCK', 'bad'),
    ('bad-zero', 1, 'pax.noblock=0', 'bad'), ('bad-yes', 1, 'pax.noblock=yes', 'bad'),
)


def tools(*command):
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)


def patch_sector(path, sector, value):
    with path.open('r+b') as f:
        f.seek(sector * SECTOR)
        f.write(bytes([value]) * SECTOR)


def read_sector(path, sector):
    with path.open('rb') as f:
        f.seek(sector * SECTOR)
        return f.read(SECTOR)


def make_seed(scratch, inputs):
    stick = scratch / 'usb.base'
    tools(ROOT / 'tools/mkgpt', '--size', '38M', stick,
          f'1:esp:{ESP_START}:{ESP_END}:esp', f'2:linux:{LOG_START}:{LOG_START + 127}:log')
    patch_sector(stick, LOG_START, 0x72)
    tools('mkfs.fat', '-F', '32', '-s', '1', '-g', '1/1', '--invariant',
          '--offset', str(ESP_START), stick, str((ESP_END + 1 - ESP_START) // 2))
    fat = f'{stick}@@{ESP_START * SECTOR}'
    tools('mmd', '-i', fat, '::/EFI', '::/EFI/BOOT', '::/boot', '::/boot/limine')
    tools('mcopy', '-i', fat, inputs / 'BOOTX64.EFI', '::/EFI/BOOT/BOOTX64.EFI')
    tools('mcopy', '-i', fat, inputs / 'pax', '::/boot/pax')
    tools('mcopy', '-i', fat, inputs / 'initramfs.cpio', '::/boot/initramfs.cpio')
    for i, name in enumerate(INTERNAL):
        image = scratch / (name + '.base')
        with image.open('wb') as f:
            f.truncate(4 * 1024 * 1024)
        if name == 'ahci':
            tools(ROOT / 'tools/mkgpt', '--label', 'decoy-ahci', image,
                  f'7:linux:{AHCI_PART_START}:4095:decoy')
        patch_sector(image, AHCI_PART_START + 1 if name == 'ahci' else 1, 0x61 + i)


def replace_image(src, dst):
    if dst.exists():
        dst.unlink()
    shutil.copyfile(src, dst)


def same_bytes(a, b):
    if a.stat().st_size != b.stat().st_size:
        return False
    with a.open('rb') as left, b.open('rb') as right:
        while True:
            first, second = left.read(1 << 20), right.read(1 << 20)
            if first != second:
                return False
            if not first:
                return True


def qmp(address, cmd, args=None):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.settimeout(4)
        server.connect(str(address))
        with server.makefile('rwb') as stream:
            json.loads(stream.readline())
            for request in ({'execute': 'qmp_capabilities'}, {'execute': cmd, **({'arguments': args} if args else {})}):
                stream.write(json.dumps(request).encode() + b'\n')
                stream.flush()
                while True:
                    message = json.loads(stream.readline())
                    if 'error' in message:
                        raise RuntimeError(message['error'])
                    if 'return' in message:
                        break


def boot(a, scratch, name, ncpu, words, bad):
    case = a.out / name
    case.mkdir(exist_ok=True)
    log = case / 'serial.log'
    log.unlink(missing_ok=True)
    stick = scratch / 'usb.img'
    replace_image(scratch / 'usb.base', stick)
    conf = scratch / 'limine.conf'
    conf.write_text('timeout: 0\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
                    '    module_path: boot():/boot/initramfs.cpio\n    resolution: 800x600\n'
                    f'    cmdline: quiet nonet pax.nobeep pax.nomarks {words}\n')
    tools('mcopy', '-o', '-i', f'{stick}@@{ESP_START * SECTOR}', conf, '::/boot/limine/limine.conf')
    for disk in INTERNAL:
        replace_image(scratch / (disk + '.base'), scratch / (disk + '.img'))
    # The socket is relative to QEMU's cwd so it stays within sockaddr_un's limit.
    address = scratch / 'qmp.sock'
    address.unlink(missing_ok=True)
    args = [a.qemu, '-machine', 'q35', '-cpu', 'max', '-accel', 'tcg', '-m', '512', '-smp', str(ncpu),
            '-display', 'none', '-monitor', 'none', '-serial', f'file:{log}', '-nic', 'none', '-no-reboot',
            '-qmp', 'unix:qmp.sock,server=on,wait=off',
            '-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={a.ovmf}',
            '-device', 'qemu-xhci,id=xhci,addr=04.0',
            '-drive', 'if=none,id=stick,format=raw,file=usb.img',
            '-device', 'usb-storage,bus=xhci.0,drive=stick,bootindex=0',
            '-drive', 'if=none,id=n,format=raw,file=nvme.img', '-device', 'nvme,addr=05.0,drive=n,serial=DECOY-NVME',
            '-device', 'ich9-ahci,id=sata,addr=06.0',
            '-drive', 'if=none,id=a,format=raw,file=ahci.img', '-device', 'ide-hd,bus=sata.0,drive=a,serial=DECOY-SATA',
            '-drive', 'if=none,id=v,format=raw,file=virtio.img', '-device', 'virtio-blk-pci,addr=07.0,drive=v,serial=DECOY-VIRTIO']
    if a.vars:
        replace_image(Path(a.vars), scratch / 'vars.fd')
        args += ['-drive', 'if=pflash,format=raw,unit=1,file=vars.fd']
    (case / 'argv.log').write_text('\n'.join(args) + '\n')
    rejected, timed_out = False, False
    with (case / 'qemu.log').open('wb') as output:
        with subprocess.Popen(args, cwd=scratch, stdin=subprocess.DEVNULL, stdout=output, stderr=output) as p:
            try:
                end = time.monotonic() + 60
                while p.poll() is None and time.monotonic() < end:
                    if bad and log.exists() and REJECT in log.read_bytes():
                        # Hold the rejected boot briefly: a diagnostic followed by
                        # continued disk attachment/guest init must still fail.
                        time.sleep(1)
                        qmp(address, 'screendump', {'filename': str(case / 'refusal.ppm')})
                        qmp(address, 'quit')
                        rejected = True
                        break
                    time.sleep(0.10)
                timed_out = not rejected and p.poll() is None
                if timed_out:
                    qmp(address, 'quit')
                rc = p.wait(timeout=5)
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
    text = log.read_bytes() if log.exists() else b''
    text = re.sub(rb'\x1b\[[0-9;?=<>]*[A-Za-z]', b'', text).replace(b'\r', b'')
    return rc, timed_out, text


def judge(a, scratch, name, ncpu, mode, rc, timed_out, text):
    lines = set(text.splitlines())
    problems = []

    def check(ok, label):
        if not ok:
            problems.append(label)

    def rows(*want):
        for row in want:
            check(('NB-OK ' + row).encode() in lines, row)

    check(rc == 0 and not timed_out, f'qemu-exit-{rc}' if not timed_out else 'qemu-timeout')
    for kind in INTERNAL:
        image = scratch / (kind + '.img')
        if mode == 'normal':
            check(read_sector(image, AHCI_PART_START + 1 if kind == 'ahci' else 1) == b'Z' * SECTOR,
                  kind + '-host-wrote')
        else:
            check(same_bytes(image, scratch / (kind + '.base')), kind + '-bytes-changed')
    if mode == 'bad':
        check(REJECT in lines, 'rejection')
        check(b'NB-INIT' not in lines, 'reached-init')
        check(not re.search(rb'^(?:block: |nvme[0-9]+: |ahci[0-9]+: |blk: |xhci )', text, re.M), 'reached-device-phase')
    else:
        check(b'NB-DONE' in lines, 'guest-finished')
        check(re.search(rb'^cpus: application processors idle .*; 4 processors run threads$', text, re.M)
              if ncpu == 4 else re.search(rb'^processors: available 1, active 1;', text, re.M), 'cpu-count')
        check(read_sector(scratch / 'usb.img', LOG_START) == b'\xa6' * SECTOR, 'usb-host-readback')
        rows('ram-root', 'usb-log')
        if a.display:
            rows('triage-no-display') if mode == 'legacy' else rows('display-hold', 'display-release')
        if mode == 'normal':
            rows('state-off', *(kind + '-wrote' for kind in INTERNAL))
        else:
            rows('state-on' if mode == 'guard' else 'state-off',
                 *(f'{kind}-{check_kind}' for kind in INTERNAL for check_kind in ('absent', 'refuse')))
        inventory = [line for line in text.splitlines() if line.startswith(b'pax.noblock: skipped')]
        if mode == 'guard':
            check(len(inventory) == 1, 'inventory-line')
            if len(inventory) == 1:
                for entry in (b'00:05.0 class=010802', b'00:06.0 class=010601', b'00:07.0 class=010000'):
                    check(entry in inventory[0], 'inventory-missing-' + entry[:7].decode())
        else:
            check(not inventory, 'unexpected-inventory')
    print(f'{"FAIL" if problems else "PASS"} noblock-{name}' +
          (': ' + ', '.join(problems) if problems else ''), flush=True)
    return not problems


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for opt in ('out', 'inputs'):
        p.add_argument('--' + opt, type=lambda s: Path(s).resolve(), required=True)
    for opt in ('ovmf', 'vars', 'qemu'):
        p.add_argument('--' + opt, required=True)
    p.add_argument('--without-display', dest='display', action='store_false')
    a = p.parse_args()
    for tool in (a.qemu, 'mkfs.fat', 'mcopy', 'mmd'):
        if not shutil.which(tool):
            p.error('missing executable: ' + tool)
    a.out.mkdir(parents=True, exist_ok=True)
    os.environ['MTOOLS_SKIP_CHECK'] = '1'
    with tempfile.TemporaryDirectory(prefix='nb.', dir=a.out) as temp:
        scratch = Path(temp)
        make_seed(scratch, a.inputs)
        okay = True
        for name, ncpu, words, mode in ROWS:
            rc, timed_out, text = boot(a, scratch, name, ncpu, words, mode == 'bad')
            okay = judge(a, scratch, name, ncpu, mode, rc, timed_out, text) and okay
    return 0 if okay else 1


if __name__ == '__main__':
    raise SystemExit(main())
