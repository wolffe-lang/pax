/* Descriptor membrane for the reader. No write, exclusive open or rescan. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <sys/stat.h>
#include <unistd.h>
#if defined(__linux__)
#include <linux/fs.h>
#include <sys/ioctl.h>
#endif

static char path[4096];

void paxpart_path_byte(long at, long value) {
    path[at] = (char)value;
}

long paxpart_open(void) {
    struct stat target;
    int access = stat(path, &target) == 0 && S_ISREG(target.st_mode) ? O_RDWR : O_RDONLY;
    int fd = open(path, access | O_CLOEXEC | O_NONBLOCK);
    return fd < 0 ? -errno : fd;
}

void paxpart_close(long fd) {
    (void)close((int)fd);
}

long paxpart_capacity(long fd) {
#if defined(__linux__)
    uint64_t bytes = 0;
    if (ioctl((int)fd, BLKGETSIZE64, &bytes) < 0) return -errno;
    if (bytes > LONG_MAX) return -EOVERFLOW;
    return (long)bytes;
#else
    (void)fd;
    return -ENOTSUP;
#endif
}

long paxpart_sector(long fd) {
#if defined(__linux__)
    int bytes = 0;
    if (ioctl((int)fd, BLKSSZGET, &bytes) < 0) return -errno;
    return bytes;
#else
    (void)fd;
    return -ENOTSUP;
#endif
}
