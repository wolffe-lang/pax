/* USB arrival, independent of the mount commands. QMP changes the media
 * only after the preceding guest receipt. No writes and no mount calls. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

static void fail(const char *message) {
    printf("ARRIVAL FAIL %s errno=%d\n", message, errno);
    exit(1);
}

static void text(const char *path, char *buf, size_t size) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) fail(path);
    size_t used = 0;
    while (used < size - 1) {
        ssize_t n = read(fd, buf + used, size - used - 1);
        if (n < 0) fail(path);
        if (!n) break;
        used += n;
    }
    if (used == size - 1) fail("truncated");
    buf[used] = 0;
    close(fd);
}

/* Every visible device, in order, including its numbers and lengths. */
static void table(const char *letters) {
    char buf[4096], name[64];
    text("/proc/partitions", buf, sizeof buf);
    char *line = strtok(buf, "\n");
    if (!line || strcmp(line, "major minor  #blocks  name")) fail("partitions header");
    for (const char *p = letters; *p; p++) {
        for (int part = 0; part <= 1; part++) {
            unsigned ma, mi, blocks;
            char want[8];
            snprintf(want, sizeof want, "sd%c%s", *p, part ? "1" : "");
            line = strtok(NULL, "\n");
            if (!line || sscanf(line, "%u %u %u %63s", &ma, &mi, &blocks, name) != 4 || strcmp(name, want) ||
                ma != 8 || mi != (unsigned)(16 * (*p - 'a') + part) || blocks != (part ? 2048U : 4096U))
                fail("partition table");
        }
    }
    if (strtok(NULL, "\n")) fail("extra disk");
    text("/proc/self/mounts", buf, sizeof buf);
    if (strstr(buf, "/dev/sd")) fail("automatic mount");
}

static void absent(const char *path) {
    struct stat st;
    if (!stat(path, &st) || errno != ENOENT) fail(path);
}

static void wait_for(const char *path, int present) {
    struct stat st;
    for (int n = 0; n < 400; n++) {
        if (!stat(path, &st)) {
            if (present) return;
        } else if (errno != ENOENT) fail(path);
        else if (!present) return;
        usleep(50000);
    }
    fail(present ? "no arrival" : "not removed");
}

static int disk(char letter, int value) {
    char path[64];
    struct stat st;
    snprintf(path, sizeof path, "/dev/sd%c1", letter);
    wait_for(path, 1);
    int fd = open(path, O_RDONLY);
    if (fd < 0 || fstat(fd, &st) || !S_ISBLK(st.st_mode) || major(st.st_rdev) != 8 ||
        minor(st.st_rdev) != (unsigned)(16 * (letter - 'a') + 1)) fail(path);
    unsigned char b[512];
    if (pread(fd, b, sizeof b, 0) != sizeof b || b[0] != value) fail("partition marker");
    snprintf(path, sizeof path, "/dev/sd%c", letter);
    if (stat(path, &st) || !S_ISBLK(st.st_mode) || major(st.st_rdev) != 8 ||
        minor(st.st_rdev) != (unsigned)(16 * (letter - 'a'))) fail(path);
    snprintf(path, sizeof path, "/sys/block/sd%c", letter);
    if (stat(path, &st) || !S_ISDIR(st.st_mode)) fail(path);
    return fd;
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc != 2) fail("mode");
    if (!strcmp(argv[1], "boot")) {
        close(disk('a', 'A'));
        table("a");
        puts("ARRIVAL boot ok");
        return 0;
    }
    table("");
    absent("/dev/sda");
    puts("ARRIVAL zero");
    if (!strcmp(argv[1], "late")) {
        int old = disk('a', 'A');
        table("a");
        puts("ARRIVAL sda ok");
        wait_for("/dev/sda1", 0);
        table("");
        absent("/dev/sda");
        absent("/sys/block/sda");
        puts("ARRIVAL old gone");
        close(disk('b', 'B'));
        table("b");
        char data[512];
        errno = 0;
        if (pread(old, data, sizeof data, 8192) != -1 || (errno != EIO && errno != ENXIO)) fail("old descriptor");
        close(old);
        puts("ARRIVAL sdb ok");
    } else if (!strcmp(argv[1], "limit")) {
        /* A fault on the first disk's table scan consumes a slot but no
         * name is visible. The next three partitions must all be usable. */
        close(disk('b', 'B'));
        absent("/dev/sda");
        absent("/dev/sda1");
        table("b");
        puts("ARRIVAL second ok");
        close(disk('c', 'C'));
        table("bc");
        puts("ARRIVAL third ok");
        close(disk('d', 'D'));
        table("bcd");
        puts("ARRIVAL fourth ok");
        /* Wait for the host's receipt of the fifth device's refusal. */
        char line[8];
        if (!fgets(line, sizeof line, stdin) || line[0] != 'y') fail("host acknowledgement");
        table("bcd");
        absent("/dev/sde");
        close(disk('d', 'D'));
        puts("ARRIVAL cap ok");
    } else fail("unknown mode");
    return 0;
}
