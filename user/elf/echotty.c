/* echotty.c — a password prompt drawn only once the terminal's echo is
 * off, asked of PAX's password programs from a pseudo-terminal's master.
 * Run as root, as the first program of tests/mpx5-sudo's `echotty` image:
 * passwd bob as root, then su root and sudo /bin/id -u as bob, whose
 * password rule is tests/mpx5-sudo.d/sudoers.pw's.
 *
 * A program that writes its prompt and only then turns the echo off
 * leaves a moment in which a password typed at once is echoed back to the
 * screen. The probe makes that moment last. Before the program starts,
 * VSTOP (^S) is written at the master of a pty whose IXON is set, so the
 * slave's output is held (termios(3): IXON) and the program's first
 * write, its prompt, waits until VSTART (^Q). While the output is held
 * the probe reads the terminal's settings every 20 ms:
 *   - ECHO clear: the program turned the echo off before writing its
 *     prompt, which cannot have reached the terminal yet. The good answer.
 *   - ECHO still set LIMIT_MS after the program was started: it waits in
 *     its prompt's write with the echo on, and nothing it does can change
 *     that until the output is let go. The red answer, the same on every
 *     run: no timing decides it.
 * Then VSTART lets the prompt out and the probe reads it: a verdict only
 * when the prompt is the program's first output. It closes the master
 * (the program, its session's leader, hears SIGHUP) and reaps it. Nothing
 * is typed. Each case runs RUNS times on a pty of its own.
 *
 * Every line is `ROW text`; no pid, time or address is printed unless a
 * row has no verdict, when what the master read is shown.
 *
 * Written from termios(3), pty(7), pts(4), ioctl_tty(2), setsid(2),
 * credentials(7), posix_openpt(3), unlockpt(3), ptsname(3) (man-pages
 * 6.7); the shape of user/elf/sudotty.c. No kernel's, C library's or
 * program's source. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#define BOB 1001
#define RUNS 3
#define LIMIT_MS 40000

/* A case: its row, the program and its arguments, the prompt it writes
 * first, and whether it runs as bob (1001:1001) rather than root. */
struct prog {
    const char *row, *name, *prompt;
    int as_bob;
    const char *argv[4];
};

static const struct prog PROGS[] = {
    {"E1", "passwd", "New password: ", 0, {"passwd", "bob", 0, 0}},
    {"E2", "su", "Password: ", 1, {"su", "root", 0, 0}},
    {"E3", "sudo", "[sudo] password for bob: ", 1, {"sudo", "/bin/id", "-u", 0}},
};

static void say(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap); /* line-buffered: one write a row */
    va_end(ap);
}

static long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static void nap(int ms) {
    struct timespec ts = {ms / 1000, (long)(ms % 1000) * 1000000L};
    while (nanosleep(&ts, &ts) < 0 && errno == EINTR) {}
}

/* Bytes as a quoted C-like string (a row's evidence when it has no verdict). */
static const char *esc(const char *b, long n) {
    static char o[2048];
    size_t k = 0;
    o[k++] = '"';
    for (long i = 0; i < n && k + 8 < sizeof o; i++) {
        unsigned char c = (unsigned char)b[i];
        if (c == '\n') { o[k++] = '\\'; o[k++] = 'n'; }
        else if (c == '\r') { o[k++] = '\\'; o[k++] = 'r'; }
        else if (c == '"' || c == '\\') { o[k++] = '\\'; o[k++] = (char)c; }
        else if (c < 32 || c > 126) k += (size_t)snprintf(o + k, sizeof o - k, "\\x%02x", c);
        else o[k++] = (char)c;
    }
    o[k++] = '"';
    o[k] = 0;
    return o;
}

/* A new pty, unlocked, and its slave's name; -1 on failure. */
static int pty(char *name, size_t cap) {
    int m = open("/dev/ptmx", O_RDWR | O_NOCTTY);
    if (m < 0) return -1;
    if (unlockpt(m) != 0 || ptsname_r(m, name, cap) != 0) { close(m); return -1; }
    return m;
}

/* The child: a session of its own on `slave`, the terminal its own, then
 * the program (as bob when the case says). */
