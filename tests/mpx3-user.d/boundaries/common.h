/* common.h — what the boundary witnesses share (tests/mpx3-user's U12): raw x86-64 system calls, one write a
 * line, and the program's entry. Static, freestanding, no C library: every answer is the kernel's.
 *
 * Written from syscall(2), the x86-64 System V ABI and the uapi call numbers; no kernel's or C library's source. */
typedef long i64;
typedef unsigned long u64;

static i64 sys6(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f)
{
    i64 r;
    register i64 r10 __asm__("r10") = d;
    register i64 r8 __asm__("r8") = e;
    register i64 r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9)
                     : "rcx", "r11", "memory");
    return r;
}
#define sys(n, a, b, c) sys6(n, a, b, c, 0, 0, 0)

enum {
    SYS_READ = 0, SYS_WRITE = 1, SYS_OPEN = 2, SYS_CLOSE = 3, SYS_MMAP = 9, SYS_MPROTECT = 10, SYS_MUNMAP = 11,
    SYS_RT_SIGACTION = 13, SYS_IOCTL = 16, SYS_PIPE = 22, SYS_DUP2 = 33, SYS_GETPID = 39, SYS_SOCKET = 41,
    SYS_SENDTO = 44, SYS_RECVFROM = 45, SYS_RECVMSG = 47, SYS_BIND = 49, SYS_FORK = 57, SYS_EXECVE = 59,
    SYS_EXIT_GROUP = 231, SYS_WAIT4 = 61, SYS_KILL = 62, SYS_UNAME = 63, SYS_MKDIR = 83, SYS_SETRESUID = 117,
    SYS_SETRESGID = 119, SYS_SIGALTSTACK = 131, SYS_MOUNT = 165, SYS_REBOOT = 169, SYS_CLONE3 = 435,
};
enum { SIGUSR1 = 10, SIGCHLD = 17 };

/* A line is written whole, in one write, so a child's and a parent's lines never splice. */
static char line_buf[512];
static i64 line_used;
static void finish(int code) { sys(SYS_EXIT_GROUP, code, 0, 0); for (;;) {} }
static void out(const char *s)
{
    while (*s) {
        if (line_used == (i64)sizeof line_buf) finish(99);
        line_buf[line_used++] = *s;
        if (*s++ == '\n') {
            sys(SYS_WRITE, 1, (i64)line_buf, line_used);
            line_used = 0;
        }
    }
}
static void dec(i64 v)
{
    char b[24];
    int i = 23, neg = v < 0;
    u64 u = neg ? 0UL - (u64)v : (u64)v;
    b[i] = 0;
    do { b[--i] = (char)('0' + u % 10); u /= 10; } while (u);
    if (neg) b[--i] = '-';
    out(b + i);
}
static int streq(const char *a, const char *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}
static void require(int ok)
{
    if (!ok) { out("security: setup failed\n"); finish(99); }
}
/* The wait status of child PID (its own, from wait4). */
static int reap(i64 pid)
{
    int status = -1;
    require(sys6(SYS_WAIT4, pid, (i64)&status, 0, 0, 0, 0) == pid);
    return status;
}

/* The entry: the initial stack pointer is argc's address. */
__asm__(".globl _start\n_start:\n  mov %rsp, %rdi\n  and $-16, %rsp\n  call wit_main\n  hlt\n");
