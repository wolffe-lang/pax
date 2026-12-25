/* The wake answer: a private futex wake that finds nobody waiting is answered before the kernel lock. Run after the clock
   answer's rows, on the shipped kernel; tests/mpx6-smp.d/fwake-runtime.py judges the raw counts printed here.
     taken   100,000 private wakes of a word nobody waits on: how many were answered (/proc/pax-cpus' `fast` line, ` wakes `),
             the lock's takes by futex calls and the wakes that woke no one (/proc/pax-held)
     forked  a forked child's own main thread: 10,000 such wakes, as every compiler process makes them
     slot    one waiter parked on a word P: 10,000 wakes of a word whose count only a 1,024-slot table shares with P's are
             answered; 10,000 of a word that shares P's count are refused, and P's own wake still finds the waiter
     refuse  calls the answer must leave to the locked path, 100 each, and two it must take: their results
     pairs   a waiter and a waker a processor, 3 s a phase: the waker stores a new value (a plain store: a locked one would
             order the store before the call by itself) and wakes once; it sends no other wake until the waiter has seen the
             value, because a later wake would find a missed sleeper and hide the loss. The waker's store is moved
             through 8,000 cycles against the waiter's look, round by round.
               apart     each pair's word far from the others
               one-slot  the pairs' words share one count
               cold      the waker first stores to 24 lines the waiter's processor has just written, so its store to
                         the word waits behind them in the processor: the reordering a barrier must stop
             A wait of 1 s that ends by its deadline although the wake for a new value had returned 100 ms or more before
             that deadline is a lost wake; a waiter the host ran late is not. */
