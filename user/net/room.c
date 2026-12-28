/* room — when no memory is left, root's next request ends the ordinary
   program that holds the most (pax#1111). One word on the command line picks
   the part. In each some programs hold memory, one of root's takes nearly all
   the rest, and another then asks for more than is left. Said: what the asker
   got, and which of the holders were ended.

     mmap     anonymous memory
     brk      the break
     fork     a process, a copy of one with 40 MiB
     exec     a program: started by root, and by a user who starts root's
     touch    MAP_NORESERVE memory, page by page
     cow      a private mapping of a file, written page by page
     kinds    pipes, bytes in socket pairs, texts of /proc files, threads,
              bytes in a file
     left     a program that has ended, and that nobody has waited for
     most     of 100, 300 and 200 MiB
     files    one with a large file mapped, and one that holds more itself
     two      the first is not enough
     threads  a program of 8 threads that wait, each in another call
     vfork    a program whose vfork child is in its memory; and a user's
              child in the memory of a program of root's
     late     the ended program has to wait for its turn on the processor
              before it can go, behind twelve that only compute
     rootsafe only root's programs hold memory
     suid     a set-user-ID program of root's that a user started, and is
              larger than the other
     own      a user starts a program of root's: that user's programs first,
              and another's when there is none, or not enough
     ordinary an ordinary user asks
     greedy   root's own program is the large one
     huge     more than there would be if every program were ended
     stuck    of 100 and 60 MiB, and how long it took
     tell     the line on the ended program's terminal, on no other, and
              nothing to wait for when that terminal takes no more
     time     (by name) how long 900 MiB take to come back

   What it finds is on lines that start with `~`, printed on PAX alone; Linux
   says only `done`, and nothing is taken there. Every wait has an end. Its
   files are /rm.*, made and removed by it. It begins as root. */
#define _GNU_SOURCE
#include "say.h"
#pragma GCC diagnostic ignored "-Wunused-result"
#include "low.h"
#include <pthread.h>
#include <setjmp.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>

#define MIB (1UL << 20)
#define KEEP 2048L /* KiB left when root asks */
static char *self;
static struct { volatile long kb, n, ms; volatile int err, sig, pid, once; char got[32]; } *S; /* shared with the children */

/* --- who holds memory ------------------------------------------------------ */
struct hog { int mib, uid; void (*with)(struct hog *); int tty, st; pid_t pid; const char *is; int ends; };
static struct hog *mine;

/* `mib` of memory, in blocks: 1 when all of it was got. */
static int take(int mib)
{
    for (; mib > 0; mib -= 20) {
        size_t n = (mib < 20 ? mib : 20) * MIB;
        char *m = map(n, 0);
        if (!m)
            return 0;
        m[0] = 1;
    }
    return 1;
}

static void become(int uid)
{
    if (uid && (setgid(uid) < 0 || setuid(uid) < 0))
        _exit(9);
}

static void quits(void) { _exit(5); }

static void be_hog(void)
{
    mine->pid = getpid();
    setsid(); /* the line goes to a terminal of its own, or to none */
    if (mine->tty) {
        int f = open(ptsname(mine->tty), O_RDWR);
        ioctl(f, TIOCSCTTY, 0);
    }
    become(mine->uid);
    if (!take(mine->mib))
        _exit(8);
    if (mine->with)
        mine->with(mine);
}

/* --- one scene ---------------------------------------------------------------- */
static long keep_kb = KEEP;
static void take_rest(void) { fill(keep_kb); }
static void (*asks)(void);
static void ask(void)
{
    asks();
    snprintf(S->got, sizeof S->got, "%s", S->sig ? "a signal" : S->err ? ename(S->err) : "ok");
}

/* `n` programs hold memory, root's takes the rest but for `keep_kb`, then
   `what` is asked by user `uid`, who did `before` while there was enough.
   Root's own asker is begun first: its fork copies this process. */
