/* tests/mpx6-smp.d/probe.c: SMP stage 2's probe. No libc: the system calls by number, the
   threads by clone(2), the handlers with their own restorer. Built by tests/mpx6-smp with
   gcc -nostdlib -static -ffreestanding -fno-stack-protector -fno-pie -no-pie -O2 -mgeneral-regs-only.

     /bin/smpprobe rows            SMP-ACTIVE, SMP-RUN, SMP-TLB, SMP-SIGNAL, SMP-EXIT, SMP-WAIT
     /bin/smpprobe stress SECS     SMP-LOCK: ten processes at once for SECS seconds
     /bin/smpprobe end halt|poweroff|restart
                                   a spinner a processor, then root's reboot(2) (SMP-END)
     /bin/smpprobe cap             SMP-ACTIVE and one SMP-RUN round (SMP-CAP, `pax.cpus=N`)
     /bin/smpprobe one             SMP-ACTIVE alone (one processor: `nosmp`, `-smp 1`, `pax.cpus=1`)
     /bin/smpprobe exec-child      SMP-EXIT's execve target: one line, exit status 9
     /bin/smpprobe clock-forked    CLOCK-FAST-FORKED's execve target: its clock calls' counts, exit status 0
     /bin/smpprobe exec-kill-child the same line, then killed by its own SIGKILL (status 0x9)
     /bin/smpprobe leave           SMP-ACTIVE, then SMP-EXEC-LEAVE's rounds (a test kernel's `pax.slowleave=MS`): four
                                   whose main thread exits alone and a sibling then calls exit_group(10), thirty whose
                                   sibling execs a program that exits 9, five whose exec'd program is killed by SIGKILL
     /bin/smpprobe memory          SMP-ACTIVE, then the memory kind (stage 3a, unit 2): churners for 2 s (MEM-FRAMES-EXACT),
                                   a brk race (MEM-BRK-ONE), a thread a processor over untouched stack pages
                                   (STACK-SMP-ONCE, px203), 64 TLB rounds (MEM-TLB), the convoy (MEM-CONVOY), the
                                   copy convoy (pax#850, MM-SPIN-UNDER-KLOCK), a getppid thread a processor
                                   (pax#851, KLOCK-OVERTAKES), the lock's wait counters around a slow call
                                   and stalled turns (KLOCK-WAIT-COUNT, KLOCK-FREE-COUNT), the guards and (stage 3a.3) the
                                   shared retry's rounds (MEM-RESTART), and the end asked while another process unmaps
                                   (MEM-END)
     /bin/smpprobe restart-child   MEM-RESTART's execve target: one line, exit status 9
     /bin/smpprobe wake            SMP-ACTIVE, then the wake kind (pax#852): SLEEP-TICKS idle, then beside 2N spinners
                                   WAKE-DISPATCHES (a sleeper, a futex waiter) and URGENT-RESCHED (a pty's reader), each
                                   watched thread's counts said by a test kernel
     /bin/smpprobe rsscheck        MEM-RSS-CHECK (a test kernel's `pax.rsscheck`): every path that makes a user page present
                                   or takes one away (rss-probe.h), each step followed by the kernel's counts of resident
                                   counts compared with the page walk
     /bin/smpprobe rsscheck-child  MEM-RSS-CHECK's exec'd image: a page mapped, touched and unmapped, exit status 5
     /bin/smpprobe zerocheck       the ZERO-* rows (a test kernel's `pax.zerocheck`): its own bss read first, then a worker a
                                   processor reads every page it is handed at its first read (zero-probe.h), the
                                   kernel's zeroings counted by site
     /bin/smpprobe zerocheck-child W
                                   the zeroing check's exec'd image, worker W: its bss read first, then the steps, exit 5
     /bin/smpprobe tscwait         TSC-AFTER and TSC-AFTER-FALLBACK (a test kernel's `pax.tscafter`): 2,000 relative
                                   waits at every phase of the tick from four processes (tsc-probe.h), the kernel's
                                   counts of each wait's tick reckoned by the clock and by the TSC
     /bin/smpprobe clock           SMP-ACTIVE, then the clock answer's rows (tests/mpx6-smp.d/clock-probe.h): its
                                   takes, agreement with the locked path, each refusal, monotonic readers beside a
                                   wall-clock setter, and a reader racing a sibling's munmap of its page
     /bin/smpprobe readfast        SMP-ACTIVE, then the same races against the kernel's own answer, on the volume /dev/vda
     /bin/smpprobe readoff         SMP-ACTIVE, then a staged file read with no kernel lock held raced against dup2,
                                   an index's growth, truncate, close, write and exec (tests/mpx6-smp.d/readoff-probe.h)
     /bin/smpprobe trace           SMP-ACTIVE, SMP-TRACE-EXIT (a traced group exiting with its second thread on
                                   another processor), SMP-TRACE-INT (PTRACE_INTERRUPT of a seized tracee there),
                                   SMP-STOPWRITE (SIGSTOP to a process writing a pipe there) and SMP-STOPWRITE-BOUND
                                   (its drain against a writer that keeps the pipe full)

   Every line starts with its row's name; tests/mpx6-smp.d/rows.py reads them with /proc/pax-cpus as
   the probe copied it (`SMP-PROC <tag> begin` … `SMP-PROC <tag> end`). Times are the TSC's, read in
   ring 3 and calibrated against CLOCK_MONOTONIC over 300 ms (PAX's CLOCK_MONOTONIC is the tick
   count, 10 ms a step: too coarse for the 1 ms and 2 ms bounds); the rate is printed. Workers whose
   CPU time is checked do fixed work (a loop count calibrated to the time asked), never a timed
   spin, so a processor shared at stage 1 does not shorten what they are owed. Each line is one
   write(2), so lines of several processes never interleave inside a line. */
typedef unsigned long U;
typedef long L;

/* --- system calls ------------------------------------------------------------------------- */
static L sc6(L n, L a, L b, L c, L d, L e, L f) {
    L r;
    register L r10 __asm__("r10") = d;
    register L r8 __asm__("r8") = e;
    register L r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9)
                     : "rcx", "r11", "memory");
    return r;
}
#define sc(n, a, b, c) sc6((n), (L)(a), (L)(b), (L)(c), 0, 0, 0)
enum {
    NR_READ = 0, NR_WRITE = 1, NR_OPEN = 2, NR_CLOSE = 3, NR_MMAP = 9, NR_MPROTECT = 10, NR_MUNMAP = 11, NR_MREMAP = 25,
    NR_SIGACTION = 13, NR_SIGPROCMASK = 14, NR_YIELD = 24, NR_MADVISE = 28, NR_NANOSLEEP = 35, NR_GETPID = 39, NR_CLONE = 56,
    NR_FORK = 57, NR_EXECVE = 59, NR_EXIT = 60, NR_WAIT4 = 61, NR_KILL = 62, NR_GETRUSAGE = 98, NR_GETPPID = 110,
    NR_REBOOT = 169, NR_GETTID = 186, NR_FUTEX = 202, NR_SETAFFINITY = 203, NR_GETAFFINITY = 204,
    NR_CLOCK_GETTIME = 228, NR_EXIT_GROUP = 231, NR_TGKILL = 234, NR_PIPE2 = 293
};
enum { SIGKILL = 9, SIGUSR1 = 10, SIGSEGV = 11, SIGUSR2 = 12, SIGCONT = 18, SIGSTOP = 19 };
enum { WNOHANG = 1, WUNTRACED = 2, WCONTINUED = 8 };
#define PROT_RW 3
#define PROT_R 1
#define MAP_SHARED_ANON 0x21
#define MAP_PRIVATE_ANON 0x22
#define MAP_FIXED 0x10
#define MAP_FIXED_NOREPLACE 0x100000
#define MAP_NORESERVE 0x4000
#define PROT_NONE 0

static void exit_thread(int st) { for (;;) sc(NR_EXIT, st, 0, 0); }
static void exit_group(int st) { for (;;) sc(NR_EXIT_GROUP, st, 0, 0); }
static L gettid(void) { return sc(NR_GETTID, 0, 0, 0); }
static L getpid(void) { return sc(NR_GETPID, 0, 0, 0); }
static L fork(void) { return sc(NR_FORK, 0, 0, 0); }
static void yield(void) { sc(NR_YIELD, 0, 0, 0); }
static L wait4(L pid, int *st, L opt, void *ru) { return sc6(NR_WAIT4, pid, (L)st, opt, (L)ru, 0, 0); }
static void *map(U len, L prot, L flags) { return (void *)sc6(NR_MMAP, 0, (L)len, prot, flags, -1, 0); }
static void *shared_page(void) { return map(4096, PROT_RW, MAP_SHARED_ANON); }
static int futex(volatile int *w, L op, L val) { return (int)sc6(NR_FUTEX, (L)w, op, val, 0, 0, 0); }
#define FUTEX_WAIT 0
#define FUTEX_WAKE 1
#define FUTEX_WAIT_PRIVATE 128
#define FUTEX_WAKE_PRIVATE 129

/* gcc may call these even when freestanding. */
void *memset(void *d, int c, U n) { void *r = d; __asm__ volatile("rep stosb" : "+D"(d), "+c"(n) : "a"(c) : "memory"); return r; }
void *memcpy(void *d, const void *s, U n) { void *r = d; __asm__ volatile("rep movsb" : "+D"(d), "+S"(s), "+c"(n) :: "memory"); return r; }

/* --- lines ------------------------------------------------------------------------------- */
struct ln { U n; char b[1500]; };
static void lc(struct ln *l, char c) { if (l->n < sizeof l->b - 2) l->b[l->n++] = c; }
static void ls(struct ln *l, const char *s) { while (*s) lc(l, *s++); }
static void ld(struct ln *l, U v) {
    char t[24]; int i = 24;
    do { t[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    while (i < 24) lc(l, t[i++]);
}
static void lsd(struct ln *l, L v) { if (v < 0) { lc(l, '-'); ld(l, (U)-v); } else ld(l, (U)v); }
static void lx(struct ln *l, U v) {
    char t[20]; int i = 20;
    do { t[--i] = "0123456789abcdef"[v & 15]; v >>= 4; } while (v);
    ls(l, "0x");
    while (i < 20) lc(l, t[i++]);
}
static void lcpu(struct ln *l, L c) { if (c < 0) lc(l, '-'); else ld(l, (U)c); }
static void le(struct ln *l) { l->b[l->n++] = '\n'; sc(NR_WRITE, 1, l->b, l->n); l->n = 0; }
static void say(const char *s) { struct ln l; l.n = 0; ls(&l, s); le(&l); }
static int same(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }

/* --- time -------------------------------------------------------------------------------- */
static U rdtsc(void) { U lo, hi; __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi)); return lo | hi << 32; }
static U mono_ns(void) { U ts[2]; sc(NR_CLOCK_GETTIME, 1, ts, 0); return ts[0] * 1000000000ul + ts[1]; }
static void nap(U ns) { U ts[2] = { ns / 1000000000ul, ns % 1000000000ul }; sc(NR_NANOSLEEP, ts, 0, 0); }
static U tsc_hz = 1;
static U us_of(U cycles) { U mhz = tsc_hz / 1000000; return cycles / (mhz ? mhz : 1); }
static U cycles_of_ms(U ms) { return tsc_hz / 1000 * ms; }
static void calibrate_tsc(void) {
    U a = mono_ns(), b, c;
    do { b = mono_ns(); } while (b == a);
    U t0 = rdtsc();
    do { c = mono_ns(); } while (c < b + 300000000ul);
    U t1 = rdtsc();
    tsc_hz = (t1 - t0) * 1000000000ul / (c - b);
}
/* Wait for *w != 0 up to ms milliseconds of TSC time, yielding the processor between looks (at
   stage 1 the thread waited for shares the one processor). Returns whether it came. */
static int await(volatile U *w, U ms) {
    U end = rdtsc() + cycles_of_ms(ms);
    while (!*w) { if (rdtsc() > end) return 0; yield(); }
    return 1;
}

/* --- work -------------------------------------------------------------------------------- */
static U work(U n) {
    U x = 88172645463325252ul;
    for (U i = 0; i < n; i++) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; __asm__ volatile("" : "+r"(x)); }
    return x;
}
static U loops_per_ms = 1;
static void calibrate_work(void) {
    for (U n = 1ul << 18;; n <<= 1) {
        U t0 = rdtsc();
        work(n);
        U us = us_of(rdtsc() - t0);
        if (us >= 50000 || n >= 1ul << 36) { loops_per_ms = n * 1000 / (us ? us : 1); if (!loops_per_ms) loops_per_ms = 1; return; }
    }
}

/* --- /proc/pax-cpus ----------------------------------------------------------------------- */
static char pbuf[32768];
static L readfile(const char *path, char *buf, U cap) {
    L fd = sc(NR_OPEN, path, 0, 0);
    if (fd < 0) return -1;
    U n = 0;
    for (;;) {
        L k = sc(NR_READ, fd, buf + n, cap - 1 - n > 4096 ? 4096 : cap - 1 - n);
        if (k < 0) { sc(NR_CLOSE, fd, 0, 0); return -1; }
        if (!k || n + (U)k >= cap - 1) { n += (U)k; break; }
        n += (U)k;
    }
    buf[n] = 0;
    sc(NR_CLOSE, fd, 0, 0);
    return (L)n;
}
/* /proc/pax-cpus copied (`SMP-PROC <tag>`), and /proc/pax-held right after it (`SMP-LOCKS <tag>`: each processor's
   wait counters for the kernel lock are on its pax-held line), both read before either is printed. */
static char lbuf[32768];
static void census(const char *tag) {
    struct ln l;
    L n = readfile("/proc/pax-cpus", pbuf, sizeof pbuf);
    L h = readfile("/proc/pax-held", lbuf, sizeof lbuf);
    l.n = 0; ls(&l, "SMP-PROC "); ls(&l, tag); ls(&l, n < 0 ? " missing" : " begin"); le(&l);
    if (n >= 0) {
        sc(NR_WRITE, 1, pbuf, n);
        l.n = 0; ls(&l, "SMP-PROC "); ls(&l, tag); ls(&l, " end"); le(&l);
    }
    l.n = 0; ls(&l, "SMP-LOCKS "); ls(&l, tag); ls(&l, h < 0 ? " missing" : " begin"); le(&l);
    if (h < 0) return;
    sc(NR_WRITE, 1, lbuf, h);
    l.n = 0; ls(&l, "SMP-LOCKS "); ls(&l, tag); ls(&l, " end"); le(&l);
}
#define MAXC 64
enum { ST_NONE, ST_BOOT, ST_RUNS, ST_IDLE, ST_STOPPED, ST_NEVER, ST_PARKED, ST_OTHER };
#define CUR_IDLE (-1)
#define CUR_KERNEL (-2)
#define CUR_NONE (-3)
struct snap { L active, started, sset, smerged, staken, sslept; int n; int st[MAXC]; L cur[MAXC], user[MAXC], tlb[MAXC], resched[MAXC]; };
static const char *find(const char *s, const char *e, const char *pat) {
    for (; s < e; s++) {
        const char *a = s, *p = pat;
        while (*p && a < e && *a == *p) { a++; p++; }
        if (!*p) return s;
    }
    return 0;
}
static L num(const char *s, const char *e) {
    if (!s || s >= e || *s < '0' || *s > '9') return -1;
    L v = 0;
    while (s < e && *s >= '0' && *s <= '9') v = v * 10 + (*s++ - '0');
    return v;
}
static L after(const char *s, const char *e, const char *key) {
    const char *k = find(s, e, key);
    if (!k) return -1;
    while (*key) { k++; key++; }
    return num(k, e);
}
static int starts(const char *s, const char *e, const char *w) { while (*w) { if (s >= e || *s != *w) return 0; s++; w++; } return 1; }
/* /proc/pax-cpus is one page: a last line `more N` counts the processors' lines it could not hold. The first read of
   this process that ends so is said, `SMP-PAGE more N bytes B last cpu K` (rows.py's SMP-PAGE), in one write(2). */
static int page_said;
static void page_check(const char *b, const char *e, L n) {
    const char *m = page_said ? 0 : find(b, e, "\nmore ");
    if (!m) return;
    page_said = 1;
    L last = -1;
    for (const char *s = b; s < m; s++)
        if ((s == b || s[-1] == '\n') && starts(s, m, "cpu ")) last = num(s + 4, m);
    struct ln l;
    l.n = 0; ls(&l, "SMP-PAGE more "); lsd(&l, num(m + 6, e)); ls(&l, " bytes "); lsd(&l, n);
    ls(&l, " last cpu "); lsd(&l, last); le(&l);
}
static int take(struct snap *z) {
    L n = readfile("/proc/pax-cpus", pbuf, sizeof pbuf);
    z->n = 0; z->active = z->started = z->sset = z->smerged = z->staken = z->sslept = -1;
    if (n < 0) return 0;
    const char *e = pbuf + n;
    page_check(pbuf, e, n);
    z->active = after(pbuf, e, "\nactive ");
    z->started = after(pbuf, e, "\nstarted ");
    /* the kernel's signal counts (kernel/sched's `signal_counts`): the sleeper's instrument */
    z->sset = after(pbuf, e, "\nsignals set ");
    z->smerged = after(pbuf, e, " merged ");
    z->staken = after(pbuf, e, " taken ");
    z->sslept = after(pbuf, e, " slept-with-one-pending ");
    for (const char *s = pbuf; s < e;) {
        const char *t = s;
        while (t < e && *t != '\n') t++;
        if (starts(s, t, "cpu ")) {
            L i = num(s + 4, t);
            const char *a = find(s, t, " apic ");
            if (i >= 0 && i < MAXC && a) {
                a += 6;
                while (a < t && *a != ' ') a++;
                a++;
                z->st[i] = starts(a, t, "boot") ? ST_BOOT : starts(a, t, "runs") ? ST_RUNS : starts(a, t, "idle") ? ST_IDLE
                         : starts(a, t, "stopped") ? ST_STOPPED : starts(a, t, "never") ? ST_NEVER
                         : starts(a, t, "parked") ? ST_PARKED : ST_OTHER;
                L p = after(s, t, " current pid ");
                z->cur[i] = p >= 0 ? p : find(s, t, " current idle") ? CUR_IDLE : find(s, t, " current kernel") ? CUR_KERNEL : CUR_NONE;
                z->user[i] = after(s, t, " user ");
                z->tlb[i] = after(s, t, " tlb ");
                z->resched[i] = after(s, t, " resched ");
                if (i + 1 > z->n) z->n = (int)i + 1;
            }
        }
        s = t + 1;
    }
    return 1;
}
static L cpu_of(const struct snap *z, L tid) {
    for (int i = 0; i < z->n; i++) if (z->cur[i] == tid) return i;
    return -1;
}
static L tlb_sum(const struct snap *z) {
    L s = 0;
    for (int i = 0; i < z->n; i++) { if (z->tlb[i] < 0) return -1; s += z->tlb[i]; }
    return s;
}
static void ldelta(struct ln *l, L a, L b) { if (a < 0 || b < 0) lc(l, '-'); else { lc(l, '+'); lsd(l, b - a); } }
/* The kB a /proc file gives `key` (`MemFree:`, `VmRSS:`): the key, tabs or spaces, the value; 0 when absent. */
static U kb_of(const char *path, const char *key) {
    static char m[8192];
    L n = readfile(path, m, sizeof m);
    if (n < 0) return 0;
    const char *k = find(m, m + n, key);
    if (!k) return 0;
    while (*key) { k++; key++; }
    while (k < m + n && (*k == ' ' || *k == '\t')) k++; /* `MemFree:\t` then the value padded to eight */
    L v = num(k, m + n);
    return v < 0 ? 0 : (U)v;
}
static U memfree_kb(void) { return kb_of("/proc/meminfo", "MemFree:"); }

/* --- threads ------------------------------------------------------------------------------ */
#define THREAD_FLAGS (0x100 | 0x200 | 0x400 | 0x800 | 0x10000 | 0x40000 | 0x100000 | 0x200000)
struct thr { volatile int tid; void *stack; };
#define STACK (64 * 1024)
/* clone(2) with a stack of its own: the child pops its function and argument, calls it with the
   stack 16-aligned, and leaves through exit(2) (this thread alone). CLONE_PARENT_SETTID and
   CLONE_CHILD_CLEARTID name t->tid: the tid now, 0 and a futex wake at the thread's end. */
static L spawn(struct thr *t, void (*fn)(void *), void *arg) {
    t->stack = map(STACK, PROT_RW, MAP_PRIVATE_ANON);
    void **sp = (void **)((char *)t->stack + STACK);
    *--sp = arg;
    *--sp = (void *)fn;
    L r;
    register L r10 __asm__("r10") = (L)&t->tid;
    register L r8 __asm__("r8") = 0;
    __asm__ volatile("syscall\n\t"
                     "test %%rax, %%rax\n\t"
                     "jnz 1f\n\t"
                     "xor %%ebp, %%ebp\n\t"
                     "pop %%rax\n\t"
                     "pop %%rdi\n\t"
                     "and $-16, %%rsp\n\t"
                     "call *%%rax\n\t"
                     "mov $60, %%eax\n\t"
                     "xor %%edi, %%edi\n\t"
                     "syscall\n\t"
                     "ud2\n"
                     "1:"
                     : "=a"(r)
                     : "a"(NR_CLONE), "D"(THREAD_FLAGS), "S"(sp), "d"(&t->tid), "r"(r10), "r"(r8)
                     : "rcx", "r11", "memory");
    return r;
}
/* The kernel's clear-child-tid wake at a thread's end is a wake WITHOUT the private flag (as on Linux, and as
   a threading library's join waits), so this wait is not private either: a private wait is never reached by it,
   and a join that began before the thread ended would wait for ever (the first development take's stress). */
static void join(struct thr *t) {
    for (;;) { int v = t->tid; if (!v) break; futex(&t->tid, FUTEX_WAIT, v); }
    sc(NR_MUNMAP, t->stack, STACK, 0);
}

/* --- signals ------------------------------------------------------------------------------ */
struct ksa { void (*h)(int); U flags; void (*restorer)(void); U mask; };
extern void smp_restorer(void);
__asm__(".text\n.globl smp_restorer\n.type smp_restorer, @function\nsmp_restorer:\n\tmov $15, %eax\n\tsyscall\n\tud2\n");
static void on(int sig, void (*h)(int)) {
    struct ksa a = { h, h ? 0x04000000ul : 0, h ? smp_restorer : 0, 0 }; /* SA_RESTORER */
    sc6(NR_SIGACTION, sig, (L)&a, 0, 8, 0, 0);
}

/* One page every scenario's processes share (MAP_SHARED, so across fork too). */
struct sh {
    volatile U ready, stop, go, done, phase, hit, count, spins, got, wpid;
    volatile U fault_tsc, btid, reads, stale, started, running, cpumask;
    volatile U ttid, thit, t2, tready;
    volatile U ht[16]; /* the sleeper's rounds: when the handler took each SIGUSR1, in order */
    volatile U pids[16];
    volatile L gtids[4]; /* SMP-DEAD: the group's four thread ids, written by its main thread */
    volatile U wsamples, wsampon, widle[MAXC]; /* SMP-WAIT's sampler: its reads, the processors it sat on, each one's idle reads */
    volatile U rss; /* SMP-EXIT: the group's VmRSS in kB, read by its main thread before the exec */
    volatile L tcpu; /* SMP-TRACE-EXIT: the processor the traced thread was seen on before its group's exit */
    volatile L mcpu; /* SMP-EXEC-LEAVE: the processor an exec-settle round's main thread said go on (-1: none found) */
    volatile U yields; /* SMP-EXEC-LEAVE: an exec-settle round's siblings give their processors up every 2 ms until go */
    volatile U hush, hushed; /* SMP-EXEC-LEAVE: the two siblings that do not exec asked to sleep; how many sleep */
    volatile U cn, ccode, cstat; /* SMP-STOP-CONT: SIGCHLDs taken, the first one's si_code and si_status */
    volatile U tgo, tdone; /* SMP-STOP-TTY: the background process told to write; its rounds over */
    volatile U two; /* SMP-EXEC-LEAVE (pax#911): the exec-settle rounds run at two processors */
    volatile U looks, main0; /* SMP-EXEC-LEAVE (pax#911): an exec-settle round's looks before go; those on CPU 0 */
    volatile U park; /* SMP-EXEC-LEAVE (pax#911): the word a sibling that sits an exec-settle round out waits on; 0 */
    volatile U pmode, pcalls, pat, phit, ptid, psig, pn; /* SIG-PROMPT: the second thread's mode (1 calls, 2 spins, 3
                                                            ends), its calls; the handler's count of them, TSC, tid and
                                                            signal; the signals taken */
};
static struct sh *G;
__attribute__((force_align_arg_pointer)) static void h_usr1(int s) { (void)s; G->hit = rdtsc(); __atomic_add_fetch(&G->count, 1, __ATOMIC_SEQ_CST); }
__attribute__((force_align_arg_pointer)) static void h_usr2(int s) { (void)s; G->ttid = (U)gettid(); G->thit = rdtsc(); }
__attribute__((force_align_arg_pointer)) static void h_count(int s) { (void)s; __atomic_add_fetch(&G->got, 1, __ATOMIC_SEQ_CST); }
__attribute__((force_align_arg_pointer)) static void h_round(int s) {
    (void)s;
    U t = rdtsc(), n = __atomic_add_fetch(&G->count, 1, __ATOMIC_SEQ_CST);
    if (n <= 16) G->ht[n - 1] = t;
    G->hit = t;
}
__attribute__((force_align_arg_pointer)) static void h_segv(int s) { (void)s; G->fault_tsc = rdtsc(); exit_thread(0); }

static char **envp;
static L started_cpus = 1;

/* --- SMP-ACTIVE --------------------------------------------------------------------------- */
static void row_active(void) {
    static char on_buf[256];
    U mask[16];
    memset(mask, 0, sizeof mask);
    struct ln l; l.n = 0;
    ls(&l, "SMP-ACTIVE online ");
    L n = readfile("/sys/devices/system/cpu/online", on_buf, sizeof on_buf);
    if (n <= 0) ls(&l, "-");
    else { for (L i = 0; i < n && on_buf[i] != '\n'; i++) lc(&l, on_buf[i]); }
    L r = sc(NR_GETAFFINITY, 0, sizeof mask, mask);
    ls(&l, " affinity-ret "); lsd(&l, r); ls(&l, " mask "); lx(&l, mask[0]);
    U all = started_cpus >= 64 ? ~0ul : (1ul << started_cpus) - 1;
    L r2 = sc(NR_SETAFFINITY, 0, 8, &all);
    ls(&l, " setaffinity-ret "); lsd(&l, r2);
    /* proc_pid_status(5)'s two processor lines, as written (tabs and all, to the line's end). */
    static char st_buf[8192];
    L k = readfile("/proc/self/status", st_buf, sizeof st_buf);
    const char *keys[] = { "\nCpus_allowed:\t", "\nCpus_allowed_list:\t" };
    const char *names[] = { " cpus-allowed ", " cpus-allowed-list " };
    for (int i = 0; i < 2; i++) {
        ls(&l, names[i]);
        const char *p = k > 0 ? find(st_buf, st_buf + k, keys[i]) : 0;
        if (!p) { lc(&l, '-'); continue; }
        for (p += i ? 20 : 15; p < st_buf + k && *p != '\n'; p++) lc(&l, *p);
    }
    le(&l);
}

/* --- SMP-RUN ------------------------------------------------------------------------------ */
struct rus { U us, uus, ss, sus; L rest[14]; };
static U cpu_us(const struct rus *r) { return r->us * 1000000 + r->uus + r->ss * 1000000 + r->sus; }
/* The sampler reads /proc/pax-cpus from ring 3, so the processor it runs on shows the sampler itself, never a
   worker: each line names the sampler's pid (rows.py says where it sat) and the time since the phase began. Its naps
   are 50, 60 and 70 ms in turn, whole ticks that are not all multiples of the scheduler's two-tick quantum, so its
   reads do not lock to one point of the workers' rotation (sched2b-smoke's 25 reads, 8 ticks apart, all caught the
   same worker on CPU 1). */
static void sampler(int round) {
    struct snap z;
    struct ln l;
    L me = getpid();
    U t0 = rdtsc();
    for (int k = 0; !G->done && k < 2000; k++) {
        nap((U)(5 + k % 3) * 10000000ul);
        if (G->done || !take(&z)) break;
        l.n = 0; ls(&l, "SMP-RUN round "); ld(&l, (U)round); ls(&l, " sample "); ld(&l, (U)k);
        ls(&l, " at-us "); ld(&l, us_of(rdtsc() - t0)); ls(&l, " sampler "); lsd(&l, me);
        for (int i = 0; i < z.n; i++) {
            lc(&l, ' '); ld(&l, (U)i); lc(&l, ':');
            if (z.cur[i] >= 0) ld(&l, (U)z.cur[i]); else lc(&l, z.cur[i] == CUR_IDLE ? 'i' : z.cur[i] == CUR_KERNEL ? 'k' : '-');
        }
        le(&l);
    }
    exit_group(0);
}
static void run_round(int round, int jobs, U loops) {
    struct ln l;
    int st;
    struct rus ru;
    /* The lone worker. */
    U t0 = rdtsc();
    L p = fork();
    if (!p) { work(loops); exit_group(0); }
    memset(&ru, 0, sizeof ru);
    L w = wait4(p, &st, 0, &ru);
    U t1 = rdtsc();
    l.n = 0; ls(&l, "SMP-RUN round "); ld(&l, (U)round); ls(&l, " lone wall-us "); ld(&l, us_of(t1 - t0));
    ls(&l, " cpu-us "); ld(&l, cpu_us(&ru)); ls(&l, " status "); lx(&l, w == p ? (U)st : 0xdead); le(&l);
    /* jobs workers at once, a sampler beside them. */
    struct snap z0, z1;
    take(&z0);
    U m0 = mono_ns();
    G->done = 0;
    L sp = fork();
    if (!sp) sampler(round);
    L pids[MAXC];
    t0 = rdtsc();
    for (int i = 0; i < jobs; i++) { pids[i] = fork(); if (!pids[i]) { work(loops); exit_group(0); } }
    U cu[MAXC], bad = 0;
    for (int i = 0; i < jobs; i++) {
        memset(&ru, 0, sizeof ru);
        w = wait4(pids[i], &st, 0, &ru);
        cu[i] = cpu_us(&ru);
        if (w != pids[i] || st != 0) bad++;
    }
    t1 = rdtsc();
    U m1 = mono_ns();
    G->done = 1;
    wait4(sp, &st, 0, 0);
    take(&z1);
    l.n = 0; ls(&l, "SMP-RUN round "); ld(&l, (U)round); ls(&l, " workers");
    for (int i = 0; i < jobs; i++) { lc(&l, ' '); lsd(&l, pids[i]); }
    le(&l);
    l.n = 0; ls(&l, "SMP-RUN round "); ld(&l, (U)round); ls(&l, " jobs "); ld(&l, (U)jobs); ls(&l, " wall-us "); ld(&l, us_of(t1 - t0));
    ls(&l, " cpu-us");
    for (int i = 0; i < jobs; i++) { lc(&l, i ? ',' : ' '); ld(&l, cu[i]); }
    ls(&l, " bad-status "); ld(&l, bad); le(&l);
    l.n = 0; ls(&l, "SMP-RUN round "); ld(&l, (U)round); ls(&l, " phase-ticks "); ld(&l, (m1 - m0) / 10000000ul); ls(&l, " user-ticks");
    for (int i = 0; i < z1.n; i++) { lc(&l, ' '); ld(&l, (U)i); lc(&l, ':'); ldelta(&l, i < z0.n ? z0.user[i] : -1, z1.user[i]); }
    le(&l);
}
static void row_run(int jobs, int rounds) {
    U loops = loops_per_ms * 1000; /* one second of work alone */
    struct ln l; l.n = 0;
    ls(&l, "SMP-RUN jobs "); ld(&l, (U)jobs); ls(&l, " loops "); ld(&l, loops); le(&l);
    for (int r = 0; r < rounds; r++) run_round(r, jobs, loops);
    say("SMP-RUN done");
}

