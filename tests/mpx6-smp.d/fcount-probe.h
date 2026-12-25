/* FUTEX-COUNT: how many threads wait on private futexes, as /proc/pax-cpus' `futex counts sum N waiting W` says it: N the
   sum of the kernel's count table, W the threads found parked on one. tests/mpx6-smp.d/fcount-runtime.py holds both to
   what this program knows at each read, when none of its threads is on its way into or out of a wait:
     start      nobody                          parked     8 threads, each on a word of its own
     woke-0..7  one woken and joined each time  one-word   4 threads on one word; two-left after a wake of two of them;
                                                           none-left after a wake of the rest
     timed      after 4 waits run to a 10 ms deadline      passed     after 4 waits whose deadline had passed
     eagain     after 20 waits whose word differs          signal     after a parked wait was ended by a signal's handler
     shared     2 threads parked without the private flag: not counted
     groupexit  after a child's exit_group ended its 3 parked threads
     exec       after a child's execve ended its 3 parked threads and the new image ended */
static volatile int fc_words[8], fc_one, fc_x, fc_sh, fc_child_word, fc_caught;
static L fc_waiting(void) {
    L n = readfile("/proc/pax-cpus", cl_buf, sizeof cl_buf);
    return n > 0 ? cl_num(cl_buf, n, "futex counts", " waiting ") : -1;
}
static void fc_say(const char *tag) {
    L n = readfile("/proc/pax-cpus", cl_buf, sizeof cl_buf);
    struct ln l = {0};
    ls(&l, "SMP-FCOUNT "); ls(&l, tag);
    ls(&l, " sum "); lsd(&l, n > 0 ? cl_num(cl_buf, n, "futex counts", " sum ") : -1);
    ls(&l, " waiting "); lsd(&l, n > 0 ? cl_num(cl_buf, n, "futex counts", " waiting ") : -1); le(&l);
}
/* wait until `want` threads are found parked (5 s at most; 50 ms in a kernel without the line) */
static void fc_until(L want) {
    if (fc_waiting() < 0) { nap(50000000); return; }
    for (int i = 0; i < 5000 && fc_waiting() != want; i++) nap(1000000);
}
static void fc_waiter(void *w) {
    while (__atomic_load_n((volatile int *)w, __ATOMIC_ACQUIRE) == 0) futex(w, FUTEX_WAIT_PRIVATE, 0);
}
static void fc_once(void *w) { futex(w, FUTEX_WAIT_PRIVATE, 0); }
static void fc_shared(void *w) {
    while (__atomic_load_n((volatile int *)w, __ATOMIC_ACQUIRE) == 0) futex(w, FUTEX_WAIT, 0);
}
static void fc_for_ever(void *w) { for (;;) futex(w, FUTEX_WAIT_PRIVATE, 0); }
static void fc_handler(int sig) { (void)sig; fc_caught = 1; }
static void fc_go(struct thr *t, void (*fn)(void *), volatile int *w) {
    if (spawn(t, fn, (void *)w) < 0) exit_group(210);
}
/* a child that parks 3 threads, then ends them by exit_group, or by an execve of this program in a mode that ends at once */
static void fc_child(int exec) {
    L pid = fork();
    if (!pid) {
        struct thr c[3];
        for (int i = 0; i < 3; i++) fc_go(&c[i], fc_for_ever, &fc_child_word);
        fc_until(3);
        if (exec) {
            const char *av[] = { "/bin/smpprobe", "fcount-child", 0 }, *ev[] = { 0 };
            sc(NR_EXECVE, av[0], av, ev);
        }
        exit_group(exec ? 211 : 0);
    }
    int st = -1;
    if (pid < 0 || wait4(pid, &st, 0, 0) != pid || st) exit_group(212);
}
static void row_fcount(void) {
    static const char *woke[8] = { "woke-0", "woke-1", "woke-2", "woke-3", "woke-4", "woke-5", "woke-6", "woke-7" };
    struct thr t[8];
    fc_say("start");
    for (int i = 0; i < 8; i++) { fc_words[i] = 0; fc_go(&t[i], fc_waiter, &fc_words[i]); }
    fc_until(8);
    fc_say("parked");
    for (int i = 0; i < 8; i++) {
        __atomic_store_n(&fc_words[i], 1, __ATOMIC_SEQ_CST);
        futex(&fc_words[i], FUTEX_WAKE_PRIVATE, 1);
        join(&t[i]);
        fc_say(woke[i]);
    }
    fc_one = 0;
    for (int i = 0; i < 4; i++) fc_go(&t[i], fc_once, &fc_one);
    fc_until(4);
    fc_say("one-word");
    futex(&fc_one, FUTEX_WAKE_PRIVATE, 2);
    fc_say("two-left");
    __atomic_store_n(&fc_one, 1, __ATOMIC_SEQ_CST);
    futex(&fc_one, FUTEX_WAKE_PRIVATE, 4);
    for (int i = 0; i < 4; i++) join(&t[i]);
    fc_say("none-left");
    U rel[2] = { 0, 10000000 };
    for (int i = 0; i < 4; i++) sc6(NR_FUTEX, (L)&fc_x, FUTEX_WAIT_PRIVATE, fc_x, (L)rel, 0, 0);
    fc_say("timed");
    rel[1] = 0;
    for (int i = 0; i < 4; i++) sc6(NR_FUTEX, (L)&fc_x, FUTEX_WAIT_PRIVATE, fc_x, (L)rel, 0, 0);
    fc_say("passed");
    for (int i = 0; i < 20; i++) futex(&fc_x, FUTEX_WAIT_PRIVATE, fc_x + 1);
    fc_say("eagain");
    struct ksa a = { fc_handler, 0x04000000ul, smp_restorer, 0 }, old; /* SA_RESTORER, no SA_RESTART: the wait ends */
    sc6(NR_SIGACTION, SIGUSR2, (L)&a, (L)&old, 8, 0, 0);
    fc_one = 0;
    fc_caught = 0;
    fc_go(&t[0], fc_once, &fc_one);
    fc_until(1);
    sc(NR_TGKILL, getpid(), t[0].tid, SIGUSR2);
    join(&t[0]);
    sc6(NR_SIGACTION, SIGUSR2, (L)&old, 0, 8, 0, 0);
    fc_say(fc_caught ? "signal" : "signal-missed");
    fc_sh = 0;
    for (int i = 0; i < 2; i++) fc_go(&t[i], fc_shared, &fc_sh);
    nap(50000000);
    fc_say("shared");
    __atomic_store_n(&fc_sh, 1, __ATOMIC_SEQ_CST);
    futex(&fc_sh, FUTEX_WAKE, 2);
    for (int i = 0; i < 2; i++) join(&t[i]);
    fc_child(0);
    fc_say("groupexit");
    fc_child(1);
    fc_say("exec");
    say("SMP-FCOUNT done");
}
