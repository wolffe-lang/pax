/* The two x86-64 syscalls and the addresses of their arguments. Slot 3
   also gives the shared fstab reader a stable page for its input bytes.
   Each call returns zero or the kernel's negative errno, unchanged. */
        .bss
        .balign 16
mount_data:
        .skip 16384
        .text
        .globl mount_page
        .type mount_page, @function
mount_page:
        leaq mount_data(%rip), %rax
        shlq $12, %rdi
        addq %rdi, %rax
        ret
        .size mount_page, . - mount_page

        .globl mount_attach
        .type mount_attach, @function
mount_attach:
        movq %rdi, %r10
        leaq mount_data(%rip), %rdi
        leaq mount_data+4096(%rip), %rsi
        leaq mount_data+8192(%rip), %rdx
        xorl %r8d, %r8d
        movl $165, %eax
        syscall
        ret
        .size mount_attach, . - mount_attach

        .globl mount_detach
        .type mount_detach, @function
mount_detach:
        leaq mount_data+4096(%rip), %rdi
        xorl %esi, %esi
        movl $166, %eax
        syscall
        ret
        .size mount_detach, . - mount_detach
        .section .note.GNU-stack,"",@progbits
