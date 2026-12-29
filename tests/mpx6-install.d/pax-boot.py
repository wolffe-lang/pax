#!/usr/bin/env python3
"""pax-boot's rows: the EFI partition kept at the root's kernel and Limine (tests/mpx6-install --only pax-boot).

    pax-boot.py PAX_BOOT WORK DISKTOOLS [--state-record]
    pax-boot.py PAX_BOOT WORK DISKTOOLS --boot KERNEL.elf LIMINE_DIR FIRMWARE...
    pax-boot.py PAX_BOOT WORK DISKTOOLS --trial-ext4 KERNEL.elf TEST_KERNEL.elf LIMINE_DIR FIRMWARE...
    pax-boot.py PAX_BOOT WORK DISKTOOLS --trial-ext3-confirm KERNEL.elf TEST_KERNEL.elf LIMINE_DIR FIRMWARE...

PAX_TRIAL_TCG4=1 forces TCG with four virtual CPUs even where KVM is available.

Beside PAX_BOOT is pax-boot-rows (tools/mkpaxboot OUTDIR rows), the same program for rows: every run on this host is
its, because the shipped program refuses a directory as a root and an image file as a disk. A guest's disk gets the
shipped one. PAX_BOOT is tools/mkpaxboot's program (a path that may not exist: then the root has no pax-boot package and its
boot action cannot run). DISKTOOLS holds paxgpt and paxfat (tools/mkdisktools'). The installed disk is an image
made here as pax-install makes one: paxgpt's three partitions, paxfat's ESP holding the installer's ext3 entry,
the kernel at /boot/pax, Limine's BOOTX64.EFI and limine-bios.sys. The root is a directory beside it, shaped as
paxage leaves a composed root after each commit: the kernel package's file at usr/lib/pax/kernel/VERSION/pax,
Limine's at usr/lib/limine/, paxage's `current` naming the generation. After each commit the rows run the boot
action paxage will run itself once it executes registered actions: the root's usr/lib/pax-boot/pax-boot sync
(here with `--root`, `--disk`, `--tool-dir` and `--cmdline`, the rows' build of the program). The ESP is read back
by the reader below (FAT32 from Microsoft's specification of 30 August 2005, written for these rows), never by the
program under test.

Rows, each PASS or FAIL by name:
  PB0 paxfat-remove  paxfat's `remove` (pax-boot's way of taking a kernel off the ESP) of a long-name and a
                   short-name file: each gone, its long-name slots with it, its clusters free again, no lost
                   cluster; `free` the FAT's count; a directory and an absent name refused, the image unchanged
  PB1 adopt        the installer's ESP and a root at generation 1 with kernel 1-1: one entry, PAX 1-1 at /boot/pax
                   (the same bytes, so no copy), the state at generation 1 holding the new limine.conf's sha256
  PB2 two-entries  the root's kernel package 1-1 upgraded to 2-1 (generation 1 to 2), then the boot action: the
                   ESP's limine.conf names two kernel entries, PAX 2-1 the default at /boot/pax-2-1 and PAX 1-1
                   (previous kernel) at /boot/pax, each file the sha256 of its kernel; the action's line
                   `boot PAX 2-1 default, PAX 1-1 previous`
  PB3 in-step      a second sync writes nothing on the disk and says `in step`
  PB4 third        2-1 booted and confirmed, then 3-1: default 3-1, previous 2-1, 1-1's /boot/pax removed and its
                   clusters free again
  PB5 keep-confirmed  1-1 confirmed and running when 3-1 lands over a never-booted 2-1: previous stays 1-1
  PB6 running-kept the running kernel (its pax.kernel= word), neither default nor previous, is kept until it no
                   longer runs
  PB7 limine       a new BOOTX64.EFI replaced, limine-bios.sys kept; status names the BIOS stage's lag
  PB8 names-missing-file  the 1-1 to 2-1 sync cut before each of its paxfat calls in turn (a paxfat stand-in
                   that stops): every file limine.conf names is whole after each cut, and the next sync ends at
                   PB2's ESP
  PB9 modified     an edited limine.conf: boot-config-modified, nothing written
  PB10 pin-built   no kernel package: sync refuses no-kernel-package; boot does nothing
  PB11 uncommitted a paxage transaction `current` does not name: recovery-needed; two kernels: kernels-ambiguous;
                   a committed transaction awaiting its cleanup syncs
  PB12 space       an ESP too full for the new kernel: esp-space, nothing written
  PB13 status      status's six lines, exactly; lagging by generation after a commit
  PB14 confirm     the running kernel recorded as confirmed; an unknown one confirms nothing
  PB15 hook        user/pax-boot/boot-hook's text; `boot` lagging syncs then confirms, in step only confirms
  PB16 bios-install  the warning first, limine bios-install DISK 3, limine-bios.sys replaced and recorded
  PB17 not-root    sync as a user without --root: refused before any disk is read
  PB18 fsck        (Linux) fsck.fat -n clean on PB4's ESP and mtools' bytes equal to the reader's
  PB19 armed       pax-upgrade's armed record present: image-upgrade-armed, nothing written
  PB20 state-v1    the exact state bytes after adoption, arming a trial and rolling back
  PBM1 maintenance-adopt  the installer's menu with and without the maintenance entry, on ext3 and ext4: adopted, and the
                   entry written once when the root has the client's recovery copy (usr/lib/pax-recovery/pxg); ext2 and a
                   root without the copy have none; an edited one is refused
  PBM2 kernel-change  the next kernel change keeps the entry: a new kernel, its trial, its confirmation, a third and its
                   rollback. Each time the entry is there once, on the confirmed kernel's whole file
  PBM3 maintenance-cut  cut before every paxfat call of the sync that adds the entry and of one that changes the kernel
  PBM4 maintenance-held  the copy appears or goes away while a kernel is on trial: the menu changes after the trial only
  PBM5 maintenance-order  with the rescue archive too: kernels, maintenance, rescue
  PBR1 rescue-entry  a root with the pax-rescue package 1-1 (usr/lib/pax-rescue/1-1/pax-rescue.cpio): after the sync
                   limine.conf's last entry is PAX rescue 1-1, the default kernel's file with the archive copied to
                   /boot/pax-rescue-1-1.cpio as its module, command line `pax.rescue pax.kernel=…` and no `root=`
                   (the kernel keeps the archive as `/` and mounts no disk); `boot PAX 1-1 default, PAX rescue 1-1`
  PBR2 rescue-follows  keep the confirmed pair until confirmation, then refresh the archive under a new name
  PBR3 budget      an archive that would leave under 8 MiB of the ESP free: esp-space, nothing written; a smaller
                   one fits
  PBR4 rescue-cut  cut before every paxfat call, both arming the trial and refreshing after confirmation
  PBR5 rescue-rollback  a simultaneous archive change never displaces the working rescue pair on rollback
  PBR6 rescue-refusal  no trial without an intact confirmed pair when the menu offers rescue

With --boot, the boot rows instead, on each FIRMWARE (bios, uefi) under QEMU (KVM when /dev/kvm is there). The
disk is made as above with Limine's own files (LIMINE_DIR: tools/fetch-limine's stage, `limine bios-install` run
on it as the installer runs it) and a real kernel: 1-1 is KERNEL.elf, 2-1 the same file with 4096 bytes appended
(Limine loads an ELF by its program headers, and the kernel names the sha256 of the file it was handed, so the two
boot alike and tell themselves apart). After the 1-1 to 2-1 sync:
  PBK1 default-FW  the disk boots its default entry with no key: the kernel's `kernel: … sha256 D` line is 2-1's
  PBK2 previous-FW Down and Enter at Limine's menu (QEMU's sendkey, a person's keys): the line is 1-1's
The root partition is left empty: each boot is read up to the kernel's identity line, then stopped.

With --boot … --rescue CPIO (tools/mkrescue's archive, version 1-1), the root has the pax-rescue package too, the
root partition is an ext2 volume (paxext2 from DISKTOOLS) holding /etc/pm28-mark, and:
  PBRK1 rescue-FW  Down, Down and Enter: the kernel line is the confirmed kernel's (1-1), the archive's banner says
                   nothing of a disk is mounted, and no mount it prints is an ext2, ext3 or ext4 volume
  PBRK2 rescue-mount-FW  then typed on the serial port: `pax-rescue mount` mounts /dev/vda2 read-write at
                   /mnt/target, the mark reads back, `pax-rescue umount` unmounts it, `pxg version` runs

With --trial KERNEL TEST-KERNEL LIMINE_DIR [--v1 OLD-KERNEL] FIRMWARE..., the counted trial's rows (B4), each on
a disk of its own: 1-1 adopted, a word put on pax-boot's state's command line after the adoption (so both entries
carry it), then 2-1 synced (pax-boot puts `pax.trial=3` on it alone); the root partition an ext3 volume (paxext2
--journal) of the rows' root with /bin/paxfat, /bin/paxgpt and /etc/pax-run. KERNEL is a shipped build, TEST-KERNEL
the same tree built with tools/build-kernel --test-words (its `pax.panicat=STAGE` panics at that stage; a shipped
kernel names the word and ignores it), OLD-KERNEL a kernel of px118's version-1 CMOS layout (built before B4):
  BT1 trial-bound-FW  2-1 TEST-KERNEL, `pax.panicat=init` (the panic as it starts /etc/pax-run's command, once its
                   disk is readable, so the trial's rollback, run in that command's place, can still run), run list
                   `pax-boot status`, `pax.cmosdump`: with no key, 2-1 panics at most three times, then the machine
                   runs 1-1 (its kernel line, then pax-boot's status line), the partition's default entry is PAX 1-1
                   and 0x76-0x77 read zero (the rollback's boot cleared the count). Red when a panic stops the
                   machine (a panic halts), or when 2-1 boots more than three times
  BT2 confirmed-FW 2-1 KERNEL with 4096 bytes appended (a good kernel), run list `pax-boot boot` (the boot hook) then
                   `pax-boot status`: one boot of 2-1, counted (`trial: boot 1 of 3 … claimed`, `trial: attempt 1
                   of 3`), confirmed (`its trial ended`), status `trial none`; the configuration's default PAX 2-1
                   without the word; its end halts and stays halted for 15 s (no restart: a trial restarts a fault,
                   never the kernel's own end)
  BT3 early-panic-FW  2-1 TEST-KERNEL, `pax.panicat=devices` (before the disk is readable: only CMOS counts it):
                   three boots that panic, a fourth that halts on one line naming its "(previous kernel)" entry; then
                   a reset, Down and Enter boot 1-1 to its first program, which clears the count past the bound
                   (`pax.cmosdump`: 0x76-0x77 zero)
  BT4 marks-kept-FW  2-1 the good kernel, `pax.cmosdump`, and Down and Enter: 1-1 boots from the previous entry,
                   without the trial word; the eight bytes at 0x78 are px118's (P X, version 1, a good checksum,
                   claimed), 0x76-0x77 zero, no trial line
  BT6 v1-leaves-v2-FW  1-1 OLD-KERNEL (KERNEL without --v1, and the row says so), 2-1 the good kernel,
                   `pax.cmosdump`: 2-1 boots (count 1 at 0x76, its word's low byte at 0x77), a reset and Down and
                   Enter boot 1-1, which holds the eight and leaves the two, a reset boots 2-1, which reads count 2

Exit 0 when every row held, 1 otherwise. WORK keeps rows.txt and each row's files.
"""
from pathlib import Path
import hashlib
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

PROG, WORK, DISKTOOLS = (Path(a).resolve() for a in sys.argv[1:4])
SHIPPED, ROWS = PROG.with_name('pax-boot'), PROG.with_name('pax-boot-rows')
REPO = Path(__file__).resolve().parents[2]
ROOT_START, ESP_START, ESP_BYTES, MIB = 69206016, 2097152, 67108864, 1 << 20
ROOT_MIB = 8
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


def run(argv, **kw):
    return subprocess.run([str(a) for a in argv], capture_output=True, text=True, **kw)


def must(argv, **kw):
    r = run(argv, **kw)
    if r.returncode:
        raise RuntimeError(f'{argv[:3]}: exit {r.returncode}: {r.stderr[-600:]}')
    return r


def blob(label, n):
    """n bytes that only `label` makes: a kernel or a loader stand-in (the unit rows never boot them)."""
    out = bytearray()
    k = 0
    while len(out) < n:
        out += hashlib.sha256(f'{label}/{k}'.encode()).digest()
        k += 1
    return bytes(out[:n])


# --- the installed disk, as pax-install writes it ------------------------------------------------------------


MAINTENANCE = 'PAX package maintenance'


def config_text(uuid, profile='ext3', entries=1):
    """The installer's own entry (including the original ext2 title). `entries=2`: with the maintenance entry, which
    installers write for an ext3 or ext4 root."""
    if entries == 2:
        entry = f'    protocol: limine\n    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype={profile} rw'
        return (f'timeout: 5\ndefault_entry: 1\nverbose: yes\nserial: yes\n\n/PAX {profile}\n{entry}\n\n'
                f'/{MAINTENANCE}\n{entry} pax.maintenance=pxg\n')
    title = 'ext2 developer preview' if profile == 'ext2' else profile
    return (f'timeout: 5\nverbose: yes\nserial: yes\n\n/PAX {title}\n    protocol: limine\n'
            f'    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype={profile} rw\n')


def fat(*args):
    return must([DISKTOOLS / 'paxfat', '--offset', ESP_START, *args])


def make_disk(d, img, seed, kernel, efi, bios, root_mib=ROOT_MIB, profile='ext3', entries=1):
    """The disk pax-install makes (user/install/execute.lu's actions), the root partition left empty: the rows'
    root is a directory (`--root`)."""
    start = 514 * MIB if profile == 'ext4' else ROOT_START
    first = start // 512
    last = (start + root_mib * MIB) // 512 - 1
    with open(img, 'wb') as f:
        f.truncate(start + root_mib * MIB + MIB)
    must([DISKTOOLS / 'paxgpt', '--seed', seed, img, f'1:esp:4096:{first - 1}:esp', f'2:linux:{first}:{last}:root',
          '3:bios:2048:4095:bios'])
    fat('--seed', seed, 'mkfs', img, start - ESP_START)
    for p in ('/EFI', '/EFI/BOOT', '/boot', '/boot/limine'):
        fat('mkdir', img, p)
    dump = must([DISKTOOLS / 'paxgpt', '--dump', img]).stdout
    uuid = next(w.split('=', 1)[1].lower() for line in dump.splitlines() if line.startswith(f'{img}2 :')
                for w in (x.strip() for x in line.split(',')) if w.startswith('uuid='))
    for name, data in (('pax', kernel), ('limine-bios.sys', bios), ('limine.conf', config_text(uuid, profile, entries).encode()),
                       ('BOOTX64.EFI', efi)):
        (d / f'in-{name}').write_bytes(data)
    for src, dst in (('pax', '/boot/pax'), ('limine-bios.sys', '/boot/limine/limine-bios.sys'),
                     ('limine.conf', '/boot/limine/limine.conf'), ('BOOTX64.EFI', '/EFI/BOOT/BOOTX64.EFI')):
        fat('copy', img, d / f'in-{src}', dst)
    return uuid


