/* What a switch between text terminals takes from the processor, asked of Linux and of PAX by one program (switchtime.py
 * presses the keys and reads this). With one processor, whatever a switch costs is time a loop reading the processor's
 * clock does not get. It fills terminals 1 and 2 with text, then loops for two stretches of equal length: `quiet`, with
 * no key, and `switches`, while Ctrl+Alt+F2 and Ctrl+Alt+F1 come from outside, HOLD apart. A gap is two readings of the
 * clock more than half a microsecond apart. Every gap within WINDOW of a switch's first long one is the switch's. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

enum { STRETCH_MS = 6000, WINDOW_MS = 200, LONG_US = 50, GAPS = 1 << 18 };
static struct gap { uint64_t at, len; } gaps[GAPS];

static uint64_t tsc(void) {
    uint32_t lo, hi;
    __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi));
    return (uint64_t)hi << 32 | lo;
}
static uint64_t ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}
static void all(int fd, const char *p, size_t n) {
    while (n) {
        ssize_t r = write(fd, p, n);
        if (r <= 0) { printf("st: FAIL write %d\n", errno); exit(1); }
        p += r;
        n -= (size_t)r;
    }
}
/* Every cell but the last, a different sign beside each; `k` sets the two terminals apart. */
static void fill(int fd, int cells, int k) {
    char *b = malloc((size_t)cells);
    for (int i = 0; i < cells - 1; i++) b[i] = (char)(33 + (i * 7 + i / 94 + k) % 94);
    all(fd, "\033[?25l\033[2J\033[H", 13); /* no cursor: Linux's blinks */
    all(fd, b, (size_t)cells - 1);
    free(b);
}
static int stretch(double per_us) {
    uint64_t least = (uint64_t)(per_us / 2), end = (uint64_t)(per_us * 1000 * STRETCH_MS), n = 0;
    uint64_t t0 = tsc(), last = t0;
    for (;;) {
        uint64_t t = tsc();
        if (t - last > least) {
            if (n == GAPS) { printf("st: FAIL more gaps than the table holds\n"); exit(1); }
            gaps[n].at = last - t0;
            gaps[n++].len = t - last;
        }
        if (t - t0 > end) return (int)n;
        last = t;
    }
}

int main(void) {
    setvbuf(stdout, 0, _IOLBF, 0);
    int one = open("/dev/tty1", O_RDWR | O_NOCTTY), two = open("/dev/tty2", O_RDWR | O_NOCTTY);
    struct winsize w = {0};
    if (one < 0 || two < 0 || ioctl(two, TIOCGWINSZ, &w)) { printf("st: FAIL open %d %d errno %d\n", one, two, errno); return 1; }
    int cells = w.ws_col * w.ws_row;
    char fb[80] = "";
    int f = open("/proc/fb", O_RDONLY);
    if (f >= 0) { ssize_t r = read(f, fb, sizeof fb - 1); fb[r > 0 ? r - 1 : 0] = 0; }
    printf("st: grid %dx%d, /proc/fb: %s\n", w.ws_col, w.ws_row, fb[0] ? fb : "none");
    uint64_t n0 = ns(), c0 = tsc();
    while (ns() - n0 < 500000000) {}
    double per_us = (double)(tsc() - c0) / ((double)(ns() - n0) / 1000);
    printf("st: ready\n");
    for (int s = 0; s < 2; s++) {
        /* What was said since is on terminal 1 of PAX: filled again, so both pictures are whole. */
        printf("st: %s\n", s ? "switches" : "quiet");
        tcdrain(1);
        fill(two, cells, 47);
        fill(one, cells, 0);
        usleep(1500000);
        int n = stretch(per_us);
        double sum = 0, most = 0;
        for (int i = 0; i < n; i++) {
            double us = (double)gaps[i].len / per_us;
            sum += us;
            if (us > most) most = us;
        }
        printf("\nst: %s took %.1f us in %d gaps, longest %.1f us, of %d ms\n", s ? "switches" : "quiet", sum, n, most, STRETCH_MS);
        for (int i = 0; s && i < n; i++) {
            if ((double)gaps[i].len / per_us < LONG_US) continue;
            uint64_t from = gaps[i].at;
            double one_sum = 0, one_most = 0;
            for (; i < n && (double)(gaps[i].at - from) / per_us < WINDOW_MS * 1000; i++) {
                double us = (double)gaps[i].len / per_us;
                one_sum += us;
                if (us > one_most) one_most = us;
            }
            i--;
            printf("st: switch at %.0f ms: %.1f us, longest %.1f us\n", (double)from / per_us / 1000, one_sum, one_most);
        }
    }
    printf("st: done\n");
    sleep(8); /* the pictures are taken now */
    return 0;
}
