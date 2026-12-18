#!/usr/bin/env python3
"""pax#923: a disk that refuses writes. What is given up, counted and reported, and what must never happen.

    giveup.py KERNEL WORK --label NAME [--rows ROW,...] [--accel auto|kvm|tcg] [--firmware bios|uefi]
    giveup.py --selftest
    giveup.py --images DIR      (the rows' images with the real e2fsprogs; QEMU takes each rule file)

Each boot: /m on vda (the failing disk; QEMU blkdebug refuses writes to the blocks the row names, EIO), /other on vdb
(healthy, mapped.py's files), both from /etc/fstab (write-back). The probe is giveup.c. Rows:
  count-256k-1   /m/f, 256 KiB, its 64 data blocks refused (from debugfs bmap: no indirect or metadata block). The
                 probe rewrites it in place, waits five flusher turns, reads /other, then fsync and syncfs twice
                 each. COUNT: the kernel's give-up lines for vda add up to 64 and /proc/pax-cpus says
                 "io-given-up vda 64". FSYNC: all four answer -1 errno 5. OTHER: the read right.
  writes-6m-N    /m/f, 6 MiB, every data block refused; rewritten in 64 KiB writes; /other read at once and after 1,
                 3 and 5 turns; /other/hello run. OTHER-*, EXEC, NOBUF; COUNT against the bytes the writes returned
                 (blocks = bytes / 4096); FSYNC: -1 errno 5.
  passing-1      /m/f, 256 KiB; one rule, `once`, on its first data block: refused once, then healed. fsync and
                 syncfs after two turns all answer 0; nothing given up; the image holds the bytes written.
  jnl-1          ext3: /m/d's directory block refused at home. The probe creates d/new and fsyncs it and d (the
                 commit), reads 4 MiB of /other so the cache's hand writes d's committed block home early (refused),
                 then waits five turns. GIVEN: that block given up (a line, /proc). A second boot, no fault, reads
                 d/new: REPLAY, the committed entry there; IMAGE, e2fsck -fn clean after it.
END is bad when the row did not run as designed (no DONE or halt, a panic, a driving problem, the fault never seen).
The session, image and ISO helpers are mapped.py's.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
M = runpy.run_path(str(HERE / "mapped.py"))
MIB = M["MIB"]
KIB = 1024
ROWS = ["count-256k-1", "writes-6m-1", "writes-6m-4", "passing-1", "jnl-1"]


def guest_pattern(n, t, off=0):
    """giveup.c's `fill`."""
    return bytes(((off + i) * 7 + t) & 255 for i in range(n))


def data_blocks(img, path, count):
    """The physical blocks of `path`'s first `count` logical blocks (debugfs bmap), in order."""
    cmds = img.parent / "bmap.cmds"
    cmds.write_text("".join(f"bmap {path} {i}\n" for i in range(count)))
    out = M["run"](["debugfs", "-f", cmds, img])
    cmds.unlink()
    nums = [int(line.strip()) for line in out.splitlines() if line.strip().isdigit()]
    if len(nums) != count or 0 in nums:
        raise RuntimeError(f"bmap of {path}: {len(nums)} blocks for {count}")
    return nums


def rules(blocks, once=False):
    extra = 'once = "on"\n' if once else ""
    return "".join(f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nsector = "{b * 8}"\n'
                   f'immediately = "off"\n{extra}\n' for b in blocks)


def fail_volume(d, row):
    """(image, fs, rule text) for the row's failing disk."""
    scn = row.split("-")[0]
    seed = d / "fseed"
    seed.mkdir()
    (seed / "which").write_text("fail\n")
    fs = "ext3" if scn == "jnl" else "ext2"
    if scn == "jnl":
        (seed / "d").mkdir()
        (seed / "d" / "old").write_text("old\n")
    else:
        size = 6 * MIB if scn == "writes" else 256 * KIB
        (seed / "f").write_bytes(M["pattern"](size, ord("h")))
    img = d / "fail.img"
    with img.open("wb") as f:
        f.truncate(24 * MIB)
    opts = ["-q", "-F", "-t", fs, "-b", "4096", "-E", "nodiscard"] + (["-J", "size=4"] if fs == "ext3" else [])
    M["run"](["mke2fs", *opts, "-d", seed, img])
    shutil.rmtree(seed)
    if scn == "jnl":
        out = M["run"](["debugfs", "-R", "blocks /d", img])
        text = rules([int(w) for w in out.split() if w.isdigit()])
    elif scn == "passing":
        text = rules(data_blocks(img, "/f", 1), once=True)
    else:
        n = (6 * MIB if scn == "writes" else 256 * KIB) // 4096
        text = rules(data_blocks(img, "/f", n))
    return img, fs, text


