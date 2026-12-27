#!/usr/bin/python3 -I
"""One row of the confirmed transaction (tests/mpx6-confirm, group transaction).

Linux x86-64 only, started by tests/mpx6-confirm.d/transaction.py with the head's own builds: the installer's
transaction checker, the real passwd, the disk tools, mount, pelt, the kernel and Limine. Each row boots a
disposable live stick and target under OVMF, on KVM or TCG as PAX_CONFIRM_ACCEL says, with every time bound
multiplied by PAX_CONFIRM_FACTOR. A row prints its witness lines and exits 0. Where the head breaks a rule the
row checks, it prints that rule's own `FAIL I-confirm-` line and exits 1. Any other failure is reported on
standard error, with exit 2.

As PAX_QEMU (TX_QEMU_REAL set) this file is the QEMU wrapper: it compares the actual firmware, drives and
accelerator with what the row asked for, records them, and execs the real QEMU.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import socket
import subprocess
import sys
import time
import uuid

MIB = 1048576
SECTOR = 512
CAP = 256 * MIB
ESP = 2 * MIB
ROOT = 66 * MIB
LIVE_FAT = 160 * MIB
LIVE_CAP = LIVE_FAT + 3 * MIB
TARGET_ID = 'TX-UEFI-TARGET01'
CUT = {'start-durable': 'started', 'gpt-durable': 'GPT durable', 'root-durable': 'ext3 durable'}
ACCEL = os.environ.get('PAX_CONFIRM_ACCEL', 'kvm')
FACTOR = int(os.environ.get('PAX_CONFIRM_FACTOR', '1'))


class Named(Exception):
    """The head broke a rule this row checks: the rule's own FAIL line."""


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def bound(seconds):
    return seconds * FACTOR


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def call(args, logfile=None, **kw):
    rc=subprocess.run(list(map(str,args)),capture_output=True,timeout=kw.pop('timeout',bound(240)),**kw)
    if logfile:
        logfile.write_bytes(rc.stdout+rc.stderr)
    require(rc.returncode==0,(args[0],rc.returncode,rc.stderr[-1024:]))
    return rc.stdout


def guest_fail(text):
    """A guest checker's own FAIL line (the first) ends the row as that rule's red."""
    for line in text.replace('\r','').split('\n'):
        if line.startswith('FAIL I-confirm-'):
            raise Named(line)


def firmware():
    code=Path(os.environ['PAX_OVMF_CODE']); var=Path(os.environ['PAX_OVMF_VARS'])
    require(code.is_file() and var.is_file(),'no UEFI firmware (PAX_OVMF_CODE, PAX_OVMF_VARS)')
    return code,var


def real_qemu(argv):
    # Called as PAX_QEMU. Compare actual firmware and drive arguments, not intent. The live medium stays
    # attached as an AHCI disk (which cannot be read-only); the rows compare its whole digest before and after.
    executable=os.environ['TX_QEMU_REAL']
    if argv==['--version']:
        os.execv(executable,[executable,*argv])
    code,var=firmware()
    live=os.environ.get('TX_QEMU_LIVE','')
    drives=[]; seen_live=0
    for i,v in enumerate(argv[:-1]):
        if v!='-drive': continue
        d=argv[i+1]
        if live and d.startswith(f'file={live},'): seen_live+=1
        drives.append(d)
    require(seen_live==(1 if live else 0),'live drive not passed exactly once')
    plain=[v for v in drives if not v.startswith('if=pflash,')]
    require(len(plain)==(2 if live else 1) and all('format=raw' in v and 'media=cdrom' not in v for v in plain),'wrong payload drive set')
    forbidden={'-kernel','-initrd','-cdrom','-net','-netdev','-blockdev','-bios','-snapshot'}
    require(not forbidden.intersection(argv) and argv.count('-nic')==1 and argv[argv.index('-nic')+1]=='none' and
            argv.count('-no-reboot')==1,'forbidden QEMU boot channel')
    expect=os.environ['TX_QEMU_TARGET']
    require(sum(v.startswith(f'file={expect},') for v in plain)==1,'target not exact')
    fw=[v for v in drives if v.startswith('if=pflash,')]
    require(len(fw)==2 and fw[0]==f'if=pflash,format=raw,unit=0,readonly=on,file={code}',fw)
    stem='if=pflash,format=raw,unit=1,file='
    require(fw[1].startswith(stem),'vars argument lacks private writable file')
    vars_copy=Path(fw[1].removeprefix(stem))
    initial=sha(var)
    require(vars_copy.resolve()!=var.resolve() and sha(vars_copy)==initial,'vars were not fresh')
    require(argv[argv.index('-accel')+1]==ACCEL,f'not the {ACCEL} accelerator the row asked for')
    Path(os.environ['TX_QEMU_RECEIPT']).write_text(json.dumps({'argv':argv,'drives':drives,'accel':ACCEL,'code':sha(code),
                                                               'initial_vars':initial},indent=2)+'\n')
    os.execv(executable,[executable,*argv])


def image(path,size):
    with path.open('xb') as f:
        f.truncate(size)


