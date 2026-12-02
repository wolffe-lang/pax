/* tests/mpx6-smp.d/bench.c: SMP-BUILD's batches (the processor census's baseline, again), and the Linux bar's
 * (notes/linux-bar.md). One job, then JOBS at once, three interleaved rounds, each job the pinned den's real pack and
 * index construction (`pack-objects --window=0`) over 2 MiB of incompressible objects in a repository of its own
 * (tests/mpx6-smp.d/fixture.py). The host times each batch from its BENCH BEGIN and END lines
 * (tests/mpx6-smp.d/build.py, the census's method); the END line also carries the guest's own wall from the TSC
 * (calibrated against CLOCK_MONOTONIC over 300 ms) and the TSC ticks themselves, the children's CPU time and peak RSS.
 * Every pack and index is named with its stored trailer; rows.py holds them to the host oracle.
 * On a test kernel (tests/mpx6-smp's SMP_BUILD_KERNEL=test) /proc/pax-klock holds the kernel lock's ledger: it is read
 * just before each batch's BEGIN line and just after its END line, and both reads are printed after the END line
 * (BENCH KLOCK blocks), outside the host's timing; rows.py prints the batches' spin and holds. On a shipped kernel the
 * file is one line and nothing more is printed.
 *
 *   /bin/bench [JOBS|auto [WORKLOADS]]
 *
 * JOBS is 1 to 16 (4 by default); `auto` is the processors sched_getaffinity gives, or 4 if fewer (so one processor's
 * batches are 1 and 4, the serial control). The fixture's repositories for a batch of J are /bench/rR-jM-K, K < J,
 * M the set the fixture wrote to /bench/set (4 when there is no such file: SMP-BUILD's own fixture). WORKLOADS is a
 * comma list, `build` by default; each round runs each in that order, one worker and then JOBS (JOBS/2 pairs for the
 * pair mixes):
 *   build   den, as above
 *   null    fork, exec /bin/lbtrue (it exits 0 at once), wait: the timed window's own cost
 *   spin, spawn, pipe, futex, mem0, mem10, mem100   /bin/mix MODE (mix.c), its exit status its own check
 * A mix's lines are tagged ` mix=W`; after its END, `MIX OK round=R jobs=J mix=W`, or `MIX BAD … status=0xS` for the
 * first worker that did not exit 0. Nothing is printed between a BEGIN and its END.
 */
#include <sys/types.h>
#include <sys/wait.h>
#include <sys/resource.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dirent.h>
#include <time.h>

#define MAXJOBS 16
#define NR_SCHED_GETAFFINITY 204 /* x86-64 Linux's number, which PAX answers too */

static void fail(const char *why) { perror(why); exit(2); }
static unsigned long rdtsc(void) { unsigned lo, hi; __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi)); return lo | (unsigned long)hi << 32; }
static unsigned long mono_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000000ul + t.tv_nsec; }
static unsigned long tsc_hz = 1;
static int set_size = 4;

