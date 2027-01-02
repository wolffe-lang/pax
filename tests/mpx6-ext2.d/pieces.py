#!/usr/bin/env python3
"""pieces.py: the FP rows: what a copy costs when the volume's free space lies in pieces.

    pieces.py run REPO WORK [ROW...]   every row, or those named; exit 1 when a row fails, 2 when a tool or a guest did not run
    pieces.py images REPO WORK [ROW...]  the rows' disks made and looked at, as `run` makes them, and no guest: is the free space as the row says?
    pieces.py selftest                 the judge on lines made up here, each planted fault seen

Each row is one boot of tests/mpx6-ext2.d/pieces.c on an ext4 volume whose free space is cut into pieces of P blocks, one used
block between two, and no longer run anywhere (`in_pieces`; dumpe2fs is asked). The disk has no limit. PAX mounts it from
its fstab: a volume a program mounts itself on a system without one is written through, each block awaited alone, and says
nothing about an installed system. The kernel's last line must say write-back.

  FP-cost-P-V        4 MiB into pieces of 1, 8 and 64 blocks, on a volume of V MiB (384, and 768: twice the bitmaps). Wanted:
                     the copy whole and equal, e2fsck -fn clean, at most PER_BLOCK lookups in the block cache for each block
                     copied and PER_GROUP for each group, and all of it within LIMIT_S seconds. The first is the point: what
                     a block costs must not grow with the volume. The second is a wide margin, for a copy that hangs.
                     The source lies in a row on the disk: at most one read for PER_REQUEST of its blocks.
                     None of them is read in place, which holds the kernel lock while the disk works. Into pieces of 64
                     the copy's blocks do too: at most one write for PER_REQUEST of them, and SPARE more.
                     A run of blocks is given to the file in one step of the journal: where there are 8 free ones in a row and more (P
                     0: the free space whole), at most one change in the cache of a block that is dirty already for each
                     block copied. Six, when each block was a step of its own.
  FP-cost-P-V-write-K  the file written from memory by write(2), K KiB in each call. With 4 a call is one block: told, not bound.
  FP-full-64-384     the free space is 5 pieces of 64 blocks and 100 more, for 1,024. Wanted: as many bytes as there is room for,
                     then ENOSPC; the copy the source's first bytes, no block free, e2fsck -fn clean. Also with 1 MiB a call.
  FP-last-64-384-write-4096  the same with 4 pieces and the 100 blocks, in one call. The file's fifth piece needs a block for its tree, and the
                     call wants all that is left: one of those blocks must go to the tree, and the rest to the file. Wanted: as above.
  FP-over-64-384     a file of 4 MiB in pieces of 64, every byte another than the source's, written over by calls of 1,047,576 bytes, which
                     begin and end inside blocks. Wanted: the source's bytes everywhere, e2fsck -fn clean.
  FP-badw-64-384     the disk refuses the 11th block of every free piece, always. Wanted: fsync answers EIO, and what the
                     volume holds of the copy once its journal is replayed is the source's, byte for byte.
  FP-cost-P-V-ahci   the same on an AHCI disk, whose driver takes many blocks in one request.
  FP-cost-64-384-q64 the same on a virtio disk whose queue has 64 entries: a request holds 9 blocks there, not 32,
                     so a stretch of 32 takes 4: at most one for SHORT_QUEUE blocks.
  FP-bad-64-384*     the read of the source's block BAD fails, always (QEMU's blkdebug), on both kinds of disk. Wanted: every
                     block before it copied and counted, then EIO; the copy holds those blocks and nothing else; e2fsck
                     -fn clean. A request of many blocks fails whole for the one:
                     at most one read for each of its neighbours. Linux's row is told, not judged.
  FP-time-P-M        M MiB (22 and 55): the same, without the bound on lookups or time. MEASURED: the times beside Linux's (the
                     rows that end in -linux), and how long another process waited for its getppid.
"""
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

D = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("full_cache", D / "full-cache.py")
cf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cf)
PER_BLOCK, PER_GROUP, LIMIT_S, GUEST_S = 200, 8, 30, 420
SHORT_QUEUE = 6
PER_REQUEST = 8  # blocks a request holds at the least, on the whole, where they lie in a row
PIECES = (1, 8, 64)
PAD = b"\x5a" * 4096  # what every free block of a volume in pieces holds
BAD = 300
# name, who, the piece, the volume's MiB, the file's MiB, the disk
ROWS = [(f"FP-cost-{p}-{v}{t}", "pax", p, v, 4, d) for d, t in (("vda", ""), ("sda", "-ahci")) for v in (384, 768) for p in PIECES]
ROWS += [("FP-cost-64-384-q64", "pax", 64, 384, 4, "vda:64")]
ROWS += [(f"FP-bad-64-384{t}", w, 64, 384, 4, d) for w, d, t in (("pax", "vda", ""), ("pax", "sda", "-ahci"), ("linux", "vda", "-linux"))]
ROWS += [("FP-cost-0-384", "pax", 0, 384, 4, "vda")] + [(f"FP-cost-{p}-384-write-{k}", "pax", p, 384, 4, "vda") for p in (0, 64) for k in (1024, 4)]
ROWS += [(f"FP-{what}-64-384{k}{t}", w, 64, 384, 4, "vda") for what in ("full", "badw") for k in ("", "-write-1024") for w, t in (("pax", ""), ("linux", "-linux"))]
ROWS += [(f"FP-over-64-384{t}", w, 64, 384, 4, "vda") for w, t in (("pax", ""), ("linux", "-linux"))]
ROWS += [(f"FP-last-64-384-write-4096{t}", w, 64, 384, 4, "vda") for w, t in (("pax", ""), ("linux", "-linux"))]
ROWS += [(f"FP-time-{p}-55{k}{t}", w, p, 384, 55, "vda") for p in (0, 64) for k in ("", "-write-1024", "-write-4") for w, t in (("pax", ""), ("linux", "-linux")) if p == 0 or k]
ROWS += [(f"FP-time-{p}-{m}{t}", w, p, 384, m, "vda") for m in (22, 55) for p in PIECES for w, t in (("pax", ""), ("linux", "-linux"))]


def free_runs(out, image):
    """The lengths of the runs of free blocks dumpe2fs lists, group by group."""
    runs = []
    for m in re.finditer(r"^\s+Free blocks: (.*)$", cf.tool(out, "dumpe2fs", image)[1], re.M):
        for part in filter(None, m[1].replace(" ", "").split(",")):
            lo, _, hi = part.partition("-")
            runs.append(int(hi or lo) - int(lo) + 1)
    return runs