def source_files(a,where,login=False):
    files=where/'source'; files.mkdir()
    sources={
        '/boot/pax':a.kernel,
        '/boot/limine/limine-bios.sys':a.limine/'limine-bios.sys',
        '/boot/EFI/BOOT/BOOTX64.EFI':a.limine/'BOOTX64.EFI',
        '/bin/tx-root':a.root_witness,
    }
    for name,src in sources.items():
        p=files/name.lstrip('/'); p.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src,p)
        if name=='/bin/tx-root': p.chmod(0o755)
    (files/'etc').mkdir()
    if login:
        # The login rows: the shipping console login as the installed pid 1, root's shell the built pelt,
        # and no /var, so login takes its unmanaged path.
        for name,src in (('/bin/login',a.login),('/bin/pelt',a.shell)):
            q=files/name.lstrip('/'); q.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src,q); q.chmod(0o755)
        (files/'etc/passwd').write_text('root:x:0:0:root:/root:/bin/pelt\n')
        (files/'etc/pax-run').write_text('/bin/login\n')
    else:
        (files/'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
        (files/'etc/pax-run').write_text('/bin/tx-root\n')
    (files/'etc/readback-root-id').write_text('confirmed-readback ext3 target-only fixture\n')
    return files


REBOOT_RECORDER='#!/bin/pelt\nprintf \'%s\\n\' \'TX REBOOT ATTEMPT INTERDICTED reboot\'\nexit 97\n'


def live_image(a,where,row,pty=None):
    files=source_files(a,where,login=(pty=='host-secret'))
    extras=[f'/tx-source/{p.relative_to(files)}={p}:{p.stat().st_mode&0o777:o}' for p in sorted(files.rglob('*')) if p.is_file()]
    init=where/'initramfs.cpio'; live=where/'live.img'
    run=where/'pax-run'
    script=where/'transaction.sh'
    invoke='/bin/pax-uefi-transaction-check recover' if row=='recover' else f'/bin/tx-pty {pty or row}'
    reboot=where/'reboot-recorder'; reboot.write_text(REBOOT_RECORDER)
    # The shipping PAX shell starts the installer fixture and must still
    # execute the following command after q returns from verified Done.
    script.write_text('/bin/mount -t tmpfs tmpfs /tmp || exit 2\n'+invoke+' || exit $?\n'+
                      "printf '%s\\n' 'TX PELT RESUMED AFTER INSTALLER'\n")
    run.write_text('/bin/pelt /tx-script\n')
    call([a.repo/'tools/mkinitramfs',init,f'/etc/pax-run={run}:644','/tmp/:1777',f'/bin/mount={a.mount}:755',
          f'/bin/pelt={a.shell}:755',f'/tx-script={script}:444',
          f'/bin/pax-uefi-transaction-check={a.checker}:755',f'/bin/tx-pty={a.pty}:755',f'/bin/tx-checkpoint={a.pty}:755',f'/bin/reboot={reboot}:755',
          f'/bin/passwd={a.passwd}:755',f'/bin/paxgpt={a.dt/"paxgpt"}:755',f'/bin/paxfat={a.dt/"paxfat"}:755',
          f'/bin/paxext2={a.dt/"paxext2"}:755',*extras])
    image(live,LIVE_CAP)
    call([a.dt/'paxgpt','--seed','tx-live',live,f'1:esp:4096:{(ESP+LIVE_FAT)//512-1}:esp'])
    def fat(*args):return call([a.dt/'paxfat','--offset',ESP,*args])
    fat('mkfs',live,LIVE_FAT,'PAX-ESP')
    for name in ('/EFI','/EFI/BOOT','/boot','/boot/limine','/pax'):
        fat('mkdir',live,name)
    config=where/'limine.conf'; config.write_text((a.repo/'boot/limine-initramfs.conf').read_text())
    allow=where/'targets'; allow.write_text(f'model= serial={TARGET_ID}\n')
    for src,dest in ((a.kernel,'/boot/pax'),(a.limine/'BOOTX64.EFI','/EFI/BOOT/BOOTX64.EFI'),
                     (config,'/boot/limine/limine.conf'),(init,'/boot/initramfs.cpio'),(allow,'/pax/install-targets')):
        fat('copy',live,src,dest)
    require(hashlib.sha256(fat('cat',live,'/boot/initramfs.cpio')).hexdigest()==sha(init),'real FAT initramfs readback')
    return live


def initial_target(a,path):
    image(path,CAP)
    call([a.dt/'paxgpt','--seed','tx-old',path,'1:linux:2048:34815:old'])
    call([a.dt/'paxext2','--offset',MIB,'--label','Old',16*MIB,path])
    with path.open('r+b') as f:
        f.seek(196608); f.write(b'PAX TXN FIXTURE ONLY')


def vm_env(a,where,target,live=None):
    env=dict(os.environ,PAX_QEMU=str(Path(__file__).resolve()),TX_QEMU_REAL=str(a.qemu),TX_QEMU_TARGET=str(target),
             TX_QEMU_RECEIPT=str(where/'qemu-actual.json'))
    if ACCEL=='kvm': env['PAX_REQUIRE_KVM']='1'
    else: env.pop('PAX_REQUIRE_KVM',None)
    env.pop('TX_QEMU_LIVE',None)
    if live: env['TX_QEMU_LIVE']=str(live)
    return env


def halt(a,where,target,live=None):
    serial=where/'session.log'
    args=[a.repo/'tools/qemu-halt','--accel',ACCEL,'--firmware','uefi','--no-screen','--timeout',bound(300),'--elf',a.kernel,
          '--serial',serial,'--marker','halt','--qemu','-m','--qemu','768M']
    if live: args+=['--boot-ahci','--drive',f'{target};serial={TARGET_ID}',live]
    else: args+=['--boot-disk',target]
    try:
        logs=call(args,where/'halt.log',env=vm_env(a,where,target,live),timeout=bound(420))
    except (RuntimeError,subprocess.TimeoutExpired):
        # A guest that printed a rule's FAIL line and then stopped otherwise is still that rule's red.
        if serial.is_file(): guest_fail(serial.read_text(errors='replace'))
        raise
    require(b'HALTED in pax_halt' in logs and f'accel {ACCEL}; quit -> 0'.encode() in logs,f'not an actual {ACCEL} halt')
    text=serial.read_text(errors='replace')
    guest_fail(text)
    return text


def stop_guest(proc):
    # Never leave a guest running into the next row. qemu-run's own TERM trap ends its QEMU child.
    if proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=20)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=10)


