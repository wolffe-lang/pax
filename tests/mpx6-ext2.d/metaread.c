/* pax#926's probe (tests/mpx6-ext2.d/metaread.py): run from /etc/pax-run as `/bin/meta <boot>`, /dev/vda mounted at
   /mnt and, for the late boots, /dev/vdb at /mnt2 (both by /etc/fstab). Each call that could fail to come back is
   said first (`META call <check>`), its answer after it (`META <check> rc=<r> errno=<e>`), a fact as
   `META <check>-<what>=<value>`, a text as `META <check>-path=<text>`, and `META DONE` at the end. Every answer is
   judged by metaread.py, never here. Linux ABI calls only.

   Boots: dir, map and cut find a block of the volume's metadata failing from the start (QEMU's blkdebug); gd,
   itable and cwd open what they need, then write the disk's last 4 KiB block (no part of the file system: the
   volume is mounted read-only, so this is the disk's only write, and it switches blkdebug's rule on), then read
   all of /mnt2/fill so the cache gives back the volume's blocks, then ask again. ctl-s and ctl-l are the same calls
   on a disk that reads. /mnt/f's block k holds the byte k % 255 + 1; /mnt/h's block k the byte (7k + 3) % 255 + 1:
   never 0, so no block of either reads like a hole. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#define BLK 4096L
#define F_SIZE (800L * BLK)        /* /mnt/f: 3200 KiB, blocks 12.. behind its single indirect block */
#define F_FAR (784L * BLK)         /* 3136 KiB: behind the single indirect block */
#define H_SIZE (1100L * BLK)       /* /mnt/h: blocks 1036.. behind its double indirect block */
#define H_DEEP (1040L * BLK)       /* a block under the double indirect block's first child */
#define TAIL_OFF (16383L * BLK)    /* the disk's last 4 KiB block: the file system is 16128 blocks */
#define SL_TARGET "/mnt/b/././././././././././././././././././././././././././././././././././././././././././././/stay" /* 100 bytes: a slow link */

static char buf[65536];

