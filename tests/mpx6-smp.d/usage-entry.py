#!/usr/bin/env python3
"""Caller usage output and its snapshot share a pre-effect mm acquisition."""
import copy,pathlib,runpy,sys

def judge(b):
    if 'process.getrusage' not in b:return ['missing usage caller']
    c=b['process.getrusage'];why=[]
    marks=[c.find(x) for x in ('sched.mm_restart()','let pml4 = paging.live()','uaccess.writable(','sched.usage(','put_rusage(')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('usage acquisition/validation/snapshot/output order')
    if c.count('sched.mm_give(mw, ms)')!=2 or c.rfind('sched.mm_give(mw, ms)')<c.find('put_rusage('):why.append('usage release paths')
    for key,text in b.items():
        if 'sched.usage(' in text and key!='process.getrusage':why.append('uncertified usage snapshot caller '+key)
    return why

def selftest():
    d={'process.getrusage':'sched.mm_restart()\nlet pml4 = paging.live()\nuaccess.writable(p,v,n)\nsched.mm_give(mw, ms)\nsched.usage(w)\nput_rusage(p,v,u)\nsched.mm_give(mw, ms)'}
    assert not judge(d);assert judge({})
    for old,new in (('sched.mm_restart()','sched.mm_take(0)'),('let pml4 = paging.live()','let pml4 = stale'),
         ('sched.mm_give(mw, ms)','nothing()'),('put_rusage(p,v,u)','copy_later()')):
        bad=copy.deepcopy(d);bad['process.getrusage']=bad['process.getrusage'].replace(old,new,1);assert judge(bad)
    bad=copy.deepcopy(d);bad['x.late']='sched.usage(w)';assert judge(bad)
    print('PASS MM-USAGE-PREFLIGHT-SELFTEST: synthetic green, missing caller, five negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(sys.argv[1])).items()}
    why=judge(b);print(('FAIL' if why else 'PASS')+' MM-USAGE-PREFLIGHT: '+('; '.join(why) if why else 'pre-effect acquisition before output validation and snapshot; both exits release'))
    sys.exit(1 if why else 0)
