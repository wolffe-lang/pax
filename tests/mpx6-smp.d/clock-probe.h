/* The clock answer: clock_gettime (228), time (201) and gettimeofday (96) answered before the kernel lock by
   kernel/fastcall's dispatch, when every target of the call lies inside one page of the caller's own memory that is
   present and writable (no file's page, no copy-on-write page, no page to back first). Every other call goes the
   locked way and is answered as before. The probe prints raw counts; tests/mpx6-smp.d/clock-runtime.py decides.
   Whether a call took the kernel lock is read from the kernel's own counters around it: /proc/pax-held's `other`
   class (the clock calls' class) and /proc/pax-cpus' `fast answers` less its `wakes` (the clock answers).
     taken    one thread, 10,000 calls each of the 12 clocks, time (NULL and a pointer) and gettimeofday (tv; tv and tz)
     forked   a forked and exec'd process (`/bin/smpprobe clock-forked`), from its own main thread, as every compiler
              process calls: 20,000 MONOTONIC calls into a private page, the fast line's trace refusals beside them
     agree    for each clock, 1,000 triples fast, locked (a target across a page boundary), fast: ordered,
              with progress between ticks; gettimeofday, time and the wall clock's offset beside them
     backed   an untouched MAP_NORESERVE page: the first call backs it the locked way, the second is answered fast
     cow      a private file mapping's page, read first (the file's page, read-only): the first call copies it the
              locked way and the file keeps its bytes, the second is answered fast
     file     a shared file mapping's page and a shared anonymous page: every call the locked way, the file showing it
     cross    a target across a page boundary, the next page mapped and not: the locked way each time, all or nothing
     refuse   NULL, the kernel half, a read-only and a PROT_NONE page, clocks 12, 0x7fffffff and -1, gettimeofday's tz
              and time's tloc read-only: the locked path's errno, the page unchanged
     mono     2 x processors threads reading MONOTONIC and REALTIME against two shared high waters, a third of
              them the locked way, while one sets the wall clock every millisecond: at least 2 s, then until 100 sets
              and 100,000 readings, at most 20 s (the time taken and a bound met printed)
     unmap    (2 or more processors) per pair of threads, A reads the clock into page P while B, every round, lets it
              for 100 us, unmaps P, maps a fresh page Q elsewhere, reads it (zero), fills it, watches the fill for 5 ms,
              unmaps Q and maps P again: a store into P's frame after its unmap shows in Q's watch. At least 2 s, then
              until 1,000 rounds, 100 reads of P unmapped and 100,000 answers before the lock (when, `floors-ms`), or a
              whole second with no round (a stall), or 120 s; the rounds of each whole second printed (`unmap-persec`).
              A slow host runs on to its floors; the judge holds the 20 s bound where the run is timed
   Each guest case pairs its calls with a control of 64 calls into an aligned private page (`control`), which the
   clock answer must take: a kernel without it is red there first. */
