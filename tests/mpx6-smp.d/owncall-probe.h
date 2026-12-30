/* Own-space entry calls under shared-mm contention, one table (tests/mpx6-smp.d/owncall.py's): each call is driven
   into a bounded brk hold of its process's mm word and its wait is seen by its own key (the call's number + 1,
   testwords' `mmrestart keys`). All forcing evidence is explicit; tests/mpx6-smp.d/owncall-runtime.py reads it. */
#define OC_GAP_CANARY 0x5105facebadc0001ul
#define OC_BIT (1ul << (SIGUSR1 - 1))
#define OC_OUT 64
/* An ended round's tries to be armed (pax#1055; owncall.py's TRIES says why), and a control's switch alone: 1 makes
   each ended round's caller call after the hold, so no look can see it waiting. */
#define OC_TRIES 4
#define OC_FORCE_MISS 0
struct oc_shared {
    volatile U ready, go, started, held, stop, returned, ending, end, ok, back, endback, endtsc;
    volatile L ret;
    volatile U out[OC_OUT];
};
struct oc_stats { U waits, refused, stale, nkeys; U keys[16]; };
static struct oc_shared *OC;
static int oc_stats_parse(const char *buf,struct oc_stats *s) {
    int ok=1;
    const char *r=ex_find(buf,"mmrestart waits ");
    s->waits=ex_field(r,"waits ",&ok);s->refused=ex_field(r," refused ",&ok);s->stale=ex_field(r," stale ",&ok);
    const char *k=ex_find(buf,"mmrestart keys");
    if(!k) return 0;
    k+=sizeof "mmrestart keys" - 1;s->nkeys=0;
    while(*k==' ' && s->nkeys<16) {
        U v=0;int digits=0;k++;
        while(*k>='0' && *k<='9') { v=v*10+(U)(*k-'0');k++;digits=1; }
        if(!digits) break;
        s->keys[s->nkeys++]=v;
    }
    return ok;
}
static int oc_stats_read(struct oc_stats *s) {
    if (readfile("/proc/pax-klock", klock_buf, sizeof klock_buf) <= 0) return 0;
    return oc_stats_parse(klock_buf,s);
}
static int oc_has(const struct oc_stats *s,U key) { for(U i=0;i<s->nkeys;i++) if(s->keys[i]==key) return 1; return 0; }
static void oc_dump(const char *name,int ended,const char *phase) {
    struct ln b,e;b.n=e.n=0;
    ls(&b,"SMP-OWNCALL-PROC ");ls(&b,name);ls(&b,ended ? "-ended-" : "-success-");ls(&b,phase);ls(&b," begin");lc(&b,0);
    ls(&e,"SMP-OWNCALL-PROC ");ls(&e,name);ls(&e,ended ? "-ended-" : "-success-");ls(&e,phase);ls(&e," end");lc(&e,0);
    klock_dump(b.b,e.b);
}
static void oc_spin(U ms) { U end=rdtsc()+cycles_of_ms(ms);while(rdtsc()<end) {} }
/* The kernel ignores sched_setaffinity, so nothing here is pinned; the scheduler runs the holder, the caller and this
   observer on separate processors. The observer stays runnable and yields between looks: a sleeper waits for a timer
   tick the waiting caller's processor may be the one to give (exec-probe.h's builders, the same). */
static int oc_wait_key(U key) {
    U end=rdtsc()+cycles_of_ms(1200);
    do { struct oc_stats s;if(oc_stats_read(&s)&&oc_has(&s,key)) return 1;yield(); } while(rdtsc()<end);
    return 0;
}
static void oc_holder(void *unused) {
    (void)unused;
    U base=page_up((U)brk_to(0)),top=base+16*4096ul;
    brk_to(base);OC->ready=1;
    while(!OC->go) yield();
    OC->started=1;
    if((U)brk_to(top)!=top) exit_group(122); /* bounded pax.brkgap with the shared mm word held */
    OC->held=1; /* the hold is over */
    while(!OC->stop) yield();
    brk_to(base);
}
/* The ended round's caller is ended in place by its own group, as MEM-RESTART's are: this sibling's exit_group once the
   parent has seen the caller inside the gap. A kill from outside the group is acted on only at the caller's return to
   user, after its copy, so it could never show a refusal. */
