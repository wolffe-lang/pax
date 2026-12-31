/* A disk that refuses writes (tests/mpx6-ext2.d/giveup.py, pax#923): what is given up, counted and reported.
   /m is the failing disk (QEMU blkdebug refusing writes to the blocks the row names), /other a healthy disk holding
   r0, r1, r3, rmap (1 MiB each, mapped.py's pattern) and hello (this program). `giveup SCENARIO`:
     count    rewrite /m/f (256 KiB) in place and fsync it (the first refusal); 7.5 s on, /proc/pax-io's
              io-given-up lines as `PROC-EARLY <line>` (less than the three turns a refused write is kept); after
              five flusher turns read /other, then fsync and syncfs twice each
     writes   rewrite /m/f (6 MiB) in place in 64 KiB writes; read /other at once and after 1, 3 and 5 turns; run
              /other/hello; fsync
     passing  rewrite /m/f (256 KiB); fsync after 2 turns and after 3 (one block refused once, then healed)
     meta     rewrite /m/f (256 KiB) in place and fsync it (its inode table block refused); after five flusher turns
              read /other, create /m/new, open /m/f for writing and write a block, then fsync and syncfs twice
              each (the create and the write refused, EROFS, once the inode's block is given up)
     jnl      create /m/d/new on ext3 and fsync it and d; read /other's 4 MiB, then unmount /other and mount it
              again (its pages and buffers let go, so the next read reaches the disk), twice, three passes in all:
              the clock hand writes d's block home, refused, and sweeps the cache again after; wait five turns
     check    the second boot of jnl's image, no fault: read /m/d/new
     rename   rename /m/d/b over /m/d/a (the directory's block refused); fsync /m/d, syncfs; wait five turns
     unlink   remove /m/d/g; the rest as rename
     data     make /m/d/new and fsync it; rewrite /m/f (its data block refused) and fsync it; remove new; fsync /m/d,
              syncfs; wait five turns
     going    make /m/d/new (one block) and fsync it; write /m/d/go (1.3 MiB) and fsync it (its first blocks refused);
              remove new and go; syncfs; wait
     gone     write /m/d/go (8 KiB) and fsync it (refused); remove g and go; syncfs; wait
     names    the second boot of those two, no fault: open and read /m/d/a, b and g
     hello    say so
   Every line `GIVE <what> ...` at column 0; the count rows also print /proc/pax-io's io-given-up lines as
   `PROC <line>` at the end (and `PROC-EARLY <line>` early). Linux ABI calls only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
/* syncfs(2) through syscall(2), so no header's feature macros decide whether it is declared (x86-64's number) */
#ifndef SYS_syncfs
#define SYS_syncfs 306
#endif
#ifdef __linux__
static long syncfs_call(int fd) { return syscall(SYS_syncfs, fd); }
#else
static long syncfs_call(int fd) { (void)fd; errno = ENOSYS; return -1; } /* only so other hosts can check the rest */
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
    while (fd >= 0 && got >= 0 && got < MIB) {
        size_t want = (size_t)(MIB - got); /* got in [0, MIB), so want in [1, MIB]: the buffer's size at most */
        ssize_t r = read(fd, buf, want);
        if (r < 0) { err = errno; right = 0; break; }
        if (r == 0 || r > (ssize_t)want) break;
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
    if (chunk <= 0 || chunk > MIB || total < 0) { *first = EINVAL; return; } /* a write never past `buf` */
    int fd = open(path, O_WRONLY);
    if (fd < 0) { *first = errno; return; }
    size_t n = (size_t)chunk; /* in [1, MIB] */
    for (long off = 0; off < total; off += chunk) {
        fill(buf, chunk, off, t);
        ssize_t r = pwrite(fd, buf, n, off);
        if (r > 0) *ok += r;
        if (r != chunk && *first == 0) *first = r < 0 ? errno : -1;
    }
    close(fd);
}
static void op(const char *what, long rc, int err) {
    say("op %s rc=%ld errno=%d", what, rc, err);
}
/* fsync twice, then syncfs twice, each answer under its own name (the four names given) */
static void syncs(const char *path, const char *f1, const char *f2, const char *s1, const char *s2) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) {
        op("open", -1, errno); /* the open's own answer: no fsync to report */
        return;
    }
    long r = -1;
    errno = 0;
    r = fd >= 0 ? fsync(fd) : -1;
    op(f1, r, r ? errno : 0);
    errno = 0;
    r = fd >= 0 ? fsync(fd) : -1;
    op(f2, r, r ? errno : 0);
    errno = 0;
    r = fd >= 0 ? syncfs_call(fd) : -1;
    op(s1, r, r ? errno : 0);
    errno = 0;
    r = fd >= 0 ? syncfs_call(fd) : -1;
    op(s2, r, r ? errno : 0);
    if (fd >= 0) close(fd);
}
/* /proc/pax-io's io-given-up lines, each printed as `<tag> <line>` (read into `buf`, which is MIB long) */
static void proc_given(const char *tag) {
    int fd = open("/proc/pax-io", O_RDONLY);
    long n = 0;
    while (fd >= 0 && n >= 0 && n < MIB - 1) {
        size_t want = (size_t)(MIB - 1 - n); /* n in [0, MIB - 1), so want in [1, MIB - 1] */
        ssize_t r = read(fd, buf + n, want);
        if (r <= 0 || r > (ssize_t)want) break;
        n += r;
    }
    if (fd >= 0) close(fd);
    if (n < 0 || n > MIB - 1) n = 0;
    buf[n] = 0;
    int seen = 0;
    long at = 0;
    while (at < n) {
        long end = at;
        while (end < n && buf[end] != '\n') ++end;
        buf[end] = 0;
        if (end - at >= 12 && !memcmp(buf + at, "io-given-up ", 12)) {
            printf("\n%s %s\n", tag, buf + at);
            seen = 1;
        }
        at = end + 1;
    }
    if (!seen) printf("\n%s io-given-up none\n", tag);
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
    long ok = 0, t0 = 0;
    int first = 0;
    if (!strcmp(scn, "hello")) {
        say("hello");
        return 0;
    }
    if (!strcmp(scn, "count")) {
        rewrite("/m/f", 256 * KIB, 256 * KIB, 'c', &ok, &first);
        say("wrote bytes=%ld errno=%d", ok, first);
        t0 = now_ms();
        int fd = open("/m/f", O_RDONLY);
        if (fd < 0) {
            op("open0", -1, errno);
        } else {
            errno = 0;
            long r = fsync(fd); /* the write tried now: its refusal's turn is this one */
            op("fsync0", r, r ? errno : 0);
            close(fd);
        }
        until(now_ms(), 7500);
        proc_given("PROC-EARLY");
        until(t0, 26000);
        read_back("other", "/other/r1", '1', t0);
        syncs("/m/f", "fsync1", "fsync2", "syncfs1", "syncfs2");
        proc_given("PROC");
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
        if (fd < 0) {
            op("open", -1, errno); /* the open's own answer: no fsync to report */
        } else {
            errno = 0;
            long r = fsync(fd);
            op("fsync1", r, r ? errno : 0);
            close(fd);
        }
        proc_given("PROC");
    } else if (!strcmp(scn, "meta")) {
        rewrite("/m/f", 256 * KIB, 256 * KIB, 'c', &ok, &first);
        say("wrote bytes=%ld errno=%d", ok, first);
        t0 = now_ms();
        int fd = open("/m/f", O_RDONLY);
        if (fd < 0) {
            op("open0", -1, errno);
        } else {
            errno = 0;
            long r = fsync(fd); /* the data lands; the inode's block is refused */
            op("fsync0", r, r ? errno : 0);
            close(fd);
        }
        until(t0, 26000);
        read_back("other", "/other/r1", '1', t0);
        errno = 0;
        int nfd = open("/m/new", O_CREAT | O_EXCL | O_WRONLY, 0644);
        op("create", nfd < 0 ? -1 : 0, nfd < 0 ? errno : 0);
        if (nfd >= 0) close(nfd);
        errno = 0;
        int wfd = open("/m/f", O_WRONLY);
        op("openw", wfd < 0 ? -1 : 0, wfd < 0 ? errno : 0);
        if (wfd >= 0) {
            fill(buf, 4096, 0, 'm');
            errno = 0;
            ssize_t w = pwrite(wfd, buf, 4096, 0);
            op("write", w < 0 ? -1 : (long)w, w < 0 ? errno : 0);
            close(wfd);
        }
        syncs("/m/f", "fsync1", "fsync2", "syncfs1", "syncfs2");
        proc_given("PROC");
    } else if (!strcmp(scn, "passing")) {
        rewrite("/m/f", 256 * KIB, 256 * KIB, 'p', &ok, &first);
        say("wrote bytes=%ld errno=%d", ok, first);
        t0 = now_ms();
        until(t0, 12000);
        syncs("/m/f", "latefsync1", "latefsync2", "latesyncfs1", "latesyncfs2");
        proc_given("PROC");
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
        /* 4 MiB of the healthy disk read three times through the 2 MiB cache: the clock hand passes d's committed
           block and writes it home, which the disk refuses, long before the halt's checkpoint would, and meets it
           again on its later sweeps (giveup.py's TWICE counts the refusals that follow). /other is unmounted and
           mounted again between passes: a second read of a file is the page cache's and never reaches the buffer
           cache, so without it the hand sweeps once (measured: 1050 misses, 539 taken back, a cache of 512) */
        static const char *const names[3][4] = {{"cycle0", "cycle1", "cycle3", "cycle4"},
                                                 {"again0", "again1", "again3", "again4"},
                                                 {"third0", "third1", "third3", "third4"}};
        for (int pass = 0; pass < 3; pass++) {
            read_back(names[pass][0], "/other/r0", '0', t0);
            read_back(names[pass][1], "/other/r1", '1', t0);
            read_back(names[pass][2], "/other/r3", '3', t0);
            read_back(names[pass][3], "/other/rmap", 'u', t0);
            if (pass < 2) {
                errno = 0;
                long u = umount("/other");
                int ue = u ? errno : 0;
                errno = 0;
                long m = mount("/dev/vdb", "/other", "ext2", 0, NULL);
                say("remount other umount=%ld errno=%d mount=%ld errno=%d", u, ue, m, m ? errno : 0);
            }
        }
        until(t0, 26000);
        proc_given("PROC");
    } else if (!strcmp(scn, "rename") || !strcmp(scn, "unlink")) {
        t0 = now_ms();
        errno = 0;
        long r = scn[0] == 'r' ? rename("/m/d/b", "/m/d/a") : unlink("/m/d/g");
        op(scn, r, r ? errno : 0);
        int dfd = open("/m/d", O_RDONLY | O_DIRECTORY);
        errno = 0;
        r = dfd >= 0 ? fsync(dfd) : -1;
        op("fsync1", r, r ? errno : 0);
        errno = 0;
        r = dfd >= 0 ? syncfs_call(dfd) : -1;
        op("syncfs1", r, r ? errno : 0);
        if (dfd >= 0) close(dfd);
        until(t0, 26000);
    } else if (!strcmp(scn, "data")) {
        t0 = now_ms();
        int nfd = open("/m/d/new", O_CREAT | O_EXCL | O_WRONLY, 0644);
        long w = nfd >= 0 ? write(nfd, "n\n", 2) : -1;
        errno = 0;
        long r = w == 2 ? fsync(nfd) : -1;
        op("fsync0", r, r ? errno : 0);
        if (nfd >= 0) close(nfd);
        int fd = open("/m/f", O_WRONLY);
        fill(buf, 4096, 0, 'd');
        w = fd >= 0 ? pwrite(fd, buf, 4096, 0) : -1;
        errno = 0;
        r = w == 4096 ? fsync(fd) : -1;
        op("fsync1", r, r ? errno : 0);
        if (fd >= 0) close(fd);
        errno = 0;
        r = unlink("/m/d/new");
        op("data", r, r ? errno : 0);
        int dfd = open("/m/d", O_RDONLY | O_DIRECTORY);
        errno = 0;
        r = dfd >= 0 ? fsync(dfd) : -1;
        op("fsyncdir", r, r ? errno : 0);
        errno = 0;
        r = dfd >= 0 ? syncfs_call(dfd) : -1;
        op("syncfs1", r, r ? errno : 0);
        if (dfd >= 0) close(dfd);
        until(t0, 26000);
    } else if (!strcmp(scn, "going") || !strcmp(scn, "gone")) {
        int small = !strcmp(scn, "gone");
        t0 = now_ms();
        errno = 0;
        long r = 0, w = 0;
        if (!small) {
            int nfd = open("/m/d/new", O_CREAT | O_EXCL | O_WRONLY, 0644);
            w = nfd >= 0 ? write(nfd, "n\n", 2) : -1;
            r = w == 2 ? fsync(nfd) : -1;
            op("fsync0", r, r ? errno : 0);
            if (nfd >= 0) close(nfd);
        }
        int fd = open("/m/d/go", O_CREAT | O_EXCL | O_WRONLY, 0644);
        long left = small ? 8 * KIB : 1300 * KIB;
        fill(buf, small ? 8 * KIB : 64 * KIB, 0, 'd');
        while (fd >= 0 && left > 0) {
            long n = left < 64 * KIB ? left : 64 * KIB;
            w = write(fd, buf, (size_t)n);
            if (w <= 0) break;
            left -= w;
        }
        errno = 0;
        r = fd >= 0 ? fsync(fd) : -1;
        op("fsync1", r, r ? errno : 0);
        if (fd >= 0) close(fd);
        errno = 0;
        r = unlink(small ? "/m/d/g" : "/m/d/new");
        int first = r ? errno : 0;
        errno = 0;
        long r2 = unlink("/m/d/go");
        op(scn, r ? r : r2, r ? first : r2 ? errno : 0);
        int dfd = open("/m/d", O_RDONLY | O_DIRECTORY);
        errno = 0;
        r = dfd >= 0 ? syncfs_call(dfd) : -1;
        op("syncfs1", r, r ? errno : 0);
        if (dfd >= 0) close(dfd);
        until(t0, 26000);
    } else if (!strcmp(scn, "names")) {
        static const char *const names[4] = {"a", "b", "g", "new"};
        for (int i = 0; i < 4; i++) {
            char path[16], b[8] = {0};
            snprintf(path, sizeof(path), "/m/d/%s", names[i]);
            errno = 0;
            int fd = open(path, O_RDONLY);
            int err = fd < 0 ? errno : 0;
            long n = -1;
            if (fd >= 0) {
                errno = 0;
                n = read(fd, b, sizeof(b) - 1);
                if (n < 0) err = errno;
                close(fd);
            }
            /* a file's own bytes: a name's letter and a newline, whichever file the name holds now */
            int right = n == 2 && b[1] == '\n' && b[0] >= 'a' && b[0] <= 'z';
            say("name %s open=%d errno=%d right=%d", names[i], fd < 0 ? -1 : 0, err, right);
        }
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
