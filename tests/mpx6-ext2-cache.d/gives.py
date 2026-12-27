#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/gives.py — the rows of user/elf/gives.c, read from one boot's serial log.

  gives.py LOG SCENE    one line, `PASS ROW: ...` or `FAIL ROW: ...`; exit 1 when red
  gives.py --selftest

  user  CACHE-GIVES           an ordinary user asks for all that is free and half of the cache, and gets it
  root  CACHE-BEFORE-PROGRAM  root asks for as much, and gets it; the ordinary program beside it lives
  fits  CACHE-FITS            a control of the program itself: half of what is free is had

In all of them every file still reads as it is on the disk. A row says nothing, and is red, when the files did not add
MIN KiB to the cache or the program asked for no more than was free. The same judge reads a Linux guest's log.
"""
import re
import sys

ROWS = {"user": "CACHE-GIVES", "root": "CACHE-BEFORE-PROGRAM", "fits": "CACHE-FITS"}
MIN = 16384
ENDED = re.compile(r"out of memory: ended|Out of memory: Killed|oom-kill:", re.M)


def facts(text, scene):
    """What the log says, or the first line that is missing."""
    text = re.sub(r"\x1b\[[0-9;?=<>]*[A-Za-z]|\r", "", text)
    want = {
        "begins": r"begins: total (\d+) free (\d+) cached (\d+)",
        "read": r"read (\d+) files: cached \+(-?\d+) free (\d+)",
        "asked": r"asked (\d+) got (\d+): (ok|ended|signal \d+|-?E\w+\??); cached now \+(-?\d+)",
        "files": r"files right: (\d+) of (\d+)",
        "end": r"end",
    }
    if scene == "root":
        want["bystander"] = r"bystander: (lived|signal \d+|status \d+)"
    got = {}
    for k, p in want.items():
        m = re.search(rf"^(?:\[[ .\d]+\] )?gives: {scene} {p}$", text, re.M)
        if not m:
            return None, k
        got[k] = m.groups()
    n = lambda k, i: int(got[k][i])
    return {"total": n("begins", 0), "read": n("read", 0), "grew": n("read", 1), "free": n("read", 2), "want": n("asked", 0),
            "got": n("asked", 1), "answer": got["asked"][2], "after": n("asked", 3), "right": n("files", 0), "files": n("files", 1),
            "bystander": got.get("bystander", ("",))[0], "ended": len(ENDED.findall(text))}, ""


def judge(f, scene):
    why = []
    if f["grew"] < MIN:
        why.append(f"says nothing: the files added {f['grew']} KiB to the cache, less than {MIN}")
    if scene != "fits" and f["want"] <= f["free"]:
        why.append("says nothing: it asked for no more than was free")
    if f["answer"] != "ok" or f["got"] != f["want"]:
        why.append(f"asked for {f['want']} KiB with {f['free']} free and {f['grew']} of cache: {f['answer']} after {f['got']}, "
                   f"and the cache still held {f['after']}")
    if scene == "root" and f["bystander"] != "lived":
        why.append(f"the ordinary program beside it: {f['bystander']}")
    if f["ended"]:
        why.append(f"the kernel says {f['ended']} times that a program was ended")
    if f["right"] != f["files"] or not f["files"]:
        why.append(f"{f['right']} of {f['files']} files read right")
    return why


def line(text, scene):
    f, missing = facts(text, scene)
    row = ROWS[scene]
    if f is None:
        return 1, f"FAIL {row}: no `{missing}` line"
    why = judge(f, scene)
    if why:
        return 1, f"FAIL {row}: " + "; ".join(why)
    return 0, (f"PASS {row}: {f['got']} KiB had with {f['free']} free and {f['grew']} of cache, which then held {f['after']}; "
               f"{f['files']} files read right" + ("; the program beside it lived" if scene == "root" else ""))


def made(scene, **c):
    d = dict(free=110000, grew=60000, want=140000, got=140000, answer="ok", after=30000, right=40, files=40, by="lived", more="")
    if scene == "fits":
        d.update(want=55000, got=55000, after=60000)
    d.update(c)
    s = f"gives: {scene} "
    return (f"{s}begins: total 240000 free 170000 cached 100\n{s}read {d['files']} files: cached +{d['grew']} free {d['free']}\n"
            f"{s}asked {d['want']} got {d['got']}: {d['answer']}; cached now +{d['after']}\n"
            + (f"{s}bystander: {d['by']}\n" if scene == "root" else "") + f"{s}files right: {d['right']} of {d['files']}\n{s}end\n" + d["more"])


def selftest():
    cases = [(s, {}, 0) for s in ROWS]
    cases += [("user", dict(answer="ENOMEM", got=0, after=60000), 1), ("user", dict(answer="signal 11", got=90000), 1),
              ("user", dict(grew=9000), 1), ("user", dict(want=100000, got=100000), 1), ("user", dict(right=39), 1),
              ("user", dict(files=0, right=0), 1), ("user", dict(got=139996), 1), ("user", dict(answer="ended", got=9), 1),
              ("root", dict(by="signal 9"), 1), ("root", dict(by="status 1"), 1),
              ("root", dict(more="user: gives pid 1: out of memory: ended gives pid 3 of user 1000, which held 66000 KiB\n"), 1),
              ("root", dict(more="[    3.1] Out of memory: Killed process 40 (gives)\n"), 1), ("fits", dict(answer="ENOMEM", got=0), 1)]
    bad = 0
    for k, (scene, c, want) in enumerate(cases):
        rc, said = line(made(scene, **c), scene)
        if rc != want:
            bad += 1
            print(f"gives.py selftest FAIL: case {k} {scene} {c}: {said}")
    for scene in ROWS:
        whole = made(scene).splitlines()
        for i in range(len(whole)):
            if line("\n".join(whole[:i] + whole[i + 1:]), scene)[0] != 1:
                bad += 1
                print(f"gives.py selftest FAIL: {scene} without its line {i + 1}")
    print(f"gives.py selftest: {'FAIL' if bad else 'ok'} ({len(cases)} cases, and each line missing)")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    if len(sys.argv) != 3 or sys.argv[2] not in ROWS:
        sys.exit("usage: gives.py LOG user|root|fits | --selftest")
    rc, said = line(open(sys.argv[1], encoding="utf-8", errors="replace").read(), sys.argv[2])
    print(said)
    sys.exit(rc)
