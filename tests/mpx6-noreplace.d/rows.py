#!/usr/bin/env python3
"""tests/mpx6-noreplace.d/rows.py: the rows of user/elf/noreplace.c, renameat2 with RENAME_NOREPLACE.

  rows.py IMAGES TIERS LEGS      tests/mpx6-noreplace runs it: IMAGES its build directory
  rows.py --selftest             made-up transcripts, each with the rows it must turn red

IMAGES/linux-*.txt are this host's Linux, IMAGES/TIER/LEG-BOOT.serial.log the boots. Each `run N: /bin/noreplace ...` of a boot
is judged alone: every line the program printed, but those that start with `~`, must be Linux's for the same case. So the rows
of `cases` need no list here: a row is the case's name up to its first comma or colon.

  N-LINUX     Linux answers the same in memory and on this host's disk, and its races are exact; a rename onto `/` it answers by
              whether that is of the same file system, so linux-top.txt, a run on that one, gives the other answer
  N-CONTROL   on Linux, the program that looks first and renames after loses files, and the race rows see it
  N-<CASE>    a line of `cases`, in memory and on each volume: FREE TAKEN SAME MISSING NOWHERE INTO DOTS SLASH CROSS FLAGS PERM ...
  N-RACE N-CREATE N-PLAIN N-UNLINK   the four races, every count exact, whoever wins
  N-RACED     at least half of a race's rounds had two calls at once, on more than one processor: else NO-READING, which is no pass
  N-LOOK      the program that looks first loses files on PAX too
  N-UNREAD    a directory that cannot be read is an error, never a free name
  N-RO        a volume mounted read-only: nothing is moved
  N-KIND      a taken name on devtmpfs, devpts, proc, sysfs and tmpfs, and a rename between two file systems, tmpfs ones included
  N-EXCHANGE  RENAME_EXCHANGE is refused by name, once for each time it or an unknown flag was asked
  N-END       each command ended with status 0, the run list ended, no panic
  N-FSCK      each volume is clean after the boot (IMAGES/TIER/LEG-BOOT.fsck, written by the suite)
"""
import os
import re
import sys

ESC = re.compile(r"\x1b\[[0-9;?=<>]*[A-Za-z]|\x1b[()][A-Za-z0-9]|\x1b[c78DEHM=>]|\r")
RACES = {"race, four to one free name": "N-RACE", "race, against a new name": "N-CREATE", "race, against a plain rename": "N-PLAIN", "race, against a removal": "N-UNLINK",
         "race": "N-RACE-END"}
REFUSED = re.compile(r"^user: noreplace pid \d+ syscall 316: refused: a renameat2 flag \(RENAME_EXCHANGE, RENAME_WHITEOUT\), -22$", re.M)
ASKED = 4  # the flags of `cases` that PAX refuses by name: 1 and 2, 8, 1 and 0x80000000, 2


def norm(text):
    return ESC.sub("", text)


def own(lines):
    """The program's lines, the kernel's own taken out."""
    return [l for l in lines if l and not re.match(r"(user|PAX|tree|unix|fstab|ext2|cpus|frames|net|run|init|block|klock|PANIC)\b", l)]


def blocks(text):
    """[(the command, its lines)] of a boot."""
    out = []
    for l in text.split("\n"):
        m = re.match(r"run(?: \d+)?: (/bin/\S.*)\Z", l)
        if m:
            out.append((m[1], []))
        elif re.match(r"run: \d+ commands\Z", l):
            break
        elif out:
            out[-1][1].append(l)
    return out


def row_of(line):
    head = line.split(":")[0]
    return RACES.get(head) or "N-" + re.split(r"[,:]", line)[0].strip().upper().replace(" ", "-")


def roots(sides):
    """{"dots, onto /, of this file system" or ", of another": its lines on Linux}: what is asked of `/` depends on where the test's directory is."""
    out = {}
    for lines in sides.values():
        for l in lines:
            if l.startswith("dots, onto /, "):
                out.setdefault(l.split(":")[0], set()).add(l)
    return out


def compare(got, want, onto={}):
    """{row: reasons}: the lines that are not Linux's, by row, in the order they come. `onto`: `roots`."""
    g, w = [l for l in got if l[0] != "~"], [l for l in want if l[0] != "~"]
    for i in range(min(len(g), len(w))):
        if w[i].startswith("dots, onto /, "):
            w[i] = min(onto.get(g[i].split(":")[0], {w[i]}))
    why = {row_of(l): [] for l in w}
    for i in range(max(len(g), len(w))):
        a, b = g[i] if i < len(g) else None, w[i] if i < len(w) else None
        if a != b:
            why.setdefault(row_of(b if b is not None else a), []).append(f"{a!r}, on Linux {b!r}")
    return why


