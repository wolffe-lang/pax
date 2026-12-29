/* Guest only. Exercise the display as a foreground command of the installed
 * login shell. Readiness is checked both by descriptor and through the open
 * description that epoll watches. See tests/mpx6-display for the wire format. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <poll.h>
#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>

#define CHECK(expr) do { if (!(expr)) { printf("SEAT error line=%d errno=%d: %s\n", __LINE__, errno, #expr); _exit(80); } } while (0)
#define LOGIN 0x505801
static int d, k, m, ep;
static volatile unsigned char *pixels;
static struct buffer {
    uint32_t zero, index, width, height, stride, flags;
    uint64_t bytes, offset;
    uint8_t bpp, rs, rw, gs, gw, bs, bw, pad[17];
} fb;
_Static_assert(sizeof fb == 64, "BUFFER size");
static const char *const names[] = {"/dev/display0", "/dev/keys0", "/dev/mouse0"};

/* No end is silent. A fault nobody expects, or a call that never returns,
 * is said on a line of its own, before the harness gives up at 30 s. Forked
 * children keep the fault handler, not the deadline; exec drops the handler. */
#define DEADLINE 25
static const char *running = "?";
static void unexpected(int sig) {
    char line[96];
    int n = snprintf(line, sizeof line, "SEAT error line=0 errno=0: %s: %s\n", running,
                     sig == SIGALRM ? "still running at its deadline" : sig == SIGBUS ? "bus error" : "segmentation fault");
    if (write(1, line, n) != n) _exit(86);
    _exit(80);
}

static int device(int i) {
    return open(names[i], (i ? O_RDONLY : O_RDWR) | O_NONBLOCK);
}

static void refused(void) {
    for (int i = 0; i < 3; i++) {
        struct stat st;
        CHECK(stat(names[i], &st) == 0 && st.st_uid == 0 && st.st_mode == (S_IFCHR | 0600));
        CHECK(device(i) == -1 && errno == EACCES);
    }
}

static int request(int fd, int op) {
    uint32_t rec[] = {0x31595044, op, 0, 0, op == 3, 0, 0, 0, 0, 0, 1, 1};
    size_t n = op == 3 ? 48 : 32;
    return write(fd, rec, n) == (ssize_t)n ? 0 : errno;
}

static void nodes(void) {
    uint8_t b[128];
    CHECK((d = device(0)) >= 0);
    CHECK(pread(d, b, 64, 0) == 64 && pread(d, b, 128, 4096) == 128);
    CHECK(pread(d, &fb, sizeof fb, 8192) == sizeof fb && fb.bpp == 32);
    CHECK((k = device(1)) >= 0 && pread(k, b, 32, 0) == 32);
    CHECK((m = device(2)) >= 0);
}

static void watches(void) {
    CHECK((ep = epoll_create1(0)) >= 0);
    struct epoll_event ev = {.events = EPOLLIN};
    CHECK(epoll_ctl(ep, EPOLL_CTL_ADD, k, &ev) == 0);
    CHECK(epoll_ctl(ep, EPOLL_CTL_ADD, m, &ev) == 0);
}

static void devices(void) {
    nodes();
    watches();
}

static void silent(int expired) {
    uint8_t record[48];
    struct pollfd p[] = {{k, POLLIN, 0}, {m, POLLIN, 0}};
    struct epoll_event e[2];
    int n = poll(p, 2, 0);
    CHECK(n == (expired ? 2 : 0));
    for (int i = 0; i < n; i++) CHECK(!(p[i].revents & POLLIN) && (p[i].revents & (POLLERR | POLLHUP)));
    n = epoll_wait(ep, e, 2, 0);
    CHECK(n == (expired ? 2 : 0));
    for (int i = 0; i < n; i++) CHECK(!(e[i].events & EPOLLIN) && (e[i].events & (EPOLLERR | EPOLLHUP)));
    CHECK(read(k, record, 32) == -1 && errno == (expired ? EPERM : EAGAIN));
    CHECK(read(m, record, 32) == -1 && errno == (expired ? EPERM : EAGAIN));
    CHECK(pread(k, record, 48, 4096 + 64) == -1 && errno == EPERM);
}

static void invalid(void) {
    uint8_t b[64];
    CHECK(request(d, 1) == EPERM && request(d, 2) == EPERM && request(d, 3) == EPERM);
    CHECK(pread(d, b, sizeof b, 0) == -1 && errno == EPERM);
    CHECK(mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, d, 0) == MAP_FAILED && errno == EPERM);
    silent(1);
}

