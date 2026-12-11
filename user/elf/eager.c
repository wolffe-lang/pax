/* eager -- what an eager anonymous mapping costs a page, and the kernel's own counts of the work behind it (pax#722;
 * tests/mpx6-eager, tools/mkeager).
 *
 * A freestanding static x86-64 program: raw Linux system calls and no C library, so one binary runs unchanged on PAX
 * and on Linux, and every count it reads is the kernel's alone. Every line is `EAGER <row> key=value ...`.
 *
 *   eager base            MemFree, VmPTE and whether /proc/pax-vm opens: the process at rest (a run list's first
 *                         and last line)
 *   eager count           each of three operations on 1 MiB of private anonymous read-write memory five times, with
 *                         /proc/pax-vm read just before and just after it: `map` (the mmap), `unmap` (the munmap of
 *                         a mapping never written) and `unmapw` (the munmap after one byte written in each page). A
 *                         row is each counter's least and greatest difference over the five, less the difference two
 *                         readings with nothing between them make (the reading's own work), so what is left is the
 *                         operation's. On a kernel without /proc/pax-vm: paxvm=0 and no counter.
 *   eager tables N        N rounds of a 1 MiB mapping at a fresh address, mapped and unmapped: VmPTE before and after
 *                         (what page tables the rounds left the process holding)
 *   eager split N ORDER   N timed rounds of each kind, after 50 untimed untouched rounds. A round maps 1 MiB, writes
 *                         one byte in each of its 256 pages (the touched kind only) and unmaps it, each part timed
 *                         with rdtsc. ORDER:
 *                           seq    N untouched rounds, then N touched
 *                           rev    N touched, then N untouched
 *                           alt    untouched and touched in turn, N of each
 *                           fixed  as seq, every mapping MAP_FIXED at the address the first one was given
 *                         VmPTE and MemFree before the rounds and after them.
 *   eager warm            write one byte in every page of 64 MiB mappings until MemFree is under 128 MiB, then of
 *                         4 MiB ones until it is under 24 MiB (or a mapping is refused), then unmap them all: every
 *                         frame the allocator can hand out written once, so a timed row after it reads frames the
 *                         machine has seen before. For a test machine's guest alone: it takes nearly all of memory.
 *   eager zero            every frame handed out dirty first, then mappings checked zero: 4 MiB mappings made, their
 *                         first and last eight bytes of each page written all ones, and unmapped, until twice
 *                         MemFree has gone through them (at most 4 GiB), so a page allocator that hands frames out
 *                         in any order has handed out every free frame dirty; then four 1 MiB mappings, every byte
 *                         read: none may be non-zero (pax#722's zeroing, whichever frames come back); then the
 *                         same read of a 1 MiB MAP_NORESERVE mapping (each page backed at its first touch) and of a
 *                         1 MiB PROT_NONE reservation made read-write by mprotect, the pages kernel/vm's map_zero
 *                         still backs since VM-PICK moved the eager mmap to alloc_zeroed's frames
 *   eager pick SELF       where a scripted run of mmaps lands, each address as its offset in pages below the first
 *                         mapping's top: anonymous mappings, a PROT_NONE reservation, munmaps, MAP_FIXED, a file
 *                         mapping (SELF, read-only) and a MAP_FIXED PROT_NONE reservation (pax#722's VM-PICK holds
 *                         the kernel's placement to what it was, address for address)
 *   eager scale           the cycles of a 128 MiB PROT_NONE mmap against a 64 KiB one, each the least of five after
 *                         one untimed (a placement search may cost its range's pages, or not)
 *   eager faults          after a munmap each page's read must fault: a mapping of 257 pages (more than a flush of
 *                         single pages covers) and one of 5, every page written first so the processor holds a
 *                         translation for each, then unmapped, then each page read once under a SIGSEGV handler that
 *                         steps the read over and checks the faulting address (pax#722's chunked flush must still
 *                         drop every translation). Reads only, so a translation left behind reads a freed frame and
 *                         never writes one; and no other row unmaps 257 or 5 pages, so a kernel made to keep these
 *                         two unmaps' translations keeps no other's
 *   eager keep            a page table that covers a range still to be backed is kept: in one 2 MiB page table's
 *                         span, a 1 MiB MAP_NORESERVE range below (backed on touch, untouched) and a 1 MiB mapping
 *                         above, every page written; the upper one unmapped, then the range's first page written:
 *                         VmPTE before, after the unmap and after the touch, and /proc/pax-vm's tables_freed across
 *                         the unmap (pax#722's table freeing; the MAP_NORESERVE range stands in for a charged one)
 *   eager keepstack       the same on a charged range: the stack exec made (on PAX its pages promised, each untouched
 *                         page's leaf marked promised in the page table). On a static stack of its own, so the exec
 *                         stack holds no page the program is using, the probe gives that stack's top 24 pages back
 *                         (MADV_DONTNEED: on PAX each becomes a promise again), writes the lowest of them, and
 *                         unmaps it with the three above it: the table, left holding promised leaves and nothing
 *                         present, must stay. VmPTE before, after the unmap and after a write to a promised page,
 *                         and tables_freed across the unmap; then the program ends from its own stack. The top is
 *                         AT_EXECFN's string's end plus eight bytes (the psABI's initial stack, on PAX and Linux)
 *   eager exec SELF N     N rounds of a vfork spawn, execve(SELF quit, 20 environment strings of 48 bytes, no
 *                         arguments past a 20-digit one) and wait4
 *   eager quit            exit 0 at once
 *
 * The rows:
 *   base                     memfree_kib, vmpte_kib, paxvm (1 when /proc/pax-vm opens), counters (lines read in it)
 *   count op=O               paxvm, reps, and each counter's least difference, by its own name
 *   countmax op=O            the same, the greatest
 *   tables                   rounds, refused, vmpte_before_kib, vmpte_after_kib, growth_kib, memfree_before_kib,
 *                            memfree_after_kib
 *   tsc                      the counter's rate against CLOCK_MONOTONIC over 200 ms
 *   vm order=O when=W        vmpte_kib, memfree_kib, paxvm
 *   split order=O kind=K     rounds, refused, pair/map/touch/unmap minimum and median (cycles a round)
 *   dec order=O kind=K part=P   the median of each tenth of the kind's rounds, in the order they ran (P map, unmap)
 *   warm                     pieces, mib, memfree before, lowest and after, cycles
 *   pick                     refused, then a b r c f d e g h i: each mapping's offset in pages below the first
 *                            mapping's top (a positive number: the page count below it)
 *   scale                    small_cycles, large_cycles (the least of five each), ratio_x100, refused
 *   zero                     memfree_kib, swept_mib, refused, checked_pages, nonzero_bytes, nonzero_pages,
 *                            first_bad (the first non-zero byte's offset in the four mappings, -1 for none),
 *                            lazy_pages, lazy_nonzero_bytes, mprotect_pages, mprotect_nonzero_bytes
 *   faults                   big_pages, big_faults, small_pages, small_faults (reads that faulted), misaddressed
 *                            (faults whose address was not the one read), refused
 *   keep                     paxvm, vmpte_before_kib, vmpte_unmapped_kib, vmpte_touched_kib, tables_freed (across the
 *                            unmap; -1 when /proc/pax-vm has no such counter), refused
 *   keepstack                the same fields, on the exec stack
 *   exec                     rounds, refused, cycles minimum, median and mean, exec_median, reap_median
 *
 * Written from the man pages of mmap(2), munmap(2), clone(2), execve(2), wait4(2), clock_gettime(2), open(2),
 * read(2), rt_sigaction(2), sigreturn(2), madvise(2), getauxval(3)'s AT_EXECFN, getcontext(3)'s ucontext and proc(5) (status's VmPTE, meminfo's MemFree),
 * and the x86-64 psABI's system call convention and initial stack. No kernel's or C library's source. */

