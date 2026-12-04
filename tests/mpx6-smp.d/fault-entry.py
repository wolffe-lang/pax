#!/usr/bin/env python3
"""Fault preflight resolves live state after waits and departs ended callers."""
import copy,pathlib,runpy,sys

def judge(b):
    need=('user.fault_in','signal.fault','interrupts.route')
    if any(k not in b for k in need):return ['missing fault context']
    fault,sig,route=(b[k] for k in need);why=[]
    if 'sched.mm_restart()' not in fault or fault.find('sched.mm_restart()')>fault.find('vm.fault_trap('):why.append('fault backs memory before preflight')
    marks=[sig.find(x) for x in ('pax_cr2()','sched.mm_restart()','let a = area()','vm.reserved(','sched.mm_give(mw, ms)','trace.fault_stop(')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('signal fault snapshot/classify/release order')
    if 'if sched.ended_here()' not in sig or 'sched.leave_ended(f)' not in sig:why.append('signal fault resumes an ended caller')
    start=route.find('user.fault_in(');tail=route[start:] if start>=0 else ''
    marks=[tail.find(x) for x in ('user.fault_in(','if sched.ended_here()','sched.leave_ended(','user.kill(')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('page fault routes an ended caller into kill')
    return why

def selftest():
    b={'user.fault_in':'sched.mm_restart()\nvm.fault_trap(a,p,cr2,err)',
       'signal.fault':'pax_cr2()\nsched.mm_restart()\nif sched.ended_here()\nsched.leave_ended(f)\nlet a = area()\nvm.reserved(a,addr)\nsched.mm_give(mw, ms)\ntrace.fault_stop(f,sig)',
       'interrupts.route':'user.fault_in(cr2,e)\nif sched.ended_here()\nsched.leave_ended(f)\nuser.kill(f,name)'}
    assert not judge(b);assert judge({})
    for key,old,new in (('user.fault_in','sched.mm_restart()','sched.mm_take(0)'),
         ('signal.fault','let a = area()','let a = old'),('signal.fault','sched.mm_give(mw, ms)','nothing()'),
         ('signal.fault','sched.leave_ended(f)','return 0'),('interrupts.route','if sched.ended_here()','if false')):
        bad=copy.deepcopy(b);bad[key]=bad[key].replace(old,new,1);assert judge(bad),(key,old)
    print('PASS MM-FAULT-PREFLIGHT-SELFTEST: synthetic green, missing context, five negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(sys.argv[1])).items()}
    why=judge(b);print(('FAIL' if why else 'PASS')+' MM-FAULT-PREFLIGHT: '+('; '.join(why) if why else 'pre-effect acquisition, fresh classification and departure before stale fault handling'))
    sys.exit(1 if why else 0)
