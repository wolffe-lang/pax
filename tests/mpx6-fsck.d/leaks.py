#!/usr/bin/env python3
"""Deleted files that kept their blocks, counted and given back by fsck.ext2: on Linux, and in PAX started from an archive
with the disk unmounted, as its rescue is.

    leaks.py REPO KERNEL CHECKER WORK [IMAGE]

IMAGE is a volume on which a kernel left such files (links 0, no deletion time, on no list, their blocks and inodes still
marked in use). Without it one is made: 40 files of 1 MiB, every other one losing its name and its link by debugfs. mke2fs,
debugfs, dumpe2fs and e2fsck come from PATH and are run as black boxes. E2FSPROGS_FAKE_TIME fixes this checker's clock.

  F-leaks-count    fsck.ext2 -fn names the files e2fsck -fn names, and says in one line how many they are and what they
                   hold: the space e2fsck -fy then frees, to the KiB. Nothing is written
  F-leaks-free     fsck.ext2 -fy: the free blocks and inodes e2fsck -fy leaves, e2fsck -fn finds nothing, every file with a
                   name reads as before, and the two repaired volumes differ in deletion times and in the superblock's
                   times and mount count alone. The differing blocks are named (NOTE)
  F-leaks-pax      in PAX, one boot: -fn says the same line, -fy frees the same, a second -fn finds nothing
"""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time

repo, kernel, checker, work = (Path(a).resolve() for a in sys.argv[1:5])
given = Path(sys.argv[5]).resolve() if len(sys.argv) > 5 else None
work.mkdir(parents=True, exist_ok=True)
os.environ.update(E2FSPROGS_FAKE_TIME="1700000000", SOURCE_DATE_EPOCH="1700000000", LC_ALL="C")
SAYS = re.compile(r"^(\d+) deleted files? still holds? (\d+) KiB\r?$", re.M)
CLEAN = "fsck.ext2: 0 findings, 0 planned repairs, 0 uncorrected"
bad = 0


