/* floor — the last 8 MiB of memory are root's (pax#1103). One word on the
   command line picks the part. In each an ordinary user takes one kind of
   memory until it is refused; how much is left then is read by root.

     mmap     anonymous memory
     brk      the break
     touch    MAP_NORESERVE memory, page by page: SIGSEGV, with a handler
              and without
     cow      a private mapping of a file, written page by page: SIGBUS
     fork     processes
     thread   threads
     pipe     pipes, and bytes in socket pairs
     proc     texts of /proc files held open
     file     bytes in a file; root then writes on
     both     anonymous memory, two processes at once
     root     with less than that left, root takes one of each
     gaveup   memory taken as root, kept and used by a process that has
              given root up; one page more is refused
     vfork    a child that gives root up in its parent's memory; the parent
              is root still
     suid     with less than that left, a user starts a set-user-ID program
              of root's, and cannot start another
     args     with less than that left, a user starts that program with
              16 KiB of arguments, and not with a byte more; root's own
              start, and a user's with memory to spare, take 100,000
     execs    with less than that left, programs that do not start, each
              for another reason, 200 times: what the kernel took for the
              call comes back
     crowd    32 processes doing that at once: what the kernel holds for
              them stays under a bound that is the processors', not theirs
     rootend  root is refused at the end of memory, and a program that runs
              keeps the stack it was promised
     cost     what a first touch, 64 MiB, a fork and a program take

   What it finds is on lines that start with `~`, printed on PAX alone: a
   kernel with another rule for its last memory says only `done`, and takes
   nothing. Every wait has an end. Its files are /fl.*, made and removed by
   it. It begins as root. */
#define _GNU_SOURCE
#include "say.h"
#pragma GCC diagnostic ignored "-Wunused-result"
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>

#define FLOOR 8192L /* KiB */
#define PAGE 4096UL
#define USER 1000
static char *self;
static struct { volatile long n, kb; volatile int err, sig, a, b; char r[6][16]; } *S; /* shared with the children */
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

/* How much is left, in words when it is the floor: at most `step` KiB
   above it (the last thing asked for), and below it only what root's own
   reading of it takes. */
static const char *left(long kb, long step)
{
    static char b[64];
    if (kb >= FLOOR - 256 && kb <= FLOOR + step + 64)
        return "the last 8 MiB left";
    snprintf(b, sizeof b, "%ld KiB left", kb);
    return b;
}

/* --- a child that waits to be told --------------------------------------- */
struct child { pid_t k; int go, up; };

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

/* `f` as an ordinary user, begun with `begin` KiB left: what was left when
   it was refused. */
static long until_refused(void (*f)(void), long begin, int *status)
{
    memset((void *)S, 0, sizeof *S);
    struct child c = start(f, USER);
    fill(begin);
    tell(&c);
    int ok = taken(&c);
    long kb = avail_kb();
    *status = finish(&c);
    empty();
    return ok ? kb : -2;
}

static const char *why(int e, char *b, size_t cap)
{
    if (e == 0)
        snprintf(b, cap, "nothing");
    else
        snprintf(b, cap, "%s", ename(e));
    return b;
}

static void report(const char *part, const char *what, void (*f)(void), long begin, long step)
{
    char b[32];
    int st;
    long kb = until_refused(f, begin, &st);
    say("~%s: %s: refused with %s, %s; ended %d\n", part, what, why(S->err, b, sizeof b), left(kb, step), st);
}

/* --- what is taken --------------------------------------------------------- */
static void take_mmap(void)
{
    for (size_t size = 1UL << 20; size >= PAGE; size /= 2)
        while (map(size, 0))
            S->n++;
    S->err = errno;
}

static void take_brk(void)
{
    for (long size = 1L << 18; size >= (long)PAGE; size /= 2)
        while (sbrk(size) != (void *)-1)
            S->n++;
    S->err = errno;
}

/* One page, and the rest a page at a time once the other process has one too:
   on one processor the first could else take all there is before the second
   has run. */
