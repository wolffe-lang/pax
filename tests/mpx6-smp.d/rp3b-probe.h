/* px259 (Car 3b): the return permit, through the dispatch's one test answer (tests/mpx6-smp.d/rp3b-stage.py: getppid
   with 0x5105fd24 is answered 0 before the kernel lock, its permit held open a1 cycles between compute and commit).
   The test words count the watched thread's tries by outcome and stamp its duty writes (tests/mpx6-smp.d/testwords.lu's
   RP_*); tests/mpx6-smp.d/rp3b-runtime.py decides RPERMIT-RACE and RPERMIT-END from these lines:
   - race:   a holder on processor 1 loops on the test answer (200,000 cycles a try) for 2 s while this thread, on
             processor 2, sends it SIGUSR1 and wakes a third thread parked on processor 1 (a RESCHED there). The
             holder's SA_SIGINFO handler reads the interrupted RIP: at the return of its SYSCALL (R), after the one
             instruction that follows it (N), or elsewhere;
   - traced: a child process's thread on processor 1 loops on the test answer; this process seizes it with
             PTRACE_O_TRACEEXIT; a sibling calls exit_group(7); the traced thread's tries after the seize, its
             PTRACE_EVENT_EXIT stop, the child's status;
   - end:    a child process's thread holds 2,000,000-cycle tries; a sibling, on processor 2, calls exit_group(9)
             once it sees the looper inside a try (its look, bounded at 2 s); a try whose end met no held try and no
             fault is printed as missed and tried again with a fresh child, at most RP_END_TRIES tries (an end never
             held in them says so: a forcing failure); the held try's counts, the status;
   - veto:   (Car 3c) the journal veto set, 200 tries; cleared, 200 more;
   - untraced: a forked process's own main thread (no tracer; fork records its creating thread in its trace record
             for its life) makes 1,000 tries; every thread's counters (19..29) read around it (RPERMIT-UNTRACED);
   - counts: 100 tries whose compute refuses (a1 = RP_REFUSE), then, read last and in this order, every thread's tries
             by outcome since the boot (the test words' counters 19..29: the `all` line) and /proc/pax-cpus' `fast`
             line, the dispatch's own counts (RPERMIT-COUNTS). */
#define RP_ANSWER 0x5105fd24L
#define RP_GET 0x5105fd25L
#define RP_WATCH 0x5105fd26L
enum { RP_TRIES, RP_COMMITTED, RP_REVOKED, RP_REFUSED, RP_BAD, RP_DUTIES, RP_REF_TRACER, RP_REF_PENDING, RP_REF_OTHER,
       RP_WATCHED, RP_LAST, RP_REF_VETO,
       /* the witness (testwords.lu's counters 12..18): duty writes at the open, at the commit, returned at the commit,
          returned; early and late commits; the longest stamp-to-return of a duty write, its writer's own TSC */
       RP_OPEN_SEQ, RP_PRE_SEQ, RP_PRE_DONE, RP_DONE, RP_EARLY, RP_LATE, RP_GAPMAX,
       /* every thread's tries, never reset: committed, revoked, then refused by cause 1 to 9 */
       RP_ALL_COMMITTED, RP_ALL_REVOKED, RP_ALL_REFUSED };
#define RP_VETO 0x5105fd27L
/* The end's tries (rp3b-runtime.py's TRIES: a missed end is the row's exposure, one chance a try, missed in 2 of 22
   hosted boots before the look), and two switches a control alone sets: RP_END_LOOK 0 sends the end without its look
   in one try (the probe before it); RP_END_SPIN the end's tries' window in cycles. */
#define RP_END_TRIES 4
#define RP_END_LOOK 1
#define RP_END_SPIN 2000000
#define RP_REFUSE 0x5105fd28L
static const char *const rp_causes[] = { "pending", "tracer", "step", "ended", "call", "trace", "resched", "veto",
                                         "waiters" };
