/* pax#652's probe (tests/mpx6-ext2.d/spin.py): run from /etc/pax-run with /dev/vda mounted at /mnt (ext2, by
   /etc/fstab). Its one argument names the row; it says `SPIN <row> call <what>` before each call that could fail to
   come back, `SPIN <name> rc=<r> errno=<e>` after it, `SPIN <name>=<n>` for a fact, and `SPIN DONE` at its end.
   Every source file is 'A' bytes, so any byte copied is checked against 'A'. Linux ABI calls only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/sendfile.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *row = "";

static void result(const char *name, long value) {
    int error = value < 0 ? errno : 0;
    printf("\nSPIN %s rc=%ld errno=%d\n", name, value, error);
    fflush(stdout);
}
static void fact(const char *name, long value) {
    printf("\nSPIN %s=%ld\n", name, value);
    fflush(stdout);
}
static void call(const char *what) {
    printf("\nSPIN %s call %s\n", row, what);
    fflush(stdout);
}
static int open_src(const char *name) {
    char p[64];
    snprintf(p, sizeof(p), "/mnt/%s", name);
    int fd = open(p, O_RDONLY);
    result("src-open", fd);
    return fd;
}
/* Whether `n` bytes at `b` are all 'A' (1), or how many were read when that is not `want` (0). */
static int all_a(const char *b, long n) {
    for (long i = 0; i < n; ++i) if (b[i] != 'A') return 0;
    return 1;
}
static void pos(const char *name, int fd) {
    result(name, lseek(fd, 0, SEEK_CUR));
}
/* Two copies from the source's own offset: the first meets a readable block (unless it is `first`), the second
   the unreadable one. `copy` makes one copy of up to `n` bytes; the drain reads back what it put, when it put
   anything (a drain never waits: the pipe's read end is non-blocking, so a silence is always the kernel's). */
static void twice(int src, long (*copy)(int, long), long (*drain)(char *, long), int first) {
    static char buf[16384];
    call("first");
    long r = copy(src, 8192);
    result("first", r);
    pos("pos-first", src);
    if (drain && r > 0) {
        long d = drain(buf, sizeof(buf));
        result("drained", d);
        fact("drained-a", d > 0 ? all_a(buf, d) : 0);
    }
    if (first) return;
    call("second");
    result("second", copy(src, 8192));
    pos("pos-second", src);
}

