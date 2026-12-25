/* px88: getrusage (pax#185, #248), asked of the kernel and of Linux by a
 * static musl program: RUSAGE_SELF, RUSAGE_CHILDREN and RUSAGE_THREAD,
 * the refusals, every field of struct rusage, and wait4's rusage. The
 * numbers differ between any two machines, so each row says what a
 * number did (`grew by at least …: yes`) and the line is the same on
 * both kernels when the kernel keeps the field as Linux does. A `~` line
 * is a field PAX does not keep where Linux does (ru_minflt: Linux counts
 * a fault at each first touch; PAX maps anonymous memory at the call and
 * takes none): its value is printed there, and tests/mpx5-forks holds
 * PAX's to its text.
 *
 *   usage              every row, then `usage: done`
 *   usage exec N       the exec row's new image (internal)
 *   usage peek         the vfork row's new image (internal)
 *
 * No pid, time or address is printed. Built by tools/mkforks with
 * Ubuntu's musl-gcc (`-static -no-pie`), never from musl's source.
 *
 * Written from getrusage(2) (the fields, which Linux leaves unmaintained,
 * RUSAGE_THREAD, RUSAGE_CHILDREN's waited-for descendants and their
 * largest resident set, the SIGCHLD rule), wait4(2), fork(2) (a child's
 * usage starts at zero), execve(2), POSIX.1-2024 (XSH getrusage,
 * sys/resource.h, sched_yield) and black-box Linux (notes/px88/linux/:
 * the exploration probe's numbers on hasu's kernel). No C library's or
 * kernel's source was read. Written for this lane. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;
static const char *self = "/bin/usage";

static void say(const char *fmt, ...) {
    char b[1024];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(b, sizeof b, fmt, ap);
    va_end(ap);
    if (n > (int)sizeof b - 1) n = sizeof b - 1;
    int o = 0;
    while (o < n) {
        ssize_t w = write(1, b + o, n - o);
        if (w <= 0) break;
        o += w;
    }
}

static const char *yes(int c) { return c ? "yes" : "no"; }

/* getrusage as the system call answers it: 0, or -errno. */
static long ru(long who, struct rusage *r) {
    long v = syscall(SYS_getrusage, who, r);
    return v == -1 ? -errno : v;
}
static struct rusage get(int who) {
    struct rusage r;
    memset(&r, 0x55, sizeof r);
    ru(who, &r);
    return r;
}
static long ms(struct timeval t) { return t.tv_sec * 1000 + t.tv_usec / 1000; }

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}
/* Spin in ring 3 for `s` seconds of CLOCK_MONOTONIC: user work between
 * the clock's reads (PAX has no vDSO, so each read is a system call). */
static volatile unsigned long sink;
static void spin_batches(double s, unsigned long batch) {
    double e = now() + s;
    do {
        for (unsigned long i = 0; i < batch; i++) sink += i;
    } while (now() < e);
}
static void spin(double s) { spin_batches(s, 200000); }
static void touch(char *p, size_t n) {
    for (size_t i = 0; i < n; i += 4096) p[i] = 1;
}

/* The fields getrusage(2) calls unmaintained on Linux. */
static int unmaintained_zero(struct rusage r) {
    return r.ru_ixrss == 0 && r.ru_idrss == 0 && r.ru_isrss == 0 && r.ru_nswap == 0 && r.ru_msgsnd == 0 &&
           r.ru_msgrcv == 0 && r.ru_nsignals == 0;
}
static int all_zero(struct rusage r) {
    return ms(r.ru_utime) == 0 && ms(r.ru_stime) == 0 && r.ru_maxrss == 0 && r.ru_minflt == 0 &&
           r.ru_majflt == 0 && r.ru_inblock == 0 && r.ru_oublock == 0 && r.ru_nvcsw == 0 && r.ru_nivcsw == 0 &&
           unmaintained_zero(r);
}

/* G: the call itself. */
static void call_rows(void) {
    struct rusage r;
    say("getrusage: RUSAGE_SELF %ld, RUSAGE_CHILDREN %ld, RUSAGE_THREAD %ld\n", ru(RUSAGE_SELF, &r),
        ru(RUSAGE_CHILDREN, &r), ru(RUSAGE_THREAD, &r));
    say("getrusage: who 5 %ld, who -2 %ld, who 2 %ld\n", ru(5, &r), ru(-2, &r), ru(2, &r));
    say("getrusage: who 0x100000000 %ld, who 0xffffffff %ld\n", ru(0x100000000L, &r), ru(0xffffffffL, &r));
    say("getrusage: a NULL buffer %ld, a buffer at 8 %ld, who 5 with a NULL buffer %ld\n", ru(RUSAGE_SELF, 0),
        ru(RUSAGE_CHILDREN, (struct rusage *)8), ru(5, 0));
    struct rusage s = get(RUSAGE_SELF), c = get(RUSAGE_CHILDREN), t = get(RUSAGE_THREAD);
    if (getenv("PAX_USAGE_OBSERVE"))
        say("io: majflt %ld inblock %ld oublock %ld (self); %ld %ld %ld (thread)\n",
            s.ru_majflt, s.ru_inblock, s.ru_oublock, t.ru_majflt, t.ru_inblock, t.ru_oublock);
    say("getrusage: the unmaintained fields 0 (ixrss idrss isrss nswap msgsnd msgrcv nsignals): self %s, children %s, thread %s\n",
        yes(unmaintained_zero(s)), yes(unmaintained_zero(c)), yes(unmaintained_zero(t)));
    say("getrusage: majflt, inblock and oublock 0: self %s, children %s, thread %s\n",
        yes(s.ru_majflt == 0 && s.ru_inblock == 0 && s.ru_oublock == 0),
        yes(c.ru_majflt == 0 && c.ru_inblock == 0 && c.ru_oublock == 0),
        yes(t.ru_majflt == 0 && t.ru_inblock == 0 && t.ru_oublock == 0));
    say("getrusage: before any child, the children's all 0: %s\n", yes(all_zero(c)));
    say("getrusage: the times' microseconds below a second: %s\n",
        yes(s.ru_utime.tv_usec >= 0 && s.ru_utime.tv_usec < 1000000 && s.ru_stime.tv_usec >= 0 &&
            s.ru_stime.tv_usec < 1000000));
    say("~minflt: self %ld\n", s.ru_minflt);
}

