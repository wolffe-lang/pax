.text
.globl adopt_diagnostic_getfd
.type adopt_diagnostic_getfd,@function
adopt_diagnostic_getfd:
    movl $1, %esi /* F_GETFD */
    xorl %edx, %edx
    movl $72, %eax /* fcntl */
    syscall
    ret
.size adopt_diagnostic_getfd,.-adopt_diagnostic_getfd
.section .note.GNU-stack,"",@progbits