def laid(runs, piece, most=None):
    """Whether free space of these runs is in pieces of `piece`: nine blocks of ten in runs no longer, or, of `most` pieces, all but one there
    (the pad's own tree takes a block or two of the last), and nowhere a run of 128."""
    if max(runs) >= 128:
        return False
    if most is None:
        return sum(r for r in runs if r <= piece) * 10 >= sum(runs) * 9
    return sum(1 for r in runs if piece // 2 < r <= piece) >= most - 1


def in_pieces(out, image, piece, most=None):
    """The free space cut into pieces of `piece` blocks (`most` of them at most): a file over all of it but 100 blocks, holes punched in it."""
    n = sum(free_runs(out, image)) - 100
    pad = out / "pad"
    with pad.open("wb") as f:
        for k in range(0, n, 256):
            f.write(PAD * min(256, n - k))
    cf.tool(out, "debugfs", "-w", "-R", f"write {pad} pad", image)
    pad.unlink()
    cmds = out / "punch"
    cmds.write_text("".join(f"punch pad {k} {k + piece - 1}\n" for k in list(range(0, n - piece, piece + 1))[:most]))
    cf.tool(out, "debugfs", "-w", "-f", cmds, image)
    cf.tool(out, "e2fsck", "-fn", image)
    runs = free_runs(out, image)
    if not laid(runs, piece, most):
        raise cf.ToolError(f"free space not in pieces of {piece}: the longest run {max(runs)}, {sum(runs)} blocks in {len(runs)} runs")
    return sum(runs), len(runs)


def failing(out, image, block):
    """QEMU's name for the image with every read of file /src's block `block` failing."""
    at = int(cf.tool(out, "debugfs", "-R", f"bmap /src {block}", image)[1].split()[-1])
    cfg = out / "blkdebug.cfg"
    cfg.write_text(f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "{at * 8}"\nonce = "off"\nimmediately = "off"\n')
    return f"blkdebug:{cfg}:{image}"


def refusing(out, image, blocks):
    """QEMU's name for the image with every write of each of `blocks` refused."""
    cfg = out / "blkdebug.cfg"
    cfg.write_text("".join(f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nsector = "{b * 8}"\nonce = "off"\nimmediately = "off"\n' for b in blocks))
    return f"blkdebug:{cfg}:{image}"


def boot(repo, work, out, who, image, disk="vda", source=None, queue="", each=""):
    """One guest, ended by us when it says so or after GUEST_S seconds; what it said."""
    out.mkdir()
    serial, cpio = out / "serial", out / "fp.cpio"
    (out / "run").write_text(f"/bin/pieces ext4 {each}".rstrip() + "\n")
    (out / "fstab").write_text(f"/dev/{disk} /mnt ext4 defaults 0 0\n")
    cf.tool(out, repo / "tools/mkinitramfs", cpio, "/mnt/:755", "/dev/:755", f"/bin/pieces={work / 'pieces'}:755", f"/etc/pax-run={out / 'run'}:644",
            f"/etc/fstab={out / 'fstab'}:644")
    drive = ["-drive", f"file={source or image},if=none,id=d0,format=raw,cache=writeback"]
    drive += {"vda": ["-device", "virtio-blk-pci,drive=d0,write-cache=on" + (f",queue-size={queue}" if queue else "")],
              "sda": ["-device", "ahci,id=ah1", "-device", "ide-hd,drive=d0,bus=ah1.0"]}[disk]
    if who == "pax":
        iso = out / "fp.iso"
        cf.tool(out, repo / "tools/mkimage", "--conf", repo / "boot/limine-initramfs.conf", "--add", cpio, "initramfs.cpio", work / "kernel.elf", iso)
        argv = [repo / "tools/qemu-run", "--serial", serial, "--timeout", str(GUEST_S + 30), iso, "--", "-m", "1G", "-smp", "4", *drive]
        ended = r"^PANIC|^halt$"  # the kernel's own counts come after the program's end
    else:
        kernel = os.environ.get("PAX_LINUX_KERNEL", "")
        if not os.access(kernel, os.R_OK):
            raise cf.ToolError("PAX_LINUX_KERNEL names no readable kernel")
        acc = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
        argv = ["qemu-system-x86_64", "-machine", "q35", *acc, "-m", "1G", "-smp", "4", "-display", "none", "-monitor", "none", "-serial",
                f"file:{serial}", "-no-reboot", "-nic", "none", "-kernel", kernel, "-initrd", cpio, "-append",
                "console=ttyS0 quiet loglevel=4 panic=-1 rdinit=/bin/pieces -- ext4" + (f" {each}" if each else ""), *drive]
        ended = r"^FP end$"

    def said():
        return serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
    with (out / "qemu.log").open("wb") as log:
        q = subprocess.Popen([*map(str, argv)], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        end = time.monotonic() + GUEST_S
        while q.poll() is None and time.monotonic() < end and not re.search(ended, said(), re.M):
            time.sleep(0.05)
        if q.poll() is None:
            q.terminate()  # our own QEMU, or our runner, which ends its one QEMU on TERM
            q.wait(timeout=30)
    text = said()
    if "FP " not in text:
        raise cf.ToolError(f"{out.parent.name}: the program never ran: {text[-600:]} {(out / 'qemu.log').read_text(errors='replace')[-300:]}")
    return text


def judge(text, blocks, fsck, groups, pax=True, piece=1, disk="vda", per=PER_REQUEST, runs=False):
    """What is wrong with a copy; `runs`: its blocks lie in rows; `per` blocks a request at the least; `groups` 0 when its cost is not asked."""
    m = re.search(r"^FP copied errno=(\d+) bytes=(\d+) of=(\d+) calls=\d+ fsync=(\d+) copy-ms=(\d+) fsync-ms=(\d+) ", text, re.M)
    if not m:
        at = re.findall(r"^FP at (\d+) s: (\d+) bytes$", text, re.M)
        return [f"the copy never ended: {at[-1][1]} of {blocks * 4096} bytes after {at[-1][0]} s" if at else "the copy never ended"]
    out = []
    if m[1] != "0" or m[4] != "0":
        out.append(f"errno {m[1]} after {m[2]} of {m[3]} bytes, fsync {m[4]}")
    elif m[2] != m[3] or int(m[3]) != blocks * 4096:
        out.append(f"{m[2]} of {m[3]} bytes copied")
    if not re.search(r"^FP compare equal$", text, re.M):
        out.append("the copy is not equal")
    if not re.search(r"^FP umount errno=0$", text, re.M):
        out.append("no clean end")
    if fsck:
        out.append(f"e2fsck -fn exit {fsck}")
    if pax and not re.search(rf"^block: {disk}: .*, policy write-back$", text, re.M):
        out.append("the volume was not written back")
    if groups:
        n, most = lookups(text), blocks * PER_BLOCK + groups * PER_GROUP
        if n is None:
            out.append("no count of lookups")
        elif n > most:
            out.append(f"{n} lookups in the cache for {blocks} blocks (at most {most})")
        reads, here, writes = requests(text, disk)
        if here:
            out.append(f"{here} reads awaited in place, under the kernel lock")
        if reads is None or reads > blocks // per:
            out.append(f"{reads} reads for the {blocks} blocks of the source (at most {blocks // per})")
        if piece >= 4 * PER_REQUEST and (writes is None or writes > blocks // per + SPARE):
            out.append(f"{writes} writes for {blocks} blocks in pieces of {piece} (at most {blocks // per + SPARE})")
        again = re.search(rf"^block: {disk}: .*?, (\d+) written again while dirty", text, re.M)
        if runs and (not again or int(again[1]) > blocks):
            out.append(f"{again[1] if again else 'no count of'} changes of blocks dirty already, for {blocks} blocks (at most one each)")
        if int(m[5]) + int(m[6]) > LIMIT_S * 1000:
            out.append(f"{int(m[5]) + int(m[6])} ms (at most {LIMIT_S} s)")
    return out


def judge_full(text, fsck, copy, source, free):
    """What is wrong with a copy the volume has no room for; `copy` what the volume holds of it, `free` the blocks it has left."""
    m = re.search(r"^FP copied errno=(\d+) bytes=(\d+) of=\d+ calls=\d+ fsync=(\d+) ", text, re.M)
    if not m:
        return ["the copy never ended"]
    out = []
    if (m[1], m[3]) != ("28", "0"):
        out.append(f"errno {m[1]} (ENOSPC is 28), fsync {m[3]}")
    if int(m[2]) == 0 or int(m[2]) % 4096 or len(copy) != int(m[2]) or copy != source[:len(copy)]:
        out.append(f"{m[2]} bytes answered, {len(copy)} on the volume, {'as' if copy == source[:len(copy)] else 'not as'} the source's")
    if free:
        out.append(f"{free} blocks are free")
    return out + ([f"e2fsck -fn exit {fsck}"] if fsck else [])


def judge_badw(text, copy, source):
    """What is wrong with a copy whose disk refuses one of its blocks; `copy` what the volume holds of it after the replay."""
    m = re.search(r"^FP copied errno=(\d+) bytes=(\d+) of=\d+ calls=\d+ fsync=(\d+) ", text, re.M)
    if not m:
        return ["the copy never ended"]
    out = [] if m[3] == "5" or m[1] == "5" else [f"errno {m[1]}, fsync {m[3]}: nobody was told (EIO is 5)"]
    ks = [k for k in range((len(copy) + 4095) // 4096) if copy[k * 4096:(k + 1) * 4096] != source[k * 4096:(k + 1) * 4096]]
    pad, zero = [k for k in ks if copy[k * 4096:(k + 1) * 4096] == PAD], [k for k in ks if not copy[k * 4096:(k + 1) * 4096].strip(b"\0")]
    if ks:
        out.append(f"{len(ks)} of {len(copy) // 4096} blocks are not the source's: {len(pad)} the pad's, {len(zero)} zeros, the first {ks[0]}")
    return out


def judge_bad(text, fsck, copy, source, disk="vda"):
    """What is wrong with a copy whose source has a block that cannot be read; `copy` what the volume holds of it."""
    m = re.search(r"^FP copied errno=(\d+) bytes=(\d+) of=\d+ calls=\d+ fsync=(\d+) ", text, re.M)
    if not m:
        return ["the copy never ended"]
    out = []
    if (m[1], m[3]) != ("5", "0"):
        out.append(f"errno {m[1]} (EIO is 5), fsync {m[3]}")
    if int(m[2]) != BAD * 4096:
        out.append(f"{m[2]} bytes copied before the block that cannot be read (wanted {BAD * 4096})")
    if copy != source[:BAD * 4096]:
        out.append(f"the copy's {len(copy)} bytes are not the source's up to that block")
    if not re.search(r"^FP umount errno=0$", text, re.M):
        out.append("no clean end")
    reads = requests(text, disk)[0]
    most = BAD // 32 + 32 + 2 * 3  # the stretches before it, its own block by block, and three goes at it in each of two calls
    if reads is None or reads > most:
        out.append(f"{reads} reads (at most {most})")
    return out + ([f"e2fsck -fn exit {fsck}"] if fsck else [])


SPARE = 64  # writes that are not the copy's data: the journal, the metadata, the superblock


def requests(text, disk):
    """(the reads of file data the copy made, those of them made in place, all writes from boot to halt)."""
    c = [re.search(rf"^FP {w} io-reads .*?\bdata (\d+) run (\d+) queue (\d+)", text, re.M) for w in ("before", "after")]
    n = [int(b) - int(a) for a, b in zip(c[0].groups(), c[1].groups())] if all(c) else None
    w = re.search(rf"^block: {disk}: \d+ reads .*?, (\d+) writes ", text, re.M)
    return sum(n) if n else None, n[0] if n else None, int(w[1]) if w else None


def lookups(text):
    c = [re.search(rf"^FP {w} io-cache.*?\bhits (\d+) misses (\d+)", text, re.M) for w in ("before", "after")]
    return int(c[1][1]) + int(c[1][2]) - int(c[0][1]) - int(c[0][2]) if all(c) else None


def make_image(work, name, piece, mib, size):
    """The row's directory and disk: (both, its free blocks, in how many runs, the blocks the disk is to refuse)."""
    out = work / "fp" / name
    shutil.rmtree(out, ignore_errors=True)
    (out / "tree").mkdir(parents=True)
    (out / "tree/src").write_bytes(cf.source(size << 20))
    image = out / "disk.img"
    cf.tool(out, "mke2fs", "-q", "-F", "-t", "ext4", "-b", 4096, "-I", 256, "-O", cf.PROFILE, "-J", "size=16", "-E",
            "lazy_itable_init=0,lazy_journal_init=0", "-d", out / "tree", image, f"{mib}M")
    most, badw = {"FP-full": 5, "FP-last": 4}.get(name[:7]), name.startswith("FP-badw")
    free, runs = in_pieces(out, image, piece, most) if piece else (sum(free_runs(out, image)), len(free_runs(out, image)))
    tenth = [int(lo) + 10 for line in re.findall(r"^\s+Free blocks: (.*)$", cf.tool(out, "dumpe2fs", image)[1], re.M)
             for lo, hi in re.findall(r"(\d+)-(\d+)", line) if int(hi) - int(lo) >= 10] if badw else []
    if badw and len(tenth) < 64:
        raise cf.ToolError(f"{name}: only {len(tenth)} blocks to refuse")
    return out, image, free, runs, tenth


def images(work, named):
    """Every row's disk (or those named) made, looked at and thrown away."""
    work, broken = Path(work).resolve(), 0
    for name, _who, piece, mib, size, _on in [r for r in ROWS if not named or r[0] in named]:
        try:
            out, image, free, runs, tenth = make_image(work, name, piece, mib, size)
            longest = max(free_runs(out, image))
            print(f"PASS FP-image {name}: {free} blocks free in {runs} runs, the longest {longest}, {len(tenth)} to be refused; e2fsck clean", flush=True)
            shutil.rmtree(out)
        except cf.ToolError as e:
            broken += 1
            print(f"FAIL FP-image {name}: {e}", flush=True)
    print(f"FP-IMAGES broken={broken}", flush=True)
    return 1 if broken else 0


def run_row(repo, work, name, who, piece, mib, size, on):
    on, _, queue = on.partition(":")
    full, badw, bad = (name.startswith(w) for w in (("FP-full", "FP-last"), "FP-badw", "FP-bad-"))
    call = re.search(r"-write-(\d+)", name)
    each = str(int(call[1]) * 1024) if call else "1047576 over" if name.startswith("FP-over") else ""
    out, image, free, runs, tenth = make_image(work, name, piece, mib, size)
    text = boot(repo, work, out / "guest", who, image, on, failing(out, image, BAD) if bad else refusing(out, image, tenth) if badw else None, queue, each)
    (work / "results" / f"{name}.serial.txt").write_text(text)
    cf.tool(out, "e2fsck", "-fy", "-E", "journal_only", image, ok=None)  # a guest we had to end left a journal to replay
    rc, fsck = cf.tool(out, "e2fsck", "-fn", image, ok=None)
    (work / "results" / f"{name}.e2fsck.txt").write_text(fsck)
    stat = cf.tool(out, "debugfs", "-R", "stat /out", image)[1]
    (work / "results" / f"{name}.stat.txt").write_text(stat)
    parts = len(re.findall(r"(?<!ETB)\(\d+(?:-\d+)?\):", stat.split("EXTENTS:")[-1]))
    cost = name.startswith("FP-cost")
    why = judge(text, size * 256, rc, (mib + 127) // 128 if cost else 0, who == "pax", piece, on, SHORT_QUEUE if queue else PER_REQUEST,
                (piece == 0 or piece >= 8) and (not call or int(call[1]) > 4))
    if full or badw:
        cf.tool(out, "debugfs", "-R", f"dump /out {out / 'out'}", image)
        got = (out / "out").read_bytes() if (out / "out").exists() else b""
        why = judge_full(text, rc, got, cf.source(size << 20), sum(free_runs(out, image))) if full else judge_badw(text, got, cf.source(size << 20))
        if who == "linux":
            print(f"NOTE {name} judged as PAX's row it would say: {'; '.join(why) or 'nothing'}", flush=True)
            why = []
    if bad:
        cf.tool(out, "debugfs", "-R", f"dump /out {out / 'out'}", image)
        why = judge_bad(text, rc, (out / "out").read_bytes() if (out / "out").exists() else b"", cf.source(size << 20), on)
        if who == "linux":
            print(f"NOTE {name} judged as PAX's row it would say: {'; '.join(why) or 'nothing'}", flush=True)
            why = []
    said = re.search(r"^FP copied (.*)$", text, re.M)
    commits = re.search(rf"^journal: {on}: (\d+) commits", text, re.M)
    disk = re.search(rf"^block: {on}: .*?, (\d+) writes .*?, (\d+) flushes", text, re.M)
    print(f"NOTE {name} {free} blocks free in {runs} pieces; {said[1] if said else 'no end'}; lookups={lookups(text)} pieces-of-the-copy={parts} "
          f"commits={commits[1] if commits else '-'} writes={disk[1] if disk else '-'} flushes={disk[2] if disk else '-'}", flush=True)
    word = "FAIL" if why else "CONTROL" if who == "linux" else "PASS" if cost or bad or full or badw or name.startswith("FP-over") else "MEASURED"
    print(f"{word} {name}: {'; '.join(why) or ('told in the note above' if who == 'linux' and (bad or full or badw) else 'every block before the bad one, then EIO, and clean' if bad else 'as many bytes as there was room for, and clean' if full else 'the caller told, and only bytes of the source' if badw else 'whole, equal and clean')}", flush=True)
    shutil.rmtree(out)
    return not why


def run(repo, work, named):
    pick = [r for r in ROWS if not named or r[0] in named]
    if named and len(pick) != len(named):
        raise cf.ToolError(f"no such row among {named}")
    repo, work = Path(repo).resolve(), Path(work).resolve()
    (work / "results").mkdir(exist_ok=True)
    ok, broken = True, 0
    for row in pick:
        try:
            ok &= run_row(repo, work, *row)
        except cf.ToolError as e:
            broken += 1
            print(f"FP-ERROR {row[0]}: {e}", flush=True)
    print(f"FP-COMPLETE rows={len(pick)} broken={broken}", flush=True)
    return 2 if broken else 0 if ok else 1


def selftest():
    good = ("FP before io-reads meta 6 data 0 run 0 queue 0 journal 1\nFP after io-reads meta 9 data 0 run 0 queue 40 journal 1\nFP before io-cache hits 100 misses 5 ready 0\nFP after io-cache hits 90100 misses 9 ready 0\n"
            "FP copied errno=0 bytes=4194304 of=4194304 calls=1 fsync=0 copy-ms=900 fsync-ms=20 asked=9 late=0 longest-ms=1.0\n"
            "FP compare equal\nFP umount errno=0\nFP end\nblock: vda: 9 reads (72 sectors), 90 writes (9000 sectors), 700 written again while dirty, 0 dirty, policy write-back\n")
    assert judge(good, 1024, 0, 3) == [] and lookups(good) == 90004
    for old, new in (("errno=0 bytes=4", "errno=5 bytes=4"), ("fsync=0", "fsync=5"), ("bytes=4194304", "bytes=4096"),
                     ("compare equal", "compare DIFFERENT"), ("umount errno=0", "umount errno=16"), ("hits 90100", "hits 107090100"),
                     ("FP after io-cache", "FP afte io-cache"), ("queue 40", "queue 1024"), ("data 0 run 0 queue 40", "data 1 run 0 queue 40"), ("copy-ms=900", "copy-ms=30000"), ("policy write-back", "policy write-through"), ("FP copied", "FP at 3 s: 4096 bytes\nFP copie")):
        assert old in good and len(judge(good.replace(old, new), 1024, 0, 3)) == 1, old
    assert judge(good, 1024, 0, 3, piece=64) == [] and judge(good.replace(": vda:", ": sda:"), 1024, 0, 3, disk="sda") == [] and len(judge(good.replace(" 90 writes", " 1047 writes"), 1024, 0, 3, piece=64)) == 1
    assert judge(good.replace(" 90 writes", " 1053 writes"), 1024, 0, 3, piece=1) == []
    assert len(judge(good, 1024, 4, 3)) == 1 and judge(good.replace("hits 90100", "hits 107090100"), 1024, 0, 0) == []
    assert judge(good.replace("queue 40", "queue 135"), 1024, 0, 3, per=SHORT_QUEUE) == [] and len(judge(good.replace("queue 40", "queue 171"), 1024, 0, 3, per=SHORT_QUEUE)) == 1
    src = cf.source(4 << 20)
    assert judge(good, 1024, 0, 3, runs=True) == [] and len(judge(good.replace(" 700 written", " 1025 written"), 1024, 0, 3, runs=True)) == 1 and judge(good.replace(" 700 written", " 1025 written"), 1024, 0, 3) == []
    full = "FP copied errno=28 bytes=1048576 of=4194304 calls=3 fsync=0 copy-ms=9\n"
    assert judge_full(full, 0, src[:1 << 20], src, 0) == [] and judge_full("", 0, b"", src, 0)
    for args in ((full.replace("=28", "=0"), 0, src[:1 << 20], src, 0), (full, 4, src[:1 << 20], src, 0), (full, 0, src[:1 << 19], src, 0), (full, 0, src[:1 << 20], src, 9),
                 (full, 0, src[:(1 << 20) - 4096] + PAD, src, 0), (full.replace("fsync=0", "fsync=5"), 0, src[:1 << 20], src, 0)):
        assert len(judge_full(*args)) == 1, args[0]
    refused = "FP copied errno=0 bytes=4194304 of=4194304 calls=1 fsync=5 copy-ms=9\n"
    assert judge_badw(refused, b"", src) == [] and judge_badw(refused, src, src) == [] and judge_badw("", b"", src)
    for args in ((refused.replace("fsync=5", "fsync=0"), src, src), (refused, src[:40960] + PAD, src), (refused, src[:40960] + bytes(4096), src)):
        assert len(judge_badw(*args)) == 1
    bad = f"FP copied errno=5 bytes={BAD * 4096} of=4194304 calls=2 fsync=0 copy-ms=9\nFP umount errno=0\n"
    bad += "FP before io-reads meta 6 data 0 run 0 queue 0\nFP after io-reads meta 6 data 2 run 0 queue 26\n"
    assert judge_bad(bad, 0, src[:BAD * 4096], src) == [] and judge_bad("", 0, b"", src)
    for old, new in (("errno=5", "errno=0"), (f"={BAD * 4096}", f"={BAD * 4096 - 4096}"), ("fsync=0", "fsync=5"), ("umount errno=0", "umount errno=16")):
        assert len(judge_bad(bad.replace(old, new), 0, src[:BAD * 4096], src)) == 1, old
    assert len(judge_bad(bad.replace("queue 26", "queue 49"), 0, src[:BAD * 4096], src)) == 1
    assert len(judge_bad(bad, 4, src[:BAD * 4096], src)) == 1 and len(judge_bad(bad, 0, src[:BAD * 4096 + 4096], src)) == 1
    assert len(ROWS) == 55 and len({r[0] for r in ROWS}) == 55
    was = [100, 64, 64, 64, 64, 63]  # what the full rows' disk has: 419 blocks in 6 runs, and a check that wanted all 320 refused it, twice
    assert laid(was, 64, 5) and laid([99, 64, 64, 64, 30, 33, 64], 64, 5) and not laid(was, 64) and not laid([164] + was[1:], 64, 5) and not laid([100, 64, 64, 64], 64, 5)
    assert laid([64] * 1339 + [100], 64) and not laid([64] * 1339 + [130], 64)
    print("PASS FP-selftest: the judges, and fifty-five rows")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["selftest"]:
            selftest()
        elif len(sys.argv) >= 4 and sys.argv[1] == "run":
            sys.exit(run(sys.argv[2], sys.argv[3], sys.argv[4:]))
        elif len(sys.argv) >= 4 and sys.argv[1] == "images":
            sys.exit(images(sys.argv[3], sys.argv[4:]))
        else:
            sys.exit(__doc__)
    except cf.ToolError as e:
        print(f"FP-ERROR {e}", flush=True)
        sys.exit(2)
