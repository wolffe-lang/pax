#!/usr/bin/env python3
"""Mask copies/state share one pre-effect caller-word take, given before notification."""
import copy,pathlib,runpy,sys
ORDER=('if size != 8','sched.mm_restart()','sigprocmask_held(how, set, oldset)','sched.set_self_sigmask(mask)','sched.mm_give(w, saved)','sched.masks_changed()')
def judge(b):
 if not all(n in b for n in ('signal.sigprocmask','signal.sigprocmask_held')):return ['missing entry/held split']
 c=b['signal.sigprocmask'];inner=b['signal.sigprocmask_held'];why=[];at=0
 for token in ORDER:
  hit=c.find(token,at)
  if hit<0:why.append('mask preflight/release/notification order');break
  at=hit+len(token)
 if c.count('sched.mm_give(w, saved)')!=1:why.append('held result does not have one outer release')
 if any(x in c for x in ('paging.live()','sched.self_sigmask()','uaccess.')):why.append('input/state escaped held helper')
 if 'if w == 0' not in c or 'return NEG_EINTR' not in c:why.append('refused caller may continue')
 for token in ('let pml4 = paging.live()','let old = sched.self_sigmask()','uaccess.readable(','uaccess.writable(','uaccess.put('):
  if token not in inner:why.append('missing protected operation '+token)
 if 'sched.set_self_sigmask(' in inner:why.append('mask publication escaped the notifying wrapper')
 if 'sched.masks_changed()' in inner or 'klock.give' in c+inner or 'klock.take' in c+inner:why.append('handoff/gap while caller word held')
 for name,text in b.items():
  if 'sigprocmask_held(' in text and name not in ('signal.sigprocmask','signal.sigprocmask_held'):why.append('uncertified held caller '+name)
 return why

def selftest():
 b={'signal.sigprocmask':'\n'.join(ORDER)+'\nif w == 0 { return NEG_EINTR }','signal.sigprocmask_held':'let pml4 = paging.live()\nlet old = sched.self_sigmask()\nuaccess.readable(p,s,8)\nuaccess.writable(p,o,8)\nuaccess.put(p,o,old,8)'}
 assert not judge(b);assert judge({})
 for token in ORDER:
  bad=copy.deepcopy(b);bad['signal.sigprocmask']=bad['signal.sigprocmask'].replace(token,'missing');assert judge(bad)
 bad=copy.deepcopy(b);bad['signal.sigprocmask']='let pml4 = paging.live()\n'+bad['signal.sigprocmask'];assert judge(bad)
 bad=copy.deepcopy(b);bad['signal.sigprocmask_held']+='\nsched.masks_changed()';assert judge(bad)
 bad=copy.deepcopy(b);bad['other.caller']='sigprocmask_held(how,set,oldset)';assert judge(bad)
 print('PASS MM-SIGMASK-PREFLIGHT-SELFTEST: scalar refusal, fresh held inputs, one release before notify and closed callers; ten negative controls')
if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')));b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(sys.argv[1])).items()};why=judge(b)
 print(('FAIL' if why else 'PASS')+' MM-SIGMASK-PREFLIGHT: '+('; '.join(why) if why else 'pre-effect restart, fresh protected copies/mask, release before notification without klock gap'));sys.exit(bool(why))