#define CL_NR_TIME 201
#define CL_NR_GTOD 96
#define CL_NR_SETTIME 227
#define CL_NR_SETTOD 164
#define CL_NR_PREAD 17
#define CL_NS 10000000ul /* kernel/timer's PERIOD_NS */
#define CL_SEC 1000000000ul
#define CL_CANARY 0xa5a5a5a5a5a5a5a5ul
#define CL_PAGES 64
#define CL_FILL 0x5a3c96e1a5c3690ful /* the unmap watch's fill, each word XOR its index: no clock value */
#define CL_BOUND_S 20 /* the mono and unmap steps' bound: their floors unmet by then is red by name */
#define CL_UNMAP_CAP_S 120 /* the unmap step's cap: it runs on past CL_BOUND_S while every second makes rounds */
#define CL_FORKED_CALLS 20000 /* clock-runtime.py's FORKED_CALLS */
static char cl_buf[32768];
struct cl_snap { L other, answers, wakes; };
/* the number after `name` on the first line of buf (n bytes) that starts with `head`; -1 without it */
static L cl_num(const char *buf, L n, const char *head, const char *name) {
    U hl = 0, nl = 0;
    while (head[hl]) hl++;
    while (name[nl]) nl++;
    for (L i = 0; i < n; i++) {
        if (i && buf[i - 1] != '\n') continue;
        U k = 0;
        while (k < hl && i + (L)k < n && buf[i + k] == head[k]) k++;
        if (k < hl) continue;
        for (L j = i; j < n && buf[j] != '\n'; j++) {
            U m = 0;
            while (m < nl && j + (L)m < n && buf[j + m] == name[m]) m++;
            if (m < nl) continue;
            L v = 0, at = j + (L)nl;
            if (at >= n || buf[at] < '0' || buf[at] > '9') continue;
            for (; at < n && buf[at] >= '0' && buf[at] <= '9'; at++) v = v * 10 + (buf[at] - '0');
            return v;
        }
        return -1;
    }
    return -1;
}
static void cl_take(struct cl_snap *s) {
    L n = readfile("/proc/pax-held", cl_buf, sizeof cl_buf);
    s->other = n > 0 ? cl_num(cl_buf, n, "klock-held takes", " other ") : -1;
    n = readfile("/proc/pax-cpus", cl_buf, sizeof cl_buf);
    s->answers = n > 0 ? cl_num(cl_buf, n, "fast answers", "fast answers ") : -1;
    s->wakes = n > 0 ? cl_num(cl_buf, n, "fast answers", " wakes ") : -1;
}
/* `other O answers A` over [a, b]: the lock's clock-class takes, and the fast answers less the fast wakes */
static void cl_delta(struct ln *l, const struct cl_snap *a, const struct cl_snap *b) {
    ls(l, " other ");
    if (a->other < 0 || b->other < 0) lc(l, '-'); else lsd(l, b->other - a->other);
    ls(l, " answers ");
    if (a->answers < 0 || b->answers < 0 || a->wakes < 0 || b->wakes < 0) lc(l, '-');
    else lsd(l, (b->answers - b->wakes) - (a->answers - a->wakes));
}
static L cg(L clk, void *tp) { return sc(NR_CLOCK_GETTIME, clk, tp, 0); }
static U *cl_page(U pages) {
    U *p = map(pages * 4096, PROT_RW, MAP_PRIVATE_ANON);
    if ((L)p < 0 && (L)p > -4096) exit_group(190);
    for (U i = 0; i < pages; i++) p[i * 512] = 0;
    return p;
}
static U *cl_ctl; /* the controls' aligned private page */
/* the control: 64 calls into an aligned private page, which the clock answer takes */
static void cl_control(struct ln *l) {
    struct cl_snap a, b;
    cl_take(&a);
    U bad = 0;
    for (int i = 0; i < 64; i++) if (cg(1, cl_ctl) != 0) bad++;
    cl_take(&b);
    ls(l, " control-bad "); ld(l, bad);
    ls(l, " control-other "); if (a.other < 0 || b.other < 0) lc(l, '-'); else lsd(l, b.other - a.other);
    ls(l, " control-answers ");
    if (a.answers < 0 || b.answers < 0) lc(l, '-'); else lsd(l, (b.answers - b.wakes) - (a.answers - a.wakes));
}
static int cl_written(const U *t) { return t[0] != CL_CANARY && t[1] != CL_CANARY && t[1] < CL_SEC; }

/* --- taken ------------------------------------------------------------------------------------------------------- */
static void cl_taken(void) {
    U *t = cl_page(1);
    struct cl_snap a, b;
    U bad = 0, calls = 0;
    cl_take(&a);
    for (L c = 0; c < 12; c++)
        for (int i = 0; i < 10000; i++, calls++) if (cg(c, t) != 0) bad++;
    for (int i = 0; i < 10000; i++, calls++) if (sc(CL_NR_TIME, 0, 0, 0) <= 0) bad++;
    for (int i = 0; i < 10000; i++, calls++) if (sc(CL_NR_TIME, t, 0, 0) <= 0) bad++;
    for (int i = 0; i < 10000; i++, calls++) if (sc(CL_NR_GTOD, t, 0, 0) != 0) bad++;
    for (int i = 0; i < 10000; i++, calls++) if (sc(CL_NR_GTOD, t, t + 2, 0) != 0) bad++;
    cl_take(&b);
    struct ln l = {0};
    ls(&l, "SMP-CLOCK taken calls "); ld(&l, calls); ls(&l, " bad "); ld(&l, bad); cl_delta(&l, &a, &b); le(&l);
}

/* --- forked ------------------------------------------------------------------------------------------------------ */
/* /proc/pax-cpus' `fast` line: its refusals for a trace word (`trace N`); -1 without it */
static L cl_trace(void) {
    L n = readfile("/proc/pax-cpus", cl_buf, sizeof cl_buf);
    return n > 0 ? cl_num(cl_buf, n, "fast answers", " trace ") : -1;
}
/* the exec'd program (`/bin/smpprobe clock-forked`): a forked process's own main thread, its trace record holding its
   parent's id and its exec's thread id, calls into an aligned private page; its counts, its parent, then exit 0 */
