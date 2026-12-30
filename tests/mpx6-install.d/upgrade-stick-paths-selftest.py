#!/usr/bin/env python3
"""Walk the full stick driver with fake disks and a deterministic saved console."""
from pathlib import Path
import os
import re
import runpy
import shutil
import sys
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
rig = runpy.run_path(str(root / 'tests/mpx6-install.d/upgrade-esp-guest.py'))
run = rig['main']
source = run.__globals__
guest = source['guest']
token = 'UPGRADE /dev/sdc Samsung SSD 860 FIXTURE-0001 1234abcd'


class Red(RuntimeError):
    pass


def case(fault=None):
    events = []
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        cfg = dict(new=work/'new.img', old=work/'old.img', sym_new={}, sym_old={}, new_commit='fixture-new-kernel')
        disk_dir = work / 'disks'
        disk_dir.mkdir()
        target = disk_dir / 'target.img'
        (work / 'old-kernel.elf').write_bytes(b'a' * 513)
        (work / 'new-kernel.elf').write_bytes(b'b' * 1025)

        class Bench:
            cols = 160

            def __init__(self, name, sym, stick, *, installed_only=False):
                self.row, self.last, self.confirmed = name, '', False
                self.dir = work / name
                self.dir.mkdir()
                self.installed_only = installed_only
                if installed_only:
                    assert name == 'U-ordinary-first-boot' and stick is None
                else:
                    assert stick == cfg['new']
                events.append((name, 'machine'))

            def upgrade_entry(self, row):
                assert row == self.row
                events.append((row, 'entry'))

            def wait(self, pat, row, timeout, last=False, bad=None):
                assert row == self.row and timeout > 0
                if 'image-kind' in pat:
                    assert self.last.startswith('grep ')
                    text = 'image-kind dev -'
                elif 'identity=0' in pat:
                    assert self.last == "echo 'image-kind release -' > /mnt/target/etc/pax-release; echo identity=$?"
                    text = 'identity=0'
                elif 'read=0' in pat:
                    assert self.last.startswith('cat /mnt/target/etc/fstab')
                    text = 'read=0'
                elif 'record=0' in pat:
                    assert self.last.startswith('test ! -e /mnt/target/etc/pax-install/upgrading')
                    text = 'record=0'
                elif 'Upgrade' in pat and 'short' in pat:
                    assert self.last == 'pax-install --upgrade' and row == 'U-esp-short'
                    text = 'Upgrade not started: EFI boot partition on /dev/sdc is 512 bytes short.'
                elif 'then retry from this stick' in pat:
                    assert self.last == 'pax-install --upgrade' and row == 'U-esp-short'
                    text = ('EFI boot partition: 1536 bytes required, 1024 bytes free.\n'
                            'This run did not change the installed files or EFI partition.\n'
                            'Free space without removing boot files you need, then retry from this stick.')
                elif 'UPGRADE' in pat:
                    assert self.last == 'pax-install --upgrade'
                    note = {'U-esp-exact': 'Will update EFI partition file: /boot/pax',
                            'U-stick-return': 'Image type will change: release -> development.',
                            'U-ordinary-newer': 'Installed image type: unknown (no type recorded).'}.get(row, '')
                    if fault == 'kind' and row == 'U-stick-return':
                        note = 'the installed and new images have the same kind'
                    text = (note + '\n'
                            'No upgrade writes to the target start until you confirm.\n'
                            'Keep this stick connected. If interrupted, use it again to finish.\n'
                            'Type the line exactly and press Enter. Blank input cancels:\n' + token)
                elif 'pax-install>' in pat:
                    text = 'pax-install> '
                elif 'Upgrade complete' in pat:
                    assert self.confirmed and self.last == token
                    text = 'Upgrade complete'
                elif 'Type poweroff to shut down' in pat:
                    assert self.confirmed
                    text = ('Shut down, remove the USB stick, then start from the upgraded disk.\n'
                            'Or type reboot and select the installed disk in the boot menu.\n'
                            'Type poweroff to shut down, or press Enter to stay at the USB shell: pax-install> ')
                    if fault == 'boot-guidance' and row == 'U-esp-exact':
                        text = text.split('\n', 1)[1]
                else:
                    text = 'root@pax ~#'
                assert re.search(pat, text, re.M), (pat, text)
                return text

            def screen(self):
                assert self.confirmed
                return 'Shut down, remove the USB stick, then start from the upgraded disk.'

            @staticmethod
            def unwrapped(text):
                return text

            def kill(self):
                events.append((self.row, 'kill'))

        def line(m, text, row, scope=True):
            assert row == m.row
            if not scope:
                assert text == token
                m.confirmed = True
            m.last = text
            events.append((row, text))

        def install(stick, sym, _name, row):
            assert stick == (cfg['old'] if row == 'U-ordinary-newer' else cfg['new'])
            assert row in ('U-ordinary-newer', 'U-esp-install')
            events.append((row, 'fresh install'))

        def disks(**kw):
            assert kw['size'] in (2 * 1024**3, 4 * 1024**3)
            target.write_bytes(b'blank')

        def run_fixture(cmd, **kw):
            if cmd[0] == 'cp':
                shutil.copyfile(cmd[-2], cmd[-1])
            else:
                assert cmd[0] == 'mcopy' and cmd[-1] == '::/boot/pax'

        def read_kernel(img, path, output):
            assert img == target and path == '/boot/pax'
            bad = (fault == 'exact' and output.name == 'esp-kernel-back.elf') or (
                fault == 'ordinary' and output.name == 'ordinary-kernel-back.elf')
            output.write_bytes(b'wrong' if bad else (work/'new-kernel.elf').read_bytes())
            return output

        def check_short(_target, _work, _offset, _length, before, before_esp, row):
            assert row == 'U-esp-short' and (before, before_esp) == ('before', 'hash')
            events.append((row, 'logical comparator'))

        def login(m, row):
            assert row == m.row
            if m.installed_only:
                return f'kernel: {"wrong" if fault == "first-boot" else cfg["new_commit"]}\npax login: '
            return 'login: root'

        def red(row, why):
            raise Red(row + ': ' + why)

        with patch.object(sys, 'argv', ['upgrade-esp-guest.py', '--ordinary', '--return-path']), \
             patch.dict(source, {'checked_line': line, 'before_refusal': lambda *_: ('before', 'hash'),
                                 'check_refusal': check_short, 'limit_fat_free': lambda _, off, n: events.append((off, n))}), \
             patch.dict(guest.__dict__, dict(configure=lambda args: None, sticks=lambda: None, disks=disks,
                C=cfg, work=work, DISKS=disk_dir, Machine=Bench, login=login, run=run_fixture,
                install_from=install, esp_range=lambda _: (2097152, 67108864), esp_get=read_kernel, fail=red,
                check_witnesses=lambda _: None, poweroff=lambda m, row: events.append((row, 'poweroff')),
                passed=lambda row, _: events.append((row, 'passed')))):
            run()
        assert (2097152, 2) in events and (2097152, 3) in events
        assert (work/'U-ordinary-first-boot/wording-first-boot.txt').is_file()
        for row in ('U-esp-exact', 'U-stick-return', 'U-ordinary-newer'):
            assert events.index((row, token)) < events.index((row, 'poweroff')) < events.index((row, 'passed'))
            print(f'PASS stand-in {row}: reached its own checks after confirmation')


case()
for fault, expected in [('exact', 'U-esp-exact'), ('kind', 'U-stick-return'), ('ordinary', 'U-ordinary-newer'), ('boot-guidance', 'U-esp-exact'), ('first-boot', 'U-ordinary-first-boot')]:
    try:
        case(fault)
    except Red as error:
        assert str(error).startswith(expected + ':'), error
    else:
        raise AssertionError(f'{fault} skipped its failure check')
    print(f'PASS stand-in {expected}: planted failure refused')
