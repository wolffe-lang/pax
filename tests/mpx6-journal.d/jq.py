#!/usr/bin/env python3
"""pax#907's JQ rows: a commit is never counted as done before its blocks are on the disk.

  jq.py --kernel ELF --out DIR [--firmware bios|uefi] [--rows ROW,...]
  jq.py --selftest

ELF is tests/mpx6-journal.d/kmain_journal_ring.lu built on a copy of kernel/ with
tests/mpx6-journal.d/jq-words.patch applied (tests/mpx6-journal's build). Each row is one boot of it with
two copies of one clean ext3 volume (pinned mke2fs: 64 MiB, 4 KiB blocks, a 4 MiB journal, two one-block
files `one` and `two`): vda, the row's disk, and vdb, its twin. The kernel's command line names the row
(`jq.<row>`); the kernel says what it did in `JQ` lines and halts with nothing synced, and QEMU is stopped
there: what each disk holds is what a power cut at that moment leaves. Each image is then replayed on a copy
(pinned e2fsck -E journal_only), held to e2fsck -fn, and its file `one` to what the sync promised.

  JQ-ok             control: nothing refused; the measured sync answers 0 after its commit is on the disk.
  JQ-io             control: vda's write of `one`'s block fails (QEMU blkdebug, every time): the sync answers
                    EIO, nothing committed.
  JQ-post           vda's chain ring frame 1 refused when it is taken; its chain padded so the frame's first
                    entry is the measured commit's FLUSH after its commit block.
  JQ-mark           frame 2 refused, its first entry the commit's MARK.
  JQ-checkpoint     frame 31 refused, its first entry the first FLUSH of the checkpoint the measured commit makes.
  JQ-delay          JQ-mark with JQ-io's failing write.
  JQ-drop-post, JQ-drop-mark, JQ-drop-checkpoint, JQ-drop-empty
                    the ring whole; one of vda's appends refused, that one alone: the commit's FLUSH after its
                    commit block, its MARK, its checkpoint's first FLUSH, or an empty commit's FLUSH.

Each row holds the measured sync on vda to one of two ends, and its image to it:
  - refused: the answer -5 (EIO), no commit or empty commit counted, the journal failed, and (a commit with
    blocks) its blocks still held by the journal; the replayed file is the old one or the new one;
  - waited: the answer 0, the commit (or empty commit) counted once, every entry of vda's chain reached when
    the answer was given, no block held, 2 FLUSHes (4 with the checkpoint; 1 for an empty commit) completed by
    the disk, as many FLUSH requests in QEMU's trace for vda as for vdb; the replayed file the new one.
The page rows' disk also holds no frame of a ring it could not have whole (the kernel's `ring-a` is 0).
vdb is held to its own promise in every row. Before the fix (pax#907), JQ-post, JQ-mark, JQ-checkpoint,
JQ-delay and the four drop rows fail: a commit answered 0 and counted with its MARK or FLUSH missing.

Prints `PASS <row>: ...` or `FAIL <row>: ...` at column 0 for every row asked, then
`jq: <n> rows, <k> failed`. Exit 0 when every row passed, 1 otherwise, 2 on a usage or tool error.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
ROWS = ("ok", "io", "post", "mark", "checkpoint", "delay", "drop-post", "drop-mark", "drop-checkpoint", "drop-empty")
PAGE_ROWS = ("post", "mark", "checkpoint", "delay")
CKPT_ROWS = ("checkpoint", "drop-checkpoint")
FAULT_ROWS = ("io", "delay")  # vda's write of `one`'s block fails
UUID = "5ca1ab1e-0907-4907-8907-000000000907"
BS = 4096
EIO = -5


def pattern(s, n=BS):
    """Step `s`'s bytes (the kernel's `pattern`)."""
    return bytes((i * 31 + s * 17 + 5) & 255 for i in range(n))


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


def facts(text):
    """The kernel's `JQ <name> key=value ...` lines: {name: [{key: int}, ...]} in order."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^JQ ([a-z][a-z-]*)((?: [a-z][a-z0-9-]*=-?\d+)*)\s*$", line)
        if not m:
            continue
        out.setdefault(m[1], []).append({k: int(v) for k, v in re.findall(r"([a-z][a-z0-9-]*)=(-?\d+)", m[2])})
    return out


