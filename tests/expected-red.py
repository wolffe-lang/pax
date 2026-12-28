#!/usr/bin/env python3
"""tests/expected-red.py — expected-red rows, each tied to an open issue: the one table for every suite of PAX's tests,
and the judge each suite's rows go through.

A row listed here is red by design while its issue is open. The suite passes while the row fails exactly as
predicted, and fails loudly when the row turns green, when the row's stated precondition is missing, or when it is
red in a way its entry does not predict. Nothing else is excused: a row not listed is judged as written.

An entry (`Entry`) names:
  suite         the suite that runs the row (its name under tests/)
  row           the row, exactly as the suite names it (without its leg: every leg of it is listed)
  issue         the open issue it waits on (a number of this repository)
  prediction    what its red shows, in words, and `red`, the same as a test of the row's facts
  precondition  what must hold for the row to say anything, in words, and `pre`, the same as a test
A suite gives the judge its own row's facts (a dict of named numbers) and prints the verdict as its row line:
XRED (red as predicted: not a failure of the suite), PASS or FAIL.

When the issue closes, the entry must go and the row be made to want green: the plan job's `--check-issues` fails
while any entry names a closed issue, and the row's own green fails its suite. An entry naming a pull request fails
too, open or merged: the issue API answers for one as an issue. An issue the service does not answer
(5 tries over 30 s, 60 s in all) fails the plan with a line of its own that says so and that the job may be rerun.

  tests/expected-red.py --check           the table well formed: each entry whole, no row listed twice
  tests/expected-red.py --check-issues    the same, and each entry's issue open (gh api, GH_TOKEN, GITHUB_REPOSITORY)
  tests/expected-red.py --list            one line an entry
  tests/expected-red.py --judge SUITE ROW 0|1 [NAME=NUMBER...]
                                          a row's verdict, for a suite that is a shell script: whether the row held as
                                          written, and its facts; prints `WORD WHY`, exit 0 for PASS and XRED, 1 for FAIL

A suite's driver loads it by path (importlib; the name has a hyphen) and calls judge(suite, row, ok, facts).
"""
import collections
import json
import os
import subprocess
import sys
import time

Entry = collections.namedtuple("Entry", "suite row issue prediction red precondition pre")

SHORT = "files were refused with the file system below its limit: memory was gone, not the limit reached"


def short_of_memory(f):
    return f["at-reserve"] + f["above"] >= 1


TABLE = (
    # pax#957: a call that may wait for a disk off the kernel lock does so for 256 spins of 4,000,000 TSC cycles at
    # most (284 ms at 3.61 GHz); past that it waits for the rest holding the lock, a writer through `victim`, which
    # finishes the disk's chain, metadata writes and FLUSHes. The hold build (tests/mpx6-ext2-cache.d/flush-hold.py)
    # holds each FLUSH 1,000 ms, past the budget on any host whose TSC runs above 1.024 GHz, so the wait happens on
    # every host (measured: 31 waits, 20 in victim's drain, 11.9 s under the lock, the same on three boots).
    Entry("mpx6-ext2-cache", "FLUSH-HOLD-klockhold", 957,
          "at least 2 FLUSHes awaited under the kernel lock, at least 2 of the waits in victim's drain and at least "
          "1,000,000 us under the lock",
          lambda f: f["flush"] >= 2 and f["victim"] >= 2 and f["under-us"] >= 1000000,
          "the hold build in effect: at least 2 FLUSHes released 64 ms or more after their hand-over",
          lambda f: f["held"] >= 2),
    # pax#1150: the soak holds 120 MiB of its own and fills the memory's file system, then asks for 64 KiB more of its
    # own. Files in memory may take half of what was free at boot, and with those 120 MiB that is more than the 256 MiB
    # guest has: files take what is left (root's to the last frame, a user's to root's last 8 MiB) and the program is
    # refused. Linux's side has a file system of 64 MiB, a size that PAX cannot set yet.
    *(Entry("mpx3-tree", f"T1 {s}", 1150,
            "one line differs from Linux's, and it says that the program had no 64 KiB more",
            lambda f: f["differ"] == 1 and f["missing"] == 1 and f["own"] == 0 and f["status-same"] == 1,
            SHORT, short_of_memory) for s in ("soak", "soak-user")),
    *(Entry("mpx3-tree", f"T3 {s}", 1150,
            "one refusal, that mmap for want of frames, and nothing else",
            lambda f: f["short"] == 1 and f["refused"] == 1 and f["killed"] == 0 and f["enosys-same"] == 1,
            SHORT, short_of_memory) for s in ("soak", "soak-user")),
    Entry("mpx3-tree", "T5 soak-user", 1150,
          "a user's files stop above the 8 MiB by what is promised to stacks, so no line shows the machine at them",
          lambda f: f["flat"] == 1 and f["at-cap"] >= 1 and f["at-reserve"] == 0 and f["above"] == 1,
          SHORT, short_of_memory),
    # pax#1164: the cache gives back only pages of files that nobody holds open. Three files of four are open here.
    Entry("mpx6-ext2-cache", "CACHE-OPEN", 1164,
          "refused at once, nobody ended, and the cache kept",
          lambda f: f["refused"] == 1 and f["ended"] == 0 and f["after"] * 10 >= f["grew"] * 9 and f["right"] == 1,
          "the cache was filled, and more was asked for than was free",
          lambda f: f["grew"] >= 16384 and f["asked-for"] > f["free"]),
)


