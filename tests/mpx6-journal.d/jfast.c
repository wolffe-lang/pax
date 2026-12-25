/* JOURNAL-FAST's probe (tests/mpx6-journal.d/jfast.py): Linux ABI calls only, run as init on a kernel with the
   wake answer. It mounts /dev/vda, an ext3 volume, at /a; starts `cpus` - 1 threads, each sending empty private futex
   wakes (answered before the kernel lock) until told to stop; and makes `rounds` directories itself, each followed by
   `spin` ticks of the TSC with no system call. PAX accepts sched_setaffinity and ignores it, so nothing is pinned:
   the scheduler places the threads, and where each ran (CPUID leaf 1's initial APIC ID, read outside the timed and
   the storm's loops) is reported, never judged. A directory
   is a new directory block and inode, so the running transaction reaches HIGH every few dozen; the boundary then
   due is served by the next locked call's entry. With the journal veto (kernel/jdue) that is the next refused wake,
   at once; without it, the next directory, a spin later. After the rounds: the wakers stopped, then
   /proc/pax-cpus' `journal due-longest` and `fast` lines and the rounds made, as `JF <name>=<n>` lines, `JF DONE`.
   /case gives `rounds=`, `spin=` and `cpus=` (the boot's processors, from the runner: glibc's own count reads files
   PAX may not have). */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <linux/futex.h>

static volatile int stop, word;
static volatile unsigned long wakes[64 * 8];
static volatile unsigned apic0[64], apic1[64];

static void fact(const char *name, long value) {
    printf("JF %s=%ld\n", name, value);
    fflush(stdout);
}
static void done(void) {
    puts("JF DONE");
    fflush(stdout);
    for (;;) pause(); /* The runner cuts power. */
}
static unsigned long rdtsc(void) {
    unsigned lo, hi;
    __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi));
    return ((unsigned long)hi << 32) | lo;
}
/* CPUID leaf 1's initial APIC ID: the processor this thread is on now (a VM exit: never inside a timed loop) */
static unsigned apic_id(void) {
    unsigned a = 1, b, c = 0, d;
    __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
    return (b >> 24) & 0xff;
}
static void *waker(void *arg) {
    long k = (long)arg;
    apic0[k] = apic_id();
    while (!stop) {
        syscall(SYS_futex, &word, FUTEX_WAKE_PRIVATE, 1, NULL, NULL, 0);
        wakes[k * 8]++;
    }
    apic1[k] = apic_id();
    return NULL;
}
/* the number after ` name ` on the /proc/pax-cpus line beginning `head`; -1 without it */
static long field(const char *head, const char *name) {
    static char buf[16384];
    int fd = open("/proc/pax-cpus", O_RDONLY);
    if (fd < 0) return -1;
    long n = 0, r;
    while (n < (long)sizeof buf - 1 && (r = read(fd, buf + n, sizeof buf - 1 - n)) > 0) n += r;
    close(fd);
    buf[n] = 0;
    for (char *line = buf; line && *line; line = strchr(line, '\n') ? strchr(line, '\n') + 1 : NULL) {
        if (strncmp(line, head, strlen(head))) continue;
        char *end = strchr(line, '\n');
        char *at = strstr(line, name);
        if (!at || (end && at > end)) return -1;
        return strtol(at + strlen(name), NULL, 10);
    }
    return -1;
}
static long number(const char *text, const char *key, long fallback) {
    const char *at = strstr(text, key);
    return at ? strtol(at + strlen(key), NULL, 10) : fallback;
}
int main(void) {
    char words[256] = {0};
    int cf = open("/case", O_RDONLY);
    if (cf >= 0) { if (read(cf, words, sizeof words - 1) < 0) words[0] = 0; close(cf); }
    long rounds = number(words, "rounds=", 600), spin_ticks = number(words, "spin=", 5);
    long cpus = number(words, "cpus=", 4);
    if (cpus < 2) cpus = 2;
    if (cpus > 64) cpus = 64;
    mkdir("/a", 0755);
    if (mount("/dev/vda", "/a", "ext3", 0, NULL) != 0) {
        fact("mount-errno", errno);
        done();
    }
    /* the TSC's ticks: 10 ms a tick, measured against CLOCK_MONOTONIC over 100 ms */
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    unsigned long c0 = rdtsc();
    do clock_gettime(CLOCK_MONOTONIC, &t1); while ((t1.tv_sec - t0.tv_sec) * 1000000000L + (t1.tv_nsec - t0.tv_nsec) < 100000000L);
    unsigned long per_tick = (rdtsc() - c0) / 10;
    pthread_t th[64];
    for (long k = 1; k < cpus; k++) pthread_create(&th[k], NULL, waker, (void *)k);
    long before = field("fast answers", " veto ");
    long made = 0, moves = 0;
    unsigned first = apic_id(), last = first;
    char path[64];
    for (long i = 0; i < rounds; i++) {
        unsigned now = apic_id();
        if (now != last) moves++;
        last = now;
        snprintf(path, sizeof path, "/a/d%ld", i);
        if (mkdir(path, 0755) == 0) made++;
        unsigned long end = rdtsc() + per_tick * (unsigned long)spin_ticks;
        while (rdtsc() < end) {}
    }
    stop = 1;
    for (long k = 1; k < cpus; k++) pthread_join(th[k], NULL);
    unsigned long sent = 0;
    for (long k = 1; k < cpus; k++) sent += wakes[k * 8];
    fact("cpus", cpus);
    fact("rounds", made);
    fact("spin-ticks", spin_ticks);
    fact("wakes", (long)sent);
    fact("answers", field("fast answers", " wakes "));
    fact("refused-veto", field("fast answers", " veto ") - before);
    fact("due-longest", field("journal due-longest", " due-longest "));
    fact("due-now", field("journal due-longest", " due-now "));
    /* where the threads ran (reported): distinct APIC IDs among the wakers at their start, wakers that started on the
       directory maker's first processor, wakers that ended elsewhere, and the maker's moves between rounds */
    int seen[256] = {0};
    long distinct = 0, shared = 0, moved = 0;
    for (long k = 1; k < cpus; k++) {
        if (!seen[apic0[k] & 0xff]++) distinct++;
        if (apic0[k] == first) shared++;
        if (apic1[k] != apic0[k]) moved++;
    }
    fact("waker-cpus", distinct);
    fact("waker-shared", shared);
    fact("waker-moved", moved);
    fact("maker-moves", moves);
    done();
}
