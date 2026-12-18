/* pax#734: a thread's exit(2) inside a sibling's bounded hold of its space's mm word. Each round: a holder grows its
   break 16 pages (a test kernel's `pax.brkgap`: the word held off the kernel lock for the gap), an exiter with a
   clear-child-tid word calls exit(0) 10 ms after the holder's call began, and a joiner parked on that word returns.
   The probe prints raw values; tests/mpx6-smp.d/exitoff-runtime.py decides MM-EXIT-OFFLOCK and MEM-EXIT-CTID (and,
   from the race rounds below, MEM-EXIT-RACE).
   `mmspin ... other` (testwords' /proc/pax-klock) sums the mm spins under the kernel lock of calls of class 0, sys 60
   among them: its change over a round bounds the exit's spin. Nothing between the two reads waits on the word but the
   exiter: the main thread polls with sched_yield, the joiner is parked before the holder starts. */
#define XO_ROUNDS 64
#define XO_CANARY 0x5105e817
#define XO_NEG_ETIMEDOUT (-110)
struct xo_shared {
    volatile U ready, go, started, held, h_ret, t_exit, j_ret, j_woken, j_eagain, j_other, j_seen;
    volatile L j_second;
    volatile U j_canary;
    struct thr h, t, j;
};
static struct xo_shared *XO;
static int xo_spin_read(U *v) {
    if (readfile("/proc/pax-klock", klock_buf, sizeof klock_buf) <= 0) return 0;
    int ok = 1;
    const char *r = ex_find(klock_buf, "mmspin mem ");
    *v = ex_field(r, " other ", &ok);
    return ok;
}
static void xo_holder(void *unused) {
    (void)unused;
    U base = page_up((U)brk_to(0)), top = base + 16 * 4096ul;
    brk_to(base);
    XO->ready = 1;
    while (!XO->go) yield();
    XO->started = rdtsc();
    if ((U)brk_to(top) != top) exit_group(123); /* pax.brkgap: the word held off the kernel lock */
    XO->h_ret = rdtsc();
    brk_to(base);
    XO->held = 1;
}
static void xo_exiter(void *unused) {
    (void)unused;
    while (!XO->started) yield();
    U end = XO->started + cycles_of_ms(10);
    while (rdtsc() < end) {}
    XO->t_exit = rdtsc();
    exit_thread(0);
}
static void xo_joiner(void *unused) {
    (void)unused;
    volatile int *w = &XO->t.tid;
    XO->j_seen = 1;
    for (;;) {
        int v = *w;
        if (!v) break;
        int r = futex(w, FUTEX_WAIT, v);
        if (r == 0) XO->j_woken++;
        else if (r == -11) XO->j_eagain++;
        else XO->j_other++;
    }
    XO->j_ret = rdtsc();
    /* no second zero and no second wake: a canary in the word, waited on for 20 ms */
    *w = XO_CANARY;
    U ts[2] = { 0, 20000000ul };
    XO->j_second = sc6(NR_FUTEX, (L)w, FUTEX_WAIT, XO_CANARY, (L)ts, 0, 0);
    XO->j_canary = (U)(unsigned)*w;
}
static void xo_round(int k) {
    struct ln l;
    U b = 0, e = 0;
    int rb, re;
    char *p = (char *)XO;
    for (U i = 0; i < (U)((char *)&XO->h - p); i++) p[i] = 0;
    spawn(&XO->h, xo_holder, 0);
    spawn(&XO->t, xo_exiter, 0);
    if (!await(&XO->ready, 2000)) { say("FAIL exitoff holder not ready"); exit_group(124); }
    spawn(&XO->j, xo_joiner, 0);
    if (!await(&XO->j_seen, 2000)) { say("FAIL exitoff joiner not started"); exit_group(125); }
    nap(20000000); /* the joiner parks on the exiter's word */
    rb = xo_spin_read(&b);
    XO->go = 1;
    int done = await(&XO->held, 5000) && await(&XO->j_ret, 5000);
    re = xo_spin_read(&e);
    join(&XO->h);
    join(&XO->j);
    sc(NR_MUNMAP, XO->t.stack, STACK, 0); /* the exiter's word holds the canary now: not joined */
    l.n = 0;
    ls(&l, "SMP-EXITOFF round "); ld(&l, (U)k);
    ls(&l, " done "); ld(&l, (U)done);
    ls(&l, " read "); ld(&l, (U)(rb && re));
    ls(&l, " spin-cycles "); ld(&l, rb && re && e >= b ? e - b : 0);
    ls(&l, " wait-cycles "); ld(&l, XO->j_ret > XO->t_exit && XO->t_exit ? XO->j_ret - XO->t_exit : 0);
    ls(&l, " hold-cycles "); ld(&l, XO->h_ret > XO->started ? XO->h_ret - XO->started : 0);
    ls(&l, " exit-after-start "); ld(&l, XO->t_exit > XO->started ? XO->t_exit - XO->started : 0);
    ls(&l, " woken "); ld(&l, XO->j_woken);
    ls(&l, " eagain "); ld(&l, XO->j_eagain);
    ls(&l, " other "); ld(&l, XO->j_other);
    ls(&l, " second "); lsd(&l, XO->j_second);
    ls(&l, " canary "); lx(&l, XO->j_canary);
    le(&l);
}

