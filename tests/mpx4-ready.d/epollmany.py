#!/usr/bin/env python3
"""tests/mpx4-ready.d/epollmany.py — the rows of user/net/epollmany.c (pax#1092), read from one boot's serial log.

  epollmany.py LOG LINUX-DIR      LOG normalised (tools/lib.sh's serial_norm); LINUX-DIR holds PART.out, what the same
                                  binary printed on Linux for `epollmany PART`
  epollmany.py --selftest

Each part of the program is one line of the run list and one row. A row is green when, in its command's block:
  - the program's lines but those that start with `~` are Linux's, byte for byte, and its `~` lines are PAX's own answer
    (OWN);
  - its first process ended with status 0, and only the four processes `exit` kills were killed;
  - the refusals the kernel names are exactly the ones the part asks for (REFUSED);
  - every frame came back: `frames free A before, B with 1 processes, A after`;
  - its `user: ready:` line has as many epoll objects, registrations and eventfds as the line before it in the log (none
    before the first): what a command leaves behind is its own row's fault and no later one's.
One line a row, `PASS E-MANY: …` or `FAIL E-MANY: …` with every reason; exit 0 when all are green, 1 when one is not, 2 on
a usage error. A part whose command never ended is red by name.
"""
import os
import re
import sys

# The program, and (openmany.py) tests of PAX's own lines that hold numbers: {part: a function of the lines, its reasons}.
PROGRAM = "epollmany"
MEASURED = {}
ROWS = (("E-MANY", "many"), ("E-LIMIT", "limit"), ("E-REGS", "regs"), ("E-FORK", "fork"), ("E-REUSE", "reuse"),
        ("E-EXIT", "exit"), ("E-NOMEM", "nomem"), ("E-EVENTS", "events"), ("E-COUNT", "count"))
OWN = {
    "regs": ["~regs: one object took 256, the next: -ENOSPC"],
    "nomem": ["~nomem: 63 registrations; then with no frame left: epoll_create1 -ENOMEM; a 64th registration -ENOMEM",
              "~nomem: the memory given back: epoll_create1 ok; the 64th ok; 64 events"],
    "count": ["~count: /proc/pax-ready there; five objects, two registrations, three eventfds: +5, +2, +3",
              "~count: all closed: +0, +0, +0"],
}
REFUSED = {
    "regs": ["233: more registrations than an epoll object holds (256), -28"],
    "nomem": ["233: no frame for an epoll object or its registrations, -12"],
}
# The children `exit` ends with SIGKILL while they wait.
KILLED = {"exit": 4}
# mmap's own refusal, which `nomem` asks for on its way: named by kernel/vm, at most once or once a call.
ALSO = {"nomem": re.compile(r"9: out of frames, -12\Z")}


READY = re.compile(r"user: ready: epolls (\d+), registrations (\d+), eventfds (\d+); ")


def blocks(text):
    """{part: (its command's lines, the `user: ready:` counts before it)}, for each `run K: /bin/epollmany PART`."""
    out, part, last = {}, None, ("0", "0", "0")
    for line in text.split("\n"):
        m = re.match(r"run \d+: (.*)\Z", line)
        if m or re.match(r"run: \d+ commands\Z", line):
            w = m[1].split(" ") if m else []
            part = w[1] if len(w) == 2 and w[0] == "/bin/" + PROGRAM else None
            if part is not None:
                out[part] = ([], last)
            continue
        if part is not None:
            out[part][0].append(line)
        m = READY.match(line)
        if m:
            last = m.groups()
    return out