static void take_pages(void)
{
    if (map(PAGE, 0))
        __atomic_add_fetch(&S->n, 1, __ATOMIC_RELAXED);
    for (long until = now_ms() + patience / 2; S->n < 2 && now_ms() < until;)
        usleep(1000);
    while (map(PAGE, 0))
        ;
    S->err = errno;
}

static sigjmp_buf out;
static void caught(int s)
{
    S->sig = s;
    siglongjmp(out, 1);
}

static void touch(char *p, size_t n, int handled)
{
    if (handled) {
        signal(SIGSEGV, caught);
        signal(SIGBUS, caught);
    }
    if (!handled || sigsetjmp(out, 1) == 0)
        for (size_t i = 0; i < n; i += PAGE) {
            *(volatile char *)(p + i) = 1;
            S->n++;
        }
}

static void take_touch(void)
{
    char *p = map(64UL << 20, MAP_NORESERVE);
    if (p)
        touch(p, 64UL << 20, 1);
}

static void take_touch_plain(void)
{
    char *p = map(64UL << 20, MAP_NORESERVE);
    if (p)
        touch(p, 64UL << 20, 0);
}

#define COW_BYTES (8UL << 20)
static void take_cow(void)
{
    int f = open("/fl.cow", O_RDONLY);
    char *p = mmap(0, COW_BYTES, PROT_READ | PROT_WRITE, MAP_PRIVATE, f, 0);
    if (p != MAP_FAILED)
        touch(p, COW_BYTES, 1);
}

static int hold[2];
static void collect(void)
{
    close(hold[1]);
    while (wait(0) > 0)
        ;
}

static void take_fork(void)
{
    char b;
    pipe(hold);
    after = collect;
    for (;;) {
        pid_t k = fork();
        if (k == 0) {
            close(hold[1]);
            read(hold[0], &b, 1);
            _exit(0);
        }
        if (k < 0)
            break;
        S->n++;
    }
    S->err = errno;
}

static int thread_hold[2];
static void *waits(void *x)
{
    char b;
    read(thread_hold[0], &b, 1);
    return x;
}

/* The threads' own stacks are there before memory is short, so that what is
   refused is the kernel's part of a thread. */
#define THREADS 480
#define STACK 32768UL
static char *stacks;
static void map_stacks(void) { stacks = map(THREADS * STACK, 0); }

static void take_thread(void)
{
    pthread_t t;
    pthread_attr_t a;
    pipe(thread_hold);
    pthread_attr_init(&a);
    int e = 0;
    while (stacks && S->n < THREADS) {
        pthread_attr_setstack(&a, stacks + S->n * STACK, STACK);
        if ((e = pthread_create(&t, &a, waits, 0)))
            break;
        S->n++;
    }
    S->err = e;
}

/* Open files kept, so that a descriptor made later has one to use again and
   it is its own memory that is asked for. */
#define SPARE 800
static int spare[SPARE], spares;
static void keep_spares(void)
{
    while (spares < SPARE && (spare[spares] = open("/dev/null", O_RDONLY)) >= 0)
        spares++;
}

static void use_spares(int n)
{
    while (n-- > 0 && spares > 0)
        close(spare[--spares]);
}

static void take_pipe(void)
{
    int p[2];
    keep_spares();
    do {
        use_spares(2);
        if (pipe(p) < 0) {
            S->err = errno;
            return;
        }
        S->n++;
    } while (spares > 2);
}

static void take_socket(void)
{
    static char b[4096];
    int p[2];
    keep_spares();
    do {
        use_spares(2);
        if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK, 0, p) < 0)
            break;
        S->n++;
        while (write(p[0], b, sizeof b) > 0)
            ;
        if (errno == EAGAIN)
            while (write(p[1], b, sizeof b) > 0)
                ;
        if (errno != EAGAIN)
            break;
    } while (spares > 2);
    S->err = errno;
}

