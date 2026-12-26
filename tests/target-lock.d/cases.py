#!/usr/bin/env python3
"""The target lock's shared cases: one lock for every program that changes an installed system.

    cases.py PROGRAM WORK [--no-skip] [GROUP...]   run them; groups: marker sectors mount table state take packages
                                                   shared
    cases.py --export DIR                          write the data cases as shared/more-*.tsv

PROGRAM answers the questions tests/target-lock.d/probe.lu lists. The cases say what the answers must be; they
hold for any program that takes this lock, so another project can run them on its own. Every byte is made here,
from docs/BOOT.md and the disks PAX's own tests make, never by the program under test. shared/ holds the same kind of
cases as plain files, for a program that is not PAX's to read.

A row that cannot be made here (another owner without root) prints SKIP and its reason. A caller that needs every row
passes --no-skip. Exit 0 when no row failed.
"""
from pathlib import Path
import fcntl
import hashlib
import os
import re
import select
import shutil
import struct
import subprocess
import sys
import time
import zlib

UUID = '01234567-89ab-cdef-0123-456789abcdef'
OTHER = 'fedcba98-7654-3210-fedc-ba9876543210'
MARKER = f'pax-target-lock 1\npartuuid {UUID}\n'.encode()
SECOND = MARKER.replace(b'0123', b'0124', 1)  # another partition's marker
EVIDENCE = b'pax-package-state 1\ninitialized\n'  # the package tool's record of an initialized root
MAX_SECTORS = 18014398509481983

# --- the marker: name, bytes, answer -------------------------------------------------------------------------

MARKERS = [
    ('exact', MARKER, f'v1 {UUID}'),
    ('63-bytes', MARKER[:-1], 'bad'),
    ('65-bytes', MARKER + b'\n', 'bad'),
    ('suffix', MARKER + b'x', 'bad'),
    ('leading-space', b' ' + MARKER, 'bad'),
    ('crlf', MARKER.replace(b'\n', b'\r\n'), 'bad'),
    ('upper-case', MARKER.replace(UUID.encode(), UUID.upper().encode()), 'bad'),
    ('zero-uuid', MARKER.replace(UUID.encode(), b'00000000-0000-0000-0000-000000000000'), 'bad'),
    ('hyphen-moved', MARKER.replace(b'01234567-89ab', b'0123456-789ab'), 'bad'),
    ('not-hex', MARKER.replace(b'01234567', b'0123456g'), 'bad'),
    ('two-spaces', MARKER.replace(b'partuuid ', b'partuuid  '), 'bad'),
    ('nul-inside', MARKER[:30] + b'\0' + MARKER[31:], 'bad'),
    ('not-utf8', MARKER[:30] + b'\xff' + MARKER[31:], 'bad'),
    ('empty', b'', 'bad'),
    ('version-0', MARKER.replace(b'lock 1', b'lock 0'), 'bad'),
    ('version-01', MARKER.replace(b'lock 1', b'lock 01'), 'bad'),
    ('version-2', MARKER.replace(b'lock 1', b'lock 2'), 'other'),
    ('version-2-longer', b'pax-target-lock 2\nsomething new\nand more\n', 'other'),
    ('version-10', b'pax-target-lock 10\n', 'other'),
    ('version-no-line', b'pax-target-lock 2', 'bad'),
    ('version-word', b'pax-target-lock two\n', 'bad'),
    ('version-forty-digits', b'pax-target-lock ' + b'9' * 40 + b'\n', 'other'),
]

# --- a sysfs count of sectors ----------------------------------------------------------------------------------

SECTORS = [
    ('number', b'262144\n', '262144'),
    ('zero', b'0\n', '0'),
    ('largest', b'%d\n' % MAX_SECTORS, str(MAX_SECTORS)),
    ('one-too-large', b'%d\n' % (MAX_SECTORS + 1), 'bad'),
    ('thirty-digits', b'1' * 30 + b'\n', 'bad'),
    ('no-newline', b'262144', 'bad'),
    ('two-newlines', b'262144\n\n', 'bad'),
    ('empty', b'', 'bad'),
    ('only-newline', b'\n', 'bad'),
    ('plus', b'+1\n', 'bad'),
    ('minus', b'-1\n', 'bad'),
    ('space', b'1 \n', 'bad'),
    ('leading-zero', b'01\n', 'bad'),
    ('hexadecimal', b'0x10\n', 'bad'),
]

# --- the mount table: name, text, device, answer ---------------------------------------------------------------


def line(point, dev='254:2', root='/', fs='ext3', opts='rw,relatime', more=''):
    return b'27 21 %s %s %s %s %s- %s /dev/vda2 rw\n' % (
        dev.encode(), root.encode(), point, opts.encode(), more.encode(), fs.encode())


FIXED = (b'24 21 0:5 / /dev rw,nosuid,noexec,relatime - devtmpfs devtmpfs rw,mode=755\n'
         b'22 21 0:6 / /proc rw,nosuid,nodev,noexec,relatime - proc proc rw\n'
         b'23 21 0:7 / /sys rw,nosuid,nodev,noexec,relatime - sysfs sysfs rw\n')
MEMORY = b'21 1 0:1 / / rw - rootfs rootfs rw,size=16k,nr_inodes=99\n'


def point(path, fs='ext3'):
    return f'point {path.hex()} {fs}'


def padded(total):
    """A whole table of exactly `total` bytes that has the device's line."""
    head = MEMORY + line(b'/mnt/target') + FIXED
    return head + line(b'/' + b'x' * (total - len(head) - len(line(b'/', dev='254:9'))), dev='254:9')


MOUNTS = [
    ('running-root', line(b'/').replace(b'/dev/vda2', b'/dev/root') + FIXED, '254:2', point(b'/')),
    ('mounted-target', MEMORY + FIXED + line(b'/mnt/target'), '254:2', point(b'/mnt/target')),
    ('ext2', MEMORY + line(b'/mnt/target', fs='ext2'), '254:2', point(b'/mnt/target', 'ext2')),
    ('ext4', MEMORY + line(b'/mnt/target', fs='ext4'), '254:2', point(b'/mnt/target', 'ext4')),
    ('optional-fields', MEMORY + line(b'/mnt/target', more='shared:1 master:2 '), '254:2', point(b'/mnt/target')),
    ('escapes', MEMORY + line(b'/a\\040b\\011c\\012d\\134e'), '254:2', point(b'/a b\tc\nd\\e')),
    ('longer-minor-beside', MEMORY + line(b'/other', dev='254:21') + line(b'/mnt/target'), '254:2',
     point(b'/mnt/target')),
    ('shorter-table', padded(4095), '254:2', point(b'/mnt/target')),
    ('longer-table', padded(4097), '254:2', point(b'/mnt/target')),
    ('exactly-one-page', padded(4096), '254:2', 'refused mount-table-cut'),
    ('cut-inside-a-line', padded(5000)[:4096], '254:2', 'refused mount-table-cut'),
    ('no-final-newline', (MEMORY + line(b'/mnt/target'))[:-1], '254:2', 'refused mount-table-cut'),
    ('empty', b'', '254:2', 'refused mount-table-cut'),
    ('no-line', MEMORY + FIXED, '254:2', 'refused mount-none'),
    ('two-lines', MEMORY + line(b'/a') + line(b'/b'), '254:2', 'refused mount-many'),
    ('part-of-a-volume', MEMORY + line(b'/mnt/target', root='/sub'), '254:2', 'refused mount-part'),
    ('tmpfs', MEMORY + line(b'/mnt/target', fs='tmpfs'), '254:2', 'refused mount-type'),
    ('other-line-short', MEMORY + b'9 8 7:1 /\n' + line(b'/mnt/target'), '254:2', 'refused mount-table-bad'),
    ('other-line-no-separator', MEMORY + line(b'/x', dev='254:9').replace(b' - ', b' + ') + line(b'/mnt/target'),
     '254:2', 'refused mount-table-bad'),
    ('empty-line', MEMORY + b'\n' + line(b'/mnt/target'), '254:2', 'refused mount-table-bad'),
    ('escape-unknown', MEMORY + line(b'/a\\041b'), '254:2', 'refused mount-point-bad'),
    ('escape-short', MEMORY + line(b'/a\\04'), '254:2', 'refused mount-point-bad'),
    ('backslash-last', MEMORY + line(b'/a\\'), '254:2', 'refused mount-point-bad'),
    ('relative', MEMORY + line(b'mnt/target'), '254:2', 'refused mount-point-bad'),
    ('empty-component', MEMORY + line(b'/mnt//target'), '254:2', 'refused mount-point-bad'),
    ('trailing-slash', MEMORY + line(b'/mnt/target/'), '254:2', 'refused mount-point-bad'),
    ('dot-dot', MEMORY + line(b'/mnt/../target'), '254:2', 'refused mount-point-bad'),
    ('dot', MEMORY + line(b'/mnt/./target'), '254:2', 'refused mount-point-bad'),
    ('not-utf8', MEMORY + line(b'/mnt/\xfftarget'), '254:2', 'refused mount-point-bad'),
]

