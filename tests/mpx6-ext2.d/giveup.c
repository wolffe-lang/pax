/* A disk that refuses writes (tests/mpx6-ext2.d/giveup.py, pax#923): what is given up, counted and reported.
   /m is the failing disk (QEMU blkdebug refusing writes to the blocks the row names), /other a healthy disk holding
   r0, r1, r3, rmap (1 MiB each, mapped.py's pattern) and hello (this program). `giveup SCENARIO`:
     count    rewrite /m/f (256 KiB) in place; after five flusher turns read /other, then fsync and syncfs twice each
     writes   rewrite /m/f (6 MiB) in place in 64 KiB writes; read /other at once and after 1, 3 and 5 turns; run
              /other/hello; fsync
     passing  rewrite /m/f (256 KiB); fsync after 2 turns and after 3 (one block refused once, then healed)
     jnl      create /m/d/new on ext3 and fsync it and d; wait five turns (d's block refused at home)
     check    the second boot of jnl's image, no fault: read /m/d/new
     hello    say so
   Every line `GIVE <what> ...` at column 0; the count rows also print /proc/pax-cpus's io-given-up lines as
   `PROC <line>`. Linux ABI calls only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#ifndef __linux__
int syncfs(int fd); /* glibc declares it under _GNU_SOURCE; this only lets other hosts check the syntax */
#endif

#define KIB 1024L
#define MIB (1024L * 1024L)
static char buf[MIB];

