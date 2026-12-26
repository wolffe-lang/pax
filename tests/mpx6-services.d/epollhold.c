/* epollhold SECONDS PID: takes 512 epoll objects, or as many as the machine gives it, writes how many
 * it took and the errno that stopped it (0 for all of them) to /run/epollhold.txt, sends PID a SIGKILL, holds them
 * SECONDS, adds the line `over` to the file and ends (tests/mpx6-services, row S10). Linux calls only; static; never in a shipped image. */
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/epoll.h>
#include <sys/types.h>
#include <unistd.h>

int main(int argc, char **argv) {
    int n = 0, why = 0;
    if (argc != 3) return 2;
    pid_t pid = (pid_t)atoi(argv[2]);
    if (pid <= 1) return 2;
    while (n < 512 && epoll_create1(EPOLL_CLOEXEC) >= 0) n++;
    if (n < 512) why = errno;
    FILE *f = fopen("/run/epollhold.txt", "w");
    if (!f) return 1;
    fprintf(f, "held %d errno %d kill %d\n", n, why, kill(pid, SIGKILL));
    if (fclose(f)) return 1;
    sleep((unsigned)atoi(argv[1]));
    f = fopen("/run/epollhold.txt", "a");
    if (!f || fputs("over\n", f) < 0 || fclose(f)) return 1;
    return 0;
}
