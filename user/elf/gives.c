/* gives.c — whether the disk's cache gives way to a program: files of a disk are read until no more of them is kept,
   and closed; then a program asks for all that is free and half of what those files hold. Clean copies of what is on a
   disk are memory that can be had again (proc_meminfo(5), MemAvailable), so it must get it.

     gives user    an ordinary user asks
     gives root    root asks, beside an ordinary program that holds HOG MiB: nobody is ended while there is cache
     gives mapped  as `user`, the cache filled through mappings that are gone, beside SMALL empty files in memory
     gives reserve root has taken all but LEFT MiB of what was free, less than is kept for it: a user asks for 64 KiB
     gives inside  the same, and the user's read(2) is what needs the memory: into pages of a private file mapping that
                   were never touched
     gives exec    the same, and the user starts /bin/big24, which has 24 MiB of zeroed data (user/elf/big.c): the kernel
                   cannot tell from the call how much it wants
     gives exec96  the same with 96 MiB: more than any fixed number of small helpings
     gives kept    root has taken all but LEFT MiB; the user asks for 64 KiB over and over, beside two that take what is
                   free and one that fills the cache again
     gives turn    the same start: two users start /bin/big40 at the same moment, ROUNDS times, and the cache covers one
     gives books   the same start: twice STARTS programs, most of them killed on their way; MemAvailable before,
                   between and after
     gives rescue  the same start, and no cache: root asks for NEED MiB beside two ordinary programs of HOG MiB each and
                   another of root's that takes what comes free
     gives open    as `user`, three files of four still open
     gives both    root asks for more than free memory and the cache, and more than free memory and the bystander, but
                   not more than all three
     gives rootbig root asks for more than free memory and the cache, and for more than 256 MiB: nobody is ended for that
     gives lines   MemAvailable is what a user can have, and Shmem follows a file of SHM MiB in memory
     gives large   a user asks for more than the machine has: refused, and the cache is kept
     gives drift   no row: SERIES times STARTS programs as in `books`, and the kernel's figures after each series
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
     gives: SCENE shmem +S                                      (lines, before it begins)
     gives: SCENE available A                                   (lines)
     gives: SCENE stopped at: fork | exec | nothing             (exec and exec96)
     gives: SCENE others: N grabs M refills                     (kept)
     gives: SCENE requests: T telling, R refused; V say nothing (kept)
     gives: SCENE rounds N: with one that ran R                 (turn)
     gives: SCENE programs N: that ran to their end R           (turn)
     gives: SCENE the longest round took T ms of A              (turn: for the reader, not judged)
     gives: SCENE starts N: processes P killed K                (books)
     gives: SCENE read with P begun and Q over, then R and S    (books: at the second figure below, and at the third)
     gives: SCENE the halves took T and U ms                    (books: for the reader, not judged)
     gives: SCENE available A then B then C                     (books: before, after the first half, after all)
     gives: SCENE taker: N MiB, refused M                       (rescue)
     gives: SCENE pids: asker P taker Q                         (rescue)
     gives: SCENE programs: E1, E2                              (rescue: how the two ordinary ones ended, as above)
     gives: SCENE asked W got K: ok | short | ENOMEM | EFAULT | signal S; cached now +G2
     gives: SCENE bystander: lived | signal S | status S        (root, both, rootbig)
     gives: SCENE files right: N of N
     gives: SCENE end */
#define _GNU_SOURCE
#include "../net/say.h"
#pragma GCC diagnostic ignored "-Wunused-result"
#include "../net/low.h"
#include <sched.h>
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
#define SHM 8
#define OVER 24
#define REQUESTS 200
#define ROUNDS 10
#define STARTS 30
#define NEED 56
#define SERIES 10
#define AWHILE 60000 /* ms: how long `turn` waits for a round and `kept` for its requests. No row asks for speed, and a
                        guest without KVM is some eight times slower */
#define TAKES 16
#define INSIDE (4 * PAGE)
static struct { /* shared with the children */
    volatile long want, got, take, held, base, promised, cached, nowfree, seen;
    volatile int err, sig, at, stop, round, begun, killed, ran[2], done[2], grabs, refills, refused, silent, telling, looks;
    volatile int over_now, read[2], over[2], took[2]; /* `books` */
} *S;
static const char *scene;
static const char *SCENES[] = { "user", "root", "mapped", "reserve", "inside", "exec", "exec96", "kept", "turn", "books",
                                "rescue", "open", "both", "rootbig", "lines", "large", "fits", "drift", 0 };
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
        if (!is("open") || k % 4 == 0)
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

