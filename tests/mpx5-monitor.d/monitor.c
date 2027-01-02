/* monitor -- what a monitor reads each second, on PAX and on Linux.
 *
 *   monitor all [DISK]   forms, uptime, processor time, counts, statm, load
 *   monitor cost N       the time of one read of each file, with 1 thread
 *                        and with N
 *
 * It prints what it read and what it did, and judges nothing:
 * tests/mpx5-monitor.d/rows.py does. As process 1 of a Linux guest it
 * mounts /proc itself and turns the machine off at the end.
 * Written from proc(5)'s pages and the pages of the calls named.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#define SEC 1000000000LL
static char text[262144];

static long long ns(int clock) {
    struct timespec t;
    clock_gettime(clock, &t);
    return t.tv_sec * SEC + t.tv_nsec;
}

static void nap(long long d) {
    struct timespec t = {d / SEC, d % SEC};
    while (nanosleep(&t, &t) != 0 && errno == EINTR) { }
}

static void spin_until(long long end) {
    volatile unsigned x = 0;
    while (ns(CLOCK_MONOTONIC) < end)
        for (int i = 0; i < 20000; i++) x += i;
}

/* The file's whole text; -1 with errno when it cannot be read. */
static int slurp(const char *path) {
    int fd = open(path, O_RDONLY), n = 0, k;
    if (fd < 0) return -1;
    while ((k = read(fd, text + n, sizeof text - 1 - n)) > 0) n += k;
    int e = errno;
    close(fd);
    errno = e;
    if (k < 0) return -1;
    text[n] = 0;
    return n;
}

/* `NAME| line` for each line of what slurp read; the last says whether it ended in a newline. */
static void print_text(const char *name, int n) {
    if (n < 0) { printf("%s! errno %d\n", name, errno); return; }
    char *p = text;
    while (*p) {
        char *e = strchr(p, '\n');
        if (!e) { printf("%s| %s\n%s! no newline\n", name, p, name); return; }
        *e = 0;
        printf("%s| %s\n", name, p);
        p = e + 1;
    }
    printf("%s. %d bytes\n", name, n);
}

static void show(const char *name, const char *path) { print_text(name, slurp(path)); }

static void form(const char *name, const char *path) {
    struct stat s;
    if (stat(path, &s) != 0) { printf("form %s errno %d\n", name, errno); return; }
    printf("form %s mode %o size %lld uid %u gid %u\n", name, s.st_mode, (long long)s.st_size, s.st_uid, s.st_gid);
    show(name, path);
}

static long long us(struct timeval t) { return t.tv_sec * 1000000LL + t.tv_usec; }

/* /proc/stat, the clock and this process's own and children's time, taken together and printed after. */
static void snap(const char *label) {
    char name[64];
    struct rusage s, c;
    long long a = ns(CLOCK_BOOTTIME);
    int n = slurp("/proc/stat"), e = errno;
    getrusage(RUSAGE_SELF, &s);
    getrusage(RUSAGE_CHILDREN, &c);
    snprintf(name, sizeof name, "stat-%s", label);
    errno = e;
    print_text(name, n);
    printf("at %s %lld 0\n", label, a);
    printf("used %s %lld %lld\n", label, us(s.ru_utime) + us(c.ru_utime), us(s.ru_stime) + us(c.ru_stime));
}

static void children(const char *label) {
    struct rusage r;
    getrusage(RUSAGE_CHILDREN, &r);
    printf("children %s %lld %lld\n", label, us(r.ru_utime), us(r.ru_stime));
}

/* One child does KIND for two seconds between two snapshots. */
static void work(const char *label, int kind) {
    char b[32], e[32];
    snprintf(b, sizeof b, "%s-0", label);
    snprintf(e, sizeof e, "%s-1", label);
    snap(b);
    if (kind == 0) {
        nap(2 * SEC);
    } else {
        pid_t p = fork();
        if (p == 0) {
            long long end = ns(CLOCK_MONOTONIC) + 2 * SEC;
            if (kind == 2 && nice(5) == -1 && errno) _exit(1);
            if (kind == 3) {
                /* a locked call with work in it, not one answered early */
                char d[4096];
                int n = open("/tmp/w", O_RDWR | O_CREAT, 0600);
                memset(d, 1, sizeof d);
                while (ns(CLOCK_MONOTONIC) < end)
                    for (int i = 0; i < 64; i++) if (pwrite(n, d, sizeof d, 0) < 0) _exit(1);
            } else {
                spin_until(end);
            }
            _exit(0);
        }
        int st;
        waitpid(p, &st, 0);
        printf("ended %s %d\n", label, st);
    }
    snap(e);
}