static void say(const char *fmt, ...) {
    char line[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof(line) - 2, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    if ((size_t)n > sizeof(line) - 3) n = (int)sizeof(line) - 3;
    /* a line of its own: the kernel's lines share the console */
    char out[520];
    int k = snprintf(out, sizeof(out), "\n%.*s\n", n, line);
    if (k > 0) {
        ssize_t w = write(1, out, (size_t)k);
        (void)w;
    }
}
static void call(const char *check) { say("META call %s", check); }
static long answer(const char *check, long rc) {
    int e = rc < 0 ? errno : 0;
    say("META %s rc=%ld errno=%d", check, rc, e);
    return rc;
}
static void fact(const char *check, const char *what, long v) { say("META %s-%s=%ld", check, what, v); }

/* Whether the n bytes at b, from byte `off`, are file f's (fh 0) or h's (fh 1) pattern. */
static int pattern_ok(const char *b, long n, long off, int fh) {
    for (long i = 0; i < n; ++i) {
        long k = (off + i) / BLK;
        unsigned char want = (unsigned char)(fh ? (7 * k + 3) % 255 + 1 : k % 255 + 1);
        if ((unsigned char)b[i] != want) return 0;
    }
    return 1;
}
static int zeros(const char *b, long n) {
    for (long i = 0; i < n; ++i) if (b[i] != 0) return 0;
    return 1;
}

static void c_stat(const char *check, const char *path) {
    struct stat st;
    call(check);
    answer(check, stat(path, &st));
}
static void c_open(const char *check, const char *path) {
    call(check);
    int fd = (int)answer(check, open(path, O_RDONLY));
    if (fd >= 0) close(fd);
}
static void c_creat(const char *check, const char *path) {
    call(check);
    int fd = (int)answer(check, open(path, O_CREAT | O_EXCL | O_WRONLY, 0644));
    if (fd >= 0) close(fd);
}
static void c_rc(const char *check, long rc) { answer(check, rc); }

/* getdents64 to the end or an error: the names other than `.` and `..`, the dots, whether `seek` was among the
   names, and the last answer. */
static void c_getdents(const char *check, int fd, const char *seek) {
    long names = 0, dots = 0, seen = 0, r;
    call(check);
    for (;;) {
        r = syscall(SYS_getdents64, fd, buf, sizeof(buf));
        if (r <= 0) break;
        for (long o = 0; o < r;) {
            unsigned short reclen;
            memcpy(&reclen, buf + o + 16, sizeof(reclen));
            const char *name = buf + o + 19;
            if (!strcmp(name, ".") || !strcmp(name, "..")) dots++;
            else {
                names++;
                if (seek && !strcmp(name, seek)) seen = 1;
            }
            if (reclen == 0) break;
            o += reclen;
        }
    }
    int e = r < 0 ? errno : 0;
    fact(check, "names", names);
    fact(check, "dots", dots);
    fact(check, "seen", seen);
    say("META %s rc=%ld errno=%d", check, r, e);
}
static void c_getdents_path(const char *check, const char *path, const char *seek) {
    int fd = open(path, O_RDONLY | O_DIRECTORY);
    if (fd < 0) {
        answer(check, fd);
        return;
    }
    c_getdents(check, fd, seek);
    close(fd);
}

/* A program run in a child: execve of `path`, or execveat of `fd` with AT_EMPTY_PATH. rc 0 when the exec went
   through (the child's status after), else -1 with the exec's errno, sent back on a close-on-exec pipe. */
static void c_exec(const char *check, const char *path, int fd) {
    int p[2];
    call(check);
    if (pipe2(p, O_CLOEXEC) != 0) {
        answer(check, -1);
        return;
    }
    pid_t pid = fork();
    if (pid < 0) {
        answer(check, -1);
        return;
    }
    if (pid == 0) {
        char *argv[] = {"prog", NULL};
        char *envp[] = {NULL};
        close(p[0]);
        if (fd >= 0) syscall(SYS_execveat, fd, "", argv, envp, AT_EMPTY_PATH);
        else execve(path, argv, envp);
        int e = errno;
        ssize_t w = write(p[1], &e, sizeof(e));
        (void)w;
        _exit(127);
    }
    close(p[1]);
    int e = 0;
    ssize_t n = read(p[0], &e, sizeof(e));
    close(p[0]);
    int st = 0;
    waitpid(pid, &st, 0);
    if (n == (ssize_t)sizeof(e)) say("META %s rc=-1 errno=%d", check, e);
    else say("META %s rc=0 errno=0", check);
    fact(check, "status", WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st));
}

static void c_getcwd(const char *check) {
    char p[256];
    call(check);
    char *r = getcwd(p, sizeof(p));
    answer(check, r ? (long)strlen(p) + 1 : -1);
    if (r) say("META %s-path=%s", check, p);
}

/* pread of `n` at `off`: the answer, then whether the bytes are the file's (ok) or zeros. */
static void c_pread(const char *check, int fd, long n, long off, int fh) {
    call(check);
    long r = answer(check, pread(fd, buf, (size_t)n, off));
    if (r > 0) {
        fact(check, "ok", pattern_ok(buf, r, off, fh));
        fact(check, "zeros", zeros(buf, r));
    }
}

static void c_readlink(const char *check, const char *path) {
    call(check);
    long r = answer(check, readlink(path, buf, 256));
    if (r >= 0) fact(check, "match", r == (long)strlen(SL_TARGET) && !memcmp(buf, SL_TARGET, (size_t)r));
}

static long fsize(int fd) {
    struct stat st;
    return fstat(fd, &st) == 0 ? (long)st.st_size : -1;
}

/* --- the boots ---------------------------------------------------------------------------------------------- */

