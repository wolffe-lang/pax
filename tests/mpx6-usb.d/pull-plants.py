#!/usr/bin/env python3
"""The pull fix's plants as test-only edits on a COPY of kernel/ (never the checkout's), so a hosted run can build a
planted kernel beside the real one and see each row group turn red in the same step (tests/mpx6-usb.d/pull-hosted.py).
Each plant takes one part of the fix out, at an anchor that must be found exactly once.

  pull-plants.py KERNEL_DIR NAME   apply plant NAME to KERNEL_DIR (a copy); exit 1 if its anchor is missing
  pull-plants.py --selftest        every plant applies to its own anchors, and a text without one is refused by name

The plants (each line a plant changes is marked `// plant`; noowner, which rewrites hub_ask's body, says so
under its head):
  noask        the waiting call never asks the hub, so behind a hub only the USB thread decides a removal
  ccs          the waiting call never asks the disk's root port
  keepqueued   a gone disk's queued writes are skipped by the give-up, left dirty and uncounted
  nometanames  a given-up metadata block names no inode on the unmount line
  reset        a gone device is reset as any other (its request only waits out its deadline)
  txfault      a journal transaction's device fault is counted on no volume, so the journal does not fail first
  noowner      the waiting call's hub request ignores the pipe's owner word
  reportdecides  a pending hub report is taken as the device gone, the port never asked
  nobound      the waiting call defers to the USB thread's hub request without bound
"""
import sys
from pathlib import Path

HUB_ASK = "fn hub_ask(h: u64, port: u64, until: u64) -> (u64, u64) {\n    let c = get(h, HOST)\n"
NOOWNER_BODY = HUB_ASK + """\
    // plant (noowner): no owner word: the waiter's request sent as `control_k` sends one, whatever else is on ep0,
    // its answer read from TDONE, COMPLETION and BUFFER + 0
    let data = get(h, BUFFER)
    w32(data, 0)
    put(h, TDONE, 0); put(h, RESIDUE, 0)
    let setup = 0xa3 | (port << 32) | (4 << 48)
    let _setup = enqueue(h, CTRL, TI, TC, setup, 8, (2 << 10) | 64 | (3 << 16))
    let _data = enqueue(h, CTRL, TI, TC, pa(data), 4, (3 << 10) | 4 | (1 << 16))
    let end = enqueue(h, CTRL, TI, TC, 0, 0, (4 << 10) | 32)
    put(h, COMPLETION, end)
    w32(get(c, DB) + get(h, SLOT) * 4, 1)
    let wait = clock.deadline_us(ASK_US)
    while get(h, TDONE) == 0 && !clock.expired(wait) && !clock.expired(until) { drain(c); sync.relax() }
    if get(h, TDONE) != 0 && get(h, COMPLETION) == 1 {
        let status = r32(data)
        return (if usb_topology.port_status_gone(status) { ASK_GONE } else { ASK_HERE }, status)
    }
    (ASK_NONE, 0)
}
"""

