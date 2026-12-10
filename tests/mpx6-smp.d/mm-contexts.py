#!/usr/bin/env python3
"""Closed classification of checked-access and mm acquisition contexts."""
import hashlib,json,pathlib,re,runpy,sys

ACQUIRE=re.compile(r'(?<![\w.])(?:(?:sched\.)?mm_(?:take(?:_end|_live|_last|_entry|_restart)?|try(?:_at)?|restart)\(|tlb\.lock\(|execctx\.(?:hold|require_space|require_word|require_island)\()')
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
        if d.get('class')=='a':
            mod,name=key.split('.')
            code='\n'.join(c for _,c in fns[(mod,name)][2][1:])
            # Existing memory-entry policy is retained, including its bounded
            # fallback. New classes need a separately reviewed pre-effect proof.
            if key=='user.mem_call':
                if not ('mm_take_entry(nr)' in code and 'vm.' in code and code.index('mm_take_entry(nr)') < code.index('vm.')):
                    why.append('changed memory entry/effect order '+key)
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

def redigest(text,found,why):
    """pax#722: the table's text with the sha256 of every declared context whose fingerprint changed replaced, and the
    keys replaced; (None, reasons) when anything but a changed digest is wrong (a new, gone or reclassified context
    needs a review, not a digest). Class, boundary and every other byte stay as they are."""
    other=[w for w in why if not w.startswith('changed effect boundary ')]
    if other:return None,other
    decl=json.loads(text);keys=sorted(k for k in found if decl[k].get('sha256')!=found[k]['sha256'])
    for k in keys:
        pat=re.compile(r'(\n  '+re.escape(json.dumps(k))+r': \{[^}]*"sha256": ")'+decl[k]['sha256']+'"')
        text,n=pat.subn(lambda m:m.group(1)+found[k]['sha256']+'"',text)
        if n!=1:return None,[f'{k}: its digest found {n} times']
    return text,keys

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
    fs,ds=mask_decl(mask);fs2,_=mask_decl(mask+'\nsched.counted()');tab=json.dumps(ds,indent=2,sort_keys=True)+'\n'
    found2,why2=judge(fs2,ds);new,keys=redigest(tab,found2,why2)
    assert keys==['signal.sigprocmask'] and not judge(fs2,json.loads(new))[1] and new.count('\n')==tab.count('\n')
    assert json.loads(new)['signal.sigprocmask']['boundary']==ds['signal.sigprocmask']['boundary']
    assert redigest(tab,{},['stale declaration signal.sigprocmask'])[0] is None
    print('PASS MM-CONTEXT-SELFTEST: closed keys, stale/new contexts, changed direct/transitive effects, locked restartable class, digest-only rewrite')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    if sys.argv[1:2]==['--redigest']:
        # pax#722: after an edit that moves no effect boundary (a plain counter add in a function many contexts reach),
        # rewrite only the changed digests; anything else wrong refuses, and nothing is written.
        root=pathlib.Path(sys.argv[2]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
        path=root/'notes/mm-contexts.json';text=path.read_text()
        found,why=judge(lib['functions'](root),json.loads(text));new,keys=redigest(text,found,why)
        if new is None:print('REFUSED MM-CENSUS-(f) redigest: '+'; '.join(keys[:6]));sys.exit(1)
        path.write_text(new);print('\n'.join(keys));print(f'REDIGEST {len(keys)} context digests rewritten');sys.exit(0)
    root=pathlib.Path(sys.argv[1]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    path=root/'notes/mm-contexts.json'
    decl=json.loads(path.read_text()) if path.exists() else {}
    found,why=judge(lib['functions'](root),decl)
    if why:
        print('FAIL MM-CENSUS-(f): '+ '; '.join(why));sys.exit(1)
    b=[k for k,v in decl.items() if v['class']=='b']
    print(f'PASS MM-CENSUS-(f): {len(found)} closed acquisition/access contexts; {len(b)} nested-or-locked residual contexts')
