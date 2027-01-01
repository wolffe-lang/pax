#!/usr/bin/env python3
"""QEMU failure rows; filesystem oracles use unmounted image files.

By default tools/e2fs supplies the pinned oracle container. A runner already
inside a pinned toolchain image may set PAX_E2FS_NATIVE=1; its recorder must
identify that image. The oracle version is saved alongside the image facts.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import time


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        root = Path(__file__).resolve().parents[2]
        argv = [str(root / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def sha(path, limit=None):
    h = hashlib.sha256()
    with path.open("rb") as f:
        left = path.stat().st_size if limit is None else limit
        while left:
            b = f.read(min(left, 1024 * 1024))
            if not b:
                raise RuntimeError("short hash input")
            h.update(b)
            left -= len(b)
    return h.hexdigest()


def at(path, off, count):
    with path.open("rb") as f:
        f.seek(off)
        b = f.read(count)
    if len(b) != count:
        raise RuntimeError("short image read")
    return b


def put(path, off, data):
    with path.open("r+b") as f:
        f.seek(off)
        f.write(data)


def geometry(path):
    sb = at(path, 1024, 1024)
    bs = 1024 << struct.unpack_from("<I", sb, 24)[0]
    if bs != 4096:
        raise RuntimeError("fixture block size")
    bb, _, table = struct.unpack_from("<III", at(path, bs, 32))
    isize = struct.unpack_from("<H", sb, 88)[0]
    ino = at(path, table * bs + 7 * isize, isize)
    journal = struct.unpack_from("<I", ino, 40)[0]
    return bb, journal


def file_blocks(path, name):
    """The direct block numbers of a root-directory file in the 4 KiB fixture."""
    sb = at(path, 1024, 1024)
    per_group = struct.unpack_from("<I", sb, 40)[0]
    isize = struct.unpack_from("<H", sb, 88)[0]

    def inode(number):
        group, index = divmod(number - 1, per_group)
        table = struct.unpack_from("<I", at(path, 4096 + group * 32, 32), 8)[0]
        return at(path, table * 4096 + index * isize, isize)

    directory = at(path, struct.unpack_from("<I", inode(2), 40)[0] * 4096, 4096)
    offset = 0
    while offset < 4096:
        number, length, size = struct.unpack_from("<IHB", directory, offset)
        if length == 0:
            break
        if number and directory[offset + 8:offset + 8 + size] == name:
            return [b for b in struct.unpack_from("<12I", inode(number), 40) if b]
        offset += length
    raise RuntimeError("fixture file not found: " + name.decode())


def journal_block(path, j):
    """The volume block of journal block `j` in the 4 KiB fixture (inode 8's map:
    direct, single and double indirect)."""
    sb = at(path, 1024, 1024)
    per_group = struct.unpack_from("<I", sb, 40)[0]
    isize = struct.unpack_from("<H", sb, 88)[0]
    group, index = divmod(8 - 1, per_group)
    table = struct.unpack_from("<I", at(path, 4096 + group * 32, 32), 8)[0]
    blocks = struct.unpack_from("<15I", at(path, table * 4096 + index * isize, isize), 40)
    per = 4096 // 4
    if j < 12:
        return blocks[j]
    j -= 12
    if j < per:
        return struct.unpack_from("<I", at(path, blocks[12] * 4096 + j * 4, 4))[0]
    j -= per
    if j < per * per:
        mid = struct.unpack_from("<I", at(path, blocks[13] * 4096 + (j // per) * 4, 4))[0]
        return struct.unpack_from("<I", at(path, mid * 4096 + (j % per) * 4, 4))[0]
    raise RuntimeError("journal block past the double-indirect map")


# The XF rows' volume: an ext4 volume with a journal in the 4 KiB extent profile (wxr.py's options).
EXT4_PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,"
                "^ext_attr,^resize_inode,^dir_index,^orphan_file")
EXT4_UUID = "3c2b1a09-8f7e-4d6c-9b5a-4f3e2d1c0b0a"
EXTENT_MAGIC = 0xF30A
SPLIT_RUNS = (0, 2, 4, 6)  # four extents fill the inode's root; the block at 10 is the fifth and splits it
KEPT_RUNS = (0, 2, 4, 6, 8, 10)  # /leafy (pinned debugfs): six extents, more than the root holds: one leaf


def kept_freed(ino, in_use, later_ino, held):
    """XF-kept-control's freeing terms: /leafy's inode free, or reused by /later (made empty after the unlink, it
    takes the lowest free inode, which is /leafy's own once freed); none of /leafy's blocks or tree nodes in use."""
    why = []
    if in_use and later_ino != ino:
        why.append(f"inode {ino} still in use (/later is inode {later_ino})")
    if held:
        why.append(f"its blocks still in use {held}")
    return why


def split_bytes(runs=SPLIT_RUNS, extra=()):
    """/split's bytes: 'S' at each run's block, holes zero, and each (block, fill) of `extra`."""
    blocks = {b: b"S" * 4096 for b in runs}
    blocks.update({b: fill * 4096 for b, fill in extra})
    return b"".join(blocks.get(b, bytes(4096)) for b in range(max(blocks) + 1))


def extents(path, spec):
    """Pinned debugfs's EXTENTS of an inode: ({logical: physical}, [tree node blocks])."""
    out = run(["debugfs", "-R", "stat " + spec, path])
    if "EXTENTS:" not in out:
        raise RuntimeError("no extent list for " + spec + ":\n" + out[-600:])
    mapping, nodes = {}, []
    for m in re.finditer(r"\((ETB\d+|\d+)(?:-(\d+))?\)(?:\[u\])?:(\d+)(?:-(\d+))?", out.split("EXTENTS:", 1)[1]):
        if m[1].startswith("ETB"):
            nodes.append(int(m[3]))
            continue
        lo, hi, home = int(m[1]), int(m[2] or m[1]), int(m[3])
        for k in range(hi - lo + 1):
            mapping[lo + k] = home + k
    return mapping, nodes


def free_blocks(listing):
    """The free blocks pinned dumpe2fs lists, group by group."""
    free = set()
    for m in re.finditer(r"^\s+Free blocks: (.*)$", listing, re.M):
        for part in m[1].split(","):
            part = part.strip()
            if part:
                lo, _, hi = part.partition("-")
                free.update(range(int(lo), int(hi or lo) + 1))
    return free


def transactions(path, journal):
    """The committed transactions of a fresh log, in log order: [{seq, first, commit, leaf}], `first` the
    log position of its first descriptor, `commit` of its commit block, `leaf` whether a block it logs
    begins with the extent header's magic (an extent tree node: a split's new leaf)."""
    first = struct.unpack_from(">I", at(path, journal[0] * 4096, 32), 0x14)[0]
    done, open_ = [], None
    for j in range(first, len(journal)):
        block = at(path, journal[j] * 4096, 4096)
        magic, kind, seq = struct.unpack_from(">III", block, 0)
        if magic == 0xC03B3998:
            if kind == 1 and (open_ is None or open_["seq"] != seq):
                open_ = {"seq": seq, "first": j, "commit": None, "leaf": False}
            elif kind == 2 and open_ is not None and open_["seq"] == seq:
                open_["commit"] = j
                done.append(open_)
                open_ = None
        elif open_ is not None and struct.unpack_from("<H", block, 0)[0] == EXTENT_MAGIC:
            open_["leaf"] = True
    return done


def covers(event, sector):
    return event[1] <= sector < event[1] + max(event[2], 1)


def wrote(event, *sectors):
    """Whether the device took a write of any of `sectors`: a request may hold many blocks that lie in a row (the journal's
    superblock and its log), so where it begins says nothing."""
    return event[0] == "write" and event[3] == 0 and any(covers(event, s) for s in sectors)


def value(text, name):
    m = re.search(r"^JF " + re.escape(name) + r" rc=(-?\d+) errno=(\d+)$", text, re.M)
    return tuple(map(int, m.groups())) if m else None


def flush_error_rule(target):
    if target < 1:
        raise RuntimeError("a flush fault needs a measured backing-flush ordinal")
    stages = []
    for state in range(1, target):
        stages.append('[set-state]\nevent = "flush_to_disk"\n'
                      f'state = "{state}"\nnew_state = "{state + 1}"\n')
    stages.append('[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\n'
                  f'state = "{target}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
    return "\n".join(stages)


def write_error_rule(target, sector):
    return access_error_rule("write", target, sector)


def access_error_rule(kind, target, sector):
    """Fail the target-th guest request of `kind` (read or write) at `sector`."""
    if target < 1:
        raise RuntimeError("a " + kind + " fault needs a measured " + kind + " ordinal")
    stages = []
    for state in range(1, target):
        stages.append(f'[set-state]\nevent = "{kind}_aio"\n'
                      f'state = "{state}"\nnew_state = "{state + 1}"\n')
    stages.append(f'[inject-error]\nevent = "{kind}_aio"\niotype = "{kind}"\n'
                  f'state = "{target}"\nsector = "{sector}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
    return "\n".join(stages)


class Rows:
    def __init__(self, args):
        self.a = args
        self.root = Path(__file__).resolve().parents[2]
        self.out = args.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.failed = 0
        self.ext4_base, self.ext4_free = None, set()
        self.kept_base = None
        self.probe = self.out / "probe"
        run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror",
             self.root / "tests/mpx6-journal.d/fail-closed.c", "-o", self.probe])
        self.base = self.out / "base.img"
        with self.base.open("wb") as f:
            f.truncate(64 * 1024 * 1024)
        seed = self.out / "seed"
        seed.mkdir()
        (seed / "pressure").write_bytes(b"P" * (16 * 1024 * 1024))
        (seed / "old").write_bytes(b"A" * 4096)
        (seed / "two").write_bytes(b"A" * 8192)
        run(["mke2fs", "-q", "-F", "-t", "ext3", "-b", "4096", "-J", "size=16", "-d", seed, self.base])
        (self.out / "oracle-versions.txt").write_text(run(["dumpe2fs", "-h", self.base]))

    def row(self, name, ok, why):
        print(("PASS " if ok else "FAIL ") + name + " " + why, flush=True)
        if not ok:
            self.failed += 1

    def requests(self, name):
        pending, events = {}, []
        rw = re.compile(r"virtio_blk_handle_(write|read) vdev \S+ req (0x[0-9a-f]+) sector (\d+) nsectors (\d+)")
        complete = re.compile(r"virtio_blk_req_complete vdev \S+ req (0x[0-9a-f]+) status (\d+)")
        for line in (self.out / name / "requests.log").read_text().splitlines():
            m = rw.search(line)
            if m:
                pending[m[2]] = (m[1], int(m[3]), int(m[4]))
                continue
            m = complete.search(line)
            if m:
                # This kernel submits only read, write and flush requests,
                # one at a time. Only flush lacks a read/write handle event.
                kind, sector, count = pending.pop(m[1], ("flush", 0, 0))
                events.append((kind, sector, count, int(m[2])))
        if pending or not any(e[0] == "read" for e in events):
            raise RuntimeError("incomplete virtio request trace: " + name)
        return events

    def fault(self, name, disk, kind, sector, stage, sequence=1, descriptor=None, prior_sequence=None):
        events = self.requests(name)
        errors = [(i, e) for i, e in enumerate(events) if e[3] != 0]
        valid = len(errors) == 1
        detail = f"hits={len(errors)}"
        if valid:
            index, event = errors[0]
            detail += f" request={event[0]} sector={event[1]} status={event[3]}"
            valid = event[0] == kind and event[3] == 1 and (sector is None or covers(event, sector))
            hit = event[1] if sector is None else sector
            _, journal = geometry(disk)
            commit_sectors = {(journal + j) * 8 for j in range(1, 64)
                              if at(disk, (journal + j) * 4096, 12) == struct.pack(">III", 0xC03B3998, 2, sequence)}
            before = events[:index]
            commits = [i for i, e in enumerate(before) if wrote(e, *commit_sectors)]
            descriptor_sector = (journal + (1 if descriptor is None else descriptor)) * 8
            descriptors = [i for i, e in enumerate(before) if wrote(e, descriptor_sector)]
            if prior_sequence is not None:
                prior = {(journal + j) * 8 for j in range(1, 64)
                         if at(disk, (journal + j) * 4096, 12) == struct.pack(">III", 0xC03B3998, 2, prior_sequence)}
                preceding = [i for i, e in enumerate(before) if wrote(e, *prior)]
                durable = bool(preceding) and any(e[0] == "flush" and e[3] == 0 for e in before[preceding[-1] + 1:])
                detail += f" earlier-commit-durable={durable}"
                valid = valid and durable
            if stage in ("pre-mount", "remount-barrier"):
                valid = valid and any(wrote(e, 64 * 1024 * 1024 // 512) for e in before)
                valid = valid and not any(e[0] == "write" and e[1] < 64 * 1024 * 1024 // 512 for e in before)
            elif stage in ("mount-state", "mount-write"):
                valid = valid and not descriptors and not commits
                if stage == "mount-state":
                    valid = valid and any(wrote(e, 0) for e in before)
            elif stage in ("late-superblock", "late-final-barrier"):
                clears = [i for i, e in enumerate(before) if wrote(e, journal * 8)]
                superblocks = [i for i, e in enumerate(before) if wrote(e, 0)]
                closed = bool(clears) and any(e[0] == "flush" and e[3] == 0 for e in before[clears[-1] + 1:])
                valid = valid and closed and not descriptors and bool(superblocks)
                if stage == "late-final-barrier":
                    valid = valid and len(superblocks) >= 2 and clears[-1] < superblocks[-1]
                    valid = valid and bool(before) and wrote(before[-1], 0)
                detail += f" journal-close-barrier={closed}"
            elif stage == "remount-rw-state":
                valid = valid and not any(e[0] == "write" for e in before)
                valid = valid and any(e[0] == "flush" and e[3] == 0 for e in before)
            elif stage == "data-overwrite":
                valid = valid and not descriptors and not commits
            elif stage == "otrunc-bitmap":
                # The mount finished (its mounted-state write), and this is the
                # bitmap's first read since: the truncate's (boot and mount read it earlier).
                valid = valid and not descriptors and not commits
                mounted = [i for i, e in enumerate(before) if wrote(e, 0)]
                valid = valid and bool(mounted) and not any(e[0] == "read" and covers(e, hit)
                                                            for e in before[mounted[0] + 1:])
            elif stage == "precommit":
                valid = valid and bool(descriptors) and not commits
            elif stage in ("checkpoint", "cache-home"):
                valid = valid and bool(commits)
                if commits:
                    last = commits[-1]
                    valid = valid and not any(e[0] == "write" and covers(e, journal * 8) for e in before[last + 1:])
                    if kind == "flush":
                        valid = valid and any(e[0] == "write" and not journal * 8 <= e[1] < (journal + 64) * 8
                                              and e[3] == 0 for e in before[last + 1:])
                if stage == "cache-home":
                    retries = sum(wrote(e, hit) for e in events[index + 1:])
                    detail += f" successful-retries={retries}"
                    valid = valid and retries > 0
            elif stage != "descriptor":
                raise RuntimeError("unknown fault stage")
            if stage in ("late-superblock", "remount-rw-state") and kind == "write":
                # The call's own sync retried the failed superblock write successfully.
                retries = sum(wrote(e, hit) for e in events[index + 1:])
                detail += f" successful-retries={retries}"
                valid = valid and retries > 0
        detail += " stage=" + stage + " verified=" + str(bool(valid))
        (self.out / name / "fault.txt").write_text(detail + "\n")
        print("FAULT " + name + " " + detail, flush=True)
        return bool(valid)

    def boot(self, name, disk, case, cfg=None, extra=None):
        work = self.out / name
        work.mkdir()
        (work / "case").write_text(case)
        archive = work / "initramfs.cpio"
        run([self.root / "tools/mkinitramfs", archive, "/bin/", "/etc/", "/volume/",
             f"/bin/journal-failure={self.probe}:755", f"/case={work / 'case'}:644"])
        conf = work / "limine.conf"
        conf.write_text("timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n"
                        "    path: boot():/boot/pax\n"
                        f"    cmdline: init=/bin/journal-failure{' ' + self.a.words if self.a.words else ''}\n"
                        "    module_path: boot():/boot/initramfs.cpio\n")
        iso = work / "boot.iso"
        run([self.root / "tools/mkimage", "--conf", conf, "--add", archive,
             "initramfs.cpio", self.a.kernel, iso])
        serial, pidfile = work / "serial.txt", work / "qemu.pid"
        cmd = [str(self.root / "tools/qemu-run"), "--firmware", self.a.firmware,
               "--serial", str(serial), "--timeout", "120", "--drive", str(disk),
               str(iso), "--", "-pidfile", str(pidfile), "-m", "512M",
               "-trace", "virtio_blk_handle_write", "-trace", "virtio_blk_handle_read",
               "-trace", "virtio_blk_req_complete", "-D", str(work / "requests.log")]
        if cfg:
            cmd += ["-set", f"drive.d0.file=blkdebug:{cfg}:{disk}"]
        if extra:
            cmd += extra
        with (work / "runner.txt").open("w") as output:
            p = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 115
            text = ""
            try:
                while p.poll() is None and time.monotonic() < deadline:
                    text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
                    if "JF DONE" in text:
                        break
                    if re.search(r"^PANIC .*\n", text, re.M):  # it will not go on: what it said is the row's end
                        time.sleep(1)
                        text = serial.read_text(errors="replace").replace("\r", "")
                        break
                    time.sleep(0.05)
                if "JF DONE" not in text:
                    raise RuntimeError(f"guest did not reach DONE: {work}\n{text[-3000:]}")
            finally:
                if p.poll() is None and pidfile.exists():
                    qpid = int(pidfile.read_text())
                    # This pid belongs to this invocation's unique ISO, not a name search.
                    argv = Path(f"/proc/{qpid}/cmdline").read_bytes()
                    if str(iso).encode() not in argv:
                        raise RuntimeError("QEMU pid identity mismatch")
                    os.kill(qpid, signal.SIGKILL)
                p.wait(timeout=10)
        return text

    def image(self, name):
        p = self.out / (name + ".img")
        shutil.copyfile(self.base, p)
        return p

    def ext4_image(self, name):
        """A copy of the XF volume: 64 MiB, ext4 with a 4 MiB journal, the extent profile; made once, its
        free blocks read from pinned dumpe2fs before any boot."""
        if self.ext4_base is None:
            base = self.out / "ext4-base.img"
            with base.open("wb") as f:
                f.truncate(64 * 1024 * 1024)
            run(["mke2fs", "-q", "-F", "-t", "ext4", "-b", "4096", "-I", "256", "-O", EXT4_PROFILE,
                 "-J", "size=4", "-U", EXT4_UUID, "-E", "nodiscard", base])
            listing = run(["dumpe2fs", base])
            (self.out / "ext4-base.dumpe2fs.txt").write_text(listing)
            self.ext4_base, self.ext4_free = base, free_blocks(listing)
        p = self.out / (name + ".img")
        shutil.copyfile(self.ext4_base, p)
        return p

    def refusal(self, name, offset=None, data=None, extra=None, words="", filesystem=False):
        disk = self.image(name)
        _, journal = geometry(disk)
        if offset is not None:
            put(disk, (1024 if filesystem else journal * 4096) + offset, data)
        before = sha(disk)
        text = self.boot(name, disk, "refuse", extra=extra)
        mount = value(text, "mount")
        self.row(name, mount is not None and mount[0] == -1 and sha(disk) == before
                 and words in text, "named refusal before writes: " + words)

    def eio(self, name, mode, sector):
        disk = self.image(name)
        bb, journal = geometry(disk)
        cfg = self.out / (name + ".cfg")
        if sector.startswith("flush-"):
            target = int(sector.split("-", 1)[1])
            cfg.write_text(flush_error_rule(target))
        else:
            selected = (journal + 1) * 8 if sector == "log" else bb * 8
            cfg.write_text('[inject-error]\nevent = "write_aio"\niotype = "write"\n'
                           f'errno = "5"\nsector = "{selected}"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot(name, disk, mode, cfg=cfg)
        kind = "flush" if sector.startswith("flush-") else "write"
        selected_sector = None if kind == "flush" else selected
        stage = "cache-home" if mode == "cache-error" else "checkpoint" if mode.startswith("checkpoint") else "precommit" if kind == "flush" else "descriptor"
        fault_ok = self.fault(name, disk, kind, selected_sector, stage)
        start = struct.unpack(">I", at(disk, journal * 4096 + 28, 4))[0]
        if mode in ("checkpoint", "checkpoint-barrier", "cache-error"):
            first_sync = mode == "checkpoint-barrier" or value(text, "fsync") == (0, 0)
            ok = fault_ok and first_sync and value(text, "unmount") == (-1, 5) and start != 0
            if mode == "cache-error":
                ok = ok and "JF pressure-bytes=16777216" in text and value(text, "fsync-after") == (-1, 5)
                later = value(text, "open-after")
                ok = ok and later is not None and later[0] == -1
            # each demand as it was met, so a failing row says which (the fault's own facts are its FAULT line)
            said = (f"fault={fault_ok} first-sync={value(text, 'fsync')} unmount={value(text, 'unmount')} "
                    f"log-start={start}")
            if mode == "cache-error":
                said += (f" pressure={'JF pressure-bytes=16777216' in text} fsync-after={value(text, 'fsync-after')} "
                         f"open-after={value(text, 'open-after')}")
            print(f"NOTE {name}-demands {said}", flush=True)
            self.row(name, ok, "failed home write/barrier keeps recovery log and sticky failure")
            recovered = self.boot(name + "-recover", disk, "recover")
            check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
            (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
            self.row(name + "-replay", value(recovered, "unmount") == (0, 0)
                     and "JF recovered-bytes=1" in recovered and check.returncode == 0,
                     "reboot replays full committed file and independent fsck is clean")
        else:
            after = [value(text, key) for key in ("write-after", "fsync-after", "open-after")]
            # Fresh fixture's journal blocks are contiguous through the first transaction.
            committed = any(at(disk, (journal + i) * 4096, 12) == struct.pack(">III", 0xC03B3998, 2, 1)
                            for i in range(1, 64))
            self.row(name, fault_ok and value(text, "fsync") == (-1, 5)
                     and all(v and v[0] == -1 for v in after) and not committed,
                     "write failure is sticky and publishes no commit")

    def no_flush(self):
        self.refusal("JF-no-flush", extra=["-global", "virtio-blk-pci.config-wce=off",
                     "-global", "virtio-blk-pci.write-cache=off"], words="flush")

    def mount_barrier(self):
        disk = self.image("mount-flush-EIO")
        length = disk.stat().st_size
        before = sha(disk)
        # Prime the backend with a raw write beyond the filesystem. Otherwise
        # QEMU can optimize an initial flush without calling blkdebug at all.
        with disk.open("r+b") as f:
            f.truncate(length + 4096)
        cfg = self.out / "mount-flush-EIO.cfg"
        cfg.write_text('[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot("mount-flush-EIO", disk, "pre-mount-barrier", cfg=cfg)
        fault_ok = self.fault("mount-flush-EIO", disk, "flush", None, "pre-mount")
        self.row("JF-mount-flush-EIO", fault_ok and value(text, "prime-write") == (4096, 0)
                 and value(text, "mount") == (-1, 5) and sha(disk, length) == before
                 and "flush barrier" in text,
                 "primed outside filesystem: failed barrier refuses mount before its first filesystem write")

    def mount_state(self, kind):
        name = "JF-mount-state-" + kind + "-EIO"
        disk = self.image(name)
        cfg = self.out / (name + ".cfg")
        if kind == "write":
            rule = 'event = "write_aio"\niotype = "write"\nsector = "0"\n'
            case = "mount-error"
        else:
            rule = 'event = "flush_to_disk"\niotype = "flush"\n'
            case = "mount-state-flush"
        cfg.write_text('[inject-error]\n' + rule + 'errno = "5"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot(name, disk, case, cfg=cfg)
        stage = "mount-write" if kind == "write" else "mount-state"
        fault_ok = self.fault(name, disk, kind, 0 if kind == "write" else None, stage)
        self.row(name, fault_ok and value(text, "mount") == (-1, 5)
                 and value(text, "mount-after") == (-1, 16),
                 "a failed mounted-state write/barrier refuses mount and retains its device claim")

    def incomplete(self):
        control = self.image("prefix-control")
        text = self.boot("prefix-control", control, "prefix-control")
        _, journal = geometry(control)
        def positions(kind, sequence):
            return [j for j in range(1, 64) if at(control, (journal + j) * 4096, 12)
                    == struct.pack(">III", 0xC03B3998, kind, sequence)]
        descriptors, commits = positions(1, 2), positions(2, 2)
        events = self.requests("prefix-control")
        check = process(["e2fsck", "-fn", control], capture_output=True, text=True)
        (self.out / "prefix-control.fsck.txt").write_text(check.stdout + check.stderr)
        layout = (len(descriptors) == 1 and len(commits) == 1 and bool(positions(2, 1))
                  and value(text, "anchor-fsync") == (0, 0) and value(text, "fsync") == (0, 0)
                  and value(text, "unmount") == (0, 0) and check.returncode == 0
                  and all(e[3] == 0 for e in events))
        self.row("JF-prefix-control", layout,
                 "two healthy transactions define the measured descriptor and barrier positions")
        if not layout:
            raise RuntimeError("no measured two-transaction layout for incomplete-log rows")
        descriptor, commit = descriptors[0], commits[0]
        dindex = next(i for i, e in enumerate(events) if e[0] == "write" and covers(e, (journal + descriptor) * 8))
        cindex = next(i for i, e in enumerate(events) if e[0] == "write" and covers(e, (journal + commit) * 8))
        barriers = [i for i in range(dindex + 1, cindex) if events[i][0] == "flush"]
        if len(barriers) != 1:
            raise RuntimeError("the measured second transaction has no unique precommit barrier")
        backing, dirty = 0, False
        for event in events[:barriers[0] + 1]:
            if event[0] == "write":
                dirty = True
            elif event[0] == "flush":
                if dirty:
                    backing += 1
                dirty = False
        for kind in ("log", "flush"):
            name = "JF-incomplete-" + kind + "-EIO"
            disk = self.image(name)
            cfg = self.out / (name + ".cfg")
            sector = (journal + descriptor) * 8
            if kind == "log":
                cfg.write_text('[inject-error]\nevent = "write_aio"\niotype = "write"\n'
                               f'sector = "{sector}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
            else:
                cfg.write_text(flush_error_rule(backing))
            text = self.boot(name, disk, "prefix-failure", cfg=cfg)
            fault_ok = self.fault(name, disk, "write" if kind == "log" else "flush",
                                  sector if kind == "log" else None,
                                  "descriptor" if kind == "log" else "precommit",
                                  sequence=2, descriptor=descriptor, prior_sequence=1)
            published = any(at(disk, (journal + j) * 4096, 12) == struct.pack(">III", 0xC03B3998, 2, 2)
                            for j in range(1, 64))
            after = [value(text, key) for key in ("write-after", "fsync-after", "open-after")]
            self.row(name, fault_ok and value(text, "anchor-fsync") == (0, 0)
                     and value(text, "fsync") == (-1, 5) and not published
                     and all(v is not None and v[0] == -1 for v in after),
                     "a failed second transaction keeps the earlier committed transaction durable")
            recovered = self.boot(name + "-recover", disk, "prefix-recover")
            check = process(["e2fsck", "-fn", disk], capture_output=True, text=True)
            (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
            self.row(name + "-replay", fault_ok and "JF anchor-bytes=1" in recovered
                     and value(recovered, "uncommitted-open") == (-1, 2)
                     and value(recovered, "later-open") == (-1, 2)
                     and value(recovered, "unmount") == (0, 0) and check.returncode == 0,
                     "reboot replays only the earlier full transaction; incomplete names absent and fsck clean")

    def no_flush_boundaries(self):
        extra = ["-global", "virtio-blk-pci.config-wce=off", "-global", "virtio-blk-pci.write-cache=off"]
        disk = self.image("no-flush-ro")
        before = sha(disk)
        text = self.boot("no-flush-ro", disk, "ro-control", extra=extra)
        self.row("JF-no-flush-read-only", value(text, "mount") == (0, 0)
                 and "JF old-bytes=1" in text and value(text, "unmount") == (0, 0)
                 and sha(disk) == before and not any(e[0] == "write" for e in self.requests("no-flush-ro")),
                 "a clean journal can be read-only without a barrier, with no filesystem write")
        disk = self.image("no-flush-remount")
        before = sha(disk)
        text = self.boot("no-flush-remount", disk, "ro-remount", extra=extra)
        self.row("JF-no-flush-remount", value(text, "mount") == (0, 0)
                 and value(text, "remount") == (-1, 5) and "flush barrier" in text
                 and sha(disk) == before and not any(e[0] == "write" for e in self.requests("no-flush-remount")),
                 "writable remount is refused by name before writes when its barrier is absent")
        disk = self.image("no-flush-replay")
        prepared = self.boot("no-flush-replay-prepare", disk, "committed-cut")
        _, journal = geometry(disk)
        start = struct.unpack(">I", at(disk, journal * 4096 + 28, 4))[0]
        committed = any(at(disk, (journal + j) * 4096, 12) == struct.pack(">III", 0xC03B3998, 2, 1)
                        for j in range(1, 64))
        self.row("JF-no-flush-replay-fixture", value(prepared, "fsync") == (0, 0) and start != 0 and committed
                 and all(e[3] == 0 for e in self.requests("no-flush-replay-prepare")),
                 "a healthy cut leaves a committed transaction for the read-only replay refusal")
        before = sha(disk)
        text = self.boot("no-flush-replay", disk, "ro-replay-refuse", extra=extra)
        self.row("JF-no-flush-replay", value(text, "mount") == (-1, 5) and "flush barrier" in text
                 and sha(disk) == before and not any(e[0] == "write" for e in self.requests("no-flush-replay")),
                 "even a read-only mount refuses needed replay without a barrier, before home or journal writes")

    def start_range(self):
        # pax#419: a nonzero s_start must name a block of the log, [s_first, s_maxlen).
        # Each case edits only the journal superblock (and zeroes the block it names, as
        # a fresh log leaves it): a start outside the log is refused by name, read-write
        # or read-only, with no write at all, so the log is kept for an offline check.
        # The control starts at the log's last block, s_maxlen - 1: in range, nothing to replay.
        cases = (("JF-start-past-log", "refuse", "past-log"),
                 ("JF-start-past-log-ro", "ro-replay-refuse", "past-log"),
                 ("JF-start-before-log", "refuse", "before-log"),
                 ("JF-start-past-inode", "refuse", "past-inode"),
                 ("JF-start-last-control", "control", "last"))
        for name, case, how in cases:
            disk = self.image(name)
            sb = journal_block(disk, 0) * 4096
            maxlen, first = struct.unpack(">II", at(disk, sb + 0x10, 8))
            inode_blocks = maxlen
            if how == "past-log":
                maxlen -= 96
                start = maxlen
            elif how == "before-log":
                first += 1
                start = first - 1
            elif how == "past-inode":
                start = maxlen
            else:
                start = maxlen - 1
            put(disk, sb + 0x10, struct.pack(">II", maxlen, first))
            put(disk, sb + 0x1c, struct.pack(">I", start))
            if start < inode_blocks:
                put(disk, journal_block(disk, start) * 4096, bytes(4096))
            before = sha(disk)
            text = self.boot(name, disk, case)
            writes = [e for e in self.requests(name) if e[0] == "write"]
            check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
            (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
            if how == "last":
                after = struct.unpack(">I", at(disk, sb + 0x1c, 4))[0]
                self.row(name, value(text, "mount") == (0, 0) and value(text, "unmount") == (0, 0)
                         and after == 0 and check.returncode == 0,
                         f"s_start {start}, the log's last block (s_maxlen {maxlen}): nothing to replay, mounts, fsck clean")
                continue
            print(f"INFO {name} e2fsck -fn exit {check.returncode} on the image after the boot", flush=True)
            self.row(name, value(text, "mount") == (-1, 22) and sha(disk) == before and not writes
                     and "s_start is outside its log" in text,
                     f"s_start {start} outside [s_first {first}, s_maxlen {maxlen}): refused by name, nothing written, the log kept")

    def proof(self):
        # A journal a program can prove (paxage's X2, its Linux path): /proc/fs/jbd2/<dev>-<inode> while the
        # volume's journal is live (mounted read-write, writing through it, not failed), and
        # /sys/dev/block/<major>:<minor> naming the device stat's st_dev is. Plain ext2 and a read-only ext3
        # mount are never listed; a failed journal leaves the list at once; the unmount takes it off.
        def lines(text, tag, what):
            return [l.split(" ", 3)[3] for l in text.splitlines() if l.startswith(f"JP {tag} {what} ")]
        def count(text, tag):
            m = re.search(rf"^JP {tag} jbd2-count (\d+)$", text, re.M)
            return int(m[1]) if m else -1
        disk = self.image("proof-live")
        text = self.boot("proof-live", disk, "proof-live")
        info = lines(text, "live", "info")
        self.row("JP-live", value(text, "mount") == (0, 0) and lines(text, "live", "jbd2") == ["vda-8"]
                 and "state live" in info and any(re.match(r"journal inode 8, 4096 blocks", l) for l in info)
                 and lines(text, "live", "x2") == ["journalled vda-8"]
                 and value(text, "unmount") == (0, 0) and count(text, "unmounted") == 0,
                 "a live journal: /proc/fs/jbd2 lists vda-8 alone, its info says live, paxage's check proves it; gone at the unmount")
        sysdev = re.findall(r"^JP sysdev-entry (\S+) -> (\S*)$", text, re.M)
        self.row("JP-sysdev", ("254:0", "../../class/block/vda") in sysdev
                 and re.search(r"^JP live sysdev 254:0 -> \S*/vda$", text, re.M) is not None
                 and all(t.rsplit("/", 1)[-1] and t.startswith("../../class/block/") for _, t in sysdev),
                 f"/sys/dev/block names each device by its numbers ({len(sysdev)}), st_dev's link's basename its name")
        disk = self.image("proof-failed")
        _, journal = geometry(disk)
        cfg = self.out / "proof-failed.cfg"
        cfg.write_text('[inject-error]\nevent = "write_aio"\niotype = "write"\n'
                       f'errno = "5"\nsector = "{(journal + 1) * 8}"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot("proof-failed", disk, "proof-failed", cfg=cfg)
        self.row("JP-failed", value(text, "mount") == (0, 0) and count(text, "live") == 1
                 and value(text, "fsync") == (-1, 5) and count(text, "failed") == 0
                 and lines(text, "failed", "x2") == ["refused no-journal vda"],
                 "a journal that fails is off the list at once; paxage's check refuses it")
        disk = self.out / "proof-plain.img"
        with disk.open("wb") as f:
            f.truncate(64 * 1024 * 1024)
        run(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", disk])
        text = self.boot("proof-plain", disk, "proof-plain")
        self.row("JP-plain", value(text, "mount") == (0, 0) and count(text, "plain") <= 0
                 and any(l.startswith("refused") for l in lines(text, "plain", "x2")),
                 "plain ext2 is never listed; paxage's check refuses it")
        disk = self.image("proof-ro")
        text = self.boot("proof-ro", disk, "proof-ro")
        self.row("JP-readonly", value(text, "mount") == (0, 0) and count(text, "ro") <= 0
                 and any(l.startswith("refused") for l in lines(text, "ro", "x2")),
                 "a read-only ext3 mount writes nothing through its journal: not listed, refused")

    def late_layout(self, kind):
        """A healthy write-through late operation: the write ordinal of its
        superblock write and the backing-flush ordinal of the barrier after it."""
        name = "JF-late-" + kind + "-control"
        disk = self.image(name)
        text = self.boot(name, disk, "late-" + kind + "-control")
        events = self.requests(name)
        check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
        _, journal = geometry(disk)
        writes = [i for i, e in enumerate(events) if e[0] == "write"]
        clears = [i for i in writes if events[i][1] == journal * 8]
        if kind == "rw":
            # The read-only mount writes nothing: the remount's first write is its mounted state.
            targets = [i for i in writes if events[i][1] == 0]
        else:
            # The superblock written after the journal's emptied superblock.
            targets = [i for i in writes if events[i][1] == 0 and clears and i > clears[-1]]
        barriers = [i for i in range(targets[0] + 1, len(events)) if events[i][0] == "flush"] if targets else []
        ok = (value(text, "mount") == (0, 0) and value(text, "late-operation") == (0, 0)
              and (kind == "unmount" or value(text, "late-cleanup") == (0, 0))
              and check.returncode == 0 and all(e[3] == 0 for e in events)
              and bool(targets) and bool(barriers))
        self.row(name, ok, "a healthy " + {"unmount": "unmount", "ro": "read-only remount",
                                            "rw": "writable remount"}[kind]
                 + " measures its late superblock write and barrier; fsck clean")
        if not ok:
            return None
        backing, dirty = 0, False
        for event in events[:barriers[0] + 1]:
            if event[0] == "write":
                dirty = True
            elif event[0] == "flush":
                if dirty:
                    backing += 1
                dirty = False
        return sum(1 for i in writes if i <= targets[0]), backing

    def late(self):
        layouts = {kind: self.late_layout(kind) for kind in ("unmount", "ro", "rw")}
        for kind, fault_kind, stage, words in (
                ("unmount", "write", "late-superblock", "an unmount's final superblock write"),
                ("ro", "write", "late-superblock", "a read-only remount's final superblock write"),
                ("rw", "write", "remount-rw-state", "a writable remount's mounted-state write"),
                ("ro", "flush", "late-final-barrier", "a read-only remount's final barrier")):
            name = "JF-late-" + kind + ("-barrier-EIO" if fault_kind == "flush" else "-superblock-EIO")
            layout = layouts[kind]
            if layout is None:
                self.row(name, False, "needs its healthy control's measured layout")
                continue
            disk = self.image(name)
            cfg = self.out / (name + ".cfg")
            cfg.write_text(write_error_rule(layout[0], 0) if fault_kind == "write" else flush_error_rule(layout[1]))
            case = "late-" + kind + ("-flush" if fault_kind == "flush" else "") + "-error"
            text = self.boot(name, disk, case, cfg=cfg)
            fault_ok = self.fault(name, disk, fault_kind, 0 if fault_kind == "write" else None, stage)
            self.row(name, fault_ok and value(text, "late-operation") == (-1, 5)
                     and value(text, "late-unmount-after") == (-1, 5)
                     and value(text, "late-rw-after") == (-1, 5)
                     and value(text, "late-excl-after") == (-1, 16)
                     and value(text, "late-mount-after") == (-1, 16)
                     and value(text, "late-create-after") is None,
                     words + (" fails with EIO although the sync's retry of it succeeded" if fault_kind == "write"
                              else " fails with EIO")
                     + "; the volume stays failed, its device claimed against an exclusive open and a second mount")

    def split_layout(self):
        """XF-split-control: a healthy extent split on the ext4 volume. Measures the write ordinal of the
        split transaction's first journal write (its descriptor) and the backing-flush ordinal of its
        commit barrier (the one flush between that descriptor and its commit block). Returns
        (layout, None), or (None, why) when there is nothing to measure."""
        name = "XF-split-control"
        disk = self.ext4_image(name)
        text = self.boot(name, disk, "split-control")
        opened = value(text, "split-open")
        if opened is None or opened[0] < 0:
            said = "-EROFS" if opened == (-1, 30) else "split-open " + str(opened)
            self.row(name, False, f"the control answered {said} (mount {value(text, 'mount')}): no split to measure")
            return None, "the control answered " + said
        events = self.requests(name)
        check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
        jmap, _ = extents(disk, "<8>")
        journal = [jmap[j] for j in range(len(jmap))]
        data, nodes = extents(disk, "/split")
        body = process(["debugfs", "-R", "cat /split", str(disk)], capture_output=True).stdout
        txns = transactions(disk, journal)
        split = next((k for k, t in enumerate(txns) if t["leaf"]), None)
        why = []
        calls = [("split-run-" + str(i), (4096, 0)) for i in range(4)] + [
            ("split-runs-fsync", (0, 0)), ("split-write", (4096, 0)), ("split-fsync", (0, 0)),
            ("split-after-write", (4096, 0)), ("split-after-fsync", (0, 0)), ("unmount", (0, 0))]
        why += [f"{k} {value(text, k)}" for k, want in calls if value(text, k) != want]
        created = value(text, "split-create-after")
        if created is None or created[0] < 0:
            why.append(f"split-create-after {created}")
        if check.returncode:
            why.append(f"e2fsck -fn exit {check.returncode}")
        if any(e[3] for e in events):
            why.append("a request failed")
        if sorted(data) != [0, 2, 4, 6, 10, 12]:
            why.append(f"/split maps {sorted(data)}")
        if len(nodes) != 1 or nodes[0] not in self.ext4_free:
            why.append(f"/split's tree nodes {nodes} (want one leaf, free in the fixture)")
        if body != split_bytes(extra=((10, b"T"), (12, b"U"))):
            why.append(f"/split reads {len(body)} bytes, not the runs, T at 10 and U at 12")
        if split is None or split == 0:
            why.append(f"no committed transaction logs a leaf after an earlier one ({len(txns)} transactions)")
        layout = None
        if not why:
            t, prior = txns[split], txns[split - 1]
            descriptor, commit = journal[t["first"]] * 8, journal[t["commit"]] * 8
            di = next((i for i, e in enumerate(events) if e[0] == "write" and covers(e, descriptor)), None)
            ci = next((i for i, e in enumerate(events) if e[0] == "write" and covers(e, commit)
                       and di is not None and i > di), None)
            barriers = [i for i in range(di + 1, ci) if events[i][0] == "flush"] if di is not None and ci else []
            if len(barriers) != 1:
                why.append(f"the split transaction's descriptor/commit/barriers: {di}/{ci}/{barriers}")
            else:
                backing, dirty = 0, False
                for event in events[:barriers[0] + 1]:
                    if event[0] == "write":
                        dirty = True
                    elif event[0] == "flush":
                        if dirty:
                            backing += 1
                        dirty = False
                layout = {"ordinal": sum(1 for e in events[:di + 1] if e[0] == "write"), "backing": backing,
                          "descriptor": descriptor, "commit": commit,
                          "prior": journal[prior["commit"]] * 8, "leaf": nodes[0], "seq": t["seq"]}
                (self.out / name / "layout.txt").write_text(
                    " ".join(f"{k}={v}" for k, v in sorted(layout.items())) + "\n")
        self.row(name, not why, "a healthy split (four runs fsync'd, a fifth extent at 10) measures its descriptor "
                 "write and commit barrier; /split reads back, fsck clean" + ("" if not why else ": " + "; ".join(why)))
        return (layout, None) if layout else (None, "the control did not measure: " + "; ".join(why))

    def split_fault(self, name, events, kind, layout):
        """The one failed request is the measured one: the split's descriptor write, or the backing flush
        between it and its commit block; the earlier transaction's commit durable before it."""
        errors = [(i, e) for i, e in enumerate(events) if e[3] != 0]
        detail, valid, index = f"hits={len(errors)}", len(errors) == 1, len(events)
        if valid:
            index, event = errors[0]
            detail += f" request={event[0]} sector={event[1]} status={event[3]}"
            before = events[:index]
            valid = event[0] == kind and event[3] == 1
            if kind == "write":
                valid = valid and covers(event, layout["descriptor"])
            else:
                valid = valid and any(e[0] == "write" and covers(e, layout["descriptor"]) and e[3] == 0 for e in before)
            valid = valid and not any(e[0] == "write" and covers(e, layout["commit"]) for e in before)
            prior = [i for i, e in enumerate(before) if e[0] == "write" and covers(e, layout["prior"]) and e[3] == 0]
            durable = bool(prior) and any(e[0] == "flush" and e[3] == 0 for e in before[prior[-1] + 1:])
            detail += f" earlier-commit-durable={durable}"
            valid = valid and durable
        detail += " stage=split-" + ("descriptor" if kind == "write" else "commit-barrier") + " verified=" + str(bool(valid))
        (self.out / name / "fault.txt").write_text(detail + "\n")
        print("FAULT " + name + " " + detail, flush=True)
        return bool(valid), index

    def split(self):
        layout, why = self.split_layout()
        for kind, name, words in (
                ("write", "XF-split-EIO", "a split whose descriptor write fails"),
                ("flush", "XF-split-flush-EIO", "a split whose commit barrier fails")):
            if layout is None:
                self.row(name, False, "never placed: " + why)
                continue
            disk = self.ext4_image(name)
            cfg = self.out / (name + ".cfg")
            cfg.write_text(write_error_rule(layout["ordinal"], layout["descriptor"]) if kind == "write"
                           else flush_error_rule(layout["backing"]))
            text = self.boot(name, disk, "split-error" if kind == "write" else "split-flush-error", cfg=cfg)
            events = self.requests(name)
            fault_ok, failed = self.split_fault(name, events, kind, layout)
            # Fail closed: the split's write or its fsync answers EIO, and every later call fails.
            ok = (fault_ok and value(text, "split-runs-fsync") == (0, 0)
                  and value(text, "split-write") in ((4096, 0), (-1, 5)) and value(text, "split-fsync") == (-1, 5)
                  and all(v is not None and v[0] == -1 for v in
                          (value(text, k) for k in ("split-after-write", "split-after-fsync", "split-create-after"))))
            why = ""
            if kind == "flush":
                # Nothing reaches a block free in the fixture before the failure but data ('S', 'T'): a split's
                # new leaf written home outside its transaction is named here.
                fills = (b"S" * 4096, b"T" * 4096)
                strays = sorted({b for e in events[:failed] if e[0] == "write" and e[3] == 0
                                 for b in range(e[1] // 8, (e[1] + max(e[2], 1) + 7) // 8)
                                 if b in self.ext4_free and at(disk, b * 4096, 4096) not in fills})
                ok = ok and not strays
                why += f"; blocks free in the fixture written before the failure, not data: {strays}"
            copy = self.out / (name + "-fy.img")
            shutil.copyfile(disk, copy)
            fixed = process(["e2fsck", "-fy", str(copy)], capture_output=True, text=True)
            clean = process(["e2fsck", "-fn", str(copy)], capture_output=True, text=True)
            (self.out / (name + ".fsck.txt")).write_text("e2fsck -fy exit %d\n%s%s\ne2fsck -fn exit %d\n%s%s" % (
                fixed.returncode, fixed.stdout, fixed.stderr, clean.returncode, clean.stdout, clean.stderr))
            body = process(["debugfs", "-R", "cat /split", str(copy)], capture_output=True).stdout
            kept = fixed.returncode in (0, 1) and clean.returncode == 0 and body == split_bytes()
            why += (f"; e2fsck -fy exit {fixed.returncode}, then -fn exit {clean.returncode}; /split "
                    f"{len(body)} bytes, the four runs {body == split_bytes()}")
            self.row(name, ok and kept, words + " answers EIO and the volume fails closed; e2fsck -fy's copy keeps "
                     "the four committed runs" + why)

    def kept_image(self, name):
        """A copy of the XF volume holding /leafy, written by pinned debugfs from a sparse seed: 'K' at each of
        KEPT_RUNS' blocks, so six extents under one leaf (the inode's root holds four). Made once."""
        if self.kept_base is None:
            base = self.ext4_image("kept-base")
            seed = self.out / "kept-seed"
            with seed.open("wb") as f:
                for b in KEPT_RUNS:
                    f.seek(b * 4096)
                    f.write(b"K" * 4096)
            run(["debugfs", "-w", "-R", f"write {seed} leafy", base])
            self.kept_base = base
        p = self.out / (name + ".img")
        shutil.copyfile(self.kept_base, p)
        return p

    def in_use(self, disk, what, n):
        """Pinned debugfs's testi (inode n) or testb (block n): True when it is marked in use."""
        out = run(["debugfs", "-R", what + (f" <{n}>" if what == "testi" else f" {n}"), disk])
        return "marked in use" in out

    def kept(self):
        """XF-kept-control and XF-kept-EIO: an unlinked extent file whose cut is refused (a read error on its
        leaf) is kept, never freed over its blocks: its inode's bit set, its tree and blocks as they were, the
        kernel's line naming it, the volume still serving; e2fsck -fy reclaims it. The control frees it all."""
        name = "XF-kept-control"
        disk = self.kept_image(name)
        m = re.search(r"Inode: (\d+)", run(["debugfs", "-R", "stat /leafy", disk]))
        ino = int(m[1]) if m else None
        mapping, nodes = extents(disk, "/leafy")
        shape = ino is not None and sorted(mapping) == list(KEPT_RUNS) and len(nodes) == 1
        text = self.boot(name, disk, "kept-control")
        events = self.requests(name)
        check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
        why = []
        if not shape:
            why.append(f"the fixture is not six extents under one leaf: inode {ino}, map {sorted(mapping)}, "
                       f"nodes {nodes}")
        for k in ("kept-unlink", "unmount"):
            if value(text, k) != (0, 0):
                why.append(f"{k} {value(text, k)}")
        created = value(text, "kept-create-after")
        if created is None or created[0] < 0:
            why.append(f"kept-create-after {created}")
        if any(e[3] != 0 for e in events):
            why.append("a request failed")
        if shape:
            held = [b for b in [*mapping.values(), *nodes] if self.in_use(disk, "testb", b)]
            m = re.search(r"Inode: (\d+)", run(["debugfs", "-R", "stat /later", disk]))
            later = int(m[1]) if m else None
            print(f"NOTE {name}-reuse /leafy inode {ino}, /later inode {later}", flush=True)
            why += kept_freed(ino, self.in_use(disk, "testi", ino), later, held)
        if " kept, not freed" in text:
            why.append("the kept line was said")
        if check.returncode != 0:
            why.append(f"e2fsck -fn exit {check.returncode}")
        self.row(name, not why, "a healthy unlink of an extent file under one leaf frees its inode and every "
                 "block; fsck clean" + ("" if not why else ": " + "; ".join(why)))
        name = "XF-kept-EIO"
        if why:
            self.row(name, False, "never placed: its control failed")
            return
        disk = self.kept_image(name)
        leaf = nodes[0]
        cfg = self.out / (name + ".cfg")
        cfg.write_text('[inject-error]\nevent = "read_aio"\niotype = "read"\n'
                       f'sector = "{leaf * 8}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot(name, disk, "kept-error", cfg=cfg)
        errors = [e for e in self.requests(name) if e[3] != 0]
        fault = len(errors) == 1 and errors[0][0] == "read" and covers(errors[0], leaf * 8)
        detail = f"hits={len(errors)} sector={leaf * 8} stage=kept-leaf verified={fault}"
        (self.out / name / "fault.txt").write_text(detail + "\n")
        print("FAULT " + name + " " + detail, flush=True)
        why = [] if fault else ["the one failed request is not the leaf's read"]
        for k in ("kept-unlink", "unmount"):
            if value(text, k) != (0, 0):
                why.append(f"{k} {value(text, k)}")
        created = value(text, "kept-create-after")
        if created is None or created[0] < 0:
            why.append(f"kept-create-after {created} (the volume stopped serving)")
        line = f": inode {ino} kept, not freed: its blocks were not given back (error -5)"
        if line not in text:
            why.append("no line" + line)
        if not self.in_use(disk, "testi", ino):
            why.append(f"inode {ino} freed")
        if extents(disk, f"<{ino}>") != (mapping, nodes):
            why.append(f"inode {ino}'s tree changed: {extents(disk, f'<{ino}>')}")
        loose = [b for b in [*mapping.values(), *nodes] if not self.in_use(disk, "testb", b)]
        if loose:
            why.append(f"its blocks given back {loose}")
        if "leafy" in run(["debugfs", "-R", "ls /", disk]):
            why.append("/leafy still listed")
        copy = self.out / (name + "-fy.img")
        shutil.copyfile(disk, copy)
        fixed = process(["e2fsck", "-fy", str(copy)], capture_output=True, text=True)
        clean = process(["e2fsck", "-fn", str(copy)], capture_output=True, text=True)
        (self.out / (name + ".fsck.txt")).write_text("e2fsck -fy exit %d\n%s%s\ne2fsck -fn exit %d\n%s%s" % (
            fixed.returncode, fixed.stdout, fixed.stderr, clean.returncode, clean.stdout, clean.stderr))
        if fixed.returncode not in (0, 1) or clean.returncode != 0 or self.in_use(copy, "testi", ino):
            why.append(f"e2fsck -fy exit {fixed.returncode}, then -fn exit {clean.returncode}, "
                       f"inode {ino} reclaimed {not self.in_use(copy, 'testi', ino)}")
        self.row(name, not why, "an unlinked extent file whose cut meets a read error on its leaf is kept, never "
                 "freed over its blocks: its bit set, its tree and blocks as they were, the kernel's line naming it, "
                 "the name gone and the volume serving; e2fsck -fy reclaims it" + ("" if not why else ": " +
                                                                                 "; ".join(why)))

    def overwrite(self):
        control = self.image("overwrite-control")
        blocks = file_blocks(control, b"two")
        if len(blocks) != 2:
            raise RuntimeError("the overwrite fixture is not two blocks")
        sectors = [b * 8 for b in blocks]
        text = self.boot("overwrite-control", control, "overwrite-control")
        events = self.requests("overwrite-control")
        check = process(["e2fsck", "-fn", str(control)], capture_output=True, text=True)
        (self.out / "overwrite-control.fsck.txt").write_text(check.stdout + check.stderr)
        data = [x for e in events for x in sectors if e[0] == "write" and covers(e, x)]
        self.row("JF-overwrite-control", value(text, "overwrite-write") == (8192, 0)
                 and value(text, "overwrite-sync") == (0, 0) and value(text, "unmount") == (0, 0)
                 and data[:2] == sectors and all(at(control, b * 4096, 4096) == b"N" * 4096 for b in blocks)
                 and check.returncode == 0 and all(e[3] == 0 for e in events),
                 "a healthy write-through overwrite writes both allocated blocks in order; fsck clean")
        name = "JF-overwrite-EIO"
        disk = self.image(name)
        cfg = self.out / (name + ".cfg")
        cfg.write_text('[inject-error]\nevent = "write_aio"\niotype = "write"\n'
                       f'sector = "{sectors[0]}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot(name, disk, "overwrite-error", cfg=cfg)
        fault_ok = self.fault(name, disk, "write", sectors[0], "data-overwrite")
        events = self.requests(name)
        failed = [i for i, e in enumerate(events) if e[3] != 0]
        later = bool(failed) and any(e[0] == "write" for e in events[failed[0] + 1:])
        after = value(text, "overwrite-after")
        self.row(name, fault_ok and value(text, "overwrite-write") == (-1, 5)
                 and after is not None and after[0] == -1 and value(text, "overwrite-sync") == (-1, 5)
                 and not later and at(disk, blocks[1] * 4096, 4096) == b"A" * 4096,
                 "a failed first data block fails the write with EIO; nothing, the second block included, is written after it")

    def punch(self):
        control = self.image("punch-control")
        blocks = file_blocks(control, b"two")
        if len(blocks) != 2:
            raise RuntimeError("the punch fixture is not two blocks")
        sectors = [b * 8 for b in blocks]
        text = self.boot("punch-control", control, "punch-control")
        events = self.requests("punch-control")
        check = process(["e2fsck", "-fn", str(control)], capture_output=True, text=True)
        (self.out / "punch-control.fsck.txt").write_text(check.stdout + check.stderr)
        data = [x for e in events for x in sectors if e[0] == "write" and covers(e, x)]
        self.row("JF-punch-control", value(text, "punch") == (0, 0)
                 and value(text, "punch-sync") == (0, 0) and value(text, "unmount") == (0, 0)
                 and data[:2] == sectors and all(at(control, b * 4096, 4096) == bytes(4096) for b in blocks)
                 and check.returncode == 0 and all(e[3] == 0 for e in events),
                 "a healthy write-through punch over two allocated blocks zeroes both in order; fsck clean")
        name = "JF-punch-EIO"
        disk = self.image(name)
        cfg = self.out / (name + ".cfg")
        cfg.write_text('[inject-error]\nevent = "write_aio"\niotype = "write"\n'
                       f'sector = "{sectors[0]}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot(name, disk, "punch-error", cfg=cfg)
        fault_ok = self.fault(name, disk, "write", sectors[0], "data-overwrite")
        events = self.requests(name)
        failed = [i for i, e in enumerate(events) if e[3] != 0]
        later = bool(failed) and any(e[0] == "write" for e in events[failed[0] + 1:])
        after = value(text, "punch-after")
        self.row(name, fault_ok and value(text, "punch") == (-1, 5)
                 and after is not None and after[0] == -1 and value(text, "punch-sync") == (-1, 5)
                 and not later and at(disk, blocks[1] * 4096, 4096) == b"A" * 4096,
                 "a failed first punched block fails fallocate with EIO; nothing, the second block included, "
                 "is written after it, and a later punch fails")
        opened, at_eof, empty = (value(text, k) for k in ("punch-empty-open", "punch-at-eof", "punch-empty"))
        self.row("JF-punch-failed-bounds", fault_ok and opened is not None and opened[0] >= 0
                 and at_eof is not None and at_eof[0] == -1 and empty is not None and empty[0] == -1,
                 "on the failed volume, a punch at the end of the file and one of an empty file are refused too")

    def punch_map(self):
        control = self.image("punchmap-control")
        blocks = file_blocks(control, b"two")
        if len(blocks) != 2:
            raise RuntimeError("the mapped punch fixture is not two blocks")
        sectors = [b * 8 for b in blocks]

        def flag(text, name):
            m = re.search(r"^JF " + re.escape(name) + r"=(\d+)$", text, re.M)
            return m is not None and m[1] == "1"

        text = self.boot("punchmap-control", control, "punchmap-control")
        events = self.requests("punchmap-control")
        check = process(["e2fsck", "-fn", str(control)], capture_output=True, text=True)
        (self.out / "punchmap-control.fsck.txt").write_text(check.stdout + check.stderr)
        self.row("JF-punch-map-control", flag(text, "punchmap-cached") and value(text, "punchmap-punch") == (0, 0)
                 and value(text, "punchmap-read") == (8192, 0)
                 and all(flag(text, "punchmap-" + k) for k in ("read-first-zero", "map-first-zero",
                                                                "read-second-zero", "coherent"))
                 and value(text, "punchmap-sync") == (0, 0) and value(text, "unmount") == (0, 0)
                 and all(at(control, b * 4096, 4096) == bytes(4096) for b in blocks)
                 and check.returncode == 0 and all(e[3] == 0 for e in events),
                 "a healthy punch of two mapped, page-cached blocks reads back zeros through read and the mapping; fsck clean")
        name = "JF-punch-map-EIO"
        disk = self.image(name)
        cfg = self.out / (name + ".cfg")
        cfg.write_text('[inject-error]\nevent = "write_aio"\niotype = "write"\n'
                       f'sector = "{sectors[1]}"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot(name, disk, "punchmap-error", cfg=cfg)
        fault_ok = self.fault(name, disk, "write", sectors[1], "data-overwrite")
        events = self.requests(name)
        failed = [i for i, e in enumerate(events) if e[3] != 0]
        first = bool(failed) and any(wrote(e, sectors[0]) for e in events[:failed[0]])
        self.row(name, fault_ok and first and flag(text, "punchmap-cached")
                 and value(text, "punchmap-punch") == (-1, 5) and value(text, "punchmap-read") == (8192, 0)
                 and all(flag(text, "punchmap-" + k) for k in ("read-first-zero", "map-first-zero",
                                                                "read-second-zero", "coherent"))
                 and at(disk, blocks[0] * 4096, 4096) == bytes(4096) and at(disk, blocks[1] * 4096, 4096) == b"A" * 4096,
                 "a punch whose second block fails after the first reached the disk answers EIO; the page cache "
                 "then matches the block cache: zeros through read and the mapping where the punch zeroed")

    def otrunc(self):
        control = self.image("otrunc-control")
        bb, _ = geometry(control)
        text = self.boot("otrunc-control", control, "otrunc-control")
        events = self.requests("otrunc-control")
        check = process(["e2fsck", "-fn", str(control)], capture_output=True, text=True)
        (self.out / "otrunc-control.fsck.txt").write_text(check.stdout + check.stderr)
        # Boot and mount read the bitmap's block too; the truncate's read is the
        # first after the mount's mounted-state write. Measure its read ordinal.
        mounted = [i for i, e in enumerate(events) if e[0] == "write" and covers(e, 0)]
        bitmap = [i for i, e in enumerate(events) if e[0] == "read" and e[1] == bb * 8
                  and mounted and i > mounted[0]]
        opened = value(text, "otrunc-open")
        ok = (opened is not None and opened[0] >= 0
              and value(text, "otrunc-fsync") == (0, 0) and value(text, "unmount") == (0, 0)
              and bool(bitmap) and file_blocks(control, b"old") == []
              and check.returncode == 0 and all(e[3] == 0 for e in events))
        self.row("JF-otrunc-control", ok,
                 "a healthy O_TRUNC open frees the file's block, reading the bitmap after the mount; fsck clean")
        name = "JF-otrunc-EIO"
        if not ok:
            self.row(name, False, "needs its healthy control's measured read")
            return
        ordinal = sum(1 for e in events[:bitmap[0] + 1] if e[0] == "read")
        disk = self.image(name)
        cfg = self.out / (name + ".cfg")
        cfg.write_text(access_error_rule("read", ordinal, bb * 8))
        text = self.boot(name, disk, "otrunc-error", cfg=cfg)
        fault_ok = self.fault(name, disk, "read", bb * 8, "otrunc-bitmap")
        events = self.requests(name)
        failed = [i for i, e in enumerate(events) if e[3] != 0]
        later = bool(failed) and any(e[0] == "write" for e in events[failed[0] + 1:])
        create = value(text, "otrunc-create-after")
        self.row(name, fault_ok and value(text, "mount") == (0, 0) and value(text, "otrunc-open") == (-1, 5)
                 and value(text, "otrunc-syncfs-after") == (-1, 5) and create is not None and create[0] == -1
                 and not later,
                 "an O_TRUNC open whose truncate meets a device error answers EIO, no descriptor; nothing is written after")

    def remount_barrier(self):
        name = "JF-remount-barrier-EIO"
        disk = self.image(name)
        length = disk.stat().st_size
        # Prime the backend outside the filesystem, as the pre-mount row does,
        # so the remount's qualification flush reaches blkdebug.
        with disk.open("r+b") as f:
            f.truncate(length + 4096)
        cfg = self.out / (name + ".cfg")
        cfg.write_text('[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "off"\n')
        text = self.boot(name, disk, "rw-barrier-error", cfg=cfg)
        fault_ok = self.fault(name, disk, "flush", None, "remount-barrier")
        events = self.requests(name)
        failed = [i for i, e in enumerate(events) if e[3] != 0]
        limit = length // 512
        fs_writes = [i for i, e in enumerate(events) if e[0] == "write" and e[1] < limit]
        requalified = [i for i, e in enumerate(events) if e[0] == "flush" and e[3] == 0 and failed and i > failed[0]]
        check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
        created = value(text, "barrier-create-after")
        excl = value(text, "barrier-excl-after")
        fresh = value(text, "barrier-create-new")
        self.row(name, fault_ok and value(text, "prime-write") == (4096, 0) and value(text, "mount") == (0, 0)
                 and value(text, "barrier-remount") == (-1, 5) and "flush barrier" in text
                 and created is not None and created[0] == -1
                 and value(text, "barrier-unmount") == (0, 0) and excl is not None and excl[0] >= 0
                 and value(text, "barrier-mount-new") == (0, 0) and fresh is not None and fresh[0] >= 0
                 and value(text, "barrier-fsync-new") == (0, 0) and value(text, "barrier-unmount-new") == (0, 0)
                 and bool(fs_writes) and bool(requalified) and fs_writes[0] > requalified[0]
                 and check.returncode == 0,
                 "a writable remount's failed qualification barrier writes nothing and leaves the volume read-only "
                 "and releasable; the next mount writes only after its own barrier; fsck clean")

    def plain(self):
        disk = self.out / "plain-no-flush.img"
        with disk.open("wb") as f:
            f.truncate(64 * 1024 * 1024)
        run(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", disk])
        text = self.boot("plain-no-flush", disk, "plain-control", extra=[
            "-global", "virtio-blk-pci.config-wce=off", "-global", "virtio-blk-pci.write-cache=off"])
        check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (self.out / "plain-no-flush.fsck.txt").write_text(check.stdout + check.stderr)
        self.row("JF-plain-no-flush-compatibility", value(text, "mount") == (0, 0)
                 and value(text, "fsync") == (0, 0) and value(text, "unmount") == (0, 0)
                 and check.returncode == 0,
                 "plain ext2 retains its existing no-flush behavior; no durability is inferred")
        self.row("JF-plain-no-flush-warning", "no flush barrier; sync is not a durability guarantee" in text,
                 "the plain volume's mount line names the absent barrier")

    def exhaustion(self):
        disk = self.image("guard-exhaustion")
        work = self.out / "guard-exhaustion"
        work.mkdir()
        iso = work / "boot.iso"
        run([self.root / "tools/mkimage", self.a.guard_kernel, iso])
        serial = work / "serial.txt"
        run([self.root / "tools/qemu-halt", "--firmware", self.a.firmware,
             "--serial", serial, "--timeout", "120", "--elf", self.a.guard_kernel,
             "--marker", "JG DONE|PANIC .*", "--qemu", "-m", "--qemu", "512M",
             "--qemu", "-drive", "--qemu", f"file={disk},if=none,id=d0,format=raw",
             "--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d0", iso])
        text = serial.read_text(errors="replace").replace("\r", "")
        self.row("JF-guard-exhaustion", all("JG " + item + "=1" in text
                 for item in ("exhausted", "truncate-EIO", "read-only", "sync-EIO"))
                 and "aborted" in text,
                 "real frame exhaustion aborts before a block loses its reuse guard; the truncate answers EIO")
        recovered = self.boot("guard-exhaustion-recover", disk, "reuse-recover")
        check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (work / "after.fsck.txt").write_text(check.stdout + check.stderr)
        self.row("JF-guard-exhaustion-replay", "JF old-bytes=1" in recovered
                 and value(recovered, "unmount") == (0, 0) and check.returncode == 0,
                 "power cut after abort keeps the old committed file and a clean filesystem")

    def large(self):
        fixture = self.out / "large-volume"
        run(["python3", "-I", self.root / "tests/mpx6-journal.d/large-fixture.py", fixture])
        facts = (fixture / "facts.txt").read_text()
        high = int(re.search(r"old_block=(\d+)", facts)[1])
        group = int(re.search(r"old_group=(\d+)", facts)[1])
        disk = fixture / "full.img"
        committed_disk = fixture / "after-commit.img"
        run(["cp", "--reflink=auto", "--sparse=always", disk, committed_disk])
        _, journal = geometry(disk)
        text = self.boot("large-reuse", disk, "reuse")
        start = struct.unpack(">I", at(disk, journal * 4096 + 28, 4))[0]
        before = at(disk, high * 4096, 4096)
        recovered = self.boot("large-recover", disk, "reuse-recover")
        check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
        (fixture / "after.fsck.txt").write_text(check.stdout + check.stderr)
        self.row("JF-large-reuse", group > 511 and value(text, "unlink-old") == (0, 0)
                 and value(text, "reuse-write") == (-1, 28) and start == 0
                 and "JF pressure-bytes=16777216" in text and before == b"A" * 4096
                 and "JF old-bytes=1" in recovered and value(recovered, "unmount") == (0, 0)
                 and check.returncode == 0,
                 f"group {group}: freed block not reused before commit; cut/reboot keeps old bytes and clean fsck")
        text = self.boot("large-reuse-committed", committed_disk, "reuse-commit")
        start = struct.unpack(">I", at(committed_disk, journal * 4096 + 28, 4))[0]
        reused = at(committed_disk, high * 4096, 4096)
        recovered = self.boot("large-committed-recover", committed_disk, "recover-reuse")
        check = process(["e2fsck", "-fn", committed_disk], capture_output=True, text=True)
        (fixture / "after-commit.fsck.txt").write_text(check.stdout + check.stderr)
        self.row("JF-large-reuse-after-commit", group > 511 and value(text, "unlink-old") == (0, 0)
                 and value(text, "free-fsync") == (0, 0) and value(text, "reuse-write") == (4096, 0)
                 and value(text, "reuse-fsync") == (0, 0) and start != 0 and reused == b"N" * 4096
                 and "JF recovered-bytes=1" in recovered and value(recovered, "old-after") == (-1, 2)
                 and value(recovered, "unmount") == (0, 0) and check.returncode == 0,
                 f"group {group}: commit releases reuse guard; a cut after the new commit preserves new bytes and clean fsck")

    def main(self):
        if self.a.only == "boundaries":
            self.incomplete()
            self.no_flush_boundaries()
            if self.a.large:
                self.large()
            return 1 if self.failed else 0
        if self.a.only == "large":
            self.large()
            return 1 if self.failed else 0
        if self.a.only == "no-flush":
            self.no_flush()
            return 1 if self.failed else 0
        if self.a.only == "plain":
            self.plain()
            return 1 if self.failed else 0
        if self.a.only == "start":
            self.start_range()
            return 1 if self.failed else 0
        if self.a.only == "proof":
            self.proof()
            return 1 if self.failed else 0
        if self.a.only == "split":
            self.split()
            self.kept()
            if self.a.words:
                # a test kernel (tools/build-kernel --test-words) that looks at every tree block its writer takes as checked
                said = [f.read_text(errors="replace") for f in sorted(self.out.glob("*/serial.txt"))]
                on = sum("testwords: " + self.a.words + " (a test kernel)" in t for t in said)
                looked, wrong = (sum(w in t for t in said) for w in ("walkcheck looks ", "walkcheck MISMATCH"))
                self.row("XF-" + self.a.words.replace("pax.", ""), bool(said) and on == len(said) and looked > 0 and wrong == 0,
                         f"{on} of {len(said)} boots had the word, {looked} took a tree block as checked and looked at it whole, {wrong} found a wrong entry")
            return 1 if self.failed else 0
        if self.a.only == "home":
            # pax#901's plant controls: a failed write to the log, to a checkpoint's home, and to a committed home
            # the cache's eviction makes (JF-cache-EIO), each on its own volume as below.
            self.eio("JF-log-EIO", "write-error", "log")
            self.eio("JF-checkpoint-EIO", "checkpoint", "home")
            self.eio("JF-cache-EIO", "cache-error", "home")
            return 1 if self.failed else 0
        if self.a.only == "otrunc":
            self.otrunc()
            return 1 if self.failed else 0
        if self.a.only == "late":
            self.late()
            self.overwrite()
            self.punch()
            self.punch_map()
            self.otrunc()
            self.remount_barrier()
            if self.a.guard_kernel:
                self.exhaustion()
            return 1 if self.failed else 0
        self.plain()
        for name, features in (("JF-control", 0), ("JF-revoke-control", 1)):
            disk = self.image(name)
            _, journal = geometry(disk)
            put(disk, journal * 4096 + 40, struct.pack(">I", features))
            text = self.boot(name, disk, "control")
            check = process(["e2fsck", "-fn", str(disk)], capture_output=True, text=True)
            (self.out / (name + ".fsck.txt")).write_text(check.stdout + check.stderr)
            self.row(name, value(text, "mount") == (0, 0) and value(text, "fsync") == (0, 0)
                     and value(text, "unmount") == (0, 0) and check.returncode == 0,
                     "compatible journal writes, unmounts and checks clean")
        self.refusal("JF-compatible", 36, struct.pack(">I", 1), words="compatible features")
        self.refusal("JF-ro-compatible", 44, struct.pack(">I", 1), words="read-only-compatible features")
        self.refusal("JF-incompatible", 40, struct.pack(">I", 0x80000000), words="incompatible features")
        self.refusal("JF-uuid", 48, bytes(16), words="journal UUID")
        self.refusal("JF-persistent-error", 32, struct.pack(">I", 5), words="journal records an error")
        self.refusal("JF-v1", 4, struct.pack(">I", 3), words="journal version")
        self.refusal("JF-users", 64, struct.pack(">I", 2), words="not private to one filesystem")
        self.refusal("JF-external-uuid", 0xd0, b"X" * 16, words="external journal UUID", filesystem=True)
        self.refusal("JF-external-device", 0xe4, struct.pack("<I", 1), words="external journal device", filesystem=True)
        self.start_range()
        self.proof()
        self.no_flush()
        self.mount_barrier()
        self.mount_state("write")
        self.mount_state("flush")
        self.eio("JF-log-EIO", "write-error", "log")
        # blkdebug counts backing flushes, not virtio requests. QEMU elides
        # the pristine qualification flush; the row verifies the actual
        # failed request and its position relative to log/commit/home writes.
        self.eio("JF-precommit-flush-EIO", "write-error", "flush-2")
        self.eio("JF-checkpoint-EIO", "checkpoint", "home")
        self.eio("JF-checkpoint-flush-EIO", "checkpoint-barrier", "flush-4")
        self.eio("JF-cache-EIO", "cache-error", "home")
        self.incomplete()
        self.no_flush_boundaries()
        self.late()
        self.overwrite()
        self.punch()
        self.punch_map()
        self.otrunc()
        self.remount_barrier()
        self.split()
        self.kept()
        if self.a.guard_kernel:
            self.exhaustion()
        if self.a.large:
            self.large()
        return 1 if self.failed else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", type=Path, required=True)
    p.add_argument("--guard-kernel", type=Path)
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("--large", action="store_true")
    p.add_argument("--words", default="", help="with --only split: a test word for every boot")
    p.add_argument("--only", choices=("large", "plain", "no-flush", "boundaries", "late", "start", "proof", "split",
                                      "home", "otrunc"))
    p.add_argument("out", type=Path)
    args = p.parse_args()
    try:
        raise SystemExit(Rows(args).main())
    except Exception as exc:
        print("FAIL JF-infrastructure " + str(exc), flush=True)
        raise SystemExit(2)
