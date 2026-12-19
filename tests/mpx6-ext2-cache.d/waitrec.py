#!/usr/bin/env python3
"""tests/mpx6-ext2-cache.d/waitrec.py — the wait record's rows (pax#957, pax#970, pax#966): what the test build's
/proc/pax-diskwait says about each long wait under the kernel lock, judged against the probe's own clock.

The test build (tools/build-kernel --test-words) records every wait for a disk request made holding the kernel lock
that lasts 1/64 s or more (kernel/block's three waits: a synchronous request's own, a FLUSH's own, and a forced `reap`
of the request the driver already had), and /proc/pax-diskwait shows the records not shown before, oldest first:

  disk-wait SEQ cpu C site own|flush|reap t0 T0 t1 T1 hand H op in|out|flush|other own ORIGIN behind ORIGIN|-
            sector X sectors N pid P key K hold HS slot SL inherited 0|1
  disk-wait-books records R shown S dropped D unheld U long L hz HZ more M

T0, T1, H and HS are the TSC (raw cycles; HZ the kernel's own rate). `own` is the awaited request's own origin;
`behind` the origin of the synchronous request that waited for it (kernel/block's S_BEHIND), `-` when none. `pid` is
the process whose thread waited (and so held the kernel lock throughout), `key` the entry its hold began with (a call's
number, 512 + a vector for a fault or a tick), `hold` that hold's start.

The probe (`churn waitrec`, user/elf/churn.c) reads the TSC around each call it times and prints:

  waitrec: prober P
  waitrec: behind I u0 U0 u1 U1 child C       a statx of a cold path while child C's FLUSH is held
  waitrec: holder I u0 U0 u1 U1 writer C      a gap in its own getppid loop while writer C fsyncs (FLUSHes held)
  waitrec: read I u0 U0 u1 U1                 a statx of a cold path while each metadata read is held
  disk-wait ... / disk-wait-books ...         /proc/pax-diskwait, read after each phase until `more 0`
  waitrec: no /proc/pax-diskwait (ERRNO)      a kernel without the record

Rows (each boot's; the boot `waitrec` holds every FLUSH, `waitread` every metadata read):
  WAITREC-FLUSH-BEHIND  every behind round of BEHIND_MS or more (at least BEHIND_MET of them, or the planted FLUSH was
            not met) is covered by one record of the prober's own: site reap, op flush, own flush, behind meta-read,
            handed over before it began and held FLUSH_FLOOR of the hold since its hand-over. A plant that files the
            awaited request under the waiter's origin (#966's counting) or names the waiter's op fails here.
  WAITREC-SLOW-READ     every read round of READ_MS or more (at least READ_MET) is covered by records of the prober's
            own, each site own, op in, own meta-read, behind -, and each READ_FLOOR to READ_CEIL of the hold long (by
            the kernel's TSC rate): one record per held read, so a stat that makes several (the red kit's rounds held
            four, one, two, one, one and one) is covered by as many records, never one record spanning them.
  WAITREC-OTHER-HOLDER  every gap of HOLDER_MS or more in the prober's getppid loop (at least HOLDER_MET) is covered
            by the writer's records and overlapped by none of the prober's. A plant that names the wrong process
            fails here.
  WAITREC-BOOKS         every record at least the threshold long, the records all shown, and their summed time no
            more than the io-late line's `under-us` (the same waits, timed by the same stamps).
  WAITREC-DROPPED       the ring dropped none.
  WAITREC-UNHELD        no record was taken without the kernel lock held.
Every row FAILs "no record" when the boot printed no disk-wait-books line (a kernel without the record).
Coverage is in TSC cycles with TOL_MS either side of the probe's stamps; each row prints its smallest margins.

  waitrec.py --selftest   each row PASS on a well-formed take and FAIL on each planted fault, "no record" on a take
                          without the record
"""
import re
import sys

BEHIND_MS, BEHIND_MET, FLUSH_FLOOR = 500, 3, 0.95  # the hold is the boot's own `hold-ms`
READ_MS, READ_MET, READ_FLOOR, READ_CEIL = 250, 4, 0.97, 1.10  # of the boot's own `mread-ms`, per record
HOLDER_MS, HOLDER_MET = 500, 2
COVER = 0.90
TOL_MS = 1.0
ROWS = ("FLUSH-BEHIND", "SLOW-READ", "OTHER-HOLDER", "BOOKS", "DROPPED", "UNHELD")
REC = re.compile(r"^disk-wait (\d+) cpu (\d+) site (own|flush|reap) t0 (\d+) t1 (\d+) hand (\d+) op (\w+) own ([\w-]+) "
                 r"behind ([\w-]+) sector (\d+) sectors (\d+) pid (\d+) key (\d+) hold (\d+) slot (\d+) inherited ([01])$",
                 re.M)
