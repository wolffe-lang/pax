/* The execspace kind's cases, included after the ordinary probe helpers. No libc, shell or home access.
   Each case resets the test kernel's exec controls, prints the kernel's counters before and after it (raw
   `execbuild` and `execprobe` lines), waits for every exec context to be inactive before the after-reading, and
   prints the settled free memory as a reading. tests/mpx6-smp.d/exec-runtime.py reads the transcript. */
#define EX_RESET 0x5105ce00ul
#define EX_ARM_A 0x5105ce01ul
#define EX_ARM_B 0x5105ce02ul
#define EX_ARM_DEATH 0x5105ce03ul
#define EX_RELEASE_DEATH 0x5105ce04ul
#define EX_RELEASE_PAIR 0x5105ce05ul
#define EX_FAIL_BASE 0x5105ce20ul
#define O_CLOEXEC 0x80000
struct ex_stats { U active, pair, death, released; };
struct ex_shared { volatile U ready; };
static struct ex_shared *EX;
static U ex_free0;

static const char *ex_find(const char *s, const char *key) {
    for (; *s; s++) {
        U j = 0;
        while (key[j] && s[j] && key[j] == s[j]) j++;
        if (!key[j]) return s;
    }
    return 0;
}
static U ex_field(const char *line, const char *key, int *ok) {
    if (!line) { *ok = 0; return 0; }
    const char *end = line;
    while (*end && *end != '\n') end++;
    const char *p = ex_find(line, key);
    if (!p || p >= end) { *ok = 0; return 0; }
    while (*key++) p++;
    if (*p < '0' || *p > '9') { *ok = 0; return 0; }
    U n = 0;
    while (p < end && *p >= '0' && *p <= '9') n = n * 10 + (U)(*p++ - '0');
    return n;
}
static int ex_read(struct ex_stats *s) {
    if (readfile("/proc/pax-klock", klock_buf, sizeof klock_buf) <= 0) return 0;
    const char *b = ex_find(klock_buf, "execbuild checks "), *c = ex_find(klock_buf, "execprobe pair ");
    int ok = 1;
    s->active = ex_field(b, " active ", &ok);
    s->pair = ex_field(c, "pair ", &ok);
    s->death = ex_field(c, " death ", &ok);
    s->released = ex_field(c, " released ", &ok);
    return ok;
}
static int ex_quiet(void) {
    U end = rdtsc() + cycles_of_ms(3000);
    for (;;) {
        struct ex_stats s;
        if (ex_read(&s) && s.active == 0) return 1;
        if (rdtsc() >= end) return 0;
        nap(1000000);
    }
}
/* A builder waits in its island off the kernel lock with interrupts off. The kernel ignores sched_setaffinity, so
   nothing pins a thread; an observer that slept would wait for a timer tick the waiting builder's processor may be the
   one to give. So an observer stays runnable, yielding between looks, and the scheduler runs it on a processor no
   builder holds. The look after the deadline still counts; only a reading that never came is a timeout. */
static int ex_wait_phase(U pair, U active, int death, U ms) {
    U end = rdtsc() + cycles_of_ms(ms);
    for (;;) {
        struct ex_stats s;
        if (ex_read(&s) && (death ? s.death == 1 : s.pair == pair && s.active == active)) return 1;
        if (rdtsc() >= end) return 0;
        yield();
    }
}
static void ex_dump(const char *name, const char *phase) {
    struct ln b, e; b.n = e.n = 0;
    ls(&b, "SMP-EXEC-PROC "); ls(&b, name); lc(&b, '-'); ls(&b, phase); ls(&b, " begin"); lc(&b, 0);
    ls(&e, "SMP-EXEC-PROC "); ls(&e, name); lc(&e, '-'); ls(&e, phase); ls(&e, " end"); lc(&e, 0);
    klock_dump(b.b, e.b);
}
static void ex_begin(const char *name) {
    sc(110, EX_RESET, 0, 0);
    struct ln l; l.n = 0; ls(&l, "SMP-EXEC "); ls(&l, name); ls(&l, " begin"); le(&l);
    ex_dump(name, "before");
    ex_free0 = memfree_kb();
}
static void ex_run(int b) {
    char *path = b ? "/bin/smpexecb" : "/bin/smpexeca";
    char *argv[] = { path, "exec-signature", b ? "B" : "A", b ? "BBBBBBBBBBBBBBBB" : "AAAAAAAAAAAAAAAA", 0 };
    char *ev[] = { b ? "EX_SIG=BBBBBBBBBBBBBBBB" : "EX_SIG=AAAAAAAAAAAAAAAA", 0 };
    sc(NR_EXECVE, path, argv, ev);
    exit_group(111); /* an unexpected ordinary exec refusal is a hard failure */
}
static void ex_done(const char *name, L pid, int status, int quiet) {
    struct ln l; l.n = 0; ls(&l, "SMP-EXEC "); ls(&l, name); ls(&l, " done pid ");
    ld(&l, pid > 0 ? (U)pid : 0); ls(&l, " status "); lx(&l, (U)status); ls(&l, " quiet "); ld(&l, quiet); le(&l);
}
/* Free memory at the case's begin, after its wait4 and quiescence, and once more 300 ms on after another reap: an
   ended thread's slot and stack go at a later reap, so the late reading is the one held to the begin's. */
