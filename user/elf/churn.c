/* churn.c — px164's probe of the block cache under a write-back ext2 mount:
   one static glibc program that keeps the cache turning over while inodes
   change, the way a large `status` beside a log writer does, so that a
   change ext2 makes to an inode's buffer can be checked on the disk
   afterwards (tests/mpx6-ext2-cache).

     churn scene TREE LOG SECS [HOLD]
                        an appender (a child) adds one numbered line to LOG
                        (O_APPEND, one write each, `line NNNNNNNN\n`) every
                        2 ms; the parent walks TREE once (getdents64,
                        lstat of every name, every regular file read to its
                        end: each read moves the file's access time, and each
                        directory read its own), then sleeps until SECS
                        seconds from the start (the flusher's turns with only
                        the appender running); then the appender is stopped
                        (SIGTERM, which it takes between two lines), waited
                        for, and sync(2) is called. With HOLD (MiB), the
                        parent first takes and touches anonymous memory until
                        /proc/meminfo's MemFree is at most HOLD MiB, and keeps
                        it to the end (memory pressure beside the walk; the
                        appender is forked first, since a fork copies the
                        address space). Prints
                        `scene: walked F files, D
                        directories, B bytes in MS ms`, `scene: appended N
                        lines`, `scene: held K MiB, MemFree M kB` and `scene:
                        end`.
     churn modes TREE MODE
                        chmod(2) of every regular file under TREE to MODE
                        (octal), one call each, in getdents64's order: each a
                        change to one inode; then sync(2). Prints `modes: F
                        files to MODE in MS ms` and `modes: end`.
     churn copy SRC OUT CALLS N DIRS BASE
                        for each call of CALLS (a comma list of `copy`,
                        `send` and `write`): OUT-CALL made with DIRS
                        directories dDDD, then sync(2); then N files, file n
                        as OUT-CALL/d<n mod DIRS>/f<n> (round-robin, so each
                        names a different directory in turn), of 256 + (7n
                        mod 16) x 256 bytes, its bytes SRC's from offset X_n,
                        laid out as tar lays out members after a first header
                        at BASE (X_0 = BASE + 512; X_n+1 = X_n + the size
                        rounded up to 512 + 512). Each file is opened
                        O_CREAT|O_EXCL and written by `copy`
                        (copy_file_range(2) from SRC), `send` (sendfile(2)
                        from SRC) or `write` (pread(2) into this program's
                        memory, then write(2)); then every file is read back
                        and compared (`check` below), and sync(2). SRC's
                        bytes name their offsets: a 16-byte record
                        `%015x\n` of each 16-byte unit's index, so no byte
                        of it is zero. Prints `copy: end` after the last.
     churn untar BUSYBOX ARCHIVE OUT N DIRS BASE
                        OUT made, sync(2); `BUSYBOX tar -xf ARCHIVE -C OUT`
                        run and waited for (exit 0 wanted); then the files
                        `copy` would have made (ARCHIVE's members have
                        SRC's bytes at their own offsets, the first header
                        at BASE) read back and compared as call `tar`, and
                        sync(2). Prints `copy: end`.
     churn klock FILE MIB ROUNDS SMALL BIG EXECS [PHASES [DEV]]
                        pax#849: the kernel lock's disk waits. The
                        `io` line of /proc/pax-io read and printed as
                        `klock: PHASE under-klock U under-klock-data D
                        off-klock O exec-hold-max M exec-hold-last L
                        exec-copy-last C disk0-reads R` at
                        `start`; then ROUNDS times FILE made (O_CREAT|
                        O_TRUNC), MIB MiB written into it in 64 KiB writes,
                        closed and unlinked (the measurement's `hold write` by count, not
                        time), and `klock: wrote ROUNDS x MIB MiB in MS ms`,
                        the line at `write`; then SMALL and BIG each forked EXECS times and
                        exec'd (it must exit 0), `klock: small|exec K status 0 in MS
                        ms` and the line at `smallK` or `execK`. Each line is followed by
                        `klock-under: PHASE data D meta-read A meta-write B
                        journal J flush F raw R other P usb S` (the
                        `io-under` line) and `klock-late: PHASE seen N
                        over-16ms A over-64ms B over-256ms C over-1024ms D
                        late L under-us U longest-us M budget-out O` (the
                        `io-late` line: the requests' latencies and the
                        off-lock wait budgets spent, pax#957). Then each phase PHASES (a comma
                        list) names, in this order: `sync` (FILE.sync made,
                        4 MiB written, the lines at `sync0`; fsync, `fsync`;
                        1 MiB more, fdatasync, `fdatasync`; 1 MiB, syncfs,
                        `syncfs`; 1 MiB, sync(2), `sync`; closed, unlinked),
                        `meta` (FILE.meta made, `meta0`; 128 directories in
                        it of 2 files of 4 KiB each, `made`; the second file
                        of each unlinked, `meta`), `flusher` (FILE.flush of
                        16 files, the first 1 MiB and 4 KiB, the others 4
                        KiB, `flusher0`; 12 s asleep, `flusher`), `raw`
                        (block device DEV: `raw0`; 4 MiB in 64 KiB pwrites
                        from 0 and 1000 bytes at 4 MiB + 100, all read back,
                        `klock: raw wrote N bytes, read them back, K pieces
                        differ`, `raw`), `large` (one unaligned read and
                        one pread of 4 MiB + 37 bytes from disjoint cold
                        ranges of BIG; counts, offsets and checksums).
                        Prints `klock: end`.
     churn hold DIR SECS
                        pax#957's witness writer: DIR made, the io lines
                        (as klock's) at `hold0`; then files DIR/fNNNNNN of
                        4 MiB written one after another in 64 KiB writes,
                        each unlinked once the next is closed, until SECS
                        seconds have passed (the cache's 2 MiB turn over all
                        the while, across at least two of the flusher's
                        turns); `hold: wrote M MiB in F files in MS ms`, the
                        io lines at `hold`, and `hold: end`.
     churn waitrec flush|read DIR
                        pax#957's wait record (tests/mpx6-ext2-cache.d/
                        waitrec.py): the TSC read (RDTSC, LFENCE either
                        side) around each call timed. DIR holds DIR/dNNNN/f,
                        each directory's metadata cold at the boot. Prints
                        `waitrec: prober PID`, `waitrec: hz H` (the TSC's
                        rate over 200 ms of CLOCK_MONOTONIC), the io lines
                        (as klock's) at `wr-start`. `flush` (every FLUSH held): six rounds
                        of a child that writes 4 KiB to a new file, says so
                        on a pipe and fsyncs it, the parent 60 ms later
                        timing a stat of DIR/dNNNN/f, a directory not looked
                        up before (`waitrec: behind I u0 T u1 T child PID`);
                        then a writer child fsyncs 64 KiB three times while
                        the parent times its own getppid calls, each one of
                        WR_GAP_MS or more (by that rate) printed after (`waitrec: holder I u0
                        T u1 T writer PID`). `read` (every metadata read
                        held): six stats of such paths (`waitrec: read I u0
                        T u1 T`). After each phase /proc/pax-diskwait (the
                        test build's) is read until its books line says
                        `more 0`, every line printed as read; without it,
                        `waitrec: no /proc/pax-diskwait (ERRNO)`. Then the
                        io lines at `wr-end` and `waitrec: end`.
     churn fetch FILE N
                        FILE opened read-only and read once (128 bytes at
                        offset 0: its first page made resident, and its
                        access time moved once if relatime's rule says so),
                        then N more pread(2)s of the same 128 bytes, each
                        answer held to the first. Prints `fetch: N reads of
                        B bytes, D different in MS ms` and `fetch: end`; the
                        exit status is 1 when D is not 0. Two boots that
                        differ only in N give, from the books' `hits`, the
                        buffer cache's lookups one such read makes. Such a
                        pread may be answered before the kernel lock.
     churn fetchread FILE N
                        the same, the N reads each an lseek and a read(2),
                        which the kernel answers under its lock.
     churn fetchfault FILE
                        FILE opened read-only and read once (128 bytes at
                        offset 0: its page made resident, its access time
                        moved if relatime's rule says so), sync(2) (that
                        change on the disk), then read twice more: by lseek
                        and read(2), but the last by pread64. Prints
                        `fetchfault: first B, second R errno E same S,
                        third R errno E` (S 1 when the second read's bytes
                        are the first's) and `fetchfault: end`; the exit
                        status is 0 once the first read has bytes. Under a
                        test build that fails the file's inode block after
                        the second read's size check, the row reads what
                        that read and the third answered.
     churn fetchstat FILE NF NX
                        FILE opened read-only, its access and modification
                        times set to 1600000000.111111111 and
                        1650000000.222222222 (futimens(3): the change time
                        moves to now), one fstat(2) and one statx(2) of it
                        (AT_EMPTY_PATH: no path walked), then NF more fstats
                        and NX more statx calls, each answer held to the
                        first. Prints `fetchstat: fstat NF calls, D different
                        in MS ms; statx NX calls, D different in MS ms`, the
                        first answers' fields (`fetchstat: fstat ino I mode M
                        nlink L uid U gid G size S blocks B atime T mtime T
                        ctime T`, statx's line the same with `btime T`, each
                        T seconds.nanoseconds) and `fetchstat: end`; the
                        exit status is 1 when D is not 0. Boots that differ
                        only in NF and NX give, from the books' `hits`, the
                        buffer cache's lookups one fstat or statx makes.
     churn iocount MNT DEV
                        px261: the block layer's and the cache's counters
                        (/proc/pax-io's lines). At each point below every
                        line of /proc/pax-cpus that begins `io`, then every
                        line of /proc/pax-io, is printed as `iocount: POINT
                        <the line>`, and after each file `iosrc: POINT FILE
                        NAMES` names its lines (each line's first word, by
                        commas, `-` for none; `iosrc: POINT pax-io absent`
                        when there is no /proc/pax-io), and `iopage: POINT
                        pax-cpus bytes B cpu C more M` says /proc/pax-cpus'
                        length, its `cpu` lines and its `more` count (0 for
                        none). `start`;
                        `hist0`, five reads of block device DEV, each of a
                        new range (4, 8, 12, 64 and 128 KiB at 8, 9, 10, 11
                        and 12 MiB), `hist`; `rr0`, 32 KiB of DEV at 16 MiB,
                        `rr1`, the same 32 KiB again, `rr2`; `cold0`, MNT/cold
                        read to its end in 4 KiB reads and its bytes checked
                        (`iocount: cold N bytes, D differ`), `cold`; MNT/aw
                        made, 4 MiB written in 64 KiB writes, fsync, closed,
                        `aw0`; MNT/aw read back in 64 KiB reads and checked
                        (`iocount: aw N bytes, D differ`), `aw`; sync(2),
                        `end`. At `cold0`, `cold`, `aw0` and `aw`, then
                        before 8 MiB are written to a file of the memory
                        tree, after, and once it is removed (`mem0`, `mem1`,
                        `mem2`), `mem: POINT NAME kB ...` gives six lines
                        of /proc/meminfo; `iocount: end`. The bytes: MNT/cold's byte i is
                        (i * 131 + (i >> 12) * 7) mod 256, as the suite made
                        it; MNT/aw's (i * 29 + (i >> 16)) mod 256 xor 0x5a.
     churn readcoh DIR
                        A new file DIR/readcoh, 4096 bytes written, read
                        back; then each change a read's size and relatime's
                        answer must follow, a read after each: a write past
                        the end, a truncate shorter (a read past it), a read
                        just before the new end, a truncate longer (zeros).
                        Then the access time around reads: after a write
                        (moves), a second read (does not), set ahead of the
                        change time (does not), set behind the modification
                        time (moves), and after the modification time but
                        before the change time (moves). Prints `readcoh:
                        size LEG got R ok O` and `readcoh: atime LEG moved
                        M` lines and `readcoh: end`; the exit status is 0
                        once every step ran. A 20 ms sleep before each change
                        keeps a coarse clock from hiding a move.
     churn readro MNT
                        Two files made in the volume mounted at MNT: one whose
                        access time is due (just written), one whose access
                        time is set ahead. MNT remounted read-only, and each
                        file read once, then by 1,000 small pread64s between
                        two looks at /proc/pax-cpus' `reads answered`:
                        `readro: FILE answered A of 1000 moved M` (M whether
                        the access time changed over all of them). MNT
                        remounted read-write and 20 ms slept (a coarse clock
                        hides a move), then a read of each and a second of the
                        first: `readro: remount LEG moved M`. Then
                        `readro: end`; the exit status is 0 once every step
                        ran.
   `check` prints `copy: CALL N files, D damaged, W whole-zero, P
   leading-run, O other, T ms` (T the writing's time) and, for each of the
   first 32 damaged, `copy: CALL damaged dDDD/fNNNNNN SHAPE zero=Z
   x_mod4096=M`: SHAPE `whole` (every byte zero), `lead` (zero for Z bytes
   from offset 0, a multiple of 512, the rest right) or `other`; M is X_n
   mod 4096, where the source's block boundary falls (4096 - M bytes in).

   A line the program cannot finish is `churn: <what>: <errno name>` on
   stderr, and the exit status is 1. Built with the host's cc: `cc -static
   -O1` (tools/mkdiskprobe). The calls are the man pages'; nothing here
   reads a kernel's, a libc's or a file system's source. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/sendfile.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

struct ent64 {
    uint64_t ino;
    int64_t off;
    unsigned short reclen;
    unsigned char type;
    char name[];
};

static long long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static int fail(const char *what) {
    fprintf(stderr, "churn: %s: %s\n", what, strerrorname_np(errno) ? strerrorname_np(errno) : "?");
    return 1;
}

static long long files, dirs, bytes, changed;
static char buf[65536];

/* Every name under `path` (a directory): lstat'd; a regular file read to
   its end, or (mode != 0) chmod'ed to `mode`; a directory walked. */
