/* vmprobe -- what fork, exec and anonymous memory cost a process, in frames and minor faults (tests/mpx6-vm).
 *
 * A freestanding static x86-64 program: raw Linux system calls and no C library, so the counts are the kernel's
 * alone (a C library's start-up maps, touches and allocates on its own) and one binary runs unchanged on PAX and on
 * Linux. Every line is `VM <row> key=value ...`; tests/mpx6-vm.d/rows.py reads them. The figures are counts:
 * free memory (/proc/meminfo's MemFree, KiB), the resident set (/proc/self/status's VmRSS, KiB) and getrusage's
 * ru_minflt. Cycles are rdtsc deltas: a shape under emulation, a time only on hardware or under KVM.
 *
 *   vmprobe base                 the process at rest
 *   vmprobe touch MIB [nores]    map MIB of anonymous memory (MAP_NORESERVE with `nores`), then touch a byte a page
 *   vmprobe fork MIB N           MIB touched, then N forks; each child reports the free memory its start took
 *   vmprobe exec PATH N          N rounds of fork, execve(PATH hold FD KIB), wait
 *   vmprobe hold FD KIB          (the exec'd image) write KIB less this moment's MemFree, and VmRSS, to FD
 *   vmprobe faults PATH KIB N    N rounds of fork, execve(PATH deep FD KIB), wait: an exec'd image's stack faults
 *   vmprobe deep FD KIB          (the exec'd image) touch KIB of stack below its frame, a page at a time; write the
 *                                MemFree it took, its minor faults and the touch's cycles to FD
 *   vmprobe churn KIB N          N rounds of a KIB mapping, a touch of each page, munmap
 *   vmprobe unmapcost KIB N R1 R2  one KIB munmap's cycles with R1 and with R2 MiB resident beside it: N rounds a
 *                                size, three passes in turn, the median of each and their ratio
 *   vmprobe waitcost N           N FUTEX_WAITs answered -EAGAIN with a 1 ms relative timeout and N with none: the
 *                                median cycles of each, their difference (the timeout's reckoning), CPUID's invariant TSC
 *   vmprobe stacks KIB N         N rounds of a task stack: MAP_NORESERVE KIB, a 64 KiB PROT_NONE guard at its foot,
 *                                its top page touched, munmap
 *   vmprobe deepstack PATH       a fresh image's stack used to the end: one child recursing until it dies, one with
 *                                a SIGSEGV handler on an alternate stack (what the touches took, si_code, the depth)
 *   vmprobe dig FD               (the exec'd image) recurse in page-long frames until killed, each level's depth to FD
 *   vmprobe digalt FD            (the exec'd image) the same with the handler; it writes its figures to FD, exits 3
 *   vmprobe farstack PATH        a fresh image's first stack touch 1,008 KiB below the top, and one 1,040 KiB below
 *   vmprobe far FD KIB           (the exec'd image) one write KIB below the stack's top; the MemFree it took to FD
 *   vmprobe forkstack PATH       a fresh image forking with a few stack pages used: what a fork copies of the stack,
 *                                what it promises, CLONE_CHILD_SETTID into a stack page not yet touched
 *   vmprobe vforkstack PATH      a fresh image's vfork-style child using 16 pages of its parent's stack
 *   vmprobe remapstack PATH      a fresh image's three mremaps of its own stack range, none allowed to move it
 *   vmprobe zero                 every byte of the stack below the frame and of an unwritten bss buffer read as 0
 *   vmprobe commit PATH          (PAX only) the stack's promise against memory filled to the floor (tests/mpx6-vm's
 *                                own boot): an exec refused at the call, a child whose every stack touch succeeds
 *   vmprobe await RFD WFD        (commit's exec'd child) wait for EOF on RFD, then touch every page of its stack
 *   vmprobe nop                  exit at once
 *
 * The top of the stack is the page above the highest byte of the argument, environment and AT_EXECFN strings (each
 * kernel puts them at the top); the stack's reach is the 1 MiB below it (PAX's fixed limit; the rows that compare
 * lower their soft RLIMIT_STACK to 1 MiB first, so Linux's reach is the same). Children meant to die clear their
 * dumpable flag, so no core file is written on a Linux host. MemAvailable is read beside MemFree: on PAX their
 * difference is the frames promised to stacks not yet touched (none before the stack is charged).
 *
 * Built with PAD_MIB=n (tools/mkvmprobe's vp1, vp4, vp16), the image carries n MiB more initialized data that
 * nothing touches: an exec of a larger program.
 *
 * Written from the man pages of mmap(2), munmap(2), mprotect(2), fork(2), execve(2), wait4(2), pipe(2),
 * getrusage(2), proc(5), clone(2), vfork(2), sigaction(2), sigaltstack(2), getrlimit(2), prctl(2), uname(2) and
 * getauxval(3), and the x86-64 psABI's system call convention and initial stack. No kernel's or C library's source. */

typedef unsigned long u64;
typedef long i64;

#ifndef PAD_MIB
#define PAD_MIB 0
#endif
#if PAD_MIB > 0
__attribute__((used)) static volatile unsigned char pad[PAD_MIB << 20] = {1, 2, 3};
#endif

/* The compiler may call these for an array's initializer. */
void *memset(void *d, int c, unsigned long n) { unsigned char *p = d; while (n--) *p++ = (unsigned char)c; return d; }
void *memcpy(void *d, const void *s, unsigned long n) { unsigned char *p = d; const unsigned char *q = s; while (n--) *p++ = *q++; return d; }

static i64 sys6(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f) {
    i64 r;
    register i64 r10 __asm__("r10") = d;
    register i64 r8 __asm__("r8") = e;
    register i64 r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory");
    return r;
}
#define SYS(n, a, b, c) sys6(n, (i64)(a), (i64)(b), (i64)(c), 0, 0, 0)

enum { S_READ = 0, S_WRITE = 1, S_OPEN = 2, S_CLOSE = 3, S_MMAP = 9, S_MPROTECT = 10, S_MUNMAP = 11,
       S_RT_SIGACTION = 13, S_PIPE = 22, S_GETPID = 39, S_CLONE = 56, S_FORK = 57, S_EXECVE = 59, S_WAIT4 = 61,
       S_UNAME = 63, S_GETRUSAGE = 98, S_SIGALTSTACK = 131, S_PRCTL = 157, S_EXIT_GROUP = 231, S_PRLIMIT64 = 302,
       S_NANOSLEEP = 35, S_KILL = 62, S_GETPPID = 110, S_PIPE2 = 293, S_MREMAP = 25, S_FUTEX = 202 };
enum { PROT_NONE = 0, PROT_RW = 3, MAP_PRIVATE = 2, MAP_FIXED = 0x10, MAP_ANON = 0x20, MAP_NORESERVE = 0x4000 };
#define CLONE_VM 0x100UL
#define CLONE_VFORK 0x4000UL
#define CLONE_CHILD_SETTID 0x01000000UL
#define SIGCHLD 17
#define SIGSEGV 11
#define SA_SIGINFO 0x4UL
#define SA_RESTORER 0x04000000UL
#define SA_ONSTACK 0x08000000UL
#define RLIMIT_STACK 3
#define PR_SET_DUMPABLE 4
#define AT_EXECFN 31
#define REACH (1UL << 20)

