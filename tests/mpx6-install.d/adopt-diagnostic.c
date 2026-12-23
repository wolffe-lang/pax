/* Disposable guest only. Target opens are never followed by a write. */
#define _GNU_SOURCE 1
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

#define TARGET "/dev/vda"
#define PARTITION "/dev/vda1"
#define PASS_FD 9
#define GO_FD 7
#define ACK_FD 8
#define BASE (O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
#define PAX_BLKGETDISKSEQ 2148012672UL
#define PAX_MOUNT 165
#define PAX_UMOUNT2 166

static int flags_for(const char *mode)
{
    if (!strcmp(mode, "ro-x")) return BASE | O_RDONLY | O_EXCL;
    if (!strcmp(mode, "rw-x")) return BASE | O_RDWR | O_EXCL;
    if (!strcmp(mode, "ro-n")) return BASE | O_RDONLY;
    if (!strcmp(mode, "rw-n")) return BASE | O_RDWR;
    return -1;
}

static int initial(const char *state, const char *mode, int flags, char *flag_text)
{
    int fd = open(TARGET, flags), e = fd < 0 ? errno : 0;
    printf("OPEN state=%s mode=%s origin=inherited flags=%d raw=%d ret=%d errno=%d\n",
           state, mode, flags, fd < 0 ? -e : fd, fd, e);
    if (fd < 0) {
        printf("ADOPT state=%s mode=%s origin=inherited flags=%d raw=-1 fdflags=-1 result=skipped handle=-1 postflags=-1\n",
               state, mode, flags);
        return 0;
    }
    if (fflush(stdout)) { close(fd); return 2; }
    if (fd == PASS_FD) {
        int copy = fcntl(fd, F_DUPFD_CLOEXEC, PASS_FD + 1);
        if (copy < 0 || close(fd)) return 2;
        fd = copy;
    }
    if (dup2(fd, PASS_FD) != PASS_FD || close(fd)) { perror("inherit map"); return 2; }
    /* Only the fixture creates this inherited descriptor. No change to
       descriptor flags on an installer-owned handle. */
    char *args[] = {"/bin/pax-adopt-diagnostic", "inherited", (char *)state, (char *)mode, flag_text, NULL};
    execv(args[0], args);
    perror("exec inherited fixture");
    return 2;
}

static int grandchild(const char *state, const char *mode, int flags)
{
    struct stat st;
    unsigned long long generation = 0;
    int fdflags = fcntl(PASS_FD, F_GETFD);
    if (fdflags != 0 || fstat(PASS_FD, &st) || !S_ISBLK(st.st_mode) ||
            ioctl(PASS_FD, PAX_BLKGETDISKSEQ, &generation) || !generation) return 2;
    off_t before = lseek(PASS_FD, 0, SEEK_CUR);
    if (before != 4096 || lseek(PASS_FD, 8192, SEEK_SET) != 8192) return 2;
    if (write(ACK_FD, "A", 1) != 1 || close(ACK_FD)) return 2;
    char go;
    if (read(GO_FD, &go, 1) != 1 || go != 'G' || close(GO_FD)) return 2;
    /* The writer here is a synchronization pipe, not a block handle.
       The parent has now closed its own reference to the description. */
    off_t after = lseek(PASS_FD, 0, SEEK_CUR);
    int peer = open(TARGET, BASE | O_RDONLY | O_EXCL);
    int contention = peer < 0 ? errno : 0;
    if (peer >= 0 && close(peer)) return 2;
    int mounted = -1;
    if (!strcmp(state, "idle") && (flags & O_EXCL)) {
        mounted = syscall(165, PARTITION, "/mnt", "ext2", 1UL, 0L) < 0 ? errno : 0;
        if (mounted == 0 && syscall(166, "/mnt", 0L)) return 2;
    }
    printf("ALONE state=%s mode=%s fdflags=%d initial=%lld current=%lld contender_errno=%d mount_errno=%d\n",
           state, mode, fdflags, (long long)before, (long long)after, contention, mounted);
    return close(PASS_FD) ? 2 : 0;
}

int main(int argc, char **argv)
{
    if (argc != 5 || (strcmp(argv[2], "idle") && strcmp(argv[2], "mounted"))) return 2;
    int flags = flags_for(argv[3]);
    char *end;
    long given = strtol(argv[4], &end, 10);
    if (flags < 0 || *end || given != flags) return 2;
    if (!strcmp(argv[1], "open")) return initial(argv[2], argv[3], flags, argv[4]);
    if (!strcmp(argv[1], "child")) return grandchild(argv[2], argv[3], flags);
    return 2;
}