static void hold(void) {
    CHECK(request(d, 1) == 0);
    pixels = mmap(NULL, fb.bytes, PROT_READ | PROT_WRITE, MAP_SHARED, d, fb.offset);
    CHECK(pixels != MAP_FAILED);
    for (unsigned y = 0; y < fb.height; y++) {
        volatile uint32_t *row = (volatile uint32_t *)(pixels + (uint64_t)y * fb.stride);
        for (unsigned x = 0; x < fb.width; x++) row[x] = (35u << fb.rs) | (101u << fb.gs) | (177u << fb.bs);
    }
    CHECK(request(d, 3) == 0);
}

static void sync_console(const char *mark) {
    char c;
    puts(mark);
    alarm(DEADLINE);
    CHECK(read(0, &c, 1) == 1 && c == '\n');
}

static void input(void) {
    uint8_t b[32];
    int press = 0, release = 0;
    struct pollfd p[] = {{k, POLLIN, 0}, {m, POLLIN, 0}};
    struct epoll_event e[2];
    CHECK(poll(p, 2, 0) == 2 && epoll_wait(ep, e, 2, 0) == 2);
    while (read(k, b, sizeof b) == sizeof b) {
        if (b[14] == 3 && b[18] == 4) {
            if (b[20]) press++; else release++;
        }
    }
    CHECK(press == 1 && release == 1 && read(m, b, sizeof b) == sizeof b);
}

static void status_of(pid_t child, int sig) {
    int st;
    CHECK(child > 0 && waitpid(child, &st, 0) == child);
    CHECK(sig ? WIFSIGNALED(st) && WTERMSIG(st) == sig : WIFEXITED(st) && WEXITSTATUS(st) == 0);
}

static void old_image(void) {
    char a[120];
    snprintf(a, sizeof a, "%d,%d,%d,%d,%p", d, k, m, ep, (void *)pixels);
    execl("/bin/seat", "seat", "after", a, (char *)NULL);
    CHECK(0);
}

static void spawn(void) {
    char a[120];
    snprintf(a, sizeof a, "%d,%d,%d,%d,%p", d, k, m, ep, (void *)pixels);
    pid_t c = vfork();
    if (!c) {
        unsigned char b[32];
        if (request(d, 1) != EPERM || request(d, 3) != EPERM || read(k, b, 32) != -1 || errno != EPERM ||
            read(m, b, 32) != -1 || errno != EPERM) _exit(81);
        execl("/bin/seat", "seat", "after", a, (char *)NULL);
        _exit(82);
    }
    status_of(c, 0);
    CHECK(request(d, 3) == 0);
}

static void pty_session(void) {
    int master = posix_openpt(O_RDWR | O_NOCTTY);
    CHECK(master >= 0 && grantpt(master) == 0 && unlockpt(master) == 0);
    pid_t c = fork();
    if (!c) {
        CHECK(setsid() == getpid());
        int t = open(ptsname(master), O_RDWR);
        CHECK(t >= 0 && tcgetsid(t) == getsid(0) && tcgetpgrp(t) == getpgrp());
        CHECK(ioctl(t, LOGIN, 0) == -1 && errno == ENOTTY);
        refused();
        _exit(0);
    }
    status_of(c, 0);
}

/* A process outside the old session holds the descriptions across logout.
 * The next login opens all three before asking this process to close them. */
#define READY "/home/pax/next-login"
static void survivor(void) {
    int p[2];
    CHECK(pipe(p) == 0);
    pid_t c = fork();
    if (!c) {
        close(p[0]);
        devices();
        for (int i = 1; i <= 2; i++) {
            while (device(i) >= 0) { }
            CHECK(errno == EBUSY);
        }
        CHECK(setsid() == getpid());
        CHECK(write(p[1], "x", 1) == 1);
        for (int i = 0; i < 6000 && access(READY, F_OK) < 0; i++) usleep(20000);
        CHECK(access(READY, F_OK) == 0);
        invalid();
        puts("SEAT survivor");
        _exit(0);
    }
    close(p[1]);
    char b;
    CHECK(c > 0 && read(p[0], &b, 1) == 1 && b == 'x');
}

static void revoked(int sig) {
    (void)sig;
    const char line[] = "SEAT unmapped\n";
    if (write(1, line, sizeof line - 1) != sizeof line - 1) _exit(83);
    _exit(0);
}

