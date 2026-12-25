/* A file read with no kernel lock held, raced against everything that could pull the file from under it. The reader is
   the staged image's (tests/mpx6-smp.d/readoff-stage.py): it answers up to a page from offset 0 before the kernel lock
   and stands still for ro_stall at a chosen point inside its read. The other side acts a quarter of the way into that
   stall. Nothing here is pinned (the kernel ignores sched_setaffinity): a thread with work gets an idle processor, and a
   round that did not meet counts against the row. tests/mpx6-smp.d/readoff-runtime.py decides from the counts printed here:
     dup      point 1: dup2 puts a file opened write-only over the reader's descriptor
     grow     point 2: a mapping's first touch of the file's second page deepens the file's page index
     trunc    point 3: ftruncate to 0 gives the page back (the staged kernel fills it with 0x5a)
     close    point 3: the last close of an unlinked file gives the page back
     write    point 4: pwrite replaces the whole page
     drain    point 4 for 10 us: readers in a loop on every other processor while one thread truncates to 100
                    bytes and refills
     promise  the ordinary pread64, signals and truncates beside it: what a short count does and does not promise
     exec     point 5: a sibling that is not the leader execs, and the process area moves
   Each answer's bytes must be one file's, at one moment. `waits`, `seq` and `barred` are the kernel's own counts of what
   kept the two apart, so a round that never met is not taken for one that was safe. exec is last: where the wait is
   missing, it ends the boot in a kernel page fault. */
#define RO_READ 0x5105fd40L
#define RO_COUNT 0x5105fd41L
#define RO_PAGE 4096UL
enum { RO_ROUNDS = 200, RO_EXECS = 10, RO_DRAINS = 1000, RO_PROMISES = 4000 };
enum { RO_NR_PREAD = 17, RO_NR_PWRITE = 18, RO_NR_DUP2 = 33, RO_NR_FTRUNCATE = 77, RO_NR_UNLINK = 87 };
enum { RO_WRONLY = 1, RO_RDWR = 2, RO_CREAT_TRUNC = 0x240 };
enum { RO_DUP, RO_GROW, RO_TRUNC, RO_CLOSE, RO_WRITE, RO_KINDS };
static const char *const ro_names[] = { "dup", "grow", "trunc", "close", "write" };
static const char ro_want[] = { 'A', 'G', 'T', 'C', 'X' };
static const char *const ro_paths[] = { "/ro-dup", "/ro-grow", "/ro-trunc", "/ro-close", "/ro-write" };
static const int ro_points[] = { 1, 2, 3, 3, 4 };
static unsigned char ro_buf[RO_PAGE] __attribute__((aligned(4096))), ro_page[RO_PAGE] __attribute__((aligned(4096)));
static unsigned char ro_many[MAXC][RO_PAGE] __attribute__((aligned(4096)));
static volatile U ro_go, ro_in, ro_done, ro_fd, ro_point, ro_stall, ro_quit, ro_reads, ro_torn;
static volatile L ro_ret;
static volatile U *ro_share; /* two threads and the parent watch it: a plain pointer's loads were moved out of the waits */

