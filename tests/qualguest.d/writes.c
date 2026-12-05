/* writes — QG-one-write's tracer: run ARGV under ptrace(2) and count its
 * write(2) calls to descriptor 1, one per syscall-entry stop, with each
 * call's byte count; then, as pid 1 of the probe image, sync and power the
 * machine off. Written from ptrace(2), wait(2) and reboot(2) (man-pages) and
 * the x86-64 psABI's system call registers; no other source.
 *
 *     writes PROGRAM [ARG...]
 *
 * Prints, after PROGRAM ends, one line:
 *     WRITES fd1 <n> <size>,<size>,... stops=<k> writev=<w> status=<s>
 * <k> counts every write(fd 1) syscall stop, entry and exit, so <k> is
 * 2 x <n> when the stops alternate as ptrace(2) says; <w> counts writev(2)
 * calls to descriptor 1 (none expected); <s> is PROGRAM's wait status. */
#define _GNU_SOURCE
#include <signal.h>
#include <stdio.h>
#include <sys/ptrace.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <unistd.h>

#define MAXW 64

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: writes PROGRAM [ARG...]\n");
        return 2;
    }
    pid_t c = fork();
    if (c < 0) {
        perror("writes: fork");
        return 2;
    }
    if (c == 0) {
        if (ptrace(PTRACE_TRACEME, 0, 0, 0) != 0)
            _exit(126);
        raise(SIGSTOP);
        execv(argv[1], argv + 1);
        _exit(127);
    }
    int st = 0;
    if (waitpid(c, &st, 0) != c || !WIFSTOPPED(st)) {
        printf("WRITES refused: the child did not stop (status %d)\n", st);
        goto end;
    }
    if (ptrace(PTRACE_SETOPTIONS, c, 0, (void *)PTRACE_O_TRACESYSGOOD) != 0) {
        printf("WRITES refused: PTRACE_SETOPTIONS\n");
        goto end;
    }
    long sizes[MAXW];
    int n = 0, stops = 0, wv = 0, entering = 1, sig = 0;
    for (;;) {
        if (ptrace(PTRACE_SYSCALL, c, 0, (void *)(long)sig) != 0)
            break;
        sig = 0;
        if (waitpid(c, &st, 0) != c)
            break;
        if (WIFEXITED(st) || WIFSIGNALED(st))
            break;
        if (!WIFSTOPPED(st))
            continue;
        if (WSTOPSIG(st) == (SIGTRAP | 0x80)) {
            struct user_regs_struct r;
            if (ptrace(PTRACE_GETREGS, c, 0, &r) != 0) {
                printf("WRITES refused: PTRACE_GETREGS\n");
                break;
            }
            if (r.orig_rax == SYS_write && r.rdi == 1) {
                stops++;
                if (entering) {
                    if (n < MAXW)
                        sizes[n] = (long)r.rdx;
                    n++;
                }
            }
            if (r.orig_rax == SYS_writev && r.rdi == 1 && entering)
                wv++;
            entering = !entering;
        } else if (WSTOPSIG(st) != SIGTRAP) {
            sig = WSTOPSIG(st); /* a signal for the tracee: delivered on the next resume */
        }
    }
    printf("WRITES fd1 %d ", n);
    for (int i = 0; i < n && i < MAXW; i++)
        printf(i ? ",%ld" : "%ld", sizes[i]);
    printf(" stops=%d writev=%d status=%d\n", stops, wv, st);
end:
    fflush(stdout);
    sync();
    reboot(RB_POWER_OFF);
    return 1;
}