static void cl_forked_child(void) {
    U *t = cl_page(1);
    struct cl_snap a, b;
    U bad = 0;
    L t0 = cl_trace();
    cl_take(&a);
    for (int i = 0; i < CL_FORKED_CALLS; i++) if (cg(1, t) != 0) bad++;
    cl_take(&b);
    L t1 = cl_trace();
    struct ln l = {0};
    ls(&l, "SMP-CLOCK forked calls "); ld(&l, CL_FORKED_CALLS); ls(&l, " bad "); ld(&l, bad); cl_delta(&l, &a, &b);
    ls(&l, " trace "); if (t0 < 0 || t1 < 0) lc(&l, '-'); else lsd(&l, t1 - t0);
    ls(&l, " ppid "); lsd(&l, sc(NR_GETPPID, 0, 0, 0)); le(&l);
    exit_group(0);
}
/* the probe forks, the child execs the probe's clock-forked mode, the probe waits: the child's status */
static void cl_forked(void) {
    struct ln l = {0};
    L pid = fork();
    if (pid == 0) {
        char *argv[] = { "/bin/smpprobe", "clock-forked", 0 };
        sc(NR_EXECVE, argv[0], argv, envp);
        exit_group(66);
    }
    int st = -1;
    L r = pid > 0 ? wait4(pid, &st, 0, 0) : pid;
    ls(&l, "SMP-CLOCK forked-status ");
    if (pid <= 0 || r != pid) { ls(&l, "unread "); lsd(&l, r); } else lsd(&l, st);
    le(&l);
}

/* --- agree ------------------------------------------------------------------------------------------------------- */
static U cl_tsc_ticks(U cycles) { U per = tsc_hz / 100; return cycles / (per ? per : 1) + 1; } /* 10 ms ticks, plus one */
static void cl_agree(void) {
    U *t = cl_page(1), *x = cl_page(2);
    U *cross = (U *)((char *)x + 4096 - 8); /* 16 bytes across the boundary: the locked way */
    struct cl_snap a, b;
    struct ln l = {0};
    U fast = 0, locked = 0;
    cl_take(&a);
    for (L c = 0; c < 12; c++) {
        U bad = 0, order = 0, fine = 0, jumps = 0, maxk = 0;
        U q[2] = {0};
        if (sc(229, c, q, 0) || q[0] || !q[1]) bad++;
        for (int i = 0; i < 1000; i++) {
            U t0 = rdtsc();
            L r1 = cg(c, t);
            U f = t[0] * CL_SEC + t[1], f1 = t[1];
            L r2 = cg(c, cross);
            U g = cross[0] * CL_SEC + cross[1], g1 = cross[1];
            L r3 = cg(c, t);
            U h = t[0] * CL_SEC + t[1], h1 = t[1];
            U t1 = rdtsc();
            fast += 2; locked++;
            if (r1 || r2 || r3 || f1 >= CL_SEC || g1 >= CL_SEC || h1 >= CL_SEC) { bad++; continue; }
            if (f > g || g > h) order++;
            /* Both paths must actually advance within a tick. */
            if (q[1] == CL_NS) {
                if (f % CL_NS || g % CL_NS || h % CL_NS) bad++;
            } else if (f < g && g < h && h - f < CL_NS) fine++;
            U k = (h >= f ? h - f : f - h) / CL_NS;
            if (k > maxk) maxk = k;
            if (k > cl_tsc_ticks(t1 - t0)) jumps++;
        }
        l.n = 0; ls(&l, "SMP-CLOCK agree clock "); ld(&l, (U)c); ls(&l, " triples 1000 bad "); ld(&l, bad);
        ls(&l, " order "); ld(&l, order); ls(&l, " step "); ld(&l, q[1]); ls(&l, " fine "); ld(&l, fine); ls(&l, " jumps "); ld(&l, jumps);
        ls(&l, " maxk "); ld(&l, maxk); le(&l);
    }
    /* gettimeofday (fast and the locked way), time (fast and the locked way) and the wall clock's offset from the
       monotonic one, between two fast REALTIME reads */
    U *tvx = (U *)((char *)x + 4096 - 8), *tlx = (U *)((char *)x + 4096 - 4);
    U bad = 0, order = 0, emin = ~0ul, emax = 0, missed = 0;
    for (int i = 0; i < 1000; i++) {
        L r0 = cg(0, t);
        U r = t[0] * CL_SEC + t[1];
        L m0 = cg(1, t + 2);
        U m = t[2] * CL_SEC + t[3];
        L g0 = sc(CL_NR_GTOD, t + 4, 0, 0);
        U g = t[4] * CL_SEC + t[5] * 1000, gu = t[5];
        L gl0 = sc(CL_NR_GTOD, tvx, 0, 0);
        U gl = tvx[0] * CL_SEC + tvx[1] * 1000, glu = tvx[1];
        L s = sc(CL_NR_TIME, 0, 0, 0);
        L sl = sc(CL_NR_TIME, tlx, 0, 0);
        L r20 = cg(0, t + 6);
        U r2 = t[6] * CL_SEC + t[7];
        fast += 5; locked += 2;
        if (r0 || m0 || g0 || gl0 || r20 || s <= 0 || sl <= 0 || gu >= 1000000 || glu >= 1000000) { bad++; continue; }
        if (g + 999 < r || g > r2 || gl + 999 < g || gl > r2 || (U)s < r / CL_SEC || (U)s > r2 / CL_SEC ||
            (U)sl < (U)s || (U)sl > r2 / CL_SEC) order++;
        /* The epoch is integral seconds. Its sum with this monotonic
           sample must land inside the surrounding wall reads. */
        U e = r >= m ? (r - m + CL_SEC - 1) / CL_SEC * CL_SEC : 0;
        if (e + m < r || e + m > r2) missed++;
        if (e < emin) emin = e;
        if (e > emax) emax = e;
    }
    cl_take(&b);
    l.n = 0; ls(&l, "SMP-CLOCK agree tod rounds 1000 bad "); ld(&l, bad); ls(&l, " order "); ld(&l, order);
    ls(&l, " epoch-min "); ld(&l, emin); ls(&l, " epoch-max "); ld(&l, emax); ls(&l, " epoch-missed ");
    ld(&l, missed); le(&l);
    l.n = 0; ls(&l, "SMP-CLOCK agree window fast "); ld(&l, fast); ls(&l, " locked "); ld(&l, locked);
    cl_delta(&l, &a, &b); le(&l);
}

