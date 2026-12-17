/* pax#901's probe (tests/mpx6-journal.d/j901.py): Linux ABI calls only, run as init; each boot owns its disks.
   /case holds `key=value` words: the layout (which volumes, on which devices), one action that meets the row's
   device fault, then a check of each volume named by `check`, in that order. What it saw goes out as
   `JF <name> rc=<r> errno=<e>` and `JF <name>=<n>` lines, then `JF DONE`; j901.py judges them and the images. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/sysmacros.h>
#include <unistd.h>

#define BLOCK 4096

static char words[1024];

static void result(const char *name, long value) {
    int error = value < 0 ? errno : 0;
    printf("JF %s rc=%ld errno=%d\n", name, value, error);
    fflush(stdout);
}
static void fact(const char *name, long value) {
    printf("JF %s=%ld\n", name, value);
    fflush(stdout);
}
static void done(void) {
    puts("JF DONE");
    fflush(stdout);
    for (;;) pause(); /* The runner cuts power: no guest process ends the boot. */
}
/* The value of word `key=` in /case (a copy of its own), or `fallback`. */
static const char *param(const char *key, const char *fallback) {
    size_t len = strlen(key);
    for (const char *p = words; *p; ) {
        while (*p == ' ' || *p == '\n') p++;
        const char *end = p;
        while (*end && *end != ' ' && *end != '\n') end++;
        if ((size_t)(end - p) > len && !strncmp(p, key, len) && p[len] == '=') {
            return strndup(p + len + 1, (size_t)(end - p) - len - 1);
        }
        p = end;
    }
    return fallback;
}
static long number(const char *key, long fallback) {
    const char *v = param(key, NULL);
    return v ? strtol(v, NULL, 0) : fallback;
}
/* The bytes j901.py expects of each file the probe writes: byte i of a file tagged `t`. */
static unsigned char pattern(int t, long i) {
    return (unsigned char)((i * 13 + t * 7 + 3) & 255);
}
static void fill(char *b, int t, long n) {
    for (long i = 0; i < n; ++i) b[i] = (char)pattern(t, i);
}

/* A volume: its tag (a, b, c), mount point, device and type, from the layout. */
struct volume { char tag; const char *dir, *dev, *type; int mounted; };
static struct volume vols[3];
static int nvols;

static struct volume *vol(char tag) {
    for (int i = 0; i < nvols; ++i) if (vols[i].tag == tag) return &vols[i];
    return NULL;
}
static void add(char tag, const char *dir, const char *dev, const char *type) {
    vols[nvols].tag = tag; vols[nvols].dir = dir; vols[nvols].dev = dev; vols[nvols].type = type;
    vols[nvols].mounted = 0;
    nvols++;
}
static void path(char *out, size_t size, const struct volume *v, const char *name) {
    snprintf(out, size, "%s/%s", v->dir, name);
}
static void named(char *out, size_t size, const char *what, char tag) {
    snprintf(out, size, "%c-%s", tag, what);
}

/* paxage's X2 proof, as fail-closed.c has it: the volume's device listed in /proc/fs/jbd2 as NAME-*. */
static void x2(const char *tag, const char *dir) {
    struct statfs sf;
    struct stat st;
    if (statfs(dir, &sf) < 0 || stat(dir, &st) < 0) { printf("JP %s x2 refused stat errno=%d\n", tag, errno); fflush(stdout); return; }
    if ((unsigned long)sf.f_type != 0xEF53) { printf("JP %s x2 refused type=%lx\n", tag, (unsigned long)sf.f_type); fflush(stdout); return; }
    char sys[64], link[256], name[256] = "";
    snprintf(sys, sizeof(sys), "/sys/dev/block/%u:%u", major(st.st_dev), minor(st.st_dev));
    ssize_t n = readlink(sys, link, sizeof(link) - 1);
    if (n > 0) {
        link[n] = 0;
        const char *b = strrchr(link, '/');
        snprintf(name, sizeof(name), "%s", b ? b + 1 : link);
    }
    if (!name[0]) { printf("JP %s x2 refused unproven\n", tag); fflush(stdout); return; }
    DIR *d = opendir("/proc/fs/jbd2");
    struct dirent *e;
    size_t len = strlen(name);
    while (d && (e = readdir(d))) {
        if (!strncmp(e->d_name, name, len) && e->d_name[len] == '-') {
            printf("JP %s x2 journalled %s\n", tag, e->d_name);
            closedir(d);
            fflush(stdout);
            return;
        }
    }
    if (d) closedir(d);
    printf("JP %s x2 refused no-journal %s\n", tag, name);
    fflush(stdout);
}

