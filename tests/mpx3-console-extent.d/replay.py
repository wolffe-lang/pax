"""Wire records do not belong to the displayed terminal byte stream.

Use closed test transcripts, not a filter for arbitrary terminal output.
Check a kernel line in the middle of the application's current row, two
similarly spelled but unrelated lines, and unowned shutdown output.
"""
from pathlib import Path
import runpy
import sys

project = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'tools/screen-ref')).get('console_bytes')
start = b'PAX: the console\r\nuser: startup\r\nrun 1: /bin/probe\r\n'
keep = b'abcuser: friendly text\r\ndisplay: server message\r\n'
end = b'user: frames free 5000 before, 4980 with 1 processes, 5000 after\r\nhalt\r\n'
log = (start + b'user: exec pid 1 cr3 0x01 entry 0x02 rsp 0x03 argc 1 envc 3, 2 PT_LOAD: fake\r\n'
       + b'abcuser: probe pid 7 exit_group 37 after 1 runs\r\n'
       + b'user: friendly text\r\ndisplay: server message\r\n'
       + b'display: given back by probe pid 1 (release), 10 us\r\n' + end)
if not project or project(log) != start + keep + end:
    sys.exit('FAIL vt.replay owned diagnostics are not separate from tty output')
print('PASS vt.replay only session diagnostics omitted; boot, tty and shutdown bytes intact')

# The test kernel's clock calibration can finish before the first session,
# during it (even in the middle of a tty line), or after its leader exits.
calibration = (b'testwords: the TSC runs at 2693573668 Hz against kernel/clock over '
               b'1000 ms (a test kernel): the known hold is timed at it\r\n')
partial = b'testwords: the TSC runs at an unexpected rate\r\n'
wire = calibration + log.replace(b'abcuser:', b'abc' + calibration + partial + b'user:') + calibration
if project(wire) != calibration + start + keep.replace(b'abc', b'abc' + partial) + end + calibration:
    sys.exit('FAIL vt.calibration only the owned clock report must be absent from the picture')
print('PASS vt.calibration boot, session, shutdown and similar terminal bytes')
