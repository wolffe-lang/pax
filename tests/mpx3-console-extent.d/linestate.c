/* What a numbered terminal costs, whom it belongs to and what is left of it.
 *   linestate stale     a descriptor kept past its session's end answers as a hung-up terminal and never
 *                       reaches the next session on the same name (Linux's answers: tests/mpx5-pty.d/linux,
 *                       probe-root.txt H4 to H14)
 *   linestate frames    names cost nothing, a first open its state, input ring and two grids, nothing later
 *   linestate refuse    no memory for one more: ENOMEM, the open one intact, and room once memory is back
 *   linestate count N   pax.vts=N: the names tty1 to ttyN, each with its number, and no other
 * One line a mode: `linestate: MODE ok ...` or `linestate: MODE FAIL ...`. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>

static const char *mode;
#define NEED(ok, ...) do { if (!(ok)) { int e_ = errno; printf("linestate: %s FAIL line %d: ", mode, __LINE__); \
    printf(__VA_ARGS__); printf(" (errno %d)\n", e_); exit(1); } } while (0)
#define FREE_FLAGS (O_RDWR | O_NOCTTY | O_NONBLOCK)

static long memory(const char *key) {
    static char b[8192];
    int fd = open("/proc/meminfo", O_RDONLY);
    NEED(fd >= 0, "meminfo");
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    b[n > 0 ? n : 0] = 0;
    char *at = strstr(b, key);
    NEED(at, "no %s", key);
    return strtol(at + strlen(key), 0, 10) / 4;
}
static long pages(void) { return memory("MemFree:"); }

/* The bytes waiting on `fd`, compared whole. */
static int holds(int fd, const char *want) {
    char b[64];
    ssize_t n = read(fd, b, sizeof b);
    return n == (ssize_t)strlen(want) && !memcmp(b, want, n);
}
static int say(int fd, const char *s) { return write(fd, s, strlen(s)) == (ssize_t)strlen(s); }
static void raw(int fd) {
    struct termios t;
    NEED(!tcgetattr(fd, &t), "tcgetattr");
    t.c_lflag &= ~(ICANON | ECHO);
    t.c_cc[VMIN] = 1;
    t.c_cc[VTIME] = 0;
    NEED(!tcsetattr(fd, TCSANOW, &t), "tcsetattr");
}

