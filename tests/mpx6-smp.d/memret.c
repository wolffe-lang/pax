/* How often a memory call enters the kernel lock a second time, by /proc/pax-held. Runs as init. `memret N...`: for each N, N processes, each
   with its own space, map 5,000 single pages and then unmap them, four times over. They move together, and the counts are read while all
   stand still: before the maps, between, after the unmaps. Each page is written and read, and is gone once it is unmapped.
   `memret hit`: while a thread maps and unmaps without a pause: 2,000 signals from another thread, one at a time; 300 stops, in each of
   which its count stands still; 300 attaches and detaches; 200 processes ended by another thread's exit_group or exec. Nothing is lost,
   and the space is as large as it was.
   `memret quit` ends with 7: what the exec runs. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/ptrace.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
typedef unsigned long long U;
enum { PAGES = 5000, ROUNDS = 4, MOST = 64 };
static const char *const classes[] = { " file ", " memory ", " futex ", " process ", " other ", " fault ", " tick ", " interrupt ", " retake " };
static struct { volatile int step, there; volatile U bad, calls, off, ran; } *s;
static char text[1 << 16];
static void die(const char *w) { printf("MEMRET broken %s %d\n", w, errno); for (;;) pause(); }
/* takes of the kernel lock since the boot: all, the memory calls' first, and the second ones */
static void takes(U c[3]) {
    int fd = open("/proc/pax-held", O_RDONLY);
    ssize_t n, have = 0;
    if (fd < 0) die("pax-held");
    while (have < (ssize_t)sizeof text - 1 && (n = read(fd, text + have, sizeof text - 1 - (size_t)have)) > 0) have += n;
    text[have] = 0;
    close(fd);
    char *line = strstr(text, "klock-held takes"), *end = line ? strchr(line, '\n') : 0;
    if (!end) die("takes");
    *end = 0;
    c[0] = 0;
    for (int k = 0; k < 9; k++) {
        char *q = strstr(line, classes[k]);
        if (!q) die(classes[k]);
        U v = strtoull(q + strlen(classes[k]), 0, 10);
        c[0] += v;
        if (k == 1) c[1] = v;
        if (k == 8) c[2] = v;
    }
}
static void wait_for(int step) { __sync_fetch_and_add(&s->there, 1); while (s->step < step) usleep(1000); }
static void worker(void) {
    static volatile char *at[PAGES];
    U bad = 0;
    for (int r = 0; r < ROUNDS; r++) {
        wait_for(2 * r + 1);
        for (int k = 0; k < PAGES; k++) at[k] = (char *)syscall(SYS_mmap, 0, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        wait_for(2 * r + 2);
        /* the pages are written in the unmaps' window: a fault, if any, is no memory call */
        for (int k = 0; k < PAGES; k++) {
            if ((U)at[k] >> 47 || at[k][0] || at[k][4095]) { bad++; continue; }
            at[k][0] = (char)k;
            bad += at[k][0] != (char)k;
            bad += syscall(SYS_munmap, at[k], 4096) != 0;
        }
        for (int k = 0; k < PAGES; k += 97) bad += syscall(SYS_nanosleep, at[k], 0) != -1 || errno != EFAULT; /* gone */
    }
    __sync_fetch_and_add(&s->bad, bad);
    wait_for(2 * ROUNDS + 1);
    _exit(0);
}
static void all_there(int n, int step) { while (s->there < n * step) usleep(1000); }
static void leg(int n) {
    U a[3], b[3], c[3], map[3] = { 0, 0, 0 }, unmap[3] = { 0, 0, 0 };
    s->step = s->there = 0;
    s->bad = 0;
    for (int k = 0; k < n; k++) { fflush(stdout); pid_t p = fork(); if (p < 0) die("fork"); if (!p) worker(); }
    for (int r = 0; r < ROUNDS; r++) {
        all_there(n, 2 * r + 1);
        takes(a);
        s->step = 2 * r + 1;
        all_there(n, 2 * r + 2);
        takes(b);
        s->step = 2 * r + 2;
        all_there(n, 2 * r + 3);
        takes(c);
        for (int k = 0; k < 3; k++) { map[k] += b[k] - a[k]; unmap[k] += c[k] - b[k]; }
    }
    s->step = 2 * ROUNDS + 1;
    for (int k = 0; k < n; k++) if (wait(0) < 0) die("wait");
    U calls = (U)n * PAGES * ROUNDS;
    printf("MEMRET map processes %d calls %llu first %llu second %llu all %llu bad %llu\n", n, calls, map[1], map[2], map[0], s->bad);
    printf("MEMRET unmap processes %d calls %llu first %llu second %llu all %llu bad %llu\n", n, calls, unmap[1], unmap[2], unmap[0], s->bad);
}
static U tsc(void) { unsigned lo, hi; __asm__ volatile("lfence; rdtsc" : "=a"(lo), "=d"(hi)); return (U)hi << 32 | lo; }
static char *map1(void) { return (char *)syscall(SYS_mmap, 0, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0); }
/* the pages of this process's space, by its status */
static U space(void) {
    static char b[8192];
    int fd = open("/proc/self/status", O_RDONLY);
    ssize_t n, have = 0;
    while (fd >= 0 && have < (ssize_t)sizeof b - 1 && (n = read(fd, b + have, sizeof b - 1 - (size_t)have)) > 0) have += n;
    b[have] = 0;
    if (fd >= 0) close(fd);
    char *q = strstr(b, "VmSize:");
    if (!q) die("status");
    return strtoull(q + 7, 0, 10) / 4;
}
static volatile U handled, at_handler;
static void handler(int sig) { (void)sig; at_handler = tsc(); handled++; }
static volatile U returned_late, sent_at;
/* maps, writes, unmaps, for ever; what it did not find right is told */
static void *churn(void *x) {
    U seen = 0;
    for (;;) {
        char *p = map1();
        U now = tsc(), sent = sent_at;
        if (sent && sent != seen && sent < now && at_handler < sent) { returned_late++; seen = sent; } /* sent before the call came back, not taken yet */
        if ((U)p >> 47 || *p) { s->bad++; continue; }
        *p = 1;
        s->bad += syscall(SYS_munmap, p, 4096) != 0;
        s->calls += 2;
        if (s->off) { if (x) return 0; _exit(0); }
    }
}
static void pause_for(U cycles) { for (U t = tsc(); tsc() - t < cycles;) __asm__ volatile("pause"); }
static void hit(void) {
    enum { SIGNALS = 2000, STOPS = 300, ENDS = 200 };
    pthread_t t;
    int status;
    U before, lost = 0, moved = 0, stops = 0, traced = 0, ended = 0;
    struct sigaction a = { .sa_handler = handler };
    static char me[256]; /* this program's path: PAX's execve does not follow /proc/self/exe itself */
    if (readlink("/proc/self/exe", me, sizeof me - 1) <= 0) die("readlink");
    s->bad = s->calls = s->off = 0;
    if (sigaction(SIGUSR1, &a, 0)) die("sigaction");
    if (pthread_create(&t, 0, churn, (void *)1)) die("thread"); /* its stack is made before the space is measured */
    s->off = 1;
    pthread_join(t, 0);
    before = space();
    s->off = 0;
    if (pthread_create(&t, 0, churn, (void *)1)) die("thread");
    for (U k = 1; k <= SIGNALS; k++) {
        pause_for(k * 7919 % 40000);
        if (pthread_kill(t, SIGUSR1)) die("kill");
        sent_at = tsc();
        U from = tsc();
        while (handled < k && tsc() - from < 4000000000ull) __asm__ volatile("pause");
        if (handled != k) { lost++; break; }
        sent_at = 0;
    }
    s->off = 1;
    pthread_join(t, 0);
    U after = space();
    printf("MEMRET signals sent %d handled %llu lost %llu late %llu bad %llu grown %lld\n", SIGNALS, handled, lost, returned_late, s->bad, (long long)(after - before));
    s->off = s->bad = 0;
    fflush(stdout);
    pid_t p = fork();
    if (!p) { U had = space(); s->ran = 0; for (int k = 0; k < 50; k++) map1(); s->ran = space() - had; churn(0); }
    while (!s->ran) usleep(1000);
    for (int k = 0; k < STOPS; k++) {
        pause_for((U)k * 7919 % 40000);
        if (kill(p, SIGSTOP) || waitpid(p, &status, WUNTRACED) != p || !WIFSTOPPED(status)) die("stop");
        U c = s->calls;
        usleep(1000);
        moved += s->calls != c;
        if (kill(p, SIGCONT)) die("cont");
        for (U from = tsc(); s->calls == c && tsc() - from < 4000000000ull;) usleep(100);
        stops += s->calls != c;
    }
    for (int k = 0; k < STOPS; k++) {
        if (ptrace(PTRACE_SEIZE, p, 0, 0)) die("seize");
        pause_for((U)k * 7919 % 40000);
        if (ptrace(PTRACE_INTERRUPT, p, 0, 0) || waitpid(p, &status, __WALL) != p || !WIFSTOPPED(status)) die("interrupt");
        U c = s->calls;
        pause_for(200000);
        moved += s->calls != c;
        if (ptrace(PTRACE_DETACH, p, 0, 0)) die("detach");
        for (U from = tsc(); s->calls == c && tsc() - from < 4000000000ull;) usleep(100);
        traced += s->calls != c;
    }
    s->off = 1;
    if (waitpid(p, &status, 0) != p || status) s->bad++;
    printf("MEMRET stops of %d went-on %llu traced %llu moved %llu bad %llu mapped-50 %llu\n", STOPS, stops, traced, moved, s->bad, s->ran);
    s->off = 0;
    for (int k = 0; k < ENDS; k++) {
        fflush(stdout);
        p = fork();
        if (!p) {
            if (pthread_create(&t, 0, churn, 0)) _exit(1);
            pause_for(200000 + (U)k * 7919 % 100000);
            if (k & 1) { execl(me, "memret", "quit", (char *)0); _exit(2); }
            syscall(SYS_exit_group, 7);
        }
        if (waitpid(p, &status, 0) != p) die("waitpid");
        ended += WIFEXITED(status) && WEXITSTATUS(status) == 7;
    }
    printf("MEMRET ends of %d right %llu bad %llu\n", ENDS, ended, s->bad);
}
int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "quit")) return 7;
    setvbuf(stdout, 0, _IOLBF, 0);
    s = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (s == MAP_FAILED) die("mmap");
    printf("MEMRET begin\n");
    for (int k = 1; k < argc; k++) {
        if (!strcmp(argv[k], "hit")) { hit(); continue; }
        int n = atoi(argv[k]); if (n < 1 || n > MOST) die("processes");
        leg(n);
    }
    printf("MEMRET over\n");
    for (;;) pause();
}
