/* tests/mpx6-ext2.d/dirhint.c: the guest's side of dirhint.py (large directories: listing, lookups, kernel/ext2's
 * directory counters). `dirhint PLAN [ARG...]`, run from /etc/pax-run; every line it prints starts `DH `:
 *
 *   DH io <stage> <counter>=<n> ...          /proc/pax-io's ext2-dir line, as read at <stage>
 *   DH <check> <key>=<value> ...             a check's results (dirhint.py's rows judge them)
 *   DH DONE                                  the plan ran to its end
 *
 * Plans:
 *   full DIR CAP_S [DIR CAP_S ...]   each DIR: getdents64 to the end, and after each batch fstatat(dirfd, name,
 *                                    AT_SYMLINK_NOFOLLOW) of the batch's names (the inode and type must be the
 *                                    entry's); then names, duplicates, mismatches, a digest of the sorted
 *                                    `name inode type` lines (FNV-1a 64), the milliseconds, and the counters' deltas.
 *                                    A DIR whose pass outlives CAP_S seconds stops there (`stopped=1`).
 *   stat DIR NAME CHECK              one fstatat, its answer and the counters' deltas, as CHECK.
 *   change A B                       the read-write receipts in A and B (dirhint.py's header).
 *   late DIR NAME FILL               flip blkdebug (a write of /dev/vda's last 4 KiB block), read FILL to the end so the
 *                                    cache gives the volume's blocks back, then stat NAME and an absent name.
 * A plan is a list: `dirhint full /mnt/a 600 then stat /mnt/a x miss then ...` runs each in turn.
 * `dirhint readio FILE` (dirhint.py's selftest, on the host): FILE read as /proc/pax-io, its counters printed as
 * `DH readio <counter>=<n> ...`, or `DH readio missing=1`.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

#ifndef SYS_getdents64
#define SYS_getdents64 217 /* x86-64's; for the selftest's host build */
#endif

#define NC 15
static const char *cname[NC] = {"lookups", "find-blocks", "list-blocks", "hits", "candidates", "false", "seeded",
                                "discards", "drops", "evictions", "refused", "eio", "pages", "peak-pages",
                                "moved"};

static const char *io_file = "/proc/pax-io";

/* The ext2-dir line's counters from /proc/pax-io, read whole (it is one page, and the block counters' lines come
 * first): 0, or -1 when the file or a counter is missing. */
static int counters(unsigned long long *c) {
    static char buf[4097];
    int fd = open(io_file, O_RDONLY);
    if (fd < 0) return -1;
    size_t n = 0;
    while (n < sizeof buf - 1) {
        ssize_t k = read(fd, buf + n, sizeof buf - 1 - n);
        if (k <= 0) break;
        n += (size_t)k;
    }
    close(fd);
    if (n == 0) return -1;
    buf[n] = 0;
    char *p = strstr(buf, "ext2-dir ");
    if (!p) return -1;
    for (int k = 0; k < NC; k++) {
        char key[32];
        snprintf(key, sizeof key, " %s ", cname[k]);
        char *q = strstr(p, key);
        if (!q) return -1;
        c[k] = strtoull(q + strlen(key), NULL, 10);
    }
    return 0;
}

static void delta(const char *check, const unsigned long long *a, const unsigned long long *b, int ok) {
    printf("DH %s delta", check);
    if (!ok) {
        printf(" missing=1\n");
        return;
    }
    for (int k = 0; k < NC; k++) {
        unsigned long long d = (k == 12 || k == 13) ? b[k] : b[k] - a[k]; /* pages, peak-pages: as they stand */
        printf(" %s=%llu", cname[k], d);
    }
    printf("\n");
}

static long long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

struct ent { char *name; unsigned long long ino; unsigned type; };
static int bycmp(const void *a, const void *b) {
    return strcmp(((const struct ent *)a)->name, ((const struct ent *)b)->name);
}
static unsigned dtype_of(mode_t m) {
    switch (m & S_IFMT) {
    case S_IFREG: return DT_REG;
    case S_IFDIR: return DT_DIR;
    case S_IFLNK: return DT_LNK;
    case S_IFCHR: return DT_CHR;
    case S_IFBLK: return DT_BLK;
    case S_IFIFO: return DT_FIFO;
    case S_IFSOCK: return DT_SOCK;
    }
    return DT_UNKNOWN;
}

