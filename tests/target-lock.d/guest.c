/* The first program of guest.py's guest: mounts the other disks, asks the probe about each root, prints one line an
 * answer, and restarts the machine. Test only; it changes nothing but the disposable disks' empty directories. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define LOCK "/var/lib/pax-update/lock"

static void ask(const char *row, const char *a, const char *b, const char *c, const char *d) {
    int p[2], st = -1;
    char out[4096] = "";
    size_t n = 0;
    ssize_t k;
    if (pipe(p)) { printf("GUEST %s: pipe %d\n", row, errno); return; }
    pid_t child = fork();
    if (child == 0) {
        int null = open("/dev/null", O_RDONLY);
        dup2(null, 0);
        dup2(p[1], 1);
        close(p[0]);
        close(p[1]);
        execl("/probe", "/probe", a, b, c, d, (char *)NULL);
        _exit(126);
    }
    close(p[1]);
    while (n < sizeof out - 1 && (k = read(p[0], out + n, sizeof out - 1 - n)) > 0) n += (size_t)k;
    out[n] = 0;
    close(p[0]);
    waitpid(child, &st, 0);
    out[strcspn(out, "\n")] = 0;
    printf("GUEST %s: %s%s\n", row, out, WIFEXITED(st) && WEXITSTATUS(st) == 0 ? "" : " (failed)");
}

static void on(const char *dev, const char *dir, const char *type) {
    mkdir(dir, 0755);
    if (mount(dev, dir, type, 0, "")) printf("GUEST mount %s on %s: errno %d\n", dev, dir, errno);
}

static void off(const char *dir) {
    if (umount(dir)) printf("GUEST umount %s: errno %d\n", dir, errno);
}

int main(int argc, char **argv) {
    const char *fs = "ext3";
    char deep[4096] = "/deep";
    setbuf(stdout, NULL);
    FILE *f = fopen("/fs", "r");
    static char type[8];
    if (f && fscanf(f, "%7s", type) == 1) fs = type;
    (void)argc; (void)argv;
    ask("running-root", "root", "/", NULL, NULL);
    ask("running-admit", "admit", "/", "exclusive", "running");
    /* The kernel mounts four volumes at once, `/` among them: b and d stay, the others come and go. */
    on("/dev/vdb2", "/mnt/b", fs);
    on("/dev/vdd2", "/mnt/d", fs);
    ask("mounted-root", "root", "/mnt/b", NULL, NULL);
    ask("mounted-admit", "admit", "/mnt/b", "exclusive", "mounted");
    ask("unmarked", "admit", "/mnt/d", "exclusive", "mounted");
    on("/dev/vdc2", "/mnt/c", fs);
    ask("copied-tree", "admit", "/mnt/c", "exclusive", "mounted");
    off("/mnt/c");
    on("/dev/sdb2", "/mnt/e", fs);
    ask("damaged-second-table", "admit", "/mnt/e", "exclusive", "mounted");
    off("/mnt/e");
    on("/dev/sdc2", "/mnt/f", fs);
    ask("enlarged-disk", "admit", "/mnt/f", "exclusive", "mounted");
    off("/mnt/f");
    /* A directory inside the running volume, with a sound copy of its lock. */
    ask("nested-state", "state", "/nested", NULL, NULL);
    ask("nested-root", "root", "/nested", NULL, NULL);
    ask("nested-admit", "admit", "/nested", "exclusive", "mounted");
    ask("inner-directory", "root", "/var/lib", NULL, NULL);
    int fd = open(LOCK, O_RDONLY | O_NOFOLLOW);
    printf("GUEST held: %d\n", fd < 0 ? -1 : flock(fd, LOCK_EX | LOCK_NB));
    ask("nested-admit-while-held", "admit", "/nested", "exclusive", "mounted");
    ask("running-while-held", "admit", "/", "exclusive", "running");
    ask("other-disk-while-held", "admit", "/mnt/b", "exclusive", "mounted");
    close(fd);
    ask("running-after", "admit", "/", "exclusive", "running");
    ask("proof-again", "again", "/mnt/b", "/mnt/d", NULL);
    /* A memory file system: as a root, and over a sound lock. */
    on("tmpfs", "/mnt/t", "tmpfs");
    ask("memory-root", "root", "/mnt/t", NULL, NULL);
    off("/mnt/t");
    on("tmpfs", "/mnt/b/var/lib/pax-update", "tmpfs");
    ask("covered-lock", "state", "/mnt/b", NULL, NULL);
    off("/mnt/b/var/lib/pax-update");
    ask("uncovered-lock", "state", "/mnt/b", NULL, NULL);
    /* A mount point so long that the kernel's one-page table cannot hold it. */
    mkdir(deep, 0755);
    for (int i = 0; i < 15; i++) {
        size_t n = strlen(deep);
        deep[n++] = '/';
        memset(deep + n, 'a' + i, 250);
        deep[n + 250] = 0;
        if (mkdir(deep, 0755)) printf("GUEST mkdir %d: errno %d\n", i, errno);
    }
    on("tmpfs", deep, "tmpfs");
    struct stat st;
    char *all = malloc(16384);
    int t = open("/proc/self/mountinfo", O_RDONLY);
    size_t got = 0;
    ssize_t k;
    while ((k = read(t, all + got, 16384 - got)) > 0) got += (size_t)k;
    close(t);
    printf("GUEST table-bytes: %zu\n", got);
    ask("cut-table", "root", "/", NULL, NULL);
    off(deep);
    ask("whole-table-again", "root", "/", NULL, NULL);
    printf("GUEST root-inode: %llu\n", stat("/", &st) ? 0ULL : (unsigned long long)st.st_ino);
    printf("GUEST end\n");
    sync();
    reboot(RB_AUTOBOOT);
    for (;;) pause();
}
