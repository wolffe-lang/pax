/* gives.c — whether the disk's cache gives way to a program: files of a disk are read until no more of them is kept,
   and closed; then a program asks for all that is free and half of what those files hold. Clean copies of what is on a
   disk are memory that can be had again (proc_meminfo(5), MemAvailable), so it must get it.

     gives user    an ordinary user asks
     gives root    root asks, beside an ordinary program that holds HOG MiB: nobody is ended while there is cache
     gives mapped  as `user`, the cache filled through mappings that are gone, beside SMALL empty files in memory
     gives reserve root has taken all but LEFT MiB of what was free, less than is kept for it: a user asks for 64 KiB
     gives inside  the same, and the user's read(2) is what needs the memory: into pages of a private file mapping that
                   were never touched
     gives large   a user asks for more than the machine has: refused, and the cache is kept
     gives fits    a control: an ordinary user asks for half of what is free, and no cache need go

   One static program, the same on Linux and on PAX. On Linux it is the first process of a guest: it mounts /proc, /dev
   and the disk itself, and ends the machine. On PAX the run list starts it as root with the disk mounted. The disk is
   /dev/vda, an ext2 volume with files /f000, /f001, ... of FILE bytes, whose every 16 bytes are `%04d %010x\n`: the
   file's number and the place. Every wait has an end (user/net/low.h).

   Its lines, in KiB:
     gives: SCENE made N files in memory                        (mapped alone, the first line)
     gives: SCENE begins: total T free F cached C
     gives: SCENE read N files: cached +G free F
     gives: SCENE touches refused: N                            (mapped)
     gives: SCENE root holds H free F                           (reserve and inside)
     gives: SCENE asked W got K: ok | short | ENOMEM | EFAULT | signal S; cached now +G2
     gives: SCENE bystander: lived | signal S | status S        (root alone)
     gives: SCENE files right: N of N
     gives: SCENE end */
#define _GNU_SOURCE
#include "../net/say.h"
#pragma GCC diagnostic ignored "-Wunused-result"
#include "../net/low.h"
#include <setjmp.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>

#define MIB (1UL << 20)
#define FILE_BYTES (4 * MIB)
#define FILES 1000
#define HOG 64
#define LEFT 7
#define SMALL 5000
#define INSIDE (4 * PAGE)
static struct { volatile long want, got, take, held; volatile int err, sig; } *S; /* shared with the children */
static const char *scene;
static int is(const char *s) { return !strcmp(scene, s); }
static char buf[65536];

static long mem(const char *key)
{
    char b[4096], *q;
    int f = open("/proc/meminfo", O_RDONLY);
    int n = f < 0 ? 0 : read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    q = strstr(b, key);
    return q ? atol(q + strlen(key)) : -1;
}

static int open_file(int k)
{
    char p[32];
    snprintf(p, sizeof p, "/mnt/f%03d", k);
    return open(p, O_RDONLY);
}

/* Every page of file `f` touched through a mapping that is gone when this returns. A touch that ends in SIGBUS is
   counted and passed by. */
static sigjmp_buf next;
static volatile int refused;
static void bus(int s)
{
    (void)s;
    refused++;
    siglongjmp(next, 1);
}

static void touch(int f)
{
    volatile char *m = mmap(0, FILE_BYTES, PROT_READ, MAP_SHARED, f, 0);
    volatile size_t i = 0;
    if (m == MAP_FAILED)
        return;
    signal(SIGBUS, bus);
    if (sigsetjmp(next, 1))
        i += PAGE;
    for (; i < FILE_BYTES; i += PAGE)
        (void)m[i];
    signal(SIGBUS, SIG_DFL);
    munmap((void *)m, FILE_BYTES);
}

/* Empty files in memory, 500 to a directory: how many were made. */
static int small(void)
{
    char p[48];
    int n = 0;
    for (int k = 0; k < SMALL; k++) {
        snprintf(p, sizeof p, "/tmp/d%d", k / 500);
        if (k % 500 == 0)
            mkdir(p, 0755);
        snprintf(p, sizeof p, "/tmp/d%d/%d", k / 500, k);
        int f = open(p, O_WRONLY | O_CREAT | O_EXCL, 0644);
        n += f >= 0;
        close(f);
    }
    return n;
}

/* Read files until four more add nothing to what is cached: how many. */
static int fill_cache(void)
{
    long best = mem("\nCached:");
    int k = 0, still = 0;
    for (; k < FILES && still < 4; k++) {
        int f = open_file(k);
        if (f < 0)
            break;
        if (is("mapped"))
            touch(f);
        else
            while (read(f, buf, sizeof buf) > 0)
                ;
        close(f);
        long c = mem("\nCached:");
        still = c > best + 256 ? 0 : still + 1;
        if (c > best)
            best = c;
    }
    return k;
}

/* How many of the first `n` files hold what they should, by each page's first 16 bytes and their length. */
static int right(int n)
{
    int good = 0;
    for (int k = 0; k < n; k++) {
        int f = open_file(k), same = f >= 0;
        unsigned long at = 0;
        long r;
        while (same && (r = read(f, buf, sizeof buf)) > 0)
            for (long i = 0; i < r; i += PAGE, at += PAGE) {
                char w[32];
                snprintf(w, sizeof w, "%04d %010lx\n", k, at);
                same &= memcmp(buf + i, w, 16) == 0;
            }
        close(f);
        good += same && at == FILE_BYTES;
    }
    return good;
}