/* MEM-EXIT-RACE: 8 rounds of each of three races, each round in a forked child: a holder H grows its break inside the
   test kernel's `pax.brkgap` hold, and an exiter T (clear-child-tid word) calls exit(0) inside it while the child's
   main thread M races it:
   - group: T 10 ms into the hold, then M's exit_group(5) 40 ms into it (inside T's wait);
   - exec:  M's execve of `/bin/smpprobe exitoff-image` (exits 7) 5 ms into the hold, T 15 ms into it;
   - unmap: M's munmap of the private page holding T's word 5 ms into the hold, and T's exit once M is waiting.
   For group and exec T's word is on this shared page: the parent parks on it (a 1 s timed FUTEX_WAIT), reads it at
   the wait's return, puts a canary in place of a zero and waits 20 ms on that, and reads it again after the child is
   gone. For unmap the word is private to the child: a joiner J there parks on it (1 s, timed) and never reads it.
   The unmap round's order is made, not timed (pax#910): M confirms J asleep in its wait (J's task status, `State: S`)
   before the hold; the parent reads the test ledger's `mmentry busy` count (memory-call entries that found their word
   busy or reserved for another thread) before the hold and lets T exit only once that count has moved, M's munmap
   then waiting with the word reserved for it (no other live thread held the reservation: J parked, T not yet in the
   kernel). An attempt where the count did not move before M's munmap returned (the host held M past the hold) is
   printed `formed 0`, T let go anyway, and the round tried again, three attempts at most. The probe prints raw values;
   exitoff-runtime.py decides. */
#define XR_ROUNDS 8
#define XR_ATTEMPTS 3 /* unmap: attempts a round until one is formed */
enum { XR_GROUP, XR_EXEC, XR_UNMAP };
static const char *const XR_NAMES[] = { "group", "exec", "unmap" };
struct xr_shared {
    volatile U ready, h_ready, parked, go, started, h_ret, t_exit, call, call_ret, j_seen, j_done, tid;
    volatile U pgo, t_go, j_parked, j_back; /* unmap: the parent's go after its count, T's release, J asleep, J back */
    volatile L unmapped, jwait;
    struct thr h, t, j; /* t: T's word for group and exec */
};
static struct xr_shared *XR;
static void xr_holder(void *unused) {
    (void)unused;
    U base = page_up((U)brk_to(0)), top = base + 16 * 4096ul;
    brk_to(base);
    XR->h_ready = 1;
    while (!XR->go) yield();
    XR->started = rdtsc();
    if ((U)brk_to(top) != top) exit_group(123); /* pax.brkgap: the word held off the kernel lock */
    XR->h_ret = rdtsc();
}
static void xr_exiter(void *ms) {
    while (!XR->started) yield();
    if ((U)ms) {
        U end = XR->started + cycles_of_ms((U)ms);
        while (rdtsc() < end) {}
    } else {
        while (!XR->t_go) yield(); /* unmap: let go by the parent, no call before it that takes the space's word */
    }
    XR->t_exit = rdtsc();
    exit_thread(0);
}
static void xr_joiner(void *word) { /* unmap: parked on T's word, never reading it after (its page may be gone) */
    volatile int *w = word;
    int v = *w;
    XR->j_seen = 1;
    U ts[2] = { 1, 0 };
    XR->jwait = sc6(NR_FUTEX, (L)w, FUTEX_WAIT, v, (L)ts, 0, 0);
    XR->j_back = rdtsc();
    XR->j_done = 1;
}
/* unmap: whether thread `tid` of this process is asleep (`State:\tS` in its task status) within `ms`: J's only sleep
   after `j_seen` is its wait on T's word */