/* --- SMP-TLB ------------------------------------------------------------------------------ */
#define PAT_X 0x1111111111111111ul
#define PAT_Y 0x2222222222222222ul
static void b_protect(void *arg) {
    volatile U *p = arg;
    G->btid = (U)gettid();
    for (;;) {
        U v = *p;
        __asm__ volatile("" :: "r"(v));
        G->reads++;
        G->ready = 1;
        if (G->stop) return;
    }
}
static void b_replace(void *arg) {
    volatile U *p = arg;
    G->btid = (U)gettid();
    for (;;) {
        if (p[0] == PAT_X) G->ready = 1;
        if (__atomic_load_n(&G->phase, __ATOMIC_ACQUIRE)) break;
        if (G->stop) return;
    }
    U stale = 0;
    for (U i = 0; i < 200000; i++) if (p[0] != PAT_Y || p[1] != 0) stale++;
    G->stale = stale;
    G->reads = 200000;
    G->done = 1;
}
static void tlb_head(struct ln *l, const char *what, int r) { l->n = 0; ls(l, "SMP-TLB "); ls(l, what); lc(l, ' '); ld(l, (U)r); }
static void tlb_cpus(struct ln *l, struct snap *z) {
    ls(l, " a-cpu "); lcpu(l, cpu_of(z, gettid()));
    ls(l, " b-cpu "); lcpu(l, cpu_of(z, (L)G->btid));
}
static void tlb_protect(int r) {
    struct thr t;
    struct snap z0, z1;
    struct ln l;
    volatile U *p = map(4096, PROT_RW, MAP_PRIVATE_ANON);
    p[0] = PAT_X;
    G->ready = G->stop = G->fault_tsc = G->btid = G->reads = 0;
    spawn(&t, b_protect, (void *)p);
    int up = await(&G->ready, 2000);
    take(&z0);
    U t0 = rdtsc();
    L m = sc(NR_MPROTECT, p, 4096, 0);
    U t1 = rdtsc();
    int faulted = await(&G->fault_tsc, 2000);
    if (!faulted) G->stop = 1;
    join(&t);
    take(&z1);
    tlb_head(&l, "protect", r);
    ls(&l, faulted ? " faulted yes latency-us " : " faulted no latency-us ");
    if (faulted) ld(&l, us_of(G->fault_tsc - t0)); else lc(&l, '-');
    ls(&l, " call-us "); ld(&l, us_of(t1 - t0)); ls(&l, " mprotect "); lsd(&l, m);
    tlb_cpus(&l, &z0);
    ls(&l, " tlb "); ldelta(&l, tlb_sum(&z0), tlb_sum(&z1));
    ls(&l, " reads "); ld(&l, G->reads); ls(&l, up ? "" : " b-never-ready");
    le(&l);
    sc(NR_MUNMAP, p, 4096, 0);
}
static void tlb_replace(int r) {
    struct thr t;
    struct snap z0, z1;
    struct ln l;
    volatile U *p = map(4096, PROT_RW, MAP_PRIVATE_ANON);
    p[0] = PAT_X; p[1] = PAT_X;
    G->ready = G->stop = G->phase = G->done = G->stale = G->reads = G->btid = G->fault_tsc = 0;
    spawn(&t, b_replace, (void *)p);
    int up = await(&G->ready, 2000);
    take(&z0);
    L m = sc6(NR_MMAP, (L)p, 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0);
    p[0] = PAT_Y;
    __atomic_store_n(&G->phase, 1, __ATOMIC_RELEASE);
    int done = await(&G->done, 2000);
    if (!done) G->stop = 1;
    join(&t);
    take(&z1);
    tlb_head(&l, "replace", r);
    ls(&l, " stale ");
    if (done) ld(&l, G->stale); else lc(&l, '-');
    ls(&l, " reads "); ld(&l, G->reads); ls(&l, m == (L)p ? " fixed yes" : " fixed no");
    /* B's SIGSEGV (h_segv: the time, then its thread ends): a fault on the page while A replaced it, refused when
       it was routed although the new page was present by then */
    ls(&l, G->fault_tsc ? " b-fault yes" : " b-fault no");
    tlb_cpus(&l, &z0);
    ls(&l, " tlb "); ldelta(&l, tlb_sum(&z0), tlb_sum(&z1));
    ls(&l, up ? "" : " b-never-ready");
    le(&l);
    sc(NR_MUNMAP, p, 4096, 0);
}
static void row_tlb(int rounds) {
    on(SIGSEGV, h_segv);
    for (int r = 0; r < rounds; r++) tlb_protect(r);
    for (int r = 0; r < rounds; r++) tlb_replace(r);
    on(SIGSEGV, 0);
    say("SMP-TLB done");
}

/* --- SMP-SIGNAL --------------------------------------------------------------------------- */
static void spin_forever(void) { for (;;) G->spins++; }
static L spinner(void) {
    G->ready = 0;
    L p = fork();
    if (!p) { G->wpid = (U)getpid(); G->ready = 1; spin_forever(); }
    await(&G->ready, 2000);
    return p;
}
static void sig_cpus(struct ln *l, const char *who, L tid) {
    struct snap z;
    take(&z);
    lc(l, ' '); ls(l, who); ls(l, "-cpu "); lcpu(l, cpu_of(&z, tid));
    ls(l, " p-cpu "); lcpu(l, cpu_of(&z, gettid()));
}
static void t2_spin(void *arg) { (void)arg; G->t2 = (U)gettid(); G->tready = 1; for (;;) G->spins++; }
/* the sleeper: the second thread of a process whose main thread blocks SIGUSR1; it unblocks SIGUSR1 for itself and
   sleeps 10 ms at a time, so a SIGUSR1 sent to the process must wake it (tests/mpx3-threads' takers, which a record
   saw take 8 of 10 at four processors where Linux took 10) */
static void t2_sleep(void *arg) {
    (void)arg;
    U set = 1ul << (SIGUSR1 - 1);
    sc6(NR_SIGPROCMASK, 1, (L)&set, 0, 8, 0, 0); /* SIG_UNBLOCK */
    G->t2 = (U)gettid(); G->tready = 1;
    for (;;) nap(10000000);
}
static L wait_status(L pid, int *st, L opt, U ms);
/* pax#616: thread `a` or thread `b` looked for until one is current on a processor other than the caller's, a look
   every 1 ms for 2 s at most, so a stop reaches a thread running elsewhere (the report's window); whether it was seen
   so. Either of two: p616g's terminal job looked for one spinner alone, and at 2 processors its main thread, woken at
   CPU 0's tick, took that spinner's processor at every look while the other spinner held CPU 1 */
static int await_either(L a, L b) {
    struct snap z;
    U end = rdtsc() + cycles_of_ms(2000);
    for (;;) {
        if (take(&z)) {
            L ac = cpu_of(&z, a), bc = cpu_of(&z, b), mc = cpu_of(&z, gettid());
            if ((ac >= 0 && ac != mc) || (bc >= 0 && bc != mc)) return 1;
        }
        if (rdtsc() >= end) return 0;
        nap(1000000);
    }
}
static int await_elsewhere(L w) { return await_either(w, w); }
/* pax#616: five rounds of SIGSTOP to `w`, spinning on another processor: its stop status (WUNTRACED) and the time from
   the kill to it, the spins over the next 30 ms (held: none once the parent was told), SIGCONT and its status
   (WCONTINUED), the spins after (resumed). A test kernel says each stop it decides beside them. */
static void stop_rounds(L w) {
    struct ln l, c;
    for (int r = 0; r < 5; r++) {
        int st = 0, st2 = 0;
        await_elsewhere(w);
        c.n = 0; sig_cpus(&c, "w", w);
        U t0 = rdtsc();
        sc(NR_KILL, w, SIGSTOP, 0);
        L a = wait4(w, &st, WUNTRACED, 0); /* blocking: a poll would round the report up to a tick */
        U t1 = rdtsc();
        U s0 = G->spins; nap(30000000); U s1 = G->spins;
        sc(NR_KILL, w, SIGCONT, 0);
        L b = wait4(w, &st2, WCONTINUED, 0);
        nap(30000000); U s2 = G->spins;
        l.n = 0; ls(&l, "SMP-SIGNAL stop "); ld(&l, (U)r); ls(&l, " pid "); lsd(&l, w);
        ls(&l, " status "); lx(&l, a == w ? (U)st : 0xdead); ls(&l, " stop-us "); ld(&l, us_of(t1 - t0));
        ls(&l, " cont status "); lx(&l, b == w ? (U)st2 : 0xdead);
        ls(&l, s1 == s0 ? " held yes" : " held no"); ls(&l, s2 > s1 ? " resumed yes" : " resumed no");
        c.b[c.n] = 0; ls(&l, c.b); le(&l);
    }
}
static void row_signal(int samples) {
    struct ln l, c;
    int st = 0;
    /* step 5's witness: each processor's RESCHEDs taken across the row (one snapshot before, one after) */
    static struct snap r0, r1;
    take(&r0);
    on(SIGUSR1, h_usr1);
    L w = spinner();
    for (int k = 0; k < samples; k++) {
        G->hit = 0;
        c.n = 0; sig_cpus(&c, "w", w);
        U t0 = rdtsc();
        sc(NR_KILL, w, SIGUSR1, 0);
        int got = await(&G->hit, 1000);
        l.n = 0; ls(&l, "SMP-SIGNAL usr1 "); ld(&l, (U)k); ls(&l, " latency-us ");
        if (got) ld(&l, us_of(G->hit - t0)); else lc(&l, '-');
        c.b[c.n] = 0; ls(&l, c.b); le(&l);
    }
    stop_rounds(w);
    sc(NR_KILL, w, SIGKILL, 0);
    wait4(w, &st, 0, 0);
    on(SIGUSR1, 0);
    for (int k = 0; k < 5; k++) {
        w = spinner();
        c.n = 0; sig_cpus(&c, "w", w);
        U t0 = rdtsc();
        sc(NR_KILL, w, SIGKILL, 0);
        L r = wait4(w, &st, 0, 0);
        U t1 = rdtsc();
        l.n = 0; ls(&l, "SMP-SIGNAL kill "); ld(&l, (U)k); ls(&l, " latency-us "); ld(&l, us_of(t1 - t0));
        ls(&l, " status "); lx(&l, r == w ? (U)st : 0xdead); c.b[c.n] = 0; ls(&l, c.b); le(&l);
    }
    /* tgkill: a process of two threads; the second spins, the first sends it SIGUSR2. */
    G->tready = 0;
    L cp = fork();
    if (!cp) {
        struct thr t;
        on(SIGUSR2, h_usr2);
        spawn(&t, t2_spin, 0);
        await(&G->tready, 2000);
        for (int k = 0; k < samples; k++) {
            G->thit = 0; G->ttid = 0;
            c.n = 0; sig_cpus(&c, "t", (L)G->t2);
            U t0 = rdtsc();
            sc(NR_TGKILL, getpid(), G->t2, SIGUSR2);
            int got = await(&G->thit, 1000);
            l.n = 0; ls(&l, "SMP-SIGNAL tgkill "); ld(&l, (U)k); ls(&l, " latency-us ");
            if (got) ld(&l, us_of(G->thit - t0)); else lc(&l, '-');
            ls(&l, got && G->ttid == G->t2 ? " tid-ok yes" : " tid-ok no");
            c.b[c.n] = 0; ls(&l, c.b); le(&l);
        }
        exit_group(0);
    }
    L r = wait4(cp, &st, 0, 0);
    l.n = 0; ls(&l, "SMP-SIGNAL tgkill-status "); lx(&l, r == cp ? (U)st : 0xdead); le(&l);
    /* the sleeper: a SIGUSR1 to the process, which only its sleeping second thread may take, thirty times. The main
       thread spins while it waits (no yield), so its own processor does not take the sleeper: the kernel must wake
       it where it can run. Then twenty rounds of ten sent 5 ms apart with the main thread asleep between them, as
       the takers probe sends them: how many the sleeper took in each (SIGUSR1 is not queued, so one still pending
       when the next is sent is taken once) */
    G->tready = 0;
    L sp = fork();
    if (!sp) {
        struct thr t;
        U set = 1ul << (SIGUSR1 - 1);
        on(SIGUSR1, h_round);
        sc6(NR_SIGPROCMASK, 0, (L)&set, 0, 8, 0, 0); /* SIG_BLOCK: the main thread never takes it */
        spawn(&t, t2_sleep, 0);
        await(&G->tready, 2000);
        nap(20000000);
        for (int k = 0; k < 30; k++) {
            G->hit = 0;
            c.n = 0; sig_cpus(&c, "s", (L)G->t2);
            /* each send at its own place in the tick: (k * 7 % 10) ms and (k % 4) quarter-milliseconds past the wake, so
               a sleeper taken only at some processor's tick is late in most sends whatever the processors' phases (a
               send just after the wake, every time, met each boot's one phase: late by the same 0.2 to 4.6 ms) */
            U lead = rdtsc() + cycles_of_ms(1) / 4 * ((U)(k * 7 % 10) * 4 + (U)(k % 4));
            while (rdtsc() < lead) ;
            U t0 = rdtsc(), end = t0 + cycles_of_ms(1000);
            sc(NR_KILL, getpid(), SIGUSR1, 0);
            while (!G->hit && rdtsc() < end) ;
            l.n = 0; ls(&l, "SMP-SIGNAL sleeper "); ld(&l, (U)k); ls(&l, " latency-us ");
            if (G->hit) ld(&l, us_of(G->hit - t0)); else lc(&l, '-');
            c.b[c.n] = 0; ls(&l, c.b); le(&l);
            nap(20000000);
        }
        /* each round with its instrument: the worst time from a send to the handler's entry that took it (in order),
           and the kernel's signal counts across the round (raises that set the bit, raises merged into one pending,
           signals taken, sleeps entered with one pending) */
        static struct snap a0, a1;
        for (int round = 0; round < 20; round++) {
            U sent[10];
            G->count = 0;
            take(&a0);
            for (int k = 0; k < 10; k++) { sent[k] = rdtsc(); sc(NR_KILL, getpid(), SIGUSR1, 0); nap(5000000); }
            nap(50000000);
            take(&a1);
            /* each send's latency: to the first handler entry at or after it (entries are in time order; a send merged
               into one still pending is answered by that one's late entry, so the worst is the oldest pending signal's
               wait, not a pairing of the k-th entry with the k-th send, which a merge shifts by a send interval) */
            U n = G->count, worst = 0;
            for (int k = 0; k < 10; k++) {
                U d = cycles_of_ms(1000);
                for (U i = 0; i < n && i < 16; i++) if (G->ht[i] >= sent[k]) { d = G->ht[i] - sent[k]; break; }
                if (d > worst) worst = d;
            }
            l.n = 0; ls(&l, "SMP-SIGNAL sleeper-ten round "); ld(&l, (U)round); ls(&l, " taken "); ld(&l, n);
            ls(&l, " worst-us "); ld(&l, us_of(worst));
            ls(&l, " set "); lsd(&l, a0.sset < 0 || a1.sset < 0 ? -1 : a1.sset - a0.sset);
            ls(&l, " merged "); lsd(&l, a0.smerged < 0 || a1.smerged < 0 ? -1 : a1.smerged - a0.smerged);
            ls(&l, " took "); lsd(&l, a0.staken < 0 || a1.staken < 0 ? -1 : a1.staken - a0.staken);
            ls(&l, " slept-pending "); lsd(&l, a0.sslept < 0 || a1.sslept < 0 ? -1 : a1.sslept - a0.sslept);
            le(&l);
        }
        exit_group(0);
    }
    r = wait4(sp, &st, 0, 0);
    l.n = 0; ls(&l, "SMP-SIGNAL sleeper-status "); lx(&l, r == sp ? (U)st : 0xdead); le(&l);
    take(&r1);
    l.n = 0; ls(&l, "SMP-SIGNAL resched");
    for (int i = 0; i < r1.n; i++) {
        lc(&l, ' '); ld(&l, (U)i); lc(&l, ':');
        if (r0.resched[i] >= 0 && r1.resched[i] >= r0.resched[i]) ld(&l, (U)(r1.resched[i] - r0.resched[i])); else lc(&l, '-');
    }
    le(&l);
    say("SMP-SIGNAL done");
}

/* --- SMP-EXIT ----------------------------------------------------------------------------- */
static struct thr grp[3];
static void g_spin(void *arg) {
    U me = (U)arg, next = 0;
    __atomic_add_fetch(&G->started, 1, __ATOMIC_SEQ_CST);
    for (;;) {
        if (G->go == 1 && me == 2) exit_group(8);
        if ((G->go == 2 || G->go == 3 || G->go == 5) && me == 1) {
            char *argv[] = { "/bin/smpprobe", G->go == 3 ? "exec-kill-child" : "exec-child", 0 };
            sc(NR_EXECVE, argv[0], argv, envp);
            exit_group(66);
        }
        /* SMP-EXEC-LEAVE's leader rounds: the main thread has exited alone (it sets go, then exit(2)); 20 ms on, this
           sibling ends the group, its other two siblings ended in place wherever they run */
        if (G->go == 4 && me == 2) {
            U end = rdtsc() + cycles_of_ms(20);
            while (rdtsc() < end) G->spins++;
            exit_group(10);
        }
        /* SMP-EXEC-LEAVE's exec-settle rounds: hushed by the main thread's look (`main_on_ap`), the two siblings that
           do not exec sleep until it lets them go, so only the main thread and the exec'ing sibling may run */
        /* pax#911: at two processors one of the two sits the whole round out (counted as hushed), so three threads
           take turns on the two processors and the queue's order cannot keep the main thread on one of them; the exec
           ends it where it waits */
        if (G->two && G->yields && G->go == 0 && me == 2) {
            __atomic_add_fetch(&G->hushed, 1, __ATOMIC_SEQ_CST);
            for (;;) futex((volatile int *)&G->park, FUTEX_WAIT, 0);
        }
        /* pax#911: at two processors they wait on the hush word itself: a 1 ms nap ended at every tick of CPU 0, where
           the woken sibling ran at once and could take the exec'ing sibling's turn just as a look was made */
        if (G->hush && me != 1) {
            __atomic_add_fetch(&G->hushed, 1, __ATOMIC_SEQ_CST);
            while (G->hush) {
                if (G->two) futex((volatile int *)&G->hush, FUTEX_WAIT, 1);
                else nap(1000000);
            }
            __atomic_sub_fetch(&G->hushed, 1, __ATOMIC_SEQ_CST);
            continue;
        }
        /* SMP-EXEC-LEAVE's exec-settle rounds, until go: every 2 ms the sibling gives its processor up (sched_yield);
           with this, the main thread's look (`main_on_ap`) finds itself on an application processor far more often */
        if (G->yields && G->go == 0) {
            U t = rdtsc();
            if (t >= next) {
                next = t + cycles_of_ms(2);
                yield();
                /* pax#911: at two processors the next yield is 2 ms from when it runs again: a deadline that fell due
                   while it waited in the queue made it yield at once */
                if (G->two) next = rdtsc() + cycles_of_ms(2);
            }
        }
        G->spins++;
    }
}
/* In the group's own main thread: up to five looks 10 ms apart, the most of its four threads seen
   running on distinct processors in one look (the looker is one of them, running as it looks). */
static U group_running(void) {
    struct snap z;
    L tids[4] = { gettid(), grp[0].tid, grp[1].tid, grp[2].tid };
    U best = 0;
    for (int k = 0; k < 5; k++) {
        if (k) nap(10000000);
        if (!take(&z)) continue;
        U seen = 0;
        for (int i = 0; i < 4; i++) if (cpu_of(&z, tids[i]) >= 0) seen++;
        if (seen > best) best = seen;
    }
    return best;
}
/* SMP-EXEC-LEAVE's exec rounds: the main thread sleeps once it has said go, so the processors beside the exec'ing
   sibling run only its other two siblings, the threads the exec re-points (an exec's old leader is charged nothing) */
static int main_naps;
/* SMP-EXEC-LEAVE's exec-settle rounds, in the group's main thread before it says go: a look at /proc/pax-cpus every 1
   to 4 ticks of spinning, until one look shows it current on an application processor, the exec'ing sibling current on
   another, and the two other siblings asleep. A look that finds the places right hushes those two (`g_spin`: they sleep
   until let go) and looks again; one that finds them wrong lets them go again, so the yields move the threads about.
   Once the two sleep, only the main thread and the exec'ing sibling may run, each on its processor, and nothing is left
   to take the main thread's. Its processor, or -1 when none came in 2 s (0.5 s past two processors, where all four run
   at once: counted there, not wanted). The test word holds only an application processor.
   pax#852: the main thread spins between looks, never sleeps, so where it runs is where the queue's turns put it, not
   where a timed wake lands. It slept 1 to 4 ticks between looks before; since pax#852 a thread woken by its deadline
   that waited a tick and ran briefly joins urgent, and CPU 0, whose tick alone wakes sleepers, takes it there, so every
   look after a sleep found the main thread on CPU 0 (0 of 60 rounds opened at two processors under KVM). Measured with
   the sleeps and tail wakes (px166), before the hush, at two processors with the siblings yielding until go: on two
   host CPUs the look found it there in 0.97 of the rounds under KVM and about 0.62 of the rounds opened (0.53 under
   TCG), the thread held at the exec in most of the rest a re-pointed sibling; on six host CPUs, 0.72 and 0.13.
   pax#911: at two processors with a host CPU each (the hosted runner's four), the looks found it on CPU 0 in 98% of
   looks, and 5 to 21 of 60 rounds placed it over six boots (CI: 4 of 60, NOT-FORCED). One queue serves both processors;
   when the main thread's quantum ends on CPU 0, CPU 0 takes the queued siblings, whose 2 ms yields fell due while they
   waited, so each yields at once, and CPU 0 reaches the main thread again before the sibling on CPU 1 has yielded. At
   two, then: the main thread yields when a look finds it on CPU 0, and looks every 2 ms; a sibling's next yield is 2 ms
   from when it runs again; one sibling that does not exec sits the round out, so three threads take turns on two
   processors; the hushed one waits on the hush word (`g_spin`) rather than waking at each tick. All 60 rounds placed in
   each of five boots on four host CPUs (8 ms to place at the median), and on two and on one; the yield and the wait
   alone placed 12 to 26 of 60 there. Each round's looks and those on CPU 0 are counted for its line (`looks`, `main0`). */
static L main_on_ap(void) {
    struct snap z;
    U t0 = rdtsc(), lim = 2000;
    G->looks = 0; G->main0 = 0;
    for (U k = 0;; k++) {
        int on0 = 0;
        if (take(&z)) {
            L m = cpu_of(&z, G->gtids[0]), x = cpu_of(&z, G->gtids[2]);
            G->looks++;
            if (m == 0) { G->main0++; on0 = 1; }
            if (m > 0 && x >= 0 && x != m) {
                if (G->hushed == 2) return m;
                G->hush = 1;
            } else if (G->hush) {
                G->hush = 0;
                if (G->two) futex((volatile int *)&G->hush, FUTEX_WAKE, 2);
            }
            if (z.active > 2) lim = 500;
        }
        if (rdtsc() - t0 >= cycles_of_ms(lim)) return -1;
        if (G->two) { /* pax#911: give CPU 0 up when found there, and look again 2 ms on */
            if (on0) yield();
            U soon = rdtsc() + cycles_of_ms(2);
            while (rdtsc() < soon) G->spins++;
            continue;
        }
        U until = rdtsc() + cycles_of_ms((k % 4 + 1) * 10);
        while (rdtsc() < until) G->spins++;
    }
}
static L group(int how) { /* how: 0 the main thread exits, 1 a sibling does, 2 a sibling execs, 3 a sibling execs a
                             program killed by its own SIGKILL, 4 the main thread exits alone and a sibling then exits,
                             5 as 2, once the main thread is current on an application processor (`main_on_ap`) */
    G->started = 0; G->go = 0; G->running = 0; G->yields = how == 5; G->hush = 0; G->hushed = 0;
    L p = fork();
    if (!p) {
        for (U i = 0; i < 3; i++) spawn(&grp[i], g_spin, (void *)i);
        U end = rdtsc() + cycles_of_ms(2000);
        while (G->started < 3 && rdtsc() < end) yield();
        G->gtids[0] = gettid();
        for (U i = 0; i < 3; i++) G->gtids[i + 1] = grp[i].tid;
        G->running = group_running();
        if (how == 2) G->rss = kb_of("/proc/self/status", "VmRSS:");
        if (how == 0) exit_group(7);
        if (how == 4) { G->go = 4; exit_thread(0); }
        if (how == 5) G->mcpu = main_on_ap();
        G->go = how == 1 ? 1 : how == 3 ? 3 : how == 5 ? 5 : 2;
        if (main_naps && how >= 2) for (;;) nap(1000000);
        for (;;) G->spins++;
    }
    return p;
}
/* --- SMP-DEAD (the cap kind) --------------------------------------------------------------------
   The group's main thread calls exit_group while its siblings spin, one on the other processor that
   runs threads: that sibling is ended in place (DEAD) and must be switched off at its next tick or
   RESCHED, never queued again. Three rounds: the status within 2 s (WNOHANG, every 5 ms), then ten
   looks 10 ms apart for any of the group's thread ids still current on a processor. */
static void row_dead(void) {
    struct ln l;
    struct snap z;
    for (int r = 0; r < 3; r++) {
        for (int i = 0; i < 4; i++) G->gtids[i] = 0;
        int st = 0;
        L p = group(0), w = 0;
        U end = rdtsc() + cycles_of_ms(2000);
        while (w == 0 && rdtsc() < end) { w = wait4(p, &st, WNOHANG, 0); if (w == 0) nap(5000000); }
        U revived = 0;
        for (int k = 0; k < 10; k++) {
            nap(10000000);
            if (take(&z)) for (int i = 0; i < 4; i++) if (G->gtids[i] > 0 && cpu_of(&z, G->gtids[i]) >= 0) revived++;
        }
        l.n = 0; ls(&l, "SMP-DEAD round "); ld(&l, (U)r); ls(&l, " status "); lx(&l, w == p ? (U)st : 0xdead);
        ls(&l, " running "); ld(&l, G->running); ls(&l, " revived "); ld(&l, revived); le(&l);
        if (w != p) break;
    }
    say("SMP-DEAD done");
}
/* SMP-EXIT's settle after exec round child `p` was waited: every 5 ms, at most 2 s, until none of the round's four
   threads is current on any processor (/proc/pax-cpus), then a wait4 for `p` again, which finds no such child but runs
   the kernel's reap first (kernel/sched's wait_find); then MemFree. That reap frees the space the exec parked while an
   ended sibling's processor still held it in CR3 (kernel/sched's leave_space) and the siblings' stacks the departure
   rule put off. The round's own wait4 runs it too, but may run it before the last of those processors has switched,
   and nothing else reaps until the next fork. `ms` the wait, `left` the threads still current when it ended.
   The main thread is looked for by no id: the exec gives its pid to the caller (kernel/sched's exec_alone) and leaves
   it none, so a processor still running it reads `current kernel`, its CR3 still the parked space. No other thread
   reads so here: an application processor runs no kernel thread (SMP-PIN), and one on CPU 0 holds the kernel lock
   while it runs, which this read takes. Missed, the settle read before that processor switched (the rows at 4 on two
   host CPUs at b06378bb: 1392 kB short, `left 0`). */
static U settled_kb(L p, U *ms, U *left) {
    struct snap z;
    U t0 = rdtsc(), end = t0 + cycles_of_ms(2000);
    for (;;) {
        U k = 4;
        if (take(&z)) {
            k = 0;
            for (int i = 0; i < 4; i++) if (G->gtids[i] > 0 && cpu_of(&z, G->gtids[i]) >= 0) k++;
            for (int i = 0; i < z.n; i++) if (z.cur[i] == CUR_KERNEL) k++;
        }
        *left = k;
        if (!k || rdtsc() >= end) break;
        nap(5000000);
    }
    *ms = us_of(rdtsc() - t0) / 1000;
    int st;
    wait4(p, &st, WNOHANG, 0);
    return memfree_kb();
}
static void row_exit(void) {
    struct ln l;
    int st;
    for (int r = 0; r < 4; r++) {
        L p = group(r < 2 ? 0 : 1);
        L w = wait4(p, &st, 0, 0);
        l.n = 0; ls(&l, "SMP-EXIT group "); ld(&l, (U)r); ls(&l, r < 2 ? " exiter main" : " exiter sibling");
        ls(&l, " status "); lx(&l, w == p ? (U)st : 0xdead); ls(&l, " running "); ld(&l, G->running); ls(&l, " of 4"); le(&l);
    }
    /* Each exec round read twice: when its wait4 returns, and settled (`settled_kb`). The warm round's settled
       reading is `before`, the last round's `after`. */
    U before = 0, after = 0;
    for (int r = 0; r < 5; r++) {
        for (int i = 0; i < 4; i++) G->gtids[i] = 0;
        G->rss = 0;
        L p = group(2);
        L w = wait4(p, &st, 0, 0);
        U waited = memfree_kb(), ms = 0, left = 0;
        U settled = settled_kb(p, &ms, &left);
        if (r == 0) before = settled;
        after = settled;
        l.n = 0; ls(&l, "SMP-EXIT exec "); ld(&l, (U)r); ls(&l, r ? " measured" : " warm");
        ls(&l, " status "); lx(&l, w == p ? (U)st : 0xdead); ls(&l, " running "); ld(&l, G->running); ls(&l, " of 4");
        ls(&l, " rss-kb "); ld(&l, G->rss); ls(&l, " waited-kb "); ld(&l, waited); ls(&l, " settled-kb "); ld(&l, settled);
        ls(&l, " settle-ms "); ld(&l, ms); ls(&l, " left "); ld(&l, left); le(&l);
    }
    l.n = 0; ls(&l, "SMP-EXIT frames-kb before "); ld(&l, before); ls(&l, " after "); ld(&l, after); le(&l);
    struct snap z;
    take(&z);
    l.n = 0; ls(&l, "SMP-EXIT stopped");
    int any = 0;
    for (int i = 0; i < z.n; i++) if (z.st[i] == ST_STOPPED || z.st[i] == ST_NEVER) { lc(&l, ' '); ld(&l, (U)i); any = 1; }
    if (!any) ls(&l, " none");
    le(&l);
    say("SMP-EXIT done");
}

/* --- SMP-EXEC-LEAVE (the leave kind, a test kernel with `pax.slowleave=MS`) --------------------------------------
   Each round a group of four spinning threads ends while some of them run on other processors, and the kernel's test
   word holds each such processor (with the lock given back) before it switches its ended thread off: what a host that
   has not run that processor does. The round's wait4 must find the right status, and the kernel must not read a
   process area that went with the reap (kernel/sched's `account`, `no process area for slot`, or since the leader
   check `a thread's leader is another process's`). Four rounds whose main thread exits alone and a sibling then ends
   the group (status 0xa00), thirty whose sibling execs a program that exits 9 (0x900), five whose exec'd program is
   killed by its own SIGKILL (0x9); in the exec rounds the main thread sleeps once it has said go (`main_naps`); then
   twenty exec-settle rounds whose main thread spins on an application processor, each read three times (MemFree at
   the wait4, settled, late). */
