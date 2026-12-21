/* px259 (Car 3a): the deferred charge. A fast return (a system call answered before the kernel lock) keeps its CPU and
   system cycles on its processor; every locked reader folds or adds them. The staged hook (tests/mpx6-smp.d/acct-stage.py)
   charges fake fast returns through the same stores. Three phases, raw values printed; tests/mpx6-smp.d/acct-runtime.py
   decides ACCT-DEFER-SELF, ACCT-DEFER-REMOTE and ACCT-DEFER-REAP:
   - self:   this thread's getrusage(RUSAGE_THREAD) system time before and after AC_N charges of AC_K cycles;
   - remote: a holder thread on processor 1 charges and waits off the lock, interrupts off, so nothing on its processor
             folds; this thread, on processor 2, reads the holder's task/<tid>/stat and the group's stat before the
             charge and while it is pending, then releases it;
   - reap:   a forked child charges and exits; the parent's wait4 rusage. */
#define AC_CHARGE 0x5105fd10L
#define AC_HOLD 0x5105fd11L
#define AC_DONE 0x5105fd12L
#define AC_STATE 0x5105fd13L
#define AC_N 1000
#define AC_K 1000000
static volatile L ac_rc;
static volatile int ac_go;
static void ac_pin(U cpu) {
    U m = 1UL << cpu;
    sc(NR_SETAFFINITY, 0, 8, &m);
}
static U ac_sys_us(L who) {
    struct rus r;
    memset(&r, 0, sizeof r);
    return sc(NR_GETRUSAGE, who, &r, 0) == 0 ? r.ss * 1000000 + r.sus : (U)-1;
}
/* a stat file's 15th field (stime, clock ticks); -1 unreadable */
static L ac_stime(const char *path) {
    static char b[1024];
    if (readfile(path, b, sizeof b) <= 0) return -1;
    char *p = b, *close = 0;
    for (; *p; p++) if (*p == ')') close = p;
    if (!close) return -1;
    p = close + 1;
    for (int f = 0; f < 12; f++) { /* state (3rd) through utime (14th) */
        while (*p == ' ') p++;
        while (*p && *p != ' ') p++;
    }
    while (*p == ' ') p++;
    if (*p < '0' || *p > '9') return -1;
    L v = 0;
    while (*p >= '0' && *p <= '9') v = v * 10 + (*p++ - '0');
    return v;
}
static void ac_holder(void *unused) {
    (void)unused;
    ac_pin(1);
    while (!ac_go) yield();
    ac_rc = sc(NR_GETPPID, AC_HOLD, AC_N, AC_K);
}
static void row_acct(void) {
    struct ln l;
    l.n = 0;
    U s0 = ac_sys_us(1);
    L ns = sc(NR_GETPPID, AC_CHARGE, AC_N, AC_K);
    U s1 = ac_sys_us(1);
    if (ns == -38) {
        say("SMP-ACCT absent: the kernel answered ENOSYS");
        return;
    }
    ls(&l, "SMP-ACCT self ns "); lsd(&l, ns); ls(&l, " before "); ld(&l, s0); ls(&l, " after "); ld(&l, s1); le(&l);
    ac_pin(2);
    struct thr t;
    ac_go = 0;
    ac_rc = 0;
    if (spawn(&t, ac_holder, 0) < 0) exit_group(161);
    while (!t.tid) yield();
    char tp[64];
    struct ln p;
    p.n = 0;
    ls(&p, "/proc/self/task/"); ld(&p, (U)t.tid); ls(&p, "/stat");
    memcpy(tp, p.b, p.n);
    tp[p.n] = 0;
    L t0 = ac_stime(tp), g0 = ac_stime("/proc/self/stat");
    ac_go = 1;
    L st = 0;
    U until = rdtsc() + 10000000000UL;
    while ((st = sc(NR_GETPPID, AC_STATE, 0, 0)) != 1 && rdtsc() < until) {}
    L t1 = ac_stime(tp), g1 = ac_stime("/proc/self/stat");
    sc(NR_GETPPID, AC_DONE, 0, 0);
    join(&t);
    ls(&l, "SMP-ACCT remote ns "); lsd(&l, ns); ls(&l, " rc "); lsd(&l, ac_rc); ls(&l, " state "); lsd(&l, st);
    ls(&l, " task "); lsd(&l, t0); lc(&l, ' '); lsd(&l, t1); ls(&l, " group "); lsd(&l, g0); lc(&l, ' '); lsd(&l, g1);
    le(&l);
    L pid = fork();
    if (pid == 0) {
        sc(NR_GETPPID, AC_CHARGE, AC_N, AC_K);
        exit_group(0);
    }
    int ws = -1;
    struct rus ru;
    memset(&ru, 0, sizeof ru);
    L w = pid > 0 ? wait4(pid, &ws, 0, &ru) : pid;
    ls(&l, "SMP-ACCT reap ns "); lsd(&l, ns); ls(&l, " waited "); lsd(&l, w == pid ? 1 : 0); ls(&l, " status ");
    lsd(&l, ws); ls(&l, " stime-us "); ld(&l, ru.ss * 1000000 + ru.sus); le(&l);
}
