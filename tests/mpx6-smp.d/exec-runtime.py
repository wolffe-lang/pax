#!/usr/bin/env python3
"""Strict exec-island guest evidence; fixtures are not kernel executions.

pax#718: an exec takes only the private frames its bytes need, the filename's and one for each 4 KiB of strings: two
for an ordinary case's exec (its strings are under 4 KiB), four for the pair, two for the death. The alloc case's
refused exec carries a 69,999-byte string (nineteen frames), so each of its seventeen rounds refuses an allocation the
exec takes, after the i taken before it: 0 + 1 + ... + 16 = 136 taken and given back. At #650's seventeen fixed frames
every exec took 17 (the alloc case's vector, over #650's 64 KiB, is refused E2BIG before any frame)."""
import pathlib,re,sys
ROWS=('MEM-EXEC-SIGNATURE','MEM-EXEC-OVERLAP','MEM-EXEC-DEATH','MEM-EXEC-ARG-FAIL','MEM-EXEC-SPACE','MM-EXEC-OFFLOCK')
BUILD=re.compile(r'^execbuild checks (\d+) off (\d+) bad (\d+) allocated (\d+) freed (\d+) active (\d+)$',re.M)
CONTROL=re.compile(r'^execprobe pair (\d+) death (\d+) released (\d+) failed (\d+) timeouts (\d+)$',re.M)

def evaluate(text,cpus):
 out={name:[] for name in ROWS};cases=('ordinary-a','ordinary-b','alloc') if cpus==1 else ('ordinary-a','ordinary-b','pair','death','alloc');snapshots={}
 def bad(row,why):out[row].append(why)
 for case in cases:
  for phase in ('before','after'):
   tag=case+'-'+phase;begin='SMP-EXEC-PROC '+tag+' begin';end='SMP-EXEC-PROC '+tag+' end'
   m=re.search(r'^'+re.escape(begin)+r'\n(.*?)^'+re.escape(end)+r'$',text,re.M|re.S)
   if text.splitlines().count(begin)!=1 or text.splitlines().count(end)!=1 or not m:
    bad('MEM-EXEC-SPACE','missing/duplicate snapshot '+tag);continue
   builds=BUILD.findall(m[1]);controls=CONTROL.findall(m[1])
   if len(builds)!=1 or len(controls)!=1:bad('MEM-EXEC-SPACE','missing/duplicate counters '+tag);continue
   b=list(map(int,builds[0]));c=list(map(int,controls[0]));snapshots[(case,phase)]=(b,c)
   if b[2]!=0 or b[5]!=0 or b[3]!=b[4] or c[4]!=0:bad('MEM-EXEC-SPACE','bad ownership, active context, argument leak or forcing timeout at '+tag)
  if (case,'before') not in snapshots or (case,'after') not in snapshots:continue
  before,initial=snapshots[(case,'before')];after,control=snapshots[(case,'after')]
  if initial!=[0]*5:bad('MEM-EXEC-SPACE','forcing evidence was not reset at '+case+' begin')
  if case=='pair' and initial[0]!=0:bad('MEM-EXEC-OVERLAP','stale entered bits before pair')
  if case=='death' and initial[1:3]!=[0,0]:bad('MEM-EXEC-DEATH','stale death bits before case')
  if case=='alloc' and initial[3]!=0:bad('MEM-EXEC-ARG-FAIL','stale allocation failure mask')
  if any(after[i]<before[i] for i in range(5)):bad('MEM-EXEC-SPACE','counters decreased in '+case)
  expected={'ordinary-a':2,'ordinary-b':2,'pair':4,'death':2,'alloc':136}[case]
  if after[3]-before[3]!=expected or after[4]-before[4]!=expected:bad('MEM-EXEC-SPACE','wrong exact private argument lifetime in '+case)
  if after[0]<=before[0]:bad('MEM-EXEC-SPACE','no ownership checks in '+case)
  if case in ('ordinary-a','ordinary-b','pair','death') and after[1]<=before[1]:bad('MM-EXEC-OFFLOCK','no actual off-lock PTE work in '+case)
  if case=='alloc' and after[1]!=before[1]:bad('MEM-EXEC-ARG-FAIL','failed captures reached PTE construction')
  # A waits at its island entry, bounded, until B's entry bit; B waits in its island until the parent's release, which the
  # kernel grants only with entered 3 and one active context. No timeout in the case: A saw B inside B's island while A
  # was still in its own, before A built its stack from its private bytes.
  if case=='pair' and (control[:4]!=[3,0,1,0] or control[4]!=initial[4]):bad('MEM-EXEC-OVERLAP','builders did not overlap inside their islands (want entered 3, released 1, no timeout or refused mark in the case)')
  if case=='death' and (control[:4]!=[0,1,1,0] or control[4]!=initial[4]):bad('MEM-EXEC-DEATH','kill not witnessed inside the island (want entered, released, no timeout or refused mark in the case)')
  if case=='alloc' and control[3]!=(1<<17)-1:bad('MEM-EXEC-ARG-FAIL','not all allocation failures fired')
 for case,row in (('ordinary-a','MEM-EXEC-SIGNATURE'),('ordinary-b','MEM-EXEC-SIGNATURE'),('pair','MEM-EXEC-OVERLAP'),('death','MEM-EXEC-DEATH')):
  if cpus==1 and case in ('pair','death'):
   if text.splitlines().count('SMP-EXEC '+case+' not-asked cpus 1')!=1:bad(row,'missing honest one-CPU not-asked marker')
   else:out[row]=None
   continue
  if text.splitlines().count('SMP-EXEC '+case+' begin')!=1 or len(re.findall(r'^SMP-EXEC '+case+r' done ',text,re.M))!=1:
   bad(row,'missing/duplicate case boundary '+case)
  block=re.search(r'^SMP-EXEC '+case+r' begin\n(.*?)^SMP-EXEC '+case+r' done pid (\d+) status (0x[0-9a-f]+) quiet (\d+)$',text,re.M|re.S)
  if not block or int(block[2])==0 or block[4]!='1':bad(row,'missing successful wait/quiescence in '+case);continue
  status=int(block[3],16);signatures=re.findall(r'^SMP-EXEC-SIG tag ([AB]) ok (\d+)$',block[1],re.M)
  if case.startswith('ordinary-') and (status!=(70+(case=='ordinary-b'))<<8 or signatures!=[(case[-1].upper(),'1')]):bad(row,'ordinary immutable target signature or status differs')
  if case=='pair' and (signatures!=[('A','1')] or status!=70<<8):bad(row,'early target A did not win with its own immutable argv/env/aux signature')
  if case=='pair' and re.findall(r'^SMP-EXEC pair gate entered (\d+) active (\d+) release (\d+)$',block[1],re.M)!=[('3','1','1')]:bad(row,'parent did not hold later builder until early publication')
  if case=='death' and (status!=9 or signatures):bad(row,'killed island published a user target or wrong wait status')
  frames=re.findall(r'^SMP-EXEC '+case+r' frames free-before (\d+) free-after (\d+) free-late (\d+)$',text,re.M)
  if len(frames)!=1 or abs(int(frames[0][0])-int(frames[0][2]))>64:bad('MEM-EXEC-SPACE','settled frames not back within 64 kB in '+case)
 rounds=re.findall(r'^SMP-EXEC alloc index (\d+) ret (-?\d+) canary (\d+)$',text,re.M)
 if rounds!=[(str(i),'-12','1') for i in range(17)]:bad('MEM-EXEC-ARG-FAIL','allocation refusal order, errno or caller canary differs')
 done=re.findall(r'^SMP-EXEC alloc done rounds (\d+) good (\d+) quiet (\d+) free-before (\d+) free-after (\d+)$',text,re.M)
 if len(done)!=1 or done[0][:3]!=('17','17','1') or done[0][3]!=done[0][4]:bad('MEM-EXEC-ARG-FAIL','missing exact quiescent frame/canary completion')
 if not re.search(r'^SMP-EXEC done$',text,re.M):bad('MEM-EXEC-SPACE','probe did not complete')
 if re.search(r'^PANIC |^FAIL ',text,re.M):bad('MEM-EXEC-SPACE','panic/failure in transcript')
 if len(snapshots)!=2*len(cases):bad('MM-EXEC-OFFLOCK','requested off-lock evidence is incomplete')
 return out

