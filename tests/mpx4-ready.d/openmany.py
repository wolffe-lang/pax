#!/usr/bin/env python3
"""tests/mpx4-ready.d/openmany.py — the rows of user/net/openmany.c (pax#1102), read from one boot's serial log.

  openmany.py LOG LINUX-DIR [PART...]      as epollmany.py beside it, whose judge this is: PART.out is what the same
                                           binary printed on Linux; with parts named, those rows alone
  openmany.py --selftest

What a row wants is epollmany.py's list: Linux's lines, PAX's own lines, status 0, the refusals asked for, every frame
back, nothing left. Lines that hold a measurement are held to a bound here:
  O-COST   with 20,000 open files held, an open and close, a program started and a flock take at most twice their time
           with none held
  O-EDGE   a file nobody else has open, opened and closed with 0 to 40 pipes open: the slowest takes at most 1.5
           times the median of them all, read again up to five times before it is believed
  O-HOLD   a file with 20,000 openers: the rename under 20 ms, the unlink under 1 ms
  O-MOST   (asked for by name, in a boot of its own) the same with every opener one user can make, at least 500,000:
           the figures are printed and not judged
"""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("epollmany_judge", os.path.join(HERE, "epollmany.py"))
J = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(J)

UNLIMITED = 9223372036854775807  # file-nr's third number: no count (what Linux prints there, measured)


def cost(own):
    m = re.match(r"~cost: 20000 held; hundredths of the time with none: open and close (\d+), a program (\d+), flock (\d+)\Z", own[0]) if len(own) == 2 else None
    if not m or not re.match(r"~cost: with none, ns: open and close \d+, a program \d+, flock \d+\Z", own[1]):
        return ["PAX's own lines are %r" % own]
    return ["%s takes %.2f times as long" % (n, int(v) / 100) for n, v in zip(("an open and close", "a program", "a flock"), m.groups()) if int(v) > 200]


def edge(own):
    m = re.match(r"~edge: up to 40 pipes open, opened (\d+) of (\d+): ns with none [1-9]\d*, median ([1-9]\d*), slowest (\d+) with (\d+), taken again (\d) times\Z", own[0]) if len(own) == 1 else None
    if not m or m[1] != m[2] or int(m[2]) != 450 * (41 + int(m[6])):
        return ["PAX's own lines are %r" % own]
    return ["with %s pipes open it takes %s ns, the median is %s, and it was taken again %s times" % (m[5], m[4], m[3], m[6])] if 2 * int(m[4]) > 3 * int(m[3]) else []


def one_file(part, least, bounds):
    def test(own):
        m = re.match(r"~%s: (\d+) openers in (\d+) processes; renamed ok, removed ok, its link right 2 of 2; (\d+) ended 0\Z" % part, own[0]) if len(own) == 2 else None
        t = re.match(r"~%s: us: rename (\d+), unlink (\d+)\Z" % part, own[1]) if m else None
        if not t:
            return ["PAX's own lines are %r" % own]
        why = [] if int(m[1]) >= least and m[2] == m[3] else ["%s openers, %s of %s processes ended 0" % (m[1], m[3], m[2])]
        if bounds:
            why += ["the %s took %s us, over %d" % (n, v, b) for n, v, b in zip(("rename", "unlink"), t.groups(), bounds) if int(v) > b]
        return why
    return test


J.PROGRAM = "openmany"
MAIN = (("O-MANY", "many"), ("O-KINDS", "kinds"), ("O-EXEC", "exec"), ("O-EVENTS", "events"), ("O-WRITER", "writer"),
        ("O-LOCK", "lock"), ("O-NAMES", "names"), ("O-STALE", "stale"), ("O-NOMEM", "nomem"), ("O-RESERVE", "reserve"),
        ("O-COST", "cost"), ("O-EDGE", "edge"), ("O-HOLD", "hold"), ("O-COUNT", "count"))
MOST = (("O-MOST", "most"),)
J.OWN = {
    "names": ["~names: removed with one opener: 1, opened again by its link: 1 and 1", "~names: as moved 300, others as they were 20", "~names: as removed 300, others as they were 20"],
    "nomem": ["~nomem: no memory left: open -ENOMEM, eventfd -ENOMEM, execve -ENOMEM",
              "~nomem: given back: open ok, eventfd ok, a program: it ran"],
    "reserve": ["~reserve: under 8 MiB left: user 1000: a file ENOMEM, an epoll object ENOMEM; root: ok, ok"],
    "count": ["~count: a file opened 100 times: file-nr +100, open-files +100, open-nodes +0",
              "~count: closed: +0, +0, +0; the most there can be: %d" % UNLIMITED],
}
J.MEASURED = {"cost": cost, "edge": edge, "hold": one_file("hold", 20000, (20000, 1000)), "most": one_file("most", 500000, None)}
J.REFUSED = {}
J.KILLED = {"lock": 1}
# with no memory, mmap and execve name their own refusals (kernel/vm's, kernel/process's), as often as they are asked
J.ALSO = {"nomem": re.compile(r"(9|59): .*, -12\Z"), "reserve": re.compile(r"(9|291): .*, -12\Z")}


