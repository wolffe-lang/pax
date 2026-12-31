/* An original black-box probe of /dev/keys0. No kernel's or driver's source
 * was consulted: the record and the two queries are read as
 * tests/mpx6-display states them. Every record is printed whole, as hex, so
 * tools/key-session decodes and judges it independently of this program.
 * Results go to stdout (COM1).
 *
 *   keyprobe        every row below, holding the display: the keys are its own
 *   keyprobe silent key-node, key-letter and finish: a kernel on which nobody
 *                   holds the display, whose key device gives nothing;
 *                   STATE of keyboards 1 and 2 is asked at the letter's
 *                   byte, while the key is still down
 *
 * `KEYNOW <ns>` (CLOCK_MONOTONIC) first and last. For each row: `KEYREADY <i>
 * <label>`, on which the host presses the row's keys; `KEYREC <64 hex digits>`
 * for each record; then `KEYSTATE <device> <answer> <96 hex digits>` for each
 * keyboard seen (what STATE answers once the row is quiet), `KEYBYTES <hex>`
 * (what the console's terminal, in raw mode, read meanwhile; `-` for nothing,
 * which is all it may read while the display is held)
 * and `KEYROW <label> <count>`. A row waits up to 4 s for its first record or
 * byte, then until `quiet` ms pass with neither: 500, but 300 where the row
 * ends with keys down (the console types a key held 500 ms again and again,
 * when nothing holds, so a longer quiet would never come) and more where the host waits inside
 * the row. key-lost sleeps through the host's presses first, so the queue
 * fills.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

struct keys_info { uint32_t zero0, version, step_ns, keyboards, record, queue, zero[2]; };
struct keys_state { uint32_t zero0; uint16_t device, mods; uint32_t seq, zero; uint8_t down[32]; };
#define KEYS_INFO 0
#define KEYS_STATE(n) (4096 + 64 * (off_t)(n))

static const char *labels[] = {
    "key-node", "key-arrived", "key-letter", "key-all-usb", "key-super-usb", "key-modifiers", "key-rollover",
    "key-held-usb", "key-state-down", "key-state-up", "key-unplug", "key-all-ps2", "key-super-ps2",
    "key-held-ps2", "key-lost", "key-after-lost", "finish"
};
enum { NODE = 0, LETTER = 2, HELD_USB = 7, DOWN = 8, UNPLUG = 10, HELD_PS2 = 13, LOST = 14, ROWS = sizeof labels / sizeof labels[0], FINISH = ROWS - 1 };
static unsigned seen[16], nseen;
static unsigned char typed[8192];
static unsigned ntyped;

static long long now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) return -1;
    return (long long)t.tv_sec * 1000000000LL + t.tv_nsec;
}

static void hex(const void *p, unsigned n) {
    const unsigned char *b = p;
    for (unsigned i = 0; i < n; i++) printf("%02x", b[i]);
}

static void nap(long ms) {
    struct timespec t = {ms / 1000, ms % 1000 * 1000000};
    nanosleep(&t, 0);
}

static int drain(int fd) {
    unsigned char buf[32 * 16];
    int n = 0;
    for (;;) {
        ssize_t k = read(fd, buf, sizeof buf);
        if (k < 0) {
            if (errno != EAGAIN) printf("KEYERR read errno=%d\n", errno);
            return n;
        }
        if (k == 0 || k % 32) { printf("KEYERR read size=%zd\n", k); return n; }
        for (ssize_t i = 0; i < k; i += 32, n++) {
            unsigned d = buf[i + 12] | buf[i + 13] << 8, j = 0;
            printf("KEYREC "); hex(buf + i, 32); printf("\n");
            while (j < nseen && seen[j] != d) j++;
            if (j == nseen && nseen < 16) seen[nseen++] = d;
        }
    }
}

/* A positional read that must be refused: its errno, and that nothing came. */
static int refused(int fd, size_t n, off_t at, int *clean) {
    unsigned char b[96];
    memset(b, 0xa5, sizeof b);
    ssize_t r = pread(fd, b, n, at);
    int e = errno;
    for (unsigned i = 0; i < sizeof b; i++) if (b[i] != 0xa5) *clean = 0;
    return r < 0 ? -e : 1000 + (int)r;
}

/* The node's shape: its mode and number; INFO, and queries of a wrong
 * length, at a wrong place and of no keyboard; that a query takes no record
 * (`stream`: the kind and flags of the plain read after them, or its errno);
 * a short read, an empty one, poll, lseek, an ioctl, and what a write-only
 * open, a write and a user's open answer. */