def e2fsck(img):
    argv = ["e2fsck", "-fn", str(img)]
    if os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(M["TOOLS"] / "e2fs"), str(img.parent), *argv]
    r = subprocess.run(argv, capture_output=True, text=True)
    return r.returncode, " | ".join((r.stdout + r.stderr).strip().splitlines()[-3:])


def facts(text):
    f = {"ops": {m[0]: (int(m[1]), int(m[2])) for m in re.findall(r"^GIVE op (\w+) rc=(-?\d+) errno=(\d+)$", text, re.M)},
         "reads": {m[0]: m[1:] for m in re.findall(
             r"^GIVE read (\w+) bytes=(\d+) errno=(\d+) right=(\d) ms=(\d+) at=(\d+)$", text, re.M)},
         "wrote": re.findall(r"^GIVE wrote bytes=(\d+) errno=(-?\d+)", text, re.M),
         "exec": re.findall(r"^GIVE exec status=(-?\d+)", text, re.M),
         "given": sum(int(n) for n in re.findall(r"^block: vda: (\d+) blocks given up", text, re.M)),
         "proc": re.findall(r"^PROC io-given-up (.*)$", text, re.M),
         "nobuf": len(re.findall(r"no buffer to be had", text)),
         "errors": re.findall(r"^block: vda: \d+ reads \(\d+ sectors\), \d+ writes \(\d+ sectors\), \d+ flushes, "
                              r"(\d+) errors", text, re.M),
         "cache": re.findall(r"cache \d+ buffers, .* (\d+) dirty, policy (\S+)$", text, re.M),
         "check": re.findall(r"^GIVE check open=(-?\d+) right=(\d)$", text, re.M),
         "done": bool(re.search(r"^GIVE DONE$", text, re.M)),
         "halt": bool(re.search(r"^halt$", text, re.M)),
         "panic": "PANIC" in text}
    return f


def proc_count(f):
    """vda's count in /proc's io-given-up lines; 0 when it says none."""
    for line in f["proc"]:
        m = re.match(r"vda (\d+)$", line.strip())
        if m:
            return int(m[1])
    return 0


def judge(row, text, extra=None, problem=""):
    """[(bound, verdict, facts)]; `extra` holds the host's reads of the image (passing, jnl)."""
    extra = extra or {}
    scn = row.split("-")[0]
    f = facts(text)
    out = []

    def bound(name, ok, fact):
        out.append((name, "ok" if ok else "bad", fact))

    def want_ops(names, rc):
        bad = [f"{n}={f['ops'].get(n)}" for n in names if f["ops"].get(n) != rc]
        if bad and "open" in f["ops"]:
            bad.append(f"open={f['ops']['open']}") # the file never opened: no fsync was made
        return not bad, "; ".join(bad) or f"all {rc}"

    if scn in ("count", "writes"):
        wrote = int(f["wrote"][-1][0]) if f["wrote"] else 0
        expect = 64 if scn == "count" else wrote // 4096
        bound("COUNT", f["given"] == expect and proc_count(f) == expect and expect > 0,
              f"lines={f['given']} proc={f['proc']} expected={expect}")
    if scn == "count":
        ok, fact = want_ops(["fsync1", "fsync2", "syncfs1", "syncfs2"], (-1, 5))
        bound("FSYNC", ok, fact)
        r = f["reads"].get("other")
        bound("OTHER", r is not None and r[0] == str(MIB) and r[2] == "1", f"{r}")
    if scn == "writes":
        for w in ("at0", "after1", "after3", "after5"):
            r = f["reads"].get(w)
            bound(f"OTHER-{w}", r is not None and r[0] == str(MIB) and r[2] == "1",
                  f"bytes={r[0]} errno={r[1]} at_ms={r[4]}" if r else "no read")
        bound("EXEC", f["exec"] == ["0"], f"status={f['exec']}")
        bound("NOBUF", f["nobuf"] == 0, f"lines={f['nobuf']}")
        ok, fact = want_ops(["fsync1"], (-1, 5))
        bound("FSYNC", ok, fact)
    if scn == "passing":
        ok, fact = want_ops(["latefsync1", "latefsync2", "latesyncfs1", "latesyncfs2"], (0, 0))
        bound("FSYNC0", ok, fact)
        bound("NOGIVE", f["given"] == 0 and proc_count(f) == 0, f"lines={f['given']} proc={f['proc']}")
        bound("DATA", extra.get("data") is True, f"image_bytes_right={extra.get('data')}")
    if scn == "jnl":
        ok, fact = want_ops(["fsyncnew", "fsyncdir"], (0, 0))
        bound("COMMIT", ok, fact)
        # the committed block written home early and refused, then given up: the journal fails, its log kept
        bound("GIVEN", f["given"] >= 1 and proc_count(f) >= 1, f"lines={f['given']} proc={f['proc']}")
        bound("REPLAY", extra.get("check") == [("0", "1")], f"second_boot={extra.get('check')}")
        bound("IMAGE", extra.get("fsck") == 0, f"e2fsck={extra.get('fsck')} {extra.get('fsck_tail', '')}")
    errors = int(f["errors"][-1]) if f["errors"] else 0
    seen = errors > 0
    policy = f["cache"][-1][1] if f["cache"] else None
    if not f["done"] or not f["halt"] or f["panic"] or problem or not seen or policy != "write-back":
        out.append(("END", "bad", f"done={f['done']} halt={f['halt']} panic={f['panic']} vda_errors={errors} "
                                  f"policy={policy} {problem}".strip()))
    fact = f"dirty_at_halt={f['cache'][-1][0] if f['cache'] else None} vda_errors={errors} wrote={f['wrote']}"
    return out, fact


