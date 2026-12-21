/* px259 (R-px259-9): FUTEX-COUNT and FUTEX-WAKE-FLAGS (tests/mpx6-smp.d/fcount-runtime.py), the futex waiter count
   table and the wake counter: /proc/pax-cpus' `futex wakes` and `futex counts` lines, the file dumped between
   `SMP-FCOUNT tag begin` and `end` (not `SMP-PROC`, whose reads other rows judge). Each read is a quiescent point:
   the kernel lock's holder reads it.
   - flags-0 to flags-1, single-threaded: 100 private and 30 shared wakes with no waiter.
   - parked: 8 threads parked on private words (the probe waits until the file counts 8); woke-0 .. woke-7: one
     woken and joined before each read; timed: after 4 private 10 ms waits that time out; eagain: after 20 private
     waits whose word differs; shared: with 2 threads parked on a shared wait (never counted); groupexit: after a
     child's exit_group ends its 3 parked private waiters. */
static volatile int fc_x, fc_sh, fc_words[8];
static void fc_dump(const char *tag) {
    L n = readfile("/proc/pax-cpus", klock_buf, sizeof klock_buf);
    struct ln l; l.n = 0; ls(&l, "SMP-FCOUNT "); ls(&l, tag);
    if (n < 0) {
        ls(&l, " missing errno "); ld(&l, (U)-n); le(&l);
        return;
    }
    ls(&l, " begin"); le(&l);
    if (n > 0) sc(NR_WRITE, 1, klock_buf, n);
    l.n = 0; ls(&l, "SMP-FCOUNT "); ls(&l, tag); ls(&l, " end"); le(&l);
}
/* the `futex counts` line's counted number, or -1 without the file or the line */
static L fc_counted(void) {
    L n = readfile("/proc/pax-cpus", klock_buf, sizeof klock_buf - 1);
    if (n <= 0) return -1;
    klock_buf[n] = 0;
    for (L i = 0; i + 9 < n; i++) { /* ` counted ` (with its space before: not `uncounted`) */
        if (klock_buf[i] == ' ' && klock_buf[i + 1] == 'c' && klock_buf[i + 2] == 'o' && klock_buf[i + 3] == 'u' &&
            klock_buf[i + 4] == 'n' && klock_buf[i + 5] == 't' && klock_buf[i + 6] == 'e' && klock_buf[i + 7] == 'd' &&
            klock_buf[i + 8] == ' ') {
            L v = 0;
            for (L j = i + 9; j < n && klock_buf[j] >= '0' && klock_buf[j] <= '9'; j++) v = v * 10 + (klock_buf[j] - '0');
            return v;
        }
    }
    return -1;
}
/* wait until the file counts `want` parked waiters (5 s at most; at once without the file) */
static void fc_until(L want) {
    U end = rdtsc() + cycles_of_ms(5000);
    for (;;) {
        L c = fc_counted();
        if (c < 0 || c == want || rdtsc() > end) return;
        nap(1000000);
    }
}
static void fc_waiter(void *arg) {
    U i = (U)arg;
    while (__atomic_load_n(&fc_words[i], __ATOMIC_ACQUIRE) == 0) futex(&fc_words[i], FUTEX_WAIT_PRIVATE, 0);
}
static void fc_shared(void *unused) {
    (void)unused;
    while (__atomic_load_n(&fc_sh, __ATOMIC_ACQUIRE) == 0) futex(&fc_sh, FUTEX_WAIT, 0);
}
static volatile int fc_child_word;
static void fc_child_waiter(void *unused) {
    (void)unused;
    for (;;) futex(&fc_child_word, FUTEX_WAIT_PRIVATE, 0);
}
static void row_fcount(void) {
    fc_dump("flags-0");
    for (int i = 0; i < 100; i++) futex(&fc_x, FUTEX_WAKE_PRIVATE, 1);
    for (int i = 0; i < 30; i++) futex(&fc_x, FUTEX_WAKE, 1);
    fc_dump("flags-1");
    struct thr t[8];
    for (U i = 0; i < 8; i++) {
        fc_words[i] = 0;
        if (spawn(&t[i], fc_waiter, (void *)i) < 0) exit_group(160);
    }
    fc_until(8);
    fc_dump("parked");
    static const char *woke[8] = {"woke-0", "woke-1", "woke-2", "woke-3", "woke-4", "woke-5", "woke-6", "woke-7"};
    for (int i = 0; i < 8; i++) {
        __atomic_store_n(&fc_words[i], 1, __ATOMIC_RELEASE);
        futex(&fc_words[i], FUTEX_WAKE_PRIVATE, 1);
        join(&t[i]);
        fc_dump(woke[i]);
    }
    U rel[2] = {0, 10000000};
    for (int i = 0; i < 4; i++) sc6(NR_FUTEX, (L)&fc_x, FUTEX_WAIT_PRIVATE, fc_x, (L)rel, 0, 0);
    fc_dump("timed");
    for (int i = 0; i < 20; i++) futex(&fc_x, FUTEX_WAIT_PRIVATE, fc_x + 1);
    fc_dump("eagain");
    struct thr s[2];
    fc_sh = 0;
    for (int i = 0; i < 2; i++) if (spawn(&s[i], fc_shared, 0) < 0) exit_group(161);
    nap(50000000);
    fc_dump("shared");
    __atomic_store_n(&fc_sh, 1, __ATOMIC_RELEASE);
    futex(&fc_sh, FUTEX_WAKE, 2);
    for (int i = 0; i < 2; i++) join(&s[i]);
    L child = fork();
    if (child == 0) {
        struct thr c[3];
        for (int i = 0; i < 3; i++) if (spawn(&c[i], fc_child_waiter, 0) < 0) exit_group(162);
        fc_until(3);
        exit_group(0);
    }
    if (child < 0) exit_group(163);
    int st = 0;
    wait4(child, &st, 0, 0);
    fc_dump("groupexit");
    say("SMP-FCOUNT done");
}
