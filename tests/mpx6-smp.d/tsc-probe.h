/* The TSC's answer to a relative wait (the tscwait kind: TSC-AFTER, and TSC-AFTER-FALLBACK in its second boot).
   TW_WORKERS processes, TW_WAITS relative waits each, in turn FUTEX_WAIT on a word that keeps its value (it ends by
   its timeout), nanosleep and poll with no descriptor: every one a call of kernel/timer's `after_ns`. Each timeout
   is uniform in 0..20 ms and each wait follows a spin of 0..10 ms, so the waits start at every phase of the tick. A
   test kernel given `pax.tscafter` reckons each wait's tick by the clock and by the TSC and counts how they compare
   (getppid(TSC_REPORT): `testwords: tscafter calls C fast F early E late L latemax M`); the probe says, a worker a
   line, its waits, those whose CLOCK_MONOTONIC (the tick count) moved less than the timeout (mono-early), the calls
   refused, and the most a wait ran past its timeout by the TSC at the probe's rate. Before the first wait the probe
   naps 1.5 s, past the second of ticks after which the kernel fixes its TSC rate, and says what CPUID says of the
   TSC (leaf 0x80000007 EDX bit 8: invariant). */
#define TSC_REPORT 0x5105cd02ul
#define TW_WORKERS 4
#define TW_WAITS 500
#define TW_FUTEX_WAIT_PRIVATE 128
#define TW_ETIMEDOUT 110

static void tw_report(void) { sc(NR_GETPPID, TSC_REPORT, 0, 0); }
static U tw_invariant(void) {
    unsigned a = 0x80000000u, b, c = 0, d;
    __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    if (a < 0x80000007u) return 0;
    a = 0x80000007u; c = 0;
    __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    return (d >> 8) & 1;
}
static void tw_worker(int w) {
    U seed = (0x9e3779b97f4a7c15ul * (U)(w + 1)) ^ rdtsc();
    U monoearly = 0, refused = 0, late_us = 0, per_us = tsc_hz / 1000000 ? tsc_hz / 1000000 : 1;
    static volatile int word;
    struct ln l;
    for (int i = 0; i < TW_WAITS; i++) {
        U x = xr(&seed);
        U ns = x % 20000001ul;
        U spin_end = rdtsc() + ((x >> 40) % 10000ul) * per_us;
        while (rdtsc() < spin_end) __asm__ volatile("pause");
        U want = ns;
        U m0 = mono_ns(), t0 = rdtsc();
        L r;
        if (i % 3 == 0) {
            U ts[2] = { ns / 1000000000ul, ns % 1000000000ul };
            r = sc6(NR_FUTEX, (L)&word, TW_FUTEX_WAIT_PRIVATE, 0, (L)ts, 0, 0);
            if (r != -TW_ETIMEDOUT) refused++;
        } else if (i % 3 == 1) {
            U ts[2] = { ns / 1000000000ul, ns % 1000000000ul };
            r = sc(NR_NANOSLEEP, ts, 0, 0);
            if (r != 0) refused++;
        } else {
            want = (1 + ns / 1000000ul) * 1000000ul; /* poll's timeout is in milliseconds, 1 at least (0 reckons none) */
            r = sc(NR_POLL, 0, 0, (L)(1 + ns / 1000000ul));
            if (r != 0) refused++;
        }
        U t1 = rdtsc(), m1 = mono_ns();
        if (m1 - m0 < want) monoearly++;
        U ran = (t1 - t0) / per_us * 1000ul; /* nanoseconds at the probe's rate */
        if (ran > want && (ran - want) / 1000ul > late_us) late_us = (ran - want) / 1000ul;
    }
    l.n = 0; ls(&l, "SMP-TSC worker "); ld(&l, (U)w); ls(&l, " waits "); ld(&l, TW_WAITS); ls(&l, " mono-early ");
    ld(&l, monoearly); ls(&l, " refused "); ld(&l, refused); ls(&l, " late-max-us "); ld(&l, late_us); le(&l);
}
static void row_tscwait(void) {
    struct ln l;
    L kids[TW_WORKERS];
    nap(1500000000ul);
    l.n = 0; ls(&l, "SMP-TSC start invariant "); ld(&l, tw_invariant()); ls(&l, " tsc-hz "); ld(&l, tsc_hz); le(&l);
    tw_report();
    for (int w = 0; w < TW_WORKERS; w++) {
        kids[w] = fork();
        if (kids[w] == 0) { tw_worker(w); exit_group(0); }
    }
    int bad = 0;
    for (int w = 0; w < TW_WORKERS; w++) {
        int st = 0;
        if (kids[w] <= 0 || wait4(kids[w], &st, 0, 0) != kids[w] || st) bad++;
    }
    tw_report();
    l.n = 0; ls(&l, "SMP-TSC done workers "); ld(&l, TW_WORKERS); ls(&l, " bad "); ld(&l, (U)bad); le(&l);
}
