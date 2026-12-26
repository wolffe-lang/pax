/* low.h — what the programs about the last of memory share (floor, room):
   waits that end, memory taken until little is left, and a child that takes
   something when it is told to and keeps it until it may end. After say.h. */
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#pragma GCC diagnostic ignored "-Wunused-function"

#define FLOOR 8192L /* KiB */
#define PAGE 4096UL
static void (*first)(void), (*after)(void); /* what a child does before it is ready, and before it ends */

static int on_pax(void) { return access("/proc/pax-io", F_OK) == 0; }

static int readable(int fd, int ms)
{
    struct pollfd p = { fd, POLLIN, 0 };
    return poll(&p, 1, ms) == 1;
}

/* How long a wait may take, in ms. After one that did not end the others are
   short, so that a part that has failed ends soon, and the next one runs. */
static int patience = 30000;
static int overdue(void)
{
    patience = 100;
    return 0;
}

static long now_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000L + t.tv_nsec / 1000000;
}

/* How `k` ended; 2000 when it did not and was killed. */
static int status_of(pid_t k)
{
    int st;
    long until = now_ms() + patience;
    pid_t got;
    while ((got = waitpid(k, &st, WNOHANG)) == 0 && now_ms() < until)
        usleep(1000);
    if (got == 0) {
        overdue();
        kill(k, SIGKILL);
        waitpid(k, &st, 0);
        return 2000;
    }
    if (got != k)
        return -1;
    return WIFEXITED(st) ? WEXITSTATUS(st) : 1000 + WTERMSIG(st);
}

/* --- how much is left, and taking it ------------------------------------- */
#define CHUNKS 4096
static void *at[CHUNKS];
static size_t len[CHUNKS];
static int chunks;

/* KiB no one has taken or been promised; -1 when it cannot be read. */
static long avail_kb(void)
{
    char b[2048], *q;
    int f = open("/proc/meminfo", O_RDONLY);
    if (f < 0)
        return -1;
    int n = read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    q = strstr(b, "MemAvailable:");
    return q ? atol(q + 13) : -1;
}

static void *map(size_t n, int more)
{
    void *m = mmap(0, n, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | more, -1, 0);
    return m == MAP_FAILED ? 0 : m;
}

/* Memory mapped until `keep` KiB are left (0: until refused); the errno. */
static int fill(long keep)
{
    int e = 0;
    for (size_t size = 64UL << 20; size >= PAGE; size /= 2)
        while (chunks < CHUNKS) {
            if (keep && avail_kb() < keep + (long)(size >> 10) + 64)
                break;
            void *m = map(size, 0);
            if (!m) {
                e = errno;
                break;
            }
            at[chunks] = m;
            len[chunks++] = size;
        }
    return e;
}

static void empty(void)
{
    while (chunks > 0) {
        chunks--;
        munmap(at[chunks], len[chunks]);
    }
}

/* --- a child that waits to be told --------------------------------------- */
struct child { pid_t k; int go, up; };
static int told, says; /* in the child: its ends of the two pipes */

/* A process that waits, runs `f` as user `uid` (0: as it is), says so, and
   keeps what it took until `finish`. A child holds the pipes of those begun
   before it, so none is told by a pipe's end: each word is written. */
static struct child start(void (*f)(void), int uid)
{
    int go[2], up[2];
    char b = 0;
    struct child c;
    pipe(go);
    pipe(up);
    c.k = fork();
    if (c.k == 0) {
        close(go[1]);
        close(up[0]);
        told = go[0];
        says = up[1];
        if (uid && (setgid(uid) < 0 || setuid(uid) < 0))
            _exit(9);
        if (first)
            first();
        write(up[1], &b, 1); /* ready */
        read(go[0], &b, 1);
        f();
        write(up[1], &b, 1); /* taken */
        read(go[0], &b, 1);
        if (after)
            after();
        _exit(0);
    }
    close(go[0]);
    close(up[1]);
    c.go = go[1];
    c.up = up[0];
    if (c.k > 0 && readable(c.up, 10000))
        read(c.up, &b, 1);
    return c;
}

static void tell(struct child *c)
{
    char b = 0;
    write(c->go, &b, 1);
}

/* Whether it has taken what it could (or has ended). */
static int taken(struct child *c)
{
    char b;
    return (readable(c->up, patience) || overdue()) && read(c->up, &b, 1) == 1;
}

static int finish(struct child *c)
{
    tell(c); /* it may end */
    close(c->go);
    int st = status_of(c->k);
    close(c->up);
    return st;
}

static const char *why(int e, char *b, size_t cap)
{
    if (e == 0)
        snprintf(b, cap, "nothing");
    else
        snprintf(b, cap, "%s", ename(e));
    return b;
}