static volatile U rp_stop, rp_iters, rp_r, rp_n, rp_other, rp_sigs, rp_wword, *rp_shared;
extern char rp_ret_r[], rp_ret_n[];
static __attribute__((noinline)) L rp_call(U spin) {
    L r;
    __asm__ volatile("mov $110, %%eax\n\tsyscall\n.globl rp_ret_r\nrp_ret_r:\n\tnop\n.globl rp_ret_n\nrp_ret_n:\n"
                     : "=a"(r) : "D"(RP_ANSWER), "S"(spin) : "rcx", "r11", "memory");
    return r;
}
static L rp_get(U i) { return sc(NR_GETPPID, RP_GET, i, 0); }
/* the witness's four, at the end of the race and end lines */
static void rp_witness(struct ln *l) {
    ls(l, " early "); ld(l, rp_get(RP_EARLY)); ls(l, " late "); ld(l, rp_get(RP_LATE)); ls(l, " returned ");
    ld(l, rp_get(RP_DONE)); ls(l, " gapmax "); ld(l, rp_get(RP_GAPMAX));
}
static void rp_pin(U cpu) { U m = 1UL << cpu; sc(NR_SETAFFINITY, 0, 8, &m); }
static void rp_usr1(int sig, void *info, void *uc) {
    (void)sig; (void)info;
    U rip = *(U *)((char *)uc + 168); /* uc_mcontext.gregs[REG_RIP] */
    if (rip == (U)rp_ret_r) rp_r++; else if (rip == (U)rp_ret_n) rp_n++; else rp_other++;
    rp_sigs++;
}
static void rp_holder(void *unused) {
    (void)unused;
    rp_pin(1);
    struct ksa a = { (void (*)(int))rp_usr1, 0x14000004ul, smp_restorer, 0 }; /* SA_RESTORER | SA_RESTART | SA_SIGINFO */
    sc6(NR_SIGACTION, SIGUSR1, (L)&a, 0, 8, 0, 0);
    sc(NR_GETPPID, RP_WATCH, 0, 0);
    while (!rp_stop) { rp_call(200000); rp_iters++; }
}
static void rp_parker(void *unused) {
    (void)unused;
    /* Its stop must be stored into rp_wword itself, the word it waits on (row_rp3b does): a wait released only by a
       flag beside its futex word can park after the last wake and stay parked. */
    rp_pin(1);
    while (!rp_stop) sc6(NR_FUTEX, (L)&rp_wword, 0x80, 0, 0, 0, 0); /* FUTEX_WAIT_PRIVATE on 0 */
}
static void rp_looper(void *unused) {
    (void)unused;
    rp_pin(1);
    sc(NR_GETPPID, RP_WATCH, 0, 0);
    rp_shared[0] = (U)gettid();
    for (;;) { rp_shared[4] = rp_shared[1] + 1; rp_call(rp_shared[2]); rp_shared[1]++; }
}
/* a child process: one looper thread on processor 1 ([4] its tries begun, [1] those returned); the main thread waits
   for the word at [3], then exit_group. With look, the main thread waits on processor 2 until the looper is inside a
   try ([4] > [1]), at most 2 s, and says at [5] whether it saw one (1) or not (2), ending the group either way. */
static L rp_child_at(U spin, int code, int look) {
    rp_shared[0] = rp_shared[1] = rp_shared[3] = rp_shared[4] = rp_shared[5] = 0;
    rp_shared[2] = spin;
    L pid = fork();
    if (pid == 0) {
        struct thr t;
        if (look) rp_pin(2);
        if (spawn(&t, rp_looper, 0) < 0) exit_group(170);
        while (!rp_shared[3]) yield();
        if (look) {
            U give_up = rdtsc() + cycles_of_ms(2000);
            while (rp_shared[4] <= rp_shared[1] && rdtsc() < give_up) {}
            rp_shared[5] = rp_shared[4] > rp_shared[1] ? 1 : 2;
        }
        exit_group(code);
    }
    return pid;
}
static L rp_child(U spin, int code) { return rp_child_at(spin, code, 0); }
/* veto (Car 3c): the journal veto set, 200 tries; cleared, 200 more */
static void rp_veto(struct ln *l) {
    if (sc(NR_GETPPID, RP_VETO, 1, 0) == -38) {
        say("SMP-RP3B veto absent: the kernel answered ENOSYS");
        return;
    }
    sc(NR_GETPPID, RP_WATCH, 0, 0);
    for (int i = 0; i < 200; i++) rp_call(20000);
    U c1 = rp_get(RP_COMMITTED), v1 = rp_get(RP_REF_VETO);
    sc(NR_GETPPID, RP_VETO, 0, 0);
    for (int i = 0; i < 200; i++) rp_call(20000);
    ls(l, "SMP-RP3B veto set-tries 200 refused-veto "); ld(l, v1); ls(l, " committed-while-set "); ld(l, c1);
    ls(l, " committed-after-clear "); ld(l, rp_get(RP_COMMITTED) - c1); le(l);
}
/* untraced: a forked process's main thread, untraced, 1,000 tries: refused for a trace word none (fork's bookkeeping
   is no duty of the locked return), committed almost all; the counters of every thread read around it */
