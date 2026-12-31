/* xr-probe: the guest half of tests/mpx6-ext2's extent read rows (XR).
 *
 * It reads /etc/xr/plan, one operation a line, and prints what each one
 * observed, `XRO <op> <args> rc=<r> errno=<e> ...`, never a verdict: the
 * host (tests/mpx6-ext2.d/xr-judge.py) holds every expectation. Built
 * static with the same Ubuntu toolchain as the other probes. SHA-256 is
 * FIPS 180-4's, written from the standard.
 *
 * Operations:
 *   mount SRC DST TYPE ro|rw     mount(2)
 *   umount DST                   umount2(2)
 *   remount DST                  mount(2) with MS_REMOUNT, read-write
 *   mounts TAG                   /proc/self/mounts and mountinfo, each line
 *   file PATH                    open, then read to the end in 3000-byte
 *                                pieces: bytes and sha256 (at=open|read)
 *   read PATH OFF LEN            pread from OFF until LEN bytes or the end
 *   stat PATH                    lstat: mode, size, nlink
 *   list DIR                     every name (sorted), then the count; a
 *                                readdir error is the list's errno
 *   readlink PATH                the target
 *   mmap PATH LEN                in a child: map LEN bytes and hash them;
 *                                the parent says how the child ended
 *   tries DIR                    every mutation a read-only mount refuses
 *   pair A B                     two children, released together, each
 *                                reading one file whole (`pair-a A`,
 *                                `pair-b B`); then how both ended
 *
 * The writing operations, for the Linux guest that makes files PAX then
 * reads (block k of a file holds the byte (SEED * 7 + k) % 251 + 1):
 *   wblocks PATH N SEED          N blocks of 4096 bytes, then fsync
 *   wsparse PATH RUNS SEED       one block at every other block, RUNS of
 *                                them, then fsync
 *   falloc PATH SEED             blocks 0-3 written, 4-11 fallocated
 *                                (unwritten), block 12 written, fsync
 *   wtext PATH WORD              WORD and a newline
 *   mkdir PATH                   mkdir(2)
 *   symlink TARGET PATH          symlink(2)
 *   unlink PATH                  unlink(2) (pax#549: a flagged name on a
 *                                read-write ext2 or ext3 copy)
 *   wat PATH OFF WORD            open without truncation (creating), pwrite
 *                                WORD at byte OFF, fsync: a caller's bytes
 *                                into part of a block (the X2b write rows)
 *   trunc PATH SIZE              truncate(2)
 *   hold PATH                    open(2) for reading, kept open to the end
 *   sync                         sync(2)
 *   names DIR N LEN              N empty files, each name its number (from 1)
 *                                in LEN digits; stops at the first refusal
 *   create PATH                  open(2) with O_CREAT and O_EXCL
 *   rename FROM TO               rename(2)
 *   rmdir PATH                   rmdir(2)
 *   fillrun DIR N                sync(2), then one chmod(2) in each of N
 *                                different inode-table blocks (16 inodes
 *                                each), so N blocks join the journal's
 *                                running transaction; count= the chmods made
 *   wbig PATH MIB                one write(2) of MIB MiB from an anonymous
 *                                mapping never touched, then fsync: past
 *                                the block cache's bound in a single call
 *                                (pax#166; at=mmap when the mapping fails,
 *                                bytes= what the call wrote)
 *
 * The plan is /etc/xr/plan, or the path given as the one argument.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

typedef struct { uint32_t h[8]; uint64_t n; uint8_t b[64]; size_t k; } sha;

static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

static uint32_t ror(uint32_t x, int r) { return (x >> r) | (x << (32 - r)); }

static void block(sha *s, const uint8_t *p) {
    uint32_t w[64], a, b, c, d, e, f, g, h;
    for (int i = 0; i < 16; i++)
        w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = ror(w[i - 15], 7) ^ ror(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = ror(w[i - 2], 17) ^ ror(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    a = s->h[0]; b = s->h[1]; c = s->h[2]; d = s->h[3]; e = s->h[4]; f = s->h[5]; g = s->h[6]; h = s->h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t t1 = h + (ror(e, 6) ^ ror(e, 11) ^ ror(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
        uint32_t t2 = (ror(a, 2) ^ ror(a, 13) ^ ror(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d; s->h[4] += e; s->h[5] += f; s->h[6] += g; s->h[7] += h;
}

static void sha_init(sha *s) {
    static const uint32_t iv[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                   0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    memcpy(s->h, iv, sizeof iv);
    s->n = 0;
    s->k = 0;
}

static void sha_add(sha *s, const uint8_t *p, size_t len) {
    s->n += len;
    while (len) {
        size_t take = 64 - s->k < len ? 64 - s->k : len;
        memcpy(s->b + s->k, p, take);
        s->k += take; p += take; len -= take;
        if (s->k == 64) { block(s, s->b); s->k = 0; }
    }
}

static void sha_hex(sha *s, char out[65]) {
    uint64_t bits = s->n * 8;
    uint8_t pad = 0x80, zero = 0, len[8];
    sha_add(s, &pad, 1);
    while (s->k != 56) sha_add(s, &zero, 1);
    for (int i = 0; i < 8; i++) len[i] = (uint8_t)(bits >> (56 - 8 * i));
    sha_add(s, len, 8);
    for (int i = 0; i < 8; i++) sprintf(out + 8 * i, "%08x", s->h[i]);
}

static char buf[3000];

static void say(const char *what, int rc, int err, const char *more) {
    printf("XRO %s rc=%d errno=%d%s%s\n", what, rc, rc < 0 ? err : 0, more[0] ? " " : "", more);
    fflush(stdout);
}

/* Read fd from off (or the current offset when off < 0) until want bytes
 * or the end; the hash and count in *s, *got. 0 or the failing errno. */
