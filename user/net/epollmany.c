/* epollmany — how many epoll objects and eventfds there can be, and what
   becomes of them. One word on the command line picks the part:

     many     24 processes, three epoll objects each, every object on its
              own pipe, all held at once; each pipe is written once, out of
              order, and the process that waits on it answers with its data
     limit    one process makes objects until it is refused: every
              descriptor it may have, then -EMFILE; the first and the last
              one still wait; closed, one more can be made
     regs     one object with 200 registrations, each written alone and
              answered with its own data; half deleted, added again
     fork     a child waits on an object its parent has closed
     reuse    a registered pipe closed without a delete, and another pipe
              under the same number: the object says nothing of it; 300
              dead registrations leave room for a live one
     exit     processes that end, are killed while they wait, or call
              execve, with objects open
     nomem    (PAX) no frame left: -ENOMEM, and all is well after
     events   20 processes, five eventfds each, all held at once; then one
              process with as many as it has descriptors
     count    (PAX) /proc/pax-ready's counts follow what is open

   Its output on PAX must be its output on Linux, but for the lines that
   start with `~`, which only PAX prints or where PAX answers otherwise by
   design. A part that would fill the memory runs on PAX alone: a file only
   PAX has, /proc/pax-io, tells it where it is. Every wait has an end. */
#define _GNU_SOURCE
#include "say.h"
#pragma GCC diagnostic ignored "-Wunused-result"
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/epoll.h>
#include <sys/eventfd.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>

#define FDS 1024

static int on_pax(void) { return access("/proc/pax-io", F_OK) == 0; }

static void nap(int ms)
{
    struct timespec t = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&t, 0);
}

static int add(int ep, int fd, uint64_t data)
{
    struct epoll_event e;
    memset(&e, 0, sizeof e);
    e.events = EPOLLIN;
    e.data.u64 = data;
    return epoll_ctl(ep, EPOLL_CTL_ADD, fd, &e);
}

/* One event, its data `want`, within `ms`: 1; 0 for anything else. */
static int one_event(int ep, uint64_t want, int ms)
{
    struct epoll_event ev[8];
    memset(ev, 0, sizeof ev);
    return epoll_wait(ep, ev, 8, ms) == 1 && ev[0].data.u64 == want && ev[0].events == EPOLLIN;
}

/* Nothing to report now. */
static int silent(int ep)
{
    struct epoll_event ev[8];
    return epoll_wait(ep, ev, 8, 0) == 0;
}

static int readable(int fd, int ms)
{
    struct pollfd p = { fd, POLLIN, 0 };
    return poll(&p, 1, ms) == 1 && (p.revents & POLLIN);
}

/* The limit PAX gives a process, on Linux too: lowered only when it is
   another (PAX's cannot be set). */
static void same_limit(void)
{
    struct rlimit r;
    getrlimit(RLIMIT_NOFILE, &r);
    if (r.rlim_cur != FDS) {
        r.rlim_cur = FDS;
        setrlimit(RLIMIT_NOFILE, &r);
    }
}

static int fds_open(void)
{
    int n = 0;
    for (int fd = 0; fd < FDS; fd++)
        n += fcntl(fd, F_GETFD) >= 0;
    return n;
}

/* Every child ended with status 0: how many of `n`. */
static int ended_well(const pid_t *k, int n)
{
    int good = 0, st;
    for (int i = 0; i < n; i++)
        good += waitpid(k[i], &st, 0) == k[i] && WIFEXITED(st) && WEXITSTATUS(st) == 0;
    return good;
}

struct word { int who, what, ok, err; uint64_t data; };

/* --- many ------------------------------------------------------------------ */
#define PROCS 24
#define EACH 3

static void many_child(int c, int in[PROCS][EACH], int up)
{
    int ep[EACH], bad = 0;
    struct word w = { c, 0, 1, 0, 0 };
    for (int o = 0; o < EACH; o++) {
        ep[o] = epoll_create1(EPOLL_CLOEXEC);
        if (ep[o] < 0 || add(ep[o], in[c][o], 1000 + c * EACH + o) < 0) {
            w.ok = 0;
            w.err = errno;
            break;
        }
        w.what++;
    }
    write(up, &w, sizeof w);
    if (!w.ok)
        _exit(1);
    for (int o = 0; o < EACH; o++) {
        struct epoll_event ev[8];
        char b;
        memset(ev, 0, sizeof ev);
        int n = epoll_wait(ep[o], ev, 8, 60000);
        if (n != 1 || read(in[c][o], &b, 1) != 1)
            _exit(1);
        struct word a = { c, o, 1, 0, ev[0].data.u64 };
        write(up, &a, sizeof a);
    }
    for (int o = 0; o < EACH; o++) {
        bad += !silent(ep[o]);
        bad += close(ep[o]) != 0;
    }
    _exit(bad ? 1 : 0);
}