static U rp_refused_all(void) {
    U t = 0;
    for (int c = 0; c < 9; c++) t += rp_get(RP_ALL_REFUSED + c);
    return t;
}
static void rp_untraced(struct ln *l) {
    U c0 = rp_get(RP_ALL_COMMITTED), v0 = rp_get(RP_ALL_REVOKED), f0 = rp_refused_all(), t0 = rp_get(RP_ALL_REFUSED + 5);
    L pid = fork();
    if (pid == 0) {
        for (int i = 0; i < 1000; i++) rp_call(2000);
        exit_group(11);
    }
    int st = -1;
    wait4(pid, &st, 0, 0);
    ls(l, "SMP-RP3B untraced tries 1000 committed "); ld(l, rp_get(RP_ALL_COMMITTED) - c0);
    ls(l, " revoked "); ld(l, rp_get(RP_ALL_REVOKED) - v0); ls(l, " refused "); ld(l, rp_refused_all() - f0);
    ls(l, " refused-trace "); ld(l, rp_get(RP_ALL_REFUSED + 5) - t0); ls(l, " status "); lsd(l, st); le(l);
}
/* counts: 100 tries whose compute refuses; then every thread's tries by outcome and the dispatch's own counts, no try
   between the two reads */
static void rp_counts(struct ln *l) {
    for (int i = 0; i < 100; i++) rp_call(RP_REFUSE);
    ls(l, "SMP-RP3B all committed "); ld(l, rp_get(RP_ALL_COMMITTED)); ls(l, " revoked "); ld(l, rp_get(RP_ALL_REVOKED));
    for (int c = 0; c < 9; c++) { lc(l, ' '); ls(l, rp_causes[c]); lc(l, ' '); ld(l, rp_get(RP_ALL_REFUSED + c)); }
    ls(l, " compute-tries 100"); le(l);
    L n = readfile("/proc/pax-cpus", pbuf, sizeof pbuf);
    const char *e = n > 0 ? pbuf + n : pbuf, *s = n > 0 ? find(pbuf, e, "\nfast answers ") : 0;
    if (!s) {
        say("SMP-RP3B fast missing: no `fast` line in /proc/pax-cpus");
        return;
    }
    ls(l, "SMP-RP3B ");
    for (s++; s < e && *s != '\n'; s++) lc(l, *s);
    le(l);
}
static void row_rp3b(void) {
    struct ln l;
    l.n = 0;
    if (sc(NR_GETPPID, RP_ANSWER, 0, 0) == -38) {
        say("SMP-RP3B absent: the kernel answered ENOSYS");
        return;
    }
    rp_shared = map(4096, PROT_RW, MAP_SHARED_ANON);
    if ((L)rp_shared < 0) exit_group(171);
    rp_pin(2);
    struct thr h, w;
    rp_stop = 0;
    rp_wword = 0;
    if (spawn(&h, rp_holder, 0) < 0 || spawn(&w, rp_parker, 0) < 0) exit_group(172);
    while (!h.tid || !w.tid) yield();
    U until = rdtsc() + 6000000000UL, sent = 0; /* about 2 s at 3 GHz */
    while (rdtsc() < until) {
        sc(NR_TGKILL, getpid(), h.tid, SIGUSR1);
        sc6(NR_FUTEX, (L)&rp_wword, 0x81, 1, 0, 0, 0); /* FUTEX_WAKE_PRIVATE: a RESCHED to processor 1 */
        sent++;
        U t = rdtsc() + 150000;
        while (rdtsc() < t) {}
    }
    rp_stop = 1;
    /* The stop goes into the waited word before the last wake. A parker past its rp_stop check, not yet counted and
       parked, then reads 1 at its final compare and returns; with the word unchanged it would park after a wake that
       found no one, and stay there. */
    __atomic_store_n((volatile int *)&rp_wword, 1, __ATOMIC_SEQ_CST);
    sc6(NR_FUTEX, (L)&rp_wword, 0x81, 1, 0, 0, 0);
    join(&h);
    join(&w);
    ls(&l, "SMP-RP3B race tries "); ld(&l, rp_get(RP_TRIES)); ls(&l, " committed "); ld(&l, rp_get(RP_COMMITTED));
    ls(&l, " revoked "); ld(&l, rp_get(RP_REVOKED)); ls(&l, " refused "); ld(&l, rp_get(RP_REFUSED));
    ls(&l, " bad "); ld(&l, rp_get(RP_BAD)); ls(&l, " duties "); ld(&l, rp_get(RP_DUTIES));
    ls(&l, " pending "); ld(&l, rp_get(RP_REF_PENDING)); ls(&l, " rip-r "); ld(&l, rp_r); ls(&l, " rip-n ");
    ld(&l, rp_n); ls(&l, " rip-other "); ld(&l, rp_other); ls(&l, " signals "); ld(&l, rp_sigs); ls(&l, " sent ");
    ld(&l, sent); ls(&l, " iters "); ld(&l, rp_iters); rp_witness(&l); le(&l);
    /* traced: seize the child's looper with PTRACE_O_TRACEEXIT, then the child's exit_group(7) */
    L pid = rp_child(200000, 7);
    while (!rp_shared[0] || rp_shared[1] < 10) yield();
    L tid = (L)rp_shared[0];
    L sz = ptrace(PTRACE_SEIZE, tid, 0, 0x40);
    U at = rp_get(RP_COMMITTED), mark = rp_shared[1];
    while (rp_shared[1] < mark + 10) yield();
    rp_shared[3] = 1;
    int st = 0, event = 0;
    L got = wait4(tid, &st, 0x40000000, 0); /* __WALL: the looper's PTRACE_EVENT_EXIT stop */
    if (got == tid && (st >> 8) == (5 | (6 << 8))) event = 1;
    U after = rp_get(RP_COMMITTED), tracer = rp_get(RP_REF_TRACER);
    ptrace(17, tid, 0, 0); /* PTRACE_DETACH */
    int cs = -1;
    wait4(pid, &cs, 0, 0);
    ls(&l, "SMP-RP3B traced seize "); lsd(&l, sz); ls(&l, " committed-at-seize "); ld(&l, at);
    ls(&l, " committed-after "); ld(&l, after); ls(&l, " refused-tracer "); ld(&l, tracer); ls(&l, " event ");
    ld(&l, (U)event); ls(&l, " status "); lsd(&l, cs); le(&l);
    /* end: a sibling's exit_group(9) while the looper holds 2,000,000-cycle tries, sent once it is seen inside one. A
       try whose end met no held try (none revoked) and no fault (no early commit, every duty write returned, the
       child's status exit_group(9)) asked the kernel nothing: printed as missed and tried again with a fresh child
       (the looper's RP_WATCH starts its counts from zero). A held try, or one with a fault, prints the end line and
       ends the phase, so a fault is never tried away. */
    int tries = RP_END_LOOK ? RP_END_TRIES : 1, held = 0;
    for (int t = 1; t <= tries && !held; t++) {
        pid = rp_child_at(RP_END_SPIN, 9, RP_END_LOOK);
        while (!rp_shared[0] || rp_shared[1] < 3) yield();
        rp_shared[3] = 1;
        cs = -1;
        wait4(pid, &cs, 0, 0);
        U revoked = rp_get(RP_REVOKED), duties = rp_get(RP_DUTIES);
        held = !RP_END_LOOK || revoked || rp_get(RP_EARLY) || rp_get(RP_DONE) != duties || cs != 9 << 8;
        if (held) ls(&l, "SMP-RP3B end committed ");
        else { ls(&l, "SMP-RP3B endtry "); ld(&l, (U)t); ls(&l, " missed committed "); }
        ld(&l, rp_get(RP_COMMITTED)); ls(&l, " revoked "); ld(&l, revoked); ls(&l, " bad "); ld(&l, rp_get(RP_BAD));
        ls(&l, " duties "); ld(&l, duties); ls(&l, " status "); lsd(&l, cs); rp_witness(&l);
        if (!held) {
            ls(&l, " look "); ld(&l, rp_shared[5]); ls(&l, " back "); ld(&l, (U)(rp_shared[4] == rp_shared[1]));
        }
        le(&l);
    }
    if (!held) { ls(&l, "SMP-RP3B endtry none held in "); ld(&l, (U)tries); ls(&l, " tries"); le(&l); }
    rp_veto(&l);
    rp_untraced(&l);
    rp_counts(&l);
}