static int scene(struct hog *h, int n, void (*before)(void), void (*what)(void), int uid)
{
    struct child a, k[4], rest;
    memset((void *)S, 0, sizeof *S);
    asks = what;
    first = before;
    a = start(ask, uid);
    first = 0;
    for (int i = 0; i < n; i++) {
        mine = &h[i];
        after = h[i].ends ? quits : 0;
        k[i] = start(be_hog, 0);
        after = 0;
        h[i].pid = k[i].k;
        tell(&k[i]);
        taken(&k[i]);
    }
    rest = start(take_rest, 0);
    tell(&rest);
    taken(&rest);
    for (int i = 0; i < n; i++)
        if (h[i].ends) { /* told now, and waited for when all is over */
            tell(&k[i]);
            readable(k[i].up, 10000);
            usleep(50000);
        }
    S->kb = avail_kb();
    long t = now_ms();
    tell(&a);
    taken(&a);
    S->ms = now_ms() - t;
    int st = finish(&a);
    for (int i = 0; i < n; i++)
        h[i].st = finish(&k[i]);
    finish(&rest);
    if (!S->got[0]) /* a program was started in its place */
        snprintf(S->got, sizeof S->got, "%s", st == 7 ? "it ran as root" : st == 8 ? "it ran as the user" : st == 0 ? "ok" : st > 100 && st < 200 ? ename(st - 100) : "it did not come back");
    return st;
}

static void fates(const struct hog *h, int n)
{
    for (int i = 0; i < n; i++) {
        const char *sep = i ? ", " : "; ";
        if (h[i].is)
            say("%s%s ", sep, h[i].is);
        else if (h[i].uid)
            say("%s%d MiB of user %d ", sep, h[i].mib, h[i].uid);
        else
            say("%s%d MiB of root ", sep, h[i].mib);
        if (h[i].st == 0 || h[i].st == 1000 + SIGKILL)
            say("%s", h[i].st ? "ended" : "lived");
        else
            say("status %d", h[i].st);
    }
    say("\n");
}

/* What was asked, what was got, who was ended. */
static void told_of(const char *part, const char *what, const struct hog *h, int n)
{
    say("~%s: under %s MiB left, %s: %s", part, S->kb >= 0 && S->kb < FLOOR ? "8" : "many", what, S->got);
    fates(h, n);
}

/* --- what is asked ---------------------------------------------------------------- */
static long rss_kb(void)
{
    char b[4096], *q;
    int f = open("/proc/self/status", O_RDONLY), n = read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    q = strstr(b, "VmRSS:");
    return q ? atol(q + 6) : -1;
}

/* A call that ran twice would leave what the first one took. */
static void grown(long before, long due)
{
    long d = rss_kb() - before;
    S->once = d >= due && d <= due + 256;
}
static const char *once(void) { return S->once ? "once" : "not once"; }

static int ask_mib = 64;
static void ask_mmap(void)
{
    long r = rss_kb();
    S->err = map(ask_mib * MIB, 0) ? 0 : errno;
    if (!S->err)
        grown(r, ask_mib * 1024L);
}

/* 32 MiB: PAX gives a break of 64 at the most, memory or not. */
static void ask_brk(void)
{
    char *a = sbrk(0);
    S->err = sbrk(32 * MIB) == (void *)-1 ? errno : 0;
    S->once = (char *)sbrk(0) - a == (long)(32 * MIB);
}

static void hold_40(void) { take(40); }
static void hold_200(void) { take(200); }
static void hold_300(void) { take(300); }

static void ask_fork(void)
{
    pid_t k = fork();
    if (k == 0)
        _exit(0);
    S->err = k < 0 ? errno : 0;
    int n = 0;
    while (waitpid(-1, 0, 0) > 0)
        n++;
    S->once = n == 1;
}

static void exec_it(const char *path)
{
    char *v[] = { (char *)path, "hello", 0 }, *none[] = { 0 };
    execve(path, v, none);
    _exit(100 + (errno < 100 ? errno : 99));
}
static void ask_exec(void) { exec_it(self); }
static void ask_suid(void) { exec_it("/rm.suid"); }

static sigjmp_buf out;
static void caught(int s)
{
    S->sig = s;
    siglongjmp(out, 1);
}

static char *range;
static void ask_pages(void)
{
    signal(SIGSEGV, caught);
    signal(SIGBUS, caught);
    if (sigsetjmp(out, 1) == 0)
        for (size_t i = 0; i < 16 * MIB; i += PAGE) {
            range[i] = 1;
            S->n++;
        }
    S->once = S->n == 4096;
}
static void map_late(void) { range = map(16 * MIB, MAP_NORESERVE); }
static void map_file(void)
{
    int f = open("/rm.cow", O_RDONLY);
    range = mmap(0, 16 * MIB, PROT_READ | PROT_WRITE, MAP_PRIVATE, f, 0);
    close(f);
}

