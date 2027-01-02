/* What /sys/class/tty/tty0/active and four of ioctl_vt(2)'s and ioctl_kd(2)'s calls answer, asked of Linux and of PAX
 * by one program (vtprobe.txt is what Linux said). Run as root with tty1 on the screen. It opens tty2 itself, so that
 * every switch it asks for is to a terminal somebody has open, but for the last row. A line an answer, `vt: ` first;
 * an errno is a negative number. No kernel's source was read: the file from Linux's Documentation/ABI/testing/sysfs-tty,
 * the calls from the two manual pages. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/select.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#define FILE_ "/sys/class/tty/tty0/active"
enum { GETMODE = 0x4b3b, GETSTATE = 0x5603, ACTIVATE = 0x5606, WAITACTIVE = 0x5607 };
struct state { unsigned short active, signal, mask; };
static int one, two;

static void say(const char *fmt, ...) {
    char b[600];
    va_list v;
    va_start(v, fmt);
    int n = snprintf(b, sizeof b, "vt: ");
    n += vsnprintf(b + n, sizeof b - n - 1, fmt, v);
    va_end(v);
    b[n++] = '\n';
    if (write(1, b, n) != n) _exit(9);
}
static long err(long r) { return r < 0 ? -errno : r; }
static long long now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000LL + t.tv_nsec / 1000000;
}
static const char *text(char *to, const char *b, long n) {
    char *p = to;
    for (long i = 0; i < n; i++) p += b[i] == '\n' ? sprintf(p, "\\n") : sprintf(p, "%c", b[i]);
    *p = 0;
    return to;
}
static void got(const char *what, int fd, size_t want, off_t at) {
    char b[8192], t[600];
    long n = err(at < 0 ? read(fd, b, want) : pread(fd, b, want, at));
    say("%s: %ld \"%s\"", what, n, text(t, b, n > 0 && n < 200 ? n : 0));
}
/* To terminal n, and there: ACTIVATE alone may answer before the switch is done. With more than one processor Linux's
 * WAITACTIVE answers before whoever polls the file is told, so a change is waited for on a descriptor of its own too;
 * -ETIME when no notice came in 2 s. `late` counts the switches whose notice was not there yet when the wait ended. */
static int watch = -1, late, moved;
static long go(int n) {
    char was[16] = "", want[16];
    long k = watch < 0 ? 0 : pread(watch, was, sizeof was - 1, 0);
    snprintf(want, sizeof want, "tty%d\n", n);
    long a = err(ioctl(one, ACTIVATE, n));
    if (!a) a = err(ioctl(one, WAITACTIVE, n));
    if (a || k <= 0 || !strcmp(was, want)) return a;
    struct pollfd p = {watch, POLLPRI, 0};
    moved++;
    if (poll(&p, 1, 0) == 1) return 0;
    late++;
    return poll(&p, 1, 2000) == 1 ? 0 : -ETIME;
}
static void ready(const char *what, int fd) {
    struct pollfd p = {fd, POLLIN | POLLPRI, 0};
    long n = err(poll(&p, 1, 0));
    say("%s: poll %ld events %#x", what, n, p.revents);
}

static void file(void) {
    struct stat s;
    say("stat: %ld", err(stat(FILE_, &s)));
    if (stat(FILE_, &s)) return;
    say("mode %o uid %u gid %u size %lld", s.st_mode, s.st_uid, s.st_gid, (long long)s.st_size);
    say("directory: %ld", err(stat("/sys/class/tty/tty0", &s)));
    say("open to write, as root: %ld, both ways %ld, truncated %ld", err(open(FILE_, O_WRONLY)), err(open(FILE_, O_RDWR)), err(open(FILE_, O_WRONLY | O_TRUNC)));
    pid_t p = fork();
    if (!p) {
        if (setresgid(1000, 1000, 1000) || setresuid(1000, 1000, 1000)) _exit(1);
        int fd = open(FILE_, O_RDONLY);
        say("open to read, as a user: %s", fd < 0 ? strerror(errno) : "a descriptor");
        if (fd >= 0) got("read as a user", fd, 100, -1);
        say("open to write, as a user: %ld", err(open(FILE_, O_WRONLY)));
        _exit(0);
    }
    waitpid(p, 0, 0);
    int fd = open(FILE_, O_RDONLY);
    got("read whole", fd, 4096, -1);
    got("read again", fd, 4096, -1);
    say("seek to the start: %ld", err(lseek(fd, 0, SEEK_SET)));
    got("read 2", fd, 2, -1);
    got("read the rest", fd, 100, -1);
    got("read at 3", fd, 100, 3);
    got("read at 5", fd, 100, 5);
    got("read at 100", fd, 100, 100);
    got("read 0", fd, 0, 0);
    void *shut = mmap(0, 4096, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0); /* an address, and no byte may go there */
    if (shut == MAP_FAILED) say("mmap: %ld", err(-1));
    else say("read into nothing: %ld", err(pread(fd, shut, 100, 0)));
    say("seek from the end: %ld", err(lseek(fd, 0, SEEK_END)));
    close(fd);
}

