/* A plain ext2 directory whose block cannot be read (tests/mpx6-ext2.d/lookup.py): what lookups and creates in it
   answer. /m/d holds f1; with the fault, every read of d's directory block fails (QEMU blkdebug). Each operation
   prints `LOOKUP <op> rc=<n> errno=<e>`, then `LOOKUP DONE`; the host reads the image afterwards (e2fsck, d's
   entries). Linux ABI calls only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static void say(const char *op, long rc, int err) {
    printf("\nLOOKUP %s rc=%ld errno=%d\n", op, rc, err);
    fflush(stdout);
}

int main(void) {
    struct stat st;
    long r;
    errno = 0;
    r = stat("/m/d/f1", &st);
    say("stat", r, r ? errno : 0);
    errno = 0;
    r = open("/m/d/f1", O_RDONLY);
    say("open", r < 0 ? -1 : 0, r < 0 ? errno : 0);
    if (r >= 0) close((int)r);
    errno = 0;
    r = open("/m/d/f1", O_CREAT | O_EXCL | O_WRONLY, 0644);
    say("crexcl", r < 0 ? -1 : 0, r < 0 ? errno : 0);
    if (r >= 0) {
        if (write((int)r, "dup", 3) != 3) say("crexcl-write", -1, errno);
        close((int)r);
    }
    errno = 0;
    r = mkdir("/m/d/f1", 0755);
    say("mkdir", r, r ? errno : 0);
    errno = 0;
    r = open("/m/d/new", O_CREAT | O_EXCL | O_WRONLY, 0644);
    say("new", r < 0 ? -1 : 0, r < 0 ? errno : 0);
    if (r >= 0) close((int)r);
    sync();
    printf("\nLOOKUP DONE\n");
    fflush(stdout);
    return 0;
}