/* M: the largest resident set. */
static void maxrss_rows(void) {
    /* A process's peak outlives exec (the exec rows), so the start is the
     * peak of whatever ran before this image in the process: on Linux's side
     * tools/linux-tree's Python, on PAX nothing (the kernel starts it) or
     * `as`. The rows below hold the peak itself, not its growth from there. */
    long b0 = get(RUSAGE_SELF).ru_maxrss;
    say("maxrss: at the start, more than 0 and under 48 MiB: %s\n", yes(b0 > 0 && b0 < 49152));
    char *p = malloc(64 << 20);
    touch(p, 64 << 20);
    long b1 = get(RUSAGE_SELF).ru_maxrss;
    /* Linux counts resident pages approximately (64 MiB touched read as
     * 64700 KiB more on hasu's 7.2.4, notes/px88/linux/): 4 MiB each way */
    say("maxrss: 64 MiB touched: at least 60 MiB %s, at most 68 MiB above the start %s\n", yes(b1 >= 61440),
        yes(b1 <= b0 + 69632));
    free(p);
    long b2 = get(RUSAGE_SELF).ru_maxrss;
    say("maxrss: after the 64 MiB was freed, unchanged: %s\n", yes(b2 == b1));
    p = malloc(16 << 20);
    touch(p, 16 << 20);
    long b3 = get(RUSAGE_SELF).ru_maxrss;
    free(p);
    say("maxrss: 16 MiB more after the free, unchanged: %s\n", yes(b3 == b1));
    long t = get(RUSAGE_THREAD).ru_maxrss;
    say("maxrss: RUSAGE_THREAD's is RUSAGE_SELF's: %s\n", yes(t == b3));
}

/* C: children, and wait4's rusage. */
static void child_rows(void) {
    long mine = get(RUSAGE_SELF).ru_maxrss;
    int fd[2];
    pipe(fd);
    pid_t p = fork();
    if (p == 0) {
        struct rusage s = get(RUSAGE_SELF), c = get(RUSAGE_CHILDREN);
        int r[4] = { ms(s.ru_utime) < 10 && ms(s.ru_stime) < 10, all_zero(c), s.ru_maxrss < mine,
                     s.ru_nvcsw + s.ru_nivcsw < 5 };
        write(fd[1], r, sizeof r);
        char *q = malloc(32 << 20);
        touch(q, 32 << 20);
        spin(0.2);
        _exit(3);
    }
    int r[4] = { 0 };
    close(fd[1]); /* the child's end only: a kernel that cannot fork ends the read, never hangs it */
    read(fd[0], r, sizeof r);
    close(fd[0]);
    struct rusage w, c0 = get(RUSAGE_CHILDREN);
    memset(&w, 0x55, sizeof w);
    int st = 0;
    pid_t got = wait4(p, &st, 0, &w);
    struct rusage c1 = get(RUSAGE_CHILDREN);
    say("fork: the child's own times under 10 ms at its start: %s; its children's all 0: %s\n", yes(r[0]), yes(r[1]));
    say("fork: the child's maxrss at its start under the parent's peak: %s; under 5 switches: %s\n", yes(r[2]),
        yes(r[3]));
    say("wait4: %s, status %d\n", yes(got == p), WEXITSTATUS(st));
    say("wait4: the child's rusage: maxrss at least 28 MiB %s, utime at least 100 ms %s, unmaintained 0 %s\n",
        yes(w.ru_maxrss >= 28672), yes(ms(w.ru_utime) >= 100), yes(unmaintained_zero(w)));
    say("children: before the wait, all 0: %s\n", yes(all_zero(c0)));
    say("children: after it, maxrss the child's %s, utime the child's %s, stime the child's %s\n",
        yes(c1.ru_maxrss == w.ru_maxrss), yes(ms(c1.ru_utime) == ms(w.ru_utime)), yes(ms(c1.ru_stime) == ms(w.ru_stime)));
    say("children: the switches the child's: %s\n", yes(c1.ru_nvcsw == w.ru_nvcsw && c1.ru_nivcsw == w.ru_nivcsw));

    /* a grandchild larger than its parent */
    pipe(fd);
    p = fork();
    if (p == 0) {
        pid_t q = fork();
        if (q == 0) {
            char *m = malloc(48 << 20);
            touch(m, 48 << 20);
            _exit(0);
        }
        struct rusage before = get(RUSAGE_CHILDREN);
        waitpid(q, 0, 0);
        struct rusage after = get(RUSAGE_CHILDREN);
        int v[2] = { before.ru_maxrss == 0, after.ru_maxrss >= 45056 };
        write(fd[1], v, sizeof v);
        _exit(0);
    }
    int v[2] = { 0 };
    close(fd[1]); /* as above */
    read(fd[0], v, sizeof v);
    close(fd[0]);
    memset(&w, 0x55, sizeof w);
    wait4(p, &st, 0, &w);
    struct rusage c2 = get(RUSAGE_CHILDREN);
    say("grandchild: the middle child's children before its wait 0 %s, after it at least 44 MiB %s\n", yes(v[0]),
        yes(v[1]));
    say("grandchild: wait4 of the middle child: maxrss at least 44 MiB %s, under 28 MiB %s\n",
        yes(w.ru_maxrss >= 45056), yes(w.ru_maxrss < 28672));
    say("grandchild: the top's children: maxrss at least 44 MiB %s\n", yes(c2.ru_maxrss >= 45056));
}

