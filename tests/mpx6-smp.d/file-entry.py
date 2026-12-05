#!/usr/bin/env python3
"""Regular-file pre-effect entry and post-wait descriptor revalidation."""
import copy,pathlib,re,runpy,sys

FIELDS=('SYS_READ','SYS_WRITE','SYS_PREAD64','SYS_PWRITE64','SYS_WRITEV')
CALLEE=r'([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\('

def handlers(call,route,tails=()):
    """For each call the shortcut serves: the function its branch calls, and the function dispatch returns for that
    call number (its last `return f(` before the next call number's test), so a shortcut never skips a refusal the
    ordinary path makes (a write on a descriptor opened to read is -EBADF there, in `write`'s write target)."""
    out={}
    for f in FIELDS:
        m=re.search(r'nr == '+f+r' \{(.*?)(?:\}\s*else|$)',call,re.S)
        if not m:
            named=[g for g in FIELDS if re.search(r'nr == '+g+r' \{',call)]
            m=re.search(r'\}\s*else \{(.*)$',call,re.S) if [g for g in FIELDS if g not in named]==[f] else None
        mine=re.findall(r'\br = '+CALLEE,m.group(1)) if m else []
        theirs=[]
        for body in (route,)+tuple(tails):  # dispatch, then the helpers it hands the call number on to
            i=body.find('if nr == '+f+' {')
            if i<0:continue
            nxt=body.find('if nr == SYS_',i+1)
            theirs=re.findall(r'\breturn '+CALLEE,body[i:nxt if nxt>=0 else len(body)]);break
        out[f]=(mine[-1] if mine else None,theirs[-1] if theirs else None)
    return out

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
    tails=[v for k,v in sorted(bodies.items()) if k.startswith('user.') and k!='user.dispatch' and re.search(r'\b'+re.escape(k[5:])+r'\(nr,',route)]
    for f,(mine,theirs) in handlers(call,route,tails).items():
        if mine is None or theirs is None or mine!=theirs:
            why.append(f'{f}: the shortcut calls {mine} where dispatch calls {theirs} (the shortcut must reach the ordinary path\'s refusals)')
    return why

def selftest():
    d={'user.file_io_nr':' || '.join(FIELDS),'files.regular':'kind(a, fd) == K_FILE',
       'user.file_io_call':'\n'.join(('mm_take_restart(nr)','let a = area()','let pml4 = paging.live()',
         'if !files.regular(a, fd)','sched.mm_give(w, saved)','return dispatch(nr, r0, a1, a2, a3, 0, 0)',
         'if nr == SYS_READ {','r = files.read(a, pml4, fd, a1, a2)','} else if nr == SYS_WRITE {','r = write(fd, a1, a2)',
         '} else if nr == SYS_PREAD64 {','r = files.pread(a, pml4, fd, a1, a2, a3)','} else if nr == SYS_PWRITE64 {',
         'r = files.pwrite(a, pml4, fd, a1, a2, a3)','} else {','r = writev(fd, a1, int32(a2))','}','sched.mm_give(w, saved)')),
       'user.dispatch':'\n'.join(('if file_io_nr(nr) && files.regular(area(), int32(r0))','return file_io_call(nr, r0, a1, a2, a3)','let a = area()',
         'if nr == SYS_WRITE {','return write(a0, a1, a2)','}','if nr == SYS_READ {','if socket.is_inet(a, a0) {','return socket.recvfrom(a, pml4, a0, a1, a2, 0, 0, 0)','}',
         'return files.read(a, pml4, a0, a1, a2)','}','if nr == SYS_PREAD64 {','return files.pread(a, pml4, a0, a1, a2, a3)','}',
         'if nr == SYS_PWRITE64 {','return files.pwrite(a, pml4, int32(r0), a1, a2, a3)','}','ready_calls(nr, a, pml4, a0, a1, a2, a3)')),
       'user.ready_calls':'\n'.join(('if nr == SYS_WRITEV {','return writev(a0, a1, int32(a2))','}'))}
    assert not judge(d),judge(d);assert judge({})
    # the shortcut's write straight to the file, past the write target's refusal of a descriptor opened to read: red by
    # the call; a branch with no call, and dispatch losing the call's own test, red too
    for key,old,new in (('user.file_io_call','r = write(fd, a1, a2)','r = files.file_write(a, pml4, fd, a1, a2)'),
        ('user.file_io_call','r = files.pread(a, pml4, fd, a1, a2, a3)','r = 0'),
        ('user.dispatch','if nr == SYS_PWRITE64 {','if nr == SYS_FTRUNCATE {'),
        ('user.ready_calls','return writev(a0, a1, int32(a2))','return files.writev_raw(a0, a1, a2)')):
        bad=copy.deepcopy(d);bad[key]=bad[key].replace(old,new,1);w=judge(bad);assert w and any('the shortcut calls' in x for x in w),(key,old,w)
    for key,old,new in (('files.regular','K_FILE','K_MEM'),('user.file_io_nr','SYS_READ','SYS_SOCKET'),
        ('user.file_io_call','if !files.regular(a, fd)','if false'),
        ('user.file_io_call','sched.mm_give(w, saved)','nothing()'),
        ('user.file_io_call','let a = area()','let a = stale'),
        ('user.dispatch','return file_io_call(nr, r0, a1, a2, a3)','return 0')):
        bad=copy.deepcopy(d);bad[key]=bad[key].replace(old,new,1);assert judge(bad),(key,old)
    print('PASS MM-FILE-PREFLIGHT-SELFTEST: synthetic green, missing implementation, six negative controls; each served call reaches dispatch\'s handler (or the helper dispatch hands the call to), four negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    bodies={'.'.join(k):'\n'.join(c for _,c in v[2][1:]) for k,v in lib['functions'](root).items()}
    why=judge(bodies);print(('FAIL' if why else 'PASS')+' MM-FILE-PREFLIGHT: '+('; '.join(why) if why else 'pre-effect take, descriptor rechecked; word held through file effects and released before redispatch or return; each served call reaches dispatch\'s own handler'))
    sys.exit(1 if why else 0)
