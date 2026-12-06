#!/usr/bin/env python3
"""The owncall kind's evidence, read from a boot's serial for every call of tests/mpx6-smp.d/owncall.py's table;
fixtures do not execute guest code.

MEM-OWNCALL-COPY: sigprocmask's ordinary pointer/how/size checks; every call once unforced, and (at 4 processors and
more) once forced, with its result, its output and its effect exactly as asked. MM-OWNCALL-OFFLOCK: each call's forced
round waited off the kernel lock before its first effect, seen by its own key (the call's number + 1) inside the
marked gap while its output was untouched, with independent kernel service meanwhile, and the raw counters agree.
MEM-OWNCALL-ENDED: each call with an output, ended in place by its own group (a sibling's exit_group(5), status 0x500)
while it waits, was refused and never wrote. A kill from outside the group is acted on only at the return to user,
after the copy: that is the kernel's signal model, not a refusal, and is red here."""
import pathlib,re,runpy,sys
TABLE=runpy.run_path(str(pathlib.Path(__file__).with_name('owncall.py')))['TABLE']
ROWS=('MEM-OWNCALL-COPY','MM-OWNCALL-OFFLOCK','MEM-OWNCALL-ENDED')
CANARY='0x5105facebadc0001'

def counters(text,tag):
 m=re.findall(r'^SMP-OWNCALL-PROC '+re.escape(tag)+r' begin\n(.*?)^SMP-OWNCALL-PROC '+re.escape(tag)+r' end$',text,re.M|re.S)
 if len(m)!=1:return None
 r=re.findall(r'^mmrestart waits (\d+) refused (\d+) stale (\d+)$',m[0],re.M);k=re.findall(r'^mmrestart keys((?: \d+)*)$',m[0],re.M)
 return tuple(map(int,r[0]))+(tuple(int(x) for x in k[0].split()),) if len(r)==len(k)==1 else None

def raw(text,name,mode,key,printed):
 before,during,after=(counters(text,name+'-'+mode+'-'+p) for p in ('before','inwait','after'))
 if before is None or during is None or after is None:return 'missing/ambiguous raw restart evidence'
 delta=tuple(after[i]-before[i] for i in range(3))
 if key in before[3] or key not in during[3] or key in after[3] or min(delta)<0 or delta[0]<1 or delta[2]!=0 or (mode=='success' and delta[1]!=0) or (mode=='ended' and delta[1]<1):return 'raw wait/key/refusal state differs'
 if printed!=delta:return 'printed deltas do not match raw counters'
 return None

