/* MEM-NO-RETAKE and MEM-SAME (memcall-runtime.py), on one processor.
   MEM-NO-RETAKE: 500 rounds of six memory calls between two reads of /proc/pax-held's takes (`SMP-MEMCALL before` and
   `after`): mmap of four private pages, mprotect of one to read-only and back, mremap by a page more, munmap of it all,
   and the break up or down a page. `right` counts the calls that were served.
   MEM-SAME: each call's answers and refusals, and the bytes it leaves, one line each (`SMP-MEMSAME name value`): an errno
   negative, an address as its distance from the block the step works in, a byte or a child's wait status as it is. The
   judge holds them to Linux's, and asks them all again with a signal owed (`SMP-MEMSAME-OWED`); `smpprobe memsame` prints them there too. */
#define MC_ROUNDS 500
static void mc_takes(const char *tag) {
    L n = readfile("/proc/pax-held", cl_buf, sizeof cl_buf);
    struct ln l = {0};
    ls(&l, "SMP-MEMCALL "); ls(&l, tag);
    ls(&l, " memory "); lsd(&l, n > 0 ? cl_num(cl_buf, n, "klock-held takes", " memory ") : -1);
    ls(&l, " retake "); lsd(&l, n > 0 ? cl_num(cl_buf, n, "klock-held takes", " retake ") : -1); le(&l);
}
static void row_memcall(void) {
    U right = 0, brk0 = (U)sc(12, 0, 0, 0);
    mc_takes("before");
    for (int i = 0; i < MC_ROUNDS; i++) {
        L m = sc6(NR_MMAP, 0, 16384, PROT_RW, MAP_PRIVATE_ANON, -1, 0), to = (L)(brk0 + (i & 1 ? 0 : 4096));
        if (m > 0) right++;
        if (sc(NR_MPROTECT, m, 4096, PROT_R) == 0) right++;
        if (sc(NR_MPROTECT, m, 4096, PROT_RW) == 0) right++;
        L g = sc6(NR_MREMAP, m, 16384, 20480, 1, 0, 0); /* MREMAP_MAYMOVE */
        if (g > 0) right++;
        if (sc(NR_MUNMAP, g, 20480, 0) == 0) right++;
        L k = sc(12, to, 0, 0);
        if (k == (L)brk0 || k == (L)brk0 + 4096) right++; /* served; which of the two is MEM-SAME's to hold */
    }
    mc_takes("after");
    struct ln l = {0};
    ls(&l, "SMP-MEMCALL done calls "); ld(&l, 6 * MC_ROUNDS); ls(&l, " right "); ld(&l, right); le(&l);
}

/* MEM-BACK-SIGNAL (`rp3b`, the permit's test image): what a memory call owes as it ends. The holder, a child on processor 1, unmaps
   four pages by a marked munmap, which that image, when the call found nothing owed, counts and then holds MB_SPIN cycles
   before its commit. 200 rounds quiet, then 200 in which this process, on processor 2, waits for the count to move and then
   sends the holder SIGUSR1: so it arrives inside the hold, however long the machine takes to get there. `sent`: those; a
   round whose call found something owed has no hold and no signal. Two processes: a
   thread of the holder's own that sends while the munmap still works waits for their space's mm word, off the lock, and
   its second take would be counted as the call's. `under`: the marked
   calls that took the lock a second time, the holder's own count just before and just after each. `retake`: all second
   takes meanwhile, four memory calls a round. `wrong`: the call did not answer 0, or its pages
   were still there, or a page mapped there again was not zero. `late`: the handler had not run when the call returned. */
