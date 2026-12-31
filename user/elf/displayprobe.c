/* An original black-box probe of /dev/display0 and of the hand-over of the
 * screen and the input. No kernel's, driver's or display server's source was
 * consulted: the queries, the records written and the events read are as
 * tests/mpx6-display states them.
 *
 *   displayprobe            every row but the ones below, as the first process
 *   displayprobe panic HOW  a child holds the screen (HOW `idle`, or `draw`:
 *                           three threads drawing without pause), then the
 *                           test kernel's op 0x5105cd04 panics it; HOW `hidden`: no holder, a write to
 *                           a hidden text terminal under way instead
 *   displayprobe stuck      the holder is killed under pax.slowleave
 *   displayprobe end        the first process ends while a child that ignores
 *                           every signal it can holds the screen and draws
 *   displayprobe early      with an ext2 volume on /dev/vda: reads of a file
 *                           there that the kernel can answer before its lock,
 *                           into the holder's own memory and into the pixels
 *
 * And by hand at a real machine, best over ssh, with no host to answer:
 *
 *   displayprobe look       what the display says it is; nothing is held
 *   displayprobe show N     holds the screen N seconds (10; at most 60) with a
 *                           picture to judge by eye, then says how fast the
 *                           pixels were written
 *   displayprobe hang       holds it and stops answering, every signal blocked,
 *                           for Ctrl+Alt+Backspace; ends by itself after 60 s
 *
 * The first process never holds. It forks a child for each row, which does,
 * and talks with the host over the console: `DPYSTEP <row> <k>`, on which the
 * host does the step's actions (tools/display-session's STEPS: keys, the
 * mouse, a screen dump) and then sends `ok` and a newline down the serial
 * line, which stays a terminal while the display is held. `DPYGOT <row> <k>
 * <hex>` is whatever else the terminal gave before that `ok`: what was typed.
 * Results are lines beginning DPY; the host judges them.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/ptrace.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/uio.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

struct info { uint32_t zero0, version, caps, outputs, buffers, state; uint64_t generation; uint32_t zero[8]; };
struct output {
    uint32_t zero0, index, connected, width, height, refresh, mm_w, mm_h, buffer, product, serial;
    char maker[4], model[16];
    uint32_t zero[16];
};
struct buffer {
    uint32_t zero0, index, width, height, stride, flags;
    uint64_t bytes, offset;
    uint8_t bpp, rs, rw, gs, gw, bs, bw, zero8;
    uint32_t zero[4];
};
struct rect { uint32_t x, y, w, h; };
struct record { uint32_t magic, op, buffer, output, count, zero; uint64_t cookie; struct rect rects[66]; };
enum { HEAD = 32, MAGIC = 0x31595044 /* "DPY1" */, OP_HOLD = 1, OP_RELEASE = 2, OP_PRESENT = 3 };
#define AT_INFO 0
#define AT_OUTPUT(i) (4096 + 128 * (off_t)(i))
#define AT_BUFFER(i) (8192 + 64 * (off_t)(i))
_Static_assert(sizeof(struct info) == 64 && sizeof(struct output) == 128 && sizeof(struct buffer) == 64
               && offsetof(struct record, rects) == HEAD, "the layouts tests/mpx6-display states");

#define KEYS_WORDS 64
static struct shared {
    volatile int draw, other, nkeys, nmouse;
    volatile long took[2]; /* KiB of memory gone over the first read of a mouse record in the boot, and over the second */
    volatile int ntook;
    volatile unsigned keys[KEYS_WORDS]; /* usage, pressed in bit 16, flags in bits 24 up */
} *sh;
static int up[2], down[2]; /* the child's byte to the parent, and back */
static struct buffer fb;
static volatile uint8_t *map;
static int dfd = -1;
static void *volatile nowhere = (void *)8; /* an address nothing maps, which the compiler must not see through */
static volatile sig_atomic_t ints;
static sigjmp_buf jb;

static void on_int(int s) { (void)s; ints++; }
static void on_fault(int s) { siglongjmp(jb, s); }
static void nap(long ms) { struct timespec t = {ms / 1000, ms % 1000 * 1000000}; nanosleep(&t, 0); }
static int err(long r) { return r < 0 ? -errno : 0; }
/* 0 when all `n` bytes went, the errno, or 1000 and the count of a short one. */
static int whole(ssize_t r, size_t n) { return r < 0 ? -errno : (size_t)r == n ? 0 : 1000 + (int)r; }
static int ask_at(int fd, void *out, size_t n, off_t at) { return whole(pread(fd, out, n, at), n); }
static int request(int fd, uint32_t op) {
    struct record r = {.magic = MAGIC, .op = op};
    return whole(write(fd, &r, HEAD), HEAD);
}

static void hex(const void *p, size_t n) {
    const unsigned char *b = p;
    if (!n) putchar('-');
    while (n--) printf("%02x", *b++);
}

/* The host's step: whatever the terminal gave before the host's `ok`. */
static void step(const char *row, int k) {
    static unsigned char got[4096];
    size_t n = 0;
    printf("DPYSTEP %s %d\n", row, k);
    while (n < sizeof got) {
        ssize_t r = read(0, got + n, sizeof got - n);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) { printf("DPYERR terminal read=%zd errno=%d\n", r, errno); return; }
        n += r;
        if (n >= 3 && !memcmp(got + n - 3, "ok\n", 3)) { n -= 3; break; }
    }
    printf("DPYGOT %s %d ", row, k); hex(got, n); printf("\n");
}

