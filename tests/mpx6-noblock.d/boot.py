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
import runpy
qmp_greeting = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/qmp_greeting.py'))['greeting']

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
    ('bad-screen', 1, 'PAX.NOBLOCK', 'screen'),
)
TRIAL = ('trial-line', 4, 'pax.noblock', 'trial')
UNGUARDED = ('unguarded', 1, '', 'guard')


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
        # Both ends need a short sockaddr_un, including a deeply nested
        # build directory in CI. The row runner is single-threaded.
        cwd = Path.cwd()
        try:
            os.chdir(address.parent)
            server.connect(address.name)
        finally:
            os.chdir(cwd)
        with server.makefile('rwb') as stream:
            qmp_greeting(stream, server)
            for request in ({'execute': 'qmp_capabilities'}, {'execute': cmd, **({'arguments': args} if args else {})}):
                stream.write(json.dumps(request).encode() + b'\n')
                stream.flush()
                while True:
                    message = json.loads(stream.readline())
                    if 'error' in message:
                        raise RuntimeError(message['error'])
                    if 'return' in message:
                        break
            return message['return']


def halt_location(elf):
    symbols = subprocess.check_output(['nm', '-S', elf], text=True)
    symbol = re.search(r'^([\da-f]+) ([\da-f]+) T pax_halt$', symbols, re.M)
    if not symbol:
        raise RuntimeError('no pax_halt symbol')
    lo, size = (int(value, 16) for value in symbol.groups())
    return lo, lo + size


def screen_refusal(path):
    if not path.is_file():
        return False
    magic, shape, maximum, pixels = path.read_bytes().split(b'\n', 3)
    w, h = map(int, shape.split())
    if (magic, w, h, maximum, len(pixels)) != (b'P6', 2560, 1440, b'255', 2560 * 1440 * 3):
        return False
    glyphs = {}
    rows = None
    for line in (ROOT / 'font/spleen-8x16.bdf').read_text().splitlines():
        if line.startswith('ENCODING '):
            cp = int(line.split()[1])
        elif line == 'BITMAP':
            rows = []
        elif line == 'ENDCHAR':
            glyphs[cp] = rows
            rows = None
        elif rows is not None:
            rows.append(int(line, 16))
    for y, text in enumerate((b'PAX: the console', REJECT)):
        for x, ch in enumerate(text):
            for row, bits in enumerate(glyphs[ch]):
                for col in range(8):
                    colour = b'\xaa' * 3 if bits & (0x80 >> col) else b'\0' * 3
                    at = ((16 * y + row) * w + x * 8 + col) * 3
                    if pixels[at:at + 3] != colour:
                        return False
    return True


