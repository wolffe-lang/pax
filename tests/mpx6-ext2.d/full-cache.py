#!/usr/bin/env python3
"""full-cache.py: the CF rows: a disk slower than what writes to it is waited for, never an error.

    full-cache.py run REPO WORK [ROW...]   every row, or those named; exit 1 when a PAX row or a control fails, 2 when
                                           a tool or a guest did not run
    full-cache.py selftest                 the judges on lines made up here, each planted fault seen

PAX mounts the volumes from its fstab, as an installed system does, and writes back; the rows named -written-through have the
option `sync`, each block awaited as it is written. The kernel's `fstab:` line must say which it was.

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

  CF-hold-OP-FS while one process does OP (fsync, msync, sync, or nothing while the kernel's own flusher comes, after
                24 MiB written through a mapping; or a copy of SRC by copy_file_range), another asks getppid, which takes the kernel lock: wanted, no answer later than
                HOLD_MS. A wait for the disk under the lock holds up every processor that long. `close` and `umount`
                (the mapping and the file closed, the volume unmounted) still write back under the lock: MEASURED, not
                judged, unless the call itself fails.
                `CF before` and `CF after` are the kernel's own counts of its waits for the disk (/proc/pax-io), right around OP:
                they tell a wait for the disk from work done under the lock.
                fsync, msync and sync go through the pages 16 at a time and let the others in between: wanted, no answer later than
                SYNC_MS, on a volume written back and on one written through. CF-hold-sync-late: written through to a disk of
                8 MiB/s, where the writes pile up faster than the disk takes them.
                CF-hold-msync-wide: the 24 MiB lie at the start of a mapping of 512, all of it synced: what a turn costs must
                not grow with the mapping.
                CF-hold-copy-one: the copy into free space in pieces of one block, each write a request of its own.
  CF-late-FS    while one process's fsync of 24 MiB written through a mapping waits for the disk, the last writer changes page
                0 again and unmaps; then sync(2), and the machine is ended. Wanted, after the replay: page 0 as written
                last. A sync that goes on where it was must not take the pages behind it for clean. The
                disk takes 8 MiB/s, so that fsync needs seconds and the change, 100 ms after its start, falls into them; the row says
                when each step was.
  CF-next-FS    sync(2) with two files written through mappings; while it waits in the first, another process, the last to
                have that file open, deletes it. The machine is ended when sync has answered. Wanted: the second file
                whole. How far a sync had come in one file must not be taken for its place in the next.
  CF-moved-FS   fsync, and while it waits another thread puts another file on the descriptor; the machine is ended when
                fsync has answered. Wanted: 0, and the file it was called for whole. When the other thread came too late, all is
                done again, ten times at most; the row says how often.
  CF-gone-FS    sync(2) with two volumes: 1 MiB written to the first, on a disk of 1 MiB/s, and 64 pages to the second, on a
                disk with no limit. While sync waits for the first disk another process unmounts that volume; the machine
                is ended when sync has answered. Wanted: both files whole, each on its volume. CF-worn-FS is the same
                after 8 MiB written to the second disk and synced: a request's number on one disk is then a number
                the other has passed. CF-both-FS has nothing unmounted. Linux may keep the unmount waiting for the sync, so its row does not ask for `during`.
                All of these FAIL too when the other's step did not fall into the wait (`during=0`).
  CF-nospace-FS the same mapping on a volume with no block left: msync must answer ENOSPC, and e2fsck finds nothing. No
                Linux control: there the program is stopped at its first write to the page.

  CF-shrink-ext4   a file in memory copied by one sendfile while another process cuts it to 1 MiB. Wanted: no error, a
                copy as long as the count that was answered, each byte the source's, never a zero, and 0 when asked
                again. A cut that comes when the copy is over proves nothing, and the row says so.
  CF-cut-ext4      the same with the source on the volume, so that the copy waits for its blocks too. Linux's shrink row is this.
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
import tempfile
import time

SRC, N, MAP_MIB, HOLD_MS, SYNC_MS = 55066386, 4, 24, 30, 10
SHRINK_MIB, SIBLING_S, LATE = 48, 6, 2
HOLDS = ("hold-fsync", "hold-msync", "hold-sync", "hold-flusher", "hold-copy", "hold-msync-wide")
SIZED = ("hold-close", "hold-umount")  # measured only
MEDDLED = ("late", "next", "moved")
TWO, TWO_MIB = ("gone", "worn", "both"), 1
LIMITS = {"late": f",throttling.bps-write={8 << 20}", "slow": f",throttling.bps-write={1 << 20}", "free": "", "bps": f",throttling.bps-write={40 << 20}", "iops": ",throttling.iops-write=2000"}
PIECES = {"whole": 0, "one": 1, "eight": 8}
ROUNDS = {"free": 200, "bps": 20, "iops": 20}
# name, who, file system, what the program does, the volume's free space, the disk's limit
ROWS = [(f"CF-{kind}-{fs}", "pax", fs, kind, "whole", "bps") for fs in ("ext4", "ext3") for kind in ("copy", "delete", "map", "nospace") + MEDDLED + HOLDS + SIZED]
ROWS = [r[:5] + ("late",) if r[3] == "late" else r for r in ROWS]
ROWS += [(f"CF-again-{p}-{limit}", "pax", "ext4", "again", p, limit) for p, limit in
         (("whole", "free"), ("one", "free"), ("eight", "free"), ("whole", "iops"), ("one", "iops"), ("eight", "bps"))]
ROWS += [(f"CF-{kind}-ext4", "pax", "ext4", kind, "whole", "bps") for kind in ("shrink", "cut", "offsets", "position", "self", "sibling")]
ROWS += [(f"CF-{kind}-ext4-linux", "linux", "ext4", kind, "whole", "bps") for kind in ("copy", "delete", "map", "shrink", "offsets", "position", "self") + MEDDLED[1:] + HOLDS + SIZED]
ROWS += [("CF-late-ext4-linux", "linux", "ext4", "late", "whole", "late")]
ROWS += [(f"CF-{kind}-{fs}", "pax", fs, kind, "whole", "slow") for fs in ("ext4", "ext3") for kind in TWO]
ROWS += [(f"CF-{kind}-ext4-linux", "linux", "ext4", kind, "whole", "slow") for kind in TWO]
ROWS += [("CF-hold-copy-one-ext4", "pax", "ext4", "hold-copy", "one", "iops")]
ROWS += [("CF-again-one-free-linux", "linux", "ext4", "again", "one", "free")]
# one row of each kind of write with each block awaited as it is written (the fstab's `sync`); every other row writes back
THROUGH = "-written-through"
ROWS += [(f"CF-{kind}-ext4{THROUGH}", "pax", "ext4", kind, "whole", "slow" if kind == "worn" else "bps") for kind in ("copy", "map", "next", "worn", "hold-sync", "hold-fsync", "hold-msync")]
ROWS += [(f"CF-hold-sync-late-ext4{THROUGH}", "pax", "ext4", "hold-sync", "whole", "late")]
PROFILE = ("^metadata_csum,^64bit,^flex_bg,^huge_file,^dir_nlink,^extra_isize,^ext_attr,^resize_inode,^dir_index,"
           "^orphan_file")
UNTIL = {**{k: r"^CF end$" for k in ("copy", "delete", "again", "shrink", "cut", "offsets", "position", "self", "sibling") + HOLDS + SIZED},
         "map": r"^CF (synced .*|map-failed .*|end)$",
         "nospace": r"^CF (synced .*|map-failed .*|end)$"}
UNTIL |= {k: rf"^CF ({k} .*|map-failed .*|end)$" for k in MEDDLED + TWO}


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


def judge_meddled(text, kind, pages_wrong, fsck):
    """What is wrong with a row whose sync another process or thread meddles with, or []."""
    m = re.search(rf"^CF {kind} errno=(\d+) during=(\d)$", text.replace("\r", ""), re.M)
    if not m:
        return ["the sync never answered"]
    out = [] if m[2] == "1" else ["the other's step did not fall into the wait: nothing was tried"]
    if m[1] != "0":
        out.append(f"the sync answered errno {m[1]}")
    if pages_wrong:
        out.append(f"{pages_wrong} pages are not on the disk as last written, and the sync answered")
    if fsck:
        out.append(f"e2fsck -fn exit {fsck} after the replay")
    return out


def most_ms(who, kind):
    """How long another process may wait beside `kind`."""
    return SYNC_MS if who == "pax" and kind in ("hold-fsync", "hold-msync", "hold-msync-wide", "hold-sync") else HOLD_MS


def judge_hold(text, fsck, most=HOLD_MS):
    """What is wrong with a row that times another process, or []."""
    m = re.search(r"^CF hold \S+ errno=(\d+) took=[\d.]+ms asked=(\d+) longest=([\d.]+)ms slow=(\d+)$", text, re.M)
    if not m:
        return ["the call did not end"]
    out = []
    if m[1] != "0":
        out.append(f"the call answered errno {m[1]}")
    if int(m[2]) < 100:
        out.append(f"the other process asked {m[2]} times only")
    if float(m[3]) > most:
        out.append(f"another process waited {m[3]} ms for the kernel lock ({m[4]} waits of 5 ms or more)")
    if fsck:
        out.append(f"e2fsck -fn exit {fsck}")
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
    m = re.search(r"^CF (?:shrink|cut) errno=(\d+) bytes=(-?\d+) of=(\d+) cut=(\d) next=(-?\d+) length=(\d+) wrong=(-?\d+)$", text, re.M)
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


OURS = {"shrink": judge_shrink, "cut": judge_shrink, "offsets": judge_offsets, "position": judge_position, "self": judge_self, "sibling": judge_sibling}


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


def mode_said(name, text, through):
    """Stops a row whose volume was not mounted from the fstab, or not written as the row says."""
    said = re.findall(r"^fstab: /dev/vda on /mnt: .*$", text, re.M)
    if len(said) != 1 or ("write-through" in said[0]) != through:
        raise ToolError(f"{name}: the volume should be written {'through' if through else 'back'}, and the kernel says {said or 'nothing'}")


def boot(repo, work, out, who, image, args, until, limit, two=None, through=False):
    """One guest with its disk held to `limit` (and `two`, a second one, to nothing), ended by us when `until` is in its serial."""
    out.mkdir(parents=True)
    serial = out / "serial"
    drive = ["-drive", f"file={image},if=none,id=d0,format=raw,cache=writeback{LIMITS[limit]}",
             "-device", "virtio-blk-pci,drive=d0,write-cache=on"]
    if two:
        drive += ["-drive", f"file={two},if=none,id=d1,format=raw,cache=writeback", "-device", "virtio-blk-pci,drive=d1,write-cache=on"]
    (out / "run").write_text("/bin/full-cache " + " ".join(args) + "\n")
    (out / "fstab").write_text("".join(f"/dev/{d} {at} {args[0]} {'sync' if through else 'defaults'} 0 0\n"
                                       for d, at in (("vda", "/mnt"), ("vdb", "/two"))[:2 if two else 1]))
    cpio = out / "cf.cpio"
    tool(out, repo / "tools/mkinitramfs", cpio, "/mnt/:755", "/two/:755", "/dev/:755", f"/bin/full-cache={work / 'full-cache'}:755",
         f"/etc/pax-run={out / 'run'}:644", f"/etc/fstab={out / 'fstab'}:644")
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
    if who == "pax":
        mode_said(out.parent.name, text, through)
    return text


def image_mib(kind):
    """The size of a row's volume: one that holds /src and what is copied of it at one time, else what the writes need."""
    copies = {"copy": 768, "delete": 768, "again": 384, "hold-copy": 384}
    small = ("map", "nospace") + TWO + MEDDLED + SIZED + tuple(h for h in HOLDS if h not in ("hold-copy", "hold-msync-wide"))
    return copies.get(kind, 128 if kind in small else 256)


