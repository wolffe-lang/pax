"""Synthetic whole-assembler replay; dependencies are deterministic byte fixtures.

This exercises placements and variants, not real compiler inputs or real images.
"""
import hashlib
import importlib.machinery
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

sys.dont_write_bytecode = True


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replay(repo, work, reference=None, paxpart=None, mount_pair=None):
    current = load(repo / 'tools/distribution-root', 'assembly_current')
    old = load(reference, 'assembly_original') if reference else None
    tree, inputs, identity = work / 'tree', work / 'inputs', work / 'identity'
    tree.mkdir()
    (tree / 'tools').mkdir()
    shutil.copyfile(repo / 'tools/check-package-map', tree / 'tools/check-package-map')

    def write(path, data=b'fixture'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def built(project, names):
        sums = []
        for name in names:
            data = ('built-' + project + '-' + name).encode()
            write(inputs / project / name, data)
            sums.append(f'{name} {sha(data)} {len(data)}\n')
        write(inputs / project / 'sums.txt', ''.join(sums).encode())

    for project, names in [('wolf', ['wolf', 'wolf-cimport-worker', 'libwolf_rt.a']),
                           ('bore', ['env']), ('pelt', ['pelt']), ('yew', ['yew']),
                           ('scent', ['scent', 'egrep', 'fgrep']), ('lope', ['lope']), ('aspen', ['aspen']),
                           ('lupin', ['lupin']), ('lobo', ['lobo']), ('sniff', ['sniff']),
                           ('trash', ['trash']), ('auth', ['su', 'sudo', 'passwd', 'login']),
                           ('alpha', ['alpha']), ('pxg', ['pxg']), ('ligature', ['ligature']),
                           ('warren', ['warren']), ('cc', ['cc'])]:
        built(project, names)
    write(tree / 'user/wolf.sums', (inputs / 'wolf/sums.txt').read_bytes())
    # The link-only cc is a built input held to user/wolf-link.sums' cc line; it replaces the base payload's.
    write(tree / 'user/wolf-link.sums', (inputs / 'cc/sums.txt').read_bytes())
    write(tree / 'user/wolf.pin', b'WOLF_STD_REV=fixture-rev\n')
    lig = (inputs / 'ligature/ligature').read_bytes()
    write(tree / 'user/ligature.pin', f'# ligature {sha(lig)} {len(lig)}\n'.encode())
    write(tree / 'user/roots.pin', f'ROOTS_DER_SHA256={sha(b"roots")}\n'.encode())
    write(inputs / 'roots/ca-roots.der', b'roots')
    write(tree / 'user/paxage-root.pin', (repo / 'user/paxage-root.pin').read_bytes())
    for anchor in (repo / 'user/paxage-root').iterdir():
        write(tree / 'user/paxage-root' / anchor.name, anchor.read_bytes())
    write(inputs / 'wolf-std/STD-REV', b'fixture-rev\n')
    write(inputs / 'wolf-std/sub/std.lu', b'compiler-std')
    write(inputs / 'base-std/std/std.lu', b'lupin-std')
    for path in ['ssh_known_hosts', 'pax-boot.d/burrowd', 'pax-boot.d/logd',
                 'sudo/sudoers', 'pax-release', 'install/pax-upgrade/boot-hook',
                 'install/pax-upgrade/entry', 'pax-net', 'units/burrowd.unit', 'units/burrowd-key.unit',
                 'units/logd.unit', 'units/libexec/burrowd-key']:
        write(tree / 'user' / path)
    write(tree / 'user/install/games.txt',
          f'pack revision {sha(b"source")} ignored ignored engine {sha(b"engine")}\n'.encode())
    write(inputs / 'games/pack', b'game')
    write(inputs / 'games/pack.source.tar.gz', b'source')
    write(inputs / 'games/pack.engine.source.tar.gz', b'engine')
    write(inputs / 'games/games.sha256', f'{sha(b"game")} pack\n'.encode())
    for path in ['installer/pax-install', 'installer/pax-upgrade', 'installer/pax-finish',
                 'installer/pax-finish-paxfat', 'limine/limine',
                 'diskprobe/reboot', 'disktools/paxgpt', 'disktools/paxfat', 'disktools/paxext2',
                 'bootstatus/pax-boot-status', 'dmesg/dmesg', 'logd/logd', 'logd/last',
                 'boot/pax', 'boot/limine/limine-bios.sys', 'boot/EFI/BOOT/BOOTX64.EFI',
                 'boot/limine/limine.conf', 'payload/games/pack', 'pax-release', 'pax-banner']:
        write(identity / path)
    write(identity / 'release-identity/pax-release')
    write(identity / 'release-identity/pax-banner')
    mount_sums = []
    for cmd in ('mount', 'umount'):
        data = (mount_pair / cmd).read_bytes() if mount_pair else ('built-'+cmd).encode()
        write(identity / 'mount' / cmd, data)
        mount_sums.append(f'{cmd} {sha(data)} {len(data)}\n')
    write(identity / 'mount/sums.txt', ''.join(mount_sums).encode())
    write(identity / 'disktools/paxpart', b'paxpart fixture' if paxpart is None else paxpart.read_bytes())
    write(identity / 'init/init', b'init')
    write(identity / 'init/sums.txt', f'init {sha(b"init")} 4\n'.encode())
    base_rows = {name: (0o100644, 0, 0, data) for name, data in [
        ('etc/passwd', b'root:x:0:0:root:/:/bin/sh\n'), ('etc/group', b'root:x:0:\n'),
        ('etc/localtime', b'UTC'), ('bin/as', b'carried-as'), ('bin/play', b'play'),
        ('usr/share/tunes/scale', b'tune'), ('usr/share/scent/example', b'fixture'),
        ('usr/share/lupin/example.lu', b'sample'), ('usr/bin/cc', b'cc'),
        ('usr/bin/ld.lld', b'lld'), ('usr/lib/wolf-musl/crt1.o', b'crt'),
        ('usr/share/wolf/std/old.lu', b'old'), ('etc/pax-live-login', b'login')]}
    base_rows['bin/grep'] = (0o120777, 0, 0, b'scent')
    for sample in ('exec', 'fork', 'hello', 'host', 'loop', 'signal', 'spawn', 'std'):
        base_rows['usr/share/wolf/' + sample + '.lu'] = (0o100644, 0, 0, b'carried-sample')
    for name in ['wolf', 'wolf-cimport-worker', 'libwolf_rt.a']:
        base_rows['usr/bin/' + name] = (0o100755, 0, 0, b'old')
    for name in list(base_rows):
        for parent in Path(name).parents:
            if str(parent) != '.':
                base_rows.setdefault(str(parent), (0o40755, 0, 0, b''))
    base = work / 'base.cpio'
    current.write_cpio(base_rows, base)
    actual_run = subprocess.run

    def dependencies(args, **kwargs):
        command = str(args[0])
        if command == 'strip':
            write(Path(args[2]), b'stripped-' + Path(args[3]).read_bytes())
        elif Path(command).name in ('install-den', 'install-burrow'):
            stage = Path(args[2]) / 'bin'
            names = ['den', 'git-upload-pack', 'git-receive-pack'] if Path(command).name == 'install-den' else ['ssh', 'burrow-keygen', 'burrowd']
            for name in names:
                write(stage / name, name.encode())
            if Path(command).name == 'install-den':
                (stage / 'git').symlink_to('den')
        elif Path(command).name == 'mkzone':
            write(Path(args[1]), b'UTC')
        elif len(args) > 2 and Path(args[2]).name == 'system-env':
            return subprocess.CompletedProcess(args, 0, b'shrc' if args[3] == 'shrc' else b'config', b'')
        else:
            return actual_run(args, **kwargs)
        return subprocess.CompletedProcess(args, 0)

    for module in [current] + ([old] if old else []):
        module.ROOT = tree
        module.BASE_SHA = sha(base.read_bytes())
    for variant in ('release', 'dev'):
        outputs = []
        for name, module, options in [('on', current, []), ('off', current, ['--no-package-map'])] + (
                [('original', old, [])] if old else []):
            output = work / f'{variant}-{name}.cpio'
            argv = ['distribution-root', str(base), str(inputs), str(identity), str(output), variant] + options
            with patch.object(sys, 'argv', argv), patch.object(subprocess, 'run', dependencies):
                module.main()
            outputs.append(output.read_bytes())
        assert all(data == outputs[0] for data in outputs), 'archive bytes changed: ' + variant
        pair = load(repo / 'tests/distribution-pxg', 'assembly_pxg')
        try:
            pair.image(pair.archive(outputs[0]), (inputs / 'pxg/pxg').read_bytes())
        except ValueError as error:
            raise AssertionError(f'PAIR-image {variant}: {error}') from None
        print('PASS PAIR-image ' + variant)
    # A recipe's untagged addition must fail before an archive can succeed.
    rows = current.packages.OwnedRows({'bin/untagged': (0o100755, 0, 0, b'unknown')})
    rows['bin/untagged'] = (0o100755, 0, 0, b'unknown')
    try:
        rows.assign_carried('0' * 64)
    except ValueError as error:
        assert 'unmapped bin/untagged' in str(error)
    else:
        raise AssertionError('recipe addition was silently classified')
    print('PASS assembly-replay release dev on/off' + (' original' if old else ''))
