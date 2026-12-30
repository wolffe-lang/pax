#!/usr/bin/env python3
"""The owncall kind's evidence, read from a boot's serial for every call of tests/mpx6-smp.d/owncall.py's table;
fixtures do not execute guest code.

MEM-OWNCALL-COPY: sigprocmask's ordinary pointer/how/size checks; every call once unforced, and (at 4 processors and
more) once forced, with its result, its output and its effect exactly as asked. MM-OWNCALL-OFFLOCK: each call's forced
round waited off the kernel lock before its first effect, seen by its own key (the call's number + 1) inside the
marked gap while its output was untouched, with independent kernel service meanwhile, and the raw counters agree. A look
that missed is made again with a fresh caller, up to the probe's bound, each missed try's own result right; a call never
seen waiting in all of them is red.
MEM-OWNCALL-ENDED: each call with an output, ended in place by its own group (a sibling's exit_group(5), status 0x500)
while it waits, was refused and never wrote. A kill from outside the group is acted on only at the return to user,
after the copy: that is the kernel's signal model, not a refusal, and is red here. A refusal is scored only on an
armed round, its caller seen waiting by its key when its group was ended (pax#1055); a round never armed is a forcing
failure, said as `not armed`, never a refusal that failed."""
import pathlib,re,runpy,sys
_OC=runpy.run_path(str(pathlib.Path(__file__).with_name('owncall.py')));TABLE,TRIES=_OC['TABLE'],_OC['TRIES']
# An end called at most a tenth of the boot's hold (pax.brkgap, read from its testwords line) after the read that
# still saw the caller waiting, the caller not yet back, is "at once": the caller was seen inside the hold, and an end
# that soon leaves at most one chance in ten that the hold had ended between (the shipped 100 ms hold: 10 ms). The
# times run from the read's END, so the read's own time (tens of ms under emulation) is never counted as that gap.
END_FRACTION=10
HOLD_RE=r'^testwords: pax\.brkgap=(\d+) '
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

def success_why(text,name,key):
 """(MEM-OWNCALL-COPY's reasons, MM-OWNCALL-OFFLOCK's) for one call's forced round. A try whose look missed proves
 nothing of the wait, so the round starts again with a fresh caller, up to the bound; but it made the call, so its
 result has to be right too. A round whose every look missed is red: a call that never waits gives that and no other
 line, and how many of its tries counted a restart wait (the kernel's total, any caller's) says which it may have been."""
 n=re.escape(name);copy=[];off=[]
 s=re.findall(r'^SMP-OWNCALL '+n+r' success seen (\d+) before-copy (\d+) pulses (\d+) ret (-?\d+) ok (\d+) waits (\d+) refused (\d+) stale (\d+) status (0x[0-9a-f]+)$',text,re.M)
 gone=re.findall(r'^SMP-OWNCALL '+n+r' success not seen waiting in (\d+) tries$',text,re.M)
 miss=re.findall(r'^SMP-OWNCALL '+n+r' success try (\d+) (not seen|not waiting at the end): waits \d+ refused \d+ returned ([01]) ok ([01]) status (0x[0-9a-f]+), (no restart wait counted|a restart wait counted, its key never seen|a restart wait counted)$',text,re.M)
 if len(s)+len(gone)!=1:return copy,[name+': missing/duplicate forced round']
 tries=[int(m[0]) for m in miss]
 if tries!=list(range(1,len(tries)+1)):return copy,[name+': its missed tries out of order or repeated: '+repr(tries)]
 wrong=[m[0] for m in miss if m[2:5]!=('1','1','0x0')]
 if wrong:copy.append(name+': result, output or effect of its missed try '+', '.join(wrong))
 if gone:
  if len(miss)!=int(gone[0]):return copy,[name+': its last line names '+gone[0]+' tries, '+str(len(miss))+' printed']
  met=sum(m[5]!='no restart wait counted' for m in miss)
  return copy,[name+': no pre-effect off-klock wait seen by its key in '+gone[0]+' tries, a restart wait counted in '+str(met)+' of them']
 if len(tries)>=TRIES:off.append(name+': '+str(len(tries))+' missed tries before its wait was seen, past the bound of '+str(TRIES))
 seen,before,pulses,ret,ok,waits,refused,stale,status=s[0]
 if ok!='1':copy.append(name+': forced result, output or effect')
 if (seen,before,refused,stale,status)!=('1','1','0','0','0x0') or int(pulses)<8 or int(waits)<1:off.append(name+': no pre-effect off-klock wait seen by its key, or no independent kernel progress')
 why=raw(text,name,'success',key,(int(waits),int(refused),int(stale)))
 if why:off.append(name+': '+why)
 return copy,off