static void oc_ender(void *unused) {
    (void)unused;
    while(!OC->end) yield();
    /* when, and whether the caller was back from its call (2) or not yet (1), read as late as can be before the end */
    OC->endtsc=rdtsc();OC->endback=1+OC->back;
    exit_group(5);
}
static int oc_untouched(void) { for(int j=0;j<OC_OUT;j++) if(OC->out[j]!=OC_GAP_CANARY) return 0; return 1; }
/* rt_sigprocmask has FOUR arguments: always pass the kernel's eight-byte sigset size. */
static L oc_sigmask(U how,const U *set,volatile U *old,U size) {
    return sc6(NR_SIGPROCMASK,how,(L)set,(L)old,size,0,0);
}
static U oc_current(void) { U v=~0ul;return oc_sigmask(2,0,&v,8)==0 ? v : ~0ul; }
static void oc_validation(void) {
    U zero=0,bit=OC_BIT,saved=0,old=OC_GAP_CANARY;U good=0;
    L begin=oc_sigmask(2,&zero,&saved,8);
    old=OC_GAP_CANARY;if(oc_sigmask(0,&bit,&old,8)==0 && old==0 && oc_current()==bit) good++;
    old=OC_GAP_CANARY;if(oc_sigmask(1,&bit,&old,8)==0 && old==bit && oc_current()==0) good++;
    if(oc_sigmask(0,(U *)1,(U *)1,7)==-22 && oc_current()==0) good++;
    if(oc_sigmask(99,(U *)1,0,8)==-14 && oc_current()==0) good++;
    old=OC_GAP_CANARY;if(oc_sigmask(99,&bit,&old,8)==-22 && old==OC_GAP_CANARY && oc_current()==0) good++;
    if(oc_sigmask(0,&bit,(U *)1,8)==-14 && oc_current()==0) good++;
    old=OC_GAP_CANARY;if(oc_sigmask(99,0,&old,8)==0 && old==0 && oc_current()==0) good++;
    if(oc_sigmask(2,0,(U *)1,8)==-14 && oc_current()==0) good++;
    int restored=begin==0 && oc_sigmask(2,&saved,0,8)==0 && oc_current()==saved;
    struct ln l;l.n=0;ls(&l,"SMP-OWNCALL validation checks 8 good ");ld(&l,good);ls(&l," restored ");ld(&l,restored);le(&l);
}
/* --- the table's calls: setup outside the hold, the call itself (its output in OC->out), and its check (result,
   output, and the effect seen once afterwards) --- */
static void oc_none(void) {}
static void oc_mask_clear(void) { U z=0;oc_sigmask(2,&z,0,8); }
static L oc_sigprocmask(void) { return oc_sigmask(0,&(U){OC_BIT},&OC->out[0],8); }
static int oc_sigprocmask_ok(L r) { return r==0 && OC->out[0]==0 && oc_current()==OC_BIT; }
/* sigaltstack: an alternate stack set into the hold; the old one (none: SS_DISABLE) out, the new one read back. */
#define OC_NR_SIGALTSTACK 131
#define OC_SS_DISABLE 2
static unsigned char oc_altstack[8192];
static L oc_sigaltstack(void) { U ss[3]={ (U)oc_altstack, 0, sizeof oc_altstack };return sc(OC_NR_SIGALTSTACK,ss,&OC->out[0],0); }
static int oc_sigaltstack_ok(L r) {
    U cur[3]={ ~0ul, ~0ul, ~0ul };
    return r==0 && OC->out[0]==0 && OC->out[1]==OC_SS_DISABLE && OC->out[2]==0 && sc(OC_NR_SIGALTSTACK,0,cur,0)==0 &&
           cur[0]==(U)oc_altstack && cur[1]==0 && cur[2]==sizeof oc_altstack;
}
/* rt_sigaction: SIGUSR2 set to SIG_IGN into the hold; the old action (SIG_DFL, all four words zero) out, the new one read
   back. */
