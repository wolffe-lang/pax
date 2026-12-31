#!/usr/bin/env python3
"""Install from read-only rescue contents onto a separate QEMU virtio disk.
Built program inputs are Ubuntu-baseline static binaries, never host tools.
"""
from importlib.machinery import SourceFileLoader
from pathlib import Path
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True  # no tools/__pycache__ beside the composer it loads

# The policy row in ui.py checks the names independently of this table.
source_ui = (Path(__file__).resolve().parents[2] / 'user/install/ui.lu').read_text()
[four, three, two] = re.findall(r'^const ROOT_LABELS: str = "([^"\n]+)"$', source_ui, re.M)[0].split('|')
EXT3_NOTICE = f'The root file system is {three}.'

repo,lane,work=map(Path,sys.argv[1:4]);games,name=sys.argv[4:6]
fault=os.environ.get('PAX_INSTALL_FAULT','')
# px162: the root's profile. ext3 is pax-install's default (no flag, a token ending ` ext3`); ext2 is
# named (--ext2-preview, the token every earlier installer took). The fault rows keep ext2's path but
# the guided cancel-words row (the default's summary) and the ext3-small ones: an ext3 root under
# 64 MiB, refused by name in each mode before any write.
small_ext3=fault in ('ext3-small-dryrun','ext3-small-install','ext3-small-guided')
profile=os.environ.get('PAX_INSTALL_PROFILE','') or ('ext2' if fault and not small_ext3 and fault!='cancel-words' else 'ext3')
preview4=fault=='ext4-preview'
if preview4:profile='ext4'
assert profile in ('ext2','ext3','ext4')
ext4=profile=='ext4'
used=os.environ.get('PAX_INSTALL_USED','') # px86: a used target (tools/used-disk)
guided=os.environ.get('PAX_INSTALL_GUIDED','')=='1' or fault in ('cancel-words','ext3-small-guided')
full_tree=len(sys.argv)>6 and sys.argv[6]=='full'
# pax#707: the image's own media carry no /etc/fstab (tools/distribution-root writes none); this medium has none
no_fstab=os.environ.get('PAX_INSTALL_NO_FSTAB','')=='1'
assert games in ['yes','no'] and name in ['vdb','vdc']
work.mkdir(parents=True,exist_ok=True)
source=work/'source'; source.mkdir()
part=os.environ.get('PAX_INSTALL_PART_SOURCE')
part_binary=source/'bin/paxpart'
dt=lane/'build/disktools';full=lane/'build/full'
kernel=Path((dt/(os.environ.get('PAX_INSTALL_TIER','native')+'.elf.path')).read_text().strip())
limine=Path(runpy.run_path(str(repo/'tools/mkdisk'))['limine_dir']())

def run(args,ok=True):
    p=subprocess.run([str(x) for x in args],capture_output=True)
    if ok: assert p.returncode==0,(args,p.returncode,p.stdout[-8000:],p.stderr[-8000:])
    return p

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

# TEST-ONLY synthetic roots are empty directories on the installed filesystem.
# Minimal smoke has no external mkdir; do not add a production utility for this test.
for d in ['bin','boot/EFI/BOOT','boot/limine','etc','root','home/pax',
          'home/pax/TEST-ONLY-pxg-root-bios','home/pax/TEST-ONLY-pxg-root-uefi',
          'dev','proc','sys','tmp','usr/share/tunes']:
    (source/d).mkdir(parents=True,exist_ok=True)
programs={n:dt/'bore'/n for n in ['cat','cp','env','ls']}
programs.update(sh=full/'pelt/pelt',pelt=full/'pelt/pelt',lope=full/'lope/lope',reboot=full/'probe/reboot')
programs.update({n:dt/'bin'/n for n in ['paxgpt','paxfat','paxext2']})
programs.update(limine=dt/'limine/limine',**{'pax-install':lane/'build/install-gate/bin/pax-install'})
if full_tree:
    programs.update({p.name:p for p in (full/'bore').iterdir() if p.is_file() and os.access(p,os.X_OK)})
    for n in ['aspen','yew','su','play','lupin']: programs[n]=full/n/n
    for n in ['scent','egrep','fgrep']: programs[n]=full/'scent'/n
    programs['as']=full/'bin/as'
