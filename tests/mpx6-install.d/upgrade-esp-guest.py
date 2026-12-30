#!/usr/bin/env python3
"""Stick EFI-space refusals and exact-fit writes on the installer guest.

Arguments and PAX_UPGRADE_SERIAL are the same as for upgrade.py, without ROWS.
An install from the new stick gives a controlled ESP: only /boot/pax differs,
replaced by the earlier stick's kernel without changing the installed root.
The short case is red without the guard: the screen asks for confirmation.
Pass --return-path after the paths to also confirm a kind change at the stick.
"""
from contextlib import contextmanager
import re
import shutil
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from esp_fixture import limit_fat_free
import refusal_disk as keep
import upgrade as guest


def checked_line(machine, line, row, scope=True):
    if scope:
        machine.mark(line)
    for attempt in range(2):
        machine.type(line)
        time.sleep(.3)
        shown = machine.unwrapped(machine.screen()).strip().splitlines()
        if shown and guest.us.full_echo(shown[-1], line):
            if scope:
                machine.arm()
            machine.tap('ret')
            return
        if attempt == 0:
            guest.log(f'{row}: guest echo differed; clearing and typing the line once more')
            machine.key('ctrl', True)
            machine.tap('u')
            machine.key('ctrl', False)
    guest.fail(row, 'guest echo still differed before Enter')


@contextmanager
def timed(row):
    start = time.monotonic()
    try:
        yield
    finally:
        print(f'TIME {row}: {time.monotonic() - start:.2f} s', flush=True)


def before_refusal(machine, target, work, offset, length):
    machine.q.call('stop')
    try:
        root = guest.root_image(work / 'short-root-before.img')
        esp = keep.esp_digest(target, offset, length)
    finally:
        machine.q.call('cont')
    return root, esp


def check_refusal(target, work, offset, length, before_root, before_esp, row):
    after_esp = keep.esp_digest(target, offset, length)
    if before_esp != after_esp:
        guest.fail(row, f'ESP bytes changed: {before_esp} -> {after_esp}')
    after_root = guest.root_image(work / 'short-root-after.img')
    before = keep.root_files(before_root, work / 'short-tree-before')
    after = keep.root_files(after_root, work / 'short-tree-after')
    delta = keep.different(before, after)
    if delta:
        guest.fail(row, f'root names, types, modes, owners, sizes, mtimes or contents changed: {delta[:20]}')
    # Read the atime from disk independently, not as part of the content
    # verdict. We explicitly read fstab while booted in the upgrade entry.
    atime = re.compile(r'^\s*atime: (0x[0-9a-f:]+)', re.M)
    old_time = atime.search(keep.debugfs(before_root, 'stat /etc/fstab'))
    new_time = atime.search(keep.debugfs(after_root, 'stat /etc/fstab'))
    if not old_time or not new_time or old_time[1] != new_time[1]:
        guest.fail(row, 'the upgrade mount changed /etc/fstab access time after an explicit read')
    print('PASS U-esp-noatime: target fstab access time stayed unchanged after a read', flush=True)
    # Plant a change on an offline snapshot, never on the target. This flips
    # one data byte and leaves the file's length, mtime and inode untouched.
    keep.flip_file_byte(after_root, '/etc/fstab')
    planted = keep.root_files(after_root, work / 'short-tree-plant')
    if keep.different(after, planted) != ['/etc/fstab'] or after['/etc/fstab'][:-1] != planted['/etc/fstab'][:-1]:
        guest.fail(row, 'the content-only root plant was not rejected by name')
    print('PLANT U-esp-root-content red: /etc/fstab contents changed with its metadata fixed', flush=True)
    for path in (before_root, after_root):
        path.unlink()
    for path in ('short-tree-before', 'short-tree-after', 'short-tree-plant'):
        shutil.rmtree(work / path)
    guest.passed(row, 'refused before confirmation; no record; ESP byte-identical and root files unchanged')


def confirm(machine, row, plan_check=None):
    flat = guest.upgrade_confirmation(machine, row)
    (machine.dir / "wording-review.txt").write_text(flat)
    if plan_check:
        guest.need(flat, plan_check, row)
    token = guest.token_of(flat, row)
    machine.wait(r'pax-install> *$', row, 60, last=True)
    checked_line(machine, token, row, scope=False)
    machine.wait(r'^Upgrade complete', row, 3600, bad=guest.STOPPED)
    guest.upgrade_exit_prompt(machine, row)
    (machine.dir / "wording-complete.txt").write_text(machine.screen())


def confirm_other_kind(cfg):
    row = 'U-stick-return'
    m = guest.Machine(row, cfg['sym_new'], cfg['new'])
    try:
        m.upgrade_entry(row)
        guest.login(m, row)
        checked_line(m, "grep '^image-kind ' /etc/pax-release", row)
        line = m.wait(r'^image-kind (dev|release) -$', row, 120)
        kind = re.search(r'^image-kind (dev|release) -$', line, re.M)[1]
        m.wait(guest.PROMPT, row, 120, last=True)
        other = 'release' if kind == 'dev' else 'dev'
        # Set the opposite identity on this disposable installed root without
        # changing either kernel. The stick still needs a person's consent.
        checked_line(m, f"echo 'image-kind {other} -' > /mnt/target/etc/pax-release; echo identity=$?", row)
        m.wait(r'^identity=0$', row, 120)
        m.wait(guest.PROMPT, row, 120, last=True)
        checked_line(m, 'pax-install --upgrade', row)
        labels = {'dev': 'development', 'release': 'release'}
        confirm(m, row, f'Image type will change: {labels[other]} -> {labels[kind]}.')
        guest.poweroff(m, row)
    finally:
        m.kill()
    guest.check_witnesses(row)
    guest.passed(row, 'the stick named the other kind and completed after typed confirmation')