typedef unsigned long u64;
typedef long i64;

void *memset(void *d, int c, unsigned long n) { unsigned char *p = d; while (n--) *p++ = (unsigned char)c; return d; }
void *memcpy(void *d, const void *s, unsigned long n) { unsigned char *p = d; const unsigned char *q = s; while (n--) *p++ = *q++; return d; }

static i64 sys6(i64 n, i64 a, i64 b, i64 c, i64 d, i64 e, i64 f) {
    i64 r;
    register i64 r10 __asm__("r10") = d;
    register i64 r8 __asm__("r8") = e;
    register i64 r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory");
    return r;
}
#define SYS(n, a, b, c) sys6(n, (i64)(a), (i64)(b), (i64)(c), 0, 0, 0)

enum { S_READ = 0, S_WRITE = 1, S_OPEN = 2, S_CLOSE = 3, S_MMAP = 9, S_MUNMAP = 11, S_RT_SIGACTION = 13,
       S_CLONE = 56, S_FORK = 57, S_EXECVE = 59, S_WAIT4 = 61, S_CLOCK_GETTIME = 228, S_EXIT_GROUP = 231 };
enum { S_MPROTECT = 10, S_MADVISE = 28 };
enum { PROT_RW = 3, MAP_PRIVATE = 2, MAP_FIXED = 0x10, MAP_ANON = 0x20, MAP_NORESERVE = 0x4000 };
enum { PROT_NONE = 0, PROT_READ = 1 };
enum { CLONE_VM = 0x100, CLONE_VFORK = 0x4000, SIGCHLD = 17 };
#define MIB (1UL << 20)
#define PAGE 4096UL
#define MAXR 4096UL
#define WARMUP 50UL

static int failed(i64 r) { return r < 0 && r > -4096; }

static u64 rdtsc(void) {
    unsigned lo, hi;
    __asm__ volatile("rdtsc" : "=a"(lo), "=d"(hi));
    return ((u64)hi << 32) | lo;
}

static u64 slen(const char *s) { u64 n = 0; while (s[n]) n++; return n; }
static char obuf[2048];
static u64 olen;
static void put(const char *s) { while (*s && olen < sizeof obuf - 1) obuf[olen++] = *s++; }
static void putu(u64 v) {
    char t[24];
    int i = 0;
    do { t[i++] = (char)('0' + v % 10); v /= 10; } while (v);
    while (i) { char c[2] = {t[--i], 0}; put(c); }
}
static void puti(i64 v) { if (v < 0) { put("-"); putu((u64)-v); } else putu((u64)v); }
static void kv(const char *k, i64 v) { put(" "); put(k); put("="); puti(v); }
static void kvs(const char *k, const char *v) { put(" "); put(k); put("="); put(v); }
static void begin(const char *row) { olen = 0; put("EAGER "); put(row); }
static void end(void) { put("\n"); SYS(S_WRITE, 1, obuf, olen); olen = 0; }
static void say(const char *s) { SYS(S_WRITE, 1, s, slen(s)); }

static u64 atou(const char *s) { u64 v = 0; while (*s >= '0' && *s <= '9') v = v * 10 + (u64)(*s++ - '0'); return v; }
static int same(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }

static void sort(u64 *v, u64 n) { for (u64 i = 1; i < n; i++) { u64 x = v[i], j = i; while (j > 0 && v[j - 1] > x) { v[j] = v[j - 1]; j--; } v[j] = x; } }
static u64 tmp[MAXR];
/* The median of v[lo..hi) (a copy is sorted; v keeps its order). */
static u64 median_of(const u64 *v, u64 lo, u64 hi) {
    if (hi <= lo) return 0;
    for (u64 i = lo; i < hi; i++) tmp[i - lo] = v[i];
    sort(tmp, hi - lo);
    return tmp[(hi - lo) / 2];
}
static u64 min_of(const u64 *v, u64 n) { u64 m = n ? v[0] : 0; for (u64 i = 1; i < n; i++) if (v[i] < m) m = v[i]; return m; }

/* --- /proc readings ----------------------------------------------------------------------------------------- */

