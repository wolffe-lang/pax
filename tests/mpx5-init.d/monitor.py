"""A stand-in for QEMU and its monitor, for the self-tests of the drivers that send it `quit` (pax#1082).

QEMU 8.2.2 drops a `quit` whose connection closes at once and runs on; the drivers then waited 30 seconds and stopped
it. This one does the same: it ends only when the sender is still connected a moment after its `quit`.
"""
import io
import os
import select
import socket
import subprocess
import threading


class Qemu:
    def __init__(self, path):
        self.code, self.stopped, self.heard = None, False, threading.Event()
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(path))
        self.server.listen(1)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        peer, _ = self.server.accept()
        said = b''
        try:
            peer.sendall(b'QEMU 8.2.2 monitor\r\n(qemu) ')
            while b'quit\n' not in said:
                more = peer.recv(4096)
                if not more:
                    break
                said += more
            gone = select.select([peer], [], [], 0.3)[0] and not peer.recv(4096)
            if b'quit\n' in said and not gone:
                self.code = 0
        except OSError:
            pass  # the sender has gone
        peer.close()
        self.server.close()
        self.heard.set()

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self.heard.wait(10)
        if self.code is None:
            raise subprocess.TimeoutExpired('qemu', timeout)
        return self.code

    def terminate(self):
        self.stopped, self.code = True, -15


def quits(console, scratch):
    """What is wrong with how the driver class `console` ends QEMU; '' when its `quit` ended it."""
    con = console.__new__(console)
    con.mon = scratch / 'monitor'
    con.q = Qemu(con.mon)
    con.seen, con.cursor, con.log = b'', 0, io.BytesIO()
    con.rfd, con.wfd = os.pipe()
    con.quit(0)
    return 'QEMU did not take the quit and was stopped by a signal' if con.q.stopped else ''