static int walk(const char *path, mode_t mode) {
    int fd = open(path, O_RDONLY | O_DIRECTORY);
    if (fd < 0) return fail(path);
    dirs++;
    char db[8192];
    for (;;) {
        long n = syscall(SYS_getdents64, fd, db, sizeof db);
        if (n < 0) { close(fd); return fail("getdents64"); }
        if (n == 0) break;
        for (long at = 0; at < n;) {
            struct ent64 *e = (struct ent64 *)(db + at);
            at += e->reclen;
            if (strcmp(e->name, ".") == 0 || strcmp(e->name, "..") == 0) continue;
            char sub[4096];
            snprintf(sub, sizeof sub, "%s/%s", path, e->name);
            struct stat st;
            if (lstat(sub, &st) != 0) { close(fd); return fail(sub); }
            if (S_ISDIR(st.st_mode)) {
                if (walk(sub, mode) != 0) { close(fd); return 1; }
            } else if (S_ISREG(st.st_mode)) {
                files++;
                if (mode != 0) {
                    if (chmod(sub, mode) != 0) { close(fd); return fail(sub); }
                    changed++;
                    continue;
                }
                int f = open(sub, O_RDONLY);
                if (f < 0) { close(fd); return fail(sub); }
                for (;;) {
                    ssize_t r = read(f, buf, sizeof buf);
                    if (r < 0) { close(f); close(fd); return fail(sub); }
                    if (r == 0) break;
                    bytes += r;
                }
                close(f);
            }
        }
    }
    close(fd);
    return 0;
}

static volatile sig_atomic_t stop;
static void on_term(int s) { (void)s; stop = 1; }

/* The appender: one numbered line every 2 ms until SIGTERM; its count as
   its exit status's companion line on stdout. */
