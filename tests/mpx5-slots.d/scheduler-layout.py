#!/usr/bin/env python3
"""Check scheduler scalar/bitmap storage when the thread table grows."""
import re
import sys
from pathlib import Path


def check(source, assembly):
    values = {k: int(v) for k, v in re.findall(
        r"^(?:pub )?const (\w+): u64 = (\d+)\b", source, re.M)}
    errors = []
    scalars = [v for k, v in values.items() if k.startswith("S_")]
    if len(scalars) != len(set(scalars)) or any(v >= 32 for v in scalars):
        errors.append("scheduler scalars alias or exceed their 32-word reservation")
    words = values.get("BITMAP_WORDS", 0)
    if words * 64 < values.get("SLOTS", 1):
        errors.append("scheduler bitmap does not cover every slot")
    if values.get("B_URGENT") != 0 or values.get("B_QUEUED") != words or words == 0:
        errors.append("urgent and queued bitmap ranges overlap or are missing")
    match = re.search(r"^pax_sched_bits:\s*\n\s*\.zero ([0-9 *]+)$", assembly, re.M)
    reserved = 0
    if match:
        reserved = 1
        for factor in match[1].replace(" ", "").split("*"):
            reserved *= int(factor)
    if reserved < words * 2 * 8 or reserved == 0:
        errors.append("assembly does not reserve both complete bitmaps")
    if "s / 64" not in source or "s % 64" not in source:
        errors.append("slot bitmap access is not split into word and bit")
    if re.search(r"1 << (?:s|from|c)\b|1 << \(h - 1\)", source):
        errors.append("a slot is shifted directly into one word")
    if source.count("clear_masks()") < 2:
        errors.append("bitmap reset is missing from scheduler start")
    # px166 (step 5b): every slot word inside its slot's share of pax_slot_words, none aliased
    per = values.get("SLOT_WORDS", 0)
    slot_words = [int(v) for v in re.findall(r"^const W_\w+: u64 = (\d+) // [^\n]*slot word", source, re.M)]
    if not slot_words or len(slot_words) != len(set(slot_words)) or any(w >= per for w in slot_words):
        errors.append("slot words alias or reach past SLOT_WORDS")
    match = re.search(r"^pax_slot_words:\s*\n\s*\.zero ([0-9 *]+)$", assembly, re.M)
    reserved = 0
    if match:
        reserved = 1
        for factor in match[1].replace(" ", "").split("*"):
            reserved *= int(factor)
    if reserved < values.get("SLOTS", 1) * per * 8 or reserved == 0:
        errors.append("assembly does not reserve SLOT_WORDS words for every slot")
    # px166 (step 5b): one parked space per processor at most (kernel/smp's MAX, 64), each a word
    if (values.get("SLOTS") != 1024 or values.get("FSHIFT") != 11 or
            values.get("FMASK") != 2047 or values.get("W_FBUCKET") != 7):
        errors.append("futex directory or slot-plus-one packing changed")
    # The only writes below the state-transition hook must be the hook's
    # own store and a link update during insertion/removal.
    direct = [line.strip() for line in source.splitlines()
              if "store_field(" in line and not line.lstrip().startswith(("//", "fn "))]
    if direct != ["store_field(s, off, v)",
                  "store_field(s, offset_of(Thread, flinks), prev | (next << FSHIFT))"]:
        errors.append("a thread field bypasses the state transition hook")
    change = source.partition("fn put_field(")[2].partition("\n}")[0]
    if ("off == offset_of(Thread, state) && v != FUTEX && field(s, off) == FUTEX" not in change or
            not 0 < change.find("futex_detach(s)") < change.find("store_field(s, off, v)")):
        errors.append("a waiter can change state while linked")
    clear = source.partition("fn clear(s:")[2].partition("\n}")[0]
    if "W_FBUCKET" in clear or source.count("put_slot_word(s, W_FBUCKET, 0)") != 1:
        errors.append("directory reset is missing or follows thread reuse")
    old = values.get("OLD_MAX", 0)
    match = re.search(r"^pax_old_spaces:\s*\n\s*\.zero ([0-9 *]+)$", assembly, re.M)
    reserved = 0
    if match:
        reserved = 1
        for factor in match[1].replace(" ", "").split("*"):
            reserved *= int(factor)
    if old < 64 or reserved < old * 8:
        errors.append("the parked-space table is smaller than one word a processor, or not reserved")
    return errors


