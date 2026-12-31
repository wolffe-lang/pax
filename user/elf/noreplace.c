/* noreplace.c -- renameat2 with RENAME_NOREPLACE, what it answers and what it leaves (tests/mpx6-noreplace). The same
 * binary runs on PAX and on this host's Linux, whose lines are the reference. Every line that starts with `~` is a
 * measurement or PAX's own and is not compared.
 *
 *   noreplace cases DIR OTHER       every case, in a new directory of DIR; OTHER is on another file system
 *   noreplace race DIR N [twostep]  four races of N rounds; with `twostep` the program looks first and renames after,
 *                                   as a program must that has no such call: files are lost, and the rows must see it
 *   noreplace kinds DIR [host]      a taken name on each file system, and two tmpfs mounted under DIR
 *   noreplace cut A B [twostep]     rename on two volumes until the machine is cut off
 *   noreplace cutlook A B           the names on them afterwards
 *   noreplace unread DIR            DIR/bad is a directory whose block cannot be read, DIR/a a file
 *   noreplace ro DIR                DIR is mounted read-only and holds a, b
 *   noreplace cost DIR              what a rename takes, as an ordinary user
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/mount.h>
#include <sys/statvfs.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define NOREPLACE 1
#define USER 1000

static void say(const char *fmt, ...)
{
    char b[1024];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(b, sizeof b, fmt, ap);
    va_end(ap);
    if (n > (int)sizeof b - 1)
        n = sizeof b - 1;
    for (int off = 0, w; off < n && (w = (int)write(1, b + off, (size_t)(n - off))) > 0;)
        off += w;
}

static const char *ename(int e)
{
    static const struct { int e; const char *n; } t[] = {
        { 0, "0" }, { EEXIST, "EEXIST" }, { ENOENT, "ENOENT" }, { EINVAL, "EINVAL" }, { EXDEV, "EXDEV" }, { EBUSY, "EBUSY" }, { EACCES, "EACCES" },
        { EPERM, "EPERM" }, { ENOTDIR, "ENOTDIR" }, { EISDIR, "EISDIR" }, { ENOTEMPTY, "ENOTEMPTY" }, { EROFS, "EROFS" }, { EIO, "EIO" },
        { EFAULT, "EFAULT" }, { ENAMETOOLONG, "ENAMETOOLONG" }, { ENOSYS, "ENOSYS" }, { EBADF, "EBADF" }, { ENOSPC, "ENOSPC" }, { ENOMEM, "ENOMEM" },
    };
    static char other[24];
    for (size_t i = 0; i < sizeof t / sizeof t[0]; i++)
        if (t[i].e == e)
            return t[i].n;
    snprintf(other, sizeof other, "errno %d", e);
    return other;
}

static int re2(int fa, const char *a, int fb, const char *b, unsigned flags)
{
    return syscall(SYS_renameat2, fa, a, fb, b, flags) == 0 ? 0 : errno;
}

static void put(const char *name, const char *text)
{
    int f = open(name, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (f < 0 || write(f, text, strlen(text)) != (ssize_t)strlen(text))
        say("noreplace: %s could not be made: %s\n", name, ename(errno));
    if (f >= 0)
        close(f);
}

static const char *get(const char *name, char *b, size_t n)
{
    int f = open(name, O_RDONLY | O_NOFOLLOW);
    ssize_t k = f < 0 ? -1 : read(f, b, n - 1);
    if (f >= 0)
        close(f);
    b[k > 0 ? k : 0] = 0;
    return b;
}

/* What a name leads to, not followed: its kind, its bytes or its target, its links. */
static const char *what(const char *name, char *b, size_t n)
{
    struct stat s;
    char t[64];
    if (lstat(name, &s) != 0)
        snprintf(b, n, "%s", errno == ENOENT ? "none" : ename(errno));
    else if (S_ISLNK(s.st_mode)) {
        ssize_t k = readlink(name, t, sizeof t - 1);
        t[k > 0 ? k : 0] = 0;
        snprintf(b, n, "a link to %s", t);
    } else if (S_ISDIR(s.st_mode))
        snprintf(b, n, "a directory");
    else
        snprintf(b, n, "a file '%s' links %d", get(name, t, sizeof t), (int)s.st_nlink);
    return b;
}

/* Everything a refused call must leave as it was. */
struct seen { int there; ino_t ino; dev_t dev; mode_t mode; nlink_t nlink; off_t size; struct timespec m, c; };
static struct seen look(const char *name)
{
    struct stat s;
    struct seen r;
    memset(&r, 0, sizeof r);
    if (lstat(name, &s) == 0) {
        r.there = 1, r.ino = s.st_ino, r.dev = s.st_dev, r.mode = s.st_mode, r.nlink = s.st_nlink, r.size = s.st_size;
        r.m = s.st_mtim, r.c = s.st_ctim;
    }
    return r;
}