/* PAGE_DEVICE leaves disappear on revoke (SIGBUS); a fresh exec has
 * no reservation of the old address at all (SIGSEGV). */
static void check_unmapped(int sig) {
    CHECK(signal(sig, revoked) != SIG_ERR);
    *pixels = 0;
    CHECK(0);
}

static void wait_file(const char *path) {
    for (int i = 0; i < 1500 && access(path, F_OK) < 0; i++) usleep(20000);
    CHECK(access(path, F_OK) == 0);
}

static void make_file(const char *path) {
    CHECK(close(open(path, O_CREAT | O_EXCL | O_WRONLY, 0644)) == 0);
}

/* Root takes the screen, then gives up every root ID. The screen has to be
 * free while that process still runs: its end would release it anyway. */
static void dropped(void) {
    int out[2], go[2];
    char c;
    CHECK(pipe(out) == 0 && pipe(go) == 0);
    pid_t child = fork();
    if (!child) {
        close(out[0]);
        close(go[1]);
        devices();
        hold();
        CHECK(setgroups(0, NULL) == 0 && setgid(1000) == 0 && setuid(1000) == 0);
        CHECK(write(out[1], "x", 1) == 1);
        CHECK(read(go[0], &c, 1) == 1);
        invalid();
        check_unmapped(SIGBUS);
    }
    close(out[1]);
    close(go[0]);
    CHECK(child > 0 && read(out[0], &c, 1) == 1);
    devices();
    CHECK(request(d, 1) == 0 && request(d, 2) == 0);
    CHECK(write(go[1], "x", 1) == 1);
    status_of(child, 0);
}

static sigjmp_buf back;
static void jump(int sig) { (void)sig; siglongjmp(back, 1); }

/* Pixels lost here are this row's failure, said as such, not a bus error. */
static void kept_pixels(void) {
    CHECK(signal(SIGBUS, jump) != SIG_ERR);
    CHECK(sigsetjmp(back, 1) == 0);
    *pixels = 0;
    CHECK(signal(SIGBUS, unexpected) != SIG_ERR);
}

/* A server that sets its effective ID aside and takes it back keeps its hold:
 * the saved ID is still root's. Its requests are refused only in between. */
static void aside(void) {
    devices();
    hold();
    CHECK(seteuid(1000) == 0 && getuid() == 0);
    CHECK(request(d, 3) == EPERM && request(d, 2) == EPERM);
    kept_pixels();
    CHECK(seteuid(0) == 0 && request(d, 3) == 0);
    CHECK(setresuid(1000, 1000, 0) == 0 && request(d, 3) == EPERM);
    CHECK(setresuid(0, 0, 0) == 0 && request(d, 3) == 0);
    kept_pixels();
    CHECK(request(d, 2) == 0);
}

/* Root, but not the console's session leader: a job of the login's session,
 * then a leader with no console. Neither registers a login. */
static void not_leader(void) {
    CHECK(getuid() == 0 && geteuid() == 0 && getsid(0) != getpid());
    CHECK(ioctl(0, LOGIN, 1) == -1 && errno == EINVAL);
    CHECK(ioctl(0, LOGIN, 0) == -1 && errno == EPERM);
    pid_t c = fork();
    if (!c) {
        CHECK(setsid() == getpid());
        CHECK(ioctl(0, LOGIN, 0) == -1 && errno == EPERM);
        _exit(0);
    }
    status_of(c, 0);
}

/* As check_unmapped, but this process goes on. */
static void lost_pixels(void) {
    CHECK(signal(SIGBUS, jump) != SIG_ERR);
    if (!sigsetjmp(back, 1)) {
        *pixels = 0;
        CHECK(0);
    }
}

/* The first account's job keeps the screen while its login shell becomes a
 * second login in the same session. It stays in the session, so only the
 * new grant can take the screen from it. */
#define SECOND "/tmp/second-account"
#define TRIED "/tmp/first-account-tried"
static void linger(void) {
    int p[2];
    char b;
    CHECK(pipe(p) == 0);
    pid_t c = fork();
    if (!c) {
        close(p[0]);
        CHECK(signal(SIGHUP, SIG_IGN) != SIG_ERR && signal(SIGTTOU, SIG_IGN) != SIG_ERR);
        devices();
        hold();
        CHECK(write(p[1], "x", 1) == 1);
        wait_file(SECOND);
        invalid();
        lost_pixels();
        pid_t front = tcgetpgrp(0);
        CHECK(front > 0 && tcsetpgrp(0, getpgrp()) == 0);
        refused();
        CHECK(tcsetpgrp(0, front) == 0);
        make_file(TRIED);
        _exit(0);
    }
    close(p[1]);
    CHECK(c > 0 && read(p[0], &b, 1) == 1 && b == 'x');
}

