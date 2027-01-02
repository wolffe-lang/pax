/* links -- /proc/PID/cwd, exe and root, on PAX and on Linux.
 *
 *   links          each fact as `link NAME: ANSWER`
 *   links cost     what a readlink of each costs, in time-stamp counts
 *
 * It judges nothing: tests/mpx5-monitor.d/links.py does. As process 1 of a Linux guest (started with no words) it
 * mounts /proc itself, and turns the machine off at the end. Process numbers never reach the output.
 * Written from proc_pid_cwd(5), proc_pid_exe(5), proc_pid_root(5), readlink(2) and ptrace(2)'s access rules.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#define TOP "/tmp/links"
#define USER 1000
#define IN 100 /* where a child hears and answers: above every descriptor its parent has open */
#define OUT 101

static const char *const kinds[] = {"cwd", "exe", "root"};

static void nap(long ms) {
    struct timespec t = {ms / 1000, ms % 1000 * 1000000};
    nanosleep(&t, 0);
}

static char *at(pid_t p, const char *what) {
    static char b[4][64];
    static int k;
    k = (k + 1) % 4;
    snprintf(b[k], sizeof b[k], "/proc/%d/%s", p, what);
    return b[k];
}

static void text(const char *name, const char *path) {
    char b[512];
    ssize_t n = readlink(path, b, sizeof b - 1);
    if (n < 0) { printf("link %s: errno %d\n", name, errno); return; }
    b[n] = 0;
    printf("link %s: %s\n", name, b);
}

static void said(const char *name, int r) {
    if (r < 0) printf("link %s: errno %d\n", name, errno);
    else printf("link %s: ok\n", name);
}

/* Whether PATH followed is the file OTHER is. */
static void same(const char *name, const char *path, const char *other) {
    struct stat a, b;
    if (stat(path, &a) != 0) { printf("link %s: errno %d\n", name, errno); return; }
    if (stat(other, &b) != 0) { printf("link %s: the other, errno %d\n", name, errno); return; }
    printf("link %s: %s\n", name, a.st_dev == b.st_dev && a.st_ino == b.st_ino ? "same" : "another");
}

static void first_bytes(const char *name, const char *path) {
    unsigned char b[4] = {0};
    int fd = open(path, O_RDONLY);
    if (fd < 0) { printf("link %s: errno %d\n", name, errno); return; }
    ssize_t n = read(fd, b, 4);
    close(fd);
    printf("link %s: %zd bytes %02x%02x%02x%02x\n", name, n, b[0], b[1], b[2], b[3]);
}

/* What a descriptor open on PATH reads as. */
static void opened(const char *name, const char *path) {
    char b[64];
    int fd = open(path, O_RDONLY);
    if (fd < 0) { printf("link %s: errno %d\n", name, errno); return; }
    snprintf(b, sizeof b, "/proc/self/fd/%d", fd);
    text(name, b);
    close(fd);
}

/* The program PATH leads to, run: it ends with 7. */
static void runs(const char *name, const char *path) {
    int s = 0;
    fflush(stdout);
    pid_t p = fork();
    if (p == 0) { execl(path, "seven", "seven", (char *)0); _exit(errno); }
    waitpid(p, &s, 0);
    printf("link %s: exit %d\n", name, WIFEXITED(s) ? WEXITSTATUS(s) : -1);
}

/* A child that does as it is told, one letter at a time, and answers each. */
struct child { pid_t p; int to, from; };

static void obey(int in, int out) {
    char c;
    while (read(in, &c, 1) == 1) {
        int r = 0;
        if (c == 'b') r = chdir(TOP "/b");
        if (c == 'c') r = chdir(TOP "/c");
        if (c == '/') r = chdir("/");
        if (c == 'p') r = chdir("/proc/self");
        if (c == 'u') r = setgid(USER) || setuid(USER);
        if (c == 'd') r = prctl(PR_SET_DUMPABLE, 1, 0, 0, 0);
        if (c == 'q') _exit(0);
        c = r ? '!' : '.';
        if (write(out, &c, 1) != 1) break;
    }
    _exit(0);
}

static struct child start(const char *prog) {
    int a[2], b[2];
    struct child k = {-1, -1, -1};
    if (pipe(a) || pipe(b)) return k;
    k.p = fork();
    if (k.p == 0) {
        dup2(a[0], IN);
        dup2(b[1], OUT);
        for (int i = 3; i < IN; i++) close(i);
        if (prog) { execl(prog, prog, "obey", (char *)0); _exit(9); }
        obey(IN, OUT);
    }
    close(a[0]);
    close(b[1]);
    k.to = a[1];
    k.from = b[0];
    return k;
}

