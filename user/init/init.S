/* init.S — init's system calls wolf has no builtin for (px124): a session
   of its own, the console's ioctls, any child's wait, a signal to a pid,
   and /run's mount. Each is the x86-64 `syscall` instruction made
   directly (user/termwolf/tio.S's shape): the kernel's answer as is, a
   negative errno on failure.

     init_setsid()                setsid(2), 112: the caller leads a new
                                  session and group (the session child,
                                  before it takes the console)
     init_ioctl(fd, req, arg)     ioctl(2), 16: TIOCSCTTY and TIOCNOTTY
     init_kill(pid, sig)          kill(2), 62
     init_wait(pid, options)      wait4(2), 61, the status kept here and
                                  read by init_status(); no rusage
     init_status()                the last init_wait's status word
     init_tcsave(fd)              ioctl(fd, TCGETS) into the saved termios
     init_tcrestore(fd)           ioctl(fd, TCSETSW) from it: the console's
                                  modes as the boot left them, put back
                                  after each session (output drained first)
     init_mount_run()             mount("tmpfs", "/run", "tmpfs",
                                  MS_NOSUID | MS_NODEV, "mode=755"), 165
     init_reboot(cmd)             reboot(2), 169, with its two magic
                                  numbers: restart or power off, asked at
                                  the prompts of package recovery
     init_active()                open(2), 2, of the file of the terminal
                                  shown, close-on-exec: no session gets it
     init_await(fd)               fork(2), 57: the child's pid. The child is
                                  the watcher: munmap(2), 11, of all but
                                  this code's page and its stack, since a
                                  fork copies every page; poll(2), 7, for
                                  POLLPRI on that file, without end, then
                                  exit_group(2), 0 for a change, 1 for
                                  anything else
     init_proc_open(pid)          open(2), 2, of /proc for pid 0, else of
                                  /proc/PID/stat, close-on-exec
     init_proc_list(fd)           getdents64(2), 217, into 4096 bytes here
     init_proc_list_byte(i)       byte i of them
     init_proc_text(fd)           read(2), 0, into 512 bytes here
     init_proc_text_byte(i)       byte i of them
     init_proc_close(fd)          close(2), 3
     init_look(fd)                pread(2), 17, of that file from its
                                  start, the bytes kept here: how many
     init_look_byte(i)            byte i of them (i < 16)
     init_tty_byte(i, b)          byte i (i < 31) of the path init_take opens
     init_take()                  open(2), 2, for reading and writing of
                                  that path, and dup2(2), 33, to 0, 1 and 2:
                                  a session's terminal. 0, or the errno
     init_uname()                 uname(2), 63, into the utsname kept here
     init_uname_byte(i)           its release's byte i (i < 65): the boot's
                                  login record names the kernel (px133's
                                  record, user/auth/utmp.lu)

   Listed under `asm` in user/init/wolf.pkg; wolf has the link's `cc`
   assemble it ([abi.asm.link]). Written from the x86-64 psABI (the
   argument registers, the `syscall` convention: %rcx and %r11
   clobbered, the fourth argument in %r10), the syscall table's numbers,
   setsid(2), reboot(2), ioctl_tty(2) (TIOCSCTTY 0x540E, TIOCNOTTY 0x5422, TCGETS
   0x5401, TCSETSW 0x5403), termios(3) (the kernel's structure, 36 bytes,
   as px13 measured it: notes/px13), wait4(2), kill(2), mount(2) and
   uname(2) (struct utsname: six fields of 65 bytes, the release the
   third, as user/logd/raw.S reads it). No libc source; no kernel source. */

        .text
        .globl init_setsid
        .type init_setsid, @function
init_setsid:
        movl    $112, %eax
        syscall
        ret
        .size init_setsid, . - init_setsid

        .globl init_ioctl
        .type init_ioctl, @function
init_ioctl:
        movl    $16, %eax
        syscall
        ret
        .size init_ioctl, . - init_ioctl

        .globl init_kill
        .type init_kill, @function
init_kill:
        movl    $62, %eax
        syscall
        ret
        .size init_kill, . - init_kill

        .globl init_wait
        .type init_wait, @function
init_wait:
        movq    %rsi, %rdx              /* options */
        leaq    init_st(%rip), %rsi     /* the status word */
        xorl    %r10d, %r10d            /* no rusage */
        movl    $61, %eax
        syscall
        ret
        .size init_wait, . - init_wait

        .globl init_status
        .type init_status, @function
