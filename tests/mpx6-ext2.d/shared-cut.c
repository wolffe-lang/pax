/* tests/mpx6-ext2's E13 (pax#912): pid 1 of a boot whose disk the host cuts
 * by power at a flusher wake-up. It reads its mode from MODEFILE, checks that
 * FILE holds pattern A, syncs, does the mode's writes, prints
 * SHARED-CUT-READY and then sleeps until the power is cut.
 *
 *   shared-cut MODEFILE FILE
 *
 * After the sync it sleeps CLEAN_S seconds, so that at least one whole
 * flusher wake-up falls between the sync and its writes: the host checks
 * that the volume was clean there (no turn, nothing written), then it prints
 * SHARED-CUT-WRITING and writes.
 *
 * FILE is PAGES pages (its size says how many), page k filled with A(k).
 * B(k) and C(k) are later patterns; the three never meet on one page.
 *
 *   mapped        map FILE shared and writable, write B, keep the mapping
 *   unmapped      as mapped, then munmap and close
 *   again         as mapped, msync(MS_SYNC), then a second thread writes C
 *   write         pwrite B (no mapping)
 *   quiet         nothing after the sync
 *   qm-untouched  map shared and writable, touch no page, keep the mapping
 *   qm-clean      map, write B, msync(MS_SYNC), keep the mapping
 *   qm-read       map, read every page (and check A), keep the mapping
 *
 * Every line starts with SHARED-CUT-. Exit 2 for a usage error, 3 for a
 * failed step; with the power cut first, it never exits.
 *
 * Written from open(2), fstat(2), pread(2), pwrite(2), sync(2), mmap(2),
 * msync(2), munmap(2), clone(2), futex(2) and nanosleep(2) (man-pages 6.7),
 * and this project's raw thread idiom in user/elf/slotprobe.c. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#ifdef __linux__
#include <linux/futex.h>
#include <sched.h>
#include <sys/syscall.h>
#else
/* Syntax checks on another system only; the row builds the branch above. */
#define FUTEX_WAIT 0
#define SYS_futex 202
#define SYS_exit 60
#define CLONE_VM 0x100
#define CLONE_FS 0x200
#define CLONE_FILES 0x400
#define CLONE_SIGHAND 0x800
#define CLONE_THREAD 0x10000
#define CLONE_SYSVSEM 0x40000
#define CLONE_PARENT_SETTID 0x100000
#define CLONE_CHILD_CLEARTID 0x200000
static int clone(int (*fn)(void *), void *stack, int flags, void *arg, ...) { (void)fn; (void)stack; (void)flags; (void)arg; return -1; }
#endif

#define PAGE 4096L
#define TSTACK 65536L
#define MAXPAGES 4096L
#define SLEEP_S 300
#define CLEAN_S 12

/* Never zero (mke2fs -d would leave a zero block a hole, and filling a hole
 * allocates), and never equal on one page: 1-63, 65-127, 129-191. */
static unsigned char pat_a(long k) { return (unsigned char)(0x01 + k % 0x3f); }
static unsigned char pat_b(long k) { return (unsigned char)(0x41 + k % 0x3f); }
static unsigned char pat_c(long k) { return (unsigned char)(0x81 + k % 0x3f); }

static long raw6(long n, long a, long b, long c, long d, long e, long f) {
#ifdef __x86_64__
    long r;
    register long r10 __asm__("r10") = d;
    register long r8 __asm__("r8") = e;
    register long r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory");
    return r;
#else
    (void)n; (void)a; (void)b; (void)c; (void)d; (void)e; (void)f;
    return -1;
#endif
}

static void say(const char *f, ...) __attribute__((format(printf, 1, 2)));
static void say(const char *f, ...) {
    va_list a;
    va_start(a, f);
    vprintf(f, a);
    va_end(a);
    fflush(stdout);
}

static int fail(const char *step) {
    say("SHARED-CUT-ERROR step=%s errno=%d\n", step, errno);
    return 3;
}

static long pages;
static unsigned char *map;

/* The second thread shares the caller's TLS, so it makes raw calls only and
 * writes with a plain loop (no C library call). */
static volatile int tid_word;
static volatile long c_written;

static int writer(void *arg) {
    (void)arg;
    for (long k = 0; k < pages; k++) {
        volatile unsigned char *p = map + k * PAGE;
        for (long o = 0; o < PAGE; o++) p[o] = pat_c(k);
        c_written = k + 1;
    }
    raw6(SYS_exit, 0, 0, 0, 0, 0, 0);
    return 0;
}

static int fill(unsigned char (*pat)(long)) {
    for (long k = 0; k < pages; k++) memset(map + k * PAGE, pat(k), (size_t)PAGE);
    return 0;
}

static int check_file(int fd, unsigned char (*pat)(long), const char *what) {
    static unsigned char buf[PAGE];
    for (long k = 0; k < pages; k++) {
        if (pread(fd, buf, (size_t)PAGE, k * PAGE) != PAGE) return fail("pread");
        for (long o = 0; o < PAGE; o++) {
            if (buf[o] != pat(k)) {
                say("SHARED-CUT-ERROR step=%s page=%ld offset=%ld byte=%d\n", what, k, o, buf[o]);
                return 3;
            }
        }
    }
    return 0;
}

