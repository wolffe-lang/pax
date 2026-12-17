#!/usr/bin/env python3
"""An existing USB keyboard must work throughout a late disk's readiness wait.

Use a full-speed mass-storage fixture over QEMU usb-redir. Each TEST UNIT
READY fails with NOT READY, becoming ready, until PAX's 10 s probe ends.
The keyboard witness must be read by the guest between two distinct failed
commands. QMP injection alone or text arriving after the wait does not count.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
USB = runpy.run_path(str(ROOT/'tools/hotplug-session'))
ARRIVAL = runpy.run_path(str(HERE/'arrival.py'))
# USB 2.0 configuration, one SCSI-transparent BOT interface, bulk IN/OUT.
CONFIG = bytes.fromhex('09 02 20 00 01 01 00 80 32 09 04 00 00 02 08 06 50 00 '
                       '07 05 81 02 40 00 00 07 05 02 02 40 00 00')
# SPC fixed-format sense: key 2, ASC 04, ASCQ 01.
SENSE = bytes.fromhex('70 00 02 00 00 00 00 0a 00 00 00 00 04 01 00 00 00 00')
HEADER = struct.Struct('<BBHIH')  # USB redirection 0.7, 32-bit bulk lengths
END = 'not ready after 10 s (TEST UNIT READY)'


class Unready(USB['Redir']):
    def __init__(self, path, trace):
        self.senses = 0
        self.op = None
        self.reply = b''
        super().__init__({'name': 'not ready', 'device': USB['_device'](3), 'interfaces': []}, path, trace)

    def infos(self):
        assert self.both & (1 << USB['CAP_EP_MPS']) and self.both & (1 << USB['CAP_32BIT_BULK'])
        kind, packet = [255]*32, [0]*32
        kind[0] = kind[16] = 0
        kind[2] = kind[17] = 2
        for i in (0, 16, 2, 17):
            packet[i] = 64
        self.send(USB['EP_INFO'], bytes(kind) + bytes(64) + struct.pack('<32H', *packet))
        self.send(USB['IFACE_INFO'], struct.pack('<I', 1) + b''.join(bytes([x])+bytes(31) for x in (0, 8, 6, 80)))

    def answer(self, rtype, request, value, index, length, data):
        if (rtype, request, value) == (0x80, 6, 0x200):
            return 0, CONFIG
        return super().answer(rtype, request, value, index, length, data)

    def bulk(self, body, ident):
        ep, _, size, stream, high = HEADER.unpack_from(body)
        assert stream == high == 0
        data = body[HEADER.size:]
        reply = b''
        if ep == 2:
            assert self.op is None and size == len(data) == 31 and data[:4] == b'USBC'
            self.tag = data[4:8]
            self.op = data[15]
            assert self.op in (0, 3), self.op
            self.reply = SENSE if self.op == 3 else b''
            assert int.from_bytes(data[8:12], 'little') == len(self.reply)
        else:
            assert ep == 0x81 and self.op is not None and not data
            if self.reply:
                reply, self.reply = self.reply, b''
            else:
                reply = b'USBS' + self.tag + bytes(4) + bytes([int(self.op == 0)])
                if self.op == 3:
                    self.senses += 1
                    self.log(f'NOT READY {self.senses}')
                self.op = None
            assert len(reply) <= size
            size = len(reply)
        self.send(USB['BULK'], HEADER.pack(ep, 0, size, 0, 0) + reply, ident)


def judge(text, sent, read, total):
    assert 0 < sent <= read < total, (sent, read, total)
    assert text.count(END) == 1 and 'HOTERR' not in text and 'PANIC ' not in text
    assert re.findall(r'^HOTKEY (\w+)$', text, re.M) == ['6f', '6b', '04']
    assert text.index('HOTCHURNED 0') < text.index(' Bulk-Only') < text.index('HOTKEY 6f') < text.index('HOTKEY 6b') < text.index(END) < text.index('HOTDONE')
    assert re.search(r'^console: .*\(0 scancodes\) from the keyboard,', text, re.M)
    assert not re.search(r'^block: sd[a-z]: \d+ sectors', text, re.M)


def boot(args):
    d = args.work
    d.mkdir(parents=True, exist_ok=False)
    binary = d/'keys-probe'
    subprocess.run(['cc','-static','-no-pie','-O1','-Wall','-Wextra','-Werror', ROOT/'user/elf/hotplugprobe.c',
                    '-o',binary], check=True)
    iso = ARRIVAL['make_iso'](d, args.kernel, '/bin/keys-probe 0', [f'/bin/keys-probe={binary}:755'])
    guest = ARRIVAL['Session'](d, args, iso, ['-device', 'usb-kbd,id=kbd,bus=bus.0,port=1'])
    try:
        guest.connect()
        guest.wait(r'^HOTCHURNED 0$')
        assert re.search(r'^xhci: keyboard .* boot report 8', guest.text(), re.M)
        address = str(Path(guest.temp.name)/'disk')
        disk = Unready(address, d/'disk.log')
        guest.execute('chardev-add', id='storage', backend={'type':'socket', 'data':{
            'addr': {'type':'unix','data':{'path':address}}, 'server':False}})
        guest.execute('device_add', driver='usb-redir', id='test', chardev='storage', bus='bus.0', port='2')
        guest.wait(r'^xhci: storage .* Bulk-Only$')
        end = time.monotonic()+10
        while not disk.senses and not disk.error and time.monotonic() < end:
            time.sleep(.02)
        assert disk.senses and not disk.error, disk.error or 'no readiness probe after enumeration'
        sent = disk.senses
        for key in 'ok':
            for down in (True, False):
                guest.execute('input-send-event', events=[{'type':'key', 'data':{
                    'down':down, 'key':{'type':'qcode', 'data':key}}}])
                time.sleep(.05)
        guest.wait(r'^HOTKEY 6b$')
        read = disk.senses
        guest.wait(re.escape(END))
        assert not disk.error, disk.error
        os.write(guest.keys, b'\x04')  # end the raw probe only after the refusal
        guest.wait('^halt$')
        judge(guest.text(), sent, read, disk.senses)
        print(f'PASS USB-probe-typing NOT READY counts before={sent} read={read} final={disk.senses}')
    finally:
        guest.close()


def selftest():
    device = Unready.__new__(Unready)
    device.op, device.senses = None, 0
    sent = []
    device.send = lambda code, data, ident: sent.append((code,data,ident))
    device.log = lambda line: None
    for op in (0,3):
        n = 18 if op else 0
        cbw = b'USBC' + b'test' + struct.pack('<I',n) + bytes([0x80,0,6,op])+bytes(15)
        device.bulk(HEADER.pack(2,0,31,0,0)+cbw, 11)
        assert sent[-1] == (101,HEADER.pack(2,0,31,0,0),11)
        if op:
            device.bulk(HEADER.pack(0x81,0,n,0,0), 12)
            assert sent[-1][1][10:] == SENSE
        device.bulk(HEADER.pack(0x81,0,13,0,0), 13)
        assert sent[-1] == (101,HEADER.pack(0x81,0,13,0,0)+b'USBS'+b'test'+bytes(4)+bytes([0 if op else 1]),13)
    assert device.senses == 1 and len(CONFIG) == 32
    text = ('HOTCHURNED 0\nxhci: storage usb1-1 Bulk-Only\nHOTKEY 6f\nHOTKEY 6b\n' + END +
            '\nHOTKEY 04\nHOTDONE\nconsole: 3 keys (0 scancodes) from the keyboard, 3 reads\n')
    judge(text,1,2,3)
    for bad, counts in [(text,(0,2,3)),(text,(1,3,3)),(text.replace('0 scancodes','2 scancodes'),(1,2,3)),
                        (text.replace('HOTKEY 6b\n'+END,END+'\nHOTKEY 6b'),(1,2,3))]:
        try:
            judge(bad,*counts)
        except AssertionError:
            continue
        raise AssertionError('accepted a false overlap')
    print('PASS USB-probe-typing-controls')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('assertions disabled')
    if sys.argv[1:] == ['--selftest']:
        selftest()
    else:
        p = argparse.ArgumentParser(description=__doc__)
        p.add_argument('kernel', type=Path)
        p.add_argument('work', type=Path)
        p.add_argument('--firmware', default='bios', choices=('bios','uefi'))
        p.add_argument('--accel', default='auto', choices=('auto','tcg','kvm'))
        try:
            boot(p.parse_args())
        except Exception as e:
            print('FAIL USB-probe-typing', repr(e), flush=True)
            raise SystemExit(1)
