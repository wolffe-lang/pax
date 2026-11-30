#!/usr/bin/env python3
"""The ext3 journal rows through the real mount (JP-*, #604): kmain_console on a root disk whose
/etc/pax-run is `mounts vol /dev/vdb /mnt ext3`, the case's volume as the second disk (vdb).

    jp.py --kernel KMAIN_CONSOLE.elf --disk JP.img [--firmware bios|uefi] OUT

JP.img is tests/mpx6-journal's `jp` disk (a 128 MiB GPT disk whose root holds the probe; it is
copied, never written). Every case volume is made by tools/mkdisk (the pinned mke2fs, sparse),
and every check of it after the boot is pinned e2fsprogs' (tools/e2fs).

JP-runs: a clean, mke2fs-default ext3 volume of 32 GiB (a 65536-block journal; mke2fs puts each
of inode 8's indirect blocks inline, so the journal is in 67 runs) is mounted by mount(2): the
mount answers 0, a file is written, synced and read back, the volume is unmounted with the
journal's own line (`journal: vdb: N commits ...`), e2fsck -fn finds it clean and debugfs reads
the file. Today's kernel/journal keeps 64 runs and refuses the mount by name.

Prints `PASS <row> ...` or `FAIL <row> ...` at column 0, one a row, and `JP <row> witness: ...`
lines saying what was seen. Exit 0 when every row held, 1 otherwise, 2 on a tool error.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
EPOCH = "1700000000"
NOTE = "pax#604: written through the mount"


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {list(map(str, argv))}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def serial_norm(text):
    """tools/lib.sh's serial_norm: the terminal's escapes and carriage returns removed."""
    text = re.sub(r"\x1b\[[0-9;?=<>]*[A-Za-z]", "", text)
    text = re.sub(r"\x1b[()][A-Za-z0-9]", "", text)
    text = re.sub(r"\x1b[c78DEHM=>]", "", text)
    return text.replace("\r", "")


def sparse_copy(src, dst):
    subprocess.run(["cp", "--sparse=always", str(src), str(dst)], check=True)


class Rows:
    def __init__(self, a):
        self.a = a
        self.out = Path(a.out).resolve()
        self.failed = False

    def row(self, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {name} {self.a.firmware}: {detail}", flush=True)
        self.failed |= not ok

    def boot(self, name, vol):
        """kmain_console on a copy of the jp disk, `vol` as vdb: (serial text, qemu-halt's exit)."""
        work = self.out / name
        work.mkdir()
        disk = work / "root.img"
        sparse_copy(self.a.disk, disk)
        serial = work / "serial.txt"
        argv = [ROOT / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial, "--timeout", "300",
                "--qemu", "-m", "--qemu", "512M", "--elf", self.a.kernel, "--marker", "halt|PANIC .*",
                "--boot-disk", "--drive", vol, disk]
        r = process(argv, capture_output=True, text=True)
        (work / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        disk.unlink()
        text = serial_norm(serial.read_text(errors="replace")) if serial.exists() else ""
        return text, r.returncode

    def runs(self):
        """JP-runs: a clean, mke2fs-default 32 GiB ext3 volume, mounted, written, read and unmounted."""
        w = self.out / "runs"
        w.mkdir()
        vol = w / "runs32.img"
        mk = run([ROOT / "tools/mkdisk", "--journal", "--label", "jp-runs", "32G", vol],
                 env={**os.environ, "SOURCE_DATE_EPOCH": EPOCH})
        (w / "mkdisk.txt").write_text(mk)
        jm = re.search(r"mkdisk: ext3: a journal of (\d+) blocks", mk)
        jblocks = int(jm[1]) if jm else None
        runs = [l for l in run(["python3", "-I", ROOT / "tools/mkjournal", vol, "--map"]).splitlines()
                if l.startswith("run ")]
        print(f"JP runs witness: tools/mkdisk 32G: a journal of {jblocks} blocks, tools/mkjournal --map: {len(runs)} runs",
              flush=True)
        text, rc = self.boot("runs-boot", vol)
        lines = text.splitlines()
        mount = next((l for l in lines if l.startswith("mount(/dev/vdb, /mnt, ext3, ")), None)
        refused = [l for l in lines if l.startswith("ext2: refused: vdb")]
        jline = next((l for l in lines if l.startswith("journal: vdb: ")), None)
        read = f"twice: /mnt/jp-note: {NOTE}" in lines
        umount = "umount2(/mnt, 0x0) = 0" in lines
        panic = next((l for l in lines if re.match(r".*PANIC ", l)), None)
        print(f"JP runs witness: {mount or 'no mount(2) line'}; {refused[0] if refused else 'no refusal line'}; "
              f"{jline or 'no journal line for vdb'}; qemu-halt exit {rc}", flush=True)
        why = []
        if jblocks != 65536:
            why.append(f"mkdisk made a journal of {jblocks} blocks, not mke2fs's default 65536 for 32 GiB")
        if len(runs) <= 64:
            why.append(f"the volume's journal is in {len(runs)} runs, not more than 64: the row tests nothing")
        if mount != "mount(/dev/vdb, /mnt, ext3, 0x0, NULL) = 0":
            why.append(f"the mount: {mount or 'none'}")
        if refused:
            why.append(f"refused: {refused[0]}")
        if not jline:
            why.append("no journal line at the unmount")
        if not read:
            why.append("the note was not read back")
        if not umount:
            why.append("no clean umount2")
        if panic:
            why.append(panic)
        if rc != 0:
            why.append(f"not halted (qemu-halt exit {rc})")
        if not why:
            f = process(["e2fsck", "-fn", vol], capture_output=True, text=True)
            (w / "e2fsck.txt").write_text(f.stdout + f.stderr)
            if f.returncode != 0:
                why.append(f"e2fsck -fn exit {f.returncode}: {(f.stdout + f.stderr).strip().splitlines()[-1:]}")
            c = process(["debugfs", "-R", "cat /jp-note", vol], capture_output=True, text=True)
            if NOTE not in c.stdout:
                why.append(f"debugfs cat /jp-note: {c.stdout.strip()[:80]!r}")
        self.row("JP-runs", not why,
                 "; ".join(why) if why else f"a mke2fs-default 32 GiB ext3 volume ({jblocks} journal blocks in {len(runs)} runs) "
                 "mounted by mount(2), a file written, synced and read back, unmounted; e2fsck -fn clean, debugfs reads it")
        vol.unlink()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", required=True)
    p.add_argument("--disk", required=True)
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("out")
    a = p.parse_args()
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    rows = Rows(a)
    try:
        rows.runs()
    except (RuntimeError, OSError, subprocess.CalledProcessError) as e:
        print(f"FAIL JP {a.firmware}: a tool: {e}", flush=True)
        return 2
    return 1 if rows.failed else 0


if __name__ == "__main__":
    sys.exit(main())
