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
     exec     point 5: a sibling that is not the leader execs, and the process area moves. The reader stands there until
              the exec is seen waiting for it: how long an exec takes to get there is the machine's speed, not the row's
   Each answer's bytes must be one file's, at one moment. `waits`, `seq` and `barred` are the kernel's own counts of what
   kept the two apart, so a round that never met is not taken for one that was safe. exec is last: where the wait is
   missing, it ends the boot in a kernel page fault.
   The readfast mode runs the same races on the ordinary pread64, on a disk volume's files, held still inside the kernel's
   own answer, and adds:
     taken    reads of a file in memory, and how many were answered before the lock
     same     reads at random offsets and lengths into a buffer at random places, against the bytes the file was given
     refuse   the calls that must go the locked way, each with its own right answer and none answered before the lock
     unmap    point 3: the buffer's page unmapped by a sibling, and new pages filled at once
     late-close, late-open   point 4: a signal takes the reader's answer back after its copy, and before the call runs
              again a sibling closes the descriptor, or opens a shorter file there: what the buffer may then hold
     due      point 6: a chmod, which works a file's read words out again, while the reader stands between two looks at them;
              in every other round the file owes an access time, and must have it when both calls are over
     publish-reuse   point 3: the unlinked file's last close, then a new file in the same record at the same descriptor
     publish-half    point 7: a descriptor number read while the file that will have it is half made
     publish-grow    a new file read in a loop while others are made, until the inode table has grown by a frame */
#define RO_READ 0x5105fd40L
#define RO_COUNT 0x5105fd41L
#define RO_PAGE 4096UL
enum { RO_ROUNDS = 200, RO_EXECS = 10, RO_DRAINS = 1000, RO_PROMISES = 4000 };
enum { RO_NR_PREAD = 17, RO_NR_PWRITE = 18, RO_NR_DUP2 = 33, RO_NR_FTRUNCATE = 77, RO_NR_UNLINK = 87, RO_NR_MKDIR = 83, RO_NR_MOUNT = 165,
       RO_NR_UTIMENSAT = 280, RO_NR_FSTAT = 5, RO_NR_FCHMOD = 91 };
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
static volatile U ro_len = RO_PAGE;   /* the bytes the round's read asks for */
static volatile U ro_took;            /* the round's read was answered before the lock */
static unsigned char *volatile ro_dst; /* the round's buffer */
static volatile U *ro_share; /* two threads and the parent watch it: a plain pointer's loads were moved out of the waits */

