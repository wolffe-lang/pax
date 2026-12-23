/* The zeroing check (the zerocheck kind, the ZERO-* rows): every page a process can see reads zero at its first read.
   A test kernel given `pax.zerocheck` fills each page it is about to zero for a process with 0x5a bytes first, and
   counts each zeroing by its site (getppid(ZERO_REPORT): `testwords: zerocheck vm V madvise M ...` and
   `testwords: zerocheck tables T dirty D first-entry I`), so a zeroing that falls short leaves bytes read here.
   The probe (pid 1, loaded by the kernel: kernel/elf's `page_at`) reads its own bss before anything writes it; then
   one worker a processor, each a fork that execs `smpprobe zerocheck-child W` (kernel/elf's `page_exec`), take the
   steps at once: bss (the exec'd image's data page past the data, and its bss, read before anything writes them),
   stack (64 untouched pages of the main stack's 1 MiB reach, promised, read before any write), mmap (eager pages in
   runs of 1 to 256, MAP_NORESERVE pages read at their first touch, shared anonymous pages, PROT_NONE pages made
   read-write, an mremap's new pages), brk (the break grown three times, then again after it came back), reuse (pages
   filled, unmapped and mapped again at their address) and dontneed (filled pages after MADV_DONTNEED). Each step says
   `SMP-ZERO step NAME worker W pages P bad B` (and `first 0xADDR value 0xV` for the first word not 0), or
   `SMP-ZERO step NAME worker W failed WHY`. */
#define ZERO_REPORT 0x5105cd03ul
#define ZC_PAGE 4096ul
#define ZC_DONTNEED 4
#define ZC_MAYMOVE 1
#define ZC_WORKERS 16

extern char _edata[], _end[];
struct zc { U pages, bad, at, val; };

static void zc_bad(struct zc *z, U p, U v) { if (!z->bad) { z->at = p; z->val = v; } z->bad++; }
/* every byte of [lo, hi) read, a word at a time where whole words lie */
static void zc_scan(struct zc *z, U lo, U hi) {
    if (hi <= lo) return;
    z->pages += (page_up(hi) - (lo & ~(ZC_PAGE - 1))) / ZC_PAGE;
    U p = lo;
    for (; p < hi && (p & 7); p++) { U v = *(volatile unsigned char *)p; if (v) zc_bad(z, p, v); }
    for (; p + 8 <= hi; p += 8) { U v = *(volatile U *)p; if (v) zc_bad(z, p, v); }
    for (; p < hi; p++) { U v = *(volatile unsigned char *)p; if (v) zc_bad(z, p, v); }
}
static void zc_fill(U lo, U hi, U v) { for (U p = lo; p < hi; p += 8) *(volatile U *)p = v; }
/* [lo, hi) zeroed a byte at a time up to a word, then by words: the data before lo kept */
static void zc_zero(U lo, U hi) {
    U p = lo;
    for (; p < hi && (p & 7); p++) *(volatile unsigned char *)p = 0;
    for (; p < hi; p += 8) *(volatile U *)p = 0;
}
static void zc_say(const char *step, U w, const struct zc *z, const char *failed) {
    struct ln l; l.n = 0;
    ls(&l, "SMP-ZERO step "); ls(&l, step); ls(&l, " worker "); ld(&l, w);
    if (failed) { ls(&l, " failed "); ls(&l, failed); le(&l); return; }
    ls(&l, " pages "); ld(&l, z->pages); ls(&l, " bad "); ld(&l, z->bad);
    if (z->bad) { ls(&l, " first "); lx(&l, z->at); ls(&l, " value "); lx(&l, z->val); }
    le(&l);
}
static L zc_unmap(U p, U len) { return sc(NR_MUNMAP, p, len, 0); }

/* init's bss, read at its first instruction's call (smp_main), before anything writes it */
static struct zc zc_init;
static void zc_load_bss(void) {
    struct zc z = { 0, 0, 0, 0 };
    zc_scan(&z, (U)_edata, page_up((U)_end));
    if (z.bad) zc_zero((U)_edata, page_up((U)_end)); /* so the probe runs on as with good pages */
    zc_init = z;
}