static void ex_frames(const char *name) {
    U after = memfree_kb();
    nap(300000000);
    int st; wait4(-1, &st, WNOHANG, 0);
    U late = memfree_kb();
    struct ln l; l.n = 0; ls(&l, "SMP-EXEC "); ls(&l, name); ls(&l, " frames free-before "); ld(&l, ex_free0);
    ls(&l, " free-after "); ld(&l, after); ls(&l, " free-late "); ld(&l, late); le(&l);
}
static void ex_ordinary(int b) {
    const char *name = b ? "ordinary-b" : "ordinary-a";
    ex_begin(name);
    L c = fork();
    if (c == 0) ex_run(b);
    int st = -1; L w = c > 0 ? wait4(c, &st, 0, 0) : -1;
    int quiet = ex_quiet();
    ex_dump(name, "after"); ex_done(name, w == c ? c : -1, st, quiet); ex_frames(name);
}
/* The later builder, B. A waits in its island with interrupts off, so B admits itself: once it reads A's island entry
   (entered 1) with A's context the only one active, after A's private capture and before B's own staging. */
static void ex_late(void *unused) {
    (void)unused;
    sc(110, EX_ARM_B, 0, 0);
    EX->ready = 1;
    if (!ex_wait_phase(1, 1, 0, 3000)) exit_group(113);
    ex_run(1);
}
/* MEM-EXEC-OVERLAP: A (the early builder) captures and enters its island, then waits for B's entry; B stages its
   own bytes in the shared staging and enters its island, where it stays until the parent releases it; A publishes.
   The parent reads entered 3 with one context active (A's done, B's still in its island) and only then releases B,
   whose unpublished build is discarded. The winner is A by construction, with A's own bytes. */
static void ex_pair(void) {
    ex_begin("pair"); EX->ready = 0;
    L c = fork();
    if (c == 0) {
        struct thr t;
        if (spawn(&t, ex_late, 0) <= 0 || !await(&EX->ready, 1000)) exit_group(114);
        sc(110, EX_ARM_A, 0, 0);
        ex_run(0);
    }
    int published = c > 0 && ex_wait_phase(3, 1, 0, 3000);
    sc(110, EX_RELEASE_PAIR, 0, 0);
    struct ln l; l.n = 0; ls(&l, "SMP-EXEC pair gate entered "); ld(&l, published ? 3 : 0);
    ls(&l, " active "); ld(&l, published ? 1 : 0); ls(&l, " release 1"); le(&l);
    if (!published && c > 0) sc(NR_KILL, c, SIGKILL, 0);
    int st = -1; L w = c > 0 ? wait4(c, &st, 0, 0) : -1;
    int quiet = ex_quiet();
    ex_dump("pair", "after"); ex_done("pair", w == c ? c : -1, st, quiet); ex_frames("pair");
}
/* MEM-EXEC-DEATH: the caller waits in its island until the parent, runnable on another processor, has killed it. */
static void ex_death(void) {
    ex_begin("death");
    L c = fork();
    if (c == 0) {
        sc(110, EX_ARM_DEATH, 0, 0);
        ex_run(0);
    }
    int entered = c > 0 && ex_wait_phase(0, 0, 1, 3000);
    if (c > 0) sc(NR_KILL, c, SIGKILL, 0);
    sc(110, EX_RELEASE_DEATH, 0, 0);
    int st = -1; L w = c > 0 ? wait4(c, &st, 0, 0) : -1;
    int quiet = entered && ex_quiet();
    ex_dump("death", "after"); ex_done("death", w == c ? c : -1, st, quiet); ex_frames("death");
}
/* A reading, never a gate: a child whose second thread, spinning on another processor, is ended in place by its main
   thread's exit_group, with no exec, its free memory read as the exec cases' are. The pair is the only exec case with a
   second thread and settles 16 kB short; the same shortfall here puts it on an ended thread's slot (its kernel stack
   kept with the slot until reuse), not on exec. */
static void ex_spin(void *unused) { (void)unused; EX->ready = 1; for (;;) {} }
static void ex_thread_end(void) {
    ex_begin("threadend"); EX->ready = 0;
    L c = fork();
    if (c == 0) {
        struct thr t;
        if (spawn(&t, ex_spin, 0) <= 0 || !await(&EX->ready, 1000)) exit_group(114);
        exit_group(72);
    }
    int st = -1; L w = c > 0 ? wait4(c, &st, 0, 0) : -1;
    int quiet = ex_quiet();
    ex_dump("threadend", "after"); ex_done("threadend", w == c ? c : -1, st, quiet); ex_frames("threadend");
}
/* MEM-EXEC-ARG-FAIL: the seventeen private argument allocations each refused once, in the caller itself; nothing of
   the caller changes (memory, a close-on-exec pipe, ids, working directory) and free memory returns exactly. */