static void mount_one(struct volume *v) {
    char name[32];
    named(name, sizeof(name), "mount", v->tag);
    mkdir(v->dir, 0755);
    int r = mount(v->dev, v->dir, v->type, 0, NULL);
    result(name, r);
    v->mounted = r == 0;
    if (v->mounted) {
        named(name, sizeof(name), "mounted", v->tag);
        x2(name, v->dir);
    }
}

/* `n` bytes of file `name` on `v` from `off`, compared with `t`'s pattern from 0 (`t` 0: every byte 'A',
   mke2fs's seed): the bytes read (or -1, why) and whether each was right. */
static void readback(struct volume *v, const char *name, char t, long expect) {
    char p[300], label[64];
    path(p, sizeof(p), v, name);
    snprintf(label, sizeof(label), "%c-readback-%s", v->tag, name);
    int fd = open(p, O_RDONLY);
    if (fd < 0) { result(label, fd); return; }
    char *buf = malloc((size_t)expect + 1);
    long got = 0;
    int good = buf != NULL;
    while (buf && got <= expect) {
        ssize_t r = read(fd, buf + got, (size_t)(expect + 1 - got));
        if (r < 0) { got = -1; break; }
        if (r == 0) break;
        got += r;
    }
    result(label, got);
    for (long i = 0; good && i < got && i < expect; ++i)
        if ((unsigned char)buf[i] != (t ? pattern(t, i) : 'A')) good = 0;
    snprintf(label, sizeof(label), "%c-readback-%s-good", v->tag, name);
    fact(label, good && got == expect);
    free(buf);
    close(fd);
}

/* The verdict's evidence for volume `v`: a new file made O_EXCL, a full block written, fsync'd; two syncs of the
   volume (fsync on its root, kernel/files' syncfs path); the jbd2 proof; the unmount; when that fails, whether the
   device is still claimed (an O_EXCL open of its node). j901.py reads `kept` or `aborted` from these. */
static void check(struct volume *v) {
    char name[32], p[300], data[BLOCK];
    if (!v->mounted) {
        named(name, sizeof(name), "unmounted", v->tag);
        fact(name, 1);
        return;
    }
    int dir = open(v->dir, O_RDONLY | O_DIRECTORY);
    named(name, sizeof(name), "dir", v->tag);
    result(name, dir);
    char file[16];
    snprintf(file, sizeof(file), "new-%c", v->tag);
    path(p, sizeof(p), v, file);
    int fd = open(p, O_CREAT | O_WRONLY | O_EXCL, 0600);
    named(name, sizeof(name), "open", v->tag);
    result(name, fd);
    if (fd >= 0) {
        fill(data, v->tag, BLOCK);
        named(name, sizeof(name), "write", v->tag);
        result(name, write(fd, data, BLOCK));
        named(name, sizeof(name), "fsync", v->tag);
        result(name, fsync(fd));
        named(name, sizeof(name), "close", v->tag);
        result(name, close(fd));
    }
    named(name, sizeof(name), "sync1", v->tag);
    result(name, dir >= 0 ? fsync(dir) : -1);
    named(name, sizeof(name), "sync2", v->tag);
    result(name, dir >= 0 ? fsync(dir) : -1);
    if (dir >= 0) close(dir);
    named(name, sizeof(name), "checked", v->tag);
    x2(name, v->dir);
    named(name, sizeof(name), "unmount", v->tag);
    int u = umount(v->dir);
    result(name, u);
    if (u < 0) {
        int excl = open(v->dev, O_RDONLY | O_EXCL);
        named(name, sizeof(name), "excl", v->tag);
        result(name, excl);
        if (excl >= 0) close(excl);
    } else {
        v->mounted = 0;
    }
}

/* Volume `v`'s work left unsynced before the fault: a file `pending`, one block of its pattern. */
static void pending(struct volume *v) {
    char p[300], data[BLOCK], name[32];
    path(p, sizeof(p), v, "pending");
    int fd = open(p, O_CREAT | O_WRONLY | O_EXCL, 0600);
    named(name, sizeof(name), "pending-open", v->tag);
    result(name, fd);
    if (fd < 0) return;
    fill(data, 'p', BLOCK);
    named(name, sizeof(name), "pending-write", v->tag);
    result(name, write(fd, data, BLOCK));
    close(fd);
}

/* `bytes` read from file `name` of `v` in blocks (the cache pressure of JF-cache-EIO); its lines `<name>-open` and
   `<name>-bytes`. */
