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
