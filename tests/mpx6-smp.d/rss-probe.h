/* The resident count's check (the rsscheck kind, MEM-RSS-CHECK): every path that makes a user page present or takes
   one away, each step followed by the test kernel's counts (getppid(RSS_REPORT): `testwords: rsscheck comparisons C
   frees F mismatches M`). A test kernel given `pax.rsscheck` walks the space's tables at every read of its resident
   count and when the space is freed, and stops by name at a difference; every step ends in at least one such read
   (a munmap, a shrinking brk, MAP_FIXED over pages, madvise, getrusage, /proc/self/status or stat, a child's end).
   The steps that make a space (vfork-exec, exec, then the forks) come after every step that does not, so a new space's
   count is first compared in the first of them. Each step says `SMP-RSS step NAME ok` or `... bad WHY`. */
#define RSS_REPORT 0x5105cd01ul
#define RSS_PAGE 4096ul
#define NR_FTRUNCATE 77
#define NR_UNLINK 87
#define MADV_DONTNEED 4
#define MADV_FREE 8
#define MADV_GUARD_INSTALL 102
#define MADV_GUARD_REMOVE 103

static void rss_report(void) { sc(NR_GETPPID, RSS_REPORT, 0, 0); }
static void rss_step(const char *name, const char *bad) {
    struct ln l; l.n = 0;
    ls(&l, "SMP-RSS step "); ls(&l, name);
    if (bad) { ls(&l, " bad "); ls(&l, bad); } else ls(&l, " ok");
    le(&l);
    rss_report();
}
static void rss_touch(U p, U pages) { for (U i = 0; i < pages; i++) *(volatile U *)(p + i * RSS_PAGE) = p + i; }
static L rss_madvise(U p, U len, L advice) { return sc(NR_MADVISE, p, len, advice); }
static L rss_munmap(U p, U len) { return sc(NR_MUNMAP, p, len, 0); }

