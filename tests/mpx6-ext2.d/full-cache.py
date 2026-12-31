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

  CF-shrink-ext4   a file in memory copied by one sendfile while another process cuts it to 1 MiB. Wanted: no error, a
                copy as long as the count that was answered, each byte the source's, never a zero, and 0 when asked
                again. A cut that comes when the copy is over proves nothing, and the row says so.
  CF-offsets-ext4  a copy whose offsets lie in memory, changed by a sibling during it. Wanted: read once, at the start, as
                copy_file_range(2) has it: the whole copy in its place, and both offsets at its end.
  CF-position-ext4 a copy to an open file whose position another process shares and writes a page at. Wanted: the page
                stands whole between two parts of the copy. Linux's row is not judged: it says what Linux did.
  CF-self-ext4     a file copied onto its own end by one call of 1 GiB, more than it has. Wanted: its length once, though it
                grows while it is copied: twice the length, both halves equal.
  CF-sibling-ext4  a copy with its offsets in the caller's memory, its sibling mapping and unmapping 256 MiB: another
                process's getppid is not held up by the copy's wait for the space's word. Wanted: at most LATE answers
                later than 30 ms more than in as long a stretch without the copies.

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
SHRINK_MIB, SIBLING_S, LATE = 48, 6, 2
LIMITS = {"free": "", "bps": f",throttling.bps-write={40 << 20}", "iops": ",throttling.iops-write=2000"}
PIECES = {"whole": 0, "one": 1, "eight": 8}
ROUNDS = {"free": 200, "bps": 20, "iops": 20}
# name, who, file system, what the program does, the volume's free space, the disk's limit
ROWS = [(f"CF-{kind}-{fs}", "pax", fs, kind, "whole", "bps") for fs in ("ext4", "ext3") for kind in ("copy", "delete", "map", "nospace")]
ROWS += [(f"CF-again-{p}-{limit}", "pax", "ext4", "again", p, limit) for p, limit in
         (("whole", "free"), ("one", "free"), ("eight", "free"), ("whole", "iops"), ("one", "iops"), ("eight", "bps"))]
ROWS += [(f"CF-{kind}-ext4", "pax", "ext4", kind, "whole", "bps") for kind in ("shrink", "offsets", "position", "self", "sibling")]
ROWS += [(f"CF-{kind}-ext4-linux", "linux", "ext4", kind, "whole", "bps") for kind in ("copy", "delete", "map", "shrink", "offsets", "position", "self")]
ROWS += [("CF-again-one-free-linux", "linux", "ext4", "again", "one", "free")]
PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,^ext_attr,^resize_inode,^dir_index,"
           "^orphan_file")
