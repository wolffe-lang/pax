#!/usr/bin/env python3
"""tests/mpx6-smp.d/area-words.py — AREA-WORDS: no word of a process area is two modules' own.

A process area (kernel/sched's `proc_area`, 6,144 words) is shared out by numbers written in ten modules: `const A_<NAME>: u64 = <word>`.
Nothing but those numbers keeps the modules apart. Two changes that were each right took word 6097 for themselves, kernel/vm's mark that a
touch had no memory and kernel/files' sequence of the descriptor words, and met when one was put on the other: git had nothing to say, and
the kernel compiled. Red when
  (a) one word has two names (a word that is shared has one name everywhere: A_REFUSAL, A_LOGGED);
  (b) a word lies inside another name's run (RUNS below: the names that begin a table);
  (c) a word or a run passes the area's end;
  (d) one of the ten modules, or a name in RUNS, is not found: the reader reads nothing.
Words that have another kind of name (kernel/cred's C_*, the signal records) are not read here.

  area-words.py ROOT        the row for a checkout (exit 1 when red)
  area-words.py --selftest  each clause red and green on made-up modules"""
import re
import sys
from pathlib import Path

MODULES = "cred files futex process ready sched signal socket user vm".split()
END = 6144
# a name that begins a table: how many words it is (their own comments say so)
RUNS = {"A_FD": 4096, "A_RESV": 512, "A_MAPS": 960, "A_REMAP": 3, "A_RU": 10, "A_LOGGED": 8, "A_DETAIL": 2}
CONST = re.compile(r"^\s*(?:pub )?const (A_[A-Z0-9_]+): u64 = (\d+)\b", re.M)


def judge(texts):
    """Why the row is red, and how many words were read; texts: {module: its source}."""
    why, names = [f"no kernel/{m}" for m in MODULES if m not in texts], {}
    for m in sorted(texts):
        for name, at in CONST.findall(texts[m]):
            names.setdefault((name, int(at)), []).append(m)
    if not why:
        why += [f"{n} is not found" for n in RUNS if n not in {k[0] for k in names}]
    spans = sorted((at, at + RUNS.get(name, 1), name, "/".join(ms)) for (name, at), ms in names.items())
    for i, (lo, hi, name, ms) in enumerate(spans):
        if hi > END:
            why.append(f"{name} (kernel/{ms}) ends at word {hi}, past the area's {END}")
        why += [f"word {lo2} is {name}'s (kernel/{ms}) and {name2}'s (kernel/{ms2})" for lo2, _h, name2, ms2 in spans[i + 1:] if lo2 < hi]
    return why, len(spans)


def selftest():
    base = {m: "const A_REFUSAL: u64 = 3 // shared\n" for m in MODULES}
    base["vm"] += "const A_RESV: u64 = 4608\nconst A_MAPS: u64 = 5120\nconst A_REMAP: u64 = 6080\nconst A_SHORT: u64 = 6098\n"
    base["files"] += "const A_FD: u64 = 512 // the first\npub const A_FDSEQ: u64 = 6097\n"
    base["sched"] += "const A_RU: u64 = 6084\nconst A_BORN: u64 = 6094\n"
    base["user"] += "const A_LOGGED: u64 = 4\n"
    base["process"] += "const A_LOGGED: u64 = 4\n"
    base["socket"] += "const A_DETAIL: u64 = 144\n"
    put = lambda m, a, b: {**base, m: base[m].replace(a, b)}
    cases = [("as it should be", base, 0), ("two names for one word", put("vm", "6098", "6097"), 1), ("a word inside a table", put("vm", "6098", "4000"), 1),
             ("a table over the next", put("sched", "6084", "6082"), 1), ("past the end", put("vm", "6098", "6144"), 1),
             ("a shared name at another word", put("cred", "= 3", "= 5"), 1), ("a module gone", {k: v for k, v in base.items() if k != "files"}, 1),
             ("a table's name gone", put("vm", "A_MAPS", "B_MAPS"), 1)]
    bad = [n for n, t, want in cases if len(judge(t)[0]) != want]
    print("AREA-WORDS selftest: " + (f"FAIL: {bad}" if bad else f"ok ({len(cases)} cases)"))
    return 1 if bad else 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) != 1:
        print("usage: area-words.py ROOT | --selftest", file=sys.stderr)
        return 2
    root = Path(argv[0]) / "kernel"
    why, n = judge({m: (root / m / f"{m}.lu").read_text() for m in MODULES if (root / m / f"{m}.lu").exists()})
    print(f"FAIL AREA-WORDS: {'; '.join(why)}" if why else f"PASS AREA-WORDS: {n} named words of a process area in {len(MODULES)} modules, no two at one place")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
