#!/usr/bin/env python3
"""tests/mpx4-ready.d/room.py — the rows of user/net/room.c (pax#1111), read from one boot's serial log.

  room.py LOG LINUX-DIR [PART...]      as epollmany.py beside it, whose judge this is; with parts named, those rows alone
  room.py LOG LINUX-DIR --slow         the row R-STUCK of a kernel whose first choice does not end: the next is chosen after 2 s
  room.py --selftest

When root asks for memory and none is left, the ordinary program that holds the most is ended, and root gets what it
asked for. What a row wants is epollmany.py's list (Linux's lines, PAX's own, status 0, every frame back, nothing left),
and besides:
  - as many processes ended by SIGKILL as KILLED says, and no other end by a signal;
  - the kernel's line `user: … pid …: out of memory: ended …` once for each program of ENDED, in that order, with its user
    and what it held (the program's own few pages may come on top, up to SPARE KiB, and its page tables, 2 KiB for a MiB);
  - no line of the kernel's that ends one where a row wants none ended.
R-TIME (asked for by name) prints how long 900 MiB took and is not judged by it. The refusals the kernel names are not
listed: each part says which errno it was given.
"""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("epollmany_judge", os.path.join(HERE, "epollmany.py"))
J = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(J)

PARTS = "mmap brk fork exec touch cow kinds left most files two threads vfork late rootsafe suid own ordinary greedy huge stuck tell".split()
MAIN = tuple(("R-" + p.upper(), p) for p in PARTS)
TIME = (("R-TIME", "time"),)
LOW = "under 8 MiB left, "
HUNDRED = "; 100 MiB of user 1000 ended"
OWNS = "~own: " + LOW + "user 1000 starts root's program, which asks for 64 MiB: ok; "
J.PROGRAM = "room"
J.OWN = {
    "mmap": ["~mmap: " + LOW + "root asks for 64 MiB, once: ok" + HUNDRED],
    "brk": ["~brk: " + LOW + "root asks for 32 MiB of the break, once: ok" + HUNDRED],
    "fork": ["~fork: " + LOW + "root asks for a process, once: ok" + HUNDRED],
    "exec": ["~exec: " + LOW + "root starts a program: it ran as root" + HUNDRED, "~exec: " + LOW + "a user starts root's program: it ran as root" + HUNDRED],
    "touch": ["~touch: " + LOW + "root asks for 16 MiB a page at a time, once: ok" + HUNDRED],
    "cow": ["~cow: " + LOW + "root asks for its own copy of 16 MiB of a file, once: ok" + HUNDRED],
    "kinds": ["~kinds: %sroot asks for 200 %s, all: ok; 40 MiB of user 1000 ended" % (LOW, k) for k in ("pipes", "socket pairs with bytes in them", "/proc texts held open", "threads", "times 16 KiB of a file")],
    "left": ["~left: " + LOW + "root asks for 64 MiB: ok; 100 MiB of a program that had ended: status 5, 50 MiB of user 1001 lived"],
    "most": ["~most: " + LOW + "root asks for 64 MiB: ok; 100 MiB of user 1000 lived, 300 MiB of user 1001 ended, 200 MiB of user 1002 lived"],
    "files": ["~files: " + LOW + "root asks for 24 MiB: ok; 8 MiB of user 1000, with 80 of a file, lived, 40 MiB of user 1001 ended"],
    "two": ["~two: " + LOW + "root asks for 64 MiB: ok; 40 MiB of user 1000 ended, 30 MiB of user 1001 ended, 20 MiB of user 1002 lived"],
    "threads": ["~threads: " + LOW + "root asks for 64 MiB: ok" + HUNDRED + ", 50 MiB of user 1001 lived"],
    "vfork": ["~vfork: " + LOW + "root asks for 64 MiB: ok" + HUNDRED + ", 50 MiB of user 1001 lived", "~vfork: its child is gone", "~vfork: " + LOW + "root asks for 64 MiB: ENOMEM; 100 MiB of root lived"],
    "late": ["~late: " + LOW + "root asks for 64 MiB: ok" + HUNDRED + ", what computes beside it lived"],
    "rootsafe": ["~rootsafe: " + LOW + "root asks for 64 MiB: ENOMEM; 100 MiB of root lived, 200 MiB of root lived"],
    "suid": ["~suid: " + LOW + "root asks for 32 MiB: ok; 100 MiB of root's program of user 1000 lived, 50 MiB of user 1001 ended"],
    "own": [OWNS + "100 MiB of user 1000 ended, 300 MiB of user 1001 lived", OWNS + "100 MiB of user 1001 ended, 50 MiB of user 1002 lived",
            OWNS + "20 MiB of user 1000 ended, 100 MiB of user 1001 ended, 50 MiB of user 1002 lived"],
    "ordinary": ["~ordinary: " + LOW + "user 1001 asks for 64 MiB: ENOMEM; 100 MiB of user 1000 lived"],
    "greedy": ["~greedy: " + LOW + "a program of root's that holds %d MiB asks for 32: %s; %d MiB of user 1000 %s" % w for w in ((300, "ENOMEM", 200, "lived"), (200, "ok", 100, "ended"), (300, "ok", 400, "ended"))],
    "huge": ["~huge: " + LOW + "root asks for %s: ENOMEM; 100 MiB of user 1000 lived" % w for w in ("ten times what there is", "200 MiB")],
    "stuck": ["~stuck: " + LOW + "root asks for 32 MiB: ok" + HUNDRED + ", 60 MiB of user 1001 lived", "~stuck: root waited less than 1.5 s"],
    "tell": ["~tell: " + LOW + "root asks for 64 MiB: ok" + HUNDRED + ", 50 MiB of user 1001 lived", "~tell: its terminal shows the line, the other's nothing",
             "~tell: " + LOW + "root asks for 64 MiB: ok" + HUNDRED, "~tell: its terminal took no more, and root waited for no one"],
}
SLOW = ["~stuck: " + LOW + "root asks for 32 MiB: ok; 100 MiB of user 1000 lived, 60 MiB of user 1001 ended", "~stuck: root waited 2 s or a little more"]
# who is ended, in order: (user, MiB); the first of "slow" is named and does not end
ENDED = {
    "mmap": [(1000, 100)], "brk": [(1000, 100)], "fork": [(1000, 100)], "exec": [(1000, 100)] * 2, "touch": [(1000, 100)], "cow": [(1000, 100)],
    "kinds": [(1000, 40)] * 5, "most": [(1001, 300)], "files": [(1001, 40)], "two": [(1000, 40), (1001, 30)], "threads": [(1000, 100)], "vfork": [(1000, 100)], "late": [(1000, 100)],
    "suid": [(1001, 50)], "own": [(1000, 100), (1001, 100), (1000, 20), (1001, 100)], "greedy": [(1000, 100), (1000, 400)], "stuck": [(1000, 100)],
    "tell": [(1000, 100)] * 2, "time": [(1000, 900)],
}
# where root is refused, nobody is left to end and an end came before, so that the kernel says so again: how many times
NONE = {"vfork": 1}
SPARE = 3072
J.REFUSED = {}
J.KILLED = {p: len(v) for p, v in ENDED.items()}
J.KILLED["vfork"] = J.KILLED["late"] = 2  # the child in its memory too
J.ALSO = {p: re.compile(r".*, -(11|12|23|28|105)\Z") for p in PARTS + ["time"]}
TIMED = re.compile(r"~time: \d+ ms\Z")
J.MEASURED = {"time": lambda own: [] if len(own) == 2 and own[0] == "~time: " + LOW + "root asks for 64 MiB: ok; 900 MiB of user 1000 ended" and TIMED.match(own[1]) else ["PAX's own lines are %r" % own]}
SAID = re.compile(r"user: (\S+) pid (\d+): out of memory: (?:ended (\S+) pid (\d+) of user (\d+), which held (\d+) KiB|no ordinary program is left to end)\Z")


