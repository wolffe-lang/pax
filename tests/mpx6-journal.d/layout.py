#!/usr/bin/env python3
"""kernel/journal's shared layout, checked statically (#609's JP-layout): which bytes of the run frame (J_FR_RUNS) and
which words of a volume's record each part owns, read from the source's own constants, so that two parts sharing
one frame cannot drift into each other at a rebase.

    layout.py [kernel/journal/journal.lu [kernel/block/block.lu [kernel/ext2/ext2.lu]]]

Also check the device record and how mount establishes the shared profile and the fault baseline. A device
record lives across mounts. Its checked read errors must not share any word with the off-lock request. pax#901: a
journal fails on its own device's fault count (D_JFAULTS, a word of its own): raised once a failed command at each of
the three places a command finishes (`request`, `flush`, `reap`), only ever raised and held at FAULTS_MAX, read by
`journal_errors` alone; the journal keeps its device's count at load and compares that device's, never its disk's.
The ordinary books (D_ERRORS, and D_PLAN_READ_ERRORS for a checked planning read) count as before.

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


def constants(text, prefix, bad):
    values = {m[1]: int(m[2], 0) for m in re.finditer(
        r"^(?:pub )?const (\w+): u64 = (0x[0-9a-fA-F]+|\d+)[ \t]*$", text, re.M)}
    for field in re.findall(rf"^(?:pub )?const ({prefix}\w+):", text, re.M):
        if field not in values:
            bad.append(f"review nonliteral record word {field}")
    return values


def record(values, prefix, width, count, spans, label, bad):
    words = {}
    for name, w in values.items():
        if not name.startswith(prefix):
            continue
        n = spans.get(name, 1)
        for k in range(w, w + n):
            if k in words:
                bad.append(f"{label} word {k}: {words[k]} and {name}")
            words[k] = name
        if w + n > values[width]:
            bad.append(f"{name} (words {w} to {w + n - 1}) past {width} {values[width]}")
    if values[width] * values[count] * 8 > values["PAGE"]:
        bad.append(f"{label} records do not fit in one frame")
    return words


def body(text, name):
    match = re.search(rf"^(?:pub )?fn {name}\(.*?^}}", text, re.M | re.S)
    return " ".join(match[0].split()) if match else ""


def lifetime(journal, block, ext2, bad):
    # reset clears the profile at open. A successful writable mount and
    # remount must restore it after begin; the test entry stays strict.
    def ordered(text, name, *markers):
        rest = body(text, name)
        for marker in markers:
            if marker not in rest:
                bad.append(f"review {name}: expected {marker} in order")
                return
            rest = rest.split(marker, 1)[1]

    ordered(ext2, "open_journal", "journal.reset(v)", "journal.load(v,")
    ordered(ext2, "mount_claimed", "open_journal(v,", "journal.begin(v)", "!journal.x_share(v)")
    ordered(ext2, "remount", "journal.begin(v)", "!journal.x_share(v)")
    ordered(journal, "x_begin", "put_jw(v, J_XSHARED, 0)")
    ordered(journal, "x_share", "!x_begin(v)", "put_jw(v, J_XSHARED, 1)")
    if len(re.findall(r"\bput_jw\(\w+,\s*J_XSHARED,", journal)) != 2:
        bad.append("review writes to J_XSHARED")

    # Only a new device table or a vacant partition slot is zeroed. pax#901:
    # the journal keeps its own device's fault count on each load.
    ordered(block, "zeroed", "pax_tree_zero(pa + hh(), PAGE)")
    for name in ("start", "usb_disk"):
        ordered(block, name, "let f = zeroed()", "put_st(S_DEVF + k * DEVF + j, f)", "put_dw(d, D_PRESENT, 1)")
    ordered(block, "add_part_on", "var d = disk + 1", "while w < DW { put_dw(d, w, 0)", "put_dw(d, D_PRESENT, 1)")
    clears = re.findall(r"\bput_dw\(\w+,\s*(?!D_)(\w+),\s*0\)", block)
    if clears != ["w"]:
        bad.append("review device record clears")
    if re.search(r"\bput_dw\(\w+,\s*D_PLAN_READ_ERRORS,", block):
        bad.append("D_PLAN_READ_ERRORS must not be reset on a live device")
    # pax#901: the fault word, written by `fault` alone (one more, held at FAULTS_MAX), never reset on a live device.
    if len(re.findall(r"\b(?:put_dw|bump_dw)\(\w+,\s*D_JFAULTS,", block)) != 1:
        bad.append("D_JFAULTS written other than by `fault`")
    ordered(block, "fault", "let n = dw(d, D_JFAULTS)", "if n != FAULTS_MAX {", "put_dw(d, D_JFAULTS, n + 1)")
    # The books as before, and the fault counted once after them at each place a command finishes.
    ordered(block, "request", "bump_dw(x, D_ERRORS, 1)", "if purpose == RP_CHECKED_PLAN && op == vblk.T_IN {",
            "bump_dw(x, D_PLAN_READ_ERRORS, 1)", "failed_command(d, op, dw(d, D_START) + sector, n, purpose)",
            "return neg(EIO)")
    ordered(block, "flush", "bump_dw(disk, D_ERRORS, 1)", "failed_command(disk, vblk.T_FLUSH, 0, 0, RP_REQUIRED)",
            "return neg(EIO)")
    ordered(block, "reap", "bump_dw(x, D_ERRORS, 1)", "failed_command(d, op, rd(f + 8), rd(f + 16), why)",
            "ch_reaped(f, s == vblk.S_OK)")
    ordered(block, "journal_errors", "dw(d, D_JFAULTS)")
    if "D_ERRORS" in body(block, "journal_errors"):
        bad.append("journal_errors reads the ordinary books")
    ordered(journal, "load", "put_jw(v, J_DEVICE_ERRS, block.journal_errors(dev))")
    ordered(journal, "failed", "let now = block.journal_errors(jw(v, J_DEV))",
            "now != jw(v, J_DEVICE_ERRS) || now == block.FAULTS_MAX", "abort(v)")
    for name in ("load", "failed"):
        if "disk_of" in body(journal, name):
            bad.append(f"journal {name} reads its disk's count, not its own device's")


def main(argv):
    root = Path(__file__).resolve().parents[2] / "kernel"
    def read(i, module):
        path = Path(argv[i]) if len(argv) > i else root / module / (module + ".lu")
        return re.sub(r"//[^\n]*", "", path.read_text())

    text, block, ext2 = read(1, "journal"), read(2, "block"), read(3, "ext2")
    bad = []
    consts = constants(text, "J_", bad)
    dev = constants(block, "D_", bad)
    jw = consts["JW"]
    if "J_XSHARED" not in consts or "D_PLAN_READ_ERRORS" not in dev or "D_JFAULTS" not in dev:
        bad.append("missing J_XSHARED, D_PLAN_READ_ERRORS or D_JFAULTS")
    spans = dict(SPANS, J_EXT0=2 * consts["EXT_INLINE"])
    if (consts["SETF"] != spans["J_FR_SET"] or consts["SETN"] > 1024 * consts["SETF"]
            or consts["LISTN"] > 512 * spans["J_FR_LIST"] or consts["REVN"] > 1024 * spans["J_FR_REV"]):
        bad.append("review the journal's frame spans")
    words = record(consts, "J_", "JW", "JVOLS", spans, "journal", bad)
    dspan = {"D_TYPE": 2, "D_UUID": 2, "D_NAME": (dev["NAME_MAX"] + 7) // 8, "D_STEM": 2}
    record(dev, "D_", "DW", "DPF", dspan, "device", bad)
    if dev["DPD"] > dev["DEVF"] * dev["DPF"]:
        bad.append("device records do not fit in the disk's table")
    lifetime(text, block, ext2, bad)
    # rp_clear zeros whole ranges, including any unnamed holes. A retained
    # frame must not occupy one. The revocation index is released first.
    clear = body(text, "rp_clear")
    ranges = re.findall(r"\bw = (J_\w+) while w <= (J_\w+) \{ put_jw\(v, w, 0\)", clear)
    if len(ranges) != 2 or clear.count("put_jw(") != 2 or "release(v, J_FR_RVIDX)" not in clear:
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
    print(f"layout: ok: run frame {said}; record words {min(words)} to {max(words)} of {jw}, none shared; "
          f"J_XSHARED={consts['J_XSHARED']} restored on mount and remount; "
          f"D_PLAN_READ_ERRORS={dev['D_PLAN_READ_ERRORS']} and D_JFAULTS={dev['D_JFAULTS']} of {dev['DW']} device words, "
          f"the journal's baseline its own device's fault count")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