#define MANY 200
static void ask_pipes(void)
{
    int p[2];
    for (int i = 0; i < MANY && !S->err; i++, S->n++)
        S->err = pipe(p) == 0 ? 0 : errno;
}

static void ask_sockets(void)
{
    static char b[4096];
    int p[2];
    for (int i = 0; i < MANY && !S->err; i++, S->n++) {
        S->err = socketpair(AF_UNIX, SOCK_STREAM, 0, p) == 0 ? 0 : errno;
        if (!S->err && write(p[0], b, sizeof b) != sizeof b)
            S->err = errno ? errno : EIO;
    }
}

static void ask_texts(void)
{
    for (int i = 0; i < MANY && !S->err; i++, S->n++)
        S->err = open("/proc/meminfo", O_RDONLY) >= 0 ? 0 : errno;
}

static void ask_bytes(void)
{
    static char b[16384];
    int f = open("/rm.out", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    for (int i = 0; i < MANY && !S->err; i++, S->n++)
        for (int at = 0, w; at < (int)sizeof b && !S->err; at += w > 0 ? w : 0)
            if ((w = write(f, b + at, sizeof b - at)) <= 0)
                S->err = w ? errno : EIO;
    close(f);
    unlink("/rm.out");
}

static char *stacks;
static int gate[2];
static void map_stacks(void)
{
    stacks = map(MANY * 32768UL, 0);
    pipe(gate);
}
static void *waits(void *x)
{
    char b;
    read(gate[0], &b, 1);
    return x;
}
static void ask_threads(void)
{
    pthread_t t;
    pthread_attr_t a;
    pthread_attr_init(&a);
    for (int i = 0; i < MANY && !S->err; i++, S->n++) {
        pthread_attr_setstack(&a, stacks + i * 32768UL, 32768);
        S->err = pthread_create(&t, &a, waits, 0);
    }
}

/* --- the parts ---------------------------------------------------------------------- */
#define N(h) (int)(sizeof h / sizeof h[0])

static void simple(const char *part, const char *what, void (*before)(void), void (*f)(void))
{
    struct hog h[] = { { .mib = 100, .uid = 1000 } };
    char b[96];
    scene(h, 1, before, f, 0);
    snprintf(b, sizeof b, "root asks for %s, %s", what, once());
    told_of(part, b, h, 1);
}
static void part_mmap(void) { simple("mmap", "64 MiB", 0, ask_mmap); }
static void part_brk(void) { simple("brk", "32 MiB of the break", 0, ask_brk); }
static void part_fork(void) { simple("fork", "a process", hold_40, ask_fork); }
static void part_touch(void) { simple("touch", "16 MiB a page at a time", map_late, ask_pages); }

static int write_file(const char *path, long n)
{
    static char b[65536];
    int f = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644), good = f >= 0;
    for (; good && n > 0; n -= sizeof b)
        good = write(f, b, sizeof b) == sizeof b;
    close(f);
    return good;
}

static void part_cow(void)
{
    int made = write_file("/rm.cow", 16 * MIB);
    simple("cow", made ? "its own copy of 16 MiB of a file" : "a file that could not be made", map_file, ask_pages);
    unlink("/rm.cow");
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

static void part_exec(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000 } };
    int made = copy_self("/rm.suid", 04755);
    keep_kb = 512;
    scene(h, 1, 0, ask_exec, 0);
    told_of("exec", "root starts a program", h, 1);
    scene(h, 1, 0, ask_suid, 1000);
    told_of("exec", made ? "a user starts root's program" : "it could not be made", h, 1);
    unlink("/rm.suid");
}

static void part_kinds(void)
{
    static const struct { const char *what; void (*before)(void), (*f)(void); } kind[] = {
        { "pipes", 0, ask_pipes }, { "socket pairs with bytes in them", 0, ask_sockets }, { "/proc texts held open", 0, ask_texts }, { "threads", map_stacks, ask_threads },
        { "times 16 KiB of a file", 0, ask_bytes },
    };
    keep_kb = 512;
    for (int i = 0; i < N(kind); i++) {
        struct hog h[] = { { .mib = 40, .uid = 1000 } };
        char b[96];
        scene(h, 1, kind[i].before, kind[i].f, 0);
        snprintf(b, sizeof b, "root asks for 200 %s, %s", kind[i].what, S->n == MANY ? "all" : "not all");
        told_of("kinds", b, h, 1);
    }
}

