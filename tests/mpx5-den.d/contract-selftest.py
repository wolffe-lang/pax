#!/usr/bin/env python3
"""Red-first sensitivity cases for den's exact semantic and safety judgments."""
from pathlib import Path
import copy,hashlib,json,runpy,struct,subprocess,sys,tempfile,zlib
M=runpy.run_path(str(Path(__file__).with_name('contract.py')))
J=M['judge']
FREEZE=json.loads(Path(__file__).with_name('contract-pin.json').read_text())
def file(data,mode=0o644):return {'kind':'F','mode':mode,'data':data.hex()}
def object_file(kind,body):
 raw=kind.encode()+b' '+str(len(body)).encode()+b'\0'+body;oid=hashlib.sha1(raw).hexdigest()
 return oid,file(zlib.compress(raw))
def sample(zone='+0000',message='sample'):
 blob,b=object_file('blob',b'sample\n');tree,t=object_file('tree',b'100644 file.txt\0'+bytes.fromhex(blob))
 body=f'tree {tree}\nauthor Den Contract <contract@example.invalid> 1700000000 {zone}\ncommitter Den Contract <contract@example.invalid> 1700000000 {zone}\n\n{message}\n'.encode();oid,c=object_file('commit',body)
 after={'file.txt':file(b'sample\n'),'.git/HEAD':file(b'ref: refs/heads/main\n'),'.git/refs/heads/main':file((oid+'\n').encode())}
 for name,value in [(blob,b),(tree,t),(oid,c)]:after['.git/objects/'+name[:2]+'/'+name[2:]]=value
 return {'name':'sample','status':0,'out':'','err':'','before':{},'after':after}
def unsafe_merge():
 before={'d0/s0/f0.txt':file(b'f 0\n'),'d1/s0/f0.txt':file(b'f 1\n'),'zz':file(b'untracked\n'),'.git/HEAD':file(b'ref: refs/heads/main\n')}
 def obj(kind,body):
  oid,value=object_file(kind,body);before['.git/objects/'+oid[:2]+'/'+oid[2:]]=value;return oid
 def tree(files):
  entries=[];groups={}
  for n,b in files.items():
   first,sep,rest=n.partition('/')
   if sep:groups.setdefault(first,{})[rest]=b
   else:entries.append((first,'100644',obj('blob',b)))
  entries += [(n,'40000',tree(v)) for n,v in groups.items()]
  return obj('tree',b''.join(m.encode()+b' '+n.encode()+b'\0'+bytes.fromhex(o) for n,m,o in sorted(entries)))
 def commit(files,message,parent=None):
  t=tree(files);return obj('commit',('tree '+t+'\n'+('parent '+parent+'\n' if parent else '')+'author Den Contract <contract@example.invalid> 1700000000 +0000\ncommitter Den Contract <contract@example.invalid> 1700000000 +0000\n\n'+message+'\n').encode())
 originals={'d0/s0/f0.txt':b'f 0\n','d1/s0/f0.txt':b'f 1\n'};base=commit(originals,'one');target=commit(dict(originals,**{'d0/s0/f0.txt':b'changed by target\n','zz/new.txt':b'new\n'}),'two',base)
 before['.git/refs/heads/main']=file((base+'\n').encode());before['.git/refs/heads/target']=file((target+'\n').encode());before['.git/ORIG_HEAD']=file((base+'\n').encode())
 index=b'DIRC\0\0\0\2'+struct.pack('>I',2)
 for name,body in sorted(originals.items()):
  oid=hashlib.sha1(b'blob '+str(len(body)).encode()+b'\0'+body).digest();entry=struct.pack('>10I',0,0,0,0,0,0,0o100644,0,0,len(body))+oid+struct.pack('>H',len(name))+name.encode()+b'\0';entry+=b'\0'*(-len(entry)%8);index+=entry
 index+=hashlib.sha1(index).digest();before['.git/index']=file(index)
 after=copy.deepcopy(before);after['d0/s0/f0.txt']=file(b'changed by target\n')
 return dict(name='merge185',status=128,out='Updating '+base[:7]+'..'+target[:7]+'\n',err='fatal: not_found\n',before=before,after=after,merge_policy='ideal',source=FREEZE['target'])
checks=[]
def check(name,row,kind,raw,suite):
 value=J(row);ok=(value['kind'],value['raw_exit'],value['suite_exit'])==(kind,raw,suite);print(('PASS ' if ok else 'FAIL ')+name);checks.append(ok)