def run(*argv):
    p = subprocess.run([str(a) for a in argv], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    return p.returncode, p.stdout.decode(errors="replace")


def must(*argv):
    rc, text = run(*argv)
    if rc:
        raise SystemExit(f"leaks: {argv[0]} exit {rc}: {text[-400:]}")
    return text


def row(name, why, said):
    global bad
    bad += bool(why)
    print(f"{'FAIL' if why else 'PASS'} F-leaks-{name}: " + ("; ".join(why) + " (" + said + ")" if why else said), flush=True)


def free(image):
    text = must("dumpe2fs", "-h", image)
    return tuple(int(re.search(rf"^Free {w}:\s+(\d+)", text, re.M)[1]) for w in ("blocks", "inodes"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy(src, name):
    must("cp", "--sparse=always", src, work / name)
    return work / name


def dead(text):
    return sorted(int(n) for n in re.findall(r"[Dd]eleted inode (\d+) has zero dtime", text))


def make():
    tree, image = work / "tree", work / "made.img"
    tree.mkdir(exist_ok=True)
    for k in range(40):
        (tree / f"f{k}").write_bytes(bytes([k + 1]) * (1 << 20))
    image.unlink(missing_ok=True)
    must("mke2fs", "-q", "-F", "-t", "ext4", "-b", 4096, "-I", 256, "-O",
         "^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,^ext_attr,^resize_inode,^dir_index,^orphan_file",
         "-d", tree, image, "96M")
    cmds = work / "cmds"
    gone = [f"f{k}" for k in range(0, 40, 2)]
    inode = {n: re.search(r"Inode: (\d+)", must("debugfs", "-R", f"stat /{n}", image))[1] for n in gone}
    cmds.write_text("".join(f"unlink /{n}\nsif <{inode[n]}> links_count 0\n" for n in gone))
    must("debugfs", "-w", "-f", cmds, image)
    return image


def files(image):
    """{name: sha256} of the root directory's regular files that have a name."""
    out = {}
    for line in must("debugfs", "-R", "ls -p /", image).splitlines():
        f = line.split("/")
        if len(f) > 5 and f[2].startswith("100"):
            p = subprocess.run(["debugfs", "-R", f"cat /{f[5]}", str(image)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            out[f[5]] = hashlib.sha256(p.stdout).hexdigest()
    return out


image = given or make()
start, names = free(image), files(image)
looked, theirs, ours, guest = (copy(image, n) for n in ("looked.img", "theirs.img", "ours.img", "guest.img"))
before = sha(looked)
rc_e, said_e = run("e2fsck", "-fn", looked)
t0 = time.monotonic()
rc_o, said_o = run(checker, "-fn", looked)
t1 = time.monotonic()
(work / "count.txt").write_text(said_o)
run("e2fsck", "-fy", theirs)
want = free(theirs)
gone, line = dead(said_e), SAYS.search(said_o)
why = []
if not gone:
    why.append("e2fsck finds no such file: nothing was tried")
if dead(said_o) != gone or (rc_e, rc_o) != (4, 4):
    why.append(f"e2fsck -fn exit {rc_e} names {len(gone)}, fsck.ext2 -fn exit {rc_o} names {len(dead(said_o))}")
if not line:
    why.append("no line says how many they are and what they hold")
elif (int(line[1]), int(line[2])) != (len(gone), (want[0] - start[0]) * 4):
    why.append(f"it says '{line[0].strip()}', e2fsck frees {(want[0] - start[0]) * 4} KiB of {len(gone)}")
if sha(looked) != before:
    why.append("it wrote")
row("count", why, f"{line[0].strip() if line else 'no line'}; e2fsck names the same {len(gone)}")

t2 = time.monotonic()
rc_o, said_o = run(checker, "-fy", ours)
t3 = time.monotonic()
(work / "free.txt").write_text(said_o)
rc_n, said_n = run("e2fsck", "-fn", ours)
a, b = theirs.read_bytes(), ours.read_bytes()


def u(at, n=4):
    return int.from_bytes(a[at:at + n], "little")


def known():
    """The bytes that may differ: the superblock's write time, mount count and check time, and i_dtime of each freed inode."""
    yield from range(1024 + 48, 1024 + 54)
    yield from range(1024 + 64, 1024 + 68)
    ipg, isize = u(1024 + 40), u(1024 + 88, 2)
    for ino in gone:
        at = u(4096 + (ino - 1) // ipg * 32 + 8) * 4096 + (ino - 1) % ipg * isize + 20
        yield from range(at, at + 4)


may = set(known())
blocks = [at // 4096 for at in range(0, len(a), 4096) if a[at:at + 4096] != b[at:at + 4096]]
other = [i for g in blocks for i in range(g * 4096, min((g + 1) * 4096, len(a))) if a[i] != b[i] and i not in may]
print(f"NOTE F-leaks: {len(blocks)} blocks differ between the two repaired volumes: {blocks}; bytes in them that are no time or mount "
      f"count: {len(other)} {other[:8]}", flush=True)
del a, b
why = []
if rc_o != 1 or rc_n:
    why.append(f"fsck.ext2 -fy exit {rc_o}, then e2fsck -fn exit {rc_n}")
if free(ours) != want or want[1] - start[1] != len(gone):
    why.append(f"free {free(ours)}, e2fsck leaves {want}")
if files(ours) != names:
    why.append("a file with a name changed")
if other:
    why.append(f"{len(other)} other bytes differ from e2fsck's")
row("free", why, f"free blocks and inodes {start} to {free(ours)}, as e2fsck; {len(names)} files as before")
print(f"NOTE F-leaks-time: Linux, a volume of {image.stat().st_size >> 20} MiB: -fn {t1 - t0:.2f} s, -fy {t3 - t2:.2f} s", flush=True)

(work / "pax-run").write_text("".join(f"/bin/fsck.ext2 {m} /dev/vda\n" for m in ("-fn", "-fy", "-fn")))
must(repo / "tools/mkinitramfs", work / "leaks.cpio", "/dev/:755", "/mnt/:755", f"/bin/fsck.ext2={checker}:755",
     f"/etc/pax-run={work / 'pax-run'}:644")
must(repo / "tools/mkimage", "--conf", repo / "boot/limine-initramfs.conf", "--add", work / "leaks.cpio", "initramfs.cpio", kernel,
     work / "leaks.iso")
serial = work / "pax.serial.txt"
drive = ("-m", "1G", "-drive", f"file={guest},if=none,id=d0,format=raw,cache=writeback", "-device", "virtio-blk-pci,drive=d0")
rc, said = run(repo / "tools/qemu-halt", "--firmware", "bios", "--serial", serial, "--timeout", "600", "--elf", kernel, "--marker",
               "halt|PANIC .*", *(x for q in drive for x in ("--qemu", q)), work / "leaks.iso")
text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
runs = re.split(r"^run \d+: ", text, flags=re.M)[1:]
rc_n, said_n = run("e2fsck", "-fn", guest)
why = []
if rc or len(runs) != 3:
    why.append(f"the guest did not end: exit {rc}, {len(runs)} runs: {said[-200:]} {text[-300:]}")
else:
    told = SAYS.search(runs[0])
    if not told or not line or told[0].strip() != line[0].strip() or dead(runs[0]) != gone:
        why.append(f"-fn says '{told[0].strip() if told else 'nothing'}'")
    if dead(runs[1]) != gone or CLEAN not in runs[2]:
        why.append("-fy or the second -fn does not say what it should")
if rc_n or free(guest) != want or files(guest) != names:
    why.append(f"e2fsck -fn exit {rc_n}, free {free(guest)}, e2fsck leaves {want}")
row("pax", why, f"the same line, the same space back, then nothing found; free {free(guest)}")
for p in (looked, theirs, ours, guest):
    p.unlink()
print(f"F-LEAKS-COMPLETE bad={bad}", flush=True)
sys.exit(1 if bad else 0)
