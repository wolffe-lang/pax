#!/usr/bin/env python3
"""Independent lstat/hash oracle for the Wolf snapshot and staging manifest."""
from pathlib import Path
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

program, work = map(Path, sys.argv[1:])
work.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(dir=work, prefix='snapshot-') as tmp:
    w=Path(tmp); src=w/'source'; src.mkdir()
    for d in ['dev','proc','sys','tmp','lost+found','bin',"a ' directory"]:
        (src/d).mkdir()
    for d in ['dev','proc','sys','tmp']: (src/d/'omitted').write_text('not copied')
    (src/'bin/tool').write_bytes(bytes(range(256))*20000)
    (src/'bin/tool').chmod(0o751)
    os.link(src/'bin/tool', src/"a ' directory/hard link")
    os.symlink('../bin/tool', src/"a ' directory/symlink")
    (src/'empty').touch()
    # px112: a running system's state under /var/run (sudo's timestamps, burrowd's pid) and
    # burrowd's host key and log stay out of the walk; /var/run itself and the configuration stay in.
    RUNTIME={'/etc/burrowd/ssh_host_ed25519_key','/etc/burrowd/ssh_host_ed25519_key.pub','/var/log/burrowd.log'}
    # px133: logd's kern.log and its rotations, the login records and the logs logd rotates.
    LOGS=['kern.log','kern.log.1','kern.log.4','wtmp','wtmp.1','btmp','btmp.1','sudo.log.1','burrowd.log.1',
          'pax-upgrade.log.1']
    RUNTIME|={'/var/log/'+n for n in LOGS}
    for d in ['var/run/sudo/ts','var/log','etc/burrowd']: (src/d).mkdir(parents=True)
    (src/'var/run/sudo/ts/0').write_text('a timestamp record')
    (src/'var/run/burrowd.pid').write_text('123\n')
    (src/'var/log/burrowd.log').write_text('a log line\n')
    for n in LOGS: (src/'var/log'/n).write_text('px133: a running system\'s log\n')
    (src/'etc/burrowd/burrowd_config').write_text('ListenAddress 127.0.0.1\n')
    (src/'etc/burrowd/ssh_host_ed25519_key').write_text('not a key');(src/'etc/burrowd/ssh_host_ed25519_key').chmod(0o600)
    (src/'etc/burrowd/ssh_host_ed25519_key.pub').write_text('not a key either')
    # The oracle compares one pre-walk metadata set. Under relatime, an old
    # atime would advance when the earlier hard-link alias is hashed, before
    # the later alias is lstat'ed. Keep atime newer than mtime AND ctime so
    # our reads do not mutate the fixture (works on relatime and noatime).
    atime_ns=(time.time_ns()//1_000_000_000+86400)*1_000_000_000+123456789
    for p in [src, *src.rglob('*')]: os.utime(p, ns=(atime_ns,1700000001987654321),follow_symlinks=False)
    expected={}
    for p in [src, *sorted(src.rglob('*'))]:
        rel='/' if p==src else '/'+p.relative_to(src).as_posix()
        if any(rel.startswith('/'+x+'/') for x in ['dev','proc','sys','tmp','var/run']) or rel in RUNTIME: continue
        st=p.lstat()
        expected[rel]=(st.st_mode&0o7777,st.st_uid,st.st_gid,st.st_mtime_ns//1_000_000_000,st.st_atime_ns//1_000_000_000,st.st_ctime_ns//1_000_000_000)
    out=subprocess.run([program,src,w/'copy',w/'attrs'],capture_output=True,text=True)
    assert out.returncode==0,(out.stdout,out.stderr)
    actual={}
    for line in (w/'attrs').read_text().splitlines():
        row=shlex.split(line)
        actual[row[0]]=(int(row[1],8), *map(int,row[2:]))
    assert (src/'bin/tool').stat().st_atime_ns==atime_ns,'fixture reads changed the shared inode atime'
    assert actual==expected,(actual,expected)
    assert (w/'copy/bin/tool').read_bytes()==(src/'bin/tool').read_bytes()
    assert (w/'copy/bin/tool').stat().st_ino==(w/"copy/a ' directory/hard link").stat().st_ino
    assert os.readlink(w/"copy/a ' directory/symlink")=='../bin/tool'
    for d in ['dev','proc','sys','tmp']: assert list((w/'copy'/d).iterdir())==[]
    print('PASS I-metadata: bytes, numeric ids, modes, hard links, symlinks, quoted names, whole-second times')
    print('PASS I-exclusions: mountpoints preserved, runtime contents omitted')
    assert (w/'copy/var/run').is_dir() and list((w/'copy/var/run').iterdir())==[],list((w/'copy/var/run').iterdir())
    assert (w/'copy/etc/burrowd/burrowd_config').exists() and (w/'copy/var/log').is_dir()
    assert not any((w/'copy'/r.lstrip('/')).exists() for r in RUNTIME)
    print('PASS I-runtime-state: /var/run kept and empty (/var/run/sudo/ts and burrowd.pid left out); burrowd\'s host key, its .pub and its log left out, its configuration copied; logd\'s kern.log and rotations, wtmp, btmp and the rotated logs left out (px133)')
    for mode in ['bytes','tree']:
        out=subprocess.run([program,src,w/('changed-'+mode),w/('attrs-'+mode),mode],capture_output=True,text=True)
        assert out.returncode==1 and 'source_changed' in out.stderr,(out.stdout,out.stderr)
    print('PASS I-source-mutation: changed bytes and tree entries refused')
    out=subprocess.run([program,src,w/'changed-runtime-dir',w/'attrs-runtime-dir','runtime-dir'],capture_output=True,text=True)
    made=(out.returncode,out.stderr.strip()[-120:])
    (src/'z-last').write_text('last source file')
    out=subprocess.run([program,src,w/'interrupted',w/'attrs-interrupted','interrupt'],capture_output=True,text=True)
    assert out.returncode==1 and 'stage: io' in out.stderr,(out.stdout,out.stderr)
    assert (w/'interrupted/bin/tool').exists()
    print('PASS I-interrupted-copy: missing late input aborts after a partial scratch copy, before target access')
    (src/'lost+found/recovered').write_text('must not be lost')
    out=subprocess.run([program,src,w/'bad-copy',w/'bad-attrs'],capture_output=True,text=True)
    assert out.returncode==1 and 'recovered_files' in out.stderr,(out.stdout,out.stderr)
    assert not (w/'bad-copy').exists()
    print('PASS I-lost-found: recovered files refused before staging')
    # px114 (pax#329): what a live system writes while it runs is never an install's. The census
    # (notes/px114/census.txt): kernel/dhcp's lease in /var/lib/dhcp and /etc/resolv.conf; root's
    # files at the top of the tree (its home is /: pelt's history, lope's store); sudo's log.
    # Beside them, the neighbours each rule must leave alone. Each row prints PASS or FAIL by name.
    rt=w/'runtime'; failed=[]
    def put(rel,text='x\n'):
        p=rt/rel.lstrip('/'); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(text)
    for rel,text in [('/var/lib/dhcp/pax.lease','state bound\naddress 10.0.2.15\n'),('/etc/resolv.conf','nameserver 10.0.2.3\n'),
                     ('/.sh_history','pax-install\n'),('/.local/share/lope/store','lope-store 1\n'),('/.cache/wolf/entry','cache\n'),
                     ('/var/log/sudo.log','root : COMMAND=/bin/true\n'),
                     ('/var/log/boot.log','== boot 3\n'),('/var/log/boot.log.1','== boot 1\n'),('/var/log/boot.summary','3 x previous=2\n'),
                     ('/var/log/boot.logs/keep','not a boot log\n'),
                     ('/Trash/files/old-notes','trashed at the stick\n'),('/Trash/info/old-notes.trashinfo','[Trash Info]\nPath=/old-notes\n'),
                     ('/var/lib/pkg/db','package state\n'),('/var/libx/keep','kept\n'),('/etc/resolv.conf.d/keep','kept\n'),
                     ('/run/user/1000/notes','a user\'s own\n'),('/run/report/install-1.progress','{}\n'),('/runner/keep','kept\n'),
                     ('/etc/burrowd/burrowd_config','kept\n'),('/var/run/old.pid','1\n'),
                     ('/etc/sudoers.d/pax-setup','the install stick\'s rule\n'),('/etc/sudoers.d/pax-setup.local','kept\n'),
                     ('/etc/sudoers.d/wheel','kept\n'),
                     ('/home/pax/.sh_history','a home below the top\n'),('/var/log/kept','another log\n'),('/bin/tool','tool\n')]:
        put(rel,text)
    def take(name,mode=None):
        out=subprocess.run([program,rt,w/('rt-'+name),w/('rt-'+name+'.attrs')]+([mode] if mode else []),capture_output=True,text=True)
        attrs=set()
        if (w/('rt-'+name+'.attrs')).exists():
            attrs={shlex.split(l)[0] for l in (w/('rt-'+name+'.attrs')).read_text().splitlines()}
        return out,attrs,w/('rt-'+name)
    def row(name,ok,what):
        print(('PASS ' if ok else 'FAIL ')+name+': '+what,flush=True)
        if not ok: failed.append(name)
    out,attrs,copy=take('walk')
    assert out.returncode==0,(out.stdout,out.stderr)
    def gone(paths):
        return [p for p in paths if p in attrs or os.path.lexists(str(copy)+p)]
    left=gone(['/var/lib/dhcp','/var/lib/dhcp/pax.lease'])
    row('I-runtime-lease',not left,'kernel/dhcp\'s /var/lib/dhcp and its lease neither copied nor listed'+(' (copied or listed: '+', '.join(left)+')' if left else ''))
    left=gone(['/etc/resolv.conf'])
    row('I-runtime-resolv',not left,'kernel/dhcp\'s /etc/resolv.conf neither copied nor listed'+(' (copied or listed)' if left else ''))
    top=sorted({p for p in attrs if p.startswith('/.')}|{'/'+x.name for x in copy.iterdir() if x.name.startswith('.')})
    row('I-runtime-root-home',not top,'no top-level dot name (root\'s home is /: pelt\'s history, lope\'s store, a cache) copied or listed'+(' ('+', '.join(top)+')' if top else ''))
    left=gone(['/var/log/sudo.log'])
    row('I-runtime-sudo-log',not left and '/var/log' in attrs,'sudo\'s log neither copied nor listed; /var/log itself both'+(' (the log copied or listed)' if left else ''))
    # px118: the boot log (user/bootlog) is the running machine's own, as sudo's is.
    left=gone(['/var/log/boot.log','/var/log/boot.log.1','/var/log/boot.summary'])
    row('I-runtime-boot-log',not left,'the boot log, its rotations and its summary neither copied nor listed'+(' (copied or listed: '+', '.join(left)+')' if left else ''))
    # pax#331: trash keeps a user's trash in ~/Trash, and root's home is /, so root's is /Trash.
    left=gone(['/Trash','/Trash/files','/Trash/files/old-notes','/Trash/info','/Trash/info/old-notes.trashinfo'])
    row('I-runtime-root-trash',not left,'trash\'s /Trash (root\'s ~/Trash, its home /) neither copied nor listed'+(' (copied or listed: '+', '.join(left)+')' if left else ''))
    # /run is a fresh tmpfs at every boot: what is in it is the running machine's own.
    left=sorted({p for p in attrs if p.startswith('/run/')}|{'/run/'+x.name for x in (copy/'run').iterdir()})
    row('I-runtime-run',not left and '/run' in attrs,'what is in /run neither copied nor listed; /run itself both'+(' ('+', '.join(left)+')' if left else ''))
    # The rule that lets the graphical installer start an install exists on the install stick alone.
    left=gone(['/etc/sudoers.d/pax-setup'])
    row('I-stick-rule',not left and '/etc/sudoers.d' in attrs,'the install stick\'s own sudo rule neither copied nor listed; /etc/sudoers.d itself both'+(' (the rule copied or listed)' if left else ''))
    keep=['/runner/keep','/etc/sudoers.d/pax-setup.local','/etc/sudoers.d/wheel','/var/lib','/var/lib/pkg','/var/lib/pkg/db','/var/libx/keep','/etc/resolv.conf.d/keep','/home/pax/.sh_history','/var/log/kept','/var/log/boot.logs/keep','/bin/tool']
    lost=[p for p in keep if p not in attrs or not os.path.lexists(str(copy)+p)]
    lost+=[p for p in keep if (rt/p.lstrip('/')).is_file() and p not in lost and (copy/p.lstrip('/')).read_bytes()!=(rt/p.lstrip('/')).read_bytes()]
    row('I-runtime-neighbours',not lost,'package state under /var/lib, /var/libx, /etc/resolv.conf.d, /runner, other files of /etc/sudoers.d, a dot name in a home and another log copied and listed'+(' (lost: '+', '.join(lost)+')' if lost else ''))
    out,attrs,copy=take('renewal','renewal')
    ok=out.returncode==0 and not gone(['/var/lib/dhcp/pax.lease','/etc/resolv.conf'])
    row('I-runtime-renewal',ok,'the lease and resolv.conf rewritten between the two walks (a renewal at T1): the copy completes'+('' if ok else ' (exit '+str(out.returncode)+': '+out.stderr.strip()[-200:]+')'))
    out,attrs,copy=take('run-busy','run-busy')
    ok=out.returncode==0 and not any(p.startswith('/run/') for p in attrs)
    row('I-runtime-run-busy',ok,'a directory made in /run and a file changed below it between the two walks: the copy completes'+('' if ok else ' (exit '+str(out.returncode)+': '+out.stderr.strip()[-200:]+')'))
    # What is left out may appear while the source is copied: a first refused login makes btmp, root's first command its
    # shell's history, a program of a user a file in /tmp. The directory it appears in has another size and other times
    # then, and that is no change of what is installed.
    row('I-runtime-new-tmp',made[0]==0,'a file made in /tmp between the two walks: the copy completes'+('' if made[0]==0 else ' (exit %d: %s)'%made))
    for name,rel in [('btmp','/var/log/btmp'),('sudo','/var/log/sudo.log.1'),('utmp','/var/run/utmp'),('history','/.viminfo'),
                     ('lease','/var/lib/dhcp/pax.lease'),('resolv','/etc/resolv.conf'),('key','/etc/burrowd/ssh_host_ed25519_key')]:
        fresh=rt/rel.lstrip('/')
        if name=='lease': shutil.rmtree(fresh.parent)
        elif fresh.exists(): fresh.unlink()
        out,attrs,copy=take('new-'+name,'new:'+rel)
        ok=out.returncode==0 and not gone([rel])
        row('I-runtime-new-'+name,ok,rel+' made between the two walks: the copy completes without it'+('' if ok else ' (exit '+str(out.returncode)+': '+out.stderr.strip()[-160:]+')'))
        fresh.unlink(missing_ok=True)
    # What is not left out is a change of the source, in the same directories too.
    for name,rel in [('log','/var/log/other'),('etc','/etc/other'),('top','/other'),('lib','/var/lib/other'),('burrowd','/etc/burrowd/other')]:
        out,attrs,copy=take('stop-'+name,'new:'+rel)
        ok=out.returncode==1 and 'source_changed' in out.stderr
        row('I-source-new-'+name,ok,rel+' made between the two walks: refused'+('' if ok else ' (exit '+str(out.returncode)+')'))
        (rt/rel.lstrip('/')).unlink(missing_ok=True)
    # The package client's two copies and the recovery copy's directory: root's and 0755 whatever the source has. PID 1 and
    # the client refuse a copy that another account may write. The files beside them keep their own.
    cl=w/'client'; own={'/bin/pxg':0o6775,'/usr/lib/pax-recovery/pxg':0o777,'/usr/lib/pax-recovery':0o777}
    beside={'/bin/pxg-other':0o775,'/usr/lib/pax-recovery/other':0o664,'/usr/lib':0o775}
    for rel in ['/bin/pxg','/usr/lib/pax-recovery/pxg',*[r for r in beside if r!='/usr/lib']]:
        p=cl/rel.lstrip('/'); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(rel)
    for rel,mode in {**own,**beside}.items():
        p=cl/rel.lstrip('/')
        if os.geteuid()==0: os.chown(p,1000,1000)
        p.chmod(mode)
    out=subprocess.run([program,cl,w/'client-copy',w/'client.attrs'],capture_output=True,text=True)
    got={(r:=shlex.split(l))[0]:tuple(r[1:4]) for l in (w/'client.attrs').read_text().splitlines()} if out.returncode==0 else {}
    bad=[f'{p} {got.get(p)}' for p in own if got.get(p)!=('0755','0','0')]
    row('I-client-mode',not bad,'both copies of the package client and the recovery directory are root\'s, 0755, whatever the source has'+(' ('+', '.join(bad)+')' if bad else ''))
    st={p:(cl/p.lstrip('/')).lstat() for p in beside}
    bad=[f'{p} {got.get(p)}' for p,m in beside.items() if got.get(p)!=(f'{m:04o}',str(st[p].st_uid),str(st[p].st_gid))]
    row('I-client-mode-neighbours',not bad,'the files beside them, and the directories above, keep the source\'s owner and mode'+(' ('+', '.join(bad)+')' if bad else ''))
    if failed: sys.exit(1)