# --- the root, as paxage leaves it after a commit ------------------------------------------------------------


class Root:
    def __init__(self, path):
        self.path = path
        (path / 'var/lib/paxage/generations').mkdir(parents=True)
        (path / 'var/lib/paxage/transactions').mkdir()
        self.generation = 0

    def put(self, rel, data, mode=0o644):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        p.chmod(mode)

    def commit(self, kernel_version, kernel, efi, bios):
        """One committed generation: exactly one kernel package's file, Limine's files, paxage's `current`."""
        kdir = self.path / 'usr/lib/pax/kernel'
        if kdir.exists():
            shutil.rmtree(kdir)
        self.put(f'usr/lib/pax/kernel/{kernel_version}/pax', kernel)
        self.put('usr/lib/limine/BOOTX64.EFI', efi)
        self.put('usr/lib/limine/limine-bios.sys', bios)
        self.generation += 1
        g = self.generation
        db = f'database {{ generation: {g} }}\n'.encode()
        self.put(f'var/lib/paxage/generations/{g}/db.pxg', db)
        self.put('var/lib/paxage/current',
                 f'current {{ schema: 1, features: [], generation: {g}, database: "{sha(db)}", '
                 f'transaction: "t{g}" }}\n'.encode())
        return g

    def install_pax_boot(self):
        """The pax-boot package's program at its path, when this head builds one."""
        if SHIPPED.is_file():
            self.put('usr/lib/pax-boot/pax-boot', SHIPPED.read_bytes(), 0o755)
        return self.program().is_file()

    def program(self):
        return self.path / 'usr/lib/pax-boot/pax-boot'

    def rescue(self, version, data):
        """The pax-rescue package at `version`: its one file (any earlier version's gone, one version a slot)."""
        rdir = self.path / 'usr/lib/pax-rescue'
        if rdir.exists():
            shutil.rmtree(rdir)
        self.put(f'usr/lib/pax-rescue/{version}/pax-rescue.cpio', data)


def boot_action(root, img, tools, cmdline, verb='sync'):
    """What paxage's registered boot action will run after a commit: (exit, stdout, stderr), or None when the root
    holds no pax-boot (paxage then ends 10, committed-pending-actions)."""
    prog = root.program()
    if not prog.is_file():
        return None
    r = run([ROWS, '--root', root.path, '--disk', img, '--tool-dir', tools, '--cmdline', cmdline, verb])
    return r.returncode, r.stdout, r.stderr


# --- the EFI partition, read back -----------------------------------------------------------------------------