static void round_of(int reader) {
    int told[2], go[2];
    NEED(!pipe(told) && !pipe(go), "pipe");
    int old = open("/dev/tty2", FREE_FLAGS);
    NEED(old >= 0, "tty2");
    char c = 0;
    pid_t s = fork();
    NEED(s >= 0, "fork");
    if (!s) {
        close(go[1]);
        signal(SIGHUP, SIG_IGN);
        NEED(setsid() > 0, "setsid");
        int fd = open("/dev/tty2", O_RDWR);
        NEED(fd >= 0 && tcgetsid(fd) == getpid(), "not the controlling terminal");
        raw(fd);
        struct winsize z = {11, 22, 0, 0};
        NEED(!ioctl(fd, TIOCSWINSZ, &z) && say(fd, "\033[5;6Hsecret"), "session");
        if (!reader) NEED(say(fd, "\033[6n"), "query");
        NEED(write(told[1], "s", 1) == 1 && read(go[0], &c, 1) == 1, "handshake");
        _exit(0);
    }
    NEED(read(told[0], &c, 1) == 1 && c == 's', "the session did not start");
    pid_t r = 0;
    if (reader && !(r = fork())) {
        int fd = open("/dev/tty2", O_RDWR | O_NOCTTY); /* waits with no limit of its own */
        alarm(20);
        NEED(fd >= 0 && write(told[1], "r", 1) == 1, "reader");
        ssize_t n = read(fd, &c, 1);
        NEED(!n, "a waiting reader got %zd", n);
        _exit(0);
    }
    if (reader) {
        NEED(read(told[0], &c, 1) == 1 && c == 'r', "the reader did not start");
        usleep(300000);
        NEED(!waitpid(r, 0, WNOHANG), "the reader did not wait");
    }
    NEED(write(go[1], "x", 1) == 1, "go");
    int status = -1;
    NEED(waitpid(s, &status, 0) == s && !status, "session status %x", status);
    if (reader) NEED(waitpid(r, &status, 0) == r && !status, "waiting reader status %x", status);
    struct pollfd p = {old, POLLIN | POLLOUT, 0};
    struct winsize z;
    struct termios t;
    int n;
    NEED(poll(&p, 1, 0) == 1 && p.revents == (POLLIN | POLLOUT | POLLERR | POLLHUP), "old poll %x", p.revents);
    for (int i = 0; i < 2; i++) NEED(!read(old, &c, 1), "old read");
    NEED(write(old, "x", 1) < 0 && errno == EIO, "old write");
    NEED(ioctl(old, TIOCGWINSZ, &z) < 0 && errno == EIO, "old size");
    NEED(ioctl(old, FIONREAD, &n) < 0 && errno == EIO, "old count");
    NEED(tcgetattr(old, &t) < 0 && errno == EIO, "old modes");
    int new = open("/dev/tty2", FREE_FLAGS);
    NEED(new >= 0, "the name again");
    NEED(!tcgetattr(new, &t) && (t.c_lflag & (ICANON | ECHO)) == (ICANON | ECHO), "modes inherited");
    NEED(!ioctl(new, TIOCGWINSZ, &z) && z.ws_row != 11 && z.ws_col != 22, "size inherited");
    raw(new);
    NEED(read(new, &c, 1) < 0 && errno == EAGAIN, "input inherited");
    NEED(say(new, "\033[6n") && !read(old, &c, 1), "the new session's answer on the old descriptor");
    NEED(write(old, "\033[9;9H", 6) < 0 && holds(new, "\033[1;1R"), "cursor inherited or moved");
    close(new);
    close(old);
    close(told[0]); close(told[1]); close(go[0]); close(go[1]);
}

static void stale(void) {
    round_of(1);
    long before = pages();
    round_of(0);
    round_of(0);
    NEED(pages() == before, "%ld pages kept", before - pages());
    printf("linestate: stale ok\n");
}

/* The names in /dev that are a terminal's number, tty0 apart; -1 when one is not as it should be. */
static int listed(int most) {
    DIR *d = opendir("/dev");
    struct dirent *e;
    int n = 0, serial = 0;
    NEED(d, "/dev");
    while ((e = readdir(d))) {
        char *end;
        serial += !strcmp(e->d_name, "ttyS0");
        if (strncmp(e->d_name, "tty", 3) || e->d_name[3] < '1' || e->d_name[3] > '9') continue;
        long v = strtol(e->d_name + 3, &end, 10);
        if (*end || v > most) { n = -1; break; }
        n++;
    }
    closedir(d);
    return serial == 1 ? n : -1;
}

static void count(int most) {
    char name[32];
    struct stat st, serial;
    NEED(!stat("/dev/ttyS0", &serial), "ttyS0");
    listed(most); /* the C library's own memory for a directory, and for the file below */
    pages();
    long before = pages();
    for (int i = 1; i <= most; i++) {
        snprintf(name, sizeof name, "/dev/tty%d", i);
        NEED(!stat(name, &st) && S_ISCHR(st.st_mode) && (int)minor(st.st_rdev) == i, "%s", name);
        NEED(major(st.st_rdev) == (i < 64 ? 4 : 60) && st.st_rdev != serial.st_rdev, "%s's number", name);
    }
    int bad[] = {most + 1, most + 10, most * 10};
    for (int i = 0; i < 3; i++) {
        snprintf(name, sizeof name, "/dev/tty%d", bad[i]);
        NEED(open(name, FREE_FLAGS) < 0 && errno == ENOENT, "%s", name);
    }
    NEED(stat("/dev/tty01", &st) < 0 && errno == ENOENT, "tty01");
    NEED(stat("/dev/tty2x", &st) < 0 && errno == ENOENT, "tty2x");
    int seen = listed(most);
    NEED(seen == most, "%d names", seen);
    NEED(pages() == before, "names cost %ld pages", before - pages());
    snprintf(name, sizeof name, "/dev/tty%d", most);
    int fd = open(name, FREE_FLAGS);
    NEED(fd >= 0, "%s", name);
    raw(fd);
    NEED(say(fd, "\033[3;4H\033[6n") && holds(fd, "\033[3;4R"), "%s's answer", name);
    close(fd);
    NEED(pages() == before, "%s kept %ld pages", name, before - pages());
    printf("linestate: count %d ok\n", most);
}

