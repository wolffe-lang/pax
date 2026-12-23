/* Test-only selector: a read-only, fixed-position field on a marked fixture. */
#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(void)
{
    static const char marker[] = "PAX READBACK BASELINE ONLY";
    static const char *const rows[] = {"CLEAN", "GPT", "FAT", "EXT3", "CONFIG", "BIOS", "EFI-CONTROL"};
    char seen[sizeof marker - 1];
    char selector[32];
    int fd = open("/dev/vda", O_RDONLY);
    if (fd < 0) return 2;
    ssize_t n = pread(fd, seen, sizeof seen, 196608);
    ssize_t m = pread(fd, selector, sizeof selector, 197120);
    if (close(fd) || n != (ssize_t)sizeof seen || memcmp(marker, seen, sizeof seen) ||
            m != (ssize_t)sizeof selector) return 2;
    for (unsigned i = 0; i < sizeof rows / sizeof rows[0]; ++i) {
        size_t k = strlen(rows[i]);
        if (!memcmp(selector, rows[i], k) && selector[k] == '\n' && selector[k+1] == '\0') {
#ifdef PAX_READBACK_STRICT
            const char *exe = "/bin/pax-readback-check";
#else
            const char *exe = "/bin/pax-readback-baseline-check";
#endif
            execl(exe, exe, rows[i], (char *)0);
            perror(exe);
            return 2;
        }
    }
    return 2;
}