/* A directory block that cannot be read (a's, m's), the volume read-write. Every name in a: f1, prog, k1, k2, k3. */
static void boot_dir(int ctl) {
    char p[256];
    struct stat st;
    c_stat("D-stat", "/mnt/a/f1");
    c_open("D-open", "/mnt/a/f1");
    call("D-access");
    c_rc("D-access", access("/mnt/a/f1", F_OK));
    call("D-readlink");
    c_rc("D-readlink", readlink("/mnt/a/f1", p, sizeof(p)));
    c_exec("D-exec", "/mnt/a/prog", -1);
    c_getdents_path("D-getdents", "/mnt/a", NULL);
    call("D-chdir");
    c_rc("D-chdir", chdir("/mnt/a"));
    c_open("D-relopen", "f1");
    c_getcwd("D-getcwd");
    call("D-chdir-root");
    c_rc("D-chdir-root", chdir("/"));
    if (ctl) {
        call("D-absent");
        c_rc("D-absent", stat("/mnt/a/nothere", &st));
    }
    call("D-unlink");
    c_rc("D-unlink", unlink("/mnt/a/k1"));
    call("D-rename-src");
    c_rc("D-rename-src", rename("/mnt/a/k2", "/mnt/r"));
    call("D-link-src");
    c_rc("D-link-src", link("/mnt/a/k3", "/mnt/l"));
    c_creat("D-excl-old", "/mnt/a/f1");
    call("D-mkdir-old");
    c_rc("D-mkdir-old", mkdir("/mnt/a/f1", 0755));
    c_creat("D-excl-new", "/mnt/a/new");
    call("D-link-into");
    c_rc("D-link-into", link("/mnt/g", "/mnt/a/l"));
    call("D-rename-into");
    c_rc("D-rename-into", rename("/mnt/g2", "/mnt/a/r"));
    call("D-symlink-into");
    c_rc("D-symlink-into", symlink("x", "/mnt/a/s"));
    call("D-rename-dir");
    c_rc("D-rename-dir", rename("/mnt/m", "/mnt/b/m2"));
    call("D-rmdir");
    c_rc("D-rmdir", rmdir("/mnt/a"));
}

/* big's single indirect block, f's single indirect block and sl's block cannot be read; read-write. */
static void boot_map(void) {
    struct stat st;
    int rw = open("/mnt/f", O_RDWR);
    answer("M-open-rw", rw);
    c_stat("M-stat-t", "/mnt/big/t");
    c_getdents_path("M-getdents", "/mnt/big", "t");
    c_creat("M-excl-t", "/mnt/big/t");
    c_creat("M-excl-n", "/mnt/big/n");
    int fd = open("/mnt/f", O_RDONLY);
    answer("M-open", fd);
    c_pread("M-pread-0", fd, BLK, 0, 0);
    c_pread("M-pread-ind", fd, BLK, F_FAR, 0);
    /* every byte from 0 in 64 KiB reads, to the end or an error */
    call("M-seqread");
    long total = 0, r;
    while ((r = pread(fd, buf, sizeof(buf), total)) > 0) total += r;
    int e = r < 0 ? errno : 0;
    fact("M-seqread", "total", total);
    say("META M-seqread rc=%ld errno=%d", r, e);
    call("M-punch");
    c_rc("M-punch", fallocate(rw, FALLOC_FL_PUNCH_HOLE | FALLOC_FL_KEEP_SIZE, F_FAR, BLK));
    call("M-ftruncate");
    c_rc("M-ftruncate", ftruncate(rw, 2 * BLK));
    fact("M-size-after", "size", fsize(rw));
    c_readlink("M-readlink-sl", "/mnt/sl");
    c_stat("M-stat-sl", "/mnt/sl");
    call("M-lstat-sl");
    long lr = answer("M-lstat-sl", lstat("/mnt/sl", &st));
    if (lr == 0) fact("M-lstat-sl", "size", (long)st.st_size);
    if (fd >= 0) close(fd);
    if (rw >= 0) close(rw);
}

/* h's double indirect block's first child cannot be read: truncate meets it after it began. */
static void boot_cut(void) {
    int rw = open("/mnt/h", O_RDWR);
    answer("K-open", rw);
    call("K-ftruncate");
    c_rc("K-ftruncate", ftruncate(rw, 2 * BLK));
    fact("K-size", "size", fsize(rw));
    c_pread("K-head", rw, 2 * BLK, 0, 1);
    c_pread("K-hole", rw, BLK, 2 * BLK, 1);
    c_pread("K-hole-deep", rw, BLK, H_DEEP, 1);
    if (rw >= 0) close(rw);
}

/* The disk's last block written through its node: the volume's only write, which switches blkdebug's rule on.
   Then every byte of /mnt2/fill read, so the cache gives the volume's blocks back. */
