/* The stackgive kind (STACK-GIVE, pax#1109): a thread with a signal to take is switched in on another thread's kernel
   stack while its space's mm word is held on another processor. A round has three parts, each process new:
     - the victim: its main thread asleep in a futex wait, its second thread growing the break when told to, which a test
       kernel holds with the space's mm word taken and the kernel lock given back (lockled's `stack_hold`);
     - the outgoing thread, a process of its own: once the word is held it signals the victim's main thread and leaves
       its processor in the shape's way;
     - a spinner on every other processor, so nothing else takes the victim's thread and no processor is idle.
   The shapes, by how the outgoing thread leaves: `block` (a poll with no end), `tick` (its quantum ends, or a
   spinner's), `exit` (exit_group), `die` (a signal of its own ends it, so the switch is made inside the kernel's own
   signal delivery); and `end`, a block again, the victim's signal left to its default, which ends the victim.
   The test kernel counts and says (getppid's marks, below); the rounds are not judged here. */
#define SG_BEGIN 0x5105cb11ul
#define SG_ROUND 0x5105cb12ul
#define SG_OUT 0x5105cb13ul
#define SG_CLOSE 0x5105cb14ul
#define SG_REPORT 0x5105cb15ul
#define SG_ROUNDS 40
#define SG_LOOKS 1000 /* looks of 5 ms at a round's end: 5 s, past every wait inside a round, so only lost work misses it */
#define SIGTERM 15
enum { SG_BLOCK, SG_TICK, SG_EXIT, SG_DIE, SG_END, SG_SHAPES };
static const char *const sg_names[SG_SHAPES] = { "block", "tick", "exit", "die", "end" };
struct sg_shared { volatile U ready, up, go, held, got, turn, named, stop; };
static struct sg_shared *SG;
static volatile int sg_word;
static void sg_mark(U m) { sc(NR_GETPPID, m, 0, 0); }
static void sg_hit(int sig) { (void)sig; SG->got = 1; }
/* a wait in ring 3 alone: a system call here would be a switch the round did not ask for */
static int sg_until(volatile U *w, U ms) {
    U end = rdtsc() + cycles_of_ms(ms);
    while (!*w) { if (rdtsc() > end) return 0; __asm__ volatile("pause"); }
    return 1;
}
static void sg_spin_ms(U ms) { U end = rdtsc() + cycles_of_ms(ms); while (rdtsc() < end) __asm__ volatile("pause"); }
static void sg_grow(void *unused) {
    (void)unused;
    U top = page_up((U)brk_to(0));
    SG->up = 1;
    sg_until(&SG->go, 2000);
    SG->held = 1;
    brk_to(top + 4096);
}
static void sg_victim(int shape) {
    struct thr t;
    if (shape != SG_END) on(SIGTERM, sg_hit);
    sg_mark(SG_ROUND);
    spawn(&t, sg_grow, 0);
    SG->ready = 1;
    for (;;) futex(&sg_word, FUTEX_WAIT_PRIVATE, 0);
}
static void sg_outgoing(int shape, L victim) {
    sg_mark(SG_OUT);
    if (!sg_until(&SG->up, 2000)) exit_group(1);
    sg_spin_ms(1); /* the victim's main thread into its wait, the spinners named */
    SG->go = 1;
    if (!sg_until(&SG->held, 2000)) exit_group(1);
    sg_spin_ms(1); /* the word taken, the lock given back */
    sc(NR_TGKILL, victim, victim, SIGTERM);
    if (shape == SG_TICK) for (;;) __asm__ volatile("pause");
    if (shape == SG_EXIT) exit_group(0);
    if (shape == SG_DIE) sc(NR_KILL, getpid(), SIGTERM, 0);
    for (;;) sc(7, 0, 0, -1); /* poll(2) */
}
static void sg_spinner(void) {
    U mine = 0;
    while (!SG->stop) {
        if (SG->turn != mine) { /* a new round of `tick`: this thread may be the one a tick switches out */
            mine = SG->turn;
            if (SG->named) sg_mark(SG_OUT);
        }
        __asm__ volatile("pause");
    }
    exit_group(0);
}
/* One round; whether the signal did its work: the handler ran, or the victim ended by it. */
static int sg_round(int shape) {
    int st = 0, done = 0;
    SG->ready = SG->up = SG->go = SG->held = SG->got = 0;
    L v = fork();
    if (!v) sg_victim(shape);
    for (int i = 0; i < 400 && !SG->ready; i++) nap(1000000);
    SG->named = shape == SG_TICK;
    SG->turn++;
    L o = fork();
    if (!o) sg_outgoing(shape, v);
    /* no wait4 or fork while the round runs: either would free an ended thread's stack */
    for (int i = 0; i < SG_LOOKS && !done; i++) {
        nap(5000000);
        if (shape != SG_END) done = SG->got != 0;
        else done = wait4(v, &st, WNOHANG, 0) == v;
    }
    if (shape == SG_END) { if (done) { v = 0; done = (st & 0x7f) == SIGTERM; } }
    sg_mark(SG_CLOSE);
    if (v) { sc(NR_KILL, v, SIGKILL, 0); wait4(v, &st, 0, 0); }
    sc(NR_KILL, o, SIGKILL, 0);
    wait4(o, &st, 0, 0);
    return done;
}
static void row_stackgive(void) {
    struct ln l;
    L spin[MAXC];
    int n = (int)(started_cpus < MAXC ? started_cpus : MAXC) - 2;
    SG = shared_page();
    nap(1500000000); /* the test kernel's TSC rate, which times its hold, is measured in the first second */
    for (int i = 0; i < n; i++) if (!(spin[i] = fork())) sg_spinner();
    for (int s = 0; s < SG_SHAPES; s++) {
        int done = 0;
        l.n = 0; ls(&l, "STACK-GIVE shape "); ls(&l, sg_names[s]); ls(&l, " begins"); le(&l);
        sg_mark(SG_BEGIN);
        for (int r = 0; r < SG_ROUNDS; r++) done += sg_round(s);
        sg_mark(SG_REPORT);
        l.n = 0; ls(&l, "STACK-GIVE shape "); ls(&l, sg_names[s]); ls(&l, " rounds "); ld(&l, SG_ROUNDS);
        ls(&l, " done "); ld(&l, (U)done); le(&l);
    }
    SG->stop = 1;
    for (int i = 0; i < n; i++) { int st; wait4(spin[i], &st, 0, 0); }
    say("STACK-GIVE done");
}
