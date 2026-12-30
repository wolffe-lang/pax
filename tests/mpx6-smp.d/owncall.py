#!/usr/bin/env python3
"""The own-space calls converted at entry, as one table.

Each call takes its caller's mm word, and revalidates the caller, before any user access or effect (kernel/sched's
`mm_restart`, through kernel/user's `owncall_call`, or sigprocmask's own entry). After a wait it resolves the area and
the page tables afresh; every inner user copy then nests; the word is given back before any notification. The same
table binds the guest probe (tests/mpx6-smp.d/owncall-probe.h: each call driven into a bounded brk hold, its wait seen
by its own key, the call's number + 1) and the wait's visibility in the test build (testwords' `mmrestart keys`).

  owncall.py preflight ROOT   MM-OWNCALL-PREFLIGHT: the entries' order, every table call routed, held work closed; a
                              group's end (exit_group) not gated off the kernel lock
  owncall.py wait ROOT        OWNCALL-WAIT: the marked retry gap, each processor's key printed, no new debug page
  owncall.py layout ROOT      OWNCALL-PROBE-LAYOUT: the probe's table is this table, its rounds bound to real boots; an
                              ended round ended only once its caller is seen waiting, and at once (pax#1055)
  owncall.py --selftest       negative controls for all three
"""
import copy,pathlib,re,sys

# route 'sigprocmask': its own entry (signal.sigprocmask, proven first); route 'owncall': kernel/user's owncall_call.
# sys: the tokens owncall_nr must hold for the call; call: the held work inside owncall_call; held: the function that
# runs with the word held (never notifies, never hands off, called from nowhere else); out: the round has an output
# canary an ended caller must leave untouched; notify: masks_changed after the word is given. serve: the call kernel/user's
# serve makes for a call it answers itself; binds: what the held work's arguments must then be, read through owncall_call's
# parameters (PARAMS), so an argument passed in the wrong slot is red here and not only in a guest's output.
TABLE=(
 dict(name='sigprocmask',nr=14,route='sigprocmask',out=True),
 dict(name='sigaltstack',nr=131,route='owncall',sys=('nr == SYS_SIGALTSTACK',),call='signal.sigaltstack(a3, r0, a1)',held='signal.sigaltstack',out=True,serve='owncall_call(nr, a0, a1, 0, word(f, W_RSP))',binds=('word(f, W_RSP)','a0','a1')),
 dict(name='rt-sigaction',nr=13,route='owncall',sys=('nr == SYS_RT_SIGACTION',),call='signal.sigaction_held(r0, a1, a2, a3)',held='signal.sigaction_held',out=True,notify=True),
 dict(name='readlink',nr=89,route='owncall',sys=('nr == SYS_READLINK',),call='files.readlinkat(a, pml4, AT_FDCWD, r0, a1, a2)',held='files.readlinkat',out=True),
 dict(name='readlinkat',nr=267,route='owncall',sys=('nr == SYS_READLINKAT',),call='files.readlinkat(a, pml4, int32(r0), a1, a2, a3)',held='files.readlinkat',out=True),
 dict(name='getcwd',nr=79,route='owncall',sys=('nr == SYS_GETCWD',),call='files.getcwd(a, pml4, r0, a1)',held='files.getcwd',out=True),
 dict(name='sched-getaffinity',nr=204,route='owncall',sys=('nr == SYS_SCHED_GETAFFINITY',),call='ready.sched_getaffinity(pml4, r0, a1, a2)',held='ready.sched_getaffinity',out=True),
 dict(name='prctl-set-name',nr=157,route='owncall',sys=('nr == SYS_PRCTL','r0 == PR_SET_NAME'),call='prctl_name(r0, a1)',held='user.prctl_name',out=False),
 dict(name='prctl-get-name',nr=157,route='owncall',sys=('nr == SYS_PRCTL','r0 == PR_GET_NAME'),call='prctl_name(r0, a1)',held='user.prctl_name',out=True),
 dict(name='uname',nr=63,route='owncall',sys=('nr == SYS_UNAME',),call='uname(r0)',held='user.uname',out=True),
)