static int alike(const struct seen *a, const struct seen *b)
{
    return a->there == b->there && a->ino == b->ino && a->dev == b->dev && a->mode == b->mode && a->nlink == b->nlink && a->size == b->size &&
        a->m.tv_sec == b->m.tv_sec && a->m.tv_nsec == b->m.tv_nsec && a->c.tv_sec == b->c.tv_sec && a->c.tv_nsec == b->c.tv_nsec;
}

static void nap(void)
{
    struct timespec t = { 0, 25000000 }; /* past PAX's tick: a time that was touched shows */
    nanosleep(&t, 0);
}

static const char *around[] = { ".", "e", "full", "d", "g", "f" }; /* what is looked at beside the two names */
#define AROUND (sizeof around / sizeof around[0])

static void tell(const char *row, const char *old, const char *new, int e, const struct seen *was)
{
    char a[160], b[160];
    int same = 1;
    struct seen now[AROUND + 2];
    for (size_t i = 0; i < AROUND; i++)
        now[i] = look(around[i]);
    now[AROUND] = look(old), now[AROUND + 1] = look(new);
    for (size_t i = 0; i < AROUND + 2; i++)
        same &= alike(&now[i], &was[i]);
    say("%s: %s; the old name: %s; the new: %s%s\n", row, ename(e), what(old, a, sizeof a), what(new, b, sizeof b),
        e == 0 ? "" : same ? "; nothing changed" : "; SOMETHING CHANGED");
}

static int one(const char *row, const char *old, const char *new, unsigned flags)
{
    struct seen was[AROUND + 2];
    memset(was, 0, sizeof was);
    for (size_t i = 0; i < AROUND; i++)
        was[i] = look(around[i]);
    was[AROUND] = look(old), was[AROUND + 1] = look(new);
    nap();
    int e = re2(AT_FDCWD, old, AT_FDCWD, new, flags);
    tell(row, old, new, e, was);
    return e;
}

static int end_of(pid_t k, int seconds)
{
    int st;
    pid_t got;
    for (int i = 0; (got = waitpid(k, &st, WNOHANG)) == 0; i++) {
        if (i > seconds * 100) {
            kill(k, SIGKILL);
            waitpid(k, &st, 0);
            return 2000;
        }
        usleep(10000);
    }
    return got != k ? -1 : WIFEXITED(st) ? WEXITSTATUS(st) : 1000 + WTERMSIG(st);
}

/* f, g: files; h: g's other name; d: a directory with x and s/y; e: an empty one; full: one with an entry; l: a link to
   f; gone: a link to nothing. */
static void lay(void)
{
    put("f", "old");
    put("g", "kept");
    link("g", "h");
    mkdir("d", 0755);
    put("d/x", "x");
    mkdir("d/s", 0755);
    put("d/s/y", "y");
    mkdir("e", 0755);
    mkdir("full", 0755);
    put("full/z", "z");
    symlink("f", "l");
    symlink("nothing", "gone");
}

/* Everything in the working directory goes, whatever a wrong answer has left there. */
static void wipe(const char *dir, int depth)
{
    char p[512];
    DIR *d = opendir(dir);
    struct dirent *e;
    struct stat s;
    if (!d)
        return;
    while ((e = readdir(d)) != 0) {
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..") || snprintf(p, sizeof p, "%s/%s", dir, e->d_name) >= (int)sizeof p)
            continue;
        if (lstat(p, &s) == 0 && S_ISDIR(s.st_mode)) {
            if (depth < 8)
                wipe(p, depth + 1);
            rmdir(p);
        } else
            unlink(p);
    }
    closedir(d);
}

static void lay(void);
static void again(void)
{
    wipe(".", 0), wipe(".", 0); /* twice: a directory read while it shrinks may pass a name by */
    lay();
}

/* A case with its files laid afresh, so that a wrong answer before it does not make it wrong too. */
static void anew(const char *row, const char *old, const char *new, unsigned flags);

static void as_user(void (*run)(void))
{
    pid_t k = fork();
    if (k == 0) {
        if (syscall(SYS_setgroups, 0, 0) != 0 || syscall(SYS_setresgid, USER, USER, USER) != 0 || syscall(SYS_setresuid, USER, USER, USER) != 0)
            _exit(9);
        run();
        _exit(0);
    }
    int e = end_of(k, 60);
    if (e != 0)
        say("perm: the user's part ended %d\n", e);
}

static void anew(const char *row, const char *old, const char *new, unsigned flags)
{
    again();
    one(row, old, new, flags);
}

static void perm(void)
{
    one("perm, a directory he may not write, a free name", "p/f", "p/n", NOREPLACE);
    one("perm, there, a name that is taken", "p/f", "p/g", NOREPLACE);
    one("perm, from there to his own, a free name", "p/f", "mine/n", NOREPLACE);
    one("perm, from his own to there, a free name", "mine/u", "p/n", NOREPLACE);
    one("perm, from his own to there, a taken one", "mine/u", "p/g", NOREPLACE);
    one("perm, a directory he may not search", "mine/u", "shut/n", NOREPLACE);
    one("perm, there, a taken name", "mine/u", "shut/g", NOREPLACE);
    one("perm, sticky, root's file to a free name", "t/r", "t/n", NOREPLACE);
    one("perm, sticky, his own onto root's", "t/u", "t/r", NOREPLACE);
    one("perm, sticky, his own to a free name", "t/u", "t/n", NOREPLACE);
}

