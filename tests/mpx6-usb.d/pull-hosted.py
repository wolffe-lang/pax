#!/usr/bin/env python3
"""The pull fix's rows that a hosted runner can judge (TCG, 4 host CPUs): nine groups, each one row at the fix and the
same row at a plant that takes that part out, in one step. A group passes when its row passes at the fix and fails at
the plant on the group's bound. pull.py judges with --hosted: only the bounds a slow guest cannot move.

  pull-hosted.py --kernel ELF --out DIR [--accel auto|kvm|tcg] [--firmware bios|uefi] [--groups NAME,...]
      ELF is the checkout's kmain_console (native); the planted and witnessed kernels are built here on copies of
      kernel/ (never the checkout's), with tests/mpx6-usb.d/pull-plants.py and ownw-witness.py
  pull-hosted.py --selftest    the groups' table, every plant and witness applied to a copy of kernel/, and the group
                               judge on planted pull.py output

The groups (PULL-<name>, one PASS or FAIL line each; the plant, then the bound it turns red):
  ASK      hubpull-fsync-ext3-1   behind a hub the waiting call asks the hub, and the transfer ends by the pull
                                  (noask: HUBEND, the 30 s stage deadline instead)
  ROOT     fsync-ext2-1           the waiting call asks the disk's root port, and the transfer ends by the pull
                                  (ccs: ENDED)
  RESET    fsync-ext2-1           a gone device is never reset (reset: RECOVER)
  QUEUED   uflood-ext2-1          a gone disk's dirty buffers, its queued writes too, given up and counted, none left
                                  (keepqueued: BUFFERS)
  NAMES    umeta-ext2-1           the unmount line names files lost only through their metadata (nometanames: LINE)
  JOURNAL  obs926-ext3-1          the journal fails before the gone disk's buffers are given up (txfault: JABORT)
  OWNER    hubowner-calm-ext3-4   on the slow-hub witness, the hub pipe's owner word keeps the waiting call's request
                                  and the USB thread's apart (noowner: ANSWERS)
  REPORT   hubowner-calm-ext3-4   on the slow-hub witness, a pending hub report is only a hint: the port is asked
                                  (reportdecides: ERROR, a disk never pulled taken as gone)
  BOUND    hubstuck-fsync-ext3-4  on the stuck-hub witness, a hub that never ends a request is gone without the stage
                                  deadline (nobound: HUBEND)
ROOT and RESET need a transfer in flight at the pull: a fsync's writes keep one there; a read row's pull can land
between its transfers on an emulated CPU (under TCG, read-ext3-4 at the ccs plant was green once and red once).
QUEUED needs writes still queued at the pull: uflood's flood keeps them there (keepqueued red 5 of 5 under TCG); a fill
row's pull can find the queue empty (fill-ext2-1 green once in eleven).
Proven only on Linux with KVM, never here: every timed bound (STALL, SEEN, OTHERWAIT, DEAFTIME, GIVEUP-TIME, UMOUNT's
2 s; reported here with their times), the plants that only slow a row (giveup, k2), and the pull-moment sweep.
"""
import argparse
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
GROUPS = [
    # name, row, plant, witness mode (None: none), the plant's bound, what the group shows
    ("ASK", "hubpull-fsync-ext3-1", "noask", None, "HUBEND",
     "behind a hub the waiting call asks the hub, and the transfer ends by the pull"),
    ("ROOT", "fsync-ext2-1", "ccs", None, "ENDED",
     "the waiting call asks the disk's root port, and the transfer ends by the pull"),
    ("RESET", "fsync-ext2-1", "reset", None, "RECOVER",
     "a gone device is never reset"),
    ("QUEUED", "uflood-ext2-1", "keepqueued", None, "BUFFERS",
     "a gone disk's dirty buffers, its queued writes too, given up and counted, none left"),
    ("NAMES", "umeta-ext2-1", "nometanames", None, "LINE",
     "the unmount line names files lost only through their metadata"),
    ("JOURNAL", "obs926-ext3-1", "txfault", None, "JABORT",
     "the journal fails before the gone disk's buffers are given up"),
    ("OWNER", "hubowner-calm-ext3-4", "noowner", "slow", "ANSWERS",
     "the hub pipe's owner word keeps the waiting call's request and the USB thread's apart"),
    ("REPORT", "hubowner-calm-ext3-4", "reportdecides", "slow", "ERROR",
     "a pending hub report is only a hint: the port is asked"),
    ("BOUND", "hubstuck-fsync-ext3-4", "nobound", "stuck", "HUBEND",
     "a hub that never ends a request is gone without the stage deadline"),
]


