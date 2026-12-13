#!/usr/bin/env python3
"""Exercise the meter's refusal paths and distinguish startup I/O from a payload error."""
import io
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

# The two observed totals were 28166 and 8416774. Another zero-length
# invocation read 28165 instead. Only the startup total in the very same
# child as the payload belongs in the subtraction.
STUB = '''import json, sys
from pathlib import Path
out = Path(sys.argv[1])
case = out.parent.name
empty = 28165 if case == 'startup-drift' else 28166
full = 8416774 + (case == 'extra-byte')
report = {} if case == 'missing' else {'rchar': empty if 'count=0' in sys.argv else full}
out.write_text(json.dumps(report))
print(28166)
'''


def main():
    here = Path(__file__).resolve().parent
    work = Path(sys.argv[1])
    work.mkdir(parents=True, exist_ok=True)
    failed = []
    with TemporaryDirectory(dir=work) as tmp:
        root = Path(tmp)
        shutil.copyfile(here / 'read-meter.py', root / 'read-meter.py')
        (root / 'peak.py').write_text(STUB)
        for case in ('missing', 'steady', 'startup-drift', 'extra-byte'):
            result = subprocess.run([sys.executable, '-I', '-B', root / 'read-meter.py', root / case],
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if case == 'missing':
                ok = result.returncode == 1 and result.stdout.strip() == 'FAIL F-read-meter: missing rchar in peak report'
            elif case == 'extra-byte':
                ok = result.returncode == 1 and result.stdout.strip() == 'FAIL F-read-meter: expected 8388608 bytes, measured 8388609'
            else:
                ok = result.returncode == 0 and result.stdout.strip().endswith('delta 8388608')
            if not ok:
                failed.append(case)
    reads = runpy.run_path(str(here / 'peak.py'))['reads']
    with patch('builtins.open', return_value=io.BytesIO(b'wchar: 100\n')):
        try:
            reads()
        except ValueError as error:
            if str(error) != 'missing rchar in /proc/self/io':
                failed.append('proc-diagnostic')
        except KeyError:
            failed.append('proc-key-error')
        else:
            failed.append('proc-accepted')
    if failed:
        print('FAIL F-read-meter-control: ' + ', '.join(failed))
        return 1
    print('PASS F-read-meter-control: missing counters refused, startup drift accepted, extra byte rejected')
    return 0


if __name__ == '__main__':
    sys.exit(main())
