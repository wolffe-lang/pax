/* pax#734: a thread's exit(2) inside a sibling's bounded hold of its space's mm word. Each round: a holder grows its
   break 16 pages (a test kernel's `pax.brkgap`: the word held off the kernel lock for the gap), an exiter with a
   clear-child-tid word calls exit(0) 10 ms after the holder's call began, and a joiner parked on that word returns.
   The probe prints raw values; tests/mpx6-smp.d/exitoff-runtime.py decides MM-EXIT-OFFLOCK and MEM-EXIT-CTID.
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
static void row_exitoff(void) {
    struct ln l;
    XO = shared_page();
    if (failed_ret((L)XO)) { say("FAIL exitoff shared page"); return; }
    if (started_cpus < 4) {
        l.n = 0; ls(&l, "SMP-EXITOFF not-asked cpus "); ld(&l, started_cpus); le(&l);
        return;
    }
    l.n = 0; ls(&l, "SMP-EXITOFF begin rounds "); ld(&l, XO_ROUNDS); le(&l);
    for (int k = 0; k < XO_ROUNDS; k++) xo_round(k);
    say("SMP-EXITOFF done");
}