/* Start `prog`, and wait for it or kill it after `ms`: whether it ran to its end (1), was killed (2) or neither (0).
   `at` is 1 when there was no process, 2 when there was no program. */
static const char *prog = "/bin/big24";
static int begin(int ms)
{
    int st = 0;
    pid_t k = fork();
    if (k == 0) {
        char *argv[] = { (char *)prog, 0 };
        execv(prog, argv);
        S->err = errno;
        S->at = 2;
        _exit(1);
    }
    if (k < 0) {
        S->err = errno;
        S->at = 1;
        return 0;
    }
    S->begun++;
    if (ms >= 0) {
        usleep(ms * 1000);
        kill(k, SIGKILL);
    }
    waitpid(k, &st, 0);
    if (WIFSIGNALED(st) && WTERMSIG(st) == SIGKILL && ms >= 0)
        return 2;
    if (WIFSIGNALED(st))
        S->sig = WTERMSIG(st);
    return st == 0;
}

static void ask_exec(void)
{
    if (begin(-1) == 1)
        S->got = S->want;
}

/* `turn`: one of two that start a program at the same moment, ROUNDS times; the parent says when. */
static void turns(int me)
{
    for (int k = 1; k <= ROUNDS; k++) {
        long until = now_ms() + 2 * AWHILE;
        while (S->round != k && now_ms() < until)
            ;
        S->ran[me] = begin(-1) == 1;
        S->done[me] = k;
    }
}
static void turn0(void) { turns(0); }
static void turn1(void) { turns(1); }

/* `drift`: SERIES times STARTS programs, as in `books`; the parent says when. */
static void ask_drift(void)
{
    for (int i = 1; i <= SERIES; i++) {
        long until = now_ms() + 20000;
        while (S->round < i && now_ms() < until)
            usleep(1000);
        for (int k = 0; k < STARTS; k++)
            S->killed += begin(k % 3 ? k : -1) == 2;
        S->done[0] = i;
    }
}

/* `books`: twice STARTS programs, two of three killed after 0, 1, 2, ... ms; the parent reads the books in between. */
static void ask_books(void)
{
    for (int i = 0; i < 2; i++) {
        long until = now_ms() + 2 * AWHILE;
        while (S->round < i && now_ms() < until)
            usleep(1000);
        for (int k = 0; k < STARTS; k++) {
            S->killed += begin(k % 3 ? k : -1) == 2;
            S->over_now++;
        }
        S->done[0] = i + 1;
    }
    if (S->begun >= STARTS)
        S->got = S->want;
}

/* A figure of /proc/meminfo two seconds after what it is to show. What an ended program held may come back a little later,
   and Linux brings its counts together once a second (sysctl/vm: stat_interval). It is read once: a loop that ends when
   the figure is good enough reports the limit and not the figure. */
static long settled(const char *key)
{
    usleep(2000000);
    return mem(key);
}

/* `books`: wait until `half` halves are over, that is, every program of theirs has ended and been waited for: a figure
   read while one runs is short by what that one has. There is an end to it only when no program has begun for AWHILE,
   however long all of them take together. What had begun and what was over then is kept in read[at] and over[at]. */
static void over(int half, int at)
{
    int begun = S->begun;
    long since = now_ms();
    for (long until = now_ms() + AWHILE; S->done[0] < half && now_ms() < until; usleep(1000))
        if (S->begun != begun) {
            begun = S->begun;
            until = now_ms() + AWHILE;
        }
    S->read[at] = S->begun;
    S->over[at] = S->over_now;
    S->took[at] = now_ms() - since;
}

/* **Opening /proc/meminfo takes a frame**, for its text is made there. An ordinary program that is refused memory cannot
   look, and root's look, refused, would have a program ended for it. So in `kept` and `rescue` the programs that are judged
   open nothing: another looks for them. In `kept` it is the parent, root, whose last 8 MiB nobody there takes. */
static void look(void)
{
    S->cached = mem("\nCached:");
    S->nowfree = mem("MemFree:");
    S->looks++;
}

/* Until a look that began after this call is over; 0 when none came in a second. */
static int fresh(void)
{
    int n = S->looks;
    long until = now_ms() + 1000;
    while (S->looks < n + 2) {
        if (now_ms() > until)
            return 0;
        sched_yield();
    }
    return 1;
}

/* KiB of the cache that nobody holds open, at the least, at the last look: what came since the start, less the one file
   that `refills` has open and its index. */
