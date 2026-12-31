#!/usr/bin/env python3
"""whole.py REPO WORK KERNEL BINS: an upgrade is whole or not at all.

The program under test is the real `pax-install --upgrade`, run as the new image (an initramfs holding
it, the disk tools, a kernel and the new image's files) over an installed PAX disk, through the stick's
upgrade mount. The disk is behind flushdisk.py, which records every durable point and can refuse a write.

A state is judged as the machine would start it: when the EFI partition's configuration is the installer's,
the root (its journal replayed) is read as it lies; any other configuration is booted, from the disk's own
loader, and the root read after. Every judged path is then the old system's or the new one's, or the state
is mixed. BINS holds pax-install, pax-paxgpt, pax-paxfat, pax-whole-go and pax-whole-started.

Every row prints PASS or FAIL by name with what was seen; exit 1 when any row failed."""
import concurrent.futures
import hashlib
import os
import re
import runpy
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

repo, work, kernel, bins = (Path(a).resolve() for a in sys.argv[1:5])
FlushDisk = runpy.run_path(str(repo / 'tests/mpx6-install.d/flushdisk.py'))['FlushDisk']
install_manifest = runpy.run_path(str(repo / 'tools/install-manifest'))['manifest']
MODEL, SERIAL, SEED = 'PAXUPG', 'PAXUPG001', 'whole'
ESP_START, ROOT_START, MIB = 2097152, 69206016, 1 << 20
SAID_OLD = 'The upgrade did not happen. Every installed file is as it was.'
SAID_LATE = 'The upgrade is decided but not finished'
LIST = '/etc/pax-install/switch'
limine = next(Path(os.environ['PAX_CACHE']).glob('limine-*/limine')).parent
failed = []
# The program the images ship as pax-install, and in `ci` mode the durable points judged (a set, or None for all).
PROGRAM, SAMPLE = 'pax-install', None


def row(name, ok, why):
    print(f'{"PASS" if ok else "FAIL"} {name}: {why}'[:600], flush=True)
    if not ok:
        failed.append(name)


def run(*args, **kw):
    r = subprocess.run([str(a) for a in args], capture_output=True, **kw)
    if r.returncode:
        raise RuntimeError(f'{args[0]} exit {r.returncode}: {r.stderr.decode(errors="replace")[-400:]}')
    return r.stdout


def sparse(src, dst):
    run('cp', '--sparse=always', src, dst)
    return dst


def explain(serial, count=20):
    for path, n in ((serial, count), (Path(f'{serial}.qemu'), 5)):
        lines = path.read_text(errors='replace').splitlines() if path.exists() else []
        print(f'--- {path.name}: {len(lines)} lines, the last {min(n, len(lines))}:')
        for line in lines[-n:]:
            print(f'  | {line.rstrip()[:240]}')


# --- the two images -------------------------------------------------------------------------------------------
# A tree is {path: (kind, mode, uid, gid, bytes)}; kind 'd', 'f' or 'l'.

def f(data, mode=0o644, uid=0, gid=0):
    return ('f', mode, uid, gid, data.encode() if isinstance(data, str) else data)


def d(mode=0o755):
    return ('d', mode, 0, 0, b'')


def ln(target):
    return ('l', 0o777, 0, 0, target.encode())


def body(tag, path):
    return f'{tag} {path}\n' * 200


def trees(kinds, many=0):
    """The old and new images' files under test. `kinds`: a shipped file becomes a directory; `many`: that
    many more files to replace, for the measure."""
    old, new = {}, {}
    for top in ('/0', '/t', '/zz'):
        old[top] = new[top] = d()
    for p in ('/0/first', '/t/middle', '/zz/last', '/t/replaced'):
        old[p], new[p] = f(body('OLD', p)), f(body('NEW', p))
    old['/t/same'] = new['/t/same'] = f('the same\n')
    old['/t/link'], new['/t/link'] = ln('same'), ln('replaced')
    old['/t/to-link'], new['/t/to-link'] = f('a file\n'), ln('same')
    old['/t/to-file'], new['/t/to-file'] = ln('same'), f('a file now\n')
    old['/t/mode'], new['/t/mode'] = f('mode\n', 0o644), f('mode\n', 0o755)
    old['/t/owner'], new['/t/owner'] = f('owner\n'), f('owner\n', 0o644, 7, 7)
    old['/t/mine'], new['/t/mine'] = f(body('OLD', '/t/mine')), f(body('NEW', '/t/mine'))
    old['/t/dropped'] = f('dropped\n')
    old['/t/dropdir'], old['/t/dropdir/x'] = d(), f('x\n')
    new['/t/newdir'], new['/t/newdir/n'] = d(), f(body('NEW', '/t/newdir/n'))
    old['/t/was-dir'], old['/t/was-dir/y'], new['/t/was-dir'] = d(), f('y\n'), f('a file\n')
    if many:
        old['/t/many'] = new['/t/many'] = d()
        for i in range(many):
            old[f'/t/many/{i}'], new[f'/t/many/{i}'] = f(f'OLD {i}\n'), f(f'NEW {i}\n')
    if kinds:
        old['/t/to-dir'] = f('a file\n')
        new['/t/to-dir'], new['/t/to-dir/z'] = d(), f(body('NEW', '/t/to-dir/z'))
    return old, new


def expected(old, new):
    """(before, after) of every judged path: None where nothing is. /t/mine is the user's."""
    before, after = dict(old), {}
    before['/t/mine'] = f('the user wrote this\n')
    for p, row_ in new.items():
        after[p] = row_
    after['/t/mine'] = before['/t/mine']
    after['/t/mine.pax-new'] = new['/t/mine']
    # a directory is never replaced: kept, what it held removed, the new file beside it
    after['/t/was-dir'] = old['/t/was-dir']
    after['/t/was-dir.pax-new'] = new['/t/was-dir']
    for p in set(before) | set(after):
        before.setdefault(p, None)
        after.setdefault(p, None)
    return before, after


def put_tree(top, tree):
    for p in sorted(tree):
        kind, mode, uid, gid, data = tree[p]
        at = top / p[1:]
        at.parent.mkdir(parents=True, exist_ok=True)
        if kind == 'd':
            at.mkdir(exist_ok=True)
        elif kind == 'l':
            os.symlink(data.decode(), at)
        else:
            at.write_bytes(data)
        os.chown(at, uid, gid, follow_symlinks=False)
        if kind != 'l':
            os.chmod(at, mode)


def cpio(out, tree):
    args = []
    staging = out.parent / f'{out.stem}-files'
    shutil.rmtree(staging, ignore_errors=True)
    put_tree(staging, {p: r for p, r in tree.items() if r[0] == 'f'})
    for p, (kind, mode, uid, gid, data) in sorted(tree.items()):
        if kind == 'd':
            args.append(f'{p}/:{mode:o}:{uid}:{gid}')
        elif kind == 'l':
            args.append(f'{p}->{data.decode()}:{uid}:{gid}')
        else:
            args.append(f'{p}={staging / p[1:]}:{mode:o}:{uid}:{gid}')
    run(repo / 'tools/mkinitramfs', out, *args)
    return out


def programs():
    # The shipped program has no finisher: its images hold none.
    shipped = sys.argv[5:] in (['rerun'], ['bios-today'])
    return {name: (bins / src).read_bytes() for name, src in (
        ('/bin/pax-install', PROGRAM), ('/bin/paxgpt', 'paxgpt'), ('/bin/paxfat', 'paxfat'),
        ('/bin/go', 'pax-whole-go'), ('/bin/started', 'pax-whole-started'),
        ('/bin/pax-finish', 'pax-finish'), ('/bin/pax-finish-paxfat', 'pax-finish-paxfat'))
        if not (shipped and 'finish' in src)}


def config_text(uuid, profile):
    """The installer's menu, so an upgrade ends with the menu it began with: an ext3 or ext4 root's has two entries."""
    if profile != 'ext2':
        entry = f'    protocol: limine\n    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype={profile} rw'
        return (f'timeout: 5\ndefault_entry: 1\nverbose: yes\nserial: yes\n\n/PAX {profile}\n{entry}\n\n'
                f'/PAX package maintenance\n{entry} pax.maintenance=pxg\n')
    name = 'PAX ext2 developer preview'
    return (f'timeout: 5\nverbose: yes\nserial: yes\n\n/{name}\n    protocol: limine\n'
            f'    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype={profile} rw\n')


def config_single(uuid, profile):
    """The menu installers wrote for an ext3 or ext4 root before the package maintenance entry: every machine
    installed until then holds it."""
    return (f'timeout: 5\nverbose: yes\nserial: yes\n\n/PAX {profile}\n    protocol: limine\n'
            f'    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={uuid} rootfstype={profile} rw\n')


def settled(case, conf):
    """Whether the EFI partition's menu starts the installed system: the one installed, or the new image's."""
    return conf in (case.installed_conf, case.new_conf)