#define MB_ROUNDS 200
#define MB_SPIN 12000000UL
#define MB_MARK 0x5105fd29L
static volatile U *mb; /* shared by the two */
enum { MB_GO, MB_IN, MB_OUT, MB_TAKEN, MB_OWED, MB_WRONG, MB_LATE, MB_UNDER };
__attribute__((force_align_arg_pointer)) static void mb_handler(int s) { (void)s; mb[MB_TAKEN]++; }
static L mb_retakes(void) {
    L n = readfile("/proc/pax-held", cl_buf, sizeof cl_buf);
    return n > 0 ? cl_num(cl_buf, n, "klock-held takes", " retake ") : -1;
}
static void mb_holder(void) {
    rp_pin(1);
    on(SIGUSR1, mb_handler);
    for (U i = 1; i <= 2 * MB_ROUNDS; i++) {
        while (mb[MB_GO] < i) {}
        L m = sc6(NR_MMAP, 0, 16384, PROT_RW, MAP_PRIVATE_ANON, -1, 0);
        *(volatile unsigned char *)m = 7;
        L k = mb_retakes(); /* the other process spins meanwhile, or is to send */
        mb[MB_IN] = i;
        L r = sc6(NR_MUNMAP, m, 16384, 0, MB_MARK, (L)MB_SPIN, 0);
        if (mb[MB_TAKEN] < mb[MB_OWED]) mb[MB_LATE]++;
        if (mb_retakes() != k) mb[MB_UNDER]++;
        L g = sc6(NR_MMAP, m, 16384, PROT_RW, MAP_PRIVATE_ANON | 0x100000, -1, 0); /* MAP_FIXED_NOREPLACE */
        if (r || g != m || *(volatile unsigned char *)m) mb[MB_WRONG]++;
        if (g > 0) sc(NR_MUNMAP, g, 16384, 0);
        mb[MB_OUT] = i;
    }
}
static void row_memback(void) {
    mb = shared_page();
    L p = fork();
    if (!p) { mb_holder(); exit_group(0); }
    rp_pin(2);
    for (int signals = 0; signals < 2; signals++) {
        U sent = 0, wrong = mb[MB_WRONG], taken = mb[MB_TAKEN], late = mb[MB_LATE], under = mb[MB_UNDER];
        L before = mb_retakes();
        for (U i = 1 + signals * MB_ROUNDS; i <= (U)(signals + 1) * MB_ROUNDS; i++) {
            L stood = sc(NR_GETPPID, 0x5105fd2aL, 0, 0);
            mb[MB_GO] = i;
            while (mb[MB_IN] < i) {}
            if (signals) {
                while (sc(NR_GETPPID, 0x5105fd2aL, 0, 0) == stood && mb[MB_OUT] < i) {}
                if (mb[MB_OUT] < i && sc(NR_TGKILL, p, p, SIGUSR1) == 0) sent++;
                mb[MB_OWED] = sent;
            }
            while (mb[MB_OUT] < i) {}
        }
        L after = mb_retakes();
        struct ln l = {0};
        ls(&l, signals ? "SMP-MEMBACK signal" : "SMP-MEMBACK quiet"); ls(&l, " rounds "); ld(&l, MB_ROUNDS);
        ls(&l, " retake "); lsd(&l, before < 0 || after < 0 ? -1 : after - before); ls(&l, " under "); ld(&l, mb[MB_UNDER] - under); ls(&l, " wrong "); ld(&l, mb[MB_WRONG] - wrong);
        ls(&l, " sent "); ld(&l, sent); ls(&l, " taken "); ld(&l, mb[MB_TAKEN] - taken); ls(&l, " late "); ld(&l, mb[MB_LATE] - late); le(&l);
    }
    int st = -1;
    if (wait_for(p, &st, 10000) == p && st == 0) say("SMP-MEMBACK done");
}

/* A signal owed and not taken: SIGUSR1 blocked and raised here. Every call's way out then finds it, so each memory call
   ends under the kernel lock, as all did before. `mo_end` unblocks it and prints how often its handler ran. */
static volatile U mo_taken;
__attribute__((force_align_arg_pointer)) static void mo_handler(int s) { (void)s; mo_taken++; }
static void mo_begin(void) {
    U bit = 1ul << (SIGUSR1 - 1);
    on(SIGUSR1, mo_handler);
    sc6(14, 0, (L)&bit, 0, 8, 0, 0); /* rt_sigprocmask, SIG_BLOCK */
    sc(NR_TGKILL, getpid(), sc(186, 0, 0, 0), SIGUSR1); /* gettid */
}
static void mo_end(const char *tag) {
    U bit = 1ul << (SIGUSR1 - 1), early = mo_taken;
    sc6(14, 1, (L)&bit, 0, 8, 0, 0); /* SIG_UNBLOCK */
    struct ln l = {0};
    ls(&l, "SMP-MEMOWED "); ls(&l, tag); ls(&l, " early "); ld(&l, early); ls(&l, " taken "); ld(&l, mo_taken); le(&l);
    mo_taken = 0;
}