static void take_proc(void)
{
    keep_spares();
    do {
        use_spares(1);
        if (open("/proc/meminfo", O_RDONLY) < 0) {
            S->err = errno;
            return;
        }
        S->n++;
    } while (spares > 1);
}

static int write_file(const char *path, size_t n)
{
    static char b[4096];
    int f = open(path, O_WRONLY | O_CREAT | O_APPEND, 0644), e = 0;
    if (f < 0)
        return errno;
    while (n > 0) {
        ssize_t w = write(f, b, sizeof b);
        if (w <= 0) {
            e = errno;
            break;
        }
        n -= (size_t)w < n ? (size_t)w : n;
    }
    close(f);
    return e;
}

static void take_file(void) { S->err = write_file("/fl.dir/user", 64UL << 20); }

/* --- the parts ------------------------------------------------------------- */
#define BEGIN 12288L
static void part_mmap(void) { report("mmap", "anonymous memory", take_mmap, BEGIN, 4); }
static void part_brk(void) { report("brk", "the break", take_brk, BEGIN, 4); }
static void part_fork(void) { report("fork", "processes", take_fork, 4 * BEGIN, 4096); }
static void part_thread(void)
{
    first = map_stacks;
    report("thread", "threads", take_thread, BEGIN, 128);
}
static void part_proc(void) { report("proc", "/proc texts held open", take_proc, 10240, 64); }

static void part_pipe(void)
{
    report("pipe", "pipes", take_pipe, BEGIN, 128);
    report("pipe", "bytes in socket pairs", take_socket, BEGIN, 128);
}

static void part_touch(void)
{
    int st;
    long kb = until_refused(take_touch, BEGIN, &st);
    say("~touch: with a handler: signal %d, %s; ended %d\n", S->sig, left(kb, 4), st);
    kb = until_refused(take_touch_plain, BEGIN, &st);
    say("~touch: with none: ended by signal %d\n", st - 1000);
}

static void part_cow(void)
{
    int st, e = write_file("/fl.cow", COW_BYTES);
    long kb = until_refused(take_cow, BEGIN, &st);
    unlink("/fl.cow");
    say("~cow: the file: %s; signal %d, %s; ended %d\n", e ? ename(e) : "ok", S->sig, left(kb, 4), st);
}

static void part_file(void)
{
    char b[32];
    mkdir("/fl.dir", 0755);
    chown("/fl.dir", USER, USER);
    memset((void *)S, 0, sizeof *S);
    struct child c = start(take_file, USER);
    fill(BEGIN);
    tell(&c);
    int ok = taken(&c);
    long kb = avail_kb();
    int e = write_file("/fl.root", 65536), st = finish(&c);
    empty();
    unlink("/fl.dir/user");
    unlink("/fl.root");
    rmdir("/fl.dir");
    say("~file: a user is refused with %s, %s; ended %d; ", why(S->err, b, sizeof b), left(ok ? kb : -2, 64), st);
    say("root writes on: %s\n", e ? ename(e) : "ok");
}

static void part_both(void)
{
    char b[32];
    memset((void *)S, 0, sizeof *S);
    struct child c = start(take_pages, USER), d = start(take_pages, USER);
    fill(BEGIN);
    tell(&c);
    tell(&d);
    int ok = taken(&c) && taken(&d);
    long kb = avail_kb();
    int s = finish(&c), t = finish(&d);
    empty();
    say("~both: %ld of 2 took some, refused with %s, %s; ended %d and %d\n", S->n, why(S->err, b, sizeof b), left(ok ? kb : -2, 4), s, t);
}

#define LOW 5000L /* under the floor, and over what root needs here */
static void put(int i, int good) { snprintf(S->r[i], sizeof S->r[i], "%s", good ? "ok" : ename(errno)); }

/* In a child begun before memory is taken: a fork copies what its caller
   has mapped, and the one that took it all could not be copied. */