static void changes(void) {
    int fd = open(FILE_, O_RDONLY);
    if (fd < 0) return;
    ready("fresh, not read", fd);
    got("fresh, read", fd, 100, 0);
    ready("read, no change", fd);
    say("to the terminal shown: %ld", go(1));
    ready("after that", fd);
    say("to 2: %ld", go(2));
    ready("after a change", fd);
    ready("asked again, not read", fd);
    got("read at 0", fd, 100, 0);
    ready("after the read", fd);
    long first = go(1), second = go(2);
    say("to 1, to 2: %ld %ld", first, second);
    ready("after two changes", fd);
    got("read at 0", fd, 100, 0);
    say("to 1: %ld", go(1));
    got("read on, no seek", fd, 100, -1);
    ready("after that read", fd);
    got("read at 0", fd, 100, 0);
    struct pollfd in = {fd, POLLIN, 0}, pri = {fd, POLLPRI, 0}, none = {fd, 0, 0};
    say("to 2: %ld", go(2));
    long a = err(poll(&in, 1, 0)), b = err(poll(&pri, 1, 0)), c = err(poll(&none, 1, 0));
    say("asked for IN %ld %#x, PRI %ld %#x, nothing %ld %#x", a, in.revents, b, pri.revents, c, none.revents);
    fd_set r, e;
    struct timeval zero = {0, 0};
    FD_ZERO(&r); FD_ZERO(&e); FD_SET(fd, &r); FD_SET(fd, &e);
    long n = err(select(fd + 1, &r, 0, &e, &zero));
    say("select: %ld read %d except %d", n, FD_ISSET(fd, &r) != 0, FD_ISSET(fd, &e) != 0);
    got("read at 0", fd, 100, 0);
    int ep = epoll_create1(0);
    struct epoll_event ev = {.events = EPOLLPRI};
    say("epoll add: %ld", err(epoll_ctl(ep, EPOLL_CTL_ADD, fd, &ev)));
    long quiet = err(epoll_wait(ep, &ev, 1, 0));
    long to = go(1);
    ev.events = 0;
    n = err(epoll_wait(ep, &ev, 1, 2000));
    say("epoll before %ld, to 1 %ld, after %ld events %#x", quiet, to, n, n > 0 ? ev.events : 0);
    got("read at 0", fd, 100, 0);
    close(ep);
    /* A sleeper: woken by a change, not by the shown terminal's own number. */
    for (int k = 1; k <= 2; k++) {
        pid_t p = fork();
        if (!p) { usleep(300000); _exit(go(k) != 0); }
        struct pollfd w = {fd, POLLPRI, 0};
        long long t = now();
        n = err(poll(&w, 1, 1500));
        t = now() - t;
        say("asleep, another process goes to %d: %ld %#x, %s", k, n, w.revents, t < 250 ? "at once" : t < 1400 ? "woken" : "not woken");
        waitpid(p, 0, 0);
    }
    got("read at 0", fd, 100, 0);
    say("back to 1: %ld", go(1));
    close(fd);
}

static void nothing(int s) { (void)s; }
static void ask(const char *who, int fd) {
    struct state s = {9, 9, 9};
    long mode = -99;
    int m = 77;
    long st = err(ioctl(fd, GETSTATE, &s));
    mode = err(ioctl(fd, GETMODE, &m));
    long act = err(ioctl(fd, ACTIVATE, 1)), wait = err(ioctl(fd, WAITACTIVE, 1));
    say("%s: GETSTATE %ld active %d signal %d mask %#x; GETMODE %ld %d; ACTIVATE 1 %ld; WAITACTIVE 1 %ld", who, st, s.active, s.signal,
        s.mask & 6, mode, m, act, wait);
}

/* SIGALRM from a child: PAX has no alarm(2) yet. */
static pid_t signal_after(int seconds) {
    pid_t p = fork();
    if (!p) { usleep(seconds * 1000000); _exit(kill(getppid(), SIGALRM) != 0); }
    return p;
}