def row_line(text):
    m = re.search(r"^JQ row ([a-z-]+)((?: [a-z][a-z0-9-]*=-?\d+)*)\s*$", text, re.M)
    if not m:
        return None, {}
    return m[1], {k: int(v) for k, v in re.findall(r"([a-z][a-z0-9-]*)=(-?\d+)", m[2])}


def trace_flushes(path):
    """FLUSH requests by device in QEMU's virtio-blk trace (a completion with no read or write handled for its
    request is a FLUSH; tools/jorder's rule): (vda's, vdb's), the first device the trace names being vda (PAX
    reads each disk's partition table in order at start)."""
    order, pend, flushes = [], {}, {}
    rw = re.compile(r"virtio_blk_handle_(write|read) vdev (0x[0-9a-f]+|\(nil\)) req (0x[0-9a-f]+) ")
    done = re.compile(r"virtio_blk_req_complete vdev (0x[0-9a-f]+|\(nil\)) req (0x[0-9a-f]+) status (\d+)")
    if not Path(path).exists():
        return None
    for line in open(path, errors="replace"):
        m = rw.search(line)
        if m:
            if m[2] not in order:
                order.append(m[2])
            pend[(m[2], m[3])] = 1
            continue
        m = done.search(line)
        if m:
            if m[1] not in order:
                order.append(m[1])
            if pend.pop((m[1], m[2]), None) is None:
                flushes[m[1]] = flushes.get(m[1], 0) + 1
    if len(order) != 2:
        return None
    return flushes.get(order[0], 0), flushes.get(order[1], 0)


def expected(row, step, old_size, old_step):
    """(old content, new content, mixed content) of `one` around the measured step: the new one is what a sync
    answering 0 promises; mixed is the new data block under the old size (ordered data written in place, the
    commit not)."""
    old = pattern(old_step)[:old_size]
    if row == "drop-empty":
        return old, pattern(step), None
    new_size = old_size - 1
    block = pattern(step)[:new_size] + bytes(BS - new_size)
    return old, block[:new_size], block[:old_size]


