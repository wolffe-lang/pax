/* tests/mpx6-smp.d/lbinit.c: the Linux bar's first process in its Linux guest (notes/linux-bar.md), /init in the one
 * initramfs both kernels boot (PAX runs /etc/pax-run and never this). It mounts proc, sysfs and devtmpfs, takes ttyS0
 * for its output, prints what the guest says of itself as `LB-GUEST KEY VALUE` lines (rows.py's LB-LABEL and
 * LB-GUEST read them), runs /etc/lb-run's one command line (the same as /etc/pax-run's) and waits for it, then powers
 * the machine off, which ends QEMU.
 *   LB-GUEST uname RELEASE VERSION          /proc/sys/kernel/osrelease and version
 *   LB-GUEST cmdline …, thp …, clocksource …, clocksources …, online …, affinity N
 *   LB-GUEST siblings CPU LIST              each processor's thread_siblings_list
 *   LB-GUEST kmsg TEXT                      the kernel log's lines that name the hypervisor, the clock or preemption
 *   LB-GUEST vuln NAME: TEXT                /sys/devices/system/cpu/vulnerabilities, one line each
 *   LB-GUEST run LINE, then the command's own output, then LB-GUEST exit STATUS
 * Static, glibc; the Linux-only calls by x86-64 number, so it reads the same anywhere:
 *   gcc -O2 -static -Wall -Wextra -o lbinit lbinit.c */
#include <sys/types.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define NR_MOUNT 165
#define NR_REBOOT 169
#define NR_SCHED_GETAFFINITY 204
#define REBOOT_MAGIC1 0xfee1deadL
#define REBOOT_MAGIC2 672274793L
#define REBOOT_POWER_OFF 0x4321fedcL

static void mnt(const char *src, const char *dir, const char *type) {
    mkdir(dir, 0755);
    syscall(NR_MOUNT, src, dir, type, 0L, 0L);
}
/* FILE's text, newlines turned to spaces and the last one dropped; "-" when it cannot be read */
static char *slurp(const char *path, char *b, size_t n) {
    int fd = open(path, O_RDONLY);
    ssize_t k = fd < 0 ? -1 : read(fd, b, n - 1);
    if (fd >= 0) close(fd);
    if (k <= 0) { snprintf(b, n, "-"); return b; }
    b[k] = 0;
    while (k > 0 && b[k - 1] == '\n') b[--k] = 0;
    for (char *p = b; *p; p++) if (*p == '\n') *p = ' ';
    return b;
}
static void say(const char *key, const char *path) {
    char b[4096];
    printf("LB-GUEST %s %s\n", key, slurp(path, b, sizeof b));
}
static int affinity(void) {
    unsigned long mask[16];
    memset(mask, 0, sizeof mask);
    long r = syscall(NR_SCHED_GETAFFINITY, 0L, (long)sizeof mask, mask);
    int n = 0;
    for (long i = 0; i < r / (long)sizeof mask[0]; i++) n += __builtin_popcountl(mask[i]);
    return r <= 0 ? -1 : n;
}
static void kmsg(void) {
    static const char *const keep[] = { "Hypervisor", "clocksource", "Preempt", "tsc:", "TSC", "kvm", "paravirt" };
    int fd = open("/dev/kmsg", O_RDONLY | O_NONBLOCK);
    if (fd < 0) { puts("LB-GUEST kmsg -"); return; }
    char b[2048];
    for (;;) {
        ssize_t k = read(fd, b, sizeof b - 1);
        if (k < 0 && errno == EPIPE) continue; /* a record overwritten under us */
        if (k <= 0) break;
        b[k] = 0;
        char *text = strchr(b, ';');
        if (!text) continue;
        text++;
        text[strcspn(text, "\n")] = 0;
        for (size_t i = 0; i < sizeof keep / sizeof keep[0]; i++)
            if (strstr(text, keep[i])) { printf("LB-GUEST kmsg %s\n", text); break; }
    }
    close(fd);
}
int main(void) {
    mnt("proc", "/proc", "proc");
    mnt("sysfs", "/sys", "sysfs");
    mnt("devtmpfs", "/dev", "devtmpfs");
    int fd = open("/dev/ttyS0", O_RDWR | O_NOCTTY);
    if (fd >= 0) {
        dup2(fd, 0);
        dup2(fd, 1);
        dup2(fd, 2);
        if (fd > 2) close(fd);
    }
    setvbuf(stdout, 0, _IONBF, 0);
    char rel[256], ver[512], b[4096], path[128];
    printf("LB-GUEST uname %s %s\n", slurp("/proc/sys/kernel/osrelease", rel, sizeof rel),
           slurp("/proc/sys/kernel/version", ver, sizeof ver));
    say("cmdline", "/proc/cmdline");
    say("thp", "/sys/kernel/mm/transparent_hugepage/enabled");
    say("clocksource", "/sys/devices/system/clocksource/clocksource0/current_clocksource");
    say("clocksources", "/sys/devices/system/clocksource/clocksource0/available_clocksource");
    say("online", "/sys/devices/system/cpu/online");
    printf("LB-GUEST affinity %d\n", affinity());
    for (int i = 0; i < 256; i++) {
        snprintf(path, sizeof path, "/sys/devices/system/cpu/cpu%d/topology/thread_siblings_list", i);
        if (access(path, R_OK)) break;
        printf("LB-GUEST siblings %d %s\n", i, slurp(path, b, sizeof b));
    }
    kmsg();
    DIR *d = opendir("/sys/devices/system/cpu/vulnerabilities");
    struct dirent *e;
    while (d && (e = readdir(d))) {
        if (e->d_name[0] == '.') continue;
        snprintf(path, sizeof path, "/sys/devices/system/cpu/vulnerabilities/%.60s", e->d_name);
        printf("LB-GUEST vuln %s: %s\n", e->d_name, slurp(path, b, sizeof b));
    }
    if (d) closedir(d);
    char line[512];
    slurp("/etc/lb-run", line, sizeof line);
    printf("LB-GUEST run %s\n", line);
    char *args[32];
    int n = 0;
    for (char *t = strtok(line, " "); t && n < 31; t = strtok(0, " ")) args[n++] = t;
    args[n] = 0;
    int st = -1;
    pid_t p = n ? fork() : -1;
    if (p == 0) {
        execv(args[0], args);
        _exit(127);
    }
    if (p > 0 && waitpid(p, &st, 0) != p) st = -1;
    printf("LB-GUEST exit %d\n", st < 0 ? -1 : WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st));
    sync();
    syscall(NR_REBOOT, REBOOT_MAGIC1, REBOOT_MAGIC2, REBOOT_POWER_OFF, 0L);
    for (;;) pause();
}