# --- partition tables ------------------------------------------------------------------------------------------

SECTOR, DISK, ROOT, ROOT_SIZE = 512, 20480, 8192, 8192
ESP_TYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
LINUX_TYPE = '0fc63daf-8483-4772-8e79-3d69d8477de4'
BIOS_TYPE = '21686148-6449-6e6f-744e-656564454649'


def guid(text):
    p = text.split('-')
    return struct.pack('<IHH', int(p[0], 16), int(p[1], 16), int(p[2], 16)) + bytes.fromhex(p[3] + p[4])


def entry(kind, uuid, first, last, name):
    return struct.pack('<16s16sQQQ72s', guid(kind), guid(uuid), first, last, 0, name.encode('utf-16-le'))


def entries(root=UUID, first=ROOT, last=ROOT + ROOT_SIZE - 1, esp=(4096, ROOT - 1), slot=1):
    out = [bytes(128)] * 128
    out[0] = entry(ESP_TYPE, '11111111-1111-1111-1111-111111111111', *esp, 'esp')
    out[2] = entry(BIOS_TYPE, '33333333-3333-3333-3333-333333333333', 2048, 4095, 'bios')
    out[slot] = entry(LINUX_TYPE, root, first, last, 'root')
    return b''.join(out)


def header(array, primary, disk=DISK):
    here, there, at = (1, disk - 1, 2) if primary else (disk - 1, 1, disk - 33)

    def pack(crc):
        return struct.pack('<8sIIIIQQQQ16sQIII', b'EFI PART', 65536, 92, crc, 0, here, there, 34, disk - 34,
                           guid('99999999-9999-9999-9999-999999999999'), at, 128, 128, zlib.crc32(array))
    return pack(zlib.crc32(pack(0))).ljust(SECTOR, b'\0')


def table(array=None, backup=None, disk=DISK):
    array = array or entries()
    backup = backup or array
    out = bytearray(disk * SECTOR)
    out[446:462] = struct.pack('<B3sB3sII', 0, b'\0\2\0', 0xee, b'\xff\xff\xff', 1, disk - 1)
    out[510:512] = b'\x55\xaa'
    out[SECTOR:2 * SECTOR] = header(array, True, disk)
    out[2 * SECTOR:34 * SECTOR] = array
    out[-33 * SECTOR:-SECTOR] = backup
    out[-SECTOR:] = header(backup, False, disk)
    return out


def flipped(at, bit=1):
    out = table()
    out[at] ^= bit
    return out


def twice(one, two):
    out = flipped(one)
    out[two] ^= 1
    return out


def four_kib():
    """The same table as a disk with 4096-byte sectors has it: nothing at byte 512."""
    out = table()
    out[8 * SECTOR:9 * SECTOR] = out[SECTOR:2 * SECTOR]
    out[SECTOR:2 * SECTOR] = bytes(SECTOR)
    return out


GOOD = (DISK, ROOT, ROOT_SIZE)
# name, image, (disk sectors, partition start, partition size), answer, a word its error output must hold
TABLES = [
    ('exact', table(), GOOD, f'uuid {UUID}', ''),
    ('other-disk', table(entries(root=OTHER)), GOOD, f'uuid {OTHER}', ''),
    ('primary-header', flipped(SECTOR + 40), GOOD, 'refused table-primary', 'primary'),
    ('primary-entries', flipped(2 * SECTOR + 128 + 16), GOOD, 'refused table-primary', 'primary'),
    ('backup-header', flipped((DISK - 1) * SECTOR + 40), GOOD, 'refused table-backup', 'backup'),
    ('backup-entries', flipped((DISK - 33) * SECTOR + 128 + 16), GOOD, 'refused table-backup', 'backup'),
    ('copies-differ', table(entries(), entries(root=OTHER)), GOOD, 'refused table-differ', ''),
    ('no-protective-entry', flipped(450, 0xee), GOOD, 'refused table-mbr', ''),
    ('four-kib-sectors', four_kib(), GOOD, 'refused table-primary', 'primary'),
    # An enlarged disk keeps its table: the second copy is where the first one says, no longer at the end.
    ('enlarged', table() + bytes(4096 * SECTOR), (DISK + 4096, ROOT, ROOT_SIZE), f'uuid {UUID}', ''),
    ('enlarged-primary-bad', flipped(SECTOR + 40) + bytes(4096 * SECTOR), (DISK + 4096, ROOT, ROOT_SIZE),
     'refused table-primary', 'primary'),
    ('enlarged-backup-bad', flipped((DISK - 1) * SECTOR + 40) + bytes(4096 * SECTOR), (DISK + 4096, ROOT, ROOT_SIZE),
     'refused table-backup', 'backup'),
    ('shrunk', table(), (DISK - 8, ROOT, ROOT_SIZE), 'refused table-primary', 'primary'),
    ('disk-too-small', table(), (67, 10, 10), 'refused disk-size', ''),
    ('root-start-differs', table(), (DISK, ROOT + 8, ROOT_SIZE), 'refused table-root', ''),
    ('root-size-differs', table(), (DISK, ROOT, ROOT_SIZE - 8), 'refused table-root', ''),
    ('root-past-the-end', table(), (DISK, ROOT, DISK), 'refused disk-size', ''),
    ('sum-too-large', table(), (DISK, MAX_SECTORS, MAX_SECTORS), 'refused disk-size', ''),
    ('negative', table(), (DISK, -1, ROOT_SIZE), 'refused disk-size', ''),
    ('root-in-slot-4', table(entries(slot=3)), GOOD, 'refused table-root', ''),
    ('esp-moved', table(entries(esp=(5120, ROOT - 1))), GOOD, 'refused table-esp', ''),
    ('esp-stops-short', table(entries(esp=(4096, ROOT - 9))), GOOD, 'refused table-esp', ''),
    ('both-entries', twice(2 * SECTOR + 128 + 16, (DISK - 33) * SECTOR + 128 + 16), GOOD, 'refused table-both', ''),
    # With the first header damaged nothing says where the second copy is, so the first alone is named.
    ('both-headers', twice(SECTOR + 40, (DISK - 1) * SECTOR + 40), GOOD, 'refused table-primary', 'primary'),
]

# --- a root's state --------------------------------------------------------------------------------------------


