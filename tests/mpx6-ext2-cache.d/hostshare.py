#!/usr/bin/env python3
"""hostshare.py: how long a guest's processors waited for one of the host's.

A row that needs a program to run out of a budget of time, or a scene that must fall into a second, says nothing when the
host took the processor away meanwhile. The guest cannot tell; the host can. While a guest runs, `Share` reads for every
QEMU below this process, about five times a second, each thread's /proc/PID/task/TID/schedstat: the time it ran and the time it stood
in line, ready to run, in nanoseconds. Beside them stands the time a hypervisor below the host kept from it (`steal` in
/proc/stat, all processors, in ticks of 1/100 s).

FACTOR: a scene that came out wrong is not judged when the guest waited more than FACTOR times as long as it ran (`too_slow`). It
rests on one host of 8 processors, two takes at each load (programs that only count, beside a guest of 4 processors or fewer):

  waited for each second run     FLUSH-HOLD-klockhold, WAITREC-OTHER-HOLDER     WAITREC-SLOW-READ
  0 to 0.9 (no others, or 1 a processor)   as wanted                            as wanted
  1.2 to 2.9 (2 a processor)               as wanted (up to 2.1)                as wanted (up to 2.9)
  3.5 to 6.5 (4 a processor)               both wrong, both takes (from 4.2)    as wanted (from 3.5)
  7.4 to 13.4 (8 a processor)              both wrong, both takes (from 8.5)    wrong once, at 13.4

Nothing was measured between 2.1 and 4.2 for the first two, so 3 is a place in a gap and not a measured edge. Every take prints what it
waited (rows.py's HOST line), also when it passes, so that the number can be moved by what other hosts show.

  python3 -I -B tests/mpx6-ext2-cache.d/hostshare.py --selftest   on a /proc made up here
"""
import os
import sys
import tempfile
import threading
from pathlib import Path

EVERY = 0.2
FACTOR = 3


def too_slow(ran, waited):
    """Whether a guest that ran and waited so long (ms; None: not known) was kept off the host's processors too long for its scene."""
    return ran is not None and waited is not None and waited > FACTOR * ran


def numbers(p):
    try:
        return [int(w) for w in p.read_text().split()]
    except (OSError, ValueError):
        return []


def parents(proc):
    """{pid: (its parent, its command)} of every process of `proc`."""
    out = {}
    for d in proc.iterdir():
        if d.name.isdigit():
            try:
                s = (d / "stat").read_text()
                name, rest = s[s.index("(") + 1:s.rindex(")")], s[s.rindex(")") + 2:].split()
                out[int(d.name)] = (int(rest[1]), name)
            except (OSError, ValueError, IndexError):
                pass  # it ended meanwhile
    return out


def guests(proc, top):
    """The QEMUs below process `top`."""
    ps, out = parents(proc), []
    for pid, (up, name) in ps.items():
        seen = set()
        while up in ps and up != top and up not in seen:
            seen.add(up)
            up = ps[up][0]
        if up == top and name.startswith("qemu-system"):
            out.append(pid)
    return out


def steal(proc):
    try:
        line = (proc / "stat").read_text().split("\n", 1)[0].split()
        return int(line[8]) if line[0] == "cpu" else None
    except (OSError, ValueError, IndexError):
        return None


class Share:
    """`with Share() as s:` round a guest; then s.ran and s.waited in ms, s.steal in ms, or None where they cannot be read."""

    def __init__(self, proc="/proc", top=None):
        self.proc, self.top = Path(proc), os.getpid() if top is None else top
        self.seen, self.done = {}, threading.Event()
        self.ran = self.waited = self.steal = None

    def look(self):
        for pid in guests(self.proc, self.top):
            for t in (self.proc / str(pid) / "task").glob("*/schedstat"):
                n = numbers(t)
                if len(n) >= 2:
                    self.seen[(pid, t.parent.name)] = n[:2]  # both only grow: the last look at a thread is its sum

    def turns(self):
        while not self.done.wait(EVERY):
            self.look()

    def __enter__(self):
        self.stolen = steal(self.proc)
        self.thread = None
        if (self.proc / "self/schedstat").exists():
            self.thread = threading.Thread(target=self.turns, daemon=True)
            self.thread.start()
        return self

    def __exit__(self, *_):
        self.done.set()
        if self.thread:
            self.thread.join()
        if self.seen:
            self.ran, self.waited = (sum(v[k] for v in self.seen.values()) // 1000000 for k in (0, 1))
        now = steal(self.proc)
        if now is not None and self.stolen is not None:
            self.steal = (now - self.stolen) * 10

    def words(self):
        if self.ran is None:
            return "the guest's share of the host is not known here"
        return (f"the guest's threads ran {self.ran} ms and waited {self.waited} ms for a processor of the host"
                + (f", {self.waited / self.ran:.1f} times as long" if self.ran else "")
                + ("" if self.steal is None else f"; {self.steal} ms kept from the host itself"))


def selftest():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)

        def made(pid, up, name, threads=()):
            (p / str(pid) / "task").mkdir(parents=True)
            (p / str(pid) / "stat").write_text(f"{pid} ({name}) S {up} 1 1 0\n")
            for tid, ran, waited in threads:
                (p / str(pid) / "task" / str(tid)).mkdir()
                (p / str(pid) / "task" / str(tid) / "schedstat").write_text(f"{ran} {waited} 3\n")

        (p / "self").mkdir()
        (p / "self/schedstat").write_text("1 1 1\n")
        (p / "stat").write_text("cpu  1 2 3 4 5 6 7 8 9 10\n")
        made(10, 1, "python3")
        made(11, 10, "bash (a) b")
        made(12, 11, "qemu-system-x86", ((12, 5000000, 1000000), (13, 7000000, 2000000)))
        made(20, 1, "qemu-system-x86", ((20, 9000000000, 9000000000),))  # no child of ours
        assert guests(p, 10) == [12]
        with Share(p, 10) as s:
            s.look()
            (p / "12/task/13/schedstat").write_text("8000000 6000000 4\n")
            (p / "stat").write_text("cpu  1 2 3 4 5 6 7 12 9 10\n")
            s.look()
        assert (s.ran, s.waited, s.steal) == (13, 7, 40), (s.ran, s.waited, s.steal)
        assert s.words() == "the guest's threads ran 13 ms and waited 7 ms for a processor of the host, 0.5 times as long; 40 ms kept from the host itself"
    with tempfile.TemporaryDirectory() as d, Share(d, 10) as s:
        pass
    assert s.ran is None and "not known" in s.words() and not too_slow(s.ran, s.waited)
    # the takes the factor rests on, and both sides of it
    assert not any(too_slow(r, w) for r, w in ((27137, 155), (21311, 7245), (103288, 78369), (10716, 21248), (59055, 125449), (8972, 25607)))
    assert all(too_slow(r, w) for r, w in ((5871, 28448), (4616, 30219), (32914, 138514), (21555, 135097), (4247, 42635), (6403, 85768)))
    assert [too_slow(1000, w) for w in (2999, 3000, 3001)] == [False, False, True] and too_slow(0, 1)
    print("PASS HOSTSHARE selftest: our guest alone, threads added up, a host without the counts; the factor on its takes and at its edge")


if __name__ == "__main__":
    if sys.argv[1:] != ["--selftest"]:
        sys.exit("usage: hostshare.py --selftest")
    selftest()