static uint32_t pixel(uint32_t x, uint32_t y, uint32_t seed) {
    uint32_t r = (x * 7 + y * 3 + seed * 41) & 255, g = ((x * 13) ^ (y * 5)) & 255, b = ((x >> 3) + (y >> 2) * 11 + seed) & 255;
    return r << fb.rs | g << fb.gs | b << fb.bs;
}

static void paint(uint32_t seed) {
    for (uint32_t y = 0; y < fb.height; y++) {
        volatile uint32_t *p = (volatile uint32_t *)(map + (uint64_t)y * fb.stride);
        for (uint32_t x = 0; x < fb.width; x++) p[x] = pixel(x, y, seed);
    }
}

static void *painter(void *arg) {
    for (uint32_t s = (uint32_t)(uintptr_t)arg;; s++) paint(s);
    return 0;
}

static int present(uint32_t count, const struct rect *r, uint32_t buffer, uint32_t output) {
    struct record p = {.magic = MAGIC, .op = OP_PRESENT, .buffer = buffer, .output = output, .count = count, .cookie = 7};
    memcpy(p.rects, r, count * sizeof *r);
    return whole(write(dfd, &p, HEAD + count * sizeof *r), HEAD + count * sizeof *r);
}

/* The display opened, held and mapped, and the seed's picture drawn. */
static int take(int seed) {
    dfd = open("/dev/display0", O_RDWR | O_CLOEXEC);
    if (dfd < 0) return -errno;
    int e = ask_at(dfd, &fb, sizeof fb, AT_BUFFER(0));
    if (e == 0) e = request(dfd, OP_HOLD);
    if (e || seed < 0) return e;
    void *m = mmap(0, fb.bytes, PROT_READ | PROT_WRITE, MAP_SHARED, dfd, fb.offset);
    if (m == MAP_FAILED) return -errno;
    map = m;
    paint(seed);
    struct rect all = {0, 0, fb.width, fb.height};
    return present(1, &all, 0, 0);
}

static void tell(int c) { char b = c; if (write(up[1], &b, 1) != 1) _exit(99); }
static int asked(void) { char b = 0; return read(down[0], &b, 1) == 1 ? b : -1; }
static void ask(int c) { char b = c; if (write(down[1], &b, 1) != 1) printf("DPYERR ask\n"); }
static int told(int ms) {
    struct pollfd p = {up[0], POLLIN, 0};
    char b = 0;
    return poll(&p, 1, ms) == 1 && read(up[0], &b, 1) == 1 ? b : -1;
}

static pid_t child(void (*f)(void)) {
    if (up[0]) { close(up[0]); close(up[1]); close(down[0]); close(down[1]); }
    if (pipe2(up, O_CLOEXEC) || pipe2(down, O_CLOEXEC)) { printf("DPYERR pipe\n"); return -1; }
    fflush(stdout);
    pid_t p = fork();
    if (p == 0) {
        signal(SIGINT, SIG_IGN);
        f();
        _exit(0);
    }
    return p;
}

static void ended(const char *row, pid_t p) {
    int s = 0;
    if (waitpid(p, &s, 0) != p) printf("DPYEND %s wait errno=%d\n", row, errno);
    else if (WIFSIGNALED(s)) printf("DPYEND %s signal %d\n", row, WTERMSIG(s));
    else printf("DPYEND %s exit %d\n", row, WEXITSTATUS(s));
}

static void state(const char *row) {
    struct info in = {0};
    int fd = open("/dev/display0", O_RDONLY | O_CLOEXEC), e = ask_at(fd, &in, sizeof in, AT_INFO);
    printf("DPYSTATE %s %d %u\n", row, e, in.state);
    if (fd >= 0) close(fd);
}

/* ---- the display's own rows ---- */

static void ref(const char *name, long r) { printf("DPYREF %s %d\n", name, err(r)); }
static void ref_map(const char *name, size_t len, int prot, int flags, uint64_t off) {
    void *m = mmap(0, len, prot, flags, dfd, off);
    printf("DPYREF %s %d\n", name, m == MAP_FAILED ? -errno : 0);
    if (m != MAP_FAILED) munmap(m, len);
}

static int touch(volatile uint8_t *p) {
    signal(SIGBUS, on_fault); signal(SIGSEGV, on_fault);
    int s = sigsetjmp(jb, 1);
    if (s == 0) *p = 1;
    signal(SIGBUS, SIG_DFL); signal(SIGSEGV, SIG_DFL);
    return s;
}

static uint32_t who(void) {
    struct info in = {0};
    return ask_at(dfd, &in, sizeof in, AT_INFO) ? 99 : in.state;
}

/* A positional read that must be refused: its errno, and that nothing came. */
static int refused(int fd, size_t n, off_t at, int *clean) {
    unsigned char b[256];
    memset(b, 0xa5, sizeof b);
    int e = ask_at(fd, b, n, at);
    for (unsigned i = 0; i < sizeof b; i++) if (b[i] != 0xa5) *clean = 0;
    return e;
}

