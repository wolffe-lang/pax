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

# Freeze the legacy adapter independently of the implementation's labels and
# plan renderer. Compare raw bytes, including a prompt's trailing space.
# Keep only stdin on the PTY so stdout has no terminal echo or translation.
# The seed, disks and PTY geometry are fixed.
FROZEN_PROFILES = {
    'ext2': (1, 'ext2-developer-preview (NO journal; not ext3)', 536870912, 69206016, 467644416,
             'ext2 (preview), no journal: a power cut may require fsck'),
    'ext3': (2, 'ext3 (journal 4096 blocks of 4096 bytes, 16 MiB, inode 8; data=ordered)',
             536870912, 69206016, 467644416, 'ext3 (default), journalled (data=ordered)'),
    'ext4': (3, 'ext4-preview (journal 4096 blocks of 4096 bytes, 16 MiB, inode 8; data=ordered)',
             1073741824, 538968064, 534753280, 'ext4 (preview), journalled (data=ordered)'),
}


def frozen_screen(profile, *, tty=False, result='confirmed', questions=True):
    version, fmt, capacity, root, length, label = FROZEN_PROFILES[profile]
    mib = 1048576
    end = root + length
    page = 'target page (80x24)' if tty else 'plain-text target page'
    screen = (f'PAX installer / {page}\n'
              '  1. /dev/vda bytes=536870912 sector=512 model= serial=PX71-VDA\n'
              '    no partitions\n    refused: the running root: /dev/vda\n'
              f'> 2. /dev/vdb bytes={capacity} sector=512 model=Samsung SSD 860 serial=PX71-VDB\n'
              '    no partitions; on the install allow-list\n'
              'Target number, n/p then Enter, Enter selects, q cancels: pax-install> ')
    if not questions:
        return (screen + 'UI result cancelled\n').encode()
    screen += 'New user name (uid/gid 1000; q cancels): pax-install> '
    if tty:
        screen += 'System hostname [pax]: pax-install> '
    screen += 'Install the lair, the wolf games? y/n (no default): pax-install> '
    if tty:
        screen += 'System hostname: den.example\n'
    capacity_note = ('beyond the ext4 block-number limit or too short for a final block group' if profile == 'ext4'
                     else f'capacity beyond the {profile} block-number limit')
    screen += (f'PAX install plan v{version}\nformat {fmt}\n'
               'target /dev/vdb\nidentity 254:16-seq2\n'
               f'capacity_bytes {capacity}\nlogical_sector_bytes 512\n'
               'partition 3 bios offset_bytes 1048576 length_bytes 1048576\n'
               f'partition 1 esp offset_bytes 2097152 length_bytes {root - 2*mib}\n'
               f'partition 2 root offset_bytes {root} length_bytes {length}\n'
               'prefix_reserved_bytes 1048576 (persistent log: offset 65536 length 65536)\n'
               'tail_reserved_bytes 20480 (GPT backup and block alignment)\n'
               f'unused_bytes 0 ({capacity_note})\n'
               'zero-bios [1048576,2097152) (partition 3 whole, before Limine)\n'
               f"zero-esp [2097152,3145728) [{root - mib},{root}) (partition 1's first and last MiB)\n"
               f"zero-root [{root},{root+mib}) [{end-mib},{end}) (partition 2's first and last MiB)\n"
               f'zero-gap [17408,65536) [131072,1048576) [{end},{capacity - 16896}) '
               '(the first MiB outside the table and the log; the tail before the backup)\n'
               'seed test\nuser alice uid 1000 gid 1000 no-password\ngames no\n'
               'A power cut during installation can leave this disk unusable. Start the installation again; it cannot resume.\n')
    if profile == 'ext4':
        screen += ('PAX can grow the directories it installs. A directory Linux creates with extents '
                   'may report no space when its blocks fill, even with free disk space.\n')
    size = '1.1' if profile == 'ext4' else '0.5'
    screen += (f'Erase Samsung SSD 860, serial PX71-VDB ({size} GB, /dev/vdb), and install PAX?\n'
               f'The root file system is {label}.\n'
               'Type yes to install; anything else cancels: pax-install> ')
    if result == 'confirmed':
        screen += f'UI confirmed vdb alice false {profile}\n'
    else:
        screen += 'UI result cancelled\n'
    return screen.encode()


def frozen_case(name, opts, keys, want, status, *, tty=False):
    if tty:
        master, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
            with subprocess.Popen([program, *opts], stdin=slave, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as child:
                os.write(master, keys)
                out, err = child.communicate(timeout=5)
                got = child.returncode, out, err
        finally:
            os.close(slave)
            os.close(master)
    else:
        p = subprocess.run([program, *opts], input=keys, capture_output=True, timeout=5)
        got = p.returncode, p.stdout, p.stderr
    if records := os.environ.get('PAX_UI_GOLDEN_RECORDS'):
        save = Path(records)
        save.mkdir(parents=True, exist_ok=True)
        (save / f'{name}.stdout').write_bytes(got[1])
        (save / f'{name}.stderr').write_bytes(got[2])
        (save / f'{name}.exit').write_text(f'{got[0]}\n', encoding='ascii')
    if got != (status, want, b''):
        common = next((i for i, (a, b) in enumerate(zip(got[1], want)) if a != b), min(len(got[1]), len(want)))
        print(f'FAIL I-ui-golden-{name}: exit {got[0]} expected {status}; first stdout difference at {common}; '
              f'{got[1][common:common+80]!r} expected {want[common:common+80]!r}; stderr {got[2]!r}', flush=True)
        sys.exit(1)
    print(f'PASS I-ui-golden-{name}: stdout {len(want)} bytes; stderr empty; exit {status}', flush=True)


answers = b'2\nalice\nn\nyes\n'
for name, flags, profile in [('default', (), 'ext3'), ('ext3', ('--ext3',), 'ext3'),
                             ('ext2', ('--ext2-preview',), 'ext2'), ('ext4', ('--ext4-preview',), 'ext4')]:
    frozen_case(name, flags, answers, frozen_screen(profile), 0)
frozen_case('cancel', (), b'2\nalice\nn\nYES\n', frozen_screen('ext3', result='cancelled'), 1)
frozen_case('eof', (), b'', frozen_screen('ext3', questions=False), 1)
frozen_case('tty', (), b'2\nalice\nden.example\nn\nyes\n', frozen_screen('ext3', tty=True), 0, tty=True)
if not status:
    sys.exit(1)
