/* An initramfs program for the disk-free boot. No host libc is linked. */
typedef long word;
typedef unsigned char byte;

static word call(word n, word a, word b, word c, word d) {
    word r;
    register word r10 __asm__("r10") = d;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10)
                     : "rcx", "r11", "memory");
    return r;
}
static word len(const char *s) {
    word n = 0;
    while (s[n]) ++n;
    return n;
}
static void out(const char *s) { call(1, 1, (word)s, len(s), 0); }
static void row(int pass, const char *name) {
    out(pass ? "NB-OK " : "NB-BAD ");
    out(name);
    out("\n");
}
static word open(const char *name, word mode) { return call(2, (word)name, mode, 0, 0); }
static void close(word fd) { if (fd >= 0) call(3, fd, 0, 0, 0); }
static int absent(const char *path) {
    word fd = open(path, 0);
    close(fd);
    return fd == -2; /* ENOENT */
}
static int has(const char *s, const char *prefix) {
    for (; *s; ++s) {
        const char *p = prefix, *a = s;
        while (*p && *p == *a) { ++p; ++a; }
        if (!*p) return 1;
    }
    return 0;
}
static int starts(const char *s, const char *prefix) {
    while (*prefix) if (*s++ != *prefix++) return 0;
    return 1;
}
static char text[8192];
static int read_text(const char *path) {
    word fd = open(path, 0);
    if (fd < 0) return 0;
    word n = call(0, fd, (word)text, sizeof text - 1, 0);
    close(fd);
    if (n <= 0) return 0;
    text[n] = 0;
    return 1;
}
static byte sector[512];
static int write_attempt(const char *path, const char *kind) {
    word fd = open(path, 2); /* No O_CREAT: this must not be refused merely because /dev is fixed. */
    row(fd == -2, kind);
    if (fd < 0) return 0;
    for (word i = 0; i < (word)sizeof sector; ++i) sector[i] = 0x5a;
    int wrote = call(18, fd, (word)sector, sizeof sector, 512) == sizeof sector
             && call(74, fd, 0, 0, 0) == 0;
    close(fd);
    return wrote;
}
static int usb(const char *whole, const char *logpart) {
    word fd = open(whole, 0);
    if (fd < 0) return 0;
    int good = call(16, fd, 0x125f, 0, 0) == 0; /* BLKRRPART only on the USB disk. */
    close(fd);
    fd = open(logpart, 2);
    if (fd < 0) return 0;
    good = good && call(17, fd, (word)sector, sizeof sector, 0) == sizeof sector && sector[0] == 0x72;
    for (word i = 0; i < (word)sizeof sector; ++i) sector[i] = 0xa6;
    good = good && call(18, fd, (word)sector, sizeof sector, 0) == sizeof sector
                && call(74, fd, 0, 0, 0) == 0;
    close(fd);
    return good;
}

/* The public DPY1 protocol in tests/mpx6-display, not a look-only probe. */
static void display(void) {
    unsigned int req[8] = {0x31595044, 1, 0, 0, 0, 0, 0, 0};
    word fd = open("/dev/display0", 2);
    word r = fd < 0 ? fd : call(1, fd, (word)req, sizeof req, 0);
    row(r == sizeof req, "display-hold");
    row(r == -19, "triage-no-display");
    req[1] = 2;
    if (r == sizeof req) row(call(1, fd, (word)req, sizeof req, 0) == sizeof req, "display-release");
    close(fd);
}

void start_c(void) {
    out("NB-INIT\n");
    row(read_text("/proc/pax-boot") && has(text, "\nnoblock 1\n"), "state-on");
    row(read_text("/proc/pax-boot") && has(text, "\nnoblock 0\n"), "state-off");
    row(read_text("/proc/mounts") && starts(text, "rootfs / rootfs ")
        && !has(text, "\n/dev/"), "ram-root");
    row(absent("/dev/vda") && absent("/sys/block/vda"), "virtio-absent");
    row(absent("/dev/nvme0n1") && absent("/sys/block/nvme0n1"), "nvme-absent");
    /* AHCI gets sda in the control. Its partition 7 and its serial, not
       just the shared sdX prefix, distinguish it from the USB medium. */
    row(absent("/dev/sda7") && absent("/sys/block/sda/sda7") && absent("/dev/sdb"), "ahci-absent");
    row(write_attempt("/dev/vda", "virtio-refuse"), "virtio-wrote");
    row(write_attempt("/dev/nvme0n1", "nvme-refuse"), "nvme-wrote");
    row(write_attempt("/dev/sda7", "ahci-refuse"), "ahci-wrote");
    int ahci = !absent("/dev/sda7");
    row(usb(ahci ? "/dev/sdb" : "/dev/sda", ahci ? "/dev/sdb2" : "/dev/sda2"), "usb-log");
    display();
    out("NB-DONE\n");
    call(169, 0xfee1dead, 672274793, 0x4321fedc, 0); /* LINUX_REBOOT_CMD_POWER_OFF */
    call(231, 0, 0, 0, 0);
}

__asm__(".globl _start\n_start:\n  andq $-16, %rsp\n  call start_c\n  hlt\n");