def check(table=None):
    """The table's faults: [] when every entry is whole and no row is listed twice."""
    table = TABLE if table is None else table
    why, seen = [], set()
    for e in table:
        name = f"{e.suite or '?'} {e.row or '?'}"
        if not e.suite or not e.row:
            why.append(f"{name}: no suite or no row")
        if not isinstance(e.issue, int) or isinstance(e.issue, bool) or e.issue <= 0:
            why.append(f"{name}: no issue it waits on")
        if not e.prediction or not callable(e.red):
            why.append(f"{name}: no prediction, in words and as a test")
        if not e.precondition or not callable(e.pre):
            why.append(f"{name}: no precondition, in words and as a test")
        if (e.suite, e.row) in seen:
            why.append(f"{name}: listed twice")
        seen.add((e.suite, e.row))
    return why


def entry(suite, row, table=None):
    table = TABLE if table is None else table
    found = [e for e in table if e.suite == suite and e.row == row]
    return found[0] if found else None


def judge(suite, row, ok, facts, states=None, table=None):
    """A row's verdict: (word, why). `ok` is the row's own want; `facts` its named numbers; `states` ({issue: "open" |
    "closed"}) when known. A row not listed: PASS or FAIL as written. A listed row: FAIL when its issue is closed, its
    facts lack what the entry tests, its precondition is missing, it is green, or it is red but not as predicted;
    XRED when red exactly as predicted."""
    e = entry(suite, row, table)
    if e is None:
        return ("PASS" if ok else "FAIL", "")
    issue = f"#{e.issue}"
    if states and states.get(e.issue) == "closed":
        return ("FAIL", f"expected red while {issue} is open, but {issue} is closed: take the row out of "
                        "tests/expected-red.py and make it want green")
    try:
        pre, red = bool(e.pre(facts)), bool(e.red(facts))
    except KeyError as k:
        return ("FAIL", f"the suite gave no fact {k} for the entry's tests (waits on {issue})")
    if not pre:
        return ("FAIL", f"the precondition is missing ({e.precondition}): the row says nothing (waits on {issue})")
    if ok:
        return ("FAIL", f"green, though expected red while {issue} is open: {issue} may be fixed; take the row out of "
                        "tests/expected-red.py and make it want green")
    if not red:
        return ("FAIL", f"red, but not as predicted ({e.prediction}; waits on {issue})")
    return ("XRED", f"red as predicted ({e.prediction}): an expected-red row, waiting on {issue}")


# --check-issues reads each entry's issue from GitHub (gh api) at most TRIES times, each try cut at TRY_S seconds,
# waiting DELAYS seconds between tries (30 s an issue); waits and tries together spend at most BUDGET_S seconds, every
# issue together (a try already begun may finish: 70 s at most; an issue reached after that is not tried, and is
# unread). An answer of 404 is final at once. An issue the
# service never answered fails the plan with a line of its own (EXPECTED-RED-SERVICE: the service could not be read
# and the job may be rerun), never the line of a closed issue, and never a pass.
TRIES = 5
TRY_S = 10
DELAYS = (2, 4, 8, 16)
BUDGET_S = 60


