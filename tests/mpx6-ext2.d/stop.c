/* stop: what programs and the disk see when a plain ext2 volume's disk refuses a write (stop.py holds every expectation).
 *
 *   stop change OP N   the volumes on /v0.. (N of them, from the fstab): on each OP in /d (rename: b over a; unlink: g; create: n,
 *                      5,000 bytes; mkdir: m; rmdir: e; truncate: t to 5 bytes; link: a as l), fsync of /d, syncfs; then a
 *                      change more (create /late), chmod and an open for writing, five seconds and more for the flusher's
 *                      turn, syncfs again, sync, and the unmount
 *   stop queued N      /d/n made, f1 and f2 removed one after the other; then as after OP
 *   stop cleanup N     /d/n made, 13 blocks and so an indirect one; /d/g and /p/p0 removed at once; fsync, syncfs, chmod, and
 *                      `STOP CUT`, where the machine is ended
 *   stop data N        /d/n made and written, fsync of it; the rest as after OP
 *   stop early N       /d/n made and written, then g removed, whose ordered write goes first; the rest as `data`
 *   stop over N        /d/t's first block written anew in place, fsync of it; /d/n made; the rest as after OP
 *   stop remount N     b over a, syncfs, a remount read-only, one read-write, and a change
 *   stop pair N        two partitions of one disk on /v0 and /v1: OP rename on both
 *   stop names N       every name of /d opened and read whole
 *
 * Lines begin with `STOP v<k> `; an answer is 0 or the errno.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <termios.h>
#include <unistd.h>

static char p1[64], p2[64], buf[200000];

/* Whether `dst` is a mount already: PAX mounts every volume from its fstab, as an installed system does, and so writes back. */
static int there(const char *dst) {
    char want[80];
    int fd = open("/proc/self/mounts", O_RDONLY);
    ssize_t n = fd < 0 ? 0 : read(fd, buf, 16384);
    if (fd >= 0) close(fd);
    buf[n > 0 ? n : 0] = 0;
    snprintf(want, sizeof want, " %s ext2 ", dst);
    return strstr(buf, want) != NULL;
}

static const char *at(int v, const char *name) { snprintf(p1, sizeof p1, "/v%d/%s", v, name); return p1; }
static const char *to(int v, const char *name) { snprintf(p2, sizeof p2, "/v%d/%s", v, name); return p2; }
static const char *root(int v) { snprintf(p1, sizeof p1, "/v%d", v); return p1; }
static void say(int v, const char *what, long r) { printf("STOP v%d %s=%d\n", v, what, r < 0 ? errno : 0); fflush(stdout); }

static void sync_dir(int v, const char *what) {
    int fd = open(at(v, "d"), O_RDONLY | O_DIRECTORY);
    char s[32];
    snprintf(s, sizeof s, "fsync%s", what);
    say(v, s, fd < 0 ? -1 : fsync(fd));
    snprintf(s, sizeof s, "syncfs%s", what);
    say(v, s, fd < 0 ? -1 : syscall(SYS_syncfs, fd));
    if (fd >= 0) close(fd);
}

static int made(int v, const char *name, long n, int how) {
    int fd = open(at(v, name), O_WRONLY | O_CREAT | O_EXCL, 0644);
    memset(buf, how, (size_t)n);
    if (fd >= 0 && n > 0 && write(fd, buf, (size_t)n) != n) { int e = errno; close(fd); errno = e; return -1; }
    return fd;
}

static void change(int v, const char *op) {
    int r = -1;
    if (!strcmp(op, "rename")) { to(v, "d/a"); r = rename(at(v, "d/b"), p2); }
    else if (!strcmp(op, "unlink")) r = unlink(at(v, "d/g"));
    else if (!strcmp(op, "create")) { r = made(v, "d/n", 5000, 'n'); if (r >= 0) close(r); }
    else if (!strcmp(op, "mkdir")) r = mkdir(at(v, "d/m"), 0755);
    else if (!strcmp(op, "rmdir")) r = rmdir(at(v, "d/e"));
    else if (!strcmp(op, "truncate")) r = truncate(at(v, "d/t"), 5);
    else if (!strcmp(op, "link")) { to(v, "d/l"); r = link(at(v, "d/a"), p2); }
    else errno = EINVAL;
    say(v, op, r);
}

static void after(int v) {
    int fd = made(v, "late", 0, 0);
    say(v, "late", fd);
    if (fd >= 0) close(fd);
    say(v, "chmod", chmod(at(v, "d/c"), 0600));
    fd = open(at(v, "d/c"), O_WRONLY);
    say(v, "openw", fd);
    if (fd >= 0) close(fd);
}