def put(path, data, mode):
    path.unlink(missing_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


def parents(r):
    (r / 'var/lib').mkdir(parents=True, exist_ok=True)
    (r / 'etc/pax-install').mkdir(parents=True, exist_ok=True)
    for d in ('', 'var', 'var/lib', 'etc', 'etc/pax-install'):
        (r / d).chmod(0o755)


def sound(r, witness=True, name='pax-update'):
    parents(r)
    d = r / 'var/lib' / name
    d.mkdir(0o700)
    d.chmod(0o700)
    put(d / 'lock', b'', 0o600)
    put(d / 'target', MARKER, 0o600)
    if witness:
        put(r / 'etc/pax-install/target-lock', MARKER, 0o644)


def after(change, witness=True):
    def make(r):
        sound(r, witness)
        change(r / 'var/lib/pax-update', r / 'etc/pax-install', r)
    return make


def bare(change=lambda r: None):
    def make(r):
        parents(r)
        change(r)
    return make


def instead(path, make):
    path.unlink()
    make(path)


def hard_link(path):
    os.link(path, path.parent / 'second')


def link_to(path, name):
    path.rename(path.parent / name)
    path.symlink_to(name)


BAD = 'malformed'
# name, how to make it, the state, and for a malformed one the words that name its fault
STATES = [
    ('nothing', lambda r: None, 'absent'),
    ('no-trace', bare(), 'absent'),
    ('no-trace-group-writable-var', bare(lambda r: (r / 'var').chmod(0o775)), 'absent'),
    ('complete', sound, 'complete'),
    ('lock-only', lambda r: sound(r, False), 'lock-only'),
    ('witness-temporary', after(lambda d, e, r: put(e / 'target-lock.new', MARKER[:9], 0o644), False), 'lock-only'),
    ('unknown-name-inside', after(lambda d, e, r: put(d / 'something', b'x', 0o600)), 'complete'),
    ('staging-alone', bare(lambda r: (r / 'var/lib/pax-update.new').mkdir(0o700)), 'incomplete'),
    ('witness-temporary-alone', bare(lambda r: put(r / 'etc/pax-install/target-lock.new', b'', 0o644)), 'incomplete'),
    ('empty-directory', bare(lambda r: (r / 'var/lib/pax-update').mkdir(0o700)), BAD, 'target: '),
    ('witness-alone', bare(lambda r: put(r / 'etc/pax-install/target-lock', MARKER, 0o644)), BAD, 'target-lock says'),
    ('evidence-without-lock', bare(lambda r: put(r / 'etc/pax-install/package-state', EVIDENCE, 0o644)), BAD,
     'package-state says'),
    ('evidence-and-staging', bare(lambda r: [put(r / 'etc/pax-install/package-state', EVIDENCE, 0o644),
                                             (r / 'var/lib/pax-update.new').mkdir(0o700)]), BAD, 'package-state says'),
    ('evidence-temporary-alone', bare(lambda r: put(r / 'etc/pax-install/package-state.new', b'', 0o644)), BAD,
     'package-state says'),
    ('evidence-with-lock', after(lambda d, e, r: put(e / 'package-state', EVIDENCE, 0o644)), 'complete'),
    ('staging-beside-lock', after(lambda d, e, r: (r / 'var/lib/pax-update.new').mkdir(0o700)), BAD, 'together'),
    ('witness-and-temporary', after(lambda d, e, r: put(e / 'target-lock.new', b'', 0o644)), BAD, 'together'),
    ('witness-differs', after(lambda d, e, r: put(e / 'target-lock', SECOND, 0o644)), BAD,
     'target-lock and the marker differ'),
    ('witness-mode', after(lambda d, e, r: (e / 'target-lock').chmod(0o600)), BAD, 'target-lock '),
    ('no-lock-file', after(lambda d, e, r: (d / 'lock').unlink()), BAD, 'lock: '),
    ('no-marker', after(lambda d, e, r: (d / 'target').unlink()), BAD, 'target: '),
    ('lock-not-empty', after(lambda d, e, r: put(d / 'lock', b'1', 0o600)), BAD, ': lock '),
    ('lock-mode', after(lambda d, e, r: (d / 'lock').chmod(0o644)), BAD, ': lock '),
    ('directory-mode', after(lambda d, e, r: d.chmod(0o755)), BAD, ': pax-update '),
    ('lock-second-name', after(lambda d, e, r: hard_link(d / 'lock')), BAD, ': lock '),
    ('marker-second-name', after(lambda d, e, r: hard_link(d / 'target')), BAD, ': target '),
    ('lock-fifo', after(lambda d, e, r: instead(d / 'lock', lambda p: os.mkfifo(p, 0o600))), BAD, ': lock '),
    ('marker-fifo', after(lambda d, e, r: instead(d / 'target', lambda p: os.mkfifo(p, 0o600))), BAD, ': target '),
    ('witness-fifo', after(lambda d, e, r: instead(e / 'target-lock', lambda p: os.mkfifo(p, 0o644))), BAD,
     ': target-lock '),
    ('lock-directory', after(lambda d, e, r: instead(d / 'lock', lambda p: p.mkdir(0o600))), BAD, ': lock '),
    ('lock-link', after(lambda d, e, r: link_to(d / 'lock', 'real')), BAD, 'lock: '),
    ('marker-link', after(lambda d, e, r: link_to(d / 'target', 'real')), BAD, 'target: '),
    ('directory-link', after(lambda d, e, r: link_to(d, 'real')), BAD, 'pax-update: '),
    ('marker-63-bytes', after(lambda d, e, r: put(d / 'target', MARKER[:-1], 0o600)), BAD, 'marker'),
    ('version-2', after(lambda d, e, r: put(d / 'target', MARKER.replace(b'lock 1', b'lock 2'), 0o600)), 'version'),
    ('group-writable-var', after(lambda d, e, r: (r / 'var').chmod(0o775)), BAD, ': var '),
    ('group-writable-pax-install', after(lambda d, e, r: e.chmod(0o775)), BAD, ': pax-install '),
    ('var-link', after(lambda d, e, r: link_to(r / 'var', 'elsewhere')), 'unreadable'),
    ('var-file', lambda r: put(r / 'var', b'', 0o644), 'unreadable'),
    ('etc-link', bare(lambda r: link_to(r / 'etc', 'elsewhere')), 'unreadable'),
]
ROOT_STATES = [  # need root to make
    ('lock-owner', after(lambda d, e, r: os.chown(d / 'lock', 1, 0)), BAD, ': lock '),
    ('lock-group', after(lambda d, e, r: os.chown(d / 'lock', 0, 1)), BAD, ': lock '),
    ('marker-owner', after(lambda d, e, r: os.chown(d / 'target', 1, 0)), BAD, ': target '),
    ('directory-owner', after(lambda d, e, r: os.chown(d, 1, 0)), BAD, ': pax-update '),
    ('witness-owner', after(lambda d, e, r: os.chown(e / 'target-lock', 1, 0)), BAD, ': target-lock '),
    ('var-owner', after(lambda d, e, r: os.chown(r / 'var', 1, 0)), BAD, ': var '),
]

# --- running ---------------------------------------------------------------------------------------------------


class Rows:
    def __init__(self, program, work):
        self.program, self.work = Path(program).resolve(), Path(work).resolve()
        self.passed = self.failed = self.skipped = 0
        self.work.mkdir(parents=True, exist_ok=True)

    def row(self, name, ok, why=''):
        if ok:
            self.passed += 1
            print(f'PASS {name}', flush=True)
        else:
            self.failed += 1
            print(f'FAIL {name}: {why}', flush=True)

    def skip(self, name, why):
        self.skipped += 1
        print(f'SKIP {name}: {why}', flush=True)

    def ask(self, *args, seconds=10):
        """The program's answer and its error output. A program that waits for ever is an answer too."""
        try:
            r = subprocess.run([self.program, *map(str, args)], capture_output=True, stdin=subprocess.DEVNULL,
                               timeout=seconds)
        except subprocess.TimeoutExpired:
            return f'no answer in {seconds} s', ''
        if r.returncode:
            return f'exit {r.returncode}', r.stderr.decode(errors='replace')
        return r.stdout.decode(errors='replace').strip(), r.stderr.decode(errors='replace')

    def same(self, name, want, *args, word=''):
        got, err = self.ask(*args)
        self.row(name, got == want and word in err,
                 f'wanted {want!r}{" naming " + word if word else ""}, got {got!r} {err.strip()[-200:]!r}')

    def start(self, *args):
        return subprocess.Popen([self.program, *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, bufsize=0)

    def tree(self, name, make):
        r = self.work / 'trees' / name
        if r.exists():
            shutil.rmtree(r)
        r.mkdir(parents=True)
        r.chmod(0o755)
        make(r)
        return r


def data(rows, group, cases):
    d = rows.work / group
    d.mkdir(exist_ok=True)
    for i, c in enumerate(cases):
        f = d / f'{i:02}'
        f.write_bytes(c[1])
        if group == 'mount':
            rows.same(f'TL-{group} {c[0]}', c[3], group, f, c[2])
        elif group == 'table':
            rows.same(f'TL-{group} {c[0]}', c[3], group, f, *c[2], word=c[4])
        else:
            rows.same(f'TL-{group} {c[0]}', c[2], group, f)


def text(rows):
    r = subprocess.run([rows.program, 'text', UUID], capture_output=True, timeout=10)
    rows.row('TL-marker written', r.stdout == MARKER, repr(r.stdout))


def states(rows, no_skip):
    root = os.geteuid() == 0
    for name, make, want, *word in STATES + (ROOT_STATES if root else []):
        rows.same(f'TL-state {name}', want, 'state', rows.tree(name, make), word=''.join(word))
    for name, *_ in [] if root else ROOT_STATES:
        rows.skipped += 1
        print(f'{"FAIL" if no_skip else "SKIP"} TL-state {name}: needs root to make')


def told(p, send=None, seconds=10):
    """One line from a waiting program, after sending it one."""
    if send is not None:
        try:
            p.stdin.write(send)
        except BrokenPipeError:
            return 'ended'
    if not select.select([p.stdout], [], [], seconds)[0]:
        return f'no answer in {seconds} s'
    return p.stdout.readline().decode(errors='replace').strip()


def end(p):
    p.stdin.close()
    p.wait(10)
    p.stdout.close()


def held(path, how):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    fcntl.flock(fd, how | fcntl.LOCK_NB)
    return fd


def free(path):
    try:
        os.close(held(path, fcntl.LOCK_EX))
        return True
    except BlockingIOError:
        return False


LOCK = 'var/lib/pax-update/lock'
TREES = {'complete': sound, 'lock-only': lambda r: sound(r, False), 'absent': bare(),
         'incomplete': bare(lambda r: (r / 'var/lib/pax-update.new').mkdir(0o700)),
         'malformed': bare(lambda r: (r / 'var/lib/pax-update').mkdir(0o700)),
         'version': after(lambda d, e, r: put(d / 'target', MARKER.replace(b'lock 1', b'lock 2'), 0o600))}
HELD, CLAIMED = 'holds the update lock', 'has locked the root directory'
REFUSED = {s: f'refused 1 target-lock-{s}' for s in ('incomplete', 'malformed', 'version')}


def takes(rows):
    # What another program's hold does to each way of asking.
    for theirs, how in (('exclusive', fcntl.LOCK_EX), ('shared', fcntl.LOCK_SH)):
        for ours in ('exclusive', 'shared'):
            r = rows.tree('take', sound)
            fd = held(r / LOCK, how)
            want = 'held complete' if theirs == ours == 'shared' else 'refused 7 locked'
            rows.same(f'TL-take {ours}-beside-{theirs}', want, 'take', r, ours, 'running',
                      word=HELD if want.startswith('refused') else '')
            os.close(fd)
    # Ours is seen by an independent program, for as long as we hold it and no longer.
    for ours in ('exclusive', 'shared'):
        r = rows.tree('take', sound)
        p = rows.start('take', r, ours, 'running')
        got = told(p)
        busy = not free(r / LOCK)
        end(p)
        rows.row(f'TL-take {ours}-is-held', got == 'held complete' and busy and free(r / LOCK), f'{got!r} busy={busy}')
    r = rows.tree('take', sound)
    p = rows.start('take', r, 'exclusive', 'running')
    got = told(p)
    p.kill()
    end(p)
    rows.row('TL-take killed-lets-go', got == 'held complete' and free(r / LOCK), got)
    # Every state, asked for with nobody else there.
    for state, make in TREES.items():
        rows.same(f'TL-take alone-{state}', REFUSED.get(state, f'held {state}'), 'take', rows.tree('take', make),
                  'exclusive', 'running')
    rows.same('TL-codes lock-call-fails', 'refused 1 target-lock-io', 'deadlock', rows.tree('take', sound))
    # A directory that is no volume's root is never admitted, marked or not, and its lock is let go.
    for state, make in TREES.items():
        r = rows.tree('admit', make)
        got = rows.ask('admit', r, 'exclusive', 'mounted')[0]
        want = REFUSED.get(state, 'refused 1 target-disk-unproven')
        ok = free(r) and (state not in ('complete', 'lock-only') or free(r / LOCK))
        rows.row(f'TL-admit directory-{state}', got == want and ok, f'{got!r} free={ok}')
    r = rows.tree('admit', sound)
    fd = held(r / LOCK, fcntl.LOCK_EX)
    rows.same('TL-admit directory-held', 'refused 7 locked', 'admit', r, 'exclusive', 'mounted', word=HELD)
    os.close(fd)
    # The root directory's own lock, the offline session's claim.
    for state, make in TREES.items():
        r = rows.tree('claim', make)
        fd = held(r, fcntl.LOCK_EX)
        alone = REFUSED.get(state, f'held {state}')
        rows.same(f'TL-claim held-{state}', 'refused 7 locked', 'take', r, 'exclusive', 'mounted', word=CLAIMED)
        rows.same(f'TL-claim running-{state}', alone, 'take', r, 'exclusive', 'running')
        os.close(fd)
    for state in ('complete', 'absent'):  # two readers do not stop each other; a reader stops a writer
        r = rows.tree('claim', TREES[state])
        p = rows.start('take', r, 'shared', 'mounted')
        got = [told(p), rows.ask('take', r, 'shared', 'mounted')[0], rows.ask('take', r, 'exclusive', 'mounted')[0]]
        end(p)
        rows.row(f'TL-claim readers-{state}', got == [f'held {state}'] * 2 + ['refused 7 locked'], f'{got}')
    r = rows.tree('claim', bare())
    p = rows.start('take', r, 'exclusive', 'mounted')
    got = told(p)
    busy = not free(r)
    end(p)
    rows.row('TL-claim is-held', got == 'held absent' and busy and free(r), f'{got!r} busy={busy}')
    r = rows.tree('claim', sound)
    p = rows.start('take', r, 'exclusive', 'mounted')
    got = told(p)
    busy = [not free(r), not free(r / LOCK)]
    end(p)
    rows.row('TL-claim both-held', got == 'held complete' and all(busy) and free(r) and free(r / LOCK),
             f'{got!r} {busy}')
    fd = held(r / LOCK, fcntl.LOCK_EX)
    # The root directory is free here, so only the update lock itself can be what stops us.
    got, err = rows.ask('take', r, 'exclusive', 'mounted')
    rows.row('TL-claim lock-still-counts', got == 'refused 7 locked' and HELD in err, f'{got!r} {err!r}')
    rows.row('TL-claim given-back-on-refusal', free(r), 'the root directory is still locked')
    os.close(fd)
    # From the directory's lock to the new file's: no moment at which a third program gets in.
    r = rows.tree('handover', lambda r: sound(r, False, 'pax-update.new'))

    def ask():
        return rows.ask('take', r, 'exclusive', 'mounted')[0]
    mine = held(r, fcntl.LOCK_EX)
    seen = [ask()]
    (r / 'var/lib/pax-update.new').rename(r / 'var/lib/pax-update')
    seen += [ask() for _ in range(5)]
    lock = held(r / LOCK, fcntl.LOCK_EX)
    seen += [ask()]
    put(r / 'etc/pax-install/target-lock', MARKER, 0o644)
    os.close(mine)
    seen += [ask()]
    os.close(lock)
    last = ask()
    rows.row('TL-claim handover', set(seen) == {'refused 7 locked'} and last == 'held complete', f'{seen} then {last}')


def fresh(path, data, mode):
    """Another file under the same name: another inode with the same bytes and mode."""
    new = path.parent / 'swapped-in'
    put(new, data, mode)
    new.rename(path)


def fresh_dir(d):
    d.rename(d.parent / 'old')
    shutil.copytree(d.parent / 'old', d)


def fresh_root(r):
    r.rename(r.parent / 'moved')
    r.mkdir()
    sound(r)


SWAPS = [
    ('lock-replaced', lambda r: fresh(r / LOCK, b'', 0o600)),
    ('marker-replaced', lambda r: fresh(r / 'var/lib/pax-update/target', MARKER, 0o600)),
    ('witness-replaced', lambda r: fresh(r / 'etc/pax-install/target-lock', MARKER, 0o644)),
    ('witness-removed', lambda r: (r / 'etc/pax-install/target-lock').unlink()),
    ('marker-rewritten', lambda r: (r / 'var/lib/pax-update/target').write_bytes(SECOND)),
    ('both-rewritten', lambda r: [(r / p).write_bytes(SECOND)
                                  for p in ('var/lib/pax-update/target', 'etc/pax-install/target-lock')]),
    ('lock-mode', lambda r: (r / LOCK).chmod(0o644)),
    ('lock-second-name', lambda r: hard_link(r / LOCK)),
    ('directory-replaced', lambda r: fresh_dir(r / 'var/lib/pax-update')),
    ('root-replaced', fresh_root),
    ('nothing', lambda r: None),
]


def holders(rows):
    """Each of the two locks held alone, by holder.c: the refusal must name that one."""
    program = rows.work / 'holder'
    subprocess.run(['cc', '-std=c11', '-D_GNU_SOURCE', '-D_DARWIN_C_SOURCE', '-Wall', '-Wextra', '-Werror',
                    str(Path(__file__).resolve().with_name('holder.c')), '-o', str(program)], check=True, timeout=60)
    for what, state, other, place, want, word in (
            ('lock', 'complete', 'free', 'mounted', 'refused 7 locked', HELD),
            ('lock', 'complete', 'free', 'running', 'refused 7 locked', HELD),
            ('claim', 'complete', 'free', 'mounted', 'refused 7 locked', CLAIMED),
            ('claim', 'complete', 'free', 'running', 'held complete', ''),
            ('claim', 'absent', 'none', 'mounted', 'refused 7 locked', CLAIMED)):
        r = rows.tree('holder', TREES[state])
        before = sorted((str(p), p.lstat().st_ino, p.lstat().st_mtime_ns) for p in r.rglob('*'))
        p = subprocess.Popen([program, r, what, 'exclusive'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             bufsize=0)
        got = [told(p), told(p, b'\n')]
        answer, err = rows.ask('take', r, 'exclusive', place)
        end(p)
        after_ = sorted((str(p), p.lstat().st_ino, p.lstat().st_mtime_ns) for p in r.rglob('*'))
        rows.row(f'TL-holder {what}-{state}-{place}',
                 got == ['held', other] and answer == want and word in err and before == after_ and p.returncode == 0,
                 f'{got} {answer!r} {err!r}')


HANDOFF = 'refused 1 target-lock-handoff'


def given(rows, root, fd, wait=''):
    """The program with `fd` as its descriptor 8 (none when -1)."""
    env = {**os.environ, 'TARGET_LOCK_WAIT': wait}

    def eight():
        if fd >= 0:
            os.dup2(fd, 8, inheritable=True)
            os.set_inheritable(8, True)  # it may have been 8 already
    return subprocess.Popen([rows.program, 'adopt', str(root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, bufsize=0, env=env, preexec_fn=eight, close_fds=False)


def handoffs(rows):
    """A lock given to a child: only one that is this target's and already held exclusively is taken over."""
    def handle(path, how=None):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        if how is not None:
            fcntl.flock(fd, how | fcntl.LOCK_NB)
        return fd

    def one(name, want, state='complete', make=lambda r: handle(r / LOCK, fcntl.LOCK_EX), beside=()):
        r = rows.tree('handoff', TREES[state])
        others = [handle(r / p if p else r, fcntl.LOCK_EX) for p in beside]
        fd = make(r)
        p = given(rows, r, fd)
        got = told(p)
        for x in [fd, *others]:
            if x >= 0:
                os.close(x)
        # The parent is gone now, as it were: what is held is held by the child alone.
        path = r / LOCK if (r / LOCK).exists() else r
        alone = not free(path) if want.startswith('held') else free(path)
        end(p)
        rows.row(f'TL-handoff {name}', got == want and alone and free(path),
                 f'wanted {want}, got {got}, alone {alone}')

    one('good', 'held complete')
    one('good-lock-only', 'held lock-only', 'lock-only')
    one('good-under-the-claim', 'held complete', beside=('',))
    one('good-unmarked', 'held absent', 'absent', lambda r: handle(r, fcntl.LOCK_EX))
    one('none', HANDOFF, make=lambda r: -1)
    one('unlocked', HANDOFF, make=lambda r: handle(r / LOCK))
    one('shared', HANDOFF, make=lambda r: handle(r / LOCK, fcntl.LOCK_SH))
    one('another-file', HANDOFF, make=lambda r: handle(r / 'etc/pax-install/target-lock', fcntl.LOCK_EX))
    one('another-target', HANDOFF, make=lambda r: handle(rows.tree('handoff-other', sound) / LOCK, fcntl.LOCK_EX))
    one('the-directory-of-a-marked-root', HANDOFF, make=lambda r: handle(r, fcntl.LOCK_EX))
    one('unmarked-unlocked', HANDOFF, 'absent', lambda r: handle(r))
    one('unmarked-directory-inside', HANDOFF, 'absent', lambda r: handle(r / 'var', fcntl.LOCK_EX))
    one('malformed', HANDOFF, 'malformed', lambda r: handle(r, fcntl.LOCK_EX))
    # Not the holder's description: somebody else holds the lock.
    r = rows.tree('handoff', sound)
    other, fd = handle(r / LOCK, fcntl.LOCK_EX), handle(r / LOCK)
    p = given(rows, r, fd)
    got = told(p)
    end(p)
    rows.row('TL-handoff somebody-else-holds', got == HANDOFF, got)
    os.close(other)
    # The same, and that holder changes the target and ends between the two checks: what was seen before is not used.
    for changed in (True, False):
        r = rows.tree('handoff', sound)
        other, fd = handle(r / LOCK, fcntl.LOCK_EX), handle(r / LOCK)
        p = given(rows, r, fd, wait='handoff-probed')
        got = [told(p)]
        if changed:
            (r / 'etc/pax-install/target-lock').unlink()
        os.close(other)
        got.append(told(p, b'\n'))
        end(p)
        os.close(fd)
        want = HANDOFF if changed else 'held complete'
        rows.row(f'TL-handoff gap-{"changed" if changed else "unchanged"}', got == ['at handoff-probed', want], f'{got}')


STEPS = ('new-made', 'new-named', 'lock-made', 'lock-synced', 'target-made', 'target-half', 'target-written',
         'target-synced', 'new-synced', 'checked', 'renamed', 'rename-synced', 'taken', 'witness-made', 'witness-half',
         'witness-written', 'witness-synced', 'witness-renamed', 'witness-named')


def enrolled(r):
    """'' when the root's lock is exactly as a fresh one, and nothing is left beside it."""
    d, e = r / 'var/lib/pax-update', r / 'etc/pax-install'
    want = {d: 0o40700, d / 'lock': 0o100600, d / 'target': 0o100600, e / 'target-lock': 0o100644}
    bad = [str(p) for p, m in want.items() if not p.exists() or p.lstat().st_mode != m]
    if bad or (d / 'lock').read_bytes() or (d / 'target').read_bytes() != MARKER:
        return f'not as it must be: {bad}'
    if (e / 'target-lock').read_bytes() != MARKER or len(list(d.iterdir())) != 2:
        return 'the witness or another name'
    left = [p.name for p in (*d.parent.iterdir(), *e.iterdir()) if p.name.endswith('.new')]
    return f'left behind: {left}' if left else ''


def enrollments(rows):
    def enroll(r, settled='yes', **env):
        q = subprocess.run([rows.program, 'enroll', r, UUID, settled], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=10, env={**os.environ, **env})
        return q.returncode, q.stdout.strip(), q.stderr.strip()

    r = rows.tree('enroll', bare())
    old = os.umask(0o077)  # its own files' modes do not depend on it
    got = enroll(r, TARGET_LOCK_STEPS='1')
    os.umask(old)
    rows.row('TL-enroll absent', got[:2] == (0, 'held complete') and not enrolled(r), f'{got} {enrolled(r)}')
    names = tuple(x.split()[1] for x in got[2].splitlines() if x.startswith('step '))
    rows.row('TL-enroll steps', names == STEPS, f'{names}')
    before = sorted((str(p), p.lstat().st_ino) for p in r.rglob('*'))
    got = enroll(r)
    rows.row('TL-enroll complete-again', got[:2] == (0, 'held complete') and
             before == sorted((str(p), p.lstat().st_ino) for p in r.rglob('*')), f'{got}')
    r = rows.tree('enroll', lambda r: [bare()(r), (r / 'etc/pax-install').rmdir()])
    got = enroll(r)
    rows.row('TL-enroll no-pax-install', got[:2] == (0, 'held complete') and not enrolled(r), f'{got} {enrolled(r)}')
    for step in STEPS:
        r = rows.tree('enroll', bare())
        cut = enroll(r, TARGET_LOCK_STOP=step)
        state = rows.ask('state', r)[0]
        early = state == 'complete' and step not in ('witness-renamed', 'witness-named')
        again = enroll(r)
        rows.row(f'TL-enroll-cut {step}', cut[0] == 9 and state in ('absent', 'incomplete', 'lock-only', 'complete') and
                 not early and again[:2] == (0, 'held complete') and not enrolled(r),
                 f'{cut} left {state}, then {again} {enrolled(r)}')
    # Another program at every step: kept out by the directory's lock or by the new one, never let through.
    for step in STEPS:
        r = rows.tree('enroll', bare())
        p = subprocess.Popen([rows.program, 'enroll', r, UUID, 'yes'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, bufsize=0, env={**os.environ, 'TARGET_LOCK_WAIT': step})
        at = told(p)
        both = [rows.ask('take', r, 'exclusive', 'mounted')[0], enroll(r)[1]]
        last = told(p, b'\n')
        end(p)
        rows.row(f'TL-enroll-claim {step}', at == f'at {step}' and both == ['refused 7 locked'] * 2 and
                 last == 'held complete' and not enrolled(r), f'{at} {both} {last}')
    # Leftovers that are not exactly an interrupted enrollment's are not ours to remove.
    def staged(change):
        def make(r):
            bare()(r)
            d = r / 'var/lib/pax-update.new'
            d.mkdir(0o700)
            put(d / 'lock', b'', 0o600)
            put(d / 'target', MARKER[:20], 0o600)
            change(d, r)
        return make
    for name, change in (
            ('wrong-byte', lambda d, r: put(d / 'target', b'x' + MARKER[1:20], 0o600)),
            ('too-long', lambda d, r: put(d / 'target', MARKER + b'x', 0o600)),
            ('lock-not-empty', lambda d, r: put(d / 'lock', b'x', 0o600)),
            ('mode', lambda d, r: (d / 'lock').chmod(0o644)),
            ('directory-mode', lambda d, r: d.chmod(0o755)),
            ('second-name', lambda d, r: os.link(d / 'lock', r / 'var/second')),
            ('extra-name', lambda d, r: put(d / 'more', b'', 0o600)),
            ('link', lambda d, r: instead(d / 'lock', lambda p: p.symlink_to('target'))),
            ('file', lambda d, r: [shutil.rmtree(d), put(d, b'', 0o600)]),
            ('witness-wrong-byte', lambda d, r: put(r / 'etc/pax-install/target-lock.new', b'x', 0o644)),
            ('witness-mode', lambda d, r: put(r / 'etc/pax-install/target-lock.new', b'', 0o600))):
        r = rows.tree('enroll', staged(change))
        before = sorted((str(p), p.lstat().st_ino, p.lstat().st_mtime_ns) for p in r.rglob('*'))
        got = enroll(r)
        kept = before == sorted((str(p), p.lstat().st_ino, p.lstat().st_mtime_ns) for p in r.rglob('*'))
        rows.row(f'TL-enroll residue-{name}', got[1] == 'refused 1 target-lock-residue' and kept, f'{got} kept {kept}')
    r = rows.tree('enroll', staged(lambda d, r: None))
    got = enroll(r)
    rows.row('TL-enroll residue-ours', got[1] == 'held complete' and not enrolled(r), f'{got} {enrolled(r)}')
    # Work of the other programs that is not finished: nothing is made beside it.
    def with_file(name, data=b''):
        def change(r):
            (r / name).parent.mkdir(parents=True, exist_ok=True)
            put(r / name, data, 0o600)
        return change
    for name, change, want in (
            ('packages', lambda r: (r / 'var/lib/paxage').mkdir(), 'recovery-needed'),
            ('armed', with_file('var/lib/pax-upgrade/armed'), 'image-upgrade-armed'),
            ('upgrading', with_file('etc/pax-install/upgrading'), 'image-upgrade-armed'),
            ('switch', with_file('var/lib/pax-boot/state', b'pending ' + b'a' * 64 + b'\ntrial -\n'), 'boot-unsettled'),
            ('trial', with_file('var/lib/pax-boot/state', b'pending -\ntrial ' + b'a' * 64 + b'\n'), 'boot-unsettled'),
            ('attempts', with_file('var/lib/pax-boot/attempts'), 'boot-unsettled'),
            ('state-unread', lambda r: (r / 'var/lib/pax-boot/state').mkdir(parents=True), 'boot-unsettled')):
        r = rows.tree('enroll', bare(change))
        before = sorted((str(p), p.lstat().st_ino) for p in r.rglob('*'))
        got = enroll(r)
        rows.row(f'TL-enroll not-beside-{name}', got[1] == f'refused 1 {want}' and
                 before == sorted((str(p), p.lstat().st_ino) for p in r.rglob('*')), f'{got}')
    # Whether the boot files are settled is asked of the caller, who must have an answer: a staged entry in the menu
    # leaves nothing on the root to find.
    for name, answer in (('not-asked', ''), ('answered-no', 'the menu has a staged entry')):
        r = rows.tree('enroll', bare())
        before = sorted((str(p), p.lstat().st_ino) for p in r.rglob('*'))
        got = enroll(r, answer)
        rows.row(f'TL-enroll settled-{name}', got[1] == 'refused 1 boot-unsettled' and answer in got[2] and
                 before == sorted((str(p), p.lstat().st_ino) for p in r.rglob('*')), f'{got}')
    r = rows.tree('enroll', bare(with_file('var/lib/pax-boot/state', b'pending -\ntrial -\n')))
    got = enroll(r)
    rows.row('TL-enroll beside-a-settled-state', got[1] == 'held complete' and not enrolled(r), f'{got} {enrolled(r)}')
    # The locks that today's programs take for themselves: held by one of them, and held from here on.
    def unlocked(r):
        packaged(r, evidence=False)
        shutil.rmtree(r / 'var/lib/pax-update')
        (r / 'etc/pax-install/target-lock').unlink()
    for name in ('paxage', 'pax-boot'):
        r = rows.tree('enroll', unlocked if name == 'paxage' else bare())
        with_file(f'var/lib/{name}/lock')(r)
        old = os.open(r / f'var/lib/{name}/lock', os.O_RDONLY)
        fcntl.flock(old, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = sorted((str(p), p.lstat().st_ino) for p in r.rglob('*'))
        got = enroll(r)
        rows.row(f'TL-enroll private-{name}-held', got[1] == 'refused 7 locked' and
                 before == sorted((str(p), p.lstat().st_ino) for p in r.rglob('*')), f'{got}')
        fcntl.flock(old, fcntl.LOCK_UN)
        p = subprocess.Popen([rows.program, 'enroll', r, UUID, 'yes'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, bufsize=0, env={**os.environ, 'TARGET_LOCK_WAIT': 'witness-made'})
        at, free = told(p), True
        try:
            fcntl.flock(old, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            free = False
        os.close(old)
        last = told(p, b'\n')
        end(p)
        rows.row(f'TL-enroll private-{name}-taken', at == 'at witness-made' and not free and last == 'held complete',
                 f'{at} free {free} {last}')
        # The update lock comes before those, so one of them can be taken until then. That stops the enrollment at a
        # sound lock, and the next one ends it.
        r = rows.tree('enroll', unlocked if name == 'paxage' else bare())
        with_file(f'var/lib/{name}/lock')(r)
        p = subprocess.Popen([rows.program, 'enroll', r, UUID, 'yes'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, bufsize=0, env={**os.environ, 'TARGET_LOCK_WAIT': 'new-made'})
        at, old = told(p), os.open(r / f'var/lib/{name}/lock', os.O_RDONLY)
        try:
            fcntl.flock(old, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            at += ', and its lock is taken'
        last = told(p, b'\n')
        end(p)
        state = rows.ask('state', r)[0]
        os.close(old)
        again = enroll(r)
        rows.row(f'TL-enroll private-{name}-meanwhile', (at, last, state, again[1]) ==
                 ('at new-made', 'refused 7 locked', 'lock-only', 'held complete'), f'{at} {last} {state} {again}')
    # Only what the package tool has begun and not ended, whatever else is wrong with its records.
    for name, make, want in (
            ('idle', packaged, 'none'), ('never', bare(), 'none'),
            ('damaged-evidence', lambda r: [packaged(r), put(r / 'etc/pax-install/package-state', b'', 0o644)], 'none'),
            ('bad-current', lambda r: put(packaged(r) / 'current', b'x', 0o644), 'none'),
            ('begun', lambda r: put(packaged(r) / 'transactions/t9', b'', 0o600), 'some'),
            ('begun-damaged-evidence', lambda r: [put(packaged(r) / 'transactions/t9', b'', 0o600),
                                                  put(r / 'etc/pax-install/package-state', b'', 0o644)], 'some'),
            ('no-list', lambda r: (packaged(r) / 'transactions').rmdir(), 'some'),
            ('state-is-a-file', bare(with_file('var/lib/paxage')), 'some')):
        got = rows.ask('begun', rows.tree('begun', make))[0]
        rows.row(f'TL-pkg-begun {name}', got == want, f'wanted {want}, got {got}')
    for state, want in (('malformed', 'refused 1 target-lock-malformed'), ('version', 'refused 1 target-lock-version')):
        got = enroll(rows.tree('enroll', TREES[state]))
        rows.row(f'TL-enroll {state}', got[1] == want, f'{got}')
    r = rows.tree('enroll', lambda r: after(lambda d, e, r: [put(d / 'target', SECOND, 0o600)], witness=False)(r))
    got = enroll(r)
    rows.row('TL-enroll another-disk', got[1] == 'refused 1 target-lock-foreign', f'{got}')


def swaps(rows):
    for when in ('before-the-lock', 'after-the-lock'):
        for name, change in SWAPS:
            shutil.rmtree(rows.work / 'trees/moved', ignore_errors=True)
            r = rows.tree('swap', sound)
            p = rows.start('phases', r, 'exclusive')
            got = [told(p)]
            if when == 'before-the-lock':
                change(r)
            got.append(told(p, b'\n'))
            if when == 'after-the-lock':
                change(r)
            if got[-1] == 'locked':
                got.append(told(p, b'\n'))
            end(p)
            want = 'held' if name == 'nothing' else 'refused 1 target-lock-changed'
            rows.row(f'TL-swap {name}-{when}', got == ['looked complete', 'locked', want], f'{got}')


# --- package state ---------------------------------------------------------------------------------------------


def database(n, **new):
    """A generation as the package tool writes one."""
    stamp = f'"t{n}"' if n else '""'
    f = dict(schema='1', features='[]', generation=str(n), transaction=stamp, arch='"x86_64"', slot='"c1"',
             repository='"pax"', ownership='"privileged"', packages='[]', baselines='[]', residuals='[]',
             proposals='[]', accounts='[]', directories='[]', pending='[]')
    return ('database { ' + ', '.join(f'{k}: {v}' for k, v in dict(f, **new).items()) + ' }\n').encode()


def current(n, body):
    digest = hashlib.sha256(body).hexdigest()
    stamp = f't{n}' if n else ''
    return (f'current {{ schema: 1, features: [], generation: {n}, database: "{digest}", '
            f'transaction: "{stamp}" }}\n').encode()


def packaged(r, n=3, evidence=True):
    """A root whose packages are set up and idle at generation `n`."""
    sound(r)
    state = r / 'var/lib/paxage'
    (state / f'generations/{n}').mkdir(parents=True)
    (state / 'transactions').mkdir()
    put(state / f'generations/{n}/db.pxg', database(n), 0o644)
    put(state / 'current', current(n, database(n)), 0o644)
    if evidence:
        put(r / 'etc/pax-install/package-state', EVIDENCE, 0o644)
    return state


def idle_but(change, evidence=True):
    def make(r):
        change(packaged(r, evidence=evidence), r)
    return make


def deep(path):
    path.mkdir(parents=True)


PACKAGES = [  # name, how to make it, the state, a word its reason must hold
    ('never', sound, 'never', ''),
    ('never-empty-cache', lambda r: [sound(r), deep(r / 'var/cache/paxage/objects/sha256')], 'never', ''),
    ('idle', idle_but(lambda s, r: None), 'idle', ''),
    ('idle-without-evidence', idle_but(lambda s, r: None, evidence=False), 'idle', ''),
    ('evidence-without-state', lambda r: [sound(r), put(r / 'etc/pax-install/package-state', EVIDENCE, 0o644)],
     'blocked', 'var/lib/paxage'),
    ('object-without-state', lambda r: [sound(r), deep(r / 'var/cache/paxage/objects/sha256'),
                                        put(r / 'var/cache/paxage/objects/sha256/ab', b'x', 0o644)], 'blocked',
     'var/lib/paxage'),
    ('kernel-without-state', lambda r: [sound(r), deep(r / 'usr/lib/pax/kernel')], 'blocked', 'var/lib/paxage'),
    ('transaction', idle_but(lambda s, r: (s / 'transactions/t4').mkdir()), 'blocked', 't4'),
    ('transaction-committed', idle_but(lambda s, r: (s / 'transactions/t3').mkdir()), 'blocked', 't3'),
    ('no-transactions', idle_but(lambda s, r: (s / 'transactions').rmdir()), 'blocked', 'transactions'),
    ('transactions-file', idle_but(lambda s, r: [(s / 'transactions').rmdir(), put(s / 'transactions', b'', 0o644)]),
     'blocked', 'transactions'),
    ('no-current', idle_but(lambda s, r: (s / 'current').unlink()), 'blocked', 'current'),
    ('current-link', idle_but(lambda s, r: link_to(s / 'current', 'real')), 'blocked', 'current'),
    ('current-fifo', idle_but(lambda s, r: instead(s / 'current', lambda p: os.mkfifo(p, 0o644))), 'blocked',
     'current'),
    ('current-writable', idle_but(lambda s, r: (s / 'current').chmod(0o666)), 'blocked', 'current'),
    ('no-generation', idle_but(lambda s, r: shutil.rmtree(s / 'generations/3')), 'blocked', 'generations/3'),
    ('generation-changed', idle_but(lambda s, r: put(s / 'generations/3/db.pxg', database(3) + b' ', 0o644)),
     'blocked', 'database-invalid'),
    ('state-link', idle_but(lambda s, r: link_to(s, 'elsewhere')), 'blocked', 'paxage'),
    ('state-writable', idle_but(lambda s, r: s.chmod(0o777)), 'blocked', 'paxage'),
    ('evidence-damaged', idle_but(lambda s, r: put(r / 'etc/pax-install/package-state', b'', 0o644)), 'blocked',
     'package-state is damaged'),
    ('evidence-damaged-no-state', lambda r: [sound(r), put(r / 'etc/pax-install/package-state', b'', 0o644)],
     'blocked', 'package-state is damaged'),
    ('evidence-temporary-beside', idle_but(lambda s, r: put(r / 'etc/pax-install/package-state.new', b'', 0o600)),
     'idle', ''),
]


def package_rows(rows):
    for name, make, want, word in PACKAGES:
        rows.same(f'TL-pkg-state {name}', want, 'packages', rows.tree('packages', make), word=word)
    raw = rows.tree('packages', packaged)
    try:  # a name that is not UTF-8 is an entry like any other
        os.mkdir(os.fsencode(raw / 'var/lib/paxage/transactions') + b'/\xff')
        rows.same('TL-pkg-state transaction-not-utf8', 'blocked', 'packages', raw, word='transactions')
    except OSError as e:
        rows.skip('TL-pkg-state transaction-not-utf8', f'this file system refuses the name ({e.strerror})')


# --- the shared files ------------------------------------------------------------------------------------------
# shared/*.tsv is the set that every program taking this lock runs. marker, mounts, sizes, tables and states were
# written by the package tool's authors (paxage, tools/check-target-lock-cases says how each is made); more-* are the
# cases above in the same form, written by `cases.py --export shared`. One line a case, one tab between fields; a byte
# field prints ASCII as it is and \t \n \r \\ \xHH for the rest; a table's image is offset:hexadecimal pieces.

SHARED = Path(__file__).resolve().parent / 'shared'


def escaped(data):
    named = {9: '\\t', 10: '\\n', 13: '\\r', 92: '\\\\'}
    return ''.join(named.get(b) or (chr(b) if 32 <= b < 127 else f'\\x{b:02x}') for b in data)


def unescaped(text):
    named = {'t': b'\t', 'n': b'\n', 'r': b'\r', '\\': b'\\'}
    return b''.join(named[m[1]] if m[1] else bytes([int(m[2], 16)]) if m[2] else m[3].encode()
                    for m in re.finditer(r'\\([tnr\\])|\\x([0-9a-f]{2})|([^\\])', text, re.S))


def shared(name):
    return [x.split('\t') for x in (SHARED / f'{name}.tsv').read_text().splitlines() if not x.startswith('#')]


def pieces(image):
    return ' '.join(f'{m.start()}:{m[0].hex()}' for m in re.finditer(rb'[^\0](?:\0{0,7}[^\0])*', bytes(image)))


def more():
    """The cases of this file in the shared form: file name to text."""
    size = {'0': 'refused', 'bad': 'refused'}
    out = {
        'marker': [(n, {'other': 'version', 'bad': 'malformed'}.get(a, a.removeprefix('v1 ')), escaped(b))
                   for n, b, a in MARKERS],
        'sizes': [(n, size.get(a, 'good'), escaped(b), '34\\n', '1\\n') for n, b, a in SECTORS],
        'mounts': [(n, 'cut' if len(b) == 4096 else 'unproven' if a.startswith('refused') else
                    escaped(bytes.fromhex(a.split()[1])), d, escaped(b)) for n, b, d, a in MOUNTS],
        'tables': [(n, {'root': 'layout', 'esp': 'layout'}.get(a[14:], a[14:]) if a.startswith('refused table-') else
                    a.removeprefix('uuid '), *map(str, g), pieces(b)) for n, b, g, a, _ in TABLES
                   if a != 'refused disk-size'],
    }
    return {f'more-{k}.tsv': ''.join('\t'.join(r) + '\n' for r in v) for k, v in out.items()}


def export(where):
    where.mkdir(parents=True, exist_ok=True)
    for name, text_ in more().items():
        (where / name).write_text(text_)
    return 0


def shared_tree(directory, staged, witness, witness_staged, evidence, evidence_staged):
    def make(r):
        parents(r)
        lib, etc = r / 'var/lib', r / 'etc/pax-install'
        text_ = MARKER.replace(b'lock 1', b'lock 2') if directory == 'version' else MARKER
        if directory != 'absent':
            sound(r, witness=False)
            put(lib / 'pax-update/target', text_, 0o600)
            if directory == 'bad':
                (lib / 'pax-update/lock').chmod(0o644)
        if staged == 'there':
            (lib / 'pax-update.new').mkdir(0o700)
        if witness != 'absent':
            put(etc / 'target-lock', text_ if witness == 'same' else SECOND, 0o644)
        for name, there in (('target-lock.new', witness_staged), ('package-state', evidence),
                            ('package-state.new', evidence_staged)):
            if there == 'there':
                put(etc / name, EVIDENCE, 0o644)
    return make


def shared_rows(rows):
    d = rows.work / 'shared'
    d.mkdir(exist_ok=True)
    for name, want in more().items():
        rows.row(f'TL-shared {name}', (SHARED / name).read_text() == want, 'not what cases.py --export writes')

    def file(data):
        (d / 'case').write_bytes(data)
        return d / 'case'

    for prefix in ('', 'more-'):
        for n, want, data_ in shared(f'{prefix}marker'):
            rows.same(f'TL-shared {prefix}marker/{n}', {'version': 'other', 'malformed': 'bad'}.get(want, f'v1 {want}'),
                      'marker', file(unescaped(data_)))
        for n, want, dev, data_ in shared(f'{prefix}mounts'):
            got = rows.ask('mount', file(unescaped(data_)), dev)[0]
            ok = (got == 'refused mount-table-cut' if want == 'cut' else got.startswith('refused mount-')
                  if want == 'unproven' else got.startswith(f'point {unescaped(want).hex()} ext'))
            rows.row(f'TL-shared {prefix}mounts/{n}', ok, f'wanted {want}, got {got}')
        for n, want, *three in shared(f'{prefix}sizes'):
            files = []
            for i, x in enumerate(three):
                (d / f'size-{i}').write_bytes(unescaped(x))
                files.append(d / f'size-{i}')
            rows.same(f'TL-shared {prefix}sizes/{n}', want, 'sizes', *files)
        for n, want, sectors, start, size, *parts in shared(f'{prefix}tables'):
            with open(d / 'image', 'wb') as f:
                for x in ' '.join(parts).split():
                    at, data_ = x.split(':')
                    f.seek(int(at))
                    f.write(bytes.fromhex(data_))
                f.truncate(int(sectors) * SECTOR)
            got = rows.ask('table', d / 'image', sectors, start, size)[0]
            ok = (got in ('refused table-root', 'refused table-esp') if want == 'layout' else
                  got == (f'uuid {want}' if '-' in want else f'refused table-{want}'))
            rows.row(f'TL-shared {prefix}tables/{n}', ok, f'wanted {want}, got {got}')
    for n, want, cfill, c, gfill, g in shared('records'):
        for name, fill, data_ in (('current', cfill, unescaped(c)), ('database', gfill, unescaped(g))):
            (d / name).write_bytes(data_ if fill == '-' else data_.ljust(int(fill), data_[-1:]))
        rows.same(f'TL-shared records/{n}', want, 'records', d / 'current', d / 'database')
    for n, which, want, kind, mode, uid, gid, links, dev, data_ in shared('evidence'):
        if which != 'final' or dev != 'same' or kind in ('unread', 'unknown'):
            continue  # its writer's temporary is the package tool's to judge; the rest cannot be made of files here
        if (uid, gid) != ('0', '0') and os.geteuid():
            rows.skip(f'TL-shared evidence/{n}', 'needs root to make')
            continue

        def make(r):
            packaged(r, evidence=False)
            p = r / 'etc/pax-install/package-state'
            if kind == 'file':
                put(p, unescaped(data_), int(mode, 8))
            elif kind == 'directory':
                p.mkdir()
            elif kind == 'symlink':
                p.symlink_to('target-lock')
            else:
                os.mkfifo(p, 0o644)
            if links == '2':
                hard_link(p)
            if uid != '0' or gid != '0':
                os.chown(p, int(uid), int(gid))
        rows.same(f'TL-shared evidence/{n}', 'idle' if want == 'good' else 'blocked', 'packages',
                  rows.tree('packages', make), word='' if want == 'good' else 'package-state is damaged')
    for n, want, known, staged, state, cached, kernel in shared('packages'):
        def make(r):
            packaged(r, evidence=False) if state == 'idle' else sound(r)
            for name, is_ in (('package-state', known), ('package-state.new', staged)):
                if is_ != 'absent':
                    put(r / 'etc/pax-install' / name, b'' if is_ == 'damaged' else EVIDENCE, 0o644)
            for path, is_ in (('var/cache/paxage/objects/sha256/ab', cached), ('usr/lib/pax/kernel', kernel)):
                if is_ == 'there':
                    deep(r / path)
        rows.same(f'TL-shared packages/{n}', want, 'packages', rows.tree('packages', make))
    unmade = 0
    for n, want, *names in shared('states') + shared('more-states'):
        if 'unknown' in names:  # no file makes one name alone impossible to look at
            unmade += 1
            continue
        rows.same(f'TL-shared states/{n}', want, 'state', rows.tree('shared', shared_tree(*names)))
    print(f'target-lock cases: {unmade} shared states with a name that cannot be looked at are not made here')


def main():
    args = sys.argv[1:]
    if args[:1] == ['--export']:
        return export(Path(args[1]))
    no_skip = '--no-skip' in args
    program, work, *groups = [a for a in args if a != '--no-skip']
    rows = Rows(program, work)
    groups = groups or ['marker', 'sectors', 'mount', 'table', 'state', 'take', 'packages', 'shared']
    began = time.monotonic()
    if 'marker' in groups:
        data(rows, 'marker', MARKERS)
        text(rows)
    for group, cases in (('sectors', SECTORS), ('mount', MOUNTS), ('table', TABLES)):
        if group in groups:
            data(rows, group, cases)
    if 'state' in groups:
        states(rows, no_skip)
    if 'take' in groups:
        takes(rows)
        holders(rows)
        handoffs(rows)
        enrollments(rows)
        swaps(rows)
    if 'packages' in groups:
        package_rows(rows)
    if 'shared' in groups:
        shared_rows(rows)
    print(f'target-lock cases: {rows.passed} passed, {rows.failed} failed, {rows.skipped} skipped '
          f'({time.monotonic() - began:.0f} s)')
    return 1 if rows.failed or (no_skip and rows.skipped) else 0


if __name__ == '__main__':
    sys.exit(main())
