/* gives.c — whether the disk's cache gives way to a program: files of a disk are read until no more of them is kept,
   and closed; then a program asks for all that is free and half of what those files hold. Clean copies of what is on a
   disk are memory that can be had again (proc_meminfo(5), MemAvailable), so it must get it.

     gives user    an ordinary user asks
     gives root    root asks, beside an ordinary program that holds HOG MiB: nobody is ended while there is cache
     gives fits    a control: an ordinary user asks for half of what is free, and no cache need go

   One static program, the same on Linux and on PAX. On Linux it is the first process of a guest: it mounts /proc, /dev
   and the disk itself, and ends the machine. On PAX the run list starts it as root with the disk mounted. The disk is
   /dev/vda, an ext2 volume with files /f000, /f001, ... of FILE bytes, whose every 16 bytes are `%04d %010x\n`: the
   file's number and the place. Every wait has an end (user/net/low.h).

   Its lines, in KiB:
     gives: SCENE begins: total T free F cached C
     gives: SCENE read N files: cached +G free F
     gives: SCENE asked W got K: ok | ENOMEM | signal S; cached now +G2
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
static struct { volatile long want, got; volatile int err, sig, held; } *S; /* shared with the children */
static const char *scene;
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

/* Read files until four more add nothing to what is cached: how many. */
static int fill_cache(void)
{
    long best = mem("\nCached:");
    int k = 0, still = 0;
    for (; k < FILES && still < 4; k++) {
        int f = open_file(k);
        if (f < 0)
            break;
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

static void hog(void)
{
    char *m = map(HOG * MIB, 0);
    if (!m)
        return;
    memset(m, 7, HOG * MIB);
    S->held = 1;
}

static int run(void)
{
    int root = !strcmp(scene, "root"), fits = !strcmp(scene, "fits");
    char b[32];
    struct child other = { 0, 0, 0 };
    S = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (S == MAP_FAILED)
        return 3;
    if (root) {
        other = start(hog, 1000);
        tell(&other);
        taken(&other);
        if (!S->held)
            return 4;
    }
    struct child asker = start(ask, root ? 0 : 1000); /* begun while there is memory */
    long before = mem("\nCached:");
    say("gives: %s begins: total %ld free %ld cached %ld\n", scene, mem("MemTotal:"), mem("MemFree:"), before);
    int n = fill_cache();
    long grew = mem("\nCached:") - before, left = mem("MemFree:");
    say("gives: %s read %d files: cached +%ld free %ld\n", scene, n, grew, left);
    S->want = (fits ? left / 2 : left + grew / 2) & ~3L;
    tell(&asker);
    int came = taken(&asker);
    if (!came)
        snprintf(b, sizeof b, "ended");
    else if (S->sig)
        snprintf(b, sizeof b, "signal %d", S->sig);
    else
        snprintf(b, sizeof b, "%s", S->err ? ename(S->err) : "ok");
    say("gives: %s asked %ld got %ld: %s; cached now +%ld\n", scene, S->want, S->got, b, mem("\nCached:") - before);
    finish(&asker);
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
    if (!strcmp(scene, "user") || !strcmp(scene, "root") || !strcmp(scene, "fits"))
        st = run();
    else
        say("usage: gives user|root|fits\n");
    if (st)
        say("gives: status %d\n", st);
    if (first_process) {
        sync();
        reboot(RB_POWER_OFF);
    }
    return st;
}
