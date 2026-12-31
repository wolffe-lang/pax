/* Two sessions, one on /dev/tty1 (the console, this program's own) and one on /dev/tty2, for tools-side keys.
 *
 * Each step: `VTREADY ROW K` in the kernel's log, on which the host presses the step's keys and takes its pictures; the
 * host then sends byte 0x1d down COM1, whose input is always terminal 1's. What each terminal gave meanwhile is
 * `VTGOT ROW K one=HEX two=HEX` (`-` for nothing). The log is the channel because it draws on neither terminal.
 * session.py says what each step wants. `switchprobe fault` stops after one step and asks a test kernel for a panic. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

enum { MARK = 0x1d, ROWS_DRAWN = 37 };
static int one, two, klog;
static pid_t second;
static int leave[2];
static int away; /* terminal 1 draws and asks for its cursor a moment after it reads an `a` */

static void note(const char *fmt, ...) {
    char b[900];
    va_list v;
    va_start(v, fmt);
    int n = vsnprintf(b, sizeof b, fmt, v);
    va_end(v);
    if (n > (int)sizeof b - 1) n = sizeof b - 1;
    if (write(klog, b, n) != n) _exit(90);
}
static void stop(const char *what) { note("<6>VTERR %s errno=%d\n", what, errno); exit(1); }
static long long now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000LL + t.tv_nsec / 1000000;
}
static void say(int fd, const char *s) {
    size_t n = strlen(s);
    if (write(fd, s, n) != (ssize_t)n) stop("write");
}
static void modes(int fd, int canonical) {
    struct termios t;
    if (tcgetattr(fd, &t)) stop("tcgetattr");
    t.c_iflag |= ICRNL;
    t.c_lflag &= ~(ICANON | ECHO | ISIG);
    if (canonical) t.c_lflag |= ICANON;
    t.c_cc[VMIN] = 1;
    t.c_cc[VTIME] = 0;
    if (tcsetattr(fd, TCSANOW, &t)) stop("tcsetattr");
}

/* session.py's `drawing`, byte for byte. */
static void draw(int fd, int n) {
    static char b[4096];
    int at = sprintf(b, "\033[?1000l\033[?1006l\033[r\033[0;37;4%dm\033[2J", n == 1 ? 4 : 2);
    for (int r = 1; r <= ROWS_DRAWN; r++) at += sprintf(b + at, "\033[%d;1Hterminal %d line %d", r, n, r);
    sprintf(b + at, "\033[20;30H");
    say(fd, b);
}

static long pages(void) {
    static char b[8192];
    int fd = open("/proc/meminfo", O_RDONLY);
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    b[n > 0 ? n : 0] = 0;
    char *at = strstr(b, "MemFree:");
    return at ? strtol(at + 8, 0, 10) / 4 : -1;
}

/* What a program of terminal 2's session meets that wants the display: its controlling terminal's number, the open's
 * answer to an ordinary user, and the hold's to root. */
static void from_two(void) {
    static char b[1024];
    uint32_t r[8] = {0x31595044, 1};
    int st = 0, nr = -1, fd = open("/proc/self/stat", O_RDONLY);
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    b[n > 0 ? n : 0] = 0;
    char *at = strrchr(b, ')');
    if (at) sscanf(at + 1, " %*c %*d %*d %*d %d", &nr);
    pid_t p = fork();
    if (!p) _exit(setresgid(1000, 1000, 1000) || setresuid(1000, 1000, 1000) ? 99 : open("/dev/display0", O_RDWR) < 0 ? errno : 0);
    if (p < 0 || waitpid(p, &st, 0) != p) st = -1;
    fd = open("/dev/display0", O_RDWR);
    int e = fd < 0 ? -errno : write(fd, r, sizeof r) < 0 ? errno : 0;
    close(fd);
    note("<6>VTFROM2 nr=%d user=%d root=%d\n", nr, WIFEXITED(st) ? WEXITSTATUS(st) : -1, e);
}

/* A session of its own on tty2, holding it until told to leave. */
static int told_by_two;
static void session(void) {
    int told[2];
    char c;
    if (pipe(told) || pipe(leave)) stop("pipe");
    second = fork();
    if (second < 0) stop("fork");
    if (!second) {
        close(leave[1]);
        signal(SIGHUP, SIG_IGN);
        setsid();
        int fd = open("/dev/tty2", O_RDWR);
        c = fd >= 0 && tcgetsid(fd) == getpid() ? 'y' : 'n';
        if (write(told[1], &c, 1) != 1) _exit(91);
        while (read(leave[0], &c, 1) == 1) { /* `m`: its own mouse modes, for a report goes to the group that asked */
            if (c == 'd') from_two();
            else say(fd, "\033[?1000h\033[?1006h");
            if (write(told[1], &c, 1) != 1) _exit(92);
        }
        _exit(0);
    }
    close(leave[0]);
    if (read(told[0], &c, 1) != 1 || c != 'y') stop("no session on tty2");
    told_by_two = told[0];
    two = open("/dev/tty2", O_RDWR | O_NOCTTY | O_NONBLOCK);
    if (two < 0) stop("tty2");
    modes(two, 0);
    draw(two, 2);
}
static void session_does(char c) {
    if (write(leave[1], &c, 1) != 1 || read(told_by_two, &c, 1) != 1) stop("terminal 2's session");
}
static void session_ends(void) {
    int st;
    close(leave[1]);
    if (waitpid(second, &st, 0) != second || st) stop("the session on tty2");
}

static struct got { unsigned char b[400]; int n; } got[2];
static void hex(char *to, const struct got *g) {
    if (!g->n) strcpy(to, "-");
    for (int i = 0; i < g->n; i++) sprintf(to + 2 * i, "%02x", g->b[i]);
}