/* Root asks for `mib` with these programs there. */
static void with(const char *part, struct hog *h, int n, int mib)
{
    char b[96];
    ask_mib = mib;
    scene(h, n, 0, ask_mmap, 0);
    snprintf(b, sizeof b, "root asks for %d MiB", mib);
    told_of(part, b, h, n);
}

static void part_left(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000, .is = "100 MiB of a program that had ended:", .ends = 1 }, { .mib = 50, .uid = 1001 } };
    with("left", h, 2, 64);
}

static void part_most(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000 }, { .mib = 300, .uid = 1001 }, { .mib = 200, .uid = 1002 } };
    with("most", h, 3, 64);
}

static void map_big(struct hog *h)
{
    int f = open("/rm.big", O_RDONLY), n = 0;
    char *p = mmap(0, 80 * MIB, PROT_READ, MAP_SHARED, f, 0);
    if (p == MAP_FAILED)
        _exit(7);
    for (size_t i = 0; i < 80 * MIB; i += PAGE)
        n += ((volatile char *)p)[i];
    if (n) /* it holds only zeros */
        _exit(6);
    (void)h;
}

static void part_files(void)
{
    int made = write_file("/rm.big", 80 * MIB);
    struct hog h[] = { { .mib = 8, .uid = 1000, .with = map_big, .is = "8 MiB of user 1000, with 80 of a file," }, { .mib = 40, .uid = 1001 } };
    with(made ? "files" : "files: not made", h, 2, 24);
    unlink("/rm.big");
}

static void part_two(void)
{
    struct hog h[] = { { .mib = 40, .uid = 1000 }, { .mib = 30, .uid = 1001 }, { .mib = 20, .uid = 1002 } };
    with("two", h, 3, 64);
}

static void *sleeps(void *x)
{
    if ((long)x % 2)
        sleep(1000);
    else
        syscall(SYS_futex, &told, 0 /* wait */, told, 0, 0, 0);
    return x;
}
static void eight(struct hog *h)
{
    pthread_t t;
    pthread_attr_t a; /* small stacks: what they take is its memory too */
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, 65536);
    pipe(gate);
    for (long i = 1; i < 8; i++)
        if (pthread_create(&t, &a, i % 3 ? sleeps : waits, (void *)i))
            _exit(7);
    usleep(50000); /* they wait */
    (void)h;
}
static void part_threads(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000, .with = eight }, { .mib = 50, .uid = 1001 } };
    with("threads", h, 2, 64);
}

/* A child in this process's memory, which stays there until it is told. */
static void lends(int uid)
{
    int up[2], go = told;
    char b = 0;
    up[1] = says;
    pid_t k = vfork();
    if (k == 0) {
        S->pid = syscall(SYS_getpid);
        if (uid && syscall(SYS_setuid, uid) != 0)
            _exit(7);
        write(up[1], &b, 1); /* it is there, in its parent's place */
        read(go, &b, 1);
        _exit(0);
    }
    _exit(status_of(k));
}
static void user_lends(struct hog *h) { (void)h; lends(0); }
static void root_lends(struct hog *h) { (void)h; lends(1000); }

static const char *gone(pid_t k)
{
    for (long until = now_ms() + 5000; now_ms() < until; usleep(20000))
        if (kill(k, 0) < 0 && errno == ESRCH)
            return "gone";
    return "there";
}

static void part_vfork(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000, .with = user_lends }, { .mib = 50, .uid = 1001 } };
    with("vfork", h, 2, 64);
    say("~vfork: its child is %s\n", S->pid > 0 ? gone(S->pid) : "not made");
    struct hog r[] = { { .mib = 100, .uid = 0, .with = root_lends } };
    with("vfork", r, 1, 64);
}

/* Twelve children that only compute, until this process is told to end. Each
   ends by itself then: one that was ended before is seen by its status. */
