"""Exercise both cut runners through image setup, before building any fixtures."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CutSetup(unittest.TestCase):
    def test_setup(self):
        runner = Path(__file__).resolve().with_name("xw-cut.py")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "fix").mkdir()
            (work / "fix/manifest.json").write_text("{}")
            for mode, name in (("split", "XC.img"), ("unlink", "XU.img")):
                with self.subTest(mode=mode):
                    src = work / "fix" / name
                    content = mode.encode() + bytes(65536) + b"end"
                    src.write_bytes(content)
                    # Without a kernel.elf, symbol lookup must stop the real runner
                    # just after the copy and manifest load, before it can boot.
                    p = subprocess.run([sys.executable, "-I", "-B", runner, work, work, "bios",
                                        "unused", "cut.iso", "resume.iso", mode], capture_output=True, text=True)
                    stop = (f"FAIL XW-cut-{mode} bios: kernel/journal's x_modify is not one symbol "
                            "in kernel.elf (0 found): no breakpoint")
                    self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                    self.assertIn(stop, p.stdout.splitlines(), p.stderr)
                    dst = work / "bios" / f"cut-{mode}" / name
                    self.assertFalse(src.samefile(dst))
                    self.assertEqual(dst.read_bytes(), content)


if __name__ == "__main__":
    unittest.main()
