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
 *   vmprobe stacks KIB N         N rounds of a task stack: MAP_NORESERVE KIB, a 64 KiB PROT_NONE guard at its foot,
 *                                its top page touched, munmap
 *   vmprobe nop                  exit at once
 *
 * Built with PAD_MIB=n (tools/mkvmprobe's vp1, vp4, vp16), the image carries n MiB more initialized data that
 * nothing touches: an exec of a larger program.
 *
 * Written from the man pages of mmap(2), munmap(2), mprotect(2), fork(2), execve(2), wait4(2), pipe(2),
 * getrusage(2) and proc(5), and the x86-64 psABI's system call convention and initial stack. No kernel's or C
 * library's source. */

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

enum { S_READ = 0, S_WRITE = 1, S_OPEN = 2, S_CLOSE = 3, S_MMAP = 9, S_MPROTECT = 10, S_MUNMAP = 11, S_PIPE = 22,
       S_FORK = 57, S_EXECVE = 59, S_WAIT4 = 61, S_GETRUSAGE = 98, S_EXIT_GROUP = 231 };
enum { PROT_NONE = 0, PROT_RW = 3, MAP_PRIVATE = 2, MAP_ANON = 0x20, MAP_NORESERVE = 0x4000 };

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
static int same(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }
static const char *base_name(const char *p) { const char *b = p; while (*p) { if (*p == '/') b = p + 1; p++; } return b; }

static char rbuf[8192];
/* The number after `key` in file `path` (its first occurrence), or -1. */
static i64 field(const char *path, const char *key) {
    i64 fd = SYS(S_OPEN, path, 0, 0);
    if (fd < 0) return -1;
    i64 n = 0, r;
    while (n < (i64)sizeof rbuf - 1 && (r = SYS(S_READ, fd, rbuf + n, sizeof rbuf - 1 - n)) > 0) n += r;
    SYS(S_CLOSE, fd, 0, 0);
    rbuf[n < 0 ? 0 : n] = 0;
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
static i64 memfree(void) { return field("/proc/meminfo", "MemFree"); }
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

static void row_base(void) { begin("base"); kv("memfree_kib", memfree()); kv("rss_kib", rss()); kv("minflt", minflt()); end(); }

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
    i64 rep[2] = {-1, -1};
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
        i64 r[2];
        if (SYS(S_READ, pfd[0], r, sizeof r) == (i64)sizeof r) { rep[0] = r[0]; rep[1] = r[1]; }
        u64 d = t1 - t0;
        sum += d;
        if (d < best) best = d;
    }
    kv("child_drop_kib", rep[0]); kv("child_rss_kib", rep[1]);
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

static int run(int argc, char **argv) {
    const char *w = argc > 1 ? argv[1] : "base";
    if (same(w, "nop")) return 0;
    if (same(w, "hold") && argc > 3) {
        i64 rep[2] = {(i64)atou(argv[3]) - memfree(), rss()};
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
    if (same(w, "base")) { row_base(); return 0; }
    if (same(w, "touch") && argc > 2) { row_touch(atou(argv[2]), argc > 3 && same(argv[3], "nores")); return 0; }
    if (same(w, "fork") && argc > 3) { row_fork(atou(argv[2]), atou(argv[3])); return 0; }
    if (same(w, "exec") && argc > 3) { row_exec(argv[2], atou(argv[3])); return 0; }
    if (same(w, "faults") && argc > 4) { row_faults(argv[2], atou(argv[3]), atou(argv[4])); return 0; }
    if (same(w, "churn") && argc > 3) { row_churn(atou(argv[2]), atou(argv[3])); return 0; }
    if (same(w, "stacks") && argc > 3) { row_stacks(atou(argv[2]), atou(argv[3])); return 0; }
    say("vmprobe: usage: base | touch MIB [nores] | fork MIB N | exec PATH N | faults PATH KIB N | churn KIB N | stacks KIB N | nop\n");
    return 2;
}

__attribute__((used)) void vmprobe_start(u64 *sp) {
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
#if PAD_MIB > 0
    (void)pad[0];
#endif
    SYS(S_EXIT_GROUP, run(argc, argv), 0, 0);
}

/* The entry: argc at the stack pointer (the psABI's initial stack), the frame pointer cleared, the stack aligned. */
__asm__(".text\n.globl _start\n_start:\n\txor %rbp, %rbp\n\tmov %rsp, %rdi\n\tand $-16, %rsp\n\tcall vmprobe_start\n\thlt\n");
