#!/usr/bin/env python3
"""Judge the serial transcript, not the boot's exit alone."""
import collections
from pathlib import Path
import re
import runpy
import sys

reader = runpy.run_path(str(Path(__file__).with_name("system-line.py")))


def judge(lines, case, cpus, want, fallback):
    """[(row, passed)] of one boot's lines (bytes, no CR)."""
    counts = collections.Counter(lines)
    names = ["HOST-BOOT-UNAME", "HOST-BOOT-PROC", "HOST-OSTYPE", "HOST-OSRELEASE", "HOST-VERSION"]
    if case == "abi":
        names += ["HOST-SET-64", "HOST-SET-65", "HOST-SET-NEG", "HOST-SET-FAULT", "HOST-SET-RAW", "HOST-SET-EMPTY",
                  "HOST-WRITE-LINE", "HOST-WRITE-64", "HOST-WRITE-FAULT", "HOST-WRITE-65", "HOST-SET-PRIV", "HOST-WRITE-PRIV"]
    rows = [(name, counts[f"PASS {name}".encode()] == 1 and not counts[f"FAIL {name}".encode()]) for name in names]
    system = reader["fields"](lines)
    records = [s.removeprefix(b"HOST-UTS-SR=") for s in lines if s.startswith(b"HOST-UTS-SR=")]
    rows.append(("HOST-IDENTITY", system is not None and records == [system[0] + b" " + system[1]] and system[3] == want.encode()))
    rows.append(("HOST-FALLBACK", system is not None and (system[4] is not None) == bool(int(fallback))))
    rows.append(("HOST-KERNEL-LINE", reader["ordered"](lines)))
    number = re.escape(cpus.encode())
    rows.append(("HOST-CPU-COUNT", any(re.search(rb"; " + number + rb" processors? run threads$", s) for s in lines)
                 or cpus == "1" and any(s.startswith(b"processors: available 1, active 1;") for s in lines)))
    rows.append(("HOST-INIT-STATUS", counts[b"PAX: init /bin/hostname-probe ended with status 0; nothing left to run"] == 1))
    return rows


if __name__ == "__main__":
    path, case, cpus, want, fallback = sys.argv[1:]
    result = judge(Path(path).read_bytes().replace(b"\r", b"").split(b"\n"), case, cpus, want, fallback)
    for name, passed in result:
        print(f"{'PASS' if passed else 'FAIL'} {name} case={case} cpus={cpus}")
    sys.exit(not all(passed for _, passed in result))