static void flip_and_evict(void) {
    call("flip");
    int d = open("/dev/vda", O_WRONLY);
    memset(buf, 0x5a, BLK);
    long r = d >= 0 ? pwrite(d, buf, BLK, TAIL_OFF) : -1;
    answer("flip", r);
    if (d >= 0) close(d);
    call("evict");
    int f = open("/mnt2/fill", O_RDONLY);
    long total = 0, n = -1;
    if (f >= 0) {
        while ((n = read(f, buf, sizeof(buf))) > 0) total += n;
        close(f);
    }
    fact("evict", "total", total);
    answer("evict", f < 0 ? -1 : n);
}

/* The late boots: what is opened before the switch, asked again after it. */
static void boot_late(const char *x, int files, int cwd) {
    char c[64];
    int fd = -1, dfd = -1, pfd = -1, xfd = -1;
    if (files) {
        fd = open("/mnt/f", O_RDONLY);
        answer("pre-open", fd);
        c_pread("pre-read", fd, BLK, 0, 0);
        dfd = open("/mnt", O_RDONLY | O_DIRECTORY);
        answer("pre-dir", dfd);
        pfd = open("/mnt/prog", O_RDONLY);
        answer("pre-prog", pfd);
    }
    if (cwd) {
        call("pre-chdir");
        c_rc("pre-chdir", chdir("/mnt/p/c"));
        xfd = open("/mnt/p/x", O_RDONLY);
        answer("pre-x", xfd);
        if (xfd >= 0) close(xfd);
    }
    flip_and_evict();
    if (files) {
        snprintf(c, sizeof(c), "%s-pread-far", x);
        c_pread(c, fd, BLK, F_FAR, 0);
        snprintf(c, sizeof(c), "%s-pread-0", x);
        c_pread(c, fd, BLK, 0, 0);
        snprintf(c, sizeof(c), "%s-stat", x);
        c_stat(c, "/mnt/f");
        snprintf(c, sizeof(c), "%s-getdents", x);
        if (dfd >= 0) c_getdents(c, dfd, "f");
        else answer(c, -1);
        snprintf(c, sizeof(c), "%s-fexec", x);
        c_exec(c, NULL, pfd);
        snprintf(c, sizeof(c), "%s-fstat", x);
        fact(c, "size", fsize(fd));
    }
    if (cwd) {
        snprintf(c, sizeof(c), "%s-getcwd", files ? "L" : "C");
        c_getcwd(c);
        snprintf(c, sizeof(c), "%s-dotdot", files ? "L" : "C");
        c_open(c, "../x");
        snprintf(c, sizeof(c), "%s-open-y", files ? "L" : "C");
        call(c);
        int y = (int)answer(c, open("y", O_RDONLY));
        if (y >= 0) {
            long n = read(y, buf, 16);
            fact(c, "ok", n == 2 && !memcmp(buf, "y\n", 2));
            close(y);
        }
        snprintf(c, sizeof(c), "%s-chdir-root", files ? "L" : "C");
        call(c);
        c_rc(c, chdir("/"));
        snprintf(c, sizeof(c), "%s-getcwd-root", files ? "L" : "C");
        c_getcwd(c);
    }
}

int main(int argc, char **argv) {
    const char *boot = argc > 1 ? argv[1] : "";
    say("META %s start", boot);
    if (!strcmp(boot, "dir")) boot_dir(0);
    else if (!strcmp(boot, "map")) boot_map();
    else if (!strcmp(boot, "cut")) boot_cut();
    else if (!strcmp(boot, "ctl-s")) {
        boot_dir(1);
        boot_map();
        boot_cut();
    } else if (!strcmp(boot, "gd")) boot_late("G", 1, 0);
    else if (!strcmp(boot, "itable")) boot_late("I", 1, 0);
    else if (!strcmp(boot, "cwd")) boot_late("C", 0, 1);
    else if (!strcmp(boot, "ctl-l")) boot_late("L", 1, 1);
    else {
        say("META unknown boot %s", boot);
        return 2;
    }
    call("sync");
    sync();
    say("META DONE");
    return 0;
}