static void node(void) {
    struct stat st = {0};
    struct info in = {0};
    struct output o = {0};
    struct buffer b = {0};
    unsigned char ev[32];
    int ro = open("/dev/display0", O_RDONLY | O_NONBLOCK | O_CLOEXEC), e = err(ro), user = -1, s = 0, clean = 1;
    fstat(ro, &st);
    int ie = ask_at(ro, &in, sizeof in, AT_INFO), oe = ask_at(ro, &o, sizeof o, AT_OUTPUT(0));
    int be = ask_at(ro, &b, sizeof b, AT_BUFFER(0));
    int longer = refused(ro, 65, AT_INFO, &clean), shorter = refused(ro, 127, AT_OUTPUT(0), &clean);
    int place = refused(ro, 64, 64, &clean), between = refused(ro, 64, AT_BUFFER(0) + 32, &clean);
    int noout = refused(ro, 128, AT_OUTPUT(9), &clean), nobuf = refused(ro, 64, AT_BUFFER(9), &clean);
    int stream = err(read(ro, ev, 32)), part = err(read(ro, ev, 31)), sk = err(lseek(ro, 0, SEEK_SET));
    int io = err(ioctl(ro, _IO(0xE0, 3)));
    fflush(stdout);
    pid_t c = fork();
    if (c == 0) {
        if (setgid(1000) || setuid(1000)) _exit(200);
        _exit(open("/dev/display0", O_RDONLY) < 0 ? errno : 0);
    }
    if (c > 0 && waitpid(c, &s, 0) == c && WIFEXITED(s)) user = WEXITSTATUS(s);
    printf("DPYNODE open=%d mode=%o rdev=%u:%u user=%d info=%d output=%d buffer=%d longer=%d shorter=%d place=%d between=%d "
           "nooutput=%d nobuffer=%d clean=%d stream=%d part=%d lseek=%d ioctl=%d\n", e, (unsigned)st.st_mode,
           major(st.st_rdev), minor(st.st_rdev), user, ie, oe, be, longer, shorter, place, between, noout, nobuf, clean,
           stream, part, sk, io);
    printf("DPYINFO "); hex(&in, sizeof in);
    printf("\nDPYOUTPUT "); hex(&o, sizeof o);
    printf("\nDPYBUFFER "); hex(&b, sizeof b); printf("\n");
    if (ro >= 0) close(ro);
}

static void say(const char *name, long v) { printf("DPYREF %s %ld\n", name, v); }

/* Records that must do nothing: split, of another length, two at once, of
 * another magic or op, at a place, and HOLD where the descriptor is not both
 * ways: read only, or write only, as a shell's `>` opens one (here a
 * program's standard output, fed the record as its output). */
static void records(void) {
    struct record h = {.magic = MAGIC, .op = OP_HOLD}, two[2], bad;
    struct iovec half[2] = {{&h, 16}, {(char *)&h + 16, 16}};
    two[0] = h;
    memcpy((char *)two + HEAD, &h, HEAD);
    say("record-split", err(writev(dfd, half, 2)));
    say("record-byte", err(write(dfd, "x", 1)));
    say("record-short", err(write(dfd, &h, HEAD - 1)));
    say("record-long", err(write(dfd, &h, HEAD + 1)));
    say("record-two", err(write(dfd, two, 2 * HEAD)));
    say("record-place", err(pwrite(dfd, &h, HEAD, 0)));
    bad = h; bad.magic ^= 1; say("record-magic", err(write(dfd, &bad, HEAD)));
    bad = h; bad.op = 9; say("record-op", err(write(dfd, &bad, HEAD)));
    bad = h; bad.zero = 1; say("record-reserved", err(write(dfd, &bad, HEAD)));
    bad = h; bad.count = 1; say("record-count", err(write(dfd, &bad, HEAD + 16)));
    say("record-pointer", err(write(dfd, nowhere, HEAD)));
    int ro = open("/dev/display0", O_RDONLY | O_CLOEXEC), out = dup(1), wo = open("/dev/display0", O_WRONLY);
    say("hold-readonly", request(ro, OP_HOLD));
    fflush(stdout);
    dup2(wo, 1);
    int r = request(1, OP_HOLD);
    dup2(out, 1);
    say("hold-redirected", wo < 0 ? -1000 : r);
    close(ro); close(wo); close(out);
    say("state-after", who());
}

