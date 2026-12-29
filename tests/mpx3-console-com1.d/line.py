#!/usr/bin/env python3
"""COM1 both ways at once, the far end: send while the guest writes without a pause.

    line.py SOCKET MONITOR GDB OUTB COUNT LOG [keys]    (QEMU's serial port, monitor and gdb stub, all unix sockets;
                                                 OUTB the address of boot/io.S's pax_outb)

COM1's interrupt is an edge on the 8259. A handler that leaves while the UART still has a reason to interrupt leaves
the line high, no edge follows, and the port is dead both ways for good. (A flood hides half of it: a write into the
full ring tries the transmitter itself, once in 256 bytes.) So the row is red when the guest has not said, LIMIT
seconds after the last byte could be sent, that it received them all; the UART's registers are then said.

The moment is made, not waited for: the first BREAKS times the kernel is about to write a byte to the transmitter,
QEMU's gdb stub holds the machine there and one byte is sent to it. The far end has not read for PAUSE seconds by
then, so the kernel's transmit ring holds bytes and those writes are the handler's, after its last look at the
receiver; a far end that always reads leaves the ring empty and the transmit interrupt off. The rest comes a byte at a time at random moments.

With `keys` (#637) the guest writes one burst and then only answers what it reads, so nothing fills the ring again and
nothing but the interrupt can move it. After the held writes the line is read until it is quiet, the rest is typed a
byte every 20 ms, and every byte typed then has to be answered.
Exit 0 green, 1 red, 2 no start.
"""
import random
import re
import select
import socket
import sys
import time

LIMIT = 30
PAUSE = 3
START = 120
BREAKS = 64
THR = 0x3f8


def link(path, limit=30):
    end = time.monotonic() + limit
    while True:
        s = socket.socket(socket.AF_UNIX)
        try:
            s.connect(path)
            return s
        except OSError:
            s.close()
            if time.monotonic() > end:
                raise
            time.sleep(0.1)


def registers(path):
    """IER, IIR and LSR as the monitor reads them; reading IIR may take a cause away, so this is the end."""
    m = link(path, 5)
    m.settimeout(2)
    text = b''
    for port in ('0x3f9', '0x3fa', '0x3fd'):
        m.sendall(b'i /xb %s\n' % port.encode())
        time.sleep(0.3)
        try:
            text += m.recv(65536)
        except TimeoutError:
            pass
    m.close()
    found = re.findall(rb'portb\[0x0?(3f[9ad])\] = (0x[0-9a-f]+)', text)
    return ' '.join('%s=%s' % ({b'3f9': 'IER', b'3fa': 'IIR', b'3fd': 'LSR'}[p], v.decode()) for p, v in found)


class Stub:
    """As much of gdb's remote protocol as holding the machine at one instruction takes."""

    def __init__(self, path, at):
        self.s, self.at, self.buf = link(path), at, b''
        self.s.settimeout(10)
        self.ask('?')
        self.ask('Z1,%x,1' % at)

    def send(self, text):
        self.s.sendall(b'$%s#%02x' % (text.encode(), sum(text.encode()) % 256))

    def answer(self, limit=10, meanwhile=lambda: None):
        end = time.monotonic() + limit
        while True:
            meanwhile()
            m = re.search(rb'\$([^#]*)#..', self.buf)
            if m:
                self.buf = self.buf[m.end():]
                self.s.sendall(b'+')
                return m[1].decode()
            left = end - time.monotonic()
            if left <= 0:
                return None
            if select.select([self.s], [], [], min(left, 0.02))[0]:
                self.buf += self.s.recv(65536)

    def ask(self, text):
        self.send(text)
        return self.answer()

    def port(self):
        """The first argument of the call the machine is held at (%rdi, the sixth register sent)."""
        g = self.ask('g')
        return int.from_bytes(bytes.fromhex(g[5 * 16:6 * 16]), 'little') & 0xffff

    def on(self, meanwhile):
        """Past the instruction, then to the next time it is reached: False when it is not within 3 s."""
        self.ask('z1,%x,1' % self.at)
        self.ask('s')
        self.ask('Z1,%x,1' % self.at)
        self.send('c')
        return self.answer(3, meanwhile) is not None

    def leave(self, held):
        if not held:
            self.s.sendall(b'\x03')
            self.answer()
        self.ask('z1,%x,1' % self.at)
        self.ask('D')
        self.s.close()


