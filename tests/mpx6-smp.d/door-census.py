"""Static entry, fallback and claim lifetime rules independent of a boot's timing."""
import pathlib
import re
import runpy
import sys


# Only a locked last return may authorize a new fast entry. A grant is
# revoked by a switch, reuse, attach or reach. Keep even the owner-only
# setters here: a new writer has to be classified before it can pass.
SLOT_WRITERS = {
    'pend':'clear raise_thread discard take_signal',
    'gpend':'clear process_ends exec_alone raise_group discard take_signal',
    'stopped':'clear exec_alone stop_proc job_signal continue_proc',
    'sigmask':'clear set_self_sigmask clone_current clone_thread suspend_current',
    'tracer':'clear exec_alone zombie trace_me trace_release_owned trace_inherit trace_death trace_bind trace_detach',
    'threads':'clear start_thread process_ends end_thread clone_current clone_thread exec_alone trace_exit_thread',
    'owns':'clear reap start_thread own_borrowed clone_current clone_thread exec_alone exec_current',
    'vparent':'clear own_borrowed release_vfork exec_alone vfork_wait trace_vfork_link',
    'lead':'clear start_thread clone_current clone_thread exec_alone',
    'rst': ('wake_sleepers clear sleep_current block_input end_others end_with end_thread block_pipe_until '
            'block_pipe_eintr wait_child syscall_begins self_wait futex_wait futex_wake self_rewound suspend_current trace_exit_thread'),
    'state': ('wake_urgent wake_sleepers run_next preempt switched clear sleep_current block_input kick start reap '
              'start_thread yield sleep wait_down_to wait_pid_or_down wake_kmain thread_gone finish wake_waiter '
              'end_others release_vfork end_with end_thread clone_current clone_thread exec_alone vfork_wait '
              'block_pipe_until block_pipe_eintr wake_obj wake_pipes block_net wait_child yield_current futex_wait '
              'futex_wake interrupt unpark park_current suspend_current resuspend trace_park trace_resume trace_exit_thread'),
}
TRACE_WRITERS = {
    'inject_sig':'signal.on_return trace.request_signal',
    'exit_pending':'sched.trace_resume sched.trace_group_exit sched.take_exit_stop sched.trace_exit_thread trace.before_exit',
    'initial':'sched.trace_resume sched.trace_inherit trace.initial_stop',
    'pend':'trace.signal_stop trace.pending_stop',
    'control':('sched.trace_inherit sched.trace_bind sched.trace_interrupt sched.trace_detach sched.trace_group_exit '
               'trace.exec_stop trace.exception trace.event_stop trace.signal_stop_now trace.syscall_stop '
               'trace.syscall_return trace.request_signal trace.fault_stop'),
    'phase':('sched.trace_inherit signal.enter trace.exec_stop trace.exception trace.syscall_enter trace.syscall_return '
             'trace.async_snapshot trace.fault_stop trace.blocked_view user.pax_trace_resume_syscall'),
}


def writers(b):
    why=[]
    for field, names in SLOT_WRITERS.items():
        pattern = re.compile(r'put_field\([^,]+,\s*offset_of\(Thread, '+field+r'\),')
        changed = {k for k,v in b.items() if pattern.search(v)} ^ {'sched.'+k for k in names.split()}
        if changed:why.append(f'{field}: review {sorted(changed)}')
    for field,names in TRACE_WRITERS.items():
        changed = {k for k,v in b.items() if 'trace_state.set_'+field+'(' in v} ^ set(names.split())
        if changed:why.append(f'{field}: review {sorted(changed)}')
    return why