static int drain(int fd, long long off, long long want, sha *s, long long *got) {
    *got = 0;
    for (;;) {
        size_t ask = sizeof buf;
        if (want >= 0 && want - *got < (long long)ask) ask = (size_t)(want - *got);
        if (ask == 0) return 0;
        errno = 0;
        ssize_t n = off < 0 ? read(fd, buf, ask) : pread(fd, buf, ask, off + *got);
        if (n < 0) return errno ? errno : EIO;
        if (n == 0) return 0;
        sha_add(s, (uint8_t *)buf, (size_t)n);
        *got += n;
    }
}

static void op_file(const char *what, const char *path, long long off, long long want) {
    char hex[65], more[160];
    sha s;
    errno = 0;
    int fd = open(path, O_RDONLY);
    if (fd < 0) { say(what, -1, errno, "at=open"); return; }
    sha_init(&s);
    long long got;
    int e = drain(fd, off, want, &s, &got);
    close(fd);
    sha_hex(&s, hex);
    snprintf(more, sizeof more, "at=read bytes=%lld sha256=%s", got, hex);
    say(what, e ? -1 : 0, e, more);
}

static int cmp(const void *a, const void *b) { return strcmp(*(char *const *)a, *(char *const *)b); }

static void op_list(const char *what, const char *dir) {
    char *names[4096];
    int n = 0, err = 0;
    errno = 0;
    DIR *d = opendir(dir);
    if (!d) { say(what, -1, errno, "at=open"); return; }
    for (;;) {
        errno = 0;
        struct dirent *e = readdir(d);
        if (!e) { err = errno; break; }
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        if (n < 4096) names[n++] = strdup(e->d_name);
    }
    closedir(d);
    qsort(names, (size_t)n, sizeof names[0], cmp);
    for (int i = 0; i < n; i++) { printf("XRO ent %s %s\n", dir, names[i]); free(names[i]); }
    char more[64];
    snprintf(more, sizeof more, "count=%d", n);
    say(what, err ? -1 : 0, err, more);
}

static void op_mmap(const char *what, const char *path, long long len) {
    fflush(stdout);
    pid_t c = fork();
    if (c == 0) {
        int fd = open(path, O_RDONLY);
        if (fd < 0) _exit(100);
        void *p = mmap(NULL, (size_t)len, PROT_READ, MAP_PRIVATE, fd, 0);
        if (p == MAP_FAILED) _exit(101);
        sha s;
        char hex[65];
        sha_init(&s);
        sha_add(&s, p, (size_t)len);
        sha_hex(&s, hex);
        printf("XRO mmap-bytes %s sha256=%s\n", path, hex);
        fflush(stdout);
        _exit(0);
    }
    int st = 0;
    waitpid(c, &st, 0);
    char more[64];
    snprintf(more, sizeof more, "exit=%d signal=%d", WIFEXITED(st) ? WEXITSTATUS(st) : -1,
             WIFSIGNALED(st) ? WTERMSIG(st) : 0);
    say(what, 0, 0, more);
}

