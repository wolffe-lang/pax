/* tables.c — what a program's `munmap` leaves behind (pax#1131): one static glibc program that prints what it sees, run
   unmodified as the first program on Linux and on PAX (tests/mpx3-maps), the two outputs compared byte for byte.

     tables          every row, in order

   A page table is one 4 KiB page for each 2 MiB of addresses, and the directories above it one for each 1 GiB and each
   512 GiB. The rows map and unmap in the ways programs do, many times over, and read the program's page tables before
   and after (`VmPTE` in /proc/self/status). What is mapped at the end of a row is what was mapped at its start, so the
   tables must be back too, but for SPARE pages: a kernel may keep one table at each level for the next mapping.
     churn:     map, write and unmap 2 MiB
     buffers:   eight buffers of 1.9 MiB, the oldest given back each time (what a desktop does)
     held:      a page that stays beside each mapping that goes; the pages go last, every other one first
     stack:     8 MiB backed on touch with a guard, three pages touched (a thread's stack)
     reserve:   64 MiB reserved, a part of it opened (a thread's heap)
     shared:    shared memory and a file, touched and given back
     moved:     a mapping that must move to grow, then shrinks
     emptied:   mapped memory replaced by a reservation, which then goes
     stepped:   a mapping that has to step over another in its way
     refused:   a mapping larger than the machine's memory
     grown:     a mapping that is to grow by a TiB: where it is, with the room above it free, and by a move
     half:      128 pages, 2 MiB apart, that are to move when memory is left for some of the tables they need and not for
                all; the line `~half` says what the last try answered, for a machine with more memory just moves them
   and two of the addresses themselves:
     addresses: a TiB of addresses taken and given back 300 times, twice as much as a program has; a page that stays keeps
                its bytes and is never handed out again
     threads:   one thread maps and unmaps, one keeps and checks its bytes beside it, one has the kernel write the time
                into pages that come and go; and a page touched by all is gone for all when `munmap` returns
   and what giving back costs the other processors:
     asked:     beside three busy threads, a range with one page is given back with one request to each processor that runs
                them, and a range whose page has gone before, with a table alone, with one too: not two, and not none. Read
                from /proc/pax-cpus; Linux has no such file, and with fewer than four processors nothing is asked
   `tables time` prints what mapping and unmapping cost, in cycles, and no verdict.
   A row prints its verdict; figures stand only on a line that is wrong, so a right run is the same on both kernels. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <setjmp.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#define P 4096UL
#define M (1UL << 20)
#define ROUNDS 200
#define SPARE 12 /* KiB: one table at each of the three levels */
#define RW (PROT_READ | PROT_WRITE)
#define ANON (MAP_PRIVATE | MAP_ANONYMOUS)

static int wrong;

