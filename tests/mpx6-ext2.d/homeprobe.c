/* homeprobe: what a program run by PAX sees of /home and of / once the fstab table is read (#599).
 * One line each, on the console: the kernel's per-entry status file, a create and a mkdir below /home (a
 * scripted writer), a listing of /, then DONE. Every answer is the call's own: errno 0 means it succeeded.
 *
 * `homeprobe ops DEV` asks, after those lines, every call that changes the tree below /home or /home itself
 * (`PROBE op NAME errno=N`), each by its own route: a name below it, a path through `..` or through a symbolic
 * link, a descriptor of /home and the working directory there. It expects the archive's /home/kept/a, b, c and
 * /home/kept/empty/, and makes its own sources in /tmp. Then it mounts DEV (ext2) over /home with mount(2) and
 * creates /home/after-mount there: a repair mount. */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

static void op(const char *name, int err) {
    printf("PROBE op %s errno=%d\n", name, err);
}

/* 0 when the call answered 0, else its errno (-1 when it set none). */
static int rc(int r) {
    return r == 0 ? 0 : (errno ? errno : -1);
}

/* open(path, flags, 0644): 0 when it opened (the descriptor closed at once), else its errno. */
static int try_open(const char *path, int flags) {
    errno = 0;
    int fd = open(path, flags, 0644);
    if (fd < 0) return errno ? errno : -1;
    close(fd);
    return 0;
}

static int try_openat(int dfd, const char *path, int flags) {
    errno = 0;
    int fd = openat(dfd, path, flags, 0644);
    if (fd < 0) return errno ? errno : -1;
    close(fd);
    return 0;
}

/* The entries a listing of `path` reads (`.` and `..` among them), or -errno. */
static int count_entries(const char *path) {
    errno = 0;
    DIR *d = opendir(path);
    if (!d) return -(errno ? errno : 1);
    int n = 0;
    while (readdir(d)) n++;
    closedir(d);
    return n;
}

