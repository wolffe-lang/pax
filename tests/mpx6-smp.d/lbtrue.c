/* tests/mpx6-smp.d/lbtrue.c: a program that exits 0 at once, the Linux bar's null and spawn target (notes/linux-bar.md).
 * Freestanding, a few hundred bytes, so an exec of it measures the kernel's exec and not a C library's start:
 *   gcc -nostdlib -static -ffreestanding -fno-stack-protector -fno-pie -no-pie -O2 -o lbtrue lbtrue.c */
void _start(void) {
    __asm__ volatile("mov $60, %eax\n\txor %edi, %edi\n\tsyscall");
    for (;;) {
    }
}
