/* A guest's first program that does what /script says, a line at a time, and prints one line an answer. Test only: for
 * programs that take the update lock, on disposable disks. The words are split at blanks; there is no quoting.
 *
 *   mount DEV DIR TYPE | umount DIR | empty PATH | remove PATH
 *   ask ROW UID HOME PROGRAM [WORD...]        SAID ROW: LINE for each line, then EXIT ROW: STATUS
 *   hold PATH shared|exclusive                HELD PATH: 0 taken, 1 somebody has it, 2 anything else; kept until `drop`
 *   try ROW PATH                              TRY ROW: as above, let go at once
 *   sample ROW PATH UID HOME PROGRAM [WORD..] as ask, then GAPS ROW: times PATH was free after it was first held. PATH
 *                                             is first tried when PROGRAM has started a tool, so has the lock: PROGRAM
 *                                             tries once, and a look before that could be what it finds in its way
 *   release ROW PATH COUNT                    LATE ROW: how often another process found PATH held after it was let go
 *   orphan ROW NAME UID HOME PROGRAM [WORD..] stops the first process whose program ends in NAME, kills PROGRAM, and
 *                                             says ORPHAN ROW: that process's state
 *   go ROW PATH                               lets it go on, waits until PATH is free, THEN ROW: as try
 */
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

static pid_t stopped;
static int kept = -1;

static void nap(void) {
    struct timespec t = {0, 2000000};
    nanosleep(&t, NULL);
}

/* 0 when taken (and kept in *fd), 1 when somebody has it, 2 for anything else. */
static int take(const char *path, int how, int *fd) {
    *fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (*fd < 0) return 2;
    if (!flock(*fd, how | LOCK_NB)) return 0;
    return errno == EWOULDBLOCK ? 1 : 2;
}

static int try(const char *path) {
    int fd, r = take(path, LOCK_EX, &fd);
    if (fd >= 0) close(fd);
    return r;
}

static pid_t start(char **w, int out) {
    unsigned uid = (unsigned)atoi(w[0]);
    pid_t p = fork();
    if (p) return p;
    dup2(open("/dev/null", O_RDONLY), 0);
    dup2(out, 1);
    dup2(out, 2);
    setenv("HOME", w[1], 1);
    setenv("PATH", "/bin", 1);
    if (uid && (setgid(uid) || setuid(uid))) _exit(125);
    execv(w[2], w + 2);
    _exit(126);
}

static pid_t find(const char *name, pid_t not);

/* Whether a tool that pax-upgrade starts is running. It starts none before it has the lock. */
static int at_work(void) { return find("/paxfat", 0) || find("/paxgpt", 0) || find("/pax-install", 0); }

/* Runs w and prints its answer; with `path`, counts how often that lock is free once it was held. */
static void ask(const char *row, const char *path, char **w) {
    static char text[65536];
    int p[2], st = -1, busy = 0, gaps = 0, look = 0;
    size_t n = 0;
    ssize_t k;
    if (pipe2(p, O_CLOEXEC)) return;
    pid_t child = start(w, p[1]);
    close(p[1]);
    if (path) {
        fcntl(p[0], F_SETFL, O_NONBLOCK);
        while (waitpid(child, &st, WNOHANG) == 0) {
            int fd = -1, r = 2;
            if (!look) look = at_work();
            else r = take(path, LOCK_SH, &fd);
            if (r == 1) busy = 1;
            if (fd >= 0) close(fd);
            if (r == 0 && busy) { nap(); gaps += waitpid(child, &st, WNOHANG) == 0; }
            if (n < sizeof text - 1 && (k = read(p[0], text + n, sizeof text - 1 - n)) > 0) n += (size_t)k;
        }
        fcntl(p[0], F_SETFL, 0);
    }
    while (n < sizeof text - 1 && (k = read(p[0], text + n, sizeof text - 1 - n)) > 0) n += (size_t)k;
    text[n] = 0;
    close(p[0]);
    if (!path) waitpid(child, &st, 0);
    for (char *s = strtok(text, "\n"); s; s = strtok(NULL, "\n")) printf("SAID %s: %s\n", row, s);
    printf("EXIT %s: %d\n", row, WIFEXITED(st) ? WEXITSTATUS(st) : 256 + WTERMSIG(st));
    if (path) printf("GAPS %s: %s\n", row, busy ? (gaps ? "some" : "none") : "never held");
}