static void ro_wait(U cycles) { U end = rdtsc() + cycles; while (rdtsc() < end) {} }
static int ro_real; /* readfast: the kernel's own answer, not the staged reader */
#define RO_ARM 0x5105fd42L
#define RO_LOOK 0x5105fd43L
enum { RO_TICKS, RO_STOOD };
static U ro_look(U what) { L v; do v = sc(NR_GETPPID, RO_LOOK, what, 0); while (v == -11); return (U)v; }
static U ro_count(U i) { return (U)sc(NR_GETPPID, RO_COUNT, i, 0); }
enum { RO_FOR, RO_UNTIL_WAITED, RO_UNTIL_SET }; /* how long the armed point holds: the cycles, or until (at most so long) */
static void ro_arm_until(U point, U cycles, U until) { if (ro_real) sc(NR_GETPPID, RO_ARM, (L)(point | cycles << 3), until); }
static void ro_arm(U point, U cycles) { ro_arm_until(point, cycles, RO_FOR); }
static L ro_read(L fd, U point, U cycles, void *buf) {
    if (ro_real) return sc6(RO_NR_PREAD, fd, (L)buf, (L)ro_len, 0, 0, 0);
    return sc6(NR_GETPPID, RO_READ, (L)(point | cycles << 3), (L)buf, fd, 0, 0);
}
static void ro_tag(struct ln *l) { ls(l, ro_real ? "SMP-READFAST " : "SMP-READOFF "); }
static void ro_say(const char *s) { struct ln l; l.n = 0; ro_tag(&l); ls(&l, s); le(&l); }
/* its path: on the volume at /ro-vol for readfast */
static const char *ro_at(const char *path) {
    static char b[2][64];
    static int k;
    if (!ro_real) return path;
    char *p = b[k ^= 1], *q = p;
    for (const char *s = "/ro-vol"; *s;) *q++ = *s++;
    for (; *path;) *q++ = *path++;
    *q = 0;
    return p;
}
/* an access time ahead of every change, so that no read of the file owes it a new one: a read that does is locked */
static void ro_atime(L fd, L sec) {
    L t[4] = { sec, 0, 0, 0x3ffffffe }; /* UTIME_OMIT */
    if (ro_real) sc6(RO_NR_UTIMENSAT, fd, 0, (L)t, 0, 0, 0);
}
/* the file's page `pg` in memory: read until a read of it is answered before the lock */
static void ro_warm(L fd, U pg) {
    static unsigned char b[RO_PAGE] __attribute__((aligned(4096)));
    if (!ro_real) return;
    b[0] = 0;
    for (int i = 0; i < 200; i++) {
        U n = ro_count(3);
        sc6(RO_NR_PREAD, fd, (L)b, RO_PAGE, (L)(pg * RO_PAGE), 0, 0);
        if (ro_count(3) != n) return;
    }
}
static L ro_file(const char *path, L flags) {
    L fd = sc(NR_OPEN, ro_at(path), flags | RO_CREAT_TRUNC, 0644);
    if (fd < 0) { struct ln l; l.n = 0; ro_tag(&l); ls(&l, "bad open "); ls(&l, path); lc(&l, ' '); lsd(&l, fd); le(&l); exit_group(180); }
    ro_atime(fd, 2100000000);
    return fd;
}
static void ro_fill(L fd, char c) {
    memset(ro_page, c, RO_PAGE);
    if (sc6(RO_NR_PWRITE, fd, (L)ro_page, RO_PAGE, 0, 0, 0) != (L)RO_PAGE) { ro_say("bad fill"); exit_group(181); }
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
        __atomic_fetch_or(&ro_dst[0], 0, __ATOMIC_SEQ_CST); /* the page present, the program's own, writable */
        U was = ro_real ? ro_count(3) : 0;
        ro_in = r;
        ro_ret = ro_read((L)ro_fd, ro_point, ro_stall, ro_dst);
        ro_took = ro_real ? ro_count(3) != was : ro_ret >= 0;
        ro_done = r;
    }
}
static void ro_race(struct ln *l, int k, U *round) {
    U answered = 0, refused = 0, bad = 0, first = 0, w0 = ro_count(0), s0 = ro_count(1), b0 = ro_count(2);
    const char *path = ro_paths[k];
    L fd = ro_file(path, RO_RDWR), other = -1, seen = -1;
    ro_fill(fd, ro_want[k]);
    if (k == RO_DUP) {
        L wr = ro_file("/ro-secret", RO_WRONLY);
        ro_fill(wr, 'B');
        other = wr;
        seen = sc(NR_OPEN, ro_at("/ro-secret"), 0, 0); /* to bring its page into memory: a page that is not is no answer */
        L ro = sc(NR_OPEN, ro_at(path), 0, 0); /* the good file read-only, at a descriptor of its own to restore from */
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
        if (k == RO_CLOSE) sc(RO_NR_UNLINK, ro_at(path), 0, 0);
        memset(ro_page, 'Y', RO_PAGE);
        ro_warm(fd, 0);
        if (seen >= 0) ro_warm(seen, 0);
        U r = ++*round;
        ro_fd = (U)fd; ro_point = (U)ro_points[k]; ro_stall = cycles_of_ms(1);
        /* a volume's last close works on its disk first, for as long as the host takes: its reader stands until waited for */
        if (k == RO_CLOSE) ro_arm_until(ro_point, cycles_of_ms(50), RO_UNTIL_WAITED);
        else ro_arm(ro_point, ro_stall);
        ro_go = r;
        while (ro_in != r) {}
        ro_wait(ro_stall / 4);
        if (k == RO_DUP) sc(RO_NR_DUP2, other, fd, 0);
        else if (k == RO_GROW) (void)m[RO_PAGE];
        else if (k == RO_TRUNC) sc(RO_NR_FTRUNCATE, fd, 0, 0);
        else if (k == RO_CLOSE) sc(NR_CLOSE, fd, 0, 0);
        else sc6(RO_NR_PWRITE, fd, (L)ro_page, RO_PAGE, 0, 0, 0);
        while (ro_done != r) {}
        ro_arm(0, 0);
        if (ro_took) answered++; else refused++;
        if (ro_ret >= 0) { /* readfast's locked answers are judged too */
            if (!ro_whole(ro_buf, (U)ro_ret, ro_want[k], k == RO_WRITE ? 'Y' : 0)) { if (!bad++) first = *(U *)(ro_buf + RO_PAGE / 2); }
        }
        if (k == RO_DUP) sc(RO_NR_DUP2, good, fd, 0);
    }
    ro_tag(l); ls(l, ro_names[k]); ls(l, " rounds "); ld(l, RO_ROUNDS); ls(l, " answered "); ld(l, answered);
    ls(l, " refused "); ld(l, refused); ls(l, " bad "); ld(l, bad); ls(l, " waits "); ld(l, ro_count(0) - w0);
    ls(l, " seq "); ld(l, ro_count(1) - s0); ls(l, " barred "); ld(l, ro_count(2) - b0); ls(l, " first "); lx(l, first);
    le(l);
    if (m) sc(NR_MUNMAP, (L)m, 2 * RO_PAGE, 0);
    if (k != RO_CLOSE) sc(NR_CLOSE, fd, 0, 0);
    if (good >= 0) { sc(NR_CLOSE, good, 0, 0); sc(NR_CLOSE, other, 0, 0); sc(NR_CLOSE, seen, 0, 0); }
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
    U cpus = (U)started_cpus, long_ = 0, w0 = ro_count(0), f0 = ro_real ? ro_count(3) : 0;
    if (cpus > MAXC) cpus = MAXC;
    L fd = ro_file("/ro-drain", RO_RDWR);
    ro_fill(fd, 'P');
    ro_warm(fd, 0);
    ro_arm(4, cycles_of_ms(1) / 100);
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
    ro_arm(0, 0);
    if (ro_real) ro_reads = ro_count(3) - f0; /* those answered before the lock */
    ro_tag(l); ls(l, "drain truncates "); ld(l, RO_DRAINS); ls(l, " longest-us "); ld(l, us_of(long_)); ls(l, " waits ");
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
    ro_warm(fd, 0);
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
    ro_tag(l); ls(l, "promise calls "); ld(l, ro_calls); ls(l, " short "); ld(l, ro_short); ls(l, " signals "); ld(l, ro_hits);
    ls(l, " bad-head "); ld(l, ro_head); ls(l, " bad-rest "); ld(l, ro_mid); ls(l, " past "); ld(l, ro_past); le(l);
    sc(NR_CLOSE, fd, 0, 0);
}
/* exec: the child's leader spins, one sibling reads, another execs /bin/smpprobe noop (exit 0). The reader stands inside
   its read until the exec waits for it, and at most RO_XHOLD cycles by the TSC: a round over that is one that did not meet.
   An exec that never waits meets none. RO_XHOLD is half of what the kernel waits for one reader (kernel/sched's
   READERS_BOUND, 4,000,000,000 cycles). It is that long because an exec on 16 processors emulated by 4 often needs more than
   64 ms to get to its wait; a round that meets ends there and costs nothing more. */
