#!/usr/bin/env python3
"""Check the rollback menu-to-receipt window on an offline signed kernel trial.

Use the same six arguments as kernel-rescue.py. The clean run includes two
real init panics, the third attempt's rollback, and a restart into A. Replay
the durable prefix ending at the last ESP flush, before the final receipt.
The test image runs pax-boot directly, not a normal installed login session.
A setup failure is not evidence that a failed candidate was rearmed.
"""
import argparse
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
STATE = '/var/lib/pax-boot/state'
ATTEMPTS = '/var/lib/pax-boot/attempts'
LOG = '/var/log/pax-boot.log'
CONFIG = '/boot/limine/limine.conf'
FAULT = ' pax.panicat=init'
BOOT = '/usr/lib/pax-boot/pax-boot'


def classify(state, menu, before, after, a, b, attempts):
    """The exact bad state is a test failure. Everything else must be a proven recovery."""
    lines = state.splitlines()
    need(f'conf {sha(menu)}' in lines and 'pending -' in lines, 'unsettled menu receipt')
    need(f'confirmed {a}' in lines and a != b, 'lost confirmed identity')
    if menu == before:
        need(f'trial {b}' in lines and 'failed -' in lines and attempts == b'11100000', 'unexpected open trial')
        return False
    need(menu == after and f'failed {b}' in lines and 'trial -' in lines and not attempts, 'unknown outcome')
    return True


def cut_state(state, before, after, a, b):
    for line in (f'pending {sha(after)}', f'conf {sha(before)}', f'trial {b}', 'failed -', f'confirmed {a}'):
        need(state.splitlines().count(line) == 1, 'not the rollback publication window: ' + line)
    need(before != after, 'indistinguishable menus')


def result(tag, ok):
    print(('PASS' if ok else 'FAIL') + ' K-ROLLBACK-REPLAY-' + tag, flush=True)
    return ok


def host():
    """The real paxfat completes the replacement; its caller sees an error before writing the final receipt."""
    c = pb['Case']('host')
    archive = pb['blob']('rescue', 1 << 20)
    c.root.rescue('1-1', archive)
    need(c.action()[0] == 0 and c.action('confirm')[0] == 0, 'host adoption')
    after = c.conf().encode()
    c.commit('2-1')
    need(c.action()[0] == 0 and c.boot_into('2-1'), 'host trial')
    before = c.conf().encode()
    att = c.root.path / ATTEMPTS[1:]
    att.write_bytes(b'11100000')
    wrapper = c.tools / 'paxfat'
    original = wrapper.read_bytes()
    wrapper.write_text('''#!/bin/sh
d=$(dirname "$0")
if [ "$3" = replace ] && [ "$6" = /boot/limine/limine.conf ]; then
    if [ ! -f "$d/stop-before" ]; then
        "$d/paxfat.real" "$@" || exit 98
        echo replaced >"$d/done"
    fi
    exit 99
fi
exec "$d/paxfat.real" "$@"
''')
    marker = c.tools / 'stop-before'
    marker.touch()
    a, b = sha(c.k['1-1']), sha(c.k['2-1'])
    for phase in ('before', 'after'):
        r = c.action('rollback')
        need(r[0] == 1 and 'paxfat replace' in r[2] and 'exited 99' in r[2], f'host {phase} cut: {r!r}')
        cut_state(c.state(), before, after, a, b)
        need(c.conf().encode() == (before if phase == 'before' else after), 'host switch')
        (c.d / (phase + '.state')).write_text(c.state())
        if phase == 'before':
            marker.unlink()
    need((c.tools / 'done').read_text() == 'replaced\n', 'real replace did not finish')
    wrapper.write_bytes(original)
    need(c.boot_into('1-1'), 'old default missing')
    first = c.action('boot')
    second = c.action('sync')
    (c.d / 'sync.txt').write_text(repr((first, second)) + '\n')
    (c.d / 'replay.state').write_text(c.state())
    need(not pb['rescue_pair'](c, '1-1', '1-1', archive), 'host rescue changed')
    ok = classify(c.state(), c.conf().encode(), before, after, a, b, att.read_bytes() if att.exists() else b'')
    need(('trial-failed' in second[2] and second[0] == 1) if ok else second[0] == first[0] == 0, 'host sync')
    print(f'WITNESS host A={a} B={b} published={sha(after)} after-sync={sha(c.conf().encode())}', flush=True)
    return result('host', ok)


