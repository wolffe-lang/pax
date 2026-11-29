#!/usr/bin/env python3
"""The public CI path propagates plain raw contract success/failure; no exceptions."""
from pathlib import Path
import copy,hashlib,json,os,runpy,subprocess,sys,tempfile
D=Path(__file__).resolve().parent;R=D.parent.parent;freeze=json.loads((D/'contract-pin.json').read_text());B=runpy.run_path(str(D/'baseline.py'));checks=0
assert freeze['target']=='bc1e1ff59597b7fe7c862a112f1f9fa83103a463' and freeze['candidate_rows']==freeze['ideal_rows']==dict(PASS=80,FAIL=0,**{'KNOWN-FAIL':0,'XPASS':0},pin_passes=4)
assert 'pin_scope' not in freeze and all(not (D/f).exists() for f in ('ci-qualified','pin-scope.py','pin-scope-selftest.py'))
workflow=(R/'.github/workflows/ci.yml').read_text();assert 'run: tests/mpx5-den $PAX_LEGS' in workflow and 'ci-qualified' not in workflow and 'build/mpx5-den-ci/' not in workflow
print('PASS direct CI/raw all-pass policy; no adapter or accepted-name set')
with tempfile.TemporaryDirectory(prefix='den-plain-',dir=os.environ.get('TMPDIR')) as td:
 root=Path(td);fixture=root/'fixture.json';x=subprocess.run([sys.executable,'-I','-B',str(D/'contract-selftest.py'),'--fixture',str(fixture)],capture_output=True,text=True);assert x.returncode==0,x.stderr;basic=json.loads(fixture.read_text())['rows'];images=root/'images';(images/'den').mkdir(parents=True);binary=b'SYNTHETIC RECEIPT; NEVER EXECUTED';sha=hashlib.sha256(binary).hexdigest();(images/'den/den').write_bytes(binary);(images/'den/source.txt').write_text('den '+freeze['target']+'\n');(images/'den/sums.txt').write_text('den '+sha+' '+str(len(binary))+'\n')
 total=0
 def execute(rows,p,u,name):
  folder=root/name;folder.mkdir();raw=folder/'session.raw';data=B['frame'](rows,freeze['target'],sha,freeze,u,p);raw.write_bytes(data);Path(str(raw)+'.rc').write_text('0\n');out=folder/'result'
  x=subprocess.run([sys.executable,'-I','-B',str(D/'contract-route.py'),str(raw),str(images),p,str(out),'linux',str(u)],capture_output=True,text=True)
  value=json.loads((out/('uid'+str(u))/'contract.result.json').read_text());return x,value,data
 for p in ('standard','minimal'):
  for u in (0,1000):
   rows=[]
   for fs in ('ram','home'):
    for row in basic:
     r=dict(copy.deepcopy(row),filesystem=fs,uid=u,profile=p)
     if r['name'] in ('missing-upload','missing-ssh'):r['err']=B['M']['helper_diagnostic'](r)
     rows.append(r)
   x,v,data=execute(rows,p,u,p+str(u));assert x.returncode==0 and v['identity_pass'] is True and all((r['kind'],r['raw_exit'],r['suite_exit'])==('PASS',0,0) for r in v['results']);total+=len(v['results']);checks+=1
   print('PASS actual route/judge20PASS raw0 '+p+' uid'+str(u))
   for name in ('missing-upload','missing-ssh','sample'):
    changed=copy.deepcopy(rows);r=next(r for r in changed if r['name']==name and r['filesystem']=='home');r['status']=2 if name!='sample' else 1
    if name!='sample':r['err']='den: wire: io\n' if name=='missing-upload' else 'den: wire: Unsupported(ls-remote: io)\n'
    x,v,_=execute(changed,p,u,p+str(u)+'-'+name);fail=[r for r in v['results'] if r['kind']=='FAIL'];assert x.returncode==1 and len(fail)==1 and fail[0]['row']==name and fail[0]['raw_exit']==fail[0]['suite_exit']==1 and 'FAIL DEN-' in x.stdout,(name,x.stdout,x.stderr);checks+=1
    print('PASS actual route/judge rejects '+name+' raw1 '+p+' uid'+str(u))
 assert total==80
print('PASS plain contract controls='+str(checks)+' plus CI policy; synthetic framed bytes only, no executable receipt/engine/VM run')
