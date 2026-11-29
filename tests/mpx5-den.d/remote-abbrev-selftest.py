#!/usr/bin/env python3
"""Variable-width Den summaries remain bound to independently read full OIDs."""
from pathlib import Path
import runpy,types
M=runpy.run_path(str(Path(__file__).with_name('remote.py')));checks=0
class Place:
 def __init__(self,prefix,full,status=0,err=None):self.prefix=prefix;self.full=full;self.status=status;self.err=err or [];self.bad=[];self.probes=[]
 def s(self,cmd,nth,row):
  if cmd=='den rev-parse HEAD':self.probes.append(nth);return types.SimpleNamespace(status=self.status,out=[self.full],err=self.err)
  return types.SimpleNamespace(status=0,out=['[main (root-commit) '+self.prefix+'] subject'],err=[])
 def fail(self,row,why):self.bad.append((row,why))
def check(label,ok):
 global checks
 assert ok,label;checks+=1;print('PASS '+label)
full='12345678'+'abcdef01'*4
for width in (7,8,12,40):
 p=Place(full[:width],full);got=M['short_id'](p,'remote-push','den commit -m subject','subject',3);check('summary-width'+str(width)+'-bound-full-id',got==full[:width] and not p.bad and p.probes==[3])
for label,p in [('wrong-full',Place(full[:8],'a'*40)),('non-full',Place(full[:8],full[:39])),('probe-status',Place(full[:8],full,status=1)),('probe-stderr',Place(full[:8],full,err=['warning'])),('short6',Place(full[:6],full)),('short41',Place(full+'a',full)),('nonhex',Place('ZZZZZZZZ',full))]:
 check('reject-'+label,M['short_id'](p,'remote-push','commit','subject',1) is None and bool(p.bad))
for width in (7,8,12,40):
 b=types.SimpleNamespace(status=0,out=[full],err=[]);check('ref-width'+str(width)+'-full-binding',M['bound_ref'](b,full[:width]))
for label,b,prefix in [('wrong-id',types.SimpleNamespace(status=0,out=['b'*40],err=[]),full[:8]),('extra-output',types.SimpleNamespace(status=0,out=[full,full],err=[]),full[:8]),('short-ref',types.SimpleNamespace(status=0,out=[full[:39]],err=[]),full[:8]),('status',types.SimpleNamespace(status=1,out=[full],err=[]),full[:8]),('stderr',types.SimpleNamespace(status=0,out=[full],err=['x']),full[:8]),('empty-prefix',types.SimpleNamespace(status=0,out=[full],err=[]),'')]:check('ref-reject-'+label,not M['bound_ref'](b,prefix))
keys=(Path(__file__).resolve().parents[2]/'user/console/den-remote.keys').read_text();check('ten-independent-full-id-probes',keys.splitlines().count('s den rev-parse HEAD')==10)
print('PASS remote abbreviation controls='+str(checks)+'; mock session blocks only; no Den or VM execution')
