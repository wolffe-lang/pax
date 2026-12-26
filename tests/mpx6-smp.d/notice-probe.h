/* The exitnotice kind (WAIT-NOTICE, pax#1112): when a parent is told of a child's end, the child can be collected. Linux
   sends SIGCHLD once a process's last thread has gone, so a wait4(WNOHANG) made on the signal answers the child. A
   parent that asks once a signal, as an event loop does, sleeps for good if the answer is "nothing has ended yet" and
   no second signal follows.
   Each round a child of three threads ends itself: two spin in ring 3, and its main thread calls exit_group(5) once a look
   at /proc/pax-cpus finds one of them on an application processor. There a test kernel given `pax.slowleave=MS` holds
   the ended thread MS ms before it lets go of it, what a host that has not run that processor does, and says
   `testwords: a slow leave, ... tgid CHILD`: the round was forced. The parent sleeps in rt_sigsuspend until its SIGCHLD
   handler has run, asks once, and then, if the answer was 0, every 10 ms until the child is there. It must not wake
   before: short naps end at the same tick as the child's, and at two processors the two then fill both and the child finds
   no thread of its own on the other. The child ends within about 5 s whatever its looks find. PAX has no alarm(2), so a
   helper process looks once a second and wakes a parent that has waited NT_BY ms: `told no`. The control rounds' child has
   one thread, so nothing can be held. On Linux there is no /proc/pax-cpus: the child waits 10 ms and ends. */
#define NT_TWO 30
#define NT_ONE 5
#define NT_BY 10000
#define NR_RT_SIGSUSPEND 130
static volatile U nt_seen, nt_out;
static void nt_hit(int sig) { if (sig == SIGUSR2) nt_out = 1; else nt_seen++; }
static void nt_mask(U set) { sc6(NR_SIGPROCMASK, 2, (L)&set, 0, 8, 0, 0); } /* SIG_SETMASK */
/* The helper: G->go is when the parent's wait runs out (TSC), 0 while it does not wait. */
static void nt_helper(L parent) {
    for (;;) {
        nap(1000000000);
        U by = G->go;
        if (by && rdtsc() > by) sc(NR_KILL, parent, SIGUSR2, 0);
    }
}
static void nt_spin(void *arg) { (void)arg; for (;;) __asm__ volatile("pause"); }
static void nt_child(int spinners) {
    static struct thr t[2];
    static struct snap z;
    for (int i = 0; i < spinners; i++) spawn(&t[i], nt_spin, 0);
    for (int look = 0; spinners && look < 500; look++) {
        nap(spinners && look ? 3000000 : 10000000);
        if (!take(&z)) break;
        L a = cpu_of(&z, t[0].tid), b = cpu_of(&z, t[1].tid);
        if (a > 0 || b > 0) { G->mcpu = a > 0 ? a : b; break; }
    }
    exit_group(5);
}
static int nt_round(const char *kind, int r, int spinners) {
    struct ln l;
    int st = 0, st2 = 0;
    G->mcpu = -1;
    nt_mask(1ul << 16 | 1ul << (SIGUSR2 - 1)); /* SIGCHLD and the helper's signal, let in by the suspend alone */
    nt_seen = nt_out = 0;
    L p = fork();
    if (!p) nt_child(spinners);
    U none = 0;
    G->go = rdtsc() + cycles_of_ms(NT_BY);
    while (!nt_seen && !nt_out) sc(NR_RT_SIGSUSPEND, &none, 8, 0);
    G->go = 0;
    U told = nt_seen, t0 = rdtsc();
    L first = wait4(p, &st, WNOHANG, 0), got = first; /* the one question, on the signal */
    nt_mask(0); /* a second signal is counted from here on */
    for (U end = t0 + cycles_of_ms(5000); got == 0 && rdtsc() < end;) { nap(10000000); got = wait4(p, &st2, WNOHANG, 0); }
    U late = us_of(rdtsc() - t0) / 1000;
    nap(20000000);
    l.n = 0; ls(&l, "WAIT-NOTICE "); ls(&l, kind); lc(&l, ' '); ld(&l, (U)r); ls(&l, " child "); lsd(&l, p);
    ls(&l, told ? " told yes" : " told no"); ls(&l, " answer "); lsd(&l, first);
    ls(&l, " status "); lx(&l, (U)(unsigned)(first == p ? st : st2)); ls(&l, " collected "); ls(&l, got == p ? "yes" : "no");
    ls(&l, " late-ms "); ld(&l, first == p ? 0 : late); ls(&l, " signals "); ld(&l, nt_seen); ls(&l, " cpu "); lsd(&l, G->mcpu); le(&l);
    if (got != p) { sc(NR_KILL, p, SIGKILL, 0); wait4(p, &st, 0, 0); return 0; }
    return 1;
}
static void row_exitnotice(void) {
    G = shared_page();
    G->go = 0;
    L me = sc(NR_GETPID, 0, 0, 0), h = fork();
    if (!h) nt_helper(me);
    on(17, nt_hit); /* SIGCHLD */
    on(SIGUSR2, nt_hit);
    int ok = 1, st;
    for (int r = 0; ok && r < NT_ONE; r++) ok = nt_round("one", r, 0);
    for (int r = 0; ok && r < NT_TWO; r++) ok = nt_round("two", r, 2);
    sc(NR_KILL, h, SIGKILL, 0); /* gone before SIGUSR2 has its default action again */
    wait4(h, &st, 0, 0);
    on(17, 0);
    on(SIGUSR2, 0);
    if (ok) say("WAIT-NOTICE done");
}
