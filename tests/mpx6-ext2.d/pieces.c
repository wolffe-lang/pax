/* pieces: one copy into a volume whose free space lies in pieces (the FP rows; pieces.py holds every expectation).
 *
 *   pieces FS BYTES  the same, but /mnt/src is read into memory first and written by write(2), BYTES in each call.
 *   pieces FS BYTES over  the same onto a file as long that is there already, whose bytes are all others; nothing of it may be left.
 *   pieces FS   /mnt/src copied to /mnt/out by copy_file_range(2), asked for all that is left until it is there, then
 *               fsync(2). Meanwhile one process asks getppid(2) over and over and keeps the longest answer and how many took
 *               more than 30 ms, and another says every second how long /mnt/out is. The cache's counters (/proc/pax-io,
 *               when there is one) before and after; then the two files compared.
 *
 * PAX mounts /dev/vda from its fstab, as an installed one does, and so writes back; on Linux, where it is the first process,
 * the program mounts it as FS itself. Times are the processor's
 * counter, held against the clock before the copy: PAX's clock moves in steps of 10 ms. Lines begin with `FP `.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>
#include <x86intrin.h>

static char a[1 << 16], b[1 << 16];
static volatile struct { int go, stop; unsigned long long longest, late, asked, limit; } *s;

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec * 1000 + (double)t.tv_nsec / 1e6;
}

static void counters(const char *when) {
    int fd = open("/proc/pax-io", O_RDONLY);
    ssize_t n = fd < 0 ? 0 : read(fd, a, sizeof a - 1);
    if (fd >= 0) close(fd);
    a[n > 0 ? n : 0] = 0;
    for (char *p = a; *p; p += strcspn(p, "\n") + 1) {
        if (!strncmp(p, "io-", 3)) printf("FP %s %.*s\n", when, (int)strcspn(p, "\n"), p);
        if (!strchr(p, '\n')) break;
    }
}

static int same(const char *x, const char *y) {
    int f = open(x, O_RDONLY), g = open(y, O_RDONLY), ok = f >= 0 && g >= 0;
    while (ok) {
        ssize_t n = read(f, a, sizeof a), m = 0, r = 1;
        while (n > 0 && m < n && (r = read(g, b + m, (size_t)(n - m))) > 0) m += r;
        if (n < 0 || m != n || (n > 0 && memcmp(a, b, (size_t)n))) ok = 0;
        else if (n == 0) { ok = read(g, b, 1) == 0; break; }
    }
    if (f >= 0) close(f);
    if (g >= 0) close(g);
    return ok;
}

static void ask(void) {
    while (!s->go) usleep(1000);
    while (!s->stop) {
        unsigned long long t = __rdtsc();
        syscall(SYS_getppid);
        t = __rdtsc() - t;
        s->asked++;
        if (t > s->longest) s->longest = t;
        if (t > s->limit) s->late++;
        if (s->asked % 64 == 0) usleep(1000);
    }
    _exit(0);
}

static void tell(void) {
    struct stat o;
    for (int k = 1; !s->stop; k++) {
        sleep(1);
        if (!s->stop && stat("/mnt/out", &o) == 0) { printf("FP at %d s: %lld bytes\n", k, (long long)o.st_size); fflush(stdout); }
    }
    _exit(0);
}

static void copy(size_t each, int over) {
    struct stat st;
    int in = open("/mnt/src", O_RDONLY), out = open("/mnt/out", O_WRONLY | O_CREAT | O_EXCL, 0644), e = 0, calls = 0;
    if (in < 0 || out < 0 || fstat(in, &st) != 0) { printf("FP no-copy errno=%d\n", errno); return; }
    char *held = NULL;
    if (each) {
        held = malloc((size_t)st.st_size);
        for (ssize_t n = 0, r; held && n < st.st_size; n += r)
            if ((r = read(in, held + n, (size_t)(st.st_size - n))) <= 0) { free(held); held = NULL; }
        if (!held) { printf("FP no-copy errno=%d\n", errno); return; }
    }
    if (over) {
        for (off_t k = 0; k < st.st_size; k++) held[k] = (char)~held[k];
        for (off_t n = 0; !e && n < st.st_size; ) {
            ssize_t r = write(out, held + n, (size_t)(st.st_size - n < 4096 ? st.st_size - n : 4096));
            if (r <= 0) e = errno; else n += r;
        }
        for (off_t k = 0; k < st.st_size; k++) held[k] = (char)~held[k];
        if (e || fsync(out) != 0 || lseek(out, 0, SEEK_SET) != 0) { printf("FP no-copy errno=%d\n", e ? e : errno); return; }
    }
    double c0 = now();
    unsigned long long t0 = __rdtsc();
    while (now() < c0 + 200) usleep(1000);
    double per_ms = (double)(__rdtsc() - t0) / (now() - c0);
    s->limit = (unsigned long long)(30 * per_ms);
    counters("before");
    fflush(stdout);
    pid_t asks = fork();
    if (asks == 0) ask();
    pid_t tells = fork();
    if (tells == 0) tell();
    s->go = 1;
    long long done = 0;
    unsigned long long t1 = __rdtsc();
    while (!e && done < st.st_size) {
        errno = 0;
        size_t left = (size_t)(st.st_size - done);
        ssize_t r = each ? write(out, held + done, left < each ? left : each) : copy_file_range(in, NULL, out, NULL, left, 0);
        calls++;
        if (r < 0) e = errno;
        else if (r == 0) break;
        else done += r;
    }
    unsigned long long t2 = __rdtsc();
    int f = fsync(out) ? errno : 0;
    unsigned long long t3 = __rdtsc();
    s->stop = 1;
    close(in);
    close(out);
    waitpid(asks, NULL, 0);
    waitpid(tells, NULL, 0);
    counters("after");
    printf("FP copied errno=%d bytes=%lld of=%lld calls=%d fsync=%d copy-ms=%.0f fsync-ms=%.0f asked=%llu late=%llu longest-ms=%.1f\n", e, done,
           (long long)st.st_size, calls, f, (double)(t2 - t1) / per_ms, (double)(t3 - t2) / per_ms, s->asked, s->late, (double)s->longest / per_ms);
    printf("FP compare %s\n", same("/mnt/src", "/mnt/out") ? "equal" : "DIFFERENT");
}

static int mounted(void) {
    int fd = open("/proc/self/mounts", O_RDONLY);
    ssize_t n = fd < 0 ? 0 : read(fd, a, sizeof a - 1);
    if (fd >= 0) close(fd);
    a[n > 0 ? n : 0] = 0;
    return strstr(a, " /mnt ext4 ") != NULL; /* whichever disk it is on */
}

int main(int argc, char **argv) {
    if (argc < 2 || argc > 4) { printf("FP usage\nFP end\n"); return 2; }
    if (access("/dev/vda", F_OK) != 0) mount("dev", "/dev", "devtmpfs", 0, NULL);
    s = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (s == MAP_FAILED || (!mounted() && mount("/dev/vda", "/mnt", argv[1], 0, NULL) != 0)) {
        printf("FP mount-failed errno=%d\n", errno);
    } else {
        copy(argc > 2 ? (size_t)atol(argv[2]) : 0, argc > 3);
        printf("FP umount errno=%d\n", umount("/mnt") ? errno : 0);
    }
    printf("FP end\n");
    fflush(stdout);
    tcdrain(1); /* as Linux's first process, its end is the machine's */
    return 0;
}
