#!/usr/bin/env python3
"""stop.py: a plain ext2 volume whose disk refuses a write of its metadata, or of data new to a file, stops there.

    stop.py KERNEL WORK --label NAME [--rows ROW,...] [--accel auto|kvm|tcg] [--firmware bios|uefi]
    stop.py --selftest       the judge on lines made up here, each planted fault seen
    stop.py --plant KERNEL_DIR NAME  one fault put into a copy of kernel/, for a test build (PLANTS)
    stop.py --images DIR     every row's images and rule files with the real e2fsprogs, no guest

Nothing after the first refused write reaches the disk, whatever is queued: what is there is what a power cut at that moment
leaves. QEMU's blkdebug refuses the blocks a row names. stop.c makes the change; a second boot without faults reads every name.
PAX mounts every volume from its fstab, as an installed system does, and writes back; `through` has the option `sync`.

  change-OP-KIND   OP is rename (over a name), unlink, create, mkdir, rmdir, truncate or link; KIND the refused blocks: dir
                   (the directory's), itable, bbmap, ibmap (the bitmaps), gdt, sb (the superblock, from the second write on:
                   the mount's own lands). Three kinds a boot, a volume each.
  through          rename over a name, the directory's block refused, each block awaited as it is written: the call itself may
                   answer EIO.
  queued           a new file's inode is refused in one ordered write while a second, which has only the directory, waits
                   behind it on a slow disk: the name must not reach the disk.
  cleanup          a new file's indirect block is refused in the first of two ordered runs; the first holds a directory a name was
                   taken out of, the second the inode that name led to, freed. The second passes by the directory's block,
                   whose copy the first still has: it must not go out when the first fails. On a slow disk, and the machine
                   is ended when syncfs has answered: what is on the disk then is what counts, not what a later turn mends.
  data             a new file's blocks refused, fsync of it.
  remount          after the stop: read-only 0, read-write EROFS, and the superblock still says not clean.
  pair             two partitions of one disk: the other goes on.
  hiccup           the directory's block refused once: nothing is lost and nothing is said.
  over             a block that is the file's own already, written anew in place and refused: an error for that file, and the
                   volume goes on.
  early            MEASURED: a new file whose inode an ordered write takes to the disk before its data is tried. What the file
                   then holds is said, not judged: ext2 orders no data, with or without a refused write.

Wanted where a write was refused (vdX's errors in the halt's lines are not 0):
  ANSWERS   the change itself 0; fsync and syncfs EIO, then and after a turn; a later create, chmod and open for writing EROFS;
            the unmount 0; one line naming the block, and no other of the volume's. Where the change does not touch the
            refused block (LATER) the first write to refuse is that of the later create: all is 0 until the turn after it.
  UNMOUNT   the unmount says how many blocks the disk does not have, and that the volume was not cleanly unmounted
  DISK      e2fsck -fn asks about nothing but what is marked in use without an owner (`leaks`)
  NAMES     each name of /d opens and is whole, or is not there; no byte of a deleted file in any.
            A file being shortened whose inode is refused keeps its old length, zeros where the rest was, and more blocks in
            its count than it has: its indirect block is written before its inode. A power cut there leaves the same.
and where none was (a change that does not touch the refused block): every answer 0 and e2fsck clean.
"""
import argparse
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
G = runpy.run_path(str(HERE / "giveup.py"))
M = G["M"]
MIB = 1 << 20
KINDS = ("dir", "itable", "bbmap", "ibmap", "gdt", "sb")
OPS = ("rename", "unlink", "create", "mkdir", "rmdir", "truncate", "link")
# row: what stop.c is asked, and the refused kind of each of its volumes
ROWS = {f"change-{op}-{'-'.join(kinds)}": (f"change {op}", kinds) for op in OPS for kinds in (KINDS[:3], KINDS[3:])}
ROWS |= {"through": ("change rename", ("dir",)), "queued": ("queued", ("itable-new",)), "cleanup": ("cleanup", ("indirect",)), "data": ("data", ("free",)), "early": ("early", ("free",)),
         "over": ("over", ("own",)), "remount": ("remount", ("dir",)), "hiccup": ("change rename", ("once",)), "pair": ("pair", ("part", "none"))}
