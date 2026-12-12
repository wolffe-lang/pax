#!/usr/bin/env python3
"""XW-cut-split: a power cut inside an extent split, by write-cut.py's machinery.

    xw-cut.py REPO WORK LEG E2FS CUT.iso RESUME.iso

XC (xw.py's fresh volume of the extent profile with a journal) is booted under
gdb with xw.py's `cut` plan: four sparse runs fill /split's in-inode root
(fsync'd, so committed), then one byte past them asks for a fifth extent, and
the root splits into a new block. A hardware breakpoint on kernel/journal's
x_modify stops the guest at the first block it joins to the transaction that
was free when XC was made (data is ordered, never joined, so that block is the
split's new node), and gdb's `monitor quit` ends QEMU there: never on serial
output or a timer. The next boot (`resume`) mounts XC read-only, which
recovers its journal through the ext4 mount's path (#645), and reads /split;
then pinned e2fsck -fn reads the image. The row wants /split exactly as the
four committed runs left it, every answer 0, e2fsck -fn clean.

Prints `PASS|FAIL XW-cut-split LEG: ...` (and NOTE lines). Exit 0 when it held.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time

repo, work, leg, e2fs, cut_iso, resume_iso = sys.argv[1:7]
repo, work, e2fs = Path(repo), Path(work), Path(e2fs)
D = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("xw", D / "xw.py")
xw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xw)
xr = xw.xr

out = work / leg / "cut-split"
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
image = out / "XC.img"
shutil.copyfile(work / "fix" / "XC.img", image)
free = json.loads((work / "fix" / "manifest.json").read_text())["XC.free"]
why = []


def verdict(ok, detail):
    print(f"{'PASS' if ok else 'FAIL'} XW-cut-split {leg}: {detail}", flush=True)
    sys.exit(0 if ok else 1)


def serial_lines(path):
    return [l.rstrip("\r\n") for l in open(path, errors="replace")] if path.exists() else []


nm = subprocess.run(["nm", str(work / "kernel.elf")], stdout=subprocess.PIPE, text=True).stdout
sym = re.findall(r"^([0-9a-f]+) T _Wjournal\.x_modify\$\S+$", nm, re.M)
if len(sym) != 1:
    verdict(False, f"kernel/journal's x_modify is not one symbol in kernel.elf ({len(sym)} found): no breakpoint")

with socket.socket() as s:  # an ephemeral loopback port, not a shared one
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
serial, pidfile, trigger = out / "cut.serial", out / "qemu.pid", out / "trigger.json"
args = [repo / "tools/qemu-run", "--firmware", leg, "--serial", serial, "--timeout", "300", cut_iso, "--",
        "-m", "1G", "-drive", f"file={image},if=none,id=d0,format=raw", "-device", "virtio-blk-pci,drive=d0",
        "-gdb", f"tcp:127.0.0.1:{port}", "-S", "-pidfile", pidfile]
(out / "command.json").write_text(json.dumps([str(a) for a in args], indent=1))
script = out / "cut.gdb"
script.write_text(f'''set confirm off
set pagination off
set architecture i386:x86-64
file {work / "kernel.elf"}
target remote 127.0.0.1:{port}
python
import gdb, json
from pathlib import Path
FREE = {json.dumps(free)}
def reg(n): return int(gdb.parse_and_eval('$' + n)) & ((1 << 64) - 1)
class Join(gdb.Breakpoint):
    def stop(self):
        b = reg('rdx')  # x_modify(v, tok, b): the block joined to the running transaction
        if not any(lo <= b <= hi for lo, hi in FREE):
            return False
        try:
            bt = gdb.execute('bt 6', to_string=True)
        except gdb.error as e:
            bt = str(e)
        Path({str(trigger)!r}).write_text(json.dumps({{'block': b, 'volume': reg('rdi'), 'pc': reg('rip'), 'bt': bt}}))
        return True
Join('*0x{sym[0]}', type=gdb.BP_HARDWARE_BREAKPOINT)
end
continue
monitor quit
''')
qlog, glog = (out / "runner.log").open("wb"), (out / "gdb.log").open("wb")
q = subprocess.Popen([str(a) for a in args], stdout=qlog, stderr=subprocess.STDOUT)
g = None
reached = False
try:
    deadline = time.monotonic() + 280
    while not pidfile.exists():
        if q.poll() is not None or time.monotonic() > deadline:
            verdict(False, "QEMU did not start under gdb (runner.log)")
        time.sleep(0.1)
    g = subprocess.Popen(["gdb", "-q", "-nx", "-batch", "-x", str(script)], stdout=glog, stderr=subprocess.STDOUT)
    note = time.monotonic()
    while True:
        if trigger.exists():
            reached = True
            q.wait(timeout=60)  # gdb's `monitor quit` ends it
            break
        text = serial_lines(serial)
        if "XRO-END" in text or any(l.startswith("PANIC") for l in text) or q.poll() is not None:
            break
        if time.monotonic() > deadline:
            why.append("no split and no probe end within 280 s")
            break
        if time.monotonic() >= note:
            print(f"xw-cut {leg}: waiting for the split's x_modify", flush=True)
            note = time.monotonic() + 20
        time.sleep(0.1)
finally:
    if q.poll() is None:
        q.terminate()  # our own runner, which ends its one QEMU on TERM
        q.wait(timeout=30)
    if g is not None and g.poll() is None:
        g.terminate()
        g.wait(timeout=30)
    qlog.close()
    glog.close()

obs, _m = xr.observations(serial_lines(serial))
asked = "; ".join(f"{k} rc={o[0]['rc']} errno={o[0]['errno']}" for k, o in obs.items() if k.startswith(("mount ", "w")))
if not reached:
    verdict(False, f"never reached: {asked or 'no probe answers'}" + (f" ({why[0]})" if why else ""))
hit = json.loads(trigger.read_text())
print(f"NOTE XW-cut-split-trigger {leg}: block {hit['block']}, the cut boot's answers {asked}; "
      f"stack {' | '.join(l.strip() for l in hit['bt'].splitlines()[:4])}", flush=True)

resume = out / "resume.serial"
p = subprocess.run([str(a) for a in [repo / "tools/qemu-halt", "--firmware", leg, "--serial", resume, "--timeout", "300",
                    "--elf", work / "kernel.elf", "--marker", "halt|PANIC .*", "--qemu", "-m", "--qemu", "1G",
                    "--qemu", "-drive", "--qemu", f"file={image},if=none,id=d0,format=raw",
                    "--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d0", resume_iso]],
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
(out / "resume.verdict").write_text(p.stdout)
text = serial_lines(resume)
obs, _m = xr.observations(text)
want = xw.cut_bytes()
m, st, f = (xw.first(obs, k) for k in ("mount /dev/vda /mnt ext4 ro", "stat /mnt/split", "file /mnt/split"))
rec = [l for l in text if l.startswith("ext2: vda: recovering the journal")]
if p.returncode != 0 or "XRO-END" not in text:
    why.append(f"the resume boot did not end (qemu-halt exit {p.returncode})")
if m["rc"] != 0:
    why.append(f"the resume mount rc={m['rc']} errno={m['errno']}")
if st["rc"] != 0 or st.get("size") != str(len(want)):
    why.append(f"/split stat rc={st['rc']} size={st.get('size')} (want {len(want)}: the four committed runs)")
if not xw.bytes_ok(f, want):
    why.append(f"/split read rc={f['rc']} bytes={f.get('bytes')}, not the four committed runs")
t = xw.Tools(e2fs, out)
rc, fo = t.run("e2fsck", "-fn", image)
(out / "resume.fsck").write_text(fo)
if rc != 0:
    why.append(f"e2fsck -fn exit {rc}: {' | '.join(l for l in fo.splitlines() if l and not l.startswith(('e2fsck ', 'Pass ')))[:200]}")
verdict(not why, (f"cut at block {hit['block']} inside the split, the next boot recovered "
                  f"({rec[0][len('ext2: vda: '):][:80] if rec else 'no recovery line'}), /split the four committed runs, "
                  f"e2fsck -fn clean") if not why else "; ".join(why))
