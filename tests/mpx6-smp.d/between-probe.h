/* The same freestanding program runs on Linux (between-linux) and PAX (between).
   between-pm alone uses the disposable kernel built by between-stage.py. All
   intervals and thread results go to the serial log; between.py judges them. */
#define BT_GETRES 229
#define BT_MARK 0x5105bf00L
static U bt_stamp(void) {
    unsigned a, d;
    __asm__ volatile("lfence; rdtsc; lfence" : "=a"(a), "=d"(d) :: "memory");
    return a | ((U)d << 32);
}
static U bt_now(L c) {
    U p[2];
    if (cg(c, p) || p[1] >= CL_SEC) exit_group(201);
    return p[0] * CL_SEC + p[1];
}
static void bt_line(const char *name, U id, U a, U b, U c, U d) {
    struct ln l = {0};
    ls(&l, "BETWEEN "); ls(&l, name);
    U v[] = {id, a, b, c, d};
    for (int i = 0; i < 5; i++) { lc(&l, ' '); ld(&l, v[i]); }
    le(&l);
}
static void bt_short(L c) {
    U small = 0, forward = 0, back = 0, minimum = ~0ul;
    for (int i = 0; i < 64; i++) {
        U start = bt_stamp(), a = bt_now(c);
        for (int j = 0; j < 512; j++) __asm__ volatile("");
        U b = bt_now(c), span = bt_stamp() - start;
        if (b < a) back++;
        if (span >= tsc_hz / 500) continue; /* under 2 ms by a second clock */
        small++;
        if (b > a && b - a < CL_NS) {
            forward++;
            if (b - a < minimum) minimum = b - a;
        }
    }
    bt_line("short", c, small, forward, back, minimum);
}
static void bt_res(int linux_host) {
    for (int c = 0; c < 12; c++) {
        /* 10 is reserved; 8 and 9 can require an RTC not present on a VM. */
        if (linux_host && c >= 8 && c <= 10) continue;
        U p[2] = {~0ul, ~0ul};
        L rc = sc(BT_GETRES, c, p, 0), nil = sc(BT_GETRES, c, 0, 0);
        bt_line("res", c, -rc, -nil, p[0], p[1]);
        if (!linux_host || (c != 5 && c != 6)) bt_short(c);
    }
    U p[2] = {42, 21};
    L bad = sc(BT_GETRES, 12, p, 0), fault = sc(BT_GETRES, 1, 1, 0);
    bt_line("errno", 0, -bad, -fault, p[0], p[1]);
}
static U bt_go, bt_stop, bt_ready, bt_turn, bt_previous, bt_count, bt_race;
static U bt_load(U *p) { return __atomic_load_n(p, __ATOMIC_ACQUIRE); }
static void bt_set(U *p, U x) { __atomic_store_n(p, x, __ATOMIC_RELEASE); }
static void bt_spin(void *arg) {
    (void)arg;
    U start = bt_now(3);
    bt_set(&bt_ready, 1);
    while (!bt_load(&bt_stop)) __asm__ volatile("pause");
    bt_line("spin", 0, start, bt_now(3), 0, 0);
}
static void bt_cpu(void) {
    struct thr t = {0};
    for (U busy = 0; busy <= 1; busy++) {
        if (busy) {
            if (spawn(&t, bt_spin, 0) < 0) exit_group(202);
            while (!bt_load(&bt_ready)) yield();
        }
        U w = bt_now(1), p = bt_now(2), s = bt_now(3);
        nap(100000000);
        U t1 = bt_now(3), p1 = bt_now(2), w1 = bt_now(1);
        if (busy) { bt_set(&bt_stop, 1); join(&t); }
        bt_line("sleep", busy, w1 - w, p1 - p, t1 - s, bt_now(2) - p);
    }
}
struct bt_worker {
    struct thr t;
    U cpu, apic, back, cycles, rounds;
} __attribute__((aligned(64)));
static void bt_read(void *arg) {
    struct bt_worker *w = arg;
    /* PAX validates an affinity mask but does not pin. Record the APICs
       actually observed, not the logical position in the handoff. */
    w->apic = 0;
    __atomic_fetch_add(&bt_ready, 1, __ATOMIC_RELEASE);
    while (!bt_load(&bt_go)) yield();
    if (bt_race) {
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
        U turn = i * bt_count + w->cpu;
        while (bt_load(&bt_turn) != turn) __asm__ volatile("pause");
        w->apic |= 1ul << (apic_id() % 64);
        U now = bt_now(1);
        if (now < bt_previous) w->back++;
        bt_previous = now;
        bt_set(&bt_turn, turn + 1);
        w->rounds++;
    }
    while (bt_load(&bt_turn) != 32 * bt_count) __asm__ volatile("pause");
    U p[2] = {0}, start = bt_stamp();
    for (int i = 0; i < 50000; i++) if (cg(1, p)) exit_group(205);
    w->cycles = bt_stamp() - start;
}
static U bt_hook(U k) { return (U)sc(NR_GETPPID, BT_MARK + k, 0, 0); }
static void bt_group(U n, int race) {
    struct bt_worker *w = (void *)cl_page((n * sizeof *w + 4095) / 4096);
    struct cl_snap a, b;
    bt_set(&bt_ready, 0);
    bt_count = n; bt_race = race;
    for (U i = 0; i < n; i++) {
        w[i].cpu = i;
        if (spawn(&w[i].t, bt_read, w+i) < 0) exit_group(206);
    }
    while (bt_load(&bt_ready) != n) yield();
    cl_take(&a);
    U wraps = race ? bt_hook(1) : 0, ns = race ? bt_hook(2) : 0, start = bt_stamp();
    bt_set(&bt_go, 1);
    for (U i = 0; i < n; i++) join(&w[i].t);
    U elapsed = bt_stamp() - start;
    if (race) bt_line("race", n, bt_hook(1) - wraps, bt_hook(2) - ns, elapsed, tsc_hz);
    cl_take(&b);
    for (U i = 0; i < n; i++) bt_line("worker", i, w[i].apic, w[i].rounds, w[i].back, w[i].cycles);
    bt_line("group", n, bt_load(&bt_turn), b.answers - a.answers, b.wakes - a.wakes, b.other - a.other);
}
static void bt_pm(void) {
    U pm[2] = {0};
    L r = sc(BT_GETRES, 1, pm, 0);
    bt_line("fallback", bt_hook(7), bt_hook(0), -r, pm[0], pm[1]);
    bt_short(1);
    for (int k = 0; k < 2; k++) {
        U fine = 0, outside = 0;
        for (int i = 0; i < 128; i++) {
            U a = bt_now(1), event = bt_hook(k ? 8 : 3), b = bt_now(1);
            if (!event) exit_group(208);
            if (event % CL_NS) fine++;
            if (event < a || event > b) outside++;
        }
        bt_line("input", k, fine, outside, bt_hook(6), 0);
    }
    /* Keep CPU 0 waking through at least twelve real 24-bit wraps. Each
       endpoint brackets the same clock's tick and firmware reading. */
    U w = bt_hook(1), t = bt_hook(4), ns = bt_hook(2), first = bt_now(1), start = bt_stamp();
    for (U i = 1; i <= 12; i++) {
        nap(5000000000ul);
        U now = bt_now(1), fw = bt_hook(2), ticks = bt_hook(4), end = bt_stamp();
        bt_line("drift", i, now-first, fw-ns, ticks-t, end-start);
    }
    bt_line("wrap", 0, w, bt_hook(1), tsc_hz, bt_hook(0));
    bt_group(4, 1);
}
static void bt_main(const char *mode) {
    int host = same(mode, "between-linux");
    calibrate_tsc();
    if (!host) nap(1200000000); /* past the scheduler's calibration */
    if (same(mode, "between-pm")) bt_pm();
    else {
        bt_res(host);
        bt_cpu();
        if (!host) {
            struct snap z;
            if (!take(&z) || (z.started != 1 && z.started != 16)) exit_group(207);
            bt_group((U)z.started, 0);
        }
    }
    say("BETWEEN done");
    exit_group(0);
}