/* eager: 256 pages mapped at the call, taken away in two halves */
static const char *rss_eager(void) {
    U m = (U)map(256 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap";
    rss_touch(m, 256);
    if (rss_munmap(m, 128 * RSS_PAGE) || rss_munmap(m + 128 * RSS_PAGE, 128 * RSS_PAGE)) return "munmap";
    return 0;
}

/* lazy: MAP_NORESERVE pages backed at their touch, given back by MADV_DONTNEED and MADV_FREE, touched again */
static const char *rss_lazy(void) {
    U m = (U)map(256 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON | MAP_NORESERVE);
    if (failed_ret((L)m)) return "mmap";
    rss_touch(m, 64);
    if (rss_madvise(m, 16 * RSS_PAGE, MADV_DONTNEED) || rss_madvise(m + 16 * RSS_PAGE, 16 * RSS_PAGE, MADV_FREE))
        return "madvise";
    if (*(volatile U *)m != 0) return "a page given back read non-zero";
    rss_touch(m, 8);
    return rss_munmap(m, 256 * RSS_PAGE) ? "munmap" : 0;
}

/* brk: the break grown 128 pages and touched, then lowered twice */
static const char *rss_brk(void) {
    U b0 = (U)brk_to(0), lo = page_up(b0);
    if ((U)brk_to(lo + 128 * RSS_PAGE) != lo + 128 * RSS_PAGE) return "brk up";
    rss_touch(lo, 128);
    if ((U)brk_to(lo + 64 * RSS_PAGE) != lo + 64 * RSS_PAGE) return "brk down";
    if ((U)brk_to(b0) != b0) return "brk back";
    return 0;
}

/* fixed: MAP_FIXED over touched pages (the old ones taken away, new ones mapped at the call) */
static const char *rss_fixed(void) {
    U m = (U)map(64 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap";
    rss_touch(m, 64);
    L r = sc6(NR_MMAP, (L)(m + 16 * RSS_PAGE), 32 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0);
    if ((U)r != m + 16 * RSS_PAGE) return "MAP_FIXED";
    if (*(volatile U *)(m + 16 * RSS_PAGE) != 0) return "a replaced page read non-zero";
    return rss_munmap(m, 64 * RSS_PAGE) ? "munmap" : 0;
}

/* madvise: plain anonymous pages zeroed in place (none taken away), MADV_FREE a hint, a guard put and taken */
static const char *rss_advise(void) {
    U m = (U)map(16 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap";
    rss_touch(m, 16);
    if (rss_madvise(m, 16 * RSS_PAGE, MADV_DONTNEED) || rss_madvise(m, 16 * RSS_PAGE, MADV_FREE)) return "madvise";
    if (*(volatile U *)m != 0) return "a page read non-zero after MADV_DONTNEED";
    if (rss_madvise(m, RSS_PAGE, MADV_GUARD_INSTALL) || rss_madvise(m, RSS_PAGE, MADV_GUARD_REMOVE)) return "guard";
    return rss_munmap(m, 16 * RSS_PAGE) ? "munmap" : 0;
}

/* stack: pages of the exec'd stack below this frame backed from their promises, given back as promises by
   MADV_DONTNEED, and backed again */
static volatile U rss_low; /* the lowest byte rss_dig touched */
static __attribute__((noinline)) void rss_dig(U pages) {
    volatile char buf[3900];
    buf[0] = 1;
    buf[sizeof buf - 1] = 2;
    if (pages > 1) rss_dig(pages - 1);
    else rss_low = (U)buf;
    buf[1] = buf[0]; /* the frame is live past the call: no tail call */
}
static const char *rss_stack(void) {
    volatile char here = 0;
    rss_dig(24);
    U low = rss_low & ~(RSS_PAGE - 1);
    U top = ((U)&here & ~(RSS_PAGE - 1)) - 2 * RSS_PAGE; /* this frame and the next call's stay */
    if (!stack_top || low + RSS_PAGE >= top) return "no stack below the frame";
    if (rss_madvise(low, top - low, MADV_DONTNEED)) return "madvise of the stack";
    rss_dig(24);
    U m = (U)map(RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap";
    return rss_munmap(m, RSS_PAGE) ? "munmap" : 0;
}

/* mremap: a run shrunk in place, grown in place, then grown where a neighbour forces a move */
static const char *rss_remap(void) {
    U a = (U)map(32 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)a)) return "mmap";
    rss_touch(a, 32);
    if ((U)sc6(NR_MREMAP, (L)a, 32 * RSS_PAGE, 16 * RSS_PAGE, 0, 0, 0) != a) return "shrink";
    L g = sc6(NR_MREMAP, (L)a, 16 * RSS_PAGE, 24 * RSS_PAGE, 0, 0, 0); /* in place, or -ENOMEM without room */
    U n = (U)g == a ? 24 : 16;
    if ((U)g != a && g != -12) return "grow in place";
    U fence = (U)sc6(NR_MMAP, (L)(a + n * RSS_PAGE), RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0);
    if (fence != a + n * RSS_PAGE) return "fence";
    rss_touch(fence, 1);
    L to = sc6(NR_MREMAP, (L)a, (L)(n * RSS_PAGE), (L)((n + 16) * RSS_PAGE), 1, 0, 0); /* MREMAP_MAYMOVE */
    if (failed_ret(to) || (U)to == a) return "move";
    if (*(volatile U *)to != a) return "the moved run's first page lost its bytes";
    if (rss_munmap((U)to, (n + 16) * RSS_PAGE) || rss_munmap(fence, RSS_PAGE)) return "munmap";
    return 0;
}

/* prot: a PROT_NONE reservation backed by mprotect, part of it made PROT_NONE again (present, no user access) */
static const char *rss_prot(void) {
    U m = (U)map(64 * RSS_PAGE, PROT_NONE, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap";
    if (sc(NR_MPROTECT, m, 32 * RSS_PAGE, PROT_RW)) return "mprotect up";
    rss_touch(m, 32);
    if (sc(NR_MPROTECT, m, 8 * RSS_PAGE, PROT_NONE)) return "mprotect down";
    return rss_munmap(m, 64 * RSS_PAGE) ? "munmap" : 0;
}

/* file: a private mapping of this program read (the file's frames), written (copied at the first write: the file's
   frame unmapped, the copy mapped), a page of it given back by MADV_DONTNEED; a shared read-only one beside it */
static const char *rss_file(void) {
    L fd = sc(NR_OPEN, "/bin/smpprobe", 0, 0);
    if (fd < 0) return "open";
    L size = sc(NR_LSEEK, fd, 0, 2);
    U pages = size > 0 ? (U)size / RSS_PAGE : 0;
    if (pages > 16) pages = 16;
    if (pages < 8) { sc(NR_CLOSE, fd, 0, 0); return "the program is under 8 pages"; }
    U p = (U)sc6(NR_MMAP, 0, (L)(pages * RSS_PAGE), PROT_RW, 2, fd, 0); /* MAP_PRIVATE */
    U s = (U)sc6(NR_MMAP, 0, (L)(pages * RSS_PAGE), PROT_R, 1, fd, 0); /* MAP_SHARED */
    sc(NR_CLOSE, fd, 0, 0);
    if (failed_ret((L)p) || failed_ret((L)s)) return "mmap";
    U sum = 0;
    for (U i = 0; i < pages; i++) sum += *(volatile unsigned char *)(p + i * RSS_PAGE) + *(volatile unsigned char *)(s + i * RSS_PAGE);
    for (U i = 0; i < 4; i++) *(volatile U *)(p + i * RSS_PAGE) = sum + i;
    if (*(volatile unsigned char *)s != 0x7f) return "the shared page is not the program's first byte";
    if (rss_madvise(p + 4 * RSS_PAGE, 2 * RSS_PAGE, MADV_DONTNEED) || rss_madvise(p, RSS_PAGE, MADV_DONTNEED)) return "madvise";
    if (*(volatile unsigned char *)p != 0x7f) return "a dropped private page did not read the file again";
    if (rss_munmap(p, pages * RSS_PAGE) || rss_munmap(s, pages * RSS_PAGE)) return "munmap";
    return 0;
}

/* truncate: a shared mapping of a file cut under it (kernel/vm's cut_maps: every page past the end unmapped) */
static char rss_block[RSS_PAGE];
static const char *rss_truncate(void) {
    L fd = sc(NR_OPEN, "/etc/rss-cut", 0x242, 0600); /* O_RDWR | O_CREAT | O_TRUNC */
    if (fd < 0) return "open";
    for (int i = 0; i < 16; i++) if (sc(NR_WRITE, fd, rss_block, RSS_PAGE) != (L)RSS_PAGE) { sc(NR_CLOSE, fd, 0, 0); return "write"; }
    U m = (U)sc6(NR_MMAP, 0, 16 * RSS_PAGE, PROT_RW, 1, fd, 0);
    if (failed_ret((L)m)) { sc(NR_CLOSE, fd, 0, 0); return "mmap"; }
    rss_touch(m, 16);
    L t = sc(NR_FTRUNCATE, fd, 4 * RSS_PAGE, 0);
    sc(NR_CLOSE, fd, 0, 0);
    if (t) return "ftruncate";
    if (rss_munmap(m, 16 * RSS_PAGE)) return "munmap";
    return sc(NR_UNLINK, "/etc/rss-cut", 0, 0) ? "unlink" : 0;
}

/* vfork-exec: a vfork child (the parent's space, borrowed) execs this program's rsscheck-child */
static void rss_vchild(void *arg) {
    (void)arg;
    char *argv[] = { "/bin/smpprobe", "rsscheck-child", 0 };
    sc(NR_EXECVE, argv[0], argv, envp);
    exit_group(66);
}
static const char *rss_vfork_exec(void) {
    void *stk = map(STACK, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)stk)) return "mmap";
    L c = vspawn(stk, rss_vchild, 0);
    int st = 0;
    if (c <= 0 || wait4(c, &st, 0, 0) != c) return "vfork";
    if (st != 5 << 8) return "the exec'd child's status";
    return rss_munmap((U)stk, STACK) ? "munmap" : 0;
}

/* exec: a fork's child execs this program's rsscheck-child (its own space left, then freed) */
static const char *rss_exec(void) {
    L c = fork();
    if (c == 0) {
        char *argv[] = { "/bin/smpprobe", "rsscheck-child", 0 };
        sc(NR_EXECVE, argv[0], argv, envp);
        exit_group(66);
    }
    int st = 0;
    if (c <= 0 || wait4(c, &st, 0, 0) != c) return "fork";
    return st == 5 << 8 ? 0 : "the exec'd child's status";
}

/* shared: shared anonymous pages, a fork's child holding them too (the same frames), unmapping its copy */
static const char *rss_shared(void) {
    U m = (U)map(16 * RSS_PAGE, PROT_RW, MAP_SHARED_ANON);
    if (failed_ret((L)m)) return "mmap";
    rss_touch(m, 16);
    L c = fork();
    if (c == 0) {
        for (U i = 0; i < 16; i++) *(volatile U *)(m + i * RSS_PAGE) += 1;
        exit_group(rss_munmap(m, 16 * RSS_PAGE) ? 1 : 0);
    }
    int st = 0;
    if (c <= 0 || wait4(c, &st, 0, 0) != c || st) return "the child";
    if (*(volatile U *)m != m + 1) return "the child's write not seen";
    return rss_munmap(m, 16 * RSS_PAGE) ? "munmap" : 0;
}

/* fork: 512 pages copied into a child, which asks getrusage and its /proc status and stat (each a read of its
   count), unmaps half, and ends (its space walked at the reap and freed) */
static char rss_buf[8192];
static const char *rss_fork(void) {
    U m = (U)map(512 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap";
    rss_touch(m, 512);
    L c = fork();
    if (c == 0) {
        struct rus ru;
        int bad = sc(NR_GETRUSAGE, 0, &ru, 0) != 0;
        bad |= readfile("/proc/self/status", rss_buf, sizeof rss_buf) <= 0;
        bad |= readfile("/proc/self/stat", rss_buf, sizeof rss_buf) <= 0;
        bad |= rss_munmap(m, 256 * RSS_PAGE) != 0;
        exit_group(bad);
    }
    int st = 0;
    if (c <= 0 || wait4(c, &st, 0, 0) != c || st) return "the child";
    return rss_munmap(m, 512 * RSS_PAGE) ? "munmap" : 0;
}

/* settid: a fork as a C library makes one (clone with CLONE_CHILD_SETTID and SIGCHLD), its tid word on a page of the
   stack's 1 MiB reach that nothing has touched. That page is a promise in this space, so it is one in the child's copy
   too, and the kernel backs it in the child's space, which is not the running one, to write the child's pid there
   before the child runs. The child checks the word, reads its count (getrusage) and ends (its space walked at the
   reap and freed); this space's page stays a promise. */
#define RSS_CLONE_CHILD_SETTID 0x01000000ul
#define RSS_SIGCHLD 17ul
static const char *rss_settid(void) {
    if (!stack_top) return "no stack top";
    U word = stack_top - (1ul << 20) + 16 * RSS_PAGE; /* 16 pages above the reach's foot, far below any frame */
    L c = sc6(NR_CLONE, (L)(RSS_CLONE_CHILD_SETTID | RSS_SIGCHLD), 0, 0, (L)word, 0, 0);
    if (c == 0) {
        struct rus ru;
        int bad = *(volatile int *)word != (int)getpid();
        bad |= (sc(NR_GETRUSAGE, 0, &ru, 0) != 0) << 1;
        exit_group(bad);
    }
    int st = 0;
    if (c <= 0 || wait4(c, &st, 0, 0) != c) return "clone";
    if (st & 0x7f) return "the child ended by a signal";
    if (st >> 8 & 1) return "the child's tid word does not hold its pid";
    return st ? "the child's getrusage" : 0;
}

/* threads: four threads, each mapping, touching and unmapping 16 pages 250 times in the one space */
static volatile int rss_go;
static void rss_churn(void *arg) {
    (void)arg;
    while (!rss_go) yield();
    for (int r = 0; r < 250; r++) {
        U m = (U)map(16 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret((L)m)) exit_thread(1);
        rss_touch(m, 16);
        rss_munmap(m, 16 * RSS_PAGE);
    }
}
static const char *rss_threads(void) {
    static struct thr t[4];
    rss_go = 0;
    for (int i = 0; i < 4; i++) if (spawn(&t[i], rss_churn, 0) <= 0) return "clone";
    rss_go = 1;
    for (int i = 0; i < 4; i++) join(&t[i]);
    return 0;
}

/* procfs: this process's own reads of its count */
static const char *rss_procfs(void) {
    struct rus ru;
    if (sc(NR_GETRUSAGE, 0, &ru, 0)) return "getrusage";
    if (readfile("/proc/self/status", rss_buf, sizeof rss_buf) <= 0) return "status";
    if (readfile("/proc/self/stat", rss_buf, sizeof rss_buf) <= 0) return "stat";
    return 0;
}

/* the exec'd image: a page mapped, touched and unmapped in its own new space, then exit 5 */
static void rss_child(void) {
    U m = (U)map(4 * RSS_PAGE, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) exit_group(1);
    rss_touch(m, 4);
    exit_group(rss_munmap(m, 4 * RSS_PAGE) ? 2 : 5);
}

static void row_rsscheck(void) {
    struct ln l; l.n = 0;
    ls(&l, "SMP-RSS start pid "); lsd(&l, getpid()); le(&l);
    rss_report();
    rss_step("eager", rss_eager());
    rss_step("lazy", rss_lazy());
    rss_step("brk", rss_brk());
    rss_step("fixed", rss_fixed());
    rss_step("madvise", rss_advise());
    rss_step("stack", rss_stack());
    rss_step("mremap", rss_remap());
    rss_step("prot", rss_prot());
    rss_step("file", rss_file());
    rss_step("truncate", rss_truncate());
    rss_step("vfork-exec", rss_vfork_exec());
    rss_step("exec", rss_exec());
    rss_step("shared", rss_shared());
    rss_step("fork", rss_fork());
    rss_step("settid", rss_settid());
    rss_step("threads", rss_threads());
    rss_step("procfs", rss_procfs());
    say("SMP-RSS done");
}