static void child(const char *dir) {
    if (chdir(dir)) fail("chdir");
    int in = open("list", O_RDONLY);
    if (in < 0 || dup2(in, 0) < 0) fail("input");
    close(in);
    char *args[] = { "/bin/den", "pack-objects", "--window=0", ".git/objects/pack/pack", 0 };
    execv(args[0], args);
    fail("exec");
}
static void exec_or_die(char *const args[]) {
    execv(args[0], args);
    _exit(127);
}
static void identity(const char *dir) {
    char path[256];
    snprintf(path, sizeof path, "%.63s/.git/objects/pack", dir);
    DIR *d = opendir(path);
    if (!d) fail("opendir");
    struct dirent *e;
    int files = 0;
    while ((e = readdir(d))) {
        size_t n = strlen(e->d_name);
        if (n < 5 || (strcmp(e->d_name + n - 4, ".idx") && strcmp(e->d_name + n - 5, ".pack"))) continue;
        char file[512];
        snprintf(file, sizeof file, "%s/%s", path, e->d_name);
        int fd = open(file, O_RDONLY);
        unsigned char digest[20];
        if (fd < 0 || lseek(fd, -20, SEEK_END) < 0 || read(fd, digest, 20) != 20) fail("trailer");
        close(fd);
        printf("OUTPUT %s %s trailer-sha1=", dir, e->d_name);
        for (int k = 0; k < 20; k++) printf("%02x", digest[k]);
        puts("");
        files++;
    }
    closedir(d);
    if (files != 2) fail("pack pair");
}
static char kl_before[16384], kl_after[16384];
static int klock_read(char *b) {
    int fd = open("/proc/pax-klock", O_RDONLY);
    size_t n = 0;
    if (fd < 0) { b[0] = 0; return 0; }
    for (;;) {
        ssize_t k = read(fd, b + n, sizeof kl_before - 1 - n);
        if (k <= 0) break;
        n += (size_t)k;
        if (n >= sizeof kl_before - 1) break;
    }
    close(fd);
    b[n] = 0;
    return strncmp(b, "klock-ledger tsc ", 17) == 0;
}
static void klock_print(int round, int j, const char *at, const char *b) {
    printf("BENCH KLOCK round=%d jobs=%d at=%s begin\n", round, j, at);
    fputs(b, stdout);
    printf("BENCH KLOCK round=%d jobs=%d at=%s end\n", round, j, at);
}
static void active(void) {
    char b[4096];
    int fd = open("/proc/pax-cpus", O_RDONLY);
    ssize_t n = fd < 0 ? -1 : read(fd, b, sizeof b - 1);
    if (fd >= 0) close(fd);
    if (n <= 0) { puts("BENCH ACTIVE -"); return; }
    b[n] = 0;
    char *a = strstr(b, "\nactive ");
    printf("BENCH ACTIVE %ld\n", a ? strtol(a + 8, 0, 10) : -1L);
}
/* the processors this process may run on, counted from sched_getaffinity's mask (both kernels answer it) */
static int affinity(void) {
    unsigned long mask[16];
    memset(mask, 0, sizeof mask);
    long r = syscall(NR_SCHED_GETAFFINITY, 0L, (long)sizeof mask, mask);
    if (r <= 0) return -1;
    int n = 0;
    for (long i = 0; i < r / (long)sizeof mask[0]; i++) n += __builtin_popcountl(mask[i]);
    return n;
}
static void cpus(void) {
    char b[256];
    int fd = open("/sys/devices/system/cpu/online", O_RDONLY);
    ssize_t n = fd < 0 ? -1 : read(fd, b, sizeof b - 1);
    if (fd >= 0) close(fd);
    if (n <= 0) strcpy(b, "-");
    else { b[n] = 0; b[strcspn(b, "\n")] = 0; }
    printf("BENCH CPUS online=%s affinity=%d\n", b, affinity());
}

static const char *const known[] = { "build", "null", "spin", "spawn", "pipe", "futex", "mem0", "mem10", "mem100" };
static int is_pair(const char *w) { return !strcmp(w, "pipe") || !strcmp(w, "futex"); }