def judge(row, text, halted, images, trace):
    """The row's verdict: (ok, detail). `images` maps 'a' and 'b' to (fsck ok, size, bytes) or a reason."""
    why = []
    f = facts(text)
    name, rl = row_line(text)
    if "JQ DONE" not in text:
        why.append("no JQ DONE")
    if re.search(r"PANIC .*", text):
        why.append("PANIC: " + re.search(r"PANIC .*", text)[0])
    if not halted:
        why.append("not halted")
    if name != row:
        why.append(f"the kernel ran row {name}, not {row}")
    if "no-checkpoint" in f:
        why.append("vdb never checkpointed")
    tw = (f.get("twin") or [None])[-1]
    pad = (f.get("pad") or [None])[-1]
    m = (f.get("measured") or [None])[-1]
    if tw is None or pad is None or m is None:
        why.append("missing JQ twin, pad or measured line")
        return False, "; ".join(why)
    if tw["target"] >= tw["run"]:
        why.append(f"no target entry in vdb's run of {tw['run']}")
    if not pad["aligned"]:
        why.append(f"vda's chain could not be aligned (tail {pad['tail']}, target {tw['target']})")
    if why:
        return False, "setup: " + "; ".join(why)
    ckpt = row in CKPT_ROWS
    empty = row == "drop-empty"
    detail = (f"sync={m['sync']} commits={m['commits']} empty={m['empty']} checkpoints={m['checkpoints']} "
              f"flushes={m['flushes']} reached={m['reached']} held={m['held']} failed={m['failed']} "
              f"refused={m['refused']} ring-a={rl.get('ring-a')}/{m['ring-a']} step={m['step']} "
              f"twin-run={tw['run']} target={tw['target']} pad={pad['pad']}")
    if m["sync"] == 0:
        end = "waited"
        if empty:
            if m["empty"] != 1 or m["commits"] != 0 or m["flushes"] < 1:
                why.append("an empty commit answered 0 without its one FLUSH counted")
        else:
            if m["commits"] != 1:
                why.append(f"answered 0 with {m['commits']} commits counted")
            if m["flushes"] < (4 if ckpt else 2):
                why.append(f"answered 0 after {m['flushes']} FLUSHes completed, not {4 if ckpt else 2}")
            if ckpt and m["checkpoints"] != 1:
                why.append("the checkpoint not counted")
        if not m["reached"]:
            why.append("answered 0 with vda's chain not reached: counted before its blocks were on the disk")
        if m["held"]:
            why.append(f"answered 0 with {m['held']} blocks still held")
        if m["failed"]:
            why.append("answered 0 on a failed journal")
        if trace is None:
            why.append("no FLUSH count from QEMU's trace for both disks")
        elif trace[0] != trace[1]:
            why.append(f"QEMU's trace: {trace[0]} FLUSH requests to vda, {trace[1]} to vdb")
    elif m["sync"] == EIO:
        end = "refused"
        if m["commits"] or m["empty"]:
            why.append(f"answered EIO with {m['commits']} commits and {m['empty']} empty commits counted")
        if not m["failed"]:
            why.append("answered EIO with the journal not failed")
        if not empty and not m["held"]:
            why.append("answered EIO with the commit's blocks let go")
    else:
        end = "neither"
        why.append(f"the sync answered {m['sync']}")
    if row in FAULT_ROWS and m["sync"] == 0:
        why.append("answered 0 over a failing write")
    if row in PAGE_ROWS and m["ring-a"] != 0:
        why.append(f"vda holds {m['ring-a']} frames of a ring it could not have whole")
    if row in PAGE_ROWS and rl.get("refused", 0) + m["refused"] < 1:
        why.append("no ring frame was refused")
    late = (f.get("late") or [None])[-1]
    if row == "delay":
        if late is None:
            why.append("no JQ late line")
        else:
            detail += f" late-failed={late['failed']} late-commits={late['commits']}"
            if m["sync"] == 0 and late["failed"]:
                why.append("the sync answered 0 and its write failed after it")
    if trace is not None:
        detail += f" trace-flushes={trace[0]}/{trace[1]}"
    # The images.
    old_step = m["step"] - 1 if ckpt else 0
    old_size = BS - (m["step"] - 1) if ckpt else BS
    old, new, mixed = expected(row, m["step"], old_size, old_step)
    a = images.get("a")
    if isinstance(a, str):
        why.append("vda's image: " + a)
    else:
        ok, size, data = a
        if not ok:
            why.append("vda's replayed image not e2fsck -fn clean")
        if end == "waited" and data != new:
            why.append(f"vda's `one` ({size} bytes) is not what the sync promised ({len(new)} bytes of step {m['step']})")
        if end == "refused" and data not in (old, new, mixed):
            why.append(f"vda's `one` ({size} bytes) is neither the old file nor the new one")
        detail += f" one-a={'new' if data == new else 'old' if data == old else 'mixed' if data == mixed else 'other'}"
    b = images.get("b")
    _ob, newb, _mb = expected(row, m["step"], old_size, old_step)
    if isinstance(b, str):
        why.append("vdb's image: " + b)
    else:
        ok, size, data = b
        if not ok:
            why.append("vdb's replayed image not e2fsck -fn clean")
        if data != newb:
            why.append("vdb's `one` is not what its sync promised")
    return not why, f"{end}: {detail}" + ("" if not why else "; " + "; ".join(why))


