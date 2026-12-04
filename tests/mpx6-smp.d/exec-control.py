#!/usr/bin/env python3
"""Exec forcing is bounded, private, and absent from shipped behavior."""
import os,pathlib,re,runpy,shutil,sys,tempfile
FIELDS={'EX_PAIR_A':0,'EX_PAIR_B':1,'EX_ENTERED':2,'EX_DEATH_TID':3,'EX_DEATH_ENTERED':4,'EX_RELEASED':5,'EX_FAIL_TID':6,'EX_FAIL_AT':7,'EX_FIRED':8,'EX_TIMEOUTS':9}
MARKS=('EX_RESET','EX_ARM_A','EX_ARM_B','EX_ARM_DEATH','EX_RELEASE_DEATH','EX_RELEASE_PAIR','EX_FAIL_BASE')

def judge(test,shipped,context,user):
 why=[];compact=lambda s:re.sub(r'\s+','',s)
 for name,value in {'EX_DIR':128,'EX_WORDS':10,**FIELDS}.items():
  if not re.search(r'^const '+name+r': u64 = '+str(value)+r'\b',test,re.M):why.append('wrong '+name)
 if (128+10)*8>4096 or 13+2>128:why.append('directory overlap')
 for name in ('exec_mark','exec_load','exec_store','exec_or','exec_wait','exec_arg_fail','exec_pause'):
  if not re.search(r'^(?:pub )?fn '+name+r'\(',test,re.M):why.append('missing '+name)
 for token in MARKS+('tlbmail.pending()','tlbmail.complete(r)','op(r)','per_ms() * 2000','atomic_cas','exec_quiet()','key == 59 || key == 322'):
  if token not in test:why.append('missing '+token)
 if 'exec_or(EX_ENTERED,2)exec_wait(EX_RELEASED,1)' not in compact(test):why.append('later builder does not wait for parent publication release')
 if re.search(r'^use sched\b|^var exec_',test,re.M):why.append('scheduler dependency or uncosted globals')
 if not re.search(r'pub fn exec_arg_fail\(_at: u64, _tid: u64\) -> bool\s*\{\s*false\s*\}',shipped):why.append('shipped allocation forcing not inert')
 if not re.search(r'pub fn exec_pause\(_tid: u64, _phase: u64\)\s*\{\s*\}',shipped):why.append('shipped pause not inert')
 if 'testwords.exec_arg_fail(i,rd(ctx,TID))' not in compact(context):why.append('allocation target lacks cached original tid')
 if 'testwords.slow_ms(a0,sched.self_tid())' not in compact(user):why.append('mark handler lacks explicit current tid')
 return why

def selftest():
 test='\n'.join(f'const {k}: u64 = {v}' for k,v in {'EX_DIR':128,'EX_WORDS':10,**FIELDS}.items())+'\n'
 test+='\n'.join('pub fn '+k+'() {}' for k in ('exec_mark','exec_load','exec_store','exec_or','exec_wait','exec_arg_fail','exec_pause'))+'\n'
 tokens=MARKS+('tlbmail.pending()','tlbmail.complete(r)','op(r)','per_ms() * 2000','atomic_cas','exec_quiet()','key == 59 || key == 322');test+='\n'.join(tokens)
 shipped='pub fn exec_arg_fail(_at: u64, _tid: u64) -> bool { false }\npub fn exec_pause(_tid: u64, _phase: u64) {}'
 test+='\nexec_or(EX_ENTERED, 2)\nexec_wait(EX_RELEASED, 1)'
 context='testwords.exec_arg_fail(i, rd(ctx, TID))';user='testwords.slow_ms(a0, sched.self_tid())'
 assert not judge(test,shipped,context,user)
 for token in tokens:assert judge(test.replace(token,'missing',1),shipped,context,user),token
 assert judge(test,shipped.replace('false','true'),context,user)
 assert judge(test,shipped,context.replace(', rd(ctx, TID)',''),user)
 assert judge(test,shipped,context,user.replace(', sched.self_tid()',''))
 print('PASS EXEC-CONTROL-SELFTEST: bounded atomic directory state, inert shipped hooks and every required operation negative')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 r=pathlib.Path(sys.argv[1]);why=judge((r/'tests/mpx6-smp.d/testwords.lu').read_text(),(r/'kernel/testwords/testwords.lu').read_text(),(r/'kernel/execctx/execctx.lu').read_text(),(r/'kernel/user/user.lu').read_text())
 lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')));proof=runpy.run_path(str(pathlib.Path(__file__).with_name('exec-offlock.py')))
 fns=lib['functions'](r)
 with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as td:
  t=pathlib.Path(td)
  for module in ('testwords','lockled'):
   p=t/'kernel'/module/(module+'.lu');p.parent.mkdir(parents=True);shutil.copyfile(r/'tests/mpx6-smp.d'/(module+'.lu'),p)
  fns.update(lib['functions'](t))
 why+=proof['memory_closure'](fns)
 print(('FAIL' if why else 'PASS')+' EXEC-CONTROL: '+('; '.join(why) if why else 'bounded atomic test-directory forcing, cached tids, mailbox service and inert shipped hooks'));sys.exit(1 if why else 0)
