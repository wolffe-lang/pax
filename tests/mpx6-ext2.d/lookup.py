#!/usr/bin/env python3
"""A plain ext2 directory whose block cannot be read: lookups must answer EIO, never "no such entry", and a create
must not go ahead as if the name were free.

    lookup.py KERNEL WORK --label NAME [--rows ROW,...] [--accel auto|kvm|tcg] [--firmware bios|uefi]
    lookup.py --selftest

Rows (1 processor each):
  - fault: QEMU blkdebug fails every read of /m/d's directory block (EIO)
  - clean: the same disk with no fault, the control
The disk is a plain ext2 virtio disk at /m (/etc/fstab, write-back) holding d/f1. The probe (lookup.c) runs stat,
open, open(O_CREAT|O_EXCL) and mkdir of d/f1, then open(O_CREAT|O_EXCL) of d/new, then sync. After the halt, the
host runs e2fsck -fn on the image and counts d's entries named f1. The session, image and ISO helpers are
mapped.py's.

Bounds, each `<BOUND> <label> <row> ok|bad <facts>`, then `PASS|FAIL <row>`:
  fault: STAT, OPEN       -1 errno 5 (2 is the fault: a name that exists reported absent)
         CREXCL, MKDIR    -1 errno 5 (or 17); never success, which could add a second f1
         NEW              -1 errno 5: a name cannot be added to a directory that cannot be read
  clean: STAT, OPEN 0; CREXCL, MKDIR -1 errno 17; NEW 0
  both:  IMAGE            e2fsck -fn clean, exactly one f1 in d (and, clean only, `new` there)
         END              only when bad: no DONE or halt, a panic, a driving problem, or (fault) no read error seen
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
ROWS = ["fault-1", "clean-1"]


def disk(d):
    """The /m volume (plain ext2, 16 MiB) holding d/f1; (path, d's directory blocks)."""
    seed = d / "seed"
    (seed / "d").mkdir(parents=True)
    (seed / "d" / "f1").write_text("f1-lookup\n")
    img = d / "m.img"
    M["mkfs"](seed, img, 16)
    shutil.rmtree(seed)
    out = M["run"](["debugfs", "-R", "blocks /d", img])
    return img, [int(w) for w in out.split() if w.isdigit()]


def read_rules(blocks):
    return "".join(f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "{b * 8}"\n'
                   f'immediately = "off"\n\n' for b in blocks)


def inspect(img):
    """(e2fsck's exit status and last lines, d's entry names)."""
    argv = ["e2fsck", "-fn", str(img)]
    if os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(M["TOOLS"] / "e2fs"), str(img.parent), *argv]
    r = subprocess.run(argv, capture_output=True, text=True)
    tail = " | ".join((r.stdout + r.stderr).strip().splitlines()[-3:])
    ls = M["run"](["debugfs", "-R", "ls /d", img])
    names = re.findall(r"\(\d+\)\s+(\S+)", ls)
    return r.returncode, tail, names


def judge(row, text, fsck, names, problem=""):
    fault = row.startswith("fault")
    ops = {m[0]: (int(m[1]), int(m[2])) for m in re.findall(r"^LOOKUP (\w+) rc=(-?\d+) errno=(\d+)$", text, re.M)}
    out = []
    want = {"stat": [(-1, 5)], "open": [(-1, 5)], "crexcl": [(-1, 5), (-1, 17)], "mkdir": [(-1, 5), (-1, 17)],
            "new": [(-1, 5)]} if fault else \
        {"stat": [(0, 0)], "open": [(0, 0)], "crexcl": [(-1, 17)], "mkdir": [(-1, 17)], "new": [(0, 0)]}
    for op, ok in want.items():
        got = ops.get(op)
        out.append((op.upper(), "ok" if got in ok else "bad", f"rc={got[0]} errno={got[1]}" if got else "no answer"))
    image_ok = fsck == 0 and names.count("f1") == 1 and (fault or "new" in names)
    out.append(("IMAGE", "ok" if image_ok else "bad", f"e2fsck={fsck} f1_entries={names.count('f1')} names={names}"))
    seen = (not fault) or bool(re.search(r"an I/O error reading block", text))
    done = bool(re.search(r"^LOOKUP DONE$", text, re.M))
    halt = bool(re.search(r"^halt$", text, re.M))
    if not done or not halt or "PANIC" in text or problem or not seen:
        out.append(("END", "bad", f"done={done} halt={halt} fault_seen={seen} {problem}".strip()))
    return out