def kernels(groups=GROUPS):
    """The kernels `groups` need: (name, plant or None, witness mode or None)."""
    out = [("fix", None, None)]
    out += [(f"fix-{w}", None, w) for w in sorted({w for _g, _r, _p, w, _b, _s in groups if w})]
    out += [(p, p, w) for _g, _r, p, w, _b, _s in groups]
    return out


def edit(kdir, plant, witness):
    """Apply the plant, then the witness, to the copy `kdir`; the tools' output, or raise."""
    said = []
    for cmd in ([sys.executable, "-I", "-B", str(HERE / "pull-plants.py"), str(kdir), plant] if plant else None,
                [sys.executable, "-I", "-B", str(HERE / "ownw-witness.py"), str(kdir), witness] if witness else None):
        if cmd:
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"{cmd[3]} {cmd[-1]}: {r.stderr.strip() or r.stdout.strip()}")
            said.append(r.stdout.strip())
    return said


def build(name, plant, witness, out):
    """kmain_console (native) built on a copy of kernel/ given the plant and witness; its ELF."""
    ov = out / f"{name}-overlay"
    shutil.rmtree(ov, ignore_errors=True)
    ov.mkdir(parents=True)
    shutil.copytree(ROOT / "kernel", ov / "kernel", symlinks=True)
    os.symlink(ROOT / "boot", ov / "boot")
    os.symlink(ROOT / "user", ov / "user")
    for line in edit(ov / "kernel", plant, witness):
        print(f"pull-hosted: {name}: {line.replace(str(ov), '.')}", flush=True)
    dest = out / f"{name}-build"
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(ROOT / "tools/build-kernel"), "--src", str(ov / "kernel/kmain_console.lu"), str(dest)],
                   check=True)
    return dest / "kmain_console.elf"


def verdicts(text, row):
    """(PASS or FAIL or None, {bound: verdict}) for `row` in pull.py's output."""
    v = re.findall(rf"^(PASS|FAIL) {re.escape(row)}$", text, re.M)
    bounds = {m[1]: m[2] for m in re.finditer(rf"^([A-Z][A-Z0-9-]*) {re.escape(row)} (ok|bad|over)\b", text, re.M)}
    return (v[0] if len(v) == 1 else None), bounds


def judge_group(group, fix_text, plant_text):
    """The group's line: PASS when its row passes at the fix and fails at the plant on the group's bound."""
    name, row, plant, witness, bound, shows = group
    fv, fb = verdicts(fix_text, row)
    pv, pb = verdicts(plant_text, row)
    why = []
    if fv != "PASS":
        why.append(f"at the fix {fv or 'no verdict'}, bad={'+'.join(b for b, k in fb.items() if k != 'ok') or 'none'}")
    if pv != "FAIL" or pb.get(bound) not in ("bad", "over"):
        why.append(f"at {plant} {pv or 'no verdict'}, {bound} {pb.get(bound, 'not judged')}")
    on = f" on the {witness}-hub witness" if witness else ""
    if why:
        return False, f"FAIL PULL-{name} {row}{on}: " + "; ".join(why)
    return True, f"PASS PULL-{name} {row}{on}: {shows}; plant {plant} red on {bound}"