def run_row(repo, work, name, who, fs, kind, pieces, limit):
    out = work / "cf" / name
    shutil.rmtree(out, ignore_errors=True)
    tree = out / "tree"
    tree.mkdir(parents=True)
    if kind in ("copy", "delete", "again", "hold-copy"):
        (tree / "src").write_bytes(source(SRC))
    image = out / "disk.img"
    tool(out, "mke2fs", "-q", "-F", "-t", "ext4", "-b", 4096, "-I", 256, "-O",
         PROFILE + ("" if fs == "ext4" else ",^extent"), "-J", "size=16", "-E", "lazy_itable_init=0,lazy_journal_init=0",
         "-d", tree, image, f"{image_mib(kind)}M")
    tool(out, "e2fsck", "-fn", image)
    if PIECES[pieces]:
        in_pieces(out, image, PIECES[pieces])
    measured = None
    two = out / "two.img" if kind in TWO else None
    if two:
        shutil.copy(image, two)
    n = {"map": MAP_MIB, "nospace": MAP_MIB, "again": ROUNDS.get(limit), "shrink": SHRINK_MIB, "cut": SHRINK_MIB, "offsets": SHRINK_MIB,
         "position": SHRINK_MIB, "self": SHRINK_MIB, "sibling": SIBLING_S}
    n = n.get(kind, TWO_MIB if two else MAP_MIB if kind in MEDDLED + HOLDS + SIZED else N)
    text = boot(repo, work, out / "guest", who, image, [fs, kind, str(n)], UNTIL[kind], limit, two, name.endswith(THROUGH))
    (work / "results" / f"{name}.serial.txt").write_text(text)
    first = 0  # the pages of the first volume's file that are not there
    if two:
        tool(out, "e2fsck", "-fy", image, ok=None)
        tool(out, "debugfs", "-R", f"dump /m {out / 'm'}", image)
        got = ((out / "m").read_bytes() if (out / "m").exists() else b"").ljust(TWO_MIB << 20, b"\0")
        first = sum(got[k * 4096:(k + 1) * 4096] != bytes([k % 251 + 1]) * 4096 for k in range(TWO_MIB * 256))
        image = two  # what is judged below is on the second volume
    if kind in ("map", "nospace") + MEDDLED + TWO:
        tool(out, "e2fsck", "-fy", image, ok=None)  # the replay, on the host
    rc, fsck = tool(out, "e2fsck", "-fn", image, ok=None)
    (work / "results" / f"{name}.e2fsck.txt").write_text(fsck)
    if kind in ("map",) + MEDDLED + TWO:
        size, what = (64 * 4096, "n") if kind == "next" or two else (MAP_MIB << 20, "m")
        dump = out / what
        tool(out, "debugfs", "-R", f"dump /{what} {dump}", image)
        got = (dump.read_bytes() if dump.exists() else b"").ljust(size, b"\0")  # a hole at the end may be left off
        wrong = sum(got[k * 4096:(k + 1) * 4096] != bytes([0xEE if kind == "late" and k == 0 else k % 251 + 1]) * 4096 for k in range(size // 4096))
        why = judge_map(text, wrong, rc) if kind == "map" else judge_meddled(text, kind, wrong, rc)
        if first:
            why.append(f"{first} pages of the first volume's file are not on its disk")
        if kind in ("gone", "worn") and who == "linux":
            why = [w for w in why if not w.startswith("the other's step")]
        if kind in TWO + ("late",):
            print(f"NOTE {name} {' '.join(re.findall(r'^CF times (.*)$', text, re.M)) or 'no times'}", flush=True)
        if kind == "map":
            said = re.search(r"^CF synced (.*)$", text, re.M)  # an error is a pass too: which of the two it was
            print(f"NOTE {name} {said[1] if said else 'no answer'}, {wrong} of {MAP_MIB * 256} pages not on the disk", flush=True)
    elif kind == "nospace":
        why = judge_nospace(text, rc)
    elif kind in OURS:
        why = OURS[kind](text, rc)
        if not re.search(r"^CF umount errno=0$", text, re.M):
            why.append("the volume was not unmounted")
        if who == "linux" and kind == "position" and re.search(r"^CF position .*$", text, re.M):
            measured, why = f"judged as PAX's row it would say: {'; '.join(why) or 'nothing'}", []
        print(f"NOTE {name} " + " | ".join(re.findall(rf"^CF ({kind} .*)$", text, re.M)), flush=True)
    elif kind in HOLDS + SIZED:
        why = judge_hold(text, rc, most_ms(who, kind))
        if kind in SIZED:
            why = [w for w in why if not w.startswith("another process waited")]
        said = re.search(r"^CF hold (.*)$", text, re.M)
        print(f"NOTE {name} {said[1] if said else 'no answer'}", flush=True)
    elif kind == "again":
        why = judge_again(text, ROUNDS[limit], rc)
    else:
        why = judge_copy(text, rc, 2 * N if kind == "copy" else N, kind == "copy")
    shutil.rmtree(out)
    tries = re.search(r"^CF tries=(\d+)$", text, re.M)
    if tries:
        print(f"NOTE {name} the other's step was tried {tries[1]} times", flush=True)
    waits = re.findall(r"^CF full-waits (.*)$", text, re.M)
    if measured:
        print(f"MEASURED {name}: {measured}", flush=True)
        return True
    if who == "pax":
        print(f"NOTE {name} full-waits {' '.join(waits)}", flush=True)
    word = "FAIL" if why else ("MEASURED" if kind in SIZED else "CONTROL" if who == "linux" else "PASS")
    fine = (f"no answer later than {most_ms(who, kind)} ms" if kind in HOLDS else "its size in the note above" if kind in SIZED else
            "waited for the disk, whole and clean" if kind in ("copy", "delete") else "no page missing without an error, clean")
    print(f"{word} {name}: " + ("; ".join(why) if why else fine), flush=True)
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


def said_well(kind, limit):
    """What a guest prints when a row of this kind goes well."""
    if kind in ("copy", "delete"):
        by = ["copy_file_range"] * N + ["sendfile"] * N if kind == "copy" else ["write"] * N
        return ("".join(f"CF copy {k} by={b} errno=0 bytes=9 of=9 calls=1\nCF compare {k} equal\n" for k, b in enumerate(by))
                + "CF last errno=0 bytes=9 of=9\nCF full-waits copies=0\nCF unlinked refused=0\nCF free before=7 after=7\nCF umount errno=0\nCF end\n")
    if kind == "again":
        n = ROUNDS[limit]
        return f"CF again rounds={n} errors=0 short=0 calls={n}\nCF full-waits copies=0\nCF free before=7 after=7\nCF end\n"
    if kind in MEDDLED + TWO:
        return f"CF {kind} errno=0 during=1\n"
    if kind in HOLDS + SIZED:
        return f"CF hold {kind[5:]} errno=0 took=600.0ms asked=5000 longest=0.4ms slow=0\nCF end\n"
    return {"map": "CF synced msync=0 fsync=0\n",
            "nospace": "CF filled errno=28 bytes=9\nCF synced msync=28 fsync=0\n",
            "shrink": "CF shrink errno=0 bytes=9 of=48 cut=1 next=0 length=9 wrong=-1\nCF umount errno=0\nCF end\n",
            "cut": "CF cut errno=0 bytes=9 of=48 cut=1 next=0 length=9 wrong=-1\nCF umount errno=0\nCF end\n",
            "offsets": "CF offsets errno=0 bytes=9 of=9 moved=1 from=9 to=9 length=9 wrong=-1\nCF umount errno=0\nCF end\n",
            "position": "CF position errno=0 bytes=9 of=9 written=1 page=4 length=4105 wrong=-1\nCF umount errno=0\nCF end\n",
            "self": "CF self errno=0 bytes=9 of=9 from=9 to=18 length=18 wrong=-1\nCF umount errno=0\nCF end\n",
            "sibling": "CF sibling copying=0 errno=0 calls=0 bytes=0 asked=9 late=1 most_us=40000\n"
                       "CF sibling copying=1 errno=0 calls=3 bytes=9 asked=9 late=1 most_us=40000\nCF umount errno=0\nCF end\n"}[kind]


def rehearse():
    """Every row through `run_row` and `boot` with stand-ins for the disk tools and the machine alone: a row whose tables
    lack an entry stops here, not after a kernel was built. Each passes on a good guest and fails on a dirty volume."""
    real = {k: globals()[k] for k in ("tool", "in_pieces", "source", "subprocess")}
    kernel, now, lines = os.environ.get("PAX_LINUX_KERNEL"), {}, []

    def a_tool(_work, name, *args, ok=(0,)):
        name = Path(str(name)).name
        if name == "mke2fs":
            Path(args[-2]).write_bytes(b"\0")
        elif name == "debugfs":
            path = Path(str(args[args.index("-R") + 1]).split()[2])
            pages = 64 if path.name == "n" else MAP_MIB * 256
            path.write_bytes(b"".join(bytes([0xEE if now["kind"] == "late" and k == 0 else k % 251 + 1]) * 4096 for k in range(pages)))
        return (now["fsck"] if name == "e2fsck" and "-fn" in args and ok is None else 0), ""

    class Machine:
        PIPE = STDOUT = DEVNULL = None

        def __init__(self, argv, **_kw):
            now["argv"] = " ".join(argv)
            serial = argv[argv.index("--serial") + 1] if "--serial" in argv else next(a[5:] for a in argv if a.startswith("file:"))
            kernel_says = f"fstab: /dev/vda on /mnt: ext4, read-write, data=ordered{', write-through' if now['through'] else ''}\n"
            Path(serial).write_text(kernel_says + said_well(now["kind"], now["limit"]))

        poll = staticmethod(lambda: None)
        terminate = staticmethod(lambda: None)
        wait = staticmethod(lambda timeout: 0)
    Machine.Popen = Machine
    with tempfile.TemporaryDirectory() as t:
        work = Path(t)
        (work / "results").mkdir()
        globals().update(tool=a_tool, in_pieces=lambda *_a: None, source=lambda _n: b"", subprocess=Machine,
                         print=lambda line, **_kw: lines.append(line))
        os.environ["PAX_LINUX_KERNEL"] = __file__
        try:
            for row in ROWS:
                for fsck in (0, 4):
                    now.update(kind=row[3], limit=row[5], fsck=fsck, through=row[0].endswith(THROUGH))
                    lines.clear()
                    good = run_row(work, work, *row)
                    word = lines[-1].split()[0]
                    measured = row[0] == "CF-position-ext4-linux"
                    want = "MEASURED" if measured or (not fsck and row[3] in SIZED) else "FAIL" if fsck else "CONTROL" if row[1] == "linux" else "PASS"
                    assert word == want and good == (word != "FAIL"), (row, fsck, lines)
                    assert f"id=d0,format=raw,cache=writeback{LIMITS[row[5]]}" in now["argv"] and ("id=d1" in now["argv"]) == (row[3] in TWO), row
        finally:
            for k in ("tool", "in_pieces", "source", "subprocess"):
                globals()[k] = real[k]
            del globals()["print"]
            if kernel is None:
                del os.environ["PAX_LINUX_KERNEL"]
            else:
                os.environ["PAX_LINUX_KERNEL"] = kernel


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
    done = "CF late errno=0 during=1\n"
    assert judge_meddled(done, "late", 0, 0) == [] and judge_meddled(done, "next", 0, 0)
    for old, new, wrong, fsck in (("during=1", "during=0", 0, 0), ("errno=0", "errno=5", 0, 0), ("late", "late", 1, 0), ("late", "late", 0, 4)):
        assert len(judge_meddled(done.replace(old, new), "late", wrong, fsck)) == 1
    full = "CF filled errno=28 bytes=9\nCF synced msync=28 fsync=0\n"
    held = "CF hold fsync errno=0 took=600.0ms asked=5000 longest=0.4ms slow=0\n"
    assert judge_hold(held, 0) == [] and judge_hold(held, 4) and judge_hold("", 0)
    for name, _who, _fs, kind, _pieces, _limit in ROWS:  # /src, a copy of it, and the journal's 16 MiB with the inodes' 9
        assert kind not in ("copy", "delete", "again", "hold-copy") or image_mib(kind) << 20 > 2 * SRC + (25 << 20), name
    assert most_ms("pax", "hold-sync") < most_ms("pax", "hold-copy") and judge_hold(held.replace("0.4", "28.0"), 0, SYNC_MS) and not judge_hold(held.replace("0.4", "28.0"), 0)
    for old, new in (("errno=0", "errno=5"), ("asked=5000", "asked=9"), ("longest=0.4", "longest=512.0")):
        assert len(judge_hold(held.replace(old, new), 0)) == 1, old
    assert judge_nospace(full, 0) == [] and judge_nospace(full, 4) and judge_nospace(full.replace("=28 f", "=0 f"), 0)
    assert judge_nospace(full.replace("errno=28", "errno=5"), 0) and judge_nospace("", 0)
    cut = "CF shrink errno=0 bytes=9 of=48 cut=1 next=0 length=9 wrong=-1\nCF end\n"
    assert judge_shrink(cut, 0) == [] and judge_shrink(cut, 4) and judge_shrink("", 0)
    for old, new in (("errno=0", "errno=5"), ("bytes=9 ", "bytes=48 "), ("wrong=-1", "wrong=4"), ("next=0", "next=7"),
                     ("length=9", "length=8"), ("cut=1", "cut=0")):
        assert judge_shrink(cut.replace(old, new), 0), old
    for text, through in (("", False), ("fstab: /dev/vda on /mnt: ext4, read-write, data=ordered, write-through\n", False),
                          ("fstab: /dev/vda on /mnt: ext4, read-write\n", True)):
        try:
            mode_said("x", text, through)
        except ToolError:
            continue
        raise AssertionError("a volume written otherwise passed")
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
    assert len(source(SRC)) == SRC and len(ROWS) == 79
    rehearse()
    print("PASS CF-selftest: the judges, and seventy-nine rows from end to end with no machine")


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