def qmp_stop_at(a,where,target,live,ready):
    sock=where/'control.sock'; serial=where/'session.log'
    args=[a.repo/'tools/qemu-run','--accel',ACCEL,'--firmware','uefi','--no-screen','--timeout',bound(400),'--serial',serial]
    if live: args+=['--boot-ahci','--drive',f'{target};serial={TARGET_ID}',live]
    else: args+=['--boot-disk',target]
    args+=['--','-m','768M','-qmp',f'unix:{sock},server=on,wait=off']
    failed=None
    with (where/'qemu.log').open('wb') as out:
        proc=subprocess.Popen(list(map(str,args)),stdout=out,stderr=subprocess.STDOUT,env=vm_env(a,where,target,live))
        try:
            due=time.monotonic()+bound(360)
            while True:
                text=serial.read_text(errors='replace') if serial.is_file() else ''
                if ready(text): break
                if 'FAIL I-confirm-' in text:
                    failed=text; break
                require(proc.poll() is None and time.monotonic()<due,'never reached the exact QMP stop witness')
                time.sleep(.05)
            if failed is None:
                with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                    client.settimeout(10); client.connect(str(sock)); stream=client.makefile('rb')
                    greeting=json.loads(stream.readline()); require('QMP' in greeting,greeting)
                    history=[greeting]
                    for i,command in enumerate(('qmp_capabilities','query-kvm','stop','query-status','quit')):
                        client.sendall((json.dumps({'execute':command,'id':i})+'\n').encode())
                        while True:
                            value=json.loads(stream.readline()); history.append(value)
                            if value.get('id')==i: break
                        require('return' in value,value)
                        if command=='query-kvm': require(value['return'].get('enabled') is (ACCEL=='kvm'),value)
                        if command=='query-status': require(value['return'].get('running') is False,value)
                require(proc.wait(timeout=15)==0,'QEMU cut did not exit cleanly from host control')
                (where/'cut-qmp.json').write_text(json.dumps(history,indent=2)+'\n')
        finally:
            stop_guest(proc)
    if failed is not None:
        guest_fail(failed)


def oracle(a,where,target):
    with target.open('rb') as f:
        mbr=f.read(SECTOR); f.seek(MIB); slot=f.read(MIB)
    require(mbr[:440]==bytes(440) and slot==bytes(MIB),'UEFI-only bootstrap or reserved window not empty')
    table=call([a.dt/'paxgpt','--dump',target],where/'gpt.txt').decode()
    require('name="bios"' in table and 'name="esp"' in table and 'name="root"' in table,'wrong retained GPT geometry')
    p=runpy.run_path(str(a.repo/'tests/mpx6-install.d/readback-baseline.py'))
    end=(CAP-33*SECTOR)//4096*4096
    p['fscheck'](target,where/'fat.img',ESP,ROOT-ESP,'fsck.fat',('-n',),where/'fat.fsck')
    p['fscheck'](target,where/'root.img',ROOT,end-ROOT,'e2fsck',('-fn',),where/'ext3.fsck')