/* MEM-SYS-TIME: the same 20,000 mmap and munmap pairs twice, with nothing owed and with a signal owed, and what each loop
   cost: microseconds by the clock, and this thread's user and system time (getrusage). */
#define MT_ROUNDS 20000
static void mt_loop(const char *tag) {
    struct { U us, uus, ss, sus; L rest[14]; } a = {0}, b = {0};
    L k0 = mb_retakes();
    sc(NR_GETRUSAGE, 1, &a, 0); /* RUSAGE_THREAD */
    U t0 = mono_ns();
    for (int i = 0; i < MT_ROUNDS; i++) sc(NR_MUNMAP, sc6(NR_MMAP, 0, 16384, PROT_RW, MAP_PRIVATE_ANON, -1, 0), 16384, 0);
    U t1 = mono_ns();
    sc(NR_GETRUSAGE, 1, &b, 0);
    L k1 = mb_retakes();
    struct ln l = {0};
    ls(&l, "SMP-MEMTIME "); ls(&l, tag); ls(&l, " calls "); ld(&l, 2 * MT_ROUNDS); ls(&l, " retake "); lsd(&l, k0 < 0 || k1 < 0 ? -1 : k1 - k0);
    ls(&l, " wall "); ld(&l, (t1 - t0) / 1000); ls(&l, " user "); ld(&l, (b.us - a.us) * 1000000 + b.uus - a.uus);
    ls(&l, " sys "); ld(&l, (b.ss - a.ss) * 1000000 + b.sus - a.sus); le(&l);
}
static void row_memtime(void) {
    mt_loop("free");
    mo_begin();
    mt_loop("owed");
    mo_end("time");
}

static const char *ms_tag = "SMP-MEMSAME ";
static void ms_say(const char *what, L v) {
    struct ln l = {0};
    ls(&l, ms_tag); ls(&l, what); lc(&l, ' '); lsd(&l, v); le(&l);
}
/* the wait status of a child that reads (how 0) or writes (1) the byte at `p`: 0x700 when it may, 0xb00 when its SIGSEGV
   handler ran (a child killed by the signal would leave a kernel line that the suite takes for a fault) */
