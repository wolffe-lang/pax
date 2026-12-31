/* The guest's half of tests/mpx6-ext2-cache.d/standstill.py: init's one program, on a disk whose every FLUSH is held.
     standstill window SECONDS   a process makes one small locked call in a loop and keeps the longest time between two
              ends; another stamps each byte typed on the console; a file is made every second, so that the flusher has a
              commit to write at each of its turns. Then five files are written and synced one after another, and the
              host cuts the disk off
     standstill busy SECONDS     the same, and every six seconds 400 separate blocks of a file are changed: each is a request
              of its own, so the flusher has hundreds to wait for, one short one after another
     standstill mapped SECONDS   the same, and every ten seconds each page of an 8 MiB file is changed through a shared
              mapping: four times what the block cache holds
     standstill ticket ROUNDS    /b and /c are two more volumes. Both get files; as soon as the flusher begins /b's
              commit, /b is unmounted. The flusher must go on to /c and commit it, with no budget spent
     standstill skip          sync(2) is made with files on /b and /c, and /b is unmounted as soon as its commit begins. When
              sync has answered 0 the host cuts the disks off: /c's file must be there
     standstill lost          /b's disk answers a FLUSH only after the driver has given it up: the flusher must go on to
              /c without a wait for it, and a later fsync on /b must say that writes were lost
     standstill wide          a file of 24 MiB is changed whole through a shared mapping and left to the flusher; the host times
              its writes
   Times are TSC cycles over the kernel's own rate: the clock's ticks stand still when the machine does. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>

enum { TOP = 8, KEPT = 5, KEPT_BYTES = 65536, SMALL = 4096, B_FILES = 64, C_SYNCS = 150 };
typedef unsigned long long U;
static struct shared {
    volatile U run, stop, calls, over, top[TOP], at[TOP];
    volatile U keys, key_gap, key_last;
} *s;
static U hz;
static char text[65536], page[KEPT_BYTES];

static void die(const char *what) { printf("STAND broken %s errno %d\n", what, errno); for (;;) pause(); }
static U tsc(void) { uint32_t lo, hi; __asm__ volatile("lfence; rdtsc" : "=a"(lo), "=d"(hi)); return (U)hi << 32 | lo; }
static U us(U cycles) { return cycles / (hz / 1000000); }

static const char *slurp(const char *path) {
    int fd = open(path, O_RDONLY);
    ssize_t n, have = 0;
    if (fd < 0) die(path);
    while (have < (ssize_t)sizeof text - 1 && (n = read(fd, text + have, sizeof text - 1 - (size_t)have)) > 0) have += n;
    text[have] = 0;
    close(fd);
    return text;
}
/* the number after `name` on the line that begins with `line` */
static U number(const char *t, const char *line, const char *name) {
    for (const char *p = t; (p = strstr(p, line)); p++) {
        if (p != t && p[-1] != '\n') continue;
        const char *end = strchr(p, '\n'), *q = strstr(p, name);
        if (q && (!end || q < end)) return strtoull(q + strlen(name), 0, 10);
    }
    die(name);
    return 0;
}
static void counts(const char *when) {
    const char *t = slurp("/proc/pax-io");
    U budget = number(t, "io-late ", " bo-flusher "), flush = number(t, "io-under ", " flush "), log = number(t, "io-under ", " journal ");
    U data = number(t, "io-under ", "under data "), read = number(t, "io-under ", " meta-read "), wrote = number(t, "io-under ", " meta-write ");
    U whole = number(t, "io-late ", " under-us ");
    printf("STAND %s budget %llu flush %llu journal %llu data %llu meta-read %llu meta-write %llu under-us %llu\n", when, budget, flush, log, data, read, wrote, whole);
}
static void make(const char *path, size_t n, int fill, int synced) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) die(path);
    memset(page, fill, n);
    if (write(fd, page, n) != (ssize_t)n) die("write");
    if (synced && fsync(fd)) die("fsync");
    if (close(fd)) die("close");
}
static pid_t child(void) { fflush(stdout); pid_t p = fork(); if (p < 0) die("fork"); return p; }

static void caller(void) {
    while (!s->run) usleep(1000);
    U last = tsc(), first = last;
    while (!s->stop) {
        syscall(SYS_getppid);
        U now = tsc(), d = now - last;
        last = now;
        s->calls++;
        if (us(d) >= 10000) s->over++;
        for (int i = 0; i < TOP; i++) if (d > s->top[i]) {
            for (int j = TOP - 1; j > i; j--) { s->top[j] = s->top[j - 1]; s->at[j] = s->at[j - 1]; }
            s->top[i] = d;
            s->at[i] = now - first;
            break;
        }
    }
    _exit(0);
}
static void typed(void) {
    char c;
    while (read(0, &c, 1) == 1) {
        U now = tsc();
        if (s->keys++ && now - s->key_last > s->key_gap) s->key_gap = now - s->key_last;
        s->key_last = now;
    }
    _exit(0);
}

