#!/usr/bin/env python3
"""Reconstruct controlled witness data and check it with the pinned Git oracle."""
from pathlib import Path
import hashlib,json,os,runpy,stat,subprocess,sys,tempfile
oracle,rawdir,out=map(Path,sys.argv[1:]);oracle=oracle.resolve();assert hashlib.sha256(oracle.read_bytes()).hexdigest()=='c4848492938c4ebfffbefe1fbbaa68b9af90c86d1f6a20e76816c5ff37fcfa60'
assert subprocess.check_output([str(oracle),'--version'],text=True).strip()=='git version 2.56.0'
out.mkdir();parse=runpy.run_path(str(Path(__file__).with_name('contract.py')))['parse'];reports=[]
with tempfile.TemporaryDirectory() as temp:
 base=Path(temp);home=base/'home';home.mkdir();empty=base/'hooks';empty.mkdir();template=base/'template';template.mkdir()
 env={'HOME':str(home),'SHELL':'/bin/sh','PATH':str(oracle.parent)+':/usr/bin:/bin','LC_ALL':'C','TZ':'UTC','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_EXEC_PATH':str(oracle.parent.parent/'libexec/git-core'),'GIT_TEMPLATE_DIR':str(template),'GIT_TERMINAL_PROMPT':'0'}
 counter=0
 for raw in sorted(rawdir.rglob('uid*.raw')):
  rows=parse(raw.read_bytes())
  for row in rows:
   for side in ['before','after']:
    snapshot=row[side]
    if '.git/HEAD' not in snapshot:continue
    root=base/('repo'+str(counter));counter+=1;root.mkdir();links={n for n,e in snapshot.items() if e['kind']=='L'}
    for name,e in sorted(snapshot.items(),key=lambda p:(p[1]['kind']=='L',p[0])):
     assert not any(str(parent) in links for parent in Path(name).parents),'symlink ancestor in witness'
     if name=='.':continue
     assert not name.endswith(('/commondir','/objects/info/alternates','/objects/info/http-alternates')),'foreign object indirection'
     dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True)
     if e['kind']=='D':dest.mkdir(exist_ok=True)
     elif e['kind']=='L':dest.symlink_to(bytes.fromhex(e['data']).decode())
     else:dest.write_bytes(bytes.fromhex(e['data']));dest.chmod(e['mode']&0o777)
    # fsck is an object/index check, not permission to execute captured config.
    # Sanitise only this disposable reconstruction, never the recorded snapshot.
    configs=[root/'.git/config',*list((root/'.git/modules').glob('*/config'))] if (root/'.git/modules').exists() else [root/'.git/config']
    for config in configs:
     if config.is_symlink():raise AssertionError('symlinked oracle config')
     config.write_text('[core]\n\trepositoryformatversion = 0\n\tbare = true\n\tfsmonitor = false\n')
    gitdirs=[root/'.git',*list((root/'.git/modules').glob('*/'))] if (root/'.git/modules').exists() else [root/'.git']
    for gitdir in gitdirs:
     if not (gitdir/'HEAD').is_file():continue
     x=subprocess.run([str(oracle),'--git-dir='+str(gitdir),'-c','safe.directory='+str(root),'-c','core.hooksPath='+str(empty),'fsck','--full','--no-dangling'],env=env,capture_output=True)
     label=str(counter)+'-'+row['name']+'-'+row['filesystem']+'-'+side+'-'+gitdir.name
     (out/(label+'.stdout')).write_bytes(x.stdout);(out/(label+'.stderr')).write_bytes(x.stderr)
     reports.append(dict(row=row['name'],filesystem=row['filesystem'],side=side,status=x.returncode))
     assert x.returncode==0,(label,x.stderr.decode(errors='replace'))
(out/'oracle.result.json').write_text(json.dumps({'oracle':'git 2.56.0','checks':reports},indent=2)+'\n')
print('PASS DEN-pinned-oracle complete reconstructed object/index checks='+str(len(reports)),flush=True)