static void pressure(struct volume *v, const char *name) {
    char p[300], data[BLOCK], label[64];
    path(p, sizeof(p), v, name);
    int fd = open(p, O_RDONLY);
    snprintf(label, sizeof(label), "%s-open", name);
    result(label, fd);
    long bytes = 0;
    while (fd >= 0) {
        ssize_t n = read(fd, data, sizeof(data));
        if (n <= 0) break;
        bytes += n;
    }
    if (fd >= 0) close(fd);
    snprintf(label, sizeof(label), "%s-bytes", name);
    fact(label, bytes);
}

/* A new file of one block on `v`, written, fsync'd when `sync`: the commit a row's fault follows or meets. */
static void write_new(struct volume *v, const char *file, int t, int sync, const char *label) {
    char p[300], data[BLOCK], name[64];
    path(p, sizeof(p), v, file);
    int fd = open(p, O_CREAT | O_WRONLY | O_EXCL, 0600);
    snprintf(name, sizeof(name), "%s-open", label);
    result(name, fd);
    if (fd < 0) return;
    fill(data, t, BLOCK);
    snprintf(name, sizeof(name), "%s-write", label);
    result(name, write(fd, data, BLOCK));
    if (sync) {
        snprintf(name, sizeof(name), "%s-fsync", label);
        result(name, fsync(fd));
    }
    close(fd);
}

/* A file read from `off` with one read or pread of `len` bytes: the count, the bytes ('A', mke2fs's seed, or
   the big file's pattern 'g'), and the descriptor's position after. With retry, read again the same way. */
static void read_file(struct volume *v) {
    const char *file = param("file", "old");
    long off = number("off", 0), len = number("len", BLOCK);
    int t = !strcmp(file, "big") ? 'g' : 0;
    int pread_mode = !strcmp(param("mode", "read"), "pread");
    char p[300];
    path(p, sizeof(p), v, file);
    int fd = open(p, O_RDONLY);
    result("file-open", fd);
    if (fd < 0) return;
    char *buf = malloc((size_t)len);
    if (!buf) { result("file-buffer", -1); close(fd); return; }
    for (int round = 0; round < (number("retry", 0) ? 2 : 1); ++round) {
        if (!pread_mode) result(round ? "seek2" : "seek", lseek(fd, off, SEEK_SET));
        else result(round ? "seek2" : "seek", lseek(fd, 0, SEEK_SET));
        ssize_t n = pread_mode ? pread(fd, buf, (size_t)len, off) : read(fd, buf, (size_t)len);
        result(round ? "file-read2" : "file-read", n);
        int good = n >= 0;
        for (ssize_t i = 0; i < n; ++i)
            if ((unsigned char)buf[i] != (t ? pattern(t, off + i) : 'A')) { good = 0; break; }
        fact(round ? "file-bytes2" : "file-bytes", good);
        result(round ? "file-pos2" : "file-pos", lseek(fd, 0, SEEK_CUR));
    }
    free(buf);
    close(fd);
}

/* A raw write or read through a block device node, opened without O_EXCL beside the mounts: the bytes there
   read first, so the write (which a successful retry under the lock may make) puts back what was there. */
static void raw(int write_it) {
    const char *dev = param("rawdev", "/dev/vda");
    long off = number("rawoff", 0), len = number("rawlen", BLOCK);
    char *buf = malloc((size_t)len);
    int fd = open(dev, O_RDWR);
    result("raw-open", fd);
    if (fd < 0 || !buf) { free(buf); done(); }
    if (write_it) {
        result("raw-pre", pread(fd, buf, (size_t)len, off));
        result("raw-write", pwrite(fd, buf, (size_t)len, off));
    } else {
        result("raw-read", pread(fd, buf, (size_t)len, off));
    }
    close(fd);
    free(buf);
}