class Rows:
    def __init__(self, a):
        self.a = a
        self.out = a.out
        self.results = []

    def fixture(self):
        d = self.out / "fixture"
        d.mkdir(parents=True)
        (d / "one").write_bytes(pattern(0))
        (d / "two").write_bytes(pattern(0))
        img = self.out / "base.img"
        with img.open("wb") as f:
            f.truncate(64 * 1024 * 1024)
        run(["mke2fs", "-q", "-F", "-t", "ext3", "-b", str(BS), "-I", "256", "-J", "size=4", "-U", UUID,
             "-E", "nodiscard", "-d", d, img])
        check = process(["e2fsck", "-fn", img], capture_output=True, text=True)
        (self.out / "base.fsck.txt").write_text(check.stdout + check.stderr)
        if check.returncode:
            raise RuntimeError("the fixture is not e2fsck -fn clean")
        bmap = run(["debugfs", "-R", "bmap /one 0", img]).split()
        nums = [x for x in bmap if x.isdigit()]
        if not nums:
            raise RuntimeError("no block for /one: " + " ".join(bmap))
        self.one_block = int(nums[-1])
        (self.out / "base.facts.txt").write_text(f"one_block={self.one_block}\n" + run(["dumpe2fs", "-h", img]))
        self.base = img

    def image(self, path, work, tag):
        """(fsck ok, size, bytes) of `one` after the journal is replayed on a copy, or a reason."""
        copy = work / f"{tag}.replayed.img"
        shutil.copyfile(path, copy)
        rep = process(["e2fsck", "-fy", "-E", "journal_only", copy], capture_output=True, text=True)
        (work / f"{tag}.replay.txt").write_text(f"exit {rep.returncode}\n" + rep.stdout + rep.stderr)
        if rep.returncode > 1:
            return f"the journal replay exited {rep.returncode}"
        check = process(["e2fsck", "-fn", copy], capture_output=True, text=True)
        (work / f"{tag}.fsck.txt").write_text(f"exit {check.returncode}\n" + check.stdout + check.stderr)
        dump = work / f"{tag}.one"
        if dump.exists():
            dump.unlink()
        run(["debugfs", "-R", f"dump /one {dump}", copy])
        if not dump.exists():
            return "debugfs dumped no /one"
        data = dump.read_bytes()
        copy.unlink()
        return check.returncode == 0, len(data), data

    def boot(self, row):
        work = self.out / row
        work.mkdir(parents=True)
        va, vb = work / "vda.img", work / "vdb.img"
        shutil.copyfile(self.base, va)
        shutil.copyfile(self.base, vb)
        conf = work / "limine.conf"
        conf.write_text("timeout: 0\nquiet: yes\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n"
                        f"    cmdline: jq.{row}\n")
        iso = work / "boot.iso"
        run([ROOT / "tools/mkimage", "--conf", conf, self.a.kernel, iso])
        serial, trace = work / "serial.txt", work / "requests.log"
        da = f"file={va},if=none,id=d0,format=raw"
        if row in FAULT_ROWS:
            cfg = work / "blkdebug.cfg"
            cfg.write_text('[inject-error]\nevent = "write_aio"\niotype = "write"\n'
                           f'sector = "{self.one_block * (BS // 512)}"\nerrno = "5"\nonce = "off"\nimmediately = "off"\n')
            da = f"file=blkdebug:{cfg}:{va},if=none,id=d0,format=raw"
        argv = [ROOT / "tools/qemu-halt", "--firmware", self.a.firmware, "--serial", serial, "--timeout", "300",
                "--elf", self.a.kernel, "--marker", "JQ DONE|.*PANIC .*", "--qemu", "-m", "--qemu", "512M",
                "--qemu", "-drive", "--qemu", da, "--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d0",
                "--qemu", "-drive", "--qemu", f"file={vb},if=none,id=d1,format=raw",
                "--qemu", "-device", "--qemu", "virtio-blk-pci,drive=d1",
                "--qemu", "-trace", "--qemu", "virtio_blk_handle_write", "--qemu", "-trace", "--qemu",
                "virtio_blk_handle_read", "--qemu", "-trace", "--qemu", "virtio_blk_req_complete",
                "--qemu", "-D", "--qemu", trace, iso]
        r = process(argv, capture_output=True, text=True)
        (work / "qemu-halt.txt").write_text(r.stdout + r.stderr)
        text = serial.read_text(errors="replace").replace("\r", "") if serial.exists() else ""
        images = {}
        for tag, path in (("a", va), ("b", vb)):
            try:
                images[tag] = self.image(path, work, tag)
            except RuntimeError as e:
                images[tag] = str(e).splitlines()[0]
        ok, detail = judge(row, text, r.returncode == 0, images, trace_flushes(trace))
        (work / "verdict.txt").write_text(("PASS" if ok else "FAIL") + " " + detail + "\n")
        for p in (va, vb):
            p.unlink()
        return ok, detail

    def all(self, rows):
        self.fixture()
        failed = 0
        for row in rows:
            try:
                ok, detail = self.boot(row)
            except RuntimeError as e:
                ok, detail = False, "error: " + str(e).splitlines()[0]
            failed += not ok
            print(f"{'PASS' if ok else 'FAIL'} JQ-{row}: {detail}", flush=True)
        print(f"jq: {len(rows)} rows, {failed} failed", flush=True)
        return 1 if failed else 0


