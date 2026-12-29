/* COM1 both ways at once, guest side: a child writes without a pause while
 * its parent reads what the far end sends. No libc: a static program of raw
 * system calls, so any clang for x86-64 builds it. A writer that outruns
 * the line fills the kernel's transmit ring, and a full ring drops: nothing said
 * during the flood counts, and the verdict comes once the ring had time to
 * empty, three times.
 *
 *   both COUNT         read COUNT bytes (under 4096, the terminal's own buffer), byte i being '!' + i % 90, in order
 *   both COUNT keys    no child: a burst that fills the ring once, then nothing but an answer to each byte, ten rows
 *                      and a line that numbers it, as a screen that scrolls at every key (#637) */
typedef unsigned long word;

static long sys(long n, word a, word b, word c)
{
    long r;
    register word d __asm__("r10") = 0;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(d) : "rcx", "r11", "memory");
    return r;
}

__asm__(".text\n.global _start\n_start:\n"
        "mov (%rsp),%rdi\nlea 8(%rsp),%rsi\nand $-16,%rsp\n"
        "call run\nmov %eax,%edi\nmov $231,%eax\nsyscall\nud2\n");

struct termios { unsigned iflag, oflag, cflag, lflag; unsigned char line, cc[19]; };

static void out(const char *s)
{
    word n = 0;
    while (s[n]) ++n;
    sys(1, 1, (word)s, n);
}

static void number(word v)
{
    char b[24];
    int i = 23;
    b[i] = 0;
    do b[--i] = '0' + v % 10; while (v /= 10);
    out(b + i);
}

int run(int argc, char **argv)
{
    static const char flood[] = "COM1 flood 0123456789 abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLM\n";
    static unsigned char in[256];
    struct termios t;
    word want = 0, got = 0;
    if (argc != 2 && argc != 3) return 2;
    for (const char *s = argv[1]; *s; ++s) want = want * 10 + (word)(*s - '0');
    if (sys(16, 0, 0x5401, (word)&t)) return 3;                       /* TCGETS */
    t.iflag = 0;
    t.lflag &= ~(1u | 2u | 8u | 0x8000u);                             /* ISIG ICANON ECHO IEXTEN */
    t.cc[5] = 0;                                                      /* VTIME */
    t.cc[6] = 1;                                                      /* VMIN */
    if (sys(16, 0, 0x5404, (word)&t)) return 4;                       /* TCSETSF */
    out("COM1 ready\n");
    int keys = argc == 3;
    long child = keys ? 0 : sys(57, 0, 0, 0);
    if (child < 0) return 5;
    if (keys)
        for (int i = 0; i < 8192; ++i) sys(1, 1, (word)flood, sizeof flood - 1);
    else if (!child)
        for (;;) sys(1, 1, (word)flood, sizeof flood - 1);
    int bad = 0;
    while (got < want && !bad) {
        long n = sys(0, 0, (word)in, sizeof in);
        if (n <= 0) { bad = 1; break; }
        for (long i = 0; i < n; ++i, ++got)
        {
            if (in[i] != '!' + got % 90) { bad = 1; break; }
            if (!keys) continue;
            for (int row = 0; row < 10; ++row) sys(1, 1, (word)flood + 12, 40);
            out("\nkey ");
            number(got);
            out("\n");
        }
    }
    if (!keys) {
        sys(62, (word)child, 9, 0);
        sys(61, (word)child, 0, 0);
    }
    for (int k = 0; k < 3; ++k) {
        word second[2] = {1, 0};
        sys(35, (word)second, 0, 0);                                  /* nanosleep */
        out(bad ? "\nCOM1 WRONG after " : "\nCOM1 received ");
        number(got);
        out(" bytes\n");
    }
    return bad;
}
