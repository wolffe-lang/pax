#!/usr/bin/env python3
"""pax#1183: the monitor's greeting, against a stand-in monitor on a unix socket. No QEMU.

The clients under test are the three that asked for a greeting in the first message: quit_qmp
(tests/mpx6-fsck.d/monitor.py), mapped.py's Session and arrival.py's. Each is given an event before the greeting, a
monitor that says nothing, one that closes, and a first message that is neither greeting nor event.
"""
import io
import json
from pathlib import Path
import runpy
import socket
import sys
import tempfile
import threading

sys.dont_write_bytecode = True
TESTS = Path(__file__).resolve().parent.parent
GREETING = {"QMP": {"version": {}, "capabilities": []}}
EVENT = {"event": "BLOCK_IO_ERROR", "data": {"device": "d1"}}


def serve(server, mode, done):
    with server.accept()[0] as conn:
        stream = conn.makefile("rb")
        if mode == "silent":
            done.wait(20)
            return
        if mode == "closed":
            return
        first = {"event": [EVENT, EVENT, GREETING], "neither": [{"return": {}}, GREETING]}[mode]
        conn.sendall(b"".join(json.dumps(m).encode() + b"\r\n" for m in first))
        while mode == "event":
            line = stream.readline()
            if not line:
                return
            command = json.loads(line)
            conn.sendall(json.dumps({"return": {}, "id": command["id"]}).encode() + b"\n")
            if command["execute"] == "quit":
                return


def session(cls, address):
    """A Session's connect() without its QEMU."""
    s = object.__new__(cls)
    s.q = type("Running", (), {"poll": staticmethod(lambda: None)})()
    s.sock = Path(address)
    s.qmp = socket.socket(socket.AF_UNIX)
    s.qmp.settimeout(2)
    s.record = io.StringIO()
    s.sent = 0
    try:
        s.connect()
        if EVENT["event"] not in s.record.getvalue():
            raise RuntimeError("the event before the greeting was not kept")
    finally:
        s.qmp.close()


def main():
    quit_qmp = runpy.run_path(str(TESTS / "mpx6-fsck.d/monitor.py"))["quit_qmp"]
    mapped = runpy.run_path(str(TESTS / "mpx6-ext2.d/mapped.py"))["Session"]
    arrival = runpy.run_path(str(TESTS / "mpx6-usb.d/arrival.py"))["Session"]
    failed = 0
    with tempfile.TemporaryDirectory() as d:
        clients = {"quit_qmp": lambda a: quit_qmp(a, str(Path(d) / "quit.log")),
                   "mapped": lambda a: session(mapped, a), "arrival": lambda a: session(arrival, a)}
        want = {"event": "", "silent": "no QMP greeting: none in", "closed": "no QMP greeting: the monitor closed",
                "neither": "no QMP greeting: neither a greeting nor an event"}
        n = 0
        for name, client in clients.items():
            for mode, diagnostic in want.items():
                n += 1
                address = str(Path(d) / f"q{n}")
                done = threading.Event()
                with socket.socket(socket.AF_UNIX) as server:
                    server.settimeout(20)
                    server.bind(address)
                    server.listen(1)
                    peer = threading.Thread(target=serve, args=(server, mode, done), daemon=True)
                    peer.start()
                    try:
                        client(address)
                        said = ""
                    except Exception as e:  # the row is what the client said
                        said = f"{type(e).__name__}: {e}"
                    done.set()
                    peer.join(20)
                ok = said == "" if not diagnostic else diagnostic in said
                failed += not ok
                print(f"{'PASS' if ok else 'FAIL'} greeting {name} {mode}" + ("" if ok else f": {said or 'no error'}"), flush=True)
    print(f"greeting rows: {failed} red of {n}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
