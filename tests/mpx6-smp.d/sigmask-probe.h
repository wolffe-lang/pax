/* Shared-mm rt_sigprocmask contention: all forcing evidence is explicit. */
#define SM_GAP_CANARY 0x5105facebadc0001ul
#define SM_BIT (1ul << (SIGUSR1 - 1))
struct sm_shared {
    volatile U ready, go, started, stop, returned, ending, end;
    volatile U old, mask;
    volatile L ret;
};
struct sm_stats { U waits, refused, stale, active; };
static struct sm_shared *SM;
static int sm_stats_read(struct sm_stats *s) {
    if (readfile("/proc/pax-klock", klock_buf, sizeof klock_buf) <= 0) return 0;
    int ok=1;
    const char *r=ex_find(klock_buf,"mmrestart waits "), *a=ex_find(klock_buf,"mmsigmask waiting ");
    s->waits=ex_field(r,"waits ",&ok);s->refused=ex_field(r," refused ",&ok);s->stale=ex_field(r," stale ",&ok);s->active=ex_field(a,"waiting ",&ok);
    return ok;
}
static void sm_dump(const char *tag) {
    struct ln b,e;b.n=e.n=0;
    ls(&b,"SMP-SIGMASK-PROC ");ls(&b,tag);ls(&b," begin");lc(&b,0);
    ls(&e,"SMP-SIGMASK-PROC ");ls(&e,tag);ls(&e," end");lc(&e,0);
    klock_dump(b.b,e.b);
}
static void sm_spin(U ms) { U end=rdtsc()+cycles_of_ms(ms);while(rdtsc()<end) {} }
/* The kernel ignores sched_setaffinity, so nothing here is pinned; the scheduler runs the holder, the caller and this
   observer on separate processors. The observer stays runnable and yields between looks: a sleeper waits for a timer
   tick the waiting caller's processor may be the one to give (exec-probe.h's builders, the same). */
static int sm_wait_active(void) {
    U end=rdtsc()+cycles_of_ms(1200);
    do { struct sm_stats s;if(sm_stats_read(&s)&&s.active) return 1;yield(); } while(rdtsc()<end);
    return 0;
}
static void sm_holder(void *unused) {
    (void)unused;
    U base=page_up((U)brk_to(0)),top=base+16*4096ul;
    brk_to(base);SM->ready=1;
    while(!SM->go) yield();
    SM->started=1;
    if((U)brk_to(top)!=top) exit_group(122); /* bounded pax.brkgap with the shared mm word held */
    while(!SM->stop) yield();
    brk_to(base);
}
/* The ended round's caller is ended in place by its own group, as MEM-RESTART's are: this sibling's exit_group once the
   parent has seen the caller inside the gap. A kill from outside the group is acted on only at the caller's return to
   user, after its copy, so it could never show a refusal. */