static void ro_wait(U cycles) { U end = rdtsc() + cycles; while (rdtsc() < end) {} }
static L ro_read(L fd, U point, U cycles, void *buf) {
    return sc6(NR_GETPPID, RO_READ, (L)(point | cycles << 3), (L)buf, fd, 0, 0);
}
static U ro_count(U i) { return (U)sc(NR_GETPPID, RO_COUNT, i, 0); }
static L ro_file(const char *path, L flags) {
    L fd = sc(NR_OPEN, path, flags | RO_CREAT_TRUNC, 0644);
    if (fd < 0) { struct ln l; l.n = 0; ls(&l, "SMP-READOFF bad open "); ls(&l, path); lc(&l, ' '); lsd(&l, fd); le(&l); exit_group(180); }
    return fd;
}
static void ro_fill(L fd, char c) {
    memset(ro_page, c, RO_PAGE);
    if (sc6(RO_NR_PWRITE, fd, (L)ro_page, RO_PAGE, 0, 0, 0) != (L)RO_PAGE) { say("SMP-READOFF bad fill"); exit_group(181); }
}
/* every byte `c`, or (d not 0) every byte `d` */
static int ro_whole(const unsigned char *b, U n, char c, char d) {
    U i = 0;
    while (i < n && b[i] == (unsigned char)c) i++;
    if (i == n) return 1;
    if (!d || i) return 0;
    while (i < n && b[i] == (unsigned char)d) i++;
    return i == n;
}
static void ro_reader(void *unused) {
    (void)unused;
    for (U r = 1;; r++) {
        while (ro_go != r) { if (ro_quit) return; }
        ro_buf[0] = 0; /* the page present, the program's own, writable */
        ro_in = r;
        ro_ret = ro_read((L)ro_fd, ro_point, ro_stall, ro_buf);
        ro_done = r;
    }
}
static void ro_race(struct ln *l, int k, U *round) {
    U answered = 0, refused = 0, bad = 0, first = 0, w0 = ro_count(0), s0 = ro_count(1), b0 = ro_count(2);
    const char *path = ro_paths[k];
    L fd = ro_file(path, RO_RDWR), other = -1;
    ro_fill(fd, ro_want[k]);
    if (k == RO_DUP) {
        L wr = ro_file("/ro-secret", RO_WRONLY);
        ro_fill(wr, 'B');
        other = wr;
        L ro = sc(NR_OPEN, path, 0, 0); /* the good file read-only, at a descriptor of its own to restore from */
        sc(RO_NR_DUP2, ro, fd, 0);
        ro_point = (U)ro;
    }
    L good = k == RO_DUP ? (L)ro_point : -1;
    volatile unsigned char *m = 0;
    if (k == RO_GROW) m = (void *)sc6(NR_MMAP, 0, 2 * RO_PAGE, 1, 1, fd, 0); /* PROT_READ, MAP_SHARED */
    for (int i = 0; i < RO_ROUNDS; i++) {
        if (k == RO_GROW) { /* one page, one level of index, and room for a second */
            sc(RO_NR_FTRUNCATE, fd, 0, 0);
            ro_fill(fd, 'G');
            sc(RO_NR_FTRUNCATE, fd, 2 * RO_PAGE, 0);
        } else if (k == RO_TRUNC) ro_fill(fd, 'T');
        else if (k == RO_WRITE) ro_fill(fd, 'X');
        else if (k == RO_CLOSE && i) { fd = ro_file(path, RO_RDWR); ro_fill(fd, 'C'); }
        if (k == RO_CLOSE) sc(RO_NR_UNLINK, path, 0, 0);
        memset(ro_page, 'Y', RO_PAGE);
        U r = ++*round;
        ro_fd = (U)fd; ro_point = (U)ro_points[k]; ro_stall = cycles_of_ms(1);
        ro_go = r;
        while (ro_in != r) {}
        ro_wait(ro_stall / 4);
        if (k == RO_DUP) sc(RO_NR_DUP2, other, fd, 0);
        else if (k == RO_GROW) (void)m[RO_PAGE];
        else if (k == RO_TRUNC) sc(RO_NR_FTRUNCATE, fd, 0, 0);
        else if (k == RO_CLOSE) sc(NR_CLOSE, fd, 0, 0);
        else sc6(RO_NR_PWRITE, fd, (L)ro_page, RO_PAGE, 0, 0, 0);
        while (ro_done != r) {}
        if (ro_ret < 0) refused++;
        else {
            answered++;
            if (!ro_whole(ro_buf, (U)ro_ret, ro_want[k], k == RO_WRITE ? 'Y' : 0)) { if (!bad++) first = *(U *)(ro_buf + RO_PAGE / 2); }
        }
        if (k == RO_DUP) sc(RO_NR_DUP2, good, fd, 0);
    }
    ls(l, "SMP-READOFF "); ls(l, ro_names[k]); ls(l, " rounds "); ld(l, RO_ROUNDS); ls(l, " answered "); ld(l, answered);
    ls(l, " refused "); ld(l, refused); ls(l, " bad "); ld(l, bad); ls(l, " waits "); ld(l, ro_count(0) - w0);
    ls(l, " seq "); ld(l, ro_count(1) - s0); ls(l, " barred "); ld(l, ro_count(2) - b0); ls(l, " first "); lx(l, first);
    le(l);
    if (m) sc(NR_MUNMAP, (L)m, 2 * RO_PAGE, 0);
    if (k != RO_CLOSE) sc(NR_CLOSE, fd, 0, 0);
    if (good >= 0) { sc(NR_CLOSE, good, 0, 0); sc(NR_CLOSE, other, 0, 0); }
}
/* drain: every other processor reads in a loop; the longest truncate-and-refill pair, and torn answers.
   The file is cut to 100 bytes, never emptied: emptying it is trunc's race.
   Each reader stands still 10 us with half its page copied, so nearly always several are inside: a change that begins
   before every reader is out, or lets one in after it looked, tears an answer */
