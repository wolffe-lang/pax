#!/usr/bin/env python3
"""full-cache.py: the CF rows: a disk slower than what writes to it is waited for, never an error.

    full-cache.py run REPO WORK [ROW...]   every row, or those named; exit 1 when a PAX row or a control fails, 2 when
                                           a tool or a guest did not run
    full-cache.py selftest                 the judges on lines made up here, each planted fault seen

Each row is one boot of tests/mpx6-ext2.d/full-cache.c on a fresh volume, on a virtio disk that QEMU holds to a limit
(LIMITS). The block cache has 512 buffers, so a copy of SRC bytes in one call fills it many times over.

  CF-copy-FS    N copies by copy_file_range and N by sendfile, then one more and at once the deletes. Wanted: every
                call without an error, every copy equal to its source, no `kept, not freed` line, the free blocks as
                before the first copy, e2fsck -fn clean. No reservation waited for the full cache under the kernel lock
                while the copies ran (/proc/pax-io's `full-wait`; the count after the deletes is printed): the copies
                wait off the lock.
  CF-delete-FS  the deletes alone, on a quiet disk after write(2) and sync(2): wanted the same.
  CF-again-*    ROUNDS copies of one name, each made anew and unlinked, on ext4: on a volume whose free space is in
                pieces of 1 or 8 blocks (`one`, `eight`) or whole (`whole`), and a disk with no limit (`free`), with
                `iops` or with `bps`. A finished request gives back as many buffers as its blocks lie in a row, so
                the pieces decide how full the cache stays. Wanted: every copy whole in one call.
  CF-map-FS     a file of holes written through a shared mapping, msync and fsync; the machine is ended when both have
                answered. Wanted: either an error from one of them, or, after the journal's replay on the host, every
                page as it was written: a file reported as on the disk is whole.

  CF-nospace-FS the same mapping on a volume with no block left: msync must answer ENOSPC, and e2fsck finds nothing. No
                Linux control: there the program is stopped at its first write to the page.

FS is ext4 (an extent volume, whose allocations are admitted into the journal) or ext3. Linux runs the ext4 rows as
the control. WORK holds what full-cache-row's build made; WORK/results gets the serial logs and e2fsck's words.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

SRC, N, MAP_MIB = 55066386, 4, 24
LIMITS = {"free": "", "bps": f",throttling.bps-write={40 << 20}", "iops": ",throttling.iops-write=2000"}
PIECES = {"whole": 0, "one": 1, "eight": 8}
ROUNDS = {"free": 200, "bps": 20, "iops": 20}
# name, who, file system, what the program does, the volume's free space, the disk's limit
ROWS = [(f"CF-{kind}-{fs}", "pax", fs, kind, "whole", "bps") for fs in ("ext4", "ext3") for kind in ("copy", "delete", "map", "nospace")]
ROWS += [(f"CF-again-{p}-{limit}", "pax", "ext4", "again", p, limit) for p, limit in
         (("whole", "free"), ("one", "free"), ("eight", "free"), ("whole", "iops"), ("one", "iops"), ("eight", "bps"))]
ROWS += [(f"CF-{kind}-ext4-linux", "linux", "ext4", kind, "whole", "bps") for kind in ("copy", "delete", "map")]
ROWS += [("CF-again-one-free-linux", "linux", "ext4", "again", "one", "free")]
PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,^ext_attr,^resize_inode,^dir_index,"
           "^orphan_file")
UNTIL = {"copy": r"^CF end$", "delete": r"^CF end$", "again": r"^CF end$", "map": r"^CF (synced .*|map-failed .*|end)$",
         "nospace": r"^CF (synced .*|map-failed .*|end)$"}


class ToolError(Exception):
    pass


def source(n):
    unit = b"".join(i.to_bytes(4, "little") for i in range(1 << 18))
    return (unit * (n // len(unit) + 1))[:n]


def judge_copy(text, fsck, copies_want=2 * N, last=True):
    """What is wrong with a copy or a delete row, or []."""
    text = text.replace("\r", "")
    out = []
    copies = re.findall(r"^CF copy (\d+) by=(\S+) errno=(\d+) bytes=(\d+) of=(\d+) calls=(\d+)", text, re.M)
    if len(copies) != copies_want:
        out.append(f"{len(copies)} of {copies_want} copies answered")
    for call in ("copy_file_range", "sendfile", "write"):
        bad = [c for c in copies if c[1] == call and (c[2] != "0" or c[3] != c[4])]
        if bad:
            out.append(f"{call}: {len(bad)} of {sum(c[1] == call for c in copies)} failed (the first: errno "
                       f"{bad[0][2]} after {bad[0][3]} bytes)")
    cut = [c for c in copies if c[1] != "write" and c[2] == "0" and c[3] == c[4] and c[5] != "1"]
    if cut:  # legal, but nothing was in the way: the kernel gave up before the end, and a caller may not ask again
        out.append(f"{len(cut)} copies stopped short and went on when asked again (calls {' '.join(c[5] for c in copies)})")
    differ = len(re.findall(r"^CF compare \d+ DIFFERENT", text, re.M))
    if differ:
        out.append(f"{differ} copies reported whole are not")
    if last and not re.search(r"^CF last errno=0 bytes=(\d+) of=\1$", text, re.M):
        out.append("the last copy failed")
    kept = len(re.findall(r"kept, not freed", text))
    if kept:
        out.append(f"{kept} deleted files kept, not freed")
    m = re.search(r"^CF free before=(-?\d+) after=(-?\d+)", text, re.M)
    if not m or m[1] == "-1" or m[1] != m[2]:
        out.append(f"free blocks {m[1]} before, {m[2]} after" if m else "no free counts")
    if not re.search(r"^CF unlinked refused=0$", text, re.M):
        out.append("a delete was refused")
    if not re.search(r"^CF umount errno=0$", text, re.M) or not re.search(r"^CF end$", text, re.M):
        out.append("no clean end")
    m = re.search(r"^CF full-waits copies=(-?\d+)$", text, re.M)
    if m and int(m[1]) > 0:
        out.append(f"{m[1]} reservations waited under the kernel lock during the copies")
    if fsck:
        out.append(f"e2fsck -fn exit {fsck}")
    return out


def judge_again(text, rounds, fsck):
    """What is wrong with an `again` row, or []."""
    out = []
    m = re.search(r"^CF again rounds=(\d+) errors=(\d+) short=(\d+) calls=(\d+)$", text, re.M)
    if not m or int(m[1]) != rounds:
        return ["the rounds did not end"]
    if m[2] != "0":
        first = re.search(r"^CF round \d+ (errno=.*)$", text, re.M)
        out.append(f"{m[2]} of {rounds} copies failed (the first: {first[1] if first else '?'})")
    if m[3] != "0":
        out.append(f"{m[3]} of {rounds} copies stopped short and went on when asked again ({m[4]} calls)")
    kept = len(re.findall(r"kept, not freed", text))
    if kept:
        out.append(f"{kept} deleted files kept, not freed")
    f = re.search(r"^CF free before=(-?\d+) after=(-?\d+)", text, re.M)
    if not f or f[1] == "-1" or f[1] != f[2]:
        out.append(f"free blocks {f[1]} before, {f[2]} after" if f else "no free counts")
    w = re.search(r"^CF full-waits copies=(-?\d+)$", text, re.M)
    if w and int(w[1]) > 0:
        out.append(f"{w[1]} reservations waited under the kernel lock")
    if fsck:
        out.append(f"e2fsck -fn exit {fsck}")
    return out


def judge_map(text, pages_wrong, fsck):
    """What is wrong with a mapping row, or []: `pages_wrong` counts the replayed file's pages not as written."""
    m = re.search(r"^CF synced msync=(\d+) fsync=(\d+)", text.replace("\r", ""), re.M)
    if not m:
        return ["msync and fsync never answered"]
    out = []
    if m[1] == m[2] == "0" and pages_wrong:
        out.append(f"msync and fsync answered 0 and {pages_wrong} of {MAP_MIB * 256} pages are not on the disk")
    if fsck:
        out.append(f"e2fsck -fn exit {fsck} after the replay")
    return out


