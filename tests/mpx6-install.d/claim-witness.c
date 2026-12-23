/* Disposable guest only: read-only block-claim and descriptor observations. */
#define _GNU_SOURCE 1
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

#define TARGET "/dev/vda"
#define PARTITION "/dev/vda1"
#define CHILD_FD 9
#define EXCLUSIVE_FLAGS (O_RDONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC | O_EXCL)
#define PAX_BLKGETDISKSEQ 2148012672UL
#define PAX_MOUNT 165
#define PAX_UMOUNT2 166
#define PAX_READ_ONLY 1UL

static int claimant(void)
{
    int fd = open(TARGET, EXCLUSIVE_FLAGS);
    int acquired = fd >= 0;
    if (!acquired && errno != EBUSY) { perror("contender open"); return 2; }
    if (acquired && close(fd)) { perror("contender close"); return 2; }
    int mounted = syscall(PAX_MOUNT, PARTITION, "/mnt", "ext2", PAX_READ_ONLY, 0) == 0;
    if (!mounted && errno != EBUSY) { perror("contender mount"); return 2; }
    if (mounted) {
        int later = open(TARGET, EXCLUSIVE_FLAGS);
        int blocked = later < 0 && errno == EBUSY;
        if (later >= 0) close(later);
        if (syscall(PAX_UMOUNT2, "/mnt", 0L) || !blocked) {
            fputs("mounted partition did not exclude a late claim or could not be unmounted\n", stderr);
            return 2;
        }
        puts("CLAIM mounted partition blocked a later whole-disk claim");
    }
    if (acquired && mounted) { puts("CLAIM contender opened and mounted read-only"); return 1; }
    if (!acquired && !mounted) { puts("CLAIM competing exclusive open and mount blocked"); return 0; }
    fputs("contender results disagree\n", stderr);
    return 2;
}

static int held(void)
{
    struct stat st;
    unsigned long long generation = 0;
    if (fstat(CHILD_FD, &st) || !S_ISBLK(st.st_mode) ||
            ioctl(CHILD_FD, PAX_BLKGETDISKSEQ, &generation) || !generation) {
        fputs("no held block descriptor and generation\n", stderr);
        return 2;
    }
    off_t before = lseek(CHILD_FD, 0, SEEK_CUR);
    if (before != 4096) {
        printf("CLAIM mapped block descriptor has offset %lld instead of 4096\n", (long long)before);
        return before == 0 ? 3 : 2;
    }
    if (lseek(CHILD_FD, 8192, SEEK_SET) != 8192) {
        fputs("could not advance the shared offset\n", stderr);
        return 2;
    }
    if (claimant() != 0) return 2;
    puts("CLAIM inherited block descriptor advanced the open offset");
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "claimant") == 0) return claimant();
    if (argc == 2 && strcmp(argv[1], "held") == 0) return held();
    if (argc == 3 && strcmp(argv[1], "old-bound") == 0 && strcmp(argv[2], TARGET) == 0) {
        if (fcntl(CHILD_FD, F_GETFD) != -1 || errno != EBADF) return 2;
        /* Observe the argument only. Never open the named target here. */
        puts("CLAIM old GPT action supplied a pathname and no target descriptor");
        return 0;
    }
    return 2;
}
