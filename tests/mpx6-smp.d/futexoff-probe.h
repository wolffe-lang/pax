/* One marked explicit call per sample. Poll actual map and park state,
   not a delay guessed from how long clone or mmap normally takes. */
static U fx_read(U index) { return (U)sc(110, 0x5105fc00, index, 0); }
static void fx_until(U index, U want) {
    U end = rdtsc() + cycles_of_ms(15000);
    while (fx_read(index) != want) {
        if (rdtsc() > end) { say("FAIL futexoff rendezvous"); exit_group(121); }
        yield();
    }
}
static volatile int fx_word;
static volatile U fx_ret[2], fx_map_done;
static volatile L fx_waited[2], fx_mapped;
static L fx_call(L op, L val, int mark) {
    U ts[2] = { 8, 0 };
    return sc6(NR_FUTEX, (L)&fx_word, op, val, (L)ts, mark ? 0x5105fc01 : 0, 0);
}
static void fx_sleeper(void *arg) {
    U i = (U)arg;
    if (i == 0) fx_until(19, 1);
    fx_waited[i] = fx_call(FUTEX_WAIT_PRIVATE, 0, i == 0);
    fx_ret[i] = 1;
}
static void fx_map_sibling(void *unused) {
    (void)unused;
    fx_mapped = sc6(NR_MMAP, 0, 4096, PROT_RW, MAP_PRIVATE_ANON, 0x5105fc02, 0);
    fx_map_done = 1;
    while (!fx_read(20)) yield();
}
/* Modes 3 and 4 make calls that must take the lock and the space's mm word: shared wakes. A private wake that finds nobody is
   answered before the lock and takes neither, so it can show no deferral and be timed on no word. Mode 3 runs a stream of
   those beside the shared one: each still returns 0 during the reservation. */
static volatile U fx_stream_ok, fx_pstream_ok;
static void fx_stream(void *unused) {
    (void)unused;
    if (!await(&fx_map_done, 5000)) exit_group(122);
    for (int i = 0; i < 8; i++) if (fx_call(FUTEX_WAKE, 1, 0) == 0) fx_stream_ok++;
}
static void fx_pstream(void *unused) {
    (void)unused;
    if (!await(&fx_map_done, 5000)) exit_group(122);
    for (int i = 0; i < 8; i++) if (fx_call(FUTEX_WAKE_PRIVATE, 1, 0) == 0) fx_pstream_ok++;
}
static void fx_begin(U mode, struct thr *holder) {
    fx_map_done = 0;
    U end = rdtsc() + cycles_of_ms(10000);
    while (sc(110, 0x5105fc00, 30, mode) == 0) {
        if (rdtsc() > end) exit_group(123);
        yield();
    }
    if (spawn(holder, fx_map_sibling, 0) < 0) exit_group(124);
}
static void fx_sample(struct thr *holder) {
    struct ln l = {0};
    fx_until(20, 1);
    join(holder);
    ls(&l, "SMP-FUTEXOFF sample");
    for (U i = 0; i < 24; i++) { lc(&l, ' '); ld(&l, fx_read(i)); }
    lc(&l, ' '); ld(&l, fx_mapped > 0 && sc(NR_MUNMAP, fx_mapped, 4096, 0) == 0);
    le(&l);
}
/* The word ends at a page boundary and the next page is inaccessible.
   A sibling in ring 3 stores only 1 and 256. A high-to-low byte walk
   can instead see 0 or 257. A zero timeout makes a false match visible
   as -ETIMEDOUT, without any clock threshold or rescue wake. */