static void ex_alloc_failures(void) {
    int fd[2] = {-1,-1};
    volatile U *canary = map(4096, PROT_RW, MAP_PRIVATE_ANON);
    char cwd0[256], cwd1[256];
    memset(cwd0, 0, sizeof cwd0);
    memset(cwd1, 0, sizeof cwd1);
    L cwdlen = sc(79, cwd0, sizeof cwd0, 0);
    U uid = (U)sc(102,0,0,0), eu = (U)sc(107,0,0,0), gid = (U)sc(104,0,0,0), eg = (U)sc(108,0,0,0);
    L pipeok = sc(NR_PIPE2, fd, O_CLOEXEC, 0);
    U value = 1, got = 0;
    int prepared = (L)canary > 0 && pipeok == 0 && cwdlen > 0;
    if (prepared) {
        canary[0] = 0x5105beef;
        prepared = sc(NR_WRITE, fd[1], &value, 8) == 8 && sc(NR_READ, fd[0], &got, 8) == 8 && got == value;
    }
    ex_begin("alloc");
    U free0 = memfree_kb(), good = 0;
    for (U i = 0; i < 17; i++) {
        char *av[] = { "/bin/smpexeca", "exec-signature", "A", "AAAAAAAAAAAAAAAA", 0 };
        char *ev[] = { "EX_SIG=AAAAAAAAAAAAAAAA", 0 };
        sc(110, EX_FAIL_BASE + i, 0, 0);
        L ret = sc(NR_EXECVE, av[0], av, ev);
        int intact = prepared && canary[0] == 0x5105beef && (U)sc(102,0,0,0) == uid && (U)sc(107,0,0,0) == eu && (U)sc(104,0,0,0) == gid && (U)sc(108,0,0,0) == eg;
        value = 0xa110c000 + i; got = 0;
        if (intact) intact = sc(NR_WRITE, fd[1], &value, 8) == 8 && sc(NR_READ, fd[0], &got, 8) == 8 && got == value && sc(79, cwd1, sizeof cwd1, 0) == cwdlen && same(cwd0, cwd1);
        if (ret == -12 && intact) good++;
        struct ln l;l.n=0;ls(&l,"SMP-EXEC alloc index ");ld(&l,i);ls(&l," ret ");lsd(&l,ret);ls(&l," canary ");ld(&l,intact);le(&l);
    }
    int quiet = ex_quiet();U free1 = memfree_kb();ex_dump("alloc", "after");
    struct ln l;l.n=0;ls(&l,"SMP-EXEC alloc done rounds 17 good ");ld(&l,good);ls(&l," quiet ");ld(&l,quiet);ls(&l," free-before ");ld(&l,free0);ls(&l," free-after ");ld(&l,free1);le(&l);
    if (fd[0] >= 0) sc(NR_CLOSE,fd[0],0,0);
    if (fd[1] >= 0) sc(NR_CLOSE,fd[1],0,0);
    if ((L)canary > 0) sc(NR_MUNMAP,canary,4096,0);
}
/* A reading, never a gate, after the thread-end one: a child whose main thread execs `/bin/smpprobe noop` while its
   second thread spins, so the exec ends that sibling in place and builds nothing beside it; its free memory read as
   the other cases' are. Against the thread-end reading it says whether the pair's 16 kB follows a sibling ended by an
   exec. */
static void ex_exec_end(void) {
    ex_begin("execend"); EX->ready = 0;
    L c = fork();
    if (c == 0) {
        struct thr t;
        if (spawn(&t, ex_spin, 0) <= 0 || !await(&EX->ready, 1000)) exit_group(114);
        char *argv[] = { "/bin/smpprobe", "noop", 0 };
        sc(NR_EXECVE, argv[0], argv, envp);
        exit_group(115);
    }
    int st = -1; L w = c > 0 ? wait4(c, &st, 0, 0) : -1;
    int quiet = ex_quiet();
    ex_dump("execend", "after"); ex_done("execend", w == c ? c : -1, st, quiet); ex_frames("execend");
}
static void row_execspace(void) {
    EX = shared_page();
    if ((L)EX <= 0) { say("FAIL execspace shared page"); return; }
    nap(1500000000); /* the kernel's measured TSC rate must exist before bounded forcing */
    ex_ordinary(0);
    ex_ordinary(1);
    if (started_cpus >= 2) { ex_pair(); ex_death(); }
    else { say("SMP-EXEC pair not-asked cpus 1"); say("SMP-EXEC death not-asked cpus 1"); }
    ex_alloc_failures();
    ex_thread_end(); /* last: whatever it leaves cannot reach the alloc case's exact reading */
    ex_exec_end();
    say("SMP-EXEC done");
}