static void full(const char *dir, long cap_s) {
    unsigned long long c0[NC], c1[NC];
    int fd = open(dir, O_RDONLY | O_DIRECTORY); /* before the counters: its own lookup is its parent's */
    if (fd < 0) {
        printf("DH full %s open errno=%d\n", dir, errno);
        return;
    }
    int ok = counters(c0) == 0;
    long long t0 = now_ms(), said = t0;
    size_t cap = 1024, n = 0;
    struct ent *e = malloc(cap * sizeof *e);
    static char buf[32768];
    long mism = 0, staterr = 0;
    int stopped = 0, gerr = 0;
    for (;;) {
        long r = syscall(SYS_getdents64, fd, buf, sizeof buf);
        if (r < 0) { gerr = errno; break; }
        if (r == 0) break;
        for (long off = 0; off < r;) {
            struct { uint64_t ino; int64_t off; unsigned short reclen; unsigned char type; char name[]; } *d =
                (void *)(buf + off);
            off += d->reclen;
            if (!strcmp(d->name, ".") || !strcmp(d->name, "..")) continue;
            if (n == cap) { cap *= 2; e = realloc(e, cap * sizeof *e); }
            e[n].name = strdup(d->name);
            e[n].ino = d->ino;
            e[n].type = d->type;
            struct stat st;
            if (fstatat(fd, d->name, &st, AT_SYMLINK_NOFOLLOW) != 0) {
                staterr++;
                if (staterr <= 3) printf("DH full %s staterr name=%s errno=%d\n", dir, d->name, errno);
            } else if (st.st_ino != d->ino || dtype_of(st.st_mode) != d->type) {
                mism++;
                if (mism <= 3) printf("DH full %s mismatch name=%s ino=%llu/%llu\n", dir, d->name,
                                      (unsigned long long)st.st_ino, (unsigned long long)d->ino);
            }
            n++;
            /* a line at least every 1,000 names and every 20 s, so a slow pass is never silent for long */
            if (n % 1000 == 0 || now_ms() - said >= 20000) {
                said = now_ms();
                printf("DH full %s at=%zu ms=%lld\n", dir, n, said - t0);
                fflush(stdout);
            }
        }
        if (now_ms() - t0 > cap_s * 1000) { stopped = 1; break; }
    }
    long long ms = now_ms() - t0;
    close(fd);
    qsort(e, n, sizeof *e, bycmp);
    uint64_t h = 1469598103934665603ULL;
    long dups = 0;
    for (size_t i = 0; i < n; i++) {
        char line[512];
        int m = snprintf(line, sizeof line, "%s %llu %u\n", e[i].name, e[i].ino, e[i].type);
        for (int k = 0; k < m; k++) { h ^= (unsigned char)line[k]; h *= 1099511628211ULL; }
        if (i > 0 && !strcmp(e[i].name, e[i - 1].name)) dups++;
        free(e[i].name);
    }
    free(e);
    ok = ok && counters(c1) == 0;
    printf("DH full %s names=%zu dups=%ld mismatch=%ld staterr=%ld getdents=%d stopped=%d ms=%lld digest=%016llx\n",
           dir, n, dups, mism, staterr, gerr, stopped, ms, (unsigned long long)h);
    char check[300];
    snprintf(check, sizeof check, "full %s", dir);
    delta(check, c0, c1, ok);
    fflush(stdout);
}

static int stat_one(const char *dir, const char *name, const char *check, unsigned long long *ino) {
    unsigned long long c0[NC], c1[NC];
    int fd = open(dir, O_RDONLY | O_DIRECTORY);
    if (fd < 0) {
        printf("DH %s open errno=%d\n", check, errno);
        return -1;
    }
    int ok = counters(c0) == 0;
    struct stat st;
    int r = fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW);
    int er = r ? errno : 0;
    ok = ok && counters(c1) == 0;
    close(fd);
    printf("DH %s rc=%d errno=%d ino=%llu\n", check, r, er, r ? 0ULL : (unsigned long long)st.st_ino);
    delta(check, c0, c1, ok);
    fflush(stdout);
    if (ino) *ino = r ? 0 : st.st_ino;
    return r ? -er : 0;
}

static void io(const char *stage) {
    unsigned long long c[NC];
    if (counters(c) != 0) { printf("DH io %s missing=1\n", stage); return; }
    printf("DH io %s", stage);
    for (int k = 0; k < NC; k++) printf(" %s=%llu", cname[k], c[k]);
    printf("\n");
    fflush(stdout);
}

