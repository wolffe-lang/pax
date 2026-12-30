#!/usr/bin/env python3
"""Boot a prepared pair whose stick image deliberately ranks two inputs lower.

    component-order-stick.py REPO WORK INSTALLED_STICK ROLLBACK_STICK EXPECTED_PLAN

Build the fixtures with real pax-release-order companions and a newer PAX
image epoch on ROLLBACK_STICK. EXPECTED_PLAN names each lower component,
with both revisions and both counts, one exact diagnostic per line. The
installed system starts from INSTALLED_STICK's original, higher records.
"""
import importlib.util
import re
from pathlib import Path
import sys

sys.dont_write_bytecode = True
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import upgrade as guest

spec = importlib.util.spec_from_file_location('esp_guest', here/'upgrade-esp-guest.py')
stick = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stick)


def main():
    repo, work, old_stick, new_stick, expected = map(Path, sys.argv[1:])
    guest.configure(list(map(str, (repo, work, old_stick, new_stick))))
    guest.sticks()
    guest.TARGET['bytes'] = 4 * 1024**3
    guest.disks(size=guest.TARGET['bytes'])
    cfg = guest.C
    row = 'U-component-rollback'
    expected_lines = expected.read_text().splitlines()
    detailed = r'component downgrade: (\S+) ([0-9a-f]{40}) \([0-9]+\) -> ([0-9a-f]{40}) \([0-9]+\)'
    expected = [re.fullmatch(detailed, line) for line in expected_lines]
    if len(expected) < 2 or any(m is None for m in expected):
        guest.fail(row, 'the fixture must supply at least two named downgrades with revisions and ranks')
    screen_lines = [f'Downgrade: {name}, installed {before[:12]} -> USB {after[:12]}.'
                    for name, before, after in (m.groups() for m in expected)]
    guest.install_from(cfg['old'], cfg['sym_old'], 'order-install', row)
    m = guest.Machine(row, cfg['sym_new'], cfg['new'])
    try:
        m.upgrade_entry(row)
        guest.login(m, row)
        stick.checked_line(m, 'pax-install --upgrade', row)
        flat = guest.upgrade_confirmation(m, row)
        for line in screen_lines:
            guest.need(flat, line, row)
        token = guest.token_of(flat, row)
        m.wait(r'pax-install> *$', row, 60, last=True)
        stick.checked_line(m, token, row, scope=False)
        m.wait(r'^Upgrade complete', row, 3600, bad=guest.STOPPED)
        guest.upgrade_exit_prompt(m, row)
        guest.poweroff(m, row)
    finally:
        m.kill()
    guest.check_witnesses(row)
    guest.passed(row, 'every downgrade named before confirmation; completed only after the typed answer')


if __name__ == '__main__':
    main()
