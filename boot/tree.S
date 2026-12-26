/* tree.S — the file tree's storage and its two block moves (px27).

   Listed under `asm` in kernel/wolf.pkg like every file here. Module
   state holds scalars only ([mem.static.3]) and a system call that
   waits gives up its stack (kernel/sched, "Regions"), so kernel/tree's
   state is words here, named with `extern "c" let` and read and
   written volatile; everything else the tree keeps is in frames.

     pax_tree_state   32 eight-byte words: whether the tree is made,
                      the inode table's frame, the inodes live, the
                      frames held and the cap, the free inodes' list,
                      the page of zeros a hole reads as, the refusals
                      counted (kernel/tree names each word)
     pax_scratch      1024 bytes for each of 64 processors (kernel/smp's
                      MAX): the file system's call-scoped words, each
                      processor's own (kernel/scratch names each word)

     pax_tree_copy(dst, src, bytes)   copy `bytes` from src to dst,
                                      upwards (the two never overlap: a
                                      frame, the archive, a user page
                                      through the HHDM): REP MOVSQ for
                                      bytes / 8, REP MOVSB for the rest
     pax_tree_zero(dst, bytes)        store `bytes` zero bytes from dst
                                      upwards: REP STOSQ, REP STOSB
     pax_scan_nul(src, bytes)         pax#718: the index of the first
                                      zero byte of [src, src + bytes), or
                                      bytes when there is none; reads no
                                      byte outside the range (a byte at a
                                      time to an 8-aligned address, then
                                      aligned quadwords while eight bytes
                                      are left, then a byte at a time)

     pax_count_leaves(at, n)          of the n page-table entries from at,
                                      how many are present (bit 0), plus
                                      2^32 for each that is borrowed (bit
                                      9: kernel/paging's BORROWED, which
                                      only a present entry carries)

   All four take kernel addresses only (the HHDM), so SMAP is never
   relaxed for them. The direction flag is clear: SYSCALL's FMASK clears
   it on entry and the psABI keeps it clear at a call.

   Written from the Intel SDM vol. 2 (MOVS, STOS, the REP prefix) and the
   x86-64 psABI (%rdi %rsi %rdx the arguments, %rcx %rax %r8 %r9
   caller-saved); pax_scan_nul's quadword test is the zero-byte test of
   H. S. Warren, Hacker's Delight, 2nd ed., section 6-1: (x - 0x01..01)
   & ~x & 0x80..80 is nonzero exactly when x has a zero byte, and its
   lowest set bit is in the lowest such byte. It is computed with OR and
   XOR alone, t & ~x as (t | x) ^ x and v & 0x80..80 as
   (v | 0x7f..7f) ^ 0x7f..7f, and the lowest flagged byte is found a byte
   at a time, so every instruction here is one clef assembles as GNU as
   does (tests/kernel-as K5: clef's census has no NOT, no BSF and no AND
   of two registers). No Linux source; no other kernel's source. */

        .text
        .globl pax_tree_copy
        .type pax_tree_copy, @function
pax_tree_copy:
        movq    %rdx, %rcx
        shrq    $3, %rcx
        rep movsq
        movq    %rdx, %rcx
        andq    $7, %rcx
        rep movsb
        ret
        .size pax_tree_copy, . - pax_tree_copy

        .globl pax_tree_zero
        .type pax_tree_zero, @function
pax_tree_zero:
        xorl    %eax, %eax
        movq    %rsi, %rcx
        shrq    $3, %rcx
        rep stosq
        movq    %rsi, %rcx
        andq    $7, %rcx
        rep stosb
        ret
        .size pax_tree_zero, . - pax_tree_zero

        .globl pax_count_leaves
        .type pax_count_leaves, @function
pax_count_leaves:
        xorl    %eax, %eax
        testq   %rsi, %rsi
        je      2f
1:      movq    (%rdi), %rcx
        movq    %rcx, %rdx
        andl    $1, %ecx
        addq    %rcx, %rax
        shrq    $9, %rdx
        andl    $1, %edx
        shlq    $32, %rdx
        addq    %rdx, %rax
        addq    $8, %rdi
        subq    $1, %rsi
        jne     1b
2:      ret
        .size pax_count_leaves, . - pax_count_leaves

        .globl pax_scan_nul
        .type pax_scan_nul, @function
pax_scan_nul:
        xorl    %eax, %eax
1:      cmpq    %rsi, %rax              /* the head: to an 8-aligned address */
        jae     5f
        movq    %rdi, %rcx
        addq    %rax, %rcx
        testb   $7, %cl
        jz      2f
        cmpb    $0, (%rdi,%rax)
        je      6f
        incq    %rax
        jmp     1b
2:      movabsq $0x0101010101010101, %r8
        movabsq $0x7f7f7f7f7f7f7f7f, %r9
3:      movq    %rsi, %rdx              /* the body: while eight bytes are left */
        subq    %rax, %rdx
        cmpq    $8, %rdx
        jb      4f
        movq    %rdi, %rcx
        addq    %rax, %rcx
        movq    (%rcx), %rcx            /* x */
        movq    %rcx, %rdx
        subq    %r8, %rdx               /* t = x - 0x01..01 */
        orq     %rcx, %rdx
        xor     %rcx, %rdx              /* t & ~x */
        orq     %r9, %rdx
        xor     %r9, %rdx               /* & 0x80..80 */
        jnz     7f
        addq    $8, %rax
        jmp     3b
4:      cmpq    %rsi, %rax              /* the tail */
        jae     5f
        cmpb    $0, (%rdi,%rax)
        je      6f
        incq    %rax
        jmp     4b
5:      movq    %rsi, %rax              /* no zero byte */
6:      ret
7:      testb   $0x80, %dl              /* the lowest flag: the first zero byte */
        jnz     6b
        shrq    $8, %rdx
        incq    %rax
        jmp     7b
        .size pax_scan_nul, . - pax_scan_nul

        .section .bss
        .p2align 6
        .globl pax_tree_state
pax_tree_state:
        .zero 256
        /* an inode's bars (kernel/tree's `bar_readers`): a word for each of its MAX_INODES */
        .p2align 6
        .globl pax_tree_bars
pax_tree_bars:
        .zero 8 * 16384
        .p2align 6
        .globl pax_scratch
pax_scratch:
        .zero 1024 * 64

        .section .note.GNU-stack, "", @progbits