#define OC_SIG_IGN 1ul
static L oc_rt_sigaction(void) { U act[4]={ OC_SIG_IGN, 0, 0, 0 };return sc6(NR_SIGACTION,SIGUSR2,(L)act,(L)&OC->out[0],8,0,0); }
static int oc_rt_sigaction_ok(L r) {
    U cur[4]={ ~0ul, ~0ul, ~0ul, ~0ul };
    return r==0 && OC->out[0]==0 && OC->out[1]==0 && OC->out[2]==0 && OC->out[3]==0 && OC->out[4]==OC_GAP_CANARY &&
           sc6(NR_SIGACTION,SIGUSR2,0,(L)cur,8,0,0)==0 && cur[0]==OC_SIG_IGN;
}
/* readlink and readlinkat: /proc/self/exe's text (the probe's own path, thirteen bytes, no NUL) out; the bytes past it
   untouched. */
#define OC_NR_READLINK 89
#define OC_NR_READLINKAT 267
#define OC_AT_FDCWD (-100L)
static const char oc_exe[]="/bin/smpprobe";
static L oc_readlink(void) { return sc(OC_NR_READLINK,"/proc/self/exe",OC->out,8*OC_OUT); }
static L oc_readlinkat(void) { return sc6(OC_NR_READLINKAT,OC_AT_FDCWD,(L)"/proc/self/exe",(L)OC->out,8*OC_OUT,0,0); }
static int oc_exe_ok(L r) {
    const volatile unsigned char *b=(const volatile unsigned char *)OC->out;
    if(r!=(L)(sizeof oc_exe-1)) return 0;
    for(U j=0;j<sizeof oc_exe-1;j++) if(b[j]!=(unsigned char)oc_exe[j]) return 0;
    return OC->out[2]==OC_GAP_CANARY;
}
/* getcwd: the working directory and its NUL out, as the parent read it before any round; the word past it untouched. */
#define OC_NR_GETCWD 79
static char oc_cwd[256];
static L oc_cwd_n;
static L oc_getcwd(void) { return sc(OC_NR_GETCWD,OC->out,8*OC_OUT,0); }
static int oc_getcwd_ok(L r) {
    const volatile char *b=(const volatile char *)OC->out;
    if(r<2 || r!=oc_cwd_n || r>8*OC_OUT-8 || b[r-1]!=0) return 0;
    for(L j=0;j<r;j++) if(b[j]!=oc_cwd[j]) return 0;
    return OC->out[(r+7)/8]==OC_GAP_CANARY;
}
/* sched_getaffinity: eight bytes, the processors that run threads (as the parent read it before any round, CPU 0's bit
   set) out; the word past it untouched. */
static U oc_aff;
static L oc_getaffinity(void) { return sc(NR_GETAFFINITY,0,8,OC->out); }
static int oc_getaffinity_ok(L r) { return r==8 && (oc_aff&1) && OC->out[0]==oc_aff && OC->out[1]==OC_GAP_CANARY; }
/* prctl's names: PR_SET_NAME sets the thread's name into the hold (no output; read back afterwards); PR_GET_NAME writes a
   name set before the hold, NUL-padded to sixteen bytes; the word past it untouched. */
#define OC_NR_PRCTL 157
#define OC_PR_SET_NAME 15
#define OC_PR_GET_NAME 16
static int oc_name_is(const char *want) {
    U got[2]={ ~0ul, ~0ul };
    if(sc(OC_NR_PRCTL,OC_PR_GET_NAME,got,0)!=0) return 0;
    const unsigned char *b=(const unsigned char *)got;U j=0;
    for(;want[j];j++) if(b[j]!=(unsigned char)want[j]) return 0;
    for(;j<16;j++) if(b[j]!=0) return 0;
    return 1;
}
static L oc_set_name(void) { return sc(OC_NR_PRCTL,OC_PR_SET_NAME,"oc-set-name",0); }
static int oc_set_name_ok(L r) { return r==0 && oc_name_is("oc-set-name"); }
static void oc_pre_get_name(void) { sc(OC_NR_PRCTL,OC_PR_SET_NAME,"oc-get-name",0); }
static L oc_get_name(void) { return sc(OC_NR_PRCTL,OC_PR_GET_NAME,OC->out,0); }
static int oc_get_name_ok(L r) {
    static const char want[16]="oc-get-name";
    const volatile unsigned char *b=(const volatile unsigned char *)OC->out;
    if(r!=0) return 0;
    for(int j=0;j<16;j++) if(b[j]!=(unsigned char)want[j]) return 0;
    return OC->out[2]==OC_GAP_CANARY;
}
/* uname: six 65-byte fields (390 bytes) out, sysname "PAX" and machine "x86_64" each NUL-ended; the word past them
   untouched. */