static void one_of_each(void)
{
    int p[2], f;
    put(0, map(65536, 0) != 0);
    put(1, sbrk(65536) != (void *)-1);
    char *t = map(65536, MAP_NORESERVE);
    signal(SIGSEGV, caught);
    errno = EFAULT;
    if (t && sigsetjmp(out, 1) == 0)
        *(volatile char *)t = 1;
    put(2, t && !S->sig);
    pid_t k = fork();
    if (k == 0)
        _exit(0);
    put(3, k > 0);
    status_of(k);
    put(4, pipe(p) == 0);
    f = open("/proc/meminfo", O_RDONLY);
    put(5, f >= 0);
    S->kb = avail_kb();
}

static void part_root(void)
{
    struct child c = start(one_of_each, 0);
    fill(LOW);
    tell(&c);
    taken(&c);
    int st = finish(&c);
    empty();
    say("~root: %s left: memory %s, the break %s, a first touch %s, ", S->kb > 1000 && S->kb < FLOOR ? "under 8 MiB" : "another amount", S->r[0], S->r[1], S->r[2]);
    say("a process %s, a pipe %s, a /proc text %s; ended %d\n", S->r[3], S->r[4], S->r[5], st);
}

/* `n` bytes of stack used, a page at a time. */
__attribute__((noinline)) static int deep(long n)
{
    volatile char here[4096];
    here[0] = (char)n;
    int below = n > 4096 ? deep(n - 4096) : 0;
    return below + (here[0] == (char)n);
}

static void give_up(void)
{
    char *m = map(1UL << 20, 0);
    S->a = m != 0;
    if (m)
        memset(m, 7, 1UL << 20);
    if (setgid(USER) < 0 || setuid(USER) < 0)
        return;
    int good = m != 0;
    for (size_t i = 0; m && i < 1UL << 20; i += PAGE)
        good &= m[i] == 7;
    S->b = good;
    S->n = deep(512 * 1024);
    S->err = map(PAGE, 0) ? 0 : errno;
}

static void part_gaveup(void)
{
    char b[32];
    memset((void *)S, 0, sizeof *S);
    struct child c = start(give_up, 0);
    fill(LOW);
    tell(&c);
    taken(&c);
    int st = finish(&c);
    empty();
    say("~gaveup: mapped as root %s, then as a user: its bytes %s, its stack %s, ", S->a ? "ok" : "refused", S->b ? "there" : "not there", S->n == 128 ? "ok" : "short");
    say("one page more refused with %s; ended %d\n", why(S->err, b, sizeof b), st);
}

static void part_vfork(void)
{
    char b[32];
    memset((void *)S, 0, sizeof *S);
    fill(LOW);
    pid_t k = vfork();
    if (k == 0) {
        syscall(SYS_setuid, USER);
        S->a = syscall(SYS_mmap, 0, PAGE, PROT_READ, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0) == -1 ? errno : 0;
        _exit(3);
    }
    int st = status_of(k);
    void *m = map(65536, 0);
    int e = m ? 0 : errno;
    if (m)
        munmap(m, 65536);
    empty();
    say("~vfork: the child, a user, is refused with %s and ends %d; ", why(S->a, b, sizeof b), st);
    say("its parent, root: %s\n", e ? ename(e) : "ok");
}

static int copy_self(const char *to, int mode)
{
    static char b[65536];
    ssize_t n;
    int f = open(self, O_RDONLY), g = open(to, O_WRONLY | O_CREAT | O_TRUNC, 0755), good = f >= 0 && g >= 0;
    while (good && (n = read(f, b, sizeof b)) > 0)
        good = write(g, b, n) == n;
    close(f);
    close(g);
    return good && chmod(to, mode) == 0;
}

static void run_it(const char *path)
{
    char *v[] = { (char *)path, "hello", 0 }, *none[] = { 0 };
    execve(path, v, none);
    _exit(100 + (errno < 100 ? errno : 99));
}
static void run_suid(void) { run_it("/fl.suid"); }
static void run_plain(void) { run_it("/fl.plain"); }

