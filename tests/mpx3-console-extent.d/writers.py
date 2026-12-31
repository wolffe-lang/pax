"""Keep diagnostic writes on the common route, and tty output separate.

This is a source census, not a pixel test. New direct calls, even inside an
already-listed function, need an explicit reason to join these counts. The
three tested decisions cover a first byte, an empty line and /dev/kmsg.
"""
from collections import Counter
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
CALL = re.compile(r'\b(screen\.put|serial\.put(?:_tty)?|kmsg\.console_level)\s*\(')
FUNCTION = re.compile(r'\bfn\s+(\w+)\s*\(')
EXPECTED = Counter({
    ('serial/serial.lu', 'put', 'screen.put'): 1,
    ('serial/serial.lu', 'put_tty', 'screen.put'): 1,
    ('console/console.lu', 'raw_out', 'serial.put_tty'): 1,
    ('console/console.lu', 'put_kernel', 'serial.put_tty'): 2,
    ('user/user.lu', 'write', 'serial.put_tty'): 2,
    ('log/log.lu', 'emit', 'serial.put'): 1,
    ('log/log.lu', 'end', 'serial.put'): 2,
    ('log/log.lu', 'inject', 'serial.put'): 3,
    ('log/log.lu', 'visible', 'kmsg.console_level'): 1,
    ('procfs/procfs.lu', 'make', 'kmsg.console_level'): 1,
    ('log/log.lu', 'emit', 'visible'): 1,
    ('log/log.lu', 'end', 'visible'): 1,
    ('log/log.lu', 'inject', 'visible'): 1,
})


def calls(kernel):
    found = Counter()
    for source in kernel.rglob('*.lu'):
        if source.name in ('kmain_displaycheck.lu', 'kmain_metal_screen.lu'):
            continue  # Standalone kernels drawing into synthetic framebuffers.
        code = re.sub(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"', ' ', source.read_text())
        name = '<module>'
        for part in re.split(r'(?=\bfn\s+\w+\s*\()', code):
            match = FUNCTION.match(part)
            if match:
                name = match[1]
            if source.name == 'log.lu' and name in ('emit', 'end', 'inject'):
                found['log/log.lu', name, 'visible'] += len(re.findall(r'\bvisible\s*\(', part))
            for target in CALL.findall(part):
                found[str(source.relative_to(kernel)), name, target] += 1
    return found


if __name__ == '__main__':
    actual = calls(ROOT / 'kernel')
    if actual != EXPECTED:
        sys.exit(f'FAIL vt.writers unexpected {actual - EXPECTED}; missing {EXPECTED - actual}')
    print('PASS vt.writers console diagnostics use one visibility decision')
