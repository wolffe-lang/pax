#!/usr/bin/env python3
"""Closed classification of checked-access and mm acquisition contexts."""
import hashlib,json,pathlib,re,runpy,sys

ACQUIRE=re.compile(r'(?<![\w.])(?:(?:sched\.)?mm_(?:take(?:_end|_live|_last|_entry|_restart)?|try(?:_at)?|restart|exit)\(|tlb\.lock\(|execctx\.(?:hold|require_space|require_word|require_island)\()')
ACCESS=re.compile(r'(?<![\w.])(?:uaccess\.\w+|tree\.(?:from_user|to_user)|files\.(?:open_prepare|open_finish)|sched\.usage|(?:open_prepare|open_finish))\(')

def executable(body):
    text='\n'.join(c for _,c in body)
    # Exclude the declaration, not an entire first line: inline bodies have
    # real accesses on that line, and wrapped signatures span several lines.
    return text[text.index('{')+1:] if '{' in text else ''

def collect(fns):
    result={}
    roots={('sched','mm_snapshot'),('sched','mm_same'),('user','stat_nr'),('user','file_io_nr'),('files','regular'),('user','open_nr'),('files','open_prepare'),('files','open_finish'),('interrupts','route'),('user','syscall'),('user','pax_trace_resume_syscall'),('signal','on_return'),('execctx','begin'),('execctx','same'),('execctx','require_space'),('execctx','capture_args'),('execctx','args_release'),('elf','snapshot_exec'),('paging','free_user_private'),('process','prepare_exec'),('process','drop_prepared_file'),('process','refresh_exec_credentials'),('tlbmail','pending'),('tlbmail','complete')}
    # Hash the known function-call closure too: changing a callee's effects
    # invalidates the caller's declaration, not only the direct copy site.
    calls=re.compile(r'(?<![\w.])(?:(\w+)\.)?(\w+)\(')
    edges={}
    for key,(_,_,body) in fns.items():
        edges[key]={(m[1] or key[0],m[2]) for m in calls.finditer(executable(body))
                    if (m[1] or key[0],m[2]) in fns}
    hashes={k:hashlib.sha256('\n'.join(c for _,c in v[2]).encode()).hexdigest() for k,v in fns.items()}
    def fingerprint(key):
        seen=set();todo=[key]
        while todo:
            k=todo.pop()
            if k in seen:continue
            seen.add(k);todo.extend(edges[k]-seen)
        return hashlib.sha256('\n'.join('.'.join(k)+':'+hashes[k] for k in sorted(seen)).encode()).hexdigest()
    for (mod,name),(rel,line,body) in sorted(fns.items()):
        if not re.match(r'^kernel/[^/]+/[^/]+\.lu$',rel):continue
        code=executable(body)
        if ACQUIRE.search(code) or ACCESS.search(code) or (mod,name) in roots:
            result[mod+'.'+name]=dict(path=rel,sha256=fingerprint((mod,name)))
    return result

def reaches(fns,start,target):
    calls=re.compile(r'(?<![\w.])(?:(\w+)\.)?(\w+)\(')
    seen=set();todo=[start]
    while todo:
        k=todo.pop()
        if k in seen or k not in fns:continue
        seen.add(k);todo.extend((m[1] or k[0],m[2]) for m in calls.finditer(executable(fns[k][2])))
    return target in seen

def exit_wait_why(fns):
    # The thread exit's named panic after 10 s of waits (no locked fallback):
    # timed by sched's TSC rate measured against the clock (cycles_ns), not
    # by cycles at a nominal 4 GHz, which is 10 s on no other TSC (a slower
    # host's, or an emulator's counter). The census strips string literals,
    # so the panic's text is the kernel's; its call is checked here.
    code=executable(fns[('sched','mm_exit')][2]);why=[]
    if 'panic.fail(' not in code:why.append('thread exit wait has no named panic at its bound sched.mm_exit')
    if not reaches(fns,('sched','mm_exit'),('sched','cycles_ns')) or re.search(r'tsc\(\)\s*\+\s*MM_EXIT_BOUND',code):
        why.append('thread exit wait bound counts TSC cycles at a nominal rate, not the measured rate sched.mm_exit')
    return why

