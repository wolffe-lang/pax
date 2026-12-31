#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/letgo.py — the rows of user/elf/letgo.c: a program was refused memory, a page of a disk's file
comes free, and the next one that asks gets it.

  letgo.py LOG         one boot's serial log with every way, one after the other
  letgo.py --selftest

A row is green when pages of the file came into memory (LOADED KiB of them at the least), the three asked before the hold
ended were refused, and the one after it was not, and what he got were pages of files: 64 KiB fewer are kept (memory
that the ended process itself had, or that was left of the way before, would prove nothing). LETGO-TWO: refused still
with one of two holders left; LETGO-DIRTY: and with nobody there, but the pages not written yet. The refusals
before are part of the row: without them the kernel had nothing to remember, and the row says nothing.
"""
import re
import sys

WAYS = ("read", "byte", "touch", "private", "exit", "run", "two", "dirty")
ROWS = {w: "LETGO-" + w.upper() for w in WAYS}
LOADED = {w: 4096 for w in WAYS}
LOADED["run"] = 96  # what the kernel reads of a program that then waits: more than the 64 KiB asked for and their tables

ASKED = 64

TWICE = {"two": "with one of two holders left", "dirty": "with its pages not written yet"}


def judge(text):
    """[(row, what is wrong or "", what was seen)] for every way."""
    out = []
    for w in WAYS:
        got = re.findall(rf"^letgo: {w} loaded (-?\d+) KiB; asked: (\S+) (\S+) (\S+)(?:; one let go; asked: (\S+))?; let go; asked: (\S+), (-?\d+) KiB gone$", text, re.M)
        if len(got) != 1:
            out.append((ROWS[w], f"{len(got)} lines of it", ""))
            continue
        kib, a, b, c, one, last, gone = got[0]
        why = []
        if int(kib) < LOADED[w]:
            why.append(f"{kib} KiB of the file came into memory, less than {LOADED[w]}")
        if (a, b, c) != ("ENOMEM",) * 3:
            why.append(f"before: {a} {b} {c}, not refused three times: the row says nothing")
        if (one or "ENOMEM") != "ENOMEM" or (w in TWICE) != bool(one):
            why.append(f"{TWICE.get(w, 'in between')}: {one or 'not asked'}")
        if last != "ok":
            why.append(f"refused with {last}, and {kib} KiB had come free")
        elif int(gone) < ASKED:
            why.append(f"had, but {gone} KiB of files are gone, less than {ASKED}: it came from elsewhere, and the row says nothing")
        out.append((ROWS[w], "; ".join(why), f"{kib} KiB held, refused three times{', and ' + TWICE[w] if one else ''}; let go, and had: {gone} KiB of files gone"))
    if re.search(r"^PANIC", text, re.M):
        out = [(r, (y + "; " if y else "") + "PANIC", s) for r, y, s in out]
    return out


def made(**c):
    line = lambda w: f"letgo: {w} loaded {c.get(w, {}).get('kib', LOADED[w] + 8)} KiB; asked: {c.get(w, {}).get('before', 'ENOMEM ENOMEM ENOMEM')}" + \
        ("; one let go; asked: " + c.get(w, {}).get("one", "ENOMEM") if w in TWICE else "") + f"; let go; asked: {c.get(w, {}).get('last', 'ok')}, {c.get(w, {}).get('gone', 84)} KiB gone\n"
    return "".join(line(w) for w in WAYS)


def selftest():
    red = lambda t: [r for r, why, _s in judge(t) if why]
    cases = [("all as it should be", made(), [])]
    cases += [(f"{w}: refused after", made(**{w: {"last": "ENOMEM"}}), [ROWS[w]]) for w in WAYS]
    cases += [("not refused before", made(read={"before": "ENOMEM ok ENOMEM"}), ["LETGO-READ"]), ("nothing came into memory", made(byte={"kib": 0}), ["LETGO-BYTE"]),
              ("one of two let go, and had", made(two={"one": "ok"}), ["LETGO-TWO"]), ("not written, and had", made(dirty={"one": "ok"}), ["LETGO-DIRTY"]), ("had, but not of the file", made(exit={"gone": 0}), ["LETGO-EXIT"]),
              ("a panic", made() + "PANIC x\n", list(ROWS.values())), ("an empty log", "", list(ROWS.values())),
              ("a line twice", made() + made().splitlines(True)[0], ["LETGO-READ"])]
    bad = [n for n, t, want in cases if red(t) != want]
    print("letgo.py selftest: " + (f"FAIL: {bad}" if bad else f"ok ({len(cases)} cases)"))
    return 1 if bad else 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) != 1:
        print("usage: letgo.py LOG | --selftest", file=sys.stderr)
        return 2
    rows = judge(open(argv[0], errors="replace").read().replace("\r", ""))
    for r, why, seen in rows:
        print(f"FAIL {r}: {why}" if why else f"PASS {r}: {seen}")
    return 1 if any(why for _r, why, _s in rows) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
