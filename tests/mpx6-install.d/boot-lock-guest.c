/* The first program of boot-lock-guest.py's guest: runs the shipped pax-boot on two installed disks, holds their locks,
 * stops its real paxfat in the middle of a write, and prints one line an answer. Test only, on disposable disks.
 *
 * /rows holds two words: where the first disk's system is mounted (`/`, or a directory in a rescue session) and the
 * file system's type. The second disk is always /mnt/b. */
#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define LOCK "/var/lib/pax-update/lock"
#define B "/mnt/b"
static char first[64] = "/", type[8] = "ext3";

static void nap(void) {
    struct timespec t = {0, 2000000};
    nanosleep(&t, NULL);
}

static pid_t start(int out, unsigned uid, const char *root, const char *disk, const char *verb) {
    const char *a[8];
    int n = 0;
    a[n++] = "/bin/pax-boot";
    if (strcmp(root, "/")) { a[n++] = "--root"; a[n++] = root; }
    if (disk) { a[n++] = "--disk"; a[n++] = disk; }
    a[n++] = verb;
    a[n] = NULL;
    pid_t p = fork();
    if (p) return p;
    dup2(open("/dev/null", O_RDONLY), 0);
    dup2(out, 1);
    dup2(out, 2);
    if (uid && (setgid(uid) || setuid(uid))) _exit(125);
    execv(a[0], (char **)a);
    _exit(126);
}

/* Every line of the answer, after its row's name; then the exit status. */
static void ask(const char *row, unsigned uid, const char *root, const char *disk, const char *verb) {
    static char text[16384];
    int p[2], st = -1;
    size_t n = 0;
    ssize_t k;
    if (pipe2(p, O_CLOEXEC)) return;
    pid_t child = start(p[1], uid, root, disk, verb);
    close(p[1]);
    while (n < sizeof text - 1 && (k = read(p[0], text + n, sizeof text - 1 - n)) > 0) n += (size_t)k;
    text[n] = 0;
    close(p[0]);
    waitpid(child, &st, 0);
    for (char *s = strtok(text, "\n"); s; s = strtok(NULL, "\n")) printf("SAID %s: %s\n", row, s);
    printf("EXIT %s: %d\n", row, WIFEXITED(st) ? WEXITSTATUS(st) : 256 + WTERMSIG(st));
}

static const char *under(const char *root, const char *path) {
    static char s[256];
    snprintf(s, sizeof s, "%s%s", strcmp(root, "/") ? root : "", path);
    return s;
}

/* 0 when taken, 1 when somebody has it, 2 for anything else. */
static int take(const char *path, int how, int *fd) {
    *fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (*fd < 0) return 2;
    if (!flock(*fd, how | LOCK_NB)) return 0;
    return errno == EWOULDBLOCK ? 1 : 2;
}

static int state(const char *path) {
    int fd, r = take(path, LOCK_EX, &fd);
    if (fd >= 0) close(fd);
    return r;
}

/* The writing paxfat `parent` runs, or 0: its command line, by verb. */
static pid_t writer(pid_t parent, char *verb) {
    DIR *d = opendir("/proc");
    struct dirent *e;
    pid_t found = 0;
    while (d && !found && (e = readdir(d))) {
        char path[300], line[512], *a = line;
        pid_t pid = atoi(e->d_name), up = 0;
        if (!isdigit((unsigned char)e->d_name[0]) || pid == parent) continue;
        snprintf(path, sizeof path, "/proc/%d/cmdline", (int)pid);
        int fd = open(path, O_RDONLY);
        ssize_t n = fd < 0 ? 0 : read(fd, line, sizeof line - 1);
        if (fd >= 0) close(fd);
        if (n <= 0) continue;
        line[n] = 0;
        if (!strstr(line, "paxfat")) continue;
        for (; a < line + n; a += strlen(a) + 1)
            if (!strcmp(a, "copy") || !strcmp(a, "replace") || !strcmp(a, "remove")) { strcpy(verb, a); up = 1; }
        if (up) found = pid;
    }
    if (d) closedir(d);
    return found;
}