def ordinary_upgrade(cfg, work):
    row = 'U-ordinary-newer'
    guest.disks(size=4 * 1024**3)
    guest.install_from(cfg['old'], cfg['sym_old'], 'ordinary-install', row)
    m = guest.Machine(row, cfg['sym_new'], cfg['new'])
    try:
        m.upgrade_entry(row)
        guest.login(m, row)
        checked_line(m, 'pax-install --upgrade', row)
        confirm(m, row, 'Installed image type: unknown (no type recorded).')
        guest.poweroff(m, row)
    finally:
        m.kill()
    guest.check_witnesses(row)
    result = guest.esp_get(guest.DISKS / 'target.img', '/boot/pax', work / 'ordinary-kernel-back.elf')
    if guest.sha(result) != guest.sha(work / 'new-kernel.elf'):
        guest.fail(row, 'the ordinary newer image did not install its EFI kernel')
    guest.passed(row, 'the prior image upgraded with typed confirmation and the new kernel read back correctly')

    row = 'U-ordinary-first-boot'
    boot = guest.Machine(row, cfg['sym_new'], None, installed_only=True)
    try:
        screen = guest.login(boot, row)
        (boot.dir / 'wording-first-boot.txt').write_text(screen)
        guest.need(boot.unwrapped(screen), f'kernel: {cfg["new_commit"]}', row)
        guest.poweroff(boot, row)
    finally:
        boot.kill()
    guest.check_witnesses(row)
    guest.passed(row, 'the upgraded disk alone booted the new kernel to the installed login')


def main():
    argv = sys.argv[1:]
    ordinary = '--ordinary' in argv
    return_path = '--return-path' in argv
    guest.configure([arg for arg in argv if arg not in ('--ordinary', '--return-path')])
    guest.sticks()
    guest.TARGET['bytes'] = 2 * 1024**3
    guest.disks(size=guest.TARGET['bytes'])
    cfg, work = guest.C, guest.work
    with timed('U-esp-install'):
        guest.install_from(cfg['new'], cfg['sym_new'], 'esp-install', 'U-esp-install')
    target = guest.DISKS / 'target.img'
    backup = work / 'esp-installed.img'
    old, new = work / 'old-kernel.elf', work / 'new-kernel.elf'
    assert guest.sha(old) != guest.sha(new), 'fixture kernels must differ'
    offset, length = guest.esp_range(target)
    guest.run(['mcopy', '-o', '-i', f'{target}@@{offset}', old, '::/boot/pax'],
              env={'MTOOLS_SKIP_CHECK': '1', 'PATH': '/usr/bin:/bin'})
    guest.run(['cp', '--sparse=always', target, backup])
    needed = (new.stat().st_size + 511) // 512
    for row, clusters in [('U-esp-short', needed - 1), ('U-esp-exact', needed)]:
        with timed(row):
            guest.run(['cp', '--sparse=always', backup, target], row=row)
            limit_fat_free(target, offset, clusters)
            m = guest.Machine(row, cfg['sym_new'], cfg['new'])
            try:
                m.upgrade_entry(row)
                guest.login(m, row)
                if clusters < needed:
                    before, before_esp = before_refusal(m, target, work, offset, length)
                    checked_line(m, 'cat /mnt/target/etc/fstab > /dev/null; echo read=$?', row)
                    m.wait(r'^read=0$', row, 120)
                    m.wait(guest.PROMPT, row, 120, last=True)
                checked_line(m, 'pax-install --upgrade', row)
                if clusters < needed:
                    refusal = f'Upgrade not started: EFI boot partition on /dev/sdc is {(needed - clusters) * 512} bytes short.'
                    m.wait(guest.us.literal_line_pattern(refusal, m.cols), row, 900, bad=r'^UPGRADE /dev/sdc|^pax-install: upgrade stopped:')
                    screen = m.wait(r'then retry from this stick\.', row, 120)
                    guest.need(m.unwrapped(screen), f'EFI boot partition: {needed * 512} bytes required, {clusters * 512} bytes free.', row)
                    guest.need(m.unwrapped(screen), 'This run did not change the installed files or EFI partition.', row)
                    m.wait(guest.PROMPT, row, 120, last=True)
                    checked_line(m, 'test ! -e /mnt/target/etc/pax-install/upgrading; echo record=$?', row)
                    m.wait(r'^record=0$', row, 120)
                else:
                    confirm(m, row, 'Will update EFI partition file: /boot/pax')
                guest.poweroff(m, row)
            finally:
                m.kill()
            guest.check_witnesses(row)
            if clusters < needed:
                check_refusal(target, work, offset, length, before, before_esp, row)
            else:
                result = guest.esp_get(target, '/boot/pax', work / 'esp-kernel-back.elf')
                if guest.sha(result) != guest.sha(new):
                    guest.fail(row, 'exact-fit upgrade did not replace the kernel')
                guest.passed(row, 'the exact-fit plan committed and the EFI kernel read back correctly')
    if return_path:
        with timed('U-stick-return'):
            confirm_other_kind(cfg)
    if ordinary:
        with timed('U-ordinary-newer'):
            ordinary_upgrade(cfg, work)


if __name__ == '__main__':
    main()