def load_states(source, load):
    """kernel/load names kernel/sched's states by number: each the same there, and the bits it counts those it says."""
    number = lambda text: {k: int(v) for k, v in re.findall(r"^(?:pub )?const (\w+): u64 = (\d+)\b", text, re.M)}
    there, here = number(source), number(load)
    errors = ["kernel/load's %s is not kernel/sched's" % k for k in ("FREE", "VFORK", "IDLE") if here.get(k) != there.get(k)]
    if "const COUNTS: u64 = 1 << %s | 1 << %s | 1 << VFORK\n" % (there.get("READY"), there.get("RUNNING")) not in load:
        errors.append("kernel/load does not count READY, RUNNING and VFORK")
    return errors


def main():
    args = sys.argv[1:]
    selftest = args[:1] == ["--selftest"]
    if selftest:
        args = args[1:]
    if len(args) != 3:
        return 2
    source, assembly, load = (Path(p).read_text() for p in args)
    errors = check(source, assembly) + load_states(source, load)
    if selftest and not errors:
        variants = [(source.replace("const S_TOP: u64 = 28", "const S_TOP: u64 = 25"), assembly),
                    (source.replace("const BITMAP_WORDS: u64 = 16", "const BITMAP_WORDS: u64 = 1"), assembly),
                    (source.replace("const B_QUEUED: u64 = 16", "const B_QUEUED: u64 = 0"), assembly),
                    (source, assembly.replace(".zero 2 * 16 * 8", ".zero 16 * 8")),
                    (source + "\nfn invalid() { let x = 1 << s }\n", assembly),
                    (source.replace("const SLOT_WORDS: u64 = 8", "const SLOT_WORDS: u64 = 6"), assembly),  # pax#852: W_BURST is 6
                    (source, assembly.replace(".zero 1024 * 8 * 8", ".zero 1024 * 6 * 8")),
                    (source.replace("const OLD_MAX: u64 = 64", "const OLD_MAX: u64 = 1"), assembly),
                    (source, assembly.replace(".zero 64 * 8", ".zero 1 * 8")),
                    (source.replace("W_FBUCKET: u64 = 7", "W_FBUCKET: u64 = 6"), assembly),
                    (source.replace("FSHIFT: u64 = 11", "FSHIFT: u64 = 10"), assembly),
                    (source.replace("FMASK: u64 = 2047", "FMASK: u64 = 1023"), assembly),
                    (source.replace("        futex_detach(s)", ""), assembly),
                    (source.replace("put_field(t, offset_of(Thread, state), DEAD)",
                                    "store_field(t, offset_of(Thread, state), DEAD)"), assembly),
                    (source.replace("    trace_state.clear(s)", "    put_slot_word(s, W_FBUCKET, 0)"), assembly)]
        assert all(check(s, a) for s, a in variants), "a broken layout was accepted"
        moved = [(source.replace("const %s: u64 = " % k, "const %s: u64 = 4" % k), load)
                 for k in ("FREE", "VFORK", "IDLE", "READY", "RUNNING")]
        assert all(load_states(s, l) for s, l in moved), "a state renumbered in kernel/sched alone was accepted"
        print("PASS slots-scheduler-layout-selftest: fifteen invalid layouts or transitions and five renumbered states rejected")
    for error in errors:
        print("FAIL slots-scheduler-layout: " + error)
    if not errors:
        print("PASS slots-scheduler-layout: distinct scalars and full-width slot bitmaps")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
