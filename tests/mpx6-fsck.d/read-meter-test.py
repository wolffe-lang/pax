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

# The total includes runtime reads, but the payload counter includes only
# reads on the probe fd. The two can drift independently by even one byte.
STUB = '''import json, sys
from pathlib import Path
out = Path(sys.argv[1])
case = out.parent.name
full = sys.argv[-1] != '0'
payload = (8388608 + (case == 'extra-byte')) if full else 0
incidental = {'startup-drift': 1, 'runtime-reads': 282, 'over-budget': 4097}.get(case, 0) if full else 0
total = 28166 + payload + incidental
report = {} if case == 'missing' else {'rchar': 0 if case == 'zero' else total}
out.write_text(json.dumps(report))
print(payload)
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
        refusals = {
            'missing': 'missing rchar in peak report',
            'extra-byte': 'expected 8388608 payload bytes, measured 8388609',
            'zero': 'process read count below payload',
            'over-budget': 'process overhead differs by 4097 bytes, limit 4096',
        }
        for case in ('steady', 'startup-drift', 'runtime-reads', *refusals):
            result = subprocess.run([sys.executable, '-I', '-B', root / 'read-meter.py', root / case],
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if case in refusals:
                ok = result.returncode == 1 and result.stdout.strip() == 'FAIL F-read-meter: ' + refusals[case]
            else:
                ok = result.returncode == 0 and result.stdout.startswith('PASS F-read-meter: payload=8388608 ')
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
    print('PASS F-read-meter-control: missing and zero counters refused, incidental reads bounded, extra payload byte rejected')
    return 0


if __name__ == '__main__':
    sys.exit(main())