#define RO_XHOLD 2000000000UL
static void ro_xreader(void *unused) {
    (void)unused;
    ro_buf[0] = 0;
    for (;;) { ro_share[0]++; ro_read((L)ro_fd, 5, RO_XHOLD, ro_buf); ro_share[1]++; }
}
static void ro_xexec(void *unused) {
    (void)unused;
    for (U at = 0; !at || ro_share[1] >= at;) { /* a read that has lasted 1 ms stands at its point: one refused is over at once */
        while (ro_share[0] == ro_share[1]) {}
        at = ro_share[0];
        ro_wait(cycles_of_ms(1));
    }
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
    ro_warm(fd, 0);
    ro_fd = (U)fd;
    ro_say("exec begin");
    ro_arm_until(5, RO_XHOLD, RO_UNTIL_WAITED);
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
    ro_arm(0, 0);
    ro_tag(l); ls(l, "exec rounds "); ld(l, RO_EXECS); ls(l, " ended "); ld(l, ok); ls(l, " waits "); ld(l, ro_count(0) - w0);
    ls(l, " last "); lsd(l, last); le(l);
}
/* the kernel's own counts (/proc/pax-cpus' `reads` line): 0 the reads answered before the lock, 1 those refused there */
static L ro_shown(int refused) {
    static char b[32768];
    L n = readfile("/proc/pax-cpus", b, sizeof b);
    return n > 0 ? cl_num(b, n, "reads answered", refused ? " refused " : "reads answered ") : -1;
}
/* what the file of `taken`, `same` and `refuse` holds at offset `o` */
static unsigned char ro_byte(U o) { return (unsigned char)(o * 167 + (o >> 8) * 13 + 7); }
enum { RO_TAKES = 10000, RO_SAMES = 5000, RO_SIZE = 5 * 4096 + 123 };
static U ro_seed = 88172645463325252UL;
static U ro_random(U n) { ro_seed ^= ro_seed << 13; ro_seed ^= ro_seed >> 7; ro_seed ^= ro_seed << 17; return ro_seed % n; }
static unsigned char ro_wide[4 * RO_PAGE] __attribute__((aligned(4096)));
static L ro_known(const char *path) {
    L fd = ro_file(path, RO_RDWR);
    for (U o = 0; o < RO_SIZE; o += RO_PAGE) {
        U n = RO_SIZE - o < RO_PAGE ? RO_SIZE - o : RO_PAGE;
        for (U i = 0; i < n; i++) ro_page[i] = ro_byte(o + i);
        if (sc6(RO_NR_PWRITE, fd, (L)ro_page, (L)n, (L)o, 0, 0) != (L)n) { ro_say("bad fill"); exit_group(181); }
    }
    for (U pg = 0; pg <= RO_SIZE / RO_PAGE; pg++) ro_warm(fd, pg);
    return fd;
}
/* one read of `n` at `o` to `d`: the count and the bytes right, and the 32 bytes each side of [d, d + n) untouched */
static int ro_right(L fd, unsigned char *d, U n, U o) {
    U want = o >= RO_SIZE ? 0 : RO_SIZE - o < n ? RO_SIZE - o : n;
    memset(d - 32, 0xee, n + 64);
    if (sc6(RO_NR_PREAD, fd, (L)d, (L)n, (L)o, 0, 0) != (L)want) return 0;
    for (U i = 0; i < want; i++) if (d[i] != ro_byte(o + i)) return 0;
    return ro_whole(d - 32, 32, (char)0xee, 0) && ro_whole(d + want, n - want + 32, (char)0xee, 0);
}
static void ro_taken(struct ln *l) {
    U wrong = 0;
    L fd = ro_known("/ro-taken");
    memset(ro_wide, 0, sizeof ro_wide);
    L k0 = ro_shown(0);
    U f0 = ro_count(3);
    for (int i = 0; i < RO_TAKES; i++) wrong += !ro_right(fd, ro_wide + 64, 1 + ro_random(512), ro_random(RO_SIZE - 512));
    U fast = ro_count(3) - f0;
    L shown = ro_shown(0), counted = k0 < 0 || shown < 0 ? -1 : shown - k0;
    U cross = 0, split = 0, ends = 0, bad = 0;
    f0 = ro_count(3);
    for (int i = 0; i < RO_SAMES; i++) {
        U o = ro_random(RO_SIZE + 99), n = 1 + ro_random(RO_PAGE), at = 64 + ro_random(RO_PAGE);
        U k = o >= RO_SIZE ? 0 : RO_SIZE - o < n ? RO_SIZE - o : n;
        bad += !ro_right(fd, ro_wide + at, n, o);
        if (k && o / RO_PAGE != (o + k - 1) / RO_PAGE) cross++;
        if (k && at / RO_PAGE != (at + k - 1) / RO_PAGE) split++;
        if (k < n) ends++;
    }
    ro_tag(l); ls(l, "taken calls "); ld(l, RO_TAKES); ls(l, " fast "); ld(l, fast); ls(l, " counted "); lsd(l, counted);
    ls(l, " wrong "); ld(l, wrong); le(l);
    ro_tag(l); ls(l, "same calls "); ld(l, RO_SAMES); ls(l, " fast "); ld(l, ro_count(3) - f0); ls(l, " file-pages "); ld(l, cross);
    ls(l, " buffer-pages "); ld(l, split); ls(l, " short "); ld(l, ends); ls(l, " wrong "); ld(l, bad); le(l);
    /* The three answers interleaved in one thread, before any racing readers start.
       Only reads belong to the read counters; the other two belong to fast answers. */
    struct cl_snap before, after;
    volatile int word = 0;
    U *when = cl_page(1);
    U invalid = 0, from = ro_count(3);
    L initial = ro_shown(0);
    cl_take(&before);
    for (int i = 0; i < 4096; i++) {
        when[0] = when[1] = CL_CANARY;
        invalid += cg(1, when) != 0 || !cl_written(when);
        invalid += !ro_right(fd, ro_wide + RO_PAGE - 43, 113, RO_PAGE - 65);
        invalid += futex(&word, FUTEX_WAKE_PRIVATE, 1) != 0;
    }
    cl_take(&after);
    L nw = after.wakes - before.wakes;
    ls(l, "PAIR-MIX rounds 4096 reads "); ld(l, ro_count(3) - from);
    ls(l, " observed "); lsd(l, ro_shown(0) - initial);
    ls(l, " wakes "); lsd(l, nw);
    ls(l, " clocks "); lsd(l, after.answers - before.answers - nw);
    ls(l, " bad "); ld(l, invalid); le(l);
    sc(NR_CLOSE, fd, 0, 0);
}
/* one call that must go the locked way: its answer, and none answered before the lock */
static U ro_cases, ro_oks, ro_first;
static void ro_locked(L fd, void *d, U n, L o, L want, int more) {
    U f = ro_count(3);
    L r = sc6(RO_NR_PREAD, fd, (L)d, (L)n, o, 0, 0);
    ro_cases++;
    if (r == want && ro_count(3) == f && more) ro_oks++;
    else if (!ro_first) ro_first = ro_cases;
}
static int ro_known_at(const unsigned char *d, U n) { for (U i = 0; i < n; i++) if (d[i] != ro_byte(i)) return 0; return 1; }
static void ro_refuse(struct ln *l) {
    L fd = ro_known("/ro-refuse"), wr = sc(NR_OPEN, ro_at("/ro-refuse"), RO_WRONLY, 0), dir = sc(NR_OPEN, "/ro-vol", 0, 0);
    ro_real = 0;
    L mem = ro_file("/ro-memory", RO_RDWR); /* not a volume's */
    ro_real = 1;
    memset(ro_page, 'M', RO_PAGE);
    sc6(RO_NR_PWRITE, mem, (L)ro_page, 100, 0, 0, 0);
    unsigned char *b = ro_wide, *none = map(RO_PAGE, PROT_NONE, 0x22), *ronly = map(RO_PAGE, 1, 0x22), *shared = shared_page();
    U st[18];
    memset(b, 0, sizeof ro_wide);
    shared[0] = 0;
    ro_cases = ro_oks = ro_first = 0;
    L k0 = ro_shown(1);
    U t0 = ro_count(4);
    ro_locked(fd, b, 0, 0, 0, 1);                    /* 1 no bytes */
    ro_locked(fd, b, RO_PAGE + 1, 0, RO_PAGE + 1, 1); /* 2 more than a page */
    ro_locked(fd, b, 100, RO_SIZE, 0, 1);            /* 3 at the end */
    ro_locked(fd, b, 100, 1L << 40, 0, 1);           /* 4 far past it */
    ro_locked(fd, b, 100, -1, -22, 1);               /* 5 a negative offset */
    ro_locked(1000, b, 100, 0, -9, 1);               /* 6 a closed descriptor */
    ro_locked(-1, b, 100, 0, -9, 1);                 /* 7 none */
    ro_locked(wr, b, 100, 0, -9, 1);                 /* 8 open for writing alone */
    ro_locked(dir, b, 100, 0, -21, 1);               /* 9 a directory */
    ro_locked(mem, b, 100, 0, 100, 1);               /* 10 a memory file */
    ro_locked(fd, none, 100, 0, -14, 1);             /* 11 a page the program may not touch */
    ro_locked(fd, ronly, 100, 0, -14, 1);            /* 12 one it may not write */
    ro_locked(fd, shared, 100, 0, 100, 1);           /* 13 one it shares */
    ro_cases++;                                      /* 14 and its bytes there */
    if (ro_known_at(shared, 100)) ro_oks++; else if (!ro_first) ro_first = ro_cases;
    unsigned char *cow = (void *)sc6(NR_MMAP, 0, RO_PAGE, PROT_RW, 2, mem, 0); /* MAP_PRIVATE */
    (void)*(volatile unsigned char *)cow;            /* read first: the memory file's own page, copy-on-write */
    ro_locked(fd, cow, 100, 0, 100, 1);              /* 15 a page still shared copy-on-write */
    sc6(RO_NR_PREAD, mem, (L)b, 100, 0, 0, 0);
    ro_cases++;                                      /* 16 its bytes there, and the memory file's as they were */
    if (ro_known_at(cow, 100) && ro_whole(b, 100, 'M', 0)) ro_oks++; else if (!ro_first) ro_first = ro_cases;
    memset(b, 'c', 100);                             /* 17 after a fork the page is the parent's own (fork copies): either
                                                        way is right, and the child's bytes stay */
    ro_share = shared_page();
    ro_share[0] = 0;
    L p = fork();
    if (!p) {
        while (!ro_share[0]) yield();
        exit_group(ro_whole(b, 100, 'c', 0) ? 0 : 1);
    }
    L got = sc6(RO_NR_PREAD, fd, (L)b, 100, 0, 0, 0);
    ro_share[0] = 1;
    int s = -1;
    wait_for(p, &s, 10000);
    ro_cases++;
    if (s == 0 && got == 100 && ro_known_at(b, 100)) ro_oks++; else if (!ro_first) ro_first = ro_cases;
    ro_atime(fd, 1);                                 /* 18 an access time due: the read sets it */
    ro_locked(fd, b, 100, 0, 100, 1);
    sc(RO_NR_FSTAT, fd, st, 0);
    ro_cases++;                                      /* 19 st_atime, past 2001 */
    if (st[9] > 1000000000) ro_oks++; else if (!ro_first) ro_first = ro_cases;
    U tried = ro_count(4) - t0;
    L shown = ro_shown(1), counted = k0 < 0 || shown < 0 ? -1 : shown - k0;
    ro_tag(l); ls(l, "refuse cases "); ld(l, ro_cases); ls(l, " right "); ld(l, ro_oks); ls(l, " first-wrong "); ld(l, ro_first);
    ls(l, " refused "); ld(l, tried); ls(l, " counted "); lsd(l, counted); le(l);
    sc(NR_CLOSE, fd, 0, 0); sc(NR_CLOSE, wr, 0, 0); sc(NR_CLOSE, dir, 0, 0); sc(NR_CLOSE, mem, 0, 0);
}
/* unmap: the buffer's page unmapped while the reader stands before its copy; eight new pages filled at once, and looked at
   when the read is over. `held`: munmap waited for the reader, which had three quarters of its stall left */