static int many(void)
{
    static int in[PROCS][EACH], out[PROCS][EACH];
    int up[2], made = 0, refused = 0, err = 0, right = 0, other = 0, none = 0;
    pid_t k[PROCS];
    struct word w;
    pipe(up);
    for (int c = 0; c < PROCS; c++)
        for (int o = 0; o < EACH; o++) {
            int p[2];
            if (pipe(p) < 0) {
                say("many: pipe: -%s\n", ename(errno));
                return 1;
            }
            in[c][o] = p[0];
            out[c][o] = p[1];
        }
    for (int c = 0; c < PROCS; c++) {
        k[c] = fork();
        if (k[c] == 0)
            many_child(c, in, up[1]);
    }
    for (int c = 0; c < PROCS; c++) {
        if (!readable(up[0], 10000) || read(up[0], &w, sizeof w) != sizeof w)
            break;
        made += w.what;
        if (!w.ok && !refused++)
            err = w.err;
    }
    say("many: %d processes hold %d epoll objects at once; processes refused: %d%s%s\n", PROCS, made, refused, refused ? ", first -" : "", refused ? ename(err) : "");
    if (refused || made != PROCS * EACH) {
        for (int c = 0; c < PROCS; c++)
            kill(k[c], SIGKILL);
        ended_well(k, PROCS);
        return 1;
    }
    nap(300); /* every one of them is waiting on its first object now */
    for (int o = 0; o < EACH && !none; o++)
        for (int i = 0; i < PROCS && !none; i++) {
            int c = (i * 7 + 5 + o) % PROCS;
            write(out[c][o], "x", 1);
            if (!readable(up[0], 2000) || read(up[0], &w, sizeof w) != sizeof w)
                none++;
            else if (w.who == c && w.what == o && w.data == (uint64_t)(1000 + c * EACH + o))
                right++;
            else
                other++;
        }
    say("many: written one at a time: %d answered by the process that waits on it, with its data; %d by another; %d not in 2 s\n", right, other, none);
    if (none)
        for (int c = 0; c < PROCS; c++)
            kill(k[c], SIGKILL);
    say("many: %d of %d processes found nothing more, closed all and ended 0\n", ended_well(k, PROCS), PROCS);
    return right == PROCS * EACH ? 0 : 1;
}

/* --- limit ------------------------------------------------------------------ */
static int limit(void)
{
    static int ep[FDS];
    int p[2], n = 0;
    same_limit();
    pipe(p);
    int had = fds_open();
    while (n < FDS && (ep[n] = epoll_create1(0)) >= 0)
        n++;
    int e = errno;
    say("limit: every descriptor left is an epoll object: %s; the next: -%s\n", n + had == FDS ? "yes" : "no", ename(e));
    if (n + had != FDS)
        say("limit: %d made, %d descriptors before\n", n, had);
    if (n < 2)
        return 1;
    int a = add(ep[0], p[0], 1), b = add(ep[n - 1], p[0], 2);
    int s = silent(ep[0]) && silent(ep[n - 1]);
    write(p[1], "x", 1);
    say("limit: the first and the last: added %s, silent %s, then each its event %s\n", a == 0 && b == 0 ? "yes" : "no", s ? "yes" : "no",
        one_event(ep[0], 1, 1000) && one_event(ep[n - 1], 2, 1000) ? "yes" : "no");
    int shut = 0;
    for (int i = 0; i < n; i++)
        shut += close(ep[i]) == 0;
    int again = epoll_create1(0);
    say("limit: all closed: %s; one more: %s\n", shut == n ? "yes" : "no", again >= 0 ? "ok" : ename(errno));
    close(again);
    return 0;
}

/* --- regs -------------------------------------------------------------------- */
#define REGS 200

static int each_alone(int ep, int p[REGS][2], uint64_t base)
{
    int good = 0;
    char b;
    for (int i = 0; i < REGS; i++) {
        int j = (i * 77 + 13) % REGS;
        write(p[j][1], "x", 1);
        good += one_event(ep, base + j, 1000);
        read(p[j][0], &b, 1);
    }
    return good;
}

