/* flock: a release must retry waiters on this node, and only this node.
 * Count voluntary context switches and measure the cost of unlock even
 * when there are many unrelated readers. Time is reported, not gated. */
#include "wait-abi.h"

enum { readers = 200, batches = 5, pairs = 100 };
struct state { word ready, blocked; };
static volatile struct state *report;
static int other;
static word cycles_per_us;

static word cycles(void) {
    unsigned lo, hi;
    __asm__ volatile("lfence; rdtsc" : "=a"(lo), "=d"(hi) : : "memory");
    return ((word)hi << 32) | lo;
}
static void pair(void) {
    require(!call(73, other, 2, 0) && !call(73, other, 8, 0), "uncontended lock");
}
/* The waiter opens the same node independently, not a duplicate of the
 * holder. Release by unlock, downgrade (shared waiter), then last close. */
static int lock_wait(int mode) {
    int held = call(2, "/tmp/held", 66, 0600);
    require(held >= 0 && !call(73, held, 2, 0), "hold lock");
    report[0].ready = 0;
    int p = spawn();
    if (!p) {
        require(!call(3, held, 0, 0), "drop duplicate");
        int fd = call(2, "/tmp/held", 2, 0);
        require(fd >= 0, "second opener");
        word initial = parks();
        report[0].ready = 1;
        require(!call(73, fd, mode == 1 ? 1 : 2, 0), "waiting lock");
        report[0].blocked = parks() - initial;
        end(0);
    }
    while (!report[0].ready) sleep_ms(1);
    for (int i = 0; i < 8; i++) { sleep_ms(1); pair(); }
    sleep_ms(1);
    if (mode == 2) require(!call(3, held, 0, 0), "last close");
    else require(!call(73, held, mode ? 1 : 8, 0), "release lock");
    join(p);
    if (mode != 2) require(!call(3, held, 0, 0), "close");
    int ok = report[0].blocked == 1;
    text(ok ? "PASS " : "FAIL "); text("WAIT-NODE "); number(mode);
    text(" parks="); number(report[0].blocked); text(" expected=1\n");
    return !ok;
}
static int cost(int n) {
    int fd[2], pid[readers];
    char bytes[readers];
    require(!call(22, fd, 0, 0), "pipe");
    for (int i = 0; i < n; i++) {
        bytes[i] = 'a'; report[i].ready = 0;
        pid[i] = spawn();
        if (!pid[i]) {
            char byte;
            word initial = parks();
            report[i].ready = 1;
            require(call(0, fd[0], &byte, 1) == 1 && byte == 'a', "read");
            report[i].blocked = parks() - initial;
            end(0);
        }
    }
    for (int i = 0; i < n; i++) while (!report[i].ready) sleep_ms(1);
    word t[batches];
    for (int j = 0; j < batches; j++) {
        sleep_ms(1); /* let the last child or a needless retry reach read */
        word start = cycles();
        for (int i = 0; i < pairs; i++) pair();
        word elapsed = cycles() - start;
        int k = j;
        while (k && t[k-1] > elapsed) { t[k] = t[k-1]; k--; }
        t[k] = elapsed;
    }
    sleep_ms(1);
    if (n) require(call(1, fd[1], bytes, n) == n, "release readers");
    word parked = 0, wrong = 0;
    for (int i = 0; i < n; i++) {
        join(pid[i]);
        parked += report[i].blocked;
        wrong += report[i].blocked != 1;
    }
    call(3, fd[0], 0, 0); call(3, fd[1], 0, 0);
    text(wrong ? "FAIL " : "PASS "); text("WAIT-FLOCK readers="); number(n);
    text(" parks="); number(parked); text(" wrong="); number(wrong);
    text(" ns-per-pair="); number(t[batches / 2] * 1000 / cycles_per_us / pairs); text("\n");
    return !!wrong;
}
static void __attribute__((used)) run(void) {
    report = (void *)sys(9, 0, readers * sizeof *report, 3, 33, -1, 0);
    require((long)report > 0, "shared page");
    other = call(2, "/tmp/unrelated", 66, 0600);
    require(other >= 0, "other file");
    word begin = mono(), x = cycles();
    sleep_ms(300); /* same TSC calibration as openmany cost */
    word y = cycles(), us = (mono() - begin) / 1000;
    require(us && y > x, "clock");
    cycles_per_us = (y - x) / us;
    require(cycles_per_us, "calibration");
    int bad = 0;
    bad += cost(0);
    bad += cost(20);
    bad += cost(readers);
    // The costs above exercise the sole-opener path. Make the unrelated
    // node shared too: each of its unlocks must inspect the blocked lock
    // waiter and reject it by node, not simply avoid scanning the slots.
    int extra = call(2, "/tmp/unrelated", 2, 0);
    require(extra >= 0, "unrelated second opener");
    for (int mode = 0; mode < 3; mode++) bad += lock_wait(mode);
    require(!call(3, extra, 0, 0), "close extra");
    text("waiters: failures="); number(bad); text("\n");
    end(bad != 0);
}
__asm__(".global _start\n_start:\n andq $-16,%rsp\n call run\n ud2\n");