/* X: exec. The new image is this program again (`exec` or `small`). */
static int exec_image(int argc, char **argv) {
    (void)argc;
    struct rusage s = get(RUSAGE_SELF);
    long big = atol(argv[2]);
    say("exec: the old image's maxrss at least 36 MiB: %s; the new image's at least the old one's: %s\n",
        yes(big >= 36864), yes(s.ru_maxrss >= big));
    say("exec: the new image's utime at least the old one's 100 ms spin: %s\n", yes(ms(s.ru_utime) >= 100));
    return 0;
}

/* V: a vfork child that execs (posix_spawn's way): the space it borrowed
 * is its parent's, and Linux counts that space's peak in the child
 * (measured: the exploration's vfork child read its parent's 65440 KiB). */
static int peek_image(void) {
    say("vfork: the exec'd child's maxrss at least 60 MiB, its parent's peak: %s\n",
        yes(get(RUSAGE_SELF).ru_maxrss >= 61440));
    return 0;
}

static void vfork_rows(void) {
    long peak = get(RUSAGE_SELF).ru_maxrss;
    long kids = get(RUSAGE_CHILDREN).ru_maxrss;
    pid_t p = vfork();
    if (p == 0) {
        char *av[] = { "usage", "peek", 0 };
        execve(self, av, environ);
        _exit(99);
    }
    int st = 0;
    waitpid(p, &st, 0);
    struct rusage c = get(RUSAGE_CHILDREN);
    say("vfork: the parent's peak at least 60 MiB %s, its children's under it before %s; status %d\n",
        yes(peak >= 61440), yes(kids < 61440), WEXITSTATUS(st));
    say("vfork: then the children's maxrss at least 60 MiB: %s\n", yes(c.ru_maxrss >= 61440));
}

static void exec_rows(void) {
    pid_t p = fork();
    if (p == 0) {
        char *q = malloc(40 << 20);
        touch(q, 40 << 20);
        spin(0.15);
        char big[24];
        snprintf(big, sizeof big, "%ld", get(RUSAGE_SELF).ru_maxrss);
        char *av[] = { "usage", "exec", big, 0 };
        execve(self, av, environ);
        _exit(99);
    }
    int st = 0;
    waitpid(p, &st, 0);
    say("exec: %d\n", WEXITSTATUS(st));
}

/* Parse through the last ')' so a task name can contain both ')' and a
 * space. Don't treat a missing file, field or final LF as a zero. */
struct sample {
    int ok, pid;
    char name[16], state;
    long f[53];
};
static int proc_text(int pid, int tid, const char *file, char *buf, size_t size) {
    char path[100];
    if (tid) snprintf(path, sizeof path, "/proc/%d/task/%d/%s", pid, tid, file);
    else if (pid) snprintf(path, sizeof path, "/proc/%d/%s", pid, file);
    else snprintf(path, sizeof path, "/proc/self/%s", file);
    int fd = open(path, O_RDONLY);
    if (fd < 0) return 0;
    ssize_t n = read(fd, buf, size - 1);
    close(fd);
    if (n <= 0 || buf[n-1] != '\n') return 0;
    buf[n] = 0;
    return 1;
}
static struct sample sample(int pid, int tid) {
    struct sample s = {0};
    char buf[2048], *p, *end;
    if (!proc_text(pid, tid, "stat", buf, sizeof buf)) return s;
    s.pid = strtol(buf, &p, 10);
    end = strrchr(buf, ')');
    if (s.pid <= 0 || strncmp(p, " (", 2) || !end || end < p+2 || end-(p+2) > 15 ||
        end[1] != ' ' || !end[2] || end[3] != ' ') return s;
    memcpy(s.name, p+2, end-(p+2));
    s.state = end[2];
    p = end+4;
    for (int i = 4; i <= 52; i++) {
        /* rsslim can be ULONG_MAX. Only convert what the row uses as signed. */
        if (*p != '-' && (*p < '0' || *p > '9')) return s;
        s.f[i] = (long)strtoul(p, &end, 10);
        if (p == end || *end != (i == 52 ? '\n' : ' ')) return s;
        p = end+1;
    }
    s.ok = !*p && s.pid == (tid ? tid : pid ? pid : getpid());
    return s;
}
static int state_is(int pid, int tid, char state) {
    char buf[4096], *st, *p, *g;
    struct sample s = sample(pid, tid);
    return s.ok && s.state == state && proc_text(pid, tid, "status", buf, sizeof buf) &&
        (st = strstr(buf, "\nState:\t")) && st[8] == state &&
        (p = strstr(buf, "\nPid:\t")) && atoi(p+6) == (tid ? tid : pid) &&
        (g = strstr(buf, "\nTgid:\t")) && atoi(g+7) == pid;
}
/* Whether thread `tid` of `pid` has left: no task file of its own, and the
 * group's stat counts one thread. `look` is sample(), or the witness's script.
 * pthread_join returns once the kernel clears the thread's id word (clone(2),
 * CLONE_CHILD_CLEARTID); nothing promises the thread is already off the task
 * list and out of the count then, and a busy Linux can show it for a moment.
 * Look again every millisecond, for a second at most. */
