"""D-LIMINE-PIN: keep both boot files on the same fixed release as the host tool."""
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[2]
pin = dict(line.split('=', 1) for line in (root / 'boot/limine.pin').read_text().splitlines()
           if line and not line.startswith('#'))
version = pin['LIMINE_VERSION']
errors = []
# 12.9.3 fixed missing high mappings, 12.10 bounded VT-d waits and
# 12.11.2 completed the fix for firmware reporting unusable GOP modes.
if tuple(map(int, version.split('.'))) < (12, 11, 2):
    errors.append(f'{version} predates the boot fixes')
if not pin['LIMINE_URL'].endswith(f'/v{version}/limine-binary.tar.gz'):
    errors.append('archive URL disagrees with the pin')
for name in ('mpx6-disktools.d/fixture.py', 'mpx6-install.d/install.py', 'mpx6-install.d/metal.py'):
    source = (root / 'tests' / name).read_text()
    if re.search(r'limine-\d+\.\d+', source):
        errors.append(f'{name} hardcodes a loader cache directory')
if errors:
    sys.exit('FAIL D-LIMINE-PIN: ' + '; '.join(errors))
print(f'PASS D-LIMINE-PIN: Limine {version}, no fixed cache directories')
