/* The text probe (tests/mpx6-smp's text kind): /proc/pax-cpus's text read across its frames, and its frames given back.
   No libc. The test build pads the file's text (`pax.textpad=N`: a last line of N pattern bytes) so that at 16
   processors it takes more than one frame; the probe prints what it read, and tests/mpx6-smp.d/text-rows.py judges.

   textprobe reads   PAXCPUS-READS, PAXIO-GIVEN and TEXT-CLOSE: one open read whole (the text printed between TEXT-BODY lines),
                     then from 0 a byte at a time and 4,097 bytes at a time, 2 bytes across each frame edge, a frame
                     from its first byte, a read past a writable page's end (EFAULT, the offset kept), a read at the
                     end; /proc/pax-io printed between TEXT-IO lines; then 100 opens, reads and closes, MemFree
                     before and after.
   textprobe fail    TEXT-FRAMES-FAIL (`pax.textfail=K`: the test build refuses the K-th frame a generation takes past
                     its first, then the K+1-th of the next, ...): opens until one reads, MemFree around each.
   textprobe cap     TEXT-FRAMES-CAP (a pad past the file's frames): two opens refused, MemFree around each and
                     /proc/pax-io's `text-refused` count before and after. */
typedef unsigned long U;
typedef long L;
static L sc6(L n, L a, L b, L c, L d, L e, L f) {
    L r;
    register L r10 __asm__("r10") = d;
    register L r8 __asm__("r8") = e;
    register L r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9)
                     : "rcx", "r11", "memory");
    return r;
}
#define sc(n, a, b, c) sc6((n), (L)(a), (L)(b), (L)(c), 0, 0, 0)
enum { NR_READ = 0, NR_WRITE = 1, NR_OPEN = 2, NR_CLOSE = 3, NR_LSEEK = 8, NR_MMAP = 9, NR_MUNMAP = 11,
       NR_EXIT_GROUP = 231 };
#define TEXT_MAX 65536
static char body[TEXT_MAX], again[TEXT_MAX], scratch[TEXT_MAX];

struct ln { U n; char b[2048]; };
static void lc(struct ln *l, char c) { if (l->n < sizeof l->b - 2) l->b[l->n++] = c; }
static void ls(struct ln *l, const char *s) { while (*s) lc(l, *s++); }
static void ld(struct ln *l, U v) {
    char t[24]; int i = 24;
    do { t[--i] = (char)('0' + v % 10); v /= 10; } while (v);
    while (i < 24) lc(l, t[i++]);
}
static void lsd(struct ln *l, L v) { if (v < 0) { lc(l, '-'); ld(l, (U)-v); } else ld(l, (U)v); }
static void lx(struct ln *l, U v, int digits) { while (digits--) lc(l, "0123456789abcdef"[(v >> (digits * 4)) & 15]); }
static void out(const char *s, U n) {
    while (n) { L k = sc(NR_WRITE, 1, s, n > 4096 ? 4096 : n); if (k <= 0) return; s += k; n -= (U)k; }
}
static void le(struct ln *l) { l->b[l->n++] = '\n'; out(l->b, l->n); l->n = 0; }
static void say(const char *s) { struct ln l; l.n = 0; ls(&l, s); le(&l); }
static int same(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }

static U fnv(const char *p, U n) { /* FNV-1a, 64 bits */
    U h = 0xcbf29ce484222325ul;
    for (U i = 0; i < n; i++) { h ^= (unsigned char)p[i]; h *= 0x100000001b3ul; }
    return h;
}
static L readall(const char *path, char *buf, U cap) {
    L fd = sc(NR_OPEN, path, 0, 0);
    if (fd < 0) return fd;
    U n = 0;
    for (;;) {
        L k = sc(NR_READ, fd, buf + n, cap - n);
        if (k <= 0) break;
        n += (U)k;
        if (n == cap) break;
    }
    sc(NR_CLOSE, fd, 0, 0);
    return (L)n;
}
/* A number after `key` in a text: -1 when the key is absent. */
static L after(const char *s, U n, const char *key) {
    U kn = 0; while (key[kn]) kn++;
    for (U i = 0; i + kn <= n; i++) {
        U j = 0; while (j < kn && s[i + j] == key[j]) j++;
        if (j < kn || (i && s[i - 1] != '\n' && s[i - 1] != ' ' && s[i - 1] != '\t')) continue;
        U k = i + kn; while (k < n && (s[k] == ' ' || s[k] == '\t')) k++;
        if (k >= n || s[k] < '0' || s[k] > '9') return -1;
        L v = 0; while (k < n && s[k] >= '0' && s[k] <= '9') v = v * 10 + (s[k++] - '0');
        return v;
    }
    return -1;
}
static L memfree(void) { L n = readall("/proc/meminfo", scratch, sizeof scratch); return n < 0 ? n : after(scratch, (U)n, "MemFree:"); }
static L refused(void) { L n = readall("/proc/pax-io", scratch, sizeof scratch); return n < 0 ? n : after(scratch, (U)n, "text-refused"); }
/* Every page of the probe's buffers written once, and each file read once: no page the probe faults in later and no
   first-read cost of its own counts against a MemFree comparison. `cpus` 0 leaves /proc/pax-cpus unread: under
   `pax.textfail` its open would spend a refusal before the probe's own opens (the fail mode's). */
