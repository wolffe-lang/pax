#!/usr/bin/env python3
"""Clone acquires before parsing/copying and releases before trace/vfork handoff."""
import copy,pathlib,runpy,sys

def judge(b):
    need=('process.clone','process.clone_prepare','process.fork','process.thread')
    if any(k not in b for k in need):return ['missing clone preparation split']
    call,prep,fork,thread=(b[k] for k in need);why=[]
    marks=[call.find(x) for x in ('sched.mm_restart()','clone_prepare(f,','sched.mm_give(mw, ms)','trace.created(frame, child, event)','sched.vfork_wait(frame, child)')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('acquisition/preparation/release/handoff order')
    if 'if sched.ended_here()' not in call or 'sched.leave_ended(f)' not in call:why.append('clone resumes an ended caller')
    if call.count('sched.mm_give(mw, ms)')!=1:why.append('missing single clone release')
    for name,text in (('prepare',prep),('fork',fork),('thread',thread)):
        if any(x in text for x in ('trace.created(','sched.vfork_wait(','klock.give_for_call()','sched.mm_restart()')):
            why.append('preparation retries or hands off while held: '+name)
    if 'uaccess.readable(' not in prep or 'paging.copy_user(' not in fork:why.append('lost clone input/copy phases')
    for text,final in ((prep,'(f, s, 2, true)'),(fork,'(f, s, 1, false)'),(thread,'(f, s, 3, false)')):
        if final not in text:why.append('lost creation metadata '+final)
    return why

def selftest():
    b={'process.clone':'sched.mm_restart()\nif sched.ended_here()\nsched.leave_ended(f)\nclone_prepare(f,nr)\nsched.mm_give(mw, ms)\ntrace.created(frame, child, event)\nsched.vfork_wait(frame, child)',
       'process.clone_prepare':'uaccess.readable(p,a,n)\n(f, s, 2, true)',
       'process.fork':'paging.copy_user(p,k)\n(f, s, 1, false)','process.thread':'(f, s, 3, false)'}
    assert not judge(b);assert judge({})
    for k,old,new in (('process.clone','sched.mm_restart()','sched.mm_take(0)'),('process.clone','sched.mm_give(mw, ms)','nothing()'),
       ('process.clone','sched.leave_ended(f)','return f'),('process.fork','(f, s, 1, false)','trace.created(f,s,1)'),
       ('process.clone_prepare','uaccess.readable(p,a,n)','klock.give_for_call()')):
        bad=copy.deepcopy(b);bad[k]=bad[k].replace(old,new,1);assert judge(bad),(k,old)
    print('PASS MM-CLONE-PREFLIGHT-SELFTEST: synthetic green, missing split, five negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(sys.argv[1])).items()}
    why=judge(b);print(('FAIL' if why else 'PASS')+' MM-CLONE-PREFLIGHT: '+('; '.join(why) if why else 'pre-effect acquisition; copy/metadata stay locked; release precedes trace and vfork handoff'))
    sys.exit(1 if why else 0)
