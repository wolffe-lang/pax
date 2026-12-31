/* sched.S — the scheduler's assembly (px07): the voluntary switch, a
   new thread's first instruction, the idle loop, the interrupt-flag
   routines the spinlock needs, and the thread table's storage.

   Listed under `asm` in kernel/wolf.pkg, so every routine whose `.globl`
   is written out is on wolf's roster ([abi.asm.roster]) and reached
   through a bodyless `extern "c" fn` (x86-64 SysV: arguments in %rdi,
   %rsi; the result in %rax). kernel/sched and kernel/sync name the
   storage with `extern "c" let`: module state holds scalars only
   ([mem.static.3]).

   A context switch is boot/isr.S's common path returning a different
   frame: `pax_interrupt` returns the address of the frame to resume, the
   common path moves it into %rsp, pops the fifteen registers, drops the
   vector and the error code and `iretq`s. A frame is saved where the
   CPU built it, on the interrupted thread's own stack: a kernel thread
   runs at CPL 0, an interrupt there changes no privilege, so the CPU
   neither switches stacks nor consults the TSS's RSP0, and in 64-bit
   mode it aligns %rsp to 16 and pushes SS, RSP, RFLAGS, CS and RIP
   unconditionally (Intel SDM vol. 3A §6.14.2; AMD64 APM vol. 2
   §8.9.3). `iretq` in 64-bit mode pops all five again whatever the
   privilege (SDM vol. 3A §6.14.3; vol. 2 IRET), so resuming any saved
   frame restores that thread's RSP with its RIP.

   pax_switch()          the VOLUNTARY switch (yield, sleep, exit,
                         wait_all): builds, in the caller's context, the
                         frame the CPU would have built for an interrupt
                         at the caller's return address — SS 0x10, the
                         RSP the caller has after the return, RFLAGS as
                         it was (then CLI), CS 0x08, RIP = the return
                         address, error 0, vector 0x81 (PAX_SWITCH: no
                         gate routes it, the CPU never raises it) — and
                         jumps into pax_isr_common, which saves the
                         registers and calls pax_interrupt like any
                         vector. Resumed, the caller returns from this
                         call with its RSP, its callee-saved registers
                         and its IF as they were; the C convention lets
                         the call clobber the rest. On entry %rsp is 8
                         mod 16 (the call pushed the return address);
                         after the pop it is 0 mod 16, and 7 + 15 pushed
                         words (176 bytes) leave the frame 16-aligned, as
                         the CPU's is.
   pax_thread_entry      a new thread's first instruction (kernel/sched
                         writes it as the first frame's RIP, with %r12 =
                         the body's address and %r13 its argument):
                         calls the body with the argument in %rdi, then
                         pax_thread_exit (kernel/sched; it never
                         returns). %rsp is the stack's 16-aligned top, so
                         the body is entered with %rsp 8 mod 16, as after
                         any call.
   pax_idle              the idle thread: HLT forever. Its frame's
                         RFLAGS has IF set, so each HLT ends at the next
                         interrupt (SDM vol. 2 HLT).
   pax_pause()           PAUSE (SDM vol. 2): a spin-wait hint; also an
                         opaque call, so a polling loop rereads memory.
   pax_irq_save()        RFLAGS (the caller's IF in bit 9), then CLI;
                         px131: with kernel/latency on and IF set before,
                         an interrupts-off interval opens (boot/isr.S's
                         pax_lat_open), tagged 0x200 with the running
                         thread's slot.
   pax_irq_restore(fl)   px131: with kernel/latency on and bit 9 set, the
                         interval closes first (pax_lat_close). Then
                         STI if bit 9 of fl is set (then NOP, STI's
                         one-instruction shadow, then PAUSE); otherwise
                         nothing. The PAUSE is for QEMU 8.2's TCG (pax
                         CI's): measured in CI run 37522542792, a tick
                         that went pending while IF was clear was never
                         taken in S4's locked loop, where IF is set only
                         for the few instructions between this STI and
                         the next CLI — the run hung after S3 on both
                         tiers and firmwares, while QEMU 11.1's TCG
                         (kasumi) and KVM (hasu) took every tick. That
                         emulator recognizes the pending request only when
                         it next returns to its main loop with IF set,
                         and PAUSE is an instruction it executes by
                         returning there; the NOP first lets the shadow
                         end. On hardware the pending interrupt is taken
                         right after the shadow (SDM vol. 3A §6.8.3 and
                         vol. 2 STI) and PAUSE is a hint, so neither
                         changes what the kernel does.

   Storage (.bss, zero until kernel/sched writes it):
     pax_threads       1024 thread slots (64 before px126, 16 before px24), 512 bytes each (kernel/sched's
                       #[repr(c)] Thread, 512 bytes since px102's six tracing words;
                       464 bytes of it since px88's
                       five usage words, 424 since px62's
                       FIFO word, 416 since px56's
                       two name words, 400 since px48's eight
                       job-control words, 336 before; 72 before
                       px09's cr3 and prog, 88 before px10's entry, usp,
                       name and name_len, 120 before px12's fs; 128-byte
                       slots before px14's pid, ppid, status, owns,
                       vparent, zombie and sigmask; 256-byte slots
                       before px26's fifteen words for threads, futexes
                       and signals)
     (pax_procs, px12 to px126: a 49152-byte process area per slot, here.
                       px126 moved the areas out of .bss: kernel/sched
                       maps a slot's area from 12 frames while the slot
                       leads a process, in PML4 slot 416 beside the
                       stacks, and gives them back with the slot; 3 MiB
                       of .bss at 64 slots, 48 MiB it would have been at
                       1024)
     pax_slot_words    px126: two words a slot, kernel/sched's own: 1
                       while the slot has a process area mapped; the mark
                       an ending process puts on each child whose group
                       it may orphan (a 64-bit mask before, wrong past
                       slot 63); px159: three a slot, the third the key
                       buckets its system call looked at, which a wake
                       of one object reads while it waits; px166: four,
                       the fourth the processor running it (its index
                       plus one; 0 while it runs nowhere); pax#852:
                       eight, a 64-byte line a slot, the fifth to seventh
                       the tick its latest wait began, the cycles it had
                       run then and those it ran between that wait and
                       the one before (kernel/sched's `note_wait`, read
                       by `interactive`), the eighth spare
     pax_old_spaces    px166: 64 words, the spaces execs left while
                       another processor's CR3 still held them (kernel/
                       sched's `leave_space`), freed by `reap`; at most
                       one held per other processor, so never full
     pax_pid_hint     px126: 4096 words, `pid mod 4096` to the slot
                       that last took that pid or tid, plus one: a hint
                       kernel/sched checks, walking the slots only when
                       it misses
     pax_siginfo       per slot, two sets of 64 words (px26): where each
                       signal pending for the thread, and for the
                       process it leads, came from (kernel/sched's
                       `sig_info`), for the siginfo a handler is given
     pax_sched_locks   eight 8-byte lock words (kernel/sync; word 0 is
                       the console's); px166 (stage 3a, unit 2): then the
                       shootdown's (word 8) and frames' (word 16), each
                       alone in its 64-byte line: 192 bytes
     pax_klock         px166: the kernel lock's two words (kernel/klock):
                       its owner, a processor's index plus one, and its
                       depth; alone in its 64-byte line. pax#851: then the
                       holder's ticket in that line, and the ticket
                       dispenser and the turn in a second line of their
                       own (the waiters spin on the turn, not on the line
                       the holder writes its depth to): 128 bytes
     pax_sched_state   thirty-two 8-byte words (sixteen before px48's
                       console session words): the scheduler's scalars
                       (the run queue's ends, …; px161: the running
                       thread's slot is each CPU's record's, kernel/percpu),
                       kept here and read volatile rather than in module
                       `var`s, which wolf 0.2.24 forwards across a call
                       that writes them (wolf-lang#598)

   Written from: the Intel SDM vol. 3A §6.8.1 (masking maskable
   interrupts: IF, CLI, STI), §6.12.1 (exception and interrupt handler
   procedures, the stack on a call through an interrupt gate), §6.14.2
   (the 64-bit mode stack frame), §6.14.3 (IRET in IA-32e mode); vol. 2
   (PUSHF, POPF, CLI, STI and its one-instruction shadow, HLT, PAUSE,
   IRET); the AMD64 APM vol. 2 §8.9.3 (interrupt stack frame in long
   mode) and §8.9.5 (IRET in long mode); the x86-64 psABI (alignment,
   the callee-saved registers). No Linux source; no other kernel's
   source. */

