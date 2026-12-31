#!/usr/bin/env python3
"""tests/mpx6-smp.d/state-words.py: STATE-WORDS: no word of a volume's, a journal's or a device's record is used twice.

kernel/journal keeps a record of JW words for each volume, kernel/ext2 one of VW and kernel/block one of DW for each device. A word is a
number written beside its name, and a name may begin a run (`J_FR_CLIST`, two frames). Nothing but those numbers keeps them apart: a flag
put into the second word of a run compiles, and overwrites a frame's address. (kernel/block's own state frame and flags: block-words.py.)
Red when
  (a) two names are one word, or a word lies inside another name's run;
  (b) a word or a run passes the record's end;
  (c) a name is used as a base (`J_X + ...`) and is in neither RUNS nor READS below, or a listed name is not found;
  (d) a word's number is not a literal, or a record's size is not found: the reader reads nothing.

  state-words.py ROOT        the row for a checkout (exit 1 when red)
  state-words.py --selftest  each clause red and green on made-up records"""
import re
import sys
from pathlib import Path

# module: (its names' prefix, the record's size, {a name that begins a run: its words}, names a report reads on from)
RECORDS = {
    "journal": ("J_", "JW", {"J_UUID": lambda c: 2, "J_FR_LIST": lambda c: 2, "J_FR_CLIST": lambda c: 2, "J_FR_REV": lambda c: 4,
                             "J_FR_SET": lambda c: 8, "J_EXT0": lambda c: 2 * c["EXT_INLINE"]},
                {"J_COMMITS", "J_XN", "J_XMAXC", "J_XDENY", "J_RP2_TX"}),
    "ext2": ("V_", "VW", {}, {"V_BALLOC"}),
    "block": ("D_", "DW", {"D_TYPE": lambda c: 2, "D_UUID": lambda c: 2, "D_STEM": lambda c: 2, "D_NAME": lambda c: c["NAME_MAX"] // 8},
              {"D_READS"}),
}
CONST = re.compile(r"^(?:pub )?const ([A-Z][A-Z0-9_]*): u64 = ([^/\n]*?)\s*(?://.*)?$", re.M)


def judge(module, text):
    """Why a module's record is red, and how many words and runs were read."""
    prefix, size, runs, reads = RECORDS[module]
    why, c = [], {}
    for name, value in CONST.findall(text):
        if re.fullmatch(r"[0-9_]+|0x[0-9a-fA-F_]+", value):
            c[name] = int(value.replace("_", ""), 0)
        elif name.startswith(prefix):
            why.append(f"{name} is not a literal ({value})")
    if size not in c:
        return why + [f"kernel/{module} has no {size}"], 0
    why += [f"{n} is not found" for n in sorted(set(runs) | reads) if n not in c]
    body = "\n".join(line.split("//")[0] for line in text.splitlines())
    for base in sorted(set(re.findall(rf"\b({prefix}[A-Z0-9_]+) \+ ", body)) - set(runs) - reads):
        why.append(f"{base} is used as a run's base and its length is not known here")
    try:
        spans = sorted((at, at + (runs[n](c) if n in runs else 1), n) for n, at in c.items() if n.startswith(prefix))
    except KeyError as e:
        return why + [f"a run's length needs {e}"], 0
    for i, (lo, hi, name) in enumerate(spans):
        if hi > c[size]:
            why.append(f"{name} ends at word {hi}, past the record's {c[size]}")
        why += [f"word {lo2} is {name}'s and {name2}'s" for lo2, _h, name2 in spans[i + 1:] if lo2 < hi]
    return why, len(spans)


def selftest():
    good = {"journal": "const JW: u64 = 128\nconst EXT_INLINE: u64 = 4\nconst J_UUID: u64 = 19 // two\nconst J_FR_LIST: u64 = 29\nconst J_FR_REV: u64 = 31\n"
                       "const J_FR_SET: u64 = 35\nconst J_FR_CLIST: u64 = 44\nconst J_CSTATE: u64 = 46\nconst J_COMMITS: u64 = 48\nconst J_XN: u64 = 74\n"
                       "const J_XMAXC: u64 = 79\nconst J_XDENY: u64 = 84\nconst J_RP2_TX: u64 = 90\nconst J_EXT0: u64 = 108\nfn f() { jw(v, J_FR_CLIST + w) }\n",
            "ext2": "const VW: u64 = 64\nconst V_USED: u64 = 0\nconst V_BALLOC: u64 = 21\n",
            "block": "const DW: u64 = 64\nconst NAME_MAX: u64 = 128\nconst D_READS: u64 = 4\nconst D_TYPE: u64 = 16\nconst D_UUID: u64 = 18\n"
                     "const D_NAME: u64 = 25\nconst D_STEM: u64 = 55\n"}
    for m, text in good.items():
        assert judge(m, text)[0] == [], (m, judge(m, text))

    def red(m, more, say, old="", new=""):
        why = judge(m, good[m].replace(old, new) + more)[0]
        assert len(why) == 1 and say in why[0], (more or old, why)
    red("journal", "const J_XHOLD: u64 = 45\n", "word 45 is J_FR_CLIST's and J_XHOLD's")
    red("journal", "const J_NEW: u64 = 46 // taken\n", "word 46 is ")
    red("journal", "const J_NEW: u64 = 128\n", "past the record's 128")
    red("journal", "const J_NEW: u64 = 60\nfn g() { jw(v, J_NEW + k) }\n", "J_NEW is used as a run's base")
    red("journal", "", "J_FR_SET is not found", "const J_FR_SET: u64 = 35\n")
    red("block", "const D_NEW: u64 = 40\n", "word 40 is D_NAME's and D_NEW's")
    red("ext2", "const V_NEW: u64 = 60 + 1\n", "V_NEW is not a literal (60 + 1)")
    red("ext2", "", "has no VW", "const VW: u64 = 64\n")
    print("PASS STATE-WORDS-SELFTEST: green on three records, red on each clause")


def main():
    if sys.argv[1:] == ["--selftest"]:
        return selftest()
    bad, said = 0, []
    for m in RECORDS:
        why, n = judge(m, (Path(sys.argv[1]) / f"kernel/{m}/{m}.lu").read_text())
        bad += len(why)
        said += [f"kernel/{m}: {w}" for w in why] or [f"kernel/{m} {n} names"]
    print(f"{'FAIL' if bad else 'PASS'} STATE-WORDS: {'; '.join(said)}{'' if bad else ', each word its own'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
