/* WAKE-ORDER: no order of a waiter's count, its last look, a waker's store and its read of the count loses a wake. The
   rp3b image only (tests/mpx6-smp.d/worder.lu, rp3b-stage.py): the waker's store is held back inside its own call, as a
   processor may hold it, until a locked instruction lets it out. A model of that reordering, not the processor's own; the
   `cold` phase of fwake-probe.h is the hardware's. Ten rounds of each shape, a word at 0 that becomes 1:
     first   the waiter is parked before the marked wake
     before  the waiter comes in while the wake pauses before its read of the count
     after   the waiter comes in while the wake pauses after its read of the count
     look    the waiter pauses between its last look and its park; the waker stores and wakes meanwhile (no store held)
   Each wait has a 300 ms deadline. A wait that ends by it over a word at 1 missed its wake.
     `SMP-RP3B worder SHAPE rounds R armed A woken W saw S missed M other O` (saw: -EAGAIN, the store seen) */
#define WO_MARK 0x5105fe00L /* in the timeout's place of a wake, which has none; the low bits say where to pause */
#define WO_LOOK 0x5105fe08L /* in the bitset's place of a plain wait, which has none */
#define WO_ROUNDS 10
static volatile int *wo_p; /* [0] the word, [1] armed or looked, [2] the waiter may come in */
static volatile L wo_r;
static int wo_shape;
static void wo_waiter(void *unused) {
    (void)unused;
    U rel[2] = { 0, 300000000 };
    U end = rdtsc() + cycles_of_ms(1000);
    if (wo_shape == 1 || wo_shape == 2)
        while (!__atomic_load_n(&wo_p[1], __ATOMIC_ACQUIRE) && rdtsc() < end) {}
    wo_r = sc6(NR_FUTEX, (L)wo_p, FUTEX_WAIT_PRIVATE, 0, (L)rel, 0, wo_shape == 3 ? WO_LOOK : 0);
}
static void row_worder(void) {
    static const char *const shapes[4] = { "first", "before", "after", "look" };
    wo_p = map(4096, PROT_RW, MAP_PRIVATE_ANON);
    if ((L)wo_p < 0 && (L)wo_p > -4096) exit_group(230);
    for (wo_shape = 0; wo_shape < 4; wo_shape++) {
        struct ln l = {0};
        U armed = 0, woken = 0, saw = 0, missed = 0, other = 0;
        for (int i = 0; i < WO_ROUNDS; i++) {
            struct thr t;
            __atomic_store_n(&wo_p[0], 0, __ATOMIC_SEQ_CST);
            __atomic_store_n(&wo_p[1], 0, __ATOMIC_SEQ_CST);
            L p0 = fk_parked();
            if (spawn(&t, wo_waiter, 0) < 0) exit_group(231);
            if (wo_shape == 0) fk_until(p0, 1);
            if (wo_shape == 1 || wo_shape == 2) nap(5000000); /* the waiter is up on its processor, looking at `armed` */
            if (wo_shape == 3) {
                U end = rdtsc() + cycles_of_ms(1000);
                while (!__atomic_load_n(&wo_p[1], __ATOMIC_ACQUIRE) && rdtsc() < end) {}
                __atomic_store_n(&wo_p[0], 1, __ATOMIC_RELEASE);
                futex(wo_p, FUTEX_WAKE_PRIVATE, 1);
            } else
                sc6(NR_FUTEX, (L)wo_p, FUTEX_WAKE_PRIVATE, 1, WO_MARK | wo_shape, (L)&wo_p[1], 15000000);
            if (wo_p[1]) armed++;
            __atomic_store_n(&wo_p[0], 1, __ATOMIC_SEQ_CST); /* a kernel without the hooks made no store: not a missed wake */
            join(&t);
            if (wo_r == 0) woken++;
            else if (wo_r == -11) saw++;
            else if (wo_r == -110) missed++;
            else other++;
        }
        ls(&l, "SMP-RP3B worder "); ls(&l, shapes[wo_shape]); ls(&l, " rounds "); ld(&l, WO_ROUNDS); ls(&l, " armed "); ld(&l, armed);
        ls(&l, " woken "); ld(&l, woken); ls(&l, " saw "); ld(&l, saw); ls(&l, " missed "); ld(&l, missed);
        ls(&l, " other "); ld(&l, other); le(&l);
    }
    sc(NR_MUNMAP, wo_p, 4096, 0);
}
