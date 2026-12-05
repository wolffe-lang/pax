#!/usr/bin/env python3
"""Sigmask shared-mm contention evidence; fixtures do not execute guest code.
The ended caller is ended in place by its own group (a sibling's exit_group(5), status 0x500) while it waits off the
kernel lock, as MEM-RESTART ends its callers. A kill from outside the group is acted on only at the return to user, so
such a caller completes its copy first: that is the kernel's signal model, not a refusal, and is red here."""
import pathlib,re,sys
ROWS=('MEM-SIGMASK-COPY','MM-SIGMASK-OFFLOCK','MEM-SIGMASK-ENDED')
def counters(text,tag):
 m=re.findall(r'^SMP-SIGMASK-PROC '+re.escape(tag)+r' begin\n(.*?)^SMP-SIGMASK-PROC '+re.escape(tag)+r' end$',text,re.M|re.S)
 if len(m)!=1:return None
 r=re.findall(r'^mmrestart waits (\d+) refused (\d+) stale (\d+)$',m[0],re.M);a=re.findall(r'^mmsigmask waiting (\d+)$',m[0],re.M)
 return tuple(map(int,r[0]))+(int(a[0]),) if len(r)==len(a)==1 else None

def evaluate(text,cpus):
 out={name:[] for name in ROWS}
 checks=re.findall(r'^SMP-SIGMASK validation checks (\d+) good (\d+) restored (\d+)$',text,re.M)
 if checks!=[('8','8','1')]:out['MEM-SIGMASK-COPY'].append('ordinary pointer/how/size/mask semantics or restoration failed')
 if cpus<4:
  if text.splitlines().count('SMP-SIGMASK forced not-asked cpus '+str(cpus))!=1:
   out['MM-SIGMASK-OFFLOCK'].append('missing honest small-CPU not-asked marker');out['MEM-SIGMASK-ENDED'].append('missing not-asked marker')
  else:out['MM-SIGMASK-OFFLOCK']=out['MEM-SIGMASK-ENDED']=None
 else:
  s=re.findall(r'^SMP-SIGMASK success seen (\d+) before-copy (\d+) pulses (\d+) ret (-?\d+) old (0x[0-9a-f]+) mask (0x[0-9a-f]+) waits (\d+) refused (\d+) stale (\d+) status (0x[0-9a-f]+)$',text,re.M)
  if len(s)!=1:out['MM-SIGMASK-OFFLOCK'].append('missing/duplicate success round')
  else:
   seen,copy,pulses,ret,old,mask,waits,refused,stale,status=s[0]
   if (seen,copy,ret,old,mask,refused,stale,status)!=('1','1','0','0x0','0x200','0','0','0x0') or int(pulses)<8 or int(waits)<1:out['MM-SIGMASK-OFFLOCK'].append('no pre-effect off-klock wait, independent kernel progress, or exactly-once mask result')
  d=re.findall(r'^SMP-SIGMASK ended seen (\d+) before-copy (\d+) returned (\d+) old (0x[0-9a-f]+) waits (\d+) refused (\d+) stale (\d+) status (0x[0-9a-f]+)$',text,re.M)
  if len(d)!=1:out['MEM-SIGMASK-ENDED'].append('missing/duplicate ended-caller round')
  else:
   seen,copy,returned,old,waits,refused,stale,status=d[0]
   if (seen,copy,returned,old,stale,status)!=('1','1','0','0x5105facebadc0001','0','0x500') or int(waits)<1 or int(refused)<1:out['MEM-SIGMASK-ENDED'].append('caller ended in place by its group was not refused before output/effect, or resumed')
 if cpus>=4:
  for mode,row in (('success','MM-SIGMASK-OFFLOCK'),('ended','MEM-SIGMASK-ENDED')):
   before=counters(text,mode+'-before');during=counters(text,mode+'-inwait');after=counters(text,mode+'-after')
   if before is None or during is None or after is None:out[row].append('missing/ambiguous raw restart evidence');continue
   delta=tuple(after[i]-before[i] for i in range(3))
   if before[3]!=0 or during[3]<1 or after[3]!=0 or min(delta)<0 or delta[0]<1 or delta[2]!=0 or (mode=='success' and delta[1]!=0) or (mode=='ended' and delta[1]<1):out[row].append('raw wait/refusal/caller state differs')
   reported=re.findall(r'^SMP-SIGMASK '+mode+r' .* waits (\d+) refused (\d+) stale (\d+) status ',text,re.M)
   if len(reported)!=1 or tuple(map(int,reported[0]))!=delta:out[row].append('printed deltas do not match raw counters')
 if text.splitlines().count('SMP-SIGMASK done')!=1:
  for k in ROWS:
   if out[k] is not None:out[k].append('probe did not complete exactly once')
 if re.search(r'^PANIC |^FAIL ',text,re.M):out['MEM-SIGMASK-COPY'].append('panic or probe failure')
 return out

