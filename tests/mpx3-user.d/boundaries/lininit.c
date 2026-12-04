/* lininit.c — the init of a Linux booted as a black box, to record the answers the boundary witnesses and sid's
 * traced cases get there (tests/mpx3-user.d/boundaries/record-linux.sh). As pid 1: /proc and a devtmpfs mounted,
 * the console as descriptors 0, 1 and 2, the loopback up, /t made (sid's directory); then each line of
 * /etc/pax-run, the run list PAX's console kernel reads, run in turn as a child (its words split at single spaces,
 * no environment), and the machine powered off. Lines:
 *   linux: release <the kernel's release>
 *   linux: run <the line> status <its wait status>
 *   linux: done
 *
 * Written from init(1)'s place in boot(7), mount(2), netdevice(7) (SIOCGIFFLAGS, SIOCSIFFLAGS), uname(2), wait4(2)
 * and reboot(2); no kernel's or C library's source. */
#include "common.h"

struct ifreq_ { char name[16]; short flags; char pad[22]; };

static void run(char *line)
{
    char *argv[17];
    int n = 0;
    for (char *p = line; *p && n < 16;) {
        argv[n++] = p;
        while (*p && *p != ' ') p++;
        if (*p) *p++ = 0;
    }
    argv[n] = 0;
    if (n == 0) return;
    char *envp[] = { 0 };
    i64 c = sys(SYS_FORK, 0, 0, 0);
    require(c >= 0);
    if (c == 0) {
        sys(SYS_EXECVE, (i64)argv[0], (i64)argv, (i64)envp);
        finish(98);
    }
    int status = reap(c);
    out("linux: run ");
    for (int i = 0; i < n; i++) { if (i) out(" "); out(argv[i]); }
    out(" status ");
    dec(status);
    out("\n");
}

void wit_main(i64 *sp)
{
    (void)sp;
    sys(SYS_MKDIR, (i64)"/proc", 0755, 0);
    sys(SYS_MKDIR, (i64)"/dev", 0755, 0);
    sys6(SYS_MOUNT, (i64)"proc", (i64)"/proc", (i64)"proc", 0, 0, 0);
    sys6(SYS_MOUNT, (i64)"devtmpfs", (i64)"/dev", (i64)"devtmpfs", 0, 0, 0);
    i64 c = sys(SYS_OPEN, (i64)"/dev/console", 2, 0);
    if (c >= 0) { sys(SYS_DUP2, c, 0, 0); sys(SYS_DUP2, c, 1, 0); sys(SYS_DUP2, c, 2, 0); }
    sys(SYS_MKDIR, (i64)"/t", 0777, 0);
    i64 s = sys(SYS_SOCKET, 2, 2, 0);
    if (s >= 0) {
        struct ifreq_ ifr = { "lo", 0, { 0 } };
        if (sys(SYS_IOCTL, s, 0x8913, (i64)&ifr) == 0) {
            ifr.flags |= 1;
            sys(SYS_IOCTL, s, 0x8914, (i64)&ifr);
        }
        sys(SYS_CLOSE, s, 0, 0);
    }
    char u[6 * 65];
    out("\nlinux: release "); /* a line of its own after the firmware's last words */
    out(sys(SYS_UNAME, (i64)u, 0, 0) == 0 ? u + 2 * 65 : "?"); /* utsname: sysname, nodename, release, ... */
    out("\n");
    static char list[4096];
    i64 f = sys(SYS_OPEN, (i64)"/etc/pax-run", 0, 0);
    i64 n = f >= 0 ? sys(SYS_READ, f, (i64)list, sizeof list - 1) : 0;
    if (n < 0) n = 0;
    list[n] = 0;
    for (char *p = list; *p;) {
        char *e = p;
        while (*e && *e != '\n') e++;
        int more = *e != 0;
        *e = 0;
        if (*p && *p != '#') run(p);
        p = more ? e + 1 : e;
    }
    out("linux: done\n");
    sys6(SYS_REBOOT, 0xfee1deadL, 672274793L, 0x4321fedcL, 0, 0, 0);
    finish(0);
}