static void cases(const char *dir, const char *other)
{
    char a[160], far[256], long_name[300];
    if (chdir(dir) != 0 || (mkdir("nr", 0755) != 0 && errno != EEXIST) || chdir("nr") != 0) {
        say("cases: %s: %s\n", dir, ename(errno));
        return;
    }
    umask(0);
    /* a free name */
    again();
    one("free, a file", "f", "n", NOREPLACE);
    one("free, into another directory", "n", "e/f", NOREPLACE);
    one("free, a link, not followed", "l", "e/l", NOREPLACE);
    one("free, a directory with what is in it", "d", "e/d", NOREPLACE);
    say("free: its file is '%s', its subdirectory's '%s'\n", get("e/d/x", a, sizeof a), get("e/d/s/y", far, sizeof far));
    /* a name that is taken */
    anew("taken, a file onto a file", "f", "g", NOREPLACE);
    anew("taken, into another directory", "f", "full/z", NOREPLACE);
    anew("taken, a directory onto an empty one", "d", "e", NOREPLACE);
    anew("taken, a directory onto one with an entry", "d", "full", NOREPLACE);
    anew("taken, a file onto a directory", "f", "e", NOREPLACE);
    anew("taken, a directory onto a file", "d", "f", NOREPLACE);
    anew("taken, a file onto a link", "g", "l", NOREPLACE);
    anew("taken, a file onto a link to nothing", "f", "gone", NOREPLACE);
    anew("taken, a link onto a file", "l", "g", NOREPLACE);
    anew("same, one name", "f", "f", NOREPLACE);
    anew("same, two names of one file", "g", "h", NOREPLACE);
    anew("same, a directory", "d", "d", NOREPLACE);
    /* nothing to move, or nowhere */
    anew("missing, to a free name", "no", "n", NOREPLACE);
    anew("missing, to a taken one", "no", "g", NOREPLACE);
    anew("nowhere, the directory is not there", "f", "no/n", NOREPLACE);
    anew("nowhere, a file on the way", "f", "g/n", NOREPLACE);
    anew("into itself, a free name", "d", "d/n", NOREPLACE);
    anew("into itself, below, a free name", "d", "d/s/n", NOREPLACE);
    anew("into itself, a taken name", "d", "d/s", NOREPLACE);
    /* the last component */
    anew("dots, onto .", "f", "e/.", NOREPLACE);
    anew("dots, onto ..", "f", "e/..", NOREPLACE);
    again();
    struct stat here, top;
    stat(".", &here), stat("/", &top);
    const char *whose = here.st_dev == top.st_dev ? "of this file system" : "of another"; /* what is asked of `/` depends on it */
    int r0 = re2(AT_FDCWD, "f", AT_FDCWD, "/", NOREPLACE), r00 = re2(AT_FDCWD, "f", AT_FDCWD, "/", 0);
    say("dots, onto /, %s: %s, without the flag %s; the old name: %s\n", whose, ename(r0), ename(r00), what("f", a, sizeof a));
    anew("dots, . to a free name", "d/.", "n", NOREPLACE);
    anew("slash, a file to a free name", "f", "n/", NOREPLACE);
    anew("slash, a file onto a file", "f", "g/", NOREPLACE);
    anew("slash, a file onto a link", "f", "l/", NOREPLACE);
    anew("slash, a directory onto a directory", "d", "e/", NOREPLACE);
    anew("slash, a directory to a free name", "d", "new/", NOREPLACE);
    /* another file system */
    again();
    snprintf(far, sizeof far, "%s/nr-far", other);
    unlink(far);
    say("cross, a free name: %s\n", ename(re2(AT_FDCWD, "f", AT_FDCWD, far, NOREPLACE)));
    put(far, "far");
    int x = re2(AT_FDCWD, "f", AT_FDCWD, far, NOREPLACE);
    say("cross, a taken one: %s, its bytes '%s'\n", ename(x), get(far, a, sizeof a));
    snprintf(far, sizeof far, "%s/nr-far/", other);
    say("slash, onto a file of another file system: %s\n", ename(re2(AT_FDCWD, "f", AT_FDCWD, far, NOREPLACE)));
    char dir2[200];
    snprintf(dir2, sizeof dir2, "%s/nr-dir", other);
    mkdir(dir2, 0755);
    for (int k = 0; k < 2; k++) {
        snprintf(far, sizeof far, "%s/%s", dir2, k ? ".." : ".");
        int with = re2(AT_FDCWD, "f", AT_FDCWD, far, NOREPLACE), without = re2(AT_FDCWD, "f", AT_FDCWD, far, 0);
        say("cross, onto %s: %s, without the flag %s\n", k ? ".." : ".", ename(with), ename(without));
    }
    rmdir(dir2);
    int up = re2(AT_FDCWD, "f", AT_FDCWD, "/proc/..", NOREPLACE), up0 = re2(AT_FDCWD, "f", AT_FDCWD, "/proc/..", 0);
    say("~cross, onto /proc/.., the root of a mount and up: %s, without the flag %s\n", ename(up), ename(up0));
    snprintf(far, sizeof far, "%s/nr-far", other);
    unlink(far);
    /* what is asked */
    anew("flags, 1 and 2", "f", "n", 3);
    anew("flags, 8", "f", "n", 8);
    anew("flags, 1 and 0x80000000", "f", "n", 0x80000001u);
    again();
    memset(long_name, 'a', 256);
    long_name[256] = 0;
    say("a name of 256 bytes: %s\n", ename(re2(AT_FDCWD, "f", AT_FDCWD, long_name, NOREPLACE)));
    say("a bad pointer: %s\n", ename(re2(AT_FDCWD, "f", AT_FDCWD, (const char *)8, NOREPLACE)));
    again();
    int fe = open("e", O_RDONLY | O_DIRECTORY), fu = open("full", O_RDONLY | O_DIRECTORY);
    int r1 = re2(fu, "z", fe, "z", NOREPLACE), r2 = re2(AT_FDCWD, "f", fe, "z", NOREPLACE), r3 = re2(fe, "z", fu, "z", NOREPLACE), r4 = re2(99, "z", fu, "n", NOREPLACE);
    say("by descriptors: to a free name %s, onto a taken one %s, back %s, a bad one %s\n", ename(r1), ename(r2), ename(r3), ename(r4));
    close(fe), close(fu);
    /* the same names without the flag: nothing of it has changed */
    again();
    r1 = re2(AT_FDCWD, "f", AT_FDCWD, "g", 0);
    r2 = re2(AT_FDCWD, "d", AT_FDCWD, "e", 0);
    r3 = re2(AT_FDCWD, "e", AT_FDCWD, "full", 0);
    say("without it: a file onto a file %s, a directory onto an empty one %s, onto one with an entry %s\n", ename(r1), ename(r2), ename(r3));
    say("without it: g is %s\n", what("g", a, sizeof a));
    /* a user */
    again();
    mkdir("p", 0755), put("p/f", "pf"), put("p/g", "pg");
    mkdir("shut", 0700), put("shut/g", "sg");
    mkdir("mine", 0755), put("mine/u", "u"), chown("mine", USER, USER), chown("mine/u", USER, USER);
    mkdir("t", 0777), chmod("t", 01777), put("t/r", "r"), put("t/u", "tu"), chown("t/u", USER, USER);
    chmod("p", 0755), chmod("shut", 0700), chmod("mine", 0755);
    as_user(perm);
    /* the flags PAX refuses by name and Linux does */
    again();
    say("~exchange: %s\n", ename(re2(AT_FDCWD, "f", AT_FDCWD, "g", 2)));
    wipe(".", 0), wipe(".", 0);
    chdir("..");
    say("the directory is empty at the end: %s\n", rmdir("nr") == 0 ? "yes" : ename(errno));
}