static int thread_left(int pid, int tid, struct sample (*look)(int, int)) {
    double end = now() + 1.0;
    for (;;) {
        if (!look(pid, tid).ok && look(pid, 0).f[20] == 1) return 1;
        if (now() >= end) return 0;
        usleep(1000);
    }
}
/* The exit row's witness: a joined thread that the system still lists and
 * counts for the first three looks, then not. */
static int late_looks;
static struct sample late_look(int pid, int tid) {
    struct sample s = {0};
    int listed = late_looks++ < 6;
    (void)pid;
    if (tid) {
        s.ok = listed;
    } else {
        s.ok = 1;
        s.f[20] = listed ? 2 : 1;
    }
    return s;
}
static void verdict(const char *row, int ok) { say("proc-%s: %s\n", row, yes(ok)); }
static int between(long ticks, struct timeval a, struct timeval b) {
    return ms(a)/10 <= ticks+1 && ticks <= ms(b)/10+1;
}

/* The leader blocks until the worker exits; use an actual sleeping state
 * as the barrier, not a guess about how fast the parent got to join. */
static int worker_tid, worker_state, worker_ok;
static long worker_ticks, prior_tasks;
static void *proc_worker(void *unused) {
    (void)unused;
    int pid = getpid(), tid = syscall(SYS_gettid);
    worker_tid = tid;
    if (syscall(SYS_prctl, 15, "run ) here", 0, 0, 0)) return 0;
    spin(0.2);
    double end = now()+0.3;
    do {
        worker_state = state_is(pid, 0, 'S') && state_is(pid, pid, 'S') && state_is(pid, tid, 'R');
        if (worker_state) break;
        sched_yield();
    } while (now() < end);
    struct sample s = sample(pid, tid), l = sample(pid, pid), g = sample(pid, 0), me = sample(0, 0);
    worker_ticks = s.f[14];
    if (getenv("PAX_USAGE_OBSERVE"))
        say("task: utime group %ld leader %ld worker %ld prior %ld; start %ld %ld; size %ld/%ld rss %ld/%ld\n",
            g.f[14], l.f[14], s.f[14], prior_tasks, l.f[22], s.f[22], g.f[23], s.f[23], g.f[24], s.f[24]);
    worker_ok = s.ok && l.ok && g.ok && me.ok && me.state == 'S' && !strcmp(me.name, g.name) &&
        !strcmp(s.name, "run ) here") && strcmp(l.name, s.name) && s.f[4] == g.f[4] &&
        g.f[20] == 2 && s.f[20] == 2 && l.f[20] == 2 && s.f[22] > g.f[22] && l.f[22] == g.f[22] &&
        s.f[23] == g.f[23] && s.f[24] == g.f[24] && s.f[14] >= 8 &&
        g.f[14] >= prior_tasks+l.f[14]+s.f[14]-2 && g.f[14] <= prior_tasks+l.f[14]+s.f[14]+3;
    return 0;
}
/* proc_pid_status(5)'s Threads:, -1 when it cannot be read. */
static long status_threads(int pid) {
    char buf[4096], *t;
    if (!proc_text(pid, 0, "status", buf, sizeof buf)) return -1;
    return (t = strstr(buf, "\nThreads:\t")) ? atol(t+10) : -1;
}
/* A leader that ends before its thread is a member until the group ends:
 * the counts say 2, not 1. The thread waits for the parent to close the
 * pipe. The short child each turn makes PAX collect ended threads: until
 * it does, /proc has no entry for such a leader (another fault, not this
 * row's). */