static void ro_unmap(struct ln *l, U *round) {
    U took = 0, held = 0, bad = 0;
    L fd = ro_file("/ro-unmap", RO_RDWR);
    ro_fill(fd, 'U');
    for (int i = 0; i < RO_ROUNDS; i++) {
        ro_warm(fd, 0);
        ro_dst = map(RO_PAGE, PROT_RW, 0x22); /* MAP_PRIVATE | MAP_ANONYMOUS */
        U r = ++*round;
        ro_fd = (U)fd; ro_stall = cycles_of_ms(1);
        ro_arm(3, ro_stall);
        ro_go = r;
        while (ro_in != r) {}
        ro_wait(ro_stall / 4);
        U t0 = rdtsc();
        sc(NR_MUNMAP, (L)ro_dst, RO_PAGE, 0);
        held += rdtsc() - t0 > ro_stall / 2;
        unsigned char *m = map(8 * RO_PAGE, PROT_RW, 0x22);
        memset(m, 'Z', 8 * RO_PAGE);
        while (ro_done != r) {}
        ro_arm(0, 0);
        took += ro_took;
        bad += !ro_whole(m, 8 * RO_PAGE, 'Z', 0);
        sc(NR_MUNMAP, (L)m, 8 * RO_PAGE, 0);
    }
    ro_dst = ro_buf;
    ro_tag(l); ls(l, "unmap rounds "); ld(l, RO_ROUNDS); ls(l, " answered "); ld(l, took); ls(l, " held "); ld(l, held);
    ls(l, " bad "); ld(l, bad); le(l);
    sc(NR_CLOSE, fd, 0, 0);
}
/* late-close, late-open: 1,000 bytes asked of the file of 'L's into a 1,200-byte span of 'u's, at a descriptor that is
   closed, or made the 100-byte file of 'S's, while the signalled reader stands half way; it stands until that is done.
   Each round is one of: `late`, the call ran again after the change (`met`, and the first copy shows); `early`, the whole
   first file, a call that was over before the change; `other`, anything else, its first eight printed one by one */