static int appender(const char *log) {
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_term;
    sigaction(SIGTERM, &sa, NULL);
    int f = open(log, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (f < 0) return fail(log);
    long n = 0;
    while (!stop) {
        char line[32];
        int k = snprintf(line, sizeof line, "line %08ld\n", n);
        if (write(f, line, (size_t)k) != k) { close(f); return fail("append"); }
        n++;
        struct timespec t = { 0, 2000000 };
        nanosleep(&t, NULL);
    }
    close(f);
    printf("scene: appended %ld lines\n", n);
    fflush(stdout);
    return 0;
}

static long mem_free_kb(void) {
    FILE *m = fopen("/proc/meminfo", "r");
    if (!m) return -1;
    char line[128];
    long kb = -1;
    while (fgets(line, sizeof line, m)) {
        if (sscanf(line, "MemFree: %ld kB", &kb) == 1) break;
    }
    fclose(m);
    return kb;
}

static int scene(const char *tree, const char *log, long secs, long hold) {
    long long t0 = now_ms();
    long held = 0;
    fflush(stdout);
    pid_t kid = fork(); /* first: a fork copies the address space, the memory held too */
    if (kid < 0) return fail("fork");
    if (kid == 0) _exit(appender(log));
    if (hold > 0) {
        long kb;
        while ((kb = mem_free_kb()) > hold * 1024) {
            char *p = mmap(NULL, 1 << 20, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (p == MAP_FAILED) break;
            for (long i = 0; i < (1 << 20); i += 4096) p[i] = 1;
            held++;
        }
        printf("scene: held %ld MiB, MemFree %ld kB\n", held, mem_free_kb());
        fflush(stdout);
    }
    long long w0 = now_ms();
    if (walk(tree, 0) != 0) {
        kill(kid, SIGTERM);
        waitpid(kid, NULL, 0);
        return 1;
    }
    printf("scene: walked %lld files, %lld directories, %lld bytes in %lld ms\n", files, dirs, bytes, now_ms() - w0);
    fflush(stdout);
    while (now_ms() - t0 < secs * 1000) {
        struct timespec t = { 0, 100000000 };
        nanosleep(&t, NULL);
    }
    kill(kid, SIGTERM);
    int st = 0;
    if (waitpid(kid, &st, 0) != kid) return fail("waitpid");
    if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) {
        fprintf(stderr, "churn: the appender ended with status 0x%x\n", st);
        return 1;
    }
    sync();
    printf("scene: end\n");
    return 0;
}

/* SRC's byte at offset x: digit k of `%015x\n` of x / 16 (k = x mod 16). */
static unsigned char src_byte(unsigned long long x) {
    static const char hex[] = "0123456789abcdef";
    unsigned k = (unsigned)(x % 16);
    if (k == 15) return '\n';
    return (unsigned char)hex[((x / 16) >> ((14 - k) * 4)) & 0xf];
}

static long copy_size(long n) { return 256 + (7 * n) % 16 * 256; }

/* X_n+1 from X_n (the caller walks n from 0). */
static long long next_x(long long x, long n) { return x + (copy_size(n) + 511) / 512 * 512 + 512; }

/* snprintf's count N for a CAP-byte buffer: 0 when it fit, else 1 and a line naming WHAT (a path is never cut). */
static int fits(int n, size_t cap, const char *what) {
    if (n >= 0 && (size_t)n < cap) return 0;
    fprintf(stderr, "churn: %s: a name longer than %zu bytes\n", what, cap - 1);
    return 1;
}

static int file_path(char *dst, size_t cap, const char *dir, long n, long dirs) {
    return fits(snprintf(dst, cap, "%s/d%03ld/f%06ld", dir, n % dirs, n), cap, dir);
}

static int make_dirs(const char *dir, long dirs) {
    if (mkdir(dir, 0755) != 0) return fail(dir);
    for (long d = 0; d < dirs; d++) {
        char sub[4096];
        if (fits(snprintf(sub, sizeof sub, "%s/d%03ld", dir, d), sizeof sub, dir) != 0) return 1;
        if (mkdir(sub, 0755) != 0) return fail(sub);
    }
    return 0;
}

/* Every file under DIR read back and compared with SRC's bytes; the summary and the first damaged printed. */
static int check(const char *call, const char *dir, long n_files, long dirs, long long base, long long ms) {
    long damaged = 0, whole = 0, lead = 0, other = 0;
    long long x = base + 512;
    for (long n = 0; n < n_files; x = next_x(x, n), n++) {
        char path[4096];
        if (file_path(path, sizeof path, dir, n, dirs) != 0) return 1;
        long size = copy_size(n);
        int f = open(path, O_RDONLY);
        if (f < 0) return fail(path);
        long got = 0;
        for (;;) {
            ssize_t r = read(f, buf + got, sizeof buf - (size_t)got);
            if (r < 0) { close(f); return fail(path); }
            if (r == 0) break;
            got += r;
        }
        close(f);
        long z = 0;
        while (z < got && buf[z] == 0) z++;
        long bad = got == size ? 0 : 1;
        for (long k = 0; bad == 0 && k < size; k++) {
            if ((unsigned char)buf[k] != src_byte((unsigned long long)(x + k))) bad++;
        }
        if (bad == 0) continue;
        damaged++;
        const char *shape = "other";
        if (got == size && z == size) {
            shape = "whole";
            whole++;
        } else if (got == size && z > 0 && z % 512 == 0) {
            int rest = 1;
            for (long k = z; k < size; k++) {
                if ((unsigned char)buf[k] != src_byte((unsigned long long)(x + k))) { rest = 0; break; }
            }
            if (rest) { shape = "lead"; lead++; } else { other++; }
        } else {
            other++;
        }
        if (damaged <= 32) {
            printf("copy: %s damaged d%03ld/f%06ld %s zero=%ld x_mod4096=%lld\n", call, n % dirs, n, shape, z, x % 4096);
        }
    }
    printf("copy: %s %ld files, %ld damaged, %ld whole-zero, %ld leading-run, %ld other, %lld ms\n",
           call, n_files, damaged, whole, lead, other, ms);
    return 0;
}

/* One file's SIZE bytes from SRC (descriptor s) at x into f, by `call`. */
static int put_file(const char *call, int s, int f, long long x, long size) {
    off_t off = (off_t)x;
    long left = size;
    while (left > 0) {
        ssize_t r;
        if (strcmp(call, "copy") == 0) {
            r = copy_file_range(s, &off, f, NULL, (size_t)left, 0);
        } else if (strcmp(call, "send") == 0) {
            r = sendfile(f, s, &off, (size_t)left);
        } else {
            r = pread(s, buf, (size_t)left, off);
            if (r > 0) {
                if (write(f, buf, (size_t)r) != r) return fail("write");
                off += r;
            }
        }
        if (r <= 0) {
            if (r == 0) errno = EIO;
            return fail(call);
        }
        left -= r;
    }
    return 0;
}

static int copies(const char *src, const char *out, const char *calls, long n_files, long dirs, long long base) {
    int s = open(src, O_RDONLY);
    if (s < 0) return fail(src);
    char list[256];
    if (fits(snprintf(list, sizeof list, "%s", calls), sizeof list, calls) != 0) return 2;
    for (char *call = strtok(list, ","); call; call = strtok(NULL, ",")) {
        if (strcmp(call, "copy") != 0 && strcmp(call, "send") != 0 && strcmp(call, "write") != 0) {
            fprintf(stderr, "churn: no call %s\n", call);
            return 2;
        }
        char dir[4096];
        if (fits(snprintf(dir, sizeof dir, "%s-%s", out, call), sizeof dir, out) != 0) return 1;
        if (make_dirs(dir, dirs) != 0) return 1;
        sync();
        long long t0 = now_ms();
        long long x = base + 512;
        for (long n = 0; n < n_files; x = next_x(x, n), n++) {
            char path[4096];
            if (file_path(path, sizeof path, dir, n, dirs) != 0) return 1;
            int f = open(path, O_WRONLY | O_CREAT | O_EXCL, 0644);
            if (f < 0) return fail(path);
            if (put_file(call, s, f, x, copy_size(n)) != 0) { close(f); return 1; }
            if (close(f) != 0) return fail(path);
        }
        if (check(call, dir, n_files, dirs, base, now_ms() - t0) != 0) return 1;
        sync();
    }
    close(s);
    printf("copy: end\n");
    return 0;
}

static int untar(const char *busybox, const char *archive, const char *out, long n_files, long dirs, long long base) {
    if (mkdir(out, 0755) != 0) return fail(out);
    sync();
    long long t0 = now_ms();
    fflush(stdout);
    pid_t kid = fork();
    if (kid < 0) return fail("fork");
    if (kid == 0) {
        execl(busybox, "busybox", "tar", "-xf", archive, "-C", out, (char *)NULL);
        _exit(127);
    }
    int st = 0;
    if (waitpid(kid, &st, 0) != kid) return fail("waitpid");
    if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) {
        fprintf(stderr, "churn: tar ended with status 0x%x\n", st);
        return 1;
    }
    if (check("tar", out, n_files, dirs, base, now_ms() - t0) != 0) return 1;
    sync();
    printf("copy: end\n");
    return 0;
}

/* pax#849: the `io` line, printed after `klock: PHASE`: /proc/pax-io's (px261; /proc/pax-cpus' in a kernel before
   the waits' lines moved there). */
static int io_line(const char *phase) {
    static char text[65536];
    char *at = NULL;
    for (int f = 0; f < 2 && !at; f++) {
        const char *path = f ? "/proc/pax-cpus" : "/proc/pax-io";
        int fd = open(path, O_RDONLY);
        if (fd < 0) return fail(path);
        size_t n = 0;
        for (;;) {
            ssize_t k = read(fd, text + n, sizeof text - 1 - n);
            if (k < 0) { close(fd); return fail(path); }
            if (k == 0) break;
            n += (size_t)k;
            if (n == sizeof text - 1) break;
        }
        close(fd);
        text[n] = 0;
        at = strstr(text, "\nio ");
    }
    if (!at) { fprintf(stderr, "churn: no io line in /proc/pax-io or /proc/pax-cpus\n"); return 1; }
    at += 4;
    char *under = strstr(at, "\nio-under ");
    char *late = strstr(at, "\nio-late "); /* pax#957: found before the lines are cut */
    char *end = strchr(at, '\n');
    if (end) *end = 0;
    printf("klock: %s %s\n", phase, at);
    /* the same requests by origin (`io-under`), printed after `klock-under: PHASE` */
    if (under) {
        under += 10;
        end = strchr(under, '\n');
        if (end) *end = 0;
        printf("klock-under: %s %s\n", phase, under);
    }
    /* pax#957: the requests' latencies (`io-late`), printed after `klock-late: PHASE` */
    if (late) {
        late += 9;
        end = strchr(late, '\n');
        if (end) *end = 0;
        printf("klock-late: %s %s\n", phase, late);
    }
    return 0;
}