static void start(const struct prog *p, const char *slave) {
    if (setsid() < 0) _exit(90);
    int s = open(slave, O_RDWR | O_NOCTTY);
    if (s < 0) _exit(91);
    if (ioctl(s, TIOCSCTTY, 0) != 0) _exit(92);
    dup2(s, 0); dup2(s, 1); dup2(s, 2);
    if (s > 2) close(s);
    char *root_env[] = {"HOME=/root", "USER=root", "LOGNAME=root", "TERM=linux", "PATH=/bin:/usr/bin", 0};
    char *bob_env[] = {"HOME=/home/bob", "USER=bob", "LOGNAME=bob", "TERM=linux", "PATH=/bin:/usr/bin", 0};
    if (p->as_bob) {
        gid_t g = BOB;
        if (setgroups(1, &g) != 0 || setresgid(BOB, BOB, BOB) != 0 || setresuid(BOB, BOB, BOB) != 0) _exit(94);
    }
    char path[64];
    snprintf(path, sizeof path, "/bin/%s", p->name);
    execve(path, (char *const *)p->argv, p->as_bob ? bob_env : root_env);
    _exit(127);
}

/* One run of a case; returns 1 when the row's good answer came. */
static int one(const struct prog *p, int run) {
    char name[64];
    int m = pty(name, sizeof name);
    if (m < 0) { say("%s %s run %d: no verdict: no pty (%s)\n", p->row, p->name, run, strerror(errno)); return 0; }
    int s = open(name, O_RDWR | O_NOCTTY);
    struct termios t;
    if (s < 0 || tcgetattr(s, &t) != 0) {
        say("%s %s run %d: no verdict: the slave's settings (%s)\n", p->row, p->name, run, strerror(errno));
        close(m);
        return 0;
    }
    /* A pty's own settings already have both (pty(7)); set them so the row stands on them. */
    t.c_iflag |= IXON;
    t.c_lflag |= ECHO;
    if (tcsetattr(s, TCSANOW, &t) != 0 || write(m, "\x13", 1) != 1) {
        say("%s %s run %d: no verdict: IXON and VSTOP (%s)\n", p->row, p->name, run, strerror(errno));
        close(s); close(m);
        return 0;
    }
    fflush(stdout);
    pid_t c = fork();
    if (c == 0) { close(m); close(s); start(p, name); }
    if (c < 0) { say("%s %s run %d: no verdict: fork (%s)\n", p->row, p->name, run, strerror(errno)); close(s); close(m); return 0; }
    long t0 = now_ms();
    int off = 0, leaked = 0;
    for (;;) {
        struct pollfd q = {m, POLLIN, 0};
        if (poll(&q, 1, 0) > 0 && (q.revents & POLLIN)) { leaked = 1; break; }
        if (tcgetattr(s, &t) == 0 && !(t.c_lflag & ECHO)) { off = 1; break; }
        if (now_ms() - t0 > LIMIT_MS) break;
        nap(20);
    }
    int echo_held = !off && !leaked && tcgetattr(s, &t) == 0 && (t.c_lflag & ECHO);
    (void)!write(m, "\x11", 1);
    char b[1024];
    long n = 0, limit = now_ms() + 15000;
    size_t want = strlen(p->prompt);
    while (n < (long)sizeof b - 1 && !memmem(b, (size_t)n, p->prompt, want) && now_ms() < limit) {
        struct pollfd q = {m, POLLIN, 0};
        if (poll(&q, 1, 50) > 0 && (q.revents & POLLIN)) {
            ssize_t k = read(m, b + n, sizeof b - 1 - (size_t)n);
            if (k > 0) n += k; else nap(50);
        }
    }
    /* The verdicts stand on the prompt being the program's first output: a
     * write before it would be the one held, with the echo as it was. */
    int prompt = n >= (long)want && memcmp(b, p->prompt, want) == 0;
    close(m);
    close(s);
    int st = 0;
    limit = now_ms() + 10000;
    while (waitpid(c, &st, WNOHANG) == 0) {
        if (now_ms() > limit) { kill(c, SIGKILL); waitpid(c, &st, 0); break; }
        nap(50);
    }
    if (off && prompt) {
        say("%s %s run %d: the echo was off before any byte of its prompt reached the terminal, then the prompt %s\n",
            p->row, p->name, run, esc(p->prompt, (long)want));
        return 1;
    }
    if (echo_held && prompt) {
        say("%s %s run %d: the prompt %s waited with the echo on: written before the echo was turned off\n",
            p->row, p->name, run, esc(p->prompt, (long)want));
        return 0;
    }
    say("%s %s run %d: no verdict: echo off %d, output before VSTART %d, the prompt first %d; the master read %s\n",
        p->row, p->name, run, off, leaked, prompt, esc(b, n));
    return 0;
}

int main(void) {
    setvbuf(stdout, 0, _IOLBF, 0);
    say("echotty: a password prompt drawn only once the terminal's echo is off\n");
    say("T1 each program on a pty of its own, IXON set and VSTOP written at the master first, so its first write waits\n");
    for (size_t i = 0; i < sizeof PROGS / sizeof PROGS[0]; i++)
        for (int run = 1; run <= RUNS; run++)
            one(&PROGS[i], run);
    say("done\n");
    return 0;
}
