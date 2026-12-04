#!/usr/bin/env python3
"""Open path-copy ownership ends before cross-space or file mutation work."""
import copy,pathlib,re,runpy,sys

def judge(b):
    needed=('user.open_nr','user.open_call','files.open_prepare','files.open_finish','files.openat','user.dispatch')
    if any(k not in b for k in needed):return ['missing open prepare/finish implementation']
    nr,call,prepare,finish,legacy,route=(b[k] for k in needed);why=[]
    if 'SYS_OPEN' not in nr or 'SYS_OPENAT' not in nr or nr.count('SYS_')!=2:why.append('changed open selector')
    marks=[call.find(x) for x in ('mm_take_restart(nr)','let a = area()','files.open_prepare(',
            'sched.mm_give(w, saved)','files.open_finish(')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('open ownership/effect order')
    if call.count('sched.mm_give(w, saved)')!=1 or 'klock.give_for_call()' in call:why.append('open release or kernel-lock protocol')
    if 'klock.held_here()' not in prepare or 'klock.held_here()' not in finish:why.append('unlocked lookup scratch')
    if 'walk(' not in prepare or any(x in prepare for x in ('open_new(','tree.create(','syn_open(','resize(')):
        why.append('prepare includes post-path effects')
    if any(x in finish for x in ('pml4','dirfd',' va:', 'uaccess.','tree.from_user(','tree.to_user(')):
        why.append('finish retained caller user pointers')
    if 'fdl_read()' not in finish or 'syn_open(' not in finish or 'resize(' not in finish:why.append('lost open completion paths')
    if not ('open_prepare(' in legacy and 'open_finish(' in legacy):why.append('legacy wrapper diverged')
    marks=[route.find(x) for x in ('if open_nr(nr)','return open_call(nr, r0, a1, a2, a3)','let a = area()')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('missing selected open dispatch binding')
    for key,text in b.items():
        code=re.sub(r'^(?:pub |export )?fn[^\n]*\n','',text,count=1)
        if re.search(r'(?<![\w.])(?:files\.)?open_(?:prepare|finish)\(',code) and key not in ('user.open_call','files.openat'):
            why.append('uncertified lookup-state caller '+key)
    return why

def selftest():
    b={'user.open_nr':'nr == SYS_OPEN || nr == SYS_OPENAT',
       'user.open_call':'mm_take_restart(nr)\nlet a = area()\nfiles.open_prepare(a,p,fd,va,flags)\nsched.mm_give(w, saved)\nfiles.open_finish(a,n,flags)',
       'files.open_prepare':'klock.held_here()\nwalk(a,pml4,dirfd,va)',
       'files.open_finish':'klock.held_here()\nfdl_read()\nsyn_open(a,n,flags)\nresize(i,0)',
       'files.openat':'open_prepare(a,p,fd,va,flags)\nopen_finish(a,n,flags)',
       'user.dispatch':'if open_nr(nr)\nreturn open_call(nr, r0, a1, a2, a3)\nlet a = area()'}
    assert not judge(b);assert judge({})
    for k,old,new in (('user.open_call','sched.mm_give(w, saved)','nothing()'),
        ('user.open_nr','SYS_OPENAT','SYS_SOCKET'),('files.open_prepare','walk(','tree.create('),
        ('files.open_finish','resize(i,0)','uaccess.put(pml4,va,0,4)'),
        ('files.openat','open_finish(','wrong('),('user.dispatch','return open_call(nr, r0, a1, a2, a3)','return 0')):
        bad=copy.deepcopy(b);bad[k]=bad[k].replace(old,new,1);assert judge(bad),(k,old)
    bad=copy.deepcopy(b);bad['x.late']='files.open_finish(a,n,flags)';assert judge(bad)
    print('PASS MM-OPEN-PREFLIGHT-SELFTEST: synthetic green, missing implementation, seven negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(sys.argv[1])).items()}
    why=judge(b);print(('FAIL' if why else 'PASS')+' MM-OPEN-PREFLIGHT: '+('; '.join(why) if why else 'path copied under caller word; release before completion with no kernel-lock gap or caller pointer'))
    sys.exit(1 if why else 0)
