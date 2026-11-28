#!/usr/bin/env python3
"""Paired Linux CPU/wall/RSS readings; no new ratio threshold or hidden retry."""
from pathlib import Path
import hashlib,json,os,shlex,statistics,subprocess,sys
images,oracle,out=map(Path,sys.argv[1:]);images=images.resolve();oracle=oracle.resolve();out.mkdir();out=out.resolve()
assert sys.platform.startswith('linux'),'performance record is Linux-only'
assert hashlib.sha256(oracle.read_bytes()).hexdigest()=='c4848492938c4ebfffbefe1fbbaa68b9af90c86d1f6a20e76816c5ff37fcfa60','wrong Git oracle binary'
assert subprocess.check_output([str(oracle),'--version'],text=True).strip()=='git version 2.56.0'
den=images/'den/den';helper=images/'contract-bin/den-witness'
assert hashlib.sha256(den.read_bytes()).hexdigest()==(images/'den/sums.txt').read_text().split()[1]
home=out/'home';home.mkdir();(out/'empty-template').mkdir();(out/'bin').mkdir()
config=out/'gitconfig';config.write_text('[user]\n\tname = Den Contract\n\temail = contract@example.invalid\n[init]\n\tdefaultBranch = main\n[commit]\n\tgpgsign = false\n[gc]\n\tauto = 0\n[maintenance]\n\tauto = false\n')
env={'HOME':str(home),'SHELL':'/bin/sh','PATH':str(oracle.parent)+':/usr/bin:/bin','LC_ALL':'C','TZ':'UTC','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':str(config),'GIT_EXEC_PATH':str(oracle.parent.parent/'libexec/git-core'),'GIT_TEMPLATE_DIR':str(out/'empty-template'),'GIT_TERMINAL_PROMPT':'0','GIT_AUTHOR_NAME':'Den Contract','GIT_AUTHOR_EMAIL':'contract@example.invalid','GIT_COMMITTER_NAME':'Den Contract','GIT_COMMITTER_EMAIL':'contract@example.invalid','GIT_AUTHOR_DATE':'1700000000 +0000','GIT_COMMITTER_DATE':'1700000000 +0000','GIT_EDITOR':'false','GIT_PAGER':'cat','PAGER':'cat'}
for name in ['upload','receive']:
 p=out/'bin'/('den-'+name);p.write_text('#!/bin/sh\nexec '+shlex.quote(str(den))+' '+name+'-pack "$1"\n');p.chmod(0o755);env['DEN_'+name.upper()+'_PACK']=str(p)
results=[]
def command(tool,args,cwd):
 x=subprocess.run([str(tool),*args],cwd=cwd,env=env,capture_output=True);assert x.returncode==0,(args,x.returncode,x.stderr[-1000:]);return x.stdout

def measured(label,tool,args,cwd,rep):
 x=subprocess.run([str(helper),'--measure',str(tool),*args],cwd=cwd,env=env,capture_output=True)
 text=x.stderr.decode(errors='replace');rows=[json.loads(s[len('DEN_MEASURE '):]) for s in text.splitlines() if s.startswith('DEN_MEASURE ')];assert len(rows)==1
 r=rows[0];r.update(label=label,tool='den' if tool==den else 'git' if tool==oracle else 'floor',repetition=rep)
 (out/(label+'-'+r['tool']+'-'+str(rep)+'.stdout')).write_bytes(x.stdout);(out/(label+'-'+r['tool']+'-'+str(rep)+'.stderr')).write_bytes(x.stderr)
 results.append(r);assert x.returncode==r['status']==0,(label,tool,x.returncode,text[-1000:]);return r
try:
 floor=measured('exec-floor',Path('/bin/true'),[],out,0);floor['tool']='floor'
 for count in [454,12000]:
  source=out/('source-'+str(count));source.mkdir();command(oracle,['init','-q'],source)
  for n in range(count):
   p=source/('d'+str(n//100))/('f'+str(n)+'.txt');p.parent.mkdir(exist_ok=True);p.write_text('base '+str(n)+'\n')
  command(oracle,['add','-A'],source);command(oracle,['commit','-qm','base'],source)
  base=command(oracle,['rev-parse','HEAD'],source).decode().strip()
  (source/'d0/f0.txt').write_text('changed\n');command(oracle,['commit','-am','remote'],source)
  target=command(oracle,['rev-parse','HEAD'],source).decode().strip()
  for rep in range(3):
   order=[den,oracle] if rep%2==0 else [oracle,den]
   for tool in order:
    for kind in ['ff','merge']:
     dest=out/(str(count)+'-'+str(rep)+'-'+('den' if tool==den else 'git')+'-'+kind)
     command(oracle,['update-ref','refs/heads/main',base],source)
     command(tool,['clone','-q','file://'+str(source),str(dest)],out)
     # This first scan is cold-index, not a claimed cold OS page cache.
     measured(str(count)+'-'+kind+'-status-cold-index',tool,['status','--porcelain'],dest,rep)
     measured(str(count)+'-'+kind+'-status-warm-index',tool,['status','--porcelain'],dest,rep)
     measured(str(count)+'-'+kind+'-diff-warm-index',tool,['diff','--quiet'],dest,rep)
     if kind=='merge':
      (dest/'local.txt').write_text('local\n');command(tool,['add','local.txt'],dest);command(tool,['commit','-q','-m','local'],dest)
     command(oracle,['update-ref','refs/heads/main',target],source)
     measured(str(count)+'-pull-'+kind,tool,['pull','--no-rebase'],dest,rep)
     command(oracle,['-c','safe.directory='+str(dest),'fsck','--full','--no-dangling'],dest)
finally:
 summary={}
 for label in sorted({r['label'] for r in results if r['tool']!='floor'}):
  pair={name:[r for r in results if r['label']==label and r['tool']==name] for name in ('den','git')}
  if not all(pair.values()):continue
  entry={}
  for field in ['wall_seconds','maxrss_bytes']:
   a,b=[statistics.median(r[field] for r in pair[n]) for n in ('den','git')];entry[field]={'den':a,'git':b,'ratio':a/b if b else None}
  a,b=[statistics.median(r['user_seconds']+r['system_seconds'] for r in pair[n]) for n in ('den','git')];entry['cpu_seconds']={'den':a,'git':b,'ratio':a/b if b else None};summary[label]=entry
 (out/'performance.json').write_text(json.dumps({'source':(images/'den/source.txt').read_text(),'readings':results,'summary':summary,'limits':'observations only; cold-index is not cold OS cache; child/descendant maximum RSS is not simultaneous process-tree RSS; exec floor retained'},indent=2)+'\n')
 for label,value in summary.items():print('OBSERVE DEN-GIT '+label+' '+json.dumps(value,sort_keys=True),flush=True)
