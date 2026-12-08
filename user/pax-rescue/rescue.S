/* rescue.S: pax-rescue's two system calls wolf has no builtin for, each the
   x86-64 `syscall` instruction made from wolf through `extern "c" fn`:

     rescue_byte(slot, i, b)   byte i of buffer `slot` (0 the source, 1 the
                               target, 2 the filesystem type; 4 KiB each, a
                               path ended by the caller's NUL) set to b
     rescue_mount(flags)       mount(source, target, type, flags, NULL), 165
     rescue_umount(flags)      umount2(target, flags), 166

   Each returns the kernel's result: 0, or -errno. Written from the x86-64
   psABI (the argument registers; the `syscall` convention: %rcx and %r11
   clobbered, the fourth argument in %r10), the syscall table's numbers,
   mount(2) and umount2(2); user/init/init.S's and user/fsck/open.S's
   shape. No libc source; no kernel source. */

        .section .bss
        .balign 16
rescue_bufs:
        .skip 12288

        .text
        .globl rescue_byte
        .type rescue_byte, @function
rescue_byte:
        shlq    $12, %rdi
        leaq    rescue_bufs(%rip), %rax
        addq    %rdi, %rax
        movb    %dl, (%rax,%rsi)
        ret
        .size rescue_byte, . - rescue_byte

        .globl rescue_mount
        .type rescue_mount, @function
rescue_mount:
        movq    %rdi, %r10                      /* flags */
        leaq    rescue_bufs(%rip), %rdi         /* source */
        leaq    rescue_bufs+4096(%rip), %rsi    /* target */
        leaq    rescue_bufs+8192(%rip), %rdx    /* type */
        xorl    %r8d, %r8d                      /* no data */
        movl    $165, %eax
        syscall
        ret
        .size rescue_mount, . - rescue_mount

        .globl rescue_umount
        .type rescue_umount, @function
rescue_umount:
        movq    %rdi, %rsi                      /* flags */
        leaq    rescue_bufs+4096(%rip), %rdi    /* target */
        movl    $166, %eax
        syscall
        ret
        .size rescue_umount, . - rescue_umount

        .section .note.GNU-stack,"",@progbits
