"""The good trial's durable boundaries, loaded by rollback-replay.py --confirm.

An interrupted confirmation is neither a rollback nor a fresh trial. Select
whole disk prefixes from a successful boot. Score each independently, once
per firmware. The setup, refusal checks or a missing boundary cannot serve
as the predicted failure of either replay.
"""
import json
import os
import re
import shutil

pb, kr = rr['pb'], rr['kr']
sha, need, run = rr['sha'], rr['need'], rr['run']
BOOT, CONFIG = rr['BOOT'], rr['CONFIG']
ROWS = ('published', 'cleanup')
SPENT = b'10000000'


def host_refusals():
    """Real successful FAT switch; withhold the receipt by failing its caller."""
    c = pb['Case']('confirm-guards')
    c.root.rescue('1-1', pb['blob']('rescue', 1 << 20))
    need(c.action()[0] == c.action('confirm')[0] == 0, 'adoption')
    c.commit('2-1')
    need(c.action()[0] == 0 and c.boot_into('2-1'), 'arm')
    att = c.root.path / rr['ATTEMPTS'][1:]
    att.write_bytes(SPENT)
    tool = c.tools / 'paxfat'
    saved = tool.read_bytes()
    tool.write_text('''#!/bin/sh
"$(dirname "$0")/paxfat.real" "$@" || exit 98
if [ "$3" = replace ] && [ "$6" = /boot/limine/limine.conf ]; then exit 99; fi
exit 0
''')
    rc, _, msg = c.action('confirm')
    tool.write_bytes(saved)
    need(rc == 1 and 'exited 99' in msg and 'pax.trial=' not in c.conf()
         and 'pending ' + sha(c.conf().encode()) in c.state().splitlines(), 'no published confirmation')

    def refuse(reason):
        before = c.digest(), c.state(), att.read_bytes()
        for verb in ('sync', 'boot'):
            rc, _, msg = c.action(verb)
            need(rc == 1 and reason in msg and before == (c.digest(), c.state(), att.read_bytes()),
                 f'{verb} did not refuse without mutation: {msg}')

    refuse('confirmation-pending')  # an offline root, even with B's command line
    need(c.boot_into('1-1'), 'previous entry missing')
    refuse('confirmation-pending')
    c.commit('2-1')
    refuse('generation mismatch')
    edit = kr['write'](c.d / 'edited', c.conf().encode() + b'\n')
    pb['fat']('replace', c.img, edit, CONFIG)
    refuse('boot-config-modified')
    print('GUARD offline sync previous generation edited-menu unchanged', flush=True)


def trust(root):
    base = '/var/lib/paxage/trust'
    pointer = rr['read_root'](root, base + '/current')
    current = json.loads(pointer)
    base += '/g' + str(current['generation'])
    header = rr['read_root'](root, base + '/state.json')
    need(sha(header) == current['hash'], 'trust header')
    for role in ('root', 'timestamp', 'snapshot', 'targets'):
        data = rr['read_root'](root, f'{base}/{role}.json')
        need(sha(data) == json.loads(header)[role + '_hash'], 'trust ' + role)
    return sha(pointer)


def boot(d, image, fw, tag, expected, previous=False):
    path = d / tag
    path.mkdir()
    server = rr['FlushDisk'](image, path / 'n.sock')
    server.start()
    m = pb['Machine'](path, fw, image, nbd=server.path)
    try:
        if previous:
            need(m.wait('PAX rescue 1-1', 120), 'no menu')
            for key in ('down', 'ret'):
                m.hmp('sendkey ' + key)
        need(m.wait(r'^halt$', 420), 'no guest end: ' + pb['tail'](m))
    finally:
        m.quit()
        server.join(10)
    text = m.text()
    need(not server.is_alive() and not server.error and server.epochs, f'NBD {server.error}')
    need(pb['shas_of'](text) == [expected] and 'on /: ext3, read-write, data=ordered' in text
         and f'run 1: {BOOT} boot' in text and f'run 2: {BOOT} status' in text
         and 'PANIC' not in text and 'halt' in text.splitlines(), f'{tag}: wrong boot')
    print(f'BOOT {fw} {tag} sha256={expected} epochs={len(server.epochs)}', flush=True)
    return text, server.epochs


def esp_writes(epochs):
    return sum(pb['ESP_START'] <= sector * 512 < pb['ROOT_START'] for epoch in epochs for sector, _ in epoch)


