/* The guest draws a full-screen application, then does not write to it
 * across a child exit and a warning. The keyboard drives each step. This
 * runs without quiet; the child and both injected records must reach COM1.
 * Linux x86-64 system calls, as in the COM1 console test. */
typedef unsigned long word;

static long sys(long n, word a, word b, word c) {
    long r;
    register word d __asm__("r10") = 0;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(d) : "rcx", "r11", "memory");
    return r;
}

__asm__(".text\n.global _start\n_start:\nand $-16,%rsp\ncall run\n"
        "mov %eax,%edi\nmov $231,%eax\nsyscall\nud2\n");

struct termios { unsigned iflag, oflag, cflag, lflag; unsigned char line, cc[19]; };

static int key(char expected) {
    char b;
    return sys(0, 0, (word)&b, 1) == 1 && b == expected;
}

static int contains(const char *s, long len, const char *needle) {
    for (long i = 0; i < len; ++i) {
        long j = 0;
        while (needle[j] && i + j < len && s[i + j] == needle[j]) ++j;
        if (!needle[j]) return 1;
    }
    return 0;
}

#define SEND(fd, s) (sys(1, (fd), (word)(s), sizeof(s) - 1) == sizeof(s) - 1)

int run(void) {
    struct termios old, t;
    if (sys(16, 0, 0x5401, (word)&old)) return 2;             /* TCGETS */
    t = old;
    t.lflag &= ~(2u | 8u);                                   /* ICANON, ECHO */
    t.cc[5] = 0; t.cc[6] = 1;                                /* VTIME, VMIN */
    if (sys(16, 0, 0x5404, (word)&t)) return 3;              /* TCSETSF */
    long reader = sys(2, (word)"/dev/kmsg", 0x800, 0);       /* O_NONBLOCK */
    long writer = sys(2, (word)"/dev/kmsg", 1, 0);
    if (reader < 0 || writer < 0 || sys(8, reader, 0, 2)) return 4;
    if (!SEND(1, "\033[?1049h\033[?25l\033[44m\033[2J\033[Howned: ready\n\033[12;20H")) return 5;
    if (!key('x') || !SEND(writer, "<4>owned: warning\n")) return 6;
    if (!key('y')) return 7;
    long child = sys(57, 0, 0, 0);
    if (!child) return 37;
    int status;
    if (child < 0 || sys(61, child, (word)&status, 0) != child || status != (37 << 8)) return 8;
    int warning = 0, exited = 0;
    static char record[8192];
    while (!warning || !exited) {
        long n = sys(0, reader, (word)record, sizeof record);
        if (n <= 0) return 9;
        if (contains(record, n, ";owned: warning\n")) ++warning;
        if (contains(record, n, " exit_group 37 after ")) ++exited;
    }
    if (warning != 1 || exited != 1 || !SEND(writer, "<6>owned: records verified\n")) return 10;
    if (!key('z') || !SEND(1, "\033[0m\033[?25h\033[?1049lowned: done\n")) return 11;
    return sys(16, 0, 0x5404, (word)&old) ? 12 : 0;
}