enum { MAPPED = 8 << 20, SPOTS = 400 };
/* SPOTS blocks of a whole file on the disk, every second one, so that no two make one request */
static void spots(int fd, int value) {
    memset(page, value, SMALL);
    for (int k = 0; k < SPOTS; k++) {
        if (pwrite(fd, page, SMALL, (off_t)k * 2 * SMALL) != SMALL) die("/spots");
        if (k % 20 == 19) usleep(1000);
    }
}
static void window(int seconds, int mapped, int busy) {
    unsigned char *m = 0;
    int big = -1, wide = -1;
    if (busy) {
        wide = open("/spots", O_RDWR | O_CREAT | O_TRUNC, 0644);
        if (wide < 0) die("/spots");
        memset(page, 1, sizeof page);
        for (int k = 0; k < SPOTS * 2 * SMALL; k += KEPT_BYTES) if (write(wide, page, KEPT_BYTES) != KEPT_BYTES) die("/spots");
        if (fsync(wide)) die("fsync /spots");
    }
    struct termios t;
    char name[64];
    if (tcgetattr(0, &t)) die("tcgetattr");
    t.c_lflag &= ~(tcflag_t)(ICANON | ECHO);
    t.c_cc[VMIN] = 1;
    t.c_cc[VTIME] = 0;
    if (tcsetattr(0, TCSANOW, &t)) die("tcsetattr");
    if (mapped) {
        big = open("/mapped", O_RDWR | O_CREAT | O_TRUNC, 0644);
        if (big < 0 || ftruncate(big, MAPPED)) die("/mapped");
        m = mmap(0, MAPPED, PROT_READ | PROT_WRITE, MAP_SHARED, big, 0);
        if (m == MAP_FAILED) die("mmap /mapped");
    }
    pid_t a = child();
    if (!a) caller();
    pid_t b = child();
    if (!b) typed();
    sleep(2);
    counts("before");
    printf("STAND type\n");
    s->run = 1;
    for (int i = 0; i < seconds; i++) {
        snprintf(name, sizeof name, "/f%d", i);
        make(name, SMALL, i, 0);
        if (busy && i % 6 == 0) spots(wide, i + 2);
        if (m && i % 10 == 0) for (int o = 0; o < MAPPED; o += SMALL) memset(m + o, i + 1, SMALL);
        usleep(1000000);
    }
    s->stop = 1;
    if (waitpid(a, 0, 0) != a) die("wait");
    counts("after");
    printf("STAND typed-over\n");
    printf("STAND calls %llu over-10ms %llu longest-us", s->calls, s->over);
    for (int i = 0; i < TOP; i++) printf(" %llu", us(s->top[i]));
    printf("\nSTAND at-ms");
    for (int i = 0; i < TOP; i++) printf(" %llu", us(s->at[i]) / 1000);
    printf("\nSTAND keys %llu longest-gap-us %llu\n", s->keys, us(s->key_gap));
    kill(b, SIGKILL);
    waitpid(b, 0, 0);
    if (m) {
        memset(m, 'M', MAPPED);
        if (fsync(big)) die("fsync /mapped");
        printf("STAND kept mapped\n");
    }
    for (int i = 0; i < KEPT; i++) {
        snprintf(name, sizeof name, "/kept%d", i);
        make(name, KEPT_BYTES, 'A' + i, 1);
        printf("STAND kept %d\n", i);
    }
    printf("STAND cut\n");
}

static U lent(void) { return number(slurp("/proc/pax-io"), "io-under ", " lent "); }
static U budget(void) { return number(slurp("/proc/pax-io"), "io-late ", " bo-flusher "); }

static void volumes(void) {
    if ((mkdir("/b", 0755) && errno != EEXIST) || (mkdir("/c", 0755) && errno != EEXIST)) die("mkdir");
    sync();
    if (mount("/dev/sdb", "/b", "ext4", 0, 0)) die("mount /b");
    if (mount("/dev/sdc", "/c", "ext4", 0, 0)) die("mount /c");
}
/* B_FILES files on /b, one on /c, then until the first commit of them begins: the lends before it */
static U begun(int r) {
    char name[64];
    U before = lent(), t0 = tsc();
    for (int i = 0; i < B_FILES; i++) {
        snprintf(name, sizeof name, "/b/f%d", i);
        make(name, SMALL, r + i, 0);
    }
    snprintf(name, sizeof name, "/c/f%d", r);
    make(name, SMALL, 'a' + r, 0);
    while (lent() == before) { if (us(tsc() - t0) > 20000000) die("no turn of the flusher"); usleep(200); }
    return before;
}
/* each file is one block of data, lent to its disk's chain once: /b's, then /c's */
static int both(U before, U most_us) {
    U t = tsc();
    while (lent() < before + B_FILES + 1) { if (us(tsc() - t) > most_us) return 0; usleep(1000); }
    return 1;
}

