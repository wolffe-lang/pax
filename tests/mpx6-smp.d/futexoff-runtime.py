"""One measured word acquisition in a closed sys:202 hold per sample.

The first two reach at least round five against a real mmap. The third
keeps the first reserver off-lock until another caller has tried more
than four times. The fourth delays a live caller past the watchdog on
an already released word. Missing observations never count as zero.
"""
import re

ROWS = ('MM-FUTEX-OFFLOCK', 'MM-FUTEX-RESERVE', 'MM-FUTEX-PARK', 'MM-FUTEX-LATE', 'MM-FUTEX-ATOMIC')


def evaluate(text, n):
    lock, reserve, park, late, atomic = ROWS
    out = {r: [] for r in ROWS}
    samples = re.findall(r'^SMP-FUTEXOFF sample(.*)$', text, re.M)
    if len(samples) != 4 or any(not re.fullmatch(r'( \d+){25}', s) for s in samples):
        return {r: ['missing, duplicate or malformed sample'] for r in ROWS}
    for mode, line in enumerate(samples, 1):
        (tag, hz, owner, waiter, owner_key, key, rounds, reserved, off, takes, spins, locked, opened, hold,
         check, parked, deferred, passed, timeout, ready, done, waiting, matches, bad, mapped) = map(int, line.split())
        row = lock if mode <= 2 else reserve if mode == 3 else late
        if not (tag == mode and hz and 0 < owner <= n and 0 < waiter <= n and owner != waiter and
                owner_key == 9 and key == 202 and rounds >= (4 if mode <= 2 else 1) and reserved and
                matches and off and takes == 1 and opened and 0 < locked <= hold and
                (timeout, ready, done, waiting, bad, mapped) == (0, 1, 1, 0, 0, 1)):
            out[row].append(f'bad evidence for mode {mode}:{line}')
        elif mode <= 2 and (spins or locked * 1000 >= hz or hold * 1000 >= 20 * hz or off * 1000 < 24 * hz):
            out[lock].append(f'mode {mode}: spins={spins} locked={locked} hold={hold} off={off} hz={hz}')
        if check != int(mode == 1) or parked != int(mode == 1) or bad:
            out[park].append(f'mode {mode}: value check and park not in the acquiring hold')
        if mode == 3 and (deferred < 5 or passed):
            out[reserve].append(f'deferred={deferred} overtakes={passed}, want >=5 and 0')
        if mode == 4 and off * 10 < 101 * hz:
            out[late].append('late retake did not exceed ten seconds')
    if re.findall(r'^SMP-FUTEXOFF fifo.*$', text, re.M) != ['SMP-FUTEXOFF fifo 1 wakes 1 1 0 waits 0 0 changed -11']:
        out[park].append('FIFO, wake count, wait or changed value')
    if re.findall(r'^SMP-FUTEXOFF control.*$', text, re.M) != [f'SMP-FUTEXOFF control {i} wake 0 stream 8 pstream 8' for i in (3, 4)]:
        out[reserve].append('missing or failed stream/control return')
        out[late].append('missing or failed stream/control return')
    lines = re.findall(r'^SMP-FUTEXOFF atomic.*$', text, re.M)
    m = re.fullmatch(r'SMP-FUTEXOFF atomic edges 1 progress 1 again (\d+) match (\d+)', lines[0]) if len(lines) == 1 else None
    if not m or int(m[1]) + int(m[2]) != 8192:
        out[atomic].append('missing, duplicate or incomplete race, no writer progress or failed edge')
    elif int(m[2]):
        out[atomic].append('observed a value never stored')
    return out


def fixture(before=False):
    lines = []
    for m in range(1, 5):
        busy = before and m <= 2
        times = (10000000 if busy else 33000000000 if m == 4 else 300000000,
                 1, int(busy), 300000000 if busy else 3000, 300, 301000000 if busy else 30000)
        sample = (m, 3000000000, 1, 3, 9, 202, 4, 4, *times, int(m == 1), int(m == 1),
                  5 if m == 3 else 0, int(m == 3 and before), 0, 1, 1, 0, 4, 0, 1)
        lines.append('SMP-FUTEXOFF sample ' + ' '.join(map(str, sample)))
    return '\n'.join(lines) + ('\nSMP-FUTEXOFF fifo 1 wakes 1 1 0 waits 0 0 changed -11\n'
                               'SMP-FUTEXOFF atomic edges 1 progress 1 again 8192 match 0\n'
                               'SMP-FUTEXOFF control 3 wake 0 stream 8 pstream 8\nSMP-FUTEXOFF control 4 wake 0 stream 8 pstream 8\n')
