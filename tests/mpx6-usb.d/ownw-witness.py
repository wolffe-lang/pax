#!/usr/bin/env python3
"""The owner witness (test-only; never the checkout's kernel/): edits on a COPY of kernel/xhci/xhci.lu that make the
hub owner rows meet the cases they are for. Two modes:

  slow   (pull.py's HUBOWNER_ROWS) a slow hub: a waiter's hub request meets pax_usbd's own on the hub's control pipe
  stuck  (pull.py's HUBSTUCK_ROWS) a hub that dies with pax_usbd's request on its control pipe and answers nothing more

  ownw-witness.py KERNEL_DIR [slow|stuck]   apply to KERNEL_DIR/xhci/xhci.lu (a copy; slow when no mode is named);
                                            exit 1 if an anchor is missing
  ownw-witness.py --selftest                every edit of each mode applies to its anchor, and a planted text missing
                                            one is refused

Every changed line is the witness's, marked `// ownw`. Both modes add the witness's functions before `hub_ask`, and:
  met     `ownw: ask met pax_usbd's request on ep0` at each ask that finds pax_usbd's request there (OWN_USBD set, its
          completion not yet seen), the first 20 times
  answer  `ownw: port P answered status 0x........` when `hub_scan` reads a port other than 1 (the disk's; QEMU's hub
          has nothing on the others) as connected or with C_PORT_CONNECTION, or port 1 as not connected; the first 20
          of each kind. A port other than 1 so answered, or port 1 not connected while the disk is there, is an
          answer that was another request's
The slow mode's edits:
  hold    a hub's own GET_STATUS (`control_k` called by `hub_request`, bmRequestType 0xa3, GET_STATUS) is put on the
          ring with its doorbell due 5 ticks (50 ms) later, and rung by whoever looks next after that: `control_k`'s
          own wait loop, or the waiter's looks in `hub_ask`. QEMU's hub answers a control request as its doorbell
          rings, so this is how a slow hub keeps pax_usbd's request outstanding on ep0, ending by itself whether or
          not pax_usbd runs
  stale   inside each held request for a port other than 1, port 1's bit is set in PENDING: a stale report naming
          the disk's port while pax_usbd's request is there, which a waiter must answer harmlessly by asking
The stuck mode's edits (no hold, no stale bit):
  pipe    every doorbell of the hub's ep0 (`control_k`'s and `hub_ask`'s) goes through the witness, which rings none
          for a stuck hub
  trip    the hub goes stuck at its first report naming port 1 two seconds or more after a disk's publication (the
          pull's report): from then on its ep0 answers nothing, and pax_usbd's request is marked outstanding on it
          (OWN_USBD, TDONE 0), as when a hub dies with a request in flight. `ownw: hub stuck: ...` at the first look
          after that (the trip itself runs in `drain`, an interrupt's too, and says nothing)
"""
import sys
from pathlib import Path