def judge_nospace(text, fsck):
    """What is wrong with a row on a full volume, or []."""
    if not re.search(r"^CF filled errno=28 bytes=[1-9]", text, re.M):
        return ["the volume was not filled"]
    m = re.search(r"^CF synced msync=(\d+) fsync=(\d+)", text, re.M)
    if not m:
        return ["msync and fsync never answered"]
    out = []
    if m[1] != "28":
        out.append(f"msync answered {m[1]} and fsync {m[2]} for pages that have no room on the disk (want ENOSPC, 28)")
    if fsck:
        out.append(f"e2fsck -fn exit {fsck} after the replay")
    return out


def tool(work, *args, ok=(0,)):
    p = subprocess.run([*map(str, args)], cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL)
    text = p.stdout.decode("utf-8", "replace")
    if ok is not None and p.returncode not in ok:
        raise ToolError(f"{Path(str(args[0])).name} exit {p.returncode}: {text[-400:]}")
    return p.returncode, text


def in_pieces(out, image, run):
    """The volume's free space cut into pieces of `run` blocks, one used block between two: a file over nearly all of
    it, with holes punched."""
    free = int(re.search(r"^Free blocks:\s+(\d+)", tool(out, "dumpe2fs", "-h", image)[1], re.M)[1])
    n = free - 2048  # room for the pad's own tree and a few whole pieces
    pad = out / "pad"
    pad.write_bytes(b"\x5a" * (n * 4096))
    tool(out, "debugfs", "-w", "-R", f"write {pad} pad", image)
    pad.unlink()
    cmds = out / "punch"
    cmds.write_text("".join(f"punch pad {k} {k + run - 1}\n" for k in range(0, n - run, run + 1)))
    tool(out, "debugfs", "-w", "-f", cmds, image)
    tool(out, "e2fsck", "-fn", image)
    pieces = [0, 0]
    for m in re.finditer(r"^\s+Free blocks: (.*)$", tool(out, "dumpe2fs", image)[1], re.M):
        for part in filter(None, m[1].replace(" ", "").split(",")):
            lo, _, hi = part.partition("-")
            size = int(hi or lo) - int(lo) + 1
            pieces[size > run] += size
    if pieces[0] * 4096 < SRC + (4 << 20) or pieces[1] > 4096:
        raise ToolError(f"free space not in pieces of {run}: {pieces[0]} blocks in them, {pieces[1]} in longer ones")


