/* No private calls or test kernel. smpprobe clock-warp measures a pair of
   processors; clock-cost runs both loads on a machine with 16 processors.
   These are measurements of candidate arithmetic, not of a changed kernel. */
#define WARP_PAIRS 8192
#define WARP_BLOCK 32
#define WARP_BIT (1ul << 63)
static U warp_token __attribute__((aligned(128)));
struct warp_side {
    U minimum, back, first, last, changes, low, high, tick0, tick1;
} __attribute__((aligned(128)));
static struct warp_side warp_side[2];
static U warp_diff[WARP_PAIRS];
static U warp_around[WARP_PAIRS / WARP_BLOCK + 1];
static U warp_guard;
static U warp_max(U *floor, U candidate) {
    U old = between_load(floor);
    while (old < candidate) {
        if (__atomic_compare_exchange_n(floor, &old, candidate, 0,
                                        __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return candidate;
    }
    return old;
}

/* Pass the full timestamp and one turn bit in a single atomic word. There
   is no CPUID in the transfer being measured. Record migration separately,
   outside each block, and use only blocks on two distinct processors. */
static void warp_pair(void *arg) {
    U side = (U)arg, mine = side ? WARP_BIT : 0;
    struct warp_side *s = &warp_side[side];
    s->minimum = s->low = ~0ul;
    s->first = apic_id();
    for (U i = 0; i < 2 * WARP_PAIRS; i++) {
        if (i == WARP_PAIRS) s->tick0 = between_now(1);
        if (i % WARP_BLOCK == 0 && apic_id() != s->first) s->changes++;
        U prev;
        while (((prev = between_load(&warp_token)) & WARP_BIT) != mine) __asm__ volatile("pause");
        if (!side && i >= WARP_PAIRS && i % WARP_BLOCK == 0)
            warp_around[(i-WARP_PAIRS)/WARP_BLOCK] = between_now(1) / CL_NS;
        U now = between_stamp();
        between_set(&warp_token, now | (mine ^ WARP_BIT));
        prev &= ~WARP_BIT;
        if (now & WARP_BIT) exit_group(211);
        if (!prev) continue;
        if (now <= prev) s->back++;
        U d = now - prev;
        if (i < WARP_PAIRS) {
            if (d < s->minimum) s->minimum = d;
        } else {
            if (side) warp_diff[i - WARP_PAIRS] = d;
            if (d < s->low) s->low = d;
            if (d > s->high) s->high = d;
        }
    }
    s->last = apic_id();
    s->tick1 = between_now(1);
}
static U warp_cpuid(U leaf, U bit, int ecx) {
    unsigned a = leaf, b, c = 0, d;
    __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    return ((ecx ? c : d) >> bit) & 1;
}
/* CPUID only: need neither an installed test kernel nor a timed load.
   Print the raw advertised leaves too; a hypervisor is not an invariant
   counter and a vendor string alone is not a clock contract. */
static U source_leaf(unsigned leaf, int vendor) {
    unsigned a=leaf, b, c=0, d;
    __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    struct ln l={0};
    ls(&l,"CLOCK-SOURCE "); lx(&l,leaf);
    unsigned fields[]={a,b,c,d};
    for (int i=0; i<4; i++) { lc(&l,' '); lx(&l,fields[i]); }
    if (vendor) {
        unsigned letters[]={b, vendor==1 ? d : c, vendor==1 ? c : d};
        lc(&l,' ');
        for (int i=0; i<12; i++) {
            unsigned ch=(letters[i/4] >> ((i%4)*8)) & 255;
            if (ch >= 32 && ch < 127) lc(&l,ch);
        }
    }
    le(&l);
    return a;
}
static void source_main(void) {
    U top=source_leaf(0,1);
    if (top >= 1) source_leaf(1,0);
    if (top >= 6) source_leaf(6,0);
    if (source_leaf(0x80000000,0) >= 0x80000007) source_leaf(0x80000007,0);
    U guest=warp_cpuid(1,31,1);
    if (guest && source_leaf(0x40000000,2) >= 0x40000001) source_leaf(0x40000001,0);
    struct ln l={0};
    ls(&l,"CLOCK-SOURCE hypervisor "); ld(&l,guest); ls(&l," invariant "); ld(&l,tw_invariant()); le(&l);
    exit_group(0);
}
static void warp_main(void) {
    calibrate_tsc();
    struct thr t = {0};
    if (spawn(&t, warp_pair, (void *)1) < 0) exit_group(212);
    warp_pair(0);
    join(&t);
    between_line("qualification", WARP_PAIRS, tsc_hz, warp_cpuid(1, 31, 1), tw_invariant(), CL_NS);
    for (U i = 0; i < 2; i++) {
        struct warp_side *s = warp_side+i;
        between_line("bracket", i, s->minimum, s->low, s->high, s->back);
        between_line("placement", i, s->first, s->last, s->changes, s->tick1 - s->tick0);
    }
    /* Replay the very same handoffs, changing only the offset of B after
       qualification. One nanosecond either side, not just a fraction of
       one: even integral-ns conversion can distinguish the two. */
    /* The next block's first read by A follows B's last release. Discard
       the terminal block (no following marker) and any crossing a tick. */
    U gap = ~0ul, quantum = (tsc_hz + CL_SEC - 1) / CL_SEC, used = 0;
    for (U i = 0; i < WARP_PAIRS - WARP_BLOCK; i++) {
        U block = i / WARP_BLOCK;
        if (warp_around[block] != warp_around[block+1]) continue;
        used++;
        if (warp_diff[i] < gap) gap = warp_diff[i];
    }
    if (gap <= quantum || !quantum || !used || warp_side[1].minimum <= quantum) exit_group(213);
    between_line("window", 0, gap, quantum, used, WARP_BLOCK);
    for (U p = 0; p < 3; p++) {
        U step = p == 2 ? warp_side[1].minimum - quantum : (p ? gap + quantum : gap - quantum);
        U back = 0, worst = 0, clamped = 0;
        for (U i = 0; i < WARP_PAIRS - WARP_BLOCK; i++) {
            U block = i / WARP_BLOCK;
            if (warp_around[block] != warp_around[block+1]) continue;
            U a = CL_SEC, b = a + warp_diff[i] - step;
            if (b < a) { back++; if (a-b > worst) worst = a-b; }
            between_set(&warp_guard, 0);
            U left = warp_max(&warp_guard, a), right = warp_max(&warp_guard, b);
            if (right < left) clamped++;
        }
        between_line("offset", p, step, back, worst, clamped);
    }
    say("BETWEEN done");
    exit_group(0);
}

/* Rotate all six orders. A: syscall as shipped. B: A plus the ordered
   timestamp. C: B plus a shared maximum (same aligned cache line across
   workers). C-B isolates that operation. Never use the tick-valued result
   as the CAS input: almost all calls would avoid the store. */
#define COST_N 20000
static U cost_floor __attribute__((aligned(128)));
static U cost_arrivals __attribute__((aligned(128)));
static U cost_n;
static const U cost_orders[][3] = {{0,1,2},{2,1,0},{1,2,0},{0,2,1},{2,0,1},{1,0,2}};
struct cost_state {
    struct thr t;
    U elapsed[6][3], wins[6];
} __attribute__((aligned(128)));
static void cost_worker(void *arg) {
    struct cost_state *s = arg;
    U p[2] __attribute__((aligned(16))) = {0};
    for (U i = 0; i < 256; i++) if (cg(1, p)) exit_group(214);
    for (U r = 0; r < 6; r++) {
        for (U k = 0; k < 3; k++) {
            U mode = cost_orders[r][k];
            __atomic_fetch_add(&cost_arrivals, 1, __ATOMIC_ACQ_REL);
            while (between_load(&cost_arrivals) < cost_n * (3*r+k+1)) __asm__ volatile("pause");
            U wins = 0, begin = between_stamp();
            for (int j = 0; j < COST_N; j++) {
                if (cg(1, p)) exit_group(215);
                if (mode) {
                    U candidate = between_stamp();
                    if (mode == 2) {
                        U old = between_load(&cost_floor);
                        while (old < candidate) {
                            if (__atomic_compare_exchange_n(&cost_floor, &old, candidate, 0,
                                                            __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
                                wins++; break;
                            }
                        }
                    }
                }
            }
            s->elapsed[r][mode] = between_stamp() - begin;
            s->wins[r] += wins;
        }
    }
}
static void cost_load(U n) {
    struct cost_state *s = (void *)cl_page((n * sizeof *s + 4095) / 4096);
    struct cl_snap a, b;
    cost_n = n;
    between_set(&cost_arrivals, 0);
    cl_take(&a);
    for (U i = 0; i < n; i++) if (spawn(&s[i].t, cost_worker, s+i) < 0) exit_group(216);
    for (U i = 0; i < n; i++) join(&s[i].t);
    cl_take(&b);
    between_line("cost", n, COST_N, b.answers - a.answers, b.wakes - a.wakes, b.other - a.other);
    for (U r = 0; r < 6; r++) {
        U sums[3] = {0}, wins = 0;
        for (U i = 0; i < n; i++) {
            wins += s[i].wins[r];
            for (U m = 0; m < 3; m++) sums[m] += s[i].elapsed[r][m];
        }
        between_line("sample", n * 10 + r, sums[0], sums[1], sums[2], wins);
    }
}
static void cost_main(void) {
    struct snap z;
    if (!take(&z) || z.active < 16) exit_group(217);
    nap(1200000000);
    U res[2] = {0};
    L err = sc(BT_GETRES, 1, res, 0);
    between_line("machine", z.active, warp_cpuid(1, 31, 1), tw_invariant(), -err, res[1]);
    cost_load(1);
    cost_load(16);
    U after[2] = {0};
    L end_err = sc(BT_GETRES, 1, after, 0);
    between_line("sourceend", z.active, -end_err, after[0], after[1], 0);
    say("BETWEEN done");
    exit_group(0);
}