def gh_run(n):
    """`gh api` for issue n of $GITHUB_REPOSITORY: (exit, stdout, stderr)."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not repo:
        return (1, "", "no GITHUB_REPOSITORY to read the issue from")
    try:
        r = subprocess.run(["gh", "api", f"repos/{repo}/issues/{n}"], capture_output=True, text=True, timeout=TRY_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        return (1, "", f"gh: {e}")
    return (r.returncode, r.stdout, r.stderr)


def reader(run=gh_run, sleep=time.sleep, clock=time.monotonic):
    """read(n) -> (state, why): ("open" | "closed", ""), ("pull", "") when n is a pull request (the issue API
    answers for one as an issue, with a `pull_request` part), (None, "missing") on a 404, or (None, "unread: <the
    last error>") once TRIES tries or the BUDGET_S seconds (waits and tries) shared by every read of this reader are
    spent."""
    left = [BUDGET_S]

    def read(n):
        last = f"the {BUDGET_S} s for reading issues were spent before this one"
        for k in range(TRIES):
            if left[0] <= 0:
                break
            t0 = clock()
            code, out, err = run(n)
            left[0] -= max(0.0, clock() - t0)
            if code == 0:
                try:
                    answer = json.loads(out)
                    state = answer.get("state")
                except (ValueError, AttributeError):
                    answer, state = {}, None
                if state in ("open", "closed") and answer.get("pull_request") is not None:
                    return ("pull", "")
                if state in ("open", "closed"):
                    return (state, "")
                last = f"an answer without a state: {out.strip()[:120]!r}"
            elif "404" in err:
                return (None, "missing")
            else:
                last = (err.strip().splitlines() or ["no message"])[-1][:160]
            if k == TRIES - 1 or left[0] < DELAYS[k]:
                break
            left[0] -= DELAYS[k]
            sleep(DELAYS[k])
        return (None, "unread: " + last)
    return read


def issue_lines(table, read):
    """--check-issues' findings, one (kind, line) a fault: kind "closed", "pull", "missing" or "service"."""
    out = []
    for e in table:
        state, why = read(e.issue)
        name = f"{e.suite} {e.row}"
        if state == "open":
            continue
        if state == "closed":
            out.append(("closed", f"FAIL EXPECTED-RED {name}: waits on #{e.issue}, which is closed: take the row out of "
                                  "tests/expected-red.py and make it want green"))
        elif state == "pull":
            out.append(("pull", f"FAIL EXPECTED-RED {name}: waits on #{e.issue}, which is a pull request, not an "
                                "issue: name the open issue the row waits on"))
        elif why == "missing":
            out.append(("missing", f"FAIL EXPECTED-RED {name}: waits on #{e.issue}, which does not exist"))
        else:
            out.append(("service", f"FAIL EXPECTED-RED-SERVICE {name}: the issue service could not be read for "
                                   f"#{e.issue} ({why[len('unread: '):]}; {TRIES} tries at most, {BUDGET_S} s of "
                                   "tries and waits in all): not a verdict on the table; the job may be rerun"))
    return out


def check_issues(table, read, say=print):
    """The plan job's check: the table whole and every issue open. 0, or 1 with each fault said (none passes)."""
    faults = [f"FAIL EXPECTED-RED {w}" for w in check(table)] + [line for _, line in issue_lines(table, read)]
    for line in faults:
        say(line)
    say(f"PASS EXPECTED-RED {len(table)} entries, each whole and its issue open" if not faults else
        f"FAIL EXPECTED-RED {len(faults)} faults in {len(table)} entries")
    return 1 if faults else 0


def main(argv):
    if argv[1:] == ["--list"]:
        for e in TABLE:
            print(f"{e.suite} {e.row} waits on #{e.issue}: {e.prediction}; precondition: {e.precondition}")
        return 0
    if argv[1:2] == ["--judge"]:
        try:
            suite, row, held = argv[2:5]
            ok = {"0": False, "1": True}[held]
            facts = {k: int(v) for k, _, v in (a.partition("=") for a in argv[5:])}
        except (ValueError, KeyError):
            print("expected-red.py --judge SUITE ROW 0|1 [NAME=NUMBER...]", file=sys.stderr)
            return 2
        word, why = judge(suite, row, ok, facts)
        print(f"{word} {why}".rstrip())
        return 1 if word == "FAIL" else 0
    if argv[1:] not in (["--check"], ["--check-issues"]):
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        return 2
    if argv[1:] == ["--check-issues"]:
        return check_issues(TABLE, reader())
    why = check()
    for w in why:
        print("FAIL EXPECTED-RED " + w)
    if why:
        print(f"FAIL EXPECTED-RED {len(why)} faults in {len(TABLE)} entries")
        return 1
    print(f"PASS EXPECTED-RED {len(TABLE)} entries, each whole")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
