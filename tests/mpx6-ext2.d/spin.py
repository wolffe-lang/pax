#!/usr/bin/env python3
"""pax#652's SPIN rows: a file block that cannot be read ends a copy, never loops it.

  spin.py --kernel ELF --out DIR [--firmware bios|uefi] [--rows ROW,...]
  spin.py --selftest

ELF is the shipped kmain_console. Each row is one boot: /etc/fstab mounts the row's disk (vda) at /mnt, plain ext2;
/etc/pax-run runs tests/mpx6-ext2.d/spin.c (`/bin/spin <row>`), and for the ELF rows the kernel's own exec of a
program on the volume between two of its lines; vdb is a scratch disk. The volume (pinned mke2fs -t ext2 -b 4096 -d,
64 MiB) holds good (8192 'A'), bad (8192 'A'), badfirst (4096 'A'), prog and proggood (tests/mpx6-ext2.d/
spin-hello.c, static; its file block 1 inside a PT_LOAD's file range). Pinned debugfs then points bad's block 1,
badfirst's block 0 and prog's block 1 past the volume's end (`sif ... block[N]`): no fault injection. The two eio
rows instead keep the map whole and make QEMU's blkdebug fail every read of good's (proggood's) block 1.

A row that does not answer: its probe said `SPIN <row> call <what>` (or the run list's line before an exec) and
then nothing for 30 s; QEMU's monitor (QMP) is asked for the registers then, and the row fails as hung.

  SPIN-control     every target from the whole file good: sendfile onto /dev/null, a pipe, a regular file and vdb's
                   node 8192, the console 4096, a pty's slave 64 (the master reads 64), splice and copy_file_range
                   8192, every byte read back 'A'; the kernel runs /mnt/proggood (`SPIN hello`).
  SPIN-null        sendfile(bad) onto /dev/null: 4096, offset 4096; again: -1 errno 5, offset 4096.
  SPIN-null-first  sendfile(badfirst) onto /dev/null: -1/5, offset 0.
  SPIN-pipe        onto a pipe: 4096, the 4096 bytes read back 'A'; again: -1/5.
  SPIN-console     onto the console: 4096; again: -1/5.
  SPIN-file        onto a regular file (/tmp): 4096, its 4096 bytes 'A', its size 4096; again: -1/5.
  SPIN-copy        copy_file_range onto a regular file: the same.
  SPIN-splice      splice from the file onto a pipe: as SPIN-pipe.
  SPIN-node        sendfile(badfirst) onto vdb's node: -1/5, vdb's first block still zeros.
  SPIN-pty         onto a pty's slave: -1/5, the master reads nothing (EAGAIN).
  SPIN-elf         the kernel's exec of /mnt/prog: `user: exec /mnt/prog: refused: the file could not be read`
                   once, and once `user: exec /mnt/prog: file byte N could not be read` (N: the first byte of file
                   block 1 a PT_LOAD holds, from readelf); no `SPIN hello`; the run list's next line runs.
  SPIN-eio-pipe    SPIN-pipe with good, its block 1 failing every read (blkdebug): the same answers; every
                   failed request in QEMU's trace a read of that block.
  SPIN-eio-elf     SPIN-elf with proggood failing so: the same two lines.
Every row: `SPIN DONE`, the kernel's `halt`, no PANIC; ext2's damage line at most once. Before pax#652 every row
but the control hangs.

Prints `PASS <row> ...` or `FAIL <row> ...` at column 0 for every row asked, then `spin: <n> rows, <k> failed`.
Exit 0 when every row passed, 1 otherwise, 2 on a usage or tool error.
"""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess
import sys
import time
qmp_greeting = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/qmp_greeting.py'))['greeting']

ROOT = Path(__file__).resolve().parents[2]
QUIT = runpy.run_path(str(ROOT / "tests/mpx6-fsck.d/monitor.py"))["quit_qmp"]
EIO, EAGAIN = 5, 11
SIZE = 64 * 1024 * 1024
SILENCE = 30.0  # seconds of no serial after a row's last call before it counts as hung
CAP = 150.0     # a boot's whole limit