def fixture(cpus):
 lines=[];b=[100,50,0,2,2,0]
 def snap(case,phase,c):
  lines.extend(['SMP-EXEC-PROC '+case+'-'+phase+' begin',f'execbuild checks {b[0]} off {b[1]} bad {b[2]} allocated {b[3]} freed {b[4]} active {b[5]}',f'execprobe pair {c[0]} death {c[1]} released {c[2]} failed {c[3]} timeouts {c[4]}','SMP-EXEC-PROC '+case+'-'+phase+' end'])
 for case in ('ordinary-a','ordinary-b','pair','death','alloc'):
  if cpus==1 and case in ('pair','death'):lines.append('SMP-EXEC '+case+' not-asked cpus 1');continue
  lines.append('SMP-EXEC '+case+' begin');snap(case,'before',[0]*5);delta={'ordinary-a':2,'ordinary-b':2,'pair':4,'death':2,'alloc':136}[case];b[0]+=100;b[1]+=0 if case=='alloc' else 512;b[3]+=delta;b[4]+=delta
  if case=='alloc':
   lines.extend('SMP-EXEC alloc index '+str(i)+' ret -12 canary 1' for i in range(17));snap(case,'after',[0,0,0,131071,0]);lines.append('SMP-EXEC alloc done rounds 17 good 17 quiet 1 free-before 100000 free-after 100000')
  else:
   if case!='death':lines.append('SMP-EXEC-SIG tag '+('B' if case=='ordinary-b' else 'A')+' ok 1')
   if case=='pair':lines.append('SMP-EXEC pair gate entered 3 active 1 release 1')
   snap(case,'after',[3 if case=='pair' else 0,1 if case=='death' else 0,1 if case in ('death','pair') else 0,0,0]);lines.append('SMP-EXEC '+case+' done pid 42 status '+('0x9' if case=='death' else '0x4700' if case=='ordinary-b' else '0x4600')+' quiet 1')
   lines.append('SMP-EXEC '+case+' frames free-before 506588 free-after 506588 free-late 506588')
 lines.append('SMP-EXEC done');return '\n'.join(lines)+'\n'