BOOKS = re.compile(r"^disk-wait-books records (\d+) shown (\d+) dropped (\d+) unheld (\d+) long (\d+) hz (\d+) more (\d+)$",
                   re.M)
ROUND = re.compile(r"^waitrec: (behind|holder|read) (\d+) u0 (\d+) u1 (\d+)(?: (?:child|writer) (\d+))?$", re.M)


def parse(text):
    """The take's probe lines and records: {prober, rounds: {kind: [(i, u0, u1, other)]}, recs, books, under_us,
    holds: {hold-ms, mread-ms}}."""
    t = {"prober": None, "rounds": {"behind": [], "holder": [], "read": []}, "recs": [], "books": None,
         "under_us": None, "holds": {}}
    m = re.search(r"^waitrec: prober (\d+)$", text, re.M)
    t["prober"] = int(m.group(1)) if m else None
    for k, i, u0, u1, o in ROUND.findall(text):
        t["rounds"][k].append((int(i), int(u0), int(u1), int(o) if o else None))
    for g in REC.findall(text):
        t["recs"].append(dict(seq=int(g[0]), cpu=int(g[1]), site=g[2], t0=int(g[3]), t1=int(g[4]), hand=int(g[5]),
                              op=g[6], own=g[7], behind=g[8], sector=int(g[9]), sectors=int(g[10]), pid=int(g[11]),
                              key=int(g[12]), hold=int(g[13]), slot=int(g[14]), inherited=int(g[15])))
    b = BOOKS.findall(text)
    if b:
        last = b[-1]
        t["books"] = dict(zip(("records", "shown", "dropped", "unheld", "long", "hz", "more"), map(int, last)))
        t["books"]["lines"] = len(b)
    late = re.findall(r"^klock-late: wr-end .*$", text, re.M)
    if late:
        m = re.search(r" under-us (\d+)", late[-1])
        t["under_us"] = int(m.group(1)) if m else None
        for k in ("hold-ms", "mread-ms"):
            m = re.search(rf" {k} (\d+)", late[-1])
            if m:
                t["holds"][k] = int(m.group(1))
    return t


def overlap(a0, a1, b0, b1):
    return max(0, min(a1, b1) - max(a0, b0))


def covered(u0, u1, recs):
    """How much of [u0, u1] the records cover, their intervals merged."""
    spans = sorted((max(r["t0"], u0), min(r["t1"], u1)) for r in recs if r["t1"] > u0 and r["t0"] < u1)
    tot, end = 0, u0
    for a, b in spans:
        a = max(a, end)
        if b > a:
            tot += b - a
            end = b
    return tot


def no_record(t):
    """The FAIL of a take without the record, with what the probe saw by its own clock (the scene, still judged)."""
    text = t.get("text", "")
    why = "no record: no disk-wait-books line"
    m = re.search(r"^waitrec: no /proc/pax-diskwait \((\w+)\)$", text, re.M)
    why += f" (the probe: no /proc/pax-diskwait, {m.group(1)})" if m else ""
    h = re.search(r"^waitrec: hz (\d+) ", text, re.M)
    hz = int(h.group(1)) if h else 0
    for k, floor in (("behind", BEHIND_MS), ("holder", HOLDER_MS), ("read", READ_MS)):
        rs = t["rounds"][k]
        if rs and hz:
            long_ = sum(ms(u1 - u0, hz) >= floor for _i, u0, u1, _o in rs)
            why += f"; {k}: {long_} of {len(rs)} of {floor} ms or more by the probe's clock (max " \
                   f"{max(ms(u1 - u0, hz) for _i, u0, u1, _o in rs):.1f} ms)"
        elif rs:
            why += f"; {k}: {len(rs)} rounds (no TSC rate from the probe)"
    return why


def ms(c, hz):
    return c * 1000.0 / hz