static void change(const char *a, const char *b) {
    char p1[256], p2[256], q[256];
    unsigned long long c0[NC], c1[NC], ino1 = 0, ino2 = 0, inoc = 0, inor = 0;
    full(a, 120);
    snprintf(p1, sizeof p1, "%s/n000100", a);
    stat_one(a, "n000100", "change-warm", &ino1);
    int ok = counters(c0) == 0;
    int r = unlink(p1);
    ok = ok && counters(c1) == 0;
    printf("DH change-unlink rc=%d errno=%d\n", r, r ? errno : 0);
    delta("change-unlink", c0, c1, ok);
    stat_one(a, "n000100", "change-gone", NULL);
    int fd = open(p1, O_CREAT | O_EXCL | O_WRONLY, 0644);
    struct stat st;
    if (fd >= 0 && fstat(fd, &st) == 0) inoc = st.st_ino;
    if (fd >= 0) close(fd);
    printf("DH change-create fd=%d ino=%llu\n", fd >= 0 ? 0 : -1, inoc);
    stat_one(a, "n000100", "change-again", &ino2);
    full(b, 120);
    full(a, 120); /* both listed just before the rename, so both hold hints whatever lookups do */
    snprintf(p2, sizeof p2, "%s/n000200", a);
    snprintf(q, sizeof q, "%s/m000200", b);
    stat_one(a, "n000200", "change-before", &inor);
    ok = counters(c0) == 0;
    r = rename(p2, q);
    ok = ok && counters(c1) == 0;
    printf("DH change-rename rc=%d errno=%d ino=%llu\n", r, r ? errno : 0, inor);
    delta("change-rename", c0, c1, ok);
    stat_one(a, "n000200", "change-from", NULL);
    stat_one(b, "m000200", "change-to", NULL);
    full(a, 120);
    full(b, 120);
    sync();
    (void)ino1;
    (void)ino2;
}

static void late(const char *dir, const char *name, const char *fill) {
    full(dir, 120);
    int fd = open("/dev/vda", O_WRONLY);
    off_t end = fd >= 0 ? lseek(fd, 0, SEEK_END) : -1;
    static char z[4096];
    ssize_t w = (fd >= 0 && end >= 4096) ? pwrite(fd, z, sizeof z, end - 4096) : -1;
    if (fd >= 0) { fsync(fd); close(fd); }
    printf("DH late-flip wrote=%zd\n", w);
    long long total = 0;
    int f = open(fill, O_RDONLY);
    static char big[65536];
    ssize_t k;
    while (f >= 0 && (k = read(f, big, sizeof big)) > 0) total += k;
    if (f >= 0) close(f);
    printf("DH late-evict read=%lld\n", total);
    stat_one(dir, name, "late-hit", NULL);
    stat_one(dir, "absent-x9", "late-miss", NULL);
}

/* race A B ROUNDS: a writer process creates A/c<k> each round, then removes A/c<k-4> (an unlink when k-4 is even, a
 * rename to B/r<k-4> when odd), pausing 3 ms after each creation and each removal; it records each created inode and its progress in
 * /tmp/race.prog (created, removed, then the inodes), each word written after its call returned. The reader lists A
 * (every stable name s<i> exactly once) and looks up recent churn names, reading the progress before and after each
 * lookup: a name removed before the lookup began must answer ENOENT; one created before it began and not removed
 * after it ended must answer its recorded inode; anything else is not judged. Stable names must keep their inodes. */