/* --- the races ---------------------------------------------------------------- */
#define MOST 4
struct shared {
    volatile unsigned arrived, turn, over;
    volatile int ans[MOST];
    volatile uint64_t from[MOST], to[MOST];
    volatile long placed, kept, removed, odd;
};
static struct shared *S;
static int racers, twostep;

static uint64_t tsc(void)
{
    unsigned a, d;
    __asm__ volatile("lfence; rdtsc" : "=a"(a), "=d"(d));
    return ((uint64_t)d << 32) | a;
}

/* All of them, and then all go on: spun for, so that they start together; one that waits long gives the processor up. */
static void meet(void)
{
    unsigned t = __atomic_load_n(&S->turn, __ATOMIC_ACQUIRE);
    if (__atomic_add_fetch(&S->arrived, 1, __ATOMIC_ACQ_REL) == (unsigned)racers) {
        __atomic_store_n(&S->arrived, 0, __ATOMIC_RELAXED);
        __atomic_store_n(&S->turn, t + 1, __ATOMIC_RELEASE);
        return;
    }
    for (unsigned k = 0; __atomic_load_n(&S->turn, __ATOMIC_ACQUIRE) == t; k++) {
        __asm__ volatile("pause");
        if (k > 20000)
            sched_yield();
    }
}

static int gently(const char *a, const char *b)
{
    struct stat s;
    if (!twostep)
        return re2(AT_FDCWD, a, AT_FDCWD, b, NOREPLACE);
    if (lstat(b, &s) == 0)
        return EEXIST;
    for (uint64_t t = tsc(); tsc() - t < 60000;) /* some 20 us, as any program's next step may take */
        __asm__ volatile("pause");
    return rename(a, b) == 0 ? 0 : errno;
}

static void timed(int me, int (*f)(const char *, const char *), const char *a, const char *b)
{
    S->from[me] = tsc();
    S->ans[me] = f(a, b);
    S->to[me] = tsc();
}

static int together(void)
{
    for (int i = 0; i < racers; i++)
        for (int j = i + 1; j < racers; j++)
            if (S->from[i] < S->to[j] && S->from[j] < S->to[i])
                return 1;
    return 0;
}