static void row_leave(void) {
    struct ln l;
    int st;
    main_naps = 1;
    const struct { const char *name; int how, rounds; } kinds[] = { { "leader-exit", 4, 4 }, { "exec", 2, 30 }, { "exec-kill", 3, 5 } };
    for (int k = 0; k < 3; k++) {
        for (int r = 0; r < kinds[k].rounds; r++) {
            L p = group(kinds[k].how);
            L w = wait4(p, &st, 0, 0);
            l.n = 0; ls(&l, "SMP-LEAVE "); ls(&l, kinds[k].name); lc(&l, ' '); ld(&l, (U)r);
            ls(&l, " status "); lx(&l, w == p ? (U)st : 0xdead); ls(&l, " running "); ld(&l, G->running); ls(&l, " of 4"); le(&l);
            if (w != p) break;
        }
    }
    /* Twenty exec-settle rounds, the main thread spinning: it says go once a look finds it current on an application
       processor with the exec'ing sibling current beside it (`main_on_ap`), so the exec ends it in place there and the
       test word holds it. The exec takes its pid for the caller, so /proc/pax-cpus names that processor `current
       kernel` until it switches, its CR3 still the space the exec parked. Each round read as SMP-EXIT's are (at the
       wait4, then `settled_kb`), and once more 500 ms on after another reap, when every hold is long over: the settled
       reading must be that one. `main-cpu` the processor the main thread said go on (-1: no look found one). Not every
       round opens (the wait4 back with the space still held: the window the settle must wait out; `main_on_ap` has the
       rates measured), so at two processors the rounds go on past twenty until five have opened, sixty at most; the
       row calls fewer NOT-FORCED. */
    main_naps = 0;
    struct snap zc;
    int two = take(&zc) && zc.active == 2, opened = 0;
    G->two = (U)two; /* pax#911: main_on_ap's yield and looks, the siblings' turns, at two processors only */
    for (int r = 0; r < 20 || (two && opened < 5 && r < 60); r++) {
        for (int i = 0; i < 4; i++) G->gtids[i] = 0;
        G->mcpu = -1;
        G->looks = 0; G->main0 = 0;
        L p = group(5);
        L w = wait4(p, &st, 0, 0);
        U waited = memfree_kb(), ms = 0, left = 0;
        U settled = settled_kb(p, &ms, &left);
        nap(500000000);
        int again;
        wait4(p, &again, WNOHANG, 0);
        U late = memfree_kb();
        l.n = 0; ls(&l, "SMP-LEAVE exec-settle "); ld(&l, (U)r);
        ls(&l, " status "); lx(&l, w == p ? (U)st : 0xdead); ls(&l, " running "); ld(&l, G->running); ls(&l, " of 4");
        ls(&l, " waited-kb "); ld(&l, waited); ls(&l, " settled-kb "); ld(&l, settled); ls(&l, " late-kb "); ld(&l, late);
        ls(&l, " settle-ms "); ld(&l, ms); ls(&l, " left "); ld(&l, left);
        ls(&l, " main-cpu "); if (G->mcpu < 0) ls(&l, "-1"); else ld(&l, (U)G->mcpu);
        ls(&l, " looks "); ld(&l, G->looks); ls(&l, " main0 "); ld(&l, G->main0);
        le(&l);
        if (waited + 64 < late) opened++;
        if (w != p) break;
    }
    say("SMP-LEAVE done");
}

/* --- SMP-SHARE (the share kind) -----------------------------------------------------------------------------------
   N + 1 threads of this process spin on the N processors that run threads (/proc/pax-cpus' `active`), each adding to
   its own counter (a cache line each), while this thread sleeps but for a look at /proc/pax-cpus every 10 ms. Three
   rounds of one second: per round its threads, processors, looks and length; per thread its progress and the looks it
   was current in on each processor; per thread its processor time and the wall time between its own reads of it (each
   spinner reads getrusage(RUSAGE_THREAD) and the TSC when it first runs after the round opens and after it closes);
   per processor the ring-3 ticks and RESCHEDs it took. A fair scheduler gives each thread N/(N + 1) of a processor;
   the row (rows.py) holds each to its part of processor time, and prints its part of the progress, which follows the
   host's cycles where the processors are not equal (two of them on one host core's two threads). The looks are
   samples taken at timer wakes, never where a thread lives: the looker is current on one processor and sees only the
   others, and a fair boot under KVM at 2 saw the same thread opposite the looker in every look. */
#define SHARE_MAX 17
static struct thr sthr[SHARE_MAX];
static volatile U *share_c;
static volatile U share_stop, share_started;
static U share_looks[SHARE_MAX][MAXC];
/* the round's edge: odd when a round opens, even when it closes; each spinner, the first time it runs after the edge
   moves, reads its own processor time and the TSC into the edge's slot and counts itself in share_stamped */
static volatile U share_edge, share_stamped;
static U share_cpu[SHARE_MAX][2], share_tsc[SHARE_MAX][2];
static void s_spin(void *arg) {
    U i = (U)arg, seen = 0;
    __atomic_add_fetch(&share_started, 1, __ATOMIC_SEQ_CST);
    while (!share_stop) {
        share_c[i * 8]++;
        if (share_edge != seen) {
            struct rus ru;
            seen = share_edge;
            memset(&ru, 0, sizeof ru);
            if (sc(NR_GETRUSAGE, 1, &ru, 0) == 0) {
                share_cpu[i][~seen & 1] = cpu_us(&ru);
                share_tsc[i][~seen & 1] = rdtsc();
                __atomic_add_fetch(&share_stamped, 1, __ATOMIC_SEQ_CST);
            }
        }
    }
    exit_thread(0);
}
/* move the edge and wait (up to two seconds) for every spinner to read its time at it; how many did */
static U share_mark(U edge, int t) {
    share_stamped = 0;
    __atomic_store_n(&share_edge, edge, __ATOMIC_SEQ_CST);
    U end = rdtsc() + cycles_of_ms(2000);
    while (share_stamped < (U)t && rdtsc() < end) nap(1000000);
    return share_stamped;
}
static void row_share(void) {
    struct ln l;
    struct snap z, a, b;
    int n = take(&z) && z.active > 0 ? (int)z.active : 1;
    if (n > SHARE_MAX - 1) n = SHARE_MAX - 1;
    if (n > MAXC) n = MAXC;
    int t = n + 1;
    share_c = map(4096, PROT_RW, MAP_PRIVATE_ANON);
    share_stop = 0; share_started = 0;
    for (int i = 0; i < t; i++) spawn(&sthr[i], s_spin, (void *)(U)i);
    U end = rdtsc() + cycles_of_ms(2000);
    while (share_started < (U)t && rdtsc() < end) nap(1000000);
    for (int r = 0; r < 3; r++) {
        U c0[SHARE_MAX], c1[SHARE_MAX], looks = 0;
        memset(share_looks, 0, sizeof share_looks);
        memset(share_cpu, 0, sizeof share_cpu); memset(share_tsc, 0, sizeof share_tsc);
        U open = share_mark(2 * (U)r + 1, t);
        int ha = take(&a);
        for (int i = 0; i < t; i++) c0[i] = share_c[i * 8];
        U t0 = rdtsc();
        while (rdtsc() - t0 < cycles_of_ms(1000)) {
            nap(10000000);
            if (!take(&z)) continue;
            looks++;
            for (int i = 0; i < t; i++) {
                L k = cpu_of(&z, sthr[i].tid);
                if (k >= 0 && k < n) share_looks[i][k]++;
            }
        }
        for (int i = 0; i < t; i++) c1[i] = share_c[i * 8];
        U ms = us_of(rdtsc() - t0) / 1000;
        int hb = take(&b);
        U shut = share_mark(2 * (U)r + 2, t);
        l.n = 0; ls(&l, "SMP-SHARE round "); ld(&l, (U)r); ls(&l, " threads "); ld(&l, (U)t); ls(&l, " processors ");
        ld(&l, (U)n); ls(&l, " looks "); ld(&l, looks); ls(&l, " ms "); ld(&l, ms); le(&l);
        for (int i = 0; i < t; i++) {
            l.n = 0; ls(&l, "SMP-SHARE round "); ld(&l, (U)r); ls(&l, " thread "); ld(&l, (U)i); ls(&l, " count ");
            ld(&l, c1[i] - c0[i]); ls(&l, " on ");
            for (int k = 0; k < n; k++) { if (k) lc(&l, ','); ld(&l, (U)k); lc(&l, ':'); ld(&l, share_looks[i][k]); }
            le(&l);
        }
        /* a thread that did not read its time at both edges (or read it backwards) has no time line: the row is red */
        for (int i = 0; open == (U)t && shut == (U)t && i < t; i++) {
            if (share_tsc[i][1] <= share_tsc[i][0] || share_cpu[i][1] < share_cpu[i][0]) continue;
            l.n = 0; ls(&l, "SMP-SHARE round "); ld(&l, (U)r); ls(&l, " time "); ld(&l, (U)i); ls(&l, " cpu-us ");
            ld(&l, share_cpu[i][1] - share_cpu[i][0]); ls(&l, " wall-us "); ld(&l, us_of(share_tsc[i][1] - share_tsc[i][0]));
            le(&l);
        }
        for (int k = 0; k < n; k++) {
            l.n = 0; ls(&l, "SMP-SHARE round "); ld(&l, (U)r); ls(&l, " cpu "); ld(&l, (U)k); ls(&l, " user ");
            if (ha && hb && a.user[k] >= 0 && b.user[k] >= a.user[k]) { lc(&l, '+'); ld(&l, (U)(b.user[k] - a.user[k])); } else lc(&l, '-');
            ls(&l, " resched ");
            if (ha && hb && a.resched[k] >= 0 && b.resched[k] >= a.resched[k]) { lc(&l, '+'); ld(&l, (U)(b.resched[k] - a.resched[k])); } else lc(&l, '-');
            le(&l);
        }
    }
    share_stop = 1;
    for (int i = 0; i < t; i++) join(&sthr[i]);
    say("SMP-SHARE done");
}

/* --- SMP-WAIT ----------------------------------------------------------------------------- */
static void wait_sampler(void) {
    struct snap z;
    L me = getpid();
    for (int k = 0; !G->done && k < 5000; k++) {
        nap(10000000);
        if (!take(&z)) continue;
        G->wsamples++;
        for (int i = 0; i < z.n && i < MAXC; i++) {
            for (int j = 0; j < 16; j++)
                if (G->pids[j] && z.cur[i] == (L)G->pids[j]) G->cpumask |= 1ul << i;
            if (z.cur[i] == me) G->wsampon |= 1ul << i;    /* where it sat: blind there this read */
            if (z.cur[i] == CUR_IDLE) G->widle[i]++;        /* a processor with no thread this read */
        }
    }
    exit_group(0);
}
static void row_wait(void) {
    struct ln l;
    struct rus r0, r1;
    struct snap z0, z1;
    int st;
    memset(&r0, 0, sizeof r0); memset(&r1, 0, sizeof r1);
    sc(NR_GETRUSAGE, -1, &r0, 0);
    /* the kernel's own per-processor ring-3 ticks, before the children and after them: the row counts the processors
       the children ran on from these, which no processor hides from (the sampler, below, never sees a child on the
       processor it runs on itself) */
    if (!take(&z0)) z0.n = 0;
    G->done = 0; G->cpumask = 0; G->wsamples = 0; G->wsampon = 0;
    for (int i = 0; i < MAXC; i++) G->widle[i] = 0;
    for (int j = 0; j < 16; j++) G->pids[j] = 0;
    L sp = fork();
    if (!sp) wait_sampler();
    L pids[16];
    U expect_us = 0;
    for (int i = 0; i < 16; i++) {
        expect_us += 20000ul * (U)(i + 1);
        pids[i] = fork();
        if (!pids[i]) { work(loops_per_ms * 20 * (U)(i + 1)); exit_group(i + 1); }
        G->pids[i] = (U)pids[i];
    }
    int right = 0;
    for (int k = 0; k < 16; k++) {
        L w = wait4(-1, &st, 0, 0);
        if (w == sp) { k--; continue; }
        for (int i = 0; i < 16; i++) if (pids[i] == w && (st & 0x7f) == 0 && ((st >> 8) & 0xff) == i + 1) right++;
    }
    G->done = 1;
    wait4(sp, &st, 0, 0);
    sc(NR_GETRUSAGE, -1, &r1, 0);
    if (!take(&z1)) z1.n = 0;
    l.n = 0; ls(&l, "SMP-WAIT statuses right "); ld(&l, (U)right); ls(&l, " of 16 cpu-us "); ld(&l, cpu_us(&r1) - cpu_us(&r0));
    ls(&l, " expected-us "); ld(&l, expect_us); ls(&l, " cpus");
    int any = 0;
    for (int i = 0; i < MAXC; i++) if (G->cpumask >> i & 1) { lc(&l, any ? ',' : ' '); ld(&l, (U)i); any = 1; }
    if (!any) ls(&l, " -");
    le(&l);
    l.n = 0; ls(&l, "SMP-WAIT user-ticks");
    for (int i = 0; i < z1.n; i++) { lc(&l, ' '); ld(&l, (U)i); lc(&l, ':'); ldelta(&l, i < z0.n ? z0.user[i] : -1, z1.user[i]); }
    le(&l);
    /* the RESCHEDs each processor took while the children ran (kernel/sched's share() sends one to the lowest-numbered
       idle processor with none in flight): a processor the ticks find starved either took some and found nothing, or
       took none */
    l.n = 0; ls(&l, "SMP-WAIT resched");
    for (int i = 0; i < z1.n; i++) { lc(&l, ' '); ld(&l, (U)i); lc(&l, ':'); ldelta(&l, i < z0.n ? z0.resched[i] : -1, z1.resched[i]); }
    le(&l);
    l.n = 0; ls(&l, "SMP-WAIT samples "); ld(&l, G->wsamples); ls(&l, " sampler-on ");
    any = 0;
    for (int i = 0; i < MAXC; i++) if (G->wsampon >> i & 1) { if (any) lc(&l, ','); ld(&l, (U)i); any = 1; }
    if (!any) lc(&l, '-');
    ls(&l, " idle");
    for (int i = 0; i < z1.n && i < MAXC; i++) { lc(&l, ' '); ld(&l, (U)i); lc(&l, ':'); ld(&l, G->widle[i]); }
    le(&l);
    say("SMP-WAIT done");
}

/* --- SMP-LOCK: the stress ------------------------------------------------------------------ */
static U deadline;
static int before_deadline(void) { return mono_ns() < deadline; }
static void c_forkwait(int i) {
    U k = 0, wrong = 0;
    int st;
    while (before_deadline()) {
        L p = fork();
        if (!p) exit_group((int)(k & 0x7f));
        if (wait4(p, &st, 0, 0) != p || (st & 0x7f) || ((st >> 8) & 0xff) != (int)(k & 0x7f)) wrong++;
        k++;
    }
    struct ln l; l.n = 0;
    ls(&l, "SMP-LOCK forkwait "); ld(&l, (U)i); ls(&l, " rounds "); ld(&l, k); ls(&l, " wrong "); ld(&l, wrong); le(&l);
    exit_group(wrong || !k);
}
static void c_pipe(int i) {
    int a[2], b[2], st;
    U k = 0, wrong = 0;
    if (sc(NR_PIPE2, a, 0, 0) || sc(NR_PIPE2, b, 0, 0)) { say("SMP-LOCK pipe pipe2 failed"); exit_group(2); }
    L p = fork();
    if (!p) {
        U v;
        sc(NR_CLOSE, a[1], 0, 0); sc(NR_CLOSE, b[0], 0, 0);
        for (;;) {
            L n = sc(NR_READ, a[0], &v, 8);
            if (n == 0) exit_group(0);
            if (n != 8) exit_group(3);
            v++;
            if (sc(NR_WRITE, b[1], &v, 8) != 8) exit_group(4);
        }
    }
    sc(NR_CLOSE, a[0], 0, 0); sc(NR_CLOSE, b[1], 0, 0);
    while (before_deadline()) {
        U v = k, r = 0;
        if (sc(NR_WRITE, a[1], &v, 8) != 8 || sc(NR_READ, b[0], &r, 8) != 8) { wrong++; break; }
        if (r != k + 1) wrong++;
        k++;
    }
    sc(NR_CLOSE, a[1], 0, 0);
    if (wait4(p, &st, 0, 0) != p || st) wrong++;
    struct ln l; l.n = 0;
    ls(&l, "SMP-LOCK pipe "); ld(&l, (U)i); ls(&l, " rounds "); ld(&l, k); ls(&l, " wrong "); ld(&l, wrong); le(&l);
    exit_group(wrong || !k);
}
static volatile int fw;
static volatile U f_rounds;
static void f_thread(void *arg) {
    (void)arg;
    for (;;) {
        int v;
        while ((v = __atomic_load_n(&fw, __ATOMIC_ACQUIRE)) != 1 && v != 3) futex(&fw, FUTEX_WAIT_PRIVATE, v);
        if (v == 3) return;
        f_rounds++;
        __atomic_store_n(&fw, 2, __ATOMIC_RELEASE);
        futex(&fw, FUTEX_WAKE_PRIVATE, 1);
    }
}
static void c_futex(int i) {
    struct thr t;
    U k = 0;
    fw = 0; f_rounds = 0;
    spawn(&t, f_thread, 0);
    while (before_deadline()) {
        __atomic_store_n(&fw, 1, __ATOMIC_RELEASE);
        futex(&fw, FUTEX_WAKE_PRIVATE, 1);
        int v;
        while ((v = __atomic_load_n(&fw, __ATOMIC_ACQUIRE)) != 2) futex(&fw, FUTEX_WAIT_PRIVATE, v);
        k++;
    }
    __atomic_store_n(&fw, 3, __ATOMIC_RELEASE);
    futex(&fw, FUTEX_WAKE_PRIVATE, 1);
    join(&t);
    U wrong = f_rounds != k;
    struct ln l; l.n = 0;
    ls(&l, "SMP-LOCK futex "); ld(&l, (U)i); ls(&l, " rounds "); ld(&l, k); ls(&l, " thread-rounds "); ld(&l, f_rounds);
    ls(&l, " wrong "); ld(&l, wrong); le(&l);
    exit_group(wrong || !k);
}
static volatile U *stable;
static volatile U c_stop, c_reads, c_bad;
static void c_reader(void *arg) {
    (void)arg;
    while (!c_stop) {
        for (int j = 0; j < 8; j++) if (stable[j * 64] != 0xc0ffee00ul + (U)j) c_bad++;
        c_reads++;
    }
}
static void c_churn(void) {
    struct thr t;
    U k = 0, wrong = 0;
    stable = map(4096, PROT_RW, MAP_PRIVATE_ANON);
    for (int j = 0; j < 8; j++) stable[j * 64] = 0xc0ffee00ul + (U)j;
    spawn(&t, c_reader, 0);
    while (before_deadline()) {
        volatile U *m = map(8 * 4096, PROT_RW, MAP_PRIVATE_ANON);
        if ((L)m < 0) { wrong++; break; }
        for (int j = 0; j < 8; j++) m[j * 512] = k + (U)j;
        if (sc(NR_MPROTECT, m, 8 * 4096, 1)) wrong++;
        for (int j = 0; j < 8; j++) if (m[j * 512] != k + (U)j) wrong++;
        if (sc(NR_MPROTECT, m, 8 * 4096, PROT_RW)) wrong++;
        if (sc(NR_MADVISE, m, 4096, 4) || m[0] != 0) wrong++; /* MADV_DONTNEED: a fresh zero page */
        if (sc(NR_MUNMAP, m, 8 * 4096, 0)) wrong++;
        k++;
    }
    c_stop = 1;
    join(&t);
    wrong += c_bad;
    struct ln l; l.n = 0;
    ls(&l, "SMP-LOCK churn ops "); ld(&l, k); ls(&l, " reader-reads "); ld(&l, c_reads); ls(&l, " wrong "); ld(&l, wrong); le(&l);
    exit_group(wrong || !k || !c_reads);
}
static void c_kill(void) {
    int st;
    U sent = 0, lost = 0;
    G = shared_page();
    on(SIGUSR1, h_count);
    L w = spinner();
    while (before_deadline()) {
        U c = G->got;
        sc(NR_KILL, w, SIGUSR1, 0);
        sent++;
        U end = rdtsc() + cycles_of_ms(1000);
        while (G->got == c && rdtsc() < end) yield();
        if (G->got == c) lost++;
    }
    sc(NR_KILL, w, SIGKILL, 0);
    wait4(w, &st, 0, 0);
    struct ln l; l.n = 0;
    ls(&l, "SMP-LOCK kill sent "); ld(&l, sent); ls(&l, " got "); ld(&l, G->got); ls(&l, " lost "); ld(&l, lost); le(&l);
    exit_group(lost || G->got != sent || !sent);
}
static void stress(U secs) {
    static const char *names[] = { "forkwait", "forkwait", "forkwait", "forkwait", "pipe", "pipe", "futex", "futex", "churn", "kill" };
    struct snap z0, z1;
    struct ln l;
    L pids[10];
    int st;
    take(&z0);
    deadline = mono_ns() + secs * 1000000000ul;
    for (int i = 0; i < 10; i++) {
        pids[i] = fork();
        if (pids[i]) continue;
        if (i < 4) c_forkwait(i);
        else if (i < 6) c_pipe(i - 4);
        else if (i < 8) c_futex(i - 6);
        else if (i == 8) c_churn();
        else c_kill();
    }
    /* Every component ends by itself soon after the deadline; one still there 30 s later is named as hung and
       ended with SIGKILL (its status then 0x9), so a hang is a red row by name and the boot still reaches its end. */
    int stv[10], left = 10;
    L gone[10];
    for (int i = 0; i < 10; i++) gone[i] = 0;
    while (left && mono_ns() < deadline + 30000000000ul) {
        L w = wait4(-1, &st, WNOHANG, 0);
        if (w <= 0) { nap(100000000); continue; }
        for (int i = 0; i < 10; i++) if (pids[i] == w && !gone[i]) { gone[i] = 1; stv[i] = st; left--; }
    }
    for (int i = 0; i < 10; i++) {
        if (gone[i]) continue;
        l.n = 0; ls(&l, "SMP-LOCK component "); ls(&l, names[i]); ls(&l, " pid "); lsd(&l, pids[i]);
        ls(&l, " hung 30 s past the deadline: SIGKILL"); le(&l);
        sc(NR_KILL, pids[i], SIGKILL, 0);
        if (wait4(pids[i], &st, 0, 0) == pids[i]) { gone[i] = 1; stv[i] = st; }
    }
    for (int i = 0; i < 10; i++) {
        l.n = 0; ls(&l, "SMP-LOCK component "); ls(&l, names[i]); ls(&l, " pid "); lsd(&l, pids[i]);
        ls(&l, " status "); lx(&l, gone[i] ? (U)stv[i] : 0xdead); le(&l);
    }
    take(&z1);
    l.n = 0; ls(&l, "SMP-LOCK user-ticks");
    for (int i = 0; i < z1.n; i++) { lc(&l, ' '); ld(&l, (U)i); lc(&l, ':'); ldelta(&l, i < z0.n ? z0.user[i] : -1, z1.user[i]); }
    le(&l);
    census("stress");
    say("SMP-LOCK done");
}

/* --- SMP-END ------------------------------------------------------------------------------- */
/* --- px166 (stage 3): the kernel lock's ledger, /proc/pax-klock --------------------------------------------------------
   The ledger kind (a test kernel, `pax.klockhold=20` on its command line): the file read, a load on every processor that
   runs threads, the file read again. Each worker is a process of its own (no shared address space, so no shootdown
   enters the measure): for its time it makes system calls (getpid), writes 512 bytes into a pipe of its own and reads
   them back, and maps four pages, touches each (four page faults) and unmaps them. The two reads are printed as the
   file says them, between SMP-LEDGER lines; tests/mpx6-smp.d/rows.py's KLOCK-LEDGER holds the instrument to its closure,
   its exclusion and the known hold (CPU 0's tick holding the lock 20 ms once a second). The end kind's `klock` word
   prints the file once before the end (the testwords kind: the shipped kernel has none, so the open's error is said:
   `open failed, errno 2`). */
static char klock_buf[16384];
/* stage 3a, unit 2 (pax#572): the file read with one open, before anything else: the test kernel makes its text at
   each open and sets its longest holds and waits back to 0 then (`longest since-read`), so a second open (the old
   check) made every window the few microseconds between the two. Opened again only when the read fails, for the
   errno the shipped kernel's line says (SMP-TESTWORDS). */
static void klock_say(const char *begin, const char *endtag, const char *buf, L n) {
    say(begin);
    if (n < 0) {
        L fd = sc(NR_OPEN, "/proc/pax-klock", 0, 0);
        if (fd >= 0) sc(NR_CLOSE, fd, 0, 0);
        struct ln l; l.n = 0; ls(&l, "open failed, errno "); ld(&l, (U)(fd < 0 ? -fd : 0)); le(&l);
    } else if (n > 0) {
        sc(NR_WRITE, 1, buf, n);
    }
    say(endtag);
}
static L klock_dump(const char *begin, const char *endtag) {
    L n = readfile("/proc/pax-klock", klock_buf, sizeof klock_buf);
    klock_say(begin, endtag, klock_buf, n);
    return n;
}
/* The kernel lock's held counter, /proc/pax-held (shipped): the file between `SMP-HELD <tag> begin` and `end`,
   or `SMP-HELD <tag> missing errno E` (tests/mpx6-smp.d/rows.py's KLOCK-HELD-SAMPLE, every read; KLOCK-HELD-LEDGER, the
   reads beside the ledger kind's). `file_say` prints a read `n` bytes long already made into `buf`. */
static void file_say(const char *path, const char *what, const char *tag, const char *buf, L n) {
    struct ln l; l.n = 0; ls(&l, what); ls(&l, tag);
    if (n < 0) {
        L fd = sc(NR_OPEN, path, 0, 0);
        if (fd >= 0) sc(NR_CLOSE, fd, 0, 0);
        ls(&l, " missing errno "); ld(&l, (U)(fd < 0 ? -fd : 0)); le(&l);
        return;
    }
    ls(&l, " begin"); le(&l);
    if (n > 0) sc(NR_WRITE, 1, buf, n);
    l.n = 0; ls(&l, what); ls(&l, tag); ls(&l, " end"); le(&l);
}
static void file_dump(const char *path, const char *what, const char *tag) {
    file_say(path, what, tag, klock_buf, readfile(path, klock_buf, sizeof klock_buf));
}
/* ... and right after it /proc/pax-calls, the per-call table and the holds' histograms (`SMP-CALLS <tag>`, the same
   way: KLOCK-HELD-CALLS, KLOCK-HELD-HIST and KLOCK-HELD-INNER). */
static void held_dump(const char *tag) {
    file_dump("/proc/pax-held", "SMP-HELD ", tag);
    file_dump("/proc/pax-calls", "SMP-CALLS ", tag);
}
/* The ledger kind's reads in pairs (rows.py's KLOCK-HELD-LEDGER (b), each processor's held cycles against its ledger
   holds): /proc/pax-klock, /proc/pax-held and /proc/pax-calls all read before any is printed, then printed as
   klock_dump and held_dump print them, and `SMP-LEDGER pair R cycles N`, the TSC from before the ledger's open to after
   the held read. The two files' windows then differ by the holds closed between the two reads alone, and those fit in
   N (one holder at a time). Printed between the reads, the ledger's text (some 4 KB written to the console holding the
   kernel lock: 150 to 220 ms on a nested host) fell in the ledger's window and not the counter's at read 0, and in the
   counter's alone at read 1. On one processor the two writes cancel; but the probe sleeps in wait4 between the reads
   and may wake on another processor, and then the first carried a write in its ledger alone and the second one in its
   counter alone (red by (b) at the first wherever the write outlasts the counter's per-take margin). */
static char pair_held[16384], pair_calls[16384];
static void ledger_pair(int r) {
    U t0 = rdtsc();
    L nk = readfile("/proc/pax-klock", klock_buf, sizeof klock_buf);
    L nh = readfile("/proc/pax-held", pair_held, sizeof pair_held);
    U t1 = rdtsc();
    L nc = readfile("/proc/pax-calls", pair_calls, sizeof pair_calls);
    const char *tag = r ? "ledger-1" : "ledger-0";
    klock_say(r ? "SMP-LEDGER read 1 begin" : "SMP-LEDGER read 0 begin",
              r ? "SMP-LEDGER read 1 end" : "SMP-LEDGER read 0 end", klock_buf, nk);
    file_say("/proc/pax-held", "SMP-HELD ", tag, pair_held, nh);
    file_say("/proc/pax-calls", "SMP-CALLS ", tag, pair_calls, nc);
    struct ln l; l.n = 0; ls(&l, "SMP-LEDGER pair "); ld(&l, (U)r); ls(&l, " cycles "); ld(&l, t1 - t0); le(&l);
}
/* Stage 3a, unit 2 (§7): the test build's frames audit, /proc/pax-frames (every live space's user leaves held to
   kernel/frames), between `SMP-MEM audit begin` and `end`. */
static void audit_dump(void) {
    L n = readfile("/proc/pax-frames", klock_buf, sizeof klock_buf);
    say("SMP-MEM audit begin");
    if (n < 0) { struct ln l; l.n = 0; ls(&l, "frames-audit: refused: /proc/pax-frames errno "); ld(&l, (U)-n); le(&l); }
    else if (n > 0) sc(NR_WRITE, 1, klock_buf, n);
    say("SMP-MEM audit end");
}
static void ledger_worker(U ms) {
    int fds[2];
    if (sc(NR_PIPE2, fds, 0, 0) < 0) exit_group(3);
    char b[512];
    for (int i = 0; i < 512; i++) b[i] = (char)i;
    U stop = rdtsc() + cycles_of_ms(ms);
    while (rdtsc() < stop) {
        for (int i = 0; i < 8; i++) getpid();
        sc(NR_WRITE, fds[1], b, 512);
        sc(NR_READ, fds[0], b, 512);
        volatile char *pg = map(4 * 4096, PROT_RW, MAP_PRIVATE_ANON);
        if ((L)pg < 0) exit_group(4);
        for (int i = 0; i < 4; i++) pg[i * 4096] = 1;
        sc(NR_MUNMAP, pg, 4 * 4096, 0);
    }
    exit_group(0);
}
static void row_ledger(void) {
    struct snap z;
    struct ln l;
    int n = take(&z) && z.active > 0 ? (int)z.active : 1;
    if (n > MAXC) n = MAXC;
    U ms = 3000;
    L pids[MAXC];
    ledger_pair(0);
    int k = 0;
    for (; k < n; k++) {
        pids[k] = fork();
        if (pids[k] == 0) ledger_worker(ms);
        if (pids[k] < 0) break;
    }
    l.n = 0; ls(&l, "SMP-LEDGER load workers "); ld(&l, (U)k); ls(&l, " ms "); ld(&l, ms); le(&l);
    for (int i = 0; i < k; i++) { int st; wait4(pids[i], &st, 0, 0); }
    ledger_pair(1);
    say("SMP-LEDGER done");
}
static void end(const char *how) {
    U cmd = same(how, "halt") ? 0xcdef0123ul : same(how, "poweroff") ? 0x4321fedcul : 0x01234567ul;
    struct snap z;
    struct ln l;
    L pids[MAXC];
    int n = (int)(started_cpus < MAXC ? started_cpus : MAXC);
    for (int i = 0; i < n; i++) { pids[i] = fork(); if (!pids[i]) for (;;) work(1ul << 20); }
    nap(200000000);
    take(&z);
    l.n = 0; ls(&l, "SMP-END spinners "); ld(&l, (U)n); ls(&l, " on cpus");
    int any = 0;
    for (int i = 0; i < z.n; i++) for (int j = 0; j < n; j++) if (z.cur[i] == pids[j]) { lc(&l, any ? ',' : ' '); ld(&l, (U)i); any = 1; }
    if (!any) ls(&l, " -");
    le(&l);
    l.n = 0; ls(&l, "SMP-END asking reboot(2) "); ls(&l, how); le(&l);
    L r = sc6(NR_REBOOT, 0xfee1deadl, 672274793l, (L)cmd, 0, 0, 0);
    l.n = 0; ls(&l, "SMP-END reboot(2) returned "); lsd(&l, r); le(&l);
    exit_group(1);
}

