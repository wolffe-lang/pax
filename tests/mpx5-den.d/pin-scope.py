#!/usr/bin/env python3
"""Independent exact pin-scope qualification; never alter a raw verdict or exit."""
from pathlib import Path
import argparse,collections,hashlib,json,os,re,runpy,subprocess,sys
D=Path(__file__).resolve().parent
B=runpy.run_path(str(D/'baseline.py'))
HELPERS={'missing-upload','missing-ssh'}

def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
 return h.hexdigest()

def selectors(tier,firmware):
 assert tier in ('native','release','both') and firmware in ('bios','uefi','both')
 return {t+'-'+f for t in (('native','release') if tier=='both' else (tier,)) for f in (('bios','uefi') if firmware=='both' else (firmware,))}

def check_profile(profile):
 scope=profile['pin_scope']
 assert scope['issue']=='den#190' and scope['record_phrase']=='unchanged from the old pin; den#190' and scope['semantic_exit']==1
 assert profile['merge185']=='ideal'
 assert profile['candidate_rows']==dict(PASS=64,FAIL=16,**{'KNOWN-FAIL':0,'XPASS':0},pin_passes=4)
 assert profile['ideal_rows']==dict(PASS=80,FAIL=0,**{'KNOWN-FAIL':0,'XPASS':0},pin_passes=4)
 assert set(scope['helpers'])==HELPERS
 for name,spec in scope['helpers'].items():
  assert set(spec)=={'status','out','err','before','after'} and spec['before']==spec['after']=={}
  assert {k:spec[k] for k in ('status','out','err')}==profile['baseline']['helpers'][name]
 return scope

def receipt(images,profile):
 lines=(images/'den/source.txt').read_text().splitlines();assert lines[0]=='den '+profile['target']
 assert 'builds 4 identical; checkouts 2' in lines
 assert 'application '+profile['version_lines'][profile['target']] in lines
 assert any(s.startswith('wolf wolf '+profile['wolf']+' ') for s in lines)
 assert any(s.startswith('lupin lupin '+profile['lupin']+' ') for s in lines)
 assert 'std '+profile['std'] in lines
 name,sha,size=(images/'den/sums.txt').read_text().split();binary=images/'den/den'
 assert name=='den' and binary.stat().st_size==int(size) and digest(binary)==sha
 return sha

