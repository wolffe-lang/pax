/* A shared writable mapping on a disk that stops taking writes (tests/mpx6-ext2.d/mapped.py).
   `mapped run KIB MODE`: /m (the failing disk: a USB disk pulled, MODE usb, or a disk whose writes to the mapped
   file's blocks always fail, MODE blk) holds `m`, KIB KiB; /other (a healthy virtio disk) holds r0, r1, r3, rmap,
   rexit (1 MiB each) and `hello` (this program). The file is mapped MAP_SHARED and every page written; then the
   failure (`MAP pull`, the harness pulls the disk; or `MAP armed`); then /other read at once, after one flusher turn
   (6 s) and after three (16 s); /other/hello and /bin/mapped run; the mapping unmapped and /other read again after a
   turn. `mapped after` (the next command) reads /other once more after the first program's exit. `mapped hello`
   says so and exits 0. Every line `MAP <what> ...` at column 0. Linux ABI calls only.
   MODE usbw (the pull fix's usb-3mw rows): as usb, but `m` runs 1 MiB past the mapping, and just before the pull
   the first 64 KiB of that tail are read (`MAP warm`): their reads go through the file's inode and indirect block,
   so those metadata are in the cache at the pull. /other's r0 is read first (`MAP read pre0`), so the read at once
   after the pull finds it cached and takes no buffer back (kit-usbpull-red: that 1 MiB read took the warm blocks
   back). After the read at once, the file's last page is asked for (`MAP touch`), past any read-ahead of the warm
   read (kit-usbpull-p13: a page 64 KiB on came from read-ahead): its lookup finds the metadata in the cache, and its
   data read fails, -1 EIO; 0 bytes means the lookup itself failed. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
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
    printf("\nMAP ");
    vprintf(fmt, ap);
    printf("\n");
    fflush(stdout);
    va_end(ap);
}
/* The host writes r-files with this pattern, `t` the file's own byte. */
static int right_at(const char *b, long n, long off, int t) {
    for (long i = 0; i < n; ++i) if (b[i] != (char)(((off + i) * 13 + t) & 255)) return 0;
    return 1;
}
static void read_back(const char *what, const char *path, int t, long t0) {
    long s = now_ms(), got = 0;
    int err = 0, right = 1;
    int fd = open(path, O_RDONLY);
    if (fd < 0) { err = errno; right = 0; }
    while (fd >= 0 && got >= 0 && got < MIB) {
        size_t want = (size_t)(MIB - got); /* got in [0, MIB), so want in [1, MIB]: the buffer's size at most */
        ssize_t r = read(fd, buf, want);
        if (r < 0) { err = errno; right = 0; break; }
        if (r == 0 || r > (ssize_t)want) break;
        if (!right_at(buf, r, got, t)) right = 0;
        got += r;
    }
    if (fd >= 0) close(fd);
    say("read %s bytes=%ld errno=%d right=%d ms=%ld at=%ld", what, got, err, right && got == MIB, now_ms() - s,
        now_ms() - t0);
}
static void until(long t0, long ms) {
    while (now_ms() - t0 < ms) usleep(50000);
}
static int gone(const char *node) {
    struct stat st;
    return stat(node, &st) != 0;
}
static int marked(const char *path, const char *want) {
    char b[32] = {0};
    int fd = open(path, O_RDONLY);
    if (fd < 0) return 0;
    ssize_t n = read(fd, b, sizeof(b) - 1);
    close(fd);
    return n > 0 && !strncmp(b, want, strlen(want));
}
/* Run `path hello`: its exit status, or 1000 + a signal, or 200 + errno when execve failed. */
static void run_hello(const char *what, const char *path, long t0) {
    long s = now_ms();
    pid_t p = fork();
    if (p == 0) {
        char *argv[] = {(char *)path, (char *)"hello", NULL};
        char *envp[] = {NULL};
        execve(path, argv, envp);
        _exit(200 + (errno & 31));
    }
    int st = 0;
    long res = -1;
    if (p > 0 && waitpid(p, &st, 0) == p) res = WIFEXITED(st) ? WEXITSTATUS(st) : 1000 + WTERMSIG(st);
    say("exec %s status=%ld ms=%ld at=%ld", what, res, now_ms() - s, now_ms() - t0);
}

int main(int argc, char **argv) {
    if (argc >= 2 && !strcmp(argv[1], "hello")) {
        say("hello");
        return 0;
    }
    if (argc >= 2 && !strcmp(argv[1], "after")) {
        long t0 = now_ms();
        until(t0, 6000);
        read_back("exited", "/other/rexit", 'e', t0);
        say("DONE");
        return 0;
    }
    if (argc < 4 || strcmp(argv[1], "run")) return 2;
    long kib = strtol(argv[2], NULL, 10);
    const char *mode = argv[3];
    int layout = marked("/m/which", "fail") && marked("/other/which", "other");
    say("layout %s", layout ? "ok" : "wrong");
    int fd = open("/m/m", O_RDWR);
    long size = kib * 1024L;
    char *map = fd >= 0 ? mmap(NULL, (size_t)size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0) : MAP_FAILED;
    if (map == MAP_FAILED) {
        say("map failed errno=%d", errno);
        return 1;
    }
    for (long off = 0; off < size; off += 4096) memset(map + off, (int)(off / 4096) & 255, 4096);
    say("written pages=%ld", size / 4096);
    long t0;
    int warm = !strcmp(mode, "usbw");
    if (warm) {
        read_back("pre0", "/other/r0", '0', now_ms());
        errno = 0;
        ssize_t w = pread(fd, buf, 65536, size);
        say("warm bytes=%ld errno=%d right=%d", (long)w, w < 0 ? errno : 0, w == 65536 && right_at(buf, w, size, 'm'));
    }
    if (!strncmp(mode, "usb", 3)) {
        say("pull");
        long s = now_ms();
        while (!gone("/dev/sda1") && now_ms() - s < 60000) usleep(20000);
        t0 = now_ms();
        say("gone ms=%ld", gone("/dev/sda1") ? t0 - s : -1L);
    } else {
        t0 = now_ms();
        say("armed");
    }
    read_back("at0", "/other/r0", '0', t0);
    if (warm) {
        struct stat st;
        long last = fstat(fd, &st) == 0 ? (long)st.st_size - 4096 : size;
        errno = 0;
        ssize_t t = pread(fd, buf, 4096, last);
        say("touch rc=%ld errno=%d", (long)t, t < 0 ? errno : 0);
    }
    until(t0, 6000);
    read_back("after1", "/other/r1", '1', t0);
    until(t0, 16000);
    read_back("after3", "/other/r3", '3', t0);
    run_hello("other", "/other/hello", t0);
    run_hello("root", "/bin/mapped", t0);
    long u = now_ms();
    int r = munmap(map, (size_t)size);
    say("munmap rc=%d errno=%d ms=%ld", r, r ? errno : 0, now_ms() - u);
    until(u, 6000);
    read_back("unmapped", "/other/rmap", 'u', t0);
    close(fd);
    say("first done");
    return 0;
}