/* --- the panic kinds: a spinner on every processor until a test build's test panic stops them --- */
static void spin(void) {
    struct ln l;
    int n = (int)(started_cpus < MAXC ? started_cpus : MAXC);
    for (int i = 0; i < n; i++) { L p = fork(); if (!p) for (;;) work(1ul << 20); }
    l.n = 0; ls(&l, "SMP-PANIC spinners "); ld(&l, (U)n); le(&l);
    for (;;) nap(1000000000);
}

/* --- SMP-REFUSE (one processor runs threads: the one, nosmp and cap1 boots) ----------------------
   Faults the page tables refuse are still refused (kernel/vm retries a fault only when the page is present at its
   routing and allows the access): a write to a read-only page, a fetch from a page without PROT_EXEC, a read of the
   kernel's half. Each in a child whose SIGSEGV handler exits 11: `refused yes` is that status (0xb00), a child the
   access let through exits 0. */
__attribute__((force_align_arg_pointer)) static void h_refused(int s) { (void)s; exit_group(11); }
static void refuse_one(const char *what, int how) {
    struct ln l;
    int st = 0;
    L p = fork();
    if (!p) {
        on(SIGSEGV, h_refused);
        if (how == 0) {
            volatile U *q = map(4096, PROT_R, MAP_PRIVATE_ANON);
            q[0] = 1;
        } else if (how == 1) {
            volatile unsigned char *q = map(4096, PROT_RW, MAP_PRIVATE_ANON);
            q[0] = 0xc3; /* ret */
            ((void (*)(void))(U)q)();
        } else {
            volatile U *q = (volatile U *)0xffffffff80000000ul;
            U v = *q;
            __asm__ volatile("" :: "r"(v));
        }
        exit_group(0);
    }
    L w = wait4(p, &st, 0, 0);
    l.n = 0; ls(&l, "SMP-REFUSE "); ls(&l, what); ls(&l, w == p && st == 0xb00 ? " refused yes" : " refused no");
    ls(&l, " status "); lx(&l, w == p ? (U)st : 0xdead); le(&l);
}
static void row_refuse(void) {
    refuse_one("write-ro", 0);
    refuse_one("fetch-nx", 1);
    refuse_one("kernel-read", 2);
    say("SMP-REFUSE done");
}

/* KLOCK-HELD-FUTEX (`one`, one processor): futex calls of every outcome but a wake that wakes, a known number of each,
   between two reads of /proc/pax-held (`SMP-HELD futex-0`, `futex-1`): 100 wakes with no waiter, 50 waits whose word
   differs, 10 waits whose absolute deadline (1 ns on CLOCK_MONOTONIC) has passed, and 3 waits of 20 ms that park and
   time out. Nothing else on the processor makes a futex call meanwhile (the probe has no thread here). */
static volatile int futex_word;
static void row_futex(void) {
    held_dump("futex-0");
    futex_word = 7;
    for (int i = 0; i < 100; i++) futex(&futex_word, FUTEX_WAKE_PRIVATE, 1);
    for (int i = 0; i < 50; i++) futex(&futex_word, FUTEX_WAIT_PRIVATE, 6);
    U past[2] = {0, 1};
    for (int i = 0; i < 10; i++) sc6(NR_FUTEX, (L)&futex_word, 9 | 128, 7, (L)past, 0, 0xffffffff);
    U rel[2] = {0, 20000000};
    for (int i = 0; i < 3; i++) sc6(NR_FUTEX, (L)&futex_word, FUTEX_WAIT_PRIVATE, 7, (L)rel, 0, 0);
    held_dump("futex-1");
    say("SMP-FUTEX done wake0 100 eagain 50 passed 10 parked 3 timedout 3");
}

/* RET-FAST (`one`, one processor): the return's fast way, counted on /proc/pax-held's `klock-held ret-ways` line
   between two reads (`SMP-HELD ret-0`, `ret-1`) around 2,000 getppid calls. Nothing is pending for the probe
   meanwhile: no signal, stop or trace, so each call's return may skip the walk. */
static void row_retfast(void) {
    held_dump("ret-0");
    for (int i = 0; i < 2000; i++) sc(NR_GETPPID, 0, 0, 0);
    held_dump("ret-1");
    say("SMP-RETFAST done calls 2000");
}

/* RET-MASK (rows.py): 2,000 rt_sigprocmask calls that each change the mask, nothing pending, between two reads
   (`SMP-HELD mask-0`, `mask-1`): no signal the new mask could let through, so each return may skip the walk. Then 20
   signals raised while blocked, by tgkill (the thread's own) and by kill (the process's) in turn, and two calls made
   while it waits, so that a walk has found nothing to take and cleared the return's words: `start S held H after A`,
   the handler's count before the raise, before the unblocking call and right after it. */
static void row_retmask(void) {
    struct ln l;
    U set = 1ul << (SIGUSR1 - 1);
    on(SIGUSR1, h_usr1);
    held_dump("mask-0");
    for (int i = 0; i < 1000; i++) {
        sc6(NR_SIGPROCMASK, 0, (L)&set, 0, 8, 0, 0); /* SIG_BLOCK */
        sc6(NR_SIGPROCMASK, 1, (L)&set, 0, 8, 0, 0); /* SIG_UNBLOCK */
    }
    held_dump("mask-1");
    for (int k = 0; k < 20; k++) {
        U start = G->count;
        sc6(NR_SIGPROCMASK, 0, (L)&set, 0, 8, 0, 0);
        if (k & 1) sc(NR_KILL, getpid(), SIGUSR1, 0);
        else sc(NR_TGKILL, getpid(), gettid(), SIGUSR1);
        sc(NR_GETPPID, 0, 0, 0);
        sc(NR_GETPPID, 0, 0, 0);
        U held = G->count;
        sc6(NR_SIGPROCMASK, 1, (L)&set, 0, 8, 0, 0);
        U after = G->count;
        l.n = 0; ls(&l, "SMP-RETMASK sample "); ld(&l, (U)k); ls(&l, k & 1 ? " process start " : " thread start "); ld(&l, start);
        ls(&l, " held "); ld(&l, held); ls(&l, " after "); ld(&l, after); le(&l);
    }
    say("SMP-RETMASK done calls 2000");
}

/* --- SIG-PROMPT (`sigprompt`) ------------------------------------------------------------- */
/* A signal raised on one processor is taken by a thread running on another at that thread's next return to ring 3
   (rows.py's SIG-PROMPT). A process of two threads, alone on four processors and so each on its own (nothing pins
   them: the kernel ignores sched_setaffinity): its main thread blocks SIGUSR2 and raises; its second
   thread blocks nothing and calls getppid in a loop (mode 1) or spins in ring 3 (mode 2). A SIGUSR1 by
   tgkill is the second thread's own; a SIGUSR2 by kill is the process's, whose only taker is the second thread, not
   its leader. SP_SAMPLES raises of each of the four: a call-loop sample prints the loop's count read before the raise,
   read right after it returns and read in the handler (`before B after A at H`), a spinner sample the TSC from just
   before the raise to the handler (`latency-us U`); each the handling thread's id against the second thread's and the
   signal taken, or `taken no` when no handler ran within a second. */
#define SP_SAMPLES 20
__attribute__((force_align_arg_pointer)) static void h_prompt(int s) {
    G->pat = G->pcalls; G->phit = rdtsc(); G->ptid = (U)gettid(); G->psig = (U)s;
    __atomic_add_fetch(&G->pn, 1, __ATOMIC_SEQ_CST);
}
static void sp_target(void *arg) {
    (void)arg;
    U set = 1ul << (SIGUSR2 - 1);
    sc6(NR_SIGPROCMASK, 1, (L)&set, 0, 8, 0, 0); /* SIG_UNBLOCK: the main thread's mask came with the clone */
    G->t2 = (U)gettid(); G->tready = 1;
    for (;;) {
        U m = G->pmode;
        if (m == 1) { sc(NR_GETPPID, 0, 0, 0); G->pcalls++; }
        else if (m == 3) return;
        else G->spins++;
    }
}
static void row_sigprompt(void) {
    struct ln l;
    int st = 0;
    G->tready = 0; G->pmode = 2; G->pn = 0;
    L cp = fork();
    if (!cp) {
        static const char *const cases[4] = { "call thread", "call process", "spin thread", "spin process" };
        U set = 1ul << (SIGUSR2 - 1);
        sc6(NR_SIGPROCMASK, 0, (L)&set, 0, 8, 0, 0); /* SIG_BLOCK */
        on(SIGUSR1, h_prompt);
        on(SIGUSR2, h_prompt);
        struct thr t;
        spawn(&t, sp_target, 0);
        if (!await(&G->tready, 2000)) { say("SMP-SIGPROMPT no second thread"); exit_group(1); }
        for (int c = 0; c < 4; c++) {
            int calls = c < 2, group = c & 1;
            G->pmode = calls ? 1 : 2;
            U w0 = calls ? G->pcalls : G->spins, ready = rdtsc() + cycles_of_ms(1000);
            while ((calls ? G->pcalls : G->spins) < w0 + 1000 && rdtsc() < ready) {}
            for (int k = 0; k < SP_SAMPLES; k++) {
                U n0 = G->pn, before = G->pcalls, t0 = rdtsc();
                if (group) sc(NR_KILL, getpid(), SIGUSR2, 0);
                else sc(NR_TGKILL, getpid(), (L)G->t2, SIGUSR1);
                U after = G->pcalls, until = rdtsc() + cycles_of_ms(1000);
                while (G->pn == n0 && rdtsc() < until) {}
                l.n = 0; ls(&l, "SMP-SIGPROMPT "); ls(&l, cases[c]); lc(&l, ' '); ld(&l, (U)k);
                if (G->pn == n0) {
                    ls(&l, " taken no");
                } else {
                    if (calls) {
                        ls(&l, " before "); ld(&l, before); ls(&l, " after "); ld(&l, after); ls(&l, " at "); ld(&l, G->pat);
                    } else {
                        ls(&l, " latency-us "); ld(&l, us_of(G->phit - t0));
                    }
                    ls(&l, G->ptid == G->t2 ? " tid-ok yes" : " tid-ok no"); ls(&l, " sig "); ld(&l, G->psig);
                }
                le(&l);
            }
        }
        G->pmode = 3;
        join(&t);
        exit_group(0);
    }
    L r = wait4(cp, &st, 0, 0);
    l.n = 0; ls(&l, "SMP-SIGPROMPT done samples "); ld(&l, SP_SAMPLES); ls(&l, " status ");
    lx(&l, r == cp ? (U)st : 0xdead); le(&l);
}

/* --- SMP-TRACE-EXIT and SMP-TRACE-INT (`trace`) ---------------------------------------------- */
#define NR_PTRACE 101
#define PTRACE_TRACEME 0
#define PTRACE_CONT 7
#define PTRACE_SETOPTIONS 0x4200
#define PTRACE_SEIZE 0x4206
#define PTRACE_INTERRUPT 0x4207
#define WALL 0x40000000
static L ptrace(L req, L pid, L addr, L data) { return sc6(NR_PTRACE, req, pid, addr, data, 0, 0); }
/* wait4(pid, WNOHANG | __WALL) every 1 ms for at most `ms`: the pid reported (its status in *st), 0 when none
   came, the error when it is one. Nothing here waits unbounded: a stop or death that never comes is named. */
static L wait_for(L pid, int *st, U ms) {
    U end = rdtsc() + cycles_of_ms(ms);
    for (;;) {
        L w = wait4(pid, st, WNOHANG | WALL, 0);
        if (w != 0 || rdtsc() >= end) return w;
        nap(1000000);
    }
}
/* What is left of a round's group, ended: SIGKILL readies a tracee in any stop; 2 s of reaping at most. */
static void end_group(L p) {
    int st;
    sc(NR_KILL, p, SIGKILL, 0);
    U end = rdtsc() + cycles_of_ms(2000);
    while (rdtsc() < end) { L w = wait4(-1, &st, WNOHANG | WALL, 0); if (w < 0) break; if (w == 0) nap(1000000); }
}
static struct thr tx;
/* The second thread spins; in a loop round it calls sched_yield on every turn too, once its leader has seen it on
   another processor (so the round is set up as a spinning one is, and the far park, if any, finds it in its loop). */
static void tx_body(void *arg) {
    U loop = (U)arg;
    __atomic_add_fetch(&G->started, 1, __ATOMIC_SEQ_CST);
    for (;;) { G->spins++; if (loop && G->tcpu >= 0) yield(); }
}
/* The traced group: PTRACE_TRACEME and a SIGSTOP, then a second thread that spins (or yields in a loop), seen on
   another processor (50 looks 2 ms apart at most), then exit_group(37). */
static __attribute__((noreturn)) void tx_child(U loop) {
    ptrace(PTRACE_TRACEME, 0, 0, 0);
    sc(NR_KILL, getpid(), SIGSTOP, 0);
    if (spawn(&tx, tx_body, (void *)loop) <= 0) exit_group(111);
    U end = rdtsc() + cycles_of_ms(2000);
    while (!G->started && rdtsc() < end) yield();
    struct snap z;
    G->tcpu = -1;
    for (int k = 0; k < 50 && G->tcpu < 0; k++) {
        if (take(&z)) {
            L c = cpu_of(&z, tx.tid), m = cpu_of(&z, gettid());
            if (c >= 0 && c != m) G->tcpu = c;
        }
        if (G->tcpu < 0) nap(2000000);
    }
    exit_group(37);
    __builtin_unreachable(); /* exit_group loops on its call */
}
static void lstat(struct ln *l, L have, int st) { if (have) lx(l, (U)(unsigned)st); else lc(l, '-'); }
/* The tracer's SIGCHLD: a handler without SA_RESTART, so each stop and death its tracees report ends its 1 ms nap at
   once (the kernel raises SIGCHLD where it parks a tracee) rather than at CPU 0's next tick: the stillness check below
   then begins where the stop was reported, not up to a tick later, when a thread stopped from afar would already be
   switched off at its own tick. */
static volatile U chld;
__attribute__((force_align_arg_pointer)) static void h_chld(int s) { (void)s; chld++; }
static void nap_until(U end) { while (rdtsc() < end) nap(1000000); }
/* One round, the probe the tracer (options TRACECLONE | TRACEEXIT): the group's first stop, its clone (the leader's
   PTRACE_EVENT_CLONE and the thread's first stop, either first), both resumed; then the leader's exit_group: both
   threads' PTRACE_EVENT_EXIT within 2 s; the thread's spins over the next 20 ms and the processor it is current on
   (stopped means stopped); both CONTed; both deaths within 2 s; then ECHILD. */
static void trace_exit_round(int r, U loop) {
    struct ln l;
    struct snap z;
    int st = 0, lst = 0, tst = 0, dst[2] = { 0, 0 };
    L p, t = 0, w, ran = -1, cur = -1, echild = 0;
    int lhave = 0, thave = 0, stops = 0, deaths = 0;
    const char *failed = "none";
    G->started = 0; G->spins = 0; G->tcpu = -2;
    p = fork();
    if (!p) tx_child(loop);
    do {
        if (p < 0) { failed = "fork"; break; }
        w = wait_for(p, &st, 2000);
        if (w != p || st != 0x137f) { failed = "initial-stop"; break; }
        if (ptrace(PTRACE_SETOPTIONS, p, 0, 0x48) || ptrace(PTRACE_CONT, p, 0, 0)) { failed = "options"; break; }
        int seen = 0;
        for (int k = 0; k < 2 && seen != 3; k++) {
            w = wait_for(-1, &st, 2000);
            if (w <= 0) break;
            if (w == p && st == 0x3057f) seen |= 1;
            else if (w != p && st == 0x137f) { seen |= 2; t = w; }
        }
        if (seen != 3) { failed = "clone"; break; }
        if (ptrace(PTRACE_CONT, t, 0, 0) || ptrace(PTRACE_CONT, p, 0, 0)) { failed = "resume"; break; }
        failed = "exit";
        U end = rdtsc() + cycles_of_ms(2200); /* the leader's looks first: 100 ms at most */
        while (stops < 2 && rdtsc() < end) {
            w = wait4(-1, &st, WNOHANG | WALL, 0);
            if (w == 0) { nap(1000000); continue; }
            if (w < 0) break;
            if (w == p && !lhave) { lhave = 1; lst = st; if (st == 0x6057f) stops++; }
            else if (w == t && !thave) { thave = 1; tst = st; if (st == 0x6057f) stops++; }
        }
        if (stops != 2) break;
        U s0 = G->spins;
        nap_until(rdtsc() + cycles_of_ms(20)); /* 20 ms by the TSC: a SIGCHLD may end a nap early */
        ran = (L)(G->spins - s0);
        if (take(&z)) cur = cpu_of(&z, t);
        if (ptrace(PTRACE_CONT, t, 0, 0) || ptrace(PTRACE_CONT, p, 0, 0)) { failed = "cont"; break; }
        end = rdtsc() + cycles_of_ms(2000);
        while (deaths < 2 && rdtsc() < end) {
            w = wait4(-1, &st, WNOHANG | WALL, 0);
            if (w == 0) { nap(1000000); continue; }
            if (w < 0) break;
            if ((st & 0x7f) == 0) dst[deaths++] = st;
        }
        echild = wait4(-1, &st, WNOHANG | WALL, 0);
        if (deaths == 2 && echild == -10) failed = "none";
    } while (0);
    if (p > 0 && (deaths != 2 || echild != -10)) end_group(p);
    l.n = 0; ls(&l, "SMP-TRACE-EXIT round "); ld(&l, (U)r); ls(&l, loop ? " yield" : " spin");
    ls(&l, " thread-cpu "); lsd(&l, G->tcpu); ls(&l, " exit-stops "); ld(&l, (U)stops);
    ls(&l, " leader "); lstat(&l, lhave, lst); ls(&l, " thread "); lstat(&l, thave, tst);
    ls(&l, " ran-after "); if (ran >= 0) lsd(&l, ran); else lc(&l, '-');
    ls(&l, " current-after "); if (cur >= 0) lsd(&l, cur); else lc(&l, '-');
    ls(&l, " deaths "); ld(&l, (U)deaths); ls(&l, " statuses ");
    lstat(&l, deaths > 0, dst[0]); lc(&l, ' '); lstat(&l, deaths > 1, dst[1]);
    ls(&l, " echild "); if (stops == 2) lsd(&l, echild); else lc(&l, '-');
    ls(&l, " failed-at "); ls(&l, failed); le(&l);
}
static void row_trace_exit(int rounds) {
    on(17, h_chld); /* SIGCHLD */
    for (int r = 0; r < rounds; r++) trace_exit_round(r, (U)(r & 1));
    on(17, 0);
    say("SMP-TRACE-EXIT done");
}
/* A seized tracee spinning on another processor, interrupted `rounds` times: before each, seen current on a
   processor not this one (20 looks 1 ms apart at most); the latency from the request to the stop's report
   (wait4 asked without a pause), its status, the CONT's return, and whether it spins again 20 ms after. */
static void row_trace_int(int rounds) {
    struct ln l;
    struct snap z;
    int st = 0;
    if (started_cpus < 2) { say("SMP-TRACE-INT one processor: not run"); return; }
    G->started = 0; G->spins = 0;
    L p = fork();
    if (p < 0) { say("SMP-TRACE-INT fork failed"); return; }
    if (!p) {
        __atomic_add_fetch(&G->started, 1, __ATOMIC_SEQ_CST);
        for (;;) G->spins++;
    }
    U end = rdtsc() + cycles_of_ms(2000);
    while (!G->started && rdtsc() < end) nap(1000000);
    L sz = ptrace(PTRACE_SEIZE, p, 0, 0);
    l.n = 0; ls(&l, "SMP-TRACE-INT seize "); lsd(&l, sz); ls(&l, " cpu ");
    L c0 = -1;
    if (take(&z)) { L x = cpu_of(&z, p), m = cpu_of(&z, gettid()); if (x >= 0 && x != m) c0 = x; }
    lsd(&l, c0); le(&l);
    for (int k = 0; k < rounds && sz == 0; k++) {
        L c = -1;
        for (int j = 0; j < 20 && c < 0; j++) {
            if (take(&z)) { L x = cpu_of(&z, p), m = cpu_of(&z, gettid()); if (x >= 0 && x != m) c = x; }
            if (c < 0) nap(1000000);
        }
        U t0 = rdtsc();
        L req = ptrace(PTRACE_INTERRUPT, p, 0, 0), w = 0;
        U e = t0 + cycles_of_ms(500);
        while (w == 0 && rdtsc() < e) w = wait4(p, &st, WNOHANG | WALL, 0);
        U us = us_of(rdtsc() - t0);
        L cont = w == p ? ptrace(PTRACE_CONT, p, 0, 0) : -1;
        U s0 = G->spins;
        nap(20000000);
        int ran = G->spins != s0;
        l.n = 0; ls(&l, "SMP-TRACE-INT round "); ld(&l, (U)k); ls(&l, " cpu "); lsd(&l, c); ls(&l, " req "); lsd(&l, req);
        ls(&l, " status "); lstat(&l, w == p, st); ls(&l, " us "); ld(&l, us); ls(&l, " cont "); lsd(&l, cont);
        ls(&l, " ran "); ls(&l, ran ? "yes" : "no"); le(&l);
    }
    end_group(p);
    say("SMP-TRACE-INT done");
}
/* SMP-STOPWRITE: SIGSTOP to a process writing a pipe on another processor (mpx5-jobs' orphaned group's check, `it
   runs on`, made to happen often). Its one thread writes a byte a call and spins 20 us between calls, so the stop
   finds it inside write(2) as often as in ring 3. A call already in progress when the stop comes completes (Linux
   allows it too); the stop takes effect before the thread is back in ring 3: at most that one byte after the stop,
   never two, and none once the stop has taken effect (50 ms on). The writer's first write seen before the first
   round. Each round: the writer seen on another processor (looked for up to 2 s, the looks printed), the pipe drained,
   SIGSTOP; at once (settle 0) or 50 ms on (settle 50), the pipe drained
   again; the bytes and the writer's ring-3 turns over the next 300 ms; its stop's status (WUNTRACED, 2 s at most),
   SIGCONT and its status (WCONTINUED), its bytes in the 30 ms after. Each drain ends at DRAIN_MS if the pipe has not
   run empty by then (pax#1015); the round's line counts the drains that did. */
#define O_NONBLOCK 0x800
static void sw_writer(int fd) {
    char c = 't';
    U gap = tsc_hz / 50000;
    for (;;) {
        sc(NR_WRITE, fd, &c, 1);
        G->spins++;
        U e = rdtsc() + gap;
        while (rdtsc() < e) {}
    }
}
/* pax#1015: a drain ends when the pipe is empty, or DRAIN_MS of the TSC after it began if a writer still running keeps
   it from ever being empty: under TCG a reader and a writer of a byte a call can hand the kernel lock back and forth for
   minutes, each read finding the byte just written. The drains that ended at the bound are counted for the round's
   line. */
#define DRAIN_MS 200
static U drains_bounded;
static U drain(int fd) {
    char b[512];
    U n = 0, end = rdtsc() + cycles_of_ms(DRAIN_MS);
    L r;
    while ((r = sc(NR_READ, fd, b, sizeof b)) > 0) {
        n += (U)r;
        if (rdtsc() >= end) { drains_bounded++; break; }
    }
    return n;
}
static L wait_status(L pid, int *st, L opt, U ms) {
    U end = rdtsc() + cycles_of_ms(ms);
    for (;;) {
        L w = wait4(pid, st, WNOHANG | opt, 0);
        if (w != 0 || rdtsc() >= end) return w;
        nap(1000000);
    }
}
static void row_stop_write(int rounds) {
    struct ln l;
    struct snap z;
    int p[2], st;
    if (sc(NR_PIPE2, p, O_NONBLOCK, 0)) { say("SMP-STOPWRITE pipe2 failed"); say("SMP-STOPWRITE done"); return; }
    L w = fork();
    if (!w) { sc(NR_CLOSE, p[0], 0, 0); sw_writer(p[1]); }
    sc(NR_CLOSE, p[1], 0, 0);
    /* the writer started (its first write seen; 2 s at most) before the first round's set-up */
    U up = rdtsc() + cycles_of_ms(2000);
    while (!G->spins && rdtsc() < up) nap(1000000);
    for (int r = 0; r < rounds; r++) {
        U settle = (r & 1) ? 50 : 0, db0 = drains_bounded;
        L wc = -1, mc = -1;
        /* the round's set-up: the writer looked for until it is current on another processor than the prober's, a
           look every 1 ms (CPU 0's tick, 10 ms, in practice) for 2 s at most; the looks it took are printed, and a
           round whose writer was never seen elsewhere keeps the last look's processors for the row to name */
        U looks = 0, end = rdtsc() + cycles_of_ms(2000);
        for (;;) {
            looks++;
            if (take(&z)) { wc = cpu_of(&z, w); mc = cpu_of(&z, gettid()); }
            if (started_cpus < 2 || (wc >= 0 && wc != mc) || rdtsc() >= end) break;
            nap(1000000);
        }
        drain(p[0]);
        sc(NR_KILL, w, SIGSTOP, 0);
        if (settle) nap(settle * 1000000);
        drain(p[0]);
        U s0 = G->spins;
        nap(300000000);
        U after = drain(p[0]), turns = G->spins - s0;
        int s1 = 0, s2 = 0;
        L a = wait_status(w, &s1, WUNTRACED, 2000);
        sc(NR_KILL, w, SIGCONT, 0);
        L b = wait_status(w, &s2, WCONTINUED, 2000);
        nap(30000000);
        U again = drain(p[0]);
        l.n = 0; ls(&l, "SMP-STOPWRITE round "); ld(&l, (U)r); ls(&l, " settle "); ld(&l, settle);
        ls(&l, " writer-cpu "); lcpu(&l, wc); ls(&l, " me-cpu "); lcpu(&l, mc); ls(&l, " looks "); ld(&l, looks);
        ls(&l, " bytes-after "); ld(&l, after); ls(&l, " turns-after "); ld(&l, turns);
        ls(&l, " stop-status "); lstat(&l, a == w, s1); ls(&l, " cont-status "); lstat(&l, b == w, s2);
        ls(&l, " bytes-resumed "); ld(&l, again); ls(&l, " drains-bounded "); ld(&l, drains_bounded - db0); le(&l);
    }
    sc(NR_KILL, w, SIGKILL, 0);
    wait4(w, &st, 0, 0);
    say("SMP-STOPWRITE done");
}
/* SMP-STOPWRITE-BOUND (pax#1015): the rounds' drain() against a writer that keeps the pipe full. The filler writes up
   to 64 KiB a call back to back (the bytes it put in counted in the shared page), so the pipe never runs empty while it
   runs; the drainer calls drain() and says how long it took and what it read, then waits to be ended, so the pipe keeps
   its reader. Each asks for a processor of its own (1 and 0), which PAX accepts and does not yet honour, so where they
   run is read, not set. The prober sleeps through the drain's first 1.2 s in one sleep (on two processors each of its
   wake-ups takes a processor from the pair), looks where both run, waits up to 5 s in all for the drainer, then ends
   the filler and only then the drainer: a write to a pipe with no reader would be a SIGPIPE, which the kernel reports
   and every trace row counts against the boot. A drain that reads until the pipe is empty does not return within 1 s
   here (it can come back later, when the filler is off its processor long enough to let the pipe run empty). */
static char sb_fill[65536];
static void row_stop_bound(void) {
    struct ln l;
    struct snap z;
    int p[2], st;
    if (started_cpus < 2) { say("SMP-STOPWRITE-BOUND one processor: not run"); return; }
    if (sc(NR_PIPE2, p, O_NONBLOCK, 0)) { say("SMP-STOPWRITE-BOUND pipe2 failed"); say("SMP-STOPWRITE-BOUND done"); return; }
    G->started = 0; G->done = 0; G->got = 0; G->count = 0; G->hit = 0;
    L f = fork();
    if (!f) {
        U cpu1 = 2;
        sc(NR_SETAFFINITY, 0, 8, &cpu1);
        sc(NR_CLOSE, p[0], 0, 0);
        for (;;) {
            L r = sc(NR_WRITE, p[1], sb_fill, sizeof sb_fill);
            if (r > 0) { G->hit += (U)r; G->started = 1; }
        }
    }
    L d = fork();
    if (!d) {
        U cpu0 = 1;
        sc(NR_SETAFFINITY, 0, 8, &cpu0);
        sc(NR_CLOSE, p[1], 0, 0);
        U up = rdtsc() + cycles_of_ms(2000);
        while (!G->started && rdtsc() < up) nap(1000000);
        U t0 = rdtsc();
        G->got = drain(p[0]);
        G->count = us_of(rdtsc() - t0) / 1000;
        G->done = 1;
        for (;;) nap(1000000000); /* the pipe keeps its reader until the filler is gone */
    }
    if (d < 0 && f > 0) { sc(NR_KILL, f, SIGKILL, 0); wait4(f, &st, 0, 0); f = -1; } /* no drainer: no reader */
    sc(NR_CLOSE, p[0], 0, 0);
    sc(NR_CLOSE, p[1], 0, 0);
    U end = rdtsc() + cycles_of_ms(5000);
    nap(1200000000);
    L fc = -1, dc = -1;
    if (take(&z)) { fc = cpu_of(&z, f); dc = cpu_of(&z, d); }
    while (!G->done && rdtsc() < end) nap(100000000);
    U done = G->done, ms = G->count, got = G->got, written = G->hit;
    if (f > 0) { sc(NR_KILL, f, SIGKILL, 0); wait4(f, &st, 0, 0); }
    if (d > 0) { sc(NR_KILL, d, SIGKILL, 0); wait4(d, &st, 0, 0); }
    l.n = 0; ls(&l, "SMP-STOPWRITE-BOUND filler-cpu "); lcpu(&l, fc); ls(&l, " drainer-cpu "); lcpu(&l, dc);
    ls(&l, " ended "); ls(&l, done ? "yes" : "no"); ls(&l, " ms "); if (done) ld(&l, ms); else lc(&l, '-');
    ls(&l, " bytes "); if (done) ld(&l, got); else lc(&l, '-');
    ls(&l, " written "); ld(&l, written); le(&l);
    say("SMP-STOPWRITE-BOUND done");
}

/* --- the memory kind (stage 3a, unit 2): the memory calls, several processors at once ----------------------------- */
/* MEM-FRAMES-EXACT: a churner process a processor (every second one with a second thread) maps, unmaps, protects and
   (its main thread) moves the break for 2 s, writing in every page its own stamp (the thread's tid and the page's
   address) and checking the stamps before each unmap and after each read-only spell: a frame in two leaves shows
   another thread's stamp. The 2 s run from one release, made once every churner thread has set up (its break,
   its sibling), and each thread makes at least one call. Free memory is read settled before and after. MEM-BRK-ONE: two threads racing brk, then
   every page under the final break read and written by a checker thread, and the page above it loaded by another (a
   fault wanted). MEM-TLB: 64 rounds, each a fresh reader loading a page in a loop while the round's unmapper unmaps it
   and then says so; the reader's next load must fault (a load that succeeds is stale). MEM-CONVOY: one thread's eager
   64 MiB mmap while its sibling, 200 us later, calls brk (printed). MEM-END: the end asked while another process's two
   threads map and unmap a page in a loop, so its unmaps ask shootdowns. The kernel lock's ledger is read around the
   churn and the convoy. MEM-SHOOT-BUSY (amendment 2; the boot given `pax.slowcall=1500`): thread B unmaps 4096
   present pages off the kernel lock, each page a shootdown of thread A's processor; 1 ms after B begins, A enters a
   getppid with the mark, which a test kernel holds `pax.slowcall` ms under the kernel lock, interrupts off. MEM-VFORK
   (§4's case for kind 5): a vfork child, on a stack of its own, moves the break 200 times, 16 pages each written and
   read back, while its parent's other thread maps and unmaps a page in a loop; the child's brk takes its parent's
   word. MEM-VFORK-WAIT and MEM-EXEC-WAIT (amendment 12, the guards of the entry's wait off the kernel lock, with the
   probe's getppid mark arming `pax.entrygap` around them): six rounds each, then only for a missed window
   (up to 24 rounds for vforkwait; 15 s of retries for execwait). A holder thread grows and
   shrinks its break (16 pages) under `pax.brkgap`; in vforkwait its leader vforks a child that maps and unmaps a page
   for 120 ms while a sibling ends the group at 30 ms, or (odd rounds) the holder ends it itself straight after a grow
   (the space passes to the child), each timed from the child's start (its flag: no round ends before its child
   exists); in execwait a waiter thread maps
   and unmaps while a sibling execs at 30 ms (the area moves). The kernel lock's ledger is read around both. */
