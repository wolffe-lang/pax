/* setup.S: the system call wolf has no builtin for, made directly.

     setup_unblock()      rt_sigprocmask(SIG_SETMASK, {}, NULL, 8), 14: no
                          signal stays blocked; the kernel's answer, a
                          negative errno on failure

   Written from the x86-64 psABI (the argument registers, the `syscall`
   convention: the fourth argument in %r10, %rcx and %r11 clobbered),
   the syscall table's numbers and rt_sigprocmask(2) (SIG_SETMASK is 2; a
   kernel signal set is 8 bytes). No libc source; no kernel source. */

        .text
        .globl setup_unblock
        .type setup_unblock, @function
setup_unblock:
        subq    $8, %rsp
        movq    $0, (%rsp)
        movl    $14, %eax
        movl    $2, %edi
        movq    %rsp, %rsi
        xorl    %edx, %edx
        movl    $8, %r10d
        syscall
        addq    $8, %rsp
        ret
        .size setup_unblock, . - setup_unblock

        .section .note.GNU-stack,"",@progbits
