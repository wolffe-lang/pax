#!/usr/bin/env python3
"""Bind deterministic sigmask evidence to real shared-mm work and suite boots."""
import pathlib,sys
TOKENS=('SM_GAP_CANARY','sm_holder','brk_to(top)','NR_SIGPROCMASK','RS_ARM','RS_DISARM','mmsigmask waiting ','sm_wait_active','SMP-SIGMASK-PROC ','SMP-SIGMASK success seen ','SMP-SIGMASK ended seen ','sc(NR_KILL','SIGKILL','sm_validation')
def judge(probe,driver,main):
 why=['missing guest binding '+s for s in TOKENS if s not in probe]
 for s in ('sigmask: pax.smpdebug pax.brkgap=100000 pax.entrygap=400000','--kind sigmask --smp "$n" --lockled'):
  if s not in driver:why.append('missing real forced boot '+s)
 if '#include "sigmask-probe.h"' not in main or 'row_sigmask();' not in main:why.append('guest dispatch not bound')
 return why

def selftest():
 p='\n'.join(TOKENS);d='sigmask: pax.smpdebug pax.brkgap=100000 pax.entrygap=400000\n--kind sigmask --smp "$n" --lockled';m='#include "sigmask-probe.h"\nrow_sigmask();';assert not judge(p,d,m)
 for t in TOKENS:assert judge(p.replace(t,'missing',1),d,m),t
 assert judge(p,'',m) and judge(p,d,'');print('PASS SIGMASK-PROBE-LAYOUT-SELFTEST: real syscall, shared brk holder, visible wait/kill/canary and forced boot bindings; negative controls')
if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 r=pathlib.Path(sys.argv[1]);p=r/'tests/mpx6-smp.d/sigmask-probe.h';why=judge(p.read_text() if p.is_file() else '',(r/'tests/mpx6-smp').read_text(),(r/'tests/mpx6-smp.d/probe.c').read_text());print(('FAIL' if why else 'PASS')+' SIGMASK-PROBE-LAYOUT: '+('; '.join(why) if why else 'shared-mm holder, exact in-wait evidence, oldmask/death canary and forced native boots'));sys.exit(bool(why))