static char fbuf[8192];
/* The whole file at path into fbuf (NUL-terminated): its length, or -1 when it does not open. */
static i64 slurp(const char *path) {
    i64 fd = SYS(S_OPEN, path, 0, 0);
    if (fd < 0) return -1;
    u64 n = 0;
    for (;;) {
        i64 r = SYS(S_READ, fd, fbuf + n, sizeof fbuf - 1 - n);
        if (r <= 0) break;
        n += (u64)r;
        if (n >= sizeof fbuf - 1) break;
    }
    SYS(S_CLOSE, fd, 0, 0);
    fbuf[n] = 0;
    return (i64)n;
}
/* The number after `key` (a line's start, e.g. "VmPTE:") in the file at path; -1 when absent or unreadable. */
static i64 proc_field(const char *path, const char *key) {
    i64 len = slurp(path);
    if (len < 0) return -1;
    u64 n = (u64)len, k = slen(key);
    for (u64 i = 0; i < n; i++) {
        if (i != 0 && fbuf[i - 1] != '\n') continue;
        u64 j = 0;
        while (j < k && fbuf[i + j] == key[j]) j++;
        if (j < k) continue;
        u64 p = i + k;
        while (fbuf[p] == ' ' || fbuf[p] == '\t') p++;
        if (fbuf[p] < '0' || fbuf[p] > '9') return -1;
        return (i64)atou(fbuf + p);
    }
    return -1;
}
static int opens(const char *path) {
    i64 fd = SYS(S_OPEN, path, 0, 0);
    if (fd < 0) return 0;
    SYS(S_CLOSE, fd, 0, 0);
    return 1;
}
static void row_vm(const char *order, const char *when) {
    i64 pte = proc_field("/proc/self/status", "VmPTE:");
    i64 fr = proc_field("/proc/meminfo", "MemFree:");
    begin("vm");
    kvs("order", order); kvs("when", when); kv("vmpte_kib", pte); kv("memfree_kib", fr); kv("paxvm", opens("/proc/pax-vm"));
    end();
}

/* --- /proc/pax-vm: one counter a line, `name value` ----------------------------------------------------------- */

#define NC 32
#define NAMEMAX 32
static char cname[NC][NAMEMAX];
static u64 ncount;

/* Read /proc/pax-vm into v[] by line (and, the first time, the names): the lines read, or -1 when it does not open. */
static i64 snap(u64 *v) {
    i64 len = slurp("/proc/pax-vm");
    if (len < 0) return -1;
    u64 n = 0, i = 0;
    while (i < (u64)len && n < NC) {
        u64 j = 0;
        char nm[NAMEMAX];
        while (i < (u64)len && fbuf[i] != ' ' && fbuf[i] != '\n') { if (j < NAMEMAX - 1) nm[j++] = fbuf[i]; i++; }
        nm[j] = 0;
        while (i < (u64)len && fbuf[i] == ' ') i++;
        u64 x = atou(fbuf + i);
        while (i < (u64)len && fbuf[i] != '\n') i++;
        i++;
        if (j == 0) continue;
        if (ncount <= n) { for (u64 k = 0; k <= j; k++) cname[n][k] = nm[k]; ncount = n + 1; }
        v[n++] = x;
    }
    return (i64)n;
}

#define REPS 5
static u64 sa[NC], sb[NC], sc[NC], sd[NC];
static i64 dlo[NC], dhi[NC];

/* One of the three operations; the mapping it needs made (and, for `unmapw`, written) before the readings, and what
 * it leaves undone after them. */
