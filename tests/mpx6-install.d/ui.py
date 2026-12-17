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
# px78b (R-P6-confirm): after the plan, one summary naming the disk by
# model, serial, size and node, the root's notice folded in, and one word.
# px162: ext3 is the default; --ext2-preview names ext2 (the witness's argument).
summary=('Erase Samsung SSD 860, serial PX71-VDB (0.5 GB, /dev/vdb), and install PAX?\n'
         'The root file system is ext3, journalled (data=ordered); pax-install --ext2-preview installs ext2 without a journal.\n'
         'Type yes to install; anything else cancels: pax-install> ')
summary2=('Erase Samsung SSD 860, serial PX71-VDB (0.5 GB, /dev/vdb), and install PAX?\n'
          'The root file system is ext2 without a journal.\n'
          'Type yes to install; anything else cancels: pax-install> ')
def ui(keys,*args):
    return subprocess.run([program,*args],input=keys,text=True,capture_output=True)
# One question after the target. The 1 GiB witness can take all three profiles.
source = (Path(__file__).resolve().parents[2] / 'user/install/ui.lu').read_text()
labels = re.findall(r'^const ROOT_LABELS: str = "([^"\n]+)"$', source, re.M)
assert len(labels) == 1, labels
four, three, two = labels[0].split('|')
assert four.startswith('ext4') and three.startswith('ext3') and two.startswith('ext2')
menu = ('Root file system (Enter takes ext3):\n'
        f'  1. {four}\n'
        f'> 2. {three}\n'
        f'  3. {two}\n'
        'Number, Enter selects, q cancels: pax-install> ')
for key, profile in [('', 'ext3'), ('2', 'ext3'), ('3', 'ext2')]:
    p = ui(f'2\n{key}\nalice\nn\nyes\n', '--large')
    if menu not in p.stdout:
        print('FAIL I-guided-profile: missing file system question', flush=True)
        sys.exit(1)
    assert p.returncode == 0 and p.stdout.count(menu) == 1 and f'UI confirmed vdb alice false {profile}' in p.stdout, (key, p.stdout)
    assert p.stdout.index(menu) < p.stdout.index('New user name')
for key in ['q\n', '']:
    p = ui('2\n' + key, '--large')
    assert p.returncode == 1 and 'UI result cancelled' in p.stdout and 'New user name' not in p.stdout, p.stdout
p = ui('2\n4\n01\n1\nalice\nn\nyes\n', '--large')
assert p.stdout.count('Choose a listed file system number.') == 2, p.stdout
assert p.returncode == 0 and 'UI confirmed vdb alice false ext4' in p.stdout, p.stdout
assert f'The root file system is {four}.' in p.stdout, p.stdout
for choice in ('1','2','3'):
    transcript = ui(f'2\n{choice}\nalice\nn\nno\n','--large').stdout
    warning = 'A power cut during installation can leave this disk unusable. Start the installation again; it cannot resume.'
    assert warning in transcript and transcript.index(warning) < transcript.index('Type yes'), transcript
    assert ('directory Linux creates with extents' in transcript) == (choice == '1'), transcript
print('PASS I-guided-profile: each number, Enter, EOF, q and bad answers; all profiles warn about interrupted installs')
p = ui('2\n1\n\nalice\nn\nyes\n')
assert p.returncode == 0 and 'UI confirmed vdb alice false ext3' in p.stdout, p.stdout
assert 'ext4 needs a 512 MiB EFI partition and a root of at least 64 MiB.' in p.stdout, p.stdout
assert '1. ext4' not in p.stdout and 'Choose a listed file system number.' in p.stdout, p.stdout
p = ui('2\n\n2\n3\nalice\nn\nyes\n', '--small')
assert p.returncode == 0 and 'UI confirmed vdb alice false ext2' in p.stdout, p.stdout
assert 'ext3 needs a root of at least 64 MiB.' in p.stdout and 'only ext2 fits' in p.stdout, p.stdout
assert '1. ext4' not in p.stdout and '2. ext3' not in p.stdout and p.stdout.count('Choose a listed file system number.') == 2, p.stdout
print('PASS I-guided-small: only fitting options listed, omissions explained, no unjournalled default')

for prefix in ['', '2\n', '2\n\n', '2\n\nalice\n', '2\n\nalice\ny\n']:
    p=ui(prefix)
    assert p.returncode==1 and 'UI result cancelled' in p.stdout,(prefix,p.stdout,p.stderr)
print('PASS I-ui-eof: EOF at every prewrite prompt cancels')
for game,expected in [('y','true'),('n','false')]:
    p=ui(f'n\np\n2\n\nalice\n\n{game}\nyes\n')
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
p=ui('2\n\nalice\nn\nyes\n')
assert p.returncode==0 and 'UI confirmed vdb alice false ext3' in p.stdout,(p.stdout,p.stderr)
print('PASS I-ui-profile: the guided plan is ext3 by default; --ext2-preview plans ext2, its plan and notice as before')
p=ui('2\nalice\nn\nyes\n','--ext3')
assert p.returncode==0 and 'UI confirmed vdb alice false ext3' in p.stdout and 'Root file system (' not in p.stdout, p.stdout
for word in ['y', 'YES', 'Yes', 'q', '', token, 'ext2-preview', 'ext3', 'confirmation '+token]:
    p=ui(f'2\n\nalice\ny\n{word}\n')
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