static int exec_sample(const char *path, const char *label, long execs) {
    for (long e = 1; e <= execs; e++) {
        long long t1 = now_ms();
        fflush(stdout);
        pid_t kid = fork();
        if (kid < 0) return fail("fork");
        if (kid == 0) {
            execl(path, path, (char *)NULL);
            _exit(127);
        }
        int st = 0;
        if (waitpid(kid, &st, 0) != kid) return fail("waitpid");
        if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) {
            fprintf(stderr, "churn: %s ended with status 0x%x\n", path, st);
            return 1;
        }
        printf("klock: %s %ld status 0 in %lld ms\n", label, e, now_ms() - t1);
        char phase[32];
        snprintf(phase, sizeof phase, "%s%ld", label, e);
        if (io_line(phase) != 0) return 1;
    }
    return 0;
}

/* pax#849: MIB MiB of `buf` written to `fd` in 64 KiB writes. */
static int write_mib(int fd, long mib) {
    for (long k = 0; k < mib * 16; k++) {
        if (write(fd, buf, sizeof buf) != (ssize_t)sizeof buf) return fail("write");
    }
    return 0;
}

/* Use the cached executable itself, after both timings. A shared writer
   can outlive its fd. A private writer must never change the file. */
static int coherent(const char *path) {
    int fd = open(path, O_RDWR);
    if (fd < 0) return fail("open shared");
    unsigned char *shared = mmap(NULL, 8192, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (shared == MAP_FAILED) return fail("mmap shared");
    if (close(fd)) return fail("close shared");
    fflush(stdout);
    pid_t kid = fork();
    if (kid < 0) return fail("fork shared");
    if (!kid) {
        execl(path, path, (char *)NULL);
        _exit(errno == ETXTBSY ? 26 : 127);
    }
    int st;
    if (waitpid(kid, &st, 0) != kid) return fail("wait exec");
    int busy = WIFEXITED(st) && WEXITSTATUS(st) == 26;
    fd = open(path, O_RDWR);
    if (fd < 0) return fail("reopen shared");
    unsigned char *priv = mmap(NULL, 8192, PROT_READ | PROT_WRITE, MAP_PRIVATE, fd, 0);
    if (priv == MAP_FAILED) return fail("mmap private");
    unsigned char first = shared[4096];
    if (priv[4096] != first) return 1;
    priv[4096] = first ^ 1;
    kid = fork();
    if (kid < 0) return fail("fork shared read");
    if (!kid) {
        unsigned char v;
        if (shared[4096] != first) _exit(1);
        shared[4096] = first ^ 2;
        if (pread(fd, &v, 1, 4096) != 1 || v != (first ^ 2)) _exit(2);
        v = first ^ 4;
        _exit(pwrite(fd, &v, 1, 4096) == 1 ? 0 : 3);
    }
    if (waitpid(kid, &st, 0) != kid || !WIFEXITED(st) || WEXITSTATUS(st)) return 1;
    if (shared[4096] != (first ^ 4) || priv[4096] != (first ^ 1)) return 1;
    if (munmap(priv, 8192)) return fail("munmap private");
    shared[4097] = 42;
    if (ftruncate(fd, 4097) || ftruncate(fd, 8192)) return fail("truncate tail");
    if (shared[4096] != (first ^ 4) || shared[4097]) return 1;
    if (ftruncate(fd, 4096) || ftruncate(fd, 8192)) return fail("truncate page");
    if (shared[4096]) return 1;
    if (munmap(shared, 8192) || close(fd)) return fail("release shared");
    printf("klock: coherent fork cow truncate busy=%d\n", busy);
    return 0;
}

/* pax#849: the sync calls, each after more data: fsync, fdatasync, syncfs, sync. */
static int phase_sync(const char *file) {
    char p[4096];
    snprintf(p, sizeof p, "%s.sync", file);
    int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return fail(p);
    if (write_mib(fd, 4) != 0) return 1;
    if (io_line("sync0") != 0) return 1;
    if (fsync(fd) != 0) return fail("fsync");
    if (io_line("fsync") != 0) return 1;
    if (write_mib(fd, 1) != 0) return 1;
    if (fdatasync(fd) != 0) return fail("fdatasync");
    if (io_line("fdatasync") != 0) return 1;
    if (write_mib(fd, 1) != 0) return 1;
    if (syncfs(fd) != 0) return fail("syncfs");
    if (io_line("syncfs") != 0) return 1;
    if (write_mib(fd, 1) != 0) return 1;
    sync();
    if (io_line("sync") != 0) return 1;
    if (close(fd) != 0) return fail("close");
    if (unlink(p) != 0) return fail("unlink");
    return 0;
}

/* pax#849: metadata: DIRS directories of FILES files of 4 KiB each made, then
   every file but the first of each directory unlinked. */
static int phase_meta(const char *file, int ndirs, int nfiles) {
    char p[4096];
    snprintf(p, sizeof p, "%s.meta", file);
    if (mkdir(p, 0755) != 0) return fail(p);
    if (io_line("meta0") != 0) return 1;
    for (int d = 0; d < ndirs; d++) {
        char dp[4200];
        snprintf(dp, sizeof dp, "%s/d%03d", p, d);
        if (mkdir(dp, 0755) != 0) return fail(dp);
        for (int f = 0; f < nfiles; f++) {
            char fp[4300];
            snprintf(fp, sizeof fp, "%s/f%03d", dp, f);
            int fd = open(fp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
            if (fd < 0) return fail(fp);
            if (write(fd, buf, 4096) != 4096) { close(fd); return fail("write"); }
            if (close(fd) != 0) return fail("close");
        }
    }
    if (io_line("made") != 0) return 1;
    for (int d = 0; d < ndirs; d++) {
        for (int f = 1; f < nfiles; f++) {
            char fp[4300];
            snprintf(fp, sizeof fp, "%s/d%03d/f%03d", p, d, f);
            if (unlink(fp) != 0) return fail(fp);
        }
    }
    if (io_line("meta") != 0) return 1;
    return 0;
}

/* pax#849: data and metadata left dirty, then SECS seconds of sleep: the
   flusher's turns alone. */
static int phase_flusher(const char *file, int secs) {
    char p[4096];
    snprintf(p, sizeof p, "%s.flush", file);
    if (mkdir(p, 0755) != 0) return fail(p);
    for (int f = 0; f < 16; f++) {
        char fp[4200];
        snprintf(fp, sizeof fp, "%s/f%03d", p, f);
        int fd = open(fp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd < 0) return fail(fp);
        if (write_mib(fd, f == 0 ? 1 : 0) != 0) return 1;
        if (write(fd, buf, 4096) != 4096) { close(fd); return fail("write"); }
        if (close(fd) != 0) return fail("close");
    }
    if (io_line("flusher0") != 0) return 1;
    struct timespec t = {secs, 0};
    while (nanosleep(&t, &t) != 0) {
        if (errno != EINTR) return fail("nanosleep");
    }
    if (io_line("flusher") != 0) return 1;
    return 0;
}

/* pax#849: raw I/O on block device DEV: 4 MiB written in 64 KiB pwrites
   from offset 0 and 1000 bytes at 4 MiB + 100 (partial sectors, read
   first), then all of it read back and compared. */
static int phase_raw(const char *dev) {
    static char back[65536];
    int fd = open(dev, O_RDWR);
    if (fd < 0) return fail(dev);
    if (io_line("raw0") != 0) return 1;
    long differ = 0;
    for (int pass = 0; pass < 2; pass++) {
        for (long k = 0; k <= 64; k++) {
            size_t len = k < 64 ? sizeof buf : 1000;
            off_t at = k < 64 ? (off_t)k * (off_t)sizeof buf : (off_t)(4 << 20) + 100;
            for (size_t i = 0; i < len; i++) buf[i] = (char)(k * 7 + i % 251);
            if (pass == 0) {
                if (pwrite(fd, buf, len, at) != (ssize_t)len) { close(fd); return fail("pwrite"); }
            } else {
                if (pread(fd, back, len, at) != (ssize_t)len) { close(fd); return fail("pread"); }
                if (memcmp(back, buf, len) != 0) differ++;
            }
        }
    }
    if (close(fd) != 0) return fail("close");
    printf("klock: raw wrote %ld bytes, read them back, %ld pieces differ\n", 64L * 65536 + 1000, differ);
    if (io_line("raw") != 0) return 1;
    return 0;
}

/* Two single calls, not loops: short counts and unexpected offset changes
   are failures. Both ranges skip the executable's header, entry and tail. */
static int phase_large(const char *path) {
    const size_t size = (4U << 20) + 37;
    unsigned char *data = malloc(size);
    if (!data) return fail("malloc");
    int fd = open(path, O_RDONLY);
    if (fd < 0) return fail(path);
    for (int p = 0; p < 2; p++) {
        off_t pos = ((p ? 10 : 4) << 20) + 123;
        const char *name = p ? "pread" : "read";
        off_t start = p ? 19 : pos;
        if (lseek(fd, start, SEEK_SET) != start) return fail("lseek");
        memset(data, 0, size);
        if (io_line(p ? "pread0" : "read0")) return 1;
        ssize_t n = p ? pread(fd, data, size, pos) : read(fd, data, size);
        if (n < 0) return fail(name);
        if (io_line(name)) return 1;
        off_t end = lseek(fd, 0, SEEK_CUR);
        uint32_t a = 1, b = 0;
        for (ssize_t i = 0; i < n; i++) {
            a = (a + data[i]) % 65521;
            b = (b + a) % 65521;
        }
        printf("klock: large %s count %zd offset %lld adler %08x\n", name, n, (long long)end, (b << 16) | a);
    }
    free(data);
    return close(fd) == 0 ? 0 : fail("close");
}

/* pax#957: the witness's writer: a buffer needed every few microseconds for
   SECS seconds, so whenever the flusher's ordered run is in the disk's chain
   (each FLUSH held by the test build) the writer meets it. */
static int hold(const char *dir, long secs) {
    if (mkdir(dir, 0755) != 0) return fail(dir);
    for (size_t i = 0; i < sizeof buf; i++) buf[i] = (char)('a' + i % 26);
    if (io_line("hold0") != 0) return 1;
    char prev[4200] = "";
    long files = 0;
    long long t0 = now_ms();
    while (now_ms() - t0 < secs * 1000) {
        char fp[4200];
        snprintf(fp, sizeof fp, "%s/f%06ld", dir, files);
        int fd = open(fp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd < 0) return fail(fp);
        for (int k = 0; k < 64; k++) {
            if (write(fd, buf, sizeof buf) != (ssize_t)sizeof buf) { close(fd); return fail("write"); }
        }
        if (close(fd) != 0) return fail("close");
        if (prev[0] && unlink(prev) != 0) return fail(prev);
        snprintf(prev, sizeof prev, "%s", fp);
        files++;
    }
    printf("hold: wrote %ld MiB in %ld files in %lld ms\n", files * 4, files, now_ms() - t0);
    if (io_line("hold") != 0) return 1;
    printf("hold: end\n");
    return 0;
}

static int klock(const char *file, long mib, long rounds, const char *small, const char *big, long execs, const char *phases,
                 const char *dev) {
    if (io_line("start") != 0) return 1;
    for (size_t i = 0; i < sizeof buf; i++) buf[i] = (char)('a' + i % 26);
    long long t0 = now_ms();
    for (long r = 0; r < rounds; r++) {
        int fd = open(file, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd < 0) return fail(file);
        for (long k = 0; k < mib * 16; k++) {
            if (write(fd, buf, sizeof buf) != (ssize_t)sizeof buf) return fail("write");
        }
        if (close(fd) != 0) return fail("close");
        if (unlink(file) != 0) return fail("unlink");
    }
    printf("klock: wrote %ld x %ld MiB in %lld ms\n", rounds, mib, now_ms() - t0);
    if (io_line("write") != 0) return 1;
    if (exec_sample(small, "small", execs) || exec_sample(big, "exec", execs)) return 1;
    if (coherent(small)) return 1;
    /* pax#849: the paths F1 left under the kernel lock, each phase asked for in PHASES */
    if (strstr(phases, "sync") && phase_sync(file) != 0) return 1;
    if (strstr(phases, "meta") && phase_meta(file, 128, 2) != 0) return 1;
    if (strstr(phases, "flusher") && phase_flusher(file, 12) != 0) return 1;
    if (strstr(phases, "raw") && phase_raw(dev) != 0) return 1;
    if (strstr(phases, "large") && phase_large(big) != 0) return 1;
    for (size_t i = 0; i < sizeof buf; i++) buf[i] = (char)('a' + i % 26);
    printf("klock: end\n");
    return 0;
}

/* pax#957's wait record: the TSC around each call timed (tests/mpx6-ext2-cache.d/waitrec.py). */
#define WR_ROUNDS 6
#define WR_GAP_MS 50
#define WR_GAPS 64

static uint64_t tsc(void) {
    uint32_t lo, hi;
    __asm__ volatile("lfence\n\trdtsc\n\tlfence" : "=a"(lo), "=d"(hi) : : "memory");
    return ((uint64_t)hi << 32) | lo;
}

static void sleep_ms(long ms) {
    struct timespec t = {ms / 1000, (ms % 1000) * 1000000L};
    while (nanosleep(&t, &t) != 0 && errno == EINTR) {
    }
}

/* /proc/pax-diskwait read until its books line says `more 0`, each line printed as read. */
static int wr_records(void) {
    static char text[16384];
    for (int k = 0; k < 64; k++) {
        int fd = open("/proc/pax-diskwait", O_RDONLY);
        if (fd < 0) {
            printf("waitrec: no /proc/pax-diskwait (%s)\n", strerrorname_np(errno) ? strerrorname_np(errno) : "?");
            return 0;
        }
        size_t n = 0;
        for (;;) {
            ssize_t r = read(fd, text + n, sizeof text - 1 - n);
            if (r < 0) { close(fd); return fail("read /proc/pax-diskwait"); }
            if (r == 0 || n + (size_t)r == sizeof text - 1) { n += (size_t)(r > 0 ? r : 0); break; }
            n += (size_t)r;
        }
        close(fd);
        text[n] = 0;
        fputs(text, stdout);
        if (n == 0 || text[n - 1] != '\n') putchar('\n');
        if (strstr(text, " more 0\n") || (n >= 7 && strcmp(text + n - 7, " more 0") == 0)) return 0;
    }
    printf("waitrec: /proc/pax-diskwait still had more after 64 reads\n");
    return 0;
}

static int wr_stat(const char *dir, int d, uint64_t *u0, uint64_t *u1) {
    char path[4200];
    struct stat st;
    snprintf(path, sizeof path, "%s/d%04d/f", dir, d);
    *u0 = tsc();
    int r = stat(path, &st);
    *u1 = tsc();
    if (r != 0) return fail(path);
    return 0;
}

/* A child that writes 4 KiB to FILE, says so on the pipe and fsyncs it: pid, or -1. */
static pid_t wr_fsync_child(const char *file, int *ready) {
    int p[2];
    if (pipe(p) != 0) return -1;
    pid_t c = fork();
    if (c < 0) return -1;
    if (c == 0) {
        close(p[0]);
        int fd = open(file, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd < 0) _exit(2);
        if (write(fd, buf, 4096) != 4096) _exit(3);
        char x = 'r';
        if (write(p[1], &x, 1) != 1) _exit(4);
        if (fsync(fd) != 0) _exit(5);
        close(fd);
        _exit(0);
    }
    close(p[1]);
    *ready = p[0];
    return c;
}

static int wr_reaped(pid_t c, const char *what) {
    int st = 0;
    if (waitpid(c, &st, 0) != c) return fail(what);
    if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) {
        fprintf(stderr, "churn: %s: child status %d\n", what, st);
        return 1;
    }
    return 0;
}

static int waitrec(const char *mode, const char *dir) {
    int flush = strcmp(mode, "flush") == 0;
    if (!flush && strcmp(mode, "read") != 0) { fprintf(stderr, "churn: waitrec flush|read\n"); return 2; }
    for (size_t i = 0; i < sizeof buf; i++) buf[i] = (char)('a' + i % 26);
    printf("waitrec: prober %d\n", (int)getpid());
    long long a = now_ms();
    uint64_t h0 = tsc();
    while (now_ms() - a < 200) {
    }
    uint64_t hz = (tsc() - h0) * 1000 / (uint64_t)(now_ms() - a);
    printf("waitrec: hz %llu (the TSC over 200 ms of CLOCK_MONOTONIC)\n", (unsigned long long)hz);
    if (io_line("wr-start") != 0) return 1;
    int d = 0;
    if (!flush) {
        for (int i = 0; i < WR_ROUNDS; i++) {
            uint64_t u0, u1;
            if (wr_stat(dir, d++, &u0, &u1) != 0) return 1;
            printf("waitrec: read %d u0 %llu u1 %llu\n", i, (unsigned long long)u0, (unsigned long long)u1);
            sleep_ms(50);
        }
        if (wr_records() != 0) return 1;
    } else {
        for (int i = 0; i < WR_ROUNDS; i++) {
            char file[64];
            snprintf(file, sizeof file, "/mnt/wb%d", i);
            int ready = -1;
            pid_t c = wr_fsync_child(file, &ready);
            if (c < 0) return fail("fork");
            char x;
            if (read(ready, &x, 1) != 1) { close(ready); return fail("read the child's pipe"); }
            close(ready);
            sleep_ms(60);
            uint64_t u0, u1;
            if (wr_stat(dir, d++, &u0, &u1) != 0) return 1;
            printf("waitrec: behind %d u0 %llu u1 %llu child %d\n", i, (unsigned long long)u0, (unsigned long long)u1,
                   (int)c);
            if (wr_reaped(c, "the fsync child") != 0) return 1;
            sleep_ms(200);
        }
        if (wr_records() != 0) return 1;
        uint64_t gap = hz / 1000 * WR_GAP_MS;
        pid_t w = fork();
        if (w < 0) return fail("fork");
        if (w == 0) {
            for (int r = 0; r < 3; r++) {
                int fd = open("/mnt/wh", O_WRONLY | O_CREAT | O_TRUNC, 0644);
                if (fd < 0) _exit(2);
                if (write(fd, buf, sizeof buf) != (ssize_t)sizeof buf) _exit(3);
                if (fsync(fd) != 0) _exit(4);
                close(fd);
            }
            _exit(0);
        }
        static uint64_t g0[WR_GAPS], g1[WR_GAPS];
        int gaps = 0, more = 0;
        long long t0 = now_ms();
        uint64_t check = tsc();
        int st = 0;
        for (;;) {
            uint64_t u0 = tsc();
            (void)getppid();
            uint64_t u1 = tsc();
            if (u1 - u0 >= gap) {
                if (gaps < WR_GAPS) { g0[gaps] = u0; g1[gaps] = u1; gaps++; } else more++;
            }
            if (u1 - check >= hz / 100) {
                check = u1;
                pid_t r = waitpid(w, &st, WNOHANG);
                if (r == w) break;
                if (r < 0) return fail("waitpid the writer");
                if (now_ms() - t0 > 60000) { fprintf(stderr, "churn: the writer ran 60 s\n"); return 1; }
            }
        }
        if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) { fprintf(stderr, "churn: the writer: status %d\n", st); return 1; }
        for (int i = 0; i < gaps; i++)
            printf("waitrec: holder %d u0 %llu u1 %llu writer %d\n", i, (unsigned long long)g0[i],
                   (unsigned long long)g1[i], (int)w);
        printf("waitrec: holder gaps %d more %d in %lld ms\n", gaps, more, now_ms() - t0);
        if (wr_records() != 0) return 1;
    }
    if (io_line("wr-end") != 0) return 1;
    printf("waitrec: end\n");
    return 0;
}