def judge(row, t):
    """(ok, why) for one row on one take."""
    b = t["books"]
    rounds = t["rounds"]
    seen = {k: len(v) for k, v in rounds.items()}
    if b is None:
        return False, no_record(t)
    hz = b["hz"]
    if hz < 1000000:
        return False, f"the record states no TSC rate (hz {hz})"
    tol = hz * TOL_MS / 1000.0
    p = t["prober"]
    recs = t["recs"]
    if row == "DROPPED":
        seqs = [r["seq"] for r in recs]
        gaps = [(x, y) for x, y in zip(seqs, seqs[1:]) if y != x + 1] + ([(0, seqs[0])] if seqs and seqs[0] != 1 else [])
        return b["dropped"] == 0 and not gaps, (f"{b['dropped']} records dropped by the ring (want 0) of "
                                                f"{b['records']}" + (f"; sequence gaps {gaps[:4]}" if gaps else
                                                                     "; the sequence whole"))
    if row == "UNHELD":
        return b["unheld"] == 0, f"{b['unheld']} records taken without the kernel lock held (want 0) of {b['records']}"
    if row == "BOOKS":
        why = []
        short = [r["seq"] for r in recs if r["t1"] - r["t0"] < b["long"]]
        if short:
            why.append(f"records shorter than the threshold ({b['long']} cycles): seq {short[:8]}")
        if b["shown"] != b["records"] or b["more"] != 0 or len(recs) != b["records"]:
            why.append(f"{len(recs)} records printed, the books say {b['records']} recorded, {b['shown']} shown, "
                       f"{b['more']} more")
        tot_us = sum(int(ms(r["t1"] - r["t0"], hz) * 1000) for r in recs)
        if t["under_us"] is None:
            why.append("no io-late line at wr-end (under-us)")
        elif tot_us > t["under_us"] + len(recs):
            why.append(f"the records sum to {tot_us} us, more than the {t['under_us']} us under the lock in all")
        return not why, ("; ".join(why) if why else
                         f"{len(recs)} records, each at least {b['long']} cycles ({ms(b['long'], hz):.2f} ms), all "
                         f"shown, {tot_us} us in all against {t['under_us']} us under the lock")
    if p is None:
        return False, "no `waitrec: prober` line"
    if row == "FLUSH-BEHIND":
        hold = t["holds"].get("hold-ms")
        if not hold:
            return False, f"the boot states no FLUSH hold (hold-ms {hold})"
        met = [r for r in rounds["behind"] if ms(r[2] - r[1], hz) >= BEHIND_MS]
        if len(met) < BEHIND_MET:
            return False, f"the planted FLUSH was met in {len(met)} of {len(rounds['behind'])} rounds (want >= " \
                          f"{BEHIND_MET} of {BEHIND_MS} ms or more): the scene, not the record"
        bad, margins = [], []
        for i, u0, u1, _c in met:
            mine = [r for r in recs if r["pid"] == p and overlap(u0 - tol, u1 + tol, r["t0"], r["t1"]) > 0]
            good = [r for r in mine if r["site"] == "reap" and r["op"] == "flush" and r["own"] == "flush"
                    and r["behind"] == "meta-read" and r["hand"] < r["t0"]
                    and ms(r["t1"] - r["hand"], hz) >= FLUSH_FLOOR * hold
                    and r["t0"] >= u0 - tol and r["t1"] <= u1 + tol
                    and covered(u0, u1, [r]) >= COVER * (u1 - u0)]
            if len(good) != 1:
                seen_as = ", ".join(f"site {r['site']} op {r['op']} own {r['own']} behind {r['behind']} "
                                    f"{ms(r['t1'] - r['t0'], hz):.1f} ms" for r in mine[:3]) or "none of the prober's"
                bad.append(f"round {i} ({ms(u1 - u0, hz):.1f} ms): {len(good)} matching records; seen: {seen_as}")
            else:
                margins += [good[0]["t0"] - u0, u1 - good[0]["t1"]]
        why = (f"{len(met)} of {len(rounds['behind'])} rounds met the held FLUSH ({hold} ms, the kernel's own)" +
               (f"; smallest stamp margin {ms(min(margins), hz):.3f} ms" if margins else ""))
        return not bad, why + ("; " + " | ".join(bad[:4]) if bad else
                               "; each covered by one record of the prober's: reap of a held FLUSH behind its "
                               "metadata read")
    if row == "SLOW-READ":
        mr = t["holds"].get("mread-ms")
        if not mr:
            return False, f"the boot states no metadata-read hold (mread-ms {mr})"
        met = [r for r in rounds["read"] if ms(r[2] - r[1], hz) >= READ_MS]
        if len(met) < READ_MET:
            return False, f"the planted read was met in {len(met)} of {len(rounds['read'])} rounds (want >= " \
                          f"{READ_MET} of {READ_MS} ms or more): the scene, not the record"
        bad, margins = [], []
        for i, u0, u1, _c in met:
            mine = [r for r in recs if r["pid"] == p and overlap(u0 - tol, u1 + tol, r["t0"], r["t1"]) > 0]
            good = [r for r in mine if r["site"] == "own" and r["op"] == "in" and r["own"] == "meta-read"
                    and r["behind"] == "-" and READ_FLOOR * mr <= ms(r["t1"] - r["t0"], hz) <= READ_CEIL * mr
                    and r["t0"] >= u0 - tol and r["t1"] <= u1 + tol]
            if not good or len(good) != len(mine) or covered(u0, u1, good) < COVER * (u1 - u0):
                seen_as = ", ".join(f"site {r['site']} op {r['op']} own {r['own']} behind {r['behind']} "
                                    f"{ms(r['t1'] - r['t0'], hz):.1f} ms" for r in mine[:3]) or "none of the prober's"
                bad.append(f"round {i} ({ms(u1 - u0, hz):.1f} ms): {len(good)} of {len(mine)} records as wanted; "
                           f"seen: {seen_as}")
            else:
                margins += [min(r["t0"] for r in good) - u0, u1 - max(r["t1"] for r in good)]
        why = (f"{len(met)} of {len(rounds['read'])} rounds met the held metadata read ({mr} ms, the kernel's own)" +
               (f"; smallest stamp margin {ms(min(margins), hz):.3f} ms" if margins else ""))
        return not bad, why + ("; " + " | ".join(bad[:4]) if bad else
                               "; each covered by the prober's own metadata reads, none behind another request")
    if row == "OTHER-HOLDER":
        met = [r for r in rounds["holder"] if ms(r[2] - r[1], hz) >= HOLDER_MS]
        if len(met) < HOLDER_MET:
            return False, f"the writer's hold was met in {len(met)} of {len(rounds['holder'])} gaps (want >= " \
                          f"{HOLDER_MET} of {HOLDER_MS} ms or more): the scene, not the record"
        bad = []
        for i, u0, u1, w in met:
            theirs = [r for r in recs if r["pid"] == w]
            mine = [r for r in recs if r["pid"] == p and overlap(u0, u1, r["t0"], r["t1"]) > 0.5 * (u1 - u0)]
            c = covered(u0 - tol, u1 + tol, theirs)
            if c < COVER * (u1 - u0) or mine:
                bad.append(f"gap {i} ({ms(u1 - u0, hz):.1f} ms): the writer's ({w}) records cover "
                           f"{ms(c, hz):.1f} ms, {len(mine)} of the prober's overlap it")
        return not bad, (f"{len(met)} of {len(rounds['holder'])} gaps of {HOLDER_MS} ms or more" +
                         ("; " + " | ".join(bad[:4]) if bad else
                          "; each covered by the writer's waits under the lock, none by the prober's"))
    raise ValueError(row)


