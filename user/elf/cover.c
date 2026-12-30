/* cover.c — the kernel counts the pages of a disk's files that would give way for a program; every place that changes the
   count, one after the other. Run as root by a test kernel given `pax.givescheck`: each read of /proc/meminfo then
   compares the count with a look at every file, and a difference stops the kernel by name.

     cover     with an ext2 disk at /mnt that can be written, and files /mnt/f000 to /mnt/f003 of 4 MiB or more
     cover lost   on a test kernel without that word: the count is made wrong on purpose (getppid(GIVES_SPOIL)) while pages
               give way, and the next file that is opened would take it below 0. The kernel says so, once, and goes on;
               letgo.c afterwards shows that refusals are right still

   Its lines:
     cover: STEP available N KiB (+D)  after each step: MemAvailable, and by how much it moved since the step before
     cover: end
   then `testwords: givescheck reads R of a count not 0 S` from the kernel. On another kernel the steps are the same and
   nothing is compared. */
#define _GNU_SOURCE
#include "../net/say.h"
#pragma GCC diagnostic ignored "-Wunused-result"
#include "../net/low.h"
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>

#define GIVES_REPORT 0x5105d101UL
#define GIVES_SPOIL 0x5105d102UL
#define MIB (1UL << 20)
static char buf[1 << 18];
static long last;

static void step(const char *what)
{
    long n = avail_kb(); /* the read that compares */
    say("cover: %s available %ld KiB (%+ld)\n", what, n, n - last);
    last = n;
}
static long pages(int f, long n)
{
    long got = 0;
    for (long i = 0; i < n; i++)
        got += pread(f, buf, 1, i * 8 * 4096L) == 1;
    return got;
}
static void run(int f, size_t n)
{
    lseek(f, 0, SEEK_SET);
    while (n && read(f, buf, n < sizeof buf ? n : sizeof buf) > 0)
        n -= n < sizeof buf ? n : sizeof buf;
}

static int lost(void)
{
    int a = open("/mnt/f000", O_RDONLY);
    step("begin");
    run(a, MIB);
    close(a);
    step("let-go");
    syscall(SYS_getppid, GIVES_SPOIL);
    a = open("/mnt/f000", O_RDONLY); /* its pages do not give way now: 256 fewer than none */
    step("opened");
    close(a);
    step("let-go-again");
    a = open("/mnt/f000", O_RDONLY);
    close(a);
    step("once-more");
    say("cover: lost end\n");
    return 0;
}

int main(int argc, char **argv)
{
    int st;
    if (argc > 1 && !strcmp(argv[1], "lost"))
        return lost();
    if (argc > 1)
        return 0; /* the program on the disk */
    step("begin");
    /* read, in single pages and in runs; one holder, two, none */
    int a = open("/mnt/f000", O_RDONLY), b;
    pages(a, 40);
    step("pages-held");
    b = open("/mnt/f000", O_RDONLY);
    close(a);
    step("one-of-two");
    close(b);
    step("let-go");
    a = open("/mnt/f001", O_RDONLY);
    run(a, 2 * MIB);
    step("run-held");
    close(a);
    step("run-let-go");
    a = open("/mnt/f000", O_RDONLY);
    step("held-again");
    close(a);
    step("let-go-again");
    /* a mapping, private and shared, and its end by exit */
    if (fork() == 0) {
        a = open("/mnt/f002", O_RDONLY);
        volatile char *m = mmap(0, MIB, PROT_READ, MAP_PRIVATE, a, 0);
        close(a);
        for (size_t i = 0; m != MAP_FAILED && i < MIB; i += PAGE)
            (void)m[i];
        _exit(!avail_kb());
    }
    wait(&st);
    step("mapping-ended");
    /* written through a shared mapping: does not give way until it is on the disk */
    a = open("/mnt/w", O_RDWR | O_CREAT | O_TRUNC, 0644);
    memset(buf, 7, sizeof buf);
    for (int i = 0; i < 4; i++)
        write(a, buf, sizeof buf);
    char *w = mmap(0, MIB, PROT_READ | PROT_WRITE, MAP_SHARED, a, 0);
    close(a);
    for (size_t i = 0; w != MAP_FAILED && i < MIB; i += PAGE)
        w[i]++;
    step("dirty-mapped");
    munmap(w, MIB);
    step("dirty-let-go");
    sync();
    step("written");
    a = open("/mnt/w", O_RDWR);
    w = mmap(0, MIB, PROT_READ | PROT_WRITE, MAP_SHARED, a, 0);
    close(a);
    for (size_t i = 0; w != MAP_FAILED && i < MIB / 2; i += PAGE)
        w[i]++;
    sync();
    step("synced-while-mapped");
    munmap(w, MIB);
    sync();
    step("written-again");
    /* cut short, by name and by descriptor, and its name removed: held and not */
    truncate("/mnt/w", 5 * PAGE + 100);
    step("cut-by-name");
    a = open("/mnt/w", O_RDWR);
    pages(a, 1);
    ftruncate(a, 2 * PAGE);
    step("cut-held");
    close(a);
    step("cut-let-go");
    unlink("/mnt/w");
    step("removed");
    a = open("/mnt/u", O_RDWR | O_CREAT | O_TRUNC, 0644);
    write(a, buf, sizeof buf);
    close(a);
    a = open("/mnt/u", O_RDONLY);
    run(a, sizeof buf);
    unlink("/mnt/u");
    step("removed-held");
    close(a);
    step("removed-let-go");
    /* written over while its pages are in memory, and nobody holds it afterwards */
    a = open("/mnt/f001", O_WRONLY);
    pwrite(a, buf, sizeof buf, MIB);
    close(a);
    step("written-over");
    /* a program that runs from the disk */
    int from = open(argv[0], O_RDONLY), to = open("/mnt/true", O_WRONLY | O_CREAT | O_TRUNC, 0755);
    for (long r; (r = read(from, buf, sizeof buf)) > 0;)
        write(to, buf, r);
    close(from);
    close(to);
    pid_t k = fork();
    if (k == 0) {
        execl("/mnt/true", "true", "true", (char *)0);
        _exit(9);
    }
    waitpid(k, &st, 0);
    step(st ? "program-failed" : "program-ended");
    unlink("/mnt/true");
    step("program-removed");
    /* taken by the walk, all but what the next look at /proc/meminfo needs; and the disk let go */
    a = open("/mnt/f003", O_RDONLY);
    run(a, 4 * MIB);
    close(a);
    step("filled");
    fill(512);
    step("all-taken");
    empty();
    step("given-back");
    a = open("/mnt/f003", O_RDONLY);
    run(a, 4 * MIB);
    close(a);
    step("filled-again");
    st = umount2("/mnt", 0);
    step(st ? "not-unmounted" : "unmounted");
    say("cover: end\n");
    syscall(SYS_getppid, GIVES_REPORT);
    return 0;
}