static int regs(void)
{
    static int p[REGS][2];
    int ep = epoll_create1(0), ok = 0, gone = 0, quiet = 0, back = 0;
    char b;
    same_limit();
    for (int i = 0; i < REGS; i++)
        ok += pipe(p[i]) == 0 && add(ep, p[i][0], 5000 + i) == 0;
    say("regs: %d registrations in one object\n", ok);
    if (ok != REGS)
        return 1;
    say("regs: each written alone: %d events with its own data\n", each_alone(ep, p, 5000));
    for (int i = 50; i < 150; i++)
        gone += epoll_ctl(ep, EPOLL_CTL_DEL, p[i][0], 0) == 0;
    for (int i = 50; i < 150; i++) {
        write(p[i][1], "x", 1);
        quiet += silent(ep);
        read(p[i][0], &b, 1);
    }
    say("regs: %d deleted from the middle, %d silent when written\n", gone, quiet);
    for (int i = 50; i < 150; i++)
        back += add(ep, p[i][0], 5000 + i) == 0;
    say("regs: %d added again; each written alone: %d events with its own data\n", back, each_alone(ep, p, 5000));
    for (int i = 0; i < REGS; i++) {
        close(p[i][0]);
        close(p[i][1]);
    }
    say("regs: every pipe closed: silent %s\n", silent(ep) ? "yes" : "no");
    /* 257 registrations of one pipe's end, by as many numbers. */
    pipe(p[0]);
    int e2 = epoll_create1(0), n = 0, e = 0;
    for (int i = 0; i < 257; i++) {
        int d = fcntl(p[0][0], F_DUPFD, 100);
        if (d < 0 || add(e2, d, i) < 0) {
            e = errno;
            break;
        }
        n++;
    }
    say("~regs: one object took %d, the next: %s%s\n", n, e ? "-" : "", e ? ename(e) : "not asked");
    return 0;
}

/* --- fork --------------------------------------------------------------------- */
static int forked(void)
{
    int p[2], ep = epoll_create1(0);
    pipe(p);
    add(ep, p[0], 77);
    pid_t k = fork();
    if (k == 0) {
        int good = one_event(ep, 77, 5000);
        good = close(ep) == 0 && good;
        _exit(good ? 0 : 1);
    }
    nap(200); /* the child waits on the object the two share */
    int c = close(ep);
    nap(200);
    write(p[1], "x", 1);
    say("fork: the parent closed its descriptor (%s); the child, waiting, had the event: %s\n", c == 0 ? "ok" : ename(errno), ended_well(&k, 1) == 1 ? "yes" : "no");
    return 0;
}

/* --- reuse -------------------------------------------------------------------- */
static int reuse(void)
{
    int ep = epoll_create1(0), same = 0, quiet = 0, added = 0, right = 0, p[2], q[2];
    for (int i = 0; i < 100; i++) {
        pipe(p);
        add(ep, p[0], 1);
        close(p[0]);
        close(p[1]);
        pipe(q);
        same += q[0] == p[0];
        write(q[1], "x", 1);
        quiet += silent(ep);
        added += add(ep, q[0], 2 + i) == 0;
        right += one_event(ep, 2 + i, 1000);
        close(q[0]);
        close(q[1]);
    }
    say("reuse: 100 times: a new pipe under a dead registration's number %d, silent %d, added %d, its own event %d\n", same, quiet, added, right);
    int dead = 0;
    for (int i = 0; i < 300; i++) {
        pipe(p);
        int d = fcntl(p[0], F_DUPFD, 100 + i);
        dead += d == 100 + i && add(ep, d, 9) == 0;
        close(d);
        close(p[0]);
        close(p[1]);
    }
    pipe(p);
    int a = add(ep, p[0], 4242);
    write(p[1], "x", 1);
    say("reuse: %d registrations added, each closed undeleted; one more: %s, its own event %s\n", dead, a == 0 ? "ok" : ename(errno), one_event(ep, 4242, 1000) ? "yes" : "no");
    return 0;
}

/* --- exit ---------------------------------------------------------------------- */
static int three(int flags, int *ep, int *p)
{
    int ok = pipe(p) == 0;
    for (int i = 0; i < 3; i++) {
        ep[i] = epoll_create1(flags);
        ok = ok && ep[i] >= 0 && add(ep[i], p[0], i) == 0;
    }
    return ok;
}