def read_root(root, path, optional=False):
    p = subprocess.run(['debugfs', '-R', 'cat ' + path, root], capture_output=True, check=True, timeout=30)
    if not p.stdout:
        need(optional and b'File not found' in p.stderr, f'cannot read {path}: {p.stderr!r}')
    return p.stdout


def add_test_word(root, disk, d):
    # Like the counted-trial rows, append only the panic request to the first
    # boot's base command line. No receipt or menu is edited after B is staged.
    state = read_root(root, STATE)
    need(state.endswith(b' rootfstype=ext3 rw\n'), 'unexpected installer command line')
    word = kr['write'](d / 'with-word.txt', state[:-1] + FAULT.encode() + b'\n')
    run('debugfs', '-w', '-R', 'rm ' + STATE, root)
    run('debugfs', '-w', '-R', f'write {word} {STATE}', root)
    need(read_root(root, STATE) == word.read_bytes(), 'panic word missing')
    run('e2fsck', '-fn', root)
    with disk.open('r+b') as out, root.open('rb') as src:
        out.seek(pb['ROOT_START'])
        shutil.copyfileobj(src, out)


def snapshot(d, disk, tag, a, rescue, replay=False):
    esp = pb['Esp'](disk)
    try:
        menu = esp.read(CONFIG)
        need(esp.read('/boot/pax') == a and esp.read(kr['ARCHIVE']) == rescue, 'confirmed assets changed')
        entry = pb['entry_fields'](menu.decode(), 'PAX rescue')
        need(entry['path'] == 'boot():/boot/pax' and entry['module_path'] == 'boot():' + kr['ARCHIVE']
             and entry['cmdline'] == 'pax.rescue pax.kernel=' + sha(a)[:16], 'wrong recovery selection')
    finally:
        esp.f.close()
    root = d / 'copy.img'
    with disk.open('rb') as src, root.open('wb') as dst:
        src.seek(pb['ROOT_START'])
        for _ in range(kr['ROOT_BYTES'] >> 20):
            dst.write(src.read(1 << 20))
    need(root.stat().st_size == kr['ROOT_BYTES'], 'short root')
    if replay:
        info = run('dumpe2fs', '-h', root)
        (d / 'cut-super.txt').write_bytes(info)
        need(b'needs_recovery' in info, 'cut did not leave a mounted root')
        # This is a separate copy, not the disk PAX will boot.
        p = subprocess.run(['e2fsck', '-fy', '-E', 'journal_only', root], capture_output=True, timeout=60)
        (d / 'linux-replay.txt').write_bytes(p.stdout + p.stderr)
        need(p.returncode in (0, 1), 'independent journal replay')
    run('e2fsck', '-fn', root)
    for name, path in [('current', '/var/lib/paxage/current'), ('db', '/var/lib/paxage/generations/2/db.pxg')]:
        need(read_root(root, path) == (d / f'{name}2.txt').read_bytes(), f'{tag}: package {name} changed')
    state = read_root(root, STATE).decode()
    attempts = read_root(root, ATTEMPTS, True)
    (d / (tag + '.menu')).write_bytes(menu)
    (d / (tag + '.state')).write_text(state)
    (d / (tag + '.attempts')).write_bytes(attempts)
    (d / (tag + '.log')).write_bytes(read_root(root, LOG, True))
    print(f'STATE {d.name} {tag} menu={sha(menu)} attempts={attempts!r}', flush=True)
    return state, menu, attempts


def trace(d, disk, fw, ha, hb):
    """Trace a complete rollback first, without guessing a cut time from serial output."""
    path = d / 'clean'
    path.mkdir()
    server = FlushDisk(disk, path / 'nbd.sock')
    server.start()
    machine = pb['Machine'](path, fw, disk, nbd=server.path)
    try:
        need(machine.wait(r'^halt$', 420), 'clean boot did not halt: ' + pb['tail'](machine))
    finally:
        machine.quit()
        server.join(10)
    text = machine.text()
    need(not server.is_alive() and not server.error and server.epochs, f'NBD: {server.error}')
    need(pb['shas_of'](text) == [hb, hb, hb, ha], 'clean boot identities')
    need(text.count('testwords: pax.panicat=init') == 2 and text.count(pb['RESTARTED']) == 2,
         'two independent init panics required')
    need('trial: attempt 3 of 3; the first program is pax-boot\'s rollback' in text and
         'trial: pax-boot\'s rollback ended; restart' in text and 'trial-failed:' in text, 'clean rollback')
    print(f'TRACE {fw} epochs={len(server.epochs)} {server.stats}', flush=True)
    return server.epochs


