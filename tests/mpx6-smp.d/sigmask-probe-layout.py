#!/usr/bin/env python3
"""Bind deterministic sigmask evidence to real shared-mm work and suite boots.
The kernel ignores sched_setaffinity, so the probe pins nothing: its observer stays runnable and yields between looks,
because a sleeping observer waits for a timer tick that the waiting processor may be the one to give."""
import pathlib,re,sys
TOKENS=('SM_GAP_CANARY','sm_holder','brk_to(top)','NR_SIGPROCMASK','RS_ARM','RS_DISARM','mmsigmask waiting ','sm_wait_active','SMP-SIGMASK-PROC ','SMP-SIGMASK success seen ','SMP-SIGMASK ended seen ','sc(NR_KILL','SIGKILL','sm_validation')
OBSERVER='static int sm_wait_active(void) {\n'
def observer(probe):
 at=probe.find(OBSERVER)
 if at<0:return None
 end=probe.find('\n}\n',at)
 return probe[at+len(OBSERVER):end] if end>at else None
def judge(probe,driver,main):
 why=['missing guest binding '+s for s in TOKENS if s not in probe]
 body=observer(probe)
 if body is None or 'yield();' not in body or 'nap(' in body:why.append('observer must stay runnable and yield between looks, never sleep')
 if re.search(r'\bex_pin\(|SETAFFINITY',probe):why.append('pins a thread, which the kernel ignores')
 for s in ('sigmask: pax.smpdebug pax.brkgap=100000 pax.entrygap=400000','--kind sigmask --smp "$n" --lockled'):
  if s not in driver:why.append('missing real forced boot '+s)
 if '#include "sigmask-probe.h"' not in main or 'row_sigmask();' not in main:why.append('guest dispatch not bound')
 return why

def selftest():
 good=OBSERVER+'    do { look(); yield(); } while(more());\n    return 0;\n}\n'
 p='\n'.join(TOKENS)+'\n'+good;d='sigmask: pax.smpdebug pax.brkgap=100000 pax.entrygap=400000\n--kind sigmask --smp "$n" --lockled';m='#include "sigmask-probe.h"\nrow_sigmask();';assert not judge(p,d,m)
 for t in TOKENS:assert judge(p.replace(t,'missing'),d,m),t
 assert judge(p,'',m) and judge(p,d,'')
 for bad in (p.replace('yield();','nap(1000000);'),p.replace('yield();','nap(1000000); yield();'),p.replace(good,''),p+'if(!ex_pin(1)) exit_group(121);\n',p+'sc(NR_SCHED_SETAFFINITY,0,8,&m);\n'):assert judge(bad,d,m),bad
 print('PASS SIGMASK-PROBE-LAYOUT-SELFTEST: real syscall, shared brk holder, visible wait/kill/canary and forced boot bindings; a sleeping or missing observer and any pinning refused')
if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 r=pathlib.Path(sys.argv[1]);p=r/'tests/mpx6-smp.d/sigmask-probe.h';why=judge(p.read_text() if p.is_file() else '',(r/'tests/mpx6-smp').read_text(),(r/'tests/mpx6-smp.d/probe.c').read_text());print(('FAIL' if why else 'PASS')+' SIGMASK-PROBE-LAYOUT: '+('; '.join(why) if why else 'shared-mm holder, exact in-wait evidence, oldmask/death canary and forced native boots; observer yields, nothing pinned'));sys.exit(bool(why))