static int count_op(const char *op, int when) {
    static i64 m;
    if (same(op, "map")) {
        if (when == 0) return 0;
        if (when == 1) { m = sys6(S_MMAP, 0, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0); return failed(m); }
        return SYS(S_MUNMAP, m, MIB, 0) != 0;
    }
    if (when == 0) {
        m = sys6(S_MMAP, 0, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (failed(m)) return 1;
        if (same(op, "unmapw"))
            for (u64 k = 0; k < MIB; k += PAGE) ((volatile char *)m)[k] = 1;
        return 0;
    }
    if (when == 1) return SYS(S_MUNMAP, m, MIB, 0) != 0;
    return 0;
}

static void row_count1(const char *op) {
    u64 bad = 0, reps = 0;
    i64 have = -1;
    for (u64 r = 0; r < REPS; r++) {
        if (count_op(op, 0)) { bad++; continue; }
        i64 a = snap(sa), b = snap(sb), c = snap(sc);
        int f = count_op(op, 1);
        i64 d = snap(sd);
        f |= count_op(op, 2);
        if (f) { bad++; continue; }
        have = d;
        if (a < 0 || a != b || b != c || c != d) continue;
        for (u64 k = 0; k < (u64)d; k++) {
            i64 x = (i64)(sd[k] - sc[k]) - (i64)(sb[k] - sa[k]);
            if (reps == 0 || x < dlo[k]) dlo[k] = x;
            if (reps == 0 || x > dhi[k]) dhi[k] = x;
        }
        reps++;
    }
    for (int hi = 0; hi < 2; hi++) {
        begin(hi ? "countmax" : "count");
        kvs("op", op); kv("paxvm", have >= 0); kv("reps", (i64)reps); kv("refused", (i64)bad);
        for (u64 k = 0; have > 0 && reps > 0 && k < (u64)have; k++) kv(cname[k], hi ? dhi[k] : dlo[k]);
        end();
    }
}

static void row_count(void) {
    /* one reading first, so the buffer and the file's first open are behind every difference */
    snap(sa);
    row_count1("map");
    row_count1("unmap");
    row_count1("unmapw");
}

/* --- the process at rest, and the tables a run of rounds leaves -------------------------------------------- */

static void row_base(void) {
    i64 n = snap(sa);
    begin("base");
    kv("memfree_kib", proc_field("/proc/meminfo", "MemFree:")); kv("vmpte_kib", proc_field("/proc/self/status", "VmPTE:"));
    kv("paxvm", n >= 0); kv("counters", n < 0 ? 0 : n);
    end();
}

static void row_tables(u64 rounds) {
    if (rounds == 0) rounds = 1;
    i64 p0 = proc_field("/proc/self/status", "VmPTE:"), f0 = proc_field("/proc/meminfo", "MemFree:");
    u64 bad = 0;
    for (u64 i = 0; i < rounds; i++) {
        i64 m = sys6(S_MMAP, 0, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (failed(m) || SYS(S_MUNMAP, m, MIB, 0) != 0) bad++;
    }
    i64 p1 = proc_field("/proc/self/status", "VmPTE:"), f1 = proc_field("/proc/meminfo", "MemFree:");
    begin("tables");
    kv("rounds", (i64)rounds); kv("refused", (i64)bad); kv("vmpte_before_kib", p0); kv("vmpte_after_kib", p1);
    kv("growth_kib", p1 - p0); kv("memfree_before_kib", f0); kv("memfree_after_kib", f1);
    end();
}

/* --- the split rows ---------------------------------------------------------------------------------------- */

/* [kind][i]: kind 0 untouched, 1 touched; i the kind's own round count, in the order its rounds ran. */
static u64 s_map[2][MAXR], s_touch[2][MAXR], s_unmap[2][MAXR], s_pair[2][MAXR];
static u64 n_rec[2], n_bad[2];
static u64 fixed_at;

/* One round of `kind`; recorded when `rec`. */
static void one(int kind, int rec) {
    i64 flags = MAP_PRIVATE | MAP_ANON | (fixed_at ? MAP_FIXED : 0);
    u64 t0 = rdtsc();
    i64 m = sys6(S_MMAP, (i64)fixed_at, (i64)MIB, PROT_RW, flags, -1, 0);
    u64 t1 = rdtsc();
    if (failed(m)) { if (rec) n_bad[kind]++; return; }
    if (kind)
        for (u64 k = 0; k < MIB; k += PAGE) ((volatile char *)m)[k] = 1;
    u64 t2 = rdtsc();
    i64 u = SYS(S_MUNMAP, m, MIB, 0);
    u64 t3 = rdtsc();
    if (!rec) return;
    if (u != 0) { n_bad[kind]++; return; }
    u64 i = n_rec[kind]++;
    s_map[kind][i] = t1 - t0; s_touch[kind][i] = t2 - t1; s_unmap[kind][i] = t3 - t2; s_pair[kind][i] = t3 - t0;
}

static void report(const char *order, int kind) {
    u64 n = n_rec[kind];
    begin("split");
    kvs("order", order); kvs("kind", kind ? "touched" : "untouched"); kv("rounds", (i64)n); kv("refused", (i64)n_bad[kind]);
    kv("pair_min", (i64)min_of(s_pair[kind], n)); kv("pair_median", (i64)median_of(s_pair[kind], 0, n));
    kv("map_min", (i64)min_of(s_map[kind], n)); kv("map_median", (i64)median_of(s_map[kind], 0, n));
    kv("touch_median", (i64)median_of(s_touch[kind], 0, n));
    kv("unmap_min", (i64)min_of(s_unmap[kind], n)); kv("unmap_median", (i64)median_of(s_unmap[kind], 0, n));
    end();
    for (int part = 0; part < 2; part++) {
        const u64 *v = part ? s_unmap[kind] : s_map[kind];
        begin("dec");
        kvs("order", order); kvs("kind", kind ? "touched" : "untouched"); kvs("part", part ? "unmap" : "map");
        for (u64 d = 0; d < 10; d++) {
            char key[3] = {'d', (char)('0' + d), 0};
            kv(key, (i64)median_of(v, n * d / 10, n * (d + 1) / 10));
        }
        end();
    }
}

static void row_split(u64 rounds, const char *order) {
    if (rounds > MAXR) rounds = MAXR;
    if (rounds == 0) rounds = 1;
    int known = same(order, "seq") || same(order, "rev") || same(order, "alt") || same(order, "fixed");
    if (!known) { begin("split"); kvs("order", order); kvs("answer", "unknown-order"); end(); return; }
    if (same(order, "fixed")) {
        i64 m = sys6(S_MMAP, 0, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (failed(m) || SYS(S_MUNMAP, m, MIB, 0) != 0) { begin("split"); kvs("order", order); kvs("answer", "no-first-mapping"); end(); return; }
        fixed_at = (u64)m;
    }
    row_vm(order, "before");
    for (u64 i = 0; i < WARMUP; i++) one(0, 0);
    if (same(order, "rev")) {
        for (u64 i = 0; i < rounds; i++) one(1, 1);
        for (u64 i = 0; i < rounds; i++) one(0, 1);
    } else if (same(order, "alt")) {
        for (u64 i = 0; i < rounds; i++) { one(0, 1); one(1, 1); }
    } else {
        for (u64 i = 0; i < rounds; i++) one(0, 1);
        for (u64 i = 0; i < rounds; i++) one(1, 1);
    }
    row_vm(order, "after");
    report(order, 0);
    report(order, 1);
}

/* --- the warm pass ------------------------------------------------------------------------------------------ */

#define WARM_BIG (64UL << 20)
#define WARM_SMALL (4UL << 20)
#define WARM_MAX 1024UL
#define WARM_BIG_FLOOR_KIB (128UL << 10)
#define WARM_FLOOR_KIB (24UL << 10)
static u64 warm_at[WARM_MAX], warm_len[WARM_MAX];

static void row_warm(void) {
    i64 before = proc_field("/proc/meminfo", "MemFree:"), lowest = before;
    u64 n = 0, mib = 0, t0 = rdtsc();
    i64 refusal = 0;
    while (n < WARM_MAX) {
        i64 fr = proc_field("/proc/meminfo", "MemFree:");
        if (fr >= 0 && fr < lowest) lowest = fr;
        if (fr < 0) break;
        u64 len = (u64)fr >= WARM_BIG_FLOOR_KIB + (WARM_BIG >> 10) ? WARM_BIG : WARM_SMALL;
        if ((u64)fr < WARM_FLOOR_KIB + (len >> 10)) break;
        i64 m = sys6(S_MMAP, 0, (i64)len, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (failed(m)) { refusal = m; break; }
        for (u64 k = 0; k < len; k += PAGE) ((volatile char *)m)[k] = 1;
        warm_at[n] = (u64)m; warm_len[n] = len; n++;
        mib += len >> 20;
    }
    i64 low2 = proc_field("/proc/meminfo", "MemFree:");
    if (low2 >= 0 && low2 < lowest) lowest = low2;
    u64 bad = 0;
    for (u64 i = 0; i < n; i++) if (SYS(S_MUNMAP, warm_at[i], warm_len[i], 0) != 0) bad++;
    u64 t1 = rdtsc();
    begin("warm");
    kv("pieces", (i64)n); kv("mib", (i64)mib); kv("refusal", refusal); kv("unmap_refused", (i64)bad);
    kv("memfree_before_kib", before); kv("memfree_lowest_kib", lowest);
    kv("memfree_after_kib", proc_field("/proc/meminfo", "MemFree:")); kv("cycles", (i64)(t1 - t0));
    end();
}

/* --- the zero rows ------------------------------------------------------------------------------------------- */

#define ZERO_CHUNK (4UL << 20)
#define ZERO_CAP_MIB 4096UL
#define ZERO_MAPS 4

/* each page's first and last eight bytes written all ones: a frame freed after it goes back dirty */
static void dirty(i64 m, u64 len) {
    for (u64 k = 0; k < len; k += PAGE) {
        ((volatile u64 *)(m + (i64)k))[0] = ~0UL;
        ((volatile u64 *)(m + (i64)k))[PAGE / 8 - 1] = ~0UL;
    }
}

static void row_zero(void) {
    i64 fr = proc_field("/proc/meminfo", "MemFree:");
    /* twice MemFree, rounded up to whole MiB (flooring first left the sweep short of it) */
    u64 want = fr > 0 ? (2 * (u64)fr + 1023) >> 10 : 0, swept = 0, bad = 0;
    if (want > ZERO_CAP_MIB) want = ZERO_CAP_MIB;
    while (swept < want) {
        i64 m = sys6(S_MMAP, 0, (i64)ZERO_CHUNK, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (failed(m)) { bad++; break; }
        dirty(m, ZERO_CHUNK);
        if (SYS(S_MUNMAP, m, ZERO_CHUNK, 0) != 0) { bad++; break; }
        swept += ZERO_CHUNK >> 20;
    }
    i64 at[ZERO_MAPS];
    u64 pages = 0, nz = 0, nzp = 0;
    i64 first = -1;
    for (u64 i = 0; i < ZERO_MAPS; i++) {
        at[i] = sys6(S_MMAP, 0, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (failed(at[i])) { bad++; continue; }
        for (u64 k = 0; k < MIB; k += PAGE) {
            const volatile unsigned char *b = (const volatile unsigned char *)(at[i] + (i64)k);
            u64 here = 0;
            for (u64 j = 0; j < PAGE; j++) if (b[j]) { if (first < 0) first = (i64)(i * MIB + k + j); here++; }
            nz += here; nzp += here != 0; pages++;
        }
    }
    /* dirtied again before they go: the frames freed last come back first (pax#722's ring), and the pages read next
       must not be handed frames the reads above left clean */
    for (u64 i = 0; i < ZERO_MAPS; i++) {
        if (failed(at[i])) continue;
        dirty(at[i], MIB);
        if (SYS(S_MUNMAP, at[i], MIB, 0) != 0) bad++;
    }
    /* pax#722: the pages kernel/vm's map_zero backs, read the same way: a MAP_NORESERVE mapping's pages, each backed
       at its first touch (this read), and a PROT_NONE reservation's, backed when mprotect makes it read-write */
    u64 lazy = 0, lazy_nz = 0, prot = 0, prot_nz = 0;
    i64 lz = sys6(S_MMAP, 0, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
    if (failed(lz)) bad++;
    else {
        for (u64 k = 0; k < MIB; k += PAGE) {
            const volatile unsigned char *b = (const volatile unsigned char *)(lz + (i64)k);
            for (u64 j = 0; j < PAGE; j++) lazy_nz += b[j] != 0;
            lazy++;
        }
        dirty(lz, MIB);
        if (SYS(S_MUNMAP, lz, MIB, 0) != 0) bad++;
    }
    i64 pn = sys6(S_MMAP, 0, (i64)MIB, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (failed(pn)) bad++;
    else {
        if (SYS(S_MPROTECT, pn, MIB, PROT_RW) != 0) bad++;
        else for (u64 k = 0; k < MIB; k += PAGE) {
            const volatile unsigned char *b = (const volatile unsigned char *)(pn + (i64)k);
            for (u64 j = 0; j < PAGE; j++) prot_nz += b[j] != 0;
            prot++;
        }
        if (SYS(S_MUNMAP, pn, MIB, 0) != 0) bad++;
    }
    begin("zero");
    kv("memfree_kib", fr); kv("swept_mib", (i64)swept); kv("refused", (i64)bad); kv("checked_pages", (i64)pages);
    kv("nonzero_bytes", (i64)nz); kv("nonzero_pages", (i64)nzp); kv("first_bad", first);
    kv("lazy_pages", (i64)lazy); kv("lazy_nonzero_bytes", (i64)lazy_nz);
    kv("mprotect_pages", (i64)prot); kv("mprotect_nonzero_bytes", (i64)prot_nz);
    end();
}

/* --- the placement rows ---------------------------------------------------------------------------------------- */

static i64 mm(i64 at, u64 pages, i64 prot, i64 flags, i64 fd) {
    return sys6(S_MMAP, at, (i64)(pages * PAGE), prot, flags, fd, 0);
}

/* The script, in the order the rows print; `top` is the first mapping's end, every other address read against it. */
static void row_pick(const char *self) {
    u64 bad = 0;
    i64 a = mm(0, 4, PROT_RW, MAP_PRIVATE | MAP_ANON, -1);
    if (failed(a)) { begin("pick"); kv("refused", 1); kv("errno", a); end(); return; }
    i64 top = a + (i64)(4 * PAGE);
    i64 b = mm(0, 2, PROT_RW, MAP_PRIVATE | MAP_ANON, -1);
    i64 r = mm(0, 8, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1);
    if (failed(b) || SYS(S_MUNMAP, b, 2 * PAGE, 0) != 0) bad++;
    i64 c = mm(0, 1, PROT_RW, MAP_PRIVATE | MAP_ANON, -1);
    i64 f = mm(top - (i64)(17 * PAGE), 1, PROT_RW, MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1);
    i64 d = mm(0, 2, PROT_RW, MAP_PRIVATE | MAP_ANON, -1);
    i64 fd = SYS(S_OPEN, self, 0, 0);
    i64 e = fd >= 0 ? mm(0, 1, PROT_READ, MAP_PRIVATE, fd) : fd;
    if (fd >= 0) SYS(S_CLOSE, fd, 0, 0);
    i64 g = mm(top - (i64)(23 * PAGE), 2, PROT_NONE, MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1);
    i64 h = mm(0, 2, PROT_RW, MAP_PRIVATE | MAP_ANON, -1);
    if (failed(r) || SYS(S_MUNMAP, r, 8 * PAGE, 0) != 0) bad++;
    i64 i = mm(0, 1, PROT_RW, MAP_PRIVATE | MAP_ANON, -1);
    i64 at[10] = {a, b, r, c, f, d, e, g, h, i};
    const char *name[10] = {"a", "b", "r", "c", "f", "d", "e", "g", "h", "i"};
    begin("pick");
    for (int k = 0; k < 10; k++) if (failed(at[k])) bad++;
    kv("refused", (i64)bad);
    for (int k = 0; k < 10; k++) kv(name[k], failed(at[k]) ? -1 : (top - at[k]) / (i64)PAGE);
    end();
}

#define SCALE_SMALL 16UL
#define SCALE_LARGE (32768UL)
/* Before each timed mmap, the range it will land in is primed: a page mapped at the cursor and one MAP_FIXED at the
 * range's bottom, both unmapped again, so the page directories over the range are there and its page tables between
 * are not: a placement search that stepped over an absent page table a page at a time would pay its range's pages. */
static u64 scale_one(u64 pages, u64 *bad) {
    u64 best = ~0UL;
    for (int k = 0; k < 6; k++) {
        i64 s = mm(0, 1, PROT_RW, MAP_PRIVATE | MAP_ANON, -1);
        i64 b = failed(s) ? s : mm(s - (i64)(pages * PAGE), 1, PROT_RW, MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1);
        if (failed(s) || failed(b) || SYS(S_MUNMAP, b, PAGE, 0) != 0 || SYS(S_MUNMAP, s, PAGE, 0) != 0) { (*bad)++; continue; }
        u64 t0 = rdtsc();
        i64 m = mm(0, pages, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1);
        u64 t1 = rdtsc();
        if (failed(m) || SYS(S_MUNMAP, m, pages * PAGE, 0) != 0) { (*bad)++; continue; }
        if (k > 0 && t1 - t0 < best) best = t1 - t0;
    }
    return best;
}

static void row_scale(void) {
    u64 bad = 0;
    u64 s = scale_one(SCALE_SMALL, &bad), l = scale_one(SCALE_LARGE, &bad);
    begin("scale");
    kv("small_cycles", (i64)s); kv("large_cycles", (i64)l); kv("ratio_x100", s ? (i64)(l * 100 / s) : -1);
    kv("refused", (i64)bad);
    end();
}

/* --- the unmap rows ------------------------------------------------------------------------------------------ */

/* One byte read at p: 0, or 1 when the read faulted and the SIGSEGV handler stepped it over. The read is the stub's
 * first instruction, so a fault in it has the stub's own address as its rip; the restorer is rt_sigreturn (15). */
extern int eager_read(const volatile void *p);
extern char eager_read_fault[], eager_restorer[];
__asm__(".text\n"
        ".globl eager_read\neager_read:\n\tmovb (%rdi), %al\n\txorl %eax, %eax\n\tret\n"
        ".globl eager_read_fault\neager_read_fault:\n\tmovl $1, %eax\n\tret\n"
        ".globl eager_restorer\neager_restorer:\n\tmovl $15, %eax\n\tsyscall\n\thlt\n");

enum { SIGSEGV_ = 11 };
#define SA_SIGINFO_ 4UL
#define SA_RESTORER_ 0x04000000UL
static volatile u64 f_expect, f_misaddressed;

/* The ucontext's general registers start 40 bytes in (uc_flags, uc_link, the three-word uc_stack); rip is the 17th
 * and cr2 the 23rd. A fault anywhere but eager_read's read ends the program at once, status 70. */
static void on_segv(int sig, void *si, void *uc) {
    (void)sig; (void)si;
    u64 *g = (u64 *)((char *)uc + 40);
    if (g[16] != (u64)eager_read) { say("eager: a fault outside the read\n"); SYS(S_EXIT_GROUP, 70, 0, 0); }
    g[16] = (u64)eager_read_fault;
    if (g[22] != f_expect) f_misaddressed++;
}

static i64 segv_handler(int on) {
    u64 act[4] = { on ? (u64)on_segv : 0, SA_SIGINFO_ | SA_RESTORER_, (u64)eager_restorer, 0 };
    return sys6(S_RT_SIGACTION, SIGSEGV_, (i64)act, 0, 8, 0, 0);
}

/* A mapping of `pages` pages, each written, unmapped, then each read once: how many of the reads faulted. */
static u64 faults_after_unmap(u64 pages, u64 *bad) {
    i64 m = sys6(S_MMAP, 0, (i64)(pages * PAGE), PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (failed(m)) { (*bad)++; return 0; }
    for (u64 k = 0; k < pages; k++) ((volatile char *)m)[k * PAGE] = 1;
    if (SYS(S_MUNMAP, m, pages * PAGE, 0) != 0) { (*bad)++; return 0; }
    u64 n = 0;
    for (u64 k = 0; k < pages; k++) {
        f_expect = (u64)m + k * PAGE;
        n += (u64)eager_read((const volatile void *)f_expect);
    }
    return n;
}

static void row_faults(void) {
    u64 bad = segv_handler(1) != 0;
    u64 big = bad ? 0 : faults_after_unmap(257, &bad);
    u64 small = bad ? 0 : faults_after_unmap(5, &bad);
    if (segv_handler(0) != 0) bad++;
    begin("faults");
    kv("big_pages", 257); kv("big_faults", (i64)big); kv("small_pages", 5); kv("small_faults", (i64)small);
    kv("misaddressed", (i64)f_misaddressed); kv("refused", (i64)bad);
    end();
}

/* /proc/pax-vm's counter `name` now, or -1 when it has none. */
static i64 counter_now(const char *name) {
    i64 n = snap(sa);
    for (i64 k = 0; k < n; k++) if (same(cname[k], name)) return (i64)sa[k];
    return -1;
}

static void row_keep(void) {
    u64 bad = 0;
    i64 r = sys6(S_MMAP, 0, (i64)(4 * MIB), PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (failed(r) || SYS(S_MUNMAP, r, 4 * MIB, 0) != 0) bad++;
    /* a 2 MiB-aligned span inside the four free MiB: nothing else of the process meets it */
    i64 base = (i64)(((u64)r + 2 * MIB - 1) & ~(2 * MIB - 1));
    i64 lazy = bad ? -1 : sys6(S_MMAP, base, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON | MAP_FIXED | MAP_NORESERVE, -1, 0);
    i64 m = bad ? -1 : sys6(S_MMAP, base + (i64)MIB, (i64)MIB, PROT_RW, MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0);
    int lazy_ok = lazy == base, m_ok = m == base + (i64)MIB;
    i64 p0 = -1, p1 = -1, p2 = -1, t0 = -1, t1 = -1;
    if (lazy_ok && m_ok) {
        for (u64 k = 0; k < MIB; k += PAGE) ((volatile char *)m)[k] = 1;
        p0 = proc_field("/proc/self/status", "VmPTE:"); t0 = counter_now("tables_freed");
        if (SYS(S_MUNMAP, m, MIB, 0) != 0) bad++;
        m_ok = 0;
        p1 = proc_field("/proc/self/status", "VmPTE:"); t1 = counter_now("tables_freed");
        ((volatile char *)lazy)[0] = 1;
        p2 = proc_field("/proc/self/status", "VmPTE:");
    } else {
        bad++;
    }
    if (m_ok && SYS(S_MUNMAP, m, MIB, 0) != 0) bad++;
    if (lazy_ok && SYS(S_MUNMAP, lazy, MIB, 0) != 0) bad++;
    begin("keep");
    kv("paxvm", opens("/proc/pax-vm")); kv("vmpte_before_kib", p0); kv("vmpte_unmapped_kib", p1);
    kv("vmpte_touched_kib", p2); kv("tables_freed", t0 >= 0 && t1 >= 0 ? t1 - t0 : -1); kv("refused", (i64)bad);
    end();
}

/* The stack exec made, its top: AT_EXECFN's string ends 8 bytes below it (eager_start reads it; 0 when absent). */
static u64 ks_top;
static char kstack[65536] __attribute__((aligned(16)));
enum { MADV_DONTNEED_ = 4, AT_EXECFN_ = 31 };
#define KS_PAGES 24UL

/* fn called on the stack whose top is `top`; fn never returns. */
extern void eager_on_stack(void (*fn)(void), char *top) __attribute__((noreturn));
__asm__(".text\n.globl eager_on_stack\neager_on_stack:\n\tmov %rsi, %rsp\n\txor %rbp, %rbp\n\tcall *%rdi\n\thlt\n");

__attribute__((noreturn)) static void keepstack_on_kstack(void) {
    u64 bad = 0, top = ks_top;
    i64 p0 = -1, p1 = -1, p2 = -1, t0 = -1, t1 = -1;
    if (top == 0 || top % PAGE != 0) {
        bad++;
    } else {
        u64 low = top - KS_PAGES * PAGE;
        /* every page the program used, and the initial stack's, given back: on PAX promised again */
        if (SYS(S_MADVISE, low, KS_PAGES * PAGE, MADV_DONTNEED_) != 0) bad++;
        ((volatile char *)low)[0] = 1; /* one page present, so the unmap below clears an entry of the table */
        p0 = proc_field("/proc/self/status", "VmPTE:"); t0 = counter_now("tables_freed");
        if (SYS(S_MUNMAP, low, 4 * PAGE, 0) != 0) bad++;
        p1 = proc_field("/proc/self/status", "VmPTE:"); t1 = counter_now("tables_freed");
        ((volatile char *)(low + 8 * PAGE))[0] = 1;
        p2 = proc_field("/proc/self/status", "VmPTE:");
    }
    begin("keepstack");
    kv("paxvm", opens("/proc/pax-vm")); kv("vmpte_before_kib", p0); kv("vmpte_unmapped_kib", p1);
    kv("vmpte_touched_kib", p2); kv("tables_freed", t0 >= 0 && t1 >= 0 ? t1 - t0 : -1); kv("refused", (i64)bad);
    end();
    SYS(S_EXIT_GROUP, 0, 0, 0);
    for (;;) {}
}

static void row_keepstack(void) { eager_on_stack(keepstack_on_kstack, kstack + sizeof kstack); }

/* --- the exec round ------------------------------------------------------------------------------------------ */

static char cstack[65536] __attribute__((aligned(16)));
static const char *a_path;
static char *a_argv[4];
static char **a_envp;
static char hashs[24];
static char envbuf[64 * 48];
static char *envv[65];
static const char letters[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";

static void digits20(char *out, u64 v) { for (int i = 19; i >= 0; i--) { out[i] = (char)('0' + v % 10); v /= 10; } out[20] = 0; }

__attribute__((noreturn, used)) void eager_child_exec(void) {
    i64 r = SYS(S_EXECVE, a_path, a_argv, a_envp);
    SYS(S_EXIT_GROUP, 100 + (r < 0 && r > -100 ? -r : 99), 0, 0);
    for (;;) {}
}

/* clone(CLONE_VM | CLONE_VFORK | SIGCHLD) on cstack: the child runs eager_child_exec; the caller resumes when the
 * child has exec'd or ended, with its pid (or -errno). */
static i64 vspawn(void) {
    i64 r;
    register i64 r10 __asm__("r10") = 0;
    register i64 r8 __asm__("r8") = 0;
    __asm__ volatile("syscall\n\t"
                     "test %%rax, %%rax\n\t"
                     "jnz 1f\n\t"
                     "xor %%rbp, %%rbp\n\t"
                     "call eager_child_exec\n\t"
                     "hlt\n"
                     "1:"
                     : "=a"(r)
                     : "a"(S_CLONE), "D"(CLONE_VM | CLONE_VFORK | SIGCHLD), "S"(cstack + sizeof cstack), "d"(0),
                       "r"(r10), "r"(r8)
                     : "rcx", "r11", "memory");
    return r;
}

static int use_fork;
static i64 spawn(void) {
    if (!use_fork) {
        i64 pid = vspawn();
        if (pid != -22 && pid != -38) return pid;
        use_fork = 1;
    }
    i64 pid = SYS(S_FORK, 0, 0, 0);
    if (pid == 0) eager_child_exec();
    return pid;
}

static u64 e_all[MAXR], e_exec[MAXR], e_reap[MAXR];

static void row_exec(const char *self, u64 rounds) {
    if (rounds > MAXR) rounds = MAXR;
    if (rounds == 0) rounds = 1;
    /* argv {SELF, "quit", the 20-digit FNV-1a offset basis} and 20 environment strings of 48 bytes */
    digits20(hashs, 0xcbf29ce484222325UL);
    a_path = self;
    a_argv[0] = (char *)self; a_argv[1] = "quit"; a_argv[2] = hashs; a_argv[3] = 0;
    for (u64 i = 0; i < 20; i++) {
        char *e = envbuf + i * 48;
        e[0] = 'V'; e[1] = (char)('A' + i % 26); e[2] = (char)('A' + i / 26); e[3] = '=';
        for (u64 j = 4; j < 47; j++) e[j] = letters[(i + j) % 52];
        e[47] = 0;
        envv[i] = e;
    }
    envv[20] = 0;
    a_envp = envv;
    u64 sum = 0, bad = 0;
    for (u64 i = 0; i < rounds; i++) {
        u64 t0 = rdtsc();
        i64 pid = spawn();
        u64 t1 = rdtsc();
        int st = 0;
        if (pid > 0) SYS(S_WAIT4, pid, &st, 0);
        u64 t2 = rdtsc();
        if (pid <= 0 || st != 0) bad++;
        e_all[i] = t2 - t0; e_exec[i] = t1 - t0; e_reap[i] = t2 - t1;
        sum += t2 - t0;
    }
    begin("exec");
    kv("rounds", (i64)rounds); kv("refused", (i64)bad);
    kv("cycles_min", (i64)min_of(e_all, rounds)); kv("cycles_median", (i64)median_of(e_all, 0, rounds));
    kv("cycles_mean", (i64)(sum / rounds));
    kv("exec_median", (i64)median_of(e_exec, 0, rounds)); kv("reap_median", (i64)median_of(e_reap, 0, rounds));
    kvs("spawn", use_fork ? "fork" : "clone-vfork");
    end();
}

/* --- the counter's rate -------------------------------------------------------------------------------------- */

static void row_tsc(void) {
    i64 a[2] = {0, 0}, b[2] = {0, 0};
    i64 r = SYS(S_CLOCK_GETTIME, 1, a, 0);
    u64 c0 = rdtsc(), c1 = c0;
    i64 ns = 0;
    while (r == 0 && ns < 200000000 && c1 - c0 < 10000000000UL) {
        r = SYS(S_CLOCK_GETTIME, 1, b, 0);
        ns = (b[0] - a[0]) * 1000000000 + (b[1] - a[1]);
        c1 = rdtsc();
    }
    begin("tsc");
    kv("ns", ns); kv("cycles", (i64)(c1 - c0));
    kv("hz", r == 0 && ns >= 200000000 ? (i64)((c1 - c0) * 1000 / (u64)(ns / 1000000)) : 0);
    kv("error", r);
    end();
}

static int main_(int argc, char **argv) {
    const char *w = argc > 1 ? argv[1] : "";
    if (same(w, "quit")) return 0;
    if (same(w, "base")) { row_base(); return 0; }
    if (same(w, "count")) { row_count(); return 0; }
    if (same(w, "tables") && argc > 2) { row_tables(atou(argv[2])); return 0; }
    if (same(w, "split") && argc > 3) { row_tsc(); row_split(atou(argv[2]), argv[3]); return 0; }
    if (same(w, "warm")) { row_warm(); return 0; }
    if (same(w, "zero")) { row_zero(); return 0; }
    if (same(w, "pick") && argc > 2) { row_pick(argv[2]); return 0; }
    if (same(w, "scale")) { row_scale(); return 0; }
    if (same(w, "faults")) { row_faults(); return 0; }
    if (same(w, "keep")) { row_keep(); return 0; }
    if (same(w, "keepstack")) { row_keepstack(); return 0; }
    if (same(w, "exec") && argc > 3) { row_tsc(); row_exec(argv[2], atou(argv[3])); return 0; }
    say("eager: usage: base | count | tables N | split N seq|rev|alt|fixed | warm | zero | pick SELF | scale | faults | keep | keepstack | exec SELF N | quit\n");
    return 2;
}

__attribute__((used)) void eager_start(u64 *sp) {
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
    u64 *v = sp + 1 + argc + 1; /* envp, to its NULL, then the auxiliary vector's pairs to AT_NULL */
    while (*v) v++;
    for (v++; v[0] != 0; v += 2)
        if (v[0] == AT_EXECFN_ && v[1] != 0) ks_top = ((v[1] + slen((const char *)v[1]) + 1 + 8) & ~(PAGE - 1));
    SYS(S_EXIT_GROUP, main_(argc, argv), 0, 0);
}

/* The entry: argc at the stack pointer (the psABI's initial stack), the frame pointer cleared, the stack aligned. */
__asm__(".text\n.globl _start\n_start:\n\txor %rbp, %rbp\n\tmov %rsp, %rdi\n\tand $-16, %rsp\n\tcall eager_start\n\thlt\n");