def boot_once(args, d, kernel, commands, devices, table, name):
    sub = d / name
    sub.mkdir()
    (sub / "fstab").write_text(table)
    files = ["/m/", "/other/", f"/etc/fstab={sub / 'fstab'}:644", f"/bin/giveup={args.work / 'giveup'}:755"]
    iso = M["make_iso"](sub, kernel, commands, files)
    guest = M["Session"](sub, args, iso, devices)
    problem = ""
    try:
        guest.connect()
        guest.wait(r"^GIVE DONE$", M["BOOT_S"])
        guest.wait(r"^halt$", 120)
    except Exception as exc:
        problem = repr(exc)[:300]
    finally:
        try:
            guest.close()
        except Exception as exc:
            (sub / "close.txt").write_text(repr(exc))
    return guest.text(), problem


def boot(args, row):
    scn, _size, cpus = row.split("-") if row.count("-") == 2 else (row.split("-")[0], "", row.split("-")[1])
    d = args.work / row
    d.mkdir()
    other = M["other_image"](d, args.work / "giveup")
    img, fs, text_rules = fail_volume(d, row)
    cfg = d / "fault.cfg"
    cfg.write_text(text_rules)
    table = f"/dev/vda /m {fs} defaults 0 0\n/dev/vdb /other ext2 defaults 0 0\n"
    tail = ["-drive", f"file={other},format=raw,if=none,id=other", "-device", "virtio-blk-pci,drive=other"]
    devices = ["-smp", cpus, "-drive", f"file=blkdebug:{cfg}:{img},format=raw,if=none,id=fail",
               "-device", "virtio-blk-pci,drive=fail", *tail]
    text, problem = boot_once(args, d, args.kernel, [f"/bin/giveup {scn}"], devices, table, "boot1")
    extra = {}
    if scn == "passing":
        dump = d / "f.out"
        M["run"](["debugfs", "-R", f"dump /f {dump}", img])
        extra["data"] = dump.read_bytes() == guest_pattern(256 * KIB, ord("p"))
        dump.unlink()
    if scn == "jnl":
        plain = ["-smp", cpus, "-drive", f"file={img},format=raw,if=none,id=fail", "-device", "virtio-blk-pci,drive=fail",
                 *tail]
        text2, problem2 = boot_once(args, d, args.kernel, ["/bin/giveup check"], plain, table, "boot2")
        extra["check"] = re.findall(r"^GIVE check open=(-?\d+) right=(\d)$", text2, re.M)
        extra["fsck"], extra["fsck_tail"] = e2fsck(img)
        if problem2:
            problem = (problem + " second boot: " + problem2).strip()
    (d / "image.txt").write_text(repr(extra) + "\n")
    img.unlink()
    other.unlink()
    return text, extra, problem