/* One step: until the host's mark, then until both have been quiet for 150 ms. `line`: terminal 1 is canonical until its
 * line is read, for the mark would wait in the line being typed. */
static void step(const char *row, int k, int line) {
    static char h[2][801];
    int fds[2] = {one, two}, marked = 0;
    got[0].n = got[1].n = 0;
    note("<6>VTREADY %s %d\n", row, k);
    long long quiet = now(), until = quiet + 120000, due = 0;
    while (!marked || now() - quiet < 150) {
        struct pollfd p[2] = {{one, POLLIN, 0}, {two, POLLIN, 0}};
        if (now() > until) stop("no mark from the host");
        poll(p, two >= 0 ? 2 : 1, 50);
        if (due && now() >= due) {
            due = 0;
            say(one, "\0337\033[5;1Hwhile away\0338\033[6n");
        }
        for (int i = 0; i < 2; i++) {
            unsigned char b[64];
            ssize_t n = fds[i] >= 0 && (p[i].revents & POLLIN) ? read(fds[i], b, sizeof b) : 0;
            for (ssize_t j = 0; j < n; j++) {
                quiet = now();
                if (!i && b[j] == MARK) marked = 1;
                else if (got[i].n < (int)sizeof got[i].b) got[i].b[got[i].n++] = b[j];
                if (!i && away && b[j] == 'a') due = now() + 800;
                if (!i && line && b[j] == '\n') { modes(one, 0); line = 0; }
            }
        }
    }
    hex(h[0], &got[0]);
    hex(h[1], &got[1]);
    note("<6>VTGOT %s %d one=%s two=%s\n", row, k, h[0], h[1]);
}

/* The display held by this process for one step: terminals do not switch under a holder. */
static void desk(void) {
    uint32_t r[8] = {0x31595044, 1};
    int d = open("/dev/display0", O_RDWR);
    if (d < 0 || write(d, r, sizeof r) != sizeof r) stop("hold");
    step("switch-desk", 0, 0);
    r[1] = 2;
    ssize_t n = write(d, r, sizeof r);
    note("<6>VTDESK %d\n", n == sizeof r ? 0 : errno);
    close(d);
    step("switch-desk", 1, 0);
}

/* A hold asked for while terminal 2 is on the screen: refused as one asked for beside another holder is. */
static void desk_away(void) {
    uint32_t r[8] = {0x31595044, 1};
    int d = open("/dev/display0", O_RDWR);
    if (d < 0) stop("display0");
    ssize_t n = write(d, r, sizeof r);
    note("<6>VTAWAY %d\n", n < 0 ? errno : 0);
    close(d);
}

static void busy(void) {
    pid_t w[2];
    long before = pages();
    for (int i = 0; i < 2; i++) {
        w[i] = fork();
        if (!w[i]) {
            char b[64];
            for (int n = 0;; n++) {
                snprintf(b, sizeof b, "\033[3%dmbusy %d %d\r\n", n % 8, i + 1, n);
                say(i ? two : one, b);
                usleep(3000);
            }
        }
    }
    step("switch-busy", 0, 0);
    for (int i = 0; i < 2; i++) {
        kill(w[i], SIGKILL);
        waitpid(w[i], 0, 0);
    }
    draw(one, 1);
    draw(two, 2);
    note("<6>VTPAGES %ld\n", before - pages());
    step("switch-busy", 1, 0);
}

int main(int argc, char **argv) {
    int fault = argc > 1 && !strcmp(argv[1], "fault");
    klog = open("/dev/kmsg", O_WRONLY);
    one = open("/dev/tty1", O_RDWR | O_NOCTTY | O_NONBLOCK);
    if (klog < 0 || one < 0) return 2;
    signal(SIGHUP, SIG_IGN);
    modes(one, 0);
    draw(one, 1);
    session();
    if (fault) {
        step("switch-fault", 0, 0);
        syscall(SYS_getppid, 0x5105cd04);
        note("<6>VTDONE\n");
        return 1;
    }
    pages();
    step("start", 0, 0);
    step("switch-go", 0, 0);
    step("switch-go", 1, 0);
    step("switch-text", 0, 0);
    step("switch-same", 0, 0);
    step("switch-none", 0, 0);
    step("switch-type", 0, 0);
    step("switch-held", 0, 0);
    step("switch-repeat", 0, 0);
    step("switch-chain", 0, 0);
    modes(one, 1);
    step("switch-secret", 0, 1);
    away = 1;
    step("switch-away", 0, 0);
    away = 0;
    draw(one, 1);
    say(one, "\033[?1000h\033[?1006h");
    session_does('m'); /* both listen, so a release told to the wrong side is seen */
    step("switch-mouse", 0, 0);
    step("switch-mouse", 1, 0);
    draw(one, 1);
    draw(two, 2);
    step("switch-serial", 0, 0);
    say(one, "\0337\033[5;1Hfrom one\0338");
    say(two, "\0337\033[5;1Hfrom two\0338");
    step("switch-serial", 1, 0);
    draw(one, 1);
    draw(two, 2);
    step("switch-message", 0, 0);
    note("<4>VTWARNING over terminal 2\n");
    desk_away();
    session_does('d');
    step("switch-message", 1, 0);
    desk();
    busy();
    step("switch-gone", 0, 0);
    session_ends();
    step("switch-gone", 1, 0);
    close(two);
    session();
    step("switch-gone", 2, 0);
    step("switch-unplug", 0, 0);
    say(one, "\033[0m\033[2J\033[H");
    note("<6>VTDONE\n");
    return 0;
}
