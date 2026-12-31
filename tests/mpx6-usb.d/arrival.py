#!/usr/bin/env python3
"""USB storage hot insertion via QMP. The first guest checks the same image at boot.

    arrival.py KERNEL WORK [--accel auto|kvm|tcg] [--firmware bios|uefi]

The other guests start with no disk. Test files are ordinary 4 MiB images with one
MBR partition at 1 MiB. The host waits for actual guest readiness before device_add.
"""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import tempfile
import time
import runpy
qmp_greeting = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/qmp_greeting.py'))['greeting']

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1]/'tools'
CASES = {'boot': 'USB-boot', 'late': 'USB-arrival', 'limit': 'USB-limit'}


class Session:
    def __init__(self, directory, args, iso, devices):
        self.log = directory/'serial.log'
        self.log.touch()
        fifo = directory/'keys'
        os.mkfifo(fifo, 0o600)
        self.keys = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        self.temp = tempfile.TemporaryDirectory()
        self.sock = Path(self.temp.name)/'qmp'
        self.qmp = socket.socket(socket.AF_UNIX)
        self.qmp.settimeout(10)
        self.reader = None
        self.sent = 0
        self.offset = 0
        self.record = (directory/'qmp.log').open('w')
        self.runner = (directory/'runner.log').open('wb')
        argv = [TOOLS/'qemu-run', '--firmware', args.firmware, '--accel', args.accel, '--timeout', '180',
                '--serial', self.log, '--serial-input', fifo, iso, '--', '-m', '512M',
                '-qmp', f'unix:{self.sock},server=on,wait=off', '-device', 'qemu-xhci,id=bus,p2=8,p3=8', *devices]
        self.q = subprocess.Popen(argv, stdout=self.runner, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def connect(self):
        deadline = time.monotonic()+15
        while not self.sock.exists():
            if self.q.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError('no QMP socket')
            time.sleep(.025)
        self.qmp.connect(str(self.sock))
        self.reader = self.qmp.makefile('rb')
        qmp_greeting(self.reader, self.qmp, record=lambda line: (self.record.write("RX " + line.decode()), self.record.flush()))
        self.execute('qmp_capabilities')

    def receive(self):
        data = self.reader.readline(65537)
        if not data.endswith(b'\n'):
            raise RuntimeError('short QMP message')
        self.record.write('RX '+data.decode()); self.record.flush()
        return json.loads(data)

    def execute(self, name, **kwargs):
        self.sent += 1
        data = json.dumps(dict(execute=name, arguments=kwargs, id=self.sent))+'\n'
        self.record.write('TX '+data); self.record.flush()
        self.qmp.sendall(data.encode())
        for _ in range(64):
            reply = self.receive()
            if 'event' in reply:
                continue
            if reply.get('id') != self.sent or 'return' not in reply:
                raise RuntimeError(str(reply))
            return
        raise RuntimeError('no QMP reply')

    def text(self):
        return self.log.read_bytes().replace(b'\r', b'').decode(errors='replace')

    def wait(self, pattern, timeout=45):
        until = time.monotonic()+timeout
        regex = re.compile(pattern, re.M)
        while time.monotonic() < until:
            text = self.text()
            stop = re.search(r'^(ARRIVAL FAIL .*|DRIVER error .*|PANIC .*)$', text, re.M)
            if stop:
                raise AssertionError(stop[1])
            hit = regex.search(text, self.offset)
            if hit:
                self.offset = hit.end()
                return
            if self.q.poll() is not None:
                break
            time.sleep(.025)
        raise RuntimeError('missing '+pattern+': '+self.text()[-350:])

    def plug(self, name, port):
        self.execute('device_add', driver='usb-storage', bus='bus.0', port=str(port),
                     id='disk'+name, drive='drive'+name, removable=True)

    def close(self):
        try:
            if self.reader and self.q.poll() is None:
                self.execute('quit')
        finally:
            if self.reader:
                self.reader.close()
            self.qmp.close()
            self.runner.close()
            self.record.close()
            os.close(self.keys)
            status = self.q.wait(timeout=190)
            self.temp.cleanup()
            if status:
                raise RuntimeError(f'QEMU exit {status}')


def image(path, marker):
    mbr = bytearray(512)
    mbr[450] = 0x83
    struct.pack_into('<II', mbr, 454, 2048, 4096)
    mbr[510:] = b'\x55\xaa'
    with path.open('xb') as f:
        f.truncate(4 << 20)
        f.write(mbr)
        for off in (0, 8192):
            f.seek((1 << 20)+off)
            f.write(marker.upper().encode())


def disk_args(d, names, fault=False):
    devices = []
    for name in names:
        path = d/(name+'.img')
        image(path, name)
        if fault and name == 'a':
            cfg = d/'fault.cfg'
            cfg.write_text('[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "0"\nimmediately = "off"\n')
            path = f'blkdebug:{cfg}:{path}'
        devices += ['-drive', f'file={path},format=raw,if=none,id=drive{name}']
    return devices


def make_iso(d, kernel, command, files):
    run, cpio, iso = d/'run', d/'test.cpio', d/'test.iso'
    run.write_text(command+'\n')
    with (d/'image.log').open('wb') as log:
        subprocess.run([TOOLS/'mkinitramfs', cpio, '/dev/', '/proc/', '/sys/', '/tmp/:1777',
                        f'/etc/pax-run={run}:644', *files], stdout=log, stderr=subprocess.STDOUT, check=True)
        subprocess.run([TOOLS/'mkimage', '--conf', TOOLS.parent/'boot/limine-initramfs.conf',
                        '--add', cpio, 'initramfs.cpio', kernel, iso], stdout=log, stderr=subprocess.STDOUT, check=True)
    return iso


def boot(args, case):
    d = args.work/case
    d.mkdir()
    iso = make_iso(d, args.kernel, '/bin/arrival '+case, [f'/bin/arrival={args.work}/arrival:755'])
    devices = disk_args(d, {'boot':'a', 'late':'ab', 'limit':'abcde'}[case], case=='limit')
    if case == 'boot':
        devices += ['-device', 'usb-storage,id=diska,bus=bus.0,port=1,drive=drivea,removable=on']
    guest = Session(d, args, iso, devices)
    try:
        guest.connect()
        if case == 'boot':
            guest.wait(r'^ARRIVAL boot ok$')
        else:
            guest.wait(r'^ARRIVAL zero$')
            guest.plug('a', 1)
            guest.wait(r'^xhci: storage .* Bulk-Only$')
            if case == 'late':
                guest.wait(r'^ARRIVAL sda ok$')
                guest.execute('device_del', id='diska')
                guest.wait(r'^ARRIVAL old gone$')
                guest.plug('b', 2)
                guest.wait(r'^ARRIVAL sdb ok$')
            else:
                guest.wait(r'^block: refused: USB disk sda failed its partition scan$')
                for i, (letter, ordinal) in enumerate(zip('bcd', ('second', 'third', 'fourth')), 2):
                    guest.plug(letter, i)
                    guest.wait('^ARRIVAL '+ordinal+' ok$')
                guest.plug('e', 5)
                guest.wait('^no room for another USB disk until restart$')
                os.write(guest.keys, b'y\r')
                guest.wait(r'^ARRIVAL cap ok$')
        guest.wait('^halt$')
        text = guest.text()
        if case == 'limit':
            assert text.splitlines().count('no room for another USB disk until restart') == 1
            assert 'device enumeration failed' not in text
        expected = {'boot':'a','late':'ab','limit':'bcd'}[case]
        assert re.findall(r'^block: sd([a-z]): 8192 sectors ', text, re.M) == list(expected), text[-800:]
        want = {'boot':1,'late':2,'limit':4}[case]
        assert len(re.findall(r'^xhci: storage .* Bulk-Only$', text, re.M)) == want
    finally:
        guest.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel', type=Path)
    p.add_argument('work', type=Path)
    p.add_argument('--firmware', default='bios', choices=('bios','uefi'))
    p.add_argument('--accel', default='auto', choices=('auto','tcg','kvm'))
    args = p.parse_args()
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    subprocess.run(['cc','-static','-no-pie','-O1','-Wall','-Wextra','-Werror', HERE/'arrival.c',
                    '-o',args.work/'arrival'], check=True)
    failed = 0
    for case, row in CASES.items():
        try:
            boot(args, case)
        except Exception as e:
            print('FAIL', row, repr(e), flush=True)
            failed += 1
        else:
            print('PASS', row, flush=True)
    print(f'USB rows: ran={len(CASES)} failed={failed}', flush=True)
    return int(failed != 0)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('assertions disabled')
    raise SystemExit(main())