def without_stale_fixture_delta(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        first=bytearray(f.read(512))
        require(len(first)==512 and first[384]==90,'real stale-fixture mutation missing')
        first[384]=0; h.update(first)
        for data in iter(lambda:f.read(MIB),b''): h.update(data)
    return h.hexdigest()


def facts(where, target, live, before, live_before, **extra):
    (where/'disk-hashes.json').write_text(json.dumps({'target_before':before, 'target_after':sha(target),
        'live_before':live_before, 'live_after':sha(live), **extra}, indent=2)+'\n')


PHASES = ('started', 'GPT durable', 'signatures cleared', 'EFI durable', 'ext3 durable',
          'readback verified', 'complete')


def journal_ids(target):
    """The (target identity, attempt id) of the first record; call after journal_prefix
    has accepted the window, which already requires one attempt throughout."""
    with target.open('rb') as f:
        f.seek(65536); first=f.read(65536).split(b'\n',1)[0].decode('ascii')
    fields=first.rsplit(':',1)[0].split(':')
    require(len(fields)==5 and fields[0]=='PAX-CONFIRMED1','no first record')
    return fields[1],fields[2]


def journal_prefix(target):
    with target.open('rb') as f:
        f.seek(65536); raw=f.read(65536)
    require(len(raw)==65536, 'short journal readback')
    committed, zero, rest = raw.partition(b'\0')
    require(zero and not any(rest), 'unexpected bytes after journal prefix')
    require(not committed or committed.endswith(b'\n'), 'torn journal in a claimed durable case')
    count=0
    attempt=owner=None
    for i, line in enumerate(committed.decode('ascii').splitlines()):
        require(i<len(PHASES), 'too many journal milestones')
        stem, digest = line.rsplit(':',1)
        fields=stem.split(':')
        require(len(fields)==5 and fields[0]=='PAX-CONFIRMED1' and fields[3:]==[str(i),PHASES[i]] and
                all(re.fullmatch(r'[0-9a-f]{64}', v) for v in fields[1:3]) and
                hashlib.sha256(stem.encode('ascii')).hexdigest()==digest,'malformed journal milestone')
        if i==0: owner,attempt=fields[1:3]
        require(fields[1:3]==[owner,attempt],'another attempt inside a phase prefix')
        count+=1
    return list(PHASES[:count])


def expected_new_gpt(a, target):
    table=call([a.dt/'paxgpt','--dump',target]).decode().lower()
    want=str(uuid.UUID(bytes=hashlib.sha256(b'pax-gpt-disk:transaction-uefi:1700000000').digest()[:16]))
    return f'label-id: {want}' in table.splitlines()


DONE_MARKERS=('TX DONE follows verified readback and names UEFI-only reserved slot',
              'TX CALLER RETURN after verified Done; no guest reboot requested','TX PELT RESUMED AFTER INSTALLER')
FINAL_RED='FAIL I-confirm-TX-FINAL: final verification failed after ext3 durable; Done not shown'


def final_check(text,target):
    """A transaction that stopped after ext3 durable without Done, as a final verification that cannot read
    the boot files back again does, is that rule's red, not a harness fault."""
    lines=text.replace('\r','').split('\n')
    if (lines.count('TX PHRASE submitted the live reviewed challenge without recording it')==1 and
            lines.count('FAIL TX PTY: guest transaction did not return cleanly')==1 and
            not any(m in lines for m in DONE_MARKERS)):
        try: prefix=journal_prefix(target)
        except RuntimeError: return
        if prefix==list(PHASES[:5]): raise Named(FINAL_RED)


def efi_boot_control(a, installed, where):
    """A control that must stay red: a copy of the installed disk with one byte of its EFI fallback loader
    changed fails the same target-only UEFI boot, by the firmware's own refusal."""
    where.mkdir(); target=where/'target.img'; shutil.copyfile(installed,target)
    esp_path='/EFI/BOOT/BOOTX64.EFI'
    original=call([a.dt/'paxfat','--offset',ESP,'cat',target,esp_path])
    require(original[:2]==b'MZ','not the independently valid EFI payload')
    damaged=where/'wrong-efi'; damaged.write_bytes(bytes([original[0]^1])+original[1:])
    call([a.dt/'paxfat','--offset',ESP,'replace',target,damaged,esp_path])
    require(call([a.dt/'paxfat','--offset',ESP,'cat',target,esp_path])==damaged.read_bytes(),'boot control byte did not land')
    # An explicit failure for the virtual disk: not a timeout, not a failed network or optical fallback.
    row=re.compile(r'BdsDxe: failed to load Boot[0-9A-Fa-f]+.*(UEFI QEMU|UEFI Virtio|UEFI Qemu|UEFI Misc Device)',re.I)
    try:
        qmp_stop_at(a,where,target,None,lambda text:bool(row.search(text)) or 'READBACK TARGET-ONLY ROOT WITNESS' in text)
    except RuntimeError as exc:
        raise Named(f'FAIL I-confirm-TX-BOOT-CONTROL: the altered copy was not refused by the firmware ({exc})')
    text=(where/'session.log').read_text(errors='replace')
    if not row.search(text) or 'READBACK TARGET-ONLY ROOT WITNESS' in text:
        raise Named('FAIL I-confirm-TX-BOOT-CONTROL: a copy with an altered EFI fallback still reached its root')
    print('CONTROL RED I-confirm-TX-BOOT: the altered EFI fallback failed the same target-only UEFI boot')


# ---- serial-driven guests, QMP halt proof ----------------------------------------------------

ALPHABET='ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz34679'
# Root's pelt prompt on the installed fixture (no host name).
SHELL_PROMPT='root@? ~'
PTY_CASES=('done-keys','done-eof','locked-both','mismatch','host-secret','reinstall')
UNKNOWN_LINE='Installation status is unknown. Do not boot this disk until it has been checked.'


def fresh_secret():
    raw=os.urandom(20)
    return ''.join(ALPHABET[b%len(ALPHABET)] for b in raw)


def halt_symbol(kernel):
    out=call(['nm','-S',kernel]).decode()
    for line in out.splitlines():
        w=line.split()
        if len(w)==4 and w[3]=='pax_halt' and w[2] in 'Tt':
            return int(w[0],16),int(w[1],16)
    raise RuntimeError('kernel has no sized pax_halt')


def qmp_session(sock):
    client=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); client.settimeout(15)
    due=time.monotonic()+30
    while True:
        try: client.connect(str(sock)); break
        except OSError:
            require(time.monotonic()<due,'QMP socket never accepted'); time.sleep(.1)
    stream=client.makefile('rb'); history=[json.loads(stream.readline())]
    require('QMP' in history[0],history[0])
    n=[0]
    def ask(command,**arguments):
        n[0]+=1; msg={'execute':command,'id':n[0]}
        if arguments: msg['arguments']=arguments
        client.sendall((json.dumps(msg)+'\n').encode())
        while True:
            value=json.loads(stream.readline()); history.append(value)
            if value.get('id')==n[0]: break
        require('return' in value,value)
        return value['return']
    ask('qmp_capabilities')
    return client,ask,history


