#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/cover.py — CACHE-COUNT: the kernel's count of the pages that give way is what a look at every
file finds, at every read of it (user/elf/letgo.c's ways, then user/elf/cover.c, on a test kernel given `pax.givescheck`).

  cover.py LOG         that boot's serial log
  cover.py lost LOG    the boot of CACHE-COUNT-LOST: `cover lost`, then letgo.c's ways, on a test kernel without that word
  cover.py --selftest

A difference stops the kernel by name, so the row is green when the program came to its end. It says nothing, and is red,
when the kernel compared fewer reads than there are steps, or never a count that was not 0, or when a step after which
pages must have come free (GAINS) left MemAvailable where it was: then the step did not do what it is there for.
"""
import importlib.util
import re
import sys
from pathlib import Path

STEPS = ("begin", "pages-held", "one-of-two", "let-go", "run-held", "run-let-go", "held-again", "let-go-again", "mapping-ended",
         "dirty-mapped", "dirty-let-go", "written", "synced-while-mapped", "written-again", "cut-by-name", "cut-held", "cut-let-go",
         "removed", "removed-held", "removed-let-go", "written-over", "program-ended", "program-removed", "filled", "all-taken",
         "given-back", "filled-again", "unmounted")
# KiB at the least. What was written through a mapping comes free with sync(2), or a step before when the kernel wrote it by itself.
GAINS = {("let-go",): 120, ("run-let-go",): 1900, ("let-go-again",): 120, ("dirty-let-go", "written"): 900, ("written-again",): 900,
         ("given-back",): 65536}
SOME = 15  # reads of a count that was not 0


def judge(text):
    """(what is wrong or "", what was seen)."""
    stop = re.search(r"^PANIC .*", text, re.M)
    got = re.findall(r"^cover: (\S+) available (\d+) KiB \(([+-]\d+)\)$", text, re.M)
    said = re.findall(r"^testwords: givescheck reads (\d+) of a count not 0 (\d+)$", text, re.M)
    if stop:
        return f"after {got[-1][0] if got else 'nothing of cover.c'}: {stop[0][:260]}", ""
    if [g[0] for g in got] != list(STEPS):
        at = next((s for s, g in zip(STEPS, [g[0] for g in got] + [""] * len(STEPS)) if s != g), "a step too many")
        return f"{len(got)} steps, not as they are written: {at}", ""
    if not re.search(r"^cover: end$", text, re.M) or len(said) != 1:
        return "says nothing: the kernel did not say how many reads it compared", ""
    reads, some = map(int, said[0])
    if reads < len(STEPS) or some < SOME:
        return f"says nothing: {reads} reads compared, {some} of them of a count that was not 0", ""
    moved = {g[0]: int(g[2]) for g in got}
    short = [f"{' and '.join(s)} {sum(moved[k] for k in s):+d} KiB, less than {n}" for s, n in GAINS.items() if sum(moved[k] for k in s) < n]
    return ("says nothing: " + "; ".join(short) if short else ""), f"{reads} reads of the count as a look at every file, {some} of them not 0"


# The first two steps are not judged: reading a file for the first time fills the kernel's own disk buffers too.
LOST = ("begin", "let-go", "opened", "let-go-again", "once-more")
SAID = r"^(?:<\d>)?(?:\[[ .\d]+\] )?tree: the count of the disk cache's pages that can be given back is wrong \(\d+, less \d+\): it is not used again, every file is looked at instead$"


def letgo():
    spec = importlib.util.spec_from_file_location("letgo", Path(__file__).parent / "letgo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lost(text):
    """CACHE-COUNT-LOST: a wrong count is said once and not used, the machine goes on, and refusals are right."""
    stop = re.search(r"^PANIC .*", text, re.M)
    if stop:
        return f"the machine stopped: {stop[0][:260]}", ""
    got = re.findall(r"^cover: (\S+) available (\d+) KiB \(([+-]\d+)\)$", text, re.M)
    if [g[0] for g in got] != list(LOST) or not re.search(r"^cover: lost end$", text, re.M):
        return f"{len(got)} steps of `cover lost`, not {len(LOST)} and an end", ""
    n = len(re.findall(SAID, text, re.M))
    if n != 1:
        return f"the kernel said {n} times that its count is wrong, not once", ""
    moved = {g[0]: int(g[2]) for g in got}
    why = [f"{s} {moved[s]:+d} KiB, not {'more' if least > 0 else 'less'} by {abs(least)}" for s, least in (("opened", -900), ("let-go-again", 900)) if (moved[s] - least) * least < 0]
    why += [f"{row}: {w}" for row, w, _seen in letgo().judge(text) if w]
    return "; ".join(why), "said once; MemAvailable follows the files, and in eight ways a user is refused and then had what came free"


def made_lost(said=1, **c):
    lines = [f"cover: {s} available 9 KiB ({c.get(s.replace('-', '_'), d):+d})" for s, d in zip(LOST, (239456, -1160, -1024, 1024, 0))]
    return "\n".join(lines[:2] + ["tree: the count of the disk cache's pages that can be given back is wrong (0, less 256): it is not used again, every file is looked at instead"] * said
                     + lines[2:] + ["cover: lost end", letgo().made(**c.get("ways", {}))])


def made(**c):
    lines = [f"cover: {s} available {100000 + k} KiB ({c.get('moved', {}).get(s, next((n for g, n in GAINS.items() if s == g[-1]), 0) + 8):+d})" for k, s in enumerate(STEPS) if s != c.get("without")]
    return "\n".join(lines + ["cover: end", f"testwords: givescheck reads {c.get('reads', 900)} of a count not 0 {c.get('some', 700)}", ""])


def selftest():
    cases = [("as it should be", made(), 0), ("a difference", made().replace("cover: end", "PANIC testwords: givescheck MISMATCH: x"), 1), ("a step missing", made(without="cut-held"), 1),
             ("compared too few", made(reads=5), 1), ("always 0", made(some=0), 1), ("nothing let go", made(moved={"let-go": 0}), 1), ("not written", made(moved={"written": 12}), 1),
             ("written by itself, a step before", made(moved={"written": 0, "dirty-let-go": 1024}), 0),
             ("no end", made().replace("cover: end\n", ""), 1), ("not a test kernel", made().replace("givescheck reads 900 of a count not 0 700", "givescheck off"), 1), ("an empty log", "", 1)]
    bad = [n for n, t, want in cases if bool(judge(t)[0]) != bool(want)]
    cases += (more := [("lost", made_lost(), 0), ("lost, the machine stopped", made_lost().replace("cover: lost end", "PANIC wolf: trap"), 1), ("lost, not said", made_lost(said=0), 1),
                       ("lost, said twice", made_lost(said=2), 1), ("lost, refused after", made_lost(ways=dict(read=dict(last="ENOMEM", gone=0))), 1), ("lost, MemAvailable stays", made_lost(opened=0), 1), ("lost, what is let go is not counted", made_lost(let_go_again=0), 1),
                       ("lost, no letgo", made_lost().split("letgo:")[0], 1)])
    bad += [n for n, t, want in more if bool(lost(t)[0]) != bool(want)]
    print("cover.py selftest: " + (f"FAIL: {bad}" if bad else f"ok ({len(cases)} cases)"))
    return 1 if bad else 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) != 1 and (len(argv) != 2 or argv[0] != "lost"):
        print("usage: cover.py [lost] LOG | --selftest", file=sys.stderr)
        return 2
    row = "CACHE-COUNT-LOST" if len(argv) == 2 else "CACHE-COUNT"
    why, seen = (lost if len(argv) == 2 else judge)(open(argv[-1], errors="replace").read().replace("\r", ""))
    print(f"FAIL {row}: {why}" if why else f"PASS {row}: {seen}")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