static void computes(struct hog *h)
{
    pid_t k[12];
    char b = 0;
    int st, good = 1;
    (void)h;
    for (int i = 0; i < N(k); i++)
        if ((k[i] = fork()) == 0) {
            while (S->n == 0)
                ;
            _exit(0);
        }
    write(says, &b, 1);
    read(told, &b, 1);
    S->n = 1;
    for (int i = 0; i < N(k); i++)
        good &= k[i] > 0 && waitpid(k[i], &st, 0) == k[i] && st == 0;
    _exit(good ? 0 : 7);
}

static void part_late(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000, .with = user_lends }, { .mib = 1, .uid = 1001, .with = computes, .is = "what computes beside it" } };
    with("late", h, 2, 64);
}

static void part_rootsafe(void)
{
    struct hog h[] = { { .mib = 100, .uid = 0 }, { .mib = 200, .uid = 0 } };
    with("rootsafe", h, 2, 64);
}

/* In the place of a holder, a set-user-ID program that holds as much. */
static void as_root(struct hog *h)
{
    char a[16], b[16];
    snprintf(a, sizeof a, "%d", told);
    snprintf(b, sizeof b, "%d", says);
    char *v[] = { "/rm.suid", "hold", a, b, 0 }, *none[] = { 0 };
    execve(v[0], v, none);
    (void)h;
    _exit(7);
}

static void part_suid(void)
{
    int made = copy_self("/rm.suid", 04755);
    struct hog h[] = { { .mib = 1, .uid = 1000, .with = as_root, .is = "100 MiB of root's program of user 1000" }, { .mib = 50, .uid = 1001 } };
    with(made ? "suid" : "suid: not made", h, 2, 32);
    unlink("/rm.suid");
}

static void ask_64(void)
{
    char *v[] = { "/rm.suid", "ask", 0 }, *none[] = { 0 };
    execve(v[0], v, none);
    _exit(100 + (errno < 100 ? errno : 99));
}

static void owns(struct hog *h, int n)
{
    scene(h, n, 0, ask_64, 1000);
    told_of("own", "user 1000 starts root's program, which asks for 64 MiB", h, n);
}

static void part_own(void)
{
    int made = copy_self("/rm.suid", 04755);
    struct hog first_his[] = { { .mib = 100, .uid = 1000 }, { .mib = 300, .uid = 1001 } };
    struct hog none_his[] = { { .mib = 100, .uid = 1001 }, { .mib = 50, .uid = 1002 } };
    struct hog not_enough[] = { { .mib = 20, .uid = 1000 }, { .mib = 100, .uid = 1001 }, { .mib = 50, .uid = 1002 } };
    if (!made)
        say("~own: not made\n");
    keep_kb = 5000; /* what its start takes is there */
    owns(first_his, 2);
    owns(none_his, 2);
    owns(not_enough, 3);
    unlink("/rm.suid");
}

static void part_ordinary(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000 } };
    ask_mib = 64;
    scene(h, 1, 0, ask_mmap, 1001);
    told_of("ordinary", "user 1001 asks for 64 MiB", h, 1);
}

static void part_greedy(void)
{
    static const struct { int own, his; } way[] = { { 300, 200 }, { 200, 100 }, { 300, 400 } };
    ask_mib = 32;
    for (int i = 0; i < N(way); i++) {
        struct hog h[] = { { .mib = way[i].his, .uid = 1000 } };
        char b[96];
        scene(h, 1, way[i].own == 300 ? hold_300 : hold_200, ask_mmap, 0);
        snprintf(b, sizeof b, "a program of root's that holds %d MiB asks for 32", way[i].own);
        told_of("greedy", b, h, 1);
    }
}

static long total_kb(void)
{
    char b[256], *q;
    int f = open("/proc/meminfo", O_RDONLY), n = read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    q = strstr(b, "MemTotal:");
    return q ? atol(q + 9) : 0;
}

static void part_huge(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000 } };
    ask_mib = total_kb() / 1024 * 10;
    scene(h, 1, 0, ask_mmap, 0);
    told_of("huge", "root asks for ten times what there is", h, 1);
    with("huge", h, 1, 200);
}

