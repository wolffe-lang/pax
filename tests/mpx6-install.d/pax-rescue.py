#!/usr/bin/env python3
"""pm28 (B3): the rescue archive's rows on Linux.

    pax-rescue.py WORK RESCUE PXG_SUMS

RESCUE is tools/mkrescue's OUTDIR (pax-rescue.cpio, contents.txt, sums.txt) for version 1-1; PXG_SUMS is the
sums.txt of tools/mkpxg's build at this checkout's user/pxg.pin in the same take.

  PRT1 rescue-tools  the archive holds /bin/pelt, /bin/sh (a link to it), the boreutils subset, /bin/fsck.ext2,
                     /bin/pxg, /bin/paxfat, /bin/paxgpt and /bin/pax-rescue, each a regular x86-64 ELF executable
                     (0755, root's); /etc/pax-run starts the shell with /etc/shrc, which runs `pax-rescue banner`;
                     /etc/pax-rescue-release names 1-1 and every tool; /dev /proc /sys /tmp (1777) /mnt/target
                     /root (0700) are directories; contents.txt and sums.txt are the archive's bytes; its size
                     is printed (the boot partition's budget: two kernels and it leave 8 MiB)
  PRT2 rescue-pxg    the archive's /bin/pxg is byte for byte PXG_SUMS's pxg, and contents.txt's pin is
                     user/pxg.pin's PXG_REV
  PRS1 banner        the archive's pax-rescue on Linux (its rows-only --proc, --dev, --tool-dir and --release, the
                     archive's own paxgpt): one disk in PAX's install layout beside one that is not: the banner
                     names the archive, the disk and its root, says nothing of a disk is mounted, prints each
                     mount and the repair's steps
  PRS2 refusals      two install disks: `disks /dev/vda, /dev/vdb`, mount refused disks-ambiguous; none: mount
                     refused no-install-disk; /mnt/target in the mounts: status names it, mount refused
                     target-busy; umount with nothing there refused; usage errors exit 2
"""
from pathlib import Path
import hashlib
import os
import stat
import subprocess
import sys

WORK, RESCUE, PXG_SUMS = (Path(a).resolve() for a in sys.argv[1:4])
REPO = Path(__file__).resolve().parents[2]
VERSION = '1-1'
BORE = 'cat chmod cp env head ln ls mkdir mv rm rmdir sha256sum sleep stat sync tail wc'.split()
PROGRAMS = ['pelt', *BORE, 'fsck.ext2', 'pxg', 'paxfat', 'paxgpt', 'pax-rescue']
DIRS = {'dev': 0o755, 'proc': 0o755, 'sys': 0o755, 'tmp': 0o1777, 'mnt/target': 0o755, 'root': 0o700}
PAX_RUN = '/bin/env ENV=/etc/shrc /bin/sh -i -m\n'
MIB = 1 << 20
bad = []


def say(s):
    print(s, flush=True)


def row(name, ok, why=''):
    if ok:
        say(f'PASS {name}{": " + why if why else ""}')
    else:
        bad.append(name)
        say(f'FAIL {name}: {why}')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def newc(data):
    """cpio(5)'s newc entries: {name: (mode, uid, gid, bytes)}; a malformed archive raises."""
    out, at = {}, 0
    while True:
        h = data[at:at + 110]
        if len(h) != 110 or h[:6] != b'070701':
            raise ValueError(f'no newc header at {at}')
        f = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        mode, uid, gid, size, namesize = f[1], f[2], f[3], f[6], f[11]
        name = data[at + 110:at + 110 + namesize - 1].decode()
        at = (at + 110 + namesize + 3) & ~3
        body = data[at:at + size]
        at = (at + size + 3) & ~3
        if name == 'TRAILER!!!':
            return out
        out[name] = (mode, uid, gid, body)


def archive():
    return newc((RESCUE / 'pax-rescue.cpio').read_bytes())