def process(argv, **kw):
    argv = list(map(str, argv))
    if argv[0] in ("mke2fs", "debugfs", "dumpe2fs", "e2fsck") and os.environ.get("PAX_E2FS_NATIVE") != "1":
        argv = [str(ROOT / "tools/e2fs"), str(Path(argv[-1]).resolve().parent), *argv]
    return subprocess.run(argv, **kw)


def run(argv, **kw):
    r = process(argv, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {argv}\n{r.stdout}\n{r.stderr}")
    return r.stdout + r.stderr


def bmap(image, name, idx):
    """debugfs's `bmap`: file block `idx` of /`name`'s block on the volume (0 for a hole)."""
    out = run(["debugfs", "-R", f"bmap /{name} {idx}", image])
    m = re.search(r"^(\d+)\s*$", out, re.M)
    if not m:
        raise RuntimeError(f"debugfs bmap /{name} {idx}: {out.strip()[-200:]}")
    return int(m[1])


def norm(text):
    """Serial text without terminal escapes or carriage returns (tools/lib.sh's serial_norm)."""
    text = re.sub(r"\x1b\[[0-9;?=<>]*[A-Za-z]", "", text)
    text = re.sub(r"\x1b[()][A-Za-z0-9]", "", text)
    text = re.sub(r"\x1b[c78DEHM=>]", "", text)
    return text.replace("\r", "")


def value(text, name):
    m = re.search(r"^SPIN " + re.escape(name) + r" rc=(-?\d+) errno=(\d+)\s*$", text, re.M)
    return tuple(map(int, m.groups())) if m else None


def fact(text, name):
    m = re.search(r"^SPIN " + re.escape(name) + r"=(-?\d+)\s*$", text, re.M)
    return int(m[1]) if m else None


def eq(v):
    return lambda x: x == v


def nonneg(x):
    return x is not None and x[0] >= 0


# name: (run-list lines after the probe's own, its source when eio, the probe's answers)
COPY_THEN_EIO = {"first": eq((4096, 0)), "pos-first": eq((4096, 0)), "second": eq((-1, EIO)), "pos-second": eq((4096, 0))}
DRAINED = {"drained": eq((4096, 0)), "#drained-a": eq(1)}
ROWS = {
    "SPIN-control": ([], None, {"null": eq((8192, 0)), "console": eq((4096, 0)), "pipe": eq((8192, 0)), "#pipe-a": eq(1),
                                "splice": eq((8192, 0)), "#splice-a": eq(1), "file": eq((8192, 0)), "#file-a": eq(1),
                                "copy": eq((8192, 0)), "#copy-a": eq(1), "node": eq((8192, 0)), "#node-a": eq(1),
                                "pty": eq((64, 0)), "#pty-read": eq(64)}),
    "SPIN-null": ([], None, dict(COPY_THEN_EIO)),
    "SPIN-null-first": ([], None, {"first": eq((-1, EIO)), "pos-first": eq((0, 0))}),
    "SPIN-pipe": ([], None, dict(COPY_THEN_EIO, **DRAINED)),
    "SPIN-console": ([], None, dict(COPY_THEN_EIO)),
    "SPIN-file": ([], None, dict(COPY_THEN_EIO, **DRAINED, **{"out-open": nonneg, "#out-size": eq(4096)})),
    "SPIN-copy": ([], None, dict(COPY_THEN_EIO, **DRAINED, **{"out-open": nonneg, "#out-size": eq(4096)})),
    "SPIN-splice": ([], None, dict(COPY_THEN_EIO, **DRAINED)),
    "SPIN-node": ([], None, {"out-open": nonneg, "first": eq((-1, EIO)), "pos-first": eq((0, 0)),
                             "#node-untouched": eq(1)}),
    "SPIN-pty": ([], None, {"ptm-open": nonneg, "pts-open": nonneg, "first": eq((-1, EIO)), "pos-first": eq((0, 0)),
                            "ptm-read": eq((-1, EAGAIN))}),
    "SPIN-elf": (["/mnt/prog"], None, {}),
    "SPIN-eio-pipe": ([], "good", dict(COPY_THEN_EIO, **DRAINED)),
    "SPIN-eio-elf": (["/mnt/proggood"], "proggood", {}),
}
ELF_ROWS = ("SPIN-elf", "SPIN-eio-elf")


def run_list(name):
    """The row's /etc/pax-run lines."""
    extra, _eio, _probe = ROWS[name]
    if name in ELF_ROWS:
        return ["/bin/spin elf-before", *extra, "/bin/spin elf-after"]
    if name == "SPIN-control":
        return ["/bin/spin control", "/mnt/proggood", "/bin/spin elf-after"]
    return ["/bin/spin " + name[len("SPIN-"):]]


def first_load_byte(readelf):
    """`readelf -lW`'s PT_LOADs in order: the first file byte of block 1 (4096..8191) one holds, or None."""
    for m in re.finditer(r"^\s*LOAD\s+0x([0-9a-f]+)\s+0x[0-9a-f]+\s+0x[0-9a-f]+\s+0x([0-9a-f]+)", readelf, re.M):
        off, filesz = int(m[1], 16), int(m[2], 16)
        if off < 8192 and 4096 < off + filesz:
            return max(off, 4096)
    return None


def parse_registers(text):
    """QEMU's `info registers` dump: (RIP or EIP, its hex, IF) or None. A 64-bit vCPU's dump names RIP and RFL, a
    32-bit or real-mode one EIP and EFL (a vCPU at reset: EIP=0000fff0 EFL=00000002)."""
    ip = re.search(r"\b([RE]IP)=([0-9a-f]+)", text)
    fl = re.search(r"\b[RE]FL=([0-9a-f]+)", text)
    if not ip or not fl:
        return None
    return ip[1], ip[2], (int(fl[1], 16) >> 9) & 1


def hung(text):
    """None when the probe finished (`SPIN DONE`), else the last SPIN line before the silence."""
    if re.search(r"^SPIN DONE\s*$", text, re.M):
        return None
    lines = re.findall(r"^SPIN .*$", text, re.M)
    return lines[-1] if lines else "(no SPIN line)"


def failed_requests(path):
    """QEMU's virtio-blk trace: every failed request (kind, sector, count), of any device: only vda has blkdebug's
    rule, so a failure anywhere else is a row's failure too."""
    pend, bad = {}, []
    rw = re.compile(r"virtio_blk_handle_(write|read) vdev (\S+) req (\S+) sector (\d+) nsectors (\d+)")
    done = re.compile(r"virtio_blk_req_complete vdev (\S+) req (\S+) status (\d+)")
    for line in Path(path).read_text(errors="replace").splitlines():
        m = rw.search(line)
        if m:
            pend[(m[2], m[3])] = (m[1], int(m[4]), int(m[5]))
            continue
        m = done.search(line)
        if m:
            ev = pend.pop((m[1], m[2]), ("flush", 0, 0))  # a completion with no request event: a FLUSH
            if int(m[3]) != 0:
                bad.append(ev)
    return bad


def judge(name, text, trace_bad=None, sector=None, regs=None, byte=4096):
    """Why the row is not as wanted (empty: it is)."""
    why = []
    h = hung(text)
    if h == "(no SPIN line)":
        why.append(f"the probe never started within {int(CAP)} s" + (" (a PANIC)" if "PANIC" in text else ""))
        return why
    if h is not None:
        why.append(f"hung: no answer within {int(SILENCE)} s after `{h}`" + (f" ({regs})" if regs else ""))
        return why
    if "PANIC" in text:
        why.append("a PANIC")
    if not re.search(r"^halt\s*$", text, re.M):
        why.append("the kernel never said halt")
    if len(re.findall(r"ext2: vda: a block past the volume's end", text)) > 1:
        why.append("ext2's damage line said more than once")
    _extra, eio, probe = ROWS[name]
    for key, test in probe.items():
        got = fact(text, key[1:]) if key.startswith("#") else value(text, key)
        if not test(got):
            why.append(f"{key.lstrip('#')}={got}")
    if name in ELF_ROWS:
        prog = ROWS[name][0][0]
        for line in (f"user: exec {prog}: refused: the file could not be read",
                     f"user: exec {prog}: file byte {byte} could not be read"):
            if len(re.findall(r"^" + re.escape(line) + r"\s*$", text, re.M)) != 1:
                why.append("not once: `" + line + "`")
        if re.search(r"^SPIN hello\s*$", text, re.M):
            why.append("the damaged program ran")
        if not re.search(r"^SPIN elf-after start\s*$", text, re.M):
            why.append("the run list's next line did not run")
    if name == "SPIN-control" and not re.search(r"^SPIN hello\s*$", text, re.M):
        why.append("the kernel did not run /mnt/proggood")
    if eio is not None:
        if not trace_bad:
            why.append("no failed request in QEMU's trace")
        for kind, first, count in trace_bad or []:
            if kind != "read" or not first <= sector < first + max(count, 1):
                why.append(f"a failed request not the row's: {kind} {first}+{count}")
                break
    return why


class Runner:
    def __init__(self, a):
        self.a = a
        self.out = a.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.failed = 0
        d = ROOT / "tests/mpx6-ext2.d"
        self.probe, self.hello = self.out / "spin", self.out / "hello"
        for src, dst in ((d / "spin.c", self.probe), (d / "spin-hello.c", self.hello)):
            run(["cc", "-static", "-O2", "-Wall", "-Wextra", "-Werror", src, "-o", dst])
        self.covered()
        self.fixtures()

    def covered(self):
        """The file byte the loader first asks of spin-hello's block 1 (bytes 4096..8191): the PT_LOADs in their
        order, the first whose file range meets the block; none, and the ELF rows would prove nothing."""
        self.byte = first_load_byte(run(["readelf", "-lW", self.hello]))
        if self.byte is None:
            raise RuntimeError("spin-hello's file block 1 is in no PT_LOAD's file range")

    def fixtures(self):
        seed = self.out / "seed"
        seed.mkdir()
        (seed / "good").write_bytes(b"A" * 8192)
        (seed / "bad").write_bytes(b"A" * 8192)
        (seed / "badfirst").write_bytes(b"A" * 4096)
        for n in ("prog", "proggood"):
            (seed / n).write_bytes(self.hello.read_bytes())
            os.chmod(seed / n, 0o755)
        self.clean = self.out / "clean.img"
        with self.clean.open("wb") as f:
            f.truncate(SIZE)
        run(["mke2fs", "-q", "-F", "-t", "ext2", "-b", "4096", "-U", "06520652-0652-4652-8652-000000000652",
             "-E", "nodiscard", "-d", seed, self.clean])
        blocks = int(re.search(r"^Block count:\s+(\d+)", run(["dumpe2fs", "-h", self.clean]), re.M)[1])
        self.past = blocks + 1
        self.damaged = self.out / "damaged.img"
        self.damaged.write_bytes(self.clean.read_bytes())
        for name, idx in (("bad", 1), ("badfirst", 0), ("prog", 1)):
            run(["debugfs", "-w", "-R", f"sif /{name} block[{idx}] {self.past}", self.damaged])
            if bmap(self.damaged, name, idx) != self.past:
                raise RuntimeError(f"/{name}'s block {idx} is not {self.past} after sif")
        # the eio rows' sector: block 1 of good (proggood) on the undamaged volume, a 4096-byte block 8 sectors
        self.sectors = {name: bmap(self.clean, name, 1) * 8 for name in ("good", "proggood")}
        if 0 in self.sectors.values():
            raise RuntimeError(f"a file block 1 is a hole: {self.sectors}")
        self.vdb = self.out / "vdb.img"
        with self.vdb.open("wb") as f:
            f.truncate(16 * 1024 * 1024)

    def registers(self, sock):
        """`info registers` through QMP: `vCPU at RIP <hex>, IF <0|1>` (EIP in a 32-bit or real-mode dump), or
        `registers unread: ...` with QMP's raw reply."""
        reply = None
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(5)
                s.connect(str(sock))
                with s.makefile("rw") as f:  # closed with the socket, so QEMU takes the next client at once
                    qmp_greeting(f, s)
                    for cmd in ({"execute": "qmp_capabilities"},
                                {"execute": "human-monitor-command", "arguments": {"command-line": "info registers"}}):
                        f.write(json.dumps(cmd) + "\n")
                        f.flush()
                        while True:
                            reply = json.loads(f.readline())
                            if "return" in reply or "error" in reply:
                                break
        except (OSError, ValueError, RuntimeError) as e:
            return f"registers unread: {e}; reply {json.dumps(reply)[:400]}"
        ret = reply.get("return") if isinstance(reply, dict) else None
        got = parse_registers(ret if isinstance(ret, str) else "")
        if got is None:
            return f"registers unread: reply {json.dumps(reply)[:400]}"
        name, ip, flag = got
        return f"vCPU at {name} {ip}, IF {flag}"

    def boot(self, name, work):
        work.mkdir()
        _extra, eio, _probe = ROWS[name]
        disk = work / "vda.img"
        disk.write_bytes((self.clean if eio else self.damaged).read_bytes())
        vdb = work / "vdb.img"
        with vdb.open("wb") as f:
            f.truncate(16 * 1024 * 1024)
        (work / "fstab").write_text("/dev/vda /mnt ext2 defaults 0 0\n")
        (work / "pax-run").write_text("\n".join(run_list(name)) + "\n")
        archive = work / "initramfs.cpio"
        run([ROOT / "tools/mkinitramfs", archive, "/mnt/:755", "/tmp/:1777", f"/bin/spin={self.probe}:755",
             f"/etc/fstab={work / 'fstab'}:644", f"/etc/pax-run={work / 'pax-run'}:644"])
        iso = work / "boot.iso"
        run([ROOT / "tools/mkimage", "--conf", ROOT / "boot/limine-initramfs.conf", "--add", archive, "initramfs.cpio",
             self.a.kernel, iso])
        serial, qmp = work / "serial.txt", work / "qmp.sock"
        cmd = [str(ROOT / "tools/qemu-run"), "--accel", "auto", "--firmware", self.a.firmware, "--serial", str(serial),
               "--timeout", str(int(CAP) + 30), "--drive", str(disk), "--drive", str(vdb), str(iso), "--",
               "-m", "512M", "-qmp", f"unix:{qmp},server=on,wait=off",
               "-trace", "virtio_blk_handle_write", "-trace", "virtio_blk_handle_read",
               "-trace", "virtio_blk_req_complete", "-D", str(work / "requests.log")]
        sector = None
        if eio:
            sector = self.sectors[eio]
            cfg = work / "blkdebug.cfg"
            cfg.write_text(f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "{sector}"\n'
                           'once = "off"\nimmediately = "off"\n')
            cmd += ["-set", f"drive.d0.file=blkdebug:{cfg}:{disk}"]
        regs = None
        with (work / "runner.txt").open("w") as output:
            p = subprocess.Popen(cmd, stdout=output, stderr=subprocess.STDOUT)
            start = time.monotonic()
            seen, quiet_from, text = 0, time.monotonic(), ""
            try:
                while p.poll() is None and time.monotonic() - start < CAP:
                    raw = serial.read_bytes() if serial.exists() else b""
                    if len(raw) != seen:
                        seen, quiet_from = len(raw), time.monotonic()
                    text = norm(raw.decode(errors="replace"))
                    if re.search(r"^SPIN DONE\s*$", text, re.M) and re.search(r"^(halt|PANIC.*)\s*$", text, re.M):
                        break
                    if re.search(r"^PANIC", text, re.M):
                        break
                    if re.search(r"^SPIN ", text, re.M) and time.monotonic() - quiet_from > SILENCE:
                        regs = self.registers(qmp)
                        break
                    time.sleep(0.1)
                text = norm(serial.read_bytes().decode(errors="replace")) if serial.exists() else ""
            finally:
                if p.poll() is None:
                    try:
                        QUIT(str(qmp), str(work / "qmp.log"))  # QEMU acknowledges quit and exits
                    except Exception:
                        p.terminate()  # tools/qemu-run (this boot's own) stops its QEMU on TERM
                try:
                    p.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=30)
        trace = failed_requests(work / "requests.log") if (work / "requests.log").exists() else []
        disk.unlink()
        vdb.unlink()
        return text, trace, sector, regs

    def row(self, name, ok, why):
        print(("PASS " if ok else "FAIL ") + name + " " + why, flush=True)
        if not ok:
            self.failed += 1

    def main(self):
        names = self.a.rows.split(",") if self.a.rows else list(ROWS)
        unknown = [n for n in names if n not in ROWS]
        if unknown:
            print("spin: unknown rows " + ",".join(unknown), file=sys.stderr)
            return 2
        for n in names:
            try:
                text, trace, sector, regs = self.boot(n, self.out / n)
                why = judge(n, text, trace, sector, regs, self.byte)
                (self.out / n / "verdict.txt").write_text("\n".join(why) + "\n")
                self.row(n, not why, "as predicted" if not why else " | ".join(why))
            except Exception as exc:  # one row's tool failure is that row's FAIL, never a skip
                self.row(n, False, "infrastructure: " + str(exc).splitlines()[0][:300])
        print(f"spin: {len(names)} rows, {self.failed} failed", flush=True)
        return 1 if self.failed else 0


