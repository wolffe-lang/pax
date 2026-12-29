#!/usr/bin/env python3
"""Independent host oracles: GPT, FAT, ext2 tree, game placement and owners."""
from pathlib import Path
from importlib.machinery import SourceFileLoader
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import uuid

sys.dont_write_bytecode = True  # no tools/__pycache__ beside the tools it loads (-I ignores the variable)
repo,work=map(Path,sys.argv[1:3]);games,name=sys.argv[3:5]
def run(*args):
    p=subprocess.run([str(x) for x in args],capture_output=True)
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout,p.stderr

disk=work/'target.img';root=work/'root.img';source=work/'source'
out,err=run('sgdisk','-v',disk)
(work/'gpt.verify').write_bytes(out+err)
assert b'No problems found' in out+err and b'Warning' not in out+err and b'error' not in (out+err).lower(),out+err
out,err=run('sfdisk','--json',disk)
table=json.loads(out)['partitiontable'];parts={int(p['start']):p for p in table['partitions']}
profile=(work/'profile').read_text().strip() if (work/'profile').exists() else 'ext2'
first,esp,root_sectors=(1052672,1048576,1044440) if profile=='ext4' else (135168,131072,913368)
assert set(parts)=={2048,4096,first},parts
assert parts[2048]['size']==2048 and parts[4096]['size']==esp and parts[first]['size']==root_sectors,parts
seed='px71-'+games+'-'+name
guid=str(uuid.UUID(bytes=hashlib.sha256(f'pax-gpt-part:{seed}:1700000000:2'.encode()).digest()[:16]))
assert parts[first]['uuid'].lower()==guid
with disk.open('rb') as f,(work/'fat.img').open('wb') as o:
    f.seek(2097152)
    for _ in range(esp//2048):o.write(f.read(1048576))
out,err=run('fsck.fat','-n',work/'fat.img')
(work/'fat.verify').write_bytes(out+err)
lines=(out+err).decode().splitlines()
assert len(lines)==2 and lines[0].startswith('fsck.fat ') and re.fullmatch(r'.*: \d+ files, \d+/\d+ clusters',lines[1]),lines
print('PASS I-oracles: sgdisk clean without regeneration warnings, exact sfdisk geometry/PARTUUID, strict fsck.fat output')
# Use the maintained tree oracle with direct e2fsprogs from this isolated
# oracle container. No patched filesystem-tool implementation or source.
wrapper=work/'e2fs-local'
wrapper.write_text('#!/bin/sh\nshift\nexec "$@"\n');wrapper.chmod(0o755)
mod=SourceFileLoader('px71_e2tree',str(repo/'tools/e2tree')).load_module();mod.E2FS=str(wrapper)
output=io.StringIO()
with contextlib.redirect_stdout(output): assert mod.main(['e2tree',str(root)])==0
listing=output.getvalue();(work/'target.tree').write_text(listing)
actual={x.split('\t')[0]:x.split('\t') for x in listing.splitlines()}
# The package client's two copies, as the image's composer placed them on the medium, on the root and in its manifest.
pair=SourceFileLoader('distribution_pxg',str(repo/'tests/distribution-pxg')).load_module()
try:pair.installed(actual,run('debugfs','-R','cat '+pair.MANIFEST,root)[0].decode(),(source/'bin/pxg').read_bytes())
except ValueError as error:
    print(f'FAIL PAIR-install {profile}: {error}');sys.exit(1)
print(f'PASS PAIR-install {profile}: the client and its recovery copy on the installed root and in its manifest')
# px162: the root's profile (install.py's), ext3 by default: its entry and its type in both texts.
if profile in ('ext3','ext4'):
    entry='    protocol: limine\n    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={} rootfstype={} rw'.format(guid,profile)
    config=f'timeout: 5\ndefault_entry: 1\nverbose: yes\nserial: yes\n\n/PAX {profile}\n{entry}\n\n/PAX package maintenance\n{entry} pax.maintenance=pxg\n'
else:
    config=f'timeout: 5\nverbose: yes\nserial: yes\n\n/PAX ext2 developer preview\n    protocol: limine\n    path: boot():/boot/pax\n    cmdline: quiet root=PARTUUID={guid} rootfstype=ext2 rw\n'
changes={'/boot/limine/limine.conf':config.encode(),'/etc/fstab':f'PARTUUID={guid} / {profile} rw 0 1\ntmpfs /tmp tmpfs nosuid,nodev 0 0\n'.encode()}
changes['/etc/hostname']=b'pax\n'
# px106: the installer makes its user (pax) a member of group sudo, gid 27, appended to the source's lines
changes['/etc/group']=(source/'etc/group').read_bytes()+b'sudo:x:27:pax\n'
# pax#655: the installed login (/etc/pax-run `/bin/login`, and /etc/pax-login's text, root's, 0644, at the install's
# time) is written for a source that can run it: one carrying /bin/login, or the live entry (/etc/pax-live-login).
# A source with neither, as install.py's synthetic roots, keeps its own /etc/pax-run, the one program it has to boot
# to, and gets no /etc/pax-login. The texts here are independent bytes (user/install/prepare.lu's INSTALLED_RUN and
# installed_login()).
installed_login=(b'#!/bin/pelt\n'
    b"# The installed system's console login is /bin/login since px106; this\n"
    b'# file, written by pax-install, is kept for an /etc/pax-run that names it.\n'
    b'exec /bin/login\n')
login=(source/'bin/login').exists() or (source/'etc/pax-live-login').exists()
if login:changes.update({'/etc/pax-run':b'/bin/login\n','/etc/pax-login':installed_login})
changed_meta=set(changes)|{'/etc/passwd','/etc/group','/home/pax'}
expected=set()
for p in sorted(source.rglob('*')):
    path='/'+p.relative_to(source).as_posix();expected.add(path)
    row=actual[path];mode=0o755 if p.is_dir() or path.startswith('/bin/') or path=='/usr/lib/pax-recovery/pxg' else 0o644
    uid=gid=1000 if path=='/home/pax' else 0
    if path=='/root':mode=0o700
    if path=='/tmp':mode=0o1777
    if path in ['/proc','/sys']:mode=0o555
    if p.is_symlink():mode=0o777
    assert int(row[2],8)==mode and int(row[3])==uid and int(row[4])==gid,(path,row)
    if p.is_symlink():assert row[-1]=='-> '+os.readlink(p),(path,row)
    elif p.is_file():
        content=changes.get(path,p.read_bytes())
        assert row[-1]==hashlib.sha256(content).hexdigest(),(path,row)
    for i in [8,9,10]:assert row[i]==('1700000000.000000000' if path in changed_meta else '0.000000000'),(path,row)
allowed=expected|{'/lost+found'}
if login and '/etc/pax-login' not in expected:
    allowed.add('/etc/pax-login');row=actual['/etc/pax-login']
    assert int(row[2],8)==0o644 and row[3:5]==['0','0'] and row[-1]==hashlib.sha256(installed_login).hexdigest(),('/etc/pax-login',row)
    for i in [8,9,10]:assert row[i]=='1700000000.000000000',('/etc/pax-login',row)
if not login:assert '/etc/pax-login' not in actual,('/etc/pax-login',actual['/etc/pax-login'])
# pax#707: the installer writes /etc/fstab whether or not the medium carries one (the image's own media do not):
# root's, 0644, its text for the root's PARTUUID and profile, at the install's time.
if '/etc/fstab' not in expected:
    allowed.add('/etc/fstab');row=actual['/etc/fstab']
    assert int(row[2],8)==0o644 and row[3:5]==['0','0'] and row[-1]==hashlib.sha256(changes['/etc/fstab']).hexdigest(),('/etc/fstab',row)
    for i in [8,9,10]:assert row[i]=='1700000000.000000000',('/etc/fstab',row)
    print('PASS I-fstab-unshipped: a medium with no /etc/fstab installs one, root\'s, 0644, for the root\'s PARTUUID')
# The machine's name: the installer writes /etc/hostname whether or not the medium carries one, `pax` where nobody
# chose another: root's, 0644, at the install's time. Its manifest row is held with the others below.
if '/etc/hostname' not in expected:
    allowed.add('/etc/hostname');row=actual['/etc/hostname']
    assert int(row[2],8)==0o644 and row[3:5]==['0','0'] and row[-1]==hashlib.sha256(changes['/etc/hostname']).hexdigest(),('/etc/hostname',row)
    for i in [8,9,10]:assert row[i]=='1700000000.000000000',('/etc/hostname',row)
print('PASS I-login-installed: /etc/pax-run is /bin/login and /etc/pax-login the installed login\'s text, root\'s, 0644' if login else
      'PASS I-login-kept: a source with no /bin/login and no live entry keeps its own /etc/pax-run byte for byte; no /etc/pax-login')
# px93 (the contract's item 1): every fresh install writes its own manifest, an installer-generated file
# (user/install/manifest.lu): the image's identity and one row a listed path, each row held here to the
# installed root (tools/e2tree's sha256), so the install can be upgraded with no baseline.
listed=SourceFileLoader('px93_manifest',str(repo/'tools/install-manifest')).load_module().listed
mpath='/etc/pax-install/manifest'
assert '/etc/pax-install' in actual and mpath in actual,'no /etc/pax-install/manifest on the installed root'
assert int(actual['/etc/pax-install'][2],8)==0o755 and actual['/etc/pax-install'][3:5]==['0','0'],actual['/etc/pax-install']
assert int(actual[mpath][2],8)==0o644 and actual[mpath][3:5]==['0','0'],actual[mpath]
mtext,_e=run('debugfs','-R','cat '+mpath,root)
assert hashlib.sha256(mtext).hexdigest()==actual[mpath][-1],'the dumped manifest is not the listed one'
mlines=mtext.decode().splitlines()
assert mlines[0]=='pax-install manifest v1' and [l.split(' ')[0] for l in mlines[1:6]]==['commit','kernel','release','files','source'],mlines[:6]
# The line about the package client, where the source has one that says its release: the bytes the root has.
named=[l.split(' ') for l in mlines[6:] if l.startswith('client ')]
assert named==([['client',named[0][1],actual['/bin/pxg'][-1]]] if named else []),named
mrows={}
for l in mlines[6+len(named):]:
    k,mode,uid,gid,size,digest,path=l.split(' ',6);mrows[path]=(k,int(mode,8),int(uid),int(gid),int(size),digest)
for path,(k,mode,uid,gid,size,digest) in mrows.items():
    if k=='g':
        assert digest==(actual[path][-1] if path in actual else '-'),(path,digest)
        continue
    row=actual[path]
    assert int(row[2],8)==mode and (int(row[3]),int(row[4]))==(uid,gid),(path,row,mode)
    if k=='f':assert row[-1]==digest,(path,row,digest)
    if k=='l':assert hashlib.sha256(row[-1][3:].encode()).hexdigest()==digest,(path,row,digest)
assert {x for x in actual if listed(x)}<=set(mrows),{x for x in actual if listed(x)}-set(mrows)
assert mrows.get('/etc/hostname',('',))[0]=='g',('/etc/hostname',mrows.get('/etc/hostname'))
allowed|={'/etc/pax-install',mpath}
# px106: /etc/shadow, root's, mode 0600, every account locked (a scripted install sets no password: root `*`,
# the others `!`), each line the day of the install and Ubuntu's ages
allowed.add('/etc/shadow');row=actual['/etc/shadow']
assert int(row[2],8)==0o600 and row[3:5]==['0','0'],('/etc/shadow',row)
stext,_e=run('debugfs','-R','cat /etc/shadow',root)
assert re.fullmatch(r'root:\*:\d+:0:99999:7:::\npax:!:\d+:0:99999:7:::\n',stext.decode()),stext
print('PASS I-shadow: /etc/shadow 0600 root\'s, root and pax locked; /etc/group\'s sudo line names pax')
print(f'PASS I-manifest: /etc/pax-install/manifest, {len(mrows)} rows, every listed path of the root with its kind, mode, owner and bytes')
# gm01: every game of games.txt, its binary, its source and its engine's
catalog=[r.split() for r in (repo/'user/install/games.txt').read_text().splitlines() if r.strip() and not r.startswith('#')]
sums={w[1]:w[0] for w in (l.split() for l in (work/'payload/games.sha256').read_text().splitlines())}
if games=='yes':
    allowed.add('/home/pax/Games');row=actual['/home/pax/Games']
    assert int(row[2],8)==0o755 and row[3:5]==['1000','1000'],row
    for g,_rev,game_src,_name,_mode,_erev,engine_src in catalog:
        d='/home/pax/Games/'+g
        for path,mode,want in [(d,0o755,None),(d+'/'+g,0o755,sums[g]),(d+'/source.tar.gz',0o644,game_src),(d+'/engine.source.tar.gz',0o644,engine_src)]:
            allowed.add(path);row=actual[path]
            assert int(row[2],8)==mode and row[3:5]==['1000','1000'],(path,row)
            if want:assert row[-1]==want,(path,row,want)
    assert sorted(x for x in actual if x.startswith('/home/pax/Games/') and x.count('/')==4)==sorted('/home/pax/Games/'+r[0] for r in catalog)
else:assert not any('/Games' in x for x in actual)
assert set(actual)==allowed,(set(actual)-allowed,allowed-set(actual))
for path in ['/boot/pax','/boot/limine/limine-bios.sys','/boot/limine/limine.conf','/EFI/BOOT/BOOTX64.EFI']:
    out,err=run('mtype','-i',work/'fat.img','::'+path)
    src='/boot'+path if path.startswith('/EFI') else path
    content=changes.get(src,(source/src.lstrip('/')).read_bytes())
    assert out==content,path
print(f'PASS I-tree-{games}: every source path, byte, mode, owner, link target and whole-second time; games {games}'+(f' ({len(catalog)}: '+', '.join(r[0] for r in catalog)+', each with its source and its engine\'s)' if games=='yes' else '')+' bytes/modes/owners; no hidden game payload')
print(f'PASS I-boot-files: independent FAT byte readback, new configuration ({profile}) and PARTUUID')