def prt1():
    name = 'PRT1 rescue-tools'
    data = (RESCUE / 'pax-rescue.cpio').read_bytes()
    e = newc(data)
    why = []
    for p in PROGRAMS:
        got = e.get(f'bin/{p}')
        if got is None:
            why.append(f'/bin/{p} absent')
        elif got[0] != 0o100755 or got[1:3] != (0, 0):
            why.append(f'/bin/{p} mode {got[0]:o} owner {got[1]}:{got[2]}, want 100755 0:0')
        elif got[3][:4] != b'\x7fELF' or got[3][18:20] != b'\x3e\x00':
            why.append(f'/bin/{p} is not an x86-64 ELF')
    sh = e.get('bin/sh')
    if sh is None or stat.S_IFMT(sh[0]) != stat.S_IFLNK or sh[3] != b'pelt':
        why.append(f'/bin/sh is not a link to pelt: {sh and (oct(sh[0]), sh[3][:20])}')
    run_text = e.get('etc/pax-run', (0, 0, 0, b''))[3].decode(errors='replace')
    if run_text != PAX_RUN:
        why.append(f'/etc/pax-run is {run_text!r}')
    shrc = e.get('etc/shrc', (0, 0, 0, b''))[3].decode(errors='replace')
    if '/bin/pax-rescue banner\n' not in shrc or 'PATH=/bin\n' not in shrc:
        why.append('/etc/shrc does not set PATH=/bin and run /bin/pax-rescue banner')
    rel = e.get('etc/pax-rescue-release', (0, 0, 0, b''))[3].decode(errors='replace').splitlines()
    if not rel or rel[0] != f'PAX rescue {VERSION}':
        why.append(f'/etc/pax-rescue-release begins {rel[:1]}')
    else:
        named = ' '.join(rel[1:]).replace(',', ' ').split()
        missing = [p for p in PROGRAMS if p not in ('pelt', 'pax-rescue') and p not in named]
        if missing:
            why.append(f'/etc/pax-rescue-release does not name {", ".join(missing)}')
    for d, mode in DIRS.items():
        got = e.get(d)
        if got is None or got[0] != stat.S_IFDIR | mode:
            why.append(f'/{d} is {oct(got[0]) if got else "absent"}, want a directory {mode:o}')
    contents = {}
    for line in (RESCUE / 'contents.txt').read_text().splitlines():
        w = line.split()
        if len(w) == 3 and w[0].startswith('/bin/'):
            contents[w[0][1:]] = (w[1], int(w[2]))
    for p in PROGRAMS:
        got = e.get(f'bin/{p}')
        if got is not None and contents.get(f'bin/{p}') != (sha(got[3]), len(got[3])):
            why.append(f'contents.txt\'s /bin/{p} is not the archive\'s')
    sums = (RESCUE / 'sums.txt').read_text().split()
    if sums != ['pax-rescue.cpio', sha(data), str(len(data))]:
        why.append(f'sums.txt is {" ".join(sums)}')
    sizes = ', '.join(f'{p} {len(e[f"bin/{p}"][3])}' for p in PROGRAMS if f'bin/{p}' in e)
    say(f'rescue archive: {len(data)} bytes ({len(data) / MIB:.1f} MiB), sha256 {sha(data)}; {sizes}')
    row(name, not why, '; '.join(why[:3]) + (f' (and {len(why) - 3} more)' if len(why) > 3 else '') if why else
        f'{len(PROGRAMS)} programs, /bin/sh, /etc/pax-run, /etc/shrc, the release file and {len(DIRS)} directories; '
        f'{len(data)} bytes ({len(data) / MIB:.1f} MiB)')


def prt2():
    name = 'PRT2 rescue-pxg'
    e = archive()
    got = e.get('bin/pxg')
    pin = dict(line.split('=', 1) for line in (REPO / 'user/pxg.pin').read_text().splitlines()
               if line and not line.startswith('#'))
    sums = PXG_SUMS.read_text().split()
    recorded = [line.split()[2] for line in (RESCUE / 'contents.txt').read_text().splitlines()
                if line.startswith('pin pxg ')]
    if got is None:
        why = '/bin/pxg is not in the archive'
    elif len(sums) != 3 or sums[0] != 'pxg':
        why = f'{PXG_SUMS} is not tools/mkpxg\'s sums line: {" ".join(sums)}'
    elif [sha(got[3]), str(len(got[3]))] != sums[1:]:
        why = f'the archive\'s /bin/pxg is {sha(got[3])[:16]} ({len(got[3])} bytes); tools/mkpxg built {sums[1][:16]} ({sums[2]})'
    elif recorded != [pin['PXG_REV']]:
        why = f'contents.txt names pxg at {recorded}; user/pxg.pin is {pin["PXG_REV"]}'
    else:
        why = ''
    row(name, not why, why or f'/bin/pxg is tools/mkpxg\'s build at user/pxg.pin {pin["PXG_REV"][:12]} '
        f'(sha256 {sums[1][:16]}, {sums[2]} bytes)')