def judge(fns,decl):
    found=collect(fns);why=[]
    if not isinstance(decl,dict):return found,['malformed context declarations']
    for key in sorted(set(found)-set(decl)):why.append('unclassified '+key)
    for key in sorted(set(decl)-set(found)):why.append('stale declaration '+key)
    for key in sorted(set(found)&set(decl)):
        d=decl[key]
        if not isinstance(d,dict):
            why.append('malformed declaration '+key);continue
        if d.get('class') not in ('a','b') or not d.get('boundary'):
            why.append('invalid classification '+key)
        if any(d.get(k)!=v for k,v in found[key].items()):why.append('changed effect boundary '+key)
        if key=='sched.mm_exit':why.extend(exit_wait_why(fns))
        if d.get('class')=='a':
            mod,name=key.split('.')
            code='\n'.join(c for _,c in fns[(mod,name)][2][1:])
            # Existing memory-entry policy is retained, including its bounded
            # fallback. New classes need a separately reviewed pre-effect proof.
            if key=='user.mem_call':
                if not ('mm_take_entry(nr)' in code and 'vm.' in code and code.index('mm_take_entry(nr)') < code.index('vm.')):
                    why.append('changed memory entry/effect order '+key)
                continue
            if key=='user.exit_thread':
                order=('sched.mm_exit()', 'sched.leave_ended(f)', 'sched.MM_EXIT_LAST',
                       'sched.self_ctid()', 'paging.live()', 'uaccess.writable(', 'uaccess.put(',
                       'futex.wake_tid(', 'sched.mm_give(w, saved)', 'sched.end_thread(')
                marks=[code.find(x) for x in order]
                if any(code.count(x)!=1 for x in order) or marks!=sorted(marks) or 'sched.mm_take' in code:
                    why.append('changed thread exit preflight/clear/wake boundary '+key)
                continue
            if key=='process.run_file':
                order=runpy.run_path(str(pathlib.Path(__file__).with_name('exec-offlock.py')))['MAIN_ORDER']
                at=0
                for marker in order:
                    hit=code.find(marker,at)
                    if hit<0:
                        why.append('changed exec preflight/publication boundary '+key);break
                    at=hit+len(marker)
                if code.count('sched.mm_restart()')!=2 or code.count('execctx.same(ctx)')!=2 or 'else if mw != 0' not in code:
                    why.append('changed exec caller revalidation or parent release '+key)
                continue
            if key=='signal.sigprocmask':
                order=runpy.run_path(str(pathlib.Path(__file__).with_name('owncall.py')))['ORDER']
                at=0
                for token in order:
                    hit=code.find(token,at)
                    if hit<0:
                        why.append('changed sigmask preflight/release boundary '+key);break
                    at=hit+len(token)
                if code.count('sched.mm_give(w, saved)')!=1:why.append('changed sigmask outer release '+key)
                continue
            if key=='user.owncall_call':
                oc=runpy.run_path(str(pathlib.Path(__file__).with_name('owncall.py')))
                b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in fns.items()}
                if oc['owncall_why'](b):why.append('changed owncall preflight/release boundary '+key)
                continue
            if key=='process.getrusage':
                marks=[code.find(x) for x in ('sched.mm_restart()','let pml4 = paging.live()','uaccess.writable(','sched.usage(','put_rusage(')]
                if any(n<0 for n in marks) or marks!=sorted(marks) or code.count('sched.mm_give(mw, ms)')!=2:
                    why.append('changed usage snapshot/output boundary '+key)
                continue
            if key=='process.clone':
                marks=[code.find(x) for x in ('sched.mm_restart()','clone_prepare(f,','sched.mm_give(mw, ms)','trace.created(frame, child, event)','sched.vfork_wait(frame, child)')]
                if any(n<0 for n in marks) or marks!=sorted(marks):why.append('changed clone preflight/handoff boundary '+key)
                continue
            if key=='futex.call':
                marks=[code.find(x) for x in ('sched.mm_restart()','prepare(f,','sched.mm_give(w, saved)','sched.futex_wait(f, key, bits, until)')]
                if any(n<0 for n in marks) or marks!=sorted(marks):why.append('changed futex check-and-park boundary '+key)
                continue
            if key in ('user.fault_in','signal.fault'):
                effect='vm.fault_trap(' if key=='user.fault_in' else 'let a = area()'
                if 'sched.mm_restart()' not in code or effect not in code or code.index('sched.mm_restart()')>code.index(effect):
                    why.append('changed fault preflight boundary '+key)
                continue
            if key=='user.open_call':
                marks=[code.find(x) for x in ('mm_take_restart(nr)','let a = area()',
                    'files.open_prepare(','sched.mm_give(w, saved)','files.open_finish(')]
                if any(n<0 for n in marks) or marks!=sorted(marks) or code.count('sched.mm_give(w, saved)')!=1:
                    why.append('changed open input/completion boundary '+key)
                continue
            if key=='user.file_io_call':
                marks=[code.find(x) for x in ('mm_take_restart(nr)','let a = area()',
                    'if !files.regular(a, fd)','sched.mm_give(w, saved)','return dispatch(')]
                if any(n<0 for n in marks) or marks!=sorted(marks) or code.count('sched.mm_give(w, saved)')!=2:
                    why.append('changed regular-file preflight/recheck boundary '+key)
                continue
            if key!='user.stat_call' or not re.search(r'mm_take_restart\(nr\)',code):
                why.append('restartable class still has no pre-effect retry '+key)
            elif re.search(r'sched\.mm_take\(',code):
                why.append('restartable class waits under the kernel lock '+key)
            else:
                marks=[code.find(x) for x in ('mm_take_restart(nr)','let a = area()','files.','sched.mm_give(')]
                if any(n<0 for n in marks) or marks!=sorted(marks):why.append('changed restart/effect order '+key)
    return found,why