FUNCS = '''var ownw_said: u64 = 0 // ownw
fn ownw_say() { // ownw
    let n = unsafe { ownw_said } // ownw
    if n >= 20 { return } // ownw
    unsafe { ownw_said = n + 1 } // ownw
    let s = sync.acquire(sync.console()) // ownw
    log.line("ownw: ask met pax_usbd's request on ep0") // ownw
    sync.release(sync.console(), s) // ownw
} // ownw
var ownw_ports: u64 = 0 // ownw
var ownw_ones: u64 = 0 // ownw
fn ownw_port(port: u64, status: u64) { // ownw
    let n = if port == 1 { unsafe { ownw_ones } } else { unsafe { ownw_ports } } // ownw
    if n >= 20 { return } // ownw
    if port == 1 { unsafe { ownw_ones = n + 1 } } else { unsafe { ownw_ports = n + 1 } } // ownw
    let s = sync.acquire(sync.console()) // ownw
    log.put("ownw: port "); log.dec(port as int) // ownw
    log.put(" answered status 0x"); log.hex_n(status, 8); log.end() // ownw
    sync.release(sync.console(), s) // ownw
} // ownw
var ownw_dev: u64 = 0 // ownw
var ownw_due: u64 = 0 // ownw
fn ownw_held(d: u64, port: u64) { // ownw
    if port != 1 { put(d, PENDING, get(d, PENDING) | 2) } // ownw
    unsafe { ownw_due = clock.deadline_us(50000) } // ownw
    unsafe { ownw_dev = d } // ownw
} // ownw
fn ownw_ring() { // ownw
    let d = unsafe { ownw_dev } // ownw
    if d == 0 || !clock.expired(unsafe { ownw_due }) { return } // ownw
    unsafe { ownw_dev = 0 } // ownw
    ownw_db(get(d, HOST), d) // ownw
} // ownw
var ownw_stuck: u64 = 0 // ownw
var ownw_pub: u64 = 0 // ownw
var ownw_stuck_said: u64 = 0 // ownw
fn ownw_db(c: u64, d: u64) { // ownw
    if d != unsafe { ownw_stuck } { w32(get(c, DB) + get(d, SLOT) * 4, 1) } // ownw
} // ownw
fn ownw_trip(d: u64) { // ownw
    let p = unsafe { ownw_pub } // ownw
    if p == 0 || !clock.expired(p) || unsafe { ownw_stuck } != 0 { return } // ownw
    unsafe { ownw_stuck = d } // ownw
    put(d, HOWNER, get(d, HOWNER) | OWN_USBD) // ownw
    put(d, TDONE, 0) // ownw
} // ownw
fn ownw_stuck_say(d: u64) { // ownw
    if unsafe { ownw_stuck } != d || unsafe { ownw_stuck_said } != 0 { return } // ownw
    unsafe { ownw_stuck_said = 1 } // ownw
    let s = sync.acquire(sync.console()) // ownw
    log.line("ownw: hub stuck: its control pipe answers nothing from its report naming port 1") // ownw
    sync.release(sync.console(), s) // ownw
} // ownw
'''

ASK_TOP = "fn hub_ask(h: u64, port: u64, until: u64) -> (u64, u64) {\n    let c = get(h, HOST)\n"
ASK_LOOP = "while get(h, TDONE) == 0 && !clock.expired(wait) && !clock.expired(until) { drain(c); sync.relax() }\n"
K_DB = ("    put(d, COMPLETION, end)\n"
        "    w32(get(c, DB) + get(d, SLOT) * 4, 1)\n"
        "    sync.irq_restore(saved)\n"
        "    let until = timer.ticks() + 200\n")
ANSWER = "        var status = r32(get(d, BUFFER))\n        let existing = child(c, d, port)\n"
ANSWER_NEW = ("        var status = r32(get(d, BUFFER))\n"
              "        let ownw_other = port != 1 && status & 0x10001 != 0 // ownw\n"
              "        if ownw_other || (port == 1 && status & 1 == 0) { ownw_port(port, status) } // ownw\n"
              "        let existing = child(c, d, port)\n")

SLOW = [
    ("hold", K_DB,
     "    put(d, COMPLETION, end)\n"
     "    if !mark && request_type == 0xa3 && request == 0 { ownw_held(d, index) } else { ownw_db(c, d) } // ownw\n"
     "    sync.irq_restore(saved)\n"
     "    let until = timer.ticks() + 200\n"),
    ("ring",
     "        let s = sync.irq_save()\n        drain(c)\n        let done = get(d, TDONE)\n",
     "        ownw_ring() // ownw\n"
     "        let s = sync.irq_save()\n        drain(c)\n        let done = get(d, TDONE)\n"),
    ("met", ASK_TOP,
     FUNCS + ASK_TOP +
     "    ownw_ring() // ownw\n"
     "    if get(h, HOWNER) & OWN_USBD != 0 && get(h, TDONE) == 0 { ownw_say() } // ownw\n"),
    ("asking", ASK_LOOP,
     "while get(h, TDONE) == 0 && !clock.expired(wait) && !clock.expired(until) "
     "{ ownw_ring(); drain(c); sync.relax() } // ownw\n"),
    ("answer", ANSWER, ANSWER_NEW),
]

