/* Two distinct executables, selected by the kernel file pin, not by argv.
   Build with EX_TAG=65 and EX_TAG=66. No libc, shell, host or home access. */
#if EX_TAG != 65 && EX_TAG != 66
#error EX_TAG must select an immutable A or B target
#endif
typedef unsigned long U;
typedef long L;
static L call(L nr, L a, L b, L c) {
    L r;
    __asm__ volatile("syscall" : "=a"(r) : "a"(nr), "D"(a), "S"(b), "d"(c) : "rcx", "r11", "memory");
    return r;
}
static int eq(const char *a, const char *b) {
    U i = 0;
    while (i < 128 && a[i] && a[i] == b[i]) i++;
    return i < 128 && a[i] == b[i];
}
extern void _start(void);
#define AT_EXECFN 31
__attribute__((used)) static void target_main(U *sp) {
#if EX_TAG == 65
    const char *path = "/bin/smpexeca", *tag = "A", *payload = "AAAAAAAAAAAAAAAA", *env = "EX_SIG=AAAAAAAAAAAAAAAA";
#else
    const char *path = "/bin/smpexecb", *tag = "B", *payload = "BBBBBBBBBBBBBBBB", *env = "EX_SIG=BBBBBBBBBBBBBBBB";
#endif
    int ok = sp[0] == 4 && ((U)sp & 15) == 0;
    char **av = (char **)(sp + 1);
    if (ok) ok = eq(av[0], path) && eq(av[1], "exec-signature") && eq(av[2], tag) && eq(av[3], payload) && av[4] == 0;
    char **ep = av + sp[0] + 1;
    if (ok) ok = ep[0] && eq(ep[0], env) && ep[1] == 0;
    U seen = 0;
    if (ok) {
        U *aux = (U *)(ep + 2);
        for (U i = 0; i < 32; i++, aux += 2) {
            U k = aux[0], v = aux[1];
            if (!k) break;
            if (k < 64) seen |= 1ul << k;
            if (k == 3 && v == 0) ok = 0;
            if (k == 4 && v != 56) ok = 0;
            if (k == 5 && (v == 0 || v > 64)) ok = 0;
            if (k == 6 && v != 4096) ok = 0;
            if (k == 9 && v != (U)&_start) ok = 0;
            if (k == 11 && v != (U)call(102, 0, 0, 0)) ok = 0;
            if (k == 12 && v != (U)call(107, 0, 0, 0)) ok = 0;
            if (k == 13 && v != (U)call(104, 0, 0, 0)) ok = 0;
            if (k == 14 && v != (U)call(108, 0, 0, 0)) ok = 0;
            if (k == 25 && (v <= (U)sp || (v & 15) || v >= (U)av[0])) ok = 0;
            if (k == AT_EXECFN && !eq((const char *)v, path)) ok = 0;
        }
        U need = (1ul<<3)|(1ul<<4)|(1ul<<5)|(1ul<<6)|(1ul<<9)|(1ul<<11)|(1ul<<12)|(1ul<<13)|(1ul<<14)|(1ul<<25)|(1ul<<AT_EXECFN);
        if ((seen & need) != need) ok = 0;
    }
    static char msg[] = "SMP-EXEC-SIG tag A ok 0\n"; /* static: no implicit copy routine in a program without libc */
    msg[17] = EX_TAG;
    msg[sizeof msg - 3] = ok ? '1' : '0';
    call(1, 1, (L)msg, sizeof msg - 1);
    for (;;) call(231, ok ? 70 + EX_TAG - 65 : 99, 0, 0);
}
__asm__(".text\n.globl _start\n.type _start, @function\n_start:\n\txor %ebp, %ebp\n\tmov %rsp, %rdi\n\tand $-16, %rsp\n\tcall target_main\n\tud2\n");
