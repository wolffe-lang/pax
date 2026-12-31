#!/usr/bin/env python3
"""plain-calls.py: the PC rows: ordinary calls that change names and sizes answer as they should, with no power cut.

    plain-calls.py run REPO WORK     every row; exit 1 when a PAX row or a control fails, 2 when a tool or guest did not run
    plain-calls.py pax REPO WORK     the PAX rows alone, where no Linux kernel is at hand: PC-dir's directories are then
                                     made by mke2fs -d, extent-mapped and as full as Linux's
    plain-calls.py selftest          the judge on lines made up here

They run before the flush cuts (flush-cut-row): a call refused for the kernel's own limits shows here in the first
minute. Each row is one boot of tests/mpx6-ext2.d/plain-calls.c on a volume flush-cut.py makes:

  PC-dir         a small ext4 volume with a directory Linux made, its one block full, and one Linux made and left empty
  PC-wide-ext4   a volume of 100 block groups with a file that has one block in each, as extents
  PC-wide-ext3   the same with a block map
  PC-through     PC-dir with each block awaited as it is written (the fstab's `sync`); PAX mounts every row's volume from its
                 fstab, as an installed system does, and writes the others back

Wanted: every call's answer the one POSIX and Linux give (the program holds it), the free blocks and inodes as they are
counted by e2fsck afterwards, and e2fsck -fn clean. Linux runs the same rows as the control.
"""
from pathlib import Path
import re
import runpy
import shutil
import sys

ROWS = {"PC-dir": ("dir", "ext4"), "PC-wide-ext4": ("wide-ext4", "ext4"), "PC-wide-ext3": ("wide-ext3", "ext3"),
        "PC-through": ("dir", "ext4")}


def judge(text, rc, fsck):
    """What is wrong with a row, or []."""
    text = text.replace("\r", "")
    m = re.search(r"^PC calls=(\d+) wrong=(\d+)$", text, re.M)
    if not m or not re.search(r"^PC end$", text, re.M):
        return ["the calls did not end"]
    out = []
    if m[2] != "0" or int(m[1]) < 2000:
        first = re.search(r"^PC WRONG (.*)$", text, re.M)
        out.append(f"{m[2]} of {m[1]} calls answered wrong" + (f", the first: {first[1]}" if first else ""))
    if not re.search(r"^PC umount errno=0$", text, re.M):
        out.append("the volume was not unmounted")
    if "not freed" in text:
        out.append("a file was kept, not freed")
    if rc:
        out.append(f"e2fsck -fn exit {rc}: {' '.join(fsck.split())[-200:]}")
    return out


def tool_dir(fc, out, image):
    """The volume of PC-dir with no Linux at hand."""
    tree = out / "tree"
    (tree / "d").mkdir(parents=True)
    (tree / "e").mkdir()
    for k in range(fc["NAMES"]):
        (tree / "d" / fc["name"](k)).write_bytes(b"")
    (tree / "src").write_bytes(b"")
    fc["mkfs"](out, image, "64M", "ext4", "-d", tree)
    text = fc["debugfs"](out, image, ["stat /d"])
    if not re.search(r"Flags: 0x8[0-9a-f]{4}\b", text) or not re.search(r"Size: 4096\b", text):
        raise fc["ToolError"](f"/d is not one extent-mapped block: {text[-300:]}")
    fc["check_clean"](out, image)


def run(repo, work, linux=True):
    fc = runpy.run_path(str(Path(repo) / "tests/mpx6-ext2.d/flush-cut.py"))
    fail = fc["ToolError"]
    rig = fc["Rig"](repo, Path(work).resolve(), linux)
    base = rig.work / "plain"
    shutil.rmtree(base, ignore_errors=True)
    base.mkdir()
    # the guests of flush-cut.py run a plan with the probe: here the program is the probe, and FS its one word
    bad = broken = 0
    for name, (volume, fs) in ROWS.items():
        for who in ("linux", "pax") if linux else ("pax",):
            out = base / f"{name}-{who}"
            out.mkdir()
            try:
                image = out / f"{volume}.img"
                if volume == "dir" and not linux:
                    tool_dir(fc, out, image)
                else:
                    fc["make_volume"](rig, out, volume)
                text = guest(fc, rig, out, who, image, fs)
                (rig.work / "results-plain").mkdir(exist_ok=True)
                (rig.work / "results-plain" / f"{name}-{who}.serial.txt").write_text(text)
                rc, fsck = fc["tool"](out, "e2fsck", "-fn", image, ok=None)
                why = judge(text, rc, fsck)
                bad += bool(why)
                calls = re.search(r"^PC calls=(\d+)", text.replace("\r", ""), re.M)
                word = "FAIL" if why else "CONTROL" if who == "linux" else "PASS"
                print(f"{word} {name} {who}: " + ("; ".join(why) if why else f"{calls[1]} calls answered as wanted, e2fsck -fn clean"),
                      flush=True)
            except fail as e:
                broken += 1
                print(f"PC-ERROR {name} {who}: {e}", flush=True)
            shutil.rmtree(out, ignore_errors=True)
    print(f"PC-COMPLETE rows={(1 + linux) * len(ROWS)} broken={broken}", flush=True)
    return 2 if broken else 1 if bad else 0


