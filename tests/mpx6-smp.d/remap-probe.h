/* Isolated SMP remap runs. No allocation at an address chosen by the
   mover between setting a mark and observing the result. */
#define RM_PAGE 4096ul
#define RM_BASE 0x20000000000ul
#define RM_TAG 0x5105dd00
static U rm_get(U i) { return (U)sc(NR_GETPPID, RM_TAG, i, 0); }
static U rm_begin(U mode) { return (U)sc(NR_GETPPID, RM_TAG, 32, mode); }
static L rm_change(U p, U a, U b, U flags) {
    return sc6(NR_MREMAP, p, a * RM_PAGE, b * RM_PAGE, flags, RM_BASE + 100 * RM_PAGE, 0);
}
static volatile U *rm_ptr(U p, U page) { return (volatile U *)(p + page * RM_PAGE); }
static U rm_map(U addr, U pages, U prot, U flags) {
    L ret = sc6(NR_MMAP, addr, pages * RM_PAGE, prot, flags | MAP_FIXED, -1, 0);
    if ((U)ret != addr) { say("SMP-REMAP setup failed"); exit_group(80); }
    return addr;
}
static void rm_unmap(U p, U n) {
    if (sc(NR_MUNMAP, p, n * RM_PAGE, 0)) exit_group(81);
}
static U rm_layout(U n, U flags) {
    U a = rm_map(RM_BASE, n, PROT_RW, flags);
    rm_map(a + n * RM_PAGE, 1, PROT_RW, MAP_PRIVATE_ANON);
    *rm_ptr(a, n) = 88;
    return a;
}
static void rm_report(const char *what, U id, U good, U pages) {
    struct ln l = {0};
    ls(&l, "SMP-REMAP "); ls(&l, what); lc(&l, ' '); ld(&l, id);
    lc(&l, ' '); ld(&l, good); lc(&l, ' '); ld(&l, pages);
    for (U i = 0; i < 30; i++) { lc(&l, ' '); ld(&l, rm_get(i)); }
    le(&l);
    rm_begin(0);
}
static void rm_vchild(void *p) {
    if (rm_change((U)p, 1, 1, 0) != (L)p) exit_thread(82);
}
static void rm_cases(void) {
    U a = rm_map(RM_BASE, 1, PROT_RW, MAP_PRIVATE_ANON);
    *rm_ptr(a, 0) = 16;
    rm_begin(1);
    rm_report("owner", 1, rm_change(a, 1, 1, 0) == (L)a, 1);
    rm_begin(2);
    int ok = rm_change(a, 1, 3, 0) == (L)a && *rm_ptr(a, 0) == 16 && *rm_ptr(a, 2) == 0;
    rm_report("owner", 2, ok, 3);
    rm_begin(3);
    rm_report("owner", 3, rm_change(a, 3, 1, 1) == (L)a && *rm_ptr(a, 0) == 16, 1);
    rm_map(a + RM_PAGE, 1, PROT_RW, MAP_SHARED_ANON);
    *rm_ptr(a, 1) = 77;
    rm_begin(4);
    ok = rm_change(a, 1, 3, 0) == -12;
    L dst = rm_change(a, 1, 3, 1);
    ok &= dst > 0 && dst != (L)a && *rm_ptr(dst, 0) == 16 && !*rm_ptr(dst, 2) && *rm_ptr(a, 1) == 77;
    rm_report("owner", 4, ok, 3);
    rm_begin(5);
    rm_report("owner", 5, rm_change(a + RM_PAGE, 1, 1, 0) == (L)(a + RM_PAGE), 1);
    rm_unmap(a + RM_PAGE, 1);
    if (dst > 0) rm_unmap(dst, 3);
    L fd = sc(NR_OPEN, "/bin/smpprobe", 0, 0);
    for (int i = 0; i < 2; i++) {
        L f = sc6(NR_MMAP, 0, RM_PAGE, PROT_R, i ? 1 : 2, fd, 0);
        rm_begin(6);
        rm_report("owner", 6 + i, f > 0 && rm_change(f, 1, 1, 0) == f && *(volatile unsigned char *)f == 127, 1);
        if (f > 0) rm_unmap(f, 1);
    }
    sc(NR_CLOSE, fd, 0, 0);
    rm_map(a, 1, PROT_RW, MAP_PRIVATE_ANON);
    void *stack = map(STACK, PROT_RW, MAP_PRIVATE_ANON);
    rm_begin(7);
    L c = vspawn(stack, rm_vchild, (void *)a);
    int st = -1;
    rm_report("owner", 8, c > 0 && wait4(c, &st, 0, 0) == c && st == 0, 1);
    rm_unmap((U)stack, STACK / RM_PAGE);
    rm_map(a + 100 * RM_PAGE, 1, PROT_RW, MAP_PRIVATE_ANON);
    *rm_ptr(a, 100) = 27;
    ok = rm_change(a, 1, 1, 3) == -22 && rm_change(a, 1, 1, 5) == -22 &&
         rm_change(a, 1, 1, 2) == -22 && rm_change(a, 1, 1, 8) == -22 &&
         rm_change(a, 0, 1, 1) == -22 && rm_change(a, 1, 0, 0) == -22 &&
         rm_change(a + 1, 1, 1, 0) == -22 && rm_change(a, 2, 3, 0) == -14 && *rm_ptr(a, 100) == 27;
    say(ok ? "SMP-REMAP refusals 8" : "SMP-REMAP refusals bad");
    rm_unmap(a, 101);
}
static void rm_work(U largest) {
    U a = RM_BASE;
    U sizes[] = {1, 256, 16384, largest};
    for (int i = 0; i < 4; i++) {
        U n = sizes[i];
        rm_map(a, 1, PROT_NONE, MAP_PRIVATE_ANON);
        rm_begin(10);
        int ok = rm_change(a, 1, 1 + n, 0) == (L)a;
        U turns = rm_get(8);
        rm_report("growth", i, ok, n);
        rm_unmap(a, n + 1);
        if (turns > 4096) break; /* Fail at the first red rung, not a multi-minute old walk. */
    }
    rm_map(a, 257, PROT_RW, MAP_PRIVATE_ANON);
    rm_begin(10);
    rm_report("plain", 0, rm_change(a, 257, 257, 0) == (L)a, 257);
    rm_unmap(a, 257);
    for (int i = 0; i < 3; i++) {
        U n = sizes[i + 1];
        rm_layout(n, MAP_PRIVATE_ANON | MAP_NORESERVE);
        *rm_ptr(a, 0) = 41; *rm_ptr(a, n - 1) = 42;
        rm_begin(17);
        L dst = rm_change(a, n, n + 1, 1);
        U turns = rm_get(9);
        int ok = dst > 0 && dst != (L)a && *rm_ptr(dst, 0) == 41 && *rm_ptr(dst, n - 1) == 42 &&
                 !*rm_ptr(dst, 1) && !*rm_ptr(dst, n) && *rm_ptr(a, n) == 88;
        rm_report("sparse", i, ok, n);
        if (dst > 0) rm_unmap(dst, n + 1);
        rm_unmap(a, n + 1);
        if (turns > 2) break;
    }
    for (U seed = 1; seed <= 3; seed++) {
        U x = seed;
        rm_begin(8);
        int good = 1;
        for (U j = 0; j < 64; j++) {
            x = x * 1664525 + 1013904223;
            U n = 1 + (x % 8), kind = j % 8;
            U f = kind == 3 ? MAP_SHARED_ANON : MAP_PRIVATE_ANON;
            if (kind == 1) f |= MAP_NORESERVE;
            rm_map(a, n, kind == 2 ? PROT_NONE : PROT_RW, f);
            if (kind == 4) rm_unmap(a, 1);
            if (kind == 5) rm_map(a + n * RM_PAGE, 1, PROT_R, MAP_PRIVATE_ANON);
            if (kind == 6 || kind == 7) rm_map(a + n * RM_PAGE, 1, PROT_NONE, MAP_PRIVATE_ANON);
            L d = rm_change(a, n + (kind == 5), n + 2, kind == 7 ? 0 : 1);
            good &= (kind == 4 || kind == 5) ? d == -14 : kind == 7 ? d == -12 : d > 0;
            if (d > 0 && d != (L)a) rm_unmap(d, n + 2);
            rm_unmap(a, n + 2);
        }
        rm_report("oracle", seed, good, 64);
    }
}
static volatile U rm_warm, rm_stop, rm_fault, rm_stale, rm_address;
__attribute__((force_align_arg_pointer)) static void rm_segv(int sig) {
    (void)sig; rm_fault = 1; exit_thread(0);
}
static void rm_reader(void *arg) {
    (void)arg;
    volatile U *ptr = (volatile U *)rm_address;
    while (!rm_stop) { (void)*ptr; rm_warm = 1; }
    (void)*ptr; rm_stale = 1;
}
static void rm_write_protected(void *p) {
    *(volatile U *)p = 999;
    rm_stale = 1;
}
static void rm_protection(void) {
    U a = rm_layout(3, MAP_PRIVATE_ANON);
    *rm_ptr(a, 1) = 111;
    if (sc(NR_MPROTECT, a, 3 * RM_PAGE, PROT_R)) exit_group(102);
    L p = rm_change(a, 3, 4, 1);
    if (p <= 0 || p == (L)a) exit_group(103);
    for (U i = 1; i <= 3; i += 2) {
        struct thr t;
        rm_stale = rm_fault = 0;
        if (spawn(&t, rm_write_protected, (void *)rm_ptr(p, i)) < 0) exit_group(104);
        join(&t);
        if (rm_stale || !rm_fault) exit_group(105);
    }
    if (*rm_ptr(p, 1) != 111 || *rm_ptr(p, 3)) exit_group(106);
    rm_unmap(p, 4); rm_unmap(a, 4);
    say("SMP-REMAP protection kept");
}
static void rm_move(void) {
    U sizes[] = {1, 32, 33, 256, 257, 1024, 8192};
    on(SIGSEGV, rm_segv);
    for (U i = 0; i < 7; i++) {
        U n = sizes[i], a = rm_layout(n, MAP_PRIVATE_ANON);
        for (U j = 0; j < n; j++) *rm_ptr(a, j) = j + 91;
        struct thr t;
        rm_warm = rm_stop = rm_stale = rm_fault = 0;
        rm_address = (U)rm_ptr(a, n - 1);
        if (spawn(&t, rm_reader, 0) < 0 || !await(&rm_warm, 5000)) exit_group(83);
        U hz = rm_begin(i == 6 ? 9 : 11);
        L dst = rm_change(a, n, i == 6 ? n * 2 : n + 1, 1);
        rm_stop = 1;
        U good = dst > 0 && dst != (L)a && !*rm_ptr(dst, n) && *rm_ptr(a, n) == 88;
        for (U j = 0; good && j < n; j++) good &= *rm_ptr(dst, j) == j + 91;
        /* Snapshot before join unmaps the worker's stack. */
        if (i == 6) {
            struct ln l = {0}; ls(&l, "SMP-REMAP hz "); ld(&l, hz); le(&l);
        }
        if (!await(&rm_fault, 3000)) good = 0;
        rm_report("move", i, good && !rm_stale, n);
        join(&t);
        if (dst > 0) rm_unmap(dst, i == 6 ? n * 2 : n + 1);
        rm_unmap(a, n + 1);
    }
    U a = rm_map(RM_BASE, 1025, PROT_RW, MAP_PRIVATE_ANON);
    struct thr peer;
    bt_stop = bt_ready = 0;
    if (spawn(&peer, bt_a, 0) < 0 || !await(&bt_ready, 5000)) exit_group(84);
    rm_begin(12);
    rm_report("shrink", 0, rm_change(a, 1025, 1, 0) == (L)a, 1024);
    bt_stop = 1; join(&peer); rm_unmap(a, 1025);
    for (U mode = 13; mode <= 15; mode++) {
        U n = 300;
        rm_layout(n, MAP_PRIVATE_ANON);
        for (U j = 0; j < n; j++) *rm_ptr(a, j) = 900 + j;
        rm_begin(mode);
        int good = rm_change(a, n, n + 300, 1) == -12;
        U dst = rm_get(28);
        for (U j = 0; good && j < n; j++) good &= *rm_ptr(a, j) == 900 + j;
        good &= dst != 0 && sc6(NR_MMAP, dst, (n + 300) * RM_PAGE, PROT_NONE,
                               MAP_FIXED_NOREPLACE | MAP_PRIVATE_ANON, -1, 0) == (L)dst;
        if (good) rm_unmap(dst, n + 300);
        rm_report("rollback", mode, good, n);
        L again = rm_change(a, n, n + 300, 1);
        if (again <= 0 || *rm_ptr(again, 299) != 1199) exit_group(85);
        rm_unmap(again, n + 300); rm_unmap(a, n + 1);
    }
    rm_protection();
    audit_dump();
}
static volatile U rm_start_peer;
static volatile L rm_result;
static void rm_mover(void *arg) {
    (void)arg;
    if (!await(&rm_start_peer, 5000)) exit_group(86);
    rm_result = rm_change(RM_BASE, 19, 21, 1);
}
static U rm_until(U index) {
    U end = rdtsc() + cycles_of_ms(4000), v;
    while (!(v = rm_get(index)) && rdtsc() < end) yield();
    return v;
}
static void rm_waiter(void *arg) {
    (void)arg;
    if (!rm_until(17)) exit_group(87);
    rm_change(RM_BASE, 19, 19, 0);
    exit_group(88); /* A waiter ended by exec never returns here. */
}
static void rm_touch(void *arg) {
    (void)arg;
    if (!rm_until(16)) exit_group(89);
    (void)*rm_ptr(RM_BASE, 1); /* first touch of a hole in the old lazy range */
    rm_stale = 1;
}
static void rm_races(void) {
    for (U mode = 20; mode <= 26; mode++) {
        rm_begin(mode);
        L child = fork();
        if (child == 0) {
            U a = rm_layout(19, MAP_PRIVATE_ANON | MAP_NORESERVE);
            *rm_ptr(a, 0) = 99;
            struct thr mover, peer;
            rm_start_peer = rm_stale = rm_fault = 0;
            rm_result = 0;
            if (spawn(&mover, rm_mover, 0) < 0) exit_group(90);
            if (mode == 24 && spawn(&peer, rm_waiter, 0) < 0) exit_group(91);
            if (mode == 20 && spawn(&peer, rm_touch, 0) < 0) exit_group(92);
            rm_start_peer = 1;
            U d = rm_until(16);
            if (!d || rm_get(20)) exit_group(93);
            if (mode == 20) {
                if (!await(&rm_fault, 3000) || rm_stale) exit_group(94);
                join(&peer);
            } else if (mode == 21) {
                rm_unmap(a + 19 * RM_PAGE, 1);
                rm_map(a + 19 * RM_PAGE, 1, PROT_RW, MAP_PRIVATE_ANON);
                if (*rm_ptr(a, 19)) exit_group(95);
            } else if (mode == 22) {
                L p = fork();
                if (p == 0) exit_group(*rm_ptr(d, 0) == 99 && !*rm_ptr(d, 20) &&
                    sc6(NR_MMAP, a, 19 * RM_PAGE, PROT_NONE, MAP_FIXED_NOREPLACE | MAP_PRIVATE_ANON, -1, 0) == (L)a ? 0 : 1);
                int st = -1;
                if (p < 0 || wait4(p, &st, 0, 0) != p || st) exit_group(96);
            } else if (mode == 23 || mode == 24) {
                char *av[] = { "/bin/smpprobe", "remap-image", 0 };
                sc(NR_EXECVE, av[0], av, envp);
                exit_group(97);
            } else if (mode == 25) {
                if (*rm_ptr(d, 0) != 99) exit_group(98);
            } else {
                if (getpid() <= 0) exit_group(99);
                *rm_ptr(a, 0) = 100; /* completes before the fault that releases the mover */
                if (*rm_ptr(d, 0) != 100) exit_group(100);
            }
            join(&mover);
            exit_group(rm_result == (L)d && *rm_ptr(d, 0) == (mode == 26 ? 100ul : 99ul) && !*rm_ptr(d, 1) ? 0 : 101);
        }
        int st = -1;
        int ok = child > 0 && wait4(child, &st, 0, 0) == child && st == ((mode == 23 || mode == 24) ? 7 << 8 : 0);
        if (mode == 24 && ok) ok = rm_until(22) == 1;
        rm_report("race", mode, ok, 19);
    }
}
static void row_remap(U largest) {
    rm_cases(); rm_work(largest);
    /* Reap the whole address space before comparing free frames. Empty
       page tables are retained until then, including on a map failure. */
    M = shared_page(); M->ntids = 0;
    U ms, left;
    U before = mem_free_settled(&ms, &left);
    L p = fork();
    if (p == 0) { mem_tid(); rm_move(); exit_group(0); }
    int st = -1;
    if (p < 0 || wait4(p, &st, 0, 0) != p || st) exit_group(107);
    U after = mem_free_settled(&ms, &left);
    struct ln l = {0};
    ls(&l, "SMP-REMAP frames "); ld(&l, before); lc(&l, ' '); ld(&l, after); lc(&l, ' '); ld(&l, left); le(&l);
    on(SIGSEGV, rm_segv);
    rm_races();
}
