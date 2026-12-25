/* First process in a diagnostic guest. Reuse the existing raw thread ABI. */
#define main slots_original_main
#include "../../user/elf/slotprobe.c"
#undef main

#define WORKERS 64
#define MISSES 4096
#define FX_STACK 65536 /* room for the interrupted worker’s signal frame */
#define REQUIRE(x) do { if (!(x)) { say("PROBE-ERROR line=%d\n", __LINE__); _exit(93); } } while (0)
static _Alignas(8192) int words[2048]; /* two pages: phase 4's pair is words[1] and words[1024] */
static int release_pipe[2];
static int outcome[WORKERS];
static int phase;
static long wait_bit(int i) { return phase == 3 ? 1L << (i % 2) : 1; }
static int fx_mixed; /* phase 7: the private word that shares the shared word 0's bucket */
static int *word_for(int i) {
    return words + (phase == 1 ? i : phase == 4 ? (i % 2 ? 1 : 1024) : phase == 7 ? (i % 2 ? fx_mixed : 0) : 0);
}

/* No libc on a worker. Keep each worker alive until the last measurement;
   a child-tid wake is not part of the measured wake operation. */
static int worker(void *arg) {
    int i = (int)(long)arg;
    long r = 0;
    int tag = phase == 7 && i % 2 == 0 ? 0 : FUTEX_PRIVATE_FLAG;
    if (phase != 0) r = raw6(SYS_futex, (long)word_for(i), FUTEX_WAIT_BITSET | tag, 0, 0, 0, wait_bit(i));
    if (phase == 5) r = r == -EINTR ? 0 : -1;
    __atomic_store_n(&outcome[i], r == 0 ? 1 : -1, __ATOMIC_RELEASE);
    char c;
    long n = raw6(SYS_read, release_pipe[0], (long)&c, 1, 0, 0, 0);
    __atomic_store_n(&outcome[i], n == 1 && r == 0 ? 2 : -2, __ATOMIC_RELEASE);
    raw6(SYS_exit, 0, 0, 0, 0, 0, 0);
    return 0;
}

typedef unsigned long U;
struct sample { U counts[4], state[5], order[64], check[6]; };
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
    extract(page, "\nfutex-state", a.state, 5);
    extract(page, "\nfutex-order", a.order, WORKERS);
    extract(page, "\nfutex-check", a.check, 6);
    REQUIRE(a.check[2] == 5 && a.check[3] == 1022);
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
/* The bucket of private word words[i]'s key (its address | 1), kernel/sched's futex_bucket over 1024 slots. */
static U private_bucket(int i) {
    U key = (U)(words + i) | 1, w = key >> 2;
    U mix = w ^ (w >> 10) ^ (w >> 20) ^ (w >> 30) ^ (w >> 40) ^ (w >> 50) ^ (w >> 60);
    return (mix ^ (key & 1)) & 1023;
}
/* Phase 7: a private word of the second page whose key lands in shared word 0's bucket (the stage reports it once
   worker 0 waits there). A page's 1024 words cover every bucket once, so one is always found; none is unexposed. */
