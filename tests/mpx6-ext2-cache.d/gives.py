#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/gives.py — the rows of user/elf/gives.c, read from one boot's serial log.

  gives.py LOG SCENE    one line, `PASS ROW: ...` or `FAIL ROW: ...`; exit 1 when red
  gives.py --boots SCENE LOG...   the same over several boots of a race: red when one is, or when fewer than BOOTS say
                                  something
  gives.py --selftest

  user     CACHE-GIVES           an ordinary user asks for all that is free and half of the cache, and gets it
  mapped   CACHE-GIVES-MAPPED    the same, the cache filled through mappings that are gone, beside 5,000 files in memory
  root     CACHE-BEFORE-PROGRAM  root asks for as much, and gets it; the ordinary program beside it lives
  reserve  CACHE-RESERVE         root holds part of the 8 MiB kept for it: an ordinary user is granted 64 KiB
  inside   CACHE-INSIDE-CALL     the same, and a read(2) needs the memory, into pages never touched: the bytes arrive
  exec     CACHE-EXEC            the same, and the user starts a program with 24 MiB of zeroed data: it runs
  exec96   CACHE-EXEC-LARGE      with 96 MiB: a call is not refused while the cache can still give
  kept     CACHE-KEPT            requests beside others that take every free page: none is refused while the closed cache could
                                 have covered it; TELLING of them at least must say something
  turn     CACHE-TURN            two starts at one moment, and a cache that covers one, ten times: never are both refused, and
                                 RAN of the 20 programs run at least. In turn the second waits for what the first gives
                                 back (19 or 20 ran); without turns one of the two is refused each time (10 ran). Linux
                                 promises no turns: its count is only printed
  books    KEPT-BOOKS            60 starts, most killed on their way: MemAvailable is back where it was after 30 and after 60.
                                 Each figure is read when all of them are over: one that still runs has 40 MiB of its own
                                 Linux's is an estimate that moves once: there the second half must leave it alone, in a
                                 guest with one processor (with four it moves by up to 9 MB between readings, both ways)
  rescue   RESCUE-KEPT           no cache, and another of root's programs takes what comes free: one ordinary program of two
                                 is ended for root's request, not both, and root has it. A boot in which one was ended
                                 for that other program says nothing
  open     CACHE-OPEN            as CACHE-GIVES, three files of four still open
  cover    CACHE-COVER           from the boot of `open`: refused or granted, the cache is not emptied for nothing
  both     CACHE-AND-PROGRAM     root asks for more than the cache or a program's end can give alone, not both: it has it
  rootbig  CACHE-ROOT-LARGE      root asks for more than 256 MiB and than the cache can give: refused, all is kept
  lines    MEM-LINES             nine tenths of MemAvailable, the cache counted in it, is had; Shmem follows a file in memory
  large    CACHE-TOO-LARGE       more than the machine has is refused, and the cache is kept
  fits     CACHE-FITS            a control of the program itself: half of what is free is had