int main(void) {
    int c = open("/case", O_RDONLY);
    if (c < 0) return 2;
    ssize_t received = read(c, words, sizeof(words) - 1);
    close(c);
    if (received <= 0) return 2;
    words[received] = 0;
    printf("JF case %s\n", words);
    const char *layout = param("layout", "pair");
    if (!strcmp(layout, "pair") || !strcmp(layout, "pairc")) {
        add('a', "/a", "/dev/vda1", "ext3");
        add('b', "/b", "/dev/vda2", "ext3");
        if (!strcmp(layout, "pairc")) add('c', "/c", "/dev/vdb", param("ctype", "ext3"));
    } else if (!strcmp(layout, "whole")) {
        add('a', "/a", "/dev/vda", "ext3");
    } else if (!strcmp(layout, "ext4")) {
        add('a', "/a", "/dev/vda", "ext4");
    } else if (!strcmp(layout, "ahci")) {
        add('a', "/a", "/dev/sda", "ext3");
    } else {
        return 2;
    }
    const char *order = param("order", "abc");
    for (const char *o = order; *o; ++o) if (vol(*o)) mount_one(vol(*o));
    const char *act = param("act", "none");
    for (const char *p = param("pending", ""); *p; ++p) if (vol(*p) && vol(*p)->mounted) pending(vol(*p));
    struct volume *target = vol(param("on", "a")[0]);
    if (!target) return 2;
    if (!strcmp(act, "none")) {
        for (int i = 0; i < nvols; ++i) if (vols[i].mounted) readback(&vols[i], "old", 0, BLOCK);
    } else if (!strcmp(act, "read")) {
        read_file(target);
    } else if (!strcmp(act, "otrunc")) {
        char p[300];
        path(p, sizeof(p), target, "old");
        int fd = open(p, O_WRONLY | O_TRUNC);
        result("otrunc-open", fd);
        if (fd >= 0) close(fd);
    } else if (!strcmp(act, "lookup")) {
        char p[300];
        struct stat st;
        path(p, sizeof(p), target, "dir/f");
        result("lookup-stat", stat(p, &st));
        int fd = open(p, O_RDONLY);
        result("lookup-open", fd);
        if (fd >= 0) close(fd);
    } else if (!strcmp(act, "partial")) {
        char p[300], bytes[10];
        memset(bytes, 'x', sizeof(bytes));
        path(p, sizeof(p), target, "old");
        int fd = open(p, O_WRONLY);
        result("partial-open", fd);
        if (fd >= 0) {
            result("partial-write", pwrite(fd, bytes, sizeof(bytes), 100));
            close(fd);
        }
    } else if (!strcmp(act, "tail")) {
        char p[300];
        path(p, sizeof(p), target, "tail");
        result("tail-truncate", truncate(p, 5000));
    } else if (!strcmp(act, "twolog")) {
        write_new(target, "log1", 'L', 1, "log1");
        write_new(target, "log2", 'M', 1, "log2");
    } else if (!strcmp(act, "rawwrite")) {
        raw(1);
    } else if (!strcmp(act, "rawread")) {
        raw(0);
    } else if (!strcmp(act, "flush")) {
        write_new(target, "new0", 'n', 1, "flush");
    } else if (!strcmp(act, "evict-dirty") || !strcmp(act, "evict-home")) {
        struct volume *from = vol(param("from", "b")[0]);
        write_new(target, "new0", 'n', !strcmp(act, "evict-home"), "evict");
        if (from && from->mounted) pressure(from, "pressure");
        /* passes=2: a second pass over another file, so the cache meets the still-dirty block again before any
           step of the target's (J901-evict-wq: the queue's write goes out only when the reads stop) */
        if (from && from->mounted && number("passes", 1) > 1) pressure(from, "pressure2");
    } else if (!strcmp(act, "mount")) {
        /* The mounts above are the action (a mount that meets the fault). */
    } else if (!strcmp(act, "recover")) {
        /* A recovery boot: every volume mounted (its journal replayed), its files read back. */
        for (const char *p = param("files", ""); *p; ) {
            char tag = p[0], file[64];
            const char *end = strchr(p, ',');
            size_t n = end ? (size_t)(end - p) : strlen(p);
            if (n >= 2 && n - 2 < sizeof(file)) {
                memcpy(file, p + 2, n - 2);
                file[n - 2] = 0;
                long size = !strcmp(file, "big") ? number("bigsize", 0) : BLOCK;
                int t = !strcmp(file, "big") ? 'g' : !strcmp(file, "pending") ? 'p'
                    : !strncmp(file, "new-", 4) ? file[4] : 0;
                if (vol(tag) && vol(tag)->mounted) readback(vol(tag), file, (char)t, size);
            }
            p += n;
            if (*p == ',') p++;
        }
    } else {
        result("unknown-action", -1);
        done();
    }
    for (const char *p = param("check", ""); *p; ++p) if (vol(*p)) check(vol(*p));
    /* A recovery boot's end: each volume named let go, nothing written by the probe. */
    for (const char *p = param("unmount", ""); *p; ++p) {
        struct volume *v = vol(*p);
        char name[32];
        if (!v || !v->mounted) continue;
        named(name, sizeof(name), "unmount", v->tag);
        result(name, umount(v->dir));
    }
    done();
    return 0;
}