/* px161: the GS-relative load in pax_irq_save is written as its bytes:
   clef, the assembler in wolf (tests/kernel-as's K5, which holds every
   object to GNU as's), has no %gs: memory operand yet. The bytes are what
   GNU as and clang emit for the instruction in the comment (Intel SDM vol.
   2: MOV with the GS prefix 65 and an absolute disp32, ModRM rm 100 and SIB
   25). */

        .text
        .globl pax_switch
        .type pax_switch, @function
pax_switch:
        popq    %rcx                    /* the return address: RIP */
        movq    %rsp, %rax              /* the caller's RSP after the return */
        pushq   $0x10                   /* SS */
        pushq   %rax                    /* RSP */
        pushfq                          /* RFLAGS, the caller's IF */
        cli
        pushq   $0x08                   /* CS */
        pushq   %rcx                    /* RIP */
        pushq   $0                      /* error */
        pushq   $0x81                   /* vector: PAX_SWITCH */
        jmp     pax_isr_common
        .size pax_switch, . - pax_switch

        .globl pax_thread_entry
        .type pax_thread_entry, @function
pax_thread_entry:
        movq    %r13, %rdi              /* the argument */
        callq   *%r12                   /* the body */
        callq   pax_thread_exit         /* never returns */
        ud2
        .size pax_thread_entry, . - pax_thread_entry

        .globl pax_idle
        .type pax_idle, @function