def leg(args, fw, inputs, a, b, rescue):
    d, disk = rr['signed_trial'](args, fw, inputs, a, b, rescue, panic=False)
    anchor = trust(d / 'root.img')
    ha, hb = sha(a), sha(b)
    before = (d / 'menu2.txt').read_bytes()
    after = before.replace(b' pax.trial=3\n', b'\n')
    need(before != after, 'trial word missing')
    prior = (d / 'state2.txt').read_text()
    pending = prior.replace('pending -\n', 'pending ' + sha(after) + '\n')
    final = prior.replace('confirmed ' + ha, 'confirmed ' + hb).replace('trial ' + hb, 'trial -').replace(
        'conf ' + sha(before), 'conf ' + sha(after))
    need('failed -' in final.splitlines() and 'pending -' in final.splitlines(), 'not a clean generation')
    # A later sync can refresh rescue to the now-confirmed B. It is not part of replay.
    refreshed = after.replace(b'path: boot():/boot/pax\n    module_path:',
                              b'path: boot():/boot/pax-2-1\n    module_path:').replace(
        b'pax.rescue pax.kernel=' + ha[:16].encode(), b'pax.rescue pax.kernel=' + hb[:16].encode())
    cold = final.replace('conf ' + sha(after), 'conf ' + sha(refreshed))

    def observe(img, name, replay=False, allow_refresh=False):
        result = rr['snapshot'](d, img, name, a, rescue, replay=replay, refreshed=b if allow_refresh else None)
        need(trust(d / 'copy.img') == anchor, 'trust changed')
        esp = pb['Esp'](img)
        try:
            need(esp.read('/boot/pax-2-1') == b, 'candidate changed')
        finally:
            esp.f.close()
        return result

    clean, cut, edge = (d / (name + '.img') for name in ('clean', 'cut', 'edge'))
    shutil.copyfile(disk, clean)
    text, epochs = boot(d, clean, fw, 'normal', hb)
    need('trial: attempt 1 of 3' in text and 'its trial ended' in text and 'trial none' in text.splitlines()
         and observe(clean, 'complete') == (final, after, b''), 'uncut confirmation failed')
    switched, last = rr['publish_cut'](disk, cut, epochs, before, after)
    need(observe(cut, 'published', True) == (pending, after, SPENT), 'no pending receipt at last ESP flush')
    shutil.copyfile(cut, edge)
    for k in range(last + 1, len(epochs)):
        rr['apply_epochs'](edge, [epochs[k]])
        state, menu, attempts = observe(edge, f'epoch-{k}', True)
        need(menu == after and attempts == SPENT and state in (pending, final), 'no clean receipt boundary')
        if state == final:
            break
    else:
        raise ValueError('no durable receipt with spent counter')
    print(f'BOUNDARIES {fw} switch={switched} last-esp={last} receipt={k} trust={anchor}', flush=True)
    guard = d / 'guard.img'
    shutil.copyfile(cut, guard)
    text, writes = boot(d, guard, fw, 'previous', ha, previous=True)
    need('confirmation-pending' in text and not esp_writes(writes)
         and observe(guard, 'old') == (pending, after, SPENT), 'previous kernel promoted candidate')
    # Boot the old image from a separate ISO with exactly the candidate's
    # command line. A check of pax.kernel alone would silently confirm B.
    shutil.copyfile(cut, guard)
    cmd = pb['kernel_entries'](after.decode())[0][2]
    need('pax.kernel=' + hb[:16] in cmd and 'pax.trial' not in cmd, 'not the candidate command line')
    cfg = kr['write'](d / 'identity.conf', ('timeout: 0\nserial: yes\n\n/identity\n    protocol: limine\n'
                       f'    path: boot():/boot/pax\n    cmdline: {cmd}\n').encode())
    iso = d / 'identity.iso'
    run(kr['TOOLS'] / 'mkimage', '--conf', cfg, args.a, iso)
    serial = d / 'identity.serial'
    run(kr['TOOLS'] / 'qemu-halt', '--firmware', fw, '--accel', 'kvm', '--serial', serial,
        '--timeout', '420', '--elf', args.a, '--drive', guard, '--marker', 'halt', iso)
    text = serial.read_text(errors='replace').replace('\r', '')
    need(pb['shas_of'](text) == [ha] and 'confirmation-pending' in text and 'halt' in text.splitlines()
         and f'run 1: {BOOT} boot' in text and observe(guard, 'identity') == (pending, after, SPENT),
         'A with the candidate command line promoted B')
    print(f'GUARD {fw} loaded={ha} word={hb[:16]} unchanged', flush=True)
    guard.unlink()

    verdicts = {}
    for row, img in zip(ROWS, (cut, edge)):
        text, writes = boot(d, img, fw, row + '-1', hb)
        state = observe(img, row + '-1', allow_refresh=True)
        ok = (state == (final, after, b'') and not esp_writes(writes) and 'trial none' in text.splitlines()
              and ' refused:' not in text and f'confirmed PAX 2-1 sha256 {hb[:16]}' in text.splitlines())
        if not ok:
            # Do not mistake a different failure for the predicted one.
            if row == 'published':
                need(state == (pending, after, SPENT) and 'confirmation-pending' in text, 'unexpected pending state')
            else:
                need(state in ((final, after, SPENT), (cold, refreshed, SPENT)), 'unexpected spent state')
        again, _ = boot(d, img, fw, row + '-2', hb)
        second = observe(img, row + '-2', allow_refresh=True)
        need('trial: attempt' not in text + again, 'reopened trial')
        if ok:
            need(second == (cold, refreshed, b'') and 'trial none' in again.splitlines()
                 and ' refused:' not in again, 'second cold boot did not hold')
        else:
            need(second == state, 'second boot changed the predicted failure')
        verdicts[row] = ok
        print(f'VERDICT {fw} {row} {"settled" if ok else "stuck"} esp-writes={esp_writes(writes)} '
              f'attempts={state[2]!r} receipt={sha(state[0].encode())}', flush=True)
    return verdicts


def check(args, inputs, a, b, rescue):
    need(os.access('/dev/kvm', os.R_OK | os.W_OK) and os.getenv('PAX_TRIAL_TCG4') != '1', 'requires KVM')
    host_refusals()
    outcomes = {}
    for fw in ('bios', 'uefi'):
        try:
            outcomes[fw] = leg(args, fw, inputs, a, b, rescue)
        except Exception as exc:
            print(f'ERROR KU-confirm-{fw} {exc!r}', flush=True)
    if len(outcomes) != 2:
        return 2
    for row in ROWS:
        good = all(v[row] for v in outcomes.values())
        print(('PASS' if good else 'FAIL') + ' KU-confirm-' + row, flush=True)
    return int(not all(all(v.values()) for v in outcomes.values()))
