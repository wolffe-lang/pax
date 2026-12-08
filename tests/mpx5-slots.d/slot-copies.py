#!/usr/bin/env python3
"""pax#354: every copy of the thread table's size, and every field that
carries a slot, agrees with kernel/sched's SLOTS, read from the source.

    slot-copies.py [--selftest] ROOT

The table's size is written in several places that cannot import
kernel/sched. The boot checks two of them (kernel/fpu's and
kernel/trace_state's constants, and the size of pax_threads and
pax_trace_state). This check reads every copy before anything is built:

- kernel/fpu's and kernel/trace_state's SLOTS;
- boot/sched.S's pax_siginfo (two sets of 64 origin words a slot) and
  pax_debugregs (eight words a slot), which no boot check measures;
- boot/fpu.S's pax_fpu_state (eight words, then one a slot);
- the fields that carry a slot + 1: the mm word's next-entry reservation
  (MMNEXT_SLOT) and /proc's task references (SLOT_MASK);
- the words a refusal says: `no free thread slot (the table holds N)` and
  RLIMIT_NPROC's `(N)`, half the table;
- /proc/sys/kernel/threads-max, whose text is kernel/sched's SLOTS itself.

One `FAIL slots-copies: …` line for each copy that disagrees, else one
PASS line. With --selftest, a tree that passes is broken one copy at a
time, and each break must be refused. Exit 0 or 1; 2 on a usage error."""
import re
import sys
from pathlib import Path

FILES = {
    "sched": "kernel/sched/sched.lu",
    "fpu": "kernel/fpu/fpu.lu",
    "trace": "kernel/trace_state/trace_state.lu",
    "process": "kernel/process/process.lu",
    "procfs": "kernel/procfs/procfs.lu",
    "boot_sched": "boot/sched.S",
    "boot_fpu": "boot/fpu.S",
}


def const(text, name):
    m = re.search(r"^(?:pub )?const %s: u64 = (0x[0-9a-fA-F]+|\d+)\b" % name, text, re.M)
    return int(m[1], 0) if m else None


def reserved(text, label):
    m = re.search(r"^%s:\s*\n\s*\.zero ([0-9 *]+)$" % label, text, re.M)
    if not m:
        return None
    n = 1
    for factor in m[1].replace(" ", "").split("*"):
        n *= int(factor)
    return n


def check(t):
    errors = []
    slots = const(t["sched"], "SLOTS")
    if slots is None:
        return ["kernel/sched has no SLOTS"]
    for key, where in (("fpu", "kernel/fpu"), ("trace", "kernel/trace_state")):
        v = const(t[key], "SLOTS")
        if v != slots:
            errors.append(f"{where}'s SLOTS is {v}, kernel/sched's {slots}")
    for label, per, what in (("pax_siginfo", 2 * 64 * 8, "two sets of 64 origin words"),
                             ("pax_debugregs", 8 * 8, "eight debug-register words")):
        n = reserved(t["boot_sched"], label)
        if n != slots * per:
            errors.append(f"boot/sched.S reserves {n} bytes for {label}, not {slots} slots of {what} ({slots * per})")
    n = reserved(t["boot_fpu"], "pax_fpu_state")
    if n != (8 + slots) * 8:
        errors.append(f"boot/fpu.S reserves {n} bytes for pax_fpu_state, not eight words and one a slot ({(8 + slots) * 8})")
    mm = const(t["sched"], "MMNEXT_SLOT")
    if mm is None or mm < slots:
        errors.append(f"the mm word's reservation carries a slot + 1 in MMNEXT_SLOT ({mm}), less than {slots}")
    mask = const(t["procfs"], "SLOT_MASK")
    if mask is None or mask < slots:
        errors.append(f"/proc's task references carry a slot + 1 in SLOT_MASK ({mask}), less than {slots}")
    said = re.findall(r'"no free thread slot \(the table holds (\d+)\)"', t["process"])
    if said != [str(slots)]:
        errors.append(f"the refusal for no free slot does not name the table's size {slots} (it says {said or 'no number'})")
    said = re.findall(r'"a user\'s threads at RLIMIT_NPROC \((\d+)\)"', t["process"])
    if said != [str(slots // 2)]:
        errors.append(f"RLIMIT_NPROC's refusal does not name half the table, {slots // 2} (it says {said or 'no number'})")
    if not re.search(r'if e == THREADSMAX \{ return "threads-max" \}', t["procfs"]):
        errors.append("/proc/sys/kernel/threads-max is not one of /proc's names")
    m = re.search(r"g == G_THREADSMAX \{\s*n = put_dec\(base, 0, ([\w.]+)\)", t["procfs"])
    if not m or m[1] != "sched.SLOTS":
        errors.append(f"threads-max's text is not kernel/sched's SLOTS (it is {m[1] if m else 'not made'})")
    return errors


def selftest(t):
    def broken(key, old, new):
        assert t[key].count(old) == 1, f"selftest: {old!r} is not once in {FILES[key]}"
        return {**t, key: t[key].replace(old, new)}

    slots = const(t["sched"], "SLOTS")
    variants = [
        broken("fpu", f"const SLOTS: u64 = {slots}", f"const SLOTS: u64 = {slots - 1}"),
        broken("trace", f"const SLOTS: u64 = {slots}", f"const SLOTS: u64 = {slots - 1}"),
        broken("boot_sched", f".zero {slots} * 2 * 64 * 8", f".zero {slots - 1} * 2 * 64 * 8"),
        broken("boot_sched", f".zero {slots} * 64\n", f".zero {slots - 1} * 64\n"),
        broken("boot_fpu", f".zero {8 + slots} * 8", f".zero {7 + slots} * 8"),
        broken("sched", "const MMNEXT_SLOT: u64 = 4095", f"const MMNEXT_SLOT: u64 = {slots - 1}"),
        broken("procfs", "const SLOT_MASK: u64 = 0xffff", "const SLOT_MASK: u64 = 0x3ff"),
        broken("process", f"the table holds {slots})", f"the table holds {slots - 1})"),
        broken("process", f"RLIMIT_NPROC ({slots // 2})", f"RLIMIT_NPROC ({slots // 2 - 1})"),
        broken("procfs", 'if e == THREADSMAX { return "threads-max" }', 'if e == THREADSMAX { return "threads_max" }'),
        broken("procfs", "n = put_dec(base, 0, sched.SLOTS)", "n = put_dec(base, 0, 1024)"),
    ]
    refused = sum(1 for v in variants if check(v))
    assert refused == len(variants), f"a broken copy was accepted ({refused} of {len(variants)} refused)"
    print(f"PASS slots-copies-selftest: {len(variants)} broken copies refused")


def main():
    args = sys.argv[1:]
    test = args[:1] == ["--selftest"]
    if test:
        args = args[1:]
    if len(args) != 1:
        print("usage: slot-copies.py [--selftest] ROOT", file=sys.stderr)
        return 2
    root = Path(args[0])
    t = {k: (root / v).read_text() for k, v in FILES.items()}
    errors = check(t)
    for e in errors:
        print("FAIL slots-copies: " + e)
    if errors:
        return 1
    if test:
        selftest(t)
    else:
        print(f"PASS slots-copies: SLOTS {const(t['sched'], 'SLOTS')} in every copy, storage, slot field, refusal and threads-max")
    return 0


if __name__ == "__main__":
    sys.exit(main())
