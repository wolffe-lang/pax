#!/usr/bin/env python3
"""hostshare.py: how long a guest's processors waited for one of the host's.

A row that needs a program to run out of a budget of time, or a scene that must fall into a second, says nothing when the
host took the processor away meanwhile. The guest cannot tell; the host can. While a guest runs, `Share` reads for every
QEMU below this process, about five times a second, each thread's /proc/PID/task/TID/schedstat: the time it ran and the time it stood
in line, ready to run, in nanoseconds. Beside them stands the time a hypervisor below the host kept from it (`steal` in
/proc/stat, all processors, in ticks of 1/100 s).

  python3 -I -B tests/mpx6-ext2-cache.d/hostshare.py --selftest   on a /proc made up here
"""
import os
import sys
import tempfile
import threading
from pathlib import Path

EVERY = 0.2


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
        assert s.words() == "the guest's threads ran 13 ms and waited 7 ms for a processor of the host; 40 ms kept from the host itself"
    with tempfile.TemporaryDirectory() as d, Share(d, 10) as s:
        pass
    assert s.ran is None and "not known" in s.words()
    print("PASS HOSTSHARE selftest: our guest alone, threads added up, a host without the counts")


if __name__ == "__main__":
    if sys.argv[1:] != ["--selftest"]:
        sys.exit("usage: hostshare.py --selftest")
    selftest()
