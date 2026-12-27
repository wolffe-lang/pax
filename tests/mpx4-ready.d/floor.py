#!/usr/bin/env python3
"""tests/mpx4-ready.d/floor.py — the rows of user/net/floor.c (pax#1103), read from one boot's serial log.

  floor.py LOG LINUX-DIR [PART...]      as epollmany.py beside it, whose judge this is; with parts named, those rows alone
  floor.py --selftest

An ordinary user is refused each kind of memory with the last 8 MiB left, and root is not. What a row wants is
epollmany.py's list (Linux's lines, PAX's own, status 0, every frame back, nothing left), and besides:
  F-TOUCH  one process ended by its page fault, and the kernel's line `out of memory: the last 8 MiB are root's` once for
           each of the two processes that touched past the floor
  F-COW    that line once
  F-FORK   ENOMEM or EAGAIN, as the first thing that found no memory answers
  F-CROWD  what the kernel held at the most and how many calls there were is printed: the program judges it by the processors
  F-COST, F-CALL   (asked for by name) their times are printed and not judged
The refusals the kernel names are not listed: each part says which errno it was given.
"""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("epollmany_judge", os.path.join(HERE, "epollmany.py"))
J = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(J)

PARTS = "mmap brk touch cow fork thread pipe proc file both root gaveup vfork suid args execs crowd rootend".split()
MAIN = tuple(("F-" + p.upper(), p) for p in PARTS)
COST = (("F-COST", "cost"), ("F-CALL", "call"))
AT = "the last 8 MiB left; ended 0"
J.PROGRAM = "floor"
J.OWN = {
    "mmap": ["~mmap: anonymous memory: refused with ENOMEM, " + AT],
    "brk": ["~brk: the break: refused with ENOMEM, " + AT],
    "touch": ["~touch: with a handler: signal 11, " + AT, "~touch: with none: ended by signal 11"],
    "cow": ["~cow: the file: ok; signal 7, " + AT],
    "thread": ["~thread: threads: refused with EAGAIN, " + AT],
    "pipe": ["~pipe: pipes: refused with ENFILE, " + AT, "~pipe: bytes in socket pairs: refused with ENOBUFS, " + AT],
    "proc": ["~proc: /proc texts held open: refused with ENOMEM, " + AT],
    "file": ["~file: a user is refused with ENOSPC, " + AT + "; root writes on: ok"],
    "both": ["~both: 2 of 2 took some, refused with ENOMEM, " + AT + " and 0"],
    "root": ["~root: under 8 MiB left: memory ok, the break ok, a first touch ok, a process ok, a pipe ok, a /proc text ok; ended 0"],
    "gaveup": ["~gaveup: mapped as root ok, then as a user: its bytes there, its stack ok, one page more refused with ENOMEM; ended 0"],
    "vfork": ["~vfork: the child, a user, is refused with ENOMEM and ends 3; its parent, root: ok"],
    "suid": ["~suid: made; root's set-user-ID program: it ran as root; another: ENOMEM"],
    "args": ["~args: made; under 8 MiB left, a user starts root's program with 16384 bytes of arguments: it ran as root, with 16385: ENOMEM; root starts it with 100000: it ran as root; a user with memory to spare: it ran as root"],
    "execs": ["~execs: made; 200 rounds alike: an ordinary program ENOMEM; one that would run as root: a bad pointer EFAULT, a long string ENOMEM, no program ENOEXEC; no file ENOENT; ended 0; as much memory after"],
    "rootend": ["~rootend: root is refused with ENOMEM; a program then uses 512 KiB of its stack: ok, ended 0; given back: ok"],
}
def crowd(own):
    want = "~crowd: made; 32 of 32 processes, enough calls: never more held than the processors' share; as much memory after"
    return [] if len(own) == 2 and own[0] == want and re.match(r"~crowd: [1-9]\d* processors, [1-9]\d* calls, \d+ KiB at the most, -?\d+ KiB after\Z", own[1]) else ["PAX's own lines are %r" % own]


J.MEASURED = {
    "crowd": crowd,
    "fork": lambda own: [] if len(own) == 1 and re.match(r"~fork: processes: refused with (ENOMEM|EAGAIN), " + AT + r"\Z", own[0]) else ["PAX's own lines are %r" % own],
    "cost": lambda own: [] if len(own) == 1 and re.match(r"~cost: as a user, ns: a first touch [1-9]\d*, 64 MiB [1-9]\d*, a fork [1-9]\d*, a program [1-9]\d*\Z", own[0]) else ["PAX's own lines are %r" % own],
    "call": lambda own: [] if len(own) == 1 and re.match(r"~call: as a user, ns: getppid [1-9]\d*\Z", own[0]) else ["PAX's own lines are %r" % own],
}
J.REFUSED, J.KILLED = {}, {}
J.ALSO = {p: re.compile(r".*, -(11|12|23|28|105)\Z") for p in PARTS}
FAULT = re.compile(r"user: floor pid \d+ killed: (?!SIGKILL).* vector 14 ")
SAID = re.compile(r"user: floor pid (\d+): out of memory: the last 8 MiB are root's\Z")
FAULTS, SAYS = {"touch": 1}, {"touch": 2, "cow": 1}