def registers(ask):
    text=ask('human-monitor-command',**{'command-line':'info registers'})
    rip=re.search(r'RIP=([0-9a-f]{16})',text); rfl=re.search(r'RFL=([0-9a-f]{8})',text); hlt=re.search(r'HLT=([01])',text)
    require(rip and rfl and hlt,'info registers lacks RIP, RFL or HLT')
    return int(rip.group(1),16),int(rfl.group(1),16),hlt.group(1)


def step_mark(raw,mark,trigger,n):
    """The offset just past the nth occurrence of trigger at or after mark, else None."""
    at=mark
    for _ in range(n):
        i=raw.find(trigger,at)
        if i<0: return None
        at=i+len(trigger)
    return at


def serial_run(a,where,target,live,steps,secrets,end='halt',seconds=360):
    """Boot with COM1 input from a FIFO this process writes itself (no keys file, no
    typed receipt). Each step is (trigger, n, bytes[, settle seconds]): the bytes go in
    only once the trigger has appeared n times after the previous step's trigger (raw
    serial bytes, so no newline translation moves the mark), and after the settle time if
    one is given. The end is the kernel's whole `halt` line,
    then the same halt proof as tools/qemu-halt over QMP: two register reads a second
    apart, RIP inside pax_halt, IF clear, HLT set, serial unchanged."""
    seconds=bound(seconds)
    serial=where/'session.log'; fifo=where/'serial.in'; sock=where/'control.sock'
    os.mkfifo(fifo)
    args=[a.repo/'tools/qemu-run','--accel',ACCEL,'--firmware','uefi','--no-screen','--timeout',seconds+40,
          '--serial',serial,'--serial-input',fifo]
    if live: args+=['--boot-ahci','--drive',f'{target};serial={TARGET_ID}',live]
    else: args+=['--boot-disk',target]
    args+=['--','-m','768M','-qmp',f'unix:{sock},server=on,wait=off']
    lo,size=halt_symbol(a.kernel)
    writer=os.open(fifo,os.O_RDWR)
    failed=False
    try:
        with (where/'qemu.log').open('wb') as out:
            proc=subprocess.Popen(list(map(str,args)),stdout=out,stderr=subprocess.STDOUT,env=vm_env(a,where,target,live))
            try:
                pending=list(steps); due=time.monotonic()+seconds; mark=0
                while True:
                    raw=serial.read_bytes() if serial.is_file() else b''
                    if b'FAIL I-confirm-' in raw:
                        failed=True; break
                    if pending:
                        trigger,n,data,*settle=pending[0]
                        at=step_mark(raw,mark,trigger.encode(),n)
                        if at is not None:
                            if settle: time.sleep(settle[0])
                            os.write(writer,data); pending.pop(0); mark=at
                            continue
                    elif end in raw.decode(errors='replace').replace('\r','').split('\n'): break
                    require(proc.poll() is None and time.monotonic()<due,
                            f'serial run stopped before {pending[0][0] if pending else end!r}')
                    time.sleep(.05)
                if not failed:
                    client,ask,history=qmp_session(sock)
                    with client:
                        require(ask('query-kvm').get('enabled') is (ACCEL=='kvm'),f'not {ACCEL}')
                        size0=serial.stat().st_size
                        r1=registers(ask); time.sleep(1); r2=registers(ask)
                        for rip,rfl,hlt in (r1,r2):
                            require(lo<=rip<lo+size and not rfl&0x200 and hlt=='1','guest not halted in pax_halt')
                        require(serial.stat().st_size==size0,'serial grew after the halt line')
                        ask('quit')
                    require(proc.wait(timeout=20)==0,'QEMU did not exit cleanly from host control')
                    (where/'halt.log').write_text(f'QMP HALTED in pax_halt at {r1[0]:x} then {r2[0]:x}; IF clear; HLT=1; serial still at {size0} bytes\n')
                    (where/'cut-qmp.json').write_text(json.dumps(history,indent=2)+'\n')
            finally:
                stop_guest(proc)
    finally:
        os.close(writer)
        fifo.unlink()
        # No secret may stay in a kept log: scan in memory, then replace a hit.
        if serial.is_file():
            body=serial.read_bytes()
            if any(x.encode() in body for x in secrets):
                serial.write_text(f'REDACTED: a secret reached the serial log ({len(body)} bytes)\n')
                raise RuntimeError('a secret reached the serial log')
    text=serial.read_text(errors='replace')
    guest_fail(text)
    return text


def recover_once(a,where,target):
    where.mkdir(); live=live_image(a,where,'recover'); live_before=sha(live); before=sha(target)
    text=halt(a,where,target,live)
    require(sha(target)==before and sha(live)==live_before,'recovery wrote a disk')
    return text