static void part_suid(void)
{
    int made = copy_self("/fl.suid", 04755) && copy_self("/fl.plain", 0755);
    struct child c = start(run_suid, USER), d = start(run_plain, USER);
    fill(LOW);
    tell(&c);
    int s = status_of(c.k);
    tell(&d);
    int t = status_of(d.k);
    empty();
    close(c.go);
    close(c.up);
    close(d.go);
    close(d.up);
    unlink("/fl.suid");
    unlink("/fl.plain");
    say("~suid: %s; root's set-user-ID program: %s", made ? "made" : "not made", s == 7 ? "it ran as root" : s == 8 ? "it ran as the user" : "");
    if (s != 7 && s != 8)
        say("%s %d", s > 100 && s < 200 ? ename(s - 100) : "status", s);
    say("; another: %s", t == 8 ? "it ran" : t > 100 && t < 200 ? ename(t - 100) : "");
    if (t != 8 && !(t > 100 && t < 200))
        say("status %d", t);
    say("\n");
}

/* --- the arguments of a start that will run as root ------------------------ */
static char *longer; /* than one argument may be (128 KiB) */
static int bytes; /* of the three arguments, each with its NUL */
static void run_long(void)
{
    char *v[] = { (char *)"/fl.suid", (char *)"hello", longer, 0 }, *none[] = { 0 };
    longer[bytes - 9 - 6 - 1] = 0;
    execve(v[0], v, none);
    _exit(100 + (errno < 100 ? errno : 99));
}

static struct child start_long(int n, int uid)
{
    bytes = n;
    return start(run_long, uid);
}

static const char *how(struct child *c, char *b, size_t cap)
{
    tell(c);
    int s = status_of(c->k);
    close(c->go);
    close(c->up);
    if (s == 7)
        return "it ran as root";
    if (s > 100 && s < 200)
        snprintf(b, cap, "%s", ename(s - 100));
    else
        snprintf(b, cap, "status %d", s);
    return b;
}

static int make_programs(void);
static void remove_programs(void);
/* Memory is taken again before each start: what ends gives its own back, and
   two of them are enough to be over the floor. */
static void part_args(void)
{
    static const struct { int bytes, uid, full; } way[4] = { { 16384, USER, 1 }, { 16385, USER, 1 }, { 100000, 0, 1 }, { 100000, USER, 0 } };
    char b[4][32];
    const char *r[4];
    int made = make_programs(), low = 1;
    for (int i = 0; i < 4; i++) {
        struct child c = start_long(way[i].bytes, way[i].uid);
        if (way[i].full) {
            fill(LOW);
            low &= avail_kb() < FLOOR;
        }
        r[i] = how(&c, b[i], sizeof b[i]);
        empty();
    }
    remove_programs();
    say("~args: %s; %s, a user starts root's program with 16384 bytes of arguments: %s, with 16385: %s; ", made ? "made" : "not made", low ? "under 8 MiB left" : "another amount left", r[0], r[1]);
    say("root starts it with 100000: %s; a user with memory to spare: %s\n", r[2], r[3]);
}

/* Why `path` does not start with this first argument, or 0 (it cannot be: a
   program that starts does not come back). */
static int no_start(const char *path, const char *arg)
{
    char *v[] = { (char *)path, (char *)arg, 0 }, *none[] = { 0 };
    execve(path, v, none);
    return errno;
}

static int each_way(int *e)
{
    int now[5] = { no_start("/fl.plain", "x"), no_start("/fl.suid", (char *)8), no_start("/fl.suid", longer), no_start("/fl.text", "x"), no_start("/fl.none", "x") };
    int same = !e[0] || !memcmp(now, e, sizeof now);
    memcpy(e, now, sizeof now);
    return same;
}

static const char *cannot(int e) { return e == E2BIG ? "E2BIG" : e == ENOEXEC ? "ENOEXEC" : ename(e); }