# name: (file, old, new); old found exactly once; for noowner, `old` is the function's head and the edit runs to its end
PLANTS = {
    "noask": ("xhci/xhci.lu",
              "        if port < 64 && (get(hub, PENDING) >> port) & 1 != 0 {\n"
              "            let (what, status) = hub_ask(hub, port, get(d, BDL))\n",
              "        if port < 64 && (get(hub, PENDING) >> port) & 1 != 0 && get(hub, PENDING) == 0 { // plant: never\n"
              "            let (what, status) = hub_ask(hub, port, get(d, BDL))\n"),
    "ccs": ("xhci/xhci.lu",
            "    if root_gone(d) { return true }\n",
            "    if get(d, GONE) == 2 && root_gone(d) { return true } // plant: the root port never asked in the wait\n"),
    "keepqueued": ("block/block.lu",
                   "        var f = hw(s, H_FLAGS)\n"
                   "        if f & B_DIRTY != 0 && f & B_WQ != 0 && f & (B_IO | B_JRUN | B_JCOM | B_SN | B_RESV) == 0 && hw(s, H_KEY) != 0 &&\n"
                   "            gone(key_dev(hw(s, H_KEY)) - 1) {\n"
                   "            dequeue(s)\n"
                   "            f = hw(s, H_FLAGS)\n"
                   "        }\n",
                   "        let f = hw(s, H_FLAGS) // plant: queued writes skipped again\n"),
    "nometanames": ("block/block.lu",
                    "    if f & B_JMETA == 0 {\n        lose_owner(d, owner(s))",
                    "    if f & (B_META | B_JMETA) == 0 { // plant: a metadata block names nothing\n        lose_owner(d, owner(s))"),
    "reset": ("usb_storage/usb_storage.lu",
              "    if code == GONE_CODE || gone(get(p, U_DEV)) {\n",
              "    if code == GONE_CODE + 1 && gone(get(p, U_DEV)) { // plant: part 3 out, a gone device reset as any other\n"),
    "txfault": ("block/block.lu",
                "    while s < st(S_MADE) {\n        if tx_takes(s, d) {\n            fault(d)\n            return true\n",
                "    while s < st(S_MADE) {\n        if tx_takes(s, d) { // plant: the fault counted on no volume\n"
                "            return true\n"),
    "noowner": ("xhci/xhci.lu", HUB_ASK, NOOWNER_BODY),
    "reportdecides": ("xhci/xhci.lu",
                      "            let (what, status) = hub_ask(hub, port, get(d, BDL))\n",
                      "            let (what, status) = if get(hub, PENDING) != 0 { (ASK_GONE, 1 << 16) } else "
                      "{ hub_ask(hub, port, get(d, BDL)) } // plant: a pending report taken as gone, never asked\n"),
    "nobound": ("xhci/xhci.lu",
                "fn usbd_late(h: u64) -> (u64, u64) {\n    if get(h, USBDDL) == 0 {\n",
                "fn usbd_late(h: u64) -> (u64, u64) {\n"
                "    if get(h, HOWNER) != 0 { return (ASK_NONE, 0) } // plant: waited on without bound (OWN_USBD always set here)\n"
                "    if get(h, USBDDL) == 0 {\n"),
}


def apply(text, name):
    """The planted text, or None when the plant's anchor is not in `text` exactly once."""
    _f, old, new = PLANTS[name]
    if text.count(old) != 1:
        return None
    if name != "noowner":
        return text.replace(old, new)
    a = text.index(old)
    b = text.index("\n}\n", a) + 3
    return text[:a] + new + text[b:]


def selftest():
    bad = []
    for name, (_f, old, new) in PLANTS.items():
        base = old + ("    body\n}\n" if name == "noowner" else "")
        out = apply("x\n" + base + "y\n", name)
        if out is None:
            bad.append(f"{name}: its own anchor refused")
            continue
        changed = [l for l in out.splitlines() if l not in ("x\n" + base + "y\n").splitlines()]
        # a one-line plant marks each line it changes; noowner, a body, keeps the function's first two lines (the
        # witness's anchor) and says so in a comment under them
        marked = (out.startswith("x\n" + HUB_ASK + "    // plant (noowner): ") if name == "noowner"
                  else all("// plant" in l for l in changed))
        if not changed or not marked:
            bad.append(f"{name}: a changed line is not marked as the plant's")
        if apply("x\ny\n", name) is not None or apply(base + base, name) is not None:
            bad.append(f"{name}: a text without its anchor, or with it twice, was not refused")
    print("pull-plants selftest: " + ("ok" if not bad else "FAIL " + "; ".join(bad)) + f" ({len(PLANTS)} plants)")
    return 0 if not bad else 1


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    if len(argv) != 3 or argv[2] not in PLANTS:
        print("usage: pull-plants.py KERNEL_DIR " + "|".join(PLANTS) + " | --selftest", file=sys.stderr)
        return 2
    f = Path(argv[1]) / PLANTS[argv[2]][0]
    out = apply(f.read_text(), argv[2])
    if out is None:
        print(f"pull-plants: {argv[2]}'s anchor is not in {f} once; nothing changed", file=sys.stderr)
        return 1
    f.write_text(out)
    print(f"pull-plants: {argv[2]} applied to {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