# a change that leaves the block of this kind as it is, though the empty file made after it does not
LATER = {("truncate", "ibmap"), ("link", "ibmap"), ("link", "gdt"), ("link", "sb")}
FILES = {"a": b"a\n", "b": b"b\n", "c": b"c\n", "g": b"g\n", "f1": b"1\n", "f2": b"2\n"}
T = 128 << 10
MBR_START = 2048  # the first partition's sector; the second follows it
SIZE = 16 * MIB


# name: the file, the text, what stands there instead, and the rows that must turn red
BLOCK = "block/block.lu"
SAID = {"dir": "a directory block", "once": "", "part": "a directory block", "itable": "an inode table block", "itable-new": "an inode table block",
        "free": "a file's new data", "indirect": "an indirect block or a symbolic link's block"} | dict.fromkeys(("bbmap", "ibmap", "gdt", "sb"), "a bitmap, group descriptor or superblock block")
PLANTS = {
    "queued-goes-on": (BLOCK, "        } else if ew(e, E_TAG) & EF_VITAL != 0 && dw(ew(e, E_DEV), D_FLAGS) & F_STOPPED != 0 {", "        } else if false {", "queued,cleanup"),
    "no-second-try": (BLOCK, "    if home && c0 >= rd(f + CH_TWICE * 8) {", "    if false {", "hiccup"),
    "old-data-shown": (BLOCK, "        put_hw(s, H_FLAGS, hw(s, H_FLAGS) | B_NEW)", "        let _n = s", "data"),
    "overwrite-stops": (BLOCK, "    f & (B_META | B_JMETA) == B_META || f & (B_NEW | B_DATA) == (B_NEW | B_DATA)", "    f & (B_META | B_JMETA) == B_META || f & B_DATA != 0", "over"),
    "unmount-as-ever": ("ext2/ext2.lu", "        return unmount_stopped(v)", "        let _n = v", "change-rename-dir-itable-bbmap"),
}