static long closed(void) { return S->cached - S->base - (FILE_BYTES >> 10) - 1024; }

/* `kept`: 64 KiB, touched and given back, until REQUESTS of them say something and the others have been at work. A
   refusal says something when the closed cache could have covered it at the look before and at the first one after; else
   the others may have had it all, and it was true. */
static void ask_many(void)
{
    long until = now_ms() + AWHILE;
    int granted = 0;
    while (now_ms() < until && (granted + S->refused < REQUESTS || (!S->refused && (S->grabs < 400 || S->refills < 8)))) {
        long before = closed();
        char *m = map(65536, 0);
        int e = errno;
        if (m) {
            memset(m, 1, 65536);
            munmap(m, 65536);
            granted++;
        } else if (before >= 128 && fresh() && closed() >= 128) {
            S->refused++;
            S->err = e;
        } else
            S->silent++;
    }
    S->telling = granted + S->refused;
    S->got = S->refused ? S->want * granted / S->telling : S->want;
}

/* Beside it: one that takes what is free, up to 4 MiB, and gives it back, over and over. On PAX it asks only for what an
   ordinary program can have without the cache: 64 KiB and their tables. What the asker gives back is hardly more. */
static void grabs(void)
{
    char *m[64];
    int pax = on_pax();
    long until = now_ms() + AWHILE + 5000;
    while (!S->stop && now_ms() < until) {
        int n = 0;
        while (n < 64 && !S->stop && (!pax || (fresh() && S->nowfree - S->promised >= FLOOR + 80)) &&
               (m[n] = map(65536, 0)))
            memset(m[n++], 1, 65536);
        __atomic_add_fetch(&S->grabs, n, __ATOMIC_RELAXED);
        while (n > 0)
            munmap(m[--n], 65536);
    }
}

/* And one that fills the cache again through mappings. */
static void refills(void)
{
    long until = now_ms() + AWHILE + 5000;
    for (int k = 0; !S->stop && now_ms() < until; k = (k + 1) % 32) {
        int f = open_file(k);
        touch(f);
        close(f);
        S->refills++;
    }
}

/* `rescue`: an ordinary program that looks for root's other one. It can look only while more than root's 8 MiB is free,
   which is not before a program has ended; its own refusals end nobody. */
static void looks(void)
{
    long until = now_ms() + 25000, a;
    while (!S->stop && !S->seen && now_ms() < until)
        if ((a = avail_kb()) >= FLOOR)
            S->seen = a;
        else
            sched_yield(); /* a sleep may last a whole tick, and by then the asker has asked again */
}

/* Root's other program: once a program has ended it takes what is free but for 4 MiB, by the MiB, up to TAKES, and keeps
   it. MemAvailable leaves out what is kept for another, and there is no cache here that could be in it. The kernel's line
   says for whom a program was ended; the judge reads that. */
static void takes(void)
{
    long until = now_ms() + 25000;
    while (!S->stop && !S->seen && now_ms() < until)
        ;
    for (long left = (S->seen >> 10) - 4; left > 0 && S->grabs < TAKES; left--) {
        char *m = map(MIB, 0);
        if (!m) {
            S->refills++; /* here: how often it was refused */
            break;
        }
        memset(m, 1, MIB);
        S->grabs++;
    }
}

