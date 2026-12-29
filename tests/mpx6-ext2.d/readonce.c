/* mpx6-ext2's READ rows' probe (tests/mpx6-ext2.d/readonce.py): how often a disk is asked for a file's block.

     readonce alone                nothing read: 16 waits of 100 ms beside the child that writes on /m, a line for each
     readonce quiet|same|other     /m/s read once in calls of 64 KiB, then /m/r once in calls of 1 MiB, a line for each
                                   MiB: what the disks read meanwhile and what was awaited under the kernel lock, from
                                   /proc/pax-io; quiet reads /m/h too, every other block a hole. same: beside a child that writes a long file on /m; other: on /other
     readonce error                /m/r, whose 41st block cannot be read: two reads of 1 MiB, then 64 KiB behind it

   Every line is `ONCE ...` at column 0. */
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define MIB (1024L * 1024L)
#define CHUNK 65536L
#define WARM (8 * MIB)      /* written before the first read: four times the cache */
/* The writer starts again at 0 here, before the large reads begin: only a file written over has a map that is clean, which
   a reader can take from the writer. */
#define LONG_FILE (16 * MIB)
#define ENOUGH_MS 180000L    /* for each size of call: no new MiB is begun later than this */

static char buf[MIB], out[CHUNK], text[65536];
struct shared { volatile long wrote, stop, err; };

static long now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000L + t.tv_nsec / 1000L;
}
static void say(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void say(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    printf("\nONCE ");
    vprintf(fmt, ap);
    printf("\n");
    fflush(stdout);
    va_end(ap);
}
/* The host writes the files with this pattern, `t` the file's own byte. */
static int right_at(const char *b, long n, long off, int t) {
    for (long i = 0; i < n; ++i) if (b[i] != (char)(((off + i) * 13 + ((off + i) >> 12) + t) & 255)) return 0;
    return 1;
}
/* The same of a file whose every other block, the second, the fourth and so on, is a hole. */
static int right_holes(const char *b, long n, long off, int t) {
    static const char none[4096];
    for (long i = 0; i < n; i += 4096)
        if (((off + i) >> 12) & 1 ? memcmp(b + i, none, 4096) != 0 : !right_at(b + i, 4096, off + i, t)) return 0;
    return 1;
}
static int marked(const char *path, const char *want) {
    char b[32] = {0};
    int fd = open(path, O_RDONLY);
    if (fd < 0) return 0;
    ssize_t n = read(fd, b, sizeof(b) - 1);
    close(fd);
    return n > 0 && !strncmp(b, want, strlen(want));
}
/* The number after ` word ` on the line of `text` that begins with `line `; -1 when there is none. */
static long word(const char *line, const char *name) {
    char head[64], key[64];
    snprintf(head, sizeof head, "\n%s ", line);
    snprintf(key, sizeof key, " %s ", name);
    const char *l = strstr(text, head);
    if (!l) return -1;
    const char *end = strchr(l + 1, '\n'), *k = strstr(l + 1, key);
    if (!k || (end && k > end)) return -1;
    return strtol(k + strlen(key), NULL, 10);
}
struct snap { long blocks, pages, looks, us, kept, lost, emptied; };
/* File data the disks were asked for so far in 4 KiB blocks, data requests, metadata reads and the time (of
   every request) awaited under the kernel lock. */
static struct snap snap(void) {
    struct snap s = {-1, -1, -1, -1, -1, -1, -1};
    long n = 1;
    text[0] = '\n';
    int fd = open("/proc/pax-io", O_RDONLY);
    if (fd < 0) return s;
    for (;;) {
        ssize_t r = read(fd, text + n, sizeof text - 1 - (size_t)n);
        if (r <= 0) break;
        n += r;
    }
    close(fd);
    text[n] = 0;
    long d = word("io-rsect", "data"), r = word("io-rsect", "run"), q = word("io-rsect", "queue");
    if (d >= 0 && r >= 0 && q >= 0) s.blocks = (d + r + q) / 8;
    s.pages = word("io-under", "data");
    s.looks = word("io-under", "meta-read");
    s.us = word("io-late", "under-us");
    s.kept = word("io-late", "kept-holds");
    s.lost = word("io-late", "kept-lost");
    s.emptied = word("io-late", "kept-emptied");
    return s;
}
static void writer(const char *path, struct shared *sh) {
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) { sh->err = errno; _exit(1); }
    memset(out, 0x5a, sizeof out);
    for (long off = 0; !sh->stop; off = (off + CHUNK) % LONG_FILE) {
        ssize_t w = pwrite(fd, out, CHUNK, off);
        if (w != CHUNK) { sh->err = w < 0 ? errno : -1; _exit(1); }
        sh->wrote += w;
    }
    _exit(0);
}
/* `path` read once from its beginning, `mibs` MiB in calls of `call` bytes. */
static void whole(const char *path, int t, long mibs, long call, struct shared *sh) {
    long t0 = now_us();
    int fd = open(path, O_RDONLY);
    if (fd < 0) { say("open %s errno=%d", path, errno); return; }
    for (long m = 0; m < mibs && (now_us() - t0) / 1000 < ENOUGH_MS; ++m) {
        long w0 = sh->wrote, got = 0;
        int err = 0;
        struct snap a = snap();
        long s = now_us();
        while (got < MIB) {
            long want = MIB - got < call ? MIB - got : call;
            ssize_t r = read(fd, buf + got, (size_t)want);
            if (r < 0) { err = errno; break; }
            if (r == 0) break;
            got += r;
        }
        long us = now_us() - s;
        struct snap b = snap();
        say("mib call=%ldk at=%ld bytes=%ld errno=%d right=%d blocks=%ld under=%ld looks=%ld under_us=%ld us=%ld wrote=%ld", call / 1024,
            m, got, err, got == MIB && right_at(buf, MIB, m * MIB, t), b.blocks - a.blocks, b.pages - a.pages,
            b.looks - a.looks, b.us - a.us, us,
            sh->wrote - w0);
        if (got != MIB) break;
    }
    close(fd);
}

