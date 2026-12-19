#!/usr/bin/env python3
"""A USB disk pulled with work in flight: the stall under the kernel lock, the error to the program, the other disks,
the pulled disk's buffers and the same disk plugged in again.

    pull.py KERNEL WORK [--rows ROW,...] [--accel auto|kvm|tcg] [--firmware bios|uefi]
    pull.py --selftest
    pull.py --images DIR      (the rows' images made with the real tools and read back)
    pull.py --beat PROBE      (the probe's heartbeat, stopped 2.5 s past its mark, on the host)

The exec and cwd rows (EXTRA_ROWS, asked by name): exec runs /mnt/prog (the probe, from the USB disk), pulls the disk
while it waits, and it then touches the last page of 1 MiB of its own data it never used: SIGBUS, or the right
bytes from memory. cwd sits in /mnt/sub, is pulled while idle, opens f1 by a relative name, calls getcwd and
leaves by chdir("/"): EIO or the right answer, never ENOENT for a name that exists.

A row is SCENARIO-FS-CPUS, for example fsync-ext3-4; calm rows are the control (no pull). The hub rows,
hubpull-SCENARIO-ext3-CPUS and hubgone-fsync-ext3-CPUS, run only when named (--rows): the disk at port 1.1 behind
QEMU's usb-hub at root port 1, hubpull pulling the disk and hubgone the hub. STALL's facts name how the stage in
flight ended: kernel/xhci's timeout lines and kernel/usb_storage's recovery lines (completion code 0 is a timeout). Each boot has:
  - the USB disk: an MBR partition at 1 MiB holding ext2 or ext3 with origin and big8 (8 MiB), on QEMU's xHCI, rate
    limited to 1 MiB/s so an operation lasts seconds
  - a virtio disk at /other (ext2) holding big1 (1 MiB) and big2 (2 MiB)
  - /etc/fstab mounting both, so the cache is write-back
The probe (tests/mpx6-usb.d/pull.c) says `PULL now` or `PULL idle` as its operation begins; the disk is pulled
(QMP device_del) 300 ms later. Then the probe prints the operation's answer, /other's reads (1 MiB at once, 2 MiB one
flusher turn later), its heartbeat's longest gap, and `PULL replug`; the same image is plugged in again (QMP
blockdev-add, device_add), and the probe mounts it as sdb and reads origin.

pax#921's rows (U_ROWS, asked by name): files written and closed, never synced, the disk pulled while the probe is
idle, then umount of /mnt; the replug mounts the same image again at /mnt.
  uidle (ext2 and ext3)  UMOUNT: 0 within 2 s. MOUNTS: /proc/mounts lists /mnt no more. LINE: one unmount line for
                         sda1, its B the sum of sda's give-up lines, naming exactly the inodes of the files the replug
                         reads back not whole (`PULL replug file ... whole=0`): all of them when 8 or fewer, else 8 and
                         "and K more" for the rest; with a file missing (its directory block lost) the directory's
                         inode, 2, may be named and counted too. L nonzero on ext3. POINT: the replug mounts at /mnt.
                         BEFORE: origin right. FRESH: an fsync on the new mount answers 0.
  ubusyopen, ubusycwd, ubusymap (ext2)  BUSY: umount1 and umount2 answer EBUSY, and no unmount line comes before the
                         release. RELEASE: after the close (or the child's chdir("/"), or munmap) umount3 answers 0.
                         MOUNTS, LINE (map: P nonzero), POINT, BEFORE and FRESH as uidle.
  uflood (ext2)          40 files: LINE as uidle's, within 300 bytes; the rest as uidle.
  umeta (ext2)           12 empty files, so only metadata is lost (their inodes, the directory's entries): LINE as
                         uidle's, within 300 bytes, each lost file named by its inode or, missing, the directory's
                         too; the rest as uidle.
  uover (ext2)           2 files synced whole, then 2 more created beside them (the same inode-table block), unsynced:
                         LINE as uidle's, so the 2 synced files, read back whole, must not be named. A TRACKED DEFECT
                         (TRACKED_DEFECTS): the kernel names every inode written into a given-up inode-table block since
                         the mount, so it names the 2 whole files too, and the row is red until that is fixed.

The fix's 4b rows (G_ROWS, asked by name), giveup-ext2-1 and -4: 6 MiB of plain writes, pulled while the cache holds
them dirty, as fill; the probe holds on 30 s past the pull. The harness notes when (ms past device_del) each give-up
line naming the pulled disk or its partition first shows in the serial ("block: sda1: N blocks given up", or sda,
or "N buffers given up"), up to
`PULL replug`, and adds them to the row's text as `HOST giveup ms=N` and `HOST watched ms=N`.
  GIVEUP-TIME  a give-up line within 10 s of the pull (two flusher turns), none after it, at least 20 s watched:
               every dirty buffer given up in that time, whatever their number
  OTHER        /other's small1 and small2 (64 KiB each, so no reader presses the cache for room) read whole and
               right, each within the 2 s stall bound

The journal's order and pax#926's observation (OBS_ROWS, asked by name), obs926-ext3-1 and -4: the ext3 volume as
its image left it, never synced by the probe (none of its blocks waits for a checkpoint); big8's mode changed again and
again, until a flusher turn's commit is seen (the journal's count in /proc/fs/jbd2), then on through `PULL idle` and
the pull until the volume refuses (so its inode's block is in the running transaction when the disk goes, no transfer
in flight, no turn near the pull). Three flusher turns later the probe asks a name never looked up (origin) and reads
big8's last part (its map never read): `PULL observe ...`, printed as OBSERVE lines, never judged.
  ERROR    the chmod that ends the loop answers -1 EIO
  JABORT   one "journal: sda1: aborted ..." line, and it comes before the first give-up line that names a
           transaction's buffers ("N buffers given up, T of them a transaction's", T > 0): the journal says it failed
           before the transaction's buffers go. Judged by the serial's order alone.
  END      (when bad) also the setup: the commit count read and seen to move before `PULL idle`

Scenarios: fill (6 MiB written, no fsync, then pulled), calm (4 MiB then fsync, never pulled: the control), fsync
(4 MiB then fsync), read (big8), umount (2 MiB then umount), held (a file held open, pulled idle, then pread, pwrite,
fsync through it).

The bounds each row holds:
  STALL    the heartbeat's longest gap past the mark (sent as the operation begins) at most 2000 ms; it cannot run
           while the kernel lock is held; the longest gap before the mark is a fact
  ERROR    the operation's failure is -1 errno 5, or a short read and then EIO; calm's fsync answers 0
  OTHER    big1 and big2 read whole and right
  BUFFERS  the halt's cache line counts 0 dirty: a given-up line with buffers left behind is a pulled disk's
           queued writes neither written nor given up
  REPLUG   the same image mounts again as sdb, origin right (not for calm)
  HUBEND   (hubpull and hubgone rows) no "bulk transfer timeout" line: a transfer in flight at the pull ends by the
           pull, never by its 30 s stage timeout, which at one processor need not show in the heartbeat
  OTHERWAIT  (every row that pulls, but giveup) the first read of /other after the pull (big1) within 500 ms: a gone
           disk's dirty buffers never make another disk's reader wait for room (FIX4 waited 1.1 to 2.3 s in the fill,
           fsync-ext3 and uflood rows; every other row took 10 to 20 ms)
  END      (when bad) also PREMATURE: a removal line ("removed during a transfer", "removed; its disk refuses I/O",
           "removed; the disk is down") already in the serial when the host pulls the disk (read just before
           device_del), or anywhere in a row that pulls nothing: the kernel took the disk as gone with no pull
           (a stale hub report once did, before every fsync hub row's pull)
  PULLED   (every row that pulls) the kernel's first removal line names the port status that decided it, and that
           status shows the port disconnected: "(hub <path> port <n>: not connected, status 0x<8 hex>)" with
           wPortStatus bit 0 clear, or "(root port <n>: not connected, PORTSC 0x<8 hex>)" with CCS clear; a hubgone
           row may instead name its hub "(hub <path> did not answer twice)". Every removal line that names a cause
           names one such; none comes before the pull. (A report from a hub is never a removal's cause: K1's false
           gone in the read rows came after the pull by chance, which PREMATURE could not see.)
  SEEN     (every row that pulls, the disk idle in the enumerator's eyes) the first removal line seen by the host
           within 1000 ms of device_del (the serial read every 25 ms); a removal before the pull is SEEN bad too
  RECOVER  (every row that pulls) no reset recovery for a transfer that ended because its device was gone (completion
           code 256, part 3). STALL saw the reset plant only by the reset's 2 s wait, which in a read row sits on
           STALL's own 2000 ms (2000 and 2020 ms at the same plant in two runs); the reset's line is there every time.
Each bound prints `<BOUND> <row> ok|over|bad <facts>`, then the row `PASS|FAIL <row>`. Exit 0 when every row passed.
The hubprobe rows (HUBPROBE_ROWS, asked by name): the disk behind the hub pulled as the kernel publishes it ("xhci:
storage ... speed"), while pax_usbd probes it; /etc/fstab names no USB disk and the guest's probe scenario only waits.
They hold PULLED and END, and print `PROBESEEN <row> ms=N ...`, the ms from device_del to the first removal line, with
the probe's deadlines named: reported, never judged (the enumerator answers no port while it probes).
The gap row (GAP_ROWS, asked by name), hubpull-gap-ext3-1: the read row at one processor, the read's lock counts
printed around it (/proc/pax-cpus's "io under-klock N ... off-klock M"). Its bounds are the read row's, and:
  WAITMODE the read's data were awaited off the kernel lock: off-klock grew. Both counts are reported; under-klock is
           not judged. Every synchronous request (`request`, `flush`) is awaited under the lock and counted there,
           and a read makes a few: its inode's block, the indirect blocks that map its range, and a block it needs
           before its readahead's request reaches the driver. So a few under-lock waits come with any read; the
           mark of the fix is that the read's data waits are off the lock, where the stage the pull meets waits in
           the waiter's gap, on the only processor
The owner rows (HUBOWNER_ROWS, asked by name, run on the owner witness kernel in its slow mode:
tests/mpx6-usb.d/ownw-witness.py on a copy of kernel/), hubowner-calm-ext3-4 (as hubcalm, nothing pulled) and
hubowner-fsync-ext3-4 (as hubpull-fsync). The witness keeps each of pax_usbd's own hub GET_STATUS outstanding for 5
ticks (its doorbell rung by whoever looks next after that) and, inside each for a port other than 1, marks the disk's
port pending, so a waiter asking the hub meets pax_usbd's request on the hub's control pipe. Their bounds are
hubcalm's and hubpull-fsync's, and:
  OWNED    at least one "ownw: ask met pax_usbd's request on ep0" line (said as the waiter's ask finds it there):
           the row met the case it is for
  ANSWERS  no answer of pax_usbd's that was another request's ("ownw: port P answered status 0x........"): a port
           other than 1 answering connected or with C_PORT_CONNECTION (only port 1 has a device, and after the pull
           its status carries C_PORT_CONNECTION), or port 1 answering not connected before "PULL now" (anywhere in
           the calm row), while the disk is there
The stuck row (HUBSTUCK_ROWS, asked by name, on the owner witness in its stuck mode), hubstuck-fsync-ext3-4, as
hubpull-fsync: at the pull's report the hub's control pipe answers nothing more, with pax_usbd's request marked
outstanding on it. Its bounds are hubpull-fsync's but SEEN (its 1 s is for a hub that answers) and STALL, whose
bound is 6000 ms here: the waiter holds the kernel lock for the about 4 s it waits on a stuck hub. And:
  STUCK    "ownw: hub stuck: ..." before the first removal line: the row met the case it is for
  DEAFTIME the first removal names the hub not answering twice ("(hub <path> did not answer twice)"), within 6000 ms
           of device_del: the waiter counted pax_usbd's request outstanding past 2 s, and past 4 s, as two failed
           reads, never waiting for the stage's 30 s
Every pull row's device_del comes `--pull-delay` ms (300 unless named) after "PULL now" or "PULL idle".
`--hosted` (tests/mpx6-usb.d/pull-hosted.py, on hosted runners: TCG, 4 host CPUs) judges only what a slow guest
cannot move, RECOVER among it. The timed bounds (HOSTED_REPORTED: STALL, SEEN, OTHERWAIT, DEAFTIME, GIVEUP-TIME, and UMOUNT's 2 s) are
printed as REPORT lines with their times, never judged; what they say beside the time is still judged (a heartbeat
measured, the other process answered, a give-up line seen, the stuck hub's removal named as deaf, the unmount's
answer). Every row that pulls is also held to ENDED, no stage timeout (a transfer in flight at the pull ended by the
pull, never by its 30 s deadline; HUBEND says the same behind a hub), and to HANG: neither the heartbeat's gap after
the pull nor the removal's sight past HANG_MS, 15 s, half the stage deadline. A right kernel is far under it on the
slowest guest (under KVM the gap is 2 s at most, 4.1 s on the stuck row, the removal 75 ms, 4.1 s on the stuck row),
and a kernel that waits for the deadline (the behaviour before the fix, 32 s on every pull) is past it, with or
without a stage-timeout line to say so.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# fill first (another disk's reads with the cache full of the pulled disk's buffers), then calm, the control: fsync's
# work with no pull, what the rate-limited disk alone holds the kernel lock for
SCENARIOS = ("fill", "calm", "fsync", "read", "umount", "held")
ROWS = [f"{s}-{fs}-{n}" for s in SCENARIOS for fs in ("ext2", "ext3") for n in (1, 4)]
# The disk behind a hub (QEMU's usb-hub at root port 1, the disk at its port 1): hubpull pulls the disk, hubgone the
# hub with the disk behind it. Asked by name (--rows); not in the default run.
HUB_ROWS = [f"{t}-{s}-ext3-{n}" for t, s in (("hubpull", "fsync"), ("hubpull", "read"), ("hubgone", "fsync"))
            for n in (1, 4)]


# The pull fix's K1 rows: the calm scenario (4 MiB, fsync, no pull) with the disk behind the hub. A disk taken as gone
# with no pull fails them (fsync EIO, PREMATURE). Asked by name.
HUBCALM_ROWS = [f"hubcalm-calm-ext3-{n}" for n in (1, 4)]
# The pull fix (revision 13): the hub rows' probe-time pull, the disk pulled during its own probe. Asked by name.
HUBPROBE_ROWS = [f"hubprobe-probe-ext3-{n}" for n in (1, 4)]
# The waiter holding the only processor: the hub read row at one processor, its wait shown off the lock. By name.
GAP_ROWS = ["hubpull-gap-ext3-1"]
# The hub control pipe's owner word: a waiter's GET_STATUS while pax_usbd's is outstanding. By name, on the witness.
HUBOWNER_ROWS = ["hubowner-calm-ext3-4", "hubowner-fsync-ext3-4"]
# A hub that dies with pax_usbd's request on its control pipe: the waiter's bound on it. By name, on the stuck witness.
HUBSTUCK_ROWS = ["hubstuck-fsync-ext3-4"]
OWNW_LINE = r"^ownw: ask met pax_usbd's request on ep0$"
OWNW_PORT = r"^ownw: port (\d+) answered status 0x([0-9a-f]{8})$"
OWNW_STUCK = r"^ownw: hub stuck: its control pipe answers nothing from its report naming port 1$"
DEAF_MS = 6000
# A removal line, with the cause the kernel names in parentheses (revision 12's PULLED), or none (before the fix)
REMOVAL_BASE = (r"^(?:xhci|usb-storage): (?:storage )?\S+:? (?:removed during a transfer|removed; its disk refuses I/O|"
                r"removed; the disk is down|removed)")
REMOVAL = REMOVAL_BASE + r"(?: \(.+\))?$"
REMOVAL_CAUSE = re.compile(REMOVAL_BASE + r"(?: \((?P<cause>.+)\))?$", re.M)
SEEN_MS = 1000


# A program running from the pulled disk (exec: it touches a page it never used) and a current directory on it (cwd:
# a relative name, getcwd, then out). Asked by name (--rows); not in the default run.
EXTRA_ROWS = [f"{s}-{fs}-{n}" for s in ("exec", "cwd") for fs, n in (("ext2", 1), ("ext2", 4), ("ext3", 1))]
# pax#921: umount of the pulled disk's volume, idle, busy three ways, a flood. Asked by name (--rows).
U_ROWS = [f"uidle-{fs}-{n}" for fs in ("ext2", "ext3") for n in (1, 4)] + \
    [f"{s}-ext2-{n}" for s in ("ubusyopen", "ubusycwd", "ubusymap", "uflood") for n in (1, 4)] + \
    ["umeta-ext2-1", "uover-ext2-1"]
# Rows red by a known kernel defect, one line each: row -> (the open issue it waits on, the bounds it fails, what is
# wrong). Their verdict stays FAIL (never dropped or excused); a DEFECT line beside it (`defect_line`) says whether it
# failed exactly as predicted, so the follow-up fix has its red row waiting. Each line moves whole into a suite-wide
# table of expected-red rows when there is one.
TRACKED_DEFECTS = {
    "uover-ext2-1": ("#965", {"LINE"}, "an inode named though its change landed, its block lost later"),
}


def defect_line(row, verdicts):
    """The DEFECT line for a tracked row's verdicts, or None for any other row."""
    if row not in TRACKED_DEFECTS:
        return None
    issue, want, why = TRACKED_DEFECTS[row]
    got = {b for b, v, _f in verdicts if v != "ok"}
    state = ("red as predicted" if got == want else "green: fixed, or its precondition missing; read it" if not got
             else f"red, but bad={'+'.join(sorted(got))}, predicted {'+'.join(sorted(want))}")
    return f"DEFECT {row} tracked ({issue}): {why}; {state}"