/* A file of SHM MiB in memory: by how much Shmem grew; -1 without such a line. */
static long shmem(void)
{
    long was = settled("\nShmem:");
    int f = open("/tmp/shm", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    for (size_t i = 0; i < SHM * MIB; i += sizeof buf)
        write(f, buf, sizeof buf);
    close(f);
    return was < 0 ? -1 : settled("\nShmem:") - was;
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

/* The first `n` files read once more. */
static void again(int n)
{
    for (int k = 0; k < n; k++) {
        int f = open_file(k);
        while (read(f, buf, sizeof buf) > 0)
            ;
        close(f);
    }
}

static const char *ended(struct child *c, char *b, size_t cap)
{
    int st = finish(c);
    snprintf(b, cap, st > 1000 ? "signal %d" : st ? "status %d" : "lived", st > 1000 ? st - 1000 : st);
    return b;
}

/* No row: how the kernel's figures move over SERIES series of starts, each read a second after the last program ended. */
static int drift(void)
{
    static const char *keys[] = { "MemFree:", "MemAvailable:", "\nCached:", "\nActive(file):", "Inactive(file):", "AnonPages:",
                                  "SReclaimable:", "SUnreclaim:", "KernelStack:", "PageTables:", "Percpu:", 0 };
    prog = "/bin/big40";
    struct child asker = start(ask_drift, 1000), other = start(hold, 0);
    int n = fill_cache();
    S->take = mem("MemFree:") - (LEFT << 10) > 4096 ? mem("MemFree:") - (LEFT << 10) : 4096;
    tell(&other);
    taken(&other);
    tell(&asker);
    for (int i = 0; i <= SERIES; i++) {
        long until = now_ms() + 30000;
        S->round = i;
        while (S->done[0] < i && now_ms() < until)
            usleep(1000);
        usleep(1000000);
        say("gives: drift %d starts %d killed %d:", i, S->begun, S->killed);
        for (const char **k = keys; *k; k++)
            say(" %s %ld", **k == '\n' ? *k + 1 : *k, mem(*k));
        say("\n");
    }
    taken(&asker);
    finish(&asker);
    finish(&other);
    say("gives: drift files right: %d of %d\n", right(n), n);
    say("gives: drift end\n");
    return 0;
}

static int run(void)
{
    int root = is("root") || is("both") || is("rootbig"), inside = is("inside");
    int exec = is("exec") || is("exec96"), kept = is("kept"), turn = is("turn"), books = is("books"), rescue = is("rescue");
    int low = is("reserve") || inside || exec || kept || turn || books || rescue;
    char b[32], b2[32];
    struct child other = { 0, 0, 0 }, more[4];
    prog = is("exec96") ? "/bin/big96" : turn || books ? "/bin/big40" : prog;
    S = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (S == MAP_FAILED)
        return 3;
    if (is("drift"))
        return drift();
    if (is("mapped"))
        say("gives: %s made %d files in memory\n", scene, small());
    if (is("lines"))
        say("gives: %s shmem +%ld\n", scene, shmem());
    for (int i = 0; rescue && i < 2; i++) {
        S->take = HOG << 10;
        S->held = 0;
        more[i] = start(hold, 1000);
        tell(&more[i]);
        taken(&more[i]);
        if (!S->held)
            return 4;
    }
    S->held = 0;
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
    void (*asks)(void) = inside ? ask_inside : exec ? ask_exec : kept ? ask_many : turn ? turn0 : books ? ask_books : ask;
    struct child asker = start(asks, root || rescue ? 0 : 1000); /* begun while there is memory */
    if (turn)
        more[0] = start(turn1, 1000);
    for (int i = 0; kept && i < 3; i++)
        more[i] = start(i < 2 ? grabs : refills, 1000);
    if (rescue) {
        more[2] = start(takes, 0);
        more[3] = start(looks, 1000);
    }
    long before = mem("\nCached:");
    S->base = before;
    S->promised = mem("MemFree:") - mem("\nMemAvailable:"); /* to stacks; there is no cache yet that could be in it */
    if (S->promised < 0)
        S->promised = 0;
    say("gives: %s begins: total %ld free %ld cached %ld\n", scene, mem("MemTotal:"), mem("MemFree:"), before);
    int n = rescue ? 0 : fill_cache();
    long grew = mem("\nCached:") - before, left = mem("MemFree:");
    say("gives: %s read %d files: cached +%ld free %ld\n", scene, n, grew, left);
    if (is("mapped"))
        say("gives: %s touches refused: %d\n", scene, refused);
    if (low) {
        long can = mem("MemFree:") - S->promised - 512; /* not what is promised to stacks: root must not be refused here */
        S->take = (left - (LEFT << 10) < can ? left - (LEFT << 10) : can) & ~3L;
        if (S->take < 4096) /* Linux: the cache has left no more than that already */
            S->take = 4096;
        tell(&other);
        taken(&other);
        say("gives: %s root holds %ld free %ld\n", scene, S->held, mem("MemFree:"));
    }
    long available = mem("\nMemAvailable:");
    if (is("lines"))
        say("gives: %s available %ld\n", scene, available);
    S->want = (inside          ? (long)(INSIDE >> 10)
               : is("exec")    ? 24 << 10
               : is("exec96")  ? 96 << 10
               : kept          ? REQUESTS * 64
               : turn || books ? 40 << 10
               : rescue        ? NEED << 10
               : low           ? 64
               : is("lines")   ? available / 10 * 9
               : is("both") || is("rootbig") ? left + grew + (OVER << 10)
               : is("large")   ? mem("MemTotal:") + (64 << 10)
               : is("fits")    ? left / 2
                               : left + grew / 2) & ~3L;
    for (int i = 0; kept && i < 3; i++)
        tell(&more[i]);
    if (kept)
        look();
    if (rescue) {
        tell(&more[2]);
        tell(&more[3]);
        usleep(50000); /* it is at work */
    }
    tell(&asker);
    if (turn) {
        int good = 0, ran = 0;
        long longest = 0;
        tell(&more[0]);
        for (int k = 1; k <= ROUNDS; k++) {
            long began = now_ms(), until = began + AWHILE;
            S->round = k;
            while ((S->done[0] != k || S->done[1] != k) && now_ms() < until)
                usleep(1000);
            if (now_ms() - began > longest)
                longest = now_ms() - began;
            good += S->ran[0] || S->ran[1];
            ran += S->ran[0] + S->ran[1];
            S->ran[0] = S->ran[1] = 0;
            again(n);
        }
        S->got = S->want / ROUNDS * good;
        if (good == ROUNDS)
            S->err = S->sig = 0; /* one of two may be refused */
        say("gives: %s rounds %d: with one that ran %d\n", scene, ROUNDS, good);
        say("gives: %s programs %d: that ran to their end %d\n", scene, 2 * ROUNDS, ran);
        say("gives: %s the longest round took %ld ms of %d\n", scene, longest, AWHILE);
        taken(&more[0]);
        finish(&more[0]);
    }
    long half = 0;
    if (books) {
        over(1, 0);
        half = settled("\nMemAvailable:");
        S->round = 1;
        over(2, 1);
    }
    for (long until = now_ms() + AWHILE + 5000; kept && !readable(asker.up, 0) && now_ms() < until; sched_yield())
        look();
    int came = taken(&asker);
    for (int i = 0; rescue && !S->grabs && i < 2000; i++)
        usleep(1000); /* what the asker did not need is left: the other program was at work when it takes that */
    S->stop = 1;
    if (kept) {
        look();
        look(); /* for one that still waits for them */
        for (int i = 0; i < 3; i++) {
            taken(&more[i]);
            finish(&more[i]);
        }
        say("gives: %s others: %d grabs %d refills\n", scene, S->grabs, S->refills);
        say("gives: %s requests: %d telling, %d refused; %d say nothing\n", scene, S->telling, S->refused, S->silent);
    }
    if (rescue) {
        taken(&more[2]);
        taken(&more[3]);
        finish(&more[3]);
        say("gives: %s taker: %d MiB, refused %d\n", scene, S->grabs, S->refills);
        say("gives: %s pids: asker %d taker %d\n", scene, (int)asker.k, (int)more[2].k);
        finish(&more[2]);
        ended(&more[0], b, sizeof b);
        say("gives: %s programs: %s, %s\n", scene, b, ended(&more[1], b2, sizeof b2));
    }
    if (books) {
        if (S->got == S->want)
            S->err = S->sig = 0;
        say("gives: %s starts %d: processes %d killed %d\n", scene, 2 * STARTS, S->begun, S->killed);
        say("gives: %s read with %d begun and %d over, then %d and %d\n", scene,
            S->read[0], S->over[0], S->read[1], S->over[1]);
        say("gives: %s the halves took %d and %d ms\n", scene, S->took[0], S->took[1]);
        say("gives: %s available %ld then %ld then %ld\n", scene, available, half, settled("\nMemAvailable:"));
    }
    if (!came)
        snprintf(b, sizeof b, "ended");
    else if (S->sig)
        snprintf(b, sizeof b, "signal %d", S->sig);
    else
        snprintf(b, sizeof b, "%s", S->err ? ename(S->err) : S->got < S->want ? "short" : "ok");
    if (exec)
        say("gives: %s stopped at: %s\n", scene, S->at == 1 ? "fork" : S->at ? "exec" : "nothing");
    say("gives: %s asked %ld got %ld: %s; cached now +%ld\n", scene, S->want, S->got, b, mem("\nCached:") - before);
    finish(&asker);
    if (low)
        finish(&other);
    if (root)
        say("gives: %s bystander: %s\n", scene, ended(&other, b, sizeof b));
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
    for (const char **s = SCENES; *s; s++)
        if (is(*s))
            st = run();
    if (st == 2)
        say("usage: gives SCENE\n");
    if (st)
        say("gives: status %d\n", st);
    if (first_process) {
        sync();
        reboot(RB_POWER_OFF);
    }
    return st;
}