static ssize_t from_start(int fd, void *b, size_t n) {
    return lseek(fd, 0, SEEK_SET) == 0 ? read(fd, b, n) : -1;
}

/* `churn fetch`: one warming read, then N reads of the same 128 bytes, each held to the first; `churn fetchread`
   (`locked`): the N by lseek and read(2). */
static int fetch(const char *path, long n, int locked) {
    char first[128], again[128];
    int fd = open(path, O_RDONLY);
    if (fd < 0) return fail("fetch: open");
    ssize_t b = pread(fd, first, sizeof first, 0);
    if (b <= 0) return fail("fetch: the first read");
    long diff = 0;
    long long t0 = now_ms();
    for (long i = 0; i < n; i++) {
        ssize_t r = locked ? from_start(fd, again, sizeof again) : pread(fd, again, sizeof again, 0);
        if (r != b || memcmp(again, first, (size_t)b) != 0) diff++;
    }
    long long ms = now_ms() - t0;
    close(fd);
    printf("fetch: %ld reads of %zd bytes, %ld different in %lld ms\n", n, b, diff, ms);
    printf("fetch: end\n");
    return diff != 0;
}

/* `churn fetchfault`: a warming read, sync(2), then two more reads of the same 128 bytes, each answer printed. The
   first two by lseek and read(2): a small pread64 of a page in memory may be answered before the kernel lock, where
   neither the inode nor the test build's fault is met. The last by pread64, with that page still in memory and the
   inode's block failed: the answer before the lock must refuse it, and the locked one must say EIO. */
