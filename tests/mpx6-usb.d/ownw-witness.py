#!/usr/bin/env python3
"""The owner witness (test-only; never the checkout's kernel/): edits on a COPY of kernel/xhci/xhci.lu that make the
hub owner rows (pull.py's HUBOWNER_ROWS) meet the case they are for, a waiter's hub request while pax_usbd's own is on
the hub's control pipe.

  ownw-witness.py KERNEL_DIR     apply to KERNEL_DIR/xhci/xhci.lu (a copy); exit 1 if an anchor is missing
  ownw-witness.py --selftest     every edit applies to its anchor, and a planted text missing one is refused

The edits (every changed line is the witness's, marked `// ownw`):
  hold    a hub's own GET_STATUS (`control_k` called by `hub_request`, bmRequestType 0xa3, GET_STATUS) is put on the
          ring and its doorbell rung only 5 ticks later: QEMU's hub answers a control request as its doorbell rings,
          so this is how a slow hub keeps pax_usbd's request outstanding on ep0, where a waiter can meet it
  stale   after each `hub_scan` of a hub still in its slot, port 1's bit is set in PENDING: a stale report naming the
          disk's port, which a waiter must answer harmlessly by asking
  line    `ownw: ask met pax_usbd's request on ep0` at each ask that finds pax_usbd's request there (OWN_USBD set, its
          completion not yet seen), the first 20 times
  answer  `ownw: port P answered connected, status 0x........` when `hub_scan` reads a port other than 1 (the disk's;
          QEMU's hub has nothing on the others) as connected, the first 20 times: an answer that was another
          request's
"""
import sys
from pathlib import Path

EDITS = [
    ("hold",
     "    put(d, COMPLETION, end)\n"
     "    w32(get(c, DB) + get(d, SLOT) * 4, 1)\n"
     "    sync.irq_restore(saved)\n"
     "    let until = timer.ticks() + 200\n",
     "    put(d, COMPLETION, end)\n"
     "    let ownw_hold = !mark && request_type == 0xa3 && request == 0 // ownw\n"
     "    if !ownw_hold { w32(get(c, DB) + get(d, SLOT) * 4, 1) } // ownw\n"
     "    sync.irq_restore(saved)\n"
     "    if ownw_hold { let _hold = sched.sleep(5); w32(get(c, DB) + get(d, SLOT) * 4, 1) } // ownw\n"
     "    let until = timer.ticks() + 200\n"),
    ("stale",
     "                        if d != 0 && get(d, ACTIVE) != 0 && get(d, KIND) == 2 && get(d, DEPTH) == pass { hub_scan(d) }\n",
     "                        if d != 0 && get(d, ACTIVE) != 0 && get(d, KIND) == 2 && get(d, DEPTH) == pass { hub_scan(d) }\n"
     "                        if d != 0 && device(c, slot) == d && get(d, ACTIVE) != 0 && get(d, KIND) == 2 && get(d, DEPTH) == pass { put(d, PENDING, get(d, PENDING) | 2) } // ownw\n"),
    ("line",
     "fn hub_ask(h: u64, port: u64, until: u64) -> (u64, u64) {\n"
     "    let c = get(h, HOST)\n",
     "var ownw_said: u64 = 0 // ownw\n"
     "fn ownw_say() { // ownw\n"
     "    let n = unsafe { ownw_said } // ownw\n"
     "    if n >= 20 { return } // ownw\n"
     "    unsafe { ownw_said = n + 1 } // ownw\n"
     "    let s = sync.acquire(sync.console()) // ownw\n"
     "    log.line(\"ownw: ask met pax_usbd's request on ep0\") // ownw\n"
     "    sync.release(sync.console(), s) // ownw\n"
     "} // ownw\n"
     "var ownw_ports: u64 = 0 // ownw\n"
     "fn ownw_port(port: u64, status: u64) { // ownw\n"
     "    let n = unsafe { ownw_ports } // ownw\n"
     "    if n >= 20 { return } // ownw\n"
     "    unsafe { ownw_ports = n + 1 } // ownw\n"
     "    let s = sync.acquire(sync.console()) // ownw\n"
     "    log.put(\"ownw: port \"); log.dec(port as int); log.put(\" answered connected, status 0x\"); log.hex_n(status, 8); log.end() // ownw\n"
     "    sync.release(sync.console(), s) // ownw\n"
     "} // ownw\n"
     "fn hub_ask(h: u64, port: u64, until: u64) -> (u64, u64) {\n"
     "    let c = get(h, HOST)\n"
     "    if get(h, HOWNER) & OWN_USBD != 0 && get(h, TDONE) == 0 { ownw_say() } // ownw\n"),
    ("answer",
     "        var status = r32(get(d, BUFFER))\n"
     "        let existing = child(c, d, port)\n",
     "        var status = r32(get(d, BUFFER))\n"
     "        if port != 1 && status & 1 != 0 { ownw_port(port, status) } // ownw\n"
     "        let existing = child(c, d, port)\n"),
]


def apply(text):
    """The witnessed text, or (None, the missing anchor's name)."""
    for name, old, new in EDITS:
        if text.count(old) != 1:
            return None, name
        text = text.replace(old, new)
    return text, None


def selftest():
    bad = []
    base = "".join(old for _n, old, _new in EDITS)
    out, missing = apply(base)
    if missing or out is None:
        bad.append(f"the anchors themselves did not apply ({missing})")
    else:
        added = [l for l in out.splitlines() if l not in base.splitlines()]
        if not added or any(not l.rstrip().endswith("// ownw") for l in added):
            bad.append("a changed line is not marked as the witness's")
        if out.count("// ownw") != sum(new.count("// ownw") for _n, _o, new in EDITS):
            bad.append("the marks do not match the edits")
    for name, old, _new in EDITS:
        if apply(base.replace(old, ""))[1] != name:
            bad.append(f"a text without the {name} anchor was not refused by name")
    if apply(base + EDITS[0][1])[1] != "hold":
        bad.append("a text with the hold anchor twice was not refused")
    print("ownw-witness selftest: " + ("ok" if not bad else "FAIL " + "; ".join(bad)) + f" ({len(EDITS)} edits)")
    return 0 if not bad else 1


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    if len(argv) != 2:
        print("usage: ownw-witness.py KERNEL_DIR | --selftest", file=sys.stderr)
        return 2
    f = Path(argv[1]) / "xhci" / "xhci.lu"
    out, missing = apply(f.read_text())
    if out is None:
        print(f"ownw-witness: the {missing} anchor is not in {f} once; nothing changed", file=sys.stderr)
        return 1
    f.write_text(out)
    print(f"ownw-witness: {len(EDITS)} edits applied to {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