def layout(img):
    text = M["run"](["dumpe2fs", img])

    def one(p):
        return [int(x) for x in re.search(p, text).groups() if x]
    lo, hi = one(r"Inode table at (\d+)-(\d+)")
    free = []
    for m in re.finditer(r"^\s+Free blocks: (.*)$", text, re.M):
        for part in filter(None, m[1].replace(" ", "").split(",")):
            a, _, b = part.partition("-")
            free += range(int(a), int(b or a) + 1)
    free_inode = int(re.search(r"^\s+Free inodes: (\d+)", text, re.M)[1])
    return {"bbmap": one(r"Block bitmap at (\d+)"), "ibmap": one(r"Inode bitmap at (\d+)"), "itable": list(range(lo, hi + 1)),
            "gdt": one(r"Group descriptors at (\d+)"), "sb": [0], "free": free, "indirect": free[12:13], "itable-new": [lo + (free_inode - 1) // 16]}


def volume(d, name):
    """An ext2 volume with /d, its free blocks full of a deleted file's S."""
    seed = d / "seed"
    (seed / "d/e").mkdir(parents=True)
    (seed / "p").mkdir()
    for k in range(48):
        (seed / "p" / f"p{k}").write_bytes(b"p\n")
    for f, text in FILES.items():
        (seed / "d" / f).write_bytes(text)
    (seed / "d/t").write_bytes(b"T" * T)
    (seed / "secret").write_bytes(b"S" * (13 * MIB))
    img = d / name
    with img.open("wb") as f:
        f.truncate(SIZE)
    M["run"](["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-I", "256", "-N", "256", "-m", "0", "-O", "^resize_inode,^dir_index",
              "-E", "nodiscard", "-d", seed, img])
    M["run"](["debugfs", "-w", "-R", "rm /secret", img])
    G["shutil"].rmtree(seed)
    return img


def rules(kind, img, start=0):
    """blkdebug's rules for the refused blocks of `kind`; `start` the volume's first sector on the disk."""
    if kind == "none":
        return ""
    if kind in ("dir", "once", "part"):
        blocks = [int(w) for w in M["run"](["debugfs", "-R", "blocks /d", img]).split() if w.isdigit()]
    elif kind == "own":
        blocks = G["data_blocks"](img, "/d/t", 1)
    else:
        blocks = layout(img)[kind]
    text = '[set-state]\nevent = "write_aio"\nstate = "1"\nnew_state = "2"\n\n' if kind == "sb" else ""
    more = 'state = "2"\n' if kind == "sb" else 'once = "on"\n' if kind == "once" else ""
    return text + "".join(f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nsector = "{start + b * 8}"\n'
                          f'immediately = "off"\n{more}\n' for b in blocks)


def pair_disk(d, imgs):
    """An MBR disk of the two volumes, one partition each."""
    disk, n = d / "pair.img", SIZE // 512
    head = bytearray(MBR_START * 512)
    for k in range(2):
        e = 446 + 16 * k
        head[e + 4] = 0x83
        head[e + 8:e + 12] = (MBR_START + k * n).to_bytes(4, "little")
        head[e + 12:e + 16] = n.to_bytes(4, "little")
    head[440:444] = b"stop"
    head[510:512] = b"\x55\xaa"
    disk.write_bytes(bytes(head) + b"".join(i.read_bytes() for i in imgs))
    return disk


def leaks(text, short=False):
    """The lines of an `e2fsck -fn` that say more than: marked in use, or counted, without an owner; `short`: or an inode
    that counts more blocks than it has."""
    bad = []
    for line in text.splitlines():
        m = re.match(r"^(Block|Inode) bitmap differences: (.*)$", line)
        if m:
            if "+" in m[2]:
                bad.append(line)
            continue
        m = re.match(r"^Inode (\d+) ref count is (\d+), should be (\d+)\.", line)
        if m:
            if int(m[2]) < int(m[3]):
                bad.append(line)
            continue
        if re.search(r"^Unattached (zero-length )?inode|^Free (blocks|inodes) count wrong|^Directories count wrong|^(Deleted|Unused) inode \d+ has zero dtime|"
                     r"^Connect to /lost\+found\? no|^Fix\? no|^Clear\? no|^Padding at end of", line):
            continue
        m = re.match(r"^Inode \d+, i_blocks is (\d+), should be (\d+)\.", line)
        if short and m and int(m[1]) > int(m[2]):
            continue
        if re.search(r"\? +no\b|has deleted/unused inode|multiply-claimed|illegal|invalid|corrupt|bad ", line, re.I):
            bad.append(line)
    return bad


def whole(name, fact, short=False):
    """Whether what a second boot read under a name is whole. `fact`: errno, size, read, first, last, foreign; None for a directory. `short`: t may be half cut."""
    if fact is None:
        return name in ("e", "m")
    er, size, read, first, last, foreign = fact
    if er or read != size or foreign:
        return False
    if name in ("a", "l"):
        return size == 2 and chr(first) in "ab"
    if name in ("b", "c", "g"):
        return size == 2 and chr(first) == name
    if name in ("f1", "f2"):
        return size == 2 and chr(first) == name[1]
    if name == "t":
        return size in (5, T) and first in (ord("T"), ord("o")) and (last == ord("T") or (short and size == T and last == 0))
    return name == "n" and (size == 0 or (size == 5000 and first == last == ord("n")))


def names(text, v):
    out = {m[0]: tuple(int(x) for x in m[1:]) for m in re.findall(
        rf"^STOP v{v} name (\S+) errno=(\d+) size=(\d+) read=(\d+) first=(\d+) last=(\d+) foreign=(\d+)$", text, re.M)}
    return out | {m[0]: None if m[1] == "0" else (int(m[1]), 0, 0, 0, 0, 0) for m in re.findall(rf"^STOP v{v} name (\S+) errno=(\d+) dir$", text, re.M)}


def judge(row, what, kind, v, disk, text, fsck, text2, state=""):
    """[(bound, whether it holds, what was seen)] for volume `v`, whose device is `disk`."""
    f = {m[0]: int(m[1]) for m in re.findall(rf"^STOP v{v} (\w+)=(\d+)$", text, re.M)}
    m = re.search(rf"^block: {disk.rstrip('0123456789')}: \d+ reads .*?, (\d+) errors", text, re.M)
    refused = int(m[1]) if m else -1
    mode = re.findall(rf"^fstab: /dev/{disk} on /v{v}: .*$", text, re.M)
    right = len(mode) == 1 and ("write-through" in mode[0]) == (row == "through")
    lines = re.findall(rf"^ext2: {disk}: block (\d+), (.+), refused by the disk: the volume is read-only until it is unmounted$", text, re.M)
    first = what.split()[-1]
    out = [("RAN", "STOP DONE" in text and refused >= 0 and f.get("mount") == 0 and right and "PANIC" not in text,
            f"errors={refused} mount={f.get('mount')} {mode}")]

    def answers(want):
        wrong = [f"{k}={f.get(k)} (want {w})" for k, w in want.items() if f.get(k) != w]
        return not wrong, "; ".join(wrong) or " ".join(f"{k}={w}" for k, w in want.items())
    got = names(text2, v)
    here = f"STOP v{v} read-all" in text2
    short = (what, kind) == ("change truncate", "itable")
    broken = [f"{n} {x}" for n, x in got.items() if not whole(n, x, short)]
    kept = [n for n in ("c", "t") if n not in got]  # names no row takes away
    if kind == "own":
        ok, said = answers({"fsyncn": 5, "create": 0, "late": 0, "chmod": 0, "openw": 0})
        out += [("ANSWERS", ok and not lines, f"{said} lines={lines}"), ("NAMES", here and not broken and not kept and "n" in got, f"{broken} missing={kept}")]
        out.append(("DISK", not leaks(fsck), str(leaks(fsck)[:3])))
        return out
    if first == "cleanup":  # the machine is ended: no halt line, no unmount
        ok, said = answers({"create": 0, "unlink1": 0, "unlink2": 0, "fsync1": 5, "syncfs1": 5, "chmod": 30})
        return [("RAN", "STOP CUT" in text and f.get("mount") == 0 and right and "PANIC" not in text, f"mount={f.get('mount')} {mode}"),
                ("ANSWERS", ok and [k for _b, k in lines] == [SAID[kind]], f"{said} lines={lines}"),
                ("DISK", not leaks(fsck), str(leaks(fsck)[:3])), ("NAMES", here and not broken and not kept, f"{broken} missing={kept}")]
    changed = {"queued": {"create": 0, "unlink1": 0, "unlink2": 0}, "data": {"create": 0}, "early": {"create": 0, "unlink": 0},
               "remount": {"rename": 0}, "pair": {"rename": 0}}.get(first, {first: 0})
    if row == "through":
        changed = {"rename": f.get("rename") if f.get("rename") in (0, 5) else 0}
    stopped = kind != "none" and refused > 0
    if kind == "once":
        out.append(("ONCE", refused == 1, f"errors={refused}"))
        stopped = False
    if kind in ("itable-new", "free", "part") or first == "remount" or row == "through":
        out.append(("REFUSED", refused > 0, f"errors={refused}"))
    if stopped and first == "remount":
        want = changed | {"fsync0": 5, "ro": 0, "rw": 30, "fsync1": 5, "late": 30, "umount": 0}
        out.append(("NOTCLEAN", "not clean" in state, state))
    elif stopped:
        want = changed | {"fsync1": 5, "syncfs1": 5, "late": 30, "chmod": 30, "openw": 30, "fsync2": 5, "syncfs2": 5, "umount": 0}
        if first in ("data", "early"):
            want["fsyncn"] = 5
    else:
        want = changed | {"fsync1": 0, "syncfs1": 0, "late": 0, "chmod": 0, "openw": 0, "fsync2": 0, "syncfs2": 0, "umount": 0}
    if (first, kind) in LATER:
        out.append(("REFUSED", refused > 0, f"errors={refused}"))
        want |= {"fsync1": 0, "syncfs1": 0, "late": 0, "chmod": 0, "openw": 0, "fsync2": 5, "syncfs2": 5}
    ok, said = answers(want)
    out.append(("ANSWERS", ok and [k for _b, k in lines] == ([SAID[kind]] if stopped else []), f"{said} lines={lines}"))
    ends = re.findall(rf"^ext2: {disk}: unmounted; ([1-9]\d*) blocks were not written after the disk refused one; not cleanly unmounted: ", text, re.M)
    out.append(("UNMOUNT", len(ends) == (1 if stopped else 0), f"not written: {ends}"))
    if stopped:
        out.append(("DISK", not leaks(fsck, short), str(leaks(fsck, short)[:3])))
    else:
        out.append(("DISK", fsck.startswith("exit 0\n"), fsck[:60].strip().replace("\n", " ")))
    if first == "early":
        out.append(("NAMES", here and not kept and not [b for b in broken if not b.startswith("n ")],
                    f"{broken} missing={kept}; MEASURED: n is {got.get('n', 'not there')}"))
    else:
        out.append(("NAMES", here and not broken and not kept, f"{broken} missing={kept}"))
    return out


def boot_once(args, d, command, devices, name, mounts, cut=False):
    sub = d / name
    sub.mkdir()
    (sub / "fstab").write_text("".join(f"/dev/{disk} /v{v} ext2 {how} 0 0\n" for v, (disk, how) in enumerate(mounts)))
    files = [f"/v{v}/" for v in range(len(mounts))] + [f"/etc/fstab={sub / 'fstab'}:644", f"/bin/stop={args.work / 'stop'}:755"]
    guest = M["Session"](sub, args, M["make_iso"](sub, args.kernel, [f"/bin/stop {command}"], files), devices)
    problem = ""
    try:
        guest.connect()
        guest.wait(r"^STOP CUT$" if cut else r"^STOP DONE$", M["BOOT_S"])
        if not cut:
            guest.wait(r"^halt$", 120)
    except Exception as exc:
        problem = repr(exc)[:300]
    finally:
        try:
            guest.close()
        except Exception as exc:
            (sub / "close.txt").write_text(repr(exc))
    return guest.text().replace("\r", ""), problem


def build(d, row):
    """The row's images, the disk files, their rules, and the guest's names for the volumes."""
    _what, kinds = ROWS[row]
    imgs = [volume(d, f"v{k}.img") for k in range(len(kinds))]
    if row == "pair":
        text = rules("part", imgs[0], MBR_START)
        return imgs, [pair_disk(d, imgs)], [text], ["vda1", "vda2"]
    if row == "queued":
        new, used = layout(imgs[0])["itable-new"][0], [G["inode_block"](imgs[0], p) for p in ("/d", "/d/f1", "/d/f2")]
        if new in used:
            raise RuntimeError(f"queued: the new inode's block {new} holds a changed one too: {used}")
    return imgs, imgs, [rules(k, i) for k, i in zip(kinds, imgs)], [f"vd{'abc'[k]}" for k in range(len(kinds))]


def boot(args, row):
    d = args.work / row
    d.mkdir()
    what, kinds = ROWS[row]
    imgs, disks, texts, names_of = build(d, row)
    slow = ",throttling.iops-write=8" if row in ("queued", "cleanup") else ""
    faulty = ["-smp", "2"]
    for k, (disk, text) in enumerate(zip(disks, texts)):
        cfg = d / f"fault{k}.cfg"
        cfg.write_text(text)
        faulty += ["-drive", f"file=blkdebug:{cfg}:{disk},format=raw,if=none,id=v{k}{slow}", "-device", f"virtio-blk-pci,drive=v{k}"]
    n = len(kinds)
    how = "sync" if row == "through" else "defaults"
    text, problem = boot_once(args, d, f"{what} {n}", faulty, "boot1", [(name, how) for name in names_of], row == "cleanup")
    (d / "boot1.txt").write_text(text)
    fsck, state = [], []
    for k, img in enumerate(imgs):
        if row == "pair":
            with disks[0].open("rb") as f:
                f.seek(MBR_START * 512 + k * SIZE)
                img.write_bytes(f.read(SIZE))
        keep = d / f"fsck{k}.txt"
        G["e2fsck"](img, keep)
        fsck.append(keep.read_text())
        state.append(re.search(r"^Filesystem state:\s*(.*)$", M["run"](["dumpe2fs", "-h", img]), re.M)[1])
    plain = ["-smp", "2"]  # each volume from a disk of its own, the pair's too
    for k, img in enumerate(imgs):
        plain += ["-drive", f"file={img},format=raw,if=none,id=v{k}", "-device", f"virtio-blk-pci,drive=v{k}"]
    text2, problem2 = boot_once(args, d, f"names {n}", plain, "boot2", [(f"vd{'abc'[k]}", "defaults") for k in range(n)])
    (d / "boot2.txt").write_text(text2)
    out = []
    for k in range(n):
        out += [(f"v{k}-{kinds[k]}-{b}", ok, x) for b, ok, x in judge(row, what, kinds[k], k, names_of[k], text, fsck[k], text2, state[k])]
    if problem or problem2:
        out.append(("END", False, f"{problem} second boot: {problem2}"))
    for i in {*imgs, *disks}:
        i.unlink(missing_ok=True)
    return out


def selftest():
    bad = []
    stop = ("fstab: /dev/vda on /v0: ext2, read-write, write-back\nSTOP v0 mount=0\nSTOP v0 rename=0\nSTOP v0 fsync1=5\nSTOP v0 syncfs1=5\nSTOP v0 late=30\n"
            "STOP v0 chmod=30\nSTOP v0 openw=30\nSTOP v0 fsync2=5\nSTOP v0 syncfs2=5\nSTOP v0 umount=0\nSTOP DONE\n"
            "ext2: vda: block 40, a directory block, refused by the disk: the volume is read-only until it is unmounted\n"
            "ext2: vda: unmounted; 3 blocks were not written after the disk refused one; not cleanly unmounted: check it (e2fsck -f) before it is used\n"
            "block: vda: 9 reads (72 sectors), 8 writes (64 sectors), 3 flushes, 2 errors, 0 refused\n")
    leak = "exit 4\nUnattached inode 15\nConnect to /lost+found? no\nInode 15 ref count is 1, should be 0.  Fix? no\nBlock bitmap differences:  -9 -(11--12)\nFix? no\n"
    read = ("STOP v0 name a errno=0 size=2 read=2 first=98 last=10 foreign=0\nSTOP v0 name c errno=0 size=2 read=2 first=99 last=10 foreign=0\n"
            f"STOP v0 name t errno=0 size={T} read={T} first=84 last=84 foreign=0\nSTOP v0 name e errno=0 dir\nSTOP v0 read-all\n")

    def fails(what="change rename", kind="dir", t=stop, k=leak, r=read, s="", row="x"):
        return [b for b, ok, _x in judge(row, what, kind, 0, "vda", t, k, r, s) if not ok]
    if fails():
        bad.append(f"a right stop judged {fails()}")
    for old, new, want in (("rename=0", "rename=5", "ANSWERS"), ("fsync1=5", "fsync1=0", "ANSWERS"), ("late=30", "late=0", "ANSWERS"), ("umount=0", "umount=5", "ANSWERS"),
                           ("syncfs2=5", "syncfs2=0", "ANSWERS"), ("ext2: vda: block 40", "ext2: vda: blok 40", "ANSWERS"), ("a directory block", "an inode table block", "ANSWERS"), ("STOP DONE", "STOP", "RAN"),
                           ("write-back", "write-through", "RAN"), ("fstab: /dev/vda", "fstab: /dev/vdb", "RAN")):
        if fails(t=stop.replace(old, new)) != [want]:
            bad.append(f"{old} -> {new}: {fails(t=stop.replace(old, new))}")
    if fails(t=stop.replace("write-back", "write-through").replace("rename=0", "rename=5"), row="through"):
        bad.append("the row written through")
    for line in ("Entry 'g' in /d (12) has deleted/unused inode 15.  Clear? no", "Block bitmap differences:  +9 -11", "Inode 15 ref count is 1, should be 2.  Fix? no",
                 "Inode bitmap differences:  +15", "Multiply-claimed block(s) in inode 15: 9"):
        if fails(k=leak + line + "\n") != ["DISK"]:
            bad.append(f"passed: {line}")
    for old, new in (("name a errno=0 size=2", "name a errno=5 size=2"), ("first=99", "first=83"), ("last=84 foreign=0", "last=84 foreign=9"), ("name c", "name x"),
                     ("STOP v0 read-all", "")):
        if fails(r=read.replace(old, new)) != ["NAMES"]:
            bad.append(f"a second boot passed with {old} -> {new}")
    quiet = re.sub(r"^ext2:.*\n", "", re.sub(r"=(5|30)$", "=0", stop, flags=re.M), flags=re.M)
    none, once = quiet.replace("2 errors", "0 errors"), quiet.replace("2 errors", "1 errors")
    if fails(kind="gdt", t=none, k="exit 0\n") or fails(kind="gdt", t=none) != ["DISK"]:
        bad.append("a change that touches nothing refused")
    for kind in KINDS:  # the kernel's words for each kind, a comma in one of them
        if fails(kind=kind, t=stop.replace("a directory block", SAID[kind])) or fails(kind=kind, t=re.sub(r"^ext2:.*, refused by.*\n", "", stop, flags=re.M)) != ["ANSWERS"]:
            bad.append(f"the line for {kind}")
    if fails(t=re.sub(r"^ext2: vda: unmounted.*\n", "", stop, flags=re.M)) != ["UNMOUNT"]:
        bad.append("an unmount that says nothing")
    after = re.sub(r"(fsync1|syncfs1|late|chmod|openw)=\d+", r"\1=0", stop.replace("rename=0", "link=0")).replace("a directory block", SAID["gdt"])
    if fails("change link", "gdt", after) or fails("change link", "gdt", after.replace("fsync2=5", "fsync2=0")) != ["ANSWERS"] or \
            fails("change link", "gdt", after.replace("2 errors", "0 errors")) != ["REFUSED", "ANSWERS", "UNMOUNT", "DISK"] or "ANSWERS" not in fails("change link", "itable", after):
        bad.append("a change that leaves the refused block to a later one")
    half, count = read.replace("last=84", "last=0"), leak + "Inode 20, i_blocks is 264, should be 104.  Fix? no\n"
    cut = stop.replace("rename=0", "truncate=0").replace("a directory block", SAID["itable"])
    if fails("change truncate", "itable", cut, count, half) or fails(k=count, r=half) != ["DISK", "NAMES"] or \
            fails("change truncate", "itable", cut, count.replace("is 264, should be 104", "is 104, should be 264"), half) != ["DISK"] or \
            fails("change truncate", "itable", cut, count, half.replace("foreign=0", "foreign=9")) != ["NAMES"]:
        bad.append("a file half cut")
    source = (HERE.parents[1] / "kernel/ext2/ext2.lu").read_text()
    if any(f'log.put("{w}")' not in source for w in SAID.values() if w):
        bad.append("kernel/ext2 has other words for a refused block")
    if fails(kind="once", t=once, k="exit 0\n") or fails(kind="once") != ["ONCE", "ANSWERS", "UNMOUNT", "DISK"]:
        bad.append(f"the hiccup: {fails(kind='once')}")
    again = stop.replace("STOP v0 fsync1=5\n", "STOP v0 fsync0=5\nSTOP v0 ro=0\nSTOP v0 rw=30\nSTOP v0 fsync1=5\n")
    if fails("remount", t=again, s="not clean") or fails("remount", t=again, s="clean") != ["NOTCLEAN"] or fails("remount", t=again.replace("rw=30", "rw=0"), s="not clean") != ["ANSWERS"]:
        bad.append("the remount")
    gone = ("fstab: /dev/vda on /v0: ext2, read-write, write-back\nSTOP v0 mount=0\nSTOP v0 create=0\nSTOP v0 unlink1=0\nSTOP v0 unlink2=0\nSTOP v0 fsync1=5\nSTOP v0 syncfs1=5\n"
            f"ext2: vda: block 90, {SAID['indirect']}, refused by the disk: the volume is read-only until it is unmounted\nSTOP v0 chmod=30\nSTOP CUT\n")
    if fails("cleanup", "indirect", gone) or fails("cleanup", "indirect", gone.replace("STOP CUT", "")) != ["RAN"] or \
            fails("cleanup", "indirect", gone.replace("unlink2=0", "unlink2=30")) != ["ANSWERS"] or \
            fails("cleanup", "indirect", gone, leak + "Entry 'g' in /d (12) has deleted/unused inode 15.  Clear? no\n") != ["DISK"]:
        bad.append(f"the cleanup: {fails('cleanup', 'indirect', gone)}")
    over = none.replace("STOP v0 rename=0", "STOP v0 fsyncn=5\nSTOP v0 create=0")
    new = read + "STOP v0 name n errno=0 size=5000 read=5000 first=110 last=110 foreign=0\n"
    if fails("over", "own", over, "exit 0\n", new) or fails("over", "own", over, "exit 0\n") != ["NAMES"] or fails("over", "own", stop) != ["ANSWERS", "NAMES"]:
        bad.append("the overwrite")
    real = globals()["layout"]
    globals()["layout"] = lambda _i: {"sb": [0]}
    if "[set-state]" not in rules("sb", None) or len(ROWS) != 23:
        bad.append(f"the superblock's rules, or {len(ROWS)} rows")
    globals()["layout"] = real
    kernel = HERE.parents[1] / "kernel"
    for name, (path, old, _new, row) in PLANTS.items():
        if (kernel / path).read_text().count(old) != 1 or set(row.split(",")) - set(ROWS):
            bad.append(f"the plant {name}")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("stop selftest: FAIL " + b)
        print(f"stop selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    if argv[1:2] == ["--plant"] and len(argv) == 4 and argv[3] in PLANTS:
        path, old, new, row = PLANTS[argv[3]]
        p = Path(argv[2]) / path
        s = p.read_text()
        if s.count(old) != 1:
            print(f"stop: the plant {argv[3]} finds {s.count(old)} places")
            return 2
        p.write_text(s.replace(old, new))
        print(f"PLANTED {argv[3]} for {row}")
        return 0
    if argv[1:2] == ["--images"] and len(argv) == 3:
        worst = 0
        for row, (_what, kinds) in ROWS.items():
            d = Path(argv[2]) / row
            d.mkdir(parents=True)
            imgs, _d, texts, _n = build(d, row)
            counts = [t.count("[inject-error]") for t in texts]
            code = [G["e2fsck"](i)[0] for i in imgs]
            good = code == [0] * len(imgs) and all(counts)
            worst |= not good
            print(f"{'PASS' if good else 'FAIL'} stop images {row}: {dict(zip(kinds, counts))} e2fsck={code}", flush=True)
            G["shutil"].rmtree(d)
        return worst
    p = argparse.ArgumentParser()
    p.add_argument("kernel", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--label", required=True)
    p.add_argument("--rows")
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--accel", default="auto", choices=("auto", "kvm", "tcg"))
    args = p.parse_args(argv[1:])
    pick = args.rows.split(",") if args.rows else list(ROWS)
    if not args.kernel.is_file() or [r for r in pick if r not in ROWS]:
        print("stop: no such kernel or row", file=sys.stderr)
        return 2
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    M["run"](["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "stop.c", "-o", args.work / "stop"])
    failed = 0
    for row in pick:
        try:
            out = boot(args, row)
        except Exception as exc:
            out = [("END", False, "infrastructure: " + repr(exc)[:300])]
        for b, ok, x in out:
            print(f"{b} {args.label} {row} {'ok' if ok else 'bad'} {x}", flush=True)
        good = all(ok for _b, ok, _x in out)
        print(("PASS " if good else "FAIL ") + row, flush=True)
        failed += not good
    print(f"stop {args.label}: {len(pick)} rows, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