def exact(lines, rounds):
    """What is wrong with the races' counts, whatever Linux said."""
    want = {"N-RACE": f"{rounds} rounds; answered 0 {rounds}, EEXIST {3 * rounds}, else 0; one alone each round: yes; the winner's bytes {rounds} times; files lost 0",
            "N-CREATE": f"{rounds} rounds; one of the two and the other EEXIST {rounds} times; the name is the winner's {rounds} times; the file where its answer says {rounds} times",
            "N-PLAIN": f"{rounds} rounds; the plain one 0 {rounds} times and its bytes at the end {rounds} times; the other's file where its answer says {rounds} times",
            "N-UNLINK": f"{rounds} files made; placed or kept {rounds}, else 0; each one placed was removed or is left: yes", "N-RACE-END": "nothing is left: yes"}
    why = {r: [] for r in want}
    seen = {row_of(l): l.split(": ", 1)[1] for l in lines if l.startswith("race") and ": " in l and l != "race: done"}
    for r, w in want.items():
        if seen.get(r) != w:
            why[r].append(f"{seen.get(r)!r}, not {w!r}")
    return why


def raced(lines):
    """[(the race, rounds with two calls at once, rounds)]."""
    return [(m[1], int(m[2]), int(m[3])) for m in (re.match(r"~raced, (.*): (\d+) of (\d+)\Z", l) for l in lines) if m]


def lost(lines):
    """Whether the first race's line says that files were lost and that two were told 0."""
    m = re.search(r"answered 0 (\d+), .*one alone each round: (yes|NO); .*files lost (\d+)", "\n".join(lines))
    return bool(m and m[2] == "NO" and int(m[3]) > 0)


# A taken name on each file system (RENAME_NOREPLACE: EEXIST), a name of another one (EXDEV): the same on Linux.
KINDS = {"devtmpfs": "EEXIST", "devtmpfs, one name": "EEXIST", "devpts": "EEXIST", "proc": "EEXIST", "sysfs": "EEXIST", "between two of them": "EXDEV",
         "tmpfs, a name that is taken": "EEXIST", "tmpfs, a free name": "0", "tmpfs, from it": "EXDEV", "tmpfs, into it": "EXDEV", "tmpfs, to another tmpfs": "EXDEV",
         "tmpfs, onto the . of one": "EXDEV", "tmpfs, what is left": "'one' 'two' 'four'"}


def kind_rows(lines, host):
    """[(row, reasons)]; on the host a file system that is read-only, or a tmpfs that cannot be mounted, is passed by name."""
    got = dict(l[len("kind, "):].split(": ", 1) for l in lines if l.startswith("kind, ") and ": " in l)
    out = []
    for name, want in KINDS.items():
        here = got.get(name)
        if host and (here == "read-only here" or (name.startswith("tmpfs") and got.get("tmpfs") == "cannot mount here")):
            continue
        out.append(("N-KIND " + name, [] if here == want else [f"{here!r}, not {want!r}"]))
    return out


def linux_rows(sides):
    """sides: {name: the lines}: memory, disk, top, race, twostep."""
    out, onto = [], roots(sides)
    why = compare(sides["disk"], sides["memory"], onto)
    bad = [f"{r}: {w[0]}" for r, w in why.items() if w]
    bad += [f"{r}: {w[0]}" for r, w in exact(sides["race"], 2000).items() if w]
    if sorted(len(v) for v in onto.values()) != [1, 1]:
        bad.append(f"onto /, of this file system and of another, one answer each: {sorted(onto.items())}")
    if len([l for l in sides["memory"] if l[0] != "~"]) < 50:
        bad.append(f"only {len(sides['memory'])} lines of cases")
    out.append(("N-LINUX", bad))
    kinds = kind_rows(sides.get("kinds", []), True)
    out.append(("N-LINUX-KINDS", [f"{r}: {w[0]}" for r, w in kinds if w] + ([] if any(r == "N-KIND between two of them" for r, _ in kinds) else ["no lines"])))
    out.append(("N-CONTROL", [] if lost(sides["twostep"]) else [f"it lost none: {sides['twostep'][:1]}"]))
    return out


