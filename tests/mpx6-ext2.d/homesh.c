/* homesh: the account's shell in home-fail.py's login boots (#599), entered by the real /bin/login through the real
 * /bin/init, as refusal-shell.c is in mpx6-usb; and the console's root shell, as a run-list command. A deterministic
 * stand-in for a shell: what is tested is everything before a shell's first instruction (the kernel, init, login),
 * not the shell. It says what the session starts with, then answers one command a line:
 *
 *   SH start argv0=A uid=U euid=E gid=G egid=H groups=G1,G2,... cwd=C home=H
 *   create PATH   open(O_CREAT|O_WRONLY|O_TRUNC, 0644), write "x", fsync   -> SH create PATH errno=N
 *   mkdir PATH                                                            -> SH mkdir PATH errno=N
 *   stat PATH                                                             -> SH stat PATH errno=N
 *   ls PATH       readdir to the end: the entries, and whether one is home -> SH ls PATH errno=N entries=K home=0|1
 *   exit          (or the end of input)                                   -> SH exit
 *
 * `homesh report` (the console's root shell, run by the kernel): the start line, then create /root/console-written,
 * create /tmp/console-written and ls /, then SH exit, reading nothing. errno 0 means the call succeeded. */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

static int cmp_gid(const void *a, const void *b) {
    gid_t x = *(const gid_t *)a, y = *(const gid_t *)b;
    return x < y ? -1 : x > y;
}

static void start(const char *argv0) {
    gid_t g[64];
    int n = getgroups(64, g);
    char groups[64 * 12] = "";
    if (n < 0) {
        snprintf(groups, sizeof groups, "errno%d", errno);
    } else {
        qsort(g, (size_t)n, sizeof g[0], cmp_gid);
        for (int i = 0; i < n; i++) {
            size_t at = strlen(groups);
            snprintf(groups + at, sizeof groups - at, "%s%u", i ? "," : "", (unsigned)g[i]);
        }
    }
    char cwd[4096];
    if (!getcwd(cwd, sizeof cwd)) snprintf(cwd, sizeof cwd, "errno%d", errno);
    const char *home = getenv("HOME");
    printf("SH start argv0=%s uid=%u euid=%u gid=%u egid=%u groups=%s cwd=%s home=%s\n", argv0, (unsigned)getuid(),
           (unsigned)geteuid(), (unsigned)getgid(), (unsigned)getegid(), groups, cwd, home ? home : "-");
}

static int create(const char *path) {
    errno = 0;
    int fd = open(path, O_CREAT | O_WRONLY | O_TRUNC, 0644);
    if (fd < 0) return errno ? errno : -1;
    int e = 0;
    if (write(fd, "x", 1) != 1) e = errno ? errno : -1;
    if (fsync(fd) != 0 && e == 0) e = errno;
    close(fd);
    return e;
}

static void ls(const char *path) {
    errno = 0;
    DIR *d = opendir(path);
    if (!d) {
        printf("SH ls %s errno=%d entries=0 home=0\n", path, errno);
        return;
    }
    int entries = 0, home = 0;
    struct dirent *e;
    errno = 0;
    while ((e = readdir(d))) {
        entries++;
        if (strcmp(e->d_name, "home") == 0) home = 1;
    }
    int err = errno;
    closedir(d);
    printf("SH ls %s errno=%d entries=%d home=%d\n", path, err, entries, home);
}

/* The repair session uses the shipped commands, never a direct mount call.
 * Both operands are fixed guest paths; no shell interprets any input. */
static int repair(int detach) {
    int status;
    pid_t pid = fork();
    if (pid < 0) return -1;
    if (!pid) {
        if (detach) execl("/bin/umount", "umount", "/home", (char *)NULL);
        else execl("/bin/mount", "mount", "/dev/vdb", "/home", (char *)NULL);
        _exit(127);
    }
    if (waitpid(pid, &status, 0) != pid || !WIFEXITED(status)) return -1;
    return WEXITSTATUS(status);
}

static int history(void) {
    char text[256];
    const char expected[] = "/home /dev/vda failed vda -5\n";
    int fd = open("/proc/pax-fstab", O_RDONLY);
    if (fd < 0) return errno;
    ssize_t bytes = read(fd, text, sizeof text);
    close(fd);
    return bytes == (ssize_t)(sizeof expected - 1) && !memcmp(text, expected, sizeof expected - 1) ? 0 : -1;
}

static int answer(char *line) {
    line[strcspn(line, "\r\n")] = 0;
    char *sp = strchr(line, ' ');
    const char *arg = sp ? sp + 1 : "";
    if (sp) *sp = 0;
    if (strcmp(line, "exit") == 0) return 0;
    if ((!strcmp(line, "mount") || !strcmp(line, "umount")) && !strcmp(arg, "/home")) {
        printf("SH %s /home status=%d\n", line, repair(line[0] == 'u'));
    } else if (!strcmp(line, "history") && !strcmp(arg, "/home")) {
        printf("SH history /home errno=%d\n", history());
    } else if (strcmp(line, "create") == 0) {
        printf("SH create %s errno=%d\n", arg, create(arg));
    } else if (strcmp(line, "mkdir") == 0) {
        errno = 0;
        printf("SH mkdir %s errno=%d\n", arg, mkdir(arg, 0755) == 0 ? 0 : errno);
    } else if (strcmp(line, "stat") == 0) {
        struct stat st;
        errno = 0;
        printf("SH stat %s errno=%d\n", arg, stat(arg, &st) == 0 ? 0 : errno);
    } else if (strcmp(line, "ls") == 0) {
        ls(arg);
    } else if (line[0]) {
        printf("SH bad %s\n", line);
    }
    return 1;
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IONBF, 0);
    start(argv[0]);
    if (argc > 1 && strcmp(argv[1], "report") == 0) {
        char a[] = "create /root/console-written", b[] = "create /tmp/console-written", c[] = "ls /";
        answer(a);
        answer(b);
        answer(c);
    } else {
        char line[1024];
        while (fgets(line, sizeof line, stdin) && answer(line)) {
        }
    }
    printf("SH exit\n");
    sync();
    return 0;
}
