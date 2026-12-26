/* openmany — how many open files there can be, and what stays true among
   many (pax#1102). One word on the command line picks the part:

     many     5 processes hold 1,000 open files each, every one with an
              offset of its own
     kinds    with 3,000 held, one more of each kind that is an open file
     exec     an ordinary user holds 3,000; root and another user each
              start a program
     events   3,000 eventfds in 3 processes, each its own value; new ones
              where others closed with a value start at zero
     writer   among 1,500 others, a file open for writing does not run,
              and runs once it is closed
     lock     flock between processes: shared, exclusive, converted, waited
              for, shared by dup and fork, dropped at an end
     names    300 openers of one file: moved, then removed
     stale    an epoll registration whose file has closed, its place used
              again by others
     nomem    (PAX) no memory left: -ENOMEM, and all is well after
     reserve  (PAX) little memory left: an ordinary user is refused a file
              and an epoll object, root is not
     cost     (PAX) open, execve and flock beside 20,000 open files, against
              beside none
     edge     (PAX) a file nobody else has open, opened and closed with 0 to
              40 pipes open: one more never costs much more
     hold     (PAX) one file with 20,000 openers renamed and removed
     most     (PAX) the same with as many openers as one user can make; run
              alone, it needs 4 GiB
     count    (PAX) /proc/sys/fs/file-nr and /proc/pax-ready follow

   Its output on PAX must be its output on Linux, but for the lines that
   start with `~`. The parts marked PAX say only `done` elsewhere: they fill
   the memory, or read what only PAX has. Every wait has an end. Its files
   are /om.*, made and removed by it. */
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
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>

#define FDS 1024
#define HELD 1000
static char *self;

static int on_pax(void) { return access("/proc/pax-io", F_OK) == 0; }

static void nap(int ms)
{
    struct timespec t = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&t, 0);
}

static void same_limit(void)
{
    struct rlimit r;
    getrlimit(RLIMIT_NOFILE, &r);
    if (r.rlim_cur != FDS) {
        r.rlim_cur = FDS;
        setrlimit(RLIMIT_NOFILE, &r);
    }
}

static int readable(int fd, int ms)
{
    struct pollfd p = { fd, POLLIN, 0 };
    return poll(&p, 1, ms) == 1 && (p.revents & POLLIN);
}

static int status_of(pid_t k)
{
    int st;
    if (waitpid(k, &st, 0) != k)
        return -1;
    return WIFEXITED(st) ? WEXITSTATUS(st) : 1000 + WTERMSIG(st);
}

/* A program started and ended: its status, or 200 + errno when it did not start. */
static int start(const char *path, int uid)
{
    pid_t k = fork();
    if (k == 0) {
        if (uid && setuid(uid) < 0)
            _exit(199);
        char *v[] = { (char *)path, "hello", 0 }, *none[] = { 0 };
        execve(path, v, none);
        _exit(200 + (errno < 50 ? errno : 50));
    }
    return k < 0 ? 198 : status_of(k);
}

static const char *started(int st, char *b, size_t cap)
{
    if (st == 7)
        return "it ran";
    if (st > 200 && st < 250)
        snprintf(b, cap, "-%s", st - 200 == ETXTBSY ? "ETXTBSY" : ename(st - 200));
    else
        snprintf(b, cap, "status %d", st);
    return b;
}

/* --- processes that hold open files ----------------------------------------- */
#define HOLDERS 512
struct holders { int n, go[2], up[2], held, err; pid_t k[HOLDERS]; };
struct word { int n, err; };

/* `n` processes, each opening `path` `each` times (0: until it is refused),
   as user `uid` (0: as it is), and keeping them until `let_go`. */
static void hold(struct holders *h, int n, int uid, const char *path, int each)
{
    struct word w;
    h->n = n;
    h->held = h->err = 0;
    pipe(h->go);
    pipe(h->up);
    for (int i = 0; i < n; i++) {
        h->k[i] = fork();
        if (h->k[i] < 0) {
            h->err = errno;
            h->n = i;
            break;
        }
        if (h->k[i] == 0) {
            char b;
            close(h->go[1]);
            if (uid && setuid(uid) < 0)
                _exit(9);
            w.n = w.err = 0;
            while (!each || w.n < each) {
                if (open(path, O_RDONLY) < 0) {
                    w.err = errno;
                    break;
                }
                w.n++;
            }
            write(h->up[1], &w, sizeof w);
            read(h->go[0], &b, 1);
            _exit(0);
        }
    }
    for (int i = 0; i < h->n; i++) {
        if (!readable(h->up[0], 60000) || read(h->up[0], &w, sizeof w) != sizeof w)
            break;
        h->held += w.n;
        if (w.err && !h->err)
            h->err = w.err;
    }
}

