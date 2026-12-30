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
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from esp_fixture import limit_fat_free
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


def image_hash(machine, target):
    machine.q.call('stop')
    try:
        return guest.extents_sha(target)
    finally:
        machine.q.call('cont')


def confirm(machine, row, plan_check=None):
    page = machine.wait(r'^UPGRADE /dev/sdc .*$', row, 900, bad=guest.STOPPED)
    flat = machine.unwrapped(page)
    if plan_check:
        guest.need(flat, plan_check, row)
    token = guest.token_of(flat, row)
    machine.wait(r'pax-install> *$', row, 60, last=True)
    checked_line(machine, token, row, scope=False)
    machine.wait(r'^Upgrade complete', row, 3600, bad=guest.STOPPED)
    machine.wait(r'poweroff to power off', row, 120)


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
        confirm(m, row, f'the installed image is {labels[other]}; the new image is {labels[kind]}')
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
        confirm(m, row, 'the installed image does not say whether it is a development or a release image')
        guest.poweroff(m, row)
    finally:
        m.kill()
    guest.check_witnesses(row)
    result = guest.esp_get(guest.DISKS / 'target.img', '/boot/pax', work / 'ordinary-kernel-back.elf')
    if guest.sha(result) != guest.sha(work / 'new-kernel.elf'):
        guest.fail(row, 'the ordinary newer image did not install its EFI kernel')
    guest.passed(row, 'the prior image upgraded with typed confirmation and the new kernel read back correctly')


def main():
    argv = sys.argv[1:]
    ordinary = '--ordinary' in argv
    return_path = '--return-path' in argv
    guest.configure([arg for arg in argv if arg not in ('--ordinary', '--return-path')])
    guest.sticks()
    guest.disks(size=2 * 1024**3)
    cfg, work = guest.C, guest.work
    with timed('U-esp-install'):
        guest.install_from(cfg['new'], cfg['sym_new'], 'esp-install', 'U-esp-install')
    target = guest.DISKS / 'target.img'
    backup = work / 'esp-installed.img'
    old, new = work / 'old-kernel.elf', work / 'new-kernel.elf'
    assert guest.sha(old) != guest.sha(new), 'fixture kernels must differ'
    offset, _ = guest.esp_range(target)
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
                before = image_hash(m, target)
                checked_line(m, 'pax-install --upgrade', row)
                if clusters < needed:
                    refusal = (f"pax-install: upgrade refused: /dev/sdc's EFI partition: "
                               f'esp-space: need {needed * 512} bytes, have {clusters * 512}')
                    m.wait(guest.us.literal_line_pattern(refusal, m.cols), row, 900, bad=r'^UPGRADE /dev/sdc|^pax-install: upgrade stopped:')
                    m.wait(guest.PROMPT, row, 120, last=True)
                    checked_line(m, 'test ! -e /mnt/target/etc/pax-install/upgrading; echo record=$?', row)
                    m.wait(r'^record=0$', row, 120)
                    if image_hash(m, target) != before:
                        guest.fail(row, 'target bytes changed after refusal')
                    guest.passed(row, 'refused before confirmation; no record; whole target byte-identical')
                else:
                    confirm(m, row)
                guest.poweroff(m, row)
            finally:
                m.kill()
            guest.check_witnesses(row)
            if clusters == needed:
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
