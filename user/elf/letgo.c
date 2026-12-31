/* letgo.c — after a program was refused memory, a page of a disk's file comes free: the next one that asks gets it.
   The kernel remembers that nothing gives way, so that a refusal costs little (kernel/frames' `final`). Whatever makes
   a page come free must take that back, or a program is refused memory that is there.

     letgo WAY     as root, beside a disk at /mnt that can be written, with files /mnt/f000, /mnt/f001, ... of 4 MiB

   In each WAY pages of a file come into memory by the kernel's own reading or writing, and are held. Then root takes all
   but LEFT MiB, which is less than is kept for it by more than a process gives back when it ends (1.2 MiB). An
   ordinary user asks for 64 KiB, three times: refused. Then the hold ends, and the user asks once more: he must get it.

     read     read(2) of the whole file, in large pieces     its descriptor is closed
     byte     one byte of each page, by pread(2)             its descriptor is closed
     touch    a shared mapping of a file opened to be read   it is unmapped; the descriptor was closed before
              (opened to be written, its pages count as changed until the next sync(2), and do not come free before)
     private  a private mapping, each page read              the process ends with it
     exit     read(2)                                        the process ends with the file open
     run      a program on the disk is started               it ends
     two      read(2), and the file is open twice            one is closed: refused still; then the other
     dirty    a shared mapping, written                      it is unmapped: refused still, for its pages wait to be written;
                                                             then sync(2). The kernel may write them by itself just
                                                             between the two: then the way is gone once more, thrice at most

   Each way begins with no page of a file left that could be had: root takes all the memory there is, page by page at the
   last (a file in memory grows until it is refused: `drain`), and gives it back. Else what the way before let go would
   answer the user; and with a few pages left, fewer than he asks for, the kernel has nothing to remember.

   Its line, one a way:
     letgo: WAY loaded N KiB; asked: A A A; let go; asked: B, G KiB gone
   (two and dirty: `; one let go; asked: C` before `; let go`), where each answer is `ok` or an errno, and G is by how
   much less is kept of files after the last: what he got was theirs, and not something else that came free. On Linux,
   where a refusal remembers nothing and an open file's pages go too, it says only `letgo: WAY done`. Every wait has an
   end (user/net/low.h). */
#define _GNU_SOURCE
#include "../net/say.h"
#pragma GCC diagnostic ignored "-Wunused-result"
#include "../net/low.h"
#include <sys/stat.h>

#define MIB (1UL << 20)
#define LEFT 4L
#define SIZE (4 * MIB)
static struct { volatile int stage, did, bad, round, answered, err[8], stop; } *S; /* shared with the children */
static const char *WAYS[] = { "read", "byte", "touch", "private", "exit", "run", "two", "dirty", 0 };
static const char *way, *self;
static int is(const char *s) { return !strcmp(way, s); }
static char buf[1 << 18];

static long cached_kb(void)
{
    char b[4096], *q;
    int f = open("/proc/meminfo", O_RDONLY);
    int n = f < 0 ? 0 : read(f, b, sizeof b - 1);
    close(f);
    b[n > 0 ? n : 0] = 0;
    q = strstr(b, "\nCached:");
    return q ? atol(q + 8) : -1;
}

/* Wait until `*w` is `v`, at most `ms`: whether it is. */
static int until(volatile int *w, int v, int ms)
{
    for (long end = now_ms() + ms; *w != v; usleep(1000))
        if (now_ms() > end)
            return 0;
    return 1;
}

/* The one that holds: at stage 1 the pages come, at stage 2 (and 3) it lets go. */
static void holder(void)
{
    int k = 0;
    while (WAYS[k] && strcmp(WAYS[k], way))
        k++;
    char p[32];
    snprintf(p, sizeof p, "/mnt/f%03d", k);
    int f = -1, g = -1, st;
    volatile char *m = 0;
    volatile long sum = 0;
    pid_t c = 0;
    until(&S->stage, 1, 20000);
    if (is("run")) {
        c = fork();
        if (c == 0) {
            execl("/mnt/letgo", "letgo", "wait", (char *)0);
            _exit(9);
        }
        usleep(500000);
        S->bad |= c < 0 || waitpid(c, &st, WNOHANG) != 0;
    } else {
        f = open(p, is("dirty") ? O_RDWR : O_RDONLY);
        S->bad |= f < 0;
        if (is("byte"))
            for (size_t i = 0; i < SIZE; i += PAGE) /* a page here, a page there: no run of them */
                S->bad |= pread(f, buf, 1, (i * 389) % SIZE + 5) != 1;
        else if (is("touch") || is("private") || is("dirty")) {
            m = mmap(0, SIZE, PROT_READ | (is("dirty") ? PROT_WRITE : 0), is("private") ? MAP_PRIVATE : MAP_SHARED, f, 0);
            S->bad |= m == MAP_FAILED;
            for (size_t i = 0; !S->bad && i < SIZE; i += PAGE)
                if (is("dirty"))
                    m[i] = m[i];
                else
                    sum += m[i];
            close(f);
        } else {
            if (is("two"))
                g = open(p, O_RDONLY);
            long n = 0, r;
            while ((r = read(f, buf, sizeof buf)) > 0)
                n += r;
            S->bad |= n != (long)SIZE || (is("two") && g < 0);
        }
    }
    S->did = 1;
    until(&S->stage, 2, 60000);
    if (is("exit") || is("private"))
        _exit(0);
    if (is("run")) {
        kill(c, SIGKILL);
        waitpid(c, &st, 0);
    } else if (is("touch") || is("dirty"))
        munmap((void *)m, SIZE);
    else
        close(f);
    S->did = 2;
    if (is("two") || is("dirty")) {
        until(&S->stage, 3, 20000);
        if (is("two"))
            close(g);
        else
            sync();
        S->did = 3;
    }
    until(&S->stop, 1, 30000);
    _exit(0);
}