static int out = -1, in = -1; /* the copy's target, and where its bytes are read back */
static long to_out(int src, long n) { return sendfile(out, src, NULL, (size_t)n); }
static long by_range(int src, long n) { return copy_file_range(src, NULL, out, NULL, (size_t)n, 0); }
static long by_splice(int src, long n) { return splice(src, NULL, out, NULL, (size_t)n, 0); }
static long from_in(char *b, long n) { return read(in, b, (size_t)n); }
static long from_file(char *b, long n) { return pread(in, b, (size_t)n, 0); }

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    row = argv[1];
    printf("\nSPIN %s start\n", row);
    fflush(stdout);
    if (!strcmp(row, "elf-before") || !strcmp(row, "elf-after")) {
        /* the run list's lines around the exec of /mnt/prog (or /mnt/proggood) */
        if (!strcmp(row, "elf-after")) puts("\nSPIN DONE");
        fflush(stdout);
        return 0;
    }
    int pipefd[2];
    if (!strcmp(row, "control")) {
        /* every target from the whole file `good`, each from offset 0: as before */
        int src = open_src("good");
        static char b[16384];
        out = open("/dev/null", O_WRONLY);
        call("null");
        result("null", sendfile(out, src, NULL, 8192));
        close(out);
        lseek(src, 0, SEEK_SET);
        call("console");
        result("console", sendfile(1, src, NULL, 4096));
        if (pipe(pipefd) == 0) {
            fcntl(pipefd[0], F_SETFL, O_NONBLOCK);
            lseek(src, 0, SEEK_SET);
            call("pipe");
            result("pipe", sendfile(pipefd[1], src, NULL, 8192));
            long d = read(pipefd[0], b, sizeof(b));
            fact("pipe-a", d == 8192 && all_a(b, d));
            lseek(src, 0, SEEK_SET);
            call("splice");
            result("splice", splice(src, NULL, pipefd[1], NULL, 8192, 0));
            d = read(pipefd[0], b, sizeof(b));
            fact("splice-a", d == 8192 && all_a(b, d));
            close(pipefd[0]);
            close(pipefd[1]);
        }
        out = open("/tmp/file", O_CREAT | O_RDWR | O_TRUNC, 0600);
        lseek(src, 0, SEEK_SET);
        call("file");
        result("file", sendfile(out, src, NULL, 8192));
        long d = pread(out, b, sizeof(b), 0);
        fact("file-a", d == 8192 && all_a(b, d));
        out = open("/tmp/copy", O_CREAT | O_RDWR | O_TRUNC, 0600);
        lseek(src, 0, SEEK_SET);
        call("copy");
        result("copy", copy_file_range(src, NULL, out, NULL, 8192, 0));
        d = pread(out, b, sizeof(b), 0);
        fact("copy-a", d == 8192 && all_a(b, d));
        out = open("/dev/vdb", O_WRONLY);
        lseek(src, 0, SEEK_SET);
        call("node");
        result("node", sendfile(out, src, NULL, 8192));
        int back = open("/dev/vdb", O_RDONLY);
        d = pread(back, b, 8192, 0);
        fact("node-a", d == 8192 && all_a(b, d));
        int m = open("/dev/ptmx", O_RDWR | O_NOCTTY | O_NONBLOCK);
        int unlock = 0;
        unsigned n = 0;
        if (m >= 0 && ioctl(m, TIOCSPTLCK, &unlock) == 0 && ioctl(m, TIOCGPTN, &n) == 0) {
            char path[32];
            snprintf(path, sizeof(path), "/dev/pts/%u", n);
            out = open(path, O_WRONLY | O_NOCTTY);
            lseek(src, 0, SEEK_SET);
            call("pty");
            result("pty", sendfile(out, src, NULL, 64));
            usleep(100000);
            d = read(m, b, sizeof(b));
            fact("pty-read", d);
        }
        puts("\nSPIN DONE");
        return 0;
    }
    const char *file = (!strcmp(row, "null-first") || !strcmp(row, "node") || !strcmp(row, "pty")) ? "badfirst"
        : !strncmp(row, "eio-", 4) ? "good" : "bad";
    int first = !strcmp(file, "badfirst");
    int src = open_src(file);
    if (src < 0) { puts("\nSPIN DONE"); return 0; }
    if (!strcmp(row, "null") || !strcmp(row, "null-first")) {
        out = open("/dev/null", O_WRONLY);
        twice(src, to_out, NULL, first);
    } else if (!strcmp(row, "pipe") || !strcmp(row, "eio-pipe") || !strcmp(row, "splice")) {
        if (pipe(pipefd) != 0) { result("pipe", -1); puts("\nSPIN DONE"); return 0; }
        out = pipefd[1]; in = pipefd[0];
        fcntl(in, F_SETFL, O_NONBLOCK);
        twice(src, !strcmp(row, "splice") ? by_splice : to_out, from_in, first);
    } else if (!strcmp(row, "console")) {
        out = 1;
        twice(src, to_out, NULL, first);
    } else if (!strcmp(row, "file") || !strcmp(row, "copy")) {
        out = open("/tmp/out", O_CREAT | O_RDWR | O_TRUNC, 0600);
        in = out;
        result("out-open", out);
        twice(src, !strcmp(row, "copy") ? by_range : to_out, from_file, first);
        struct stat st;
        fact("out-size", fstat(out, &st) == 0 ? (long)st.st_size : -1);
    } else if (!strcmp(row, "node")) {
        /* the second disk's node: nothing may reach it */
        out = open("/dev/vdb", O_WRONLY);
        result("out-open", out);
        twice(src, to_out, NULL, first);
        int back = open("/dev/vdb", O_RDONLY);
        static char z[4096];
        long n = pread(back, z, sizeof(z), 0);
        int zero = n == 4096;
        for (long i = 0; i < n; ++i) if (z[i]) zero = 0;
        fact("node-untouched", zero);
    } else if (!strcmp(row, "pty")) {
        /* the master by /dev/ptmx, unlocked and numbered by its two ioctls (tests/mpx6-smp.d/probe.c's way) */
        int m = open("/dev/ptmx", O_RDWR | O_NOCTTY | O_NONBLOCK);
        result("ptm-open", m);
        int unlock = 0;
        unsigned n = 0;
        if (m >= 0 && ioctl(m, TIOCSPTLCK, &unlock) == 0 && ioctl(m, TIOCGPTN, &n) == 0) {
            char path[32];
            snprintf(path, sizeof(path), "/dev/pts/%u", n);
            out = open(path, O_WRONLY | O_NOCTTY);
            result("pts-open", out);
            twice(src, to_out, NULL, first);
            static char q[256];
            result("ptm-read", read(m, q, sizeof(q)));
        } else {
            result("pts-open", -1);
        }
    } else {
        result("unknown-row", -1);
    }
    puts("\nSPIN DONE");
    fflush(stdout);
    return 0;
}
