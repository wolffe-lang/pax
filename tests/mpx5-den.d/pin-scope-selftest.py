#!/usr/bin/env python3
"""Exact public scope/CI controls. Synthetic data only; no compiler, engine or VM."""
from pathlib import Path
import ast,collections,copy,hashlib,json,os,runpy,shutil,subprocess,sys,tempfile
D=Path(__file__).resolve().parent;R=D.parent.parent
M=runpy.run_path(str(D/'pin-scope.py'));B=M['B'];profile=json.loads((D/'contract-pin.json').read_text())
checks=0

def check(name,ok):
 global checks
 assert ok,name;checks+=1;print('PASS '+name,flush=True)

for script in ('contract-oracle.py','contract-performance.py'):
 tree=ast.parse((D/script).read_text())
 node=next(n.value for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='env' for t in n.targets))
 fields={k.value:v for k,v in zip(node.keys,node.values)}
 check('relocated-exec-path-explicit-'+script,'GIT_EXEC_PATH' in fields and 'oracle.parent.parent' in ast.unparse(fields['GIT_EXEC_PATH']) and 'libexec/git-core' in ast.unparse(fields['GIT_EXEC_PATH']))
 check('relocated-template-explicit-'+script,'GIT_TEMPLATE_DIR' in fields)
 check('relocated-prefix-PATH-first-'+script,'oracle.parent' in ast.unparse(fields['PATH']))