static void say(const char *fmt, ...) {
    char b[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(b, sizeof b, fmt, ap);
    va_end(ap);
    for (int o = 0; o < n;) {
        ssize_t w = write(1, b + o, n - o);
        if (w <= 0) break;
        o += w;
    }
}

/* This program's page tables, in KiB; -1 when the kernel does not say. */
static long tables(void) {
    char b[8192], *at;
    int fd = open("/proc/self/status", O_RDONLY);
    if (fd < 0) return -1;
    size_t n = 0;
    ssize_t k;
    while (n < sizeof b - 1 && (k = read(fd, b + n, sizeof b - 1 - n)) > 0) n += k;
    close(fd);
    b[n] = 0;
    at = strstr(b, "VmPTE:");
    return at ? atol(at + 6) : -1;
}

static char *map(unsigned long n, int prot, int flags) {
    char *p = mmap(0, n, prot, flags, -1, 0);
    if (p == MAP_FAILED) {
        say("mmap of %lu bytes: errno %d\n", n, errno);
        exit(1);
    }
    return p;
}

/* A new mapping reads zero and holds what is written: the first and last word of every page. */
static int bad_bytes;
static void use(char *p, unsigned long n) {
    for (unsigned long i = 0; i < n; i += P) {
        unsigned long *a = (unsigned long *)(p + i), *z = (unsigned long *)(p + i + P - 8);
        if (*a || *z) bad_bytes++;
        *a = *z = (unsigned long)a;
    }
}

static void gone(char *p, unsigned long n) {
    if (munmap(p, n)) {
        say("munmap of %lu bytes: errno %d\n", n, errno);
        exit(1);
    }
}

static void churn(void) {
    for (int i = 0; i < ROUNDS; i++) {
        char *p = map(2 * M, RW, ANON);
        use(p, 2 * M);
        gone(p, 2 * M);
    }
}

static void buffers(void) {
    enum { N = 8 };
    char *b[N] = {0};
    unsigned long n = 1900 * 1024;
    for (int i = 0; i < ROUNDS; i++) {
        if (b[i % N]) gone(b[i % N], n);
        b[i % N] = map(n, RW, ANON);
        use(b[i % N], n);
    }
    for (int i = 0; i < N; i++) gone(b[i], n);
}

static void held(void) {
    static char *one[ROUNDS];
    for (int i = 0; i < ROUNDS; i++) {
        char *p = map(2 * M, RW, ANON);
        one[i] = map(P, RW, ANON);
        use(one[i], P);
        gone(p, 2 * M);
    }
    for (int k = 0; k < 2; k++)
        for (int i = k; i < ROUNDS; i += 2) {
            if (*(unsigned long *)one[i] != (unsigned long)one[i]) bad_bytes++;
            gone(one[i], P);
        }
}

static void stack(void) {
    for (int i = 0; i < ROUNDS; i++) {
        char *p = map(8 * M, RW, ANON | MAP_NORESERVE);
        mprotect(p, 64 * 1024, PROT_NONE);
        use(p + 8 * M - P, P);
        use(p + 5 * M, P);
        use(p + 1 * M, P);
        gone(p, 8 * M);
    }
}

static void reserve(void) {
    for (int i = 0; i < ROUNDS; i++) {
        char *p = map(64 * M, PROT_NONE, ANON | MAP_NORESERVE);
        mprotect(p + 32 * M, 132 * 1024, RW);
        use(p + 32 * M, 132 * 1024);
        gone(p, 64 * M);
    }
}

static void shared(void) {
    int fd = open("/t/tables", O_RDWR | O_CREAT | O_TRUNC, 0600);
    if (fd < 0 || ftruncate(fd, 2 * M)) {
        say("the file: errno %d\n", errno);
        exit(1);
    }
    for (int i = 0; i < ROUNDS; i++) {
        char *p = map(2 * M, RW, MAP_SHARED | MAP_ANONYMOUS);
        use(p, P);
        char *f = mmap(0, 2 * M, RW, MAP_SHARED, fd, 0);
        if (f == MAP_FAILED) {
            say("mmap of the file: errno %d\n", errno);
            exit(1);
        }
        if (*(int *)f != i) bad_bytes++;
        *(int *)f = i + 1;
        gone(p, 2 * M);
        gone(f, 2 * M);
    }
    close(fd);
    unlink("/t/tables");
}

static void moved(void) {
    unsigned long n = 4 * M; /* a table of its own at least, which goes with nothing but the move */
    for (int i = 0; i < ROUNDS; i++) {
        char *wall = map(M, PROT_NONE, ANON); /* the next mapping lies below it, or it is moved for want of room */
        char *p = map(n, RW, ANON);
        use(p, n);
        char *q = mremap(p, n, n + 2 * M, MREMAP_MAYMOVE);
        if (q == MAP_FAILED) {
            say("mremap: errno %d\n", errno);
            exit(1);
        }
        for (unsigned long k = 0; k < n; k += P)
            if (*(unsigned long *)(q + k) != (unsigned long)(p + k)) bad_bytes++;
        use(q + n, 2 * M);
        q = mremap(q, n + 2 * M, P, 0);
        gone(q, P);
        gone(wall, M);
    }
}

static void emptied(void) {
    for (int i = 0; i < ROUNDS; i++) {
        char *p = map(2 * M, RW, ANON);
        use(p, P);
        if (mmap(p, 2 * M, PROT_NONE, ANON | MAP_NORESERVE | MAP_FIXED, -1, 0) != p) bad_bytes++;
        gone(p, 2 * M);
    }
}

static void stepped(void) {
    for (int i = 0; i < ROUNDS; i++) {
        char *p = map(P, RW, ANON);
        use(p, P);
        char *in_way = (char *)(((unsigned long)p & ~(2 * M - 1)) - 3 * M);
        char *w = mmap(in_way, P, RW, ANON | MAP_FIXED_NOREPLACE, -1, 0);
        if (w != MAP_FAILED && w != in_way) gone(w, P), w = MAP_FAILED;
        gone(p, P); /* its table may be kept for the next mapping, which goes elsewhere */
        char *q = map(4 * M, RW, ANON | MAP_NORESERVE);
        use(q, P);
        gone(q, 4 * M);
        if (w != MAP_FAILED) gone(w, P);
    }
}

static void refused(void) {
    for (int i = 0; i < 2; i++) {
        char *p = mmap(0, 1UL << 40, RW, ANON, -1, 0);
        if (p != MAP_FAILED) gone(p, 1UL << 40);
    }
}

/* The word that `use` left in page `p` when the page was at `was`. */
static void still(char *p, char *was) {
    if (*(unsigned long *)p != (unsigned long)was || *(unsigned long *)(p + P - 8) != (unsigned long)was) bad_bytes++;
}

static void grown(void) {
    for (int i = 0; i < 4; i++) {
        char *over = map(i % 2 ? P : 1UL << 41, PROT_NONE, ANON | MAP_NORESERVE);
        char *p = map(M, RW, ANON);
        use(p, M);
        if (i % 2 == 0) gone(over, 1UL << 41); /* the room above it is free; else a page is in its way */
        char *q = mremap(p, M, 1UL << 40, MREMAP_MAYMOVE);
        int moved = q != MAP_FAILED;
        if (!moved) q = p;
        for (unsigned long k = 0; k < M; k += P) still(q + k, p + k);
        gone(q, moved ? 1UL << 40 : M);
        if (i % 2) gone(over, P);
    }
}

static long half_said;
static void half(void) {
    enum { BIG = 2048, SMALL = 4096, BACK = 40 };
    static char *big[BIG], *small[SMALL];
    unsigned long n = 256 * M;
    for (int i = 0; i < 3; i++) {
        char *wall = map(P, PROT_NONE, ANON);
        char *p = map(n, RW, ANON | MAP_NORESERVE);
        for (unsigned long k = 0; k < n; k += 2 * M) use(p + k, P);
        int b = 0, s = 0;
        while (b < BIG && (big[b] = mmap(0, M, RW, ANON, -1, 0)) != MAP_FAILED) b++;
        while (s < SMALL && (small[s] = mmap(0, P, RW, ANON, -1, 0)) != MAP_FAILED) s++;
        for (int k = 0; k < BACK && s > 0; k++) gone(small[--s], P);
        char *q = mremap(p, n, n + P, MREMAP_MAYMOVE);
        half_said = q == MAP_FAILED ? -errno : 0;
        int moved = q != MAP_FAILED;
        while (s > 0) gone(small[--s], P);
        while (b > 0) gone(big[--b], M);
        if (!moved) q = p;
        for (unsigned long k = 0; k < n; k += 2 * M) still(q + k, p + k);
        gone(q, moved ? n + P : n);
        gone(wall, P);
    }
}

static void row(const char *name, void (*f)(void)) {
    bad_bytes = 0;
    f(); /* once first: what a program makes once is made */
    long was = tables();
    f();
    long now = tables();
    int ok = was > 0 && now > 0 && now - was <= SPARE && !bad_bytes;
    if (ok) say("%s: the page tables are back\n", name);
    else say("%s: WRONG: page tables %ld KiB, then %ld KiB; %d wrong words\n", name, was, now, bad_bytes);
    wrong += !ok;
}

static void addresses(void) {
    unsigned long n = 1UL << 40;
    char *stay = map(P, RW, ANON);
    use(stay, P);
    int i, over = 0;
    for (i = 0; i < 300; i++) {
        char *p = mmap(0, n, PROT_NONE, ANON | MAP_NORESERVE, -1, 0);
        if (p == MAP_FAILED) break;
        over += stay + P > p && stay < p + n;
        gone(p, n);
    }
    int kept = *(unsigned long *)stay == (unsigned long)stay;
    gone(stay, P);
    if (i == 300 && !over && kept) say("addresses: 300 times a TiB\n");
    else say("addresses: WRONG: refused after %d times (errno %d); %d over the page that stays; its bytes %s\n", i, errno, over, kept ? "kept" : "lost"), wrong++;
}

static _Atomic int stop, lost, odd, asked, answer;
static char *_Atomic target;
static _Thread_local sigjmp_buf back;
static pthread_mutex_t places = PTHREAD_MUTEX_INITIALIZER; /* who maps now: an address given back may be handed out at once */

static void on_fault(int s) {
    (void)s;
    siglongjmp(back, 1);
}

static void *keeper(void *u) { /* its own bytes, in the tables the others' mappings share */
    (void)u;
    while (!stop) {
        pthread_mutex_lock(&places);
        char *p = mmap(0, 16 * P, RW, ANON, -1, 0);
        pthread_mutex_unlock(&places);
        if (p == MAP_FAILED) { odd++; break; }
        for (unsigned long i = 0; i < 16 * P; i += P) *(unsigned long *)(p + i) = (unsigned long)(p + i);
        for (int k = 0; k < 20; k++)
            for (unsigned long i = 0; i < 16 * P; i += P)
                if (*(volatile unsigned long *)(p + i) != (unsigned long)(p + i)) lost++;
        munmap(p, 16 * P);
    }
    return 0;
}

static void *writer(void *u) { /* the kernel writes the time into pages that come and go */
    (void)u;
    while (!stop) {
        char *t = target;
        if (t && syscall(SYS_clock_gettime, CLOCK_MONOTONIC, t + 128) && errno != EFAULT) odd++;
    }
    return 0;
}

static int there(char *p) {
    if (sigsetjmp(back, 1)) return 0;
    (void)*(volatile char *)p;
    return 1;
}

static void *reader(void *u) { /* touches the page before, while and after it goes, and says when asked whether it is there */
    (void)u;
    for (int said = 0; !stop;) {
        int now = asked;
        char *t = target;
        if (!t) continue;
        int is = there(t);
        if (now != said) answer = is ? -now : now, said = now;
    }
    return 0;
}

static void threads(void) {
    pthread_t id[3];
    void *(*f[3])(void *) = {keeper, writer, reader};
    signal(SIGSEGV, on_fault);
    int stale = 0;
    for (int i = 0; i < 3; i++) pthread_create(&id[i], 0, f[i], 0);
    for (int i = 0; i < 2 * ROUNDS; i++) {
        char *p = map(2 * M, RW, ANON | MAP_NORESERVE);
        *(unsigned long *)p = 1;
        target = p;
        for (volatile int k = 0; k < 2000; k++) {}
        pthread_mutex_lock(&places);
        gone(p, 2 * M);
        stale += there(p);
        asked = i + 1;
        while (answer != i + 1 && answer != -(i + 1)) sched_yield();
        stale += answer < 0;
        pthread_mutex_unlock(&places);
        target = 0;
    }
    stop = 1;
    for (int i = 0; i < 3; i++) pthread_join(id[i], 0);
    signal(SIGSEGV, SIG_DFL);
    if (!stale && !lost && !odd) say("threads: no byte lost, and no page there after its munmap\n");
    else say("threads: WRONG: %d pages still there, %d words lost, %d odd answers\n", stale, (int)lost, (int)odd), wrong++;
}

static int up(const void *a, const void *b) {
    unsigned long x = *(const unsigned long *)a, y = *(const unsigned long *)b;
    return (x > y) - (x < y);
}

static void cost(const char *beside, unsigned long n, int flags) {
    static unsigned long in[2000], out[2000];
    for (int i = 0; i < 2000; i++) {
        unsigned long a = __builtin_ia32_rdtsc();
        char *p = map(n, RW, ANON | flags);
        unsigned long b = __builtin_ia32_rdtsc();
        *(volatile char *)p = 1;
        unsigned long c = __builtin_ia32_rdtsc();
        gone(p, n);
        in[i] = b - a;
        out[i] = __builtin_ia32_rdtsc() - c;
    }
    unsigned long early = 0, late = 0;
    for (int i = 0; i < 200; i++) early += out[i], late += out[1800 + i];
    qsort(in, 2000, sizeof *in, up);
    qsort(out, 2000, sizeof *out, up);
    say("cost %s %lu KiB%s: map %lu, unmap %lu cycles in the middle; unmap at first %lu, at last %lu\n", beside, n / 1024,
        flags ? " on touch" : "", in[1000], out[1000], early / 200, late / 200);
}

static void *spinner(void *u) {
    (void)u;
    while (!stop) {}
    return 0;
}

/* How many requests the processors have answered (` tlb N ` on each one's line), and in *cpus how many run threads. */
static long answered(int *cpus) {
    static char b[65536];
    int fd = open("/proc/pax-cpus", O_RDONLY);
    *cpus = 0;
    if (fd < 0) return 0;
    size_t n = 0;
    ssize_t k;
    while (n < sizeof b - 1 && (k = read(fd, b + n, sizeof b - 1 - n)) > 0) n += k;
    close(fd);
    b[n] = 0;
    long sum = 0;
    for (char *at = b; (at = strstr(at, " tlb ")); at += 5) sum += atol(at + 5), ++*cpus;
    return sum;
}

static void requests(void) {
    pthread_t id[3];
    int cpus;
    long was[3];
    stop = 0;
    for (int i = 0; i < 3; i++) pthread_create(&id[i], 0, spinner, 0);
    usleep(100000);
    for (int alone = 0; alone < 2; alone++) {
        was[alone] = answered(&cpus);
        for (int i = 0; i < ROUNDS; i++) {
            char *p = map(8 * M, RW, ANON | MAP_NORESERVE);
            p[4 * M] = 1;
            if (alone) madvise(p + 4 * M, P, MADV_DONTNEED); /* its own request */
            gone(p, 8 * M);
        }
    }
    was[2] = answered(&cpus);
    stop = 1;
    for (int i = 0; i < 3; i++) pthread_join(id[i], 0);
    /* in hundredths of a request for each processor and round; a thread may be off its processor now and then */
    long one = (was[1] - was[0]) * 100 / (3 * ROUNDS), two = (was[2] - was[1]) * 100 / (3 * ROUNDS);
    if (cpus >= 4 && (one < 50 || one > 125 || two < 150 || two > 225)) {
        wrong++;
        say("asked: %ld.%02ld requests for a range with a page, %ld.%02ld for a page and then its table\n", one / 100, one % 100, two / 100, two % 100);
        return;
    }
    say("asked: one request for a range, and one for a table alone\n");
}

static int times(void) {
    pthread_t id[3];
    for (int k = 0; k < 2; k++) {
        const char *beside = k ? "beside 3 threads" : "alone";
        for (int i = 0; k && i < 3; i++) pthread_create(&id[i], 0, spinner, 0);
        cost(beside, P, 0);
        cost(beside, M, 0);
        cost(beside, 8 * M, MAP_NORESERVE);
    }
    stop = 1;
    for (int i = 0; i < 3; i++) pthread_join(id[i], 0);
    say("cost: done\n");
    return 0;
}

int main(int argc, char **argv) {
    if (argc > 1 && !strcmp(argv[1], "time")) return times();
    row("churn", churn);
    row("buffers", buffers);
    row("held", held);
    row("stack", stack);
    row("reserve", reserve);
    row("shared", shared);
    row("moved", moved);
    row("emptied", emptied);
    row("stepped", stepped);
    row("refused", refused);
    row("grown", grown);
    row("half", half);
    say("~half: %ld\n", half_said);
    addresses();
    threads();
    requests();
    say("tables: done\n");
    return wrong != 0;
}