def selftest():
    """The verdicts on made-up boots: the fixed shapes pass, the old ones fail by name, nothing passes on no facts."""
    good_new = pattern(2)[:BS - 1]

    def text(row, sync, commits, flushes, reached, held, failed, ring=0, refused=1, empty=0, ckpts=0, step=2,
             aligned=1, late=None, done=True):
        t = (f"JQ row {row} page=1 ring-a={ring} ring-b=33 refused={refused}\n"
             f"JQ twin step={step} run=7 target=5 commits=2 checkpoints={ckpts} held=0\n"
             f"JQ pad chain=0 tail=0 pad=0 aligned={aligned}\n"
             f"JQ measured step={step} op=0 sync={sync} commits={commits} empty={empty} checkpoints={ckpts} "
             f"flushes={flushes} reached={reached} held={held} failed={failed} refused=0 ring-a={ring}\n")
        if late:
            t += f"JQ late failed={late} commits={commits} reached=1\n"
        return t + ("JQ DONE\n" if done else "")

    imgs_new = {"a": (True, BS - 1, good_new), "b": (True, BS - 1, good_new)}
    imgs_old = {"a": (True, BS, pattern(0)), "b": (True, BS - 1, good_new)}
    cases = [
        ("post fixed: synchronous, waited", "post", text("post", 0, 1, 2, 1, 0, 0), imgs_new, (9, 9), True, None),
        ("post before the fix: counted unreached", "post", text("post", 0, 1, 0, 0, 0, 0, ring=32), imgs_old, (8, 9),
         False, r"not reached"),
        ("drop-mark fixed: refused", "drop-mark", text("drop-mark", EIO, 0, 1, 0, 1, 1), imgs_old, (8, 9), True, None),
        ("drop-mark before the fix: answered 0", "drop-mark", text("drop-mark", 0, 1, 1, 0, 0, 0), imgs_old, (8, 9),
         False, r"not reached"),
        ("io: answered 0 over a failing write", "io", text("io", 0, 1, 2, 1, 0, 0), imgs_new, (9, 9), False,
         r"over a failing write"),
        ("delay before the fix: late failure", "delay", text("delay", 0, 1, 0, 0, 0, 0, ring=32, late=1), imgs_old,
         (8, 9), False, r"failed after it"),
        ("checkpoint: two FLUSHes are not four", "checkpoint",
         text("checkpoint", 0, 1, 2, 1, 0, 0, ckpts=1, step=3), {"a": (True, BS - 3, pattern(3)[:BS - 3]),
                                                                  "b": (True, BS - 3, pattern(3)[:BS - 3])},
         (9, 9), False, r"not 4"),
        ("the trace disagrees", "ok", text("ok", 0, 1, 2, 1, 0, 0), imgs_new, (8, 9), False, r"QEMU's trace"),
        ("refused but let go", "drop-post", text("drop-post", EIO, 0, 1, 0, 0, 1), imgs_old, None, False, r"let go"),
        ("a page row holding frames", "mark", text("mark", 0, 1, 2, 1, 0, 0, ring=32), imgs_new, (9, 9), False,
         r"holds 32 frames"),
        ("promised bytes missing", "ok", text("ok", 0, 1, 2, 1, 0, 0), imgs_old, (9, 9), False, r"promised"),
        ("not aligned", "post", text("post", 0, 1, 2, 1, 0, 0, aligned=0), imgs_new, (9, 9), False, r"setup"),
        ("no DONE", "ok", text("ok", 0, 1, 2, 1, 0, 0, done=False), imgs_new, (9, 9), False, r"no JQ DONE"),
        ("no facts at all", "ok", "", imgs_new, (9, 9), False, r"missing JQ"),
        ("empty fixed: refused", "drop-empty",
         text("drop-empty", EIO, 0, 0, 0, 0, 1), {"a": (True, BS, pattern(0)), "b": (True, BS, pattern(2))}, None,
         True, None),
    ]
    good = 0
    for name, row, t, imgs, trace, want, says in cases:
        ok, detail = judge(row, t, True, imgs, trace)
        hit = ok == want and (says is None or re.search(says, detail))
        good += bool(hit)
        print(f"{'PASS' if hit else 'FAIL'} JQ-SELFTEST {name}" + ("" if hit else f": got {ok}: {detail}"))
    print(f"jq-selftest: {good} of {len(cases)} as wanted")
    return 0 if good == len(cases) else 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--rows", default=",".join(ROWS))
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    if not a.kernel or not a.out:
        p.error("--kernel and --out are required")
    rows = [r for r in a.rows.split(",") if r]
    bad = [r for r in rows if r not in ROWS]
    if bad or not rows:
        p.error(f"unknown rows {bad}; rows are {','.join(ROWS)}")
    if not a.kernel.is_file():
        p.error(f"no kernel: {a.kernel}")
    a.out.mkdir(parents=True, exist_ok=True)
    return Rows(a).all(rows)


if __name__ == "__main__":
    sys.exit(main())
