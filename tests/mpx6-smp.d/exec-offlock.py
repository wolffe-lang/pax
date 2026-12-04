#!/usr/bin/env python3
"""Exec memory islands are explicit; filesystem and caller state stay locked."""
import copy,pathlib,re,runpy,sys

REQUIRED=('process.prepare_exec','process.build_exec','process.exec_memory','process.free_exec','process.free_exec_memory',
          'process.build_stack_exec','elf.snapshot_exec','elf.alloc_exec','elf.page_exec','elf.copy_exec','process.run_file')
MAIN_ORDER=('sched.mm_restart()','execctx.begin()','prepare_exec(ctx,','sched.mm_give(iw, isaved)',
 'build_exec(ctx, true)','execctx.same(ctx)','elf.copy_exec(ctx)','execctx.release(ctx, copied)',
 'sched.mm_restart()','execctx.same(ctx)','execctx.hold(ctx)','refresh_exec_credentials(ctx)',
 'patch_stack_credentials(ctx)','sched.exec_alone()','sched.exec_current(',
 'execctx.release(ctx, publishing)','sched.mm_give_self(ms)','sched.mm_give(mw, ms)',
 'execctx.finish(ctx, true)','files.exec_close(na)','reset_handlers(na)')

MEMORY_ROOTS=(('process','exec_memory'),('process','free_exec_memory'),('process','build_stack_exec'),('elf','alloc_exec'),('elf','page_exec'))
FORBIDDEN={'tree','files','procfs','cred','sched','random','heap','log'}
CALL=re.compile(r'(?<![\w.])(?:(\w+)\.)?(\w+)\(')

def memory_closure(fns):
    why=[]
    for root in MEMORY_ROOTS:
        todo=[(root,['.'.join(root)])];seen=set()
        while todo:
            key,path=todo.pop()
            if key in seen or key not in fns:continue
            seen.add(key);text='\n'.join(c for _,c in fns[key][2]);text=text[text.find('{')+1:]
            for m in CALL.finditer(text):
                target=(m[1] or key[0],m[2]);next_path=path+['.'.join(target)]
                if target[0]=='panic':continue  # fatal invariant path, not ordinary memory work
                if target[0] in FORBIDDEN or (target[0]=='klock' and target[1] in ('enter','take_after_call','give_for_call','leave','unwind','boot')):
                    why.append(' -> '.join(next_path))
                elif target in fns:todo.append((target,next_path))
    return why

def judge(b):
    if any(k not in b for k in REQUIRED):return ['missing split exec phases']
    why=[]
    for name,work in (('process.build_exec','exec_memory(ctx)'),('process.free_exec','free_exec_memory(ctx)')):
        text=b[name];at=0
        for marker in ('execctx.hold(ctx)','klock.give_for_call()',work,'execctx.release(ctx, saved)','klock.take_after_call()','sched.ambient_resume()'):
            found=text.find(marker,at)
            if found<0:
                why.append('bad word/kernel phase order '+name);break
            at=found+len(marker)
    at=0
    for marker in MAIN_ORDER:
        found=b['process.run_file'].find(marker,at)
        if found<0:
            why.append('changed caller acquisition/publication order');break
        at=found+len(marker)
    if b['process.run_file'].count('sched.mm_restart()')!=2 or b['process.run_file'].count('execctx.same(ctx)')!=2:
        why.append('missing original caller revalidation')
    if 'else if mw != 0' not in b['process.run_file']:why.append('vfork parent word release changed')
    if 'build_exec(ctx, true)' not in b['process.run_file']:why.append('main exec memory phase left locked')
    if any(x in b['process.run_file'] for x in ('argbuf()','pax_argbuf')):why.append('global argument pointer escaped locked preparation')
    for name in ('process.exec_memory','process.free_exec_memory','process.build_stack_exec','elf.alloc_exec','elf.page_exec'):
        if any(x in b[name] for x in ('tree.','files.','procfs.','cred.','sched.','random_word(','argbuf()','klock.take','klock.give')):
            why.append('non-memory work in '+name)
    if 'klock.held_here()' not in b['elf.snapshot_exec'] or 'klock.held_here()' not in b['elf.copy_exec']:why.append('file/aux reads lack locked phase')
    if 'execctx.capture_args(' not in b['process.prepare_exec']:why.append('arguments never captured privately')
    return why

def selftest():
    b={name:'' for name in REQUIRED}
    for name,work in (('process.build_exec','exec_memory(ctx)'),('process.free_exec','free_exec_memory(ctx)')):
        b[name]='\n'.join(('execctx.hold(ctx)','klock.give_for_call()',work,'execctx.release(ctx, saved)','klock.take_after_call()','sched.ambient_resume()'))
    b['process.run_file']='\n'.join(MAIN_ORDER)+'\nelse if mw != 0';b['process.prepare_exec']='execctx.capture_args(ctx,src,ee,pl)'
    b['elf.snapshot_exec']=b['elf.copy_exec']='klock.held_here()'
    assert not judge(b);assert judge({})
    for name,old,new in (('process.build_exec','execctx.release(ctx, saved)','nothing()'),
       ('process.run_file','build_exec(ctx, true)','build_exec(ctx, false)'),
       ('process.prepare_exec','execctx.capture_args(','argbuf('),
       ('elf.copy_exec','klock.held_here()','false')):
        bad=copy.deepcopy(b);bad[name]=bad[name].replace(old,new,1);assert judge(bad)
    for marker in MAIN_ORDER+('else if mw != 0',):
        bad=dict(b);bad['process.run_file']=bad['process.run_file'].replace(marker,'missing',1);assert judge(bad),marker
    for name in ('process.exec_memory','process.free_exec_memory','process.build_stack_exec','elf.alloc_exec','elf.page_exec'):
        bad=copy.deepcopy(b);bad[name]='tree.span(file,0,1)';assert judge(bad)
    fn={('process','exec_memory'):('kernel/process/process.lu',1,[(1,'fn exec_memory() {'),(2,'helper()'),(3,'}')]),
        ('process','helper'):('kernel/process/process.lu',4,[(4,'fn helper() {'),(5,'tree.span(file,0,1)'),(6,'}')])}
    assert memory_closure(fn)
    fn[('process','helper')][2][1]=(5,'frames.alloc()')
    assert not memory_closure(fn)
    print('PASS MM-EXEC-OFFLOCK-SELFTEST: synthetic green, missing phases, nine negative controls and transitive file reach')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    fns=lib['functions'](pathlib.Path(sys.argv[1]))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in fns.items()}
    why=judge(b)+memory_closure(fns);print(('FAIL' if why else 'PASS')+' MM-EXEC-OFFLOCK: '+('; '.join(why) if why else 'private staged arguments, explicit memory-only islands and locked file/aux phases'))
    sys.exit(1 if why else 0)