def report(text, linux, rows=MAIN, ended=ENDED):
    """[(row, part, reasons)]: the kernel's lines about who was ended are read here, the rest is J's."""
    blocks, J.ROWS = J.blocks(text), rows
    kept = "\n".join(l for l in text.split("\n") if not SAID.match(l))
    out = []
    for row, part, why in J.report(kept, linux):
        lines = blocks.get(part, ([], None))[0]
        said = [m for m in map(SAID.match, lines) if m and m[3]]
        want = ended.get(part, [])
        if lines and (len(said) != len(want) or any(m[3] != "room" or int(m[5]) != u or not 0 <= int(m[6]) - k * 1024 <= SPARE + 2 * k for m, (u, k) in zip(said, want))):
            why = why + ["the kernel named %s, not %s" % (["%s of user %s with %s KiB" % (m[3], m[5], m[6]) for m in said], ["user %d with %d MiB" % w for w in want])]
        none = sum(1 for m in map(SAID.match, lines) if m and not m[3])
        if lines and part in NONE and none != NONE[part]:
            why = why + ["the kernel said %d times that no ordinary program is left to end, not %d" % (none, NONE[part])]
        out.append((row, part, why))
    return out


def need():
    """Why kernel/makeroom's ROOT_NEED_FRAMES is less than twice the shipped password check's memory (scrypt: 128 * r * N
    octets, user/auth/pwhash.lu), if it is: `sudo` must be able to have it."""
    root = os.path.join(HERE, "..", "..")
    read = lambda *p: open(os.path.join(root, *p), encoding="utf-8").read()
    frames = re.search(r"pub const ROOT_NEED_FRAMES: u64 = (\d+)$", read("kernel", "makeroom", "makeroom.lu"), re.M)
    n, r = (re.search(r"const %s: int = (\d+)$" % k, read("user", "auth", "pwhash.lu"), re.M) for k in ("PW_N_LOG2", "PW_R"))
    if not (frames and n and r):
        return ["a constant is not where it was"]
    has, wants = int(frames[1]) * 4096, 2 * 128 * int(r[1]) * 2 ** int(n[1])
    return [] if has >= wants else ["%d bytes, not %d" % (has, wants)]