/* Every refusal: the records, the mapping, the system calls given it, PRESENT. */
static void refusals(void) {
    dfd = open("/dev/display0", O_RDWR | O_CLOEXEC);
    int e = dfd < 0 ? -errno : ask_at(dfd, &fb, sizeof fb, AT_BUFFER(0));
    if (e) { say("open", e); return; }
    const int rw = PROT_READ | PROT_WRITE;
    long page = 4096;
    size_t n = fb.bytes;
    struct rect all = {0, 0, fb.width, fb.height};
    records();
    ref_map("map-unheld", n, rw, MAP_SHARED, fb.offset);
    say("present-unheld", present(1, &all, 0, 0));
    say("release-unheld", request(dfd, OP_RELEASE));
    say("hold", request(dfd, OP_HOLD));
    say("state-held", who());
    say("hold-again", request(dfd, OP_HOLD));
    ref_map("map-private", n, rw, MAP_PRIVATE, fb.offset);
    ref_map("map-exec", n, rw | PROT_EXEC, MAP_SHARED, fb.offset);
    ref_map("map-readonly", n, PROT_READ, MAP_SHARED, fb.offset);
    ref_map("map-short", page, rw, MAP_SHARED, fb.offset);
    ref_map("map-long", n + page, rw, MAP_SHARED, fb.offset);
    ref_map("map-offset", n, rw, MAP_SHARED, fb.offset + page);
    uint8_t *m = mmap(0, n, rw, MAP_SHARED, dfd, fb.offset);
    say("map", m == MAP_FAILED ? -errno : 0);
    if (m == MAP_FAILED) return;
    map = m;
    ref_map("map-twice", n, rw, MAP_SHARED, fb.offset);
    ref("unmap-part", munmap(m, page));
    ref("protect", mprotect(m, page, PROT_READ));
    ref("remap", mremap(m, n, n + page, MREMAP_MAYMOVE) == MAP_FAILED ? -1 : 0);
    ref("advise", madvise(m, page, MADV_DONTNEED));
    ref("fixed-over", mmap(m + page, page, rw, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0) == MAP_FAILED ? -1 : 0);
    /* the buffer given to system calls */
    int z = open("/dev/zero", O_RDONLY | O_CLOEXEC), pp[2] = {-1, -1};
    if (pipe2(pp, O_CLOEXEC)) printf("DPYERR pipe\n");
    char one = 0;
    struct iovec to = {&one, 1}, from = {m, 1};
    ref("copy-read", read(z, m, 64));
    int f = open("/bin/displayprobe", O_RDONLY | O_CLOEXEC); /* a file in memory, not on a volume: read under the kernel lock */
    char b[64];
    if (pread(f, b, sizeof b, 0) != sizeof b) printf("DPYERR file\n");
    ref("copy-file", pread(f, m, sizeof b, 0));
    if (f >= 0) close(f);
    ref("copy-write", write(pp[1], m, 64));
    ref("copy-futex", syscall(SYS_futex, m, 1 /* WAKE */, 1, 0, 0, 0));
    ref("copy-vm", process_vm_readv(getpid(), &to, 1, &from, 1, 0));
    int mem = open("/proc/self/mem", O_RDONLY | O_CLOEXEC);
    say("copy-mem", mem < 0 ? -1000 : pread(mem, &one, 1, (off_t)(uintptr_t)m) == 1 ? 0 : -1);
    close(z); close(pp[0]); close(pp[1]); if (mem >= 0) close(mem);
    /* PRESENT */
    struct rect many[65], out = {fb.width - 1, 0, 2, 1}, wrap = {0xffffffff, 0, 2, 1}, none = {0, 0, 0, 0};
    struct record cut = {.magic = MAGIC, .op = OP_PRESENT, .count = 1, .rects = {all}};
    struct iovec parts[2] = {{&cut, HEAD}, {cut.rects, 16}};
    for (int i = 0; i < 65; i++) many[i] = (struct rect){i, i, 1, 1};
    say("present", present(1, &all, 0, 0));
    say("present-64", present(64, many, 0, 0));
    say("present-65", present(65, many, 0, 0));
    say("present-none", present(0, many, 0, 0));
    say("present-split", err(writev(dfd, parts, 2)));
    say("present-short", err(write(dfd, &cut, HEAD + 15)));
    say("present-outside", present(1, &out, 0, 0));
    say("present-wrap", present(1, &wrap, 0, 0));
    say("present-empty", present(1, &none, 0, 0));
    say("present-buffer", present(1, &all, 1, 0));
    say("present-output", present(1, &all, 0, 1));
    ref("unmap", munmap(m, n));
    say("unmapped-touch", touch(m));
    ref_map("map-after", n, rw, MAP_SHARED, fb.offset);
    say("release", request(dfd, OP_RELEASE));
    say("state-released", who());
    ref_map("map-released", n, rw, MAP_SHARED, fb.offset);
}

/* A line of /proc/self/status, in KiB. */
static long status(const char *name) {
    char b[4096] = {0};
    int fd = open("/proc/self/status", O_RDONLY | O_CLOEXEC);
    ssize_t n = fd < 0 ? -1 : read(fd, b, sizeof b - 1);
    if (fd >= 0) close(fd);
    char *f = n > 0 ? strstr(b, name) : 0;
    return f ? atol(f + strlen(name)) : -1;
}

/* The picture, its page-table entries, and a fork while it is mapped. */
static void picture(void) {
    long size = status("VmSize:"), rss = status("VmRSS:");
    int e = take(1);
    tell(e == 0 ? 'y' : 'n');
    if (e) { printf("DPYERR take %d\n", e); return; }
    printf("DPYSIZE size=%ld rss=%ld\n", status("VmSize:") - size, status("VmRSS:") - rss);
    printf("DPYMAP %llx %llu\n", (unsigned long long)(uintptr_t)map, (unsigned long long)fb.bytes);
    fcntl(down[0], F_SETFL, O_NONBLOCK);
    while (asked() < 0) { } /* on a processor all the while: the host reads its page tables */
    fflush(stdout);
    pid_t c = fork();
    if (c == 0) _exit(touch(map));
    int s = 0;
    waitpid(c, &s, 0);
    printf("DPYFORK %d\n", WIFEXITED(s) ? WEXITSTATUS(s) : -1);
    tell('f');
    while (asked() < 0) nap(10);
}

