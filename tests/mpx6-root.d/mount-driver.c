/* Guest only. Execute a tab-separated plan without a shell. Report the exit
   status, stdout and stderr separately. The driver never calls mount itself.
   Stay alive until QMP cuts the guest: a clean disk must be umount's doing,
   not the result of the kernel's normal shutdown. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static int held = -1, raw = -1;
static const char *out = "/tmp/stdout", *err = "/tmp/stderr";
static void stop(const char *s) {
    printf("DRIVER error %s %d\n", s, errno);
    for (;;) pause();
}

static int output(const char *path) {
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) stop(path);
    return fd;
}

static void show(const char *path) {
    char data[8193];
    int fd = open(path, O_RDONLY);
    if (fd < 0) stop(path);
    int n = 0;
    for (;;) {
        ssize_t r = read(fd, data + n, sizeof(data) - n);
        if (r < 0) stop("read");
        if (!r) break;
        n += r;
        if (n >= (int)sizeof(data)) stop("oversize");
    }
    close(fd);
    for (int i = 0; i < n; i++) printf("%02x", (unsigned char)data[i]);
}

static int command(char **v, int o, int e) {
    int status;
    pid_t p = fork();
    if (p < 0) stop("fork");
    if (!p) {
        if (dup2(o, 1) < 0 || dup2(e, 2) < 0) _exit(125);
        close(o); close(e);
        if (held >= 0) close(held);
        if (raw >= 0) close(raw);
        if (!strcmp(v[0], "user") && (setgid(1000) || setuid(1000))) _exit(126);
        execv(v[1], v + 1);
        _exit(127);
    }
    if (waitpid(p, &status, 0) != p || !WIFEXITED(status)) stop("wait");
    return WEXITSTATUS(status);
}

/* The host waits for the guest to request each insertion or removal.
 * Do not start a command until PAX, not just QMP, confirms the change. */
static void media(const char *event, const char *path, int want) {
    struct stat st;
    int found = stat(path, &st) == 0;
    if ((!found && errno != ENOENT) || found == want) stop("media precondition");
    printf("MEDIA %s-%s\n", want ? "add" : "remove", event);
    for (int i = 0; i < 400; i++) {
        if (!stat(path, &st)) {
            if (want && S_ISBLK(st.st_mode)) return;
        } else if (errno == ENOENT && !want) return;
        usleep(50000);
    }
    stop("media transition");
}

static int run(char **v, int o, int e) {
    if (!strcmp(v[0], "root") || !strcmp(v[0], "user")) return command(v, o, e);
    if (!strcmp(v[0], "read")) {
        int fd = open(v[1], O_RDONLY);
        if (fd < 0) return errno;
        char buf[1024];
        ssize_t r;
        while ((r = read(fd, buf, sizeof(buf))) > 0)
            if (write(o, buf, r) != r) stop("copy");
        if (r < 0) stop("read");
        close(fd);
    } else if (!strcmp(v[0], "table") || !strcmp(v[0], "write")) {
        int fd = open(v[1], O_CREAT | O_TRUNC | O_WRONLY, 0644);
        if (fd < 0) return errno;
        size_t n = strlen(v[2]);
        if (!strcmp(v[0], "table")) {
            if (n % 2) stop("table");
            n /= 2;
            for (size_t i = 0; i < n; i++) {
                char pair[] = {v[2][2*i], v[2][2*i+1], 0};
                v[2][i] = strtol(pair, NULL, 16);
            }
        }
        if (write(fd, v[2], n) != (ssize_t)n || close(fd)) stop("write");
    } else if (!strcmp(v[0], "add") || !strcmp(v[0], "remove")) {
        media(v[1], v[2], !strcmp(v[0], "add"));
    } else if (!strcmp(v[0], "raw-open")) {
        raw = open(v[1], O_RDONLY);
        if (raw < 0) stop("raw open");
    } else if (!strcmp(v[0], "raw-read")) {
        char buf[512];
        ssize_t n = pread(raw, buf, sizeof buf, atoi(v[1]));
        if (n < 0) return errno;
        if (n != (ssize_t)sizeof buf) stop("short raw read");
    } else if (!strcmp(v[0], "raw-close")) {
        if (close(raw)) stop("raw close");
        raw = -1;
    } else if (!strcmp(v[0], "hold-write")) {
        held = open(v[1], O_WRONLY);
        if (held < 0) stop("hold for write");
    } else if (!strcmp(v[0], "overwrite")) {
        if (lseek(held, 0, SEEK_SET) != 0) stop("rewind");
        ssize_t n = write(held, v[1], strlen(v[1]));
        if (n < 0) return errno;
        if (n != (ssize_t)strlen(v[1])) stop("short overwrite");
    } else if (!strcmp(v[0], "fsync")) {
        if (fsync(held) != 0) return errno;
    } else if (!strcmp(v[0], "hold")) {
        held = open(v[1], O_RDONLY);
        if (held < 0) return errno;
    } else if (!strcmp(v[0], "drop")) {
        if (close(held)) return errno;
        held = -1;
    } else if (!strcmp(v[0], "cd")) {
        if (chdir(v[1])) return errno;
    } else if (!strcmp(v[0], "rm")) {
        if (unlink(v[1])) return errno;
    } else if (!strcmp(v[0], "mkdir")) {
        if (mkdir(v[1], 0755)) return errno;
    } else if (!strcmp(v[0], "link")) {
        if (symlink(v[1], v[2])) return errno;
    } else stop("instruction");
    return 0;
}

int main(void) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    FILE *f = fopen("/etc/mount-plan", "r");
    if (!f) stop("plan");
    char buf[16384];
    int seq = 0;
    while (fgets(buf, sizeof(buf), f)) {
        char *p = buf, *v[32];
        size_t n = strlen(buf);
        if (!n || buf[n-1] != '\n') stop("line");
        buf[n-1] = 0;
        int count = 0;
        while (p && count < 31) v[count++] = strsep(&p, "\t");
        if (p || count < 2) stop("fields");
        v[count] = NULL;
        int o = output(out), e = output(err);
        int result = run(v, o, e);
        close(o); close(e);
        printf("DRIVER %d %d ", ++seq, result);
        show(out); putchar(' '); show(err); puts(".");
    }
    if (ferror(f)) stop("plan read");
    printf("DRIVER done %d\n", seq);
    for (;;) pause();
}