def selftest():
    bad = []
    good = ("SPIN null start\nSPIN src-open rc=3 errno=0\nSPIN null call first\nSPIN first rc=4096 errno=0\n"
            "SPIN pos-first rc=4096 errno=0\nSPIN null call second\nSPIN second rc=-1 errno=5\n"
            "SPIN pos-second rc=4096 errno=0\n\x1b[0mSPIN DONE\r\nhalt\n")
    if judge("SPIN-null", norm(good)):
        bad.append("a right null row judged wrong: " + "; ".join(judge("SPIN-null", norm(good))))
    hang = "SPIN null start\nSPIN null call first\n"
    if not any(w.startswith("hung") for w in judge("SPIN-null", hang, regs="vCPU at RIP ffffffff80001000, IF 0")):
        bad.append("a planted hang not judged hung")
    if not judge("SPIN-null", good.replace("second rc=-1 errno=5", "second rc=0 errno=0")):
        bad.append("a planted wrong count passed")
    if not judge("SPIN-null", good.replace("halt\n", "")):
        bad.append("a missing halt passed")
    if not judge("SPIN-null", good + "PANIC something\n"):
        bad.append("a PANIC passed")
    elf = ("SPIN elf-before start\nuser: exec /mnt/prog: refused: the file could not be read\n"
           "user: exec /mnt/prog: file byte 4096 could not be read\nSPIN elf-after start\nSPIN DONE\nhalt\n")
    if judge("SPIN-elf", elf):
        bad.append("a right elf row judged wrong: " + "; ".join(judge("SPIN-elf", elf)))
    if not judge("SPIN-elf", elf + "SPIN hello\n"):
        bad.append("the damaged program running passed")
    if not judge("SPIN-elf", elf.replace("byte 4096", "byte 0")):
        bad.append("a wrong refusal offset passed")
    if not judge("SPIN-elf", elf, byte=4352):
        bad.append("an offset other than readelf's passed")
    if not judge("SPIN-elf", elf.replace("refused: the file could not be read", "refused: out of frames")):
        bad.append("another refusal passed")
    hdr = ("  LOAD           0x000000 0x0000000000400000 0x0000000000400000 0x000528 0x000528 R   0x1000\n"
           "  LOAD           0x001000 0x0000000000401000 0x0000000000401000 0x07a2bd 0x07a2bd R E 0x1000\n")
    if first_load_byte(hdr) != 4096:
        bad.append("readelf's block-1 byte: " + str(first_load_byte(hdr)))
    if first_load_byte(hdr.replace("0x001000 0x0000000000401000", "0x001100 0x0000000000401100")) != 4352:
        bad.append("readelf's block-1 byte, a segment starting inside the block")
    if first_load_byte(hdr.splitlines()[0]) is not None:
        bad.append("a header with no PT_LOAD over block 1 gave a byte")
    if not judge("SPIN-eio-pipe", good.replace("null", "eio-pipe"), [], 100):
        bad.append("an eio row with no failed request passed")
    if not judge("SPIN-eio-pipe", "", [("read", 96, 8)], 100)[0].startswith("the probe never started"):
        bad.append("an empty serial not judged a probe that never started")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "requests.log"
        p.write_text("virtio_blk_handle_read vdev 0xa req 0x1 sector 96 nsectors 8\n"
                     "virtio_blk_req_complete vdev 0xa req 0x1 status 1\n"
                     "virtio_blk_handle_read vdev 0xb req 0x2 sector 0 nsectors 8\n"
                     "virtio_blk_req_complete vdev 0xb req 0x2 status 0\n"
                     "virtio_blk_req_complete vdev 0xa req 0x3 status 1\n")
        if failed_requests(p) != [("read", 96, 8), ("flush", 0, 0)]:
            bad.append("the trace's failures: " + str(failed_requests(p)))
        eio = norm(good).replace("SPIN null", "SPIN eio-pipe").replace("SPIN pos-second", "SPIN drained rc=4096 errno=0\n"
                                                                    "SPIN drained-a=1\nSPIN pos-second")
        if judge("SPIN-eio-pipe", eio, [("read", 96, 8)], 100):
            bad.append("a right eio row judged wrong: " + "; ".join(judge("SPIN-eio-pipe", eio, [("read", 96, 8)], 100)))
        if not judge("SPIN-eio-pipe", eio, failed_requests(p), 100):
            bad.append("a failed FLUSH passed an eio row")
        if not judge("SPIN-eio-pipe", eio, [("read", 200, 8)], 100):
            bad.append("a failed read of another block passed an eio row")
    # QEMU's dumps: real mode at reset (QEMU 11.1's own reply, with its CR LF), and long mode
    reset = ("\r\nCPU#0\r\nEAX=00000000 EBX=00000000 ECX=00000000 EDX=00060fb1\r\nESI=00000000 EDI=00000000 "
             "EBP=00000000 ESP=00000000\r\nEIP=0000fff0 EFL=00000002 [-------] CPL=0 II=0 A20=1 SMM=0 HLT=0\r\n")
    if parse_registers(reset) != ("EIP", "0000fff0", 0):
        bad.append("a real-mode dump: " + str(parse_registers(reset)))
    long_mode = ("\nCPU#0\nRAX=0000000000000000 RBX=0000000000000001\nRIP=ffffffff80123456 RFL=00000246 [---Z-P-] "
                 "CPL=0 II=0 A20=1 SMM=0 HLT=0\n")
    if parse_registers(long_mode) != ("RIP", "ffffffff80123456", 1):
        bad.append("a long-mode dump: " + str(parse_registers(long_mode)))
    if parse_registers("\nCPU#0\n") is not None or parse_registers("No CPU available\n") is not None:
        bad.append("a dump with no registers parsed")
    if set(run_list("SPIN-elf")) != {"/bin/spin elf-before", "/mnt/prog", "/bin/spin elf-after"}:
        bad.append("the elf row's run list")
    if run_list("SPIN-pty") != ["/bin/spin pty"]:
        bad.append("a probe row's run list")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad = selftest()
        for b in bad:
            print("spin selftest: FAIL " + b)
        print(f"spin selftest: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", type=Path, required=True)
    p.add_argument("--firmware", choices=("bios", "uefi"), default="bios")
    p.add_argument("--rows")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv[1:])
    if not args.kernel.is_file():
        print(f"spin: no kernel at {args.kernel}", file=sys.stderr)
        return 2
    try:
        return Runner(args).main()
    except Exception as exc:
        print("FAIL SPIN-infrastructure " + str(exc), flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
