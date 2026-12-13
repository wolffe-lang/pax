#!/usr/bin/env python3
"""XW-cut-split and XW-cut-unlink: a power cut inside an extent split, or inside
an unlink's freeing, by write-cut.py's machinery.

    xw-cut.py REPO WORK LEG E2FS CUT.iso RESUME.iso [split|unlink]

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

`unlink` (XW-cut-unlink): XU (/wide, 100 extents of one block, each in its own
group) is booted with `ucut`, which unlinks /wide. The extent writer's cut
frees in 48 groups a step and a transaction holds 64, so the second step's
admission commits the running transaction between operations: the entry's
removal, the inode's links of 0 and the first step's frees. Hardware
breakpoints: ext2's ifree arms, kernel/journal's commit while armed marks, and
x_modify after a mark is the second step's first join: gdb's `monitor quit`
there. `uresume` mounts XU read-only (recovers) and stats /wide. The row
wants the name gone (ENOENT, no entry naming the inode), the inode's bit set
with links 0, its tree the first k of the 100 extents (0 < k < 100, predicted
52) with those k blocks in use and the rest free: blocks leaked under a kept
inode, never a dangling reference or a block with two owners. Pinned e2fsck
-fn finds the zero dtime and the leaked bits and nothing else; -fy exits 1,
then -fn 0 with the inode and every block free.

Prints `PASS|FAIL XW-cut-split|XW-cut-unlink LEG: ...` (and NOTE lines). Exit 0
when it held.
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
which = sys.argv[7] if len(sys.argv) > 7 else "split"
ROW, IMG = {"split": ("XW-cut-split", "XC.img"), "unlink": ("XW-cut-unlink", "XU.img")}[which]
repo, work, e2fs = Path(repo), Path(work), Path(e2fs)
D = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("xw", D / "xw.py")
xw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xw)
xr = xw.xr


def sparse_copy(src, dst):
    """A copy that keeps the image's holes (XU is 12.5 GiB, almost all of it never written)."""
    subprocess.run(["cp", "--sparse=always", str(src), str(dst)], check=True)
    if which == "unlink":
        st = dst.stat()
        print(f"NOTE XW-XU-copy {leg} {dst.name} logical={st.st_size} allocated={st.st_blocks * 512}", flush=True)


out = work / leg / f"cut-{which}"
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
image = out / IMG
sparse_copy(work / "fix" / IMG, image)
man = json.loads((work / "fix" / "manifest.json").read_text())
why = []


def verdict(ok, detail):
    print(f"{'PASS' if ok else 'FAIL'} {ROW} {leg}: {detail}", flush=True)
    sys.exit(0 if ok else 1)


def serial_lines(path):
    return [l.rstrip("\r\n") for l in open(path, errors="replace")] if path.exists() else []


nm = subprocess.run(["nm", str(work / "kernel.elf")], stdout=subprocess.PIPE, text=True).stdout


def symbol(mod, fn):
    sym = re.findall(rf"^([0-9a-f]+) T _W{mod}\.{fn}\$\S+$", nm, re.M)
    if len(sym) != 1:
        verdict(False, f"kernel/{mod}'s {fn} is not one symbol in kernel.elf ({len(sym)} found): no breakpoint")
    return sym[0]


xmod = symbol("journal", "x_modify")

with socket.socket() as s:  # an ephemeral loopback port, not a shared one
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
serial, pidfile, trigger = out / "cut.serial.txt", out / "qemu.pid", out / "trigger.json"
args = [repo / "tools/qemu-run", "--firmware", leg, "--serial", serial, "--timeout", "300", cut_iso, "--",
        "-m", "1G", "-drive", f"file={image},if=none,id=d0,format=raw", "-device", "virtio-blk-pci,drive=d0",
        "-gdb", f"tcp:127.0.0.1:{port}", "-S", "-pidfile", pidfile]