static int gate[2];
static void *outlive(void *unused) {
    char c;
    (void)unused;
    while (read(gate[0], &c, 1) > 0) { }
    _exit(3);
}
static int ended_leader(void) {
    if (pipe(gate)) return 0;
    int child = fork();
    if (!child) {
        pthread_t t;
        close(gate[1]);
        if (pthread_create(&t, 0, outlive, 0)) _exit(4);
        pthread_exit(0);
    }
    close(gate[0]);
    int ok = 0, st = 0;
    double end = now()+1.0;
    while (child > 0 && !ok && now() < end) {
        int p = fork();
        if (!p) _exit(0);
        waitpid(p, 0, 0);
        struct sample s = sample(child, 0);
        ok = s.ok && s.state == 'Z' && s.f[20] == 2 && status_threads(child) == 2;
        if (!ok) usleep(1000);
    }
    close(gate[1]);
    return child > 0 && waitpid(child, &st, 0) == child && WIFEXITED(st) && WEXITSTATUS(st) == 3 && ok;
}
/* The sizes proc_pid_status(5) gives, in kB, and stat's field 23. Each row
 * is about differences in one process. Linux says these counts may be off
 * (proc_pid_status(5), "inaccurate"), so it is allowed 4 MiB of each step
 * of 16 or 64; PAX counts, and is allowed its stack's few pages. */
struct sizes { int ok; long size, rss, anon, file, shmem, vsize; };
static long size_line(const char *buf, const char *name) {
    char key[24];
    snprintf(key, sizeof key, "\n%s:", name);
    const char *p = strstr(buf, key);
    return p ? atol(p + strlen(key)) : -1;
}
static struct sizes sizes(void) {
    struct sizes z = {0};
    char buf[4096];
    if (!proc_text(0, 0, "status", buf, sizeof buf)) return z;
    z.size = size_line(buf, "VmSize"); z.rss = size_line(buf, "VmRSS");
    z.anon = size_line(buf, "RssAnon"); z.file = size_line(buf, "RssFile");
    z.shmem = size_line(buf, "RssShmem");
    struct sample s = sample(0, 0);
    z.vsize = s.f[23]/1024;
    z.ok = s.ok && z.size >= 0 && z.rss >= 0 && z.anon >= 0 && z.file >= 0 && z.shmem >= 0;
    return z;
}
enum { MIB16 = 16 << 20, MIB64 = 64 << 20 };
static long slack; /* kB */
static int step(long from, long to, long want) { return labs(to-from-want) <= slack; }
static int vfork_sizes(long size) {
    static volatile int good;
    good = 0;
    pid_t p = vfork();
    if (!p) {
        struct sizes z = sizes();
        good = z.ok && step(size, z.size, 0) && z.size-z.rss >= 60000;
        _exit(0);
    }
    int st;
    return p > 0 && waitpid(p, &st, 0) == p && !st && good;
}
/* Mappings that begin and end inside a page table (2 MiB), each beside
 * pages that are not its own. Eight times over, 16 MiB apart, from a 2 MiB
 * boundary: 1 MiB of the process's own; 6 MiB of the file, private; 512 KiB
 * of shared memory; 512 KiB of the process's own. Of the file, the first
 * MiB is read, the next 2 MiB are never touched, in the 2 MiB after that
 * every other page is written and the rest read, and of the last MiB only
 * the second half is read. Whole 64 KiB blocks are read, since Linux may
 * map a file's neighbouring pages with the one asked for. */
