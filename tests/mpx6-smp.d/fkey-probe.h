/* What names a private futex: its address space and its address, never the page frame behind it (futex(2): the private
   flag says no other process uses it). tests/mpx6-smp.d/fkey-runtime.py judges the raw counts printed here.
     alias   one file page mapped shared at two addresses: a private wait on the first, a private wake through the
             second (finds nobody), then one through the first (finds it); a shared wait and a shared wake through the
             second (finds it: a shared futex is the page)
     spaces  a page shared with a forked child: the parent's private wait, the child's private wake (finds nobody), then
             the parent's own (finds it)
     cow     a private, writable file mapping never written: a private wait on its first word, a store to the word (the
             store gives the process its own copy of the page: another frame), a private wake (finds the waiter). The
             same without the private flag is printed and not judged
     reuse   sixteen threads wait on sixteen private pages; the pages are unmapped and 1,024 new ones touched, each
             given a private wake at its first word (none finds a waiter: every wait runs to its deadline). Once with
             the new pages in the same process, once in a child forked before
   A wait is known to be parked by the kernel's own count (/proc/pax-held's `klock-held futex ... parked`), read under
   the lock the wait parks under. Every wait has a deadline, so a wake that misses ends the row and not the boot. */
#define FK_WAITERS 16
#define FK_PAGES 1024
struct fk_wait { volatile int *w; L op; U sec; volatile L r; struct thr t; };
static L fk_parked(void) {
    L n = readfile("/proc/pax-held", cl_buf, sizeof cl_buf);
    return n > 0 ? cl_num(cl_buf, n, "klock-held futex", " parked ") : -1;
}
static void fk_waiter(void *arg) {
    struct fk_wait *k = arg;
    while (!__atomic_load_n(&k->w, __ATOMIC_ACQUIRE)) nap(1000000);
    U rel[2] = { k->sec, 0 };
    int v = __atomic_load_n(k->w, __ATOMIC_ACQUIRE);
    __atomic_store_n(&k->r, sc6(NR_FUTEX, (L)k->w, k->op, v, (L)rel, 0, 0), __ATOMIC_RELEASE);
}
/* `more` waits parked since the count read `p0`: 1, or 0 after 1.5 s */
static int fk_until(L p0, L more) {
    for (int i = 0; i < 1500; i++) { if (fk_parked() >= p0 + more) return 1; nap(1000000); }
    return 0;
}
static int fk_start(struct fk_wait *k, volatile int *w, L op) {
    L p0 = fk_parked();
    k->w = w; k->op = op; k->sec = 3; k->r = 1;
    if (spawn(&k->t, fk_waiter, k) < 0) exit_group(201);
    return fk_until(p0, 1);
}
static L fk_end(struct fk_wait *k) { join(&k->t); return k->r; }
static volatile int *fk_file(L prot, L flags) {
    L fd = sc(NR_OPEN, "/bin/smpprobe", 0, 0);
    L a = fd < 0 ? fd : sc6(NR_MMAP, 0, 4096, prot, flags, fd, 0);
    if (a < 0 && a > -4096) exit_group(202);
    sc(NR_CLOSE, fd, 0, 0);
    return (volatile int *)a;
}
static void fk_alias(void) {
    struct ln l = {0};
    struct fk_wait k;
    volatile int *a = fk_file(PROT_R, 1 /* MAP_SHARED */), *b = fk_file(PROT_R, 1);
    int in = fk_start(&k, a, FUTEX_WAIT_PRIVATE);
    int second = futex(b, FUTEX_WAKE_PRIVATE, 1), first = futex(a, FUTEX_WAKE_PRIVATE, 1);
    L r = fk_end(&k);
    int in2 = fk_start(&k, a, FUTEX_WAIT);
    int shared = futex(b, FUTEX_WAKE, 1);
    L r2 = fk_end(&k);
    ls(&l, "SMP-FKEY alias parked "); ld(&l, in); lc(&l, ' '); ld(&l, in2);
    ls(&l, " private-second "); lsd(&l, second); ls(&l, " private-first "); lsd(&l, first);
    ls(&l, " shared-second "); lsd(&l, shared); ls(&l, " waits "); lsd(&l, r); lc(&l, ' '); lsd(&l, r2); le(&l);
    sc(NR_MUNMAP, a, 4096, 0); sc(NR_MUNMAP, b, 4096, 0);
}
static void fk_spaces(void) {
    struct ln l = {0};
    struct fk_wait k;
    volatile int *p = shared_page();
    p[0] = 0; p[1] = -1;
    int in = fk_start(&k, p, FUTEX_WAIT_PRIVATE);
    L pid = fork();
    if (!pid) { __atomic_store_n(&p[1], futex(p, FUTEX_WAKE_PRIVATE, 1), __ATOMIC_RELEASE); exit_group(0); }
    int st = -1;
    if (pid < 0 || wait4(pid, &st, 0, 0) != pid) exit_group(203);
    int own = futex(p, FUTEX_WAKE_PRIVATE, 1);
    L r = fk_end(&k);
    ls(&l, "SMP-FKEY spaces parked "); ld(&l, in); ls(&l, " child "); lsd(&l, p[1]); ls(&l, " own "); lsd(&l, own);
    ls(&l, " wait "); lsd(&l, r); le(&l);
    sc(NR_MUNMAP, p, 4096, 0);
}
static void fk_cow(void) {
    struct ln l = {0};
    int in[2], woke[2];
    L r[2];
    for (int shared = 0; shared < 2; shared++) {
        struct fk_wait k;
        volatile int *p = fk_file(PROT_RW, 2 /* MAP_PRIVATE */);
        in[shared] = fk_start(&k, p, shared ? FUTEX_WAIT : FUTEX_WAIT_PRIVATE);
        __atomic_add_fetch(p, 1, __ATOMIC_SEQ_CST);
        woke[shared] = futex(p, shared ? FUTEX_WAKE : FUTEX_WAKE_PRIVATE, 1);
        r[shared] = fk_end(&k);
        sc(NR_MUNMAP, p, 4096, 0);
    }
    ls(&l, "SMP-FKEY cow parked "); ld(&l, in[0]); ls(&l, " woke "); lsd(&l, woke[0]); ls(&l, " wait "); lsd(&l, r[0]); le(&l);
    ls(&l, "SMP-FKEY cow-unflagged parked "); ld(&l, in[1]); ls(&l, " woke "); lsd(&l, woke[1]); ls(&l, " wait ");
    lsd(&l, r[1]); le(&l);
}
/* map FK_PAGES new private pages and give each a private wake at its first word: how many waiters were found */
static int fk_new_pages(void) {
    int n = 0;
    volatile char *q = map(FK_PAGES * 4096, PROT_RW, MAP_PRIVATE_ANON);
    if ((L)q < 0 && (L)q > -4096) exit_group(204);
    for (int i = 0; i < FK_PAGES; i++) {
        q[i * 4096] = 0;
        int w = futex((volatile int *)(q + i * 4096), FUTEX_WAKE_PRIVATE, 1);
        if (w > 0) n += w;
    }
    sc(NR_MUNMAP, q, FK_PAGES * 4096, 0);
    return n;
}
static struct fk_wait fk_w[FK_WAITERS];
static void fk_reuse(int other) {
    struct ln l = {0};
    volatile int *sh = shared_page();
    sh[0] = 0; sh[1] = -1;
    L pid = 0;
    if (other) {
        pid = fork();
        if (!pid) {
            while (!__atomic_load_n(&sh[0], __ATOMIC_ACQUIRE)) nap(1000000);
            __atomic_store_n(&sh[1], fk_new_pages(), __ATOMIC_RELEASE);
            exit_group(0);
        }
        if (pid < 0) exit_group(205);
    }
    /* the threads (and their stacks) first, then the pages they wait on: nothing else is mapped until those go */
    for (int i = 0; i < FK_WAITERS; i++) {
        fk_w[i].w = 0; fk_w[i].op = FUTEX_WAIT_PRIVATE; fk_w[i].sec = 5; fk_w[i].r = 1;
        if (spawn(&fk_w[i].t, fk_waiter, &fk_w[i]) < 0) exit_group(206);
    }
    L p0 = fk_parked();
    volatile int *p[FK_WAITERS];
    for (int i = 0; i < FK_WAITERS; i++) {
        p[i] = map(4096, PROT_RW, MAP_PRIVATE_ANON);
        if ((L)p[i] < 0 && (L)p[i] > -4096) exit_group(207);
        *p[i] = 0;
        __atomic_store_n(&fk_w[i].w, p[i], __ATOMIC_RELEASE);
    }
    int in = fk_until(p0, FK_WAITERS);
    for (int i = 0; i < FK_WAITERS; i++) sc(NR_MUNMAP, p[i], 4096, 0);
    int found;
    if (other) {
        int st = -1;
        __atomic_store_n(&sh[0], 1, __ATOMIC_RELEASE);
        if (wait4(pid, &st, 0, 0) != pid) exit_group(208);
        found = sh[1];
    } else found = fk_new_pages();
    int timed = 0;
    for (int i = 0; i < FK_WAITERS; i++) if (fk_end(&fk_w[i]) == -110) timed++;
    ls(&l, other ? "SMP-FKEY reuse other parked " : "SMP-FKEY reuse same parked "); ld(&l, in);
    ls(&l, " found "); lsd(&l, found); ls(&l, " timed-out "); ld(&l, timed); le(&l);
    sc(NR_MUNMAP, sh, 4096, 0);
}
static void row_fkey(void) {
    fk_alias();
    fk_spaces();
    fk_cow();
    fk_reuse(1);
    fk_reuse(0);
    say("SMP-FKEY done");
}
