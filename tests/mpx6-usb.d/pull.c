/* A USB disk pulled with work in flight (tests/mpx6-usb.d/pull.py): `pull SCENARIO FSTYPE`; `calm`, the control, pulls
   nothing.
   /etc/fstab has mounted the USB disk's first partition at /mnt and the virtio disk at /other, write-back. A heartbeat
   child notes its longest gap: it cannot run while the kernel lock is held. The probe says `PULL now` (or `PULL idle`)
   as the scenario's operation begins; the harness pulls the disk 300 ms later. Then: the operation's answer, /other's
   reads (1 MiB at once, 2 MiB one flusher turn later), `PULL replug` and the same image as a new disk, `PULL DONE`.
   Every line `PULL <what> ...` at column 0. Linux ABI calls only.
   pax#921's scenarios (u*): files written and closed, unsynced, then the disk pulled while the probe is idle, then
   umount of /mnt: uidle (two files, nothing held), ubusyopen (a file held open), ubusycwd (a child's current
   directory), ubusymap (a MAP_SHARED mapping with written pages), uflood (forty files), umeta (twelve empty files:
   only metadata dirty, their inodes and the directory's entries), uover (two files synced whole, then two more in the
   same inode-table block left unsynced). A busy one asks umount twice, lets go, and asks again. Each says whether
   /proc/mounts still lists /mnt. Its replug mounts the same image again at /mnt, the same mount point, reads origin,
   and fsyncs a new file there.
   giveup (the fix's 4b): 6 MiB of plain writes, pulled while the cache holds them dirty, as fill; /other's reads are
   64 KiB each (small1, small2), so no reader presses the cache for room; the tail holds on until 30 s past the pull,
   the heartbeat running, so the harness can time the kernel's give-up lines.
   obs926 (ext3; the journal's order, and what pax#926 answers): the volume as its image left it, never synced here, so
   none of its blocks waits for a checkpoint; big8's mode changed again and again, so its inode's block is in the
   running transaction when the disk goes and no transfer is in flight. Its mode is changed until the journal's commit
   count moves (a flusher turn committed), so the pull, 300 ms after `PULL idle`, comes far from the next turn; then
   until the volume refuses. Three flusher turns later: a name never looked up is asked, and big8's last part read
   (its map never read): `PULL observe ...`, printed, never judged.
   probe (the hubprobe rows): /etc/fstab names no USB disk; the harness pulls the disk as the kernel publishes it, while
   pax_usbd probes it, before this program runs. It says `PULL probe`, holds 20 s with the heartbeat running (past the
   probe's 5 s transfer deadline and its refusal), and says `PULL DONE`: no operation, no gone wait, no reads. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define MIB (1024L * 1024L)
static char buf[MIB];
/* exec's row: 1 MiB of file-backed data the program never touches until after the pull (a GNU range initializer, so
   the bytes are in the file's .rodata, not .bss) */
#define COLD (1024L * 1024L)
static const unsigned char cold[COLD] = {[0 ... COLD - 1] = 0x5a};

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
/* A scenario's open, said when it fails: a later errno (fsync's EBADF) then has its cause on the serial. */
static int opened(const char *path, int fd) {
    if (fd < 0) say("failed open %s errno=%d", path, errno);
    return fd;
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
/* /proc/pax-cpus's count of disk requests awaited holding the kernel lock and off it ("io under-klock N
   under-klock-data N off-klock M"): the gap row's proof that its read waited off the lock */
static void say_io(const char *when) {
    static char t[16384];
    long under = -1, off = -1, n = 0;
    int fd = open("/proc/pax-cpus", O_RDONLY);
    for (ssize_t r; fd >= 0 && n < (long)sizeof(t) - 1 && (r = read(fd, t + n, sizeof(t) - 1 - n)) > 0;) n += r;
    if (fd >= 0) close(fd);
    t[n] = 0;
    char *at = strstr(t, "\nio under-klock ");
    if (at && sscanf(at, "\nio under-klock %ld under-klock-data %*d off-klock %ld", &under, &off) != 2) under = off = -1;
    say("io %s under=%ld off=%ld", when, under, off);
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
        long piece = bytes - done < MIB ? bytes - done : MIB; /* in [1, MIB] */
        fill_pattern(buf, piece, done, t);
        ssize_t r = write(fd, buf, (size_t)piece);
        if (r <= 0) { int e = errno; close(fd); return -e; }
        done += r;
    }
    close(fd);
    return done;
}

