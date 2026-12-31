/* The one way to the source: opened once, for reading only, a disk also exclusively. There is no write here and no
   call that could change the disk; the library has no words for O_EXCL or F_GETFL. */
#define _GNU_SOURCE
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

void paxbtrfs_path_byte(long at, long value) {
    path[at] = (char)value;
}

static long kind(const struct stat *st) {
    return S_ISREG(st->st_mode) ? 0 : S_ISBLK(st->st_mode) ? 1 : 2;
}

/* What the path names: 0 a file, 1 a block device, 2 anything else, or -errno. */
long paxbtrfs_kind(void) {
    struct stat st;
    return stat(path, &st) < 0 ? -errno : kind(&st);
}

/* A descriptor, or -errno. `want` is the kind just seen: another by now is refused. */
long paxbtrfs_open(long want) {
    struct stat st;
    int fd = open(path, O_RDONLY | O_NONBLOCK | (want == 1 ? O_EXCL : 0));
    if (fd < 0) return -errno;
    if (fstat(fd, &st) < 0 || kind(&st) != want) {
        close(fd);
        return -EINVAL;
    }
    return fd;
}

/* 1 when the kernel says this descriptor can only read. */
long paxbtrfs_only_reads(long fd) {
    int flags = fcntl((int)fd, F_GETFL);
    return flags >= 0 && (flags & O_ACCMODE) == O_RDONLY;
}

long paxbtrfs_bytes(long fd) {
    struct stat st;
    if (fstat((int)fd, &st) < 0) return -errno;
    if (S_ISREG(st.st_mode)) return (long)st.st_size;
#if defined(__linux__)
    uint64_t bytes = 0;
    if (ioctl((int)fd, BLKGETSIZE64, &bytes) < 0) return -errno;
    return bytes > LONG_MAX ? -EOVERFLOW : (long)bytes;
#else
    return -ENOTSUP;
#endif
}

void paxbtrfs_close(long fd) {
    (void)close((int)fd);
}