static void read_names(int v) {
    DIR *d = opendir(at(v, "d"));
    struct dirent *e;
    if (!d) { say(v, "opendir", -1); return; }
    while ((errno = 0, e = readdir(d))) {
        if (e->d_name[0] == '.') continue;
        char q[300];
        snprintf(q, sizeof q, "/v%d/d/%s", v, e->d_name);
        struct stat s;
        int fd = open(q, O_RDONLY), er = fd < 0 ? errno : 0;
        long n = 0, r = 0;
        if (fd >= 0 && fstat(fd, &s) == 0 && S_ISREG(s.st_mode)) {
            while (n < (long)sizeof buf && (r = read(fd, buf + n, sizeof buf - (size_t)n)) > 0) n += r;
            if (r < 0) er = errno;
            int foreign = 0;
            for (long k = 0; k < n; k++) foreign += buf[k] == 'S';
            printf("STOP v%d name %s errno=%d size=%lld read=%ld first=%d last=%d foreign=%d\n", v, e->d_name, er, (long long)s.st_size, n,
                   n ? buf[0] : 0, n ? buf[n - 1] : 0, foreign);
        } else {
            printf("STOP v%d name %s errno=%d dir\n", v, e->d_name, er);
        }
        if (fd >= 0) close(fd);
    }
    closedir(d);
    printf("STOP v%d read-all\n", v);
}

int main(int argc, char **argv) {
    const char *op = argc > 2 && !strcmp(argv[1], "change") ? argv[2] : argc > 1 ? argv[1] : "";
    int n = argc > 2 ? atoi(argv[argc - 1]) : 0, pair = !strcmp(op, "pair");
    for (int v = 0; v < n; v++) {
        snprintf(p2, sizeof p2, "/v%d", v);
        errno = ENODEV;
        say(v, "mount", there(p2) ? 0 : -1);
    }
    for (int v = 0; v < n && strcmp(op, "names"); v++) {
        if (!strcmp(op, "queued")) {
            int fd = made(v, "d/n", 0, 0);
            say(v, "create", fd);
            if (fd >= 0) close(fd);
            say(v, "unlink1", unlink(at(v, "d/f1")));
            say(v, "unlink2", unlink(at(v, "d/f2")));
        } else if (!strcmp(op, "cleanup")) {
            int fd = made(v, "d/n", 13 * 4096, 'n'), e = errno; /* nothing in between: each removal's ordered run waits behind the one before */
            long g = unlink(at(v, "d/g")), ge = errno, p = unlink(at(v, "p/p0")), pe = errno;
            errno = e; say(v, "create", fd);
            errno = (int)ge; say(v, "unlink1", g);
            errno = (int)pe; say(v, "unlink2", p);
            if (fd >= 0) close(fd);
            sync_dir(v, "1");
            say(v, "chmod", chmod(at(v, "d/c"), 0600));
            printf("STOP CUT\n");
            fflush(stdout);
            tcdrain(1);
            for (;;) pause();
        } else if (!strcmp(op, "data") || !strcmp(op, "early")) {
            int fd = made(v, "d/n", 5000, 'n');
            say(v, "create", fd);
            if (op[0] == 'e') say(v, "unlink", unlink(at(v, "d/g")));
            say(v, "fsyncn", fd < 0 ? -1 : fsync(fd));
            if (fd >= 0) close(fd);
        } else if (!strcmp(op, "over")) {
            int fd = open(at(v, "d/t"), O_WRONLY);
            memset(buf, 'o', 4096);
            say(v, "write", fd < 0 ? -1 : pwrite(fd, buf, 4096, 0));
            say(v, "fsyncn", fd < 0 ? -1 : fsync(fd));
            if (fd >= 0) close(fd);
            fd = made(v, "d/n", 5000, 'n');
            say(v, "create", fd);
            if (fd >= 0) close(fd);
        } else if (!strcmp(op, "remount")) {
            change(v, "rename");
            sync_dir(v, "0");
            say(v, "ro", mount(NULL, root(v), NULL, MS_REMOUNT | MS_RDONLY, NULL));
            say(v, "rw", mount(NULL, root(v), NULL, MS_REMOUNT, NULL));
        } else {
            change(v, pair ? "rename" : op);
        }
        sync_dir(v, "1");
    }
    for (int v = 0; v < n && strcmp(op, "names"); v++) after(v);
    if (strcmp(op, "names")) { sleep(6); sync(); }
    for (int v = 0; v < n; v++) {
        if (strcmp(op, "names")) sync_dir(v, "2");
        read_names(v);
        say(v, "umount", umount(root(v)));
    }
    printf("STOP DONE\n");
    fflush(stdout);
    tcdrain(1);
    return 0;
}
