#!/usr/bin/env python3
"""JOURNAL-FAST: a due journal boundary served at once while every other processor sends empty private
futex wakes, which the wake answer serves before the kernel lock.

    jfast.py --kernel KMAIN_CONSOLE.elf [--firmware bios|uefi] [--smp N] [--report-only] OUT
    jfast.py --selftest

One boot of the tier's kmain_console at N processors (4 by default) on one disk, a whole-disk ext3 volume (64 MiB, a
4 MiB journal) the pinned mke2fs makes (tools/e2fs; PAX_E2FS_NATIVE=1 runs the host's own, as wx.py and j901.py
do). tests/mpx6-journal.d/jfast.c is init: it mounts the volume, starts N - 1 wakers, makes 600 directories itself,
each followed by 5 ticks of the TSC with no system call, and prints the facts (`JF name=value`). Nothing is pinned
(PAX accepts sched_setaffinity and ignores it): where each thread ran is reported (waker-cpus, waker-shared,
waker-moved, maker-moves), never judged. The running transaction reaches HIGH every few dozen directories; the boundary then due is served
by the next locked call's entry. Kernel/fastcall refuses a fast answer while one is due (the journal veto, cause
veto), so that is the next wake, at once, rather than the next directory, a spin later.

JOURNAL-FAST holds: every directory made; due-longest (kernel/journal's most ticks a due boundary waited, /proc/
pax-cpus) at most 1; refused-veto above 0 (the veto met); answers at least half the wakes (the storm was the wake
answer's); no boundary due at the end. With --report-only (the sixteen-processor exposure of a sealed take) it prints
`INFO JOURNAL-FAST-16 …` with the same facts and judges nothing.

Prints `PASS JOURNAL-FAST …`, `FAIL JOURNAL-FAST …` or the INFO line at column 0. Exit 0 when it held (or reported),
1 otherwise. --selftest judges made-up facts and boots nothing.
"""
import argparse
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SECTORS = 64 * 1024 * 2
UUID = "7a3f1c2e-0259-4fa5-9d1e-0000000000f5"


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def facts(text):
    return {m[1]: int(m[2]) for m in re.finditer(r"^JF ([a-z-]+)=(-?\d+)$", text, re.M)}


def judge(f):
    """JOURNAL-FAST's reasons from the probe's facts (empty: it held)."""
    why = []
    if "mount-errno" in f:
        return [f"the volume did not mount (errno {f['mount-errno']})"]
    for k in ("rounds", "wakes", "answers", "refused-veto", "due-longest", "due-now"):
        if k not in f:
            why.append(f"no `{k}` fact")
    if why:
        return why
    if f["rounds"] != 600:
        why.append(f"{f['rounds']} of 600 directories made")
    if f["due-longest"] < 0 or f["due-longest"] > 1:
        why.append(f"a due boundary waited {f['due-longest']} ticks for its locked entry (want at most 1)")
    if f["refused-veto"] <= 0:
        why.append("no fast answer refused for the journal veto (no boundary met the storm: no exposure)")
    if f["answers"] < f["wakes"] // 2:
        why.append(f"{f['answers']} fast answers for {f['wakes']} wakes (the storm was not the wake answer's)")
    if f["due-now"] != 0:
        why.append("a boundary still due at the end")
    return why


def make_disk(work):
    img = work / "jfast.img"
    with img.open("wb") as f:
        f.truncate(SECTORS * 512)
    run(["mke2fs", "-q", "-F", "-t", "ext3", "-b", "1024", "-J", "size=4", "-U", UUID, "-E", "nodiscard", img])
    check = process(["e2fsck", "-fn", img], capture_output=True, text=True)
    if check.returncode:
        raise RuntimeError(f"fresh volume not clean:\n{check.stdout}{check.stderr}")
    return img