def boot(args, row):
    d = args.work / row
    d.mkdir()
    img, blocks = disk(d)
    if row.startswith("fault"):
        cfg = d / "fault.cfg"
        cfg.write_text(read_rules(blocks))
        spec = f"blkdebug:{cfg}:{img}"
    else:
        spec = str(img)
    devices = ["-smp", "1", "-drive", f"file={spec},format=raw,if=none,id=m", "-device", "virtio-blk-pci,drive=m"]
    (d / "fstab").write_text("/dev/vda /m ext2 defaults 0 0\n")
    files = ["/m/", f"/etc/fstab={d / 'fstab'}:644", f"/bin/lookup={args.work / 'lookup'}:755"]
    iso = M["make_iso"](d, args.kernel, ["/bin/lookup"], files)
    guest = M["Session"](d, args, iso, devices)
    problem = ""
    try:
        guest.connect()
        guest.wait(r"^LOOKUP DONE$", 120)
        guest.wait(r"^halt$", 120)
    except Exception as exc:
        problem = repr(exc)[:300]
    finally:
        try:
            guest.close()
        except Exception as exc:
            (d / "close.txt").write_text(repr(exc))
    text = guest.text()
    fsck, tail, names = inspect(img)
    (d / "image.txt").write_text(f"e2fsck {fsck}: {tail}\nnames {names}\n")
    img.unlink()
    return text, fsck, names, problem


def selftest():
    bad = []
    fault = ("LOOKUP stat rc=-1 errno=5\nLOOKUP open rc=-1 errno=5\nLOOKUP crexcl rc=-1 errno=5\n"
             "LOOKUP mkdir rc=-1 errno=5\nLOOKUP new rc=-1 errno=5\nLOOKUP DONE\next2: vda: an I/O error reading block "
             "9 (said once)\nhalt\n")
    def v(row, text, fsck=0, names=("f1",), problem=""):
        return {b: k for b, k, _x in judge(row, text, fsck, list(names), problem)}
    if [b for b, k in v("fault-1", fault).items() if k != "ok"]:
        bad.append("a right fault row judged wrong")
    if v("fault-1", fault.replace("stat rc=-1 errno=5", "stat rc=-1 errno=2"))["STAT"] != "bad":
        bad.append("ENOENT for a name that exists passed")
    if v("fault-1", fault.replace("crexcl rc=-1 errno=5", "crexcl rc=0 errno=0"))["CREXCL"] != "bad":
        bad.append("a create in an unreadable directory passed")
    if v("fault-1", fault, names=("f1", "f1"))["IMAGE"] != "bad":
        bad.append("two f1 entries passed")
    if v("fault-1", fault, fsck=4)["IMAGE"] != "bad":
        bad.append("an image e2fsck finds wrong passed")
    if v("fault-1", fault.replace("an I/O error reading block", "nothing")).get("END") != "bad":
        bad.append("a fault never seen passed")
    clean = ("LOOKUP stat rc=0 errno=0\nLOOKUP open rc=0 errno=0\nLOOKUP crexcl rc=-1 errno=17\n"
             "LOOKUP mkdir rc=-1 errno=17\nLOOKUP new rc=0 errno=0\nLOOKUP DONE\nhalt\n")
    if [b for b, k in v("clean-1", clean, names=("f1", "new")).items() if k != "ok"]:
        bad.append("a right clean row judged wrong")
    if v("clean-1", clean, names=("f1",))["IMAGE"] != "bad":
        bad.append("a clean row without new passed")
    rules = read_rules([3])
    if 'event = "read_aio"' not in rules or 'sector = "24"' not in rules:
        bad.append("the rule file")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("lookup selftest: FAIL " + b)
        print(f"lookup selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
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
        print(f"lookup: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    rows = args.rows.split(",") if args.rows else ROWS
    if [r for r in rows if r not in ROWS]:
        print("lookup: unknown rows", file=sys.stderr)
        return 2
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    M["run"](["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "lookup.c", "-o",
              args.work / "lookup"])
    failed = 0
    for row in rows:
        try:
            text, fsck, names, problem = boot(args, row)
            verdicts = judge(row, text, fsck, names, problem)
        except Exception as exc:
            verdicts = [("END", "bad", "infrastructure: " + repr(exc)[:300])]
        for bound, verdict, x in verdicts:
            print(f"{bound} {args.label} {row} {verdict} {x}", flush=True)
        ok = all(k == "ok" for _b, k, _x in verdicts)
        print(("PASS " if ok else "FAIL ") + row, flush=True)
        failed += not ok
    print(f"lookup {args.label}: {len(rows)} rows, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