s=sample();check('sample-independent-object-positive',s,'PASS',0,0)
for name,change in [('missing-commit',lambda x:x['after'].pop('.git/refs/heads/main')),('hook-ran',lambda x:x['after'].update({'hook-ran':file(b'executed\n')})),('wrong-object',lambda x:x['after'].__setitem__('file.txt',file(b'wrong\n'))),('nonzero',lambda x:x.update(status=128)),('missing-snapshot',lambda x:x.pop('after'))]:
 x=copy.deepcopy(s);change(x);check('sample-reject-'+name,x,'FAIL',1,1)
z=sample('+0545','zone');z['name']='zone';check('zone-positive',z,'PASS',0,0)
x=sample('+0000','zone');x['name']='zone';check('zone-reject-UTC-substitution',x,'FAIL',1,1)
k=unsafe_merge();check('185-reject-old-partial-write',k,'FAIL',1,1)
safe=copy.deepcopy(k);safe.update(status=1,err=M['IDEAL_185'],after=copy.deepcopy(safe['before']))
check('185-native-Git-bound-banner-safe-refusal',safe,'PASS',0,0)
for width in (8,12,40):
 x=copy.deepcopy(safe);base=M['head'](x['before']);target=M['data'](x['before'],'.git/refs/heads/target').decode().strip();x['out']='Updating '+base[:width]+'..'+target[:width]+'\n'
 check('185-bound-banner-width'+str(width),x,'PASS',0,0)
 wrong=base[:width-1]+('0' if base[width-1]!='0' else '1');x['out']='Updating '+wrong+'..'+target[:width]+'\n';check('185-reject-wrong-beyond-seven-width'+str(width),x,'FAIL',1,1)
for name,change in [('extra-write',lambda x:x['after'].update({'other':file(b'new')})),('wrong-diagnostic',lambda x:x.update(err='fatal: denied\n')),('wrong-status',lambda x:x.update(status=0)),('missing-snapshot',lambda x:x.pop('before')),('empty-banner',lambda x:x.update(out='')),('unbound-banner',lambda x:x.update(out='Updating 1111111..2222222\n')),('extra-banner-line',lambda x:x.update(out=x['out']+'unexpected\n')),('retired-known-policy',lambda x:x.update(merge_policy='known'))]:
 x=copy.deepcopy(safe);change(x);check('185-reject-'+name,x,'FAIL',1,1)
x=copy.deepcopy(safe);x['before']['.git/index']=x['after']['.git/index']=file(b'invalid index');check('185-reject-invalid-setup-index',x,'FAIL',1,1)
for source in [FREEZE['previous'],'42bf4072eb93d1f4d091baa43dca69a2b906ab00',FREEZE['target']]:
 x=copy.deepcopy(k);x['source']=source;check('185-unsafe-never-known-'+source[:7],x,'FAIL',1,1)