#define OC_NR_UNAME 63
static L oc_uname(void) { return sc(OC_NR_UNAME,OC->out,0,0); }
static int oc_field_is(U at,const char *want) {
    const volatile unsigned char *b=(const volatile unsigned char *)OC->out+at;U j=0;
    for(;want[j];j++) if(b[j]!=(unsigned char)want[j]) return 0;
    return b[j]==0;
}
static int oc_uname_ok(L r) { return r==0 && oc_field_is(0,"PAX") && oc_field_is(260,"x86_64") && OC->out[49]==OC_GAP_CANARY; }
struct oc_call { const char *name; U nr; int out; void (*pre)(void); L (*call)(void); int (*check)(L ret); };
static const struct oc_call OC_CALLS[] = {
    { "sigprocmask", 14, 1, oc_mask_clear, oc_sigprocmask, oc_sigprocmask_ok },
    { "sigaltstack", 131, 1, oc_none, oc_sigaltstack, oc_sigaltstack_ok },
    { "rt-sigaction", 13, 1, oc_none, oc_rt_sigaction, oc_rt_sigaction_ok },
    { "readlink", 89, 1, oc_none, oc_readlink, oc_exe_ok },
    { "readlinkat", 267, 1, oc_none, oc_readlinkat, oc_exe_ok },
    { "getcwd", 79, 1, oc_none, oc_getcwd, oc_getcwd_ok },
    { "sched-getaffinity", 204, 1, oc_none, oc_getaffinity, oc_getaffinity_ok },
    { "prctl-set-name", 157, 0, oc_none, oc_set_name, oc_set_name_ok },
    { "prctl-get-name", 157, 1, oc_pre_get_name, oc_get_name, oc_get_name_ok },
    { "uname", 63, 1, oc_none, oc_uname, oc_uname_ok },
};
#define OC_N ((int)(sizeof OC_CALLS / sizeof OC_CALLS[0]))
static void oc_reset(int ended) {
    OC->ready=OC->go=OC->started=OC->held=OC->stop=OC->returned=OC->end=OC->ok=0;OC->ending=(U)ended;OC->ret=-999;OC->back=OC->endback=OC->endtsc=0;
    for(int j=0;j<OC_OUT;j++) OC->out[j]=OC_GAP_CANARY;
}
/* Once, unforced, at every processor count: the call's own result, output and effect. */
static void oc_plain(int i) {
    const struct oc_call *c=&OC_CALLS[i];
    oc_reset(0);
    L child=fork();
    if(child==0) { c->pre();OC->ret=c->call();OC->ok=(U)c->check(OC->ret);OC->returned=1;exit_group(0); }
    int status=-1;if(child>0) wait4(child,&status,0,0);
    struct ln l;l.n=0;ls(&l,"SMP-OWNCALL ");ls(&l,c->name);ls(&l," plain ok ");ld(&l,child>0 && status==0 && OC->returned && OC->ok);le(&l);
}
static void oc_child(int i) {
    struct thr h,e;U zero=0;
    if(oc_sigmask(2,&zero,0,8)!=0 || spawn(&h,oc_holder,0)<=0 || !await(&OC->ready,1000)) exit_group(123);
    if(OC->ending && spawn(&e,oc_ender,0)<=0) exit_group(125);
    OC_CALLS[i].pre();
    OC->go=1;
    if(!await(&OC->started,1000)) exit_group(124);
    oc_spin(20); /* let the holder enter its bounded 100 ms brk island; missing overlap fails, never skips */
    if(OC_FORCE_MISS && OC->ending && !await(&OC->held,2000)) exit_group(126); /* a control's: call after the hold */
    OC->ret=OC_CALLS[i].call();OC->back=1; /* back from the call: the ender reads this as it ends the group */
    sc(NR_GETPPID,RS_DISARM,0,0);
    OC->ok=(U)OC_CALLS[i].check(OC->ret);OC->returned=1;
    OC->stop=1;join(&h);exit_group(0);
}
/* pax#1055: an ended round is ended only once armed, its caller seen waiting by its key within the look, so that its
   group's end lands while it waits. A try whose look missed ends nothing: its caller runs to its own end, the try says
   whether a restart wait was counted while it ran (`mmrestart waits` is the kernel's total, any caller's, so a counted
   wait does not show that this caller waited), and the round starts again with a fresh child, at most OC_TRIES tries
   in all (owncall.py's TRIES, and why that bound); a round never armed says so in its own line. The armed try prints
   the round's usual dumps and line, read when they are due and printed after its child ended, so a missed try leaves
   no dump behind. The end follows the look at once: the round reads the wait once more into a buffer (its `inwait`
   dump), ends the group if that read still shows the caller's key, and only then prints anything; a caller gone by
   that read is a missed try too (`not waiting at the end`). Under KVM the dump printed between the look and the end
   took a median 233 ms of a 252 ms hold, and most failing rounds' callers had returned before their end was sent.
   The ended line says how long that read took (`read-us`), how long after its end the end was sent
   (`end-after-seen-us`), and the ender's own time and view as it ended the group: when, from the read's end, and
   whether the caller was back from its call by then (`ender-after-seen-us`, `caller-back`; `ender none` when the
   group exited by itself first). Under emulation the read itself takes 3 to 55 ms, which is no gap the kernel could
   act in, so it is never counted as one. A caller still waiting by that read, not yet back when its group was ended,
   and returning anyway is the refusal's red with the time beside it. A success round, whose caller runs to its own end,
   looks again in the same way and as often: a hosted runner's look missed a caller that had waited (`seen 0 ... waits
   1`). Its missed try says whether the call's result was right as well, for it was made like any other, and a round whose
   every look missed says `success not seen waiting in N tries`. OC_FORCE_MISS (a control's alone) makes the ended caller call after the hold. */