static void node(int fd, int open_errno) {
    struct stat st = {0};
    struct keys_info in = {0};
    struct timespec res = {0};
    int ir = 0, longer = 0, shorter = 0, at = 0, between = 0, far = 0, none = 0, clean = 1;
    int sr = 0, er = 0, pr = -1, sk = 0, io = 0, wr, ww = 0, user = -1;
    unsigned char b[32] = {0};
    char stream[24] = "-";
    int w = open("/dev/keys0", O_WRONLY | O_CLOEXEC);
    wr = w < 0 ? -errno : 0;
    if (w >= 0) close(w);
    if (fd >= 0) {
        struct pollfd p = {fd, POLLIN, 0};
        fstat(fd, &st);
        ir = pread(fd, &in, sizeof in, KEYS_INFO) == sizeof in ? 0 : -errno;
        if (clock_getres(CLOCK_MONOTONIC, &res) || res.tv_sec) res.tv_nsec = 0;
        longer = refused(fd, 33, KEYS_INFO, &clean);
        shorter = refused(fd, 47, KEYS_STATE(1), &clean);
        at = refused(fd, 32, 8, &clean);
        between = refused(fd, 48, KEYS_STATE(1) + 8, &clean);
        far = refused(fd, 48, (off_t)-1, &clean);
        none = refused(fd, 48, KEYS_STATE(0xfff0), &clean);
        if (read(fd, b, 32) == 32) snprintf(stream, sizeof stream, "%u:%u", b[14], b[15]);
        else snprintf(stream, sizeof stream, "%d", -errno);
        sr = read(fd, b, 31) < 0 ? -errno : 0;
        while (read(fd, b, 32) == 32) { }
        er = -errno;
        pr = poll(&p, 1, 0);
        sk = lseek(fd, 0, SEEK_SET) < 0 ? -errno : 0;
        io = ioctl(fd, _IOWR(0xE0, 0x20, struct keys_info), &in) < 0 ? -errno : 0;
        ww = write(fd, b, 32) < 0 ? -errno : 0;
    }
    fflush(stdout);
    pid_t c = fork();
    if (c == 0) {
        if (setgid(1000) || setuid(1000)) _exit(200);
        int u = open("/dev/keys0", O_RDONLY);
        _exit(u < 0 ? errno : 0);
    }
    int s = 0;
    if (c > 0 && waitpid(c, &s, 0) == c && WIFEXITED(s)) user = WEXITSTATUS(s);
    printf("KEYAPI open=%d mode=%o rdev=%u:%u info=%d longer=%d shorter=%d place=%d between=%d far=%d nostate=%d "
           "clean=%d stream=%s short=%d empty=%d poll=%d lseek=%d ioctl=%d wronly=%d write=%d user=%d zero=%u version=%u "
           "step=%u resolution=%ld keyboards=%u record=%u queue=%u\n",
           -open_errno, (unsigned)st.st_mode, major(st.st_rdev), minor(st.st_rdev), ir, longer, shorter, at, between, far,
           none, clean, stream, sr, er, pr, sk, io, wr, ww, user, in.zero0 | in.zero[0] | in.zero[1], in.version,
           in.step_ns, res.tv_nsec, in.keyboards, in.record, in.queue);
}

int main(int argc, char **argv) {
    int silent = argc > 1 && !strcmp(argv[1], "silent");
    struct termios raw;
    setvbuf(stdout, 0, _IOLBF, 0);
    if (tcgetattr(0, &raw) == 0) {
        cfmakeraw(&raw);
        raw.c_oflag |= OPOST | ONLCR;
        raw.c_cc[VMIN] = 0;
        raw.c_cc[VTIME] = 0;
        tcsetattr(0, TCSANOW, &raw);
    }
    printf("KEYNOW %lld\n", now());
    int fd = open("/dev/keys0", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) printf("KEYERR open errno=%d\n", errno);
    if (!silent) {
        uint32_t hold[8] = {0x31595044 /* "DPY1" */, 1}; /* tests/mpx6-display: a record, HOLD */
        int d = open("/dev/display0", O_RDWR | O_CLOEXEC);
        if (d < 0 || write(d, hold, sizeof hold) != sizeof hold) printf("KEYERR hold errno=%d\n", errno);
    }
    for (unsigned row = 0; row < ROWS; row++) {
        if (silent && row != NODE && row != LETTER && row != FINISH) continue;
        int n = 0;
        ntyped = 0;
        if (silent) { seen[0] = 1; seen[1] = 2; nseen = 2; }
        printf("KEYREADY %u %s\n", row, labels[row]);
        if (row == NODE) {
            /* A second reader, with a queue of its own from its open on: the
             * first reader's arrivals stay for key-arrived. */
            int f2 = open("/dev/keys0", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
            node(f2, f2 < 0 ? errno : 0);
            if (f2 >= 0) close(f2);
            printf("KEYROW %s 0\n", labels[row]);
            continue;
        }
        if (row == LOST && fd >= 0) nap(5000);
        struct pollfd p[2] = {{0, POLLIN, 0}, {fd, POLLIN, 0}};
        int quiet = row == DOWN ? 300 : row == HELD_USB || row == HELD_PS2 ? 1500 : row == UNPLUG ? 2000 : 500;
        int timeout = row == UNPLUG ? 5000 : 4000;
        while (row != FINISH && poll(p, fd < 0 ? 1 : 2, timeout) > 0) {
            if (p[0].revents) {
                ssize_t k = ntyped < sizeof typed ? read(0, typed + ntyped, sizeof typed - ntyped) : -1;
                if (k <= 0) { printf("KEYERR terminal read=%zd\n", k); break; }
                ntyped += k;
                if (silent) { /* the key came by both at once: what the device has is looked at before leaving */
                    if (fd >= 0) n += drain(fd);
                    break;
                }
            }
            if (fd >= 0 && p[1].revents) {
                int k = drain(fd);
                if (k == 0) { printf("KEYERR poll said %x and read gave nothing\n", (unsigned)p[1].revents); break; }
                n += k;
            }
            timeout = quiet;
        }
        for (unsigned j = 0; fd >= 0 && j < nseen; j++) {
            struct keys_state s = {0};
            int r = pread(fd, &s, sizeof s, KEYS_STATE(seen[j])) == sizeof s ? 0 : -errno;
            printf("KEYSTATE %u %d ", seen[j], r); hex(&s, sizeof s); printf("\n");
        }
        printf("KEYBYTES ");
        if (ntyped) hex(typed, ntyped); else printf("-");
        printf("\nKEYROW %s %d\n", labels[row], n);
    }
    printf("KEYNOW %lld\nKEYDONE\n", now());
    return 0;
}