STUCK = [
    ("pipe", K_DB,
     "    put(d, COMPLETION, end)\n"
     "    ownw_db(c, d) // ownw\n"
     "    sync.irq_restore(saved)\n"
     "    let until = timer.ticks() + 200\n"),
    ("met", ASK_TOP,
     FUNCS + ASK_TOP +
     "    ownw_stuck_say(h) // ownw\n"
     "    if get(h, HOWNER) & OWN_USBD != 0 && get(h, TDONE) == 0 { ownw_say() } // ownw\n"),
    ("askpipe", "    w32(get(c, DB) + get(h, SLOT) * 4, 1)\n", "    ownw_db(c, h) // ownw\n"),
    ("answer", ANSWER, ANSWER_NEW),
    ("published",
     "    put(t, 0, k + 1) // the boot probe must see a complete endpoint pair\n",
     "    put(t, 0, k + 1) // the boot probe must see a complete endpoint pair\n"
     "    unsafe { ownw_pub = clock.deadline_us(2000000) } // ownw\n"),
    ("trip",
     "                        put(d, PENDING, get(d, PENDING) | (bits & 0xfffffffe))\n",
     "                        put(d, PENDING, get(d, PENDING) | (bits & 0xfffffffe))\n"
     "                        if bits & 2 != 0 { ownw_trip(d) } // ownw\n"),
]

MODES = {"slow": SLOW, "stuck": STUCK}


def apply(text, edits):
    """The witnessed text, or (None, the missing anchor's name)."""
    for name, old, new in edits:
        if text.count(old) != 1:
            return None, name
        text = text.replace(old, new)
    return text, None


def selftest():
    bad = []
    for mode, edits in MODES.items():
        base = "".join(old for _n, old, _new in edits)
        out, missing = apply(base, edits)
        if missing or out is None:
            bad.append(f"{mode}: the anchors themselves did not apply ({missing})")
            continue
        added = [l for l in out.splitlines() if l not in base.splitlines()]
        if not added or any(not l.rstrip().endswith("// ownw") for l in added):
            bad.append(f"{mode}: a changed line is not marked as the witness's")
        for name, old, _new in edits:
            if apply(base.replace(old, ""), edits)[1] != name:
                bad.append(f"{mode}: a text without the {name} anchor was not refused by name")
        if apply(base + edits[0][1], edits)[1] != edits[0][0]:
            bad.append(f"{mode}: a text with the {edits[0][0]} anchor twice was not refused")
    slow = apply("".join(old for _n, old, _new in SLOW), SLOW)[0] or ""
    stuck = apply("".join(old for _n, old, _new in STUCK), STUCK)[0] or ""
    if "ownw_held(d, index)" not in slow or "ownw_trip(d) } // ownw" in slow or "ownw_pub = " in slow:
        bad.append("the slow mode holds no request, or trips the hub")
    if "ownw_held(d, index)" in stuck or "ownw_trip(d) } // ownw" not in stuck or "ownw_db(c, h)" not in stuck:
        bad.append("the stuck mode holds requests, or never trips, or rings the waiter's doorbell itself")
    n = sum(len(e) for e in MODES.values())
    print("ownw-witness selftest: " + ("ok" if not bad else "FAIL " + "; ".join(bad)) + f" ({n} edits, 2 modes)")
    return 0 if not bad else 1


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    if len(argv) not in (2, 3) or (len(argv) == 3 and argv[2] not in MODES):
        print("usage: ownw-witness.py KERNEL_DIR [slow|stuck] | --selftest", file=sys.stderr)
        return 2
    mode = argv[2] if len(argv) == 3 else "slow"
    f = Path(argv[1]) / "xhci" / "xhci.lu"
    out, missing = apply(f.read_text(), MODES[mode])
    if out is None:
        print(f"ownw-witness: the {missing} anchor is not in {f} once; nothing changed", file=sys.stderr)
        return 1
    f.write_text(out)
    print(f"ownw-witness: {len(MODES[mode])} {mode} edits applied to {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