ORDER=('if size != 8','sched.mm_restart()','sigprocmask_held(how, set, oldset)','sched.set_self_sigmask(mask)','sched.mm_give(w, saved)','sched.masks_changed()')
ENTRY=('if !owncall_nr(nr, r0)','mm_take_restart(nr)','if w == 0','return NEG_EINTR','let a = area()','let pml4 = paging.live()','sched.mm_give(w, saved)')
HANDOFF=('klock.give','klock.take','suspend_current','run_next','sched.park(','sched.mm_take(')

def ordered(text,tokens):
 at=0
 for t in tokens:
  hit=text.find(t,at)
  if hit<0:return False
  at=hit+len(t)
 return True

def sigprocmask_why(b):
 if not all(n in b for n in ('signal.sigprocmask','signal.sigprocmask_held')):return ['missing sigprocmask entry/held split']
 c=b['signal.sigprocmask'];inner=b['signal.sigprocmask_held'];why=[]
 if not ordered(c,ORDER):why.append('mask preflight/release/notification order')
 if c.count('sched.mm_give(w, saved)')!=1:why.append('held result does not have one outer release')
 if any(x in c for x in ('paging.live()','sched.self_sigmask()','uaccess.')):why.append('input/state escaped held helper')
 if 'if w == 0' not in c or 'return NEG_EINTR' not in c:why.append('refused caller may continue')
 for token in ('let pml4 = paging.live()','let old = sched.self_sigmask()','uaccess.readable(','uaccess.writable(','uaccess.put('):
  if token not in inner:why.append('missing protected operation '+token)
 if 'sched.set_self_sigmask(' in inner:why.append('mask publication escaped the notifying wrapper')
 if 'sched.masks_changed()' in inner or 'klock.give' in c+inner or 'klock.take' in c+inner:why.append('handoff/gap while caller word held')
 for name,text in b.items():
  if 'sigprocmask_held(' in text and name not in ('signal.sigprocmask','signal.sigprocmask_held'):why.append('uncertified held caller '+name)
 return why

PARAMS=('nr','r0','a1','a2','a3') # owncall_call's parameters, in order

def call_args(s):
 depth=0;out=[];cur=''
 for ch in s[s.index('(')+1:]:
  if ch==')' and depth==0:out.append(cur.strip());break
  if ch==',' and depth==0:out.append(cur.strip());cur='';continue
  depth+=(ch=='(')-(ch==')');cur+=ch
 return [a for a in out if a]

def binds_why(r):
 serve=call_args(r['serve']);held=call_args(r['call'])
 if len(serve)!=len(PARAMS):return ['serve passes '+str(len(serve))+' arguments to the entry for '+r['name']+', not '+str(len(PARAMS))]
 env=dict(zip(PARAMS,serve));got=tuple(env.get(x,x) for x in held)
 return [] if got==tuple(r['binds']) else [r['name']+"'s held work gets ("+', '.join(got)+') from serve, not ('+', '.join(r['binds'])+')']

def callers(b,key):
 mod,name=key.split('.')
 local=re.compile(r'(?<![\w.])(?:'+re.escape(mod)+r'\.)?'+re.escape(name)+r'\(');qual=re.compile(r'(?<![\w.])'+re.escape(mod)+r'\.'+re.escape(name)+r'\(')
 return {k for k,text in b.items() if k!=key and (local if k.split('.')[0]==mod else qual).search(text)}

