/* heldopen DISK PROGRAM ARGS...: open DISK exclusively and for reading, then become PROGRAM with that descriptor still
   open. What PROGRAM says of DISK is then what it says of a disk somebody else is using. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc < 3) return 2;
    if (open(argv[1], O_RDONLY | O_EXCL) < 0) {
        printf("heldopen: %s errno %d\n", argv[1], errno);
        return 3;
    }
    execv(argv[2], argv + 2);
    printf("heldopen: exec errno %d\n", errno);
    return 3;
}
