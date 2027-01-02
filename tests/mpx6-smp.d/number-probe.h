/* Numbers written to and read from a program's memory (pax#1346): kernel/uaccess puts a number that lies in one page there
   with one check and one store, and one that lies across a page end in two parts. Run after the clock answer's steps, on
   the shipped kernel; the probe prints raw counts, tests/mpx6-smp.d/clock-runtime.py decides.
     edge    `fstat` of one file into every place around a page end, its answer compared with that of a plain buffer, a
             byte at a time, and every byte beside it with what was there: whole (the buffer ends up to 8 bytes before the
             end, in one page), cross (1 to 143 bytes before it, the next page mapped, its frame another's), gone (the
             next page unmapped) and read-only (the next page so): -EFAULT for the last two and nothing written. mask:
             `rt_sigprocmask`, 8 bytes read and 8 written, each 1 to 7 bytes before the end. small: `pipe`, two numbers of
             4 bytes; `sched_setaffinity` of 3 bytes; `clock_gettime`, two of 8, the same way
     race    (2 or more processors) A calls `fstat` into a page P of a file's shared mapping, at a multiple of 8 and not,
             while B unmaps P and maps it again, and in every other round makes it read-only and writable again. A sees
             the page through a second mapping that stays. Each call answers 0 or -EFAULT; each number of the buffer is
             afterward as A left it, or zero (the kernel clears the buffer first), or the right one, never a mixture;
             and no other byte of the page has changed. `part` counts calls that answered 0 with some numbers not there:
             the page went between two numbers. Told, not judged: the kernel checks the buffer once, before the first. At least
             500 rounds, 500 answers and 50 refusals, or 60 s (`bound 1`) */
#define NU_NR_FSTAT 5
#define NU_SIZE 144
#define NU_CANARY 0xc7
static unsigned char nu_ref[NU_SIZE];
/* the numbers of struct stat, offset and width; the rest of it is zero */
static const unsigned char nu_at[][2] = {{0, 8}, {8, 8}, {16, 8}, {24, 4}, {28, 4}, {32, 4}, {36, 4}, {40, 8}, {48, 8}, {56, 8},
    {64, 8}, {72, 8}, {80, 8}, {88, 8}, {96, 8}, {104, 8}, {112, 8}, {120, 8}, {128, 8}, {136, 8}};