def lines_once(text,*markers):
    lines=text.replace('\r','').split('\n')
    for m in markers: require(lines.count(m)==1,m)
    return lines


MARKER=b'PAX TXN FIXTURE ONLY'
NOTICE_SEEN='TX REINSTALL notice of the unfinished install under the review'
ROOT_GUID=str(uuid.UUID(bytes=hashlib.sha256(b'pax-gpt-part:transaction-uefi:1700000000:2').digest()[:16]))


def reinstall_row(a,target,before,live,live_before):
    """A confirmed install over a target holding an unfinished one."""
    # 1. The earlier attempt: a confirmed install cut after ext3 durable, from its own stick.
    first=a.out/'first-attempt'; first.mkdir()
    live1=live_image(a,first,'root-durable'); live1_before=sha(live1)
    qmp_stop_at(a,first,target,live1,lambda text:'TX CUT ARMED root-durable' in text.splitlines())
    require(sha(live1)==live1_before,'first-attempt stick altered')
    require(journal_prefix(target)==list(PHASES[:5]) and expected_new_gpt(a,target),'first attempt did not stop after ext3 durable')
    old=journal_ids(target); cut_image=sha(target)
    # 2. The checker refuses a target without the disposable-fixture marker. If the
    # first attempt's wipes cleared it, put back exactly those 20 bytes (a measured
    # host delta, like the stale byte); nothing else is touched.
    with target.open('r+b') as f:
        f.seek(196608); replanted=f.read(len(MARKER))!=MARKER
        if replanted: f.seek(196608); f.write(MARKER)
    interrupted=sha(target)
    second=a.out/'second-cut'; second.mkdir(); copy=second/'target.img'; shutil.copyfile(target,copy)
    require(sha(copy)==interrupted,'not an exact copy of the interrupted target')
    # 3. The new confirmed install, fresh choices and a fresh phrase, from the row's stick.
    text=halt(a,a.out,target,live)
    require(sha(live)==live_before,'live image altered')
    final_check(text,target)
    lines=lines_once(text,NOTICE_SEEN,'TX HIDDEN both real passwd prompts had echo disabled',*DONE_MARKERS)
    require(not any('TX REBOOT ATTEMPT INTERDICTED' in l for l in lines),'a reboot was attempted')
    require(journal_prefix(target)==list(PHASES),'reinstall did not complete all milestones')
    new=journal_ids(target)
    require(new[0]==old[0] and new[1]!=old[1],'reinstall did not record a new attempt for the same target')
    oracle(a,a.out,target)
    boot=a.out/'cold-boot'; boot.mkdir(); cold=boot/'target.img'; installed=sha(target); shutil.copyfile(target,cold)
    require(sha(cold)==installed,'not an exact target-only copy')
    text=halt(a,boot,cold)
    require('READBACK TARGET-ONLY ROOT WITNESS' in text and f'root: PARTUUID={ROOT_GUID} (vda2) on /: ext3, read-write' in text and
            sha(target)==installed,'target-only root not witnessed after the reinstall')
    # 4. The same reinstall on the copy, cut after its GPT is durable: only the new
    # attempt's two records may be in the window, zeros after them, and
    # recovery names that attempt's step, not the earlier one's.
    live3=live_image(a,second,'gpt-durable','reinstall-gpt'); live3_before=sha(live3)
    qmp_stop_at(a,second,copy,live3,lambda text:'TX CUT ARMED gpt-durable' in text.splitlines())
    require((second/'session.log').read_text(errors='replace').replace('\r','').split('\n').count(NOTICE_SEEN)==1,
            'the cut attempt was not shown the earlier install')
    require(sha(live3)==live3_before,'second-cut stick altered')
    prefix=journal_prefix(copy); ids=journal_ids(copy)
    require(prefix==list(PHASES[:2]) and ids[0]==old[0] and ids[1] not in (old[1],new[1]),'the cut attempt does not hold only its own records')
    text=recover_once(a,second/'recovery',copy)
    require('Last durable step: GPT durable. Do not boot this disk. This installer cannot resume.' in text and
            'Last durable step: ext3 durable' not in text,'recovery did not name only the new attempt')
    facts(a.out,target,live,before,live_before,first_attempt_cut=cut_image,marker_replanted=replanted,interrupted=interrupted,
          earlier_attempt=old[1],new_attempt=new[1],cut_attempt=ids[1],cut_journal=prefix,journal=journal_prefix(target),
          cold_source_before=installed,cold_source_after=sha(target),cold_payload_after=sha(cold),root_partuuid=ROOT_GUID)
    print('VERIFIED candidate reinstall: earlier unfinished install named under the review, '
          'a new attempt verified Done and cold boot, and a cut of that attempt holds only its own steps')