UNTIL = {**{k: r"^CF end$" for k in ("copy", "delete", "again", "shrink", "offsets", "position", "self", "sibling")},
         "map": r"^CF (synced .*|map-failed .*|end)$",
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


def judge_shrink(text, fsck):
    """What is wrong with the row whose source is cut, or []."""
    m = re.search(r"^CF shrink errno=(\d+) bytes=(-?\d+) of=(\d+) cut=(\d) next=(-?\d+) length=(\d+) wrong=(-?\d+)$", text, re.M)
    if not m or not re.search(r"^CF end$", text, re.M):
        return ["the copy never answered"]
    e, r, of, cut, again, length, bad = map(int, m.groups())
    out = []
    if e:
        out.append(f"errno {e}")
    if bad >= 0:
        out.append(f"the bytes from {bad} on are not the source's: it was cut during the copy, and {r} of {of} were answered")
    elif not cut or r == of:
        out.append("the source was not cut during the copy: nothing is proven")
    if not e and length != r:
        out.append(f"{r} bytes answered and the copy has {length}")
    if again:
        out.append(f"{again} bytes past the source's end")
    return out + ([f"e2fsck -fn exit {fsck}"] if fsck else [])


def judge_offsets(text, fsck):
    """What is wrong with the row whose offsets in memory are changed, or []: both are read once, at the call's start."""
    m = re.search(r"^CF offsets errno=(\d+) bytes=(-?\d+) of=(\d+) moved=(\d) from=(-?\d+) to=(-?\d+) length=(\d+) wrong=(-?\d+)$", text, re.M)
    if not m or not re.search(r"^CF end$", text, re.M):
        return ["the copy never answered"]
    e, r, of, moved, at, to, length, bad = map(int, m.groups())
    out = [] if moved else ["the offsets were not changed during the copy: nothing is proven"]
    if e or bad >= 0 or not r == length == at == to:
        out.append(f"errno {e}, {r} of {of} answered, the copy has {length}, not the source's from {bad} on, the offsets {at} and {to}")
    return out + ([f"e2fsck -fn exit {fsck}"] if fsck else [])


def judge_position(text, fsck):
    """What is wrong with the row whose target's position has a second writer, or []: both writers' bytes are there."""
    m = re.search(r"^CF position errno=(\d+) bytes=(-?\d+) of=(\d+) written=(\d) page=(-?\d+) length=(\d+) wrong=(-?\d+)$", text, re.M)
    if not m or not re.search(r"^CF end$", text, re.M):
        return ["the copy never answered"]
    e, r, of, written, page, length, bad = map(int, m.groups())
    out = []
    if e or bad >= 0 or not written or page < 0 or length != r + 4096:
        out.append(f"errno {e}, {r} of {of} answered, the file has {length}, the other writer's page at {page}, wrong from {bad} on")
    elif page == r:
        out.append("the other writer came when the copy was over: nothing is proven")
    return out + ([f"e2fsck -fn exit {fsck}"] if fsck else [])


def judge_self(text, fsck):
    """What is wrong with the row of a file copied onto its own end, or []."""
    m = re.search(r"^CF self errno=(\d+) bytes=(-?\d+) of=(\d+) from=(-?\d+) to=(-?\d+) length=(\d+) wrong=(-?\d+)$", text, re.M)
    if not m or not re.search(r"^CF end$", text, re.M):
        return ["the copy never answered"]
    e, r, of, at, to, length, bad = map(int, m.groups())
    out = []
    if e or bad >= 0 or not r == of == at or not to == length == 2 * of:
        out.append(f"errno {e}, {r} of {of} answered, the file has {length} of {2 * of}, wrong from {bad} on, the offsets {at} and {to}")
    return out + ([f"e2fsck -fn exit {fsck}"] if fsck else [])


def judge_sibling(text, fsck):
    """What is wrong with the row of the sibling's maps, or []."""
    m = {c: tuple(map(int, rest)) for c, *rest in re.findall(
        r"^CF sibling copying=([01]) errno=(-?\d+) calls=(\d+) bytes=(\d+) asked=(\d+) late=(\d+) most_us=(\d+)$", text, re.M)}
    if set(m) != {"0", "1"} or not re.search(r"^CF end$", text, re.M):
        return ["the two stretches did not end"]
    out = []
    if m["1"][0] or not m["1"][2]:
        out.append(f"the copies: errno {m['1'][0]}, {m['1'][2]} bytes")
    if m["1"][4] > m["0"][4] + LATE:
        out.append(f"{m['1'][4]} answers of getppid later than 30 ms beside the copies, {m['0'][4]} without (the longest "
                   f"{m['1'][5]} us and {m['0'][5]})")
    return out + ([f"e2fsck -fn exit {fsck}"] if fsck else [])


OURS = {"shrink": judge_shrink, "offsets": judge_offsets, "position": judge_position, "self": judge_self, "sibling": judge_sibling}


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
        argv = [repo / "tools/qemu-run", "--serial", serial, "--timeout", "86400", iso, "--", "-m", "1G",
                "-smp", "4" if "sibling" in args else "2", *drive]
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
        # given up when it has said nothing for ten times as long as ten copies took on the slowest machine these rows have run
        # on: 71 s into free pieces of one block (two hundred: 24 minutes), 32 s into free space that is whole
        quiet = 10 * 71
        heard, end = 0, time.monotonic() + quiet
        while q.poll() is None and time.monotonic() < end and not re.search(until + "|^PANIC", said(), re.M):
            if len(said()) > heard:  # it is slow, not stuck: two hundred copies take a while on a slow machine
                heard, end = len(said()), time.monotonic() + quiet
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
         "-d", tree, image, {"copy": "768M", "delete": "768M", "again": "384M", "map": "128M", "nospace": "128M"}.get(kind, "256M"))
    tool(out, "e2fsck", "-fn", image)
    if PIECES[pieces]:
        in_pieces(out, image, PIECES[pieces])
    measured = None
    n = {"map": MAP_MIB, "nospace": MAP_MIB, "again": ROUNDS[limit], "shrink": SHRINK_MIB, "offsets": SHRINK_MIB,
         "position": SHRINK_MIB, "self": SHRINK_MIB, "sibling": SIBLING_S}.get(kind, N)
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
    elif kind in OURS:
        why = OURS[kind](text, rc)
        if who == "linux" and kind == "position" and re.search(r"^CF position .*$", text, re.M):
            measured, why = f"judged as PAX's row it would say: {'; '.join(why) or 'nothing'}", []
        print(f"NOTE {name} " + " | ".join(re.findall(rf"^CF ({kind} .*)$", text, re.M)), flush=True)
    elif kind == "again":
        why = judge_again(text, ROUNDS[limit], rc)
    else:
        why = judge_copy(text, rc, 2 * N if kind == "copy" else N, kind == "copy")
    shutil.rmtree(out)
    waits = re.findall(r"^CF full-waits (.*)$", text, re.M)
    if measured:
        print(f"MEASURED {name}: {measured}", flush=True)
        return True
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
    cut = "CF shrink errno=0 bytes=9 of=48 cut=1 next=0 length=9 wrong=-1\nCF end\n"
    assert judge_shrink(cut, 0) == [] and judge_shrink(cut, 4) and judge_shrink("", 0)
    for old, new in (("errno=0", "errno=5"), ("bytes=9 ", "bytes=48 "), ("wrong=-1", "wrong=4"), ("next=0", "next=7"),
                     ("length=9", "length=8"), ("cut=1", "cut=0")):
        assert judge_shrink(cut.replace(old, new), 0), old
    two = ("CF sibling copying=0 errno=0 calls=0 bytes=0 asked=9 late=1 most_us=40000\n"
           "CF sibling copying=1 errno=0 calls=3 bytes=9 asked=9 late=3 most_us=40000\nCF end\n")
    assert judge_sibling(two, 0) == [] and judge_sibling(two, 4) and judge_sibling("", 0)
    for old, new in (("late=3", "late=4"), ("errno=0 calls=3", "errno=5 calls=3"), ("bytes=9 ", "bytes=0 "), ("CF end", "CF en")):
        assert judge_sibling(two.replace(old, new), 0), old
    place = "CF offsets errno=0 bytes=9 of=9 moved=1 from=9 to=9 length=9 wrong=-1\nCF end\n"
    assert judge_offsets(place, 0) == [] and judge_offsets(place, 4) and judge_offsets("", 0)
    for old, new in (("errno=0", "errno=5"), ("bytes=9", "bytes=8"), ("moved=1", "moved=0"), ("from=9", "from=8"), ("to=9", "to=8"),
                     ("length=9", "length=8"), ("wrong=-1", "wrong=3")):
        assert judge_offsets(place.replace(old, new), 0), old
    both = "CF position errno=0 bytes=9 of=9 written=1 page=4 length=4105 wrong=-1\nCF end\n"
    assert judge_position(both, 0) == [] and judge_position(both, 4) and judge_position("", 0)
    for old, new in (("errno=0", "errno=5"), ("bytes=9", "bytes=8"), ("written=1", "written=0"), ("page=4 ", "page=-1 "), ("page=4 ", "page=9 "),
                     ("length=4105", "length=9"), ("wrong=-1", "wrong=3")):
        assert judge_position(both.replace(old, new), 0), old
    own = "CF self errno=0 bytes=9 of=9 from=9 to=18 length=18 wrong=-1\nCF end\n"
    assert judge_self(own, 0) == [] and judge_self(own, 4) and judge_self("", 0)
    for old, new in (("errno=0", "errno=5"), ("bytes=9", "bytes=17"), ("from=9", "from=8"), ("to=18", "to=17"), ("length=18", "length=26"), ("wrong=-1", "wrong=3")):
        assert judge_self(own.replace(old, new), 0), old
    assert len(source(SRC)) == SRC and len(ROWS) == 27
    print("PASS CF-selftest: the judges and twenty-seven rows")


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