def boot_rows(text, sides, smp, fsck):
    """[(row, reasons)] of one boot."""
    text, out = norm(text), []
    add = lambda row, why: out.append((row, why))
    found, asked = blocks(text), 0
    for cmd, lines in found:
        w, mine = cmd.split(" ")[1:], own(lines)
        where = " " + w[1] if len(w) > 1 else ""
        pid = next((m[1] for m in (re.match(r"user: exec pid (\d+) ", l) for l in lines) if m), None)
        ended = [l for l in lines if pid and re.match(rf"user: \S+ pid {pid} (exit_group|exit) 0 after ", l)]
        add("N-END" + where, [] if ended and mine[-1:] == [f"{w[0]}: done"] else [f"{cmd}: it did not end with status 0 and its last line: {mine[-1:]}"])
        if w[0] == "cases":
            asked += ASKED
            for row, why in compare(mine, sides["memory"], roots(sides)).items():
                add(row + where, why)
        elif w[0] == "race" and "twostep" in w:
            if smp > 1:
                add("N-LOOK" + where, [] if lost(mine) else [f"it lost none: {mine[:1]}"])
        elif w[0] == "race":
            for row, why in exact(mine, int(w[2])).items():
                add(row + where, why)
            if smp > 1:
                got = raced(mine)
                add("N-RACED" + where, [f"NO-READING: {n} of {of} rounds, {what}" for what, n, of in got if 2 * n < of] + ([] if len(got) == 3 else [f"{len(got)} readings, not 3"]))
        elif w[0] == "kinds":
            for row, why in kind_rows(mine, False):
                add(row, why)
        elif w[0] == "unread":
            want = ["~unread, into a directory that cannot be read: EIO with the flag, EIO without", "~unread, the file is where it was: a file 'a' links 1", "~unread, into one that can: 0"]
            add("N-UNREAD", [] if mine[:3] == want else [repr(mine[:3])])
        elif w[0] == "ro":
            ok = re.match(r"~ro, a free name: EROFS; a taken one: (EROFS|EEXIST); a is a file 'a' links 1\Z", (mine or [""])[0])
            add("N-RO", [] if ok else [repr(mine[:1])])
    if asked:
        n = len(REFUSED.findall(text))
        add("N-EXCHANGE", [] if n == asked and "~exchange: EINVAL" in text.split("\n") else [f"refused by name {n} times, not {asked}"])
    end = [] if re.search(rf"^run: {len(found)} commands$", text, re.M) and found else ["the run list did not end"]
    p = re.search(r"^PANIC.*", text, re.M)
    add("N-END", end + ([p[0][:200]] if p else []))
    for l in fsck.splitlines():
        name, _, status = l.partition(" ")
        add("N-FSCK " + name, [] if status == "0" else [f"e2fsck -fn exit {status}"])
    return out


def report(tag, rows):
    red = 0
    for row, why in rows:
        red += bool(why)
        print(f"{'FAIL' if why else 'PASS'} {row} {tag}" + (": " + "; ".join(why)[:900] if why else ""))
    return red


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def main(images, tiers, legs):
    sides = {n: own(read(os.path.join(images, f"linux-{n}.txt")).split("\n")) for n in ("memory", "disk", "top", "race", "twostep", "kinds")}
    red = report("linux", linux_rows(sides))
    boots = 0
    for tier in tiers.split():
        for leg in legs.split():
            for boot, smp in (("main", 4), ("one", 1), ("unread", 1)):
                base = os.path.join(images, tier, f"{leg}-{boot}")
                if os.path.exists(base + ".skip"):
                    print(f"SKIP {tier} {leg} {boot}: {read(base + '.skip').strip()}")
                    continue
                boots += 1
                rc = read(base + ".rc").strip()
                red += report(f"{tier} {leg} {boot}", boot_rows(read(base + ".serial.log"), sides, smp, read(base + ".fsck")) + [("N-HALT", [] if rc == "0" else [f"qemu-halt {rc or 'did not run'}"])])
    if not boots:
        print("FAIL: no boot was read")
        red += 1
    print(f"mpx6-noreplace rows: {red} red in {boots} boots")
    return 1 if red else 0


# --- its own proof ---------------------------------------------------------------------------------------
def made_race(rounds, four=None):
    return [f"race, four to one free name: " + (four or f"{rounds} rounds; answered 0 {rounds}, EEXIST {3 * rounds}, else 0; one alone each round: yes; the winner's bytes {rounds} times; files lost 0"),
            f"~raced, four: {rounds - 3} of {rounds}",
            f"race, against a new name: {rounds} rounds; one of the two and the other EEXIST {rounds} times; the name is the winner's {rounds} times; the file where its answer says {rounds} times",
            f"~raced, against a new name: {rounds - 9} of {rounds}",
            f"race, against a plain rename: {rounds} rounds; the plain one 0 {rounds} times and its bytes at the end {rounds} times; the other's file where its answer says {rounds} times",
            f"~raced, against a plain rename: {rounds - 9} of {rounds}", f"race, against a removal: {rounds} files made; placed or kept {rounds}, else 0; each one placed was removed or is left: yes",
            "~raced, against a removal: 700 kept, 1300 removed", "race: nothing is left: yes", "race: done"]