static L ms_touch(volatile unsigned char *p, int how) {
    int st = -1;
    L c = fork();
    if (!c) {
        on(SIGSEGV, h_refused);
        if (how) *p = 1;
        else { unsigned char v = *p; __asm__ volatile("" :: "r"(v)); }
        exit_group(7);
    }
    return wait4(c, &st, 0, 0) == c ? st : -1;
}
static void row_memsame(void) {
    L b = sc6(NR_MMAP, 0, 16 * 4096, PROT_RW, MAP_PRIVATE_ANON, -1, 0), r;
    volatile unsigned char *p = (volatile unsigned char *)b;
    sc(NR_MUNMAP, b + 8 * 4096, 8 * 4096, 0); /* eight pages held, eight known free above them */
    for (int i = 0; i < 8; i++) p[i * 4096] = (unsigned char)(0x50 + i);
    ms_say("mmap-no-length", sc6(NR_MMAP, 0, 0, PROT_RW, MAP_PRIVATE_ANON, -1, 0));
    ms_say("mmap-no-kind", sc6(NR_MMAP, 0, 4096, PROT_RW, 0x20, -1, 0));
    ms_say("mmap-too-long", sc6(NR_MMAP, 0, 1L << 47, PROT_RW, MAP_PRIVATE_ANON, -1, 0));
    ms_say("mmap-fixed-unaligned", sc6(NR_MMAP, b + 1, 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0));
    ms_say("munmap-unaligned", sc(NR_MUNMAP, b + 1, 4096, 0));
    ms_say("munmap-no-length", sc(NR_MUNMAP, b, 0, 0));
    ms_say("munmap-hole", sc(NR_MUNMAP, b + 8 * 4096, 4096, 0));
    ms_say("mprotect-unaligned", sc(NR_MPROTECT, b + 1, 4096, PROT_R));
    ms_say("mprotect-no-length", sc(NR_MPROTECT, b, 0, PROT_R));
    ms_say("mprotect-hole", sc(NR_MPROTECT, b + 8 * 4096, 4096, PROT_R));
    ms_say("mremap-unaligned", sc6(NR_MREMAP, b + 1, 4096, 8192, 1, 0, 0));
    ms_say("mremap-to-nothing", sc6(NR_MREMAP, b, 4096, 0, 1, 0, 0));
    ms_say("mremap-hole", sc6(NR_MREMAP, b + 8 * 4096, 4096, 8192, 1, 0, 0));
    ms_say("mremap-no-room", sc6(NR_MREMAP, b, 4096, 8192, 0, 0, 0));
    ms_say("bytes-after-refusals", p[0] + p[7 * 4096]);
    ms_say("mprotect-read", sc(NR_MPROTECT, b, 4096, PROT_R));
    ms_say("read-then", ms_touch(p, 0));
    ms_say("write-then", ms_touch(p, 1));
    ms_say("mprotect-back", sc(NR_MPROTECT, b, 4096, PROT_RW));
    ms_say("write-back", ms_touch(p, 1));
    ms_say("byte-kept", p[0]);
    ms_say("munmap-middle", sc(NR_MUNMAP, b + 2 * 4096, 4096, 0));
    ms_say("read-unmapped", ms_touch(p + 2 * 4096, 0));
    ms_say("neighbour-kept", p[3 * 4096]);
    ms_say("mmap-fixed-hole", sc6(NR_MMAP, b + 2 * 4096, 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0) - b);
    ms_say("byte-new", p[2 * 4096]);
    ms_say("mmap-fixed-over", sc6(NR_MMAP, b + 3 * 4096, 4096, PROT_RW, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0) - b);
    ms_say("byte-replaced", p[3 * 4096]);
    ms_say("mmap-none", sc6(NR_MMAP, b + 4 * 4096, 4096, 0, MAP_PRIVATE_ANON | MAP_FIXED, -1, 0) - b);
    ms_say("read-none", ms_touch(p + 4 * 4096, 0));
    ms_say("mremap-shorter", sc6(NR_MREMAP, b + 5 * 4096, 2 * 4096, 4096, 0, 0, 0) - b);
    ms_say("read-cut", ms_touch(p + 6 * 4096, 0));
    r = sc6(NR_MREMAP, b + 7 * 4096, 4096, 4 * 4096, 1, 0, 0);
    ms_say("mremap-longer", r > 0);
    ms_say("byte-moved", r > 0 ? ((volatile unsigned char *)r)[0] : -1);
    ms_say("byte-grown", r > 0 ? ((volatile unsigned char *)r)[3 * 4096] : -1);
    U k = (U)sc(12, 0, 0, 0), k0 = (k + 4095) & ~4095ul;
    ms_say("brk-up", sc(12, k0 + 8192, 0, 0) - (L)k0);
    ((volatile unsigned char *)k0)[4096] = 9;
    ms_say("brk-too-far", sc(12, 1L << 46, 0, 0) - (L)k0);
    ms_say("brk-too-low", sc(12, 1, 0, 0) - (L)k0);
    ms_say("brk-down", sc(12, k0 + 4096, 0, 0) - (L)k0);
    ms_say("read-above-break", ms_touch((volatile unsigned char *)k0 + 4096, 0));
    ms_say("brk-up-again", sc(12, k0 + 8192, 0, 0) - (L)k0);
    ms_say("byte-above-new", ((volatile unsigned char *)k0)[4096]);
    sc(12, k, 0, 0);
    struct ln l = {0};
    ls(&l, ms_tag); ls(&l, "done"); le(&l);
}
static void row_memsame_owed(void) { /* every answer again, each call refused its way straight back */
    ms_tag = "SMP-MEMSAME-OWED ";
    mo_begin();
    row_memsame();
    mo_end("same");
}
