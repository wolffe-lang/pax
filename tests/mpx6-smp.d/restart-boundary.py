#!/usr/bin/env python3
"""Static pre-effect retry shape, complementary to runtime restart probes."""
import copy,os,pathlib,re,runpy,shutil,subprocess,sys,tempfile

def judge(fns):
    required=(('user','mm_take_restart'),('user','stat_call'),('user','stat_nr'),('sched','mm_snapshot'),('sched','mm_same'),('user','dispatch'),('sched','mm_restart'))
    missing=['.'.join(k) for k in required if k not in fns]
    if missing:return ['missing '+', '.join(missing)]
    bodies={k:'\n'.join(c for _,c in fns[k][2][1:]) for k in required}
    retry=bodies[('sched','mm_restart')];same=bodies[('sched','mm_same')];snap=bodies[('sched','mm_snapshot')]
    stat=bodies[('user','stat_call')];selector=bodies[('user','stat_nr')];why=[]
    if 'sched.mm_restart()' not in bodies[('user','mm_take_restart')]:why.append('missing shared retry delegation')
    ordered=('mm_snapshot(s)','mm_same(s, tid, lead, owner, otid, cr3, epoch)',
             'mm_try(s)','klock.give_for_call()','mm_wait_free(h, g, t)',
             'klock.take_after_call()','ambient_resume()')
    positions=[retry.find(x) for x in ordered]
    if any(p<0 for p in positions) or positions!=sorted(positions):why.append('retry order')
    if retry.count('mm_same(s, tid, lead, owner, otid, cr3, epoch)')!=2:why.append('missing round/fallback revalidation')
    for token in ('field(s, offset_of(Thread, pid)) != tid','field(s, offset_of(Thread, lead)) != lead',
                  'field(s, offset_of(Thread, state)) != RUNNING','slot_word(s, W_CPU) != percpu.index() + 1',
                  'mm_owner(s) != owner','field(owner, offset_of(Thread, pid)) != otid',
                  'field(s, offset_of(Thread, cr3)) != cr3','paging.live() != cr3',
                  'field(lead, offset_of(Thread, trace_epoch)) != epoch'):
        if token not in same:why.append('missing identity check '+token)
    if 'klock.held_here()' not in snap or 'klock.held_here()' not in same:why.append('unlocked identity access')
    fields=('SYS_FSTAT','SYS_STAT','SYS_LSTAT','SYS_NEWFSTATAT','SYS_STATX','SYS_GETDENTS64')
    if any(x not in selector for x in fields) or selector.count('SYS_')!=len(fields):why.append('changed selector')
    pos=[stat.find(x) for x in ('mm_take_restart(nr)','let a = area()','let pml4 = paging.live()','files.','sched.mm_give(w, saved)')]
    if any(p<0 for p in pos) or pos!=sorted(pos):why.append('stat acquisition/effect/release order')
    if 'dispatch(' in stat or 'klock.give_for_call()' in stat:why.append('broad dispatch or off-lock filesystem work')
    route=bodies[('user','dispatch')]
    marks=[route.find(x) for x in ('if stat_nr(nr)','return stat_call(nr, r0, a1, a2, a3, a4)','let a = area()')]
    if any(n<0 for n in marks) or marks!=sorted(marks):why.append('missing pre-resolution dispatch binding')
    return why

def ledger_part(part):
    marks=[part.find(x) for x in ('testwords.ledger_gave_call()','klock.give_for_call()',
          'mm_wait_free(h, g, t)','let t0 = testwords.ledger_now()','klock.take_after_call()',
          'testwords.ledger_retook(t0)','ambient_resume()')]
    if any(n<0 for n in marks) or marks!=sorted(marks):return ['missing or misordered restart ledger retag']
    if 'lockled.mm_offwait' in part:return ['non-memory retries pollute memory-entry counters']
    return []


def ledger_shape(root):
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('ledger-patch.py')))
    with tempfile.TemporaryDirectory() as td:
        stage=pathlib.Path(td)
        for rel in lib['FILES']:
            dst=stage/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/rel,dst)
        run=subprocess.run(['git','apply',str((root/'tests/mpx6-smp.d/ledger.patch').resolve())],cwd=stage,
                           env={**os.environ,'GIT_CEILING_DIRECTORIES':td},text=True,capture_output=True)
        if run.returncode:return ['restart ledger patch does not apply']
        text=(stage/'kernel/sched/sched.lu').read_text()
        if 'pub fn mm_restart(' not in text:return ['missing instrumented retry']
        part=text[text.index('pub fn mm_restart('):];part=part[:part.index('\n}')]
        why=ledger_part(part)
        helpers=(root/'tests/mpx6-smp.d/testwords.lu').read_text()
        restore=re.search(r'^pub fn ledger_retook\(.*?^}',helpers,re.M|re.S)
        keyed=re.search(r'^fn ledger_retake_key\(.*?^}',helpers,re.M|re.S)
        if not restore or 'let key = cget(c, C_KEY)' not in restore[0] or 'ledger_retake_key(c, key, t0)' not in restore[0] or 'K_OTHER' in restore[0]:
            why.append('retake lost the prior entry key')
        if not keyed or 'open_hold(c, key, now)' not in keyed[0]:why.append('retake did not reopen the original class')
        return why