# the lines that hold a measurement, as they should be (the self-test's)
GOOD = {"crowd": ["~crowd: made; 32 of 32 processes, enough calls: never more held than the processors' share; as much memory after", "~crowd: 4 processors, 9000 calls, 12 KiB at the most, 0 KiB after"], "fork": ["~fork: processes: refused with ENOMEM, " + AT], "cost": ["~cost: as a user, ns: a first touch 900, 64 MiB 9000000, a fork 90000, a program 400000"], "call": ["~call: as a user, ns: getppid 140"]}


def report(text, linux, rows=MAIN):
    """[(row, part, reasons)]: the kernel's lines about a touch past the floor are taken out and counted here, the rest is J's."""
    blocks, J.ROWS = J.blocks(text), rows
    kept = "\n".join(l for l in text.split("\n") if not FAULT.match(l))
    out = []
    for row, part, why in J.report(kept, linux):
        lines = blocks.get(part, ([], None))[0]
        faults, said = [l for l in lines if FAULT.match(l)], [m[1] for m in map(SAID.match, lines) if m]
        if lines and len(faults) != FAULTS.get(part, 0):
            why = why + ["%d processes ended by a page fault, not %d: %r" % (len(faults), FAULTS.get(part, 0), faults[:2])]
        if lines and (len(said) != SAYS.get(part, 0) or len(set(said)) != len(said)):
            why = why + ["the kernel said %d times that the last memory is root's, not once for each of %d" % (len(said), SAYS.get(part, 0))]
        out.append((row, part, why))
    return out


def made(parts, linux, **bad):
    """A log of these commands, each as it should be but for `bad`: {part: {what: value}}."""
    good = GOOD
    out = []
    for k, p in enumerate(parts, 1):
        b, pid = bad.get(p, {}), 50 * k
        out += ["run %d: /bin/floor %s" % (k, p), "user: exec pid %d cr3 0x1" % pid]
        out += b.get("plain", [l for l in linux[p].split("\n") if l and l[0] != "~"]) + b.get("own", J.OWN.get(p, good.get(p, [])))
        out += ["user: floor pid %d syscall 9: refused: out of frames, -12" % (pid + 1)] * (p in ("mmap", "both"))
        out += ["user: floor pid %d: out of memory: the last 8 MiB are root's" % (pid + 1 + (0 if b.get("same") else i)) for i in range(b.get("says", SAYS.get(p, 0)))]
        out += ["user: floor pid %d killed: page fault vector 14 error 0x6 rip 0x401000 cr2 0x7000 after 3 runs" % (pid + 2)] * b.get("faults", FAULTS.get(p, 0))
        out += ["user: floor pid %d %s" % (pid, b.get("status", "exit_group 0 after 3 runs")), "user: frames free 5000 before, 4000 with 1 processes, %s after" % b.get("after", "5000"),
                "user: ready: epolls 0, registrations 0, eventfds 0; made 1 and 1"]
    return "\n".join(out + ["run: %d commands" % len(parts), "halt", ""])