/* obs926: the journal's commit count from its /proc/fs/jbd2 info ("sequence <next>, <commits> commit(s)"), or -1. */
static long commits(const char *info) {
    char t[512] = {0};
    int fd = open(info, O_RDONLY);
    if (fd < 0) return -1;
    ssize_t n = read(fd, t, sizeof(t) - 1);
    close(fd);
    if (n <= 0) return -1;
    const char *at = strstr(t, "sequence ");
    long seq = 0, c = -1;
    if (at == NULL || sscanf(at, "sequence %ld, %ld", &seq, &c) != 2) return -1;
    return c;
}

/* pax#921: whether /proc/mounts lists a mount at `point` (1), not (0), or cannot be read (-1). */
static int listed(const char *point) {
    int fd = open("/proc/mounts", O_RDONLY);
    if (fd < 0) return -1;
    long n = 0;
    while (n < MIB - 1) {
        ssize_t r = read(fd, buf + n, (size_t)(MIB - 1 - n));
        if (r <= 0) break;
        n += r;
    }
    close(fd);
    buf[n] = 0;
    char want[80];
    snprintf(want, sizeof(want), " %s ", point);
    return strstr(buf, want) != NULL;
}
static void op_umount(const char *what) {
    long t0 = now_ms();
    errno = 0;
    long r = umount("/mnt");
    int e = r < 0 ? errno : 0;
    say("op %s rc=%ld errno=%d ms=%ld", what, r, e, now_ms() - t0);
}
/* the u* scenarios' writes: `n` files of `bytes` each, closed, never synced; their bytes' pattern from `t` */
/* the u rows' files, for the readback after the replug */
static int u_n, u_t;
static long u_bytes, u_ino[64];

static void u_files_at(int from, int n, long bytes, int t) {
    long done = 0;
    char path[64];
    n += from;
    u_n = n < 64 ? n : 64, u_bytes = bytes, u_t = t;
    for (int i = from; i < n; ++i) {
        snprintf(path, sizeof(path), "/mnt/u%02d", i);
        long r = write_file(path, bytes, t + i);
        if (r > 0) done += r;
        struct stat st;
        long ino = stat(path, &st) == 0 ? (long)st.st_ino : -1;
        if (i < 64) u_ino[i] = ino;
        if (ino >= 0) say("ino %ld", ino); /* the unmount line names these */
    }
    say("wrote files=%d bytes=%ld", n - from, done);
}

static void u_files(int n, long bytes, int t) { u_files_at(0, n, bytes, t); }

/* After the replug (the same image at /mnt): each file the u row wrote, read back against its pattern. Not whole:
   missing, short, or any byte wrong. The unmount line must name exactly the ones not whole. */
static void u_readback(void) {
    char path[64];
    for (int i = 0; i < u_n; ++i) {
        snprintf(path, sizeof(path), "/mnt/u%02d", i);
        struct stat st;
        if (stat(path, &st) != 0) {
            say("replug file name=u%02d ino=%ld whole=0 missing", i, u_ino[i]);
            continue;
        }
        int whole = st.st_size == u_bytes;
        int fd = whole ? open(path, O_RDONLY) : -1;
        if (whole && fd < 0) whole = 0;
        for (long off = 0; whole && off < u_bytes;) {
            long piece = u_bytes - off < MIB ? u_bytes - off : MIB, got = 0;
            while (got < piece) {
                ssize_t n = read(fd, buf + got, piece - got);
                if (n <= 0) break;
                got += n;
            }
            if (got != piece || !check_pattern(buf, piece, off, u_t + i)) whole = 0;
            off += piece;
        }
        if (fd >= 0) close(fd);
        say("replug file name=u%02d ino=%ld whole=%d", i, (long)st.st_ino, whole);
    }
}

/* exec's row, run as /mnt/prog from the USB disk: say ready on fd 3, wait for the disk to go, then touch the last
   page of `cold` (never touched before): SIGBUS ends it, or the bytes come from what is still in memory. */
