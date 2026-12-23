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

#define NC 14
static const char *cname[NC] = {"lookups", "find-blocks", "list-blocks", "hits", "candidates", "false", "seeded",
                                "discards", "drops", "evictions", "refused", "eio", "pages", "peak-pages"};

static int counters(unsigned long long *c) {
    char buf[1024];
    int fd = open("/proc/pax-io", O_RDONLY);
    if (fd < 0) return -1;
    ssize_t n = read(fd, buf, sizeof buf - 1);
    close(fd);
    if (n <= 0) return -1;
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
        unsigned long long d = (k >= 12) ? b[k] : b[k] - a[k]; /* pages, peak-pages: as they stand */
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
    int ok = counters(c0) == 0;
    long long t0 = now_ms();
    int fd = open(dir, O_RDONLY | O_DIRECTORY);
    if (fd < 0) {
        printf("DH full %s open errno=%d\n", dir, errno);
        return;
    }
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
            if (n % 10000 == 0) {
                printf("DH full %s at=%zu ms=%lld\n", dir, n, now_ms() - t0);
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

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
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
