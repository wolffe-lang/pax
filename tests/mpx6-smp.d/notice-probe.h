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
/* --- The rest of pax#1112: everyone a child's end is told to (WAITID-NOTICE, TRACE-NOTICE-*, NOTICE-HEIR) -------------
   The rule in every row: whoever is told by SIGCHLD asks once for each signal, and must be answered the child by such a
   question. (Linux may signal a tracer twice, once as the leader ends and once when the last thread has gone; the
   second question is then the one answered.) The rows:
     waitid  the parent asks waitid(WEXITED|WNOHANG|WNOWAIT), then collects without WNOWAIT;
     proc    a tracer that is not the parent, of the child's leader; then the parent is told, and asks, in its turn;
     thread  the same tracer, of a thread that is not the leader, ended by the leader's exit_group;
     block   the same tracer as `proc`, asleep in a wait4 with no WNOHANG: it must come back;
     heir    the parent ends 20 ms after the child, before the held thread has gone: the process that inherits the child
             (pid 1, or this one as a subreaper on Linux) must be told and be able to collect it.
   The child has two threads spinning in ring 3 and ends itself once the wanted one is on an application processor; its
   main thread looks without sleeping, so on two processors the three take turns until it is. `thread` wants the traced one
   there, and three busy threads on two processors can keep one order for seconds: every 100 ms its look changes, from busy
   ones, to short naps with the other spinner asleep, to naps with both spinning. The control (`one`) has no
   thread on a processor: none at all, or for `thread` the traced one asleep. */
#define NX_TWO 25
#define NX_ONE 3
enum { NX_WAITID, NX_PROC, NX_THREAD, NX_BLOCK, NX_HEIR, NX_ROWS };
static const char *const nx_names[NX_ROWS] = { "waitid", "proc", "thread", "block", "heir" };
struct nx_shared {
    volatile U ready, go, over, ended;       /* the child is up; it may end; the round is over; the TSC at its exit_group */
    volatile L child, tid, cpu;              /* the child, its traced thread, the processor that thread was last seen on */
    volatile L told, asks, answer, status;   /* the parent's part in `proc` and `block`: signals, questions, the answer */
    volatile L back, bstatus;                /* `block`: the tracer's wait4 */
    volatile U aside;                        /* `thread`: the spinner that is not traced sleeps while this is set */
    volatile U at;                           /* and the TSC when it came back */
};
static struct nx_shared *NX;
static volatile U nx_seen;
__attribute__((force_align_arg_pointer)) static void nx_hit(int sig) { (void)sig; nx_seen++; }
static volatile int nx_never;
static void nx_sleep(void *arg) { (void)arg; for (;;) futex(&nx_never, FUTEX_WAIT_PRIVATE, 0); }
static void nx_other(void *arg) { (void)arg; for (;;) if (NX->aside) nap(10000000); else __asm__ volatile("pause"); }
static void nx_busy(U us) { U end = rdtsc() + cycles_of_ms(1) * us / 1000; while (rdtsc() < end) __asm__ volatile("pause"); }
static int nx_upto(volatile U *w, U ms) {
    U end = rdtsc() + cycles_of_ms(ms);
    while (!*w) { if (rdtsc() > end) return 0; nap(2000000); }
    return 1;
}
static void nx_child(int row, int two) {
    static struct thr t[2];
    static struct snap z;
    int n = two ? 2 : row == NX_THREAD ? 1 : 0;
    NX->child = getpid();
    if (row == NX_PROC || row == NX_BLOCK) { NX->ready = 1; nx_upto(&NX->go, 4000); } /* seized before it has a thread */
    for (int i = 0; i < n; i++) spawn(&t[i], !two ? nx_sleep : i && row == NX_THREAD ? nx_other : nt_spin, 0);
    if (row == NX_THREAD) { NX->tid = t[0].tid; NX->ready = 1; nx_upto(&NX->go, 4000); }
    nap(20000000); /* `block`: the tracer into its wait; the sleeper into its */
    U from = rdtsc(), end = from + cycles_of_ms(4000);
    while (two && rdtsc() < end) {
        U way = row == NX_THREAD ? (rdtsc() - from) / cycles_of_ms(100) % 3 : 0;
        NX->aside = way == 1;
        if (!take(&z)) break; /* Linux */
        L a = cpu_of(&z, t[0].tid), b = row == NX_THREAD ? -1 : cpu_of(&z, t[1].tid);
        NX->cpu = a > 0 ? a : b;
        if (NX->cpu > 0) break;
        if (way) nap(way == 1 ? 5000000 : 15000000); else nx_busy(1000);
    }
    NX->ended = rdtsc();
    exit_group(5);
}
/* One question: the child when it has ended, else 0. A child that is not yet the asker's own (`heir`) is 0 too. */
static L nx_question(int row, L pid, int *st) {
    L w;
    if (row == NX_WAITID) {
        static unsigned si[32];
        memset(si, 0, sizeof si);
        w = sc6(247, 1, pid, (L)si, 4 | WNOHANG | 0x01000000, 0, 0); /* P_PID, WEXITED, WNOWAIT */
        if (w == 0 && si[4]) { w = (L)si[4]; *st = si[2] == 1 ? (int)(si[6] << 8) : 0xbad; } /* si_pid; CLD_EXITED, si_status */
    } else w = wait4(pid, st, WNOHANG | WALL, 0);
    return w > 0 ? w : 0;
}
/* A question for each signal, until one is answered; 0 when none came for `ms`, or 800 ms after the last was not answered.
   Asked once the child has reached its exit_group, so a slow start is never taken for a signal that did not come. */
