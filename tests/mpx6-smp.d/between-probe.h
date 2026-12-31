/* The same freestanding program runs on Linux (between-linux) and PAX (between).
   between-pm alone uses the disposable kernel built by between-stage.py. All
   intervals and thread results go to the serial log; between.py judges them. */
#define BT_GETRES 229
#define BT_MARK 0x5105bf00L
static U between_stamp(void) {
    unsigned a, d;
    __asm__ volatile("lfence; rdtsc; lfence" : "=a"(a), "=d"(d) :: "memory");
    return a | ((U)d << 32);
}
static U between_now(L c) {
    U p[2];
    if (cg(c, p) || p[1] >= CL_SEC) exit_group(201);
    return p[0] * CL_SEC + p[1];
}
static void between_line(const char *name, U id, U a, U b, U c, U d) {
    struct ln l = {0};
    ls(&l, "BETWEEN "); ls(&l, name);
    U v[] = {id, a, b, c, d};
    for (int i = 0; i < 5; i++) { lc(&l, ' '); ld(&l, v[i]); }
    le(&l);
}
static void between_short(L c) {
    U small = 0, forward = 0, back = 0, minimum = ~0ul;
    for (int i = 0; i < 64; i++) {
        U start = between_stamp(), a = between_now(c);
        for (int j = 0; j < 512; j++) __asm__ volatile("");
        U b = between_now(c), span = between_stamp() - start;
        if (b < a) back++;
        if (span >= tsc_hz / 500) continue; /* under 2 ms by a second clock */
        small++;
        if (b > a && b - a < CL_NS) {
            forward++;
            if (b - a < minimum) minimum = b - a;
        }
    }
    between_line("short", c, small, forward, back, minimum);
}
static void between_res(int linux_host) {
    for (int c = 0; c < 12; c++) {
        /* 10 is reserved; 8 and 9 can require an RTC not present on a VM. */
        if (linux_host && c >= 8 && c <= 10) continue;
        U p[2] = {~0ul, ~0ul};
        L rc = sc(BT_GETRES, c, p, 0), nil = sc(BT_GETRES, c, 0, 0);
        between_line("res", c, -rc, -nil, p[0], p[1]);
        if (!linux_host || (c != 5 && c != 6)) between_short(c);
    }
    U p[2] = {42, 21};
    L bad = sc(BT_GETRES, 12, p, 0), fault = sc(BT_GETRES, 1, 1, 0);
    between_line("errno", 0, -bad, -fault, p[0], p[1]);
}
static U between_high;
static U between_go, between_stop, between_ready, between_turn, between_previous, between_count, between_race;
static U between_load(U *p) { return __atomic_load_n(p, __ATOMIC_ACQUIRE); }
static void between_set(U *p, U x) { __atomic_store_n(p, x, __ATOMIC_RELEASE); }
static void between_spin(void *arg) {
    (void)arg;
    /* The process samples must enclose this same run, including any
       quantum before the parent gets a turn to start its own window. */
    U group0 = between_now(2), start = between_now(3);
    between_set(&between_ready, 1);
    while (!between_load(&between_stop)) __asm__ volatile("pause");
    U end = between_now(3), group1 = between_now(2);
    between_line("spin", 0, start, end, group0, group1);
}
static void between_cpu(void) {
    struct thr t = {0};
    for (U busy = 0; busy <= 1; busy++) {
        if (busy) {
            if (spawn(&t, between_spin, 0) < 0) exit_group(202);
            while (!between_load(&between_ready)) yield();
        }
        U w = between_now(1), p = between_now(2), s = between_now(3);
        nap(100000000);
        U t1 = between_now(3), p1 = between_now(2), w1 = between_now(1);
        if (busy) { between_set(&between_stop, 1); join(&t); }
        between_line("sleep", busy, w1 - w, p1 - p, t1 - s, between_now(2) - p);
    }
}
struct between_worker {
    struct thr t;
    U cpu, apic, back, cycles, rounds;
} __attribute__((aligned(64)));
static void between_read(void *arg) {
    struct between_worker *w = arg;
    /* PAX validates an affinity mask but does not pin. Record the APICs
       actually observed, not the logical position in the handoff. */
    w->apic = 0;
    __atomic_fetch_add(&between_ready, 1, __ATOMIC_RELEASE);
    while (!between_load(&between_go)) yield();
    if (between_race) {
        /* Each kernel call reads a batch with interrupts masked and the
           kernel lock released. The other callers do the same on their CPUs. */
        for (int i = 0; i < 32; i++) {
            w->apic |= 1ul << (apic_id() % 64);
            if (sc(NR_GETPPID, BT_MARK + 5, 0, 0) != 512) exit_group(204);
            w->rounds++;
        }
        return;
    }
    for (U i = 0; i < 32; i++) {
        U turn = i * between_count + w->cpu;
        while (between_load(&between_turn) != turn) __asm__ volatile("pause");
        w->apic |= 1ul << (apic_id() % 64);
        U now = between_now(1);
        if (now < between_previous) w->back++;
        between_previous = now;
        between_set(&between_turn, turn + 1);
        w->rounds++;
    }
    while (between_load(&between_turn) != 32 * between_count) __asm__ volatile("pause");
    U p[2] = {0}, start = between_stamp();
    /* A previous answer is acquired before each call. Any later reader
       may publish while this one runs: compare only with the old bound. */
    for (int i = 0; i < 50000; i++) {
        U previous = between_load(&between_high);
        if (cg(1, p)) exit_group(205);
        U now = p[0]*CL_SEC + p[1];
        if (now < previous) w->back++;
        while (previous < now && !__atomic_compare_exchange_n(&between_high, &previous, now, 0,
                                                              __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {}
    }
    w->cycles = between_stamp() - start;
}
static U between_hook(U k) { return (U)sc(NR_GETPPID, BT_MARK + k, 0, 0); }
static void between_group(U n, int race) {
    struct between_worker *w = (void *)cl_page((n * sizeof *w + 4095) / 4096);
    struct cl_snap a, b;
    between_set(&between_ready, 0);
    between_count = n; between_race = race;
    for (U i = 0; i < n; i++) {
        w[i].cpu = i;
        if (spawn(&w[i].t, between_read, w+i) < 0) exit_group(206);
    }
    while (between_load(&between_ready) != n) yield();
    cl_take(&a);
    U wraps = race ? between_hook(1) : 0, ns = race ? between_hook(2) : 0, start = between_stamp();
    between_set(&between_go, 1);
    for (U i = 0; i < n; i++) join(&w[i].t);
    U elapsed = between_stamp() - start;
    if (race) between_line("race", n, between_hook(1) - wraps, between_hook(2) - ns, elapsed, tsc_hz);
    cl_take(&b);
    for (U i = 0; i < n; i++) between_line("worker", i, w[i].apic, w[i].rounds, w[i].back, w[i].cycles);
    between_line("group", n, between_load(&between_turn), b.answers - a.answers, b.wakes - a.wakes, b.other - a.other);
}
static void between_pm(void) {
    U pm[2] = {0};
    L r = sc(BT_GETRES, 1, pm, 0);
    between_line("pivot", 0, between_hook(9), 0, 0, 0);
    between_line("fallback", between_hook(7), between_hook(0), -r, pm[0], pm[1]);
    between_short(1);
    for (int k = 0; k < 2; k++) {
        U fine = 0, outside = 0;
        for (int i = 0; i < 128; i++) {
            U a = between_now(1), event = between_hook(k ? 8 : 3), b = between_now(1);
            if (!event) exit_group(208);
            if (event % CL_NS) fine++;
            if (event < a || event > b) outside++;
        }
        between_line("input", k, fine, outside, between_hook(6), 0);
    }
    /* Keep CPU 0 waking through at least twelve real 24-bit wraps. Each
       endpoint brackets the same clock's tick and firmware reading. */
    U w = between_hook(1), t = between_hook(4), ns = between_hook(2), first = between_now(1), start = between_stamp();
    for (U i = 1; i <= 12; i++) {
        nap(5000000000ul);
        U now = between_now(1), fw = between_hook(2), ticks = between_hook(4), end = between_stamp();
        between_line("drift", i, now-first, fw-ns, ticks-t, end-start);
    }
    between_line("wrap", 0, w, between_hook(1), tsc_hz, between_hook(0));
    between_group(4, 1);
}
/* A staged AP tick observes an injected cycle displacement. Wait via the
   ordinary scheduler for that AP to take its sample, then verify that
   two later checks cannot promote the source again. */
static void between_late(void) {
    U a[2]={0}, b[2]={0}, last[2]={0};
    nap(1200000000);
    if (sc(BT_GETRES, 1, a, 0)) exit_group(221);
    U before=between_now(1), ceiling=between_hook(16), seed=~0ul;
    for (int i=0; i<100 && seed==~0ul; i++) {
        nap(10000000);
        seed=between_hook(17);
    }
    U after=between_now(1);
    if (sc(BT_GETRES, 1, b, 0)) exit_group(222);
    between_group(2, 0);
    nap(2200000000ul);
    if (sc(BT_GETRES, 1, last, 0)) exit_group(223);
    between_line("shift", 0, before, ceiling, seed, after);
    between_line("steps", 0, a[1], b[1], last[1], between_now(1));
    say("BETWEEN done");
    exit_group(0);
}
static void between_main(const char *mode) {
    int host = same(mode, "between-linux");
    calibrate_tsc();
    if (!host) nap(1200000000); /* past the scheduler's calibration */
    if (same(mode, "between-pm")) between_pm();
    else {
        between_res(host);
        between_cpu();
        if (!host) {
            struct snap z;
            if (!take(&z) || z.started < 1 || z.active != z.started) exit_group(207);
            between_group((U)z.started, 0);
        }
    }
    say("BETWEEN done");
    exit_group(0);
}
