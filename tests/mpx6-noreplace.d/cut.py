#!/usr/bin/env python3
"""tests/mpx6-noreplace.d/cut.py: the machine cut off under `noreplace cut`, on ext3 and ext4.

  cut.py REPO WORK TIER FIRMWARE ACCEL     tests/mpx6-noreplace runs it: WORK its build directory
  cut.py --selftest                        made-up listings, each with what must be said of it

Each volume holds four files and four folders, each with one name `<item>.<n>`, in p/ when n is even and q/ when odd;
the program renames each on to n+1 for ever while another process syncs, and QEMU is killed under it. The model is a
machine that loses its memory: what QEMU had written to the image stays, in the order it was written.

  N-CUT        after the journal is replayed by e2fsck: exactly one name of each item, its bytes, where its number says
  N-CUT-PAX    the same, read by PAX after PAX has mounted the volumes as they were cut
  N-CUT-FSCK   each volume is then clean (e2fsck -fn)
  N-CUT-MOVED  a rename had reached the disk before the cut: else NO-READING, which is no pass
  N-CUT-CONTROL  the program that links, syncs and unlinks is caught with two names by at least one cut
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import time

VOLS, ITEMS = ("c3", "c4"), 8
DELAYS = (0.3, 0.7, 1.1, 1.9, 2.6, 3.7)  # seconds after the third round
BOOT_LIMIT = 300


def item(k):
    return ("f" if k < ITEMS // 2 else "d") + str(k)


def content(k):
    return ("file " if k < ITEMS // 2 else "folder ") + str(k)


def judge(found):
    """found: [(volume, side, name, bytes)]. -> (what is wrong, {volume: the highest number seen})."""
    wrong, high, seen = [], {v: 0 for v in range(len(VOLS))}, {}
    for vol, side, name, text in found:
        m = re.match(r"([fd])(\d)\.(\d+)\Z", name)
        k = int(m[2]) if m else -1
        if not m or not 0 <= k < ITEMS or item(k) != m[1] + m[2]:
            wrong.append(f"{VOLS[vol]}: a name that should not be there: {side}/{name}")
            continue
        n = int(m[3])
        seen.setdefault((vol, k), []).append(f"{side}/{name}")
        high[vol] = max(high[vol], n)
        if side != "pq"[n & 1]:
            wrong.append(f"{VOLS[vol]}: {name} is in {side}/")
        if text != content(k):
            wrong.append(f"{VOLS[vol]}: {side}/{name} holds {text!r}")
    for vol in range(len(VOLS)):
        for k in range(ITEMS):
            names = seen.get((vol, k), [])
            if len(names) != 1:
                wrong.append(f"{VOLS[vol]}: {item(k)} has {len(names)} names: {names}")
    return wrong, high


def two_names(wrong):
    return any(re.search(r" has [2-9]\d* names:", w) for w in wrong)


def looked(serial):
    """The lines of `noreplace cutlook`."""
    return [(int(m[1]), m[2], m[3], m[4]) for m in re.finditer(r"^look (\d) ([pq])/(\S+) '([^']*)'", serial, re.M)]


def run(args, **kw):
    return subprocess.run([str(x) for x in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **kw)


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().replace("\r", "")
    except OSError:
        return ""


def listed(image, vol):
    out = []
    for side in "pq":
        for line in run(["debugfs", "-R", f"ls -p /{side}", image]).stdout.split("\n"):
            f = line.split("/")
            if len(f) < 7 or f[5] in (".", "..", "") or f[1] == "0":
                continue
            path = f"/{side}/{f[5]}" + ("/inside" if f[5].startswith("d") else "")
            p = subprocess.run(["debugfs", "-R", f"cat {path}", image], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            out.append((vol, side, f[5], p.stdout.decode("utf-8", "replace")))  # debugfs names itself on stderr
    return out


failed = []


def row(name, why, note=""):
    print(("FAIL " if why else "PASS ") + name + (": " + "; ".join(why)[:900] if why else note), flush=True)
    if why:
        failed.append(name)


def clean(images):
    bad = []
    for v, path in images.items():
        p = run(["e2fsck", "-fn", path])
        if p.returncode != 0:
            bad.append(f"{v}: e2fsck -fn exit {p.returncode}: {p.stdout.strip()[-300:]}")
    return bad


def cut_once(repo, work, tier, firmware, accel, leg, boot, delay, first):
    """Boot `boot`, wait for round `first`, wait `delay`, kill QEMU. -> (the images, the reason it could not)."""
    images = {v: os.path.join(leg, f"{v}.img") for v in VOLS}
    for v in VOLS:
        shutil.copyfile(os.path.join(work, f"{v}.img"), images[v])
    serial, pidfile = os.path.join(leg, "cut.serial.log"), os.path.join(leg, "qemu.pid")
    args = [os.path.join(repo, "tools/qemu-run"), "--firmware", firmware, "--serial", serial, "--accel", accel, "--timeout", "600"]
    for v in VOLS:
        args += ["--drive", images[v]]
    args += [os.path.join(work, tier, f"{boot}.iso"), "--", "-m", "1024M", "-pidfile", pidfile]
    with open(os.path.join(leg, "qemu.out"), "w") as out:
        p = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT, env=dict(os.environ, PAX_SMP="4"))
        why, until = "", time.time() + BOOT_LIMIT
        while not why:
            text = read(serial)
            if re.search(rf"^cut: round {first}$", text, re.M):
                break
            m = re.search(r"^(cut: .+ to .+: \S+|PANIC.*|run: \d+ commands)$", text, re.M)
            if m:
                why = m[0][:200]
            elif p.poll() is not None:
                why = f"qemu-run ended {p.returncode} before round {first}"
            elif time.time() > until:
                why = f"no round {first} in {BOOT_LIMIT} s"
            else:
                time.sleep(0.05)
        if not why:
            time.sleep(delay)
        try:
            with open(pidfile) as f:
                os.kill(int(f.read().strip()), signal.SIGKILL)  # this QEMU's own pid, written by it
        except (OSError, ValueError) as e:
            why = why or f"QEMU could not be killed: {e}"
            p.kill()
        p.wait()
    return images, why


def main(repo, work, tier, firmware, accel):
    caught = []
    for kind, boot, delays in (("cut", "cut", DELAYS), ("twostep", "cuttwo", DELAYS[:4])):
        for i, delay in enumerate(delays):
            tag = f"{tier} {firmware} {kind} {i + 1}"
            leg = os.path.join(work, tier, f"{firmware}-{kind}-{i + 1}")
            os.makedirs(leg, exist_ok=True)
            images, why = cut_once(repo, work, tier, firmware, accel, leg, boot, delay, 3 if kind == "cut" else 1)
            if why:
                row(f"N-CUT {tag}", [why])
                continue
            # first what the journal holds, on copies, by e2fsck; the originals are PAX's to mount
            found, copies = [], {}
            for v, path in images.items():
                copies[v] = path + ".replayed"
                shutil.copyfile(path, copies[v])
                run(["e2fsck", "-y", "-E", "journal_only", copies[v]])
            for n, v in enumerate(VOLS):
                found += listed(copies[v], n)
            wrong, high = judge(found)
            if kind == "twostep":
                caught.append(two_names(wrong))
                print(f"  {tag}: {'two names: ' if caught[-1] else 'one name each: '}{'; '.join(wrong)[:200]}", flush=True)
                continue
            row(f"N-CUT {tag}", wrong, f": cut {delay} s after round 3, numbers up to {high}")
            row(f"N-CUT-MOVED {tag}", [] if all(high.values()) else [f"NO-READING: numbers {high}"])
            row(f"N-CUT-FSCK {tag} replayed", clean(copies))
            serial = os.path.join(leg, "look.serial.log")
            args = [os.path.join(repo, "tools/qemu-halt"), "--firmware", firmware, "--serial", serial, "--accel", accel, "--timeout", "300",
                    "--elf", os.path.join(work, tier, "kmain_console.elf"), "--marker", "halt|PANIC .*", "--qemu", "-m", "--qemu", "1024M"]
            for v in VOLS:
                args += ["--drive", images[v]]
            p = run(args + [os.path.join(work, tier, "cutlook.iso")], env=dict(os.environ, PAX_SMP="4"))
            seen, _ = judge(looked(read(serial)))
            row(f"N-CUT-PAX {tag}", seen + ([] if p.returncode == 0 else [f"qemu-halt {p.returncode}: {p.stdout.strip()[-200:]}"]))
            row(f"N-CUT-FSCK {tag} after PAX", clean(images))
            for path in list(images.values()) + list(copies.values()):
                os.remove(path)
    row(f"N-CUT-CONTROL {tier} {firmware}", [] if any(caught) else [f"no cut of {len(caught)} found two names"],
        f": two names in {sum(caught)} of {len(caught)} cuts")
    return 1 if failed else 0


def selftest():
    good = [(v, "p", f"{item(k)}.2", content(k)) for v in range(2) for k in range(ITEMS)]
    odd = [(v, "q", f"{item(k)}.3", content(k)) for v in range(2) for k in range(ITEMS)]
    swap = lambda new: [new] + good[1:]
    n = lambda found: len(judge(found)[0])
    cases = [("all as it should be", n(good), 0), ("odd numbers in q", n(odd), 0), ("two names", two_names(judge(good + [(0, "q", "f0.3", "file 0")])[0]), True),
             ("no name", n(good[1:]), 1), ("wrong bytes", n(swap((0, "p", "f0.2", ""))), 1), ("wrong side", n(swap((0, "q", "f0.2", "file 0"))), 1),
             ("a stray name", n(good + [(0, "p", "x", "")]), 1), ("the number reached", judge(good)[1], {0: 2, 1: 2}), ("nothing listed", n([]), 16),
             ("the serial lines", looked("look 0 p/f0.2 'file 0'\nlook 1 q/d4.3 'folder 4'\nlook: x\n"), [(0, "p", "f0.2", "file 0"), (1, "q", "d4.3", "folder 4")])]
    bad = [f"{name}: {got!r}, not {want!r}" for name, got, want in cases if got != want]
    for b in bad:
        print("selftest FAIL: " + b)
    print(f"cut.py selftest: {'FAIL' if bad else 'ok'} ({len(cases)} cases)")
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--selftest"]:
        sys.exit(selftest())
    if len(a) != 5:
        print("usage: cut.py REPO WORK TIER FIRMWARE ACCEL | --selftest", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(*a))
