/* Disposable fixture only: two fixed scratch sectors on an inherited fd. */
#define _GNU_SOURCE 1
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

#define CUSTODY_FD 9
#define SECTOR 512
#define TAG_AT ((off_t)196608)
#define FIRST_AT (TAG_AT + SECTOR)
#define LAST_AT (TAG_AT + 2 * SECTOR)
#define FIXTURE_BYTES 268435456ULL
#define PAX_BLKGETSIZE64 2148012658UL
#define PAX_BLKSSZGET 4712UL

static const char fixture_tag[] = "PAX-TEST-LAST-WRITE-CUSTODY-20261223";

static int matches(off_t at, const unsigned char *want)
{
    unsigned char got[SECTOR];
    return pread(CUSTODY_FD, got, sizeof got, at) == sizeof got && !memcmp(got, want, sizeof got);
}

static int fixture_ok(void)
{
    struct stat info;
    unsigned long long bytes = 0;
    int sector = 0;
    unsigned char tag[SECTOR];
    const int flags = fcntl(CUSTODY_FD, F_GETFL);
    memset(tag, 0x6d, sizeof tag);
    memcpy(tag, fixture_tag, sizeof(fixture_tag) - 1);
    return flags >= 0 && (flags & O_ACCMODE) == O_RDWR && !fstat(CUSTODY_FD, &info) && S_ISBLK(info.st_mode)
        && !ioctl(CUSTODY_FD, PAX_BLKGETSIZE64, &bytes) && bytes == FIXTURE_BYTES
        && !ioctl(CUSTODY_FD, PAX_BLKSSZGET, &sector) && sector == SECTOR && matches(TAG_AT, tag);
}

int main(int argc, char **argv)
{
    if (argc != 2 || (strcmp(argv[1], "first") && strcmp(argv[1], "last"))) return 2;
    if (!fixture_ok()) { fputs("LAST-WRITE fixture guard refused descriptor\n", stderr); return 2; }
    const int last = !strcmp(argv[1], "last");
    const off_t at = last ? LAST_AT : FIRST_AT;
    unsigned char sector[SECTOR] = {0};
    if (!matches(at, sector)) { fputs("LAST-WRITE target window not pristine\n", stderr); return 2; }
    if (last) {
        memset(sector, 0xa1, sizeof sector);
        if (!matches(FIRST_AT, sector)) { fputs("LAST-WRITE first checkpoint absent\n", stderr); return 2; }
    }
    memset(sector, last ? 0xb2 : 0xa1, sizeof sector);
    if (pwrite(CUSTODY_FD, sector, sizeof sector, at) != sizeof sector || fsync(CUSTODY_FD) || !matches(at, sector)) {
        fputs("LAST-WRITE fixture I/O did not complete\n", stderr);
        return 2;
    }
    printf("LAST-WRITE fixture %s sector durable and read back\n", argv[1]);
    return 0;
}