static int fetchfault(const char *path) {
    char first[128], again[128];
    int fd = open(path, O_RDONLY);
    if (fd < 0) return fail("fetchfault: open");
    ssize_t b = from_start(fd, first, sizeof first);
    if (b <= 0) return fail("fetchfault: the first read");
    sync();
    errno = 0;
    ssize_t r2 = from_start(fd, again, sizeof again);
    int e2 = r2 < 0 ? errno : 0;
    int same = r2 == b && memcmp(again, first, (size_t)b) == 0;
    errno = 0;
    ssize_t r3 = pread(fd, again, sizeof again, 0);
    int e3 = r3 < 0 ? errno : 0;
    close(fd);
    printf("fetchfault: first %zd, second %zd errno %d same %d, third %zd errno %d\n", b, r2, e2, same, r3, e3);
    printf("fetchfault: end\n");
    return 0;
}

/* `churn fetchstat`: two times set apart, one fstat and one statx (their fields printed), then NF fstats and NX statx
   calls more, each answer held to the first. */
static int fetchstat(const char *path, long nf, long nx) {
    struct stat s0, s;
    struct statx x0, x;
    const struct timespec times[2] = {{1600000000, 111111111}, {1650000000, 222222222}};
    int fd = open(path, O_RDONLY);
    if (fd < 0) return fail("fetchstat: open");
    if (futimens(fd, times) != 0) return fail("fetchstat: futimens");
    if (fstat(fd, &s0) != 0) return fail("fetchstat: the first fstat");
    if (statx(fd, "", AT_EMPTY_PATH, STATX_BASIC_STATS | STATX_BTIME, &x0) != 0) return fail("fetchstat: the first statx");
    long df = 0, dx = 0;
    long long t0 = now_ms();
    for (long i = 0; i < nf; i++) {
        if (fstat(fd, &s) != 0 || memcmp(&s, &s0, sizeof s) != 0) df++;
    }
    long long t1 = now_ms();
    for (long i = 0; i < nx; i++) {
        if (statx(fd, "", AT_EMPTY_PATH, STATX_BASIC_STATS | STATX_BTIME, &x) != 0 || memcmp(&x, &x0, sizeof x) != 0) dx++;
    }
    long long t2 = now_ms();
    close(fd);
    printf("fetchstat: fstat %ld calls, %ld different in %lld ms; statx %ld calls, %ld different in %lld ms\n", nf, df,
           t1 - t0, nx, dx, t2 - t1);
    printf("fetchstat: fstat ino %llu mode %o nlink %llu uid %u gid %u size %lld blocks %lld atime %lld.%09ld mtime "
           "%lld.%09ld ctime %lld.%09ld\n", (unsigned long long)s0.st_ino, (unsigned)s0.st_mode,
           (unsigned long long)s0.st_nlink, (unsigned)s0.st_uid, (unsigned)s0.st_gid, (long long)s0.st_size,
           (long long)s0.st_blocks, (long long)s0.st_atim.tv_sec, (long)s0.st_atim.tv_nsec,
           (long long)s0.st_mtim.tv_sec, (long)s0.st_mtim.tv_nsec, (long long)s0.st_ctim.tv_sec,
           (long)s0.st_ctim.tv_nsec);
    printf("fetchstat: statx ino %llu mode %o nlink %u uid %u gid %u size %llu blocks %llu atime %lld.%09u mtime "
           "%lld.%09u ctime %lld.%09u btime %lld.%09u\n", (unsigned long long)x0.stx_ino, (unsigned)x0.stx_mode,
           (unsigned)x0.stx_nlink, (unsigned)x0.stx_uid, (unsigned)x0.stx_gid, (unsigned long long)x0.stx_size,
           (unsigned long long)x0.stx_blocks, (long long)x0.stx_atime.tv_sec, (unsigned)x0.stx_atime.tv_nsec,
           (long long)x0.stx_mtime.tv_sec, (unsigned)x0.stx_mtime.tv_nsec, (long long)x0.stx_ctime.tv_sec,
           (unsigned)x0.stx_ctime.tv_nsec, (long long)x0.stx_btime.tv_sec, (unsigned)x0.stx_btime.tv_nsec);
    printf("fetchstat: end\n");
    return df != 0 || dx != 0;
}

/* px261: the lines of FILE (/proc/NAME) at POINT, each printed as `iocount: POINT <the line>`: those that begin `io`
   (`all` 0) or every line (`all` 1); then `iosrc: POINT NAME NAMES`, each printed line's first word by commas (`-` for
   none). With `absent_ok`, a missing file is said as `iosrc: POINT NAME absent`. */