def sessions(root,profile,contexts,sha,pax_head,accel):
 scope=check_profile(profile);seen=set();counts=collections.defaultdict(collections.Counter);notices=[]
 paths=list(root.rglob('contract.result.json'));assert len(paths)==4*len(contexts),'missing/extra contract records'
 for path in paths:
  assert not path.is_symlink()
  top=path.relative_to(root).parts[0]
  match=re.fullmatch(r'mpx5-den-contract-(linux|(?:native|release)-(?:bios|uefi))-(standard|minimal)',top)
  assert match,'unexpected contract record context'
  context,p=match.groups();assert context in contexts
  v=json.loads(path.read_text());uid=v['uid'];assert type(uid) is int and uid in (0,1000) and v['profile']==p,'role/profile metadata mismatch '+top+' uid='+str(uid)
  key=context,p,uid;assert key not in seen,'duplicate role/profile/context '+repr(key);seen.add(key)
  assert v['identity_pass'] is True and v['source']==profile['target'] and v['binary_sha256']==sha,'identity/source/binary mismatch '+repr(key)
  raw=path.parent.parent/('uid'+str(uid)+'.raw');assert not raw.is_symlink(),'symlinked raw record '+str(raw);data=raw.read_bytes();assert hashlib.sha256(data).hexdigest()==v['serial_sha256'],'raw capture digest mismatch '+repr(key)
  try:rows=B['metadata'](data,v['source'],sha,uid,p,profile)
  except AssertionError as error:raise AssertionError('complete raw identity/metadata mismatch '+repr(key)+': '+str(error)) from error
  expected={(fs,n) for fs in ('ram','home') for n in B['PASS']|B['FAIL']}
  assert len(v['results'])==20 and {(r['filesystem'],r['row']) for r in v['results']}==expected
  saved={(r['filesystem'],r['row']):r for r in v['results']}
  for row in rows:
   verdict=B['M']['judge'](dict(row,source=v['source'],merge_policy='ideal'))
   label=context+'/'+p+'/'+str(uid)+'/'+row['filesystem']+'/'+row['name']
   triple=verdict['kind'],verdict['raw_exit'],verdict['suite_exit']
   detail=label+' kind='+verdict['kind']+' raw_exit='+str(verdict['raw_exit'])+' suite_exit='+str(verdict['suite_exit'])+' operation_status='+str(row['status'])
   if row['name'] in HELPERS:
    mismatch=[k for k,want in scope['helpers'][row['name']].items() if row[k]!=want]
    assert not mismatch,detail+' exact unchanged helper mismatch '+','.join(mismatch)
    assert triple==('FAIL',1,1),detail+' expected FAIL/1/1'
    notices.append(dict(context=context,profile=p,uid=uid,filesystem=row['filesystem'],row=row['name'],kind='FAIL',raw_exit=1,suite_exit=1,operation_status=2,out=row['out'],err=row['err'],before={},after={},annotation=scope['record_phrase']))
   else:assert triple==('PASS',0,0),detail+' expected PASS/0/0: '+verdict['reason']
   assert all(saved[(row['filesystem'],row['name'])][k]==value for k,value in verdict.items()),detail+' saved/raw mismatch'
   counts[context][verdict['kind']]+=1
  folder=root/top
  original=folder/('uid'+str(uid)+'.raw') if context=='linux' else folder/'serial.log'
  original_data=original.read_bytes();assert original_data.count(data)==1,'session not uniquely bound to original capture'
  if context=='linux':assert Path(str(original)+'.rc').read_text()=='0\n'
  else:
   tier,firmware=context.split('-');text=original_data.decode(errors='replace').replace('\r','')
   marker='firmware: bios\n' if firmware=='bios' else 'firmware: uefi64 '
   assert marker in text and 'kernel: '+pax_head+' sha256 ' in text
   assert re.search(r'^fstab: /dev/vda on /home: ext2, read-write, write-(back|through)$',text,re.M)
   assert re.search(r'^PAX: init /bin/(?:sh|env) ended with status 0; nothing left to run$',text,re.M)
   assert not re.search(r'^PANIC |: refused: ',text,re.M)
   assert set(re.findall(r'user: (?:den|git|den-witness) pid [0-9]+ syscall ([0-9]+): -ENOSYS',text))<={'273','334'}
   halt=(folder/'halt.log').read_text();assert 'HALTED in pax_halt' in halt and 'accel '+accel+';' in halt and 'quit -> 0' in halt
   assert (folder/'disk-fsck.actual.exit').read_text()=='0\n' and (folder/'disk-fsck.log').stat().st_size>0
 assert seen=={(c,p,u) for c in contexts for p in ('standard','minimal') for u in (0,1000)}
 assert all(counts[c]=={'PASS':64,'FAIL':16} for c in contexts) and len(notices)==16*len(contexts)
 return notices

def legacy(log,runs,pax_contexts,context_count,accel):
 lines=[]
 for line in log.read_text().splitlines():
  while line.startswith('mpx5-den: '):line=line[len('mpx5-den: '):]
  lines.append(line)
 assert not any(l.startswith('SKIP ') or l.startswith('NOTE L1-L5 ') or l.startswith('NOTE R1-R4 ') for l in lines),'scope cannot skip a requested legacy leg'
 expected=collections.Counter()
 for name,label in [('missing-upload','missing-upload-helper'),('missing-ssh','missing-ssh')]:
  for fs in ('ram','home'):
   for uid in (0,1000):
    for p in ('standard','minimal'):
     expected['FAIL DEN-'+label+' raw_exit=1 '+name+'-'+fs+'-uid'+str(uid)+'-'+p+' semantic/object/state mismatch']=context_count
 expected['FAIL D0: den contract Linux standard; den contract Linux minimal;']=1
 completed=runs.read_text().splitlines();used=set()
 for context in sorted(pax_contexts):
  tier,firmware=context.split('-')
  required=[f'{kind} {tier} {firmware} {who}:' for kind in ('D1','D2') for who in ('den-root','den-user')]+[f'D3 {tier} {firmware}:',f'D4 {tier} {firmware}:']+[f'L{i} {firmware}:' for i in range(1,6)]+[f'{kind} {tier} {firmware} {who}:' for kind in ('R1','R2') for who in ('remote-root','remote-user')]+[f'R3 {tier} {firmware}:',f'R4 remote {tier} {firmware}:']
  for prefix in required:
   matches=[l for l in lines if l.startswith('PASS '+prefix+' ') and (not prefix.startswith('L') or l.endswith('['+tier+']'))]
   assert len(matches)==1,'missing/duplicate legacy predicate '+context+' '+prefix
  for p in ('standard','minimal'):expected['FAIL DEN-contract '+tier+' '+firmware+' '+p]=1
  for kind,status in [('den','halt-status'),('den-login','rows-status'),('den-remote','halt-status')]:
   prefix=tier+' '+firmware+' '+kind+(' den ' if kind!='den-login' else ' ')+status+'=0 '
   found=[(i,l) for i,l in enumerate(completed) if l.startswith(prefix)];assert len(found)==1,'missing completed boot '+context+' '+kind
   i,line=found[0];used.add(i);assert re.search(r'\bserial=[0-9a-f]{64}$',line)
   if kind!='den-login':assert ' accel='+accel+' ' in line
 assert len(used)==len(completed)==3*len(pax_contexts),'extra boot records'
 assert collections.Counter(l for l in lines if l.startswith('FAIL '))==expected,'unexpected/missing/duplicate failure outside exact den#190 scope'
 assert lines.count('FAIL')==1 and 'PASS' not in lines,'underlying suite aggregate must stay FAIL/1'
 assert sum(l.startswith('PASS R0 (build): ') for l in lines)==1,'build wrapper guard missing'


