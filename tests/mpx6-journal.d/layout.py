#!/usr/bin/env python3
"""kernel/journal's shared layout, checked statically (#609's JP-layout): which bytes of the run frame (J_FR_RUNS) and
which words of a volume's record each part owns, read from the source's own constants, so that two parts sharing
one frame cannot drift into each other at a rebase.

    layout.py [kernel/journal/journal.lu]

The run frame (4096 bytes):
  [0, RUN_FIRST * 24)                       #609's first runs (24 bytes each);
  [RP2_EXCL_AT, + RP2_NEXCL_MAX * 8)        the extent replay preflight's excluded list, when it is there;
  [RP2_WATCH_AT, + RP2_NWATCH_MAX * 8)      its watched list, when it is there.
The record (JW words): every `const J_…: u64 = N` is a word, or the first of the words its span below names; no two
overlap, and all are below JW. #609's footprint extents inline in the record take EXT_INLINE * 2 words from J_EXT0.

Prints `layout: ok …` or `layout: RED …` (one line a fault), exit 0 or 1.
"""
import re
import sys
from pathlib import Path

# Words a constant names beyond its first (the comments in the source say so; kept here so a change is seen).
SPANS = {"J_UUID": 2, "J_FR_LIST": 2, "J_FR_CLIST": 2, "J_FR_REV": 4, "J_FR_SET": 8}


def main(argv):
    src = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parents[2] / "kernel/journal/journal.lu")
    text = src.read_text()
    consts = {m[1]: int(m[2], 0) for m in re.finditer(r"^(?:pub )?const (\w+): u64 = (0x[0-9a-fA-F]+|\d+)\b", text, re.M)}
    bad = []
    jw = consts.get("JW")
    if jw is None:
        bad.append("no JW")
    # the record's words
    spans = dict(SPANS)
    if "J_EXT0" in consts:
        spans["J_EXT0"] = 2 * consts.get("EXT_INLINE", 0)
    words = {}
    for name, w in consts.items():
        if not name.startswith("J_"):
            continue
        n = spans.get(name, 1)
        for k in range(w, w + n):
            if k in words:
                bad.append(f"record word {k}: {words[k]} and {name}")
            words[k] = name
        if jw is not None and w + n > jw:
            bad.append(f"{name} (words {w} to {w + n - 1}) past JW {jw}")
    if jw is not None and jw * consts["JVOLS"] * 8 > consts["PAGE"]:
        bad.append("volume records do not fit in the state frame")
    # rp_clear zeros whole ranges, including any unnamed holes. A retained
    # frame must not occupy one. The revocation index is released first.
    clear = re.search(r"^pub fn rp_clear\(.*?^}", text, re.M | re.S)
    body = clear[0] if clear else ""
    ranges = re.findall(r"\bw = (J_\w+)\s+while w <= (J_\w+) \{\s+put_jw\(v, w, 0\)", body)
    if len(ranges) != 2 or "release(v, J_FR_RVIDX)" not in body:
        bad.append("review rp_clear's record ranges and released index")
    for lo, hi in ranges:
        for k in range(consts[lo], consts[hi] + 1):
            owner = words.get(k)
            if owner and not owner.startswith("J_RP2_") and owner != "J_FR_RVIDX":
                bad.append(f"rp_clear overwrites {owner} at record word {k}")
    # the run frame's bytes
    ranges = []
    if "RUN_FIRST" in consts:
        ranges.append(("#609's first runs", 0, consts["RUN_FIRST"] * 24))
    else:
        bad.append("no RUN_FIRST: #609's run storage is not in this source")
    if "RP2_EXCL_AT" in consts:
        ranges.append(("the preflight's excluded list", consts["RP2_EXCL_AT"], consts["RP2_EXCL_AT"] + consts.get("RP2_NEXCL_MAX", 0) * 8))
    if "RP2_WATCH_AT" in consts:
        ranges.append(("the preflight's watched list", consts["RP2_WATCH_AT"], consts["RP2_WATCH_AT"] + consts.get("RP2_NWATCH_MAX", 0) * 8))
    for name, a, b in ranges:
        if not 0 <= a <= b <= 4096:
            bad.append(f"{name} [{a}, {b}) outside the frame")
    for i, (n1, a1, b1) in enumerate(ranges):
        for n2, a2, b2 in ranges[i + 1:]:
            if a1 < b2 and a2 < b1:
                bad.append(f"run frame: {n1} [{a1}, {b1}) and {n2} [{a2}, {b2}) overlap")
    said = ", ".join(f"{n} [{a}, {b})" for n, a, b in ranges)
    if bad:
        for b in bad:
            print(f"layout: RED {b}")
        return 1
    print(f"layout: ok: run frame {said}; record words {min(words)} to {max(words)} of {jw}, none shared")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