# The fix's 4b: a pulled disk's dirty buffers given up within two flusher turns, whatever their number. By name (--rows).
G_ROWS = [f"giveup-ext2-{n}" for n in (1, 4)]
# the kernel names the volume's device, the partition: "block: sda1: 500 blocks given up, ..."
GIVE_LINE = r"^block: sda1?: (\d+) (?:blocks|buffers) given up\b"
# The journal's order (obs926): the journal's abort line, and a give-up line naming a transaction's buffers
OBS_ROWS = [f"obs926-ext3-{n}" for n in (1, 4)]
TX_LINE = r"^block: sda1?: (\d+) buffers given up, (\d+) of them a transaction's\b"
ABORT_LINE = r"^journal: sda1?: aborted after an I/O or resource failure; writes refused$"
GIVE_MS = 10000
SMALL = 65536
WATCH_MS = 20000
UNMOUNT_LINE = (r"^ext[234]: sda1: unmounted with its disk gone; (?:nothing was lost|lost since the mount: (\d+) blocks "
                r"\((\d+) file data, (\d+) metadata, (\d+) logged\), (\d+) pages of shared mappings; inodes whose writes "
                r"were lost: (none|[\d ]+?)(?: and (\d+) more)?)$")  # none: only metadata was lost


def parse_row(row):
    """(topology, scenario, fs, cpus): topology root, hubpull, hubgone, hubcalm (behind the hub, nothing pulled) or
    hubprobe (behind the hub, pulled during its probe)."""
    parts = row.split("-")
    if parts[0] in ("hubpull", "hubgone", "hubcalm", "hubprobe", "hubowner", "hubstuck"):
        return parts[0], parts[1], parts[2], parts[3]
    return "root", parts[0], parts[1], parts[2]
MIB = 1 << 20
STALL_MS = 2000
OTHER_MS = 500
BOOT_S = 300


def pattern(n, t, off=0):
    return bytes(((off + i) * 7 + t) & 255 for i in range(n))