static void tell(struct child k, char c) {
    char r = 0;
    if (write(k.to, &c, 1) != 1 || (c != 'q' && read(k.from, &r, 1) != 1) || r == '!') printf("link told-%c: failed\n", c);
}

static void done(struct child k) {
    tell(k, 'q');
    close(k.to);
    close(k.from);
    waitpid(k.p, 0, 0);
}

static int copy(const char *from, const char *to) {
    static char b[65536];
    int i = open(from, O_RDONLY), o = open(to, O_WRONLY | O_CREAT | O_TRUNC, 0755);
    ssize_t n = -1;
    while (i >= 0 && o >= 0 && (n = read(i, b, sizeof b)) > 0) if (write(o, b, n) != n) return -1;
    if (i >= 0) close(i);
    if (o >= 0) close(o);
    return n == 0 ? 0 : -1;
}

static void shape(const char *who, pid_t p) {
    char name[64];
    struct stat s;
    for (int i = 0; i < 3; i++) {
        snprintf(name, sizeof name, "%s-shape-%s", who, kinds[i]);
        if (lstat(at(p, kinds[i]), &s) != 0) printf("link %s: errno %d\n", name, errno);
        else printf("link %s: mode %o size %lld uid %u gid %u\n", name, s.st_mode, (long long)s.st_size, s.st_uid, s.st_gid);
    }
}

static void listed(const char *name, pid_t p) {
    int seen[3] = {0, 0, 0};
    DIR *d = opendir(at(p, ""));
    struct dirent *e;
    while (d && (e = readdir(d))) for (int i = 0; i < 3; i++) if (!strcmp(e->d_name, kinds[i])) seen[i] += e->d_type == DT_LNK ? 1 : 100;
    if (d) closedir(d);
    printf("link %s: cwd %d exe %d root %d\n", name, seen[0], seen[1], seen[2]);
}

static void all_three(const char *who, pid_t p) {
    char name[64];
    for (int i = 0; i < 3; i++) {
        snprintf(name, sizeof name, "%s-%s", who, kinds[i]);
        text(name, at(p, kinds[i]));
    }
}

static void facts(const char *me) {
    char b[512];
    mkdir(TOP, 0755);
    mkdir(TOP "/a", 0755);
    mkdir(TOP "/b", 0755);
    mkdir(TOP "/c", 0755);
    said("copy", copy(me, TOP "/prog"));
    int f = open(TOP "/b/note", O_WRONLY | O_CREAT, 0644);
    if (f >= 0) { if (write(f, "note", 4) != 4) printf("link note: failed\n"); close(f); }

    said("chdir", chdir(TOP "/a"));
    text("self-cwd", "/proc/self/cwd");
    text("self-root", "/proc/self/root");
    text("own-cwd", at(getpid(), "cwd"));
    printf("link short: %zd\n", readlink("/proc/self/cwd", b, 4));
    said("none", readlink("/proc/self/cwd", b, 0));

    struct child k = start(TOP "/prog");
    tell(k, 'b');
    all_three("other", k.p);
    shape("other", k.p);
    listed("listed", k.p);
    same("follow-cwd", at(k.p, "cwd"), TOP "/b");
    same("follow-exe", at(k.p, "exe"), TOP "/prog");
    same("follow-root", at(k.p, "root"), "/");
    first_bytes("through-cwd", at(k.p, "cwd/note"));
    first_bytes("through-root", at(k.p, "root" TOP "/b/note"));
    first_bytes("open-exe", at(k.p, "exe"));
    opened("opened-exe", at(k.p, "exe"));
    opened("opened-cwd", at(k.p, "cwd"));
    runs("run-exe", at(k.p, "exe"));
    said("nofollow", open(at(k.p, "cwd"), O_RDONLY | O_NOFOLLOW));
    said("under-exe", open(at(k.p, "exe/x"), O_RDONLY));
    said("make-through", mkdir(at(k.p, "cwd/made"), 0755));
    said("made", access(TOP "/b/made", F_OK));
    said("enter", chdir(at(k.p, "cwd")));
    printf("link entered: %s\n", getcwd(b, sizeof b) ? b : "no name");
    said("back", chdir(TOP "/a"));

    tell(k, 'c');
    text("moved-cwd", at(k.p, "cwd"));
    said("rename", rename(TOP "/c", TOP "/d"));
    text("renamed-cwd", at(k.p, "cwd"));
    said("rmdir", rmdir(TOP "/d"));
    text("removed-cwd", at(k.p, "cwd"));
    opened("opened-removed-cwd", at(k.p, "cwd"));
    said("rename-exe", rename(TOP "/prog", TOP "/gone"));
    text("renamed-exe", at(k.p, "exe"));
    said("unlink-exe", unlink(TOP "/gone"));
    text("removed-exe", at(k.p, "exe"));
    first_bytes("open-removed-exe", at(k.p, "exe"));
    opened("opened-removed-exe", at(k.p, "exe"));
    runs("run-removed-exe", at(k.p, "exe"));
    tell(k, '/');
    text("root-cwd", at(k.p, "cwd"));
    tell(k, 'p');
    same("self-seen-from-outside", at(k.p, "cwd"), at(k.p, ""));
    tell(k, '/');

    /* who may look: ptrace(2)'s read access, by the file-system ids */
    struct child u = start(0), v = start(0);
    tell(u, 'b');
    tell(u, 'u');
    tell(v, 'b');
    tell(v, 'u');
    text("root-sees-user", at(u.p, "cwd"));
    fflush(stdout);
    pid_t p = fork();
    if (p == 0) {
        if (setgid(USER) || setuid(USER)) _exit(1);
        all_three("user-sees-root", k.p);
        said("user-through-root", access(at(k.p, "cwd/tmp"), F_OK));
        said("user-lstat", lstat(at(k.p, "cwd"), &(struct stat){0}));
        text("user-sees-closed", at(u.p, "cwd"));
        text("user-self", "/proc/self/cwd");
        _exit(0);
    }
    waitpid(p, 0, 0);
    tell(v, 'd');
    p = fork();
    if (p == 0) {
        if (setgid(USER) || setuid(USER)) _exit(1);
        text("user-sees-own", at(v.p, "cwd"));
        _exit(0);
    }
    waitpid(p, 0, 0);
    done(u);
    done(v);
    done(k);

    pid_t z = fork();
    if (z == 0) _exit(0);
    nap(300);
    all_three("ended", z);
    listed("ended-listed", z);
    waitpid(z, 0, 0);
    all_three("reaped", z);
    all_three("nobody", 999999);
}