static int cold_main(void) {
    if (write(3, "r", 1) != 1) return 3;
    close(3);
    long s = now_ms();
    while (stat("/dev/sda1", &(struct stat){0}) == 0 && now_ms() - s < 60000) usleep(20000);
    volatile unsigned char v = cold[COLD - 1];
    printf("\nPULL cold touched value=%d\n", (int)v);
    fflush(stdout);
    return 0;
}

int main(int argc, char **argv) {
    if (argc >= 2 && !strcmp(argv[1], "cold")) return cold_main();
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
        int fd = opened("/mnt/f", open("/mnt/f", O_CREAT | O_WRONLY | O_TRUNC, 0644));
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
        int fd = opened("/mnt/f", open("/mnt/f", O_CREAT | O_WRONLY | O_TRUNC, 0644));
        for (long done = 0; fd >= 0 && done < 4 * MIB; done += MIB) {
            fill_pattern(buf, MIB, done, 'f');
            if (write(fd, buf, MIB) != MIB) break;
        }
        kill(child, SIGUSR1);
        say("calm");
        t0 = now_ms(); errno = 0; r = fsync(fd); e = r < 0 ? errno : 0;
        say("op fsync rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
        if (fd >= 0) close(fd);
    } else if (!strcmp(scn, "read") || !strcmp(scn, "gap")) {
        /* gap: the read row at one processor with the lock counts around it, so the row shows its wait was off the
           kernel lock, the waiter holding the only processor */
        int gapr = !strcmp(scn, "gap");
        int fd = opened("/mnt/big8", open("/mnt/big8", O_RDONLY));
        if (gapr) say_io("before");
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
        if (gapr) say_io("after");
        if (fd >= 0) close(fd);
    } else if (!strcmp(scn, "umount")) {
        r = write_file("/mnt/u", 2 * MIB, 'u');
        say("wrote %ld", r);
        kill(child, SIGUSR1);
        say("now");
        t0 = now_ms(); errno = 0; r = umount("/mnt"); e = r < 0 ? errno : 0;
        say("op umount rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
    } else if (!strcmp(scn, "held")) {
        int fd = opened("/mnt/big8", open("/mnt/big8", O_RDWR));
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
    } else if (!strcmp(scn, "obs926")) {
        const char *info = "/proc/fs/jbd2/sda1-8/info";
        long c0 = commits(info), c = c0;
        int flip = 0;
        t0 = now_ms();
        while (c0 >= 0 && c == c0 && now_ms() - t0 < 12000) {
            if (chmod("/mnt/big8", (flip ^= 1) ? 0600 : 0644) != 0) break;
            usleep(1000);
            c = commits(info);
        }
        say("aligned commits=%ld..%ld ms=%ld", c0, c, now_ms() - t0);
        kill(child, SIGUSR1);
        say("idle");
        t0 = now_ms(); errno = 0;
        while ((r = chmod("/mnt/big8", (flip ^= 1) ? 0600 : 0644)) == 0 && now_ms() - t0 < 60000) usleep(1000);
        e = r < 0 ? errno : 0;
        say("op chmod rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
        sleep(15); /* three flusher turns */
        struct stat sb;
        errno = 0; r = stat("/mnt/origin", &sb); e = r < 0 ? errno : 0;
        say("observe stat name=/mnt/origin rc=%ld errno=%d", r, e);
        errno = 0;
        int fd = open("/mnt/big8", O_RDONLY);
        int oe = fd < 0 ? errno : 0;
        errno = 0;
        r = fd >= 0 ? pread(fd, buf, 65536, 6 * MIB) : -1;
        e = r < 0 ? errno : 0;
        say("observe read path=/mnt/big8 at=6291456 open_errno=%d bytes=%ld errno=%d", oe, r, e);
        if (fd >= 0) close(fd);
    } else if (!strcmp(scn, "fill")) {
        t0 = now_ms();
        r = write_file("/mnt/fill", 6 * MIB, 'w');
        say("wrote %ld ms=%ld", r, now_ms() - t0);
        kill(child, SIGUSR1);
        say("now");
        sleep(2);
    } else if (!strcmp(scn, "giveup")) {
        /* 4b: plain writes, pulled while the cache holds them dirty; the tail holds on 30 s past the pull, so the
           harness sees every give-up line the kernel says in that time */
        t0 = now_ms();
        r = write_file("/mnt/g", 6 * MIB, 'g');
        say("wrote %ld ms=%ld", r, now_ms() - t0);
        kill(child, SIGUSR1);
        say("now");
    } else if (!strcmp(scn, "exec")) {
        /* a program running from the USB disk: pulled while it waits, then it touches a page it never used */
        int ready[2];
        if (pipe(ready) != 0) return 1;
        pid_t p = fork();
        if (p == 0) {
            dup2(ready[1], 3);
            char *av[] = {(char *)"/mnt/prog", (char *)"cold", NULL};
            char *ev[] = {NULL};
            execve("/mnt/prog", av, ev);
            _exit(200 + (errno & 31));
        }
        close(ready[1]);
        char c = 0;
        if (read(ready[0], &c, 1) != 1) say("exec never ready");
        kill(child, SIGUSR1);
        say("now");
        int st = 0;
        t0 = now_ms();
        r = -1;
        if (p > 0 && waitpid(p, &st, 0) == p) r = WIFEXITED(st) ? WEXITSTATUS(st) : 1000 + WTERMSIG(st);
        say("op exec rc=%ld errno=0 ms=%ld", r, now_ms() - t0);
    } else if (!strcmp(scn, "cwd")) {
        /* a current directory on the pulled volume: a relative name (its directory block never read), getcwd, then
           out by an absolute path (the tail's reads of /other) */
        if (chdir("/mnt/sub") != 0) say("chdir to /mnt/sub failed errno=%d", errno);
        kill(child, SIGUSR1);
        say("idle");
        say("gone ms=%ld", wait_gone("/dev/sda1", 60000));
        t0 = now_ms(); errno = 0;
        int fd = open("f1", O_RDONLY);
        e = fd < 0 ? errno : 0;
        say("op cwdopen rc=%d errno=%d ms=%ld", fd < 0 ? -1 : 0, e, now_ms() - t0);
        if (fd >= 0) {
            t0 = now_ms(); errno = 0;
            r = read(fd, buf, 4096);
            e = r < 0 ? errno : 0;
            say("op cwdread rc=%ld errno=%d ms=%ld", r, e, now_ms() - t0);
            say("cwdread right=%d", r == 4096 && !strncmp(buf, "f1-pull", 7));
            close(fd);
        }
        char path[256] = {0};
        t0 = now_ms(); errno = 0;
        char *g = getcwd(path, sizeof(path));
        e = g ? 0 : errno;
        say("op getcwd rc=%d errno=%d ms=%ld", g ? 0 : -1, e, now_ms() - t0);
        say("cwd path=%s", g ? path : "-");
        t0 = now_ms(); errno = 0;
        r = chdir("/");
        say("op chdir rc=%ld errno=%d ms=%ld", r, r ? errno : 0, now_ms() - t0);
    } else if (scn[0] == 'u' && strcmp(scn, "umount") != 0) {
        /* pax#921: written, closed, unsynced; pulled while idle; then umount, busy or not */
        int flood = !strcmp(scn, "uflood"), meta = !strcmp(scn, "umeta");
        if (!strcmp(scn, "uover")) {
            /* u00 and u01 whole on the disk (data, inodes, entries), then u02 and u03 in the same inode-table block */
            u_files_at(0, 2, 4096, 'a');
            sync();
            say("synced");
            u_files_at(2, 2, 4096, 'a');
        } else {
            u_files(flood ? 40 : meta ? 12 : 2, flood ? 65536 : meta ? 0 : 512 * 1024, 'a');
        }
        int held = -1, go[2] = {-1, -1};
        pid_t kid = -1;
        char *map = MAP_FAILED;
        if (!strcmp(scn, "ubusyopen")) {
            held = open("/mnt/u00", O_RDONLY);
            say("held fd=%d", held);
        } else if (!strcmp(scn, "ubusycwd")) {
            if (pipe(go) != 0) return 1;
            kid = fork();
            if (kid == 0) {
                char c;
                if (chdir("/mnt") != 0) _exit(2);
                if (read(go[0], &c, 1) != 1) _exit(3);
                _exit(chdir("/") == 0 ? 0 : 4);
            }
            say("cwd child=%d", (int)kid);
        } else if (!strcmp(scn, "ubusymap")) {
            int fd = open("/mnt/u00", O_RDWR);
            map = fd >= 0 ? mmap(NULL, 512 * 1024, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0) : MAP_FAILED;
            if (fd >= 0) close(fd);
            if (map != MAP_FAILED) for (long i = 0; i < 512 * 1024; i += 4096) map[i] = 'M';
            say("mapped ok=%d", map != MAP_FAILED);
        }
        kill(child, SIGUSR1);
        say("idle");
        say("gone ms=%ld", wait_gone("/dev/sda1", 60000));
        int busy = held >= 0 || kid > 0 || map != MAP_FAILED;
        op_umount(busy ? "umount1" : "umount");
        if (busy) {
            op_umount("umount2");
            if (held >= 0) close(held);
            if (kid > 0) {
                if (write(go[1], "g", 1) != 1) say("cwd child never told");
                int st = 0;
                waitpid(kid, &st, 0);
                say("cwd child left status=%d", WIFEXITED(st) ? WEXITSTATUS(st) : -1);
            }
            if (map != MAP_FAILED) say("munmap rc=%d", munmap(map, 512 * 1024));
            op_umount("umount3");
        }
        say("mounts listed=%d", listed("/mnt"));
    } else if (!strcmp(scn, "probe")) {
        kill(child, SIGUSR1);
        say("probe");
        sleep(20);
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
    /* probe ends as beat does: no gone wait, no reads, no replug */
    int calm = !strcmp(scn, "calm"), beat = !strcmp(scn, "beat") || !strcmp(scn, "probe");
    long tg = now_ms();
    if (!calm && !beat) {
        say("gone ms=%ld", wait_gone("/dev/sda1", 120000));
        tg = now_ms();
    }
    if (!strcmp(scn, "giveup")) {
        /* 4b: 64 KiB of the other disk each time, so no reader presses the cache for room in the window: whatever
           the kernel gives up there, it gives up by itself */
        read_back("other1", "/other/small1", 65536, 'q');
        sleep(6); /* one flusher turn */
        read_back("other2", "/other/small2", 65536, 'r');
    } else if (!beat) {
        read_back("other1", "/other/big1", MIB, 'o');
        sleep(6); /* one flusher turn */
        read_back("other2", "/other/big2", 2 * MIB, 'p');
    }
    if (!strcmp(scn, "giveup")) {
        /* 4b: the heartbeat runs on through six flusher turns past the pull */
        while (now_ms() - tg < 30000) usleep(100000);
        say("held ms=%ld", now_ms() - tg);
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
    int same = scn[0] == 'u' && strcmp(scn, "umount") != 0; /* pax#921: the same mount point again */
    const char *at = same ? "/mnt" : "/mnt2";
    r = mount("/dev/sdb1", at, fs, 0, NULL);
    e = r < 0 ? errno : 0;
    say("replug mount at=%s rc=%ld errno=%d ms=%ld", at, r, e, now_ms() - t1);
    if (r == 0 && same) {
        u_readback();
        int fd = open("/mnt/fresh", O_CREAT | O_WRONLY | O_TRUNC, 0644);
        fill_pattern(buf, 4096, 0, 'f');
        long w = fd >= 0 ? (long)write(fd, buf, 4096) : -1;
        errno = 0;
        long fr = fd >= 0 ? fsync(fd) : -1;
        say("op fresh_fsync rc=%ld errno=%d wrote=%ld", fr, fr ? errno : 0, w);
        if (fd >= 0) close(fd);
    }
    if (r == 0) {
        char op[64];
        snprintf(op, sizeof(op), "%s/origin", at);
        int fd = open(op, O_RDONLY);
        char o[64] = {0};
        ssize_t n = fd >= 0 ? read(fd, o, sizeof(o) - 1) : -1;
        printf("\nPULL replug origin=%s\n", n > 0 && !strncmp(o, "origin-pull", 11) ? "right" : "wrong");
        if (fd >= 0) close(fd);
        r = umount(at);
        say("replug umount rc=%ld errno=%d", r, r < 0 ? errno : 0);
    }
    printf("\nPULL DONE\n");
    fflush(stdout);
    return 0;
}
