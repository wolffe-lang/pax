/* Independent observation for the installer's disposable guest fixture. */
#define _GNU_SOURCE 1
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

/* PAX's Linux x86-64 ABI: syslog(2) CLEAR and dev-kmsg SEEK_DATA. */
#define PAX_SYSLOG 103
#define KLOG_CLEAR 5
#define KMSG_SINCE_CLEAR 3
#define CAP 4096

static int inspect(const char *when)
{
    const char *prefix = "boot: /boot/initramfs.cpio from a disk: partition 1, GPT disk ";
    int fd = open("/dev/kmsg", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) { perror("open /dev/kmsg"); return -1; }
    if (lseek(fd, 0, KMSG_SINCE_CLEAR) < 0) { perror("kmsg seek"); close(fd); return -1; }
    int count = 0, ended = 0;
    for (int i = 0; i < CAP; ++i) {
        char line[8192];
        ssize_t n = read(fd, line, sizeof(line)-1);
        if (n < 0 && errno == EAGAIN) { ended = 1; break; }
        if (n <= 0) { perror("kmsg record"); close(fd); return -1; }
        line[n] = 0;
        char *end, *body = strchr(line, ';');
        long pri = strtol(line, &end, 10);
        if (*end != ',' || !body || pri < 0) { close(fd); return -1; }
        if (pri < 8 && strncmp(body+1, prefix, strlen(prefix)) == 0) {
            ++count;
            printf("PROVENANCE %s %s", when, body+1);
        }
    }
    if (close(fd) || !ended) return -1;
    printf("PROVENANCE %s kernel disk records %d\n", when, count);
    return count;
}

static int installer_status(char *const args[])
{
    pid_t pid = fork();
    if (pid < 0) { perror("fork installer"); return 1; }
    if (pid == 0) {
        execv(args[0], args);
        perror("exec installer");
        _exit(127);
    }
    int status;
    if (waitpid(pid, &status, 0) != pid || !WIFEXITED(status)) return 1;
    printf("INSTALLER-EXIT-%d\n", WEXITSTATUS(status));
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (strcmp(argv[1], "observe-review") == 0) {
        if (inspect("current") != 1 || fflush(stdout) != 0) return 1;
        char *const args[] = {"/bin/pax-install", "--guided-install", NULL};
        return installer_status(args);
    }
    if (strcmp(argv[1], "dry-run") == 0) {
        char *const args[] = {"/bin/pax-install", "--dry-run", "--target", "vda", "--seed", "transcript",
                              "--user", "pax", "--games", "no", NULL};
        return installer_status(args);
    }
    if (strcmp(argv[1], "clear") == 0) {
        if (inspect("before-clear") != 1 || syscall(PAX_SYSLOG, KLOG_CLEAR, 0, 0) != 0 ||
                inspect("current") != 0) return 1;
        puts("PROVENANCE clear witnessed");
        return 0;
    }
    if (strcmp(argv[1], "observe") != 0) return 2;
    return inspect("current") < 0;
}