#include <sys/wait.h>
static uint64_t prog_word(int fd, long i) {
    uint64_t x = 0;
    if (pread(fd, &x, sizeof x, i * 8) != (ssize_t)sizeof x) return 0;
    return x;
}
static void race(const char *a, const char *b, long rounds) {
    unlink("/tmp/race.prog");
    int pf = open("/tmp/race.prog", O_CREAT | O_RDWR, 0644);
    uint64_t z = 0;
    for (long i = 0; i < rounds + 3; i++) (void)!pwrite(pf, &z, sizeof z, i * 8);
    const long GOING = 2 + rounds; /* the removal begun: written before the call, as `removed` is after it */
    pid_t w = fork();
    if (w == 0) {
        char p[256], q[256];
        long errs = 0; /* a call that failed: the run judges nothing it cannot trust (the exit status) */
        for (long k = 0; k < rounds; k++) {
            snprintf(p, sizeof p, "%s/c%05ld", a, k);
            int fd = open(p, O_CREAT | O_EXCL | O_WRONLY, 0644);
            struct stat st;
            uint64_t ino = (fd >= 0 && fstat(fd, &st) == 0) ? st.st_ino : 0;
            if (fd >= 0) close(fd);
            if (ino == 0) errs++;
            (void)!pwrite(pf, &ino, sizeof ino, (2 + k) * 8);
            uint64_t c = k + 1;
            (void)!pwrite(pf, &c, sizeof c, 0);
            struct timespec t3 = {0, 3000000};
            nanosleep(&t3, NULL); /* the reader meets the new name, and may make hints, before the removal */
            if (k >= 4) {
                long j = k - 4;
                snprintf(p, sizeof p, "%s/c%05ld", a, j);
                snprintf(q, sizeof q, "%s/r%05ld", b, j);
                uint64_t g = j + 1;
                (void)!pwrite(pf, &g, sizeof g, GOING * 8);
                if ((j % 2 == 0 ? unlink(p) : rename(p, q)) != 0) errs++;
                if (j % 50 == 0) {
                    /* a held window: the name gone and its removal not yet said, 20 ms (the reader must not judge it) */
                    struct timespec h = {0, 20000000};
                    nanosleep(&h, NULL);
                }
                uint64_t r = j + 1;
                (void)!pwrite(pf, &r, sizeof r, 8);
                nanosleep(&t3, NULL); /* and looks up the removed name before the next creation */
            }
        }
        _exit(errs > 255 ? 255 : (int)errs);
    }
    int fd = open(a, O_RDONLY | O_DIRECTORY);
    long stale = 0, lost = 0, unknown = 0, held = 0, heldgone = 0;
    long checked = 0, wrong = 0, passes = 0, missing = 0, dupl = 0, stablebad = 0, nstable = 0;
    static unsigned long long sino[100000];
    static unsigned char seen[100000];
    int status = 0;
    while (waitpid(w, &status, WNOHANG) == 0) {
        memset(seen, 0, sizeof seen);
        lseek(fd, 0, SEEK_SET);
        static char buf[32768];
        long r;
        while ((r = syscall(SYS_getdents64, fd, buf, sizeof buf)) > 0) {
            for (long off = 0; off < r;) {
                struct { uint64_t ino; int64_t off; unsigned short reclen; unsigned char type; char name[]; } *d =
                    (void *)(buf + off);
                off += d->reclen;
                if (d->name[0] == 's') {
                    long i = atol(d->name + 1);
                    if (i >= 0 && i < 100000) {
                        if (seen[i]++) dupl++;
                        if (passes == 0) { sino[i] = d->ino; if (i + 1 > nstable) nstable = i + 1; }
                        else if (sino[i] != d->ino) stablebad++;
                    }
                }
            }
        }
        if (passes > 0) for (long i = 0; i < nstable; i++) if (!seen[i]) missing++;
        passes++;
        uint64_t c0 = prog_word(pf, 0);
        for (long j = (long)c0 - 8; j < (long)c0; j++) {
            if (j < 0) continue;
            uint64_t ca = prog_word(pf, 0), ra = prog_word(pf, 1);
            char n[32];
            snprintf(n, sizeof n, "c%05ld", j);
            struct stat st;
            int rc = fstatat(fd, n, &st, AT_SYMLINK_NOFOLLOW);
            int er = rc ? errno : 0;
            uint64_t gb = prog_word(pf, 2 + rounds), rb = prog_word(pf, 1), ino = prog_word(pf, 2 + j);
            if ((uint64_t)j < ra) {
                checked++;
                if (rc == 0 || er != ENOENT) { wrong++; stale++; if (wrong <= 3) printf("DH race stale name=%s rc=%d errno=%d ino=%llu\n", n, rc, er, rc ? 0ULL : (unsigned long long)st.st_ino); }
            } else if ((uint64_t)j < gb && (uint64_t)j >= rb) {
                held++; /* its removal had begun by the lookup's end: either answer is right, none judged */
                if (rc != 0 && er == ENOENT) heldgone++; /* what a judge reading only `removed` would call lost */
            } else if ((uint64_t)j < ca && (uint64_t)j >= gb && ino == 0) {
                unknown++; /* its creation failed: nothing to judge (the writer's exit says so) */
            } else if ((uint64_t)j < ca && (uint64_t)j >= gb) {
                checked++;
                if (rc != 0 || st.st_ino != ino) { wrong++; lost++; if (wrong <= 3) printf("DH race lost name=%s rc=%d errno=%d ino=%llu want=%llu\n", n, rc, er, rc ? 0ULL : (unsigned long long)st.st_ino, (unsigned long long)ino); }
            }
            (void)rb;
        }
        long i = passes % (nstable ? nstable : 1);
        char sn[32];
        snprintf(sn, sizeof sn, "s%06ld", i);
        struct stat st;
        if (nstable && (fstatat(fd, sn, &st, AT_SYMLINK_NOFOLLOW) != 0 || st.st_ino != sino[i])) stablebad++;
    }
    close(fd);
    printf("DH race rounds=%ld passes=%ld checked=%ld wrong=%ld stale=%ld lost=%ld unknown=%ld held=%ld heldgone=%ld "
           "stable=%ld missing=%ld dups=%ld stablebad=%ld writer=%d\n", rounds, passes, checked, wrong, stale, lost, unknown, held,
           heldgone,
           nstable, missing, dupl, stablebad, WIFEXITED(status) ? WEXITSTATUS(status) : -1);
    fflush(stdout);
    close(pf);
}