/* stack: pages 16 to 80 above the foot of the main stack's 1 MiB reach, promised and untouched */
static const char *zc_stack(struct zc *z) {
    if (!stack_top) return "no stack top";
    U lo = stack_top - (1ul << 20) + 16 * ZC_PAGE, hi = lo + 64 * ZC_PAGE, sp;
    __asm__ volatile("mov %%rsp, %0" : "=r"(sp));
    if (hi + 16 * ZC_PAGE > sp) return "the stack's frames reach the pages to read";
    zc_scan(z, lo, hi);
    return 0;
}

/* mmap: eager runs, then MAP_NORESERVE, shared anonymous, PROT_NONE made read-write, an mremap's new pages */
static const char *zc_mmap(struct zc *z) {
    static const U runs[] = { 1, 2, 3, 16, 64, 256 };
    for (U i = 0; i < sizeof runs / sizeof runs[0]; i++) {
        U n = runs[i] * ZC_PAGE, m = (U)map(n, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret((L)m)) return "mmap";
        zc_scan(z, m, m + n);
        zc_fill(m, m + n, ~0ul);
        if (zc_unmap(m, n)) return "munmap";
    }
    U n = 64 * ZC_PAGE, m = (U)map(n, PROT_RW, MAP_PRIVATE_ANON | MAP_NORESERVE);
    if (failed_ret((L)m)) return "mmap noreserve";
    zc_scan(z, m, m + n); /* each page's first touch a read */
    zc_fill(m, m + n, ~0ul);
    if (zc_unmap(m, n)) return "munmap noreserve";
    n = 16 * ZC_PAGE;
    m = (U)map(n, PROT_RW, MAP_SHARED_ANON);
    if (failed_ret((L)m)) return "mmap shared";
    zc_scan(z, m, m + n);
    zc_fill(m, m + n, ~0ul);
    if (zc_unmap(m, n)) return "munmap shared";
    m = (U)map(n, PROT_NONE, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap none";
    if (sc(NR_MPROTECT, m, n, PROT_RW)) return "mprotect";
    zc_scan(z, m, m + n);
    zc_fill(m, m + n, ~0ul);
    if (zc_unmap(m, n)) return "munmap none";
    m = (U)map(n, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap remap";
    zc_fill(m, m + n, ~0ul);
    L g = sc6(NR_MREMAP, (L)m, (L)n, (L)(4 * n), ZC_MAYMOVE, 0, 0);
    if (failed_ret(g)) return "mremap";
    zc_scan(z, (U)g + n, (U)g + 4 * n); /* the 48 pages the growth added */
    return zc_unmap((U)g, 4 * n) ? "munmap remap" : 0;
}

/* brk: grown by 1, 3 and 60 pages, each growth read; lowered back; grown 16 pages again and read */
static const char *zc_brk(struct zc *z) {
    static const U grow[] = { 1, 3, 60 };
    U b0 = (U)brk_to(0), lo = page_up(b0), at = lo;
    for (U i = 0; i < sizeof grow / sizeof grow[0]; i++) {
        U to = at + grow[i] * ZC_PAGE;
        if ((U)brk_to(to) != to) return "brk up";
        zc_scan(z, at, to);
        zc_fill(at, to, ~0ul);
        at = to;
    }
    if ((U)brk_to(b0) != b0) return "brk back";
    if ((U)brk_to(lo + 16 * ZC_PAGE) != lo + 16 * ZC_PAGE) return "brk again";
    zc_scan(z, lo, lo + 16 * ZC_PAGE);
    return (U)brk_to(b0) != b0 ? "brk back again" : 0;
}

/* reuse: 64 pages filled and unmapped, then mapped again at the same address (MAP_FIXED) and read; four rounds */
static const char *zc_reuse(struct zc *z) {
    U n = 64 * ZC_PAGE;
    for (int r = 0; r < 4; r++) {
        U m = (U)map(n, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret((L)m)) return "mmap";
        zc_fill(m, m + n, ~0ul);
        if (zc_unmap(m, n)) return "munmap";
        if ((U)sc6(NR_MMAP, (L)m, (L)n, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0) != m) return "mmap again";
        zc_scan(z, m, m + n);
        zc_fill(m, m + n, ~0ul);
        if (zc_unmap(m, n)) return "munmap again";
    }
    return 0;
}

/* dontneed: 16 eager pages filled, given MADV_DONTNEED (zeroed in place), read */
static const char *zc_dontneed(struct zc *z) {
    U n = 16 * ZC_PAGE, m = (U)map(n, PROT_RW, MAP_PRIVATE_ANON);
    if (failed_ret((L)m)) return "mmap";
    zc_fill(m, m + n, ~0ul);
    if (sc(NR_MADVISE, m, n, ZC_DONTNEED)) return "madvise";
    zc_scan(z, m, m + n);
    return zc_unmap(m, n) ? "munmap" : 0;
}

static U zc_num(const char *s) { U v = 0; for (; *s >= '0' && *s <= '9'; s++) v = v * 10 + (U)(*s - '0'); return v; }
static int zc_step(const char *name, U w, const char *(*fn)(struct zc *)) {
    struct zc z = { 0, 0, 0, 0 };
    const char *why = fn(&z);
    zc_say(name, w, &z, why);
    return why != 0;
}

/* the exec'd image (`smpprobe zerocheck-child W`): its bss read first, then the steps; exit 5, or 6 when a step failed */
static void zc_child(U *sp) {
    struct zc z = { 0, 0, 0, 0 };
    zc_scan(&z, (U)_edata, page_up((U)_end));
    if (z.bad) zc_zero((U)_edata, page_up((U)_end)); /* so the steps run as with good pages */
    __asm__ volatile("" ::: "memory"); /* no store below moved above the reads */
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
    envp = argv + argc + 1;
    stack_top = stack_top_of(envp);
    U w = argc > 2 ? zc_num(argv[2]) : 0;
    zc_say("bss", w, &z, 0);
    int failed = zc_step("stack", w, zc_stack);
    failed |= zc_step("mmap", w, zc_mmap);
    failed |= zc_step("brk", w, zc_brk);
    failed |= zc_step("reuse", w, zc_reuse);
    failed |= zc_step("dontneed", w, zc_dontneed);
    exit_group(failed ? 6 : 5);
}

static void row_zerocheck(void) {
    U n = started_cpus > 0 ? (U)started_cpus : 1;
    if (n > ZC_WORKERS) n = ZC_WORKERS;
    struct ln l; l.n = 0;
    ls(&l, "SMP-ZERO start pid "); lsd(&l, getpid()); ls(&l, " workers "); ld(&l, n); le(&l);
    zc_say("bss", 0, &zc_init, 0);
    sc(NR_GETPPID, ZERO_REPORT, 0, 0);
    L pid[ZC_WORKERS];
    for (U w = 1; w <= n; w++) {
        L c = fork();
        if (c == 0) {
            char num[4] = { (char)('0' + w / 10), (char)('0' + w % 10), 0, 0 };
            char *argv[] = { "/bin/smpprobe", "zerocheck-child", w < 10 ? num + 1 : num, 0 };
            sc(NR_EXECVE, argv[0], argv, envp);
            exit_group(66);
        }
        pid[w - 1] = c;
    }
    for (U w = 1; w <= n; w++) {
        int st = 0;
        L r = pid[w - 1] > 0 ? wait4(pid[w - 1], &st, 0, 0) : pid[w - 1];
        if (r != pid[w - 1] || st != 5 << 8) {
            l.n = 0; ls(&l, "SMP-ZERO worker "); ld(&l, w); ls(&l, " pid "); lsd(&l, pid[w - 1]); ls(&l, " status ");
            lx(&l, (U)(unsigned)st); ls(&l, " wait "); lsd(&l, r); le(&l);
        }
    }
    sc(NR_GETPPID, ZERO_REPORT, 0, 0);
    say("SMP-ZERO done");
}