static void ops(const char *dev) {
    op("src", try_open("/tmp/src", O_CREAT | O_WRONLY));
    op("src2", try_open("/tmp/src2", O_CREAT | O_WRONLY));
    errno = 0;
    op("tmp-link", rc(symlink("/home", "/tmp/h")));
    op("open-write", try_open("/home/kept/a", O_WRONLY));
    op("open-trunc", try_open("/home/kept/a", O_WRONLY | O_TRUNC));
    errno = 0;
    op("truncate", rc(truncate("/home/kept/a", 0)));
    errno = 0;
    op("chmod", rc(chmod("/home/kept/a", 0600)));
    errno = 0;
    op("chown", rc(chown("/home/kept/a", 1, 1)));
    errno = 0;
    op("utimes", rc(utimensat(AT_FDCWD, "/home/kept/a", NULL, 0)));
    errno = 0;
    op("unlink", rc(unlink("/home/kept/b")));
    errno = 0;
    op("rmdir", rc(rmdir("/home/kept/empty")));
    errno = 0;
    op("rename-out", rc(rename("/home/kept/c", "/tmp/out")));
    errno = 0;
    op("rename-in", rc(rename("/tmp/src2", "/home/moved")));
    errno = 0;
    op("link-in", rc(link("/tmp/src", "/home/hard")));
    errno = 0;
    op("link-out", rc(link("/home/kept/a", "/tmp/hard-out")));
    errno = 0;
    op("symlink", rc(symlink("/tmp", "/home/sym")));
    errno = 0;
    op("mkfifo", rc(mkfifo("/home/fifo", 0644)));
    errno = 0;
    int s = socket(AF_UNIX, SOCK_STREAM, 0);
    if (s < 0) {
        op("bind", -2);
    } else {
        struct sockaddr_un sa;
        memset(&sa, 0, sizeof sa);
        sa.sun_family = AF_UNIX;
        strcpy(sa.sun_path, "/home/sock");
        errno = 0;
        op("bind", rc(bind(s, (struct sockaddr *)&sa, sizeof sa)));
        close(s);
    }
    op("dotdot-tmp", try_open("/tmp/../home/dd", O_CREAT | O_WRONLY));
    op("dotdot-home", try_open("/home/../home/dd2", O_CREAT | O_WRONLY));
    op("via-link", try_open("/tmp/h/via-link", O_CREAT | O_WRONLY));
    errno = 0;
    struct stat st;
    op("stat-below", rc(stat("/home/kept", &st)));
    errno = 0;
    int dfd = open("/home", O_RDONLY | O_DIRECTORY);
    op("dirfd", dfd < 0 ? (errno ? errno : -1) : 0);
    if (dfd >= 0) {
        op("openat", try_openat(dfd, "at", O_CREAT | O_WRONLY));
        errno = 0;
        op("mkdirat", rc(mkdirat(dfd, "atdir", 0755)));
        errno = 0;
        op("fchdir", rc(fchdir(dfd)));
        op("fchdir-create", try_open("rel", O_CREAT | O_WRONLY));
        errno = 0;
        op("fchdir-back", rc(chdir("/")));
        close(dfd);
    }
    int n = count_entries("/home");
    printf("PROBE op ls-home errno=%d entries=%d\n", n < 0 ? -n : 0, n < 0 ? 0 : n);
    errno = 0;
    op("chmod-point", rc(chmod("/home", 0755)));
    errno = 0;
    op("chown-point", rc(chown("/home", 0, 0)));
    errno = 0;
    op("utimes-point", rc(utimensat(AT_FDCWD, "/home", NULL, 0)));
    errno = 0;
    op("rmdir-point", rc(rmdir("/home")));
    errno = 0;
    int moved = rc(rename("/home", "/home-moved"));
    op("rename-point", moved);
    if (moved == 0) {
        errno = 0;
        op("rename-point-back", rc(rename("/home-moved", "/home")));
    }
    /* The repair: a disk mounted over /home by root, then a file made on it. */
    errno = 0;
    op("mount", rc(mount(dev, "/home", "ext2", 0, NULL)));
    errno = 0;
    int fd = open("/home/after-mount", O_CREAT | O_WRONLY | O_TRUNC, 0644);
    int made = fd < 0 ? (errno ? errno : -1) : 0;
    if (fd >= 0) {
        if (write(fd, "y", 1) != 1) made = errno ? errno : -1;
        if (fsync(fd) != 0 && made == 0) made = errno;
        close(fd);
    }
    op("create-after-mount", made);
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    char buf[4096];
    int fd = open("/proc/pax-fstab", O_RDONLY);
    if (fd < 0) {
        printf("PROBE fstab errno=%d\n", errno);
    } else {
        ssize_t n = read(fd, buf, sizeof buf - 1);
        close(fd);
        if (n < 0) {
            printf("PROBE fstab errno=%d\n", errno);
        } else {
            buf[n] = 0;
            printf("PROBE fstab errno=0\n");
            for (char *line = strtok(buf, "\n"); line; line = strtok(NULL, "\n")) printf("PROBE fstab-line %s\n", line);
        }
    }
    errno = 0;
    fd = open("/home/probe-written", O_CREAT | O_WRONLY | O_TRUNC, 0644);
    int created = fd < 0 ? errno : 0;
    if (fd >= 0) {
        if (write(fd, "x", 1) != 1) created = errno ? errno : -1;
        if (fsync(fd) != 0 && created == 0) created = errno;
        close(fd);
    }
    printf("PROBE create errno=%d\n", created);
    errno = 0;
    printf("PROBE mkdir errno=%d\n", mkdir("/home/probe-dir", 0755) == 0 ? 0 : errno);
    DIR *d = opendir("/");
    if (!d) {
        printf("PROBE ls-root errno=%d\n", errno);
    } else {
        int entries = 0, home = 0;
        struct dirent *e;
        while ((e = readdir(d))) {
            entries++;
            if (strcmp(e->d_name, "home") == 0) home = 1;
        }
        closedir(d);
        printf("PROBE ls-root errno=0 entries=%d home=%d\n", entries, home);
    }
    if (argc > 2 && strcmp(argv[1], "ops") == 0) ops(argv[2]);
    printf("PROBE DONE\n");
    fflush(stdout);
    sync();
    return 0;
}