def evaluate(text,cpus,table=TABLE):
 out={name:[] for name in ROWS};lines=text.splitlines()
 if re.findall(r'^SMP-OWNCALL validation checks (\d+) good (\d+) restored (\d+)$',text,re.M)!=[('8','8','1')]:out['MEM-OWNCALL-COPY'].append('sigprocmask ordinary pointer/how/size/mask semantics or restoration failed')
 for r in table:
  if lines.count('SMP-OWNCALL '+r['name']+' plain ok 1')!=1:out['MEM-OWNCALL-COPY'].append(r['name']+': unforced result, output or effect')
 if cpus<4:
  if lines.count('SMP-OWNCALL forced not-asked cpus '+str(cpus))!=1:
   out['MM-OWNCALL-OFFLOCK'].append('missing honest small-CPU not-asked marker');out['MEM-OWNCALL-ENDED'].append('missing not-asked marker')
  else:out['MM-OWNCALL-OFFLOCK']=out['MEM-OWNCALL-ENDED']=None
 else:
  for r in table:
   name=r['name'];key=r['nr']+1
   s=re.findall(r'^SMP-OWNCALL '+re.escape(name)+r' success seen (\d+) before-copy (\d+) pulses (\d+) ret (-?\d+) ok (\d+) waits (\d+) refused (\d+) stale (\d+) status (0x[0-9a-f]+)$',text,re.M)
   if len(s)!=1:out['MM-OWNCALL-OFFLOCK'].append(name+': missing/duplicate forced round')
   else:
    seen,copy,pulses,ret,ok,waits,refused,stale,status=s[0]
    if ok!='1':out['MEM-OWNCALL-COPY'].append(name+': forced result, output or effect')
    if (seen,copy,refused,stale,status)!=('1','1','0','0','0x0') or int(pulses)<8 or int(waits)<1:out['MM-OWNCALL-OFFLOCK'].append(name+': no pre-effect off-klock wait seen by its key, or no independent kernel progress')
    why=raw(text,name,'success',key,(int(waits),int(refused),int(stale)))
    if why:out['MM-OWNCALL-OFFLOCK'].append(name+': '+why)
   if r['out']:
    d=re.findall(r'^SMP-OWNCALL '+re.escape(name)+r' ended seen (\d+) before-copy (\d+) returned (\d+) untouched (\d+) waits (\d+) refused (\d+) stale (\d+) status (0x[0-9a-f]+)$',text,re.M)
    if len(d)!=1:out['MEM-OWNCALL-ENDED'].append(name+': missing/duplicate ended-caller round')
    else:
     seen,copy,returned,untouched,waits,refused,stale,status=d[0]
     if (seen,copy,returned,untouched,stale,status)!=('1','1','0','1','0','0x500') or int(waits)<1 or int(refused)<1:out['MEM-OWNCALL-ENDED'].append(name+': caller ended in place by its group was not refused before output/effect, or resumed')
     why=raw(text,name,'ended',key,(int(waits),int(refused),int(stale)))
     if why:out['MEM-OWNCALL-ENDED'].append(name+': '+why)
 if lines.count('SMP-OWNCALL done')!=1:
  for k in ROWS:
   if out[k] is not None:out[k].append('probe did not complete exactly once')
 if re.search(r'^PANIC |^FAIL ',text,re.M):out['MEM-OWNCALL-COPY'].append('panic or probe failure')
 return out

def fixture(cpus,table=TABLE):
 t='SMP-OWNCALL validation checks 8 good 8 restored 1\n'+''.join('SMP-OWNCALL '+r['name']+' plain ok 1\n' for r in table)
 if cpus<4:return t+'SMP-OWNCALL forced not-asked cpus '+str(cpus)+'\nSMP-OWNCALL done\n'
 w=0;f=0
 for r in table:
  key=r['nr']+1
  for mode in (('success','ended') if r['out'] else ('success',)):
   for phase in ('before','inwait','after'):
    keys=' '+str(key) if phase=='inwait' else ''
    t+='SMP-OWNCALL-PROC '+r['name']+'-'+mode+'-'+phase+' begin\n'+f'mmrestart waits {w+(phase=="after")} refused {f+(mode=="ended" and phase=="after")} stale 0\nmmrestart keys{keys}\n'+'SMP-OWNCALL-PROC '+r['name']+'-'+mode+'-'+phase+' end\n'
   if mode=='success':t+='SMP-OWNCALL '+r['name']+' success seen 1 before-copy 1 pulses 8 ret 0 ok 1 waits 1 refused 0 stale 0 status 0x0\n'
   else:t+='SMP-OWNCALL '+r['name']+' ended seen 1 before-copy 1 returned 0 untouched 1 waits 1 refused 1 stale 0 status 0x500\n';f+=1
   w+=1
 return t+'SMP-OWNCALL done\n'