static void ro_late(struct ln *l, U *round, L tid, int open) {
    U late = 0, met = 0, early = 0, other_ = 0, past = 0;
    const char *name = open ? "late-open" : "late-close";
    L fd = ro_file("/ro-late", RO_RDWR), other = ro_file("/ro-late-other", RO_RDWR);
    ro_fill(fd, 'L');
    ro_fill(other, 'S');
    sc(RO_NR_FTRUNCATE, other, 100, 0);
    on(SIGUSR1, ro_onsig);
    ro_dst = ro_buf;
    ro_len = 1000;
    for (int i = 0; i < RO_ROUNDS; i++) {
        L at = sc(RO_NR_DUP2, fd, 700, 0);
        ro_warm(at, 0);
        memset(ro_buf, 'u', 1200);
        U r = ++*round;
        ro_fd = (U)at; ro_stall = cycles_of_ms(1);
        ro_arm_until(4, cycles_of_ms(50), RO_UNTIL_SET);
        ro_go = r;
        while (ro_in != r) {}
        ro_wait(ro_stall / 4);
        sc(NR_TGKILL, getpid(), tid, SIGUSR1);
        if (open) sc(RO_NR_DUP2, other, at, 0); else sc(NR_CLOSE, at, 0, 0);
        ro_arm(0, 0);
        while (ro_done != r) {}
        L ret = ro_ret;
        U k = open ? 100 : 0, first = 0, odd = 1000;
        for (U j = 0; j < k && odd == 1000; j++) if (ro_buf[j] != 'S') odd = j;
        for (U j = k; j < 1000 && odd == 1000; j++) { if (ro_buf[j] == 'L') first = 1; else if (ro_buf[j] != 'u') odd = j; }
        if (ret == (open ? 100 : -9) && odd == 1000) { late++; met += first; }
        else if (ret == 1000 && ro_whole(ro_buf, 1000, 'L', 0)) early++;
        else if (other_++ < 8) {
            ro_tag(l); ls(l, name); ls(l, " other round "); ld(l, (U)i); ls(l, " ret "); lsd(l, ret);
            ls(l, " at "); ld(l, odd); ls(l, " byte "); lx(l, odd < 1000 ? ro_buf[odd] : 0); le(l);
        }
        past += !ro_whole(ro_buf + 1000, 200, 'u', 0);
        if (open) sc(NR_CLOSE, at, 0, 0);
    }
    ro_len = RO_PAGE;
    on(SIGUSR1, 0);
    ro_tag(l); ls(l, name); ls(l, " rounds "); ld(l, RO_ROUNDS); ls(l, " late "); ld(l, late); ls(l, " met "); ld(l, met);
    ls(l, " early "); ld(l, early); ls(l, " other "); ld(l, other_); ls(l, " past "); ld(l, past); le(l);
    sc(NR_CLOSE, fd, 0, 0); sc(NR_CLOSE, other, 0, 0);
}
/* due */
static void ro_due(struct ln *l, U *round) {
    U missed = 0, took = 0, w0 = ro_count(0);
    L fd = ro_file("/ro-due", RO_RDWR), st[18];
    ro_fill(fd, 'D');
    ro_dst = ro_buf;
    for (int i = 0; i < RO_ROUNDS; i++) {
        ro_atime(fd, 2100000000);
        ro_warm(fd, 0);
        if (i & 1) ro_atime(fd, 1);
        U r = ++*round;
        ro_fd = (U)fd; ro_stall = cycles_of_ms(1);
        ro_arm_until(6, cycles_of_ms(50), RO_UNTIL_WAITED);
        ro_go = r;
        while (ro_in != r) {}
        ro_wait(ro_stall / 4);
        sc(RO_NR_FCHMOD, fd, i & 2 ? 0600 : 0644, 0);
        while (ro_done != r) {}
        ro_arm(0, 0);
        took += ro_took;
        sc(RO_NR_FSTAT, fd, st, 0);
        if ((i & 1) && st[9] < 1000000000) missed++;
    }
    ro_tag(l); ls(l, "due rounds "); ld(l, RO_ROUNDS); ls(l, " answered "); ld(l, took); ls(l, " waits "); ld(l, ro_count(0) - w0);
    ls(l, " missed "); ld(l, missed); le(l);
    sc(NR_CLOSE, fd, 0, 0);
}
/* publish-reuse: a round meets when the close waited for the reader and the new file has the old one's record */
static void ro_reuse(struct ln *l, U *round) {
    U same = 0, met = 0, took = 0, bad = 0;
    ro_dst = ro_buf;
    for (int i = 0; i < RO_ROUNDS; i++) {
        L fd = ro_file("/ro-old", RO_RDWR);
        U was = ro_count(5);
        ro_fill(fd, 'O');
        sc(RO_NR_UNLINK, ro_at("/ro-old"), 0, 0);
        ro_warm(fd, 0);
        U r = ++*round, w0 = ro_count(0);
        ro_fd = (U)fd; ro_stall = cycles_of_ms(1);
        ro_arm_until(3, cycles_of_ms(50), RO_UNTIL_WAITED);
        ro_go = r;
        while (ro_in != r) {}
        ro_wait(ro_stall / 4);
        sc(NR_CLOSE, fd, 0, 0);
        U waited = ro_count(0) != w0; /* asked here: making the new file waits for every reader too */
        L nfd = ro_file("/ro-new", RO_RDWR);
        U now = ro_count(5);
        ro_fill(nfd, 'N');
        while (ro_done != r) {}
        ro_arm(0, 0);
        same += now == was;
        met += now == was && nfd == fd && waited;
        took += ro_took;
        /* before the lock: the old file, whole. The locked way: the old one, none, or the new one so far */
        if (ro_took) bad += ro_ret != (L)RO_PAGE || !ro_whole(ro_buf, RO_PAGE, 'O', 0);
        else bad += ro_ret != -9 && (ro_ret < 0 || !ro_whole(ro_buf, (U)ro_ret, 'N', 'O'));
        ro_warm(nfd, 0);
        L got = sc6(RO_NR_PREAD, nfd, (L)ro_buf, RO_PAGE, 0, 0, 0);
        bad += got != (L)RO_PAGE || !ro_whole(ro_buf, RO_PAGE, 'N', 0);
        sc(NR_CLOSE, nfd, 0, 0);
        sc(RO_NR_UNLINK, ro_at("/ro-new"), 0, 0);
    }
    ro_tag(l); ls(l, "publish-reuse rounds "); ld(l, RO_ROUNDS); ls(l, " same "); ld(l, same); ls(l, " met "); ld(l, met);
    ls(l, " answered "); ld(l, took); ls(l, " bad "); ld(l, bad); le(l);
}
/* publish-half: a round meets when the read began while the new inode's maker stood still. The maker holds the kernel lock
   from before it makes the name on its disk until it is done, and two things kept the read out of its stand. The host
   takes as long as it likes over the name: so the reader looks, before the lock, for the stand itself. And the reader's
   own tick, 10 ms after its last, takes the lock: one that comes meanwhile holds the reader until the maker is done. So a
   round begins just after such a tick. */
