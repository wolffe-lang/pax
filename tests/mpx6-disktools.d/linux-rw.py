#!/usr/bin/env python3
"""Mount an install-profile copy through the live Linux ext4 driver and grow both kinds of directory.

linux-rw.py IMAGE CHECKER WORK --kernel VMLINUZ --modules DIR --busybox BUSYBOX
Requires root-profile.py's populated 64 MiB image and the fsck suite's oracles on PATH.
"""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
checks = runpy.run_path(str(HERE / 'root-profile.py'))
run, require, clean = (checks[name] for name in ('run', 'require', 'clean'))


def check_log(text):
    lines = text.replace('\r', '').splitlines()
    for want in ['linux-blk: mount 0', 'Linux grew both directories', 'linux-blk: run 1 status 0',
                 'linux-blk: unmount 0', 'linux-blk: end', 'linux-blk: qemu exit 0']:
        require(lines.count(want) == 1, f'missing or repeated: {want}')
    require('EXT4-fs error' not in text, 'Linux reported a filesystem error')
    # The first guest line can follow SeaBIOS's 'Booting from ROM..'
    # and terminal reset bytes without an intervening newline.
    versions = re.findall(r'linux-blk: uname ([a-zA-Z0-9._+-]+)$', text.replace('\r', ''), re.M)
    require(len(versions) == 1, 'missing or repeated Linux version')
    return versions[0]


def main(args):
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    image = work / 'linux.img'
    shutil.copyfile(args.image, image)
    clean(image, args.checker)
    run(HERE.parents[1] / 'tools/linux-blk', '--kernel', args.kernel, '--modules', args.modules,
        '--busybox', args.busybox, '--type', 'ext4', '--file', f'{args.busybox}=/bin/sh',
        '--file', f'{HERE}/guest-write.sh=/write', work / 'boot', image, '--', '/bin/sh /write', timeout=930)
    version = check_log((work / 'boot/serial.log').read_text(errors='replace'))
    for path, want in [('/etc/value', checks['DATA'] + b'Linux wrote here\n'),
                       ('/etc/entry-299', b'299\n'), ('/by-linux/entry-299', b'299\n')]:
        require(run('debugfs', '-R', f'cat {path}', image) == want, f'wrong {path}')
    flags = []
    for name in ('/etc', '/by-linux'):
        info = run('debugfs', '-R', f'stat {name}', image).decode()
        m = re.search(r'Flags:\s*(0x[0-9a-fA-F]+)', info)
        size = re.search(r'\bSize:\s+(\d+)', info)
        require(m and size and int(size[1]) > 4096, f'{name} did not grow: {info}')
        flags.append(bool(int(m[1], 16) & checks['EXTENTS']))
    require(flags == [False, True], f'extent flags of installed and Linux directories: {flags}')
    clean(image, args.checker)
    return f'Linux {version} mounted ext4 rw, appended, grew both directories, unmounted; both checkers clean'


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('image', 'checker', 'work'):
        p.add_argument(name, type=Path)
    for name in ('--kernel', '--modules', '--busybox'):
        p.add_argument(name, required=True, type=Path)
    os.environ.update(LC_ALL='C', TZ='UTC')
    # The guest writes its own time; compare to now, not the formatter fixture's epoch.
    os.environ.pop('E2FSPROGS_FAKE_TIME', None)
    try:
        answer = main(p.parse_args())
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f'FAIL D-root-linux-rw {exc}')
        raise SystemExit(1)
    print(f'PASS D-root-linux-rw {answer}')