def ended_why(text,name,key):
 """MEM-OWNCALL-ENDED for one call's ended round. A round is scored as a refusal only once armed: its caller seen
 waiting by its own key within the look, so that its group's end lands while it waits. The probe ends a round only
 then; a try whose look missed ends nothing, prints `try T not seen: ...` with the restart waits the kernel counted
 while it ran (its total, any caller's: a counted wait does not show this caller waited), and the round starts again
 with a fresh child, up to the probe's bound, then prints `not armed in N tries`. A round never armed,
 or ended without its caller seen waiting (the probe's old unconditional end), asked the kernel no refusal: it is a
 forcing failure, said as one, and never read as a refusal that failed. An armed round's end follows at once a second
 read that still shows the caller's key (a caller gone by then is a missed try, `not waiting at the end`), and its line
 says how long that read took (read-us), how long after its end the end was sent (end-after-seen-us), how long after
 its end the ender called the group's end (ender-after-seen-us), and whether the caller was back from its call then
 (caller-back), or `ender none` when the group had exited by itself first. An armed caller not refused stays the
 refusal's red whatever those say; they only say which: still waiting by its key a moment before its group was ended
 (a tenth of the boot's hold or less) and not yet back, or the end late. With no hold word in the serial, neither is
 said."""
 n=re.escape(name)
 d=re.findall(r'^SMP-OWNCALL '+n+r' ended seen (\d+) before-copy (\d+) returned (\d+) untouched (\d+) waits (\d+) refused (\d+) stale (\d+) status (0x[0-9a-f]+) read-us (\d+) end-after-seen-us (\d+) (?:ender-after-seen-us (\d+) caller-back ([01])|ender none)$',text,re.M)
 gone=re.findall(r'^SMP-OWNCALL '+n+r' ended not armed in (\d+) tries$',text,re.M)
 # each missed try by its kind, with that kind's reasons: a caller gone by the end was seen at the look, so its
 # reason never says its key was never seen
 kinds=re.findall(r'^SMP-OWNCALL '+n+r' ended try (\d+) (not seen|not waiting at the end): waits \d+ refused \d+ returned [01] status 0x[0-9a-f]+, (no restart wait counted|a restart wait counted, its key never seen|a restart wait counted)$',text,re.M)
 kinds=[(int(t),k) for t,k,r in kinds if r=='no restart wait counted' or r.endswith('its key never seen')==(k=='not seen')]
 miss=[t for t,k in kinds];ends=sum(k!='not seen' for t,k in kinds)
 if len(d)+len(gone)!=1:return [name+': missing/duplicate ended-caller round']
 if miss!=list(range(1,len(miss)+1)):return [name+': its missed tries out of order or repeated: '+repr(miss)]
 if gone:
  if len(miss)!=int(gone[0]):return [name+': its not-armed line names '+gone[0]+' tries, '+str(len(miss))+' printed']
  # which read missed it, when any try's caller was seen at the look and gone by the read just before the end
  by=(['by the look in %d'%(len(miss)-ends)] if len(miss)>ends else [])+['by the read before the end in %d'%ends]
  return [name+': not armed: the caller was not seen waiting by its key in '+gone[0]+' tries'+(', '+' and '.join(by) if ends else '')+' (a forcing failure: no refusal was asked)']
 seen,copy,returned,untouched,waits,refused,stale,status,_read,gap,egap,back=d[0]
 hold=re.findall(HOLD_RE,text,re.M);line=int(hold[0])//END_FRACTION if len(hold)==1 else None
 if seen!='1':return [name+': not armed: ended with its caller not seen waiting by its key (a forcing failure: no refusal was asked)']
 if miss and max(miss)>=TRIES:return [name+': '+str(len(miss))+' missed tries before it was armed, past the bound of '+str(TRIES)]
 why=[]
 if (copy,returned,untouched,stale,status)!=('1','0','1','0','0x500') or int(waits)<1 or int(refused)<1:
  if not back:when='(last seen waiting %s us before its end was sent, and its group had exited by itself: the end came late)'%gap
  elif back=='1':when='(last seen waiting %s us before its group was ended, back from its call by then: the end came late)'%egap
  elif line is None:when='(still waiting by its key %s us before its group was ended, not yet back from its call; no hold word in the serial, so not told from a late end)'%egap
  elif int(egap)<=line:when='(still waiting by its key %s us before its group was ended, not yet back from its call)'%egap
  else:when='(last seen waiting %s us before its group was ended, past a tenth of its %s us hold: the end came late)'%(egap,hold[0])
  why.append(name+': caller ended in place by its group was not refused before output/effect, or resumed '+when)
 r=raw(text,name,'ended',key,(int(waits),int(refused),int(stale)))
 if r:why.append(name+': '+r)
 return why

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
   copy,off=success_why(text,name,key);out['MEM-OWNCALL-COPY']+=copy;out['MM-OWNCALL-OFFLOCK']+=off
   if r['out']:out['MEM-OWNCALL-ENDED']+=ended_why(text,name,key)
 if lines.count('SMP-OWNCALL done')!=1:
  for k in ROWS:
   if out[k] is not None:out[k].append('probe did not complete exactly once')
 if re.search(r'^PANIC |^FAIL ',text,re.M):out['MEM-OWNCALL-COPY'].append('panic or probe failure')
 return out