In all of them every file still reads as it is on the disk. A row says nothing, and is red, when the files did not add
MIN KiB to the cache, or the program could have had its memory without the cache. The same judge reads a Linux guest's log; what
root is refused, and who is ended for it, is PAX's own rule (`both`, `rootbig`): Linux's answer there is only recorded.
"""
import re
import sys

ROWS = {"user": "CACHE-GIVES", "mapped": "CACHE-GIVES-MAPPED", "root": "CACHE-BEFORE-PROGRAM", "reserve": "CACHE-RESERVE",
        "inside": "CACHE-INSIDE-CALL", "exec": "CACHE-EXEC", "exec96": "CACHE-EXEC-LARGE", "open": "CACHE-OPEN",
        "kept": "CACHE-KEPT", "turn": "CACHE-TURN", "books": "KEPT-BOOKS", "rescue": "RESCUE-KEPT",
        "cover": "CACHE-COVER", "both": "CACHE-AND-PROGRAM", "rootbig": "CACHE-ROOT-LARGE", "lines": "MEM-LINES",
        "large": "CACHE-TOO-LARGE", "fits": "CACHE-FITS"}
MIN = 16384
LOW = ("reserve", "inside", "exec", "exec96", "kept", "turn", "books", "rescue")  # root has taken all but a little
TELLING = 100  # of `kept`'s 200 requests
RAN = 15  # of `turn`'s 20 programs: half way between 10, without turns, and 20
NOT = {"fork": ", no process", "exec": ", no program"}
STARTS = 30  # programs in each half of `books`
BOOTS = 6  # of `rescue`'s eight
BESIDE = ("root", "both", "rootbig")  # an ordinary program is there
HOG = 65536  # and holds this
KEPT = 8192  # what the kernel keeps for root
WINDOW = 4096  # files in memory: two of the windows that reclaim looks through at a time
ENDED = re.compile(r"pid (\d+): out of memory: ended|Out of memory: Killed", re.M)  # PAX: and for whom; Linux: one line each


def facts(text, scene):
    """What the log says, or the first line that is missing."""
    scene = "open" if scene == "cover" else scene
    text = re.sub(r"\x1b\[[0-9;?=<>]*[A-Za-z]|\r", "", text)
    want = {
        "begins": r"begins: total (\d+) free (\d+) cached (\d+)",
        "read": r"read (\d+) files: cached \+(-?\d+) free (\d+)",
        "asked": r"asked (\d+) got (\d+): (ok|short|ended|signal \d+|-?E\w+\??); cached now \+(-?\d+)",
        "files": r"files right: (\d+) of (\d+)",
        "end": r"end",
    }
    if scene in BESIDE:
        want["bystander"] = r"bystander: (lived|signal \d+|status \d+)"
    if scene == "mapped":
        want["made"] = r"made (\d+) files in memory"
        want["refused"] = r"touches refused: (\d+)"
    if scene in LOW:
        want["holds"] = r"root holds (\d+) free (\d+)"
    if scene in ("exec", "exec96"):
        want["stopped"] = r"stopped at: (fork|exec|nothing)"
    if scene == "kept":
        want["others"] = r"others: (\d+) grabs (\d+) refills"
        want["requests"] = r"requests: (\d+) telling, (\d+) refused; (\d+) say nothing"
    if scene == "turn":
        want["rounds"] = r"rounds (\d+): with one that ran (\d+)"
        want["ran"] = r"programs (\d+): that ran to their end (\d+)"
    if scene == "books":
        want["starts"] = r"starts (\d+): processes (\d+) killed (\d+)"
        want["books"] = r"available (\d+) then (\d+) then (\d+)"
        want["over"] = r"read with (\d+) begun and (\d+) over, then (\d+) and (\d+)"
    if scene == "rescue":
        want["taker"] = r"taker: (\d+) MiB, refused (\d+)"
        want["pids"] = r"pids: asker (\d+) taker (\d+)"
        want["programs"] = r"programs: (lived|signal \d+|status \d+), (lived|signal \d+|status \d+)"
    if scene == "lines":
        want["shmem"] = r"shmem \+(-?\d+)"
        want["available"] = r"available (\d+)"
    got = {}
    for k, p in want.items():
        m = re.search(rf"^(?:\[[ .\d]+\] )?gives: {scene} {p}$", text, re.M)
        if not m:
            return None, k
        got[k] = m.groups()
    n = lambda k, i: int(got[k][i]) if k in got else 0
    return {"total": n("begins", 0), "read": n("read", 0), "grew": n("read", 1), "free": n("read", 2),
            "want": n("asked", 0),
            "got": n("asked", 1), "answer": got["asked"][2], "after": n("asked", 3), "right": n("files", 0),
            "files": n("files", 1),
            "bystander": got.get("bystander", ("",))[0],
            "made": n("made", 0), "refused": n("refused", 0), "held": n("holds", 0), "low": n("holds", 1),
            "grabs": n("others", 0), "refills": n("others", 1), "telling": n("requests", 0), "silent": n("requests", 2),
            "rounds": n("rounds", 0), "good": n("rounds", 1),
            "programs-of": n("ran", 0), "ran": n("ran", 1),
            "begun": n("starts", 1), "killed": n("starts", 2), "was": n("books", 0), "half": n("books", 1), "then": n("books", 2),
            "over": [int(x) for x in got.get("over", ())],
            "asker": n("pids", 0),
            "took": n("taker", 0), "own": n("taker", 1), "programs": list(got.get("programs", ())),
            "available": n("available", 0), "shmem": n("shmem", 0), "stopped": got.get("stopped", ("",))[0],
            "linux": "Linux version " in text, "ended": len(ENDED.findall(text)),
            "for": [int(p) for p in ENDED.findall(text) if p]}, ""


def judge(f, scene):
    why = []
    if f["grew"] < MIN and scene != "rescue":
        why.append(f"says nothing: the files added {f['grew']} KiB to the cache, less than {MIN}")
    kept = f["after"] * 10 >= f["grew"] * 9
    if scene in LOW:
        if not f["held"] or (f["low"] >= KEPT and not f["linux"]):  # the 8 MiB are PAX's
            why.append(f"says nothing: root held {f['held']} KiB and {f['low']} were free, not less than {KEPT}")
    elif scene not in ("fits", "lines") and f["want"] <= f["free"]:
        why.append("says nothing: it asked for no more than was free")
    if scene == "mapped" and f["made"] < WINDOW:
        why.append(f"says nothing: {f['made']} files in memory, less than {WINDOW}")
    if f["refused"]:
        why.append(f"{f['refused']} touches of a mapped file ended in SIGBUS while the cache could have given way")
    if scene in ("exec", "exec96") and f["grew"] + f["low"] < f["want"] + KEPT + 4096:
        why.append(f"says nothing: {f['grew']} KiB of cache are too few for a program of {f['want']}")
    if scene == "turn" and not f["want"] + KEPT + 4096 <= f["grew"] + f["low"] < 2 * f["want"]:
        why.append(f"says nothing: {f['grew']} KiB of cache cover none or both of two programs of {f['want']}")
    if scene == "turn" and f["ran"] < RAN and not f["linux"]:
        why.append(f"{f['ran']} of {f['programs-of']} programs ran, less than {RAN}: they did not take turns")
    if scene == "kept" and f["answer"] == "ok" and (f["grabs"] < 200 or f["refills"] < 4):
        why.append(f"says nothing: the others had {f['grabs']} pieces and filled the cache again {f['refills']} times")
    if scene == "kept" and f["telling"] < TELLING:
        why.append(f"says nothing: {f['telling']} requests say something, less than {TELLING}; {f['silent']} do not")
    if scene == "books":
        if f["answer"] == "ok" and not f["killed"]:
            why.append("says nothing: none was killed on its way")
        for when, (begun, over), all_ in (("half way", f["over"][:2], STARTS), ("at the end", f["over"][2:], 2 * STARTS)):
            if over != all_:
                why.append(f"says nothing: {when} it was read with {begun} programs begun and {over} over, not {all_}")
        if f["then"] + 4096 < f["half"] or (min(f["half"], f["then"]) + 4096 < f["was"] and not f["linux"]):
            why.append(f"MemAvailable was {f['was']} KiB, then {f['half']}, and is {f['then']}")
    if scene == "rescue":
        if f["own"] or not f["took"]:
            why.append(f"says nothing: root's other program took {f['took']} MiB and was itself refused {f['own']} times")
        if any(p != f["asker"] for p in f["for"]):
            why.append("says nothing: a program was ended for root's other program")
        if sorted(f["programs"]) != ["lived", "signal 9"] or f["ended"] != 1:
            why.append(f"of the two ordinary programs: {', '.join(f['programs'])}; {f['ended']} ended, not one")
    if scene in ("both", "rootbig") and f["want"] <= f["free"] + max(f["grew"], HOG if scene == "both" else 0):
        why.append(f"says nothing: {f['want']} KiB could be had without both")
    if scene == "both" and f["want"] + KEPT > f["free"] + f["grew"] + HOG:
        why.append(f"says nothing: {f['want']} KiB are more than both can give")
    if scene == "rootbig" and f["want"] <= 262144:
        why.append(f"says nothing: {f['want']} KiB are not more than 256 MiB")
    if scene == "lines":
        if f["available"] < f["free"] + f["grew"] // 2:
            why.append(f"MemAvailable is {f['available']} KiB with {f['free']} free and {f['grew']} of cache: the cache is left out")
        if not 8192 <= f["shmem"] <= 8192 + 256:
            why.append(f"8192 KiB in a file in memory, and Shmem grew by {f['shmem']}" if f["shmem"] >= 0 else "no Shmem line")
    if scene == "cover":
        if f["answer"] != "ok" and not (f["answer"] == "ENOMEM" and f["got"] == 0 and kept):
            why.append(f"{f['answer']} after {f['got']} KiB, and the cache went from {f['grew']} KiB to {f['after']}")
    elif scene in ("large", "rootbig"):
        if scene == "large" and f["want"] <= f["total"]:
            why.append("says nothing: it asked for no more than the machine has")
        if f["answer"] != "ENOMEM" or f["got"]:
            why.append(f"asked for {f['want']} KiB of {f['total']}: {f['answer']} after {f['got']}, not ENOMEM")
        if not kept:
            why.append(f"the cache went from {f['grew']} KiB to {f['after']} for a request that cannot be met")
    elif f["answer"] != "ok" or f["got"] != f["want"]:
        why.append(f"asked for {f['want']} KiB with {f['low'] or f['free']} free and {f['grew']} of cache: "
                   f"{f['answer']} after {f['got']}{NOT.get(f['stopped'], '')}, "
                   f"and the cache still held {f['after']}")
    if scene == "both":  # the cache first, and then the one program that must go
        if f["bystander"] != "signal 9" or f["ended"] != 1:
            why.append(f"the ordinary program beside it: {f['bystander']}, and {f['ended']} were ended, not that one")
        if f["after"] * 2 > f["grew"]:
            why.append(f"{f['after']} KiB of {f['grew']} are still in the cache")
    elif f["bystander"] not in ("", "lived"):
        why.append(f"the ordinary program beside it: {f['bystander']}")
    if f["ended"] and scene not in ("both", "rescue"):
        why.append(f"the kernel says {f['ended']} times that a program was ended")
    if f["right"] != f["files"] or (not f["files"] and scene != "rescue"):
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
    had = f"{f['want']} KiB refused" if f["answer"] != "ok" else f"{f['got']} KiB had"
    return 0, (f"PASS {row}: {had} with {f['low'] or f['free']} free and {f['grew']} of cache, which then held {f['after']}; "
               f"{f['files']} files read right" + (f"; {f['ran']} of {f['programs-of']} programs ran" if scene == "turn" else "")
               + ("; the program beside it lived" if f["bystander"] == "lived" else ""))


LINUX = "[    0.0] Linux version 6.8.0 (x)\n"
KILLED = "user: gives pid 1: out of memory: ended gives pid 3 of user 1000, which held 66000 KiB\n"


def boots(texts, scene):
    """Several boots of one scene: a red one is red; one that says nothing is passed by, and BOOTS must be left."""
    said = [line(t, scene) for t in texts]
    told = [(rc, s) for rc, s in said if not (rc and ("says nothing" in s or ": no `" in s))]
    red = [s for rc, s in told if rc]
    if red:
        return 1, f"FAIL {ROWS[scene]}: {len(red)} of {len(told)} boots: {red[0].split(': ', 1)[1]}"
    if len(told) < BOOTS:
        return 1, f"FAIL {ROWS[scene]}: {len(told)} of {len(texts)} boots say something, less than {BOOTS}"
    return 0, f"PASS {ROWS[scene]}: {len(told)} of {len(texts)} boots say something, all green"


def made(scene, **c):
    d = dict(free=110000, grew=60000, want=140000, got=140000, answer="ok", after=30000, right=40, files=40, by="lived", more="",
             made=5000, refused=0, available=165000, shmem=8192, at="nothing", grabs=4000, refills=30, telling=200, no=0, silent=7,
             good=10, ran=20, begun=30, killed=12, was=160000, half=159000, then=159500, over="30 begun and 30 over, then 60 and 60", asker=1,
             took=3, own=0, programs="lived, signal 9", held=102800, low=7168)
    scene = "open" if scene == "cover" else scene
    if scene == "fits":
        d.update(want=55000, got=55000, after=60000)
    if scene in LOW:
        d.update(want=64, got=64)
    if scene == "exec":
        d.update(want=24576, got=24576)
    if scene == "kept":
        d.update(want=12800, got=12800)
    if scene in ("turn", "books"):
        d.update(want=40960, got=40960)
    if scene == "rescue":
        d.update(want=57344, got=57344, grew=0, after=0, files=0, right=0, more=KILLED)
    if scene == "exec96":
        d.update(want=98304, got=98304, grew=120000, after=10000)
    if scene == "lines":
        d.update(want=148500, got=148500)
    if scene == "both":
        d.update(want=194576, got=194576, after=2000, by="signal 9", more=KILLED)
    if scene == "rootbig":
        d.update(free=300000, grew=120000, want=444576, got=0, answer="ENOMEM", after=120000)
    if scene == "large":
        d.update(want=305536, got=0, answer="ENOMEM", after=60000)
    d.update(c)
    s = f"gives: {scene} "
    made_, held = scene == "mapped", scene in LOW
    return ((f"{s}made {d['made']} files in memory\n" if made_ else "")
            + (f"{s}shmem +{d['shmem']}\n" if scene == "lines" else "")
            + f"{s}begins: total 240000 free 170000 cached 100\n"
            + f"{s}read {d['files']} files: cached +{d['grew']} free {d['free']}\n"
            + (f"{s}touches refused: {d['refused']}\n" if made_ else "")
            + (f"{s}root holds {d['held']} free {d['low']}\n" if held else "")
            + (f"{s}available {d['available']}\n" if scene == "lines" else "")
            + (f"{s}stopped at: {d['at']}\n" if scene in ("exec", "exec96") else "")
            + (f"{s}others: {d['grabs']} grabs {d['refills']} refills\n"
               f"{s}requests: {d['telling']} telling, {d['no']} refused; {d['silent']} say nothing\n" if scene == "kept" else "")
            + (f"{s}rounds 10: with one that ran {d['good']}\n{s}programs 20: that ran to their end {d['ran']}\n" if scene == "turn" else "")
            + (f"{s}starts 60: processes {d['begun']} killed {d['killed']}\n{s}read with {d['over']}\n{s}available {d['was']} then {d['half']} then {d['then']}\n"
               if scene == "books" else "")
            + (f"{s}taker: {d['took']} MiB, refused {d['own']}\n{s}pids: asker {d['asker']} taker 6\n"
               f"{s}programs: {d['programs']}\n" if scene == "rescue" else "")
            + f"{s}asked {d['want']} got {d['got']}: {d['answer']}; cached now +{d['after']}\n"
            + (f"{s}bystander: {d['by']}\n" if scene in BESIDE else "")
            + f"{s}files right: {d['right']} of {d['files']}\n{s}end\n" + d["more"])


def selftest():
    cases = [(s, {}, 0) for s in ROWS]
    cases += [("user", dict(answer="ENOMEM", got=0, after=60000), 1), ("user", dict(answer="signal 11", got=90000), 1),
              ("user", dict(grew=9000), 1), ("user", dict(want=100000, got=100000), 1), ("user", dict(right=39), 1),
              ("user", dict(files=0, right=0), 1), ("user", dict(got=139996), 1), ("user", dict(answer="ended", got=9), 1),
              ("root", dict(by="signal 9"), 1), ("root", dict(by="status 1"), 1),
              ("root", dict(more=KILLED), 1),
              ("exec", dict(answer="ENOMEM", got=0, at="fork"), 1), ("exec", dict(answer="ENOMEM", got=0, at="exec"), 1),
              ("exec", dict(answer="signal 7", got=0), 1), ("exec", dict(grew=20000), 1), ("exec", dict(low=8192), 1),
              ("exec96", dict(answer="ENOMEM", got=0, at="exec", after=40000), 1), ("exec96", dict(grew=100000), 1),
              ("kept", dict(answer="ENOMEM", got=12736, no=1), 1), ("kept", dict(telling=99, silent=1900), 1),
              ("kept", dict(telling=100, silent=1900), 0), ("kept", dict(answer="ENOMEM", got=0, grabs=0), 1),
              ("kept", dict(grabs=0), 1), ("kept", dict(refills=3), 1),
              ("turn", dict(answer="ENOMEM", got=36864, good=9), 1), ("turn", dict(ran=10), 1), ("turn", dict(ran=14), 1),
              ("turn", dict(ran=15), 0), ("turn", dict(ran=10, more=LINUX), 0), ("turn", dict(grew=90000), 1),
              ("turn", dict(grew=40000), 1), ("books", dict(then=150000), 1),
              ("books", dict(half=150000, then=150000), 1), ("books", dict(half=150000, then=150000, more=LINUX), 0),
              ("books", dict(half=150000, then=140000, more=LINUX), 1), ("books", dict(killed=0), 1),
              ("books", dict(half=120000, over="25 begun and 24 over, then 60 and 60"), 1), ("books", dict(over="25 begun and 24 over, then 60 and 60"), 1),
              ("books", dict(over="30 begun and 30 over, then 58 and 57"), 1), ("books", dict(half=120000), 1),
              ("books", dict(answer="ENOMEM", got=0, begun=0, killed=0), 1),
              ("rescue", dict(programs="signal 9, signal 9", more=KILLED * 2), 1), ("rescue", dict(own=1), 1),
              ("rescue", dict(took=0), 1), ("rescue", dict(answer="ENOMEM", got=0), 1),
              ("rescue", dict(programs="lived, lived", more=""), 1),
              ("open", dict(answer="ENOMEM", got=0, after=60000), 1),
              ("cover", dict(answer="ENOMEM", got=0, after=60000), 0), ("cover", dict(answer="ENOMEM", got=0, after=45000), 1),
              ("cover", dict(answer="signal 7", got=100, after=60000), 1),
              ("both", dict(answer="ENOMEM", got=0, after=60000, by="lived", more=""), 1),
              ("both", dict(answer="ENOMEM", got=0), 1), ("both", dict(after=60000), 1), ("both", dict(more=KILLED * 2), 1),
              ("both", dict(want=172000, got=172000), 1), ("both", dict(want=230000, got=230000), 1),
              ("rootbig", dict(after=0), 1), ("rootbig", dict(by="signal 9", more=KILLED), 1),
              ("rootbig", dict(answer="ok", got=444576), 1), ("rootbig", dict(free=100000, want=244576), 1),
              ("lines", dict(available=110000, want=99000, got=99000), 1), ("lines", dict(shmem=-1), 1),
              ("lines", dict(shmem=0), 1), ("lines", dict(answer="ENOMEM", got=0), 1),
              ("root", dict(more="[    3.1] Out of memory: Killed process 40 (gives)\n"), 1), ("fits", dict(answer="ENOMEM", got=0), 1),
              ("mapped", dict(made=2048), 1), ("mapped", dict(refused=3), 1),
              ("mapped", dict(answer="ENOMEM", got=0, after=60000), 1),
              ("reserve", dict(answer="ENOMEM", got=0, after=60000), 1), ("reserve", dict(held=0), 1), ("reserve", dict(low=8192), 1),
              ("reserve", dict(low=12000, more=LINUX), 0),
              ("inside", dict(answer="EFAULT", got=0), 1), ("inside", dict(answer="short", got=8), 1),
              ("inside", dict(answer="EINVAL", got=0), 1), ("inside", dict(low=9000), 1),
              ("large", dict(after=100), 1), ("large", dict(answer="ok", got=305536), 1), ("large", dict(want=230000), 1),
              ("large", dict(answer="signal 9", got=9), 1)]
    bad = 0
    for k, (scene, c, want) in enumerate(cases):
        rc, said = line(made(scene, **c), scene)
        if rc != want:
            bad += 1
            print(f"gives.py selftest FAIL: case {k} {scene} {c}: {said}")
    ok, red, mute = made("rescue"), made("rescue", programs="signal 9, signal 9", more=KILLED * 2), made("rescue", took=0)
    other = made("rescue", programs="signal 9, signal 9", more=KILLED.replace("pid 1:", "pid 6:") + KILLED)
    several = (([ok] * 8, 0), ([ok] * 6 + [other] * 2, 0), ([ok] * 5 + [other] * 3, 1),
               ([ok] * 6 + [mute] * 2, 0), ([ok] * 5 + [mute] * 3, 1), ([mute] * 8, 1),
               ([ok] * 7 + [red], 1), ([ok] * 5 + [""] * 3, 1))
    for k, (texts, want) in enumerate(several):
        if boots(texts, "rescue")[0] != want:
            bad += 1
            print(f"gives.py selftest FAIL: several boots, case {k}")
    for scene in ROWS:
        whole = made(scene).splitlines()
        for i in range(len(whole)):
            if line("\n".join(whole[:i] + whole[i + 1:]), scene)[0] != 1:
                bad += 1
                print(f"gives.py selftest FAIL: {scene} without its line {i + 1}")
    print(f"gives.py selftest: {'FAIL' if bad else 'ok'} ({len(cases)} cases, {len(several)} of several boots, and each line missing)")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    if sys.argv[1:2] == ["--boots"] and len(sys.argv) > 3 and sys.argv[2] in ROWS:
        rc, said = boots([open(p, encoding="utf-8", errors="replace").read() for p in sys.argv[3:]], sys.argv[2])
        print(said)
        sys.exit(rc)
    if len(sys.argv) != 3 or sys.argv[2] not in ROWS:
        sys.exit("usage: gives.py LOG " + "|".join(ROWS) + " | --selftest")
    rc, said = line(open(sys.argv[1], encoding="utf-8", errors="replace").read(), sys.argv[2])
    print(said)
    sys.exit(rc)