class Case:
    """One installed disk and one new image over it."""

    def __init__(self, name, profile='ext3', kinds=False, armed=False, root_mib=128, many=0, old_loader=False, old_menu=False):
        self.name, self.profile, self.armed = name, profile, armed
        self.top = work / name
        shutil.rmtree(self.top, ignore_errors=True)
        self.top.mkdir(parents=True)
        old, new = trees(kinds, many)
        self.before, self.after = expected(old, new)
        bios, efi = (limine / 'limine-bios.sys').read_bytes(), (limine / 'BOOTX64.EFI').read_bytes()
        # `old_loader`: the installed system boots with an earlier Limine, so the upgrade rewrites the loader, the
        # BIOS boot sectors included.
        loader = Path(os.environ['PAX_OLD_LIMINE']) if old_loader else limine
        was_bios, was_efi = (loader / 'limine-bios.sys').read_bytes(), (loader / 'BOOTX64.EFI').read_bytes()
        boot = {'/boot': d(), '/boot/limine': d(), '/boot/EFI': d(), '/boot/EFI/BOOT': d(),
                '/boot/limine/limine-bios.sys': f(bios), '/boot/EFI/BOOT/BOOTX64.EFI': f(efi)}
        base = {p: d() for p in ('/bin', '/etc', '/dev', '/proc', '/sys', '/mnt', '/usr', '/var')}
        base['/tmp'] = d(0o1777)
        passwd, group = 'root:x:0:0:root:/root:/bin/sh\n', 'root:x:0:\n'
        base.update({'/etc/passwd': f(passwd), '/etc/group': f(group), '/bin/started': f(programs()['/bin/started'], 0o755)})
        # The installed disk.
        self.image = self.top / 'base.img'
        uuid = self.make_disk(root_mib)
        conf = config_single(uuid, profile) if old_menu else config_text(uuid, profile)
        fstab = f'PARTUUID={uuid} / {profile} rw 0 1\ntmpfs /tmp tmpfs nosuid,nodev 0 0\n'
        self.installed_conf = conf.encode()
        self.new_conf = config_text(uuid, profile).encode()
        old_release, new_release = 'release old\nkernel oldcommit -\n', 'release new\nkernel newcommit -\n'
        old_kernel = kernel.read_bytes() + b'the old image'
        installed = dict(base)
        installed.update(boot)
        installed.update({'/boot/limine/limine-bios.sys': f(was_bios), '/boot/EFI/BOOT/BOOTX64.EFI': f(was_efi)})
        installed.update(old)
        installed.update({'/boot/pax': f(old_kernel), '/boot/limine/limine.conf': f(conf), '/etc/fstab': f(fstab),
                          '/etc/pax-run': f('/bin/started\n'), '/etc/pax-release': f(old_release)})
        old_cpio = cpio(self.top / 'old.cpio', installed)
        manifest = install_manifest(old_cpio.read_bytes(), old_kernel, 'pax-install, a fresh install')
        if old_menu:
            # A real installed system's record holds the digest of the menu its installer wrote.
            manifest = ''.join(
                f'g 0644 0 0 {len(conf)} {hashlib.sha256(conf.encode()).hexdigest()} /boot/limine/limine.conf\n'
                if line.startswith('g ') and line.endswith(' /boot/limine/limine.conf') else line + '\n'
                for line in manifest.splitlines())
            self.before['/boot/limine/limine.conf'] = f(conf)
            self.after['/boot/limine/limine.conf'] = f(self.new_conf)
        installed['/t/mine'] = self.before['/t/mine']
        installed.update({'/etc/pax-install': d(), '/etc/pax-install/manifest': f(manifest),
                          '/etc/shadow': f('root:!:1:0:99999:7:::\n', 0o600)})
        self.fill_root(installed, root_mib)
        for dst, data in (('/boot/pax', old_kernel), ('/boot/limine/limine.conf', conf.encode()),
                          ('/boot/limine/limine-bios.sys', was_bios), ('/EFI/BOOT/BOOTX64.EFI', was_efi)):
            (self.top / 'esp-file').write_bytes(data)
            run(bins / 'paxfat', '--offset', ESP_START, 'copy', self.image, self.top / 'esp-file', dst)
        run(loader / 'limine', 'bios-install', self.image, '3')
        # The new image, as the stick's initramfs.
        image = dict(base)
        image.update(boot)
        image.update(new)
        for p, data in programs().items():
            image[p] = f(data, 0o755)
        if old_loader:
            image['/bin/limine'] = f((bins / 'limine').read_bytes(), 0o755)
        image.update({'/boot/pax': f(kernel.read_bytes()), '/etc/pax-release': f(new_release),
                      '/etc/pax-run': f('/bin/go\n')})
        argv = ['/bin/pax-install', '--upgrade']
        if armed:
            record = ('pax-upgrade armed v1\nsha256 {s}\nsize 1\nrelease {r}\npartuuid {u}\ndisk /dev/sda\n'
                      'model {m}\nserial {n}\nfrom oldcommit\nto newcommit\nbuilt -\nat 1\n').format(
                s='0' * 64, r=hashlib.sha256(new_release.encode()).hexdigest(), u=uuid, m=MODEL, n=SERIAL)
            image['/etc/armed'] = f(record, 0o600)
            argv += ['--armed', '/etc/armed']
        else:
            image['/etc/targets-list'] = f(f'model={MODEL} serial={SERIAL}\n')
            argv += ['--allow-list', '/etc/targets-list', '--seed', SEED, '--confirm',
                     f'UPGRADE /dev/sda {MODEL} {SERIAL} {SEED}']
        image['/etc/go'] = f('\n'.join(argv) + '\n')
        stick = dict(image)
        if armed:
            stick.pop('/etc/armed')
            stick['/etc/targets-list'] = f(f'model={MODEL} serial={SERIAL}\n')
            stick['/etc/go'] = f('\n'.join(['/bin/pax-install', '--upgrade', '--allow-list', '/etc/targets-list', '--seed',
                                           SEED, '--confirm', f'UPGRADE /dev/sda {MODEL} {SERIAL} {SEED}']) + '\n')
        # Every path the image brings that the old system lacked is judged too.
        for p in [p for p in ('/bin/pax-install', '/bin/paxgpt', '/bin/paxfat', '/bin/go', '/boot/pax', '/etc/pax-release',
                              '/bin/pax-finish', '/bin/pax-finish-paxfat') if p in image]:
            self.before[p] = installed.get(p)
            self.after[p] = image[p]
        if old_loader:
            for p in ('/bin/limine', '/boot/limine/limine-bios.sys', '/boot/EFI/BOOT/BOOTX64.EFI'):
                self.before[p], self.after[p] = installed.get(p), image[p]
        self.iso = self.make_iso(cpio(self.top / 'new.cpio', image))
        self.stick_iso = self.iso
        if armed:
            self.stick_iso = self.make_iso(cpio(self.top / 'stick.cpio', stick), 'again')

    def make_disk(self, root_mib):
        first, last = ROOT_START // 512, (ROOT_START + root_mib * MIB) // 512 - 1
        with open(self.image, 'wb') as out:
            out.truncate(ROOT_START + root_mib * MIB + MIB)
        run(bins / 'paxgpt', '--seed', self.name, self.image, f'1:esp:4096:{first - 1}:esp',
            f'2:linux:{first}:{last}:root', '3:bios:2048:4095:bios')
        run(bins / 'paxfat', '--offset', ESP_START, '--seed', self.name, 'mkfs', self.image, ROOT_START - ESP_START)
        for p in ('/boot', '/boot/limine', '/EFI', '/EFI/BOOT'):
            run(bins / 'paxfat', '--offset', ESP_START, 'mkdir', self.image, p)
        dump = run(bins / 'paxgpt', '--dump', self.image).decode()
        return next(w.strip().split('=', 1)[1].lower() for line in dump.splitlines()
                    if line.startswith(f'{self.image}2 :') for w in line.split(',') if w.strip().startswith('uuid='))

    def fill_root(self, tree, root_mib):
        top = self.top / 'root'
        put_tree(top, tree)
        features = 'none,filetype,sparse_super,large_file' + {'ext2': '', 'ext3': ',has_journal',
                                                             'ext4': ',has_journal,extent'}[self.profile]
        journal = ['-J', 'size=16'] if self.profile != 'ext2' else []
        run('mke2fs', '-q', '-F', '-t', self.profile, '-O', features, '-b', '4096', '-L', 'pax-root', *journal,
            '-d', top, '-E', f'offset={ROOT_START}', self.image, root_mib * 256)

    def make_iso(self, initramfs, name='stick'):
        top, iso = self.top / f'iso-{name}', self.top / f'{name}.iso'
        for p in ('boot/limine', 'EFI/BOOT', 'pax'):
            (top / p).mkdir(parents=True)
        shutil.copy(initramfs, top / 'boot/initramfs.cpio')
        shutil.copy(kernel, top / 'boot/pax')
        (top / 'pax/install-targets').write_text(f'model={MODEL} serial={SERIAL}\n')
        (top / 'boot/limine/limine.conf').write_text(
            'timeout: 0\nquiet: yes\n\n/PAX upgrade\n    protocol: limine\n    path: boot():/boot/pax\n'
            '    cmdline: quiet pax.upgrade\n    module_path: boot():/boot/initramfs.cpio\n'
            '    module_path: boot():/pax/install-targets\n')
        for name in ('limine-bios.sys', 'limine-bios-cd.bin', 'limine-uefi-cd.bin'):
            shutil.copy(limine / name, top / 'boot/limine' / name)
        shutil.copy(limine / 'BOOTX64.EFI', top / 'EFI/BOOT/BOOTX64.EFI')
        run('xorriso', '-as', 'mkisofs', '-R', '-r', '-J', '-b', 'boot/limine/limine-bios-cd.bin', '-no-emul-boot',
            '-boot-load-size', '4', '-boot-info-table', '--efi-boot', 'boot/limine/limine-uefi-cd.bin',
            '-efi-boot-part', '--efi-boot-image', '--protective-msdos-label', top, '-o', iso)
        run(limine / 'limine', 'bios-install', iso)
        return iso