LOST = "300 rounds; answered 0 1100, EEXIST 100, else 0; one alone each round: NO; the winner's bytes 3 times; files lost 800"
CASES = ["free, a file: 0; the old name: none; the new: a file 'old' links 1", "taken, a file onto a file: EEXIST; the old name: a file 'old' links 1; the new: a file 'kept' links 2; nothing changed",
         "taken, a directory onto an empty one: EEXIST; the old name: a directory; the new: a directory; nothing changed",
         "same, two names of one file: EEXIST; the old name: a file 'kept' links 2; the new: a file 'kept' links 2; nothing changed", "cross, a free name: EXDEV",
         "flags, 8: EINVAL; the old name: a file 'old' links 1; the new: none; nothing changed"] + ["dots, onto /, of another: EXDEV"] + [f"dots, number {k}: EEXIST" for k in range(46)] + ["the directory is empty at the end: yes", "cases: done"]


def made_boot(cmds, **bad):
    """A boot of these commands; bad: {'cases': lines, 'race': lines, 'refused': n, 'status': n, 'more': text}."""
    out = ["PAX: up", "fstab: /dev/vda on /v2: ext2, read-write"]
    body = {"cases": bad.get("cases", CASES[:-1] + ["~exchange: EINVAL"] + CASES[-1:]), "race": bad.get("race", made_race(2000)), "twostep": bad.get("twostep", made_race(300, LOST)),
            "unread": bad.get("unread", ["~unread, into a directory that cannot be read: EIO with the flag, EIO without", "~unread, the file is where it was: a file 'a' links 1",
                                         "~unread, into one that can: 0", "unread: done"]),
            "ro": bad.get("ro", ["~ro, a free name: EROFS; a taken one: EEXIST; a is a file 'a' links 1", "ro: done"])}
    for k, c in enumerate(cmds, 1):
        w = c.split(" ")
        out += [f"run {k}: {c}", f"user: exec pid {k * 50} cr3 0x1"] + body["twostep" if "twostep" in w else w[1]]
        if w[1] == "cases":
            out += ["user: noreplace pid 9 syscall 316: refused: a renameat2 flag (RENAME_EXCHANGE, RENAME_WHITEOUT), -22"] * bad.get("refused", ASKED)
        out += [f"user: noreplace pid {k * 50} exit_group {bad.get('status', 0)} after 3 runs", "user: frames free 5 before, 4 with 1 processes, 5 after"]
    return "\r\n".join(out + [bad.get("more", ""), f"run: {bad.get('ran', len(cmds))} commands", "halt", ""])