static void batch(int round, const char *w, int j) {
    pid_t p[MAXJOBS];
    char dirs[MAXJOBS][64];
    int build = !strcmp(w, "build");
    int ledger = build && klock_read(kl_before);
    if (build) printf("BENCH BEGIN round=%d jobs=%d\n", round, j);
    else printf("BENCH BEGIN round=%d jobs=%d mix=%s\n", round, j, w);
    if (build && round == 1 && j > 1) puts("hook: a ledger read"); /* the plant: a line inside the window */
    unsigned long s = rdtsc();
    for (int i = 0; i < j; i++) {
        if (build) {
            if (j == 1) snprintf(dirs[i], sizeof dirs[i], "/bench/r%d-j1-0", round);
            else snprintf(dirs[i], sizeof dirs[i], "/bench/r%d-j%d-%d", round, set_size, i);
        }
        p[i] = fork();
        if (p[i] < 0) fail("fork");
        if (!p[i]) {
            if (build) child(dirs[i]);
            if (!strcmp(w, "null")) { char *a[] = { "/bin/lbtrue", 0 }; exec_or_die(a); }
            char *a[] = { "/bin/mix", (char *)w, 0 };
            exec_or_die(a);
        }
    }
    long user = 0, sys = 0, rss = 0;
    int badst = -1;
    for (int i = 0; i < j; i++) {
        int status;
        struct rusage r;
        if (wait4(p[i], &status, 0, &r) != p[i]) fail("wait4");
        if (build && (!WIFEXITED(status) || WEXITSTATUS(status))) fail("child");
        if (!build && badst < 0 && (!WIFEXITED(status) || WEXITSTATUS(status))) badst = status;
        user += r.ru_utime.tv_sec * 1000000 + r.ru_utime.tv_usec;
        sys += r.ru_stime.tv_sec * 1000000 + r.ru_stime.tv_usec;
        if (r.ru_maxrss > rss) rss = r.ru_maxrss;
    }
    unsigned long ticks = rdtsc() - s;
    unsigned long wall = ticks / (tsc_hz / 1000000);
    printf("BENCH END round=%d jobs=%d%s%s user_us=%ld sys_us=%ld maxrss_kib=%ld guest_wall_us=%lu ticks=%lu\n",
           round, j, build ? "" : " mix=", build ? "" : w, user, sys, rss, wall, ticks);
    if (ledger && klock_read(kl_after)) {
        klock_print(round, j, "before", kl_before);
        klock_print(round, j, "after", kl_after);
    }
    if (build) for (int i = 0; i < j; i++) identity(dirs[i]);
    else if (badst < 0) printf("MIX OK round=%d jobs=%d mix=%s\n", round, j, w);
    else printf("MIX BAD round=%d jobs=%d mix=%s status=0x%x\n", round, j, w, (unsigned)badst);
}

int main(int argc, char **argv) {
    setvbuf(stdout, 0, _IONBF, 0);
    int jobs = 4;
    if (argc > 1 && !strcmp(argv[1], "auto")) { int n = affinity(); jobs = n < 4 ? 4 : n; }
    else if (argc > 1) jobs = atoi(argv[1]);
    if (jobs < 1 || jobs > MAXJOBS) { fprintf(stderr, "bench: JOBS is 1 to %d or auto, not %s\n", MAXJOBS, argv[1]); return 2; }
    char sb[32];
    int sf = open("/bench/set", O_RDONLY);
    ssize_t sn = sf < 0 ? -1 : read(sf, sb, sizeof sb - 1);
    if (sf >= 0) close(sf);
    if (sn > 0) { sb[sn] = 0; set_size = atoi(sb); }
    char list[256];
    snprintf(list, sizeof list, "%s", argc > 2 ? argv[2] : "build");
    const char *works[16];
    int nw = 0, build = 0;
    for (char *t = strtok(list, ","); t && nw < 16; t = strtok(0, ",")) {
        int ok = 0;
        for (size_t k = 0; k < sizeof known / sizeof known[0]; k++) ok |= !strcmp(t, known[k]);
        if (!ok) { fprintf(stderr, "bench: no workload %s\n", t); return 2; }
        build |= !strcmp(t, "build");
        works[nw++] = t;
    }
    if (build && jobs > set_size) { fprintf(stderr, "bench: the fixture holds batches of %d, not %d\n", set_size, jobs); return 2; }
    unsigned long a = mono_ns(), b, c;
    do { b = mono_ns(); } while (b == a);
    unsigned long t0 = rdtsc();
    do { c = mono_ns(); } while (c < b + 300000000ul);
    tsc_hz = (rdtsc() - t0) * 1000000000ul / (c - b);
    printf("BENCH TSC-HZ %lu\n", tsc_hz);
    active();
    cpus();
    printf("BENCH PLAN jobs=%d set=%d workloads=", jobs, set_size);
    for (int i = 0; i < nw; i++) printf("%s%s", i ? "," : "", works[i]);
    puts("");
    for (int round = 0; round < 3; round++)
        for (int i = 0; i < nw; i++) {
            int j = is_pair(works[i]) ? (jobs / 2 > 1 ? jobs / 2 : 1) : jobs;
            batch(round, works[i], 1);
            if (j > 1) batch(round, works[i], j);
        }
    active();
    puts("BENCH DONE");
    return 0;
}
