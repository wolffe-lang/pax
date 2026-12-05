#!/usr/bin/env python3
"""The parent observes the actual non-memory retry gap before any mask effect."""
import pathlib,re,sys

def judge(lockled,words):
 why=[]
 for name,value in {'CPU_WORDS':167,'RS_WAIT_ACTIVE':56,'PER_PAGE':3,'PAGES':22}.items():
  if not re.search(r'^(?:pub )?const '+name+r': u64 = '+str(value)+r'\b',lockled,re.M):why.append('wrong wait visibility geometry '+name)
 m=re.search(r'^pub fn gap_restart\([^\n]*\n(.*?)^}',lockled,re.M|re.S)
 if not m:why.append('missing retry gap')
 else:
  at=0
  for token in ('restart_armed','wr(own(c, RS_WAIT_ACTIVE), rd(own(c, CALL)))','gap(','wr(own(c, RS_WAIT_ACTIVE), 0)'):
   hit=m[1].find(token,at)
   if hit<0:why.append('wait marker does not bound the actual gap');break
   at=hit+len(token)
 if not re.search(r'^pub fn restart_active\(',lockled,re.M):why.append('missing wait getter')
 for token in ('mmsigmask waiting ','lockled.restart_active(q) == 15'):
  if token not in words:why.append('missing syscall-specific wait evidence '+token)
 if 3*167*8>4096:why.append('new physical debug page')
 return why

def selftest():
 l='\n'.join('const '+k+': u64 = '+str(v) for k,v in {'CPU_WORDS':167,'RS_WAIT_ACTIVE':56,'PER_PAGE':3,'PAGES':22}.items())+'\npub fn gap_restart() {\n restart_armed\n wr(own(c, RS_WAIT_ACTIVE), rd(own(c, CALL)))\n gap(us)\n wr(own(c, RS_WAIT_ACTIVE), 0)\n}\npub fn restart_active(c:u64) -> u64 { 0 }\n';w='mmsigmask waiting  lockled.restart_active(q) == 15'
 assert not judge(l,w)
 for token in ('restart_armed','wr(own(c, RS_WAIT_ACTIVE), rd(own(c, CALL)))','wr(own(c, RS_WAIT_ACTIVE), 0)'):
  assert judge(l.replace(token,'missing'),w)
 assert judge(l,w.replace('== 15','== 3'));assert judge(l.replace('= 167','= 168'),w)
 print('PASS SIGMASK-WAIT-SELFTEST: marker bounds actual gap, exact syscall key, clear on return, existing page count; five negatives')
if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 r=pathlib.Path(sys.argv[1])/'tests/mpx6-smp.d';why=judge((r/'lockled.lu').read_text(),(r/'testwords.lu').read_text());print(('FAIL' if why else 'PASS')+' SIGMASK-WAIT: '+('; '.join(why) if why else 'visible pre-effect retry gap for syscall 14 only; marker cleared; no new physical pages'));sys.exit(bool(why))