static void quiet(pid_t bell) {
    kill(bell, SIGKILL);
    waitpid(bell, 0, 0);
}

static void calls(void) {
    ask("root on tty1", one);
    ask("root on tty2", two);
    int t0 = open("/dev/tty0", O_RDWR | O_NOCTTY), nul = open("/dev/null", O_RDWR), pt = open("/dev/ptmx", O_RDWR | O_NOCTTY), pp[2];
    if (pipe(pp)) return;
    ask("root on tty0", t0);
    ask("root on /dev/null", nul);
    ask("root on a pipe", pp[0]);
    ask("root on a pseudo-terminal", pt);
    int ro = open("/dev/tty1", O_RDONLY | O_NOCTTY);
    ask("root on tty1 read only", ro);
    say("GETSTATE to nowhere %ld, GETMODE to nowhere %ld", err(ioctl(one, GETSTATE, 8)), err(ioctl(one, GETMODE, 8)));
    say("ACTIVATE 0 %ld, 64 %ld, 1000 %ld, -1 %ld", err(ioctl(one, ACTIVATE, 0)), err(ioctl(one, ACTIVATE, 64)), err(ioctl(one, ACTIVATE, 1000)), err(ioctl(one, ACTIVATE, -1L)));
    say("WAITACTIVE 0 %ld, 64 %ld, 1000 %ld", err(ioctl(one, WAITACTIVE, 0)), err(ioctl(one, WAITACTIVE, 64)), err(ioctl(one, WAITACTIVE, 1000)));
    struct state s;
    say("to 2: %ld", go(2));
    long r = err(ioctl(one, GETSTATE, &s));
    say("asked on tty1 with tty2 shown: %ld active %d", r, s.active);
    say("to 1: %ld", go(1));
    /* A wait for a terminal that is not shown: ended by a signal, and by the switch. */
    struct sigaction sa = {.sa_handler = nothing};
    sigaction(SIGALRM, &sa, 0);
    pid_t bell = signal_after(1);
    say("WAITACTIVE 2, a signal after 1 s: %ld", err(ioctl(one, WAITACTIVE, 2)));
    quiet(bell);
    pid_t p = fork();
    if (!p) { usleep(300000); _exit(ioctl(two, ACTIVATE, 2) != 0); }
    long long t = now();
    bell = signal_after(5);
    r = err(ioctl(one, WAITACTIVE, 2));
    quiet(bell);
    say("WAITACTIVE 2, another process goes there: %ld, %s", r, now() - t < 4000 ? "woken" : "not woken");
    waitpid(p, 0, 0);
    say("to 1: %ld", go(1));
}

/* A user with the descriptor alone; then one whose controlling terminal is tty2. */
static void users(void) {
    for (int owner = 0; owner < 2; owner++) {
        pid_t p = fork();
        if (!p) {
            int fd = two;
            if (owner) {
                if (setsid() < 0 || (fd = open("/dev/tty2", O_RDWR)) < 0 || tcgetsid(fd) != getpid()) { say("no session on tty2: %d", errno); _exit(1); }
            }
            if (setresgid(1000, 1000, 1000) || setresuid(1000, 1000, 1000)) _exit(1);
            ask(owner ? "a user, tty2 his controlling terminal, on it" : "a user with a descriptor of tty2", fd);
            if (owner) ask("the same user on tty1's descriptor", one);
            say("a user opens tty2: %s", open("/dev/tty2", O_RDWR | O_NOCTTY) < 0 ? strerror(errno) : "a descriptor");
            _exit(0);
        }
        waitpid(p, 0, 0);
    }
}

int main(void) {
    struct stat s;
    if (stat("/sys/class", &s)) { mkdir("/sys", 0755); (void)!mount("sysfs", "/sys", "sysfs", 0, 0); }
    signal(SIGHUP, SIG_IGN);
    one = open("/dev/tty1", O_RDWR | O_NOCTTY);
    two = open("/dev/tty2", O_RDWR | O_NOCTTY);
    if (one < 0 || two < 0) { say("no terminals: %d", errno); return 1; }
    watch = open(FILE_, O_RDONLY);
    say("start, to 1: %ld", go(1));
    file();
    changes();
    calls();
    users();
    for (int i = 0; i < 100; i++) {
        long r = go(2 - i % 2);
        if (r) { say("switch %d of 100: %ld", i, r); break; }
    }
    printf("late: %d of %d notices were not there when WAITACTIVE answered\n", late, moved); /* not an answer: it may differ */
    fflush(stdout);
    say("done");
    return 0;
}
