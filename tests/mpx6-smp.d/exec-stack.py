#!/usr/bin/env python3
"""Private stack shape and page-bounded argument copies, without boot claims."""
import pathlib,re,runpy,sys
NAMES=('fresh_exec','map_stack_exec','kva_exec','copy_args_exec','ptrs_exec','build_stack_exec','patch_stack_credentials','drop_exec_root')
AUX=('PHDR','PHENT','PHNUM','PAGESZ','BASE','FLAGS','ENTRY','UID','EUID','GID','EGID','CLKTCK','SECURE','RANDOM','EXECFN','NULL')
CREDENTIALS=[('7','RUID'),('8','EUID'),('9','RGID'),('10','EGID'),('12','SECURE')]
REQUIRED={'copy_args_exec':('execctx.arg_address(ctx,source+k)','PAGE-(va+k)%PAGE','PAGE-(source+k)%PAGE','bytes-k','tlb.answer()'),
 'ptrs_exec':('strings+offset','source+offset','execctx.arg_byte(','poke64_exec(ctx,at,0)'),
 'build_stack_exec':('ptrs_exec(ctx,sp+8,strings,0,argc)','ptrs_exec(ctx,after_argv,env_at,ae,envc)',
   'copy_args_exec(ctx,path_at,execctx.PATH_AT,pl+1)','execctx.RANDOM0','execctx.RANDOM1'),
 'drop_exec_root':('execctx.require_space(ctx,root)','execctx.retire_root(ctx)','paging.free_user_private(owned,ctx)')}
def judge(b):
 if any(name not in b for name in NAMES):return ['missing private stack helpers']
 why=[]
 for name,marks in REQUIRED.items():
  text=re.sub(r'\s+','',b[name])
  if any(mark not in text for mark in marks):why.append('missing private or bounded operation in '+name)
 order=tuple(re.findall(r'aux_exec\(ctx,\s*at,\s*AT_(\w+),',b['build_stack_exec']))
 if order!=AUX:why.append('aux order changed')
 pairs=re.findall(r'aux\s*\+\s*(\d+)\s*\*\s*16\s*\+\s*8,\s*execctx.get\(ctx,\s*execctx\.(\w+)\)',b['patch_stack_credentials'])
 if pairs!=CREDENTIALS:why.append('credential patch no longer matches aux order')
 return why

def selftest():
 b={name:'' for name in NAMES}
 for name,marks in REQUIRED.items():b[name]='\n'.join(marks)
 b['build_stack_exec']+='\n'+'\n'.join('aux_exec(ctx,at,AT_'+name+',0)' for name in AUX)
 b['patch_stack_credentials']='\n'.join('poke64_exec(ctx, aux + '+i+' * 16 + 8, execctx.get(ctx, execctx.'+field+'))' for i,field in CREDENTIALS)
 assert not judge(b);assert judge({})
 for name,marks in REQUIRED.items():
  for mark in marks:
   bad=dict(b);bad[name]=bad[name].replace(mark,'missing',1);assert judge(bad),(name,mark)
 for name,old,new in (('build_stack_exec','AT_UID','AT_GID'),('patch_stack_credentials','7 * 16','8 * 16')):
  bad=dict(b);bad[name]=bad[name].replace(old,new,1);assert judge(bad)
 top=0x7ffffffff000
 for argc,envc,ee,pl in ((0,0,0,0),(1,0,2,1),(0,1,2,4095),(4096,4096,65536,4095),(4096,0,65536,0)):
  strings=top-8-ee-pl-1;rnd=(strings-16)&~15;words=1+argc+1+envc+1+32;sp=(rnd-words*8)&~15;aux=sp+8*(argc+envc+3)
  assert sp%16==0 and rnd%16==0 and aux+16*16<=rnd and sp>=top-256*4096
 print('PASS MEM-EXEC-STACK-SELFTEST: missing helpers, every required operation, aux order and credential offset negatives; five stack boundaries')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')));fns=lib['functions'](pathlib.Path(sys.argv[1]));b={name:'\n'.join(c for _,c in fns[('process',name)][2]) for name in NAMES if ('process',name) in fns}
 why=judge(b);print(('FAIL' if why else 'PASS')+' MEM-EXEC-STACK: '+('; '.join(why) if why else 'private page-bounded bytes, fixed aux shape and scalar credential patch')));sys.exit(1 if why else 0)