def boot(a, scratch, name, ncpu, words, mode):
    case = a.out / name
    case.mkdir(exist_ok=True)
    log = case / 'serial.log'
    log.unlink(missing_ok=True)
    screen = case / 'refusal.ppm'
    screen.unlink(missing_ok=True)
    (case / 'registers.log').unlink(missing_ok=True)
    silent = mode == 'screen'
    wide = silent or mode == 'trial'
    stick = scratch / 'usb.img'
    replace_image(scratch / 'usb.base', stick)
    conf = scratch / 'limine.conf'
    size = '2560x1440' if wide else '800x600'
    conf.write_text('timeout: 0\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
                    f'    module_path: boot():/boot/initramfs.cpio\n    resolution: {size}\n'
                    f'    cmdline: quiet nonet pax.nobeep pax.nomarks {words}\n')
    tools('mcopy', '-o', '-i', f'{stick}@@{ESP_START * SECTOR}', conf, '::/boot/limine/limine.conf')
    for disk in INTERNAL:
        replace_image(scratch / (disk + '.base'), scratch / (disk + '.img'))
    # The socket is relative to QEMU's cwd so it stays within sockaddr_un's limit.
    address = scratch / 'qmp.sock'
    address.unlink(missing_ok=True)
    args = [a.qemu, '-machine', 'q35', '-cpu', 'max', '-accel', a.accel, '-m', '512', '-smp', str(ncpu),
            '-display', 'none', '-monitor', 'none', '-serial', 'none' if silent else f'file:{log}', '-nic', 'none', '-no-reboot',
            '-qmp', 'unix:qmp.sock,server=on,wait=off',
            '-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={a.ovmf}',
            '-device', 'qemu-xhci,id=xhci' if mode == 'trial' else 'qemu-xhci,id=xhci,addr=04.0',
            '-drive', 'if=none,id=stick,format=raw,file=usb.img',
            '-device', 'usb-storage,bus=xhci.0,drive=stick,bootindex=0']
    if wide:
        args += ['-vga', 'none', '-device', 'VGA,vgamem_mb=64,xres=2560,yres=1440']
    if mode == 'trial':
        # One boot xHCI, then VGA, a second xHCI and one Virtio sentinel:
        # the same device order as the desktop trial, left to QEMU's allocator.
        args += ['-device', 'qemu-xhci,id=xhci2', '-device', 'usb-kbd,bus=xhci2.0,port=1',
                 '-device', 'usb-mouse,bus=xhci2.0,port=3',
                 '-drive', 'if=none,id=v,format=raw,file=virtio.img', '-device', 'virtio-blk-pci,drive=v']
    else:
        args += ['-drive', 'if=none,id=n,format=raw,file=nvme.img', '-device', 'nvme,addr=05.0,drive=n,serial=DECOY-NVME',
                 '-device', 'ich9-ahci,id=sata,addr=06.0',
                 '-drive', 'if=none,id=a,format=raw,file=ahci.img', '-device', 'ide-hd,bus=sata.0,drive=a,serial=DECOY-SATA',
                 '-drive', 'if=none,id=v,format=raw,file=virtio.img', '-device', 'virtio-blk-pci,addr=07.0,drive=v,serial=DECOY-VIRTIO']
    if a.vars:
        replace_image(Path(a.vars), scratch / 'vars.fd')
        args += ['-drive', 'if=pflash,format=raw,unit=1,file=vars.fd']
    (case / 'argv.log').write_text('\n'.join(args) + '\n')
    rejected, timed_out = False, False
    halt_range = halt_location(a.inputs / 'pax') if silent else None
    with (case / 'qemu.log').open('wb') as output:
        with subprocess.Popen(args, cwd=scratch, stdin=subprocess.DEVNULL, stdout=output, stderr=output) as p:
            try:
                end = time.monotonic() + 60
                while p.poll() is None and time.monotonic() < end:
                    if halt_range and address.exists():
                        regs = qmp(address, 'human-monitor-command', {'command-line': 'info registers'})
                        rip = re.search(r'RIP=([\da-f]+)', regs)
                        if rip and halt_range[0] <= int(rip[1], 16) < halt_range[1] and 'HLT=1' in regs:
                            (case / 'registers.log').write_text(regs)
                            qmp(address, 'screendump', {'filename': str(screen)})
                            qmp(address, 'quit')
                            rejected = True
                            break
                    if mode == 'bad' and log.exists() and REJECT in log.read_bytes():
                        # Hold the rejected boot briefly: a diagnostic followed by
                        # continued disk attachment/guest init must still fail.
                        time.sleep(1)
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
    if mode == 'screen':
        picture = a.out / name / 'refusal.ppm'
        check(not text, 'unexpected-serial')
        check((a.out / name / 'registers.log').is_file(), 'guest-did-not-halt')
        check(screen_refusal(picture), 'missing-refusal-glyphs-2560x1440')
    elif mode == 'bad':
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
            rows('state-on' if mode in ('guard', 'trial') else 'state-off',
                 *(f'{kind}-{check_kind}' for kind in INTERNAL for check_kind in ('absent', 'refuse')))
        inventory = [line for line in text.splitlines() if line.startswith(b'pax.noblock: skipped')]
        if mode in ('guard', 'trial'):
            check(len(inventory) == 1, 'inventory-line')
            entries = (b'00:05.0 class=010802', b'00:06.0 class=010601', b'00:07.0 class=010000',
                       b'00:1f.2 class=010601')
            if mode == 'trial':
                entries = (b'00:04.0 class=010000', b'00:1f.2 class=010601')
            expected = b'pax.noblock: skipped ' + b' '.join(entries)
            check(inventory == [expected], 'inventory-entries')
            if len(inventory) == 1:
                check(text.index(inventory[0]) < text.find(b'NB-INIT'), 'inventory-after-init')
                if mode == 'trial' and not problems:
                    (a.out / 'NOBLOCK.LOG').write_bytes(inventory[0] + b'\n')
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
    p.add_argument('--accel', choices=('tcg', 'kvm'), default='tcg')
    p.add_argument('--rows', help='comma-separated subset; trial-line and unguarded are opt-in')
    a = p.parse_args()
    suite = ROWS
    if a.rows:
        selected = a.rows.split(',')
        suite = tuple(row for row in (*ROWS, TRIAL, UNGUARDED) if row[0] in selected)
        if len(suite) != len(selected):
            p.error('unknown or duplicate row')
    for tool in (a.qemu, 'mkfs.fat', 'mcopy', 'mmd'):
        if not shutil.which(tool):
            p.error('missing executable: ' + tool)
    a.out.mkdir(parents=True, exist_ok=True)
    os.environ['MTOOLS_SKIP_CHECK'] = '1'
    with tempfile.TemporaryDirectory(prefix='nb.', dir=a.out) as temp:
        scratch = Path(temp)
        make_seed(scratch, a.inputs)
        okay = True
        for name, ncpu, words, mode in suite:
            rc, timed_out, text = boot(a, scratch, name, ncpu, words, mode)
            okay = judge(a, scratch, name, ncpu, mode, rc, timed_out, text) and okay
    return 0 if okay else 1


if __name__ == '__main__':
    raise SystemExit(main())