/* Runs `f(me, rounds)` in n processes and waits; whether each ended with 0. */
static int run_all(int n, void (*f)(int, int), int rounds)
{
    pid_t k[MOST];
    int ok = 1;
    memset(S, 0, sizeof *S);
    racers = n;
    for (int i = 0; i < n; i++)
        if ((k[i] = fork()) == 0) {
            f(i, rounds);
            _exit(0);
        }
    for (int i = 0; i < n; i++)
        ok &= k[i] > 0 && end_of(k[i], 300) == 0;
    if (!ok)
        say("race: a program did not end as it should\n");
    return ok;
}

static int plainly(const char *a, const char *b) { return rename(a, b) == 0 ? 0 : errno; }

/* Four, each with its own file in its own directory, to one free name. */
static void four(int me, int rounds)
{
    static const char *own[MOST] = { "r0/f", "r1/f", "r2/f", "r3/f" }, *text[MOST] = { "0", "1", "2", "3" };
    long zero = 0, exist = 0, other = 0, bytes = 0, lost = 0, one_only = 0, raced = 0;
    char b[16];
    put(own[me], text[me]);
    for (int r = 0; r < rounds; r++) {
        meet();
        timed(me, gently, own[me], "T/n");
        meet();
        if (me == 0) {
            int here[MOST] = { 0 }, won = -1, z = 0;
            for (int i = 0; i < MOST; i++) {
                z += S->ans[i] == 0, won = S->ans[i] == 0 ? i : won;
                exist += S->ans[i] == EEXIST;
                other += S->ans[i] != 0 && S->ans[i] != EEXIST;
                here[i] = strcmp(get(own[i], b, sizeof b), text[i]) == 0;
            }
            zero += z, one_only += z == 1, raced += together();
            int n = get("T/n", b, sizeof b)[0] - '0';
            bytes += z == 1 && n == won;
            if (n >= 0 && n < MOST)
                here[n] = 1, rename("T/n", own[n]);
            for (int i = 0; i < MOST; i++)
                if (!here[i])
                    lost++, put(own[i], text[i]);
        }
        meet();
    }
    if (me == 0) {
        say("race, four to one free name: %d rounds; answered 0 %ld, EEXIST %ld, else %ld; one alone each round: %s; the winner's bytes %ld times; files lost %ld\n", rounds,
            zero, exist, other, one_only == rounds ? "yes" : "NO", bytes, lost);
        say("~raced, four: %ld of %d\n", raced, rounds);
    }
    unlink(own[me]);
}

/* One renames, another makes the same name: a file, a directory, a second name of a file, a link, in turn. */
static int make(const char *turn, const char *b)
{
    int k = turn[0] - '0', f;
    if (k == 0)
        return (f = open(b, O_CREAT | O_EXCL | O_WRONLY, 0644)) >= 0 ? close(f), 0 : errno;
    return (k == 1 ? mkdir(b, 0755) : k == 2 ? link("r1/two", b) : symlink("made", b)) == 0 ? 0 : errno;
}

static void against_make(int me, int rounds)
{
    static const char *turns[4] = { "0", "1", "2", "3" };
    static const char *is[4] = { "a file '' links 1", "a directory", "a file 'two' links 2", "a link to made" };
    long one_only = 0, right = 0, kept = 0, raced = 0;
    char b[160];
    if (me == 0)
        put("r0/f", "0"), put("r1/two", "two");
    for (int r = 0; r < rounds; r++) {
        meet();
        if (me == 0)
            timed(0, gently, "r0/f", "T/n");
        else
            timed(1, make, turns[r % 4], "T/n");
        meet();
        if (me == 0) {
            int a0 = S->ans[0], a1 = S->ans[1], mine = a0 == 0 && a1 == EEXIST, its = a1 == 0 && a0 == EEXIST;
            one_only += mine || its, raced += together();
            what("T/n", b, sizeof b);
            right += (mine && !strcmp(b, "a file '0' links 1")) || (its && !strcmp(b, is[r % 4]));
            int home = strcmp(get("r0/f", b, sizeof b), "0") == 0;
            kept += mine ? !home : home;
            if (a0 == 0)
                rename("T/n", "r0/f");
            else if (unlink("T/n") != 0)
                rmdir("T/n");
            if (strcmp(get("r0/f", b, sizeof b), "0"))
                unlink("T/n"), rmdir("T/n"), put("r0/f", "0");
        }
        meet();
    }
    if (me == 0) {
        say("race, against a new name: %d rounds; one of the two and the other EEXIST %ld times; the name is the winner's %ld times; the file where its answer says %ld times\n",
            rounds, one_only, right, kept);
        say("~raced, against a new name: %ld of %d\n", raced, rounds);
        unlink("r0/f"), unlink("r1/two");
    }
}

