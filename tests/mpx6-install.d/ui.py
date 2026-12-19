#!/usr/bin/env python3
"""Pipe and PTY UI witnesses. No signals are sent; EOF/q ends each child."""
import fcntl
from pathlib import Path
import re
import os
import pty
import select
import struct
import subprocess
import sys
import termios
import time

program=sys.argv[1]
token='ERASE /dev/vdb 254:16-seq2 536870912 test ext3'
def ui(keys,*args):
    return subprocess.run([program,*args],input=keys,text=True,capture_output=True,timeout=10)

# The product's three labels live on one line. Independently hold each name
# to its status, then use that single line for the rendered summary checks.
source = (Path(__file__).resolve().parents[2] / 'user/install/ui.lu').read_text()
labels = re.findall(r'^const ROOT_LABELS: str = "([^"\n]+)"$', source, re.M)
assert len(labels) == 1, labels
four, three, two = labels[0].split('|')
status = (four.startswith('ext4 (preview), ') and three.startswith('ext3 (default), ')
          and two.startswith('ext2 (preview), ') and 'no journal' in two and 'fsck' in two
          and all('journalled (data=ordered)' in label for label in (four, three)))
print(('PASS' if status else 'FAIL') + ' I-profile-labels: ext4 preview, ext3 default, ext2 preview', flush=True)

# One answer per original prompt, no extra newline after the target. The
# 1 GiB disk could hold ext4; that must not introduce a question or a hint.
keys = '2\nalice\nn\nyes\n'
expected = ('Target number, n/p then Enter, Enter selects, q cancels: pax-install> '
            'New user name (uid/gid 1000; q cancels): pax-install> '
            'Install the lair, the wolf games? y/n (no default): pax-install> ')
p = ui(keys, '--large')
if (p.returncode != 0 or expected not in p.stdout or p.stdout.count('pax-install> ') != 4
        or 'UI confirmed vdb alice false ext3' not in p.stdout or 'ext4' in p.stdout):
    print('FAIL I-guided-stream: changed the questions or the default', flush=True)
    sys.exit(1)
for args, profile, label in [((), 'ext3', three), (('--ext3',), 'ext3', three),
                             (('--ext2-preview',), 'ext2', two), (('--ext4-preview',), 'ext4', four)]:
    p = ui(keys, *args)
    assert p.returncode == 0 and f'UI confirmed vdb alice false {profile}' in p.stdout, p.stdout
    assert expected in p.stdout and p.stdout.count('pax-install> ') == 4, p.stdout
    assert f'The root file system is {label}.\n' in p.stdout, p.stdout
    warning = 'A power cut during installation can leave this disk unusable. Start the installation again; it cannot resume.'
    assert warning in p.stdout and p.stdout.index(warning) < p.stdout.index('Type yes'), p.stdout
    assert ('directory Linux creates with extents' in p.stdout) == (profile == 'ext4'), p.stdout
    assert ('ext4' in p.stdout) == (profile == 'ext4'), p.stdout
p = ui('2\n1\nalice\nn\nyes\n', '--large')
assert p.returncode == 0 and p.stdout.count('New user name') == 2 and 'UI confirmed vdb alice false ext3' in p.stdout, p.stdout
print('PASS I-guided-stream: original prompts and answers, explicit flags, no file system question')
p = ui('2\nalice\nn\n', '--small')
assert p.returncode == 1 and 'UI result too_small_for_ext3' in p.stdout and 'Type yes' not in p.stdout, p.stdout
print('PASS I-guided-small: insufficient space refuses ext3 without changing format')

def summary_for(label):
    return ('Erase Samsung SSD 860, serial PX71-VDB (0.5 GB, /dev/vdb), and install PAX?\n'
            f'The root file system is {label}.\n'
            'Type yes to install; anything else cancels: pax-install> ')
summary, summary2 = summary_for(three), summary_for(two)
for prefix in ['', '2\n', '2\nalice\n', '2\nalice\ny\n']:
    p=ui(prefix)
    assert p.returncode==1 and 'UI result cancelled' in p.stdout,(prefix,p.stdout,p.stderr)
print('PASS I-ui-eof: EOF at every prewrite prompt cancels')
for game,expected in [('y','true'),('n','false')]:
    p=ui(f'n\np\n2\nalice\n\n{game}\nyes\n')
    assert p.returncode==0 and f'UI confirmed vdb alice {expected}' in p.stdout,(p.stdout,p.stderr)
    assert 'An explicit y or n is required.' in p.stdout
    assert 'PAX install plan v2\nformat ext3 (journal 4096 blocks' in p.stdout and 'capacity_bytes 536870912' in p.stdout,p.stdout
    assert summary in p.stdout,p.stdout
    for gone in ['confirmation ', 'Type ext2-preview', token]:
        assert gone not in p.stdout,(gone,p.stdout)
print('PASS I-ui-answers: navigation, full plan, both games answers, no blank default; the summary names the disk and yes installs')
p=ui('2\nalice\nn\nyes\n','--ext2-preview')
assert p.returncode==0 and 'UI confirmed vdb alice false ext2' in p.stdout,(p.stdout,p.stderr)
assert 'PAX install plan v1\nformat ext2-developer-preview (NO journal; not ext3)' in p.stdout and summary2 in p.stdout,p.stdout
p=ui('2\nalice\nn\nyes\n')
assert p.returncode==0 and 'UI confirmed vdb alice false ext3' in p.stdout,(p.stdout,p.stderr)
print('PASS I-ui-profile: the guided plan is ext3 by default; --ext2-preview plans ext2, with its original plan')
for word in ['y', 'YES', 'Yes', 'q', '', token, 'ext2-preview', 'ext3', 'confirmation '+token]:
    p=ui(f'2\nalice\ny\n{word}\n')
    assert p.returncode==1 and 'UI result cancelled' in p.stdout and summary in p.stdout,(word,p.stdout,p.stderr)
    assert 'UI confirmed' not in p.stdout,(word,p.stdout)
print('PASS I-ui-confirmation: only yes installs; y, YES, Yes, q, empty, the old token, ext2-preview and the old confirmation line each cancel')
master,slave=pty.openpty()
fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',24,80,0,0))
p=subprocess.Popen([program],stdin=slave,stdout=slave,stderr=slave,close_fds=True)
os.close(slave)
received=bytearray()
def wait_for(needle):
    deadline=time.monotonic()+5
    while needle not in received:
        assert time.monotonic()<deadline,bytes(received)
        if select.select([master],[],[],0.1)[0]: received.extend(os.read(master,65536))
try:
    wait_for(b'80x24')
    fcntl.ioctl(master,termios.TIOCSWINSZ,struct.pack('HHHH',40,100,0,0))
    os.write(master,b'n\n')
    wait_for(b'100x40')
    os.write(master,b'q\n')
    assert p.wait(timeout=5)==1
finally:
    os.close(master)
    p.wait(timeout=5)
print('PASS I-ui-resize: terminal dimensions refreshed between pages; q exits')
if not status:
    sys.exit(1)