# --- the machine ----------------------------------------------------------------------------------------------

def boot(image, serial, iso=None, refuse=b'', timeout=90, keys=None, refuse_at=0, seen=None, menu_keys=None):
    """One boot until the kernel halts, the upgrade ends, or the finisher asks. Returns (serial text, epochs)."""
    sock = serial.with_suffix('.sock')
    disk = FlushDisk(image, sock)
    disk.refuse = refuse
    disk.refuse_at = refuse_at
    disk.start()
    args = ['qemu-system-x86_64', '-machine', 'q35', '-cpu', 'max', '-m', '1G', '-accel', 'kvm', '-nographic',
            '-monitor', 'none', '-parallel', 'none', '-nic', 'none', '-no-reboot',
            '-blockdev', f'driver=nbd,node-name=d0,server.type=unix,server.path={sock}',
            '-device', f'ide-hd,bus=ide.1,drive=d0,model={MODEL},serial={SERIAL}' + (',bootindex=0' if not iso else '')]
    if iso:
        args += ['-drive', f'file={iso},format=raw,media=cdrom,readonly=on', '-boot', 'd']
    serial.write_bytes(b'')
    if FIRMWARE == 'uefi':
        code, variables = os.environ['PAX_OVMF_CODE'], serial.with_suffix('.vars')
        shutil.copy(os.environ['PAX_OVMF_VARS'], variables)
        args += ['-drive', f'if=pflash,format=raw,unit=0,readonly=on,file={code}',
                 '-drive', f'if=pflash,format=raw,unit=1,file={variables}']
    fifo = None
    if keys is None and menu_keys is None:
        args += ['-serial', f'file:{serial}']
    else:
        fifo = serial.with_suffix('.in')
        fifo.unlink(missing_ok=True)
        os.mkfifo(fifo)
        args += ['-chardev', f'file,id=com1,path={serial},input-path={fifo}', '-serial', 'chardev:com1']
    with open(f'{serial}.qemu', 'wb') as err:
        child = subprocess.Popen(args, stdout=err, stderr=err, stdin=subprocess.DEVNULL)
    writer = os.open(fifo, os.O_RDWR) if fifo else None
    began, sent, text = time.time(), False, ''
    end, stamps = began + timeout, []
    while child.poll() is None and time.time() < end:
        grown = serial.read_bytes().decode(errors='replace')
        if len(grown) > len(text):
            stamps.append((time.time() - began, grown[len(text):]))
        text = grown
        if re.search(r'(^|\n)halt\r?\n|PANIC |Type poweroff to shut down', text):
            break
        if menu_keys and not sent and 'package maintenance' in text:
            time.sleep(0.5)
            for key in menu_keys:
                os.write(writer, key.encode())
                time.sleep(0.2)
            sent = True
        if 'try again' in text.lower() and 'power off' in text.lower():
            if keys and not sent:
                os.write(writer, keys.encode())
                sent = True
            elif not keys:
                break
        time.sleep(0.05)
    time.sleep(0.3)
    boot.ended_by_itself = child.poll() is not None
    if child.poll() is None:
        child.send_signal(signal.SIGKILL)  # our own child
    child.wait()
    if writer is not None:
        os.close(writer)
    disk.join(10)
    if seen is not None:
        seen.update(writes=disk.asked, refused=disk.refused, stamps=stamps, took=time.time() - began, marks=disk.marks)
    if disk.error:
        raise RuntimeError(f'the disk server: {disk.error}')
    return serial.read_bytes().decode(errors='replace'), disk.epochs


def apply_epoch(image, epoch):
    with open(image, 'r+b') as out:
        for sector, data in epoch:
            out.seek(sector * 512)
            out.write(data)


