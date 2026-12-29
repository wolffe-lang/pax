/* Helpers for the freestanding x86-64 Linux ABI probes. */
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
static word mono(void) {
    word ts[2];
    require(!call(228, 1, ts, 0), "clock_gettime");
    return ts[0] * 1000000000 + ts[1];
}