for n,p in programs.items():
    if p.read_bytes()[:4]==b'\x7fELF':run(['strip','-o',source/'bin'/n,p])
    else:shutil.copyfile(p,source/'bin'/n)
    (source/'bin'/n).chmod(0o755)
# The client's files are placed by the image's own composer, with its names, modes and links, so that this medium has
# what an image has (PAIR-install in verify.py). The composer holds them to tools/mkpxg's sums.
image_modes={}
image_rows={}
SourceFileLoader('image_composer',str(repo/'tools/distribution-root')).load_module().install_pxg(image_rows,lane/'build')
for n,(mode,uid,gid,data) in sorted(image_rows.items()):
    assert (uid,gid)==(0,0),(n,uid,gid)
    if mode&0o170000==0o040000:(source/n).mkdir(parents=True,exist_ok=True)
    elif mode&0o170000==0o120000:os.symlink(data.decode(),source/n)
    else:(source/n).write_bytes(data)
    image_modes['/source/'+n]=mode&0o7777
mount_files=[]
if part:
    for command in ('mount', 'umount'):
        binary=Path(os.environ['PAX_INSTALL_MOUNT_STAGE'])/command
        assert binary.stat().st_mode & 0o7777 == 0o755
        shutil.copy2(binary, source/'bin'/command)
        mount_files.append(source/'bin'/command)
if part and Path(part).is_file():
    shutil.copy2(part, part_binary)
if full_tree:
    shutil.copytree(full/'std/std',source/'usr/share/wolf/std')
    shutil.copytree(repo/'user/lupin',source/'usr/share/lupin')
    for p in (repo/'user/tunes').iterdir():shutil.copyfile(p,source/'usr/share/tunes'/p.name)
    shutil.copyfile(full/'localtime',source/'etc/localtime')
    os.symlink('scent',source/'bin/grep')
shutil.copyfile(kernel,source/'boot/pax')
for src,dst in [('BOOTX64.EFI','boot/EFI/BOOT/BOOTX64.EFI'),('limine-bios.sys','boot/limine/limine-bios.sys')]:
    shutil.copyfile(limine/src,source/dst)
(source/'boot/limine/limine.conf').write_text('old source configuration must be replaced\n')
(source/'etc/passwd').write_text('root:x:0:0:root:/:/bin/pelt\npax:x:1000:1000:pax:/home/pax:/bin/pelt\n')
(source/'etc/group').write_text('root:x:0:\npax:x:1000:\n')
(source/'etc/motd').write_text('PAX installer test source\n')
run([repo/'tools/mkpax-release',kernel,source/'etc/pax-release'])
(source/'etc/shrc').write_text((repo/'user/shrc').read_text()+'\ncd\n')
(source/'etc/pax-run').write_text('/bin/env HOME=/home/pax ENV=/etc/shrc /bin/sh -i -m\n')
if not no_fstab:shutil.copyfile(repo/'user/fstab-root',source/'etc/fstab')
os.symlink('../proc/self/mounts',source/'etc/mtab')
(source/'usr/share/tunes/readme').write_text('persistent lope test directory\n')
payload=work/'payload';(payload/'games').mkdir(parents=True)
shutil.copyfile(repo/'user/install/games.txt',payload/'games.txt')
# gm01: every game tools/mkgames built, with its source and its engine's
for row in (repo/'user/install/games.txt').read_text().splitlines():
    if row.strip() and not row.startswith('#'):
        g=row.split()[0]
        for f in [g,g+'.source.tar.gz',g+'.engine.source.tar.gz']:shutil.copyfile(full/'games'/f,payload/'games'/f)
shutil.copyfile(full/'games/games.sha256',payload/'games.sha256')
(payload/'boot.sha256').write_text(''.join(sha(source/p)+'  /'+p+'\n' for p in ['boot/pax','boot/limine/limine-bios.sys','boot/EFI/BOOT/BOOTX64.EFI']))
if fault=='missing-boot':(source/'boot/pax').unlink()
if fault=='corrupt-boot':
    with (source/'boot/pax').open('ab') as f:f.write(b'corrupt')