/* evict DIR FILL OTHER...: DIR's full pass, broken after half its names by a listing of each OTHER directory (more
 * than the volume's hint slots: DIR's slot is evicted) and a read of FILL to its end (the cache gives the directory's
 * blocks back); then the pass goes on. Prints as `full` does, as check `evict DIR`. */
static void evict(const char *dir, const char *fill, char **others, int nothers) {
    unsigned long long c0[NC], c1[NC];
    int fd = open(dir, O_RDONLY | O_DIRECTORY); /* before the counters, as `full` */
    if (fd < 0) { printf("DH evict %s open errno=%d\n", dir, errno); return; }
    int ok = counters(c0) == 0;
    static char buf[32768];
    size_t cap = 1024, n = 0;
    struct ent *e = malloc(cap * sizeof *e);
    long mism = 0, staterr = 0, broke = 0;
    for (;;) {
        long r = syscall(SYS_getdents64, fd, buf, sizeof buf);
        if (r <= 0) break;
        for (long off = 0; off < r;) {
            struct { uint64_t ino; int64_t off; unsigned short reclen; unsigned char type; char name[]; } *d =
                (void *)(buf + off);
            off += d->reclen;
            if (!strcmp(d->name, ".") || !strcmp(d->name, "..")) continue;
            if (n == cap) { cap *= 2; e = realloc(e, cap * sizeof *e); }
            e[n].name = strdup(d->name); e[n].ino = d->ino; e[n].type = d->type;
            struct stat st;
            if (fstatat(fd, d->name, &st, AT_SYMLINK_NOFOLLOW) != 0) staterr++;
            else if (st.st_ino != d->ino || dtype_of(st.st_mode) != d->type) mism++;
            n++;
        }
        if (!broke && n >= 4000) {
            broke = 1;
            unsigned long long cm[NC];
            for (int k = 0; k < nothers; k++) full(others[k], 120);
            int f = open(fill, O_RDONLY);
            static char big[65536];
            long long total = 0;
            ssize_t k;
            while (f >= 0 && (k = read(f, big, sizeof big)) > 0) total += k;
            if (f >= 0) close(f);
            int okm = counters(cm) == 0;
            printf("DH evict-mid at=%zu read=%lld\n", n, total);
            delta("evict-mid", c0, cm, okm && ok);
        }
    }
    close(fd);
    qsort(e, n, sizeof *e, bycmp);
    uint64_t h = 1469598103934665603ULL;
    long dups = 0;
    for (size_t i = 0; i < n; i++) {
        char line[512];
        int m = snprintf(line, sizeof line, "%s %llu %u\n", e[i].name, e[i].ino, e[i].type);
        for (int k = 0; k < m; k++) { h ^= (unsigned char)line[k]; h *= 1099511628211ULL; }
        if (i > 0 && !strcmp(e[i].name, e[i - 1].name)) dups++;
        free(e[i].name);
    }
    free(e);
    ok = ok && counters(c1) == 0;
    printf("DH evict %s names=%zu dups=%ld mismatch=%ld staterr=%ld broke=%ld digest=%016llx\n", dir, n, dups, mism,
           staterr, broke, (unsigned long long)h);
    char check[300];
    snprintf(check, sizeof check, "evict %s", dir);
    delta(check, c0, c1, ok);
    fflush(stdout);
}