static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER;
static void *gate_thread(void *a) { (void)a; pthread_mutex_lock(&gate); pthread_mutex_unlock(&gate); return 0; }
static void *pause_thread(void *a) { (void)a; for (;;) pause(); return 0; }

static void counts(void) {
    snap("fork-0");
    for (int i = 0; i < 20; i++) {
        pid_t p = fork();
        if (p == 0) _exit(0);
        waitpid(p, 0, 0);
    }
    snap("fork-1");
    pthread_t t[20];
    int made = 0;
    pthread_mutex_lock(&gate); /* they stay until both counts are read, however slow the machine */
    show("load-t0", "/proc/loadavg");
    for (int i = 0; i < 20; i++) made += pthread_create(&t[made], 0, gate_thread, 0) == 0;
    show("load-t1", "/proc/loadavg");
    pthread_mutex_unlock(&gate);
    printf("threads %d\n", made);
    for (int i = 0; i < made; i++) pthread_join(t[i], 0);
    snap("thread-1");
    int fd[2];
    if (pipe(fd)) return;
    pid_t last = fork();
    if (last == 0) { char c; close(fd[1]); (void)!read(fd[0], &c, 1); _exit(0); }
    show("load-pid", "/proc/loadavg");
    printf("newest %d\n", last);
    close(fd[1]);
    waitpid(last, 0, 0);
    pid_t p[3];
    volatile int *stop = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if ((void *)stop == MAP_FAILED) { printf("no shared page: errno %d\n", errno); return; }
    for (int i = 0; i < 3; i++) if ((p[i] = fork()) == 0) { while (!*stop) { } _exit(0); }
    nap(SEC / 2);
    snap("spin");
    show("load-spin", "/proc/loadavg");
    *stop = 1;
    for (int i = 0; i < 3; i++) waitpid(p[i], 0, 0);
    nap(SEC / 10);
    snap("quiet");
    /* A sleeper wakes at a tick, and so does the kernel's own work: one look may meet it. Twenty looks, each a few
     * milliseconds off the tick: a thread counted that does not run would be in every one. */
    int least = 1 << 30;
    for (int i = 0; i < 20; i++) {
        nap(SEC / 50);
        for (volatile int j = 0; j < 3000000; j++) { }
        if (slurp("/proc/stat") > 0) {
            char *q = strstr(text, "procs_running ");
            if (q && atoi(q + 14) < least) least = atoi(q + 14);
        }
    }
    printf("least running %d\n", least);
    printf("btime real %lld boot %lld\n", (long long)ns(CLOCK_REALTIME), (long long)ns(CLOCK_BOOTTIME));
}

/* A disk whose reads take ten milliseconds each (QEMU's throttle). */
static void disk(const char *numbers) {
    int maj = 0, min = 0;
    struct stat s;
    char node[32] = "/dev/vda";
    if (sscanf(numbers, "%d:%d", &maj, &min) != 2) return;
    if (stat(node, &s) != 0) strcpy(node, "/tmp/disk");
    if (node[1] == 't' && mknod(node, S_IFBLK | 0600, makedev(maj, min)) != 0 && errno != EEXIST) {
        printf("disk errno %d\n", errno);
        return;
    }
    snap("disk-0");
    pid_t p = fork();
    if (p == 0) {
        void *b;
        int fd = open(node, O_RDONLY | O_DIRECT);
        if (fd < 0) fd = open(node, O_RDONLY);
        if (fd < 0 || posix_memalign(&b, 4096, 4096)) _exit(2);
        /* a megabyte apart, so no cache or read-ahead answers the next one */
        for (int i = 0; i < 200; i++) if (pread(fd, b, 4096, (off_t)i << 20) != 4096) _exit(3);
        _exit(0);
    }
    int st;
    for (int i = 0; i < 10; i++) {
        nap(SEC / 10);
        if (slurp("/proc/stat") > 0) {
            char *q = strstr(text, "procs_blocked ");
            printf("blocked %d\n", q ? atoi(q + 14) : -1);
        }
    }
    waitpid(p, &st, 0);
    snap("disk-1");
    printf("ended disk %d\n", st);
}