# --- pax-rescue itself, run on Linux from the archive --------------------------------------------------------


def unpack(e, d):
    d.mkdir(parents=True, exist_ok=True)
    for p in ('pax-rescue', 'paxgpt'):
        (d / p).write_bytes(e[f'bin/{p}'][3])
        (d / p).chmod(0o755)
    (d / 'release').write_bytes(e['etc/pax-rescue-release'][3])


def disk(d, name, layout):
    """A sparse disk image /dev/NAME: PAX's install layout (an ESP at sector 4096, the root second), or not."""
    img = d / 'dev' / name
    img.parent.mkdir(parents=True, exist_ok=True)
    with open(img, 'wb') as f:
        f.truncate(96 * MIB)
    parts = (['1:esp:4096:135167:esp', '2:linux:135168:194559:root', '3:bios:2048:4095:bios'] if layout else
             ['1:linux:2048:194559:data'])
    r = subprocess.run([str(d / 'bin/paxgpt'), '--seed', f'pm28-{name}', str(img), *parts], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f'paxgpt {name}: {r.stderr[-300:]}')


def proc(d, names, target=None):
    p = d / 'proc'
    p.mkdir(parents=True, exist_ok=True)
    lines = ['major minor  #blocks  name', '']
    for k, n in enumerate(names):
        lines.append(f' 254 {16 * k:8d}      98304 {n}')
        for i in (1, 2, 3):
            lines.append(f' 254 {16 * k + i:8d}      65536 {n}{i}')
    (p / 'partitions').write_text('\n'.join(lines) + '\n')
    mounts = ['rootfs / rootfs rw 0 0', 'proc /proc proc rw,nosuid,nodev,noexec 0 0', 'sysfs /sys sysfs rw 0 0',
              'devtmpfs /dev devtmpfs rw 0 0']
    if target:
        mounts.append(f'{target} /mnt/target ext2 rw 0 0')
    (p / 'mounts').write_text('\n'.join(mounts) + '\n')


def rescue(d, *args):
    return subprocess.run([str(d / 'bin/pax-rescue'), '--proc', str(d / 'proc'), '--dev', str(d / 'dev'),
                           '--tool-dir', str(d / 'bin'), '--release', str(d / 'bin/release'), *args],
                          capture_output=True, text=True, env={'TMPDIR': str(d), 'PATH': '/usr/bin:/bin'})


def case(label, disks):
    d = WORK / label
    if d.exists():
        subprocess.run(['rm', '-rf', str(d)], check=True)
    unpack(archive(), d / 'bin')
    for n, layout in disks:
        disk(d, n, layout)
    proc(d, [n for n, _ in disks])
    return d


