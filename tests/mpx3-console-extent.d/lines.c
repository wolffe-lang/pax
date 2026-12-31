/* Two independent controlling terminals. The owner of the boot line keeps
 * one cursor reply queued while a new session draws and reads on tty2.
 * Neither task changes the visible picture between the two captures. */
typedef unsigned long word;

static long call(long nr, word a, word b, word c, word d) {
    long result;
    register word last __asm__("r10") = d;
    __asm__ volatile("syscall" : "=a"(result) : "a"(nr), "D"(a), "S"(b), "d"(c), "r"(last) : "rcx", "r11", "memory");
    return result;
}

__asm__(".text\n.global _start\n_start:\nand $-16,%rsp\ncall run\n"
        "mov %eax,%edi\nmov $231,%eax\nsyscall\nud2\n");

struct termios { unsigned iflag, oflag, cflag, lflag; unsigned char line, cc[19]; };
struct pollfd { int fd; short events, revents; };
struct vec { const char *base; word size; };
#define SEND(fd, s) (call(1, fd, (word)(s), sizeof(s) - 1, 0) == sizeof(s) - 1)
#define IO(fd, op, p) call(16, fd, op, (word)(p), 0)
#define OPEN(path) call(2, (word)(path), 0x902, 0, 0) /* O_RDWR | O_NOCTTY | O_NONBLOCK */

static int owner(int fd, long pid) {
    int sid = -1, fg = -1;
    return !IO(fd, 0x5429, &sid) && !IO(fd, 0x540f, &fg) && sid == pid && fg == pid;
}

static int ready(int one, int two, unsigned mask) {
    struct pollfd p[2] = {{one, 1, 0}, {two, 1, 0}};
    return call(7, (word)p, 2, 0, 0) == (long)((mask & 1) + (mask >> 1)) &&
           p[0].revents == (short)(mask & 1) && p[1].revents == (short)(mask >> 1);
}

static int take(int fd, const char *s, long n) {
    char b[24];
    if (call(0, fd, (word)b, sizeof b, 0) != n) return 0;
    for (long i = 0; i < n; ++i) if (b[i] != s[i]) return 0;
    return 1;
}

static int hidden(int one) {
    long me = call(112, 0, 0, 0, 0); /* setsid */
    if (me <= 0) return 30;
    int two = OPEN("/dev/tty2");
    if (two < 0) return 31;
    if (IO(two, 0x540e, 0) || !owner(two, me)) return 32;
    int sid, mine = OPEN("/dev/tty");
    if (mine < 0 || !owner(mine, me) || IO(one, 0x5429, &sid) != -25) return 33;
    struct termios t;
    if (IO(two, 0x5401, &t) || (t.lflag & 10) != 10) return 34;
    t.lflag &= ~10u; /* ICANON and ECHO off, unlike the original defaults. */
    t.cc[5] = 0; t.cc[6] = 1; t.cc[2] = 42;
    if (IO(two, 0x5404, &t) || IO(mine, 0x5401, &t) || t.cc[2] != 42) return 35;
    word size = 23 | (77u << 16), got = 0;
    if (IO(two, 0x5414, &size) || IO(mine, 0x5413, &got) || got != size) return 36;
    if (!ready(one, two, 1)) return 37;
    if (!SEND(two, "\033[?1049h\033[41m\033[2J\033[Hhidden-text")) return 38;
    static const struct vec pieces[] = {{"\033[7;", 4}, {"11H\033[6n", 7}};
    if (call(20, mine, (word)pieces, 2, 0) != 11 || !ready(one, two, 3)) return 39;
    if (!take(two, "\033[7;11R", 7) || !ready(one, mine, 1)) return 40;
    int file = call(2, (word)"/etc/line-text", 0, 0, 0);
    if (file < 0 || call(40, two, file, 0, 6) != 6 || !SEND(two, "\033[6n")) return 41;
    if (!take(mine, "\033[7;17R", 7) || !ready(one, two, 1)) return 42;
    return 0;
}

static int both(int one, int two, const struct termios *settings, word size) {
    if (one < 0 || two < 0) return one < 0 ? (two < 0 ? 20 : 21) : 22;
    long me = call(39, 0, 0, 0, 0);
    if (!owner(one, me) || !owner(0, me) || !ready(one, two, 0)) return 23;
    if (!SEND(one, "\033[12;20H\033[6n") || !ready(one, two, 1)) return 24;
    long child = call(57, 0, 0, 0, 0);
    if (child < 0) return 25;
    if (!child) {
        int result = hidden(one);
        call(231, result, 0, 0, 0);
        __builtin_unreachable();
    }
    int status = 0;
    if (call(61, child, (word)&status, 0, 0) != child || (status & 255)) return 26;
    if (status) return status >> 8;
    struct termios actual;
    word winsz;
    if (!owner(one, me) || IO(one, 0x5401, &actual) || actual.lflag != settings->lflag ||
        actual.cc[2] != settings->cc[2] || IO(one, 0x5413, &winsz) || winsz != size) return 27;
    if (!take(one, "\033[12;20R", 8) || !SEND(one, "\033[6n") || !take(0, "\033[12;20R", 8)) return 28;
    return 0;
}

int run(void) {
    struct termios saved, t;
    if (IO(0, 0x5401, &saved)) return 2;
    t = saved;
    t.lflag &= ~10u;
    t.cc[5] = 0; t.cc[6] = 1;
    if (IO(0, 0x5404, &t)) return 3;
    int marker = call(2, (word)"/dev/kmsg", 1, 0, 0);
    if (marker < 0 || !SEND(1, "\033[?1049h\033[?25l\033[44m\033[2J\033[Hlines: ready\n\033[12;20H")) return 4;
    if (!take(0, "k", 1)) return 5;
    word size;
    if (IO(0, 0x5413, &size)) return 6;
    int one = OPEN("/dev/tty1"), two = OPEN("/dev/tty2");
    int result = both(one, two, &t, size);
    if (result) IO(0, 0x5404, &t); /* Drain a failed reply before the final key. */
    if (!SEND(marker, "<6>lines: checked\n")) return 7;
    if (!take(0, "z", 1)) return result ? result : 8;
    if (!SEND(1, "\033[0m\033[?25h\033[?1049llines: done\n") || IO(0, 0x5404, &saved)) return 9;
    return result;
}