static void statm(void) {
    size_t len = 512 * 4096;
    static char page[4096];
    memset(page, 7, sizeof page);
    int fd = open("/tmp/map", O_RDWR | O_CREAT | O_TRUNC, 0600);
    for (int i = 0; i < 512; i++) if (write(fd, page, sizeof page) != (ssize_t)sizeof page) printf("statm write errno %d\n", errno);
    show("statm-0", "/proc/self/statm");
    show("status-0", "/proc/self/status");
    volatile char *m = mmap(0, len, PROT_READ, MAP_SHARED, fd, 0);
    if (m == MAP_FAILED) { printf("statm map errno %d\n", errno); return; }
    int sum = 0;
    for (size_t i = 0; i < len; i += 4096) sum += m[i];
    show("statm-file", "/proc/self/statm");
    show("status-file", "/proc/self/status");
    char *a = mmap(0, len, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    for (size_t i = 0; i < len; i += 4096) a[i] = (char)sum;
    show("statm-anon", "/proc/self/statm");
    munmap(a, len);
    munmap((void *)m, len);
    show("statm-gone", "/proc/self/statm");
    char path[64];
    pid_t p = fork();
    if (p == 0) _exit(0);
    nap(SEC / 5);
    snprintf(path, sizeof path, "/proc/%d/statm", p);
    show("statm-zombie", path);
    waitpid(p, 0, 0);
    show("statm-reaped", path);
}

static void load_mark(const char *label, const char *end) {
    char name[64];
    snprintf(name, sizeof name, "load-%s-%s", label, end);
    show(name, "/proc/loadavg");
    printf("at load-%s-%s %lld 0\n", label, end, (long long)ns(CLOCK_BOOTTIME));
}

/* KIND 0: three spin. 1: four compute about 2 ms of every 20. 2: three
 * wait in vfork(2) for a child that sleeps. */
static void load(const char *label, int kind, int secs) {
    int n = kind == 1 ? 4 : 3;
    pid_t p[4];
    volatile unsigned x = 0;
    long long t0 = ns(CLOCK_MONOTONIC), end = t0 + secs * SEC;
    unsigned long turns = 0;
    if (kind == 1) {
        while (ns(CLOCK_MONOTONIC) == t0) { }
        t0 = ns(CLOCK_MONOTONIC);
        while (ns(CLOCK_MONOTONIC) < t0 + SEC / 2) { for (int i = 0; i < 20000; i++) x += i; turns++; }
        turns = turns / 250 + 1;
        end = ns(CLOCK_MONOTONIC) + secs * SEC;
    }
    children(label);
    load_mark(label, "0");
    for (int k = 0; k < n; k++) {
        if ((p[k] = fork()) != 0) continue;
        if (kind == 0) spin_until(end);
        if (kind == 1) {
            long long next = (ns(CLOCK_MONOTONIC) / 20000000 + 1) * 20000000;
            while (next < end) {
                struct timespec t = {next / SEC, next % SEC};
                clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, 0);
                for (unsigned long j = 0; j < turns; j++) for (int i = 0; i < 20000; i++) x += i;
                next += 20000000;
            }
        }
        if (kind == 2) {
            pid_t c = vfork();
            if (c == 0) { struct timespec t = {secs, 0}; nanosleep(&t, 0); _exit(0); }
            waitpid(c, 0, 0);
        }
        _exit(0);
    }
    for (int k = 0; k < n; k++) waitpid(p[k], 0, 0);
    load_mark(label, "1");
    snprintf(text, sizeof text, "%s-1", label);
    char l[64];
    snprintf(l, sizeof l, "%s", text);
    children(l);
}

static inline uint64_t tsc(void) {
    uint32_t a, d;
    __asm__ volatile("lfence; rdtsc" : "=a"(a), "=d"(d));
    return (uint64_t)d << 32 | a;
}

static int by_value(const void *a, const void *b) {
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : x > y;
}