def fixture(cpus):
 t='SMP-SIGMASK validation checks 8 good 8 restored 1\n'
 if cpus<4:t+='SMP-SIGMASK forced not-asked cpus '+str(cpus)+'\n'
 else:t+='SMP-SIGMASK success seen 1 before-copy 1 pulses 8 ret 0 old 0x0 mask 0x200 waits 1 refused 0 stale 0 status 0x0\nSMP-SIGMASK ended seen 1 before-copy 1 returned 0 old 0x5105facebadc0001 waits 1 refused 1 stale 0 status 0x500\n'
 if cpus>=4:
  for mode,base in (('success',0),('ended',1)):
   for phase in ('before','inwait','after'):
    tag=mode+'-'+phase;w=base+(phase=='after');r=int(mode=='ended' and phase=='after');active=int(phase=='inwait')
    t+='SMP-SIGMASK-PROC '+tag+' begin\n'+f'mmrestart waits {w} refused {r} stale 0\nmmsigmask waiting {active}\n'+'SMP-SIGMASK-PROC '+tag+' end\n'
 return t+'SMP-SIGMASK done\n'

def selftest():
 for n in (1,4,16):assert not any(evaluate(fixture(n),n).values())
 t=fixture(4)
 for old,new,row in (('good 8','good 7',ROWS[0]),('seen 1','seen 0',ROWS[1]),('before-copy 1','before-copy 0',ROWS[1]),('pulses 8','pulses 0',ROWS[1]),('ret 0 old 0x0','ret 0 old 0x200',ROWS[1]),('waits 1','waits 0',ROWS[1]),('returned 0','returned 1',ROWS[2]),('refused 1','refused 0',ROWS[2]),('old 0x5105facebadc0001','old 0x0',ROWS[2]),('status 0x500','status 0x9',ROWS[2])):assert evaluate(t.replace(old,new,1),4)[row],old
 # the native outside-kill round, exactly as every forced boot printed it: the copy done, then death at the return
 real=t.replace('SMP-SIGMASK ended seen 1 before-copy 1 returned 0 old 0x5105facebadc0001 waits 1 refused 1 stale 0 status 0x500','SMP-SIGMASK ended seen 1 before-copy 1 returned 0 old 0x0 waits 1 refused 0 stale 0 status 0x9').replace('mmrestart waits 2 refused 1 stale 0','mmrestart waits 2 refused 0 stale 0')
 assert real!=t and {k for k,v in evaluate(real,4).items() if v}=={ROWS[2]}
 assert evaluate('',4)[ROWS[0]];print('PASS SIGMASK-RUNTIME-SELFTEST: 1/4/16 synthetic positives, missing evidence, ten pointer/effect/wait/end negatives and the native outside-kill round red; no guest execution')
if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 out=evaluate(pathlib.Path(sys.argv[1]).read_text(),int(sys.argv[2]));bad=False
 for row,why in out.items():
  print(('NOT-ASKED' if why is None else 'FAIL' if why else 'PASS')+' '+row+': '+('; '.join(why) if why else 'requested exact sigmask evidence' if why is not None else 'no forced small-CPU claim'));bad|=bool(why)
 sys.exit(int(bad))