def selftest():
    linux = {p: "%s: done\n" % p for p in PARTS + ["cost", "call"]}
    gone = lambda p: {p: {"own": [l.replace("the last 8 MiB left", "12 KiB left") for l in J.OWN[p]]}}
    cases = [("all as it should be", {}, []), ("EAGAIN from fork", {"fork": {"own": ["~fork: processes: refused with EAGAIN, " + AT]}}, [])]
    cases += [("%s down to nothing" % p, gone(p), ["F-" + p.upper()]) for p in "mmap brk touch cow thread pipe proc file both".split()]
    cases += [("fork down to nothing", {"fork": {"own": ["~fork: processes: refused with ENOMEM, 40 KiB left; ended 0"]}}, ["F-FORK"]),
              ("root refused a pipe", {"root": {"own": [J.OWN["root"][0].replace("a pipe ok", "a pipe ENFILE")]}}, ["F-ROOT"]),
              ("root cannot write on", {"file": {"own": [J.OWN["file"][0].replace("on: ok", "on: ENOSPC")]}}, ["F-FILE"]),
              ("one that gave root up still takes", {"gaveup": {"own": [J.OWN["gaveup"][0].replace("with ENOMEM", "with nothing")]}}, ["F-GAVEUP"]),
              ("the parent of a vfork refused", {"vfork": {"own": [J.OWN["vfork"][0].replace("root: ok", "root: ENOMEM")]}}, ["F-VFORK"]),
              ("sudo cannot start", {"suid": {"own": [J.OWN["suid"][0].replace("it ran as root", "ENOMEM")]}}, ["F-SUID"]),
              ("a user's program starts", {"suid": {"own": [J.OWN["suid"][0].replace("another: ENOMEM", "another: it ran")]}}, ["F-SUID"]),
              ("a byte more starts too", {"args": {"own": [J.OWN["args"][0].replace("16385: ENOMEM", "16385: it ran as root")]}}, ["F-ARGS"]),
              ("16 KiB do not start", {"args": {"own": [J.OWN["args"][0].replace("arguments: it ran as root", "arguments: ENOMEM")]}}, ["F-ARGS"]),
              ("root's own start is held to it", {"args": {"own": [J.OWN["args"][0].replace("100000: it ran as root", "100000: ENOMEM")]}}, ["F-ARGS"]),
              ("a call kept a page", {"execs": {"own": [J.OWN["execs"][0].replace("as much memory after", "5000 KiB before, 4200 after")]}}, ["F-EXECS"]),
              ("another errno the second time", {"execs": {"own": [J.OWN["execs"][0].replace("rounds alike", "rounds not alike")]}}, ["F-EXECS"]),
              ("a crowd held more", {"crowd": {"own": ["~crowd: made; 32 of 32 processes, enough calls: too much held; as much memory after", "~crowd: 4 processors, 9000 calls, 640 KiB at the most, 0 KiB after"]}}, ["F-CROWD"]),
              ("a promise broken", {"rootend": {"own": [J.OWN["rootend"][0].replace("stack: ok, ended 0", "stack: not so, ended 1011")]}}, ["F-ROOTEND"]),
              ("the kernel said nothing", {"touch": {"says": 0}}, ["F-TOUCH"]), ("said twice for one process", {"touch": {"same": True}}, ["F-TOUCH"]),
              ("said where nobody touched", {"mmap": {"says": 1}}, ["F-MMAP"]), ("nobody ended by the fault", {"touch": {"faults": 0}}, ["F-TOUCH"]),
              ("one ended by a fault elsewhere", {"brk": {"faults": 1}}, ["F-BRK"]), ("a frame lost", {"pipe": {"after": "4999"}}, ["F-PIPE"]),
              ("a line differs", {"proc": {"plain": ["proc: gone"]}}, ["F-PROC"]), ("a status that is not 0", {"cow": {"status": "exit_group 1 after 3 runs"}}, ["F-COW"])]
    bad = 0
    for name, faults, want in cases:
        got = [row for row, _p, why in report(made(PARTS, linux, **faults), linux) if why]
        if got != want:
            bad += 1
            print("selftest FAIL: %s: red %s, not %s" % (name, got, want))
    for name, faults, want in (("the times", {}, []), ("no times", {"cost": {"own": []}}, ["F-COST"]), ("no time of a call", {"call": {"own": ["~call: as a user, ns: getppid 0"]}}, ["F-CALL"])):
        got = [row for row, _p, why in report(made(["cost", "call"], linux, **faults), linux, COST) if why]
        if got != want:
            bad += 1
            print("selftest FAIL: %s: red %s, not %s" % (name, got, want))
    if [r for r, _p, why in report("", linux) if why] != [r for r, _p in MAIN]:
        bad += 1
        print("selftest FAIL: an empty log must be red")
    print("floor.py selftest: %s (%d cases)" % ("FAIL" if bad else "ok", len(cases) + 4))
    return 1 if bad else 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) < 2:
        print("usage: floor.py LOG LINUX-DIR [PART...] | --selftest", file=sys.stderr)
        return 2
    rows = tuple(r for r in MAIN + COST if r[1] in argv[2:]) if argv[2:] else MAIN
    linux = {}
    for _row, part in rows:
        p = os.path.join(argv[1], part + ".out")
        if os.path.exists(p):
            linux[part] = open(p, encoding="utf-8", errors="replace").read()
    text = open(argv[0], encoding="utf-8", errors="replace").read()
    red = 0
    for row, part, why in report(text, linux, rows):
        red |= bool(why)
        print("%s %s: %s" % ("FAIL" if why else "PASS", row, "; ".join(why) if why else "`floor %s`: a user stops at the last 8 MiB, root does not, every frame back" % part))
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