def made(parts, linux, slow=False, **bad):
    """A log of these commands, each as it should be but for `bad`: {part: {what: value}}."""
    out = []
    for k, p in enumerate(parts, 1):
        b, pid = bad.get(p, {}), 50 * k
        named = b.get("named", [(1000, 100), (1001, 60)] if slow else ENDED.get(p, []))
        killed = b.get("killed", 1 if slow else J.KILLED.get(p, 0))
        out += ["run %d: /bin/room %s" % (k, p), "user: exec pid %d cr3 0x1" % pid]
        out += ["user: room pid %d: out of memory: ended room pid %d of user %d, which held %d KiB" % (pid + 1, pid + 2 + i, u, m * 1024 + b.get("more", 420)) for i, (u, m) in enumerate(named)]
        out += ["user: room pid %d: out of memory: no ordinary program is left to end" % (pid + 1)] * b.get("none", NONE.get(p, 0))
        out += ["user: room pid %d killed: %s after 3 runs" % (pid + 2 + i, b.get("by", "SIGKILL")) for i in range(killed)]
        out += b.get("own", SLOW if slow else J.OWN.get(p, ["~time: " + LOW + "root asks for 64 MiB: ok; 900 MiB of user 1000 ended", "~time: 210 ms"]))
        out += b.get("plain", [l for l in linux[p].split("\n") if l and l[0] != "~"])
        out += ["user: room pid %d %s" % (pid, b.get("status", "exit_group 0 after 3 runs")), "user: frames free 5000 before, 4000 with 1 processes, %s after" % b.get("after", "5000"),
                "user: ready: epolls 0, registrations 0, eventfds 0; made 1 and 1"]
    return "\n".join(out + ["run: %d commands" % len(parts), "halt", ""])