with tempfile.TemporaryDirectory(prefix='den-public-scope-',dir=os.environ.get('TMPDIR')) as td:
 base=Path(td);fixture=base/'positive.json'
 x=subprocess.run([sys.executable,'-I','-B',str(D/'contract-selftest.py'),'--fixture',str(fixture)],capture_output=True,text=True,cwd=R)
 assert x.returncode==0,x.stderr
 data=json.loads(fixture.read_text());assert data['kind']=='synthetic positive controls, not an application take'
 basic=data['rows']
 for row in basic:
  if row['name'] in profile['pin_scope']['helpers']:row.update(profile['pin_scope']['helpers'][row['name']])
 root=base/'records';root.mkdir();images=root/'mpx5-den';(images/'den').mkdir(parents=True)
 binary=b'synthetic binary receipt; NEVER EXECUTED';sha=hashlib.sha256(binary).hexdigest();head='c'*40
 (images/'den/den').write_bytes(binary);(images/'den/sums.txt').write_text('den '+sha+' '+str(len(binary))+'\n')
 (images/'den/source.txt').write_text('den '+profile['target']+'\nwolf wolf '+profile['wolf']+' (fixture)\nlupin lupin '+profile['lupin']+' (fixture)\nstd '+profile['std']+'\napplication '+profile['version_lines'][profile['target']]+'\nbuilds 4 identical; checkouts 2\n')
 check('bind-actual-constructed-receipt',M['receipt'](images,profile)==sha)
 templates={}
 def folder(context,p):return root/('mpx5-den-contract-'+context+'-'+p)
 def write(context,p,u,rows):
  f=folder(context,p);dest=f/('uid'+str(u))/('uid'+str(u));dest.mkdir(parents=True,exist_ok=True)
  raw=B['frame'](rows,profile['target'],sha,profile,u,p)
  (dest.parent/('uid'+str(u)+'.raw')).write_bytes(raw)
  results=[dict(row=r['name'],filesystem=r['filesystem'],**B['M']['judge'](dict(r,source=profile['target'],merge_policy='ideal'))) for r in B['M']['parse'](raw)]
  value=dict(profile=p,uid=u,source=profile['target'],binary_sha256=sha,identity_pass=True,serial_sha256=hashlib.sha256(raw).hexdigest(),results=results)
  target=dest/'contract.result.json';target.write_text(json.dumps(value))
  if context=='linux':
   (f/('uid'+str(u)+'.raw')).write_bytes(raw);(f/('uid'+str(u)+'.raw.rc')).write_text('0\n')
  else:
   firmware=context.split('-')[1];serial='kernel: '+head+' sha256 '+'d'*64+'\nfirmware: '+('bios' if firmware=='bios' else 'uefi64 fixture')+'\nfstab: /dev/vda on /home: ext2, read-write, write-back\n'
   for role in (0,1000):
    q=f/('uid'+str(role))/('uid'+str(role)+'.raw')
    if q.exists():serial+=q.read_text()
   serial+='PAX: init /bin/sh ended with status 0; nothing left to run\nhalt\n';(f/'serial.log').write_text(serial)
   (f/'halt.log').write_text('HALTED in pax_halt; accel kvm; quit -> 0\n');(f/'disk-fsck.log').write_text('synthetic disk check only\n');(f/'disk-fsck.actual.exit').write_text('0\n')
  return target
 def build(contexts):
  for c in contexts:
   for p in ('standard','minimal'):
    for u in (0,1000):
     rows=[dict(copy.deepcopy(r),filesystem=fs) for fs in ('ram','home') for r in basic];templates[c,p,u]=rows;write(c,p,u,rows)
 def logs(pax):
  lines=['mpx5-den: PASS R0 (build): synthetic wrapper guard'];runs=[]
  for c in sorted(pax):
   tier,firmware=c.split('-')
   required=[f'{k} {tier} {firmware} {who}:' for k in ('D1','D2') for who in ('den-root','den-user')]+[f'D3 {tier} {firmware}:',f'D4 {tier} {firmware}:']+[f'L{i} {firmware}:' for i in range(1,6)]+[f'{k} {tier} {firmware} {who}:' for k in ('R1','R2') for who in ('remote-root','remote-user')]+[f'R3 {tier} {firmware}:',f'R4 remote {tier} {firmware}:']
   lines.extend('mpx5-den: PASS '+k+' synthetic'+(' ['+tier+']' if k.startswith('L') else '') for k in required)
   lines.extend('FAIL DEN-contract '+tier+' '+firmware+' '+p for p in ('standard','minimal'))
   runs.extend([tier+' '+firmware+' den den halt-status=0 accel=kvm serial='+'e'*64,tier+' '+firmware+' den-login rows-status=0 serial='+'e'*64,tier+' '+firmware+' den-remote den halt-status=0 accel=kvm serial='+'e'*64])
  for _ in range(len(pax)+1):
   for name,label in [('missing-upload','missing-upload-helper'),('missing-ssh','missing-ssh')]:
    for fs in ('ram','home'):
     for uid in (0,1000):
      for p in ('standard','minimal'):lines.append('FAIL DEN-'+label+' raw_exit=1 '+name+'-'+fs+'-uid'+str(uid)+'-'+p+' semantic/object/state mismatch')
  lines+=['FAIL D0: den contract Linux standard; den contract Linux minimal;','mpx5-den: mpx5-den: FAIL']
  log=root/'suite.log';log.write_text('\n'.join(lines)+'\n');(root/'mpx5-den-runs.txt').write_text('\n'.join(runs)+'\n');return log
 build({'linux','native-bios'});log=logs({'native-bios'})
 def qualify(actual=1):return M['qualify'](root,profile,sha,head,'native','bios','kvm',actual,log)
 value=qualify();check('scoped-single-leg-and-Linux64-16-each',value['rows']['PASS']==128 and value['rows']['FAIL']==32 and value['identity_passes']==8 and len(value['unchanged'])==32)
 def rejects(name,action):
  try:action()
  except (AssertionError,KeyError,FileNotFoundError):check(name,True)
  else:check(name,False)
 for p in ('standard','minimal'):
  for u in (0,1000):
   original=templates['native-bios',p,u]
   for i,row in enumerate(original):
    if row['name'] not in ('missing-upload','missing-ssh'):continue
    for mutation in ('status0','status1','status3','status128','fixed128fatal','stdout','stderr','newline','before','after','equal-nonempty'):
     rows=copy.deepcopy(original);z=rows[i]
     if mutation.startswith('status'):z['status']=int(mutation[6:])
     elif mutation=='fixed128fatal':z.update(status=128,err='fatal: helper missing\n')
     elif mutation=='stdout':z['out']='extra\n'
     elif mutation=='stderr':z['err']='den: wire: changed\n'
     elif mutation=='newline':z['err']=z['err'].rstrip('\n')
     elif mutation in ('before','after'):z[mutation]={'extra':dict(kind='F',mode=0o644,data='78')}
     else:z['before']=z['after']={'extra':dict(kind='F',mode=0o644,data='78')}
     write('native-bios',p,u,rows);rejects('scope-reject-'+mutation+'-'+p+'-'+str(u)+'-'+row['filesystem']+'-'+row['name'],qualify);write('native-bios',p,u,original)
 for actual in (0,2,75,124):rejects('reject-underlying-exit-'+str(actual),lambda:qualify(actual))
 original_log=log.read_text()
 legacy_lines=[line for line in original_log.splitlines() if line.startswith('mpx5-den: PASS ') and 'PASS R0 (build):' not in line]
 assert len(legacy_lines)==17
 for index,line in enumerate(legacy_lines):
  log.write_text('\n'.join(l for l in original_log.splitlines() if l!=line)+'\n');rejects('reject-missing-legacy-'+str(index),qualify);log.write_text(original_log)
  log.write_text(original_log+line+'\n');rejects('reject-duplicate-legacy-'+str(index),qualify);log.write_text(original_log)
 log.write_text(original_log+'FAIL D2 native bios den-root: regression\n');rejects('reject-hidden-legacy-failure',qualify);log.write_text(original_log)
 result=write('native-bios','standard',0,templates['native-bios','standard',0]);original=result.read_text()
 for mutation in ('identity','source','hash','duplicate','label','uid-type','profile'):
  v=json.loads(original)
  if mutation=='identity':v['identity_pass']=False
  elif mutation=='source':v['source']=profile['previous']
  elif mutation=='hash':v['serial_sha256']='0'*64
  elif mutation=='duplicate':v['results'][-1]=dict(v['results'][0])
  elif mutation=='uid-type':v['uid']=False
  elif mutation=='profile':v['profile']='minimal'
  else:next(z for z in v['results'] if z['row']=='missing-upload').update(kind='KNOWN-FAIL',raw_exit=1,suite_exit=0)
  result.write_text(json.dumps(v));rejects('reject-'+mutation,qualify);result.write_text(original)
 receipt=folder('native-bios','minimal')/'disk-fsck.actual.exit';receipt.write_text('4\n');rejects('reject-disk4',qualify);receipt.write_text('0\n')
 all_pax=M['selectors']('both','both');build(all_pax-{'native-bios'});log=logs(all_pax)
 value=M['qualify'](root,profile,sha,head,'both','both','kvm',1,log)
 check('combined-four-legs-and-Linux-exact-contexts',len(value['contexts'])==5 and value['rows']['PASS']==320 and value['rows']['FAIL']==80 and value['legacy_predicates']==68 and len(value['unchanged'])==80)
 # Run the ACTUAL adapter/qualifier in an explicitly synthetic controller repo.
 repo=base/'adapter-repo';dd=repo/'tests/mpx5-den.d';dd.mkdir(parents=True);(repo/'tools').mkdir();(repo/'bin').mkdir()
 for name in ('ci-qualified','pin-scope.py','contract.py','contract-pin.json','baseline.py','git_objects.py'):shutil.copy2(D/name,dd/name)
 (dd/'pin-scope-selftest.py').write_text("print('PASS synthetic adapter startup stand-in; outer scope controls already executed')\n")
 (repo/'tools/lib.sh').write_text('PAX_ROOT=$(cd "$D/../.." && pwd)\nPAX_BUILD=${PAX_BUILD:?}\ndie() { printf "%s\\n" "$*" >&2; exit 2; }\n')
 (repo/'bin/python3').symlink_to(sys.executable);(repo/'bin/bash').symlink_to(shutil.which('bash'))
 (repo/'bin/git').write_text('#!/bin/sh\nprintf "%s\\n" '+head+'\n');(repo/'bin/git').chmod(0o755)
 fake=repo/'tests/mpx5-den'
 fake.write_text('''#!/usr/bin/env bash
set -eu
python3 -I -B - "$PAX_BUILD" "$DEN_SCOPE_SYNTHETIC_INPUT" <<'PY'
from pathlib import Path
import shutil,sys
out,source=map(Path,sys.argv[1:])
shutil.copytree(source,out,dirs_exist_ok=True)
print((source/'suite.log').read_text(),end='')
PY
exit "$DEN_SCOPE_SYNTHETIC_EXIT"
''');fake.chmod(0o755)
 for actual,want in ((1,0),(0,1),(2,1)):
  output=base/('adapter-'+str(actual));env={'PATH':str(repo/'bin')+':/usr/bin:/bin','HOME':str(base),'SHELL':'/bin/sh','TMPDIR':str(base),'PAX_BUILD':str(output),'PAX_DEN_EXPECT_ACCEL':'kvm','DEN_SCOPE_SYNTHETIC_INPUT':str(root),'DEN_SCOPE_SYNTHETIC_EXIT':str(actual)}
  x=subprocess.run([str(repo/'bin/bash'),str(dd/'ci-qualified'),'--tier','both','--firmware','both'],cwd=repo,env=env,capture_output=True,text=True)
  check('actual-adapter-preserves-raw-'+str(actual)+'-qualification-'+str(want),x.returncode==want and (output/'mpx5-den-ci/suite.actual.exit').read_text()==str(actual)+'\n' and (output/'mpx5-den-ci/qualification.actual.exit').read_text()==str(want)+'\n')
  if want==0:
   result=json.loads((output/'mpx5-den-ci/qualification.result.json').read_text());check('adapter-structured-result-keeps-FAIL-and-actual1',result['underlying_suite_exit']==1 and result['qualification_exit']==0 and result['rows']['FAIL']==80 and len(result['unchanged'])==80)
 # The producer/controller semantics are intentionally not patched to exit0.
 check('CI-adapter-exists',(D/'ci-qualified').is_file())
 workflow=(R/'.github/workflows/ci.yml').read_text()
 check('CI-runs-public-qualification-adapter','run: tests/mpx5-den.d/ci-qualified $PAX_LEGS' in workflow)
 check('CI-retains-raw-and-qualification-receipts','build/mpx5-den-ci/' in workflow)
print('PASS public exact-scope controls='+str(checks)+'; synthetic data only; no compiler/engine/VM/application execution')