# --- the self-test: synthetic takes ------------------------------------------------------------------------------
HZ = 3_600_000_000
LONG = HZ // 64


def c(ms_):
    return int(ms_ * HZ / 1000)


def rec(seq, site, t0, t1, hand, op, own, behind, pid, key=332):
    return (f"disk-wait {seq} cpu 3 site {site} t0 {t0} t1 {t1} hand {hand} op {op} own {own} behind {behind} "
            f"sector 4096 sectors 8 pid {pid} key {key} hold {t0 - c(0.01)} slot 7 inherited 0")


def take(kind, plant=None, recs_on=True):
    """A synthetic serial text: kind 'waitrec' (behind + holder rounds) or 'waitread' (read rounds)."""
    P, C = 40, 41
    lines = [f"waitrec: prober {P}", f"waitrec: hz {HZ} (the TSC over 200 ms of CLOCK_MONOTONIC)"]
    recs = []
    base = 10 ** 12
    if kind == "waitrec":
        for i in range(4):
            u0 = base + c(2000 * i)
            hand = u0 - c(60)
            t0, t1 = u0 + c(0.2), u0 + c(940)
            lines.append(f"waitrec: behind {i} u0 {u0} u1 {t1 + c(2)} child {C}")
            op, own, behind, pid = "flush", "flush", "meta-read", P
            if plant == "origin":
                own = "meta-read"  # #966's filing: the awaited request under the waiter's origin
            if plant == "op":
                op = "in"  # the waiter's own op
            recs.append(rec(len(recs) + 1, "reap", t0, t1, hand, op, own, behind, pid))
        for i in range(3):
            u0 = base + c(10000 + 2000 * i)
            lines.append(f"waitrec: holder {i} u0 {u0} u1 {u0 + c(720)} writer {C}")
            pid = 1 if plant == "pid" else C
            recs.append(rec(len(recs) + 1, "reap", u0 + c(1), u0 + c(719), u0 - c(300), "flush", "flush", "-", pid, 74))
        late = "klock-late: wr-end seen 9 under-us 99999999 hold-ms 1000 mread-ms 0"
    else:
        for i in range(5):
            u0 = base + c(1000 * i)
            lines.append(f"waitrec: read {i} u0 {u0} u1 {u0 + c(605)}")
            if plant == "merged" and i == 2:
                # one record over two held reads: what a stamp misplaced around the pair would record
                recs.append(rec(len(recs) + 1, "own", u0 + c(1), u0 + c(603), u0 + c(1), "in", "meta-read", "-", P))
                continue
            for k in range(2):
                t0 = u0 + c(1 + 302 * k)
                recs.append(rec(len(recs) + 1, "own", t0, t0 + c(301), t0, "in", "meta-read", "-", P))
        late = "klock-late: wr-end seen 9 under-us 99999999 hold-ms 0 mread-ms 300"
    if plant == "gap":
        recs = recs[:1] + recs[2:]
    n = len(recs)
    dropped = 2 if plant == "dropped" else 0
    unheld = 1 if plant == "unheld" else 0
    if plant == "short":
        recs.append(rec(n + 1, "own", base, base + LONG - 5, base, "in", "meta-read", "-", 99))
        n += 1
    if recs_on:
        lines += recs[:n // 2]
        lines.append(f"disk-wait-books records {n} shown {n // 2} dropped {dropped} unheld {unheld} long {LONG} hz {HZ} "
                     f"more {n - n // 2}")
        lines += recs[n // 2:]
        lines.append(f"disk-wait-books records {n} shown {n} dropped {dropped} unheld {unheld} long {LONG} hz {HZ} "
                     "more 0")
    else:
        lines.append("waitrec: no /proc/pax-diskwait (ENOENT)")
    lines.append(late)
    return "\n".join(lines) + "\n"


def run_row(row, text):
    t = parse(text)
    t["text"] = text
    return judge(row, t)


def selftest():
    bad, cases = [], 0
    boots = {"FLUSH-BEHIND": "waitrec", "OTHER-HOLDER": "waitrec", "SLOW-READ": "waitread"}
    for row in ROWS:
        for boot in ([boots[row]] if row in boots else ["waitrec", "waitread"]):
            ok, why = run_row(row, take(boot))
            cases += 1
            if not ok:
                bad.append(f"{row} on a good {boot} take FAILed: {why}")
            ok, why = run_row(row, take(boot, recs_on=False))
            cases += 1
            if ok or not why.startswith("no record"):
                bad.append(f"{row} without the record did not FAIL 'no record': {ok} {why}")
    planted = (("origin", "FLUSH-BEHIND", "waitrec", "own meta-read"), ("op", "FLUSH-BEHIND", "waitrec", "op in"),
               ("pid", "OTHER-HOLDER", "waitrec", "the writer's (41) records cover 0.0 ms"),
               ("dropped", "DROPPED", "waitrec", "2 records dropped"), ("gap", "DROPPED", "waitread", "sequence gaps"),
               ("unheld", "UNHELD", "waitread", "1 records"),
               ("short", "BOOKS", "waitread", "shorter than the threshold"),
               ("merged", "SLOW-READ", "waitread", "round 2"))
    for plant, row, boot, word in planted:
        ok, why = run_row(row, take(boot, plant))
        cases += 1
        if ok or word not in why:
            bad.append(f"plant {plant}: {row} {'PASSed' if ok else 'FAILed without naming ' + repr(word)}: {why}")
    # a round the planted FLUSH did not meet is the scene's failure, named as such
    text = re.sub(r"u1 (\d+) child", lambda m: f"u1 {int(m.group(1)) - c(900)} child", take("waitrec"))
    ok, why = run_row("FLUSH-BEHIND", text)
    cases += 1
    if ok or "the scene, not the record" not in why:
        bad.append(f"a scene that missed the FLUSH was not named: {ok} {why}")
    return bad, cases


def main(argv):
    if argv[1:] == ["--selftest"]:
        bad, cases = selftest()
        for b in bad:
            print("waitrec selftest: FAIL " + b)
        print(f"WAITREC-SELFTEST cases={cases} " + ("FAIL" if bad else "ok"))
        return 1 if bad else 0
    print(__doc__.strip().splitlines()[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