/* One with the flag, one without. */
static void against_plain(int me, int rounds)
{
    static const char *own[2] = { "r0/f", "r1/f" }, *text[2] = { "0", "1" };
    long plain = 0, its = 0, kept = 0, raced = 0;
    char b[16];
    put(own[me], text[me]);
    for (int r = 0; r < rounds; r++) {
        meet();
        timed(me, me ? plainly : gently, own[me], "T/n");
        meet();
        if (me == 0) {
            plain += S->ans[1] == 0, raced += together();
            its += strcmp(get("T/n", b, sizeof b), "1") == 0;
            int home = strcmp(get("r0/f", b, sizeof b), "0") == 0;
            kept += (S->ans[0] == EEXIST && home) || (S->ans[0] == 0 && !home);
            unlink("T/n");
            put("r0/f", "0"), put("r1/f", "1");
        }
        meet();
    }
    if (me == 0) {
        say("race, against a plain rename: %d rounds; the plain one 0 %ld times and its bytes at the end %ld times; the other's file where its answer says %ld times\n", rounds,
            plain, its, kept);
        say("~raced, against a plain rename: %ld of %d\n", raced, rounds);
    }
    unlink(own[me]);
}

/* One makes and places, the other removes: nothing is lost and nothing is there twice. */
static void against_unlink(int me, int rounds)
{
    if (me == 0) {
        long placed = 0, kept = 0, odd = 0;
        meet();
        for (int r = 0; r < rounds; r++) {
            put("r0/f", "0");
            int e = gently("r0/f", "T/n");
            if (e == 0)
                placed++;
            else if (e == EEXIST && unlink("r0/f") == 0)
                kept++;
            else
                odd++;
        }
        S->placed = placed, S->kept = kept, S->odd = odd;
        __atomic_store_n(&S->over, 1, __ATOMIC_RELEASE);
        meet();
        struct stat s;
        long left = lstat("T/n", &s) == 0;
        say("race, against a removal: %d files made; placed or kept %ld, else %ld; each one placed was removed or is left: %s\n", rounds, S->placed + S->kept, S->odd,
            S->placed == S->removed + left ? "yes" : "NO");
        say("~raced, against a removal: %ld kept, %ld removed\n", S->kept, S->removed);
        unlink("T/n");
        return;
    }
    long n = 0;
    meet();
    while (!__atomic_load_n(&S->over, __ATOMIC_ACQUIRE))
        if (unlink("T/n") == 0)
            n++;
        else
            sched_yield();
    S->removed = n;
    meet();
}

static void race(const char *dir, int rounds)
{
    static const char *dirs[] = { "r0", "r1", "r2", "r3", "T" };
    S = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (S == MAP_FAILED || chdir(dir) != 0 || (mkdir("race", 0755) != 0 && errno != EEXIST) || chdir("race") != 0) {
        say("race: %s: %s\n", dir, ename(errno));
        return;
    }
    for (int i = 0; i < 5; i++)
        mkdir(dirs[i], 0755);
    run_all(4, four, rounds);
    run_all(2, against_make, rounds);
    run_all(2, against_plain, rounds);
    run_all(2, against_unlink, rounds);
    int e = 0;
    for (int i = 0; i < 5; i++)
        e |= rmdir(dirs[i]) != 0;
    chdir("..");
    say("race: nothing is left: %s\n", !e && rmdir("race") == 0 ? "yes" : "NO");
}

/* --- each file system, a name that is taken and a name of another ------------------ */
/* Nothing here can change a system it runs on: every call asks not to replace, and between names that are there but
   for the ones in the tmpfs it mounts itself. With `host`, a file system mounted read-only here is passed by name: its
   answer would be EROFS. */
static void kind(const char *label, const char *in, const char *old, const char *new, int host)
{
    struct statvfs v;
    if (host && statvfs(in, &v) == 0 && (v.f_flag & ST_RDONLY))
        say("kind, %s: read-only here\n", label);
    else
        say("kind, %s: %s\n", label, ename(re2(AT_FDCWD, old, AT_FDCWD, new, NOREPLACE)));
}

