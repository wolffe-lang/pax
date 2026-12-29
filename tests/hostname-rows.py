#!/usr/bin/env python3
"""Judge the serial transcript, not the boot's exit alone."""
import collections
import pathlib
import re
import sys


path, case, cpus, want, fallback = sys.argv[1:]
lines = pathlib.Path(path).read_bytes().replace(b"\r", b"").split(b"\n")
counts = collections.Counter(lines)
rows = ["HOST-BOOT-UNAME", "HOST-BOOT-PROC", "HOST-OSTYPE", "HOST-OSRELEASE", "HOST-VERSION"]
if case == "abi":
    rows += ["HOST-SET-64", "HOST-SET-65", "HOST-SET-NEG", "HOST-SET-FAULT", "HOST-SET-RAW", "HOST-SET-EMPTY",
             "HOST-WRITE-LINE", "HOST-WRITE-64", "HOST-WRITE-FAULT", "HOST-WRITE-65", "HOST-SET-PRIV", "HOST-WRITE-PRIV"]
fail = False


def row(name, result):
    global fail
    fail |= not result
    print(f"{'PASS' if result else 'FAIL'} {name} case={case} cpus={cpus}")


for name in rows:
    row(name, counts[f"PASS {name}".encode()] == 1 and not counts[f"FAIL {name}".encode()])
line = [s for s in lines if s.startswith(b"kernel: ") and b"; uts: " in s]
records = [s.removeprefix(b"HOST-UTS-SR=") for s in lines if s.startswith(b"HOST-UTS-SR=")]
suffix = b"; hostname: " + want.encode()
identity = len(line) == len(records) == 1 and b"; uts: " + records[0] + b"; version: " in line[0]
row("HOST-IDENTITY", identity and (line[0].endswith(suffix) or suffix + b"; " in line[0]))
fallbacks = [s for s in lines if b"; /etc/hostname: " in s and s.endswith(b", using pax")]
row("HOST-FALLBACK", len(fallbacks) == int(fallback))
number = re.escape(cpus.encode())
row("HOST-CPU-COUNT", any(re.search(rb"; " + number + rb" processors? run threads$", s) for s in lines)
    or cpus == "1" and any(s.startswith(b"processors: available 1, active 1;") for s in lines))
row("HOST-INIT-STATUS", counts[b"PAX: init /bin/hostname-probe ended with status 0; nothing left to run"] == 1)
sys.exit(fail)