enum { KIB512 = 512 << 10, MIB1 = 1 << 20, EDGES = 8 };
static int edge_sizes(int fd) {
    size_t span = (size_t)EDGES*MIB16+2*MIB1;
    struct sizes a = sizes();
    char *r = mmap(0, span, PROT_NONE, MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE, -1, 0);
    if (r == MAP_FAILED) return 0;
    char *base = (char *)(((unsigned long)r+2*MIB1-1) & ~(2UL*MIB1-1));
    int ok = 1;
    for (int e = 0; ok && e < EDGES; e++) {
        char *s = base+(size_t)e*MIB16, *f = s+MIB1, *shm = s+7*MIB1, *own = shm+KIB512;
        ok = !mprotect(s, MIB1, PROT_READ|PROT_WRITE) && !mprotect(own, KIB512, PROT_READ|PROT_WRITE) &&
            mmap(f, 6*MIB1, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_FIXED, fd, 0) == f &&
            mmap(shm, KIB512, PROT_READ|PROT_WRITE, MAP_SHARED|MAP_ANONYMOUS|MAP_FIXED, -1, 0) == shm;
        if (!ok) break;
        for (int i = 0; i < MIB1; i += 4096) ((volatile char *)s)[i] = 1;
        for (int i = 0; i < KIB512; i += 4096) ((volatile char *)shm)[i] = ((volatile char *)own)[i] = 1;
        for (int i = 3*MIB1; i < 5*MIB1; i += 8192) ((volatile char *)f)[i] = 1;
        for (int i = 0; i < 6*MIB1; i += 4096)
            if (i < MIB1 || (i >= 3*MIB1 && i < 5*MIB1) || i >= 5*MIB1+KIB512) (void)((volatile char *)f)[i];
    }
    struct sizes b = sizes();
    ok = !munmap(r, span) && ok;
    struct sizes c = sizes();
    /* A piece: 2.5 MiB of the file and 0.5 shared; 1 MiB written and 1.5 the process's own. */
    return ok && a.ok && b.ok && c.ok && step(a.file+a.shmem, b.file+b.shmem, EDGES*3072) &&
        step(a.anon, b.anon, EDGES*2560) && step(a.rss, b.rss, EDGES*5632) && step(a.size, b.size, (long)(span/1024)) &&
        step(a.file+a.shmem, c.file+c.shmem, 0) && step(a.size, c.size, 0);
}
static void size_rows(void) {
    slack = access("/proc/pax-cpus", F_OK) ? 4096 : 16;
    /* Address space that holds nothing counts in VmSize alone. */
    struct sizes a = sizes();
    char *r = mmap(0, MIB64, PROT_NONE, MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE, -1, 0);
    struct sizes b = sizes();
    int vf = r != MAP_FAILED && vfork_sizes(b.size);
    int cut = r != MAP_FAILED && !munmap(r+MIB16, MIB16);
    struct sizes c = sizes();
    int gone = cut && !munmap(r, MIB64);
    struct sizes d = sizes();
    verdict("size", gone && a.ok && b.ok && c.ok && d.ok && step(a.size, b.size, 65536) && step(a.vsize, b.vsize, 65536) &&
        step(a.rss, b.rss, 0) && step(b.size, c.size, -16384) && step(a.size, d.size, 0) && step(d.size, d.vsize, 0));
    verdict("size-vfork", vf);
    /* A file's pages: untouched, read, then a quarter of them written in a
     * private mapping. A file in memory may count as shared memory. */
    static char page[4096];
    int fd = open("/t/sizes.tmp", O_RDWR|O_CREAT|O_EXCL, 0600), made = fd >= 0;
    for (int i = 0; made && i < MIB16/4096; i++) made = write(fd, page, sizeof page) == sizeof page;
    a = sizes();
    volatile char *m = made ? mmap(0, MIB16, PROT_READ|PROT_WRITE, MAP_PRIVATE, fd, 0) : MAP_FAILED;
    b = sizes();
    int mapped = m != MAP_FAILED;
    for (int i = 0; mapped && i < MIB16; i += 4096) (void)m[i];
    c = sizes();
    for (int i = 0; mapped && i < MIB16/4; i += 4096) m[i] = 1;
    d = sizes();
    mapped = mapped && !munmap((void *)m, MIB16);
    struct sizes e = sizes();
    verdict("shared-file", mapped && a.ok && b.ok && c.ok && step(a.size, b.size, 16384) && step(a.rss, b.rss, 0) &&
        step(b.size, c.size, 0) && step(b.file+b.shmem, c.file+c.shmem, 16384) && step(b.anon, c.anon, 0));
    verdict("shared-copy", mapped && d.ok && e.ok && step(c.anon, d.anon, 4096) && step(c.size, d.size, 0) &&
        step(c.file+c.shmem, d.file+d.shmem, -4096) && step(a.file+a.shmem, e.file+e.shmem, 0) && step(a.size, e.size, 0));
    verdict("shared-edges", made && edge_sizes(fd));
    if (fd >= 0) { close(fd); unlink("/t/sizes.tmp"); }
    /* Shared memory that is no file's. */
    a = sizes();
    m = mmap(0, MIB16, PROT_READ|PROT_WRITE, MAP_SHARED|MAP_ANONYMOUS, -1, 0);
    mapped = m != MAP_FAILED;
    for (int i = 0; mapped && i < MIB16; i += 4096) m[i] = 1;
    b = sizes();
    mapped = mapped && !munmap((void *)m, MIB16);
    c = sizes();
    verdict("shared-memory", mapped && a.ok && b.ok && c.ok && step(a.shmem, b.shmem, 16384) && step(a.file, b.file, 0) &&
        step(a.anon, b.anon, 0) && step(a.size, b.size, 16384) && step(a.shmem, c.shmem, 0) &&
        labs(b.anon+b.file+b.shmem-b.rss) <= slack);
}
static void proc_rows(void) {
    int pid = getpid();
    /* thread_rows already joined a spinner: the group keeps its cycles,
     * while the two live task files do not. Subtract that earlier work. */
    struct sample before = sample(pid, 0), leader = sample(pid, pid);
    prior_tasks = before.f[14]-leader.f[14];
    pthread_t t;
    int joined = !pthread_create(&t, 0, proc_worker, 0) && !pthread_join(t, 0);
    int left = joined && thread_left(pid, worker_tid, sample);
    struct sample after = sample(pid, 0);
    verdict("state", joined && worker_state && state_is(pid, 0, 'R'));
    verdict("task", joined && before.ok && leader.ok && prior_tasks >= 8 && worker_ok);
    verdict("exit", left && after.ok && before.ok && after.f[20] == 1 &&
        after.f[14]-before.f[14] >= 8 && after.f[14]-before.f[14]+1 >= worker_ticks);
    verdict("exit-late", thread_left(1, 2, late_look));
    int child = fork();
    if (!child) {
        struct sample start = sample(0, 0);
        spin(0.2);
        _exit(!(start.ok && start.f[14] < 3));
    }
    siginfo_t si;
    int st = 0;
    int zombie = child > 0 && !waitid(P_PID, child, &si, WEXITED|WNOWAIT) && state_is(child, 0, 'Z');
    struct sample dead = sample(child, 0);
    long dead_threads = status_threads(child);
    int reaped = child > 0 && waitpid(child, &st, 0) == child && !st;
    struct sample parent = sample(0, 0);
    verdict("child", zombie && reaped && dead.ok && dead.f[14] >= 8 && parent.ok &&
        parent.f[14] >= after.f[14] && parent.f[14]-after.f[14] < dead.f[14]/2);
    verdict("zombie-threads", zombie && dead.ok && dead.f[20] == 1 && dead_threads == 1);
    verdict("ended-leader", ended_leader());
    /* Change nice last: the earlier timing probes must run at their usual priority. */
    int n = getpriority(PRIO_PROCESS, 0) < 7 ? 7 : 19;
    int changed = setpriority(PRIO_PROCESS, 0, n) == 0 && getpriority(PRIO_PROCESS, 0) == n;
    struct sample a = sample(pid, 0), b = sample(pid, pid);
    verdict("nice", changed && a.ok && b.ok && a.f[18] == 20+n && b.f[18] == 20+n &&
        a.f[19] == n && b.f[19] == n);
}

