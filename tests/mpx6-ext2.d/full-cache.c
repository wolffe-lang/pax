/* full-cache: files written faster than their disk takes them (the CF rows; full-cache.py holds every expectation).
 *
 *   full-cache FS copy N     on /mnt, which holds /src: N copies by copy_file_range(2), then N by sendfile(2), each
 *                            call asked for all that is left, until the end or an error; every copy reported whole
 *                            compared with /src; one more copy, and at once every copy unlinked; sync(2), and the
 *                            free blocks beside those before the first copy
 *   full-cache FS delete N   N copies of /src by read(2) and write(2), sync(2) and two seconds of quiet, then the
 *                            unlinks alone; the free blocks as above
 *   full-cache FS again N    /src copied N times by copy_file_range(2) onto /mnt/out, made anew (O_TRUNC) each time,
 *                            from an offset in /src that moves by 104729 bytes a round, and unlinked after each: how
 *                            many rounds met an error or a short count, and the first of each
 *   full-cache FS map M      /m made M MiB long by ftruncate(2) (a hole), every page of it written through a shared
 *                            mapping, msync(2), fsync(2), and what they answered; then it waits for the power cut
 *
 *   full-cache FS nospace M  the same after /fill has taken every block of the volume
 *
 * It mounts /dev/vda at /mnt as FS itself, so the same program is Linux's first process. Lines begin with `CF `.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/sendfile.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <termios.h>
#include <unistd.h>

static char a[1 << 16], b[1 << 16];
static char path[64];

static const char *name(int k) { snprintf(path, sizeof path, "/mnt/c%d", k); return path; }

static long long blocks_free(void) {
    struct statfs s;
    return statfs("/mnt", &s) == 0 ? (long long)s.f_bfree : -1;
}

/* The reservations that waited under PAX's kernel lock for a full cache, since the boot; -1 where nothing counts them. */
static long long full_waits(void) {
    static char text[8192];
    int fd = open("/proc/pax-io", O_RDONLY);
    if (fd < 0) return -1;
    size_t n = 0;
    ssize_t r;
    while (n < sizeof text - 1 && (r = read(fd, text + n, sizeof text - 1 - n)) > 0) n += (size_t)r;
    close(fd);
    text[n] = 0;
    char *p = strstr(text, " full-wait ");
    return p ? atoll(p + 11) : -1;
}

static int same(const char *x, const char *y) {
    int f = open(x, O_RDONLY), g = open(y, O_RDONLY), ok = f >= 0 && g >= 0;
    while (ok) {
        ssize_t n = read(f, a, sizeof a), m = 0;
        while (n > 0 && m < n) {
            ssize_t r = read(g, b + m, (size_t)(n - m));
            if (r <= 0) break;
            m += r;
        }
        if (n < 0 || m != n || (n > 0 && memcmp(a, b, (size_t)n))) ok = 0;
        else if (n == 0) { ok = read(g, b, 1) == 0; break; }
    }
    if (f >= 0) close(f);
    if (g >= 0) close(g);
    return ok;
}

/* /src to `to`: 0 by copy_file_range, 1 by sendfile, 2 by read and write. The errno; the bytes and calls counted. */
static int copy(const char *to, int by, long long size, long long *done, int *calls) {
    int in = open("/mnt/src", O_RDONLY), out = open(to, O_WRONLY | O_CREAT | O_EXCL, 0644), e = 0;
    *done = 0;
    *calls = 0;
    if (in < 0 || out < 0) e = errno;
    while (!e && *done < size) {
        size_t left = (size_t)(size - *done);
        ssize_t r;
        errno = 0;
        if (by == 0) r = copy_file_range(in, NULL, out, NULL, left, 0);
        else if (by == 1) r = sendfile(out, in, NULL, left);
        else { r = read(in, a, sizeof a); if (r > 0) r = write(out, a, (size_t)r); }
        ++*calls;
        if (r < 0) e = errno;
        else if (r == 0) break;
        else *done += r;
    }
    if (in >= 0) close(in);
    if (out >= 0) close(out);
    return e;
}

