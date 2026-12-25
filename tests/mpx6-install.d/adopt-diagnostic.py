#!/usr/bin/env python3
"""Judge the disposable native-open/adopt matrix without blurring the two."""
import argparse
import os
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).parent
# The confirmed suite's accelerator and bound multiplier (tests/mpx6-confirm); alone: KVM, its bounds.
ACCEL = os.environ.get('PAX_CONFIRM_ACCEL', 'kvm')
FACTOR = int(os.environ.get('PAX_CONFIRM_FACTOR', '1'))
D = runpy.run_path(str(HERE/'disk-screen.py'))
E = runpy.run_path(str(HERE/'confirm-screen.py'))
FLAGS = {'ro-x': 657536, 'rw-x': 657538, 'ro-n': 657408, 'rw-n': 657410}


def records(text, name, key):
    result = {}
    for line in text.splitlines():
        if not line.startswith(name+' '):
            continue
        fields = line.split()[1:]
        row = dict(x.split('=', 1) for x in fields)
        k = tuple(row[n] for n in key)
        if len(row) != len(fields) or k in result:
            raise ValueError(f'duplicate or malformed {name} row {line}')
        result[k] = row
    return result


def numbers(row, fields):
    return tuple(int(row[field]) for field in fields)


def judge(state, text):
    keys = ('state', 'mode', 'origin')
    native = records(text, 'OPEN', keys)
    adopt = records(text, 'ADOPT', keys)
    intended = {(state, mode, origin) for mode in FLAGS for origin in ('local', 'inherited')}
    if set(native) != intended or set(adopt) != intended:
        raise RuntimeError(f'not all open/adopt attempts present: open={set(native)} adopt={set(adopt)}')
    base = {(state, mode) for mode in FLAGS}
    subkeys = ('state', 'mode')
    parent = records(text, 'PARENT', subkeys)
    child = records(text, 'ALONE', subkeys)
    release = records(text, 'AFTER', subkeys)
    inherited = records(text, 'INHERITED_EXIT', subkeys)
    fixture = f'FIXTURE state={state} mounted={str(state=="mounted").lower()} target=/dev/vda bytes=268435456'
    if text.splitlines().count(fixture) != 1 or set(inherited) != base:
        raise RuntimeError('no exact mount-state and inherited-case census')
    if any(not set(x) <= base for x in (parent, child, release)):
        raise RuntimeError('unexpected handoff output')
    bad = 0

    def fail(phase, mode, why):
        nonlocal bad
        print(f'FAIL I-confirm-ADOPT-{phase} {state} {mode}: {why}', flush=True)
        bad += 1

    for mode, flags in FLAGS.items():
        exclusive = mode.endswith('-x')
        blocked = state == 'mounted' and exclusive
        for origin in ('local','inherited'):
            k = (state, mode, origin)
            o, a = native[k], adopt[k]
            rv, raw, errno = numbers(o, ('ret','raw','errno'))
            desc, pre, handle, post = numbers(a, ('raw','fdflags','handle','postflags'))
            if numbers(o, ('flags',)) != (flags,) or numbers(a, ('flags',)) != (flags,):
                fail('OPEN', mode, f'{origin} wrong flags: {o} {a}')
                continue
            if rv < 0:
                if (rv, raw, errno) != (-1,-errno,errno) or errno == 0 or not blocked or errno != 16:
                    fail('OPEN', mode, f'{origin}: expected {"EBUSY" if blocked else "success"}, observed {o}')
                if (a['result'],desc,pre,handle,post) != ('skipped',-1,-1,-1,-1):
                    fail('ADOPT', mode, f'{origin}: open failed but adoption not skipped: {a}')
            else:
                if blocked or rv < 3 or raw != rv or errno != 0:
                    fail('OPEN', mode, f'{origin}: unexpected native result: {o}')
                if origin == 'local':
                    ok = (a['result'],desc,pre,handle,post) == ('io',rv,1,-1,1)
                else:
                    ok = (a['result'],desc,pre,post) == ('ok',9,0,1) and handle >= 3
                if not ok:
                    fail('ADOPT', mode, f'{origin}: unexpected fs_adopt result: {a}')
        k = (state, mode)
        inherited_ok = adopt[(*k, 'inherited')]['result'] == 'ok'
        if numbers(inherited[k],('code',)) != (0,):
            fail('HANDOFF', mode, f'nonzero diagnostic child status: {inherited[k]}')
        if not inherited_ok:
            if any(k in observed for observed in (parent,child,release)):
                fail('HANDOFF', mode, 'observed a handoff on a descriptor not adopted')
            continue
        if not all(k in observed for observed in (parent,child,release)):
            fail('HANDOFF', mode, 'missing parent, last-child, or release witness')
            continue
        busy = 16 if exclusive or state == 'mounted' else 0
        mount_errno = 16 if state == 'idle' and exclusive else -1
        expected_after = 16 if state == 'mounted' else 0
        ok = (numbers(parent[k], ('offset','adopted_closed')) == (8192,1)
              and numbers(child[k], ('fdflags','initial','current','contender_errno','mount_errno'))
              == (0,4096,8192,busy,mount_errno)
              and numbers(release[k], ('child_status','flags','errno')) == (0,657536,expected_after))
        rret, rraw = numbers(release[k], ('ret','raw'))
        ok = ok and ((rret,rraw) == (-1,-16) if expected_after else rret >= 3 and rraw == rret)
        if not ok:
            fail('HANDOFF', mode, f'{parent[k]} {child[k]} {release[k]}')
    if not bad and text.splitlines().count(f'MATRIX state={state} errors=0') != 1:
        raise RuntimeError('missing completion marker from the actual guest')
    return bad == 0