pax_idle:
        hlt
        jmp     pax_idle
        .size pax_idle, . - pax_idle

        .globl pax_pause
        .type pax_pause, @function
pax_pause:
        pause
        ret
        .size pax_pause, . - pax_pause

        .globl pax_irq_save
        .type pax_irq_save, @function
pax_irq_save:
        pushfq
        popq    %rax
        cli
        testl   $0x200, %eax            /* px131: IF was set: an interval opens */
        jz      1f
        testq   $1, pax_lat(%rip)
        jz      1f
        pushq   %rax
        movq    8(%rsp), %rdi           /* where: our caller */
        movq    $0x200, %rsi            /* tag: an irq_save */
        .byte   0x65, 0x48, 0x8b, 0x14, 0x25, 0x20, 0x00, 0x00, 0x00 /* movq    %gs:32, %rdx: the running thread's slot (px161: its CPU's record's) */
        call    pax_lat_open
        popq    %rax
1:      ret
        .size pax_irq_save, . - pax_irq_save

        .globl pax_irq_restore
        .type pax_irq_restore, @function
pax_irq_restore:
        testl   $0x200, %edi
        jz      1f
        testq   $1, pax_lat(%rip)       /* px131: IF set again closes it */
        jz      2f
        pushq   %rbx                    /* %rsp 16-aligned for the call */
        movq    pax_lat+248(%rip), %rax /* kernel/latency's close (word 31) */
        callq   *%rax
        popq    %rbx
2:      sti
        nop                             /* STI's shadow */
        pause                           /* QEMU 8.2 TCG: see above */
1:      ret
        .size pax_irq_restore, . - pax_irq_restore

        .section .bss
        .p2align 6
        .globl pax_threads