(out / "command.json").write_text(json.dumps([str(a) for a in args], indent=1))
COMMON = f'''import gdb, json
from pathlib import Path
def reg(n): return int(gdb.parse_and_eval('$' + n)) & ((1 << 64) - 1)
def hit(**k):
    try:
        bt = gdb.execute('bt 6', to_string=True)
    except gdb.error as e:
        bt = str(e)
    Path({str(trigger)!r}).write_text(json.dumps(dict(k, volume=reg('rdi'), pc=reg('rip'), bt=bt)))
'''
# split: x_modify(v, tok, b) stops at the first block joined that was free when XC was made (the split's node)
split_py = COMMON + f'''FREE = {json.dumps(man.get("XC.free"))}
class Join(gdb.Breakpoint):
    def stop(self):
        b = reg('rdx')
        if not any(lo <= b <= hi for lo, hi in FREE):
            return False
        hit(block=b)
        return True
Join('*0x{xmod}', type=gdb.BP_HARDWARE_BREAKPOINT)'''
# unlink: ifree(v, ino, t) arms; a commit while armed marks; the first x_modify after a mark stops
unlink_py = (COMMON + f'''S = {{'ino': None, 'commits': 0, 'joins': 0}}
class Arm(gdb.Breakpoint):
    def stop(self):
        if S['ino'] is None:
            S['ino'] = reg('rsi')
        return False
class Mark(gdb.Breakpoint):
    def stop(self):
        if S['ino'] is not None:
            S['commits'] += 1
        return False
class Join(gdb.Breakpoint):
    def stop(self):
        if S['ino'] is not None and not S['commits']:
            S['joins'] += 1
        if not S['commits']:
            return False
        hit(block=reg('rdx'), ino=S['ino'], commits=S['commits'], joins_before=S['joins'])
        return True
Arm('*0x{symbol("ext2", "ifree")}', type=gdb.BP_HARDWARE_BREAKPOINT)
Mark('*0x{symbol("journal", "commit")}', type=gdb.BP_HARDWARE_BREAKPOINT)
Join('*0x{xmod}', type=gdb.BP_HARDWARE_BREAKPOINT)''' if which == "unlink" else "")
script = out / "cut.gdb"
script.write_text(f'''set confirm off
set pagination off
set architecture i386:x86-64
file {work / "kernel.elf"}
target remote 127.0.0.1:{port}
python
{split_py if which == "split" else unlink_py}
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
            why.append(f"no {which} cut and no probe end within 280 s")
            break
        if time.monotonic() >= note:
            print(f"xw-cut {leg}: waiting for the {which}'s x_modify", flush=True)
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
asked = "; ".join(f"{k} rc={o[0]['rc']} errno={o[0]['errno']}" for k, o in obs.items() if k.startswith(("mount ", "w", "unlink ")))
if not reached:
    said = xw.refusals(serial_lines(serial))
    verdict(False, f"never reached: {asked or 'no probe answers'}" + (f" ({why[0]})" if why else "")
            + (f"; the guest said {said[:3]}" if said else ""))
hit = json.loads(trigger.read_text())
print(f"NOTE {ROW}-trigger {leg}: block {hit['block']}"
      + (f", inode {hit['ino']} armed, {hit['commits']} commit(s) after it, {hit['joins_before']} join(s) before the "
         f"first" if which == "unlink" else "") + f", the cut boot's answers {asked}; "
      f"stack {' | '.join(l.strip() for l in hit['bt'].splitlines()[:4])}", flush=True)

resume = out / "resume.serial.txt"
p = subprocess.run([str(a) for a in [repo / "tools/qemu-halt", "--firmware", leg, "--serial", resume, "--timeout", "300",
                    "--elf", work / "kernel.elf", "--marker", "halt|PANIC .*", "--qemu", "-m", "--qemu", "1G",
                    "--qemu", "-drive", "--qemu", f"file={image},if=none,id=d0,format=raw",
                    "--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d0", resume_iso]],
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
(out / "resume.verdict.txt").write_text(p.stdout)
text = serial_lines(resume)
obs, _m = xr.observations(text)
rec = [l for l in text if l.startswith("ext2: vda: recovering the journal")]
if p.returncode != 0 or "XRO-END" not in text:
    why.append(f"the resume boot did not end (qemu-halt exit {p.returncode})")
t = xw.Tools(e2fs, out)


def fsck_lines(fo):
    return ' | '.join(l for l in fo.splitlines() if l and not l.startswith(('e2fsck ', 'Pass ')))


if which == "unlink":
    ino, wb = man["XU.wide"]["ino"], man["XU.wide"]["blocks"]
    m, st = (xw.first(obs, k) for k in ("mount /dev/vda /mnt ext4 ro", "stat /mnt/wide"))
    if hit.get("ino") != ino:
        why.append(f"the armed ifree was inode {hit.get('ino')}, not /wide's {ino}")
    if m["rc"] != 0:
        why.append(f"the resume mount rc={m['rc']} errno={m['errno']}")
    if (st["rc"], st["errno"]) != (-1, 2):
        why.append(f"/wide stat rc={st['rc']} errno={st['errno']} (want ENOENT: the entry's removal committed)")
    _r, named = t.debugfs(image, [f"ncheck {ino}"])
    if re.search(rf"^{ino}\s+/", named, re.M):
        why.append(f"a directory entry still names inode {ino} ({' '.join(named.split())[-80:]})")
    _r, bit = t.debugfs(image, [f"testi <{ino}>"])
    _r, sto = t.debugfs(image, [f"stat <{ino}>"])
    links = re.search(r"Links:\s+(\d+)", sto)
    if "marked in use" not in bit or links is None or links[1] != "0":
        why.append(f"inode {ino}: bit {'set' if 'marked in use' in bit else 'clear'}, links "
                   f"{links[1] if links else None} (want set, 0: kept over the blocks it still maps)")
    tr = xw.leaves(t, image, f"<{ino}>")
    k = len(tr[1]) if tr else -1
    if tr is None or tr[1] != [(i, i, b, b) for i, b in enumerate(wb[:k])] or not 0 < k < len(wb):
        why.append(f"its tree {'unreadable' if tr is None else str(k) + ' extents'} (want the first k of the "
                   f"{len(wb)} as made, 0 < k < {len(wb)}: predicted 52)")
    _r, tb = t.debugfs(image, [f"testb {b}" for b in wb])
    used = {int(x[1]): x[2] == "marked in use" for x in re.finditer(r"Block (\d+) (marked in use|not in use)", tb)}
    wrong = [b for i, b in enumerate(wb) if used.get(b) != (i < k)]
    if wrong:
        why.append(f"{len(wrong)} of /wide's blocks not as its tree says (in use iff still mapped): {wrong[:4]}")
    high_free = [b for b in wb[k:] if b * xw.BS >= 1 << 32 and used.get(b) is False] if k >= 0 else []
    print(f"NOTE {ROW}-high {leg}: {len(high_free)} removed blocks above 4 GiB verified free "
          f"in the recovered bitmaps (last data offset {max(high_free, default=0) * xw.BS})", flush=True)
    rc, fo = t.run("e2fsck", "-fn", image)
    (out / "resume.fsck.txt").write_text(fo)
    bad = re.findall(r"deleted/unused inode|[Mm]ultiply-claimed|claimed by|Duplicate", fo)
    if rc != 4 or not re.search(rf"[Dd]eleted inode {ino} has zero dtime", fo) or bad:
        why.append(f"e2fsck -fn exit {rc} (want 4: the zero dtime and the leaked bits, no dangling entry, no "
                   f"block with two owners): {fsck_lines(fo)[:200]}")
    fixed = out / "XU.fixed.img"
    sparse_copy(image, fixed)
    rcy, fy = t.run("e2fsck", "-fy", fixed)
    rcn, fn = t.run("e2fsck", "-fn", fixed)
    (out / "fixed.fsck.txt").write_text(fy + fn)
    _r, bit2 = t.debugfs(fixed, [f"testi <{ino}>"])
    _r, tb2 = t.debugfs(fixed, [f"testb {b}" for b in wb])
    if rcy != 1 or rcn != 0 or "marked in use" in bit2 or "marked in use" in tb2:
        why.append(f"e2fsck -fy exit {rcy} then -fn exit {rcn}, inode {ino} "
                   f"{'still in use' if 'marked in use' in bit2 else 'free'}, "
                   f"{tb2.count('marked in use')} of its blocks in use (want 1, 0, free, none)")
    fixed.unlink(missing_ok=True)
    verdict(not why, (f"cut at the join after {hit.get('commits')} commit(s) inside /wide's freeing, the next boot "
                      f"recovered ({rec[0][len('ext2: vda: '):][:60] if rec else 'no recovery line'}): the name gone, "
                      f"inode {ino} kept with links 0 over the first {k} extents (their blocks in use, the other "
                      f"{len(wb) - k} free), e2fsck -fn only the zero dtime and the leaked bits, -fy then -fn clean")
            if not why else "; ".join(why))

want = xw.cut_bytes()
m, st, f = (xw.first(obs, k) for k in ("mount /dev/vda /mnt ext4 ro", "stat /mnt/split", "file /mnt/split"))
if m["rc"] != 0:
    why.append(f"the resume mount rc={m['rc']} errno={m['errno']}")
if st["rc"] != 0 or st.get("size") != str(len(want)):
    why.append(f"/split stat rc={st['rc']} size={st.get('size')} (want {len(want)}: the four committed runs)")
if not xw.bytes_ok(f, want):
    why.append(f"/split read rc={f['rc']} bytes={f.get('bytes')}, not the four committed runs")
rc, fo = t.run("e2fsck", "-fn", image)
(out / "resume.fsck.txt").write_text(fo)
if rc != 0:
    why.append(f"e2fsck -fn exit {rc}: {fsck_lines(fo)[:200]}")
verdict(not why, (f"cut at block {hit['block']} inside the split, the next boot recovered "
                  f"({rec[0][len('ext2: vda: '):][:80] if rec else 'no recovery line'}), /split the four committed runs, "
                  f"e2fsck -fn clean") if not why else "; ".join(why))
