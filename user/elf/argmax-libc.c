/* argmax-libc -- what a C library reports as ARG_MAX, beside the stack limit it derives it from (tests/mpx3-args,
 * pax#718). Built static with the host's C library (tools/mkargprobe): its sysconf(3) and getrlimit(2), the same
 * binary on PAX and on Linux. Sets the soft stack limit to BYTES first when it differs (BYTES 1048576 by default;
 * `keep` leaves it); a refused set is printed, never fatal.
 *
 *   argmax-libc [BYTES|keep]
 *
 * One line: `ARGS sysconf stack_soft=S stack_hard=H set=X now=N arg_max=A`.
 * Written from the man pages of sysconf(3) and getrlimit(2). No C library's or kernel's source. */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <unistd.h>

int main(int argc, char **argv) {
    struct rlimit r, now;
    int keep = argc > 1 && strcmp(argv[1], "keep") == 0;
    unsigned long want = argc > 1 && !keep ? strtoul(argv[1], 0, 10) : 1048576UL;
    long set = 0;
    if (getrlimit(RLIMIT_STACK, &r) != 0) { printf("ARGS sysconf read=-%d\n", errno); return 1; }
    if (!keep && r.rlim_cur != want) {
        struct rlimit n = r;
        n.rlim_cur = want;
        set = setrlimit(RLIMIT_STACK, &n) == 0 ? 1 : -errno;
    }
    getrlimit(RLIMIT_STACK, &now);
    printf("ARGS sysconf stack_soft=%llu stack_hard=%llu set=%ld now=%llu arg_max=%ld\n",
           (unsigned long long)r.rlim_cur, (unsigned long long)r.rlim_max, set, (unsigned long long)now.rlim_cur,
           sysconf(_SC_ARG_MAX));
    return 0;
}