static void ticket(int rounds) {
    volumes();
    for (int r = 0; r < rounds; r++) {
        sync();
        U spent = budget(), before = begun(r);
        U t1 = tsc();
        if (umount("/b")) die("umount /b");
        U t2 = tsc();
        int done = both(before, 20000000);
        U t3 = tsc();
        usleep(100000);
        printf("STAND ticket %d budget %llu unmount-us %llu next %d next-us %llu lent %llu\n", r, budget() - spent, us(t2 - t1), done, us(t3 - t2), lent() - before);
        if (mount("/dev/sdb", "/b", "ext4", 0, 0)) die("mount /b again");
    }
    printf("STAND cut\n");
}

static void skip(void) {
    volumes();
    /* /c's chain far ahead of /b's: a place in /b's is one long passed in /c's */
    for (int i = 0; i < C_SYNCS; i++) make("/c/ahead", SMALL, i, 1);
    sync();
    volatile int *answered = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (answered == MAP_FAILED) die("mmap");
    /* the flusher's turn just over, so that its next is not in the way: 5 s from now */
    U turn = lent(), t0 = tsc();
    make("/c/turn", SMALL, 't', 0);
    while (lent() == turn) { if (us(tsc() - t0) > 20000000) die("no turn of the flusher"); usleep(1000); }
    usleep(200000);
    U before = lent();
    t0 = tsc();
    for (int i = 0; i < B_FILES; i++) {
        char name[64];
        snprintf(name, sizeof name, "/b/f%d", i);
        make(name, SMALL, i, 0);
    }
    make("/c/f0", SMALL, 'a', 0);
    int early = lent() != before; /* the flusher was first: the row saw nothing */
    pid_t p = child();
    if (!p) { sync(); answered[0] = 1; while (!answered[1]) {} printf("STAND cut\n"); for (;;) pause(); }
    while (lent() == before) if (us(tsc() - t0) > 20000000) die("no commit");
    U t1 = tsc();
    int before_answer = !answered[0];
    if (umount("/b")) die("umount /b");
    printf("STAND skip early %d during %d unmount-us %llu\n", early, before_answer, us(tsc() - t1));
    answered[1] = 1;
}

static void gone(void) {
    volumes();
    /* the mounts' own FLUSHes are over: from here /b's disk holds each */
    sync();
    printf("STAND hold\n");
    sleep(1);
    pid_t a = child();
    if (!a) caller();
    U before = begun(0);
    s->run = 1;
    int next = both(before, 200000000);
    s->stop = 1;
    if (waitpid(a, 0, 0) != a) die("wait");
    int fd = open("/b/late", O_WRONLY | O_CREAT, 0644), e = fd < 0 ? errno : 0;
    if (fd >= 0) { if (write(fd, "x", 1) != 1 || fsync(fd)) e = errno; close(fd); }
    printf("STAND lost-longest-us");
    for (int i = 0; i < TOP; i++) printf(" %llu", us(s->top[i]));
    printf("\nSTAND lost-at-ms");
    for (int i = 0; i < TOP; i++) printf(" %llu", us(s->at[i]) / 1000);
    printf("\nSTAND lost next %d errno %d longest-us %llu calls %llu\nSTAND cut\n", next, e, us(s->top[0]), s->calls);
}

static void wide(void) {
    size_t n = 24u << 20;
    int fd = open("/wide", O_RDWR | O_CREAT | O_TRUNC, 0644);
    if (fd < 0 || ftruncate(fd, (off_t)n)) die("/wide");
    char *m = mmap(0, n, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (m == MAP_FAILED) die("mmap /wide");
    memset(m, 'w', n);
    if (fsync(fd)) die("fsync /wide");
    sync();
    memset(m, 'W', n);
    printf("STAND wide\n");
    sleep(40); /* eight of the flusher's turns */
    printf("STAND cut\n");
}

int main(int argc, char **argv) {
    setvbuf(stdout, 0, _IOLBF, 0);
    s = mmap(0, sizeof *s, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (s == MAP_FAILED) die("mmap");
    hz = number(slurp("/proc/pax-held"), "klock-held every ", " hz ");
    if (hz < 1000000) die("no TSC rate");
    printf("STAND begin hz %llu\n", hz);
    if (argc == 3 && !strcmp(argv[1], "window")) window(atoi(argv[2]), 0, 0);
    else if (argc == 3 && !strcmp(argv[1], "busy")) window(atoi(argv[2]), 0, 1);
    else if (argc == 3 && !strcmp(argv[1], "mapped")) window(atoi(argv[2]), 1, 0);
    else if (argc == 3 && !strcmp(argv[1], "ticket")) ticket(atoi(argv[2]));
    else if (argc == 2 && !strcmp(argv[1], "skip")) skip();
    else if (argc == 2 && !strcmp(argv[1], "lost")) gone();
    else if (argc == 2 && !strcmp(argv[1], "wide")) wide();
    else die("usage");
    for (;;) pause();
}