/* The one that asks: 64 KiB, touched and given back, each time it is told. */
static void asker(void)
{
    if (setgid(1000) < 0 || setuid(1000) < 0)
        _exit(9);
    for (int k = 1; k < 8 && !S->stop; k++) {
        long end = now_ms() + 60000;
        while (S->round < k && !S->stop && now_ms() < end)
            usleep(1000);
        if (S->round < k)
            break;
        char *m = map(65536, 0);
        S->err[k] = m ? 0 : errno;
        if (m) {
            memset(m, 1, 65536);
            munmap(m, 65536);
        }
        S->answered = k;
    }
    _exit(0);
}

static const char *ask(char *b)
{
    int k = ++S->round;
    if (!until(&S->answered, k, 20000))
        snprintf(b, 32, "nothing");
    else
        snprintf(b, 32, "%s", S->err[k] ? ename(S->err[k]) : "ok");
    return b;
}

static void take_rest(void) { fill(LEFT << 10); }

/* With all memory taken: the last pages of files too. A mapping is refused when it needs more than they are, and leaves
   them; a file in memory takes them one by one. */
static void drain(void)
{
    int f = open("/drain", O_WRONLY | O_CREAT | O_TRUNC, 0600);
    for (int i = 0; i < 4096 && write(f, buf, PAGE) == (long)PAGE; i++)
        ;
    close(f);
    unlink("/drain");
}

static int copy(const char *from, const char *to)
{
    int a = open(from, O_RDONLY), b = open(to, O_WRONLY | O_CREAT | O_TRUNC, 0755), good = a >= 0 && b >= 0;
    long r;
    while (good && (r = read(a, buf, sizeof buf)) > 0)
        good &= write(b, buf, r) == r;
    close(a);
    close(b);
    return good;
}

static char line[200];

/* The way gone once; whether it says something. */
static int once(void)
{
    char a[4][32], b[32];
    int st, tells = 1;
    memset((void *)S, 0, sizeof *S);
    sync();
    fill(0); /* nobody ordinary is there yet to be ended for it */
    drain();
    empty();
    pid_t h = fork(), u;
    if (h == 0)
        holder();
    u = fork();
    if (u == 0)
        asker();
    long had = cached_kb();
    S->stage = 1;
    int good = until(&S->did, 1, 30000) && !S->bad;
    long loaded = cached_kb() - had;
    struct child rest = start(take_rest, 0);
    tell(&rest);
    taken(&rest);
    for (int k = 0; k < 3; k++)
        ask(a[k]);
    int n = snprintf(line, sizeof line, "letgo: %s loaded %ld KiB; asked: %s %s %s", way, good ? loaded : -1, a[0], a[1], a[2]);
    S->stage = 2;
    if (is("exit") || is("private"))
        waitpid(h, &st, 0);
    else
        until(&S->did, 2, 20000);
    if (is("two") || is("dirty")) {
        n += snprintf(line + n, sizeof line - n, "; one let go; asked: %s", ask(a[3]));
        tells = !is("dirty") || strcmp(a[3], "ok");
        S->stage = 3;
        until(&S->did, 3, 20000);
    }
    long before = cached_kb();
    ask(b);
    snprintf(line + n, sizeof line - n, "; let go; asked: %s, %ld KiB gone\n", b, before - cached_kb());
    S->stop = 1;
    finish(&rest);
    if (!is("exit") && !is("private"))
        waitpid(h, &st, 0);
    waitpid(u, &st, 0);
    return tells;
}

int main(int argc, char **argv)
{
    way = argc > 1 ? argv[1] : "";
    self = argv[0];
    if (!strcmp(way, "wait")) {
        for (int i = 0; i < 600; i++)
            usleep(100000);
        return 0;
    }
    if (!on_pax()) {
        say("letgo: %s done\n", way);
        return 0;
    }
    S = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (is("run") && !copy(self, "/mnt/letgo")) {
        say("letgo: run: no program on the disk\n");
        return 1;
    }
    for (int k = 0; k < 3 && !once(); k++)
        ;
    if (is("run"))
        unlink("/mnt/letgo");
    say("%s", line);
    return 0;
}