static void orphan(void) {
    char verb[16] = "none", path[64], line[512] = "";
    int p[2], st;
    if (pipe2(p, O_CLOEXEC)) return;
    pid_t boot = start(p[1], 0, B, NULL, "sync"), fat = 0;
    close(p[1]);
    while (!(fat = writer(boot, verb)) && waitpid(boot, &st, WNOHANG) == 0) ;
    if (fat) kill(fat, SIGSTOP);
    kill(boot, SIGKILL);
    waitpid(boot, &st, 0);
    for (int i = 0; i < 100; i++) nap();
    snprintf(path, sizeof path, "/proc/%d/stat", (int)fat);
    int fd = open(path, O_RDONLY);
    if (fd >= 0) { if (read(fd, line, sizeof line - 1) < 0) line[0] = 0; close(fd); }
    char *s = strrchr(line, ')');
    printf("ORPHAN paxfat %s state %c\n", verb, s && s[1] ? s[2] : '?');
    printf("ORPHAN lock %d directory %d\n", state(under(B, LOCK)), state(B));
    ask("orphan-next", 0, B, NULL, "sync");
    if (fat) kill(fat, SIGCONT);
    int tries = 0;
    while (tries < 15000 && state(under(B, LOCK)) == 1) { nap(); tries++; }
    printf("ORPHAN then %d\n", state(under(B, LOCK)));
    close(p[0]);
    ask("orphan-after", 0, B, NULL, "sync");
}

static void on(const char *dev, const char *dir) {
    mkdir(dir, 0755);
    if (mount(dev, dir, type, 0, "")) printf("TROUBLE mount %s: errno %d\n", dev, errno);
}

int main(void) {
    int fd;
    setbuf(stdout, NULL);
    FILE *f = fopen("/rows", "r");
    if (!f || fscanf(f, "%63s %7s", first, type) != 2) printf("TROUBLE /rows\n");
    if (f) fclose(f);
    int rescue = strcmp(first, "/") != 0;
    if (rescue) on("/dev/vda2", first);
    on("/dev/vdb2", B);
    ask("status", 0, first, NULL, "status");
    ask("status-user", 1000, first, NULL, "status");
    ask("sync-user", 1000, first, NULL, "sync");
    ask("in-step", 0, first, NULL, "sync");
    ask("other-disk", 0, B, "/dev/vda", "sync");
    ask("nested", 0, under(first, "/nested"), NULL, "sync");
    /* Only the second disk's update lock: its writers stop there, the first disk's go on. */
    int held = take(under(B, LOCK), LOCK_EX, &fd);
    printf("HELD lock %d directory %d\n", held, state(B));
    ask("held-sync", 0, B, NULL, "sync");
    ask("held-boot", 0, B, NULL, "boot");
    ask("held-status", 0, B, NULL, "status");
    ask("held-other", 0, first, NULL, "sync");
    close(fd);
    held = take(under(B, LOCK), LOCK_SH, &fd);
    printf("SHARED lock %d\n", held);
    ask("shared-status", 0, B, NULL, "status");
    ask("shared-sync", 0, B, NULL, "sync");
    close(fd);
    /* The record of an initialized root damaged, its database whole. */
    char record[256];
    snprintf(record, sizeof record, "%s", under(B, "/etc/pax-install/package-state"));
    close(open(record, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0644));
    ask("damaged-sync", 0, B, NULL, "sync");
    ask("damaged-status", 0, B, NULL, "status");
    ask("damaged-status-user", 1000, B, NULL, "status");
    unlink(record);
    orphan();
    ask("last-status", 0, B, NULL, "status");
    if (umount(B)) printf("TROUBLE umount: errno %d\n", errno);
    if (rescue && umount(first)) printf("TROUBLE umount: errno %d\n", errno);
    printf("ROWS end\n");
    sync();
    reboot(RB_AUTOBOOT);
    for (;;) pause();
}