def selftest():
 for cpus in (1,2,16):assert not any(evaluate(fixture(cpus),cpus).values())
 good=fixture(2)
 start=good.index('SMP-EXEC pair begin');end=good.index('SMP-EXEC death begin');pair_b=good[:start]+good[start:end].replace('tag A ok 1','tag B ok 1').replace('status 0x4600','status 0x4700')+good[end:]
 assert evaluate(pair_b,2)['MEM-EXEC-OVERLAP']
 for old,new,row in [('execprobe pair 3','execprobe pair 1','MEM-EXEC-OVERLAP'),('tag A ok 1','tag B ok 1','MEM-EXEC-SIGNATURE'),('alloc index 16 ret -12','alloc index 16 ret 0','MEM-EXEC-ARG-FAIL'),('failed 131071','failed 65535','MEM-EXEC-ARG-FAIL'),('free-after 100000','free-after 99999','MEM-EXEC-ARG-FAIL'),('death done pid 42 status 0x9','death done pid 42 status 0x4600','MEM-EXEC-DEATH'),('bad 0','bad 1','MEM-EXEC-SPACE'),('active 0','active 1','MEM-EXEC-SPACE'),('timeouts 0','timeouts 1','MEM-EXEC-SPACE'),('off 562','off 50','MM-EXEC-OFFLOCK'),('allocated 4 freed 4','allocated 3 freed 3','MEM-EXEC-SPACE')]:assert evaluate(good.replace(old,new,1),2)[row],(old,row)
 assert evaluate(good.replace('SMP-EXEC-PROC pair-after end','missing'),2)['MM-EXEC-OFFLOCK']
 # The overlap and the death are proved by their own case's bounded waits: a timeout or refused mark there is red in
 # that row, not only in MEM-EXEC-SPACE (A saw B inside B's island while A was still paused in its own).
 # Settled frames: the late reading within 64 kB (16 pages) of the begin's; a 16 kB shortfall passes.
 short=good.replace('SMP-EXEC pair frames free-before 506588 free-after 506588 free-late 506588','SMP-EXEC pair frames free-before 506588 free-after 506572 free-late 506572',1)
 assert not any(evaluate(short,2).values())
 for old,new in [('SMP-EXEC pair frames free-before 506588 free-after 506588 free-late 506588','SMP-EXEC pair frames free-before 506588 free-after 506520 free-late 506520'),('SMP-EXEC death frames free-before 506588 free-after 506588 free-late 506588\n','')]:assert evaluate(good.replace(old,new,1),2)['MEM-EXEC-SPACE'],old
 # The timeout word is cumulative over the boot: a pair's timeout carried into the death case's readings is the
 # pair's red and MEM-EXEC-SPACE's (not reset), never the death row's own.
 carried=good.replace('execprobe pair 3 death 0 released 1 failed 0 timeouts 0','execprobe pair 3 death 0 released 1 failed 0 timeouts 1',1)
 start=carried.index('SMP-EXEC death begin');carried=carried[:start]+carried[start:].replace('failed 0 timeouts 0','failed 0 timeouts 1')
 r=evaluate(carried,2);assert r['MEM-EXEC-OVERLAP'] and r['MEM-EXEC-SPACE'] and not r['MEM-EXEC-DEATH'],r
 for old,new,row in [('execprobe pair 3 death 0 released 1 failed 0 timeouts 0','execprobe pair 3 death 0 released 1 failed 0 timeouts 1','MEM-EXEC-OVERLAP'),('execprobe pair 0 death 1 released 1 failed 0 timeouts 0','execprobe pair 0 death 1 released 1 failed 0 timeouts 1','MEM-EXEC-DEATH')]:assert evaluate(good.replace(old,new,1),2)[row],(old,row)
 assert any(evaluate('',2).values())
 print('PASS EXEC-RUNTIME-SELFTEST: 1/2/16 synthetic positives, missing evidence, a 16 kB settled shortfall, a carried timeout and seventeen targeted negative controls; not a guest run')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 if len(sys.argv)==3 and sys.argv[1]=='--fixture':print(fixture(int(sys.argv[2])),end='');sys.exit(0)
 out=evaluate(pathlib.Path(sys.argv[1]).read_text(),int(sys.argv[2]));bad=False
 for name,why in out.items():
  print(('NOT-ASKED' if why is None else 'FAIL' if why else 'PASS')+' '+name+': '+('; '.join(why) if why else 'one CPU: no concurrency claim' if why is None else 'requested exact exec evidence'));bad|=bool(why)
 sys.exit(int(bad))
