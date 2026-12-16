/* homeprobe: what a program run by PAX sees of /home and of / once the fstab table is read (#599).
 * One line each, on the console: the kernel's per-entry status file, a create and a mkdir below /home (a
 * scripted writer), a listing of /, then DONE. Every answer is the call's own: errno 0 means it succeeded. */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

int main(void) {
    char buf[4096];
    int fd = open("/proc/pax-fstab", O_RDONLY);
    if (fd < 0) {
        printf("PROBE fstab errno=%d\n", errno);
    } else {
        ssize_t n = read(fd, buf, sizeof buf - 1);
        close(fd);
        if (n < 0) {
            printf("PROBE fstab errno=%d\n", errno);
        } else {
            buf[n] = 0;
            printf("PROBE fstab errno=0\n");
            for (char *line = strtok(buf, "\n"); line; line = strtok(NULL, "\n")) printf("PROBE fstab-line %s\n", line);
        }
    }
    errno = 0;
    fd = open("/home/probe-written", O_CREAT | O_WRONLY | O_TRUNC, 0644);
    int created = fd < 0 ? errno : 0;
    if (fd >= 0) {
        if (write(fd, "x", 1) != 1) created = errno ? errno : -1;
        if (fsync(fd) != 0 && created == 0) created = errno;
        close(fd);
    }
    printf("PROBE create errno=%d\n", created);
    errno = 0;
    printf("PROBE mkdir errno=%d\n", mkdir("/home/probe-dir", 0755) == 0 ? 0 : errno);
    DIR *d = opendir("/");
    if (!d) {
        printf("PROBE ls-root errno=%d\n", errno);
    } else {
        int entries = 0, home = 0;
        struct dirent *e;
        while ((e = readdir(d))) {
            entries++;
            if (strcmp(e->d_name, "home") == 0) home = 1;
        }
        closedir(d);
        printf("PROBE ls-root errno=0 entries=%d home=%d\n", entries, home);
    }
    printf("PROBE DONE\n");
    fflush(stdout);
    sync();
    return 0;
}
