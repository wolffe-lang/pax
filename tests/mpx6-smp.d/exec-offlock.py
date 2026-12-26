#!/usr/bin/env python3
"""Exec memory islands are explicit; filesystem and caller state stay locked."""
import copy,pathlib,re,runpy,sys

REQUIRED=('process.prepare_exec','process.build_exec','process.exec_memory','process.free_exec','process.free_exec_memory',
          'process.build_stack_exec','elf.snapshot_exec','elf.alloc_exec','elf.page_exec','elf.copy_exec','process.run_file')
# pax#718: preparation copies the caller's strings straight into the context's private frames (copy_vector, then
# copy_string a frame's part at a time), never through the global staging buffer or a later capture of it.
STAGING=('argbuf()','pax_argbuf','capture_args(')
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
    if 'copy_vector(ctx,' not in b['process.prepare_exec'] or any(x in b.get(k,'') for k in ('process.prepare_exec','process.copy_vector','process.copy_string') for x in STAGING):
        why.append('arguments not copied straight into private frames')
    if 'staged(' not in b.get('process.copy_string','') or 'execctx.arg_frame(' not in b.get('process.staged','') or 'uaccess.string_in(' not in b.get('process.copy_string',''):
        why.append('strings not copied from the caller into private frames')
    return why

def selftest():
    b={name:'' for name in REQUIRED}
    for name,work in (('process.build_exec','exec_memory(ctx)'),('process.free_exec','free_exec_memory(ctx)')):
        b[name]='\n'.join(('execctx.hold(ctx)','klock.give_for_call()',work,'execctx.release(ctx, saved)','klock.take_after_call()','sched.ambient_resume()'))
    b['process.run_file']='\n'.join(MAIN_ORDER)+'\nelse if mw != 0';b['process.prepare_exec']='copy_vector(ctx, pml4, argv, execctx.STR_AT, limit, pl + 1)'
    b['process.staged']='let at = execctx.arg_frame(ctx, off, root)'
    b['process.copy_string']='let dst = staged(ctx, off + k)\nlet l = uaccess.string_in(pml4, p + k, dst, piece - 1)'
    b['elf.snapshot_exec']=b['elf.copy_exec']='klock.held_here()'
    assert not judge(b);assert judge({})
    for name,old,new in (('process.build_exec','execctx.release(ctx, saved)','nothing()'),
       ('process.run_file','build_exec(ctx, true)','build_exec(ctx, false)'),
       ('process.prepare_exec','copy_vector(ctx,','argbuf('),
       ('process.prepare_exec','copy_vector(ctx,','execctx.capture_args(ctx, av, ee, pl)\ncopy_vector(ctx,'),
       ('process.copy_string','staged(ctx, off + k)','argbuf() + off + k'),
       ('process.staged','execctx.arg_frame(ctx, off, root)','argbuf() + off'),
       ('process.copy_string','uaccess.string_in(','uaccess.copy_in('),
       ('elf.copy_exec','klock.held_here()','false')):
        bad=copy.deepcopy(b);bad[name]=bad[name].replace(old,new,1);assert judge(bad),(name,new)
    for marker in MAIN_ORDER+('else if mw != 0',):
        bad=dict(b);bad['process.run_file']=bad['process.run_file'].replace(marker,'missing',1);assert judge(bad),marker
    for name in ('process.exec_memory','process.free_exec_memory','process.build_stack_exec','elf.alloc_exec','elf.page_exec'):
        bad=copy.deepcopy(b);bad[name]='tree.span(file,0,1)';assert judge(bad)
    fn={('process','exec_memory'):('kernel/process/process.lu',1,[(1,'fn exec_memory() {'),(2,'helper()'),(3,'}')]),
        ('process','helper'):('kernel/process/process.lu',4,[(4,'fn helper() {'),(5,'tree.span(file,0,1)'),(6,'}')])}
    assert memory_closure(fn)
    fn[('process','helper')][2][1]=(5,'frames.alloc()')
    assert not memory_closure(fn)
    print('PASS MM-EXEC-OFFLOCK-SELFTEST: synthetic green, missing phases, the staging and private-copy negatives, every order marker and transitive file reach')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    fns=lib['functions'](pathlib.Path(sys.argv[1]))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in fns.items()}
    why=judge(b)+memory_closure(fns);print(('FAIL' if why else 'PASS')+' MM-EXEC-OFFLOCK: '+('; '.join(why) if why else 'arguments copied straight from the caller into private frames, explicit memory-only islands and locked file/aux phases'))
    sys.exit(1 if why else 0)