init_status:
        movl    init_st(%rip), %eax     /* zero-extends into %rax */
        ret
        .size init_status, . - init_status

        .globl init_tcsave
        .type init_tcsave, @function
init_tcsave:
        movl    $0x5401, %esi           /* TCGETS */
        leaq    init_tc(%rip), %rdx
        movl    $16, %eax
        syscall
        ret
        .size init_tcsave, . - init_tcsave

        .globl init_tcrestore
        .type init_tcrestore, @function
init_tcrestore:
        movl    $0x5403, %esi           /* TCSETSW */
        leaq    init_tc(%rip), %rdx
        movl    $16, %eax
        syscall
        ret
        .size init_tcrestore, . - init_tcrestore

        .globl init_mount_run
        .type init_mount_run, @function
init_mount_run:
        leaq    init_tmpfs(%rip), %rdi  /* source */
        leaq    init_run(%rip), %rsi    /* target */
        leaq    init_tmpfs(%rip), %rdx  /* type */
        movl    $6, %r10d               /* MS_NOSUID | MS_NODEV */
        leaq    init_mode(%rip), %r8    /* data */
        movl    $165, %eax
        syscall
        ret
        .size init_mount_run, . - init_mount_run

        .globl init_reboot
        .type init_reboot, @function
init_reboot:
        movl    %edi, %edx              /* the command */
        movl    $0xfee1dead, %edi       /* LINUX_REBOOT_MAGIC1 */
        movl    $672274793, %esi        /* LINUX_REBOOT_MAGIC2 */
        xorl    %r10d, %r10d
        movl    $169, %eax
        syscall
        ret
        .size init_reboot, . - init_reboot

        .globl init_active
        .type init_active, @function
init_active:
        leaq    init_shown(%rip), %rdi
        movl    $0x80000, %esi          /* O_RDONLY | O_CLOEXEC */
        xorl    %edx, %edx
        movl    $2, %eax
        syscall
        ret
        .size init_active, . - init_active

        .p2align 8                      /* in one page, whole: the rest is given back */
        .globl init_await
        .type init_await, @function
init_await:
        movl    $57, %eax
        syscall
        testq   %rax, %rax
        jz      3f
        ret
3:      movl    %edi, %r8d              /* the system calls below keep %r8 and %r9 */
        leaq    init_await(%rip), %r9
        andq    $-4096, %r9
        movq    $__executable_start, %rdi
        andq    $-4096, %rdi
        movq    %r9, %rsi
        subq    %rdi, %rsi
        jz      4f
        movl    $11, %eax
        syscall
4:      leaq    4096(%r9), %rdi
        movq    %rsp, %rsi
        subq    $64, %rsi
        andq    $-4096, %rsi
        subq    %rdi, %rsi
        movl    $11, %eax
        syscall
        pushq   $0                      /* struct pollfd: fd, events, revents */
        movl    %r8d, (%rsp)
        movw    $2, 4(%rsp)             /* POLLPRI */
        movq    %rsp, %rdi
        movl    $1, %esi
        movq    $-1, %rdx
        movl    $7, %eax
        syscall
        xorl    %edi, %edi
        cmpq    $1, %rax
        jne     1f
        testw   $2, 6(%rsp)
        jnz     2f
1:      movl    $1, %edi
2:      movl    $231, %eax
        syscall
        hlt
        .size init_await, . - init_await

        .globl init_proc_open
        .type init_proc_open, @function
init_proc_open:
        movl    $0x80000, %esi          /* O_RDONLY | O_CLOEXEC */
        movq    %rdi, %rax
        leaq    init_proc(%rip), %rdi
        testq   %rax, %rax
        jz      3f
        leaq    init_proc_path+26(%rip), %rdi   /* where "/stat" is; the number goes before it */
        movl    $10, %ecx
1:      xorl    %edx, %edx
        divq    %rcx
        addb    $48, %dl
        decq    %rdi
        movb    %dl, (%rdi)
        testq   %rax, %rax
        jnz     1b
        leaq    init_proc+5(%rip), %rdx         /* and "/proc/" before that, from its end */
        movb    $47, -1(%rdi)
        decq    %rdi
        movl    $5, %ecx