static void settle(int cpus) {
    for (U i = 0; i < TEXT_MAX; i += 4096) { body[i] = 0; again[i] = 0; scratch[i] = 0; }
    if (cpus) readall("/proc/pax-cpus", again, sizeof again);
    readall("/proc/pax-io", scratch, sizeof scratch);
    memfree(); memfree();
}
/* The text itself, for the record only: the console carries the kernel's lines too, so one may land inside it. The rows
   judge the guest's own figures (TEXT-FORM, the lengths, digests and bytes each line states). */
static void print_body(const char *buf, U n) { say("TEXT-BODY begin"); out(buf, n); say("TEXT-BODY end"); }
/* `TEXT-FORM TAG len N cpus C more M last L pattern P newline E`, of a text in the guest: its lines that start `cpu `
   and `more `, its last line's length (its newline not counted), whether that line is the pad's pattern (byte i
   `a` + i % 26), and whether the text ends in a newline. */
static void form(const char *tag, const char *t, U n) {
    struct ln l; l.n = 0;
    U cpus = 0, more = 0, last = 0;
    for (U i = 0; i < n; i++) {
        if (i && t[i - 1] != '\n') continue;
        if (i + 4 <= n && t[i] == 'c' && t[i + 1] == 'p' && t[i + 2] == 'u' && t[i + 3] == ' ') cpus++;
        if (i + 5 <= n && t[i] == 'm' && t[i + 1] == 'o' && t[i + 2] == 'r' && t[i + 3] == 'e' && t[i + 4] == ' ') more++;
        last = i;
    }
    int nl = n && t[n - 1] == '\n';
    U ll = n ? n - last - (U)nl : 0;
    int pat = ll > 0;
    for (U i = 0; i < ll && pat; i++) if (t[last + i] != (char)('a' + i % 26)) pat = 0;
    ls(&l, "TEXT-FORM "); ls(&l, tag); ls(&l, " len "); ld(&l, n); ls(&l, " cpus "); ld(&l, cpus); ls(&l, " more ");
    ld(&l, more); ls(&l, " last "); ld(&l, ll); ls(&l, " pattern "); ld(&l, (U)pat); ls(&l, " newline "); ld(&l, (U)nl);
    le(&l);
}
static U whole_len; /* the whole read's length: read_at's expected bytes are the whole text's (`body`) at the offset */

/* `TEXT-READ WAY len N reads R first F last Z fnv H`: the open's text read from offset 0 in pieces of `piece` bytes (F
   the first read's answer, Z the last's: 0 at the end). */
static void read_by(L fd, const char *way, U piece) {
    struct ln l; l.n = 0;
    L s = sc(NR_LSEEK, fd, 0, 0);
    U n = 0, reads = 0; L k = 0, first = 0;
    while (s == 0 && n < TEXT_MAX) {
        k = sc(NR_READ, fd, again + n, piece < TEXT_MAX - n ? piece : TEXT_MAX - n);
        if (!reads) first = k;
        if (k <= 0) break;
        n += (U)k; reads++;
    }
    ls(&l, "TEXT-READ "); ls(&l, way); ls(&l, " len "); ld(&l, n); ls(&l, " reads "); ld(&l, reads);
    ls(&l, " first "); lsd(&l, first); ls(&l, " last "); lsd(&l, s ? s : k); ls(&l, " fnv "); lx(&l, fnv(again, n), 16); le(&l);
}
/* `TEXT-READ WHAT off O want W got G [fnv H [bytes HEX]] exp E [efnv H2 [ebytes HEX2]]`: W bytes at offset O, and
   what the whole read holds there (E bytes, its digest and bytes), both in the guest. */
