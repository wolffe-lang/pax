#!/usr/bin/env python3
"""How often is a disk asked for one block of a file that is read once?

    readonce.py KERNEL WORK --label NAME [--rows ROW,...] [--accel auto|kvm|tcg] [--firmware bios|uefi]
    readonce.py --selftest
    readonce.py --images DIR      (the rows' disks made with the real tools and read back)

A row is SCENE-CPUS. Every boot has two healthy ext2 disks on virtio, mounted from /etc/fstab write-back: /m (vda), with
r (16 MiB) and s (8 MiB), and /other (vdb). The probe (readonce.c) reads s once in calls of 64 KiB, then r once in calls
of 1 MiB, and says for each MiB what /proc/pax-io counted meanwhile: the blocks of file data the disks were asked for
(the writer asks for none, it writes whole pages), and the data requests, the metadata reads and the time (of every
kind of request) awaited under the kernel lock. The writer's own waits are in the last three: `alone` shows them.

  quiet   nothing else runs: the control
  same    READ-BESIDE-WRITE: another program writes a long file on /m the whole time, and has filled the cache with
          changed data before the first read
  other   READ-OTHER-DISK: the same, the long file on /other
  alone   the writer of `same` with nothing read, 16 times 100 ms: facts only
  error   READ-ERROR: nothing else runs, and r's 41st block cannot be read (QEMU's blkdebug): the first read gives the 40
          blocks before it, the next one EIO, and what lies behind it is still there

Bounds, printed `BOUND LABEL ROW ok|bad FACTS`:
  ONCE    of any one MiB, at most ONCE (8) blocks asked for each block read; quiet: QUIET (2)
  RIGHT   every byte
  UNDER   (same, other) in each size of call, the median MiB's data requests awaited under the kernel lock at most
          UNDER (16), one page in sixteen. The time is said, not judged: it is the host's disk's
  LOOKS   (same, other) in each size of call, the median MiB's metadata reads awaited there at most LOOKS (1): the
          read's own lookups (descriptor, inode, block map) wait off the lock as its data do, and the writer's too: a file
          written over from its beginning has a map that is clean, so a reader's blocks can take its buffers. What is
          left is what a write allocates
  EACH    (same, other) of all the MiBs of both sizes, at most EACH_MIBS (1) with any metadata read awaited there, and
          that one with at most EACH_LOOKS (2). A median does not see what happens now and then: a write that sometimes
          took two file blocks for its two lookups had 1 to 5 of them in up to 5 of 24 MiBs, and LOOKS was ok
  TWICE   (same, other) in each size of call, the median MiB asks for a block at most TWICE (2) times: what a waiting read
          asked for is kept for it, so few blocks are asked for again. A read that keeps nothing asked 2.2 to 2.9 times
          in small calls under KVM, one that does at most 1.6 there and under the emulator. Under the emulator the first
          asked only 1.1 to 1.8 times, so there KEPT is what sees it
  KEPT    (same, other) no call let go of a buffer it had kept to find it given to another block, but for one on each
          processor each time a call that found no other buffer took them all. With several processors another call
          takes it during a wait; with one the call itself does, as it queues or copies. It is counted by blocks, not
          by time, so a host's speed does not change it
  EIO     (error) the three answers above
  ASKED   (error) the disk refused at most ASKED (8) requests that held the block, over all of the reads
          Two of the reads hold it, and each asks three times: once, once more, and the plain way. One more when the
          disk refuses it before the read has come to it: 6 or 7 with one block a request, as here. A read that forgot
          its first ask when the refusal came during a start asked 7 to 9 times, and could go on to 20
  END     only when bad: no DONE or halt, a panic, a driving problem, the layout, the counters or the policy wrong, too few
          MiBs read, the writer failed, or had not written WARM before the first read
Exit 0 when every row passed.
"""
import argparse
from pathlib import Path
import re
import runpy
import shutil
import statistics
import sys