pax_threads:
        .zero 1024 * 512
        .globl pax_threads_end
pax_threads_end:
        .p2align 6
        .globl pax_slot_words
pax_slot_words:
        .zero 1024 * 8 * 8
        .p2align 6
        .globl pax_old_spaces
pax_old_spaces:
        .zero 64 * 8
        /* How many threads wait on private futexes, by a hash of address
           space and address (kernel/sched's `fcount_*`): 512 KiB. */
        .p2align 6
        .globl pax_futex_counts
pax_futex_counts:
        .zero 65536 * 8
        .p2align 6
        .globl pax_pid_hint
pax_pid_hint:
        .zero 4096 * 8
        .p2align 6
        .globl pax_siginfo
pax_siginfo:
        .zero 1024 * 2 * 64 * 8
        .p2align 6
        .globl pax_sched_locks
pax_sched_locks:
        .zero 192
        .p2align 6
        .globl pax_klock
pax_klock:
        .zero 128
        .p2align 6
        .globl pax_sched_state
pax_sched_state:
        .zero 256
        /* kernel/times: where each processor's time went, a 64-byte line
           for each of 64 processors, and the load's words. */
        .p2align 6
        .globl pax_cpu_times
pax_cpu_times:
        .zero 64 * 64
        .globl pax_load
pax_load:
        .zero 128
        /* Urgent and queued flags: two bitmaps covering all 1024 slots. */
        .p2align 6
        .globl pax_sched_bits
pax_sched_bits:
        .zero 2 * 16 * 8
        /* px102: per-thread virtual DR0-DR7, 8 words in each of 1024 slots (64 before px126). */
        .p2align 6
        .globl pax_debugregs
pax_debugregs:
        .zero 1024 * 64
        /* px102: options/events/restart state, independent of Thread's stride. */
        .p2align 6
        .globl pax_trace_state
pax_trace_state:
        .zero 1024 * 256
        .globl pax_trace_state_end
pax_trace_state_end:

        /* One bounded delayed-free batch page for each supported processor. */
        .p2align 12
        .globl pax_tlb_batches
pax_tlb_batches:
        .zero 4096 * 64

        /* One stable unpublished exec context per supported processor. */
        .p2align 12
        .globl pax_exec_builds
pax_exec_builds:
        .zero 4096 * 64

        /* pax#718: each processor's argument frame vector beside its context
           (kernel/execctx's ARG_SLOTS frame addresses: an exec's strings take
           only the frames their bytes need, up to the limit at the stack). */
        .p2align 12
        .globl pax_exec_args
pax_exec_args:
        .zero 4096 * 64

        /* Birth tick of each non-leader task. Unlike the process's start
           this belongs to a slot, not the group's shared process area. */
        .globl pax_task_birth
pax_task_birth:
        .zero 1024 * 8

        /* The return's words, one a slot (kernel/sched's `ret_mark`): bit 0
           set when the slot's thread may have work for the return's walk
           (kernel/signal's `on_return`), bit 1 when the process it leads may;
           a return to ring 3 skips the walk while both read clear. */
        .p2align 6
        .globl pax_ret_words
pax_ret_words:
        .zero 1024 * 8

        /* Each processor's count of its returns to ring 3 that skipped the
           walk and of those that ran it (kernel/sched's `ret_fast`,
           /proc/pax-held), a 64-byte line a processor, written by that
           processor alone. */
        .p2align 6
        .globl pax_ret_ways
pax_ret_ways:
        .zero 64 * 64

        /* share's masks (kernel/smp's `note_idle` and `note_poked`): word 0
           bit i, processor i's CURRENT is an idle context; word 1 bit i, a
           RESCHED is in flight to it (its POKED). */
        .p2align 6
        .globl pax_cpu_masks
pax_cpu_masks:
        .zero 2 * 8

        .section .note.GNU-stack, "", @progbits