static void read_at(L fd, U off, U want, const char *what) {
    struct ln l; l.n = 0;
    L s = sc(NR_LSEEK, fd, off, 0);
    L k = s == (L)off ? sc(NR_READ, fd, again, want) : s;
    U e = off < whole_len ? (whole_len - off < want ? whole_len - off : want) : 0;
    ls(&l, "TEXT-READ "); ls(&l, what); ls(&l, " off "); ld(&l, off); ls(&l, " want "); ld(&l, want);
    ls(&l, " got "); lsd(&l, k);
    if (k > 0) {
        ls(&l, " fnv "); lx(&l, fnv(again, (U)k), 16);
        if (k <= 8) { ls(&l, " bytes "); for (L i = 0; i < k; i++) lx(&l, (unsigned char)again[i], 2); }
    }
    ls(&l, " exp "); ld(&l, e);
    if (e > 0) {
        ls(&l, " efnv "); lx(&l, fnv(body + off, e), 16);
        if (e <= 8) { ls(&l, " ebytes "); for (U i = 0; i < e; i++) lx(&l, (unsigned char)body[off + i], 2); }
    }
    le(&l);
}
static void reads(void) {
    struct ln l; l.n = 0;
    settle(1);
    L fd = sc(NR_OPEN, "/proc/pax-cpus", 0, 0);
    if (fd < 0) { l.n = 0; ls(&l, "TEXT-READ open got "); lsd(&l, fd); le(&l); return; }
    L n = sc(NR_READ, fd, body, sizeof body);
    L next = sc(NR_READ, fd, again, 16);
    U len = n > 0 ? (U)n : 0;
    whole_len = len;
    ls(&l, "TEXT-READ whole len "); lsd(&l, n); ls(&l, " next "); lsd(&l, next); ls(&l, " fnv "); lx(&l, fnv(body, len), 16);
    le(&l);
    form("whole", body, len);
    print_body(body, len);
    read_by(fd, "one", 1);
    read_by(fd, "k4097", 4097);
    read_at(fd, 4095, 2, "edge");
    read_at(fd, 8191, 2, "edge");
    read_at(fd, 4096, 4096, "frame");
    read_at(fd, len - 3, 8, "tail");
    /* the destination's last page unmapped: the read is refused whole, and the offset stays */
    char *two = (char *)sc6(NR_MMAP, 0, 8192, 3, 0x22, -1, 0);
    L un = (L)two < 0 ? -1 : sc(NR_MUNMAP, two + 4096, 4096, 0);
    L s = sc(NR_LSEEK, fd, 100, 0);
    L bad = (L)two < 0 || un != 0 || s != 100 ? -1 : sc(NR_READ, fd, two + 4096 - 50, 200);
    L k = sc(NR_READ, fd, again, 10);
    l.n = 0; ls(&l, "TEXT-READ fault off 100 want 200 got "); lsd(&l, bad); ls(&l, " then got "); lsd(&l, k);
    if (k > 0) { ls(&l, " bytes "); for (L i = 0; i < k; i++) lx(&l, (unsigned char)again[i], 2); }
    ls(&l, " expbytes "); for (U i = 100; i < 110 && i < len; i++) lx(&l, (unsigned char)body[i], 2);
    le(&l);
    if ((L)two >= 0) sc(NR_MUNMAP, two, 4096, 0);
    read_at(fd, len, 16, "end");
    read_at(fd, len + 5000, 16, "past");
    sc(NR_CLOSE, fd, 0, 0);
    /* PAXIO-GIVEN: /proc/pax-io as it stands, the test build's fake devices giving blocks up */
    /* each line its own write, prefixed (`TEXT-IO <line>`): a kernel line can only land between two of them */
    L io = readall("/proc/pax-io", scratch, sizeof scratch);
    say("TEXT-IO begin");
    for (U i = 0, j = 0; io > 0 && i < (U)io; i = j + 1) {
        for (j = i; j < (U)io && scratch[j] != '\n'; j++) {}
        struct ln w; w.n = 0; ls(&w, "TEXT-IO ");
        for (U x = i; x < j; x++) lc(&w, scratch[x]);
        le(&w);
    }
    l.n = 0; ls(&l, "TEXT-IO end len "); lsd(&l, io); le(&l);
    /* TEXT-CLOSE: 100 opens of the padded file, each read whole and closed, give every frame back */
    settle(1);
    L m0 = memfree(), bad_open = 0, bad_len = 0;
    for (int i = 0; i < 100; i++) {
        L f = sc(NR_OPEN, "/proc/pax-cpus", 0, 0);
        if (f < 0) { bad_open++; continue; }
        L r = sc(NR_READ, f, again, sizeof again);
        if (r < 4096) bad_len++;
        sc(NR_CLOSE, f, 0, 0);
    }
    L m1 = memfree();
    l.n = 0; ls(&l, "TEXT-CLOSE opens 100 refused "); lsd(&l, bad_open); ls(&l, " short "); lsd(&l, bad_len);
    ls(&l, " memfree "); lsd(&l, m0); lc(&l, ' '); lsd(&l, m1); le(&l);
}
static void fail(void) {
    struct ln l;
    settle(0);
    say("TEXT-FAIL begin"); /* every refusal the test build logs from here is one of these opens' */
    for (int i = 1; i <= 12; i++) {
        L m0 = memfree();
        L fd = sc(NR_OPEN, "/proc/pax-cpus", 0, 0);
        L n = fd < 0 ? fd : sc(NR_READ, fd, body, sizeof body);
        if (fd >= 0) sc(NR_CLOSE, fd, 0, 0);
        L m1 = memfree();
        l.n = 0; ls(&l, "TEXT-FAIL open "); ld(&l, (U)i); ls(&l, " got "); lsd(&l, fd < 0 ? fd : 0);
        if (fd >= 0) { ls(&l, " len "); lsd(&l, n); ls(&l, " fnv "); lx(&l, fnv(body, n > 0 ? (U)n : 0), 16); }
        ls(&l, " memfree "); lsd(&l, m0); lc(&l, ' '); lsd(&l, m1); le(&l);
        if (fd >= 0) { form("open", body, n > 0 ? (U)n : 0); print_body(body, n > 0 ? (U)n : 0); return; }
    }
}
static void cap(void) {
    struct ln l;
    settle(1);
    for (int i = 1; i <= 2; i++) {
        L r0 = refused(), m0 = memfree();
        L fd = sc(NR_OPEN, "/proc/pax-cpus", 0, 0);
        L n = fd < 0 ? fd : sc(NR_READ, fd, body, sizeof body);
        if (fd >= 0) sc(NR_CLOSE, fd, 0, 0);
        L m1 = memfree(), r1 = refused();
        l.n = 0; ls(&l, "TEXT-CAP open "); ld(&l, (U)i); ls(&l, " got "); lsd(&l, fd < 0 ? fd : 0);
        if (fd >= 0) { ls(&l, " len "); lsd(&l, n); }
        ls(&l, " memfree "); lsd(&l, m0); lc(&l, ' '); lsd(&l, m1); ls(&l, " refused "); lsd(&l, r0); lc(&l, ' ');
        lsd(&l, r1); le(&l);
    }
    /* the files that take one frame open as before */
    L h = readall("/proc/pax-held", body, sizeof body);
    l.n = 0; ls(&l, "TEXT-CAP pax-held len "); lsd(&l, h); le(&l);
}
__attribute__((used)) void start_c(U *sp) {
    int argc = (int)sp[0];
    char **argv = (char **)(sp + 1);
    const char *mode = argc > 1 ? argv[1] : "";
    if (same(mode, "reads")) reads();
    else if (same(mode, "fail")) fail();
    else if (same(mode, "cap")) cap();
    else say("TEXT-PROBE usage: textprobe reads|fail|cap");
    say("TEXT-PROBE done");
    for (;;) sc(NR_EXIT_GROUP, 0, 0, 0);
}
/* The kernel enters with %rsp at argc; the call below leaves it 8 mod 16, as after any call. */
__attribute__((naked)) void _start(void) {
    __asm__ volatile("mov %rsp, %rdi\n\tand $-16, %rsp\n\tcall start_c\n\tud2");
}