def check_images(d):
    bad = []
    d.mkdir(parents=True, exist_ok=False)
    for row in ROWS:
        sub = d / row
        sub.mkdir()
        img, fs, text = fail_volume(sub, row)
        code, tail = e2fsck(img)
        if code != 0:
            bad.append(f"{row}: e2fsck {code} {tail}")
        n = text.count("[inject-error]")
        want = {"count": 64, "writes": 1536, "passing": 1}.get(row.split("-")[0])
        if want is not None and n != want:
            bad.append(f"{row}: {n} rules for {want}")
        if row.startswith("jnl") and n < 1:
            bad.append(f"{row}: no rule for d")
        cfg = sub / "fault.cfg"
        cfg.write_text(text)
        r = subprocess.run(["qemu-system-x86_64", "-machine", "none", "-nodefaults", "-display", "none", "-monitor",
                            "stdio", "-drive", f"file=blkdebug:{cfg}:{img},format=raw,if=none,id=fail"],
                           input="quit\n", capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            bad.append(f"{row}: QEMU refused the rule file: {(r.stdout + r.stderr)[-200:]!r}")
        img.unlink()
    return bad


def selftest():
    bad = []
    good_count = ("GIVE wrote bytes=262144 errno=0\nGIVE read other bytes=1048576 errno=0 right=1 ms=20 at=26000\n"
                  "GIVE op fsync1 rc=-1 errno=5\nGIVE op fsync2 rc=-1 errno=5\nGIVE op syncfs1 rc=-1 errno=5\n"
                  "GIVE op syncfs2 rc=-1 errno=5\nblock: vda: 40 blocks given up, their writes lost (the disk "
                  "refuses writes); 40 since boot\nblock: vda: 24 blocks given up, their writes lost (the disk refuses "
                  "writes); 64 since boot\nPROC io-given-up vda 64\nGIVE DONE\nblock: vda: 9 reads (72 sectors), 70 "
                  "writes (560 sectors), 2 flushes, 70 errors, 0 refused; cache 512 buffers, 1 hits, 2 misses, 3 taken "
                  "back, 4 fresh, 0 written again while dirty, 0 dirty, policy write-back\nhalt\n")
    def v(row, text, extra=None, problem=""):
        return {b: k for b, k, _x in judge(row, text, extra, problem)[0]}
    if [b for b, k in v("count-256k-1", good_count).items() if k != "ok"]:
        bad.append(f"a right count row judged {v('count-256k-1', good_count)}")
    if v("count-256k-1", good_count.replace("PROC io-given-up vda 64", "PROC io-given-up none"))["COUNT"] != "bad":
        bad.append("a count missing from /proc passed")
    if v("count-256k-1", good_count.replace("vda: 24 blocks", "vda: 23 blocks"))["COUNT"] != "bad":
        bad.append("a count one short passed")
    if v("count-256k-1", good_count.replace("op syncfs2 rc=-1 errno=5", "op syncfs2 rc=0 errno=0"))["FSYNC"] != "bad":
        bad.append("a syncfs answering 0 after a give-up passed")
    unopened = good_count.replace("GIVE op fsync1 rc=-1 errno=5\nGIVE op fsync2 rc=-1 errno=5\nGIVE op syncfs1 rc=-1 "
                                  "errno=5\nGIVE op syncfs2 rc=-1 errno=5\n", "GIVE op open rc=-1 errno=2\n")
    if v("count-256k-1", unopened)["FSYNC"] != "bad" or "open=(-1, 2)" not in judge("count-256k-1", unopened)[0][1][2]:
        bad.append("a file that never opened judged as an fsync")
    if v("count-256k-1", good_count.replace(", 70 errors,", ", 0 errors,")).get("END") != "bad":
        bad.append("a fault never seen passed")
    writes = good_count.replace("GIVE wrote bytes=262144 errno=0", "GIVE wrote bytes=6291456 errno=0 ms=900") \
        .replace("vda 64", "vda 1536").replace("vda: 40 blocks", "vda: 1512 blocks").replace("64 since", "1536 since")
    writes = writes.replace("GIVE read other bytes=1048576 errno=0 right=1 ms=20 at=26000\n", "".join(
        f"GIVE read {w} bytes=1048576 errno=0 right=1 ms=20 at=0\n" for w in ("at0", "after1", "after3", "after5"))
        + "GIVE exec status=0 ms=10 at=26000\n")
    if [b for b, k in v("writes-6m-4", writes).items() if k != "ok"]:
        bad.append(f"a right writes row judged {v('writes-6m-4', writes)}")
    if v("writes-6m-4", writes.replace("read after3 bytes=1048576 errno=0 right=1", "read after3 bytes=0 errno=2 right=0"))["OTHER-after3"] != "bad":
        bad.append("ENOENT on the healthy disk passed")
    passing = ("GIVE wrote bytes=262144 errno=0\n" + "".join(f"GIVE op late{n} rc=0 errno=0\n" for n in
               ("fsync1", "fsync2", "syncfs1", "syncfs2")) + "PROC io-given-up none\nGIVE DONE\n"
               "block: vda: 9 reads (72 sectors), 70 writes (560 sectors), 2 flushes, 1 errors, 0 refused; cache 512 "
               "buffers, 1 hits, 2 misses, 3 taken back, 4 fresh, 0 written again while dirty, 0 dirty, policy "
               "write-back\nhalt\n")
    if [b for b, k in v("passing-1", passing, {"data": True}).items() if k != "ok"]:
        bad.append("a right passing row judged wrong")
    if v("passing-1", passing, {"data": False})["DATA"] != "bad":
        bad.append("lost bytes on a passing refusal passed")
    if v("passing-1", passing.replace("PROC io-given-up none", "PROC io-given-up vda 1"), {"data": True})["NOGIVE"] != "bad":
        bad.append("a give-up on a passing refusal passed")
    jnl = ("GIVE created rc=0 wrote=8\nGIVE op fsyncnew rc=0 errno=0\nGIVE op fsyncdir rc=0 errno=0\nblock: vda: 1 "
           "blocks given up, their writes lost (the disk refuses writes); 1 since boot\nPROC io-given-up vda 1\nGIVE DONE\n" + passing.split("GIVE DONE\n")[1].replace(", 1 errors,", ", 5 errors,"))
    if [b for b, k in v("jnl-1", jnl, {"check": [("0", "1")], "fsck": 0}).items() if k != "ok"]:
        bad.append("a right jnl row judged wrong")
    if v("jnl-1", jnl.replace("PROC io-given-up vda 1", "PROC io-given-up none"), {"check": [("0", "1")], "fsck": 0})["GIVEN"] != "bad":
        bad.append("a jnl row with nothing given up passed")
    if v("jnl-1", jnl, {"check": [("-1", "0")], "fsck": 4})["REPLAY"] != "bad":
        bad.append("an emptied log passed")
    if len(rules([3, 4]).split("[inject-error]")) != 3 or 'once = "on"' not in rules([3], once=True):
        bad.append("the rule file")
    if guest_pattern(3, ord("p")) != bytes([112, 119, 126]):
        bad.append("the guest pattern")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("giveup selftest: FAIL " + b)
        print(f"giveup selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    if argv[1:2] == ["--images"] and len(argv) == 3:
        bad = check_images(Path(argv[2]))
        for b in bad:
            print("giveup images: FAIL " + b)
        print(f"giveup images: {'FAIL' if bad else 'ok'}")
        return 1 if bad else 0
    p = argparse.ArgumentParser()
    p.add_argument("kernel", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--label", required=True)
    p.add_argument("--rows")
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--accel", default="auto", choices=("auto", "kvm", "tcg"))
    args = p.parse_args(argv[1:])
    if not args.kernel.is_file():
        print(f"giveup: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    rows = args.rows.split(",") if args.rows else ROWS
    if [r for r in rows if r not in ROWS]:
        print("giveup: unknown rows", file=sys.stderr)
        return 2
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    M["run"](["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "giveup.c", "-o",
              args.work / "giveup"])
    failed = 0
    for row in rows:
        try:
            text, extra, problem = boot(args, row)
            verdicts, fact = judge(row, text, extra, problem)
        except Exception as exc:
            verdicts, fact = [("END", "bad", "infrastructure: " + repr(exc)[:300])], ""
        for b, k, x in verdicts:
            print(f"{b} {args.label} {row} {k} {x}", flush=True)
        print(f"FACTS {args.label} {row} {fact}", flush=True)
        ok = all(k == "ok" for _b, k, _x in verdicts)
        print(("PASS " if ok else "FAIL ") + row, flush=True)
        failed += not ok
    print(f"giveup {args.label}: {len(rows)} rows, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
