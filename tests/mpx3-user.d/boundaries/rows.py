#!/usr/bin/env python3
"""tests/mpx3-user.d/boundaries/rows.py — U12 of tests/mpx3-user: the syscall-boundary rows (pax#437, pax#438).

    rows.py [--tiers native release] [--firmwares bios uefi] [--rows W|UACCESS|all]

Builds kernel/kmain_console.lu and kernel/kmain_uaccess.lu on each tier (tools/build-kernel), the witnesses beside
this file (static, freestanding, the host's cc), and boots each case on its own under KVM:

  W0, W3, W4, W5, W5-nostack, W5-nosize, W5-control, W6
          signals.c's cases, one boot each (`/bin/signals CASE` the run list): the witness's line
          `security: CASE child status N` must be the very line a real Linux gave (linux.txt beside this file,
          record-linux.sh's), and the run must end with the witness's own exit, status 0, and no panic
  W1-recvfrom, W1-recvmsg
          socket.c's eight lines in one boot, each call's four held to linux.txt's
  UACCESS-positive, UACCESS-refusal, UACCESS-straddle
          kmain_uaccess's own verdict lines, one boot

Each row prints `PASS ROW TIER FIRMWARE ...` or `FAIL ROW TIER FIRMWARE: why`, at column 0. A missing answer, a
second answer, a panic or a boot that did not halt is a FAIL, never a pass. Exit 0 only when every row passed.
PAX_BUILD (default build/) holds the work; PAX_REQUIRE_KVM=1 refuses TCG, PAX_REQUIRE_UEFI=1 refuses a missing OVMF.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SIGNAL_CASES = ["W0", "W3", "W4", "W5", "W5-nostack", "W5-nosize", "W5-control", "W6"]
SOCKET_ROWS = {"W1-recvfrom": "recvfrom", "W1-recvmsg": "recvmsg"}
UACCESS_ROWS = ["UACCESS-positive", "UACCESS-refusal", "UACCESS-straddle"]
CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-Z\\-_a-z]")
FREE = ["-static", "-nostdlib", "-ffreestanding", "-fno-pie", "-no-pie", "-fno-stack-protector", "-O1", "-Wall",
        "-Wextra", "-Wno-unused-function", "-Wl,--build-id=none", "-Wl,-z,noexecstack"]


def normal(text):
    """The serial log as lines: carriage returns and terminal controls (OVMF's cursor moves) removed."""
    return CSI.sub("", text.replace("\r", "")).splitlines()


def linux_lines(path):
    """The `security:` lines of the Linux recording, in order."""
    return [l for l in Path(path).read_text().splitlines() if l.startswith("security: ")]


def ended(lines, program):
    """Whether the console kernel's run ended with PROGRAM's own exit, status 0."""
    return ("PAX: init /bin/%s ended with status 0; nothing left to run" % program) in lines


def panic(lines):
    return next((l for l in lines if l.startswith("PANIC")), "")


def judge_signal(case, lines, linux):
    """(ok, why) for one signals case's boot."""
    want = [l for l in linux if l.startswith("security: %s child status " % case)]
    got = [l for l in lines if l.startswith("security: %s child status " % case)]
    p = panic(lines)
    if len(want) != 1:
        return False, "the Linux recording has %d answers for %s" % (len(want), case)
    if p:
        return False, "the kernel panicked: %s" % p
    if len(got) != 1:
        return False, "%d answers, not 1" % len(got)
    if got[0] != want[0]:
        return False, "%r, where Linux said %r" % (got[0], want[0])
    if not ended(lines, "signals"):
        return False, "the run did not end with the witness's exit, status 0"
    return True, got[0][len("security: "):]


def judge_socket(row, lines, linux):
    call = SOCKET_ROWS[row]
    prefix = "security: W1 %s " % call
    want = [l for l in linux if l.startswith(prefix)]
    got = [l for l in lines if l.startswith(prefix)]
    p = panic(lines)
    if len(want) != 4:
        return False, "the Linux recording has %d %s lines, not 4" % (len(want), call)
    if p:
        return False, "the kernel panicked: %s" % p
    if got != want:
        diff = [g for g in got if g not in want] or ["(%d lines, not 4)" % len(got)]
        return False, "%s, where Linux said %s" % ("; ".join(diff), "; ".join(w for w in want if w not in got) or "the same")
    if not ended(lines, "socket"):
        return False, "the run did not end with the witness's exit, status 0"
    return True, "; ".join(g[len(prefix):] for g in got)


def judge_uaccess(row, lines):
    passes = [l for l in lines if l == "PASS " + row]
    fails = [l for l in lines if l.startswith("FAIL " + row)]
    p = panic(lines)
    if p:
        return False, "the kernel panicked: %s" % p
    if fails:
        return False, fails[0][len("FAIL "):]
    if len(passes) != 1:
        return False, "%d PASS lines, not 1" % len(passes)
    if "halt" not in lines:
        return False, "no halt line"
    return True, "its own verdict"


def run(argv, log=None):
    """ARGV's standard output, stripped; its standard error goes to LOG (when given) and names a failure."""
    r = subprocess.run([str(a) for a in argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if log:
        Path(log).write_bytes(r.stdout + r.stderr)
    if r.returncode:
        last = (r.stderr or r.stdout).decode(errors="replace").strip().splitlines()[-1:]
        raise RuntimeError("%s exited %d: %s" % (Path(str(argv[0])).name, r.returncode, " ".join(last)))
    return r.stdout.decode(errors="replace").strip()


def kvm():
    ok = os.access("/dev/kvm", os.R_OK | os.W_OK)
    if not ok and os.environ.get("PAX_REQUIRE_KVM") == "1":
        raise RuntimeError("PAX_REQUIRE_KVM=1 and /dev/kvm is not usable")
    return ok


def boot(elf, iso, log, firmware, accel):
    """Boot ISO; the serial log's lines and qemu-halt's exit."""
    r = subprocess.run([str(x) for x in [ROOT / "tools/qemu-halt", "--firmware", firmware, "--accel", accel,
                                          "--serial", log, "--timeout", "300", "--no-screen", "--elf", elf,
                                          "--marker", "halt|PANIC .*", "--qemu", "-m", "--qemu", "512M",
                                          "--qemu", "-cpu", "--qemu", "host" if accel == "kvm" else "max", iso]],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    Path(str(log) + ".qemu-halt").write_bytes(r.stdout)
    text = Path(log).read_bytes().decode("latin-1") if Path(log).exists() else ""
    return normal(text), r.returncode


def initramfs_iso(work, elf, name, program, binary, line):
    d = work / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "pax-run").write_text(line + "\n")
    cpio = d / "initramfs.cpio"
    run([ROOT / "tools/mkinitramfs", cpio, "/dev/", "/proc/", "/sys/", "/bin/%s=%s:755" % (program, binary),
         "/etc/pax-run=%s:644" % (d / "pax-run")])
    iso = d / "boot.iso"
    run([ROOT / "tools/mkimage", "--conf", HERE / "limine.conf", "--add", cpio, "initramfs.cpio", elf, iso])
    return iso


def say(row, tier, firmware, ok, why):
    print("%s %s %s %s%s %s" % ("PASS" if ok else "FAIL", row, tier, firmware, "" if ok else ":", why), flush=True)
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tiers", nargs="+", choices=["native", "release"], default=["native", "release"])
    ap.add_argument("--firmwares", nargs="+", choices=["bios", "uefi"], default=["bios", "uefi"])
    ap.add_argument("--rows", choices=["W", "UACCESS", "all"], default="all")
    ap.add_argument("--linux", default=str(HERE / "linux.txt"))
    a = ap.parse_args()
    base = Path(os.environ.get("PAX_BUILD", ROOT / "build")) / "boundaries"
    linux = linux_lines(a.linux)
    rows_w = a.rows in ("W", "all")
    rows_u = a.rows in ("UACCESS", "all")
    names = (SIGNAL_CASES + list(SOCKET_ROWS) if rows_w else []) + (UACCESS_ROWS if rows_u else [])
    good = True
    try:
        accel = "kvm" if kvm() else "tcg"
        if accel == "tcg":
            print("SKIP boundaries-kvm reason=no usable /dev/kvm: every boot runs under TCG", flush=True)
        run([ROOT / "tools/fetch-limine"])
        binaries = base / "bin"
        binaries.mkdir(parents=True, exist_ok=True)
        if rows_w:
            for p in ("signals", "socket"):
                run(["cc", *FREE, "-o", binaries / p, HERE / ("%s.c" % p)])
    except RuntimeError as e:
        for row in names:
            print("FAIL %s: %s" % (row, e), flush=True)
        return 1
    for tier in a.tiers:
        work = base / tier
        work.mkdir(parents=True, exist_ok=True)
        flag = ["--release"] if tier == "release" else []
        elves = {}
        for k in (["kmain_console"] if rows_w else []) + (["kmain_uaccess"] if rows_u else []):
            try:
                elves[k] = run([ROOT / "tools/build-kernel", *flag, "--src", ROOT / "kernel" / ("%s.lu" % k), work],
                               log=work / ("%s.build-kernel.log" % k)).splitlines()[-1]
            except RuntimeError as e:
                elves[k] = None
                print("  %s %s: %s" % (tier, k, e), flush=True)
        for firmware in a.firmwares:
            if firmware == "uefi":
                ovmf = subprocess.run(["bash", "-c", '. "$1/tools/lib.sh"; find_ovmf >/dev/null', "bash", str(ROOT)])
                if ovmf.returncode:
                    required = os.environ.get("PAX_REQUIRE_UEFI") == "1"
                    for row in names:
                        print("%s %s %s uefi reason=no OVMF firmware on this host" % ("FAIL" if required else "SKIP", row, tier),
                              flush=True)
                    good &= not required
                    continue
            if rows_w:
                elf = elves.get("kmain_console")
                for case in SIGNAL_CASES:
                    if not elf:
                        good &= say(case, tier, firmware, False, "kmain_console did not build")
                        continue
                    iso = initramfs_iso(work, elf, "signals-" + case, "signals", binaries / "signals", "/bin/signals " + case)
                    lines, rc = boot(elf, iso, work / ("signals-%s-%s.serial.log" % (case, firmware)), firmware, accel)
                    ok, why = judge_signal(case, lines, linux)
                    if ok and rc:
                        ok, why = False, "qemu-halt exited %d (not halted)" % rc
                    good &= say(case, tier, firmware, ok, why)
                if not elf:
                    for row in SOCKET_ROWS:
                        good &= say(row, tier, firmware, False, "kmain_console did not build")
                else:
                    iso = initramfs_iso(work, elf, "socket", "socket", binaries / "socket", "/bin/socket")
                    lines, rc = boot(elf, iso, work / ("socket-%s.serial.log" % firmware), firmware, accel)
                    for row in SOCKET_ROWS:
                        ok, why = judge_socket(row, lines, linux)
                        if ok and rc:
                            ok, why = False, "qemu-halt exited %d (not halted)" % rc
                        good &= say(row, tier, firmware, ok, why)
            if rows_u:
                elf = elves.get("kmain_uaccess")
                if not elf:
                    for row in UACCESS_ROWS:
                        good &= say(row, tier, firmware, False, "kmain_uaccess did not build")
                    continue
                iso = work / "uaccess.iso"
                if not iso.exists():
                    run([ROOT / "tools/mkimage", elf, iso])
                lines, rc = boot(elf, iso, work / ("uaccess-%s.serial.log" % firmware), firmware, accel)
                for row in UACCESS_ROWS:
                    ok, why = judge_uaccess(row, lines)
                    if ok and rc:
                        ok, why = False, "qemu-halt exited %d (not halted)" % rc
                    good &= say(row, tier, firmware, ok, why)
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