#define NU_FIELDS (sizeof nu_at / sizeof nu_at[0])
struct nu_case { U calls, answer, byte, beside; };
static void nu_fill(unsigned char *p, U n) { for (U i = 0; i < n; i++) p[i] = NU_CANARY; }
static void nu_say(const char *name, const struct nu_case *c) {
    struct ln l = {0};
    ls(&l, "SMP-NUMBER edge "); ls(&l, name); ls(&l, " calls "); ld(&l, c->calls); ls(&l, " bad-answers "); ld(&l, c->answer);
    ls(&l, " bad-bytes "); ld(&l, c->byte); ls(&l, " beside-changed "); ld(&l, c->beside); le(&l);
}
/* one fstat into p + at, of which p has `n` bytes that may be looked at: `want` 0 the answer there, else nothing */
static void nu_one(struct nu_case *c, L fd, unsigned char *p, U at, U n, L want) {
    c->calls++;
    if (sc(NU_NR_FSTAT, fd, p + at, 0) != want) c->answer++;
    for (U i = 0; i < n; i++) {
        int in = i >= at && i < at + NU_SIZE;
        unsigned char w = in && !want ? nu_ref[i - at] : NU_CANARY;
        if (p[i] != w) { if (in) c->byte++; else c->beside++; }
    }
}
/* the bytes of two pages that are not the `n` at `at` */
static void nu_beside(struct nu_case *c, const unsigned char *q, U at, U n) {
    for (U i = 0; i < 2 * 4096; i++) if ((i < at || i >= at + n) && q[i] != NU_CANARY) c->beside++;
}
static void nu_edge(L fd) {
    unsigned char *p = map(4 * 4096, PROT_RW, MAP_PRIVATE_ANON);
    struct nu_case c;
    if ((L)p < 0 && (L)p > -4096) exit_group(195);
    p[4096] = 1; p[3 * 4096] = 1; p[0] = 1; p[2 * 4096] = 1; /* the frames of pages 0 and 1 are not neighbors */
    c = (struct nu_case){0, 0, 0, 0};
    for (U a = 0; a <= 8; a++) { nu_fill(p, 2 * 4096); nu_one(&c, fd, p, 4096 - NU_SIZE - a, 2 * 4096, 0); }
    nu_say("whole", &c);
    c = (struct nu_case){0, 0, 0, 0};
    for (U k = 1; k < NU_SIZE; k++) { nu_fill(p, 2 * 4096); nu_one(&c, fd, p, 4096 - k, 2 * 4096, 0); }
    nu_say("cross", &c);
    c = (struct nu_case){0, 0, 0, 0};
    nu_fill(p, 2 * 4096);
    if (sc(NR_MPROTECT, p + 4096, 4096, PROT_R)) c.answer++;
    for (U k = 1; k < NU_SIZE; k++) nu_one(&c, fd, p, 4096 - k, 2 * 4096, -14);
    nu_say("read-only", &c);
    c = (struct nu_case){0, 0, 0, 0};
    if (sc(NR_MUNMAP, p + 4096, 4096, 0)) c.answer++;
    for (U k = 1; k < NU_SIZE; k++) nu_one(&c, fd, p, 4096 - k, 4096, -14);
    nu_say("gone", &c);
    /* a mask written across a page end and read back across another: 8 bytes got, 8 put */
    unsigned char *q = p + 2 * 4096;
    c = (struct nu_case){0, 0, 0, 0};
    U old = 0, set = 0;
    sc6(NR_SIGPROCMASK, 2, 0, (L)&old, 8, 0, 0);
    for (U k = 1; k < 8; k++) {
        U m = 0x1122334455620000ul | k << 12; /* no signal that is sent here, none that cannot be held */
        unsigned char *b = (unsigned char *)&m;
        nu_fill(q, 2 * 4096);
        for (int i = 0; i < 8; i++) q[4096 - k + (U)i] = b[i];
        c.calls += 2;
        if (sc6(NR_SIGPROCMASK, 2, (L)(q + 4096 - k), 0, 8, 0, 0)) c.answer++;
        set = 0;
        sc6(NR_SIGPROCMASK, 2, 0, (L)&set, 8, 0, 0);
        if (set != m) c.byte++;
        nu_fill(q, 2 * 4096);
        if (sc6(NR_SIGPROCMASK, 2, 0, (L)(q + 4096 - k), 8, 0, 0)) c.answer++;
        for (U i = 0; i < 2 * 4096; i++) {
            int in = i >= 4096 - k && i < 4096 - k + 8;
            if (q[i] != (in ? b[i - (4096 - k)] : NU_CANARY)) { if (in) c.byte++; else c.beside++; }
        }
    }
    sc6(NR_SIGPROCMASK, 2, (L)&old, 0, 8, 0, 0);
    nu_say("mask", &c);
    c = (struct nu_case){0, 0, 0, 0};
    for (U k = 1; k < 8; k++) {
        unsigned char *at = q + 4096 - k;
        int ends[2];
        nu_fill(q, 2 * 4096);
        c.calls++;
        if (sc(22 /* pipe */, at, 0, 0)) { c.answer++; continue; }
        for (U i = 0; i < 8; i++) ((unsigned char *)ends)[i] = at[i];
        char x = (char)(0x30 + k), y = 0; /* the two numbers are the two ends of one pipe */
        if (sc(NR_WRITE, ends[1], &x, 1) != 1 || sc(NR_READ, ends[0], &y, 1) != 1 || x != y) c.byte++;
        if (sc(NR_CLOSE, ends[0], 0, 0) || sc(NR_CLOSE, ends[1], 0, 0)) c.byte++;
        nu_beside(&c, q, 4096 - k, 8);
    }
    /* three bytes read: a mask that names a processor there is, and one that names none but the 17th (-EINVAL). Whether a
       thread then stays there is not asked: PAX takes the mask and does not act on it */
    U all = 0, one = started_cpus > 1 ? (1ul << (started_cpus > 16 ? 16 : started_cpus)) - 2 : 1;
    sc(204 /* sched_getaffinity */, 0, 8, &all);
    for (U k = 1; k < 3; k++) for (int none = 0; none < 2; none++) {
        U m = none ? 0x10000 : one;
        nu_fill(q, 2 * 4096);
        for (U i = 0; i < 3; i++) q[4096 - k + i] = (unsigned char)(m >> (8 * i));
        c.calls++;
        if (sc(203 /* sched_setaffinity */, 0, 3, q + 4096 - k) != (none && started_cpus <= 16 ? -22 : 0)) c.answer++;
        nu_beside(&c, q, 4096 - k, 3);
        sc(203, 0, 8, &all);
    }
    for (U k = 1; k < 16; k++) {
        U a[2], b[2], t[2];
        nu_fill(q, 2 * 4096);
        c.calls++;
        sc(228 /* clock_gettime */, 1, a, 0);
        if (sc(228, 1, q + 4096 - k, 0)) c.answer++;
        sc(228, 1, b, 0);
        for (U i = 0; i < 16; i++) ((unsigned char *)t)[i] = q[4096 - k + i];
        if (t[1] >= CL_SEC || t[0] * CL_SEC + t[1] < a[0] * CL_SEC + a[1] || t[0] * CL_SEC + t[1] > b[0] * CL_SEC + b[1]) c.byte++;
        nu_beside(&c, q, 4096 - k, 16);
    }
    nu_say("small", &c);
    sc(NR_MUNMAP, p, 4 * 4096, 0);
}
static struct { volatile U go, stop; U p, alias; L fd, file; volatile U calls, zero, efault, other, torn, outside, part, rounds, bbad; } nu;
static void nu_a(void *arg) {
    (void)arg;
    unsigned char *v = (unsigned char *)nu.alias;
    while (!nu.go) {}
    for (U n = 0; !nu.stop; n++) {
        U at = 1024 + (n & 1) * 3;
        nu_fill(v + at, NU_SIZE);
        L r = sc(NU_NR_FSTAT, nu.fd, nu.p + at, 0);
        U right = 0;
        for (U f = 0; f < NU_FIELDS; f++) {
            const unsigned char *x = v + at + nu_at[f][0], *w = nu_ref + nu_at[f][0];
            U same = 0, none = 0, clear = 0;
            for (U i = 0; i < nu_at[f][1]; i++) { same += x[i] == w[i]; none += x[i] == NU_CANARY; clear += !x[i]; }
            if (same == nu_at[f][1]) right++;
            else if (none != nu_at[f][1] && clear != nu_at[f][1]) nu.torn++;
        }
        if (r == 0) { nu.zero++; if (right != NU_FIELDS) nu.part++; }
        else if (r == -14) nu.efault++;
        else nu.other++;
        nu_fill(v + at, NU_SIZE);
        for (U i = 0; i < 4096; i++) if (v[i] != NU_CANARY) { nu.outside++; v[i] = NU_CANARY; }
        nu.calls++;
    }
}
static void nu_b(void *arg) {
    (void)arg;
    while (!nu.go) {}
    for (U n = 0; !nu.stop; n++) {
        U until = rdtsc() + tsc_hz / 50000; /* 20 us of A's calls with the page there, and 20 without */
        while (rdtsc() < until) {}
        if (n & 1) { if (sc(NR_MPROTECT, nu.p, 4096, PROT_R)) nu.bbad++; }
        else if (sc(NR_MUNMAP, nu.p, 4096, 0)) nu.bbad++;
        until = rdtsc() + tsc_hz / 50000;
        while (rdtsc() < until) {}
        if (n & 1) { if (sc(NR_MPROTECT, nu.p, 4096, PROT_RW)) nu.bbad++; }
        else if (sc6(NR_MMAP, (L)nu.p, 4096, PROT_RW, 1 /* MAP_SHARED */ | MAP_FIXED, nu.file, 0) != (L)nu.p) nu.bbad++;
        nu.rounds++;
    }
}
static void nu_race(L fd) {
    struct ln l = {0};
    if (started_cpus < 2) { say("SMP-NUMBER race not-asked one processor"); return; }
    nu.fd = fd;
    nu.file = cl_file("/number-shared", CL_O_RDWR);
    L v = nu.file < 0 ? nu.file : sc6(NR_MMAP, 0, 4096, PROT_RW, 1, nu.file, 0);
    L p = nu.file < 0 ? nu.file : sc6(NR_MMAP, 0, 4096, PROT_RW, 1, nu.file, 0);
    if ((v < 0 && v > -4096) || (p < 0 && p > -4096)) { ls(&l, "SMP-NUMBER race unmapped errno "); lsd(&l, v < 0 && v > -4096 ? v : p); le(&l); return; }
    nu.alias = (U)v; nu.p = (U)p;
    nu_fill((unsigned char *)v, 4096);
    static struct thr ta, tb;
    nu.go = nu.stop = 0;
    if (spawn(&ta, nu_a, 0) < 0 || spawn(&tb, nu_b, 0) < 0) exit_group(196);
    U t0 = rdtsc(), cap = t0 + 60 * tsc_hz;
    int bound = 0;
    nu.go = 1;
    while (!(nu.rounds >= 500 && nu.zero >= 500 && nu.efault >= 50)) {
        if (rdtsc() >= cap) { bound = 1; break; }
        sc(NR_YIELD, 0, 0, 0);
    }
    nu.stop = 1;
    join(&ta); join(&tb);
    ls(&l, "SMP-NUMBER race rounds "); ld(&l, nu.rounds); ls(&l, " calls "); ld(&l, nu.calls); ls(&l, " zero "); ld(&l, nu.zero);
    ls(&l, " efault "); ld(&l, nu.efault); ls(&l, " other "); ld(&l, nu.other); ls(&l, " torn "); ld(&l, nu.torn);
    ls(&l, " outside "); ld(&l, nu.outside); ls(&l, " part "); ld(&l, nu.part); ls(&l, " b-bad "); ld(&l, nu.bbad);
    ls(&l, " bound "); ld(&l, (U)bound); le(&l);
    sc(NR_MUNMAP, v, 4096, 0);
    sc(NR_MUNMAP, p, 4096, 0);
    sc(NR_CLOSE, nu.file, 0, 0);
}
static void nu_all(void) {
    L fd = sc(NR_OPEN, "/bin/smpprobe", 0, 0);
    if (fd < 0 || sc(NU_NR_FSTAT, fd, nu_ref, 0)) { say("SMP-NUMBER no file to ask about"); return; }
    nu_edge(fd);
    nu_race(fd);
    sc(NR_CLOSE, fd, 0, 0);
}
