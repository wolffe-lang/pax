#!/usr/bin/env python3
"""A caller ended during a retry never reaches tracing or signal delivery."""
import copy,pathlib,runpy,sys

def judge(b):
    if not all(k in b for k in ('user.syscall','signal.on_return','user.pax_trace_resume_syscall')):return ['missing return boundaries']
    call,signal=b['user.syscall'],b['signal.on_return'];why=[]
    continuation=b['user.pax_trace_resume_syscall']
    if not ('sched.ended_here()' in continuation and 'sched.leave_ended(g)' in continuation and 'trace.syscall_return(g)' in continuation and continuation.index('sched.leave_ended(g)')<continuation.index('trace.syscall_return(g)')):why.append('syscall continuation traces an ended caller')
    marks=[call.find(x) for x in ('serve(f)','sched.syscall_ends(c)','sched.ended_here()','sched.leave_ended(g)','trace.syscall_return(g)')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('syscall traces an ended caller after a wait')
    marks=[signal.find(x) for x in ('if word(g, W_CS)','if sched.ended_here()','sched.leave_ended(g)','sched.owes_exit_stop()')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('signal return handles old state before departure')
    return why

def selftest():
    b={'user.syscall':'serve(f)\nsched.syscall_ends(c)\nsched.ended_here()\nsched.leave_ended(g)\ntrace.syscall_return(g)',
       'signal.on_return':'if word(g, W_CS)\nif sched.ended_here()\nsched.leave_ended(g)\nsched.owes_exit_stop()'}
    b['user.pax_trace_resume_syscall']=b['user.syscall']
    assert not judge(b);assert judge({})
    for key in b:
        for token in ('sched.ended_here()','sched.leave_ended(g)'):
            bad=copy.deepcopy(b);bad[key]=bad[key].replace(token,'nothing()',1);assert judge(bad)
    print('PASS MM-RESTART-RETURN-SELFTEST: synthetic green, missing boundaries, six negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(sys.argv[1])).items()}
    why=judge(b);print(('FAIL' if why else 'PASS')+' MM-RESTART-RETURN: '+('; '.join(why) if why else 'ended callers depart before syscall tracing or signal-return work'))
    sys.exit(1 if why else 0)
