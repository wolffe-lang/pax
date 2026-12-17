/* A USB disk pulled with work in flight (tests/mpx6-usb.d/pull.py): `pull SCENARIO FSTYPE`; `calm`, the control, pulls
   nothing.
   /etc/fstab has mounted the USB disk's first partition at /mnt and the virtio disk at /other, write-back. A heartbeat
   child notes its longest gap: it cannot run while the kernel lock is held. The probe says `PULL now` (or `PULL idle`)
   as the scenario's operation begins; the harness pulls the disk 300 ms later. Then: the operation's answer, /other's
   reads (1 MiB at once, 2 MiB one flusher turn later), `PULL replug` and the same image as a new disk, `PULL DONE`.
   Every line `PULL <what> ...` at column 0. Linux ABI calls only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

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
    printf("\nPULL ");
    vprintf(fmt, ap);
    printf("\n");
    fflush(stdout);
    va_end(ap);
}
static void fill_pattern(char *b, long n, long off, int t) {
    for (long i = 0; i < n; ++i) b[i] = (char)(((off + i) * 7 + t) & 255);
}
static int check_pattern(const char *b, long n, long off, int t) {
    for (long i = 0; i < n; ++i) if (b[i] != (char)(((off + i) * 7 + t) & 255)) return 0;
    return 1;
}

static volatile sig_atomic_t stop_hb, marked;
static volatile long mark_ms;
static void on_term(int s) { (void)s; stop_hb = 1; }
static void on_mark(int s) { (void)s; mark_ms = now_ms(); marked = 1; }
/* The heartbeat: every 10 ms, its longest gap between two looks; split at the mark (SIGUSR1, sent as the operation
   begins): `after` counts only the part of a gap past the mark, `before` the gaps that ended before it. */
static pid_t heartbeat(int fd) {
    /* set before the fork, so a mark sent at once finds the child's handler (the parent is never signalled) */
    signal(SIGTERM, on_term);
    signal(SIGUSR1, on_mark);
    pid_t p = fork();
    if (p != 0) return p;
    long last = now_ms(), before = 0, after = 0;
    struct timespec ten = {0, 10000000};
    while (!stop_hb) {
        nanosleep(&ten, NULL);
        long t = now_ms();
        if (marked && t >= mark_ms) {
            long from = last > mark_ms ? last : mark_ms;
            if (t - from > after) after = t - from;
        } else if (t - last > before) {
            before = t - last;
        }
        last = t;
    }
    char line[64];
    int n = snprintf(line, sizeof(line), "%ld %ld\n", after, before);
    if (write(fd, line, (size_t)n) < 0) _exit(1);
    _exit(0);
}

/* A file of `bytes` read whole, `t` its pattern: (bytes read, errno, whether right, ms). */
static void read_back(const char *what, const char *path, long bytes, int t) {
    long t0 = now_ms(), got = 0;
    int err = 0, right = 1;
    int fd = open(path, O_RDONLY);
    if (fd < 0) { err = errno; right = 0; }
    while (fd >= 0 && got < bytes) {
        long want = bytes - got < MIB ? bytes - got : MIB;
        ssize_t r = read(fd, buf, (size_t)want);
        if (r <= 0) { err = r < 0 ? errno : 0; right = 0; break; }
        if (!check_pattern(buf, r, got, t)) right = 0;
        got += r;
    }
    if (fd >= 0) close(fd);
    printf("\nPULL %s bytes=%ld errno=%d right=%d ms=%ld\n", what, got, err, right && got == bytes, now_ms() - t0);
    fflush(stdout);
}
static int gone(const char *node) {
    struct stat st;
    return stat(node, &st) != 0;
}
static long wait_gone(const char *node, long ms) {
    long t0 = now_ms();
    while (!gone(node) && now_ms() - t0 < ms) usleep(20000);
    return gone(node) ? now_ms() - t0 : -1;
}
static long write_file(const char *path, long bytes, int t) {
    int fd = open(path, O_CREAT | O_WRONLY | O_TRUNC, 0644);
    if (fd < 0) return -errno;
    long done = 0;
    while (done < bytes) {
        fill_pattern(buf, MIB, done, t);
        ssize_t r = write(fd, buf, MIB);
        if (r <= 0) { int e = errno; close(fd); return -e; }
        done += r;
    }
    close(fd);
    return done;
}