def selftest():
    fns={('x','copy'):('kernel/x/x.lu',1,[(1,'fn copy() {'),(2,'    uaccess.put(p, a, 1, 4)'),(3,'}')])}
    found=collect(fns);assert set(found)=={'x.copy'}
    d={k:{**v,'class':'b','boundary':'copy may follow effects; no local retry'} for k,v in found.items()}
    assert not judge(fns,d)[1]
    assert judge(fns,{})[1]==['unclassified x.copy']
    assert judge({},d)[1]==['stale declaration x.copy']
    bad={k:{**v,'class':'a'} for k,v in d.items()};assert any('pre-effect retry' in w for w in judge(fns,bad)[1])
    changed={('x','copy'):('kernel/x/x.lu',1,[(1,'fn copy() {'),(2,'    effect()'),(3,'    uaccess.put(p,a,1,4)'),(4,'}')])}
    assert any('changed effect boundary' in w for w in judge(changed,d)[1])
    indirect={('x','copy'):('kernel/x/x.lu',1,[(1,'fn copy() {'),(2,'    prepare()'),(3,'    uaccess.put(p,a,1,4)'),(4,'}')]),
              ('x','prepare'):('kernel/x/x.lu',5,[(5,'fn prepare() {'),(6,'}')])}
    declared={k:{**v,'class':'b','boundary':'no late retry'} for k,v in collect(indirect).items()}
    indirect[('x','prepare')][2].insert(1,(6,'    side_effect()'))
    assert any('changed effect boundary' in w for w in judge(indirect,declared)[1])
    assert judge(fns,[])[1]==['malformed context declarations']
    inline={('x','copy'):('kernel/x/x.lu',1,[(1,'fn copy() { uaccess.put(p,a,1,4) }')])}
    assert set(collect(inline))=={'x.copy'}, 'inline checked access omitted'
    proof=runpy.run_path(str(pathlib.Path(__file__).with_name('exec-offlock.py')))
    main='\n'.join(proof['MAIN_ORDER'])+'\nelse if mw != 0'
    def exec_decl(text):
        fs={('process','run_file'):('kernel/process/process.lu',1,[(1,'fn run_file() {'),(2,text),(3,'}')])}
        ds={k:{**v,'class':'a','boundary':'two pre-effect takes, original caller validation, release before close'} for k,v in collect(fs).items()}
        return fs,ds
    fs,ds=exec_decl(main);result=judge(fs,ds);assert not result[1] and result[0]==collect(fs)
    for marker in proof['MAIN_ORDER']+('else if mw != 0',):
        fs,ds=exec_decl(main.replace(marker,'missing',1));assert any('exec' in why for why in judge(fs,ds)[1]),marker
    mask='if size != 8\nsched.mm_restart()\nsigprocmask_held(how, set, oldset)\nsched.set_self_sigmask(mask)\nsched.mm_give(w, saved)\nsched.masks_changed()'
    def mask_decl(code):
        fs={('signal','sigprocmask'):('kernel/signal/signal.lu',1,[(1,'pub fn sigprocmask() {'),(2,code),(3,'}')])}
        ds={k:{**v,'class':'a','boundary':'pre-effect restart and release before notification'} for k,v in collect(fs).items()}
        return fs,ds
    fs,ds=mask_decl(mask);assert not judge(fs,ds)[1]
    fs,ds=mask_decl(mask.replace('sched.mm_restart()','sched.mm_take(0)'));assert any('sigmask' in w for w in judge(fs,ds)[1])
    exit_lines=('let (state, w, saved) = sched.mm_exit()','if state == sched.MM_EXIT_ENDED { return sched.leave_ended(f) }',
                'if state == sched.MM_EXIT_LAST { return 0 }','let ct = sched.self_ctid()','let pml4 = paging.live()',
                'if ct != 0 && uaccess.writable(pml4, ct, 4) {','uaccess.put(pml4, ct, 0, 4)','futex.wake_tid(pml4, ct)','}',
                'sched.mm_give(w, saved)','sched.end_thread(f, (a0 & 0xff) << 8)')
    def exit_decl(lines):
        fs={('user','exit_thread'):('kernel/user/user.lu',1,[(1,'fn exit_thread(f: u64, a0: u64) -> u64 {')]+
            [(n+2,'    '+x) for n,x in enumerate(lines)]+[(len(lines)+2,'}')])}
        ds={k:{**v,'class':'a','boundary':'one take after the wait, released before retirement'} for k,v in collect(fs).items()}
        return fs,ds
    fs,ds=exit_decl(exit_lines);assert not judge(fs,ds)[1]
    early=(exit_lines[3],)+exit_lines[:3]+exit_lines[4:]
    fs,ds=exit_decl(early);assert any('thread exit' in w for w in judge(fs,ds)[1]),'ctid read before the wait'
    locked=exit_lines[:4]+('let (w2, s2) = sched.mm_take(sched.self_slot())',)+exit_lines[4:]
    fs,ds=exit_decl(locked);assert any('thread exit' in w for w in judge(fs,ds)[1]),'a take under the kernel lock'
    late=exit_lines[:9]+(exit_lines[10],exit_lines[9])
    fs,ds=exit_decl(late);assert any('thread exit' in w for w in judge(fs,ds)[1]),'the word kept through retirement'
    panic_line='if late { panic.fail("sched: an exiting thread waited 10 s for its space\'s mm word, cpu ", percpu.index()) }'
    def wait_decl(lines,helpers):
        fs={('sched','mm_exit'):('kernel/sched/sched.lu',1,[(1,'pub fn mm_exit() -> (u64, u64, u64) {')]+
            [(n+2,'    '+x) for n,x in enumerate(lines)]+[(len(lines)+2,'}')])}
        for name,body in helpers:fs[('sched',name)]=('kernel/sched/sched.lu',100,[(100,'fn '+name+'(c: u64) -> u64 {'),(101,'    '+body),(102,'}')])
        ds={k:{**v,'class':'b','boundary':'waits off the kernel lock, no locked fallback'} for k,v in collect(fs).items()}
        return fs,ds
    try_line='let (w, saved, h, g, t) = mm_try(cur())'
    measured=(('mm_exit_late','cycles_ns(tsc() - c) > MM_EXIT_NS'),('cycles_ns','c'))
    fs,ds=wait_decl(('let t0 = tsc()',try_line,'let late = mm_exit_late(t0)',panic_line),measured);assert not judge(fs,ds)[1]
    fs,ds=wait_decl(('let until = tsc() + MM_EXIT_BOUND',try_line,'let late = tsc() > until',panic_line),());w=judge(fs,ds)[1]
    assert len(w)==1 and 'nominal rate' in w[0],'a deadline in cycles at 4 GHz'
    fs,ds=wait_decl(('let until = tsc() + MM_EXIT_BOUND',try_line,'let late = tsc() > until || cycles_ns(0) > 0',panic_line),measured[1:])
    assert any('nominal rate' in w for w in judge(fs,ds)[1]),'the measured rate read beside a cycle deadline'
    fs,ds=wait_decl(('let t0 = tsc()',try_line,'let late = mm_exit_late(t0)','if late { return (MM_EXIT_LAST, 0, 0) }'),measured)
    assert any('no named panic' in w for w in judge(fs,ds)[1]),'the bound without its panic'
    print('PASS MM-CONTEXT-SELFTEST: closed keys, stale/new contexts, changed direct/transitive effects, locked restartable class')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    path=root/'notes/mm-contexts.json'
    decl=json.loads(path.read_text()) if path.exists() else {}
    found,why=judge(lib['functions'](root),decl)
    if why:
        print('FAIL MM-CENSUS-(f): '+ '; '.join(why));sys.exit(1)
    b=[k for k,v in decl.items() if v['class']=='b']
    print(f'PASS MM-CENSUS-(f): {len(found)} closed acquisition/access contexts; {len(b)} nested-or-locked residual contexts')
