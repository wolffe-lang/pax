#!/usr/bin/env python3
"""Private stack shape and page-bounded argument copies, without boot claims.

pax#718: the strings begin at the context's ARG_START (a `#!` chain puts its interpreters, arguments and the script's
path in front of the caller's strings), and the pointer table is written from an assembly scan of each staged string
(`execctx.arg_strlen`, a page's part at a time), never a call a byte (#650's `execctx.arg_byte` loop: 96 cycles a byte
in all, card T0c). The stack boundaries are derived from execve's measured limit at PAX's 1 MiB stack: the strings
with their NULs, eight bytes a pointer (the caller's count) and the filename with its NUL charge at most 262,144."""
import pathlib,re,runpy,sys
NAMES=('fresh_exec','map_stack_exec','kva_exec','copy_args_exec','ptrs_exec','build_stack_exec','patch_stack_credentials','drop_exec_root')
AUX=('PHDR','PHENT','PHNUM','PAGESZ','BASE','FLAGS','ENTRY','UID','EUID','GID','EGID','CLKTCK','SECURE','RANDOM','EXECFN','NULL')
CREDENTIALS=[('7','RUID'),('8','EUID'),('9','RGID'),('10','EGID'),('12','SECURE')]
REQUIRED={'copy_args_exec':('execctx.arg_address(ctx,source+k)','PAGE-(va+k)%PAGE','PAGE-(source+k)%PAGE','bytes-k','tlb.answer()'),
 'ptrs_exec':('strings+offset','execctx.arg_strlen(ctx,source+offset','poke64_exec(ctx,at,0)'),
 'build_stack_exec':('execctx.get(ctx,execctx.ARG_START)','ptrs_exec(ctx,sp+8,strings,start,argc)','ptrs_exec(ctx,after_argv,env_at,ae,envc)',
   'copy_args_exec(ctx,strings,start,ae-start)','copy_args_exec(ctx,path_at,execctx.PATH_AT,pl+1)','execctx.RANDOM0','execctx.RANDOM1'),
 'drop_exec_root':('execctx.require_space(ctx,root)','execctx.retire_root(ctx)','paging.free_user_private(owned,ctx)')}
PER_BYTE='execctx.arg_byte('
LIMIT=262144  # a quarter of PAX's 1 MiB stack
CHAIN_POINTERS=10  # a #! chain's pointers the charge does not count (the caller's count is charged): two a script, five scripts

def judge(b):
 if any(name not in b for name in NAMES):return ['missing private stack helpers']
 why=[]
 for name,marks in REQUIRED.items():
  text=re.sub(r'\s+','',b[name])
  if any(mark not in text for mark in marks):why.append('missing private or bounded operation in '+name)
 if any(PER_BYTE in b[name] for name in NAMES):why.append('a staged byte read a call')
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
 bad=dict(b);bad['ptrs_exec']+='\nwhile execctx.arg_byte(ctx, source + offset) != 0 { offset += 1 }';assert judge(bad)  # #650's loop
 top=0x7ffffffff000
 most_ptrs=(LIMIT-2)//9  # one-byte strings ("" with its NUL) and a one-byte filename: the most pointers there can be
 cases=((0,0,0,0),(1,0,2,1),(0,1,2,4095),(most_ptrs+CHAIN_POINTERS,0,most_ptrs,1),(1,0,LIMIT-8-4096,4095),
        (1+CHAIN_POINTERS,0,LIMIT-8-4096,4095))
 for argc,envc,nbytes,pl in cases:
  strings=top-8-nbytes-pl-1;rnd=(strings-16)&~15;words=1+argc+1+envc+1+32;sp=(rnd-words*8)&~15;aux=sp+8*(argc+envc+3)
  assert sp%16==0 and rnd%16==0 and aux+16*16<=rnd and sp>=top-256*4096,(argc,envc,nbytes,pl)
 print('PASS MEM-EXEC-STACK-SELFTEST: missing helpers, every required operation, a byte read a call, aux order and credential offset negatives; six stack boundaries at the measured limit')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')));fns=lib['functions'](pathlib.Path(sys.argv[1]));b={name:'\n'.join(c for _,c in fns[('process',name)][2]) for name in NAMES if ('process',name) in fns}
 why=judge(b);print(('FAIL' if why else 'PASS')+' MEM-EXEC-STACK: '+('; '.join(why) if why else 'private page-bounded bytes, a scanned pointer table, fixed aux shape and scalar credential patch'));sys.exit(1 if why else 0)
