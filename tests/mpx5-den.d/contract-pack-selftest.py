#!/usr/bin/env python3
"""Storage-independent object controls; --captures replays sealed real sessions."""
from pathlib import Path
import copy,hashlib,json,runpy,struct,sys,zlib
M=runpy.run_path(str(Path(__file__).with_name('contract.py')))

def file(b):return dict(kind='F',mode=0o444,data=b.hex())
def oid(kind,body):return hashlib.sha1(kind.encode()+b' '+str(len(body)).encode()+b'\0'+body).digest()
def header(kind,size):
 out=bytearray([(kind<<4)|(size&15)]);size>>=4
 while size:out[-1]|=128;out.append(size&127);size>>=7
 return bytes(out)
def ofs(n):
 out=[n&127]
 while n>>7:n=(n>>7)-1;out.append(128|(n&127))
 return bytes(reversed(out))
def pack(spec):
 raw=b'PACK'+struct.pack('>II',2,len(spec));records=[]
 for kind,body,encoding,base in spec:
  start=len(raw);prefix=b'';payload=body;typ={'commit':1,'tree':2,'blob':3,'tag':4}[kind]
  if encoding:
   typ=6 if encoding=='ofs' else 7;payload=b'\x05\x06\x90\x05\x01!'
   prefix=ofs(start-records[base][1]) if encoding=='ofs' else (records[base][0] if isinstance(base,int) else base)
  entry=header(typ,len(payload))+prefix+zlib.compress(payload);raw+=entry;records.append((oid(kind,body),start,zlib.crc32(entry)&0xffffffff))
 checksum=hashlib.sha1(raw).digest();raw+=checksum;records.sort()
 fanout=struct.pack('>256I',*(sum(o[0]<=i for o,_,_ in records) for i in range(256)))
 idx=b'\xfftOc\0\0\0\2'+fanout+b''.join(o for o,_,_ in records)+b''.join(struct.pack('>I',c) for _,_,c in records)+b''.join(struct.pack('>I',n) for _,n,_ in records)+checksum
 idx+=hashlib.sha1(idx).digest();name='.git/objects/pack/pack-'+checksum.hex()
 return {name+'.pack':file(raw),name+'.idx':file(idx)}

def expect(name,fn,success=True):
 try:fn()
 except (AssertionError,KeyError,ValueError,IndexError,struct.error,zlib.error):
  assert not success,name
 else:assert success,name
 print('PASS '+name,flush=True)

if sys.argv[1:2]==['--captures']:
 assert len(sys.argv)==3;count=0
 for p in sorted(Path(sys.argv[2]).rglob('contract.result.json')):
  v=json.loads(p.read_bytes());raw=p.parent.parent/('uid'+str(v['uid'])+'.raw');assert hashlib.sha256(raw.read_bytes()).hexdigest()==v['serial_sha256']
  for row in M['parse'](raw.read_bytes()):
   if row['name']=='submodule':
    result=M['judge'](row);assert result['kind']=='PASS',(v['profile'],v['uid'],row['filesystem'],result)
    count+=1
 assert count==8
 print('PASS eight sealed packed submodule captures',flush=True)
 raise SystemExit(0)

base=b'hello';target=b'hello!';wanted=oid('blob',target).hex()
for encoding in [None,'ofs','ref']:
 spec=[('blob',base,None,None),('blob',target,encoding,0)]
 s=pack(spec)
 expect('packed-blob-'+str(encoding),lambda: M['object_body'](s,wanted,'blob')==target or (_ for _ in ()).throw(AssertionError()))
 expect('packed-wrong-type-'+str(encoding),lambda:M['object_body'](s,wanted,'tree'),False)
s=pack([('blob',target,'ref',oid('blob',base))]);baseoid=oid('blob',base).hex();s['.git/objects/'+baseoid[:2]+'/'+baseoid[2:]]=file(zlib.compress(b'blob 5\0hello'))
expect('packed-ref-base-loose',lambda:M['object_body'](s,wanted,'blob')==target or (_ for _ in ()).throw(AssertionError()))
s=pack([('blob',base,None,None),('blob',target,None,None)])
for label,change in [('pack-checksum',lambda b:b[:-1]+bytes([b[-1]^1])),('pack-truncated',lambda b:b[:20]),('idx-checksum',lambda b:b[:-1]+bytes([b[-1]^1]))]:
 x=copy.deepcopy(s);path=next(k for k in x if k.endswith('.idx' if label.startswith('idx') else '.pack'));x[path]=file(change(bytes.fromhex(x[path]['data'])))
 expect('reject-'+label,lambda:M['object_body'](x,wanted,'blob'),False)
for label,offset in [('idx-fanout',8),('idx-crc',1032+40),('idx-offset',1032+40+8)]:
 x=copy.deepcopy(s);path=next(k for k in x if k.endswith('.idx'));b=bytearray(bytes.fromhex(x[path]['data']));b[offset]^=1;b[-20:]=hashlib.sha1(b[:-20]).digest();x[path]=file(bytes(b))
 expect('reject-rechecksummed-'+label,lambda:M['object_body'](x,wanted,'blob'),False)
expect('reject-missing-object',lambda:M['object_body'](s,'0'*40,'blob'),False)
s=pack([('blob',base,None,None),('blob',bytes(range(256))*4,None,None),('blob',target,'ofs',0)])
expect('multi-byte-backward-offset',lambda:M['object_body'](s,wanted,'blob')==target or (_ for _ in ()).throw(AssertionError()))
s=pack([('blob',target,'ref',bytes.fromhex(wanted))]);expect('reject-delta-cycle',lambda:M['object_body'](s,wanted,'blob'),False)
for label,instructions in [('base-size',b'\x04\x06\x90\x05\x01!'),('zero-opcode',b'\x05\x06\0'),('copy-range',b'\x05\x06\x91\x04\x05'),('short-result',b'\x05\x06\x01x'),('result-limit',b'\x05\x81\x80\x80\x01')]:
 expect('reject-delta-'+label,lambda:M['OBJECTS']['delta'](base,instructions),False)
print('PASS bounded pack storage controls; no Git implementation source or executable used',flush=True)