static U xr_asleep(L tid, U ms) {
    static char sb[2048];
    struct ln p;
    p.n = 0; ls(&p, "/proc/"); lsd(&p, getpid()); ls(&p, "/task/"); lsd(&p, tid); ls(&p, "/status"); p.b[p.n] = 0;
    U end = rdtsc() + cycles_of_ms(ms);
    for (;;) {
        if (readfile(p.b, sb, sizeof sb) > 0) {
            const char *s = ex_find(sb, "State:\t");
            if (s && s[7] == 'S') return 1;
        }
        if (rdtsc() > end) return 0;
        nap(1000000);
    }
}
/* the parent: the test ledger's count of memory-call entries that found their word busy or reserved for another
   thread, since the boot (`mmentry busy N` in /proc/pax-klock); 0 when unread */
static int xr_busy(U *v) {
    if (readfile("/proc/pax-klock", klock_buf, sizeof klock_buf) <= 0) return 0;
    int ok = 1;
    const char *r = ex_find(klock_buf, "mmentry busy ");
    if (!r) return 0;
    *v = ex_field(r, "mmentry busy ", &ok);
    return ok;
}
static void xr_child(int kind) {
    struct thr *t = &XR->t;
    if (kind == XR_UNMAP) {
        t = map(4096, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret((L)t)) exit_group(120);
    }
    if (spawn(&XR->h, xr_holder, 0) <= 0 || !await(&XR->h_ready, 2000)) exit_group(121);
    if (spawn(t, xr_exiter, (void *)(kind == XR_GROUP ? 10ul : kind == XR_EXEC ? 15ul : 0ul)) <= 0) exit_group(122);
    XR->tid = (U)t->tid;
    if (kind == XR_UNMAP) {
        L jt = spawn(&XR->j, xr_joiner, (void *)&t->tid);
        if (jt <= 0 || !await(&XR->j_seen, 2000)) exit_group(124);
        XR->j_parked = xr_asleep(jt, 5000); /* J asleep in its wait before the hold */
        XR->ready = 1;
        if (!await(&XR->pgo, 5000)) exit_group(125); /* the parent has read the count */
    } else {
        XR->ready = 1;
        if (!await(&XR->parked, 2000)) exit_group(125);
        nap(20000000); /* the waiter parks on T's word */
    }
    XR->go = 1;
    if (!await(&XR->started, 2000)) exit_group(126);
    U at = XR->started + cycles_of_ms(kind == XR_GROUP ? 40 : 5);
    while (rdtsc() < at) {}
    XR->call = rdtsc();
    if (kind == XR_GROUP) exit_group(5);
    if (kind == XR_EXEC) {
        char *argv[] = { "/bin/smpprobe", "exitoff-image", 0 };
        sc(NR_EXECVE, argv[0], argv, envp);
        exit_group(66);
    }
    XR->unmapped = sc(NR_MUNMAP, t, 4096, 0); /* t is not touched after this */
    XR->call_ret = rdtsc();
    await(&XR->j_done, 3000);
    exit_group(0);
}
static U xr_since(U t) { return XR->started && t > XR->started ? t - XR->started : 0; }
static int xr_round(int kind, int k, int attempt) {
    struct ln l;
    char *p = (char *)XR;
    for (U i = 0; i < (U)((char *)&XR->h - p); i++) p[i] = 0;
    XR->t.tid = 0;
    L child = fork();
    if (child == 0) xr_child(kind);
    L r1 = 0, r2 = 0;
    U word = 0, after = 0, tid = 0, ready = 0;
    if (kind != XR_UNMAP && child > 0 && await(&XR->ready, 3000)) {
        int v = XR->t.tid;
        tid = (U)(unsigned)v;
        XR->parked = 1;
        U ts[2] = { 1, 0 };
        r1 = sc6(NR_FUTEX, (L)&XR->t.tid, FUTEX_WAIT, v, (L)ts, 0, 0);
        word = (U)(unsigned)XR->t.tid;
        if (!word) XR->t.tid = XO_CANARY;
        U ts2[2] = { 0, 20000000ul };
        r2 = sc6(NR_FUTEX, (L)&XR->t.tid, FUTEX_WAIT, XR->t.tid, (L)ts2, 0, 0);
        after = (U)(unsigned)XR->t.tid;
        ready = v != 0;
    }
    U formed = 0, seen = 0;
    if (kind == XR_UNMAP && child > 0) {
        U b0 = 0, b = 0;
        if (await(&XR->ready, 8000) && xr_busy(&b0)) {
            XR->pgo = 1;
            if (await(&XR->started, 3000)) {
                U until = rdtsc() + cycles_of_ms(3000);
                for (;;) { /* M's munmap seen waiting: the count moved before T is let go */
                    if (xr_busy(&b) && b > b0) { formed = 1; seen = rdtsc(); break; }
                    if (XR->call_ret || rdtsc() > until) break;
                    nap(1000000);
                }
            }
        }
        XR->pgo = 1;
        XR->t_go = 1; /* T let go, formed or not: the child ends either way */
    }
    int status = -1;
    if (child > 0) wait4(child, &status, 0, 0);
    if (kind == XR_UNMAP) { tid = XR->tid; ready = XR->j_seen; }
    ready = ready && XR->started;
    l.n = 0;
    ls(&l, "SMP-EXITRACE round "); ls(&l, XR_NAMES[kind]); ls(&l, " "); ld(&l, (U)k);
    ls(&l, " ready "); ld(&l, ready);
    ls(&l, " tid "); ld(&l, tid);
    ls(&l, " status "); lx(&l, (U)(unsigned)status);
    ls(&l, " exit-after-start "); ld(&l, xr_since(XR->t_exit));
    ls(&l, " call-after-start "); ld(&l, xr_since(XR->call));
    ls(&l, " call-ret-after-start "); ld(&l, xr_since(XR->call_ret));
    ls(&l, " hold-cycles "); ld(&l, xr_since(XR->h_ret));
    if (kind == XR_UNMAP) {
        ls(&l, " jwait "); lsd(&l, XR->jwait);
        ls(&l, " unmapped "); lsd(&l, XR->unmapped);
        ls(&l, " attempt "); ld(&l, (U)attempt);
        ls(&l, " parked "); ld(&l, XR->j_parked);
        ls(&l, " formed "); ld(&l, formed);
        ls(&l, " seen-after-start "); ld(&l, formed ? xr_since(seen) : 0);
        ls(&l, " jback-after-start "); ld(&l, xr_since(XR->j_back));
    } else {
        ls(&l, " wait "); lsd(&l, r1);
        ls(&l, " word "); lx(&l, word);
        ls(&l, " second "); lsd(&l, r2);
        ls(&l, " after "); lx(&l, after);
        ls(&l, " final "); lx(&l, (U)(unsigned)XR->t.tid);
    }
    le(&l);
    return kind != XR_UNMAP || formed;
}
static void xr_rounds(void) {
    struct ln l;
    XR = shared_page();
    if (failed_ret((L)XR)) { say("FAIL exitrace shared page"); return; }
    l.n = 0; ls(&l, "SMP-EXITRACE begin rounds "); ld(&l, XR_ROUNDS); le(&l);
    for (int k = 0; k < XR_ROUNDS; k++)
        for (int kind = XR_GROUP; kind <= XR_UNMAP; kind++)
            for (int a = 1; a <= (kind == XR_UNMAP ? XR_ATTEMPTS : 1) && !xr_round(kind, k, a); a++) {}
    say("SMP-EXITRACE done");
}
/* A test kernel makes no brk hold until CPU 0's tick has timed the TSC against its clock, a second or more after boot
   (`klock-ledger hz` in /proc/pax-klock from then on, written in the same tick as the hold's rate); under KVM the
   probe reaches its first round before that. Wait for it, 10 s at most, and say so: the rows need the line. */
