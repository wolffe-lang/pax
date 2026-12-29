/* Native x86-64 guest probe. Run only in a disposable guest: the "abi"
 * case changes its kernel hostname, then irreversibly becomes uid 1000. */

typedef unsigned long word;

static long sys(long n, word a, word b, word c)
{
    long result;
    __asm__ volatile("syscall" : "=a"(result) : "a"(n), "D"(a), "S"(b), "d"(c)
                     : "rcx", "r11", "memory");
    return result;
}

__asm__(".text\n.global _start\n_start:\n"
        "mov (%rsp),%rdi\nlea 8(%rsp),%rsi\nand $-16,%rsp\n"
        "call probe_main\nmov %eax,%edi\nmov $60,%eax\nsyscall\nud2\n");

struct uts { char sys[65], node[65], rel[65], ver[65], arch[65], domain[65]; };
static const char hostpath[] = "/proc/sys/kernel/hostname";
static const char os[] = "/proc/sys/kernel/ostype";
static const char release[] = "/proc/sys/kernel/osrelease";
static const char version[] = "/proc/sys/kernel/version";
static const char full[] = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
static unsigned failures;

static word length(const char *s)
{
    word n = 0;
    while (s[n]) ++n;
    return n;
}

static int eq(const char *a, const char *b, word n)
{
    for (word i = 0; i < n; ++i)
        if (a[i] != b[i]) return 0;
    return 1;
}

static int same(const char *a, const char *b)
{
    word n = length(b);
    return eq(a, b, n + 1);
}

static void out(const char *s) { sys(1, 1, (word)s, length(s)); }

static void row(const char *id, int pass)
{
    out(pass ? "PASS " : "FAIL ");
    out(id);
    out("\n");
    failures += !pass;
}

static long open_path(const char *path, word flags)
{
    return sys(2, (word)path, flags, 0);
}

/* Take small reads through EOF, so a prefix or missing newline cannot pass. */
static int text_is(const char *path, const char *s, word n)
{
    char buf[67];
    long fd = open_path(path, 0), off = 0, take;
    if (fd < 0) return 0;
    do {
        word left = sizeof(buf) - off;
        take = sys(0, fd, (word)(buf + off), left < 3 ? left : 3);
        if (take > 0) off += take;
    } while (take > 0 && off < (long)sizeof(buf));
    sys(3, fd, 0, 0);
    return take == 0 && off == (long)n + 1 && eq(buf, s, n) && buf[n] == '\n';
}

static int node_is(const char *s, word n)
{
    struct uts u;
    if (sys(63, (word)&u, 0, 0) || !eq(u.node, s, n)) return 0;
    for (word i = n; i < sizeof(u.node); ++i)
        if (u.node[i]) return 0;
    return 1;
}

static long put_name(const char *s, long n) { return sys(170, (word)s, n, 0); }

static long write_name(const char *s, word n)
{
    long fd = open_path(hostpath, 1);
    if (fd < 0) return fd;
    long r = sys(1, fd, (word)s, n);
    sys(3, fd, 0, 0);
    return r;
}

int probe_main(long argc, char **argv)
{
    struct uts u;
    if (argc < 2) return 2;
    const char *want = argv[1];
    word n = length(want);
    row("HOST-BOOT-UNAME", node_is(want, n));
    row("HOST-BOOT-PROC", text_is(hostpath, want, n));
    if (!sys(63, (word)&u, 0, 0)) {
        row("HOST-OSTYPE", text_is(os, u.sys, length(u.sys)));
        row("HOST-OSRELEASE", text_is(release, u.rel, length(u.rel)));
        row("HOST-VERSION", text_is(version, u.ver, length(u.ver)));
        out("HOST-UTS-SR="); out(u.sys); out(" "); out(u.rel); out("\n");
    } else {
        row("HOST-OSTYPE", 0); row("HOST-OSRELEASE", 0); row("HOST-VERSION", 0);
    }

    if (argc == 3 && same(argv[2], "abi")) {
        /* First check counted bytes/no NUL, then shortening/clearing. All
         * errors must leave the previous 64-byte value readable. */
        static const char short_raw[] = {'n','o','d','e','_','2','!'};
        long r = put_name(full, 64);
        row("HOST-SET-64", r == 0 && node_is(full, 64) && text_is(hostpath, full, 64));
        r = put_name(full, 65);
        row("HOST-SET-65", r == -22 && node_is(full, 64));
        r = put_name(full, -1);
        row("HOST-SET-NEG", r == -22 && node_is(full, 64));
        r = put_name(0, 1);
        row("HOST-SET-FAULT", r == -14 && node_is(full, 64));
        r = put_name(short_raw, sizeof(short_raw));
        row("HOST-SET-RAW", r == 0 && node_is(short_raw, sizeof(short_raw)));
        r = put_name(0, 0);
        row("HOST-SET-EMPTY", r == 0 && node_is("", 0) && text_is(hostpath, "", 0));
        r = write_name("proc-node\n", 10);
        row("HOST-WRITE-LINE", r == 10 && node_is("proc-node", 9) && text_is(hostpath, "proc-node", 9));
        r = write_name(full, 64);
        row("HOST-WRITE-64", r == 64 && node_is(full, 64) && text_is(hostpath, full, 64));
        r = write_name(0, 1);
        row("HOST-WRITE-FAULT", r == -14 && node_is(full, 64));
        r = write_name(full, 65);
        row("HOST-WRITE-65", r == -22 && node_is(full, 64));
        int dropped = !sys(117, 1000, 1000, 1000) && sys(107, 0, 0, 0) == 1000;
        r = dropped ? put_name("forbidden", 9) : 0;
        row("HOST-SET-PRIV", r == -1 && node_is(full, 64));
        r = dropped ? write_name("forbidden", 9) : 0;
        row("HOST-WRITE-PRIV", (r == -13 || r == -1) && node_is(full, 64));
    }
    return failures != 0;
}
