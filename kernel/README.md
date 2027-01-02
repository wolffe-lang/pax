# kernel/

PAX runs its threads on one logical processor, the boot processor. At boot it
counts the enabled processors in the ACPI MADT and reports how many are
available and that one is active. Since SMP stage 1 (px161) it also starts
every application processor the bootloader lists (Limine's MP feature): each
gets its own record (`percpu/`, GS's base in ring 0), GDT, TSS and five
guarded stacks, takes the boot processor's control registers and SYSCALL MSRs,
arms its own local APIC timer from the boot processor's calibration and halts
between its ticks (`smp/`). It runs no thread: the scheduler's tick and switch
stop any processor but CPU 0 that reaches them. The kernel's first step
takes the processors out of the bootloader's parked loop, which spins, and
halts them until the boot processor's control state is final. `nosmp` runs
none and sends each INIT: it waits for a startup IPI, as before any was
started.
`/proc/pax-cpus` reports the firmware's counts (online-capable-only and
disabled entries separate; missing or unusable firmware data means `available
unknown`, not an invented count), then `started`, `idle` and one line a
processor. The parser, the boot and proc agreement, and every processor's
state as QEMU's register dump shows it are tested by `tests/mpx6-cpus`.

Every change of ring swaps GS (SWAPGS: `boot/isr.S`'s GS step, `boot/user.S`'s
SYSCALL entry and the way into ring 3), so ring 0 finds its processor's record
at `%gs:0` and ring 3 keeps a GS base of its own (0). An exception reads
IA32_GS_BASE to tell a window (an NMI or #DB between a SWAPGS and the ring
change) from ring 0's ordinary state; an interrupt reads its frame's CS. The
running thread's slot and SYSCALL's stack words are each processor's record's.


The wolf kernel: first light (px01, M-PX1), physical frames (px02), paging (px03), interrupts (kw10), preemptive kernel threads (px07), the heap (px06) and user mode (px09, below), on the wolf 0.2.35 release archive (px05 moved pax to the archive at 0.2.23; px07 to 0.2.24 for kw11's atomics; px10 to 0.2.25; px16 to 0.2.26; px21a to 0.2.27 for the ambient pair; px36 to 0.2.28; px51 to 0.2.32; px53 to 0.2.33 and px57 to 0.2.34, each with no source change and no section's size moved: notes/px53-the-pins-0233.md §J, notes/px57-the-pins-0234.md §J; px65 to 0.2.35, no source change, every kernel's `.text` 80 bytes longer and no other section moved, all of it the freestanding runtime's new `__wolf_rt_list_reserve`: notes/px65-the-pins-0235.md). `kmain.lu` brings up COM1,
reads what Limine handed it and prints one line each — the banner, the
UART, the bootloader and base revision, the firmware, a memory-map
summary, the HHDM offset, the frame allocator's totals — switches to its own
paging structures (one `paging:` line), then prints `halt` and halts. `kmain_panic.lu` is a
second kernel whose overflow reaches the trap hook, which prints
`PANIC <kind> <file>:<line>` and halts. `kmain_frames.lu` exercises the
frame allocator; `kmain_double_free.lu` and `kmain_free_unusable.lu`
end in its named panics (`tests/mpx2-frames`); since px03 `kmain_frames`
runs its exercise on PAX's paging structures. `kmain_paging.lu` switches
and makes a map/unmap round trip; `kmain_text_write.lu` writes to its
own text after the switch, which must fault and, since kw10, panics
`page fault` with CR2 (`tests/mpx2-interrupts` I1). Since kw10 every
kernel loads its own GDT, TSS and IDT first (`interrupts.start()`), so
any exception panics by name; `kmain_int3.lu` takes a breakpoint and
goes on, `kmain_ud2.lu` panics `invalid opcode`, `kmain_double_fault.lu`
double-faults onto IST1, and `kmain_timer.lu` counts 20 ticks (the PIT's
until px76, the local APIC timer's since) (`tests/mpx2-interrupts`). Since px07 `kmain_sched.lu` starts the
scheduler and runs rounds of threads (three that only spin and are
switched by the timer alone, three sleepers, two counting under the
spinlock and two without it), and `kmain_sched_overflow.lu` runs a
thread off its stack into its guard (`tests/mpx2-sched`). Since px08
`kmain_tour.lu` and `kmain_tour_text.lu` are a tour of the kernel: px01-px07's
stages in one boot (not the heap or user mode), each under a heading with a pause
between them so it can be read (`kernel/pax_tour`), ending in a stack overflow or a write to
text (`tests/tour`, `tools/tour`).

| module | what |
|---|---|
| `serial/` | the 16550 driver on COM1: `init` (no interrupts, 115200 8N1, FIFOs; scratch and loopback checks), `put` (LSR-polled); px13: `receive_on` (a one-byte receive trigger, IER's received-data interrupt), `ready`, `receive` |
| `log/` | a line writer over `serial`: `put`, `line`, `end` (CR LF), `put_byte`, `dec`, `hex`, all without allocation |
| `boot_info/` | Limine's responses (bootloader name and version, firmware type, memory map, HHDM, the image's physical base) read in wolf with `read_volatile` through `N as *T`; each request named with `extern "c" let` (kw10; `boot/limine.S` supplied the addresses before) |
| `frames/` | the physical page-frame allocator (px02): two bitmaps (free, ever-usable) over the memory map, its state in frames it takes for itself above 1 MiB, reached through the HHDM; `init`/`start`, `alloc` (row `out_of_memory`), `free` (named panics), the totals |
| `paging/` | x86-64 four-level paging (px03): `build` (a zeroed PML4; the image W^X per section from `boot/kernel.ld`'s bounds; the HHDM over usable, bootloader-reclaimable, ACPI and reserved-mapped memory, 2 MiB pages where they fit, without the image or the framebuffer), `switch_to` (EFER.NXE, CR0.WP and CR4.PGE checked, the stack mapped, MOV to CR3), `start` (both), `map`/`map_large`/`unmap` (INVLPG on the live structures)/`translate` (rows: `out_of_memory`, `misaligned`, `not_canonical`, `already_mapped`, `large_page`, `not_mapped`), `report`; each user space's present leaves counted where they are made and taken away, the count kept in an entry of the space's own PML4 that is never present, so `user_pages` (the resident set: the peak before a lowering call, getrusage, /proc status and stat) reads one word; a test build given `pax.rsscheck` walks the space at every read and free and stops on a difference (MEM-RSS-CHECK) |
| `gdt/` | the kernel's GDT (null, kernel code 0x08 and data 0x10, user data 0x18 and code 0x20, the TSS at 0x28) and the 64-bit TSS with IST1 (a 16 KiB .bss stack), built in wolf in storage `boot/isr.S` reserves, loaded (LGDT, the segment reloads, LTR) (kw10) |
| `idt/` | 256 gates: 0-31 and 32-47 interrupt gates through `boot/isr.S`'s trampolines, #DF on IST1, the rest not present; LIDT (kw10) |
| `interrupts/` | `pax_interrupt`, the `export fn` every trampoline calls with its frame (`[abi.interrupt]`): a breakpoint prints and returns, vector 32 ticks the timer, a spurious 8259 request returns, every other vector panics `PANIC <name> vector <v> error … rip … rsp … frame …[ cr2 …[ (heap)]]` (` (heap)` for an address in the heap's slot, px06); `start`/`report` for the tables (kw10) |
| `apic/` | the local APIC's page mapped uncached at PML4 slot 352 (`0xffffb00000000000`) and LINT0 set to ExtINT, unmasked: Limine leaves it masked, and an 8259 request would never arrive (kw10) |
| `timer/` | the 8259s remapped to 32/40 and masked; the PIT's channel 0 at divisor 11932 (99.998 Hz) with line 0 alone unmasked; `tick` (EOI), `ticks`, `wait` (STI; HLT; CLI), `spurious`, `stop` (kw10; the PIT argued against the local APIC timer in the module's header); `after_ns`, a relative wait's tick, counts the nanoseconds into the current tick from the TSC (read by `tick` before its clock reading, at the rate kernel/sched fixes, made long by into/4096 and 2 us) when CPUID says the TSC is invariant, else from the clock; a wait may end a tick late, never early (TSC-AFTER) |
| `heap/` | the kernel heap and wolf's allocator hook (px06): `wolf_alloc`/`wolf_free` as `export fn`s over `alloc`/`free`; PML4 slot 384 (`0xffffc00000000000`): a state page and 64-byte page descriptors, then the heap's pages from `0xffffc04000000000`, each a `frames.alloc()` frame mapped RW+NX by `paging.map` as the heap grows, never unmapped; address-ordered first-fit page runs with boundary tags for sizes above 2048, eight power-of-two size classes (16-2048) in their own zone (`0xffffc05000000000`) with a per-page allocated map; limit 32768 pages (128 MiB); named panics (`PANIC heap: double free …`, `free outside the heap`, `free with the wrong size`, `out of memory`, …); `report`, `pages`, `live_blocks`, `frames_taken`, …; `alloc`/`free` under `sync.heap()` (px07's threads are preempted); `ambient`/`set_ambient`, the runtime's ambient-region slot, which `sched` saves and restores per thread at every switch (px21a): a `region` may stay open across a yield, a preemption or a wait |
| `panic/` | `wolf_trap`, the freestanding trap hook, in wolf; `fail(what, v)`, a fault the kernel detects, by name; `halt` |
| `sync/` | the spinlock (px07): a lock is an 8-byte word's address; `acquire` saves RFLAGS and clears IF, then test-and-test-and-set (`atomic_load` relaxed, `atomic_cas` acquire/relaxed, kw11), `release` is a release store and IF as saved; `irq_save`/`irq_restore`/`enable`, `relax` (PAUSE), `console()` (the lock threads write whole lines under) |
| `sched/` | (px88: usage — each thread's and process's TSC cycles run, the part in system calls (kernel/user brackets each call: `syscall_begins`, `syscall_ends`), voluntary and involuntary switches, counted in `run_next`'s `account`; the process's peak of mapped pages (`note_rss`, before every lowering); a reaped child's sums folded into its waiter's children's at `zombie`, a fork's child at zero; `usage`, `child_usage`, `cycles_ns` against kernel/clock; a parent ignoring SIGCHLD, or with SA_NOCLDWAIT, keeps no zombie) (px26: a process is a group of slots sharing a leader's area and address space — `clone_thread`, `end_thread`, `end_with` for the whole group, a leader held while its threads live, `exec_alone`; futex waiters (`futex_wait`, `futex_wake`); the pending signal sets, the thread that takes a process's signal, and `poke`, which readies a waiting thread a signal will reach) kernel threads on one CPU (px07): 16 records in `boot/sched.S`'s `.bss` (`#[repr(c)] Thread`, its words at `offset_of`), slot 0 the kernel's own context, slot 1 the idle thread (`pax_idle`, HLT with IF set); each stack four frames mapped RW NX at the top of its slot's 64 KiB in PML4 slot 416 (`0xffffd00000000000`), the 48 KiB below never mapped (the guard); a FIFO run queue; `preempt` (the tick: wake sleepers, rotate after a two-tick quantum, idle gives way at once), `switched` (after `pax_switch`), `create(body, arg)`, `yield`, `sleep(n) -> (from, woke)`, `wait_all`, `exit` (the stack reaped by the next `create` or `wait_all`), `guard_of` (for the overflow panic), `report` |
| `process/` | processes (px14): a program's image and psABI stack (moved from `user/`), `clone`/`clone3`/`vfork` (CLONE_VM\|CLONE_VFORK: the child borrows the parent's space, the parent waits until it execs or ends), px88: `fork` (57, musl's) as `clone(SIGCHLD, 0)` and `getrusage` (98: RUSAGE_SELF, RUSAGE_CHILDREN, RUSAGE_THREAD from `sched`'s counts; wait4's and waitid's rusage the reaped child's, `put_rusage`), `execve` (path, argv, envp copied out first; close-on-exec, handled signals reset, the old space given back or handed back to the vfork parent), `wait4`/`waitid` (zombies reaped, Linux's status words, WNOHANG, a blocked wait re-runs when a child ends), px26: a thread by `clone`/`clone3` with CLONE_THREAD (`sched.clone_thread`), a census line every 2500th; `execve` ends a process's other threads first; `who`, the `user: <name> pid <n>` prefix; the signal calls moved to `signal/` |
| `signal/` | signals delivered (px26): `rt_sigaction`, `rt_sigprocmask` (a mask a thread), `rt_sigpending`, `kill`, `tgkill`, `tkill`; `on_return`, which every frame about to resume in ring 3 passes through (`interrupts`) and which takes the thread's pending signals — ignore, terminate (the process ends, its wait status the signal), stop refused by name, or a handler on a frame laid on the thread's stack: the extended state as XSAVE wrote it with its two magics, siginfo, ucontext with every register, the restorer's address; `rt_sigreturn` puts it all back and leaves by IRETQ; a waiting system call is run again or answers -EINTR by what it was (`sched`'s `W_*`) and SA_RESTART; `fault` gives an exception in ring 3 to a handler; `tty` raises the console's signals for every process |
| `futex/` | the `futex` call (px26): wait, wake, their bitset forms, FUTEX_PRIVATE_FLAG (a key bit: a private wait is not reached by a wake without it), relative and absolute timeouts; a private futex's key is its address space and user address, any other's the word's physical address; waiters are threads in `sched`'s FUTEX state, linked by key into 1,024 FIFO buckets and woken longest-waiting first; a private waiter is counted in `sched`'s table (`fcount_take`, 65,536 slots of `../boot/sched.S`'s `pax_futex_counts`) before its last look at the word and until it leaves the wait; a private wake that finds that count 0 is answered by `fastcall` before the kernel lock; other operations refused by name |
| `rtc/` | the CMOS real-time clock read once at `user.start` (px26): seconds since the epoch for CLOCK_REALTIME, `time` and `gettimeofday` |
| `tree/` | the writable file tree, in memory (px27): inodes, files in frames, directories of records, the initramfs as its first contents, a cap and `ENOSPC` (below, "The writable tree") |
| `schedtest/` | the thread bodies `tests/mpx2-sched` runs, as `export fn`s the kernels name with `extern "c" let` (px07) |
| `pax_tour/` | the tour's stages (px08): each calls the subsystems above as their test kernels do and prints their reports under a heading; `leaf`, a read-only walk of the live page tables for the permissions stage 3 prints; `pax_tour_worker`, stage 5's named thread body; the pauses between stages (the PIT's count polled before the timer interrupt is live, `timer.wait`, then `sched.sleep`) |

- `wolf.pkg` lists `../boot/io.S` (port I/O, the halt),
  `../boot/cpu.S` (px03: CR0, CR3, CR4, EFER, INVLPG, CPUID's NX bit;
  kw10: CR2, IA32_APIC_BASE), `../boot/isr.S` (kw10: the 48
  trampolines, the GDT/TSS/IDT/IST1 storage, LGDT/LTR/LIDT, STI-HLT-CLI;
  px07: the common path resumes the frame `pax_interrupt` returns) and
  `../boot/sched.S` (px07: `pax_switch`, `pax_thread_entry`, `pax_idle`,
  PAUSE, the IF routines, the thread table and lock words)
  under `asm`: wolf
  assembles them for the kernel's target and refuses a call into anything
  off their roster (`[abi.asm.roster]`, E1306). The target is passed by
  `tools/build-kernel` (`--target x86_64-unknown-none`), not set here.
- Each kernel file is a standalone entry (`//! member: false`): a
  directory is one wolf module, and two `kmain`s would collide. The
  modules are child directories, imported by name (`use log`); imports
  are file-scoped and an unused one is an error (E0305), so a kernel
  names `panic` (for `panic.halt()`) even though the link would want
  only its `wolf_trap`.
- Limine's response pointers are bootloader-written, so every read of
  one is a `read_volatile` (KWC kw07, wolf-lang `eb955c3b`), afresh per
  call, through an address cast to a pointer (kw06). Limine's struct
  layouts are still read word by word at fixed offsets (`boot_info`;
  kw08's `offset_of` on `#[repr(c)]` mirrors is open to a later lane). A
  symbol's address (each request in `boot/start.S`, `boot/kernel.ld`'s
  bounds, `boot/isr.S`'s tables) is named with `extern "c" let` since
  kw10 (wolf-lang kw09); `boot/limine.S`, which returned those
  addresses while wolf could not spell them (wolf-lang#529), is
  retired.
- The frame allocator keeps its state in memory it owns (module state
  holds scalars only, `[mem.static.3]`), and that memory's HHDM address
  in a module `var`, read through one unsafe accessor (`st()`, px05;
  px02 and px03 threaded it through every call of `frames` and `paging`
  while wolf had no module state, wolf-lang#529). Its header is a
  `#[repr(c)] struct FrameState` whose fields are read and written in
  place through a `*FrameState` (`hdr()[0].free -= 1`, wolf 0.2.26,
  wolf-lang#577; px05 to px15 wrote them as `u64`s at their
  `offset_of`), the bitmaps at `size_of(FrameState)`. `heap`'s books
  keep the `offset_of` words through one unsafe site, `rd`/`wr`. `paging` asks `frames` for table frames and the
  HHDM offset and takes only the PML4's physical address.
- Alignment is `x & !(PAGE - 1)` and a bit is cleared with `x & !BIT`
  (`!` on an integer, wolf 0.2.26, wolf-lang#575; until px16 `x - x %
  PAGE` and `0xffffffffffffffff ^ BIT`); the address masks stay spelled
  whole (`paging`'s `ADDR`, `ADDR_2M`). A 32-bit flags test keeps
  `0xffffffff ^ KNOWN` (a 64-bit `!` would test the high half too).
- Constants are module `const`s in every module (px05 retired
  px01-px03's commented literals in `serial`, `frames` and `paging`;
  wolf 0.2.22 refused a module-level `const`, wolf-lang#560, closed by
  kw09). Another module reads a `pub const` as `timer.MASTER_BASE`,
  `paging.RW` (wolf 0.2.26, wolf-lang#579; until px16 the constants
  were exported as `pub fn`s).
- Module state: kw10's modules keep scalars in module `var`s (the tick
  and breakpoint counters, kw09); tables live in `.bss` that
  `boot/isr.S` reserves, because module state holds scalars only
  (`[mem.static.3]`). A handler resuming past a fault would write the
  frame's RIP as `f[0].rip = v` (wolf 0.2.26, wolf-lang#577). A kernel
  that cannot go on calls `panic.fail` or `panic.halt`, both `-> never`
  (wolf 0.2.26, wolf-lang#572): no value follows the call.
- A context switch (px07) is the trampoline returning another
  thread's frame: `pax_interrupt` returns `*Frame`, the common path
  moves it into %rsp before the pops, and since a kernel thread is
  interrupted at CPL 0 its frame is on its own stack, so `iretq`
  restores that thread's RSP with its RIP. A voluntary switch builds
  the same frame by hand (`boot/sched.S`'s `pax_switch`, vector 0x81).
  A thread body is an `export fn` in a module other than the one
  naming it with `extern "c" let NAME: *u8`: wolf has no C
  function-pointer value (wolf-lang#520) and the `extern` in the
  export's own module is E0302. A lock word lives in assembly-reserved
  `.bss` because a module `var` has no address (wolf-lang#597).
- `wolf.pin` names wolf: the 0.2.48 release archive by digest (0.2.35
  from px65, 0.2.34 from px57, 0.2.33 from px53, 0.2.32 from px51, 0.2.28 from px36, 0.2.27 from px21a, 0.2.26 from px16, 0.2.25 from px10, 0.2.24 from px07, 0.2.23 from px05;
  `tools/fetch-wolf` stages it and never builds; px02 and kw10 built
  wolf-lang `eb955c3b` and `6a4e6151` from source while no release
  carried kw06-kw09), and lupin's release and digest
  (`tools/fetch-lupin`; 0.1.64, 0.2.48's pairing; 0.1.56, 0.2.35's, from px65; 0.1.55, 0.2.34's, from px57; 0.1.54, 0.2.32's and 0.2.33's, from px51; 0.1.51 from px36; 0.1.50 from px21a; 0.1.49 from px16; 0.1.48
  from px10: it had
  been held at 0.1.44 for `tests/mkw` step 6's recorded clap error,
  which 0.1.48 replaces with an `unsupported` verdict naming the
  target).

`tests/mpx2-sched` (px07) builds kmain_sched and
kmain_sched_overflow on both tiers, boots them under SeaBIOS and OVMF,
and checks the trampoline's shape (S0), three threads alternating by
preemption alone (S1), sleep waking on the tick (S2), exit reclaiming
the stacks (S3), the locked counter exact where the unlocked control
loses updates (S4), the overflow into the guard panicking by name (S5)
and the halt (S6).

- A kernel that uses `List`, `Map`, interpolation, a capturing closure
  or `region` calls into wolf's freestanding runtime (wolf-lang kw12):
  wolf writes `libwolf_rt_none.a` beside the object as
  `NAME.rt-none.a`, `tools/build-kernel` links it after the kernel's
  objects, and the kernel supplies `wolf_alloc`/`wolf_free` by `use
  heap` (and calls `heap.start()` after `paging.start()`). A block made
  outside every `region` is never freed (the runtime's process root),
  so long-running kernel code allocates inside a `region` (px06's
  `kmain_heap` runs each round in one). Module `var`s are read only
  inside `unsafe` (E1301), so the heap's books are a `#[repr(c)] struct
  HeapState` in its own state page at `offset_of`, as `frames` keeps
  its own. The release tier deletes a branch on the top half of a
  `u64 >> k` (wolf-lang#600): address checks are written as ranges.

`tests/mpx2-heap` builds kmain_heap and the four heap fault kernels on
both tiers, boots them under SeaBIOS and OVMF, and checks the runtime
linked, eight rounds of allocating kernel code, no leak (live blocks
back to zero, the heap's pages and the free frames unchanged after
every round, every frame the heap holds accounted for), and the double
free, wild free, out-of-memory and heap page-fault panics by name.

`tests/mpx2-frames` builds kmain and the three frames kernels on both
tiers, boots them under SeaBIOS and OVMF, and checks the totals against
the map, the exhaust, the touch, the reuse, the two named panics and
every halt. `tests/mpx1` builds kmain and kmain_panic on both tiers, boots them under SeaBIOS
and OVMF, asserts the transcript and the panic line, and proves each halt
through QEMU's monitor (`tools/qemu-halt`). M-KW's kernels (`KWC`,
`TRAP 1`) are frozen in `tests/mkw.d` and still booted by `tests/mkw`.
`docs/BOOT.md` says what the boot protocol asks of the object.

## User mode (px09)

`kmain_user.lu` runs programs in ring 3, each in an address space of
its own, on a kernel thread of its own that enters ring 3 by `iretq`;
`kmain_user_smap.lu` and `kmain_user_smep.lu` are the SMAP and SMEP
witnesses (`tests/mpx3-user`).

| module or file | what |
|---|---|
| `user/` | the SYSCALL MSRs (EFER.SCE, STAR `0x0013_0008 << 32`, the SYSRET base carrying RPL 3, LSTAR, FMASK `0x44700`), SMEP and SMAP when CPUID has them; `load(prog)` (a process's PML4 from `paging.new_space`, its program's bytes at `0x400000` read-execute user, a 16 KiB stack below `0x7ffffffff000` read-write no-execute user, the page below it never mapped), `describe`, `pax_user_thread` (the thread body that enters ring 3); `syscall` (Linux's numbers: `write` 1 to the serial console with every page of the buffer checked present and user first, else `-EFAULT`; `exit` 60; anything else `-ENOSYS`), `kill` (an exception in ring 3 ends the program by name), `from_user`, the ring-3 tick count |
| `paging/` (px09 additions) | `new_space` (entries 256-511 copied from the kernel's PML4: the kernel half's tables shared), `map_user` (U/S at every level), `user_ok` (the walk a user read takes), `free_user` (the user half's pages, tables and the PML4 back to `frames`), `live`, `load` (MOV to CR3), `kernel_half` |
| `gdt/` (px09 additions) | `set_rsp0`/`rsp0`: the TSS's RSP0 as two aligned 32-bit halves (offset 4; a misaligned 8-byte store is a UB row, ruling #36) |
| `sched/` (px09 additions) | a thread's `cr3` and `prog` (the record is 88 bytes); `run_next` makes the switched-in thread's space live and points RSP0 and SYSCALL's stack word at its kernel stack's top; `create_user(body, prog, cr3)`; `end_current(f)` ends the running thread from a handler and returns the next thread's frame; `reap` frees a dead thread's address space with its stack |
| `../boot/user.S` | `pax_syscall_entry` (LSTAR: onto the thread's kernel stack, the interrupt-shaped frame, vector 0x100, into `pax_isr_common`), `pax_enter_user` (`iretq` to CPL 3, registers zeroed), `pax_peek_user` (a user byte, STAC/CLAC under SMAP), `pax_jump`, `pax_syscall_state` |
| `../boot/isr.S` (px09 addition) | `pax_sysret`: a resumed frame with vector 0x100, CS 0x23 and a RIP below `0x7ffffffff000` leaves by `sysretq`; every other by `iretq` |
| `../user/programs.S` | the first user programs, flat position-independent blobs in the kernel's `.rodata` (never executable in ring 0): hello, the five fault cases, badptr, spin1 and spin2 (each checking a mark of its own in a register and on its stack); `pax_uprogs` their bounds |

- The way in: `user.load` and `sched.create_user` (thread context, IF
  clear); `run_next` loads the thread's CR3; the body
  `pax_user_thread` calls `pax_enter_user`, whose `iretq` drops to CPL
  3. Interrupts and exceptions from ring 3 arrive on RSP0, system calls
  on the same stack top through `pax_syscall_state` word 0: SYSCALL
  switches no stack.
- The way out: `exit` and a fault both end the thread in the handler
  (`sched.end_current`): `sched.exit` switches by `pax_switch`, which
  is for thread context. The address space is freed by `reap`, in
  thread context, as stacks are (px07).
- Every word of a frame is read and written at its index, volatile
  (wolf 0.2.26's `f[0].rax = v`, wolf-lang#577, is an ordinary access the
  compiler may merge or move); the state handlers
  write lives in `pax_syscall_state` and the thread records, read
  volatile, never in module `var`s (wolf-lang#598, not fixed in 0.2.24);
  no `region` is left open where a system call gives up its kernel
  stack (a wait that runs the call again, an exit, `execve`): the code
  after it never runs (`sched`'s "Regions"; a return to ring 3 itself
  switches no thread and needs nothing saved).
- Not yet: FXSAVE/XSAVE per thread (no program here touches x87 or
  SSE, and the kernel uses neither; px10's static binaries will),
  `exit_group` (231), an ELF loader, argv/envp/auxv on the stack (px10),
  SWAPGS and per-CPU state (SMP), an IST for NMI (the window between
  `pax_sysret`'s stack load and `sysretq`).

## The loader (px10)

| module or file | what |
|---|---|
| `initramfs/` | a read-only view of the `newc` archive Limine hands over as the first module (Documentation's initramfs buffer format, `cpio(5)`): `check`/`problem` walk it once (NUL padding between archives skipped, `TRAILER!!!` ends one; a compressed archive, a bad magic, a field that is not hex or a size past the end refused by name), `lookup(path)` finds a regular file (one leading `/` dropped from the query, `./` or `/` from the entry), `data`/`size`/`name_*` read it in place, `report` lists it |
| `elf/` | the ELF64 loader for a static `ET_EXEC` x86-64 file: `refusal` checks the header and every `PT_LOAD` before anything is mapped (`ET_DYN`, `PT_INTERP`, a 32-bit, big-endian or non-x86-64 file, segments misaligned, past the file, below 64 KiB, past `0x7f0000000000`, overlapping or sharing a page with different permissions, each refused by name), `load` maps each segment's pages with its permissions (W → RW, no X → NX) in a fresh user half and copies `p_filesz` bytes, the rest zero; `aux` gives AT_PHDR (`PT_PHDR`, else where the headers land), AT_PHNUM, AT_PHENT, AT_ENTRY |
| `elf/` (px145) | a dynamic program is refused before its segments are judged, by one name: `dynamic program, not yet supported: <interp>`, the first `PT_INTERP`'s string (`interp_span`, at most 255 bytes, `?` for a byte outside printable ASCII), or `none (ET_DYN with no PT_INTERP)` for a static PIE or a loader run as a program; the same line at a kernel-started exec and through `execve` (still -ENOEXEC) |
| `fpu/` and `../boot/fpu.S` | CR0 (EM and TS clear, MP set), CR4 (OSFXSR, OSXMMEXCPT, and OSXSAVE with XCR0 = x87 \| SSE \| AVX when CPUID has XSAVE and AVX), one area per thread slot from a frame each, a template (FCW 0x037f, MXCSR 0x1f80: Linux's state at execve) copied into a new thread's area, and at every switch XSAVE64 (or FXSAVE64) of the outgoing thread, XRSTOR64 (or FXRSTOR64) of the incoming one; nothing before `fpu.start` |
| `user/` (px10 additions) | `exec(body, path, argv, envp)`: the file from the initramfs, `elf.refusal`, a fresh space, `elf.load`, a 32-page stack below `0x7ffffffff000` holding the psABI's initial block (argc, argv, envp, the auxiliary vector AT_PHDR … AT_EXECFN, AT_RANDOM's 16 bytes, the strings), and a process thread; `exit_group` (231) |
| `sched/` (px10 additions) | the record grows to 120 bytes (an ELF process's entry, user stack pointer and name); `create_process`; `run_next` calls `fpu.switch` when the slot changes; a new thread's area is reset to the template |
| `paging/` (px10 addition) | `map_modules`: each Limine module's own pages, read-only no-execute in the HHDM (memory-map type 6 is left out of the HHDM with the image) |
| `boot_info/`, `../boot/start.S` (px10) | the module request; `module_count`, `module_addr`, `module_size`, `module_path_byte` |
| `kmain_loader.lu` | lists the initramfs, runs `/bin/hello one two`, two `hello spin` at once, six refusals and `/bin/wolf-hello` when present, checks every frame came back, halts (`tests/mpx3-loader`) |
| `../user/elf/hello.S`, `../user/elf/wolf_hello.lu` | the test program (no libc; checks what execve hands it and prints it the same way on Linux) and the gap census's wolf program |

- The programs are built on the host: `tools/mkuser` (hello and its
  refused variants), `tools/mkwolf-hello` (the wolf program, linked
  static through a `cc -static` wrapper), `tools/mkinitramfs` (a
  reproducible archive), `tools/mkimage --conf
  boot/limine-initramfs.conf --add … initramfs.cpio` (the module).
- No `region`, no heap: the archive is read in place, a process's pages
  and stack are frames written through the HHDM before its space is
  live, and the FPU areas are frames.
- Not yet (the gap to M-PX3, `notes/px10-the-loader.md` §4): `brk`,
  `arch_prctl(ARCH_SET_FS)` and FS per thread, `mprotect`, anonymous
  `mmap`, `getrandom`, `readlinkat` of `/proc/self/exe`, the files
  lane's calls; PIE (a load bias); `PT_INTERP` (M-PX4); AVX-512 state
  (XCR0 bits 5–7: no PAX host offers it, and a glibc built for
  x86-64-v4 needs it before its first system call).

## Linux programs (px12, M-PX3)

| module or file | what |
|---|---|
| `vm/` | a process's memory past its image: `brk` (from the page above the image's highest byte, up to 64 MiB, zeroed frames; the old break answered on a refusal, as Linux does), `mmap` (anonymous private only, top-down from `0x7f0000000000`, frames zeroed at the call, `MAP_FIXED` replaces, `MAP_FIXED_NOREPLACE` -EEXIST; a file mapping -ENODEV and `MAP_SHARED` -EINVAL, each a `refused:` line), `munmap`, `mprotect` (leaves rewritten, INVLPG; `PROT_NONE` takes U/S away); px88: before a call lowers the space's mapped pages (`munmap`, `brk` down, MADV_DONTNEED and MADV_FREE, `mremap` smaller, MAP_FIXED over pages, a truncate's cut), their count into the process's peak (`sched.note_rss`, getrusage's ru_maxrss) |
| `files/` | 32 descriptors a process in its area (zero is a fresh process: 0-2 the console); the read-only tree is the initramfs plus a synthetic `/dev` (`stdin`, `stdout`, `stderr` reopen descriptor 0, 1, 2 as Linux's links do; `null`); paths made canonical as strings, then looked up whole (-ENOENT, -ENOTDIR, -EISDIR, -EROFS for any write, `refused:` named); `openat`, `read`, `pread64`, `lseek`, `close`, `fstat`/`newfstatat` (`struct stat`, 144 bytes), `statx` (256 bytes), `getdents64` (`.` and `..` first, then the archive's order), `ioctl` (-ENOTTY), `getcwd` (`/`), `readlinkat` (nothing is a link) |
| `uaccess/` | every user buffer of the new calls: the process's own tables walked first (`paging.user_ok`, `user_ok_write`), then the frame through the HHDM (SMAP never relaxed); checked whole, so all or nothing; `string_in` for paths; px108: the bytes move a page's part at a time by `../boot/tree.S`'s REP MOVS and STOS (one volatile byte at a time before: a pipe's 64 KiB round trip 0.04 of Linux's rate, 0.55 since, `tests/mpx5-rates`) |
| `user/` (px12 additions) | the dispatch (`dispatch`): the calls above, `arch_prctl` SET_FS/GET_FS, `getrandom`, `clock_gettime`/`time`/`gettimeofday` (the PIT's ticks; no vDSO, no wall clock), `clock_nanosleep`/`nanosleep` (the thread sleeps to the tick after the deadline), `uname`, `prctl(PR_GET_NAME)`, `prlimit64` (read only), `set_tid_address`/`gettid`, the four ids (0); `int` arguments read as 32 bits; every other call -ENOSYS, logged once per process; `exec_span`/`exec_line` take a path and words as kernel bytes |
| `sched/` (px12 additions) | the record grows to 128 bytes (`fs`, written to IA32_FS_BASE at every switch in); a 2048-byte process area per slot in `../boot/sched.S`'s `pax_procs`, zeroed with the slot; `sleep_current` for a system call that sleeps |
| `paging/` (px12 additions) | `user_ok_write`; `protect_user` (a user leaf's flags rewritten, its frame kept) |
| `initramfs/` (px12 additions) | `ino`, `nlink`, `is_dir`, `is_file`; `find_span`/`lookup_span` for a path given as kernel bytes |
| `kmain_boreutils.lu` | runs the initramfs's `/etc/pax-run` (`../user/mpx3-boreutils.run`), one command at a time, each waited for, every frame checked back (`tests/mpx3-boreutils`) |

- The programs are boreutils' own (`../user/boreutils.pin`, built by
  `tools/mkboreutils` with the toolchain boreutils pins, `-static`
  through a `cc` wrapper: wolf has no `--static`), `ls` among them since
  px15 (px12 ran busybox-static's), unmodified; `tools/linux-run` runs
  the same list chrooted on Linux, the reference side.
- No `region`, no heap: a process's state is words in its area and
  frames; a path goes through `../boot/user.S`'s `pax_kbuf` (one CPU,
  IF clear for the whole call).
- Not yet: `fork`/`execve`/`wait4` (px14), console input (px13, below:
  kmain_boreutils never starts it, so `read` on its console is
  end-of-file), signals, threads (`clone`, futexes,
  `set_robust_list` and `rseq` -ENOSYS), a writable file system, a wall
  clock, the vDSO, demand paging, PIE and `PT_INTERP`.


## The console (px13)

`kmain_console.lu` starts the console's input and runs the
initramfs's `/etc/pax-run` as kmain_boreutils does, one command at a
time, but with descriptors 0-2 a terminal: the first command is init
(PID 1 in role; PAX's ids number kernel threads first, so the log says
`pid 2`), and when the list is done the kernel says how init ended
(`PAX: init /bin/pelt ended with status 0; nothing left to run`) and
halts (`tests/mpx3-console`).

| module or file | what |
|---|---|
| `console/` | COM1's receiver (vector 36, the 8259 master's line 4) and the i8042's keyboard (vector 33, line 1; the configuration byte set to interrupt and translate to scancode set 1; set 1 decoded for a US layout: shifts, controls, Caps Lock, Ctrl with a letter) into one input queue and one line discipline: canonical mode (echo, erase, kill, word erase, Enter, Ctrl-D at an empty line for end of file, Ctrl-D on a non-empty one to hand it over) and non-canonical (VMIN 0 or at least 1); the settings a Linux pseudo-terminal starts with, measured, less ISIG and IXON (no signals yet: Ctrl-C is the byte 0x03); `read` (one line a call in canonical mode, `RESTART` when nothing is ready), the terminal ioctls (TCGETS, TCSETS, TCSETSW, TCSETSF, TIOCGWINSZ 0x0, TIOCSWINSZ; anything else refused by name), `report`, `summary`. Before `start` it is px12's console: reads end of file, every ioctl -ENOTTY |
| `../boot/console.S` | the console's storage: 64 state words and a 4096-byte input ring in `.bss` |
| `sched/` (px13 additions) | a wait state for console input: `block_input` (from a system call), `wake_input` (from the console's interrupt), `kick` (switch to a woken thread at once when the CPU was idle) |
| `user/` (px13 additions) | a console `read` with nothing ready rewinds its frame to the `syscall` instruction (RIP − 2, RAX the call's number) and waits for input, so the read runs afresh in its own address space when woken; a refused tty ioctl is a `refused: tty ioctl 0x…` line and -ENOTTY; a `write` to the console turns NL into CR NL only under OPOST and ONLCR; `last_exit` |
| `timer/` (px13 additions) | `unmask` (a master line), `master_mask`, `eoi` (any 8259 vector) |
| `files/` (px13 change) | a console descriptor's `read` and `ioctl` go to `console/` |
| `../user/elf/ask.S` | the console's test program: prompts, makes one read, says what it read; `ask tty` asks the terminal first, reads a line with echo off and bytes in non-canonical mode |

- Both lines stay masked until `console.start()`, so every earlier
  kernel (the tour, kmain_boreutils) behaves as before: a batch
  program's descriptors are not a terminal there, as Linux's pipe is
  not, and `tests/mpx3-boreutils` still compares with Linux's pipe.
- No `region`, no heap: the queue is bytes in `.bss`, read and
  written volatile (the interrupt writes them behind every thread's
  back), every entry with IF clear.
- Not yet: signals (Ctrl-C, Ctrl-\, Ctrl-Z deliver their bytes; ISIG
  is clear), output flow control (IXON clear), VTIME, VREPRINT,
  VLNEXT, arrows and function keys (no escape sequences), line
  editing beyond the discipline's, more than one reader's fairness, a
  framebuffer console (the echo and every write go to COM1), process
  groups and a controlling terminal (TIOCGPGRP and friends are refused
  by name), process creation (`clone`/`execve`/`wait4`, px14).

## Processes (px14)

pelt, as pid 1 on kmain_console, runs the programs in the initramfs:
it starts each child as it does on Linux (measured: `clone3` with
CLONE_VM | CLONE_VFORK | CLONE_CLEAR_SIGHAND on a stack of its own, the
child's `dup2` of /dev/null onto 0 and `execve`, the parent's `wait4`),
and every typed session is byte-identical to the same binaries' on a
Linux pseudo-terminal (`tests/mpx3-shell`).

| module or file | what |
|---|---|
| `process/` | see the table above: the image builder and the process calls |
| `sched/` (px14 additions) | the record grows to 184 bytes in a 256-byte slot (`pid`, `ppid`, `status`, `owns`, `vparent`, `zombie`, `sigmask`); the process area to 4096 bytes (the signal records); states ZOMBIE, VFORK, WAITING; `clone_current`, `vfork_wait`, `exec_current`, `child_ended`, `zombie`, `wait_child`, `end_with` (the status word), `self_pid`, `self_ppid`, `pid_of`; `finish` resumes a vfork parent, reparents to pid 1, keeps a zombie for a parent and wakes it; `reap` keeps a zombie's slot and never frees a borrowed space |
| `files/` (px14 additions) | `dup` (dup, dup2, dup3: the copy without close-on-exec unless asked; a position per descriptor, not per open file, named), `exec_close` (O_CLOEXEC), `exec_lookup` (execve's file: -ENOENT, -EACCES for a directory, a device or no execute bit; px56: `exec_open`) |
| `fpu/` (px14 additions) | `fork` (a child's x87/SSE state is its parent's), `exec` (the template, loaded at once) |
| `user/` (px14 changes) | a `who` line's `pid` is the Linux pid; `exit`/`exit_group` leave `code << 8`, a fault the signal (`process.fault_signal`); `getpid`, `getppid`, `gettid`, `set_tid_address` the pid; the process calls routed to `process/`; `last_exit` only for a program the kernel started |
| `kmain_console.lu` (px14 change) | init's environment gains `PATH=/bin` |
| `../boot/user.S` (px14 addition) | `pax_argbuf`, 69632 bytes where a new program's strings are staged |
| `../user/elf/procs.c` | the process calls' witness, C with no libc: run as pid 1 on PAX and as pid 1 of a fresh pid namespace on Linux, the same lines on both |

- Not yet: threads (CLONE_VM without CLONE_VFORK, CLONE_THREAD),
  signal delivery (masks and actions are recorded; `kill` is refused by
  name; px17 adds SIGPIPE's default only), process groups and sessions
  (wait4's 0 and -pgid mean any child), rusage (zeroed), `execveat`,
  `#!` scripts (-ENOEXEC). px17 did `fork` and the shared offset; px56
  `execveat` and `#!`.

## Pipes, redirection and `cd` (px17)

pelt `3e7516c` (H2) runs pipelines, redirections and `cd` on PAX as on
Linux. Its spawn (wolf 0.2.26's, measured: `notes/px17/pelt-plumb.strace`)
is not px14's: a **fork** (`clone(CLONE_CHILD_SETTID|CLONE_CHILD_CLEARTID|
SIGCHLD)`), a `socketpair(AF_UNIX, SOCK_SEQPACKET|SOCK_CLOEXEC)` whose
close at `execve` tells the parent's `recvfrom` the child ran, three
`fcntl(F_DUPFD_CLOEXEC, 3)` and `dup2`s onto 0-2 in the child; pipelines
`pipe2(O_CLOEXEC)`; `cd` `chdir` then `getcwd`. Every typed session,
`shell-plumb` among them, is byte-identical to Linux's
(`tests/mpx3-shell`).

| module or file | what |
|---|---|
| `files/` (px17) | **open files** (`pax_ofiles`, 64): what a descriptor and its duplicates (dup, dup2, dup3, F_DUPFD, a child's copy of the table) share, an offset among them; freed with the last reference. **pipes** (`pax_pipes`, 16 records; 65536 bytes in 16 frames, freed with the last end): a read waits while empty with a writer open (`WAIT`), 0 with none; a write waits while full, a write of at most 4096 bytes whole; -EPIPE with no reader. **socketpairs** (AF_UNIX stream and seqpacket): two one-frame buffers. `fcntl` (F_DUPFD, F_DUPFD_CLOEXEC, F_GETFD, F_SETFD, F_GETFL, F_SETFL, F_GETPIPE_SZ), `pipe2`, `socketpair`, `recvfrom`, `sendto`, `chdir`, `fchdir`, `getcwd` the real directory; relative paths from the process's working directory (area word 12, inherited, kept across `execve`); `inherit` (a child's references), `close_all` (a process's end) |
| `process/` (px17) | `fork`: a clone without CLONE_VM on a copy of the caller's space (`paging.copy_user`), both running; CLONE_CHILD_SETTID, CLONE_PARENT_SETTID; `sigpipe_kills` (SIG_DFL, not blocked, not pid 1) |
| `paging/` (px17) | `copy_user`: every present user page copied into a fresh frame, mapped with the same permissions |
| `sched/` (px17) | state PIPE, `block_pipe`, `wake_pipes`; `clone_current` takes a fork's own space |
| `user/` (px17) | the eight numbers routed; a `WAIT` rewinds the call and parks the thread; `killed: SIGPIPE …` and status 13; every end of a process closes its descriptors |
| `pax_tour/` (px17) | the closing line: "All in wolf. Linux programs run on it unmodified: a shell, its pipes, its tools." |
| `../boot/user.S` (px17) | `pax_ofiles`, `pax_pipes` |
| `../user/elf/procs.c` (px17) | fork, pipes (a waiting reader, writer EOF, SIGPIPE, -EPIPE), a shared offset, the working directory, a socketpair, fcntl |

- Named drift: a SOCK_SEQPACKET's record boundaries are not kept; O_NONBLOCK
  on the console's never-opened 0-2 is the descriptor's; a SIGPIPE handler
  is not run (the write answers -EPIPE); CLONE_CHILD_CLEARTID is not kept
  (no futex, no threads); a fork copies every page (no copy-on-write).

## The command line, and `quiet` (px15)

`../boot/start.S` asks Limine for the executable command line (the
configuration's `cmdline`); `boot_info.cmdline_has(w)` says whether it
holds `w` as a word. `user.start` reads `quiet` there once into
`log`'s one word (`pax_log_quiet`, `../boot/console.S`), and with it on:

| line | with `quiet` |
|---|---|
| `user: exec pid …` (`process/`), `user: <name> pid <n> exit_group <s> after <r> runs` and `… syscall <n>: -ENOSYS` (`user/`), `user: frames free …` (`kmain_console.lu`) | not printed |
| px96: `… write fd <F>: -EBADF` and `… write fd <F> buf 0x<b> len <L>: -EFAULT` (`user/`'s `write`, and `writev` through it: a program's own errno, `errno_lines`) | not printed |
| `user: quiet (the kernel command line): …` (`user.report`) | printed once, at start-up |
| refusals (`refused:`), `killed:`, the tty ioctl refusal, panics, every boot line | printed |

Every test kernel boots without it; `tests/mpx3-shell` boots the shell's
initramfs with `../boot/limine-initramfs-quiet.conf` beside the
narrating legs and holds both to the same Linux transcript, and
`tests/mpx3-user` boots kmain_user both ways (px96: U4 the write lines
without it, U9 and U10 with it).

## The screen (px19)

| module or file | what |
|---|---|
| `screen/` | the console drawn on the framebuffer: `put` (every byte `serial.put` writes; before `attach`, kept in a 16 KiB early buffer), `attach(va, w, h, pitch, rs, gs, bs)` (clears the screen, replays the early buffer, draws the cursor), `on`, `cols`, `rows`, `scrolls`, `replayed`, `lost`, `bytes`. A grid of 8×16 cells (at most 256×128; px129: 320×128); ASCII and UTF-8 drawn from `../boot/font.S` (a code point the font lacks, or at or above 256, as `?`); deferred wrap; LF, CR, BS (a pending wrap only cleared), TAB; CSI read whole, SGR 0 1 7 30–37 39 40–47 49 90–97 honoured, everything else ignored; the PC's 16-colour palette; a steady inverse cursor; scrolling by `pax_fb_copy`/`pax_fb_fill`. IF clear while it draws, and a re-entered `put` (a fault while drawing) does nothing |
| `fb/` | Limine's first framebuffer mapped in PAX's HHDM at the address Limine gave, 4 KiB pages RW NX, write-combining through PAT entry 5 (PWT and PAT on the leaf) when CPUID has the PAT and IA32_PAT's entry 5 is WC, else uncached (PCD and PWT, entry 3); a 32-bit RGB 8:8:8 framebuffer only, anything else refused by name; `start(pml4)` (after `paging.start`, before any process), `report` (`screen: …`, kmain_screen only), `write_combining` |
| `serial/` (px19 change) | `put` hands each byte to `screen.put` after the UART |
| `console/` (px19 change) | `start` sets the window size (`TIOCGWINSZ`) to the screen's rows and columns when the screen is attached; 0 by 0 otherwise, as px13 |
| `boot_info/`, `../boot/start.S` (px19) | the framebuffer request; `fb_count`, `fb_address`, `fb_width`, `fb_height`, `fb_pitch`, `fb_bpp`, `fb_model`, `fb_mask` |
| `../boot/screen.S` | `pax_screen_state` (64 words), `pax_screen_cells` (256×128 cells), `pax_screen_early` (16 KiB); `pax_fb_copy` (REP MOVSQ, then MOVSB), `pax_fb_fill` (REP STOSQ) |
| `../boot/font.S` | `pax_font`: 256 glyphs of 16 bytes, generated by `../tools/mkfont` from `../font/spleen-8x16.bdf` (Spleen 2.2.0, BSD-2-Clause) |
| `kmain_screen.lu` | the screen's test kernel: the scroll's cost by the PIT, the terminal's pattern, halt |
| `kmain_console.lu`, `kmain_tour.lu`, `kmain_tour_text.lu` (px19 change) | `fb.start(pml4)` after paging, with no line of their own: the serial console is what it was |

- The screen is the console when Limine hands over a framebuffer; a
  machine with no display device (`tools/qemu-run --no-screen`, QEMU's
  `-vga none`) gets no framebuffer response, and the console is serial
  only, with px13's window size of 0 by 0.
- The serial log is the screen's source of truth: `../tools/screen-ref`
  draws the screen's picture from it (from the kernel's first line on;
  the firmware's own serial output never reached the screen), and
  `tests/mpx3-screen` compares that with QEMU's `screendump` of the
  halted machine, pixel for pixel.
- Not yet: a back buffer (a scroll reads the framebuffer, which is slow
  through WC on real hardware), the cursor's blink, more than one
  framebuffer. (px59 served the cursor movement, erase, the alternate
  screen and the 256 colours: "The console for an editor" below.)

## The speaker (px18)

`kmain_console`'s programs can sound the PC speaker: Linux's console
ioctls on a console descriptor, which a Linux beep program asks
(`notes/px18/beep.strace`). `/bin/play` (`../user/play`, wolf) sounds
note files with them; `tests/mpx3-speaker` captures QEMU's speaker to
a WAV file (`-audiodev wav,id=snd0,path=… -machine
pcspk-audiodev=snd0`) and measures it.

| module or file | what |
|---|---|
| `speaker/` | the 8254's channel 2 in mode 3 (control word 0xB6 to 0x43, the count to 0x42) gated to the speaker by port 0x61 bits 0 and 1 (read-modify-write, bits 2-3 kept); KIOCSOUND (0x4B2F: the count, 0 silence) and KDMKTONE (0x4B30: the count and a duration in ms, ended by the tick); `own` (the process that started the tone), `ended` (that process's end stops it: `user: speaker off at the end of pid <n>, port 0x61 0x<v>`, unless quiet), `tick`, `summary` (`speaker: <t> tones, <e> stopped at their process's end, sounding <c>, port 0x61 0x<v>`, when a tone was started); every change logged with its tick in a 1024-word ring a test reads through QEMU's monitor |
| `console/` (px18) | KIOCSOUND and KDMKTONE answered (kernel/speaker) once the console is started |
| `interrupts/` (px18) | vector 32 also calls `speaker.tick` |
| `sched/` (px18) | `end_with` calls `speaker.ended` with the ending process's pid: exit, `exit_group`, a fault's kill |
| `user/` (px18) | a speaker request answered 0 makes the caller the tone's owner (`speaker.own`) |
| `../boot/speaker.S` | `pax_spk_state` (8 words) and `pax_spk_ring` (1024 words), storage only |
| `../boot/io.S` (px18) | `pax_halt` clears port 0x61 bits 0 and 1 before its `hlt` loop: no halt, a panic's included, leaves a tone sounding |

- Where PAX differs from Linux, on purpose: a tone stops when the
  process that started it ends (Linux leaves it sounding), and a halt
  silences it.
- `/dev/tty0` and `/dev/console` (px21a, `files/`) open the console
  whatever descriptors 0-2 have become, and answer its ioctls, these
  two among them. Ubuntu's `beep` (1.4.9, its source package built
  with `-static` by `../tools/mkbeep`, nothing of it committed) runs
  unmodified on them: `beep -f 440 -l 300` opens `/dev/tty0`,
  `beep -e /dev/console …` the other, and `tests/mpx3-speaker` K7
  holds both tones to 1% of the pitch asked. The package's own binary
  is a PIE that loads libc through `ld.so`, which `elf/` refuses by
  name: PAX has no dynamic loader yet. An input-device request on the
  console (`EVIOCGSND`, which beep also tries) is plain `-ENOTTY`, as
  on a Linux terminal.
- Not yet: the evdev speaker; a dynamic loader (so the packaged
  `beep` itself).

## Sampled sound (px30)

`kmain_console` starts QEMU's virtio sound device when the machine has
one (silently when it has none) and programs reach it through Linux's
OSS interface, `/dev/dsp` (`notes/px30-the-sound-card.md`).

| module or file | what |
|---|---|
| `sound/` | the device (`1af4:1059`): VERSION_1 only; queues 0 control (synchronous), 1 event, 2 transmit; `PCM_INFO`, the first output stream; eight periods of 4096 bytes (frames taken once), a transmit message being the stream id, the period, the status; `SET_PARAMS`/`PREPARE` before the first period, `START` at two, `STOP` after a drain, `RELEASE` at the last close; an underrun counted; OSS's open, write (WAIT when full), ioctl, drain and release; `summary` (`sound: <counters>`, when /dev/dsp was opened) |
| `virtio/` (px30) | `use_words`: a transport record per device (net keeps px20's in `pax_net_state`); `attach_at`: the device slot's windows from a given one (sound 4-7) |
| `files/` (px30) | `/dev/dsp` (14:3, mode 020666, listed in `/dev` only while the device is up): a descriptor kind whose writes, ioctls and last close go to `sound/`; `lseek` ESPIPE, `read` EBADF |
| `user/` (px30) | `write` to /dev/dsp, and its last `close`, which drains first (WAIT until the device is done) |
| `interrupts/` (px30) | the sound vector: `sound.irq`, net's handler too when the line is shared, one EOI, every pipe-waiter woken |
| `kmain_console.lu` (px30) | `pci.scan` and `sound.start` after the console |
| `../boot/sound.S` | `pax_snd_state` (128 words) and `pax_snd_stats` (64), storage only |

- Where PAX differs from Linux, on purpose or for now: no capture
  (`O_RDONLY` is ENXIO); formats other than U8 and S16_LE are answered
  S16_LE, more than two channels two, an unlisted rate the nearest
  listed (Linux converts and resamples); a process that ends with the
  device open is silenced at once (Linux plays the queue out); the
  period stays 4096 bytes whatever SETFRAGMENT asks; no `mmap`, no
  TRIGGER; `poll` waits for px24.

## The network (px20, px21)

`kmain_net.lu` finds QEMU's virtio network device, brings it up and
speaks ARP, IPv4 and ICMP echo with the user-mode gateway or, with
`peer` on the command line, with `tools/net-peer` at the other end of
a socket netdev (`tests/mpx4-net`): two steps toward M-PX4. Nothing
user-visible: the surface is kernel-internal (`net.send`, `ip.send`,
`icmp.ping`).

| module or file | what |
|---|---|
| `pci/` | configuration mechanism #1 (ports 0xCF8/0xCFC, `../boot/io.S`'s `pax_outl`/`pax_inl`): `scan` (bus 0, every function, and the bus behind any bridge) into `pax_pci_table`; `find`, `bar` (I/O, 32-bit or 64-bit memory), `next_cap` (the capability list), `command`/`set_command`, `line`, `pin`; `report`, the census (one line a function, its BARs, its capabilities), printed by kmain_net when the kernel command line holds `pci` (`../boot/limine-net.conf`) |
| `virtio/` | the virtio 1.x PCI transport: `attach` finds the vendor capabilities (common configuration, notification, ISR status, device configuration) and maps each in a window of the device slot (PML4 slot 352, above the local APIC's page), uncached; `reset`, `add_status`, `device_features`/`set_features` (64 bits through the select registers), `isr`, `device8`. The split virtqueue: `layout` (descriptors, avail, used in one frame), `aligned` (the specification's 16/2/4), `queue_setup`, `set_desc`, `offer`, `notify` (honouring the device's NO_NOTIFY), `returned`, `collect`, `quiet` (the driver's NO_INTERRUPT) |
| `net/` | the network device and the frame interface: `start` (the device found, reset, VERSION_1 and MAC taken and required, two 64-entry queues with a 2048-byte buffer a descriptor, its 8259 line made level-triggered and unmasked; one `net:` line and no network when there is no device or it is refused by name), `irq` (the cause read, the 8259 acknowledged), `wait`, `rx_take`/`rx_give`, `send` (rows `down`, `size`, `full`; padded to 60 bytes), `tx_free`, `mac_byte`, `count` (frames and bytes each way; drops by cause: runt, long, other station, a type nothing speaks, down, size, full), `report`, `counters` |
| `arp/` | RFC 826 for IPv4 over Ethernet and the cache `ip` sends through (px21): `input` (the reception algorithm: validate, merge, add, answer a request for this station; a sender of 0.0.0.0 or the broadcast teaches nothing, one claiming this station's address is a `conflict`), `send` (the next hop's hardware address written into the frame, or the frame queued and a request sent), `query`, `lookup`, `tick`; eight entries, each free, incomplete, resolved or stale; a resolved one is good for a minute from the last ARP packet from its address (`start`'s `age`), then stale: still used, and asked for again by the first frame sent to it, three times a second apart, then freed (px35, pax#32); an incomplete one is asked for three times a second apart and then given up (`unresolved`), two frames wait per address and a third pushes out the oldest (`pushed out`), a new address evicts the resolved or stale entry stamped longest ago and never an incomplete one (`table full`); `report`, counters |
| `ip/` (px21) | IPv4: `start` (address, netmask, gateway, given once at boot), `input` (the one place a header is judged, in order: `short`, `version`, `ihl`, `checksum`, `length`, `ttl`, `fragment`, `source`, `option`, `source-route`, `other`, `protocol`, each a counter; it answers what the datagram is and `netd` makes the call), `send` (version 4, IHL 5, DF, TTL 64, an identification counted from boot; on-link or by way of the gateway; the broadcasts to ff:ff:ff:ff:ff:ff; a payload over 1480 bytes refused, `size`), `sum` (RFC 1071), `next_hop`, `is_broadcast`; the MTU is 1500 and nothing is fragmented or reassembled |
| `icmp/` (px21) | `input` (an echo request answered in place: type 0, the checksum made again, to the request's source; an echo reply matched to the one echo the kernel waits for, else `stray`; `short`, `checksum`, `broadcast`, `type`), `ping` and `answer` (the kernel's own echo request, identifier 0x5058, and its round trip by the time-stamp counter), `unreachable` (type 3 code 2 for a protocol nothing speaks, quoting the header and 8 bytes; one a second, the rest `limited`; none for a broadcast, `silent`) |
| `netd/` | `pax_netd`, the network thread's body: waits for the device's interrupt, takes each frame, hands 0x0806 to `arp` and 0x0800 to `ip` and then `icmp` (px21), counts and drops anything else, gives the buffer back; `pax_net_clock` (px21), a second thread: `arp.tick` every ten ticks |
| `sched/` (px20) | state NET, `block_net`, `wake_net` |
| `timer/` (px20) | `unmask_line` (a slave line and the cascade), `elcr`, `level` |
| `sync/` (px20, px21) | lock words 2 (`net`), 3 (`arp`, taken before it), 4 (`ip`, taken before both) and 5 (`icmp`, never held across a call into `ip`) |
| `interrupts/` (px20) | the device's vector: `net.irq`, `sched.wake_net`, `sched.kick` |
| `log/` (px20) | `hex_n` |
| `../boot/net.S` | `pax_pci_table`, `pax_pci_count`, `pax_net_state`, `pax_net_stats`, `pax_arp_state`, `pax_ip_state`, `pax_icmp_state`: storage only |
| `../boot/io.S` (px20) | `pax_outl`, `pax_inl` |

- The interface is the 1.x one only: a transitional device's legacy
  I/O BAR is never touched, and a legacy-only device is refused by
  name. The interrupt is INTx on the 8259 line the firmware wrote in
  Interrupt Line (11 on q35 under SeaBIOS and OVMF); OVMF leaves that
  line edge-triggered in ELCR, so the driver sets it level itself.
- No frame is touched with an interrupt in service, and nothing on
  the frame path allocates: the rings and buffers are 66 frames taken
  once, the state words in `.bss` read and written volatile under
  `sync.net()` (no `region`: the device's interrupt allocates nothing).
- A module `const` cannot be initialised from another module's on
  wolf 0.2.26 or 0.2.27 (wolf-lang#653, re-tested at px21a's pin): `net`'s feature mask spells
  `virtio.F_VERSION_1` out.
- Every kernel links `net`, `virtio` and `pci` (kernel/interrupts
  names the vector), as every kernel links the console and the
  speaker; none but kmain_net starts them, and the vector is 0 until
  then.
- The protocols allocate nothing either (px21): `arp`, `ip` and `icmp`
  take eleven frames once (one to compose in each, eight for the
  cache's queues) and keep words in `.bss`; an echo reply is made in
  the receive buffer and copied once into `ip`'s frame.
- What PAX sends is one datagram a frame, at most 1500 bytes, DF set;
  a fragment that arrives is dropped by name (`fragment`), and IP
  options are skipped on the way in (a source route is refused,
  `source-route`) and never sent.
- Not yet: TCP (px23); fragmentation and reassembly; ICMP errors
  other than protocol and port unreachable, and any use of the ones
  received; an address from anywhere but a kernel's constants
  (no DHCP); more than one echo waited for at a time; MSI-X; merged
  receive buffers, checksum and segmentation offload, the control
  queue (so the device's receive filter is whatever it starts as;
  `net` drops frames for other stations itself); link status; more
  than one device; a device removed.

## UDP and sockets (px22)

`kmain_sockets.lu` starts what `kmain_boreutils` and `kmain_net` start
between them and runs a run list of static Linux programs that open
AF_INET datagram sockets (`tests/mpx4-udp`, `user/net/`): the third
step toward M-PX4.

| module or file | what |
|---|---|
| `udp/` | RFC 768: `input` (from `netd`, for protocol 17: `short`, `length`, `checksum` — zero is "none made" — `port-zero`, then the socket that takes the datagram or `no-port`, or `full` when its queue has no room), the pseudo-header checksum, `send` (the caller's bytes behind a header in the module's frame, then `ip.send`), loopback (a datagram for the station's own address or 127/8 goes to the receiving side in the same call), 16 sockets in `boot/net.S`'s `pax_udp_socks` — local address and port, peer, receive timeout, a 65,536-byte ring in 16 frames taken at `open` and freed at `close` — which are the port table too (`bind`: `EADDRINUSE` for the same port on the same address or on every address; ephemeral ports 32768-60999, sequential from a start the time-stamp counter picks), counters by cause |
| `socket/` | the calls: `socket`, `bind`, `connect` (and AF_UNSPEC), `sendto`, `recvfrom` (`MSG_DONTWAIT`, `MSG_PEEK`, `MSG_TRUNC`; px104: `MSG_ERRQUEUE`, -EAGAIN, the error queue always empty), `getname` (both), `setsockopt` and `getsockopt` (`SO_RCVTIMEO_OLD`; `SO_TYPE`, `SO_ERROR`; px104: SOL_IP's `IP_RECVERR`, kept and read back), px104's `sendmmsg` (a vector of datagrams, each its iovecs gathered and sent as `sendto` sends one, its `msg_len` written; ancillary data refused by name) and FIONREAD on a datagram socket (`fionread`: the next datagram's length), what a C library's resolver asks; px127's `recvmsg` on a datagram socket (the datagram scattered over the iovecs, the sender cut to `msg_namelen`, which then says 16, `msg_controllen` 0, `msg_flags` MSG_TRUNC for a short buffer; recvfrom's flags and waits; a stream socket's refused by name), what musl's resolver reads its answers with, so a program `wolf build` makes on PAX finds a host; `no_connections` (`listen`, `accept`, `accept4`: -EOPNOTSUPP); `struct sockaddr_in` read and written through `uaccess`; each refusal's errno as Linux gave the witness, and the ones PAX names logged once a process (`why`, `detail`) |
| `files/` | kind `K_INET`: a descriptor on an open file whose node is `udp`'s socket number; the last close calls `udp.close`; `sock_kind`, `inet_open`, `inet_sock`, `nonblocking`; `open_files`, `pipes_held` for the books |
| `user/` | the dispatch (41-45, 49-52, 54, 55, 288; px104: 307, and `ioctl` FIONREAD on a datagram socket); `read` and `write` on a socket; a waiting receive parks through `sched.block_pipe_until` when the socket has a timeout |
| `sched/` | `block_pipe_until(f, tick)`: a pipe wait the timer ends too; `wait_down_to(n)`: `wait_all` for a kernel whose own threads never exit |
| `icmp/`, `ip/`, `netd/` | `unreachable` takes the code and says what it did; `TO_UDP`; protocol 17 to `udp.input`, and a port unreachable when it answers `NO_PORT` |
| `kmain_sockets.lu` | the run list, each command waited for with the processes it made, then its frames, its time by the time-stamp counter and the books (heap, frames, open files, pipes, sockets, datagrams waiting); the counters; halt |

- The layering is one-way because wolf refuses an import cycle (E0303,
  tested by px22): `socket` → `files` → `udp` → `ip` → `arp` → `net`,
  and `netd` above them all makes the calls between siblings (`udp`'s
  answer, then `icmp`).
- Locks: `sync.udp()` before `sync.ip()` before `sync.arp()` before
  `sync.net()`. A system call runs with IF clear and calls `udp.send`,
  which reaches `net.send`, on its own kernel stack; nothing on that
  path switches.
- A socket's queue is the only place a received datagram is kept: it
  is copied out of `netd`'s receive buffer (or the sender's bytes, over
  loopback) into the ring, 8 bytes of head and the data rounded up to
  8; one that does not fit is dropped whole (`full`). Nothing here
  allocates from the heap or opens a region.
- A receive with nothing queued answers `files.WAIT`. A datagram arriving
  in `udp.push` calls `sched.wake_other` so the receive can try again.
  Its own deadline also ends the wait.
- Not yet: `sendmsg`, `shutdown`; `poll`, `select`, `epoll`;
  any option but the three; a datagram over 1472 bytes (nothing
  fragments) or to a broadcast address; an ICMP error delivered to a
  socket (a connected socket never sees ECONNREFUSED); loopback below
  UDP (`icmp.ping` to the station's own address, and TCP's); a socket
  of any other family or type.

## TCP (px23)

`kmain_sockets.lu` also starts `kernel/tcp` and runs static Linux
programs that open AF_INET stream sockets (`tests/mpx4-tcp`,
`user/net/tcp*`): the fourth step toward M-PX4.

| module or file | what |
|---|---|
| `tcp/` | RFC 9293. 64 control blocks of 128 words (`pax_tcp_conns`): a socket, a connection a listener holds, a connection its process closed that is still finishing. `input` (from `netd`, protocol 6): `short`, `header`, `checksum`, `broadcast`, `port-zero`, `option`, then the block, the time-wait entry or the listener the segment names, else a reset; §3.10.7.4's order for a connection (the window, a reset, a SYN, the acknowledgement, the data, the FIN). `output`: what the peer's window, the congestion window, Nagle and the silly-window rule allow. `tick` (from the clock, every 10 ms): the retransmission, persist and user timers, a closed block's end. The calls: `open`, `bind`, `listen`, `accept`, `connect`, `send`, `recv`, `shutdown`, `close`, the options. A time-wait table of 32,768 entries in 256 frames; the counters, eight lines |
| `ip/` | **loopback** (`send_from`, `loop_peek`, `loop_done`): a datagram for this station or 127/8 waits on 64 frames; `input` takes `looped`; `speak_tcp` (protocol 6 is `protocol` until `tcp.start`) |
| `netd/` | `deliver` (one datagram to its protocol) and `drain` (the loopback queue, IF clear a datagram); the clock turns every tick: `tcp.tick`, `arp.tick` every tenth, `drain` |
| `icmp/` | looped messages counted apart; a destination unreachable handed back (`ERROR`, `quoted`) for `tcp.unreached` |
| `udp/` | its own loopback gone: `send` always goes through `ip.send_from`; `input` takes `looped` |
| `socket/` | the stream forms of every call, `listen`, `accept` (and `accept4`'s two flags), `shutdown`, `stream_send` (a write waits until every byte is queued); `SO_REUSEADDR`, `TCP_NODELAY`, `TCP_SYNCNT`, `TCP_USER_TIMEOUT` |
| `files/` | kind `K_TCP`: a descriptor on an open file whose node is `tcp`'s block; the last close calls `tcp.close`; `tcp_open`; `ioctl(FIONBIO)` on a socket |
| `user/` | 43, 48, 50, 288; `netd.drain` after every call (and the call run again when it had answered "wait" and the drain delivered something); `EPIPE` on a stream socket to SIGPIPE |
| `sync/` | word 7, `tcp()`: the last of the eight |
| `kmain_sockets.lu` | `tcp.start` with a key from `process.random_word`; the kernel's echo to 127.0.0.1 and to its own address; after each command up to 30 s for closed connections to finish; `tcp blocks` and `time-wait` in the books |

- Layering: `socket` → `files` → `tcp` → `ip` → `arp` → `net`, beside
  `udp`; `netd` above them makes the calls between `ip`, `icmp`, `udp`
  and `tcp`. A module that sends to this machine never calls the
  receiving side: it returns, and whoever called it (`kernel/user`
  after a system call, the clock, `netd` after a frame) drains the
  loopback queue.
- Locks: `sync.tcp()` before `sync.ip()` before `sync.arp()` before
  `sync.net()`; never with `sync.udp()`. One lock for all of TCP. The
  eight lock words are all taken now.
- A connection's two rings are its only buffers: 16 frames each, taken
  at `establish` (or at `connect`) and given back by `free_block` (or
  when a block a descriptor still names has nothing left to read).
  Out-of-order bytes go straight into the receive ring where they
  belong; four intervals say which are there.
- Waiting is px17's: a call answers `files.WAIT`, `kernel/tcp` calls
  `sched.wake_pipes` on every change, and the call runs again. A
  `connect` in flight is marked on its block (`F_CONNECTING`) so the
  call run again finds its handshake and not a second one.
- Not yet (px23; `poll`, `epoll` and `eventfd` are px24's, below, and
  threads and `futex` px26's): `select`; `sendmsg`,
  `recvmsg` (refused by name on a stream socket; px127 serves it on a
  datagram socket); `SO_LINGER`, `SO_KEEPALIVE`, `SO_RCVBUF`/`SO_SNDBUF`,
  `SO_RCVTIMEO` on a stream, `TCP_CORK`, `MSG_WAITALL`, `MSG_OOB`;
  window scaling, SACK, timestamps and PAWS, NewReno's partial-ACK
  rule, a delayed ACK, path MTU discovery, keep-alives; an ICMP error
  delivered to a UDP socket; more than 256 control blocks or a listen
  queue past 129 (64 and 33 before px24); a closed connection whose peer acknowledges and never
  opens its window stays until the peer goes.
## The DHCP client and Intel's controllers (px89)

With `/etc/pax-net` saying `dhcp` (optionally ` wait=<s>`), kmain_sockets
and kmain_session take the station's address from a DHCP server instead
of the fixed 10.0.2.15; with no such file nothing changes. With no virtio
network device, kernel/net drives QEMU's 82576 (`-device igb`) or an
Intel I225/I226 through kernel/gbe (`tests/mpx4-dhcp`, `tests/mpx4-igb`).

| module or file | what |
|---|---|
| `dhcp/` | RFC 2131's client in the kernel (R-px89-2: PAX has no interface-configuration ABI a program could use): INIT, SELECTING, REQUESTING, BOUND, RENEWING, REBINDING; retransmission at 4 s doubled to 64 s, ±1 s; T1 renewal unicast to the server, T2 rebinding broadcast, half the time left and never under 60 s between tries; a NAK or the lease's end back to INIT with the address, the route and the servers withdrawn. One 300-byte message shape (`tools/pcap-dhcp` holds it byte for byte). Its thread, `pax_dhcpd`, turns every tick; every state change is a `dhcp:` line stamped from its start. Writes `/etc/resolv.conf` (a `nameserver` line per server, three at most) and `/var/lib/dhcp/pax.lease` (the lease as a program reads it, and whether the router answered the kernel's echo). `from_file`, `start`, `claims`/`input` (kernel/netd's), `wait_bound`, `echo_router`, `counters` |
| `gbe/` | Intel's gigabit controllers on the 82576/I210 programming model (R-px89-1): CTRL.RST, RAL0/RAH0 with AV, CTRL.SLU, one receive ring of 64 advanced one-buffer descriptors and one transmit ring of 64 legacy descriptors, 2048-byte buffers, 66 frames. The 82576 (QEMU's igb): its PHY told to auto-negotiate again through MDIC when the link has not come in 1 s, and its receive interrupt as MSI-X vector 0 (GPIE.Multiple_MSIX, IVAR0, EIMS; the table entry in BAR3) to kernel/net's vector 83: QEMU's igb raises no INTx and sends no MSI (black box). The I225: no PHY register, polled every tick by the network's clock (`netpoll` on the command line polls the 82576 too). The I225-only paths (the ids, the reset's wait, the link wait, the speed's raw bits, the polled path) are named in the module. `dump` prints the registers it programmed, read back |
| `net/` | (px89) the frame interface dispatched to kernel/gbe when there is no virtio device; `poll`, `polled`; the last `report` line names the 82576's MSI-X vector or why the controller is polled |
| `netd/` | (px89) UDP from 67 to 68 to kernel/dhcp while it runs; the clock asks a polled controller every tick |
| `ip/`, `arp/` | (px89) `configure` and `set_ip`: the address, netmask and gateway changed at run time (0.0.0.0 while no lease is held) |
| `udp/` | (px89) `checksum` public |
| `../boot/net.S` | (px89) `pax_gbe_state` (256 words), `pax_dhcp_state` (128) |
| `kmain_sockets.lu`, `kmain_session.lu` | (px89) `/etc/pax-net` read, the client started, the list run after the first lease (or the wait); the loopback line counts its own pings' frames; kmain_session attaches the USB disks after xHCI's first pass as kmain_console does (the metal stick writes its record to itself) |

- Locks: kernel/dhcp has no lock word of its own (the eight are taken); its
  words change with IF clear, and it calls kernel/ip, kernel/arp and
  kernel/tree with nothing of theirs held. kernel/gbe's words change under
  kernel/net's lock.
- Not yet: DHCPDECLINE after an ARP probe, DHCPRELEASE, INIT-REBOOT,
  INFORM, a relay's giaddr; more than one interface; an interrupt for the
  I225 (it is polled), the I225's PHY registers, checksum and
  segmentation offload, more than one queue each way; a name resolver
  (wolf-lang#831).


## The console's network (px105)

`kmain_console`, the kernel every shipped image boots, starts the network as
kmain_session does, with bounds of its own (`tests/mpx4-console-net`), and
`/etc/pax-net` gains a static address. With no device, no file and no
`quiet` the console's other lines are what they were; the network's own
lines come before the identity line, and its books at the end only when it
carried anything.

| module or file | what |
|---|---|
| `kmain_console.lu` | after the PCI scan: kernel/net's device (none with `nonet` on the command line), kernel/arp, ip, icmp, udp and tcp as 10.0.2.15/24 gateway 10.0.2.2, their lines (udp's and tcp's by `report_unnumbered`: the ephemeral start, random each boot, named and not printed, so the transcript reads the same every boot), the network clock thread always and the receiving thread with a device, both counted among the kernel threads a run does not wait for; after the disk is mounted, `/etc/pax-net` (the client and its thread, or the static address); before the identity line, the waits (the first lease at most `wait=`, none when the device has no link; the router's or gateway's echo, 3 s), the loopback line and `net: the console waited <w> ms for the network (bound <b> ms: device <d>, lease <l>, echo <e>)`; each run waits up to 30 s for a closing connection's FIN, as kmain_session's does; `network:` books and kernel/dhcp's counters at the end, each only when there is something to count |
| `dhcp/` | the static line (`static_asked`, `take_static`: kernel/ip, kernel/arp, /etc/resolv.conf, `net: static …` and kernel/ip's line; `echo_gateway`); a malformed static line is one `net: /etc/pax-net: <why>` line and the fixed address; under `quiet` the routine lines (the sent messages, OFFER, ACK, a renewal's `bound`) are not printed (R-px105-3); `echo_of`, the router's and the gateway's echo alike |
| `gbe/`, `net/` | `link()`: STATUS.LU read at the call (virtio-net, which negotiates no link status, always has one); `net.intel()`, for the console's bound |
| `kmain_session.lu`, `kmain_sockets.lu` | the static line too, and the gateway's echo |

- The bound: an Intel controller's start is at most 12 s (kernel/gbe's
  reset, address and 10 s link waits), virtio-net's 1 s, 10 ms without a
  device (the PCI table searched and one line), none with `nonet`; the
  lease wait the file's `wait=`; the echo 3 s. QEMU's igb shows
  no link when the monitor sets its link down once the firmware runs
  (`notes/px105/probe2.txt`).
- Not yet: the I225's own interrupt, a resolver (wolf-lang#831), DHCPRELEASE
  at the halt.
## Who a process is (px39)

The first lane of the users campaign (`notes/px39-the-credentials.md`,
ruling #75 in the planning repository). A process has an identity;
**nothing yet checks it** — no `open`, path walk, `kill`, `bind` or
`ioctl` asks who the caller is. `tests/mpx5-users` holds the ids and
the id calls to a real Linux's recorded answers, as root and as a user.

| module or file | what |
|---|---|
| `cred/` | the record, 42 words of the process area (words 160 to 201): four user ids and four group ids (real, effective, saved, file-system), the count and the sorted list of supplementary groups (32 at most, ruling R4), one word for "not dumpable"; all zero is root with no group, so no start path changes. `setid`, `setre`, `setres`, `setfs` (the rules of `setuid`, `setreuid`, `setresuid`, `setfsuid` and their group twins, privilege the effective USER id), `getres`, `getgroups`, `setgroups` (more than 32 refused by name, -EINVAL), `at_secure` (AT_SECURE), `exec` (saved and file-system ids become the effective ids; nothing raised), `dumpable`, `cap` (the masks `/proc/<pid>/status` prints) |
| `user/` | the dispatch's `id_calls` (102, 104 to 108, 113 to 120, 122, 123); `prctl`'s PR_GET_DUMPABLE, PR_GET_KEEPCAPS, PR_GET_SECUREBITS, PR_GET_NO_NEW_PRIVS |
| `process/` | `build_stack` writes AT_UID, AT_EUID, AT_GID, AT_EGID and AT_SECURE from the caller's record; `execve` calls `cred.exec` at its point of no return |
| `procfs/` | `status`'s `Uid`, `Gid`, `Groups` and five `Cap*` lines from the record; `/proc/self/setgroups` and `/proc/<pid>/setgroups` (`allow`) |

- kernel/sched is not touched: it already copies the process area
  whole for a fork's and a vfork's child, keeps it over `execve` and
  gives a process's threads their leader's. So ids are a process's on
  PAX; Linux keeps them per thread (a named difference).
- What is not there: any permission check; `capget` and `capset`
  (-ENOSYS, R9); more than 32 groups; per-thread ids. (Set-ID execution
  and `PR_SET_NO_NEW_PRIVS` came with px103, below; `PR_SET_DUMPABLE` with px50.)

## Who a file belongs to (px42)

The second lane of the users campaign (`notes/px42-the-owners.md`).
A file has an owner and a group, stored, stamped, changed, reported
and carried by an image. **Still nothing checks them** on `open`,
`execve`, a path walk, a signal or a device: the one rule about who
asks is `chown`'s own. The campaign's ruled claim, when its checks
exist, is "enforced for honest programs; not a boundary against an
attacker"; this lane enforces nothing but that one rule.

| module or file | what |
|---|---|
| `tree/` | an inode's sixteenth word is its owner's user id (low 32 bits) and its group's id (high 32): `uid`, `gid`. The inode is the 128 bytes it was (32 a frame, 16,384 at most): the free list's link, the only use the sixteenth word had, lives in a free record's birth-time word. `create`, `mkdir`, `symlink`, `mksock` take the ids to stamp; `chown` (px36's `owned`) sets them, moves ctime and takes a regular file's set-user-ID bit, and its set-group-ID bit when the file is group-executable or the caller is outside its group; `adopt` gives an inode the archive entry's uid and gid |
| `files/` | `stamp`: a new name is its maker's **file-system** user id and group id, or the directory's group under a set-group-ID directory (which a new directory there inherits; `file_perm`: a file made group-executable with S_ISGID there by one outside the group loses the bit). `mkdirat` keeps a sticky bit and never takes S_ISGID from its caller. `fchownat` (92, 93, 94, 260): any id for file-system user id 0; for anyone else Linux's rule, measured (its doc comment). `put_stat`/`put_statx` write uid and gid (`n_owner`): an inode's own, a `/proc` node's by `procfs.owner`, 0 for `/dev`, a pipe and a socket |
| `procfs/` | `owner`: `/proc/<pid>` is its process's effective ids; its files too while the process is dumpable, root's once it is not |
| `cred/` | `in_list` is public |
| `initramfs/` | `uid`, `gid` (the header's third and fourth fields) |
| `tools/mkinitramfs` | `/PATH=FILE:MODE:UID:GID` and a directory entry `/PATH/:MODE:UID:GID`; without an owner the archive is the bytes it was |

- What is not there: every check but `chown`'s (px43 adds the file
  checks); an owner for a pipe or a socket (`fstat` says 0:0; Linux says the
  maker's ids; px43 gives pipes, socketpairs and AF_UNIX sockets theirs); a `chown` of `/dev` or `/proc` (refused by name,
  -EROFS); `O_TMPFILE`.

## Who may signal whom, and what only root may do (px45)

The fifth lane of the users campaign (`notes/px45-the-processes.md`):
the rules on **processes and root's things**. Root for signals and
privilege is effective user id 0 (`cred.privileged`, ruling #75 R9);
root for files stays file-system user id 0 (`files.may`). The ruled
claim stands: **enforced for honest programs; not a boundary against
an attacker**.

| module or file | what |
|---|---|
| `signal/` | `may_signal`, the one rule: privileged, or the sender's real or effective user id is the target's real or saved one, or SIGCONT (PAX's one session held every process; px48: within the sender's session); else -EPERM. `kill` of a pid, `tgkill` and `tkill` of the thread's process, and each process `kill(-1)`, `kill(0)` and a group reach ask it (`kill(-1)` answers 0 when any other process exists, a group 0 when one was signalled). A zombie answers by the rule and takes nothing. siginfo's `si_uid` is the sender's real user id (a child's for SIGCHLD); what the kernel raises asks nothing |
| `sched/` | an origin word carries the real user id (`sig_info`, `info_parts`; the pid in 21 bits); a process that has ended for its parent is a zombie from its end (`ended`), not from the next `reap` |
| `cred/` | `privileged` is public: the one test for root's things |
| `socket/` | `bind` of a port from 1 to 1023 by the unprivileged: -EACCES, before whether it is taken; a raw socket -EPERM to a user; SO_PEERCRED on every socket (`files.peercred`) |
| `files/` | `/dev`'s devices with devtmpfs's modes and owners (0:0; `null`, `zero`, `full`, `random`, `urandom`, `tty` 0666; `console`, `tty0`, `ttyS0`, `dsp` 0600), checked by `may` on `open` and `access` (`checked`); `/dev/zero` and `/dev/full` read zeros, `/dev/full` takes no write (-ENOSPC), `/dev/random` and `/dev/urandom` are `getrandom`'s; `/proc/<pid>/environ` and `fd/` guarded as `ptrace(2)`'s read mode (`may_read_of`: the mode, then the process itself, the privileged, or the file-system ids equal to all of the target's while it is dumpable); `fd/` lists the descriptors (its links are not followed: named); `peercred` (a socketpair's maker, a listener's own at `listen`, a connected end's peer, else pid 0 and ids -1); `chroot_dir`, `path_found` |
| `unix/` | 34 words a socket (32 before): SO_PEERCRED's pid and ids (`cred`, `set_cred`, `copy_cred`) |
| `procfs/` | `/proc/<pid>/cmdline` and `environ` (the program's strings as they are now in its memory, at most a page), `fd/`; `/proc/self/cmdline`, `environ`; `/proc/sys/net/ipv4/ip_unprivileged_port_start` `1024`; a zombie's files root's, its `cmdline` empty, its `environ` -ESRCH to read |
| `process/` | `setpriority`, `getpriority` (PRIO_PROCESS; a nice value lowered only by the privileged, another's changed by its real or effective user id); `sched_setscheduler`, `sched_getscheduler` (real-time policies the privileged's); both kept and reported, the scheduler unchanged (named drift); `root_call`: `chroot`, `reboot`, `sethostname`, `setdomainname`, `settimeofday`, `clock_settime`, `mount`, `umount2` refused to a user as Linux refuses (-EPERM, after the path where Linux asks it first), refused by name for root (PAX keeps no such state), `chroot("/")` 0 |
| `console/` | `controlling`: the console is every process's controlling terminal (one session), so the speaker's ioctls, Linux's for the privileged and a terminal's own session, are anyone's on a console descriptor (px48: the caller's own controlling terminal, by sessions) |
| `user/` | the dispatch of 140, 141, 144, 145, 161, 164 to 166, 169 to 171, 227; `mknod` of a device -EPERM to a user (root's still refused by name) |

- What is not there: job control, sessions and process groups (every
  process is in PAX's one session and one group: `kill(0)` and a
  negative group are every process, each by the rule; px48 adds them);
  a raw socket,
  `mknod` of any node, a FIFO; limits (`prlimit64` as before);
  capabilities (root is effective user id 0 and nothing finer); a root
  directory that is not the tree's; the time, the host name and file
  systems set by root (refused by name); `/proc/<pid>`'s `stat`,
  `maps`, `mem`, `auxv`, `io`, `limits` and its `exe`, `cwd`, `root`
  links; `/dev/mem`, `/dev/kmsg`, `/dev/ptmx`; what `/dev/std*`
  reopens keeps its answer; a priority or a policy that changes how
  PAX schedules.

## Numbered text terminals

The first line keeps the boot console and its serial port. For each additional open line `vterm/` keeps a state
frame, an input ring frame and two grids at the physical screen’s cell count. Each grid takes one frame per 512
cells, rounding up. At 160 by 50 cells a line takes 34 frames, or 136 KiB. There is only one physical front grid.
The terminal handle is pinned by its controlling session or an open file, never exposed as a device number.
Releasing the session retires that handle; an inherited descriptor then hangs up rather than following the name.

One line is on the screen, and the keyboard and pointer are its own; COM1 stays with the first line. Alt and a
function key, with Ctrl or without, puts another open line there (`console/`'s `go_to`, `screen/`'s `show_line`): taken
before a byte is made of it, on both keyboards. The shown line's parser words are the ones in `screen/`'s record;
the first line's wait in the shown line's own page. A key, a modifier or a button held across the switch belongs to
neither side until it is let go. A fault takes the first line's screen back. The other lines are root’s, mode 0600; neither
a display grant nor a forced takeover of an occupied terminal is available there. They answer cursor queries
through their own line discipline. Numbered nodes use major 4 and their line number before the serial range,
then major 60 with the same minor so tty64 is not ttyS0.

## Job control (px48)

Process groups, sessions and the controlling terminal, as Linux keeps
them, measured black-box (`notes/px48-job-control.md`): by px48's probe
(`user/elf/jobs.c`) and a typed job-control session in Ubuntu's static
busybox `sh -i`, each as root and as a user, against real root's
recordings (kasumi's kernel under QEMU, the program on a pseudo-terminal
as its session leader) and a container's for the user's.

| module or file | what |
|---|---|
| `sched/` | a leader's `pgid`, `sid`, `ctty`, `execd`, `stopped`, `wstop`, `wcont` (a fork's child takes the first three, `execve` sets `execd`); the console's session and foreground group (`S_TTY_SID`, `S_TTY_PGRP`); a process the kernel starts leads a session and a group and takes the console when it is a terminal and free (named: Linux's init is in session 0 with none); `setpgid`, `setsid`, `group_exists`, `member_after`, `take_tty` (TIOCSCTTY: a session leader with none, or a steal by the privileged with arg 1: the old foreground group hears SIGHUP and SIGCONT), `drop_tty` (TIOCNOTTY), `open_tty`; **stops**: a stop signal at its default stops the process when it is sent (`job_signal`; a blocked one when it is taken), a STOPPED thread is parked when dequeued or on its way to ring 3 (`park_current`), SIGCONT continues whatever its action and discards a pending stop, a stop discards a pending SIGCONT, SIGKILL readies a stopped process; the parent is told (SIGCHLD with CLD_STOPPED or CLD_CONTINUED unless SA_NOCLDSTOP, `wait_find`'s W_STOPPED and W_CONTINUED); SIGTSTP, SIGTTIN and SIGTTOU to an orphaned group are discarded; **hangup**: a controlling process's end sends its terminal's foreground group SIGHUP and frees the console; an end that orphans a group with a stopped member sends it SIGHUP and SIGCONT (`orphaned_but`); **ends** (pax#1112): SIGCHLD for an end is sent once a wait would find it, at the end (`announce_end`) or, while another processor is still on the process, by the switch that takes its last thread off one (`tell_ends`); `rt_sigsuspend` (`suspend_current`, SUSPEND, W_SUSPEND); the origin word's kind four bits, its pid twenty |
| `signal/` | `kill(0)` the caller's group, `kill(-g)` group g's members (a zombie one), -ESRCH with none, each by `may_signal`; SIGCONT within a session to anyone, across sessions by the rule; the console's keys for its foreground group only; a stop taken (`stop_self`) and parking in `on_return`; CLD_STOPPED and CLD_CONTINUED in siginfo; a handler run from `rt_sigsuspend` restores its mask at `rt_sigreturn` |
| `process/` | `setpgid` (109), `getpgrp` (111), `setsid` (112), `getpgid` (121), `getsid` (124); `wait4` by pid, -1, 0 and -pgid with WUNTRACED (`(sig << 8) \| 0x7f`) and WCONTINUED (`0xffff`); `waitid` P_PGID (0 the caller's), WSTOPPED, WCONTINUED, WNOWAIT |
| `console/` | TIOCSCTTY, TIOCNOTTY, TIOCGPGRP, TIOCSPGRP, TIOCGSID; `job`: a background reader is sent SIGTTIN (or told -EIO when it blocks or ignores it or its group is orphaned), a background writer under TOSTOP SIGTTOU (one that blocks or ignores it writes), a background setting (TCSETS*, TIOCSPGRP) SIGTTOU; `JOB_STOP` runs the call again once continued; SIGWINCH for the foreground group on a new size; `controlling` is the caller's own; VMIN above 0 waits for its bytes and VTIME then times the gap after the last byte (pax#66) |
| `files/` | `/dev/tty` -ENXIO to a process with no controlling terminal; a session leader with none that opens the console (no O_NOCTTY) takes it; a read of the console asks `console.job` first |
| `user/` | the five group calls, `rt_sigsuspend` (130), the console's background write rule, `JOB_STOP`'s rewind |
| `procfs/` | `/proc/<pid>/stat`, `/proc/self/stat` and `/proc/<pid>/task/<tid>/stat` have 52 fields. `num_threads` (and `status`' `Threads`) counts a leader that has ended until it is waited for, so an ended process has one thread (`members`). Process rows show the leader's state and all the group's CPU time, including exited threads but not children. Task rows carry the thread's own name, state, birth and CPU time. `status` uses the same state rule. Normal priority is 20 plus the stored nice; this does not change scheduling. `status`' `VmSize` and field 23 are the address space, reserved and not yet touched included; `RssFile`, `RssShmem` and `RssAnon` divide the present pages (`vm.sizes`: from the reservations and records when the file is read, nothing counted as pages are mapped). A mapping of a file in memory is `RssShmem`. |
| `../boot/sched.S` | 400 bytes of the 512-byte thread record; `pax_sched_state` 32 words |

User and system times use `getrusage`'s counters in 100 Hz ticks. System
time counts system calls. Neither clock runs across a disk wait that gives
up the kernel lock. On another processor the snapshot can trail a running
thread by one delivered local tick. A delayed timer interrupt rules out a
wall-clock bound. The kernel snapshots these files at open; reopen to
sample again.

- What is not there: a second terminal (no pseudo-terminal: the
  console is PAX's one tty); the hangup of a terminal's open files
  (Linux's own `vhangup`; a controlling process's end only frees the
  terminal and sends SIGHUP, which is what Linux was measured to do
  there); TIOCCONS, TIOCEXCL, TIOCOUTQ; PRIO_PGRP and PRIO_USER
  (refused by name, as before). px49 adds `pause`, TIOCSTI, `tcflush`,
  `tcdrain` and `tcsendbreak`, and the background rule for `sendfile`
  and `splice` (below).

## The small gaps (px49)

Nine small gaps, each measured black-box against Linux as root and as a
user (`notes/px49-the-small-gaps.md`), by px49's probe
(`user/elf/gaps.c`, `tests/mpx5-jobs`' gaps image on kmain_session)
against real root's recordings and a container's, and by a row each in
`user/elf/tree.c` (`tests/mpx3-tree`) and `user/elf/procs.c`
(`tests/mpx3-shell`).

| module | what |
|---|---|
| `user/` | `pause` (34, pax#73): `rt_sigsuspend` with the caller's own mask |
| `sched/`, `signal/` | `resuspend` (pax#75): a thread that comes back to ring 3 from `rt_sigsuspend` or `pause` with no handler run for it (a stop at its default and a continue, or a process signal another thread took first) waits again, its masks kept |
| `console/` | TCFLSH (pax#74: TCIFLUSH and TCIOFLUSH discard what was typed and not read, TCOFLUSH has nothing to discard, another -EINVAL), TCSBRK (`tcdrain` and `tcsendbreak`: 0, no break put on COM1), each after the background rule (SIGTTOU, measured); TIOCSTI (a byte put in the input as if typed, by the line discipline): `dev.tty.legacy_tiocsti` is 0, fixed, so -EIO to anyone not privileged before anything else, -EFAULT for a bad pointer, and the privileged may put a byte in a terminal that is not theirs |
| `files/` | `sendfile` and `splice` to the console ask `console.job(J_WRITE)` (pax#76: a background group's write under TOSTOP is SIGTTOU's); an AF_INET datagram socket's, a TCP socket's and an accepted end's `fstat` owner is its maker's file-system ids, the acceptor's for an accepted end (pax#58: the open file's word 7, `O_OWNER`; an eventfd and an epoll object stay 0:0, as Linux's anonymous inode, measured); `faccessat2` takes AT_SYMLINK_NOFOLLOW (a last link asked itself, 0777) and AT_EMPTY_PATH (pax#60); `fallocate` serves FALLOC_FL_KEEP_SIZE and FALLOC_FL_PUNCH_HOLE with it, each taking the set-ID bits as a write does, and answers every other mode -EOPNOTSUPP as tmpfs does (pax#63, no longer refused by name); `unlink` of a name in a directory of the tree that is no inode of it (`/dev`, `/proc`, `/sys`) asks the directory's write and search before -EISDIR (pax#70) |
| `tree/` | `punch`: a range inside a file's size reads as zero (the frames under it kept, zeroed: `st_blocks` is not tmpfs's after a punch, named) |

- What is not there: a break on COM1 (`tcsendbreak` answers 0 at once,
  as Linux's pseudo-terminal did); a key put in by TIOCSTI that raises
  a signal raises it at the next interrupt; `/proc/self/fd` links (a
  lookup of an entry is -ENOENT, so boreutils' `cat` cannot tell an
  input that is its output on PAX and `cat f >> f` copies without end:
  `notes/px49/cat-dark-*.txt`; px50 serves them, below).

## The descriptor table in /proc (px50)

pax#78, #80 and #79, measured black-box against Linux as root and as a
user (`notes/px50-the-fd-table.md`) by px50's probe (`user/elf/fdtab.c`,
`tests/mpx5-jobs`' fds image on kmain_session) against real root's
recordings and a container's, and by boreutils' `cat` with its input
its output in two typed sessions (`tests/mpx3-tree`'s shell-inout and
shell-inout-user).

| module | what |
|---|---|
| `procfs/` | `/proc/<pid>/fdinfo` (0555, the process's effective ids whatever its dumpable state) and an entry per open descriptor (0444, the files' owner rule); `/proc/self/fd` and `/proc/self/fdinfo` are the reader's own, and `/proc/self` lists them; `fd/` is root's while the process is not dumpable and its ids again as a zombie; fdinfo's text (`fdinfo`: `pos`, `flags` in octal, `mnt_id`, `ino`; an eventfd's `eventfd-count` sixteen wide, `eventfd-id`, `eventfd-semaphore`; an AF_UNIX socket's `scm_fds`) |
| `files/` | a lookup in `fd/` and `fdinfo/` finds an open descriptor's entry (no sign, no leading zero); **an `fd/` entry is a magic link**: a walk follows it where it would follow a link, to the descriptor's own node, after `ptrace(2)`'s read mode (`may_trace`, px45's rule now shared), so `stat`, `statx`, `chdir` and a walk through a directory's entry reach the target; `open` through it reopens (a pipe's end as the end asked, by its owner and 0600; a socket -ENXIO; an eventfd or epoll object -EACCES or -ENXIO); `lstat` of an entry is a link of its access mode's bits (0500, 0300, 0700), 64 bytes, and `fd/` is as large as the descriptors open; `readlink` reads `fd_text` (a file's path from the directory it was opened in, held by the open file's words 5 and 6, renames followed; a removed name's `<path> (deleted)` kept by `mark_gone`; `pipe:[N]`, `socket:[N]`, `anon_inode:[eventfd]`, `anon_inode:[eventpoll]`; the console as `/dev/ttyS0`; `/proc/self/…` as `/proc/<pid>/…`); a process enters its own `fd/` and `fdinfo/` whatever their owner, and a lookup in another's asks the read mode; `stat` of `/dev/stdin`, `stdout`, `stderr` answers the descriptor's node; `rmdir` and `rename` of `/proc` and `/sys` as of `/dev` (pax#80: -EACCES to a user, -EBUSY to root; `rename("/proc", "/proc")` 0), and nothing is removed in them (-EPERM) |
| `cred/`, `user/` | `prctl(PR_SET_DUMPABLE, 0 or 1)` |

- What is not there: the name a file was opened by when the directory
  it was opened in has another name for it (a second hard link in the
  same directory reads as the first); the `fdinfo` lines of descriptors PAX has no kind for (inotify, signalfd,
  timerfd); a TCP socket's fdinfo past the four lines (not asked of
  Linux).

## The small fixes (px52)

pax#82 and #83, measured black-box against Linux as root and as a user
(`notes/px52-the-small-fixes.md`): `user/net/evprobe.c`'s EFD_SEMAPHORE
rows (`tests/mpx4-ready`, held to the same binary on Linux), and
`user/elf/fdtab.c`'s semaphore fdinfo and N rows (`tests/mpx5-jobs`'
fds image, held to real root's guest and a container), and the
shell-inout sessions' `/dev/std*` lines (`tests/mpx3-tree`).

| module | what |
|---|---|
| `event/` | a counter may be a semaphore (`ev_new`'s `sem`, the use word 2; `ev_semaphore`): `ev_take` takes 1 of it and leaves the rest |
| `ready/` | `eventfd2` takes EFD_SEMAPHORE (refusal 103 retired); the descriptor's status flags are O_RDWR and O_NONBLOCK alone, never EFD_SEMAPHORE's bit (it is O_WRONLY's number) |
| `procfs/` | fdinfo's `eventfd-semaphore: 1` for a semaphore |
| `files/` | `/dev/stdin`, `/dev/stdout`, `/dev/stderr` are symbolic links to `/proc/self/fd/0`, `1`, `2` (`is_link_node`, `link_bytes`, `link_target`: 0777, root's, 15 bytes, `DT_LNK`, inodes 0x1a to 0x1c): a walk rewrites the path to the target as for the tree's links (one link against the 40, then px50's magic link), so `stat`, `open` and a walk through one are `/proc/self/fd/N`'s with its rules (a file by its mode, a socket -ENXIO, a closed descriptor -ENOENT); `readlink` reads the target, `lstat` and `statx` with AT_SYMLINK_NOFOLLOW the link, O_NOFOLLOW -ELOOP. px17's reopen of descriptor N and px50's `std_target` are gone |

- What is not there: `/dev/fd` (a link to `/proc/self/fd` on Linux
  beside the three; not asked for; px55 serves it, below); root removing or renaming one (Linux's
  root may; on PAX nothing in `/dev` is made, removed or renamed, and
  this lane did not ask).

## The small fixes, two (px55)

pax#88, #93 and #94, measured black-box against Linux as root and as a
user (`notes/px55-the-small-fixes-two.md`): `user/elf/fdtab.c`'s
`/dev/fd` rows (`tests/mpx5-jobs`' fds image, held to real root's guest
and a container), and `user/elf/tree.c`'s `proc:` section
(`tests/mpx3-tree`: the layout held to a container, PAX's values to
`tests/mpx3-tree.d/proc.pax`; Linux's boot values measured on real root's
guest).

| module | what |
|---|---|
| `files/` | `/dev/fd` is a symbolic link to `/proc/self/fd` (`T_STD`'s fourth node, `FD_LINK`: 0777, root's, 13 bytes, `DT_LNK`, inode 0x1d, listed after `stderr`), so `/dev/fd/N` is the caller's descriptor N by the walk and px50's magic link; `/proc/self/limits`, `/proc/<pid>/limits` and `/proc/sys/kernel` are found by name (the fixed entries are `procfs.fixed`'s) |
| `procfs/` | `rlimit`, PAX's one table of resource limits (the stack's 1048576 both, 1 MiB since px82, the descriptors' 1024 both, the core file's soft 0 and hard unlimited, every other unlimited); `/proc/self/limits` and `/proc/<pid>/limits` print it in Linux's layout (a header, each name in 25 columns and a blank, each value in 20 and a blank, the units in 10, none for the two priorities; 0444, the process's); `/proc/sys/kernel` (0555) holds `core_pattern` alone: `core`, root's 0644 |
| `user/` | `prlimit64` answers from `procfs.rlimit` (pax#93: `RLIMIT_CORE` soft 0, hard unlimited, as Linux boots: PAX writes no core and sets no wait status's core bit); a set is still -EPERM |

- What is not there: the rest of Linux's `/proc/sys/kernel`; a write to
  `core_pattern` (not asked); any limit set (`prlimit64`'s set and
  `setrlimit` stay -EPERM); `RLIMIT_NICE` and `RLIMIT_RTPRIO` answer
  unlimited while `setpriority` and `sched_setscheduler` act as Linux's
  boot limit of 0 does (px45: named, to file).

## Exec from the tree, and `#!` (px56)

pax#95 and #96, measured black-box against Linux 7.2.8 as root and as a
user (`notes/px56-exec-from-the-tree.md`): `user/elf/execs.c`'s rows and
a typed pelt session with the maintainer's `./Script/greet.sh`
(`tests/mpx5-jobs`' execs image, J12, held to real root's guest and a
container). px27's limit is gone: **a program written, copied,
rewritten or unlinked while open since boot runs**, and a script runs
by its `#!` line or, with none, by the shell that gets ENOEXEC.

| module | what |
|---|---|
| `elf/` | every byte read through the tree (`tree.span`: an archive page in place, a written page's frame, a hole's zeros); the file an inode, its size `tree.bytes`. The archive's contiguous read is not kept as a fast case: measured against it (trunk's loader, 780 rounds), the tree's was no slower |
| `files/` | `exec_open` (execve's and execveat's file, and a `#!` line's interpreter from the working directory): the walk's answers, -ELOOP for a last link under AT_SYMLINK_NOFOLLOW, -EACCES for what is no regular file of the tree or has no execute bit for the caller's class, **-ETXTBSY while any open file has it for writing**, then an open file of its own (O_RDONLY and a private O_EXE bit, the directory it was found in recorded by px50's rules: the descriptor's own through an fd/ entry or AT_EMPTY_PATH); `exec_kernel` (a program the kernel starts: the path from the root, no mode asked); the process's program is that open file (`A_EXE`, `set_exe`): a fork shares it, a process's end lets it go, `/proc/self/exe` reads its path as an fd/ entry does (a rename followed, `<path> (deleted)`); while one runs, `open` for writing and `truncate` of its file are **-ETXTBSY** (after the class rule); `is_cloexec`, `exe_name` |
| `tree/` | a regular file's twelfth word (a directory's parent's, a socket's record's: no file used it) counts the programs running from it (`running`, `run_hold`, `run_release`); `is_regular`; `archive_entry` is gone |
| `process/` | `execve` (59) and **`execveat` (322)**: the file, then the filename (AT_EXECFN; `/dev/fd/<dirfd>/<path>` or `/dev/fd/<fd>` for execveat), then the vectors; **`#!`**: the first 256 bytes, the line ending at the first newline, else at the file's end, else cut at byte 255; blanks and tabs after `#!` skipped, the interpreter to the next blank, tab or NUL, the rest stripped at both ends ONE argument (its text to a NUL in it); `interp [arg] <path> argv[1]…`, argv[0] dropped; five scripts deep, a sixth -ELOOP; -ENOEXEC for no interpreter (but a short file with no newline, whose empty name is the working directory: -EACCES) and for an interpreter the cut ends; a script named by a close-on-exec descriptor -ENOENT. **-ENOEXEC with no `refused:` line** for a file with no ELF magic or shorter than an ELF header (Linux's own answer); the `refused:` lines stay for an ELF PAX does not run. The name is the filename's last component, 15 bytes (AT_EMPTY_PATH: the file's own name) |
| `sched/` | two words of the record hold a program's name when no archive memory does (`xname0`, `xname1`; `name` 0): copied by a fork and a thread; `set_self_xname`, `set_xname_of` |
| `user/` | execveat dispatched |

- What is not there: a mount's `noexec`; whether
  a program run without read permission is dumpable, argv NULL: not
  asked of Linux. (E2BIG: pax#718 below measures Linux's limits and
  takes them.)

## Set-ID execution (px103)

The first half of the users campaign's U8 (`notes/px103-set-id-and-sudo.md`;
ruling #75 R5, which kept the bits and honoured none, is amended): `execve`
honours the set-user-ID and set-group-ID bits as `execve(2)` and
`credentials(7)` say, and `PR_SET_NO_NEW_PRIVS` is real. Held to a real
Linux 7.2.4's recording of `user/elf/sid.c` (49 lines, every one), and to
`mpx5-users`' setid, ident and sig rows, which now include the honoured
ones. **Enforced for honest programs; not a boundary against an attacker**
(ruling R6): the kernel has never been fuzzed or audited and loads programs
at fixed addresses.

| module or file | what |
|---|---|
| `cred/` | `exec_ids(a, mode, owner, group, ignored)`: the effective user id becomes the file's owner when it is set-user-ID, the effective group id its group when it is set-group-ID **and group-executable** (a set-group-ID file with no group execute is no set-ID file), unless the program is on a `nosuid` mount (`ignored`) or the caller has no_new_privs; `at_secure(a, eu, eg)` asks the ids the program will have; `exec(a, eu, eg)` applies them, then makes the saved and file-system ids the effective ones, and leaves the process not dumpable when an id changed (or already differed). `no_new_privs` is bit 1 of the dumpable word, so a fork's child and an `execve` keep it, and nothing clears it |
| `process/` | `run_file` reads the mode, owner and group of the FINAL file (a script's own bits were passed over with the script; its interpreter's are honoured) after the loader accepts it, passes the ids to `build_stack` (AT_EUID, AT_EGID, AT_SECURE) and to `cred.exec` at the point of no return |
| `files/` | `exec_setid(o)`: the mode, owner, group and whether the directory the file was found in is on a `nosuid` mount |
| `tree/` | `nosuid_dir(d)`: a volume's directory by the mount that holds the volume, the memory's by the first mount root met going up |
| `user/` | `prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)`; any other argument is -EINVAL; `PR_GET_NO_NEW_PRIVS` answers it |
| `procfs/` | `NoNewPrivs` in `status` |

- A traced exec of a set-ID file (the tracer without privilege leaves the
  bits ignored) and an owner's `ptrace` attach to a process that ran one
  (refused: not dumpable) wait for px102's ptrace: `tests/mpx5-sudo` says
  `SKIP` by name until the base carries it. `cred.exec_ids`' `ignored` is
  where the first plugs in.
- Capabilities are not modelled: root is the effective user id 0 (R9), so a
  process whose saved set-user-ID is 0 reads Linux's full masks in `status`.

## yew on PAX: the census (px58)

What yew, the modal editor in wolf (`user/yew.pin`, `tools/mkyew`),
asks of a terminal, measured black-box on Linux under `strace -f` and
asked of PAX's console by a probe (`user/termwolf`), with the gap table
in `notes/px58-yew-on-pax.md` §D; `tests/mpx5-yew` holds each row (the
probe as root and as `pax`, the escape classes on the halted screen,
the keyboard's keys, yew's typed session) to the same binaries in a
container. yew draws, edits and saves on PAX's console as on Linux, byte
for byte over COM1.

| module | what |
|---|---|
| `console/` | the keyboard's cursor and editing block (the E0-prefixed set-1 arrows, Home, End, PgUp, PgDn, Insert, Delete) gives the sequences a Linux virtual terminal gives (`ESC [ A` to `ESC [ D`; `ESC [ 1 ~` Home, `2 ~` Insert, `3 ~` Delete, `4 ~` End, `5 ~` PgUp, `6 ~` PgDn), measured on kasumi's kernel's VT with the same keys sent through QEMU's monitor, each byte through the line discipline as if typed (`cursor_key`) |

- What is not there (px59's, "yew on PAX: the console"): the screen
  draws text, CR, LF and SGR 0 1 7 30–37 39 40–47 49 90–97 and nothing
  else yew writes
  (cursor position, the alternate screen, cursor visibility and shape,
  SGR 22 and 27, the bright backgrounds), so yew's frames are a smear on
  the framebuffer while the serial line carries every byte; no answer to
  DA1 or a cursor-position report (a Linux VT answers both); the
  modifiers on the cursor keys, the function keys, Alt. (px59 serves
  these: "The console for an editor", below.)

## The console for an editor (px59)

PAX's screen draws what an editor writes as a Linux VT draws it, and
its keyboard follows the VT for the keys below except shifted printable
Meta chords: each class was measured black-box on
kasumi's own kernel's VT under QEMU (`/dev/vcsa1` read after each case;
`notes/px59-the-console-for-an-editor.md`, `notes/px59/vt.rows` and
`vt2.rows`, two probes, each run twice), `tools/screen-ref` held to those
rows case by case and PAX's screen held to `tools/screen-ref` pixel for
pixel and, on the VT's own 80×25 grid, to the VT's cells directly
(`tests/mpx5-screen`).

| module | what |
|---|---|
| `screen/` | CUP HVP CUU CUD CUF CUB CNL CPL CHA HPA VPA; ED and EL in the current rendition; DECSC/DECRC; `?1049h/l` (the alternate screen: px59 kept it in the upper 16 bits of each 32-bit cell; since px70 it is a grid of its own; a scroll moves the active grid only; leaving redraws the main screen); `?25l/h`; DECSCUSR recorded (PAX's cursor stays a block); SGR 22 27, 100–107 (bright, R-px59-1), `38;5`/`48;5` by the VT's measured mapping (R-px59-3; since pax#118 in xterm's exact 256 colours); OSC to BEL or any ESC, `OSC P` and `OSC R`; BS at the margin clears the wrap and moves left (R-px59-5); a scrolled-in row blank in the current rendition; the answers DA1/`ESC Z` (`ESC [ ? 6 c`), DSR 5 (`ESC [ 0 n`), DSR 6 and `? 6` (`ESC [ r ; c R`) queued for the console (`answer`) |
| `console/` | the screen's answers typed into the input through the line discipline when the keyboard was the device last typed at, dropped and counted before any input and after COM1's (`answered`, R-px59-4); F1–F12 (`ESC [ [ A`–`E`, `ESC [ 17 ~`–`24 ~`), Shift+F1–F10 the VT's F11–F20, Ctrl+Fn plain, Alt or Shift+Ctrl with Fn nothing; the arrows `ESC [ 1 ; m X` (m = 1 + Shift + 2 Alt + 4 Ctrl; Alt alone on Left/Right nothing); the editing block unmodified (Shift+PgUp/PgDn nothing); left Alt sends ESC before a printable character, including its shifted form with Shift; Ctrl, AltGr and nonprintable combinations keep their existing behavior |
| `user/` | a console `write` hands the screen's answers to the console before it returns (`console.answered`), waking a waiting reader |
| `../boot/limine-vt.conf` | Limine asked for 640×400, the VT's 80×25 grid (the BIOS gives it; OVMF does not) |

- Dropped at px59, measured (the VT drew them, PAX did not): SGR 2 3 4
  5 21, `38;2`/`48;2`, the SGR colon form, ICH DCH ECH IL DL DECSTBM, a
  CSI of 9 to 16 parameters, OSC P's palette, the keypad without NumLock,
  Alt with the keypad, AltGr's hex entry. None was yew's or pelt's
  (px58's census). px70 serves the renditions (2 3 4 21 as the VGA VT's
  colours 8, 2 and cyan; 5 recorded, drawn steady), the colon form, the
  editing and margin sequences, sixteen parameters and OSC P and R.
  PAX draws `38;2`/`48;2` and `38;5`/`48;5` in their exact colours,
  where the VT draws the nearest of its 16 ("24-bit colour on the
  console" below).
- The answers are not typed before anyone types, nor after COM1 input:
  a serial terminal answers for itself (R-px59-4).

## grep is scent: the archive's links (px64)

scent, grep in wolf (`user/scent.pin`, `tools/mkscent`), runs as
`/bin/grep`, a symbolic link the image's archive carries
(`notes/px64-scent-on-pax.md`, `tests/mpx5-scent`). The 27 calls it makes
by name on Linux (`notes/px64/census.out`, strace) are all served, but
`set_robust_list` and `rseq` (-ENOSYS, as for every glibc program); the
one kernel change is the link.

| module | what |
|---|---|
| `tree/` | `adopt` makes an archive entry of cpio's link type (mode 0120000, the target its data, 1 to 4095 bytes) a link of the tree as `symlink` makes one (`S_IFLNK|0777`, the target copied into a frame, the entry's owner and time); another length is left out, as a device or a FIFO still is |

- What is not there: an archive's hard links (an entry with a link
  count over one is still a file of its own, as before); its devices and
  FIFOs.

## Who may name, change and keep (px44)

The fourth lane of the users campaign (`notes/px44-the-names.md`). The
rules on **names and metadata**, each by px43's one class rule (`may`)
and px42's group test (`member`), with two ownership tests beside them.
The ruled claim stands: **enforced for honest programs; not a boundary
against an attacker**.

| module | what |
|---|---|
| `files/` | **Directory write**: `may_make` (write and search of the directory: `mkdirat`, `symlinkat`, `linkat`'s new directory, `unix_bind`) and `unname` (the same, then the sticky rule: `unlinkat` for a file and AT_REMOVEDIR, `renameat` for the name moved and a name replaced); `renameat` asks both directories, and write on a directory that changes parent; an existing name answers -EEXIST (-EADDRINUSE for `bind`) first, a missing one -ENOENT, and the permission comes before what the name is (-EISDIR, -ENOTDIR, -ENOTEMPTY); two names of one file are renamed with nothing asked. **Sticky** (`sticky_ok`): in an S_ISVTX directory a name goes only for its owner, the directory's owner or file-system user id 0 (-EPERM). **The protected settings** (R7, on, fixed): `may_follow` (a path's last component that is a link in a sticky world-writable directory is followed only by its owner or when the directory's owner owns it, root included; one in the middle of a path by anyone), `may_creat_open` (O_CREAT of an existing regular file there: the opener's or the directory owner's, else -EACCES, root included), `may_hardlink` (a non-owner links only a regular file without S_ISUID or S_ISGID with group execute that it may read and write, else -EPERM, before the directory's -EACCES). **`chmod`** (`chmod_as`, `owns`): the owner or file-system user id 0, else -EPERM; S_ISGID asked by one outside the group is dropped. **`utimensat`**: the owner or file-system user id 0 sets any times; anyone else both to now when the class gives write (of the file, not the descriptor), else -EACCES; other times -EPERM. **Set-ID bits** (`wrote`): a write of a byte or more (`write`, `writev`, `pwrite`, `sendfile`, `splice`, `copy_file_range`), O_TRUNC, `ftruncate`, `truncate` and `fallocate` by one whose file-system user id is not 0 take S_ISUID, and S_ISGID when the file is group-executable or the writer is outside its group — the writer's ids at the call. **`connect`** asks write of an AF_UNIX name before whether anything listens. `fallocate` (285), mode 0: the file grows by a hole; other modes refused by name |
| `procfs/` | `/proc/sys/fs/protected_hardlinks`, `_symlinks`, `_regular`, `_fifos`: `1`, mode 0644, root's |

- What is not there: signals, ports, the speaker, `/dev` modes (U5, px45: above); a
  FIFO (`mknod` is refused by name, so `protected_fifos` has nothing
  to act on); `/dev`'s and `/proc`'s directories keep their answers to
  making and removing names (-EROFS, -ENOENT); `fallocate`'s other
  modes (px49: served or answered as Linux does); space set aside by
  `fallocate` (a hole, like `ftruncate`).

## Who may open, run and walk (px43)

The third lane of the users campaign (`notes/px43-the-file-checks.md`).
**The class rule now decides** `open`, `truncate`, the `access` family,
`execve`, `chdir`, `fchdir` and the search of every directory a path
walk passes. The campaign's ruled claim: these checks are **enforced
for honest programs; not a boundary against an attacker** — the
kernel has not been fuzzed or audited and loads programs at fixed
addresses.

| module | what |
|---|---|
| `files/` | `may(a, who, n, want)`: the one function every check calls. `who` is `cred.FS` (every call but the access family) or `cred.REAL` (`access`, `faccessat`, `faccessat2` without AT_EACCESS). That user id 0 reads and writes anything and searches every directory, and executes a non-directory only where some execute bit is set (R9). Anyone else gets one class, chosen once: the owner's bits for the owner, else the group's for a member (`member_as`: that group id or a supplementary group), else the others'. `walk_as` (`walk`, `walk_k`, `walk_who`) asks MAY_X of every directory a component is looked up in — `.`, `..` and the last component's included — before the component's length or existence; `openat` asks read, write or both by the access mode, write for O_TRUNC of a file, write and search of the directory for a name O_CREAT makes (a file the call made is exempt), and asks a socket's name before its -ENXIO; `truncate` write; `faccessat` the mode, with the real ids or (AT_EACCESS) the file-system ones, walking with the same ids; `exec_lookup` execute; `chdir` and `fchdir` search of the directory itself |

- pax#58: a pipe, a socketpair and an AF_UNIX socket are their maker's
  file-system ids to `fstat` (`files`' `P_OWNER`, `unix`'s `owned`),
  as on Linux; an AF_INET socket, an eventfd, an epoll object and an
  end `accept` made still say 0:0 (not measured; px49: the sockets are
  their maker's now, the other two 0:0 as on Linux).
- A descriptor keeps what it was opened with: no check runs on `read`,
  `write`, `ftruncate` (which asks only that the descriptor was opened
  for writing), `getdents64` or `fstat`.
- Files that are not the tree's — `/dev`'s devices, `/proc`'s and
  `/sys`'s files, what `/dev/std*` reopens — keep their answers (U5
  gives `/dev` modes that count); their directories are searched by the
  rule like any other (0755 and 0555: anyone may).
- What is not there: write on a directory to remove or rename a name,
  the sticky rule, the protected settings, `chmod` and `utimensat`
  ownership, set-ID clearing on a write (U4, px44: above); signals,
  ports, the speaker, `/dev` (U5); set-ID execution (R5). (px56: `execve`
  runs any file of the tree its mode allows; px27's archive-only limit
  is gone.)

## The writable tree (px27)

Every kernel that links `kernel/user` makes the file tree at
`user.start` (`tree.start`): the initramfs's entries are its first
inodes, and from then on it is written, grown and emptied by the
programs. `tests/mpx3-tree` holds it to Linux's tmpfs.

| module or file | what |
|---|---|
| `tree/` | **inodes** (16 words; a table that grows a frame at a time, 32 a frame, at most 16,384; a freed inode is the next one made): mode, link count, size, holders (`hold`, `release`: open files, working directories, a removed directory's hold on its parent), four times, where the bytes are. **a file's bytes**: frames under an index of depth 0 (the frame alone), 1 (512 pointers) or 2 (1 GiB, the largest file); a page never written has no frame (`span` answers the page of zeros); `cut` gives back every frame past a size. **the initramfs under it** (`start`, `adopt`): an archive file's inode reads the archive in place (`I_BACK`, `I_BACKLEN`) until a page is written, which copies that page; `archive_entry` said whether a file was still the archive's whole (what `execve` could load; px56: gone, every file loads). **directories**: records (inode + 1, lengths, name), none across a page, a removed one free again and joined to the free ones after it; `lookup`, `entry_at` (the first live record at or after a position, found from its page's start), `name_of`; a directory with no entry holds no frame. **the changes**: `create`, `mkdir`, `unlink`, `rmdir`, `rename` (every refusal and the room for the new name before the first change), `truncate`, `read`, `write` (from a user buffer or kernel bytes). **the cap**: half the frames free at `start`, and never below `RESERVE` (2,048) free in the machine (`grab`); `held`, `live`, `table_frames`, `base` for the books; `census_due`, `full_news` for kernel/user's lines; `refuse` counts a refusal by name |
| `../boot/tree.S` | `pax_tree_state` (32 words), `pax_tree_copy` and `pax_tree_zero` (REP MOVS, REP STOS on kernel addresses) |
| `files/` | a node may be an inode (`T_INO`); `walk` resolves a path a directory at a time (`.`, `..`, -ENOTDIR, -ENOENT, -ENAMETOOLONG for a component past 255 bytes; the directory and name of the last component for the calls that make or remove one); `openat` with `O_CREAT`, `O_EXCL`, `O_TRUNC`, `O_APPEND`, `O_WRONLY`/`O_RDWR`, `O_NOFOLLOW`, the mode and `umask`; `file_write`, `pwrite`, `ftruncate`, `truncate`, `fsync`, `mkdirat`, `unlinkat`, `renameat`, `faccessat`, `umask`, `refused`; `copy_file_range` and `sendfile` between files, `splice` from a pipe into one; an open file and a working directory hold their inode (`of_new`, `of_drop`, `set_cwd`, `inherit`, `close_all`); `getcwd` walks up; `put_stat`/`put_statx` with times, blocks and two device numbers (the tree 0:1, `/dev` 0:5; px36: signed times, `tsec`/`tnsec`); `getdents` from the records (px36: `DT_LNK`), `dev` last in the root; `exec_lookup` asked `tree.archive_entry` (px56: `exec_open`, any file) |
| `initramfs/` | `mtime` |
| `user/` | `tree.start` in `start`; the dispatch (18, 21, 74-77, 82-84, 87, 95, 258, 263, 264, 269, 316, 439; px36's `change_calls`: 86, 88, 90-94, 260, 265, 266, 268, 280, 452; refused by name 132, 133, 235, 259); `write` to a file; `tree_lines` (every 2500th file removed: the books; the tree at its cap) and `tree_report` (after a kernel's frames line) |
| `kmain_console.lu` | `user.tree_report()` after the frames line |

- Layering: `user` → `files` → `tree` → `frames`, `initramfs`, `paging`.
  `tree` knows no descriptor, path or process; `files` keeps those and
  holds inodes by number.
- px36 (`notes/px36-the-file-changes.md`): `tree`'s `link`, `symlink`
  (S_IFLNK|0777, the target held as a file's bytes; `target`),
  `set_mode`, `set_times` (signed nanoseconds), `owned` (root's chown; px42: `chown`);
  `files`' `walk` follows a symbolic link before the last component and,
  as the call says, at it (the path rewritten in pax_kbuf, 40 at most),
  and `linkat`, `symlinkat`, `readlinkat`, `fchmodat`, `fchmod`,
  `fchownat`, `utimensat`; `changeable` refuses a change to what PAX
  keeps fixed (-EROFS). (px42: `owned` is `chown` and keeps any id;
  `root_or_none` and its -EINVAL are gone.)
- What is not there: `utime` and `utimes`
  (refused by name), `mmap` of a file, a second writable file system (`/dev` is
  fixed), file locks,
  `fallocate`, `statfs`. (px56: `execve` runs a file written since
  boot too; until then only one still the archive's own bytes.)

## Readiness (px24)

`poll`, `epoll` and `eventfd`: what wolf's hosted runtime and lobo ask
of Linux the moment a call must wait (`notes/px24-readiness.md`).

| module | what |
|---|---|
| `event/` | new: eventfd counters, each in its own open file's record (pax#1102), and epoll objects, each a frame of its own (pax#1092; 64 and 16 in the system before): the first 63 registrations in it, 256 at most in up to four further frames, taken as they are needed; a registration is the open file and descriptor number it was added by, its events, its data, the two counts it last answered at, and its open file's serial, which no other open file ever has: a last close ends its registrations with nothing to look for, and `watched` is the one way to what a registration watches |
| `ready/` | new: `poll`, `epoll_create1`, `epoll_ctl`, `epoll_wait`, `eventfd2`, `sched_getaffinity`; the refusals by name; the books' line |
| `files/` | kinds `K_EVENT` and `K_EPOLL`; `poll` and `poll_of`: what each kind of descriptor says (a pipe's two ends, a socketpair, a datagram socket, a stream socket through `tcp.poll`, an eventfd, the console, a file); `watch`; an eventfd's `read` and `write`; 128 descriptors in the area's second half, 512 open files, 64 pipes; the console's status flags |
| `tcp/` | `poll`: a block's bits by its state, and two counts (arrivals; room come back after a send found none); 256 blocks, a listen queue of 128; a reset keeps what was received |
| `udp/` | `poll` |
| `sched/` | 64 slots; a thread's deadline word (`self_until`), alternate signal stack, `block_pipe_eintr`; console input wakes the threads in `poll` too |
| `signal/` | `sigaltstack`; a handler with SA_ONSTACK starts at the alternate stack's top |
| `socket/` | a waiting send's progress and a receive's deadline are the thread's; `SO_ACCEPTCONN`; -EALREADY |
| `user/` | 7, 20, 131, 204, 232, 233, 290, 291; `writev`; `getrandom`'s flags; a wait in `poll` or `epoll_wait` is never restarted |

- Layering: `user` → `ready` → `files` → `event`, and `files` → `tcp`,
  `udp`, `console` as before. `event` imports nothing but `frames`: it
  is storage and bookkeeping, so `files` can free an eventfd or an
  epoll object at a last close without a cycle.
- **Readiness is computed at the wait.** Nothing keeps a queue of
  waiters and there is no ready list. A call that finds nothing
  answers `files.WAIT`; the thread parks as a pipe's reader does, and
  the scheduler uses the keys collected by the call to decide which
  changes should make it run again. Changes without a narrower set of
  observers (for example `epoll_ctl`) still call `sched.wake_pipes`.
  The kernel lock covers the look and the wait. A call's own traffic
  still on the loopback queue is drained before it parks; if that made
  progress, the call runs again.
  The cost is a call run for nothing: the books count them (`user:
  ready: … waits <w>, empty <m> …`).
- Level-triggered: an event is answered while it holds. Edge-triggered:
  when it holds and a count has moved since the registration last
  answered. The counts are each kind's own: a pipe's bytes written and
  the times a read gave a writer room; a stream socket's RCV.NXT with
  its state, and the times an acknowledgement made room after a send
  had found none; a listener's connections become ready to accept; an
  eventfd's adds and takes.
- A registration is keyed by (open file, descriptor number), as
  Linux's: a duplicate descriptor keeps it alive after the first is
  closed, and it goes with the open file's last descriptor.
- **How many** (pax#1092, pax#1102). An epoll object or an eventfd needs
  a descriptor (1024 a process, -EMFILE) and an open file, and those are
  bounded by memory alone (-ENOMEM; below). An epoll object is 4 KiB up
  to 63 registrations, 20 KiB at 256; an eventfd is its open file.
  `/proc/pax-ready` (0444) says how many are in use: `epolls`,
  `registrations`, `eventfds`, `open-files`, `open-nodes`, `made` and
  `refused`.
- Not yet: `ppoll`, `select`, `pselect6`, `epoll_pwait`,
  `epoll_pwait2`, `readv`, `sendmsg`, `recvmsg`, `timerfd`, `signalfd`
  (no strace of lobo or of a wolf program shows one);
  `EPOLLEXCLUSIVE`, `EPOLLWAKEUP`, nested epoll objects,
  `EFD_SEMAPHORE`, `SS_AUTODISARM` (refused by name); the console or
  `/dev/null` in an epoll object; wait queues an object (past about a
  hundred waiting threads the wake-everyone rule would cost); memory
  taken when a page is first touched (a wolf task's 8 MiB stack costs
  2,072 frames at its `mmap`); AF_UNIX path sockets.

## Open files without a table (pax#1102)

An open file is a record of 128 bytes in kernel/ofile, 32 to a frame,
found from its number through two levels of frames that are taken and
given back as files open and close; one empty frame of records is kept,
so that an open at a frame's edge costs what any other does. There were
2,048 in .bss for the whole system.

| module | what |
|---|---|
| `ofile/` | new: the records, their free list, a serial for each open file that no other ever has; and what the openers of one thing share (a file, a directory, a pipe, a block device, a network socket): how many can write it, its `flock` holders, a removed file's text, the list of its openers. One opener keeps it in its own record; a second makes a record for it |
| `files/` | the walks over every open file are gone: `has_writer` (execve), `lock_conflict` (flock), `mark_gone` (unlink, one frame a file where it was one an opener), `writer_on` (a remount), `sock_owner` (fstat of a network socket), `open_files`; `moved` (rename) looks at the openers of the file it moves |
| `event/` | an eventfd's counter is in its open file's record; a registration keeps its open file's serial |
| `frames/` | `ROOT_FLOOR`, 2,048 frames (8 MiB), and `alloc_for(root)`: open files, what they have open and epoll objects of a user who is not root are refused, -ENOMEM, when they would take the free memory below it |

- The bounds: 1024 descriptors a process (-EMFILE), and memory (-ENOMEM).
  `open`, `socket`, `accept`, `eventfd2`, `epoll_create1` and `execve` no
  longer answer -ENFILE; `pipe` and AF_UNIX sockets still do, from tables
  of their own (512 buffers, 256 sockets).
- `/proc/sys/fs/file-nr`'s third number is 9223372036854775807: no count
  bounds them.
- A renamed file's openers are looked at one by one under the kernel
  lock, so a rename takes as long as that file has openers.

### The last 8 MiB are root's (pax#1103)

One rule: a take that a user's program asks for is refused when it would
leave fewer than `ROOT_FLOOR` unpromised frames; root's is refused when
there is none. The kernel's own needs are not asked. The test is made in
`kernel/frames`, under the word that guards the free count, so two
processors cannot both have the last frame above the floor.

| module | what |
|---|---|
| `frames/` | `alloc_for(root)` a frame, `charge_for(n, root)` promises, `room(n, root)` a look ahead that decides nothing |
| `sched/` | who asks: `area_root(a)`, a process's effective user id 0 (`cred`'s `privileged` is this), and `self_root()`, the running thread's; a thread with no process area is the kernel's |
| `vm/`, `paging/` | every page and page table of a program; a fork's copy and the promises it takes over. A touch that finds no memory is SIGSEGV, or SIGBUS for a file's private page, and `user/` says once a process why |
| `sched/`, `fpu/` | a new thread's or process's stack, area and FPU state |
| `process/`, `execctx/`, `elf/` | a program's start, asked as the user it will run as. The filename's page and the program's open file are the kernel's own until the call ends; there is one of each a processor at the most. The strings are asked as the caller. Once one is refused and the file is root's set-user-ID program, `ROOT_ARG_FRAMES` frames of them, 16 KiB, are asked as root (`staged`), and the rest as the caller still: with the kernel's own, at most 36 KiB a processor below the floor while the call lasts |
| `files/`, `procfs/`, `pty/`, `udp/`, `tcp/` | pipes, sockets' bytes, texts of open /proc files, ptys, a UDP socket's queue, the buffers `connect` takes |
| `tree/` | files. Root goes below the floor to write and to read a page in, not for pages kept only to be quicker |

- It is a floor and no count. A process that gives root up keeps what it
  has and what it was promised (its stack), and asks as a user from then on.
- A fork copies what its caller has mapped, so a process that holds most of
  memory cannot fork, root's included.
- A password check takes 128 MiB. At the floor that is not there, and an
  ordinary program ends for it (below).
- A set-user-ID program of root's asks as root, whoever started it. So a user
  who starts enough of them takes the last 8 MiB through them.

### Root's request makes room (pax#1111)

When a system call or a first touch of root's finds no frame, not even
of the last 8 MiB, an ordinary program is ended, and the call or the
touch is made again once its memory is back. Root sees one call that took
longer. So root can log in and use `sudo` when a program has taken
everything. (An ssh session's ordinary half is an ordinary program: with
24 to 60 MiB left it can still be refused, and nobody is ended for it.)

| module | what |
|---|---|
| `frames/` | notes that a request was refused on this processor (`refused`), and whether it was root's (`root_refused`); keeps frames for a thread that was refused (`keep`, `free_kept`): nobody else can take them, and the allocator uses them only where it would refuse |
| `tree/` | `give_back`: clean pages of disk files that nobody holds go when a program needs memory; `cache_free` counts them by the same rule |
| `vm/` | a touch that finds no frame asks `tree` and is tried again (`fault`), also one the kernel makes for a program |
| `makeroom/` | new: who is ended (`may_end`, `most`), or that nobody is; ends it, and says so; what comes back is kept for the one it was ended for (`frames.want`); whose turn it is to ask (`turn`) |
| `user/` | a call that failed for want of memory and undid itself is written down (`asks_again`) and runs again; before it does (`asked`), memory is found for it: from the disk cache, then for root by `makeroom`. A refused touch: `touch_again` |
| `sched/` | `wait_and_repeat`, a tick's wait that leaves the frame alone; `give_back_ended`, the memory of what has ended given back now and not at the next fork or wait |

- **Who:** the one that holds the most of its own, which is what comes
  back: its pages, its promised stack, its page tables. Files it maps and
  memory it shares are not counted; they stay. Of two alike, the younger.
- When a user started the program of root's that asks (`sudo`, `su`,
  `passwd`), that user's programs first, another's when there is none left.
- A program of root's is never ended, nor pid 1. A service under its own
  account can be. No program can be marked as never to be ended yet.
- It is ended at once, by SIGKILL, with a line in the log and one on its
  terminal. One at a time: the next only when the first one's memory is
  back and not enough, or has not come back in 2 s (a disk that does not
  answer).
- **Nobody is ended**, and root has -ENOMEM, when all of them together
  would not be enough, and when the caller would hold more than 256 MiB
  (`ROOT_NEED_FRAMES`, twice a password check) and more than the one it would
  end.
- The calls: `mmap`, `brk`, `mremap`, `mprotect`, fork, clone, `execve`,
  `pipe`, `socket`, `socketpair`, `open`, `write`, the epoll and eventfd
  ones. A `write` that moved some bytes has its count, as ever.
- `accept` is not among them: a connection it finds no memory for is closed.

## The firmware's machine (px76)

The kernel reads what the firmware gives instead of assuming QEMU's
habits: kasumi has no serial port, may gate its 8254, gives its xHCI MSI
x8 with no legacy line and BAR0 above 4 GiB, and hands over whatever GOP
mode its monitor takes. `tests/mpx6-firmware` holds each piece (rows F1
to F9); `notes/px76-uefi-on-metal.md` has the measurements.

| module | what |
|---|---|
| `acpi/` | read-only ACPI 6.5: the RSDP from Limine's request, the XSDT (the RSDT without one), every table checksummed inside the memory map's ACPI and reserved ranges before it is read, one line a table (`acpi: <sig> OEM <id> length <n>`); the MADT's local APICs, I/O APICs, overrides and NMI entries, the HPET table's address, the FADT's PM timer, PM1a/PM1b, SCI and reset register, the MCFG logged (kernel/pci keeps mechanism #1); first the firmware's line (UEFI's vendor and revision from the system table) and the memory map's (entries, total, usable, the largest hole) |
| `clock/` | monotonic nanoseconds with IF clear: `start`, `now_ns`, `wait_us`, `deadline_us`, `expired` (the API agreed with px75b). The HPET's main counter, refused unless it agrees with the ACPI PM timer within 1% over one interval both measured (at least 10 ms of the PM timer, each end bracketed by two PM reads, so a stall refuses neither: px85, R-px85-1); else the PM timer; else the PIT read back; else `clock: none: …` and `started()` false (kernel/timer then stops by name, kernel/ahci refuses its controllers by name). A read with no source panics by name. kernel/ahci's waits are its deadlines since px75b's PIT shim was deleted. px107 (pax#293): a 64-bit HPET is read high, low, high until the highs agree (IA-PC HPET 1.0a §2.4.7; one 8-byte load is torn when the low word rolls over between QEMU's two halves), the check's brackets read the low word alone; a reading of a 64-bit counter below the last is no time passing (counted, `previous` kept), on a narrower counter it is still a rollover, and a step `elapsed` cannot hold is no time either, so `now_ns` has no overflow left to trap; `report` (the session kernels' end) prints one line only when a reading was refused; test words for tests/mpx6-metal's clock legs |
| `msi/` | the message an MSI writes (Intel SDM vol. 3A §11.11): `address(apic_id)` and `data(vector)`, fixed delivery, edge; `edge_fixed`, the read-back check |
| `power/` | `reboot`: the FADT's reset register, then port 0xCF9, then a triple fault, each logged; `power_off`: ACPI S5, its SLP_TYP values from the DSDT's one literal `\_S5` package (found by its AML encoding; no interpreter), with SLP_EN to PM1a and PM1b |
| `timer/` (px76 change) | the tick is the local APIC timer, periodic at 100 Hz on vector 32, its count calibrated against `clock` over 20 ms (divide by 16); one line names the clock and the rate; the PIT's line stays masked; `eoi` acknowledges vectors 80-83 at the local APIC |
| `timer/` (px107 change) | the calibration (pax#308): each end of a 20 ms window reads the LAPIC count, the clock and the PM timer back to back (`triple`), after one read to warm the path, so the reads' own time cancels; windows until two in a row agree within 0.1%, a window whose clock interval is not the PM timer's within 0.5% set aside, each such window and disagreement a `timer: LAPIC calibration: …` line, the median of the last three kept after six; a boot line when no PM timer stands beside the HPET it calibrates against. `mark` and `drift`: the tick clock against `clock` since the mark (else the arming), one `timer: <n> ticks of 10 ms in <us> us …` line |
| `apic/` (px76 change) | `id`; a local APIC the firmware hands over in x2APIC mode (IA32_APIC_BASE's EXTD) is reached by MSR (0x800 + offset / 16), its line then followed by `apic: x2APIC mode …` (R-px76-7) |
| `idt/` (px76 change) | vectors 80-83 routed (the MSI vectors): 52 gates |
| `pci/` (px76 change) | `capability` (the list walked, bounded), `interrupts_off` (MSI, MSI-X and INTx off), `enable_msi` (one message of either layout, INTx off first, read back enabled), `write8` |
| `xhci/` (px76 change) | a controller with an MSI capability is put on it (vector 79 + its number; `xhci N: ports P MSI vector V …`), else on its INTx line as before; its bootstrap waits are `clock` deadlines; its BAR0 on a line |
| `screen/`, `fb/` (px76 change) | any width, height, pitch and channel shifts Limine reports (an invalid pitch or overlapping masks refused); glyphs doubled above 2560 pixels wide (R-px76-3 B: 240x67 cells at 3840x2160); drawn from `serial.init`'s first line through Limine's own mapping until PAX's paging takes over, then replayed; `fb.report`'s mode line in the console and session kernels |
| `serial/` (px76 change) | an absent UART (its registers read all ones) is never polled; the lines go to the screen and to a 64 KiB transcript in memory (`boot/io.S`'s `pax_serial_log`) |

## The mouse (px109)

USB HID pointers beside px74's keyboard, on the same xHCI stack, and one
bounded queue of their events for each reader: the console (px110) and
each open of `/dev/mouse0`. A boot mouse whose report descriptor parses
is set to the report protocol and read by it (HID 1.11 appendix B says a
class driver does), so a real mouse's wheel and buttons 4 and 5 arrive;
the boot protocol's three bytes are the fallback, and every boot mouse's
under `hidboot` on the command line. QEMU's usb-mouse sends the same
bytes under both protocols (`notes/px109/measured/`), so a real mouse is
the first witness of the difference. `usbraw` logs each pointer's
descriptors and every report's bytes.

| module or file | what |
|---|---|
| `usb_mouse/` (new) | pure: the boot report (appendix B.2: buttons 1 to 3, signed dx and dy); a report descriptor read as far as a pointer needs, the first top-level Mouse or Pointer collection's X, Y, Wheel and Buttons 1 to 5 with their bit offsets, sizes, signs, kinds and extents, Report IDs honoured; refusals named (`refusal`: a long item, Push or Pop, a Delimiter, no pointer collection, no X or Y, a field over 32 bits, a report over 64 bytes, X and Y split or of different kinds, nesting, truncation, an empty extent); `decode` (absolute positions scaled to 0..32767) |
| `mouse/` (new) | the queue: `attach` (a pointer's number, never reused in a boot; a NEW record), `report` (a record unless nothing changed), `detach` (GONE, a held button released with EDGE); per reader a frame of 126 records of 32 bytes (the table in the module's comment): every report its own record under half full, motion merged into the tail above it, the oldest two adjacent motion records compacted when full, an edge never merged, lost only when nothing can be compacted (counted, the next record LOST); `open`, `pull`, `pending`, `changes`, `lost`, `close` for a reader (px110's console API); `summary`, the `mouse:` line |
| `xhci/` (px109 change) | a device's first boot mouse interface (3/1/2), else its first class-3 subclass-0 interface, gets a second interrupt IN pipe beside a keyboard's; its report descriptor read and parsed, its protocol set, `mouse.attach`; each report decoded in the interrupt into `mouse.report` (readers woken); an unplug or a halted pipe sends GONE; a STALLed class request resets the default pipe (Reset Endpoint, Set TR Dequeue Pointer); a refused pointer named on the log (`xhci: mouse usb1-6 refused: …`); `usbraw`'s ring printed by the enumeration thread, never in the interrupt |
| `files/` (px109 change) | `/dev/mouse0` (char 60:0, root's 0600, listed after `dsp` from the first pointer's arrival): read only, each open its own reader; `read` takes whole records (a shorter buffer -EINVAL), waits when empty (O_NONBLOCK -EAGAIN); `poll` and epoll POLLIN, edge-triggered on `changes`; `lseek` -ESPIPE; the last close gives the reader back |
| `kmain_console.lu` | `mouse: <p> pointers, <r> reports, <k> records, <m> merged, <c> compacted, <e> edges lost, <l> motion lost` at the end, only when a pointer came |
| `kmain_usbcheck.lu` | 39 more invariants: the parser on appendix B.2's descriptor and five real-mouse shapes, its refusals, and the queue's records, merges, compaction, a lost edge said LOST, and a full queue inside its frame |

## The key event device

| module or file | what |
|---|---|
| `keys/` | presses and releases, one bounded queue a reader: `attach` (a keyboard's number, never reused in a boot), `event` (a record when the key's state changed; a repeat is none), `detach` (each key still down let go, then GONE), `ps2_attach` and `ps2` for the i8042's bytes; a frame of 126 records a reader, a record a full queue cannot take counted and the next one LOST; `state` and `down`, the keys down on a keyboard; `give`, whether there are records: only while the display is held, so nothing typed at the console is queued or told; `chord`, Ctrl+Alt+Backspace, whose Backspace no reader is told |
| `ps2_keys/` | pure: scan code set 1 to HID usages, both Super keys, Menu, Print Screen without its shifts, Pause as a press and a release |
| `xhci/`, `console/` | the feeds: each key of a USB boot report before the console's code table and before keyboards are merged; each i8042 byte beside the console's own reading of it. The console's bytes are what they were |
| `files/` | `/dev/keys0` (char 60:2, root's 0600, from the first keyboard's arrival): read only, whole records, `poll` and epoll as `mouse0`; INFO and STATE, positional reads of an exact length at fixed places (`tests/mpx6-display` states them) |
| `kmain_console.lu` | `keys: <k> keyboards, <e> edges, <r> records, <l> lost` at the end, only when a reader opened |
| `kmain_usbcheck.lu` | 19 more invariants: the bytes, and the queue |

## The display device

An authenticated nonroot login asks `ioctl(0, 0x505801, 0)` (`PAX_LOGIN`) before dropping its IDs. This
arms only init's fully privileged, foreground session leader on the controlling console. Its own next UID
change must leave all four user IDs equal and nonzero. A failed or partial drop, exec before the drop or
loss of the console cancels the request. When that leader, root again, registers a second login, the first
one's grant ends as at a logout (its hold, its readers, its epoch) before the new one starts; every other
caller gets EPERM and changes nothing. A failed request never prevents a text login. The console epoch is
not the output generation reported by INFO. `pax.noblock` alone grants nothing; the diskless trial can still
open as root, drop all IDs in the same image on that console, then take the display in the foreground.

Without a grant the opens fail with EACCES. The gate runs again before HOLD (EPERM, or EBUSY for a qualified
second caller). Unheld nonroot input descriptors wait without reporting events; nonblocking reads return EAGAIN
and keyboard STATE returns EPERM. A stale or passed descriptor is refused with EPERM and its watches report
hangup and error. Threads and dup share the opening image's identity; a fork, vfork or exec does not. A
successful HOLD gives just the claiming open description permission to map, present and release for that
image. Root keeps its diagnostic access. A hold root took ends when the holder's real, effective and saved user
IDs are all nonzero; while only the effective one is, the hold and its pixels stay, its requests get EPERM and
its input waits. Console loss and logout use the ordinary synchronous release path.

Bytes between a row's last pixel and the next row are not cleared from one holder to the next. On ordinary
memory, clearing them takes 1151 us at 2560 by 1440 in rows of 16384 bytes, where the picture itself takes
2043 us, and 4 us beside 488 us at 1366 by 768 in rows of 5504.

| module or file | what |
|---|---|
| `display/` | which process holds the screen, and what the screen is: `hold`, `give_back` (the holder's pixels unmapped on every processor, the input back to the console, the console drawn; one line says who, why and how long), `hears`, whether a process may read the keys and the mouse, the three queries' words, the monitor's EDID. Below `sched/`, whose `display_back` is the way in: it takes the holder's space's word and wakes the readers |
| `screen/` | **Held**: the console's cells kept and nothing drawn; `give_back` draws every cell and the pixels outside the grid |
| `paging/`, `vm/` | the DEVICE leaf (bit 52): no copy in a fork, not counted resident, refused to system calls and debuggers; one range a process, `map_device`, taken away whole or not at all, SIGBUS once its leaves are gone |
| `files/` | `/dev/display0` (char 60:1, root's 0600, where `fb/` attached the screen): the queries, the records written, the mapping, the event at the end of a hold; the last close gives the screen back |
| `sched/`, `process/` | a process's end and its exec give the screen back; `display_keys` for Ctrl+Alt+Backspace |
| `console/`, `xhci/` | while the display is held a key changes only the modifiers the console follows; it types nothing, and the mouse's records are dropped |
| `panic/`, `smp/` | a fatal end stops the other processors, then takes the screen back without any lock, and so does the machine's end |
| `kmain_displaycheck.lu` | 14 rows on a screen of ordinary memory: the held screen's drawing, a monitor's description, the whole buffer's size |

## Tracing stops (px102, in progress)

`ptrace(2)` is being added against the no-libc Linux transcripts in
`tests/mpx5-trace.d/` (suite: `tests/mpx5-trace`). It supports a child's `TRACEME`, the
legacy exec stop, `CONT`, `GETSIGINFO`, `KILL`,
GETREGS/SETREGS, GETFPREGS, GETREGSET for PRSTATUS/PRFPREG, PEEKUSER of
register words and debug registers, POKEUSER of the general words and the debug registers, SINGLESTEP,
PEEKTEXT/PEEKDATA/POKETEXT/POKEDATA, and proc memory read/write.
SETOPTIONS now accepts TRACESYSGOOD, TRACEFORK/VFORK/CLONE/EXEC/VFORKDONE/EXIT and EXITKILL;
GETEVENTMSG reports exec/exit events, and PTRACE_SYSCALL stops at entry/exit.
Signal-delivery stops can be suppressed with CONT(0), passed on, or replaced;
DETACH also accepts a signal. ATTACH and SEIZE/INTERRUPT bind running targets
under the real-credential access rule. Synchronous faults stop before their
handler or default action, and passed faults retain their captured siginfo.
Creation events auto-attach the child and report its initial stop; vfork
completion is held until its earlier event has been consumed. A traced death
is collected by the tracer before it is handed back to the real parent.
The tracer is a thread: TRACEME's tracer is the thread that forked the
child, another thread's requests are ESRCH, and a tracer thread's exit
detaches its tracees. At exit_group, a fatal signal or an exec, each traced
thread reports its own death and the leader's comes last; with TRACEEXIT
every traced thread of a traced, stopping caller stops in EVENT_EXIT. A
non-leader's exec reports EVENT_EXEC under the process id with the former
thread id as its message. A stop taken in a blocked call shows Linux's
-ERESTART codes (-512, -514, -516) and the call restarts on resume as on
Linux, a relative sleep through restart_syscall (219); a direct-return wait
takes its syscall-exit stop when it completes.
Group-stop and PTRACE_LISTEN, ATTACH of a job-control-stopped target, the timed
futex, timed receive and sigsuspend restart codes, the syscall-exit stop that
precedes a signal stop under PTRACE_SYSCALL, a non-tracer thread consuming a
tracee's stop, and an untraced caller's exit_group with TRACEEXIT in the others
still need their rows.
Other requests are refused by name; NT_X86_XSTATE is named and returns EINVAL.

PAX applies `ptrace(2)`'s access-mode checks without Yama; same-uid processes may trace and read each other, as Linux does at `ptrace_scope` 0.

The requests (the syscall census of `ptrace`, number 101; every one not listed is
refused by name: -EIO and a `ptrace: refused request 0x…` line, never -ENOSYS):

| Request | Status |
|---|---|
| TRACEME 0, ATTACH 16, SEIZE 0x4206, INTERRUPT 0x4207, DETACH 17, KILL 8 | supported; ATTACH and SEIZE of a job-control-stopped process refused by name (R-px102-4) |
| CONT 7, SINGLESTEP 9, SYSCALL 24 | supported |
| PEEKTEXT 1, PEEKDATA 2, POKETEXT 4, POKEDATA 5 | supported; a word running off a mapping is -EIO after its lower bytes are written |
| PEEKUSER 3, POKEUSER 6 | the 27 general words (the limits of R-px102-3), DR0-DR7 (DR4 and DR5 -EIO); other offsets read 0 |
| GETREGS 12, SETREGS 13, GETFPREGS 14 | supported |
| GETREGSET 0x4204 | NT_PRSTATUS and NT_PRFPREG; others -EINVAL, named |
| SETOPTIONS 0x4200, GETEVENTMSG 0x4201, GETSIGINFO 0x4202 | supported (the options TRACESYSGOOD, FORK, VFORK, CLONE, EXEC, VFORKDONE, EXIT, EXITKILL) |
| SETFPREGS 15, GETFPXREGS 18, SETFPXREGS 19, SETSIGINFO 0x4203, SETREGSET 0x4205, LISTEN 0x4208, PEEKSIGINFO 0x4209, GETSIGMASK, SETSIGMASK, SECCOMP_GET_FILTER, GET_SYSCALL_INFO, SYSEMU 31, SYSEMU_SINGLESTEP 32, SINGLEBLOCK 33, ARCH_PRCTL 30 | refused by name (`errors` row for the unknown ones) |

| Change | Behaviour and row |
|---|---|
| `idt/`: vector 3 DPL 3 | Ring-3 `INT3` reaches #BP instead of #GP; every other present gate retains DPL 0. Kernel-mode INT3 still logs and returns. `T-int3-stop` requires a SIGTRAP stop with SI_KERNEL (128), not SIGSEGV |
| `sched/`, `process/` | A tracing stop has its own parked state, separate from job control; wait4 reports it without WUNTRACED, waitid reports CLD_TRAPPED and honours WNOWAIT. `T-stop-waitid` and `T-stops-transcript` |
| `trace/` | TRACEME binds the child to its parent; CONT resumes only an owned, traced stop; GETSIGINFO copies its 128-byte record. SIGKILL wakes a tracing stop; an exiting tracer releases its tracees. `T-int3-stop`, `T-stop-exit` |
| Selector translation | GETREGS, PEEKUSER and GETREGSET report Linux amd64 CS 0x33 and SS 0x2b. SETREGS accepts that pair and maps it to PAX's CS 0x23/SS 0x1b. The GDT is unchanged; 32-bit compatibility selectors and nonzero GS/data selectors are refused. `T-selectors`, `T-setregs` |
| `idt/`, `gdt/`, `boot/isr.S`: #DB | Vector 1 retains DPL 0 and uses IST4. A user #DB frame is copied to the thread's own kernel stack before a stop can outlive the shared IST. The single-step #DB at SYSCALL entry is consumed in ring 0; other kernel #DB exceptions remain fatal. `T-single-step` |
| `boot/cpu.S`, `sched/`: DR0–DR7 | Four address registers, DR6 and DR7 saved per thread; DR7 disabled before loading the next set. Unsupported I/O breakpoints, execute lengths and misaligned enabled ranges are rejected. Reserved/GD control bits never reach the hardware. `T-hardware-db`, `T-dr7-validation` |
| `trace_mem/`, `vm/`, `files/`, `procfs/`: memory | `/proc/<pid>/mem`, `/proc/self/mem`, and `task/<tid>/mem` aliases use the shared FSCREDS access rule at open. PEEK/POKE uses an owned tracing stop. Writes into read-only private text work without making it writable to the tracee; borrowed private file pages are copied. Held proc-mem descriptors retain their exec generation and return EOF after exit/exec instead of accessing a later image. `T-memory`, `T-task-mem` |
| `trace/`: stepping | Ordinary #DB reports TRAP_TRACE (2); completion of a stepped syscall reports the measured Linux TRAP_BRKPT (1) before another user opcode executes. `T-single-step`, `T-step-syscall` |

The new state fills the existing 512-byte thread slot (six words added), plus
64 bytes per thread for virtual debug registers. POKEUSER of the 27 general
words and SETREGS share one validation: Linux's selectors (CS 0x33, SS 0x2b),
a canonical rip or rsp (a kernel-half one faults in ring 3, as on Linux), an
fs_base in user space, and flags with only the bits user code may set (plus
the fixed bit 1 and IF). Four limits are named, with their own rows
(`regs2-limits`, held to PAX's transcript): a non-canonical rip or rsp is
-EIO (Linux accepts it and faults the process when resumed), NT in the flags
is dropped, and a nonzero GS base or data/GS selector is -EIO.

Tracing option/event/control state uses a separate 256-byte slot per thread, leaving
Thread at 512 bytes. Before any thread/table write, `T-trace-layout` compares
both record sizes against actual assembly start/end reservation bounds. A
520-byte Thread overflow was rejected at boot before scheduler initialization.

Syscall-entry stops resume through an explicit kernel continuation, not by
re-executing the user SYSCALL opcode. TRACEEXIT likewise resumes the committed
exit before any destruction. The exec/syscall references and SIGCHLD-handler
rows distinguish wait tags from notification payloads: waitid carries event
1029/1541, while SIGCHLD si_status remains SIGTRAP (5); TRACESYSGOOD's wait
status has bit 7, but SIGCHLD's signal does not. `T-traceexec`, `T-traceexit`,
`T-syscall-entry`, `T-syscall-exit`, and the `T-sigchld-*` rows hold these.
The tracer-death rows cover automatic detach and EXITKILL separately.

The memory rows cover a word straddling a page boundary, PROT_NONE pages
(PEEK, POKE and /proc/<pid>/mem all reach a page that holds a frame, as
Linux's forced access does), a private file page (a breakpoint is copied into
the tracee's own page and a second private mapping of the page keeps the
original byte), a shared page, a word running off a mapping's end (-EIO, the
bytes below it written first), proc mem at a mapping's end (a short count),
a zero length, a negative offset (-EINVAL), `lseek` plus `read`,
`/proc/self/mem`, and a descriptor held across the target's exec (EOF).
The permission rows (`perm`, root-started) cover a uid-changed target, a
target whose credentials a root process changed (not dumpable, and so is its
fork child), PR_SET_DUMPABLE on and off: ATTACH and the opens of `mem` and
`environ` agree with Linux. Two tracees at once keep their memory and
registers apart; wait(-1) reports each once; killing one leaves the other
stopped. `task/<tid>/status` shows one thread's Pid, TracerPid and state, and
`/proc/<tid>` of a live non-leader thread opens and shows that thread's files.
`tests/mpx5-trace` runs every mode, as root and as 1000:1000, on each leg, and
`--only linux` re-runs the same binaries in throwaway containers against the
references. `T-mem-*`, `T-perm-*`, `T-conc-*`, `T-tasks-*`, `T-regs2-*`.

The child-event rows cover fork plus the real parent's subsequent wait,
both vfork resume orders (parent first and child first), and a cloned thread's
individual exit followed by its group's exit. The thread witness uses the
shared futex key for clear-child-tid, and stops its leader at an INT3 barrier
before group exit: Linux may otherwise replace a racing thread's status with
the group-exit status. `T-fork-real-parent`, `T-vfork-blocked-parent`,
`T-vfork-child-first`, and `T-traced-thread-exit` hold these sequences.

The running-target control rows cover ATTACH (its initial SI_KERNEL stop has
zero pid/uid fields), SEIZE argument errors, INTERRUPT's EVENT_STOP, DETACH
clearing TracerPid, nonzero signal injection and replacement, and a seized
fork child's EVENT_STOP. Passing the original synchronous fault uses the
captured vector/error/address, not a later CR2. SIGSEGV, SIGILL and SIGFPE
recovery, passing a fault to a handler, replacement by SIGTERM, and untraced
single-step siginfo have separate Linux reference rows.

The lifecycle rows (`T-group-exit`, `T-group-exit-event`, `T-group-exit-order`,
`T-exec-former-tid`, `T-exec-thread-gone`, `T-tracer-thread`,
`T-tracer-thread-exit`, `T-traceme-thread`) and the blocked-call rows
(`T-read-attach-regs`, `T-read-restarted`, `T-sleep-attach-regs`,
`T-sleep-restart-syscall`, `T-futex-attach-regs`, `T-futex-restarted`,
`T-restart-attach-regs`, `T-handler-sa-restart`, `T-eintr-attach-regs`,
`T-handler-eintr`) each have a Linux reference measured ten times as root and
as uid 1000, byte-identical.

## px111 — pseudo-terminals

| module | what it does |
|---|---|
| `pty/` | 256 ptys (boot/console.S's `pax_pty_table`, 32 words each): `create` at the open of `/dev/ptmx` (the lowest free number, eleven frames, locked, the slave owned by the opener's file-system ids), `slave_check` (ENOENT once the master has closed, EIO while locked), `slave_opened`/`slave_closed`, `master_closed` (the name goes, the slave is hung up: kernel/console's `hang`, kernel/sched's `hangup_tty`; the record goes when both ends are closed); the master's `read` (OQ, -EIO once every slave descriptor opened has closed), `write` (IQ, then fed; a key's signal raised at once), the slave's `write` (through OPOST/ONLCR into OQ, held by IXON), `slave_took`, both ends' `poll` masks, the master's ioctls (TIOCGPTN, TIOCSPTLCK, TIOCGPTLCK, the slave's termios, size, foreground group and session, FIONREAD, TIOCOUTQ, TCFLSH, TCSBRK; everything else refused by name, TIOCPKT among them); `count`, `named_from`, `owner` |
| `console/` (px111 change) | the line discipline keeps its state per terminal: every routine takes a terminal id (`CON` 1 the console, `PTY0` + n pty n's slave), its state words and its ring in boot/console.S for the console and in the pty's frames for a slave; output by id (`raw_out`: COM1 or the pty's OQ); a pty's two queues (IQ, the master's bytes waiting for the line discipline, 16384; OQ, the slave's output for the master, 20480) and `feed`; IXON on a pty (VSTOP holds the slave's output, VSTART lets it go, both taken out of the input); a signal key without NOFLSH discards the echo its own write made; VMIN under poll with VTIME 0; `hang` (reads answer end of file, every other call -EIO); FIONREAD and TIOCOUTQ answered on every terminal, the master's requests (TIOCGPTN, TIOCSPTLCK, TIOCGPTLCK) -ENOTTY on a terminal; `set_pgrp`, `set_winsz`, `pty_signals` |
| `sched/` (px111 change) | each terminal's session and foreground group in boot/console.S's `pax_tty_table` by its id (the console's moved there from `pax_sched_state`'s words 15 and 16); a leader's `ctty` is the id; `ctty_of`, `self_ctty`, `tty_session_of`, `tty_pgrp_of`, `set_tty_pgrp_of`, `take_tty_of` (a process that has another terminal is refused; a steal signals nobody, as on Linux), `open_tty_of`, `drop_tty_of`, `hangup_tty` (the controlling process hears SIGHUP and SIGCONT, the session loses the terminal); a controlling process's end hangs up whichever terminal it holds |
| `files/` (px111 change) | `/dev/ptmx` and `/dev/pts` (devpts: its own device 0:8, inode 1, `ptmx` inode 2 mode 0000, each live pty's number inode N + 3, 0600, 136:N); kinds K_PTM and K_PTS (an open file each, so the last close is known); `/dev/tty` naming a pty when that is the caller's controlling terminal; TIOCGPTPEER; `pty_write` |
| `procfs/` (px111 change) | `/proc/sys/kernel/pty/nr` and `max` (256); a process's `stat` names its controlling terminal by id (the console 4:64, pty N 136:N) and that terminal's foreground group |

## px117 — the pointer, and the mouse's reports for the program that asks

| module or file | what |
|---|---|
| `screen/` (px117 change) | the mouse modes DECSET selects, as xterm's ctlseqs gives them: the protocol (9, 1000, 1001, 1002, 1003) and the encoding (1005, 1006, 1015, 1016), two sets of mutually exclusive members (a DECRST clears its set only when it names the member selected), RIS (`ESC c`) clearing both; `mouse_protocol`, `mouse_encoding`, `mouse_sets`, `mouse_reset`. The pointer: `pointer(x, y)` puts an arrow (8×16, its outline black, its fill white, the cell's own pixels elsewhere) over a cell, drawing the old cell plainly and the new one with the arrow, counted in `pointer_cost`; `draw` draws the pointer's cell with it whenever it draws that cell; the framebuffer-copy scroll takes it off first and puts it back after |
| `console/` (px117 change) | a kernel/mouse reader of its own, opened by the first pointer's attach (`pointer_arrived`); `pointer_drain` on every tick and before every key (`key_event`, `irq`): each record moves the one pointer (relative a pixel a count, absolute scaled to the grid's pixels, held to the grid) and, under 1002 with 1006 and while the modes' owner lives and is in the foreground group (`reporting`), types SGR reports through the line discipline whole (a drag into another cell, each button's press or release, a wheel detent, Shift 4, Alt 8, Ctrl 16); `after_write` makes a console write that set a mode its process's; `console: pointer …` at the end of a run once a pointer came |
| `mouse/` (px117 change) | a merge and a compaction add motion and the wheel of either sign without a checked wrap (`sadd`) |
| `xhci/` (px117 change) | a pointer's attach opens the console's reader |
| `interrupts/` (px117 change) | the tick calls `console.pointer_drain` |
| `user/` (px117 change) | a write to the console calls `console.after_write` |
| `../boot/screen.S`, `../boot/console.S` | `pax_screen_state` 80 words, `pax_con_state` 128 words |
| `kmain_usbcheck.lu` | two more invariants: the queue merges and compacts motion of either sign |

## px120 — a USB device plugged in after boot gets a record (pax#348)

| module or file | what |
|---|---|
| `frames/` (px120 change) | `alloc_below(limit)`: the lowest free frame below a physical address, scanned from frame 0, `alloc`'s next-fit hint left where it is (row `out_of_memory`) |
| `xhci/` (px120 change) | `page` asks `frames.alloc_below(4 GiB)` (it took `alloc`'s next frame and refused it when high, so once the hint had passed 4 GiB no device plugged in after boot got a record); a device that cannot be taken marks its port (a byte a root port in the controller's page from 2048, a bit a hub port in the hub's record, word 368), and a marked port is not tried again until it reads empty or its connect change bit is set (CSC, C_PORT_CONNECTION): one line a port change; a slot Enable Slot gives past MaxSlotsEn is disabled again |
| `kmain_frames.lu` | step 6: `alloc_below` under a high hint (`below: …`, `tests/mpx2-frames` F9) |

## px122 — /proc/pax-boot's text in small functions (the release tier's build time)

| module or file | what |
|---|---|
| `procfs/` (px122 change) | `paxboot` writes `/proc/pax-boot`'s text through four functions, one a group of lines (`paxboot_this`, `paxboot_previous`, `paxboot_log`, `paxboot_screen`), and `put_fb` through three (`put_fb_size`, `put_fb_masks`, `put_fb_tail`): the same calls in the same order, the text the same byte for byte. As one function, px118's last lines put the release tier's range pass over a loop and thirteen formatter calls more, and `kmain_console`'s release build grew by about a quarter |

## px129 — the screen draws only what changes, once a write

| module or file | what |
|---|---|
| `screen/` (px129 change) | no cell is drawn when it is written: every writer of a cell, of the cursor or of the arrow `touch`es it (a row's first and last touched column, the first and last touched row); `flush` draws each touched cell whose word, with the cursor's bit (30) and the arrow's (31), differs from the front grid's record of what the framebuffer shows, a run of neighbouring cells a pixel row at a time (`prepare` decodes a cell once into its glyph's address and its four pixel pairs, `blit` stores each glyph row's four 64-bit words by a shift and a mask: no division, no branch a pixel), the arrow's cell alone (`draw_arrow`). `put` flushes after each byte, but between `batch_begin` and `batch_end` (kernel/user's console write, kernel/console's `put_kernel`) a byte is only fed (no pass, no clock read, no IF dance) and the end draws what the write left; `release` (the panic's halt) drops every hold and draws. A palette change marks every cell unknown; `attach` resets the front grid to the cleared framebuffer (BLANK, or unknown when the space has pixels); the framebuffer-copy scroll (`fbread`) draws first and moves the front grid's rows with the pixels. The grid is at most 320 columns (was 256: a 2560-pixel display's right 512 pixels stayed blank, pax#357) |
| `user/` (px129 change) | a console write holds the screen's drawing to its end (`screen.batch_begin`, `batch_end`); ONLCR read once a write |
| `console/` (px129 change) | `put_kernel` (sendfile to the console) holds the drawing as a write does |
| `panic/` (px129 change) | `halt` calls `screen.release` first, so a panic inside a held write is drawn |
| `serial/` (px129 change) | with no UART, a byte past the transcript's 64 KiB returns after one read of its count. A writer never waits on the UART (R-px129-15): from kernel/console's start (`tx_irq_on`) `put` adds a byte to a 64 KiB transmit ring, moves what the FIFO takes when the ring was idle (LSR bit 5: up to 16 bytes) and arms the THRE interrupt (IER bit 1) while bytes wait; while it is armed a byte is a store; `tx_irq` (COM1's vector) refills the FIFO and disarms it when the ring empties; a full ring drops and counts (`dropped`) and tries the FIFO at its first drop and every 256th after; `drain` sends what the ring holds, waiting. `put_tty` (a program's terminal output) goes to COM1 only while `tty_mirrored`: not with `pax.serial=log` on the command line. Before the console starts, and in kernels that never start it, `put` waits per byte as before; `receive_on` keeps the transmit interrupt armed |
| `console/` (px129 change, the UART) | `start` calls `serial.tx_irq_on` once COM1's line is unmasked; COM1's interrupt drains the receiver and calls `serial.tx_irq`, again until IIR says nothing is pending: the 8259's line 4 is an edge, and one left up is never heard again (`tests/mpx3-console-com1`); its output, echo and `put_kernel` go through `serial.put_tty` |
| `user/` (px129 change, the UART) | a console `write`'s bytes go through `serial.put_tty` |
| `panic/` (px129 change, the UART) | `halt` drains COM1's ring after `screen.release` |
| `power/` (px129) | `reboot_from` drains COM1's ring before each way it tries, `power_off` before the S5 write |
| `procfs/` (px129) | `/proc/pax-boot`'s `serial <present\|absent> tty <mirrored\|log> dropped <n>` line |
| `../boot/io.S` (px129) | `pax_serial_tx`, COM1's 64 KiB transmit ring |
| `../boot/screen.S` | `pax_screen_state` 96 words; `pax_screen_cells` two 320×128 grids; `pax_screen_front` one 320×128 grid; `pax_screen_dirty` 128 words; `pax_screen_run` 320 seven-word records (five before) |

## 24-bit colour on the console (pax#118)

The console draws a program's colours as it asks for them: `38;2;r;g;b`
and `48;2;r;g;b` in that colour, `38;5;n` and `48;5;n` in xterm's 256
(0-15 the sixteen-colour palette's entries, 16-231 the 6×6×6 cube, 232-255
the greys), and every program starts with `COLORTERM=truecolor` beside
`TERM=linux`, so a program that reads it (yew does) draws its 24-bit
colours on the console as it does in a desktop terminal. The sixteen
colours, bold, inverse, dim, italic and underline behave as before; a
direct colour is never brightened by bold and swaps whole under inverse,
keeps its colour under italic (no italic is drawn) and under underline,
which also draws an underline row (the glyph's row 15), and under dim is
drawn at 2/3 of each channel, rounded down. `48;5;8` to `48;5;15` draw the
bright palette entries, as xterm does.

| module or file | what |
|---|---|
| `screen/` (pax#118) | a cell is 64 bits: the glyph number (11 bits), its underline row (1 bit), the foreground and the background (25 bits each: a palette index 0–15, drawn through the palette so `OSC P` recolours it, or a direct 0xRRGGBB, drawn as itself) and the recorded blink; the front grid's words likewise, the cursor's bit 62 and the arrow's 63. `38;2`/`48;2` set a direct colour and leave bold and dim alone; `38;5`/`48;5` xterm's 256; `58;5;n`, `58;2;r;g;b` and the colon form `58:2::r:g:b` (the underline's colour) are read whole and drawn nowhere; `4:n` is the underline's style (0 off), every other colon a separator as before. Over a palette foreground dim, italic and underline substitute their colours as before; over a direct one italic and underline keep it and dim draws it at 2/3. A glyph written underlined over a direct foreground has its underline row: `prepare` copies its 16 bytes into the run slot once, row 15 lit, so the blitter's per-pixel path is unchanged; an erase (ED, EL, a scrolled-in row) draws none, as the VT draws none. A colour becomes a pixel value once a drawn cell (`prepare`). `cell_colour(x, y, background)` reads a cell's colour back, and whether it draws an underline row (kmain_screen's probe row) |
| `kmain_console`, `kmain_session` (pax#118) | programs start with `HOME=/ TERM=linux COLORTERM=truecolor PAX=1 PATH=/bin`; `../tools/linux-tty` gives the Linux side of every comparison the same |
| `../user/login` (pax#118) | a session keeps COLORTERM as found, as it keeps TERM (Ubuntu's login keeps TERM alone) |
| `../boot/screen.S` (pax#118) | `pax_screen_cells` two 320×128 grids of 8-byte cells (640 KiB), `pax_screen_front` one (320 KiB): 480 KiB more `.bss` than 4-byte cells; `pax_screen_run` 320 seven-word records (17,920 bytes, 5,120 more); there is no scrollback |
| `../tools/mkfont` (pax#118) | at most 2,047 glyphs, a cell's 11-bit glyph number (Spleen 8×16 is 690) |

Held by `tests/mpx3-screen` V10-V12 (a probe row of every colour form, dim,
italic and underline over a direct colour among them, its pixels and its
cells read back; pelt's `printf` of `38;2` and `48;5`, and
`COLORTERM=truecolor` at the console), `tests/mpx5-init` I22 (COLORTERM
after `/bin/login`), `tests/mpx5-screen` (the classes the console now draws
differently from the measured VT, named; the 256 colours held to xterm's
table) and `tests/mpx7-mux` (the colour samples xterm's exactly).

## px131 — what the kernel holds too long

Every system call and handler runs with IF clear until it returns (`notes/px131-long-kernel-paths.md` §3), so this
pass measures how long, ranks the paths, and makes three of them short.

| module | change |
|---|---|
| `latency/` (new) | the instrument, on only with `latency` on the command line (`start`, from `kmain_console` before interrupts go on): boot/isr.S's common path opens an interrupts-off interval on entry from IF set (its RIP, vector and %rax) and closes it on resuming a frame with IF set; `pax_irq_save`/`pax_irq_restore`, `pax_wait` and `pax_enter_user` likewise; `pax_lat_close` keeps the longest since boot and since the last read, a histogram by the cycles' highest bit, and since the last read the longest per system call number, vector and thread slot's irq_save sections; `sched_point` the longest gap between the scheduler's chances; `ticks` delivered against due by kernel/clock; `restart` ends the window |
| `procfs/` | `/proc/pax-latency` (entry 58; `ENTRIES` 64 with the accumulated proc reports): `latency off`, or the instrument's lines (`irqoff`, `schedgap`, `ticks`, `hist`, `sys`, `vec`, `slot`); opening it restarts the window |
| `sched/` | `latency.sched_point` in `preempt`, `kick` and `run_next`; `who` names a thread for it |
| `paging/` | `next_leaf`: the next present 4 KiB leaf in a range, an absent table stepped over whole |
| `vm/` | `unmap_range` and `cut_maps` visit only the leaves `next_leaf` finds (munmap of 1 TiB of nothing: 3 s to under 0.3 ms) |
| `process/` | `random_fill`: a buffer of random words, CPUID asked once |
| `user/` | `getrandom` a page at a time through a kernel frame and `uaccess.copy_out`; getrandom(2) gives at most 16 KiB a call (`GETRANDOM_CHUNK`; /dev/urandom's reads stay whole) |
| `trace_mem/` | `transfer` copies each piece with `uaccess.copy_in`/`copy_out`, not a byte at a time |

### px131, the second part — the clocks from the clock, device-driven wake-ups at once

| module | change |
|---|---|
| `timer/` | with `follow_clock` (`kmain_console`, the shipped kernel), `tick` sets the count to the larger of itself plus one and the ticks kernel/clock says are due since the tick was armed, so every deadline counted in ticks (CLOCK_MONOTONIC, CLOCK_REALTIME, sleeps, poll's, epoll's, a receive's and a futex's timeouts, TCP's, ARP's and DHCP's timers) is one in real time; `delivered` counts the interrupts themselves (`drift`, `mark`, kernel/latency's lost ticks). The test kernels count interrupts as before |
| `sched/` | `wake_urgent`: a thread a device's work woke (`wake_net`, `wake_input`, and `wake_pipes` from the network thread, which `block_net` names) goes to the queue's head marked urgent (`B_URGENT`, a bit a slot); `kick` and `preempt` switch to an urgent head when the running thread is not one; a thread keeps its mark while it runs and loses it when it leaves the CPU |
| `latency/` | lost ticks from `timer.delivered` |
| `xhci/` | `command` and `control` look at their completion before their deadline, so a stretch that carries the tick count past it does not quarantine a controller that answered during it |

### px131e — urgency gives way after a quantum's wait

| module | change |
|---|---|
| `sched/` | `B_QUEUED` (a bit a slot: in the run queue) and `S_STARVE` (the tick since which the queue's threads that are not urgent have waited with none of them run), kept by `enqueue`, `enqueue_front`, `dequeue`, `unqueue`, `run_next` and `start`. `starved` is true once that wait reaches `QUANTUM`; then `wake_urgent` puts the thread at the tail without its mark, and `urgent_waits` (what `kick` and `preempt` ask) answers no. `unqueue` also clears an ended thread's urgent mark, which would otherwise pass to the slot's next thread |

## px141 — sendfile and splice onto a pty (pax#422)

| module | change |
|---|---|
| `files/` | `sendfile` and `splice` have a branch for every `write_target` value. A pty's master or slave (10) is written by its own `write`'s rules (`pty_put_kernel`): each span of the file's frames or the pipe's ring goes to `pty.master_put` or `pty.slave_put`, what the other end's queue takes is counted, a short count once it fills, WAIT or -EAGAIN (the pty descriptor's O_NONBLOCK; SPLICE_F_NONBLOCK does not reach a pty, measured) when nothing fits; a slave asks the background rule first (`copy_job`, the console's px49 rule). `copies_to` names what the calls write: /dev/null, the console, a pipe or socket, a file, a block device's node, a pty; an eventfd, an epoll object, a file of /proc or /sys, /dev/dsp, /dev/full and a hung-up slave answer -EINVAL with the input's offset and the pipe's bytes untouched (a count of 0 and the end of the file answer 0 first; `splice` of 0 bytes answers 0), as Linux 7.2.4 answered each. /dev/full's `sendfile` was -ENOSPC and its `splice` a counted copy; the other refused targets, and a pty, fell through to a loop that counted the bytes, moved the input and wrote nothing. `splice` with an output offset onto a pty or a refused target is -EINVAL (Linux's; it was -ESPIPE) |
| `pty/` | `master_put` and `slave_put`: the master's and the slave's `write` with the bytes in kernel memory, by the same rules (`master_in`, `slave_in`) |
| `console/` | `master_put_kernel` and `slave_put_kernel`: IQ's and OQ's writes from kernel memory (`master_in`, `slave_out`; `byte_in` reads a byte of either memory) |

## dw02 — the entropy contract

getrandom's strict calls and the random devices answer RDRAND words or a refusal by name; the insecure path keeps
the old answer (`notes/dw02-the-entropy-contract.md`).

| module or file | change |
|---|---|
| `random/` (new) | the source's state, decided at the boot's first draw: `READY` (RDRAND, eight draws checked), `NONE` (no RDRAND), `STUCK` (the check refused its values), `FAILED` (a draw used its tries; latched for the boot); a draw is up to ten RDRAND executions, no carry, 0, all ones and a repeat refused; `strict_errno` (the one place a strict request consults readiness: 0, `EAGAIN` or `EIO`), `strict_word`, `strict_fill`; `insecure_word`, `insecure_fill` (RDRAND when ready, else the TSC's `fold`); the test words `pax.rdrand_fail=N` (armed after the check) and `pax.rdrand_stuck` |
| `../boot/fpu.S` | `pax_rdrand_step`: one RDRAND, the value into `pax_rand`'s word 0, the carry flag returned; `pax_rand`, kernel/random's sixteen words; `pax_rdrand` goes |
| `process/` | `random_word` and `random_fill` are kernel/random's insecure path (AT_RANDOM, TCP's and DHCP's words, `GRND_INSECURE`) |
| `user/` | `getrandom`: flags 0, `GRND_RANDOM` and `GRND_NONBLOCK` from the strict path (`-EAGAIN`, `-EIO`; `-EAGAIN` for `GRND_NONBLOCK`), `GRND_INSECURE` from the insecure path, 0 bytes answers 0, the staging frame zeroed; a random device's read is getrandom with `GRND_NONBLOCK` when its descriptor has `O_NONBLOCK` |
| `files/` | `is_random`'s contract restated; a random device's read takes `nonblocking` (px23's) for its `O_NONBLOCK` |
| `procfs/` | `/proc/pax-random` (entry 59; `ENTRIES` and `NONE` 64): `ready`, `source`, `reason`, `errno`, `rdrand`, `rdseed`, `tries`, `draws`, `retried`, `rejected`, `failed`, `folded`, `test` |

## px130 — the kernel's lines kept, read back, and spared the screen

| module or file | what |
|---|---|
| `kmsg/` (px130) | every kernel line as a record in a ring of 128 KiB (`../boot/console.S`'s `pax_kmsg_buf`): its sequence number, its time in microseconds (the tick count, CLOCK_MONOTONIC's clock: 0 until the tick starts), its level and facility, up to 992 bytes of text; a record that needs room drops the oldest whole; a line staged byte by byte (`stage`, `commit`) and a write to /dev/kmsg apart (`user_byte`, `inject`); a reader by sequence number (`first`, `next`, `at` with an offset hint, `next_at`) and one record formatted into `pax_kmsg_out` as /dev/kmsg reads it (`format_kmsg`) or as syslog(2) does (`format_syslog`, `syslog_len`); syslog(2)'s CLEAR mark and READ position; a waiting reader's `want` and the tick's `take_due`; dmesg_restrict (1 at boot); the console level (8 at boot; `quiet_at_first_program` and `past_boot` lower it to 5 under `quiet`; `set_console_level`, `console_off`, `console_on`). Imports nothing |
| `log/` (px130 change) | `at(level)` before a line's first byte (syslog's levels, `EMERG` to `DEBUG`; a line with none is at 4, warning); every byte staged in kmsg; the line's bytes to the screen and the wire (`serial.put`) when no session owns the screen and its level is below the console level, to the wire alone (`serial.put_wire`) otherwise, decided at its first byte; `end` commits the record; `inject` (a write to /dev/kmsg, on the console as a kernel line at its level), `past_boot`, `set_console_level`; `set_quiet` arms the drop at the first program |
| `serial/` (px130 change) | `put_wire`: `put` without the screen (the boot's record, then COM1's transmit ring or its wait, or the transcript kept without a UART); its body is `put`'s after the screen, written out again rather than shared, so `put` keeps its whole body (px129) |
| `signal/`, `user/`, `process/` (px130 change) | a program's ordinary life at `log.INFO`: a death by a signal's default action, a death by a fault, an exec, an exit and a thread's, an `execve` that ended threads, the -ENOSYS, -EBADF and -EFAULT lines, the census lines (a full tree stays a warning) |
| `user/` (px130 change) | `syslog(2)` (103): actions 0-10 as syslog(2) gives them, every one but READ_ALL and SIZE_BUFFER root's and those two too while dmesg_restrict is 1 (asked first); READ waits as a pipe's reader does; `loglevel=N` read at `start`; a write to /dev/kmsg (target 11) and to a setting of /proc/sys/kernel (target 12); a writev to /dev/kmsg is one record |
| `files/` (px130 change) | `/dev/kmsg` (mem's 1:11, 0644, inode 0x15): kind K_KMSG, its open file's offset word the reader's record number and ring offset; a reader held to dmesg_restrict at open (-EPERM), a user's write to the mode (-EACCES); one record a read (-EINVAL for a buffer it does not fit), -EAGAIN or a wait at the end, -EPIPE once for a reader the ring overtook; SEEK_SET, SEEK_END and SEEK_DATA with offset 0 (-ESPIPE for another offset, -EINVAL for another whence); poll; a write a record at its `<N>`'s level and facility (LOG_USER for none or for the kernel's); `setting_write` |
| `procfs/` (px130 change) | `/proc/sys/kernel/dmesg_restrict` and `/proc/sys/kernel/printk` (four tab-separated numbers), both 0644 and root's to write (entries 60 and 61; `ENTRIES` and `NONE` 64) |
| `sched/` (px130 change) | `wake_sleepers` makes every pipe waiter ready when a record came while a log reader waited |
| `console/`, `ahci/` (px130 change) | the bytes they wrote to COM1 inside a kernel line go through `log.put_byte` |
| `kmain_console.lu` (px130 change) | `log.past_boot()` as the first program starts |
| `../boot/console.S` (px130 change) | `pax_log_line` (4 words: level, route, ownership and first fatal record plus one), `pax_kmsg_state` (32 words), `pax_kmsg_buf` (128 KiB), `pax_kmsg_line`, `pax_kmsg_user`, `pax_kmsg_out` |

## px126 — process slots: 64 to 1024

The urgent and queued flags each occupy sixteen 64-bit words, separate from the scalar state.
A slot selects its word and bit independently, so slots above 63 do not alias lower slots.
The high-water, deadline and refusal counters use distinct scalar words; urgency still yields
after a quantum when a non-urgent thread is waiting.

| module or file | what |
|---|---|
| `sched/` (px126 change) | 1024 slots (64 before); a slot costs what it holds while it lives: a thread its kernel stack (four frames) and its FPU area (one), a process its area too (twelve frames, mapped at `0xffffd04000000000 + s * 64 KiB` in PML4 slot 416 while the slot leads a process, the span's top 16 KiB never mapped; MAIN's at `start`; a thread of a group and a kernel thread have none, and asking one's is a named panic; `exec_alone` moves the leader's frames to the caller's span instead of copying 48 KiB); every page table both regions need taken at `start` (32 each, so the frames line stays balanced); every walk of the slots stops at `top` (one past the highest slot not free); the tick and every switch walk only when a deadline has come (`S_WAKE_AT`, lowered by each wait that gets one); `pax_pid_hint` (`pid mod 4096` to the slot) before any walk in `live_slot`, `proc_slot`, `tid_slot`, `trace_live`; `process_ends` marks the children whose groups it may orphan in a slot word (the 64-bit mask it kept was wrong past slot 63); `first_refusal`: the first of a run of clones refused for want of a slot; `NO_AREA` |
| `fpu/` (px126 change) | an area per live slot, taken with the slot's kernel stack and given back with it (`area_new`, `area_free`); `start` takes the template's and slot 0's (64 frames, every slot's, before); a slot switched or asked with no area is a named panic; `slots` for sched's check |
| `process/` (px126 change) | a fork whose area finds no frames is refused by name (`no frames for a process's area`, -EAGAIN); `no free process slot` is written for the first refused clone of a run and not for the ones after it until a slot is free again (each still -EAGAIN) |
| `procfs/` (px126 change) | a task reference's slot in sixteen bits (seven before); the task walks stop at `sched.top()` |
| `vm/` (px126 change) | `cut_maps` walks to `sched.top()` |
| `trace_state/` (px126 change) | 1024 slots |
| `../boot/sched.S` | `pax_threads`, `pax_siginfo`, `pax_debugregs` and `pax_trace_state` for 1024 slots; `pax_procs` gone (3 MiB at 64 slots); `pax_slot_words` (two a slot) and `pax_pid_hint` (4096 words): 1.9 MiB of `.bss` in all where 64 slots took 3.1 MiB |
| `../boot/fpu.S` | `pax_fpu_state` 1032 words |

## px146 — /proc/pax-security: each protection and its state

What stands between PAX's kernel and a security boundary, read at each open
from the registers and the live page tables where it can be measured, and from
the kernel's fixed policy where it is policy. Nothing here turns a protection on
or off; the file only says where each stands.

| module | change |
|---|---|
| `procfs/` | `/proc/pax-security` (entry 63; `ENTRIES` and `NONE` 64), 0444: one `name state` line a protection, `on` when it holds: `nx` (IA32_EFER.NXE), `wp` (CR0.WP), `smep`, `smap` and `umip` (CR4; `absent` when CPUID has none), `kernel-wx` (no leaf of the kernel half both writable and executable, walked in the reader's tables), `kstack-guard` (the reading thread's kernel stack mapped and its guard below unmapped), `ist-guard` (an unmapped page below each IST stack), `kpti` (the reader's tables carry none of the kernel half), `ibrs` (IA32_SPEC_CTRL.IBRS where leaf 7 enumerates it), `arch-capabilities` (IA32_ARCH_CAPABILITIES as the CPU reports it, or `absent`), then the fixed policy: `aslr`, `user-wx` (no user mapping both writable and executable), `stack-nx` and `null-page` (`paxsec`, one function a group of lines) |

`tests/mpx12-security` (run by `tests/mpx3-user` as U11) holds the file to what
can be seen from outside it, per tier and firmware, under KVM with `-cpu host`,
TCG with `-cpu max` and TCG with `-cpu qemu64`: the halted machine's EFER, CR0
and CR4 and its `info tlb`, CPUID read in ring 3, the image's symbols, and a
ring-3 witness for each protection a program can observe (a call into a
read-write page and onto the stack, SGDT, an RWX mapping, a mapping at address
0, two runs' addresses).

## px159 — a wake-up for the readers of what changed; 64 KiB socket buffers

A change to a pipe's buffer, a socket's, a pty or an eventfd wakes only the threads whose calls looked at it, at the
head of the run queue and marked urgent, under px131e's bound. A UDP datagram or a new kernel log record does not
wake a reader waiting only on these objects. See the exception for mixed and wide waits below.
Beside a process that only computes, a byte's round trip between two processes over a pipe, a socketpair or a pty
took about 10 ms (the hog's turn ahead of it); it now takes what it does with no hog, tens of microseconds. A socket's buffer holds
64 KiB each way, as a pipe's does, so a 19 KiB frame crosses in one write and one read. It takes its frames as bytes are written
to it and gives them back with its last end, so an idle pair (a shell's spawn keeps one until the child's `execve`) holds none.
When no frame is free, a stream write takes the bytes that have frames and a message is refused whole (-ENOBUFS).

| module or file | what |
|---|---|
| `sched/` (px159) | `wait_key(class, i)` and `wait_other`: what the running call looked at, into its slot's third word (`W_KEYS`; `KEY_BUF` a pipe or socket buffer, `KEY_PTY` a pty, `KEY_CON` the console's input, `KEY_EVT` an eventfd's counter; 62 buckets of a hash, bit 62 an object not named by a bucket); cleared by `syscall_begins`; `settle_keys` at `block_pipe_until` and `block_pipe_eintr` makes a wait that named nothing, or more than 16 buckets, a wait on every change; `wake_obj(class, i)`: the waiters whose word has the object's bucket made ready by `wake_urgent`, a waiter on every change as `wake_pipes` would, the rest left waiting; `wake_input` wakes a PIPE waiter only when its call looked at the console's input (or waits on every change); `shielded`: an urgent thread holds off other urgent ones for its first millisecond of run only (`URGENT_RUN_NS`, by the TSC since its switch; by the tick before the TSC's rate is known) |
| `files/` (px159) | the WAIT returns of a pipe's and a socket's read and write (`pipe_recv`, `msg_writev`, `pipe_put`), an eventfd's (`event_read`, `event_write`), the console's timed read and a pty slave's read name what they wait on; `node_poll` names each descriptor `poll` and `epoll_wait` ask of (`wait_on`); a read's room and a write's bytes wake that buffer's waiters (`wake_obj`), and so does an eventfd's counter; `wait_room` for kernel/user's whole `writev`; `SOCK_PAGES` 16 (65536 bytes a direction, one frame before), `sock_new` marks a socket's buffer (`P_SOCK`), which `room_wanted` reads (one byte of room for a socket, PIPE_BUF for a pipe); a socket's buffer is made with no frames (`pipe_make`), takes them as bytes are written (`ring_frames`: a stream what has frames, a message whole or -ENOBUFS) and `pipe_settle` frees those it took |
| `pty/` (px159) | `master_read`, `master_in`, `slave_in` and `slave_took` wake the pty's own waiters (`wake_obj`); their WAITs name the pty (`waits`) |
| `user/` (px159) | a `writev` to a pipe or socket that must wait for room for its whole sum names that buffer |
| `../boot/sched.S` (px159) | `pax_slot_words` three words a slot (two before) |

## Reading the mount table

`kernel/fstab_parse` scans a bounded line, decodes the option flags and compares an ext volume label.
It runs both in `kernel/fstab` at boot and in the system commands built by `tools/mkmount`. Only the
boot reader changes boot status, guards failed points and sets writeback policy. `/proc/pax-fstab`
records that history; `/proc/self/mounts` lists the current mounts.

## One way into the file systems: kernel/volume

kernel/tree's second store, kernel/fstab's mounts and its flusher, kernel/files' mount lines and
`mount(2)`, and kernel/procfs' `/proc/fs/jbd2` ask `kernel/volume` for everything a mounted volume holds.
It is the only module that calls kernel/ext2 and kernel/journal (the journal's white-box guard kernel,
`kmain_journal_guard.lu`, aside), so a second on-disk format has one place to sit beside ext2. Today each
of its items is ext2's or the journal's own, under the same name (the journal's four with a `journal_`
prefix), and it keeps no state: nothing a volume does changed when the callers moved onto it.
`tests/mpx6-ext2`'s SEAM-CALLERS row fails by name on any kernel source that reaches ext2 or the journal
another way. The extent profile came in the same way: `mount_as` carries the type a mount names (4 for `ext4`,
read-only extent trees) and `LOOKUP_BAD` is how a damaged extent directory's lookup reaches kernel/tree as EIO
rather than absence; every older item is as it was.

| module or file | what |
|---|---|
| `volume/` | the 67 items kernel/tree, fstab, files and procfs use, each forwarded to kernel/ext2 or kernel/journal |
| `ext2/` | its header names kernel/volume as its only caller |

## The file system's call-scoped words, each processor's: kernel/scratch

A few words of the file system belong to one call only: the path a call copies in, the fd/ entry its walk followed,
the request record a disk is handed, raw I/O's bounce frames, the partition table reader's position and sector
frame, `/proc/partitions`' text sink, the disk, device or controller a driver has selected, and a directory entry's
name or a probed label that ext2 hands back. Each was one set every processor shared. Each is now the calling
processor's: `kernel/scratch` gives every processor 1 KiB of `boot/tree.S`'s `pax_scratch`, indexed by
`percpu.index()`, and `pax_kbuf` is 8 KiB for each processor. ext2's write-span memo became a parameter of `wrote`.
Nothing leaves the kernel lock, and nothing a call does changed: on one processor a call finds its words where it
left them, as before. tests/mpx6-smp's FS-CENSUS row holds every item of the file system's shared state to its
line and guard in notes/fs-census.tsv (notes/smp-fs-scratch.md says more).

| module or file | what |
|---|---|
| `scratch/` | each processor's share (`word`, `put_word`, `addr`) and the words' indexes; CPUS repeats kernel/smp's MAX |
| `files/` | `raw()` is this processor's 8 KiB of `pax_kbuf`; the fd/ note (`fdl_note`, `fdl_read`) is three scratch words |
| `ext2/` | `wrote(v, blk, dst)` takes the address `wspan` gave; a name `entry_at` copies out and the probed label are scratch |
| `block/` | the request record, the bounce frames, the table reader's disk and window, and the partitions sink; the table reader's sector frame is each disk's, eight taken at `start` |
| `vblk/`, `nvme/`, `virtio/` | the selected disk's, controller's and device's words |
| `boot/tree.S`, `boot/user.S` | `pax_scratch` (1 KiB × 64) and `pax_kbuf` (8 KiB × 64): 576 KiB more `.bss`, 144 frames at boot (and block's seven more sector frames) |


## Bounded range shootdowns

`kernel/tlb` collects up to 256 consecutive PTE changes in one processor-local batch. The mailbox carries a
page-aligned start and the page count minus one in its low twelve bits, under operation 5. A target invalidates
up to 32 user pages individually; larger user ranges reload CR3. Kernel-half ranges always use per-page INVLPG,
since their entries may be global. The old single-page operation and STOP keep their meanings.

A caller starts the batch holding the kernel lock or its space's mm word and keeps local interrupts disabled
through its end. The fixed frame list belongs to that processor, rejects nesting and allocates no runtime memory.
Removed frames remain reserved until every target answers. Capacity, an address gap, the normal end and partial
failure each finish the current range before any queued frame is returned. Borrowed file frames are never queued.

`paging.unmap` and `protect_user` remain synchronous. Their explicit batched variants require a matching batch;
VM range unmaps end before releasing mapping records or file holds. Mprotect also ends its batch on a partial
allocation failure. Stack and process-area unmaps batch while the kernel lock still guards their metadata and
shared page tables. Freeing an already departed, unloaded user space is unchanged.

`pax_tlb_batches` reserves 4096 bytes for each of 64 supported processors: 256 KiB of payload, plus possible initial
alignment. BATCH-LAYOUT holds the constants, processor indexing and assembly reservation together. MEM-SHOOT-BATCH
bounds a fully present 1024-page unmap to four completed requests. MEM-TLB warms the last page of 1, 32, 33, 256,
257 and 1024-page ranges before unmapping or removing access, and requires each later reader to fault.


## Mid-call waits off the kernel lock, and exec's memory half

Before a call's first effect, `sched.mm_restart` records the thread id, leader, space owner and owner id,
CR3 and leader's exec generation. It checks this identity before each `mm_try`. If the word is busy or reserved
for another live thread, it gives the kernel lock back, waits in `mm_wait_free` and takes the lock again. Only
scalars cross the wait. A caller ended or moved to another space returns `(0, 0)` before touching user memory.
The first waiter reserves the word. A later restart cannot take its turn, even after four waits. The kernel lock
still covers the final futex value check through the park. The memory calls' separate `mm_take_entry` can still
wait under the lock after four tries, as can teardown and access to another process's space.

As for thread exit, the bound is ten seconds from the first blocked try, measured by the calibrated TSC (a
40 billion cycle fallback without a clock). A live caller still blocked at the first retry past that bound panics;
no call substitutes an errno. A delayed processor that finds its word available succeeds even then. If the host
stops an owner for more than ten seconds while a waiter keeps running, that owner can look stuck too.

The `futexoff` boot in `tests/mpx6-smp` forces a private anonymous mapping to hold the word through four actual
waits by a sibling. Only this image shortens the wait quantum. It checks the locked acquisition and the whole
hold, the waiter order, the reservation under contention and a retake after the deadline with the word free.

Each call site that waits mid-call was converted on its own, with its preflight before the wait and its effects
after it: stat and directory calls, regular-file copies (a replaced descriptor is checked again), open (the path's
input before the wait, the cross-space completion under the lock), page faults (acquired before the fault is
classified; an ended caller departs), futex (the word given back before the atomic park), clone (given back before a
trace or vfork handoff), the caller's usage snapshot before user output, and a caller ended during off-lock work,
which departs before tracing or signals. File-system functions stay under the kernel lock even when their entry
waited off it. notes/mm-contexts.json declares all 219 mm acquisition and access contexts, 13 restartable and
206 nested or kept under the lock, each with a digest of its whole call closure; MM-CENSUS (f) is red on any undeclared, changed or
misclassified one.

Exec (`process.run_file`) is three phases. Under the kernel lock, `prepare_exec` checks the file and the ELF, records
its program headers and the scalar facts the stack needs, and copies the arguments into the calling processor's exec
context. `build_exec` creates the new root while the lock is still held, then gives the lock and builds the image and
stack under the context's own word: only memory work, with no tree, file or process-area access. Back under the lock
the caller is checked again (`execctx.same`) before the old space's word is taken and the build is published; a
build that is not published is freed once, off the lock (`free_exec`).

| module or file | what |
|---|---|
| `sched/` | `mm_snapshot`, `mm_same`, `mm_try`, `mm_restart`: the shared pre-effect retry |
| `user/`, `files/`, `futex/`, `signal/`, `process/` | each call site's preflight before its wait and its effects after; `mm_take_entry` |
| `execctx/` | one unpublished exec context for each processor in `boot/sched.S`'s `pax_exec_builds` (4 KiB × 64, 256 KiB of `.bss`): the pending root, the caller's identity, the program headers and stack facts, and the word that guards the build; the private argument frames (pax#718: a vector page a processor beside it, `pax_exec_args`; only the frames the bytes reach) taken in preparation and given back when the build ends; `require_word`, `require_space` and `require_island` refuse a build that does not hold its own word or carries another |
| `process/`, `elf/` | `prepare_exec`, `build_exec`, `free_exec`, `run_file`'s publication; `elf.alloc_exec` and `page_exec` map the new image under the build word |
| `tlbmail/` | the mailbox mechanics (`pending`, `complete`, ranges, STOP) shared below kernel/tlb and the test words, without an import cycle |
| `testwords/` (test build) | exec's test controls and the ownership check on every off-lock page-table write |

tests/mpx6-smp's MM-MIDCALL-OFFLOCK holds the locked share of the mid-call waits under 1% of the window. MEM-RESTART
forces the retry's windows with a group's end and a sibling's exec and requires no try with a stale identity and every
effect exactly once. The `execspace` kind boots the test kernel at 1, 2 and 16 processors through ordinary, competing,
killed and allocation-failing execs. FS-CENSUS (d) walks every function that gives the kernel lock for a call
(`process.build_exec`, `process.free_exec`, `sched.mm_restart`, `user.mem_call`, `user.mm_take_entry`) and is red when
anything guarded by the kernel lock is reached from one.

## How much a new program may be given: execve's argument limits (pax#718)

`execve` and `execveat` take a vector when its strings with their NULs, eight bytes for each pointer the caller passed
and the filename given to the call with its NUL come to at most a quarter of the stack limit (never under 131,072
bytes, never over 6,291,456), and no string with its NUL is over 131,072 bytes; no count limit but that total. Through
a `#!` line the vector the interpreter is given is charged the same way: its strings, the caller's pointer count (not
the rewritten one) and the filename once more. That is Linux's rule, measured on Linux 7.2.4 at eight stack limits;
`tests/mpx3-args` holds every answer equal to the host's Linux at the same stack limit. At PAX's fixed 1 MiB stack the
total is 262,144 bytes, the number a C library's `sysconf(_SC_ARG_MAX)` already reported from the stack limit. Until
pax#718 PAX took 65,536 bytes of strings and 4,096 strings a vector, a quarter of what that number promised, so
`xargs` and `find -exec … +` built lines PAX refused.

Past a limit the call answers -E2BIG with nothing of the caller changed. -ENOMEM is a request within the limits for
which no frame is left now (a retry may succeed): each limit is checked before a frame is asked for, so a request over
a limit is never -ENOMEM while memory is free. Neither writes a kernel line; both are Linux's own answers.

**One difference from Linux, on purpose.** Below a 256 KiB stack Linux still takes up to its 131,072-byte floor, so it
takes a vector its new stack cannot hold, and the program dies of SIGSEGV after the point of no return (measured at a
64 KiB stack: a 60 KiB vector is taken and its program killed). PAX refuses such a vector at the call with -E2BIG
(`process.arg_limit`: never more than the stack holds beside the words the limit does not charge), because a call that
answered yes must not fail later. PAX's stack is fixed at 1 MiB today, where the two rules agree.

The strings go straight from the caller's memory into frames the calling processor's exec context owns, a page's part
at a time: boot/tree.S's `pax_scan_nul` finds the NUL inside the part and one copy moves it, and each user page is
checked readable first under the space's mm word, so a string whose NUL is a mapped page's last byte is taken whole
without the next page being asked for, and one that runs into an unmapped page is -EFAULT before a byte of that page
is read (the kernel never faults on a caller's address). A frame is taken only when a byte reaches it: two for an exec
whose strings fit in 4 KiB (the filename's and one), where the store before took seventeen at every exec. The memory
island writes the new stack from the frames, each pointer from a scan of its string, and frees them. `pax_argbuf`
stays for the programs the kernel itself starts.

| module or file | what |
|---|---|
| `procfs/` | `arg_max`: a quarter of RLIMIT_STACK's soft limit as `rlimit` answers it, clamped as above |
| `process/` | `arg_limit` (`arg_max`, never past what the stack holds); `copy_vector` and `copy_string`: the vectors into private frames, each pointer and string charged as it comes; `interp_args` writes a `#!` line's front just before the strings that stay, so no byte moves; `ptrs_exec` takes each pointer from a scan of its string |
| `execctx/` | the vector page (`ARG_SLOTS` frames from offset 0: the filename's frame, room for a `#!` chain's fronts, the strings from `STR_AT`), `arg_frame` (a frame when a byte first reaches it, counted before anything can fail), `arg_strlen`, `args_release` |
| `uaccess/` | `string_in` a page's part at a time (the scan, then one copy); `word`, a vector's pointer read with one page check |
| `../boot/tree.S`, `../boot/sched.S` | `pax_scan_nul`; `pax_exec_args` (4 KiB × 64, 256 KiB of `.bss`) |
| `../tests/mpx3-args` | ARGS-LINUX, ARGS-INTACT, ARGS-SYSCONF beside the host's Linux; the page-edge rows |
| `../tests/mpx6-smp.d` | EXEC-BUILD-LAYOUT derives the vector's capacity from the stack limit and the `#!` room from SCRIPTS and HEAD; MEM-EXEC-STACK forbids a call a staged byte; MM-EXEC-OFFLOCK requires the copy straight into private frames; MEM-EXEC-SPACE counts two frames an ordinary exec, MEM-EXEC-ARG-FAIL refuses each of the seventeen allocations a 70,000-byte vector takes |

## An exec's stack promised, backed at its first touch

Under strict commit a program's 1 MiB stack is still charged in full when it is made (by `execve` or as a program
the kernel starts), so a touch of it can never fail, but only the pages its initial vector fills (one for most
programs) are backed then; every other page is backed at its first touch. kernel/frames keeps one more count beside
the free frames: the frames promised. `charge(n)` promises n when that many free frames are not promised already, and
is the only place a promise is made; `alloc_promised` takes a promised frame and cannot find none; `free_promised`
gives a frame back as a promise; `uncharge` gives promises back. `alloc` and `alloc_below`, every other take, refuse
when every free frame is promised (the floor), so memory runs out at the same point as before, and a promise is
always kept.

A promise lives in the space that holds it. A stack page promised and not yet touched is a page-table leaf with P
clear holding PROMISED (kernel/paging, bit 11, the third bit a leaf leaves to software); a page backed from a promise
keeps the bit in its present leaf. Every walk that asks P sees no page there. A first touch (a fault, a system call's
checked copy, a debugger's access) backs the page from its promise (`back_promised`); MADV_DONTNEED turns a backed
page back into a promise (`drop_promise`); a cut (munmap, MAP_FIXED, mprotect to PROT_NONE, mremap's shrink or move)
gives the cut part's promises back (`unpromise`); a fork's copy charges the promises it copies (`copy_user`: a
refusal is the fork's -ENOMEM, everything given back); and `free_user` gives back the promises of any space it frees,
so an exit, an exec's old space and a build that failed need nothing more. kernel/vm keeps the stack's range as an
ordinary range backed on touch (`reserve_stack`). `/proc/meminfo`'s MemFree stays every frame not in use; MemAvailable
leaves the promised frames out.

| module or file | what |
|---|---|
| `frames/` | the promised count under the frames word; `charge`, `uncharge`, `alloc_promised`, `free_promised`, `promised`, `available`; the floor in `alloc` and `alloc_below` |
| `paging/` | PROMISED; `promise_range`, `promises`, `unpromise`, `back_promised`, `drop_promise`; `free_user` and `copy_user` count promises, `map_user` over one gives it back |
| `vm/` | `back` takes a promised page's frame; cuts give their promises back (`unpromise_lazy`); `reserve_stack`; no stack is remapped (strict commit keeps it where its promises are): refused by name, -ENOMEM |
| `process/` | `map_stack_exec` charges the stack and backs the pages `exec_stack_floor` says the vector fills, marking the rest; programs the kernel starts the same (`map_stack`); fork backs a CLONE_CHILD_SETTID word on a promised page of the copy |
| `procfs/` | `/proc/meminfo`: MemAvailable is free less promised; Buffers is the block cache (`block.buffers`), Cached the frames the file tree holds (`tree.held`: file pages, shared memory, their index and directory frames); SwapTotal, SwapFree and SReclaimable are 0 |
| `kmain_console.lu` | a promise outstanding when every frame is back after a run is a named panic |

tests/mpx2-frames F10 exercises the count and the floor with every frame free. tests/mpx6-vm counts what an exec'd
image takes at its start against its own image (VM-EXEC-FRAMES), and STACK-DEEP, STACK-FAR, STACK-FORK and
STACK-VFORK compare a deep stack, a far first touch, a fork's copy and a vfork child's pages with Linux's answers;
STACK-COMMIT fills a 256 MiB guest to the floor and requires every promised touch to succeed. tests/mpx6-smp's
STACK-SMP-ONCE releases a thread a processor over 64 untouched stack pages at once and requires each page backed
once.

## Where a woken thread joins the queue, and how long a sleep is (pax#852)

A thread woken by its deadline (a sleep, a poll or epoll_wait timeout, a timed receive or futex wait) or by a futex
used to join the run queue's tail. It then waited for every ready thread ahead of it to have a quantum: beside 48
threads that only compute on 16 processors, a 1 ms sleeper woke after 6 ticks every time. An urgent wake (a pipe, pty,
socket or console reader, the network thread) went to the head but never interrupted a busy processor; with every
processor busy it waited for its waker to block or for some processor's tick. A sleep's deadline was rounded to the
tick after the next one, so a 1 ms sleep took two tick boundaries (19 ms) even on an idle machine.

- A timed wait ends at the first tick at or after its deadline, with no extra tick. kernel/timer's `after_ns` places
  the deadline inside the current tick by the clock's reading at CPU 0's last tick, so the wait is never short of
  its deadline and needs no tick more. An absolute deadline is measured against the clock itself, which counts ticks,
  so it ends at the first tick whose reading reaches it. The console's inter-byte VTIME is counted from the last
  byte's tick, whose position inside that tick is not kept, so it still adds one tick.
- A timed or futex wake joins as urgent (`wake_timed`) when it is a process's thread whose wait spanned a tick and
  whose run before the wait was under 1 ms (`interactive`; `note_wait` keeps each slot's wait tick, its cycles then
  and its run before it in three new slot words). A thread that computes 1 ms or more between waits keeps the tail.
  One that computes less gets at most one urgent timed wake per tick, so at most a tenth of a processor. The existing
  bound still covers urgency as a whole: once a non-urgent thread has waited a quantum with none of its kind run,
  and urgent threads have taken a turn for each processor that runs threads in that wait, every urgent wake joins
  the tail. Kernel threads keep the tail.
- The bound counts a wait only when urgent threads took a turn for each processor that runs threads during it
  (`starved`: `S_URGENT_RAN` counts urgent switch-ins since the wait began, against `smp.active`). CPU 0's tick, which
  wakes the sleepers, could find a quantum gone with nothing run at all, when the host had not run the machine and
  the clock's ticks came at once (under TCG at 16 processors, 14 of the 16 timed wakes that kept the tail). And a
  thread woken from its own sleep that then wakes a futex's waiter is urgent itself, so its one turn armed the bound
  whenever its tick met the end of the others' quanta: under KVM at 4 processors, with sleeps a tick longer, every
  one of the waiter's 20 wakes kept the tail that way. A real flood of urgent wakes still takes a turn per processor
  within microseconds, and on one processor the rule is unchanged.
- An urgent wake that finds no idle processor interrupts exactly one busy processor (`share`'s `ask_busy`): among the
  processors that may take the thread and run one that is not urgent, the one whose thread has run longest. Its
  `kick` takes the urgent thread and sends the interrupted one to the tail, as its tick would. `S_ASKED` allows one
  RESCHED per wake.

| module or file | what |
|---|---|
| `timer/` | `after_ns`; `tick` keeps the clock's reading at CPU 0's tick (`last_ns`), and the TSC read just before it (`last_tsc`), from which `after_ns` counts where it may (the `timer/` row above) |
| `user/` | `sleep_until`: a relative sleep through `after_ns`, an absolute one to the first tick whose reading reaches it |
| `ready/`, `futex/`, `socket/`, `console/` | poll's and epoll_wait's timeouts, FUTEX_WAIT's (FUTEX_WAIT_BITSET's against the clock), a datagram receive's and VTIME's first wait, through `after_ns` |
| `sched/` | `wake_timed`, `interactive`, `note_wait` (slot words `W_WAITED`, `W_CPUAT`, `W_BURST`; eight a slot); `ask_busy` and `S_ASKED`; `starved`'s `S_URGENT_RAN`; `wake_sleepers` and `futex_wake` wake through `wake_timed`; `tail_why` for the test build |
| `../boot/sched.S` | `pax_slot_words`: eight words a slot |
| `testwords/` | `dispatched`, `timed_woke`, `urgent_woke`, `resched_sent`, `timed_tail`: no-ops as shipped, counted by the test build |

tests/mpx6-smp's wake kind (the test build at 4 and 16 processors) counts events rather than measuring time.
SLEEP-TICKS checks that a 1 ms sleep started just after a tick crosses one tick boundary. WAKE-DISPATCHES runs 2N
spinners on N processors and checks that a thread woken by its deadline or a futex runs at the next dispatch, not
behind the N queued spinners. URGENT-RESCHED keeps every processor busy and checks that each urgent wake of a pty's
reader interrupts exactly one processor.

## A commit is counted only after its blocks are on the disk (pax#907)

A disk's chain (kernel/block: the FIFO of copies, FLUSHes and MARKs that keeps ordered writes off the kernel lock) keeps
its entries in a ring of 32 frames, 64 entries a frame. The ring used to be taken at the disk's first use and kept
with gaps when memory was short; an entry that reached a missing frame took one then, and when that failed too a
FLUSH was dropped without a word and a MARK's ticket came back 0, which reads as reached and successful. A journal
commit could then be counted, its blocks let go and fsync answer 0 before the commit block was on the disk.

Now `ring_up` takes a disk's request frame and its whole ring together when the disk comes up (after every disk's
record is made and its table read; a USB disk when it attaches): 33 frames, 132 KiB a disk, 264 frames for eight
disks, or none kept. A frame that cannot be had gives back every one taken, says so once, and leaves the disk with no
chain: its writes, FLUSHes and journal commits are made and waited for as they were before the chain (`request`,
`flush`, kernel/journal's `commit_now`). No disk changes path after it comes up, so none changes inside a run, and
nothing on the chain's path takes a frame while the system runs.

A ticket says which: 0 is a disk with no chain (nothing appended, nothing to wait for); `REFUSED` is a chain that
could not take a MARK (`reached` yes, `status` and `ch_wait` -EIO, never success). `ch_flush` and `ch_barrier` answer
-EIO for a FLUSH not appended. kernel/journal fails a commit (the journal aborts, its blocks kept) when its barrier
before or after the commit block, a checkpoint barrier, an empty commit's FLUSH or its MARK cannot be appended, and
applies a commit (`finish`) only through a MARK's ticket. A plain volume's sync whose barrier between classes cannot
be appended leaves the later classes dirty and answers -EIO; `write_now` FLUSHes under the lock instead.

| module or file | what |
|---|---|
| `block/` | `ring_frame` (every ring frame taken there), `ring_up` and `ring_refused`; `aio` only reads D_AIO; `ch_put` takes no frame; `REFUSED`, `marked`, `chained`; `ch_flush` and `ch_barrier` answer; `ch_mark`, `reached`, `status`, `ch_wait`, `run` and `write_now` tell no chain from a refused append |
| `journal/` | `commit_start`: `commit_now` on a disk with no chain, every barrier and MARK checked before anything is counted; `finish` takes only a MARK's ticket |
| `kmain_journal_wx.lu` | the guard-cut row's chain wait answers a FLUSH that was not appended |

tests/mpx6-journal's JQ rows boot a test kernel (tests/mpx6-journal.d/kmain_journal_ring.lu) built on a copy of
kernel/ with tests/mpx6-journal.d/jq-words.patch applied, which refuses chosen ring frames when they are taken or one
chosen append, so the shipped kernel carries no test word. tests/mpx6-smp's CHAIN-RING holds the ring to whole or
none, reserved only at a disk's bring-up.

## A file block that cannot be read ends the copy (pax#652)

kernel/tree's `span` answers a count of 0 when a file's block cannot be had: a disk's read error, a block pointer
past its volume's end, no buffer. `tree.read` stopped there and answered what it had, but four other loops added
the 0 to their progress and asked again, under the kernel lock with interrupts off, so the machine stopped:
`sendfile` onto a block device's node or a pty, a pipe, the console or /dev/null; `file_put` (`sendfile` onto a
regular file, `copy_file_range`, and `splice` from a file, which is `sendfile`); and `elf.load`, the kernel's own
exec of init= and of /etc/pax-run's programs. execve(2) copies a program through `copy_exec`, which already
checked.

| module | change |
|---|---|
| `files/` | `sendfile`: each target's loop stops at a span of 0; what was copied before it is the answer, the offset moved by that much, or -EIO when nothing was (a target that took nothing keeps its own rule first). `file_put`: a span of 0 ends the copy as a failed write does, its error -EIO: -EIO when nothing was copied, else a short count |
| `elf/` | `load` answers (the entry, 0), (0, `LOAD_FRAMES`) out of frames as before, or (the span's file offset, `LOAD_READ`) when a span of the file came back empty |
| `process/` | `exec_span`: on `LOAD_READ` the line `user: exec <path>: refused: the file could not be read`, then at INFO `user: exec <path>: file byte <n> could not be read`; the space and the open file are freed as when out of frames, and the caller goes on (a run list's next line runs) |

A successful copy takes the same path as before, with one comparison a span. tests/mpx6-ext2's E14
(tests/mpx6-ext2.d/spin.py) boots one row a target, each from a file whose block pointer is past the volume's end
or whose block's sector fails every read (QEMU's blkdebug), and fails a row that is silent 30 s after its call.
SPAN-ZERO (tests/mpx6-ext2.d/span-zero.py, with SEAM) holds every file span read in a loop under kernel/ to a test
against 0 that leaves the loop before the count is used.

## A failed command fails the journals of the volumes it touched (pax#901)

Each device record keeps D_JFAULTS (word 41): the failed commands a journal on that device cannot outlive. A command
that fails is counted there once, where it finished (`request`, a waited request; `flush`, a waited FLUSH; `reap`, a
request finished off the lock, the cache's or a chain's), after the ordinary books, by `failed_command`:

- a write: on the device it was made through and on every other claimed device of the disk whose sectors it reached
  (by the difference of the starts, never an end's sum; every claimed one when its extent is not inside the disk), so a
  raw write through `vda` into a mounted `vda1`, one across `vda1` and `vda2`, or one through `vda1` into a mounted
  `vda` counts where it landed, and a write the cache's eviction makes for one volume while another reads is the
  first volume's;
- a FLUSH (no sectors): on the disk and on every claimed device of it;
- a read: on its device alone, unless it was made for a checked extent plan (`get_for_plan`), for a regular file's
  reader (`payload_block`, `read_data_run`, and at `reap` the cache's own queue, which reads only `prefetch`'s file
  data) or for a device node's raw read (`rw`, `rw_pages`, and at `reap` a chain, which reads only for `raw_start`).
  Metadata, the journal's own blocks, a file block read to be changed (`wspan`'s partial block, an extent file's cut
  tail) and a file the kernel reads for itself (a slow link's target, kernel/fstab's files) stay fatal.

The count is only raised, by one, and kept at `FAULTS_MAX` once there; a new record starts at 0. kernel/journal keeps
its own device's count when it loads (`load`) and fails when that device's count moves or reaches `FAULTS_MAX`
(`failed`), never reading its disk's. Which reads are a reader's is said where the read is asked for: kernel/tree's
`span` and page fills read through kernel/volume's and kernel/ext2's `payload_span`; `rspan` still reads through
`dget`. D_ERRORS and D_PLAN_READ_ERRORS count every failure as before, and a reader still gets -EIO or a short count.

| module or file | what |
|---|---|
| `block/` | read purposes (`RP_*`) given down through `cached`, `rw_checked` and `request` in place of the plan bool; `payload_block`; D_JFAULTS, `FAULTS_MAX`, `fault`, `touches`, `failed_command`; `journal_errors` reads D_JFAULTS |
| `ext2/` | `payload_span` and `pget` (a reader's), `rspan` and `dget` (the rest) |
| `volume/`, `tree/` | `payload_span`, asked for by `span` and `vfill` alone |
| `journal/` | `load` and `failed` take their own device's count |

tests/mpx6-journal's J901 rows boot kmain_console built on a copy of kernel/ given tests/mpx6-journal.d/
j901-witness.py's test-only lines (each failed command said where it finished, with the books of its disk) and four
words that choose paths the shipped kernel has; tests/mpx6-smp's FAULT-PURPOSE holds the charge, the purposes and the
closed list of a reader's callers; tests/mpx6-journal.d/layout.py (JP-layout) holds the word and the baseline.

## A disk that refuses writes takes no other disk's buffers (pax#923)

A write that fails leaves its buffer dirty until a write of it succeeds (pax#411's fail-closed rule), so a disk that
never accepts the writes used to keep them for good: the flusher and `victim`'s rounds tried them again, nothing gave
them up, and once they were the whole cache (512 buffers: a 3 MiB shared mapping copied in each turn, or 2 MiB of
plain writes) every read on every disk found no buffer and the machine's other disks stopped working.

Now a refused write is given up after `GIVE_TURNS` (3) flusher turns, or at once when no buffer can be had:

- a buffer whose write is refused is marked B_FAILED with the turn of that first refusal (`refused`; bits 32-47 of
  its flags, `TURN_TICKS` of the timer a turn, so turns count whether or not a flusher runs); a good write clears both
  (`written_well`): the queue's (`reap`), the chain's (`ch_finish`) and a synchronous one (`write_slot`);
- only a block the disk refuses alone is given up. A write that fails in company (a request of several buffers, or
  held back unsent behind its run's failed write, `ch_settle`) is marked B_SPLIT: which block was refused is not
  known. A run sends such a buffer in a request of its own next time (`launch_chain`), and file data is written alone
  before it is given up (`give_or_land`): kept, clean, when that lands. File data starts its turns at once; metadata
  only when refused alone. On a volume with no journal the run goes on behind refused data that was the file's own
  already, so a rewrite's inode block lands beside it; what else such a volume does is below;
- a refused buffer is never queued again (`held_refused`): the queue's request would hold it whenever `victim` looked,
  and the cache would fill with retries (`enqueue` says `block: a refused write was queued again` if one ever is).
  `make_room` passes it by. The clock hand (`hand_pick`) writes it again once, alone and under the lock: a refusal that
  passes lands there and the buffer is taken clean; refused again, it is marked B_TRIED and passed by from then on. A
  prefetch's hand (`take_clean`) leaves one not yet tried again to the clock hand (no slot, the hand left on it, so the
  read is made on demand through `hand_pick`), and passes it by once it has been. Its other retries are its volume's syncs, the flusher's turns among them; a volume whose journal has
  failed syncs nothing, so there the hand's one retry is all it gets before it is given up;
- each flusher turn gives up every write refused three turns ago (`give_up_aged`); `victim`, before it would answer
  "no buffer to be had", gives up the one refused longest (`oldest_refused`) and takes its buffer;
- a buffer of the running or committing transaction, the queue's, one with copies in the chain or a reservation is
  never given up (`givable`); one never refused is never given up, however slow its disk;
- giving up drops the bytes (a later read reads the disk), counts the block on its device (D_GIVEN, word 42) and in
  K_GIVEN, and says so once a pass a device: `block: vda: N blocks given up, their writes lost (the disk refuses
  writes); M since boot`. /proc/pax-io prints `io-given-up vda M` for each such device (the sixteen with the most,
  the rest counted; "The block layer's counters", below), and the halt `block: vda: given up since boot: M blocks,
  their writes lost`;
- a journal's logged block (B_JMETA) given up also counts as a fault of its device (pax#901's D_JFAULTS), so the
  journal fails and never checkpoints past it: its log keeps the committed copy for the next mount's replay.

kernel/ext2 keeps its device's count at the mount (V_GIVEN0, word 62). More than that is the volume's loss (`lost`):
every fsync, fdatasync, syncfs, msync and sync of it answers -EIO from then until it is unmounted, and it is never
marked clean. This is stickier than Linux, whose documentation has a write-back error reported once to each open
file: PAX keeps no error a file, so once a file could only be once a volume, and a file opened after the loss would
never hear of it; a repeated report costs only an error a program already handles. kernel/tree copies no shared
mapping's pages to a volume whose disk is refusing its writes or that has lost some (`volume.refusing`), so the
cache is not filled again each turn with copies that cannot land; the pages stay in memory and msync answers -EIO.

**A volume with no journal stops at its first refused write** (pax#1296). What keeps such a volume whole is the order its
blocks are written in: a name goes before the inode it named, an inode before the name that is to lead to it. A refused
metadata block used to be tried for three turns, 10 s at the least, while everything after it was written, the runs already
queued with it: the disk could be left with a name of an inode that was freed or never written, which answers EIO after
every restart. So the three turns are gone for these blocks. The refused request is sent again once, at once, the same
bytes, each block alone, before anything else of the disk's chain; one passing fault costs nothing. Refused again, it is
the last: no metadata of the volume is written any more, whatever is queued (`stop`, `halt`, B_STOP; a chain entry that
would have to follow is EF_VITAL and dropped by `ch_settle`). The disk keeps what a power cut at that moment leaves. The
same goes for file data in a block the file did not have before (B_NEW, `new_data`): with its inode on the disk and the
data refused, the file would show what another, deleted file left there. Data in a block the file had already stops
nothing: that write is lost and said, and its run goes on. A refused FLUSH stops every such volume of its disk and is not
tried again: what it was to keep is not known. Journalled volumes are as before: their journal stops at its first failure.

The volume is read-only from then until it is unmounted (`read_only`'s reason 6, kernel/ext2's `meta_lost`), said once with
the block and its kind: `ext2: vda: block 9, an inode table block, refused by the disk: the volume is read-only until it is
unmounted`. Every change answers EROFS; fsync, fdatasync, syncfs, msync and sync answer -EIO as for any loss; the reads go
on and show the files as the programs left them, from the unwritten blocks, which stay in the cache until the unmount or
until no other buffer can be had. Data already given to write in blocks the disk knows is still written. The unmount answers
0, writes no superblock and says how many blocks the disk does not have (`unmount_stopped`), so the next mount finds the
volume not cleanly unmounted, as after a power cut: every name leads to its file or is gone, and blocks or inodes may be
marked in use without an owner until `e2fsck -f`. A remount read-only answers 0 and writes nothing; one read-write answers
EROFS. A stop met by the unmount itself, or by a remount read-only, is that call's -EIO: nobody has heard of the loss yet.
An order the volume never had is not made: ext2 writes no data before the metadata that names it, so a file written and
not synced can show old data after a cut or a refusal alike.

A block of metadata given up on another path (an ext3 volume's logged block) is as it was. Linux's nearest is the ext2 and ext4 mount option `errors=remount-ro`, which its
documentation describes as remounting the file system read-only when an error is encountered, the default being the
behaviour recorded in the superblock (tune2fs's `-e`). PAX does it for this one error whatever the superblock
records, and has no `errors=continue` or `errors=panic` for it. An ext3 volume's logged block given up already fails
its journal (reason 4).

| module | change |
|---|---|
| `block/` | B_FAILED, B_FT, B_SPLIT and B_TRIED, `refused`, `plain_data`, `written_well`, `held_refused`, `givable`, `give_or_land`, `give_up`, `oldest_refused`, `give_up_aged`, `say_given`, `given`, `given_meta`, `given_meta_last`, `refusing`, `split_entry`, `order_begin`, `order_end`, `stop`, `halt`, `stopped`, `vital`, `new_data`, `drop_refused`; B_NEW, B_STOP, B_TWICE, EF_VITAL, CH_TWICE, F_ORDERED, F_STOPPED; D_GIVEN, D_GIVEN_SAID, D_GMETA, D_GMETA_BLK, D_GMETA_KIND, K_GIVEN, S_GIVES; `victim` gives up before "no buffer"; `make_room` passes a refused buffer by, the clock hand writes it again once (B_TRIED), a prefetch's hand leaves it to the clock hand until then, `enqueue` says one queued again; `jforget` drops the refusal's marks; the halt's line |
| `fstab/` | the flusher's turn calls `give_up_aged` first |
| `ext2/` | V_GIVEN0, V_GIVENM0, V_ROSAID, `lost`, `refusing`, `meta_lost`, `put_kind`; `read_only`'s reason 6; `sync`, `sync_start` and `sync_finish` answer -EIO after a loss; `unmount` and `remount` never mark a volume clean after one |
| `volume/`, `tree/` | `refusing`; `writeback` and `shared_pending` skip such a volume |
| `procfs/` | the `io-given-up` lines (on /proc/pax-cpus at first, now on /proc/pax-io) |

tests/mpx6-ext2's E15 (tests/mpx6-ext2.d/giveup.py and mapped.py) boots one row a case, a disk refusing the writes
of the blocks a row names (QEMU's blkdebug): the other disk's reads with plain writes of 6 MiB and a 3 MiB shared
mapping on it, the count against the writes the row made (one refused block among a file's 64 gives up that one,
and the other 63 reach the disk, on a virtio disk, one block a request, and on an AHCI disk, whose requests hold up
to 32, so the refusal comes in company), nothing given up before the three turns, e2fsck asking to fix nothing after,
fsync's and syncfs' EIO every time after, a refusal that heals (nothing given up, every byte on the disk), an ext3
volume whose log a second boot replays and whose refused block is written exactly twice (the hand's run home and its
one retry), no refused write queued again in any row; and an inode table block given up (meta-1): the volume read-only, its
line, a create and a write answering EROFS, the data on the disk and the inode as it was.

## A read asks only for what the cache can hold (pax#1208)

A read of a file on a disk waits off the kernel lock at its start: it queues the blocks the cache lacks, gives the lock
back and starts again, at most 256 times. Large reads did that a window of 64 blocks at a time and moved a window into
the file's pages only when all of it was there. With fewer usable buffers than that, its blocks took each other's
buffers and every start read the window again. That happened beside a disk that refuses writes, and on a disk that works
beside a program that writes a long file, when the cache is full of its changed data. Reads of 64 KiB fared worst:
each asked for its 16 blocks and 32 more of read-ahead, whatever was free, and each had its own 256 starts. The window
pushed out the inode, the descriptor and the block map as well, so every start read those in place, under the kernel
lock, and a read made in place first finishes the request the disk's driver has.

`kernel/tree`'s `prime_read` now does four things at each start:

- The window's pages that have come are taken into the file's pages at once: those before the first that has not, and
  in a read that has met a full cache (CROWDED) those behind it too, which would be another caller's by the next start.
- The page the wait was for, asked for and neither there nor coming (`kernel/block`'s `standing`: AWAY), was lost: its
  read failed, or another caller got its buffer. It is asked for once more, off the lock; lost again, it is read the
  plain way, under the lock, and the window is one page after that. A plain read that fails ends the read there.
- Only what fits is asked for (`kernel/ext2`'s `rprefetch`): the clean buffers (`clean`) less those the
  read is about to copy from. The window doubles, up to 64 pages, after a
  start that took a page.
- When nothing fits, changed file data is queued to be written and waited for, as at a write's start (`make_room`), on
  the disk that has a request (`working`). When there is none either, the read goes on under the lock, as after its last
  round.

A read of at most 256 KiB is held to what fits from its first start, its read-ahead too. When all it needs fits, it uses
the block buffers directly, as before. It comes to `prime_read` when it does not fit, or when it has waited and one of
its blocks is neither there nor coming. The 256 rounds stay above all of it: a disk that never answers,
a cache with one usable buffer a round, and a writer that takes every buffer that comes free still end there.

A read starts again about once for each request that ends, on a virtio disk once a block, so what a start costs is what a
quiet read costs. A start therefore looks at each block once (`kernel/block`'s `prefetch`: here, coming, or PREFETCH_AWAY,
and only then are the clean buffers counted), and a short read asks for its read-ahead at its first start alone.

A touch of a mapped file and a program's start fetch a page at a time (`prefetch`), with at most 64 waits of their own for
each. They ask for no more than fits either; when nothing fits, waiting writes go first, and when there are none the page
is read under the lock at once. Before, page and lookups took each other's buffer through all 64 waits: a program of 200
pages started in 5 s and 37,000 reads. A page that cannot be read is still asked for 64 times there.

### Its lookups wait off the lock too (pax#970)

A read needs its group's descriptor, its inode and up to three blocks of the map (an extent tree's nodes) before it can
ask for data. One that was missing used to be read in place, under the kernel lock, behind whatever the disk's driver
had. Now `kernel/ext2`'s `walk` follows the map without reading, names the first block that lacks, and `kernel/block`'s
`lookup` queues it as data is queued; the call waits off the lock and starts again. The inode comes first, before
`file_read` asks for the size.

- A waiting read keeps up to six buffers (`keep`): its lookups and the block it waits for. The clock hand passes them by
  and nobody counts them as free, so a writer that takes every buffer cannot take these between the wait and the next
  start. They are let go as the wait ends (`let_go`): a waiting read spins on its processor and always comes back to
  `serve`. When there is no other buffer at all, `victim` takes a kept one, so no other call fails for it. `let_go`
  counts whether each still has its block: /proc/pax-io's io-late line, `kept-holds`, `kept-lost` and `kept-emptied` (the
  times `victim` took them all).
- A reservation of kernel/journal (`x_admit`) wants 16 buffers that can be taken at once. With a cache full of data on its
  way to a disk it waits for the disk, holding the kernel lock (`spare_waited`), and never refuses for that: io-late's
  `full-wait` counts those waits. A write makes room before it starts, off the lock, so it should not come to one.
- The map is followed once for a run of blocks, not once a block: `walk` also says how many blocks from there on the same
  table answers for, each the next on the disk or each a hole. A read starts again after every wait, once a block on
  a disk that takes one block a request, so what a start costs is what reading a quiet disk costs. Page faults and exec
  follow it for every block, as before: they keep nothing, and that is what keeps the map's buffers from the clock hand.
  The answer only says what to ask for: the bytes are copied through the map block by block, as before. The run after it
  is read from the same table when it is there (`next_run`), so a file in which no two blocks adjoin costs one look a block.
- A write waits the same way, at its start, for the inode and the tables it goes through (`write_lacks`), and keeps them over
  its wait for room. It starts again after every request it waits for, some 16 times for a call of 64 KiB, so what it looks up
  at a start counts: it holds what it keeps over all its waits (`hold`), and the next write to the same part of the file
  only looks whether the last one's buffers still have their blocks (`seen`). Looking up anew at each start made writing 3 to
  6 per cent slower. A file written over from its beginning has a map that is not changed any more, so its buffers are
  clean and a reader beside it takes them. What a write allocates, the bitmap and a new table, is still read in place;
  so are the nodes of an extent file's tree when it is written.
- A block asked for twice in a row and gone again is read in place, which says why. After fourteen lookups without a page
  the read goes on as after its last start: with one usable buffer, page and lookups push each other out.
- A queued lookup that fails is a journal's fault, as one read in place is; `launch` therefore never joins it to file data.
- Read-ahead past a small read that finds all it needs is queued after the copy, not before.

Path calls (stat, open, readlink), faults and exec still read their lookups in place.

tests/mpx6-ext2's E15 runs tests/mpx6-ext2.d/readonce.py: how often a disk is asked for a block of a file read once, in
calls of 1 MiB and of 64 KiB, alone, beside a writer on the same disk and on another, and with one block that cannot be
read; how many pages and lookups were awaited under the lock; and that a file with a hole for every other block reads back as written. The rows of a disk that refuses writes hold the other disk to the same limit.

## A metadata block that cannot be read answers EIO, never absence (pax#926)

On a plain ext2 or ext3 volume (no extents) a failed read of the file system's own blocks was taken for an answer.
A directory whose inode, a block of whose map, or one of whose blocks could not be read had no names there: a lookup
answered ENOENT, a create took the name for free and put it in a second time, a listing ended early, rmdir found the
directory empty and removed it with the files in it, a rename moved a directory and left its `..` naming the old
parent, and getcwd answered ENOENT. An inode whose group descriptor could not be read was read from the volume's
first blocks, and one whose inode table block could not be read had a size of 0, so read and pread answered 0 bytes
(an end of file) with no error and an exec answered ENOEXEC. A slow link whose block could not be read gave readlink
the buffer's old bytes, and a walk followed them; truncate and a hole punch skipped a block of the map they could not
read and answered 0. Extent volumes already answered EIO (`LOOKUP_BAD`). Now every volume does: a metadata read that
fails answers EIO. A hole still reads as zeros, a hole in a plain directory is still skipped, the end of a file
still answers 0, and a name that is not there still answers ENOENT.

| module | change |
|---|---|
| `ext2/` | `iloc` answers block 0, so the inode read fails, when the group descriptor cannot be read; `find` and `entry_at` (lookups, listings, `name_of`, `empty`) answer `LOOKUP_BAD` on every volume when a directory's inode, a block of its map or a directory block cannot be read; `name_of` answers (-EIO, 0); `empty` answers 1, 0 or -EIO; `add` answers -EIO for a name it could not look for or a directory block it cannot read; `add`, `make_dir` and `set_target` answer -ENOSPC only when the volume is `full`, else -EIO; `remove` answers `LOOKUP_BAD`; `dotdot` (new) reads a directory's `..`; `set_dotdot` answers 0 or -EIO; both answer EIO too for a plain directory whose first block is a hole (damage; before, `set_dotdot` did nothing and said nothing); `target` answers -EIO for a link whose inode or block cannot be read, never a short count; `truncate`, `zero_range` and `ifree`'s cut as below; `size_checked` (new): the size, or -EIO when the inode cannot be read |
| `volume/` | `empty` and `set_dotdot` with their new answers; `dotdot` and `size_checked` passed through |
| `tree/` | `read` and the new `size_checked`: -EIO when a volume's inode cannot be read; `vmake`, `vmkdir`, `vsymlink`, `vunlink`, `vrmdir` and `vrename` answer EIO for `LOOKUP_BAD`; rmdir, and a rename over a directory, answer EIO when its emptiness cannot be read; a rename to a new parent reads the directory's `..` before anything changes; unlink, rmdir and rename answer EIO, no link count lowered, when the name was not taken out, and rename answers EIO when a `..` was not written |
| `files/` | `file_read`, `sendfile` and `copy_file_range` (and `splice`): -EIO when the source's inode cannot be read; `getcwd`: -EIO for a directory on the way that cannot be read; `readlinkat` and a link followed in a walk: -EIO when the target cannot be read |
| `process/` | `exec_span` refuses a program whose inode cannot be read (`the file could not be read`); the `#!` check and `run_file` answer -EIO, never ENOEXEC for a file taken as empty |
| `fstab/` | `staged_walk` never walks on with `LOOKUP_BAD` as an inode number: not staged, as an unreadable file already was |

A cut leaves this when a block of its map cannot be read. ftruncate, truncate(2) and O_TRUNC read first each indirect
tree's top block the cut frees from, and the map of the block whose tail it zeroes: one that cannot be read answers
EIO with nothing changed. A block deeper in a tree found unreadable after the frees began answers EIO too: the size
is kept, the frees made before it stay made (those blocks now read as holes, zeros), and the failed block, the
blocks under it and the rest of that tree stay allocated; a tree the cut let go whole (its pointer cleared in the
inode first, px151) reads as a hole from there on. Nothing points at those blocks, and a check (`e2fsck -f`) gives
them back. The last unlink of a file on a plain volume frees its inode whatever the cut answers, so its cut frees
all it can, as before: only the block that cannot be read and the blocks under it stay allocated. On an extent
volume a block-mapped file's last cut reads first, as a truncate's does, and a refused one keeps the inode, not
freed, as an extent file's already did (X2b).
fallocate's PUNCH_HOLE answers EIO with the bytes zeroed so far when a block of the map or a block to zero cannot be
read.

Unchanged here: fstat and statx of an open file whose inode has become unreadable (zeros), lseek's SEEK_END, the
O_APPEND position, fallocate's and ftruncate's size compares, a link's length, /proc's fd and cwd link texts (an
empty component for a name that cannot be read), and a damaged record length in a plain directory (skipped, as
before: damage, not a read failure).

tests/mpx6-ext2's E16 (tests/mpx6-ext2.d/metaread.py, its probe metaread.c) boots one group of calls a boot on ext2
and ext3, QEMU's blkdebug failing a directory block, a directory's and a file's indirect block, a slow link's block,
a double indirect block's child, and, switched on after the files are open and the cache has given their blocks
back, the group descriptors, an inode table block and a parent directory's block; two control boots run the same
calls where every block reads. Each row is the call's answer, the image after the halt (debugfs, e2fsck), the
kernel's one I/O error line and QEMU's request trace. The pr tier runs every boot at one processor; the full and all
tiers at one and four, and the run says which set it chose and holds its count to it.

## The block layer's counters (px261)

`/proc/pax-io` prints eleven lines, each `NAME key count ...`, then kernel/ext2's `ext2-dir` line (px264), then the
disk waits' lines and the devices with blocks given up, every count since the boot, so a reader takes two readings
and subtracts. They have a file of their own, beside /proc/pax-cpus, which lists every processor; every line of
either file is written (below, "The files that list every processor"). Counting changes no request: no read, write,
wait or order is added or moved, and every count is kept where the request's books already are (`request` for a
request waited for, `reap` for the queue's and the chain's).

- `io-reads` and `io-rsect`: the read requests a driver finished, and their 512-byte sectors, by why they were made:
  `meta` (a metadata block read and waited for, in place or through the off-lock queue), `data` (a file's data block read and waited for), `run` (a large
  read's run straight into the tree's pages), `queue` (the off-lock queue's request of `prefetch`'s blocks, a file's data, merged),
  `journal` (the journal's own blocks), `other` (raw I/O through a device node, the partition table).
- `io-size`: the same requests by size, each in the first bucket that holds it: `512`, `1k`, `2k`, `4k`, `8k`, `16k`,
  `32k`, `64k`, `128k` and `more`.
- `io-lat`: the same requests by the time from their hand-over to the driver to the end a processor saw: under `64us`,
  `128us`, `256us`, `512us`, `1ms`, `2ms`, `4ms`, `8ms`, `16ms`, and `more`; `sum-us` their sum; `late` how many
  ended unseen and were found by a later pump (their time an upper bound).
- `io-cache`: `hits` and `misses` (the halt line's), `ready` and `inflight` (a block a call needs that `prefetch` found
  valid, or queued or with the driver), `taken` (buffers the clock hand took back, the halt line's), `admitted` (keys
  given a buffer: the cache's turnover).
- `io-evict`: why a key left the cache: `clean-data` and `clean-meta` (the hand took a clean buffer), `written-data`
  and `written-meta` (the hand wrote it first), `refused` (a refused write that landed when tried again); these five
  sum to `taken`. Then `dropped` (a queued read given up before its issue), `failed` (a read that failed), `given`
  (a refused write given up), `forget` (a device's buffers forgotten), `raw` (a raw write over a cached block),
  `stray` (a stray address made clean).
- `io-ahead`: read-ahead blocks `issued` (queued past the range the asking call needs), `used` (asked for later by a
  call that needed them, ready or not) and `unused` (gone from the cache without that).
- `io-map`, `io-kind`, `io-kreq`, `io-reuse`: the map. With `pax.iomap` on the command line (kmain_console turns it on
  after the disks come up), each disk's 4 KiB units (its sector / 8) keep a word: what the disk last did to the unit
  (read it or wrote it) and the cache's admissions at that moment, or when the unit's buffer left the cache since.
  `io-map` says whether it is kept (`on`), its frames (at most 4,096; a word a unit, 512 GiB a disk) and the read
  units it could not hold (`untracked`). `io-kind` counts each read unit by its request's group (`meta`, `data` for
  data, run and queue, `other` for journal and raw) and by what it was: `cold` (never seen), `reread` (last read),
  `written` (last written). `io-kreq` counts each read request: every unit `cold`; a `reread` and no unit written; a
  unit `written`; or `untracked`. `io-reuse` counts each repeat unit (re-read or read after a write) by the keys
  admitted since it last left the cache, under `2m` (512), `8m` (2,048), `32m`, `128m`, `512m`, `2g` and `more` (in
  MiB of 4 KiB buffers: what a cache that much larger would have kept). Without `pax.iomap` the map takes no frame and
  its lines stay 0.
- `ext2-dir` (px264, after the eleven): kernel/ext2's directory readers, every volume's since the boot: `lookups`,
  the directory blocks they and listings read (`find-blocks`, `list-blocks`), the hints' `hits`, `candidates` and
  collisions (`false`), `seeded` blocks, `discards`, `drops`, `evictions`, `refused` pages, `eio` answers, and
  `pages` held now and at `peak-pages`, and the entries a table's doubling `moved`.
- `io`, `io-under` and `io-late`: the disk waits, as they were on /proc/pax-cpus before they moved here. `io`: the
  requests a processor awaited holding the kernel lock and off it, the most image spans an exec copied within one
  hold, and the first disk's reads; `io-under`: the requests awaited under the lock by origin, and the data buffers'
  lends; `io-late`: the requests' latencies, the off-lock budgets spent and where, and the mixed and behind counts.
- `io-given-up NAME N`: a device's blocks given up (kernel/block's `given`, above), for the sixteen devices with the
  most (most first, ties by device order), a line each. A name is written to at most 136 bytes: kernel/block's stem
  of at most 128, a `p` and the partition's digits. When more devices have blocks given up, `io-given-up-more D B`
  counts the devices and blocks not listed; `io-given-up-total D B` counts every device's, listed or not.
- `text-refused N`: the generated texts refused since the boot for wanting more than their files' frames (below).
  None can be, so it stays 0.

| module | change |
|---|---|
| `block/` | S_IO's 82 words, B_RA; `io_count`, `iomap_on`, `io_read`, `io_wrote`, `io_evict`, `io_handed`, `io_ra_use`, `io_cell`; `prefetch` takes `ahead`; `request` and `reap` count each request with its books; each key's removal names its reason; `rehash` counts an admission, `unhash` an unused read-ahead block |
| `ext2/` | `rprefetch` says which blocks are read-ahead |
| `procfs/` | /proc/pax-io (`PAXIO`, entry 71; `paxio`): its eleven io lines (`io_line`), then `ext2-dir` (px264), the disk waits' lines, the given-up lines and `text-refused` |
| `kmain_console.lu` | `pax.iomap` |

tests/mpx6-ext2-cache's two boots `iocount` and `iocountoff` (with and without the map) hold the counters to raw reads
of known sizes and offsets, a cold file read once, and a file written past the cache and read back. In each, the
probe names the lines it read from each file: /proc/pax-io holds the eleven, `ext2-dir` and the disk waits' lines in
that order, then at most sixteen given-up lines, and /proc/pax-cpus none of them (IOCOUNT-SPLIT).

### The files that list every processor

/proc/pax-cpus, /proc/pax-held and /proc/pax-io write every line: none stops at a page's end or ends with a `more`
line. Each processor's kernel lock wait counters (`klock-wait`, `klock-free`, `klock-waits`, `klock-timed`) are on its
/proc/pax-held line, not on /proc/pax-cpus'. kernel/procfs makes a generated file's text when the file is opened, into
frames the open file holds until its last close: one frame for most files, and for these three up to their own
count (`frames_of`): /proc/pax-cpus 5, /proc/pax-held 6 and /proc/pax-io 2, none past `TEXT_FRAMES` (8). The text
starts in the frame every generated file takes; a byte written past a frame's end goes to the next frame, taken when
the first byte reaches it, and a text of more than one frame is held through an index frame that lists them. A text
is made whole or not at all: when a frame is refused, or a text would run past its file's frames, every frame taken is
given back and the open answers -ENOMEM; a text past its frames is also counted on /proc/pax-io's `text-refused`. A
read copies a frame's part at a time.

tests/mpx6-cpus.d/room.py bounds each file from the source, without a boot: every count at its twenty digits,
smp.MAX (64) processors' lines or sixteen given-up lines, and one line more in reserve. It holds each file's header
(every line but the repeated ones) and its longest repeated line to the sizes pinned in tests/mpx6-cpus.d/room.json:

| file | header | repeated line | bound | frames |
|---|---|---|---|---|
| /proc/pax-cpus | 816 bytes | 251 (a processor's `cpu` line) | 17,131 bytes | 5 (20,480 bytes) |
| /proc/pax-held | 1,174 bytes | 309 (a processor's `cpu` line) | 21,259 bytes | 6 (24,576 bytes) |
| /proc/pax-io | 4,336 bytes | 170 (an `io-given-up` line) | 7,226 bytes | 2 (8,192 bytes) |

A field added, removed or widened fails its file's row (PAXCPUS-ROOM, PAXHELD-ROOM, PAXIO-ROOM) with the old and the
new size, so a pin moves only knowingly; PAXIO-ROOM also fails when kernel/block's name stem is no longer 128 bytes.
TEXT-FRAMES holds `frames_of` to these three files. The test build's text kind in tests/mpx6-smp boots texts of
several frames, a refused frame, a text past its frames and more than sixteen devices with blocks given up.

| module | change |
|---|---|
| `procfs/` | `frames_of`, `TEXT_FRAMES`, `PAXCPUS_FRAMES`, `PAXHELD_FRAMES`, `PAXIO_FRAMES`, `GIVEN_LINES`, `DEV_NAME_MAX`; `put_b` past a frame's end (`take_text_frame`), `text_end` (whole or -ENOMEM), `text_free`, `text_at`; every processor's line on /proc/pax-cpus and /proc/pax-held |
| `files/` | a generated file's read through `procfs.text_at`; its last close and a failed open give its frames back (`procfs.text_free`) |

## Readers without the kernel lock

A system call answered before the kernel lock runs under an open return permit, interrupts off (kernel/fastcall,
kernel/sched). A file read made there could meet a change half made, so each such change keeps the readers out.

- **An inode's bar** (kernel/tree's `bar_readers`, `unbar_readers`, `barred`; boot/tree.S's `pax_tree_bars`, a count for
  each inode). The changer holds the kernel lock, raises the count, and on the first raise waits for the permits open on
  other processors (kernel/sched's `readers_gone`). The reader opens its permit, then reads the count, and goes the
  locked way when it is not 0; it never waits. Each side stores before it loads with a locked operation between, so at
  least one sees the other. Barred: `write`, `truncate`, a punched hole, an inode's end, a reclaimed leaf, a deepened
  index, a volume node's size and stamps. Not barred, because a reader sees either the old word or the new and both are
  right: a filled frame or index frame put where there was none. Each such word (a file's index root, a table's entry, a
  page's marks) is stored with release and loaded with acquire, so a reader that finds a page finds its bytes; the bar
  and the permits are sequentially consistent (tests/mpx6-smp.d/read-shared.py: READ-SHARED-STATIC).
- **Every other word** an answer loads is either stored and loaded atomically (what is owed to the running thread, the
  reschedule in flight, the journal's veto, the tick count, a table entry, an inode's volume record, mode and read words,
  a cached block's flags and key, a disk's presence) or one no store can meet, with its reason written down
  (tests/mpx6-smp.d/shared-words.py: SHARED-WORDS-STATIC).
- **The wait** ends for each processor when its permit closes or its count of ended permits (kernel/percpu's
  `RP_SECTIONS`) moves, so a processor that reads in a loop holds no one. It answers shootdowns, and a permit still open
  after 1 s (at 4 GHz, as a shootdown's) is a named panic.
- **A descriptor's words** are stored by kernel/files' `install` between two moves of `A_FDSEQ`: odd means under change.
  Its even store is also what publishes an inode: everything of the record is written before it. The first inode number
  never used (kernel/tree's `S_NEXT`) is not: it moves before the record's first store, so it says only how far the table
  reaches. A reader without the lock may load it while another processor makes a file, so both sides are atomic, and it
  never falls (tests/mpx6-smp.d/inode-publish.py: READ-INODE-PUBLISH-STATIC).
- **The process area** moves at an exec by a thread that is not the leader. `exec_alone` ends the other threads, waits
  for the permits open, then moves it.
- The kernel lock is never given back while an inode is barred: a thread ended there would leave it barred.

tests/mpx6-smp.d/tree-bar.py holds every write in kernel/tree to one of these classes; a new write without one is red.

**The read.** `pread64` of 1 to 4,096 bytes from a regular file on a disk volume is answered this way (kernel/fastcall's
`read`) when every page of the file it needs is in memory and marked referenced, no access time is due, and every page of
the buffer is the program's own, present and writable. It checks everything, copies the bytes to the buffer, then commits
the permit. Any other call takes the lock as before, and so does one whose permit was taken back, by a signal say: it runs
again from its start. /proc/pax-cpus counts both on its line `reads answered A refused R`: every `pread64` tried is one or
the other. What the read looks at, and why each word may be read there, is in notes/fs-census.tsv under
`klock+read`.

### What a read leaves in its buffer

For `pread64` of n bytes that answers r:
- The first r bytes are the file's, all from one moment: a read is whole against a write.
- No byte past n is ever touched.
- **When r is less than n, or the call fails, the bytes from r to n (all n, for a failure) may have changed.** This happens
  when a signal takes back an answer whose bytes were already copied, and the file or the descriptor changes before the
  call runs again:
  - the file was cut shorter: they may hold bytes the file had there;
  - another thread closed the descriptor: the call answers EBADF, and they may hold bytes of the file that was open there;
  - another thread opened another file at that number: the count and the first r bytes are the new file's, and the rest may
    hold bytes of the one that was open there before.
- Those bytes are always ones the program could have read through that descriptor when it made the call. They are never
  another program's, nor the kernel's.

tests/mpx6-smp's readfast kind holds a read to this: READ-SHORT-PROMISE, READ-LATE-CLOSE and READ-LATE-OPEN.

## The return's fast way

Every return to ring 3 ran kernel/signal's `on_return` walk: an exit stop owed, a tracer's signal or stop, a signal
to take, a stop to park in, a suspend to resume. Almost every return finds none of them, so the walk is now skipped
while it can find nothing. Each slot has a return word (boot/sched.S's `pax_ret_words`): bit 0 says its thread may
have work for the walk, bit 1 that the process it leads may. Each write that can give one of the walk's checks work
marks a word after it: `ret_mark` for the thread's own fields (its pending signals and mask, its suspend, a tracer's
signal or exit stop), `ret_mark_group` for the process's (its pending signals, its stop). A return skips the walk
when its thread is untraced and neither word is set (`ret_fast`, after `ended_here`). A walk that finds nothing clears
the thread's word, and the process's unless a signal is pending for the process or it is stopped (`ret_clear`).
Marks, clears and the check are all made holding the kernel lock. A changed mask marks only when a signal is pending
for the thread or its process: with none there is nothing for the new mask to let through.

tests/mpx6-smp.d/ret-census.py (RET-CENSUS) keeps the marks complete without a list of sites. It follows the walk's
checks through every function they call and takes each Thread or TraceState field they read as watched, unless it
names a reason the field cannot give that check work. Any other state a check reaches needs a reason too. It then
finds every write of a watched field and wants a mark of the written slot after each one, in its block, before any
return, unless the value only takes work away (zero, bits cleared, a wait that is not a suspend).

| module or file | what |
|---|---|
| `../boot/sched.S` | `pax_ret_words` (8 KiB of `.bss`, a word a slot); `pax_ret_ways` (a 64-byte line a processor) |
| `sched/` | `ret_mark`, `ret_mark_group`, `ret_clear`, `ret_fast`, `ret_ways`; marks after `raise_thread`, `raise_group`, `set_self_sigmask`, `suspend_current`, `stop_proc`, `clear`, `clone_current`, `clone_thread`, `exec_alone` and the exit stop's moves |
| `trace/` | marks after a tracer's injected signal, a pending signal stop and an exit stop |
| `signal/` | `on_return`: the fast check after `ended_here`, `ret_clear` at the walk's nothing-found end |
| `procfs/` | /proc/pax-held's `klock-held ret-ways fast F full W`: the returns that skipped the walk and those that ran it, summed over the processors |

tests/mpx6-smp's one-processor kinds read /proc/pax-held around 2,000 getppid calls and want 95 in 100 of them fast
(RET-FAST), and the same of 2,000 mask changes with nothing pending, with each signal raised while blocked taken by the
return of the call that unblocks it (RET-MASK). The sigprompt kind (SIG-PROMPT, at 4 processors) raises thread- and process-directed signals on one
processor at a thread on another, calling getppid in a loop or spinning in ring 3. It wants each taken at that
thread's next return: within 2 calls of the raise's return, or within 1 ms.

On the same way out, `share` gives a queued thread to the lowest-numbered idle processor with no RESCHED in flight.
It found one by reading every processor's record (CURRENT and POKED). It now reads two masks kernel/smp keeps
(`pax_cpu_masks`): the idle processors and those with a RESCHED in flight. Each write of CURRENT (`note_current`, the
idle loop's at a record's making) or POKED (`resched`, `took_resched`) updates its bit after it, holding the kernel
lock or at the boot. tests/mpx6-smp.d/share-census.py (SHARE-CENSUS) finds every write of either word, in the kernel
at any offset and in the boot assembly's GS-relative stores, and wants the bit updated after each.

| module or file | what |
|---|---|
| `../boot/sched.S` | `pax_cpu_masks`, two words |
| `smp/` | `idle_mask`, `poked_mask`, `note_idle`, `note_poked`, `note_current`; `resched`, `took_resched` and a record's making update the masks |
| `sched/` | `run_next` and `start` through `smp.note_current`; `share` from the masks |

## A datagram must not delay an unrelated byte (#1226)

When the sender of a byte and a loopback UDP client woke on the same tick, the UDP client could run first.
The system call delivered its own datagram and queued every pipe reader for another look. By the time the
sender wrote the byte, its reader was already runnable behind a busy process. Only blocked readers get the
urgent turn, so one byte could take most of a tick.

`wake_other` now skips a wait that names only pipe or socket buffers, ptys, event counters or console input.
A poll that also watches a UDP socket sets `KEY_OTHER` and still runs. An unnamed or wide wait (`KEYS_ALL`)
still runs too. Traffic from the network thread retains its urgent turn for those observers. There is no new
timer, interrupt or queue. The scheduler still scans the same slots and checks one word per pipe waiter.

The KVM latency job checks one byte in each direction (L9) and counts the results. `udp-wait` counts how
many times an empty pipe read or poll actually blocked beside unrelated datagrams. On one and four processors
it checks that a 300 ms poll times out, and that adding the UDP socket to the poll makes it answer promptly.

## Which threads an unlock wakes (#1127)

An advisory file lock belongs to an open file. Its contention domain is the node that `kernel/ofile` uses to
group openers. A waiting `flock` names that whole node, not its descriptor, the opener's slot or a hash. It is
never part of a poll. Bit 63 of `W_KEYS` marks this single key; a lockable node leaves that bit clear. The
all-ones value still means an unnamed or wide poll. Unlock, conversion and last close retry only matching lock
waiters. They keep their ordinary priority. A signal still interrupts the wait through the usual signal path.
If the releasing file is the only opener the node has ever had, the scheduler does not even scan the slots.
A duplicate or a fork shares the same lock. Once another open has shared the node, every release checks for
waiters, even if the number of openers has fallen back to one.

These are the other calls of `wake_pipes` after the UDP and log filter. They still let every non-lock waiter
look again. Narrowing one requires covering all the observers in the right column, not just the first reader.

| Calls | What could identify their observers |
| --- | --- |
| `files.pipe_ends`, `sendfile`, `splice`, `fifo_open`, `abandon` | The affected buffers, both directions of a socket, and the FIFO's opening readers and writers. A close can also change hangup and error readiness. |
| `files.unix_close`, `unix_listen`, `unix_connect`, `unix_accept`, `unix_shutdown` | The listening socket or pending connection, the peer and its two buffer ends. |
| `pty.slave_opened`, `slave_closed`, `master_closed`, `master_ioctl` (2); `console.ioctl` (3) | The pty number, including its line discipline, both queues and hangup. |
| `ready.epoll_ctl` (2) | The epoll object itself. The new registration need not have been in the waiter's old interest set. |
| `tcp.finish`, `to_time_wait` (2), `ack_in`, `input_locked` (3), `syn_sent_in`, `shutdown` | A connection and, during setup or teardown, its listener and any waiting opener. |
| `interrupts.route` (sound) | The sound device and its readiness observers. |
| `console.told`, `xhci.unplug_keys`, `pointer_report`, `drain`, `pointer`, `configure`, `detach` | The input device and its per-reader queues, including detach and new-device records. |
| `files.display_hold`, `sched.forget_image`, `sched.display_back` | The display grant, old and new owners and their input queues. |

`tests/mpx6-latency.d/flock-wait.c` checks release by unlock, downgrade and last close. It measures a lock and
unlock with 0, 20 and 200 unrelated readers, and counts each reader's voluntary switches. Each read should
block once, even while the file is locked and unlocked repeatedly.

## What a monitor reads each second

| File | What it says on PAX |
|---|---|
| `/proc/uptime` | the time since the boot (CLOCK_MONOTONIC), and the idle time of every processor that runs threads, added up |
| `/proc/loadavg` | the threads running, queued or uninterruptible, averaged over 1, 5 and 15 minutes; the threads runnable now over the threads there are; the newest one's number |
| `/proc/stat` | each processor's time as user, nice, system, idle and iowait in ticks of 10 ms, then `ctxt`, `btime`, `processes`, `procs_running` and `procs_blocked`. irq, softirq, steal, guest and guest_nice are 0. No `intr`, `softirq`, `page` or `swap` line: PAX keeps no such sums |
| `/proc/version` | `/proc/sys/kernel`'s `ostype`, `osrelease` and `version` in one line |
| `/proc/PID/statm` | in pages: size and resident as `status` has them, and shared, its RssFile and RssShmem. text is 0, as `status`'s VmExe is: PAX does not keep where a program's code ends |

The first three are made from counters and never walk the threads, so their cost grows with the processors alone.

## Where a process works, and what it runs

`/proc/PID/cwd`, `exe` and `root` are links, listed in `/proc/PID` and answered for every process that `/proc/PID/fd` is
open to: the same rule says who may read or follow them, and anyone may see that they are there. Each leads to the thing
itself. Its text is made when it is read, so a directory or program renamed since reads as its new path, and one removed as
its last path and ` (deleted)`; following it still reaches the directory or the file. `root` is `/` for everyone. An ended
process that nobody has waited for answers ENOENT.

A program's file is an open file, which keeps its last path itself. A directory someone works in may be open to nobody, so
the path of a removed directory is kept with its inode (`tree`'s `gone`), in a frame that goes back with it. When there is no
memory for it, the link answers ENOENT. Links under `/proc/PID/task/TID` are not there.

`times/` holds the processors' time. Each processor tiles its own: at a switch, a tick, and a disk wait's start and
end, the cycles since the last such point go to one kind, so the kinds add up to the time that passed. A program's slice
is split at its end: the cycles its system calls noted are system, the rest its own.
A processor that sits idle does this at its own tick, so a reader is at most a tick behind and never compares two
processors' counters.

`load/` holds the load. A look at the tick would come just after the tick has woken the sleepers, and four threads that
each run 2 ms in 20 would read as 4. So the count is added up over time: a thread that starts or stops to count
notes when, in two words on a line that every wait and wake writes already. CPU 0 folds each five seconds' mean into the
averages. The change is made where a thread's state is written (`sched`'s `put_field`), so no path into or out of a wait
can miss it. `tests/mpx5-monitor` holds all of this to what a probe did, beside a Linux guest.