GOOD='read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0' # the ended line's end: as the fixture prints it
HOLD_LINE="testwords: pax.brkgap=100000 (a test kernel): kernel/vm's brk waits that many us between checking its pages and mapping them\n" # the boot's hold word
def fixture(cpus,table=TABLE):
 t=HOLD_LINE+'SMP-OWNCALL validation checks 8 good 8 restored 1\n'+''.join('SMP-OWNCALL '+r['name']+' plain ok 1\n' for r in table)
 if cpus<4:return t+'SMP-OWNCALL forced not-asked cpus '+str(cpus)+'\nSMP-OWNCALL done\n'
 w=0;f=0
 for r in table:
  key=r['nr']+1
  for mode in (('success','ended') if r['out'] else ('success',)):
   for phase in ('before','inwait','after'):
    keys=' '+str(key) if phase=='inwait' else ''
    t+='SMP-OWNCALL-PROC '+r['name']+'-'+mode+'-'+phase+' begin\n'+f'mmrestart waits {w+(phase=="after")} refused {f+(mode=="ended" and phase=="after")} stale 0\nmmrestart keys{keys}\n'+'SMP-OWNCALL-PROC '+r['name']+'-'+mode+'-'+phase+' end\n'
   if mode=='success':t+='SMP-OWNCALL '+r['name']+' success seen 1 before-copy 1 pulses 8 ret 0 ok 1 waits 1 refused 0 stale 0 status 0x0\n'
   else:t+='SMP-OWNCALL '+r['name']+' ended seen 1 before-copy 1 returned 0 untouched 1 waits 1 refused 1 stale 0 status 0x500 read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0\n';f+=1
   w+=1
 return t+'SMP-OWNCALL done\n'

def _miss(name,k):
 # a missed try: the odd ones a look that never saw the caller, with no restart wait counted while they ran; the even
 # ones a caller seen at the look and gone by the read just before the end, with one counted (the kernel's total, any
 # caller's)
 return ''.join('SMP-OWNCALL %s ended try %d %s: waits %d refused 0 returned 1 status 0x0, %s\n'%(name,i,'not seen' if i%2 else 'not waiting at the end',1-i%2,'no restart wait counted' if i%2 else 'a restart wait counted') for i in range(1,k+1))

