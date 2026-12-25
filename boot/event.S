/* event.S — storage for kernel/event's counts (px24): no
   routines, only the .bss kernel/event keeps its state in.

   Listed under `asm` in kernel/wolf.pkg like every file here. Module
   state holds scalars only ([mem.static.3]), so the state is words
   here, named by kernel/event with `extern "c" let` and read and
   written volatile:

     pax_event_state  32 eight-byte words: kernel/event's counts (what
                      is live, what was made and freed, waits, calls
                      run again, refusals)
     An eventfd's counter is in its open file's record (kernel/ofile),
     an epoll object a frame of its own (kernel/event).

   No Linux source; no other kernel's source. */

        .section .bss
        .p2align 6
        .globl pax_event_state
pax_event_state:
        .zero 32 * 8

        .section .note.GNU-stack, "", @progbits