static int make_programs(void)
{
    longer = map(200000, 0);
    memset(longer, 'x', 199999);
    return copy_self("/fl.suid", 04755) && copy_self("/fl.plain", 0755) && !write_file("/fl.text", 4096) && chmod("/fl.text", 04755) == 0;
}

static void remove_programs(void)
{
    unlink("/fl.suid");
    unlink("/fl.plain");
    unlink("/fl.text");
}

/* Once so that what is kept for the next call is there, then on a word 200
   times more. */
static int rounds_go[2];
static void rounds(void)
{
    static int e[5];
    char b = 0;
    each_way(e);
    S->a = 1;
    read(rounds_go[0], &b, 1);
    for (int i = 0; i < 200; i++)
        S->a &= each_way(e);
    for (int i = 0; i < 5; i++)
        snprintf(S->r[i], sizeof S->r[i], "%s", cannot(e[i]));
}

static void part_execs(void)
{
    char b = 0;
    int made = make_programs();
    memset((void *)S, 0, sizeof *S);
    pipe(rounds_go);
    struct child c = start(rounds, USER);
    fill(LOW);
    tell(&c);
    for (int i = 0; i < 1000 && !S->a; i++)
        usleep(10000);
    usleep(100000);
    long before = avail_kb();
    write(rounds_go[1], &b, 1);
    int ok = taken(&c);
    long after_it = avail_kb();
    int st = finish(&c);
    empty();
    remove_programs();
    say("~execs: %s; 200 rounds %s: an ordinary program %s; one that would run as root: a bad pointer %s, a long string %s, ", made ? "made" : "not made", ok && S->a == 1 ? "alike" : "not alike", S->r[0], S->r[1], S->r[2]);
    say("no program %s; no file %s; ended %d; ", S->r[3], S->r[4], st);
    if (before == after_it && before > 0)
        say("as much memory after\n");
    else
        say("%ld KiB before, %ld after\n", before, after_it);
}

#define CROWD 32
static void many_rounds(void)
{
    static int e[5];
    while (!S->b) {
        each_way(e);
        __atomic_add_fetch(&S->n, 1, __ATOMIC_RELAXED);
    }
}

static void part_crowd(void)
{
    struct child c[CROWD];
    int made = make_programs(), ended = 0;
    long cpus = sysconf(_SC_NPROCESSORS_ONLN);
    memset((void *)S, 0, sizeof *S);
    for (int i = 0; i < CROWD; i++)
        c[i] = start(many_rounds, USER);
    fill(LOW);
    long before = avail_kb(), least = before;
    for (int i = 0; i < CROWD; i++)
        tell(&c[i]);
    for (int i = 0; i < 300; i++) {
        long kb = avail_kb();
        if (kb < least)
            least = kb;
        usleep(5000);
    }
    S->b = 1;
    for (int i = 0; i < CROWD; i++)
        taken(&c[i]);
    long after_it = avail_kb();
    for (int i = 0; i < CROWD; i++)
        ended += finish(&c[i]) == 0;
    empty();
    remove_programs();
    /* a call holds the page of its path, and an open file whose record may
       need a page of records and one that leads to it, twice over: 5 pages.
       One that would run as root holds 4 pages of its arguments too. What is
       kept for the next call is one page of each */
    say("~crowd: %s; %d of %d processes, %s calls: ", made ? "made" : "not made", ended, CROWD, S->n >= 200 ? "enough" : "too few");
    say("%s", least > 0 && before - least <= cpus * 9 * 4 + 8 ? "never more held than the processors' share; " : "too much held; ");
    say("%s\n", after_it >= before - 8 ? "as much memory after" : "less memory after");
    say("~crowd: %ld processors, %ld calls, %ld KiB at the most, %ld KiB after\n", cpus, S->n * 5, before - least, before - after_it);
}

static void use_stack(void) { S->n = deep(512 * 1024); } /* half of it */

