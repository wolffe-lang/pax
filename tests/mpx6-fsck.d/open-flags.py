#!/usr/bin/env python3
"""Census the Linux ABI flags requested at the raw-open boundary.

This is not a mounted-device execution witness; rescue.py supplies that.
O_EXCL without O_CREAT is required even for report-only block-device opens.
"""
from pathlib import Path
import re
import sys

source = Path(__file__).resolve().parents[2] / 'user/fsck/main.lu'
match = re.search(r'px72_open\(if mode == 0 then (\d+) else (\d+)\)', source.read_text())
okay = False
if match:
    readonly, repair = map(int, match.groups())
    okay = (readonly & 3 == 0 and repair & 3 == 2
            and readonly & 128 != 0 and repair & 128 != 0
            and (readonly | repair) & (64 | 512) == 0)
    print(f'open flags readonly={readonly:#x} repair={repair:#x}', flush=True)
print(('PASS ' if okay else 'FAIL ') + 'FR-mounted-open-flags', flush=True)
sys.exit(0 if okay else 1)