static inline uint64_t tsc(void) {
    uint32_t a, d;
    __asm__ volatile("lfence; rdtsc; lfence" : "=a"(a), "=d"(d));
    return (uint64_t)d << 32 | a;
}

static void cost(void) {
    static const char *const path[] = {"/proc/self/fd/0", "/proc/self/cwd", "/proc/self/exe", "/proc/self/root"};
    char b[512];
    said("chdir", chdir("/tmp"));
    uint64_t t0 = tsc();
    unsigned long n = 1000000;
    __asm__ volatile("1: dec %0; jnz 1b" : "+r"(n));
    printf("count loop %llu\n", (unsigned long long)(tsc() - t0));
    for (int i = 0; i < 4; i++) {
        uint64_t best = UINT64_MAX;
        ssize_t r = 0;
        for (int k = 0; k < 401; k++) {
            t0 = tsc();
            r = readlink(path[i], b, sizeof b);
            uint64_t t = tsc() - t0;
            if (t < best) best = t;
        }
        printf("count %s length %zd lowest %llu\n", path[i], r, (unsigned long long)best);
    }
    /* a neighbour's name, which a walk compares with these three on its way */
    uint64_t best = UINT64_MAX;
    for (int k = 0; k < 401; k++) {
        t0 = tsc();
        int fd = open("/proc/self/stat", O_RDONLY);
        uint64_t t = tsc() - t0;
        close(fd);
        if (t < best) best = t;
    }
    printf("count open-stat length 0 lowest %llu\n", (unsigned long long)best);
}

int main(int argc, char **argv) {
    int guest = getpid() == 1 && argc < 2;
    char line[1024] = "";
    if (argc > 1 && !strcmp(argv[1], "obey")) obey(IN, OUT);
    if (argc > 1 && !strcmp(argv[1], "seven")) return 7;
    setvbuf(stdout, 0, _IONBF, 0);
    if (guest) {
        mkdir("/dev", 0755);
        mkdir("/proc", 0555);
        mkdir("/tmp", 01777);
        mount("dev", "/dev", "devtmpfs", 0, "mode=755");
        int c = open("/dev/console", O_RDWR);
        if (c >= 0) { dup2(c, 0); dup2(c, 1); dup2(c, 2); if (c > 2) close(c); }
        mount("proc", "/proc", "proc", 0, 0);
        nap(2000);
        int fd = open("/proc/cmdline", O_RDONLY);
        if (fd >= 0) { if (read(fd, line, sizeof line - 1) < 0) line[0] = 0; close(fd); }
    }
    printf("links begin\n");
    if ((argc > 1 && !strcmp(argv[1], "cost")) || strstr(line, "monitor=links-cost")) cost();
    else facts(guest ? "/init" : "/bin/links");
    printf("links end\n");
    if (guest) { tcdrain(1); nap(1000); reboot(RB_POWER_OFF); }
    return 0;
}