def run(argv, **kw):
    argv = [str(a) for a in argv]
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    r = subprocess.run(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def usb_image(d, fs, probe=None):
    """A 40 MiB disk: one MBR partition from 1 MiB, ext2 or ext3, holding origin and big8; with `probe`, also prog
    (the probe, for exec's row) and sub/f1 (for cwd's)."""
    seed = d / "seed"
    seed.mkdir()
    (seed / "origin").write_text("origin-pull\n")
    (seed / "big8").write_bytes(pattern(8 * MIB, ord("b")))
    if probe is not None:
        (seed / "prog").write_bytes(Path(probe).read_bytes())
        os.chmod(seed / "prog", 0o755)
        (seed / "sub").mkdir()
        (seed / "sub" / "f1").write_bytes(b"f1-pull" + bytes(4096 - 7))
    part = d / "part.img"
    with part.open("wb") as f:
        f.truncate(38 * MIB)
    opts = ["-q", "-F", "-t", fs, "-b", "4096", "-E", "nodiscard"] + (["-J", "size=4"] if fs == "ext3" else [])
    run(["mke2fs", *opts, "-d", seed, part])
    raw = d / "usb.raw"
    mbr = bytearray(512)
    mbr[450] = 0x83
    mbr[454:458] = (2048).to_bytes(4, "little")
    mbr[458:462] = ((38 * MIB) // 512).to_bytes(4, "little")
    mbr[510:] = b"\x55\xaa"
    with raw.open("wb") as out:
        out.truncate(40 * MIB)
        out.write(mbr)
        out.seek(MIB)
        out.write(part.read_bytes())
    part.unlink()
    return raw


def other_image(d):
    seed = d / "oseed"
    seed.mkdir()
    (seed / "big1").write_bytes(pattern(MIB, ord("o")))
    (seed / "big2").write_bytes(pattern(2 * MIB, ord("p")))
    # 4b's reads: small, so no reader presses the cache for room
    (seed / "small1").write_bytes(pattern(SMALL, ord("q")))
    (seed / "small2").write_bytes(pattern(SMALL, ord("r")))
    img = d / "other.img"
    with img.open("wb") as f:
        f.truncate(16 * MIB)
    run(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-E", "nodiscard", "-d", seed, img])
    return img


def check_images(d):
    """The rows' images made with the real tools and read back: [problem] (none when right)."""
    bad = []
    d.mkdir(parents=True, exist_ok=False)
    for fs in ("ext2", "ext3"):
        sub = d / fs
        sub.mkdir()
        raw = usb_image(sub, fs)
        head = raw.read_bytes()[:512]
        if head[450] != 0x83 or int.from_bytes(head[454:458], "little") != 2048 or head[510:] != b"\x55\xaa":
            bad.append(f"{fs}: the MBR")
        vol = sub / "vol.img"
        with raw.open("rb") as src, vol.open("wb") as out:
            src.seek(MIB)
            out.write(src.read())
        raw.unlink()
        run(["e2fsck", "-fn", vol])
        if "origin-pull" not in run(["debugfs", "-R", "cat /origin", vol]):
            bad.append(f"{fs}: origin")
        if not re.search(r"Size: 8388608\b", run(["debugfs", "-R", "stat /big8", vol])):
            bad.append(f"{fs}: big8's size")
        journal = "has_journal" in run(["dumpe2fs", "-h", vol])
        if journal != (fs == "ext3"):
            bad.append(f"{fs}: has_journal {journal}")
        vol.unlink()
    other = other_image(d)
    run(["e2fsck", "-fn", other])
    for name, size in (("big1", MIB), ("big2", 2 * MIB), ("small1", SMALL), ("small2", SMALL)):
        if not re.search(rf"Size: {size}\b", run(["debugfs", "-R", f"stat /{name}", other])):
            bad.append(f"other: {name}'s size")
    other.unlink()
    return bad


def facts(text):
    """The probe's PULL lines and the halt's cache line, as a dict."""
    f = {}
    for key, rx in (("op", r"^PULL op (\w+) (?:rc|bytes)=(-?\d+) errno=(\d+) ms=(\d+)$"),
                    ("other1", r"^PULL other1 bytes=(\d+) errno=(\d+) right=(\d) ms=(\d+)$"),
                    ("other2", r"^PULL other2 bytes=(\d+) errno=(\d+) right=(\d) ms=(\d+)$"),
                    ("gap", r"^PULL heartbeat maxgap_ms=(-?\d+) before_ms=(-?\d+)$"),
                    ("gone", r"^PULL gone ms=(-?\d+)$"),
                    ("mount", r"^PULL replug mount (?:at=\S+ )?rc=(-?\d+) errno=(\d+) ms=(\d+)$"),
                    ("at", r"^PULL replug mount at=(\S+) "),
                    ("fresh", r"^PULL op fresh_fsync rc=(-?\d+) errno=(\d+) wrote=(-?\d+)$"),
                    ("listed", r"^PULL mounts listed=(-?\d+)$"),
                    ("ino", r"^PULL ino (\d+)$"),
                    ("readback", r"^PULL replug file name=(u\d+) ino=(-?\d+) whole=([01])( missing)?$"),
                    ("given", GIVE_LINE),
                    ("origin", r"^PULL replug origin=(\w+)$"),
                    ("dirty", r"cache \d+ buffers, .* (\d+) dirty, policy (\S+)$"),
                    ("dropped", r"^block: \S+: (\d+) buffers? given up.*$")):
        m = re.findall(rx, text, re.M)
        f[key] = m
    f["touched"] = re.findall(r"^PULL cold touched value=(\d+)$", text, re.M)
    f["io"] = {w: (int(a), int(b)) for w, a, b in re.findall(r"^PULL io (before|after) under=(-?\d+) off=(-?\d+)$",
                                                               text, re.M)}
    f["aligned"] = re.findall(r"^PULL aligned commits=(-?\d+)\.\.(-?\d+) ms=(\d+)$", text, re.M)
    f["premature"] = re.findall(r"^HOST premature (.+)$", text, re.M)
    f["removals"] = re.findall(REMOVAL, text, re.M)
    f["causes"] = [m.group("cause") for m in REMOVAL_CAUSE.finditer(text)] # None where a line names no cause
    m = re.search(r"^HOST seen (?:ms=(\d+)|none)$", text, re.M)
    f["seen"] = int(m[1]) if m and m[1] is not None else None
    f["hostgive"] = [int(x) for x in re.findall(r"^HOST giveup ms=(\d+)$", text, re.M)]
    f["watched"] = [int(x) for x in re.findall(r"^HOST watched ms=(\d+)$", text, re.M)]
    f["cwdright"] = re.findall(r"^PULL cwdread right=(\d)$", text, re.M)
    f["cwdpath"] = re.findall(r"^PULL cwd path=(\S+)$", text, re.M)
    f["timeouts"] = len(re.findall(r"^xhci: storage .*: bulk transfer timeout", text, re.M))
    f["codes"] = re.findall(r"failed, completion code (\d+); reset recovery (done|failed)", text)
    f["unmount"] = [(m.group(0), m.groups()) for m in re.finditer(UNMOUNT_LINE, text, re.M)]
    # the unmount line's place against the release: the last refused umount's report (umount2's) is printed before the
    # release, and the kernel says its line inside umount3, before the probe can report umount3, so the line must come
    # after the last refused report (in a real run the line always precedes "PULL op umount3")
    refused = list(re.finditer(r"^PULL op umount\d rc=-1 errno=16\b.*$", text, re.M))
    f["line_before_release"] = bool(refused) and any(m.start() < refused[-1].end()
                                                     for m in re.finditer(UNMOUNT_LINE, text, re.M))
    f["done"] = bool(re.search(r"^PULL DONE$", text, re.M))
    f["halt"] = bool(re.search(r"^halt$", text, re.M))
    f["panic"] = bool(re.search(r"PANIC", text))
    return f


def reported(row, text):
    """The hubprobe rows' PROBESEEN line: printed, never judged."""
    if parse_row(row)[0] != "hubprobe":
        return []
    f = facts(text)
    up = re.search(r'^usb-storage: \S+: ".*bytes', text, re.M)
    refused = re.findall(r"^usb-storage: \S+: refused: (.+)$", text, re.M)
    return [f"PROBESEEN {row} ms={f['seen'] if f['seen'] is not None else 'none'} probe_up={'yes' if up else 'no'} "
            f"refused={refused[0] if refused else 'none'} stage_timeouts={f['timeouts']}; the probe's deadlines: 5 s "
            f"a Bulk-Only transfer, 10 s of TEST UNIT READY, a reset recovery's 2 s transfers"]


def observed(text):
    """obs926's OBSERVE lines (pax#926's answers on a gone volume), printed, never judged."""
    return re.findall(r"^PULL observe (.+)$", text, re.M)


def disconnect_cause(cause, topo):
    """Whether a removal line's cause shows its port disconnected (revision 12): a hub port's GET_STATUS with
    wPortStatus bit 0 clear, a root port's PORTSC with CCS clear, or (a hubgone row) its hub not answering twice."""
    m = re.fullmatch(r"hub \S+ port \d+: not connected, status 0x([0-9a-f]{8})", cause or "")
    if m:
        return int(m[1], 16) & 1 == 0
    m = re.fullmatch(r"root port \d+: not connected, PORTSC 0x([0-9a-f]{8})", cause or "")
    if m:
        return int(m[1], 16) & 1 == 0
    return topo in ("hubgone", "hubstuck") and re.fullmatch(r"hub \S+ did not answer twice", cause or "") is not None


def pulled_bound(topo, f):
    """PULLED: the first removal line names its cause, every named cause is a disconnect, none before the pull."""
    causes = f["causes"]
    named = [c for c in causes if c is not None]
    ok = (bool(causes) and causes[0] is not None and all(disconnect_cause(c, topo) for c in named)
          and not f["premature"])
    return ("PULLED", "ok" if ok else "bad", f"removals={len(causes)} named={len(named)} "
                                             f"first={causes[0] if causes else None} premature={len(f['premature'])}")


# Timed bounds a guest under TCG can miss with no fault of the kernel's: reported, never judged, under --hosted.
HOSTED_REPORTED = {"STALL", "SEEN", "OTHERWAIT", "DEAFTIME", "GIVEUP-TIME"}
# --hosted's one time limit: half the stage deadline, so a wait for the deadline cannot pass as a slow guest.
HANG_MS = 15000


def hosted(row, text, verdicts):
    """`verdicts` as --hosted judges them: each timed bound `reported` with its time when what it says beside the time
    holds, `bad` when that does not; UMOUNT by its answer alone; ENDED (no stage timeout) for a row that pulls and has
    no HUBEND, and HANG (no wait past HANG_MS) for every row that pulls."""
    topo, scn, _fs, _cpus = parse_row(row)
    f = facts(text)
    ops = {n: (int(x), int(e)) for n, x, e, _ms in f["op"]}
    held = {
        "STALL": bool(f["gap"]),
        "SEEN": True,  # a removal after the pull, none before: PULLED's
        "OTHERWAIT": bool(f["other1"]),
        "DEAFTIME": bool(f["causes"]) and f["causes"][0] is not None and
                    re.fullmatch(r"hub \S+ did not answer twice", f["causes"][0]) is not None,
        "GIVEUP-TIME": bool(f["hostgive"]),
    }
    out = []
    for b, v, fact in verdicts:
        if b in HOSTED_REPORTED:
            out.append((b, "reported" if held[b] else "bad", fact))
        elif b == "UMOUNT":
            u = ops.get("umount")
            out.append((b, "ok" if u == (0, 0) else "bad", f"umount={u} (its time reported, not judged)"))
        else:
            out.append((b, v, fact))
    if scn != "calm" and topo != "hubprobe":
        if "HUBEND" not in {b for b, _v, _f in verdicts}:
            out.append(("ENDED", "ok" if f["timeouts"] == 0 else "bad", f"stage_timeouts={f['timeouts']}"))
        gap = int(f["gap"][-1][0]) if f["gap"] else None
        over = [x for x in (gap, f["seen"]) if x is not None and x > HANG_MS]
        out.append(("HANG", "ok" if not over else "bad", f"maxgap_ms={gap} seen_ms={f['seen']} limit_ms={HANG_MS}"))
    return out


def judge(row, text, problem=""):
    """[(bound, verdict, facts)] for the row's serial text; `problem`, what went wrong driving it."""
    topo, scn, fs, _cpus = parse_row(row)
    f = facts(text)
    f["fs"] = fs
    if topo == "hubprobe":
        out = [pulled_bound(topo, f)]
        if not f["done"] or not f["halt"] or f["panic"] or problem or f["premature"]:
            out.append(("END", "bad", f"done={f['done']} halt={f['halt']} panic={f['panic']} "
                                      f"premature={f['premature'] or None} {problem}".strip()))
        return out
    out = []
    gap = int(f["gap"][-1][0]) if f["gap"] else None
    before = int(f["gap"][-1][1]) if f["gap"] else None
    stall_ms = DEAF_MS if topo == "hubstuck" else STALL_MS  # a stuck hub is waited on about 4 s, the lock held
    out.append(("STALL", "ok" if gap is not None and 0 <= gap <= stall_ms else "over",
                f"maxgap_ms={gap} before_mark_ms={before} stage_timeouts={f['timeouts']} "
                f"recoveries={','.join(c + ':' + r for c, r in f['codes']) or 'none'}"))
    if topo in ("hubpull", "hubgone", "hubstuck") or (topo == "hubowner" and scn != "calm"):
        # a disk behind a hub: a transfer in flight at the pull ends by the pull, never by its stage timeout (at one
        # processor a 30 s timeout need not show in the heartbeat, as hubpull-read-ext3-1's once did not)
        out.append(("HUBEND", "ok" if f["timeouts"] == 0 else "bad", f"stage_timeouts={f['timeouts']}"))
    if scn not in ("calm", "giveup"):
        o1 = int(f["other1"][-1][3]) if f["other1"] else None
        out.append(("OTHERWAIT", "ok" if o1 is not None and o1 <= OTHER_MS else "bad", f"other1_ms={o1}"))
    if scn != "calm":
        out.append(pulled_bound(topo, f))
        gone = [r for c, r in f["codes"] if c == "256"]
        out.append(("RECOVER", "ok" if not gone else "bad",
                    f"gone_reset_recoveries={len(gone)} recoveries={','.join(c + ':' + r for c, r in f['codes']) or 'none'}"))
        seen_ok = not f["premature"] and f["seen"] is not None and f["seen"] <= SEEN_MS
        if topo != "hubstuck":
            out.append(("SEEN", "ok" if seen_ok else "bad", f"seen_ms={f['seen']} premature={len(f['premature'])}"))
    if topo == "hubowner":
        n = len(re.findall(OWNW_LINE, text, re.M))
        out.append(("OWNED", "ok" if n >= 1 else "bad", f"asks_that_met={n}"))
        # a port other than 1 connected or with C_PORT_CONNECTION; port 1 not connected while the disk is there
        mark = re.search(r"^PULL now$", text, re.M)
        misread = [(m[1], m[2]) for m in re.finditer(OWNW_PORT, text, re.M)
                   if (m[1] != "1" and int(m[2], 16) & 0x10001) or
                   (m[1] == "1" and int(m[2], 16) & 1 == 0 and (scn == "calm" or (mark and m.start() < mark.start())))]
        out.append(("ANSWERS", "ok" if not misread else "bad", f"misread={len(misread)} first={misread[:1]}"))
    if topo == "hubstuck":
        st = re.search(OWNW_STUCK, text, re.M)
        rm = re.search(REMOVAL, text, re.M)
        first_st = bool(st and (rm is None or st.start() < rm.start()))
        out.append(("STUCK", "ok" if first_st else "bad",
                    f"stuck_line={'yes' if st else 'no'} before_first_removal={first_st}"))
        first = f["causes"][0] if f["causes"] else None
        deaf = first is not None and re.fullmatch(r"hub \S+ did not answer twice", first) is not None
        out.append(("DEAFTIME", "ok" if deaf and f["seen"] is not None and f["seen"] <= DEAF_MS else "bad",
                    f"seen_ms={f['seen']} first={first}"))
    if scn == "gap":
        b, a = f["io"].get("before"), f["io"].get("after")
        # off-klock must grow; under-klock is reported, never judged (a read's metadata and its first blocks are
        # synchronous requests, awaited under the lock: a few come with any read)
        mode = b is not None and a is not None and min(b + a) >= 0 and a[1] > b[1]
        grew = f"under+{a[0] - b[0]} off+{a[1] - b[1]}" if b is not None and a is not None else "no counts"
        out.append(("WAITMODE", "ok" if mode else "bad", f"before={b} after={a} (under-klock, off-klock) {grew}"))
    ops = f["op"]
    bad = []
    for name, v, err, ms in ops:
        v, err = int(v), int(err)
        if scn in ("read", "gap"):
            # a short count, then -1 EIO: a read ending early with no error is an end of file that is not there
            if not (v < 8 * MIB and err == 5):
                bad.append(f"{name} bytes={v} errno={err}")
        elif scn == "held" and name == "pwrite":
            # a write-back write may land in the cache (as M13-pull allows); the fsync after it must say EIO
            if not (v == 4096 or (v == -1 and err == 5)):
                bad.append(f"{name} rc={v} errno={err}")
        elif scn == "held" and name in ("pread", "fsync"):
            if not (v == -1 and err == 5):
                bad.append(f"{name} rc={v} errno={err}")
        elif scn == "exec" and name == "exec":
            # SIGBUS (1000 + 7) for the page it could not have, or the bytes right from what is still in memory
            if not (v == 1007 or (v == 0 and f["touched"] == ["90"])):
                bad.append(f"{name} status={v} touched={f['touched']}")
        elif scn == "cwd" and name == "cwdopen":
            if not ((v == -1 and err == 5) or v == 0):
                bad.append(f"{name} rc={v} errno={err}")
        elif scn == "cwd" and name == "cwdread":
            if not ((v == -1 and err == 5) or (v == 4096 and f["cwdright"] == ["1"])):
                bad.append(f"{name} rc={v} errno={err} right={f['cwdright']}")
        elif scn == "cwd" and name == "getcwd":
            if not ((v == -1 and err == 5) or (v == 0 and f["cwdpath"] == ["/mnt/sub"])):
                bad.append(f"{name} rc={v} errno={err} path={f['cwdpath']}")
        elif scn == "cwd" and name == "chdir":
            if not (v == 0 and err == 0):
                bad.append(f"{name} rc={v} errno={err}")
        elif scn == "calm":
            if not (v == 0 and err == 0):
                bad.append(f"{name} rc={v} errno={err}")
        elif scn == "obs926" and name == "chmod":
            if not (v == -1 and err == 5):
                bad.append(f"{name} rc={v} errno={err}")
        elif scn in ("fsync", "umount"):
            if not (v == -1 and err == 5):
                bad.append(f"{name} rc={v} errno={err}")
    if scn[0] == "u" and scn != "umount":
        return out + judge_u(scn, f, problem) + [buffers_bound(f)]
    if scn not in ("fill", "giveup") and not ops:
        bad.append("no answer")
    out.append(("ERROR", "ok" if not bad else "bad", "; ".join(bad) or ",".join(f"{n}={v}/{e}" for n, v, e, _m in ops)))
    other = []
    for key, want in ((("other1", SMALL), ("other2", SMALL)) if scn == "giveup" else (("other1", MIB), ("other2", 2 * MIB))):
        m = f[key]
        if not m or int(m[-1][0]) != want or m[-1][2] != "1":
            other.append(f"{key}={m[-1] if m else None}")
        elif scn == "giveup" and int(m[-1][3]) > STALL_MS:
            other.append(f"{key} ms={m[-1][3]}")
    out.append(("OTHER", "ok" if not other else "bad", "; ".join(other) or "big1 big2 right"))
    if scn == "giveup":
        g, w = f["hostgive"], max(f["watched"], default=0)
        ok = bool(g) and g[0] <= GIVE_MS and max(g) <= GIVE_MS and w >= WATCH_MS
        out.append(("GIVEUP-TIME", "ok" if ok else "bad",
                    f"lines={len(g)} first_ms={g[0] if g else None} last_ms={max(g) if g else None} watched_ms={w} "
                    f"given={sum(int(n) for n in f['given'])}"))
    out.append(buffers_bound(f))
    if scn == "obs926":
        lines = text.splitlines()
        tx = next((i for i, x in enumerate(lines) if (m := re.match(TX_LINE, x)) and int(m[2]) > 0), None)
        ab = [i for i, x in enumerate(lines) if re.match(ABORT_LINE, x)]
        ok = tx is not None and len(ab) == 1 and ab[0] < tx
        out.append(("JABORT", "ok" if ok else "bad", f"aborted_lines={len(ab)} first_abort_line={ab[0] if ab else None} "
                                                      f"tx_giveup_line={tx}"))
    if scn != "calm":
        mount = f["mount"][-1] if f["mount"] else None
        rp = mount is not None and mount[0] == "0" and f["origin"] == ["right"]
        out.append(("REPLUG", "ok" if rp else "bad", f"mount={mount} origin={f['origin']}"))
    policy = f["dirty"][-1][1] if f["dirty"] else None
    seen = scn == "calm" or (bool(f["gone"]) and all(int(g) >= 0 for g in f["gone"]))
    early = f["premature"] or (scn == "calm" and f["removals"])
    al = f["aligned"][-1] if f["aligned"] else None
    unaligned = scn == "obs926" and not (al is not None and 0 <= int(al[0]) < int(al[1]))
    if not f["done"] or not f["halt"] or f["panic"] or problem or policy != "write-back" or not seen or early or unaligned:
        out.append(("END", "bad", f"done={f['done']} halt={f['halt']} panic={f['panic']} policy={policy} "
                                  f"gone={f['gone']} premature={early or None}{f' aligned={al}' if unaligned else ''} "
                                  f"{problem}".strip()))
    return out


def buffers_bound(f):
    """BUFFERS: the halt's cache line counts 0 dirty, in every row."""
    dirty = int(f["dirty"][-1][0]) if f["dirty"] else None
    return ("BUFFERS", "ok" if dirty == 0 else "bad", f"dirty_at_halt={dirty} named={len(f['dropped'])}")


def judge_u(scn, f, problem):
    """pax#921's bounds for a u* row (the STALL bound already judged)."""
    out = []
    ops = {n: (int(v), int(e), int(ms)) for n, v, e, ms in f["op"]}
    if scn in ("uidle", "uflood", "umeta", "uover"):
        u = ops.get("umount")
        out.append(("UMOUNT", "ok" if u is not None and u[:2] == (0, 0) and u[2] <= STALL_MS else "bad", f"umount={u}"))
    else:
        b = [ops.get("umount1"), ops.get("umount2")]
        out.append(("BUSY", "ok" if all(x is not None and x[:2] == (-1, 16) for x in b) and not f["line_before_release"]
                    else "bad", f"umount1={b[0]} umount2={b[1]} line_before_release={f['line_before_release']}"))
        u = ops.get("umount3")
        out.append(("RELEASE", "ok" if u is not None and u[:2] == (0, 0) else "bad", f"umount3={u}"))
    out.append(("MOUNTS", "ok" if f["listed"] == ["0"] else "bad", f"listed={f['listed']}"))
    lines = f["unmount"]
    why = []
    if len(lines) != 1:
        why.append(f"{len(lines)} lines")
    else:
        text, g = lines[0]
        given = sum(int(n) for n in f["given"])
        inos = [int(i) for i in f["ino"]]
        if len(text) > 300:
            why.append(f"{len(text)} bytes")
        if g[0] is None:
            why.append("nothing lost, though the files were never synced")
        else:
            blocks, _data, _meta, logged, pages = (int(x) for x in g[:5])
            named = [] if g[5] == "none" else [int(x) for x in g[5].split()]
            more = int(g[6]) if g[6] else 0
            if blocks != given:
                why.append(f"B={blocks} given={given}")
            # the inodes of the files the replug reads back not whole, named exactly (8, then "and K more")
            files = f["readback"]
            lost = {int(i) for _n, i, w, _m in files if w == "0"}
            missing = any(m for _n, _i, _w, m in files)
            extra = {2} if missing else set()
            count = len(named) + more
            if not files:
                why.append("no replug readback")
            elif len(files) != len(inos):
                why.append(f"read back {len(files)} files of {len(inos)} written")
            if files and not set(named) <= lost | extra:
                why.append(f"named {sorted(set(named) - lost - extra)} read back whole")
            if files and count not in ({len(lost)} | ({len(lost) + 1} if missing else set())):
                why.append(f"named={len(named)} more={more}, {len(lost)} files not whole")
            if count <= 8 and more:
                why.append(f"{more} more with only {count}")
            if count > 8 and len(named) != 8:
                why.append(f"{len(named)} named of {count}")
            if files and len(lost) <= 8 and not lost <= set(named):
                why.append(f"not whole and not named: {sorted(lost - set(named))}")
            if f.get("fs") == "ext3" and logged == 0:
                why.append("L=0 on ext3")
            if scn == "ubusymap" and pages == 0:
                why.append("P=0 with a written mapping")
    out.append(("LINE", "ok" if not why else "bad", "; ".join(why) or lines[0][0][:120]))
    mount = f["mount"][-1] if f["mount"] else None
    out.append(("POINT", "ok" if mount is not None and mount[0] == "0" and f["at"] == ["/mnt"] else "bad",
                f"mount={mount} at={f['at']}"))
    out.append(("BEFORE", "ok" if f["origin"] == ["right"] else "bad", f"origin={f['origin']}"))
    fresh = f["fresh"][-1] if f["fresh"] else None
    out.append(("FRESH", "ok" if fresh is not None and fresh[:2] == ("0", "0") else "bad", f"fresh_fsync={fresh}"))
    policy = f["dirty"][-1][1] if f["dirty"] else None
    seen = bool(f["gone"]) and all(int(g) >= 0 for g in f["gone"])
    if not f["done"] or not f["halt"] or f["panic"] or problem or policy != "write-back" or not seen or f["premature"]:
        out.append(("END", "bad", f"done={f['done']} halt={f['halt']} panic={f['panic']} policy={policy} "
                                  f"gone={f['gone']} premature={f['premature'] or None} {problem}".strip()))
    return out


def session_class(usb):
    """arrival.py's Session with a longer run: a row can stall twice (60 s each at most, by the reading)."""
    base = usb["Session"]

    class PullSession(base):
        def __init__(self, directory, args, iso, devices):
            self.log = directory / "serial.log"
            self.log.touch()
            fifo = directory / "keys"
            os.mkfifo(fifo, 0o600)
            self.keys = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
            self.temp = tempfile.TemporaryDirectory()
            self.sock = Path(self.temp.name) / "qmp"
            self.qmp = socket.socket(socket.AF_UNIX)
            self.qmp.settimeout(10)
            self.reader = None
            self.sent = 0
            self.offset = 0
            self.record = (directory / "qmp.log").open("w")
            self.runner = (directory / "runner.log").open("wb")
            argv = [ROOT / "tools/qemu-run", "--firmware", args.firmware, "--accel", args.accel,
                    "--timeout", str(BOOT_S), "--serial", self.log, "--serial-input", fifo, iso, "--", "-m", "512M",
                    "-qmp", f"unix:{self.sock},server=on,wait=off", "-device", "qemu-xhci,id=bus,p2=8,p3=8", *devices]
            self.q = subprocess.Popen(argv, stdout=self.runner, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    return PullSession


def watch_pull(guest, pulled, early, until, timeout, giveups=False):
    """After device_del, until `until` shows (the serial read every 25 ms): `HOST seen ms=N`, the first removal line's
    first sight in ms past `pulled` (`early` removal lines were there before the pull), or `HOST seen none`; for 4b
    (`giveups`) also `HOST giveup ms=N` for each give-up line naming sda and then `HOST watched ms=N`."""
    lines, seen = [], None
    rx, rm, end = re.compile(GIVE_LINE, re.M), re.compile(REMOVAL, re.M), re.compile(until, re.M)
    stop = time.monotonic() + timeout
    while time.monotonic() < stop:
        text = guest.text()
        now = int((time.monotonic() - pulled) * 1000)
        if giveups:
            lines += [now] * (len(rx.findall(text)) - len(lines))
        if seen is None and len(rm.findall(text)) > early:
            seen = now
        if end.search(text, guest.offset) or guest.q.poll() is not None:
            break
        time.sleep(0.025)
    out = "".join(f"HOST giveup ms={n}\n" for n in lines)
    if giveups:
        out += f"HOST watched ms={int((time.monotonic() - pulled) * 1000)}\n"
    return out + (f"HOST seen ms={seen}\n" if seen is not None else "HOST seen none\n")


def joined(serial, host):
    """The row's text: the serial, then the host's lines. The serial's last line may still lack its newline (the
    guest's "halt" is seen as it is typed, and the session closes then): it is ended, so the host's lines start lines
    of their own and "halt" reads as the line it is."""
    return serial + ("\n" if serial and not serial.endswith("\n") else "") + host


def boot(args, row, usb):
    """The row's serial text, and what went wrong driving it (empty when nothing did)."""
    topo, scn, fs, cpus = parse_row(row)
    d = args.work / row
    d.mkdir()
    raw = usb_image(d, fs, args.work / "pull" if scn in ("exec", "cwd") else None)
    other = other_image(d)
    # hubprobe: no USB line, so the boot never waits on the disk pulled during its probe
    (d / "fstab").write_text(("" if topo == "hubprobe" else f"/dev/sda1 /mnt {fs} defaults 0 0\n")
                             + "/dev/vda /other ext2 defaults 0 0\n")
    files = ["/mnt/", "/mnt2/", "/other/", f"/etc/fstab={d / 'fstab'}:644", f"/bin/pull={args.work / 'pull'}:755"]
    iso = usb["make_iso"](d, args.kernel, f"/bin/pull {scn} {fs}", files)
    devices = ["-smp", cpus,
               "-drive", f"file={raw},format=raw,if=none,id=drivea,throttling.bps-total=1048576"]
    if topo == "root":
        devices += ["-device", "usb-storage,id=diska,bus=bus.0,port=1,drive=drivea,removable=on"]
    else:
        devices += ["-device", "usb-hub,id=hub1,bus=bus.0,port=1",
                    "-device", "usb-storage,id=diska,bus=bus.0,port=1.1,drive=drivea,removable=on"]
    devices += ["-drive", f"file={other},format=raw,if=none,id=other", "-device", "virtio-blk-pci,drive=other"]
    guest = session_class(usb)(d, args, iso, devices)
    problem = ""
    host = ""
    try:
        guest.connect()
        if scn == "calm":
            guest.wait(r"^PULL calm$", timeout=120)
            guest.wait(r"^PULL DONE$", timeout=BOOT_S)
        elif topo == "hubprobe":
            # the disk pulled as the kernel publishes it: pax_usbd probes it next, in its own context
            guest.wait(r"^xhci: storage usb\S+ speed ", timeout=120)
            early = [m.group(0) for m in re.finditer(REMOVAL, guest.text(), re.M)]
            host += "".join(f"HOST premature {line}\n" for line in early)
            guest.execute("device_del", id="diska")
            pulled = time.monotonic()
            (d / "pulled.txt").write_text(f"{pulled}\n")
            host += watch_pull(guest, pulled, len(early), r"^PULL DONE$", BOOT_S)
            guest.wait(r"^PULL DONE$", timeout=BOOT_S)
        else:
            guest.wait(r"^PULL (now|idle)$", timeout=120)
            time.sleep(args.pull_delay / 1000)
            host += f"HOST pull_delay ms={args.pull_delay}\n"
            # PREMATURE: a removal line before the pull is a disk taken as gone with no pull
            early = [m.group(0) for m in re.finditer(REMOVAL, guest.text(), re.M)]
            host += "".join(f"HOST premature {line}\n" for line in early)
            guest.execute("device_del", id="hub1" if topo == "hubgone" else "diska")
            pulled = time.monotonic()
            (d / "pulled.txt").write_text(f"{pulled}\n")
            watched = watch_pull(guest, pulled, len(early), r"^PULL replug$", BOOT_S, giveups=scn == "giveup")
            if scn == "giveup":
                (d / "giveups.txt").write_text(watched)
            host += watched
            guest.wait(r"^PULL replug$", timeout=BOOT_S)
            # the pulled drive went with its device; its image again, as a new drive (no lock held on it now)
            guest.execute("blockdev-add", driver="raw", **{"node-name": "replug"},
                          file={"driver": "file", "filename": str(raw), "locking": "off"})
            guest.execute("device_add", driver="usb-storage", bus="bus.0", port="2", id="diskr", drive="replug",
                          removable=True)
            guest.wait(r"^PULL DONE$", timeout=120)
        guest.wait(r"^halt$", timeout=120)
    except Exception as exc:
        problem = repr(exc)[:300]
    finally:
        try:
            guest.close()
        except Exception as exc:
            (d / "close.txt").write_text(repr(exc))
    text = joined(guest.text(), host)
    raw.unlink()
    other.unlink()
    return text, problem


CAUSE_LINE = "xhci: storage usb1-1: removed (root port 1: not connected, PORTSC 0x00020000)"


def selftest():
    bad = []
    good = ("PULL now\nPULL op fsync rc=-1 errno=5 ms=120\nPULL gone ms=40\n"
            "xhci: storage usb1-1: removed (root port 1: not connected, PORTSC 0x00020000)\n"
            "PULL other1 bytes=1048576 errno=0 right=1 ms=30\nPULL other2 bytes=2097152 errno=0 right=1 ms=50\n"
            "PULL heartbeat maxgap_ms=150 before_ms=20\nPULL replug\nPULL replug mount rc=0 errno=0 ms=900\nPULL replug origin=right\n"
            "PULL DONE\nblock: vda: 1 reads; cache 512 buffers, 3 hits, 4 misses, 5 taken back, 6 fresh, 0 written again "
            "while dirty, 0 dirty, policy write-back\nhalt\nHOST seen ms=40\n")
    v = {b: k for b, k, _f in judge("fsync-ext3-1", good)}
    if v != {"STALL": "ok", "OTHERWAIT": "ok", "PULLED": "ok", "RECOVER": "ok", "SEEN": "ok", "ERROR": "ok", "OTHER": "ok",
             "BUFFERS": "ok", "REPLUG": "ok"}:
        bad.append(f"a right row judged {v}")
    stalled = good.replace("maxgap_ms=150", "maxgap_ms=30120")
    if {b: k for b, k, _f in judge("fsync-ext3-1", good.replace("before_ms=20", "before_ms=9000"))}["STALL"] != "ok":
        bad.append("a gap before the mark counted as the pull's")
    if {b: k for b, k, _f in judge("fsync-ext3-1", stalled)}["STALL"] != "over":
        bad.append("a 30 s gap not over")
    lost = good.replace("other2 bytes=2097152 errno=0 right=1", "other2 bytes=0 errno=5 right=0")
    if {b: k for b, k, _f in judge("fsync-ext3-1", lost)}["OTHER"] != "bad":
        bad.append("an EIO on the other disk passed")
    dirty = good.replace(" 0 dirty, policy", " 87 dirty, policy")
    if {b: k for b, k, _f in judge("fsync-ext3-1", dirty)}["BUFFERS"] != "bad":
        bad.append("87 dirty buffers at the halt passed")
    # a give-up line with buffers left behind (a gone disk's queued writes) is not enough
    left = dirty.replace("PULL heartbeat", "block: sda1: 145 buffers given up, their writes lost (the disk is gone); 0 clean "
                         "ones left to the cache\nPULL heartbeat")
    if left == dirty or {b: k for b, k, _f in judge("fsync-ext3-1", left)}["BUFFERS"] != "bad":
        bad.append("dirty buffers at the halt beside a give-up line passed")
    ok0 = good.replace("PULL op fsync rc=-1 errno=5", "PULL op fsync rc=0 errno=0")
    if {b: k for b, k, _f in judge("fsync-ext3-1", ok0)}["ERROR"] != "bad":
        bad.append("an fsync answering 0 after the pull passed")
    short = good.replace("PULL op fsync rc=-1 errno=5 ms=120", "PULL op read bytes=3145728 errno=5 ms=3000")
    if {b: k for b, k, _f in judge("read-ext2-1", short)}["ERROR"] != "ok":
        bad.append("a short read judged wrong")
    if {b: k for b, k, _f in judge("fsync-ext3-1", good.replace("PULL DONE\n", ""))}.get("END") != "bad":
        bad.append("a missing DONE passed")
    eof = good.replace("PULL op fsync rc=-1 errno=5 ms=120", "PULL op read bytes=3145728 errno=0 ms=3000")
    if {b: k for b, k, _f in judge("read-ext2-1", eof)}["ERROR"] != "bad":
        bad.append("a read ending early with no error passed")
    held = good.replace("PULL op fsync rc=-1 errno=5 ms=120\n", "PULL op pread rc=-1 errno=5 ms=1\n"
                        "PULL op pwrite rc=4096 errno=0 ms=1\nPULL op fsync rc=-1 errno=5 ms=1\n")
    if {b: k for b, k, _f in judge("held-ext2-1", held)}["ERROR"] != "ok":
        bad.append("a held file's cached write judged wrong")
    if {b: k for b, k, _f in judge("held-ext2-1", held.replace("pread rc=-1 errno=5", "pread rc=65536 errno=0"))}["ERROR"] != "bad":
        bad.append("a pread of uncached data answering after the pull passed")
    if {b: k for b, k, _f in judge("fsync-ext3-1", good, "RuntimeError('missing ^PULL replug$')")}.get("END") != "bad":
        bad.append("a guest that never reached the replug passed")
    if {b: k for b, k, _f in judge("fsync-ext3-1", good.replace("policy write-back", "policy write-through"))}.get("END") != "bad":
        bad.append("a write-through cache passed")
    if {b: k for b, k, _f in judge("fsync-ext3-1", good.replace("PULL gone ms=40", "PULL gone ms=-1"))}.get("END") != "bad":
        bad.append("a disk never gone passed")
    calm = ("PULL calm\nPULL op fsync rc=0 errno=0 ms=4100\n"
            "PULL other1 bytes=1048576 errno=0 right=1 ms=30\nPULL other2 bytes=2097152 errno=0 right=1 ms=50\n"
            "PULL heartbeat maxgap_ms=180 before_ms=20\nPULL DONE\nblock: vda: 1 reads; cache 512 buffers, 3 hits, "
            "4 misses, 5 taken back, 6 fresh, 0 written again while dirty, 0 dirty, policy write-back\nhalt\n")
    v = {b: k for b, k, _f in judge("calm-ext2-1", calm)}
    if v != {"STALL": "ok", "ERROR": "ok", "OTHER": "ok", "BUFFERS": "ok"}:
        bad.append(f"a right control judged {v}")
    if {b: k for b, k, _f in judge("calm-ext2-1", calm.replace("fsync rc=0 errno=0", "fsync rc=-1 errno=5"))}["ERROR"] != "bad":
        bad.append("a control's failed fsync passed")
    if parse_row("hubgone-fsync-ext3-4") != ("hubgone", "fsync", "ext3", "4") or \
            parse_row("fill-ext2-1") != ("root", "fill", "ext2", "1"):
        bad.append("the row names")
    hub = good.replace("PULL heartbeat", "xhci: storage usb1-1.1: bulk transfer timeout, DCI 3\n"
                       "usb-storage: usb1-1.1: data failed, completion code 0; reset recovery failed, the disk is down\n"
                       "PULL heartbeat")
    v = {b: (k, x) for b, k, x in judge("hubpull-fsync-ext3-1", hub)}
    if v["ERROR"][0] != "ok" or "stage_timeouts=1 recoveries=0:failed" not in v["STALL"][1]:
        bad.append(f"a hub row's facts {v}")
    if v.get("HUBEND", ("",))[0] != "bad":
        bad.append("a hub row's stage timeout passed")
    if {b: k for b, k, _f in judge("fill-ext2-1", good.replace("right=1 ms=30", "right=1 ms=1840"))}.get("OTHERWAIT") != "bad":
        bad.append("a wait of 1840 ms for /other passed")
    if {b: k for b, k, _f in judge("uflood-ext2-4", good.replace("right=1 ms=30", "right=1 ms=501"))}.get("OTHERWAIT") != "bad":
        bad.append("a u row's wait of 501 ms for /other passed")
    if {b: k for b, k, _f in judge("fsync-ext3-4", good.replace("right=1 ms=30", "right=1 ms=500"))}.get("OTHERWAIT") != "ok":
        bad.append("a read of /other at the bound judged wrong")
    if {b: k for b, k, _f in judge("fsync-ext3-4", good.replace("PULL other1 bytes=1048576 errno=0 right=1 ms=30\n", ""))}.get("OTHERWAIT") != "bad":
        bad.append("a row with no read of /other passed OTHERWAIT")
    if "OTHERWAIT" in {b for b, _k, _f in judge("calm-ext2-1", calm)}:
        bad.append("a calm row judged on OTHERWAIT")
    if {b: k for b, k, _f in judge("hubgone-fsync-ext3-4", good)}.get("HUBEND") != "ok":
        bad.append("a hub row with no stage timeout judged wrong")
    if "HUBEND" in {b for b, _k, _f in judge("fsync-ext3-4", hub)}:
        bad.append("a root row judged on HUBEND")
    ex = good.replace("PULL op fsync rc=-1 errno=5 ms=120", "PULL op exec rc=1007 errno=0 ms=40")
    if {b: k for b, k, _f in judge("exec-ext2-1", ex)}["ERROR"] != "ok":
        bad.append("a program ended by SIGBUS judged wrong")
    if {b: k for b, k, _f in judge("exec-ext2-1", ex.replace("rc=1007", "rc=0") + "PULL cold touched value=0\n")}["ERROR"] != "bad":
        bad.append("a program reading zeros for its own bytes passed")
    cw = good.replace("PULL op fsync rc=-1 errno=5 ms=120\n", "PULL op cwdopen rc=-1 errno=5 ms=1\nPULL op getcwd rc=0 "
                      "errno=0 ms=1\nPULL cwd path=/mnt/sub\nPULL op chdir rc=0 errno=0 ms=0\n")
    if {b: k for b, k, _f in judge("cwd-ext2-1", cw)}["ERROR"] != "ok":
        bad.append("a right current directory judged wrong")
    if {b: k for b, k, _f in judge("cwd-ext2-1", cw.replace("cwdopen rc=-1 errno=5", "cwdopen rc=-1 errno=2"))}["ERROR"] != "bad":
        bad.append("ENOENT for a name that exists passed")
    if {b: k for b, k, _f in judge("cwd-ext2-1", cw.replace("getcwd rc=0 errno=0", "getcwd rc=-1 errno=2"))}["ERROR"] != "bad":
        bad.append("getcwd's ENOENT passed")
    if {b: k for b, k, _f in judge("exec-ext2-1", ex.replace("PULL op exec rc=1007 errno=0 ms=40\n", ""))}["ERROR"] != "bad":
        bad.append("an exec row with no answer passed")
    # the kernel's unmount line comes inside the umount call, so before the probe's report of it
    UL = ("ext2: sda1: unmounted with its disk gone; lost since the mount: 256 blocks (254 file data, 2 metadata, "
          "0 logged), 0 pages of shared mappings; inodes whose writes were lost: 12 13")
    ui = ("PULL ino 12\nPULL ino 13\nPULL wrote files=2 bytes=1048576\nPULL idle\nPULL gone ms=40\n"
          "xhci: storage usb1-1: removed (root port 1: not connected, PORTSC 0x00020000)\n"
          "block: sda1: 256 blocks given up, their writes lost (the disk refuses writes); 256 since boot\n"
          + UL + "\nPULL op umount rc=0 errno=0 ms=30\nPULL mounts listed=0\n"
          "PULL other1 bytes=1048576 errno=0 right=1 ms=30\nPULL other2 bytes=2097152 errno=0 right=1 ms=50\n"
          "PULL heartbeat maxgap_ms=150 before_ms=20\nPULL replug\nPULL replug mount at=/mnt rc=0 errno=0 ms=900\n"
          "PULL replug file name=u00 ino=12 whole=0\nPULL replug file name=u01 ino=13 whole=0\n"
          "PULL op fresh_fsync rc=0 errno=0 wrote=4096\nPULL replug origin=right\nPULL DONE\n"
          "block: vda: 1 reads; cache 512 buffers, 3 hits, 4 misses, 5 taken back, 6 fresh, 0 written again while "
          "dirty, 0 dirty, policy write-back\nhalt\nHOST seen ms=40\n")
    vu = {b: k for b, k, _f in judge("uidle-ext2-1", ui)}
    if [b for b, k in vu.items() if k != "ok"] or set(vu) != {"STALL", "OTHERWAIT", "PULLED", "RECOVER", "SEEN", "UMOUNT",
                                                              "MOUNTS", "LINE", "POINT", "BEFORE", "FRESH", "BUFFERS"}:
        bad.append(f"a right uidle row judged {vu}")
    for planted, bound in ((ui.replace("PULL op umount rc=0 errno=0", "PULL op umount rc=-1 errno=5"), "UMOUNT"),
                           (ui.replace("listed=0", "listed=1"), "MOUNTS"),
                           (ui.replace("were lost: 12 13", "were lost: 12"), "LINE"),
                           (ui.replace("were lost: 12 13", "were lost: none"), "LINE"),
                           (ui.replace("256 blocks (254", "255 blocks (254"), "LINE"),
                           (ui.replace("mount at=/mnt rc=0", "mount at=/mnt rc=-1"), "POINT"),
                           (ui.replace("fresh_fsync rc=0 errno=0", "fresh_fsync rc=-1 errno=5"), "FRESH")):
        if {b: k for b, k, _f in judge("uidle-ext2-1", planted)}[bound] != "bad":
            bad.append(f"a planted {bound} miss passed")
    if len(re.findall(UNMOUNT_LINE, "ext2: sda1: unmounted with its disk gone; lost since the mount: 1 blocks (0 file data, "
                      "0 metadata, 1 logged), 0 pages of shared mappings; inodes whose writes were lost: none", re.M)) != 1:
        bad.append("an unmount line naming no inode not read")
    if {b: k for b, k, _f in judge("uidle-ext3-1", ui)}["LINE"] != "bad":
        bad.append("an ext3 unmount with nothing logged passed")
    busy = ui.replace(UL + "\nPULL op umount rc=0 errno=0 ms=30\n", "PULL op umount1 rc=-1 errno=16 ms=5\n"
                      "PULL op umount2 rc=-1 errno=16 ms=5\n" + UL + "\nPULL op umount3 rc=0 errno=0 ms=30\n")
    if busy == ui:
        bad.append("the busy fixture did not apply")
    vb = {b: k for b, k, _f in judge("ubusyopen-ext2-1", busy)}
    if [b for b, k in vb.items() if k != "ok"] or "BUSY" not in vb or "RELEASE" not in vb:
        bad.append(f"a right busy row judged {vb}")
    early = busy.replace("PULL op umount1", "ext2: sda1: unmounted with its disk gone; nothing was lost\nPULL op umount1")
    if {b: k for b, k, _f in judge("ubusyopen-ext2-1", early)}["BUSY"] != "bad":
        bad.append("an unmount line before the release passed")
    between = busy.replace("PULL op umount2", "ext2: sda1: unmounted with its disk gone; nothing was lost\nPULL op umount2")
    if {b: k for b, k, _f in judge("ubusyopen-ext2-1", between)}["BUSY"] != "bad":
        bad.append("an unmount line before the last refused umount's report passed")
    if {b: k for b, k, _f in judge("ubusyopen-ext2-1", busy.replace("umount1 rc=-1 errno=16", "umount1 rc=0 errno=0"))}["BUSY"] != "bad":
        bad.append("a busy volume unmounted passed")
    fl = ui.replace("PULL ino 12\nPULL ino 13\n", "".join(f"PULL ino {12 + i}\n" for i in range(40))).replace(
        "were lost: 12 13", "were lost: 12 13 14 15 16 17 18 19 and 32 more").replace(
        "PULL replug file name=u00 ino=12 whole=0\nPULL replug file name=u01 ino=13 whole=0\n",
        "".join(f"PULL replug file name=u{i:02d} ino={12 + i} whole=0\n" for i in range(40)))
    # the readback decides: 12 files whole of 40, so 28 lost (8 named and 20 more); a whole file named; a lost one
    # left out when 8 or fewer; a missing file lets the directory's inode be named
    part = fl.replace("were lost: 12 13 14 15 16 17 18 19 and 32 more", "were lost: 12 13 14 15 16 17 18 19 and 20 more")
    for i in range(28, 40):
        part = part.replace(f"name=u{i:02d} ino={12 + i} whole=0", f"name=u{i:02d} ino={12 + i} whole=1")
    if [b for b, k in {b: k for b, k, _f in judge("uflood-ext2-1", part)}.items() if k != "ok"]:
        bad.append("a flood row with 28 files lost, named 8 and 20 more, judged wrong")
    if {b: k for b, k, _f in judge("uflood-ext2-1", part.replace("and 20 more", "and 32 more"))}["LINE"] != "bad":
        bad.append("a flood line counting files the readback found whole passed")
    if {b: k for b, k, _f in judge("uflood-ext2-1", part.replace("were lost: 12 13", "were lost: 51 13"))}["LINE"] != "bad":
        bad.append("a flood line naming a file read back whole passed")
    # umeta: 12 empty files, every one missing after the replug; only metadata lost (9 blocks: the 2 inode-table
    # blocks, the directory's block, bitmaps, descriptors, superblock)
    me = ui.replace("PULL ino 12\nPULL ino 13\n", "".join(f"PULL ino {12 + i}\n" for i in range(12))).replace(
        "PULL wrote files=2 bytes=1048576", "PULL wrote files=12 bytes=0").replace(
        "256 blocks given up", "9 blocks given up").replace(
        "256 blocks (254 file data, 2 metadata", "9 blocks (0 file data, 9 metadata").replace(
        "were lost: 12 13", "were lost: 12 13 14 15 16 17 18 2 and 5 more").replace(
        "PULL replug file name=u00 ino=12 whole=0\nPULL replug file name=u01 ino=13 whole=0\n",
        "".join(f"PULL replug file name=u{i:02d} ino={12 + i} whole=0 missing\n" for i in range(12)))
    vm = {b: k for b, k, _f in judge("umeta-ext2-1", me)}
    if [b for b, k in vm.items() if k != "ok"] or "UMOUNT" not in vm or "LINE" not in vm:
        bad.append(f"a right umeta row judged {vm}")
    if {b: k for b, k, _f in judge("umeta-ext2-1", me.replace("were lost: 12 13 14 15 16 17 18 2 and 5 more",
                                                               "were lost: none"))}["LINE"] != "bad":
        bad.append("a umeta line naming no inode passed")
    if {b: k for b, k, _f in judge("umeta-ext2-1", me.replace("and 5 more", "and 3 more"))}["LINE"] != "bad":
        bad.append("a umeta line counting 11 of 12 lost files passed")
    big = me  # the same row with 16-digit inode numbers: right in every way but the line's length (315 bytes)
    for i in range(12):
        big = big.replace(f"PULL ino {12 + i}\n", f"PULL ino {10 ** 15 + i}\n").replace(
            f"name=u{i:02d} ino={12 + i} ", f"name=u{i:02d} ino={10 ** 15 + i} ")
    big = big.replace("were lost: 12 13 14 15 16 17 18 2 and 5 more",
                      "were lost: " + " ".join(str(10 ** 15 + i) for i in range(8)) + " and 5 more")
    lm = {b: k for b, k, f in judge("umeta-ext2-1", big)}
    if lm["LINE"] != "bad" or [b for b, k in lm.items() if k != "ok" and b != "LINE"]:
        bad.append(f"a umeta line over 300 bytes judged {lm}")
    if "umeta-ext2-1" not in U_ROWS or parse_row("umeta-ext2-1") != ("root", "umeta", "ext2", "1"):
        bad.append("the umeta row's name")
    # uover: u00 and u01 (12, 13) synced whole, u02 and u03 (14, 15) missing. Today's kernel names all four and the
    # directory (the tracked defect): red on LINE alone. The fixed kernel names 14, 15 and 2: green.
    ov = ui.replace("PULL ino 12\nPULL ino 13\n", "".join(f"PULL ino {12 + i}\n" for i in range(4))).replace(
        "PULL replug file name=u00 ino=12 whole=0\nPULL replug file name=u01 ino=13 whole=0\n",
        "PULL replug file name=u00 ino=12 whole=1\nPULL replug file name=u01 ino=13 whole=1\n"
        "PULL replug file name=u02 ino=14 whole=0 missing\nPULL replug file name=u03 ino=15 whole=0 missing\n")
    fixed = ov.replace("were lost: 12 13", "were lost: 14 15 2")
    today = ov.replace("were lost: 12 13", "were lost: 12 13 14 15 2")
    vf = {b: k for b, k, _f in judge("uover-ext2-1", fixed)}
    vt = {b: k for b, k, _f in judge("uover-ext2-1", today)}
    if [b for b, k in vf.items() if k != "ok"] or "UMOUNT" not in vf:
        bad.append(f"uover as the fixed kernel names it judged {vf}")
    if [b for b, k in vt.items() if k != "ok"] != ["LINE"]:
        bad.append(f"uover as today's kernel names it (the tracked defect) not red on LINE alone: {vt}")
    if "uover-ext2-1" not in U_ROWS or set(TRACKED_DEFECTS) != {"uover-ext2-1"} or \
            parse_row("uover-ext2-1") != ("root", "uover", "ext2", "1"):
        bad.append("the uover row's name, or the tracked defects")
    for row, (issue, want, why) in TRACKED_DEFECTS.items():
        bounds = {b for b, _k, _f in judge(row, today if row == "uover-ext2-1" else "")}
        if not (issue and why and want and want <= bounds):
            bad.append(f"the tracked defect {row}: an issue, a reason and bounds it can fail")
    dl = [defect_line("uover-ext2-1", judge("uover-ext2-1", t)) for t in (today, fixed, today.replace(
        "PULL op umount rc=0 errno=0", "PULL op umount rc=-1 errno=5"))]
    if not (dl[0].endswith("; red as predicted") and "green" in dl[1] and
            "red, but bad=LINE+UMOUNT, predicted LINE" in dl[2] and defect_line("uidle-ext2-1", vt) is None):
        bad.append(f"the DEFECT line: {dl}")
    few = ui.replace("name=u01 ino=13 whole=0", "name=u01 ino=13 whole=1").replace("were lost: 12 13", "were lost: 12")
    if [b for b, k in {b: k for b, k, _f in judge("uidle-ext2-1", few)}.items() if k != "ok"]:
        bad.append("an idle row with one file lost and named judged wrong")
    if {b: k for b, k, _f in judge("uidle-ext2-1", ui.replace("name=u01 ino=13 whole=0", "name=u01 ino=13 whole=1"))}["LINE"] != "bad":
        bad.append("an idle line naming a file read back whole passed")
    gone = ui.replace("name=u01 ino=13 whole=0", "name=u01 ino=13 whole=0 missing").replace("were lost: 12 13", "were lost: 12 13 2")
    if {b: k for b, k, _f in judge("uidle-ext2-1", gone)}["LINE"] != "ok":
        bad.append("an idle line naming the directory beside a missing file judged wrong")
    if {b: k for b, k, _f in judge("uidle-ext2-1", ui.replace("PULL replug file name=u01 ino=13 whole=0\n", ""))}["LINE"] != "bad":
        bad.append("a readback of fewer files than written passed")
    if [b for b, k in {b: k for b, k, _f in judge("uflood-ext2-1", fl)}.items() if k != "ok"]:
        bad.append("a right flood row judged wrong")
    if {b: k for b, k, _f in judge("uflood-ext2-1", fl.replace(" and 32 more", " 20 21 22 23 and 28 more"))}["LINE"] != "bad":
        bad.append("an unbounded inode list passed")
    gv = (good.replace("PULL op fsync rc=-1 errno=5 ms=120\n", "PULL wrote 6291456 ms=5200\n")
          .replace("other1 bytes=1048576", "other1 bytes=65536").replace("other2 bytes=2097152", "other2 bytes=65536")
          .replace("PULL replug\n", "PULL held ms=30000\nPULL replug\n")
          + "block: sda1: 412 blocks given up, their writes lost (the disk refuses writes); 412 since boot\n"
          + "HOST giveup ms=640\nHOST watched ms=30900\n")
    vg = {b: k for b, k, _f in judge("giveup-ext2-1", gv)}
    if [b for b, k in vg.items() if k != "ok"] or "GIVEUP-TIME" not in vg or "ERROR" not in vg:
        bad.append(f"a right 4b row judged {vg}")
    for planted, bound in ((gv.replace("HOST giveup ms=640", "HOST giveup ms=12400"), "GIVEUP-TIME"),
                           (gv.replace("HOST giveup ms=640\n", "HOST giveup ms=640\nHOST giveup ms=14100\n"), "GIVEUP-TIME"),
                           (gv.replace("HOST giveup ms=640\n", ""), "GIVEUP-TIME"),
                           (gv.replace("watched ms=30900", "watched ms=9000"), "GIVEUP-TIME"),
                           (gv.replace("right=1 ms=50", "right=1 ms=2500"), "OTHER"),
                           (gv.replace("other2 bytes=65536", "other2 bytes=2097152"), "OTHER"),
                           (gv.replace("maxgap_ms=150", "maxgap_ms=2600"), "STALL")):
        if {b: k for b, k, _f in judge("giveup-ext2-1", planted)}[bound] not in ("bad", "over"):
            bad.append(f"a planted {bound} miss in a 4b row passed")
    if "GIVEUP-TIME" in {b for b, _k, _f in judge("fill-ext2-1", good)} or \
            {b: k for b, k, _f in judge("fill-ext2-1", good.replace("right=1 ms=50", "right=1 ms=2500"))}["OTHER"] != "ok":
        bad.append("4b's bounds reached a fill row")
    if not re.search(GIVE_LINE, "block: sda: 3 buffers given up, their writes lost; 9 clean ones left to the cache", re.M) \
            or not re.search(GIVE_LINE, "block: sda1: 500 blocks given up, their writes lost (the disk refuses writes); "
                                        "500 since boot", re.M) \
            or re.search(GIVE_LINE, "block: sda1: given up since boot: 412 blocks, their writes lost", re.M) \
            or re.search(GIVE_LINE, "block: sdb1: 4 blocks given up, their writes lost", re.M) \
            or re.search(GIVE_LINE, "block: sda12: 4 blocks given up, their writes lost", re.M) \
            or re.search(GIVE_LINE, "block: vda: 4 blocks given up, their writes lost", re.M):
        bad.append("the give-up line's pattern")
    # PREMATURE (K1): a removal line read before the pull, or any in a row that pulls nothing
    if {b: k for b, k, _f in judge("fsync-ext3-1", good + "HOST premature xhci: storage usb1-9.1: removed during a "
                                   "transfer\n")}.get("END") != "bad":
        bad.append("a removal before the pull passed")
    if {b: k for b, k, _f in judge("hubcalm-calm-ext3-4", calm + "xhci: storage usb1-9.1: removed during a transfer\n")}.get("END") != "bad":
        bad.append("a disk taken as gone with no pull passed")
    if {b: k for b, k, _f in judge("hubcalm-calm-ext3-4", calm)}.get("END") is not None or \
            {b: k for b, k, _f in judge("fsync-ext3-1", good + "xhci: storage usb1-1: removed during a transfer\n")}.get("END") is not None:
        bad.append("a right calm row, or a removal after the pull, judged premature")
    for line in ("xhci: storage usb1-9.1: removed during a transfer", "xhci: storage usb1-1 removed; its disk refuses I/O",
                 "usb-storage: usb1-1: removed; the disk is down", CAUSE_LINE,
                 "xhci: storage usb1-9.1: removed during a transfer (hub usb1-9 port 1: not connected, status 0x00030100)"):
        if not re.search(REMOVAL, line, re.M):
            bad.append(f"the removal pattern misses {line!r}")
    # PULLED (revision 12): the first removal names a disconnect; SEEN: within 1000 ms of device_del
    hubline = "xhci: storage usb1-9.1: removed during a transfer (hub usb1-9 port 1: not connected, status 0x00030100)\n"
    hp = good.replace(CAUSE_LINE + "\n", hubline)
    if {b: k for b, k, _f in judge("hubpull-read-ext3-1", hp)}.get("PULLED") != "ok":
        bad.append("a hub port's disconnect judged wrong")
    # the owner rows: OWNED needs a witness line; calm judged as hubcalm, fsync with HUBEND as hubpull
    if parse_row("hubowner-calm-ext3-4") != ("hubowner", "calm", "ext3", "4") or set(HUBOWNER_ROWS) & set(
            ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS + G_ROWS + HUBCALM_ROWS + OBS_ROWS + HUBPROBE_ROWS + GAP_ROWS):
        bad.append("the owner rows' names")
    ow = "ownw: ask met pax_usbd's request on ep0\n"
    vo = {b: k for b, k, _f in judge("hubowner-fsync-ext3-4", hp + ow)}
    if vo.get("OWNED") != "ok" or vo.get("PULLED") != "ok" or "HUBEND" not in vo:
        bad.append(f"a right owner row judged {vo}")
    if {b: k for b, k, _f in judge("hubowner-fsync-ext3-4", hp)}.get("OWNED") != "bad":
        bad.append("an owner row that met no outstanding request passed OWNED")
    # ANSWERS: another request's answer read as pax_usbd's own, in each form the witness can show
    def answers(row, text):
        return {b: k for b, k, _f in judge(row, text)}.get("ANSWERS")
    if vo.get("ANSWERS") != "ok":
        bad.append("ANSWERS judged a right owner row")
    for line, what in (("ownw: port 3 answered status 0x00000103\n", "a port other than 1 answering connected"),
                       ("ownw: port 3 answered status 0x00010100\n",
                        "a port other than 1 answering C_PORT_CONNECTION")):
        if answers("hubowner-fsync-ext3-4", hp + ow + line) != "bad":
            bad.append(f"ANSWERS missed {what}")
    if answers("hubowner-fsync-ext3-4", hp + ow + "ownw: port 3 answered status 0x00000100\n") != "ok":
        bad.append("ANSWERS judged an empty port's own answer")
    early = hp.replace("PULL now\n", "ownw: port 1 answered status 0x00000100\nPULL now\n") + ow
    late = hp.replace("PULL op fsync", "ownw: port 1 answered status 0x00010100\nPULL op fsync") + ow
    if answers("hubowner-fsync-ext3-4", early) != "bad" or answers("hubowner-fsync-ext3-4", late) != "ok":
        bad.append("ANSWERS judged port 1's not connected wrong before or after the pull")
    oc = calm + ow
    if answers("hubowner-calm-ext3-4", oc) != "ok" or \
            answers("hubowner-calm-ext3-4", oc + "ownw: port 1 answered status 0x00000100\n") != "bad":
        bad.append("ANSWERS judged port 1's not connected in the calm owner row wrong")
    # the stuck row: STUCK, the witness's trip before the first removal; DEAFTIME, that removal the hub's silence
    # within 6 s; SEEN not judged
    if parse_row("hubstuck-fsync-ext3-4") != ("hubstuck", "fsync", "ext3", "4") or set(HUBSTUCK_ROWS) & set(
            ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS + G_ROWS + HUBCALM_ROWS + OBS_ROWS + HUBPROBE_ROWS + GAP_ROWS +
            HUBOWNER_ROWS):
        bad.append("the stuck row's name")
    stl = "ownw: hub stuck: its control pipe answers nothing from its report naming port 1\n"
    deafline = "xhci: storage usb1-9.1: removed during a transfer (hub usb1-9 did not answer twice)\n"
    sk = hp.replace(hubline, stl + deafline).replace("HOST seen ms=40", "HOST seen ms=4400")
    vs = {b: k for b, k, _f in judge("hubstuck-fsync-ext3-4", sk)}
    if [b for b, k in vs.items() if k != "ok"] or "SEEN" in vs or \
            not {"STUCK", "DEAFTIME", "HUBEND", "PULLED"} <= set(vs):
        bad.append(f"a right stuck row judged {vs}")
    if {b: k for b, k, _f in judge("hubstuck-fsync-ext3-4", sk.replace("maxgap_ms=150", "maxgap_ms=4500"))}.get(
            "STALL") != "ok" or {b: k for b, k, _f in judge("hubstuck-fsync-ext3-4", sk.replace(
            "maxgap_ms=150", "maxgap_ms=6100"))}.get("STALL") != "over":
        bad.append("the stuck row's STALL is not 6000 ms")
    for planted, bound, what in (
            (sk.replace("HOST seen ms=4400", "HOST seen ms=32100"), "DEAFTIME", "a removal at the stage deadline"),
            (sk.replace(deafline, hubline), "DEAFTIME", "a removal by the port's answer"),
            (sk.replace(stl, ""), "STUCK", "no trip"),
            (sk.replace(stl + deafline, deafline + stl), "STUCK", "a trip after the removal")):
        if {b: k for b, k, _f in judge("hubstuck-fsync-ext3-4", planted)}.get(bound) != "bad":
            bad.append(f"{bound} passed {what}")
    # a serial whose last line, halt, has no newline yet: the host's lines must not join it
    if not facts(joined(good.replace("halt\nHOST seen ms=40\n", "halt"), "HOST seen ms=40\n"))["halt"] or \
            joined(good, "") != good:
        bad.append("halt with no newline, ended before the host's lines, not read")
    # RECOVER in the main judge: a reset for a gone device's transfer is red whatever the heartbeat says
    rg = good.replace("PULL now\n", "PULL now\nusb-storage: usb1-1: data stage failed, completion code 256; reset "
                                     "recovery failed, the disk is down\n")
    if {b: k for b, k, _f in judge("read-ext3-4", rg)}.get("RECOVER") != "bad" or \
            {b: k for b, k, _f in judge("read-ext3-4", good)}.get("RECOVER") != "ok" or \
            "RECOVER" in {b for b, _k, _f in judge("calm-ext2-1", good)}:
        bad.append("RECOVER in the main judge")
    # --hosted: the timed bounds reported, never judged; ENDED for a row that pulls; UMOUNT by its answer
    slow = hp.replace("maxgap_ms=150", "maxgap_ms=9000").replace("HOST seen ms=40", "HOST seen ms=4000")
    vh = {b: k for b, k, _f in hosted("hubpull-fsync-ext3-4", slow, judge("hubpull-fsync-ext3-4", slow))}
    if vh.get("STALL") != "reported" or vh.get("SEEN") != "reported" or "ENDED" in vh or \
            [b for b, k in vh.items() if k not in ("ok", "reported")]:
        bad.append(f"a slow but right hub row judged under --hosted {vh}")
    timed_out = slow.replace("PULL now\n", "PULL now\nxhci: storage usb1-9.1: bulk transfer timeout, DCI 3\n")
    if {b: k for b, k, _f in hosted("hubpull-fsync-ext3-4", timed_out,
                                    judge("hubpull-fsync-ext3-4", timed_out))}.get("HUBEND") != "bad":
        bad.append("--hosted passed a hub row whose transfer reached its stage timeout")
    root = good.replace("HOST seen ms=40", "HOST seen ms=3000")
    vr = {b: k for b, k, _f in hosted("fsync-ext2-4", root, judge("fsync-ext2-4", root))}
    vrt = {b: k for b, k, _f in hosted("fsync-ext2-4", root.replace("PULL now\n", "PULL now\nxhci: storage usb1-1: bulk transfer timeout\n"),
                                       judge("fsync-ext2-4", root))}
    if vr.get("ENDED") != "ok" or vr.get("SEEN") != "reported" or vrt.get("ENDED") != "bad":
        bad.append(f"--hosted's ENDED on a root row: {vr} {vrt}")
    slowu = ui.replace("PULL op umount rc=0 errno=0 ms=30", "PULL op umount rc=0 errno=0 ms=3000")
    if {b: k for b, k, _f in hosted("uidle-ext2-1", slowu, judge("uidle-ext2-1", slowu))}.get("UMOUNT") != "ok" or \
            {b: k for b, k, _f in hosted("uidle-ext2-1", slowu.replace("umount rc=0 errno=0", "umount rc=-1 errno=5"),
                                         judge("uidle-ext2-1", slowu))}.get("UMOUNT") != "bad":
        bad.append("--hosted's UMOUNT is not its answer alone")
    for planted, row, bound, what in (
            (good.replace("PULL heartbeat maxgap_ms=150 before_ms=20\n", ""), "fsync-ext2-4", "STALL", "no heartbeat"),
            (re.sub(r"^PULL other1 .*\n", "", good, flags=re.M), "fsync-ext2-4", "OTHERWAIT", "no other answer"),
            (good.replace("PULL now\n", "PULL now\nusb_storage: usb1-1: data stage failed, completion code 256; "
                                         "reset recovery failed, the disk is down\n"), "fsync-ext2-4", "RECOVER",
             "a gone device reset")):
        vp = {b: k for b, k, _f in hosted(row, planted, judge(row, planted))}
        if vp.get(bound) != "bad":
            bad.append(f"--hosted passed {what}: {bound} {vp.get(bound)}")
    if {b: k for b, k, _f in hosted("fsync-ext2-4", good, judge("fsync-ext2-4", good))}.get("RECOVER") != "ok":
        bad.append("--hosted's RECOVER on a right row")
    # HANG: a slow but right row passes; a wait for the deadline fails, seen by the gap or by the removal's sight alone,
    # and a long wait with no stage-timeout line fails too
    for text, row, want, what in (
            (slow, "hubpull-fsync-ext3-4", "ok", "a slow but right hub row"),
            (good.replace("maxgap_ms=150", "maxgap_ms=30030"), "fsync-ext2-4", "bad", "a 30 s gap"),
            (good.replace("HOST seen ms=40", "HOST seen ms=32000"), "fsync-ext2-1", "bad", "a removal seen at 32 s"),
            (good.replace("maxgap_ms=150", "maxgap_ms=20000"), "fsync-ext2-4", "bad", "a 20 s gap, no timeout line"),
            (good.replace("maxgap_ms=150", "maxgap_ms=15000").replace("HOST seen ms=40", "HOST seen ms=15000"),
             "fsync-ext2-4", "ok", "15 s exactly")):
        got = {b: k for b, k, _f in hosted(row, text, judge(row, text))}.get("HANG")
        if got != want:
            bad.append(f"--hosted's HANG on {what}: {got}, {want} wanted")
    four = good.replace("PULL now\n", "PULL now\nusb_storage: usb1-1: data stage failed, completion code 4; "
                                           "reset recovery done\n")
    if {b: k for b, k, _f in hosted("fsync-ext2-4", four, judge("fsync-ext2-4", four))}.get("RECOVER") != "ok":
        bad.append("--hosted's RECOVER judged a reset for a code other than 256")
    # the gap row: WAITMODE needs off-klock to grow; under-klock may grow too (reported)
    if parse_row("hubpull-gap-ext3-1") != ("hubpull", "gap", "ext3", "1") or \
            set(GAP_ROWS) & set(ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS + G_ROWS + HUBCALM_ROWS + OBS_ROWS + HUBPROBE_ROWS):
        bad.append("the gap row's name")
    gp = hp.replace("PULL op fsync rc=-1 errno=5 ms=120\n", "PULL op read bytes=3145728 errno=5 ms=3000\n").replace(
        "PULL now\n", "PULL io before under=40 off=7\nPULL now\n")
    gp = re.sub(r"^(PULL op read .*)$", r"\1\nPULL io after under=40 off=9", gp, count=1, flags=re.M)
    vg = {b: k for b, k, _f in judge("hubpull-gap-ext3-1", gp)}
    if gp.count("PULL io ") != 2 or vg.get("WAITMODE") != "ok" or vg.get("PULLED") != "ok":
        bad.append(f"a right gap row judged {vg}")
    if {b: k for b, k, _f in judge("hubpull-gap-ext3-1", gp.replace("after under=40", "after under=44"))}.get(
            "WAITMODE") != "ok":
        bad.append("WAITMODE judged a few under-lock waits beside the off-lock ones")
    for planted, what in ((gp.replace("after under=40 off=9", "after under=44 off=7"), "four under the lock, none off"),
                          (gp.replace("after under=40 off=9", "after under=40 off=7"), "no wait off the lock"),
                          (gp.replace("PULL io after under=40 off=9\n", ""), "no count after the read"),
                          (gp.replace("before under=40 off=7", "before under=-1 off=-1"), "no io line in /proc")):
        if {b: k for b, k, _f in judge("hubpull-gap-ext3-1", planted)}.get("WAITMODE") != "bad":
            bad.append(f"WAITMODE passed {what}")
    for planted, row, what in (
            (good.replace(CAUSE_LINE, "xhci: storage usb1-1: removed during a transfer"), "fsync-ext3-1",
             "a first removal naming no cause (K3's lines)"),
            (hp.replace("status 0x00030100", "status 0x00020103"), "hubpull-read-ext3-1",
             "a hub port still connected (K1's false gone, 0x00020103)"),
            (hp.replace("(hub usb1-9 port 1: not connected, status 0x00030100)", "(hub usb1-9 port 1: reported)"),
             "hubpull-read-ext3-1", "a report as the cause"),
            (good.replace("PORTSC 0x00020000", "PORTSC 0x00020201"), "fsync-ext3-1", "a root port still connected"),
            (hp.replace("(hub usb1-9 port 1: not connected, status 0x00030100)", "(hub usb1-9 did not answer twice)"),
             "hubpull-read-ext3-1", "a hub not answering, in a row that pulled the disk only"),
            (good.replace("PULL gone ms=40\n" + CAUSE_LINE + "\n", "PULL gone ms=40\nusb-storage: usb1-1: removed; the disk is down\n"
                          + CAUSE_LINE + "\n"), "fsync-ext3-1", "a first removal without its cause, the named one after"),
            (good + "HOST premature " + CAUSE_LINE + "\n", "fsync-ext3-1", "a removal before the pull")):
        if {b: k for b, k, _f in judge(row, planted)}.get("PULLED") != "bad":
            bad.append(f"PULLED: {what} passed")
    hg = hp.replace("(hub usb1-9 port 1: not connected, status 0x00030100)", "(hub usb1-9 did not answer twice)")
    if {b: k for b, k, _f in judge("hubgone-fsync-ext3-1", hg)}.get("PULLED") != "ok":
        bad.append("a hubgone row's unanswering hub judged wrong")
    for planted, want, what in ((good.replace("HOST seen ms=40", "HOST seen ms=1000"), "ok", "a removal at 1000 ms"),
                                (good.replace("HOST seen ms=40", "HOST seen ms=1001"), "bad", "a removal at 1001 ms"),
                                (good.replace("HOST seen ms=40", "HOST seen none"), "bad", "no removal after the pull"),
                                (good.replace("HOST seen ms=40\n", ""), "bad", "no host watch"),
                                (good + "HOST premature " + CAUSE_LINE + "\n", "bad", "a removal before the pull")):
        if {b: k for b, k, _f in judge("hubpull-fsync-ext3-1", planted)}.get("SEEN") != want:
            bad.append(f"SEEN: {what} judged wrong")
    if {"PULLED", "SEEN"} & {b for b, _k, _f in judge("hubcalm-calm-ext3-1", calm)}:
        bad.append("a row that pulls nothing judged on PULLED or SEEN")
    # the hubprobe rows: PULLED and END judged, PROBESEEN reported
    pr = ("PULL start probe ext3\nxhci: storage usb1-9.1 speed 1 interface 0 bulk in 81/64 out 02/64 burst 0/0 Bulk-Only\n"
          "xhci: storage usb1-9.1: bulk transfer timeout, DCI 3\nusb-storage: usb1-9.1: refused: the transport failed at "
          "TEST UNIT READY\n" + hubline.replace("removed during a transfer", "removed; its disk refuses I/O")
          .replace("usb1-9.1: removed;", "usb1-9.1 removed;") + "PULL probe\nPULL heartbeat maxgap_ms=150 before_ms=20\n"
          "PULL DONE\nhalt\nHOST seen ms=5240\n")
    vp = {b: k for b, k, _f in judge("hubprobe-probe-ext3-1", pr)}
    if vp != {"PULLED": "ok"}:
        bad.append(f"a right hubprobe row judged {vp}")
    rp = reported("hubprobe-probe-ext3-1", pr)
    if len(rp) != 1 or not rp[0].startswith("PROBESEEN hubprobe-probe-ext3-1 ms=5240 probe_up=no refused=the transport") \
            or reported("fsync-ext3-1", good):
        bad.append(f"the PROBESEEN line {rp}")
    if {b: k for b, k, _f in judge("hubprobe-probe-ext3-1", pr.replace("PULL DONE\n", ""))}.get("END") != "bad":
        bad.append("a hubprobe row with no DONE passed")
    if parse_row("hubprobe-probe-ext3-4") != ("hubprobe", "probe", "ext3", "4") or len(HUBPROBE_ROWS) != 2 or \
            set(HUBPROBE_ROWS) & set(ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS + G_ROWS + HUBCALM_ROWS + OBS_ROWS):
        bad.append("the hubprobe rows")
    # the journal's order (obs926): JABORT, the chmod's EIO, the setup's alignment; OBSERVE printed, never judged
    ab = "journal: sda1: aborted after an I/O or resource failure; writes refused\n"
    tx = "block: sda1: 1 buffers given up, 1 of them a transaction's, their writes lost (the disk is gone); 3 clean ones left to the cache\n"
    obs = good.replace("PULL now\nPULL op fsync rc=-1 errno=5 ms=120\n",
                       "PULL aligned commits=3..4 ms=2100\nPULL idle\nPULL op chmod rc=-1 errno=5 ms=180\n" + ab + tx +
                       "PULL observe stat name=/mnt/origin rc=-1 errno=2\n"
                       "PULL observe read path=/mnt/big8 at=6291456 open_errno=0 bytes=0 errno=0\n")
    vo = {b: k for b, k, _f in judge("obs926-ext3-1", obs)}
    if [b for b, k in vo.items() if k != "ok"] or "JABORT" not in vo or "ERROR" not in vo or len(observed(obs)) != 2:
        bad.append(f"a right obs926 row judged {vo}")
    for planted, bound, what in ((obs.replace(ab + tx, tx + ab), "JABORT", "the abort after the give-up"),
                                 (obs.replace(ab + tx, ab + tx + ab), "JABORT", "two abort lines"),
                                 (obs.replace(tx, ""), "JABORT", "no transaction's give-up"),
                                 (obs.replace(ab, ""), "JABORT", "no abort line"),
                                 (obs.replace(", 1 of them a transaction's", ""), "JABORT", "a give-up naming no transaction"),
                                 (obs.replace("1 of them a transaction's", "0 of them a transaction's"), "JABORT",
                                  "a give-up naming 0 of a transaction's"),
                                 (obs.replace("chmod rc=-1 errno=5", "chmod rc=-1 errno=30"), "ERROR", "a chmod's EROFS"),
                                 (obs.replace("PULL aligned commits=3..4 ms=2100\n", ""), "END", "no alignment"),
                                 (obs.replace("commits=3..4", "commits=-1..-1"), "END", "no commit count"),
                                 (obs.replace("commits=3..4", "commits=4..4"), "END", "a count that never moved")):
        if {b: k for b, k, _f in judge("obs926-ext3-4", planted)}.get(bound) != "bad":
            bad.append(f"obs926: {what} passed")
    if "JABORT" in {b for b, _k, _f in judge("fsync-ext3-4", good + ab)}:
        bad.append("a fsync row judged on JABORT")
    if parse_row("obs926-ext3-4") != ("root", "obs926", "ext3", "4") or len(OBS_ROWS) != 2 or \
            set(OBS_ROWS) & set(ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS + G_ROWS + HUBCALM_ROWS):
        bad.append("the obs926 rows")
    if parse_row("hubcalm-calm-ext3-4") != ("hubcalm", "calm", "ext3", "4") or len(HUBCALM_ROWS) != 2 or \
            set(HUBCALM_ROWS) & set(ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS + G_ROWS):
        bad.append("the hubcalm rows")
    if G_ROWS != ["giveup-ext2-1", "giveup-ext2-4"] or set(G_ROWS) & set(ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS):
        bad.append("the 4b rows")
    if len(U_ROWS) != 14 or set(U_ROWS) & set(ROWS + HUB_ROWS + EXTRA_ROWS):
        bad.append("the umount rows")
    if len(EXTRA_ROWS) != 6 or set(EXTRA_ROWS) & set(ROWS + HUB_ROWS):
        bad.append("the exec and cwd rows")
    if len(HUB_ROWS) != 6 or set(HUB_ROWS) & set(ROWS):
        bad.append("the hub rows")
    if len(ROWS) != 24 or len(set(ROWS)) != 24:
        bad.append("the rows")
    return bad


def main(argv):
    if argv[1:2] == ["--images"] and len(argv) == 3:
        bad = check_images(Path(argv[2]))
        for b in bad:
            print("pull images: FAIL " + b)
        print(f"pull images: {'FAIL' if bad else 'ok'}")
        return 1 if bad else 0
    if argv[1:2] == ["--beat"] and len(argv) == 3:
        # the probe's heartbeat on the host: stopped 2.5 s past its mark, it must count that gap after the mark
        r = subprocess.run([argv[2], "beat", "ext2"], capture_output=True, text=True, timeout=30)
        m = re.search(r"^PULL heartbeat maxgap_ms=(-?\d+) before_ms=(-?\d+)$", r.stdout, re.M)
        ok = r.returncode == 0 and m is not None and 2400 <= int(m[1]) <= 4000 and 0 <= int(m[2]) < 500
        print(f"pull beat: {'ok' if ok else 'FAIL'} {m[0] if m else r.stdout[-200:]!r}")
        return 0 if ok else 1
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("pull selftest: FAIL " + b)
        print(f"pull selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    p = argparse.ArgumentParser()
    p.add_argument("kernel", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--rows")
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--accel", default="auto", choices=("auto", "kvm", "tcg"))
    p.add_argument("--pull-delay", type=int, default=300, help="ms from PULL now (or idle) to device_del")
    p.add_argument("--hosted", action="store_true", help="judge only the bounds a slow guest cannot move (HOSTED_REPORTED)")
    args = p.parse_args(argv[1:])
    if not args.kernel.is_file():
        print(f"pull: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    rows = args.rows.split(",") if args.rows else ROWS
    if [r for r in rows if r not in ROWS + HUB_ROWS + EXTRA_ROWS + U_ROWS + G_ROWS + HUBCALM_ROWS + OBS_ROWS + HUBPROBE_ROWS +
                                    GAP_ROWS + HUBOWNER_ROWS + HUBSTUCK_ROWS]:
        print("pull: unknown rows", file=sys.stderr)
        return 2
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    run(["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "pull.c", "-o", args.work / "pull"])
    usb = runpy.run_path(str(HERE / "arrival.py"))
    failed = 0
    for row in rows:
        seen, said = [], []
        try:
            text, problem = boot(args, row, usb)
            verdicts = judge(row, text, problem)
            if args.hosted:
                verdicts = hosted(row, text, verdicts)
            seen = observed(text)
            said = reported(row, text)
        except Exception as exc:
            verdicts = [("END", "bad", "infrastructure: " + repr(exc)[:300])]
        for bound, verdict, fact in verdicts:
            print(f"REPORT {bound} {row} {fact}" if verdict == "reported" else f"{bound} {row} {verdict} {fact}", flush=True)
        for o in seen:
            print(f"OBSERVE {row} {o}", flush=True)
        for line in said:
            print(line, flush=True)
        ok = all(v in ("ok", "reported") for _b, v, _f in verdicts)
        if row in TRACKED_DEFECTS:
            print(defect_line(row, verdicts), flush=True)
        print(("PASS " if ok else "FAIL ") + row, flush=True)
        failed += not ok
    print(f"pull: {len(rows)} rows, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
