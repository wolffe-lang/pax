/* fpu.S — the x87/SSE/AVX state's control and its save and restore
   (px10), for kernel/fpu.

   Listed under `asm` in kernel/wolf.pkg, so these routines are on
   wolf's roster ([abi.asm.roster]) and reached through bodyless `extern
   "c" fn` declarations (x86-64 SysV: arguments in %rdi, %rsi, %rdx; the
   result in %rax). wolf has no inline assembly (wolf-lang#526), and
   none of these instructions has another spelling. The kernel itself
   is built with no SSE ([abi.target.none.codegen]; tools/build-kernel
   asserts no xmm/ymm register is named), and nothing here names one:
   the registers are only ever moved whole, by XSAVE/XRSTOR or
   FXSAVE/FXRSTOR, so at a switch they still hold the outgoing thread's
   state.

     pax_set_cr0(v)               MOV to CR0 (EM clear, MP set, TS clear)
     pax_cpuid(leaf, sub, reg) -> u64
                                  CPUID with EAX = leaf, ECX = sub;
                                  returns EAX, EBX, ECX or EDX for reg 0,
                                  1, 2 or 3
     pax_xgetbv0() -> u64         XGETBV with ECX = 0: XCR0
     pax_xsetbv0(v)               XSETBV with ECX = 0 (EDX:EAX = v)
     pax_fpu_save(area, mode)     mode 1: XSAVE64 of every component XCR0
                                  enables (EDX:EAX all ones), area
                                  64-byte aligned; mode 2: FXSAVE64,
                                  area 16-byte aligned; mode 0: nothing
     pax_fpu_restore(area, mode)  XRSTOR64 or FXRSTOR64 likewise
     pax_rdtsc() -> u64           RDTSC: EDX:EAX
     pax_rdrand_step() -> u64     dw02: one RDRAND, its value into
                                  pax_rand's word 0 and 1 returned when
                                  CF said the value is one, else 0 (the
                                  carry flag alone says so: a zero
                                  register is no sign); kernel/random
                                  decides the tries, and asks only when
                                  CPUID.1:ECX bit 30 says the instruction
                                  exists

   Written from: the Intel SDM vol. 1 §10.5 (FXSAVE's area), ch. 13
   (XSAVE: §13.2 enumeration by CPUID leaf 0DH, §13.3 enabling with
   CR4.OSXSAVE and XCR0, §13.4 the area and its header, §13.7–13.8
   XSAVE and XRSTOR's standard form, the init state), §7.3.17 (RDRAND);
   vol. 2 (CPUID, XGETBV, XSETBV, XSAVE, XRSTOR, FXSAVE, FXRSTOR, RDTSC,
   RDRAND, MOV to CR0); vol. 3A §2.5 (CR0.MP, EM, TS; CR4.OSFXSR,
   OSXMMEXCPT, OSXSAVE), §2.6 (XCR0); the AMD64 APM vol. 2 §11.5 (saving
   media and x87 state). No Linux source; no other kernel's source. */

        .text
        .globl pax_set_cr0
        .type pax_set_cr0, @function
pax_set_cr0:
        movq    %rdi, %cr0
        ret
        .size pax_set_cr0, . - pax_set_cr0

        .globl pax_cpuid
        .type pax_cpuid, @function
pax_cpuid:
        pushq   %rbx                    /* callee-saved; CPUID writes it */
        movq    %rdx, %r8               /* reg */
        movl    %edi, %eax
        movl    %esi, %ecx
        cpuid
        cmpq    $1, %r8
        je      1f
        cmpq    $2, %r8
        je      2f
        cmpq    $3, %r8
        je      3f
        movl    %eax, %eax              /* reg 0: EAX, zero-extended */
        popq    %rbx
        ret
1:      movl    %ebx, %eax
        popq    %rbx
        ret
2:      movl    %ecx, %eax
        popq    %rbx
        ret