static int ending(char *self)
{
    int ep[3], p[2], up[2], st, killed = 0, waiting = 0;
    pid_t k[4];
    char b;
    for (int i = 0; i < 4; i++)
        if ((k[i] = fork()) == 0)
            _exit(three(0, ep, p) ? 0 : 1);
    say("exit: %d of 4 processes ended with three objects open\n", ended_well(k, 4));
    pipe(up);
    for (int i = 0; i < 4; i++)
        if ((k[i] = fork()) == 0) {
            int ok = three(0, ep, p);
            write(up[1], ok ? "w" : "x", 1);
            struct epoll_event ev;
            epoll_wait(ep[1], &ev, 1, 60000);
            _exit(1);
        }
    for (int i = 0; i < 4; i++)
        waiting += readable(up[0], 10000) && read(up[0], &b, 1) == 1 && b == 'w';
    nap(200);
    for (int i = 0; i < 4; i++)
        kill(k[i], SIGKILL);
    for (int i = 0; i < 4; i++)
        killed += waitpid(k[i], &st, 0) == k[i] && WIFSIGNALED(st) && WTERMSIG(st) == SIGKILL;
    say("exit: %d of 4 killed while they waited (%d had begun)\n", killed, waiting);
    if ((k[0] = fork()) == 0) {
        char a[3][12];
        if (!three(EPOLL_CLOEXEC, ep, p))
            _exit(1);
        for (int i = 0; i < 3; i++)
            snprintf(a[i], sizeof a[i], "%d", ep[i]);
        char *v[] = { self, "closed", a[0], a[1], a[2], 0 };
        char *none[] = { 0 };
        execve(self, v, none);
        _exit(2);
    }
    say("exit: execve closed the three opened for it: %s\n", ended_well(k, 1) == 1 ? "yes" : "no");
    return 0;
}

/* --- nomem ----------------------------------------------------------------------- */
#define CHUNKS 512

