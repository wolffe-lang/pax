/* argprobe -- how much a new program may be given: execve's limits on its argument and environment strings, read the
 * same way on PAX and on Linux (tests/mpx3-args; pax#718).
 *
 * A freestanding static x86-64 program: raw Linux system calls and no C library, so every answer is the kernel's
 * alone and one binary runs unchanged on PAX and on Linux. Each attempt spawns a child sharing the probe's memory
 * (clone with CLONE_VM | CLONE_VFORK, as a shell's spawn does; fork when a kernel refuses that clone), the child
 * calls execve(2) with the vectors the row built, and the exec'd image (`argprobe child`) checks every byte it was
 * given against an FNV-1a hash its first all-digit argument names. So an attempt answers `ok` (the program ran and was
 * given exactly what was sent), `corrupt` (it ran with other bytes), or execve's errno (the child exits 100 + errno
 * when execve returns).
 *
 * Every line is `ARGS <row> key=value ...`. `bytes` counts every string execve was handed (argv[0], `child`, the hash
 * and the fillers, and envp's), each with its terminating NUL; `strings` counts the pointers (argc + envc).
 *
 *   argprobe run SELF [keep]   every row below, at a 1 MiB stack limit (set first when the soft limit differs; `keep`
 *                              leaves the limit as it is). SELF is this program's absolute path, at most 200 bytes;
 *                              the two scripts are written beside it (SELF-script, SELF-script0), so every path a row
 *                              hands execve has the same length wherever SELF has
 *   argprobe child ...         (the exec'd image) exit 0 when the strings after the first all-digit argument, and the
 *                              environment, hash to that number; 3 when not; 4 with no such argument
 *   argprobe quit              exit 0 at once
 *
 * The rows (`run`):
 *   stack                  RLIMIT_STACK's soft and hard limits, and whether the probe set the soft one
 *   size kib=K             argv carries K KiB of filler strings (60, 65, 128, 255, 1024, 2048)
 *   strlen len=L           one filler of L bytes before its NUL (131071, 131072)
 *   total where=W s=S      the most filler strings of S bytes that execve accepts, then (S = 4095) the longest last
 *                          string: W argv, envp (the fillers in the environment), longpath (execve's path made about
 *                          3,000 bytes long with `./` components), script (through `#!SELF child`), script0 (through
 *                          `#!SELF`, the interpreter alone); and the answer one byte or one string past it
 *   edge where=nul-last    one string whose NUL is the last byte of a mapped page, the next page unmapped (accepted)
 *   edge where=nul-unmapped the same string one byte later: its NUL would be the unmapped page's first byte (EFAULT)
 *   fault                  argv names an address that is not mapped
 *   done                   how the probe spawned (clone-vfork, or fork)
 *
 * Written from the man pages of execve(2) (its "Limits on size of arguments and environment" and ERRORS), clone(2),
 * wait4(2), getrlimit(2) (prlimit), mmap(2), munmap(2), open(2), and the x86-64 psABI's system call convention and
 * initial stack; POSIX.1-2024's exec and <limits.h> ({ARG_MAX}). No kernel's or C library's source. */

typedef unsigned long u64;
typedef long i64;

void *memset(void *d, int c, unsigned long n) { unsigned char *p = d; while (n--) *p++ = (unsigned char)c; return d; }
void *memcpy(void *d, const void *s, unsigned long n) { unsigned char *p = d; const unsigned char *q = s; while (n--) *p++ = *q++; return d; }

static i64 sys6(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f) {
    i64 r;
    register i64 r10 __asm__("r10") = d;
    register i64 r8 __asm__("r8") = e;
    register i64 r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory");
    return r;
}
#define SYS(n, a, b, c) sys6(n, (i64)(a), (i64)(b), (i64)(c), 0, 0, 0)

enum { S_WRITE = 1, S_OPEN = 2, S_CLOSE = 3, S_MMAP = 9, S_MUNMAP = 11, S_CLONE = 56, S_FORK = 57, S_EXECVE = 59,
       S_WAIT4 = 61, S_EXIT_GROUP = 231, S_PRLIMIT64 = 302 };
enum { PROT_RW = 3, MAP_PRIVATE = 2, MAP_ANON = 0x20, O_WRONLY = 1, O_CREAT = 0x40, O_TRUNC = 0x200 };
enum { CLONE_VM = 0x100, CLONE_VFORK = 0x4000, SIGCHLD = 17, RLIMIT_STACK = 3 };
#define STACK_WANTED 1048576UL
#define PAGE 4096UL
#define SELF_MAX 200

