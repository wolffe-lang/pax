/* plain-calls: the ordinary calls that change names and sizes, with no power cut, in small, odd and full directories.
 * tests/mpx6-ext2.d/plain-calls.py runs it in PAX and in Linux on the same volumes and judges what it prints.
 *
 *   plain-calls FS
 *
 * It mounts /dev/vda on /mnt as FS and works in a new directory, in /d (made by Linux, its one block full) and /e (made by
 * Linux, empty) where the volume has them, then shortens and removes /f (100 blocks in 100 block groups) where it has that.
 * Nothing is synced between the rounds, so the calls meet a running transaction at many fill levels. One line for each
 * call whose answer is not the wanted one, at most 40, then `PC calls=N wrong=K` and the free counts. As a machine's
 * first process it makes /dev first and turns the power off at the end. */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/wait.h>
#include <unistd.h>

static int calls, wrong, round_;
static char p[600], q[600], target[4096], buf[4096];

/* A call that answered r (below 0: errno says why) and should have answered 0 (want 0) or the errno `want`. */
static void is(const char *what, const char *where, long r, int want) {
    int e = r < 0 ? errno : 0;
    calls++;
    if (e != want && wrong++ < 40) printf("PC WRONG round %d %s %.60s errno=%d want=%d\n", round_, what, where, e, want);
}

static void holds(const char *what, const char *where, long long got, long long want) {
    calls++;
    if (got != want && wrong++ < 40) printf("PC WRONG round %d %s %.60s is %lld want %lld\n", round_, what, where, got, want);
}

static const char *at(char *out, const char *dir, const char *stem, int k, int len) {
    int n = snprintf(out, 600, "%s/%s%d", dir, stem, k), base = (int)strlen(dir) + 1;
    while (n < base + len) out[n++] = 'x';
    out[n] = 0;
    return out;
}

static long make(const char *path, long bytes) {
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0644);
    if (fd < 0) return -1;
    while (bytes > 0) {
        ssize_t r = write(fd, buf, bytes < 4096 ? (size_t)bytes : 4096);
        if (r <= 0) { close(fd); return -1; }
        bytes -= r;
    }
    return close(fd);
}

static long long size(const char *path) {
    struct stat st;
    return lstat(path, &st) == 0 ? st.st_size : -1;
}

static int entries(const char *dir) {
    DIR *d = opendir(dir);
    int n = 0;
    if (!d) return -1;
    for (struct dirent *e; (e = readdir(d));) n += strcmp(e->d_name, ".") && strcmp(e->d_name, "..");
    closedir(d);
    return n;
}

/* `names` new names of `len` bytes in `dir`, by every call that makes one, then all of them gone again. */
static void names(const char *dir, int count, int len) {
    static const int links[] = {1, 59, 60, 61, 200, 1024, 4095};
    int before = entries(dir), k;
    is("stat", dir, before < 0 ? -1 : 0, 0);
    for (k = 0; k < count; k++) {
        at(p, dir, "a", k, len);
        switch (k % 5) {
        case 0: is("create", p, make(p, 0), 0); is("create-again", p, make(p, 0), EEXIST); break;
        case 1: is("mkdir", p, mkdir(p, 0755), 0); is("mkdir-again", p, mkdir(p, 0755), EEXIST); break;
        case 2: {
            int n = links[k / 5 % 7];
            target[n] = 0;
            is("symlink", p, symlink(target, p), 0);
            holds("symlink-target", p, readlink(p, q, sizeof q), n < (int)sizeof q ? n : (int)sizeof q);
            target[n] = 't';
            break;
        }
        case 3: is("link", p, link(at(q, dir, "a", k - 3, len), p), 0); break;
        case 4:
            is("create-elsewhere", "/mnt/moving", make("/mnt/moving", 100), 0);
            is("rename-in", p, rename("/mnt/moving", p), 0);
            holds("size", p, size(p), 100);
        }
    }
    holds("entries", dir, entries(dir), before + count);
    for (k = 0; k + 4 < count; k += 5) {
        is("rename-longer", dir, rename(at(p, dir, "a", k, len), at(q, dir, "b", k, len + 40)), 0);
        is("rename-back", dir, rename(q, p), 0);
        is("rename-over", dir, rename(at(p, dir, "a", k + 4, len), at(q, dir, "a", k, len)), 0);
        is("rmdir-of-file", dir, rmdir(at(p, dir, "a", k + 3, len)), ENOTDIR);
        is("unlink", dir, unlink(at(p, dir, "a", k, len)), 0);
        is("unlink-again", dir, unlink(p), ENOENT);
        is("inner", dir, make(at(q, at(p, dir, "a", k + 1, len), "in", 0, 3), 1), 0);
        is("rmdir-full", dir, rmdir(p), ENOTEMPTY);
        is("unlink-inner", dir, unlink(q), 0);
        is("rmdir", dir, rmdir(p), 0);
        is("unlink-symlink", dir, unlink(at(p, dir, "a", k + 2, len)), 0);
        is("unlink-link", dir, unlink(at(p, dir, "a", k + 3, len)), 0);
    }
    for (k = count / 5 * 5; k < count; k++) if (unlink(at(p, dir, "a", k, len)) != 0) is("rest", dir, rmdir(p), 0);
    holds("entries-after", dir, entries(dir), before);
}