def esp_conf(image):
    r = subprocess.run([str(bins / 'paxfat'), '--offset', str(ESP_START), 'cat', str(image),
                        '/boot/limine/limine.conf'], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def read_root(image):
    """The root as a tree, from a copy whose journal e2fsck has replayed."""
    copy = sparse(image, work / f'read-{threading.get_ident()}.img')
    part = f'{copy}?offset={ROOT_START}'
    subprocess.run(['e2fsck', '-fy', part], capture_output=True)
    top = out = work / f'read-tree-{threading.get_ident()}'
    shutil.rmtree(top, ignore_errors=True)
    top.mkdir()
    run('debugfs', '-R', f'rdump / {out}', part)
    if not (out / 'etc').is_dir():
        out = next(x for x in out.iterdir() if (x / 'etc').is_dir())
    tree = {}
    for at in sorted(out.rglob('*')):
        p = '/' + at.relative_to(out).as_posix()
        st = at.lstat()
        if stat.S_ISLNK(st.st_mode):
            tree[p] = ('l', 0o777, st.st_uid, st.st_gid, os.readlink(at).encode())
        elif stat.S_ISDIR(st.st_mode):
            tree[p] = ('d', stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid, b'')
        else:
            tree[p] = ('f', stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid, at.read_bytes())
    # it holds the root's closed lost+found: not left under build/
    shutil.rmtree(top)
    return tree


def classify(case, tree):
    """'old', 'new' or 'mixed (...)' over the judged paths."""
    not_old = [p for p in sorted(case.before) if tree.get(p) != case.before[p]]
    not_new = [p for p in sorted(case.after) if tree.get(p) != case.after[p]]
    if not not_old:
        return 'old'
    if not not_new:
        return 'new'
    return f'mixed ({len(not_old)} paths not old, e.g. {not_old[:2]}; {len(not_new)} not new, e.g. {not_new[:2]})'


# What e2fsck says of a root that no cut or failed write may leave. What a cut does leave on an ext2 root (blocks
# and inodes held that nothing names, counts above the names there are, the totals) is not among them.
DAMAGE = re.compile(r'has deleted/unused inode|[Mm]ultiply-claimed|[Ii]llegal |has an invalid|invalid inode number|'
                    r'Inode bitmap differences:[^\n]*\+|Block bitmap differences:[^\n]*\+|'
                    r'is a link to directory')


def unsound(case, image):
    """The root as it lies, its journal replayed and nothing else mended: '' or the first damage e2fsck names."""
    copy = sparse(image, work / f'sound-{threading.get_ident()}.img')
    part = f'{copy}?offset={ROOT_START}'
    if case.profile != 'ext2':
        subprocess.run(['e2fsck', '-y', '-E', 'journal_only', part], capture_output=True)
    r = subprocess.run(['e2fsck', '-fn', part], capture_output=True)
    copy.unlink()
    said = r.stdout.decode(errors='replace')
    if r.returncode >= 8:
        return f'e2fsck exit {r.returncode}'
    lines = said.splitlines()
    for k, line in enumerate(lines):
        if DAMAGE.search(line):
            return line.strip()[:160]
        low = re.search(r'ref count is (\d+), should be (\d+)', line)
        if low and int(low.group(1)) < int(low.group(2)):
            return line.strip()[:160]
    return ''


def judged(case, image):
    """'old', 'new', 'mixed (...)', or 'damaged (...)' where the root is so only once e2fsck has mended it."""
    why = unsound(case, image)
    return f'damaged ({why})' if why else classify(case, read_root(image))


def start_of(case, image, label):
    """What a power-on finds: (class, switching, entries of the configuration, the boot's serial or ''). A boot
    that does not finish the upgrade it was started for is 'stuck', whatever a mended root would hold."""
    conf = esp_conf(image)
    if settled(case, conf):
        return judged(case, image), False, 1, ''
    entries = len(re.findall(rb'(?m)^/', conf or b''))
    started = sparse(image, work / f'start-{threading.get_ident()}.img')
    text, epochs = boot(started, case.top / f'{label}.serial')
    for e in epochs:
        apply_epoch(started, e)
    if not settled(case, esp_conf(started)):
        said = [line.strip() for line in text.splitlines() if 'decided but not finished' in line]
        return f'stuck ({said[-1][:160] if said else "no word of why"})', True, entries, text
    return judged(case, started), True, entries, text


def upgrade(case, label, refuse=b'', refuse_at=0, seen=None):
    """The upgrade run once on a fresh copy: (serial, epochs, the image as the run left it)."""
    image = sparse(case.image, case.top / f'{label}.img')
    text, epochs = boot(image, case.top / f'{label}.serial', iso=case.iso, refuse=refuse, timeout=200,
                        refuse_at=refuse_at, seen=seen)
    for e in epochs:
        apply_epoch(image, e)
    return text, epochs, image


def spread(points, most=24):
    """The points to boot when there are too many: the first four (the switch of the boot entry and what
    follows it, the first rename among them), the last three, and the rest evenly."""
    if len(points) <= most:
        return set(points)
    step = max(1, len(points) // (most - 7))
    return set(points[:4]) | set(points[-3:]) | set(points[4:-3:step])


def part_two(image):
    """One FAT of the EFI partition ahead of the other by one chain, as a cut between a sector's two writes."""
    with open(image, 'r+b') as f:
        f.seek(ESP_START)
        head = f.read(512)
        reserved, size = int.from_bytes(head[14:16], 'little'), int.from_bytes(head[36:40], 'little')
        cluster = min(size * 128 - 8, 100000)
        f.seek(ESP_START + (reserved + size) * 512 + cluster * 4)
        f.write((0x0fffffff).to_bytes(4, 'little'))


def torn_rows(case, epochs):
    """A cut that lands only some of a durable point's writes to the EFI partition: its first half, then
    its second."""
    image = sparse(case.image, case.top / 'torn-walk.img')
    tried, mixed, unreadable = 0, [], []
    # Only a durable point with two writes of the EFI partition can be torn. A sample is taken from those, not from
    # all the points: a sample of all of them can hold none.
    can = [k for k, epoch in enumerate(epochs, 1) if len([x for x in epoch if 4096 <= x[0] < ROOT_START // 512]) >= 2]
    if SAMPLE is not None and can:
        can = sorted({can[i * len(can) // 4] for i in range(4)} | {can[-1]})
    for k, epoch in enumerate(epochs, 1):
        esp = [x for x in epoch if 4096 <= x[0] < ROOT_START // 512]
        if k in can:
            for label, part in (('first', esp[:len(esp) // 2]), ('second', esp[len(esp) // 2:])):
                torn = sparse(image, case.top / f'torn-{k}-{label}.img')
                apply_epoch(torn, part)
                tried += 1
                if esp_conf(torn) is None:
                    unreadable.append(f'{k}-{label}')
                cls = start_of(case, torn, f'torn-{k}-{label}')[0].split()[0]
                if cls not in ('old', 'new'):
                    mixed.append((f'{k}-{label}', cls))
                torn.unlink()
        apply_epoch(image, epoch)
    row(f'{case.name}-torn', tried > 0 and not mixed, f'{tried} torn writes of the EFI partition; not old or new: {mixed[:5]}')
    row(f'{case.name}-torn-readable', not unreadable, f'the tool cannot read the EFI partition after: {unreadable[:5]}')


def cut_rows(case, epochs):
    """Every durable point of the upgrade as a power cut."""
    # Every point is judged where the installer's configuration stands (the root is read, no boot). A point
    # that starts something else must be booted: all of them when few, else a spread.
    image = sparse(case.image, case.top / 'cut.img')
    finishing, unreadable = [], []
    for k, epoch in enumerate(epochs, 1):
        apply_epoch(image, epoch)
        conf = esp_conf(image)
        if conf is None:
            unreadable.append(k)
            on = sparse(image, case.top / f'unreadable-{k}.img')
            text, _e = boot(on, case.top / f'unreadable-{k}.serial')
            said = subprocess.run([str(bins / 'paxfat'), '--offset', str(ESP_START), 'ls', str(image)], capture_output=True)
            print(f'R {case.name} point {k}: the tool says {said.stderr.decode(errors="replace").strip()!r}; a power-on there: '
                  f'{did(text)}; the root {classify(case, read_root(on)).split()[0]}')
        elif not settled(case, conf):
            finishing.append(k)
    chosen = spread(finishing)
    judged = None if SAMPLE is None else SAMPLE(len(epochs)) | set(finishing[:2])
    image = sparse(case.image, case.top / 'cut.img')
    seen, mixed, switching, wide_menu = [], [], [], []
    began = time.time()
    for k, epoch in enumerate(epochs, 1):
        apply_epoch(image, epoch)
        if k in finishing:
            switching.append(k)
            if len(re.findall(rb'(?m)^/', esp_conf(image) or b'')) != 1:
                wide_menu.append(k)
            if k not in chosen:
                continue
        if judged is not None and k not in judged:
            continue
        cls = start_of(case, image, f'cut-{k}')[0]
        seen.append(cls.split()[0])
        if cls.split()[0] not in ('old', 'new'):
            mixed.append((k, cls))
    counts = {c: seen.count(c) for c in ('old', 'new', 'mixed', 'damaged', 'stuck')}
    row(f'{case.name}-cut', not mixed and bool(seen) and seen[-1] == 'new',
        f'{len(seen)} of {len(epochs)} durable points tried in {time.time() - began:.0f} s: {counts}; first mixed: {mixed[:1]}')
    row(f'{case.name}-readable', not unreadable, f'the tool cannot read the EFI partition after points {unreadable[:5]}')
    row(f'{case.name}-menu', bool(switching) and not wide_menu,
        f'{len(switching)} points start the finisher; with another choice in the menu: {wide_menu[:5]}')
    return switching


def planted():
    """The control of the `ci` rows: an upgrade that puts one new file in place before its decision must be seen
    mixed at a cut. A run that does not see it could not see a broken upgrade either."""
    global PROGRAM
    PROGRAM = 'pax-install-plant'
    try:
        case = Case('plant')
        _text, epochs, _image = upgrade(case, 'run')
        image = sparse(case.image, case.top / 'walk.img')
        decided = 0
        for k, epoch in enumerate(epochs, 1):
            apply_epoch(image, epoch)
            if esp_conf(image) != case.installed_conf:
                decided = k
                break
        image = sparse(case.image, case.top / 'cut.img')
        mixed = []
        for k, epoch in enumerate(epochs[:max(0, decided - 1)], 1):
            apply_epoch(image, epoch)
            if k >= decided - 6 and classify(case, read_root(image)).startswith('mixed'):
                mixed.append(k)
        row('C-plant', bool(mixed), f'one file put in place before the decision (point {decided}): mixed after points {mixed[:3]}')
    except Exception:
        traceback.print_exc()
        row('C-plant', False, 'the harness failed; the trace is above')
    finally:
        PROGRAM = 'pax-install'


def entries_of(conf):
    return len(re.findall(rb'(?m)^/', conf or b''))


def after_menu(case, epochs):
    """The menu a one-entry machine ends with, and each of its entries started from the disk."""
    image = sparse(case.image, case.top / 'after.img')
    for epoch in epochs:
        apply_epoch(image, epoch)
    esp, root = esp_conf(image), read_root(image).get('/boot/limine/limine.conf')
    ok = esp == case.new_conf and bool(root) and root[4] == case.new_conf and entries_of(case.installed_conf) == 1
    row(f'{case.name}-menu-after', ok, f'entries before {entries_of(case.installed_conf)}, on the EFI partition after '
        f'{entries_of(esp)}, in the root {entries_of(root[4] if root else b"")}; the new image\'s menu on both: {ok}')
    said = []
    for label, keys in (('default', None), ('second', ['\x1b[B', '\r'])):
        copy = sparse(image, case.top / f'entry-{label}.img')
        text, _e = boot(copy, case.top / f'entry-{label}.serial', menu_keys=keys)
        lines = [x.strip() for x in text.splitlines() if x.strip().startswith('cmdline:')]
        said.append(('STARTED installed system' in text, lines[-1] if lines else ''))
    ok = (all(started for started, _l in said) and 'pax.maintenance' not in said[0][1] and said[0][1] != ''
          and 'pax.maintenance=pxg' in said[1][1])
    row(f'{case.name}-entries', ok, f'the default entry: {said[0]}; the second: {said[1]}')


def planted_menu():
    """The control: an upgrade that leaves the one-entry menu on the EFI partition must be seen."""
    global PROGRAM
    PROGRAM = 'pax-install-plant'
    try:
        case = Case('plantmenu', old_menu=True)
        _text, epochs, image = upgrade(case, 'run')
        after = sparse(case.image, case.top / 'after.img')
        for epoch in epochs:
            apply_epoch(after, epoch)
        esp = esp_conf(after)
        row('one-plant', esp != case.new_conf and entries_of(esp) == 1,
            f'the planted upgrade leaves {entries_of(esp)} entry on the EFI partition')
    except Exception:
        traceback.print_exc()
        row('one-plant', False, 'the harness failed; the trace is above')
    finally:
        PROGRAM = 'pax-install'


def brief(x):
    return 'nothing' if x is None else f'{x[0]} {x[1]:o} {x[2]}:{x[3]} {len(x[4])} bytes'


def said_by_the_installer(serial, case, tree):
    """What the run said, and how the root differs from the new system."""
    text = serial.read_bytes().decode(errors='replace')
    keep = [line for line in text.splitlines() if re.match(r'(pax-install|Upgrade |GO |PANIC)', line)
            or 'pax-install' in line or 'refus' in line or 'stopped' in line]
    for line in keep[-20:]:
        print(f'  | said: {line.rstrip()[:300]}')
    for p in [p for p in sorted(case.after) if tree.get(p) != case.after[p]][:12]:
        print(f'  | {p}: is {brief(tree.get(p))}, new is {brief(case.after[p])}, old was {brief(case.before[p])}')


def done_row(case, text, image, points):
    tree = read_root(image)
    cls = classify(case, tree)
    row(f'{case.name}-done', cls == 'new' and points >= 5,
        f'the finished upgrade, {points} durable points: {cls}')
    if cls != 'new' or points < 5:
        said_by_the_installer(case.top / 'run.serial', case, tree)
        explain(case.top / 'run.serial')


def whole_case(name, **kw):
    try:
        case = Case(name, **kw)
        text, epochs, image = upgrade(case, 'run')
        if 'GO exit' not in text and 'Type poweroff' not in text:
            row(f'{name}-ran', False, 'the upgrade never ended')
            explain(case.top / 'run.serial')
            return None
        done_row(case, text, image, len(epochs))
        if kw.get('kinds'):
            # A file where the new image ships a directory is no damage of the disk, and is not said to be.
            row(f'{name}-truth', 'filesystem damage' not in text, f'calls a file of another kind damage: {"filesystem damage" in text}')
        if ONLY_DONE:
            return case, epochs, []
        switching = cut_rows(case, epochs)
        torn_rows(case, epochs)
        return case, epochs, switching
    except Exception:
        traceback.print_exc()
        row(f'{name}-ran', False, 'the harness failed; the trace is above')
        return None


def refusal_row(name, case, label, text, image, said):
    """A failed run: the machine starts all old or all new, and the run said which."""
    cls, _s, _e, _t = start_of(case, image, f'{label}-start')
    row(f'{name}', cls in ('old', 'new'), f'after the failure the machine starts {cls}')
    row(f'{name}-said', said in text and cls == 'old', f'says "{said}": {said in text}; starts {cls.split()[0]}')
    if said not in text:
        explain(case.top / f'{label}.serial', 8)


def write_errors(case):
    for where, path in (('first', '/0/first'), ('middle', '/t/middle'), ('last', '/zz/last')):
        try:
            label = f'error-{where}'
            text, _epochs, image = upgrade(case, label, refuse=f'NEW {path}\n'.encode())
            refusal_row(f'W-{where}', case, label, text, image, SAID_OLD)
        except Exception:
            traceback.print_exc()
            row(f'W-{where}', False, 'the harness failed')


def no_space():
    try:
        case = Case('small', root_mib=40)
        big = case.top / 'filler'
        with open(big, 'wb') as out:
            out.write(b'f' * MIB * 4)
        part = f'{case.image}?offset={ROOT_START}'
        for k in range(8):
            subprocess.run(['debugfs', '-w', '-R', f'write {big} /var/filler{k}', part], capture_output=True)
        text, _epochs, image = upgrade(case, 'run')
        cls = classify(case, read_root(image))
        row('S-space', cls == 'old' and 'space' in text, f'too little space: the root is {cls}')
        row('S-space-said', SAID_OLD in text, f'says "{SAID_OLD}": {SAID_OLD in text}')
    except Exception:
        traceback.print_exc()
        row('S-space', False, 'the harness failed')


def finisher_rows(found):
    """The rows of the state between the switch of the boot entry and the end."""
    names = ('F-second-cut', 'F-mirror', 'F-cut-twice', 'F-list', 'F-lasting', 'F-poweron', 'F-again', 'F-off')
    if not found or not found[2]:
        for name in names:
            row(name, False, 'no durable point of the upgrade starts a finisher')
        return
    case, epochs, switching = found
    # The decision's own point: nothing is switched yet, so every prepared file is still beside its place.
    at = switching[0]
    base = sparse(case.image, case.top / 'switching.img')
    for epoch in epochs[:at]:
        apply_epoch(base, epoch)
    first = sparse(case.image, case.top / 'first.img')
    for epoch in epochs[:switching[0]]:
        apply_epoch(first, epoch)
    # A power cut during the second start, at each of its durable points.
    run_image = sparse(first, case.top / 'second.img')
    text, second = boot(run_image, case.top / 'second.serial')
    cut = sparse(first, case.top / 'second-cut.img')
    mixed = []
    for k, epoch in enumerate(second, 1):
        apply_epoch(cut, epoch)
        if SAMPLE is not None and k not in SAMPLE(len(second)):
            continue
        cls = start_of(case, cut, f'second-{k}')[0]
        if cls != 'new':
            mixed.append((k, cls))
    row('F-second-cut', bool(second) and not mixed,
        f'all {len(second)} durable points of the finishing start cut; not new after: {mixed[:2]}')
    # Cut in the finisher's second try too: from the middle of the first, every point of the next.
    half = sparse(first, case.top / 'twice.img')
    for epoch in second[:len(second) // 2]:
        apply_epoch(half, epoch)
    third_run = sparse(half, case.top / 'third.img')
    _text, third = boot(third_run, case.top / 'third.serial')
    mixed = []
    for k, epoch in enumerate(third, 1):
        apply_epoch(half, epoch)
        if SAMPLE is not None and k not in SAMPLE(len(third)):
            continue
        cls = start_of(case, half, f'third-{k}')[0]
        if cls != 'new':
            mixed.append((k, cls))
    row('F-cut-twice', bool(third) and not mixed,
        f'cut at point {len(second) // 2} of the finisher, then at each of the {len(third)} points of its next run; not new after: {mixed[:2]}')
    # The two FATs apart when the finisher comes to write the EFI partition.
    apart = sparse(first, case.top / 'mirror.img')
    part_two(apart)
    run_apart = sparse(apart, case.top / 'mirror-run.img')
    text, ep = boot(run_apart, case.top / 'mirror.serial', timeout=180)
    for e in ep:
        apply_epoch(run_apart, e)
    cls = classify(case, read_root(run_apart)).split()[0]
    ok = cls == 'new' and 'The upgrade is finished' in text and esp_conf(run_apart) == case.installed_conf
    row('F-mirror', ok, f'the two FATs apart at the decision: the finisher ends {cls}, the configuration back: {esp_conf(run_apart) == case.installed_conf}')
    if not ok:
        explain(case.top / 'mirror.serial', 8)
    # A list that does not check.
    bad = sparse(base, case.top / 'list.img')
    (case.top / 'junk').write_text('not a list\n')
    part = f'{bad}?offset={ROOT_START}'
    subprocess.run(['e2fsck', '-fy', part], capture_output=True)
    subprocess.run(['debugfs', '-w', '-R', f'rm {LIST}', part], capture_output=True)
    run('debugfs', '-w', '-R', f'write {case.top / "junk"} {LIST}', part)
    text, ep = boot(bad, case.top / 'list.serial')
    row('F-list', LIST in text and 'STARTED' not in text, f'a list that does not check is named and nothing starts: {LIST in text}')
    # A lasting error: a prepared file's inode is destroyed.
    hurt = sparse(base, case.top / 'lasting.img')
    part = f'{hurt}?offset={ROOT_START}'
    subprocess.run(['e2fsck', '-fy', part], capture_output=True)
    victim = None
    for p in ('/zz/last', '/t/middle', '/0/first', '/t/replaced'):
        if subprocess.run(['debugfs', '-R', f'stat {p}.pax-tmp', part], capture_output=True).stdout.strip():
            victim = p
            break
    if victim is None:
        for name in names[4:]:
            row(name, False, f'no prepared file is left at durable point {at}')
        return
    whole = sparse(hurt, case.top / 'whole.img')
    run('debugfs', '-w', '-R', f'clri {victim}.pax-tmp', part)
    text, ep = boot(hurt, case.top / 'lasting.serial')
    low = text.lower()
    asks = victim in text and 'try again' in low and 'power off' in low and SAID_LATE.lower() in low
    row('F-lasting', asks and 'STARTED' not in text, f'names {victim} and the error, offers try again and power off: {asks}')
    if not asks:
        explain(case.top / 'lasting.serial', 8)
    text, ep = boot(whole, case.top / 'poweron.serial')
    for e in ep:
        apply_epoch(whole, e)
    cls = classify(case, read_root(whole))
    row('F-poweron', cls == 'new', f'the next power-on, the disk readable again, finishes by itself: {cls}')
    text, ep = boot(hurt, case.top / 'again.serial', keys='t\n', timeout=40)
    row('F-again', text.lower().count('try again') >= 2, 'the key "t" tries again and asks again')
    text, ep = boot(hurt, case.top / 'off.serial', keys='p\n', timeout=40)
    row('F-off', 'try again' in text.lower() and boot.ended_by_itself, 'the key "p" powers the machine off')


def when(stamps, mark, last=False):
    """Seconds from power-on to the first (or last) serial output holding `mark`."""
    text, found = '', None
    for at, piece in stamps:
        text += piece
        if mark in (piece if last else text) or (not last and mark in text):
            found = at
            if not last:
                break
    return found if found is not None else -1.0


def measure(files=1000):
    """The finisher once over many files: what it takes on the EFI partition, and where its time goes."""
    try:
        case = Case(f'many{files}', many=files, root_mib=256)
        text, epochs, _image = upgrade(case, 'run')
        image = sparse(case.image, case.top / 'measure.img')
        for k, epoch in enumerate(epochs, 1):
            apply_epoch(image, epoch)
            if esp_conf(image) != case.installed_conf:
                break
        else:
            row(f'M-finisher-{files}', False, f'no durable point of {len(epochs)} starts a finisher')
            said_by_the_installer(case.top / 'run.serial', case, read_root(_image))
            return
        archive = subprocess.run([str(bins / 'paxfat'), '--offset', str(ESP_START), 'cat', str(image),
                                  '/pax-upgrade/finish.cpio'], capture_output=True).stdout
        started = sparse(image, case.top / 'measured.img')
        seen = {}
        said, more = boot(started, case.top / 'measure.serial', timeout=600, seen=seen)
        took, stamps = seen['took'], seen['stamps']
        for e in more:
            apply_epoch(started, e)
        cls = classify(case, read_root(started))
        shown = len(re.findall(r'Finishing the upgrade: \d+ of \d+', said))
        steps = [(at, int(m.group(1)), int(m.group(2))) for at, piece in stamps
                 for m in re.finditer(r'Finishing the upgrade: (\d+) of (\d+)', piece)]
        first, last = steps[0], steps[-1]
        each = 1000 * (last[0] - first[0]) / max(1, last[1] - first[1])
        kernel_ms = re.search(r'boot: (\d+) ms from the kernel', said)
        print(f'R time {files}: power-on to the kernel first line {when(stamps, "kernel: "):.1f} s (firmware and loader); '
              f'the kernel to its first program {int(kernel_ms.group(1)) / 1000 if kernel_ms else -1:.1f} s; the finisher from its '
              f'first line at {when(stamps, "PAX is finishing"):.1f} s to "finished" at {when(stamps, "upgrade is finished"):.1f} s; '
              f'restart done at {took:.1f} s')
        print(f'R time {files}: {last[2]} steps, {each:.1f} ms a step between the first and last progress line')
        row(f'M-finisher-{files}', cls == 'new' and shown >= 10,
            f'{files} files, point {k}: {took:.1f} s from power-on to restart; archive {len(archive)} bytes, '
            f'pax-finish {(bins / "pax-finish").stat().st_size}, its paxfat {(bins / "pax-finish-paxfat").stat().st_size}; '
            f'{shown} progress lines; {cls}')
        if cls != 'new':
            explain(case.top / 'measure.serial')
    except Exception:
        traceback.print_exc()
        row(f'M-finisher-{files}', False, 'the harness failed')


def guests():
    """How many guests of 1 GiB to run side by side: a processor each, and memory for them."""
    free = next(int(x.split()[1]) for x in open('/proc/meminfo') if x.startswith('MemAvailable:')) // (1024 * 1024)
    try:  # a container's own cap, which meminfo does not show
        free = min(free, int(Path('/sys/fs/cgroup/memory.max').read_text()) >> 30)
    except (OSError, ValueError):
        pass
    return max(1, min(len(os.sched_getaffinity(0)), free - 2))


def write_points(marks, total, most):
    """The writes to fail: for each interval between two durable points its first write and its middle one
    (the program's steps), at most `most` of them, in an order that covers the whole run early."""
    points, last = set(), 0
    for mark in marks + [total]:
        if mark > last:
            points.update({last + 1, (last + 1 + mark) // 2})
        last = max(last, mark)
    points = sorted(p for p in points if 1 <= p <= total)
    if len(points) > most:
        points = [points[i * len(points) // most] for i in range(most)]
    order = []
    for stride_start in (0, 4, 2, 6, 1, 5, 3, 7):
        order += points[stride_start::8]
    return points, order


def judge_control(case):
    """The judge sees a name of a deleted inode, which a mending e2fsck takes away without a word: the installed
    disk with one such name added."""
    image = sparse(case.image, case.top / 'control.img')
    run('debugfs', '-w', '-R', 'ln <30000> /t/ghost', f'{image}?offset={ROOT_START}')
    mended, found = classify(case, read_root(image)), judged(case, image)
    row(f'{case.name}-judge', found.startswith('damaged'),
        f'a name of a deleted inode: after a mending e2fsck {mended.split()[0]}, judged {found[:120]}')
    image.unlink()


def writes_fail(name, most=120, budget=1800, **kw):
    """A bad sector from the Nth write of the upgrade on, N over a stated sample: the next start, on a disk
    that answers again, finds all old or all new, and an old one was said so."""
    try:
        case = Case(name, **kw)
        judge_control(case)
        seen = {}
        began = time.time()
        upgrade(case, 'run', seen=seen)
        total, marks = seen['writes'], seen['marks']
        points, order = write_points(marks, total, most)
        side = guests()
        print(f'R {name}: {total} writes, {len(marks)} durable points, {len(points)} writes to fail in turn, '
              f'{side} guests side by side; one whole upgrade took {time.time() - began:.0f} s', flush=True)

        def one(n):
            fault, at = {}, time.time()
            text, _epochs, image = upgrade(case, f'w{n}', refuse_at=n, seen=fault)
            found = start_of(case, image, f'w{n}-start')[0]
            cls = found.split()[0]
            image.unlink()
            for left in case.top.glob(f'w{n}[.-]*'):
                left.unlink()
            return n, cls, text, time.time() - at, found

        began, counts, mixed, silent, tried, costs = time.time(), dict.fromkeys(('old', 'new', 'mixed', 'damaged', 'stuck'), 0), [], [], 0, []
        with concurrent.futures.ThreadPoolExecutor(max_workers=side) as pool:
            waiting = list(order)
            running = set()
            while waiting or running:
                while waiting and len(running) < side and time.time() - began < budget:
                    running.add(pool.submit(one, waiting.pop(0)))
                if not running:
                    break
                done, running = concurrent.futures.wait(running, return_when=concurrent.futures.FIRST_COMPLETED)
                for job in done:
                    n, cls, text, took, found = job.result()
                    tried += 1
                    counts[cls] += 1
                    costs.append(took)
                    if cls not in ('old', 'new'):
                        mixed.append(n)
                        print(f'R {name} write {n}: the next start is {found}; {installer_said(text)}', flush=True)
                    elif cls == 'old' and SAID_OLD not in text and 'refused' not in text and 'not mounted' not in text:
                        silent.append(n)
                        print(f'R {name} write {n}: old, and not said; {installer_said(text)}', flush=True)
                    if tried % 10 == 0:
                        print(f'R {name}: {tried} of {len(points)} tried after {time.time() - began:.0f} s, '
                              f'{sum(costs) / len(costs):.0f} s a point: {counts}', flush=True)
        said = (f'{tried} of a sample of {len(points)} writes (of {total}) failed in turn, {time.time() - began:.0f} s: '
                f'{counts}')
        row(f'{name}-writes', not mixed and tried > 0, f'{said}; neither old nor new at {len(mixed)}: {sorted(mixed)[:24]}')
        row(f'{name}-writes-said', not silent, f'old without saying so at {sorted(silent)[:6]}')
        row(f'{name}-writes-all', tried == len(points), f'the sample was finished: {tried} of {len(points)}')
    except Exception:
        traceback.print_exc()
        row(f'{name}-writes', False, 'the harness failed')


def disk_at(case, epochs, k, label, part=None):
    """The disk after the first `k` durable points, and with `part` of the next one's sectors."""
    image = sparse(case.image, case.top / f'{label}.img')
    for epoch in epochs[:k]:
        apply_epoch(image, epoch)
    if part is not None:
        apply_epoch(image, part)
    return image


def first_switching(case, epochs):
    image = sparse(case.image, case.top / 'walk.img')
    for k, epoch in enumerate(epochs, 1):
        apply_epoch(image, epoch)
        if esp_conf(image) != case.installed_conf:
            return k
    return 0


def did(text):
    """What one boot of the installed disk did, by what it said."""
    for mark, what in (('STARTED installed system', 'started'), ('The upgrade is finished', 'finished'),
                       ('decided but not finished', 'stopped'), ('PAX is finishing', 'cut off while finishing'),
                       ('PANIC ', 'panicked')):
        if mark in text:
            return what
    return 'nothing'


def power_on(case, disk, label):
    """Power-ons of `disk` until the installed system runs, at most three: (it ran, what each boot did and how
    long it took). A boot that says nothing of PAX, or stops to ask, is not tried again."""
    seen = []
    for n in range(1, 4):
        info = {}
        text, epochs = boot(disk, case.top / f'{label}-{n}.serial', timeout=180, seen=info)
        for e in epochs:
            apply_epoch(disk, e)
        seen.append((did(text), round(info['took'])))
        if seen[-1][0] == 'started':
            return True, seen
        if seen[-1][0] in ('nothing', 'stopped', 'panicked'):
            break
    explain(case.top / f'{label}-{len(seen)}.serial', 8)
    return False, seen


def stick_on(case, image, label):
    """The stick's upgrade on a disk left unfinished, then power-ons: (it starts, class, what the stick said)."""
    disk = sparse(image, case.top / f'{label}-stick.img')
    said, epochs = boot(disk, case.top / f'{label}-stick.serial', iso=case.stick_iso, timeout=200)
    for e in epochs:
        apply_epoch(disk, e)
    starts, seen = power_on(case, disk, f'{label}-after-stick')
    return starts, classify(case, read_root(disk)).split()[0], said


def stick_rows():
    """A stick booted while the switch is unfinished finishes it."""
    try:
        case = Case('unfinished')
        _text, epochs, _image = upgrade(case, 'run')
        k = first_switching(case, epochs)
        if not k:
            row('S-stick', False, 'no durable point starts a finisher')
            return
        first = disk_at(case, epochs, k, 'first')
        run_image = sparse(first, case.top / 'finisher.img')
        _text, second = boot(run_image, case.top / 'finisher.serial', timeout=180)
        half = sparse(first, case.top / 'half.img')
        for e in second[:len(second) // 2]:
            apply_epoch(half, e)
        for name, image, words in (('S-stick-before', first, 'decided, nothing switched yet'),
                                   ('S-stick-during', half, f'cut at point {len(second) // 2} of {len(second)} of the finisher')):
            starts, cls, said = stick_on(case, image, name)
            told = 'that was already confirmed' in said
            row(name, starts and cls == 'new' and told,
                f'{words}: after the stick the machine starts: {starts}, {cls}; said it was finishing: {told}')
            if not (starts and told):
                print(f'  | {installer_said(said)}')
                explain(case.top / f'{name}-stick.serial')
    except Exception:
        traceback.print_exc()
        row('S-stick', False, 'the harness failed')


def esp_file(image, path):
    return subprocess.run([str(bins / 'paxfat'), '--offset', str(ESP_START), 'cat', str(image), path],
                          capture_output=True).stdout


def bios_tries(case, epochs, k0):
    """Each durable point from the `k0`th, and the boot-sector writes torn four ways."""
    boot_sectors = [(k, e) for k, e in enumerate(epochs, 1) if any(s == 0 or 2048 <= s < 4096 for s, _d in e)]
    row('B-loader-rewritten', bool(k0) and bool(boot_sectors),
        f'the upgrade writes the boot sectors at durable points {[k for k, _e in boot_sectors]}')
    tries = [(f'point-{k}', k, epochs, None) for k in range(k0, len(epochs) + 1)]
    for k, epoch in boot_sectors:
        code = [x for x in epoch if x[0] == 0]
        stage = [x for x in epoch if 2048 <= x[0] < 4096]
        for label, part in (('code-only', code), ('stage-only', stage), ('half-stage', stage[:len(stage) // 2]),
                            ('code-and-half', code + stage[:len(stage) // 2])):
            if part and len(part) != len(epoch):
                tries.append((f'torn-{k}-{label}', k - 1, epochs, part))
    return tries


def bios_rows():
    """A BIOS machine whose loader the upgrade rewrites: cuts at every durable point after the decision, and
    inside the writes of the boot sectors themselves."""
    try:
        case = Case('bios', old_loader=True)
        text, epochs, image = upgrade(case, 'run')
        done_row(case, text, image, len(epochs))
        k0 = first_switching(case, epochs)
        if not k0:
            row('B-loader-rewritten', False, 'no durable point starts a finisher')
            return
        new_efi = (limine / 'BOOTX64.EFI').read_bytes()
        needed, lost, window, slowest = [], [], [], 0
        for label, k, all_, part in bios_tries(case, epochs, k0):
            disk = disk_at(case, all_, k, label, part)
            on = sparse(disk, case.top / f'{label}-alone.img')
            starts, seen = power_on(case, on, label)
            alone = seen[0][0] != 'nothing'
            slowest = max([slowest] + [t for what, t in seen if what in ('finished', 'cut off while finishing')])
            if alone:
                cls = classify(case, read_root(on)).split()[0]
            else:
                needed.append(label)
                if part is None and esp_file(disk, '/EFI/BOOT/BOOTX64.EFI') != new_efi:
                    window.append(label)
                starts, cls, _said = stick_on(case, disk, label)
            if not starts or cls not in ('old', 'new'):
                lost.append((label, starts, cls))
            print(f'R bios {label}: by itself {seen}; in the end starts: {starts}, {cls}')
            for left in case.top.glob(f'{label}-*.img'):
                left.unlink()
            disk.unlink()
        print(f'R bios: the slowest boot that ran the finisher took {slowest} s')
        row('B-bios-alone', not needed, f'do not start without the stick: {needed}')
        row('B-bios-stick', not lost, f'with the stick where needed, lost: {lost[:6]}')
        row('B-window', not window,
            f'a point that needs the stick has only the loader and its sectors left to write; else: {window}')
    except Exception:
        traceback.print_exc()
        row('B-bios', False, 'the harness failed')


def bios_today():
    """The control: the shipped upgrade over the same disk, cut at every durable point from its first write
    to the EFI partition."""
    try:
        case = Case('today', old_loader=True)
        _text, epochs, _image = upgrade(case, 'run')
        first = next(k for k, e in enumerate(epochs, 1) if any(4096 <= s < ROOT_START // 512 for s, _d in e))
        needed = []
        for label, k, all_, part in bios_tries(case, epochs, first):
            disk = disk_at(case, all_, k, label, part)
            starts, seen = power_on(case, disk, label)
            print(f'R today {label}: {seen}')
            if not starts:
                needed.append(label)
            for left in case.top.glob(f'{label}*.img'):
                left.unlink()
        row('B-today', not needed, f'the shipped upgrade: does not start by itself after: {needed}')
    except Exception:
        traceback.print_exc()
        row('B-today', False, 'the harness failed')


def installer_said(text):
    lines = [x.rstrip() for x in text.splitlines() if x.startswith('pax-install:') or x.startswith('GO ') or 'PANIC' in x
             or re.match(r'(ext[234]|tree): ', x)]
    return ' / '.join(x[:220] for x in lines[-4:])


def again(case, image, label):
    """The stick's upgrade run once more on a copy of `image`, the disk as it was left."""
    disk = sparse(image, case.top / f'{label}.img')
    text, epochs = boot(disk, case.top / f'{label}.serial', iso=case.stick_iso, timeout=200)
    for e in epochs:
        apply_epoch(disk, e)
    return classify(case, read_root(disk)), text


def rerun_case(name, **kw):
    """Cuts that leave a mix, and after each the stick's upgrade run again: does it finish?"""
    case = Case(name, **kw)
    text, epochs, _image = upgrade(case, 'run')
    mixed, writing, half = [], [], []
    image = sparse(case.image, case.top / 'walk.img')
    for k, epoch in enumerate(epochs, 1):
        apply_epoch(image, epoch)
        tree = read_root(image)
        if not classify(case, tree).startswith('mixed'):
            continue
        mixed.append(k)
        temporaries = [p for p in tree if p.endswith('.pax-tmp')]
        if temporaries:
            writing.append(k)
            if any(len(tree[p][4]) < len(case.after[p[:-8]][4]) for p in temporaries
                   if case.after.get(p[:-8]) is not None and tree[p][0] == 'f'):
                half.append(k)
    inside = (half + [k for k in writing if k not in half])[:3]
    rest = [k for k in mixed if k not in inside]
    step = max(1, len(rest) // (10 - len(inside)))
    chosen = sorted(inside + rest[::step][:10 - len(inside)])
    print(f'R {name}: {len(epochs)} durable points, {len(mixed)} leave a mix, {len(writing)} of them with a temporary '
          f'file on the disk, {len(half)} with one half written; tried {chosen}')
    image = sparse(case.image, case.top / 'walk.img')
    finished, stopped = 0, []
    for k, epoch in enumerate(epochs, 1):
        apply_epoch(image, epoch)
        if k not in chosen:
            continue
        kind = 'half-written temporary' if k in half else 'temporary on the disk' if k in writing else 'between files'
        cls, said = again(case, image, 'again')
        if cls == 'new':
            finished += 1
            print(f'R {name} point {k} ({kind}): the stick finished it')
            continue
        stopped.append(k)
        print(f'R {name} point {k} ({kind}): NOT finished, {cls.split()[0]}; {installer_said(said)}')
        checked = sparse(image, case.top / 'checked.img')
        fsck = subprocess.run(['e2fsck', '-fy', f'{checked}?offset={ROOT_START}'], capture_output=True)
        cls, said = again(case, checked, 'after-fsck')
        print(f'R {name} point {k}: after e2fsck -fy (exit {fsck.returncode}) a further run ends {cls.split()[0]}'
              + ('' if cls == 'new' else f'; {installer_said(said)}'))
    row(f'{name}-rerun', bool(chosen) and not stopped, f'{finished} of {len(chosen)} finished; not at points {stopped}')


def borrowed_name():
    """A cut inside one ext2 rename leaves two names for a file that counts one. The next upgrade must not
    take that file away, whatever else happens to it."""
    case = Case('borrowed', profile='ext2')
    part = f'{case.image}?offset={ROOT_START}'
    number = re.search(rb'Inode: +(\d+)', run('debugfs', '-R', 'stat /t/replaced', part)).group(1).decode()
    run('debugfs', '-w', '-R', f'link <{number}> /t/replaced.pax-tmp', part)
    text, _epochs, image = upgrade(case, 'run', refuse=b'NEW /t/replaced\n')
    raw = subprocess.run(['debugfs', '-R', 'cat /t/replaced', f'{image}?offset={ROOT_START}'], capture_output=True).stdout
    tree = read_root(image)
    held = raw == case.before['/t/replaced'][4] and tree.get('/t/replaced') == case.before['/t/replaced']
    row('B-borrowed-kept', held, f'the live file after a failed upgrade is as it was: {held}')
    row('B-borrowed-said', 'e2fsck' in text, f'says to check the disk: {"e2fsck" in text}')
    if not (held and 'e2fsck' in text):
        said_by_the_installer(case.top / 'run.serial', case, tree)
    repaired = sparse(case.image, case.top / 'repaired.img')
    subprocess.run(['e2fsck', '-fy', f'{repaired}?offset={ROOT_START}'], capture_output=True)
    disk = sparse(repaired, case.top / 'after.img')
    text, epochs = boot(disk, case.top / 'after.serial', iso=case.iso, timeout=200)
    for e in epochs:
        apply_epoch(disk, e)
    cls = classify(case, read_root(disk))
    row('B-borrowed-after-fsck', cls == 'new', f'after e2fsck -fy the upgrade ends {cls.split()[0]}')
    if cls != 'new':
        explain(case.top / 'after.serial')


FIRMWARE = 'bios'
ONLY_DONE = sys.argv[5:] == ['done']
FIRST = sys.argv[5:] == ['first']


def finish_of(found):
    try:
        finisher_rows(found)
    except Exception:
        traceback.print_exc()
        row('F-ran', False, 'the harness failed; the trace is above')


def ending():
    print(f'{"FAIL" if failed else "PASS"} whole: {len(failed)} row(s) failed: {" ".join(failed)}')
    sys.exit(1 if failed else 0)


def main():
    global ONLY_DONE, ROOT_START
    mode = sys.argv[5] if sys.argv[5:] else ''
    if mode == 'bios':
        stick_rows()
        bios_rows()
        ending()
    if mode == 'bios-only':
        bios_rows()
        ending()
    if mode == 'bios-today':
        bios_today()
        ending()
    if mode == 'ci':
        # A few points of each kind, for a change that breaks the property to be seen: cuts and torn writes from
        # the stick and staged, failed writes, the finisher, and the planted control.
        globals()['SAMPLE'] = lambda n: spread(list(range(1, n + 1)), 10)
        last = time.time()

        def took(what):
            nonlocal last
            print(f'R time {what}: {time.time() - last:.0f} s', flush=True)
            last = time.time()

        stick = whole_case('stick')
        took('the stick upgrade, its cuts and torn writes')
        if stick:
            write_errors(stick[0])
        took('failed writes')
        whole_case('armed', armed=True)
        took('the staged upgrade, its cuts and torn writes')
        finish_of(stick)
        took('the finisher')
        planted()
        took('the planted control')
        ending()
    if mode == 'one-entry':
        # A machine still on the one-entry menu, upgraded to the two-entry one: every durable point and torn write
        # of the EFI partition, the menu after, both entries started, and the planted control.
        for profile in ('ext3', 'ext4'):
            globals()['ROOT_START'] = 69206016 if profile == 'ext3' else 1052672 * 512
            found = whole_case(f'one-{profile}', profile=profile, old_menu=True)
            if found:
                try:
                    after_menu(found[0], found[1])
                except Exception:
                    traceback.print_exc()
                    row(f'one-{profile}-entries', False, 'the harness failed; the trace is above')
        globals()['ROOT_START'] = 69206016
        planted_menu()
        ending()
    if mode == 'many':
        # Thousands of files: the upgrade must come to its decision and be finished in the memory the guest has.
        measure(3000)
        measure(10000)
        ending()
    if mode == 'esp':
        # The EFI partition under cuts: its torn writes, its two FATs apart, on ext4 staged and ext3 from the stick.
        found = whole_case('stick')
        finish_of(found)
        ROOT_START = 1052672 * 512
        whole_case('ext4-armed', profile='ext4', armed=True)
        ending()
    if mode.startswith('writes-'):
        name = mode[len('writes-'):]
        writes_fail(name, **{'stick': {}, 'armed': {'armed': True}, 'ext2': {'profile': 'ext2'},
                             'kinds': {'kinds': True}}[name])
        ending()
    if mode == 'platforms':
        # UEFI: the stick's and the staged upgrade, their cuts and the finisher.
        globals()['FIRMWARE'] = 'uefi'
        found = whole_case('uefi-stick')
        whole_case('uefi-armed', armed=True)
        finish_of(found)
        # ext4, whose root starts after a 512 MiB EFI partition.
        globals()['FIRMWARE'] = 'bios'
        ROOT_START = 1052672 * 512
        found = whole_case('ext4', profile='ext4')
        whole_case('ext4-armed', profile='ext4', armed=True)
        finish_of(found)
        ending()
    if sys.argv[5:] in (['rerun'], ['borrowed']):
        if sys.argv[5] == 'borrowed':
            borrowed_name()
        else:
            for name, kw in (('stick-ext3', {}), ('staged-ext3', {'armed': True}), ('stick-ext2', {'profile': 'ext2'}),
                             ('staged-ext2', {'profile': 'ext2', 'armed': True})):
                try:
                    rerun_case(name, **kw)
                except Exception:
                    traceback.print_exc()
                    row(f'{name}-rerun', False, 'the harness failed; the trace is above')
            print('R done: 4 cases')
        print(f'{"FAIL" if failed else "PASS"} whole: {len(failed)} row(s) failed: {" ".join(failed)}')
        sys.exit(1 if failed else 0)
    if ONLY_DONE:
        # The harness's own proof: the upgrade runs to its end in every case.
        for name, kw in (('stick', {}), ('armed', {'armed': True}), ('ext2', {'profile': 'ext2'}),
                         ('kinds', {'kinds': True})):
            whole_case(name, **kw)
        print(f'{"FAIL" if failed else "PASS"} whole: {len(failed)} row(s) failed: {" ".join(failed)}')
        sys.exit(1 if failed else 0)
    if FIRST:
        whole_case('stick')
        ONLY_DONE = True
        for name, kw in (('armed', {'armed': True}), ('ext2', {'profile': 'ext2'}), ('kinds', {'kinds': True})):
            whole_case(name, **kw)
        measure()
        print(f'{"FAIL" if failed else "PASS"} whole: {len(failed)} row(s) failed: {" ".join(failed)}')
        sys.exit(1 if failed else 0)
    stick = whole_case('stick')
    if stick:
        write_errors(stick[0])
    no_space()
    measure()
    measure(3000)
    whole_case('kinds', kinds=True)
    whole_case('armed', armed=True)
    whole_case('ext2', profile='ext2')
    try:
        finisher_rows(stick)
    except Exception:
        traceback.print_exc()
        row('F-ran', False, 'the harness failed; the trace is above')
    print(f'{"FAIL" if failed else "PASS"} whole: {len(failed)} row(s) failed: {" ".join(failed)}')
    sys.exit(1 if failed else 0)


main()