def success_variant(t,name,shape,tries=4):
 """The fixture's success round of `name` in another shape (self-tests only). second: its first look missed a caller that
 had waited (the hosted shape of pax#1242), then seen; never: a call that never waits, all its looks missed; blind: every
 look missed a caller that had waited; wrongmiss: as second, the missed try's result wrong; dead: as second, the missed
 try's program ended badly; late: as many missed tries as the bound, then seen; short: a last line naming more tries than
 were printed; both: a last line beside a round that was seen."""
 a=t.index('SMP-OWNCALL-PROC '+name+'-success-before begin')
 m=re.compile(r'^SMP-OWNCALL '+re.escape(name)+r' success seen [^\n]*\n',re.M).search(t,a);block=t[a:m.end()]
 one=lambda i,waited=1,ok=1,status='0x0':'SMP-OWNCALL %s success try %d not seen: waits %d refused 0 returned 1 ok %d status %s, %s\n'%(name,i,waited,ok,status,'a restart wait counted, its key never seen' if waited else 'no restart wait counted')
 last='SMP-OWNCALL %s success not seen waiting in %d tries\n'%(name,tries)
 b={'second':one(1)+block,'never':''.join(one(i,0) for i in range(1,tries+1))+last,'blind':''.join(one(i) for i in range(1,tries+1))+last,
    'wrongmiss':one(1,ok=0)+block,'dead':one(1,status='0x7b00')+block,'late':''.join(one(i) for i in range(1,tries+1))+block,
    'short':''.join(one(i) for i in range(1,tries))+last,'both':block+last}[shape]
 return t[:a]+b+t[m.end():]