static void copies(int n, int quiet) {
    static const char *const by[] = {"copy_file_range", "sendfile", "write"};
    int whole[128] = {0}, all = quiet ? n : 2 * n, bad = 0, calls;
    long long done;
    struct stat st;
    if (stat("/mnt/src", &st) != 0 || all > 128) { printf("CF no-source errno=%d\n", errno); return; }
    sync();
    long long before = blocks_free();
    for (int k = 0; k < all; k++) {
        int how = quiet ? 2 : k >= n;
        int e = copy(name(k), how, st.st_size, &done, &calls);
        whole[k] = !e && done == st.st_size;
        printf("CF copy %d by=%s errno=%d bytes=%lld of=%lld calls=%d\n", k, by[how], e, done, (long long)st.st_size, calls);
        fflush(stdout);
    }
    for (int k = 0; k < all; k++)
        if (whole[k]) printf("CF compare %d %s\n", k, same("/mnt/src", name(k)) ? "equal" : "DIFFERENT");
    if (quiet) {
        sync();
        sleep(2);
    } else {
        int e = copy("/mnt/last", 1, st.st_size, &done, &calls);
        printf("CF last errno=%d bytes=%lld of=%lld\n", e, done, (long long)st.st_size);
        printf("CF full-waits copies=%lld\n", full_waits());
        if (unlink("/mnt/last") != 0) bad++;
    }
    for (int k = 0; k < all; k++)
        if (unlink(name(k)) != 0) bad++;
    sync();
    printf("CF full-waits all=%lld\n", full_waits());
    printf("CF unlinked refused=%d\nCF free before=%lld after=%lld\n", bad, before, blocks_free());
}

static void fill(void) {
    int fd = open("/mnt/fill", O_WRONLY | O_CREAT | O_EXCL, 0644), e = 0;
    long long n = 0;
    ssize_t r = 0;
    for (size_t want = sizeof a; fd >= 0 && want >= 512; want /= 2)
        while ((r = write(fd, a, want)) > 0) n += r;
    if (fd < 0 || r < 0) e = errno;
    if (fd >= 0) close(fd);
    sync();
    printf("CF filled errno=%d bytes=%lld\n", e, n);
}

static void again(int n) {
    struct stat st;
    long long errors = 0, shorts = 0, calls = 0;
    if (stat("/mnt/src", &st) != 0) { printf("CF no-source errno=%d\n", errno); return; }
    sync();
    long long before = blocks_free();
    for (int k = 0; k < n; k++) {
        long long off = (long long)k * 104729 % 1000000, moved = 0, want = st.st_size - off;
        int in = open("/mnt/src", O_RDONLY), out = open("/mnt/out", O_WRONLY | O_CREAT | O_TRUNC, 0644), e = 0, c = 0;
        if (in < 0 || out < 0 || lseek(in, off, SEEK_SET) != off) e = errno;
        while (!e && moved < want) {
            ssize_t r = copy_file_range(in, NULL, out, NULL, (size_t)(want - moved), 0);
            c++;
            if (r < 0) e = errno;
            else if (r == 0) break;
            else moved += r;
        }
        if (in >= 0) close(in);
        if (out >= 0) close(out);
        if (e && errors++ < 8) printf("CF round %d errno=%d start=%lld moved=%lld of=%lld calls=%d\n", k, e, off, moved, want, c);
        if (!e && (c > 1 || moved != want) && shorts++ < 8)
            printf("CF round %d short start=%lld moved=%lld of=%lld calls=%d\n", k, off, moved, want, c);
        calls += c;
        unlink("/mnt/out");
    }
    sync();
    printf("CF again rounds=%d errors=%lld short=%lld calls=%lld\n", n, errors, shorts, calls);
    printf("CF full-waits copies=%lld\n", full_waits());
    printf("CF free before=%lld after=%lld\n", before, blocks_free());
}

static void mapped(size_t len) {
    int fd = open("/mnt/m", O_RDWR | O_CREAT, 0644);
    if (fd < 0 || ftruncate(fd, (off_t)len) != 0) { printf("CF map-failed errno=%d\n", errno); return; }
    unsigned char *p = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) { printf("CF map-failed errno=%d\n", errno); return; }
    for (size_t k = 0; k < len / 4096; k++) memset(p + k * 4096, (int)(k % 251 + 1), 4096);
    errno = 0;
    int e = msync(p, len, MS_SYNC) ? errno : 0;
    errno = 0;
    int f = fsync(fd) ? errno : 0;
    printf("CF full-waits all=%lld\n", full_waits());
    printf("CF synced msync=%d fsync=%d\n", e, f);
    fflush(stdout);
    for (;;) pause();
}

int main(int argc, char **argv) {
    if (argc != 4) { printf("CF usage\nCF end\n"); return 2; }
    if (access("/dev/vda", F_OK) != 0) mount("dev", "/dev", "devtmpfs", 0, NULL);
    if (mount("/dev/vda", "/mnt", argv[1], 0, NULL) != 0) {
        printf("CF mount-failed errno=%d\nCF end\n", errno);
    } else {
        int n = atoi(argv[3]);
        if (!strcmp(argv[2], "nospace")) fill();
        if (!strcmp(argv[2], "map") || !strcmp(argv[2], "nospace")) mapped((size_t)n << 20);
        else if (!strcmp(argv[2], "again")) again(n);
        else copies(n, !strcmp(argv[2], "delete"));
        int u = umount("/mnt");
        printf("CF umount errno=%d\nCF end\n", u ? errno : 0);
    }
    fflush(stdout);
    tcdrain(1); /* as Linux's first process, its end is the machine's */
    return 0;
}