static volatile U ro_at_tsc, ro_made, ro_ticked, ro_gap;
static void ro_half_reader(void *unused) {
    (void)unused;
    for (U r = 1; r <= RO_ROUNDS; r++) {
        while (ro_go != r) {}
        memset(ro_buf, 'u', 200);
        U stood = ro_look(RO_STOOD), tick = ro_look(RO_TICKS), gap = 0;
        while (ro_look(RO_TICKS) == tick) {}
        tick = ro_look(RO_TICKS);
        ro_in = r;
        U last = rdtsc();
        while (ro_look(RO_STOOD) == stood && ro_made != r) { /* the second: a maker that never stood still */
            U now = rdtsc();
            if (now - last > gap) gap = now - last;
            last = now;
        }
        ro_wait(ro_stall / 64);
        ro_ticked = ro_look(RO_TICKS) != tick;
        ro_at_tsc = rdtsc();
        ro_gap = ro_at_tsc - last > gap ? ro_at_tsc - last : gap;
        ro_ret = sc6(RO_NR_PREAD, (L)ro_fd, (L)ro_buf, 100, 0, 0, 0);
        ro_done = r;
    }
}
static void ro_half(struct ln *l) {
    static struct thr t;
    U met = 0, none = 0, empty = 0, bad = 0, timed = 0, least = ~0UL, most = 0, sum = 0, us = cycles_of_ms(1) / 1000;
    U early = 0, late = 0, ticked = 0, late_ticked = 0, gap = 0;
    ro_go = ro_in = ro_done = ro_made = 0;
    ro_stall = cycles_of_ms(4);
    spawn(&t, ro_half_reader, 0);
    for (U r = 1; r <= RO_ROUNDS; r++) {
        L next = sc(NR_OPEN, "/", 0, 0); /* the number the new file will have */
        sc(NR_CLOSE, next, 0, 0);
        ro_fd = (U)next;
        ro_arm(7, ro_stall);
        ro_go = r;
        while (ro_in != r) {}
        U began = rdtsc();
        L fd = sc(NR_OPEN, ro_at("/ro-half"), RO_RDWR | RO_CREAT_TRUNC, 0644);
        ro_made = r;
        while (ro_done != r) {}
        ro_arm(0, 0);
        U from = ro_count(7), to = ro_count(8), at = ro_at_tsc;
        met += fd == next && at > from && at < to;
        if (from > began) {
            U took = from - began;
            timed++; sum += took;
            if (took < least) least = took;
            if (took > most) most = took;
        }
        early += at <= from; late += at >= to; ticked += ro_ticked; late_ticked += at >= to && ro_ticked;
        if (ro_gap > gap) gap = ro_gap;
        if (ro_ret == -9) none++; else if (ro_ret == 0) empty++; else bad++;
        bad += fd != next || !ro_whole(ro_buf, 200, 'u', 0);
        sc(NR_CLOSE, fd, 0, 0);
        sc(RO_NR_UNLINK, ro_at("/ro-half"), 0, 0);
    }
    join(&t);
    /* what the host took to make the name, and what became of the rounds that missed: said, not judged */
    ro_tag(l); ls(l, "half-made after us: rounds "); ld(l, timed); ls(l, " least "); ld(l, timed ? least / us : 0);
    ls(l, " mean "); ld(l, timed ? sum / timed / us : 0); ls(l, " most "); ld(l, most / us); le(l);
    ro_tag(l); ls(l, "half-missed early "); ld(l, early); ls(l, " late "); ld(l, late); ls(l, " ticked "); ld(l, ticked);
    ls(l, " late-and-ticked "); ld(l, late_ticked); ls(l, " longest-kept-us "); ld(l, gap / us); le(l);
    ro_tag(l); ls(l, "publish-half rounds "); ld(l, RO_ROUNDS); ls(l, " met "); ld(l, met); ls(l, " none "); ld(l, none);
    ls(l, " empty "); ld(l, empty); ls(l, " bad "); ld(l, bad); le(l);
}
/* publish-grow: a round meets when the read file is in the highest page of records, the table grew by a page, 32 numbers,
   while it was read, and reads of it were answered before the lock meanwhile */