static U fx_rounds, fx_finish;
static void fx_writer(void *ptr) {
    int *word = ptr;
    U n = 0;
    while (!__atomic_load_n(&fx_finish, __ATOMIC_ACQUIRE)) {
        __atomic_store_n(word, 1, __ATOMIC_RELEASE);
        __atomic_store_n(word, 256, __ATOMIC_RELEASE);
        __atomic_store_n(&fx_rounds, ++n, __ATOMIC_RELEASE);
    }
}
static L fx_try(int *word, U expected) {
    U now[2] = {0, 0};
    return sc6(NR_FUTEX, (L)word, FUTEX_WAIT_PRIVATE, expected, (L)now, 0, 0);
}
static void fx_atomic(void) {
    char *p = map(8192, PROT_RW, MAP_PRIVATE_ANON);
    if ((L)p < 0 || sc(NR_MPROTECT, p + 4096, 4096, PROT_NONE)) exit_group(110);
    int *word = (int *)(p + 4092);
    __atomic_store_n(word, (int)0x81000203u, __ATOMIC_RELEASE);
    int edges = fx_try(word, 0x81000203u) == -110 && fx_try(word, 0x203) == -11 &&
        fx_try((int *)(p + 4096), 0) == -14 && fx_try((int *)(p + 4093), 0) == -22;
    __atomic_store_n(word, 1, __ATOMIC_RELEASE);
    struct thr writer;
    if (spawn(&writer, fx_writer, word) < 0) exit_group(111);
    while (!__atomic_load_n(&fx_rounds, __ATOMIC_ACQUIRE)) yield();
    U start = __atomic_load_n(&fx_rounds, __ATOMIC_ACQUIRE);
    U again = 0, match = 0;
    for (int i = 0; i < 8192; i++) {
        L r = fx_try(word, (i & 1) ? 257 : 0);
        if (r == -11) again++;
        if (r == -110) match++;
    }
    U end = __atomic_load_n(&fx_rounds, __ATOMIC_ACQUIRE);
    __atomic_store_n(&fx_finish, 1, __ATOMIC_RELEASE);
    join(&writer);
    if (sc(NR_MUNMAP, p, 8192, 0)) exit_group(112);
    struct ln l = {0};
    ls(&l, "SMP-FUTEXOFF atomic edges "); ld(&l, edges);
    ls(&l, " progress "); ld(&l, end > start);
    ls(&l, " again "); ld(&l, again);
    ls(&l, " match "); ld(&l, match); le(&l);
}

static void row_futexoff(void) {
    struct thr holder, first, second, stream, pstream;
    struct ln l = {0};
    if (spawn(&first, fx_sleeper, 0) < 0) exit_group(125);
    fx_begin(1, &holder);
    fx_until(31, 1);
    fx_sample(&holder);
    if (spawn(&second, fx_sleeper, (void *)1) < 0) exit_group(126);
    fx_until(31, 2);
    fx_begin(2, &holder);
    fx_until(19, 1);
    L one = fx_call(FUTEX_WAKE_PRIVATE, 1, 1);
    fx_sample(&holder);
    U fifo = await(&fx_ret[0], 2000) && !fx_ret[1];
    L two = fx_call(FUTEX_WAKE_PRIVATE, 1, 0);
    join(&first); join(&second);
    L zero = fx_call(FUTEX_WAKE_PRIVATE, 1, 0);
    fx_word = 1;
    L changed = fx_call(FUTEX_WAIT_PRIVATE, 0, 0);
    ls(&l, "SMP-FUTEXOFF fifo "); ld(&l, fifo);
    ls(&l, " wakes "); lsd(&l, one); lc(&l, ' '); lsd(&l, two); lc(&l, ' '); lsd(&l, zero);
    ls(&l, " waits "); lsd(&l, fx_waited[0]); lc(&l, ' '); lsd(&l, fx_waited[1]);
    ls(&l, " changed "); lsd(&l, changed); le(&l);
    for (U mode = 3; mode <= 4; mode++) {
        fx_map_done = 0;
        if (mode == 3 && (spawn(&stream, fx_stream, 0) < 0 || spawn(&pstream, fx_pstream, 0) < 0)) exit_group(127);
        fx_begin(mode, &holder);
        fx_until(19, 1);
        L r = fx_call(FUTEX_WAKE, 1, 1);
        if (mode == 3) { join(&stream); join(&pstream); }
        fx_sample(&holder);
        ls(&l, "SMP-FUTEXOFF control "); ld(&l, mode); ls(&l, " wake "); lsd(&l, r);
        ls(&l, " stream "); ld(&l, fx_stream_ok); ls(&l, " pstream "); ld(&l, fx_pstream_ok); le(&l);
    }
    fx_atomic();
}