/* ---- the holds, by how each ends ---- */

enum how { RELEASE, CLOSE, EXIT, KILL, FAULT, EXEC, CHILD, THREADS, HUNG, STOPPED, UNMAPPED };
static const char *const hows[] = {
    "back-release", "back-close", "back-exit", "back-kill", "back-fault", "back-exec", "back-child", "back-threads",
    "back-hung", "back-stopped", "back-unmapped"
};
static enum how how;

static void threads(void) {
    for (long i = 0; i < 3; i++) {
        pthread_t t;
        if (pthread_create(&t, 0, painter, (void *)(100 * i))) printf("DPYERR thread\n");
    }
}

static void holder(void) {
    int e = take(how == UNMAPPED ? -1 : 10 + (int)how);
    tell(e == 0 ? 'y' : 'n');
    if (e) _exit(98);
    asked();
    switch (how) {
    case RELEASE: {
        unsigned char ev[32] = {0};
        struct pollfd p = {dfd, POLLIN, 0};
        int r = request(dfd, OP_RELEASE), t = touch(map), n = poll(&p, 1, 1000);
        ssize_t k = n == 1 ? read(dfd, ev, sizeof ev) : -1;
        printf("DPYAFTER release=%d touch=%d poll=%d revents=%x read=%zd kind=%u\n", r, t, n, (unsigned)p.revents, k, ev[14]);
        tell('d');
        asked();
        break;
    }
    case CLOSE: close(dfd); tell('d'); asked(); break;
    case EXIT: case UNMAPPED: break;
    case KILL: for (;;) pause();
    case FAULT: *(volatile int *)nowhere = 1; break;
    case EXEC: execl("/bin/displayprobe", "displayprobe", "after", (char *)0); break;
    case CHILD:
    {
        pid_t c = fork(); /* the child must not write the shared word: its 0 could land last */
        if (c == 0) { nap(60000); _exit(0); }
        sh->other = c;
        break;
    }
    case THREADS: threads(); nap(200); break; /* then exit_group, the threads still drawing */
    case HUNG: { sigset_t all; sigfillset(&all); sigprocmask(SIG_BLOCK, &all, 0); for (;;) { } }
    case STOPPED: raise(SIGSTOP); for (;;) pause();
    }
}

static void back(enum how h) {
    const char *row = hows[h];
    how = h;
    sh->other = 0;
    pid_t p = child(holder);
    if (told(10000) != 'y') { printf("DPYNOHOLD %s\n", row); kill(p, SIGKILL); ended(row, p); return; }
    printf("printed while %s holds\n", row);
    step(row, 0);
    ask('g');
    int reaped = 0;
    if (h == KILL) kill(p, SIGKILL);
    if (h == RELEASE || h == CLOSE) { if (told(5000) != 'd') printf("DPYERR %s did not go on\n", row); }
    else if (h == EXEC || h == HUNG || h == STOPPED) nap(500);
    else { ended(row, p); reaped = 1; }
    step(row, 1); /* the host presses the emergency keys here for the hung and the stopped */
    state(row);
    step(row, 2);
    if (h == RELEASE || h == CLOSE) ask('g');
    if (h == EXEC) kill(p, SIGTERM);
    if (!reaped) ended(row, p);
    if (sh->other > 0) { kill(sh->other, SIGKILL); waitpid(sh->other, 0, 0); } /* this is process 1 there, so its parent now */
}

/* ---- while it is held ---- */

static void still(void) {
    int e = take(30);
    tell(e == 0 ? 'y' : 'n');
    if (e == 0) asked();
}

static void second(void) {
    struct rect r = {0, 0, 1, 1};
    dfd = open("/dev/display0", O_RDWR | O_CLOEXEC);
    int o = err(dfd), b = ask_at(dfd, &fb, sizeof fb, AT_BUFFER(0));
    void *m = mmap(0, fb.bytes ? fb.bytes : 4096, PROT_READ | PROT_WRITE, MAP_SHARED, dfd, fb.offset);
    int me = m == MAP_FAILED ? -errno : 0, h = request(dfd, OP_HOLD), p = present(1, &r, 0, 0), l = request(dfd, OP_RELEASE);
    printf("DPYONE open=%d buffer=%d map=%d hold=%d present=%d release=%d state=%u\n", o, b, me, h, p, l, who());
    if (dfd >= 0) close(dfd);
}

static void quiet(void) {
    pid_t p = child(still);
    if (told(10000) != 'y') { printf("DPYNOHOLD hold-quiet\n"); kill(p, SIGKILL); ended("hold-quiet", p); return; }
    step("hold-quiet", 0);
    for (int i = 1; i <= 90; i++) printf("\033[3%dmline %d while held\033[0m\n", i % 8, i);
    printf("\033[5;5Hcursor\033[2J\033[Hthe last screen while held\n");
    second();
    ints = 0;
    step("hold-quiet", 1); /* the mouse, and Ctrl-C down the serial line */
    printf("DPYINT %d\n", (int)ints);
    ask('g');
    ended("hold-quiet", p);
    step("hold-quiet", 2);
}

