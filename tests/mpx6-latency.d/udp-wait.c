/* A pipe-only wait beside unrelated datagrams. PAX retries a blocked call
 * by returning to its syscall instruction: every unnecessary retry that
 * blocks again adds a voluntary context switch. Count those switches, not
 * elapsed time. A mixed poll must still see a real datagram.
 * Freestanding x86-64 Linux ABI, like the processor tests. */
typedef unsigned long word;
static long sys(long nr, long a, long b, long c, long d, long e, long f) {
    register long r10 __asm__("r10") = d;
    register long r8 __asm__("r8") = e;
    register long r9 __asm__("r9") = f;
    __asm__ volatile("syscall" : "+a"(nr) : "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9)
                     : "rcx", "r11", "memory");
    return nr;
}
#define call(n,a,b,c) sys(n,(long)(a),(long)(b),(long)(c),0,0,0)
static void text(const char *s) {
    long len = 0;
    while (s[len]) len++;
    call(1, 1, s, len);
}
static void number(word n) {
    char b[24]; int i = sizeof b;
    do { b[--i] = '0' + n % 10; n /= 10; } while (n);
    call(1, 1, b + i, sizeof b - i);
}
static void end(int n) { call(60, n, 0, 0); __builtin_unreachable(); }
static void require(int ok, const char *reason) {
    if (!ok) { text("FAIL waiters: "); text(reason); text("\n"); end(1); }
}
static void sleep_ms(word ms) {
    word ts[2] = {ms / 1000, ms % 1000 * 1000000};
    require(!call(35, ts, 0, 0), "nanosleep");
}
static int spawn(void) {
    int p = call(57, 0, 0, 0);
    require(p >= 0, "fork");
    return p;
}
static void join(int p) {
    int status = -1;
    require(call(61, p, &status, 0) == p && !status, "wait4");
}
static word parks(void) {
    word ru[18];
    require(!call(98, 0, ru, 0), "getrusage");
    return ru[16]; /* ru_nvcsw */
}
static volatile struct shared { word ready, sent, stop, spins; } *s;
static int tx[2], udp;
static unsigned char addr[16] = {2, 0, 0x76, 0x27, 127, 0, 0, 1};
static void datagram(void) {
    char x = 'x';
    require(sys(44, udp, (long)&x, 1, 0, (long)addr, 16) == 1, "sendto");
}
static void drain(void) {
    char x;
    require(sys(45, udp, (long)&x, 1, 0, 0, 0) == 1 && x == 'x', "recvfrom");
}
static word mono(void) {
    word ts[2];
    require(!call(228, 1, ts, 0), "clock_gettime");
    return ts[0] * 1000000000 + ts[1];
}
static int empty_read(int busy) {
    s->ready = 0;
    int sender = spawn();
    if (!sender) {
        while (!s->ready) sleep_ms(1);
        for (int i = 0; i < 8; i++) { sleep_ms(1); datagram(); drain(); }
        sleep_ms(1);
        char byte = 'a';
        require(call(1, tx[1], &byte, 1) == 1, "write");
        end(0);
    }
    char byte;
    word initial = parks();
    s->ready = 1;
    require(call(0, tx[0], &byte, 1) == 1 && byte == 'a', "read");
    word count = parks() - initial;
    join(sender);
    text(count == 1 ? "PASS " : "FAIL "); text("WAIT-UDP "); text(busy ? "busy" : "idle");
    text(" parks="); number(count); text(" expected=1\n");
    return count != 1;
}
enum { poll_ms = 300, tick_ns = 10000000, lost_ms = 1000 }; /* kernel/timer: PERIOD_NS */
struct pollfd { int fd; short events, revents; };
static int poll_wait(int mixed) {
    struct pollfd fds[2] = {{tx[0], 1, 0}, {udp, 1, 0}};
    s->ready = s->sent = s->stop = 0;
    int sender = spawn();
    if (!sender) {
        while (!s->ready) sleep_ms(1);
        do {
            sleep_ms(1);
            datagram();
            s->sent++;
            if (mixed) break;
            drain();
        } while (!s->stop);
        end(0);
    }
    word initial = parks(), start = mono();
    s->ready = 1;
    long rc = call(7, fds, mixed ? 2 : 1, poll_ms);
    word ns = mono() - start, count = parks() - initial;
    s->stop = 1;
    join(sender);
    if (mixed) drain();
    // The parks are the verdict: an empty retry must never consume the
    // timeout or start another. The clock's steps are whole ticks, and a
    // timed poll never ends before its time. How late it ends is no fault
    // of the kernel on a shared host; only a second past the deadline
    // says that its wake was lost.
    int ok = rc == mixed && !fds[0].revents && fds[1].revents == mixed && s->sent != 0 && count == 1;
    word timeout = poll_ms * 1000000UL;
    ok &= ns % tick_ns == 0;
    // The datagram ended the mixed poll: its data is there (drain, above),
    // and the poll's own deadline had not come.
    if (mixed) ok &= ns < timeout;
    else ok &= ns >= timeout && ns < timeout + lost_ms * 1000000UL;
    text(ok ? "PASS " : "FAIL "); text(mixed ? "WAIT-MIXED" : "WAIT-POLL");
    text(" ns="); number(ns); text(" parks="); number(count); text(" sent="); number(s->sent);
    text(" result="); number(rc); text("\n");
    return !ok;
}
static void __attribute__((used)) run(void) {
    s = (void *)sys(9, 0, 4096, 3, 33, -1, 0);
    require((long)s > 0, "shared page");
    require(!call(22, tx, 0, 0), "pipe");
    udp = call(41, 2, 2, 0);
    require(udp >= 0 && !call(49, udp, addr, 16), "UDP socket");
    sleep_ms(1300); /* scheduler measures its TSC rate after 100 ticks */
    int bad = poll_wait(0);
    bad += poll_wait(1);
    bad += empty_read(0);
    s->stop = 0;
    int hog = spawn();
    if (!hog) { while (!s->stop) s->spins++; end(0); }
    bad += empty_read(1);
    s->stop = 1;
    join(hog);
    require(s->spins != 0, "spinner absent");
    text("waiters: failures="); number(bad); text("\n");
    end(bad != 0);
}
__asm__(".global _start\n_start:\n andq $-16,%rsp\n call run\n ud2\n");
