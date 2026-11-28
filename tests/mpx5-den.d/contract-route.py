#!/usr/bin/env python3
"""Extract role-bound sessions and run the same strict den contract judge."""
from pathlib import Path
import hashlib,json,re,subprocess,sys
def source_receipt(images):
 source=(images/'den/source.txt').read_text().splitlines()[0].split()[1]
 sha,expected_size=(images/'den/sums.txt').read_text().split()[1:]
 binary=images/'den/den';assert hashlib.sha256(binary.read_bytes()).hexdigest()==sha and binary.stat().st_size==int(expected_size)
 return source,sha

if sys.argv[1:2]==['--preflight']:
 assert len(sys.argv)==3
 source,sha=source_receipt(Path(sys.argv[2]))
 print('PASS route first real step: source='+source+' binary='+sha,flush=True)
 raise SystemExit(0)
raw,images,profile,out,route,*roles=sys.argv[1:];root=Path(out);root.mkdir(parents=True,exist_ok=True);images=Path(images)
source,sha=source_receipt(images)
b=Path(raw).read_bytes();failed=0
if route=='pax':
 assert b'fstab: /dev/vda on /home: ext2, read-write' in b
 assert re.search(rb'PAX: init /bin/(?:sh|env) ended with status 0; nothing left to run',b)
 assert b'PANIC ' not in b and b': refused: ' not in b
 for m in re.finditer(rb'user: (?:den|den-witness) pid [0-9]+ syscall ([0-9]+): -ENOSYS',b):assert int(m[1]) in (273,334),'new ABI ENOSYS'
else:
 assert route=='linux' and Path(raw+'.rc').read_text().strip()=='0'
for uid in roles:
 pattern=rb'(?ms)^DENC_SESSION_BEGIN '+uid.encode()+b' '+profile.encode()+rb'\r?\n.*?^DENC_DONE '+uid.encode()+b' '+profile.encode()+rb'\r?\n'
 found=list(re.finditer(pattern,b));assert len(found)==1,'missing/duplicate complete contract session'
 session=root/('uid'+uid+'.raw');session.write_bytes(found[0][0]);dest=root/('uid'+uid)
 x=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).with_name('contract.py')),str(session),source,sha,str(dest),profile,uid]);failed|=x.returncode!=0
raise SystemExit(int(bool(failed)))