def start_written(a,target,before,live,live_before):
    qmp_stop_at(a,a.out,target,live,lambda text:'TX CUT ARMED start-written' in text.splitlines())
    captured=sha(target)
    require(captured!=before and not expected_new_gpt(a,target),'start-written cut wrote beyond the start window')
    prefix=journal_prefix(target)
    require(prefix in ([],['started']),'unexpected journal at the start-written cut')
    with target.open('rb') as f: f.seek(65536); window=f.read(65536)
    def copy_with(name,patch):
        d=a.out/name; d.mkdir(); c=d/'target.img'; shutil.copyfile(target,c)
        with c.open('r+b') as f: f.seek(65536); f.write(patch)
        return c
    zeroed=copy_with('copy-zeroed',bytes(65536))
    torn=None
    if prefix==['started']:
        nl=window.index(b'\n'); torn=copy_with('copy-torn',window[:nl]+bytes(65536-nl))
    results={}
    for name,img in (('captured',target),('zeroed',zeroed),('torn',torn)):
        if img is None: continue
        text=recover_once(a,a.out/f'recovery-{name}',img)
        durable='Last durable step: started. Do not boot this disk. This installer cannot resume.' in text
        unknown=UNKNOWN_LINE in text
        results[name]='started' if durable else 'unknown' if unknown else 'other'
    facts(a.out,target,live,before,live_before,journal=prefix,captured=captured,recoveries=results)
    require(sha(live)==live_before,'live image altered')
    if results.get('torn')=='started':
        raise Named('FAIL I-confirm-TX-TORN: a torn start record was reported durable')
    require(results['zeroed']=='unknown' and results.get('torn','unknown')=='unknown' and
            results['captured']==('started' if prefix==['started'] else 'unknown'),f'wrong recovery wording {results}')
    print('VERIFIED candidate start-written: unflushed start record recovered as captured, lost and torn without resume')


def pty_row(a,target,before,live,live_before):
    pty=a.pty_case
    if pty=='reinstall':
        reinstall_row(a,target,before,live,live_before); return
    secrets=[]
    if pty=='host-secret':
        secret=fresh_secret(); secrets.append(secret)
        text=serial_run(a,a.out,target,live,[('TX READY FOR HOST SECRET',1,(secret+'\r').encode())],secrets)
    else:
        text=halt(a,a.out,target,live)
    cancelled=pty in ('locked-both','mismatch')
    if not cancelled: final_check(text,target)
    common=('TX CALLER RETURN after cancel; no disks written' if cancelled else 'TX CALLER RETURN after verified Done; no guest reboot requested',
            'TX PELT RESUMED AFTER INSTALLER')
    extra={'done-keys':('TX HIDDEN both real passwd prompts had echo disabled','TX DONE follows verified readback and names UEFI-only reserved slot',
                        'TX DONE KEYS Enter, r and reboot each stayed in Done'),
           'done-eof':('TX HIDDEN both real passwd prompts had echo disabled','TX DONE EOF sent at an empty Done prompt'),
           'locked-both':('TX ACCOUNTS both explicitly locked before review','TX LOCKED-BOTH exact installed-console warning under the review',
                          'TX CANCELLED at the phrase; no disks written'),
           'mismatch':('TX MISMATCH real passwd given two different secrets','TX MISMATCH no implicit lock; root asked again',
                       'TX HIDDEN both real passwd prompts had echo disabled','TX MISMATCH review shows only the explicit second decision',
                       'TX CANCELLED at the phrase; no disks written'),
           'host-secret':('TX HOST SECRET received with console echo off','TX HIDDEN both real passwd prompts had echo disabled',
                          'TX DONE follows verified readback and names UEFI-only reserved slot')}[pty]
    lines=lines_once(text,*extra,*common)
    require(not any('TX REBOOT ATTEMPT INTERDICTED' in l for l in lines),'a reboot was attempted')
    require(sha(live)==live_before,'live image altered')
    if cancelled:
        require(sha(target)==before and journal_prefix(target)==[],'a cancelled install wrote the target')
        facts(a.out,target,live,before,live_before,journal=[])
        print(f'VERIFIED candidate {pty}: cancelled at the phrase with no disk written'); return
    require(sha(target)!=before and journal_prefix(target)==list(PHASES),'install did not complete all milestones')
    oracle(a,a.out,target)
    if pty!='host-secret':
        facts(a.out,target,live,before,live_before,journal=journal_prefix(target))
        print(f'VERIFIED candidate {pty}: verified Done and caller return'); return
    installed=sha(target)
    seen={}
    for name,first in (('login-right',secret),('login-wrong',fresh_secret())):
        d=a.out/name; d.mkdir(); c=d/'target.img'; shutil.copyfile(target,c)
        if first!=secret: secrets.append(first)
        steps=[('login: ',1,b'root\r'),('Password: ',1,(first+'\r').encode())]
        if first!=secret:
            steps+=[('Login incorrect',1,b''),('login: ',1,b'root\r'),('Password: ',1,(secret+'\r').encode())]
        # One line per prompt, as a person types. Root's pelt opens its line editor by asking the terminal
        # for the cursor (ESC [6n) and then draws its prompt: the command goes in after that query, exit
        # only after the root witness and the prompt drawn after it.
        steps+=[('\x1b[6n',1,b'/bin/tx-root\r',1.0),('READBACK TARGET-ONLY ROOT WITNESS',1,b''),
                (SHELL_PROMPT,1,b'exit\r',1.0)]
        text=serial_run(a,d,c,None,steps,secrets)
        lines=text.replace('\r','').split('\n')
        seen[name]=('READBACK TARGET-ONLY ROOT WITNESS' in lines,text.count('Login incorrect'))
        require(sha(target)==installed,'the installed image changed during a login boot')
    require(seen['login-right']==(True,0) and seen['login-wrong']==(True,1),f'login results {seen}')
    facts(a.out,target,live,before,live_before,journal=journal_prefix(target),login={k:{'witness':v[0],'refusals':v[1]} for k,v in seen.items()})
    print('VERIFIED candidate host-secret: installed login accepts the set secret, refuses a wrong one, root witness reached')