static void kinds(const char *dir, int host)
{
    char b[160];
    kind("devtmpfs", "/dev", "/dev/stdin", "/dev/stdout", host);
    kind("devtmpfs, one name", "/dev", "/dev/stdin", "/dev/stdin", host);
    kind("devpts", "/dev/pts", "/dev/pts/ptmx", "/dev/pts/ptmx", host);
    kind("proc", "/proc", "/proc/meminfo", "/proc/self", host);
    kind("sysfs", "/sys", "/sys/class", "/sys/block", host);
    say("kind, between two of them: %s\n", ename(re2(AT_FDCWD, "/dev/stdin", AT_FDCWD, "/proc/meminfo", NOREPLACE)));
    if (chdir(dir) != 0 || (mkdir("kinds", 0755) != 0 && errno != EEXIST) || chdir("kinds") != 0 || mkdir("a", 0755) != 0 || mkdir("b", 0755) != 0) {
        say("kinds: %s: %s\n", dir, ename(errno));
        return;
    }
    if (mount("none", "a", "tmpfs", 0, 0) != 0 || mount("none", "b", "tmpfs", 0, 0) != 0)
        say("kind, tmpfs: cannot mount here\n");
    else {
        put("a/f", "one");
        put("a/g", "two");
        put("b/g", "three");
        put("out", "four");
        say("kind, tmpfs, a name that is taken: %s\n", ename(re2(AT_FDCWD, "a/f", AT_FDCWD, "a/g", NOREPLACE)));
        say("kind, tmpfs, a free name: %s\n", ename(re2(AT_FDCWD, "a/f", AT_FDCWD, "a/n", NOREPLACE)));
        say("kind, tmpfs, from it: %s\n", ename(re2(AT_FDCWD, "a/n", AT_FDCWD, "n", NOREPLACE)));
        say("kind, tmpfs, into it: %s\n", ename(re2(AT_FDCWD, "out", AT_FDCWD, "a/n2", NOREPLACE)));
        say("kind, tmpfs, to another tmpfs: %s\n", ename(re2(AT_FDCWD, "a/n", AT_FDCWD, "b/n", NOREPLACE)));
        say("kind, tmpfs, onto the . of one: %s\n", ename(re2(AT_FDCWD, "out", AT_FDCWD, "a/.", NOREPLACE)));
        char c[160], d[160];
        say("kind, tmpfs, what is left: '%s' '%s' '%s'\n", get("a/n", b, sizeof b), get("a/g", c, sizeof c), get("out", d, sizeof d));
        unlink("a/n"), unlink("a/f"), unlink("a/g"), unlink("b/g"), unlink("b/n"), unlink("a/n2"), unlink("out"), unlink("n");
    }
    umount("a"), umount("b");
    rmdir("a"), rmdir("b");
    chdir("..");
    rmdir("kinds");
}

/* --- a directory that cannot be read, a volume that cannot be written ------------- */
static void unread(const char *dir)
{
    char b[160];
    if (chdir(dir) != 0) {
        say("unread: %s: %s\n", dir, ename(errno));
        return;
    }
    int with = re2(AT_FDCWD, "a", AT_FDCWD, "bad/n", NOREPLACE), without = re2(AT_FDCWD, "a", AT_FDCWD, "bad/n", 0);
    say("~unread, into a directory that cannot be read: %s with the flag, %s without\n", ename(with), ename(without));
    say("~unread, the file is where it was: %s\n", what("a", b, sizeof b));
    say("~unread, into one that can: %s\n", ename(re2(AT_FDCWD, "a", AT_FDCWD, "good/n", NOREPLACE)));
}

static void ro(const char *dir)
{
    char b[160];
    if (chdir(dir) != 0) {
        say("ro: %s: %s\n", dir, ename(errno));
        return;
    }
    int gone = re2(AT_FDCWD, "a", AT_FDCWD, "n", NOREPLACE), taken = re2(AT_FDCWD, "a", AT_FDCWD, "b", NOREPLACE);
    say("~ro, a free name: %s; a taken one: %s; a is %s\n", ename(gone), ename(taken), what("a", b, sizeof b));
}

/* --- a power cut ------------------------------------------------------------------- */
/* Each volume holds p/ and q/ with four files f0..f3 and four folders f4.. named d4..d7, each made as `<item>.0` in p/.
   `cut` renames each on to `<item>.<n+1>`, in q/ when n + 1 is odd, for ever, while a second process syncs; the machine
   is cut off under it. Exactly one name of each must be there afterwards. With `twostep` a file gets its new name by
   link(2) and loses the old one after a sync, which a cut must be able to catch with two names. */
#define ITEMS 8
#define VOLS 2

static void item(char *out, size_t n, const char *vol, int k, long gen)
{
    snprintf(out, n, "%s/%c/%c%d.%ld", vol, gen & 1 ? 'q' : 'p', k < ITEMS / 2 ? 'f' : 'd', k, gen);
}

static void cut(char **vol, int split)
{
    pid_t k = fork();
    if (k == 0)
        for (;;) {
            sync();
            usleep(500);
        }
    say("cut: ready\n");
    for (long gen = 0; gen < 1000000; gen++) {
        for (int v = 0; v < VOLS; v++)
            for (int i = 0; i < ITEMS; i++) {
                char a[200], b[200];
                item(a, sizeof a, vol[v], i, gen), item(b, sizeof b, vol[v], i, gen + 1);
                int e;
                if (split && i < ITEMS / 2) {
                    e = link(a, b) == 0 ? 0 : errno;
                    sync();
                    if (e == 0 && unlink(a) != 0)
                        e = errno;
                } else
                    e = re2(AT_FDCWD, a, AT_FDCWD, b, NOREPLACE);
                if (e != 0) {
                    say("cut: %s to %s: %s\n", a, b, ename(e));
                    kill(k, SIGKILL);
                    return;
                }
            }
        say("cut: round %ld\n", gen + 1);
    }
    kill(k, SIGKILL);
}

