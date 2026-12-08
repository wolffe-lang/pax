#!/usr/bin/env python3
"""pax-boot's rows: the EFI partition kept at the root's kernel and Limine (tests/mpx6-install --only pax-boot).

    pax-boot.py PAX_BOOT WORK DISKTOOLS

PAX_BOOT is tools/mkpaxboot's program (a path that may not exist: then the root has no pax-boot package and its
boot action cannot run). DISKTOOLS holds paxgpt and paxfat (tools/mkdisktools'). The installed disk is an image
made here as pax-install makes one: paxgpt's three partitions, paxfat's ESP holding the installer's ext3 entry,
the kernel at /boot/pax, Limine's BOOTX64.EFI and limine-bios.sys. The root is a directory beside it, shaped as
paxage leaves a composed root after each commit: the kernel package's file at usr/lib/pax/kernel/VERSION/pax,
Limine's at usr/lib/limine/, paxage's `current` naming the generation. After each commit the rows run the boot
action paxage will run itself once it executes registered actions: the root's usr/lib/pax-boot/pax-boot sync
(here with `--root`, `--disk`, `--tool-dir` and `--cmdline`, the program's options for rows). The ESP is read back
by the reader below (FAT32 from Microsoft's specification of 30 August 2005, written for these rows), never by the
program under test.

Rows, each PASS or FAIL by name:
  PB0 paxfat-remove  paxfat's `remove` (pax-boot's way of taking a kernel off the ESP) of a long-name and a
                   short-name file: each gone, its long-name slots with it, its clusters free again, no lost
                   cluster; `free` the FAT's count; a directory and an absent name refused, the image unchanged
  PB2 two-entries  the root's kernel package 1-1 upgraded to 2-1 (generation 1 to 2), then the boot action: the
                   ESP's limine.conf names two kernel entries, PAX 2-1 the default at /boot/pax-2-1 and PAX 1-1
                   (previous kernel) at /boot/pax, each file the sha256 of its kernel; the action's line
                   `boot PAX 2-1 default, PAX 1-1 previous`

Exit 0 when every row held, 1 otherwise. WORK keeps rows.txt and each row's files.
"""
from pathlib import Path
import hashlib
import os
import shutil
import struct
import subprocess
import sys

PROG, WORK, DISKTOOLS = (Path(a).resolve() for a in sys.argv[1:4])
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


def config_text(uuid):
    """The installer's ext3 entry (user/install/prepare.lu's profile_config_text)."""
    return ('timeout: 5\nverbose: yes\nserial: yes\n\n/PAX ext3\n    protocol: limine\n'
            f'    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype=ext3 rw\n')


def fat(*args):
    return must([DISKTOOLS / 'paxfat', '--offset', ESP_START, *args])


def make_disk(d, img, seed, kernel, efi, bios):
    """The disk pax-install makes (user/install/execute.lu's actions), the root partition left empty: the rows'
    root is a directory (`--root`)."""
    last = (ROOT_START + ROOT_MIB * MIB) // 512 - 1
    with open(img, 'wb') as f:
        f.truncate(ROOT_START + ROOT_MIB * MIB + MIB)
    must([DISKTOOLS / 'paxgpt', '--seed', seed, img, '1:esp:4096:135167:esp', f'2:linux:135168:{last}:root',
          '3:bios:2048:4095:bios'])
    fat('--seed', seed, 'mkfs', img, ESP_BYTES)
    for p in ('/EFI', '/EFI/BOOT', '/boot', '/boot/limine'):
        fat('mkdir', img, p)
    dump = must([DISKTOOLS / 'paxgpt', '--dump', img]).stdout
    uuid = next(w.split('=', 1)[1].lower() for line in dump.splitlines() if line.startswith(f'{img}2 :')
                for w in (x.strip() for x in line.split(',')) if w.startswith('uuid='))
    for name, data in (('pax', kernel), ('limine-bios.sys', bios), ('limine.conf', config_text(uuid).encode()),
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
        if PROG.is_file():
            self.put('usr/lib/pax-boot/pax-boot', PROG.read_bytes(), 0o755)
        return self.program().is_file()

    def program(self):
        return self.path / 'usr/lib/pax-boot/pax-boot'


def boot_action(root, img, tools, cmdline, verb='sync'):
    """What paxage's registered boot action will run after a commit: (exit, stdout, stderr), or None when the root
    holds no pax-boot (paxage then ends 10, committed-pending-actions)."""
    prog = root.program()
    if not prog.is_file():
        return None
    r = run([prog, '--root', root.path, '--disk', img, '--tool-dir', tools, '--cmdline', cmdline, verb])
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
    return [e for e in limine_entries(text) if e[1].startswith('boot():/boot/pax') and e[0] != 'PAX rescue']


def esp_path(p):
    return p[len('boot():'):] if p.startswith('boot():') else p


# --- rows -----------------------------------------------------------------------------------------------------


class Case:
    """One installed disk and its root, generation 1 holding kernel 1-1."""

    def __init__(self, name, k1=None):
        self.d = WORK / name
        if self.d.exists():
            shutil.rmtree(self.d)
        self.d.mkdir(parents=True)
        self.tools = self.d / 'tools'
        self.tools.mkdir()
        for t in ('paxgpt', 'paxfat'):
            shutil.copy(DISKTOOLS / t, self.tools / t)
        self.img = self.d / 'disk.img'
        self.k = {'1-1': k1 or blob('kernel 1-1', 1 << 20), '2-1': blob('kernel 2-1', (1 << 20) + 4096),
                  '3-1': blob('kernel 3-1', (1 << 20) + 8192)}
        self.efi = blob('BOOTX64.EFI 1', 98304)
        self.bios = blob('limine-bios.sys 1', 65536)
        self.uuid = make_disk(self.d, self.img, f'pm28-{name}', self.k['1-1'], self.efi, self.bios)
        self.root = Root(self.d / 'root')
        self.root.commit('1-1', self.k['1-1'], self.efi, self.bios)
        self.root.install_pax_boot()
        self.cmdline = self.d / 'cmdline'
        self.cmdline.write_text(f'quiet root=PARTUUID={self.uuid} rootfstype=ext3 rw\n')

    def action(self, verb='sync'):
        return boot_action(self.root, self.img, self.tools, self.cmdline, verb)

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
    line = 'boot PAX 2-1 default, PAX 1-1 previous'
    if line not in r[1].splitlines():
        return row('PB2 two-entries', False, f'the action did not say `{line}`: {r[1].strip()[-300:]}')
    row('PB2 two-entries', True, 'PAX 2-1 default at /boot/pax-2-1, PAX 1-1 (previous kernel) at /boot/pax, '
        f'each file\'s sha256 its kernel\'s; {line}')


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    os.environ['SOURCE_DATE_EPOCH'] = '1700000000'
    say(f'pax-boot rows: program {PROG if PROG.is_file() else "absent at this head"}')
    for f in (pb0, pb2):
        try:
            f()
        except Exception as e:  # a harness error is a red row by name, never a pass
            row(f.__name__.upper(), False, f'harness: {type(e).__name__}: {e}')
    (WORK / 'rows.txt').write_text(''.join(f'FAIL {b}\n' for b in bad) or 'every row held\n')
    say(f'PB-END {"fail " + str(len(bad)) if bad else "ok"}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