def report(text, linux, rows=MAIN):
    J.ROWS = rows
    return J.report(text, linux)


def made(parts, linux, **bad):
    """A log of these commands, each as it should be but for `bad`: {part: {what: value}}."""
    good = {"cost": ["~cost: 20000 held; hundredths of the time with none: open and close 104, a program 99, flock 200", "~cost: with none, ns: open and close 900, a program 400000, flock 300"],
            "edge": ["~edge: up to 40 pipes open, opened 18450 of 18450: ns with none 1000, median 1200, slowest 1800 with 31, taken again 0 times"],
            "hold": ["~hold: 20000 openers in 20 processes; renamed ok, removed ok, its link right 2 of 2; 20 ended 0", "~hold: us: rename 2000, unlink 12"],
            "most": ["~most: 520000 openers in 511 processes; renamed ok, removed ok, its link right 2 of 2; 511 ended 0", "~most: us: rename 60000, unlink 15"]}
    out = []
    for k, p in enumerate(parts, 1):
        b = bad.get(p, {})
        pid = 50 * k
        out += ["run %d: /bin/openmany %s" % (k, p), "user: exec pid %d cr3 0x1" % pid]
        out += b.get("plain", [l for l in linux[p].split("\n") if l and l[0] != "~"]) + b.get("own", J.OWN.get(p, good.get(p, [])))
        out += ["user: openmany pid %d syscall %s" % (pid, r) for r in b.get("refused", [])]
        out += ["user: openmany pid %d killed: SIGKILL after 1 runs" % (pid + 1)] * b.get("killed", J.KILLED.get(p, 0))
        out += ["user: openmany pid %d %s" % (pid, b.get("status", "exit_group 0 after 3 runs")), "user: frames free 5000 before, 4000 with 1 processes, %s after" % b.get("after", "5000"),
                "user: ready: epolls 0, registrations 0, eventfds 0; made 1 and 1"]
    return "\n".join(out + ["run: %d commands" % len(parts), "halt", ""])