def selftest():
    assert judge({})
    # These fixtures are independent of the checkout: a deliberately broken
    # plant must pass the checker's selftest and fail its named tree row.
    text={
        ('user','mm_take_restart'): 'sched.mm_restart()',
        ('sched','mm_restart'): """mm_snapshot(s)
mm_same(s, tid, lead, owner, otid, cr3, epoch)
mm_try(s)
klock.give_for_call()
mm_wait_free(h, g, t)
klock.take_after_call()
ambient_resume()
mm_same(s, tid, lead, owner, otid, cr3, epoch)""",
        ('user','stat_call'): """mm_take_restart(nr)
let a = area()
let pml4 = paging.live()
files.fstat(a, pml4, a0, a1)
sched.mm_give(w, saved)""",
        ('user','stat_nr'): 'nr == SYS_FSTAT || nr == SYS_STAT || nr == SYS_LSTAT || nr == SYS_NEWFSTATAT || nr == SYS_STATX || nr == SYS_GETDENTS64',
        ('user','dispatch'): """if stat_nr(nr) {
return stat_call(nr, r0, a1, a2, a3, a4)
}
let a = area()""",
        ('sched','mm_snapshot'): 'klock.held_here()',
        ('sched','mm_same'): """klock.held_here()
field(s, offset_of(Thread, pid)) != tid
field(s, offset_of(Thread, lead)) != lead
field(s, offset_of(Thread, state)) != RUNNING
slot_word(s, W_CPU) != percpu.index() + 1
mm_owner(s) != owner
field(owner, offset_of(Thread, pid)) != otid
field(s, offset_of(Thread, cr3)) != cr3
paging.live() != cr3
field(lead, offset_of(Thread, trace_epoch)) != epoch""",
    }
    fns={k:('kernel/'+k[0]+'/'+k[0]+'.lu',1,[(1,'fn '+k[1]+'() {'),(2,v),(3,'}')]) for k,v in text.items()}
    assert not judge(fns),judge(fns)
    cases=0
    for key,old,new in (
        (('user','mm_take_restart'),'sched.mm_restart()','sched.mm_take(0)'),
        (('sched','mm_restart'),'mm_same(s, tid, lead, owner, otid, cr3, epoch)','true'),
        (('sched','mm_restart'),'mm_wait_free(h, g, t)','not_the_wait(h, g, t)'),
        (('user','stat_nr'),'nr == SYS_FSTAT','nr == SYS_WRITE'),
        (('user','stat_call'),'mm_take_restart(nr)','sched.mm_take(sched.self_slot())'),
        (('user','stat_call'),'let a = area()','let a = dispatch()'),
        (('user','dispatch'),'return stat_call(nr, r0, a1, a2, a3, a4)','return 0'),
        (('sched','mm_same'),'field(s, offset_of(Thread, pid)) != tid','false'),
        (('sched','mm_same'),'field(s, offset_of(Thread, lead)) != lead','false'),
        (('sched','mm_same'),'field(s, offset_of(Thread, state)) != RUNNING','false'),
        (('sched','mm_same'),'slot_word(s, W_CPU) != percpu.index() + 1','false'),
        (('sched','mm_same'),'mm_owner(s) != owner','false'),
        (('sched','mm_same'),'field(owner, offset_of(Thread, pid)) != otid','false'),
        (('sched','mm_same'),'field(s, offset_of(Thread, cr3)) != cr3','false'),
        (('sched','mm_same'),'paging.live() != cr3','false'),
        (('sched','mm_same'),'field(lead, offset_of(Thread, trace_epoch)) != epoch','false')):
        modified=copy.deepcopy(fns);rel,line,body=modified[key];text='\n'.join(c for _,c in body[1:]);assert old in text
        modified[key]=(rel,line,[body[0],(line+1,text.replace(old,new,1))])
        assert judge(modified),(key,old);cases+=1
    hooks=('testwords.ledger_gave_call()','klock.give_for_call()','mm_wait_free(h, g, t)',
           'let t0 = testwords.ledger_now()','klock.take_after_call()','testwords.ledger_retook(t0)','ambient_resume()')
    part='\n'.join(hooks);assert not ledger_part(part)
    for hook in hooks:assert ledger_part(part.replace(hook,''))
    assert ledger_part(part+'\nlockled.mm_offwait(tw, round)')
    print(f'PASS MM-RESTART-BOUNDARY-SELFTEST: synthetic green, absent implementation, {cases} negative mutations and 8 ledger controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    root=pathlib.Path(sys.argv[1]).resolve()
    why=judge(lib['functions'](root))
    if not why:why+=ledger_shape(root)
    print(('FAIL' if why else 'PASS')+' MM-RESTART-BOUNDARY: '+('; '.join(why) if why else 'selected stat/directory entry retries before effects and revalidates caller, owner and space'))
    sys.exit(1 if why else 0)