static L nx_ask(int row, L pid, int *st, L *asks, U ms) {
    U had = 0, end = rdtsc() + cycles_of_ms(ms);
    *asks = 0;
    while (rdtsc() < end) {
        if (nx_seen == had) { nap(5000000); continue; }
        had = nx_seen;
        ++*asks;
        L w = nx_question(row, pid, st);
        if (w) return w;
        end = rdtsc() + cycles_of_ms(800);
    }
    return 0;
}
/* The child's parent where the parent is not the one asked about. */
static void nx_parent(int row, int two) {
    int st = 0;
    L asks = 0, c = fork();
    if (!c) nx_child(row, two);
    if (row == NX_HEIR) { nx_upto(&NX->ended, 8000); nap(20000000); exit_group(0); }
    if (row == NX_THREAD) { nx_upto(&NX->over, 12000); exit_group(0); } /* not judged, and asks nothing: a wait would reap */
    nx_seen = 0;
    nx_upto(&NX->ended, 8000);
    NX->answer = nx_ask(row, c, &st, &asks, 6000); /* the tracer comes first */
    NX->asks = asks; NX->status = st; NX->told = (L)nx_seen;
    nx_upto(&NX->over, 8000);
    exit_group(0);
}
static L nx_seize(int row) {
    if (!nx_upto(&NX->ready, 4000)) return -1000;
    L r = ptrace(PTRACE_SEIZE, row == NX_THREAD ? NX->tid : NX->child, 0, 0);
    NX->go = 1;
    return r;
}
/* `block`: the tracer, a process of its own, so that one that never comes back can be ended. */
static void nx_blocked(int two) {
    int st = 0;
    if (!fork()) nx_parent(NX_BLOCK, two);
    on(17, 0);
    L w = nx_seize(NX_BLOCK);
    if (!w) do w = wait4(NX->child, &st, WALL, 0); while (w == -4);
    NX->at = rdtsc(); NX->bstatus = st; NX->back = w ? w : -1001;
    nx_upto(&NX->over, 8000);
    exit_group(0);
}
static int nx_round(int row, int two, int r) {
    struct ln l;
    int st = 0, junk;
    L asks = 0, first = 0, set = 0, p, late = 0, collected = 0;
    memset((void *)NX, 0, sizeof *NX);
    NX->cpu = -1;
    nx_seen = 0;
    if (!(p = fork())) {
        if (row == NX_WAITID) nx_child(row, two);
        if (row == NX_BLOCK) nx_blocked(two);
        nx_parent(row, two);
    }
    if (row == NX_PROC || row == NX_THREAD) { set = nx_seize(row); nx_upto(&NX->ended, 8000); }
    else nx_upto(&NX->ended, 8000);
    L c = row == NX_THREAD ? NX->tid : NX->child;
    if (row == NX_BLOCK) {
        U end = NX->ended + cycles_of_ms(2000);
        while (!NX->back && rdtsc() < end) nap(5000000);
        first = NX->back; st = (int)NX->bstatus;
        late = first ? (L)(us_of(NX->at - NX->ended) / 1000) : 2000;
        collected = first == c;
    } else {
        first = nx_ask(row, c, &st, &asks, 2000);
        if (first && row != NX_WAITID) collected = 1;
        U end = rdtsc() + cycles_of_ms(3000);
        while (!collected && rdtsc() < end) { /* what a sweep finds later, and waitid's own collect */
            if (wait4(c, first ? &junk : &st, WNOHANG | WALL, 0) == c) collected = 1; else nap(5000000);
        }
        late = (L)(us_of(rdtsc() - NX->ended) / 1000);
    }
    U told = nx_seen;
    if ((row == NX_PROC || row == NX_BLOCK) && collected) { U end = rdtsc() + cycles_of_ms(2000); while (!NX->answer && rdtsc() < end) nap(5000000); }
    nap(20000000);
    l.n = 0; ls(&l, "EXIT-TOLD "); ls(&l, nx_names[row]); ls(&l, two ? " two " : " one "); ld(&l, (U)r);
    ls(&l, " child "); lsd(&l, NX->child); ls(&l, " asked-for "); lsd(&l, c); ls(&l, " setup "); lsd(&l, set);
    ls(&l, " signals "); ld(&l, told); ls(&l, " asks "); lsd(&l, asks); ls(&l, " answer "); lsd(&l, first);
    ls(&l, " status "); lx(&l, (U)(unsigned)st); ls(&l, " collected "); ls(&l, collected ? "yes" : "no"); ls(&l, " after-ms "); lsd(&l, late);
    ls(&l, " parent-asks "); lsd(&l, NX->asks); ls(&l, " parent-answer "); lsd(&l, NX->answer); ls(&l, " parent-status "); lx(&l, (U)NX->status);
    ls(&l, " cpu "); lsd(&l, NX->cpu); le(&l);
    NX->over = 1;
    /* everything of the round gone before the next: its own processes, and what this one inherits from them */
    if (row == NX_BLOCK && !NX->back) sc(NR_KILL, p, SIGKILL, 0);
    U end = rdtsc() + cycles_of_ms(3000);
    int killed = 0;
    for (;;) {
        L w = wait4(-1, &junk, WNOHANG | WALL, 0);
        if (w < 0) return 1;
        if (w == 0) nap(5000000);
        if (rdtsc() < end) continue;
        if (killed) return 0;
        killed = 1; end = rdtsc() + cycles_of_ms(2000);
        if (NX->child > 0) sc(NR_KILL, NX->child, SIGKILL, 0);
        sc(NR_KILL, p, SIGKILL, 0);
    }
}
static void row_exittold(void) {
    NX = shared_page();
    if (getpid() != 1) sc(157, 36, 1, 0); /* Linux: prctl(PR_SET_CHILD_SUBREAPER), so `heir` inherits */
    on(17, nx_hit);
    for (int row = 0; row < NX_ROWS; row++) {
        for (int r = 0; r < NX_ONE; r++) if (!nx_round(row, 0, r)) { say("EXIT-TOLD a round did not end"); return; }
        for (int r = 0; r < NX_TWO; r++) if (!nx_round(row, 1, r)) { say("EXIT-TOLD a round did not end"); return; }
    }
    on(17, 0);
    say("EXIT-TOLD done");
}
/* --- NOTICE-PROMPT ------------------------------------------------------------------------------------------------------
   The parent told by another processor's switch while it runs. In every row above it sleeps, and a sleeper looks for a
   signal as it wakes. Here it calls getppid in a loop (`calls`) or spins in ring 3 (`spins`) from the child's exit_group,
   while the held thread still stands on its processor, until its handler has run, so the raise must reach it at its next return to ring 3, also in a kernel that remembers that
   a thread has nothing to take and skips the look. `skipped`: the returns whose look was skipped between the child's
   exit_group and the handler, by /proc/pax-held's `ret-ways` line; -1 where there is none. The child is `waitid`'s. */