static long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000L + t.tv_nsec / 1000000L;
}
static void say(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void say(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    printf("\nGIVE ");
    vprintf(fmt, ap);
    printf("\n");
    fflush(stdout);
    va_end(ap);
}
static void until(long t0, long ms) {
    while (now_ms() - t0 < ms) usleep(50000);
}
/* mapped.py's pattern for the healthy disk's files */
static int right_at(const char *b, long n, long off, int t) {
    for (long i = 0; i < n; ++i) if (b[i] != (char)(((off + i) * 13 + t) & 255)) return 0;
    return 1;
}
/* the pattern this program writes over /m/f; giveup.py checks the image against it */
static void fill(char *b, long n, long off, int t) {
    for (long i = 0; i < n; ++i) b[i] = (char)(((off + i) * 7 + t) & 255);
}
static void read_back(const char *what, const char *path, int t, long t0) {
    long s = now_ms(), got = 0;
    int err = 0, right = 1;
    int fd = open(path, O_RDONLY);
    if (fd < 0) { err = errno; right = 0; }
    while (fd >= 0 && got < MIB) {
        ssize_t r = read(fd, buf, (size_t)(MIB - got));
        if (r < 0) { err = errno; right = 0; break; }
        if (r == 0) break;
        if (!right_at(buf, r, got, t)) right = 0;
        got += r;
    }
    if (fd >= 0) close(fd);
    say("read %s bytes=%ld errno=%d right=%d ms=%ld at=%ld", what, got, err, right && got == MIB, now_ms() - s,
        now_ms() - t0);
}
/* rewrite `path` in place, `total` bytes in `chunk` pieces: (bytes the writes returned, the first errno) */
static void rewrite(const char *path, long total, long chunk, int t, long *ok, int *first) {
    *ok = 0;
    *first = 0;
    int fd = open(path, O_WRONLY);
    if (fd < 0) { *first = errno; return; }
    for (long off = 0; off < total; off += chunk) {
        fill(buf, chunk, off, t);
        ssize_t r = pwrite(fd, buf, (size_t)chunk, off);
        if (r > 0) *ok += r;
        if (r != chunk && *first == 0) *first = r < 0 ? errno : -1;
    }
    close(fd);
}
static void op(const char *what, long rc, int err) {
    say("op %s rc=%ld errno=%d", what, rc, err);
}
static void syncs(const char *path, const char *tag) {
    int fd = open(path, O_RDONLY);
    char name[32];
    for (int k = 1; k <= 2; ++k) {
        errno = 0;
        long r = fd >= 0 ? fsync(fd) : -1;
        snprintf(name, sizeof(name), "%sfsync%d", tag, k);
        op(name, r, r ? errno : 0);
    }
    for (int k = 1; k <= 2; ++k) {
        errno = 0;
        long r = fd >= 0 ? syncfs(fd) : -1;
        snprintf(name, sizeof(name), "%ssyncfs%d", tag, k);
        op(name, r, r ? errno : 0);
    }
    if (fd >= 0) close(fd);
}
static void proc_given(void) {
    static char p[65536];
    int fd = open("/proc/pax-cpus", O_RDONLY);
    long n = 0;
    ssize_t r;
    while (fd >= 0 && n < (long)sizeof(p) - 1 && (r = read(fd, p + n, sizeof(p) - 1 - (size_t)n)) > 0) n += r;
    if (fd >= 0) close(fd);
    p[n] = 0;
    int seen = 0;
    for (char *line = strtok(p, "\n"); line; line = strtok(NULL, "\n")) {
        if (!strncmp(line, "io-given-up ", 12)) {
            printf("\nPROC %s\n", line);
            seen = 1;
        }
    }
    if (!seen) printf("\nPROC io-given-up none\n");
    fflush(stdout);
}
static void run_hello(const char *path, long t0) {
    long s = now_ms();
    pid_t p = fork();
    if (p == 0) {
        char *av[] = {(char *)path, (char *)"hello", NULL};
        char *ev[] = {NULL};
        execve(path, av, ev);
        _exit(200 + (errno & 31));
    }
    int st = 0;
    long res = -1;
    if (p > 0 && waitpid(p, &st, 0) == p) res = WIFEXITED(st) ? WEXITSTATUS(st) : 1000 + WTERMSIG(st);
    say("exec status=%ld ms=%ld at=%ld", res, now_ms() - s, now_ms() - t0);
}

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    const char *scn = argv[1];
    long ok, t0;
    int first;
    if (!strcmp(scn, "hello")) {
        say("hello");
        return 0;
    }
    if (!strcmp(scn, "count")) {
        rewrite("/m/f", 256 * KIB, 256 * KIB, 'c', &ok, &first);
        say("wrote bytes=%ld errno=%d", ok, first);
        t0 = now_ms();
        until(t0, 26000);
        read_back("other", "/other/r1", '1', t0);
        syncs("/m/f", "");
        proc_given();
    } else if (!strcmp(scn, "writes")) {
        long s = now_ms();
        rewrite("/m/f", 6 * MIB, 64 * KIB, 'w', &ok, &first);
        say("wrote bytes=%ld errno=%d ms=%ld", ok, first, now_ms() - s);
        t0 = now_ms();
        read_back("at0", "/other/r0", '0', t0);
        until(t0, 6000);
        read_back("after1", "/other/r1", '1', t0);
        until(t0, 16000);
        read_back("after3", "/other/r3", '3', t0);
        until(t0, 26000);
        read_back("after5", "/other/rmap", 'u', t0);
        run_hello("/other/hello", t0);
        int fd = open("/m/f", O_RDONLY);
        errno = 0;
        long r = fd >= 0 ? fsync(fd) : -1;
        op("fsync1", r, r ? errno : 0);
        if (fd >= 0) close(fd);
        proc_given();
    } else if (!strcmp(scn, "passing")) {
        rewrite("/m/f", 256 * KIB, 256 * KIB, 'p', &ok, &first);
        say("wrote bytes=%ld errno=%d", ok, first);
        t0 = now_ms();
        until(t0, 12000);
        syncs("/m/f", "late");
        proc_given();
    } else if (!strcmp(scn, "jnl")) {
        int fd = open("/m/d/new", O_CREAT | O_WRONLY | O_TRUNC, 0644);
        long w = fd >= 0 ? write(fd, "new-jnl\n", 8) : -1;
        say("created rc=%d wrote=%ld", fd < 0 ? -1 : 0, w);
        errno = 0;
        long r = fd >= 0 ? fsync(fd) : -1;
        op("fsyncnew", r, r ? errno : 0);
        if (fd >= 0) close(fd);
        int dfd = open("/m/d", O_RDONLY | O_DIRECTORY);
        errno = 0;
        r = dfd >= 0 ? fsync(dfd) : -1;
        op("fsyncdir", r, r ? errno : 0);
        if (dfd >= 0) close(dfd);
        t0 = now_ms();
        until(t0, 26000);
        proc_given();
    } else if (!strcmp(scn, "check")) {
        char b[32] = {0};
        int fd = open("/m/d/new", O_RDONLY);
        long n = fd >= 0 ? read(fd, b, sizeof(b) - 1) : -1;
        say("check open=%d right=%d", fd < 0 ? -1 : 0, n == 8 && !strcmp(b, "new-jnl\n"));
        if (fd >= 0) close(fd);
    } else {
        say("unknown");
    }
    say("DONE");
    return 0;
}
