/* Test-only identity witness, read from the installed ext3 root. */
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(void)
{
    const char expected[] = "confirmed-readback ext3 target-only fixture\n";
    char bytes[sizeof expected];
    int fd = open("/etc/readback-root-id", O_RDONLY);
    if (fd < 0) return 2;
    ssize_t got = read(fd, bytes, sizeof bytes);
    if (close(fd) || got != (ssize_t)(sizeof expected - 1) ||
            memcmp(bytes, expected, sizeof expected - 1) != 0) return 2;
    puts("READBACK TARGET-ONLY ROOT WITNESS");
    return fflush(stdout) ? 2 : 0;
}