def owncall_why(b,table=TABLE):
 rows=[r for r in table if r['route']=='owncall']
 if not rows:return []
 why=[]
 for k in ('user.owncall_nr','user.owncall_call','user.dispatch','user.serve'):
  if k not in b:why.append('missing '+k)
 if why:return why
 pred=b['user.owncall_nr'];c=b['user.owncall_call'];d=b['user.dispatch']
 want=set()
 for r in rows:
  want|=set(re.findall(r'\b(?:SYS|PR)_\w+',' '.join(r['sys'])))
  if not all(t in pred for t in r['sys']):why.append('not routed at entry '+r['name'])
 got=set(re.findall(r'\b(?:SYS|PR)_\w+',pred))
 if got!=want:why.append('owncall_nr names calls outside the table '+' '.join(sorted(got-want)) if got-want else 'owncall_nr misses '+' '.join(sorted(want-got)))
 if not ordered(c,ENTRY) or c.count('sched.mm_give(w, saved)')!=1:why.append('entry preflight/release order')
 r0_=c.find('mm_take_restart(nr)');w0=c.find('if w == 0')
 if r0_<0 or w0<0 or c[r0_+len('mm_take_restart(nr)'):w0].strip():why.append('work between the wait and its refusal')
 give=c.find('sched.mm_give(w, saved)');held=c[c.find('let pml4 = paging.live()'):give]
 for r in rows:
  if r['call'] not in held:why.append('held work outside the word '+r['name'])
 if any(t in c for t in HANDOFF):why.append('handoff or locked wait in the entry')
 if 'masks_changed' in c[:give]:why.append('notification while the word is held')
 if any(r.get('notify') for r in rows) and 'sched.masks_changed()' not in c[give:]:why.append('changed masks never notified')
 route=d.find('return owncall_call(')
 if d.find('if owncall_nr(nr, r0)')<0 or route<0 or not route<d.find('area()') or not route<d.find('paging.live()'):why.append('dispatch reaches area or page tables before the entry')
 for r in rows:
  key=r['held'];body=b.get(key)
  if body is None:why.append('missing held work '+key);continue
  if any(t in body for t in HANDOFF) or 'masks_changed' in body:why.append('handoff or notification in held work '+key)
  allowed={'user.owncall_call'}|set(r.get('also',()))
  extra=callers(b,key)-allowed
  if extra:why.append('held work reached without the entry '+key+' from '+' '.join(sorted(extra)))
  if r.get('serve') and r['serve'] not in b['user.serve']:why.append('serve does not route '+r['name']+' through the entry')
  if r.get('serve'):why+=binds_why(r) if r.get('binds') else ['serve routes '+r['name']+' with no argument binding']
 return why

# pax#850: the probe's ender (a sibling's exit_group(5)) must end its group in one hold of the kernel lock, as before
# the gate, so a caller still waiting off the lock for its word is ended in place before it copies (MEM-OWNCALL-ENDED).
# Where kernel/user gates its calls (`gate_call`, waiting off the lock first), exit_group is exempt by name.
def ender_why(b):
 g=b.get('user.gate_call')
 if g is None:return []
 return [] if re.search(r'if nr == SYS_EXIT_GROUP \{\s*return false\s*\}',g) else ['exit_group passes the gate: a group\'s end waits off the kernel lock, and a sibling waiting for its word copies first']

def preflight(b,table=TABLE):
 return sigprocmask_why(b)+owncall_why(b,table)+ender_why(b)

def wait_why(lockled,words):
 why=[]
 for name,value in {'CPU_WORDS':167,'RS_WAIT_ACTIVE':56,'PER_PAGE':3,'PAGES':22}.items():
  if not re.search(r'^(?:pub )?const '+name+r': u64 = '+str(value)+r'\b',lockled,re.M):why.append('wrong wait visibility geometry '+name)
 m=re.search(r'^pub fn gap_restart\([^\n]*\n(.*?)^}',lockled,re.M|re.S)
 if not m or not ordered(m[1],('restart_armed','wr(own(c, RS_WAIT_ACTIVE), rd(own(c, CALL)))','gap(','wr(own(c, RS_WAIT_ACTIVE), 0)')):why.append('wait marker does not bound the actual gap')
 if not re.search(r'^pub fn restart_active\(',lockled,re.M):why.append('missing wait getter')
 if '"mmrestart keys"' not in words or 'lockled.restart_active(' not in words:why.append('no per-key wait evidence mmrestart keys')
 if re.search(r'restart_active\([^)]*\) == \d',words):why.append('wait evidence bound to one call')
 if 3*167*8>4096:why.append('new physical debug page')
 return why

def probe_rows(probe):
 return [(m[1],int(m[2]),int(m[3])) for m in re.finditer(r'^\s*\{ "([a-z-]+)", (\d+), ([01]),',probe,re.M)]