static void try1(const char *dir, const char *name, int rc, int err) {
    char what[600];
    snprintf(what, sizeof what, "try %s %s", dir, name);
    say(what, rc < 0 ? -1 : 0, err, "");
}

/* DIR/NAME into out: 0, or -1 when it would not fit. A cut path is never
 * acted on: the caller refuses it by name. */
static int join(char *out, size_t size, const char *dir, const char *name) {
    int n = snprintf(out, size, "%s/%s", dir, name);
    return n < 0 || (size_t)n >= size ? -1 : 0;
}

/* errno is read at once, before anything else can move it. */
#define TRY(name, expr) do { errno = 0; int r_ = (expr); int e_ = errno; try1(dir, name, r_, e_); } while (0)

static void op_tries(const char *dir) {
    char a[512], b[512], f[512];
    if (join(a, sizeof a, dir, "xr-new") || join(b, sizeof b, dir, "xr-new2") || join(f, sizeof f, dir, "small")) {
        char what[600];
        snprintf(what, sizeof what, "tries %s", dir);
        say(what, -1, ENAMETOOLONG, "path-too-long");
        return;
    }
    struct timespec ts[2] = {{1, 0}, {1, 0}};
    int fd;
    errno = 0; fd = open(a, O_WRONLY | O_CREAT | O_EXCL, 0644); try1(dir, "create", fd, errno); if (fd >= 0) close(fd);
    errno = 0; fd = open(f, O_WRONLY); try1(dir, "open-write", fd, errno); if (fd >= 0) close(fd);
    TRY("truncate", truncate(f, 0));
    TRY("chmod", chmod(f, 0600));
    TRY("utimens", utimensat(AT_FDCWD, f, ts, 0));
    TRY("rename", rename(f, b));
    TRY("unlink", unlink(f));
    TRY("mkdir", mkdir(a, 0755));
    TRY("symlink", symlink("small", a));
    TRY("link", link(f, a));
    errno = 0;
    fd = open(f, O_RDONLY);
    if (fd >= 0) {
        errno = 0;
        void *p = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        try1(dir, "mmap-shared-write", p == MAP_FAILED ? -1 : 0, errno);
        if (p != MAP_FAILED) munmap(p, 4096);
        close(fd);
    } else {
        try1(dir, "mmap-shared-write", -1, errno);
    }
}

/* Both children start on one byte from the parent, so on several
 * processors they read at once. */
static void op_pair(const char *what, const char *a, const char *b) {
    int go[2];
    if (pipe(go) != 0) { say(what, -1, errno, "at=pipe"); return; }
    fflush(stdout);
    pid_t kid[2];
    const char *path[2] = {a, b};
    for (int i = 0; i < 2; i++) {
        kid[i] = fork();
        if (kid[i] == 0) {
            char c, key[600];
            close(go[1]);
            if (read(go[0], &c, 1) != 1) _exit(102);
            snprintf(key, sizeof key, "pair-%c %s", i ? 'b' : 'a', path[i]);
            op_file(key, path[i], -1, -1);
            _exit(0);
        }
    }
    close(go[0]);
    if (write(go[1], "gg", 2) != 2) { /* a child that cannot start ends 102 */ }
    close(go[1]);
    int st[2] = {0, 0};
    for (int i = 0; i < 2; i++) waitpid(kid[i], &st[i], 0);
    char more[96];
    snprintf(more, sizeof more, "exits=%d,%d", WIFEXITED(st[0]) ? WEXITSTATUS(st[0]) : -1,
             WIFEXITED(st[1]) ? WEXITSTATUS(st[1]) : -1);
    say(what, 0, 0, more);
}

static char wbuf[4096];

static void fill(long long seed, long long k) { memset(wbuf, (int)((seed * 7 + k) % 251 + 1), sizeof wbuf); }

/* Writes wbuf at block k: 0 or the errno. */
static int wblock(int fd, long long k) {
    ssize_t n = pwrite(fd, wbuf, sizeof wbuf, k * 4096);
    return n == 4096 ? 0 : (n < 0 ? errno : EIO);
}

