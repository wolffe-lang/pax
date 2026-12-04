#!/usr/bin/env python3
"""Static pre-effect retry shape, complementary to runtime restart probes."""
import pathlib,runpy,sys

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

def selftest():
    # A real green source is tested by the tree row; absent implementations
    # must never be interpreted as an unrequested proof.
    assert judge({}) and judge({('user','stat_call'):('kernel/user/user.lu',1,[])})
    print('PASS MM-RESTART-BOUNDARY-SELFTEST: absent and incomplete implementations are red')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    why=judge(lib['functions'](pathlib.Path(sys.argv[1])))
    print(('FAIL' if why else 'PASS')+' MM-RESTART-BOUNDARY: '+('; '.join(why) if why else 'selected stat/directory entry retries before effects and revalidates caller, owner and space'))
    sys.exit(1 if why else 0)