def boot(repo, here, stick, disk, kernel):
    log = here/'session.log'
    with (here/'halt.log').open('wb') as receipt:
        child = subprocess.run([str(repo/'tools/qemu-halt'), '--firmware', 'bios', '--boot-ahci',
                                '--elf', str(kernel), '--accel', ACCEL, '--serial', str(log),
                                '--timeout', str(90 * FACTOR), '--marker', 'halt', '--no-screen',
                                '--drive', f'{disk};serial=SCREEN-DATA', str(stick)],
                               stdout=receipt, stderr=receipt, timeout=230 * FACTOR)
    meta = log.with_suffix('.log.meta').read_text()
    halt = (here/'halt.log').read_text()
    if (child.returncode or f'accel: {ACCEL}' not in meta.splitlines()
            or f' -accel {ACCEL} ' not in meta or 'firmware: bios' not in meta.splitlines()
            or 'qemu-halt: HALTED in pax_halt ' not in halt or log.with_suffix('.log.typed').exists()):
        raise RuntimeError(f'no verified {ACCEL} halt without typed input')
    return log.read_text().replace('\r\n', '\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'work', 'checker', 'dt', 'mount', 'kernel', 'limine', 'native'):
        p.add_argument(name, type=Path)
    p.add_argument('--state', choices=('idle','mounted'), required=True)
    a = p.parse_args()
    state = a.state
    here = a.work/state
    prefix = '/bin/mount -o ro /dev/vda1 /mnt\n' if state == 'mounted' else ''
    command = prefix+f'/bin/pax-adopt-diagnostic {state}\n'
    stick, _, disk, _, _, _ = D['fixture'](
        a.repo, here, a.checker, a.dt, a.mount, a.kernel, a.limine,
        visits=0, include_installer=False, run_prefix=command,
        extra_paths=(f'/bin/pax-adopt-diagnostic={a.checker / "pax-adopt-diagnostic"}:755',
                     f'/bin/adopt-diagnostic-native={a.native}:755'))
    before = E['digests'](here, 'before.sha256', (stick,disk))
    try:
        text = boot(a.repo, here, stick, disk, a.kernel)
        after = E['digests'](here, 'after.sha256', (stick,disk))
    finally:
        D['publish_guest'](state, here)
    for line in text.splitlines():
        if line.startswith(('FIXTURE ', 'OPEN ', 'ADOPT ', 'PARENT ', 'ALONE ', 'AFTER ',
                            'INHERITED_EXIT ', 'MATRIX ', 'DIAGNOSTIC ', 'error:')):
            print(line, flush=True)
    if before != after:
        raise RuntimeError('whole disk digests changed')
    if not judge(state, text):
        return 1
    print(f'VERIFIED I-confirm-ADOPT-DIAGNOSTIC {state} eight open and adoption attempts; images unchanged', flush=True)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (AssertionError, KeyError, OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
        print(f'FAIL I-confirm-ADOPT-SETUP: {e}', file=sys.stderr, flush=True)
        sys.exit(2)