/* The session leader dies at once after the main thread of a job of its
 * session: nothing has had cause to collect that thread. The other thread
 * then leaves the session with every reader the job had. */
static volatile int main_there = 1;
static pid_t leader;
static void *last_thread(void *arg) {
    (void)arg;
    while (main_there) { }
    CHECK(kill(leader, SIGKILL) == 0);
    for (int i = 0; i < 5000 && tcgetsid(0) > 0; i++) usleep(1000);
    CHECK(tcgetsid(0) == -1 && errno == ENOTTY);
    CHECK(setsid() == getpid());
    wait_file(READY);
    invalid();
    puts("SEAT survivor");
    _exit(0);
}

static void gone(void) {
    leader = getpid();
    CHECK(getsid(0) == leader);
    pid_t c = fork();
    if (!c) {
        pthread_t t;
        signal(SIGHUP, SIG_IGN);
        devices();
        for (int i = 1; i <= 2; i++) {
            while (device(i) >= 0) { }
            CHECK(errno == EBUSY);
        }
        CHECK(pthread_create(&t, NULL, last_thread, NULL) == 0);
        syscall(SYS_set_tid_address, &main_there);
        syscall(SYS_exit, 0); /* this thread alone; the kernel clears the word */
    }
    CHECK(c > 0);
    for (;;) pause();
}

static void end(const char *how) {
    int logout = !strcmp(how, "logout");
    int done[2];
    CHECK(pipe(done) == 0);
    if (logout) CHECK(getsid(0) == getpid());
    pid_t c = fork();
    if (!c) {
        close(done[0]);
        signal(SIGHUP, SIG_IGN);
        devices();
        hold();
        if (!strcmp(how, "chord")) {
            puts("SEAT painted");
            for (;;) pause();
        }
        sync_console("SEAT painted");
        if (!strcmp(how, "exit")) _exit(0);
        if (!strcmp(how, "exec")) old_image();
        if (!strcmp(how, "kill")) raise(SIGKILL);
        if (!strcmp(how, "crash")) { signal(SIGSEGV, SIG_DFL); *(volatile int *)(uintptr_t)0 = 1; _exit(84); }
        if (logout) {
            CHECK(write(done[1], "x", 1) == 1);
            for (int i = 0; i < 500 && tcgetsid(0) > 0; i++) usleep(10000);
            CHECK(tcgetsid(0) == -1 && errno == ENOTTY);
            invalid();
        } else if (!strcmp(how, "detach")) {
            CHECK(ioctl(0, TIOCNOTTY, 0) == 0);
            invalid();
        } else if (!strcmp(how, "close")) {
            CHECK(close(d) == 0);
            silent(0);
        } else {
            CHECK(!strcmp(how, "release") && request(d, 2) == 0);
            unsigned char b[32];
            CHECK(read(d, b, 32) == 32 && b[14] == 19 && read(d, b, 32) == 0);
            silent(0);
        }
        check_unmapped(SIGBUS);
    }
    CHECK(c > 0);
    close(done[1]);
    if (logout) {
        char b;
        CHECK(read(done[0], &b, 1) == 1 && b == 'x');
        _exit(0);
    }
    int sig = !strcmp(how, "crash") ? SIGSEGV : (!strcmp(how, "kill") || !strcmp(how, "chord")) ? SIGKILL : 0;
    status_of(c, sig);
}

