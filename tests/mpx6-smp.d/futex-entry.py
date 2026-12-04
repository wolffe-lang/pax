#!/usr/bin/env python3
"""Futex acquires before user checks and releases before atomic park."""
import copy,pathlib,runpy,sys

def judge(b):
    if not all(k in b for k in ('futex.call','futex.prepare')):return ['missing futex preparation split']
    call,prep=b['futex.call'],b['futex.prepare'];why=[]
    marks=[call.find(x) for x in ('sched.mm_restart()','prepare(f,','sched.mm_give(w, saved)','if frame != 0','sched.futex_wait(f, key, bits, until)')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('acquire/prepare/release/park order')
    if 'if sched.ended_here()' not in call or 'sched.leave_ended(f)' not in call:why.append('ended caller is not departed')
    if 'sched.futex_wait(' in prep or 'klock.give_for_call()' in call+prep:why.append('check-and-park has an unlock gap or held-word handoff')
    if 'uaccess.get(pml4, uaddr, 4)' not in prep or '(0, key(pml4, uaddr, private), bits, until)' not in prep:why.append('lost checked futex key/value preparation')
    if call.count('sched.mm_give(w, saved)')!=1:why.append('missing single completion release')
    return why

def selftest():
    b={'futex.call':'sched.mm_restart()\nif sched.ended_here()\nsched.leave_ended(f)\nprepare(f,a)\nsched.mm_give(w, saved)\nif frame != 0\nsched.futex_wait(f, key, bits, until)',
       'futex.prepare':'uaccess.get(pml4, uaddr, 4)\n(0, key(pml4, uaddr, private), bits, until)'}
    assert not judge(b);assert judge({})
    for key,old,new in (('futex.call','sched.mm_restart()','sched.mm_take(0)'),('futex.call','sched.mm_give(w, saved)','nothing()'),
       ('futex.call','sched.leave_ended(f)','return 0'),('futex.prepare','(0, key(pml4, uaddr, private), bits, until)','sched.futex_wait(f,k,b,t)'),
       ('futex.prepare','uaccess.get(pml4, uaddr, 4)','klock.give_for_call()')):
        bad=copy.deepcopy(b);bad[key]=bad[key].replace(old,new,1);assert judge(bad),(key,old)
    print('PASS MM-FUTEX-PREFLIGHT-SELFTEST: synthetic green, missing split, five negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(sys.argv[1])).items()}
    why=judge(b);print(('FAIL' if why else 'PASS')+' MM-FUTEX-PREFLIGHT: '+('; '.join(why) if why else 'pre-effect wait; caller word released before park with continuous kernel-lock protection'))
    sys.exit(1 if why else 0)