/* PAX-only boot. The peer makes no calls between the two barriers: a
 * switch-only clock can stall for its entire run on the second CPU. */
static _Atomic int spinning, finish;
static void *peer(void *unused) {
    (void)unused;
    spinning = syscall(SYS_gettid);
    while (!finish) { }
    return 0;
}
static int disk_rows(void) {
    pthread_t t;
    int pid = getpid(), fd = open("/dev/vda", O_RDONLY);
    if (fd < 0 || pthread_create(&t, 0, peer, 0)) return 1;
    while (!spinning) sched_yield();
    struct sample a = sample(pid, pid), r = sample(pid, spinning);
    char buf[4096];
    double begin = now();
    int i;
    for (i = 0; i < 64; i++) if (pread(fd, buf, sizeof buf, i*4096) != sizeof buf) break;
    long wall = (now()-begin)*100;
    struct sample b = sample(pid, pid), q = sample(pid, spinning);
    finish = 1;
    pthread_join(t, 0);
    close(fd);
    long used = b.f[14]-a.f[14]+b.f[15]-a.f[15], ran = q.f[14]-r.f[14];
    say("disk: reads %d wall %ld waiter %ld peer %ld ticks\n", i, wall, used, ran);
    /* What one read of stat costs beside 64 MiB of touched file pages: said, not judged. */
    int sf = open("/t/sizes.tmp", O_RDWR|O_CREAT|O_EXCL, 0600);
    volatile char *m = sf >= 0 && !ftruncate(sf, MIB64) ? mmap(0, MIB64, PROT_READ, MAP_SHARED, sf, 0) : MAP_FAILED;
    for (int pass = 0; m != MAP_FAILED && pass < 2; pass++) {
        double t0 = now();
        for (int k = 0; k < 200; k++) (void)sample(pid, 0);
        say("disk: a stat read with %d MiB of file pages mapped: %ld ns\n", pass*64, (long)((now()-t0)*1e9/200));
        for (int k = 0; !pass && k < MIB64; k += 4096) (void)m[k];
    }
    verdict("disk", i == 64 && wall >= 100 && a.ok && b.ok && used >= 0 && 4*used < wall);
    verdict("remote", r.ok && q.ok && q.state == 'R' && wall >= 100 && 2*ran >= wall && ran <= wall+10);
    return 0;
}

/* T: the times. */
static void time_rows(void) {
    /* Each pair of stat reads brackets one workload. In particular,
     * don't charge the two console writes below to the user spin. */
    struct sample first = sample(0, 0);
    struct rusage a = get(RUSAGE_SELF);
    double t0 = now();
    /* Each wall-clock poll is a real syscall on PAX. Poll ten times
     * less often here so the measured work is predominantly arithmetic. */
    spin_batches(0.3, 2000000);
    double wall = (now() - t0) * 1000;
    struct rusage b = get(RUSAGE_SELF);
    struct sample middle = sample(getpid(), 0);
    long spin_user = ms(b.ru_utime) - ms(a.ru_utime), spin_sys = ms(b.ru_stime) - ms(a.ru_stime);
    int z = open("/dev/zero", O_RDONLY);
    char *buf = malloc(1 << 20);
    struct sample read_start = sample(getpid(), 0);
    a = get(RUSAGE_SELF);
    t0 = now();
    long n = 0;
    while (now() < t0 + 0.3) {
        if (read(z, buf, 1 << 20) == 1 << 20) n++;
    }
    b = get(RUSAGE_SELF);
    struct sample last = sample(0, 0);
    struct rusage hi = get(RUSAGE_SELF);
    close(z);
    free(buf);
    say("utime: a 300 ms spin: grew by at least 150 ms %s, by at most its wall time and 20 ms %s\n", yes(spin_user >= 150),
        yes(spin_user <= wall + 20));
    say("stime: the spin: grew by under 50 ms %s\n", yes(spin_sys < 50));
    long du = ms(b.ru_utime) - ms(a.ru_utime);
    long ds = ms(b.ru_stime) - ms(a.ru_stime);
    say("stime: 300 ms of 1 MiB reads of /dev/zero: grew by at least 100 ms %s, more than utime %s, reads %s\n",
        yes(ds >= 100), yes(ds > du), yes(n > 0));
    verdict("shape", first.ok && middle.ok && read_start.ok && last.ok && first.f[20] == 1 &&
        first.f[22] == middle.f[22] && first.f[22] == read_start.f[22] && first.f[22] == last.f[22]);
    verdict("user", middle.f[14]-first.f[14] >= 15 && middle.f[15]-first.f[15] < 5);
    verdict("system", last.f[15]-read_start.f[15] >= 10 && last.f[15]-read_start.f[15] > last.f[14]-read_start.f[14]);
    verdict("rusage", last.ok && between(last.f[14], b.ru_utime, hi.ru_utime) &&
        between(last.f[15], b.ru_stime, hi.ru_stime));
}