/* reuse PARENT N: PARENT/x made with N names and listed (its hints made), a hit in it; then every name unlinked and x
 * removed (`reuse-rmdir`: its hints must be let go); a sync, so x's inode is free on the disk; then PARENT/y made (the
 * lowest free inode: x's number again) with N other names, and its first lookup (`reuse-cold`: no hint of x's). */
static void reuse(const char *parent, long n) {
    char x[256], y[256], p[320];
    unsigned long long c0[NC], c1[NC], inox = 0, inoy = 0, inom = 0;
    struct stat st;
    snprintf(x, sizeof x, "%s/x", parent);
    snprintf(y, sizeof y, "%s/y", parent);
    if (mkdir(x, 0755) == 0 && stat(x, &st) == 0) inox = st.st_ino;
    for (long i = 0; i < n; i++) {
        snprintf(p, sizeof p, "%s/n%06ld", x, i);
        int fd = open(p, O_CREAT | O_EXCL | O_WRONLY, 0644);
        if (fd >= 0) close(fd);
    }
    full(x, 120);
    stat_one(x, "n000010", "reuse-warm", NULL);
    int ok = counters(c0) == 0;
    long bad = 0;
    for (long i = 0; i < n; i++) {
        snprintf(p, sizeof p, "%s/n%06ld", x, i);
        if (unlink(p) != 0) bad++;
    }
    int r = rmdir(x);
    ok = ok && counters(c1) == 0;
    printf("DH reuse-rmdir rc=%d errno=%d unlinkerr=%ld\n", r, r ? errno : 0, bad);
    delta("reuse-rmdir", c0, c1, ok);
    sync();
    if (mkdir(y, 0755) == 0 && stat(y, &st) == 0) inoy = st.st_ino;
    for (long i = 0; i < n; i++) {
        snprintf(p, sizeof p, "%s/m%06ld", y, i);
        int fd = open(p, O_CREAT | O_EXCL | O_WRONLY, 0644);
        if (fd >= 0 && i == 10 && fstat(fd, &st) == 0) inom = st.st_ino;
        if (fd >= 0) close(fd);
    }
    printf("DH reuse-made x=%llu y=%llu m=%llu\n", inox, inoy, inom);
    stat_one(y, "m000010", "reuse-cold", NULL);
    sync();
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc == 3 && !strcmp(argv[1], "readio")) {
        unsigned long long c[NC];
        io_file = argv[2];
        if (counters(c) != 0) {
            printf("DH readio missing=1\n");
            return 1;
        }
        printf("DH readio");
        for (int k = 0; k < NC; k++) printf(" %s=%llu", cname[k], c[k]);
        printf("\n");
        return 0;
    }
    printf("DH start\n");
    io("start");
    int i = 1;
    while (i < argc) {
        const char *p = argv[i++];
        if (!strcmp(p, "then")) continue;
        if (!strcmp(p, "full")) {
            while (i + 1 < argc && strcmp(argv[i], "then")) { full(argv[i], atol(argv[i + 1])); i += 2; }
        } else if (!strcmp(p, "stat") && i + 2 < argc) {
            stat_one(argv[i], argv[i + 1], argv[i + 2], NULL);
            i += 3;
        } else if (!strcmp(p, "change") && i + 1 < argc) {
            change(argv[i], argv[i + 1]);
            i += 2;
        } else if (!strcmp(p, "race") && i + 2 < argc) {
            race(argv[i], argv[i + 1], atol(argv[i + 2]));
            i += 3;
        } else if (!strcmp(p, "evict") && i + 1 < argc) {
            int j = i + 2;
            while (j < argc && strcmp(argv[j], "then")) j++;
            evict(argv[i], argv[i + 1], argv + i + 2, j - (i + 2));
            i = j;
        } else if (!strcmp(p, "reuse") && i + 1 < argc) {
            reuse(argv[i], atol(argv[i + 1]));
            i += 2;
        } else if (!strcmp(p, "late") && i + 2 < argc) {
            late(argv[i], argv[i + 1], argv[i + 2]);
            i += 3;
        } else {
            printf("DH usage plan=%s\n", p);
            break;
        }
    }
    io("end");
    printf("DH DONE\n");
    return 0;
}