if fault in ['gpt','fat','root','limine']:
    executable={'gpt':'paxgpt','fat':'paxfat','root':'paxext2','limine':'limine'}[fault]
    (source/'bin'/executable).write_text('#!/bin/sh\nexit 2\n')
if fault=='invalid-manifest':
    shutil.copyfile(source/'bin/paxext2',source/'bin/paxext2.real')
    (source/'bin/paxext2').write_text('#!/bin/sh\nif [ "$1" = --forecast ]; then exec /bin/paxext2.real "$@"; fi\nprev=\nfor arg do\n if [ "$prev" = --attrs ]; then printf "not a manifest\\n" > "$arg"; fi\n prev=$arg\ndone\nexec /bin/paxext2.real "$@"\n')
seed='px71-'+games+'-'+name
minor,seq=(16,2) if name=='vdb' else (32,3)
capacity=77611520 if fault=='enospc' or small_ext3 else int(os.environ.get('PAX_INSTALL_CAPACITY','536870912'))
if ext4:capacity=1073741824
assert capacity >= 77611520 and capacity % 512 == 0
assert not fault or capacity in (77611520,536870912) or (preview4 and capacity==1073741824), 'large-image faults need a bounded guard, never a full-hole hash'
root_bytes=min(17592186040320,(capacity-33*512)//4096*4096-(538968064 if ext4 else 69206016))
ratio=4096 if root_bytes < 536870912 else 16384 if root_bytes < 4398046511104 else 32768
sparse_zeroes=os.environ.get('PAX_INSTALL_SPARSE_ZEROES','')=='1'
needed=1<<30 if sparse_zeroes else root_bytes//ratio*256
assert shutil.disk_usage(work).free > needed + (2<<30), 'insufficient space for initialized inode tables'
token=f'ERASE /dev/{name} 254:{minor}-seq{seq} {capacity} {seed}'+(' ext3' if profile=='ext3' else '')
if ext4:token+=' ext4'
if fault=='wrong-token':token+='-WRONG'
flag=' --ext2-preview' if profile=='ext2' else ''
if ext4:flag=' --ext4-preview'
(work/'profile').write_text(profile+'\n')
script=work/'install.sh'
# px78: the target is named on an install allow-list by its serial (the
# virtio disk's GET_ID string, QEMU's serial=; a virtio disk shows no model).
serial='PX71-'+name.upper()
(work/'allow-list').write_text(f'# px71 rig: the target alone\nmodel= serial={serial}\n')
allow='--allow-list /etc/pax-install-targets'
script.write_text(f'/bin/pax-install --install{flag} --target {name} --seed {seed} --user pax --games {games} --source /source --payload /payload {allow} --confirm "{token}"\n'
                  'echo INSTALL-EXIT-$?\n')
if preview4:
    common=f'--target {name} --seed {seed} --user pax --games {games} --source /source --payload /payload {allow}'
    rejects=[f'{a} {b}' for a in ['--ext4-preview','--ext3','--ext2-preview']
             for b in ['--ext4-preview','--ext3','--ext2-preview','--check','--inventory','--upgrade']]
    script.write_text(''.join(f'/bin/pax-install {flags}\necho CONFLICT-EXIT-$?\n' for flags in rejects)
                      +f'/bin/pax-install --dry-run{flag} {common}\necho DRYRUN-EXIT-$?\n'
                      +script.read_text().replace(token,token[:-1]+'3'))
if fault=='ext3-small-dryrun':
    script.write_text(f'/bin/pax-install --dry-run --target {name} --seed {seed} --user pax --games {games} --source /source --payload /payload {allow}\n'
                      'echo INSTALL-EXIT-$?\n')
if guided:
    script.write_text(f'/bin/pax-install{flag} --seed {seed} --source /source --payload /payload {allow}\necho INSTALL-EXIT-$?\n')
    # px106: after the word, the password questions for root and pax, each n (both left locked)
    (work/'keys').write_text(('2' if name=='vdb' else '3')+'\npax\n\n'+('y' if games=='yes' else 'n')+'\nyes\nn\nn\nno\n')
    if fault=='ext3-small-guided':
        # The plan is made after the user and games answers: refused there, nothing asked after.
        (work/'keys').write_text(('2' if name=='vdb' else '3')+'\npax\n\n'+('y' if games=='yes' else 'n')+'\n')
# px78b (R-P6-confirm): every answer but yes cancels at the one
# confirmation, the target byte-identical: one boot, one guided run each.
words=['y','YES','q','',token]
if fault=='cancel-words':
    script.write_text(''.join(f'/bin/pax-install --seed {seed} --source /source --payload /payload {allow}\necho CANCEL-EXIT-$?\n' for _ in words)+'echo INSTALL-EXIT-1\n')
    (work/'keys').write_text(''.join(('2' if name=='vdb' else '3')+'\npax\n\nn\n'+w+'\n' for w in words))
if fault=='cancel':script.write_text(f"printf 'q\\n' | /bin/pax-install --seed test {allow}\necho INSTALL-EXIT-$?\n")
if fault=='missing-tool':script.write_text(script.read_text().replace('--payload /payload','--payload /payload --tool-dir /missing'))
if used:
    # px86: a used disk's identity names its old partitions (inventory.lu's
    # topology), so the scripted path takes the token from --dry-run, as
    # docs/BOOT.md's scripted invocation does; the host checks it below.
    common=f'--target {name} --seed {seed} --user pax --games {games} --source /source --payload /payload {allow}'
    script.write_text(f'/bin/pax-install --dry-run{flag} {common} > /tmp/plan.txt\necho DRYRUN-EXIT-$?\ntok=\n'
                      'while IFS= read -r line; do\n    case $line in\n        "confirmation "*) tok=${line#confirmation } ;;\n    esac\ndone < /tmp/plan.txt\n'
                      'echo "TOKEN $tok"\n'
                      f'/bin/pax-install --install{flag} {common} --confirm "$tok"\necho INSTALL-EXIT-$?\n')
if part:
    def part_command(device):
        reader=run([sys.executable, '-I', repo/'tests/distribution-part', 'command', device]).stdout.decode()
        commands=run([sys.executable, '-I', repo/'tests/distribution-mount', 'command']).stdout.decode()
        return reader+commands
    with script.open('a') as f:f.write(part_command('/dev/'+name))
    (work/'part-command').write_text(part_command('/dev/vda'))
(work/'run').write_text('/bin/sh /install.sh\n')
args=['/tmp/:1777','/bin/sh='+str(source/'bin/sh')+':755','/bin/pax-install='+str(source/'bin/pax-install')+':755',
      '/etc/pax-run='+str(work/'run')+':644','/install.sh='+str(script)+':644','/etc/pax-install-targets='+str(work/'allow-list')+':644']
# Formatters execute from the rescue environment, not the target.
for n in ['paxgpt','paxfat','paxext2','limine']+(['paxext2.real'] if fault=='invalid-manifest' else []):args.append('/bin/'+n+'='+str(source/'bin'/n)+':755')
for binary in mount_files:
    args.append(f'/bin/{binary.name}={binary}:755')
if part_binary.is_file():
    args.append(f'/bin/paxpart={part_binary}:{part_binary.stat().st_mode & 0o7777:o}')
for base,prefix in [(source,'/source'),(payload,'/payload')]:
    for p in [base,*sorted(base.rglob('*'))]:
        rel=prefix+('/'+p.relative_to(base).as_posix() if p!=base else '')
        if p.is_symlink():args.append(rel+'->'+os.readlink(p));continue
        mode=0o755 if p.is_dir() or '/bin/' in rel else 0o644
        mode=image_modes.get(rel,mode)
        uid=gid=1000 if rel=='/source/home/pax' else 0
        if p==part_binary:mode=p.stat().st_mode & 0o7777
        if rel=='/source/root':mode=0o700
        if rel=='/source/tmp':mode=0o1777
        if rel in ['/source/proc','/source/sys']:mode=0o555
        args.append(rel+'/:'+f'{mode:o}:{uid}:{gid}' if p.is_dir() else rel+'='+str(p)+f':{mode:o}:{uid}:{gid}')
run([repo/'tools/mkinitramfs',work/'init.cpio',*args])
run([repo/'tools/mkimage','--conf',repo/'boot/limine-initramfs.conf','--add',work/'init.cpio','initramfs.cpio',kernel,work/'boot.iso'])
with (work/'source-guard.img').open('wb') as f:f.truncate(8*1024*1024)
with (work/'target.img').open('wb') as f:f.truncate(capacity)
# px86: a used target (tools/used-disk): an old GPT and old file systems
# where PAX's partitions go, the first at sector 2048, as the 860 was.
if used:
    assert not fault and not guided,'a used target is the unattended install'
    print(run([repo/'tools/used-disk','make',work/'target.img',used,work/'boot.iso']).stdout.decode(),end='',flush=True)
guard=sha(work/'source-guard.img')
blank=sha(work/'target.img') if fault else None
cmd=[repo/'tools/qemu-halt','--accel','tcg','--firmware',os.environ.get('PAX_INSTALL_FIRMWARE','bios'),'--timeout',os.environ.get('PAX_INSTALL_TIMEOUT','300' if small_ext3 else '1200'),'--elf',kernel,
     '--serial',work/'install.serial','--marker','halt','--qemu','-m','--qemu','1536M','--drive',str(work/'source-guard.img')+',ro']
if name=='vdc':cmd+=['--drive',str(work/'source-guard.img')+',ro']
if guided:cmd+=['--type',work/'keys','--prompt','pax-install> ']
# px76: no COM1 (kasumi has none); the transcript is PAX's own, from memory.
if os.environ.get('PAX_INSTALL_NOSERIAL','')=='1':
    assert not guided,'the serial-less row is the unattended install'
    cmd.insert(1,'--no-serial')
if sparse_zeroes:
    assert not fault, 'sparse backing optimization is only a positive install fixture'
    cmd+=['--qemu','-drive','--qemu',f'file={work/"target.img"},if=none,id=bigroot,format=raw,detect-zeroes=unmap,discard=unmap',
          '--qemu','-device','--qemu',f'virtio-blk-pci,drive=bigroot,serial={serial}']
else:
    # px84 (R-px84-1 A): a 4Kn target, 4096-byte logical sectors, refused by name.
    cmd+=['--drive',str(work/'target.img')+(',ro' if fault=='readonly' else '')+';serial='+serial+(',logical_block_size=4096,physical_block_size=4096' if fault=='4kn' else '')]
cmd+=[work/'boot.iso']
t=time.monotonic();p=run(cmd,False);install_seconds=time.monotonic()-t
(work/'install.boot').write_bytes(p.stdout+p.stderr)
if small_ext3:
    kind=fault.rsplit('-',1)[1]
    flat=(work/'install.serial').read_text(errors='replace').replace('\r','') if (work/'install.serial').exists() else ''
    words={'dryrun':'pax-install: refused: too_small_for_ext3','install':'pax-install: refused: too_small_for_ext3',
           'guided':'pax-install: cancelled/refused before writes: too_small_for_ext3'}[kind]
    why=[]
    if p.returncode!=0: why.append(f'qemu-halt exit {p.returncode}')
    if 'INSTALL-EXIT-1' not in flat: why.append('no INSTALL-EXIT-1')
    if words not in flat: why.append('no '+repr(words))
    if 'pax-install --ext2-preview' not in flat: why.append('the refusal does not name --ext2-preview')
    if sha(work/'target.img')!=blank: why.append('the target changed')
    if sha(work/'source-guard.img')!=guard: why.append('the source guard changed')
    if why:
        print(f'FAIL I-{fault}: '+'; '.join(why)+'\n'+flat[-4000:],flush=True)
        sys.exit(1)
    print(f'PASS I-{fault}: an ext3 root under 64 MiB ({capacity} bytes) refused by name in {kind} mode, --ext2-preview named; target byte-identical',flush=True)
    sys.exit(0)
(work/'install-timing.json').write_text(json.dumps({'capacity_bytes':capacity,'root_bytes':root_bytes,'install_seconds':install_seconds,'qemu_zero_unmap':sparse_zeroes})+'\n')
assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
s=(work/'install.serial').read_text(errors='replace')
if fault:
    assert 'INSTALL-EXIT-1' in s,s[-8000:]
    assert sha(work/'source-guard.img')==guard
    if preview4:
        flat=s.replace('\r','')
        assert sha(work/'target.img')==blank,'FAIL I-ext4-preview: target changed'
        assert flat.count('CONFLICT-EXIT-2')==len(rejects),'FAIL I-ext4-flags: '+flat[-4000:]
        assert 'DRYRUN-EXIT-0' in flat and 'PAX install plan v3' in flat and 'confirmation '+token+'\n' in flat,flat[-4000:]
        assert 'pax-install: before writes: unconfirmed' in flat,flat[-4000:]
        assert 'phase gpt' not in flat and 'Staging source' not in flat,flat[-4000:]
        print('PASS I-ext4-preview: flags checked, v3 dry run; an ext3 token cannot authorize an ext4 write',flush=True)
        sys.exit(0)
    if fault in ['missing-boot','corrupt-boot','readonly','cancel','cancel-words','wrong-token','4kn','enospc']:
        assert sha(work/'target.img')==blank,'prewrite refusal changed target'
        # px78: a read-only disk is refused before the allow-list is read, by name.
        expected={'missing-boot':'stopped: io','corrupt-boot':'corrupt_asset','readonly':'refused: read-only: /dev/vdb','cancel':'cancelled','cancel-words':'cancelled','wrong-token':'unconfirmed','4kn':'pax-install: refused: sector_size','enospc':'pax-install: refused before writes: the root needs '}[fault]
        assert expected in s,s[-8000:]
        if fault=='cancel-words':
            # A virtio disk shows no model (allow.lu); its serial is QEMU's serial=.
            flat=s.replace('\r','')
            for line in [f'Erase (no model), serial {serial} (0.5 GB, /dev/{name}), and install PAX?\n',EXT3_NOTICE+'\n','Type yes to install; anything else cancels: ']:
                assert flat.count(line)==len(words),'FAIL I-cancel-words: the summary: '+line+'\n'+flat[-8000:]
            assert flat.count('pax-install: cancelled/refused before writes: cancelled')==len(words),'FAIL I-cancel-words: a word did not cancel\n'+flat[-8000:]
            assert flat.count('CANCEL-EXIT-1')==len(words) and 'CANCEL-EXIT-0' not in flat,'FAIL I-cancel-words: an exit\n'+flat[-8000:]
            assert 'phase gpt' not in flat and 'Type ext2-preview' not in flat,'FAIL I-cancel-words: a write began or the old prompt\n'+flat[-8000:]
            print('PASS I-cancel-words: y, YES, q, empty and the old token each cancel at the summary naming the disk; target byte-identical',flush=True)
        if fault=='4kn':
            # The kernel names the device's 4096-byte blocks; the planner refuses the target.
            assert 'refused: a partition table on logical blocks of 4096 bytes' in s and 'vdb is the whole disk' in s,s[-8000:]
            print('PASS I-4kn-refused: 4096-byte logical sectors named sector_size before any write; target byte-identical',flush=True)
    else:
        with (work/'target.img').open('rb') as f:f.seek(65536);raw=f.read(65536).split(b'\0',1)[0]
        records=[json.loads(x) for x in raw.splitlines()]
        if fault=='missing-tool':
            # Said while the person can still stop, and naming what is not there.
            assert s.index('The room check cannot be made: /missing/paxext2 is missing')<s.index('Staging source'),s[-8000:]
        phase='root' if fault=='invalid-manifest' else ('gpt' if fault=='missing-tool' else fault)
        assert records[-1]['phase']==phase and records[-1]['state']=='failed',records
        assert not any(x['state']=='complete' for x in records)
        if fault in ['gpt','fat','root','limine']:assert 'exit=2' in records[-1]['detail']
    print('PASS I-fault-'+fault+': named refusal, no swallowed exit or bootability claim; source guard unchanged',flush=True)
    sys.exit(0)
if used:
    flat=s.replace('\r','')
    assert 'DRYRUN-EXIT-0' in flat,'FAIL I-used-'+used+': --dry-run\n'+flat[-8000:]
    tok=[l[6:] for l in flat.splitlines() if l.startswith('TOKEN ')]
    assert len(tok)==1 and tok[0].startswith(f'ERASE /dev/{name} 254:{minor}-seq{seq}') and tok[0].endswith(f' {capacity} {seed}'+(' ext3' if profile=='ext3' else '')),'FAIL I-used-'+used+f': the token {tok}'
    if used!='iso':
        # The old partitions, as the kernel listed them at boot, are in the identity.
        lines=[l for l in flat[:flat.index('TOKEN ')].splitlines() if l.startswith('block: '+name) and ', sectors ' in l]
        assert len(lines)==2 and all(f';{l.split()[1].rstrip(":")}:' in tok[0] for l in lines),'FAIL I-used-'+used+f': the old partitions are not in the identity: {tok} {lines}'
if used and 'INSTALL-EXIT-0' not in s:
    # The 860's stop (2026-10-31): Limine's bios-install refused partition 3.
    why=[l.strip() for l in s.replace('\r','').splitlines() if 'pax-install:' in l or 'error: ' in l or 'recognised filesystem' in l or 'Install failed' in l]
    print(f'FAIL I-used-{used}: the install onto the used disk stopped: '+' | '.join(why)[-3000:],flush=True)
    sys.exit(1)
if 'INSTALL-EXIT-0' not in s:
    # px162: the failed install's row at column 0, with the installer's own words (a plant's red names it)
    flat=s.replace('\r','')
    said=[l.strip() for l in flat.splitlines() if 'pax-install:' in l or ('phase ' in l and 'failed' in l)]
    # I-boot-files only when a boot file's own check failed (`phase verify-boot-N: failed`); the earlier rule, any
    # `phase verify-boot-` in the text, named a later failure (the root's check after durable boot phases) so too.
    boot=re.search(r'phase verify-boot-\d+: failed',flat) is not None
    print(('FAIL I-boot-files' if boot else f'FAIL I-install-{games}-{name}')+': '+' | '.join(said)[-2000:],flush=True)
    print(flat[-18000:],flush=True)
    sys.exit(1)
assert sha(work/'source-guard.img')==guard
# px88 (pax#248): the two peak lines read getrusage's ru_maxrss, RUSAGE_SELF
# and RUSAGE_CHILDREN, in KiB: more than 1 MiB and less than the guest's
# 1536 MiB, never `unavailable`.
peaks={}
for label in ('Installer peak RSS through copy verification','Formatter children peak RSS'):
    got=[l.split(': ',1)[1].strip() for l in s.replace('\r','').splitlines() if l.startswith(label+': ')]
    assert len(got)==1 and got[0].endswith(' KiB') and got[0][:-4].isdigit() and 1024<int(got[0][:-4])<1536*1024,f'FAIL I-peak: {label}: {got}'
    peaks[label]=got[0]
print(f"PASS I-peak: installer {peaks['Installer peak RSS through copy verification']}, formatter children {peaks['Formatter children peak RSS']} (getrusage, pax#248)",flush=True)
with (work/'target.img').open('rb') as f:
    f.seek(65536);log=f.read(65536).split(b'\0',1)[0]
records=[json.loads(x) for x in log.splitlines()]
ordered = ['gpt', 'zero-bios', 'zero-esp', 'zero-root', 'zero-gap', 'fat',
           *(f'mkdir-{i}' for i in range(4)), *(f'copy-boot-{i}' for i in range(4)),
           'root', 'limine', 'verify-gpt', *(f'verify-boot-{i}' for i in range(4))]
want = [('plan', 'confirmed'), *((phase, state) for phase in ordered for state in ('started', 'durable')),
        ('result', 'complete')]
seen = [(rec['phase'], rec['state']) for rec in records]
if seen != want:
    print(f'FAIL I-install-write-order: expected {want!r}; got {seen!r}', flush=True)
    sys.exit(1)
print(f'PASS I-install-write-order: {profile}; {len(ordered)} phases in order', flush=True)
(work/'phases.jsonl').write_bytes(log)
# Extract only allocated extents, retaining holes. A multi-terabyte target
# must never be scanned or hashed from byte zero to its logical end.
with (work/'target.img').open('rb') as f,(work/'root.img').open('wb') as out:
    start=538968064 if ext4 else 69206016
    end=start+root_bytes
    out.truncate(root_bytes)
    at=start
    while at < end:
        try: data=os.lseek(f.fileno(),at,os.SEEK_DATA)
        except OSError as e:
            if e.errno == 6: break # ENXIO: no more allocated data
            raise
        if data >= end: break
        hole=min(os.lseek(f.fileno(),data,os.SEEK_HOLE),end)
        f.seek(data)
        while data < hole:
            b=f.read(min(hole-data,1048576));assert b
            if b.count(0) != len(b):out.seek(data-start);out.write(b)
            data+=len(b)
        at=hole
p=run(['e2fsck','-fn',work/'root.img']);(work/'root.fsck').write_bytes(p.stdout+p.stderr)
assert b'WARNING' not in p.stdout+p.stderr,p.stdout+p.stderr
p=run(['dumpe2fs','-h',work/'root.img']);(work/'root.geometry').write_bytes(p.stdout+p.stderr)
with (work/'root.img').open('rb') as f:
    import struct
    f.seek(1024);sb=f.read(1024)
    blocks,bpg,ipg=(struct.unpack_from('<I',sb,o)[0] for o in (4,32,40))
    groups=(blocks+bpg-1)//bpg
    expected_ipg=((root_bytes//ratio+groups-1)//groups+15)//16*16
    assert ipg==expected_ipg and struct.unpack_from('<I',sb,0)[0]==groups*expected_ipg,'I-density'
print(f'PASS I-density: root {root_bytes} bytes; {groups*ipg} inodes; ratio {ratio}',flush=True)
# px162: the installed root is the profile the plan named, as Linux's own tools read it.
geometry=(work/'root.geometry').read_text(errors='replace')
compat=struct.unpack_from('<I',sb,92)[0]
why=[]
if profile in ('ext3','ext4'):
    jinum=struct.unpack_from('<I',sb,0xE0)[0]
    if not compat&4 or jinum!=8: why.append(f'superblock compat {compat:#x} journal inode {jinum}')
    for want in (r'^Filesystem features:.*\bhas_journal\b',r'^Journal features:\s+\(none\)$',r'^Total journal blocks:\s+4096$',
                 r'^Journal sequence:\s+0x0*1$',r'^Journal start:\s+0$'):
        if not re.search(want,geometry,re.M): why.append('dumpe2fs -h lacks '+want)
    label='v3\nformat ext4-preview ' if ext4 else 'v2\nformat ext3 '
    if not records[0]['detail'].startswith('PAX install plan '+label): why.append('wrong plan profile')
    if ext4 and (struct.unpack_from('<III',sb,92)!=(4,66,3) or bpg!=32768): why.append('wrong ext4 layout')
else:
    if compat&4 or 'has_journal' in geometry: why.append('a journal on an ext2 install')
    if not records[0]['detail'].startswith('PAX install plan v1\nformat ext2-developer-preview'): why.append('the logged plan is not the ext2 one')
notice = {'ext4':four, 'ext3':three, 'ext2':two}[profile]
if f'Installation complete: {notice}.' not in s: why.append('no labelled completion line')
if why:
    print(f'FAIL I-{profile}-root: '+'; '.join(why),flush=True)
    sys.exit(1)
print(f'PASS I-{profile}-root: '+('has_journal, inode 8 a journal of 4096 blocks, empty (sequence 1, start 0), e2fsck -fn clean' if profile in ('ext3','ext4') else 'no journal, the original ext2 plan and preview notice; e2fsck -fn clean'),flush=True)
print(f'PASS I-install-{games}-{name}: guest executor complete, durable phase log, source guard unchanged, e2fsck clean; install {install_seconds:.2f}s; with verification {time.monotonic()-t:.2f}s',flush=True)
if used:print(f'PASS I-used-{used}: the install onto an old {used} layout complete, every phase durable',flush=True)
