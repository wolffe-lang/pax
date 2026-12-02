/* tests/mpx6-smp.d/mix.c: one worker of the Linux bar's mixes (notes/linux-bar.md), run by bench.c as
 * `/bin/mix MODE`. A fixed amount of work, the same on every kernel, checked; it prints nothing (bench's timed window
 * holds no line), and its exit status is the check: 0 right, 3 a check failed, 2 a call failed, 64 a usage error.
 *   spin    an integer loop over a 64 KiB buffer, two multiply chains, no system call: the machine's own floor
 *   spawn   fork, exec /bin/lbtrue, wait; SPAWNS times, each child's status 0
 *   pipe    two processes passing one byte over two pipes, ROUNDTRIPS round trips, each byte one more than the last
 *   futex   two threads of this process handing a futex word back and forth, ROUNDTRIPS times
 *   memP    mmap 1 MiB anonymous, write a stamp to P% of its pages (every page, every tenth, none), munmap; the last
 *           time the stamps are read back and an untouched page reads zero
 */
#include <sys/types.h>
#include <sys/wait.h>
#include <sys/mman.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SPIN_PASSES 30000
#define SPAWNS 200
#define ROUNDTRIPS 5000
#define MEM0 2000
#define MEM10 1000
#define MEM100 500
#define REGION (1L << 20)
#define PAGE 4096L
#define NR_FUTEX 202 /* x86-64 */
#define FUTEX_WAIT_PRIVATE 128
#define FUTEX_WAKE_PRIVATE 129

static uint64_t buf[8192];

static int spin(void) {
    uint64_t a = 0x9e3779b97f4a7c15ull, b = 0xc2b2ae3d27d4eb4full;
    for (int i = 0; i < 8192; i++) buf[i] = (uint64_t)i * 0x100000001b3ull;
    for (int p = 0; p < SPIN_PASSES; p++)
        for (int i = 0; i < 8192; i += 2) {
            a = (a ^ buf[i]) * 0x100000001b3ull;
            b = (b ^ buf[i + 1]) * 0x100000001b3ull;
        }
    volatile uint64_t sink = a ^ b;
    return sink == 0 ? 3 : 0;
}

static int spawn(void) {
    for (int i = 0; i < SPAWNS; i++) {
        pid_t p = fork();
        if (p < 0) return 2;
        if (!p) {
            char *args[] = { "/bin/lbtrue", 0 };
            execv(args[0], args);
            _exit(127);
        }
        int st;
        if (waitpid(p, &st, 0) != p) return 2;
        if (!WIFEXITED(st) || WEXITSTATUS(st)) return 3;
    }
    return 0;
}

static int pipes(void) {
    int to[2], back[2];
    if (pipe(to) || pipe(back)) return 2;
    pid_t p = fork();
    if (p < 0) return 2;
    if (!p) {
        close(to[1]);
        close(back[0]);
        unsigned char c;
        for (;;) {
            ssize_t n = read(to[0], &c, 1);
            if (n == 0) _exit(0);
            if (n != 1) _exit(2);
            c++;
            if (write(back[1], &c, 1) != 1) _exit(2);
        }
    }
    close(to[0]);
    close(back[1]);
    unsigned char c = 0, d;
    for (int i = 0; i < ROUNDTRIPS; i++) {
        if (write(to[1], &c, 1) != 1 || read(back[0], &d, 1) != 1) return 2;
        if (d != (unsigned char)(c + 1)) return 3;
        c = d;
    }
    close(to[1]);
    int st;
    if (waitpid(p, &st, 0) != p) return 2;
    return WIFEXITED(st) && WEXITSTATUS(st) == 0 ? 0 : 3;
}

static int word; /* 1: the partner's turn, 2: this thread's */
static long futex(int *w, int op, int val) { return syscall(NR_FUTEX, w, (long)op, (long)val, 0L, 0L, 0L); }
static void *partner(void *x) {
    for (int i = 0; i < ROUNDTRIPS; i++) {
        int v;
        while ((v = __atomic_load_n(&word, __ATOMIC_ACQUIRE)) != 1) futex(&word, FUTEX_WAIT_PRIVATE, v);
        __atomic_store_n(&word, 2, __ATOMIC_RELEASE);
        futex(&word, FUTEX_WAKE_PRIVATE, 1);
    }
    return x;
}
static int futexes(void) {
    pthread_t t;
    if (pthread_create(&t, 0, partner, 0)) return 2;
    for (int i = 0; i < ROUNDTRIPS; i++) {
        __atomic_store_n(&word, 1, __ATOMIC_RELEASE);
        futex(&word, FUTEX_WAKE_PRIVATE, 1);
        int v;
        while ((v = __atomic_load_n(&word, __ATOMIC_ACQUIRE)) != 2) futex(&word, FUTEX_WAIT_PRIVATE, v);
    }
    return pthread_join(t, 0) ? 2 : 0;
}

static int mem(int pct) {
    int times = pct == 0 ? MEM0 : pct == 10 ? MEM10 : MEM100;
    int step = pct == 100 ? 1 : pct == 10 ? 10 : 0;
    for (int i = 0; i < times; i++) {
        unsigned char *p = mmap(0, REGION, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (p == MAP_FAILED) return 2;
        if (step)
            for (long k = 0; k < REGION / PAGE; k += step) *(volatile uint64_t *)(p + k * PAGE) = (uint64_t)i ^ (uint64_t)k;
        if (i == times - 1) {
            if (step)
                for (long k = 0; k < REGION / PAGE; k += step)
                    if (*(volatile uint64_t *)(p + k * PAGE) != ((uint64_t)i ^ (uint64_t)k)) return 3;
            if (pct != 100 && *(volatile uint64_t *)(p + REGION - PAGE + 8) != 0) return 3; /* page 255: never touched */
        }
        if (munmap(p, REGION)) return 2;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 2) return 64;
    const char *m = argv[1];
    if (!strcmp(m, "spin")) return spin();
    if (!strcmp(m, "spawn")) return spawn();
    if (!strcmp(m, "pipe")) return pipes();
    if (!strcmp(m, "futex")) return futexes();
    if (!strcmp(m, "mem0")) return mem(0);
    if (!strcmp(m, "mem10")) return mem(10);
    if (!strcmp(m, "mem100")) return mem(100);
    return 64;
}
