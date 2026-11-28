#!/usr/bin/env python3
"""Red-first sensitivity cases for den's exact semantic and safety judgments."""
from pathlib import Path
import copy,hashlib,runpy,zlib
M=runpy.run_path(str(Path(__file__).with_name('contract.py')))
J=M['judge']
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
def known():
 before={'d0/s0/f0.txt':file(b'f 0\n'),'zz':file(b'untracked\n'),'.git/HEAD':file(b'ref: refs/heads/main\n'),'.git/index':file(b'index'),'.git/refs/heads/main':file(b'1'*40+b'\n')}
 after=copy.deepcopy(before);after['d0/s0/f0.txt']=file(b'changed by target\n')
 return dict(name='merge185',status=128,out='Updating 1111111..2222222\n',err='fatal: not_found\n',before=before,after=after,merge_policy='known',source='42bf4072eb93d1f4d091baa43dca69a2b906ab00')
checks=[]
def check(name,row,kind,raw,suite):
 value=J(row);ok=(value['kind'],value['raw_exit'],value['suite_exit'])==(kind,raw,suite);print(('PASS ' if ok else 'FAIL ')+name);checks.append(ok)
s=sample();check('sample-independent-object-positive',s,'PASS',0,0)
for name,change in [('missing-commit',lambda x:x['after'].pop('.git/refs/heads/main')),('hook-ran',lambda x:x['after'].update({'hook-ran':file(b'executed\n')})),('wrong-object',lambda x:x['after'].__setitem__('file.txt',file(b'wrong\n'))),('nonzero',lambda x:x.update(status=128)),('missing-snapshot',lambda x:x.pop('after'))]:
 x=copy.deepcopy(s);change(x);check('sample-reject-'+name,x,'FAIL',1,1)
z=sample('+0545','zone');z['name']='zone';check('zone-positive',z,'PASS',0,0)
x=sample('+0000','zone');x['name']='zone';check('zone-reject-UTC-substitution',x,'FAIL',1,1)
k=known();check('185-exact-known',k,'KNOWN-FAIL',1,0)
for name,change in [('extra-write',lambda x:x['after'].update({'other':file(b'new')})),('wrong-diagnostic',lambda x:x.update(err='fatal: denied\n')),('wrong-status',lambda x:x.update(status=1)),('wrong-source',lambda x:x.update(source='0'*40)),('missing-snapshot',lambda x:x.pop('before'))]:
 x=copy.deepcopy(k);change(x);check('185-reject-'+name,x,'FAIL',1,1)
x=copy.deepcopy(k);x.update(status=1,out='',err='error: The following untracked working tree files would be overwritten by merge:\n\tzz\nPlease move or remove them before you merge.\nAborting\n',after=copy.deepcopy(x['before']));check('185-XPASS-fails-old-policy',x,'XPASS',0,1)
x['merge_policy']='ideal';check('185-promotion-positive',x,'PASS',0,0)
x=copy.deepcopy(k);x['merge_policy']='ideal';check('185-promotion-rejects-old-corruption',x,'FAIL',1,1)
raise SystemExit(0 if all(checks) else 1)