static int let_go(struct holders *h)
{
    int good = 0;
    close(h->go[0]);
    close(h->go[1]);
    for (int i = 0; i < h->n; i++)
        good += status_of(h->k[i]) == 0;
    close(h->up[0]);
    close(h->up[1]);
    return good;
}

/* --- many --------------------------------------------------------------------- */
static int many(void)
{
    int up[2], go[2], held = 0, right = 0, ended = 0, err = 0;
    pid_t k[5];
    struct word w;
    same_limit();
    pipe(up);
    pipe(go);
    for (int c = 0; c < 5; c++)
        if ((k[c] = fork()) == 0) {
            static int fd[HELD];
            char b;
            close(go[1]);
            w.n = w.err = 0;
            for (int i = 0; i < HELD; i++) {
                if ((fd[i] = open(self, O_RDONLY)) < 0) {
                    w.err = errno;
                    break;
                }
                lseek(fd[i], 8L * (c * HELD + i), SEEK_SET);
                w.n++;
            }
            int n = w.n;
            write(up[1], &w, sizeof w);
            read(go[0], &b, 1); /* until every process holds its own */
            w.n = 0;
            for (int i = 0; i < n; i++) {
                uint64_t x = 1, y = 2;
                off_t at = 8L * (c * HELD + i);
                w.n += read(fd[i], &x, 8) == 8 && pread(fd[0], &y, 8, at) == 8 && x == y && lseek(fd[i], 0, SEEK_CUR) == at + 8;
            }
            write(up[1], &w, sizeof w);
            _exit(0);
        }
    for (int c = 0; c < 5 && readable(up[0], 60000) && read(up[0], &w, sizeof w) == sizeof w; c++) {
        held += w.n;
        if (w.err)
            err = w.err;
    }
    say("many: 5 processes hold %d open files at once%s%s\n", held, err ? "; refused -" : "", err ? ename(err) : "");
    close(go[0]);
    close(go[1]);
    for (int c = 0; c < 5 && readable(up[0], 60000) && read(up[0], &w, sizeof w) == sizeof w; c++)
        right += w.n;
    for (int c = 0; c < 5; c++)
        ended += status_of(k[c]) == 0;
    say("many: %d read on from their own offsets; %d of 5 ended 0\n", right, ended);
    return 0;
}

/* --- kinds --------------------------------------------------------------------- */
static struct holders H;

static void one(const char *what, int fd)
{
    say("kinds: %s: %s\n", what, fd >= 0 ? "ok" : ename(errno));
}