# pax#1055: an ended round is ended only once armed, its caller seen waiting by its key within the look (ARMED, the
# miss branch, comes before the end's store); a try whose look missed ends nothing and the round starts again with a
# fresh child, at most TRIES tries in all, then says it was never armed. The bound: the hosted runners missed 4 looks
# in 198 ended rounds at sixteen processors (about 2%); the worst host seen, KVM nested in a virtual machine on 6 CPUs,
# failed at most two rounds of nine a boot (about 22%, if every one of them was a miss). If misses are independent,
# four tries leave a round unarmed about 2e-7 and 2e-3 of the time (about 2% of boots on that host). A missed try
# costs the look's 1.2 s and its caller's run to its own end, about 1.7 s, so a boot whose every round missed every
# try would run about 9 x 3 x 1.7 = 46 s longer than the 20 s a hosted one takes now, inside its 180 s bound.
# A success round looks again in the same way: a hosted boot at sixteen processors missed one look of a uname that had
# waited (pax#1242). Its missed tries are calls like any other, so each says whether its result was right.
# OC_FORCE_MISS is a control's alone: the shipped probe has it 0. A missed try says whether a restart wait was counted
# while it ran, in the words the judge reads; `mmrestart waits` is the kernel's total, any caller's, so a counted wait
# does not show that this try's caller waited.
# The second shape (pax#1055): the end must follow the look at once. Between the look (LOOK) and the end's store
# nothing prints and nothing waits (QUIET): the round reads the wait once more into a buffer, ends the group if that
# read still shows the caller's key, and prints its dumps after its child has ended; a caller gone by that read is a
# missed try ("not waiting at the end"). A dump printed there took a median 233 ms on the serial console under KVM,
# about the whole of a 252 ms hold. The ended line says how long after that read the end was sent (end-after-seen-us),
# and the ender's own time and view as it ends the group: when, and whether the caller was back from its call by then
# (ender-after-seen-us, caller-back; ender none when the group exited by itself first). Both times run from the END
# of that read (READ_END: its stamp taken as the read returns), and the line prints the read's own time (read-us): under
# emulation the read takes 3 to 55 ms, which is not a gap the kernel could act in.
TRIES=4
ARMED='if(!seen) { oc_miss('
LOOK='int seen=child>0 && oc_wait_key(key);'
READ_END='ni=readfile("/proc/pax-klock",oc_inwait,sizeof oc_inwait);t1=rdtsc();'
QUIET=('oc_dump(','klock_dump(','klock_say(','file_say(','say(','le(&','NR_WRITE','oc_spin(','nap(','await(','yield(')
TOKENS=('OC_GAP_CANARY','oc_holder','brk_to(top)','"mmrestart keys"','oc_wait_key','SMP-OWNCALL-PROC ',' success seen ',' ended seen ',' plain ok ','oc_ender','exit_group(5)',
        '#define OC_TRIES %d'%TRIES,'#define OC_FORCE_MISS 0',LOOK,ARMED,'"not seen"','"not waiting at the end"',', no restart wait counted',
        ', a restart wait counted, its key never seen',' ended not armed in ',' success try ',' success not seen waiting in ','for(int t=1;t<=OC_TRIES;t++)',' read-us ',READ_END,' end-after-seen-us ',' ender-after-seen-us ',' caller-back ',' ender none','OC->back=1','OC->endback=1+OC->back','OC->end=1','oc_validation','NR_SIGPROCMASK')
