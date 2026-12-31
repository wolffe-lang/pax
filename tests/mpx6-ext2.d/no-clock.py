#!/usr/bin/env python3
"""no-clock.py: a COPY of kernel/ whose mounts are told the time 0, as the first mount of a staged upgrade is
(kernel/fstab's `load_staged`), for flush-cut.py's list-nameless-clock cases.

    no-clock.py KERNEL_DIR   edit KERNEL_DIR (a copy; never the checkout's kernel/)

The anchor must be found exactly once, or nothing is written and the exit is 1. A test build only.
"""
from pathlib import Path
import sys

OLD = "    ext2.mount_as(dev, ro, now, kind)\n"
if len(sys.argv) != 2:
    sys.exit(__doc__)
path = Path(sys.argv[1]) / "volume/volume.lu"
text = path.read_text()
if text.count(OLD) != 1:
    sys.exit(f"no-clock: the anchor is there {text.count(OLD)} times, not once")
path.write_text(text.replace(OLD, "    ext2.mount_as(dev, ro, now - now, kind)\n"))