def main():
    try:
        return play()
    finally:
        try:
            m = link(sys.argv[2], 1)
            m.sendall(b'quit\n')
            while m.recv(4096): # a quit whose connection closes at once is dropped by some versions
                pass
        except OSError:
            pass


def play():
    path, monitor, stub, outb = sys.argv[1:4] + [int(sys.argv[4], 16)]
    count, log, keys = int(sys.argv[5]), open(sys.argv[6], 'wb'), sys.argv[7:] == ['keys']
    row = 'COM1-KEYS' if keys else 'COM1-BOTH-WAYS'
    typed = b''
    line = link(path)
    line.setblocking(False)
    seen, sent, data, going = b'', 0, bytes(33 + i % 90 for i in range(count)), False
    last = time.monotonic()
    due, chance = 0.0, random.Random(1)
    while True:
        # One byte at a time, at no fixed step from the guest's own work: a byte has to come while the handler is
        # between its last look at the receiver and its first byte to the transmitter.
        now = time.monotonic()
        if going and sent < count and now >= due:
            try:
                sent += line.send(data[sent:sent + 1])
                last = now
            except BlockingIOError:
                pass
            due = now + (0.02 if keys else chance.uniform(0, 0.0004))
        r, _, _ = select.select([line], [], [], (0.005 if keys else 0) if going and sent < count else 0.5)
        if r:
            got = line.recv(65536)
            if not got:
                print('FAIL %s the line closed after %d bytes sent' % (row, sent))
                return 1
            log.write(got)
            log.flush()
            seen = (seen + got.replace(b'\r', b''))[-4096:]
            typed += got.replace(b'\r', b'') if keys and going else b''
            last = last if going else time.monotonic()
        if not going and re.search(rb'^COM1 ready\n', seen, re.M):
            going = True
            time.sleep(PAUSE) # nobody reads: QEMU's buffer and the guest's transmit ring fill
            gdb, held = Stub(stub, outb), True
            while sent < BREAKS:
                held = gdb.on(lambda: select.select([line], [], [], 0)[0] and log.write(line.recv(512)))
                if not held:
                    break
                if gdb.port() == THR:
                    sent += line.send(data[sent:sent + 1])
                    time.sleep(0.01) # QEMU's own thread hands it to the UART
            gdb.leave(held)
            print('held at %d writes to the transmitter, a byte sent at each' % sent, flush=True)
            while keys and select.select([line], [], [], 1)[0]:
                log.write(line.recv(65536))
            last = time.monotonic()
        end = re.search(rb'^COM1 (received|WRONG after) (\d+) bytes\n', seen, re.M)
        if end:
            ok = end[1] == b'received' and int(end[2]) == count
            if keys:
                answered = [int(n) for n in re.findall(rb'^key (\d+)\n', typed, re.M)]
                ok = ok and answered == list(range(BREAKS, count))
                print('%d of %d typed bytes answered' % (len(answered), count - BREAKS))
            print('%s %s %s' % ('PASS' if ok else 'FAIL', row, end[0].decode().strip()))
            return 0 if ok else 1
        if time.monotonic() - last > (LIMIT if going else START):
            if not going:
                print('%s never started' % row)
                return 2
            print('FAIL %s no verdict %d s after byte %d of %d was sent; %s' % (row, LIMIT, sent, count, registers(monitor)))
            return 1


if __name__ == '__main__':
    sys.exit(main())