2:      decq    %rdx
        movb    (%rdx), %al
        decq    %rdi
        movb    %al, (%rdi)
        decl    %ecx
        jnz     2b
3:      xorl    %edx, %edx
        movl    $2, %eax
        syscall
        ret
        .size init_proc_open, . - init_proc_open

        .globl init_proc_list
        .type init_proc_list, @function
init_proc_list:
        leaq    init_list(%rip), %rsi
        movl    $4096, %edx
        movl    $217, %eax
        syscall
        ret
        .size init_proc_list, . - init_proc_list

        .globl init_proc_list_byte
        .type init_proc_list_byte, @function
init_proc_list_byte:
        leaq    init_list(%rip), %rax
        movzbl  (%rax,%rdi), %eax
        ret
        .size init_proc_list_byte, . - init_proc_list_byte

        .globl init_proc_text
        .type init_proc_text, @function
init_proc_text:
        leaq    init_text(%rip), %rsi
        movl    $512, %edx
        xorl    %eax, %eax
        syscall
        ret
        .size init_proc_text, . - init_proc_text

        .globl init_proc_text_byte
        .type init_proc_text_byte, @function
init_proc_text_byte:
        leaq    init_text(%rip), %rax
        movzbl  (%rax,%rdi), %eax
        ret
        .size init_proc_text_byte, . - init_proc_text_byte

        .globl init_proc_close
        .type init_proc_close, @function
init_proc_close:
        movl    $3, %eax
        syscall
        ret
        .size init_proc_close, . - init_proc_close

        .globl init_look
        .type init_look, @function
init_look:
        leaq    init_active_text(%rip), %rsi
        movl    $16, %edx
        xorl    %r10d, %r10d            /* from the start */
        movl    $17, %eax
        syscall
        ret
        .size init_look, . - init_look

        .globl init_look_byte
        .type init_look_byte, @function
init_look_byte:
        leaq    init_active_text(%rip), %rax
        movzbl  (%rax,%rdi), %eax
        ret
        .size init_look_byte, . - init_look_byte

        .globl init_tty_byte
        .type init_tty_byte, @function
init_tty_byte:
        leaq    init_tty(%rip), %rax
        movb    %sil, (%rax,%rdi)
        ret
        .size init_tty_byte, . - init_tty_byte

        .globl init_take
        .type init_take, @function
init_take:
        leaq    init_tty(%rip), %rdi
        movl    $2, %esi                /* O_RDWR: of a session's leader, its terminal too */
        xorl    %edx, %edx
        movl    $2, %eax
        syscall
        testq   %rax, %rax
        js      3f
        movq    %rax, %r8               /* the system calls below keep %r8 */
        xorl    %esi, %esi
1:      movq    %r8, %rdi
        movl    $33, %eax
        syscall
        testq   %rax, %rax
        js      3f
        incl    %esi
        cmpl    $3, %esi
        jne     1b
        cmpq    $2, %r8
        jbe     2f
        movq    %r8, %rdi
        movl    $3, %eax
        syscall
2:      xorl    %eax, %eax
3:      ret
        .size init_take, . - init_take

        .globl init_uname
        .type init_uname, @function
init_uname:
        leaq    init_uts(%rip), %rdi
        movl    $63, %eax
        syscall
        ret
        .size init_uname, . - init_uname

        .globl init_uname_byte
        .type init_uname_byte, @function
init_uname_byte:
        leaq    init_uts(%rip), %rax
        movzbl  130(%rax,%rdi), %eax
        ret
        .size init_uname_byte, . - init_uname_byte

        .section .rodata
init_tmpfs:
        .asciz  "tmpfs"
init_run:
        .asciz  "/run"
init_proc:
        .asciz  "/proc"
init_shown:
        .asciz  "/sys/class/tty/tty0/active"
init_mode:
        .asciz  "mode=755"

        .data
init_proc_path:
        .zero   26                      /* "/proc/" and up to 20 digits */
        .asciz  "/stat"

        .bss
        .balign 8
init_list:
        .zero   4096
init_text:
        .zero   512
        .balign 16
init_tc:
        .zero   64
init_st:
        .zero   8
init_active_text:
        .zero   16
init_tty:
        .zero   32
init_uts:
        .zero   390

        .section .note.GNU-stack,"",@progbits