static void cost_round(int threads, double mhz) {
    static const char *const files[] = {"/proc/uptime", "/proc/loadavg", "/proc/stat", "/proc/version",
                                        "/proc/self/statm", "/proc/self/stat", "/proc/self/status", "/proc/meminfo"};
    static uint64_t took[2000];
    static char b[65536];
    for (unsigned f = 0; f < sizeof files / sizeof *files; f++) {
        int bad = 0, len = 0;
        for (int i = 0; i < 2000; i++) {
            uint64_t t = tsc();
            int fd = open(files[f], O_RDONLY);
            if (fd < 0) { bad = errno; break; }
            len = read(fd, b, sizeof b);
            close(fd);
            took[i] = tsc() - t;
        }
        if (bad) { printf("cost %s threads %d errno %d\n", files[f], threads, bad); continue; }
        qsort(took, 2000, sizeof *took, by_value);
        printf("cost %s threads %d bytes %d median %.2f p99 %.2f max %.2f us\n", files[f], threads, len,
               took[1000] / mhz, took[1980] / mhz, took[1999] / mhz);
    }
}

static void cost(int n) {
    long long t0 = ns(CLOCK_MONOTONIC), t1;
    while ((t1 = ns(CLOCK_MONOTONIC)) == t0) { }
    uint64_t c0 = tsc();
    while (ns(CLOCK_MONOTONIC) < t1 + SEC / 2) { }
    double mhz = (tsc() - c0) * 1000.0 / (ns(CLOCK_MONOTONIC) - t1);
    printf("cost mhz %.1f\n", mhz);
    cost_round(1, mhz);
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, 32768);
    int made = 0;
    pthread_t t;
    for (int i = 1; i < n; i++) made += pthread_create(&t, &a, pause_thread, 0) == 0;
    nap(SEC / 2);
    printf("cost made %d\n", made + 1);
    cost_round(made + 1, mhz);
}

int main(int argc, char **argv) {
    int first = getpid() == 1 && argc < 2; /* PAX starts it with words, a Linux guest's kernel with none */
    setvbuf(stdout, 0, _IONBF, 0);
    if (first) {
        mkdir("/dev", 0755);
        mkdir("/proc", 0555);
        mkdir("/tmp", 01777);
        mount("dev", "/dev", "devtmpfs", 0, "mode=755");
        int c = open("/dev/console", O_RDWR);
        if (c >= 0) { dup2(c, 0); dup2(c, 1); dup2(c, 2); if (c > 2) close(c); }
        mount("proc", "/proc", "proc", 0, 0);
        nap(3 * SEC); /* the kernel's own start is over */
    }
    printf("monitor begin\n");
    /* a guest's command line is split by the kernel: init takes no words */
    const char *mode = argc > 1 ? argv[1] : "all";
    if (first && slurp("/proc/cmdline") > 0 && strstr(text, "monitor=cost")) mode = "cost";
    if (!strcmp(mode, "cost")) {
        cost(argc > 2 && !first ? atoi(argv[2]) : 1000);
    } else {
        printf("processors %ld\n", sysconf(_SC_NPROCESSORS_ONLN));
        form("uptime", "/proc/uptime");
        form("loadavg", "/proc/loadavg");
        form("stat", "/proc/stat");
        form("version", "/proc/version");
        form("statm", "/proc/self/statm");
        show("ostype", "/proc/sys/kernel/ostype");
        show("osrelease", "/proc/sys/kernel/osrelease");
        show("kversion", "/proc/sys/kernel/version");
        for (int i = 0; i < 5; i++) {
            long long a = ns(CLOCK_BOOTTIME);
            show("up", "/proc/uptime");
            printf("up-at %lld %lld\n", a, (long long)ns(CLOCK_BOOTTIME));
            nap(SEC / 4);
        }
        work("idle", 0);
        work("user", 1);
        work("nice", 2);
        work("system", 3);
        counts();
        disk(argc > 2 && !first ? argv[2] : "254:0");
        statm();
        load("duty", 1, 45);
        load("busy", 0, 30);
        load("vfork", 2, 30);
    }
    printf("monitor end\n");
    if (first) {
        /* the kernel's last line goes past the terminal's queue: let that empty first */
        tcdrain(1);
        nap(SEC);
        reboot(RB_POWER_OFF);
    }
    return 0;
}
