#!/usr/bin/env python3
"""A shared writable mapping on a disk that stops taking writes: do the other disks keep their reads?

    mapped.py KERNEL WORK --label NAME [--rows ROW,...] [--accel auto|kvm|tcg] [--firmware bios|uefi]
    mapped.py --selftest
    mapped.py --images DIR      (the rows' images made with the real tools and read back; QEMU takes the rule file)

A row is MODE-SIZE-CPUS:
  - MODE blk: the failing disk is a virtio disk whose writes to the mapped file's blocks always fail (QEMU's blkdebug,
    one rule per block of the file; every other write succeeds)
  - MODE usb: the failing disk is a USB disk, pulled (QMP device_del) once the pages are written
  - SIZE 3m (768 pages, more than the cache's 512 buffers) or 256k (64 pages, the control)
  - the pull fix's warm rows (W_ROWS, asked by name), usb-3mw-1 and -4: usb-3m, with the mapped file's inode and
    indirect block read into the cache just before the pull (the file runs 1 MiB past the mapping; the probe reads
    /other's r0 first, so the read at once after the pull takes no buffer back, then 64 KiB of that tail; after the
    read at once it asks for the file's last page, past the warm read's read-ahead, whose lookup must find the
    metadata cached: -1 EIO from its data read). A pulled disk whose metadata are cached lets the flusher copy the mapping's pages into the cache again.
Each boot has the failing disk (plain ext2, mounted at /m) and a healthy virtio disk (ext2, at /other), both from
/etc/fstab (write-back). The probe (mapped.c) maps /m/m MAP_SHARED, writes every page, and then, once the failure
is in place, reads /other: at once, after one flusher turn (6 s) and after three (16 s). It runs /other/hello and
/bin/mapped, unmaps and reads again after a turn. A second command reads /other after the first has exited.
The self-contained session (QMP over a unix socket, tools/qemu-run) runs the same at every head that has those tools.

Bounds, each `<BOUND> <label> <row> ok|bad <facts>`, then `PASS|FAIL <row>`:
  OTHER-at0, OTHER-after1, OTHER-after3, UNMAP, EXIT   that read of /other whole and right
  EXEC-other, EXEC-root    the program exits 0 (1000 + n: killed by signal n; 200 + n: execve failed, errno n)
  NOBUF                    no "no buffer to be had" line in the serial
  REQUEUE                  no "a refused write was queued again" line in the serial (pax#923: kernel/block says it
                           when a write its disk refused goes to the queue again, which `victim` cannot give up)
  ONCE                     (every blk row) /other's disk read at most ONCE (96,000) sectors in the boot: 8 times the 1,500
                           blocks of the files the row reads there. A read turned round in the few buffers it had, and
                           asked for each block some 257 times (537,699 sectors)
  COPIED                   (every usb row) the pulled disk's blocks given up since boot, at most COPY_MAX (8, a
                           volume's metadata dirty at the pull): the mapping's pages were not copied into the cache
                           again after the pull (508 in a warm row and 64 in usb-256k-1 at a head without the fix;
                           "fewer than the mapping's pages" let those through)
  END                      only when bad: no DONE or halt, a panic, a driving problem, the layout or the policy wrong,
                           the pages not all written, or the failure never seen (blk: no write error on the failing
                           disk; usb: the disk never gone); on a warm row also the warm read wrong, or the touch
                           not -1 EIO (its lookup did not find the metadata cached: the row tested nothing)
FACTS lines carry the halt's dirty count, the failing disk's errors and refusals, and each read's time.
Exit 0 when every row passed.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import runpy
qmp_greeting = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/qmp_greeting.py'))['greeting']

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOLS = ROOT / "tools"
MIB = 1 << 20
# A boot's limit. A guest that stops prints nothing more and fails here, by name; PACE (below) shows the time of one that
# does not. With each block asked for once (pax#1208) the two slowest rows took 50 s at the most, under the emulator with
# four processors; a read that started over 256 times had taken a boot to 398 s. The same source can run up to 2.8 times
# slower when its code is linked at other addresses, so the limit stays well above what is measured.
BOOT_S = 240
QUIT_S = 20
SIZES = {"3m": 3072, "256k": 256}
ROWS = ["blk-3m-1", "blk-3m-4", "blk-256k-1", "usb-3m-1", "usb-3m-4", "usb-256k-1"]
W_ROWS = ["usb-3mw-1", "usb-3mw-4"]
SIZES["3mw"] = 3072
TAIL_KIB = 1024 # past the warm read's read-ahead (kernel/tree's READ_AHEAD, 128 KiB), so the touch's page is not cached
COPY_MAX = 8
ONCE = 8 * 8 * 1500
READS = (("at0", "r0", "0"), ("after1", "r1", "1"), ("after3", "r3", "3"), ("unmapped", "rmap", "u"),
         ("exited", "rexit", "e"))
BOUND_OF = {"at0": "OTHER-at0", "after1": "OTHER-after1", "after3": "OTHER-after3", "unmapped": "UNMAP",
            "exited": "EXIT"}


def pattern(n, t):
    return bytes((i * 13 + t) & 255 for i in range(n))


def run(argv, **kw):
    argv = [str(a) for a in argv]
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(TOOLS / "e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    r = subprocess.run(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def mkfs(seed, img, mib):
    with img.open("wb") as f:
        f.truncate(mib * MIB)
    run(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-E", "nodiscard", "-d", seed, img])


def other_image(d, probe):
    seed = d / "oseed"
    seed.mkdir()
    (seed / "which").write_text("other\n")
    for _what, name, t in READS:
        (seed / name).write_bytes(pattern(MIB, ord(t)))
    shutil.copyfile(probe, seed / "hello")
    os.chmod(seed / "hello", 0o755)
    img = d / "other.img"
    mkfs(seed, img, 24)
    shutil.rmtree(seed)
    return img


def fail_volume(d, kib):
    """The failing disk's volume (plain ext2, 16 MiB) holding m (kib KiB) and which; (path, m's blocks)."""
    seed = d / "fseed"
    seed.mkdir()
    (seed / "which").write_text("fail\n")
    (seed / "m").write_bytes(pattern(kib * 1024, ord("m")))
    vol = d / "fail.img"
    mkfs(seed, vol, 16)
    shutil.rmtree(seed)
    out = run(["debugfs", "-R", "blocks /m", vol])
    blocks = [int(w) for w in out.split() if w.isdigit()]
    return vol, blocks


def blkdebug_rules(blocks):
    """One rule a 4 KiB block: a write touching its first sector fails with EIO, every time."""
    return "".join(f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nsector = "{b * 8}"\n'
                   f'immediately = "off"\n\n' for b in blocks)


def usb_raw(d, vol):
    """The volume behind an MBR partition at 1 MiB, as a USB disk's image."""
    raw = d / "usb.raw"
    size = vol.stat().st_size
    mbr = bytearray(512)
    mbr[450] = 0x83
    mbr[454:458] = (2048).to_bytes(4, "little")
    mbr[458:462] = (size // 512).to_bytes(4, "little")
    mbr[510:] = b"\x55\xaa"
    with raw.open("wb") as out:
        out.truncate(MIB + size)
        out.write(mbr)
        out.seek(MIB)
        out.write(vol.read_bytes())
    return raw


def make_iso(d, kernel, commands, files):
    runf, cpio, iso = d / "run", d / "test.cpio", d / "test.iso"
    runf.write_text("".join(c + "\n" for c in commands))
    with (d / "image.log").open("wb") as log:
        subprocess.run([TOOLS / "mkinitramfs", cpio, "/dev/", "/proc/", "/sys/", "/tmp/:1777",
                        f"/etc/pax-run={runf}:644", *files], stdout=log, stderr=subprocess.STDOUT, check=True)
        subprocess.run([TOOLS / "mkimage", "--conf", ROOT / "boot/limine-initramfs.conf", "--add", cpio,
                        "initramfs.cpio", kernel, iso], stdout=log, stderr=subprocess.STDOUT, check=True)
    return iso


class Session:
    """One QEMU under tools/qemu-run, its serial in a file and QMP on a unix socket."""

    def __init__(self, d, args, iso, devices):
        self.log = d / "serial.log"
        self.log.touch()
        self.temp = tempfile.TemporaryDirectory()
        self.sock = Path(self.temp.name) / "qmp"
        self.qmp = socket.socket(socket.AF_UNIX)
        self.qmp.settimeout(10)
        self.reader = None
        self.sent = 0
        self.offset = 0
        self.record = (d / "qmp.log").open("w")
        self.runner = (d / "runner.log").open("wb")
        argv = [TOOLS / "qemu-run", "--firmware", args.firmware, "--accel", args.accel, "--timeout", str(BOOT_S),
                "--serial", self.log, iso, "--", "-m", "512M", "-qmp", f"unix:{self.sock},server=on,wait=off",
                *devices]
        self.q = subprocess.Popen(argv, stdout=self.runner, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def connect(self):
        deadline = time.monotonic() + 15
        while not self.sock.exists():
            if self.q.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("no QMP socket")
            time.sleep(0.025)
        self.qmp.connect(str(self.sock))
        self.reader = self.qmp.makefile("rb")
        qmp_greeting(self.reader, self.qmp, record=lambda line: (self.record.write("RX " + line.decode()), self.record.flush()))
        self.execute("qmp_capabilities")

    def receive(self):
        data = self.reader.readline(65537)
        if not data.endswith(b"\n"):
            raise RuntimeError("short QMP message")
        self.record.write("RX " + data.decode())
        self.record.flush()
        return json.loads(data)

    def execute(self, name, **kwargs):
        self.sent += 1
        data = json.dumps(dict(execute=name, arguments=kwargs, id=self.sent)) + "\n"
        self.record.write("TX " + data)
        self.record.flush()
        self.qmp.sendall(data.encode())
        for _ in range(64):
            reply = self.receive()
            if "event" in reply:
                continue
            if reply.get("id") != self.sent or "return" not in reply:
                raise RuntimeError(str(reply))
            return
        raise RuntimeError("no QMP reply")

    def text(self):
        return self.log.read_bytes().replace(b"\r", b"").decode(errors="replace")

    def wait(self, pattern_, timeout):
        until = time.monotonic() + timeout
        regex = re.compile(pattern_, re.M)
        while time.monotonic() < until:
            hit = regex.search(self.text(), self.offset)
            if hit:
                self.offset = hit.end()
                return
            if self.q.poll() is not None:
                break
            time.sleep(0.025)
        said = [x for x in self.text().splitlines() if x.strip()]
        why = "QEMU ended first" if self.q.poll() is not None else f"{timeout} s went by, QEMU still running"
        raise RuntimeError(f"missing {pattern_}: {why}; the guest's last line: {said[-1][:120] if said else 'none'}")

    def close(self):
        try:
            if self.reader and self.q.poll() is None:
                self.execute("quit")
        finally:
            if self.reader:
                self.reader.close()
            self.qmp.close()
            self.runner.close()
            self.record.close()
            try:
                # QEMU 8.2 now and then never ends after `quit`, idle, its guest halted and its rows read (7 boots
                # of 190): ended here, not waited for to the row's limit
                try:
                    self.q.wait(timeout=QUIT_S)
                except subprocess.TimeoutExpired:
                    print(f"NOTE {self.log.parent.name}: QEMU did not end {QUIT_S} s after quit; ended", flush=True)
                    self.q.terminate() # tools/qemu-run ends its QEMU
                self.q.wait(timeout=60)
            finally:
                self.temp.cleanup()


def pace(label, seen, four, one, bound):
    """The time to `bound`'s read at four processors over the same at one: read, not judged (BOOT_S has why). Four pairs of
    boots under the emulator had 1.13 to 1.32, on two hosts. Before a read asked only for what the cache holds (pax#1208)
    it was 1.7 to 2.3, and up to 4.1 where the code was linked at slow addresses."""
    at = [re.search(r"\bat_ms=(\d+)", x) for r in (four, one) for b, _k, x in seen.get(r, ()) if b == bound]
    if len(at) == 2 and at[1] and int(at[1][1]) and not at[0]:
        print(f"PACE {label} {four} no time, {one} {int(at[1][1]) / 1000:.1f} s: the ratio is 1.1 to 1.3 as a rule, "
              f"and the limit is {BOOT_S * 1000 / int(at[1][1]):.1f}, so look for a stop first", flush=True)
    if len(at) == 2 and all(at) and int(at[1][1]):
        a, b = int(at[0][1]), int(at[1][1])
        print(f"PACE {label} {four} {a / 1000:.1f} s, {one} {b / 1000:.1f} s, ratio {a / b:.2f} "
              "(1.1 to 1.3 usual; 2 and more: look at ONCE, a block may be asked for again and again)", flush=True)


def facts(text, mode):
    f = {"layout": re.findall(r"^MAP layout (ok|wrong)$", text, re.M),
         "written": re.findall(r"^MAP written pages=(\d+)$", text, re.M),
         "gone": re.findall(r"^MAP gone ms=(-?\d+)$", text, re.M),
         "reads": {m[0]: m[1:] for m in re.findall(
             r"^MAP read (\w+) bytes=(\d+) errno=(\d+) right=(\d) ms=(\d+) at=(\d+)$", text, re.M)},
         "execs": {m[0]: m[1:] for m in re.findall(r"^MAP exec (\w+) status=(-?\d+) ms=(\d+) at=(\d+)$", text, re.M)},
         "munmap": re.findall(r"^MAP munmap rc=(-?\d+) errno=(\d+) ms=(\d+)$", text, re.M),
         "nobuf": len(re.findall(r"no buffer to be had", text)),
         "requeued": len(re.findall(r"a refused write was queued again", text)),
         "cache": re.findall(r"cache \d+ buffers, .* (\d+) dirty, policy (\S+)$", text, re.M),
         "done": bool(re.search(r"^MAP DONE$", text, re.M)),
         "halt": bool(re.search(r"^halt$", text, re.M)),
         "panic": "PANIC" in text,
         "warm": re.findall(r"^MAP warm bytes=(-?\d+) errno=(\d+) right=(\d)$", text, re.M),
         "touch": re.findall(r"^MAP touch rc=(-?\d+) errno=(\d+)$", text, re.M),
         # the kernel names the volume's device, the partition: sda1, or sda
         "boot_given": [int(n) for n in re.findall(r"^block: sda1?: given up since boot: (\d+) blocks", text, re.M)],
         "line_given": [int(n) for n in re.findall(r"^block: sda1?: (\d+) (?:blocks|buffers) given up", text, re.M)]}
    name = "vda" if mode == "blk" else "sda"
    books = re.findall(rf"^block: {name}: \d+ reads \(\d+ sectors\), \d+ writes \(\d+ sectors\), \d+ flushes, "
                       rf"(\d+) errors, (\d+) refused", text, re.M)
    f["faildisk"] = books[-1] if books else None
    return f


def once(text):
    """The ONCE bound's verdict, from the halt's line of /other's disk (the second virtio disk)."""
    n = re.findall(r"^block: vdb: \d+ reads \((\d+) sectors\)", text, re.M)
    return ("ONCE", "ok" if n and 0 < int(n[-1]) <= ONCE else "bad", f"vdb_sectors={n[-1] if n else None} want at most {ONCE}")


def judge(row, text, problem=""):
    mode, size, _cpus = row.split("-")
    f = facts(text, mode)
    out = []
    for what, _name, _t in READS:
        r = f["reads"].get(what)
        ok = r is not None and r[0] == str(MIB) and r[2] == "1"
        out.append((BOUND_OF[what], "ok" if ok else "bad",
                    f"bytes={r[0]} errno={r[1]} at_ms={r[4]}" if r else "no read"))
    for what in ("other", "root"):
        e = f["execs"].get(what)
        out.append((f"EXEC-{what}", "ok" if e is not None and e[0] == "0" else "bad",
                    f"status={e[0]} at_ms={e[2]}" if e else "never ran"))
    out.append(("NOBUF", "ok" if f["nobuf"] == 0 else "bad", f"lines={f['nobuf']}"))
    out.append(("REQUEUE", "ok" if f["requeued"] == 0 else "bad", f"lines={f['requeued']}"))
    policy = f["cache"][-1][1] if f["cache"] else None
    pages = SIZES[size] // 4
    warm = size.endswith("w")
    if mode == "blk":
        out.append(once(text))
    if mode == "usb":
        given = max(f["boot_given"][-1:] + [sum(f["line_given"])])
        out.append(("COPIED", "ok" if given <= COPY_MAX else "bad",
                    f"given={given} since_boot={f['boot_given'][-1:]} lines={len(f['line_given'])} touch={f['touch']}"))
    seen = (f["faildisk"] is not None and int(f["faildisk"][0]) > 0) if mode == "blk" else \
        (bool(f["gone"]) and int(f["gone"][-1]) >= 0)
    if (not f["done"] or not f["halt"] or f["panic"] or problem or f["layout"] != ["ok"] or policy != "write-back"
            or f["written"] != [str(pages)] or not seen
            or (warm and (f["warm"] != [("65536", "0", "1")] or f["touch"] != [("-1", "5")]))):
        out.append(("END", "bad", f"done={f['done']} halt={f['halt']} panic={f['panic']} layout={f['layout']} "
                                  f"policy={policy} written={f['written']} failure_seen={seen} warm={f['warm']} "
                                  f"touch={f['touch']} "
                                  f"{problem}".strip()))
    dirty = f["cache"][-1][0] if f["cache"] else None
    fd = f["faildisk"]
    fact = (f"dirty_at_halt={dirty} faildisk_errors={fd[0] if fd else None} faildisk_refused={fd[1] if fd else None} "
            f"munmap={f['munmap'][-1] if f['munmap'] else None} gone={f['gone']}")
    return out, fact


def boot(args, row):
    mode, size, cpus = row.split("-")
    kib = SIZES[size]
    warm = size.endswith("w")
    d = args.work / row
    d.mkdir()
    other = other_image(d, args.work / "mapped")
    vol, blocks = fail_volume(d, kib + (TAIL_KIB if warm else 0))
    if mode == "blk":
        cfg = d / "fail.cfg"
        cfg.write_text(blkdebug_rules(blocks))
        devices = ["-smp", cpus, "-drive", f"file=blkdebug:{cfg}:{vol},format=raw,if=none,id=fail",
                   "-device", "virtio-blk-pci,drive=fail"]
        table = "/dev/vda /m ext2 defaults 0 0\n/dev/vdb /other ext2 defaults 0 0\n"
        failing = vol
    else:
        failing = usb_raw(d, vol)
        vol.unlink()
        devices = ["-smp", cpus, "-device", "qemu-xhci,id=bus,p2=8,p3=8",
                   "-drive", f"file={failing},format=raw,if=none,id=drivea",
                   "-device", "usb-storage,id=diska,bus=bus.0,port=1,drive=drivea,removable=on"]
        table = "/dev/sda1 /m ext2 defaults 0 0\n/dev/vda /other ext2 defaults 0 0\n"
    devices += ["-drive", f"file={other},format=raw,if=none,id=other", "-device", "virtio-blk-pci,drive=other"]
    (d / "fstab").write_text(table)
    files = ["/m/", "/other/", f"/etc/fstab={d / 'fstab'}:644", f"/bin/mapped={args.work / 'mapped'}:755"]
    iso = make_iso(d, args.kernel, [f"/bin/mapped run {kib} {'usbw' if warm else mode}", "/bin/mapped after"], files)
    guest = Session(d, args, iso, devices)
    problem = ""
    try:
        guest.connect()
        if mode == "usb":
            guest.wait(r"^MAP pull$", 120)
            time.sleep(0.3)
            guest.execute("device_del", id="diska")
        else:
            guest.wait(r"^MAP armed$", 120)
        guest.wait(r"^MAP DONE$", BOOT_S)
        guest.wait(r"^halt$", 120)
    except Exception as exc:
        problem = repr(exc)[:300]
    finally:
        try:
            guest.close()
        except Exception as exc:
            (d / "close.txt").write_text(repr(exc))
    text = guest.text()
    failing.unlink()
    other.unlink()
    return text, problem


def check_images(d):
    """The rows' images made with the real tools and read back, and QEMU taking a rule file: [problem]."""
    bad = []
    d.mkdir(parents=True, exist_ok=False)
    probe = d / "probe"
    probe.write_bytes(b"\x7fELF" + bytes(60))
    other = other_image(d, probe)
    run(["e2fsck", "-fn", other])
    for _what, name, _t in READS:
        if not re.search(rf"Size: {MIB}\b", run(["debugfs", "-R", f"stat /{name}", other])):
            bad.append(f"other: {name}'s size")
    if "other" not in run(["debugfs", "-R", "cat /which", other]):
        bad.append("other: which")
    for size, kib in SIZES.items():
        kib += TAIL_KIB if size.endswith("w") else 0
        sub = d / size
        sub.mkdir()
        vol, blocks = fail_volume(sub, kib)
        run(["e2fsck", "-fn", vol])
        if len(blocks) < kib // 4:
            bad.append(f"{size}: {len(blocks)} blocks for {kib // 4} pages")
        rules = blkdebug_rules(blocks)
        if rules.count("[inject-error]") != len(blocks):
            bad.append(f"{size}: rules")
        cfg = sub / "fail.cfg"
        cfg.write_text(rules)
        r = subprocess.run(["qemu-system-x86_64", "-machine", "none", "-nodefaults", "-display", "none",
                            "-monitor", "stdio", "-drive", f"file=blkdebug:{cfg}:{vol},format=raw,if=none,id=fail"],
                           input="quit\n", capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            bad.append(f"{size}: QEMU refused the rule file: {(r.stdout + r.stderr)[-200:]!r}")
        if shutil.which("qemu-io"):
            # a write to the file's first block fails; one to the superblock's block does not
            copy = sub / "copy.img"
            shutil.copyfile(vol, copy)
            spec = f"blkdebug:{cfg}:{copy}"
            hit = subprocess.run(["qemu-io", "-f", "raw", "-c", f"write -P 0x55 {blocks[0] * 4096} 4096", spec],
                                 capture_output=True, text=True, timeout=60)
            miss = subprocess.run(["qemu-io", "-f", "raw", "-c", "write -P 0x55 1048576 4096", spec],
                                  capture_output=True, text=True, timeout=60)
            if "error" not in (hit.stdout + hit.stderr).lower():
                bad.append(f"{size}: qemu-io wrote the failing block: {(hit.stdout + hit.stderr)[-160:]!r}")
            if "wrote" not in miss.stdout:
                bad.append(f"{size}: qemu-io could not write elsewhere: {(miss.stdout + miss.stderr)[-160:]!r}")
            copy.unlink()
            print(f"mapped images: {size}: qemu-io: the file's block refused, another written")
        else:
            print(f"mapped images: {size}: no qemu-io here; the blk rows' error counts are the check")
        raw = usb_raw(sub, vol)
        head = raw.read_bytes()[:512]
        if head[450] != 0x83 or int.from_bytes(head[454:458], "little") != 2048:
            bad.append(f"{size}: the MBR")
        raw.unlink()
        vol.unlink()
    other.unlink()
    return bad


def selftest():
    bad = []
    good = ("MAP layout ok\nMAP written pages=768\nMAP armed\n"
            + "".join(f"MAP read {w} bytes=1048576 errno=0 right=1 ms=40 at={i * 6000}\n"
                      for i, (w, _n, _t) in enumerate(READS))
            + "MAP exec other status=0 ms=30 at=16100\nMAP exec root status=0 ms=20 at=16200\n"
              "MAP munmap rc=0 errno=0 ms=1\nMAP DONE\n"
              "block: vda: 9 reads (72 sectors), 3 writes (24 sectors), 0 flushes, 3 errors, 0 refused; cache 512 "
              "buffers, 1 hits, 2 misses, 3 taken back, 4 fresh, 5 written again while dirty, 64 dirty, policy "
              "write-back\nblock: vdb: 1400 reads (11200 sectors), 5 writes (40 sectors), 6 flushes, 0 errors, 0 refused\nhalt\n")
    v, fact = judge("blk-3m-1", good)
    if [b for b, k, _x in v if k != "ok"] or "dirty_at_halt=64 faildisk_errors=3" not in fact:
        bad.append(f"a right row judged {v} {fact}")
    def verdicts(row, text, problem=""):
        return {b: k for b, k, _x in judge(row, text, problem)[0]}
    if verdicts("blk-3m-1", good.replace("read after1 bytes=1048576 errno=0 right=1",
                                         "read after1 bytes=0 errno=5 right=0"))["OTHER-after1"] != "bad":
        bad.append("a failed read of the other disk passed")
    if verdicts("blk-3m-1", good.replace("exec other status=0", "exec other status=1007"))["EXEC-other"] != "bad":
        bad.append("a program killed by SIGBUS passed")
    if verdicts("blk-3m-1", good + "block: a refused write was queued again\n")["REQUEUE"] != "bad":
        bad.append("a refused write queued again passed")
    if verdicts("blk-3m-1", good + "block: no buffer to be had\n")["NOBUF"] != "bad":
        bad.append("a cache with no buffer to give passed")
    if verdicts("blk-3m-1", good.replace(", 3 errors,", ", 0 errors,")).get("END") != "bad":
        bad.append("a failing disk that never failed passed")
    if verdicts("blk-3m-1", good.replace("layout ok", "layout wrong")).get("END") != "bad":
        bad.append("disks the wrong way round passed")
    if verdicts("blk-3m-1", good.replace("MAP DONE\n", "")).get("END") != "bad":
        bad.append("a missing DONE passed")
    if verdicts("blk-3m-1", good.replace("policy write-back", "policy write-through")).get("END") != "bad":
        bad.append("a write-through cache passed")
    for n, want in ((96000, "ok"), (96001, "bad"), (537699, "bad"), (0, "bad")):
        if verdicts("blk-3m-1", good.replace("(11200 sectors)", f"({n} sectors)"))["ONCE"] != want:
            bad.append(f"{n} sectors of the other disk not {want}")
    if verdicts("blk-3m-1", good.replace("block: vdb:", "block: vdc:"))["ONCE"] != "bad":
        bad.append("no line for the other disk passed")
    if verdicts("blk-256k-1", good).get("END") != "bad":
        bad.append("768 pages for a 256 KiB row passed")
    usb = good.replace("MAP armed\n", "MAP pull\nMAP gone ms=40\n").replace("block: vda:", "block: sda:")
    if [b for b, k in verdicts("usb-3m-4", usb).items() if k != "ok"]:
        bad.append("a right USB row judged wrong")
    if verdicts("usb-3m-4", usb.replace("gone ms=40", "gone ms=-1")).get("END") != "bad":
        bad.append("a disk never gone passed")
    if verdicts("blk-3m-1", good, "RuntimeError('missing ^MAP DONE$')").get("END") != "bad":
        bad.append("a driving problem passed")
    warm = usb.replace("MAP pull\n", "MAP warm bytes=65536 errno=0 right=1\nMAP pull\n").replace(
        "MAP exec other", "MAP touch rc=-1 errno=5\nMAP exec other")
    vw = verdicts("usb-3mw-1", warm)
    if [b for b, k in vw.items() if k != "ok"] or "COPIED" not in vw:
        bad.append(f"a right warm row judged {vw}")
    if "COPIED" not in verdicts("usb-3m-1", usb) or "COPIED" in verdicts("blk-3m-1", good):
        bad.append("COPIED not judged on every usb row alone")
    if verdicts("usb-256k-1", usb + "block: sda1: given up since boot: 64 blocks, their writes lost\n")["COPIED"] != "bad":
        bad.append("a 256 KiB mapping copied again passed")
    for planted, bound in ((warm + "block: sda1: given up since boot: 1536 blocks, their writes lost\n", "COPIED"),
                           (warm + "block: sda: given up since boot: 1536 blocks, their writes lost\n", "COPIED"),
                           (warm.replace("touch rc=-1 errno=5", "touch rc=0 errno=0"), "END"),
                           (warm.replace("MAP touch rc=-1 errno=5\n", ""), "END"),
                           (warm.replace("MAP exec other", "block: sda1: 500 blocks given up, x\nblock: sda1: 300 "
                                                           "blocks given up, x\nMAP exec other"), "COPIED"),
                           (warm.replace("warm bytes=65536 errno=0 right=1", "warm bytes=-1 errno=5 right=0"), "END"),
                           (usb.replace("MAP pull\n", "MAP warm bytes=65536 errno=0 right=0\nMAP pull\n"), "END")):
        if verdicts("usb-3mw-4", planted).get(bound) != "bad":
            bad.append(f"a planted {bound} miss in a warm row passed")
    if verdicts("usb-3mw-1", warm + "block: sda1: given up since boot: 508 blocks, their writes lost\n")["COPIED"] != "bad" \
            or verdicts("usb-3mw-1", warm + "block: sda1: given up since boot: 9 blocks, their writes lost\n")["COPIED"] != "bad":
        bad.append("a copy of the mapping passed")
    if verdicts("usb-3mw-1", warm + "block: sda1: given up since boot: 8 blocks, their writes lost\n")["COPIED"] != "ok" \
            or verdicts("usb-3mw-1", warm + "block: sdb1: given up since boot: 900 blocks, x\n")["COPIED"] != "ok":
        bad.append("8 blocks given up, or another disk's, judged as the mapping copied again")
    if set(W_ROWS) & set(ROWS) or SIZES["3mw"] != SIZES["3m"]:
        bad.append("the warm rows")
    rules = blkdebug_rules([10, 11])
    if rules.count("[inject-error]") != 2 or 'sector = "80"' not in rules or 'sector = "88"' not in rules \
            or 'event = "write_aio"' not in rules or 'errno = "5"' not in rules:
        bad.append("the rule file")
    if pattern(3, ord("0")) != bytes([48, 61, 74]):
        bad.append("the pattern")
    import contextlib, io
    a, b = [("OTHER-after1", "ok", "bytes=1048576 errno=0 at_ms=133842")], [("OTHER-after1", "ok", "bytes=1048576 errno=0 at_ms=53190")]
    for seen, want in (({"4": a, "1": b}, "4 133.8 s, 1 53.2 s, ratio 2.52 "), ({"4": [("OTHER-after1", "bad", "no read")], "1": b}, "the limit is 4.5, so look for a stop first"), ({"1": b}, "")):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pace("t", seen, "4", "1", "OTHER-after1")
        if (want not in out.getvalue()) if want else out.getvalue():
            bad.append(f"the time at four processors over one: {out.getvalue()!r}")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("mapped selftest: FAIL " + b)
        print(f"mapped selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    if argv[1:2] == ["--images"] and len(argv) == 3:
        bad = check_images(Path(argv[2]))
        for b in bad:
            print("mapped images: FAIL " + b)
        print(f"mapped images: {'FAIL' if bad else 'ok'}")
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
        print(f"mapped: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    rows = args.rows.split(",") if args.rows else ROWS
    if [r for r in rows if r not in ROWS + W_ROWS]:
        print("mapped: unknown rows", file=sys.stderr)
        return 2
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    run(["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "mapped.c", "-o", args.work / "mapped"])
    failed, seen = 0, {}
    for row in rows:
        try:
            text, problem = boot(args, row)
            verdicts, fact = judge(row, text, problem)
        except Exception as exc:
            verdicts, fact = [("END", "bad", "infrastructure: " + repr(exc)[:300])], ""
        seen[row] = verdicts
        for bound, verdict, x in verdicts:
            print(f"{bound} {args.label} {row} {verdict} {x}", flush=True)
        print(f"FACTS {args.label} {row} {fact}", flush=True)
        ok = all(v == "ok" for _b, v, _x in verdicts)
        print(("PASS " if ok else "FAIL ") + row, flush=True)
        failed += not ok
    pace(args.label, seen, "blk-3m-4", "blk-3m-1", "OTHER-after1")
    print(f"mapped {args.label}: {len(rows)} rows, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