def selftest():
    same_fs = ["dots, onto /, of this file system: EEXIST" if l.startswith("dots, onto /") else l for l in CASES]
    sides = {"kinds": [f"kind, {k}: {v}" for k, v in KINDS.items()], "memory": CASES, "disk": CASES, "top": same_fs, "race": made_race(2000), "twostep": made_race(300, LOST)}
    cmds = ["/bin/noreplace cases /t /v2", "/bin/noreplace cases /v2 /t", "/bin/noreplace race /t 2000", "/bin/noreplace race /t 300 twostep", "/bin/noreplace unread /u", "/bin/noreplace ro /ro"]
    change = lambda a, b: [l.replace(a, b) if a in l else l for l in CASES[:-1] + ["~exchange: EINVAL"] + CASES[-1:]]
    race = lambda k, a, b: [l.replace(a, b) if i == k else l for i, l in enumerate(made_race(2000))]
    both = lambda *r: sorted(x + w for x in r for w in (" /t", " /v2"))
    red = lambda text, smp=4, fsck="v2 0\nv3 0\n": sorted({r for r, w in boot_rows(text, sides, smp, fsck) if w})
    taken = CASES[1]
    cases = [
        ("all as it should be", red(made_boot(cmds)), []), ("with one processor no reading is wanted", red(made_boot(cmds, race=race(1, "1997", "0")), 1), []),
        ("a file is replaced", red(made_boot(cmds, cases=change(taken, "taken, a file onto a file: 0; the old name: none; the new: a file 'old' links 1"))), both("N-TAKEN")),
        ("in memory `/` is of this file system", red(made_boot(cmds, cases=change("dots, onto /, of another: EXDEV", same_fs[6]))), []),
        ("onto /, the other answer", red(made_boot(cmds, cases=change("dots, onto /, of another: EXDEV", "dots, onto /, of another: EEXIST"))), both("N-DOTS")),
        ("two names answer 0", red(made_boot(cmds, cases=change("same, two names of one file: EEXIST", "same, two names of one file: 0"))), both("N-SAME")),
        ("something changed", red(made_boot(cmds, cases=change("nothing changed", "SOMETHING CHANGED"))), both("N-FLAGS", "N-SAME", "N-TAKEN")),
        ("a line too few", red(made_boot(cmds, cases=[l for l in CASES if not l.startswith("the directory")])), sorted(both("N-THE-DIRECTORY-IS-EMPTY-AT-THE-END", "N-CASES") + ["N-EXCHANGE"])),
        ("two win", red(made_boot(cmds, race=race(0, "answered 0 2000", "answered 0 2001"))), ["N-RACE /t"]), ("a file is lost", red(made_boot(cmds, race=race(0, "lost 0", "lost 1"))), ["N-RACE /t"]),
        ("a made name is replaced", red(made_boot(cmds, race=race(2, "winner's 2000", "winner's 1999"))), ["N-CREATE /t"]),
        ("the plain one's bytes are gone", red(made_boot(cmds, race=race(4, "at the end 2000", "at the end 1990"))), ["N-PLAIN /t"]),
        ("one placed is nowhere", red(made_boot(cmds, race=race(6, "left: yes", "left: NO"))), ["N-UNLINK /t"]), ("nothing raced", red(made_boot(cmds, race=race(1, "1997", "999"))), ["N-RACED /t"]),
        ("the look-first program loses none", red(made_boot(cmds, twostep=made_race(300))), ["N-LOOK /t"]), ("an unreadable directory is free", red(made_boot(cmds, unread=["~unread: 0"])), ["N-END /u", "N-UNREAD"]),
        ("a read-only volume is changed", red(made_boot(cmds, ro=["~ro, a free name: 0; a taken one: EEXIST; a is none", "ro: done"])), ["N-RO"]),
        ("a flag is taken", red(made_boot(cmds, refused=3)), ["N-EXCHANGE"]), ("a panic", red(made_boot(cmds, more="PANIC files: x")), ["N-END"]), ("cut", red(made_boot(cmds, ran=5)), ["N-END"]),
        ("ended 1", red(made_boot(cmds[:1], status=1)), ["N-END /t"]), ("nothing", red(""), ["N-END"]), ("a volume is not clean", red(made_boot(cmds), 4, "v2 4\nv3 0\n"), ["N-FSCK v2"]),
        ("Linux", [r for r, w in linux_rows(sides) if w], []), ("Linux, its disk differs", [r for r, w in linux_rows(dict(sides, disk=change("cross, a free name: EXDEV", "cross, a free name: EINVAL"))) if w], ["N-LINUX"]),
        ("Linux, its disk is that of /", [r for r, w in linux_rows(dict(sides, disk=same_fs)) if w], []), ("Linux, never of this file system", [r for r, w in linux_rows(dict(sides, top=[])) if w], ["N-LINUX"]),
        ("Linux, the control loses none", [r for r, w in linux_rows(dict(sides, twostep=made_race(300))) if w], ["N-CONTROL"]),
        ("Linux, no such call", [r for r, w in linux_rows(dict(sides, memory=["cases: done"], disk=["cases: done"])) if w], ["N-LINUX"])]
    kl = [f"kind, {k}: {v}" for k, v in KINDS.items()]
    kred = lambda lines, host=False: [r for r, w in kind_rows(lines, host) if w]
    cases += [("each file system as Linux", kred(kl), []), ("devtmpfs answers EXDEV", kred([kl[0].replace("EEXIST", "EXDEV")] + kl[1:]), ["N-KIND devtmpfs"]),
              ("a kind is missing", kred(kl[:3] + kl[4:]), ["N-KIND proc"]),
              ("a host passes what it cannot ask", kred(kl[:4] + ["kind, sysfs: read-only here", kl[5], "kind, tmpfs: cannot mount here"], True), []),
              ("PAX passes nothing", kred(kl[:4] + ["kind, sysfs: read-only here"] + kl[5:]), ["N-KIND sysfs"])]
    bad = [f"{n}: red {g}, not {w}" for n, g, w in cases if g != w]
    for b in bad:
        print("selftest FAIL: " + b)
    print(f"rows.py selftest: {'FAIL' if bad else 'ok'} ({len(cases)} cases)")
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--selftest"]:
        sys.exit(selftest())
    if len(a) != 3:
        print("usage: rows.py IMAGES TIERS LEGS | --selftest", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(*a))
