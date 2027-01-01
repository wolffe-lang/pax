/* MEM-NO-RETAKE and MEM-SAME (memcall-runtime.py), on one processor.
   MEM-NO-RETAKE: 500 rounds of six memory calls between two reads of /proc/pax-held's takes (`SMP-MEMCALL before` and
   `after`): mmap of four private pages, mprotect of one to read-only and back, mremap by a page more, munmap of it all,
   and the break up or down a page. `right` counts the calls that were served.
   MEM-SAME: each call's answers and refusals, and the bytes it leaves, one line each (`SMP-MEMSAME name value`): an errno
   negative, an address as its distance from the block the step works in, a byte or a child's wait status as it is. The
   judge holds them to Linux's; `smpprobe memsame` prints them there too. */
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

static void ms_say(const char *what, L v) {
    struct ln l = {0};
    ls(&l, "SMP-MEMSAME "); ls(&l, what); lc(&l, ' '); lsd(&l, v); le(&l);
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
    say("SMP-MEMSAME done");
}