OBSERVER='static int oc_wait_key(U key) {\n'
def layout_why(probe,driver,main,table=TABLE):
 why=['missing guest binding '+s for s in TOKENS if s not in probe]
 rows=probe_rows(probe);want=[(r['name'],r['nr'],int(r['out'])) for r in table]
 if rows!=want:why.append('probe table differs: '+repr(rows)+' want '+repr(want))
 at=probe.find(OBSERVER);end=probe.find('\n}\n',at)
 body=probe[at+len(OBSERVER):end] if at>=0 and end>at else None
 if body is None or 'yield();' not in body or 'nap(' in body:why.append('observer must stay runnable and yield between looks, never sleep')
 if re.search(r'\bex_pin\(|SETAFFINITY',probe):why.append('pins a thread, which the kernel ignores')
 if 'NR_KILL' in probe:why.append('ends the caller from outside its group, which is acted on only after its copy')
 if re.findall(r'^#define OC_TRIES (\d+)$',probe,re.M)!=[str(TRIES)] or re.findall(r'^#define OC_FORCE_MISS (\d+)$',probe,re.M)!=['0']:why.append('the tries bound is not %d, or the forced miss (a control\'s alone) is on'%TRIES)
 if ARMED in probe and 'OC->end=1' in probe and probe.find('OC->end=1')<probe.find(ARMED):why.append('ends a round before it is armed: the miss branch must come before the end\'s store')
 at,end=probe.find(LOOK),probe.find('OC->end=1')
 if 0<=at<end:
  loud=[q for q in QUIET if q in probe[at:end]]
  if loud:why.append('a print or a delay between the look and the end: '+', '.join(loud))
 for s in ('owncall: pax.smpdebug pax.brkgap=100000 pax.entrygap=400000','--kind owncall --smp "$n" --lockled'):
  if s not in driver:why.append('missing real forced boot '+s)
 if '#include "owncall-probe.h"' not in main or 'row_owncall();' not in main:why.append('guest dispatch not bound')
 return why