def publish_cut(source, cut, epochs, before, after):
    """Retain the complete disk up to the final rollback ESP flush, before the root receipt."""
    start, end = pb['ESP_START'], pb['ROOT_START']
    esp = [i for i, epoch in enumerate(epochs) if any(start <= s * 512 < end for s, _ in epoch)]
    need(esp and esp[-1] < len(epochs) - 1, 'no durable gap after ESP update')
    shutil.copyfile(source, cut)
    switched = None
    with cut.open('r+b', buffering=0) as dst:
        for i, epoch in enumerate(epochs[:esp[-1] + 1]):
            for sector, data in epoch:
                dst.seek(sector * 512)
                dst.write(data)
            if i in esp:
                volume = pb['Esp'](cut)
                try:
                    menu = volume.read(CONFIG)
                finally:
                    volume.f.close()
                need(menu in (before, after), 'unknown menu at a durable boundary')
                if switched is None and menu == after:
                    switched = i
                if switched is not None:
                    need(menu == after, 'menu reverted during rollback')
    need(switched is not None, 'no published rollback menu')
    return switched, esp[-1]


def boot_once(d, disk, fw, first, tag, rescue=False, stop_early=False):
    path = d / tag
    path.mkdir()
    machine = pb['Machine'](path, fw, disk)
    try:
        if rescue:
            need(machine.wait('PAX rescue 1-1', 120), 'no rescue menu')
            count = len(pb['kernel_entries']((d / 'replayed.menu').read_text()))
            for key in ['down'] * count + ['ret']:
                machine.hmp('sendkey ' + key)
        line = machine.wait(pb['KERNEL_LINE'].pattern, 180)
        need(line and line.group(1) == first, f'{tag}: wrong kernel')
        if not stop_early:
            need(machine.wait(r'^halt$', 240), f'{tag}: no halt')
    finally:
        machine.quit()
    text = machine.text()
    need(pb['shas_of'](text) == [first], f'{tag}: unexpected reboot')
    if rescue:
        kr['archive_identity'](text, first)
    return text


def leg(args, fw, inputs, a, b, rescue):
    d = args.work / fw
    d.mkdir()
    disk = d / 'trial.img'
    efi, bios = [(args.limine / p).read_bytes() for p in ('BOOTX64.EFI', 'limine-bios.sys')]
    uuid = pb['make_disk'](d, disk, 'rollback-' + fw, a, efi, bios, root_mib=kr['ROOT_BYTES'] >> 20)
    run(args.limine / 'limine', 'bios-install', disk, '3')
    tree = d / 'tree'
    for name, data in [('usr/lib/limine/BOOTX64.EFI', efi), ('usr/lib/limine/limine-bios.sys', bios),
                       ('usr/lib/pax-rescue/1-1/pax-rescue.cpio', rescue),
                       ('etc/pax-run', f'{BOOT} boot\n{BOOT} sync\n{BOOT} status\n'.encode())]:
        kr['write'](tree / name, data)
    for rel in (BOOT, '/bin/paxfat', '/bin/paxgpt'):
        dest = tree / rel[1:]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(args.bin / dest.name, dest)
    (tree / 'tmp').mkdir()
    (tree / 'tmp').chmod(0o1777)
    (tree / 'var/log').mkdir(parents=True)
    run(args.bin / 'paxext2', '--from', tree, '--label', 'pax-root', '--seed', 'replay-' + fw,
        '--journal', '1024', '--offset', pb['ROOT_START'], kr['ROOT_BYTES'], disk)
    ha, hb = sha(a), sha(b)
    for n, (iso, manifest) in enumerate(inputs, 1):
        kr['stage'](args, fw, disk, d, n, iso, ha)
        selected = kr['inspect'](disk, d, n, uuid, manifest, a, b, rescue, extra=FAULT if n == 2 else '')
        need(selected == ha, 'wrong rescue before trial')
        if n == 1:
            add_test_word(d / 'root.img', disk, d)
    before = (d / 'menu2.txt').read_bytes()
    clean, cut = d / 'clean.img', d / 'cut.img'
    shutil.copyfile(disk, clean)
    epochs = trace(d, clean, fw, ha, hb)
    state, after, attempts = snapshot(d, clean, 'complete', a, rescue)
    need(classify(state, after, before, after, ha, hb, attempts), 'clean rollback not stable')
    need([t for t, _, _ in pb['kernel_entries'](after.decode())] == ['PAX 1-1'] and b'pax.trial' not in after,
         'clean rollback did not restore A alone')
    switched, last = publish_cut(disk, cut, epochs, before, after)
    state, menu, attempts = snapshot(d, cut, 'cut', a, rescue, replay=True)
    need(menu == after and attempts == b'11100000', 'wrong cut epoch')
    cut_state(state, before, after, ha, hb)
    print(f'PASS K-ROLLBACK-CUT-{fw} switch={switched} last-esp={last} total={len(epochs)}', flush=True)
    text = boot_once(d, cut, fw, ha, 'replay')
    need('on /: ext3, read-write, data=ordered' in text and f'run 1: {BOOT} boot' in text and
         f'run 2: {BOOT} sync' in text and f'run 3: {BOOT} status' in text, 'missing sync or mount')
    if not re.search(rb'^Journal start:\s+0$', (d / 'cut-super.txt').read_bytes(), re.M):
        need('recovery complete' in text, 'missing PAX journal replay')
    state, menu, attempts = snapshot(d, cut, 'replayed', a, rescue)
    ok = classify(state, menu, before, after, ha, hb, attempts)
    need(('trial-failed:' in text) if ok else ('boot PAX 2-1 default (trial)' in text), 'unexplained sync result')
    boot_once(d, cut, fw, ha, 'rescue', rescue=True)
    second = boot_once(d, cut, fw, ha if ok else hb, 'again', stop_early=not ok)
    if ok:
        need('trial-failed:' in second, 'failed kernel retry not refused')
        state2, menu2, att2 = snapshot(d, cut, 'again', a, rescue)
        need((state, menu, attempts) == (state2, menu2, att2), 'second replay changed the rollback')
    print(f'WITNESS {fw} A={ha} B={hb} published={sha(after)} after-sync={sha(menu)} '
          f'next={pb["shas_of"](second)[0]}', flush=True)
    return result(fw, ok)