static sigjmp_buf out;
static void caught(int s)
{
    S->sig = s;
    siglongjmp(out, 1);
}

static void ask(void)
{
    size_t n = (size_t)S->want << 10;
    char *m = map(n, 0);
    if (!m) {
        S->err = errno;
        return;
    }
    signal(SIGSEGV, caught);
    signal(SIGBUS, caught);
    if (sigsetjmp(out, 1) == 0)
        for (size_t i = 0; i < n; i += PAGE) {
            m[i] = 1;
            S->got += 4;
        }
}

/* `inside`: the mapping and the bytes to read are there before the cache is filled. */
static char *into;
static int bytes[2];
static void prepare(void)
{
    int f = open_file(0);
    into = mmap(0, INSIDE, PROT_READ | PROT_WRITE, MAP_PRIVATE, f, 0);
    close(f);
    for (size_t i = 0; i < INSIDE; i++)
        buf[i] = 'a' + i % 23;
    if (into == MAP_FAILED || pipe(bytes) < 0 || write(bytes[1], buf, INSIDE) != (ssize_t)INSIDE)
        _exit(8);
}

static void ask_inside(void)
{
    long r = read(bytes[0], into, INSIDE);
    if (r < 0)
        S->err = errno;
    else if (memcmp(into, buf, r))
        S->err = EINVAL; /* other bytes than were written */
    else
        S->got = r >> 10;
}

/* Take KiB, touched, and keep them. */
static void hold(void)
{
    size_t n = (size_t)S->take << 10;
    char *m = map(n, 0);
    if (!m)
        return;
    memset(m, 7, n);
    S->held = S->take;
}

static int run(void)
{
    int root = is("root"), inside = is("inside"), low = is("reserve") || inside;
    char b[32];
    struct child other = { 0, 0, 0 };
    S = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (S == MAP_FAILED)
        return 3;
    if (is("mapped"))
        say("gives: %s made %d files in memory\n", scene, small());
    if (low)
        other = start(hold, 0);
    if (root) {
        S->take = HOG << 10;
        other = start(hold, 1000);
        tell(&other);
        taken(&other);
        if (!S->held)
            return 4;
    }
    first = inside ? prepare : 0;
    struct child asker = start(inside ? ask_inside : ask, root ? 0 : 1000); /* begun while there is memory */
    long before = mem("\nCached:");
    say("gives: %s begins: total %ld free %ld cached %ld\n", scene, mem("MemTotal:"), mem("MemFree:"), before);
    int n = fill_cache();
    long grew = mem("\nCached:") - before, left = mem("MemFree:");
    say("gives: %s read %d files: cached +%ld free %ld\n", scene, n, grew, left);
    if (is("mapped"))
        say("gives: %s touches refused: %d\n", scene, refused);
    if (low) {
        S->take = (left - (LEFT << 10)) & ~3L;
        tell(&other);
        taken(&other);
        say("gives: %s root holds %ld free %ld\n", scene, S->held, mem("MemFree:"));
    }
    S->want = (inside          ? (long)(INSIDE >> 10)
               : low           ? 64
               : is("large")   ? mem("MemTotal:") + (64 << 10)
               : is("fits")    ? left / 2
                               : left + grew / 2) & ~3L;
    tell(&asker);
    int came = taken(&asker);
    if (!came)
        snprintf(b, sizeof b, "ended");
    else if (S->sig)
        snprintf(b, sizeof b, "signal %d", S->sig);
    else
        snprintf(b, sizeof b, "%s", S->err ? ename(S->err) : S->got < S->want ? "short" : "ok");
    say("gives: %s asked %ld got %ld: %s; cached now +%ld\n", scene, S->want, S->got, b, mem("\nCached:") - before);
    finish(&asker);
    if (low)
        finish(&other);
    if (root) {
        int st = finish(&other);
        snprintf(b, sizeof b, st > 1000 ? "signal %d" : st ? "status %d" : "lived", st > 1000 ? st - 1000 : st);
        say("gives: %s bystander: %s\n", scene, b);
    }
    say("gives: %s files right: %d of %d\n", scene, right(n), n);
    say("gives: %s end\n", scene);
    return 0;
}

int main(int argc, char **argv)
{
    int first_process = getpid() == 1 && !on_pax();
    scene = argc > 1 ? argv[1] : "";
    signal(SIGPIPE, SIG_IGN); /* a child that was ended is told all the same */
    if (first_process) {
        mount("proc", "/proc", "proc", 0, 0);
        mount("dev", "/dev", "devtmpfs", 0, 0);
        int c = open("/dev/console", O_RDWR);
        for (int i = 0; c >= 0 && i < 3; i++)
            dup2(c, i);
        if (mount("/dev/vda", "/mnt", "ext2", MS_RDONLY, 0) < 0)
            say("gives: no disk: %s\n", ename(errno));
    }
    int st = 2;
    if (is("user") || is("root") || is("mapped") || is("reserve") || is("inside") || is("large") || is("fits"))
        st = run();
    else
        say("usage: gives user|root|mapped|reserve|inside|large|fits\n");
    if (st)
        say("gives: status %d\n", st);
    if (first_process) {
        sync();
        reboot(RB_POWER_OFF);
    }
    return st;
}