static void part_stuck(void)
{
    struct hog h[] = { { .mib = 100, .uid = 1000 }, { .mib = 60, .uid = 1001 } };
    with("stuck", h, 2, 32);
    say("~stuck: root waited %s\n", S->ms < 1500 ? "less than 1.5 s" : S->ms >= 1900 && S->ms < 6000 ? "2 s or a little more" : "another time");
}

/* --- the ended program's terminal ----------------------------------------------- */
static int terminal(void)
{
    int m = posix_openpt(O_RDWR | O_NOCTTY);
    grantpt(m);
    unlockpt(m);
    return m;
}

/* What the terminal shows, its line ends taken off: `it`, nothing, or else. */
static const char *shows(int m, const char *it)
{
    static char b[512];
    int n = 0, r;
    while (n < (int)sizeof b - 1 && readable(m, 300) && (r = read(m, b + n, sizeof b - 1 - n)) > 0)
        n += r;
    b[n] = 0;
    for (char *p = b; *p; p++)
        if (*p == '\r' || *p == '\n')
            *p = ' ';
    char *s = b + strspn(b, " ");
    for (char *e = s + strlen(s); e > s && e[-1] == ' ';)
        *--e = 0;
    close(m);
    return !strcmp(s, it) ? "the line" : *s ? s : "nothing";
}

static void full_tty(struct hog *h)
{
    static char b[4096];
    int f = open("/dev/tty", O_WRONLY | O_NONBLOCK);
    memset(b, '.', sizeof b);
    for (int i = 0; f >= 0 && i < 1000 && write(f, b, sizeof b) > 0; i++)
        ;
    for (int i = 0; f >= 0 && i < 5000 && write(f, b, 1) > 0; i++)
        ;
    if (f < 0)
        _exit(7);
    (void)h;
}

static void part_tell(void)
{
    char line[128];
    struct hog h[] = { { .mib = 100, .uid = 1000, .tty = terminal() }, { .mib = 50, .uid = 1001, .tty = terminal() } };
    with("tell", h, 2, 64);
    snprintf(line, sizeof line, "room (pid %d) was ended: the system's memory ran out and root needed it.", h[0].pid);
    const char *its = shows(h[0].tty, line);
    say("~tell: its terminal shows %s", its);
    say(", the other's %s\n", shows(h[1].tty, line));
    struct hog f[] = { { .mib = 100, .uid = 1000, .tty = terminal(), .with = full_tty } };
    with("tell", f, 1, 64);
    say("~tell: its terminal took no more, and root waited %s\n", S->ms < 1500 ? "for no one" : "too long");
    close(f[0].tty);
}

static void part_time(void)
{
    struct hog h[] = { { .mib = 900, .uid = 1000 } };
    with("time", h, 1, 64);
    say("~time: %ld ms\n", S->ms);
}

static const struct { const char *name; void (*run)(void); } parts[] = {
    { "mmap", part_mmap }, { "brk", part_brk }, { "fork", part_fork }, { "exec", part_exec }, { "touch", part_touch }, { "cow", part_cow },
    { "kinds", part_kinds }, { "left", part_left }, { "most", part_most }, { "files", part_files }, { "two", part_two }, { "threads", part_threads }, { "vfork", part_vfork }, { "late", part_late },
    { "rootsafe", part_rootsafe }, { "suid", part_suid }, { "own", part_own }, { "ordinary", part_ordinary }, { "greedy", part_greedy }, { "huge", part_huge },
    { "stuck", part_stuck }, { "tell", part_tell }, { "time", part_time },
};

int main(int argc, char **argv)
{
    const char *w = argc > 1 ? argv[1] : "";
    self = argv[0];
    signal(SIGPIPE, SIG_IGN);
    if (!strcmp(w, "hello"))
        return geteuid() == 0 ? 7 : 8;
    if (!strcmp(w, "ask"))
        return map(64 * MIB, 0) ? 0 : 100 + errno;
    if (!strcmp(w, "hold") && argc == 4) {
        char b = 0;
        int good = take(100);
        write(atoi(argv[3]), &b, 1);
        read(atoi(argv[2]), &b, 1);
        return good ? 0 : 8;
    }
    for (int i = 0; i < N(parts); i++)
        if (!strcmp(w, parts[i].name)) {
            if (on_pax()) {
                S = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
                parts[i].run();
            }
            say("%s: done\n", w);
            return 0;
        }
    say("usage: room PART\n");
    return 2;
}