def checks(b):
    errors = {row: [] for row in ('MM-CENSUS', 'DOOR-REACH', 'RETURN-WORK', 'FS-CLEAR')}
    def need(row, key, *marks):
        s=b.get(key,'')
        for mark in marks:
            if mark not in s:
                errors[row].append(key + ': missing or out of order ' + mark)
                return
            s=s.partition(mark)[2]
    need('DOOR-REACH', 'interrupts.pax_interrupt', 'user.door(', 'klock.enter()', 'if completed', 'signal.on_return(')
    need('MM-CENSUS', 'user.door', 'sched.door_ready()', 'sched.mm_try_door()', 'files.door(', 'sched.mm_give(', 'sched.door_ready()')
    need('MM-CENSUS','sched.mm_try_door','door_reserved(', 'tlb.try_mm(', 'door_reserved(', 'mm_give(')
    need('MM-CENSUS','tlb.try_mm','.atomic_cas(', 'Order.acquire', 'percpu.MM_HELD')
    for mark,owner in [('tlb.try_mm(', 'sched.mm_try_door'), ('sched.mm_try_door(', 'user.door')]:
        hits = [k for k,v in b.items() for _ in range(v.count(mark))]
        if hits != [owner]:errors['MM-CENSUS'].append(f'{mark} called from {hits}')
    need('RETURN-WORK','user.hand_back','sched.door_publish(', 'sched.ambient_park()', 'klock.leave_at_resume()')
    for key, mark in [('reach','smp.resched('),('trace_bind','offset_of(Thread, tracer)'),('clear','offset_of(Thread, state)'),
                      ('run_next','put_slot_word(from, W_CPU, 0)')]:
        need('RETURN-WORK','sched.'+key,'door_revoke(',mark)
    for key, mark in [('raise_group','poke(l)'), ('raise_thread','poke(l)'), ('poke','reach(t)'),
                      ('trace_interrupt','reach(s)'),('stop_proc','reach_sent(t)'),('trace_group_exit','reach(t)')]:
        need('RETURN-WORK','sched.'+key,mark)
    need('RETURN-WORK','sched.door_publish','Thread, state','Thread, lead','Thread, threads','Thread, owns','Thread, vparent',
         'Thread, tracer','Thread, stopped','Thread, pend','Thread, gpend','Thread, rst','trace_state.inject_sig(',
         'trace_state.initial(', 'trace_state.control(', 'trace_state.pend_sig(', 'trace_state.exit_pending(', 'Order.release')
    need('DOOR-REACH','files.door','fsword.lock()', 'door_file(', 'fsword.unlock(')
    need('DOOR-REACH','files.door_file','O_MEMORY','claimed(', 'door_')
    for fn in ('user.file_io_call','user.stat_call','user.transfer_call','user.seek_call'):
        s=b.get(fn,'');start=s.find('files.claim(');end=s.find('files.unclaim(')
        if start<0 or end<=start or s.count('files.claim(')!=1 or s.count('files.unclaim(')!=1 or re.search(r'\breturn\b|klock\.|sched\.mm_(?:give|restart)',s[start:end]):
            errors['FS-CLEAR'].append(fn+': no single-exit claim')
    need('FS-CLEAR','files.unclaim','fsword.lock()', 'transfer_in = 0','transfer_out = 0','fsword.unlock(')
    # Inactive claims need no cleanup. Once active, neither error nor WAIT
    # may bypass the two zero stores or split publication from release.
    release = b.get('files.unclaim','').partition('if !active { return }')[2]
    if not release or 'return' in release or release.count('transfer_in = 0') != 1 or release.count('transfer_out = 0') != 1:
        errors['FS-CLEAR'].append('an active claim can escape cleanup')
    for fn in ('sendfile','copy_file_range','splice'):
        need('FS-CLEAR','user.transfer_call','files.'+fn+'(')
    # Include one-line bodies. Stop at lower-layer primitives with their own rules.
    todo=['files.door_file']; seen=set()
    while todo:
        k=todo.pop()
        if k in seen:continue
        seen.add(k)
        for mod,name in re.findall(r'(?<![.\w])(?:(\w+)\.)?(\w+)\(',b.get(k,'')):
            mod=mod or k.split('.')[0]; dst=mod+'.'+name
            if mod in ('files','tree','uaccess') and dst in b:
                todo.append(dst)
            elif dst in b and not (dst in ('frames.hhdm','tlb.answer','timer.ticks','paging.live','paging.user_ok_write',
                    'paging.translate','paging.leaf','sched.require_door_mm','panic.fail','fsword.held','testwords.fs_count_up',
                    'testwords.stat_kind','testwords.door_chunk','testwords.door_match')):
                errors['DOOR-REACH'].append(k+' -> '+dst)
    return errors


def main(root):
    lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    b={'.'.join(k):'\n'.join(c for _,c in v[2]).partition('{')[2] for k,v in lib['functions'](root).items()}
    err=checks(b)
    err['RETURN-WORK'].extend(writers(b))
    assert writers({**b, 'sched.unreviewed':'put_field(t, offset_of(Thread, pend), 1)'})
    for row,why in err.items():
        print(('FAIL' if why else 'PASS'),row,'file door:', '; '.join(why[:5]) or 'entry and lifetime rules')
    if any(err.values()):return 1
    for key,mark,row in [('sched.trace_bind','door_revoke(', 'RETURN-WORK'),('user.door','sched.mm_try_door(', 'MM-CENSUS'),
                         ('user.file_io_call','files.unclaim(', 'FS-CLEAR'),('files.door','fsword.lock()', 'DOOR-REACH')]:
        assert checks({**b,key:b[key].replace(mark,'lost(')})[row]
    print('PASS DOOR-CENSUS controls')
    return 0


if __name__=='__main__':sys.exit(main(pathlib.Path(sys.argv[1])))