static void part_rootend(void)
{
    char b[32];
    memset((void *)S, 0, sizeof *S);
    struct child c = start(use_stack, 0);
    int e = fill(0);
    tell(&c);
    int ok = taken(&c), st = finish(&c);
    empty();
    void *m = map(1UL << 20, 0);
    if (m)
        munmap(m, 1UL << 20);
    say("~rootend: root is refused with %s; a program then uses 512 KiB of its stack: %s, ended %d; ", why(e, b, sizeof b), ok && S->n == 128 ? "ok" : "not so", st);
    say("given back: %s\n", m ? "ok" : "refused");
}

/* --- cost --------------------------------------------------------------------- */
static uint64_t tsc(void)
{
    unsigned a, d;
    __asm__ volatile("lfence; rdtsc" : "=a"(a), "=d"(d));
    return ((uint64_t)d << 32) | a;
}

/* Cycles in a microsecond, by a sleep of 300 ms on the clock. */
static uint64_t per_us(void)
{
    struct timespec s, e, t = { 0, 300000000L };
    clock_gettime(CLOCK_MONOTONIC, &s);
    uint64_t a = tsc();
    nanosleep(&t, 0);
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

/* The median of 9 takes of `what`: 4,096 first touches, 64 MiB mapped and
   given back, 20 forks, 20 programs. */
static uint64_t timed(int what)
{
    uint64_t t[9];
    for (int r = 0; r < 9; r++) {
        char *p = what == 0 ? map(16UL << 20, MAP_NORESERVE) : 0;
        uint64_t a = tsc();
        if (what == 0)
            for (size_t i = 0; i < 16UL << 20; i += PAGE)
                *(volatile char *)(p + i) = 1;
        else if (what == 1)
            munmap(map(64UL << 20, 0), 64UL << 20);
        else
            for (int i = 0; i < 20; i++) {
                pid_t k = fork();
                if (k == 0) {
                    if (what == 3)
                        run_it(self);
                    _exit(0);
                }
                waitpid(k, 0, 0); /* with no sleep in it: this is timed */
            }
        t[r] = tsc() - a;
        if (p)
            munmap(p, 16UL << 20);
    }
    qsort(t, 9, sizeof t[0], by_size);
    return t[4];
}

static void timed_as_user(void)
{
    static const int each[4] = { 4096, 1, 20, 20 };
    uint64_t v[4], u = per_us();
    for (int i = 0; i < 4; i++)
        v[i] = timed(i) * 1000 / u / each[i];
    say("~cost: as a user, ns: a first touch %llu, 64 MiB %llu, ", (unsigned long long)v[0], (unsigned long long)v[1]);
    say("a fork %llu, a program %llu\n", (unsigned long long)v[2], (unsigned long long)v[3]);
}

static void part_cost(void)
{
    struct child c = start(timed_as_user, USER);
    tell(&c);
    taken(&c);
    finish(&c);
}

static const struct { const char *name; void (*run)(void); } parts[] = {
    { "mmap", part_mmap }, { "brk", part_brk }, { "touch", part_touch }, { "cow", part_cow }, { "fork", part_fork }, { "thread", part_thread },
    { "pipe", part_pipe }, { "proc", part_proc }, { "file", part_file }, { "both", part_both }, { "root", part_root }, { "gaveup", part_gaveup },
    { "vfork", part_vfork }, { "suid", part_suid }, { "args", part_args }, { "execs", part_execs }, { "crowd", part_crowd }, { "rootend", part_rootend }, { "cost", part_cost },
};

int main(int argc, char **argv)
{
    const char *w = argc > 1 ? argv[1] : "";
    self = argv[0];
    signal(SIGPIPE, SIG_IGN);
    if (!strcmp(w, "hello"))
        return geteuid() == 0 ? 7 : 8;
    for (size_t i = 0; i < sizeof parts / sizeof parts[0]; i++)
        if (!strcmp(w, parts[i].name)) {
            if (on_pax()) {
                S = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
                memset((void *)S, 0, sizeof *S);
                parts[i].run();
            }
            say("%s: done\n", w);
            return 0;
        }
    say("usage: floor PART\n");
    return 2;
}