def qualify(root,profile,sha,pax_head,tier,firmware,accel,actual,log):
 assert actual==1,'underlying suite must preserve actual1; 0/2/75/timeout is a mismatch'
 pax=selectors(tier,firmware);contexts=pax|{'linux'}
 notices=sessions(root,profile,contexts,sha,pax_head,accel)
 legacy(log,root/'mpx5-den-runs.txt',pax,len(contexts),accel)
 return dict(schema=1,issue='den#190',claim=profile['pin_scope']['claim'],pax_source=pax_head,den_source=profile['target'],binary_sha256=sha,underlying_suite_exit=actual,qualification_exit=0,contexts=sorted(contexts),rows=dict(PASS=64*len(contexts),FAIL=16*len(contexts),**{'KNOWN-FAIL':0,'XPASS':0}),identity_passes=4*len(contexts),legacy_predicates=17*len(pax),unchanged=notices)

def main():
 if sys.argv[1:2]==['--check-selectors']:
  check=argparse.ArgumentParser(description='Only declared full-suite selectors are accepted by the CI adapter')
  check.add_argument('--tier',choices=('native','release','both'),default='both');check.add_argument('--firmware',choices=('bios','uefi','both'),default='both')
  value=check.parse_args(sys.argv[2:]);selectors(value.tier,value.firmware);return 0
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--root',required=True,type=Path);parser.add_argument('--log',required=True,type=Path);parser.add_argument('--actual',required=True,type=int)
 parser.add_argument('--tier',choices=('native','release','both'),default='both');parser.add_argument('--firmware',choices=('bios','uefi','both'),default='both')
 args=parser.parse_args();root=args.root.resolve();out=root/'mpx5-den-ci';profile=json.loads((D/'contract-pin.json').read_text())
 accel=os.environ.get('PAX_DEN_EXPECT_ACCEL');assert accel in ('kvm','tcg'),'CI must declare expected actual acceleration'
 repo=D.parent.parent;pax_head=subprocess.check_output(['git','-c','safe.directory='+str(repo),'-C',str(repo),'rev-parse','HEAD'],text=True).strip()
 try:
  sha=receipt(root/'mpx5-den',profile)
  value=qualify(root,profile,sha,pax_head,args.tier,args.firmware,accel,args.actual,args.log)
 except Exception as error:
  (out/'qualification.result.json').write_text(json.dumps(dict(schema=1,underlying_suite_exit=args.actual,qualification_exit=1,error=type(error).__name__+': '+str(error)),indent=2)+'\n')
  raise
 (out/'qualification.result.json').write_text(json.dumps(value,indent=2)+'\n')
 for row in value['unchanged']:
  print('OBSERVE DEN-pin-scope context='+row['context']+' profile='+row['profile']+' uid='+str(row['uid'])+' filesystem='+row['filesystem']+' row='+row['row']+' kind=FAIL raw_exit=1 suite_exit=1 operation_status=2; '+row['annotation'],flush=True)
 print('OBSERVE DEN scoped CI qualification exit=0 underlying_suite_exit=1 contexts='+str(len(value['contexts']))+' PASS='+str(value['rows']['PASS'])+' FAIL='+str(value['rows']['FAIL'])+' identity_passes='+str(value['identity_passes'])+' legacy_PASS='+str(value['legacy_predicates'])+'; exact unchanged den#190 envelopes; the semantic suite is FAIL; this job is GREEN only by the temporary frozen exception tracked in pax#591; no unexpected failure',flush=True)
 return 0

if __name__=='__main__':raise SystemExit(main())