static void cutlook(char **vol)
{
    for (int v = 0; v < VOLS; v++)
        for (int side = 0; side < 2; side++) {
            char p[200], q[500], b[64];
            snprintf(p, sizeof p, "%s/%c", vol[v], "pq"[side]);
            DIR *d = opendir(p);
            struct dirent *e;
            if (!d) {
                say("look: %s: %s\n", p, ename(errno));
                continue;
            }
            while ((e = readdir(d)) != 0) {
                if (e->d_name[0] == '.')
                    continue;
                snprintf(q, sizeof q, e->d_name[0] == 'd' ? "%s/%s/inside" : "%s/%s", p, e->d_name);
                say("look %d %c/%s '%s'\n", v, "pq"[side], e->d_name, get(q, b, sizeof b));
            }
            closedir(d);
        }
}

/* --- what it takes ----------------------------------------------------------------- */
static uint64_t per_us(void)
{
    struct timespec s, e, t = { 0, 300000000L };
    clock_gettime(CLOCK_MONOTONIC, &s);
    uint64_t a = tsc();
    nanosleep(&t, 0);
    uint64_t b = tsc();
    clock_gettime(CLOCK_MONOTONIC, &e);
    uint64_t us = (uint64_t)((e.tv_sec - s.tv_sec) * 1000000 + (e.tv_nsec - s.tv_nsec) / 1000);
    return us ? (b - a) / us : 1;
}

static int by_size(const void *a, const void *b)
{
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : x > y;
}

/* The median of 9 takes, in ns: 2,000 renames there and back (kind 0 without the flag, 1 with it, 2 without it but by
   renameat2), or 200 onto a file each (3), or 2,000 refused (4). */
static uint64_t took(int kind, uint64_t per)
{
    uint64_t t[9];
    char a[16], b[16];
    for (int r = 0; r < 9; r++) {
        int n = kind == 3 ? 200 : 2000;
        if (kind == 3)
            for (int i = 0; i < n; i++)
                snprintf(a, sizeof a, "x%d", i), put(a, "x"), snprintf(b, sizeof b, "y%d", i), put(b, "y");
        uint64_t s = tsc();
        for (int i = 0; i < n; i++) {
            if (kind == 3) {
                snprintf(a, sizeof a, "x%d", i), snprintf(b, sizeof b, "y%d", i);
                rename(a, b);
            } else if (kind == 0)
                rename(i & 1 ? "q" : "p", i & 1 ? "p" : "q");
            else
                re2(AT_FDCWD, i & 1 && kind != 4 ? "q" : "p", AT_FDCWD, kind == 4 ? "z" : i & 1 ? "p" : "q", kind == 2 ? 0 : NOREPLACE);
        }
        t[r] = (tsc() - s) / (uint64_t)n;
        if (kind == 3)
            for (int i = 0; i < n; i++)
                snprintf(b, sizeof b, "y%d", i), unlink(b);
    }
    qsort(t, 9, sizeof t[0], by_size);
    return t[4] * 1000 / per;
}

static void costs(void)
{
    uint64_t u = per_us(), v[5];
    put("p", "p"), put("z", "z");
    for (int k = 0; k < 5; k++)
        v[k] = took(k, u);
    say("~cost: as a user, ns: rename to a free name %llu, onto a file %llu; renameat2 to a free name %llu, with the flag %llu, refused %llu\n", (unsigned long long)v[0],
        (unsigned long long)v[3], (unsigned long long)v[2], (unsigned long long)v[1], (unsigned long long)v[4]);
    unlink("p"), unlink("q"), unlink("z");
}

static void cost(const char *dir)
{
    if (chdir(dir) != 0 || (mkdir("cost", 0755) != 0 && errno != EEXIST) || chown("cost", USER, USER) != 0 || chdir("cost") != 0) {
        say("cost: %s: %s\n", dir, ename(errno));
        return;
    }
    as_user(costs);
    chdir("..");
    say("cost: nothing is left: %s\n", rmdir("cost") == 0 ? "yes" : "NO");
}

int main(int argc, char **argv)
{
    const char *w = argc > 2 ? argv[1] : "";
    if (!strcmp(w, "cases") && argc == 4)
        cases(argv[2], argv[3]);
    else if (!strcmp(w, "race") && argc >= 4)
        twostep = argc == 5 && !strcmp(argv[4], "twostep"), race(argv[2], atoi(argv[3]));
    else if (!strcmp(w, "kinds"))
        kinds(argv[2], argc == 4 && !strcmp(argv[3], "host"));
    else if (!strcmp(w, "cut") && (argc == 4 || argc == 5))
        cut(argv + 2, argc == 5 && !strcmp(argv[4], "twostep"));
    else if (!strcmp(w, "cutlook") && argc == 4)
        cutlook(argv + 2);
    else if (!strcmp(w, "unread"))
        unread(argv[2]);
    else if (!strcmp(w, "ro"))
        ro(argv[2]);
    else if (!strcmp(w, "cost"))
        cost(argv[2]);
    else {
        say("usage: noreplace cases DIR OTHER | race DIR ROUNDS [twostep] | kinds DIR [host] | cut DIR DIR [twostep] | cutlook DIR DIR | unread DIR | ro DIR | cost DIR\n");
        return 2;
    }
    say("%s: done\n", w);
    return 0;
}