def bodies(root):
 import runpy
 lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
 return {'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in lib['functions'](pathlib.Path(root)).items()}

ROW=dict(name='x',nr=9,route='owncall',sys=('nr == SYS_X',),call='files.x(a, pml4, r0)',held='files.x',out=True)
def synthetic():
 b={'signal.sigprocmask':'\n'.join(ORDER)+'\nif w == 0 { return NEG_EINTR }',
    'signal.sigprocmask_held':'let pml4 = paging.live()\nlet old = sched.self_sigmask()\nuaccess.readable(p,s,8)\nuaccess.writable(p,o,8)\nuaccess.put(p,o,old,8)',
    'user.owncall_nr':'nr == SYS_X',
    'user.owncall_call':'if !owncall_nr(nr, r0) {\nreturn NEG_ENOSYS\n}\nlet (w, saved) = mm_take_restart(nr)\nif w == 0 {\nreturn NEG_EINTR\n}\nlet a = area()\nlet pml4 = paging.live()\nr = files.x(a, pml4, r0)\nsched.mm_give(w, saved)\nr',
    'user.dispatch':'if owncall_nr(nr, r0) {\nreturn owncall_call(nr, r0, a1, a2, a3)\n}\nlet a = area()\nlet pml4 = paging.live()',
    'user.serve':'serve',
    'files.x':'uaccess.put(pml4, r0, 1, 8)'}
 return b

def selftest():
 n=0
 # the controls run over a table of their own, so they stay exact as the real table grows
 b=synthetic();t=[dict(name='sigprocmask',nr=14,route='sigprocmask',out=True),ROW]
 assert not preflight(b,t),preflight(b,t);n+=1
 for token in ORDER:
  bad=copy.deepcopy(b);bad['signal.sigprocmask']=bad['signal.sigprocmask'].replace(token,'missing');assert preflight(bad,t),token;n+=1
 for token in ENTRY:
  bad=copy.deepcopy(b);bad['user.owncall_call']=bad['user.owncall_call'].replace(token,'missing',1);assert preflight(bad,t),token;n+=1
 for label,key,old,new in (
   ('a locked wait in the entry','user.owncall_call','let a = area()','let a = area()\nsched.mm_take(s)'),
   ('a notification while held','user.owncall_call','r = files.x','sched.masks_changed()\nr = files.x'),
   ('held work after the release','user.owncall_call','r = files.x(a, pml4, r0)\nsched.mm_give(w, saved)','sched.mm_give(w, saved)\nr = files.x(a, pml4, r0)'),
   ('a call left unrouted','user.owncall_nr','nr == SYS_X','nr == SYS_Y'),
   ('a call outside the table','user.owncall_nr','nr == SYS_X','nr == SYS_X || nr == SYS_Z'),
   ('dispatch resolves first','user.dispatch','if owncall_nr(nr, r0)','let a = area()\nif owncall_nr(nr, r0)'),
   ('work between the wait and its refusal','user.owncall_call','if w == 0 {\nreturn NEG_EINTR','let pml4 = paging.live()\nif w == 0 {\nreturn NEG_EINTR'),
   ('held work that notifies','files.x','uaccess.put','sched.masks_changed()\nuaccess.put'),
   ('held work that hands off','files.x','uaccess.put','klock.give_for_call()\nuaccess.put')):
  bad=copy.deepcopy(b);bad[key]=bad[key].replace(old,new,1);assert bad[key]!=b[key] and preflight(bad,t),label;n+=1
 bad=copy.deepcopy(b);bad['user.dispatch']+='\nreturn files.x(a, pml4, r0)';assert any('without the entry' in w for w in preflight(bad,t));n+=1
 bad=copy.deepcopy(b);bad['other.caller']='sigprocmask_held(how,set,oldset)';assert preflight(bad,t);n+=1
 nt=[dict(ROW,notify=True)];assert any('never notified' in w for w in preflight(b,t[:1]+nt));n+=1
 gate='if nr == SYS_EXIT_GROUP {\n    return false\n}\nif nr == SYS_BRK {\n    return false\n}\ntrue'
 assert not preflight(dict(b,**{'user.gate_call':gate}),t),'exit_group exempt';n+=1
 for bad in (gate.replace('SYS_EXIT_GROUP','SYS_EXIT'),gate.replace('if nr == SYS_EXIT_GROUP {\n    return false\n}\n','')):
  assert any('exit_group passes the gate' in w for w in preflight(dict(b,**{'user.gate_call':bad}),t)),bad;n+=1
 assert not preflight(b,t[:1]),'sigprocmask alone';n+=1
 g=dict(name='s',serve='owncall_call(nr, a0, a1, 0, word(f, W_RSP))',call='signal.sigaltstack(a3, r0, a1)',binds=('word(f, W_RSP)','a0','a1'))
 assert not binds_why(g),binds_why(g);n+=1
 for bad in (dict(g,serve='owncall_call(nr, a0, a1, word(f, W_RSP), 0)'),dict(g,serve='owncall_call(nr, a0, a1, 0)'),dict(g,call='signal.sigaltstack(a2, r0, a1)')):assert binds_why(bad),bad;n+=1
 sb=dict(b,**{'user.serve':'owncall_call(nr, a0, a1, 0, word(f, W_RSP))'});assert any('no argument binding' in w for w in preflight(sb,t[:1]+[dict(ROW,serve='owncall_call(nr, a0, a1, 0, word(f, W_RSP))')]));n+=1
 l='\n'.join('const '+k+': u64 = '+str(v) for k,v in {'CPU_WORDS':167,'RS_WAIT_ACTIVE':56,'PER_PAGE':3,'PAGES':22}.items())+'\npub fn gap_restart() {\n restart_armed\n wr(own(c, RS_WAIT_ACTIVE), rd(own(c, CALL)))\n gap(us)\n wr(own(c, RS_WAIT_ACTIVE), 0)\n}\npub fn restart_active(c:u64) -> u64 { 0 }\n'
 w='put_s(base, n, "mmrestart keys")\nlet key = lockled.restart_active(q)'
 assert not wait_why(l,w);n+=1
 for token in ('restart_armed','wr(own(c, RS_WAIT_ACTIVE), rd(own(c, CALL)))','wr(own(c, RS_WAIT_ACTIVE), 0)'):assert wait_why(l.replace(token,'missing'),w),token;n+=1
 assert wait_why(l,w+'\nif lockled.restart_active(q) == 15 {');assert wait_why(l.replace('= 167','= 168'),w);assert wait_why(l,'mmsigmask waiting ');n+=3
 good=OBSERVER+'    do { look(); yield(); } while(more());\n    return 0;\n}\n'
 probe='\n'.join(TOKENS)+'\n'+good+'\n'.join('    { "%s", %d, %d, f, g },'%(r['name'],r['nr'],int(r['out'])) for r in t)+'\n'
 d='owncall: pax.smpdebug pax.brkgap=100000 pax.entrygap=400000\n--kind owncall --smp "$n" --lockled';m='#include "owncall-probe.h"\nrow_owncall();'
 assert not layout_why(probe,d,m,t),layout_why(probe,d,m,t);n+=1
 for s in TOKENS:assert layout_why(probe.replace(s,'missing'),d,m,t),s;n+=1
 for bad in (probe.replace('yield();','nap(1000000);'),probe.replace(good,''),probe+'if(!ex_pin(1)) exit_group(121);\n',probe+'sc(NR_KILL,child,SIGKILL,0);\n',probe.replace('{ "x", 9, 1,','{ "x", 10, 1,'),probe.replace('    { "x", 9, 1, f, g },\n','')):
  assert layout_why(bad,d,m,t);n+=1
 assert layout_why(probe,'',m,t) and layout_why(probe,d,'',t);n+=1
 # pax#1055: the end's store after the miss branch, a bound of TRIES, the forced miss off
 early=probe.replace('OC->end=1\n','').replace(ARMED,'OC->end=1\n'+ARMED)
 assert early!=probe and any('before it is armed' in w for w in layout_why(early,d,m,t));n+=1
 for bad in (probe.replace('#define OC_FORCE_MISS 0','#define OC_FORCE_MISS 1'),probe.replace('#define OC_TRIES %d'%TRIES,'#define OC_TRIES 1')):
  assert bad!=probe and layout_why(bad,d,m,t),bad[:40];n+=1
 assert any('tries bound' in w for w in layout_why(probe.replace('#define OC_TRIES %d'%TRIES,'#define OC_TRIES %d0'%TRIES),d,m,t));n+=1
 # the end at once after the look: a dump, a delay or a wait between them is red, by name
 for loud,name in (('oc_dump(c->name,ended,"inwait");','oc_dump('),('oc_spin(3000);','oc_spin('),('(void)await(&OC->returned,5000);','await(')):
  bad=probe.replace('OC->end=1\n',loud+'\nOC->end=1\n')
  assert bad!=probe and any(w.startswith('a print or a delay between the look and the end: ') and name in w for w in layout_why(bad,d,m,t)),name;n+=1
 assert not layout_why(probe.replace('OC->end=1\n','OC->end=1\noc_dump(c->name,ended,"inwait");\n'),d,m,t),'a dump after the end';n+=1
 print('PASS OWNCALL-SELFTEST: one table; sigprocmask and entry order, routing, closed held work and notification after release; per-key wait evidence; probe table bound to real boots; the arguments serve passes bound through the entry to the held work; '+str(n)+' controls')

if __name__=='__main__':
 cmd=sys.argv[1:2]
 if cmd==['--selftest']:selftest();sys.exit(0)
 root=pathlib.Path(sys.argv[2]);names=', '.join(r['name'] for r in TABLE)
 if cmd==['preflight']:
  why=preflight(bodies(root));label='MM-OWNCALL-PREFLIGHT';ok='each of '+names+' takes and revalidates its caller word before any input, output or effect, resolves afresh after a wait, and releases before any notification; the arguments serve passes reach the held work in their slots; a group\'s end made in one kernel lock hold'
 elif cmd==['wait']:
  d=root/'tests/mpx6-smp.d';why=wait_why((d/'lockled.lu').read_text(),(d/'testwords.lu').read_text());label='OWNCALL-WAIT';ok='each processor inside the marked pre-effect retry gap shows its own call key; marker cleared; no new physical pages'
 elif cmd==['layout']:
  p=root/'tests/mpx6-smp.d/owncall-probe.h';why=layout_why(p.read_text() if p.is_file() else '',(root/'tests/mpx6-smp').read_text(),(root/'tests/mpx6-smp.d/probe.c').read_text());label='OWNCALL-PROBE-LAYOUT';ok='each of '+names+' driven into a bounded shared-mm hold and seen by its own key; observer yields, nothing pinned, ended in place by its group only once armed, in at most '+str(TRIES)+' tries'
 else:raise SystemExit('owncall.py preflight|wait|layout ROOT, or --selftest')
 print(('FAIL ' if why else 'PASS ')+label+': '+('; '.join(why) if why else ok));sys.exit(bool(why))