static void op_write(const char *what, const char *op, const char *path, long long n, long long seed) {
    int e = 0;
    errno = 0;
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) { say(what, -1, errno, "at=open"); return; }
    if (!strcmp(op, "wblocks")) {
        for (long long k = 0; k < n && !e; k++) { fill(seed, k); e = wblock(fd, k); }
    } else if (!strcmp(op, "wsparse")) {
        for (long long r = 0; r < n && !e; r++) { fill(seed, r); e = wblock(fd, 2 * r); }
    } else {
        for (long long k = 0; k < 4 && !e; k++) { fill(seed, k); e = wblock(fd, k); }
        if (!e && fallocate(fd, 0, 4 * 4096, 8 * 4096) != 0) e = errno;
        if (!e) { fill(seed, 12); e = wblock(fd, 12); }
    }
    if (!e && fsync(fd) != 0) e = errno;
    close(fd);
    say(what, e ? -1 : 0, e, "");
}

/* Blocks from .. from + n of the file, block k all (k * 7 + 3) % 251 + 1 as flush-cut.py's block_of has it, `call` in one pwrite. */
static void op_run(const char *what, const char *path, long long from, long long n, long long call) {
    int e = 0;
    long long done = 0;
    char more[64];
    char *p = call > 0 ? malloc((size_t)call * 4096) : NULL;
    int fd = open(path, O_WRONLY | O_CREAT, 0644);
    if (fd < 0 || !p) { say(what, -1, errno, "at=open"); return; }
    while (done < n && !e) {
        long long m = n - done < call ? n - done : call;
        for (long long k = 0; k < m; k++) memset(p + k * 4096, (int)(((from + done + k) * 7 + 3) % 251 + 1), 4096);
        ssize_t w = pwrite(fd, p, (size_t)m * 4096, (off_t)(from + done) * 4096);
        if (w != m * 4096) e = w < 0 ? errno : EIO;
        if (w > 0) done += w / 4096;
    }
    close(fd);
    free(p);
    snprintf(more, sizeof more, "blocks=%lld", done);
    say(what, e ? -1 : 0, e, more);
}

/* The first n blocks of file `from` copied to block `at` of the other, by copy_file_range(2). */
static void op_copy(const char *what, const char *from, const char *path, long long at, long long n) {
    int e = 0, in = open(from, O_RDONLY), out = open(path, O_WRONLY);
    off_t a = 0, b = (off_t)at * 4096;
    char more[64];
    if (in < 0 || out < 0) { say(what, -1, errno, "at=open"); return; }
    while (!e && a < (off_t)n * 4096) {
        ssize_t w = copy_file_range(in, &a, out, &b, (size_t)((off_t)n * 4096 - a), 0);
        if (w <= 0) e = w < 0 ? errno : EIO;
    }
    close(in);
    close(out);
    snprintf(more, sizeof more, "blocks=%lld", (long long)a / 4096);
    say(what, e ? -1 : 0, e, more);
}

static void op_names(const char *what, const char *dir, int n, int len) {
    char path[600], more[64];
    int k = 0, e = 0;
    while (k < n && !e) {
        int w = snprintf(path, sizeof path, "%s/%0*d", dir, len, k + 1);
        if (w < 0 || (size_t)w >= sizeof path) { e = ENAMETOOLONG; break; }
        errno = 0;
        int fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0644);
        if (fd < 0) { e = errno; break; }
        close(fd);
        k++;
    }
    snprintf(more, sizeof more, "count=%d", k);
    say(what, e ? -1 : 0, e, more);
}

/* The files are looked up before the sync, so nothing but the chmods joins
 * a transaction after it. */