static void ro_looper(void *arg) {
    U c = (U)arg, n = 0;
    unsigned char *b = ro_many[c];
    b[0] = 0;
    while (!ro_quit) {
        L r = ro_read((L)ro_fd, 4, cycles_of_ms(1) / 100, b);
        if (r > 0) { n++; if (!ro_whole(b, (U)r, 'P', 'Q')) __atomic_add_fetch(&ro_torn, 1, __ATOMIC_SEQ_CST); }
    }
    __atomic_add_fetch(&ro_reads, n, __ATOMIC_SEQ_CST);
}
static void ro_drain(struct ln *l) {
    static struct thr t[MAXC];
    U cpus = (U)started_cpus, long_ = 0, w0 = ro_count(0);
    if (cpus > MAXC) cpus = MAXC;
    L fd = ro_file("/ro-drain", RO_RDWR);
    ro_fill(fd, 'P');
    ro_fd = (U)fd; ro_quit = 0; ro_reads = 0; ro_torn = 0;
    for (U c = 1; c < cpus; c++) spawn(&t[c], ro_looper, (void *)c);
    for (int i = 0; i < RO_DRAINS; i++) {
        U t0 = rdtsc();
        sc(RO_NR_FTRUNCATE, fd, 100, 0);
        ro_fill(fd, i & 1 ? 'P' : 'Q');
        U d = rdtsc() - t0;
        if (d > long_) long_ = d;
    }
    ro_quit = 1;
    for (U c = 1; c < cpus; c++) join(&t[c]);
    ls(l, "SMP-READOFF drain truncates "); ld(l, RO_DRAINS); ls(l, " longest-us "); ld(l, us_of(long_)); ls(l, " waits ");
    ld(l, ro_count(0) - w0); ls(l, " reads "); ld(l, ro_reads); ls(l, " torn "); ld(l, ro_torn); le(l);
    sc(NR_CLOSE, fd, 0, 0);
}
/* promise: pread64 of 1,000 bytes into a 1,200-byte span. The first r bytes are the file's; bytes r to 1,000 are the
   program's own or the same file's; bytes past 1,000 are never touched. The file is cut to 100 bytes and filled again
   without end. A signal can take 100 us to reach and leave the reader, longer than a short turn, so there it is in the
   signal while the file is short. In one turn of four the file stays short, then whole, for 1 ms each, with a signal
   only every 500 us: most of that is left to read. */