#define FW_MAX 16
#define FW_COLD 24
struct fw_snap { L wakes, waiters, takes, wake0; };
static void fw_take(struct fw_snap *s) {
    L n = readfile("/proc/pax-cpus", cl_buf, sizeof cl_buf);
    s->wakes = n > 0 ? cl_num(cl_buf, n, "fast answers", " wakes ") : -1;
    s->waiters = n > 0 ? cl_num(cl_buf, n, "fast answers", " waiters ") : -1;
    n = readfile("/proc/pax-held", cl_buf, sizeof cl_buf);
    s->takes = n > 0 ? cl_num(cl_buf, n, "klock-held takes", " futex ") : -1;
    s->wake0 = n > 0 ? cl_num(cl_buf, n, "klock-held futex", " wake0 ") : -1;
}
static volatile int fw_x[2];
static void fw_taken(void) {
    struct ln l = {0};
    struct fw_snap a, b;
    fw_take(&a);
    for (int i = 0; i < 100000; i++) futex(fw_x, FUTEX_WAKE_PRIVATE, 1);
    fw_take(&b);
    ls(&l, "SMP-FWAKE taken calls 100000 answered "); lsd(&l, b.wakes - a.wakes); ls(&l, " futex-takes ");
    lsd(&l, b.takes - a.takes); ls(&l, " wake0 "); lsd(&l, b.wake0 - a.wake0); le(&l);
}
static void fw_forked(void) {
    struct ln l = {0};
    volatile L *sh = shared_page();
    sh[0] = -1;
    L pid = fork();
    if (!pid) {
        struct fw_snap a, b;
        fw_take(&a);
        for (int i = 0; i < 10000; i++) futex(fw_x, FUTEX_WAKE_PRIVATE, 1);
        fw_take(&b);
        sh[0] = b.wakes - a.wakes;
        exit_group(0);
    }
    int st = -1;
    if (pid < 0 || wait4(pid, &st, 0, 0) != pid) exit_group(220);
    ls(&l, "SMP-FWAKE forked calls 10000 answered "); lsd(&l, sh[0]); ls(&l, " status "); lsd(&l, st); le(&l);
    sc(NR_MUNMAP, sh, 4096, 0);
}
static void fw_slot(void) {
    struct ln l = {0};
    struct fk_wait k;
    struct fw_snap a, b, c;
    char *m = map(1ul << 20, PROT_RW, MAP_PRIVATE_ANON);
    if ((L)m < 0 && (L)m > -4096) exit_group(221);
    volatile int *p = (volatile int *)(((U)m + 0x7fffful) & ~0x7fffful);
    volatile int *apart = (volatile int *)((U)p ^ 0x1004ul), *same_slot = (volatile int *)((U)p ^ 0x40100ul);
    *p = 0; *apart = 0; *same_slot = 0;
    int in = fk_start(&k, p, FUTEX_WAIT_PRIVATE);
    fw_take(&a);
    for (int i = 0; i < 10000; i++) futex(apart, FUTEX_WAKE_PRIVATE, 1);
    fw_take(&b);
    for (int i = 0; i < 10000; i++) futex(same_slot, FUTEX_WAKE_PRIVATE, 1);
    fw_take(&c);
    int woke = futex(p, FUTEX_WAKE_PRIVATE, 1);
    L r = fk_end(&k);
    ls(&l, "SMP-FWAKE slot parked "); ld(&l, in); ls(&l, " apart-answered "); lsd(&l, b.wakes - a.wakes);
    ls(&l, " same-answered "); lsd(&l, c.wakes - b.wakes); ls(&l, " same-refused "); lsd(&l, c.waiters - b.waiters);
    ls(&l, " woke "); lsd(&l, woke); ls(&l, " wait "); lsd(&l, r); le(&l);
    sc(NR_MUNMAP, m, 1ul << 20, 0);
}
static void fw_case(const char *name, L addr, L op, L val, L val3) {
    struct ln l = {0};
    struct fw_snap a, b;
    fw_take(&a);
    L r = sc6(NR_FUTEX, addr, op, val, 0, 0, val3);
    int all = 1;
    for (int i = 1; i < 100; i++) if (sc6(NR_FUTEX, addr, op, val, 0, 0, val3) != r) all = 0;
    fw_take(&b);
    ls(&l, "SMP-FWAKE case "); ls(&l, name); ls(&l, " result "); lsd(&l, r); ls(&l, " alike "); ld(&l, all);
    ls(&l, " answered "); lsd(&l, b.wakes - a.wakes); le(&l);
}
static void fw_refuse(void) {
    L x = (L)fw_x;
    void *gone = map(4096, PROT_RW, MAP_PRIVATE_ANON);
    sc(NR_MUNMAP, gone, 4096, 0);
    fw_case("shared", x, FUTEX_WAKE, 1, 0);
    fw_case("none", x, FUTEX_WAKE_PRIVATE, 0, 0);
    fw_case("negative", x, FUTEX_WAKE_PRIVATE, 0x80000000l, 0);
    fw_case("misaligned", x + 1, FUTEX_WAKE_PRIVATE, 1, 0);
    fw_case("empty-bitset", x, 138, 1, 0);
    fw_case("realtime", x, 129 | 256, 1, 0);
    fw_case("kernel-half", (L)0xffff800000000000ul, FUTEX_WAKE_PRIVATE, 1, 0);
    fw_case("bitset", x, 138, 1, 1);
    fw_case("unmapped", (L)gone, FUTEX_WAKE_PRIVATE, 1, 0);
}
static struct fw_pair {
    volatile int *w;
    volatile int seen, done; /* the value the waiter last saw; the value whose wake has returned */
    volatile U done_at, rounds, woken, lost;
    U pad[8];
} fw_p[FW_MAX];
static volatile U fw_lines[FW_MAX][FW_COLD * 8];
static volatile int fw_halt, fw_cold_on;
static void fw_waiter(void *arg) {
    struct fw_pair *p = arg;
    U k = (U)(p - fw_p), rel[2] = { 1, 0 };
    int v = 0;
    while (!__atomic_load_n(&fw_halt, __ATOMIC_ACQUIRE)) {
        if (fw_cold_on) for (int i = 0; i < FW_COLD; i++) fw_lines[k][i * 8]++;
        __atomic_store_n(&p->seen, v, __ATOMIC_RELEASE);
        U t0 = rdtsc(); /* the deadline is 1 s after this or later */
        L r = sc6(NR_FUTEX, (L)p->w, FUTEX_WAIT_PRIVATE, v, (L)rel, 0, 0);
        int n = __atomic_load_n(p->w, __ATOMIC_ACQUIRE);
        if (r == 0) p->woken++;
        if (r == -110 && n != v && __atomic_load_n(&p->done, __ATOMIC_ACQUIRE) == n && p->done_at < t0 + cycles_of_ms(900))
            p->lost++;
        v = n;
    }
}
static void fw_waker(void *arg) {
    struct fw_pair *p = arg;
    U k = (U)(p - fw_p);
    int v = 0;
    while (!__atomic_load_n(&fw_halt, __ATOMIC_ACQUIRE)) {
        if (__atomic_load_n(&p->seen, __ATOMIC_ACQUIRE) != v) { yield(); continue; }
        U t = rdtsc() + p->rounds * 37 % 8000;
        while (rdtsc() < t) {}
        v++;
        if (fw_cold_on) for (int i = 0; i < FW_COLD; i++) __atomic_store_n(&fw_lines[k][i * 8], (U)v, __ATOMIC_RELAXED);
        __atomic_store_n(p->w, v, __ATOMIC_RELEASE);
        futex(p->w, FUTEX_WAKE_PRIVATE, 1);
        p->done_at = rdtsc();
        __atomic_store_n(&p->done, v, __ATOMIC_RELEASE);
        p->rounds++;
    }
}
static void fw_phase(const char *name, char *m, int one_slot, int cold, U pairs) {
    struct ln l = {0};
    struct thr tw[FW_MAX], tk[FW_MAX];
    struct fw_snap a, b;
    fw_halt = 0;
    fw_cold_on = cold;
    for (U k = 0; k < pairs; k++) {
        struct fw_pair z = {0};
        /* words that share one count: the count's hash is linear in XOR, and each of these four differences hashes to 0 */
        U off = one_slot ? (k & 1) * 0x40100ul ^ (k >> 1 & 1) * 0x80200ul ^ (k >> 2 & 1) * 0x100400ul ^ (k >> 3 & 1) * 0x200800ul
                         : k * 0x1040ul;
        fw_p[k] = z;
        fw_p[k].w = (volatile int *)((U)m ^ off);
        *fw_p[k].w = 0;
    }
    fw_take(&a);
    for (U k = 0; k < pairs; k++)
        if (spawn(&tw[k], fw_waiter, &fw_p[k]) < 0 || spawn(&tk[k], fw_waker, &fw_p[k]) < 0) exit_group(222);
    nap(3000000000ul);
    __atomic_store_n(&fw_halt, 1, __ATOMIC_RELEASE);
    U rounds = 0, woken = 0, lost = 0;
    for (U k = 0; k < pairs; k++) { join(&tk[k]); join(&tw[k]); } /* a waiter's 1 s deadline bounds its last wait */
    for (U k = 0; k < pairs; k++) { rounds += fw_p[k].rounds; woken += fw_p[k].woken; lost += fw_p[k].lost; }
    fw_take(&b);
    ls(&l, "SMP-FWAKE pairs "); ls(&l, name); ls(&l, " pairs "); ld(&l, pairs); ls(&l, " rounds "); ld(&l, rounds);
    ls(&l, " woken "); ld(&l, woken); ls(&l, " lost "); ld(&l, lost); ls(&l, " answered "); lsd(&l, b.wakes - a.wakes);
    ls(&l, " refused "); lsd(&l, b.waiters - a.waiters); le(&l);
}
static void row_fwake(U ncpu) {
    U pairs = ncpu < 1 ? 1 : ncpu > FW_MAX ? FW_MAX : ncpu;
    fw_taken();
    fw_forked();
    fw_slot();
    fw_refuse();
    char *m = map(8ul << 20, PROT_RW, MAP_PRIVATE_ANON);
    if ((L)m < 0 && (L)m > -4096) exit_group(223);
    m = (char *)(((U)m + 0x3ffffful) & ~0x3ffffful);
    fw_phase("apart", m, 0, 0, pairs);
    fw_phase("one-slot", m, 1, 0, pairs);
    fw_phase("cold", m, 0, 1, pairs);
    say("SMP-FWAKE done");
}