#define NP_ROUNDS 15
static L np_skipped(void) {
    static char b[16384];
    L n = readfile("/proc/pax-held", b, sizeof b), v = 0;
    static const char key[] = "\nklock-held ret-ways fast ";
    const char *p = n > 0 ? find(b, b + n, key) : 0;
    if (!p) return -1;
    for (p += sizeof key - 1; p < b + n && *p >= '0' && *p <= '9'; p++) v = v * 10 + (*p - '0');
    return v;
}
static void np_run(int spins, volatile U *w, U until) {
    while (!*w && rdtsc() < until) {
        if (spins) for (int i = 0; i < 1000 && !*w; i++) __asm__ volatile("pause");
        else sc(NR_GETPPID, 0, 0, 0);
    }
}
static int np_round(int spins, int r) {
    struct ln l;
    int st = 0, junk;
    memset((void *)NX, 0, sizeof *NX);
    NX->cpu = -1;
    nx_seen = 0;
    L c = fork();
    if (!c) nx_child(NX_WAITID, 1);
    nx_upto(&NX->ended, 8000); /* asleep until then: busy, it would keep the child from finding its thread placed */
    L before = np_skipped();
    np_run(spins, &nx_seen, rdtsc() + cycles_of_ms(3000));
    U told = nx_seen, at = rdtsc();
    L answer = wait4(c, &st, WNOHANG, 0), after = np_skipped(); /* the one question, on the signal */
    nap(20000000);
    l.n = 0; ls(&l, spins ? "EXIT-PROMPT spins " : "EXIT-PROMPT calls "); ld(&l, (U)r); ls(&l, " child "); lsd(&l, c);
    ls(&l, " told "); ls(&l, told ? "yes" : "no"); ls(&l, " answer "); lsd(&l, answer); ls(&l, " status "); lx(&l, (U)(unsigned)st);
    ls(&l, " signals "); ld(&l, nx_seen); ls(&l, " skipped "); lsd(&l, before < 0 || after < 0 ? -1 : after - before);
    ls(&l, " after-ms "); lsd(&l, NX->ended ? (L)(us_of(at - NX->ended) / 1000) : -1); ls(&l, " cpu "); lsd(&l, NX->cpu); le(&l);
    if (answer == c) return 1;
    for (U end = rdtsc() + cycles_of_ms(5000); rdtsc() < end; nap(5000000)) if (wait4(c, &junk, WNOHANG, 0) == c) return 1;
    return 0;
}
static void row_exitprompt(void) {
    NX = shared_page();
    on(17, nx_hit);
    for (int spins = 0; spins < 2; spins++)
        for (int r = 0; r < NP_ROUNDS; r++) if (!np_round(spins, r)) { say("EXIT-PROMPT a round did not end"); return; }
    on(17, 0);
    say("EXIT-PROMPT done");
}