def ended_variant(t,name,shape,tries=4):
 """The fixture's ended round of `name` in another shape (self-tests only). unarmed: ended with its caller not seen
 waiting, the old unconditional end (the hosted shape of pax#1055: seen 0, the call returned, status 0x0); exhausted:
 never armed in `tries` tries; third: armed on its third try; returned: armed, its group ended in place, and still
 not refused (the shape seen under KVM); short: a not-armed line naming more tries than were printed; both: a
 not-armed line beside an armed round; late: more missed tries than the bound, then armed; endlate: armed, seen
 waiting by the read before the end, the end sent 3 s after that read, the group exited by itself before its ender
 ran, and the caller returned unrefused; backlate: the ender ran 900 ms after that read, the caller back from its call
 by then; enderlate: the ender ran 50 ms after it, the caller not back. Under emulation the read before the end takes
 tens of ms of its own (read-us); the end's times run from that read's end: slowread, a 54 ms read and the ender 600 us
 after it, the caller not back; slowlate, the same read and the ender 12 ms after it."""
 a=t.index('SMP-OWNCALL-PROC '+name+'-ended-before begin')
 m=re.compile(r'^SMP-OWNCALL '+re.escape(name)+r' ended seen [^\n]*\n',re.M).search(t,a)
 block=t[a:m.end()];gone='SMP-OWNCALL %s ended not armed in %d tries\n'%(name,tries)
 tag=lambda p:'SMP-OWNCALL-PROC '+name+'-ended-'+p+' begin\n'
 def counters_of(p):
  return re.search(re.escape(tag(p))+r'mmrestart waits (\d+) refused (\d+) stale (\d+)\n',block)
 def after_as(waits,refused):
  c=counters_of('after');return block[:c.start(1)]+str(waits)+' refused '+str(refused)+block[c.end(2):]
 line=lambda s:re.sub(r' ended seen [^\n]*',' ended seen '+s,b,count=1)
 b0=counters_of('before')
 if shape=='unarmed':
  b=after_as(int(b0[1]),int(b0[2]));b=re.sub(re.escape(tag('inwait'))+r'(mmrestart waits \d+ refused \d+ stale \d+\nmmrestart keys)(?: \d+)*',lambda x:tag('inwait')+x[1],b)
  b=line('0 before-copy 0 returned 1 untouched 0 waits 0 refused 0 stale 0 status 0x0 read-us 3000 end-after-seen-us 40 ender none')
 elif shape=='exhausted':b=_miss(name,tries)+gone
 elif shape=='third':b=_miss(name,2)+block
 elif shape=='returned':b=after_as(int(b0[1])+1,int(b0[2]));b=line('1 before-copy 1 returned 1 untouched 0 waits 1 refused 0 stale 0 status 0x500 read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0')
 elif shape=='short':b=_miss(name,tries-1)+gone
 elif shape=='both':b=_miss(name,tries)+gone+block
 elif shape=='late':b=_miss(name,tries)+block
 elif shape=='endlate':b=after_as(int(b0[1])+1,int(b0[2]));b=line('1 before-copy 1 returned 1 untouched 0 waits 1 refused 0 stale 0 status 0x0 read-us 3000 end-after-seen-us 3000000 ender none')
 elif shape=='backlate':b=after_as(int(b0[1])+1,int(b0[2]));b=line('1 before-copy 1 returned 1 untouched 0 waits 1 refused 0 stale 0 status 0x500 read-us 3000 end-after-seen-us 40 ender-after-seen-us 900000 caller-back 1')
 elif shape=='enderlate':b=after_as(int(b0[1])+1,int(b0[2]));b=line('1 before-copy 1 returned 1 untouched 0 waits 1 refused 0 stale 0 status 0x500 read-us 3000 end-after-seen-us 40 ender-after-seen-us 50000 caller-back 0')
 elif shape=='slowread':b=after_as(int(b0[1])+1,int(b0[2]));b=line('1 before-copy 1 returned 1 untouched 0 waits 1 refused 0 stale 0 status 0x500 read-us 54000 end-after-seen-us 20 ender-after-seen-us 600 caller-back 0')
 elif shape=='slowlate':b=after_as(int(b0[1])+1,int(b0[2]));b=line('1 before-copy 1 returned 1 untouched 0 waits 1 refused 0 stale 0 status 0x500 read-us 54000 end-after-seen-us 20 ender-after-seen-us 12000 caller-back 0')
 else:raise ValueError(shape)
 return t[:a]+b+t[m.end():]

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
   ('untouched 1 waits 1 refused 1 stale 0 status 0x500 read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0\nSMP-OWNCALL-PROC prctl','untouched 1 waits 1 refused 1 stale 0 status 0x9 read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0\nSMP-OWNCALL-PROC prctl',ROWS[2]),
   ('SMP-OWNCALL-PROC readlink-success-inwait begin\nmmrestart waits 2 refused 1 stale 0\nmmrestart keys 90','SMP-OWNCALL-PROC readlink-success-inwait begin\nmmrestart waits 2 refused 1 stale 0\nmmrestart keys 15',ROWS[1]),
   ('SMP-OWNCALL-PROC prctl-set-name-success-inwait end','missing',ROWS[1]),
   ('SMP-OWNCALL prctl-set-name success seen 1','SMP-OWNCALL prctl-set-name success seen 0',ROWS[1])):
  bad=t.replace(old,new,1);assert bad!=t,old;assert evaluate(bad,4,table)[row],old;n+=1
 # pax#1242: a success round whose look missed looks again; a call that never waits is red whatever its tries, and a
 # missed try's own result counts
 for c in (4,16):
  for name in ('readlink','prctl-set-name'):
   base=fixture(c,table)
   assert not any(evaluate(success_variant(base,name,'second'),c,table).values()),(name,'seen at its second try');n+=1
   for shape,row,want in (('never',ROWS[1],'no pre-effect off-klock wait seen by its key in 4 tries, a restart wait counted in 0 of them'),
                          ('blind',ROWS[1],'in 4 tries, a restart wait counted in 4 of them'),('wrongmiss',ROWS[0],'result, output or effect of its missed try 1'),
                          ('dead',ROWS[0],'result, output or effect of its missed try 1'),('late',ROWS[1],'4 missed tries before its wait was seen, past the bound'),
                          ('short',ROWS[1],'names 4 tries, 3 printed'),('both',ROWS[1],'missing/duplicate forced round')):
    out=evaluate(success_variant(base,name,shape),c,table)
    assert {k for k,v in out.items() if v}=={row} and any(want in w for w in out[row]),(name,shape,out);n+=1
 hosted=fixture(16,table).replace('readlink success seen 1 before-copy 1 pulses 8','readlink success seen 0 before-copy 0 pulses 0')
 assert {k for k,v in evaluate(hosted,16,table).items() if v}=={ROWS[1]},'the one missed look of the old probe';n+=1
 # the native outside-kill round, as every forced boot of the sigmask kind printed it: the copy done, death at the return
 kill=t.replace('SMP-OWNCALL sigprocmask ended seen 1 before-copy 1 returned 0 untouched 1 waits 1 refused 1 stale 0 status 0x500 read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0','SMP-OWNCALL sigprocmask ended seen 1 before-copy 1 returned 0 untouched 0 waits 1 refused 0 stale 0 status 0x9 read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0')
 kill=kill.replace('SMP-OWNCALL-PROC sigprocmask-ended-after begin\nmmrestart waits 2 refused 1 stale 0','SMP-OWNCALL-PROC sigprocmask-ended-after begin\nmmrestart waits 2 refused 0 stale 0')
 assert kill!=t and {k for k,v in evaluate(kill,4,table).items() if v}=={ROWS[2]};n+=1
 assert not evaluate(fixture(4,table),4,table)['MM-OWNCALL-OFFLOCK'] and evaluate(fixture(4,table[:1]),4,table)['MM-OWNCALL-OFFLOCK'],'a table call never driven';n+=1
 assert evaluate('',4)[ROWS[0]];n+=1
 # pax#1055: an ended round is scored as a refusal only once armed (its caller seen waiting by its key). A round never
 # armed is a forcing failure in its own words; the armed round that returned unrefused stays the refusal's red.
 NOT_ARMED,REFUSAL='readlink: not armed: ','readlink: caller ended in place by its group was not refused'
 def ended_rows(shape,c=4):
  out=evaluate(ended_variant(fixture(c,table),'readlink',shape),c,table)
  assert {k for k,v in out.items() if v}<={ROWS[2]},(shape,out);return out[ROWS[2]]
 for c in (4,16):
  why=ended_rows('unarmed',c)
  assert any(w.startswith(NOT_ARMED+'ended with its caller not seen waiting') for w in why) and not any(w.startswith(REFUSAL) or 'raw' in w for w in why),why;n+=1
  why=ended_rows('exhausted',c)
  assert any(w.startswith(NOT_ARMED+'the caller was not seen waiting by its key in 4 tries') for w in why) and not any(w.startswith(REFUSAL) or 'raw' in w for w in why),why;n+=1
  assert ended_rows('third',c)==[],'armed on its third try';n+=1
  why=ended_rows('returned',c)
  assert any(w.startswith(REFUSAL) for w in why) and not any(w.startswith(NOT_ARMED) for w in why),why;n+=1
  # pax#1055, the second shape: the end is sent at once after the read that still saw the caller waiting. A caller
  # seen waiting that moment and returning anyway is the refusal's red, and says how close the read was to the end;
  # an end sent long after that read is still red, and says the end came late. The time is the ender's, as it called
  # the group's end, with whether the caller was back from its call by then: only a caller not yet back is still
  # waiting
  assert any(w.startswith(REFUSAL) and w.endswith('(still waiting by its key 45 us before its group was ended, not yet back from its call)') for w in why),why;n+=1
  for shape,when in (('endlate','(last seen waiting 3000000 us before its end was sent, and its group had exited by itself: the end came late)'),
                     ('backlate','(last seen waiting 900000 us before its group was ended, back from its call by then: the end came late)'),
                     ('enderlate','(last seen waiting 50000 us before its group was ended, past a tenth of its 100000 us hold: the end came late)'),
                     # an emulated-size read (54 ms) is not the gap the kernel could act in: the end's times run from
                     # the read's end, and the line between the two readings is a tenth of the boot's own hold
                     ('slowread','(still waiting by its key 600 us before its group was ended, not yet back from its call)'),
                     ('slowlate','(last seen waiting 12000 us before its group was ended, past a tenth of its 100000 us hold: the end came late)')):
   why=ended_rows(shape,c)
   assert any(w.startswith(REFUSAL) and w.endswith(when) for w in why) and not any(w.startswith(NOT_ARMED) for w in why),(shape,why);n+=1
 # the line is the boot's own hold word over ten: a longer hold moves it, and a serial with no hold word tells neither
 long=ended_variant(fixture(16,table),'readlink','slowlate').replace('pax.brkgap=100000 ','pax.brkgap=200000 ',1)
 assert any(w.endswith('(still waiting by its key 12000 us before its group was ended, not yet back from its call)') for w in evaluate(long,16,table)[ROWS[2]]),'a 200 ms hold: 12 ms inside its tenth';n+=1
 nohold=ended_variant(fixture(16,table),'readlink','returned').replace(HOLD_LINE,'',1)
 assert any(w.endswith('(still waiting by its key 45 us before its group was ended, not yet back from its call; no hold word in the serial, so not told from a late end)') for w in evaluate(nohold,16,table)[ROWS[2]]),'no hold word';n+=1
 for shape,want in (('short','names 4 tries, 3 printed'),('both','missing/duplicate ended-caller round'),('late','4 missed tries before it was armed')):
  why=ended_rows(shape);assert any(want in w for w in why) and not any(w.startswith(REFUSAL) for w in why),(shape,why);n+=1
 old=ended_variant(fixture(4,table),'readlink','exhausted').replace('no restart wait counted','it met no hold')
 why=evaluate(old,4,table)[ROWS[2]];assert why and not any('not armed' in w for w in why),('the old reasons read',why);n+=1
 bare=fixture(4,table).replace(' status 0x500 read-us 3000 end-after-seen-us 40 ender-after-seen-us 45 caller-back 0\nSMP-OWNCALL-PROC prctl',' status 0x500\nSMP-OWNCALL-PROC prctl',1)
 assert bare!=fixture(4,table) and any('missing/duplicate ended-caller round' in w for w in evaluate(bare,4,table)[ROWS[2]]),'an ended line without the end\'s time';n+=1
 for cut in (' caller-back 0',' ender-after-seen-us 45','read-us 3000 '):
  bare=fixture(4,table).replace(' '+GOOD+'\nSMP-OWNCALL-PROC prctl',' '+GOOD.replace(cut,'',1)+'\nSMP-OWNCALL-PROC prctl',1)
  assert bare!=fixture(4,table) and any('missing/duplicate ended-caller round' in w for w in evaluate(bare,4,table)[ROWS[2]]),('an ended line without the ender\'s',cut);n+=1
 mixed=ended_variant(fixture(4,table),'readlink','exhausted')
 assert any(w.endswith('in 4 tries, by the look in 2 and by the read before the end in 2 (a forcing failure: no refusal was asked)') for w in evaluate(mixed,4,table)[ROWS[2]]),'tries gone by the end, counted'
 n+=1
 gone4=re.sub(r'(readlink ended try \d+) not seen: ',r'\1 not waiting at the end: ',mixed)
 assert gone4!=mixed and any(w.endswith('in 4 tries, by the read before the end in 4 (a forcing failure: no refusal was asked)') for w in evaluate(gone4,4,table)[ROWS[2]]),'every try gone by the end'
 n+=1
 wrong=mixed.replace('not waiting at the end: waits 0 refused 0 returned 1 status 0x0, a restart wait counted','not waiting at the end: waits 0 refused 0 returned 1 status 0x0, a restart wait counted, its key never seen',1)
 wrong=wrong if wrong!=mixed else mixed.replace(', a restart wait counted\n',', a restart wait counted, its key never seen\n',1)
 assert wrong!=mixed and any('out of order or repeated: [1, 3, 4]' in w for w in evaluate(wrong,4,table)[ROWS[2]]),'a gone-by-the-end try that says its key was never seen'
 n+=1
 swapped=ended_variant(fixture(4,table),'readlink','exhausted').replace('readlink ended try 1 ','readlink ended try 9 ',1)
 assert any('missed tries out of order' in w for w in evaluate(swapped,4,table)[ROWS[2]]);n+=1
 print('PASS OWNCALL-RUNTIME-SELFTEST: 1/4/16 positives for the table, every call unforced and forced, its own key inside the gap, raw counters, ended in place by its group; the native outside-kill round red; an ended round scored as a refusal only once armed, a round never armed a forcing failure of its own; '+str(n)+' controls; no guest execution')
if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 out=evaluate(pathlib.Path(sys.argv[1]).read_text(),int(sys.argv[2]));bad=False
 for row,why in out.items():
  print(('NOT-ASKED' if why is None else 'FAIL' if why else 'PASS')+' '+row+': '+('; '.join(why) if why else 'every table call exact' if why is not None else 'no forced small-CPU claim'));bad|=bool(why)
 sys.exit(int(bad))