HERE = Path(__file__).resolve().parent
M = runpy.run_path(str(HERE / "mapped.py"))
MIB = M["MIB"]
ROWS = [f"{s}-{c}" for s in ("same", "other", "quiet", "error", "alone") for c in (1, 4)]
ONCE, QUIET, UNDER, LOOKS, ASKED = 8, 2, 16, 1, 8
TWICE = 2
EACH_MIBS, EACH_LOOKS = 1, 2
WARM = 8 * MIB
BAD = 40  # the block of r that cannot be read, counted from 0
FEWEST = 1  # MiBs in each size of call: the probe begins no new one after 180 s, so a slow host reads fewer


def pattern(n, t):
    """readonce.c's right_at: the page's number is in it, so a page in another's place is seen."""
    one = [bytes(((p * 4096 + i) * 13 + p + t) & 255 for i in range(256)) * 16 for p in range(256)]
    return b"".join(one[p & 255] for p in range(n // 4096))


def block_of(text):
    """debugfs bmap's answer: a line that is a number and nothing else; its banner is in the text too."""
    return int(re.search(r"^(\d+)\s*$", text, re.M)[1])


def disks(d):
    """(the volume read, the other one, r's blocks)"""
    out = []
    for name, mib, files in (("read", 96, {"which": b"read\n", "r": pattern(16 * MIB, ord("r")),
                                           "s": pattern(8 * MIB, ord("s")), "h": pattern(4 * MIB, ord("h"))}),
                             ("write", 64, {"which": b"write\n"})):
        seed = d / f"seed-{name}"
        seed.mkdir()
        for f, data in files.items():
            with open(seed / f, "wb") as out_file:
                if f != "h":
                    out_file.write(data)
                    continue
                for at in range(0, len(data), 8192):  # every other block a hole: no two blocks of it adjoin
                    out_file.seek(at)
                    out_file.write(data[at:at + 4096])
                out_file.truncate(len(data))
        img = d / f"{name}.img"
        M["mkfs"](seed, img, mib)
        shutil.rmtree(seed)
        out.append(img)
    return out[0], out[1], [block_of(M["run"](["debugfs", "-R", f"bmap /r {k}", out[0]])) for k in (BAD, BAD + 1)]


def rule(block):
    """A read that holds the 4 KiB block fails with EIO, every time."""
    return (f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nsector = "{block * 8}"\n'
            f'immediately = "off"\n\n')


MIB_LINE = re.compile(r"^ONCE mib call=(\d+)k at=(\d+) bytes=(\d+) errno=(\d+) right=(\d) blocks=(-?\d+) under=(-?\d+) "
                      r"looks=(-?\d+) under_us=(-?\d+) us=(\d+) wrote=(\d+)$", re.M)


def judge(row, text, problem=""):
    scene = row.split("-")[0]
    out = []

    def bound(name, ok, fact):
        out.append((name, "ok" if ok else "bad", fact))

    end = []
    if not re.search(r"^ONCE DONE$", text, re.M):
        end.append("no DONE")
    if not re.search(r"^halt$", text, re.M):
        end.append("no halt")
    if "PANIC" in text:
        end.append("a panic")
    if problem:
        end.append(problem)
    for what in ("layout", "counters"):
        if re.findall(rf"^ONCE {what} (\w+)$", text, re.M) != ["ok"]:
            end.append(f"{what} not ok")
    if re.findall(r"cache \d+ buffers, .* policy (\S+)$", text, re.M)[-1:] != ["write-back"]:
        end.append("not write-back")
    fact = ""
    if scene == "error":
        got = {m[0]: tuple(map(int, m[1:])) for m in re.findall(r"^ONCE (\w+) rc=(-?\d+) errno=(\d+) right=(\d)$", text, re.M)}
        want = {"call1": (BAD * 4096, 0, 1), "call2": (-1, 5, 0), "behind": (65536, 0, 1)}
        bound("EIO", got == want, " ".join(f"{k}={got.get(k)}" for k in want))
        e = re.findall(r"^block: vda: \d+ reads \(\d+ sectors\), \d+ writes \(\d+ sectors\), \d+ flushes, (\d+) errors", text, re.M)
        n = int(e[-1]) if e else None
        bound("ASKED", n is not None and 0 < n <= ASKED, f"refused={n} want=1..{ASKED}")
    elif scene == "alone":
        got = [tuple(map(int, m)) for m in re.findall(r"^ONCE tenth at=\d+ under=(-?\d+) looks=(-?\d+) under_us=(-?\d+) us=(\d+) "
                                                      r"wrote=(\d+)$", text, re.M)]
        bound("ALONE", len(got) == 16, f"{len(got)} waits of 16; facts only")
        if got:
            med = [statistics.median(g[k] for g in got) for k in range(5)]
            fact = (f"the writer alone, 100 ms: under the lock {med[0]:g} pages {med[1]:g} lookups {med[2]:g} us (most "
                    f"{max(g[2] for g in got)} us), {med[4] / MIB:.1f} MiB written")
    else:
        got = [tuple(map(int, m)) for m in MIB_LINE.findall(text)]
        sizes, under = {64: 8, 1024: 16}, []
        most = QUIET if scene == "quiet" else ONCE
        per = {c: [g[5] / 256 for g in got if g[0] == c] for c in sizes}
        bound("ONCE", bool(got) and all(0 <= x <= most for v in per.values() for x in v),
              " ".join(f"{c}k: median {statistics.median(v):.1f} most {max(v):.1f} of {len(v)} MiB;" if v else f"{c}k: none;"
                       for c, v in per.items()) + f" want at most {most} for a block")
        wrong = [g[:5] for g in got if g[2] != MIB or g[3] or not g[4]]
        bound("RIGHT", bool(got) and not wrong, f"wrong={wrong[:3]}")
        if scene == "quiet":
            h = re.findall(r"^ONCE holes call=(\d+)k bytes=(\d+) errno=(-?\d+) right=(\d) us=\d+$", text, re.M)
            bound("HOLES", h == [(c, str(2 * MIB), "0", "1") for c in ("64", "1024")], f"{h}")
        for c, v in per.items():
            if len(v) < FEWEST:
                end.append(f"{len(v)} MiB in calls of {c}k")
        for c in sizes:
            mine = [g for g in got if g[0] == c]
            if mine:
                med = [statistics.median(g[k] for g in mine) for k in (6, 7, 8, 9, 10)]
                fact += (f"{c}k: under the lock {med[0]:g} pages {med[1]:g} lookups {med[2]:g} us (most {max(g[6] for g in mine)}, "
                         f"{max(g[7] for g in mine)}, {max(g[8] for g in mine)} us), {med[3] / 1000:.1f} ms a MiB (most "
                         f"{max(g[9] for g in mine) / 1000:.0f}), writer {med[4] / MIB:.1f} MiB meanwhile; ")
                if scene != "quiet":
                    under.append((c, med[0], med[1]))
        if under:
            bound("UNDER", all(0 <= x <= UNDER for _c, x, _y in under),
                  " ".join(f"{c}k: median {x:g} pages of 256;" for c, x, _y in under) + f" want at most {UNDER}")
            bound("TWICE", all(statistics.median(v) <= TWICE for v in per.values() if v),
                  " ".join(f"{c}k: median {statistics.median(v):.1f};" for c, v in per.items() if v) + f" want at most {TWICE}")
            kept = re.findall(r"^ONCE kept holds=(\d+) lost=(\d+) emptied=(\d+)$", text, re.M)
            waits, lost, emptied = map(int, kept[0]) if len(kept) == 1 else (0, 0, 0)
            bound("KEPT", waits > 0 and lost <= emptied * int(row.split("-")[1]),
                  f"{waits} times kept, {lost} lost a buffer, all taken {emptied} times" if kept else "not counted")
            bound("LOOKS", all(0 <= y <= LOOKS for _c, _x, y in under),
                  " ".join(f"{c}k: median {y:g} metadata reads;" for c, _x, y in under) + f" want at most {LOOKS}")
            some = [(g[0], g[1], g[7]) for g in got if g[7]]
            bound("EACH", len(some) <= EACH_MIBS and all(0 < n <= EACH_LOOKS for _c, _at, n in some),
                  f"{len(some)} of {len(got)} MiB with metadata reads{':' if some else ''} "
                  + " ".join(f"{c}k at {at}: {n};" for c, at, n in some[:24])
                  + f" want at most {EACH_MIBS}, of at most {EACH_LOOKS}")
        w = re.findall(r"^ONCE writer wrote=(\d+) err=(-?\d+) status=(\d+) reads_ms=(\d+)$", text, re.M)
        warm = re.findall(r"^ONCE warm wrote=(\d+) ms=(\d+)$", text, re.M)
        if len(w) != 1 or w[0][1:3] != ("0", "0"):
            end.append(f"the writer: {w}")
        if scene != "quiet" and (len(warm) != 1 or int(warm[0][0]) < WARM):
            end.append(f"warm: {warm}")
        fact += f"writer={w} warm={warm}"
    if end:
        out.append(("END", "bad", "; ".join(end)))
    return out, fact


def boot(args, row):
    scene, cpus = row.split("-")
    d = args.work / row
    d.mkdir()
    img, other, (block, _next) = disks(d)
    spec = f"file={img}"
    if scene == "error":
        (d / "fault.cfg").write_text(rule(block))
        spec = f"file=blkdebug:{d / 'fault.cfg'}:{img}"
    devices = ["-smp", cpus, "-drive", f"{spec},format=raw,if=none,id=read", "-device", "virtio-blk-pci,drive=read",
               "-drive", f"file={other},format=raw,if=none,id=other", "-device", "virtio-blk-pci,drive=other"]
    (d / "fstab").write_text("/dev/vda /m ext2 defaults 0 0\n/dev/vdb /other ext2 defaults 0 0\n")
    files = ["/m/", "/other/", f"/etc/fstab={d / 'fstab'}:644", f"/bin/readonce={args.work / 'readonce'}:755"]
    iso = M["make_iso"](d, args.kernel, [f"/bin/readonce {scene}"], files)
    guest = M["Session"](d, args, iso, devices)
    problem = ""
    try:
        guest.connect()
        guest.wait(r"^ONCE DONE$", M["BOOT_S"])
        guest.wait(r"^halt$", 120)
    except Exception as exc:
        problem = repr(exc)[:300]
    finally:
        try:
            guest.close()
        except Exception as exc:
            (d / "close.txt").write_text(repr(exc))
    text = guest.text()
    img.unlink()
    other.unlink()
    return text, problem


def check_images(d):
    bad = []
    d.mkdir(parents=True, exist_ok=False)
    img, other, (block, nxt) = disks(d)
    for v in (img, other):
        M["run"](["e2fsck", "-fn", v])
    raw = img.read_bytes()
    want = pattern(16 * MIB, ord("r"))
    for k, b in ((BAD, block), (BAD + 1, nxt)):
        if raw[b * 4096:(b + 1) * 4096] != want[k * 4096:(k + 1) * 4096]:
            bad.append(f"block {k} of r is not at {b}")
    at = [block_of(M["run"](["debugfs", "-R", f"bmap /h {k}", img])) for k in range(4)]
    if at[1] or at[3] or not at[0] or not at[2]:
        bad.append(f"h's blocks 0 to 3 are {at}, want every other one a hole")
    img.unlink()
    other.unlink()
    return bad


HALT = ("block: vda: 9 reads (72 sectors), 3 writes (24 sectors), 0 flushes, {} errors, 0 refused; cache 512 buffers, 1 hits, 2 "
        "misses, 3 taken back, 4 fresh, 5 written again while dirty, 64 dirty, policy write-back\nhalt\n")


def selftest():
    bad = []

    def made(blocks=300, under=0, looks=0, at=1024, right=1, n=16, warm=WARM, err=0, holes=1, waits=90, lost=0, emptied=0):
        lines = "ONCE layout ok\nONCE counters ok\n" + (f"ONCE warm wrote={warm} ms=90\n" if warm else "")
        for c, k in ((64, 8), (1024, n)):
            lines += "".join(f"ONCE mib call={c}k at={i} bytes=1048576 errno=0 right={right} blocks={blocks} under={under if c == at else 0} looks={looks if c == at else 0} "
                             f"under_us={under * 90} us=9000 wrote=1048576\n" for i in range(k))
        if not warm:
            lines += "".join(f"ONCE holes call={c}k bytes=2097152 errno=0 right={holes} us=9000\n" for c in (64, 1024))
        lines += f"ONCE kept holds={waits} lost={lost} emptied={emptied}\n"
        return lines + f"ONCE writer wrote=99999999 err={err} status=0 reads_ms=900\nONCE DONE\n" + HALT.format(0)

    def says(row, text, problem=""):
        return {b for b, v, _x in judge(row, text, problem)[0] if v != "ok"}

    def some_looks(which):
        text = made()
        for at, n in which.items():
            line = re.search(rf"^ONCE mib call=1024k at={at} .*$", text, re.M)[0]
            text = text.replace(line, line.replace("looks=0", f"looks={n}"))
        return text

    good = made()
    alone = "ONCE layout ok\nONCE counters ok\n" + "".join(
        f"ONCE tenth at={i} under=1 looks=2 under_us=300 us=100100 wrote=1048576\n" for i in range(16)) + good[good.index("ONCE writer"):]
    err = ("ONCE layout ok\nONCE counters ok\nONCE call1 rc=163840 errno=0 right=1\nONCE call2 rc=-1 errno=5 right=0\n"
           "ONCE behind rc=65536 errno=0 right=1\nONCE DONE\n")
    for name, got, want in (
            ("right", says("same-1", good), set()),
            ("right, other", says("other-4", good), set()),
            ("quiet", says("quiet-1", made(blocks=260, warm=0)), set()),
            ("quiet, three times", says("quiet-1", made(blocks=770, warm=0)), {"ONCE"}),
            ("quiet, a hole's bytes wrong", says("quiet-4", made(blocks=260, warm=0, holes=0)), {"HOLES"}),
            ("quiet, no holes read", says("quiet-4", made(blocks=260, warm=0).replace("ONCE holes call=1024k", "ONCE x")), {"HOLES"}),
            ("a kept one lost", says("same-4", made(lost=1)), {"KEPT"}),
            ("four lost as all were taken", says("same-4", made(lost=4, emptied=1)), set()),
            ("four lost on one processor", says("other-1", made(lost=4, emptied=1)), {"KEPT"}),
            ("nothing kept", says("other-1", made(waits=0)), {"KEPT"}),
            ("no count of it", says("other-1", good.replace("ONCE kept holds=90 lost=0 emptied=0", "ONCE kept none counted")), {"KEPT"}),
            ("257 a block", says("same-1", made(blocks=65532)), {"ONCE", "TWICE"}),
            ("just over", says("same-1", made(blocks=2049)), {"ONCE", "TWICE"}),
            ("just in", says("same-1", made(blocks=2048)), {"TWICE"}),
            ("twice", says("same-4", made(blocks=512)), set()),
            ("over twice", says("other-4", made(blocks=514)), {"TWICE"}),
            ("no counter", says("same-1", made(blocks=-1)), {"ONCE"}),
            ("one MiB of many", says("same-1", good.replace("at=7 bytes=1048576 errno=0 right=1 blocks=300",
                                                            "at=7 bytes=1048576 errno=0 right=1 blocks=9000", 1)), {"ONCE"}),
            ("wrong bytes", says("same-1", made(right=0)), {"RIGHT"}),
            ("17 under the lock", says("other-1", made(under=17)), {"UNDER"}),
            ("16 under the lock", says("other-1", made(under=16)), set()),
            ("17 under the lock in small calls", says("same-1", made(under=17, at=64)), {"UNDER"}),
            ("2 lookups in small calls", says("same-1", made(looks=2, at=64)), {"LOOKS", "EACH"}),
            ("2 lookups beside another disk's writer", says("other-4", made(looks=2)), {"LOOKS", "EACH"}),
            ("1 lookup in every MiB", says("same-4", made(looks=1)), {"EACH"}),
            ("2 lookups in one MiB", says("same-4", some_looks({3: 2})), set()),
            ("3 lookups in one MiB", says("same-4", some_looks({3: 3})), {"EACH"}),
            ("1 lookup in two MiBs", says("other-1", some_looks({3: 1, 9: 1})), {"EACH"}),
            ("no count of lookups in one MiB", says("same-1", some_looks({3: -1})), {"EACH"}),
            ("the writer alone", says("alone-4", alone), set()),
            ("the writer alone, cut short", says("alone-4", alone.replace("ONCE tenth at=15 ", "ONCE x ")), {"ALONE"}),
            ("too few", says("same-1", made(n=0)), {"END"}),
            ("a cold writer", says("same-1", made(warm=4096)), {"END"}),
            ("a writer's error", says("same-1", made(err=28)), {"END"}),
            ("no DONE", says("same-1", good.replace("ONCE DONE\n", "")), {"END"}),
            ("a problem", says("same-1", good, "x"), {"END"}),
            ("the layout", says("same-1", good.replace("layout ok", "layout wrong")), {"END"}),
            ("write-through", says("same-1", good.replace("policy write-back", "policy write-through")), {"END"}),
            ("error, right", says("error-1", err + HALT.format(5)), set()),
            ("error, never refused", says("error-1", err + HALT.format(0)), {"ASKED"}),
            ("error, asked for ever", says("error-1", err + HALT.format(510)), {"ASKED"}),
            ("error, a short answer", says("error-1", err.replace("rc=163840", "rc=131072") + HALT.format(5)), {"EIO"}),
            ("error, a hole for a fault", says("error-1", err.replace("rc=-1 errno=5", "rc=1048576 errno=0") + HALT.format(5)), {"EIO"})):
        if got != want:
            bad.append(f"{name}: {sorted(got)}, want {sorted(want)}")
    p = pattern(3 * 4096, 7)
    if len(p) != 12288 or any(p[o] != ((o * 13 + (o >> 12) + 7) & 255) for o in (0, 1, 255, 256, 4095, 4096, 8191, 12287)):
        bad.append("the pattern")
    if block_of("8273\ndebugfs 1.47.0 (5-Feb-2023)\n") != 8273:
        bad.append("bmap's answer")
    if 'sector = "80"' not in rule(10) or "read_aio" not in rule(10):
        bad.append("the rule")
    return bad


def main(argv):
    if argv[1:] == ["--selftest"] or (argv[1:2] == ["--images"] and len(argv) == 3):
        what = argv[1][2:]
        bad = selftest() if what == "selftest" else check_images(Path(argv[2]))
        for b in bad:
            print(f"readonce {what}: FAIL {b}")
        print(f"readonce {what}: {'FAIL' if bad else 'ok'} ({len(ROWS)} rows)")
        return 1 if bad else 0
    p = argparse.ArgumentParser()
    p.add_argument("kernel", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--label", required=True)
    p.add_argument("--rows")
    p.add_argument("--firmware", default="bios", choices=("bios", "uefi"))
    p.add_argument("--accel", default="auto", choices=("auto", "kvm", "tcg"))
    args = p.parse_args(argv[1:])
    rows = args.rows.split(",") if args.rows else ROWS
    if not args.kernel.is_file() or [r for r in rows if r not in ROWS]:
        print(f"readonce: no kernel at {args.kernel}, or unknown rows", file=sys.stderr)
        return 2
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=False)
    M["run"](["cc", "-static", "-no-pie", "-O1", "-Wall", "-Wextra", "-Werror", HERE / "readonce.c", "-o", args.work / "readonce"])
    failed = 0
    for row in rows:
        try:
            text, problem = boot(args, row)
            verdicts, fact = judge(row, text, problem)
        except Exception as exc:
            verdicts, fact = [("END", "bad", "infrastructure: " + repr(exc)[:300])], ""
        for bound, verdict, x in verdicts:
            print(f"{bound} {args.label} {row} {verdict} {x}", flush=True)
        print(f"FACTS {args.label} {row} {fact}", flush=True)
        ok = all(v == "ok" for _b, v, _x in verdicts)
        print(("PASS " if ok else "FAIL ") + row, flush=True)
        failed += not ok
    print(f"readonce {args.label}: {len(rows)} rows, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
