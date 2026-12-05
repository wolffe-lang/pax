#!/usr/bin/env python3
"""tests/mpx3-user.d/boundaries/selftest.py — rows.py's judges say no to every answer that is not the one wanted:
a missing, second, different or garbled line, a panic, a run that did not end, an answer Linux never gave. No boot.
"""
import importlib.util
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("boundary_rows", Path(__file__).with_name("rows.py"))
rows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rows)

LINUX = ["security: W3 child status 11", "security: W5 child status 5632"] + [
    "security: W1 %s cap %d result %d length 16 bounded %d" % (call, cap, -14 if cap == 0 else 4, int(cap in (0, 16)))
    for call in ("recvfrom", "recvmsg") for cap in (0, 1, 8, 16)]
END = "PAX: init /bin/%s ended with status 0; nothing left to run"


class Signals(unittest.TestCase):
    def test_pass(self):
        ok, why = rows.judge_signal("W3", ["security: W3 child status 11", END % "signals"], LINUX)
        self.assertTrue(ok, why)

    def test_no(self):
        for lines in ([END % "signals"],
                      ["security: W3 child status 11", "security: W3 child status 11", END % "signals"],
                      ["security: W3 child status 139", END % "signals"],
                      ["security: W3 child status 11"],
                      ["security: W3 child status 11", "PANIC overflow ./signal/signal.lu:707", END % "signals"],
                      ["security: W3 child status 11", END % "socket"]):
            self.assertFalse(rows.judge_signal("W3", lines, LINUX)[0], lines)

    def test_linux_must_have_answered(self):
        self.assertFalse(rows.judge_signal("W6", ["security: W6 child status 11", END % "signals"], LINUX)[0])
        twice = LINUX + ["security: W3 child status 11"]
        self.assertFalse(rows.judge_signal("W3", ["security: W3 child status 11", END % "signals"], twice)[0])

    def test_prefix_is_exact(self):
        # W5's answer is not W5-nostack's, nor the other way round
        self.assertFalse(rows.judge_signal("W5", ["security: W5-nostack child status 5632", END % "signals"], LINUX)[0])


class Socket(unittest.TestCase):
    def lines(self, call):
        return [l for l in LINUX if (" %s " % call) in l]

    def test_pass(self):
        for row, call in rows.SOCKET_ROWS.items():
            ok, why = rows.judge_socket(row, self.lines(call) + [END % "socket"], LINUX)
            self.assertTrue(ok, why)

    def test_no(self):
        good = self.lines("recvfrom")
        for lines in (good[1:] + [END % "socket"],
                      good + good[:1] + [END % "socket"],
                      [good[0].replace("result -14", "result 4")] + good[1:] + [END % "socket"],
                      good[::-1] + [END % "socket"],
                      good,
                      good + ["PANIC page fault", END % "socket"]):
            self.assertFalse(rows.judge_socket("W1-recvfrom", lines, LINUX)[0], lines)


class Uaccess(unittest.TestCase):
    def test_pass(self):
        for row in rows.UACCESS_ROWS:
            ok, why = rows.judge_uaccess(row, ["PASS " + r for r in rows.UACCESS_ROWS] + ["halt"])
            self.assertTrue(ok, why)

    def test_no(self):
        every = ["PASS " + r for r in rows.UACCESS_ROWS]
        for lines in (every, every + every + ["halt"], every[1:] + ["halt"],
                      every + ["FAIL UACCESS-positive: got 0x0", "halt"], every + ["PANIC page fault", "halt"]):
            self.assertFalse(rows.judge_uaccess("UACCESS-positive", lines)[0], lines)

    def test_firmware_controls(self):
        # OVMF can put cursor controls on the line of the first verdict; they go, the verdict stays exact
        text = "firmware\n\x1b[01;01H\x1b[01;01H" + "\n".join("PASS " + r for r in rows.UACCESS_ROWS) + "\nhalt\n"
        lines = rows.normal(text)
        self.assertTrue(all(rows.judge_uaccess(r, lines)[0] for r in rows.UACCESS_ROWS))
        garbled = rows.normal(text.replace("\x1b[01;01H", "not-a-control "))
        self.assertFalse(rows.judge_uaccess(rows.UACCESS_ROWS[0], garbled)[0])
        self.assertFalse(rows.judge_uaccess(rows.UACCESS_ROWS[0], rows.normal(text + "\x1b[31mPANIC x\x1b[0m\n"))[0])


if __name__ == "__main__":
    unittest.main()