/* Two MiB of /m/h from `from` on, in calls of `call` bytes. */
static void holes(long from, long call) {
    int fd = open("/m/h", O_RDONLY), right = 1, err = 0;
    long got = 0, s = now_us();
    while (got < 2 * MIB && right) {
        ssize_t r = pread(fd, buf, (size_t)call, from + got);
        if (r != call) { err = r < 0 ? errno : -1; break; }
        right = right_holes(buf, r, from + got, 'h');
        got += r;
    }
    say("holes call=%ldk bytes=%ld errno=%d right=%d us=%ld", call / 1024, got, err, right, now_us() - s);
    close(fd);
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    const char *mode = argv[1];
    say("layout %s", marked("/m/which", "read") && marked("/other/which", "write") ? "ok" : "wrong");
    memset(buf, 1, sizeof buf);
    struct snap z = snap();
    say("counters %s", z.blocks >= 0 && z.pages >= 0 && z.looks >= 0 && z.us >= 0 ? "ok" : "missing");
    if (!strcmp(mode, "error")) {
        int fd = open("/m/r", O_RDONLY);
        for (int k = 1; k <= 2; ++k) {
            long off = lseek(fd, 0, SEEK_CUR);
            errno = 0;
            ssize_t r = read(fd, buf, MIB);
            int e = r < 0 ? errno : 0;
            say("call%d rc=%ld errno=%d right=%d", k, (long)r, e, r > 0 && right_at(buf, r, off, 'r'));
        }
        errno = 0;
        ssize_t r = pread(fd, buf, CHUNK, 41 * 4096L);
        int e = r < 0 ? errno : 0;
        say("behind rc=%ld errno=%d right=%d", (long)r, e, r == CHUNK && right_at(buf, r, 41 * 4096L, 'r'));
        say("DONE");
        return 0;
    }
    struct shared *sh = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (sh == MAP_FAILED) { say("no shared page"); return 1; }
    pid_t p = 0;
    if (strcmp(mode, "quiet")) {
        p = fork();
        if (p == 0) writer(!strcmp(mode, "other") ? "/other/w" : "/m/w", sh);
        long s = now_us();
        while (p > 0 && sh->wrote < WARM && !sh->err && now_us() - s < 120000000L) usleep(1000);
        say("warm wrote=%ld ms=%ld", sh->wrote, (now_us() - s) / 1000);
    }
    long t0 = now_us();
    struct snap k0 = snap();
    if (!strcmp(mode, "alone")) {
        for (int k = 0; k < 16; ++k) {
            long w0 = sh->wrote, s = now_us();
            struct snap a = snap();
            usleep(100000);
            struct snap b = snap();
            say("tenth at=%d under=%ld looks=%ld under_us=%ld us=%ld wrote=%ld", k, b.pages - a.pages, b.looks - a.looks,
                b.us - a.us, now_us() - s, sh->wrote - w0);
        }
    } else {
        whole("/m/s", 's', 8, CHUNK, sh);
        whole("/m/r", 'r', 16, MIB, sh);
        if (!strcmp(mode, "quiet")) { holes(0, CHUNK); holes(2 * MIB, MIB); }
    }
    long took = now_us() - t0;
    struct snap k1 = snap();
    if (k1.kept < 0) say("kept none counted");
    else say("kept holds=%ld lost=%ld emptied=%ld", k1.kept - k0.kept, k1.lost - k0.lost, k1.emptied - k0.emptied);
    sh->stop = 1;
    int st = 0;
    if (p > 0) waitpid(p, &st, 0);
    say("writer wrote=%ld err=%ld status=%d reads_ms=%ld", sh->wrote, sh->err, p > 0 ? st : 0, took / 1000);
    say("DONE");
    return 0;
}