static void op_fillrun(const char *what, const char *dir, int n) {
    enum { MOST = 1024 };
    static char paths[MOST][300];
    static unsigned long seen[MOST];
    int k = 0, e = 0, done = 0;
    char more[64];
    DIR *d = opendir(dir);
    if (!d || n > MOST) { say(what, -1, d ? EINVAL : errno, "at=open"); if (d) closedir(d); return; }
    struct dirent *ent;
    while (k < n && (ent = readdir(d))) {
        struct stat st;
        if (ent->d_name[0] == '.') continue;
        if (join(paths[k], sizeof paths[k], dir, ent->d_name) || lstat(paths[k], &st) != 0) { e = EIO; break; }
        unsigned long b = (unsigned long)(st.st_ino - 1) / 16;
        int i = 0;
        while (i < k && seen[i] != b) i++;
        if (i == k) seen[k++] = b;
    }
    closedir(d);
    sync();
    while (!e && done < k) {
        if (chmod(paths[done], 0600) != 0) e = errno; else done++;
    }
    if (!e && done < n) e = ENOENT;
    snprintf(more, sizeof more, "count=%d", done);
    say(what, e ? -1 : 0, e, more);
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
    const char *planpath = argc > 1 ? argv[1] : "/etc/xr/plan";
    FILE *plan = fopen(planpath, "r");
    if (!plan) { printf("XRO-END no-plan errno=%d\n", errno); return 1; }
    char line[1024];
    while (fgets(line, sizeof line, plan)) {
        line[strcspn(line, "\n")] = 0;
        char op[32] = "", x[512] = "", y[512] = "", z[64] = "", w[16] = "";
        long long n1 = -1, n2 = -1, n3 = 0;
        if (sscanf(line, "%31s", op) != 1 || op[0] == '#') continue;
        errno = 0;
        if (!strcmp(op, "mount") && sscanf(line, "%*s %511s %511s %63s %15s", x, y, z, w) == 4) {
            int rc = there(x, y) ? 0 : mount(x, y, z, strcmp(w, "ro") ? 0 : MS_RDONLY, NULL);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "umount") && sscanf(line, "%*s %511s", x) == 1) {
            int rc = umount2(x, 0);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "remount") && sscanf(line, "%*s %511s", x) == 1) {
            int rc = mount(NULL, x, NULL, MS_REMOUNT, NULL);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "mounts") && sscanf(line, "%*s %511s", x) == 1) {
            const char *src[2] = {"/proc/self/mounts", "/proc/self/mountinfo"};
            for (int i = 0; i < 2; i++) {
                FILE *m = fopen(src[i], "r");
                if (!m) { say(src[i], -1, errno, ""); continue; }
                while (fgets(line, sizeof line, m)) printf("XRO %s %s %s", i ? "mountinfo" : "mounts", x, line);
                fclose(m);
            }
            fflush(stdout);
        } else if (!strcmp(op, "file") && sscanf(line, "%*s %511s", x) == 1) {
            op_file(line, x, -1, -1);
        } else if (!strcmp(op, "read") && sscanf(line, "%*s %511s %lld %lld", x, &n1, &n2) == 3) {
            op_file(line, x, n1, n2);
        } else if (!strcmp(op, "stat") && sscanf(line, "%*s %511s", x) == 1) {
            struct stat st;
            int rc = lstat(x, &st);
            char more[128] = "";
            if (rc == 0)
                snprintf(more, sizeof more, "mode=%o size=%lld nlink=%lu", (unsigned)st.st_mode,
                         (long long)st.st_size, (unsigned long)st.st_nlink);
            say(line, rc, errno, more);
        } else if (!strcmp(op, "list") && sscanf(line, "%*s %511s", x) == 1) {
            op_list(line, x);
        } else if (!strcmp(op, "readlink") && sscanf(line, "%*s %511s", x) == 1) {
            ssize_t k = readlink(x, y, sizeof y - 1);
            int e = errno;
            char more[600] = "";
            if (k >= 0) { y[k] = 0; snprintf(more, sizeof more, "len=%zd target=%s", k, y); }
            say(line, k < 0 ? -1 : 0, e, more);
        } else if (!strcmp(op, "mmap") && sscanf(line, "%*s %511s %lld", x, &n1) == 2) {
            op_mmap(line, x, n1);
        } else if (!strcmp(op, "tries") && sscanf(line, "%*s %511s", x) == 1) {
            op_tries(x);
        } else if (!strcmp(op, "pair") && sscanf(line, "%*s %511s %511s", x, y) == 2) {
            op_pair(line, x, y);
        } else if ((!strcmp(op, "wblocks") || !strcmp(op, "wsparse")) &&
                   sscanf(line, "%*s %511s %lld %lld", x, &n1, &n2) == 3) {
            op_write(line, op, x, n1, n2);
        } else if (!strcmp(op, "falloc") && sscanf(line, "%*s %511s %lld", x, &n2) == 2) {
            op_write(line, op, x, 13, n2);
        } else if (!strcmp(op, "wtext") && sscanf(line, "%*s %511s %511s", x, y) == 2) {
            FILE *f = fopen(x, "w");
            int e = f ? 0 : errno;
            if (f) {
                if (fprintf(f, "%s\n", y) < 0) e = errno ? errno : EIO;
                if (fclose(f) != 0 && !e) e = errno ? errno : EIO;
            }
            say(line, e ? -1 : 0, e, "");
        } else if (!strcmp(op, "mkdir") && sscanf(line, "%*s %511s", x) == 1) {
            int rc = mkdir(x, 0755);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "symlink") && sscanf(line, "%*s %511s %511s", x, y) == 2) {
            int rc = symlink(x, y);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "unlink") && sscanf(line, "%*s %511s", x) == 1) {
            int rc = unlink(x);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "hold") && sscanf(line, "%*s %511s", x) == 1) {
            int fd = open(x, O_RDONLY); /* never closed: the plan's end is the machine's */
            say(line, fd < 0 ? -1 : 0, errno, "");
        } else if (!strcmp(op, "sync")) {
            sync();
            say(line, 0, 0, "");
        } else if (!strcmp(op, "wat") && sscanf(line, "%*s %511s %lld %511s", x, &n1, y) == 3) {
            int e = 0;
            int fd = open(x, O_WRONLY | O_CREAT, 0644);
            if (fd < 0) {
                say(line, -1, errno, "at=open");
            } else {
                size_t len = strlen(y);
                ssize_t w = pwrite(fd, y, len, (off_t)n1);
                if (w < 0) e = errno; else if ((size_t)w != len) e = EIO;
                if (!e && fsync(fd) != 0) e = errno;
                close(fd);
                say(line, e ? -1 : 0, e, "");
            }
        } else if (!strcmp(op, "wbig") && sscanf(line, "%*s %511s %lld", x, &n1) == 2) {
            size_t len = (size_t)n1 << 20;
            void *p = mmap(NULL, len, PROT_READ, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (p == MAP_FAILED) {
                say(line, -1, errno, "at=mmap");
            } else {
                int e = 0;
                char extra[64];
                int fd = open(x, O_WRONLY | O_CREAT, 0644);
                if (fd < 0) {
                    say(line, -1, errno, "at=open");
                } else {
                    ssize_t w = write(fd, p, len);
                    if (w < 0) e = errno; else if ((size_t)w != len) e = EIO;
                    if (!e && fsync(fd) != 0) e = errno;
                    close(fd);
                    snprintf(extra, sizeof extra, "bytes=%lld", (long long)w);
                    say(line, e ? -1 : 0, e, extra);
                }
                munmap(p, len);
            }
        } else if (!strcmp(op, "names") && sscanf(line, "%*s %511s %lld %lld", x, &n1, &n2) == 3) {
            op_names(line, x, (int)n1, (int)n2);
        } else if (!strcmp(op, "create") && sscanf(line, "%*s %511s", x) == 1) {
            int fd = open(x, O_WRONLY | O_CREAT | O_EXCL, 0644);
            int e = errno;
            if (fd >= 0) close(fd);
            say(line, fd < 0 ? -1 : 0, e, "");
        } else if (!strcmp(op, "rename") && sscanf(line, "%*s %511s %511s", x, y) == 2) {
            int rc = rename(x, y);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "rmdir") && sscanf(line, "%*s %511s", x) == 1) {
            int rc = rmdir(x);
            say(line, rc, errno, "");
        } else if (!strcmp(op, "fillrun") && sscanf(line, "%*s %511s %lld", x, &n1) == 2) {
            op_fillrun(line, x, (int)n1);
        } else if (!strcmp(op, "wrun") && sscanf(line, "%*s %511s %lld %lld %lld", x, &n1, &n2, &n3) == 4) {
            op_run(line, x, n1, n2, n3);
        } else if (!strcmp(op, "crun") && sscanf(line, "%*s %511s %511s %lld %lld", x, y, &n1, &n2) == 4) {
            op_copy(line, x, y, n1, n2);
        } else if (!strcmp(op, "fsync") && sscanf(line, "%*s %511s", x) == 1) {
            int fd = open(x, O_RDONLY), rc = fd < 0 ? -1 : fsync(fd), e = errno;
            if (fd >= 0) close(fd);
            say(line, rc, e, "");
        } else if (!strcmp(op, "trunc") && sscanf(line, "%*s %511s %lld", x, &n1) == 2) {
            int rc = truncate(x, (off_t)n1);
            say(line, rc, errno, "");
        } else {
            printf("XRO bad-plan-line %s\n", line);
        }
    }
    fclose(plan);
    sync();
    printf("XRO-END\n");
    fflush(stdout);
    tcdrain(1); /* as Linux's first process, its end is the machine's: the serial line first */
    return 0;
}