/* --- the refusals, each with its control -------------------------------------------------------------------------- */
/* `SMP-CLOCK case NAME calls N ok K other O answers A` then the case's own words and the control's */
static void cl_case_head(struct ln *l, const char *name, U calls, U ok, const struct cl_snap *a, const struct cl_snap *b) {
    l->n = 0; ls(l, "SMP-CLOCK case "); ls(l, name); ls(l, " calls "); ld(l, calls); ls(l, " ok "); ld(l, ok);
    cl_delta(l, a, b);
}
/* one call into each of `n` pages of `m` (at offset 64), the value checked there */
static U cl_round(U *m, U n, L clk) {
    U ok = 0;
    for (U p = 0; p < n; p++) {
        U *t = m + p * 512 + 8;
        if (cg(clk, t) == 0 && cl_written(t)) ok++;
    }
    return ok;
}
static void cl_canary(U *m, U n) { for (U p = 0; p < n; p++) { m[p * 512 + 8] = CL_CANARY; m[p * 512 + 9] = CL_CANARY; } }
static void cl_backed(void) {
    struct cl_snap a, b;
    struct ln l = {0};
    U *m = map(CL_PAGES * 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_NORESERVE);
    if ((L)m < 0 && (L)m > -4096) { l.n = 0; ls(&l, "SMP-CLOCK case backed unmapped errno "); ld(&l, (U)-(L)m); le(&l); return; }
    for (int r = 1; r <= 2; r++) {
        cl_take(&a);
        U ok = cl_round(m, CL_PAGES, 1); /* the first round backs each page (untouched until its call) */
        cl_take(&b);
        cl_case_head(&l, r == 1 ? "backed-1" : "backed-2", CL_PAGES, ok, &a, &b);
        cl_control(&l); le(&l);
        cl_canary(m, CL_PAGES);
    }
}
/* a file of CL_PAGES pages, every byte 0x5a, made in the root's tree; its descriptor, opened `flags` */
#define CL_O_RDWR 2
#define CL_O_CREAT_TRUNC 0x240
static L cl_file(const char *path, L flags) {
    L fd = sc(NR_OPEN, path, CL_O_RDWR | CL_O_CREAT_TRUNC, 0644);
    if (fd < 0) return fd;
    static unsigned char page[4096];
    memset(page, 0x5a, sizeof page);
    for (int i = 0; i < CL_PAGES; i++) if (sc(NR_WRITE, fd, page, sizeof page) != (L)sizeof page) { sc(NR_CLOSE, fd, 0, 0); return -5; }
    sc(NR_CLOSE, fd, 0, 0);
    return sc(NR_OPEN, path, flags, 0);
}
/* how many pages of the file at `fd` no longer hold 0x5a in the 16 bytes at offset 64 */
static U cl_file_changed(L fd) {
    U changed = 0;
    for (U p = 0; p < CL_PAGES; p++) {
        U w[2] = {0, 0};
        if (sc6(CL_NR_PREAD, fd, (L)w, 16, (L)(p * 4096 + 64), 0, 0) != 16 || w[0] != 0x5a5a5a5a5a5a5a5aul ||
            w[1] != 0x5a5a5a5a5a5a5a5aul) changed++;
    }
    return changed;
}
/* how many pages of the file at `fd` show the clock value the mapping `m` shows at offset 64 */
static U cl_file_shows(L fd, U *m) {
    U shows = 0;
    for (U p = 0; p < CL_PAGES; p++) {
        U w[2] = {0, 0};
        if (sc6(CL_NR_PREAD, fd, (L)w, 16, (L)(p * 4096 + 64), 0, 0) == 16 && w[0] == m[p * 512 + 8] &&
            w[1] == m[p * 512 + 9] && w[1] < CL_SEC) shows++;
    }
    return shows;
}
static void cl_cow(void) {
    struct cl_snap a, b;
    struct ln l = {0};
    L fd = cl_file("/clock-cow", CL_O_RDWR);
    U *m = fd < 0 ? (U *)fd : (U *)sc6(NR_MMAP, 0, CL_PAGES * 4096, PROT_RW, 2 /* MAP_PRIVATE */, fd, 0);
    if ((L)m < 0 && (L)m > -4096) { l.n = 0; ls(&l, "SMP-CLOCK case cow unmapped errno "); ld(&l, (U)-(L)m); le(&l); return; }
    volatile U sink = 0;
    for (U p = 0; p < CL_PAGES; p++) sink += m[p * 512]; /* read first: each leaf the file's own page */
    for (int r = 1; r <= 2; r++) {
        cl_take(&a);
        U ok = cl_round(m, CL_PAGES, 0);
        cl_take(&b);
        cl_case_head(&l, r == 1 ? "cow-1" : "cow-2", CL_PAGES, ok, &a, &b);
        ls(&l, " file-changed "); ld(&l, cl_file_changed(fd));
        cl_control(&l); le(&l);
    }
    sc(NR_MUNMAP, m, CL_PAGES * 4096, 0);
    sc(NR_CLOSE, fd, 0, 0);
}
static void cl_shared(void) {
    struct cl_snap a, b;
    struct ln l = {0};
    L fd = cl_file("/clock-shared", CL_O_RDWR);
    U *m = fd < 0 ? (U *)fd : (U *)sc6(NR_MMAP, 0, CL_PAGES * 4096, PROT_RW, 1 /* MAP_SHARED */, fd, 0);
    if ((L)m < 0 && (L)m > -4096) { l.n = 0; ls(&l, "SMP-CLOCK case file unmapped errno "); ld(&l, (U)-(L)m); le(&l); return; }
    volatile U sink = 0;
    for (U p = 0; p < CL_PAGES; p++) sink += m[p * 512];
    for (int r = 1; r <= 2; r++) {
        cl_take(&a);
        U ok = cl_round(m, CL_PAGES, 0);
        cl_take(&b);
        cl_case_head(&l, r == 1 ? "file-1" : "file-2", CL_PAGES, ok, &a, &b);
        ls(&l, " file-shows "); ld(&l, cl_file_shows(fd, m));
        cl_control(&l); le(&l);
    }
    sc(NR_MUNMAP, m, CL_PAGES * 4096, 0);
    sc(NR_CLOSE, fd, 0, 0);
    U *s = map(CL_PAGES * 4096, PROT_RW, MAP_SHARED_ANON); /* shared memory: also a borrowed page */
    if ((L)s < 0 && (L)s > -4096) { l.n = 0; ls(&l, "SMP-CLOCK case shmem unmapped errno "); ld(&l, (U)-(L)s); le(&l); return; }
    for (U p = 0; p < CL_PAGES; p++) s[p * 512] = 1;
    cl_canary(s, CL_PAGES);
    cl_take(&a);
    U ok = cl_round(s, CL_PAGES, 0);
    cl_take(&b);
    cl_case_head(&l, "shmem", CL_PAGES, ok, &a, &b);
    cl_control(&l); le(&l);
}
static void cl_cross(void) {
    struct cl_snap a, b;
    struct ln l = {0};
    U *x = cl_page(2);
    U *t = (U *)((char *)x + 4096 - 8);
    U ok = 0;
    cl_take(&a);
    for (int i = 0; i < 200; i++) {
        t[0] = t[1] = CL_CANARY;
        if (cg(0, t) == 0 && cl_written(t)) ok++;
    }
    cl_take(&b);
    cl_case_head(&l, "cross-mapped", 200, ok, &a, &b);
    cl_control(&l); le(&l);
    U *y = cl_page(2);
    sc(NR_MUNMAP, (char *)y + 4096, 4096, 0);
    U *u = (U *)((char *)y + 4096 - 8);
    u[0] = CL_CANARY;
    ok = 0;
    cl_take(&a);
    for (int i = 0; i < 200; i++) if (cg(0, u) == -14) ok++;
    cl_take(&b);
    cl_case_head(&l, "cross-unmapped", 200, ok, &a, &b);
    ls(&l, " unchanged "); ld(&l, u[0] == CL_CANARY);
    cl_control(&l); le(&l);
}
static void cl_refuse_one(const char *name, L nr, L a0, L a1, L want, volatile U *watch) {
    struct cl_snap a, b;
    struct ln l = {0};
    U before = watch ? watch[0] : 0, ok = 0;
    cl_take(&a);
    for (int i = 0; i < 100; i++) if (sc(nr, a0, a1, 0) == want) ok++;
    cl_take(&b);
    cl_case_head(&l, name, 100, ok, &a, &b);
    ls(&l, " unchanged "); ld(&l, watch ? watch[0] == before : 1);
    cl_control(&l); le(&l);
}
static void cl_refuse(void) {
    U *ro = map(4096, PROT_R, MAP_PRIVATE_ANON), *none = map(4096, PROT_NONE, MAP_PRIVATE_ANON);
    if (((L)ro < 0 && (L)ro > -4096) || ((L)none < 0 && (L)none > -4096)) exit_group(191);
    volatile U sink = ro[0]; (void)sink; /* present, read-only */
    U *t = cl_page(1);
    cl_refuse_one("null", NR_CLOCK_GETTIME, 1, 0, -14, 0);
    cl_refuse_one("kernel-half", NR_CLOCK_GETTIME, 1, (L)0xffff800000001000ul, -14, 0);
    cl_refuse_one("read-only", NR_CLOCK_GETTIME, 1, (L)ro, -14, ro);
    cl_refuse_one("prot-none", NR_CLOCK_GETTIME, 1, (L)none, -14, 0);
    cl_refuse_one("clock-12", NR_CLOCK_GETTIME, 12, (L)t, -22, 0);
    cl_refuse_one("clock-7fffffff", NR_CLOCK_GETTIME, 0x7fffffff, (L)t, -22, 0);
    cl_refuse_one("clock-minus-1", NR_CLOCK_GETTIME, -1, (L)t, -22, 0);
    cl_refuse_one("tod-tz-read-only", CL_NR_GTOD, (L)t, (L)ro, -14, ro);
    cl_refuse_one("time-read-only", CL_NR_TIME, (L)ro, 0, -14, ro);
}