def boot(repo, work, out, who, image, args, until, limit):
    """One guest with its disk held to `limit`, ended by us when `until` is in its serial."""
    out.mkdir(parents=True)
    serial = out / "serial"
    drive = ["-drive", f"file={image},if=none,id=d0,format=raw,cache=writeback{LIMITS[limit]}",
             "-device", "virtio-blk-pci,drive=d0,write-cache=on"]
    (out / "run").write_text("/bin/full-cache " + " ".join(args) + "\n")
    cpio = out / "cf.cpio"
    tool(out, repo / "tools/mkinitramfs", cpio, "/mnt/:755", "/dev/:755", f"/bin/full-cache={work / 'full-cache'}:755",
         f"/etc/pax-run={out / 'run'}:644")
    if who == "pax":
        iso = out / "cf.iso"
        tool(out, repo / "tools/mkimage", "--conf", repo / "boot/limine-initramfs.conf", "--add", cpio, "initramfs.cpio",
             work / "kernel.elf", iso)
        argv = [repo / "tools/qemu-run", "--serial", serial, "--timeout", "600", iso, "--", "-m", "1G", "-smp", "2", *drive]
    else:
        kernel = os.environ.get("PAX_LINUX_KERNEL", "")
        if not os.access(kernel, os.R_OK):
            raise ToolError("PAX_LINUX_KERNEL names no readable kernel")
        acc = ["-accel", "kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-accel", "tcg", "-cpu", "max"]
        argv = ["qemu-system-x86_64", "-machine", "q35", *acc, "-m", "1G", "-smp", "2", "-display", "none", "-monitor",
                "none", "-serial", f"file:{serial}", "-no-reboot", "-nic", "none", "-kernel", kernel, "-initrd", cpio,
                "-append", "console=ttyS0 quiet loglevel=4 panic=-1 rdinit=/bin/full-cache -- " + " ".join(args), *drive]

    def said():
        return serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
    with (out / "qemu.log").open("wb") as log:
        q = subprocess.Popen([*map(str, argv)], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        end = time.monotonic() + 600
        while q.poll() is None and time.monotonic() < end and not re.search(until + "|^PANIC", said(), re.M):
            time.sleep(0.05)
        if q.poll() is None:
            q.terminate()  # our own QEMU, or our runner, which ends its one QEMU on TERM
            q.wait(timeout=30)
    text = said()
    if not re.search(until, text, re.M):
        raise ToolError(f"{out.parent.name}: the guest did not get to its end: {text[-600:]} "
                        f"{(out / 'qemu.log').read_text(errors='replace')[-300:]}")
    return text


def run_row(repo, work, name, who, fs, kind, pieces, limit):
    out = work / "cf" / name
    shutil.rmtree(out, ignore_errors=True)
    tree = out / "tree"
    tree.mkdir(parents=True)
    if kind in ("copy", "delete", "again"):
        (tree / "src").write_bytes(source(SRC))
    image = out / "disk.img"
    tool(out, "mke2fs", "-q", "-F", "-t", "ext4", "-b", 4096, "-I", 256, "-O",
         PROFILE + ("" if fs == "ext4" else ",^extent"), "-J", "size=16", "-E", "lazy_itable_init=0,lazy_journal_init=0",
         "-d", tree, image, {"copy": "768M", "delete": "768M", "again": "384M"}.get(kind, "128M"))
    tool(out, "e2fsck", "-fn", image)
    if PIECES[pieces]:
        in_pieces(out, image, PIECES[pieces])
    n = MAP_MIB if kind in ("map", "nospace") else ROUNDS[limit] if kind == "again" else N
    text = boot(repo, work, out / "guest", who, image, [fs, kind, str(n)], UNTIL[kind], limit)
    (work / "results" / f"{name}.serial.txt").write_text(text)
    if kind in ("map", "nospace"):
        tool(out, "e2fsck", "-fy", image, ok=None)  # the replay, on the host
    rc, fsck = tool(out, "e2fsck", "-fn", image, ok=None)
    (work / "results" / f"{name}.e2fsck.txt").write_text(fsck)
    if kind == "map":
        size = MAP_MIB << 20
        dump = out / "m"
        tool(out, "debugfs", "-R", f"dump /m {dump}", image)
        got = (dump.read_bytes() if dump.exists() else b"").ljust(size, b"\0")  # a hole at the end may be left off
        wrong = sum(got[k * 4096:(k + 1) * 4096] != bytes([k % 251 + 1]) * 4096 for k in range(size // 4096))
        why = judge_map(text, wrong, rc)
        said = re.search(r"^CF synced (.*)$", text, re.M)  # an error is a pass too: which of the two it was
        print(f"NOTE {name} {said[1] if said else 'no answer'}, {wrong} of {MAP_MIB * 256} pages not on the disk", flush=True)
    elif kind == "nospace":
        why = judge_nospace(text, rc)
    elif kind == "again":
        why = judge_again(text, ROUNDS[limit], rc)
    else:
        why = judge_copy(text, rc, 2 * N if kind == "copy" else N, kind == "copy")
    shutil.rmtree(out)
    waits = re.findall(r"^CF full-waits (.*)$", text, re.M)
    if who == "pax":
        print(f"NOTE {name} full-waits {' '.join(waits)}", flush=True)
    word = "FAIL" if why else ("CONTROL" if who == "linux" else "PASS")
    print(f"{word} {name}: " + ("; ".join(why) if why else ("waited for the disk, whole and clean" if kind in ("copy", "delete") else
                                                          "no page missing without an error, clean")), flush=True)
    return not why


def run(repo, work, named):
    pick = [r for r in ROWS if not named or r[0] in named]
    if named and len(pick) != len(named):
        raise ToolError(f"no such row among {named}")
    repo, work = Path(repo).resolve(), Path(work).resolve()
    shutil.rmtree(work / "results", ignore_errors=True)
    (work / "results").mkdir()
    ok, broken = True, 0
    for row in pick:
        try:
            ok &= run_row(repo, work, *row)
        except ToolError as e:
            broken += 1
            print(f"CF-ERROR {row[0]}: {e}", flush=True)
    print(f"CF-COMPLETE rows={len(pick)} broken={broken}", flush=True)
    return 2 if broken else 0 if ok else 1


def selftest():
    fine = "CF again rounds=20 errors=0 short=0 calls=20\nCF full-waits copies=0\nCF free before=7 after=7\nCF end\n"
    assert judge_again(fine, 20, 0) == []
    for old, new in (("errors=0", "errors=2"), ("short=0", "short=1"), ("after=7", "after=6"), ("copies=0", "copies=1"),
                     ("rounds=20", "rounds=19"), ("CF end", "inode 9 kept, not freed: x\nCF end")):
        assert len(judge_again(fine.replace(old, new), 20, 0)) == 1, old
    assert judge_again(fine, 20, 4)
    good = "".join(f"CF copy {k} by={'copy_file_range' if k < N else 'sendfile'} errno=0 bytes=9 of=9 calls=1\n"
                   f"CF compare {k} equal\n" for k in range(2 * N))
    good += "CF last errno=0 bytes=9 of=9\nCF full-waits copies=0\nCF unlinked refused=0\nCF free before=7 after=7\nCF umount errno=0\nCF end\n"
    assert judge_copy(good, 0) == [] and judge_copy(good.replace("\n", "\r\n"), 0) == []
    for old, new in (("CF copy 1 by=copy_file_range errno=0 bytes=9 of=9 calls=1", "CF copy 1 by=copy_file_range errno=0 bytes=9 of=9 calls=5"),
                     ("CF copy 1 by=copy_file_range errno=0 bytes=9", "CF copy 1 by=copy_file_range errno=5 bytes=0"),
                     (f"CF copy {N} by=sendfile errno=0 bytes=9", f"CF copy {N} by=sendfile errno=0 bytes=8"),
                     ("compare 2 equal", "compare 2 DIFFERENT"), ("after=7", "after=6"),
                     ("last errno=0 bytes=9", "last errno=0 bytes=8"), ("last errno=0", "last errno=5"),
                     ("CF end", "ext2: vda: inode 9 kept, not freed: x\nCF end"), ("refused=0", "refused=1"),
                     ("full-waits copies=0", "full-waits copies=3"), ("CF copy 0 by", "CF cop 0 by"), ("CF end\n", "")):
        assert old in good and len(judge_copy(good.replace(old, new), 0)) == 1, old
    assert judge_copy(good, 4)
    said = "CF synced msync=0 fsync=0\n"
    assert judge_map(said, 0, 0) == [] and judge_map(said, 3, 0) and judge_map(said, 0, 4) and judge_map("", 0, 0)
    assert judge_map("CF synced msync=0 fsync=5\n", 3, 0) == []
    full = "CF filled errno=28 bytes=9\nCF synced msync=28 fsync=0\n"
    assert judge_nospace(full, 0) == [] and judge_nospace(full, 4) and judge_nospace(full.replace("=28 f", "=0 f"), 0)
    assert judge_nospace(full.replace("errno=28", "errno=5"), 0) and judge_nospace("", 0)
    assert len(source(SRC)) == SRC and len(ROWS) == 18
    print("PASS CF-selftest: the judges and eighteen rows")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["selftest"]:
            selftest()
        elif len(sys.argv) >= 4 and sys.argv[1] == "run":
            sys.exit(run(sys.argv[2], sys.argv[3], sys.argv[4:]))
        else:
            sys.exit(__doc__)
    except ToolError as e:
        print(f"CF-ERROR {e}", flush=True)
        sys.exit(2)