def selftest():
    a, b = 'a' * 64, 'b' * 64
    before, after = b'trial', b'rollback'
    pending = f'pending {sha(after)}\nconf {sha(before)}\ntrial {b}\nfailed -\nconfirmed {a}\n'
    cut_state(pending, before, after, a, b)
    for bad in (pending.replace('pending ', 'missing '), pending.replace('trial ', 'trial - '), pending + 'failed -\n'):
        try:
            cut_state(bad, before, after, a, b)
        except ValueError:
            continue
        raise ValueError('accepted an unrelated cut')
    good = f'pending -\nconf {sha(after)}\ntrial -\nfailed {b}\nconfirmed {a}\n'
    need(classify(good, after, before, after, a, b, b''), 'clean control missed')
    broken = pending.replace('pending ' + sha(after), 'pending -')
    return int(not result('plant', classify(broken, before, before, after, a, b, b'11100000')))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('work', 'limine', 'bin', 'a', 'b', 'fixtures'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--selftest', action='store_true')
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    args.work.mkdir()
    a, b = args.a.read_bytes(), args.b.read_bytes()
    kr['write'](args.work / 'fstab', b'/dev/vda2 /mnt/target ext3 defaults 0 2\n')
    release = kr['write'](args.work / 'release', b'PAX rescue 1-1\nScripted test archive\n')
    rescue = kr['archive'](args.work, 'rescue', ['/bin/pax-rescue banner', '/bin/pxg version'],
                           [args.bin / p for p in ('pax-rescue', 'paxgpt', 'pxg')],
                           [f'/etc/pax-rescue-release={release}:644']).read_bytes()
    inputs = [kr['prepare'](args, n) for n in (1, 2)]
    good = True
    for tag in ('host', 'bios', 'uefi'):
        try:
            passed = host() if tag == 'host' else leg(args, tag, inputs, a, b, rescue)
            good = good and passed
        except Exception as exc:
            print(f'ERROR K-ROLLBACK-SETUP-{tag} {exc!r}', flush=True)
            good = False
    return int(not good)


if __name__ == '__main__':
    # pax-boot.py's module-level paths: executable, work and disk tools.
    argv = sys.argv[:]
    sys.argv[1:4] = [str(Path(argv[3]) / 'pax-boot'), argv[1], argv[3]]
    pb = runpy.run_path(str(HERE / 'pax-boot.py'))
    sys.argv[:] = argv
    kr = runpy.run_path(str(HERE / 'kernel-rescue.py'), init_globals={'boot': pb})
    FlushDisk = runpy.run_path(str(HERE / 'flushdisk.py'))['FlushDisk']
    sha, need, run = kr['sha'], kr['need'], kr['run']
    sys.exit(main())