static void xo_hold_live(void) {
    struct ln l;
    U t0 = rdtsc(), end = t0 + cycles_of_ms(10000), hz = 0, c1 = cycles_of_ms(1);
    for (;;) {
        if (readfile("/proc/pax-klock", klock_buf, sizeof klock_buf) > 0) {
            int ok = 1;
            const char *r = ex_find(klock_buf, "klock-ledger hz ");
            U v = ex_field(r, "klock-ledger hz ", &ok);
            if (r && ok && v) { hz = v; break; }
        }
        if (rdtsc() > end) break;
        nap(50000000);
    }
    l.n = 0; ls(&l, "SMP-EXITOFF hold-live ");
    if (hz) { ls(&l, "hz "); ld(&l, hz); } else ls(&l, "none");
    ls(&l, " waited-ms "); ld(&l, c1 ? (rdtsc() - t0) / c1 : 0);
    le(&l);
}
static void row_exitoff(void) {
    struct ln l;
    XO = shared_page();
    if (failed_ret((L)XO)) { say("FAIL exitoff shared page"); return; }
    if (started_cpus < 4) {
        l.n = 0; ls(&l, "SMP-EXITOFF not-asked cpus "); ld(&l, started_cpus); le(&l);
        l.n = 0; ls(&l, "SMP-EXITRACE not-asked cpus "); ld(&l, started_cpus); le(&l);
        return;
    }
    xo_hold_live();
    l.n = 0; ls(&l, "SMP-EXITOFF begin rounds "); ld(&l, XO_ROUNDS); le(&l);
    for (int k = 0; k < XO_ROUNDS; k++) xo_round(k);
    say("SMP-EXITOFF done");
    xr_rounds(); /* MEM-EXIT-RACE */
}