static void sm_ender(void *unused) {
    (void)unused;
    while(!SM->end) yield();
    exit_group(5);
}
/* rt_sigprocmask has FOUR arguments: always pass the kernel's eight-byte sigset size. */
static L sm_call(U how,const U *set,volatile U *old,U size) {
    return sc6(NR_SIGPROCMASK,how,(L)set,(L)old,size,0,0);
}
static U sm_current(void) { U v=~0ul;return sm_call(2,0,&v,8)==0 ? v : ~0ul; }
static void sm_validation(void) {
    U zero=0,bit=SM_BIT,saved=0,old=SM_GAP_CANARY;U good=0;
    L begin=sm_call(2,&zero,&saved,8);
    old=SM_GAP_CANARY;if(sm_call(0,&bit,&old,8)==0 && old==0 && sm_current()==bit) good++;
    old=SM_GAP_CANARY;if(sm_call(1,&bit,&old,8)==0 && old==bit && sm_current()==0) good++;
    if(sm_call(0,(U *)1,(U *)1,7)==-22 && sm_current()==0) good++;
    if(sm_call(99,(U *)1,0,8)==-14 && sm_current()==0) good++;
    old=SM_GAP_CANARY;if(sm_call(99,&bit,&old,8)==-22 && old==SM_GAP_CANARY && sm_current()==0) good++;
    if(sm_call(0,&bit,(U *)1,8)==-14 && sm_current()==0) good++;
    old=SM_GAP_CANARY;if(sm_call(99,0,&old,8)==0 && old==0 && sm_current()==0) good++;
    if(sm_call(2,0,(U *)1,8)==-14 && sm_current()==0) good++;
    int restored=begin==0 && sm_call(2,&saved,0,8)==0 && sm_current()==saved;
    struct ln l;l.n=0;ls(&l,"SMP-SIGMASK validation checks 8 good ");ld(&l,good);ls(&l," restored ");ld(&l,restored);le(&l);
}
static void sm_child(void) {
    struct thr h,e;U zero=0;
    if(sm_call(2,&zero,0,8)!=0 || spawn(&h,sm_holder,0)<=0 || !await(&SM->ready,1000)) exit_group(123);
    if(SM->ending && spawn(&e,sm_ender,0)<=0) exit_group(125);
    SM->go=1;
    if(!await(&SM->started,1000)) exit_group(124);
    sm_spin(20); /* let the holder enter its bounded 100 ms brk island; missing overlap fails, never skips */
    SM->ret=sm_call(0,&(U){SM_BIT},&SM->old,8);
    sc(NR_GETPPID,RS_DISARM,0,0);
    SM->mask=sm_current();SM->returned=1;
    sm_call(2,&zero,0,8);SM->stop=1;join(&h);exit_group(0);
}
static void sm_round(int ended) {
    SM->ready=SM->go=SM->started=SM->stop=SM->returned=SM->end=0;SM->ending=(U)ended;SM->old=SM_GAP_CANARY;SM->mask=~0ul;SM->ret=-999;
    struct sm_stats before={0},after={0};sm_stats_read(&before);
    sm_dump(ended ? "ended-before" : "success-before");
    sc(NR_GETPPID,RS_ARM,0,0);
    L child=fork();if(child==0) sm_child();
    int seen=child>0 && sm_wait_active();int before_copy=seen && SM->old==SM_GAP_CANARY && SM->returned==0;
    sm_dump(ended ? "ended-inwait" : "success-inwait");
    U pulses=0;
    if(seen) for(int i=0;i<8;i++) { if(sc(NR_GETPID,0,0,0)>0) pulses++; }
    if(ended && child>0) SM->end=1; /* its group ends in place while the caller waits: status 0x500 */
    int status=-1;if(child>0) wait4(child,&status,0,0);
    sc(NR_GETPPID,RS_DISARM,0,0);
    U deadline=rdtsc()+cycles_of_ms(1500);
    do {
        if(sm_stats_read(&after) && !after.active && (!ended || after.refused>before.refused)) break;
        nap(1000000);
    } while(rdtsc()<deadline);
    sm_dump(ended ? "ended-after" : "success-after");
    struct ln l;l.n=0;ls(&l,ended ? "SMP-SIGMASK ended seen " : "SMP-SIGMASK success seen ");ld(&l,seen);ls(&l," before-copy ");ld(&l,before_copy);
    if(ended) { ls(&l," returned ");ld(&l,SM->returned);ls(&l," old ");lx(&l,SM->old); }
    else { ls(&l," pulses ");ld(&l,pulses);ls(&l," ret ");lsd(&l,SM->ret);ls(&l," old ");lx(&l,SM->old);ls(&l," mask ");lx(&l,SM->mask); }
    ls(&l," waits ");ld(&l,after.waits-before.waits);ls(&l," refused ");ld(&l,after.refused-before.refused);ls(&l," stale ");ld(&l,after.stale-before.stale);ls(&l," status ");lx(&l,(U)status);le(&l);
}
static void row_sigmask(void) {
    sm_validation();
    if(started_cpus<4) { struct ln l;l.n=0;ls(&l,"SMP-SIGMASK forced not-asked cpus ");ld(&l,started_cpus);le(&l); }
    else {
        SM=shared_page();if(failed_ret((L)SM)) { say("FAIL sigmask shared page");return; }
        nap(1500000000);sm_round(0);sm_round(1);
    }
    say("SMP-SIGMASK done");
}
