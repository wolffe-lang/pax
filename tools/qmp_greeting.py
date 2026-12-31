"""The wait for a QEMU monitor's greeting (pax#1183), for every test and session that speaks QMP.

The greeting need not be the first message: QEMU may report an event first. Events are passed over and kept; anything
else, an end of stream or a silence longer than the limit is an error that says what came instead. Loaded by path:
runpy.run_path(".../tools/qmp_greeting.py")["greeting"].
"""
import json
import time

LIMIT = 30  # seconds, for a socket with no timeout of its own
EVENTS = 64


def greeting(stream, sock, record=None):
    """Read `stream` (the makefile of `sock`) up to the greeting. Returns the events that came before it. `record` is
    given every line as it is read. The limit is the socket's own timeout, or LIMIT, for the whole wait."""
    own = sock.gettimeout()
    limit = own or LIMIT
    until = time.monotonic() + limit
    earlier = []

    def fail(what):
        raise RuntimeError(f"no QMP greeting: {what}; before that: {json.dumps(earlier)[:400]}")

    try:
        while len(earlier) <= EVENTS:
            left = until - time.monotonic()
            if left <= 0:
                fail(f"none in {limit} s")
            sock.settimeout(left)
            try:
                line = stream.readline(65537)
            except TimeoutError:
                fail(f"none in {limit} s")
            if not line:
                fail("the monitor closed")
            if record:
                record(line)
            try:
                message = json.loads(line)
            except ValueError:
                fail(f"not a QMP message: {line[:200]!r}")
            if isinstance(message, dict) and "QMP" in message:
                return earlier
            if not (isinstance(message, dict) and "event" in message):
                fail(f"neither a greeting nor an event: {line[:200]!r}")
            earlier.append(message)
        fail(f"more than {EVENTS} events")
    finally:
        sock.settimeout(own)
