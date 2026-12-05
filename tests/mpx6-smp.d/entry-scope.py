#!/usr/bin/env python3
"""The old entry forcing delay remains specific to memory-call entry."""
import pathlib,re,runpy,sys

def judge(text):
 compact=re.sub(r'\s+','',text)
 return not all(s in compact for s in ('letc=percpu.index()','ifd()==0||c>=MAXCPU||rd(own(c,CLS))!=1{return}','entry_armed')) or compact.index('rd(own(c,CLS))')>compact.index('entry_armed')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:
  good='let c = percpu.index()\nif d() == 0 || c >= MAXCPU || rd(own(c, CLS)) != 1 { return }\nif entry_armed { gap(us) }'
  assert not judge(good)
  for old,new in (('!= 1','!= 2'),('d() == 0 ||',''),('c >= MAXCPU ||',''),('rd(own(c, CLS)) != 1','false')):assert judge(good.replace(old,new,1))
  assert judge('if entry_armed { gap(us) }')
  print('PASS MM-ENTRY-SCOPE-SELFTEST: original memory class only; five negative controls');sys.exit(0)
 r=pathlib.Path(sys.argv[1]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')));fns=lib['functions'](r)
 # Test instrumentation lives outside kernel/ and is intentionally absent from the shipped module graph.
 s=(r/'tests/mpx6-smp.d/lockled.lu').read_text();m=re.search(r'^pub fn gap_entry\([^\n]*\n(.*?)^}',s,re.M|re.S);bad=not m or judge(m[1])
 print(('FAIL' if bad else 'PASS')+' MM-ENTRY-SCOPE: shared restart waits do not extend the old memory-entry delay to faults or exec');sys.exit(1 if bad else 0)