static long memfree(void) {
    char b[256] = {0};
    int fd = open("/proc/meminfo", O_RDONLY | O_CLOEXEC);
    ssize_t n = fd < 0 ? -1 : read(fd, b, sizeof b - 1);
    if (fd >= 0) close(fd);
    char *f = n > 0 ? strstr(b, "MemFree:") : 0;
    return f ? atol(f + 8) : -1;
}

static void cycles(void) {
    long free0 = 0;
    int e = 0, i;
    for (i = 0; i < 101 && e == 0; i++) {
        if (i == 1) free0 = memfree(); /* after one, so what is made once is made */
        e = take(i);
        if (e == 0) e = request(dfd, OP_RELEASE);
        if (map) munmap((void *)map, fb.bytes);
        map = 0;
        if (dfd >= 0) close(dfd);
    }
    /* What as many mappings of ordinary memory, as long, cost the same process: page tables, which stay until it ends. */
    long after = memfree(), plain = after;
    for (int k = 1; k < i; k++) {
        volatile char *q = mmap(0, fb.bytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (q == MAP_FAILED) { printf("DPYERR plain mapping errno=%d\n", errno); break; }
        for (uint64_t at = 0; at < fb.bytes; at += 4096) q[at] = 1;
        munmap((void *)q, fb.bytes);
    }
    printf("DPYAGAIN cycles=%d errno=%d free=%ld after=%ld plain=%ld\n", i, e, free0, after, plain - memfree());
}

/* ---- the keys and the mouse of a holder ---- */

static int kfd = -1, mfd = -1;
static void listen_in(void) {
    kfd = open("/dev/keys0", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    mfd = open("/dev/mouse0", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
}

static void gather(void) {
    unsigned char r[32];
    while (read(kfd, r, 32) == 32) {
        int n = sh->nkeys;
        if (n < KEYS_WORDS) sh->keys[n] = (r[18] | r[19] << 8) | (unsigned)r[20] << 16 | (unsigned)r[15] << 24;
        sh->nkeys = n + 1;
    }
    struct pollfd p = {mfd, POLLIN, 0};
    while (poll(&p, 1, 0) == 1) {
        int n = sh->ntook;
        long before = n < 2 ? memfree() : 0;
        if (read(mfd, r, 32) != 32) break;
        if (n < 2) { sh->took[n] = before - memfree(); sh->ntook = n + 1; }
        sh->nmouse++;
    }
}

/* A holder that reads its input all along, its readers open before the hold. */
static void listener(void) {
    listen_in();
    tell(kfd >= 0 && mfd >= 0 ? 'o' : 'n');
    asked();
    int e = take(40);
    tell(e == 0 ? 'y' : 'n');
    if (e) _exit(98);
    fcntl(down[0], F_SETFL, O_NONBLOCK);
    while (asked() < 0) { gather(); nap(5); }
    gather();
}

static void heard(const char *row) {
    printf("DPYKEYS %s mouse=%d keys=", row, sh->nmouse);
    for (int i = 0; i < sh->nkeys && i < KEYS_WORDS; i++) printf("%s%x", i ? "," : "", sh->keys[i]);
    printf("\n");
}

/* The steps before the hold, during it and after it; `chord`: the host ends it with the emergency keys. */
static void listening(const char *row, int chord) {
    int k0 = -1, m0 = -1;
    unsigned char r[32];
    sh->nkeys = sh->nmouse = 0;
    pid_t p = child(listener);
    if (told(5000) != 'o') { printf("DPYNOHOLD %s\n", row); kill(p, SIGKILL); ended(row, p); return; }
    step(row, 0);
    ask('h');
    if (told(10000) != 'y') { printf("DPYNOHOLD %s\n", row); kill(p, SIGKILL); ended(row, p); return; }
    nap(100);
    heard(row); /* what was waiting at the hold: nothing typed before it */
    k0 = open("/dev/keys0", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    m0 = open("/dev/mouse0", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    step(row, 1);
    struct pollfd q[2] = {{k0, POLLIN, 0}, {m0, POLLIN, 0}};
    int woken = poll(q, 2, 300), kr = read(k0, r, 32) < 0 ? -errno : 1, mr = read(m0, r, 32) < 0 ? -errno : 1;
    printf("DPYSILENT %s poll=%d keys=%d mouse=%d\n", row, woken, kr, mr);
    close(k0); close(m0);
    if (!chord) ask('g');
    ended(row, p);
    heard(row);
    step(row, 2);
    step(row, 3);
}

/* ---- the other boots ---- */

static int drawing;
static void lasting(void) {
    for (int s = 1; s < 65; s++) if (s != SIGKILL && s != SIGSTOP) signal(s, SIG_IGN);
    int e = take(50);
    if (e == 0 && drawing) threads();
    tell(e == 0 ? 'y' : 'n');
    for (;;) pause();
}

static void held_by_child(const char *row) {
    child(lasting);
    if (told(10000) != 'y') { printf("DPYNOHOLD %s\n", row); return; }
    printf("printed while %s holds\n", row);
    step(row, 0);
}

/* How many small reads the kernel answered before its lock, and how many it sent on to the locked way. */
static int counted(long *answered, long *refused) {
    static char b[32768];
    int fd = open("/proc/pax-cpus", O_RDONLY | O_CLOEXEC);
    ssize_t n = 0, k;
    while (fd >= 0 && n < (ssize_t)sizeof b - 1 && (k = read(fd, b + n, sizeof b - 1 - n)) > 0) n += k;
    if (fd >= 0) close(fd);
    b[n] = 0;
    char *at = strstr(b, "reads answered ");
    return at && sscanf(at, "reads answered %ld refused %ld", answered, refused) == 2;
}

enum { EARLY = 100, SMALL = 64 };
static void early(void) {
    static unsigned char plain[4096] __attribute__((aligned(4096)));
    static unsigned char page[4096];
    struct timespec ahead[2] = {{2100000000, 0}, {0, UTIME_OMIT}}; /* so that no read owes the file a new access time */
    long a0 = 0, a1 = 0, a2 = 0, r0 = 0, r1 = 0, r2 = 0;
    int own = 0, fault = 0, given = 0, changed = 0;
    memset(page, 0xa5, sizeof page);
    int f = mkdir("/vol", 0755) || mount("/dev/vda", "/vol", "ext2", 0, 0) ? -1 : open("/vol/page", O_RDWR | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (f < 0 || pwrite(f, page, sizeof page, 0) != sizeof page || futimens(f, ahead)) { printf("DPYERR volume errno=%d\n", errno); return; }
    int e = take(60);
    if (e) { printf("DPYNOHOLD copy-early\nDPYERR take %d\n", e); return; }
    plain[0] = 1; /* a page of its own, there and writable */
    counted(&a0, &r0);
    for (int i = 0; i < 200 && a1 <= a0; i++) { if (pread(f, plain, SMALL, 0) != SMALL) break; counted(&a1, &r1); }
    if (!counted(&a0, &r0)) printf("DPYERR counts\n");
    for (int i = 0; i < EARLY; i++) own += pread(f, plain, SMALL, 0) == SMALL && plain[0] == 0xa5 && plain[SMALL - 1] == 0xa5;
    counted(&a1, &r1);
    for (int i = 0; i < EARLY; i++) {
        ssize_t n = pread(f, (void *)(map + i * 4096L), SMALL, 0);
        fault += n < 0 && errno == EFAULT;
        given += n >= 0;
    }
    counted(&a2, &r2);
    for (int i = 0; i < EARLY; i++)
        for (uint32_t at = i * 4096; at < i * 4096u + SMALL; at += 4) {
            uint32_t y = at / fb.stride, x = at % fb.stride / 4;
            if (x < fb.width && *(volatile uint32_t *)(map + at) != pixel(x, y, 60)) { changed++; break; }
        }
    printf("DPYEARLY own=%d answered=%ld fault=%d given=%d early=%ld sent=%ld changed=%d\n", own, a1 - a0, fault, given, a2 - a1, r2 - r1, changed);
}

/* ---- by hand ---- */

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }

static int look(void) {
    struct info in = {0};
    struct output o = {0};
    int fd = open("/dev/display0", O_RDONLY | O_CLOEXEC), e = err(fd);
    if (e == 0) e = ask_at(fd, &in, sizeof in, AT_INFO);
    if (e == 0) e = ask_at(fd, &o, sizeof o, AT_OUTPUT(0));
    if (e == 0) e = ask_at(fd, &fb, sizeof fb, AT_BUFFER(0));
    if (e) { printf("display0: %s\n", strerror(-e)); return 1; }
    printf("held by       %s\n", in.state == 0 ? "the console" : in.state == 1 ? "this program" : "another program");
    printf("monitor       %.4s \"%.16s\" product %04x serial %08x\n", o.maker, o.model, o.product, o.serial);
    printf("size          %u x %u pixels, %u x %u mm\n", o.width, o.height, o.mm_w, o.mm_h);
    printf("a row         %u bytes (the pixels take %u)\n", fb.stride, fb.width * 4);
    printf("buffer        %llu bytes, %s\n", (unsigned long long)fb.bytes, fb.flags & 2 ? "write-combining" : "UNCACHED");
    printf("colours       %u bits, red at %u, green at %u, blue at %u\n", fb.bpp, fb.rs, fb.gs, fb.bs);
    return 0;
}

/* A white line on the outermost pixels, eight colour bars above a grey ramp, and a white line down from the top left
 * corner, one pixel right for one down: a wrong row length slants the bars and breaks it. */
static void judged(void) {
    for (uint32_t y = 0; y < fb.height; y++) {
        volatile uint32_t *p = (volatile uint32_t *)(map + (uint64_t)y * fb.stride);
        for (uint32_t x = 0; x < fb.width; x++) {
            uint32_t b = 7 - x * 8 / fb.width, g = x * 255 / (fb.width - 1), white = 255u << fb.rs | 255u << fb.gs | 255u << fb.bs;
            uint32_t bars = (b & 2 ? 255u << fb.rs : 0) | (b & 4 ? 255u << fb.gs : 0) | (b & 1 ? 255u << fb.bs : 0);
            int edge = x == 0 || y == 0 || x == fb.width - 1 || y == fb.height - 1 || x == y;
            p[x] = edge ? white : y < fb.height / 2 ? bars : g << fb.rs | g << fb.gs | g << fb.bs;
        }
    }
}

static int by_hand(const char *mode, int seconds) {
    int hang = !strcmp(mode, "hang"), frames = 0;
    printf("pid %d holds the screen %s; from another terminal: sudo kill -9 %d\n", (int)getpid(),
           hang ? "until Ctrl+Alt+Backspace" : "for a moment", (int)getpid());
    int e = take(1);
    if (e) { printf("not held: %s\n", strerror(-e)); return 1; }
    double a = now(), z = a;
    while (z - a < 1) { paint(frames++); z = now(); }
    judged();
    if (hang) {
        sigset_t all;
        sigfillset(&all);
        sigprocmask(SIG_BLOCK, &all, 0);
        while (now() - z < 60) { }
        printf("nobody ended it in 60 s\n");
        return 1;
    }
    nap(seconds * 1000L);
    struct rect every = {0, 0, fb.width, fb.height};
    int p = present(1, &every, 0, 0), r = request(dfd, OP_RELEASE);
    printf("%d frames in %.2f s: %.1f ms a frame, %.0f MB/s; present %d, release %d\n", frames, z - a, (z - a) * 1000 / frames,
           (double)frames * fb.width * 4 * fb.height / 1e6 / (z - a), p, r);
    return p || r;
}

int main(int argc, char **argv) {
    const char *mode = argc > 1 ? argv[1] : "";
    if (!strcmp(mode, "look")) return look();
    if (!strcmp(mode, "show") || !strcmp(mode, "hang")) {
        int n = argc > 2 ? atoi(argv[2]) : 10;
        return by_hand(mode, n < 1 ? 1 : n > 60 ? 60 : n);
    }
    if (!strcmp(mode, "after")) { nap(60000); return 0; }
    setvbuf(stdout, 0, _IOLBF, 0);
    signal(SIGPIPE, SIG_IGN);
    struct sigaction sa = {.sa_handler = on_int};
    sigaction(SIGINT, &sa, 0);
    sh = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    if (sh == MAP_FAILED) { printf("DPYERR shared\nDPYDONE\n"); return 1; }
    if (!strcmp(mode, "panic") && argc > 2 && !strcmp(argv[2], "hidden")) {
        /* No session on the console and a write under way on a hidden text terminal: the report belongs on the screen. */
        step("panic", 0);
        signal(SIGHUP, SIG_IGN);
        int left = ioctl(0, TIOCNOTTY), hidden = open("/dev/tty2", O_RDWR);
        if (left || hidden < 0 || write(hidden, "hidden\r\n", 8) != 8) { printf("DPYERR hidden %d %d errno=%d\nDPYDONE\n", left, hidden, errno); return 1; }
        static const char clean[] = "\033[H\033[2J";
        if (write(1, clean, sizeof clean - 1) != sizeof clean - 1) return 1;
        printf("DPYPANIC %ld\n", syscall(SYS_getppid, 0x5105cd04));
        printf("DPYDONE\n");
        return 1;
    }
    if (!strcmp(mode, "panic")) {
        drawing = argc > 2 && !strcmp(argv[2], "draw");
        held_by_child("panic");
        printf("DPYPANIC %ld\n", syscall(SYS_getppid, 0x5105cd04));
        nap(3000);
        printf("DPYDONE\n");
        return 0;
    }
    if (!strcmp(mode, "end")) {
        drawing = 1;
        held_by_child("end-held");
        return 0;
    }
    if (!strcmp(mode, "early")) {
        ended("copy-early", child(early));
        printf("DPYDONE\n");
        return 0;
    }
    if (!strcmp(mode, "stuck")) {
        pid_t p = child(lasting);
        if (told(10000) != 'y') printf("DPYNOHOLD back-stuck\n");
        else {
            step("back-stuck", 0);
            kill(p, SIGKILL);
            /* A bounded test fixture, not a clock measurement. */
            static const char sample[] = "<4>testwords: the TSC runs at 2693573668 Hz against kernel/clock over 1000 ms (a test kernel): the known hold is timed at it\n";
            int writer = open("/dev/kmsg", O_WRONLY);
            if (writer < 0 || write(writer, sample, sizeof sample - 1) != sizeof sample - 1) return 9;
            close(writer);
            step("back-stuck", 1);
        }
        printf("DPYDONE\n");
        return 0;
    }
    node();
    fflush(stdout);
    pid_t p = child(refusals);
    ended("display-refuse", p);
    p = child(picture);
    if (told(10000) == 'y') {
        step("display-pixels", 0);
        ask('g');
        if (told(10000) != 'f') printf("DPYERR fork\n");
        step("display-pixels", 1);
        ask('g');
    } else printf("DPYNOHOLD display-pixels\n");
    ended("display-pixels", p);
    quiet();
    p = child(cycles);
    ended("hold-again", p);
    step("hold-again", 0);
    for (enum how h = RELEASE; h <= UNMAPPED; h++) back(h);
    listening("key-typing", 0);
    listening("key-modifier", 0);
    listening("key-chord", 1);
    printf("DPYMOUSE reads=%d first=%ld second=%ld\n", sh->ntook, sh->took[0], sh->took[1]);
    printf("DPYDONE\n");
    return 0;
}
