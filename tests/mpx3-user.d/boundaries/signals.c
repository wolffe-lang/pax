/* signals.c — the bounded-value witnesses (pax#438): `wit MODE` runs one case in a child and says how the child
 * ended, `security: MODE child status <wait status>`. A value the kernel cannot use must end the child (SIGSEGV)
 * or fail its call (the call's errno is the child's exit code); the parent, and the machine, go on.
 *
 *   W0          the control: a valid handler runs and returns through rt_sigreturn (status 0)
 *   W3          a handled signal taken with a stack pointer too low for the red zone below it
 *   W4          an SA_ONSTACK signal on an alternate stack whose end passes the top of the address space
 *   W5          clone3 with a stack whose end passes the top of the address space
 *   W5-nostack  clone3 with no stack and a stack size
 *   W5-nosize   clone3 with a stack and a stack size of 0
 *   W5-control  clone3 with a valid stack: the new child ends at once with 98, and the case says 98
 *   W6          a handled signal whose handler is not a user address
 * The child runs as user 1000. A clone3 child never touches its stack: it ends in the instructions after the call.
 *
 * Written from sigaction(2), sigaltstack(2), signal(7), clone(2) and the x86-64 System V ABI; no kernel's or C
 * library's source. */
#include "common.h"

struct ksigaction { u64 handler, flags, restorer, mask; };
static void handler(int s) { (void)s; }
__asm__(".globl wit_restorer\nwit_restorer:\n  mov $15, %eax\n  syscall\n  hlt\n");
extern void wit_restorer(void);

enum { SA_RESTORER = 0x04000000, SA_ONSTACK = 0x08000000 };

static i64 install(u64 address, u64 flags)
{
    struct ksigaction sa = { address, SA_RESTORER | flags, (u64)wit_restorer, 0 };
    return sys6(SYS_RT_SIGACTION, SIGUSR1, (i64)&sa, 0, 8, 0, 0);
}

/* clone3 with STACK and SIZE: the new child, if one is made, ends at once with 98 without touching a stack. */
static i64 clone3_shape(u64 stack, u64 size)
{
    u64 args[11] = { 0 };
    args[4] = SIGCHLD;
    args[5] = stack;
    args[6] = size;
    i64 r = SYS_CLONE3;
    __asm__ volatile("syscall\n  test %%rax, %%rax\n  jnz 1f\n  mov $231, %%eax\n  mov $98, %%edi\n  syscall\n  hlt\n1:"
                     : "+a"(r) : "D"(args), "S"(88L) : "rcx", "r11", "memory");
    return r;
}

/* A clone3 case's end: the call's errno, or 98 when it made a child (which is reaped first). */
static void clone3_case(u64 stack, u64 size)
{
    i64 r = clone3_shape(stack, size);
    if (r > 0) { reap(r); finish(98); }
    finish(r < 0 ? (int)-r : 97);
}

static void child(const char *mode)
{
    if (streq(mode, "W3")) {
        require(install((u64)handler, 0) == 0);
        i64 rax = SYS_KILL, pid = sys(SYS_GETPID, 0, 0, 0);
        __asm__ volatile("mov %%rsp, %%r12\n  mov $64, %%rsp\n  syscall\n  mov %%r12, %%rsp"
                         : "+a"(rax) : "D"(pid), "S"((i64)SIGUSR1) : "rcx", "r11", "r12", "memory");
        finish(96);
    }
    if (streq(mode, "W4")) {
        u64 ss[3] = { 0xfffffffffffff000UL, 0, 0x2000 };
        i64 r = sys(SYS_SIGALTSTACK, (i64)ss, 0, 0);
        if (r < 0) finish((int)-r);
        require(install((u64)handler, SA_ONSTACK) == 0);
        sys(SYS_KILL, sys(SYS_GETPID, 0, 0, 0), SIGUSR1, 0);
        finish(96);
    }
    if (streq(mode, "W5")) clone3_case(0xffffffffffff0000UL, 0x20000);
    if (streq(mode, "W5-nostack")) clone3_case(0, 0x20000);
    if (streq(mode, "W5-nosize") || streq(mode, "W5-control")) {
        i64 page = sys6(SYS_MMAP, 0, 0x4000, 3, 0x22, -1, 0);
        require(page > 0);
        if (streq(mode, "W5-nosize")) clone3_case((u64)page + 0x2000, 0);
        clone3_case((u64)page, 0x4000);
    }
    if (streq(mode, "W6")) {
        i64 r = install(0x8000000000000000UL, 0);
        if (r < 0) finish((int)-r);
        sys(SYS_KILL, sys(SYS_GETPID, 0, 0, 0), SIGUSR1, 0);
        finish(96);
    }
    require(streq(mode, "W0"));
    require(install((u64)handler, 0) == 0);
    require(sys(SYS_KILL, sys(SYS_GETPID, 0, 0, 0), SIGUSR1, 0) == 0);
    finish(0);
}

void wit_main(i64 *sp)
{
    char **argv = (char **)(sp + 1);
    require(sp[0] == 2);
    require(sys(SYS_SETRESGID, 1000, 1000, 1000) == 0 && sys(SYS_SETRESUID, 1000, 1000, 1000) == 0);
    i64 c = sys(SYS_FORK, 0, 0, 0);
    require(c >= 0);
    if (c == 0) child(argv[1]);
    int status = reap(c);
    out("security: ");
    out(argv[1]);
    out(" child status ");
    dec(status);
    out("\n");
    finish(0);
}