3:      movl    %edx, %eax
        popq    %rbx
        ret
        .size pax_cpuid, . - pax_cpuid

        .globl pax_xgetbv0
        .type pax_xgetbv0, @function
pax_xgetbv0:
        xorl    %ecx, %ecx
        xgetbv
        shlq    $32, %rdx
        movl    %eax, %eax
        orq     %rdx, %rax
        ret
        .size pax_xgetbv0, . - pax_xgetbv0

        .globl pax_xsetbv0
        .type pax_xsetbv0, @function
pax_xsetbv0:
        movl    %edi, %eax
        movq    %rdi, %rdx
        shrq    $32, %rdx
        xorl    %ecx, %ecx
        xsetbv
        ret
        .size pax_xsetbv0, . - pax_xsetbv0

        .globl pax_fpu_save
        .type pax_fpu_save, @function
pax_fpu_save:
        cmpq    $1, %rsi
        je      1f
        cmpq    $2, %rsi
        je      2f
        ret
1:      movl    $-1, %eax
        movl    $-1, %edx
        xsave64 (%rdi)
        ret
2:      fxsave64 (%rdi)
        ret
        .size pax_fpu_save, . - pax_fpu_save

        .globl pax_fpu_restore
        .type pax_fpu_restore, @function
pax_fpu_restore:
        cmpq    $1, %rsi
        je      1f
        cmpq    $2, %rsi
        je      2f
        ret
1:      movl    $-1, %eax
        movl    $-1, %edx
        xrstor64 (%rdi)
        ret
2:      fxrstor64 (%rdi)
        ret
        .size pax_fpu_restore, . - pax_fpu_restore

        .globl pax_rdtsc
        .type pax_rdtsc, @function
pax_rdtsc:
        rdtsc
        shlq    $32, %rdx
        movl    %eax, %eax
        orq     %rdx, %rax
        ret
        .size pax_rdtsc, . - pax_rdtsc

        /* Intel SDM vol. 2, RDTSC and LFENCE: earlier loads complete
           before sampling and no later instruction can start until the
           sample completes. The permit's locked open already orders its
           older stores. A call also acts as a compiler memory barrier. */
        .globl pax_clock_stamp
        .type pax_clock_stamp, @function
pax_clock_stamp:
        lfence
        rdtsc
        lfence
        shlq    $32, %rdx
        movl    %eax, %eax
        orq     %rdx, %rax
        ret
        .size pax_clock_stamp, . - pax_clock_stamp

        .globl pax_rdrand_step
        .type pax_rdrand_step, @function
pax_rdrand_step:
        rdrand  %rax
        movq    %rax, pax_rand(%rip)    /* MOV leaves CF as RDRAND set it */
        jc      1f
        xorl    %eax, %eax
        ret
1:      movl    $1, %eax
        ret
        .size pax_rdrand_step, . - pax_rdrand_step

/* kernel/fpu's words, read and written volatile (#598's rule: state a
   switch reads lives in storage words): 0 the mode (0 off, 1 XSAVE, 2
   FXSAVE), 1 the area's size, 2 XCR0, 3 the template's address, 4
   MXCSR's writable bits (px26: for a state a signal frame hands back),
   8–1031 each thread slot's area (an HHDM address of a frame of its own,
   0 while the slot has none: px126 takes it with the slot's kernel stack
   and gives it back with it; 64 slots at words 8–71, every one taken at
   start, before px126; sixteen slots at words 4–19 before px24). */
        .section .bss
        .p2align 6
        .globl pax_fpu_state
pax_fpu_state:
        .zero 1032 * 8

/* dw02: kernel/random's words, read and written volatile: 0 the last
   RDRAND's value (pax_rdrand_step), 1-15 kernel/random's state and
   counts. */
        .p2align 3
        .globl pax_rand
pax_rand:
        .zero 16 * 8

        .section .note.GNU-stack, "", @progbits
