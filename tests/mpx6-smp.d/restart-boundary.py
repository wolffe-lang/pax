#!/usr/bin/env python3
"""Static pre-effect retry shape, complementary to runtime restart probes."""
import copy,os,pathlib,runpy,shutil,subprocess,sys,tempfile

def judge(fns):
    required=(('user','mm_take_restart'),('user','stat_call'),('user','stat_nr'),('sched','mm_snapshot'),('sched','mm_same'))
    missing=['.'.join(k) for k in required if k not in fns]
    if missing:return ['missing '+', '.join(missing)]
    bodies={k:'\n'.join(c for _,c in fns[k][2][1:]) for k in required}
    retry=bodies[('user','mm_take_restart')];same=bodies[('sched','mm_same')];snap=bodies[('sched','mm_snapshot')]
    stat=bodies[('user','stat_call')];selector=bodies[('user','stat_nr')];why=[]
    ordered=('sched.mm_snapshot(s)','sched.mm_same(s, tid, lead, owner, otid, cr3, epoch)',
             'sched.mm_try(s)','klock.give_for_call()','sched.mm_wait_free(h, g, t)',
             'klock.take_after_call()','sched.ambient_resume()')
    positions=[retry.find(x) for x in ordered]
    if any(p<0 for p in positions) or positions!=sorted(positions):why.append('retry order')
    if retry.count('sched.mm_same(s, tid, lead, owner, otid, cr3, epoch)')!=2:why.append('missing round/fallback revalidation')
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
    return why

def ledger_shape(root):
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('ledger-patch.py')))
    with tempfile.TemporaryDirectory() as td:
        stage=pathlib.Path(td)
        for rel in lib['FILES']:
            dst=stage/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/rel,dst)
        run=subprocess.run(['git','apply',str((root/'tests/mpx6-smp.d/ledger.patch').resolve())],cwd=stage,
                           env={**os.environ,'GIT_CEILING_DIRECTORIES':td},text=True,capture_output=True)
        if run.returncode:return ['restart ledger patch does not apply']
        text=(stage/'kernel/user/user.lu').read_text()
        if 'fn mm_take_restart(' not in text:return ['missing instrumented retry']
        part=text[text.index('fn mm_take_restart('):];part=part[:part.index('\n}')]
        marks=[part.find(x) for x in ('testwords.ledger_gave_call()','klock.give_for_call()',
              'sched.mm_wait_free(h, g, t)','let t0 = testwords.ledger_now()','klock.take_after_call()',
              'testwords.ledger_took_sys(nr, t0)','sched.ambient_resume()')]
        if any(n<0 for n in marks) or marks!=sorted(marks):return ['missing or misordered restart ledger retag']
        if 'lockled.mm_offwait' in part:return ['non-memory retries pollute memory-entry counters']
    return []


def selftest():
    assert judge({})
    root=pathlib.Path(__file__).resolve().parents[2]
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')));fns=lib['functions'](root)
    assert not judge(fns),judge(fns)
    cases=0
    for key,old,new in (
        (('user','mm_take_restart'),'sched.mm_same(s, tid, lead, owner, otid, cr3, epoch)','true'),
        (('user','mm_take_restart'),'sched.mm_wait_free(h, g, t)','not_the_wait(h, g, t)'),
        (('user','stat_nr'),'nr == SYS_FSTAT','nr == SYS_WRITE'),
        (('user','stat_call'),'mm_take_restart(nr)','sched.mm_take(sched.self_slot())'),
        (('user','stat_call'),'let a = area()','let a = dispatch()'),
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
    assert not ledger_shape(root),ledger_shape(root)
    print(f'PASS MM-RESTART-BOUNDARY-SELFTEST: real green source, absent implementation, {cases} negative mutations and ledger retag')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    root=pathlib.Path(sys.argv[1]).resolve()
    why=judge(lib['functions'](root))
    if not why:why+=ledger_shape(root)
    print(('FAIL' if why else 'PASS')+' MM-RESTART-BOUNDARY: '+('; '.join(why) if why else 'selected stat/directory entry retries before effects and revalidates caller, owner and space'))
    sys.exit(1 if why else 0)
