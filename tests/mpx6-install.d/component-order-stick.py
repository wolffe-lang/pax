#!/usr/bin/env python3
"""Boot a prepared pair whose stick image deliberately ranks two inputs lower.

    component-order-stick.py REPO WORK INSTALLED_STICK ROLLBACK_STICK EXPECTED_PLAN

Build the fixtures with real pax-release-order companions and a newer PAX
image epoch on ROLLBACK_STICK. EXPECTED_PLAN names each lower component,
with both revisions and both counts, one exact diagnostic per line. The
installed system starts from INSTALLED_STICK's original, higher records.
"""
import importlib.util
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
    if len(expected_lines) < 2 or any(not line.startswith('component downgrade: ') for line in expected_lines):
        guest.fail(row, 'the fixture must supply at least two named downgrades')
    guest.install_from(cfg['old'], cfg['sym_old'], 'order-install', row)
    m = guest.Machine(row, cfg['sym_new'], cfg['new'])
    try:
        m.upgrade_entry(row)
        guest.login(m, row)
        stick.checked_line(m, 'pax-install --upgrade', row)
        page = m.wait(r'^UPGRADE /dev/sdc .*$', row, 900, bad=guest.STOPPED)
        flat = m.unwrapped(page)
        for line in expected_lines:
            guest.need(flat, line, row)
        token = guest.token_of(flat, row)
        m.wait(r'pax-install> *$', row, 60, last=True)
        stick.checked_line(m, token, row, scope=False)
        m.wait(r'^Upgrade complete', row, 3600, bad=guest.STOPPED)
        m.wait(r'poweroff to power off', row, 120)
        guest.poweroff(m, row)
    finally:
        m.kill()
    guest.check_witnesses(row)
    guest.passed(row, 'every downgrade named before confirmation; completed only after the typed answer')


if __name__ == '__main__':
    main()
