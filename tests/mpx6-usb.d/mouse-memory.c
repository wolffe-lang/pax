/* mouse-memory: what a read of /dev/mouse0 does to the machine's memory. An original probe; tests/mpx6-usb.d/mouse-memory.py
 * drives it and judges what it prints. No kernel or driver source was consulted.
 *
 *   mouse-memory page   free memory over the first read of a record in the boot, and over the second
 *   mouse-memory full   every page of the machine taken first; then the boot's first read of a record, and one more
 *                       after the memory is given back
 *
 * `MM ready N`: the host moves the mouse once. A record is printed as 64 hex digits.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define PAGE 4096UL
#define HOLES 32

static int mouse = -1;

/* KiB free, or minus the errno of the open: with no page free the file cannot be made. */
static long memfree(void) {
    char b[256] = {0};
    int fd = open("/proc/meminfo", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -errno;
    ssize_t n = read(fd, b, sizeof b - 1);
    close(fd);
    char *f = n > 0 ? strstr(b, "MemFree:") : 0;
    return f ? atol(f + 8) : 0;
}

/* One record, waited for up to 10 s without a call that could want memory. */
static ssize_t take(unsigned char *r) {
    struct timespec t = {0, 10000000};
    for (int i = 0; i < 1000; i++) {
        ssize_t n = read(mouse, r, 32);
        if (n >= 0 || errno != EAGAIN) return n < 0 ? -errno : n;
        nanosleep(&t, 0);
    }
    return -EAGAIN;
}

static void said(const char *name, ssize_t n, const unsigned char *r, long before, long after) {
    printf("MM %s size=%zd before=%ld after=%ld record=", name, n, before, after);
    for (int i = 0; i < 32; i++) printf("%02x", r[i]);
    printf("\n");
}

static void page(void) {
    unsigned char r[32] = {0};
    static const char *const names[] = {"first", "second"};
    for (int i = 0; i < 2; i++) {
        struct pollfd p = {mouse, POLLIN, 0};
        memset(r, 0, sizeof r);
        printf("MM ready %d\n", i);
        int k = poll(&p, 1, 10000);
        long before = memfree();
        ssize_t n = k == 1 ? take(r) : -ETIME;
        said(names[i], n, r, before, memfree());
    }
}

static struct { void *at; size_t size; } got[8192];

static void full(void) {
    unsigned char r[32] = {0};
    int n = 0, holes = 0;
    /* Single pages missing in a mapped run: their page tables are there, so each can take the very last page. */
    char *run = mmap(0, 2 * HOLES * PAGE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (run == MAP_FAILED) { printf("MM error run errno=%d\n", errno); return; }
    memset(run, 1, 2 * HOLES * PAGE);
    for (int i = 0; i < HOLES; i++) munmap(run + 2 * i * PAGE, PAGE);
    said("warm", 0, r, memfree(), memfree()); /* what printing needs is there before the memory is not */
    for (size_t size = 1 << 20; size >= PAGE; size /= 2)
        while (n < 8192) {
            void *p = mmap(0, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (p == MAP_FAILED) break;
            memset(p, 1, size);
            got[n].at = p;
            got[n++].size = size;
        }
    while (holes < HOLES && mmap(run + 2 * holes * PAGE, PAGE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0) != MAP_FAILED) holes++;
    long before = memfree(); /* said before the read, for a kernel that does not come back from it */
    printf("MM filled mappings=%d holes=%d of %d meminfo=%ld\n", n, holes, HOLES, before);
    printf("MM ready 0\n");
    ssize_t k = take(r);
    long after = memfree();
    said("full", k, r, before, after);
    /* The host looks at the machine's memory here, and types a byte. */
    printf("MM look 0\n");
    if (read(0, r, 1) < 0) printf("MM error terminal errno=%d\n", errno);
    while (n > 0) { n--; munmap(got[n].at, got[n].size); }
    munmap(run, 2 * HOLES * PAGE);
    memset(r, 0, sizeof r);
    before = memfree();
    printf("MM ready 1\n");
    k = take(r);
    said("later", k, r, before, memfree());
}

int main(int argc, char **argv) {
    setvbuf(stdout, 0, _IONBF, 0);
    mouse = open("/dev/mouse0", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (mouse < 0) printf("MM error open errno=%d\n", errno);
    else if (argc > 1 && !strcmp(argv[1], "full")) full();
    else page();
    printf("MM done\n");
    return 0;
}