def judge(part, block, linux):
    """The reasons a part's row is red; [] when it is green."""
    why = []
    if block is None:
        return ["the command never began"]
    lines, before = block
    if linux is None:
        return ["no Linux output to hold it to"]
    first = next((i for i, l in enumerate(lines) if l.startswith("user: exec pid ")), None)
    if first is None:
        return ["the program never started"]
    said = [l for l in lines[first:] if l and not l.startswith("user: ")]
    plain, own = [l for l in said if not l.startswith("~")], [l for l in said if l.startswith("~")]
    want = [l for l in linux.split("\n") if l and not l.startswith("~")]
    if plain != want:
        i = next((k for k in range(max(len(plain), len(want))) if plain[k:k + 1] != want[k:k + 1]), 0)
        why.append("line %d is %r, on Linux %r" % (i + 1, (plain[i:i + 1] or ["nothing"])[0], (want[i:i + 1] or ["nothing"])[0]))
    if part in MEASURED:
        why += MEASURED[part](own)
    elif own != OWN.get(part, []):
        why.append("PAX's own lines are %r" % own)
    pid = lines[first].split(" ")[3]
    end = [l for l in lines if re.match(r"user: %s pid %s (exit_group \d+ after \d+ runs|killed: .*)\Z" % (PROGRAM, pid), l)]
    if len(end) != 1 or " exit_group 0 after " not in end[0]:
        why.append("its end: %r" % (end or "none"))
    killed = [l for l in lines if re.match(r"user: %s pid \d+ killed: " % PROGRAM, l)]
    if len(killed) != KILLED.get(part, 0) or any(" killed: SIGKILL" not in l for l in killed):
        why.append("%d processes killed, not %d: %r" % (len(killed), KILLED.get(part, 0), killed[:2]))
    if any(l.startswith("PANIC") for l in lines):
        why.append(next(l for l in lines if l.startswith("PANIC")))
    refused = [m[1] + ": " + m[2] for m in (re.match(r"user: %s pid \d+ syscall (\d+): refused: (.*)\Z" % PROGRAM, l) for l in lines) if m]
    # once a process for each of kernel/ready's; the parts that ask are one process each
    also = ALSO.get(part)
    refused = [r for r in refused if not (also and also.match(r))]
    # kernel/ready names a kind once a process: with no frame, the first call to meet it (epoll_create1 or epoll_ctl)
    if part == "nomem":
        refused = [re.sub(r"\A(291|233): ", "233: ", r) for r in refused]
    if refused != REFUSED.get(part, []):
        why.append("the kernel refused %r" % refused)
    fr = [m.groups() for m in (re.match(r"user: frames free (\d+) before, \d+ with (\d+) processes, (\d+) after\Z", l) for l in lines) if m]
    if len(fr) != 1:
        why.append("%d frames lines" % len(fr))
    elif fr[0][0] != fr[0][2] or fr[0][1] != "1":
        why.append("frames free %s before, %s after, %s processes" % (fr[0][0], fr[0][2], fr[0][1]))
    left = [m.groups() for m in map(READY.match, lines) if m]
    if left != [before]:
        why.append("epolls, registrations, eventfds after it: %r, before it %r" % (left or "no ready line", before))
    return why


def report(text, linux):
    """[(row, part, reasons)] of a whole log; `linux` maps a part to its output there."""
    b = blocks(text)
    return [(row, part, judge(part, b.get(part), linux.get(part))) for row, part in ROWS]