static u64 rdtsc(void) {
    unsigned lo, hi;
    __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi));
    return ((u64)hi << 32) | lo;
}

static u64 slen(const char *s) { u64 n = 0; while (s[n]) n++; return n; }
static char obuf[512];
static u64 olen;
static void put(const char *s) { while (*s && olen < sizeof obuf - 1) obuf[olen++] = *s++; }
static void putu(u64 v) {
    char t[24];
    int i = 0;
    do { t[i++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (i) { char c[2] = {t[--i], 0}; put(c); }
}
static void puti(i64 v) { if (v < 0) { put("-"); putu((u64)-v); } else putu((u64)v); }
static void kv(const char *k, i64 v) { put(" "); put(k); put("="); puti(v); }
static void kvs(const char *k, const char *v) { put(" "); put(k); put("="); put(v); }
static void begin(const char *row) { olen = 0; put("VM "); put(row); }
static void end(void) { put("\n"); SYS(S_WRITE, 1, obuf, olen); olen = 0; }
static void say(const char *s) { SYS(S_WRITE, 1, s, slen(s)); }

static u64 atou(const char *s) { u64 v = 0; while (*s >= '0' && *s <= '9') v = v * 10 + (u64)(*s++ - '0'); return v; }
static int digits(const char *s) { if (!*s) return 0; while (*s >= '0' && *s <= '9') s++; return !*s; }
static int same(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }
static const char *base_name(const char *p) { const char *b = p; while (*p) { if (*p == '/') b = p + 1; p++; } return b; }

static char rbuf[8192];
/* File `path` into rbuf: its length, or -1. */
static i64 slurp(const char *path) {
    i64 fd = SYS(S_OPEN, path, 0, 0);
    if (fd < 0) return -1;
    i64 n = 0, r;
    while (n < (i64)sizeof rbuf - 1 && (r = SYS(S_READ, fd, rbuf + n, sizeof rbuf - 1 - n)) > 0) n += r;
    SYS(S_CLOSE, fd, 0, 0);
    rbuf[n < 0 ? 0 : n] = 0;
    return n;
}
/* The number after `key` in rbuf's first n bytes (its first occurrence), or -1. */
static i64 find(i64 n, const char *key) {
    u64 kl = slen(key);
    for (i64 i = 0; i + (i64)kl <= n; i++) {
        u64 j = 0;
        while (j < kl && rbuf[i + j] == key[j]) j++;
        if (j == kl) {
            const char *p = rbuf + i + kl;
            while (*p == ' ' || *p == ':' || *p == '\t') p++;
            return (i64)atou(p);
        }
    }
    return -1;
}
/* The number after `key` in file `path` (its first occurrence), or -1. */
static i64 field(const char *path, const char *key) {
    i64 n = slurp(path);
    return n < 0 ? -1 : find(n, key);
}
static i64 memfree(void) { return field("/proc/meminfo", "MemFree"); }
/* MemFree, and MemAvailable into *avail, from one read of /proc/meminfo (-1 each when it cannot be read). */
static i64 mem2(i64 *avail) {
    i64 n = slurp("/proc/meminfo");
    *avail = n < 0 ? -1 : find(n, "MemAvailable");
    return n < 0 ? -1 : find(n, "MemFree");
}
static i64 rss(void) { return field("/proc/self/status", "VmRSS"); }
static i64 minflt(void) {
    i64 ru[18];
    for (int i = 0; i < 18; i++) ru[i] = 0;
    if (SYS(S_GETRUSAGE, 0, ru, 0) != 0) return -1;
    return ru[8]; /* struct rusage: two timevals (words 0-3), maxrss, ixrss, idrss, isrss (4-7), minflt */
}

static i64 map(u64 len, u64 flags, void **at) {
    i64 r = sys6(S_MMAP, 0, (i64)len, PROT_RW, (i64)(MAP_PRIVATE | MAP_ANON | flags), -1, 0);
    if (r < 0 && r > -4096) return r;
    *at = (void *)r;
    return 0;
}
static void touch(volatile unsigned char *p, u64 len) { for (u64 o = 0; o < len; o += 4096) p[o] = 1; }

static void row_base(void) {
    i64 a, m = mem2(&a);
    begin("base"); kv("memfree_kib", m); kv("memavail_kib", a); kv("rss_kib", rss()); kv("minflt", minflt()); end();
}

static void row_touch(u64 mib, int nores) {
    u64 len = mib << 20;
    void *v = 0;
    i64 m0 = memfree(), f0 = minflt();
    u64 t0 = rdtsc();
    i64 e = map(len, nores ? MAP_NORESERVE : 0, &v);
    u64 t1 = rdtsc();
    begin("touch");
    kv("mib", (i64)mib);
    kvs("kind", nores ? "nores" : "eager");
    if (e) { kv("refused", 1); kv("errno", e); end(); return; }
    i64 m1 = memfree(), f1 = minflt();
    u64 t2 = rdtsc();
    touch(v, len);
    u64 t3 = rdtsc();
    i64 m2 = memfree(), f2 = minflt();
    SYS(S_MUNMAP, v, len, 0);
    i64 m3 = memfree();
    kv("map_drop_kib", m0 - m1); kv("touch_drop_kib", m1 - m2); kv("unmap_back_kib", m3 - m2);
    kv("map_minflt", f1 - f0); kv("touch_minflt", f2 - f1);
    kv("map_cycles", (i64)(t1 - t0)); kv("touch_cycles", (i64)(t3 - t2));
    end();
}

static void row_fork(u64 mib, u64 n) {
    u64 len = mib << 20;
    void *v = 0;
    begin("fork");
    kv("mib", (i64)mib); kv("n", (i64)n);
    if (len) {
        i64 e = map(len, 0, &v);
        if (e) { kv("refused", 1); kv("errno", e); end(); return; }
        touch(v, len);
    }
    int pfd[2];
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    u64 best = ~0UL, sum = 0;
    i64 rep[3] = {-1, -1, -1};
    for (u64 i = 0; i < n; i++) {
        i64 before = memfree();
        u64 t0 = rdtsc();
        i64 pid = SYS(S_FORK, 0, 0, 0);
        if (pid == 0) {
            i64 r[3] = {before - memfree(), minflt(), rss()};
            SYS(S_WRITE, pfd[1], r, sizeof r);
            SYS(S_EXIT_GROUP, 0, 0, 0);
        }
        if (pid < 0) { kv("refused", 1); kv("errno", pid); end(); return; }
        int st = 0;
        SYS(S_WAIT4, pid, &st, 0);
        u64 t1 = rdtsc();
        i64 r[3];
        if (SYS(S_READ, pfd[0], r, sizeof r) == (i64)sizeof r) { rep[0] = r[0]; rep[1] = r[1]; rep[2] = r[2]; }
        u64 d = t1 - t0;
        sum += d;
        if (d < best) best = d;
    }
    kv("child_drop_kib", rep[0]); kv("child_minflt", rep[1]); kv("child_rss_kib", rep[2]);
    kv("cycles_min", (i64)best); kv("cycles_mean", (i64)(sum / (n ? n : 1)));
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
    if (len) SYS(S_MUNMAP, v, len, 0);
}

static void decimal(char *dst, u64 v) {
    char t[24];
    int i = 0, k = 0;
    do { t[i++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (i) dst[k++] = t[--i];
    dst[k] = 0;
}

static void row_exec(const char *path, u64 n) {
    int pfd[2];
    begin("exec");
    kvs("image", base_name(path)); kv("n", (i64)n);
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    u64 best = ~0UL, sum = 0;
    i64 rep[3] = {-1, -1, -1};
    for (u64 i = 0; i < n; i++) {
        i64 before = memfree();
        char fds[24], befs[24];
        decimal(fds, (u64)pfd[1]);
        decimal(befs, (u64)(before < 0 ? 0 : before));
        char *argv[] = {(char *)path, "hold", fds, befs, 0};
        char *envp[] = {0};
        u64 t0 = rdtsc();
        i64 pid = SYS(S_FORK, 0, 0, 0);
        if (pid == 0) {
            SYS(S_EXECVE, path, argv, envp);
            SYS(S_EXIT_GROUP, 127, 0, 0);
        }
        if (pid < 0) { kv("refused", 1); kv("errno", pid); end(); return; }
        int st = 0;
        SYS(S_WAIT4, pid, &st, 0);
        u64 t1 = rdtsc();
        if (st != 0) { kv("refused", 1); kv("status", st); end(); return; }
        i64 r[3];
        if (SYS(S_READ, pfd[0], r, sizeof r) == (i64)sizeof r) { rep[0] = r[0]; rep[1] = r[1]; rep[2] = r[2]; }
        u64 d = t1 - t0;
        sum += d;
        if (d < best) best = d;
    }
    kv("child_drop_kib", rep[0]); kv("child_rss_kib", rep[1]); kv("child_promised_kib", rep[2]);
    kv("cycles_min", (i64)best); kv("cycles_mean", (i64)(sum / (n ? n : 1)));
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
}

/* KIB of stack below the caller, touched once: each level a frame of its own about a page long, written at both ends;
 * the write after the call keeps every level's frame alive (no tail call). The array's address goes to an empty asm
 * that may read all memory: a local array whose address never escapes may be split into the few bytes it uses,
 * which would leave the frame eight bytes long. */
static void dig(u64 levels) {
    unsigned char page[4000];
    page[0] = 1;
    page[sizeof page - 1] = 1;
    __asm__ volatile("" : : "r"(page) : "memory");
    if (levels) dig(levels - 1);
    page[1] = 2;
    __asm__ volatile("" : : "r"(page) : "memory");
}

static void row_faults(const char *path, u64 kib, u64 n) {
    int pfd[2];
    begin("faults");
    kv("kib", (i64)kib); kv("n", (i64)n);
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    u64 best = ~0UL;
    i64 rep[2] = {-1, -1};
    for (u64 i = 0; i < n; i++) {
        char fds[24], kibs[24];
        decimal(fds, (u64)pfd[1]);
        decimal(kibs, kib);
        char *argv[] = {(char *)path, "deep", fds, kibs, 0};
        char *envp[] = {0};
        i64 pid = SYS(S_FORK, 0, 0, 0);
        if (pid == 0) {
            SYS(S_EXECVE, path, argv, envp);
            SYS(S_EXIT_GROUP, 127, 0, 0);
        }
        if (pid < 0) { kv("refused", 1); kv("errno", pid); end(); return; }
        int st = 0;
        SYS(S_WAIT4, pid, &st, 0);
        if (st != 0) { kv("refused", 1); kv("status", st); end(); return; }
        i64 r[3];
        if (SYS(S_READ, pfd[0], r, sizeof r) == (i64)sizeof r) {
            rep[0] = r[0];
            rep[1] = r[1];
            if ((u64)r[2] < best) best = (u64)r[2];
        }
    }
    kv("stack_drop_kib", rep[0]); kv("stack_minflt", rep[1]); kv("touch_cycles", (i64)best);
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
}

static void row_churn(u64 kib, u64 n) {
    i64 m0 = memfree(), err = 0;
    u64 refused = 0;
    for (u64 i = 0; i < n; i++) {
        void *v = 0;
        i64 e = map(kib << 10, 0, &v);
        if (e) { if (!refused) err = e; refused++; continue; }
        touch(v, kib << 10);
        SYS(S_MUNMAP, v, kib << 10, 0);
    }
    begin("churn");
    kv("kib", (i64)kib); kv("n", (i64)n); kv("refused", (i64)refused); kv("errno", err);
    kv("memfree_drift_kib", m0 - memfree()); kv("rss_kib", rss());
    end();
}

/* unmapcost KIB N R1 R2: what one munmap of KIB costs with R1 MiB and with R2 MiB of anonymous memory resident beside
   the probe. Each pass maps and touches R MiB, then N rounds of a KIB mapping, a touch of each of its pages and its
   munmap, the munmap alone timed; three passes, R1 and R2 in turn, so a drift of the host falls on both; the median of
   each size's 3N in cycles, and R2's over R1's in hundredths. A munmap whose cost grows with the resident set (a walk
   of the whole space) shows as a ratio above 100. */
#define UC_MAX 4096
static u64 uc_median(u64 *a, u64 n) {
    for (u64 gap = n / 2; gap > 0; gap /= 2) /* Shell's sort, in place */
        for (u64 i = gap; i < n; i++)
            for (u64 j = i; j >= gap && a[j - gap] > a[j]; j -= gap) { u64 t = a[j]; a[j] = a[j - gap]; a[j - gap] = t; }
    return n ? a[n / 2] : 0;
}
static void row_unmapcost(u64 kib, u64 n, u64 r1, u64 r2) {
    u64 rs[2] = {r1, r2}, got[2] = {0, 0}, *cyc[2];
    i64 err = 0;
    u64 refused = 0;
    if (n > UC_MAX) n = UC_MAX;
    void *buf = 0; /* the samples, mapped here: the image keeps its size */
    i64 e0 = map(2 * 3 * n * sizeof(u64), 0, &buf);
    if (e0) { begin("unmapcost"); kv("refused", 1); kv("errno", e0); end(); return; }
    cyc[0] = (u64 *)buf;
    cyc[1] = cyc[0] + 3 * n;
    for (u64 pass = 0; pass < 3; pass++) {
        for (int k = 0; k < 2; k++) {
            void *bg = 0;
            i64 e = map(rs[k] << 20, 0, &bg);
            if (e) { if (!refused) err = e; refused++; continue; }
            touch(bg, rs[k] << 20);
            for (u64 i = 0; i < n; i++) {
                void *v = 0;
                if ((e = map(kib << 10, 0, &v))) { if (!refused) err = e; refused++; break; }
                touch(v, kib << 10);
                u64 t0 = rdtsc();
                SYS(S_MUNMAP, v, kib << 10, 0);
                cyc[k][got[k]++] = rdtsc() - t0;
            }
            SYS(S_MUNMAP, bg, rs[k] << 20, 0);
        }
    }
    u64 c1 = uc_median(cyc[0], got[0]), c2 = uc_median(cyc[1], got[1]);
    SYS(S_MUNMAP, buf, 2 * 3 * n * sizeof(u64), 0);
    begin("unmapcost");
    kv("kib", (i64)kib); kv("n", (i64)n); kv("r1_mib", (i64)r1); kv("r2_mib", (i64)r2);
    kv("refused", (i64)refused); kv("errno", err);
    kv("r1_cycles", (i64)c1); kv("r2_cycles", (i64)c2); kv("ratio_x100", c1 ? (i64)(c2 * 100 / c1) : -1);
    end();
}

/* waitcost N: what reckoning a relative timeout adds to a system call: N FUTEX_WAITs on a word that does not hold the
   value asked (-EAGAIN, answered after the kernel has reckoned the timeout's end), each with a 1 ms relative timeout,
   and N with none, in turn; the median cycles of each, their difference, and whether CPUID says the TSC is invariant
   (leaf 0x80000007, EDX bit 8: a kernel may reckon from the TSC only then). */
#define FUTEX_WAIT_PRIVATE 128
static u64 tsc_invariant(void) {
    unsigned a = 0x80000000u, b, c = 0, d;
    __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    if (a < 0x80000007u) return 0;
    a = 0x80000007u; c = 0;
    __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    return (d >> 8) & 1;
}
static void row_waitcost(u64 n) {
    if (n > UC_MAX) n = UC_MAX;
    void *buf = 0;
    i64 e0 = map(2 * n * sizeof(u64), 0, &buf);
    if (e0) { begin("waitcost"); kv("refused", 1); kv("errno", e0); end(); return; }
    u64 *timed = (u64 *)buf, *plain = timed + n, refused = 0;
    static volatile int word = 1;
    i64 ts[2] = {0, 1000000};
    for (u64 i = 0; i < n; i++) {
        u64 t0 = rdtsc();
        i64 r = sys6(S_FUTEX, (i64)&word, FUTEX_WAIT_PRIVATE, 0, (i64)ts, 0, 0);
        u64 t1 = rdtsc();
        i64 q = sys6(S_FUTEX, (i64)&word, FUTEX_WAIT_PRIVATE, 0, 0, 0, 0);
        u64 t2 = rdtsc();
        if (r != -11 || q != -11) refused++;
        timed[i] = t1 - t0;
        plain[i] = t2 - t1;
    }
    u64 ct = uc_median(timed, n), cp = uc_median(plain, n);
    SYS(S_MUNMAP, buf, 2 * n * sizeof(u64), 0);
    begin("waitcost");
    kv("n", (i64)n); kv("invariant", (i64)tsc_invariant()); kv("refused", (i64)refused);
    kv("timed_cycles", (i64)ct); kv("untimed_cycles", (i64)cp); kv("delta_cycles", (i64)ct - (i64)cp);
    end();
}

static void row_stacks(u64 kib, u64 n) {
    i64 m0 = memfree(), err = 0;
    u64 refused = 0, eager = 0;
    for (u64 i = 0; i < n; i++) {
        void *v = 0;
        i64 b = memfree();
        i64 e = map(kib << 10, MAP_NORESERVE, &v);
        if (e) { if (!refused) err = e; refused++; continue; }
        if (b - memfree() > (i64)(kib / 2)) eager++; /* backed at the call, not at the touch */
        SYS(S_MPROTECT, v, 65536, PROT_NONE);
        touch((volatile unsigned char *)v + (kib << 10) - 4096, 4096);
        SYS(S_MUNMAP, v, kib << 10, 0);
    }
    begin("stacks");
    kv("kib", (i64)kib); kv("n", (i64)n); kv("refused", (i64)refused); kv("errno", err); kv("eager", (i64)eager);
    kv("memfree_drift_kib", m0 - memfree()); kv("rss_kib", rss());
    end();
}

/* ---- The stack: its top, its reach, and what touching it takes (the kernel PR that charges an exec's stack at the
 * call and backs it at first touch reads these). ---- */

static u64 stack_top;
/* The page above the highest byte of the strings the kernel put at the top of the stack (argv's, envp's and the path
 * AT_EXECFN names). */
static void find_top(u64 *sp) {
    u64 argc = sp[0], hi = 0;
    char **v = (char **)(sp + 1);
    for (u64 i = 0; i < argc; i++) { u64 e = (u64)v[i] + slen(v[i]) + 1; if (e > hi) hi = e; }
    char **e = v + argc + 1;
    while (*e) { u64 x = (u64)*e + slen(*e) + 1; if (x > hi) hi = x; e++; }
    for (u64 *aux = (u64 *)(e + 1); aux[0]; aux += 2)
        if (aux[0] == AT_EXECFN && aux[1]) { u64 x = aux[1] + slen((const char *)aux[1]) + 1; if (x > hi) hi = x; }
    stack_top = (hi + 4095) & ~4095UL;
}
static u64 pages_from_top(u64 low) { return (stack_top - (low & ~4095UL)) / 4096; }

/* The soft stack limit lowered to the reach (PAX's is fixed at 1 MiB and answers -EPERM; nothing to do there). */
static void stack_limit(void) {
    u64 old[2] = {0, 0};
    if (sys6(S_PRLIMIT64, 0, RLIMIT_STACK, 0, (i64)old, 0, 0) != 0) return;
    if (old[0] == REACH) return;
    u64 lim[2] = {REACH, old[1]};
    sys6(S_PRLIMIT64, 0, RLIMIT_STACK, (i64)lim, 0, 0, 0);
}
static void no_core(void) { sys6(S_PRCTL, PR_SET_DUMPABLE, 0, 0, 0, 0, 0); }

/* sink: a frame about a page long a level, written at both ends, `levels` deep. Each level leaves its frame's lowest
 * address in dlow and, when sink_fd is a descriptor, writes its depth below the top there with a `syscall` of its
 * own (no call: a level near the end of the stack touches nothing below its frame before its write). */
static volatile u64 dlow, ddepth;
static i64 sink_fd = -1;
static void sink(u64 levels) {
    unsigned char page[4000];
    page[0] = 1;
    page[sizeof page - 1] = 1;
    __asm__ volatile("" : : "r"(page) : "memory");
    dlow = (u64)page;
    if (sink_fd >= 0) {
        ddepth = stack_top - (u64)page;
        i64 r;
        __asm__ volatile("syscall" : "=a"(r) : "a"((i64)S_WRITE), "D"(sink_fd), "S"(&ddepth), "d"(8L)
                         : "rcx", "r11", "memory");
    }
    if (levels) sink(levels - 1);
    page[1] = 2;
    __asm__ volatile("" : : "r"(page) : "memory");
}

/* vfork_exec(path, argv, envp): a vfork-style child (CLONE_VM|CLONE_VFORK, on this stack) that execs; the caller
 * resumes when it has, with its pid. An execve that fails leaves its answer in vfork_errno (shared memory) and the
 * child exits 0. vfork_dig(levels): a vfork-style child that runs vfork_child(levels) below the caller's frame. The
 * child of either writes nothing at or above the caller's stack pointer. vfork_cut(addr): a vfork-style child that
 * asks munmap(addr, 4096) and leaves the answer in vfork_errno, touching no memory but that word. */
volatile i64 vfork_errno;
volatile u64 vlow;
__attribute__((used, noreturn)) void vfork_child(u64 levels) {
    sink(levels);
    vlow = dlow;
    SYS(S_EXIT_GROUP, 0, 0, 0);
    for (;;) {}
}
i64 vfork_exec(const char *path, char **argv, char **envp);
i64 vfork_dig(u64 levels);
i64 vfork_cut(u64 addr);
__asm__(".text\n"
        ".globl vfork_exec\nvfork_exec:\n"
        "\tpush %rbx\n\tpush %r12\n\tpush %r13\n"
        "\tmov %rdi, %rbx\n\tmov %rsi, %r12\n\tmov %rdx, %r13\n"
        "\tmov $56, %eax\n\tmov $0x4111, %edi\n\txor %esi, %esi\n\txor %edx, %edx\n\txor %r10d, %r10d\n"
        "\txor %r8d, %r8d\n\tsyscall\n"
        "\ttest %rax, %rax\n\tjnz 1f\n"
        "\tmov $59, %eax\n\tmov %rbx, %rdi\n\tmov %r12, %rsi\n\tmov %r13, %rdx\n\tsyscall\n"
        "\tmov %rax, vfork_errno(%rip)\n"
        "\tmov $231, %eax\n\txor %edi, %edi\n\tsyscall\n\thlt\n"
        "1:\tpop %r13\n\tpop %r12\n\tpop %rbx\n\tret\n"
        ".globl vfork_dig\nvfork_dig:\n"
        "\tpush %rbx\n\tmov %rdi, %rbx\n"
        "\tmov $56, %eax\n\tmov $0x4111, %edi\n\txor %esi, %esi\n\txor %edx, %edx\n\txor %r10d, %r10d\n"
        "\txor %r8d, %r8d\n\tsyscall\n"
        "\ttest %rax, %rax\n\tjnz 2f\n"
        "\tsub $256, %rsp\n\tand $-16, %rsp\n\tmov %rbx, %rdi\n\tcall vfork_child\n\thlt\n"
        "2:\tpop %rbx\n\tret\n"
        ".globl vfork_cut\nvfork_cut:\n"
        "\tpush %rbx\n\tmov %rdi, %rbx\n"
        "\tmov $56, %eax\n\tmov $0x4111, %edi\n\txor %esi, %esi\n\txor %edx, %edx\n\txor %r10d, %r10d\n"
        "\txor %r8d, %r8d\n\tsyscall\n"
        "\ttest %rax, %rax\n\tjnz 3f\n"
        "\tmov $11, %eax\n\tmov %rbx, %rdi\n\tmov $4096, %esi\n\tsyscall\n"
        "\tmov %rax, vfork_errno(%rip)\n"
        "\tmov $231, %eax\n\txor %edi, %edi\n\tsyscall\n\thlt\n"
        "3:\tpop %rbx\n\tret\n");

/* Fork and exec `path` with argv; the child's wait status. */
static int spawn(const char *path, char **argv) {
    char *envp[] = {0};
    i64 pid = SYS(S_FORK, 0, 0, 0);
    if (pid == 0) {
        SYS(S_EXECVE, path, argv, envp);
        SYS(S_EXIT_GROUP, 127, 0, 0);
    }
    if (pid < 0) return -1;
    int st = 0;
    SYS(S_WAIT4, pid, &st, 0);
    return st;
}

/* The handler on the alternate stack: what the touches took since the first one, and where they stopped. */
static i64 alt_fd, alt_m0;
static u64 alt_t0;
static void on_segv(int sig, void *info, void *uc) {
    (void)sig;
    (void)uc;
    i64 code = *(int *)((char *)info + 8);
    i64 a, m = mem2(&a);
    u64 t1 = rdtsc();
    i64 rep[5] = {code, alt_m0 - m, m < 0 || a < 0 ? -1 : m - a, (i64)(t1 - alt_t0), (i64)(stack_top - dlow)};
    SYS(S_WRITE, alt_fd, rep, sizeof rep);
    SYS(S_EXIT_GROUP, 3, 0, 0);
}
void restore_rt(void);
__asm__(".text\n.globl restore_rt\nrestore_rt:\n\tmov $15, %eax\n\tsyscall\n\thlt\n");

static int mode_dig(i64 fd) {
    no_core();
    sink_fd = fd;
    sink(1UL << 20);
    return 0; /* never: the stack ends first */
}

static int mode_digalt(i64 fd) {
    no_core();
    void *alt = 0;
    if (map(65536, 0, &alt)) return 4;
    touch(alt, 65536);
    u64 ss[3] = {(u64)alt, 0, 65536};
    if (SYS(S_SIGALTSTACK, ss, 0, 0) != 0) return 5;
    u64 act[4] = {(u64)on_segv, SA_SIGINFO | SA_ONSTACK | SA_RESTORER, (u64)restore_rt, 0};
    if (sys6(S_RT_SIGACTION, SIGSEGV, (i64)act, 0, 8, 0, 0) != 0) return 6;
    alt_fd = fd;
    i64 a;
    alt_m0 = mem2(&a);
    alt_t0 = rdtsc();
    sink(1UL << 20);
    return 0;
}

static void row_deepstack(const char *path) {
    stack_limit();
    int pfd[2];
    begin("deepstack");
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    char fds[24];
    decimal(fds, (u64)pfd[1]);
    char *av[] = {(char *)path, "dig", fds, 0};
    int st = spawn(path, av);
    /* Each level's depth, read into rbuf (no buffer of its own: the probe's image is counted by VM-EXEC-FRAMES). */
    i64 got = SYS(S_READ, pfd[0], rbuf, sizeof rbuf);
    u64 deep = 0;
    for (i64 i = 0; i < got / 8; i++) {
        u64 x;
        memcpy(&x, rbuf + 8 * i, 8);
        if (x > deep) deep = x;
    }
    /* The deepest page written, counted from the top (the reach's lowest is page 256). */
    kv("dig_status", st); kv("dig_levels", got / 8); kv("dig_pages", (i64)((deep + 4095) >> 12));
    char *bv[] = {(char *)path, "digalt", fds, 0};
    st = spawn(path, bv);
    i64 r[5] = {-1, -1, -1, -1, -1};
    if (st == 3 << 8) SYS(S_READ, pfd[0], r, sizeof r);
    kv("alt_status", st); kv("si_code", r[0]); kv("touch_kib", r[1]); kv("promised_kib", r[2]);
    kv("touch_cycles", r[3]); kv("alt_pages", r[4] < 0 ? -1 : (r[4] + 4095) >> 12);
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
}

static int mode_far(i64 fd, u64 kib) {
    no_core();
    i64 m0 = memfree();
    *(volatile unsigned char *)(stack_top - (kib << 10)) = 1;
    i64 rep[1] = {m0 - memfree()};
    SYS(S_WRITE, fd, rep, sizeof rep);
    return 0;
}

static void row_farstack(const char *path) {
    stack_limit();
    int pfd[2];
    begin("farstack");
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    char fds[24];
    decimal(fds, (u64)pfd[1]);
    char *av[] = {(char *)path, "far", fds, "1008", 0};
    int st = spawn(path, av);
    i64 drop = -1;
    if (st == 0) SYS(S_READ, pfd[0], &drop, sizeof drop);
    kv("near_status", st); kv("near_drop_kib", drop);
    char *bv[] = {(char *)path, "far", fds, "1040", 0};
    kv("far_status", spawn(path, bv));
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
}

/* A fork of a process whose stack holds a few touched pages: the tid word in a page not touched, what the copy took
 * for two depths of the parent's stack, what the child was promised, its own touches, and the promise given back. */
static int mode_forkstack(i64 fd) {
    i64 rep[11];
    for (int i = 0; i < 11; i++) rep[i] = -1;
    int pfd[2];
    if (SYS(S_PIPE, pfd, 0, 0) != 0) return 4;
    volatile int *ctid = (volatile int *)(stack_top - 16384);
    i64 pid = sys6(S_CLONE, (i64)(CLONE_CHILD_SETTID | SIGCHLD), 0, 0, (i64)ctid, 0, 0);
    if (pid == 0) SYS(S_EXIT_GROUP, *ctid == (int)SYS(S_GETPID, 0, 0, 0) ? 0 : 1, 0, 0);
    int st = -1;
    if (pid > 0) SYS(S_WAIT4, pid, &st, 0);
    rep[0] = pid > 0 && st == 0;
    sink(2);
    u64 pages0 = pages_from_top(dlow);
    i64 before = memfree();
    pid = SYS(S_FORK, 0, 0, 0);
    if (pid == 0) {
        i64 d = before - memfree();
        SYS(S_WRITE, pfd[1], &d, sizeof d);
        SYS(S_EXIT_GROUP, 0, 0, 0);
    }
    if (pid < 0) return 5;
    SYS(S_WAIT4, pid, &st, 0);
    SYS(S_READ, pfd[0], &rep[3], 8);
    sink(8);
    u64 low1 = dlow, pages1 = pages_from_top(low1);
    i64 a;
    before = mem2(&a);
    i64 q = before - a;
    pid = SYS(S_FORK, 0, 0, 0);
    if (pid == 0) {
        i64 ca, cm = mem2(&ca);
        i64 r[5] = {before - cm, (cm - ca) - q, -1, -1, -1};
        sink(16);
        i64 ca2, cm2 = mem2(&ca2);
        r[2] = dlow < low1 ? (i64)(((low1 & ~4095UL) - (dlow & ~4095UL)) / 4096) : 0;
        r[3] = cm - cm2;
        r[4] = (cm - ca) - (cm2 - ca2);
        SYS(S_WRITE, pfd[1], r, sizeof r);
        SYS(S_EXIT_GROUP, 0, 0, 0);
    }
    if (pid < 0) return 6;
    SYS(S_WAIT4, pid, &st, 0);
    SYS(S_READ, pfd[0], &rep[4], 5 * 8);
    i64 a2, m2 = mem2(&a2);
    rep[1] = (i64)pages0;
    rep[2] = (i64)pages1;
    rep[9] = (m2 - a2) - q;
    rep[10] = st;
    SYS(S_WRITE, fd, rep, sizeof rep);
    return 0;
}

static void row_forkstack(const char *path) {
    int pfd[2];
    begin("forkstack");
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    char fds[24];
    decimal(fds, (u64)pfd[1]);
    char *av[] = {(char *)path, "forkstack", fds, 0};
    i64 a, m = mem2(&a);
    int st = spawn(path, av);
    i64 a1, m1 = mem2(&a1);
    i64 r[11] = {-1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1};
    if (st == 0) SYS(S_READ, pfd[0], r, sizeof r);
    kv("settid_ok", r[0]); kv("pages0", r[1]); kv("pages1", r[2]); kv("d0_kib", r[3]); kv("d1_kib", r[4]);
    kv("qrise_kib", r[5]); kv("added", r[6]); kv("c_mdrop_kib", r[7]); kv("c_qdrop_kib", r[8]);
    kv("qback_kib", r[9]); kv("c_wait", r[10]); kv("p_wait", st); kv("outer_qback_kib", (m1 - a1) - (m - a));
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
}

/* A vfork-style child on this process's stack: the pages it added below this frame, what they took, its bytes in
 * each; then a second one's munmap of the reach's lowest page (never touched here, so promised and not backed): its
 * answer, and what MemFree and the promise moved across it. */
static int mode_vforkstack(i64 fd) {
    sink(2);
    u64 low0 = dlow;
    i64 a0, m0 = mem2(&a0);
    vlow = 0;
    i64 pid = vfork_dig(16);
    int st = -1;
    if (pid > 0) SYS(S_WAIT4, pid, &st, 0);
    i64 a1, m1 = mem2(&a1);
    u64 v = vlow, added = v && v < low0 ? ((low0 & ~4095UL) - (v & ~4095UL)) / 4096 : 0;
    i64 marks = added != 0;
    for (u64 pg = v & ~4095UL; added && pg < (low0 & ~4095UL); pg += 4096) {
        volatile u64 *w = (volatile u64 *)pg;
        int any = 0;
        for (int i = 0; i < 512 && !any; i++) any = w[i] != 0;
        if (!any) marks = 0;
    }
    vfork_errno = 1;
    i64 a2, m2 = mem2(&a2);
    i64 cpid = vfork_cut(stack_top - REACH);
    int cst = -1;
    if (cpid > 0) SYS(S_WAIT4, cpid, &cst, 0);
    i64 a3, m3 = mem2(&a3);
    i64 rep[8] = {(i64)added, m0 - m1, (m0 - a0) - (m1 - a1), marks, st, cpid > 0 && cst == 0 ? vfork_errno : 1,
                  m2 - m3, (m2 - a2) - (m3 - a3)};
    SYS(S_WRITE, fd, rep, sizeof rep);
    return 0;
}

/* Three mremaps of this image's own stack range, none with MREMAP_MAYMOVE: the reach's lowest page (never touched)
 * grown in place to two pages, its lowest two pages shrunk to one, the deepest page sink touched grown in place; their
 * answers, and what MemFree and the promise moved across the three. None moves a page the frames use, and none applies
 * on Linux either (the untouched pages lie outside its stack's mapping; the touched page has no room to grow). */
static int mode_remapstack(i64 fd) {
    sink(2);
    u64 low = stack_top - REACH, touched = dlow & ~4095UL;
    i64 a0, m0 = mem2(&a0);
    i64 lg = SYS(S_MREMAP, low, 4096, 8192);
    i64 ls = SYS(S_MREMAP, low, 8192, 4096);
    i64 tg = SYS(S_MREMAP, touched, 4096, 8192);
    i64 a1, m1 = mem2(&a1);
    i64 rep[5] = {lg, ls, tg, m0 - m1, (m0 - a0) - (m1 - a1)};
    SYS(S_WRITE, fd, rep, sizeof rep);
    return 0;
}

static void row_remapstack(const char *path) {
    int pfd[2];
    begin("remapstack");
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    char fds[24];
    decimal(fds, (u64)pfd[1]);
    char *av[] = {(char *)path, "remapstack", fds, 0};
    int st = spawn(path, av);
    i64 r[5] = {1, 1, 1, -1, -1};
    if (st == 0) SYS(S_READ, pfd[0], r, sizeof r);
    kv("low_grow", r[0]); kv("low_shrink", r[1]); kv("touched_grow", r[2]); kv("mdrop_kib", r[3]); kv("qdrop_kib", r[4]);
    kv("p_wait", st);
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
}

static void row_vforkstack(const char *path) {
    int pfd[2];
    begin("vforkstack");
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    char fds[24];
    decimal(fds, (u64)pfd[1]);
    char *av[] = {(char *)path, "vforkstack", fds, 0};
    int st = spawn(path, av);
    i64 r[8] = {-1, -1, -1, -1, -1, 1, -1, -1};
    if (st == 0) SYS(S_READ, pfd[0], r, sizeof r);
    kv("added", r[0]); kv("mdrop_kib", r[1]); kv("qdrop_kib", r[2]); kv("marks_ok", r[3]); kv("c_wait", r[4]);
    kv("p_wait", st); kv("cut", r[5]); kv("cut_mdrop_kib", r[6]); kv("cut_qback_kib", r[7]);
    end();
    SYS(S_CLOSE, pfd[0], 0, 0);
    SYS(S_CLOSE, pfd[1], 0, 0);
}

/* Every byte of the stack from 1 KiB below this frame to the reach's bottom, and of rbuf (bss, not yet written in
 * this process: run() comes here before anything reads a file), read as 0. */
static void row_zero(void) {
    u64 here = (u64)__builtin_frame_address(0);
    u64 from = (here - 1024) & ~7UL, bottom = stack_top - REACH, nz = 0, bnz = 0;
    for (u64 p = bottom; p < from; p += 8) nz += *(volatile u64 *)p != 0;
    for (u64 i = 0; i < sizeof rbuf; i++) bnz += ((volatile char *)rbuf)[i] != 0;
    begin("zero");
    kv("stack_kib", (i64)((from - bottom) >> 10)); kv("stack_nonzero", (i64)nz);
    kv("bss_kib", (i64)(sizeof rbuf >> 10)); kv("bss_nonzero", (i64)bnz);
    end();
}

/* commit's child: wait for EOF, then touch every page of the reach below this frame, each read as zero first. */
static int mode_await(i64 rfd, i64 wfd) {
    SYS(S_CLOSE, wfd, 0, 0);
    char c;
    while (SYS(S_READ, rfd, &c, 1) > 0) {}
    u64 here = (u64)__builtin_frame_address(0), bottom = stack_top - REACH;
    int bad = 0;
    for (u64 pg = bottom; pg + 4096 <= ((here - 1024) & ~4095UL); pg += 4096) {
        volatile u64 *w = (volatile u64 *)pg;
        for (int i = 0; i < 512; i++) bad |= w[i] != 0;
        w[0] = 1;
    }
    return bad ? 3 : 0;
}

/* commit's maps: an eager anonymous range each, kept in a table of their own (mapped first) for the unmapping. */
static u64 *chunks, nchunks;
static i64 put_chunk(u64 len) {
    void *v = 0;
    if (nchunks >= 1024) return -1;
    i64 e = map(len, 0, &v);
    if (e) return e;
    chunks[2 * nchunks] = (u64)v;
    chunks[2 * nchunks + 1] = len;
    nchunks++;
    return 0;
}
static void drop_chunk(void) { nchunks--; SYS(S_MUNMAP, chunks[2 * nchunks], chunks[2 * nchunks + 1], 0); }
static i64 fixed(u64 at) {
    i64 r = sys6(S_MMAP, (i64)at, 4096, PROT_RW, MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0);
    return r < 0 && r > -4096 ? r : 0;
}
static i64 avail(void) { i64 a; mem2(&a); return a; }

/* commit's watchdog, forked before the fill (while the row's process is small, so the copy is too): if the row has
 * not ended within `secs` it says so, then kills the waiting child (when the row has written its pid into the pipe)
 * and the row's process. Every second it reads the pipe without waiting: the child's pid, or EOF, which is the row
 * closing its end because it is done. Nothing it does needs a frame (a sleep, a read, a write to the console, kill),
 * so it acts at the floor too; and once the row's process is gone its mappings are freed by its end, and the waiting
 * child, whose pipe then has no writer, touches its stack and ends by itself. */
static i64 watchdog(u64 secs, int *wfd) {
    int p[2];
    if (SYS(S_PIPE2, p, 04000, 0) != 0) return -1; /* O_NONBLOCK */
    i64 parent = SYS(S_GETPID, 0, 0, 0);
    i64 pid = SYS(S_FORK, 0, 0, 0);
    if (pid != 0) {
        SYS(S_CLOSE, p[0], 0, 0);
        *wfd = p[1];
        return pid;
    }
    SYS(S_CLOSE, p[1], 0, 0);
    i64 child = 0;
    for (u64 i = 0; i < secs; i++) {
        u64 ts[2] = {1, 0};
        SYS(S_NANOSLEEP, ts, 0, 0);
        i64 got, r = SYS(S_READ, p[0], &got, sizeof got);
        if (r == (i64)sizeof got) child = got;
        if (r == 0 || SYS(S_GETPPID, 0, 0, 0) != parent) SYS(S_EXIT_GROUP, 0, 0, 0);
    }
    say("vmprobe: commit: the watchdog ended the row: it had not ended within its limit\n");
    if (child > 0) SYS(S_KILL, child, 9, 0);
    SYS(S_KILL, parent, 9, 0);
    SYS(S_EXIT_GROUP, 0, 0, 0);
    return 0;
}

/* The stack's promise against memory filled to the floor (PAX only: tests/mpx6-vm boots it in a guest of its own).
 * 1. eager maps until MemAvailable is under 1 MiB; a vfork-style child's exec of PATH is refused at the call, nothing
 *    changed; 2. a child exec'd (PATH await) and waiting; 3. eager maps until refused, ending in 4 KiB maps into holes
 *    of a page table kept since the start (one frame each), so that the refusal leaves nothing above the promises;
 *    four holes given back for the read of MemFree and MemAvailable, then taken again, and one more refused; 4. the
 *    child released: it touches its whole stack and exits. Each step says it has begun (`vmprobe: commit step N`)
 *    where memory is still free to say it, so a row cut short names where; a watchdog (above) bounds the whole row at
 *    COMMIT_SECS. */
#define COMMIT_SECS 300
static void row_commit(const char *path) {
    char un[400];
    for (int i = 0; i < 400; i++) un[i] = 0;
    SYS(S_UNAME, un, 0, 0);
    begin("commit");
    if (same(un, "Linux")) { kv("refused", 1); kvs("why", "linux"); end(); return; }
    sink(4); /* this process's own stack pages, touched before anything is read */
    void *tbl = 0, *hz = 0;
    if (map(16384, 0, &tbl) || map(65 * 4096, 0, &hz)) { kv("refused", 1); end(); return; }
    chunks = tbl;
    nchunks = 0;
    u64 holes = (u64)hz;
    SYS(S_MUNMAP, holes, 64 * 4096, 0); /* 64 holes; the page above them keeps their table */
    char *envp[] = {0};
    int wdw = -1;
    i64 wd = watchdog(COMMIT_SECS, &wdw);
    if (wd < 0) { kv("refused", 1); kvs("why", "watchdog"); end(); return; }
    /* 1 */
    say("vmprobe: commit step 1: eager maps to under 1 MiB available, then an exec\n");
    while (avail() >= 2048 && !put_chunk(1UL << 20)) {}
    while (avail() >= 1024 && !put_chunk(65536)) {}
    i64 a0, m0 = mem2(&a0);
    vfork_errno = 1;
    char *av1[] = {(char *)path, "nop", 0};
    i64 pid = vfork_exec(path, av1, envp);
    int st = -1;
    if (pid > 0) SYS(S_WAIT4, pid, &st, 0);
    i64 a1, m1 = mem2(&a1);
    kv("exec_avail_kib", a0); kv("exec_errno", pid > 0 ? vfork_errno : pid); kv("exec_wait", st);
    kv("exec_dfree_kib", m0 - m1); kv("exec_davail_kib", a0 - a1);
    /* 2 */
    say("vmprobe: commit step 2: a child exec'd to wait\n");
    while (nchunks && avail() < 3072) drop_chunk();
    int pfd[2];
    if (SYS(S_PIPE, pfd, 0, 0) != 0) { kv("refused", 1); end(); return; }
    char rs[24], ws[24];
    decimal(rs, (u64)pfd[0]);
    decimal(ws, (u64)pfd[1]);
    char *av2[] = {(char *)path, "await", rs, ws, 0};
    vfork_errno = 1;
    i64 w = vfork_exec(path, av2, envp);
    kv("await_exec", w > 0 ? vfork_errno : w);
    SYS(S_CLOSE, pfd[0], 0, 0);
    if (w > 0) SYS(S_WRITE, wdw, &w, sizeof w);
    /* 3 */
    say("vmprobe: commit step 3: eager maps to the floor\n");
    i64 e;
    while (!(e = put_chunk(1UL << 20))) {}
    while (!(e = put_chunk(65536))) {}
    while (nchunks && chunks[2 * nchunks - 1] != 65536) {
        drop_chunk();
        while (!(e = put_chunk(65536))) {}
    }
    if (nchunks) drop_chunk();
    u64 filled = 0;
    while (filled < 64 && !(e = fixed(holes + filled * 4096))) filled++;
    i64 refusal = e;
    u64 back = filled < 4 ? filled : 4;
    for (u64 i = 1; i <= back; i++) SYS(S_MUNMAP, holes + (filled - i) * 4096, 4096, 0);
    i64 ra, rf = mem2(&ra);
    for (u64 i = 1; i <= back; i++) fixed(holes + (filled - i) * 4096);
    i64 again = filled < 64 ? fixed(holes + filled * 4096) : 0;
    /* 4 (nothing said until the child has ended: its end gives its frames back) */
    SYS(S_CLOSE, pfd[1], 0, 0);
    st = -1;
    if (w > 0) SYS(S_WAIT4, w, &st, 0);
    say("vmprobe: commit step 4: the child ended\n");
    while (nchunks) drop_chunk();
    SYS(S_MUNMAP, holes, 65 * 4096, 0);
    SYS(S_MUNMAP, tbl, 16384, 0);
    SYS(S_CLOSE, wdw, 0, 0); /* EOF: the watchdog ends within a second */
    int wst = 0;
    SYS(S_WAIT4, wd, &wst, 0);
    kv("refusal_errno", refusal); kv("holes", (i64)filled); kv("refusal_free_kib", rf); kv("refusal_avail_kib", ra);
    kv("again_errno", again); kv("await_wait", st);
    end();
}

static int run(int argc, char **argv) {
    const char *w = argc > 1 ? argv[1] : "base";
    if (same(w, "nop")) return 0;
    if (same(w, "hold") && argc > 3) {
        i64 a, m = mem2(&a);
        i64 rep[3] = {(i64)atou(argv[3]) - m, rss(), m < 0 || a < 0 ? -1 : m - a};
        SYS(S_WRITE, atou(argv[2]), rep, sizeof rep);
        return 0;
    }
    if (same(w, "deep") && argc > 3) {
        u64 kib = atou(argv[3]);
        i64 m0 = memfree(), f0 = minflt();
        u64 t0 = rdtsc();
        if (kib) dig(kib / 4);
        u64 t1 = rdtsc();
        i64 rep[3] = {m0 - memfree(), minflt() - f0, (i64)(t1 - t0)};
        SYS(S_WRITE, atou(argv[2]), rep, sizeof rep);
        return 0;
    }
    if (same(w, "zero")) { row_zero(); return 0; }
    if (same(w, "dig") && argc > 2) return mode_dig((i64)atou(argv[2]));
    if (same(w, "digalt") && argc > 2) return mode_digalt((i64)atou(argv[2]));
    if (same(w, "far") && argc > 3) return mode_far((i64)atou(argv[2]), atou(argv[3]));
    if (same(w, "forkstack") && argc == 3 && digits(argv[2])) return mode_forkstack((i64)atou(argv[2]));
    if (same(w, "vforkstack") && argc == 3 && digits(argv[2])) return mode_vforkstack((i64)atou(argv[2]));
    if (same(w, "remapstack") && argc == 3 && digits(argv[2])) return mode_remapstack((i64)atou(argv[2]));
    if (same(w, "await") && argc > 3) return mode_await((i64)atou(argv[2]), (i64)atou(argv[3]));
    if (same(w, "base")) { row_base(); return 0; }
    if (same(w, "touch") && argc > 2) { row_touch(atou(argv[2]), argc > 3 && same(argv[3], "nores")); return 0; }
    if (same(w, "fork") && argc > 3) { row_fork(atou(argv[2]), atou(argv[3])); return 0; }
    if (same(w, "exec") && argc > 3) { row_exec(argv[2], atou(argv[3])); return 0; }
    if (same(w, "faults") && argc > 4) { row_faults(argv[2], atou(argv[3]), atou(argv[4])); return 0; }
    if (same(w, "churn") && argc > 3) { row_churn(atou(argv[2]), atou(argv[3])); return 0; }
    if (same(w, "stacks") && argc > 3) { row_stacks(atou(argv[2]), atou(argv[3])); return 0; }
    if (same(w, "waitcost") && argc > 2) { row_waitcost(atou(argv[2])); return 0; }
    if (same(w, "unmapcost") && argc > 5) { row_unmapcost(atou(argv[2]), atou(argv[3]), atou(argv[4]), atou(argv[5])); return 0; }
    if (same(w, "deepstack") && argc > 2) { row_deepstack(argv[2]); return 0; }
    if (same(w, "farstack") && argc > 2) { row_farstack(argv[2]); return 0; }
    if (same(w, "forkstack") && argc == 3) { row_forkstack(argv[2]); return 0; }
    if (same(w, "vforkstack") && argc == 3) { row_vforkstack(argv[2]); return 0; }
    if (same(w, "remapstack") && argc == 3) { row_remapstack(argv[2]); return 0; }
    if (same(w, "commit") && argc > 2) { row_commit(argv[2]); return 0; }
    say("vmprobe: usage: base | touch MIB [nores] | fork MIB N | exec PATH N | faults PATH KIB N | churn KIB N | "
        "unmapcost KIB N R1 R2 | waitcost N | stacks KIB N | deepstack PATH | farstack PATH | forkstack PATH | vforkstack PATH | remapstack PATH | zero | "
        "commit PATH | nop\n");
    return 2;
}

__attribute__((used)) void vmprobe_start(u64 *sp) {
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
    find_top(sp);
#if PAD_MIB > 0
    (void)pad[0];
#endif
    SYS(S_EXIT_GROUP, run(argc, argv), 0, 0);
}

/* The entry: argc at the stack pointer (the psABI's initial stack), the frame pointer cleared, the stack aligned. */
__asm__(".text\n.globl _start\n_start:\n\txor %rbp, %rbp\n\tmov %rsp, %rdi\n\tand $-16, %rsp\n\tcall vmprobe_start\n\thlt\n");