int main(int argc, char **argv) {
    setbuf(stdout, NULL);
    CHECK(argc >= 2);
    const char *op = argv[1];
    running = op;
    CHECK(signal(SIGBUS, unexpected) != SIG_ERR && signal(SIGSEGV, unexpected) != SIG_ERR && signal(SIGALRM, unexpected) != SIG_ERR);
    alarm(DEADLINE);
    if (!strcmp(op, "after")) {
        void *p;
        CHECK(argc == 3 && sscanf(argv[2], "%d,%d,%d,%d,%p", &d, &k, &m, &ep, &p) == 5);
        invalid();
        pixels = p;
        check_unmapped(SIGSEGV);
    }
    if (!strcmp(op, "remote")) {
        CHECK(getuid() == 1000 && geteuid() == 1000);
        refused();
    } else if (!strcmp(op, "root") || !strcmp(op, "trial")) {
        CHECK(getuid() == 0 && geteuid() == 0);
        devices();
        if (!strcmp(op, "trial")) CHECK(setgroups(0, NULL) == 0 && setgid(1000) == 0 && setuid(1000) == 0);
        hold();
        CHECK(request(d, 2) == 0);
    } else if (!strcmp(op, "dropped")) {
        dropped();
    } else if (!strcmp(op, "aside")) {
        aside();
    } else if (!strcmp(op, "not-leader")) {
        not_leader();
    } else {
        uid_t uid = !strcmp(op, "other") || !strcmp(op, "second") ? 1001 : 1000;
        CHECK(getuid() == uid && geteuid() == uid && tcgetsid(0) == getsid(0) && tcgetpgrp(0) == getpgrp());
        if (!strcmp(op, "open")) {
            for (int i = 0; i < 3; i++) {
                int fd = device(i);
                printf("SEAT open %s %d\n", names[i], fd < 0 ? errno : 0);
                if (fd >= 0) CHECK(close(fd) == 0);
            }
        } else if (!strcmp(op, "other") || !strcmp(op, "forced")) {
            refused();
        } else if (!strcmp(op, "separate")) {
            /* The same no-terminal case as a remote command, but also
             * exercised in the offline guest with a real console fd. */
            pid_t child = fork();
            if (!child) {
                CHECK(setsid() == getpid() && tcgetsid(0) == -1 && errno == ENOTTY);
                execl("/bin/seat", "seat", "remote", (char *)NULL);
                _exit(85);
            }
            status_of(child, 0);
        } else if (!strcmp(op, "pty")) {
            pty_session();
        } else if (!strcmp(op, "return")) {
            CHECK(argc == 3);
            end(argv[2]);
        } else if (!strcmp(op, "survive")) {
            survivor();
        } else if (!strcmp(op, "linger")) {
            linger();
        } else if (!strcmp(op, "gone")) {
            gone();
        } else if (!strcmp(op, "late")) {
            /* Horizon's order: nothing waits for input until the screen is mapped. */
            nodes();
            hold();
            watches();
            sync_console("SEAT during");
            input();
            CHECK(request(d, 2) == 0);
        } else {
            if (!strcmp(op, "second")) {
                make_file(SECOND);
                wait_file(TRIED);
            }
            devices();
            if (!strcmp(op, "foreground") || !strcmp(op, "second")) {
                CHECK(ioctl(0, LOGIN, 0) == -1 && errno == EPERM);
                hold();
            } else if (!strcmp(op, "background") || !strcmp(op, "switch")) {
                CHECK(signal(SIGTTOU, SIG_IGN) != SIG_ERR && getpgrp() != getsid(0));
                int before = !strcmp(op, "background");
                if (!before) hold();
                CHECK(tcsetpgrp(0, getsid(0)) == 0 && tcgetpgrp(0) != getpgrp());
                if (before) {
                    refused();
                    CHECK(request(d, 1) == EPERM);
                } else CHECK(request(d, 3) == 0);
                CHECK(tcsetpgrp(0, getpgrp()) == 0);
                if (before) hold();
            } else if (!strcmp(op, "pass") || !strcmp(op, "exclusive")) {
                int pass = !strcmp(op, "pass");
                if (!pass) hold();
                pid_t c = fork();
                if (!c) {
                    if (pass) {
                        CHECK((d = dup(d)) >= 0);
                        invalid();
                    } else {
                        int other = device(0);
                        CHECK(other >= 0 && request(other, 1) == EBUSY);
                    }
                    _exit(0);
                }
                status_of(c, 0);
                if (pass) hold();
            } else if (!strcmp(op, "input")) {
                sync_console("SEAT before");
                silent(0);
                hold();
                sync_console("SEAT during");
                input();
            } else if (!strcmp(op, "next")) {
                hold();
                puts("SEAT next");
                CHECK(close(open(READY, O_CREAT | O_EXCL | O_WRONLY, 0600)) == 0);
                alarm(DEADLINE);
                char b;
                CHECK(read(0, &b, 1) == 1 && b == '\n');
                input();
            } else if (!strcmp(op, "spawn")) {
                hold();
                spawn();
            } else CHECK(0);
            CHECK(request(d, 2) == 0);
        }
    }
    printf("SEAT ok %s\n", op);
    return 0;
}