def selftest():
    linux = {p: "%s: done\n" % p for p in PARTS + ["time"]}
    old = lambda p: {p: {"own": [re.sub(r": (ok|it ran as root); ", ": ENOMEM; ", l).replace("ended", "lived") for l in J.OWN[p]], "named": [], "killed": 0}}
    cases = [("all as it should be", {}, [])]
    cases += [("%s: root is refused" % p, old(p), ["R-" + p.upper()]) for p in PARTS if p in ENDED]
    cases += [("%s: one is ended" % p, {p: {"named": [(1000, 100)], "killed": 1}}, ["R-" + p.upper()]) for p in PARTS if p not in ENDED]
    say = lambda p, a, b: {"own": [l.replace(a, b) for l in J.OWN[p]]}
    cases += [("a call ran twice", {"mmap": say("mmap", "once", "not once")}, ["R-MMAP"]),
              ("another one was the largest", {"most": {"named": [(1002, 200)]}}, ["R-MOST"]),
              ("named, and not what it held", {"most": {"more": 9000}}, ["R-MOST"]), ("held less than it took", {"files": {"more": -1}}, ["R-FILES"]),
              ("ended and not named", {"two": {"named": [(1000, 40)]}}, ["R-TWO"]), ("three ended", {"two": {"killed": 3}}, ["R-TWO"]),
              ("the vfork child lives", {"vfork": {"killed": 1}}, ["R-VFORK"]), ("not told that nobody is left", {"vfork": {"none": 0}}, ["R-VFORK"]),
              ("told so where nothing asks for it", {"rootsafe": {"none": 1}}, []), ("ended by another signal", {"threads": {"by": "SIGTERM"}}, ["R-THREADS"]),
              ("in the other order", {"own": {"named": [(1000, 100), (1001, 100), (1001, 100), (1000, 20)]}}, ["R-OWN"]),
              ("no line on the terminal", {"tell": say("tell", "shows the line", "shows nothing")}, ["R-TELL"]),
              ("the line on the other terminal too", {"tell": say("tell", "other's nothing", "other's the line")}, ["R-TELL"]),
              ("it waited", {"stuck": say("stuck", "less than 1.5 s", "2 s or a little more")}, ["R-STUCK"]),
              ("a frame lost", {"fork": {"after": "4999"}}, ["R-FORK"]), ("a status that is not 0", {"cow": {"status": "exit_group 1 after 3 runs"}}, ["R-COW"]),
              ("a line differs", {"huge": {"plain": ["huge: gone"]}}, ["R-HUGE"])]
    bad = 0
    def held(name, got, want):
        if got != want:
            print("selftest FAIL: %s: red %s, not %s" % (name, got, want))
        return got != want
    red = lambda *a, **k: [row for row, _p, why in report(*a, **k) if why]
    for name, faults, want in cases:
        bad += held(name, red(made(PARTS, linux, **faults), linux), want)
    bad += held("the time", red(made(["time"], linux), linux, TIME), [])
    bad += held("the time, with the page tables of 900 MiB", red(made(["time"], linux, time={"more": 4008}), linux, TIME), [])
    bad += held("the time, 9 MiB too many", red(made(["time"], linux, time={"more": 9588}), linux, TIME), ["R-TIME"])
    bad += held("no time", red(made(["time"], linux, time={"own": []}), linux, TIME), ["R-TIME"])
    stuck, slow = (("R-STUCK", "stuck"),), dict(ENDED, stuck=[(1000, 100), (1001, 60)])
    was = J.OWN["stuck"]
    J.OWN["stuck"] = SLOW
    bad += held("the next is chosen after 2 s", red(made(["stuck"], linux, slow=True), linux, stuck, slow), [])
    bad += held("only the first is named", red(made(["stuck"], linux, slow=True, stuck={"named": [(1000, 100)]}), linux, stuck, slow), ["R-STUCK"])
    J.OWN["stuck"] = was
    bad += held("an empty log", red("", linux), [r for r, _p in MAIN])
    bad += held("what root may need is twice a password check", need(), [])
    print("room.py selftest: %s (%d cases)" % ("FAIL" if bad else "ok", len(cases) + 8))
    return 1 if bad else 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) < 2:
        print("usage: room.py LOG LINUX-DIR [PART...|--slow] | --selftest", file=sys.stderr)
        return 2
    rows, ended = tuple(r for r in MAIN + TIME if r[1] in argv[2:]) if argv[2:] else MAIN, ENDED
    if argv[2:] == ["--slow"]:
        rows, ended, J.OWN["stuck"] = (("R-STUCK", "stuck"),), dict(ENDED, stuck=[(1000, 100), (1001, 60)]), SLOW
    if not rows:
        print("room.py: no such part", file=sys.stderr)
        return 2
    linux = {}
    for _row, part in rows:
        p = os.path.join(argv[1], part + ".out")
        if os.path.exists(p):
            linux[part] = open(p, encoding="utf-8", errors="replace").read()
    text = open(argv[0], encoding="utf-8", errors="replace").read()
    red = 0
    for row, part, why in report(text, linux, rows, ended):
        red |= bool(why)
        print("%s %s: %s" % ("FAIL" if why else "PASS", row, "; ".join(why) if why else "`room %s`: root has its memory, and only who should be was ended; every frame back" % part))
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
