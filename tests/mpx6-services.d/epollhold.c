/* epollhold SECONDS PID: takes every epoll object the machine has left, writes how many it took and
 * the errno that stopped it to /run/epollhold.txt, sends PID a SIGKILL, holds them SECONDS and ends
 * (tests/mpx6-services, row S10). Linux calls only; static; never in a shipped image. */
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/epoll.h>
#include <sys/types.h>
#include <unistd.h>

int main(int argc, char **argv) {
    int n = 0;
    if (argc != 3) return 2;
    pid_t pid = (pid_t)atoi(argv[2]);
    if (pid <= 1) return 2;
    while (n < 512 && epoll_create1(EPOLL_CLOEXEC) >= 0) n++;
    int why = errno;
    FILE *f = fopen("/run/epollhold.txt", "w");
    if (!f) return 1;
    fprintf(f, "held %d errno %d kill %d\n", n, why, kill(pid, SIGKILL));
    if (fclose(f)) return 1;
    sleep((unsigned)atoi(argv[1]));
    return 0;
}
