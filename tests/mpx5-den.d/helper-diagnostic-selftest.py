#!/usr/bin/env python3
"""Recorded Git/prepared-shell diagnostics, not broad fatal-prefix acceptance."""
from pathlib import Path
import copy,runpy
M=runpy.run_path(str(Path(__file__).with_name('contract.py')));judge=M['judge'];checks=0
PARAGRAPH='fatal: Could not read from remote repository.\n\nPlease make sure you have the correct access rights\nand the repository exists.\n'
SSH='error: cannot run ssh: No such file or directory\nfatal: unable to fork\n'
def fixture(name,fs,uid,profile):
 base='/tmp/den-contract-'+str(uid) if fs=='ram' else ('/home/den-root' if uid==0 else '/home/pax')+'/den-contract'
 err="pelt: git-upload-pack '"+base+"/parent-src': line 1: git-upload-pack: not found\n"+PARAGRAPH if name=='missing-upload' else SSH
 return dict(name=name,filesystem=fs,uid=uid,profile=profile,status=128,out='',err=err,before={},after={})
def check(label,row,want):
 global checks
 v=judge(row);assert (v['kind'],v['raw_exit'],v['suite_exit'])==(want,int(want=='FAIL'),int(want=='FAIL')),(label,v)
 checks+=1;print('PASS '+label)
for name in ('missing-upload','missing-ssh'):
 for fs in ('ram','home'):
  for uid in (0,1000):
   for profile in ('standard','minimal'):
    row=fixture(name,fs,uid,profile);tag=name+'-'+fs+'-'+str(uid)+'-'+profile;check(tag+'-recorded-exact',row,'PASS')
    for mutation in ('status0','status1','status2','status127','fatal-only','old-wire','extra-line','missing-line','no-final-newline','stdout','changed-state','equal-nonempty-state','wrong-first-line','wrong-context'):
     r=copy.deepcopy(row)
     if mutation.startswith('status'):r['status']=int(mutation[6:])
     elif mutation=='fatal-only':r['err']='fatal: helper missing\n'
     elif mutation=='old-wire':r.update(status=2,err='den: wire: io\n' if name=='missing-upload' else 'den: wire: Unsupported(ls-remote: io)\n')
     elif mutation=='extra-line':r['err']+='extra\n'
     elif mutation=='missing-line':r['err']='\n'.join(r['err'].split('\n')[1:])
     elif mutation=='no-final-newline':r['err']=r['err'][:-1]
     elif mutation=='stdout':r['out']='unexpected\n'
     elif mutation=='changed-state':r['after']={'x':dict(kind='F',mode=0o644,data='78')}
     elif mutation=='equal-nonempty-state':r['before']=r['after']={'x':dict(kind='F',mode=0o644,data='78')}
     elif mutation=='wrong-first-line':r['err']=r['err'].replace('pelt: ','',1) if name=='missing-upload' else r['err'].replace('ssh:','git-upload-pack:',1)
     else:r['filesystem']='unknown'
     check(tag+'-reject-'+mutation,r,'FAIL')
    if name=='missing-upload':
     r=copy.deepcopy(row);r['err']=r['err'].replace('/parent-src','/other-src');check(tag+'-reject-unbound-path',r,'FAIL')
print('PASS helper diagnostic controls='+str(checks)+'; synthetic rows only; no command/engine/VM execution')
