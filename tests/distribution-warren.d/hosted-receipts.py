#!/usr/bin/env python3
"""Check receipts from the packed dev audit and the two Warren boots.

    hosted-receipts.py WARREN_COMMIT USB_DEFAULT_ROWS PS2_DEFAULT_ROWS < receipts.log

The caller supplies the Warren pin and default lists derived independently from that pinned
checkout. Concatenate the direct dev-only `tests/distribution` output and the direct
`tests/distribution-warren` output; require both commands' exit statuses separately.
This checks completeness of their receipts, not the image's provenance or boot itself.
"""
from collections import Counter
import re
import sys

ROW_LIST = re.compile(r'C[0-9]+[a-z]?(?:,C[0-9]+[a-z]?)*')
WARREN_ROW = re.compile(r'^(?:PASS|FAIL) (W[12](?:-C[0-9]+[a-z]?)?)\b')


def expectations(pin, usb, ps2):
    exact = {
        'I1': 'I1 PASS actual-image release corruption rejected by name',
        'W0 rows usb': f'PASS W0 rows: warren {pin} asks {usb} on the usb keyboard',
        'W0 rows ps2': f'PASS W0 rows: warren {pin} asks {ps2} on the ps2 keyboard',
        'Warren summary': (f"distribution-warren: PASS warren {pin} at the dev image's console, "
                           "legs bios-usb,uefi-ps2, rows warren's default for each leg's keyboard"),
    }
    patterns = {
        'I0': r'I0 PASS actual dev initramfs: .+',
        'W0 archive': (rf'PASS W0 archive: warren {pin} \(a pinned build\), /usr/bin/warren [1-9][0-9]* bytes '
                       r'sha256 [0-9a-f]{64}, static x86-64, the ISO boots this archive'),
        'W0 tree': (rf'PASS W0 tree: warren {pin} is version [^ ;]+; '
                    r"the image's warren, on this host, says so"),
    }
    for leg, fw, kbd, rows in (('W1', 'bios', 'usb', usb.split(',')), ('W2', 'uefi', 'ps2', ps2.split(','))):
        exact[leg] = f'PASS {leg} {fw} {kbd}: {len(rows)} rows asked, exit 0'
        for row in rows:
            patterns[f'{leg}-{row}'] = rf'PASS {leg}-{row} {fw} {kbd}:.*'
    return {**{key: re.compile(re.escape(line)) for key, line in exact.items()},
            **{key: re.compile(pattern) for key, pattern in patterns.items()}}


def check(lines, expected):
    seen = Counter()
    unexpected = set()
    for raw in lines:
        line = raw.rstrip('\r\n')
        for name, pattern in expected.items():
            if pattern.fullmatch(line):
                seen[name] += 1
                break
        else:
            row = WARREN_ROW.match(line)
            if row:
                unexpected.add(row[1])
            elif line.startswith(('PASS W0 ', 'FAIL W0 ', 'distribution-warren:', 'I0 PASS ', 'I1 PASS ')):
                unexpected.add('image or Warren identity')
    failures = []
    for name in sorted(expected):
        if seen[name] == 0:
            failures.append(f'FAIL {name}: missing receipt')
        elif seen[name] > 1:
            failures.append(f'FAIL {name}: duplicate receipt')
    failures.extend(f'FAIL {name}: unexpected or failed receipt' for name in sorted(unexpected))
    return failures


def main(args):
    if len(args) != 3 or not re.fullmatch(r'[0-9a-f]{40}', args[0]):
        print('FAIL expected Warren pin: supply a full lowercase commit and both keyboard lists')
        return 2
    pin, usb, ps2 = args
    for name, rows in (('USB', usb), ('PS2', ps2)):
        names = rows.split(',')
        if not ROW_LIST.fullmatch(rows) or len(set(names)) != len(names):
            print(f'FAIL expected rows: invalid {name} list')
            return 2
    failures = check(sys.stdin, expectations(pin, usb, ps2))
    for failure in failures:
        print(failure)
    if failures:
        return 1
    print('PASS hosted dev and Warren receipts')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