/* --- mono -------------------------------------------------------------------------------------------------------- */
struct cl_rd { int locked; U *tp; U reads, back, bad; };
static struct cl_rd cl_rds[64];
static volatile U cl_hw[2];
static volatile int cl_go, cl_stop;
static volatile U cl_tried, cl_refused, cl_answered;
static volatile L cl_lastrc;
static void cl_reader(void *arg) {
    struct cl_rd *r = arg;
    while (!cl_go) {}
    for (U i = 0; !cl_stop; i++) {
        int c = (int)(i & 1); /* REALTIME and MONOTONIC in turn */
        U h = __atomic_load_n(&cl_hw[c], __ATOMIC_SEQ_CST);
        if (cg(c, r->tp) != 0 || r->tp[1] >= CL_SEC) { r->bad++; continue; }
        U v = r->tp[0] * CL_SEC + r->tp[1];
        r->reads++;
        if (v < h) r->back++;
        U cur = h;
        while (v > cur && !__atomic_compare_exchange_n(&cl_hw[c], &cur, v, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {}
    }
}
static void cl_setter(void *arg) {
    U *t = arg;
    while (!cl_go) {}
    while (!cl_stop) {
        cg(0, t);
        U ts[2] = { t[0] + 3600, 0 }, tv[2] = { t[0] > 3600 ? t[0] - 3600 : 1, 0 };
        L a = sc(CL_NR_SETTIME, 0, ts, 0), b = sc(CL_NR_SETTOD, tv, 0, 0);
        cl_tried += 2;
        cl_refused += (a < 0) + (b < 0);
        cl_answered += (a == 0) + (b == 0);
        if (a != 0) cl_lastrc = a;
        if (b != 0) cl_lastrc = b;
        U until = rdtsc() + tsc_hz / 1000;
        while (rdtsc() < until && !cl_stop) {}
    }
}
/* the readers' readings so far (each reader's own count, read as it stands) */
static U cl_reads_now(int readers) {
    U n = 0;
    for (int i = 0; i < readers; i++) n += *(volatile U *)&cl_rds[i].reads;
    return n;
}
static U cl_epoch(U *t) { cg(0, t); U r = t[0] * CL_SEC + t[1]; cg(1, t + 2); U m = t[2] * CL_SEC + t[3]; return r >= m ? r - m : 0; }
static void cl_mono(void) {
    int n = (int)(started_cpus > 0 ? started_cpus : 1), readers = 2 * n > 63 ? 63 : 2 * n, locked = readers / 3;
    if (locked < 1) locked = 1;
    U *own = cl_page(1), *pages = cl_page((U)readers * 2);
    U e0 = cl_epoch(own);
    cl_go = cl_stop = 0; cl_hw[0] = cl_hw[1] = 0; cl_tried = cl_refused = cl_answered = 0; cl_lastrc = 0;
    struct thr th[64], st;
    for (int i = 0; i < readers; i++) {
        cl_rds[i].locked = i < locked;
        cl_rds[i].tp = cl_rds[i].locked ? (U *)((char *)pages + (U)i * 8192 + 4096 - 8) : pages + (U)i * 1024 + 8;
        cl_rds[i].reads = cl_rds[i].back = cl_rds[i].bad = 0;
        if (spawn(&th[i], cl_reader, &cl_rds[i]) < 0) exit_group(192);
    }
    U *sp = cl_page(1);
    if (spawn(&st, cl_setter, sp) < 0) exit_group(193);
    struct cl_snap a, b;
    cl_take(&a);
    cl_go = 1;
    /* At least 2 s, then until the floors are met (100 sets, 100,000 readings): each refused set prints a kernel
       line, so the sets' pace is the console's; bounded at CL_BOUND_S, a bound met is said (`bound 1`) */
    U t0 = rdtsc(), floor_at = t0 + 2 * tsc_hz, cap = t0 + CL_BOUND_S * tsc_hz;
    int bound = 0;
    for (;;) {
        U now = rdtsc();
        if (now >= floor_at && cl_tried >= 100 && cl_reads_now(readers) >= 100000) break;
        if (now >= cap) { bound = 1; break; }
    }
    U t1 = rdtsc();
    cl_stop = 1;
    for (int i = 0; i < readers; i++) join(&th[i]);
    join(&st);
    cl_take(&b);
    U e1 = cl_epoch(own);
    U reads = 0, fast = 0, back = 0, bad = 0;
    for (int i = 0; i < readers; i++) {
        reads += cl_rds[i].reads; back += cl_rds[i].back; bad += cl_rds[i].bad;
        if (!cl_rds[i].locked) fast += cl_rds[i].reads + cl_rds[i].bad;
    }
    struct ln l = {0};
    ls(&l, "SMP-CLOCK mono threads "); ld(&l, (U)readers); ls(&l, " locked "); ld(&l, (U)locked);
    ls(&l, " reads "); ld(&l, reads); ls(&l, " fast-reads "); ld(&l, fast); ls(&l, " back "); ld(&l, back);
    ls(&l, " bad "); ld(&l, bad); ls(&l, " sets "); ld(&l, cl_tried); ls(&l, " refused "); ld(&l, cl_refused);
    ls(&l, " answered "); ld(&l, cl_answered); ls(&l, " lastrc "); lsd(&l, cl_lastrc);
    ls(&l, " epoch-before "); ld(&l, e0); ls(&l, " epoch-after "); ld(&l, e1);
    ls(&l, " elapsed-ms "); ld(&l, us_of(t1 - t0) / 1000); ls(&l, " bound "); ld(&l, (U)bound);
    cl_delta(&l, &a, &b); le(&l);
}

/* --- unmap ------------------------------------------------------------------------------------------------------- */
struct cl_pair { U base; U ok, efault, other; U rounds, stray, bbad, strayval, strayat, dirty; };
static struct cl_pair cl_pairs[32];
static void cl_a(void *arg) {
    struct cl_pair *p = arg;
    while (!cl_go) {}
    while (!cl_stop) {
        L r = cg(1, (void *)(p->base + 64));
        if (r == 0) p->ok++; else if (r == -14) p->efault++; else p->other++;
    }
}
static U cl_zero(volatile U *q) { for (int i = 0; i < 512; i++) if (q[i]) return q[i]; return 0; }
/* B's round: P unmapped under A's answers (its frame freed), a fresh page Q mapped, read (it must be zero) and
   filled with CL_FILL ^ word index, so it is backed and touched before the watch opens: a store landing after that,
   in the 5 ms B then watches Q, is a store into a freed frame (A's answers write P + 64 and P + 72). A store landing
   before the fill is overwritten by it: the watch, not the first read, is the row's evidence. */
static void cl_b(void *arg) {
    struct cl_pair *p = arg;
    while (!cl_go) {}
    while (!cl_stop) {
        U held = rdtsc() + tsc_hz / 10000; /* 100 us of A's answers into P, then P unmapped under them */
        while (rdtsc() < held) {}
        sc(NR_MUNMAP, p->base, 4096, 0);
        L q = sc6(NR_MMAP, (L)(p->base + 8192), 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0);
        if (q != (L)(p->base + 8192)) { p->bbad++; continue; }
        volatile U *w = (volatile U *)q;
        if (cl_zero(w)) p->dirty++;
        for (int i = 0; i < 512; i++) w[i] = CL_FILL ^ (U)i;
        U until = rdtsc() + tsc_hz / 200; /* the watch: 5 ms */
        int seen = 0;
        while (!seen && rdtsc() < until) {
            for (int i = 0; i < 512; i++) {
                U v = w[i];
                if (v != (CL_FILL ^ (U)i)) {
                    seen = 1;
                    if (!p->stray) { p->strayval = v; p->strayat = (U)i * 8; }
                    break;
                }
            }
        }
        if (seen) p->stray++;
        sc(NR_MUNMAP, q, 4096, 0);
        if (sc6(NR_MMAP, (L)p->base, 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0) != (L)p->base) p->bbad++;
        p->rounds++;
    }
}
static void cl_unmap(void) {
    struct ln l = {0};
    if (started_cpus < 2) { say("SMP-CLOCK unmap not-asked one processor"); return; }
    int pairs = (int)(started_cpus / 2 > 32 ? 32 : started_cpus / 2);
    U *r = cl_page((U)pairs * 4);
    cl_go = cl_stop = 0;
    struct thr ta[32], tb[32];
    for (int i = 0; i < pairs; i++) {
        struct cl_pair *p = &cl_pairs[i];
        p->base = (U)r + (U)i * 16384;
        p->ok = p->efault = p->other = p->rounds = p->stray = p->bbad = p->strayval = p->strayat = p->dirty = 0;
        sc(NR_MUNMAP, p->base + 4096, 8192, 0); /* the guard and Q's place, empty */
        if (spawn(&ta[i], cl_a, p) < 0 || spawn(&tb[i], cl_b, p) < 0) exit_group(194);
    }
    struct cl_snap a, b;
    cl_take(&a);
    cl_go = 1;
    /* At least 2 s, then until the floors are met (1,000 rounds, 100 reads of P unmapped, 100,000 answers before the
       lock; when, `floors-ms`), read every 10 ms. The rounds of each whole second are kept from the start; a whole
       second with no round ends the step (a stall, printed as its 0). Capped at CL_UNMAP_CAP_S, a cap met is said
       (`bound 1`): the 20 s bound is the judge's, where the run is timed */
    U t0 = rdtsc(), floor_at = t0 + 2 * tsc_hz, cap = t0 + CL_UNMAP_CAP_S * tsc_hz, next = 0, sec_at = t0 + tsc_hz,
      last = 0, met = 0;
    U persec[CL_UNMAP_CAP_S];
    int bound = 0, secs = 0;
    for (;;) {
        U now = rdtsc();
        if (now >= sec_at && secs < CL_UNMAP_CAP_S) {
            U rr = 0;
            for (int i = 0; i < pairs; i++) rr += *(volatile U *)&cl_pairs[i].rounds;
            persec[secs++] = rr - last;
            last = rr;
            sec_at += tsc_hz;
            if (!persec[secs - 1]) break;
        }
        if (now >= floor_at && now >= next) {
            next = now + tsc_hz / 100;
            U rr = 0, ee = 0;
            for (int i = 0; i < pairs; i++) {
                rr += *(volatile U *)&cl_pairs[i].rounds;
                ee += *(volatile U *)&cl_pairs[i].efault;
            }
            struct cl_snap m;
            cl_take(&m);
            L ans = (a.answers < 0 || m.answers < 0 || a.wakes < 0 || m.wakes < 0) ? -1
                    : (m.answers - m.wakes) - (a.answers - a.wakes);
            if (rr >= 1000 && ee >= 100 && ans >= 100000) { met = now; break; }
        }
        if (now >= cap) { bound = 1; break; }
    }
    U t1 = rdtsc();
    cl_stop = 1;
    for (int i = 0; i < pairs; i++) { join(&ta[i]); join(&tb[i]); }
    cl_take(&b);
    U ok = 0, ef = 0, ot = 0, rounds = 0, stray = 0, bbad = 0, sv = 0, sat = 0, dirty = 0;
    for (int i = 0; i < pairs; i++) {
        struct cl_pair *p = &cl_pairs[i];
        ok += p->ok; ef += p->efault; ot += p->other; rounds += p->rounds; stray += p->stray; bbad += p->bbad;
        dirty += p->dirty;
        if (p->stray && !sv) { sv = p->strayval; sat = p->strayat; }
    }
    ls(&l, "SMP-CLOCK unmap pairs "); ld(&l, (U)pairs); ls(&l, " rounds "); ld(&l, rounds); ls(&l, " stray ");
    ld(&l, stray); ls(&l, " stray-value "); lx(&l, sv); ls(&l, " stray-at "); ld(&l, sat); ls(&l, " dirty ");
    ld(&l, dirty); ls(&l, " a-ok "); ld(&l, ok); ls(&l, " a-efault "); ld(&l, ef);
    ls(&l, " a-other "); ld(&l, ot); ls(&l, " b-bad "); ld(&l, bbad); ls(&l, " floors-ms ");
    if (met) ld(&l, us_of(met - t0) / 1000); else lc(&l, '-');
    ls(&l, " elapsed-ms "); ld(&l, us_of(t1 - t0) / 1000); ls(&l, " bound "); ld(&l, (U)bound);
    cl_delta(&l, &a, &b); le(&l);
    l.n = 0; ls(&l, "SMP-CLOCK unmap-persec");
    for (int k = 0; k < secs; k++) { ls(&l, " "); ld(&l, persec[k]); }
    le(&l);
}

static void row_clock(void) {
    cl_ctl = cl_page(1);
    cl_taken();
    cl_forked();
    cl_agree();
    cl_backed();
    cl_cow();
    cl_shared();
    cl_cross();
    cl_refuse();
    cl_mono();
    cl_unmap();
    say("SMP-CLOCK done");
}