enum { RO_GROWS = 40, RO_FRAME = 32 };
static volatile U ro_want_c, ro_bad_reads;
static void ro_grow_reader(void *unused) {
    (void)unused;
    unsigned char *b = ro_many[1];
    b[0] = 0;
    while (!ro_quit) {
        L r = sc6(RO_NR_PREAD, (L)ro_fd, (L)b, RO_PAGE, 0, 0, 0);
        if (r != (L)RO_PAGE || !ro_whole(b, RO_PAGE, (char)ro_want_c, 0)) ro_bad_reads++;
    }
}
static const char *ro_nth(const char *stem, U n) {
    static char b[48];
    char *q = b;
    while (*stem) *q++ = *stem++;
    for (U d = 10000; d; d /= 10) *q++ = (char)('0' + n / d % 10);
    *q = 0;
    return b;
}
static void ro_growth(struct ln *l) {
    static struct thr t;
    U made = 0, newest = 0, met = 0, reads = 0, first = ro_count(6);
    if (!first) made = 9000; /* a kernel with no answer of its own to count for: no round can meet */
    sc(RO_NR_MKDIR, "/ro-many", 0755, 0);
    /* free places are taken first: until the next file made is in a new page */
    while (made < 4000 && ro_count(6) == first) sc(NR_CLOSE, sc(NR_OPEN, ro_nth("/ro-many/f", made++), RO_RDWR | RO_CREAT_TRUNC, 0644), 0, 0);
    ro_bad_reads = 0;
    first = ro_count(6);
    for (U i = 0; i < RO_GROWS; i++) {
        L fd = ro_file(ro_nth("/ro-p", i), RO_RDWR);
        U top = ro_count(6), high = (ro_count(5) - 1) / RO_FRAME == (top - 1) / RO_FRAME;
        ro_want_c = 'a' + i % 26;
        ro_fill(fd, (char)ro_want_c);
        ro_warm(fd, 0);
        ro_fd = (U)fd; ro_quit = 0;
        U f0 = ro_count(3);
        spawn(&t, ro_grow_reader, 0);
        U f1 = f0;
        for (int k = 0; k < 2000 && f1 < f0 + 10; k++) f1 = ro_count(3); /* the reader at work */
        while (made < 9000 && ro_count(6) < top + RO_FRAME) sc(NR_CLOSE, sc(NR_OPEN, ro_nth("/ro-many/f", made++), RO_RDWR | RO_CREAT_TRUNC, 0644), 0, 0);
        U f2 = ro_count(3);
        ro_quit = 1;
        join(&t);
        newest += high;
        reads += f2 - f1;
        met += high && f2 > f1 && ro_count(6) / RO_FRAME > top / RO_FRAME;
        sc(NR_CLOSE, fd, 0, 0);
    }
    ro_tag(l); ls(l, "publish-grow rounds "); ld(l, RO_GROWS); ls(l, " newest "); ld(l, newest); ls(l, " raised ");
    ld(l, ro_count(6) - first); ls(l, " met "); ld(l, met); ls(l, " reads "); ld(l, reads); ls(l, " bad "); ld(l, ro_bad_reads); le(l);
}
static void row_readoff(int real) {
    struct ln l;
    struct thr r;
    U round = 0;
    l.n = 0;
    ro_real = real;
    ro_dst = ro_buf;
    if (real) {
        sc(RO_NR_MKDIR, "/ro-vol", 0755, 0);
        L e = sc6(RO_NR_MOUNT, (L)"/dev/vda", (L)"/ro-vol", (L)"ext2", 0, 0, 0);
        if (e) { ro_tag(&l); ls(&l, "bad mount "); lsd(&l, e); le(&l); exit_group(183); }
        ro_taken(&l);
        ro_refuse(&l);
    }
    spawn(&r, ro_reader, 0);
    for (int k = 0; k < RO_KINDS; k++) ro_race(&l, k, &round);
    if (real) {
        ro_unmap(&l, &round);
        ro_late(&l, &round, r.tid, 0);
        ro_late(&l, &round, r.tid, 1);
        ro_due(&l, &round);
        ro_reuse(&l, &round);
    }
    ro_quit = 1;
    join(&r);
    if (real) { ro_half(&l); ro_growth(&l); }
    ro_drain(&l);
    ro_promise(&l);
    ro_exec(&l);
    ro_say("done");
}