static volatile U ro_hits;
static void ro_onsig(int s) { (void)s; ro_hits++; }
static volatile U ro_pdone, ro_calls, ro_short, ro_head, ro_mid, ro_past;
static void ro_preader(void *unused) {
    (void)unused;
    for (U i = 0; i < RO_PROMISES; i++) {
        memset(ro_buf, 'u', 1200);
        L r = sc6(RO_NR_PREAD, (L)ro_fd, (L)ro_buf, 1000, 0, 0, 0);
        if (r < 0) { ro_head++; continue; }
        ro_calls++;
        if (r < 1000) ro_short++;
        if (!ro_whole(ro_buf, (U)r, 'F', 0)) ro_head++;
        for (U j = (U)r; j < 1000; j++) if (ro_buf[j] != 'u' && ro_buf[j] != 'F') { ro_mid++; break; }
        if (!ro_whole(ro_buf + 1000, 200, 'u', 0)) ro_past++;
    }
    ro_pdone = 1;
}
static void ro_hold(L tid, U i) {
    for (int k = i % 4 ? 1 : 2; k; k--) {
        sc(NR_TGKILL, getpid(), tid, SIGUSR1);
        ro_wait(cycles_of_ms(1) / (i % 4 ? 20 : 2));
    }
}
static void ro_promise(struct ln *l) {
    struct thr t;
    on(SIGUSR1, ro_onsig);
    L fd = ro_file("/ro-promise", RO_RDWR);
    ro_fill(fd, 'F');
    ro_fd = (U)fd;
    spawn(&t, ro_preader, 0);
    memset(ro_page, 'F', RO_PAGE);
    for (U i = 0; !ro_pdone; i++) {
        sc(RO_NR_FTRUNCATE, fd, 100, 0);
        ro_hold(t.tid, i);
        sc6(RO_NR_PWRITE, fd, (L)ro_page, RO_PAGE, 0, 0, 0);
        ro_hold(t.tid, i);
    }
    join(&t);
    on(SIGUSR1, 0);
    ls(l, "SMP-READOFF promise calls "); ld(l, ro_calls); ls(l, " short "); ld(l, ro_short); ls(l, " signals "); ld(l, ro_hits);
    ls(l, " bad-head "); ld(l, ro_head); ls(l, " bad-rest "); ld(l, ro_mid); ls(l, " past "); ld(l, ro_past); le(l);
    sc(NR_CLOSE, fd, 0, 0);
}
/* exec: the child's leader spins, one sibling reads, another execs /bin/smpprobe noop (exit 0) */
static void ro_xreader(void *unused) {
    (void)unused;
    ro_buf[0] = 0;
    for (;;) { ro_share[0]++; ro_read((L)ro_fd, 5, cycles_of_ms(4), ro_buf); ro_share[1]++; }
}
static void ro_xexec(void *unused) {
    (void)unused;
    while (ro_share[1] < 2) {}
    U at = ro_share[1];
    while (ro_share[1] == at) {} /* a read has just ended: the next one is starting */
    while (ro_share[0] == ro_share[1]) {}
    ro_wait(cycles_of_ms(1));
    char *av[] = { "/bin/smpprobe", "noop", 0 };
    sc(NR_EXECVE, av[0], av, envp);
    exit_group(182);
}
static void ro_exec(struct ln *l) {
    static struct thr t[2];
    U ok = 0, w0 = ro_count(0);
    L last = 0;
    ro_share = shared_page();
    L fd = ro_file("/ro-exec", RO_RDWR);
    ro_fill(fd, 'E');
    ro_fd = (U)fd;
    say("SMP-READOFF exec begin");
    for (int i = 0; i < RO_EXECS; i++) {
        ro_share[0] = ro_share[1] = 0;
        L p = fork();
        if (!p) {
            spawn(&t[0], ro_xreader, 0);
            spawn(&t[1], ro_xexec, 0);
            for (;;) yield();
        }
        int st = -1;
        L g = wait_for(p, &st, 10000);
        if (g == p && st == 0) ok++;
        else { last = g == p ? st : -1; if (g != p) end_group(p); }
    }
    ls(l, "SMP-READOFF exec rounds "); ld(l, RO_EXECS); ls(l, " ended "); ld(l, ok); ls(l, " waits "); ld(l, ro_count(0) - w0);
    ls(l, " last "); lsd(l, last); le(l);
}
static void row_readoff(void) {
    struct ln l;
    struct thr r;
    U round = 0;
    l.n = 0;
    spawn(&r, ro_reader, 0);
    for (int k = 0; k < RO_KINDS; k++) ro_race(&l, k, &round);
    ro_quit = 1;
    join(&r);
    ro_drain(&l);
    ro_promise(&l);
    ro_exec(&l);
    say("SMP-READOFF done");
}
