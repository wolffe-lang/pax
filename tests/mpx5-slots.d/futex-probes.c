/* First process in a diagnostic guest. Reuse the existing raw thread ABI. */
#define main slots_original_main
#include "../../user/elf/slotprobe.c"
#undef main

#define WORKERS 64
#define MISSES 4096
#define REQUIRE(x) do { if (!(x)) { say("PROBE-ERROR line=%d\n", __LINE__); _exit(93); } } while (0)
static _Alignas(4096) int words[1024];
static int release_pipe[2];
static int outcome[WORKERS];
static int phase;
static long wait_bit(int i) { return phase == 3 ? 1L << (i % 2) : 1; }
static int *word_for(int i) { return words + (phase == 1 ? i : 0); }

/* No libc on a worker. Keep each worker alive until the last measurement;
   a child-tid wake is not part of the measured wake operation. */
static int worker(void *arg) {
    int i = (int)(long)arg;
    long r = 0;
    if (phase != 0) r = raw6(SYS_futex, (long)word_for(i), FUTEX_WAIT_BITSET | FUTEX_PRIVATE_FLAG,
                              0, 0, 0, wait_bit(i));
    __atomic_store_n(&outcome[i], r == 0 ? 1 : -1, __ATOMIC_RELEASE);
    char c;
    long n = raw6(SYS_read, release_pipe[0], (long)&c, 1, 0, 0, 0);
    __atomic_store_n(&outcome[i], n == 1 && r == 0 ? 2 : -2, __ATOMIC_RELEASE);
    raw6(SYS_exit, 0, 0, 0, 0, 0, 0);
    return 0;
}

typedef unsigned long U;
struct sample { U counts[4], state[4], order[64]; };
static void extract(char *s, const char *name, U *dst, int count) {
    char *p = strstr(s, name);
    REQUIRE(p != NULL);
    p += strlen(name);
    for (int i = 0; i < count; ++i) {
        REQUIRE(*p == ' ' && p[1] >= '0' && p[1] <= '9');
        dst[i] = strtoul(p + 1, &p, 10);
    }
    REQUIRE(*p == '\n');
}
static struct sample snapshot(void) {
    struct sample a;
    char page[4097];
    int fd = open("/proc/pax-cpus", O_RDONLY);
    REQUIRE(fd >= 0);
    size_t n = 0;
    for (;;) {
        ssize_t r = read(fd, page + n, sizeof(page) - 1 - n);
        REQUIRE(r >= 0);
        if (!r) break;
        n += (size_t)r;
        REQUIRE(n < 4096);
    }
    close(fd); page[n] = 0;
    REQUIRE(strstr(page,"\nactive 4\n") && !strstr(page,"\nmore "));
    extract(page, "\nfutex-work", a.counts, 4);
    extract(page, "\nfutex-state", a.state, 4);
    extract(page, "\nfutex-order", a.order, WORKERS);
    return a;
}
static struct sample barrier(int sleeping, int pipes) {
    long end = now_ns() + 5000000000L;
    for (;;) {
        struct sample a = snapshot();
        if (a.state[1] == (U)sleeping && a.state[2] == (U)pipes) return a;
        REQUIRE(now_ns() < end);
        nap(1);
    }
}
static long wake(int *w, long n, long bits) {
    return raw6(SYS_futex, (long)w, FUTEX_WAKE_BITSET | FUTEX_PRIVATE_FLAG, n, 0, 0, bits);
}
static void report(int part, struct sample a, struct sample b, int calls, int hits, int start, int step) {
    REQUIRE(a.state[0] >= WORKERS && a.state[0] == b.state[0]);
    REQUIRE(b.counts[0] - a.counts[0] == (U)calls && b.counts[1] - a.counts[1] == (U)hits);
    for (int i = 0; i < hits; ++i) {
        int slot = start + step*i;
        REQUIRE(b.order[(a.counts[1] + i) % WORKERS] == (U)tids[slot]);
    }
    say("FX-WORK phase=%d part=%d high=%lu calls=%d wakes=%d scans=%lu visits=%lu peak=%lu live=%lu order=ok\n",
        phase, part, b.state[0], calls, hits, b.counts[2]-a.counts[2], b.counts[3]-a.counts[3], b.state[3], b.state[1]);
}
static void run_phase(void) {
    REQUIRE(pipe(release_pipe) == 0);
    for (int i=0; i<WORKERS; ++i) {
        outcome[i]=0; tids[i]=-1;
        int id=clone(worker,stacks+(i+1)*TSTACK,TFLAGS,(void *)(long)i,(pid_t *)&tids[i],0,(pid_t *)&tids[i]);
        REQUIRE(id>0 && tids[i]==id);
        /* Confirm the state after each park to pin the actual insertion order. */
        barrier(phase ? i+1 : 0, phase ? 0 : i+1);
    }
    struct sample a=barrier(phase ? WORKERS : 0,phase ? 0 : WORKERS);
    if (phase < 2) {
        for (int i=0;i<MISSES;i++) REQUIRE(wake(words+255,1,1)==0);
        struct sample b=snapshot();
        report(0,a,b,MISSES,0,0,1);
        if (phase==1) {
            for (int i=0;i<WORKERS;i++) REQUIRE(wake(word_for(i),1,1)==1);
            report(1,b,snapshot(),WORKERS,WORKERS,0,1);
        }
    } else if (phase==2) {
        REQUIRE(wake(words,INT_MAX,1)==WORKERS);
        report(0,a,snapshot(),1,WORKERS,0,1);
    } else {
        REQUIRE(wake(words,32,2)==32);
        struct sample b=snapshot();
        report(0,a,b,1,32,1,2);
        REQUIRE(wake(words,32,1)==32);
        report(1,b,snapshot(),1,32,0,2);
    }
    barrier(0,WORKERS);
    for (int i=0;i<WORKERS;i++) REQUIRE(__atomic_load_n(&outcome[i],__ATOMIC_ACQUIRE)==1);
    char tokens[WORKERS]={0};
    REQUIRE(write(release_pipe[1],tokens,sizeof tokens)==WORKERS);
    long end=now_ns()+10000000000L;
    for (int i=0;i<WORKERS;i++) {
        while (__atomic_load_n(&tids[i],__ATOMIC_ACQUIRE)) { REQUIRE(now_ns()<end); nap(1); }
        REQUIRE(__atomic_load_n(&outcome[i],__ATOMIC_ACQUIRE)==2);
    }
    close(release_pipe[0]);close(release_pipe[1]);
    say("FX-JOIN phase=%d workers=64\n",phase);
}
int main(void) {
    stacks=mmap(NULL,WORKERS*TSTACK,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    REQUIRE(stacks!=MAP_FAILED);
    for (phase=0;phase<4;phase++) run_phase();
    say("FX-DONE workers=256\n");
    return 0;
}