def prs1():
    name = 'PRS1 banner'
    d = case('PRS1', [('vda', True), ('vdb', False)])
    r = rescue(d, 'banner')
    lines = r.stdout.splitlines()
    want = [f'PAX rescue {VERSION}: / is this archive, in memory', "disk /dev/vda: PAX's install layout, its root /dev/vda2",
            'nothing of a disk is mounted', 'mount: rootfs / rootfs rw 0 0']
    why = ''
    if r.returncode != 0:
        why = f'banner exited {r.returncode}: {r.stderr.strip()[-200:]}'
    elif lines[:4] != want:
        why = f'the banner began {lines[:4]}'
    elif not any(x.startswith('Check the root first: fsck.ext2 -f /dev/vda2 ') for x in lines):
        why = 'the banner does not name fsck.ext2 -f /dev/vda2'
    elif 'Space that deleted files still hold: fsck.ext2 -fn /dev/vda2 counts it, fsck.ext2 -fy /dev/vda2 gives it back.' not in lines:
        why = 'the banner does not say how to get back what deleted files hold'
    elif not any('pax-rescue mount, pxg rescue --root /mnt/target, pax-rescue umount' in x for x in lines):
        why = 'the banner does not name pax-rescue mount, pxg rescue --root /mnt/target, pax-rescue umount'
    elif lines[-1] != 'exit halts the machine.' or not any(x.startswith('Tools: ') for x in lines):
        why = f'the banner\'s end: {lines[-3:]}'
    else:
        s = rescue(d, 'status')
        if s.returncode != 0 or s.stdout.splitlines() != lines[:len(s.stdout.splitlines())] or 'Check' in s.stdout:
            why = f'status is not the banner\'s first lines: {s.stdout.splitlines()[:3]}'
    row(name, not why, why or f'{len(lines)} lines: {want[1]}; {want[2]}; the mounts, fsck.ext2, pxg rescue, the tools')


def prs2():
    name = 'PRS2 refusals'
    why = []
    d = case('PRS2-two', [('vda', True), ('vdb', True)])
    r = rescue(d, 'status')
    if "disks /dev/vda, /dev/vdb: each in PAX's install layout (pax-rescue mount DEVICE names the root)" not in r.stdout:
        why.append(f'two disks: status said {r.stdout.splitlines()[1:2]}')
    m = rescue(d, 'mount')
    if m.returncode != 1 or not m.stderr.startswith('pax-rescue: mount refused: disks-ambiguous: /dev/vda, /dev/vdb '):
        why.append(f'two disks: mount exited {m.returncode}: {m.stderr.strip()[:120]}')
    d = case('PRS2-none', [('vdb', False)])
    m = rescue(d, 'mount')
    if m.returncode != 1 or not m.stderr.startswith('pax-rescue: mount refused: no-install-disk: '):
        why.append(f'no install disk: mount exited {m.returncode}: {m.stderr.strip()[:120]}')
    d = case('PRS2-busy', [('vda', True)])
    proc(d, ['vda'], target='/dev/vda2')
    s = rescue(d, 'status')
    if 'mounted: /dev/vda2 on /mnt/target (ext2, rw)' not in s.stdout.splitlines() or 'nothing of a disk' in s.stdout:
        why.append(f'a mounted target: status said {s.stdout.splitlines()[2:3]}')
    m = rescue(d, 'mount')
    if m.returncode != 1 or not m.stderr.startswith('pax-rescue: mount refused: target-busy: /dev/vda2 is mounted at /mnt/target'):
        why.append(f'a mounted target: mount exited {m.returncode}: {m.stderr.strip()[:120]}')
    proc(d, ['vda'])
    u = rescue(d, 'umount')
    if u.returncode != 1 or u.stderr.strip() != 'pax-rescue: umount refused: nothing is mounted at /mnt/target':
        why.append(f'nothing mounted: umount exited {u.returncode}: {u.stderr.strip()[:120]}')
    for args in (['mount', '/dev/vda2', 'more'], ['nonsense'], []):
        x = rescue(d, *args)
        if x.returncode != 2 or not x.stderr.startswith('usage: pax-rescue '):
            why.append(f'{args}: exited {x.returncode}')
    row(name, not why, '; '.join(why[:3]) + (f' (and {len(why) - 3} more)' if len(why) > 3 else '') if why else
        'disks-ambiguous, no-install-disk, target-busy and an empty /mnt/target refused by name; usage errors exit 2')


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    say(f'pax-rescue rows: archive {RESCUE / "pax-rescue.cpio"}')
    for f in (prt1, prt2, prs1, prs2):
        try:
            f()
        except Exception as e:  # a harness error is a red row by name, never a pass
            row(f.__name__.upper(), False, f'harness: {type(e).__name__}: {e}')
    (WORK / 'rows.txt').write_text(''.join(f'FAIL {b}\n' for b in bad) or 'every row held\n')
    say(f'PR-END {"fail " + str(len(bad)) if bad else "ok"}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