def selftest():
    bad = []
    names = [g[0] for g in GROUPS]
    if len(set(names)) != len(names) or len({g[2] for g in GROUPS}) != len(GROUPS):
        bad.append("a group or plant named twice")
    plants = runpy.run_path(str(HERE / "pull-plants.py"), run_name="pull_plants")
    if {g[2] for g in GROUPS} != set(plants["PLANTS"]):
        bad.append("the groups' plants are not pull-plants.py's")
    pull = runpy.run_path(str(HERE / "pull.py"), run_name="pull")
    known = set(pull["ROWS"] + pull["HUB_ROWS"] + pull["U_ROWS"] + pull["OBS_ROWS"] + pull["HUBOWNER_ROWS"] +
                pull["HUBSTUCK_ROWS"])
    for g in GROUPS:
        if g[1] not in known:
            bad.append(f"PULL-{g[0]}: {g[1]} is not a pull.py row")
    with tempfile.TemporaryDirectory() as t:
        for name, plant, witness in kernels():
            k = Path(t) / name / "kernel"
            shutil.copytree(ROOT / "kernel", k)
            try:
                edit(k, plant, witness)
            except RuntimeError as e:
                bad.append(f"{name}: {e}")
            shutil.rmtree(k.parent)
    g = GROUPS[0]
    fix = f"HUBEND {g[1]} ok x\nPULLED {g[1]} ok x\nREPORT STALL {g[1]} x\nPASS {g[1]}\n"
    red = f"HUBEND {g[1]} bad x\nREPORT SEEN {g[1]} x\nFAIL {g[1]}\n"
    for fix_t, plant_t, want, what in (
            (fix, red, True, "a green fix and a red plant"),
            (fix.replace("PULLED " + g[1] + " ok", "PULLED " + g[1] + " bad").replace("PASS ", "FAIL "), red, False,
             "a red fix"),
            (fix, fix, False, "a green plant"),
            (fix, red.replace("HUBEND " + g[1] + " bad", "HUBEND " + g[1] + " ok\nPULLED " + g[1] + " bad"), False,
             "a plant red on another bound"),
            (fix, "", False, "a plant with no verdict")):
        ok, line = judge_group(g, fix_t, plant_t)
        if ok != want or not line.startswith(("PASS PULL-ASK " if want else "FAIL PULL-ASK ")):
            bad.append(f"the group judge on {what}: {line}")
    if [k for k, _p, _w in kernels([GROUPS[0]])] != ["fix", "noask"] or \
            [k for k, _p, _w in kernels([g for g in GROUPS if g[0] == "OWNER"])] != ["fix", "fix-slow", "noowner"]:
        bad.append("the kernels one group needs")
    print("pull-hosted selftest: " + ("ok" if not bad else "FAIL " + "; ".join(bad)) +
          f" ({len(GROUPS)} groups, {len(kernels())} kernels)")
    return 0 if not bad else 1


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    a = argparse.ArgumentParser()
    a.add_argument("--kernel", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--accel", default="auto", choices=("auto", "kvm", "tcg"))
    a.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    a.add_argument("--groups", help="only these groups (comma-separated names); every group unless named")
    args = a.parse_args(argv[1:])
    names = args.groups.split(",") if args.groups else [g[0] for g in GROUPS]
    if sorted(set(names)) != sorted(names) or [n for n in names if n not in {g[0] for g in GROUPS}]:
        print(f"pull-hosted: unknown or repeated groups {names}", file=sys.stderr)
        return 2
    groups = [g for g in GROUPS if g[0] in names]
    t0 = time.monotonic()
    out = args.out.resolve()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    elf = {}
    for name, plant, witness in kernels(groups):
        try:
            elf[name] = args.kernel.resolve() if name == "fix" else build(name, plant, witness, out)
        except (OSError, RuntimeError, subprocess.CalledProcessError) as e:
            print(f"pull-hosted: {name}: no kernel ({e}); its groups fail", flush=True)
            elf[name] = None
    runs = {}
    plan = {}
    for g in groups:
        fixk = "fix" if not g[3] else f"fix-{g[3]}"
        for k in (fixk, g[2]):
            if g[1] not in plan.setdefault(k, []):
                plan[k].append(g[1])
    for k, rows in plan.items():
        if elf[k] is None or not elf[k].is_file():
            runs[k] = ""
            continue
        # pull.py's lines as they come (a row is a minute at most), each led by the kernel's name
        cmd = [sys.executable, "-I", "-B", str(HERE / "pull.py"), str(elf[k]), str(out / f"rows-{k}"),
               "--rows", ",".join(rows), "--hosted", "--firmware", args.firmware, "--accel", args.accel]
        said = []
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
            for line in proc.stdout:
                said.append(line)
                print(f"  {k}: {line}", end="", flush=True)
        runs[k] = "".join(said)
        (out / f"pull-{k}.txt").write_text(runs[k])
    failed = 0
    for g in groups:
        ok, line = judge_group(g, runs["fix" if not g[3] else f"fix-{g[3]}"], runs[g[2]])
        print(line, flush=True)
        failed += not ok
    built = sum(e is not None for e in elf.values()) - 1
    print(f"pull-hosted: {len(groups)} groups, {failed} failed, {built} kernels built, "
          f"{sum(len(r) for r in plan.values())} rows, {int(time.monotonic() - t0)} s", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