static int io_file(const char *name, const char *point, int all, int absent_ok) {
    static char text[65536];
    static char names[4096];
    char path[64];
    snprintf(path, sizeof path, "/proc/%s", name);
    int fd = open(path, O_RDONLY);
    if (fd < 0 && absent_ok && errno == ENOENT) {
        printf("iosrc: %s %s absent\n", point, name);
        return 0;
    }
    if (fd < 0) return fail(path);
    size_t n = 0;
    for (;;) {
        ssize_t k = read(fd, text + n, sizeof text - 1 - n);
        if (k < 0) { close(fd); return fail(path); }
        if (k == 0) break;
        n += (size_t)k;
        if (n == sizeof text - 1) break;
    }
    close(fd);
    text[n] = 0;
    size_t used = 0, bytes = n;
    unsigned cpus = 0;
    unsigned long more = 0;
    names[0] = 0;
    char *at = text;
    while (*at) {
        char *end = strchr(at, '\n');
        if (end) *end = 0;
        if (all ? at[0] != 0 : (at[0] == 'i' && at[1] == 'o' && (at[2] == ' ' || at[2] == '-'))) {
            printf("iocount: %s %s\n", point, at);
            size_t w = strcspn(at, " ");
            if (used + w + 2 < sizeof names) {
                if (used) names[used++] = ',';
                memcpy(names + used, at, w);
                used += w;
                names[used] = 0;
            }
        }
        if (strncmp(at, "cpu ", 4) == 0) cpus++;
        if (strncmp(at, "more ", 5) == 0) more = strtoul(at + 5, NULL, 10);
        if (!end) break;
        at = end + 1;
    }
    printf("iosrc: %s %s %s\n", point, name, used ? names : "-");
    if (!all) printf("iopage: %s %s bytes %zu cpu %u more %lu\n", point, name, bytes, cpus, more);
    return 0;
}

/* px261: the counters at POINT: /proc/pax-cpus' `io` lines (none once they moved to /proc/pax-io), then every line of
   /proc/pax-io (which a kernel before it lacks: said, not failed). */
static int io_all(const char *point) {
    if (io_file("pax-cpus", point, 0, 0) != 0) return 1;
    return io_file("pax-io", point, 1, 1);
}

static unsigned char cold_byte(unsigned long long i) { return (unsigned char)((i * 131 + (i >> 12) * 7) & 0xff); }
static unsigned char aw_byte(unsigned long long i) { return (unsigned char)(((i * 29 + (i >> 16)) & 0xff) ^ 0x5a); }

/* px261: `n` bytes of block device `fd` at `at`, one pread. */
static int raw_read(int fd, size_t n, off_t at) {
    static char back[1 << 17];
    if (n > sizeof back) { fprintf(stderr, "churn: a raw read of %zu bytes\n", n); return 1; }
    if (pread(fd, back, n, at) != (ssize_t)n) return fail("pread the device");
    return 0;
}

/* px261: file `path` read to its end in reads of `step` bytes, each byte held to `want`: how many differ, or -1. */
static long long read_check(const char *path, size_t step, unsigned char (*want)(unsigned long long),
                            unsigned long long *total) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) { fail(path); return -1; }
    unsigned long long at = 0;
    long long differ = 0;
    for (;;) {
        ssize_t k = read(fd, buf, step);
        if (k < 0) { close(fd); fail("read"); return -1; }
        if (k == 0) break;
        for (ssize_t i = 0; i < k; i++)
            if ((unsigned char)buf[i] != want(at + (unsigned long long)i)) differ++;
        at += (unsigned long long)k;
    }
    close(fd);
    *total = at;
    return differ;
}

/* The memory books at POINT: `mem: POINT NAME kB ...`, each of /proc/meminfo's lines named here, `absent` for one it
   lacks. */
static int mem_at(const char *point) {
    static const char *const want[] = { "MemFree", "Buffers", "Cached", "SwapTotal", "SwapFree", "SReclaimable" };
    char text[8192];
    int fd = open("/proc/meminfo", O_RDONLY);
    if (fd < 0) return fail("/proc/meminfo");
    ssize_t n = read(fd, text + 1, sizeof text - 2);
    close(fd);
    if (n <= 0) return fail("read /proc/meminfo");
    text[0] = '\n';
    text[n + 1] = 0;
    printf("mem: %s", point);
    for (size_t i = 0; i < sizeof want / sizeof want[0]; i++) {
        char key[32];
        unsigned long kb;
        snprintf(key, sizeof key, "\n%s:", want[i]);
        char *at = strstr(text, key);
        if (at && sscanf(at + strlen(key), " %lu kB", &kb) == 1) printf(" %s %lu", want[i], kb);
        else printf(" %s absent", want[i]);
    }
    printf("\n");
    return 0;
}

/* 8 MiB written to a file of the memory tree, then the file removed: `mem0`, `mem1`, `mem2`. */
static int mem_file(void) {
    static const char path[] = "/mem-file";
    if (mem_at("mem0") != 0) return 1;
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return fail(path);
    memset(buf, 0x6d, sizeof buf);
    for (size_t at = 0; at < (8U << 20); at += sizeof buf)
        if (write(fd, buf, sizeof buf) != (ssize_t)sizeof buf) { close(fd); return fail("write"); }
    if (close(fd) != 0) return fail("close");
    if (mem_at("mem1") != 0) return 1;
    if (unlink(path) != 0) return fail("unlink");
    return mem_at("mem2");
}

static int iocount(const char *mnt, const char *dev) {
    char cold[256], aw[256];
    if (snprintf(cold, sizeof cold, "%s/cold", mnt) >= (int)sizeof cold ||
        snprintf(aw, sizeof aw, "%s/aw", mnt) >= (int)sizeof aw) { fprintf(stderr, "churn: MNT too long\n"); return 2; }
    if (io_all("start") != 0) return 1;
    int fd = open(dev, O_RDONLY);
    if (fd < 0) return fail(dev);
    static const size_t sizes[5] = { 4096, 8192, 12288, 65536, 131072 };
    if (io_all("hist0") != 0) return 1;
    for (int i = 0; i < 5; i++)
        if (raw_read(fd, sizes[i], (off_t)(8 + i) << 20) != 0) return 1;
    if (io_all("hist") != 0) return 1;
    if (io_all("rr0") != 0) return 1;
    if (raw_read(fd, 32768, (off_t)16 << 20) != 0) return 1;
    if (io_all("rr1") != 0) return 1;
    if (raw_read(fd, 32768, (off_t)16 << 20) != 0) return 1;
    if (io_all("rr2") != 0) return 1;
    if (close(fd) != 0) return fail("close the device");
    if (io_all("cold0") != 0 || mem_at("cold0") != 0) return 1;
    unsigned long long total = 0;
    long long differ = read_check(cold, 4096, cold_byte, &total);
    if (differ < 0) return 1;
    printf("iocount: cold %llu bytes, %lld differ\n", total, differ);
    if (io_all("cold") != 0 || mem_at("cold") != 0) return 1;
    fd = open(aw, O_WRONLY | O_CREAT | O_EXCL, 0644);
    if (fd < 0) return fail(aw);
    for (unsigned long long at = 0; at < (4ULL << 20); at += sizeof buf) {
        for (size_t i = 0; i < sizeof buf; i++) buf[i] = (char)aw_byte(at + i);
        if (write(fd, buf, sizeof buf) != (ssize_t)sizeof buf) { close(fd); return fail("write"); }
    }
    if (fsync(fd) != 0) { close(fd); return fail("fsync"); }
    if (close(fd) != 0) return fail("close");
    if (io_all("aw0") != 0 || mem_at("aw0") != 0) return 1;
    differ = read_check(aw, sizeof buf, aw_byte, &total);
    if (differ < 0) return 1;
    printf("iocount: aw %llu bytes, %lld differ\n", total, differ);
    if (io_all("aw") != 0 || mem_at("aw") != 0) return 1;
    sync();
    if (io_all("end") != 0) return 1;
    if (mem_file() != 0) return 1;
    printf("iocount: end\n");
    return 0;
}

/* `churn readcoh`: whether a read's answer and its access time move when its time stamp says. */
static int read_moved(int fd, char *buf) {
    struct stat a, b;
    if (fstat(fd, &a) != 0) return -1;
    if (pread(fd, buf, 16, 0) != 16) return -1;
    if (fstat(fd, &b) != 0) return -1;
    return a.st_atim.tv_sec != b.st_atim.tv_sec || a.st_atim.tv_nsec != b.st_atim.tv_nsec;
}