class Esp:
    """A read-only FAT32 reader at the ESP's offset: directories with long names, files by their chains, and the
    volume's consistency (chains as long as their sizes, no cluster used twice, none free under a name)."""

    def __init__(self, img):
        self.f = open(img, 'rb')
        b = self.at(0, 512)
        (self.bps,) = struct.unpack_from('<H', b, 11)
        self.spc = b[13]
        (rsvd,) = struct.unpack_from('<H', b, 14)
        nfats = b[16]
        (total,) = struct.unpack_from('<I', b, 32)
        (fatsz,) = struct.unpack_from('<I', b, 36)
        (self.root,) = struct.unpack_from('<I', b, 44)
        self.cb = self.bps * self.spc
        self.fat0 = rsvd * self.bps
        self.data = (rsvd + nfats * fatsz) * self.bps
        self.nclus = (total - rsvd - nfats * fatsz) // self.spc
        raw = self.at(self.fat0, fatsz * self.bps)
        self.fat = [x & 0x0FFFFFFF for x in struct.unpack_from(f'<{self.nclus + 2}I', raw)]

    def at(self, off, n):
        self.f.seek(ESP_START + off)
        return self.f.read(n)

    def chain(self, first):
        out, c = [], first
        while 2 <= c < self.nclus + 2 and c not in out:
            out.append(c)
            c = self.fat[c]
        return out, c

    def clusters(self, first):
        out, _end = self.chain(first)
        return b''.join(self.at(self.data + (c - 2) * self.cb, self.cb) for c in out)

    def entries(self, cluster, orphans=None):
        """(name, attr, first cluster, size) of each live entry of the directory at `cluster`. Long-name slots that
        no short entry claims (by its checksum) are appended to `orphans` when given."""
        raw, out, lfn, sums = self.clusters(cluster), [], {}, set()
        for o in range(0, len(raw), 32):
            e = raw[o:o + 32]
            if e[0] == 0:
                break
            if e[0] == 0xE5:
                if lfn and orphans is not None:
                    orphans.append(f'cluster {cluster} slot {o // 32}: long-name slots before a deleted entry')
                lfn, sums = {}, set()
                continue
            if e[11] == 0x0F:
                part = (e[1:11] + e[14:26] + e[28:32]).decode('utf-16-le', 'replace')
                lfn[e[0] & 0x1F] = part.split('\0')[0]
                sums.add(e[13])
                continue
            s = 0
            for b in e[0:11]:
                s = ((s & 1) << 7) + (s >> 1) + b & 0xFF
            if lfn and sums != {s}:
                if orphans is not None:
                    orphans.append(f'cluster {cluster} slot {o // 32}: long-name slots that are not this entry\'s')
                lfn = {}
            sums = set()
            base, ext = e[0:8].decode('ascii', 'replace').rstrip(), e[8:11].decode('ascii', 'replace').rstrip()
            if e[12] & 0x08:
                base = base.lower()
            if e[12] & 0x10:
                ext = ext.lower()
            short = base + ('.' + ext if ext else '')
            name = ''.join(lfn[k] for k in sorted(lfn)) if lfn else short
            lfn = {}
            if name in ('.', '..') or e[11] & 0x08:
                continue
            first = struct.unpack_from('<H', e, 20)[0] << 16 | struct.unpack_from('<H', e, 26)[0]
            out.append((name, e[11], first, struct.unpack_from('<I', e, 28)[0]))
        return out

    def find(self, path):
        cluster, hit = self.root, None
        for part in [p for p in path.split('/') if p]:
            hit = next((x for x in self.entries(cluster) if x[0].lower() == part.lower()), None)
            if hit is None:
                return None
            cluster = hit[2]
        return hit

    def read(self, path):
        """A file's bytes, or None when the ESP has no such file."""
        hit = self.find(path)
        if hit is None or hit[1] & 0x10:
            return None
        return self.clusters(hit[2])[:hit[3]] if hit[3] else b''

    def walk(self, cluster=None, prefix='', orphans=None):
        """Every live (path, attr, first, size), directories first."""
        for name, attr, first, size in self.entries(self.root if cluster is None else cluster, orphans):
            yield prefix + '/' + name, attr, first, size
            if attr & 0x10:
                yield from self.walk(first, prefix + '/' + name, orphans)

    def free(self):
        """The clusters the FAT marks free."""
        return sum(1 for c in range(2, self.nclus + 2) if self.fat[c] == 0)

    def problems(self):
        """Why the volume is not consistent: [] when every chain is exactly its size, no cluster is shared, every
        cluster a chain does not reach is free (no lost cluster), and no long-name slot is left without its entry."""
        owner, why, orphans = {}, [], []
        for path, attr, first, size in list(self.walk(orphans=orphans)):
            if attr & 0x10:
                out, end = self.chain(first)
            else:
                out, end = self.chain(first) if size else ([], 0)
                want = -(-size // self.cb)
                if len(out) != want:
                    why.append(f'{path}: {len(out)} clusters in its chain, its size needs {want}')
            if out and end < 0x0FFFFFF8:
                why.append(f'{path}: its chain ends at {end:#x}, not an end-of-chain mark')
            for c in out:
                if c in owner:
                    why.append(f'{path}: cluster {c} is {owner[c]}\'s too')
                owner[c] = path
        root, _end = self.chain(self.root)
        lost = [c for c in range(2, self.nclus + 2) if self.fat[c] != 0 and c not in owner and c not in root]
        if lost:
            why.append(f'{len(lost)} lost clusters (allocated, in no chain), the first {lost[0]}')
        return why + orphans


def limine_entries(text):
    """(title, path, cmdline) of each top-level entry of a limine.conf."""
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith('/') and not line.startswith('//'):
            cur = [line[1:].strip(), '', '']
            out.append(cur)
        elif cur is not None and line.strip().startswith('path:'):
            cur[1] = line.split(':', 1)[1].strip()
        elif cur is not None and line.strip().startswith('cmdline:'):
            cur[2] = line.split(':', 1)[1].strip()
    return [tuple(e) for e in out]


def kernel_entries(text):
    return [e for e in limine_entries(text) if e[1].startswith('boot():/boot/pax') and not e[0].startswith('PAX rescue')
            and e[0] != MAINTENANCE]


def entry_fields(text, title_prefix):
    """The first top-level entry whose title starts with `title_prefix`, as {title, path, module_path, cmdline}, or
    None."""
    cur, found = None, []
    for line in text.splitlines():
        if line.startswith('/') and not line.startswith('//'):
            cur = {'title': line[1:].strip()}
            found.append(cur)
        elif cur is not None and ':' in line and line.startswith('    '):
            k, v = line.strip().split(':', 1)
            cur[k.strip()] = v.strip()
    return next((e for e in found if e['title'].startswith(title_prefix)), None)


def esp_path(p):
    return p[len('boot():'):] if p.startswith('boot():') else p


# --- rows -----------------------------------------------------------------------------------------------------


class Case:
    """One installed disk and its root, generation 1 holding kernel 1-1."""

    def __init__(self, name, k1=None, profile='ext3', entries=1, recovery=False):
        self.d = WORK / name
        if self.d.exists():
            shutil.rmtree(self.d)
        self.d.mkdir(parents=True)
        self.tools = self.d / 'tools'
        self.tools.mkdir()
        shutil.copy(DISKTOOLS / 'paxgpt', self.tools / 'paxgpt')
        shutil.copy(DISKTOOLS / 'paxfat', self.tools / 'paxfat.real')
        # paxfat as pax-boot runs it: the real one, unless `cut-after` holds N, when every call after the Nth
        # ends 99 before it starts (a cut between two of the sync's steps; paxfat's own steps are its rows').
        (self.tools / 'paxfat').write_text(
            '#!/bin/sh\nd=$(dirname "$0")\nif [ -f "$d/cut-after" ]; then\n'
            '    n=$(cat "$d/calls" 2>/dev/null || echo 0)\n'
            '    if [ "$n" -ge "$(cat "$d/cut-after")" ]; then echo "cut before paxfat $1" >&2; exit 99; fi\n'
            '    echo $((n + 1)) > "$d/calls"\nfi\nexec "$d/paxfat.real" "$@"\n')
        (self.tools / 'paxfat').chmod(0o755)
        (self.tools / 'limine').write_text('#!/bin/sh\nprintf \'%s\\n\' "$@" > "$(dirname "$0")/limine.args"\n')
        (self.tools / 'limine').chmod(0o755)
        self.img = self.d / 'disk.img'
        self.k = {'1-1': k1 or blob('kernel 1-1', 1 << 20), '2-1': blob('kernel 2-1', (1 << 20) + 4096),
                  '3-1': blob('kernel 3-1', (1 << 20) + 8192)}
        self.efi = blob('BOOTX64.EFI 1', 98304)
        self.bios = blob('limine-bios.sys 1', 65536)
        self.uuid = make_disk(self.d, self.img, f'pm28-{name}', self.k['1-1'], self.efi, self.bios,
                              root_mib=64 if profile == 'ext4' else ROOT_MIB, profile=profile, entries=entries)
        self.root = Root(self.d / 'root')
        self.profile = profile
        if recovery:
            self.recovery_copy()
        self.root.commit('1-1', self.k['1-1'], self.efi, self.bios)
        self.root.install_pax_boot()
        self.cmdline = self.d / 'cmdline'
        self.cmdline.write_text(f'quiet root=PARTUUID={self.uuid} rootfstype={profile} rw\n')

    def recovery_copy(self):
        """The package client's recovery copy, which a maintenance start needs."""
        self.root.put('usr/lib/pax-recovery/pxg', b'a client\n', 0o755)

    def action(self, verb='sync'):
        return boot_action(self.root, self.img, self.tools, self.cmdline, verb)

    def commit(self, version, efi=None, bios=None):
        """paxage commits the kernel package at `version` (and Limine's, when given): the next generation."""
        if efi is not None:
            self.efi = efi
        if bios is not None:
            self.bios = bios
        return self.root.commit(version, self.k[version], self.efi, self.bios)

    def boot_into(self, version):
        """The machine runs `version`'s entry: its command line, as Limine passes the entry's own."""
        text = self.conf()
        for _title, path, cmd in kernel_entries(text):
            data = Esp(self.img).read(esp_path(path))
            if data is not None and sha(data) == sha(self.k[version]):
                self.cmdline.write_text(cmd + '\n')
                return True
        return False

    def cut_after(self, n):
        for f in ('cut-after', 'calls'):
            if (self.tools / f).exists():
                (self.tools / f).unlink()
        if n is not None:
            (self.tools / 'cut-after').write_text(f'{n}\n')

    def digest(self):
        return sha(self.img.read_bytes())

    def state(self):
        p = self.root.path / 'var/lib/pax-boot/state'
        return p.read_text() if p.exists() else ''

    def conf(self):
        b = Esp(self.img).read('/boot/limine/limine.conf')
        return '' if b is None else b.decode(errors='replace')


def why_action(r):
    if r is None:
        return 'the root has no usr/lib/pax-boot/pax-boot, so the boot action cannot run (paxage: exit 10, ' \
               'committed-pending-actions)'
    return f'the boot action ended {r[0]}: {(r[2] or r[1]).strip()[-300:]}'


def check_entries(c, want):
    """'' when the ESP's conf names exactly `want` [(title, esp path, kernel bytes)] in order, each file complete;
    else why not."""
    esp = Esp(c.img)
    text = c.conf()
    got = kernel_entries(text)
    if len(got) != len(want):
        return (f'limine.conf names {len(got)} kernel entr{"y" if len(got) == 1 else "ies"}, want {len(want)}: ' +
                '; '.join(f'/{t} -> {p}' for t, p, _c in got))
    for (title, path, _cmd), (wt, wp, wk) in zip(got, want):
        if title != wt or esp_path(path) != wp:
            return f'entry /{title} -> {path}, want /{wt} -> boot():{wp}'
        data = esp.read(wp)
        if data is None:
            return f'names-missing-file: limine.conf names {wp}, absent'
        if sha(data) != sha(wk):
            return f'{wp} has sha256 {sha(data)[:16]}, its kernel {sha(wk)[:16]}'
        word = next((w for w in _cmd.split() if w.startswith('pax.kernel=')), '')
        if word != f'pax.kernel={sha(wk)[:16]}':
            return f'entry /{title}: its command line says {word or "no pax.kernel= word"}, its kernel {sha(wk)[:16]}'
    p = esp.problems()
    return 'the ESP: ' + '; '.join(p) if p else ''


def pb0():
    d = WORK / 'PB0'
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    img = d / 'disk.img'
    k1, k2 = blob('kernel 1-1', 1 << 20), blob('kernel 2-1', (1 << 20) + 4096)
    make_disk(d, img, 'pm28-PB0', k1, blob('BOOTX64.EFI 1', 98304), blob('limine-bios.sys 1', 65536))
    (d / 'k2').write_bytes(k2)
    fat('copy', img, d / 'k2', '/boot/pax-2-1')
    why = []
    for path, size in (('/boot/pax-2-1', len(k2)), ('/boot/pax', len(k1))):
        before = Esp(img).free()
        r = run([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'remove', img, path])
        esp = Esp(img)
        if r.returncode:
            why.append(f'remove {path} ended {r.returncode}: {r.stderr.strip()[-200:]}')
            continue
        if esp.find(path) is not None:
            why.append(f'{path} is still there')
        if esp.free() != before + -(-size // esp.cb):
            why.append(f'{path}: {esp.free() - before} clusters freed, its size needs {-(-size // esp.cb)}')
        why += [f'after removing {path}: {x}' for x in esp.problems()]
    esp = Esp(img)
    r = run([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'free', img])
    if r.returncode or r.stdout.split() != ['free', str(esp.free() * esp.cb), str(esp.free())]:
        why.append(f'paxfat free said {r.stdout.strip()!r} (exit {r.returncode}), the FAT has {esp.free()} free')
    before = sha(img.read_bytes())
    for path in ('/boot', '/boot/absent', '/'):
        r = run([DISKTOOLS / 'paxfat', '--offset', ESP_START, 'remove', img, path])
        if r.returncode != 1 or sha(img.read_bytes()) != before:
            why.append(f'remove {path}: exit {r.returncode}, the image {"unchanged" if sha(img.read_bytes()) == before else "changed"}')
    if (esp.read('/boot/limine/limine.conf') or b'').startswith(b'timeout: 5') is False:
        why.append('limine.conf was not kept')
    row('PB0 paxfat-remove', not why, '; '.join(why) if why else
        'a long-name and a short-name kernel removed, each one\'s clusters free again, no lost cluster or stray '
        'long-name slot; free equal to the FAT\'s count; a directory, an absent name and / refused unchanged')


def pb2():
    c = Case('PB2')
    c.action()  # the install's own sync, when there is a pax-boot (its adoption is PB1's row)
    c.root.commit('2-1', c.k['2-1'], c.efi, c.bios)
    r = c.action()
    if r is not None and r[0] != 0:
        return row('PB2 two-entries', False, why_action(r))
    why = check_entries(c, [('PAX 2-1', '/boot/pax-2-1', c.k['2-1']),
                            ('PAX 1-1 (previous kernel)', '/boot/pax', c.k['1-1'])])
    if why:
        if r is None:
            why += '; ' + why_action(r)
        return row('PB2 two-entries', False, why)
    line = 'boot PAX 2-1 default (trial), PAX 1-1 previous'  # B4: a new default boots under the counted trial
    if line not in r[1].splitlines():
        return row('PB2 two-entries', False, f'the action did not say `{line}`: {r[1].strip()[-300:]}')
    row('PB2 two-entries', True, 'PAX 2-1 default at /boot/pax-2-1, PAX 1-1 (previous kernel) at /boot/pax, '
        f'each file\'s sha256 its kernel\'s; {line}')


def named_complete(c):
    """'' when every file limine.conf names is on the ESP whole (its pax.kernel= word its sha256's first 16
    hex), else the first that is not, by name: names-missing-file or names-wrong-file."""
    esp = Esp(c.img)
    for title, path, cmd in kernel_entries(c.conf()):
        data = esp.read(esp_path(path))
        if data is None:
            return f'names-missing-file: limine.conf names {esp_path(path)} (/{title}), absent'
        word = next((w[len('pax.kernel='):] for w in cmd.split() if w.startswith('pax.kernel=')), None)
        if word is not None and not sha(data).startswith(word):
            return f'names-wrong-file: {esp_path(path)} has sha256 {sha(data)[:16]}, its entry says {word}'
    return ''


def ok_action(c, name, verb='sync'):
    r = c.action(verb)
    if r is None or r[0] != 0:
        row(name, False, why_action(r) + f' ({verb})')
        return None
    return r


def profile_rows():
    for profile in ('ext2', 'ext3', 'ext4'):
        name = 'PB-profile-' + profile
        c = Case(name, profile=profile)
        r = c.action()
        text = c.conf()
        want = f'quiet root=PARTUUID={c.uuid} rootfstype={profile} rw pax.kernel={sha(c.k["1-1"])[:16]}'
        ok = r is not None and not r[0] and kernel_entries(text) == [('PAX 1-1', 'boot():/boot/pax', want)]
        row(name, ok, f'configuration sha256 {sha(text.encode())}' if ok else why_action(r) + ': ' + text)
    c = Case('PB-profile-edited', profile='ext4')
    edited = c.d / 'unknown.conf'
    edited.write_text(c.conf().replace('rootfstype=ext4', 'rootfstype=other'))
    fat('replace', c.img, edited, '/boot/limine/limine.conf')
    ok, why = refused('PB-profile-edited', c, 'boot-config-modified')
    row('PB-profile-edited', ok, why)


def pb1():
    c = Case('PB1')
    r = ok_action(c, 'PB1 adopt')
    if r is None:
        return
    why = check_entries(c, [('PAX 1-1', '/boot/pax', c.k['1-1'])])
    st = c.state()
    if not why and f'generation 1\ndefault 1-1 {sha(c.k["1-1"])} /boot/pax\n' not in st:
        why = f'the state does not record generation 1 and 1-1 at /boot/pax: {st!r}'
    if not why and f'conf {sha(c.conf().encode())}\n' not in st:
        why = 'the state\'s conf is not the sha256 of the limine.conf on the ESP'
    if not why and 'boot PAX 1-1 default' not in r[1].splitlines():
        why = f'the action said {r[1].strip()!r}'
    row('PB1 adopt', not why, why or 'the installer\'s entry became PAX 1-1 at /boot/pax (no copy: the same bytes), '
        'the state at generation 1 with the new limine.conf\'s sha256; boot PAX 1-1 default')


def adopted(name):
    """A case adopted at generation 1, then 2-1 committed and synced (PB2's ESP)."""
    c = Case(name)
    if c.action() is None:
        return None
    c.commit('2-1')
    r = c.action()
    return c if r is not None and r[0] == 0 else None


def pb3():
    c = adopted('PB3')
    if c is None:
        return row('PB3 in-step', False, 'no pax-boot to run (see PB2)')
    before = c.digest()
    r = c.action()
    if r is None or r[0] != 0:
        return row('PB3 in-step', False, why_action(r))
    ok = c.digest() == before and any('in step' in x for x in r[1].splitlines())
    row('PB3 in-step', ok, 'a second sync wrote nothing on the disk and said: ' + r[1].strip()
        if ok else f'the image {"changed" if c.digest() != before else "kept"}; it said {r[1].strip()!r}')


def pb4():
    c = adopted('PB4')
    if c is None:
        return row('PB4 third', False, 'no pax-boot to run (see PB2)')
    before = Esp(c.img).free()
    if not c.boot_into('2-1') or ok_action(c, 'PB4 third', 'confirm') is None:
        return row('PB4 third', False, 'the 2-1 entry could not be booted or confirmed')
    c.commit('3-1')
    r = ok_action(c, 'PB4 third')
    if r is None:
        return
    why = check_entries(c, [('PAX 3-1', '/boot/pax-3-1', c.k['3-1']),
                            ('PAX 2-1 (previous kernel)', '/boot/pax-2-1', c.k['2-1'])])
    esp = Esp(c.img)
    if not why and esp.find('/boot/pax') is not None:
        why = '/boot/pax (1-1, neither named nor running) is still on the ESP'
    want = before - (-(-len(c.k['3-1']) // esp.cb)) + (-(-len(c.k['1-1']) // esp.cb))
    if not why and esp.free() != want:
        why = f'{esp.free()} clusters free, want {want} (3-1 taken, 1-1 given back)'
    row('PB4 third', not why, why or 'with 2-1 confirmed, 3-1 became the default and 2-1 the previous; 1-1\'s '
        '/boot/pax removed and its clusters free again; ' + r[1].strip())


def pb5():
    c = Case('PB5')
    if c.action() is None:
        return row('PB5 keep-confirmed', False, 'no pax-boot to run (see PB2)')
    ok_action(c, 'PB5 keep-confirmed', 'confirm')
    c.commit('2-1')
    ok_action(c, 'PB5 keep-confirmed')
    c.commit('3-1')
    r = ok_action(c, 'PB5 keep-confirmed')
    if r is None:
        return
    why = check_entries(c, [('PAX 3-1', '/boot/pax-3-1', c.k['3-1']),
                            ('PAX 1-1 (previous kernel)', '/boot/pax', c.k['1-1'])])
    if not why and Esp(c.img).find('/boot/pax-2-1') is not None:
        why = '/boot/pax-2-1 (never booted) is still on the ESP'
    row('PB5 keep-confirmed', not why, why or '1-1 confirmed and still running when 3-1 landed over 2-1: the '
        'previous entry stays 1-1, 2-1\'s file removed; ' + r[1].strip())


def pb6():
    c = Case('PB6')
    if c.action() is None:
        return row('PB6 running-kept', False, 'no pax-boot to run (see PB2)')
    ok_action(c, 'PB6 running-kept', 'confirm')
    c.commit('2-1')
    ok_action(c, 'PB6 running-kept')
    c.boot_into('2-1')  # booted, never confirmed (its hooks did not run)
    c.commit('3-1')
    r = ok_action(c, 'PB6 running-kept')
    if r is None:
        return
    why = check_entries(c, [('PAX 3-1', '/boot/pax-3-1', c.k['3-1']),
                            ('PAX 1-1 (previous kernel)', '/boot/pax', c.k['1-1'])])
    if not why and Esp(c.img).read('/boot/pax-2-1') != c.k['2-1']:
        why = 'the running kernel\'s file /boot/pax-2-1 was removed'
    if not why:
        c.boot_into('3-1')
        r2 = ok_action(c, 'PB6 running-kept')
        if r2 is None:
            return
        if Esp(c.img).find('/boot/pax-2-1') is not None:
            why = 'after a boot into 3-1, /boot/pax-2-1 (no longer running, not named) is still there'
        elif Esp(c.img).problems():
            why = 'the ESP: ' + '; '.join(Esp(c.img).problems())
    row('PB6 running-kept', not why, why or 'the running 2-1, neither default nor previous, kept until it no longer '
        'ran; removed by the sync after the boot into 3-1')


def pb7():
    c = Case('PB7')
    if c.action() is None:
        return row('PB7 limine', False, 'no pax-boot to run (see PB2)')
    old_bios = c.bios
    c.commit('1-1', efi=blob('BOOTX64.EFI 2', 102400), bios=blob('limine-bios.sys 2', 69632))
    r = ok_action(c, 'PB7 limine')
    if r is None:
        return
    esp = Esp(c.img)
    why = ''
    if esp.read('/EFI/BOOT/BOOTX64.EFI') != c.efi:
        why = 'BOOTX64.EFI is not the root\'s new one'
    elif esp.read('/boot/limine/limine-bios.sys') != old_bios:
        why = 'limine-bios.sys changed without bios-install'
    elif esp.problems():
        why = 'the ESP: ' + '; '.join(esp.problems())
    s = ok_action(c, 'PB7 limine', 'status')
    if s is None:
        return
    lag = f'bios limine-bios.sys sha256 {sha(old_bios)[:16]}, the root\'s limine package has {sha(c.bios)[:16]}: run sudo pax-boot bios-install'
    if not why and lag not in s[1].splitlines():
        why = f'status did not name the BIOS stage\'s lag: {s[1].strip()!r}'
    row('PB7 limine', not why, why or 'a Limine upgrade: BOOTX64.EFI replaced, limine-bios.sys kept, status: ' + lag)


def pb8():
    """Cut the 1-1 to 2-1 sync before each of its paxfat calls in turn, until one runs whole."""
    name = 'PB8 names-missing-file'
    reds, k, done = [], 0, False
    while k < 64 and not done:
        c = Case(f'PB8-{k}')
        if c.action() is None:
            return row(name, False, 'no pax-boot to run (see PB2)')
        c.commit('2-1')
        c.cut_after(k)
        r = c.action()
        c.cut_after(None)
        done = r is not None and r[0] == 0
        why = named_complete(c)
        if why:
            reds.append(f'cut {k}: {why}')
        elif Esp(c.img).problems():
            reds.append(f'cut {k}: the ESP: ' + '; '.join(Esp(c.img).problems()))
        else:
            r2 = c.action()
            want = check_entries(c, [('PAX 2-1', '/boot/pax-2-1', c.k['2-1']),
                                     ('PAX 1-1 (previous kernel)', '/boot/pax', c.k['1-1'])])
            if r2 is None or r2[0] != 0 or want or 'pending -\n' not in c.state():
                reds.append(f'cut {k}: the next sync did not finish the set: {why_action(r2) if r2 is None or r2[0] else want or "state still pending"}')
        k += 1
    if not done:
        reds.append('no sync ran whole within 64 paxfat calls')
    if reds:
        return row(name, False, reds[0] + (f' (and {len(reds) - 1} more)' if len(reds) > 1 else ''))
    row(name, True, f'the sync cut before each of its {k - 1} paxfat calls: every file limine.conf named was whole '
        'each time, and the next sync ended at PB2\'s ESP')


def pb9():
    c = Case('PB9')
    if c.action() is None:
        return row('PB9 modified', False, 'no pax-boot to run (see PB2)')
    edited = c.d / 'edited.conf'
    edited.write_text(c.conf().replace('timeout: 5', 'timeout: 10'))
    fat('replace', c.img, edited, '/boot/limine/limine.conf')
    c.commit('2-1')
    before, st = c.digest(), c.state()
    r = c.action()
    ok = r is not None and r[0] == 1 and 'boot-config-modified' in r[2] and c.digest() == before and c.state() == st
    row('PB9 modified', ok, r[2].strip() if ok else why_action(r) + '; wanted exit 1, boot-config-modified, nothing written')


def refused(name, c, word, verb='sync', code=1):
    before, st = c.digest(), c.state()
    r = c.action(verb)
    ok = r is not None and r[0] == code and word in r[2] and c.digest() == before and c.state() == st
    return ok, (r[2].strip() if ok else why_action(r) + f'; wanted exit {code} naming {word}, nothing written')


def pb10():
    c = Case('PB10')
    if c.action() is None:
        return row('PB10 pin-built', False, 'no pax-boot to run (see PB2)')
    shutil.rmtree(c.root.path / 'usr/lib/pax')
    ok, why = refused('PB10', c, 'no-kernel-package')
    if ok:
        before = c.digest()
        r = c.action('boot')
        if r is None or r[0] != 0 or r[1].strip() or r[2].strip() or c.digest() != before:
            ok, why = False, f'boot on a root with no kernel package: {why_action(r)}, said {r and (r[1] + r[2]).strip()!r}'
    row('PB10 pin-built', ok, why + '; boot did nothing' if ok else why)


def pb11():
    c = Case('PB11')
    if c.action() is None:
        return row('PB11 uncommitted', False, 'no pax-boot to run (see PB2)')
    c.commit('2-1')
    (c.root.path / 'var/lib/paxage/transactions/t3').mkdir()
    ok, why = refused('PB11', c, 'recovery-needed')
    if ok:
        (c.root.path / 'var/lib/paxage/transactions/t3').rmdir()
        (c.root.path / 'usr/lib/pax/kernel/3-1').mkdir()
        (c.root.path / 'usr/lib/pax/kernel/3-1/pax').write_bytes(c.k['3-1'])
        ok, why2 = refused('PB11', c, 'kernels-ambiguous')
        why = why + '; ' + why2 if ok else why2
        shutil.rmtree(c.root.path / 'usr/lib/pax/kernel/3-1')
    if ok:
        (c.root.path / 'var/lib/paxage/transactions/t2').mkdir()  # committed, its cleanup not yet run
        r = c.action()
        if r is None or r[0] != 0:
            ok, why = False, 'a committed transaction awaiting cleanup was refused: ' + why_action(r)
    row('PB11 uncommitted', ok, why + '; a committed transaction awaiting its cleanup synced' if ok else why)


def pb12():
    c = Case('PB12')
    if c.action() is None:
        return row('PB12 space', False, 'no pax-boot to run (see PB2)')
    esp = Esp(c.img)
    stuffing = c.d / 'stuffing'
    stuffing.write_bytes(b'\0' * ((esp.free() - 1024) * esp.cb))
    fat('copy', c.img, stuffing, '/stuffing')
    c.commit('2-1')
    ok, why = refused('PB12', c, 'esp-space: need ')
    row('PB12 space', ok, why)


def pb13():
    c = adopted('PB13')
    if c is None:
        return row('PB13 status', False, 'no pax-boot to run (see PB2)')
    c.boot_into('2-1')
    ok_action(c, 'PB13 status', 'confirm')
    s = ok_action(c, 'PB13 status', 'status')
    if s is None:
        return
    k1, k2, e, b = (sha(x)[:16] for x in (c.k['1-1'], c.k['2-1'], c.efi, c.bios))
    want = ['pax-boot: partition at generation 2, root at generation 2: in step',
            f'default PAX 2-1 sha256 {k2} /boot/pax-2-1',
            f'previous PAX 1-1 sha256 {k1} /boot/pax',
            f'confirmed PAX 2-1 sha256 {k2}',
            'trial none',
            f'efi BOOTX64.EFI sha256 {e}',
            f'bios limine-bios.sys sha256 {b}']
    got = s[1].splitlines()
    why = '' if got == want else f'status said {got!r}, want {want!r}'
    if not why:
        c.commit('3-1')
        s = ok_action(c, 'PB13 status', 'status')
        line = 'pax-boot: partition at generation 2, root at generation 3: lagging: run sudo pax-boot sync'
        if s is None or s[1].splitlines()[:1] != [line]:
            why = f'after 3-1 was committed, status said {s and s[1].splitlines()[:1]!r}, want {line!r}'
    row('PB13 status', not why, why or 'six lines exactly, in step; after a commit, lagging by generation')


def pb14():
    c = adopted('PB14')
    if c is None:
        return row('PB14 confirm', False, 'no pax-boot to run (see PB2)')
    c.boot_into('2-1')
    r = ok_action(c, 'PB14 confirm', 'confirm')
    if r is None:
        return
    why = ''
    # B4: 2-1 came by an upgrade, so it is on trial; its confirm ends the trial
    if r[1].strip() != f'pax-boot: confirmed PAX 2-1 (sha256 {sha(c.k["2-1"])[:16]}); its trial ended':
        why = f'it said {r[1].strip()!r}'
    elif f'confirmed {sha(c.k["2-1"])}\n' not in c.state():
        why = 'the state does not record 2-1 as confirmed'
    if not why:
        c.cmdline.write_text('quiet pax.kernel=0123456789abcdef\n')
        st = c.state()
        r = ok_action(c, 'PB14 confirm', 'confirm')
        if r is None:
            return
        if 'nothing confirmed' not in r[1] or c.state() != st:
            why = f'an unknown running kernel: it said {r[1].strip()!r}, the state {"kept" if c.state() == st else "changed"}'
    row('PB14 confirm', not why, why or 'the running 2-1 recorded as confirmed; an unknown kernel confirms nothing')


HOOK = ('#!/bin/pelt\n'
        '# /etc/pax-boot.d/pax-boot: the EFI partition brought to the root\'s kernel and Limine at each boot, then\n'
        '# the running kernel confirmed (pax-boot boot). A root with no kernel package (one installed from an\n'
        '# image) has nothing for it to do.\n'
        '[ -x /usr/lib/pax-boot/pax-boot ] || exit 0\n'
        'exec /usr/lib/pax-boot/pax-boot boot\n')


def pb15():
    hook = REPO / 'user/pax-boot/boot-hook'
    if not hook.is_file() or hook.read_text() != HOOK:
        return row('PB15 hook', False, f'{hook} is not the hook text the rows hold')
    c = Case('PB15')
    if c.root.program().is_file() is False:
        return row('PB15 hook', False, 'no pax-boot to run (see PB2)')
    r = ok_action(c, 'PB15 hook', 'boot')
    if r is None:
        return
    lines = r[1].splitlines()
    why = '' if lines == ['boot PAX 1-1 default', f'pax-boot: confirmed PAX 1-1 (sha256 {sha(c.k["1-1"])[:16]})'] \
        else f'lagging (no state): it said {lines!r}'
    if not why:
        before = c.digest()
        r = ok_action(c, 'PB15 hook', 'boot')
        if r is None:
            return
        if r[1].splitlines() != [f'pax-boot: confirmed PAX 1-1 (sha256 {sha(c.k["1-1"])[:16]})'] or c.digest() != before:
            why = f'in step: it said {r[1].splitlines()!r} and {"kept" if c.digest() == before else "changed"} the disk'
    row('PB15 hook', not why, why or 'the hook\'s text; lagging, boot synced then confirmed; in step, it only confirmed')


def pb16():
    c = Case('PB16')
    if c.action() is None:
        return row('PB16 bios-install', False, 'no pax-boot to run (see PB2)')
    c.commit('1-1', bios=blob('limine-bios.sys 2', 69632))
    ok_action(c, 'PB16 bios-install')
    r = ok_action(c, 'PB16 bios-install', 'bios-install')
    if r is None:
        return
    lines = r[1].splitlines()
    args = (c.tools / 'limine.args').read_text().split('\n')[:3] if (c.tools / 'limine.args').exists() else []
    why = ''
    if not lines or not lines[0].startswith('pax-boot: bios-install writes Limine\'s BIOS stage') or 'power cut' not in lines[0]:
        why = f'its first line is not the warning: {lines[:1]!r}'
    elif args != ['bios-install', str(c.img), '3']:
        why = f'limine ran with {args!r}'
    elif Esp(c.img).read('/boot/limine/limine-bios.sys') != c.bios:
        why = 'limine-bios.sys on the ESP is not the root\'s'
    elif f'bios {sha(c.bios)}\n' not in c.state():
        why = 'the state does not record the new limine-bios.sys'
    row('PB16 bios-install', not why, why or 'the warning first, limine bios-install DISK 3, limine-bios.sys '
        'replaced and recorded')


def pb17():
    c = Case('PB17')
    if not c.root.program().is_file():
        return row('PB17 not-root', False, 'no pax-boot to run (see PB2)')
    argv = [c.root.program(), '--disk', c.d / 'absent.img', '--tool-dir', c.tools, 'sync']
    if os.geteuid() == 0:
        argv = ['setpriv', '--reuid=1000', '--regid=1000', '--clear-groups'] + argv
    r = run(argv)
    ok = r.returncode == 1 and 'not root' in r.stderr
    row('PB17 not-root', ok, r.stderr.strip() if ok else f'exit {r.returncode}: {(r.stderr or r.stdout).strip()!r}')


def pb19():
    c = Case('PB19')
    if c.action() is None:
        return row('PB19 armed', False, 'no pax-boot to run (see PB2)')
    c.commit('2-1')
    c.root.put('var/lib/pax-upgrade/armed', b'pax-upgrade armed v1\n')
    ok, why = refused('PB19', c, 'image-upgrade-armed')
    row('PB19 armed', ok, why)


def pb18():
    """Linux: fsck.fat -n and mtools' bytes on PB4's ESP, an oracle beside the rows' own reader."""
    img = WORK / 'PB4' / 'disk.img'
    if sys.platform != 'linux':
        say('PB18 fsck: not measured on this host (fsck.fat and mtools are the Linux records\' oracle)')
        return
    if not img.exists():
        return row('PB18 fsck', False, 'PB4 left no disk')
    part = WORK / 'PB18-esp.img'
    with open(img, 'rb') as f:
        f.seek(ESP_START)
        part.write_bytes(f.read(ESP_BYTES))
    r = run(['fsck.fat', '-n', part])
    lines = (r.stdout + r.stderr).splitlines()
    why = '' if r.returncode == 0 and len(lines) == 2 else f'fsck.fat -n exit {r.returncode}: {lines!r}'
    esp, n = Esp(img), 0
    for path, attr, _f, _s in esp.walk():
        if why or attr & 0x10:
            continue
        got = subprocess.run(['mtype', '-i', str(part), '::' + path], capture_output=True).stdout
        n += 1
        if got != esp.read(path):
            why = f'mtype ::{path} differs from the reader\'s bytes'
    row('PB18 fsck', not why, why or f'fsck.fat -n clean; mtools gives the reader\'s bytes for all {n} files')

def pb20():
    name = 'PB20 state-v1'
    c = Case('PB20')
    state = c.root.path / 'var/lib/pax-boot/state'
    attempts = state.with_name('attempts')
    a, b = sha(c.k['1-1']), sha(c.k['2-1'])
    first, trial = f'1-1 {a} /boot/pax', f'2-1 {b} /boot/pax-2-1'

    def matches(stage, generation, default, previous, active, failed):
        # Read the ESP independently and compare raw bytes, including field order and LF.
        menu = Esp(c.img).read('/boot/limine/limine.conf')
        want = (f'pax-boot-state 1\ngeneration {generation}\ndefault {default}\nprevious {previous}\n'
                f'rescue - - -\nconfirmed -\ntrial {active}\nfailed {failed}\n'
                f'efi {sha(c.efi)}\nbios {sha(c.bios)}\nconf {sha(menu)}\npending -\n'
                f'cmdline quiet root=PARTUUID={c.uuid} rootfstype=ext3 rw\n').encode('ascii')
        got = state.read_bytes()
        if got != want:
            (c.d / 'expected-state').write_bytes(want)
            row(name, False, f'{stage} receipt bytes differ')
            return False
        return True

    if ok_action(c, name) is None or not matches('adopted', 1, first, '- - -', '-', '-'):
        return
    c.commit('2-1')
    if ok_action(c, name) is None or not matches('trial', 2, trial, first, b, '-'):
        return
    if attempts.read_bytes() != b'00000000':
        return row(name, False, 'trial counter was not initialized')
    attempts.write_bytes(b'11100000')
    # No hook confirmed the first kernel; rollback records only what happened.
    if ok_action(c, name, 'rollback') is None or not matches('rolled-back', 2, first, '- - -', '-', b):
        return
    row(name, not attempts.exists(), 'attempts gone after rollback' if not attempts.exists() else 'attempts remained')


def pbr1():
    name = 'PBR1 rescue-entry'
    c = Case('PBR1')
    archive = blob('pax-rescue 1-1', 3 << 20)
    c.root.rescue('1-1', archive)
    r = ok_action(c, name)
    if r is None:
        return
    text = c.conf()
    e = entry_fields(text, 'PAX rescue')
    if e is None:
        return row(name, False, 'limine.conf has no PAX rescue entry; it names: ' +
                   '; '.join(f'/{t} -> {p}' for t, p, _c in limine_entries(text)))
    words = e.get('cmdline', '').split()
    module = Esp(c.img).read(esp_path(e.get('module_path', '')))
    why = ''
    if e['title'] != 'PAX rescue 1-1':
        why = f'the entry is /{e["title"]}, want /PAX rescue 1-1'
    elif e.get('path') != 'boot():/boot/pax':
        why = f'its kernel is {e.get("path")}, want the default\'s boot():/boot/pax'
    elif e.get('module_path') != 'boot():/boot/pax-rescue-1-1.cpio':
        why = f'its module is {e.get("module_path")}, want boot():/boot/pax-rescue-1-1.cpio'
    elif module is None or sha(module) != sha(archive):
        why = 'names-missing-file: /boot/pax-rescue-1-1.cpio is not the package\'s archive'
    elif 'pax.rescue' not in words or f'pax.kernel={sha(c.k["1-1"])[:16]}' not in words:
        why = f'its command line is {e.get("cmdline")!r}'
    elif any(w.startswith('root=') for w in words):
        why = f'its command line names a root: {e.get("cmdline")!r}'
    elif 'boot PAX 1-1 default, PAX rescue 1-1' not in r[1].splitlines():
        why = f'the action said {r[1].strip()!r}'
    else:
        why = check_entries(c, [('PAX 1-1', '/boot/pax', c.k['1-1'])])
    row(name, not why, why or 'PAX rescue 1-1: the default kernel with /boot/pax-rescue-1-1.cpio, '
        '`pax.rescue`, no root=; boot PAX 1-1 default, PAX rescue 1-1')


def rescue_complete(c, archives):
    """'' when limine.conf's rescue entry (if any) names a kernel file that is whole and a module whose bytes are
    one of `archives`; else why not (names-missing-file, names-wrong-file)."""
    e = entry_fields(c.conf(), 'PAX rescue')
    if e is None:
        return ''
    esp = Esp(c.img)
    k = esp.read(esp_path(e.get('path', '')))
    m = esp.read(esp_path(e.get('module_path', '')))
    if k is None:
        return f'names-missing-file: the rescue entry names {e.get("path")}, absent'
    if m is None:
        return f'names-missing-file: the rescue entry names {e.get("module_path")}, absent'
    if all(sha(m) != sha(a) for a in archives):
        return f'names-wrong-file: {e.get("module_path")} is no rescue archive of this root'
    return ''


def rescue_pair(c, kernel, archive, data):
    entry = entry_fields(c.conf(), 'PAX rescue')
    path = '/boot/pax' if kernel == '1-1' else '/boot/pax-' + kernel
    module = '/boot/pax-rescue-' + archive + '.cpio'
    if not entry or entry.get('title') != 'PAX rescue ' + archive or entry.get('path') != 'boot():' + path or \
            entry.get('cmdline') != 'pax.rescue pax.kernel=' + sha(c.k[kernel])[:16] or \
            entry.get('module_path') != 'boot():' + module:
        return f'want rescue kernel {kernel}, archive {archive}, got {entry}'
    esp = Esp(c.img)
    if esp.read(path) != c.k[kernel] or esp.read(module) != data:
        return 'rescue kernel or archive bytes changed'
    return ''


def pbr2():
    name = 'PBR2 rescue-follows'
    c = Case('PBR2')
    a1, a2 = blob('pax-rescue 1-1', 3 << 20), blob('pax-rescue 2-1', (3 << 20) + 4096)
    c.root.rescue('1-1', a1)
    if ok_action(c, name) is None or ok_action(c, name, 'confirm') is None:
        return
    c.commit('2-1')
    r = ok_action(c, name)
    if r is None:
        return
    why = rescue_pair(c, '1-1', '1-1', a1)
    if not why and 'boot PAX 2-1 default (trial), PAX 1-1 previous, PAX rescue 1-1' not in r[1].splitlines():
        why = f'the kernel upgrade said {r[1].strip()!r}'
    if why:
        return row(name, False, why)
    c.root.rescue('2-1', a2)
    c.commit('2-1')
    attempts = c.root.path / 'var/lib/pax-boot/attempts'
    attempts.write_bytes(b'10000000')
    if ok_action(c, name) is None:
        return
    why = rescue_pair(c, '1-1', '1-1', a1)
    if why or attempts.read_bytes() != b'10000000' or not c.boot_into('2-1'):
        return row(name, False, why or 'lost trial attempt or entry')
    if ok_action(c, name, 'confirm') is None:
        return
    r = ok_action(c, name)
    if r is None:
        return
    why = rescue_pair(c, '2-1', '2-1', a2)
    if not why and Esp(c.img).find('/boot/pax-rescue-1-1.cpio') is not None:
        why = 'old archive still present after refresh'
    if not why and 'boot PAX 2-1 default, PAX 1-1 previous, PAX rescue 2-1' not in r[1].splitlines():
        why = f'the rescue upgrade said {r[1].strip()!r}'
    why = why or check_entries(c, [('PAX 2-1', '/boot/pax-2-1', c.k['2-1']),
                                  ('PAX 1-1 (previous kernel)', '/boot/pax', c.k['1-1'])])
    row(name, not why, why or 'kept the confirmed pair through a repeat sync, then refreshed after confirmation')


def pbr3():
    name = 'PBR3 budget'
    c = Case('PBR3')
    esp = Esp(c.img)
    free = esp.free() * esp.cb
    big = blob('pax-rescue big', free - (6 << 20))       # would leave about 6 MiB, under the 8 MiB reserve
    c.root.rescue('1-1', big)
    ok, why = refused('PBR3', c, 'esp-space: need ')
    if ok and '8 MiB reserve' not in why:
        ok, why = False, f'the refusal does not name the reserve: {why}'
    if ok:
        c.root.rescue('1-1', blob('pax-rescue fits', free - (12 << 20)))
        r = c.action()
        if r is None or r[0] != 0:
            ok, why = False, 'an archive leaving 12 MiB was refused: ' + why_action(r)
    row(name, ok, why + '; an archive leaving 12 MiB fits' if ok else why)


def rescue_cuts(refresh):
    a1, a2 = blob('pax-rescue 1-1', 3 << 20), blob('pax-rescue 2-1', (3 << 20) + 4096)
    for k in range(64):
        c = Case(f'PBR4-{refresh}-{k}')
        c.root.rescue('1-1', a1)
        for cmd in ('sync', 'confirm'):
            result = c.action(cmd)
            if result is None or result[0]:
                return why_action(result)
        c.root.rescue('2-1', a2)
        c.commit('2-1')
        if refresh:
            if c.action()[0] or not c.boot_into('2-1') or c.action('confirm')[0]:
                return 'could not confirm the trial'
        c.cut_after(k)
        r = c.action()
        c.cut_after(None)
        why = named_complete(c) or rescue_complete(c, [a1, a2])
        if not refresh:
            why = why or rescue_pair(c, '1-1', '1-1', a1)
        elif not entry_fields(c.conf(), 'PAX rescue'):
            why = 'rescue entry missing during refresh'
        if why or Esp(c.img).problems():
            return f'cut {k}: {why or Esp(c.img).problems()}'
        r2 = c.action()
        want = check_entries(c, [('PAX 2-1', '/boot/pax-2-1', c.k['2-1']),
                                 ('PAX 1-1 (previous kernel)', '/boot/pax', c.k['1-1'])])
        if refresh:
            why = rescue_pair(c, '2-1', '2-1', a2)
            if Esp(c.img).find('/boot/pax-rescue-1-1.cpio') is not None:
                why = 'old archive still on disk after refresh'
        else:
            why = rescue_pair(c, '1-1', '1-1', a1)
            if c.conf().count('pax.trial=3') != 1:
                why = 'trial lost on replay'
        if r2 is None or r2[0] or want or why:
            return f'cut {k}: {want or why or why_action(r2)}'
        if r is not None and r[0] == 0:
            return ''
    return 'no complete sync within 64 calls'


def pbr4():
    for refresh in (False, True):
        why = rescue_cuts(refresh)
        if why:
            return row('PBR4 rescue-cut', False, f'refresh={refresh}: {why}')
    row('PBR4 rescue-cut', True, 'all calls while arming and while refreshing the rescue archive after confirmation')


def pbr5():
    name = 'PBR5 rescue-rollback'
    c = Case('PBR5')
    first = blob('rescue A', 1 << 20)
    c.root.rescue('1-1', first)
    if ok_action(c, name) is None or ok_action(c, name, 'confirm') is None:
        return
    c.root.rescue('2-1', blob('rescue B', 1 << 20))
    c.commit('2-1')
    if ok_action(c, name) is None or ok_action(c, name, 'rollback') is None:
        return
    why = rescue_pair(c, '1-1', '1-1', first) or check_entries(c, [('PAX 1-1', '/boot/pax', c.k['1-1'])])
    row(name, not why, why or 'rollback still offers the confirmed kernel and its archive')


def pbr6():
    name = 'PBR6 rescue-refusal'
    c = Case('PBR6')
    c.root.rescue('1-1', blob('rescue A', 1 << 20))
    if ok_action(c, name) is None:
        return
    c.commit('2-1')
    ok, why = refused(name, c, 'rescue-unconfirmed')
    if not ok:
        return row(name, False, why)
    if ok_action(c, name, 'confirm') is None:
        return
    altered = c.d / 'altered'
    altered.write_bytes(b'wrong bytes')
    fat('replace', c.img, altered, '/boot/pax-rescue-1-1.cpio')
    ok, why = refused(name, c, 'rescue-unconfirmed')
    row(name, ok, why)


def maintenance(c, version, where='', rescue=False):
    """'' when the menu has the maintenance entry exactly once, on `version`'s whole file, after the kernels and before
    the rescue entry, and the first entry starts by itself; else why not. `version` None: no such entry at all."""
    text = c.conf()
    titles = [t for t, _p, _c in limine_entries(text)]
    head = text.split('\n\n', 1)[0].splitlines()
    if version is None:
        return '' if MAINTENANCE not in titles and 'pax.maintenance' not in text else f'{where}: an entry that has no use: {titles}'
    if titles.count(MAINTENANCE) != 1:
        return f'{where}: the maintenance entry is there {titles.count(MAINTENANCE)} times: {titles}'
    if head != ['timeout: 5', 'default_entry: 1', 'verbose: yes', 'serial: yes']:
        return f'{where}: the menu begins {head}'
    at = titles.index(MAINTENANCE)
    if at != len(kernel_entries(text)) or titles[at + 1:] != ([t for t in titles if t.startswith('PAX rescue')] if rescue else []):
        return f'{where}: the order is {titles}'
    e = entry_fields(text, MAINTENANCE)
    word = sha(c.k[version])[:16]
    want = f'quiet root=PARTUUID={c.uuid} rootfstype={c.profile} rw pax.maintenance=pxg pax.kernel={word}'
    if set(e) != {'title', 'protocol', 'path', 'cmdline'} or e['cmdline'] != want:
        return f'{where}: the entry is {e}, want the command line {want!r}'
    data = Esp(c.img).read(esp_path(e['path']))
    if data is None or sha(data) != sha(c.k[version]):
        return f'{where}: {e["path"]} is not the whole kernel {version}'
    return ''


def pbm1():
    name = 'PBM1 maintenance-adopt'
    for profile in ('ext3', 'ext4'):
        for entries in (1, 2):
            c = Case(f'PBM1-{profile}-{entries}', profile=profile, entries=entries, recovery=True)
            if ok_action(c, name) is None:
                return
            why = maintenance(c, '1-1', f'{profile}, {entries} entries') or check_entries(c, [('PAX 1-1', '/boot/pax', c.k['1-1'])])
            before = c.digest()
            again = c.action()
            if not why and (again[0] or c.digest() != before):
                why = f'{profile}, {entries} entries: a second sync was not in step: {again}'
            if why:
                return row(name, False, why)
    for what, c in (('ext2', Case('PBM1-ext2', profile='ext2', recovery=True)),
                    ('no recovery copy', Case('PBM1-none', entries=2))):
        if ok_action(c, name) is None:
            return
        why = maintenance(c, None, what)
        if why:
            return row(name, False, why)
    c = Case('PBM1-edited', entries=2, recovery=True)
    edited = c.d / 'edited.conf'
    edited.write_text(c.conf().replace('pax.maintenance=pxg', 'pax.maintenance=pxg quiet'))
    fat('replace', c.img, edited, '/boot/limine/limine.conf')
    ok, why = refused(name, c, 'boot-config-modified')
    row(name, ok, why if not ok else 'both menus adopted on ext3 and ext4, the entry once; none on ext2 or without the '
        'recovery copy; an edited entry refused')


def pbm2():
    name = 'PBM2 kernel-change'
    c = Case('PBM2', entries=2, recovery=True)
    (c.root.path / 'var/log').mkdir(parents=True, exist_ok=True)
    steps = [('adopted', None, ['sync', 'confirm'], '1-1'), ('2-1 on trial', '2-1', ['sync'], '1-1'),
             ('2-1 confirmed', 'boot 2-1', ['confirm'], '1-1'), ('the sync after it', None, ['sync'], '2-1'),
             ('3-1 on trial', '3-1', ['sync'], '2-1'), ('3-1 again', None, ['sync'], '2-1'),
             ('3-1 rolled back', None, ['rollback'], '2-1')]
    for what, first, verbs, on in steps:
        if first and first.startswith('boot '):
            if not c.boot_into(first[5:]):
                return row(name, False, f'{what}: no entry to start')
        elif first:
            c.commit(first)
        for verb in verbs:
            if ok_action(c, name, verb) is None:
                return
        why = maintenance(c, on, what) or named_complete(c)
        if why:
            return row(name, False, why)
    row(name, True, 'the entry stayed through two kernel changes, two trials, a confirmation and a rollback, always once and '
        'on the confirmed kernel')


def pbm3():
    name = 'PBM3 maintenance-cut'
    for entries, first in ((1, False), (2, True), (1, True)):
        for k in range(64):
            c = Case(f'PBM3-{entries}-{first}-{k}', entries=entries, recovery=True)
            if first:
                if c.action()[0] or c.action('confirm')[0]:
                    return row(name, False, 'the first sync did not work')
                c.commit('2-1')
            c.cut_after(k)
            r = c.action()
            c.cut_after(None)
            where = f'{entries} entries, kernel change {first}, cut {k}'
            why = named_complete(c)
            e = entry_fields(c.conf(), MAINTENANCE)
            if e is not None:
                data = Esp(c.img).read(esp_path(e['path']))
                if data is None or sha(data) != sha(c.k['1-1']):
                    why = why or f'the entry names {e["path"]}, which is not the whole confirmed kernel'
            elif first or entries == 2:
                why = why or 'the entry is gone'
            why = why or '; '.join(Esp(c.img).problems())
            r2 = c.action()
            if not why and (r2 is None or r2[0]):
                why = 'the next sync: ' + why_action(r2)
            why = why or maintenance(c, '1-1', 'after the next sync')
            if not why and first and c.conf().count('pax.trial=3') != 1:
                why = 'the trial was lost'
            if why:
                return row(name, False, f'{where}: {why}')
            if r is not None and r[0] == 0:
                break
        else:
            return row(name, False, 'no complete sync within 64 calls')
    row(name, True, 'every cut left a menu that names whole files, and the next sync finished it')


def pbm4():
    name = 'PBM4 maintenance-held'
    for appears in (True, False):
        c = Case(f'PBM4-{appears}', recovery=not appears)
        for verb in ('sync', 'confirm'):
            if ok_action(c, name, verb) is None:
                return
        c.commit('2-1')
        if ok_action(c, name) is None:
            return
        trial = c.conf()
        if appears:
            c.recovery_copy()
        else:
            (c.root.path / 'usr/lib/pax-recovery/pxg').unlink()
        if ok_action(c, name) is None:
            return
        if c.conf() != trial:
            return row(name, False, f'copy appears {appears}: the menu changed while a kernel was on trial')
        if not c.boot_into('2-1') or ok_action(c, name, 'confirm') is None or ok_action(c, name) is None:
            return row(name, False, 'the trial could not be confirmed')
        why = maintenance(c, '2-1' if appears else None, f'copy appears {appears}, after the trial')
        if why:
            return row(name, False, why)
    row(name, True, 'the menu on trial stayed as it was; the entry came, or went, with the sync after the confirmation')


def pbm5():
    name = 'PBM5 maintenance-order'
    c = Case('PBM5', entries=2, recovery=True)
    c.root.rescue('1-1', blob('rescue A', 1 << 20))
    r = ok_action(c, name)
    if r is None:
        return
    why = maintenance(c, '1-1', 'with the rescue archive', rescue=True) or rescue_pair(c, '1-1', '1-1', blob('rescue A', 1 << 20))
    if not why and 'boot PAX 1-1 default, package maintenance, PAX rescue 1-1' not in r[1].splitlines():
        why = f'the action said {r[1].strip()!r}'
    row(name, not why, why or 'kernels, maintenance, rescue')


# --- the counted trial on Linux (B4): pax-boot's side ---------------------------------------------------------------


def bt5_trial():
    """BT5 trial-word: the new default after a kernel upgrade carries `pax.trial=3` (its previous does not), the
    attempts file is eight `0` bytes, the summary says `(trial)`; a second sync is in step and keeps the word."""
    name = 'BT5 trial-word'
    c = Case('BT5a')
    if ok_action(c, name) is None:
        return
    first = c.conf()
    c.commit('2-1')
    r = ok_action(c, name)
    if r is None:
        return
    d, prev = entry_fields(c.conf(), 'PAX 2-1'), entry_fields(c.conf(), 'PAX 1-1')
    att = c.root.path / 'var/lib/pax-boot/attempts'
    why = ''
    if 'pax.trial' in first:
        why = 'the adoption (no kernel change) put a trial word in the configuration'
    elif d is None or not d.get('cmdline', '').endswith(' pax.trial=3'):
        why = f'the new default entry is {d!r}, want its command line to end with pax.trial=3'
    elif prev is None or 'pax.trial' in prev.get('cmdline', ''):
        why = f'the previous entry is {prev!r}, want no trial word'
    elif not att.is_file() or att.read_bytes() != b'00000000':
        why = f'the attempts file is {att.read_bytes() if att.is_file() else "absent"!r}, want 00000000'
    elif 'boot PAX 2-1 default (trial), PAX 1-1 previous' not in r[1].splitlines():
        why = f'the sync said {r[1].strip()!r}'
    elif f'trial {sha(c.k["2-1"])}' not in c.state().splitlines():
        why = 'the state does not name 2-1 on trial'
    else:
        before = c.digest()
        r2 = ok_action(c, name)
        if r2 is None:
            return
        if c.digest() != before or 'in step' not in r2[1]:
            why = f'a second sync was not in step: {r2[1].strip()!r}'
    row(name, not why, why or 'PAX 2-1 default under pax.trial=3, 1-1 previous without it, attempts 00000000, '
        '(trial) in the summary, in step on a second sync')


def bt5_confirm():
    """BT5 confirm-ends-trial: the hook's confirm of the kernel on trial drops the word, removes the attempts file and
    records it confirmed; the next sync is in step; confirming 1-1 instead leaves the trial open."""
    name = 'BT5 confirm-ends-trial'
    c = Case('BT5b')
    if ok_action(c, name) is None:
        return
    c.commit('2-1')
    if ok_action(c, name) is None:
        return
    c.boot_into('1-1')
    r0 = ok_action(c, name, 'confirm')
    if r0 is None:
        return
    why = ''
    if 'pax.trial=3' not in c.conf():
        why = 'confirming 1-1 (not on trial) dropped 2-1\'s trial word'
    else:
        c.boot_into('2-1')
        r = ok_action(c, name, 'confirm')
        if r is None:
            return
        att = c.root.path / 'var/lib/pax-boot/attempts'
        if 'pax.trial' in c.conf():
            why = 'the configuration still carries pax.trial after 2-1 was confirmed'
        elif att.exists():
            why = 'the attempts file is still there'
        elif 'trial -' not in c.state().splitlines() or f'confirmed {sha(c.k["2-1"])}' not in c.state().splitlines():
            why = 'the state does not record 2-1 confirmed and no trial'
        elif 'its trial ended' not in r[1]:
            why = f'confirm said {r[1].strip()!r}'
        else:
            before = c.digest()
            r2 = ok_action(c, name)
            if r2 is None:
                return
            if c.digest() != before or 'boot PAX 2-1 default, PAX 1-1 previous' not in r2[1]:
                why = f'the sync after the confirm was not in step: {r2[1].strip()!r}'
    row(name, not why, why or '1-1\'s confirm left the trial open; 2-1\'s dropped the word and the attempts file, '
        'and the next sync was in step')


def bt5_rollback():
    """BT5 rollback: `pax-boot rollback` (the kernel's first program once the attempts are spent) makes the previous
    kernel the default and the only kernel entry, without the word; logs why; and the next sync refuses the kernel that
    failed (trial-failed) while the root still holds it, then a newer kernel is offered again, under its own trial."""
    name = 'BT5 rollback'
    c = Case('BT5c')
    if ok_action(c, name) is None:
        return
    (c.root.path / 'var/log').mkdir(parents=True, exist_ok=True)
    c.commit('2-1')
    if ok_action(c, name) is None:
        return
    (c.root.path / 'var/lib/pax-boot/attempts').write_bytes(b'11100000')
    r = ok_action(c, name, 'rollback')
    if r is None:
        return
    ks = kernel_entries(c.conf())
    log = c.root.path / 'var/log/pax-boot.log'
    why = ''
    if [k[0] for k in ks] != ['PAX 1-1'] or 'pax.trial' in c.conf():
        why = f'after the rollback the entries are {[k[0] for k in ks]}, want PAX 1-1 alone, no trial word'
    elif not log.is_file() or 'did not reach the boot hooks in 3 attempts' not in log.read_text():
        why = f'the log says {log.read_text().strip() if log.is_file() else "nothing"!r}'
    elif (c.root.path / 'var/lib/pax-boot/attempts').exists():
        why = 'the attempts file is still there'
    else:
        ok, w = refused('BT5c', c, 'trial-failed: PAX 2-1')
        if not ok:
            why = 'the sync after the rollback: ' + w
        else:
            c.commit('3-1')
            r3 = ok_action(c, name)
            if r3 is None:
                return
            if 'boot PAX 3-1 default (trial), PAX 1-1 previous' not in r3[1].splitlines():
                why = f'a newer kernel after the rollback: {r3[1].strip()!r}'
    row(name, not why, why or 'PAX 1-1 alone and default again, the log names 2-1\'s three attempts; 2-1 refused '
        'by name; 3-1 offered under its own trial')


def bt5_status():
    """BT5 status-names-trial: `pax-boot status` names the kernel on trial and the attempts begun, `trial none` once
    it is confirmed, and after a rollback the kernel that failed."""
    name = 'BT5 status-names-trial'
    c = Case('BT5d')
    if ok_action(c, name) is None:
        return
    (c.root.path / 'var/log').mkdir(parents=True, exist_ok=True)
    s0 = ok_action(c, name, 'status')
    c.commit('2-1')
    if s0 is None or ok_action(c, name) is None:
        return
    s2 = sha(c.k['2-1'])[:16]
    s1 = ok_action(c, name, 'status')
    (c.root.path / 'var/lib/pax-boot/attempts').write_bytes(b'11000000')
    s3 = ok_action(c, name, 'status')
    if s1 is None or s3 is None:
        return
    why = ''
    if 'trial none' not in s0[1].splitlines():
        why = f'before any kernel change status said {s0[1].strip()!r}, want a line trial none'
    elif f'trial PAX 2-1 sha256 {s2}: 0 of 3 attempts begun' not in s1[1].splitlines():
        why = f'with 2-1 on trial status said {s1[1].strip()!r}'
    elif f'trial PAX 2-1 sha256 {s2}: 2 of 3 attempts begun' not in s3[1].splitlines():
        why = f'after two attempts status said {s3[1].strip()!r}'
    else:
        if ok_action(c, name, 'rollback') is None:
            return
        s4 = ok_action(c, name, 'status')
        if s4 is None:
            return
        lines = s4[1].splitlines()
        if 'trial none' not in lines or f'failed sha256 {s2}: rolled back' not in lines:
            why = f'after the rollback status said {s4[1].strip()!r}'
    row(name, not why, why or 'status said trial none, then 2-1 on trial with 0 and 2 of 3 attempts begun, then '
        'trial none and 2-1 rolled back')


# --- the boot rows ----------------------------------------------------------------------------------------------

OVMF_CODE = Path('/usr/share/OVMF/OVMF_CODE_4M.fd')
OVMF_VARS = Path('/usr/share/OVMF/OVMF_VARS_4M.fd')
KERNEL_LINE = re.compile(r'^kernel: \S+ sha256 ([0-9a-f]{64}), \d+ bytes$', re.M)
# A boot's own first line (kmain_console, once a boot). The identity line is not one a boot: the kernel prints it at
# its entry and again just before its first program (px87's repeat), so a boot that reaches init shows it twice
# (a take counted one panic at init as two attempts). Not anchored at its start: under UEFI, Limine's serial output
# ends without a newline, so the kernel's first line follows its last on the same line.
BOOT_LINE = re.compile(r'PAX: the console$', re.M)


class Machine:
    """One QEMU process booting one disk: its serial log, its monitor (tests/mpx6-bootlog.d's shape)."""

    def __init__(self, d, fw, img, typed=False, *, nbd=None):
        self.d = d
        self.serial, self.sock = d / 'serial.log', d / 'monitor.sock'
        self.wfd = None
        port = f'file:{self.serial}'
        if typed:
            # COM1 on two FIFOs (QEMU's pipe: BASE.in is the guest's input, BASE.out its output), the output
            # copied to serial.log as it comes (tests/mpx5-init.d's console).
            for n in ('com1.in', 'com1.out'):
                os.mkfifo(d / n, 0o600)
            self.rfd = os.open(d / 'com1.out', os.O_RDWR | os.O_NONBLOCK)
            self.wfd = os.open(d / 'com1.in', os.O_RDWR)
            port = f'pipe:{d / "com1"}'
            threading.Thread(target=self.pump, daemon=True).start()
        a = ['qemu-system-x86_64', '-machine', 'q35', '-m', '768', '-display', 'none', '-nic', 'none',
             '-serial', port, '-monitor', f'unix:{self.sock},server,nowait']
        if nbd is None:
            a += ['-drive', f'file={img},if=none,id=d0,format=raw', '-device', 'virtio-blk-pci,drive=d0']
        else:
            # The same volatile write cache and durable epochs as powercut.py.
            a += ['-blockdev', f'driver=nbd,node-name=n0,server.type=unix,server.path={nbd}',
                  '-blockdev', 'driver=raw,node-name=d0,file=n0',
                  '-device', 'virtio-blk-pci,drive=d0,write-cache=on,bootindex=0,serial=PX71-ROOT']
        if os.environ.get('PAX_TRIAL_TCG4') == '1':
            a += ['-accel', 'tcg', '-cpu', 'max', '-smp', '4']
        elif os.access('/dev/kvm', os.R_OK | os.W_OK):
            a += ['-enable-kvm', '-cpu', 'host']
        if fw == 'uefi':
            shutil.copy(OVMF_VARS, d / 'vars.fd')
            a += ['-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={OVMF_CODE}',
                  '-drive', f'if=pflash,format=raw,unit=1,file={d / "vars.fd"}']
        (d / 'qemu.args').write_text(' '.join(str(x) for x in a) + '\n')
        self.p = subprocess.Popen([str(x) for x in a], stdin=subprocess.DEVNULL,
                                  stdout=open(d / 'qemu.out', 'wb'), stderr=subprocess.STDOUT)

    def pump(self):
        with open(self.serial, 'ab') as log:
            while self.wfd is not None:
                try:
                    r, _, _ = select.select([self.rfd], [], [], 0.2)
                    data = os.read(self.rfd, 65536) if r else b''
                except BlockingIOError:
                    continue
                except (OSError, ValueError):
                    return
                if data:
                    log.write(data)
                    log.flush()

    def type(self, line):
        """A line typed on COM1, a byte every 20 ms, then carriage return."""
        time.sleep(0.3)
        for ch in line.encode() + b'\r':
            os.write(self.wfd, bytes([ch]))
            time.sleep(0.02)

    def text(self):
        if not self.serial.exists():
            return ''
        raw = self.serial.read_bytes().decode('latin-1')
        return re.sub(r'\x1b\[[0-9;?=]*[A-Za-z]', '', raw).replace('\r', '')

    def wait(self, pattern, timeout):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout and self.p.poll() is None:
            m = re.search(pattern, self.text(), re.M)
            if m:
                return m
            time.sleep(.2)
        return re.search(pattern, self.text(), re.M)

    def hmp(self, cmd):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(10)
        s.connect(str(self.sock))
        s.recv(4096)
        s.sendall(cmd.encode() + b'\n')
        time.sleep(.3)
        s.close()

    def quit(self):
        if self.p.poll() is None:
            try:
                self.hmp('quit')
                self.p.wait(timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                self.p.kill()
                self.p.wait()
        if self.wfd is not None:
            time.sleep(0.5)  # the pump's last read
            fds, self.wfd = (self.wfd, self.rfd), None
            for fd in fds:
                os.close(fd)
        (self.d / 'serial.txt').write_text(self.text())


def rescue_rows(d, fw, img, k1):
    """PBRK1 and PBRK2: the rescue entry booted, then its session driven on the serial port."""
    bd = d / 'PBRK'
    bd.mkdir()
    boot = d / 'PBRK.img'
    shutil.copy(img, boot)
    m = Machine(bd, fw, boot, typed=True)
    one = two = ''
    try:
        if m.wait(r'PAX rescue 1-1', 120) is None:
            one = 'Limine\'s menu (its PAX rescue 1-1 entry) never reached the serial port'
        else:
            for k in ('down', 'down', 'ret'):
                m.hmp(f'sendkey {k}')
            hit = m.wait(KERNEL_LINE.pattern, 240)
            if hit is None:
                one = 'no kernel identity line; the last lines: ' + ' | '.join(m.text().strip().splitlines()[-4:])
            elif hit.group(1) != sha(k1):
                one = f'the rescue entry booted sha256 {hit.group(1)[:16]}, the confirmed 1-1 is {sha(k1)[:16]}'
            elif m.wait(r'^exit halts the machine\.$', 120) is None:
                one = 'no banner: the last lines: ' + ' | '.join(m.text().strip().splitlines()[-4:])
            else:
                text = m.text()
                banner = text[text.find('PAX rescue 1-1: / is this archive'):]
                mounts = [x for x in banner.splitlines() if x.startswith('mount: ')]
                volumes = [x for x in mounts if len(x.split()) > 3 and x.split()[3] in ('ext2', 'ext3', 'ext4')]
                if 'nothing of a disk is mounted' not in banner.splitlines():
                    one = 'the banner does not say nothing of a disk is mounted'
                elif not mounts or volumes:
                    one = f'the banner\'s mounts: {volumes or "none printed"}'
        if one:
            two = 'PBRK1 did not reach the session'
        else:
            steps = (('pax-rescue mount', r'^pax-rescue: /dev/vda2 mounted read-write at /mnt/target'),
                     ('cat /mnt/target/etc/pm28-mark', r'^pm28 rescue mark$'),
                     ('pax-rescue umount', r'^pax-rescue: \S+ unmounted from /mnt/target$'),
                     ('pxg version', r'^paxage \S+'))
            for line, want in steps:
                m.type(line)
                if m.wait(want, 60) is None:
                    two = f'`{line}` never printed {want}; the last lines: ' + \
                        ' | '.join(m.text().strip().splitlines()[-3:])
                    break
            m.type('exit')
    finally:
        m.quit()
        boot.unlink()
    row(f'PBRK1 rescue-{fw}', not one, one or f'the rescue entry booted the confirmed 1-1 (sha256 {sha(k1)[:16]}) '
        f'with the archive as /: nothing of a disk mounted, no ext2/ext3/ext4 among the mounts, on {fw.upper()}')
    row(f'PBRK2 rescue-mount-{fw}', not two, two or f'pax-rescue mount put /dev/vda2 read-write at /mnt/target, '
        f'its mark read back, umount took it off, pxg ran: on {fw.upper()}')


def boot_rows(elf, limine, legs, cpio=None):
    k1 = elf.read_bytes()
    k2 = k1 + b'\0' * 4088 + b'pm28 2-1'
    efi, bios = (limine / 'BOOTX64.EFI').read_bytes(), (limine / 'limine-bios.sys').read_bytes()
    for fw in legs:
        d = WORK / f'PBK-{fw}'
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        img = d / 'disk.img'
        uuid = make_disk(d, img, f'pm28-PBK-{fw}', k1, efi, bios)
        must([limine / 'limine', 'bios-install', img, '3'])
        if cpio is not None:
            tree = d / 'root-tree'
            (tree / 'etc').mkdir(parents=True)
            (tree / 'etc/pm28-mark').write_text('pm28 rescue mark\n')
            must([DISKTOOLS / 'paxext2', '--from', tree, '--label', 'pax-root', '--seed', f'pm28-PBRK-{fw}',
                  '--offset', ROOT_START, ROOT_MIB * MIB, img])
        tools = d / 'tools'
        tools.mkdir()
        for t in ('paxgpt', 'paxfat'):
            shutil.copy(DISKTOOLS / t, tools / t)
        root = Root(d / 'root')
        root.commit('1-1', k1, efi, bios)
        if cpio is not None:
            root.rescue('1-1', cpio.read_bytes())
        root.install_pax_boot()
        cmdline = d / 'cmdline'
        cmdline.write_text(f'quiet root=PARTUUID={uuid} rootfstype=ext3 rw\n')
        r1 = boot_action(root, img, tools, cmdline)
        if r1 is not None and not r1[0]:
            r1 = boot_action(root, img, tools, cmdline, 'confirm')
        root.commit('2-1', k2, efi, bios)
        r2 = boot_action(root, img, tools, cmdline)
        if r1 is None or r2 is None or r1[0] or r2[0]:
            why = why_action(r1 if r1 is None or r1[0] else r2)
            row(f'PBK1 default-{fw}', False, why)
            row(f'PBK2 previous-{fw}', False, why)
            if cpio is not None:
                row(f'PBRK1 rescue-{fw}', False, why)
                row(f'PBRK2 rescue-mount-{fw}', False, why)
            continue
        for name, keys, want, label in ((f'PBK1 default-{fw}', [], k2, '2-1'),
                                        (f'PBK2 previous-{fw}', ['down', 'ret'], k1, '1-1')):
            bd = d / name.split()[0]
            bd.mkdir()
            boot = d / f'{bd.name}.img'
            shutil.copy(img, boot)
            m = Machine(bd, fw, boot)
            why = ''
            try:
                if keys:
                    # Limine's menu on the serial port names both entries; then a person's keys.
                    if m.wait(r'previous kernel', 120) is None:
                        why = 'Limine\'s menu (its previous-kernel entry) never reached the serial port'
                    else:
                        for k in keys:
                            m.hmp(f'sendkey {k}')
                if not why:
                    hit = m.wait(KERNEL_LINE.pattern, 240)
                    if hit is None:
                        tail = ' | '.join(m.text().strip().splitlines()[-4:])
                        why = f'no kernel identity line; the last lines: {tail}'
                    elif hit.group(1) != sha(want):
                        why = f'the kernel that booted has sha256 {hit.group(1)[:16]}, {label}\'s is {sha(want)[:16]}'
            finally:
                m.quit()
                boot.unlink()
            row(name, not why, why or f'PAX {label} booted (kernel sha256 {sha(want)[:16]}) from pax-boot\'s '
                f'{"default" if not keys else "previous-kernel"} entry on {fw.upper()}')
        if cpio is not None:
            rescue_rows(d, fw, img, k1)


# --- the counted trial (B4) ---------------------------------------------------------------------------------------

# The ext3 trial's root holds paxgpt, paxfat and pax-boot unstripped, both
# kernels, Limine and a 4 MiB journal. Built by wolf 0.2.48 each of those
# three programs is about 18.5 MB (15 MB by 0.2.35: the hosted runtime's
# debug sections grew), and 64 MiB no longer held them: paxext2 answered
# `full` for BT1 to BT4 and BT6. 96 MiB holds them with room to spare.
TRIAL_ROOT_MIB = 96
# The ext4 profile's journal always takes 16 MiB, so its root is larger.
EXT4_TRIAL_ROOT_MIB = 128
STATUS_LINE = re.compile(r'^pax-boot: partition at generation ', re.M)


def trial_disk(fw, tag, k1, k2, efi, bios, limine, word, run_list, profile='ext3'):
    """The counted trial's disk: 1-1 (k1) adopted, `word` put on the state's command line (the installer's entry must
    stay the installer's text, or the adoption refuses it as edited), then 2-1 (k2) synced, so both entries carry the
    word and 2-1 alone `pax.trial=3`; the root an ext3 or ext4 volume of the fixture with /bin/paxfat, /bin/paxgpt,
    /etc/pax-run `run_list` and /tmp. (directory, image) or the reason it could not be made."""
    d = WORK / f'{tag}-{fw}'
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    img = d / 'disk.img'
    root_mib = EXT4_TRIAL_ROOT_MIB if profile == 'ext4' else TRIAL_ROOT_MIB
    uuid = make_disk(d, img, f'pm28-{tag}-{fw}', k1, efi, bios, root_mib=root_mib, profile=profile)
    must([limine / 'limine', 'bios-install', img, '3'])
    tools = d / 'tools'
    tools.mkdir()
    for tl in ('paxgpt', 'paxfat'):
        shutil.copy(DISKTOOLS / tl, tools / tl)
    root = Root(d / 'root')
    root.commit('1-1', k1, efi, bios)
    root.install_pax_boot()
    cmdline = d / 'cmdline'
    cmdline.write_text(f'quiet root=PARTUUID={uuid} rootfstype={profile} rw\n')
    r1 = boot_action(root, img, tools, cmdline)
    state = root.path / 'var/lib/pax-boot/state'
    if r1 is None or r1[0] or not state.is_file():
        return 'adoption: ' + why_action(r1) if r1 is None or r1[0] else 'the adoption wrote no state'
    if word:
        lines = state.read_text().splitlines()
        state.write_text(''.join((x + word if x.startswith('cmdline ') else x) + '\n' for x in lines))
    root.commit('2-1', k2, efi, bios)
    r2 = boot_action(root, img, tools, cmdline)
    if r2 is None or r2[0]:
        return why_action(r2)
    conf = Esp(img).read('/boot/limine/limine.conf')
    if conf is None or (word and word.strip().encode() not in conf):
        return f'the sync wrote no{word} on the entries'
    for tl in ('paxgpt', 'paxfat'):
        root.put(f'bin/{tl}', (DISKTOOLS / tl).read_bytes(), 0o755)
    root.put('etc/pax-run', run_list.encode())
    # /tmp as an installed root has it (pax-boot's work files go there: TMPDIR or /tmp), a directory of the root
    # itself here, with no /etc/fstab to mount a tmpfs over it
    (root.path / 'tmp').mkdir(exist_ok=True)
    (root.path / 'tmp').chmod(0o1777)
    if profile == 'ext4' and conf.count(b'rootfstype=ext4 rw') != 2:
        return 'both the trial and fallback entries must name ext4'
    flags = ['--ext4-root', '--offset', 514 * MIB] if profile == 'ext4' else ['--journal', '1024', '--offset', ROOT_START]
    must([DISKTOOLS / 'paxext2', '--from', root.path, '--label', 'pax-root', '--seed', f'pm28-{tag}-{fw}',
          *flags, root_mib * MIB, img])
    return d, img


def since(m, at, pattern, timeout):
    """The first match of `pattern` in the serial text past offset `at`, waited for; None at the timeout."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout and m.p.poll() is None:
        hit = re.search(pattern, m.text()[at:], re.M)
        if hit:
            return hit
        time.sleep(.5)
    return re.search(pattern, m.text()[at:], re.M)


def tail(m, n=3):
    return ' | '.join(m.text().strip().splitlines()[-n:])


def boots(text):
    """The serial text cut at each boot's first line (BOOT_LINE): [(sha256, its boot's text)], the sha256 its first
    kernel identity line's, '' while that line has not come yet."""
    at = [b.start() for b in BOOT_LINE.finditer(text)]
    out = []
    for i, s in enumerate(at):
        seg = text[s:(at[i + 1] if i + 1 < len(at) else len(text))]
        k = KERNEL_LINE.search(seg)
        out.append((k.group(1) if k else '', seg))
    return out


def shas_of(text):
    """The kernels that booted, one sha256 a boot, in order."""
    return [s for s, _ in boots(text) if s]


def cmos_of(text):
    """`pax.cmosdump`'s 256 bytes in one boot's text, {offset: byte}."""
    cm = {}
    for r, rest in re.findall(r'^cmos: ([0-9a-f]{2}):((?: [0-9a-f]{2}){16})$', text, re.M):
        for i, v in enumerate(rest.split()):
            cm[int(r, 16) + i] = int(v, 16)
    return cm


RUN_STATUS = '/usr/lib/pax-boot/pax-boot status\n'
RESTARTED = 'panic: under pax.trial the machine restarts'
QUIET_AFTER_END = 15  # seconds a halted machine is watched for a restart (Limine's menu waits 5, a boot takes 2-3)
NOT_HALTED = '2-1\'s end did not stay halted: `halt`, then the trial\'s restart'


def stayed_halted(m, n):
    """After a `halt` line: True when, QUIET_AFTER_END seconds on, the serial text holds no trial restart and still
    `n` boots (a trial restarts the machine for a fault, never for the kernel's own end)."""
    time.sleep(QUIET_AFTER_END)
    text = m.text()
    return RESTARTED not in text and len(boots(text)) == n
RUN_HOOK = '/usr/lib/pax-boot/pax-boot boot\n/usr/lib/pax-boot/pax-boot status\n'
HALT = r'^halt$'
# The kernel's trial lines begin `trial: `; pax-boot status's own (`trial none`, `trial PAX V sha256 ...`) do not.


def trial_rows(k1_path, k2_path, limine, legs, v1_path=None, ext4=False, confirm_only=False):
    k1, test = k1_path.read_bytes(), k2_path.read_bytes()
    good = k1 + b'\0' * 4088 + b'pm28 2-1'
    v1 = v1_path.read_bytes() if v1_path is not None else None
    efi, bios = (limine / 'BOOTX64.EFI').read_bytes(), (limine / 'limine-bios.sys').read_bytes()
    for fw in legs:
        for f in ((bt2,) if confirm_only else (bt1, bt2) if ext4 else (bt1, bt2, bt3, bt4, bt6)):
            started = time.monotonic()
            try:
                f(fw, k1, test, good, v1, efi, bios, limine, **({"profile": "ext4"} if ext4 else {}))
            except Exception as e:  # a harness error is a red row by name, never a pass
                row(f'{f.__name__.upper()}-{fw}', False, f'harness: {type(e).__name__}: {e}')
            if os.environ.get('PAX_TRIAL_TCG4') == '1':
                say(f'tcg4 {f.__name__} {fw} {time.monotonic() - started:.3f}s')


def bt1(fw, k1, test, good, v1, efi, bios, limine, profile='ext3'):
    """BT1 trial-bound: 2-1 (the test build) panics at init; within three attempts the machine runs 1-1, the trial's
    CMOS count cleared by the rollback's boot."""
    label = 'BT1-ext4' if profile == 'ext4' else 'BT1'
    name = f'{label} trial-bound-{fw}'
    made = trial_disk(fw, label, k1, test, efi, bios, limine, ' pax.panicat=init pax.cmosdump', RUN_STATUS, profile)
    if isinstance(made, str):
        return row(name, False, made)
    d, img = made
    bd = d / 'run'
    bd.mkdir()
    m = Machine(bd, fw, img)
    try:
        why = watch_trial(m, k1, test)
    finally:
        m.quit()
    if not why:
        first = entry_fields(Esp(img).read('/boot/limine/limine.conf').decode(), 'PAX ')
        one = [b for s, b in boots(m.text()) if s == sha(k1)]
        cm = cmos_of(one[0]) if one else {}
        if first is None or first['title'] != 'PAX 1-1':
            why = f'1-1 ran, but the partition\'s default entry is {first and first["title"]}'
        elif (cm.get(0x76), cm.get(0x77)) != (0, 0):
            why = f'1-1 ran, but the trial\'s CMOS count stayed: 0x76-0x77 read {cm.get(0x76)} {cm.get(0x77)}, want 0 0'
    row(name, not why, why or f'2-1 panicked at init and the machine came back on 1-1 within three attempts, '
        f'its default entry PAX 1-1, the CMOS count cleared, on {fw.upper()}')


def bt2(fw, k1, test, good, v1, efi, bios, limine, profile='ext3'):
    """BT2 confirmed: a good 2-1 under the trial boots once, the kernel counts attempt 1 (CMOS and the disk), the
    boot hook confirms it, the word leaves the configuration and `pax-boot status` says trial none; its end halts and
    stays halted (the trial restarts a fault, never the kernel's own end)."""
    label = 'BT2-ext4' if profile == 'ext4' else 'BT2'
    name = f'{label} confirmed-{fw}'
    made = trial_disk(fw, label, k1, good, efi, bios, limine, '', RUN_HOOK, profile)
    if isinstance(made, str):
        return row(name, False, made)
    d, img = made
    bd = d / 'run'
    bd.mkdir()
    m = Machine(bd, fw, img)
    s2 = sha(good)
    try:
        end = since(m, 0, HALT, 300)
        halted = end is not None and stayed_halted(m, 1)
    finally:
        m.quit()
    text = m.text()
    got = boots(text)
    why = ''
    lines = text.splitlines()
    if end is None:
        why = f'2-1 never reached its end: {tail(m)}'
    elif not halted:
        why = NOT_HALTED
    elif [s for s, _ in got] != [s2]:
        why = f'the kernels that booted: {[s[:16] for s, _ in got]}, want 2-1 ({s2[:16]}) once'
    elif 'trial: boot 1 of 3 under pax.trial=3; CMOS 0x76-0x77 claimed' not in lines:
        why = 'the kernel counted no trial boot in CMOS (no `trial: boot 1 of 3` line)'
    elif 'trial: attempt 1 of 3' not in lines:
        why = 'the kernel counted no attempt in /var/lib/pax-boot/attempts (no `trial: attempt 1 of 3` line)'
    elif f'pax-boot: confirmed PAX 2-1 (sha256 {s2[:16]}); its trial ended' not in lines:
        why = 'the boot hook did not end the trial: ' + ' | '.join(x for x in lines if x.startswith('pax-boot'))
    elif 'trial none' not in lines:
        why = 'pax-boot status after the hook did not say trial none'
    else:
        conf = Esp(img).read('/boot/limine/limine.conf').decode()
        first = entry_fields(conf, 'PAX ')
        if first is None or first['title'] != 'PAX 2-1' or 'pax.trial' in conf:
            why = f'the configuration after the boot: default {first and first["title"]}, trial word ' \
                f'{"still there" if "pax.trial" in conf else "gone"}'
    row(name, not why, why or f'2-1 booted once under pax.trial=3, counted (CMOS boot 1, attempt 1), confirmed by '
        f'the boot hook; the word gone, PAX 2-1 the default, status trial none, its end halted, on {fw.upper()}')


def bt3(fw, k1, test, good, v1, efi, bios, limine):
    """BT3 early-panic: 2-1 (the test build) panics at devices, before its disk is readable: three CMOS-counted
    boots, then the fourth halts with one line naming the previous kernel's entry; Down and Enter boot 1-1, which
    clears the count past the bound."""
    name = f'BT3 early-panic-{fw}'
    made = trial_disk(fw, 'BT3', k1, test, efi, bios, limine, ' pax.panicat=devices pax.cmosdump', RUN_STATUS)
    if isinstance(made, str):
        return row(name, False, made)
    d, img = made
    bd = d / 'run'
    bd.mkdir()
    m = Machine(bd, fw, img)
    s1, s2 = sha(k1), sha(test)
    why = ''
    try:
        t0, quiet, seen = time.monotonic(), time.monotonic(), 0
        hit = None
        while time.monotonic() - t0 < 600 and m.p.poll() is None:
            text = m.text()
            hit = re.search(r'^trial: this kernel began (\d+) boots under pax\.trial=3 \(CMOS\) and none reached '
                            r'the boot hooks; halt: choose its "\(previous kernel\)" entry in the boot menu$', text, re.M)
            if hit:
                break
            n = len(shas_of(text))
            if n != seen:
                seen, quiet = n, time.monotonic()
            if n > 4:
                why = f'early-panic: 2-1 booted {n} times and never halted on its bound'
                break
            if text.count('testwords: pax.panicat=devices') >= 1 and time.monotonic() - quiet > 120:
                why = (f'early-panic: 2-1 panicked at devices on attempt {n} and the machine stopped there; no line '
                       f'named the previous kernel ({tail(m, 2)})')
                break
            time.sleep(2)
        if not why and hit is None:
            why = f'no verdict within 600 s: {tail(m)}'
        if not why:
            got = boots(m.text())
            panics = m.text().count('testwords: pax.panicat=devices')
            if [s for s, _ in got] != [s2] * 4 or panics != 3 or hit.group(1) != '4':
                why = f'before the halt: kernels {[s[:16] for s, _ in got]}, {panics} panics, the line says ' \
                    f'{hit.group(1)} boots; want 2-1 four times, three panics'
        if not why:
            at = len(m.text())
            m.hmp('system_reset')
            if since(m, at, r'previous kernel', 120) is None:
                why = 'after the halt and a reset, Limine\'s menu (its previous-kernel entry) never came'
            else:
                for k in ('down', 'ret'):
                    m.hmp(f'sendkey {k}')
                k = since(m, at, KERNEL_LINE.pattern, 240)
                if k is None or k.group(1) != s1:
                    why = f'Down and Enter booted {k.group(1)[:16] if k else "nothing"}, want 1-1 ({s1[:16]})'
                elif since(m, at, STATUS_LINE.pattern, 240) is None:
                    why = f'1-1 never reached its first program: {tail(m)}'
                else:
                    one = boots(m.text()[at:])
                    cm = cmos_of(one[0][1]) if one else {}
                    if (cm.get(0x76), cm.get(0x77)) != (0, 0):
                        why = f'1-1 left the count past the bound: 0x76-0x77 read {cm.get(0x76)} {cm.get(0x77)}, want 0 0'
    finally:
        m.quit()
    row(name, not why, why or f'2-1 panicked at devices three times, the fourth boot halted on one line naming '
        f'"(previous kernel)", and Down and Enter then booted 1-1 to its first program, the count cleared, on '
        f'{fw.upper()}')


def bt4(fw, k1, test, good, v1, efi, bios, limine):
    """BT4 marks-kept: a boot without pax.trial (1-1, the previous entry after a 1-1 to 2-1 sync, chosen by Down and
    Enter: its command line has no trial word) keeps px118's layout: the eight bytes PAX's (version 1, their
    checksum), the two below them untouched (zero on a cold QEMU), no trial line."""
    name = f'BT4 marks-kept-{fw}'
    made = trial_disk(fw, 'BT4', k1, good, efi, bios, limine, ' pax.cmosdump', RUN_STATUS)
    if isinstance(made, str):
        return row(name, False, made)
    d, img = made
    bd = d / 'run'
    bd.mkdir()
    m = Machine(bd, fw, img)
    end = None
    try:
        if m.wait(r'previous kernel', 120) is not None:
            for k in ('down', 'ret'):
                m.hmp(f'sendkey {k}')
            end = since(m, 0, HALT, 300)
    finally:
        m.quit()
    text = m.text()
    cm = cmos_of(text)
    why = ''
    eight = [cm.get(0x78 + i) for i in range(8)]
    if end is None:
        why = f'1-1 never reached its end (the menu, Down and Enter): {tail(m)}'
    elif shas_of(text) != [sha(k1)]:
        why = f'the kernels that booted: {[s[:16] for s in shas_of(text)]}, want 1-1 ({sha(k1)[:16]}) once'
    elif len(cm) != 256:
        why = f'{len(cm)} CMOS bytes dumped, not 256'
    elif re.search(r'^trial: ', text, re.M):
        why = 'a boot without pax.trial printed a kernel trial line'
    elif cm[0x76] or cm[0x77]:
        why = f'a boot without pax.trial wrote 0x76-0x77: {cm[0x76]:02x} {cm[0x77]:02x}'
    elif eight[:2] != [0x50, 0x58] or eight[6] != 1 or sum(eight) % 256:
        why = f'the eight bytes are {" ".join(f"{x:02x}" for x in eight)}, want P X, version 1, a good checksum'
    elif not re.search(r'^marks: boot \d+; .*; CMOS 0x78-0x7f claimed;', text, re.M):
        why = 'the marks line does not say CMOS 0x78-0x7f claimed'
    row(name, not why, why or f'a boot without pax.trial: the eight bytes claimed (P X, version 1, checksum good), '
        f'0x76-0x77 zero, no trial line, on {fw.upper()}')


def bt6(fw, k1, test, good, v1, efi, bios, limine):
    """BT6 v1-leaves-v2: 2-1 under the trial writes its two bytes (count 1); 1-1 then boots from the previous entry
    (a kernel of px118's version-1 layout when --v1 is given) and holds the eight without touching the two; the next
    2-1 boot reads its count back (boot 2)."""
    name = f'BT6 v1-leaves-v2-{fw}'
    old = v1 if v1 is not None else k1
    made = trial_disk(fw, 'BT6', old, good, efi, bios, limine, ' pax.cmosdump', RUN_STATUS)
    if isinstance(made, str):
        return row(name, False, made)
    d, img = made
    bd = d / 'run'
    bd.mkdir()
    m = Machine(bd, fw, img)
    s1, s2 = sha(old), sha(good)
    low = int(s2[14:16], 16)
    why = ''
    try:
        if since(m, 0, HALT, 300) is None:
            why = f'boot 1 (2-1) never reached its end: {tail(m)}'
        elif not stayed_halted(m, 1):
            why = NOT_HALTED
        else:
            at = len(m.text())
            m.hmp('system_reset')
            if since(m, at, r'previous kernel', 120) is None:
                why = 'after a reset, Limine\'s menu (its previous-kernel entry) never came'
            else:
                for k in ('down', 'ret'):
                    m.hmp(f'sendkey {k}')
                if since(m, at, HALT, 300) is None:
                    why = f'boot 2 (1-1) never reached its end: {tail(m)}'
                else:
                    at = len(m.text())
                    m.hmp('system_reset')
                    if since(m, at, HALT, 300) is None:
                        why = f'boot 3 (2-1) never reached its end: {tail(m)}'
                    elif not stayed_halted(m, 3):
                        why = NOT_HALTED
    finally:
        m.quit()
    got = boots(m.text())
    if not why and [s for s, _ in got] != [s2, s1, s2]:
        why = f'the kernels that booted: {[s[:16] for s, _ in got]}, want 2-1, 1-1, 2-1'
    if not why:
        (_, a), (_, b), (_, c) = got
        ca, cb, cc = cmos_of(a), cmos_of(b), cmos_of(c)
        if 'trial: boot 1 of 3 under pax.trial=3; CMOS 0x76-0x77 claimed' not in a.splitlines():
            why = '2-1 counted nothing in CMOS on its first boot (no `trial: boot 1 of 3 ... claimed` line)'
        elif (ca.get(0x76), ca.get(0x77)) != (0xe1, low):
            why = f'after 2-1\'s first boot 0x76-0x77 read {ca.get(0x76)} {ca.get(0x77)}, want e1 {low:02x}'
        elif not re.search(r'; CMOS 0x78-0x7f held;', b):
            why = '1-1 did not hold the eight bytes 2-1 left (its marks line does not say held)'
        elif (cb.get(0x76), cb.get(0x77)) != (0xe1, low):
            why = f'1-1 changed 0x76-0x77: {cb.get(0x76)} {cb.get(0x77)}, want e1 {low:02x}'
        elif re.search(r'^trial: ', b, re.M):
            why = '1-1, booted without the word, printed a kernel trial line'
        elif 'trial: boot 2 of 3 under pax.trial=3; CMOS 0x76-0x77 held' not in c.splitlines():
            why = '2-1\'s next boot did not read its count back (no `trial: boot 2 of 3 ... held` line)'
        elif (cc.get(0x76), cc.get(0x7e)) != (0xd2, 1):
            why = f'after 2-1\'s second boot 0x76 and 0x7e read {cc.get(0x76)} {cc.get(0x7e)}, want d2 01'
    kind = 'a kernel of the version-1 layout' if v1 is not None else 'this tree\'s kernel without the word'
    row(name, not why, why or f'2-1 wrote count 1 to 0x76-0x77; 1-1 ({kind}) held the eight and left the two; '
        f'2-1 read count 2 back, the eight still version 1, each end halted, on {fw.upper()}')


def watch_trial(m, k1, k2):
    """'' when 2-1 panicked at most three times and then 1-1 booted to its first program; else why not."""
    s1, s2 = sha(k1), sha(k2)
    t0 = time.monotonic()
    quiet_since, seen = time.monotonic(), 0
    while time.monotonic() - t0 < 900 and m.p.poll() is None:
        text = m.text()
        shas = shas_of(text)
        if len(shas) != seen:
            seen, quiet_since = len(shas), time.monotonic()
        tries = shas.index(s1) if s1 in shas else shas.count(s2)
        if tries > 3:
            return f'trial-bound: 2-1 booted {tries} times and the machine never came back on 1-1'
        if s1 in shas:
            after = text[text.rfind(f'sha256 {s1}'):]
            if STATUS_LINE.search(after):
                if shas.index(s1) == 0:
                    return 'trial-bound: 1-1 booted first: the trial kernel 2-1 was not the default'
                return ''
        if shas and text.count('testwords: pax.panicat=init') == 0 and time.monotonic() - quiet_since > 240:
            return 'the planted panic never fired: 2-1 did not reach init (' + ' | '.join(text.strip().splitlines()[-3:]) + ')'
        if text.count('testwords: pax.panicat=init') >= 1 and time.monotonic() - quiet_since > 120:
            return (f'trial-bound: 2-1 panicked at init on attempt {shas.count(s2)} and the machine stopped there; 1-1 '
                    'never booted (' + ' | '.join(text.strip().splitlines()[-2:]) + ')')
        time.sleep(2)
    return 'no verdict within 900 s: ' + ' | '.join(m.text().strip().splitlines()[-3:])


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    os.environ['SOURCE_DATE_EPOCH'] = '1700000000'
    say(f'pax-boot rows: program {SHIPPED if SHIPPED.is_file() else "absent at this head"}, on this host {ROWS}')
    if sys.argv[4:] == ['--state-record']:
        pb20()
        return int(bool(bad))
    if sys.argv[4:] == ['--profiles']:
        profile_rows()
        return int(bool(bad))
    if len(sys.argv) > 4 and sys.argv[4] in ('--trial', '--trial-ext4', '--trial-ext3-confirm'):
        legs, v1 = sys.argv[8:], None
        if len(legs) >= 2 and legs[0] == '--v1':
            legs, v1 = legs[2:], Path(legs[1]).resolve()
        try:
            trial_rows(Path(sys.argv[5]).resolve(), Path(sys.argv[6]).resolve(), Path(sys.argv[7]).resolve(), legs, v1,
                       sys.argv[4] == '--trial-ext4', sys.argv[4] == '--trial-ext3-confirm')
        except Exception as e:  # a harness error is a red row by name, never a pass
            row('BT', False, f'harness: {type(e).__name__}: {e}')
        (WORK / 'rows.txt').write_text(''.join(f'FAIL {b}\n' for b in bad) or 'every row held\n')
        say(f'PB-END {"fail " + str(len(bad)) if bad else "ok"}')
        return 1 if bad else 0
    if len(sys.argv) > 4 and sys.argv[4] == '--boot':
        legs, cpio = sys.argv[7:], None
        if len(legs) >= 2 and legs[0] == '--rescue':
            legs, cpio = legs[2:], Path(sys.argv[8]).resolve()
        try:
            boot_rows(Path(sys.argv[5]).resolve(), Path(sys.argv[6]).resolve(), legs, cpio)
        except Exception as e:  # a harness error is a red row by name, never a pass
            row('PBK', False, f'harness: {type(e).__name__}: {e}')
        (WORK / 'rows.txt').write_text(''.join(f'FAIL {b}\n' for b in bad) or 'every row held\n')
        say(f'PB-END {"fail " + str(len(bad)) if bad else "ok"}')
        return 1 if bad else 0
    for f in (profile_rows, pb0, pb1, pb2, pb3, pb4, pb5, pb6, pb7, pb8, pb9, pb10, pb11, pb12, pb13, pb14, pb15, pb16,
              pb17, pb18, pb19, pb20, pbm1, pbm2, pbm3, pbm4, pbm5, pbr1, pbr2, pbr3, pbr4, pbr5, pbr6, bt5_trial, bt5_confirm, bt5_rollback,
              bt5_status):
        try:
            f()
        except Exception as e:  # a harness error is a red row by name, never a pass
            row(f.__name__.upper(), False, f'harness: {type(e).__name__}: {e}')
    (WORK / 'rows.txt').write_text(''.join(f'FAIL {b}\n' for b in bad) or 'every row held\n')
    say(f'PB-END {"fail " + str(len(bad)) if bad else "ok"}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