def selftest():
 n=0
 # the controls run over a table of their own, so they stay exact as the real table grows
 table=[dict(name='sigprocmask',nr=14,route='sigprocmask',out=True),dict(name='readlink',nr=89,route='owncall',out=True),dict(name='prctl-set-name',nr=157,route='owncall',out=False)]
 for c in (1,4,16):
  for tb in (TABLE,table):assert not any(evaluate(fixture(c,tb),c,tb).values()),(c,evaluate(fixture(c,tb),c,tb));n+=1
 t=fixture(4,table)
 for old,new,row in (('good 8','good 7',ROWS[0]),('readlink plain ok 1','readlink plain ok 0',ROWS[0]),
   ('readlink success seen 1','readlink success seen 0',ROWS[1]),('readlink success seen 1 before-copy 1','readlink success seen 1 before-copy 0',ROWS[1]),
   ('readlink success seen 1 before-copy 1 pulses 8','readlink success seen 1 before-copy 1 pulses 0',ROWS[1]),
   ('ret 0 ok 1 waits 1 refused 0 stale 0 status 0x0\nSMP-OWNCALL-PROC readlink-ended','ret 0 ok 0 waits 1 refused 0 stale 0 status 0x0\nSMP-OWNCALL-PROC readlink-ended',ROWS[0]),
   ('readlink ended seen 1 before-copy 1 returned 0','readlink ended seen 1 before-copy 1 returned 1',ROWS[2]),
   ('readlink ended seen 1 before-copy 1 returned 0 untouched 1','readlink ended seen 1 before-copy 1 returned 0 untouched 0',ROWS[2]),
   ('untouched 1 waits 1 refused 1 stale 0 status 0x500\nSMP-OWNCALL-PROC prctl','untouched 1 waits 1 refused 1 stale 0 status 0x9\nSMP-OWNCALL-PROC prctl',ROWS[2]),
   ('SMP-OWNCALL-PROC readlink-success-inwait begin\nmmrestart waits 2 refused 1 stale 0\nmmrestart keys 90','SMP-OWNCALL-PROC readlink-success-inwait begin\nmmrestart waits 2 refused 1 stale 0\nmmrestart keys 15',ROWS[1]),
   ('SMP-OWNCALL-PROC prctl-set-name-success-inwait end','missing',ROWS[1]),
   ('SMP-OWNCALL prctl-set-name success seen 1','SMP-OWNCALL prctl-set-name success seen 0',ROWS[1])):
  bad=t.replace(old,new,1);assert bad!=t,old;assert evaluate(bad,4,table)[row],old;n+=1
 # the native outside-kill round, as every forced boot of the sigmask kind printed it: the copy done, death at the return
 kill=t.replace('SMP-OWNCALL sigprocmask ended seen 1 before-copy 1 returned 0 untouched 1 waits 1 refused 1 stale 0 status 0x500','SMP-OWNCALL sigprocmask ended seen 1 before-copy 1 returned 0 untouched 0 waits 1 refused 0 stale 0 status 0x9')
 kill=kill.replace('SMP-OWNCALL-PROC sigprocmask-ended-after begin\nmmrestart waits 2 refused 1 stale 0','SMP-OWNCALL-PROC sigprocmask-ended-after begin\nmmrestart waits 2 refused 0 stale 0')
 assert kill!=t and {k for k,v in evaluate(kill,4,table).items() if v}=={ROWS[2]};n+=1
 assert not evaluate(fixture(4,table),4,table)['MM-OWNCALL-OFFLOCK'] and evaluate(fixture(4,table[:1]),4,table)['MM-OWNCALL-OFFLOCK'],'a table call never driven';n+=1
 assert evaluate('',4)[ROWS[0]];n+=1
 print('PASS OWNCALL-RUNTIME-SELFTEST: 1/4/16 positives for the table, every call unforced and forced, its own key inside the gap, raw counters, ended in place by its group; the native outside-kill round red; '+str(n)+' controls; no guest execution')
if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 out=evaluate(pathlib.Path(sys.argv[1]).read_text(),int(sys.argv[2]));bad=False
 for row,why in out.items():
  print(('NOT-ASKED' if why is None else 'FAIL' if why else 'PASS')+' '+row+': '+('; '.join(why) if why else 'every table call exact' if why is not None else 'no forced small-CPU claim'));bad|=bool(why)
 sys.exit(int(bad))