/* A process whose program's name ends in `name`, other than `not`. */
static pid_t find(const char *name, pid_t not) {
    DIR *d = opendir("/proc");
    struct dirent *e;
    pid_t found = 0;
    while (d && !found && (e = readdir(d))) {
        char path[300], line[256];
        if (!isdigit((unsigned char)e->d_name[0]) || atoi(e->d_name) == not) continue;
        snprintf(path, sizeof path, "/proc/%s/cmdline", e->d_name);
        int fd = open(path, O_RDONLY);
        ssize_t n = fd < 0 ? 0 : read(fd, line, sizeof line - 1);
        if (fd >= 0) close(fd);
        if (n <= 0) continue;
        line[n] = 0;
        size_t a = strlen(line), b = strlen(name);
        if (a >= b && !strcmp(line + a - b, name)) found = atoi(e->d_name);
    }
    if (d) closedir(d);
    return found;
}

static void orphan(const char *row, const char *name, char **w) {
    char path[64], line[512] = "";
    int st, null = open("/dev/null", O_WRONLY);
    pid_t parent = start(w, null);
    stopped = 0;
    while (!(stopped = find(name, parent)) && waitpid(parent, &st, WNOHANG) == 0) ;
    if (stopped) kill(stopped, SIGSTOP);
    kill(parent, SIGKILL);
    waitpid(parent, &st, 0);
    for (int i = 0; i < 100; i++) nap();
    snprintf(path, sizeof path, "/proc/%d/stat", (int)stopped);
    int fd = open(path, O_RDONLY);
    if (fd >= 0 && read(fd, line, sizeof line - 1) < 0) line[0] = 0;
    if (fd >= 0) close(fd);
    char *s = strrchr(line, ')');
    printf("ORPHAN %s: %c\n", row, s && s[1] ? s[2] : '-');
    close(null);
}

/* This process and a child take and close the lock in turn, `count` times each. Each is told when the other has closed
 * it, so it must be free by then. */
static void release(const char *row, const char *path, int count) {
    int to[2], from[2], late = 0;
    char b = 0;
    if (pipe2(to, O_CLOEXEC) || pipe2(from, O_CLOEXEC)) return;
    pid_t child = fork();
    if (child == 0) {
        close(to[1]);
        while (read(to[0], &b, 1) == 1) {
            b = (char)try(path);
            if (write(from[1], &b, 1) != 1) break;
        }
        _exit(0);
    }
    close(to[0]);
    close(from[1]);
    for (int i = 0; i < count; i++) {
        late += try(path) != 0;
        if (write(to[1], "x", 1) != 1 || read(from[0], &b, 1) != 1) { late = -1; break; }
        late += b != 0;
    }
    close(to[1]);
    close(from[0]);
    waitpid(child, NULL, 0);
    printf("LATE %s: %d of %d\n", row, late, 2 * count);
}

int main(void) {
    static char line[4096];
    setbuf(stdout, NULL);
    FILE *f = fopen("/script", "r");
    while (f && fgets(line, sizeof line, f)) {
        char *w[64] = {0};
        int n = 0;
        for (char *s = strtok(line, " \n"); s && n < 63; s = strtok(NULL, " \n")) w[n++] = s;
        if (!n) continue;
        int bad = 0;
        if (!strcmp(w[0], "mount")) { mkdir(w[2], 0755); bad = mount(w[1], w[2], w[3], 0, ""); }
        else if (!strcmp(w[0], "umount")) bad = umount(w[1]);
        else if (!strcmp(w[0], "empty")) { bad = close(open(w[1], O_WRONLY | O_CREAT | O_EXCL, 0644)); }
        else if (!strcmp(w[0], "remove")) bad = unlink(w[1]);
        else if (!strcmp(w[0], "ask")) ask(w[1], NULL, w + 2);
        else if (!strcmp(w[0], "sample")) ask(w[1], w[2], w + 3);
        else if (!strcmp(w[0], "hold"))
            printf("HELD %s: %d\n", w[1], take(w[1], strcmp(w[2], "shared") ? LOCK_EX : LOCK_SH, &kept));
        else if (!strcmp(w[0], "drop")) { close(kept); kept = -1; }
        else if (!strcmp(w[0], "try")) printf("TRY %s: %d\n", w[1], try(w[2]));
        else if (!strcmp(w[0], "release")) release(w[1], w[2], atoi(w[3]));
        else if (!strcmp(w[0], "orphan")) orphan(w[1], w[2], w + 3);
        else if (!strcmp(w[0], "go")) {
            if (stopped) kill(stopped, SIGCONT);
            for (int i = 0; i < 30000 && try(w[2]) == 1; i++) nap();
            printf("THEN %s: %d\n", w[1], try(w[2]));
        } else bad = 1;
        if (bad) printf("TROUBLE %s %s: errno %d\n", w[0], w[1] ? w[1] : "", errno);
    }
    printf("SCRIPT %s\n", f ? "end" : "missing");
    sync();
    reboot(RB_AUTOBOOT);
    for (;;) pause();
}