static int kinds(void)
{
    int p[2] = { -1, -1 }, s[2] = { -1, -1 };
    same_limit();
    hold(&H, 3, 0, self, HELD);
    say("kinds: 3 processes hold %d\n", H.held);
    one("a file", open(self, O_RDONLY));
    one("a directory", open("/", O_RDONLY | O_DIRECTORY));
    one("a pipe", pipe(p) == 0 ? p[0] : -1);
    one("a socket pair", socketpair(AF_UNIX, SOCK_STREAM, 0, s) == 0 ? s[0] : -1);
    one("a datagram socket", socket(AF_INET, SOCK_DGRAM, 0));
    int l = socket(AF_INET, SOCK_STREAM, 0), on = 1;
    struct sockaddr_in a = sin_of("127.0.0.1", 4611);
    one("a stream socket", l);
    setsockopt(l, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    bind(l, (struct sockaddr *)&a, sizeof a);
    listen(l, 2);
    int c = socket(AF_INET, SOCK_STREAM, 0);
    one("a connection made", connect(c, (struct sockaddr *)&a, sizeof a) == 0 ? c : -1);
    one("a connection taken", readable(l, 2000) ? accept(l, 0, 0) : -1);
    one("an eventfd", eventfd(0, 0));
    one("an epoll object", epoll_create1(0));
    one("a duplicate", dup(0));
    say("kinds: %d of 3 ended 0\n", let_go(&H));
    return 0;
}

/* --- exec ----------------------------------------------------------------------- */
static int execs(void)
{
    char b[32];
    same_limit();
    hold(&H, 3, 1000, self, HELD);
    say("exec: user 1000 holds %d in 3 processes\n", H.held);
    say("exec: root starts a program: %s\n", started(start(self, 0), b, sizeof b));
    say("exec: user 1001 starts one: %s\n", started(start(self, 1001), b, sizeof b));
    say("exec: %d of 3 ended 0\n", let_go(&H));
    return 0;
}

/* --- events ---------------------------------------------------------------------- */
static int events(void)
{
    int up[2], go[2], held = 0, right = 0, err = 0;
    pid_t k[3];
    struct word w;
    same_limit();
    pipe(up);
    pipe(go);
    for (int c = 0; c < 3; c++)
        if ((k[c] = fork()) == 0) {
            static int v[HELD];
            char b;
            close(go[1]);
            w.n = w.err = 0;
            for (int i = 0; i < HELD; i++) {
                uint64_t x = 1 + c * HELD + i;
                if ((v[i] = eventfd(0, EFD_NONBLOCK | (i & 1 ? EFD_SEMAPHORE : 0))) < 0 || write(v[i], &x, 8) != 8) {
                    w.err = errno;
                    break;
                }
                w.n++;
            }
            int n = w.n;
            write(up[1], &w, sizeof w);
            read(go[0], &b, 1);
            w.n = 0;
            for (int i = 0; i < n; i++) {
                uint64_t x = 0;
                w.n += read(v[i], &x, 8) == 8 && x == (i & 1 ? 1 : (uint64_t)(1 + c * HELD + i));
            }
            write(up[1], &w, sizeof w);
            _exit(0);
        }
    for (int c = 0; c < 3 && readable(up[0], 60000) && read(up[0], &w, sizeof w) == sizeof w; c++) {
        held += w.n;
        if (w.err)
            err = w.err;
    }
    say("events: 3 processes hold %d eventfds at once%s%s\n", held, err ? "; refused -" : "", err ? ename(err) : "");
    close(go[0]);
    close(go[1]);
    for (int c = 0; c < 3 && readable(up[0], 60000) && read(up[0], &w, sizeof w) == sizeof w; c++)
        right += w.n;
    for (int c = 0; c < 3; c++)
        status_of(k[c]);
    /* new ones in the places of others that closed with a value in them */
    int v[100], empty = 0;
    uint64_t x;
    for (int i = 0; i < 100; i++)
        v[i] = eventfd(7, EFD_NONBLOCK);
    for (int i = 0; i < 100; i++)
        close(v[i]);
    for (int i = 0; i < 100; i++)
        v[i] = eventfd(0, EFD_NONBLOCK);
    for (int i = 0; i < 100; i++)
        empty += v[i] >= 0 && read(v[i], &x, 8) < 0 && errno == EAGAIN;
    say("events: %d read their own value; 100 closed at 7, then 100 new ones: empty %d\n", right, empty);
    return 0;
}

/* --- writer ----------------------------------------------------------------------- */
static int copy_self(const char *to)
{
    static char b[65536];
    int in = open(self, O_RDONLY), out = open(to, O_WRONLY | O_CREAT | O_TRUNC, 0755);
    ssize_t n;
    while ((n = read(in, b, sizeof b)) > 0)
        if (write(out, b, n) != n)
            break;
    close(in);
    return out;
}

static int writer(void)
{
    char b[32];
    same_limit();
    hold(&H, 3, 0, self, 500);
    int w = copy_self("/om.x");
    say("writer: among %d others, open for writing: %s\n", H.held, started(start("/om.x", 0), b, sizeof b));
    int d = dup(w);
    close(w);
    say("writer: one of two descriptors closed: %s\n", started(start("/om.x", 0), b, sizeof b));
    int r = open("/om.x", O_RDONLY);
    close(d);
    say("writer: closed, one reader left: %s\n", started(start("/om.x", 0), b, sizeof b));
    int w1 = open("/om.x", O_WRONLY), w2 = open("/om.x", O_RDWR);
    close(w1);
    say("writer: two writers, one closed: %s\n", started(start("/om.x", 0), b, sizeof b));
    close(w2);
    say("writer: both closed: %s\n", started(start("/om.x", 0), b, sizeof b));
    close(r);
    unlink("/om.x");
    let_go(&H);
    return 0;
}

/* --- lock --------------------------------------------------------------------------- */
static const char *lk(int fd, int op)
{
    return flock(fd, op) == 0 ? "ok" : errno == EWOULDBLOCK ? "EWOULDBLOCK" : ename(errno);
}

static int lock(void)
{
    int a = open("/om.l", O_RDWR | O_CREAT, 0644), b = open("/om.l", O_RDONLY), c = open("/om.l", O_RDONLY), up[2];
    char x;
    pipe(up);
    /* the only opener holds it, and then a second comes */
    int d0 = open("/om.k", O_RDWR | O_CREAT, 0644);
    say("lock: the only opener has it: %s, ", lk(d0, LOCK_EX | LOCK_NB));
    int d1 = open("/om.k", O_RDONLY);
    say("a second opener: %s; made shared: ", lk(d1, LOCK_SH | LOCK_NB));
    close(d1);
    say("%s, ", lk(d0, LOCK_SH | LOCK_NB));
    d1 = open("/om.k", O_RDONLY);
    say("a second, exclusive: %s, ", lk(d1, LOCK_EX | LOCK_NB));
    say("shared: %s\n", lk(d1, LOCK_SH | LOCK_NB));
    close(d0);
    close(d1);
    unlink("/om.k");
    say("lock: shared, shared: %s, ", lk(a, LOCK_SH | LOCK_NB));
    say("%s; exclusive beside them: ", lk(b, LOCK_SH | LOCK_NB));
    say("%s\n", lk(c, LOCK_EX | LOCK_NB));
    say("lock: one dropped: %s, exclusive: ", lk(a, LOCK_UN));
    say("%s; both: ", lk(c, LOCK_EX | LOCK_NB));
    say("%s, exclusive: ", lk(b, LOCK_UN));
    say("%s; shared beside it: ", lk(c, LOCK_EX | LOCK_NB));
    say("%s\n", lk(a, LOCK_SH | LOCK_NB));
    say("lock: made shared: %s, ", lk(c, LOCK_SH | LOCK_NB));
    say("another shared: %s, made exclusive: ", lk(a, LOCK_SH | LOCK_NB));
    say("%s\n", lk(a, LOCK_EX | LOCK_NB));
    lk(a, LOCK_UN);
    lk(c, LOCK_UN);
    /* a duplicate and a child's copy are the same lock */
    int d = dup(a);
    say("lock: exclusive: %s, by its duplicate: ", lk(a, LOCK_EX | LOCK_NB));
    say("%s, by another: ", lk(d, LOCK_EX | LOCK_NB));
    say("%s\n", lk(b, LOCK_EX | LOCK_NB));
    close(a);
    say("lock: one of the two closed, by another: %s\n", lk(b, LOCK_EX | LOCK_NB));
    pid_t k = fork();
    if (k == 0)
        _exit(flock(d, LOCK_UN) == 0 ? 0 : 1);
    int st = status_of(k);
    say("lock: a child dropped it: %d, by another: ", st);
    say("%s\n", lk(b, LOCK_EX | LOCK_NB));
    /* one waits, and has it when it is dropped */
    k = fork();
    if (k == 0) {
        int f = open("/om.l", O_RDONLY);
        write(up[1], "w", 1);
        flock(f, LOCK_EX);
        write(up[1], "h", 1);
        nap(60000);
        _exit(0);
    }
    int w = readable(up[0], 5000) && read(up[0], &x, 1) == 1 && x == 'w';
    nap(200);
    say("lock: a process waits for it: %s, has it: %s; dropped: ", w ? "yes" : "no", readable(up[0], 0) ? "yes" : "no");
    say("%s, ", lk(b, LOCK_UN));
    say("has it: %s, by another: ", readable(up[0], 2000) ? "yes" : "no");
    say("%s\n", lk(b, LOCK_SH | LOCK_NB));
    kill(k, SIGKILL);
    status_of(k);
    say("lock: its holder killed: %s\n", lk(b, LOCK_EX | LOCK_NB));
    close(b);
    say("lock: the last descriptor of the holder closed: %s\n", lk(c, LOCK_EX | LOCK_NB));
    close(c);
    close(d);
    unlink("/om.l");
    return 0;
}

/* --- names ---------------------------------------------------------------------------- */
#define OPENERS 300

/* How many of fd[0..n) read as `want` in /proc/self/fd. */
static int reads(const int *fd, int n, const char *want)
{
    int good = 0;
    for (int i = 0; i < n; i++) {
        char p[40], b[128];
        snprintf(p, sizeof p, "/proc/self/fd/%d", fd[i]);
        ssize_t l = readlink(p, b, sizeof b - 1);
        if (l > 0) {
            b[l] = 0;
            good += !strcmp(b, want);
        }
    }
    return good;
}

static int names(void)
{
    static int fd[OPENERS], g[20];
    int right = 0, n = 0;
    same_limit();
    mkdir("/om.a", 0755);
    mkdir("/om.b", 0755);
    mkdir("/om.c", 0755);
    /* a removed file with one opener, then a second through its link */
    int w = open("/om.a/one", O_RDWR | O_CREAT, 0644), again = -1;
    unlink("/om.a/one");
    if (on_pax()) {
        char p[40];
        int first = reads(&w, 1, "/om.a/one (deleted)");
        snprintf(p, sizeof p, "/proc/self/fd/%d", w);
        again = open(p, O_RDONLY);
        say("~names: removed with one opener: %d, ", first);
        say("opened again by its link: %d and %d\n", reads(&w, 1, "/om.a/one (deleted)"), reads(&again, 1, "/om.a/one (deleted)"));
    }
    close(w);
    close(again);
    w = open("/om.a/f", O_WRONLY | O_CREAT, 0644);
    write(w, "0123456789", 10);
    close(w);
    for (int i = 0; i < OPENERS; i++)
        n += (fd[i] = open("/om.a/f", O_RDONLY)) >= 0;
    for (int i = 0; i < 20; i++)
        g[i] = open(self, O_RDONLY);
    say("names: %d openers; moved: %s\n", n, rename("/om.a/f", "/om.b/g") == 0 ? "ok" : ename(errno));
    if (on_pax())
        say("~names: as moved %d, others as they were %d\n", reads(fd, OPENERS, "/om.b/g"), reads(g, 20, self));
    /* a second name, and an opener by it: each follows its own directory */
    int l = link("/om.b/g", "/om.c/h");
    int by = open("/om.c/h", O_RDONLY);
    say("names: a second name: %s, opened by it: %s\n", l == 0 ? "ok" : ename(errno), by >= 0 ? "ok" : ename(errno));
    say("names: the second name removed: %s, the first: ", unlink("/om.c/h") == 0 ? "ok" : ename(errno));
    say("%s\n", unlink("/om.b/g") == 0 ? "ok" : ename(errno));
    if (on_pax())
        say("~names: as removed %d, others as they were %d\n", reads(fd, OPENERS, "/om.b/g (deleted)"), reads(g, 20, self));
    for (int i = 0; i < OPENERS; i++) {
        char b[10];
        right += pread(fd[i], b, 10, 0) == 10 && !memcmp(b, "0123456789", 10);
    }
    say("names: %d still read the file\n", right);
    for (int i = 0; i < OPENERS; i++)
        close(fd[i]);
    close(by);
    say("names: directories removed: %s\n", rmdir("/om.a") == 0 && rmdir("/om.b") == 0 && rmdir("/om.c") == 0 ? "ok" : ename(errno));
    return 0;
}

/* --- stale ----------------------------------------------------------------------------- */
static int stale(void)
{
    static int fd[80];
    int ep = epoll_create1(0), quiet = 0, own = 0, p[2], q[2];
    struct epoll_event e = { .events = EPOLLIN, .data.u64 = 1 }, out[4];
    for (int i = 0; i < 2000; i++) {
        /* its place moves from round to round, and past one page of them */
        int others = i % 80;
        for (int j = 0; j < others; j++)
            fd[j] = open(self, O_RDONLY);
        pipe(p);
        e.data.u64 = 1;
        epoll_ctl(ep, EPOLL_CTL_ADD, p[0], &e);
        close(p[0]);
        close(p[1]);
        pipe(q);
        write(q[1], "x", 1);
        quiet += epoll_wait(ep, out, 4, 0) == 0;
        e.data.u64 = 2 + i;
        epoll_ctl(ep, EPOLL_CTL_ADD, q[0], &e);
        own += epoll_wait(ep, out, 4, 1000) == 1 && out[0].data.u64 == (uint64_t)(2 + i);
        close(q[0]);
        close(q[1]);
        for (int j = 0; j < others; j++)
            close(fd[j]);
        quiet += epoll_wait(ep, out, 4, 0) == 0;
    }
    say("stale: 2000 rounds: silent %d of 4000, the new one's own event %d\n", quiet, own);
    return 0;
}

/* --- nomem and reserve -------------------------------------------------------------------- */
#define CHUNKS 512
static void *at[CHUNKS];
static size_t len[CHUNKS];
static int chunks;

static long avail_kb(void)
{
    char b[512], *q;
    int f = open("/proc/meminfo", O_RDONLY), n = read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    q = strstr(b, "MemAvailable:");
    return q ? atol(q + 13) : -1;
}

/* Memory mapped until `keep` KiB are left (0: until refused). */
static void fill(long keep)
{
    for (size_t size = 64UL << 20; size >= 4096; size /= 2)
        while (chunks < CHUNKS) {
            if (keep && avail_kb() < keep + (long)(size >> 10) + 64)
                break;
            void *m = mmap(0, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (m == MAP_FAILED)
                break;
            at[chunks] = m;
            len[chunks++] = size;
        }
}

static void empty(void)
{
    while (chunks > 0) {
        chunks--;
        munmap(at[chunks], len[chunks]);
    }
}

/* Files opened until one is refused, at most 100: why, or 0. All closed. */
static int refusal(int event)
{
    int fd[100], n = 0, e = 0;
    while (n < 100) {
        fd[n] = event ? eventfd(0, 0) : open(self, O_RDONLY);
        if (fd[n] < 0) {
            e = errno;
            break;
        }
        n++;
    }
    while (n > 0)
        close(fd[--n]);
    return e;
}

/* Why an epoll object is refused, or 0. The files `refusal` closed leave
   room for its open file, so it is its own memory that is asked for. */
static int refused_epoll(void)
{
    int ep = epoll_create1(0);
    if (ep < 0)
        return errno;
    close(ep);
    return 0;
}

static int nomem(void)
{
    if (on_pax()) {
        char *v[] = { self, "hello", 0 }, *none[] = { 0 };
        fill(0);
        int a = refusal(0), b = refusal(1);
        execve(self, v, none);
        int c = errno;
        empty();
        say("~nomem: no memory left: open -%s, ", ename(a));
        say("eventfd -%s, execve -%s\n", ename(b), ename(c));
        char t[32];
        a = refusal(0);
        b = refusal(1);
        say("~nomem: given back: open %s, eventfd %s, a program: %s\n", a ? ename(a) : "ok", b ? ename(b) : "ok", started(start(self, 0), t, sizeof t));
    }
    say("nomem: done\n");
    return 0;
}

static int reserve(void)
{
    if (on_pax()) {
        int go[2], up[2], e[2] = { -1, -1 };
        char b;
        pipe(go);
        pipe(up);
        pid_t k = fork();
        if (k == 0) {
            setuid(1000);
            read(go[0], &b, 1);
            e[0] = refusal(0);
            e[1] = refused_epoll();
            write(up[1], e, sizeof e);
            _exit(0);
        }
        fill(5000); /* under 8 MiB, well over what root needs here */
        write(go[1], "g", 1);
        if (readable(up[0], 10000))
            read(up[0], e, sizeof e);
        int r = refusal(0), q = refused_epoll();
        long left = avail_kb();
        empty();
        status_of(k);
        say("~reserve: %s left: user 1000: a file %s, ", left > 2000 && left < 8192 ? "under 8 MiB" : "another amount", e[0] > 0 ? ename(e[0]) : e[0] == 0 ? "ok" : "no answer");
        say("an epoll object %s; ", e[1] > 0 ? ename(e[1]) : e[1] == 0 ? "ok" : "no answer");
        say("root: %s, ", r ? ename(r) : "ok");
        say("%s\n", q ? ename(q) : "ok");
    }
    say("reserve: done\n");
    return 0;
}

/* --- cost, hold and most ------------------------------------------------------------------- */
static uint64_t tsc(void)
{
    unsigned a, d;
    __asm__ volatile("lfence; rdtsc" : "=a"(a), "=d"(d));
    return ((uint64_t)d << 32) | a;
}

/* Cycles in a microsecond, by a sleep of 300 ms on the clock. */
static uint64_t per_us(void)
{
    struct timespec s, e;
    clock_gettime(CLOCK_MONOTONIC, &s);
    uint64_t a = tsc();
    nap(300);
    uint64_t b = tsc();
    clock_gettime(CLOCK_MONOTONIC, &e);
    uint64_t us = (e.tv_sec - s.tv_sec) * 1000000ULL + e.tv_nsec / 1000 - s.tv_nsec / 1000;
    return us ? (b - a) / us : 1;
}

static int by_size(const void *a, const void *b)
{
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : x > y;
}

/* The median of 5 takes of `what`. */
static uint64_t timed(int what)
{
    uint64_t t[5];
    for (int r = 0; r < 5; r++) {
        uint64_t a = tsc();
        if (what == 0)
            for (int i = 0; i < 2000; i++)
                close(open(self, O_RDONLY));
        else if (what == 1)
            for (int i = 0; i < 20; i++)
                start(self, 0);
        else {
            int f = open("/om.t", O_RDWR | O_CREAT, 0644);
            for (int i = 0; i < 2000; i++) {
                flock(f, LOCK_EX);
                flock(f, LOCK_UN);
            }
            close(f);
        }
        t[r] = tsc() - a;
    }
    qsort(t, 5, sizeof t[0], by_size);
    return t[2];
}

static int cost(void)
{
    if (on_pax()) {
        uint64_t a[3], b[3], u = per_us();
        for (int i = 0; i < 3; i++)
            a[i] = timed(i);
        hold(&H, 20, 0, self, HELD);
        for (int i = 0; i < 3; i++)
            b[i] = timed(i);
        let_go(&H);
        unlink("/om.t");
        say("~cost: %d held; hundredths of the time with none: open and close %llu, a program %llu, flock %llu\n", H.held,
            (unsigned long long)(b[0] * 100 / a[0]), (unsigned long long)(b[1] * 100 / a[1]), (unsigned long long)(b[2] * 100 / a[2]));
        say("~cost: with none, ns: open and close %llu, a program %llu, flock %llu\n", (unsigned long long)(a[0] * 1000 / u / 2000),
            (unsigned long long)(a[1] * 1000 / u / 20), (unsigned long long)(a[2] * 1000 / u / 2000));
    }
    say("cost: done\n");
    return 0;
}

#define OTHERS 40
#define TRIES 9
#define AGAIN 5
static int others[OTHERS][2], held, seen, taken;

/* Pipes opened or closed until `n` are open: two open files each. */
static void hold_pipes(int n)
{
    while (held < n && pipe(others[held]) == 0)
        held++;
    while (held > n) {
        held--;
        close(others[held][0]);
        close(others[held][1]);
    }
}

/* The least of nine takes of 50 opens and closes, with `k` pipes open. */
static uint64_t edge_at(int k)
{
    const char *lone = "/etc/pax-run"; /* read at boot; nobody has it open now */
    uint64_t least = ~0ULL;
    hold_pipes(k);
    for (int j = 0; j < TRIES; j++) {
        uint64_t a = tsc();
        for (int i = 0; i < 50; i++) {
            int f = open(lone, O_RDONLY);
            seen += f >= 0;
            taken++;
            close(f);
        }
        a = tsc() - a;
        if (a < least)
            least = a;
    }
    return least;
}

/* The others are pipes and one more opener of this program: a new file's
   inode would keep memory of its own when it is gone. A machine that did
   something else for a moment can make one place slow, and never the same
   place twice: so the slowest is taken again, with as many pipes open as it
   had, until it is within the row's bound or has been slow AGAIN times. */
static int edge(void)
{
    if (on_pax()) {
        uint64_t t[OTHERS + 1], s[OTHERS + 1], u = per_us();
        int slow = 0, again = 0, most = 0, more = open(self, O_RDONLY);
        for (int k = 0; k <= OTHERS; k++)
            t[k] = edge_at(k);
        most = held;
        for (;;) {
            slow = 0;
            for (int k = 0; k <= OTHERS; k++) {
                s[k] = t[k];
                if (t[k] > t[slow])
                    slow = k;
            }
            qsort(s, OTHERS + 1, sizeof s[0], by_size);
            if (2 * t[slow] <= 3 * s[OTHERS / 2] || again == AGAIN)
                break;
            uint64_t b = edge_at(slow);
            again++;
            if (b < t[slow])
                t[slow] = b;
        }
        hold_pipes(0);
        close(more);
        say("~edge: up to %d pipes open, opened %d of %d: ", most, seen, taken);
        say("ns with none %llu, median %llu, ", (unsigned long long)(t[0] * 1000 / u / 50), (unsigned long long)(s[OTHERS / 2] * 1000 / u / 50));
        say("slowest %llu with %d, taken again %d times\n", (unsigned long long)(t[slow] * 1000 / u / 50), slow, again);
    }
    say("edge: done\n");
    return 0;
}

static void one_file(const char *part, int procs, int uid, int each)
{
    uint64_t u = per_us(), t[4];
    mkdir("/om.a", 0755);
    mkdir("/om.b", 0755);
    close(open("/om.a/f", O_WRONLY | O_CREAT, 0644));
    hold(&H, procs, uid, "/om.a/f", each);
    int mine = open("/om.a/f", O_RDONLY);
    t[0] = tsc();
    int r = rename("/om.a/f", "/om.b/g");
    t[1] = tsc();
    int ok = reads(&mine, 1, "/om.b/g");
    t[2] = tsc();
    int d = unlink("/om.b/g");
    t[3] = tsc();
    ok += reads(&mine, 1, "/om.b/g (deleted)");
    int ended = let_go(&H);
    close(mine);
    rmdir("/om.a");
    rmdir("/om.b");
    say("~%s: %d openers in %d processes; renamed %s, removed %s, its link right %d of 2; %d ended 0\n", part, H.held, H.n, r ? "no" : "ok", d ? "no" : "ok", ok, ended);
    say("~%s: us: rename %llu, unlink %llu\n", part, (unsigned long long)((t[1] - t[0]) / u), (unsigned long long)((t[3] - t[2]) / u));
}

/* --- count --------------------------------------------------------------------------------- */
static long number(const char *file, const char *name, int which)
{
    char b[1024], *q = b;
    int f = open(file, O_RDONLY);
    if (f < 0)
        return -1;
    int n = read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    if (*name && !(q = strstr(b, name)))
        return -1;
    q += strlen(name);
    long v = -1;
    for (int i = 0; i <= which; i++)
        v = strtol(q, &q, 10);
    return v;
}

static int count(void)
{
    if (on_pax()) {
        static int fd[100];
        const char *nr = "/proc/sys/fs/file-nr", *rd = "/proc/pax-ready";
        long a = number(nr, "", 0), b = number(rd, "open-files ", 0), c = number(rd, "open-nodes ", 0);
        for (int i = 0; i < 100; i++)
            fd[i] = open(self, O_RDONLY);
        say("~count: a file opened 100 times: file-nr +%ld, open-files +%ld, open-nodes +%ld\n", number(nr, "", 0) - a, number(rd, "open-files ", 0) - b,
            c < 0 ? -1 : number(rd, "open-nodes ", 0) - c);
        for (int i = 0; i < 100; i++)
            close(fd[i]);
        say("~count: closed: +%ld, +%ld, +%ld; the most there can be: %ld\n", number(nr, "", 0) - a, number(rd, "open-files ", 0) - b,
            c < 0 ? -1 : number(rd, "open-nodes ", 0) - c, number(nr, "", 2));
    }
    say("count: done\n");
    return 0;
}

int main(int argc, char **argv)
{
    const char *w = argc > 1 ? argv[1] : "";
    self = argv[0];
    signal(SIGPIPE, SIG_IGN);
    if (!strcmp(w, "hello"))
        return 7;
    if (!strcmp(w, "many"))
        return many();
    if (!strcmp(w, "kinds"))
        return kinds();
    if (!strcmp(w, "exec"))
        return execs();
    if (!strcmp(w, "events"))
        return events();
    if (!strcmp(w, "writer"))
        return writer();
    if (!strcmp(w, "lock"))
        return lock();
    if (!strcmp(w, "names"))
        return names();
    if (!strcmp(w, "stale"))
        return stale();
    if (!strcmp(w, "nomem"))
        return nomem();
    if (!strcmp(w, "reserve"))
        return reserve();
    if (!strcmp(w, "cost"))
        return cost();
    if (!strcmp(w, "edge"))
        return edge();
    if (!strcmp(w, "hold")) {
        if (on_pax())
            one_file("hold", 20, 0, HELD);
        say("hold: done\n");
        return 0;
    }
    if (!strcmp(w, "most")) {
        if (on_pax())
            one_file("most", 511, 1000, 0);
        say("most: done\n");
        return 0;
    }
    if (!strcmp(w, "count"))
        return count();
    say("usage: openmany many|kinds|exec|events|writer|lock|names|stale|nomem|reserve|cost|edge|hold|most|count\n");
    return 2;
}
