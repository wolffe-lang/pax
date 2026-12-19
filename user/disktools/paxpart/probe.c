/* Descriptor membrane for the reader. No write, exclusive open or rescan. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <unistd.h>
#if defined(__linux__)
#include <linux/fs.h>
#include <sys/ioctl.h>
#endif

static char path[4096];

void paxpart_path_byte(long at, long value) {
    path[at] = (char)value;
}

long paxpart_open(long image_draft) {
    int flags = O_RDONLY | O_CLOEXEC | O_NONBLOCK;
    /* Never fall back to an image open that could update the access time. */
#ifdef O_NOATIME
    if (image_draft) flags |= O_NOATIME;
#else
    if (image_draft) return -ENOTSUP;
#endif
    int fd = open(path, flags);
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