static int nomem(void)
{
    static void *at[CHUNKS];
    static size_t len[CHUNKS];
    int n = 0, p[2], ep, d;
    if (on_pax()) {
        ep = epoll_create1(0);
        pipe(p);
        int have = 0;
        for (int i = 0; i < 63; i++) { /* as many as an object's first frame holds */
            d = fcntl(p[0], F_DUPFD, 100);
            have += add(ep, d, i) == 0;
        }
        d = fcntl(p[0], F_DUPFD, 100);
        for (size_t size = 64UL << 20; size >= 4096; size /= 2)
            while (n < CHUNKS) {
                void *m = mmap(0, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
                if (m == MAP_FAILED)
                    break;
                at[n] = m;
                len[n++] = size;
            }
        int made = 0, e;
        static int ex[64];
        while (made < 64 && (ex[made] = epoll_create1(0)) >= 0)
            made++;
        e = made == 64 ? 0 : errno;
        int r = add(ep, d, 63), re = errno;
        for (int i = 0; i < made; i++)
            close(ex[i]);
        for (int i = 0; i < n; i++)
            munmap(at[i], len[i]);
        say("~nomem: %d registrations; then with no frame left: epoll_create1 -%s; a 64th registration %s%s\n", have, ename(e), r < 0 ? "-" : "", r < 0 ? ename(re) : "ok");
        int a = epoll_create1(0);
        r = add(ep, d, 63);
        write(p[1], "x", 1);
        struct epoll_event ev[80];
        say("~nomem: the memory given back: epoll_create1 %s; the 64th %s; %d events\n", a >= 0 ? "ok" : ename(errno), r == 0 ? "ok" : ename(errno), epoll_wait(ep, ev, 80, 0));
    }
    say("nomem: done\n");
    return 0;
}

/* --- events ------------------------------------------------------------------------ */
#define EPROCS 20
#define EEACH 5

static int events(void)
{
    int up[2], go[2], made = 0, refused = 0, err = 0;
    pid_t k[EPROCS];
    struct word w;
    pipe(up);
    pipe(go);
    for (int c = 0; c < EPROCS; c++)
        if ((k[c] = fork()) == 0) {
            int v[EEACH], bad = 0;
            char b;
            struct word m = { c, 0, 1, 0, 0 };
            for (int i = 0; i < EEACH; i++) {
                v[i] = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
                uint64_t x = 1000 * (c + 1) + i;
                if (v[i] < 0 || write(v[i], &x, 8) != 8) {
                    m.ok = 0;
                    m.err = errno;
                    break;
                }
                m.what++;
            }
            write(up[1], &m, sizeof m);
            if (!m.ok || !readable(go[0], 20000) || read(go[0], &b, 1) != 1)
                _exit(1);
            for (int i = 0; i < EEACH; i++) {
                uint64_t x = 0;
                bad += read(v[i], &x, 8) != 8 || x != (uint64_t)(1000 * (c + 1) + i);
            }
            _exit(bad ? 1 : 0);
        }
    for (int c = 0; c < EPROCS; c++) {
        if (!readable(up[0], 10000) || read(up[0], &w, sizeof w) != sizeof w)
            break;
        made += w.what;
        if (!w.ok && !refused++)
            err = w.err;
    }
    for (int c = 0; c < EPROCS; c++)
        write(go[1], "g", 1);
    say("events: %d processes hold %d eventfds at once; processes refused: %d%s%s\n", EPROCS, made, refused, refused ? ", first -" : "", refused ? ename(err) : "");
    say("events: %d of %d processes read their own five values back\n", ended_well(k, EPROCS), EPROCS);
    static int ev[FDS];
    int n = 0;
    same_limit();
    int had = fds_open();
    while (n < FDS && (ev[n] = eventfd(7, EFD_NONBLOCK)) >= 0)
        n++;
    int e = errno;
    say("events: one process: every descriptor left is an eventfd: %s; the next: -%s\n", n + had == FDS ? "yes" : "no", ename(e));
    return 0;
}

/* --- count -------------------------------------------------------------------------- */
/* The number after `name ` at the start of a line of /proc/pax-ready; -1 for none. */
static long count_of(const char *name)
{
    char b[1024], *q;
    int f = open("/proc/pax-ready", O_RDONLY);
    if (f < 0)
        return -1;
    int n = read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    size_t l = strlen(name);
    for (q = b; q && *q; q = strchr(q, '\n'), q = q ? q + 1 : 0)
        if (!strncmp(q, name, l) && q[l] == ' ')
            return atol(q + l + 1);
    return -1;
}

static int count(void)
{
    if (on_pax()) {
        int ep[5], ev[3], p[2];
        long e0 = count_of("epolls"), r0 = count_of("registrations"), v0 = count_of("eventfds");
        pipe(p);
        for (int i = 0; i < 5; i++)
            ep[i] = epoll_create1(0);
        for (int i = 0; i < 3; i++)
            ev[i] = eventfd(0, 0);
        add(ep[0], p[0], 1);
        add(ep[4], ev[2], 2);
        say("~count: /proc/pax-ready %s; five objects, two registrations, three eventfds: +%ld, +%ld, +%ld\n", e0 < 0 || r0 < 0 || v0 < 0 ? "missing" : "there",
            count_of("epolls") - e0, count_of("registrations") - r0, count_of("eventfds") - v0);
        for (int i = 0; i < 5; i++)
            close(ep[i]);
        for (int i = 0; i < 3; i++)
            close(ev[i]);
        say("~count: all closed: +%ld, +%ld, +%ld\n", count_of("epolls") - e0, count_of("registrations") - r0, count_of("eventfds") - v0);
    }
    say("count: done\n");
    return 0;
}

int main(int argc, char **argv)
{
    const char *w = argc > 1 ? argv[1] : "";
    signal(SIGPIPE, SIG_IGN);
    if (!strcmp(w, "closed")) {
        int shut = argc == 5;
        for (int i = 2; i < argc; i++)
            shut = shut && fcntl(atoi(argv[i]), F_GETFD) < 0 && errno == EBADF;
        return shut ? 0 : 1;
    }
    if (!strcmp(w, "many"))
        return many();
    if (!strcmp(w, "limit"))
        return limit();
    if (!strcmp(w, "regs"))
        return regs();
    if (!strcmp(w, "fork"))
        return forked();
    if (!strcmp(w, "reuse"))
        return reuse();
    if (!strcmp(w, "exit"))
        return ending(argv[0]);
    if (!strcmp(w, "nomem"))
        return nomem();
    if (!strcmp(w, "events"))
        return events();
    if (!strcmp(w, "count"))
        return count();
    say("usage: epollmany many|limit|regs|fork|reuse|exit|nomem|events|count\n");
    return 2;
}