def selftest():
    parts = [p for _r, p in MAIN]
    linux = {p: "%s: a line\n%s: another\n" % (p, p) for p in parts + ["most"]}
    cases = [("all as it should be", {}, []), ("a line differs", {"many": {"plain": ["many: a line"]}}, ["O-MANY"]),
             ("the openers' links not followed", {"names": {"own": [J.OWN["names"][0], "~names: as moved 1, others as they were 20", J.OWN["names"][2]]}}, ["O-NAMES"]),
             ("ENFILE where memory is short", {"nomem": {"own": [J.OWN["nomem"][0].replace("open -ENOMEM", "open -ENFILE"), J.OWN["nomem"][1]]}}, ["O-NOMEM"]),
             ("a user not refused", {"reserve": {"own": ["~reserve: under 8 MiB left: user 1000: a file ok, an epoll object ENOMEM; root: ok, ok"]}}, ["O-RESERVE"]),
             ("a user's epoll object not refused", {"reserve": {"own": ["~reserve: under 8 MiB left: user 1000: a file ENOMEM, an epoll object ok; root: ok, ok"]}}, ["O-RESERVE"]),
             ("root refused", {"reserve": {"own": ["~reserve: under 8 MiB left: user 1000: a file ENOMEM, an epoll object ENOMEM; root: ENOMEM, ok"]}}, ["O-RESERVE"]),
             ("an open 2.01 times as long", {"cost": {"own": ["~cost: 20000 held; hundredths of the time with none: open and close 201, a program 99, flock 100", "~cost: with none, ns: open and close 900, a program 400000, flock 300"]}}, ["O-COST"]),
             ("fewer held than asked", {"cost": {"own": ["~cost: 2000 held; hundredths of the time with none: open and close 100, a program 99, flock 100", "~cost: with none, ns: open and close 900, a program 400000, flock 300"]}}, ["O-COST"]),
             ("a cost with no lines", {"cost": {"own": []}}, ["O-COST"]),
             ("one place slower, five times over", {"edge": {"own": ["~edge: up to 40 pipes open, opened 20700 of 20700: ns with none 1000, median 1200, slowest 1801 with 31, taken again 5 times"]}}, ["O-EDGE"]),
             ("one place slow once", {"edge": {"own": ["~edge: up to 40 pipes open, opened 18900 of 18900: ns with none 1000, median 1200, slowest 1300 with 6, taken again 1 times"]}}, []),
             ("the file not there", {"edge": {"own": ["~edge: up to 40 pipes open, opened 0 of 18450: ns with none 1000, median 1200, slowest 1300 with 3, taken again 0 times"]}}, ["O-EDGE"]),
             ("a long unlink", {"hold": {"own": ["~hold: 20000 openers in 20 processes; renamed ok, removed ok, its link right 2 of 2; 20 ended 0", "~hold: us: rename 2000, unlink 1001"]}}, ["O-HOLD"]),
             ("a rename as slow as one was", {"hold": {"own": ["~hold: 20000 openers in 20 processes; renamed ok, removed ok, its link right 2 of 2; 20 ended 0", "~hold: us: rename 10257, unlink 15"]}}, []),
             ("a long rename", {"hold": {"own": ["~hold: 20000 openers in 20 processes; renamed ok, removed ok, its link right 2 of 2; 20 ended 0", "~hold: us: rename 20001, unlink 15"]}}, ["O-HOLD"]),
             ("a holder that failed", {"hold": {"own": ["~hold: 20000 openers in 20 processes; renamed ok, removed ok, its link right 2 of 2; 19 ended 0", "~hold: us: rename 2000, unlink 10"]}}, ["O-HOLD"]),
             ("a count left up", {"count": {"own": [J.OWN["count"][0], J.OWN["count"][1].replace("+0, +0, +0", "+0, +0, +1")]}}, ["O-COUNT"]),
             ("the lock's holder not killed", {"lock": {"killed": 0}}, ["O-LOCK"]), ("a frame lost", {"stale": {"after": "4999"}}, ["O-STALE"]),
             ("mmap's own refusal", {"nomem": {"refused": ["9: refused: out of frames, -12", "59: refused: out of frames, -12"]}}, []),
             ("a refusal nobody asked for", {"kinds": {"refused": ["2: refused: something, -23"]}}, ["O-KINDS"]),
             ("a status that is not 0", {"exec": {"status": "exit_group 1 after 3 runs"}}, ["O-EXEC"])]
    bad = 0
    for name, faults, want in cases:
        got = [row for row, _p, why in report(made(parts, linux, **faults), linux) if why]
        if got != want:
            bad += 1
            print("selftest FAIL: %s: red %s, not %s" % (name, got, want))
    for name, faults, want in (("most", {}, []), ("too few for most", {"most": {"own": ["~most: 2000 openers in 511 processes; renamed ok, removed ok, its link right 2 of 2; 511 ended 0", "~most: us: rename 9, unlink 9"]}}, ["O-MOST"])):
        got = [row for row, _p, why in report(made(["most"], linux, **faults), linux, MOST) if why]
        if got != want:
            bad += 1
            print("selftest FAIL: %s: red %s, not %s" % (name, got, want))
    if [r for r, _p, why in report("", linux) if why] != [r for r, _p in MAIN]:
        bad += 1
        print("selftest FAIL: an empty log must be red")
    print("openmany.py selftest: %s (%d cases)" % ("FAIL" if bad else "ok", len(cases) + 3))
    return 1 if bad else 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) < 2:
        print("usage: openmany.py LOG LINUX-DIR [PART...] | --selftest", file=sys.stderr)
        return 2
    rows = tuple(r for r in MAIN + MOST if r[1] in argv[2:]) if argv[2:] else MAIN
    linux = {}
    for _row, part in rows:
        p = os.path.join(argv[1], part + ".out")
        if os.path.exists(p):
            linux[part] = open(p, encoding="utf-8", errors="replace").read()
    text = open(argv[0], encoding="utf-8", errors="replace").read()
    red = 0
    for row, part, why in report(text, linux, rows):
        red |= bool(why)
        print("%s %s: %s" % ("FAIL" if why else "PASS", row, "; ".join(why) if why else "`openmany %s` as on Linux, every frame back, nothing left" % part))
    for line in text.split("\n"):
        if re.match(r"~(cost|hold|most): ", line):
            print("  measured: " + line[1:])
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