def guest(fc, rig, out, who, image, fs):
    import os
    import subprocess
    import time
    tool, serial = fc["tool"], out / "serial"
    (out / "run").write_text(f"/bin/plain-calls {fs}\n")
    through = out.name.startswith("PC-through-")
    (out / "fstab").write_text(f"/dev/vda /mnt {fs} {'sync' if through else 'defaults'} 0 0\n")
    cpio = out / "pc.cpio"
    tool(out, rig.repo.resolve() / "tools/mkinitramfs", cpio, "/mnt/:755", "/dev/:755",
         f"/bin/plain-calls={rig.work / 'plain-calls'}:755", f"/etc/pax-run={out / 'run'}:644", f"/etc/fstab={out / 'fstab'}:644")
    if who == "pax":
        tool(out, rig.repo.resolve() / "tools/mkimage", "--conf", rig.repo.resolve() / "boot/limine-initramfs.conf", "--add", cpio,
             "initramfs.cpio", rig.work / "kernel.elf", out / "pc.iso")
        argv = [rig.repo.resolve() / "tools/qemu-run", "--serial", serial, "--timeout", "600", out / "pc.iso", "--", "-m", "1G",
                *rig.drive(image, None)]
    else:
        acc = ["-accel", "kvm", "-cpu", "host"] if rig.kvm else ["-accel", "tcg", "-cpu", "max"]
        argv = ["qemu-system-x86_64", "-machine", "q35", *acc, "-m", "1G", "-display", "none", "-monitor", "none", "-serial",
                f"file:{serial}", "-no-reboot", "-nic", "none", "-kernel", rig.kernel, "-initrd", cpio, "-append",
                f"console=ttyS0 quiet loglevel=4 panic=-1 rdinit=/bin/plain-calls -- {fs}", *rig.drive(image, None)]

    def said():
        return serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
    with (out / "qemu.log").open("wb") as log:
        q = subprocess.Popen([*map(str, argv)], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ))
        end = time.monotonic() + 600
        while q.poll() is None and time.monotonic() < end and not re.search(r"^PC end$|^PANIC", said(), re.M):
            time.sleep(0.05)
        if q.poll() is None:
            q.terminate()  # our own QEMU, or our runner, which ends its one QEMU on TERM
            q.wait(timeout=30)
    text = said()
    if not re.search(r"^PC end$|^PANIC", text, re.M):
        raise fc["ToolError"](f"the guest did not end: {text[-500:]} {(out / 'qemu.log').read_text(errors='replace')[-300:]}")
    if who == "pax":
        fc["mode_said"](out.name, [f"mount /dev/vda /mnt {fs} rw{' sync' if through else ''}"], text)
    return text


def selftest():
    good = "PC calls=9000 wrong=0\r\nPC free blocks=5 inodes=6\r\nPC umount errno=0\r\nPC end\r\n"
    assert judge(good, 0, "") == []
    for old, new in (("wrong=0", "wrong=2"), ("calls=9000", "calls=12"), ("umount errno=0", "umount errno=16"), ("PC end", "PC en"),
                     ("PC end", "ext2: inode 9 kept, not freed\nPC end")):
        assert len(judge(good.replace(old, new), 0, "")) == 1, new
    assert "first: round 0 symlink" in judge("PC WRONG round 0 symlink /mnt/a errno=22 want=0\n" + good.replace("wrong=0", "wrong=1"), 0, "")[0]
    assert judge(good, 4, "bad") and judge("PANIC x\n", 0, "")
    print("PASS PC-selftest: the judge, green and on each fault")


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
    elif len(sys.argv) == 4 and sys.argv[1] in ("run", "pax"):
        sys.exit(run(sys.argv[2], sys.argv[3], sys.argv[1] == "run"))
    else:
        sys.exit(__doc__)
