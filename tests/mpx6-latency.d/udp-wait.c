/* A pipe-only wait beside unrelated datagrams. PAX retries a blocked call
 * by returning to its syscall instruction: every unnecessary retry that
 * blocks again adds a voluntary context switch. Count those switches, not
 * elapsed time. A mixed poll must still see a real datagram.
 * Freestanding x86-64 Linux ABI, like the processor tests. */
#include "wait-abi.h"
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
