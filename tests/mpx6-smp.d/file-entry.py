#!/usr/bin/env python3
"""Regular-file pre-effect entry and post-wait descriptor revalidation."""
import copy,pathlib,runpy,sys

FIELDS=('SYS_READ','SYS_WRITE','SYS_PREAD64','SYS_PWRITE64','SYS_WRITEV')

def judge(bodies):
    needed=('user.file_io_nr','user.file_io_call','files.regular','user.dispatch')
    if any(k not in bodies for k in needed):return ['missing regular-file entry implementation']
    nr,call,regular,route=(bodies[k] for k in needed);why=[]
    if any(k not in nr for k in FIELDS) or nr.count('SYS_')!=len(FIELDS):why.append('changed file selector')
    if 'kind(a, fd) == K_FILE' not in regular or 'K_MEM' in regular:why.append('non-regular descriptor admitted')
    marks=[call.find(k) for k in ('mm_take_restart(nr)','let a = area()','let pml4 = paging.live()',
           'if !files.regular(a, fd)','sched.mm_give(w, saved)','return dispatch(nr, r0, a1, a2, a3, 0, 0)')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('missing post-wait recheck/release-before-fallback')
    if call.count('sched.mm_give(w, saved)')!=2 or call.rfind('sched.mm_give(w, saved)')<call.find('files.read('):why.append('missing normal-path release')
    if 'klock.give_for_call()' in call:why.append('filesystem work left the kernel lock')
    marks=[route.find(k) for k in ('if file_io_nr(nr) && files.regular(area(), int32(r0))','return file_io_call(nr, r0, a1, a2, a3)','let a = area()')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('missing selected dispatch binding')
    return why

def selftest():
    d={'user.file_io_nr':' || '.join(FIELDS),'files.regular':'kind(a, fd) == K_FILE',
       'user.file_io_call':'\n'.join(('mm_take_restart(nr)','let a = area()','let pml4 = paging.live()',
         'if !files.regular(a, fd)','sched.mm_give(w, saved)','return dispatch(nr, r0, a1, a2, a3, 0, 0)',
         'files.read(a, pml4, fd, a1, a2)','sched.mm_give(w, saved)')),
       'user.dispatch':'\n'.join(('if file_io_nr(nr) && files.regular(area(), int32(r0))','return file_io_call(nr, r0, a1, a2, a3)','let a = area()'))}
    assert not judge(d);assert judge({})
    for key,old,new in (('files.regular','K_FILE','K_MEM'),('user.file_io_nr','SYS_READ','SYS_SOCKET'),
        ('user.file_io_call','if !files.regular(a, fd)','if false'),
        ('user.file_io_call','sched.mm_give(w, saved)','nothing()'),
        ('user.file_io_call','let a = area()','let a = stale'),
        ('user.dispatch','return file_io_call(nr, r0, a1, a2, a3)','return 0')):
        bad=copy.deepcopy(d);bad[key]=bad[key].replace(old,new,1);assert judge(bad),(key,old)
    print('PASS MM-FILE-PREFLIGHT-SELFTEST: synthetic green, missing implementation, six negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    bodies={'.'.join(k):'\n'.join(c for _,c in v[2][1:]) for k,v in lib['functions'](root).items()}
    why=judge(bodies);print(('FAIL' if why else 'PASS')+' MM-FILE-PREFLIGHT: '+('; '.join(why) if why else 'pre-effect take, descriptor rechecked; word held through file effects and released before redispatch or return'))
    sys.exit(1 if why else 0)