static int read_mode(const char *path, char *mode, size_t cap) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return fail("mode-open");
    ssize_t n = read(fd, mode, cap - 1);
    if (n <= 0) return fail("mode-read");
    if (close(fd) != 0) return fail("mode-close");
    mode[n] = 0;
    char *nl = strchr(mode, '\n');
    if (nl == 0 || nl[1] != 0) {
        say("SHARED-CUT-USAGE mode file must be one line\n");
        return 2;
    }
    *nl = 0;
    return 0;
}

static int map_it(int fd) {
    void *p = mmap(0, (size_t)(pages * PAGE), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) return fail("mmap");
    map = p;
    return 0;
}

static int join_writer(void) {
    static char *stack;
    stack = mmap(0, TSTACK, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (stack == MAP_FAILED) return fail("stack");
    const int flags = CLONE_VM | CLONE_FS | CLONE_FILES | CLONE_SIGHAND | CLONE_THREAD | CLONE_SYSVSEM |
                      CLONE_PARENT_SETTID | CLONE_CHILD_CLEARTID;
    tid_word = -1;
    int id = clone(writer, stack + TSTACK, flags, 0, (int *)&tid_word, 0, (int *)&tid_word);
    if (id <= 0) return fail("clone");
    int v;
    long waited = 0;
    while ((v = tid_word) != 0) {
        struct timespec ts = {0, 100000000L};
        raw6(SYS_futex, (long)&tid_word, FUTEX_WAIT, v, (long)&ts, 0, 0);
        if (++waited > 600) return fail("join");
    }
    if (c_written != pages) {
        say("SHARED-CUT-ERROR step=writer pages=%ld of %ld\n", c_written, pages);
        return 3;
    }
    say("SHARED-CUT-WRITER tid=%d pages=%ld\n", id, c_written);
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        say("SHARED-CUT-USAGE shared-cut MODEFILE FILE\n");
        return 2;
    }
    char mode[64];
    int r = read_mode(argv[1], mode, sizeof mode);
    if (r) return r;
    static const char *modes[] = {"mapped", "unmapped", "again", "write", "quiet", "qm-untouched", "qm-clean", "qm-read"};
    int known = 0;
    for (size_t i = 0; i < sizeof modes / sizeof modes[0]; i++) known |= strcmp(mode, modes[i]) == 0;
    if (!known) {
        say("SHARED-CUT-USAGE unknown mode %s\n", mode);
        return 2;
    }
    int fd = open(argv[2], O_RDWR);
    if (fd < 0) return fail("open");
    struct stat st;
    if (fstat(fd, &st) != 0) return fail("fstat");
    if (st.st_size <= 0 || st.st_size % PAGE != 0 || st.st_size / PAGE > MAXPAGES) {
        say("SHARED-CUT-ERROR step=size size=%lld\n", (long long)st.st_size);
        return 3;
    }
    pages = st.st_size / PAGE;
    say("SHARED-CUT-BEGIN mode=%s pages=%ld inode=%llu\n", mode, pages, (unsigned long long)st.st_ino);
    if ((r = check_file(fd, pat_a, "pattern-a"))) return r;
    sync();
    say("SHARED-CUT-SYNCED\n");
    for (int s = 0; s < CLEAN_S; s++) {
        struct timespec ts = {1, 0};
        nanosleep(&ts, 0);
    }
    say("SHARED-CUT-WRITING\n");

    if (strcmp(mode, "write") == 0) {
        static unsigned char buf[PAGE];
        for (long k = 0; k < pages; k++) {
            memset(buf, pat_b(k), sizeof buf);
            if (pwrite(fd, buf, (size_t)PAGE, k * PAGE) != PAGE) return fail("pwrite");
        }
    } else if (strcmp(mode, "quiet") != 0) {
        if ((r = map_it(fd))) return r;
        if (strcmp(mode, "qm-read") == 0) {
            unsigned long sum = 0;
            for (long k = 0; k < pages; k++) {
                volatile unsigned char *p = map + k * PAGE;
                for (long o = 0; o < PAGE; o++) {
                    if (p[o] != pat_a(k)) {
                        say("SHARED-CUT-ERROR step=map-read page=%ld offset=%ld\n", k, o);
                        return 3;
                    }
                    sum += p[o];
                }
            }
            say("SHARED-CUT-READ pages=%ld sum=%lu\n", pages, sum);
        } else if (strcmp(mode, "qm-untouched") != 0) {
            fill(pat_b);
            if (strcmp(mode, "again") == 0 || strcmp(mode, "qm-clean") == 0) {
                if (msync(map, (size_t)(pages * PAGE), MS_SYNC) != 0) return fail("msync");
                say("SHARED-CUT-MSYNC\n");
            }
            if (strcmp(mode, "again") == 0 && (r = join_writer())) return r;
            if (strcmp(mode, "unmapped") == 0) {
                if (munmap(map, (size_t)(pages * PAGE)) != 0) return fail("munmap");
                if (close(fd) != 0) return fail("close");
                fd = -1;
                say("SHARED-CUT-UNMAPPED\n");
            }
        }
    }
    say("SHARED-CUT-READY mode=%s\n", mode);
    for (int s = 0; s < SLEEP_S; s++) {
        struct timespec ts = {1, 0};
        nanosleep(&ts, 0);
    }
    say("SHARED-CUT-ERROR step=no-cut seconds=%d\n", SLEEP_S);
    return 3;
}