static void find_mixed(void) {
    struct sample z = snapshot();
    fx_mixed = 0;
    for (int i = 1024; i < 2048 && !fx_mixed; i++) if (private_bucket(i) == z.state[4]) fx_mixed = i;
    if (!fx_mixed) { say("FX-MIXED unexposed bucket=%lu\n", z.state[4]); REQUIRE(0); }
    say("FX-MIXED word=%d bucket=%lu\n", fx_mixed, z.state[4]);
}
static void run_phase(void) {
    REQUIRE(pipe(release_pipe) == 0);
    for (int i=0; i<WORKERS; ++i) {
        outcome[i]=0; tids[i]=-1;
        int id=clone(worker,stacks+(i+1)*FX_STACK,TFLAGS,(void *)(long)i,(pid_t *)&tids[i],0,(pid_t *)&tids[i]);
        REQUIRE(id>0 && tids[i]==id);
        /* Confirm the state after each park to pin the actual insertion order. */
        barrier(phase ? i+1 : 0, phase ? 0 : i+1);
        if (phase == 7 && i == 0) find_mixed();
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
    } else if (phase==3) {
        REQUIRE(wake(words,32,2)==32);
        struct sample b=snapshot();
        report(0,a,b,1,32,1,2);
        REQUIRE(wake(words,32,1)==32);
        report(1,b,snapshot(),1,32,0,2);
    } else if (phase == 7) {
        /* Shared word 0 and private word fx_mixed share a bucket (found above): the mixed list of two kinds of key,
           with phase 4's key, zero quota and prefix tests and its arithmetic. */
        int *p = words + fx_mixed;
        REQUIRE(wake(p,0,1)==0);
        struct sample z=snapshot();
        REQUIRE(z.state[3]==0 && z.state[1]==WORKERS);
        REQUIRE(wake(p,3,1)==3);
        struct sample b=snapshot();
        REQUIRE(b.check[4]-z.check[4]==3);
        report(0,z,b,1,3,1,2);
        REQUIRE(wake(p,29,1)==29);
        struct sample c=snapshot();
        report(1,b,c,1,29,7,2);
        REQUIRE(raw6(SYS_futex,(long)words,FUTEX_WAKE,32,0,0,0)==32);
        report(2,c,snapshot(),1,32,0,2);
    } else {
        /* Private words 1 and 1024 share a bucket: a private key is
           its address, and those two addresses' key words
           differ by 0x401, which the bucket's fold cancels. Test the
           key, a zero quota and a prefix in that mixed list. */
        REQUIRE(wake(words+1,0,1)==0);
        struct sample z=snapshot();
        REQUIRE(z.state[3]==0 && z.state[1]==WORKERS);
        REQUIRE(raw6(SYS_futex,(long)words,FUTEX_REQUEUE,1,0,(long)(words+1),0)==-ENOSYS);
        REQUIRE(wake(words+1,3,1)==3);
        struct sample b=snapshot();
        REQUIRE(b.check[4]-z.check[4]==3);
        report(0,z,b,1,3,1,2);
        REQUIRE(wake(words+1,29,1)==29);
        struct sample c=snapshot();
        report(1,b,c,1,29,7,2);
        REQUIRE(raw6(SYS_futex,(long)(words+1024),FUTEX_WAKE|FUTEX_PRIVATE_FLAG,32,0,0,0)==32);
        report(2,c,snapshot(),1,32,0,2);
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
static volatile sig_atomic_t fx_signal_seen;
static void note(int sig) { if (sig==SIGUSR1) fx_signal_seen=1; }
static void spawn_one(int i, int (*fn)(void *)) {
    outcome[i]=0;
    tids[i]=-1;
    int id=clone(fn,stacks+(i+1)*FX_STACK,TFLAGS,(void *)(long)i,(pid_t *)&tids[i],0,(pid_t *)&tids[i]);
    REQUIRE(id>0 && tids[i]==id);
}
static void join_one(int i) {
    long end=now_ns()+5000000000L;
    while (__atomic_load_n(&tids[i],__ATOMIC_ACQUIRE)) { REQUIRE(now_ns()<end); nap(1); }
    REQUIRE(__atomic_load_n(&outcome[i],__ATOMIC_ACQUIRE)==2);
}
static void signal_wait(int restart) {
    struct sigaction sa={0};
    sa.sa_handler=note;
    sa.sa_flags=restart ? SA_RESTART : 0;
    sigemptyset(&sa.sa_mask);
    REQUIRE(sigaction(SIGUSR1,&sa,NULL)==0);
    fx_signal_seen=0;
    phase=restart ? 6 : 5;
    REQUIRE(pipe(release_pipe)==0);
    spawn_one(0,worker);
    barrier(1,0);
    REQUIRE(syscall(SYS_tgkill,getpid(),tids[0],SIGUSR1)==0);
    long end=now_ns()+5000000000L;
    while (!fx_signal_seen) { REQUIRE(now_ns()<end); nap(1); }
    if (restart) {
        barrier(1,0);
        REQUIRE(wake(words,1,1)==1);
    }
    barrier(0,1);
    REQUIRE(write(release_pipe[1],"x",1)==1);
    join_one(0);
    close(release_pipe[0]);close(release_pipe[1]);
}
static int join_wait(void *arg) {
    (void)arg;
    int tid=__atomic_load_n(&tids[0],__ATOMIC_ACQUIRE);
    long r=raw6(SYS_futex,(long)&tids[0],FUTEX_WAIT,tid,0,0,0);
    __atomic_store_n(&outcome[1], r==0 && !tids[0] ? 2 : -1, __ATOMIC_RELEASE);
    raw6(SYS_exit,0,0,0,0,0,0);
    return 0;
}
static void child_tid(void) {
    REQUIRE(pipe(release_pipe)==0);
    phase=0;
    spawn_one(0,worker);
    barrier(0,1);
    spawn_one(1,join_wait);
    struct sample a=barrier(1,1);
    REQUIRE(write(release_pipe[1],"x",1)==1);
    join_one(0);join_one(1);
    struct sample b=barrier(0,0);
    REQUIRE(b.check[0]-a.check[0]==2 && b.check[5]-a.check[5]==1);
    close(release_pipe[0]);close(release_pipe[1]);
}
static void departure(int replace) {
    pid_t child=fork();
    REQUIRE(child>=0);
    if (child==0) {
        phase=2;
        spawn_one(0,worker);
        barrier(1,0);
        if (replace) {
            execl("/bin/fxprobe","fxprobe","resumed",(char *)0);
            _exit(92);
        }
        _exit(7);
    }
    int status;
    REQUIRE(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==7);
    barrier(0,0);
}
int main(int argc, char **argv) {
    if (argc==2 && !strcmp(argv[1],"resumed")) { barrier(0,0); return 7; }
    stacks=mmap(NULL,WORKERS*FX_STACK,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    REQUIRE(stacks!=MAP_FAILED);
    struct sample start=snapshot();
    say("FX-CHECK rejected=%lu filled=%lu\n",start.check[2],start.check[3]);
    for (phase=0;phase<5;phase++) run_phase();
    phase=7; run_phase();
    struct timespec ts={0,30000000L};
    REQUIRE(raw6(SYS_futex,(long)words,FUTEX_WAIT_PRIVATE,0,(long)&ts,0,0)==-ETIMEDOUT);
    REQUIRE(wake(words,1,1)==0);
    barrier(0,0);
    signal_wait(0);signal_wait(1);
    child_tid();
    departure(0);departure(1);
    say("FX-DETACH timeout interrupt restart child-tid exit-group exec ok\n");
    say("FX-DONE workers=384\n");
    return 0;
}