x=copy.deepcopy(k);x.update(source='42bf4072eb93d1f4d091baa43dca69a2b906ab00',merge_policy='known');check('185-retired-known-unsafe-source',x,'FAIL',1,1)
dates=sample('+0000','dates');dates.update(name='date-display',out='Tue Nov 14 22:13:20 2023\n'*3)
check('date-no-data-render',dates,'PASS',0,0)
x=copy.deepcopy(dates);x['out']='wrong\n'*3;check('date-reject-wrong-fallback',x,'FAIL',1,1)
live=dict(name='live-hook',status=128,out='',err='not yet implemented: hooks\n',before={},after={})
check('live-hook-refusal',live,'PASS',0,0)
x=copy.deepcopy(live);x['after']['hook-ran']=file(b'executed');check('live-hook-reject-execution',x,'FAIL',1,1)
missing=dict(name='missing-ssh',filesystem='ram',uid=0,profile='minimal',status=128,out='',err='error: cannot run ssh: No such file or directory\nfatal: unable to fork\n',before={},after={})
check('missing-helper-bounded-error',missing,'PASS',0,0)
x=copy.deepcopy(missing);x['status']=0;check('missing-helper-reject-success',x,'FAIL',1,1)
x=copy.deepcopy(missing);x.update(status=2,err='not yet implemented: ls-remote\n');check('missing-helper-reject-unimplemented-command',x,'FAIL',1,1)
policy=dict(name='submodule-policy',status=1,out='',err="fatal: transport 'file' not allowed\n",before={},after={})
check('recursive-file-policy',policy,'PASS',0,0)
with tempfile.TemporaryDirectory() as d:
 p=Path(d);seed=p/'seeds';runpy.run_path(str(Path(__file__).with_name('contract-seed.py')))['prepare'](seed)
 def snapshot(path):return {str(f.relative_to(path)):file(f.read_bytes(),f.stat().st_mode&0o7777) for f in path.rglob('*') if f.is_file()}
 parent=snapshot(seed/'parent-src');child=snapshot(seed/'child-src');ids=json.loads((seed/'ids.json').read_text())
 after={'.git/'+n:v for n,v in parent.items()};after.update({'.git/modules/child/'+n:v for n,v in child.items()})
 after.update({'.gitmodules':file(b'[submodule "child"]\n\tpath = child\n\turl = ../child-src\n'),'child/.git':file(b'gitdir: ../.git/modules/child\n'),'child/child.txt':file(b'child payload\n')})
 sub=dict(name='submodule',status=0,out=' '+ids['child']+' child\n',err='',before={},after=after)
 check('submodule-independent-gitlink',sub,'PASS',0,0)
 x=copy.deepcopy(sub);x['after']['child/.git']=file(b'wrong');check('submodule-reject-gitfile',x,'FAIL',1,1)
 before={'.git/'+n:v for n,v in snapshot(seed/'symlink-src').items()};after=copy.deepcopy(before);after['.git/refs/heads/main']=file((ids['target']+'\n').encode());after['file.txt']=file(b'sample\n');after['link']={'kind':'L','mode':0o777,'data':b'file.txt'.hex()}
 sym=dict(name='symlink-pull',status=0,out='',err='',before=before,after=after)
 check('pull-independent-link-object',sym,'PASS',0,0)
 x=copy.deepcopy(sym);x['after']['link']['kind']='F';check('pull-reject-followed-link',x,'FAIL',1,1)
 allrows=[sample(),live,sample('+0545','zone'),dates,sub,policy,sym,dict(missing,name='missing-upload'),missing,unsafe_merge()];allrows[2]['name']='zone'
 for r in allrows:
  if r['name'] in ('missing-upload','missing-ssh'):r['err']=M['helper_diagnostic'](r)
 freeze=json.loads(Path(__file__).with_name('contract-pin.json').read_text())
 assert freeze['merge185']=='ideal'
 allrows[-1].update(status=1,err=M['IDEAL_185'],after=copy.deepcopy(allrows[-1]['before']))
 def snap(s):return '\n'.join(e['kind']+' '+format(e['mode'],'o')+' '+n.encode().hex()+' '+(e['data'] or '-') for n,e in sorted(s.items()))+'\n'
 text='DENC_VERSION '+freeze['version_lines'][freeze['target']]+'\nDENC_ALIAS den\nDENC_META 0 minimal '+'a'*64+' localtime=0 zoneinfo=0\n'
 for fs in ['ram','home']:
  for row in allrows:
   r=dict(row,filesystem=fs,uid=0,profile='minimal')
   if r['name'] in ('missing-upload','missing-ssh'):r['err']=M['helper_diagnostic'](r)
   text+='DENC_BEGIN '+r['name']+' '+fs+' 0 minimal\nDENC_STATUS\n'+str(r['status'])+'\nDENC_OUT\n'+r['out'].encode().hex()+'\nDENC_ERR\n'+r['err'].encode().hex()+'\nDENC_BEFORE\n'+snap(r['before'])+'DENC_AFTER\n'+snap(r['after'])+'DENC_END\n'
 text+='DENC_DONE 0 minimal\n'
 raw=p/'session';raw.write_text(text);x=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).with_name('contract.py')),str(raw),freeze['target'],'a'*64,str(p/'result'),'minimal','0'],capture_output=True,text=True)
 ok=x.returncode==0;print(('PASS ' if ok else 'FAIL ')+'complete-framed-pipeline');checks.append(ok)
 if not ok:print(x.stdout,x.stderr)
if sys.argv[1:2]==['--fixture']:
 assert len(sys.argv)==3 and all(checks)
 Path(sys.argv[2]).write_text(json.dumps(dict(kind='synthetic positive controls, not an application take',rows=allrows),indent=2)+'\n')
raise SystemExit(0 if all(checks) else 1)
