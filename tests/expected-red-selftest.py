#!/usr/bin/env python3
"""tests/expected-red-selftest.py — the proof of tests/expected-red.py, the one table of expected-red rows (each tied to
an open issue) and its judge. Synthetic tables and rows, no suite, no network: each case calls the real `judge`,
`check` or `issue_states` and names the verdict it must give.

Planted: a listed row that turned green, a listed row whose precondition is missing, a listed row red in a way its
entry does not predict, an entry naming a closed issue, a row listed twice, an entry missing a part, facts a
prediction needs but the suite did not give. Each must FAIL. The issue check (`--check-issues`, the plan job) reads
each issue through a stand-in for `gh api`: a closed issue, an issue that does not exist, a pull request (merged or
open: the issue API answers for one as an issue) and an issue the service never answers (5 tries of 10 s at most,
waits of 2, 4, 8 and 16 s, 60 s of tries and waits in all) each fail with a line of its own, the service's
saying the job may be rerun, and none is a pass. Controls: a listed row red as predicted is XRED (the suite passes),
a row not listed is judged as written, and a 502 that clears on a retry reads the issue. Then the real table must be
well formed.

  python3 -I -B tests/expected-red-selftest.py
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load():
    path = HERE / "expected-red.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("expected_red", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    er = load()
    if er is None:
        print("FAIL EXPECTED-RED-SELFTEST no tests/expected-red.py: no table and no judge")
        print("EXPECTED-RED-SELFTEST cases=1 failed=1")
        return 1
    E = er.Entry
    table = (
        E("suite-a", "ROW-ONE", 101, "at least 2 waits", lambda f: f["waits"] >= 2,
          "the trigger in effect: at least 1 held", lambda f: f["held"] >= 1),
        E("suite-b", "ROW-TWO", 202, "the count over-reported by exactly 1", lambda f: f["said"] - f["true"] == 1,
          "the count was read", lambda f: f["read"] == 1),
    )
    good = 0
    cases = []

    def case(title, verdict, want, text_has=""):
        ok = verdict[0] == want and text_has in verdict[1]
        cases.append(ok)
        print(("PASS" if ok else "FAIL") + f" EXPECTED-RED-SELFTEST {title}: {verdict[0]}"
              + ("" if ok else f", want {want}{' with ' + repr(text_has) if text_has else ''}: {verdict[1]!r}"))

    j = lambda suite, row, ok, facts, states=None: er.judge(suite, row, ok, facts, states=states, table=table)
    # controls
    case("a listed row red as predicted: XRED", j("suite-a", "ROW-ONE", False, {"waits": 3, "held": 2}), "XRED", "#101")
    case("a row not listed, green: PASS", j("suite-a", "ROW-OTHER", True, {}), "PASS")
    case("a row not listed, red: FAIL", j("suite-a", "ROW-OTHER", False, {}), "FAIL")
    case("the same row name in another suite is not excused", j("suite-b", "ROW-ONE", False, {"waits": 3, "held": 2}),
         "FAIL")
    case("a listed row red as predicted, its issue open: XRED",
         j("suite-b", "ROW-TWO", False, {"said": 5, "true": 4, "read": 1}, {202: "open"}), "XRED", "#202")
    # planted
    case("planted: a listed row turned green: FAIL", j("suite-a", "ROW-ONE", True, {"waits": 0, "held": 2}), "FAIL",
         "green")
    case("planted: the precondition missing: FAIL", j("suite-a", "ROW-ONE", False, {"waits": 3, "held": 0}), "FAIL",
         "precondition")
    case("planted: the precondition missing, the row green: FAIL", j("suite-a", "ROW-ONE", True, {"waits": 0, "held": 0}),
         "FAIL", "precondition")
    case("planted: red in a way not predicted: FAIL", j("suite-a", "ROW-ONE", False, {"waits": 1, "held": 2}), "FAIL",
         "not as predicted")
    case("planted: an entry naming a closed issue: FAIL",
         j("suite-b", "ROW-TWO", False, {"said": 5, "true": 4, "read": 1}, {202: "closed"}), "FAIL", "closed")
    case("planted: a fact the prediction needs is missing: FAIL", j("suite-b", "ROW-TWO", False, {"said": 5, "read": 1}),
         "FAIL", "true")
    # the table's own form
    bad_tables = (
        ("a row listed twice", table + (table[0],)),
        ("an entry without an issue", (E("s", "R", 0, "p", lambda f: True, "q", lambda f: True),)),
        ("an entry without a prediction", (E("s", "R", 7, "", lambda f: True, "q", lambda f: True),)),
        ("an entry whose prediction is no test", (E("s", "R", 7, "p", None, "q", lambda f: True),)),
        ("an entry without a precondition", (E("s", "R", 7, "p", lambda f: True, "", lambda f: True),)),
        ("an entry without a suite", (E("", "R", 7, "p", lambda f: True, "q", lambda f: True),)),
    )
    for title, t in bad_tables:
        why = er.check(t)
        ok = bool(why)
        cases.append(ok)
        print(("PASS" if ok else "FAIL") + f" EXPECTED-RED-SELFTEST planted: {title}: refused" + ("" if ok else " NOT"))
    ok = er.check(table) == []
    cases.append(ok)
    print(("PASS" if ok else "FAIL") + " EXPECTED-RED-SELFTEST a well-formed synthetic table is accepted")
    # --check-issues: an issue is read with bounded retries; closed, missing and unreadable are three distinct
    # failures, and none of them passes
    want = (5, 10, (2, 4, 8, 16), 60)
    got = (getattr(er, "TRIES", None), getattr(er, "TRY_S", None), getattr(er, "DELAYS", None),
           getattr(er, "BUDGET_S", None))
    ok = got == want
    cases.append(ok)
    print(("PASS" if ok else "FAIL") + f" EXPECTED-RED-SELFTEST the retry bound: tries, seconds a try, delays, seconds in all {got}, "
          f"want {want}")

    def runner(script):
        """A stand-in for `gh api`: each issue's answers in turn, the last one repeated."""
        calls = {}

        def run(n):
            k = calls.get(n, 0)
            calls[n] = k + 1
            answers = script[n]
            return answers[min(k, len(answers) - 1)]
        return run, calls

    OPEN, CLOSED = (0, '{"state": "open"}', ""), (0, '{"state": "closed"}', "")
    BAD, GONE = (1, "", "gh: HTTP 502: Bad Gateway"), (1, "", "gh: Not Found (HTTP 404)")
    # a pull request, as the issue API answers for one: a state and a pull_request object
    MERGED_PR = (0, '{"state": "closed", "pull_request": {"merged_at": "2026-12-01T00:00:00Z"}}', "")
    OPEN_PR = (0, '{"state": "open", "pull_request": {"merged_at": null}}', "")

    def reading(script, table_=table):
        run, calls = runner(script)
        slept = []
        lines = er.issue_lines(table_, er.reader(run, slept.append, lambda: 0.0))  # tries that take no time
        return lines, calls, slept

    def show(title, ok, detail):
        cases.append(ok)
        print(("PASS" if ok else "FAIL") + f" EXPECTED-RED-SELFTEST {title}" + ("" if ok else f": {detail}"))

    lines, calls, slept = reading({101: [OPEN], 202: [CLOSED]})
    show("planted: an entry naming a closed issue: its own line, no retry",
         len(lines) == 1 and lines[0][0] == "closed" and "#202" in lines[0][1] and "closed" in lines[0][1]
         and "rerun" not in lines[0][1] and lines[0][1].startswith("FAIL EXPECTED-RED ") and slept == [],
         (lines, slept))
    lines, calls, slept = reading({101: [OPEN], 202: [BAD]})
    show("planted: an issue the service never answers: 5 tries, 30 s, the service's own line, never 'closed'",
         len(lines) == 1 and lines[0][0] == "service" and lines[0][1].startswith("FAIL EXPECTED-RED-SERVICE ")
         and "rerun" in lines[0][1] and "closed" not in lines[0][1] and calls[202] == 5 and slept == [2, 4, 8, 16],
         (lines, calls, slept))
    lines, calls, slept = reading({101: [BAD, BAD, OPEN], 202: [OPEN]})
    show("a 502 twice then an answer: open, after waits of 2 and 4 s", lines == [] and calls[101] == 3
         and slept == [2, 4], (lines, calls, slept))
    lines, calls, slept = reading({101: [OPEN], 202: [MERGED_PR]})
    show("planted: an entry naming a merged pull request: its own line, not 'closed', no retry",
         len(lines) == 1 and lines[0][0] == "pull" and "#202" in lines[0][1] and "pull request" in lines[0][1]
         and "closed" not in lines[0][1] and calls[202] == 1 and slept == [], (lines, calls, slept))
    lines, calls, slept = reading({101: [OPEN], 202: [OPEN_PR]})
    show("planted: an entry naming an open pull request: its own line, never read as an open issue",
         len(lines) == 1 and lines[0][0] == "pull" and "#202" in lines[0][1] and "pull request" in lines[0][1]
         and calls[202] == 1 and slept == [], (lines, calls, slept))
    lines, calls, slept = reading({101: [OPEN], 202: [GONE]})
    show("planted: an issue that does not exist: its own line, no retry",
         len(lines) == 1 and lines[0][0] == "missing" and "does not exist" in lines[0][1] and calls[202] == 1
         and slept == [], (lines, calls, slept))
    many = tuple(er.Entry("s", f"R{k}", 300 + k, "p", lambda f: True, "q", lambda f: True) for k in range(3))
    lines, calls, slept = reading({300: [BAD], 301: [BAD], 302: [BAD]}, many)
    show("three unreadable issues: 60 s of waiting in all, the third not tried and unread",
         [k for k, _ in lines] == ["service"] * 3 and sum(slept) == 60 and 302 not in calls
         and "were spent" in lines[2][1], (lines, calls, slept))
    lines, calls, slept = reading({101: [OPEN], 202: [OPEN]})
    show("every issue open: no line", lines == [] and slept == [], (lines, slept))
    tick = [0.0]
    run, calls = runner({101: [BAD], 202: [BAD]})

    def slow(n):  # every try takes 25 s before its 502
        tick[0] += 25
        return run(n)
    slept = []
    lines = er.issue_lines(table, er.reader(slow, lambda d: (slept.append(d), tick.__setitem__(0, tick[0] + d)),
                                            lambda: tick[0]))
    show("a service slow to fail: the tries spend the 60 s too (3 tries of 25 s, waits of 2 and 4 s; the next issue "
         "not tried)", [k for k, _ in lines] == ["service", "service"] and calls[101] == 3 and slept == [2, 4]
         and 202 not in calls, (lines, calls, slept))
    for title, script in (("a closed issue", {101: [OPEN], 202: [CLOSED]}),
                          ("an open pull request", {101: [OPEN], 202: [OPEN_PR]}),
                          ("an unreadable issue", {101: [OPEN], 202: [BAD]})):
        run, _ = runner(script)
        code = er.check_issues(table, er.reader(run, lambda s: None), lambda line: None)
        show(f"planted: {title} is never a pass: exit {code}", code == 1, code)
    # --judge, a shell suite's way in: the same verdicts, by word and exit
    import contextlib
    import io
    shipped, er.TABLE = er.TABLE, table
    for title, args, want in (
            ("a listed row red as predicted", ["suite-a", "ROW-ONE", "0", "waits=3", "held=2"], ("XRED", 0)),
            ("a listed row turned green", ["suite-a", "ROW-ONE", "1", "waits=0", "held=2"], ("FAIL", 1)),
            ("a listed row red in another way", ["suite-a", "ROW-ONE", "0", "waits=1", "held=2"], ("FAIL", 1)),
            ("a fact not given", ["suite-a", "ROW-ONE", "0", "held=2"], ("FAIL", 1)),
            ("a row not listed, green", ["suite-a", "ROW-OTHER", "1"], ("PASS", 0)),
            ("a row not listed, red", ["suite-a", "ROW-OTHER", "0", "waits=3"], ("FAIL", 1)),
            ("a fact that is no number", ["suite-a", "ROW-ONE", "0", "waits=", "held=2"], ("", 2)),
            ("neither 0 nor 1", ["suite-a", "ROW-ONE", "no", "waits=3", "held=2"], ("", 2))):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()):
            code = er.main(["expected-red.py", "--judge", *args])
        show(f"--judge, {title}: {want[0] or 'usage'}, exit {want[1]}", (said.getvalue().split(" ")[0].strip(), code) == want,
             (said.getvalue(), code))
    er.TABLE = shipped
    real = er.check(er.TABLE)
    ok = real == []
    cases.append(ok)
    print(("PASS" if ok else "FAIL") + f" EXPECTED-RED-SELFTEST the real table is well formed ({len(er.TABLE)} entries)"
          + ("" if ok else f": {real}"))
    good = sum(cases)
    print(f"EXPECTED-RED-SELFTEST cases={len(cases)} " + ("ok" if good == len(cases) else f"failed={len(cases) - good}"))
    return 0 if good == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