/* `churn readcoh`: the size a read sees after each change of it, then relatime's answer around reads. */
static int read_coherent(const char *dir) {
    char path[256], buf[256], want[256], page[4096];
    snprintf(path, sizeof path, "%s/readcoh", dir);
    int fd = open(path, O_RDWR | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return fail("readcoh: open");
    memset(page, 'a', sizeof page);
    if (pwrite(fd, page, sizeof page, 0) != (ssize_t)sizeof page) return fail("readcoh: the first write");
    ssize_t r = pread(fd, buf, 128, 0);
    printf("readcoh: size first got %zd ok %d\n", r, r == 128 && memcmp(buf, page, 128) == 0);
    memset(want, 'b', 100);
    usleep(20000);
    if (pwrite(fd, want, 100, 4096) != 100) return fail("readcoh: the write past the end");
    r = pread(fd, buf, 200, 4096);
    printf("readcoh: size extend got %zd ok %d\n", r, r == 100 && memcmp(buf, want, 100) == 0);
    usleep(20000);
    if (ftruncate(fd, 2048) != 0) return fail("readcoh: the shorter truncate");
    r = pread(fd, buf, 128, 2048);
    printf("readcoh: size shrink got %zd ok %d\n", r, r == 0);
    r = pread(fd, buf, 128, 1920);
    printf("readcoh: size before-end got %zd ok %d\n", r, r == 128 && memcmp(buf, page, 128) == 0);
    usleep(20000);
    if (ftruncate(fd, 8192) != 0) return fail("readcoh: the longer truncate");
    r = pread(fd, buf, 128, 4096);
    memset(want, 0, 128);
    printf("readcoh: size grow got %zd ok %d\n", r, r == 128 && memcmp(buf, want, 128) == 0);
    usleep(20000);
    if (pwrite(fd, page, 16, 0) != 16) return fail("readcoh: the write before the access legs");
    printf("readcoh: atime after-write moved %d\n", read_moved(fd, buf));
    printf("readcoh: atime second-read moved %d\n", read_moved(fd, buf));
    struct timespec now, ts[2];
    clock_gettime(CLOCK_REALTIME, &now);
    ts[0] = now;
    ts[0].tv_sec += 1000;
    ts[1].tv_sec = 0;
    ts[1].tv_nsec = UTIME_OMIT;
    if (futimens(fd, ts) != 0) return fail("readcoh: the access time set ahead");
    printf("readcoh: atime set-ahead moved %d\n", read_moved(fd, buf));
    struct stat s;
    if (fstat(fd, &s) != 0) return fail("readcoh: fstat");
    ts[0] = s.st_mtim;
    ts[0].tv_sec -= 100;
    ts[1].tv_sec = 0;
    ts[1].tv_nsec = UTIME_OMIT;
    if (futimens(fd, ts) != 0) return fail("readcoh: the access time set behind");
    printf("readcoh: atime set-behind moved %d\n", read_moved(fd, buf));
    clock_gettime(CLOCK_REALTIME, &now);
    ts[1] = now;
    ts[1].tv_sec -= 1000;
    ts[0] = ts[1];
    ts[0].tv_sec += 50;
    if (futimens(fd, ts) != 0) return fail("readcoh: the times set before the change time");
    printf("readcoh: atime ctime-due moved %d\n", read_moved(fd, buf));
    close(fd);
    printf("readcoh: end\n");
    return 0;
}

/* `churn readro`: the reads answered before the kernel lock so far (/proc/pax-cpus), or -1. */
static long long reads_answered(void) {
    static char text[8192];
    int fd = open("/proc/pax-cpus", O_RDONLY);
    if (fd < 0) return -1;
    ssize_t n = read(fd, text, sizeof text - 1);
    close(fd);
    if (n <= 0) return -1;
    text[n] = 0;
    long long v = -1;
    char *at = strstr(text, "\nreads answered ");
    return at && sscanf(at, "\nreads answered %lld", &v) == 1 ? v : -1;
}

/* `churn readro`: small reads of a file on a volume mounted read-only, then of the same file once it is read-write. */
static int read_only_reads(const char *mnt) {
    static const char *name[2] = { "due", "ahead" };
    enum { READS = 1000 };
    char path[2][256], page[4096], got[16];
    int fd[2];
    memset(page, 'r', sizeof page);
    for (int i = 0; i < 2; i++) {
        snprintf(path[i], sizeof path[i], "%s/readro-%s", mnt, name[i]);
        int f = open(path[i], O_WRONLY | O_CREAT | O_EXCL, 0644);
        if (f < 0) return fail("readro: make");
        if (write(f, page, sizeof page) != (ssize_t)sizeof page) return fail("readro: write");
        if (i == 1) {
            struct timespec ts[2] = { { 0, 0 }, { 0, UTIME_OMIT } };
            clock_gettime(CLOCK_REALTIME, &ts[0]);
            ts[0].tv_sec += 1000;
            if (futimens(f, ts) != 0) return fail("readro: the access time set ahead");
        }
        if (close(f) != 0) return fail("readro: close");
    }
    if (mount(NULL, mnt, NULL, MS_REMOUNT | MS_RDONLY, NULL) != 0) return fail("readro: remount read-only");
    for (int i = 0; i < 2; i++) {
        struct stat a, b;
        fd[i] = open(path[i], O_RDONLY);
        if (fd[i] < 0) return fail("readro: open");
        if (fstat(fd[i], &a) != 0) return fail("readro: fstat");
        if (pread(fd[i], got, sizeof got, 0) != (ssize_t)sizeof got) return fail("readro: the first read");
        long long before = reads_answered();
        for (int k = 0; k < READS; k++)
            if (pread(fd[i], got, sizeof got, 0) != (ssize_t)sizeof got || got[0] != 'r') return fail("readro: read");
        long long after = reads_answered();
        if (before < 0 || after < 0) return fail("readro: /proc/pax-cpus' reads line");
        if (fstat(fd[i], &b) != 0) return fail("readro: fstat");
        printf("readro: %s answered %lld of %d moved %d\n", name[i], after - before, (int)READS,
               a.st_atim.tv_sec != b.st_atim.tv_sec || a.st_atim.tv_nsec != b.st_atim.tv_nsec);
    }
    if (mount(NULL, mnt, NULL, MS_REMOUNT, NULL) != 0) return fail("readro: remount read-write");
    usleep(20000); /* file times go by ticks of 10 ms: within one the due read would store the time that is there */
    printf("readro: remount due moved %d\n", read_moved(fd[0], got));
    printf("readro: remount second moved %d\n", read_moved(fd[0], got));
    printf("readro: remount ahead moved %d\n", read_moved(fd[1], got));
    close(fd[0]);
    close(fd[1]);
    printf("readro: end\n");
    return 0;
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc >= 8 && argc <= 10 && strcmp(argv[1], "klock") == 0) {
        return klock(argv[2], atol(argv[3]), atol(argv[4]), argv[5], argv[6], atol(argv[7]), argc >= 9 ? argv[8] : "",
                     argc >= 10 ? argv[9] : "");
    }
    if (argc == 4 && strcmp(argv[1], "hold") == 0) {
        return hold(argv[2], atol(argv[3]));
    }
    if (argc == 4 && strcmp(argv[1], "fetch") == 0) {
        return fetch(argv[2], atol(argv[3]), 0);
    }
    if (argc == 4 && strcmp(argv[1], "fetchread") == 0) {
        return fetch(argv[2], atol(argv[3]), 1);
    }
    if (argc == 3 && strcmp(argv[1], "fetchfault") == 0) {
        return fetchfault(argv[2]);
    }
    if (argc == 5 && strcmp(argv[1], "fetchstat") == 0) {
        return fetchstat(argv[2], atol(argv[3]), atol(argv[4]));
    }
    if (argc == 3 && strcmp(argv[1], "readcoh") == 0) {
        return read_coherent(argv[2]);
    }
    if (argc == 3 && strcmp(argv[1], "readro") == 0) {
        return read_only_reads(argv[2]);
    }
    if (argc == 4 && strcmp(argv[1], "waitrec") == 0) {
        return waitrec(argv[2], argv[3]);
    }
    if (argc == 4 && strcmp(argv[1], "iocount") == 0) {
        return iocount(argv[2], argv[3]);
    }
    if (argc == 8 && strcmp(argv[1], "copy") == 0) {
        return copies(argv[2], argv[3], argv[4], atol(argv[5]), atol(argv[6]), atoll(argv[7]));
    }
    if (argc == 8 && strcmp(argv[1], "untar") == 0) {
        return untar(argv[2], argv[3], argv[4], atol(argv[5]), atol(argv[6]), atoll(argv[7]));
    }
    if (argc >= 5 && strcmp(argv[1], "scene") == 0) {
        return scene(argv[2], argv[3], atol(argv[4]), argc >= 6 ? atol(argv[5]) : 0);
    }
    if (argc == 4 && strcmp(argv[1], "modes") == 0) {
        mode_t m = (mode_t)strtol(argv[3], NULL, 8);
        if (m == 0) { fprintf(stderr, "churn: a mode of 0\n"); return 2; }
        long long t0 = now_ms();
        if (walk(argv[2], m) != 0) return 1;
        printf("modes: %lld files to %o in %lld ms\n", changed, (unsigned)m, now_ms() - t0);
        sync();
        printf("modes: end\n");
        return 0;
    }
    fprintf(stderr, "usage: churn scene TREE LOG SECS [HOLD] | churn modes TREE MODE | "
                    "churn copy SRC OUT CALLS N DIRS BASE | churn untar BUSYBOX ARCHIVE OUT N DIRS BASE | "
                    "churn klock FILE MIB ROUNDS SMALL BIG EXECS [PHASES [DEV]] | churn hold DIR SECS | "
                    "churn waitrec flush|read DIR | churn fetch|fetchread FILE N | churn fetchfault FILE | "
                    "churn fetchstat FILE NF NX | churn iocount MNT DEV | "
                    "churn readcoh DIR | churn readro MNT\n");
    return 2;
}