def selftest():
    linux = {p: "%s: a line\n%s: another\n~%s: Linux's own\n" % (p, p, p) for _r, p in ROWS}

    def command(k, p, plain=None, own=None, status="exit_group 0 after 3 runs", killed=None, refused=None, after="5000", left="0, registrations 0, eventfds 0", procs="1", more=()):
        return "\n".join(
            ["run %d: /bin/epollmany %s" % (k, p), "user: exec pid %d cr3 0x1" % (10 + k), "%s: a line" % p, *more]
            + ["user: epollmany pid %d syscall %s" % (10 + k, r.replace(": ", ": refused: ", 1)) for r in (REFUSED.get(p, []) if refused is None else refused)]
            + ["user: epollmany pid %d killed: SIGKILL after 1 runs" % (90 + i) for i in range(KILLED.get(p, 0) if killed is None else killed)]
            + (["%s: another" % p] if plain is None else plain) + (OWN.get(p, []) if own is None else own)
            + ["user: epollmany pid %d %s" % (10 + k, status), "user: frames free 5000 before, 4000 with %s processes, %s after" % (procs, after),
               "user: books: heap pages 0", "user: ready: epolls %s; made 1 and 1, added 1, forgotten 0; answers 1, refused 0" % left])

    def log(first="0, registrations 0, eventfds 0", **bad):
        out = ["run 1: /bin/epollprobe", "user: ready: epolls %s; made 1" % first]
        out += [command(k + 2, p, **bad.get(p, {})) for k, (_r, p) in enumerate(ROWS) if bad.get(p, {}) is not None]
        return "\n".join(out + ["run: 10 commands", "halt", ""])

    cases = [
        ("all as it should be", {}, []),
        ("a line differs", {"many": {"plain": ["many: refused"]}}, ["E-MANY"]),
        ("a line is missing", {"limit": {"plain": []}}, ["E-LIMIT"]),
        ("a line too many", {"fork": {"plain": ["fork: another", "fork: more"]}}, ["E-FORK"]),
        ("PAX's own answer differs", {"regs": {"own": ["~regs: one object took 257, the next: not asked"]}}, ["E-REGS"]),
        ("PAX's own lines absent", {"count": {"own": []}}, ["E-COUNT"]),
        ("a status that is not 0", {"reuse": {"status": "exit_group 1 after 3 runs"}}, ["E-REUSE"]),
        ("the program killed", {"reuse": {"status": "killed: page fault"}}, ["E-REUSE"]),
        ("a child of `exit` not killed", {"exit": {"killed": 3}}, ["E-EXIT"]),
        ("a child killed where none should be", {"many": {"killed": 1}}, ["E-MANY"]),
        ("a frame lost", {"exit": {"after": "4999"}}, ["E-EXIT"]),
        ("a frame too many", {"exit": {"after": "5001"}}, ["E-EXIT"]),
        ("a process left", {"exit": {"procs": "2"}}, ["E-EXIT"]),
        ("an object left by the last", {"count": {"left": "1, registrations 0, eventfds 0"}}, ["E-COUNT"]),
        ("a registration left by the last", {"count": {"left": "0, registrations 3, eventfds 0"}}, ["E-COUNT"]),
        ("an eventfd left, then gone: both changed it", {"events": {"left": "0, registrations 0, eventfds 1"}}, ["E-EVENTS", "E-COUNT"]),
        ("a program before them left something", {"first": "9, registrations 9, eventfds 9", "many": {"left": "9, registrations 9, eventfds 9"}}, ["E-LIMIT"]),
        ("a refusal nobody asked for", {"events": {"refused": ["291: more epoll objects than PAX has (16), -23"]}}, ["E-EVENTS"]),
        ("a refusal that did not come", {"nomem": {"refused": []}}, ["E-NOMEM"]),
        ("mmap's own refusals are no fault", {"nomem": {"refused": ["9: out of frames, -12", "291: no frame for an epoll object or its registrations, -12", "9: out of frames, -12"]}}, []),
        ("mmap's refusal elsewhere is", {"many": {"refused": ["9: out of frames, -12"]}}, ["E-MANY"]),
        ("a command that never began", {"nomem": None}, ["E-NOMEM"]),
        ("a panic", {"limit": {"more": ("PANIC frames: double free 0x1000",)}}, ["E-LIMIT"]),
        ("an object left stays another's fault later", {"exit": {"left": "3, registrations 3, eventfds 0"}, "nomem": {"left": "3, registrations 3, eventfds 0"},
                                                       "events": {"left": "3, registrations 3, eventfds 0"}, "count": {"left": "3, registrations 3, eventfds 0"}}, ["E-EXIT"]),
        ("two rows at once", {"many": {"plain": []}, "events": {"after": "1"}}, ["E-MANY", "E-EVENTS"]),
    ]
    bad = 0
    for name, faults, want in cases:
        got = [row for row, _p, why in report(log(**faults), linux) if why]
        if got != want:
            bad += 1
            print("selftest FAIL: %s: red %s, not %s" % (name, got, want))
    whole = log()
    if [row for row, _p, why in report(whole.replace("user: ready: epolls 0", "user: notready: 0"), linux) if why] != [r for r, _p in ROWS]:
        bad += 1
        print("selftest FAIL: a log without ready lines must be red")
    cut = whole[:whole.index("run 6: ")]
    got = [row for row, _p, why in report(cut, linux) if why]
    if got != [r for r, _p in ROWS[4:]]:
        bad += 1
        print("selftest FAIL: a log cut short: red %s" % got)
    if [row for row, _p, why in report(whole, {}) if why] != [r for r, _p in ROWS]:
        bad += 1
        print("selftest FAIL: no Linux output must be red")
    print("epollmany.py selftest: %s (%d cases)" % ("FAIL" if bad else "ok", len(cases) + 3))
    return 1 if bad else 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) != 2:
        print("usage: epollmany.py LOG LINUX-DIR | --selftest", file=sys.stderr)
        return 2
    linux = {}
    for _row, part in ROWS:
        p = os.path.join(argv[1], part + ".out")
        if os.path.exists(p):
            linux[part] = open(p, encoding="utf-8", errors="replace").read()
    red = 0
    for row, part, why in report(open(argv[0], encoding="utf-8", errors="replace").read(), linux):
        red |= bool(why)
        print("%s %s: %s" % ("FAIL" if why else "PASS", row, "; ".join(why) if why else "`%s %s` as on Linux, every frame back, nothing left" % (PROGRAM, part)))
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