int main(int argc, char **argv) {
    if (argc < 3) return 2;
    const char *scn = argv[1], *fs = argv[2];
    printf("\nPULL start %s %s\n", scn, fs);
    fflush(stdout);
    int hb[2];
    if (pipe(hb) != 0) return 1;
    pid_t child = heartbeat(hb[1]);
    long t0, r;
    int e;
    if (!strcmp(scn, "fsync")) {
        int fd = open("/mnt/f", O_CREAT | O_WRONLY | O_TRUNC, 0644);
        for (long done = 0; fd >= 0 && done < 4 * MIB; done += MIB) {
            fill_pattern(buf, MIB, done, 'f');
            if (write(fd, buf, MIB) != MIB) break;
        }
        kill(child, SIGUSR1);
        say("now");
        t0 = now_ms(); errno = 0; r = fsync(fd); e = r < 0 ? errno : 0;
        say("op fsync rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
        if (fd >= 0) close(fd);
    } else if (!strcmp(scn, "calm")) {
        /* the control: fsync's work with no pull, to see what the rate-limited disk alone holds the lock for */
        int fd = open("/mnt/f", O_CREAT | O_WRONLY | O_TRUNC, 0644);
        for (long done = 0; fd >= 0 && done < 4 * MIB; done += MIB) {
            fill_pattern(buf, MIB, done, 'f');
            if (write(fd, buf, MIB) != MIB) break;
        }
        kill(child, SIGUSR1);
        say("calm");
        t0 = now_ms(); errno = 0; r = fsync(fd); e = r < 0 ? errno : 0;
        say("op fsync rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
        if (fd >= 0) close(fd);
    } else if (!strcmp(scn, "read")) {
        int fd = open("/mnt/big8", O_RDONLY);
        kill(child, SIGUSR1);
        say("now");
        t0 = now_ms(); long got = 0; e = 0;
        while (fd >= 0) {
            ssize_t n = read(fd, buf, 65536);
            if (n < 0) { e = errno; break; }
            if (n == 0) break;
            got += n;
        }
        say("op read bytes=%ld errno=%d ms=%ld", got, e, now_ms() - t0);
        if (fd >= 0) close(fd);
    } else if (!strcmp(scn, "umount")) {
        r = write_file("/mnt/u", 2 * MIB, 'u');
        say("wrote %ld", r);
        kill(child, SIGUSR1);
        say("now");
        t0 = now_ms(); errno = 0; r = umount("/mnt"); e = r < 0 ? errno : 0;
        say("op umount rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
    } else if (!strcmp(scn, "held")) {
        int fd = open("/mnt/big8", O_RDWR);
        kill(child, SIGUSR1);
        say("idle");
        say("gone ms=%ld", wait_gone("/dev/sda1", 60000));
        t0 = now_ms(); errno = 0; r = pread(fd, buf, 65536, 4 * MIB); e = r < 0 ? errno : 0;
        say("op pread rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
        t0 = now_ms(); errno = 0; r = pwrite(fd, buf, 4096, 0); e = r < 0 ? errno : 0;
        say("op pwrite rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
        t0 = now_ms(); errno = 0; r = fsync(fd); e = r < 0 ? errno : 0;
        say("op fsync rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
        if (fd >= 0) close(fd);
    } else if (!strcmp(scn, "fill")) {
        t0 = now_ms();
        r = write_file("/mnt/fill", 6 * MIB, 'w');
        say("wrote %ld ms=%ld", r, now_ms() - t0);
        kill(child, SIGUSR1);
        say("now");
        sleep(2);
    } else if (!strcmp(scn, "beat")) {
        /* the self-test's, on the host: the heartbeat stopped 2.5 s past its mark counts the gap after it */
        usleep(200000);
        kill(child, SIGUSR1);
        usleep(100000);
        kill(child, SIGSTOP);
        usleep(2500000);
        kill(child, SIGCONT);
        usleep(100000);
    } else {
        say("unknown");
    }
    int calm = !strcmp(scn, "calm"), beat = !strcmp(scn, "beat");
    if (!calm && !beat) say("gone ms=%ld", wait_gone("/dev/sda1", 120000));
    if (!beat) {
        read_back("other1", "/other/big1", MIB, 'o');
        sleep(6); /* one flusher turn */
        read_back("other2", "/other/big2", 2 * MIB, 'p');
    }
    kill(child, SIGTERM);
    char line[64] = {0};
    long gap = -1, before = -1;
    if (read(hb[0], line, sizeof(line) - 1) > 0) {
        char *end;
        gap = strtol(line, &end, 10);
        before = strtol(end, NULL, 10);
    }
    waitpid(child, NULL, 0);
    say("heartbeat maxgap_ms=%ld before_ms=%ld", gap, before);
    if (calm || beat) {
        printf("\nPULL DONE\n");
        fflush(stdout);
        return 0;
    }
    say("replug");
    long t1 = now_ms();
    while (gone("/dev/sdb1") && now_ms() - t1 < 30000) usleep(20000);
    r = mount("/dev/sdb1", "/mnt2", fs, 0, NULL);
    e = r < 0 ? errno : 0;
    say("replug mount rc=%ld errno=%d ms=%ld", r, e, now_ms() - t1);
    if (r == 0) {
        int fd = open("/mnt2/origin", O_RDONLY);
        char o[64] = {0};
        ssize_t n = fd >= 0 ? read(fd, o, sizeof(o) - 1) : -1;
        printf("\nPULL replug origin=%s\n", n > 0 && !strncmp(o, "origin-pull", 11) ? "right" : "wrong");
        if (fd >= 0) close(fd);
        r = umount("/mnt2");
        say("replug umount rc=%ld errno=%d", r, r < 0 ? errno : 0);
    }
    printf("\nPULL DONE\n");
    fflush(stdout);
    return 0;
}