def row(a):
    firmware(); a.out.mkdir(); target=a.out/'target.img'; initial_target(a,target); before=sha(target)
    live=live_image(a,a.out,a.row,a.pty_case); live_before=sha(live)
    if a.pty_case:
        pty_row(a,target,before,live,live_before); return
    if a.row=='start-written':
        start_written(a,target,before,live,live_before); return
    if a.row=='stale':
        text=halt(a,a.out,target,live)
        witness='TX STALE refused before writing'
        require(text.splitlines().count(witness)==1,witness)
        require(without_stale_fixture_delta(target)==before and sha(live)==live_before,'stale row wrote beyond its one fixture byte')
        facts(a.out,target,live,before,live_before,installer_target_after_without_fixture_byte=without_stale_fixture_delta(target))
        print(witness); return
    if a.row=='normal':
        text=halt(a,a.out,target,live)
        final_check(text,target)
        for marker in ('TX HIDDEN both real passwd prompts had echo disabled',*DONE_MARKERS):
            require(text.splitlines().count(marker)==1,marker)
        require(sha(target)!=before and journal_prefix(target)==list(PHASES),'normal needs all durable journal phases and actual writes')
        oracle(a,a.out,target)
        boot=a.out/'cold-boot';boot.mkdir(); copy=boot/'target.img'; installed=sha(target); shutil.copyfile(target,copy)
        require(sha(copy)==installed,'not an exact target-only copy')
        text=halt(a,boot,copy)
        require('READBACK TARGET-ONLY ROOT WITNESS' in text and f'root: PARTUUID={ROOT_GUID} (vda2) on /: ext3, read-write' in text and sha(target)==installed,'target-only root not witnessed')
        facts(a.out,target,live,before,live_before,journal=journal_prefix(target), cold_source_before=installed,
              cold_source_after=sha(target), cold_payload_before=installed, cold_payload_after=sha(copy), root_partuuid=ROOT_GUID)
        require(sha(live)==live_before,'live image altered')
        print('VERIFIED candidate normal: guest evidence and whole-image digests')
        efi_boot_control(a,target,a.out/'boot-control'); return
    qmp_stop_at(a,a.out,target,live,lambda text:f'TX CUT ARMED {a.row}' in text.splitlines()); interrupted=sha(target)
    require(interrupted!=before,'cut fixture never reached a disk write')
    prefix=journal_prefix(target)
    require(prefix==list(PHASES[:{'start-durable':1,'gpt-durable':2,'root-durable':5}[a.row]]),'host journal prefix does not match named cut')
    if a.row!='start-durable':
        if not expected_new_gpt(a,target):
            facts(a.out,target,live,before,live_before,journal=prefix,independent_gpt_new=False)
            raise Named('FAIL I-confirm-TX-CUT: GPT claimed durable before the actual GPT write and flush')
    else:
        require(not expected_new_gpt(a,target),'start cut already advanced the GPT')
    recovery=a.out/'recovery'; recovery.mkdir(); again=live_image(a,recovery,'recover'); again_before=sha(again)
    text=halt(a,recovery,target,again)
    require(f'Last durable step: {CUT[a.row]}. Do not boot this disk. This installer cannot resume.' in text and
            'TX RECOVERY unfinished:' in text and sha(target)==interrupted and sha(again)==again_before,'no-resume image did not read only its durable prefix')
    facts(a.out,target,live,before,live_before,journal=prefix,interrupted=interrupted,recovery_live_before=again_before,recovery_live_after=sha(again))
    require(sha(live)==live_before,'live image altered')
    print(f'VERIFIED candidate {a.row}: guest evidence and whole-image digests')


def main():
    if os.getenv('TX_QEMU_REAL'):
        real_qemu(sys.argv[1:]); return
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','out','dt','kernel','limine','checker','pty','passwd','root_witness','mount','qemu','shell'):
        p.add_argument(name,type=Path)
    p.add_argument('--shell-sha256',required=True)
    p.add_argument('--row',choices=('normal','stale','start-written',*CUT),required=True)
    p.add_argument('--pty-case',choices=PTY_CASES)
    p.add_argument('--login',type=Path)
    a=p.parse_args()
    try:
        require(os.uname().sysname=='Linux' and os.uname().machine=='x86_64','Linux x86-64 only')
        require(ACCEL in ('kvm','tcg') and FACTOR>=1,'PAX_CONFIRM_ACCEL must be kvm or tcg, PAX_CONFIRM_FACTOR at least 1')
        require(a.pty_case!='host-secret' or (a.login and a.login.is_file()),'login rows need the built login')
        require(not a.pty_case or a.row=='normal','controller cases drive the checker\'s normal row')
        require(sha(a.shell)==a.shell_sha256,'guest shell input does not match its build receipt')
        row(a)
    except Named as red:
        print(red.args[0]); sys.exit(1)
    except Exception as exc:  # a harness fault, not a rule's red
        print(f'HARNESS {type(exc).__name__}: {exc}', file=sys.stderr); sys.exit(2)


if __name__=='__main__':
    main()