#define NR_BRK 12
struct msh {
    volatile U round, warm, flag, tfault, tstale, addr;
    volatile U astart, bdone, bus, blate;
    volatile L btid, rtid;
    volatile U probe_n, probe_ok, above_faulted;
    volatile U ntids;
    volatile L tids[2 * MAXC];
    volatile U zgo, zastart, zaready, zadone, zslow; /* MEM-SHOOT-BUSY */
    volatile L zatid;
    volatile U vstop, vops, vok, vbad; /* MEM-VFORK */
    volatile U gcalls, gbad, gdone, ecalls, ebad; /* MEM-VFORK-WAIT, MEM-EXEC-WAIT */
    volatile U gstarted, gflag; /* MEM-VFORK-WAIT: the children that began; the last one's round + 1 */
    volatile U pready, pint, pgotn; volatile unsigned char pgot[64]; /* MEM-PTY-RUNS: isig-mid's child */
    volatile U sogo, soready, sodone, soquit, sobase; /* STACK-SMP-ONCE */
    volatile U chready, chgo; /* MEM-FRAMES-EXACT: churner threads set up; the release's TSC (0 before it) */
};
static struct msh *M;
__attribute__((force_align_arg_pointer)) static void h_mseg(int s) { (void)s; M->tfault = M->round; M->above_faulted = 1; exit_thread(0); }
static L brk_to(U a) { return sc(NR_BRK, a, 0, 0); }
static U page_up(U x) { return (x + 4095) & ~4095ul; }
static U xr(U *s) { U x = *s; x ^= x << 13; x ^= x >> 7; x ^= x << 17; return *s = x; }
static int failed_ret(L r) { return r < 0 && r > -4096; }
static void mem_tid(void) { U i = __atomic_fetch_add(&M->ntids, 1, __ATOMIC_SEQ_CST); if (i < 2 * MAXC) M->tids[i] = gettid(); }
/* free memory once no processor still runs a thread this kind made (or an exiting one) and a wait has run the reap */
static U mem_free_settled(U *ms, U *left) {
    struct snap z;
    U t0 = rdtsc(), end = t0 + cycles_of_ms(2000);
    for (;;) {
        U k = 4;
        if (take(&z)) {
            k = 0;
            for (int i = 0; i < z.n; i++) {
                if (z.cur[i] == CUR_KERNEL) k++;
                for (U j = 0; j < M->ntids && j < 2 * MAXC; j++) if (z.cur[i] == M->tids[j]) k++;
            }
        }
        *left = k;
        if (!k || rdtsc() >= end) break;
        nap(5000000);
    }
    *ms = us_of(rdtsc() - t0) / 1000;
    int st;
    wait4(-1, &st, WNOHANG, 0);
    return memfree_kb();
}
#define CH_SLOTS 16
#define CH_CAP 1024
struct chs { U seed, tag, tid, end, span, ops, nmap, nunmap, nprot, nbrk, corrupt, failed, live, brk0, brkcur; int dobrk; U a[CH_SLOTS], n[CH_SLOTS];
             U slow_cyc, slow_op, slow_n, slow_a0, slow_a1; };
/* pax#572: each call timed, the slowest named with its pages and the APIC ID it ran on before and after (CPUID leaf 1's
   initial APIC ID: PAX has no getcpu, and a VM exit costs about a microsecond against calls of tens of microseconds) */
enum { OP_MMAP = 1, OP_MUNMAP, OP_MPROTECT, OP_BRK };
static const char *op_name(U op) { return op == OP_MMAP ? "mmap" : op == OP_MUNMAP ? "munmap" : op == OP_MPROTECT ? "mprotect" : "brk"; }
static U apic_id(void) { unsigned a = 1, b, c = 0, d; __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d)); return (b >> 24) & 0xff; }
static void ch_time(struct chs *c, U op, U n, U a0, U t0) {
    U t1 = rdtsc(), a1 = apic_id();
    if (t1 - t0 > c->slow_cyc) { c->slow_cyc = t1 - t0; c->slow_op = op; c->slow_n = n; c->slow_a0 = a0; c->slow_a1 = a1; }
}
static void ch_stamp(struct chs *c, U a, U n) { for (U i = 0; i < n; i++) *(volatile U *)(a + i * 4096) = c->tag ^ (a + i * 4096); }
static U ch_check(struct chs *c, U a, U n) {
    U bad = 0;
    for (U i = 0; i < n; i++) if (*(volatile U *)(a + i * 4096) != (c->tag ^ (a + i * 4096))) bad++;
    return bad;
}
static int ch_pick(struct chs *c) {
    int k = (int)(xr(&c->seed) % CH_SLOTS);
    for (int i = 0; i < CH_SLOTS; i++) { int j = (k + i) % CH_SLOTS; if (c->a[j]) return j; }
    return -1;
}
static void ch_unmap(struct chs *c, int j) {
    c->corrupt += ch_check(c, c->a[j], c->n[j]);
    U a0 = apic_id(), t0 = rdtsc();
    if (sc(NR_MUNMAP, c->a[j], c->n[j] * 4096, 0) != 0) c->failed++;
    ch_time(c, OP_MUNMAP, c->n[j], a0, t0);
    c->live -= c->n[j];
    c->a[j] = 0;
    c->n[j] = 0;
    c->nunmap++;
}
static void churn(struct chs *c) {
    c->tid = (U)gettid();
    c->tag = c->tid << 40;
    mem_tid();
    /* set up: counted ready, then the span from the parent's release, which comes once every thread is ready; the
       loop runs at least once, so a thread the host holds back still churns */
    __atomic_add_fetch(&M->chready, 1, __ATOMIC_SEQ_CST);
    while (!M->chgo) yield();
    c->end = M->chgo + c->span;
    do {
        U r = xr(&c->seed) % 16;
        int j = -1;
        c->ops++;
        if (r >= 14 && c->dobrk) { /* the break: up 1-64 pages (each written) or back to its start */
            if (xr(&c->seed) % 4 == 0 || c->brkcur - c->brk0 > 256 * 4096ul) {
                U a0 = apic_id(), t0 = rdtsc();
                if ((U)brk_to(c->brk0) != c->brk0) c->failed++;
                ch_time(c, OP_BRK, (c->brkcur - c->brk0) / 4096, a0, t0);
                c->brkcur = c->brk0;
            } else {
                U nb = c->brkcur + (1 + xr(&c->seed) % 64) * 4096;
                U a0 = apic_id(), t0 = rdtsc();
                U got = (U)brk_to(nb);
                ch_time(c, OP_BRK, (nb - c->brkcur) / 4096, a0, t0);
                if (got != nb) { c->failed++; continue; }
                for (U q = c->brkcur; q < nb; q += 4096) *(volatile U *)q = q;
                c->brkcur = nb;
            }
            c->nbrk++;
        } else if (r >= 10 && r < 14 && (j = ch_pick(c)) >= 0) { /* read-only, read, writable again, stamped */
            U a0 = apic_id(), t0 = rdtsc();
            if (sc(NR_MPROTECT, c->a[j], c->n[j] * 4096, PROT_R) != 0) c->failed++;
            ch_time(c, OP_MPROTECT, c->n[j], a0, t0);
            c->corrupt += ch_check(c, c->a[j], c->n[j]);
            a0 = apic_id(); t0 = rdtsc();
            if (sc(NR_MPROTECT, c->a[j], c->n[j] * 4096, PROT_RW) != 0) c->failed++;
            ch_time(c, OP_MPROTECT, c->n[j], a0, t0);
            ch_stamp(c, c->a[j], c->n[j]);
            c->nprot++;
        } else if (r >= 6 && r < 10 && (j = ch_pick(c)) >= 0) {
            ch_unmap(c, j);
        } else {
            int f = -1;
            for (int i = 0; i < CH_SLOTS; i++) if (!c->a[i]) { f = i; break; }
            U n = xr(&c->seed) % 16 == 0 ? CH_CAP : 1 + xr(&c->seed) % 64;
            if (f < 0 || c->live + n > CH_CAP) {
                if ((j = ch_pick(c)) >= 0) ch_unmap(c, j);
                continue;
            }
            U a0 = apic_id(), t0 = rdtsc();
            L a = (L)map(n * 4096, PROT_RW, MAP_PRIVATE_ANON);
            ch_time(c, OP_MMAP, n, a0, t0);
            if (failed_ret(a)) { c->failed++; continue; }
            ch_stamp(c, (U)a, n);
            c->a[f] = (U)a;
            c->n[f] = n;
            c->live += n;
            c->nmap++;
        }
    } while (rdtsc() < c->end);
    for (int i = 0; i < CH_SLOTS; i++) if (c->a[i]) ch_unmap(c, i);
    if (c->dobrk && (U)brk_to(c->brk0) != c->brk0) c->failed++;
}
static void ch_thread(void *arg) { churn(arg); }
static void mem_churner(int i, U ms) { /* ends by exit_group */
    static struct chs cs[2];
    struct thr t;
    struct ln l;
    int two = i % 2;
    for (int k = 0; k <= two; k++) {
        memset(&cs[k], 0, sizeof cs[k]);
        cs[k].seed = (rdtsc() ^ ((U)(2 * i + k + 1) << 33)) | 1;
        cs[k].span = cycles_of_ms(ms);
    }
    U b = (U)brk_to(0);
    cs[0].dobrk = 1;
    cs[0].brk0 = cs[0].brkcur = page_up(b);
    if (page_up(b) != b && (U)brk_to(page_up(b)) != page_up(b)) cs[0].failed++;
    if (two) spawn(&t, ch_thread, &cs[1]);
    churn(&cs[0]);
    if (two) join(&t);
    for (int k = 0; k <= two; k++) {
        struct chs *c = &cs[k];
        l.n = 0; ls(&l, "SMP-MEM churner pid "); lsd(&l, getpid()); ls(&l, " tid "); ld(&l, c->tid);
        ls(&l, " ops "); ld(&l, c->ops); ls(&l, " mmap "); ld(&l, c->nmap); ls(&l, " munmap "); ld(&l, c->nunmap);
        ls(&l, " mprotect "); ld(&l, c->nprot); ls(&l, " brk "); ld(&l, c->nbrk);
        ls(&l, " corrupt "); ld(&l, c->corrupt); ls(&l, " failed "); ld(&l, c->failed);
        if (c->slow_op) {
            ls(&l, " slowest "); ls(&l, op_name(c->slow_op)); ls(&l, " pages "); ld(&l, c->slow_n);
            ls(&l, " us "); ld(&l, us_of(c->slow_cyc)); ls(&l, " apic "); ld(&l, c->slow_a0); lc(&l, ' '); ld(&l, c->slow_a1);
        }
        le(&l);
    }
    exit_group(0);
}
static void mem_churn(U ms) {
    struct ln l;
    U sms, left;
    int n = (int)(started_cpus < MAXC ? started_cpus : MAXC);
    klock_dump("SMP-MEM klock 0 begin", "SMP-MEM klock 0 end");
    M->ntids = 0;
    U before = mem_free_settled(&sms, &left);
    l.n = 0; ls(&l, "SMP-MEM churn before free-kb "); ld(&l, before); le(&l);
    L pids[MAXC];
    int k = 0;
    U threads = 0;
    M->chready = 0;
    M->chgo = 0;
    for (; k < n; k++) {
        pids[k] = fork();
        if (pids[k] == 0) mem_churner(k, ms);
        if (pids[k] < 0) break;
        threads += 1 + (U)(k % 2);
    }
    /* the release, once every churner thread has set up (30 s at most): each thread's span runs from here */
    U r0 = rdtsc(), rend = r0 + cycles_of_ms(30000);
    while (M->chready < threads && rdtsc() < rend) nap(1000000);
    U ready = M->chready;
    M->chgo = rdtsc() | 1;
    l.n = 0; ls(&l, "SMP-MEM churn ready "); ld(&l, ready); ls(&l, " of "); ld(&l, threads);
    ls(&l, " waited-ms "); ld(&l, us_of(rdtsc() - r0) / 1000); le(&l);
    nap(ms * 500000ul); /* halfway through the churn, every churner's space live: the frames audit */
    audit_dump();
    for (int i = 0; i < k; i++) { int st; wait4(pids[i], &st, 0, 0); }
    l.n = 0; ls(&l, "SMP-MEM churn processes "); ld(&l, (U)k); ls(&l, " threads "); ld(&l, threads);
    ls(&l, " ms "); ld(&l, ms); le(&l);
    U after = mem_free_settled(&sms, &left);
    l.n = 0; ls(&l, "SMP-MEM churn after free-kb "); ld(&l, after); ls(&l, " settle-ms "); ld(&l, sms);
    ls(&l, " left "); ld(&l, left); le(&l);
    klock_dump("SMP-MEM klock 1 begin", "SMP-MEM klock 1 end");
}
/* STACK-SMP-ONCE (px203): a thread a processor, all released at once, each writing its index at its own offset in
   each of the 64 lowest pages of the main stack's 1 MiB reach, which nothing has touched (on PAX each is promised at
   exec and backed at its first touch). MemFree and MemAvailable are read with every thread alive, before the release
   and after every thread has written: the line says the marks found, the drop of MemFree and the drop of the promise
   (MemFree - MemAvailable). */
