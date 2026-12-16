#!/usr/bin/env python3
"""Build a second checker whose disk writes can be interrupted, for replay-safety.py's fault rows.

    fault-build.py OUTDIR       after tools/mkfsck OUTDIR: writes OUTDIR/fsck-fault
    fault-build.py --patch DIR  only rewrite DIR/diskio/diskio.lu (a rehearsal of the edit, no build)

The shipped checker is not touched. A copy of its staged source gets one change, in its private copy of
diskio's write_at, the function every disk write of the checker goes through. FSCK_TEST_FAULT chooses:

  write-partial@OFF:LEN  a write that covers byte OFF stores only what precedes OFF+LEN, then fails (io)
  write-dropped@OFF:LEN  a write that covers byte OFF stores all but the LEN bytes at OFF, and succeeds
  power-cut              the write that would turn the primary superblock's state from 0 (not clean) on
                         the disk to 1 (clean), the final clean mark, is never made: the process exits 73

Any other nonempty value fails every write. Without FSCK_TEST_FAULT the build behaves as the shipped one
(replay-safety.py's fault-off row compares the two). power-cut models the loss of the process and of
everything it had not yet written after its last completed sync; it is not a test of what a disk keeps
when its power fails.
"""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys

WRITE_AT = '''/// Write all bytes at an offset; io on seek or write failure.
pub fn write_at(fd: int, at: int, b: List[byte]) -> () ! {io} {
    let pos = fs_seek(fd, at, 0) else |_| { return io }
    if pos != at { return io }
    fs_write_chunk(fd, b) else |_| { return io }
}
'''

FAULTY = '''/// Write all bytes at an offset; io on seek or write failure. A test build: FSCK_TEST_FAULT interrupts it.
pub fn write_at(fd: int, at: int, b: List[byte]) -> () ! {io} {
    let fault = env_get("FSCK_TEST_FAULT") else |_| ""
    if fault != "" &&
        fault != "power-cut" &&
        !fault.starts_with("write-partial@") &&
        !fault.starts_with("write-dropped@") {
        return io
    }
    if fault == "power-cut" && at <= 1082 && at + b.len >= 1084 {
        let disk = exact(fd, 1082, 2)?
        if disk[0] as int == 0 &&
            disk[1] as int == 0 &&
            b[1082 - at] as int == 1 &&
            b[1083 - at] as int == 0 {
            os_exit(73)
        }
    }
    let sign = fault.find("@") else 0 - 1
    if sign > 0 {
        let kind = fault[0..sign]
        let place = fault[sign + 1..]
        let colon = place.find(":") else 0 - 1
        if colon < 1 { return io }
        let target = place[0..colon].to_int() else |_| { return io }
        let length = place[colon + 1..].to_int() else |_| { return io }
        if length < 1 { return io }
        if target >= at && target < at + b.len {
            let lo = target - at
            let hi = if lo + length < b.len then lo + length else b.len
            if kind == "write-partial" {
                fault_span(fd, at, b, 0, hi)?
                return io
            }
            fault_span(fd, at, b, 0, lo)?
            fault_span(fd, at, b, hi, b.len)?
            return
        }
    }
    let pos = fs_seek(fd, at, 0) else |_| { return io }
    if pos != at { return io }
    fs_write_chunk(fd, b) else |_| { return io }
}

// Bytes lo..hi of b, written at at + lo.
fn fault_span(fd: int, at: int, b: List[byte], lo: int, hi: int) -> () ! {io} {
    if hi <= lo { return }
    var part = List[byte]()
    for i in lo..hi { (mut part).push(b[i]) }
    let pos = fs_seek(fd, at + lo, 0) else |_| { return io }
    if pos != at + lo { return io }
    fs_write_chunk(fd, part) else |_| { return io }
}
'''


def patch(source):
    """Rewrite SOURCE/diskio/diskio.lu's write_at; refuse unless the shipped function is there exactly once."""
    path = source / 'diskio/diskio.lu'
    text = path.read_text()
    if text.count(WRITE_AT) != 1:
        raise SystemExit('fault-build: diskio.write_at is not the function this build interrupts; '
                         'update FAULTY with it')
    path.write_text(text.replace(WRITE_AT, FAULTY))


def main(argv):
    if len(argv) == 3 and argv[1] == '--patch':
        patch(Path(argv[2]))
        return 0
    if len(argv) != 2:
        raise SystemExit('usage: fault-build.py OUTDIR | fault-build.py --patch DIR')
    out = Path(argv[1]).resolve()
    repo = Path(__file__).resolve().parents[2]
    src = out / 'fault-source'
    if src.exists():
        shutil.rmtree(src)
    shutil.copytree(out / 'source', src)
    patch(src)
    wolf = subprocess.check_output([str(repo / 'tools/fetch-wolf')], text=True).strip()
    target = out / 'fsck-fault'
    subprocess.run([wolf, 'build', '--release', '--no-cache', '--deny-warnings', str(src / 'main.lu'), '-o',
                    str(target)], check=True,
                   env={**os.environ, 'PATH': str(out / 'cc-wrapper') + ':' + os.environ['PATH'],
                        'WOLF_STD': str(out / 'std/std')})
    print('fsck-fault ' + hashlib.sha256(target.read_bytes()).hexdigest(), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
