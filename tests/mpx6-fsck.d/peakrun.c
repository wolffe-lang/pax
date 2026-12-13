/* peakrun — run one program from this small parent and say how it went, on one line.
 *
 *     peakrun PROGRAM [ARG...]
 *
 * Forks, execs PROGRAM (an absolute path; no PATH search), waits for it with wait4 and prints
 *
 *     PEAKRUN status=<exit code, or 128+signal> seconds=<wall, CLOCK_MONOTONIC> maxrss_kib=<ru_maxrss> argv=<words>
 *
 * on its standard output (the serial console under PAX's run list). ru_maxrss survives exec, so the
 * figure includes what this parent held at fork: callers run it once on a program that does nothing, as
 * the floor. Built static (cc -static) by tests/mpx6-fsck.d/pax-capacity.py; it runs on Linux and on PAX
 * alike (fork, execve, wait4 and clock_gettime are Linux's calls). Exit: the child's code, 125 if the fork
 * or exec failed. */
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/time.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: peakrun PROGRAM [ARG...]\n");
        return 125;
    }
    double start = now();
    pid_t pid = fork();
    if (pid < 0) {
        printf("PEAKRUN status=fork-failed errno=%d argv=%s\n", errno, argv[1]);
        fflush(stdout);
        return 125;
    }
    if (pid == 0) {
        execv(argv[1], argv + 1);
        _exit(125);
    }
    int status = 0;
    struct rusage ru;
    memset(&ru, 0, sizeof ru);
    pid_t got;
    do {
        got = wait4(pid, &status, 0, &ru);
    } while (got < 0 && errno == EINTR);
    double seconds = now() - start;
    int code = got < 0 ? 125 : WIFEXITED(status) ? WEXITSTATUS(status) : WIFSIGNALED(status) ? 128 + WTERMSIG(status) : 125;
    printf("PEAKRUN status=%d seconds=%.3f maxrss_kib=%ld argv=", code, seconds, ru.ru_maxrss);
    for (int i = 1; i < argc; i++) {
        printf("%s%s", i > 1 ? " " : "", argv[i]);
    }
    printf("\n");
    fflush(stdout);
    return code;
}