static U stack_top; /* the page above the strings at the stack's top: AT_EXECFN's string, the last of them */
static U stack_top_of(char **ev) {
    char **p = ev;
    while (*p) p++;
    U top = 0;
    for (U *aux = (U *)(p + 1); aux[0]; aux += 2) {
        if (aux[0] == 31) { const char *s = (const char *)aux[1]; while (*s) s++; top = page_up((U)s + 1); }
    }
    return top;
}
static void so_thread(void *arg) {
    U me = (U)arg;
    __atomic_add_fetch(&M->soready, 1, __ATOMIC_SEQ_CST);
    while (!M->sogo) __asm__ volatile("pause");
    for (U i = 0; i < 64; i++) ((volatile U *)(M->sobase + i * 4096))[me] = me + 1;
    __atomic_add_fetch(&M->sodone, 1, __ATOMIC_SEQ_CST);
    while (!M->soquit) yield();
}
static void mem_stackonce(void) {
    struct ln l;
    static struct thr t[MAXC];
    U n = (U)(started_cpus < MAXC ? started_cpus : MAXC);
    if (!stack_top) {
        l.n = 0; ls(&l, "SMP-MEM stackonce threads 0 pages 0 marks 0 of 0 free-drop-kb 0 promise-drop-kb 0"); le(&l);
        return;
    }
    M->sogo = M->soready = M->sodone = M->soquit = 0;
    M->sobase = stack_top - (1ul << 20);
    for (U i = 0; i < n; i++) spawn(&t[i], so_thread, (void *)i);
    while (M->soready < n) yield();
    U f0 = memfree_kb(), a0 = kb_of("/proc/meminfo", "MemAvailable:");
    M->sogo = 1;
    while (M->sodone < n) yield();
    U f1 = memfree_kb(), a1 = kb_of("/proc/meminfo", "MemAvailable:");
    M->soquit = 1;
    for (U i = 0; i < n; i++) join(&t[i]);
    U marks = 0;
    for (U i = 0; i < 64; i++)
        for (U j = 0; j < n; j++) marks += ((volatile U *)(M->sobase + i * 4096))[j] == j + 1;
    l.n = 0; ls(&l, "SMP-MEM stackonce threads "); ld(&l, n); ls(&l, " pages 64 marks "); ld(&l, marks);
    ls(&l, " of "); ld(&l, n * 64); ls(&l, " free-drop-kb "); lsd(&l, (L)f0 - (L)f1);
    ls(&l, " promise-drop-kb "); lsd(&l, ((L)f0 - (L)a0) - ((L)f1 - (L)a1)); le(&l);
}
static void br_thread(void *arg) {
    U *seed = arg;
    mem_tid();
    for (int k = 0; k < 3000; k++) brk_to(M->addr + (xr(seed) % 257) * 4096);
}
static void br_below(void *arg) {
    (void)arg;
    for (U i = 0; i < M->probe_n; i++) {
        volatile U *q = (volatile U *)(M->addr + i * 4096);
        *q = i;
        if (*q == i) M->probe_ok++;
    }
}
static void br_above(void *arg) {
    volatile U *q = arg;
    U v = *q;
    __asm__ volatile("" :: "r"(v));
}
static void mem_brk(void) {
    struct ln l;
    U sms, left;
    U before = mem_free_settled(&sms, &left);
    l.n = 0; ls(&l, "SMP-MEM brk before free-kb "); ld(&l, before); le(&l);
    L p = fork();
    if (p == 0) {
        static U s1, s2;
        struct thr t;
        mem_tid();
        U b = page_up((U)brk_to(0));
        brk_to(b);
        M->addr = b;
        s1 = rdtsc() | 1;
        s2 = (rdtsc() << 7) | 3;
        spawn(&t, br_thread, &s1);
        br_thread(&s2);
        join(&t);
        U fin = (U)brk_to(0);
        M->probe_n = fin > b ? (fin - b) / 4096 : 0;
        M->probe_ok = 0;
        spawn(&t, br_below, 0);
        join(&t);
        M->above_faulted = 0;
        spawn(&t, br_above, (void *)page_up(fin));
        join(&t);
        l.n = 0; ls(&l, "SMP-MEM brk rounds 3000 base "); lx(&l, b); ls(&l, " final "); lx(&l, fin);
        ls(&l, " pages "); ld(&l, M->probe_n); ls(&l, " below-ok "); ld(&l, M->probe_ok);
        ls(&l, M->above_faulted ? " above-faulted yes" : " above-faulted no"); le(&l);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
    U after = mem_free_settled(&sms, &left);
    l.n = 0; ls(&l, "SMP-MEM brk after free-kb "); ld(&l, after); ls(&l, " settle-ms "); ld(&l, sms);
    ls(&l, " left "); ld(&l, left); le(&l);
}
static void tl_reader(void *arg) {
    U r = (U)arg;
    volatile U *q = (volatile U *)M->addr;
    M->rtid = gettid();
    while (M->flag != r) { U v = *q; __asm__ volatile("" :: "r"(v)); M->warm = r; }
    U v = *q; /* the load after the unmapper said so: a fault (h_mseg ends this thread) is the right answer */
    __asm__ volatile("" :: "r"(v));
    M->tstale = r;
}
static void mem_tlb(int rounds) {
    L p = fork();
    if (p == 0) {
        struct ln l;
        U faulted = 0, stale = 0, timeout = 0, apart = 0;
        U sizes[6] = {1, 32, 33, 256, 257, 1024}, unmaps[6] = {0}, protects[6] = {0};
        for (int r = 1; r <= rounds; r++) {
            U k = (U)(r - 1) % 6, pages = sizes[k], len = pages * 4096ul;
            int protect = ((r - 1) / 6) % 2;
            volatile U *pg = map(len, PROT_RW, MAP_PRIVATE_ANON);
            if (failed_ret((L)pg)) { timeout++; continue; }
            volatile U *last = (volatile U *)((U)pg + (pages - 1) * 4096ul);
            struct thr t;
            struct snap z;
            last[0] = (U)r;
            M->addr = (U)last; M->warm = 0; M->flag = 0; M->tfault = 0; M->tstale = 0; M->rtid = 0; M->round = (U)r;
            spawn(&t, tl_reader, (void *)(U)r);
            U wend = rdtsc() + cycles_of_ms(5000);
            while (M->warm != (U)r && M->tfault != (U)r && rdtsc() < wend) {}
            if (take(&z)) { L a = cpu_of(&z, gettid()), b = cpu_of(&z, M->rtid); if (a >= 0 && b >= 0 && a != b) apart++; }
            L rc = protect ? sc(NR_MPROTECT, pg, len, 0) : sc(NR_MUNMAP, pg, len, 0);
            if (rc == 0) { if (protect) protects[k]++; else unmaps[k]++; }
            M->flag = (U)r;
            U end = rdtsc() + cycles_of_ms(5000);
            while (M->tfault != (U)r && M->tstale != (U)r && rdtsc() < end) {}
            if (M->tstale == (U)r) stale++;
            else if (M->tfault == (U)r) faulted++;
            else timeout++;
            join(&t);
            sc(NR_MUNMAP, pg, len, 0); /* protection cases still own their frames */
        }
        l.n = 0; ls(&l, "SMP-MEM tlb rounds "); ld(&l, (U)rounds); ls(&l, " faulted "); ld(&l, faulted);
        ls(&l, " stale "); ld(&l, stale); ls(&l, " timeout "); ld(&l, timeout); ls(&l, " apart "); ld(&l, apart); le(&l);
        l.n = 0; ls(&l, "SMP-MEM tlb-ranges pages 1 32 33 256 257 1024 unmaps");
        for (U k = 0; k < 6; k++) { ls(&l, " "); ld(&l, unmaps[k]); }
        ls(&l, " protects");
        for (U k = 0; k < 6; k++) { ls(&l, " "); ld(&l, protects[k]); }
        le(&l);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
}
static void cv_b(void *arg) {
    (void)arg;
    M->btid = gettid();
    while (!M->astart) {}
    U t = M->astart + tsc_hz / 5000; /* 200 us after the mmap began */
    while (rdtsc() < t) {}
    U b0 = rdtsc();
    brk_to(0);
    U b1 = rdtsc();
    M->blate = us_of(b0 - M->astart);
    M->bus = us_of(b1 - b0);
    M->bdone = 1;
}
static void mem_convoy(void) {
    klock_dump("SMP-MEM klock 2 begin", "SMP-MEM klock 2 end");
    L p = fork();
    if (p == 0) {
        struct thr t;
        struct snap z;
        struct ln l;
        M->astart = 0; M->bdone = 0; M->btid = 0;
        spawn(&t, cv_b, 0);
        nap(50000000);
        L ac = -1, bc = -1;
        if (take(&z)) { ac = cpu_of(&z, gettid()); bc = cpu_of(&z, M->btid); }
        U a0 = rdtsc();
        M->astart = a0;
        L m = (L)map(64ul << 20, PROT_RW, MAP_PRIVATE_ANON);
        U a1 = rdtsc();
        await(&M->bdone, 5000);
        join(&t);
        l.n = 0; ls(&l, "SMP-MEM convoy mmap-us "); ld(&l, us_of(a1 - a0)); ls(&l, " mmap-ret ");
        if (failed_ret(m)) { ls(&l, "errno-"); ld(&l, (U)-m); } else ls(&l, "ok");
        ls(&l, " brk-us "); ld(&l, M->bus); ls(&l, " brk-late-us "); ld(&l, M->blate);
        ls(&l, " a-cpu "); lcpu(&l, ac); ls(&l, " b-cpu "); lcpu(&l, bc); le(&l);
        if (!failed_ret(m)) sc(NR_MUNMAP, m, 64ul << 20, 0);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
    klock_dump("SMP-MEM klock 3 begin", "SMP-MEM klock 3 end");
}
#define VFORK_FLAGS (0x100 | 0x4000 | 17) /* CLONE_VM | CLONE_VFORK | SIGCHLD: vfork(2) on a stack of its own */
#define VF_ROUNDS 200
/* clone(2) as vfork: the child pops its function and argument from its own stack, calls it, and leaves through
   exit(2); the parent resumes when the child has left. */
static L vspawn(void *stack, void (*fn)(void *), void *arg) {
    void **sp = (void **)((char *)stack + STACK);
    *--sp = arg;
    *--sp = (void *)fn;
    L r;
    register L r10 __asm__("r10") = 0;
    register L r8 __asm__("r8") = 0;
    __asm__ volatile("syscall\n\t"
                     "test %%rax, %%rax\n\t"
                     "jnz 1f\n\t"
                     "xor %%ebp, %%ebp\n\t"
                     "pop %%rax\n\t"
                     "pop %%rdi\n\t"
                     "and $-16, %%rsp\n\t"
                     "call *%%rax\n\t"
                     "mov $60, %%eax\n\t"
                     "xor %%edi, %%edi\n\t"
                     "syscall\n\t"
                     "ud2\n"
                     "1:"
                     : "=a"(r)
                     : "a"(NR_CLONE), "D"(VFORK_FLAGS), "S"(sp), "d"(0), "r"(r10), "r"(r8)
                     : "rcx", "r11", "memory");
    return r;
}
static void vf_child(void *arg) {
    (void)arg;
    U base = (U)brk_to(0), lo = page_up(base), top = lo + 16 * 4096ul, ok = 0, bad = 0;
    for (U r = 0; r < VF_ROUNDS; r++) {
        if ((U)brk_to(top) != top) { bad++; break; }
        for (U q = lo; q < top; q += 4096) *(volatile U *)q = q ^ r;
        int good = 1;
        for (U q = lo; q < top; q += 4096) if (*(volatile U *)q != (q ^ r)) good = 0;
        if ((U)brk_to(base) != base) { bad++; break; }
        if (good) ok++; else bad++;
    }
    M->vok = ok; M->vbad = bad;
}
static void vf_churn(void *arg) {
    (void)arg;
    while (!M->vstop) {
        volatile U *q = map(4096, PROT_RW, MAP_PRIVATE_ANON);
        if (!failed_ret((L)q)) { q[0] = 1; sc(NR_MUNMAP, q, 4096, 0); M->vops++; }
    }
}
static void mem_vfork(void) {
    L p = fork();
    if (p == 0) {
        struct thr t;
        struct ln l;
        M->vstop = 0; M->vops = 0; M->vok = 0; M->vbad = 0;
        spawn(&t, vf_churn, 0);
        nap(20000000);
        void *stk = map(STACK, PROT_RW, MAP_PRIVATE_ANON);
        U ops0 = M->vops;
        L c = vspawn(stk, vf_child, 0); /* returns once the child has left (CLONE_VFORK) */
        int st = 0;
        if (c > 0) wait4(c, &st, 0, 0);
        U ops = M->vops - ops0; /* the sibling's calls while the child ran */
        M->vstop = 1;
        join(&t);
        l.n = 0; ls(&l, "SMP-MEM vfork rounds "); ld(&l, VF_ROUNDS); ls(&l, " ok "); ld(&l, M->vok); ls(&l, " bad ");
        ld(&l, c > 0 ? M->vbad : VF_ROUNDS); ls(&l, " churn-ops "); ld(&l, ops); le(&l);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
}
/* pax#631 (MEM-VFORK-EXEC): a vfork child that execs `/bin/smpprobe noop` (exit 0), VX_ROUNDS rounds, while the
   parent's second thread maps and unmaps a page in a loop (vf_churn: its calls take the space's mm word, off the kernel
   lock). An exec that took the parent's word (the space the child ran in) and gave back its own area's left the
   parent's held by the exec's processor: the sibling's next take on another processor spun under the kernel lock and
   every processor stopped. tests/mpx6-smp's bound for this boot is the row's deadline. */
#define VX_ROUNDS 50
static void vx_child(void *arg) {
    (void)arg;
    char *argv[] = { "/bin/smpprobe", "noop", 0 };
    sc(NR_EXECVE, argv[0], argv, envp);
    exit_group(66);
}
static void row_vforkexec(void) {
    struct thr t;
    struct ln l;
    M = shared_page();
    M->vstop = 0; M->vops = 0;
    spawn(&t, vf_churn, 0);
    nap(20000000);
    void *stk = map(STACK, PROT_RW, MAP_PRIVATE_ANON);
    l.n = 0; ls(&l, "SMP-MEM vforkexec begin rounds "); ld(&l, VX_ROUNDS); le(&l);
    U good = 0;
    for (U r = 0; r < VX_ROUNDS; r++) {
        U ops0 = M->vops;
        L c = vspawn(stk, vx_child, 0); /* returns once the child has exec'd (CLONE_VFORK) */
        int st = -1;
        L w = c > 0 ? wait4(c, &st, 0, 0) : c;
        nap(2000000); /* the sibling's calls after the exec, on whichever processor it runs */
        if (c > 0 && w == c && st == 0) good++;
        l.n = 0; ls(&l, "SMP-MEM vforkexec round "); ld(&l, r); ls(&l, " pid "); lsd(&l, c); ls(&l, " status ");
        lx(&l, c > 0 && w == c ? (U)st : 0xdead); ls(&l, " churn-ops "); ld(&l, M->vops - ops0); le(&l);
    }
    M->vstop = 1;
    join(&t);
    l.n = 0; ls(&l, "SMP-MEM vforkexec done rounds "); ld(&l, VX_ROUNDS); ls(&l, " ok "); ld(&l, good); le(&l);
}
#define SLOW_MARK 0x5105ca11ul
#define BUSY_PAGES 4096ul
static void bz_a(void *arg) {
    (void)arg;
    M->zatid = gettid();
    M->zaready = 1;
    while (!M->zgo) {} /* on its own processor, the space's CR3 loaded there */
    while (!M->zastart) {}
    U t = M->zastart + tsc_hz / 1000; /* 1 ms after B's munmap began */
    while (rdtsc() < t) {}
    U s0 = rdtsc();
    sc(NR_GETPPID, SLOW_MARK, 0, 0);
    M->zslow = us_of(rdtsc() - s0);
    M->zadone = 1;
}
static void mem_busy(void) {
    L p = fork();
    if (p == 0) {
        struct thr t;
        struct snap z;
        struct ln l;
        M->zgo = 0; M->zastart = 0; M->zaready = 0; M->zadone = 0; M->zslow = 0; M->zatid = 0;
        U len = BUSY_PAGES * 4096ul;
        L m = (L)map(len, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret(m)) {
            l.n = 0; ls(&l, "SMP-MEM busy pages 4096 munmap-us 0 munmap-ret map-errno-"); ld(&l, (U)-m);
            ls(&l, " slow-us 0 a-cpu - b-cpu -"); le(&l);
            exit_group(0);
        }
        for (U i = 0; i < BUSY_PAGES; i++) ((volatile U *)m)[i * 512] = i; /* every page present */
        spawn(&t, bz_a, 0);
        await(&M->zaready, 2000);
        /* A and B on two processors, or the case forces nothing (the rows say so) */
        L ac = -1, bc = -1;
        for (int k = 0; k < 50; k++) {
            if (take(&z)) { ac = cpu_of(&z, M->zatid); bc = cpu_of(&z, gettid()); }
            if (ac >= 0 && bc >= 0 && ac != bc) break;
            nap(10000000);
        }
        M->zgo = 1;
        U a0 = rdtsc();
        M->zastart = a0;
        L r = sc(NR_MUNMAP, m, len, 0);
        U a1 = rdtsc();
        await(&M->zadone, 5000);
        join(&t);
        l.n = 0; ls(&l, "SMP-MEM busy pages "); ld(&l, BUSY_PAGES); ls(&l, " munmap-us "); ld(&l, us_of(a1 - a0));
        ls(&l, " munmap-ret ");
        if (failed_ret(r)) { ls(&l, "errno-"); ld(&l, (U)-r); } else ls(&l, "ok");
        ls(&l, " slow-us "); ld(&l, M->zslow); ls(&l, " a-cpu "); lcpu(&l, ac); ls(&l, " b-cpu "); lcpu(&l, bc); le(&l);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
}
/* One munmap of present pages while a sibling runs in this space on another
   processor. Reads 7 and 8 bracket the call's shoot-word request count. */
#define BATCH_PAGES 1024ul
static volatile U bt_stop, bt_ready, bt_atid;
static void bt_a(void *arg) {
    (void)arg;
    bt_atid = (U)gettid();
    bt_ready = 1;
    while (!bt_stop) {}
}
static void mem_batch(void) {
    L p = fork();
    if (p == 0) {
        struct thr t;
        struct snap z;
        struct ln l;
        U len = BATCH_PAGES * 4096ul;
        L m = (L)map(len, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret(m)) {
            l.n = 0; ls(&l, "SMP-MEM batch pages 1024 munmap-us 0 munmap-ret map-errno-"); ld(&l, (U)-m);
            ls(&l, " a-cpu - b-cpu -"); le(&l);
            exit_group(0);
        }
        for (U i = 0; i < BATCH_PAGES; i++) ((volatile U *)m)[i * 512] = i;
        bt_stop = 0; bt_ready = 0; bt_atid = 0;
        spawn(&t, bt_a, 0);
        await(&bt_ready, 2000);
        L ac = -1, bc = -1;
        for (int k = 0; k < 50; k++) {
            if (take(&z)) { ac = cpu_of(&z, (L)bt_atid); bc = cpu_of(&z, gettid()); }
            if (ac >= 0 && bc >= 0 && ac != bc) break;
            nap(10000000);
        }
        klock_dump("SMP-MEM klock 7 begin", "SMP-MEM klock 7 end");
        U a0 = rdtsc();
        L r = sc(NR_MUNMAP, m, len, 0);
        U a1 = rdtsc();
        klock_dump("SMP-MEM klock 8 begin", "SMP-MEM klock 8 end");
        bt_stop = 1;
        join(&t);
        l.n = 0; ls(&l, "SMP-MEM batch pages "); ld(&l, BATCH_PAGES); ls(&l, " munmap-us "); ld(&l, us_of(a1 - a0));
        ls(&l, " munmap-ret ");
        if (failed_ret(r)) { ls(&l, "errno-"); ld(&l, (U)-r); } else ls(&l, "ok");
        ls(&l, " a-cpu "); lcpu(&l, ac); ls(&l, " b-cpu "); lcpu(&l, bc); le(&l);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
}
/* --- amendment 12: the guards of the entry's wait off the kernel lock ----------------------------------------------- */
#define GUARD_ROUNDS 6
/* MEM-VFORK-WAIT goes on past its six rounds, one at a time, while the kernel has counted no wait that ended at the
   child's own word: whether a round hits that window is the scheduling of the host. At most this many in all.
   Why 24: under emulation at 4 processors a round hit it 20 times in 60, so six rounds all miss about once in 11 boots
   (hosted runners missed less often, 2 of 167 jobs) and 24 about once in 17,000 if rounds are independent. A host
   that hits it one round in five still misses all 24 only once in 200 boots. A round takes 0.2 to 0.3 s there, so the
   whole bound adds some 5 s, and only to a boot whose first six rounds all missed */
#define GUARD_MOST 24
#define ENTRY_ARM 0x5105ca12ul /* a test kernel's marks in getppid's first argument: `pax.entrygap` armed, disarmed */
#define ENTRY_DISARM 0x5105ca13ul
/* the holder: its break grown and shrunk by 16 pages in a loop, each grow under `pax.brkgap`, each shrink a shootdown a
   page to the processors that run the space: the space's mm word held off the kernel lock most of the time */
static void gw_holder(void *arg) {
    (void)arg;
    U base = page_up((U)brk_to(0)), top = base + 16 * 4096ul;
    brk_to(base);
    for (;;) { brk_to(top); *(volatile U *)base = 1; brk_to(base); }
}
/* the vfork child: a page mapped, written and unmapped in a loop for 120 ms, through its parent's group's end */
static void vw_child(void *arg) {
    __atomic_add_fetch(&M->gstarted, 1, __ATOMIC_SEQ_CST);
    __atomic_store_n(&M->gflag, (U)arg + 1, __ATOMIC_SEQ_CST); /* this round's child exists: its group's end may come */
    U end = rdtsc() + cycles_of_ms(120), n = 0, bad = 0;
    while (rdtsc() < end) {
        volatile U *q = map(4096, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret((L)q)) { bad++; continue; }
        q[0] = n;
        if (sc(NR_MUNMAP, q, 4096, 0) != 0) bad++;
        n++;
    }
    __atomic_add_fetch(&M->gcalls, n, __ATOMIC_SEQ_CST);
    __atomic_add_fetch(&M->gbad, bad, __ATOMIC_SEQ_CST);
    __atomic_add_fetch(&M->gdone, 1, __ATOMIC_SEQ_CST);
}
/* test-only: the leader's nap before it maps the vfork child's stack, in ms; 0 in every image. A plant sets it past
   the group's end so that no round's child can exist before it, MEM-VFORK-WAIT's no-child case made on purpose */
#define VW_LEAD_NAP_MS 0ul
/* test-only: 1 keeps the window shut, 0 in every image: the holders never take the space's word, so no round can hit it,
   and the row must say `not forced in 24 rounds` */
#define VW_SHUT 0
/* the start flag: each round's group is ended (by the ender, or by the holder in odd rounds) only once that round's
   child has begun, its timer started there, so no round can end before its child exists. Bounded: a child that never
   begins still has its round ended, and the line's started count names it (MEM-VFORK-WAIT red, not a round voided) */
#define VW_START_MS 2000ul
static int vw_before_start(U r, U give_up) { return M->gflag != r + 1 && rdtsc() < give_up; }
static void vw_ender(void *arg) {
    U r = (U)arg, g = rdtsc() + cycles_of_ms(VW_START_MS);
    while (vw_before_start(r, g)) nap(1000000);
    nap(30000000);
    exit_group(5);
}
/* MEM-VFORK-WAIT's odd rounds: the holder ends its group itself. At two processors the holder and the child fill both,
   each in the kernel with interrupts off while the child waits and the holder holds, so a third thread's exit_group
   never lands inside the child's wait there (read at 2: moved 0 of 116 waits). Here the holder grows and shrinks its
   break until its round's child has begun and for 20 ms more, grows it once more (its word held under pax.brkgap
   while the child's call waits for it), and ends the group straight after that grow's give: under pax.entrygap the
   child's wait looks again only every 500 us, so the group's end (the space passed to the child) comes before its
   next try, which finds the child's own word */
static void gw_holder_ends(void *arg) {
    U r = (U)arg, base = page_up((U)brk_to(0)), top = base + 16 * 4096ul, g = rdtsc() + cycles_of_ms(VW_START_MS);
    if (VW_SHUT) { while (vw_before_start(r, g)) {} exit_group(5); }
    brk_to(base);
    while (vw_before_start(r, g)) { brk_to(top); *(volatile U *)base = 1; brk_to(base); }
    U end = rdtsc() + cycles_of_ms(20);
    while (rdtsc() < end) { brk_to(top); *(volatile U *)base = 1; brk_to(base); }
    brk_to(top);
    exit_group(5);
}
static void vw_idle(void *arg) { (void)arg; for (;;) nap(1000000); } /* VW_SHUT's holder */
/* the kernel's count of the waits off its lock that ended at another word than the one waited for (`mmoff ... moved`,
   summed over the processors); -1 without it. In these rounds only a vfork child's can: its space passed to it */
static L vw_moved(void) {
    L n = readfile("/proc/pax-klock", klock_buf, sizeof klock_buf);
    const char *e = klock_buf + (n > 0 ? n : 0), *s = find(klock_buf, e, "\nmmoff waits ");
    return s ? after(s, e, " moved ") : -1;
}
static void mem_vforkwait(void) {
    struct ln l;
    M->gcalls = 0; M->gbad = 0; M->gdone = 0; M->gstarted = 0; M->gflag = 0;
    sc(NR_GETPPID, ENTRY_ARM, 0, 0);
    klock_dump("SMP-MEM klock 4 begin", "SMP-MEM klock 4 end");
    /* the window is asked for where the boot has `pax.entrygap`; without it (memplain) six rounds are run and printed */
    L before = vw_moved();
    L n = readfile("/proc/cmdline", klock_buf, sizeof klock_buf);
    int asked = n > 0 && find(klock_buf, klock_buf + n, "pax.entrygap=");
    U r = 0;
    /* on while the window is asked for and not hit. A round that failed ends it: more rounds are for a missed window alone */
    for (; r < GUARD_ROUNDS || (r < GUARD_MOST && asked && before >= 0 && vw_moved() == before && M->gdone == r && !M->gbad); r++) {
        L p = fork();
        if (p == 0) {
            struct thr th, tx;
            spawn(&th, (r & 1) ? gw_holder_ends : VW_SHUT ? vw_idle : gw_holder, (void *)r);
            nap(5000000);
            if (!(r & 1)) spawn(&tx, vw_ender, (void *)r); /* even rounds: a sibling ends the group, 30 ms after the start */
            if (VW_LEAD_NAP_MS) nap(VW_LEAD_NAP_MS * 1000000ul);
            void *stk = map(STACK, PROT_RW, MAP_PRIVATE_ANON);
            if (!failed_ret((L)stk)) vspawn(stk, vw_child, (void *)r); /* the leader suspended while the group ends */
            for (;;) nap(1000000);
        }
        int st;
        if (p > 0) wait4(p, &st, 0, 0);
        U end = rdtsc() + cycles_of_ms(5000);
        while (M->gdone < r + 1 && rdtsc() < end) nap(1000000);
    }
    int st; /* the children, orphaned when their parents' groups ended, are this process's to reap */
    for (U k = 0; k < 4 * r && wait4(-1, &st, WNOHANG, 0) > 0; k++) {}
    l.n = 0; ls(&l, "SMP-MEM vforkwait rounds "); ld(&l, r); ls(&l, " of at most "); ld(&l, GUARD_MOST); ls(&l, " done ");
    ld(&l, M->gdone);
    ls(&l, " started "); ld(&l, M->gstarted); ls(&l, " calls "); ld(&l, M->gcalls); ls(&l, " bad "); ld(&l, M->gbad); le(&l);
}
/* MEM-EXEC-WAIT: at four and sixteen CPUs an exec can end the waiter
   while the holder owns its space's word. An individual round can miss
   even with many waits. After six clean misses admit new rounds for 15 s
   of guest monotonic time; a round already started always finishes.
   Six hosted six-round samples at 16 CPUs had 9 refusals; their slowest
   mean was 450 ms/round. At that speed 15 s buys 33 more attempts, not
   just the 11 that five seconds would buy. The boot timeout is unchanged. */
#define EW_WINDOW_MS 15000ul
/* A test control still execs a sibling and reaps the child, but starts
   neither the holder nor the waiter. Omitting just the holder is not
   enough: the mapper can still wait and be refused. Both controls are
   off in normal builds. */
#define EW_SKIP_FIRST 0ul
#define EW_SHUT 0
static L ew_refused(L n) {
    if (n <= 0) return -1;
    const char *line = find(klock_buf, klock_buf + n, "\nmmoff waits ");
    if (!line) return -1;
    const char *end = find(line + 1, klock_buf + n, "\n");
    return end ? after(line, end, " refused ") : -1;
}
/* the waiter: a page mapped, written and unmapped in a loop, its entries waiting off the lock behind the holder */
static void ew_waiter(void *arg) {
    (void)arg;
    for (;;) {
        volatile U *q = map(4096, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret((L)q)) break;
        q[0] = 1;
        if (sc(NR_MUNMAP, q, 4096, 0)) break;
        __atomic_add_fetch(&M->ecalls, 1, __ATOMIC_SEQ_CST);
    }
    __atomic_add_fetch(&M->ebad, 1, __ATOMIC_SEQ_CST);
    exit_group(67);
}
static void ew_exec(void *arg) {
    (void)arg;
    nap(30000000);
    char *argv[] = { "/bin/smpprobe", "execwait-child", 0 };
    sc(NR_EXECVE, argv[0], argv, envp);
    exit_group(66);
}
static void mem_execwait(void) {
    struct ln l = {0};
    L before = ew_refused(klock_dump("SMP-MEM klock 5 begin", "SMP-MEM klock 5 end"));
    L n = readfile("/proc/cmdline", klock_buf, sizeof klock_buf);
    int asked = started_cpus > 2 && n > 0 && find(klock_buf, klock_buf + n, "pax.entrygap=");
    U r = 0, ok = 0, begin = 0, elapsed = 0;
    L first = -1, refused = -1;
    M->ecalls = M->ebad = 0;
    for (;;) {
        if (r >= GUARD_ROUNDS) {
            if (!asked || refused != 0) break;
            elapsed = (mono_ns() - begin) / 1000000;
            if (elapsed >= EW_WINDOW_MS) break;
        }
        r++;
        L p = fork();
        if (p == 0) {
            struct thr th, tw, te;
            if (!EW_SHUT && r > EW_SKIP_FIRST) {
                if (spawn(&th, gw_holder, 0) <= 0 || spawn(&tw, ew_waiter, 0) <= 0) exit_group(68);
            }
            if (spawn(&te, ew_exec, 0) <= 0) exit_group(68);
            for (;;) nap(1000000); /* the leader sleeps: the exec is a sibling's, so the area moves */
        }
        int st = 0;
        if (p <= 0 || wait4(p, &st, 0, 0) != p || st != (9 << 8)) break;
        ok++;
        if (M->ebad) break;
        if (r < GUARD_ROUNDS) continue;
        if (r == GUARD_ROUNDS) begin = mono_ns();
        L now = ew_refused(readfile("/proc/pax-klock", klock_buf, sizeof klock_buf));
        refused = before < 0 || now < before ? -1 : now - before;
        if (r == GUARD_ROUNDS) first = refused;
        else {
            ls(&l, "SMP-MEM execwait retry "); ld(&l, r); ls(&l, " start-ms "); ld(&l, elapsed);
            ls(&l, " refused "); lsd(&l, refused); le(&l);
        }
    }
    if (r > GUARD_ROUNDS) elapsed = (mono_ns() - begin) / 1000000;
    sc(NR_GETPPID, ENTRY_DISARM, 0, 0);
    ls(&l, "SMP-MEM execwait window-ms "); ld(&l, EW_WINDOW_MS); ls(&l, " elapsed-ms "); ld(&l, elapsed);
    ls(&l, " first-six "); lsd(&l, first); ls(&l, " bad "); ld(&l, M->ebad); le(&l);
    ls(&l, "SMP-MEM execwait rounds "); ld(&l, r); ls(&l, " exec-ok "); ld(&l, ok);
    ls(&l, " calls "); ld(&l, M->ecalls); le(&l);
    klock_dump("SMP-MEM klock 6 begin", "SMP-MEM klock 6 end");
}
/* --- stage 3a.3: MEM-RESTART, the shared pre-effect retry -------------------------------------------------------- */
/* Rounds of a process whose holder grows and shrinks its break (gw_holder) while two readers' calls wait off the
   kernel lock behind it in kernel/sched's shared retry (`mm_restart`): the reader reads /bin/smpprobe a byte at a time
   into pages this process shares (MAP_SHARED, each byte prefilled with its reference byte's complement) and stats it;
   the lister opens and closes it (the same descriptor number every time) and lists /bin from its start (the parent's
   listing every time). 30 ms in, a sibling ends the group (even rounds) or execs (odd rounds: the area moves). The
   probe's restart mark arms `pax.entrygap` for these calls' waits alone (a test kernel's). After each round the parent
   reads the file's offset, which its descriptor shares with the reader's: every byte below it delivered once, in order,
   none above it. The kernel lock's ledger is read around the step (klock 9 and 10, its `mmrestart` line). At four
   processors take a sample after each round: finish both an end and an exec, then stop as soon as a refusal is seen,
   at most 24 rounds. At other widths run the original six rounds.
   A forced boot at four or sixteen instead runs on by the clock after six clean misses (RS_WINDOW_MS). */
#define RS_ARM 0x5105ca14ul /* a test kernel's marks in getppid's first argument: the step's gap armed, disarmed */
#define RS_DISARM 0x5105ca15ul
#define RS_ROUNDS 6
#define RS_ROUNDS_FOUR 24
/* a forced boot above two processors, after six clean rounds with no refusal, starts more by the guest's clock, as
   MEM-EXEC-WAIT does (EW_WINDOW_MS says why this long) */
#define RS_WINDOW_MS 15000ul
/* Test controls, both off in normal builds. The first RS_SKIP_FIRST rounds, or with RS_SHUT every round, make each
   class of call a few times and stop before the group is ended or exec'd, with no holder: nobody can be waiting. */
#define RS_SKIP_FIRST 0ul
#define RS_SHUT 0
#define RS_QUIET_CALLS 2
#define RS_BYTES 8192ul
#define RS_DENTS 4096ul
#define RS_O_DIRECTORY 0x10000
#define NR_STAT 4
#define NR_LSEEK 8
#define NR_GETDENTS64 217
static const char rs_file[] = "/bin/smpprobe";
static const char rs_dir[] = "/bin";
struct rsh {
    unsigned char buf[RS_BYTES]; /* the reader's bytes, shared with the parent */
    unsigned char ref[RS_BYTES]; /* the file's first bytes, read by the parent before the rounds */
    char dref[RS_DENTS]; /* the parent's listing of /bin from its start */
    volatile L dref_n, fd, dfd, expect_fd;
    volatile U ino, mode, size;
    volatile U read_fail, stats, stat_bad, opens, open_bad, lists, list_bad;
    volatile U quiet, stopped; /* the controls: a round whose callers stop first; how many have */
};
static struct rsh *R;
static void rs_count(volatile U *c) { __atomic_add_fetch(c, 1, __ATOMIC_SEQ_CST); }
static int rs_stat_same(void) {
    U st[18] = { 0 }; /* struct stat: st_ino at 8, st_mode at 24, st_size at 48 */
    return sc(NR_STAT, rs_file, st, 0) == 0 && st[1] == R->ino && (st[3] & 0xffffffffu) == R->mode && st[6] == R->size;
}
/* the reader: the file a byte at a time into the shared pages at its own count (the offset it reads at: it alone reads
   the descriptor), and a stat after each */
static void rs_reader(void *arg) {
    (void)arg;
    U i = 0;
    for (U k = 0;; k++) {
        if (R->quiet && k == RS_QUIET_CALLS) { rs_count(&R->stopped); for (;;) nap(1000000); }
        if (i < RS_BYTES) {
            if (sc(NR_READ, R->fd, &R->buf[i], 1) == 1) i++;
            else rs_count(&R->read_fail);
        }
        if (!rs_stat_same()) rs_count(&R->stat_bad);
        rs_count(&R->stats);
    }
}
/* the lister: an open and a close (the next descriptor number each time, none left behind), then /bin from its start */
static void rs_lister(void *arg) {
    (void)arg;
    char d[RS_DENTS];
    for (U k = 0;; k++) {
        if (R->quiet && k == RS_QUIET_CALLS) { rs_count(&R->stopped); for (;;) nap(1000000); }
        L fd = sc(NR_OPEN, rs_file, 0, 0);
        int good = fd == R->expect_fd;
        if (fd >= 0 && sc(NR_CLOSE, fd, 0, 0) != 0) good = 0;
        if (!good) rs_count(&R->open_bad);
        rs_count(&R->opens);
        L n = sc(NR_LSEEK, R->dfd, 0, 0) == 0 ? sc(NR_GETDENTS64, R->dfd, d, RS_DENTS) : -1;
        int same_list = n == R->dref_n;
        for (L k = 0; same_list && k < n; k++) same_list = d[k] == R->dref[k];
        if (!same_list) rs_count(&R->list_bad);
        rs_count(&R->lists);
    }
}
static void rs_fire_wait(void) {
    nap(30000000);
    while (R->quiet && R->stopped < 2) nap(1000000);
}
static void rs_ender(void *arg) { (void)arg; rs_fire_wait(); exit_group(5); }
static void rs_exec(void *arg) {
    (void)arg;
    rs_fire_wait();
    char *argv[] = { "/bin/smpprobe", "restart-child", 0 };
    sc(NR_EXECVE, argv[0], argv, envp);
    exit_group(66);
}
static L rs_count_of(L n, const char *key) {
    if (n <= 0) return -1;
    const char *line = find(klock_buf, klock_buf + n, "\nmmrestart waits ");
    if (!line) return -1;
    line++;
    const char *end = find(line, klock_buf + n, "\n");
    return end ? after(line, end, key) : -1;
}
static void mem_restart(void) {
    struct ln l = {0};
    L cl = readfile("/proc/cmdline", klock_buf, sizeof klock_buf);
    /* forced above two processors: a missed window is retried by the clock; else the rounds are counted */
    const int asked = started_cpus > 2 && cl > 0 && find(klock_buf, klock_buf + cl, "pax.entrygap=");
    const int early = started_cpus == 4; /* four processors stop at a refusal from round 2 on */
    const int counted = asked || early; /* the counter is read and said after every round */
    const U cap = early ? RS_ROUNDS_FOUR : RS_ROUNDS;
    U rounds = 0, first = 0, begin = 0, elapsed = 0, bad = 0;
    L delta = 0, first_six = -1;
    U ended = 0, execs = 0, bytes = 0, read_bad = 0;
    R = map((sizeof(struct rsh) + 4095) & ~4095ul, PROT_RW, MAP_SHARED_ANON);
    if (failed_ret((L)R)) { say("SMP-MEM restart refused: no shared pages"); return; }
    /* the references, before the rounds: the file's first bytes, its stat, /bin's listing from its start */
    L fd = sc(NR_OPEN, rs_file, 0, 0);
    U got = 0;
    while (fd >= 0 && got < RS_BYTES) {
        L k = sc(NR_READ, fd, R->ref + got, RS_BYTES - got);
        if (k <= 0) break;
        got += (U)k;
    }
    if (fd >= 0) sc(NR_CLOSE, fd, 0, 0);
    U st[18] = { 0 };
    L s = sc(NR_STAT, rs_file, st, 0);
    R->ino = st[1]; R->mode = st[3] & 0xffffffffu; R->size = st[6];
    L dfd = sc(NR_OPEN, rs_dir, RS_O_DIRECTORY, 0);
    R->dref_n = dfd >= 0 ? sc(NR_GETDENTS64, dfd, R->dref, RS_DENTS) : -1;
    if (dfd >= 0) sc(NR_CLOSE, dfd, 0, 0);
    if (got != RS_BYTES) read_bad++;
    if (s != 0) R->stat_bad++;
    if (R->dref_n <= 0) R->list_bad++;
    sc(NR_GETPPID, RS_ARM, 0, 0);
    L n = klock_dump("SMP-MEM klock 9 begin", "SMP-MEM klock 9 end");
    L base_refused = counted ? rs_count_of(n, " refused ") : -1;
    if (early && !asked) {
        l.n = 0; ls(&l, "SMP-MEM restart retry cap "); ld(&l, cap); le(&l);
    }
    for (;;) {
        U r = rounds;
        if (!asked) {
            if (r >= cap) break;
        } else if (r >= RS_ROUNDS) {
            if (bad || delta != 0) break;
            elapsed = (mono_ns() - begin) / 1000000;
            if (elapsed >= RS_WINDOW_MS) break;
        }
        R->quiet = RS_SHUT || r < RS_SKIP_FIRST;
        R->stopped = 0;
        R->fd = sc(NR_OPEN, rs_file, 0, 0);
        R->dfd = sc(NR_OPEN, rs_dir, RS_O_DIRECTORY, 0);
        L x = sc(NR_OPEN, rs_file, 0, 0); /* the next descriptor number: each open the lister makes is given it */
        R->expect_fd = x;
        if (x >= 0) sc(NR_CLOSE, x, 0, 0);
        R->read_fail = 0;
        for (U i = 0; i < RS_BYTES; i++) R->buf[i] = (unsigned char)~R->ref[i];
        L p = fork();
        if (p == 0) {
            struct thr th, ta, tb, te;
            if (!R->quiet) spawn(&th, gw_holder, 0);
            spawn(&ta, rs_reader, 0);
            spawn(&tb, rs_lister, 0);
            spawn(&te, (r & 1) ? rs_exec : rs_ender, 0);
            for (;;) nap(1000000); /* the leader sleeps: the end and the exec are a sibling's */
        }
        int ws = 0;
        if (p > 0 && wait4(p, &ws, 0, 0) == p) {
            if (!(r & 1) && ws == 0x500) ended++; /* exit_group(5) */
            if ((r & 1) && ws == 0x900) execs++; /* the exec'd program's exit_group(9) */
        }
        nap(20000000); /* the round's threads off every processor before the offset is read */
        L off = R->fd >= 0 ? sc(NR_LSEEK, R->fd, 0, 1) : -1; /* SEEK_CUR */
        int good = off >= 0 && (U)off <= RS_BYTES && R->read_fail == 0;
        for (U i = 0; good && i < RS_BYTES; i++) good = R->buf[i] == ((U)off > i ? R->ref[i] : (unsigned char)~R->ref[i]);
        if (good) bytes += (U)off; else read_bad++;
        if (R->fd >= 0) sc(NR_CLOSE, R->fd, 0, 0);
        if (R->dfd >= 0) sc(NR_CLOSE, R->dfd, 0, 0);
        rounds++;
        if (rounds == RS_ROUNDS) begin = mono_ns();
        if (counted) {
            L got_n = readfile("/proc/pax-klock", klock_buf, sizeof klock_buf);
            L now = rs_count_of(got_n, " refused ");
            delta = base_refused >= 0 && now >= base_refused ? now - base_refused : -1;
            l.n = 0; ls(&l, "SMP-MEM restart retry "); ld(&l, rounds);
            if (asked && rounds > RS_ROUNDS) { ls(&l, " start-ms "); ld(&l, elapsed); }
            ls(&l, " refused "); lsd(&l, delta); le(&l);
            if (!first && delta > 0) first = rounds;
            if (rounds == RS_ROUNDS) first_six = delta;
            /* a failed call, a lost round or a stale try is never a reason to go on */
            bad = read_bad + R->stat_bad + R->open_bad + R->list_bad + (rounds - ended - execs)
                  + (rs_count_of(got_n, " stale ") != 0);
            if (early && rounds >= 2 && first) break;
        }
    }
    if (rounds > RS_ROUNDS && asked) elapsed = (mono_ns() - begin) / 1000000;
    sc(NR_GETPPID, RS_DISARM, 0, 0);
    if (asked) {
        if (rounds < RS_ROUNDS) first_six = delta; /* four processors, stopped by a refusal before the sixth */
        l.n = 0; ls(&l, "SMP-MEM restart window-ms "); ld(&l, RS_WINDOW_MS); ls(&l, " elapsed-ms "); ld(&l, elapsed);
        ls(&l, " first-six "); lsd(&l, first_six); ls(&l, " bad "); ld(&l, bad); le(&l);
    }
    l.n = 0; ls(&l, "SMP-MEM restart rounds "); ld(&l, rounds); ls(&l, " ended "); ld(&l, ended);
    ls(&l, " execs "); ld(&l, execs); ls(&l, " bytes "); ld(&l, bytes); ls(&l, " read-bad "); ld(&l, read_bad);
    ls(&l, " stats "); ld(&l, R->stats); ls(&l, " stat-bad "); ld(&l, R->stat_bad);
    ls(&l, " opens "); ld(&l, R->opens); ls(&l, " open-bad "); ld(&l, R->open_bad);
    ls(&l, " lists "); ld(&l, R->lists); ls(&l, " list-bad "); ld(&l, R->list_bad); le(&l);
    klock_dump("SMP-MEM klock 10 begin", "SMP-MEM klock 10 end");
}
static void me_thread(void *arg) {
    (void)arg;
    for (;;) {
        volatile U *q = map(4096, PROT_RW, MAP_PRIVATE_ANON);
        if (!failed_ret((L)q)) { q[0] = 1; sc(NR_MUNMAP, q, 4096, 0); }
    }
}
static void mem_end(void) {
    struct ln l;
    L p = fork();
    if (p == 0) { struct thr t; spawn(&t, me_thread, 0); me_thread(0); }
    nap(300000000);
    say("SMP-MEM end workers 1 threads 2");
    say("SMP-END asking reboot(2) halt");
    L r = sc6(NR_REBOOT, 0xfee1deadl, 672274793l, (L)0xcdef0123ul, 0, 0, 0);
    l.n = 0; ls(&l, "SMP-END reboot(2) returned "); lsd(&l, r); le(&l);
    exit_group(1);
}
/* --- #589's pty runs (MEM-PTY-RUNS): kernel/console moves a pty's bytes to and from user memory in runs, one take of
   the space's mm word a run. Each case on a fresh pty (non-blocking at the master, and at the slave unless it says),
   its line `SMP-MEM ptyrun CASE ok` or `… WRONG what`, then the count. ---------------------------------------------- */
#define NR_IOCTL 16
#define NR_SETSID 112
#define PO_RDWR 2
#define PO_NOCTTY 0x100
#define PO_NONBLOCK 0x800
#define TCGETS 0x5401
#define TCSETS 0x5402
#define TIOCSCTTY 0x540E
#define TIOCSPGRP 0x5410
#define FIONREAD 0x541B
#define TIOCGPTN 0x80045430ul
#define TIOCSPTLCK 0x40045431ul
#define E_EAGAIN 11
#define E_EFAULT 14
#define E_EINTR 4
#define PT_SIGINT 2
struct ktermios { unsigned iflag, oflag, cflag, lflag; unsigned char line, cc[19]; };
static char pt_path[32];
static unsigned char pt_w[8192], pt_r[8192];
static L pt_ioctl(L fd, U req, void *arg) { return sc(NR_IOCTL, fd, (L)req, (L)arg); }
static L pt_open(L *m, L *s, L sflags) {
    *m = sc(NR_OPEN, "/dev/ptmx", PO_RDWR | PO_NOCTTY | PO_NONBLOCK, 0);
    if (*m < 0) return *m;
    int unlock = 0;
    unsigned n = 0;
    L r = pt_ioctl(*m, TIOCSPTLCK, &unlock);
    if (r == 0) r = pt_ioctl(*m, TIOCGPTN, &n);
    if (r < 0) { sc(NR_CLOSE, *m, 0, 0); return r; }
    const char *p = "/dev/pts/";
    int i = 0;
    while (p[i]) { pt_path[i] = p[i]; i++; }
    char t[12];
    int k = 12;
    do { t[--k] = (char)('0' + n % 10); n /= 10; } while (n);
    while (k < 12) pt_path[i++] = t[k++];
    pt_path[i] = 0;
    *s = sc(NR_OPEN, pt_path, PO_RDWR | PO_NOCTTY | sflags, 0);
    if (*s < 0) { sc(NR_CLOSE, *m, 0, 0); return *s; }
    return 0;
}
static void pt_close(L m, L s) { sc(NR_CLOSE, s, 0, 0); sc(NR_CLOSE, m, 0, 0); }
/* the slave's modes: raw (no ICANON, ECHO, ISIG, IEXTEN; no ICRNL, IXON; VMIN 1), or canonical, with ISIG, with
   OPOST|ONLCR as asked */
static L pt_mode(L s, int canon, int isig, int onlcr) {
    struct ktermios t;
    L r = pt_ioctl(s, TCGETS, &t);
    if (r < 0) return r;
    t.iflag &= ~(0x100u | 0x400u | 0x40u | 0x80u);
    t.oflag = onlcr ? 0x5u : 0u;
    t.lflag &= ~(0x2u | 0x8u | 0x1u | 0x8000u | 0x10u | 0x20u | 0x40u);
    if (canon) t.lflag |= 0x2u;
    if (isig) t.lflag |= 0x1u;
    t.cc[6] = 1;
    t.cc[5] = 0;
    return pt_ioctl(s, TCSETS, &t);
}
static unsigned char pt_pat(U i) { return (unsigned char)(i * 131 + (i >> 9) + 7); }
static unsigned char pt_letter(U i) { return (unsigned char)('a' + (i * 7 + i / 26) % 26); }
static U pt_queued(L m) { int n = -1; return pt_ioctl(m, FIONREAD, &n) == 0 ? (U)n : ~0ul; }
/* `total` bytes of the pattern written to `w` in writes of `wc` and read from `r` in reads of `rc`, both non-blocking,
   each byte checked in order; 0, or the case's WRONG text in `l` */
static int pt_move(struct ln *l, L w, L r, U total, U wc, U rc) {
    U sent = 0, recv = 0, idle = 0;
    while (recv < total) {
        int moved = 0;
        if (sent < total) {
            U k = total - sent < wc ? total - sent : wc;
            for (U i = 0; i < k; i++) pt_w[i] = pt_pat(sent + i);
            L x = sc(NR_WRITE, w, pt_w, k);
            if (x > 0) { sent += (U)x; moved = 1; }
            else if (x != -E_EAGAIN) { ls(l, "write at "); ld(l, sent); ls(l, " answered "); lsd(l, x); return 1; }
        }
        L y = sc(NR_READ, r, pt_r, rc);
        if (y > 0) {
            for (L i = 0; i < y; i++) {
                if (pt_r[i] != pt_pat(recv + (U)i)) {
                    ls(l, "byte "); ld(l, recv + (U)i); ls(l, " read "); ld(l, pt_r[i]); ls(l, " want "); ld(l, pt_pat(recv + (U)i));
                    return 1;
                }
            }
            recv += (U)y;
            moved = 1;
        } else if (y != -E_EAGAIN) { ls(l, "read at "); ld(l, recv); ls(l, " answered "); lsd(l, y); return 1; }
        if (moved) idle = 0;
        else if (++idle > 3000) { ls(l, "stalled: "); ld(l, sent); ls(l, " written, "); ld(l, recv); ls(l, " read"); return 1; }
        else nap(1000000);
    }
    return 0;
}
__attribute__((force_align_arg_pointer)) static void h_ptint(int s) { (void)s; M->pint++; }
static int pt_case(struct ln *l, int c) {
    L m, s;
    L e = pt_open(&m, &s, c == 2 ? 0 : PO_NONBLOCK);
    if (e < 0) { ls(l, "no pty: "); ls(l, "/dev/ptmx or "); ls(l, pt_path); ls(l, " answered "); lsd(l, e); return 1; }
    int bad = 0;
    if (c == 0) { /* wrap-oq: OQ (20480, five frames) three times round, 7000 written, 3000 read a call */
        /* A first 100 bytes leave OQ empty at 100, where its read stretches then start: a stretch begun at a frame's
           edge ends at the next one, so without them no read would cross an edge (modelled: 15 of the 30 reads cross
           a frame's edge, 3 the queue's end). */
        bad = pt_mode(s, 0, 0, 0) < 0 || pt_move(l, s, m, 100, 100, 100) || pt_move(l, s, m, 3 * 20480, 7000, 3000);
    } else if (c == 1) { /* wrap-iq: IQ (16384, four frames) and the slave's ring three times round, raw */
        bad = pt_mode(s, 0, 0, 0) < 0 || pt_move(l, m, s, 3 * 16384, 5000, 3000);
    } else if (c == 2) { /* wrap-ring: twelve canonical lines of 1000 bytes: the slave's ring (4096) round three times */
        if (pt_mode(s, 1, 0, 0) < 0) { ls(l, "TCSETS refused"); bad = 1; }
        for (U ln = 0; !bad && ln < 12; ln++) {
            for (U i = 0; i < 999; i++) pt_w[i] = pt_letter(ln * 999 + i);
            pt_w[999] = '\n';
            L x = sc(NR_WRITE, m, pt_w, 1000);
            if (x != 1000) { ls(l, "line "); ld(l, ln); ls(l, " written "); lsd(l, x); bad = 1; break; }
            L y = sc(NR_READ, s, pt_r, 4096);
            if (y != 1000) { ls(l, "line "); ld(l, ln); ls(l, " read "); lsd(l, y); ls(l, " bytes, want 1000"); bad = 1; break; }
            for (U i = 0; i < 1000; i++) {
                unsigned char want = i < 999 ? pt_letter(ln * 999 + i) : '\n';
                if (pt_r[i] != want) {
                    ls(l, "line "); ld(l, ln); ls(l, " byte "); ld(l, i); ls(l, " read "); ld(l, pt_r[i]); ls(l, " want "); ld(l, want);
                    bad = 1;
                    break;
                }
            }
        }
    } else if (c == 3 || c == 4) { /* split-read, split-write: a buffer whose second page is PROT_NONE */
        unsigned char *pg = map(8192, PROT_RW, MAP_PRIVATE_ANON);
        L pr = sc(NR_MPROTECT, pg + 4096, 4096, 0);
        if (failed_ret((L)pg) || pr != 0 || pt_mode(s, 0, 0, 0) < 0) { ls(l, "no buffer or mode"); bad = 1; }
        else if (c == 3) {
            for (U i = 0; i < 300; i++) pt_w[i] = pt_pat(i);
            L x = sc(NR_WRITE, s, pt_w, 300);
            L y = sc(NR_READ, m, pg + 4096 - 100, 300);
            U q = pt_queued(m);
            L z = sc(NR_READ, m, pt_r, 4096);
            int order = z == 300;
            for (U i = 0; order && i < 300; i++) order = pt_r[i] == pt_pat(i);
            if (x != 300 || y != -E_EFAULT || q != 300 || !order) {
                ls(l, "wrote "); lsd(l, x); ls(l, ", the read across the page answered "); lsd(l, y); ls(l, " (want -14), ");
                ld(l, q); ls(l, " still queued (want 300), then read "); lsd(l, z); ls(l, order ? " in order" : " NOT in order");
                bad = 1;
            }
        } else {
            for (U i = 0; i < 100; i++) pg[4096 - 100 + i] = pt_pat(i);
            L x = sc(NR_WRITE, s, pg + 4096 - 100, 300);
            U q = pt_queued(m);
            if (x != -E_EFAULT || q != 0) {
                ls(l, "the write across the page answered "); lsd(l, x); ls(l, " (want -14), "); ld(l, q); ls(l, " queued (want 0)");
                bad = 1;
            }
        }
        if (!failed_ret((L)pg)) sc(NR_MUNMAP, pg, 8192, 0);
    } else if (c == 5) { /* zero: a read of 0 with 5 queued, a write of 0 */
        L x = pt_mode(s, 0, 0, 0) < 0 ? -1 : sc(NR_WRITE, s, "hello", 5);
        L y = sc(NR_READ, m, pt_r, 0);
        U q = pt_queued(m);
        L z = sc(NR_WRITE, s, pt_w, 0);
        L d = sc(NR_READ, m, pt_r, 4096);
        if (x != 5 || y != 0 || q != 5 || z != 0 || d != 5) {
            ls(l, "wrote "); lsd(l, x); ls(l, ", the read of 0 answered "); lsd(l, y); ls(l, ", "); ld(l, q);
            ls(l, " still queued, the write of 0 answered "); lsd(l, z); ls(l, ", then read "); lsd(l, d);
            bad = 1;
        }
    } else if (c == 6) { /* onlcr-edge: "\nab\n" through OPOST|ONLCR, newlines at the run's first and last byte */
        L x = pt_mode(s, 0, 0, 1) < 0 ? -1 : sc(NR_WRITE, s, "\nab\n", 4);
        L y = sc(NR_READ, m, pt_r, 4096);
        const char *want = "\r\nab\r\n";
        int same6 = y == 6;
        for (int i = 0; same6 && i < 6; i++) same6 = pt_r[i] == (unsigned char)want[i];
        if (x != 4 || !same6) {
            ls(l, "wrote "); lsd(l, x); ls(l, ", read "); lsd(l, y); ls(l, " bytes:");
            for (L i = 0; i < y && i < 8; i++) { ls(l, " "); ld(l, pt_r[i]); }
            bad = 1;
        }
    } else if (c == 7) { /* onlcr-room: OQ full but one byte; a newline's two bytes fit whole or not at all */
        U filled = 0;
        if (pt_mode(s, 0, 0, 1) < 0) { ls(l, "TCSETS refused"); bad = 1; }
        for (U i = 0; i < 8192; i++) pt_w[i] = 'x';
        for (int k = 0; !bad && k < 64; k++) {
            L x = sc(NR_WRITE, s, pt_w, 4096);
            if (x > 0) { filled += (U)x; continue; }
            if (x != -E_EAGAIN) { ls(l, "filling answered "); lsd(l, x); bad = 1; }
            break;
        }
        if (!bad) {
            L one = sc(NR_READ, m, pt_r, 1);
            L nl = sc(NR_WRITE, s, "\n", 1);
            U q1 = pt_queued(m);
            L xx = sc(NR_WRITE, s, "x", 1);
            U q2 = pt_queued(m);
            if (one != 1 || nl != -E_EAGAIN || q1 != filled - 1 || xx != 1 || q2 != filled) {
                ls(l, "filled "); ld(l, filled); ls(l, ", read "); lsd(l, one); ls(l, ", the newline answered "); lsd(l, nl);
                ls(l, " (want -11) with "); ld(l, q1); ls(l, " queued, then x answered "); lsd(l, xx); ls(l, " with "); ld(l, q2);
                bad = 1;
            }
        }
    } else { /* isig-mid: "ab^Ccd" written to the master in one call, then "\n": SIGINT to the foreground group, the line
                discipline's flush of "ab", and the slave's next line "cd\n" */
        M->pready = 0; M->pint = 0; M->pgotn = 0;
        L k = fork();
        if (k == 0) {
            sc(NR_SETSID, 0, 0, 0);
            L s2 = sc(NR_OPEN, pt_path, PO_RDWR, 0);
            int me = (int)getpid();
            if (s2 < 0 || pt_ioctl(s2, TIOCSCTTY, 0) < 0 || pt_ioctl(s2, TIOCSPGRP, &me) < 0 || pt_mode(s2, 1, 1, 0) < 0)
                exit_group(3);
            on(PT_SIGINT, h_ptint);
            M->pready = 1;
            for (int tries = 0; tries < 100; tries++) {
                unsigned char b[64];
                L y = sc(NR_READ, s2, b, 64);
                if (y == -E_EINTR) continue;
                if (y > 0) { for (L i = 0; i < y && i < 64; i++) M->pgot[i] = b[i]; M->pgotn = (U)y; }
                break;
            }
            exit_group(0);
        }
        U end = mono_ns() + 2000000000ul;
        while (k > 0 && !M->pready && mono_ns() < end) nap(1000000);
        L x = sc(NR_WRITE, m, "ab\003cd", 5);
        nap(50000000);
        L y = sc(NR_WRITE, m, "\n", 1);
        int st = 0, done = 0;
        end = mono_ns() + 2000000000ul;
        while (k > 0 && mono_ns() < end) { if (wait4(k, &st, WNOHANG, 0) == k) { done = 1; break; } nap(5000000); }
        if (k > 0 && !done) { sc(NR_KILL, k, SIGKILL, 0); wait4(k, &st, 0, 0); }
        int got = M->pgotn == 3 && M->pgot[0] == 'c' && M->pgot[1] == 'd' && M->pgot[2] == '\n';
        if (k <= 0 || !M->pready || x != 5 || y != 1 || M->pint != 1 || !got || !done) {
            ls(l, k <= 0 ? "no child" : !M->pready ? "the child never took its terminal" : "");
            ls(l, " wrote "); lsd(l, x); ls(l, " and "); lsd(l, y); ls(l, ", SIGINT heard "); ld(l, M->pint);
            ls(l, ", the slave read "); ld(l, M->pgotn); ls(l, " bytes"); ls(l, got ? " (cd)" : ""); ls(l, done ? "" : ", the child stuck");
            bad = 1;
        }
    }
    pt_close(m, s);
    return bad;
}
static void mem_ptyrun(void) {
    static const char *names[] = { "wrap-oq", "wrap-iq", "wrap-ring", "split-read", "split-write", "zero", "onlcr-edge",
                                   "onlcr-room", "isig-mid" };
    struct ln l, w;
    U good = 0;
    for (int c = 0; c < 9; c++) {
        w.n = 0;
        int bad = pt_case(&w, c);
        l.n = 0; ls(&l, "SMP-MEM ptyrun "); ls(&l, names[c]);
        if (bad) { ls(&l, " WRONG "); for (U i = 0; i < w.n; i++) lc(&l, w.b[i]); }
        else { ls(&l, " ok"); good++; }
        le(&l);
    }
    l.n = 0; ls(&l, "SMP-MEM ptyrun cases 9 ok "); ld(&l, good); le(&l);
}
/* --- a stop's report (pax#616): the test kernel's stop kinds ----------------------------------------------------
   stop-plain (no word): the five stop rounds, then SMP-STOP-TTY. stop-late (`pax.stoplate=MS`, a stopped process's
   running threads held in ring 3 MS ms): the five rounds, SMP-STOP-SEAM and SMP-STOP-CONT. */
#define NR_SETPGID 109
#define NR_WAITID 247
#define TOSTOP_FLAG 0x100u
/* /proc/<pid>/stat's state letter, the one after the name's closing parenthesis; '?' when it cannot be read */
static char stat_letter(L pid) {
    char path[32] = "/proc/", buf[256];
    int i = 6;
    char t[20];
    int k = 20;
    U v = (U)pid;
    do { t[--k] = (char)('0' + v % 10); v /= 10; } while (v);
    while (k < 20) path[i++] = t[k++];
    const char *tail = "/stat";
    while (*tail) path[i++] = *tail++;
    path[i] = 0;
    L fd = sc(NR_OPEN, path, 0, 0);
    if (fd < 0) return '?';
    L n = sc(NR_READ, fd, buf, sizeof buf - 1);
    sc(NR_CLOSE, fd, 0, 0);
    if (n <= 0) return '?';
    L close = -1;
    for (L j = 0; j < n; j++) if (buf[j] == ')') close = j;
    return close >= 0 && close + 2 < n ? buf[close + 2] : '?';
}
/* SMP-STOP-SEAM: inside the word's window, right after SIGSTOP, the state letter and wait4(WNOHANG|WUNTRACED) (`wait 0`:
   nothing to report yet); then, once the stop is reported (blocking, unless the first look already had it), the letter
   again and the status. Three rounds, the target continued between them. */
static void seam_rounds(void) {
    struct ln l;
    L w = spinner();
    nap(20000000);
    for (int r = 0; r < 3; r++) {
        int st = 0, st2 = 0, st3 = 0;
        await_elsewhere(w);
        sc(NR_KILL, w, SIGSTOP, 0);
        char now = stat_letter(w);
        L q = wait4(w, &st, WUNTRACED | WNOHANG, 0);
        L a = q == w ? w : wait4(w, &st2, WUNTRACED, 0);
        char then = stat_letter(w);
        l.n = 0; ls(&l, "SMP-STOP-SEAM round "); ld(&l, (U)r); ls(&l, " pid "); lsd(&l, w); ls(&l, " at-once "); lc(&l, now);
        ls(&l, " wait "); if (q == w) lx(&l, (U)st); else lsd(&l, q);
        ls(&l, " reported "); lc(&l, then); ls(&l, " status "); lx(&l, a == w ? (U)(q == w ? st : st2) : 0xdead); le(&l);
        sc(NR_KILL, w, SIGCONT, 0);
        wait_status(w, &st3, WCONTINUED, 2000);
        nap(20000000);
    }
    int st = 0;
    sc(NR_KILL, w, SIGKILL, 0);
    wait4(w, &st, 0, 0);
    say("SMP-STOP-SEAM done");
}
/* the SIGCHLD handler of SMP-STOP-CONT (SA_SIGINFO): the count, the first one's si_code and si_status */
__attribute__((force_align_arg_pointer)) static void h_chldinfo(int sig, void *info, void *uc) {
    (void)sig; (void)uc;
    int *i = (int *)info;
    if (__atomic_add_fetch(&G->cn, 1, __ATOMIC_SEQ_CST) == 1) { G->ccode = (U)i[2]; G->cstat = (U)i[6]; }
}
static const char *cld_name(U c) {
    return c == 1 ? "CLD_EXITED" : c == 2 ? "CLD_KILLED" : c == 3 ? "CLD_DUMPED" : c == 4 ? "CLD_TRAPPED" :
           c == 5 ? "CLD_STOPPED" : c == 6 ? "CLD_CONTINUED" : "other";
}
/* SMP-STOP-CONT: inside the window, SIGSTOP and SIGCONT at once; what the parent is then told: its SIGCHLDs over 50 ms
   (the first one's code and status) and waitid's WSTOPPED|WCONTINUED|WNOHANG answer. Linux told nothing in 2000 of
   2000 back-to-back rounds (the pool's reading). Three rounds, each left to settle before the next. */
static void cont_rounds(void) {
    struct ln l;
    struct ksa a = { (void (*)(int))h_chldinfo, 0x04000004ul, smp_restorer, 0 }; /* SA_RESTORER | SA_SIGINFO */
    sc6(NR_SIGACTION, 17, (L)&a, 0, 8, 0, 0);
    L w = spinner();
    nap(20000000);
    for (int r = 0; r < 3; r++) {
        int info[32];
        G->cn = 0; G->ccode = 0; G->cstat = 0;
        await_elsewhere(w);
        sc(NR_KILL, w, SIGSTOP, 0);
        sc(NR_KILL, w, SIGCONT, 0);
        nap(50000000);
        for (int j = 0; j < 32; j++) info[j] = 0;
        L x = sc6(NR_WAITID, 1, w, (L)info, WUNTRACED | WCONTINUED | WNOHANG, 0, 0);
        U n = G->cn, code = G->ccode, stat = G->cstat;
        l.n = 0; ls(&l, "SMP-STOP-CONT round "); ld(&l, (U)r); ls(&l, " pid "); lsd(&l, w); ls(&l, " sigchld ");
        if (!n) ls(&l, "none"); else { ls(&l, cld_name(code)); lc(&l, '/'); ld(&l, stat); if (n > 1) { lc(&l, '+'); ld(&l, n - 1); } }
        ls(&l, " waitid ");
        if (x < 0) { ls(&l, "errno-"); ld(&l, (U)-x); } else if (!info[4]) ls(&l, "none"); else ls(&l, cld_name((U)info[2]));
        le(&l);
        /* settle: past the word's window and the target's next tick, any report left taken */
        nap(60000000);
        int st = 0;
        while (wait4(w, &st, WUNTRACED | WCONTINUED | WNOHANG, 0) == w) {}
    }
    int st = 0;
    sc(NR_KILL, w, SIGKILL, 0);
    wait4(w, &st, 0, 0);
    on(17, 0);
    say("SMP-STOP-CONT done");
}
/* SMP-STOP-TTY: the terminal's background rule on a process of three threads. On a fresh pty, a session leader (the
   shell) takes the slave as its controlling terminal with its own group in the foreground, and forks the job, a group
   of its own (in the background): two threads spin, its main thread reads the slave (SIGTTIN). The shell waits for the
   stop, reads held over 30 ms, puts the job in the foreground, continues it, and writes it a byte, which ends the read;
   then, the shell's group in the foreground again and TOSTOP set, the job's main thread writes the slave (SIGTTOU), and
   the same. The shell prints both rounds and ends. */
static void tty_spin(void *arg) { (void)arg; for (;;) G->spins++; }
static void tty_rows(void) {
    struct ln l;
    L m, s;
    if (pt_open(&m, &s, 0) < 0) { say("SMP-STOP-TTY no pty"); say("SMP-STOP-TTY done"); return; }
    sc(NR_CLOSE, s, 0, 0);
    G->tgo = 0; G->tdone = 0; G->spins = 0;
    L sh = fork();
    if (sh == 0) {
        sc(NR_SETSID, 0, 0, 0);
        on(22, (void (*)(int))1); /* SIGTTOU ignored, as a shell does: it sets the foreground from the background */
        L s2 = sc(NR_OPEN, pt_path, PO_RDWR, 0);
        int me = (int)getpid();
        if (s2 < 0 || pt_ioctl(s2, TIOCSCTTY, 0) < 0 || pt_ioctl(s2, TIOCSPGRP, &me) < 0 || pt_mode(s2, 1, 0, 0) < 0) exit_group(3);
        L job = fork();
        if (job == 0) {
            on(22, 0); /* the job takes SIGTTOU at its default (the shell's ignore is inherited) */
            sc(NR_SETPGID, 0, 0, 0);
            struct thr t1, t2;
            spawn(&t1, tty_spin, 0);
            spawn(&t2, tty_spin, 0);
            nap(20000000);
            await_either(t1.tid, t2.tid); /* a spinner running elsewhere when the stop is decided */
            char b[8];
            sc(NR_READ, s2, b, 1); /* background: SIGTTIN stops the job; continued in the foreground, the shell's byte */
            while (!G->tgo) nap(1000000);
            await_either(t1.tid, t2.tid);
            sc(NR_WRITE, s2, "w", 1); /* background under TOSTOP: SIGTTOU stops it; continued in the foreground, written */
            while (!G->tdone) nap(1000000);
            exit_group(0);
        }
        sc(NR_SETPGID, job, job, 0);
        int jg = (int)job, st = 0, st2 = 0;
        for (int r = 0; r < 2; r++) {
            int sig = r ? 22 : 21;
            L a = wait_status(job, &st, WUNTRACED, 5000); /* past the job's 20 ms nap and its look's 2 s */
            U s0 = G->spins; nap(30000000); U s1 = G->spins;
            pt_ioctl(s2, TIOCSPGRP, &jg);
            sc(NR_KILL, job, SIGCONT, 0);
            L b = wait_status(job, &st2, WCONTINUED, 2000);
            nap(30000000); U s2c = G->spins;
            if (!r) sc(NR_WRITE, m, "x\n", 2); /* canonical: the line ends the job's read */
            l.n = 0; ls(&l, "SMP-STOP-TTY round "); ld(&l, (U)r); ls(&l, " sig "); ld(&l, (U)sig); ls(&l, " pid "); lsd(&l, job);
            ls(&l, " status "); lx(&l, a == job ? (U)st : 0xdead); ls(&l, " cont status "); lx(&l, b == job ? (U)st2 : 0xdead);
            ls(&l, s1 == s0 ? " held yes" : " held no"); ls(&l, s2c > s1 ? " resumed yes" : " resumed no"); le(&l);
            if (!r) {
                nap(20000000);
                pt_ioctl(s2, TIOCSPGRP, &me);
                struct ktermios t;
                if (pt_ioctl(s2, TCGETS, &t) == 0) { t.lflag |= TOSTOP_FLAG; pt_ioctl(s2, TCSETS, &t); }
                G->tgo = 1;
            }
        }
        G->tdone = 1;
        st = 0;
        wait_status(job, &st, 0, 2000);
        exit_group(0);
    }
    int st = 0;
    wait_status(sh, &st, 0, 20000); /* the shell's two rounds, each 5 s and 2 s of waits at most */
    sc(NR_CLOSE, m, 0, 0);
    say("SMP-STOP-TTY done");
}
static void row_stop_kind(int late) {
    G = shared_page();
    L w = spinner();
    nap(20000000);
    stop_rounds(w);
    int st = 0;
    sc(NR_KILL, w, SIGKILL, 0);
    wait4(w, &st, 0, 0);
    say("SMP-SIGNAL done");
    G = shared_page();
    if (late) {
        seam_rounds();
        G = shared_page();
        cont_rounds();
    } else {
        tty_rows();
    }
}

/* --- pax#850 (MM-SPIN-UNDER-KLOCK): a thread's copies to and from its own memory while its sibling's memory calls run
   off the kernel lock. Thread A maps 32 MiB (eager) and unmaps it, for at least 1.5 s and four rounds (12 s limit), holding its space's mm
   word off the lock in each call; the main thread B meanwhile makes the calls whose copies pax#850 saw waiting for that
   word under the kernel lock: clock_gettime, gettimeofday, a 64-byte pipe write and read, poll on the pipe (timeout
   0), ioctl(FIONREAD) on a pty's master (a pipe's is -ENOTTY here, which copies nothing) and a zero nanosleep. The
   kernel lock's ledger is read around it (klock 11 and 12): every mm take is made under the kernel lock, so the mm
   class's contended takes between the reads are waits for a busy word with the kernel lock held. A's and B's
   processors are looked at twice (0.4 s and 1 s in). */
#define NR_POLL 7
#define NR_GETTIMEOFDAY 96
struct cc_pfd { int fd; short events, revents; };
static volatile U cc_stop, cc_maps, cc_atid;
static void cc_a(void *arg) {
    (void)arg;
    cc_atid = (U)gettid();
    /* A slow boot may complete only two or three rounds in the usual
       window. Give the fourth a chance without extending a stuck test. */
    U start = rdtsc(), minimum = cycles_of_ms(1500), limit = cycles_of_ms(12000);
    for (;;) {
        U elapsed = rdtsc() - start;
        if (elapsed >= limit || (elapsed >= minimum && cc_maps >= 4)) break;
        L m = (L)map(32ul << 20, PROT_RW, MAP_PRIVATE_ANON);
        if (failed_ret(m)) break;
        sc(NR_MUNMAP, m, 32ul << 20, 0);
        cc_maps++;
    }
    cc_stop = 1;
}
static void mem_copyconvoy(void) {
    klock_dump("SMP-MEM klock 11 begin", "SMP-MEM klock 11 end");
    L p = fork();
    if (p == 0) {
        struct thr t;
        struct snap z;
        struct ln l;
        int fds[2];
        L pm = -1, ps = -1;
        U n[6] = { 0, 0, 0, 0, 0, 0 }; /* clock, tod, pipe, poll, ioctl, sleep */
        L ac[2] = { -1, -1 }, bc[2] = { -1, -1 };
        cc_stop = 0; cc_maps = 0; cc_atid = 0;
        if (sc(NR_PIPE2, fds, 0, 0) != 0) { say("SMP-MEM copyconvoy pipe2 failed"); exit_group(1); }
        if (pt_open(&pm, &ps, 0) != 0) say("SMP-MEM copyconvoy no pty: its ioctl is never made");
        spawn(&t, cc_a, 0);
        U t0 = rdtsc(), ts[2], tv[2], zero[2] = { 0, 0 };
        unsigned char b[64];
        int q, look = 0;
        for (int i = 0; i < 64; i++) b[i] = (unsigned char)i;
        while (!cc_stop) {
            if (sc(NR_CLOCK_GETTIME, 1, ts, 0) == 0) n[0]++;
            if (sc(NR_GETTIMEOFDAY, tv, 0, 0) == 0) n[1]++;
            if (sc(NR_WRITE, fds[1], b, sizeof b) == (L)sizeof b && sc(NR_READ, fds[0], b, sizeof b) == (L)sizeof b) n[2]++;
            struct cc_pfd pf = { fds[0], 1, 0 };
            if (sc(NR_POLL, &pf, 1, 0) >= 0) n[3]++;
            if (pm >= 0 && sc(NR_IOCTL, pm, FIONREAD, &q) == 0) n[4]++;
            if (sc(NR_NANOSLEEP, zero, 0, 0) == 0) n[5]++;
            if (look < 2 && rdtsc() - t0 > cycles_of_ms(look ? 1000 : 400)) {
                if (take(&z)) { ac[look] = cpu_of(&z, (L)cc_atid); bc[look] = cpu_of(&z, gettid()); }
                look++;
            }
        }
        join(&t);
        l.n = 0; ls(&l, "SMP-MEM copyconvoy maps "); ld(&l, cc_maps);
        ls(&l, " clock "); ld(&l, n[0]); ls(&l, " tod "); ld(&l, n[1]); ls(&l, " pipe "); ld(&l, n[2]);
        ls(&l, " poll "); ld(&l, n[3]); ls(&l, " ioctl "); ld(&l, n[4]); ls(&l, " sleep "); ld(&l, n[5]);
        ls(&l, " a-cpu "); lcpu(&l, ac[0]); lc(&l, ' '); lcpu(&l, ac[1]);
        ls(&l, " b-cpu "); lcpu(&l, bc[0]); lc(&l, ' '); lcpu(&l, bc[1]); le(&l);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
    klock_dump("SMP-MEM klock 12 begin", "SMP-MEM klock 12 end");
}
/* --- pax#851 (KLOCK-OVERTAKES): one thread a processor calling getppid back to back for 2 s, so each entry of the
   kernel lock waits beside every other processor's. The test build counts, at each fresh acquisition, the
   acquisitions others made since that entry's first look; its largest is read after the step (klock 13 and 14).
   Halfway, the threads seen running on a processor are counted. */
static volatile U ot_stop, ot_calls[MAXC];
static volatile L ot_tid[MAXC];
static void ot_thread(void *arg) {
    U i = (U)arg, n = 0;
    ot_tid[i] = gettid();
    while (!ot_stop) { sc(NR_GETPPID, 0, 0, 0); n++; }
    ot_calls[i] = n;
}
static void mem_overtakes(void) {
    klock_dump("SMP-MEM klock 13 begin", "SMP-MEM klock 13 end");
    L p = fork();
    if (p == 0) {
        static struct thr t[MAXC];
        struct snap z;
        struct ln l;
        int n = started_cpus < MAXC ? (int)started_cpus : MAXC, running = 0;
        U calls = 0;
        ot_stop = 0;
        for (int i = 0; i < n; i++) { ot_calls[i] = 0; ot_tid[i] = 0; spawn(&t[i], ot_thread, (void *)(U)i); }
        nap(1000000000);
        if (take(&z)) for (int i = 0; i < n; i++) if (ot_tid[i] && cpu_of(&z, ot_tid[i]) >= 0) running++;
        nap(1000000000);
        ot_stop = 1;
        for (int i = 0; i < n; i++) { join(&t[i]); calls += ot_calls[i]; }
        l.n = 0; ls(&l, "SMP-MEM overtakes threads "); ld(&l, (U)n); ls(&l, " calls "); ld(&l, calls);
        ls(&l, " running "); ld(&l, (U)running); le(&l);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
    klock_dump("SMP-MEM klock 14 begin", "SMP-MEM klock 14 end");
}
/* --- The kernel lock's wait counters (KLOCK-WAIT-COUNT, KLOCK-FREE-COUNT) --------------------------------------------
   Two threads of one process, A (this one) and B, each spinning on its own processor. KLOCK-WAIT-COUNT: B calls getpid
   back to back while A makes one slow call (getppid with SLOW_MARK, which a test kernel holds `pax.slowcall` ms under
   the kernel lock): B's processor waits for the lock about as long as the call, held, never free. /proc/pax-cpus and
   /proc/pax-held are copied before and after (`klockwait-1`, `klockwait-2`); the line says the call's cycles as A read them, the TSC's
   rate, each thread's processor before and after, and B's calls. KLOCK-FREE-COUNT: 20 rounds, each a getppid with
   STALL_MARK, which a test kernel given `pax.turnstall=CYCLES` holds 2 ms and ends by stalling the processor whose
   ticket is the next turn (B's, waiting in its getpid) CYCLES cycles inside its spin, then at once a getpid of A's own:
   A's processor finds the lock free on B's turn and watches it until B comes back or A passes the turn over. A spins in
   ring 3 between rounds, never sleeps, so it stays on its processor. /proc/pax-cpus is copied around the rounds
   (`klockfree-1`, `klockfree-2`) and /proc/pax-klock too (klock 15 and 16: the test kernel's round counts). */
#define STALL_MARK 0x5105ca16ul
#define KF_ROUNDS 20
static volatile U kw_stop, kw_ready, kw_calls;
static volatile L kw_btid;
static void kw_b(void *arg) {
    (void)arg;
    U n = 0;
    kw_btid = gettid();
    kw_ready = 1;
    while (!kw_stop) { getpid(); n++; }
    kw_calls = n;
}
static void spin_us(U us) { U end = rdtsc() + tsc_hz / 1000000 * us; while (rdtsc() < end) {} }
static void kw_where(L *a, L *b) {
    struct snap z;
    *a = *b = -1;
    if (take(&z)) { *a = cpu_of(&z, gettid()); *b = cpu_of(&z, kw_btid); }
}
static void kw_line(const char *what, U v, U rounds, L a0, L a1, L b0, L b1) {
    struct ln l;
    l.n = 0; ls(&l, "SMP-MEM "); ls(&l, what); ls(&l, rounds ? " rounds " : " slow-cycles "); ld(&l, v);
    ls(&l, " hz "); ld(&l, tsc_hz); ls(&l, " a-cpu "); lcpu(&l, a0); lc(&l, ' '); lcpu(&l, a1);
    ls(&l, " b-cpu "); lcpu(&l, b0); lc(&l, ' '); lcpu(&l, b1); ls(&l, " calls "); ld(&l, kw_calls); le(&l);
}
static void mem_klockwait(void) {
    L p = fork();
    if (p == 0) {
        struct thr t;
        L a0, a1, b0, b1;
        kw_stop = 0; kw_ready = 0; kw_calls = 0; kw_btid = 0;
        spawn(&t, kw_b, 0);
        await(&kw_ready, 1000);
        spin_us(20000);
        kw_where(&a0, &b0);
        census("klockwait-1");
        U s0 = rdtsc();
        sc(NR_GETPPID, SLOW_MARK, 0, 0);
        U d = rdtsc() - s0;
        census("klockwait-2");
        kw_where(&a1, &b1);
        kw_stop = 1;
        join(&t);
        kw_line("klockwait", d, 0, a0, a1, b0, b1);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
}
static void mem_klockfree(void) {
    klock_dump("SMP-MEM klock 15 begin", "SMP-MEM klock 15 end");
    L p = fork();
    if (p == 0) {
        struct thr t;
        L a0, a1, b0, b1;
        kw_stop = 0; kw_ready = 0; kw_calls = 0; kw_btid = 0;
        spawn(&t, kw_b, 0);
        await(&kw_ready, 1000);
        spin_us(20000);
        kw_where(&a0, &b0);
        census("klockfree-1");
        for (int r = 0; r < KF_ROUNDS; r++) {
            sc(NR_GETPPID, STALL_MARK, 0, 0);
            getpid();
            spin_us(500);
        }
        census("klockfree-2");
        kw_where(&a1, &b1);
        kw_stop = 1;
        join(&t);
        kw_line("klockfree", KF_ROUNDS, 1, a0, a1, b0, b1);
        exit_group(0);
    }
    int st;
    if (p > 0) wait4(p, &st, 0, 0);
    klock_dump("SMP-MEM klock 16 begin", "SMP-MEM klock 16 end");
}
static void row_memory(void) {
    M = shared_page();
    on(SIGSEGV, h_mseg);
    mem_ptyrun();
    mem_churn(2000);
    mem_brk();
    mem_stackonce(); /* px203 */
    mem_tlb(64);
    mem_convoy();
    mem_vfork();
    mem_busy();
    mem_batch();
    mem_copyconvoy(); /* pax#850 */
    mem_overtakes(); /* pax#851 */
    mem_klockwait(); /* the lock's wait counters: KLOCK-WAIT-COUNT */
    mem_klockfree(); /* KLOCK-FREE-COUNT, KLOCK-PASSOVER-BOUND */
    mem_vforkwait();
    mem_execwait();
    mem_restart();
    mem_end();
}

/* --- pax#852: the wake kind (SLEEP-TICKS, WAKE-DISPATCHES, URGENT-RESCHED) --------------------------------------------
   SLEEP-TICKS first, on an idle machine: 20 rounds, each starting just after CLOCK_MONOTONIC changes (PAX's clock is the
   tick count, one step a tick), of a 1 ms nanosleep, and the tick boundaries it crossed, read from the same clock. Then
   2N spinners on the N processors that run threads (/proc/pax-cpus' `active`), which make no system call, and three
   watched threads, one at a time, each naming itself to a test kernel by getppid(WAKE_WATCH) and having its counts said
   by getppid(WAKE_REPORT) (`testwords: wake tid T …`, tests/mpx6-smp.d/testwords.lu): a sleeper of 40 1 ms nanosleeps
   (wakes by a deadline), a futex waiter woken 20 times by this thread after it has waited 20 ms each time (futex wakes),
   and a pty's reader woken by 40 bytes from a writer that never blocks (urgent wakes with every processor busy). The
   probe says each phase's watched tid, rounds and what it saw; the kernel's line carries the counts. */
#define WK_TICK_NS 10000000ul /* kernel/timer's PERIOD_NS */
#define WAKE_WATCH 0x5105cb01ul
#define WAKE_REPORT 0x5105cb02ul
#define WK_MAX 32
static struct thr wk_thr[WK_MAX], wk_one, wk_two;
static volatile U wk_stop, wk_started, wk_got, wk_ready;
static volatile int wk_word, wk_done;
static volatile U *wk_c;
static L wk_m = -1, wk_s = -1;
static void wk_spin(void *arg) {
    U i = (U)arg;
    __atomic_add_fetch(&wk_started, 1, __ATOMIC_SEQ_CST);
    while (!wk_stop) wk_c[i * 8]++;
}
/* a phase's end, in its watched thread: the counts said, this thread woken */
static void wk_finish(void) {
    sc(NR_GETPPID, WAKE_REPORT, 0, 0);
    __atomic_store_n(&wk_done, 1, __ATOMIC_SEQ_CST);
    futex(&wk_done, FUTEX_WAKE_PRIVATE, 1);
}
/* this thread waits for the phase's end, up to `ms` of TSC time (each wait bounded at 500 ms) */
static int wk_wait_done(U ms) {
    U end = rdtsc() + cycles_of_ms(ms);
    while (!__atomic_load_n(&wk_done, __ATOMIC_SEQ_CST)) {
        if (rdtsc() > end) return 0;
        U ts[2] = { 0, 500000000ul };
        sc6(NR_FUTEX, (L)&wk_done, FUTEX_WAIT_PRIVATE, 0, (L)ts, 0, 0);
    }
    return 1;
}
static void wk_sleeper(void *arg) {
    (void)arg;
    sc(NR_GETPPID, WAKE_WATCH, 0, 0);
    for (int r = 0; r < 40; r++) nap(1000000);
    wk_finish();
}
static void wk_waiter(void *arg) {
    (void)arg;
    sc(NR_GETPPID, WAKE_WATCH, 0, 0);
    __atomic_store_n(&wk_ready, 1, __ATOMIC_SEQ_CST);
    for (int r = 0; r < 20; r++) {
        while (!__atomic_load_n(&wk_word, __ATOMIC_SEQ_CST)) futex(&wk_word, FUTEX_WAIT_PRIVATE, 0);
        __atomic_store_n(&wk_word, 0, __ATOMIC_SEQ_CST);
        __atomic_add_fetch(&wk_got, 1, __ATOMIC_SEQ_CST);
    }
    wk_finish();
}
static void wk_reader(void *arg) {
    (void)arg;
    sc(NR_GETPPID, WAKE_WATCH, 0, 0);
    __atomic_store_n(&wk_ready, 1, __ATOMIC_SEQ_CST);
    for (int r = 0; r < 40; r++) {
        char c;
        if (sc(NR_READ, wk_s, &c, 1) != 1) break;
        __atomic_add_fetch(&wk_got, 1, __ATOMIC_SEQ_CST);
    }
    wk_finish();
}
/* the pty's writer: never blocks; 3 ms of spin, one byte, then spins until the reader has it (2 s at most) */
static void wk_writer(void *arg) {
    (void)arg;
    U end = rdtsc() + cycles_of_ms(2000);
    while (!wk_ready && rdtsc() < end) {}
    for (U r = 0; r < 40; r++) {
        U t = rdtsc() + cycles_of_ms(3);
        while (rdtsc() < t) {}
        if (sc(NR_WRITE, wk_m, "w", 1) != 1) break;
        end = rdtsc() + cycles_of_ms(2000);
        while (wk_got <= r && rdtsc() < end) {}
    }
}
static void wk_phase_line(const char *name, L tid, U rounds, const char *what, U seen, int done) {
    struct ln l;
    l.n = 0; ls(&l, "SMP-WAKE phase "); ls(&l, name); ls(&l, " tid "); lsd(&l, tid); ls(&l, " rounds "); ld(&l, rounds);
    ls(&l, " "); ls(&l, what); ls(&l, " "); ld(&l, seen); ls(&l, done ? " done yes" : " done no"); le(&l);
}
static void row_wake(void) {
    struct ln l;
    struct snap z;
    /* SLEEP-TICKS: idle, before the spinners */
    U hist[4] = { 0, 0, 0, 0 }, min = ~0ul;
    for (int r = 0; r < 20; r++) {
        U a = mono_ns(), t0;
        do { t0 = mono_ns(); } while (t0 == a);
        nap(1000000);
        U t1 = mono_ns();
        U k = (t1 - t0 + WK_TICK_NS / 2) / WK_TICK_NS;
        hist[k < 3 ? k : 3]++;
        if (k < min) min = k;
    }
    l.n = 0; ls(&l, "SMP-WAKE sleep rounds 20 ticks 0:"); ld(&l, hist[0]); ls(&l, " 1:"); ld(&l, hist[1]); ls(&l, " 2:");
    ld(&l, hist[2]); ls(&l, " 3+:"); ld(&l, hist[3]); ls(&l, " min "); ld(&l, min); le(&l);
    /* the spinners: 2N on N */
    int n = take(&z) && z.active > 0 ? (int)z.active : 1;
    int t = 2 * n > WK_MAX ? WK_MAX : 2 * n;
    wk_c = map(4096 * 8, PROT_RW, MAP_PRIVATE_ANON);
    wk_stop = 0; wk_started = 0;
    for (int i = 0; i < t; i++) spawn(&wk_thr[i], wk_spin, (void *)(U)i);
    U end = rdtsc() + cycles_of_ms(2000);
    while (wk_started < (U)t && rdtsc() < end) nap(1000000);
    l.n = 0; ls(&l, "SMP-WAKE spinners "); ld(&l, (U)t); ls(&l, " started "); ld(&l, wk_started); ls(&l, " processors ");
    ld(&l, (U)n); le(&l);
    nap(200000000);
    /* WAKE-DISPATCHES, wakes by a deadline: the sleeper */
    wk_done = 0;
    L tid = spawn(&wk_one, wk_sleeper, 0);
    int done = wk_wait_done(30000);
    join(&wk_one);
    wk_phase_line("timeout", tid, 40, "slept", 40, done);
    /* WAKE-DISPATCHES, futex wakes: the waiter, woken by this thread after 20 ms each time */
    wk_done = 0; wk_word = 0; wk_got = 0; wk_ready = 0;
    tid = spawn(&wk_one, wk_waiter, 0);
    end = rdtsc() + cycles_of_ms(2000);
    while (!wk_ready && rdtsc() < end) nap(1000000);
    for (U r = 0; r < 20; r++) {
        nap(20000000);
        __atomic_store_n(&wk_word, 1, __ATOMIC_SEQ_CST);
        futex(&wk_word, FUTEX_WAKE_PRIVATE, 1);
        end = rdtsc() + cycles_of_ms(2000);
        while (wk_got <= r && rdtsc() < end) nap(1000000);
    }
    done = wk_wait_done(5000);
    /* a round that lost its wake leaves the waiter short of 20: it is woken on until it ends, so the join returns */
    end = rdtsc() + cycles_of_ms(10000);
    while (!wk_done && rdtsc() < end) {
        __atomic_store_n(&wk_word, 1, __ATOMIC_SEQ_CST);
        futex(&wk_word, FUTEX_WAKE_PRIVATE, 1);
        nap(1000000);
    }
    join(&wk_one);
    wk_phase_line("futex", tid, 20, "woken", wk_got, done);
    /* URGENT-RESCHED: the pty's reader, its writer never blocking */
    wk_done = 0; wk_got = 0; wk_ready = 0;
    L r = pt_open(&wk_m, &wk_s, 0);
    if (r == 0) r = pt_mode(wk_s, 0, 0, 0);
    if (r != 0) {
        l.n = 0; ls(&l, "SMP-WAKE phase pty refused "); lsd(&l, r); le(&l);
    } else {
        tid = spawn(&wk_one, wk_reader, 0);
        spawn(&wk_two, wk_writer, 0);
        done = wk_wait_done(30000);
        join(&wk_two);
        /* a writer that gave up leaves the reader short of 40 bytes: it is fed until it ends, so the join returns */
        end = rdtsc() + cycles_of_ms(10000);
        while (!wk_done && rdtsc() < end) {
            sc(NR_WRITE, wk_m, "w", 1);
            nap(10000000);
        }
        join(&wk_one);
        wk_phase_line("pty", tid, 40, "read", wk_got, done);
        pt_close(wk_m, wk_s);
    }
    wk_stop = 1;
    for (int i = 0; i < t; i++) join(&wk_thr[i]);
    say("SMP-WAKE done");
}

#include "exec-probe.h"
#include "owncall-probe.h"
#include "exitoff-probe.h"
#include "futexoff-probe.h"
#include "remap-probe.h"
#include "rss-probe.h"
#include "tsc-probe.h"
#include "zero-probe.h"
#include "stack-probe.h"
#include "notice-probe.h"

/* --- the entry ------------------------------------------------------------------------------ */
#include "acct-probe.h"
#include "rp3b-probe.h"
#include "clock-probe.h"
#include "fkey-probe.h"
#include "readoff-probe.h"
#include "fcount-probe.h"
#include "fwake-probe.h"
#include "worder-probe.h"
#include "memcall-probe.h"
__attribute__((used)) static void smp_main(U *sp) {
    /* the zeroing check: each image's bss read before anything here writes it (zero-probe.h) */
    if ((int)sp[0] > 1 && same(((char **)(sp + 1))[1], "zerocheck-child")) zc_child(sp); /* the exec'd image: exit 5 */
    if ((int)sp[0] > 1 && same(((char **)(sp + 1))[1], "zerocheck")) zc_load_bss(); /* pid 1, the kernel's load */
    __asm__ volatile("" ::: "memory"); /* no store below moved above those reads */
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
    envp = argv + argc + 1;
    stack_top = stack_top_of(envp); /* px203: STACK-SMP-ONCE's reach */
    const char *mode = argc > 1 ? argv[1] : "rows";
    struct ln l;
    if (same(mode, "memsame")) { row_memsame(); exit_group(0); } /* MEM-SAME's answers alone, on Linux too */
    if (same(mode, "fcount-child")) exit_group(0); /* FUTEX-COUNT's exec'd program */
    if (same(mode, "execwait-child")) { /* amendment 12: MEM-EXEC-WAIT's exec'd program */
        l.n = 0; ls(&l, "SMP-MEM execwait child pid "); lsd(&l, getpid()); le(&l);
        exit_group(9);
    }
    if (same(mode, "restart-child")) { /* stage 3a.3: MEM-RESTART's exec'd program */
        l.n = 0; ls(&l, "SMP-MEM restart child pid "); lsd(&l, getpid()); le(&l);
        exit_group(9);
    }
    if (same(mode, "remap-image")) exit_group(7);
    if (same(mode, "rsscheck-child")) rss_child(); /* MEM-RSS-CHECK's exec'd image: exit 5 */
    if (same(mode, "noop")) exit_group(0); /* pax#631: MEM-VFORK-EXEC's exec'd program */
    if (same(mode, "exitoff-image")) exit_group(7); /* pax#734: MEM-EXIT-RACE's exec'd program */
    if (same(mode, "clock-forked")) cl_forked_child(); /* CLOCK-FAST-FORKED's exec'd program: exit 0 */
    if (same(mode, "exec-child") || same(mode, "exec-kill-child")) {
        l.n = 0; ls(&l, "SMP-EXIT exec-child pid "); lsd(&l, getpid()); le(&l);
        if (same(mode, "exec-kill-child")) for (;;) sc(NR_KILL, getpid(), SIGKILL, 0);
        exit_group(9);
    }
    G = shared_page();
    l.n = 0; ls(&l, "SMP-PROBE start mode "); ls(&l, mode); ls(&l, " pid "); lsd(&l, getpid()); le(&l);
    calibrate_tsc();
    calibrate_work();
    l.n = 0; ls(&l, "SMP-PROBE tsc-hz "); ld(&l, tsc_hz); ls(&l, " loops-per-ms "); ld(&l, loops_per_ms); le(&l);
    census("start");
    held_dump("start");
    struct snap z;
    take(&z);
    started_cpus = z.started > 0 ? z.started : 1;
    if (same(mode, "stress")) {
        U secs = 0;
        for (const char *s = argc > 2 ? argv[2] : "20"; *s >= '0' && *s <= '9'; s++) secs = secs * 10 + (U)(*s - '0');
        stress(secs ? secs : 20);
    } else if (same(mode, "spin")) {
        spin();
    } else if (same(mode, "panicbusy")) {
        /* amendment 15 (MEM-PANIC-STOP): the busy round under `pax.slowcall pax.panicbusy`: A busy under the kernel lock
           with interrupts off, B's munmap off it waiting on A, and the test kernel's op 3 to a third processor before
           A's call ends, whose panic's STOP must stop B inside that wait. The kernel's TSC rate is measured over CPU 0's
           first second, so the round waits that out first. A probe that comes back says so and ends the boot. */
        M = shared_page();
        nap(1500000000);
        mem_busy();
        say("SMP-MEM panicbusy: the busy round came back: no panic");
        end("halt");
    } else if (same(mode, "pickdeaf")) {
        /* pax#767 (MEM-PICK-ANSWER): one private anonymous RW mmap of argv[2] bytes (decimal), whose placement search
           must answer a shootdown from another processor while it walks (the test kernel's `pax.pickshoot=MS` asks one
           MS ms into the call). The kernel's TSC rate is measured over CPU 0's first second, so the call waits that out
           first. A size no memory backs ends -ENOMEM once the walk is done; a panic ends the boot first. */
        U size = 0;
        for (const char *s = argc > 2 ? argv[2] : "0"; *s >= '0' && *s <= '9'; s++) size = size * 10 + (U)(*s - '0');
        nap(1500000000);
        l.n = 0; ls(&l, "SMP-PICKDEAF begin size "); ld(&l, size); le(&l); /* the reader's window opens here: the forcing word's line must follow it */
        U t0 = rdtsc();
        L r = (L)map(size, PROT_RW, MAP_PRIVATE_ANON);
        U t1 = rdtsc();
        l.n = 0; ls(&l, "SMP-PICKDEAF size "); ld(&l, size); ls(&l, " mmap-us "); ld(&l, us_of(t1 - t0)); ls(&l, " ret "); lsd(&l, r); le(&l);
        end("halt");
    } else if (same(mode, "placework") || same(mode, "pickwork")) {
        /* pax#767 (part 2), MEM-PLACE-WORK and MEM-PICK-WORK: the sizes of argv[2..] (decimal bytes, page multiples), one
           PROT_NONE private anonymous range each (no frame is taken: the call is the placement search and one reservation).
           pickwork: the kernel picks the address (`pick`). placework: a free range just below the cursor, first
           MAP_FIXED_NOREPLACE, then plain MAP_FIXED over the same range (the fixed walk). The test kernel's
           `pax.pickwork` says each call's loop turns; the rows read only the lines between the begin line and the end line. */
        int fixed = same(mode, "placework");
        nap(1500000000);
        l.n = 0; ls(&l, fixed ? "SMP-PLACEWORK begin" : "SMP-PICKWORK begin"); le(&l);
        for (int k = 2; k < argc; k++) {
            U size = 0;
            for (const char *q = argv[k]; *q >= '0' && *q <= '9'; q++) size = size * 10 + (U)(*q - '0');
            L r1, r2 = 0;
            if (fixed) {
                U c = (U)map(4096, PROT_NONE, MAP_PRIVATE_ANON); /* learns the cursor: the next map lies below it */
                U at = c - 4096 - size;
                r1 = sc6(NR_MMAP, (L)at, (L)size, PROT_NONE, MAP_PRIVATE_ANON | MAP_FIXED_NOREPLACE, -1, 0);
                r2 = sc6(NR_MMAP, (L)at, (L)size, PROT_NONE, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0);
                sc(NR_MUNMAP, (L)at, (L)size, 0);
                l.n = 0; ls(&l, "SMP-PLACEWORK size "); ld(&l, size); ls(&l, " at "); ld(&l, at); ls(&l, " noreplace "); lsd(&l, r1);
                ls(&l, " fixed "); lsd(&l, r2); le(&l);
            } else {
                r1 = (L)map(size, PROT_NONE, MAP_PRIVATE_ANON);
                if (r1 > 0) sc(NR_MUNMAP, r1, (L)size, 0);
                l.n = 0; ls(&l, "SMP-PICKWORK size "); ld(&l, size); ls(&l, " ret "); lsd(&l, r1); le(&l);
            }
        }
        l.n = 0; ls(&l, fixed ? "SMP-PLACEWORK end" : "SMP-PICKWORK end"); le(&l);
        end("halt");
    } else if (same(mode, "pickclash")) {
        /* Eight real leaf pages below the cursor. A gap of size/2 + PAGE puts just one
           obstruction in each candidate; the highest free run ends at the last page. */
        U size = 0;
        for (const char *q = argc > 2 ? argv[2] : "0"; *q >= '0' && *q <= '9'; q++) size = size * 10 + (U)(*q - '0');
        nap(1500000000);
        L cursor = (L)map(4096, PROT_NONE, MAP_PRIVATE_ANON);
        U step = size / 2 + 4096, installed = 0;
        if (cursor > 0 && (U)cursor > 8 * step + size) {
            for (U i = 1; i <= 8; i++) {
                L at = cursor - (L)(i * step);
                L r = sc6(NR_MMAP, at, 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED_NOREPLACE, -1, 0);
                if (r == at) installed++;
            }
        }
        l.n = 0; ls(&l, "SMP-PICKCLASH begin size "); ld(&l, size); ls(&l, " cursor "); lsd(&l, cursor);
        ls(&l, " installed "); ld(&l, installed); le(&l);
        L ret = (L)map(size, PROT_NONE, MAP_PRIVATE_ANON);
        l.n = 0; ls(&l, "SMP-PICKCLASH end ret "); lsd(&l, ret); le(&l);
        end("halt");
    } else if (same(mode, "picksame")) {
        /* pax#767 (part 2), MEM-PICK-SAME: argv[2] steps (decimal) of a fixed pseudo-random mix of placements and unmaps for
           each seed of argv[3..]: private PROT_NONE, MAP_NORESERVE and RW maps, MAP_FIXED and MAP_FIXED_NOREPLACE inside
           and below maps the probe holds, shared anonymous maps (records), munmap of whole and part, mremap that may move.
           Every placement is made twice over in the test kernel (`pax.picksame`: the old page walk answers first and the two
           are compared); the kernel's running `picksame calls C mismatches M` lines between each seed's begin and end lines are
           the rows' reading. A fixed map stays inside a map the probe holds, so it never lands on the probe's own stacks. */
        U steps = 0;
        for (const char *q = argc > 2 ? argv[2] : "0"; *q >= '0' && *q <= '9'; q++) steps = steps * 10 + (U)(*q - '0');
        nap(1500000000);
        enum { LIVE = 48 };
        for (int k = 3; k < argc; k++) {
            U seed = 0;
            for (const char *q = argv[k]; *q >= '0' && *q <= '9'; q++) seed = seed * 10 + (U)(*q - '0');
            U x = seed * 2654435761ul + 88172645463325252ul;
            U la[LIVE], ln[LIVE];
            for (int i = 0; i < LIVE; i++) la[i] = ln[i] = 0;
            l.n = 0; ls(&l, "SMP-PICKFUZZ seed "); ld(&l, seed); ls(&l, " begin steps "); ld(&l, steps); le(&l);
            /* First force a clash with an untouched, non-present lazy reservation below the cursor.
               A search that ignores lazy slots will return its address. Nothing here touches it. */
            L cursor = (L)map(4096, PROT_NONE, MAP_PRIVATE_ANON);
            L at = cursor > 8192 ? cursor - 4096 : 0;
            L lazy = at ? sc6(NR_MMAP, at, 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED_NOREPLACE | MAP_NORESERVE, -1, 0) : 0;
            L chosen = (L)map(4096, PROT_NONE, MAP_PRIVATE_ANON);
            l.n = 0; ls(&l, "SMP-PICKFUZZ seed "); ld(&l, seed); ls(&l, " lazy at "); lsd(&l, at);
            ls(&l, " installed "); lsd(&l, lazy); ls(&l, " picked "); lsd(&l, chosen); le(&l);
            if (chosen > 0) sc(NR_MUNMAP, chosen, 4096, 0);
            if (lazy == at && at > 0 && chosen != at) sc(NR_MUNMAP, at, 4096, 0);
            if (cursor > 0) sc(NR_MUNMAP, cursor, 4096, 0);
            for (U st = 0; st < steps; st++) {
                x ^= x << 13; x ^= x >> 7; x ^= x << 17;
                U op = (x >> 8) % 12, pages = 1 + ((x >> 20) % 12), slot = (x >> 32) % LIVE;
                if (op < 4 || la[slot] == 0) { /* a new map */
                    if (la[slot]) { sc(NR_MUNMAP, (L)la[slot], (L)ln[slot], 0); la[slot] = 0; }
                    L prot = op % 3 == 0 ? 0 : PROT_RW, fl = MAP_PRIVATE_ANON;
                    if (op == 2) fl |= MAP_NORESERVE;
                    if (op == 3) fl = MAP_SHARED_ANON;
                    L r = (L)map(pages * 4096, prot, fl);
                    if (r > 0) { la[slot] = (U)r; ln[slot] = pages * 4096; }
                } else if (op < 6) { /* MAP_FIXED inside a held map, then a hole beside it */
                    U off = ((x >> 40) % (ln[slot] / 4096)) * 4096;
                    U len = 4096 * (1 + (x >> 52) % 3);
                    if (off + len > ln[slot]) off = 0, len = ln[slot] < len ? ln[slot] : len;
                    sc6(NR_MMAP, (L)(la[slot] + off), (L)len, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0);
                } else if (op == 6) { /* NOREPLACE: over a held map (EEXIST), or into the free space below it */
                    U at = (x >> 40) & 1 ? la[slot] : la[slot] - 4096 * (1 + (x >> 44) % 64);
                    sc6(NR_MMAP, (L)at, (L)(pages * 4096), PROT_NONE, MAP_PRIVATE_ANON | MAP_FIXED_NOREPLACE, -1, 0);
                } else if (op == 7) { /* a hole: unmap the middle page(s) of a held map */
                    if (ln[slot] >= 3 * 4096) sc(NR_MUNMAP, (L)(la[slot] + 4096), (L)(ln[slot] - 2 * 4096), 0);
                } else if (op == 8) { /* unmap a whole map */
                    sc(NR_MUNMAP, (L)la[slot], (L)ln[slot], 0); la[slot] = 0;
                } else if (op == 9) { /* mremap, may move */
                    L r = sc6(NR_MREMAP, (L)la[slot], (L)ln[slot], (L)(ln[slot] + 4096 * pages), 1, 0, 0);
                    if (r > 0) { la[slot] = (U)r; ln[slot] += 4096 * pages; }
                    else if (r < 0) { la[slot] = 0; }
                } else { /* MAP_FIXED just below a held map: a new neighbour */
                    sc6(NR_MMAP, (L)(la[slot] - 4096 * (1 + (x >> 40) % 8) - 8192), (L)(pages * 4096), PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0);
                }
            }
            l.n = 0; ls(&l, "SMP-PICKFUZZ seed "); ld(&l, seed); ls(&l, " end"); le(&l);
        }
        end("halt");
    } else if (same(mode, "end")) {
        if (argc > 3 && same(argv[3], "klock")) klock_dump("SMP-KLOCKFILE begin", "SMP-KLOCKFILE end");
        end(argc > 2 ? argv[2] : "halt");
    } else if (same(mode, "rsscheck")) {
        row_rsscheck(); /* MEM-RSS-CHECK: every path that changes a space's present pages, under a test kernel's check */
    } else if (same(mode, "zerocheck")) {
        row_zerocheck(); /* the ZERO-* rows: every page a process is handed read at its first read, under a test kernel's fill */
    } else if (same(mode, "tscwait")) {
        row_tscwait(); /* TSC-AFTER, TSC-AFTER-FALLBACK: relative waits at every phase of the tick, reckoned both ways */
    } else {
        row_active();
        if (same(mode, "cap")) {
            row_run((int)started_cpus, 1);
            G = shared_page();
            row_dead();
        } else if (same(mode, "one")) {
            row_refuse();
            row_futex();
            row_fkey(); /* what names a private futex */
            row_retfast();
            row_retmask();
            row_fcount(); /* the count of its waiters */
            row_memcall(); /* a memory call's second take of the kernel lock, and what each call answers */
            row_memsame();
            row_memsame_owed();
            row_memtime(); /* a memory call's system time, by both ways out */
        } else if (same(mode, "trace")) {
            G = shared_page();
            row_trace_exit(10);
            G = shared_page();
            row_trace_int(9);
            G = shared_page();
            row_stop_write(24);
            G = shared_page();
            row_stop_bound();
        } else if (same(mode, "leave")) {
            G = shared_page();
            row_leave();
        } else if (same(mode, "exitnotice")) {
            row_exitnotice(); /* pax#1112 */
            row_exittold();
            row_exitprompt();
        } else if (same(mode, "share")) {
            row_share();
        } else if (same(mode, "wake")) {
            row_wake(); /* pax#852 */
        } else if (same(mode, "stackgive")) {
            row_stackgive(); /* pax#1109 */
        } else if (same(mode, "acct")) {
            row_acct(); /* px259 (Car 3a): the deferred charge */
        } else if (same(mode, "rp3b")) {
            row_worder(); /* the orders the wake answer rests on, forced */
            row_rp3b(); /* px259 (Car 3b): the return permit */
            row_memback(); /* a memory call's end, with a signal raised inside it */
        } else if (same(mode, "readoff")) {
            row_readoff(0); /* a read with no kernel lock held, against what could pull its file away */
        } else if (same(mode, "readfast")) {
            row_readoff(1); /* the kernel's own such read, on a disk volume */
        } else if (same(mode, "ledger")) {
            G = shared_page();
            row_ledger();
        } else if (same(mode, "stopplain")) {
            row_stop_kind(0); /* pax#616 */
        } else if (same(mode, "stoplate")) {
            row_stop_kind(1); /* pax#616 */
        } else if (same(mode, "memory")) {
            row_memory(); /* ends with the end (reboot(2) halt) */
        } else if (same(mode, "owncall")) {
            row_owncall();
        } else if (same(mode, "remap")) {
            nap(1500000000); /* let the ledger calibrate its TSC */
            row_remap(argc > 2 && same(argv[2], "kvm") ? 16777216ul : 262144ul);
        } else if (same(mode, "futexoff")) {
            row_futexoff();
            row_fkey(); /* what names a private futex */
            row_fcount(); /* the count of its waiters */
        } else if (same(mode, "exitoff")) {
            row_exitoff(); /* pax#734 */
        } else if (same(mode, "execspace")) {
            row_execspace();
        } else if (same(mode, "vforkexec")) {
            row_vforkexec(); /* pax#631 */
        } else if (same(mode, "clock")) {
            row_clock(); /* the clock answer before the kernel lock */
            row_fwake((U)started_cpus); /* and the wake answer */
        } else if (same(mode, "sigprompt")) {
            G = shared_page();
            row_sigprompt(); /* SIG-PROMPT: the return's fast way misses no signal */
        } else if (same(mode, "rows")) {
            row_run((int)started_cpus, 3);
            G = shared_page();
            row_tlb(5);
            G = shared_page();
            row_signal(9);
            G = shared_page();
            row_exit();
            G = shared_page();
            row_wait();
        }
        census("end");
    }
    held_dump("end");
    say("SMP-PROBE done");
    exit_group(0);
}
__asm__(".text\n.globl _start\n.type _start, @function\n_start:\n\txor %ebp, %ebp\n\tmov %rsp, %rdi\n\tand $-16, %rsp\n\tcall smp_main\n\tud2\n");