static u64 slen(const char *s) { u64 n = 0; while (s[n]) n++; return n; }
static char obuf[512];
static u64 olen;
static void put(const char *s) { while (*s && olen < sizeof obuf - 1) obuf[olen++] = *s++; }
static void putu(u64 v) {
    char t[24];
    int i = 0;
    do { t[i++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (i) { char c[2] = {t[--i], 0}; put(c); }
}
static void puti(i64 v) { if (v < 0) { put("-"); putu((u64)-v); } else putu((u64)v); }
static void kv(const char *k, i64 v) { put(" "); put(k); put("="); puti(v); }
static void kvs(const char *k, const char *v) { put(" "); put(k); put("="); put(v); }
static void begin(const char *row) { olen = 0; put("ARGS "); put(row); }
static void end(void) { put("\n"); SYS(S_WRITE, 1, obuf, olen); olen = 0; }
static void say(const char *s) { SYS(S_WRITE, 1, s, slen(s)); }
static int same(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }

/* --- the vectors ---------------------------------------------------------------------------------------------- */

#define STR_CAP (8UL << 20)   /* filler bytes the rows may build (2 MiB and the searches fit with room) */
#define PTR_CAP (1UL << 19)   /* pointers: 512 Ki strings */
static char *strs;            /* STR_CAP bytes, mapped at start */
static char **ptrs;           /* PTR_CAP pointers, mapped at start */
static char hashs[24];        /* the hash argument: 20 digits, always the same length */
static char *noenv[] = {0};

static const char letters[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";

static u64 fnv(u64 h, const char *s) {
    for (;;) {
        unsigned char b = (unsigned char)*s;
        h ^= b;
        h *= 0x100000001b3UL;
        if (!b) return h;
        s++;
    }
}
static void digits20(char *out, u64 v) { for (int i = 19; i >= 0; i--) { out[i] = (char)('0' + v % 10); v /= 10; } out[20] = 0; }

/* What one attempt hands execve: the path, argv and envp, and the totals execve sees. */
static const char *a_path;
static char **a_argv;
static char **a_envp;
static u64 a_bytes, a_strings;

/* Build argv = {head, "child", hash, fillers...} (fillers in envp instead when `in_env`): `n` fillers of `s` bytes,
 * then, when `tail` >= 0, one more of `tail` bytes. Each filler's bytes differ from its neighbours', so a byte lost,
 * doubled or moved shows in the hash. Returns 0, or -1 when the row would not fit the probe's own buffers. */
static int build(const char *path, const char *head, u64 n, u64 s, i64 tail, int in_env) {
    u64 count = n + (tail >= 0 ? 1 : 0);
    u64 need = n * (s + 1) + (tail >= 0 ? (u64)tail + 1 : 0);
    if (need > STR_CAP || count + 8 > PTR_CAP) return -1;
    char *p = strs;
    char **fill = ptrs + 4; /* ptrs[0..3]: argv's head, "child", the hash, its NULL when in_env */
    u64 h = 0xcbf29ce484222325UL;
    for (u64 i = 0; i < count; i++) {
        u64 len = i < n ? s : (u64)tail;
        fill[i] = p;
        for (u64 j = 0; j < len; j++) p[j] = letters[(i * 31 + j) % 52];
        p[len] = 0;
        h = fnv(h, p);
        p += len + 1;
    }
    digits20(hashs, h);
    a_path = path;
    a_bytes = slen(head) + 1 + 6 + 21 + need;
    a_strings = 3 + count;
    if (in_env) {
        ptrs[0] = (char *)head; ptrs[1] = "child"; ptrs[2] = hashs; ptrs[3] = 0;
        fill[count] = 0;
        a_argv = ptrs;
        a_envp = fill;
    } else {
        /* argv's head sits right before the fillers: shift the three in front of them */
        fill[-3] = (char *)head; fill[-2] = "child"; fill[-1] = hashs;
        fill[count] = 0;
        a_argv = fill - 3;
        a_envp = noenv;
    }
    return 0;
}

/* --- one attempt: spawn a child in the probe's memory, which execs ------------------------------------------- */

static char cstack[65536] __attribute__((aligned(16)));

__attribute__((noreturn, used)) void argprobe_child_exec(void) {
    i64 r = SYS(S_EXECVE, a_path, a_argv, a_envp);
    SYS(S_EXIT_GROUP, 100 + (r < 0 && r > -100 ? -r : 99), 0, 0);
    for (;;) {}
}

/* clone(CLONE_VM | CLONE_VFORK | SIGCHLD) on cstack: the child runs argprobe_child_exec on its own stack; the caller
 * resumes when the child has exec'd or ended, with its pid (or -errno). */
static i64 vspawn(void) {
    i64 r;
    register i64 r10 __asm__("r10") = 0;
    register i64 r8 __asm__("r8") = 0;
    __asm__ volatile("syscall\n\t"
                     "test %%rax, %%rax\n\t"
                     "jnz 1f\n\t"
                     "xor %%rbp, %%rbp\n\t"
                     "call argprobe_child_exec\n\t"
                     "hlt\n"
                     "1:"
                     : "=a"(r)
                     : "a"(S_CLONE), "D"(CLONE_VM | CLONE_VFORK | SIGCHLD), "S"(cstack + sizeof cstack), "d"(0),
                       "r"(r10), "r"(r8)
                     : "rcx", "r11", "memory");
    return r;
}

enum { A_OK = 0, A_CORRUPT = -1000, A_NOHASH = -1001, A_OTHER = -1002, A_SPAWN = -1003 };
static i64 last_status;
static int use_fork; /* set when clone(CLONE_VM | CLONE_VFORK) was refused: the answers are execve's either way */

static i64 spawn(void) {
    if (!use_fork) {
        i64 pid = vspawn();
        if (pid != -22 && pid != -38) return pid; /* EINVAL, ENOSYS: this kernel does not take that clone */
        use_fork = 1;
    }
    i64 pid = SYS(S_FORK, 0, 0, 0);
    if (pid == 0) argprobe_child_exec();
    return pid;
}

/* The answer: A_OK, A_CORRUPT, or the errno execve gave (a positive number), or A_OTHER/A_SPAWN. */
static i64 attempt(void) {
    i64 pid = spawn();
    if (pid < 0) { last_status = pid; return A_SPAWN; }
    int st = 0;
    SYS(S_WAIT4, pid, &st, 0);
    last_status = st;
    if ((st & 0x7f) != 0) return A_OTHER; /* ended by a signal */
    int code = (st >> 8) & 0xff;
    if (code == 0) return A_OK;
    if (code == 3) return A_CORRUPT;
    if (code == 4) return A_NOHASH;
    if (code >= 100) return code - 100;
    return A_OTHER;
}

static const char *answer_name(i64 a) {
    switch (a) {
    case A_OK: return "ok";
    case A_CORRUPT: return "corrupt";
    case A_NOHASH: return "nohash";
    case A_SPAWN: return "spawn-refused";
    case 2: return "ENOENT";
    case 7: return "E2BIG";
    case 8: return "ENOEXEC";
    case 12: return "ENOMEM";
    case 13: return "EACCES";
    case 14: return "EFAULT";
    case 36: return "ENAMETOOLONG";
    default: return "other";
    }
}
static void kvans(i64 a) {
    kvs("answer", answer_name(a));
    if (a == A_OTHER || a == A_SPAWN || (a > 0 && same(answer_name(a), "other"))) kv("status", last_status), kv("errno", a);
}

/* --- the rows -------------------------------------------------------------------------------------------------- */

static void row_stack(int keep) {
    i64 old[2] = {0, 0};
    i64 r = sys6(S_PRLIMIT64, 0, RLIMIT_STACK, 0, (i64)old, 0, 0);
    i64 set = 0;
    if (r == 0 && !keep && (u64)old[0] != STACK_WANTED) {
        i64 nw[2] = {(i64)STACK_WANTED, old[1]};
        set = sys6(S_PRLIMIT64, 0, RLIMIT_STACK, (i64)nw, 0, 0, 0);
        set = set == 0 ? 1 : set;
    }
    i64 now[2] = {0, 0};
    sys6(S_PRLIMIT64, 0, RLIMIT_STACK, 0, (i64)now, 0, 0);
    begin("stack");
    kv("read", r); kv("soft", old[0]); kv("hard", old[1]); kv("set", set); kv("now", now[0]);
    end();
}

static void row_size(const char *self, u64 kib) {
    u64 want = kib << 10, n = want / 4096, rest = want % 4096;
    begin("size");
    kv("kib", (i64)kib);
    if (build(self, self, n, 4095, rest ? (i64)rest - 1 : -1, 0)) { kvs("answer", "too-big-for-probe"); end(); return; }
    kv("bytes", (i64)a_bytes); kv("strings", (i64)a_strings);
    kvans(attempt());
    end();
}

static void row_strlen(const char *self, u64 len) {
    begin("strlen");
    kv("len", (i64)len);
    build(self, self, 0, 0, (i64)len, 0);
    kv("bytes", (i64)a_bytes);
    kvans(attempt());
    end();
}

/* The most fillers (n) of s bytes accepted, by doubling then halving; for s = 4095, then the longest last string. */
static void row_total(const char *where, const char *path, const char *head, u64 s, int in_env) {
    u64 cap = (STR_CAP / (s + 1) < PTR_CAP - 8) ? STR_CAP / (s + 1) : PTR_CAP - 8;
    begin("total");
    kvs("where", where); kv("s", (i64)s);
    if (build(path, head, 0, s, -1, in_env) || attempt() != A_OK) { kvs("answer", "none-accepted"); end(); return; }
    u64 good = 0, bad = 0, n = 1;
    i64 past = A_OK;
    while (n <= cap) {
        build(path, head, n, s, -1, in_env);
        i64 a = attempt();
        if (a != A_OK) { bad = n; past = a; break; }
        good = n;
        n *= 2;
    }
    if (!bad) { kv("fillers_at_least", (i64)good); kvs("answer", "no-limit-within-probe"); end(); return; }
    while (bad - good > 1) {
        u64 mid = good + (bad - good) / 2;
        build(path, head, mid, s, -1, in_env);
        i64 a = attempt();
        if (a == A_OK) good = mid; else { bad = mid; past = a; }
    }
    i64 tail = -1;
    if (s == 4095) {
        i64 lo = -1, hi = 4095; /* the longest t < hi accepted after `good` whole fillers (hi refused: that is `bad`) */
        while (hi - lo > 1) {
            i64 mid = lo + (hi - lo) / 2;
            build(path, head, good, s, mid, in_env);
            i64 a = attempt();
            if (a == A_OK) lo = mid; else { hi = mid; past = a; }
        }
        tail = lo;
    }
    build(path, head, good, s, tail, in_env);
    kv("fillers", (i64)good); kv("tail", tail); kv("bytes", (i64)a_bytes); kv("strings", (i64)a_strings);
    kvs("past", answer_name(past));
    end();
}

static char longpath[4200];
static const char *make_longpath(const char *self) {
    u64 k = 0;
    longpath[k++] = '/';
    while (k < 3000) { longpath[k++] = '.'; longpath[k++] = '/'; }
    for (u64 i = 1; self[i] && k < sizeof longpath - 1; i++) longpath[k++] = self[i];
    longpath[k] = 0;
    return longpath;
}

/* SELF with `suffix` after it, into `out` (SELF_MAX + 16 bytes). */
static char script_path[SELF_MAX + 16], script0_path[SELF_MAX + 16];
static void beside(char *out, const char *self, const char *suffix) {
    u64 k = 0;
    for (u64 i = 0; self[i]; i++) out[k++] = self[i];
    for (u64 i = 0; suffix[i]; i++) out[k++] = suffix[i];
    out[k] = 0;
}

/* A script at `path` whose first line is `#!SELF child` (with_arg) or `#!SELF` (the interpreter alone). */
static int make_script(const char *path, const char *self, int with_arg) {
    char line[SELF_MAX + 16];
    u64 k = 0;
    line[k++] = '#'; line[k++] = '!';
    for (u64 i = 0; self[i]; i++) line[k++] = self[i];
    const char *rest = with_arg ? " child\n" : "\n";
    for (u64 i = 0; rest[i]; i++) line[k++] = rest[i];
    i64 fd = SYS(S_OPEN, path, O_WRONLY | O_CREAT | O_TRUNC, 0755);
    if (fd < 0) return (int)fd;
    i64 w = SYS(S_WRITE, fd, line, k);
    SYS(S_CLOSE, fd, 0, 0);
    return w == (i64)k ? 0 : -1;
}

/* One string of 100 bytes ending at a page's end, the next page unmapped: its NUL the page's last byte
 * (nul-last), or no NUL in the page at all, so that its NUL would be the unmapped page's first byte (nul-unmapped). */
static void row_edge(const char *self, int nul_in_page) {
    begin("edge");
    kvs("where", nul_in_page ? "nul-last" : "nul-unmapped");
    i64 m = sys6(S_MMAP, 0, 2 * PAGE, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
    if ((m < 0 && m > -4096) || SYS(S_MUNMAP, m + (i64)PAGE, PAGE, 0) != 0) { kvs("answer", "no-page-for-probe"); end(); return; }
    char *page = (char *)m;
    u64 len = 100;
    char *s = page + PAGE - len - (nul_in_page ? 1 : 0);
    for (u64 i = 0; i < len; i++) s[i] = letters[(i * 7) % 52];
    if (nul_in_page) s[len] = 0; /* the page's last byte */
    digits20(hashs, nul_in_page ? fnv(0xcbf29ce484222325UL, s) : 0);
    static char *av[5];
    av[0] = (char *)self; av[1] = "child"; av[2] = hashs; av[3] = s; av[4] = 0;
    a_path = self; a_argv = av; a_envp = noenv;
    kvans(attempt());
    end();
    SYS(S_MUNMAP, m, PAGE, 0);
}

static void row_fault(const char *self) {
    static char *bad_argv[] = {0, "child", 0, (char *)8, 0};
    bad_argv[0] = (char *)self;
    bad_argv[2] = "00000000000000000000";
    a_path = self; a_argv = bad_argv; a_envp = noenv;
    begin("fault");
    kvans(attempt());
    end();
}

static void run(const char *self, int keep) {
    row_stack(keep);
    static const u64 sizes[] = {60, 65, 128, 255, 1024, 2048};
    for (u64 i = 0; i < sizeof sizes / sizeof sizes[0]; i++) row_size(self, sizes[i]);
    row_strlen(self, 131071);
    row_strlen(self, 131072);
    row_total("argv", self, self, 4095, 0);
    row_total("envp", self, self, 4095, 1);
    row_total("argv", self, self, 7, 0);
    row_total("argv", self, self, 0, 0);
    row_total("longpath", make_longpath(self), self, 4095, 0);
    beside(script_path, self, "-script");
    beside(script0_path, self, "-script0");
    if (make_script(script_path, self, 1) == 0) row_total("script", script_path, script_path, 4095, 0);
    else { begin("total"); kvs("where", "script"); kv("s", 4095); kvs("answer", "no-script"); end(); }
    if (make_script(script0_path, self, 0) == 0) row_total("script0", script0_path, script0_path, 4095, 0);
    else { begin("total"); kvs("where", "script0"); kv("s", 4095); kvs("answer", "no-script"); end(); }
    row_edge(self, 1);
    row_edge(self, 0);
    row_fault(self);
    begin("done"); kvs("spawn", use_fork ? "fork" : "clone-vfork"); end();
}

/* --- the child ------------------------------------------------------------------------------------------------- */

static int is_hash(const char *s) { u64 n = 0; while (s[n] >= '0' && s[n] <= '9') n++; return n == 20 && s[n] == 0; }

static int child(int argc, char **argv, char **envp) {
    int k = 1;
    while (k < argc && !is_hash(argv[k])) k++;
    if (k >= argc) return 4;
    u64 h = 0xcbf29ce484222325UL;
    for (int i = k + 1; i < argc; i++) h = fnv(h, argv[i]);
    for (char **e = envp; *e; e++) h = fnv(h, *e);
    char d[24];
    digits20(d, h);
    return same(d, argv[k]) ? 0 : 3;
}

static int main_(int argc, char **argv, char **envp) {
    const char *w = argc > 1 ? argv[1] : "";
    if (same(w, "quit")) return 0;
    /* `child` is argv[1] when exec'd directly or through `#!SELF child`, argv[2] through `#!SELF` (argv[1] is then the
     * script's path) */
    if (same(w, "child") || (argc > 2 && same(argv[2], "child"))) return child(argc, argv, envp);
    if (!same(w, "run") || argc < 3) { say("argprobe: usage: run SELF [keep] | child ... | quit\n"); return 2; }
    const char *self = argv[2];
    if (self[0] != '/' || slen(self) > SELF_MAX) { say("argprobe: SELF must be an absolute path of at most 200 bytes\n"); return 2; }
    i64 s = sys6(S_MMAP, 0, (i64)STR_CAP, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
    i64 p = sys6(S_MMAP, 0, (i64)(PTR_CAP * sizeof(char *)), PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
    if ((s < 0 && s > -4096) || (p < 0 && p > -4096)) { say("argprobe: no memory for the vectors\n"); return 2; }
    strs = (char *)s;
    ptrs = (char **)p;
    run(self, argc > 3 && same(argv[3], "keep"));
    return 0;
}

__attribute__((used)) void argprobe_start(u64 *sp) {
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
    char **envp = argv + argc + 1;
    SYS(S_EXIT_GROUP, main_(argc, argv, envp), 0, 0);
}

/* The entry: argc at the stack pointer (the psABI's initial stack), the frame pointer cleared, the stack aligned. */
__asm__(".text\n.globl _start\n_start:\n\txor %rbp, %rbp\n\tmov %rsp, %rdi\n\tand $-16, %rsp\n\tcall argprobe_start\n\thlt\n");