/* A file of `from` bytes cut or grown to every odd length, its size and first byte read back. */
static void sizes(const char *dir, long from) {
    static const long to[] = {1 << 20, 65537, 65536, 5000, 4097, 4096, 4095, 1, 0, 9000, 0};
    at(p, dir, "s", (int)(from % 1000), 4);
    is("make", p, make(p, from), 0);
    for (unsigned k = 0; k < sizeof to / sizeof *to; k++) {
        char c = 1;
        is("truncate", p, truncate(p, to[k]), 0);
        holds("size", p, size(p), to[k]);
        int fd = open(p, O_RDWR);
        is("open", p, fd, 0);
        if (to[k]) holds("read", p, pread(fd, &c, 1, to[k] - 1), 1);
        is("write-end", p, pwrite(fd, "e", 1, to[k]), 0);
        is("ftruncate", p, ftruncate(fd, to[k]), 0);
        close(fd);
    }
    is("append", p, truncate(p, 0) || unlink(p) || make(p, from) ? -1 : 0, 0);
    int fd = open(p, O_WRONLY | O_TRUNC);
    is("open-trunc", p, fd, 0);
    close(fd);
    holds("size", p, size(p), 0);
    is("unlink", p, unlink(p), 0);
}

static void battery(void) {
    static const int counts[] = {5, 13, 40, 75}, lens[] = {4, 17, 63, 200};
    is("mkdir", "/mnt/work", mkdir("/mnt/work", 0755), 0);
    for (round_ = 0; round_ < 16; round_++) {
        names("/mnt/work", counts[round_ % 4], lens[round_ / 4]);
        if (size("/mnt/d") >= 0) names("/mnt/d", counts[round_ % 4], lens[round_ / 4]);
        if (size("/mnt/e") >= 0) names("/mnt/e", counts[round_ % 4], lens[round_ / 4]);
        sizes("/mnt/work", (long)round_ * 7001);
    }
    is("rmdir", "/mnt/work", rmdir("/mnt/work"), 0);
    if (size("/mnt/e") >= 0) is("rmdir", "/mnt/e", rmdir("/mnt/e"), 0);
    if (size("/mnt/f") >= 0) {
        is("truncate-wide", "/mnt/f", truncate("/mnt/f", 60 * 4096 + 5), 0);
        holds("size", "/mnt/f", size("/mnt/f"), 60 * 4096 + 5);
        is("truncate-wide", "/mnt/f", truncate("/mnt/f", 5000), 0);
        is("truncate-wide", "/mnt/f", truncate("/mnt/f", 0), 0);
        is("unlink-wide", "/mnt/f", unlink("/mnt/f"), 0);
    }
}

/* Whether `src` is on `dst` already: PAX mounts it from its fstab, as an installed system does, and so writes back. */
static int there(const char *src, const char *dst) {
    static char all[8192];
    char want[1100];
    int fd = open("/proc/self/mounts", O_RDONLY);
    ssize_t n = fd < 0 ? 0 : read(fd, all, sizeof all - 1);
    if (fd >= 0) close(fd);
    all[n > 0 ? n : 0] = 0;
    snprintf(want, sizeof want, "%s %s ", src, dst);
    return strstr(all, want) != NULL;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    setvbuf(stdout, NULL, _IONBF, 0);
    int first = getpid() == 1;
    if (first) mount("dev", "/dev", "devtmpfs", 0, "");
    if (first && open("/dev/console", O_RDWR) >= 0) { dup2(3, 1); dup2(3, 2); }
    memset(target, 't', sizeof target);
    memset(buf, 'b', sizeof buf);
    struct statfs s;
    if (!there("/dev/vda", "/mnt") && mount("/dev/vda", "/mnt", argv[1], 0, "") != 0) {
        printf("PC mount-failed errno=%d\nPC end\n", errno);
    } else {
        battery();
        sync();
        is("statfs", "/mnt", statfs("/mnt", &s), 0);
        printf("PC calls=%d wrong=%d\nPC free blocks=%lld inodes=%lld\n", calls, wrong, (long long)s.f_bfree, (long long)s.f_ffree);
        printf("PC umount errno=%d\nPC end\n", umount("/mnt") ? errno : 0);
    }
    if (first) reboot(RB_POWER_OFF);
    return 0;
}
