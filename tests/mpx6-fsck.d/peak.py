#!/usr/bin/env python3
"""Run one program from this small parent and record its peak resident set.

    peak.py OUT CAP PROGRAM [ARG...]

CAP is an address-space limit in bytes (RLIMIT_AS, set in the child just
before exec; 0 sets none). OUT receives one JSON object: the program's exit
status, its peak resident set in KiB (wait4's ru_maxrss for that child
alone), wall seconds and Linux rchar (bytes read, not physical disk I/O).
The program's own output passes through.

ru_maxrss survives exec, so the figure includes the pages this parent had at
fork. Callers measure /bin/true the same way and print it as the floor.
"""
import json
import os
import resource
import sys
import time


def reads():
    # Linux counts waited-for children in /proc/self/io. Unlike /proc/PID/io
    # for an exited child this also works without access to other processes.
    with open('/proc/self/io', 'rb') as f:
        data = f.read()
    for line in data.splitlines():
        name, _, value = line.partition(b':')
        if name == b'rchar':
            if not value.strip().isdigit():
                raise ValueError('invalid rchar in /proc/self/io')
            return int(value), len(data)
    raise ValueError('missing rchar in /proc/self/io')


def main():
    if len(sys.argv) < 4:
        print('usage: peak.py OUT CAP PROGRAM [ARG...]', file=sys.stderr)
        return 2
    out, cap, argv = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    before, probe = reads()
    start = time.monotonic()
    pid = os.fork()
    if pid == 0:
        try:
            if cap > 0:
                resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
            os.execvp(argv[0], argv)
        finally:
            os._exit(127)
    _, status, usage = os.wait4(pid, 0)
    seconds = time.monotonic() - start
    # The parent has done no other reads since the first measurement.
    after, _ = reads()
    rchar = after - before - probe
    code = os.waitstatus_to_exitcode(status)
    with open(out, 'w') as f:
        json.dump({'status': code, 'maxrss_kib': usage.ru_maxrss,
                   'seconds': round(seconds, 3), 'rchar': rchar}, f)
    return code if 0 <= code < 256 else 255


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print(f'peak.py: {error}', file=sys.stderr)
        raise SystemExit(125)