static char oc_before[16384],oc_inwait[16384];
static void oc_miss(const struct oc_call *c,int ended,int t,L child,const struct oc_stats *before,int at_end) {
    int status=-1;if(child>0) wait4(child,&status,0,0);
    sc(NR_GETPPID,RS_DISARM,0,0);
    struct oc_stats after=*before;oc_stats_read(&after);
    struct ln l;l.n=0;ls(&l,"SMP-OWNCALL ");ls(&l,c->name);ls(&l,ended ? " ended try " : " success try ");ld(&l,(U)t);ls(&l,at_end ? " " "not waiting at the end" ": waits " : " " "not seen" ": waits ");ld(&l,after.waits-before->waits);
    ls(&l," refused ");ld(&l,after.refused-before->refused);ls(&l," returned ");ld(&l,OC->returned);if(!ended) { ls(&l," ok ");ld(&l,OC->ok); }ls(&l," status ");lx(&l,(U)status);
    /* the count is the kernel's total; a caller gone by the end was seen at the look, so that reason never says its key
       was never seen */
    ls(&l,after.waits==before->waits ? ", no restart wait counted" : at_end ? ", a restart wait counted" : ", a restart wait counted, its key never seen");le(&l);
}
/* what `oc_dump` prints, of a read made and kept earlier */
static void oc_kept(const char *name,int ended,const char *phase,char *buf,L n) {
    struct ln b,e;b.n=e.n=0;
    ls(&b,"SMP-OWNCALL-PROC ");ls(&b,name);ls(&b,ended ? "-ended-" : "-success-");ls(&b,phase);ls(&b," begin");lc(&b,0);
    ls(&e,"SMP-OWNCALL-PROC ");ls(&e,name);ls(&e,ended ? "-ended-" : "-success-");ls(&e,phase);ls(&e," end");lc(&e,0);
    klock_say(b.b,e.b,buf,n);
}
static void oc_round(int i,int ended) {
    const struct oc_call *c=&OC_CALLS[i];U key=c->nr+1;
    for(int t=1;t<=OC_TRIES;t++) {
        oc_reset(ended);
        struct oc_stats before={0},after={0};oc_stats_read(&before);
        L nb=readfile("/proc/pax-klock",oc_before,sizeof oc_before);
        sc(NR_GETPPID,RS_ARM,0,0);
        L child=fork();if(child==0) oc_child(i);
        int seen=child>0 && oc_wait_key(key);
        if(!seen) { oc_miss(c,ended,t,child,&before,0);continue; }
        U pulses=0,gap=0;
        /* the wait read once more, kept, and at once what the round does while that read still shows the key */
        U t0=rdtsc();U t1;struct oc_stats w={0};
        L ni=readfile("/proc/pax-klock",oc_inwait,sizeof oc_inwait);t1=rdtsc(); /* the read's end: the times run from here */
        if(!(ni>0 && oc_stats_parse(oc_inwait,&w) && oc_has(&w,key))) { oc_miss(c,ended,t,child,&before,1);continue; }
        int before_copy=oc_untouched() && OC->returned==0;
        if(ended) {
            OC->end=1; /* its group ends in place while the caller waits: status 0x500 */
            gap=us_of(rdtsc()-t1);
        } else for(int k=0;k<8;k++) { if(sc(NR_GETPID,0,0,0)>0) pulses++; }
        int status=-1;if(child>0) wait4(child,&status,0,0);
        sc(NR_GETPPID,RS_DISARM,0,0);
        oc_kept(c->name,ended,"before",oc_before,nb);
        oc_kept(c->name,ended,"inwait",oc_inwait,ni);
        U deadline=rdtsc()+cycles_of_ms(1500);
        do {
            if(oc_stats_read(&after) && !oc_has(&after,key) && (!ended || after.refused>before.refused)) break;
            nap(1000000);
        } while(rdtsc()<deadline);
        oc_dump(c->name,ended,"after");
        struct ln l;l.n=0;ls(&l,"SMP-OWNCALL ");ls(&l,c->name);ls(&l,ended ? " ended seen " : " success seen ");ld(&l,seen);ls(&l," before-copy ");ld(&l,before_copy);
        if(ended) { ls(&l," returned ");ld(&l,OC->returned);ls(&l," untouched ");ld(&l,oc_untouched()); }
        else { ls(&l," pulses ");ld(&l,pulses);ls(&l," ret ");lsd(&l,OC->ret);ls(&l," ok ");ld(&l,OC->ok); }
        ls(&l," waits ");ld(&l,after.waits-before.waits);ls(&l," refused ");ld(&l,after.refused-before.refused);ls(&l," stale ");ld(&l,after.stale-before.stale);ls(&l," status ");lx(&l,(U)status);
        if(ended) {
            ls(&l," read-us ");ld(&l,us_of(t1-t0));ls(&l," end-after-seen-us ");ld(&l,gap);
            /* the ender's own time and view as it ended the group; none when the group exited by itself first */
            if(OC->endback) { ls(&l," ender-after-seen-us ");ld(&l,OC->endtsc>t1 ? us_of(OC->endtsc-t1) : 0);ls(&l," caller-back ");ld(&l,OC->endback-1); }
            else ls(&l," ender none");
        }
        le(&l);
        return;
    }
    struct ln l;l.n=0;ls(&l,"SMP-OWNCALL ");ls(&l,c->name);ls(&l,ended ? " ended not armed in " : " success not seen waiting in ");ld(&l,OC_TRIES);ls(&l," tries");le(&l);
}
static void row_owncall(void) {
    OC=shared_page();if(failed_ret((L)OC)) { say("FAIL owncall shared page");return; }
    oc_validation();
    oc_cwd_n=sc(OC_NR_GETCWD,oc_cwd,sizeof oc_cwd,0); /* getcwd's expected text, read once outside every round */
    if(sc(NR_GETAFFINITY,0,8,&oc_aff)!=8) oc_aff=0; /* and sched_getaffinity's mask */
    for(int i=0;i<OC_N;i++) oc_plain(i);
    if(started_cpus<4) { struct ln l;l.n=0;ls(&l,"SMP-OWNCALL forced not-asked cpus ");ld(&l,started_cpus);le(&l); }
    else {
        nap(1500000000);
        for(int i=0;i<OC_N;i++) { oc_round(i,0);if(OC_CALLS[i].out) oc_round(i,1); }
    }
    say("SMP-OWNCALL done");
}