static void frames(void) {
    struct winsize z;
    pages();
    long a = pages();
    int fd = open("/dev/tty2", FREE_FLAGS);
    long b = pages();
    NEED(fd >= 0 && !ioctl(fd, TIOCGWINSZ, &z), "tty2");
    long cells = (long)z.ws_col * z.ws_row, want = 2 + 2 * ((cells + 511) / 512);
    NEED(a - b == want, "%ld pages at %dx%d, %ld wanted", a - b, z.ws_col, z.ws_row, want);
    int again = open("/dev/tty2", FREE_FLAGS), copy = dup(fd);
    NEED(again >= 0 && copy >= 0 && pages() == b, "a second open costs pages");
    raw(fd);
    for (int i = 0; i < 2000; i++) NEED(say(fd, i % 500 == 250 ? "\033[?1049h\033[2;20r\033[41mpartial\r\n" : i % 500 == 0 ? "\033[r\033[?1049lwhole\r\n" : "a line of text\r\n"), "write");
    NEED(pages() == b, "writing costs %ld pages", b - pages());
    close(fd);
    close(copy);
    NEED(pages() == b, "given back while open");
    close(again);
    NEED(pages() == a, "%ld pages kept", a - pages());
    for (int i = 0; i < 100; i++) {
        fd = open("/dev/tty3", FREE_FLAGS);
        NEED(fd >= 0, "open %d", i);
        close(fd);
    }
    NEED(pages() == a, "%ld pages kept after 100 opens", a - pages());
    printf("linestate: frames ok, %ld pages at %dx%d\n", want, z.ws_col, z.ws_row);
}

static void refuse(void) {
    static struct { void *at; size_t n; } took[4096];
    int n = 0;
    const size_t back = 128 * 4096; /* set aside first: how the rest divides depends on the machine */
    void *spare = mmap(0, back, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    NEED(spare != MAP_FAILED, "no spare piece");
    int two = open("/dev/tty2", FREE_FLAGS);
    NEED(two >= 0, "tty2");
    raw(two);
    NEED(say(two, "\033[7;8H\033[6n"), "query");
    for (size_t want = 8192; want; want /= 8) /* promised, not touched: the kernel counts both */
        for (;;) {
            NEED(n < 4096, "too many pieces");
            void *p = mmap(0, want * 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (p == MAP_FAILED) break;
            took[n].at = p;
            took[n++].n = want * 4096;
        }
    int three = open("/dev/tty3", FREE_FLAGS), error = errno;
    NEED(three < 0 && error == ENOMEM, "tty3 gave %d, errno %d", three, error);
    NEED(holds(two, "\033[7;8R"), "tty2's answer is gone");
    NEED(say(two, "x\033[6n") && holds(two, "\033[7;9R"), "tty2 no longer answers");
    NEED(!munmap(spare, back), "munmap");
    three = open("/dev/tty3", FREE_FLAGS);
    NEED(three >= 0, "tty3 after memory came back");
    raw(three);
    NEED(say(three, "\033[6n") && holds(three, "\033[1;1R"), "tty3's answer");
    printf("linestate: refuse ok\n");
}

int main(int argc, char **argv) {
    mode = argc > 1 ? argv[1] : "";
    static char buffer[4096];
    setvbuf(stdout, buffer, _IOLBF, sizeof buffer);
    if (!strcmp(mode, "stale")) stale();
    else if (!strcmp(mode, "frames")) frames();
    else if (!strcmp(mode, "refuse")) refuse();
    else if (!strcmp(mode, "count") && argc > 2) count(atoi(argv[2]));
    else return 2;
    return 0;
}