def boot(a, work, disk):
    probe = work / "jfast"
    run(["cc", "-static", "-O2", "-pthread", "-Wall", "-Wextra", ROOT / "tests/mpx6-journal.d/jfast.c", "-o", probe])
    (work / "case").write_text(f"rounds=600 spin=5 cpus={a.smp}\n")
    archive = work / "initramfs.cpio"
    run([ROOT / "tools/mkinitramfs", archive, "/bin/", "/etc/", "/a/", f"/bin/jfast={probe}:755",
         f"/case={work / 'case'}:644"])
    conf = work / "limine.conf"
    conf.write_text("timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n"
                    "    cmdline: init=/bin/jfast\n    module_path: boot():/boot/initramfs.cpio\n")
    iso = work / "boot.iso"
    run([ROOT / "tools/mkimage", "--conf", conf, "--add", archive, "initramfs.cpio", a.kernel, iso])
    serial, pidfile = work / "serial.txt", work / "qemu.pid"
    cmd = [str(ROOT / "tools/qemu-run"), "--firmware", a.firmware, "--serial", str(serial), "--timeout", "300",
           "--drive", str(disk), str(iso), "--", "-pidfile", str(pidfile), "-m", "1G"]
    env = dict(os.environ, PAX_SMP=str(a.smp))
    text = ""
    with (work / "runner.txt").open("w") as output:
        p = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT, env=env)
        deadline = time.monotonic() + 295
        try:
            while p.poll() is None and time.monotonic() < deadline:
                text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
                if "JF DONE" in text:
                    break
                time.sleep(0.2)
            text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
        finally:
            if p.poll() is None and pidfile.exists():
                qpid = int(pidfile.read_text())
                cmdline = Path(f"/proc/{qpid}/cmdline")
                if cmdline.exists() and str(iso).encode() in cmdline.read_bytes():
                    os.kill(qpid, signal.SIGKILL)
            p.wait(timeout=10)
    return text


def selftest():
    good = {"cpus": 4, "rounds": 600, "spin-ticks": 5, "wakes": 9000000, "answers": 8900000, "refused-veto": 40,
            "due-longest": 1, "due-now": 0}
    cases = [
        ("held", good, []),
        ("the veto ignored (noveto-answer)", dict(good, **{"due-longest": 6, "refused-veto": 0}),
         ["a due boundary waited 6 ticks for its locked entry (want at most 1)",
          "no fast answer refused for the journal veto (no boundary met the storm: no exposure)"]),
        ("no wake answer", dict(good, answers=0), ["0 fast answers for 9000000 wakes (the storm was not the wake "
                                                   "answer's)"]),
        ("not mounted", {"mount-errno": 19}, ["the volume did not mount (errno 19)"]),
        ("a fact missing", {k: v for k, v in good.items() if k != "due-longest"}, ["no `due-longest` fact"]),
        ("rounds short", dict(good, rounds=599), ["599 of 600 directories made"]),
    ]
    bad = [n for n, f, want in cases if judge(f) != want]
    print(("FAIL JOURNAL-FAST-SELFTEST: " + ", ".join(bad)) if bad else
          f"PASS JOURNAL-FAST-SELFTEST: {len(cases)} of {len(cases)} cases as expected")
    return 1 if bad else 0


def main():
    if sys.argv[1:] == ["--selftest"]:
        return selftest()
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", required=True, type=Path)
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--smp", type=int, default=4)
    p.add_argument("--report-only", action="store_true")
    p.add_argument("out", type=Path)
    a = p.parse_args()
    a.kernel = a.kernel.resolve()
    work = a.out.resolve()
    work.mkdir(parents=True, exist_ok=False)
    text = boot(a, work, make_disk(work))
    f = facts(text)
    say = " ".join(f"{k}={v}" for k, v in f.items())
    if a.report_only:
        print(f"INFO JOURNAL-FAST-{a.smp} smp={a.smp}: {say or 'no facts (no JF lines)'}")
        return 0
    why = judge(f) if "JF DONE" in text else ["the guest did not reach `JF DONE`"]
    tag = f"{a.firmware} smp={a.smp}"
    if why:
        print(f"FAIL JOURNAL-FAST {tag}: " + "; ".join(why) + f" ({say})")
        return 1
    print(f"PASS JOURNAL-FAST {tag}: 600 directories under a wake storm, a due boundary served within "
          f"{f['due-longest']} tick, {f['refused-veto']} fast answers refused for it ({say})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