/* S: the switches. */
static void switch_rows(void) {
    struct rusage a = get(RUSAGE_SELF);
    for (int i = 0; i < 10; i++) {
        struct timespec d = { 0, 5000000 };
        nanosleep(&d, 0);
    }
    struct rusage b = get(RUSAGE_SELF);
    say("nvcsw: ten 5 ms sleeps: grew by at least 10 %s\n", yes(b.ru_nvcsw - a.ru_nvcsw >= 10));
    cpu_set_t set;
    CPU_ZERO(&set);
    int cpus = sched_getaffinity(0, sizeof set, &set) == 0 ? CPU_COUNT(&set) : 1;
    int k = 2 * cpus;
    if (k > 32) k = 32;
    pid_t kid[32];
    for (int i = 0; i < k; i++) {
        kid[i] = fork();
        if (kid[i] == 0) {
            spin(0.6);
            _exit(0);
        }
    }
    a = get(RUSAGE_SELF);
    spin(0.4);
    b = get(RUSAGE_SELF);
    for (int i = 0; i < k; i++) waitpid(kid[i], 0, 0);
    say("nivcsw: a 400 ms spin beside two spinners a CPU: grew by at least 2 %s\n",
        yes(b.ru_nivcsw - a.ru_nivcsw >= 2));
    struct rusage c = get(RUSAGE_CHILDREN);
    say("children: the spinners' utime counted: %s\n", yes(ms(c.ru_utime) >= 300));
}

/* R: a second thread. */
static long spun_ms;
static void *spinner(void *u) {
    (void)u;
    struct rusage a = get(RUSAGE_THREAD);
    spin(0.2);
    struct rusage b = get(RUSAGE_THREAD);
    spun_ms = ms(b.ru_utime) - ms(a.ru_utime);
    return 0;
}
static void thread_rows(void) {
    struct rusage s0 = get(RUSAGE_SELF), t0 = get(RUSAGE_THREAD);
    pthread_t t;
    int c = pthread_create(&t, 0, spinner, 0);
    pthread_join(t, 0);
    struct rusage s1 = get(RUSAGE_SELF), t1 = get(RUSAGE_THREAD);
    long d = spun_ms;
    say("thread: pthread_create %d; the second thread's own utime over its 200 ms spin: at least 100 ms %s\n", c,
        yes(d >= 100));
    say("thread: the joining thread's own utime grew by under 50 ms %s; the process's by at least 100 ms %s\n",
        yes(ms(t1.ru_utime) - ms(t0.ru_utime) < 50), yes(ms(s1.ru_utime) - ms(s0.ru_utime) >= 100));
    say("thread: RUSAGE_THREAD's utime at most RUSAGE_SELF's: %s\n", yes(ms(t1.ru_utime) <= ms(s1.ru_utime)));
}

/* I: children whose SIGCHLD is ignored are reaped by the kernel and not
 * counted (getrusage(2)). */
static void ignored_rows(void) {
    struct rusage c0 = get(RUSAGE_CHILDREN);
    signal(SIGCHLD, SIG_IGN);
    pid_t p = fork();
    if (p == 0) {
        char *m = malloc(64 << 20);
        touch(m, 64 << 20);
        spin(0.2);
        _exit(0);
    }
    int st = 0;
    errno = 0;
    long w = waitpid(p, &st, 0);
    say("ignored: SIGCHLD ignored: waitpid %ld %d\n", w, -errno);
    struct rusage c1 = get(RUSAGE_CHILDREN);
    signal(SIGCHLD, SIG_DFL);
    say("ignored: the child not counted: maxrss unchanged %s, utime unchanged %s\n", yes(c1.ru_maxrss == c0.ru_maxrss),
        yes(ms(c1.ru_utime) == ms(c0.ru_utime)));
}

int main(int argc, char **argv) {
    if (argc > 1 && !strcmp(argv[1], "disk")) return disk_rows();
    if (argv[0][0] == '/') self = argv[0];
    if (argc > 2 && strcmp(argv[1], "exec") == 0) return exec_image(argc, argv);
    if (argc > 1 && strcmp(argv[1], "peek") == 0) return peek_image();
    say("usage: as %s\n", getuid() == 0 ? "root" : "a user");
    call_rows();
    maxrss_rows();
    child_rows();
    exec_rows();
    vfork_rows();
    time_rows();
    switch_rows();
    thread_rows();
    ignored_rows();
    struct rusage s = get(RUSAGE_SELF), c = get(RUSAGE_CHILDREN), t = get(RUSAGE_THREAD);
    say("getrusage: at the end, the unmaintained fields still 0: %s %s %s\n", yes(unmaintained_zero(s)),
        yes(unmaintained_zero(c)), yes(unmaintained_zero(t)));
    say("~minflt: at the end, self %s, children %s\n", s.ru_minflt > 0 ? "counted" : "0", c.ru_minflt > 0 ? "counted" : "0");
    proc_rows();
    size_rows();
    say("usage: done\n");
    return 0;
}
